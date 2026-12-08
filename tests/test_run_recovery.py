"""Closing runs that were active when the server stopped (F-14.13)."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from mathlab.api.read import ReadBackend, get_agent_graph, get_run
from mathlab.core.event_types import AgentStatusChanged, RunCompleted, validate_payload
from mathlab.core.run import RunStatus, StopReason
from mathlab.core.status import AgentStatus
from mathlab.run_recovery import close_orphaned_runs
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.events import EventDraft
from mathlab.storage.snapshots import InMemorySnapshotStore
from test_api_runs import StoreWithRunIds

NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)
PROBLEM = uuid4()


def write(store: StoreWithRunIds, run_id: UUID, type_: str, payload: dict[str, Any]) -> None:
    store.append(
        EventDraft(
            event_id=uuid4(),
            timestamp=NOW,
            type=type_,
            schema_version=1,
            run_id=run_id,
            trace_id=uuid4(),
            payload=payload,
            problem_id=PROBLEM,
        )
    )


def history(store: StoreWithRunIds) -> dict[str, UUID]:
    runs = {name: uuid4() for name in ("running", "paused", "completed", "cancelled")}
    for run_id in runs.values():
        write(store, run_id, "run.resumed", {})
    write(store, runs["running"], "run.resumed", {})
    write(store, runs["paused"], "run.paused", {"reason": "look at lemma 2"})
    write(store, runs["completed"], "run.completed", {"final_status": "COMPLETED"})
    write(store, runs["cancelled"], "run.completed", {"final_status": "CANCELLED"})
    return runs


def backend(store: StoreWithRunIds, tmp_path: Path) -> ReadBackend:
    return ReadBackend(store, InMemorySnapshotStore(), FileSystemArtifactStore(tmp_path))


def test_active_runs_are_closed_with_their_own_event(tmp_path: Path) -> None:
    store = StoreWithRunIds()
    runs = history(store)
    before = list(store.events)
    read = backend(store, tmp_path)

    closed = close_orphaned_runs(read, store, clock=lambda: NOW)

    assert set(closed) == {runs["running"], runs["paused"]}
    assert store.events[: len(before)] == before  # history unchanged
    for name in ("running", "paused"):
        events = store.read(runs[name])
        assert [e.sequence for e in events] == list(range(1, len(events) + 1))
        last = events[-1]
        assert last.type == "run.completed" and last.problem_id == PROBLEM
        assert validate_payload(last) == RunCompleted(
            final_status=RunStatus.FAILED, stop_reason=StopReason.BACKEND_RESTART
        )
        assert get_run(read, runs[name]).status is RunStatus.FAILED
    for name, status in (("completed", RunStatus.COMPLETED), ("cancelled", RunStatus.CANCELLED)):
        assert len(store.read(runs[name])) == 2
        assert get_run(read, runs[name]).status is status


def test_a_second_start_closes_nothing(tmp_path: Path) -> None:
    store = StoreWithRunIds()
    history(store)
    read = backend(store, tmp_path)
    close_orphaned_runs(read, store)
    count = len(store.events)
    assert close_orphaned_runs(read, store) == []
    assert len(store.events) == count


def test_an_empty_log_closes_nothing(tmp_path: Path) -> None:
    assert close_orphaned_runs(backend(StoreWithRunIds(), tmp_path), StoreWithRunIds()) == []


def test_agents_left_active_by_a_crash_are_cancelled_with_their_own_events(
    tmp_path: Path,
) -> None:
    store = StoreWithRunIds()
    run_id = uuid4()
    executions = {name: uuid4() for name in ("prover", "critic", "searcher")}
    write(store, run_id, "run.resumed", {})
    for name, execution in executions.items():
        write(
            store,
            run_id,
            "agent.started",
            {"agent_id": name, "agent_version": "1", "execution_id": str(execution)},
        )
    write(
        store,
        run_id,
        "agent.status.changed",
        {"agent_id": "critic", "execution_id": str(executions["critic"]), "status": "FINISHED"},
    )
    write(
        store,
        run_id,
        "agent.status.changed",
        {"agent_id": "searcher", "execution_id": str(executions["searcher"]), "status": "PAUSED"},
    )
    before = list(store.read(run_id))
    read = backend(store, tmp_path)

    close_orphaned_runs(read, store, clock=lambda: NOW)

    events = store.read(run_id)
    assert events[: len(before)] == before  # history unchanged
    assert [e.sequence for e in events] == list(range(1, len(events) + 1))
    added = events[len(before) :]
    assert [e.type for e in added] == [
        "agent.status.changed",
        "agent.status.changed",
        "run.completed",
    ]
    payloads = [validate_payload(e) for e in added[:2]]
    cancelled = [p for p in payloads if isinstance(p, AgentStatusChanged)]
    assert len(cancelled) == len(payloads)
    assert [(p.agent_id, p.execution_id, p.status) for p in cancelled] == [
        ("prover", executions["prover"], AgentStatus.CANCELLED),
        ("searcher", executions["searcher"], AgentStatus.CANCELLED),
    ]
    assert all(p.reason for p in cancelled)
    assert [e.agent_id for e in added[:2]] == ["prover", "searcher"]
    graph = get_agent_graph(read, run_id)
    statuses = {name: view.status for name, view in graph.agents.items()}
    assert statuses == {
        "prover": AgentStatus.CANCELLED,
        "critic": AgentStatus.FINISHED,
        "searcher": AgentStatus.CANCELLED,
    }
    assert not any(s in (AgentStatus.RUNNING, AgentStatus.PAUSED) for s in statuses.values())
