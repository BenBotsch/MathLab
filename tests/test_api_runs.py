"""Starting runs and the golden suite over the API (F-14.12, F-14.15, F-14.17).

The checker is the fake from the golden-suite tests: it accepts every proof except ``sorry``.
"""

import asyncio
import json
import logging
import os
import threading
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import JsonValue

from mathlab.agents.tactic_generator import VERIFICATION_AGENT
from mathlab.api import API_PREFIX, create_app
from mathlab.api.control import CommandRequest, CommandService
from mathlab.api.errors import ApiError
from mathlab.api.read import ReadBackend, get_run
from mathlab.api.runs import GoldenSuiteRequest, ProposalRequest, RunLauncher, StartRunRequest
from mathlab.api.stream import event_stream
from mathlab.attempts import ProofAttemptProjection
from mathlab.benchmarks.golden_suite import SMOKE_DIR
from mathlab.bus import BusRunEvents, ResearchEventBus
from mathlab.core.contracts import EngineInfo, RequestContext
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import ProofNodeAssessed, validate_payload
from mathlab.core.provenance import VersionContext
from mathlab.engines.lean_check import TOOLCHAIN, LeanChecker, theorem_name
from mathlab.engines.verification_cache import Dependencies, VerificationCache
from mathlab.knowledge.knowledge_ingest import ingest_on_end
from mathlab.model_adapter import FakeModelAdapter, ModelAdapter, ModelCall, ModelRequest
from mathlab.ops.user_quota import UserQuota
from mathlab.orchestrator import Orchestrator
from mathlab.post_run import post_process_on_end
from mathlab.problems.golden import load_golden
from mathlab.problems.problem_classifier import Classification, RuleClassifier
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.events import EventDraft
from mathlab.storage.knowledge import (
    KnowledgeEdge,
    KnowledgeObject,
    ObjectClass,
    ValidityScope,
)
from mathlab.storage.projections import rebuild
from mathlab.storage.snapshots import InMemorySnapshotStore
from test_api_control import MemoryStore
from test_golden_suite import BUDGET, SorryRejecting, suite
from test_tactic_generator import NOW

ODD_SUM = "g08"
LEAN_IMAGE = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")
REPLIES: dict[str, list[str]] = json.loads((SMOKE_DIR / "replies.json").read_text("utf-8"))


def without_runtime(value: Any) -> Any:
    """Wall-clock times differ between two runs; everything else must match."""
    if isinstance(value, dict):
        return {
            k: without_runtime(v)
            for k, v in value.items()
            if k not in {"runtime_seconds", "times_to_proof_seconds"}
        }
    return value


class StoreWithRunIds(MemoryStore):
    def run_ids(self) -> list[UUID]:
        return sorted({e.run_id for e in self.events})


class Gated:
    """Model whose calls wait for ``gate``, so a run stays busy until the test opens it."""

    def __init__(self, inner: ModelAdapter, gate: asyncio.Event) -> None:
        self._inner, self._gate = inner, gate

    @property
    def info(self) -> EngineInfo:
        return self._inner.info

    async def complete(self, request: ModelRequest, ctx: RequestContext) -> ModelCall:
        await self._gate.wait()
        return await self._inner.complete(request, ctx)


def system(
    tmp_path: Path,
    model: Any = None,
    checker: Any = None,
    lean_image: str | None = None,
    store: StoreWithRunIds | None = None,
    bus: ResearchEventBus | None = None,
    **launcher: Any,
) -> tuple[StoreWithRunIds, ResearchEventBus, RunLauncher, CommandService, ReadBackend]:
    store = StoreWithRunIds() if store is None else store
    bus = ResearchEventBus(store) if bus is None else bus
    artifacts = FileSystemArtifactStore(tmp_path / "artifacts")
    runs = RunLauncher(
        bus,
        (lambda targets: LeanChecker(lean_image, targets=targets))
        if lean_image
        else (lambda targets: checker or SorryRejecting()),
        model or (lambda task: FakeModelAdapter(REPLIES[task.id])),
        artifacts,
        model_name="replay",
        clock=lambda: NOW,
        **launcher,
    )
    commands = CommandService(store, runs.controllers, clock=lambda: NOW, bus=bus)
    return store, bus, runs, commands, ReadBackend(store, InMemorySnapshotStore(), artifacts)


def test_odd_sum_run_ends_verified_and_is_readable(tmp_path: Path) -> None:
    store, bus, runs, commands, backend = system(tmp_path)
    app = create_app(backend, bus, commands, runs)
    with TestClient(app) as client:
        r = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM})
        assert r.status_code == 202
        run_id = UUID(r.json()["run_id"])
        assert client.portal is not None
        client.portal.call(runs.wait, run_id)
        detail = client.get(f"{API_PREFIX}/runs/{run_id}").json()
        assert detail["status"] == "COMPLETED"
        events = client.get(f"{API_PREFIX}/runs/{run_id}/events").json()
        types = [e["type"] for e in events]
        assert types[0] == "run.created"
        # The header comes from the run's events: run.created and the metrics.
        assert detail["created"] == events[0]["payload"]
        task = next(t for t in load_golden().tasks if t.id == ODD_SUM)
        assert detail["created"]["title"] == ODD_SUM
        assert detail["created"]["mode"] == "BLIND_REDISCOVERY"
        assert detail["created"]["natural_statement"] == task.natural_statement
        assert detail["created"]["lean_code"] == task.lean_statement
        assert detail["created"]["statement_hash"] == task.statement_hash
        assert detail["created"]["problem_id"] == r.json()["problem_id"]
        assert detail["created"]["statement_id"] == r.json()["statement_id"]
        used = detail["metrics"]
        assert detail["remaining"]["model_calls"] == (
            detail["created"]["max_model_calls"] - used["model_calls_used"]
        )
        assert (
            0 <= detail["remaining"]["runtime_seconds"] <= detail["created"]["max_runtime_seconds"]
        )
        m = detail["run_metrics"]
        attempts = {
            e["payload"]["attempt_id"] for e in events if e["type"] == "proof.attempt.started"
        }
        assert m["agents_active"] == 0 and m["open_obligations"] == 0
        assert m["proof_attempts"] == len(attempts)
        assert m["verified_lemmas"] == types.count("lemma.verified")
        assert "proof.step.verified" in types and types[-1] == "run.completed"
        [verified] = [e for e in events if e["type"] == "proof.step.verified"]
        # The accepted proof completes the attempt and the problem (F-04.19).
        [completed] = [e for e in events if e["type"] == "proof.completed"]
        [attempt_id] = attempts
        result_id = verified["payload"]["verification_result_id"]
        assert completed["agent_id"] == VERIFICATION_AGENT
        assert completed["payload"] == {
            "attempt_id": attempt_id,
            "verification_result_id": result_id,
        }
        projection = ProofAttemptProjection()
        for event in store.read(run_id):
            projection.apply(event)
        attempt = projection.state()[UUID(attempt_id)]
        assert attempt.terminal_success and attempt.finished
        assert str(attempt.verification.verification_result_id) == result_id
        assert m["verified_proofs"] == 1
        assert m["checks"] == types.count("proof.step.verified") + types.count(
            "proof.step.rejected"
        )
        [row] = client.get(f"{API_PREFIX}/overview").json()["problems"]
        assert row["status"] == "PROVED"
        ref = verified["payload"]["artifact"]
        archive = client.get(f"{API_PREFIX}/artifacts/{ref}")
        assert archive.status_code == 200 and archive.content
    assert run_id not in runs.controllers  # finished runs no longer take commands


def test_started_run_streams_live_and_obeys_pause_and_stop(tmp_path: Path) -> None:
    async def scenario() -> list[str]:
        gate = asyncio.Event()
        _, bus, runs, commands, _ = system(
            tmp_path,
            model=lambda task: Gated(FakeModelAdapter(["sorry"]), gate),
            control_timeout=0.05,
        )
        live = bus.subscribe()
        started = await runs.start(StartRunRequest(golden_task_id=ODD_SUM))
        run_id = started.run_id
        first = await asyncio.wait_for(anext(live), 2)
        assert first.run_id == run_id

        def command(cid: str, type_: str, version: int, **params: Any) -> Any:
            return CommandRequest(
                command_id=cid,
                type=type_,
                run_id=run_id,
                requested_by="user",
                expected_state_version=version,
                parameters=params,
            )

        trace = UUID(int=9)
        paused = await commands.submit(run_id, command("p", "run.pause", 0), trace)
        assert paused.run_status.value == "PAUSED"
        await commands.submit(
            run_id, command("s", "run.stop", paused.state_version, confirm=True), trace
        )
        await asyncio.wait_for(runs.wait(run_id), 2)
        bus.close()
        return [e.type async for e in live]

    seen = asyncio.run(scenario())
    assert "run.paused" in seen and "command.accepted" in seen
    assert seen.index("run.paused") < seen.index("run.completed")


class SecondCallWaits:
    """Model whose second call waits for ``gate``; it records every prompt it gets."""

    def __init__(self, replies: list[str], gate: asyncio.Event) -> None:
        self._inner, self._gate = FakeModelAdapter(replies), gate
        self.prompts: list[str] = []

    @property
    def info(self) -> EngineInfo:
        return self._inner.info

    async def complete(self, request: ModelRequest, ctx: RequestContext) -> ModelCall:
        self.prompts.append(request.prompt)
        if len(self.prompts) == 2:
            await self._gate.wait()
        return await self._inner.complete(request, ctx)


def test_resume_continues_the_search_from_its_checkpoint(tmp_path: Path) -> None:
    """A pause cancels the generator during its model call; resume keeps its progress.

    The pause misses ``control_timeout`` because the model call is blocked, so the orchestrator
    cancels and requeues the task. After resume the search goes on with the checker feedback
    of the first proposal and does not propose it again.
    """
    gate = asyncio.Event()
    model = SecondCallWaits(["sorry", "by simp"], gate)

    async def scenario() -> tuple[StoreWithRunIds, Any, Any]:
        store, _, runs, commands, backend = system(
            tmp_path, model=lambda task: model, control_timeout=0.05
        )
        started = await runs.start(StartRunRequest(golden_task_id=ODD_SUM, model_calls=2))
        run_id = started.run_id
        while len(model.prompts) < 2:
            await asyncio.sleep(0.01)

        def command(cid: str, type_: str, version: int) -> CommandRequest:
            return CommandRequest(
                command_id=cid,
                type=type_,
                run_id=run_id,
                requested_by="user",
                expected_state_version=version,
            )

        trace = UUID(int=9)
        paused = await commands.submit(run_id, command("p", "run.pause", 0), trace)
        # The read side names the version the next command must expect (F-15.04).
        assert get_run(backend, run_id).state_version == paused.state_version
        resumed = await commands.submit(
            run_id, command("r", "run.resume", paused.state_version), trace
        )
        assert get_run(backend, run_id).state_version == resumed.state_version
        gate.set()
        await asyncio.wait_for(runs.wait(run_id), 2)
        return store, paused, resumed

    store, paused, resumed = asyncio.run(scenario())
    assert paused.run_status.value == "PAUSED" and resumed.run_status.value == "RUNNING"
    types = store.types()
    assert types.index("run.paused") < types.index("run.resumed") < types.index("run.completed")
    assert [e.type for e in store.audits()] == ["command.accepted", "command.accepted"]
    proposed = [e.payload["tactic"] for e in store.events if e.type == "proof.step.proposed"]
    assert proposed == ["sorry", "by simp"]
    assert "proof.step.verified" in types
    assert store.events[-1].payload["final_status"] == "COMPLETED"
    # The cancelled call and its rerun both carry the feedback of the rejected first proof;
    # ``SorryRejecting`` reports it as the repairable ``linarith failed`` (F-08.07).
    assert len(model.prompts) == 3
    assert "linarith failed" not in model.prompts[0]
    assert all("linarith failed" in p for p in model.prompts[1:])


def test_unknown_task_and_missing_launcher(tmp_path: Path) -> None:
    _, bus, runs, commands, backend = system(tmp_path)
    client = TestClient(create_app(backend, bus, commands, runs), raise_server_exceptions=False)
    r = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": "nope"})
    assert r.status_code == 404 and r.json()["error"] == "NOT_FOUND"
    r = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM, "model_calls": 0})
    assert r.status_code == 422
    r = client.post(f"{API_PREFIX}/golden-suite/runs", json={"task_ids": ["nope"]})
    assert r.status_code == 404
    r = client.post(f"{API_PREFIX}/golden-suite/runs", json={"samples": 1, "ks": [2]})
    assert r.status_code == 422
    for ks in ([0], [-1], [1, 0]):
        r = client.post(f"{API_PREFIX}/golden-suite/runs", json={"samples": 1, "ks": ks})
        assert r.status_code == 422 and r.json()["error"] == "VALIDATION_ERROR", ks
    bare = TestClient(create_app(), raise_server_exceptions=False)
    r = bare.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM})
    assert r.status_code == 503 and r.json()["error"] == "UNAVAILABLE"


def test_golden_suite_over_the_api_matches_run_suite(tmp_path: Path) -> None:
    replies = {"g01": ["by ring"], ODD_SUM: ["sorry", "by simp"]}
    direct = suite(replies, tmp_path / "direct")
    _, bus, runs, commands, backend = system(
        tmp_path, model=lambda task: FakeModelAdapter(list(replies[task.id]))
    )
    client = TestClient(create_app(backend, bus, commands, runs))
    body = GoldenSuiteRequest(
        task_ids=sorted(replies),
        model_calls=BUDGET.model_calls,
        runtime_seconds=int(BUDGET.runtime_seconds),
    )
    r = client.post(f"{API_PREFIX}/golden-suite/runs", json=body.model_dump())
    assert r.status_code == 200
    result = r.json()
    assert without_runtime(result["report"]) == without_runtime(
        direct.report.model_dump(mode="json")
    )
    assert [s["outcome"] for s in result["samples"]] == [s.outcome.value for s in direct.samples]


@pytest.mark.skipif(LEAN_IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_odd_sum_run_is_verified_by_the_real_lean_checker(tmp_path: Path) -> None:
    """``POST /runs`` on the odd-sum task ends verified by Lean, not by a fake checker."""
    _, bus, runs, commands, backend = system(tmp_path, lean_image=LEAN_IMAGE)
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        r = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM})
        assert r.status_code == 202
        run_id = UUID(r.json()["run_id"])
        assert client.portal is not None
        client.portal.call(runs.wait, run_id)
        assert client.get(f"{API_PREFIX}/runs/{run_id}").json()["status"] == "COMPLETED"
        events = client.get(f"{API_PREFIX}/runs/{run_id}/events").json()
        [verified] = [e for e in events if e["type"] == "proof.step.verified"]
        archive = client.get(f"{API_PREFIX}/artifacts/{verified['payload']['artifact']}")
        assert archive.status_code == 200 and archive.content


def proof_graph_of(tmp_path: Path, model: Any = None) -> dict[str, Any]:
    _, bus, runs, commands, backend = system(tmp_path, model=model)
    app = create_app(backend, bus, commands, runs)
    with TestClient(app) as client:
        r = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM})
        run_id = UUID(r.json()["run_id"])
        assert client.portal is not None
        client.portal.call(runs.wait, run_id)
        body: dict[str, Any] = client.get(f"{API_PREFIX}/runs/{run_id}/proof-graph").json()
        graph: dict[str, Any] = body["graph"]
        return graph


def test_odd_sum_run_has_a_proof_graph_rooted_at_the_target(tmp_path: Path) -> None:
    """F-08.13: the run's proof graph is not empty, its root is the target statement."""
    graph = proof_graph_of(tmp_path)
    task = next(t for t in load_golden().tasks if t.id == ODD_SUM)
    [(root_id, root)] = graph["nodes"].items()
    assert root["parent_node_id"] is None
    assert root["goal"] == task.lean_statement
    assert root["status"] == "VERIFIED"
    assert graph["steps"]
    assert all(s["proof_node_id"] == root_id for s in graph["steps"].values())
    assert any(s["verification"] == "VERIFIED" for s in graph["steps"].values())


def test_a_node_without_checker_proof_is_not_verified(tmp_path: Path) -> None:
    """F-08.13: only proofs the checker accepted mark a node VERIFIED."""
    graph = proof_graph_of(tmp_path, model=lambda task: FakeModelAdapter(["by sorry"] * 8))
    [root] = graph["nodes"].values()
    assert root["status"] != "VERIFIED"
    assert graph["steps"]
    assert all(s["verification"] == "REJECTED" for s in graph["steps"].values())


class MemoryKnowledge:
    """Knowledge store in memory with the read and write side the server uses (F-10.13)."""

    def __init__(self, fail: bool = False) -> None:
        self._objects: dict[UUID, KnowledgeObject] = {}
        self._edges: dict[UUID, KnowledgeEdge] = {}
        self._fail = fail

    def add(self, obj: KnowledgeObject) -> KnowledgeObject:
        if self._fail:
            raise RuntimeError("knowledge store down")
        return self._objects.setdefault(obj.object_id, obj)

    def add_edge(self, edge: KnowledgeEdge) -> KnowledgeEdge:
        return self._edges.setdefault(edge.edge_id, edge)

    def objects(self) -> list[KnowledgeObject]:
        return list(self._objects.values())

    def edges(self) -> list[KnowledgeEdge]:
        return list(self._edges.values())

    def get(self, object_id: UUID) -> KnowledgeObject | None:
        return self._objects.get(object_id)

    def statement(self, object_id: UUID) -> str | None:
        return None  # the runs here index no statements

    def edges_from(self, object_id: UUID) -> list[KnowledgeEdge]:
        return [e for e in self._edges.values() if e.from_object_id == object_id]

    def edges_to(self, object_id: UUID) -> list[KnowledgeEdge]:
        return [e for e in self._edges.values() if e.to_object_id == object_id]

    def validity(self, object_id: UUID) -> ValidityScope:
        return ValidityScope()


VERSIONS = VersionContext(toolchain="leanprover/lean4:v4.36.0")


def run_with_lemma(
    tmp_path: Path, knowledge: MemoryKnowledge, streamed: list[EventEnvelope] | None = None
) -> tuple[StoreWithRunIds, UUID, UUID, ResearchEventBus, RunLauncher, CommandService]:
    """A run that verifies one lemma while its model waits, then ends by itself.

    The end-of-run hook writes through the bus like the server (F-10.15). With ``streamed``, the
    events that reach a live subscriber of the run are collected there.
    """

    async def scenario() -> tuple[Any, UUID, UUID, Any, Any, Any]:
        gate = asyncio.Event()
        store = StoreWithRunIds()
        bus = ResearchEventBus(store)
        system_ = system(
            tmp_path,
            model=lambda task: Gated(FakeModelAdapter(REPLIES[task.id]), gate),
            on_run_end=post_process_on_end(BusRunEvents(store, bus), knowledge, VERSIONS),
            store=store,
            bus=bus,
        )
        _, bus, runs, commands, _ = system_
        started = await runs.start(StartRunRequest(golden_task_id=ODD_SUM))
        live = bus.subscribe(run_id=started.run_id)

        async def collect() -> None:
            async for event in live:
                if streamed is not None:
                    streamed.append(event)

        collector = asyncio.create_task(collect())
        lemma_id = uuid4()
        while not store.read(started.run_id):  # the orchestrator writes run.created first
            await asyncio.sleep(0.01)
        first = store.read(started.run_id)[0]
        steps: tuple[tuple[str, dict[str, JsonValue], str | None], ...] = (
            ("proof.goal.created", {"proof_node_id": str(lemma_id), "goal": "odd_add_odd"}, None),
            ("lemma.discovered", {"lemma_id": str(lemma_id), "name": "odd_add_odd"}, None),
            (
                "lemma.verified",
                {
                    "lemma_id": str(lemma_id),
                    "verification_result_id": str(uuid4()),
                    "artifact": "sha256:" + "a" * 64,
                },
                "verifier",
            ),
        )
        for type_, payload, agent in steps:
            bus.append(
                EventDraft(
                    event_id=uuid4(),
                    timestamp=NOW,
                    type=type_,
                    schema_version=1,
                    run_id=started.run_id,
                    trace_id=first.trace_id,
                    problem_id=first.problem_id,
                    agent_id=agent,
                    payload=payload,
                )
            )
        gate.set()
        await asyncio.wait_for(runs.wait(started.run_id), 5)
        live.close()
        await collector
        return store, started.run_id, lemma_id, bus, runs, commands

    return asyncio.run(scenario())


def test_ended_run_is_ingested_into_the_knowledge_graph(tmp_path: Path) -> None:
    knowledge = MemoryKnowledge()
    store, run_id, lemma_id, bus, runs, commands = run_with_lemma(tmp_path, knowledge)

    backend = ReadBackend(
        store, InMemorySnapshotStore(), FileSystemArtifactStore(tmp_path), knowledge
    )
    client = TestClient(create_app(backend, bus, commands, runs))
    assert client.get(f"{API_PREFIX}/runs/{run_id}").json()["status"] == "COMPLETED"
    graph = client.get(f"{API_PREFIX}/knowledge-graph").json()
    by_class = {o["object_class"]: o for o in graph["objects"]}
    assert len(graph["objects"]) == 2 and set(by_class) == {"Lemma", "Theorem"}
    lemma, theorem = by_class["Lemma"], by_class["Theorem"]
    domain = "sequences_and_series"
    assert graph["domains"] == {str(lemma_id): domain, theorem["object_id"]: domain}
    [classification] = [e for e in store.read(run_id) if e.type == "problem.classified"]
    first_agent = next(e for e in store.read(run_id) if e.type == "agent.started")
    assert classification.sequence < first_agent.sequence
    assert classification.problem_id == store.read(run_id)[0].problem_id
    assert lemma["object_id"] == str(lemma_id)
    assert lemma["source_id"] == str(run_id)
    assert lemma["verification_status"] == "VERIFIED"
    # The proven target is stored with the archive of the check that completed the proof.
    log = store.read(run_id)
    [completed] = [e for e in log if e.type == "proof.completed"]
    [checked] = [
        e
        for e in log
        if e.type == "proof.step.verified"
        and e.payload["verification_result_id"] == completed.payload["verification_result_id"]
    ]
    assert theorem["name"] == theorem_name(str(log[0].payload["lean_code"]))
    assert theorem["source_id"] == str(run_id)
    assert theorem["verification_status"] == "VERIFIED"
    assert theorem["proof_artifact_id"] == checked.payload["artifact"]
    types = [e.type for e in store.read(run_id)]
    assert types.index("run.completed") < types.index("knowledge.updated")
    # Workflow D (F-09.06) recorded all six steps after the end of the run
    [done] = [e for e in store.read(run_id) if e.type == "run.postprocessed"]
    assert done.payload["final_status"] == "COMPLETED"
    assert done.payload["knowledge_entry_ids"] == [str(lemma_id), theorem["object_id"]]
    assert types.index("knowledge.updated") < [e.type for e in store.read(run_id)].index(
        "run.postprocessed"
    )


def test_run_whose_problem_cannot_be_classified_still_completes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(self: RuleClassifier, lean_statement: str) -> Classification:
        raise RuntimeError("classifier unavailable")

    monkeypatch.setattr(RuleClassifier, "classify", broken)
    store, run_id, *_ = run_with_lemma(tmp_path, MemoryKnowledge())

    assert "problem.classified" not in [e.type for e in store.read(run_id)]
    [done] = [e for e in store.read(run_id) if e.type == "run.completed"]
    assert done.payload["final_status"] == "COMPLETED"


def test_knowledge_updates_reach_the_live_stream_of_the_run(tmp_path: Path) -> None:
    streamed: list[EventEnvelope] = []
    store, run_id, lemma_id, _, _, _ = run_with_lemma(tmp_path, MemoryKnowledge(), streamed)

    updates = [e for e in streamed if e.type == "knowledge.updated"]
    assert [e.payload["entity_type"] for e in updates] == ["Lemma", "Theorem"]
    assert updates[0].payload["entity_id"] == str(lemma_id)
    assert updates == [e for e in store.read(run_id) if e.type == "knowledge.updated"]
    assert "run.postprocessed" in [e.type for e in streamed]  # the other hook events as well
    order = [e.sequence for e in streamed]
    assert order == sorted(order)


def test_failed_ingestion_is_logged_and_keeps_the_final_status(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.ERROR, logger="mathlab.post_run"):
        store, run_id, _, _, _, _ = run_with_lemma(tmp_path, MemoryKnowledge(fail=True))
    assert [r.message for r in caplog.records] == ["knowledge ingestion failed"]
    assert caplog.records[0].run_id == str(run_id)  # type: ignore[attr-defined]
    log = store.read(run_id)
    assert [e.payload["final_status"] for e in log if e.type == "run.completed"] == ["COMPLETED"]
    assert all(e.type != "knowledge.updated" for e in log)


def test_run_end_hook_runs_once_also_for_a_stopped_run(tmp_path: Path) -> None:
    async def scenario() -> tuple[list[UUID], UUID]:
        ended: list[UUID] = []
        gate = asyncio.Event()
        _, _, runs, commands, _ = system(
            tmp_path,
            model=lambda task: Gated(FakeModelAdapter(["sorry"]), gate),
            control_timeout=0.05,
            on_run_end=ended.append,
        )
        run_id = (await runs.start(StartRunRequest(golden_task_id=ODD_SUM))).run_id
        stop = CommandRequest(
            command_id="s",
            type="run.stop",
            run_id=run_id,
            requested_by="user",
            expected_state_version=0,
            parameters={"confirm": True},
        )
        await commands.submit(run_id, stop, UUID(int=9))
        await asyncio.wait_for(runs.wait(run_id), 2)
        return ended, run_id

    ended, run_id = asyncio.run(scenario())
    assert ended == [run_id]


LEMMA_REPLY = "theorem two_pos : 0 < 2 := by norm_num\nby\n  simp"


def run_with_reply(
    tmp_path: Path, replies: list[str], knowledge: MemoryKnowledge
) -> tuple[StoreWithRunIds, UUID]:
    async def scenario() -> tuple[StoreWithRunIds, UUID]:
        store = StoreWithRunIds()
        _, _, runs, _, _ = system(
            tmp_path,
            model=lambda task: FakeModelAdapter(replies),
            on_run_end=post_process_on_end(store, knowledge, VERSIONS),
            store=store,
        )
        run_id = (await runs.start(StartRunRequest(golden_task_id=ODD_SUM))).run_id
        await asyncio.wait_for(runs.wait(run_id), 5)
        return store, run_id

    return asyncio.run(scenario())


def test_lemma_of_the_proof_search_is_verified_and_reaches_the_knowledge_graph(
    tmp_path: Path,
) -> None:
    knowledge = MemoryKnowledge()
    store, run_id = run_with_reply(tmp_path, [LEMMA_REPLY], knowledge)
    log = store.read(run_id)

    [discovered] = [e for e in log if e.type == "lemma.discovered"]
    lemma_id = discovered.payload["lemma_id"]
    assert discovered.payload["name"] == "two_pos"
    goals = {
        e.payload["proof_node_id"]: e.payload["goal"] for e in log if e.type == "proof.goal.created"
    }
    assert goals[lemma_id] == "theorem two_pos : 0 < 2"
    [verified] = [e for e in log if e.type == "lemma.verified"]
    assert verified.payload["lemma_id"] == lemma_id
    assert verified.payload["artifact"] is not None
    assert verified.agent_id == VERIFICATION_AGENT
    # The proposal for the main goal is the rest of the reply, without the lemma.
    tactics = [e.payload["tactic"] for e in log if e.type == "proof.step.proposed"]
    assert tactics == ["by\n  simp"]

    lemma, theorem = knowledge.objects()
    assert str(lemma.object_id) == lemma_id and lemma.name == "two_pos"
    assert lemma.source_id == run_id
    assert theorem.object_class is ObjectClass.THEOREM and theorem.source_id == run_id


def test_lemma_is_verified_although_the_main_proof_fails(tmp_path: Path) -> None:
    reply = "theorem two_pos : 0 < 2 := by norm_num\nby\n  sorry"
    knowledge = MemoryKnowledge()
    store, run_id = run_with_reply(tmp_path, [reply], knowledge)
    log = store.read(run_id)

    assert len([e for e in log if e.type == "lemma.discovered"]) == 1  # once, not per proposal
    assert len([e for e in log if e.type == "lemma.verified"]) == 1
    assert all(e.type not in {"proof.step.verified", "proof.completed"} for e in log)
    plain, plain_id = run_with_reply(tmp_path / "plain", ["by\n  sorry"], MemoryKnowledge())
    assert final_status(log) == final_status(plain.read(plain_id))
    assert [o.name for o in knowledge.objects()] == ["two_pos"]


def final_status(log: list[EventEnvelope]) -> list[JsonValue]:
    return [e.payload["final_status"] for e in log if e.type == "run.completed"]


def test_a_proof_proposed_after_the_run_ended_reaches_the_knowledge_graph(tmp_path: Path) -> None:
    store, knowledge = StoreWithRunIds(), MemoryKnowledge()
    _, bus, runs, commands, backend = system(
        tmp_path,
        model=lambda task: FakeModelAdapter(
            ["theorem two_pos : 0 < 2 := by norm_num\nby\n  sorry"]
        ),
        on_run_end=post_process_on_end(store, knowledge, VERSIONS),
        on_late_proof=ingest_on_end(store, knowledge, VERSIONS),
        store=store,
    )
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        started = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM})
        run_id = UUID(started.json()["run_id"])
        assert client.portal is not None
        client.portal.call(runs.wait, run_id)
        ended = store.read(run_id)
        entries = knowledge.objects()
        assert [o.name for o in entries] == ["two_pos"]
        url = f"{API_PREFIX}/runs/{run_id}/proposals"

        rejected = client.post(url, json={"proof": "by sorry"}).json()
        assert rejected["status"] == "REJECTED" and knowledge.objects() == entries
        assert client.post(url, json={"proof": "by omega"}).json()["status"] == "VERIFIED"
        stored = knowledge.objects()
        assert client.post(url, json={"proof": "by decide"}).json()["status"] == "VERIFIED"

    log = store.read(run_id)
    lemma, theorem = stored
    assert [lemma] == entries and knowledge.objects() == stored  # the first proof counts
    assert theorem.object_class is ObjectClass.THEOREM and theorem.source_id == run_id
    assert theorem.name == theorem_name(str(log[0].payload["lean_code"]))
    [first, _] = [e for e in log if e.type == "proof.step.verified"]
    assert theorem.proof_artifact_id == first.payload["artifact"]
    assert log[: len(ended)] == ended
    assert final_status(log) == final_status(ended)
    assert [e for e in log if e.type == "run.postprocessed"] == [ended[-1]]
    updates = [e for e in log if e.type == "knowledge.updated"]
    assert [e.payload["entity_type"] for e in updates] == ["Lemma", "Theorem"]


def test_a_proof_accepted_during_post_processing_is_ingested_afterwards(tmp_path: Path) -> None:
    store, knowledge = StoreWithRunIds(), MemoryKnowledge()
    hooked, release = threading.Event(), threading.Event()
    post_process_run = post_process_on_end(store, knowledge, VERSIONS)

    def slow_hook(run_id: UUID) -> None:
        post_process_run(run_id)  # has read the history without the proof
        hooked.set()
        release.wait(60)  # must still run when the proposal arrives

    async def scenario() -> UUID:
        _, _, runs, _, _ = system(
            tmp_path,
            model=lambda task: FakeModelAdapter(["by\n  sorry"]),
            on_run_end=slow_hook,
            on_late_proof=ingest_on_end(store, knowledge, VERSIONS),
            store=store,
        )
        run_id = (await runs.start(StartRunRequest(golden_task_id=ODD_SUM))).run_id
        assert await asyncio.to_thread(hooked.wait, 5)
        await runs.propose(run_id, ProposalRequest(proof="by omega"))
        assert knowledge.objects() == []  # waits for the hook
        release.set()
        await asyncio.wait_for(runs.wait(run_id), 5)
        return run_id

    run_id = asyncio.run(scenario())
    [theorem] = knowledge.objects()
    assert theorem.object_class is ObjectClass.THEOREM and theorem.source_id == run_id


def test_a_proof_the_end_hook_reads_is_not_handed_over_again(tmp_path: Path) -> None:
    store, knowledge = StoreWithRunIds(), MemoryKnowledge()
    late: list[UUID] = []

    async def scenario() -> UUID:
        gate = asyncio.Event()
        _, _, runs, _, _ = system(
            tmp_path,
            model=lambda task: Gated(FakeModelAdapter(["by\n  sorry"]), gate),
            on_run_end=post_process_on_end(store, knowledge, VERSIONS),
            on_late_proof=late.append,
            store=store,
        )
        run_id = (await runs.start(StartRunRequest(golden_task_id=ODD_SUM))).run_id
        await runs.propose(run_id, ProposalRequest(proof="by omega"))
        gate.set()
        await asyncio.wait_for(runs.wait(run_id), 5)
        return run_id

    run_id = asyncio.run(scenario())
    assert late == []
    [theorem] = knowledge.objects()
    assert theorem.source_id == run_id


class CountingSorryRejecting(SorryRejecting):
    """``SorryRejecting`` that counts the Lean runs."""

    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    async def check_outcome(self, request: Any, ctx: RequestContext) -> Any:
        self.calls += 1
        return await super().check_outcome(request, ctx)


def test_a_repeated_proposal_is_answered_from_the_verification_cache(tmp_path: Path) -> None:
    checker = CountingSorryRejecting()
    deps = Dependencies(toolchain="leanprover/lean4:v4.36.0", packages={"mathlib": "a" * 40})
    cache = VerificationCache(tmp_path / "cache")
    _, bus, runs, commands, backend = system(tmp_path, checker=checker, cache=(cache, deps))
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        run_id = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM}).json()[
            "run_id"
        ]
        assert client.portal is not None
        client.portal.call(runs.wait, UUID(run_id))
        before = checker.calls
        verdicts = [
            client.post(f"{API_PREFIX}/runs/{run_id}/proposals", json={"proof": "by omega"}).json()
            for _ in range(2)
        ]
    assert [v["status"] for v in verdicts] == ["VERIFIED", "VERIFIED"]
    assert checker.calls == before + 1  # the second proposal ran no Lean check
    assert all(entry.dependencies == deps for entry in cache.entries())


def search_with_cache(
    tmp_path: Path, cache: VerificationCache, deps: Dependencies
) -> tuple[int, list[EventEnvelope]]:
    """Lean runs and events of one odd sum run in a new launcher, as after a server restart."""
    checker = CountingSorryRejecting()
    store, bus, runs, commands, backend = system(tmp_path, checker=checker, cache=(cache, deps))
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        run_id = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM}).json()[
            "run_id"
        ]
        assert client.portal is not None
        client.portal.call(runs.wait, UUID(run_id))
    return checker.calls, store.read(UUID(run_id))


def verified_result(log: list[EventEnvelope]) -> JsonValue:
    [event] = [e for e in log if e.type == "proof.step.verified"]
    return event.payload["verification_result_id"]


def test_proof_search_is_answered_from_the_cache_of_an_earlier_run(tmp_path: Path) -> None:
    deps = Dependencies(toolchain="leanprover/lean4:v4.36.0", packages={"mathlib": "a" * 40})
    cache = VerificationCache(tmp_path / "cache")
    calls, first = search_with_cache(tmp_path, cache, deps)
    assert calls == len(list(cache.entries())) > 0  # recording the proof ran no second check
    again, second = search_with_cache(tmp_path, cache, deps)
    assert again == 0
    assert final_status(second) == final_status(first) == ["COMPLETED"]
    assert verified_result(second) == verified_result(first)
    assert verified_result(first) in {str(e.result.id) for e in cache.entries()}


def test_proof_search_checks_an_entry_marked_for_revalidation_again(tmp_path: Path) -> None:
    deps = Dependencies(toolchain="leanprover/lean4:v4.36.0", packages={"mathlib": "a" * 40})
    cache = VerificationCache(tmp_path / "cache")
    calls, first = search_with_cache(tmp_path, cache, deps)
    marked = cache.mark_revalidation(deps.model_copy(update={"packages": {"mathlib": "c" * 40}}))
    assert len(marked) == calls
    again, second = search_with_cache(tmp_path, cache, deps)
    assert again == calls
    assert verified_result(second) != verified_result(first)
    assert cache.revalidation_due() == []


@pytest.mark.skipif(LEAN_IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_real_lean_proof_is_served_to_a_later_run(tmp_path: Path) -> None:
    """The goal match of the real checker accepts the hit for the later run's own target."""
    deps = Dependencies(toolchain=TOOLCHAIN, packages={"mathlib": "a" * 40})
    cache = VerificationCache(tmp_path / "cache")
    logs = []
    for _ in range(2):
        store, bus, runs, commands, backend = system(
            tmp_path, lean_image=LEAN_IMAGE, cache=(cache, deps)
        )
        with TestClient(create_app(backend, bus, commands, runs)) as client:
            started = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM}).json()
            assert client.portal is not None
            client.portal.call(runs.wait, UUID(started["run_id"]))
        logs.append(store.read(UUID(started["run_id"])))
    assert verified_result(logs[0]) == verified_result(logs[1])
    assert any(e.type == "usage.recorded" and e.payload.get("cpu_seconds") for e in logs[0])
    assert not any(e.type == "usage.recorded" and e.payload.get("cpu_seconds") for e in logs[1])


def test_golden_suite_uses_the_verification_cache(tmp_path: Path) -> None:
    deps = Dependencies(toolchain="leanprover/lean4:v4.36.0", packages={"mathlib": "a" * 40})
    cache = VerificationCache(tmp_path / "cache")
    calls, _ = search_with_cache(tmp_path, cache, deps)
    checker = CountingSorryRejecting()
    _, _, runs, _, _ = system(tmp_path, checker=checker, cache=(cache, deps))
    body = GoldenSuiteRequest(task_ids=[ODD_SUM], samples=1, ks=[1])
    result = asyncio.run(runs.golden_suite(body))
    assert calls > 0 and checker.calls == 0
    assert len(result.samples) == 1


class BlockingFirstWrite(StoreWithRunIds):
    """Store whose first write of ``type_`` waits for ``release`` in the writer's thread."""

    def __init__(self, type_: str) -> None:
        super().__init__()
        self._type = type_
        self.writing = threading.Event()
        self.release = threading.Event()

    def append(self, d: EventDraft) -> EventEnvelope:
        if d.type == self._type and not self.writing.is_set():
            self.writing.set()
            self.release.wait(5)  # bounded, so a blocked loop fails the test instead of hanging
        return super().append(d)


def test_stream_and_api_answer_while_an_orchestrator_write_is_delayed(tmp_path: Path) -> None:
    """F-14.15: a slow store write of the orchestrator does not stall the event loop."""

    async def scenario() -> None:
        store = BlockingFirstWrite("agent.started")
        _, bus, runs, commands, read = system(tmp_path, store=store)
        app = create_app(read, bus, commands, runs, keepalive_seconds=0.01)
        live = bus.subscribe()
        started = await runs.start(StartRunRequest(golden_task_id=ODD_SUM))
        run_id = started.run_id
        assert await asyncio.to_thread(store.writing.wait, 2)

        stream = event_stream(run_id, 2, events=store, bus=bus, keepalive_seconds=0.01)
        assert await asyncio.wait_for(anext(stream), 1) == ": keep-alive\n\n"
        await stream.aclose()
        assert await asyncio.wait_for(commands.state_version(run_id), 1) == 0
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://test") as client:
            answer = await asyncio.wait_for(client.get(f"{API_PREFIX}/runs/{run_id}/events"), 1)
        assert answer.status_code == 200
        written = ["run.created", "problem.classified"]
        assert [e["type"] for e in answer.json()] == written
        assert [e.type for e in store.events] == written  # the delayed write is still pending

        store.release.set()
        await asyncio.wait_for(runs.wait(run_id), 5)
        bus.close()
        delivered = [e async for e in live if e.run_id == run_id]
        stored = store.read(run_id)
        assert [e.sequence for e in stored] == list(range(1, len(stored) + 1))
        assert len({e.event_id for e in stored}) == len(stored)
        assert delivered == stored
        assert stored[0].type == "run.created" and stored[-1].type == "run.completed"

    asyncio.run(scenario())


def test_started_run_is_readable_at_once_although_the_store_is_slow(tmp_path: Path) -> None:
    """F-14.26: ``POST /runs`` answers only after ``run.created`` is stored."""

    async def scenario() -> None:
        store = BlockingFirstWrite("run.created")
        _, bus, runs, commands, read = system(tmp_path, store=store)
        transport = httpx2.ASGITransport(app=create_app(read, bus, commands, runs))
        async with httpx2.AsyncClient(transport=transport, base_url="http://test") as client:
            post = asyncio.create_task(
                client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM})
            )
            assert await asyncio.to_thread(store.writing.wait, 2)
            await asyncio.sleep(0.05)
            assert not post.done()
            store.release.set()
            started = await asyncio.wait_for(post, 5)
            assert started.status_code == 202
            run_id = started.json()["run_id"]
            detail = await client.get(f"{API_PREFIX}/runs/{run_id}")
            assert detail.status_code == 200
            assert detail.json()["created"]["title"] == ODD_SUM
        await asyncio.wait_for(runs.wait(UUID(run_id)), 5)

    asyncio.run(scenario())


class FailingCreation(StoreWithRunIds):
    """Store that cannot write ``run.created`` while ``down``."""

    down = True

    def append(self, d: EventDraft) -> EventEnvelope:
        if self.down and d.type == "run.created":
            raise OSError("secret database detail")
        return super().append(d)


def test_start_fails_without_a_run_when_run_created_cannot_be_stored(tmp_path: Path) -> None:
    store = FailingCreation()
    ended: list[UUID] = []
    _, bus, runs, commands, read = system(
        tmp_path,
        store=store,
        on_run_end=ended.append,
        user_quota=lambda principal: UserQuota(max_runtime_seconds=300),
    )
    with TestClient(create_app(read, bus, commands, runs)) as client:
        failed = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM})
        assert failed.status_code == 503 and failed.json()["error"] == "UNAVAILABLE"
        assert "secret" not in failed.text
        assert store.events == [] and ended == []  # no agent ran
        assert not (runs.controllers or runs._tasks or runs._runs or runs._targets)
        store.down = False
        # The failed start does not count against the user quota, which covers one run.
        again = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM})
        assert again.status_code == 202


class Exploding:
    """Model whose every call raises, so the run's search agent crashes."""

    def __init__(self) -> None:
        self._inner = FakeModelAdapter(["sorry"])

    @property
    def info(self) -> EngineInfo:
        return self._inner.info

    async def complete(self, request: ModelRequest, ctx: RequestContext) -> ModelCall:
        raise RuntimeError("model backend exploded")


def run_to_end(tmp_path: Path, **system_args: Any) -> tuple[StoreWithRunIds, ReadBackend, UUID]:
    async def scenario() -> tuple[StoreWithRunIds, ReadBackend, UUID]:
        store, _, runs, _, read = system(tmp_path, **system_args)
        started = await runs.start(StartRunRequest(golden_task_id=ODD_SUM))
        await asyncio.wait_for(runs.wait(started.run_id), 5)
        return store, read, started.run_id

    return asyncio.run(scenario())


def test_a_crashing_agent_fails_the_run_and_logs_the_cause(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.ERROR, logger="mathlab.orchestrator")
    store, read, run_id = run_to_end(tmp_path, model=lambda task: Exploding())
    completed = [e for e in store.read(run_id) if e.type == "run.completed"]
    assert [e.payload for e in completed] == [
        {"final_status": "FAILED", "stop_reason": "AGENT_FAILED"}
    ]
    assert get_run(read, run_id).status.value == "FAILED"
    failed = [r for r in caplog.records if "failed in run" in r.getMessage()]
    assert failed and str(run_id) in failed[0].getMessage()
    assert failed[0].exc_info is not None and "model backend exploded" in str(failed[0].exc_info[1])


def test_a_crashing_orchestrator_ends_the_run_failed_and_logs_the_cause(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def explode(self: Orchestrator, tasks: Any) -> Any:
        raise RuntimeError("orchestrator bug")

    monkeypatch.setattr(Orchestrator, "execute", explode)
    caplog.set_level(logging.ERROR, logger="mathlab.api.runs")
    store, read, run_id = run_to_end(tmp_path)
    events = store.read(run_id)
    assert [e.type for e in events] == ["run.created", "problem.classified", "run.completed"]
    assert events[-1].payload == {"final_status": "FAILED", "stop_reason": "INTERNAL_ERROR"}
    assert get_run(read, run_id).status.value == "FAILED"
    crashed = [r for r in caplog.records if r.getMessage() == f"run {run_id} crashed"]
    assert crashed and "orchestrator bug" in str(crashed[0].exc_info[1])  # type: ignore[index]


def test_a_search_run_assesses_its_goals_without_changing_their_status(tmp_path: Path) -> None:
    """F-08.17: the search writes a named estimate per expanded goal; it is no evidence."""
    store, _, run_id = run_to_end(tmp_path)
    events = store.read(run_id)
    assessed = [validate_payload(e) for e in events if e.type == "proof.node.assessed"]
    assert assessed
    goals = {e.payload["proof_node_id"] for e in events if e.type == "proof.goal.created"}
    for payload in assessed:
        assert isinstance(payload, ProofNodeAssessed)
        assert payload.proof_node_id in {UUID(str(g)) for g in goals}
        assert payload.estimator.startswith("goal-size-heuristic/1")
        assert payload.basis == "HEURISTIC" and 0 < payload.estimated_solvability <= 1
    for i, event in enumerate(events):
        if event.type == "proof.node.assessed":  # no status or level changes with an estimate
            assert rebuild(events[: i + 1]).proof_graphs == rebuild(events[:i]).proof_graphs
    assert rebuild(events).proof_graphs[run_id].nodes  # the graph is not empty


def test_fork_names_source_run_and_sequence_and_leaves_the_source_unchanged(
    tmp_path: Path,
) -> None:
    store = StoreWithRunIds()
    _, bus, runs, commands, backend = system(tmp_path, store=store, history=store.read)
    app = create_app(backend, bus, commands, runs)
    with TestClient(app) as client:
        assert client.portal is not None
        started = client.post(
            f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM, "model_calls": 3}
        )
        source = UUID(started.json()["run_id"])
        client.portal.call(runs.wait, source)
        before = client.get(f"{API_PREFIX}/runs/{source}/events").json()
        r = client.post(f"{API_PREFIX}/runs/{source}/fork", json={"sequence": 2})
        assert r.status_code == 202
        fork = UUID(r.json()["run_id"])
        assert fork != source and r.json()["golden_task_id"] == ODD_SUM
        client.portal.call(runs.wait, fork)
        created = client.get(f"{API_PREFIX}/runs/{fork}").json()["created"]
        assert created["forked_from"] == {"run_id": str(source), "sequence": 2}
        source_created = client.get(f"{API_PREFIX}/runs/{source}").json()["created"]
        for limit in ("max_model_calls", "max_runtime_seconds", "statement_hash"):
            assert created[limit] == source_created[limit]  # the source's configuration
        assert client.get(f"{API_PREFIX}/runs/{source}/events").json() == before
        # A re-run keeps the configuration and names no sequence; a new run names no source.
        rerun = client.post(f"{API_PREFIX}/runs/{source}/fork", json={})
        rerun_id = UUID(rerun.json()["run_id"])
        client.portal.call(runs.wait, rerun_id)
        again = client.get(f"{API_PREFIX}/runs/{rerun_id}").json()["created"]
        assert again["forked_from"] == {"run_id": str(source), "sequence": None}
        assert again["max_model_calls"] == source_created["max_model_calls"]
        assert client.get(f"{API_PREFIX}/runs/{source}").json()["created"]["forked_from"] is None


def test_fork_rejects_unknown_runs_and_sequences_after_the_last_event(tmp_path: Path) -> None:
    store = StoreWithRunIds()
    _, bus, runs, commands, backend = system(tmp_path, store=store, history=store.read)
    app = create_app(backend, bus, commands, runs)
    with TestClient(app) as client:
        assert client.portal is not None
        missing = client.post(f"{API_PREFIX}/runs/{uuid4()}/fork", json={})
        assert missing.status_code == 404
        source = UUID(
            client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM}).json()["run_id"]
        )
        client.portal.call(runs.wait, source)
        last = len(client.get(f"{API_PREFIX}/runs/{source}/events").json())
        late = client.post(f"{API_PREFIX}/runs/{source}/fork", json={"sequence": last + 1})
        assert late.status_code == 422
        assert len(client.get(f"{API_PREFIX}/runs/{source}/events").json()) == last


def test_fork_without_history_is_unavailable(tmp_path: Path) -> None:
    _, bus, runs, commands, backend = system(tmp_path)
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        r = client.post(f"{API_PREFIX}/runs/{uuid4()}/fork", json={})
        assert r.status_code == 503


def test_launcher_state_stays_bounded_after_many_ended_runs(tmp_path: Path) -> None:
    """F-14.16: only the last ``ended_runs`` ended runs keep their target for proposals."""
    store = StoreWithRunIds()

    async def scenario() -> tuple[RunLauncher, list[UUID]]:
        _, _, runs, _, _ = system(
            tmp_path, store=store, ended_runs=2, history=store.read, run_ids=store.run_ids
        )
        ids = []
        for _ in range(5):
            started = await runs.start(StartRunRequest(golden_task_id=ODD_SUM))
            await runs.wait(started.run_id)
            ids.append(started.run_id)
        with pytest.raises(ApiError, match="started by this server"):
            await runs.propose(ids[0], ProposalRequest(proof="sorry"))
        recent = await runs.propose(ids[-1], ProposalRequest(proof="sorry"))
        assert recent.status is not None
        return runs, ids

    runs, ids = asyncio.run(scenario())
    assert not runs.controllers and not runs._tasks
    assert set(runs._runs) == set(ids[-2:]) and len(runs._targets) == 2
    assert not runs._created  # the store holds run.created of every ended run


def test_a_run_carries_its_project_name_into_run_created_and_overview(tmp_path: Path) -> None:
    """F-15.16, ADR-0014: the name is optional, trimmed and otherwise stored as given."""
    _, bus, runs, commands, backend = system(tmp_path)
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        portal = client.portal
        assert portal is not None

        def start(body: dict[str, Any]) -> dict[str, Any]:
            r = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM, **body})
            assert r.status_code == 202, r.text
            run_id = UUID(r.json()["run_id"])
            portal.call(runs.wait, run_id)
            created: dict[str, Any] = client.get(f"{API_PREFIX}/runs/{run_id}").json()["created"]
            return created

        assert start({})["project"] is None
        assert start({"project": "  Zahlentheorie 2026  "})["project"] == "Zahlentheorie 2026"
        assert start({"project": "x" * 200})["project"] == "x" * 200
        overview = client.get(f"{API_PREFIX}/overview").json()
        rows = [row["projects"] for row in overview["problems"]]
        assert sorted(name for names in rows for name in names) == [
            "Zahlentheorie 2026",
            "x" * 200,
        ]


@pytest.mark.parametrize("name", ["", "   ", "x" * 201, "two\nlines", "bell\x07", 7])
def test_an_unusable_project_name_refuses_the_start(tmp_path: Path, name: object) -> None:
    store, bus, runs, commands, backend = system(tmp_path)
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        body = {"golden_task_id": ODD_SUM, "project": name}
        assert client.post(f"{API_PREFIX}/runs", json=body).status_code == 422
    assert store.events == []
