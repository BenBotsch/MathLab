"""Closing runs that were active when the server stopped (F-14.13)."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from mathlab.api.read import ReadBackend, get_agent_graph, get_run
from mathlab.api.run_recovery import (
    close_orphaned_runs,
    ingest_missed_late_proofs,
    postprocess_missed_runs,
    retry_failed_ingestions,
)
from mathlab.api.runs import ProposalRequest, StartRunRequest
from mathlab.core.event_types import AgentStatusChanged, RunCompleted, validate_payload
from mathlab.core.run import RunStatus, StopReason
from mathlab.core.status import AgentStatus
from mathlab.knowledge.knowledge_ingest import ingest_on_end
from mathlab.model_adapter import FakeModelAdapter
from mathlab.post_run import post_process_on_end, retry_ingestion_on_start
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.events import EventDraft
from mathlab.storage.knowledge import KnowledgeEdge, ObjectClass
from mathlab.storage.snapshots import InMemorySnapshotStore
from test_api_runs import (
    ODD_SUM,
    VERSIONS,
    Gated,
    MemoryKnowledge,
    StoreWithRunIds,
    system,
)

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


def ended_run_with_lemma(store: StoreWithRunIds) -> tuple[UUID, UUID]:
    """A run that verified one lemma and ended, but whose post-processing never ran."""
    run_id, lemma_id = uuid4(), uuid4()
    write(store, run_id, "run.resumed", {})
    write(store, run_id, "proof.goal.created", {"proof_node_id": str(lemma_id), "goal": "g"})
    write(store, run_id, "lemma.discovered", {"lemma_id": str(lemma_id), "name": "odd_add_odd"})
    write(
        store,
        run_id,
        "lemma.verified",
        {
            "lemma_id": str(lemma_id),
            "verification_result_id": str(uuid4()),
            "artifact": "sha256:" + "a" * 64,
        },
    )
    write(store, run_id, "run.completed", {"final_status": "COMPLETED"})
    return run_id, lemma_id


def test_an_ended_run_without_postprocessing_is_ingested_at_start(tmp_path: Path) -> None:
    store, knowledge = StoreWithRunIds(), MemoryKnowledge()
    run_id, lemma_id = ended_run_with_lemma(store)
    hook = post_process_on_end(store, knowledge, VERSIONS)

    assert postprocess_missed_runs(backend(store, tmp_path), hook) == [run_id]

    [lemma] = knowledge.objects()
    assert lemma.object_id == lemma_id and lemma.source_id == run_id
    types = [e.type for e in store.read(run_id)]
    assert types.index("run.completed") < types.index("knowledge.updated")
    assert types[-1] == "run.postprocessed"


def test_an_ingested_run_creates_no_events_at_the_next_start(tmp_path: Path) -> None:
    store, knowledge = StoreWithRunIds(), MemoryKnowledge()
    ended_run_with_lemma(store)
    read = backend(store, tmp_path)
    hook = post_process_on_end(store, knowledge, VERSIONS)
    postprocess_missed_runs(read, hook)
    count = len(store.events)

    called: list[UUID] = []
    assert postprocess_missed_runs(read, called.append) == []
    assert called == [] and len(store.events) == count
    assert len(knowledge.objects()) == 1


def test_an_active_run_is_left_alone_and_a_closed_orphan_is_ingested(tmp_path: Path) -> None:
    store, knowledge = StoreWithRunIds(), MemoryKnowledge()
    orphan = uuid4()
    write(store, orphan, "run.resumed", {})
    read = backend(store, tmp_path)
    called: list[UUID] = []

    assert postprocess_missed_runs(read, called.append) == []  # still active, not ended
    assert called == []

    close_orphaned_runs(read, store, clock=lambda: NOW)
    hook = post_process_on_end(store, knowledge, VERSIONS)
    assert postprocess_missed_runs(read, hook) == [orphan]
    assert store.read(orphan)[-1].type == "run.postprocessed"


def test_a_failing_hook_call_does_not_stop_the_other_runs(tmp_path: Path) -> None:
    store = StoreWithRunIds()
    first, _ = ended_run_with_lemma(store)
    second, _ = ended_run_with_lemma(store)
    knowledge = MemoryKnowledge(fail=True)
    hook = post_process_on_end(store, knowledge, VERSIONS)

    assert set(postprocess_missed_runs(backend(store, tmp_path), hook)) == {first, second}
    for run_id in (first, second):
        assert store.read(run_id)[-1].type == "run.postprocessed"


def proposed(tmp_path: Path, store: StoreWithRunIds, *, after_end: bool) -> UUID:
    """A post-processed run without graph entry, proven by a proposal before or after its end."""

    async def scenario() -> UUID:
        gate = asyncio.Event()
        _, _, runs, _, _ = system(
            tmp_path,
            model=lambda task: Gated(FakeModelAdapter(["by\n  sorry"]), gate),
            on_run_end=post_process_on_end(store, MemoryKnowledge(fail=True), VERSIONS),
            store=store,
        )
        run_id = (await runs.start(StartRunRequest(golden_task_id=ODD_SUM))).run_id
        if not after_end:
            await runs.propose(run_id, ProposalRequest(proof="by omega"))
        gate.set()
        await asyncio.wait_for(runs.wait(run_id), 5)
        if after_end:
            await runs.propose(run_id, ProposalRequest(proof="by omega"))
        return run_id

    return asyncio.run(scenario())


def test_a_proof_accepted_after_the_end_and_never_ingested_is_ingested_at_start(
    tmp_path: Path,
) -> None:
    store, knowledge = StoreWithRunIds(), MemoryKnowledge()
    run_id = proposed(tmp_path, store, after_end=True)
    before = store.read(run_id)
    read = backend(store, tmp_path)
    hook = ingest_on_end(store, knowledge, VERSIONS)

    assert ingest_missed_late_proofs(read, hook) == [run_id]

    [theorem] = knowledge.objects()
    assert theorem.object_class is ObjectClass.THEOREM and theorem.source_id == run_id
    assert store.read(run_id)[: len(before)] == before
    assert [e.type for e in store.read(run_id)[len(before) :]] == ["knowledge.updated"]
    assert ingest_missed_late_proofs(read, hook) == []  # announced now


def test_a_proof_before_the_end_is_left_to_post_processing(tmp_path: Path) -> None:
    store = StoreWithRunIds()
    proposed(tmp_path, store, after_end=False)

    called: list[UUID] = []
    assert ingest_missed_late_proofs(backend(store, tmp_path), called.append) == []
    assert called == []


def run_with_failed_ingestion(store: StoreWithRunIds, tmp_path: Path) -> tuple[UUID, UUID]:
    run_id, lemma_id = ended_run_with_lemma(store)
    hook = post_process_on_end(store, MemoryKnowledge(fail=True), VERSIONS)
    postprocess_missed_runs(backend(store, tmp_path), hook)
    return run_id, lemma_id


def retry(store: StoreWithRunIds, knowledge: MemoryKnowledge, tmp_path: Path) -> list[UUID]:
    hook = retry_ingestion_on_start(store, knowledge, VERSIONS)
    return retry_failed_ingestions(backend(store, tmp_path), hook)


def test_a_failed_ingestion_is_repeated_at_the_next_start(tmp_path: Path) -> None:
    store, knowledge = StoreWithRunIds(), MemoryKnowledge()
    run_id, lemma_id = run_with_failed_ingestion(store, tmp_path)
    before = store.read(run_id)

    assert retry(store, knowledge, tmp_path) == [run_id]

    assert [o.object_id for o in knowledge.objects()] == [lemma_id]
    events = store.read(run_id)
    assert events[: len(before)] == before  # run.postprocessed stays as it is
    assert [e.type for e in events[len(before) :]] == [
        "knowledge.updated",
        "run.knowledge.ingested",
    ]
    assert events[-1].payload == {
        "knowledge_entry_ids": [str(lemma_id)],
        "knowledge_skipped": [],
    }
    assert events[-1].parent_event_id == before[-1].event_id
    assert retry(store, knowledge, tmp_path) == []
    assert store.read(run_id) == events


def test_a_successful_ingestion_is_not_repeated(tmp_path: Path) -> None:
    store, knowledge = StoreWithRunIds(), MemoryKnowledge()
    run_id, _ = ended_run_with_lemma(store)
    postprocess_missed_runs(
        backend(store, tmp_path), post_process_on_end(store, knowledge, VERSIONS)
    )
    before = store.read(run_id)

    assert retry(store, knowledge, tmp_path) == []
    assert store.read(run_id) == before


def test_a_repeated_failure_writes_no_event_and_is_tried_again(tmp_path: Path) -> None:
    store = StoreWithRunIds()
    run_id, lemma_id = run_with_failed_ingestion(store, tmp_path)
    before = store.read(run_id)

    assert retry(store, MemoryKnowledge(fail=True), tmp_path) == [run_id]
    assert store.read(run_id) == before

    knowledge = MemoryKnowledge()
    assert retry(store, knowledge, tmp_path) == [run_id]
    assert [o.object_id for o in knowledge.objects()] == [lemma_id]


class FailingEdges(MemoryKnowledge):
    """Stores objects, but fails at the first edge until ``down`` is cleared."""

    down = True

    def add_edge(self, edge: KnowledgeEdge) -> KnowledgeEdge:
        if self.down:
            raise RuntimeError("knowledge store down")
        return super().add_edge(edge)


def test_a_repeat_after_a_partial_ingestion_duplicates_nothing(tmp_path: Path) -> None:
    store, knowledge = StoreWithRunIds(), FailingEdges()
    run_id, first = ended_run_with_lemma(store)
    second = uuid4()
    write(
        store,
        run_id,
        "lemma.verified",
        {
            "lemma_id": str(second),
            "verification_result_id": str(uuid4()),
            "artifact": "sha256:" + "b" * 64,
        },
    )
    write(
        store,
        run_id,
        "proof.relation.added",
        {"source_id": str(first), "target_node_id": str(second), "relation": "DEPENDS_ON"},
    )
    postprocess_missed_runs(
        backend(store, tmp_path), post_process_on_end(store, knowledge, VERSIONS)
    )
    assert len(knowledge.objects()) == 2 and not knowledge.edges()  # aborted half way

    knowledge.down = False
    assert retry(store, knowledge, tmp_path) == [run_id]

    assert sorted(o.object_id for o in knowledge.objects()) == sorted([first, second])
    [edge] = knowledge.edges()
    announced = [
        str(e.payload["entity_id"]) for e in store.read(run_id) if e.type == "knowledge.updated"
    ]
    assert sorted(announced) == sorted(map(str, [first, second, edge.edge_id]))
