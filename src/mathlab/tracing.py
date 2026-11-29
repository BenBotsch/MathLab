"""Trace-ID propagation (F-23.01; UI §16.2, ARCH §18.2).

A trace id arises with a command or a run start. The API middleware and the orchestrator bind it
to the current context; asyncio tasks inherit the context, so agents, tools and every log record
written on their behalf carry the same id. :class:`TraceIdFilter` writes it into each record.
"""

import json
import logging
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from uuid import UUID

from mathlab.core.secrets import mask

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


__all__ = ["JsonLogFormatter", "TraceIdFilter", "bound_trace", "current_trace_id"]
