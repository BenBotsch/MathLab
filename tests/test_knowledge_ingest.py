"""Ingest verified results into the knowledge graph (F-10.03) and read them (F-21.01)."""

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from mathlab.api import create_app
from mathlab.api.read import ReadBackend
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import validate_payload
from mathlab.core.provenance import VersionContext
from mathlab.core.status import VerificationStatus
from mathlab.core.target import ConfirmedStatement, statement_hash
from mathlab.engines.lean_check import TOOLCHAIN, AxiomPolicy
from mathlab.engines.sandbox import SandboxLimits
from mathlab.engines.verification_archive import VerificationManifest
from mathlab.knowledge_ingest import ingest_run, statement_text
from mathlab.permissions import AgentRole, PermissionDeniedError, check_emit
from mathlab.problem_classifier import Classification, RuleClassifier, classified_payload
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.events import EventDraft, PostgresEventStore
from mathlab.storage.knowledge import (
    KnowledgeEdge,
    KnowledgeObject,
    KnowledgeObjectConflictError,
    ObjectClass,
    PostgresKnowledgeStore,
    Relation,
)
from mathlab.storage.projections import ProofGraphProjection
from mathlab.storage.snapshots import InMemorySnapshotStore
from mathlab.testing.events import Log

URL = os.environ.get("MATHLAB_TEST_DATABASE_URL")
VERSIONS = VersionContext(toolchain="lean v4.36.0", library_versions={"Mathlib": "fc4f59e5"})


class MemoryEvents:
    """Event store in memory with the dedup semantics of ``PostgresEventStore``."""

    def __init__(self, events: list[EventEnvelope]) -> None:
        self.events = list(events)

    def read(self, run_id: UUID, after_sequence: int = 0) -> list[EventEnvelope]:
        return [e for e in self.events if e.run_id == run_id and e.sequence > after_sequence]

    def append(self, draft: EventDraft) -> EventEnvelope:
        for e in self.events:
            if e.event_id == draft.event_id:
                assert e.model_dump(exclude={"sequence"}) == draft.model_dump()
                return e
        event = EventEnvelope(**dict(draft), sequence=len(self.read(draft.run_id)) + 1)
        validate_payload(event)
        self.events.append(event)
        return event

    def run_ids(self) -> list[UUID]:
        return list(dict.fromkeys(e.run_id for e in self.events))

    def of_type(self, type_: str) -> list[EventEnvelope]:
        return [e for e in self.events if e.type == type_]


class MemoryKnowledge:
    def __init__(self) -> None:
        self.objects: dict[UUID, KnowledgeObject] = {}
        self.statements: dict[UUID, str] = {}
        self.edges: dict[UUID, KnowledgeEdge] = {}

    def add(self, obj: KnowledgeObject) -> KnowledgeObject:
        if self.objects.setdefault(obj.object_id, obj) != obj:
            raise KnowledgeObjectConflictError(str(obj.object_id))
        return obj

    def add_statement(self, object_id: UUID, statement: str) -> None:
        self.statements[object_id] = statement

    def add_edge(self, edge: KnowledgeEdge) -> KnowledgeEdge:
        assert edge.from_object_id in self.objects and edge.to_object_id in self.objects
        assert self.edges.setdefault(edge.edge_id, edge) == edge
        return edge


class KnowledgeView:
    """Reading side over ``MemoryKnowledge``, as ``PostgresKnowledgeStore`` offers it."""

    def __init__(self, memory: MemoryKnowledge) -> None:
        self.memory = memory

    def objects(self) -> list[KnowledgeObject]:
        return list(self.memory.objects.values())

    def edges(self) -> list[KnowledgeEdge]:
        return list(self.memory.edges.values())

    def get(self, object_id: UUID) -> KnowledgeObject | None:
        return self.memory.objects.get(object_id)

    def statement(self, object_id: UUID) -> str | None:
        return self.memory.statements.get(object_id)


def artifact() -> str:
    return "sha256:" + uuid4().hex * 2


def stored_manifest(store: FileSystemArtifactStore, lean_code: str) -> str:
    """A minimal archive manifest of a check of ``lean_code``, stored in ``store``."""
    imports = ("Mathlib",)
    now = datetime.now(UTC)
    target = ConfirmedStatement(
        id=uuid4(),
        version=1,
        created_at=now,
        problem_id=uuid4(),
        formal_statement_id=uuid4(),
        lean_code=lean_code,
        imports=imports,
        toolchain=TOOLCHAIN,
        statement_hash=statement_hash(lean_code, imports, TOOLCHAIN),
    )
    manifest = VerificationManifest(
        verification_result_id=uuid4(),
        target=target,
        statement_hash=target.statement_hash,
        toolchain=TOOLCHAIN,
        checker="lean",
        checker_version="test",
        image="mathlab-lean:test",
        image_id=None,
        limits=SandboxLimits(),
        policy=AxiomPolicy(),
        marker="test",
        environment_fingerprint=None,
        source=artifact(),
        log=artifact(),
        axiom_report=None,
        proof_code="by omega",
    )
    return store.put(manifest.model_dump_json().encode(), "application/json")


def lemma(log: Log, name: str, *, verified: bool = True, manifest: bool | str = True) -> UUID:
    """A lemma as goal node of the proof graph; its ``lemma_id`` is the node ID."""
    lemma_id = uuid4()
    log.add("proof.goal.created", {"proof_node_id": str(lemma_id), "goal": name})
    log.add("lemma.discovered", {"lemma_id": str(lemma_id), "name": name})
    if verified:
        payload: dict[str, Any] = {
            "lemma_id": str(lemma_id),
            "verification_result_id": str(uuid4()),
        }
        if manifest:
            payload["artifact"] = manifest if isinstance(manifest, str) else artifact()
        log.add("lemma.verified", payload, agent_id="verifier")
    return lemma_id


def failed_run() -> tuple[Log, dict[str, UUID]]:
    """Two verified lemmas, one depending on the other, an unverified one; main proof fails."""
    log = Log()
    ids = {
        "base": lemma(log, "odd_add_odd"),
        "main": lemma(log, "sum_odd_eq_sq"),
        "open": lemma(log, "open_lemma", verified=False),
    }
    for source, target in (("main", "base"), ("main", "base"), ("main", "open")):
        log.add(
            "proof.relation.added",
            {
                "relation": "DEPENDS_ON",
                "source_id": str(ids[source]),
                "target_node_id": str(ids[target]),
            },
        )
    log.add(
        "proof.verification.failed",
        {"attempt_id": str(uuid4()), "failure_code": "INVALID_INFERENCE", "message": "open goal"},
    )
    log.add("run.completed", {"final_status": "FAILED"})
    return log, ids


def test_verified_lemmas_are_ingested_although_the_main_proof_failed() -> None:
    log, ids = failed_run()
    events, knowledge = MemoryEvents(log.events), MemoryKnowledge()

    report = ingest_run(events, knowledge, log.run_id, VERSIONS)

    assert set(report.lemma_ids) == {ids["base"], ids["main"]}
    assert set(knowledge.objects) == {ids["base"], ids["main"]}
    base = knowledge.objects[ids["base"]]
    assert base.object_class is ObjectClass.LEMMA
    assert base.name == "odd_add_odd"
    assert base.verification_status is VerificationStatus.VERIFIED
    assert base.source_id == log.run_id
    assert base.proof_artifact_id is not None
    [edge] = knowledge.edges.values()
    assert (edge.relation, edge.from_object_id, edge.to_object_id) == (
        Relation.DEPENDS_ON,
        ids["main"],
        ids["base"],
    )
    assert edge.provenance.verification_result_id is not None
    assert edge.proof_artifact_id == knowledge.objects[ids["main"]].proof_artifact_id


def test_lemma_is_found_under_the_same_id_in_proof_graph_and_knowledge_graph() -> None:
    log, ids = failed_run()
    events, knowledge = MemoryEvents(log.events), MemoryKnowledge()
    ingest_run(events, knowledge, log.run_id, VERSIONS)

    graph = ProofGraphProjection()
    for event in events.read(log.run_id):
        graph.apply(event)
    proof_nodes = graph.state()[log.run_id].nodes
    for lemma_id in (ids["base"], ids["main"]):
        assert lemma_id in proof_nodes
        assert knowledge.objects[lemma_id].object_id == lemma_id


def test_every_new_entry_is_announced_with_knowledge_updated() -> None:
    log, ids = failed_run()
    events, knowledge = MemoryEvents(log.events), MemoryKnowledge()
    report = ingest_run(events, knowledge, log.run_id, VERSIONS)

    updates = events.of_type("knowledge.updated")
    announced = {(e.payload["entity_id"], e.payload["entity_type"]) for e in updates}
    assert announced == {
        (str(ids["base"]), "Lemma"),
        (str(ids["main"]), "Lemma"),
        (str(report.edge_ids[0]), "KnowledgeEdge"),
    }
    assert all(e.agent_id is None and e.parent_event_id is not None for e in updates)


def test_reingesting_a_run_changes_nothing() -> None:
    log, _ = failed_run()
    events, knowledge = MemoryEvents(log.events), MemoryKnowledge()
    first = ingest_run(events, knowledge, log.run_id, VERSIONS)
    count = len(events.events)
    assert ingest_run(events, knowledge, log.run_id, VERSIONS) == first
    assert len(events.events) == count


def test_verified_lemma_without_manifest_is_skipped() -> None:
    log = Log()
    old = lemma(log, "old_payload", manifest=False)
    events, knowledge = MemoryEvents(log.events), MemoryKnowledge()
    report = ingest_run(events, knowledge, log.run_id, VERSIONS)
    assert report.skipped == (old,)
    assert knowledge.objects == {}
    assert events.of_type("knowledge.updated") == []


@pytest.mark.parametrize("role", list(AgentRole))
def test_no_agent_role_may_write_the_knowledge_graph(role: AgentRole) -> None:
    with pytest.raises(PermissionDeniedError):
        check_emit(role, "any-agent", "knowledge.updated")


def test_knowledge_graph_endpoint_finds_lemma_under_its_proof_node_id(tmp_path: Path) -> None:
    log, ids = failed_run()
    events, knowledge = MemoryEvents(log.events), MemoryKnowledge()
    ingest_run(events, knowledge, log.run_id, VERSIONS)

    backend = ReadBackend(
        events, InMemorySnapshotStore(), FileSystemArtifactStore(tmp_path), KnowledgeView(knowledge)
    )
    client = TestClient(create_app(backend))
    graph = client.get("/api/v1/knowledge-graph").json()
    proof = client.get(f"/api/v1/runs/{log.run_id}/proof-graph").json()["graph"]

    by_id = {o["object_id"]: o for o in graph["objects"]}
    for key in ("base", "main"):
        lemma = by_id[str(ids[key])]
        assert lemma["verification_status"] == "VERIFIED"
        assert lemma["trust_level"] == "VERIFIED" and lemma["quarantined"] is False
        assert lemma["source_id"] == str(log.run_id)  # way back: run and node of the lemma
        assert lemma["object_id"] in proof["nodes"]  # way there: same ID as the proof node
    [edge] = graph["edges"]
    assert edge["relation"] == "DEPENDS_ON"
    assert edge["trust_level"] == "VERIFIED" and edge["quarantined"] is False
    assert edge["provenance"]["epistemic_level"] == "FORMALLY_VERIFIED"
    assert graph["domains"] == {}  # the run never classified its problem


def test_knowledge_graph_names_the_latest_domain_of_the_source_run(tmp_path: Path) -> None:
    log, ids = failed_run()
    problem_id = uuid4()
    for domain in ("algebra", "number_theory"):
        classification = Classification(domain=domain, methods=("divisibility",), complexity=1)
        payload = classified_payload(problem_id, classification, RuleClassifier())
        log.add("problem.classified", payload)
    events, knowledge = MemoryEvents(log.events), MemoryKnowledge()
    ingest_run(events, knowledge, log.run_id, VERSIONS)
    other = knowledge.objects[ids["base"]].model_copy(
        update={"object_id": uuid4(), "source_id": uuid4()}
    )
    knowledge.add(other)

    backend = ReadBackend(
        events, InMemorySnapshotStore(), FileSystemArtifactStore(tmp_path), KnowledgeView(knowledge)
    )
    domains = TestClient(create_app(backend)).get("/api/v1/knowledge-graph").json()["domains"]

    assert domains == {str(ids["base"]): "number_theory", str(ids["main"]): "number_theory"}


def test_knowledge_graph_endpoint_without_store_is_unavailable(tmp_path: Path) -> None:
    backend = ReadBackend(
        MemoryEvents([]), InMemorySnapshotStore(), FileSystemArtifactStore(tmp_path)
    )
    response = TestClient(create_app(backend)).get("/api/v1/knowledge-graph")
    assert response.status_code == 503
    assert response.json()["error"] == "UNAVAILABLE"


@pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")
def test_ingestion_against_postgres() -> None:
    assert URL is not None
    events, knowledge = PostgresEventStore(URL), PostgresKnowledgeStore(URL)
    events.migrate()
    knowledge.migrate()
    log, ids = failed_run()
    for e in log.events:
        events.append(EventDraft(**e.model_dump(exclude={"sequence"})))

    report = ingest_run(events, knowledge, log.run_id, VERSIONS)
    assert ingest_run(events, knowledge, log.run_id, VERSIONS) == report

    stored = knowledge.get(ids["base"])
    assert stored is not None and stored.verification_status is VerificationStatus.VERIFIED
    assert [e.edge_id for e in knowledge.edges_from(ids["main"])] == list(report.edge_ids)
    updates = [e for e in events.read(log.run_id) if e.type == "knowledge.updated"]
    assert len(updates) == 3
    assert {ids["base"], ids["main"]} <= {o.object_id for o in knowledge.objects()}
    assert set(report.edge_ids) <= {e.edge_id for e in knowledge.edges()}


NAT = "\N{DOUBLE-STRUCK CAPITAL N}"
SQ = f"theorem sq_le (a b : {NAT}) (h : a \u2264 b) : a * a \u2264 b * b"


def test_statement_text_closes_binders_with_foralls() -> None:
    assert (
        statement_text(SQ) == f"\u2200 (a b : {NAT}), \u2200 (h : a \u2264 b), a * a \u2264 b * b"
    )
    assert statement_text("theorem t : 1 = 1") == "1 = 1"
    with pytest.raises(ValueError, match="bracketed"):
        statement_text(f"theorem t a : a = (a : {NAT})")


def test_ingestion_indexes_statements_and_reports_unreadable_ones(tmp_path: Path) -> None:
    store = FileSystemArtifactStore(tmp_path)
    log = Log()
    good = lemma(log, "sq_le", manifest=stored_manifest(store, SQ))
    broken = lemma(log, "broken", manifest=stored_manifest(store, "theorem t x : x"))
    missing = lemma(log, "missing")
    knowledge = MemoryKnowledge()

    report = ingest_run(
        MemoryEvents(log.events),
        knowledge,
        log.run_id,
        VERSIONS,
        artifacts=store,
        statements=knowledge,
    )

    assert set(report.lemma_ids) == {good, broken, missing}
    assert knowledge.statements == {good: statement_text(SQ)}
    assert set(report.unindexed) == {broken, missing}


@pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")
def test_alpha_equivalent_statement_finds_lemma_verified_in_a_run(tmp_path: Path) -> None:
    assert URL is not None
    events, knowledge = PostgresEventStore(URL), PostgresKnowledgeStore(URL)
    events.migrate()
    knowledge.migrate()
    store = FileSystemArtifactStore(tmp_path)
    name = f"sq_le_{uuid4().hex[:8]}"
    log = Log()
    lemma_id = lemma(log, name, manifest=stored_manifest(store, SQ.replace("sq_le", name)))
    for e in log.events:
        events.append(EventDraft(**e.model_dump(exclude={"sequence"})))

    report = ingest_run(
        events, knowledge, log.run_id, VERSIONS, artifacts=store, statements=knowledge
    )

    assert report.unindexed == ()
    renamed = f"\u2200 (x y : {NAT}), \u2200 (hxy : x \u2264 y), x * x \u2264 y * y"
    assert lemma_id in {o.object_id for o in knowledge.search(statement=renamed)}
