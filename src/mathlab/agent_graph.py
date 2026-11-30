"""Agent execution graph of a run (UI §5, §5.1; F-18.03).

The graph shows the operational execution, not the mathematical proof logic. Nodes are agent
executions from ``agent.started``. Edges are derived only from facts the event log carries:

* ``ASSIGNMENT``: a task handed back by the execution of ``parent_task_id`` (ARCH §6.4) was
  assigned to the target execution.
* ``RESULT``: an assigned execution ended ``FINISHED`` and its result returns to the execution
  that handed the task back.
* ``DATA_FLOW``: the target execution proposed a step on a proof node whose goal the source
  execution created. The event envelope names the agent, not the execution, so the event is
  attributed to that agent's latest started execution.
* ``DEPENDENCY``: operational order of workflow B (ARCH §7.2). An execution of a workflow step
  runs after the executions of the nearest earlier step that started before it.

No edge kind claims a mathematical dependency: UI §5.1 forbids deriving one from messages
between agents, so no kind is called ``DEPENDS_ON`` like the proof graph edge of that name.
Edges are deduplicated per (kind, source, target) and kept in order of first appearance.
"""

from collections.abc import Iterable
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    AgentStarted,
    AgentStatusChanged,
    ProofGoalCreated,
    ProofStepProposed,
    validate_payload,
)
from mathlab.core.run import WORKFLOW_B, WorkflowStep
from mathlab.core.status import AgentStatus


class AgentEdgeKind(StrEnum):
    """Operational relation between two agent executions (UI §5.1)."""

    ASSIGNMENT = "ASSIGNMENT"
    RESULT = "RESULT"
    DATA_FLOW = "DATA_FLOW"
    DEPENDENCY = "DEPENDENCY"


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class AgentExecutionNode(_Model):
    execution_id: UUID
    agent_id: str
    task_id: str | None = None
    parent_task_id: str | None = None
    workflow_step: WorkflowStep | None = None


class AgentEdge(_Model):
    kind: AgentEdgeKind
    source: UUID
    target: UUID


class AgentExecutionGraph(_Model):
    executions: tuple[AgentExecutionNode, ...] = ()
    edges: tuple[AgentEdge, ...] = ()


_STEP_INDEX = {step: i for i, step in enumerate(WORKFLOW_B)}


def build_agent_graph(events: Iterable[EventEnvelope]) -> AgentExecutionGraph:
    """Fold ``events`` of one run, in order, into its agent execution graph."""
    nodes: dict[UUID, AgentExecutionNode] = {}
    current: dict[str, UUID] = {}  # agent_id -> latest started execution
    by_task: dict[str, UUID] = {}  # task_id -> latest execution of that task
    goal_creator: dict[UUID, UUID] = {}  # proof node -> execution that created its goal
    edges: dict[tuple[AgentEdgeKind, UUID, UUID], None] = {}

    def add(kind: AgentEdgeKind, source: UUID, target: UUID) -> None:
        if source != target:
            edges.setdefault((kind, source, target), None)

    for event in events:
        payload = validate_payload(event)
        if isinstance(payload, AgentStarted):
            node = AgentExecutionNode(
                execution_id=payload.execution_id,
                agent_id=payload.agent_id,
                task_id=payload.task_id,
                parent_task_id=payload.parent_task_id,
                workflow_step=payload.workflow_step,
            )
            if payload.parent_task_id in by_task:
                add(AgentEdgeKind.ASSIGNMENT, by_task[payload.parent_task_id], node.execution_id)
            if node.workflow_step is not None:
                for earlier in _previous_step(nodes.values(), node.workflow_step):
                    add(AgentEdgeKind.DEPENDENCY, earlier, node.execution_id)
            nodes[node.execution_id] = node
            current[payload.agent_id] = node.execution_id
            if payload.task_id is not None:
                by_task[payload.task_id] = node.execution_id
        elif isinstance(payload, AgentStatusChanged):
            node_or_none = nodes.get(payload.execution_id)
            if (
                payload.status is AgentStatus.FINISHED
                and node_or_none is not None
                and node_or_none.parent_task_id in by_task
            ):
                add(
                    AgentEdgeKind.RESULT,
                    node_or_none.execution_id,
                    by_task[node_or_none.parent_task_id],
                )
        elif isinstance(payload, ProofGoalCreated):
            if event.agent_id in current:
                goal_creator[payload.proof_node_id] = current[event.agent_id]
        elif isinstance(payload, ProofStepProposed):
            node_id = event.proof_node_id
            if node_id in goal_creator and event.agent_id in current:
                add(AgentEdgeKind.DATA_FLOW, goal_creator[node_id], current[event.agent_id])
    return AgentExecutionGraph(
        executions=tuple(nodes.values()),
        edges=tuple(AgentEdge(kind=k, source=s, target=t) for k, s, t in edges),
    )


def _previous_step(nodes: Iterable[AgentExecutionNode], step: WorkflowStep) -> list[UUID]:
    """Executions of the nearest workflow step before ``step`` that has any execution."""
    earlier = [
        n for n in nodes if n.workflow_step and _STEP_INDEX[n.workflow_step] < _STEP_INDEX[step]
    ]
    if not earlier:
        return []
    nearest = max(_STEP_INDEX[n.workflow_step] for n in earlier if n.workflow_step)
    return [
        n.execution_id
        for n in earlier
        if n.workflow_step and _STEP_INDEX[n.workflow_step] == nearest
    ]


__all__ = [
    "AgentEdge",
    "AgentEdgeKind",
    "AgentExecutionGraph",
    "AgentExecutionNode",
    "build_agent_graph",
]
