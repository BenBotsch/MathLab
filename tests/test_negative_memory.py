"""Known dead ends appear as warnings in retrieval answers (ARCH §11.5; F-10.08)."""

from typing import Any
from uuid import UUID, uuid4

from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.knowledge.knowledge_agent import KnowledgeAgent, KnowledgeInput
from mathlab.knowledge.negative_evidence import rebuild_negative_evidence
from mathlab.knowledge.negative_memory import DeadEndQuery, dead_ends
from mathlab.testing.events import Log, attempt_finished, attempt_started, sample_setup
from mathlab.testing.knowledge import FakeSource

NAT = "\N{DOUBLE-STRUCK CAPITAL N}"
GOAL = f"\N{FOR ALL} a b : {NAT}, a + b = b + a"
METHOD = "proof.induction.natural_numbers"
BUDGET = {"model_calls": 20, "tokens": 5000, "runtime_seconds": 60.0}


def scene() -> tuple[Log, UUID, UUID, str]:
    """A classified problem whose statement has one failed induction attempt."""
    log = Log()
    problem, statement = uuid4(), uuid4()
    log.add(
        "problem.classified",
        {
            "problem_id": str(problem),
            "domain": "number_theory",
            "methods": [METHOD],
            "complexity": 1,
            "classifier": "rules",
            "classifier_version": "1",
        },
    )
    attempt = uuid4()
    started = attempt_started(
        attempt,
        problem_id=str(problem),
        formal_statement_id=str(statement),
        strategy_id=METHOD,
        setup=sample_setup() | {"budget": BUDGET},
    )
    log.add("proof.attempt.started", started)
    log.add("proof.attempt.finished", attempt_finished(attempt, stop_reason="budget_exhausted"))
    model = started["setup"]["model"]
    return log, attempt, statement, f"{model['name']}@{model['version']}"


def query(statement: UUID, model: str, **overrides: Any) -> DeadEndQuery:
    fields: dict[str, Any] = {
        "problem_class": "number_theory",
        "statement_id": statement,
        "model": model,
        "budget": AttemptBudget(**BUDGET),
    }
    return DeadEndQuery(**(fields | overrides))


def test_retrieval_for_a_goal_with_a_known_dead_end_warns() -> None:
    log, attempt, statement, model = scene()
    agent = KnowledgeAgent(FakeSource(), negative=lambda: rebuild_negative_evidence(log.events))

    found = agent.lookup(KnowledgeInput(goal=GOAL, context=query(statement, model)))

    (warn,) = found.warnings
    assert (warn.attempt_id, warn.method, warn.stop_reason) == (
        attempt,
        METHOD,
        "budget_exhausted",
    )
    assert METHOD in warn.message
    assert agent.lookup(KnowledgeInput(goal=GOAL)).warnings == ()


def test_warnings_are_filtered_by_context() -> None:
    log, _, statement, model = scene()
    evidence = rebuild_negative_evidence(log.events)
    assert len(dead_ends(evidence, query(statement, model, method=METHOD))) == 1
    larger = AttemptBudget(**(BUDGET | {"model_calls": 40}))
    others: list[DeadEndQuery] = [
        query(statement, model, budget=larger),
        query(uuid4(), model),
        query(statement, "other@1"),
        query(statement, model, problem_class="algebra"),
        query(statement, model, method="proof.cases"),
    ]
    for other in others:
        assert dead_ends(evidence, other) == (), other
