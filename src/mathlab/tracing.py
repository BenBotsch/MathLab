"""Trace-ID propagation (F-23.01; UI §16.2, ARCH §18.2).

A trace id arises with a command or a run start. The API middleware and the orchestrator bind it
to the current context; asyncio tasks inherit the context, so agents, tools and every log record
written on their behalf carry the same id. :class:`TraceIdFilter` writes it into each record.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from uuid import UUID

_current: ContextVar[UUID | None] = ContextVar("mathlab_trace_id", default=None)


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


class TraceIdFilter(logging.Filter):
    """Adds ``trace_id`` to every record; ``"-"`` when no trace is bound."""

    def filter(self, record: logging.LogRecord) -> bool:
        trace = _current.get()
        record.trace_id = "-" if trace is None else str(trace)
        return True


__all__ = ["TraceIdFilter", "bound_trace", "current_trace_id"]
