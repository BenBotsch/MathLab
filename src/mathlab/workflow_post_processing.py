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
``lemmas``      general lemmas out of its verified proofs, each new one checked (F-25.08)
==============  =====================================================================

``lemmas`` belongs to a workflow of its own, ``lemma_extraction``. Its candidates are goals of the
new run, and the check step has the verification backend check each one without the cache. The
check ends as ``SUCCEEDED`` if none was rejected, as ``PARTIAL`` if some were and as ``FAILED`` if
all were. The accepted lemmas reach the knowledge graph when the new run ends, as in every run.

The other steps share no state, so a workflow version may leave some out or order them differently.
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
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from uuid import UUID

from mathlab.agents.verification_agent import VerificationInput
from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import LemmaDiscovered, ProofGoalCreated
from mathlab.core.payloads.run import (
    ComparisonResult,
    FailuresResult,
    KnowledgeResult,
    LemmasResult,
    MetricsResult,
    PostprocessingResult,
    ReplayResult,
    ReportResult,
    RunPostprocessingRecorded,
)
from mathlab.core.provenance import VersionContext
from mathlab.core.target import ConfirmedStatement
from mathlab.core.workflow import AgentStep, CheckStep, StepResult
from mathlab.engines.obligations import ObligationKind
from mathlab.knowledge.knowledge_ingest import KnowledgeSink, RunEvents, StatementSink
from mathlab.knowledge.negative_evidence import rebuild_negative_evidence
from mathlab.orchestrator import AgentContext, AgentTask, AssignmentFailedError, Orchestrator
from mathlab.permissions import AgentRole, Tool
from mathlab.post_run import alternatives, ingest_again, mark_replay_data, outcome
from mathlab.proof_report import ProofReport, ReportWriter, created_reports
from mathlab.replay_marks import MARKED
from mathlab.report_explainer import ModelCalls
from mathlab.storage.artifacts import ArtifactStore
from mathlab.workflow_binding import (
    LEMMAS_STEP,
    POST_PROCESSING_STEPS,
    VERIFY_AGENT,
    no_approval,
    verified,
)
from mathlab.workflow_execution import StepContext, StepHandlers, StepReport
from mathlab.workflow_lemmas import FoundLemmas, LemmaExtractor, LemmaWork

log = logging.getLogger(__name__)

RECORDED = "run.postprocessing.recorded"
REPORT = "report"

type WriteReport = Callable[[UUID, ModelCalls], ProofReport | None]
"""Creates the next report version of a run within a limit of model calls."""


class PostProcessor:
    """The steps of Workflow D on the event log of an ended run; one object per server.

    ``reports`` is the writer the end-of-run hook uses, so reports are still made one at a time
    and a shutdown does not wait for Lean. The extraction of lemmas waits its turn there too.
    """

    def __init__(
        self,
        events: RunEvents,
        knowledge: KnowledgeSink,
        version_context: VersionContext,
        reports: ReportWriter,
        write_report: WriteReport,
        *,
        lemmas: LemmaExtractor | None = None,
        artifacts: ArtifactStore | None = None,
        statements: StatementSink | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._events = events
        self._knowledge = knowledge
        self._versions = version_context
        self._reports = reports
        self._write_report = write_report
        self._lemmas = lemmas
        self._artifacts = artifacts
        self._statements = statements
        self._clock = clock
        self._lock = threading.Lock()
        """Two runs on the same source must not both write the event that is missing there."""

    def history(self, source: UUID) -> list[EventEnvelope]:
        """The stored events of ``source``; empty for an unknown run."""
        return self._events.read(source)

    @property
    def extracts_lemmas(self) -> bool:
        """Whether the step ``lemmas`` can run."""
        return self._lemmas is not None

    async def extract(self, source: UUID, checkpoint: Callable[[], Awaitable[None]]) -> FoundLemmas:
        """The new lemma candidates of ``source`` (F-25.08); it writes nothing.

        Each proof is a job of its own, so reports of other runs pass in between, and
        ``checkpoint`` can pause or stop the extraction there.
        """
        lemmas = self._lemmas
        if lemmas is None:
            raise RuntimeError("lemma extraction not configured")
        history = await asyncio.to_thread(self.history, source)
        extraction = lemmas.extract(history)
        while True:
            found = await asyncio.wrap_future(self._reports.run(lambda: next(extraction)))
            if found is not None:
                return found
            await checkpoint()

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
        self.found: tuple[LemmaWork, ...] = ()
        """The lemmas the step ``lemmas`` found, for their check."""

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        self.result = None
        await ctx.checkpoint()
        if self._step == REPORT:
            # The calls are made and recorded for the source, see ``mathlab.report_explainer``.
            ctx.authorize(Tool.MODEL_COMPLETE)
        try:
            if self._step == LEMMAS_STEP:
                self.result = await self._extract(ctx)
            else:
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
            generated_lemmas=tuple(lemma.name for lemma in self.found),
            remaining_goals=len(self.found),
            recommended_next_action=None,
        )

    async def _extract(self, ctx: AgentContext) -> LemmasResult:
        found = await self._processor.extract(self._source, ctx.checkpoint)
        for lemma in found.work:
            node = lemma.lemma_id  # as for the lemmas of a search, the goal node is the lemma
            goal = ProofGoalCreated(proof_node_id=node, goal=lemma.lean_statement)
            ctx.emit("proof.goal.created", goal, proof_node_id=node)
            ctx.emit(
                "lemma.discovered",
                LemmaDiscovered(lemma_id=node, name=lemma.name),
                proof_node_id=node,
            )
        self.found = found.work
        return found.result


def post_processing_agents(
    processor: PostProcessor, source: UUID
) -> dict[str, PostProcessingAgent]:
    """One agent per step, under the id of the step."""
    return {step: PostProcessingAgent(step, processor, source) for step in POST_PROCESSING_STEPS}


class PostProcessingBinding:
    """The step handlers of one run that post-processes ``source``.

    ``agents`` are those of the run. ``record`` writes the results, so no agent role needs the
    right to write them. ``confirm`` gives the checker the target of an extracted lemma.
    """

    def __init__(
        self,
        orchestrator: Orchestrator,
        agents: dict[str, PostProcessingAgent],
        source: UUID,
        record: Callable[[str, RunPostprocessingRecorded], None],
        confirm: Callable[[LemmaWork], ConfirmedStatement],
    ) -> None:
        self._orchestrator = orchestrator
        self._agents = agents
        self._source = source
        self._record = record
        self._confirm = confirm
        self._accepted: set[UUID] = set()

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
        result = agent.result
        nothing_read = isinstance(result, LemmasResult) and 0 < result.proofs == len(result.unread)
        return StepReport(
            result=StepResult.FAILED if nothing_read else StepResult.SUCCEEDED,
            model_calls=calls.used,
        )

    async def _check(self, context: StepContext[CheckStep]) -> StepReport:
        await self._orchestrator.hold()
        extraction = self._agents[LEMMAS_STEP]
        if extraction.result is None:
            return StepReport(result=StepResult.FAILED)
        for number, lemma in enumerate(extraction.found, 1):
            if lemma.lemma_id in self._accepted:
                continue
            await self._orchestrator.hold()
            if await self._verify(lemma, f"{context.step.id}-{context.visit}-{number}"):
                self._accepted.add(lemma.lemma_id)
        if len(self._accepted) == len(extraction.found):
            return StepReport(result=StepResult.SUCCEEDED)
        return StepReport(result=StepResult.PARTIAL if self._accepted else StepResult.FAILED)

    async def _verify(self, lemma: LemmaWork, task_id: str) -> bool:
        target = self._confirm(lemma)
        data = VerificationInput(
            statement_id=target.id,
            statement_hash=target.statement_hash,
            lean_statement=target.lean_code,
            proof_code=lemma.proof,
            step_id=lemma.lemma_id,
            kind=ObligationKind.LEMMA,
            proof_node_id=lemma.lemma_id,
        )
        task = AgentTask(task_id=task_id, agent_id=VERIFY_AGENT, input=data.model_dump(mode="json"))
        try:
            return verified(await self._orchestrator.assign(task))
        except AssignmentFailedError:  # its check broke off; the other lemmas still count
            log.warning("lemma not checked", extra={"lemma_id": str(lemma.lemma_id)})
            return False


__all__ = [
    "RECORDED",
    "PostProcessingAgent",
    "PostProcessingBinding",
    "PostProcessor",
    "post_processing_agents",
]
