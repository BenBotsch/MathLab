"""Negative evidence with its context (ARCH §9.3 last paragraph, §11.5; F-09.04).

A failed attempt is evidence against a method only in the context it failed in. The context is

* the problem class: the ``domain`` of the latest ``problem.classified`` of the problem,
* the method: the attempt's strategy ID,
* the assumptions: the formal statement the attempt worked on; a statement with other hypotheses
  has another ID,
* the model: name and version,
* the budget: model calls, tokens and runtime of the attempt.

``relevant`` returns the evidence that may steer a planned attempt away from a method. Evidence
counts only if problem class, method, statement and model are the same and the planned budget is
not larger in any dimension. A method that failed with a smaller budget or other assumptions is
not ruled out (ARCH §9.3). A token limit of ``None`` means unlimited and is larger than any number.
An unknown problem class or method never matches, because the context is then not established.

The evidence is derived from the proof attempts of F-09.01, so it is rebuilt from the event log
and needs no events of its own. It feeds the negative memory of F-10.08.
"""

from collections.abc import Iterable, Mapping
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mathlab.attempts import ProofAttemptProjection, ProofAttemptRecord
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.event import EventEnvelope
from mathlab.core.revocation import effective_events
from mathlab.problems.problem_classifier import ProblemClassificationProjection


class FailureContext(BaseModel):
    """The circumstances of an attempt that decide whether its failure transfers."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    problem_class: str | None
    method: str | None
    statement_id: UUID
    model: str
    """``name@version`` of the model setup."""
    budget: AttemptBudget


class NegativeEvidence(BaseModel):
    """One failed attempt in its context."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    attempt_id: UUID
    context: FailureContext
    failure_code: str | None
    """Failure class of the checker, ``None`` if none was reported."""
    stop_reason: str


def context_of(attempt: ProofAttemptRecord, problem_class: str | None) -> FailureContext:
    """The context of ``attempt``; ``problem_class`` comes from the problem's classification."""
    model = attempt.setup.model
    return FailureContext(
        problem_class=problem_class,
        method=attempt.strategy.id,
        statement_id=attempt.formal_statement_id,
        model=f"{model.name}@{model.version}",
        budget=attempt.setup.budget,
    )


def negative_evidence(
    attempts: Iterable[ProofAttemptRecord], problem_classes: Mapping[UUID, str]
) -> tuple[NegativeEvidence, ...]:
    """Evidence from every finished attempt without a checked proof.

    Args:
        attempts: Proof attempts, e.g. ``ProofAttemptProjection.state().values()``.
        problem_classes: Problem ID to its latest classified domain.
    """
    return tuple(
        NegativeEvidence(
            attempt_id=a.id,
            context=context_of(a, problem_classes.get(a.problem_id)),
            failure_code=a.verification.failure_code,
            stop_reason=a.outcome.stop_reason,
        )
        for a in attempts
        if a.finished and not a.terminal_success and a.outcome is not None
    )


def rebuild_negative_evidence(events: Iterable[EventEnvelope]) -> tuple[NegativeEvidence, ...]:
    """Evidence from an event log: attempts (F-09.01) and problem classifications (F-03.06)."""
    attempts = ProofAttemptProjection()
    classes = ProblemClassificationProjection()
    for event in effective_events(events):
        attempts.apply(event)
        classes.apply(event)
    records = attempts.state().values()
    domains = {
        a.problem_id: c.domain for a in records if (c := classes.get(a.problem_id)) is not None
    }
    return negative_evidence(records, domains)


def _within(planned: AttemptBudget, failed: AttemptBudget) -> bool:
    """``True`` if ``planned`` is nowhere larger than ``failed``."""
    if failed.tokens is not None and (planned.tokens is None or planned.tokens > failed.tokens):
        return False
    return (
        planned.model_calls <= failed.model_calls
        and planned.runtime_seconds <= failed.runtime_seconds
    )


def applies(evidence: NegativeEvidence, planned: FailureContext) -> bool:
    """Whether ``evidence`` speaks against the planned attempt (see the module docstring)."""
    failed = evidence.context
    if failed.problem_class is None or failed.method is None:
        return False
    return (failed.problem_class, failed.method, failed.statement_id, failed.model) == (
        planned.problem_class,
        planned.method,
        planned.statement_id,
        planned.model,
    ) and _within(planned.budget, failed.budget)


def relevant(
    evidence: Iterable[NegativeEvidence], planned: FailureContext
) -> tuple[NegativeEvidence, ...]:
    """The evidence that applies to ``planned``."""
    return tuple(e for e in evidence if applies(e, planned))


__all__ = [
    "FailureContext",
    "NegativeEvidence",
    "applies",
    "context_of",
    "negative_evidence",
    "rebuild_negative_evidence",
    "relevant",
]
