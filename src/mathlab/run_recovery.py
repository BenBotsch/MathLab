"""Close runs that were active when the server stopped (UI §18.2; F-14.13).

A run executes inside the server process (F-14.12). After a restart its controller is gone, so
a run whose history ends in ``RUNNING`` or ``PAUSED`` could never move again: reads would show
it as active and every command would answer "run is not active".

At start, before it serves requests, the server appends one ``run.completed`` with
``final_status=FAILED`` and ``stop_reason=BACKEND_RESTART`` to each such run. The history stays
untouched; the store gives the new event the next sequence number of the run.

Resuming instead would need the in-flight state of every agent (open tasks, pending model calls,
the tactic generator's position), which the events do not yet carry completely. A person can
start a new run on the same task; that is a new attempt, not a mutation of the old one.
"""

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID, uuid4

from mathlab.api.read import ReadBackend, list_runs
from mathlab.core.event_types import RunCompleted
from mathlab.core.event_versions import current_version
from mathlab.core.run import RunStatus, StopReason
from mathlab.orchestrator import EventSink
from mathlab.storage.events import EventDraft
from mathlab.tracing import bound_trace

ACTIVE = (RunStatus.RUNNING, RunStatus.PAUSED)

log = logging.getLogger(__name__)


def close_orphaned_runs(
    read: ReadBackend,
    sink: EventSink,
    *,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> list[UUID]:
    """End every run that is still active in the event log; call only while no run executes.

    Returns:
        The ids of the closed runs, in the order of ``read.events.run_ids()``.
    """
    closed: list[UUID] = []
    for summary in list_runs(read).runs:
        if summary.status not in ACTIVE:
            continue
        first = read.events.read(summary.run_id)[0]
        trace = uuid4()  # closing is an operation of its own; its event and log share the id
        with bound_trace(trace):
            sink.append(
                EventDraft(
                    event_id=uuid4(),
                    timestamp=clock(),
                    type="run.completed",
                    schema_version=current_version("run.completed"),
                    run_id=summary.run_id,
                    trace_id=trace,
                    payload=RunCompleted(
                        final_status=RunStatus.FAILED, stop_reason=StopReason.BACKEND_RESTART
                    ).model_dump(mode="json"),
                    problem_id=first.problem_id,
                )
            )
            log.warning(
                "closed run %s, it was %s when the server stopped",
                summary.run_id,
                summary.status.name,
            )
        closed.append(summary.run_id)
    return closed
