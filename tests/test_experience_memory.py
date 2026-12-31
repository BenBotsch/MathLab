"""Experience across tasks (F-25.11): extraction, frozen memory, search and the prompt."""

import asyncio
import json
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from mathlab.agents.tactic_generator import VERIFICATION_AGENT, TacticGenerator
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.contracts import EngineUnavailableError
from mathlab.core.entities import VariantKind
from mathlab.core.failures import FailureClass
from mathlab.core.fingerprint import parse_term
from mathlab.core.run import OperatingMode, Run, RunBudget, RunStatus
from mathlab.knowledge.experience_memory import (
    MIN_ENTRY_CHARS,
    ExperienceEntry,
    ExperienceKind,
    ExperienceLimits,
    ExperienceRecall,
    FrozenMemory,
    experience_from_events,
    freeze,
)
from mathlab.knowledge.knowledge_ingest import statement_text
from mathlab.model_adapter import FakeModelAdapter
from mathlab.orchestrator import AgentTask, Orchestrator
from mathlab.problems.problem_variants import (
    VARIANT_CREATED,
    ProblemVariantProjection,
    new_variant,
    variant_payload,
)
from mathlab.testing.events import (
    Log,
    attempt_started,
    step_proposed,
    step_rejected,
    step_verified,
)
from mathlab.testing.untrusted import inside_data, outside_data
from test_tactic_generator import (
    NOW,
    MemorySink,
    ScriptedVerifier,
    VerificationStub,
    confirmed,
    solve,
)

BUDGET = AttemptBudget(model_calls=1, tokens=None, runtime_seconds=600)
TARGET = confirmed("theorem target (a b : Nat) : a + b = b + a")
COMM = "theorem mul_comm_two (x y : Nat) : x * y = y * x"
LE = "theorem le_add (n m : Nat) : n ≤ n + m"
SUCC = "theorem succ_pos (n : Nat) : 0 < n + 1"
FAILED_PROOF = """by
  intro x y
  have secretHelper : x * y = y * x := Nat.mul_comm_secret x y
  -- simp_all would be a comment
  simp [secretHelper]
  omega"""
MESSAGE = "error: type mismatch\n  secretHelper\nhas type\n  x * y = y * x"


class WordEmbedder:
    """Deterministic embedder: one dimension per symbol of interest."""

    def __init__(self, model: str = "words@1") -> None:
        self.model = model
        self.calls: list[list[str]] = []

    def model_id(self) -> str:
        return self.model

    def embed(self, texts: Sequence[str], *, query: bool = False) -> list[list[float]]:
        self.calls.append(list(texts))
        return [[float(t.count(s)) + 0.01 for s in ("+", "*", "≤", "<")] for t in texts]


def judged(
    log: Log,
    statement: str,
    proof: str,
    *,
    message: str | None = MESSAGE,
    problem_id: UUID | None = None,
    model: str = "model-a",
) -> UUID:
    """Append one checked proposal to ``log``; verified if ``message`` is ``None``."""
    node, step = uuid4(), uuid4()
    envelope: dict[str, Any] = {"proof_node_id": node, "agent_id": "tactic"}
    log.add("proof.goal.created", {"proof_node_id": str(node), "goal": statement}, **dict(envelope))
    log.add(
        "usage.recorded",
        {
            "agent_id": "tactic",
            "execution_id": str(uuid4()),
            "operation": "model.complete",
            "model": model,
        },
        agent_id="tactic",
    )
    log.add(
        "proof.step.proposed",
        step_proposed(step, uuid4(), tactic=proof, raw_response=proof),
        problem_id=problem_id,
        **dict(envelope),
    )
    if message is None:
        log.add("proof.step.verified", step_verified(step, uuid4()))
    else:
        log.add("proof.step.rejected", step_rejected(step, message=message), **dict(envelope))
    return step


def entries(*statements: tuple[str, str, str | None], **kwargs: Any) -> list[ExperienceEntry]:
    log = Log()
    for statement, proof, message in statements:
        judged(log, statement, proof, message=message, **kwargs)
    return list(experience_from_events(log.events, budget=BUDGET))


def memory_of(*statements: tuple[str, str, str | None], **kwargs: Any) -> FrozenMemory:
    return freeze(entries(*statements, **kwargs), WordEmbedder())


def recall(memory: FrozenMemory, **kwargs: Any) -> ExperienceRecall:
    return ExperienceRecall(memory, WordEmbedder(), **kwargs)


# AC1: entries from events, without a model call


def test_a_failure_names_approach_class_cause_and_condition_but_not_the_proof() -> None:
    (failure,) = entries((COMM, FAILED_PROOF, MESSAGE))

    assert failure.kind is ExperienceKind.FAILURE
    assert failure.statement == "∀ (x y : Nat), x * y = y * x"
    assert failure.approach == ("intro", "have", "simp", "omega")
    assert failure.failure_class is FailureClass.TYPE_ERROR
    assert failure.cause == "type mismatch"
    assert (failure.model, failure.budget) == ("model-a", BUDGET)
    text = failure.render(800)
    for part in (
        "x * y = y * x",
        "intro, have, simp, omega",
        "TYPE_ERROR: type mismatch",
        "model model-a; budget 1 model calls, 600 s, tokens unlimited",
    ):
        assert part in text
    assert "secretHelper" not in text
    assert "mul_comm_secret" not in text
    assert "mul_comm_two" not in text


def test_a_success_names_statement_and_supporting_steps() -> None:
    proof = "by\n  intro x y\n  -- commutativity\n  exact Nat.mul_comm x y"
    (success,) = entries((COMM, proof, None))

    assert success.kind is ExperienceKind.SUCCESS
    assert success.steps == "exact Nat.mul_comm x y"
    assert "x * y = y * x" in success.render(800)
    assert "exact Nat.mul_comm x y" in success.render(800)


def test_the_events_of_a_real_generator_run_give_the_failure() -> None:
    _, sink, _ = solve(
        FakeModelAdapter(["by ring"]),
        ScriptedVerifier(),
        confirmed(COMM),
        max_proposals=1,
    )

    (failure,) = experience_from_events(sink.events, budget=BUDGET)

    assert failure.approach == ("ring",)
    assert failure.cause == "linarith failed"
    assert failure.model == "claude-haiku-5-5"
    assert failure.problem_id == confirmed(COMM).problem_id


def test_the_recorded_attempt_gives_budget_and_model_and_lemma_verification_counts() -> None:
    log = Log()
    node, step, attempt_id = uuid4(), uuid4(), uuid4()
    log.add("proof.attempt.started", attempt_started(attempt_id))
    log.add("proof.goal.created", {"proof_node_id": str(node), "goal": LE}, proof_node_id=node)
    log.add(
        "proof.step.proposed",
        step_proposed(step, attempt_id, tactic="by omega", raw_response="by omega"),
        proof_node_id=node,
    )
    log.add("lemma.verified", {"lemma_id": str(node), "verification_result_id": str(uuid4())})

    (success,) = experience_from_events(log.events)

    assert success.steps == "omega"
    assert success.model == "local_prover"
    assert success.budget == AttemptBudget(model_calls=20, tokens=None, runtime_seconds=60)


def test_a_withdrawn_success_and_a_failed_fixed_candidate_give_no_entry() -> None:
    log = Log()
    node, step, result = uuid4(), uuid4(), uuid4()
    log.add("proof.goal.created", {"proof_node_id": str(node), "goal": LE}, proof_node_id=node)
    log.add(
        "proof.step.proposed",
        step_proposed(step, uuid4(), tactic="by omega", raw_response="by omega"),
        proof_node_id=node,
    )
    log.add("proof.step.verified", step_verified(step, result))
    log.add(
        "proof.verification.revoked",
        {
            "verification_result_id": str(result),
            "artifact": "sha256:" + "1" * 64,
            "recheck": "sha256:" + "2" * 64,
            "reason": "checker defect",
        },
    )
    candidate = uuid4()
    log.add(
        "proof.step.proposed",
        step_proposed(candidate, uuid4(), tactic="by simp", raw_response=""),
        proof_node_id=node,
    )
    log.add("proof.step.rejected", step_rejected(candidate), proof_node_id=node)

    assert experience_from_events(log.events, budget=BUDGET) == ()


def test_a_rejected_lemma_counts_against_the_proposal_on_its_node() -> None:
    log = Log()
    node, step = uuid4(), uuid4()
    log.add("proof.goal.created", {"proof_node_id": str(node), "goal": LE}, proof_node_id=node)
    log.add(
        "proof.step.proposed",
        step_proposed(step, uuid4(), tactic="by omega", raw_response="by omega"),
        proof_node_id=node,
    )
    log.add("proof.step.verified", step_verified(step, uuid4()))
    log.add("proof.step.rejected", step_rejected(node, message=MESSAGE), proof_node_id=node)

    (failure,) = experience_from_events(log.events, budget=BUDGET)

    assert failure.kind is ExperienceKind.FAILURE
    assert failure.step_id == step


def test_a_failure_without_any_budget_is_refused() -> None:
    log = Log()
    judged(log, COMM, "by ring")

    with pytest.raises(ValueError, match="budget"):
        experience_from_events(log.events)


# AC2: frozen memory with a hash


def test_the_hash_names_the_content_and_survives_saving(tmp_path: Path) -> None:
    found = entries((COMM, "by ring", None), (LE, "by simp", MESSAGE))
    memory = freeze(found, WordEmbedder())
    path = tmp_path / "memory.json"

    memory.save(path)

    assert FrozenMemory.load(path, expected_hash=memory.content_hash) == memory
    assert freeze(reversed(found), WordEmbedder()).content_hash == memory.content_hash
    assert freeze(found[:1], WordEmbedder()).content_hash != memory.content_hash
    assert freeze(found, WordEmbedder("words@2")).content_hash != memory.content_hash
    assert list(tmp_path.iterdir()) == [path]


def test_a_changed_file_and_another_memory_are_refused(tmp_path: Path) -> None:
    memory = memory_of((COMM, "by ring", None))
    path = tmp_path / "memory.json"
    memory.save(path)
    with pytest.raises(ValueError, match="another memory"):
        FrozenMemory.load(path, expected_hash="sha256:" + "0" * 64)

    data = json.loads(path.read_text(encoding="utf-8"))
    data["memory"]["entries"][0]["steps"] = "decide"
    path.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(ValueError, match="hash does not match"):
        FrozenMemory.load(path)


def test_a_run_on_the_frozen_memory_changes_neither_hash_nor_file(tmp_path: Path) -> None:
    path = tmp_path / "memory.json"
    memory_of((COMM, "by ring", None), (LE, "by simp", MESSAGE)).save(path)
    before = path.read_bytes()
    memory = FrozenMemory.load(path)
    old_hash = memory.content_hash

    _, sink, _ = solve(
        FakeModelAdapter(["by omega"]), ScriptedVerifier(), TARGET, experience=recall(memory)
    )

    (event,) = sink.of("knowledge.experience.recalled")
    assert len(event["entries"]) == 2
    assert memory.content_hash == old_hash
    assert path.read_bytes() == before


def test_another_embedder_than_the_one_of_the_memory_is_refused() -> None:
    memory = memory_of((COMM, "by ring", None))

    with pytest.raises(ValueError, match="embedded with words@1"):
        ExperienceRecall(memory, WordEmbedder("words@2")).find(TARGET.lean_code)


# AC3: bounded search without the target itself


def many() -> FrozenMemory:
    statements = [
        "theorem a1 (n : Nat) : n + 0 = n",
        "theorem a2 (n : Nat) : n * 1 = n",
        "theorem a3 (n : Nat) : n ≤ n + 1",
        SUCC,
    ]
    return memory_of(
        *[(s, "by omega", None) for s in statements],
        *[(s, "by ring", MESSAGE) for s in statements],
    )


@pytest.mark.parametrize(("successes", "failures"), [(0, 0), (2, 2), (4, 0), (0, 4), (9, 9)])
def test_each_kind_is_limited(successes: int, failures: int) -> None:
    found = recall(many(), limits=ExperienceLimits(successes, failures)).find(TARGET.lean_code)

    kinds = [e.kind for e in found]
    assert kinds == [ExperienceKind.SUCCESS] * min(successes, 4) + [ExperienceKind.FAILURE] * min(
        failures, 4
    )


def test_the_most_similar_statements_come_first_one_per_statement() -> None:
    near = "theorem near (a : Nat) : a + 1 + 2 = 2 + 1 + a"
    far = "theorem far (a : Nat) : a * a * a * a = a ^ 4"
    memory = memory_of(
        (near, "by ring", MESSAGE),
        (near, "by simp", MESSAGE),
        (far, "by omega", MESSAGE),
    )

    found = recall(memory, limits=ExperienceLimits(0, 2)).find(TARGET.lean_code)

    assert ["a + 1 + 2" in e.text for e in found] == [True, False]
    assert found[0].similarity > found[1].similarity


def test_the_same_and_structurally_equal_statements_are_left_out() -> None:
    memory = memory_of(
        (TARGET.lean_code, "by ring", None),
        ("theorem renamed (p q : Nat) : p + q = q + p", "by ring", MESSAGE),
        (COMM, "by ring", None),
    )

    found = recall(memory).find(TARGET.lean_code)

    assert [e.kind for e in found] == [ExperienceKind.SUCCESS]
    assert "x * y" in found[0].text


CONTEXT = "open Real\nopen Nat\n\n"


@pytest.mark.parametrize(
    ("known", "asked"),
    [
        (
            CONTEXT + "theorem a (x y : Nat) : x + y = y + x",
            CONTEXT + "theorem b (p q : Nat) : p + q = q + p",
        ),
        (
            "theorem a (x y : Nat) : x + y = y + x",
            CONTEXT + "theorem b (p q : Nat) : p + q = q + p",
        ),
        (
            "theorem a (x y : \N{DOUBLE-STRUCK CAPITAL N}) : x + y = y + x",
            "theorem b (p q : Nat) : q + p = p + q",
        ),
        (
            "theorem a (x y : Nat) : x + y = y + x",
            "theorem b (p q : \N{DOUBLE-STRUCK CAPITAL N}) : q + p = p + q",
        ),
    ],
    ids=["context", "context-on-one-side", "unicode-in-memory", "unicode-in-target"],
)
def test_neither_context_nor_spelling_hides_an_equal_structure(known: str, asked: str) -> None:
    memory = memory_of((known, "by ring", None), (COMM, "by ring", None))

    found = recall(memory).find(asked)

    assert len(found) == 1
    assert "x * y" in found[0].text


def test_renaming_does_not_hide_a_statement_outside_the_fingerprint_parser() -> None:
    known = "theorem pair (n : Nat) (h\u2080 : 0 < n) : (⟨n, n⟩ : Nat \u00d7 Nat).1 = n"
    asked = (
        "theorem other (m : \N{DOUBLE-STRUCK CAPITAL N}) (pos : 0 < m) : "
        "(⟨m, m⟩ : \N{DOUBLE-STRUCK CAPITAL N} \u00d7 Nat).1 = m"
    )
    memory = memory_of((known, "by rfl", None), (COMM, "by ring", None))

    found = recall(memory).find(asked)

    assert len(found) == 1
    assert "x * y" in found[0].text


def test_a_statement_outside_the_fingerprint_parser_is_compared_by_its_text() -> None:
    unread = "theorem pair (n : Nat) : (⟨n, n⟩ : Nat \u00d7 Nat).1 = n"
    memory = memory_of((unread, "by rfl", None), (COMM, "by ring", None))
    assert [e.structure for e in memory.entries if "⟨n, n⟩" in e.statement] == [None]

    found = recall(memory).find("theorem other  (n : Nat) :  (⟨n, n⟩ : Nat \u00d7 Nat).1 = n")

    assert len(found) == 1
    assert "x * y" in found[0].text


def test_entries_of_the_target_problem_and_its_variants_are_left_out() -> None:
    own = uuid4()
    log = Log()
    judged(log, LE, "by omega", message=None, problem_id=own)
    judged(log, SUCC, "by omega", message=None, problem_id=uuid4())
    judged(log, COMM, "by ring", message=None, problem_id=uuid4())
    memory = freeze(experience_from_events(log.events, budget=BUDGET), WordEmbedder())
    variants = ProblemVariantProjection()
    record = new_variant(
        id=uuid4(),
        created_at=NOW,
        problem_id=own,
        kind=VariantKind.GENERALIZATION,
        description="the successor case",
        informal_statement="zero is below every successor",
        statement=parse_term(statement_text(SUCC)),
    )
    events = Log()
    variants.apply(events.add(VARIANT_CREATED, variant_payload(record)))

    plain = recall(memory, problem_id=own).find(TARGET.lean_code)
    linked = recall(memory, problem_id=own, variants=variants).find(TARGET.lean_code)

    assert len(plain) == 2
    assert len(linked) == 1
    assert "x * y" in linked[0].text


def test_the_smallest_length_limit_keeps_statement_cause_and_condition() -> None:
    long = "theorem long (n : Nat) : " + " + ".join(["n"] * 400) + " = 400 * n"
    tactics = ["linear_combination", "interval_cases", "infer_instance", "noncomm_ring"]
    proof = "by\n" + "\n".join(f"  {name}" for name in tactics * 4)
    steps = "by\n" + "\n".join(f"  rw [Nat.add_comm {i}]" for i in range(200))
    memory = memory_of(
        (long, steps, None), (long, proof, "error: " + "x" * 900), model="model-" + "m" * 300
    )
    limits = ExperienceLimits(max_entry_chars=MIN_ENTRY_CHARS)

    success, failure = recall(memory, limits=limits).find(TARGET.lean_code)

    assert len(success.text) <= MIN_ENTRY_CHARS
    assert len(failure.text) <= MIN_ENTRY_CHARS
    assert "Steps that proved it:\nrw [Nat.add_comm 0]" in success.text
    assert success.text.endswith("]\n…")
    assert "n + n + n + n + n" in failure.text
    assert "Approach that failed: linear_combination" in failure.text
    assert "Failure: " in failure.text
    assert "x" * 100 in failure.text
    assert failure.text.endswith("budget 1 model calls, 600 s, tokens unlimited")


def test_a_statement_that_is_no_theorem_gets_nothing() -> None:
    assert recall(many()).find("⊢ a + b = b + a") == ()


@pytest.mark.parametrize("kwargs", [{"successes": -1}, {"max_entry_chars": 599}])
def test_limits_are_checked(kwargs: dict[str, int]) -> None:
    with pytest.raises(ValueError):
        replace(ExperienceLimits(), **kwargs)


# AC4: the Tactic Generator


def prompts_of(experience: ExperienceRecall | None, **kwargs: Any) -> tuple[list[str], MemorySink]:
    prompts: list[str] = []

    def reply(prompt: str) -> str:
        prompts.append(prompt)
        return "by omega"

    if experience is not None:
        kwargs["experience"] = experience
    _, sink, _ = solve(FakeModelAdapter(reply), ScriptedVerifier(), TARGET, **kwargs)
    return prompts, sink


def test_without_a_memory_the_prompt_is_unchanged() -> None:
    prompts, sink = prompts_of(None, max_proposals=1)

    assert prompts == [f"Prove this Lean 4 theorem:\n\n{TARGET.lean_code}\n"]
    assert sink.of("knowledge.experience.recalled") == []


def test_entries_are_in_every_prompt_as_data_and_in_the_log() -> None:
    memory = memory_of((COMM, "by ring", None), (LE, "by simp", MESSAGE))

    prompts, sink = prompts_of(recall(memory), max_proposals=2)

    (event,) = sink.of("knowledge.experience.recalled")
    assert event["memory_hash"] == memory.content_hash
    assert event["embedder"] == "words@1"
    assert (event["successes_requested"], event["failures_requested"]) == (2, 2)
    assert [e["kind"] for e in event["entries"]] == ["SUCCESS", "FAILURE"]
    assert len(prompts) == 2
    for prompt in prompts:
        for entry in event["entries"]:
            assert entry["text"] in inside_data(prompt)
            assert entry["text"] not in outside_data(prompt)
    types = [e.type for e in sink.events]
    assert types.index("knowledge.experience.recalled") < types.index("proof.step.proposed")


def test_an_empty_search_leaves_the_prompt_unchanged_and_is_logged() -> None:
    memory = memory_of((TARGET.lean_code, "by ring", None))

    prompts, sink = prompts_of(recall(memory), max_proposals=1)

    assert prompts == [f"Prove this Lean 4 theorem:\n\n{TARGET.lean_code}\n"]
    (event,) = sink.of("knowledge.experience.recalled")
    assert event["entries"] == []


def test_nothing_is_recalled_when_no_model_is_asked() -> None:
    _, sink, _ = solve(
        FakeModelAdapter(["unused"]),
        ScriptedVerifier(),
        TARGET,
        experience=recall(memory_of((COMM, "by ring", None))),
        max_proposals=0,
    )

    assert sink.of("knowledge.experience.recalled") == []


def test_a_search_that_fails_ends_the_task_instead_of_dropping_the_memory() -> None:
    class Down(WordEmbedder):
        def embed(self, texts: Sequence[str], *, query: bool = False) -> list[list[float]]:
            raise EngineUnavailableError("embedder down")

    memory = memory_of((COMM, "by ring", None))
    model = FakeModelAdapter(["by omega"])
    sink, stub = MemorySink(), VerificationStub()
    run = Run(
        id=uuid4(),
        version=1,
        created_at=NOW,
        problem_id=TARGET.problem_id,
        mode=OperatingMode.BLIND_REDISCOVERY,
        budget=RunBudget(max_model_calls=10, max_runtime_seconds=900),
    )
    generator = TacticGenerator(
        model,
        ScriptedVerifier(),
        model_name="claude-haiku-5-5",
        experience=ExperienceRecall(memory, Down()),
    )
    task = AgentTask(
        task_id="t1",
        agent_id="tactic",
        input={
            "statement_id": str(TARGET.id),
            "statement_hash": TARGET.statement_hash,
            "lean_statement": TARGET.lean_code,
            "attempt_id": str(uuid4()),
        },
    )
    orchestrator = Orchestrator(run, sink, {"tactic": generator, VERIFICATION_AGENT: stub})

    status = asyncio.run(orchestrator.execute([task]))

    assert status is RunStatus.COMPLETED
    assert "FAILED" in [e["status"] for e in sink.of("agent.status.changed")]
    assert model.calls == 0
    assert sink.of("knowledge.experience.recalled") == []
