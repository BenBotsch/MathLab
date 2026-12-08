"""Trace-ID propagation (F-23.01; UI §16.2, ARCH §18.2).

A trace id arises with a command or a run start. The API middleware and the orchestrator bind it
to the current context; asyncio tasks inherit the context, so agents, tools and every log record
written on their behalf carry the same id. :class:`TraceIdFilter` writes it into each record.

OpenTelemetry spans (F-23.02; UI §17.1, ARCH §17.1) complement the mathematical event log and do
not replace it. :func:`span` opens a span that carries the bound trace id and the attributes bound
with :func:`bound_span_attributes`, e.g. the ``proof_node_id`` of the goal being checked. Without
:func:`configure_spans` the OpenTelemetry API is a no-op, so nothing is exported. Span
attributes hold ids, names and counts only, never prompts, proofs or secrets (UI §18.3).
"""

import json
import logging
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from uuid import UUID

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
    SpanExporter,
)
from opentelemetry.trace import Span, Status, StatusCode
from opentelemetry.util.types import AttributeValue

from mathlab.core.secrets import mask

_current: ContextVar[UUID | None] = ContextVar("mathlab_trace_id", default=None)
_attributes: ContextVar[tuple[tuple[str, AttributeValue], ...]] = ContextVar(
    "mathlab_span_attributes", default=()
)
TRACER_NAME = "mathlab"
EXPORTER_ENV = "MATHLAB_OTEL_EXPORTER"
"""``console`` exports spans as JSON on stdout; unset or ``none`` exports nothing."""


def current_trace_id() -> UUID | None:
    """The trace id bound to the current context, or ``None`` outside a traced operation."""
    return _current.get()


@contextmanager
def bound_trace(trace_id: UUID) -> Iterator[UUID]:
    """Bind ``trace_id`` for the duration of the block and restore the previous one after."""
    token = _current.set(trace_id)
    try:
        yield trace_id
    finally:
        _current.reset(token)


@contextmanager
def bound_span_attributes(**attributes: AttributeValue | None) -> Iterator[None]:
    """Add ``attributes`` to every span opened in the block, e.g. ``proof_node_id``.

    ``None`` values are left out, so an unknown id adds no attribute.
    """
    known = tuple((k, v) for k, v in attributes.items() if v is not None)
    token = _attributes.set((*_attributes.get(), *known))
    try:
        yield
    finally:
        _attributes.reset(token)


@contextmanager
def span(name: str, **attributes: AttributeValue) -> Iterator[Span]:
    """Open span ``name`` with the bound trace id and attributes plus ``attributes``.

    An exception from the block marks the span as failed, records the error type and is
    re-raised. The duration is the span's start and end time.
    """
    merged: dict[str, AttributeValue] = {**dict(_attributes.get()), **attributes}
    trace_id = _current.get()
    if trace_id is not None:
        merged["mathlab.trace_id"] = str(trace_id)
    tracer = trace.get_tracer(TRACER_NAME)
    with tracer.start_as_current_span(
        name, attributes=merged, record_exception=False, set_status_on_exception=False
    ) as current:
        try:
            yield current
        except BaseException as error:
            # Only the type: messages may quote proofs or statements.
            current.set_attribute("error.type", type(error).__name__)
            current.set_status(Status(StatusCode.ERROR))
            raise


def configure_spans(exporter: SpanExporter, *, batch: bool = True) -> TracerProvider:
    """Install a tracer provider that sends every finished span to ``exporter``."""
    provider = TracerProvider()
    processor = BatchSpanProcessor(exporter) if batch else SimpleSpanProcessor(exporter)
    provider.add_span_processor(processor)
    trace.set_tracer_provider(provider)
    return provider


def exporter_from_env(env: Mapping[str, str]) -> SpanExporter | None:
    """The exporter named by ``MATHLAB_OTEL_EXPORTER``.

    Raises:
        ValueError: If the variable names an unknown exporter.
    """
    name = env.get(EXPORTER_ENV, "none").strip().lower()
    if name in ("", "none"):
        return None
    if name == "console":
        return ConsoleSpanExporter()
    raise ValueError(f"{EXPORTER_ENV} must be 'console' or 'none', got {name!r}")


class TraceIdFilter(logging.Filter):
    """Adds ``trace_id`` to every record; ``"-"`` when no trace is bound."""

    def filter(self, record: logging.LogRecord) -> bool:
        trace = _current.get()
        record.trace_id = "-" if trace is None else str(trace)
        return True


class JsonLogFormatter(logging.Formatter):
    """One JSON object per record with time, level, logger, trace id and message (F-23.05).

    The values in ``secrets`` are masked in the rendered line, including exception text, so a
    secret passed to a log call by mistake never reaches the output (UI §18.3).
    """

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self._secrets = tuple(secrets)

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "trace_id": getattr(record, "trace_id", "-"),
            "message": record.getMessage(),
        }
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return mask(json.dumps(entry, ensure_ascii=False), self._secrets)


__all__ = [
    "EXPORTER_ENV",
    "JsonLogFormatter",
    "TraceIdFilter",
    "bound_span_attributes",
    "bound_trace",
    "configure_spans",
    "current_trace_id",
    "exporter_from_env",
    "span",
]
