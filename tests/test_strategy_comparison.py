"""Strategy comparison under a fixed budget (F-11.10)."""

from pathlib import Path
from uuid import UUID, uuid4

import pytest

from mathlab.agents.strategy_agents import ALGEBRA_METHOD, CONTRADICTION_METHOD, INDUCTION_METHOD
from mathlab.benchmarks.benchmark_metrics import SampleOutcome
from mathlab.benchmarks.golden_suite import confirm_task
from mathlab.benchmarks.strategy_comparison import (
    CATALOGUE,
    StrategyResult,
    compare_strategies,
    markdown,
)
from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.contracts import RequestContext, VerifyRequest, VerifyResponse
from mathlab.core.event_types import LemmaVerified, ProofStepVerified
from mathlab.core.target import ConfirmedStatement
from mathlab.engines.lean_check import TOOLCHAIN
from mathlab.methods.registry import MethodRegistry
from mathlab.model_adapter import FakeModelAdapter
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.permissions import AgentRole
from mathlab.problems.golden import GoldenTask, load_golden
from mathlab.proofs.lemmas import LemmaTargets
from test_tactic_generator import NOW, ScriptedVerifier

GOLDEN = {t.id: t for t in load_golden().tasks}
BUDGET = AttemptBudget(model_calls=1, tokens=None, runtime_seconds=60)


class Recorder:
    """Stand-in for the Verification Agent: records what the strategy handed back as verified."""

    role = AgentRole.VERIFICATION
    version = "0"

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        step = UUID(str(task.input["step_id"]))
        if task.input.get("kind") == "LEMMA":
            ctx.emit("lemma.verified", LemmaVerified(lemma_id=step, verification_result_id=uuid4()))
        else:
            ctx.emit(
                "proof.step.verified",
                ProofStepVerified(
                    step_id=step, verification_result_id=uuid4(), state_after_fingerprint=None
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


class ByTheorem(ScriptedVerifier):
    """Accepts a proof only for the theorem it is listed under."""

    def __init__(self, **valid: str) -> None:
        super().__init__()
        self.by_name = valid

    async def verify(self, request: VerifyRequest, ctx: RequestContext) -> VerifyResponse:
        self.valid = {self.by_name.get(request.lean_code.split()[1], "")}
        return await super().verify(request, ctx)


def run(tasks: list[GoldenTask], samples: int = 1, **valid: str) -> dict[str, StrategyResult]:
    registry = MethodRegistry()
    registry.load_directory(CATALOGUE)
    targets: dict[str, ConfirmedStatement] = {}

    def target(task: GoldenTask) -> ConfirmedStatement:
        targets[task.id] = confirm_task(task, NOW)
        return targets[task.id]

    checker = ByTheorem(**valid)
    results = compare_strategies(
        tasks,
        target,
        lambda task: FakeModelAdapter(["by rfl"]),
        checker,
        (LemmaTargets(TOOLCHAIN), checker),
        Recorder,
        budget=BUDGET,
        model_name="replay",
        registry=registry,
        samples=samples,
        clock=lambda: NOW,
        monotonic=iter(range(1000)).__next__,
    )
    return {r.method: r for r in results}


def test_every_strategy_runs_every_task_under_the_same_budget() -> None:
    tasks = [GOLDEN["g01"], GOLDEN["g09"], GOLDEN["g19"]]
    # "by ring" closes g01 for algebra; "by simp" closes the induction base, nothing the step.
    results = run(tasks, g01="by ring", g09_base="by simp")
    assert set(results) == {ALGEBRA_METHOD, CONTRADICTION_METHOD, INDUCTION_METHOD}
    algebra, contradiction, induction = (
        results[ALGEBRA_METHOD],
        results[CONTRADICTION_METHOD],
        results[INDUCTION_METHOD],
    )
    assert all(r.report.budget == BUDGET for r in results.values())
    assert algebra.outcomes == {
        "g01": SampleOutcome.SOLVED,
        "g09": SampleOutcome.FAILED,
        "g19": SampleOutcome.FAILED,
    }
    assert set(contradiction.outcomes.values()) == {SampleOutcome.FAILED}
    # Only one of two obligations is verified: the induction did not solve g09.
    assert induction.outcomes["g09"] is SampleOutcome.FAILED
    # g01 has no natural-number variable: not applicable, no run and no cost.
    g01 = induction.samples[0]
    assert g01.outcome is SampleOutcome.FAILED and g01.cost.model_calls == 0
    assert algebra.evaluation_run.configuration["method"] == ALGEBRA_METHOD


def test_an_induction_counts_as_solved_when_both_obligations_are_verified() -> None:
    step = "by\n  rw [Finset.sum_range_succ, mul_add, ih]\n  ring"
    results = run([GOLDEN["g09"]], g09_base="by simp", g09_step=step)
    induction = results[INDUCTION_METHOD]
    assert induction.outcomes == {"g09": SampleOutcome.SOLVED}
    assert induction.report.success_rate == 1.0


def test_the_report_names_budget_checker_and_every_cell() -> None:
    results = list(run([GOLDEN["g01"], GOLDEN["g20"]], g01="by ring").values())
    text = markdown(results, ["g01", "g20"], "Lean test", NOW)
    assert "1 Modellaufruf(e) je Teilziel" in text and "Lean test" in text
    assert "| `proof.algebra.manipulation` | 1/2 | 0.50 |" in text
    assert "| g01 | gelöst | — | — |" in text


def test_a_budget_without_model_calls_is_rejected() -> None:
    with pytest.raises(ValueError, match="model call"):
        compare_strategies(
            [GOLDEN["g01"]],
            lambda task: confirm_task(task, NOW),
            lambda task: FakeModelAdapter(["by rfl"]),
            ScriptedVerifier(),
            (LemmaTargets(TOOLCHAIN), ScriptedVerifier()),
            Recorder,
            budget=BUDGET.model_copy(update={"model_calls": 0}),
            model_name="replay",
            registry=MethodRegistry(),
        )


def test_the_report_of_the_m2_comparison_is_checked_in() -> None:
    report = Path(__file__).parents[1] / "benchmarks" / "reports" / "strategy-comparison-m2"
    assert (report / "README.md").is_file()
    for method in (ALGEBRA_METHOD, CONTRADICTION_METHOD, INDUCTION_METHOD):
        assert (report / f"{method}.json").is_file()
