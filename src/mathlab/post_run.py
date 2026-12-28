"""Workflow D: post-processing and learning after every run (ARCH §7.4; F-09.06).

``post_process`` runs the six steps of ARCH §7.4 on the event log of one ended run:

1. final status (``run.completed``) and all run metrics (F-09.05),
2. every attempt as an alternative, compared by correctness, length, cost and method without a
   total score,
3. verified lemmas, their relations and the proven target into the knowledge graph (F-10.03,
   F-10.28),
4. failed attempts as context-specific negative evidence (F-09.04),
5. finished attempts marked as replay data (F-12.08), without training anything,
6. the proof report (F-13.04) requested.

Steps 3 and 5 append their own events (``knowledge.updated``, ``replay.data.marked``). A final
``run.postprocessed`` records the result of all six steps, so every step leaves an event. The
event ID is derived from the run ID: a second call for the same run does nothing.

A failing knowledge ingestion is logged and recorded as ``knowledge_failed``; the other steps
still run, and the final status of the run stays as it is. ``retry_ingestion`` repeats only that
step later and records a success as ``run.knowledge.ingested`` (F-10.20). A person repeats the
steps with a run of the workflow, see ``mathlab.workflow_post_processing`` (F-22.11).
"""

import logging
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from uuid import UUID, uuid5

from mathlab.attempts import ProofAttemptProjection, ProofAttemptRecord
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    AttemptAlternative,
    Payload,
    ReplayDataMarked,
    RunCompleted,
    RunKnowledgeIngested,
    RunPostprocessed,
    validate_payload,
)
from mathlab.core.event_versions import current_version
from mathlab.core.provenance import VersionContext
from mathlab.core.revocation import effective_events
from mathlab.core.run import RunStatus
from mathlab.knowledge.knowledge_ingest import (
    IngestReport,
    KnowledgeSink,
    RunEvents,
    StatementSink,
    ingest_run,
)
from mathlab.knowledge.negative_evidence import rebuild_negative_evidence
from mathlab.replay_marks import MARKED, replay_marks
from mathlab.run_metrics import RunMetrics, rebuild_run_metrics
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.events import EventDraft

log = logging.getLogger(__name__)

POSTPROCESSED = "run.postprocessed"
KNOWLEDGE_INGESTED = "run.knowledge.ingested"
_NAMESPACE = UUID("0b5d8f3e-2c47-4a8e-9f61-7d2e4c9a1b30")
"""Namespace for the deterministic IDs of the events of Workflow D."""


def alternative(attempt: ProofAttemptRecord) -> AttemptAlternative:
    """The comparison entry of one attempt (step 2)."""
    resources = attempt.resources
    tokens = (
        None
        if resources.input_tokens is None and resources.output_tokens is None
        else (resources.input_tokens or 0) + (resources.output_tokens or 0)
    )
    return AttemptAlternative(
        attempt_id=attempt.id,
        method=attempt.strategy.id,
        verification_status=attempt.verification.status,
        valid_steps=attempt.verification.valid_steps,
        invalid_steps=attempt.verification.invalid_steps,
        steps=len(attempt.step_ids),
        model_calls=resources.model_calls,
        tokens=tokens,
        duration_ms=resources.duration_ms,
    )


def outcome(history: Sequence[EventEnvelope], run_id: UUID) -> tuple[RunStatus | None, RunMetrics]:
    """Final status and metrics of the run (step 1); the status is ``None`` before its end."""
    final_status = None
    for event in history:
        if event.type == "run.completed":
            payload = validate_payload(event)
            assert isinstance(payload, RunCompleted)
            final_status = payload.final_status
    return final_status, rebuild_run_metrics(history).get(run_id) or RunMetrics()


def alternatives(history: Sequence[EventEnvelope], run_id: UUID) -> list[AttemptAlternative]:
    """Every attempt of the run as an alternative (step 2)."""
    attempts = ProofAttemptProjection()
    for event in effective_events(history):
        attempts.apply(event)
    return [alternative(a) for a in attempts.state().values() if a.run_id == run_id]


def mark_replay_data(
    events: RunEvents, history: Sequence[EventEnvelope]
) -> tuple[ReplayDataMarked, ...]:
    """Mark the finished attempts of ``history`` that have no mark yet (step 5)."""
    marks = replay_marks(history)
    for mark in marks:
        key = f"{MARKED}:{history[-1].run_id}:{mark.attempt_id}"
        _append(events, history[-1], MARKED, key, mark)
    return marks


def post_process(
    events: RunEvents,
    knowledge: KnowledgeSink,
    run_id: UUID,
    version_context: VersionContext,
    *,
    artifacts: ArtifactStore | None = None,
    statements: StatementSink | None = None,
) -> RunPostprocessed | None:
    """Run Workflow D for ``run_id``; ``None`` if it already ran or the run has no events.

    With ``artifacts`` and ``statements`` the statements of ingested entries are indexed
    (F-10.17, see ``ingest_run``).
    """
    history = events.read(run_id)
    if not history or any(e.type == POSTPROCESSED for e in history):
        return None

    final_status, metrics = outcome(history, run_id)
    report = IngestReport()
    knowledge_failed = False
    try:
        report = _ingest(events, knowledge, run_id, version_context, artifacts, statements)
    except Exception:
        log.exception("knowledge ingestion failed", extra={"run_id": str(run_id)})
        knowledge_failed = True

    evidence = rebuild_negative_evidence(history)
    marks = mark_replay_data(events, history)

    result = RunPostprocessed(
        final_status=final_status,
        metrics=metrics.model_dump(mode="json"),
        alternatives=alternatives(history, run_id),
        knowledge_entry_ids=_entry_ids(report),
        knowledge_skipped=list(report.skipped),
        knowledge_failed=knowledge_failed,
        negative_evidence=[e.attempt_id for e in evidence],
        replay_marked=[m.attempt_id for m in marks],
    )
    _append(events, history[-1], POSTPROCESSED, f"{POSTPROCESSED}:{run_id}", result)
    return result


def failed_ingestion(history: Sequence[EventEnvelope]) -> EventEnvelope | None:
    """The ``run.postprocessed`` whose ingestion failed and has not succeeded since, else None."""
    if any(e.type == KNOWLEDGE_INGESTED for e in history):
        return None
    for event in history:
        if event.type == POSTPROCESSED:
            payload = validate_payload(event)
            failed = isinstance(payload, RunPostprocessed) and payload.knowledge_failed
            return event if failed else None
    return None


def retry_ingestion(
    events: RunEvents,
    knowledge: KnowledgeSink,
    run_id: UUID,
    version_context: VersionContext,
    *,
    artifacts: ArtifactStore | None = None,
    statements: StatementSink | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> RunKnowledgeIngested | None:
    """Repeat a failed knowledge ingestion of ``run_id`` (F-10.20); None if none is open.

    Only ``ingest_run`` runs again. It is idempotent, so entries written before the failure stay
    as they are. A success is recorded as ``run.knowledge.ingested``.

    Raises:
        Exception: Whatever ``ingest_run`` raises; no ``run.knowledge.ingested`` is written then.
    """
    cause = failed_ingestion(events.read(run_id))
    if cause is None:
        return None
    report = _ingest(events, knowledge, run_id, version_context, artifacts, statements)
    result = RunKnowledgeIngested(
        knowledge_entry_ids=_entry_ids(report), knowledge_skipped=list(report.skipped)
    )
    key = f"{KNOWLEDGE_INGESTED}:{run_id}"
    _append(events, cause, KNOWLEDGE_INGESTED, key, result, timestamp=clock())
    return result


def ingest_again(
    events: RunEvents,
    knowledge: KnowledgeSink,
    run_id: UUID,
    version_context: VersionContext,
    *,
    artifacts: ArtifactStore | None = None,
    statements: StatementSink | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> tuple[list[UUID], list[UUID]]:
    """Ingest an ended run whatever its earlier ingestion led to (F-22.11).

    An open failure is closed as by ``retry_ingestion``. Otherwise ``ingest_run`` adds only what
    is missing, such as a proof accepted after the end of the run.

    Returns:
        The entries the run backs and the results the graph does not take.
    """
    closed = retry_ingestion(
        events,
        knowledge,
        run_id,
        version_context,
        artifacts=artifacts,
        statements=statements,
        clock=clock,
    )
    if closed is not None:
        return closed.knowledge_entry_ids, closed.knowledge_skipped
    report = _ingest(events, knowledge, run_id, version_context, artifacts, statements)
    return _entry_ids(report), list(report.skipped)


def retry_ingestion_on_start(
    events: RunEvents,
    knowledge: KnowledgeSink,
    version_context: VersionContext,
    *,
    artifacts: ArtifactStore | None = None,
    statements: StatementSink | None = None,
) -> Callable[[UUID], None]:
    """``retry_ingestion`` as hook for the server start that logs instead of raising."""

    def hook(run_id: UUID) -> None:
        try:
            result = retry_ingestion(
                events,
                knowledge,
                run_id,
                version_context,
                artifacts=artifacts,
                statements=statements,
            )
        except Exception:
            log.exception("knowledge ingestion failed again", extra={"run_id": str(run_id)})
            return
        if result is not None:
            log.info(
                "knowledge ingestion repeated",
                extra={
                    "run_id": str(run_id),
                    "knowledge_entries": len(result.knowledge_entry_ids),
                    "skipped": len(result.knowledge_skipped),
                },
            )

    return hook


def post_process_on_end(
    events: RunEvents,
    knowledge: KnowledgeSink,
    version_context: VersionContext,
    *,
    artifacts: ArtifactStore | None = None,
    statements: StatementSink | None = None,
) -> Callable[[UUID], None]:
    """``post_process`` as end-of-run hook that logs instead of raising."""

    def hook(run_id: UUID) -> None:
        try:
            result = post_process(
                events,
                knowledge,
                run_id,
                version_context,
                artifacts=artifacts,
                statements=statements,
            )
        except Exception:
            log.exception("post-processing failed", extra={"run_id": str(run_id)})
            return
        if result is not None:
            log.info(
                "run post-processed",
                extra={
                    "run_id": str(run_id),
                    "attempts": len(result.alternatives),
                    "knowledge_entries": len(result.knowledge_entry_ids),
                    "negative_evidence": len(result.negative_evidence),
                    "replay_marked": len(result.replay_marked),
                },
            )

    return hook


def _ingest(
    events: RunEvents,
    knowledge: KnowledgeSink,
    run_id: UUID,
    version_context: VersionContext,
    artifacts: ArtifactStore | None,
    statements: StatementSink | None,
) -> IngestReport:
    report = ingest_run(
        events, knowledge, run_id, version_context, artifacts=artifacts, statements=statements
    )
    if report.unindexed:
        log.warning(
            "statements not indexed",
            extra={"run_id": str(run_id), "unindexed": len(report.unindexed)},
        )
    return report


def _entry_ids(report: IngestReport) -> list[UUID]:
    theorem = [report.theorem_id] if report.theorem_id else []
    return [*report.lemma_ids, *theorem, *report.edge_ids]


def _append(
    events: RunEvents,
    cause: EventEnvelope,
    event_type: str,
    key: str,
    payload: Payload,
    *,
    timestamp: datetime | None = None,
) -> None:
    events.append(
        EventDraft(
            event_id=uuid5(_NAMESPACE, key),
            timestamp=timestamp or cause.timestamp,
            type=event_type,
            schema_version=current_version(event_type),
            run_id=cause.run_id,
            trace_id=cause.trace_id,
            problem_id=cause.problem_id,
            parent_event_id=cause.event_id,
            payload=payload.model_dump(mode="json"),
        )
    )


__all__ = [
    "KNOWLEDGE_INGESTED",
    "POSTPROCESSED",
    "alternative",
    "alternatives",
    "failed_ingestion",
    "ingest_again",
    "mark_replay_data",
    "outcome",
    "post_process",
    "post_process_on_end",
    "retry_ingestion",
    "retry_ingestion_on_start",
]
