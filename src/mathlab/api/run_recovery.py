"""Close runs that were active when the server stopped (UI §18.2; F-14.13).

A run executes inside the server process (F-14.12). After a restart its controller is gone, so
a run whose history ends in ``RUNNING`` or ``PAUSED`` could never move again: reads would show
it as active and every command would answer "run is not active".

At start, before it serves requests, the server appends one ``run.completed`` with
``final_status=FAILED`` and ``stop_reason=BACKEND_RESTART`` to each such run. The history stays
untouched; the store gives the new event the next sequence number of the run.

Before that event, every agent whose last status is not terminal gets its own
``agent.status.changed`` to ``CANCELLED`` with a reason (F-14.22). A regular stop writes these
events itself; after a hard crash they are missing and the agent graph would show the agents
as active.

Resuming instead would need the in-flight state of every agent (open tasks, pending model calls,
the tactic generator's position), which the events do not yet carry completely. A person can
start a new run on the same task; that is a new attempt, not a mutation of the old one.

``postprocess_missed_runs`` then catches up the end-of-run hook for runs that ended but were not
post-processed, such as a run whose server stopped right after ``run.completed`` (F-10.14).

``ingest_missed_late_proofs`` does the same for a proposal that proved the target after its run
had ended, when the server stopped before it was ingested (F-10.29).

``retry_failed_ingestions`` repeats the knowledge ingestion of runs whose post-processing
recorded it as failed, once per start (F-10.20).
"""

import logging
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from uuid import UUID, uuid4

from mathlab.api.read import ReadBackend, list_runs
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    AgentStarted,
    AgentStatusChanged,
    RunCompleted,
    validate_payload,
)
from mathlab.core.event_versions import current_version
from mathlab.core.run import RunStatus, StopReason
from mathlab.core.status import AgentStatus
from mathlab.core.tracing import bound_trace
from mathlab.orchestrator import EventSink
from mathlab.post_run import POSTPROCESSED, failed_ingestion
from mathlab.storage.events import EventDraft
from mathlab.storage.knowledge import ObjectClass

ACTIVE = (RunStatus.RUNNING, RunStatus.PAUSED)
ACTIVE_AGENT = (AgentStatus.RUNNING, AgentStatus.PAUSED)
RESTART_REASON = "backend restarted while the agent was active"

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
        events = read.events.read(summary.run_id)
        first = events[0]
        trace = uuid4()  # closing is an operation of its own; its event and log share the id
        with bound_trace(trace):
            for agent_id, execution_id in _active_agents(events):
                sink.append(
                    EventDraft(
                        event_id=uuid4(),
                        timestamp=clock(),
                        type="agent.status.changed",
                        schema_version=current_version("agent.status.changed"),
                        run_id=summary.run_id,
                        trace_id=trace,
                        payload=AgentStatusChanged(
                            agent_id=agent_id,
                            execution_id=execution_id,
                            status=AgentStatus.CANCELLED,
                            reason=RESTART_REASON,
                        ).model_dump(mode="json"),
                        problem_id=first.problem_id,
                        agent_id=agent_id,
                    )
                )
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


def postprocess_missed_runs(read: ReadBackend, hook: Callable[[UUID], None]) -> list[UUID]:
    """Run the end-of-run hook for every ended run whose post-processing never finished (F-10.14).

    A run counts as missed when its log holds ``run.completed`` but no ``run.postprocessed``:
    the server stopped between the end of the run and its ingestion into the knowledge graph.
    Call it after ``close_orphaned_runs`` and before the first run starts, so the runs closed at
    this start are covered too. ``hook`` is ``post_process_on_end``; it does nothing for a run
    that was post-processed and logs instead of raising, so a failing run does not stop the others.

    Returns:
        The ids of the runs the hook was called for, in the order of ``read.events.run_ids()``.
    """
    missed: list[UUID] = []
    for summary in list_runs(read).runs:
        types = {event.type for event in read.events.read(summary.run_id)}
        if "run.completed" in types and POSTPROCESSED not in types:
            missed.append(summary.run_id)
            hook(summary.run_id)
    if missed:
        log.info("post-processed %d run(s) the last shutdown interrupted", len(missed))
    return missed


def retry_failed_ingestions(read: ReadBackend, hook: Callable[[UUID], None]) -> list[UUID]:
    """Repeat every knowledge ingestion that failed and has not succeeded since (F-10.20).

    Call it before ``postprocess_missed_runs``, so an ingestion that fails at this start is not
    tried a second time at the same start. ``hook`` is ``retry_ingestion_on_start``.

    Returns:
        The ids of the runs the hook was called for, in the order of ``read.events.run_ids()``.
    """
    failed: list[UUID] = []
    for summary in list_runs(read).runs:
        if failed_ingestion(read.events.read(summary.run_id)) is not None:
            failed.append(summary.run_id)
            hook(summary.run_id)
    if failed:
        log.info("retried the knowledge ingestion of %d run(s)", len(failed))
    return failed


def ingest_missed_late_proofs(read: ReadBackend, hook: Callable[[UUID], None]) -> list[UUID]:
    """Ingest every target proven after its run ended and missing in the graph (F-10.29).

    A run counts as missed when its first ``proof.completed`` follows ``run.completed`` and no
    ``knowledge.updated`` announces a theorem. A proof before the end of the run is left to
    ``postprocess_missed_runs``. Call it after that, with a hook as ``ingest_on_end`` returns.

    Returns:
        The ids of the runs the hook was called for, in the order of ``read.events.run_ids()``.
    """
    missed: list[UUID] = []
    for summary in list_runs(read).runs:
        ended = proven = proven_late = announced = False
        for event in read.events.read(summary.run_id):
            if event.type == "run.completed":
                ended = True
            elif event.type == "proof.completed" and not proven:
                proven, proven_late = True, ended
            elif event.type == "knowledge.updated":
                announced = announced or event.payload["entity_type"] == ObjectClass.THEOREM.value
        if proven_late and not announced:
            missed.append(summary.run_id)
            hook(summary.run_id)
    if missed:
        log.info("ingested %d proof(s) accepted after their run had ended", len(missed))
    return missed


def _active_agents(events: Sequence[EventEnvelope]) -> list[tuple[str, UUID]]:
    """Agents whose last status is not terminal, as ``(agent_id, execution_id)`` in start order."""
    last: dict[str, tuple[UUID, AgentStatus]] = {}
    for event in events:
        payload = validate_payload(event)
        if isinstance(payload, AgentStarted):
            last[payload.agent_id] = (payload.execution_id, AgentStatus.RUNNING)
        elif isinstance(payload, AgentStatusChanged) and payload.agent_id in last:
            last[payload.agent_id] = (last[payload.agent_id][0], payload.status)
    return [(agent, ex) for agent, (ex, status) in last.items() if status in ACTIVE_AGENT]
