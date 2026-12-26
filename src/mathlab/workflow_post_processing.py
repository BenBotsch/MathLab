"""Binds the steps of a post-processing workflow to agents of a run (ARCH §7.4; F-22.11).

The end-of-run hook (``mathlab.post_run``) post-processes every run once. Workflow D repeats the
same steps on an ended run whenever a person asks for it, for example after a proof accepted
late, a failed knowledge ingestion or a report without derivation. The run that executes the
workflow is a new run; it names the ended one, the *source*, in ``run.created``.

==============  =====================================================================
Step            What it does
==============  =====================================================================
``metrics``     final status and run metrics of the source (F-09.05)
``compare``     its attempts as alternatives, without a total score
``knowledge``   verified lemmas, relations and the target into the knowledge graph (F-10.03)
``failures``    its failed attempts, which are negative evidence (F-09.04)
``replay``      a replay mark for every finished attempt without one (F-12.08); trains nothing
``report``      the next version of the proof report, if it says something new (F-13.04)
==============  =====================================================================

The steps share no state, so a workflow version may leave some out or order them differently.
Each one records its result as ``run.postprocessing.recorded`` in the new run. The source gets
only the events its own post-processing writes as well (``knowledge.updated``,
``run.knowledge.ingested``, ``replay.data.marked``, ``explanation.created``, ``report.created``
and the usage of the explanations); nothing in it is changed, and what is already there is not
written again.

A step that raises is ``FAILED`` and leaves no result; the workflow decides how to go on.
"""

import asyncio
import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus
from mathlab.core.event import EventEnvelope
from mathlab.core.payloads.run import (
    ComparisonResult,
    FailuresResult,
    KnowledgeResult,
    MetricsResult,
    PostprocessingResult,
    ReplayResult,
    ReportResult,
    RunPostprocessingRecorded,
)
from mathlab.core.provenance import VersionContext
from mathlab.core.workflow import AgentStep, CheckStep, StepResult
from mathlab.knowledge.knowledge_ingest import KnowledgeSink, RunEvents, StatementSink
from mathlab.knowledge.negative_evidence import rebuild_negative_evidence
from mathlab.orchestrator import AgentContext, AgentTask, AssignmentFailedError, Orchestrator
from mathlab.permissions import AgentRole, Tool
from mathlab.post_run import alternatives, ingest_again, mark_replay_data, outcome
from mathlab.proof_report import ProofReport, ReportWriter, created_reports
from mathlab.replay_marks import MARKED
from mathlab.report_explainer import ModelCalls
from mathlab.storage.artifacts import ArtifactStore
from mathlab.workflow_binding import POST_PROCESSING_STEPS, UnboundStepError, no_approval
from mathlab.workflow_execution import StepContext, StepHandlers, StepReport

log = logging.getLogger(__name__)

RECORDED = "run.postprocessing.recorded"
REPORT = "report"

type WriteReport = Callable[[UUID, ModelCalls], ProofReport | None]
"""Creates the next report version of a run within a limit of model calls."""


class PostProcessor:
    """The steps of Workflow D on the event log of an ended run; one object per server.

    ``reports`` is the writer the end-of-run hook uses, so reports are still made one at a time
    and a shutdown does not wait for Lean.
    """

    def __init__(
        self,
        events: RunEvents,
        knowledge: KnowledgeSink,
        version_context: VersionContext,
        reports: ReportWriter,
        write_report: WriteReport,
        *,
        artifacts: ArtifactStore | None = None,
        statements: StatementSink | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._events = events
        self._knowledge = knowledge
        self._versions = version_context
        self._reports = reports
        self._write_report = write_report
        self._artifacts = artifacts
        self._statements = statements
        self._clock = clock
        self._lock = threading.Lock()
        """Two runs on the same source must not both write the event that is missing there."""

    def history(self, source: UUID) -> list[EventEnvelope]:
        """The stored events of ``source``; empty for an unknown run."""
        return self._events.read(source)

    async def perform(self, step: str, source: UUID, calls: ModelCalls) -> PostprocessingResult:
        """Carry out ``step`` on ``source``; only the report uses ``calls``."""
        if step == REPORT:
            return await self._report(source, calls)
        return await asyncio.to_thread(self._perform, step, source)

    def _perform(self, step: str, source: UUID) -> PostprocessingResult:
        with self._lock:
            match step:
                case "metrics":
                    status, metrics = outcome(self.history(source), source)
                    return MetricsResult(
                        step="metrics", final_status=status, metrics=metrics.model_dump(mode="json")
                    )
                case "compare":
                    return ComparisonResult(
                        step="compare", alternatives=alternatives(self.history(source), source)
                    )
                case "knowledge":
                    entries, skipped = ingest_again(
                        self._events,
                        self._knowledge,
                        source,
                        self._versions,
                        artifacts=self._artifacts,
                        statements=self._statements,
                        clock=self._clock,
                    )
                    return KnowledgeResult(step="knowledge", entry_ids=entries, skipped=skipped)
                case "failures":
                    evidence = rebuild_negative_evidence(self.history(source))
                    return FailuresResult(
                        step="failures", attempt_ids=[e.attempt_id for e in evidence]
                    )
                case "replay":
                    history = self.history(source)
                    earlier = [
                        UUID(str(e.payload["attempt_id"])) for e in history if e.type == MARKED
                    ]
                    marks = mark_replay_data(self._events, history)
                    return ReplayResult(
                        step="replay", marked=[m.attempt_id for m in marks], already_marked=earlier
                    )
        raise ValueError(f"unknown post-processing step {step!r}")

    async def _report(self, source: UUID, calls: ModelCalls) -> ReportResult:
        written = await asyncio.wrap_future(
            self._reports.run(lambda: self._write_report(source, calls))
        )
        found = created_reports(await asyncio.to_thread(self.history, source))
        if not found:  # no checked proof, so there is nothing to report
            return ReportResult(step="report", created=False)
        latest = found[-1][1]
        return ReportResult(
            step="report",
            created=written is not None,
            report_id=latest.report_id,
            version=latest.version,
            complete=latest.complete,
        )


class PostProcessingAgent:
    """Carries out one step of Workflow D and keeps its result for the binding."""

    version = "0.1.0"

    def __init__(self, step: str, processor: PostProcessor, source: UUID) -> None:
        self.role = AgentRole(POST_PROCESSING_STEPS[step][0])
        self._step = step
        self._processor = processor
        self._source = source
        self.calls = ModelCalls(0)
        self.result: PostprocessingResult | None = None

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        self.result = None
        await ctx.checkpoint()
        if self._step == REPORT:
            # The calls are made and recorded for the source, see ``mathlab.report_explainer``.
            ctx.authorize(Tool.MODEL_COMPLETE)
        try:
            self.result = await self._processor.perform(self._step, self._source, self.calls)
        except Exception:  # as in the end-of-run hook, the other steps are still worth running
            log.exception(
                "post-processing step %s failed", self._step, extra={"run_id": str(self._source)}
            )
        return AgentResultMessage(
            task_id=task.task_id,
            agent=task.agent_id,
            status=AgentResultStatus.FAILURE if self.result is None else AgentResultStatus.SUCCESS,
            method=f"post-processing: {self._step}",
            verification={},
            evidence_ids=(),
            generated_lemmas=(),
            remaining_goals=0,
            recommended_next_action=None,
        )


def post_processing_agents(
    processor: PostProcessor, source: UUID
) -> dict[str, PostProcessingAgent]:
    """One agent per step, under the id of the step."""
    return {step: PostProcessingAgent(step, processor, source) for step in POST_PROCESSING_STEPS}


class PostProcessingBinding:
    """The step handlers of one run that post-processes ``source``.

    ``agents`` are those of the run. ``record`` writes the results, so no agent role needs the
    right to write them.
    """

    def __init__(
        self,
        orchestrator: Orchestrator,
        agents: dict[str, PostProcessingAgent],
        source: UUID,
        record: Callable[[str, RunPostprocessingRecorded], None],
    ) -> None:
        self._orchestrator = orchestrator
        self._agents = agents
        self._source = source
        self._record = record

    def handlers(self) -> StepHandlers:
        """The handlers the ``WorkflowExecutor`` of this run calls."""
        return StepHandlers(agent=self._agent, check=self._check, approval=no_approval)

    async def _agent(self, context: StepContext[AgentStep]) -> StepReport:
        await self._orchestrator.hold()
        step = context.step.id
        agent = self._agents[step]
        agent.calls = calls = ModelCalls(context.remaining_model_calls)
        try:
            await self._orchestrator.assign(
                AgentTask(
                    task_id=f"{step}-{context.visit}",
                    agent_id=step,
                    input={"source_run_id": str(self._source)},
                )
            )
        except AssignmentFailedError:  # stopped by a person
            return StepReport(result=StepResult.FAILED, model_calls=calls.used)
        if agent.result is None:
            return StepReport(result=StepResult.FAILED, model_calls=calls.used)
        self._record(
            RECORDED, RunPostprocessingRecorded(source_run_id=self._source, result=agent.result)
        )
        return StepReport(result=StepResult.SUCCEEDED, model_calls=calls.used)

    async def _check(self, context: StepContext[CheckStep]) -> StepReport:
        raise UnboundStepError(f"step {context.step.id!r} cannot be executed yet")


__all__ = [
    "RECORDED",
    "PostProcessingAgent",
    "PostProcessingBinding",
    "PostProcessor",
    "post_processing_agents",
]
