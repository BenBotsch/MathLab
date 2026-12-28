"""Positive memory: successful strategies with their context (ARCH §11.5; F-10.07).

A strategy counts as successful only for an attempt whose proof the checker verified
(``terminal_success`` of F-09.01, set by ``proof.completed``). An agent's claim of success is
not enough. Each success keeps the context it was reached in, the same as negative evidence
(F-09.04): problem class, method, formal statement, model and budget.

``successful_strategies`` answers "which method worked for this problem class within this
budget": it returns the successes of the class whose budget is nowhere larger than the given
one, so they are known to fit into it. A token limit of ``None`` means unlimited and fits only
into an unlimited budget. An unclassified problem or an attempt without a method never matches.

Proven lemmas live in the knowledge graph (F-10.03, F-10.17) and are found through retrieval
(F-10.06); this module adds the strategies. Like negative evidence it is rebuilt from the event
log and needs no events of its own.
"""

from collections.abc import Iterable, Mapping
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mathlab.attempts import ProofAttemptProjection, ProofAttemptRecord
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.event import EventEnvelope
from mathlab.core.revocation import effective_events
from mathlab.knowledge.negative_evidence import FailureContext, context_of
from mathlab.problems.problem_classifier import ProblemClassificationProjection


class SuccessfulStrategy(BaseModel):
    """One verified attempt in its context."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    attempt_id: UUID
    context: FailureContext
    """Context of the attempt; the type is shared with negative evidence."""
    verification_result_id: UUID
    """Checker result of the completed proof; the success rests on it."""


def positive_memory(
    attempts: Iterable[ProofAttemptRecord], problem_classes: Mapping[UUID, str]
) -> tuple[SuccessfulStrategy, ...]:
    """Every attempt with a verified proof, in its context.

    Args:
        attempts: Proof attempts, e.g. ``ProofAttemptProjection.state().values()``.
        problem_classes: Problem ID to its latest classified domain.
    """
    return tuple(
        SuccessfulStrategy(
            attempt_id=a.id,
            context=context_of(a, problem_classes.get(a.problem_id)),
            verification_result_id=a.verification.verification_result_id,
        )
        for a in attempts
        if a.terminal_success and a.verification.verification_result_id is not None
    )


def rebuild_positive_memory(events: Iterable[EventEnvelope]) -> tuple[SuccessfulStrategy, ...]:
    """Positive memory from an event log: attempts (F-09.01) and classifications (F-03.06)."""
    attempts = ProofAttemptProjection()
    classes = ProblemClassificationProjection()
    for event in effective_events(events):
        attempts.apply(event)
        classes.apply(event)
    records = attempts.state().values()
    domains = {
        a.problem_id: c.domain for a in records if (c := classes.get(a.problem_id)) is not None
    }
    return positive_memory(records, domains)


def _fits(used: AttemptBudget, available: AttemptBudget) -> bool:
    """``True`` if ``used`` is nowhere larger than ``available``."""
    if available.tokens is not None and (used.tokens is None or used.tokens > available.tokens):
        return False
    return (
        used.model_calls <= available.model_calls
        and used.runtime_seconds <= available.runtime_seconds
    )


def successful_strategies(
    memory: Iterable[SuccessfulStrategy], problem_class: str, budget: AttemptBudget
) -> tuple[SuccessfulStrategy, ...]:
    """Successes in ``problem_class`` reached with a budget that fits into ``budget``."""
    return tuple(
        s
        for s in memory
        if s.context.method is not None
        and s.context.problem_class == problem_class
        and _fits(s.context.budget, budget)
    )


__all__ = [
    "SuccessfulStrategy",
    "positive_memory",
    "rebuild_positive_memory",
    "successful_strategies",
]
