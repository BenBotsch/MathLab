"""Negative evidence counts only in the context it arose in (ARCH §9.3; F-09.04)."""

from typing import Any
from uuid import UUID, uuid4

import pytest

from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.knowledge.negative_evidence import (
    FailureContext,
    NegativeEvidence,
    rebuild_negative_evidence,
    relevant,
)
from mathlab.testing.events import Log, attempt_finished, attempt_started, sample_setup

METHOD = "proof.induction.natural_numbers"
BUDGET = {"model_calls": 20, "tokens": 5000, "runtime_seconds": 60.0}


def classify(log: Log, problem: UUID, domain: str = "number_theory") -> None:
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


def failed_attempt(
    log: Log, problem: UUID, statement: UUID, budget: dict[str, Any] = BUDGET
) -> UUID:
    attempt = uuid4()
    log.add(
        "proof.attempt.started",
        attempt_started(
            attempt,
            problem_id=str(problem),
            formal_statement_id=str(statement),
            strategy_id=METHOD,
            setup=sample_setup() | {"budget": budget},
        ),
    )
    log.add("proof.attempt.finished", attempt_finished(attempt, stop_reason="budget_exhausted"))
    return attempt


@pytest.fixture
def scene() -> tuple[NegativeEvidence, FailureContext]:
    log = Log()
    problem, statement = uuid4(), uuid4()
    classify(log, problem)
    attempt = failed_attempt(log, problem, statement)
    (evidence,) = rebuild_negative_evidence(log.events)
    assert evidence.attempt_id == attempt and evidence.stop_reason == "budget_exhausted"
    return evidence, evidence.context


def test_failure_keeps_its_context(scene: tuple[NegativeEvidence, FailureContext]) -> None:
    _, context = scene
    model = sample_setup()["model"]
    assert context.problem_class == "number_theory" and context.method == METHOD
    assert context.model == f"{model['name']}@{model['version']}"
    assert context.budget == AttemptBudget(**BUDGET)


def test_evidence_applies_to_the_same_or_a_smaller_budget(
    scene: tuple[NegativeEvidence, FailureContext],
) -> None:
    evidence, context = scene
    smaller = AttemptBudget(model_calls=10, tokens=1000, runtime_seconds=30.0)
    assert relevant([evidence], context) == (evidence,)
    assert relevant([evidence], context.model_copy(update={"budget": smaller})) == (evidence,)


@pytest.mark.parametrize(
    "budget",
    [
        {"model_calls": 40, "tokens": 5000, "runtime_seconds": 60.0},
        {"model_calls": 20, "tokens": 9000, "runtime_seconds": 60.0},
        {"model_calls": 20, "tokens": None, "runtime_seconds": 60.0},
        {"model_calls": 20, "tokens": 5000, "runtime_seconds": 120.0},
    ],
)
def test_a_larger_budget_is_not_ruled_out(
    scene: tuple[NegativeEvidence, FailureContext], budget: dict[str, Any]
) -> None:
    evidence, context = scene
    planned = context.model_copy(update={"budget": AttemptBudget(**budget)})
    assert relevant([evidence], planned) == ()


@pytest.mark.parametrize(
    "change",
    [
        {"problem_class": "analysis"},
        {"method": "proof.contradiction"},
        {"statement_id": uuid4()},
        {"model": "other@1"},
    ],
)
def test_other_context_is_not_ruled_out(
    scene: tuple[NegativeEvidence, FailureContext], change: dict[str, Any]
) -> None:
    evidence, context = scene
    assert relevant([evidence], context.model_copy(update=change)) == ()


def test_unclassified_problem_gives_no_avoidance() -> None:
    log = Log()
    failed_attempt(log, uuid4(), uuid4())
    (evidence,) = rebuild_negative_evidence(log.events)
    assert evidence.context.problem_class is None
    assert relevant([evidence], evidence.context) == ()


def test_unfinished_and_successful_attempts_are_no_evidence() -> None:
    log = Log()
    problem = uuid4()
    classify(log, problem)
    log.add("proof.attempt.started", attempt_started(uuid4(), problem_id=str(problem)))
    proved = failed_attempt(log, problem, uuid4())
    log.add("proof.completed", {"attempt_id": str(proved), "verification_result_id": str(uuid4())})
    assert rebuild_negative_evidence(log.events) == ()
