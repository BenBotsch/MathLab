"""Successful strategies are recalled by problem class and budget (ARCH §11.5; F-10.07)."""

from typing import Any
from uuid import UUID, uuid4

from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.knowledge.positive_memory import rebuild_positive_memory, successful_strategies
from mathlab.testing.events import Log, attempt_finished, attempt_started, sample_setup

METHOD = "proof.induction.natural_numbers"
BUDGET = {"model_calls": 20, "tokens": 5000, "runtime_seconds": 60.0}


def classify(log: Log, problem: UUID, domain: str) -> None:
    log.add(
        "problem.classified",
        {
            "problem_id": str(problem),
            "domain": domain,
            "methods": [METHOD],
            "complexity": 1,
            "classifier": "rules",
            "classifier_version": "1",
        },
    )


def attempt(
    log: Log,
    problem: UUID,
    *,
    method: str = METHOD,
    budget: dict[str, Any] = BUDGET,
    proved: bool = True,
) -> UUID:
    attempt_id = uuid4()
    log.add(
        "proof.attempt.started",
        attempt_started(
            attempt_id,
            problem_id=str(problem),
            formal_statement_id=str(uuid4()),
            strategy_id=method,
            setup=sample_setup() | {"budget": budget},
        ),
    )
    if proved:
        log.add(
            "proof.completed",
            {"attempt_id": str(attempt_id), "verification_result_id": str(uuid4())},
        )
    log.add("proof.attempt.finished", attempt_finished(attempt_id, stop_reason="done"))
    return attempt_id


def test_successful_strategy_is_found_by_problem_class_and_budget() -> None:
    log = Log()
    number_theory, algebra = uuid4(), uuid4()
    classify(log, number_theory, "number_theory")
    classify(log, algebra, "algebra")
    cheap = attempt(log, number_theory)
    expensive = attempt(log, number_theory, method="proof.cases", budget=BUDGET | {"tokens": None})
    attempt(log, algebra)
    attempt(log, number_theory, method="proof.contradiction", proved=False)

    memory = rebuild_positive_memory(log.events)

    found = successful_strategies(memory, "number_theory", AttemptBudget(**BUDGET))
    assert [(s.attempt_id, s.context.method) for s in found] == [(cheap, METHOD)]
    assert found[0].context.budget == AttemptBudget(**BUDGET)
    assert found[0].verification_result_id is not None
    unlimited = AttemptBudget(**(BUDGET | {"tokens": None}))
    assert {s.attempt_id for s in successful_strategies(memory, "number_theory", unlimited)} == {
        cheap,
        expensive,
    }
    smaller = AttemptBudget(**(BUDGET | {"model_calls": 5}))
    assert successful_strategies(memory, "number_theory", smaller) == ()


def test_unverified_or_unclassified_attempts_are_not_remembered() -> None:
    log = Log()
    problem = uuid4()
    attempt(log, problem)  # verified but unclassified
    classified = uuid4()
    classify(log, classified, "number_theory")
    attempt(log, classified, proved=False)
    log.add("proof.attempt.started", attempt_started(uuid4(), problem_id=str(classified)))

    memory = rebuild_positive_memory(log.events)

    assert len(memory) == 1 and memory[0].context.problem_class is None
    assert successful_strategies(memory, "number_theory", AttemptBudget(**BUDGET)) == ()
