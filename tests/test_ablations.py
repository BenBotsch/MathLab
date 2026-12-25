"""Ablation studies on the golden suite (F-11.11)."""

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from mathlab.agents.strategy_agents import INDUCTION_METHOD
from mathlab.benchmarks.ablations import (
    DIRECT_PORTFOLIO,
    VARIANTS,
    BrokenRunError,
    CallLimitError,
    Cell,
    Setup,
    _reusing_steps,
    evaluate,
    knowledge_from,
    load_targets,
    markdown,
    run_ablations,
    used_calls,
)
from mathlab.benchmarks.benchmark_metrics import SampleOutcome
from mathlab.benchmarks.strategy_comparison import CATALOGUE
from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus
from mathlab.core.contracts import RequestContext, VerifyRequest, VerifyResponse
from mathlab.core.event_types import LemmaVerified, ProofStepVerified
from mathlab.core.target import ConfirmedStatement
from mathlab.engines.lean_check import TOOLCHAIN, AxiomPolicy
from mathlab.engines.sandbox import SandboxLimits
from mathlab.engines.verification_archive import VerificationManifest
from mathlab.methods.registry import MethodRegistry
from mathlab.model_adapter import FakeModelAdapter
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.permissions import AgentRole
from mathlab.problems.golden import load_golden
from mathlab.proofs.lemmas import LemmaTargets
from mathlab.storage.artifacts import FileSystemArtifactStore
from test_tactic_generator import NOW, ScriptedVerifier

GOLDEN = {t.id: t for t in load_golden().tasks}
TASKS = ("g01", "g02")


class Archiving:
    """Stand-in for the Verification Agent: archives the accepted proof and records it."""

    role = AgentRole.VERIFICATION
    version = "0"

    def __init__(self, store: FileSystemArtifactStore, targets: dict[str, ConfirmedStatement]):
        self.store = store
        self.targets = {str(t.id): t for t in targets.values()}

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        step = UUID(str(task.input["step_id"]))
        if task.input.get("kind") == "LEMMA":
            ctx.emit("lemma.verified", LemmaVerified(lemma_id=step, verification_result_id=uuid4()))
        else:
            target = self.targets[str(task.input["statement_id"])]
            manifest = VerificationManifest(
                verification_result_id=uuid4(),
                target=target,
                statement_hash=target.statement_hash,
                toolchain=TOOLCHAIN,
                checker="lean",
                checker_version="test",
                image="mathlab-lean:test",
                image_id=None,
                limits=SandboxLimits(),
                policy=AxiomPolicy(),
                marker="test",
                environment_fingerprint=None,
                source=self.store.put(target.lean_code.encode(), "text/plain"),
                log=self.store.put(b"ok", "text/plain"),
                axiom_report=None,
                proof_code=str(task.input["proof_code"]),
            )
            artifact = self.store.put(manifest.model_dump_json().encode(), "application/json")
            ctx.emit(
                "proof.step.verified",
                ProofStepVerified(
                    step_id=step,
                    verification_result_id=manifest.verification_result_id,
                    state_after_fingerprint=None,
                    artifact=artifact,
                ),
            )
        return AgentResultMessage(
            task_id=task.task_id,
            agent=task.agent_id,
            status=AgentResultStatus.SUCCESS,
            method="stub",
            verification={},
            evidence_ids=(),
            generated_lemmas=(),
            remaining_goals=0,
            recommended_next_action=None,
        )


class Broken(ScriptedVerifier):
    async def verify(self, request: VerifyRequest, ctx: RequestContext) -> VerifyResponse:
        raise RuntimeError("no Lean")


def make_setup(
    work: Path,
    *valid: str,
    reply: str = "by wrong",
    checker: ScriptedVerifier | None = None,
    tasks: tuple[str, ...] = TASKS,
) -> tuple[Setup, list[str]]:
    registry = MethodRegistry()
    registry.load_directory(CATALOGUE)
    targets = load_targets(work, [GOLDEN[t] for t in tasks])
    store = FileSystemArtifactStore(work / "artifacts")
    prompts: list[str] = []

    def answer(prompt: str) -> str:
        prompts.append(prompt)
        return reply

    verifier = checker or ScriptedVerifier(*valid)
    setup = Setup(
        targets=targets,
        model=lambda: FakeModelAdapter(answer),
        checker=verifier,
        lemma_checker=(LemmaTargets(TOOLCHAIN), verifier),
        verification=lambda: Archiving(store, targets),
        registry=registry,
        artifacts=store,
        model_name="replay",
        clock=lambda: NOW,
        monotonic=iter(range(10_000)).__next__,
    )
    return setup, prompts


def run(setup: Setup, work: Path, *variants: str, limit: int = 300) -> dict[str, list[Cell]]:
    return run_ablations(variants, TASKS, (1, 2), setup, work, max_model_calls=limit)


def test_the_portfolio_alone_never_asks_the_model(tmp_path: Path) -> None:
    setup, prompts = make_setup(tmp_path, DIRECT_PORTFOLIO[0])

    cells = run(setup, tmp_path, "symbolic_only")

    assert prompts == []
    assert {c.sample.outcome for c in cells["symbolic_only"]} == {SampleOutcome.SOLVED}
    assert used_calls(tmp_path / "model_calls.txt") == 0


def test_the_model_alone_gets_no_portfolio_and_three_proposals(tmp_path: Path) -> None:
    setup, prompts = make_setup(tmp_path, DIRECT_PORTFOLIO[0])

    cells = run(setup, tmp_path, "llm_only")

    assert len(prompts) == 4 * 3
    assert {c.sample.outcome for c in cells["llm_only"]} == {SampleOutcome.FAILED}
    proposed = [e for e in cells["llm_only"][0].events if e.type == "proof.step.proposed"]
    assert [e.payload["tactic"] for e in proposed] == ["by wrong"] * 3


def test_a_variant_with_graph_runs_the_seed_variants_first(tmp_path: Path) -> None:
    setup, _ = make_setup(tmp_path, DIRECT_PORTFOLIO[0])

    cells = run(setup, tmp_path, "full")

    assert list(cells) == ["llm_only", "symbolic_only", "full"]
    graph = knowledge_from(cells["symbolic_only"], setup.artifacts)
    assert len(graph.objects()) == 4
    assert all(graph.statement(o.object_id) for o in graph.objects())


def test_the_variant_without_graph_is_offered_no_lemma(tmp_path: Path) -> None:
    setup, prompts = make_setup(tmp_path, DIRECT_PORTFOLIO[0])

    cells = run(setup, tmp_path, "without_graph")

    assert list(cells) == ["without_graph"]
    assert {c.offered_lemmas for c in cells["without_graph"]} == {0}
    assert prompts == []


def test_an_induction_of_the_allocation_is_counted_as_such(tmp_path: Path) -> None:
    setup, _ = make_setup(tmp_path, reply="by wrong", tasks=("g09",))
    verifier = setup.checker
    assert isinstance(verifier, ScriptedVerifier)
    verifier.valid = {"by simp", "by\n  rw [Finset.sum_range_succ, mul_add, ih]\n  ring"}

    cells = run_ablations(
        ("strategy_allocation",), ("g09",), (1,), setup, tmp_path, max_model_calls=300
    )

    solved = [c for c in cells["strategy_allocation"] if c.solved_by == INDUCTION_METHOD]
    assert solved
    assert all(c.sample.outcome is SampleOutcome.SOLVED for c in solved)
    # Algebra and contradiction each asked once before induction solved it from its portfolio.
    assert {c.sample.cost.model_calls for c in solved} == {2}


def test_stored_samples_are_not_run_again(tmp_path: Path) -> None:
    setup, _ = make_setup(tmp_path)
    first = run(setup, tmp_path, "llm_only")
    again, prompts = make_setup(tmp_path)

    second = run(again, tmp_path, "llm_only")

    assert prompts == []
    assert second == first


def test_the_call_limit_stops_before_a_sample_could_pass_it(tmp_path: Path) -> None:
    setup, prompts = make_setup(tmp_path)

    with pytest.raises(CallLimitError):
        run(setup, tmp_path, "llm_only", limit=5)

    assert len(prompts) == 3
    assert len(list((tmp_path / "cells").glob("*.json"))) == 1


def test_a_run_with_a_crashed_agent_is_not_stored(tmp_path: Path) -> None:
    setup, _ = make_setup(tmp_path, checker=Broken())

    with pytest.raises(BrokenRunError, match="no Lean"):
        run(setup, tmp_path, "symbolic_only")

    assert list((tmp_path / "cells").glob("*.json")) == []


def test_every_variant_is_evaluated_against_full(tmp_path: Path) -> None:
    setup, _ = make_setup(tmp_path, DIRECT_PORTFOLIO[0])
    cells = run(setup, tmp_path, *VARIANTS)

    results = {
        r.config.name: r for r in evaluate(cells, model="replay", checker="scripted", created=NOW)
    }
    text = markdown(list(results.values()), model="replay", checker="scripted", created=NOW)

    assert set(results) == set(VARIANTS)
    assert results["full"].against_baseline is None
    llm = results["llm_only"].against_baseline
    assert llm is not None and llm.difference_mean == -1.0
    assert results["symbolic_only"].evaluation_run.configuration["variant"] == (
        VARIANTS["symbolic_only"].model_dump(mode="json")
    )
    assert all(f"`{name}`" in text for name in VARIANTS)
    assert "F-11.17" in text
    assert "F-11.18" in text
    assert "Die Zuteilung selbst ist damit nicht geprüft" in text
    attempts = results["llm_only"].evaluation_run.attempt_ids
    assert len(attempts) == len(set(attempts)) == 4


def test_targets_are_confirmed_once_per_work_directory(tmp_path: Path) -> None:
    first = load_targets(tmp_path, [GOLDEN["g01"]])

    assert load_targets(tmp_path, [GOLDEN["g01"]]) == first


def test_a_lemma_of_another_task_is_offered_but_never_the_own_one(tmp_path: Path) -> None:
    both, _ = make_setup(tmp_path / "both", DIRECT_PORTFOLIO[0], tasks=("g01", "g03"))
    alone, _ = make_setup(tmp_path / "alone", DIRECT_PORTFOLIO[0], tasks=("g01",))

    offered = run_ablations(
        ("full",), ("g01", "g03"), (1,), both, tmp_path / "both", max_model_calls=99
    )["full"]
    own = run_ablations(("full",), ("g01",), (1,), alone, tmp_path / "alone", max_model_calls=9)

    assert any(c.offered_lemmas > 0 for c in offered)
    assert [c.offered_lemmas for c in own["full"]] == [0]


def test_a_work_directory_keeps_to_its_settings(tmp_path: Path) -> None:
    setup, _ = make_setup(tmp_path, DIRECT_PORTFOLIO[0])
    run(setup, tmp_path, "symbolic_only")

    with pytest.raises(ValueError, match="other settings"):
        run(replace(setup, model_name="other"), tmp_path, "symbolic_only")


def test_a_step_with_two_reused_lemmas_counts_once() -> None:
    step = uuid4()
    sources = [{"kind": "VERIFIER", "identifier": f"knowledge:{uuid4()}"} for _ in range(2)]
    events = [
        SimpleNamespace(type="proof.step.proposed", payload={"step_id": step, "sources": sources}),
        SimpleNamespace(type="proof.step.verified", payload={"step_id": step}),
    ]

    assert _reusing_steps(events) == 1  # type: ignore[arg-type]
