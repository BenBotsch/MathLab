"""Trace-ID propagation (F-23.01; UI §16.2, ARCH §18.2).

A trace id arises with a command or a run start. The API middleware and the orchestrator bind it
to the current context; asyncio tasks inherit the context, so agents, tools and every log record
written on their behalf carry the same id. :class:`TraceIdFilter` writes it into each record.

OpenTelemetry spans (F-23.02; UI §17.1, ARCH §17.1) complement the mathematical event log and do
not replace it. :func:`span` opens a span that carries the bound trace id and the attributes bound
with :func:`bound_span_attributes`, e.g. the ``proof_node_id`` of the goal being checked. Without
:func:`add_span_exporter` the OpenTelemetry API is a no-op, so nothing is exported. Span
attributes hold ids, names and counts only, never prompts, proofs or secrets (UI §18.3).
"""

import json
import logging
import threading
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from uuid import UUID

from opentelemetry import trace
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
    SpanExporter,
)
from opentelemetry.trace import Span, Status, StatusCode
from opentelemetry.util.types import AttributeValue

from mathlab.core.secrets import mask
from mathlab.core.settings import OTEL_EXPORTER_ENV, otel_exporter

_current: ContextVar[UUID | None] = ContextVar("mathlab_trace_id", default=None)
_attributes: ContextVar[tuple[tuple[str, AttributeValue], ...]] = ContextVar(
    "mathlab_span_attributes", default=()
)
TRACER_NAME = "mathlab"
EXPORTER_ENV = OTEL_EXPORTER_ENV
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


def _merged(attributes: Mapping[str, AttributeValue]) -> dict[str, AttributeValue]:
    merged: dict[str, AttributeValue] = {**dict(_attributes.get()), **attributes}
    trace_id = _current.get()
    if trace_id is not None:
        merged["mathlab.trace_id"] = str(trace_id)
    return merged


@contextmanager
def span(name: str, **attributes: AttributeValue) -> Iterator[Span]:
    """Open span ``name`` with the bound trace id and attributes plus ``attributes``.

    An exception from the block marks the span as failed, records the error type and is
    re-raised. The duration is the span's start and end time.
    """
    tracer = trace.get_tracer(TRACER_NAME)
    with tracer.start_as_current_span(
        name, attributes=_merged(attributes), record_exception=False, set_status_on_exception=False
    ) as current:
        try:
            yield current
        except BaseException as error:
            # Only the type: messages may quote proofs or statements.
            current.set_attribute("error.type", type(error).__name__)
            current.set_status(Status(StatusCode.ERROR))
            raise


def start_span(name: str, *, parent: Span | None = None, **attributes: AttributeValue) -> Span:
    """Start a span that is not tied to a block, for work that spans several asyncio tasks.

    The caller ends it with :func:`end_span`. ``parent`` makes it a child of that span;
    without it the span is a root. It carries the bound trace id and attributes like
    :func:`span`, but is not the current span until :func:`activate` makes it so.
    """
    tracer = trace.get_tracer(TRACER_NAME)
    context = None if parent is None else trace.set_span_in_context(parent)
    return tracer.start_span(name, context=context, attributes=_merged(attributes))


def end_span(span_: Span, *, error_type: str | None = None) -> None:
    """End ``span_``; ``error_type`` marks it as failed and records the type only."""
    if error_type is not None:
        span_.set_attribute("error.type", error_type)
        span_.set_status(Status(StatusCode.ERROR))
    span_.end()


@contextmanager
def activate(span_: Span) -> Iterator[None]:
    """Make ``span_`` the current span in the block, so spans opened inside become its children.

    It does not end the span.
    """
    with trace.use_span(
        span_, end_on_exit=False, record_exception=False, set_status_on_exception=False
    ):
        yield


class _Fanout(SpanProcessor):
    """Forwards finished spans to a changeable set of processors.

    OpenTelemetry accepts one global tracer provider per process; the archive of the server,
    the console export and tests each add and remove their own exporter behind it.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._processors: tuple[SpanProcessor, ...] = ()

    def add(self, processor: SpanProcessor) -> None:
        with self._lock:
            self._processors = (*self._processors, processor)

    def remove(self, processor: SpanProcessor) -> None:
        with self._lock:
            self._processors = tuple(p for p in self._processors if p is not processor)
        processor.shutdown()

    def on_end(self, span: ReadableSpan) -> None:
        for processor in self._processors:
            processor.on_end(span)

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return all(p.force_flush(timeout_millis) for p in self._processors)


_fanout: _Fanout | None = None
_fanout_lock = threading.Lock()


def add_span_exporter(exporter: SpanExporter, *, batch: bool = True) -> Callable[[], None]:
    """Send every finished span to ``exporter`` from now on; returns the function to stop it.

    The first call installs the global tracer provider. ``batch=False`` exports each span when
    it ends, which tests use to read spans right after the call.
    """
    global _fanout
    with _fanout_lock:
        if _fanout is None:
            _fanout = _Fanout()
            provider = TracerProvider()
            provider.add_span_processor(_fanout)
            trace.set_tracer_provider(provider)
    fanout = _fanout
    processor = BatchSpanProcessor(exporter) if batch else SimpleSpanProcessor(exporter)
    fanout.add(processor)
    return lambda: fanout.remove(processor)


def span_exporter(name: str) -> SpanExporter | None:
    """The exporter of a validated name, ``console`` or ``none``."""
    return ConsoleSpanExporter() if name == "console" else None


def exporter_from_env(env: Mapping[str, str]) -> SpanExporter | None:
    """The exporter named by ``MATHLAB_OTEL_EXPORTER``.

    Raises:
        ValueError: If the variable names an unknown exporter.
    """
    return span_exporter(otel_exporter(env))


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
    "activate",
    "add_span_exporter",
    "bound_span_attributes",
    "bound_trace",
    "current_trace_id",
    "end_span",
    "exporter_from_env",
    "span",
    "span_exporter",
    "start_span",
]
