"""Archive of finished OpenTelemetry spans for the link to the mathematical trace (F-23.04).

Spans carry ``run_id``, ``branch_id``, ``proof_node_id``, ``attempt_id`` and the trace id
(``mathlab.trace_id``) as attributes; events carry the same trace id. The archive keeps every span
as one JSON line, so the spans of a proof attempt or of a trace can be read back after the run.

The archive is technical telemetry beside the event log, not part of it: it is append-only but
not covered by the event invariants, and losing it loses no mathematical state. Span attributes
hold ids, names and counts only (F-23.02), so the file holds no proofs, prompts or secrets.
"""

import json
import threading
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from pydantic import BaseModel, ConfigDict

AttributeScalar = str | bool | int | float


class ArchivedSpan(BaseModel):
    """One finished span as the archive stores and the API returns it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    otel_trace_id: str
    """OpenTelemetry's own trace id (32 hex digits); the MathLab trace id is an attribute."""
    span_id: str
    parent_span_id: str | None
    start: datetime
    end: datetime
    status: str
    """``UNSET``, ``OK`` or ``ERROR``."""
    attributes: dict[str, AttributeScalar]

    @property
    def duration_seconds(self) -> float:
        return (self.end - self.start).total_seconds()


def _time(nanoseconds: int | None) -> datetime:
    return datetime.fromtimestamp((nanoseconds or 0) / 1e9, tz=UTC)


def _scalar(value: object) -> AttributeScalar:
    if isinstance(value, str | bool | int | float):
        return value
    return json.dumps(list(value) if isinstance(value, Sequence) else str(value))


def archived(span: ReadableSpan) -> ArchivedSpan:
    """``span`` in the archive's form; sequence attributes become JSON text."""
    context = span.context
    assert context is not None, "a finished span has a context"
    return ArchivedSpan(
        name=span.name,
        otel_trace_id=f"{context.trace_id:032x}",
        span_id=f"{context.span_id:016x}",
        parent_span_id=None if span.parent is None else f"{span.parent.span_id:016x}",
        start=_time(span.start_time),
        end=_time(span.end_time),
        status=span.status.status_code.name,
        attributes={k: _scalar(v) for k, v in (span.attributes or {}).items()},
    )


class SpanArchive(SpanExporter):
    """Exporter that appends each finished span to a JSON-lines file and reads them back."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        lines = "".join(archived(s).model_dump_json() + "\n" for s in spans)
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as file:
                file.write(lines)
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        """Nothing to release; every export closes the file."""

    def spans(self) -> list[ArchivedSpan]:
        """All archived spans in export order; an absent file means none."""
        with self._lock:
            if not self._path.exists():
                return []
            text = self._path.read_text(encoding="utf-8")
        return [ArchivedSpan.model_validate_json(line) for line in text.splitlines() if line]

    def matching(self, **attributes: str) -> list[ArchivedSpan]:
        """Spans whose attributes equal all of ``attributes``."""
        return [
            s for s in self.spans() if all(s.attributes.get(k) == v for k, v in attributes.items())
        ]

    def for_attempt(self, run_id: UUID, attempt_id: UUID) -> list[ArchivedSpan]:
        """The spans of one proof attempt of ``run_id``."""
        return self.matching(run_id=str(run_id), attempt_id=str(attempt_id))

    def for_trace(self, trace_id: UUID) -> list[ArchivedSpan]:
        """The spans of one MathLab trace id."""
        return self.matching(**{"mathlab.trace_id": str(trace_id)})


__all__ = ["ArchivedSpan", "SpanArchive", "archived"]
