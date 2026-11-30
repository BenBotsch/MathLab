"""Agent execution graph (F-18.03): labelled operational edges from the event log."""

from pathlib import Path
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from mathlab.agent_graph import AgentEdgeKind, build_agent_graph
from mathlab.api import API_PREFIX, create_app
from mathlab.api.read import AgentGraph, ReadBackend
from mathlab.core.event import EventEnvelope
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.snapshots import InMemorySnapshotStore
from mathlab.testing.events import Log, step_proposed


class OneRunLog:
    def __init__(self, log: Log) -> None:
        self._log = log

    def read(self, run_id: UUID, after_sequence: int = 0) -> list[EventEnvelope]:
        return [e for e in self._log.events if e.run_id == run_id and e.sequence > after_sequence]

    def run_ids(self) -> list[UUID]:
        return [self._log.run_id]


EXECUTIONS = ("orchestrator", "planner", "induction", "symbolic", "verifier", "knowledge")


def started(log: Log, agent: str, execution: UUID, **fields: str) -> None:
    payload = {"agent_id": agent, "agent_version": "1", "execution_id": str(execution), **fields}
    log.add("agent.started", payload, agent_id=agent)


def finished(log: Log, agent: str, execution: UUID) -> None:
    payload = {"agent_id": agent, "execution_id": str(execution), "status": "FINISHED"}
    log.add("agent.status.changed", payload, agent_id=agent)


def reference_run() -> tuple[Log, dict[str, UUID]]:
    """A run shaped like the UI §5.1 example, plus a data flow and a workflow order."""
    log = Log()
    x = {name: uuid4() for name in EXECUTIONS}
    node = uuid4()
    log.add("problem.created", {"problem_id": str(uuid4()), "title": "Odd sums"})
    started(log, "orchestrator", x["orchestrator"], task_id="t-root")
    started(log, "planner", x["planner"], task_id="t-plan", parent_task_id="t-root")
    log.add("proof.goal.created", {"proof_node_id": str(node), "goal": "g"}, agent_id="planner")
    started(log, "induction", x["induction"], task_id="t-ind", parent_task_id="t-plan")
    started(log, "symbolic", x["symbolic"], task_id="t-sym", parent_task_id="t-plan")
    log.add(
        "proof.step.proposed",
        step_proposed(uuid4(), uuid4()),
        agent_id="induction",
        proof_node_id=node,
    )
    finished(log, "induction", x["induction"])
    started(log, "verifier", x["verifier"], workflow_step="RECORD_PROGRESS", parent_task_id="t-ind")
    started(log, "knowledge", x["knowledge"], workflow_step="CHECK_REUSE")
    return log, x


def edges(log: Log) -> set[tuple[AgentEdgeKind, UUID, UUID]]:
    return {(e.kind, e.source, e.target) for e in build_agent_graph(log.events).edges}


def test_edges_carry_assignment_result_data_flow_and_dependency() -> None:
    log, x = reference_run()
    assert edges(log) == {
        (AgentEdgeKind.ASSIGNMENT, x["orchestrator"], x["planner"]),
        (AgentEdgeKind.ASSIGNMENT, x["planner"], x["induction"]),
        (AgentEdgeKind.ASSIGNMENT, x["planner"], x["symbolic"]),
        (AgentEdgeKind.ASSIGNMENT, x["induction"], x["verifier"]),
        (AgentEdgeKind.RESULT, x["induction"], x["planner"]),
        (AgentEdgeKind.DATA_FLOW, x["planner"], x["induction"]),
        (AgentEdgeKind.DEPENDENCY, x["verifier"], x["knowledge"]),
    }
    assert len(build_agent_graph(log.events).executions) == len(EXECUTIONS)


def test_no_edge_kind_is_a_mathematical_dependency() -> None:
    assert "DEPENDS_ON" not in {k.value for k in AgentEdgeKind}


def test_failed_execution_returns_no_result() -> None:
    log, x = reference_run()
    payload = {"agent_id": "symbolic", "execution_id": str(x["symbolic"]), "status": "FAILED"}
    log.add("agent.status.changed", payload, agent_id="symbolic")
    assert not any(
        kind is AgentEdgeKind.RESULT and source == x["symbolic"] for kind, source, _ in edges(log)
    )


def test_repeated_events_yield_one_edge_each() -> None:
    log, x = reference_run()
    finished(log, "induction", x["induction"])
    graph = build_agent_graph(log.events)
    assert len(graph.edges) == len({(e.kind, e.source, e.target) for e in graph.edges})


def test_endpoint_returns_executions_and_edges_up_to_the_replayed_sequence(tmp_path: Path) -> None:
    log, x = reference_run()
    backend = ReadBackend(
        OneRunLog(log), InMemorySnapshotStore(), FileSystemArtifactStore(tmp_path)
    )
    client = TestClient(create_app(backend))
    body = AgentGraph.model_validate(
        client.get(f"{API_PREFIX}/runs/{log.run_id}/agent-graph").json()
    )
    assert {e.execution_id for e in body.executions} == set(x.values())
    assert {(e.kind, e.source, e.target) for e in body.edges} == edges(log)
