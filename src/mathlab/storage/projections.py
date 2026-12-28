"""Projections derived from the event log (ARCH §9.4; UI §15.3; F-02.05).

Four views: run state, proof graph, agent states and metrics. Each is a ``Projection`` for
``ProjectionRunner`` (F-02.04) and exposes ``state()``, a frozen model. ``ResearchProjection``
bundles all four. ``rebuild`` replays a log into a fresh instance; replaying the full log
must give the same state as the projection that followed the events live.

Projections only read facts that events carry. A node or step becomes ``VERIFIED`` only
through ``proof.step.verified`` or ``proof.completed``, whose payloads require a
``verification_result_id`` (WORKFLOW invariant "no VERIFIED without proof").

Status changes come only from the events that state them (F-02.10). A run is ``PAUSED`` from
``run.paused`` until ``run.resumed``; other events in between, such as agents reporting their
pause, leave it paused. An agent's status comes from ``agent.status.changed`` (F-07.03), which
the orchestrator writes for every pause, resume and end (``FINISHED``, ``FAILED``,
``CANCELLED``), together with its reason. ``run.paused`` and ``run.resumed`` also move the
agents of the run, because a pause by the checkpointed search (F-08.05) has no per-agent event.
The view keeps the last event the agent wrote, so a crash shows its last known activity (UI
§18.2; F-14.07). ``run.completed`` closes only agents without an end event, e.g. after a
backend crash (F-14.22). Projections live in memory;
``mathlab.storage.snapshots`` persists them per run (F-02.06).
"""

from collections import Counter
from collections.abc import Iterable
from datetime import datetime
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict

from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    AgentStarted,
    AgentStatusChanged,
    BudgetUpdated,
    CommandAccepted,
    ProofCompleted,
    ProofGoalAbandoned,
    ProofGoalCreated,
    ProofStepAccepted,
    ProofStepProposed,
    ProofStepRejected,
    ProofStepVerified,
    ProofVerificationFailed,
    ProofVerificationRevoked,
    RunCompleted,
    RunCreated,
    RunPaused,
    RunResumed,
    validate_payload,
)
from mathlab.core.revocation import REVOKED_TYPE
from mathlab.core.run import RunStatus
from mathlab.core.status import AgentStatus, ProofNodeStatus, VerificationStatus
from mathlab.storage.projection import ProjectionRunner


class _State(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class RunView(_State):
    status: RunStatus
    last_sequence: int
    pause_reason: str | None = None
    created: RunCreated | None = None
    """Payload of ``run.created``; ``None`` for runs from before F-14.18."""
    state_version: int = 0
    """Sequence of the last ``command.accepted``, as the Control API counts it (F-15.04)."""
    started_at: AwareDatetime | None = None
    """Timestamp of the run's first event (F-15.27)."""


class StepView(_State):
    attempt_id: UUID
    tactic: str
    proof_node_id: UUID | None
    accepted: bool = False
    verification: VerificationStatus = VerificationStatus.OPEN
    verification_result_id: UUID | None = None
    verified_by: tuple[UUID, ...] = ()
    """Result of every ``proof.step.verified`` of the step that is not withdrawn."""


class NodeView(_State):
    goal: str
    parent_node_id: UUID | None
    status: ProofNodeStatus = ProofNodeStatus.WAITING


class AttemptView(_State):
    verification: VerificationStatus = VerificationStatus.OPEN
    verification_result_id: UUID | None = None
    failure_code: str | None = None
    verified_by: tuple[UUID, ...] = ()
    """Result of every ``proof.completed`` of the attempt that is not withdrawn."""


class ProofGraphView(_State):
    nodes: dict[UUID, NodeView] = {}
    steps: dict[UUID, StepView] = {}
    attempts: dict[UUID, AttemptView] = {}


class AgentActivity(_State):
    """The last event an agent wrote, apart from its status changes."""

    sequence: int
    type: str
    timestamp: datetime


class AgentView(_State):
    agent_version: str
    execution_id: UUID
    status: AgentStatus
    reason: str | None = None
    """Why the agent ended ``FAILED`` or ``CANCELLED``, from ``agent.status.changed``."""
    last_activity: AgentActivity | None = None


class MetricsView(_State):
    events_by_type: dict[str, int] = {}
    steps_proposed: int = 0
    steps_verified: int = 0
    steps_rejected: int = 0
    failures_by_code: dict[str, int] = {}
    model_calls_used: int = 0
    tokens_used: int | None = None
    runtime_seconds_used: float = 0.0


class ResearchState(_State):
    runs: dict[UUID, RunView]
    proof_graphs: dict[UUID, ProofGraphView]
    agents: dict[UUID, dict[str, AgentView]]
    metrics: dict[UUID, MetricsView]

    def for_run(self, run_id: UUID) -> "ResearchState":
        """The part of this state that belongs to ``run_id``."""
        return ResearchState(
            runs={k: v for k, v in self.runs.items() if k == run_id},
            proof_graphs={k: v for k, v in self.proof_graphs.items() if k == run_id},
            agents={k: v for k, v in self.agents.items() if k == run_id},
            metrics={k: v for k, v in self.metrics.items() if k == run_id},
        )


_FINAL_AGENT_STATUS = {
    RunStatus.COMPLETED: AgentStatus.FINISHED,
    RunStatus.FAILED: AgentStatus.FAILED,
    RunStatus.CANCELLED: AgentStatus.CANCELLED,
}


class RunStateProjection:
    """Status of each run."""

    def __init__(self) -> None:
        self._runs: dict[UUID, RunView] = {}

    def apply(self, event: EventEnvelope) -> None:
        payload = validate_payload(event)
        current = self._runs.get(event.run_id)
        status, reason = RunStatus.RUNNING, None
        if current is not None:
            status, reason = current.status, current.pause_reason
        if isinstance(payload, RunPaused):
            status, reason = RunStatus.PAUSED, payload.reason
        elif isinstance(payload, RunResumed) and status is RunStatus.PAUSED:
            status, reason = RunStatus.RUNNING, None
        elif isinstance(payload, RunCompleted):
            status, reason = payload.final_status, None
        created = payload if isinstance(payload, RunCreated) else None
        if created is None and current is not None:
            created = current.created
        version = current.state_version if current is not None else 0
        if isinstance(payload, CommandAccepted):
            version = event.sequence
        self._runs[event.run_id] = RunView(
            status=status,
            last_sequence=event.sequence,
            pause_reason=reason,
            created=created,
            state_version=version,
            started_at=event.timestamp if current is None else current.started_at,
        )

    def state(self) -> dict[UUID, RunView]:
        return dict(self._runs)


def _without[View: (StepView, AttemptView)](view: View, result_id: UUID) -> View:
    """``view`` without the support of ``result_id``; open if nothing else verifies it."""
    rest = tuple(r for r in view.verified_by if r != result_id)
    update: dict[str, object] = {"verified_by": rest}
    if view.verification_result_id == result_id:
        update["verification_result_id"] = rest[-1] if rest else None
        update["verification"] = VerificationStatus.VERIFIED if rest else VerificationStatus.OPEN
    return view.model_copy(update=update)


def _withdraw(
    result_id: UUID,
    nodes: dict[UUID, NodeView],
    steps: dict[UUID, StepView],
    attempts: dict[UUID, AttemptView],
) -> None:
    """Open everything that only ``result_id`` had verified (F-04.29)."""
    touched = [k for k, s in steps.items() if result_id in s.verified_by]
    for step_id in touched:
        steps[step_id] = _without(steps[step_id], result_id)
    proven = {
        s.proof_node_id for s in steps.values() if s.verification is VerificationStatus.VERIFIED
    }
    for step_id in touched:
        node_id = steps[step_id].proof_node_id
        if node_id in nodes and node_id not in proven:
            nodes[node_id] = nodes[node_id].model_copy(update={"status": ProofNodeStatus.WAITING})
    for attempt_id, attempt in attempts.items():
        if result_id in attempt.verified_by:
            attempts[attempt_id] = _without(attempt, result_id)


class ProofGraphProjection:
    """Goals, steps and attempts per run."""

    def __init__(self) -> None:
        self._graphs: dict[UUID, ProofGraphView] = {}

    def apply(self, event: EventEnvelope) -> None:
        payload = validate_payload(event)
        g = self._graphs.get(event.run_id, ProofGraphView())
        nodes, steps, attempts = dict(g.nodes), dict(g.steps), dict(g.attempts)
        if isinstance(payload, ProofGoalCreated):
            nodes[payload.proof_node_id] = NodeView(
                goal=payload.goal, parent_node_id=payload.parent_node_id
            )
        elif isinstance(payload, ProofGoalAbandoned) and payload.proof_node_id in nodes:
            node = nodes[payload.proof_node_id]
            if node.status is not ProofNodeStatus.VERIFIED:
                nodes[payload.proof_node_id] = node.model_copy(
                    update={"status": ProofNodeStatus.ABANDONED}
                )
        elif isinstance(payload, ProofStepProposed):
            steps[payload.step_id] = StepView(
                attempt_id=payload.attempt_id,
                tactic=payload.tactic,
                proof_node_id=event.proof_node_id,
            )
        elif isinstance(payload, ProofStepAccepted) and payload.step_id in steps:
            steps[payload.step_id] = steps[payload.step_id].model_copy(update={"accepted": True})
        elif isinstance(payload, ProofStepVerified) and payload.step_id in steps:
            step = steps[payload.step_id].model_copy(
                update={
                    "verification": VerificationStatus.VERIFIED,
                    "verification_result_id": payload.verification_result_id,
                    "verified_by": (
                        *steps[payload.step_id].verified_by,
                        payload.verification_result_id,
                    ),
                }
            )
            steps[payload.step_id] = step
            if step.proof_node_id in nodes:
                nodes[step.proof_node_id] = nodes[step.proof_node_id].model_copy(
                    update={"status": ProofNodeStatus.VERIFIED}
                )
        elif isinstance(payload, ProofStepRejected) and payload.step_id in steps:
            steps[payload.step_id] = steps[payload.step_id].model_copy(
                update={"verification": VerificationStatus.REJECTED}
            )
        elif isinstance(payload, ProofCompleted):
            before = attempts.get(payload.attempt_id, AttemptView())
            attempts[payload.attempt_id] = AttemptView(
                verification=VerificationStatus.VERIFIED,
                verification_result_id=payload.verification_result_id,
                verified_by=(*before.verified_by, payload.verification_result_id),
            )
        elif isinstance(payload, ProofVerificationFailed):
            before = attempts.get(payload.attempt_id, AttemptView())
            attempts[payload.attempt_id] = AttemptView(
                verification=VerificationStatus.REJECTED,
                failure_code=payload.failure_code.value,
                verified_by=before.verified_by,
            )
        elif isinstance(payload, ProofVerificationRevoked):
            self.withdraw(event.run_id, payload.verification_result_id)
            return
        else:
            return
        self._graphs[event.run_id] = ProofGraphView(nodes=nodes, steps=steps, attempts=attempts)

    def withdraw(self, run_id: UUID, result_id: UUID) -> None:
        """Open what only ``result_id`` had verified in the graph of ``run_id``."""
        g = self._graphs.get(run_id)
        if g is None:
            return
        nodes, steps, attempts = dict(g.nodes), dict(g.steps), dict(g.attempts)
        _withdraw(result_id, nodes, steps, attempts)
        self._graphs[run_id] = ProofGraphView(nodes=nodes, steps=steps, attempts=attempts)

    def state(self) -> dict[UUID, ProofGraphView]:
        return dict(self._graphs)


def _move(
    agents: dict[str, AgentView], source: set[AgentStatus], target: AgentStatus
) -> dict[str, AgentView]:
    return {
        name: a.model_copy(update={"status": target}) if a.status in source else a
        for name, a in agents.items()
    }


class AgentStateProjection:
    """Agents per run with their status."""

    def __init__(self) -> None:
        self._agents: dict[UUID, dict[str, AgentView]] = {}

    def apply(self, event: EventEnvelope) -> None:
        payload = validate_payload(event)
        agents = dict(self._agents.get(event.run_id, {}))
        if isinstance(payload, AgentStarted):
            agents[payload.agent_id] = AgentView(
                agent_version=payload.agent_version,
                execution_id=payload.execution_id,
                status=AgentStatus.RUNNING,
            )
        elif isinstance(payload, AgentStatusChanged):
            if payload.agent_id not in agents:
                return
            agents[payload.agent_id] = agents[payload.agent_id].model_copy(
                update={"status": payload.status, "reason": payload.reason}
            )
        elif isinstance(payload, RunPaused):
            agents = _move(agents, {AgentStatus.RUNNING}, AgentStatus.PAUSED)
        elif isinstance(payload, RunResumed):
            agents = _move(agents, {AgentStatus.PAUSED}, AgentStatus.RUNNING)
        elif isinstance(payload, RunCompleted):
            final = _FINAL_AGENT_STATUS[payload.final_status]
            agents = _move(agents, {AgentStatus.RUNNING, AgentStatus.PAUSED}, final)
        elif event.agent_id not in agents:
            return
        if event.agent_id in agents and not isinstance(payload, AgentStatusChanged):
            activity = AgentActivity(
                sequence=event.sequence, type=event.type, timestamp=event.timestamp
            )
            agents[event.agent_id] = agents[event.agent_id].model_copy(
                update={"last_activity": activity}
            )
        self._agents[event.run_id] = dict(sorted(agents.items()))

    def state(self) -> dict[UUID, dict[str, AgentView]]:
        return {run: dict(agents) for run, agents in self._agents.items()}


class MetricsProjection:
    """Counts and budget per run."""

    def __init__(self) -> None:
        self._metrics: dict[UUID, MetricsView] = {}

    def apply(self, event: EventEnvelope) -> None:
        payload = validate_payload(event)
        m = self._metrics.get(event.run_id, MetricsView())
        by_type = Counter(m.events_by_type)
        by_type[event.type] += 1
        failures = Counter(m.failures_by_code)
        update: dict[str, object] = {"events_by_type": dict(sorted(by_type.items()))}
        if isinstance(payload, ProofStepProposed):
            update["steps_proposed"] = m.steps_proposed + 1
        elif isinstance(payload, ProofStepVerified):
            update["steps_verified"] = m.steps_verified + 1
        elif isinstance(payload, ProofStepRejected):
            update["steps_rejected"] = m.steps_rejected + 1
            if payload.failure_code is not None:
                failures[payload.failure_code.value] += 1
        elif isinstance(payload, ProofVerificationFailed):
            failures[payload.failure_code.value] += 1
        elif isinstance(payload, BudgetUpdated):
            update |= {
                "model_calls_used": payload.model_calls_used,
                "tokens_used": payload.tokens_used,
                "runtime_seconds_used": payload.runtime_seconds_used,
            }
        update["failures_by_code"] = dict(sorted(failures.items()))
        self._metrics[event.run_id] = m.model_copy(update=update)

    def uncount_verified(self, run_id: UUID, steps: int) -> None:
        """Take ``steps`` withdrawn steps out of ``steps_verified``."""
        m = self._metrics.get(run_id)
        if m is not None and steps:
            update = {"steps_verified": max(0, m.steps_verified - steps)}
            self._metrics[run_id] = m.model_copy(update=update)

    def state(self) -> dict[UUID, MetricsView]:
        return dict(self._metrics)


class ResearchProjection:
    """All four views, fed by one ``ProjectionRunner``."""

    def __init__(self) -> None:
        self.runs = RunStateProjection()
        self.proof_graphs = ProofGraphProjection()
        self.agents = AgentStateProjection()
        self.metrics = MetricsProjection()

    @classmethod
    def restore(cls, state: ResearchState) -> "ResearchProjection":
        """A projection that continues from ``state``, e.g. a snapshot (F-02.06)."""
        projection = cls()
        projection.runs._runs = dict(state.runs)
        projection.proof_graphs._graphs = dict(state.proof_graphs)
        projection.agents._agents = {run: dict(a) for run, a in state.agents.items()}
        projection.metrics._metrics = dict(state.metrics)
        return projection

    def apply(self, event: EventEnvelope) -> None:
        if event.type == REVOKED_TYPE:
            payload = validate_payload(event)
            assert isinstance(payload, ProofVerificationRevoked)
            # Needs the graph as it was before the withdrawal.
            self._uncount(event.run_id, payload.verification_result_id)
        for view in (self.runs, self.proof_graphs, self.agents, self.metrics):
            view.apply(event)

    def withdraw(self, run_id: UUID, result_id: UUID) -> None:
        """Apply a later withdrawal to this state without consuming its event.

        For a state of an earlier sequence, which must not show a withdrawn result either.
        """
        self._uncount(run_id, result_id)
        self.proof_graphs.withdraw(run_id, result_id)

    def _uncount(self, run_id: UUID, result_id: UUID) -> None:
        graph = self.proof_graphs._graphs.get(run_id, ProofGraphView())
        steps = sum(s.verified_by.count(result_id) for s in graph.steps.values())
        self.metrics.uncount_verified(run_id, steps)

    def state(self) -> ResearchState:
        return ResearchState(
            runs=self.runs.state(),
            proof_graphs=self.proof_graphs.state(),
            agents=self.agents.state(),
            metrics=self.metrics.state(),
        )


def rebuild(events: Iterable[EventEnvelope]) -> ResearchState:
    """Replay ``events`` (sequence order per run) into a fresh projection."""
    projection = ResearchProjection()
    runner = ProjectionRunner(projection)
    for event in events:
        runner.process(event)
    return projection.state()


__all__ = [
    "AgentStateProjection",
    "AgentView",
    "AttemptView",
    "MetricsProjection",
    "MetricsView",
    "NodeView",
    "ProofGraphProjection",
    "ProofGraphView",
    "ResearchProjection",
    "ResearchState",
    "RunStateProjection",
    "RunView",
    "StepView",
    "rebuild",
]
