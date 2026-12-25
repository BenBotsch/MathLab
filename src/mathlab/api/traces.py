"""Read endpoints that link technical spans and mathematical events (F-23.04).

``/runs/{run_id}/attempts/{attempt_id}/spans`` returns the spans of one proof attempt;
``/runs/{run_id}/traces/{trace_id}`` returns the events and spans of one trace id. Together they
answer both directions: from a ``ProofAttempt`` to its spans, and from an event's trace id to the
technical execution behind it.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict

from mathlab.api.errors import ApiError, ErrorType
from mathlab.api.read import Backend
from mathlab.core.event import EventEnvelope
from mathlab.ops.span_archive import ArchivedSpan, SpanArchive

router = APIRouter(tags=["traces"])

ATTEMPT_STARTED = "proof.attempt.started"


def span_archive(request: Request) -> SpanArchive:
    value = getattr(request.app.state, "span_archive", None)
    if value is None:
        raise ApiError(ErrorType.UNAVAILABLE, "span archive not configured")
    result: SpanArchive = value
    return result


Archive = Annotated[SpanArchive, Depends(span_archive)]


class TraceView(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: UUID
    trace_id: UUID
    events: list[EventEnvelope]
    spans: list[ArchivedSpan]


@router.get("/runs/{run_id}/attempts/{attempt_id}/spans")
def get_attempt_spans(
    read: Backend, archive: Archive, run_id: UUID, attempt_id: UUID
) -> list[ArchivedSpan]:
    """Spans of one proof attempt in export order; ``404`` if the run has no such attempt."""
    started = any(
        e.type == ATTEMPT_STARTED and e.payload.get("attempt_id") == str(attempt_id)
        for e in read.events.read(run_id)
    )
    if not started:
        raise ApiError(ErrorType.NOT_FOUND, f"attempt {attempt_id} not found in run {run_id}")
    return archive.for_attempt(run_id, attempt_id)


@router.get("/runs/{run_id}/traces/{trace_id}")
def get_trace(read: Backend, archive: Archive, run_id: UUID, trace_id: UUID) -> TraceView:
    """Events of ``run_id`` with ``trace_id`` and the spans of that trace id in the run."""
    events = [e for e in read.events.read(run_id) if e.trace_id == trace_id]
    if not events:
        raise ApiError(ErrorType.NOT_FOUND, f"trace {trace_id} not found in run {run_id}")
    spans = [
        s for s in archive.for_trace(trace_id) if s.attributes.get("run_id") in (None, str(run_id))
    ]
    return TraceView(run_id=run_id, trace_id=trace_id, events=events, spans=spans)
