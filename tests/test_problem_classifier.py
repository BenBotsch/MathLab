"""F-03.06: Problem Classifier (ARCH §3.1, §6.1, §7.1)."""

# ruff: noqa: RUF001  (Lean notation in statements)

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from mathlab.core.event import EventEnvelope
from mathlab.problems.golden import load_golden
from mathlab.problems.problem_classifier import (
    CLASSIFIED,
    Classification,
    ProblemClassificationProjection,
    RuleClassifier,
    classified_payload,
    measure,
)

T0 = datetime(2026, 12, 1, tzinfo=UTC)
CLASSIFIER = RuleClassifier()


def recorded(problem_id: UUID, sequence: int, payload: dict[str, Any]) -> EventEnvelope:
    return EventEnvelope(
        event_id=uuid4(),
        sequence=sequence,
        timestamp=T0,
        type=CLASSIFIED,
        schema_version=1,
        run_id=uuid4(),
        trace_id=uuid4(),
        problem_id=problem_id,
        payload=payload,
    )


def test_hit_rate_on_golden_tasks_with_known_class_is_measured() -> None:
    rate = measure(CLASSIFIER, load_golden().tasks)

    assert rate.tasks == 24
    # Measured values; the rules were written against this list (see module docstring).
    assert (rate.method_hits, rate.misses) == (24, ())
    assert rate.method_rate == 1.0
    assert rate.complexity_hits == 22


@pytest.mark.parametrize(
    ("statement", "domain", "method"),
    [
        (
            "theorem a (n : ℕ) : ∑ k ∈ Finset.range n, k = n * (n - 1) / 2",
            "sequences_and_series",
            "mathematical_induction",
        ),
        ("theorem b (n : ℤ) : 2 ∣ n * (n + 1)", "number_theory", "divisibility"),
        (
            "theorem c (x y : ℝ) : (x - y) ^ 2 = x ^ 2 - 2 * x * y + y ^ 2",
            "algebra",
            "algebraic_manipulation",
        ),
        ("theorem d (n : ℕ) : n ≤ 3 ^ n", "inequalities", "mathematical_induction"),
    ],
)
def test_rules_assign_domain_and_methods(statement: str, domain: str, method: str) -> None:
    result = CLASSIFIER.classify(statement)

    assert (result.domain, result.methods[0]) == (domain, method)
    assert len(set(result.methods)) == len(result.methods)
    assert 1 <= result.complexity <= 3


def test_classification_is_stored_and_read_back_from_the_log() -> None:
    problem = uuid4()
    other = uuid4()
    first = CLASSIFIER.classify("theorem g (a b : ℝ) : 2 * a * b ≤ a ^ 2 + b ^ 2")
    revised = Classification(
        domain="inequalities", methods=("inequality", "case_analysis"), complexity=2
    )
    projection = ProblemClassificationProjection()

    projection.apply(recorded(problem, 1, classified_payload(problem, first, CLASSIFIER)))
    stored = projection.get(problem)
    assert stored is not None
    assert (stored.domain, stored.methods, stored.complexity) == (
        first.domain,
        first.methods,
        first.complexity,
    )
    assert (stored.classifier, stored.classifier_version) == ("rules", "1")

    projection.apply(recorded(problem, 2, classified_payload(problem, revised, CLASSIFIER)))
    latest = projection.get(problem)
    assert latest is not None and latest.complexity == 2
    assert projection.get(other) is None


def test_invalid_classification_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Classification(domain="algebra", methods=(), complexity=1)
    with pytest.raises(ValidationError):
        Classification(domain="algebra", methods=("x",), complexity=4)
