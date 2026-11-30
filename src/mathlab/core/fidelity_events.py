"""Fidelity reviews in the event log (F-03.12).

Every ``FidelityReview`` (F-03.05), approving or not, is recorded as a
``statement.fidelity.reviewed`` event. ``reviewed_payload`` builds the payload and
``approval_event`` finds, for a confirmed target statement, the event of the approval its
``fidelity_review_id`` names, and checks that the event approved exactly that content.
"""

from collections.abc import Iterable

from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import StatementFidelityReviewed, validate_payload
from mathlab.core.fidelity import FidelityError, FidelityReview
from mathlab.core.primitives import JsonObject
from mathlab.core.target import ConfirmedStatement

FIDELITY_REVIEWED = "statement.fidelity.reviewed"


def reviewed_payload(review: FidelityReview) -> JsonObject:
    """Payload of the ``statement.fidelity.reviewed`` event that records ``review``."""
    return StatementFidelityReviewed(
        fidelity_review_id=review.id,
        formal_statement_id=review.formal_statement_id,
        statement_hash=review.statement_hash,
        reviewer=review.reviewer,
        checklist=dict(review.checklist),
        approved=review.approved,
        notes=review.notes,
    ).model_dump(mode="json")


def approval_event(events: Iterable[EventEnvelope], statement: ConfirmedStatement) -> EventEnvelope:
    """The event of the approval that allowed ``statement``.

    Raises:
        FidelityError: If the statement names no review, no event records that review, or the
            recorded review did not approve this formal statement and hash.
    """
    if statement.fidelity_review_id is None:
        raise FidelityError("statement names no fidelity review")
    for event in events:
        if event.type != FIDELITY_REVIEWED:
            continue
        payload = validate_payload(event)
        assert isinstance(payload, StatementFidelityReviewed)
        if payload.fidelity_review_id != statement.fidelity_review_id:
            continue
        if (
            not payload.approved
            or payload.formal_statement_id != statement.formal_statement_id
            or payload.statement_hash != statement.statement_hash
        ):
            raise FidelityError("recorded review did not approve this statement")
        return event
    raise FidelityError(f"no event records fidelity review {statement.fidelity_review_id}")


__all__ = ["FIDELITY_REVIEWED", "approval_event", "reviewed_payload"]
