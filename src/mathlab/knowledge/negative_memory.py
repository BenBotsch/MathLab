"""Negative memory: known dead ends shown as warnings in retrieval answers (ARCH §11.5; F-10.08).

The entries are the negative evidence of F-09.04: failed attempts with problem class, method,
formal statement, model and budget. A lookup for a goal names the context of the planned work in
a ``DeadEndQuery``. ``dead_ends`` keeps the evidence whose context matches it: same problem
class, statement and model, and a planned budget that is nowhere larger than the failed one.
Without a method every failed method counts; with one, only that method. So a method that
failed with a smaller budget or other assumptions is not reported (ARCH §9.3).

Counterexamples stay in the knowledge graph and reach the answer as ``HAS_COUNTEREXAMPLE``
entries (F-07.11). Inconsistent assumptions and known verification gaps have no event source
yet and are not covered here.
"""

from collections.abc import Iterable
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.event_types import KnowledgeWarning
from mathlab.knowledge.negative_evidence import NegativeEvidence, applies


class DeadEndQuery(BaseModel):
    """Context of the planned work on a goal; ``method`` ``None`` asks for every method."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    problem_class: str = Field(min_length=1)
    statement_id: UUID
    model: str = Field(min_length=1)
    """``name@version`` of the planned model setup."""
    budget: AttemptBudget
    method: str | None = None


def dead_ends(
    evidence: Iterable[NegativeEvidence], query: DeadEndQuery
) -> tuple[NegativeEvidence, ...]:
    """The evidence that applies to ``query`` (see the module docstring)."""
    found = []
    for e in evidence:
        method = query.method if query.method is not None else e.context.method
        planned = e.context.model_copy(
            update={
                "problem_class": query.problem_class,
                "method": method,
                "statement_id": query.statement_id,
                "model": query.model,
                "budget": query.budget,
            }
        )
        if applies(e, planned):
            found.append(e)
    return tuple(found)


def warning(evidence: NegativeEvidence) -> KnowledgeWarning:
    """``evidence`` as a warning in a retrieval answer."""
    method = evidence.context.method
    assert method is not None  # ``applies`` never matches evidence without a method
    code = evidence.failure_code or evidence.stop_reason
    return KnowledgeWarning(
        attempt_id=evidence.attempt_id,
        method=method,
        failure_code=evidence.failure_code,
        stop_reason=evidence.stop_reason,
        message=f"{method} failed here before ({code}) with at least the planned budget",
    )


__all__ = ["DeadEndQuery", "dead_ends", "warning"]
