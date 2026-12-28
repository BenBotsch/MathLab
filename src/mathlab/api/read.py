"""Read endpoints of the API (UI §16.4; F-14.02).

The paths of UI §16.4 are illustrative; this module fixes them for API version 1:

* ``GET /runs`` lists runs, optionally filtered by ``status``.
* ``GET /runs/{run_id}`` returns run state, metrics, the ``run.created`` header, the remaining
  budget (F-14.18) and the UI §12.1 run metrics of F-09.05 as ``run_metrics`` (F-15.05). The
  header and the status cards both count from ``run_metrics`` (F-14.19). The run metrics are
  recomputed from the log up to the replayed sequence on each request, because snapshots do not
  hold them.
* ``GET /runs/{run_id}/snapshot?at=n`` returns the full state after event ``n`` (default: the
  latest event). The body names ``sequence``, so the snapshot is consistent with exactly the
  events ``1..sequence`` (F-02.06).
* ``GET /runs/{run_id}/proof-graph`` and ``GET /runs/{run_id}/agent-graph`` return those views.
  The agent graph lists agent states by agent and, since F-18.03, the agent executions with
  their labelled operational edges (``mathlab.agent_graph``), folded from the log up to the
  replayed sequence.
* ``GET /runs/{run_id}/proof-nodes/{node_id}`` returns a node with its steps. The node is
  nested under its run because the store has no index from node to run.
* ``GET /runs/{run_id}/reports`` lists the versions of the proof report (F-13.04) and
  ``GET /runs/{run_id}/reports/{version}`` returns one of them as stored.
* ``GET /runs/{run_id}/reports/{version}/preview`` returns its contents as blocks and
  ``.../export`` downloads it in one of four formats (F-13.05, F-21.08).
  ``.../{version}/export?format=markdown|latex|pdf|lean`` returns that version as a file
  (F-13.05, ``mathlab.report_export``).
* ``GET /knowledge-graph`` returns every object and edge of the knowledge graph (F-21.01). It
  answers ``UNAVAILABLE`` when no knowledge store is configured. Each entry carries its
  verification status and, for edges, its provenance, so the client can mark everything below
  ``VERIFIED``; the API adds no status of its own. ``trust_level`` and ``quarantined`` are
  derived by the storage models from status and relation (F-10.04). ``domains`` names the domain
  of each object whose source run has classified its problem (F-21.14); it is read from the
  events on every request, and the stored objects stay unchanged.
* ``GET /knowledge-graph/{object_id}/premises`` suggests premises of the pinned Mathlib for the
  stored formal statement of an object (F-21.15), from the premise index of F-10.10. A
  suggestion is a text search hit, not a used theorem: it has no status, adds no edge and is not
  stored. ``availability`` says why the list is empty when the index is off or not ready, or the
  object has no statement.
* ``GET /knowledge-graph/{object_id}/reuse`` lists the other problems with a verified step that
  cites the object (F-21.16), by the counting rule of F-10.09
  (``mathlab.knowledge.knowledge_reuse``). It reads every run on each request.
* ``GET /knowledge/search`` searches theorems and lemmas for a ``goal`` with the retrieval
  pipeline (F-14.08; ``mathlab.knowledge.knowledge_search``). Unverified hits are listed under
  ``rejected`` and carry their trust level. A goal or ``hypothesis`` outside the parsable Lean
  subset is a ``VALIDATION_ERROR``. The semantic stage runs only if the server has an embedding
  model.
* ``GET /methods/experience`` returns the experience statistics of ARCH §5.2 per proof method,
  optionally for one ``problem_class`` (F-21.17; ``mathlab.knowledge.method_experience``). It lists
  every method of the catalogue and every strategy with an attempt, and reads every run on each
  request.
* ``GET /overview`` returns the Research Overview of UI §13.1 (F-15.11): one row per problem
  with status, date, agent activity, last insight, cost, benchmark and a rule-based
  recommendation, plus active runs, warnings and success metrics (``mathlab.overview``).
* ``GET /artifacts/{ref}`` returns the raw bytes of an artifact, ``ref`` being ``sha256:<hex>``.

All state comes from ``replay`` over the event log plus snapshots, so the API never holds or
invents facts the log does not carry. Handlers are synchronous; FastAPI runs them in a thread
pool, which keeps the blocking store calls off the event loop (ADR-0004).
"""

import heapq
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Annotated, Protocol
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from mathlab.agent_graph import AgentEdge, AgentExecutionNode, build_agent_graph
from mathlab.api.errors import ApiError, ErrorType
from mathlab.configuration import CONFIGURATION_STREAM_ID
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import BudgetUpdated, ReportCreated, RunCreated, validate_payload
from mathlab.core.revocation import revoked_results
from mathlab.core.run import RunStatus
from mathlab.counterexample_export import (
    CounterexampleExport,
    NotReproducibleError,
    UnknownCounterexampleError,
    export_counterexample,
)
from mathlab.knowledge.knowledge_reuse import ReusingProblem, reusing_problems
from mathlab.knowledge.knowledge_search import KnowledgeSearchResult, search_knowledge
from mathlab.knowledge.method_experience import MethodStats, rebuild_experience
from mathlab.knowledge.premise_index import PremiseSource
from mathlab.knowledge.retrieval import KnowledgeSource, ProofState, SemanticSearch
from mathlab.methods.registry import CATALOGUE, MethodRegistry
from mathlab.ops.user_quota import QUOTA_STREAM_ID
from mathlab.overview import Overview, RunInput, build_overview
from mathlab.problems.golden import load_golden
from mathlab.problems.problem_classifier import latest_domain
from mathlab.problems.problem_import import PROBLEM_STREAM_ID
from mathlab.proof_report import ProofReport, created_reports, load_report, without_withdrawn
from mathlab.report_export import (
    MEDIA_TYPES,
    Block,
    ExportFormat,
    NoCheckedSourceError,
    document,
    export_report,
)
from mathlab.run_metrics import RunMetrics, rebuild_run_metrics
from mathlab.step_justification import StepJustification, UnknownStepError, justify_step
from mathlab.storage.artifacts import (
    REF_PATTERN,
    ArtifactIntegrityError,
    ArtifactNotFoundError,
    ArtifactStore,
)
from mathlab.storage.knowledge import KnowledgeEdge, KnowledgeObject
from mathlab.storage.projections import (
    AgentView,
    MetricsView,
    NodeView,
    ProofGraphView,
    ResearchProjection,
    StepView,
)
from mathlab.storage.snapshots import ReplayedState, SnapshotStore, replay

LATEST = 2**63 - 1
"""``until`` that covers every stored sequence (``bigint``)."""

NON_RUN_STREAMS = frozenset({PROBLEM_STREAM_ID, CONFIGURATION_STREAM_ID, QUOTA_STREAM_ID})
"""Streams of problems and audit events; they are no runs and do not appear as such."""

SUGGESTED_PREMISES = 8
"""Possible premises per knowledge object, as many as a search agent prompt lists (F-10.24)."""

STATEMENT_LENGTH = 2000
"""Longest goal or hypothesis of a knowledge search, in characters."""


class EventLog(Protocol):
    """The reading side of ``PostgresEventStore``."""

    def read(self, run_id: UUID, after_sequence: int = 0) -> list[EventEnvelope]: ...

    def run_ids(self) -> list[UUID]: ...


class KnowledgeReader(KnowledgeSource, Protocol):
    """The reading side of ``PostgresKnowledgeStore``."""


@dataclass(frozen=True)
class ReadBackend:
    """Sources of the read endpoints.

    ``knowledge`` is optional until a store is configured, ``premises`` unless the server has a
    Mathlib premise index, ``semantic`` unless it has an embedding model.
    """

    events: EventLog
    snapshots: SnapshotStore
    artifacts: ArtifactStore
    knowledge: KnowledgeReader | None = None
    premises: PremiseSource | None = None
    semantic: SemanticSearch | None = None


class _Body(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class RunSummary(_Body):
    run_id: UUID
    status: RunStatus
    last_sequence: int
    pause_reason: str | None = None
    title: str | None = None
    """Problem title of ``run.created``; ``None`` for runs from before F-14.18."""
    started_at: AwareDatetime | None = None


class RunList(_Body):
    runs: list[RunSummary]


class RemainingBudget(_Body):
    """Budget left after the usage in ``metrics``; never below zero (F-14.18)."""

    model_calls: int = Field(ge=0)
    tokens: int | None = Field(default=None, ge=0)
    """``None`` without a token limit."""
    runtime_seconds: float = Field(ge=0)


class RunLimits(_Body):
    """Current limits of a run: ``run.created`` with every budget change applied (F-20.12)."""

    model_calls: int = Field(ge=0)
    tokens: int | None = Field(default=None, ge=0)
    """``None`` without a token limit."""
    runtime_seconds: int = Field(ge=1)


class TargetedRunCreated(RunCreated):
    """``run.created`` of a run with a confirmed target. API v1 promises the three fields."""

    statement_id: UUID
    statement_hash: str = Field(min_length=1)
    lean_code: str = Field(min_length=1)


class RunDetail(RunSummary):
    metrics: MetricsView
    created: TargetedRunCreated | None = Field(
        default=None,
        description="Problem, mode, limits and target; null for older runs and problem intakes.",
    )
    intake: RunCreated | None = Field(
        default=None,
        description="Problem, mode and limits of a problem intake, which has no target (F-22.10); "
        "null for every other run.",
    )
    limits: RunLimits | None = Field(
        default=None, description="Current limits after budget changes; null for older runs."
    )
    remaining: RemainingBudget | None = None
    state_version: int = Field(
        description="Sequence of the last accepted command; ``expected_state_version`` of the "
        "next command (F-14.05)."
    )
    run_metrics: RunMetrics = Field(description="UI §12.1 run metrics (F-09.05).")


class AgentGraph(_Body):
    run_id: UUID
    sequence: int
    agents: dict[str, AgentView]
    executions: tuple[AgentExecutionNode, ...] = ()
    edges: tuple[AgentEdge, ...] = Field(
        default=(), description="Operational edges; none states a mathematical dependency."
    )


class ProofGraph(_Body):
    run_id: UUID
    sequence: int
    graph: ProofGraphView


class ProofNodeDetail(_Body):
    run_id: UUID
    node_id: UUID
    sequence: int
    node: NodeView
    steps: dict[UUID, StepView] = Field(description="Steps proposed for this node.")


class ReportVersion(ReportCreated):
    """One ``report.created`` with its time."""

    created_at: datetime


class ReportList(_Body):
    run_id: UUID
    reports: list[ReportVersion] = Field(description="Oldest first; empty without a proof.")


class ReportPreview(_Body):
    """The contents of one report version as the exports show them (F-21.08)."""

    blocks: tuple[Block, ...]


class KnowledgeGraph(_Body):
    objects: tuple[KnowledgeObject, ...]
    edges: tuple[KnowledgeEdge, ...] = Field(
        description="Typed relations; each keeps its own verification status and provenance."
    )
    domains: dict[UUID, str] = Field(
        description="Object ID to the domain of the problem it comes from. An object whose "
        "source run has no classification is absent: its domain is not recorded."
    )


class PremiseAvailability(Enum):
    AVAILABLE = "AVAILABLE"
    NOT_CONFIGURED = "NOT_CONFIGURED"
    """The server runs without a premise index."""
    NOT_READY = "NOT_READY"
    """The index is still being built, or building it failed."""
    NO_STATEMENT = "NO_STATEMENT"
    """No formal statement is stored for the object, so there is nothing to search with."""


class PremiseSuggestion(_Body):
    name: str
    type: str
    reference: str = Field(description="Exact library reference: Mathlib@<rev>/<module>:<name>.")


class PossiblePremises(_Body):
    """Premises that could serve the object's statement; none of them counts as used."""

    object_id: UUID
    availability: PremiseAvailability
    premises: tuple[PremiseSuggestion, ...] = Field(
        default=(), description="Best first; empty unless availability is AVAILABLE."
    )


class ObjectReuse(_Body):
    """Real reuse of an object: only steps the checker verified count."""

    object_id: UUID
    problems: tuple[ReusingProblem, ...] = Field(
        description="Problems other than the object's origin, earliest reuse first."
    )


class MethodExperienceList(_Body):
    """Experience per proof method, from checker results only."""

    problem_class: str | None = Field(description="The requested class; null for all classes.")
    problem_classes: tuple[str, ...] = Field(description="Every class with at least one attempt.")
    methods: tuple[MethodStats, ...] = Field(
        description="By method ID; a method without attempt has zero counts."
    )


def backend(request: Request) -> ReadBackend:
    value = getattr(request.app.state, "read_backend", None)
    if value is None:
        raise ApiError(ErrorType.UNAVAILABLE, "read backend not configured")
    result: ReadBackend = value
    return result


Backend = Annotated[ReadBackend, Depends(backend)]


def _replay(read: ReadBackend, run_id: UUID, until: int = LATEST) -> ReplayedState:
    replayed = replay(run_id, until, events=read.events.read, snapshots=read.snapshots)
    if run_id not in replayed.state.runs:
        raise ApiError(ErrorType.NOT_FOUND, f"run {run_id} not found")
    return replayed


def _summary(run_id: UUID, replayed: ReplayedState) -> RunSummary:
    view = replayed.state.runs[run_id]
    return RunSummary(
        run_id=run_id,
        title=None if view.created is None else view.created.title,
        **view.model_dump(exclude={"created", "state_version"}),
    )


router = APIRouter(tags=["read"])


@router.get("/runs")
def list_runs(read: Backend, status: RunStatus | None = None) -> RunList:
    # The register of imported problems is a stream, not a run (F-07.18).
    run_ids = [r for r in read.events.run_ids() if r not in NON_RUN_STREAMS]
    summaries = [_summary(r, _replay(read, r)) for r in run_ids]
    return RunList(runs=[s for s in summaries if status is None or s.status is status])


@router.get("/runs/{run_id}")
def get_run(read: Backend, run_id: UUID) -> RunDetail:
    replayed = _replay(read, run_id)
    state = replayed.state
    metrics = state.metrics.get(run_id, MetricsView())
    created = state.runs[run_id].created
    current = None if created is None else _current_limits(read, run_id, created)
    return RunDetail(
        **_summary(run_id, replayed).model_dump(),
        metrics=metrics,
        created=None
        if created is None or created.statement_id is None
        else TargetedRunCreated(**dict(created)),
        intake=created if created is not None and created.statement_id is None else None,
        state_version=state.runs[run_id].state_version,
        run_metrics=_run_metrics(read, run_id, state.runs[run_id].last_sequence),
        limits=None
        if current is None
        else RunLimits(
            model_calls=current.max_model_calls,
            tokens=current.max_tokens,
            runtime_seconds=current.max_runtime_seconds,
        ),
        remaining=None if current is None else _remaining(current, metrics),
    )


def _current_limits(read: ReadBackend, run_id: UUID, created: RunCreated) -> RunCreated:
    """Limits of ``run.created`` with every later run-wide budget change applied (F-20.02)."""
    changes: dict[str, object] = {}
    for event in read.events.read(run_id):
        if event.type != "budget.updated":
            continue
        payload = validate_payload(event)
        assert isinstance(payload, BudgetUpdated)
        if payload.branch_id is None and payload.limits is not None:
            changes |= {k: v for k, v in payload.limits.items() if k in _CREATED_LIMITS}
    return created.model_copy(update=changes) if changes else created


_CREATED_LIMITS = frozenset({"max_model_calls", "max_tokens", "max_runtime_seconds"})


def _run_metrics(read: ReadBackend, run_id: UUID, until: int) -> RunMetrics:
    events = [e for e in read.events.read(run_id) if e.sequence <= until]
    return rebuild_run_metrics(events).get(run_id) or RunMetrics()


def _remaining(created: RunCreated, metrics: MetricsView) -> RemainingBudget:
    tokens = None
    if created.max_tokens is not None:
        tokens = max(0, created.max_tokens - (metrics.tokens_used or 0))
    return RemainingBudget(
        model_calls=max(0, created.max_model_calls - metrics.model_calls_used),
        tokens=tokens,
        runtime_seconds=max(0.0, created.max_runtime_seconds - metrics.runtime_seconds_used),
    )


@router.get("/runs/{run_id}/snapshot")
def get_snapshot(
    read: Backend,
    run_id: UUID,
    at: Annotated[int | None, Query(ge=1, description="Last event to include.")] = None,
) -> ReplayedState:
    replayed = _replay(read, run_id, LATEST if at is None else at)
    if at is None:
        return replayed
    later = read.events.read(run_id, after_sequence=replayed.sequence)
    revoked = revoked_results(later)
    if not revoked:
        return replayed
    projection = ResearchProjection.restore(replayed.state)
    for result_id in revoked:
        projection.withdraw(run_id, result_id)
    return replayed.model_copy(update={"state": projection.state()})


@router.get("/runs/{run_id}/proof-graph")
def get_proof_graph(read: Backend, run_id: UUID) -> ProofGraph:
    replayed = _replay(read, run_id)
    graph = replayed.state.proof_graphs.get(run_id, ProofGraphView())
    return ProofGraph(run_id=run_id, sequence=replayed.sequence, graph=graph)


@router.get("/runs/{run_id}/agent-graph")
def get_agent_graph(read: Backend, run_id: UUID) -> AgentGraph:
    replayed = _replay(read, run_id)
    agents = replayed.state.agents.get(run_id, {})
    events = (e for e in read.events.read(run_id) if e.sequence <= replayed.sequence)
    graph = build_agent_graph(events)
    return AgentGraph(
        run_id=run_id,
        sequence=replayed.sequence,
        agents=agents,
        executions=graph.executions,
        edges=graph.edges,
    )


@router.get("/runs/{run_id}/proof-nodes/{node_id}")
def get_proof_node(read: Backend, run_id: UUID, node_id: UUID) -> ProofNodeDetail:
    replayed = _replay(read, run_id)
    graph = replayed.state.proof_graphs.get(run_id, ProofGraphView())
    node = graph.nodes.get(node_id)
    if node is None:
        raise ApiError(ErrorType.NOT_FOUND, f"proof node {node_id} not found")
    steps = {k: s for k, s in graph.steps.items() if s.proof_node_id == node_id}
    return ProofNodeDetail(
        run_id=run_id, node_id=node_id, sequence=replayed.sequence, node=node, steps=steps
    )


def _reports(read: ReadBackend, run_id: UUID) -> list[tuple[EventEnvelope, ReportCreated]]:
    _replay(read, run_id)  # answers NOT_FOUND for an unknown run
    return created_reports(read.events.read(run_id))


@router.get("/runs/{run_id}/reports")
def get_reports(read: Backend, run_id: UUID) -> ReportList:
    return ReportList(
        run_id=run_id,
        reports=[
            ReportVersion(created_at=event.timestamp, **created.model_dump())
            for event, created in _reports(read, run_id)
        ],
    )


@router.get(
    "/runs/{run_id}/reports/{version}/export",
    response_class=Response,
    responses={
        200: {
            "content": {media.split(";")[0]: {} for media, _ in MEDIA_TYPES.values()},
            "description": "The report version as a file",
        }
    },
)
def get_report_export(
    read: Backend,
    run_id: UUID,
    version: int,
    export_format: Annotated[ExportFormat, Query(alias="format")],
) -> Response:
    report = get_report(read, run_id, version)
    try:
        body = export_report(report, export_format, read.artifacts)
    except NoCheckedSourceError as error:
        raise ApiError(ErrorType.NOT_FOUND, str(error)) from None
    except ArtifactNotFoundError as error:
        raise ApiError(ErrorType.NOT_FOUND, f"artifact of the proof not found: {error}") from None
    except ArtifactIntegrityError:
        raise ApiError(ErrorType.INTERNAL_ERROR, "artifact failed its integrity check") from None
    media_type, suffix = MEDIA_TYPES[export_format]
    name = f"report-{run_id}-v{version}.{suffix}"
    return Response(
        content=body,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/runs/{run_id}/reports/{version}/preview")
def get_report_preview(read: Backend, run_id: UUID, version: int) -> ReportPreview:
    return ReportPreview(blocks=tuple(document(get_report(read, run_id, version))))


@router.get("/runs/{run_id}/reports/{version}/proofs/{verification_result_id}/steps/{index}")
def get_step_justification(
    read: Backend, run_id: UUID, version: int, verification_result_id: UUID, index: int
) -> StepJustification:
    report = get_report(read, run_id, version)
    try:
        return justify_step(report, verification_result_id, index)
    except UnknownStepError as error:
        raise ApiError(ErrorType.NOT_FOUND, str(error)) from None


@router.get("/runs/{run_id}/reports/{version}")
def get_report(read: Backend, run_id: UUID, version: int) -> ProofReport:
    created = next((c for _, c in _reports(read, run_id) if c.version == version), None)
    if created is None:
        raise ApiError(ErrorType.NOT_FOUND, f"run {run_id} has no report version {version}")
    try:
        stored = load_report(read.artifacts, created)
    except ArtifactNotFoundError:
        raise ApiError(ErrorType.NOT_FOUND, f"artifact {created.artifact} not found") from None
    except ArtifactIntegrityError:
        raise ApiError(ErrorType.INTERNAL_ERROR, "artifact failed its integrity check") from None
    return without_withdrawn(stored, read.events.read(run_id))


@router.get("/runs/{run_id}/counterexamples/{counterexample_id}/export")
def get_counterexample_export(
    read: Backend, run_id: UUID, counterexample_id: UUID, response: Response
) -> CounterexampleExport:
    """A counterexample with its conditions as a file; ``409`` if they were not recorded."""
    _replay(read, run_id)  # answers NOT_FOUND for an unknown run
    try:
        export = export_counterexample(read.events.read(run_id), counterexample_id)
    except UnknownCounterexampleError as error:
        raise ApiError(ErrorType.NOT_FOUND, str(error)) from None
    except NotReproducibleError as error:
        raise ApiError(ErrorType.CONFLICT, str(error)) from None
    name = f"counterexample-{counterexample_id}.json"
    response.headers["Content-Disposition"] = f'attachment; filename="{name}"'
    return export


@router.get("/overview")
def get_overview(read: Backend) -> Overview:
    run_ids = [r for r in read.events.run_ids() if r not in NON_RUN_STREAMS]
    runs = [RunInput(r, _summary(r, _replay(read, r)).status, read.events.read(r)) for r in run_ids]
    golden = load_golden()
    return build_overview(
        runs,
        read.events.read(PROBLEM_STREAM_ID),
        {task.id: golden.list for task in golden.tasks},
    )


@router.get("/methods/experience")
def get_method_experience(read: Backend, problem_class: str | None = None) -> MethodExperienceList:
    logs = [read.events.read(r) for r in read.events.run_ids() if r not in NON_RUN_STREAMS]
    # The latest classification of a problem wins, so merge the runs by time.
    experience = rebuild_experience(heapq.merge(*logs, key=lambda e: e.timestamp))
    catalogue = MethodRegistry()
    catalogue.load_directory(CATALOGUE)
    methods = {m.id for m in catalogue.latest()} | set(experience.methods())
    return MethodExperienceList(
        problem_class=problem_class,
        problem_classes=experience.problem_classes(),
        methods=tuple(experience.stats(m, problem_class) for m in sorted(methods)),
    )


@router.get("/knowledge-graph")
def get_knowledge_graph(read: Backend) -> KnowledgeGraph:
    if read.knowledge is None:
        raise ApiError(ErrorType.UNAVAILABLE, "knowledge store not configured")
    objects = tuple(read.knowledge.objects())
    by_run = {s: latest_domain(read.events.read(s)) for s in {o.source_id for o in objects}}
    return KnowledgeGraph(
        objects=objects,
        edges=tuple(read.knowledge.edges()),
        domains={o.object_id: d for o in objects if (d := by_run[o.source_id]) is not None},
    )


StatementText = Annotated[str, Field(min_length=1, max_length=STATEMENT_LENGTH)]
PremiseName = Annotated[str, Field(min_length=1, max_length=200)]


@router.get("/knowledge/search")
def search(
    read: Backend,
    goal: Annotated[
        str,
        Query(min_length=1, max_length=STATEMENT_LENGTH, description="Lean statement to prove."),
    ],
    hypothesis: Annotated[
        list[StatementText] | None,
        Query(max_length=20, description="Available hypotheses, as Lean statements."),
    ] = None,
    name: Annotated[
        list[PremiseName] | None,
        Query(max_length=20, description="Premise names to prefer, with or without namespace."),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=50, description="Hits per list.")] = 10,
) -> KnowledgeSearchResult:
    if read.knowledge is None:
        raise ApiError(ErrorType.UNAVAILABLE, "knowledge store not configured")
    state = ProofState(goal=goal, hypotheses=tuple(hypothesis or ()), plan=tuple(name or ()))
    try:
        return search_knowledge(read.knowledge, state, limit, read.semantic)
    except ValueError as error:
        raise ApiError(ErrorType.VALIDATION_ERROR, f"unreadable statement: {error}") from error


@router.get("/knowledge-graph/{object_id}/premises")
def get_possible_premises(read: Backend, object_id: UUID) -> PossiblePremises:
    if read.knowledge is None:
        raise ApiError(ErrorType.UNAVAILABLE, "knowledge store not configured")
    if read.knowledge.get(object_id) is None:
        raise ApiError(ErrorType.NOT_FOUND, f"knowledge object {object_id} not found")

    def answer(
        availability: PremiseAvailability, premises: tuple[PremiseSuggestion, ...] = ()
    ) -> PossiblePremises:
        return PossiblePremises(object_id=object_id, availability=availability, premises=premises)

    if read.premises is None:
        return answer(PremiseAvailability.NOT_CONFIGURED)
    statement = read.knowledge.statement(object_id)
    if statement is None:
        return answer(PremiseAvailability.NO_STATEMENT)
    index = read.premises()
    if index is None:
        return answer(PremiseAvailability.NOT_READY)
    return answer(
        PremiseAvailability.AVAILABLE,
        tuple(
            PremiseSuggestion(name=p.name, type=p.type, reference=p.reference)
            for p in index.search(statement, SUGGESTED_PREMISES)
        ),
    )


@router.get("/knowledge-graph/{object_id}/reuse")
def get_object_reuse(read: Backend, object_id: UUID) -> ObjectReuse:
    if read.knowledge is None:
        raise ApiError(ErrorType.UNAVAILABLE, "knowledge store not configured")
    obj = read.knowledge.get(object_id)
    if obj is None:
        raise ApiError(ErrorType.NOT_FOUND, f"knowledge object {object_id} not found")
    runs = {r: read.events.read(r) for r in read.events.run_ids() if r not in NON_RUN_STREAMS}
    return ObjectReuse(
        object_id=object_id, problems=reusing_problems(object_id, obj.source_id, runs)
    )


@router.get(
    "/artifacts/{ref}",
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {}}}},
)
def get_artifact(read: Backend, ref: str) -> Response:
    if REF_PATTERN.match(ref) is None:
        raise ApiError(ErrorType.VALIDATION_ERROR, "artifact reference must be sha256:<hex>")
    try:
        data = read.artifacts.get(ref)
    except ArtifactNotFoundError:
        raise ApiError(ErrorType.NOT_FOUND, f"artifact {ref} not found") from None
    except ArtifactIntegrityError:
        raise ApiError(ErrorType.INTERNAL_ERROR, "artifact failed its integrity check") from None
    # The media type is not stored yet (F-02.07), so every artifact is served as bytes.
    return Response(data, media_type="application/octet-stream")


__all__ = [
    "AgentGraph",
    "EventLog",
    "KnowledgeGraph",
    "KnowledgeReader",
    "MethodExperienceList",
    "ObjectReuse",
    "PossiblePremises",
    "PremiseAvailability",
    "PremiseSuggestion",
    "ProofGraph",
    "ProofNodeDetail",
    "ReadBackend",
    "ReportList",
    "ReportVersion",
    "RunDetail",
    "RunList",
    "RunSummary",
    "router",
]
