"""What a log still says after ``proof.verification.revoked`` (F-04.26, F-04.29).

The log is append-only, so the events that call a withdrawn result verified stay in it. Every view
that folds a whole log reads it through :func:`effective_events`, which leaves those events out.
The event that records the withdrawal stays.
"""

from collections.abc import Iterable
from uuid import UUID

from mathlab.core.agent_messages import PartVerification
from mathlab.core.entities import ArtifactRef
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    AgentResultReported,
    CounterexampleChecked,
    HypothesisLevelChanged,
    LemmaVerified,
    ProofCompleted,
    ProofStepVerified,
    ProofVerificationRevoked,
    SymbolicReconstructionCompleted,
    validate_payload,
)
from mathlab.core.status import EpistemicLevel

REVOKED_TYPE = "proof.verification.revoked"
_PROVEN = (EpistemicLevel.FORMALLY_VERIFIED, EpistemicLevel.PARTIALLY_PROVEN)


def claimed_result(payload: object) -> tuple[UUID, ArtifactRef | None] | None:
    """Result and archive the payload calls verified; ``None`` if it claims none."""
    match payload:
        case ProofStepVerified() | LemmaVerified():
            return payload.verification_result_id, payload.artifact
        case CounterexampleChecked(verification_status="VERIFIED"):
            return payload.verification_result_id, payload.artifact
        case ProofCompleted():
            return payload.verification_result_id, None
        case HypothesisLevelChanged(verification_result_id=UUID() as result_id) if (
            payload.to_level in _PROVEN
        ):
            return result_id, None
        case SymbolicReconstructionCompleted(verification_result_id=UUID() as result_id):
            return result_id, None
    return None


def revoked_results(events: Iterable[EventEnvelope]) -> set[UUID]:
    """The verification results ``events`` withdraw."""
    found = set()
    for event in events:
        if event.type == REVOKED_TYPE:
            payload = validate_payload(event)
            assert isinstance(payload, ProofVerificationRevoked)
            found.add(payload.verification_result_id)
    return found


def effective_events(events: Iterable[EventEnvelope]) -> list[EventEnvelope]:
    """``events`` without the verdicts of withdrawn results.

    An event that calls a withdrawn result verified is left out, so the sequence numbers of the
    returned events may have gaps. An agent message that cites such a result stays, but its part
    counts as ``UNRESOLVED``.
    """
    history = list(events)
    revoked = revoked_results(history)
    if not revoked:
        return history
    kept = []
    for event in history:
        payload = validate_payload(event)
        claim = claimed_result(payload)
        if claim is not None and claim[0] in revoked:
            continue
        if isinstance(payload, AgentResultReported):
            event = _downgraded(event, payload, revoked)
        kept.append(event)
    return kept


def _downgraded(
    event: EventEnvelope, payload: AgentResultReported, revoked: set[UUID]
) -> EventEnvelope:
    ids = payload.message.verification_result_ids
    parts = {str(part) for part, result_id in ids.items() if result_id in revoked}
    if not parts:
        return event
    verification = {
        part: PartVerification.UNRESOLVED
        if part in parts and state is PartVerification.VERIFIED
        else state
        for part, state in payload.message.verification.items()
    }
    message = payload.message.model_copy(update={"verification": verification})
    changed = payload.model_copy(update={"message": message})
    return event.model_copy(update={"payload": changed.model_dump(mode="json")})


__all__ = ["REVOKED_TYPE", "claimed_result", "effective_events", "revoked_results"]
