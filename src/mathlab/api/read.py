"""Read endpoints of the API (UI §16.4; F-14.02).

The paths of UI §16.4 are illustrative; this module fixes them for API version 1:

* ``GET /runs`` lists runs, optionally filtered by ``status``.
* ``GET /runs/{run_id}`` returns run state, metrics, the ``run.created`` header, the remaining
  budget and the header counters (F-14.18), plus the UI §12.1 run metrics of F-09.05 as
  ``run_metrics`` (F-15.05). Those are recomputed from the log up to the replayed sequence on
  each request, because snapshots do not hold them.
* ``GET /runs/{run_id}/snapshot?at=n`` returns the full state after event ``n`` (default: the
  latest event). The body names ``sequence``, so the snapshot is consistent with exactly the
  events ``1..sequence`` (F-02.06).
* ``GET /runs/{run_id}/proof-graph`` and ``GET /runs/{run_id}/agent-graph`` return those views.
  The agent graph currently lists agent states; edges follow with E18.
* ``GET /runs/{run_id}/proof-nodes/{node_id}`` returns a node with its steps. The node is
  nested under its run because the store has no index from node to run.
* ``GET /artifacts/{ref}`` returns the raw bytes of an artifact, ``ref`` being ``sha256:<hex>``.

All state comes from ``replay`` over the event log plus snapshots, so the API never holds or
invents facts the log does not carry. Handlers are synchronous; FastAPI runs them in a thread
pool, which keeps the blocking store calls off the event loop (ADR-0004).
"""

from dataclasses import dataclass
from typing import Annotated, Protocol
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from mathlab.api.errors import ApiError, ErrorType
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import RunCreated
from mathlab.core.run import RunStatus
from mathlab.core.status import AgentStatus, ProofNodeStatus
from mathlab.projections import AgentView, MetricsView, NodeView, ProofGraphView, StepView
from mathlab.run_metrics import RunMetrics, rebuild_run_metrics
from mathlab.storage.artifacts import (
    REF_PATTERN,
    ArtifactIntegrityError,
    ArtifactNotFoundError,
    ArtifactStore,
)
from mathlab.storage.snapshots import ReplayedState, SnapshotStore, replay

LATEST = 2**63 - 1
"""``until`` that covers every stored sequence (``bigint``)."""


class EventLog(Protocol):
    """The reading side of ``PostgresEventStore``."""

    def read(self, run_id: UUID, after_sequence: int = 0) -> list[EventEnvelope]: ...

    def run_ids(self) -> list[UUID]: ...


@dataclass(frozen=True)
class ReadBackend:
    """Sources of the read endpoints."""

    events: EventLog
    snapshots: SnapshotStore
    artifacts: ArtifactStore


class _Body(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class RunSummary(_Body):
    run_id: UUID
    status: RunStatus
    last_sequence: int
    pause_reason: str | None = None


class RunList(_Body):
    runs: list[RunSummary]


class RemainingBudget(_Body):
    """Budget left after the usage in ``metrics``; never below zero (F-14.18)."""

    model_calls: int = Field(ge=0)
    tokens: int | None = Field(default=None, ge=0)
    """``None`` without a token limit."""
    runtime_seconds: float = Field(ge=0)


class RunCounters(_Body):
    """Header counters (UI §3.2). Open goals are nodes not ``VERIFIED``, ``REFUTED`` or
    ``ABANDONED``; attempts count ``proof.attempt.started``."""

    active_agents: int
    attempts: int
    verified_lemmas: int
    open_goals: int


class RunDetail(RunSummary):
    metrics: MetricsView
    created: RunCreated | None = Field(
        default=None, description="Problem, mode, limits and target; null for older runs."
    )
    remaining: RemainingBudget | None = None
    counters: RunCounters
    state_version: int = Field(
        description="Sequence of the last accepted command; ``expected_state_version`` of the "
        "next command (F-14.05)."
    )
    run_metrics: RunMetrics = Field(description="UI §12.1 run metrics (F-09.05).")


class AgentGraph(_Body):
    run_id: UUID
    sequence: int
    agents: dict[str, AgentView]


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
    return RunSummary(run_id=run_id, **view.model_dump(exclude={"created", "state_version"}))


router = APIRouter(tags=["read"])


@router.get("/runs")
def list_runs(read: Backend, status: RunStatus | None = None) -> RunList:
    summaries = [_summary(r, _replay(read, r)) for r in read.events.run_ids()]
    return RunList(runs=[s for s in summaries if status is None or s.status is status])


@router.get("/runs/{run_id}")
def get_run(read: Backend, run_id: UUID) -> RunDetail:
    replayed = _replay(read, run_id)
    state = replayed.state
    metrics = state.metrics.get(run_id, MetricsView())
    created = state.runs[run_id].created
    graph = state.proof_graphs.get(run_id, ProofGraphView())
    agents = state.agents.get(run_id, {})
    return RunDetail(
        **_summary(run_id, replayed).model_dump(),
        metrics=metrics,
        created=created,
        state_version=state.runs[run_id].state_version,
        run_metrics=_run_metrics(read, run_id, state.runs[run_id].last_sequence),
        remaining=None if created is None else _remaining(created, metrics),
        counters=RunCounters(
            active_agents=sum(a.status is AgentStatus.RUNNING for a in agents.values()),
            attempts=metrics.events_by_type.get("proof.attempt.started", 0),
            verified_lemmas=metrics.events_by_type.get("lemma.verified", 0),
            open_goals=sum(n.status not in _CLOSED for n in graph.nodes.values()),
        ),
    )


def _run_metrics(read: ReadBackend, run_id: UUID, until: int) -> RunMetrics:
    events = [e for e in read.events.read(run_id) if e.sequence <= until]
    return rebuild_run_metrics(events).get(run_id) or RunMetrics()


_CLOSED = frozenset({ProofNodeStatus.VERIFIED, ProofNodeStatus.REFUTED, ProofNodeStatus.ABANDONED})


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
    return _replay(read, run_id, LATEST if at is None else at)


@router.get("/runs/{run_id}/proof-graph")
def get_proof_graph(read: Backend, run_id: UUID) -> ProofGraph:
    replayed = _replay(read, run_id)
    graph = replayed.state.proof_graphs.get(run_id, ProofGraphView())
    return ProofGraph(run_id=run_id, sequence=replayed.sequence, graph=graph)


@router.get("/runs/{run_id}/agent-graph")
def get_agent_graph(read: Backend, run_id: UUID) -> AgentGraph:
    replayed = _replay(read, run_id)
    agents = replayed.state.agents.get(run_id, {})
    return AgentGraph(run_id=run_id, sequence=replayed.sequence, agents=agents)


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
    "ProofGraph",
    "ProofNodeDetail",
    "ReadBackend",
    "RunDetail",
    "RunList",
    "RunSummary",
    "router",
]
