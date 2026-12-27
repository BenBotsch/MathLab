"""Ingest verified results into the knowledge graph (F-10.03) and read them (F-21.01)."""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from mathlab.api import create_app
from mathlab.api.read import ReadBackend
from mathlab.core.canonical import CanonicalContent, CanonicalForm, canonicalized_payload
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import validate_payload
from mathlab.core.fidelity import FidelityItem
from mathlab.core.provenance import VersionContext
from mathlab.core.status import VerificationStatus
from mathlab.core.target import ConfirmedStatement, statement_hash
from mathlab.engines.lean_check import TOOLCHAIN, AxiomPolicy
from mathlab.engines.sandbox import SandboxLimits
from mathlab.engines.verification_archive import VerificationManifest
from mathlab.knowledge.knowledge_ingest import ingest_run, statement_text
from mathlab.knowledge.knowledge_reuse import blind_reuse, find_reusable
from mathlab.permissions import AgentRole, PermissionDeniedError, check_emit
from mathlab.post_run import post_process
from mathlab.problems.problem_classifier import Classification, RuleClassifier, classified_payload
from mathlab.problems.problem_import import (
    PROBLEM_STREAM_ID,
    InputFormat,
    ProblemInput,
    import_problem,
)
from mathlab.problems.problem_targets import registered_statement, review_statement
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.events import EventDraft, PostgresEventStore
from mathlab.storage.knowledge import (
    UNRESTRICTED,
    KnowledgeEdge,
    KnowledgeObject,
    KnowledgeObjectConflictError,
    ObjectClass,
    PostgresKnowledgeStore,
    Relation,
    ValidityScope,
    index_statement,
)
from mathlab.storage.projections import ProofGraphProjection
from mathlab.storage.snapshots import InMemorySnapshotStore
from mathlab.testing.events import T0, Log, step_verified
from mathlab.testing.knowledge import FakeSource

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
        self.domains: dict[UUID, ValidityScope] = {}
        self.edges: dict[UUID, KnowledgeEdge] = {}

    def add(self, obj: KnowledgeObject) -> KnowledgeObject:
        if self.objects.setdefault(obj.object_id, obj) != obj:
            raise KnowledgeObjectConflictError(str(obj.object_id))
        return obj

    def add_statement(
        self, object_id: UUID, statement: str, validity: ValidityScope = UNRESTRICTED
    ) -> None:
        self.statements[object_id] = statement
        self.domains[object_id] = validity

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

    def edges_from(self, object_id: UUID) -> list[KnowledgeEdge]:
        return [e for e in self.edges() if e.from_object_id == object_id]

    def edges_to(self, object_id: UUID) -> list[KnowledgeEdge]:
        return [e for e in self.edges() if e.to_object_id == object_id]

    def statement(self, object_id: UUID) -> str | None:
        return self.memory.statements.get(object_id)

    def validity(self, object_id: UUID) -> ValidityScope:
        return self.memory.domains.get(object_id, UNRESTRICTED)


def artifact() -> str:
    return "sha256:" + uuid4().hex * 2


def confirmed(lean_code: str, problem_id: UUID | None = None) -> ConfirmedStatement:
    imports = ("Mathlib",)
    return ConfirmedStatement(
        id=uuid4(),
        version=1,
        created_at=datetime.now(UTC),
        problem_id=problem_id or uuid4(),
        formal_statement_id=uuid4(),
        lean_code=lean_code,
        imports=imports,
        toolchain=TOOLCHAIN,
        statement_hash=statement_hash(lean_code, imports, TOOLCHAIN),
    )


def stored_manifest(store: FileSystemArtifactStore, lean_code: str) -> str:
    """A minimal archive manifest of a check of ``lean_code``, stored in ``store``."""
    target = confirmed(lean_code)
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
        source=store.put(lean_code.encode(), "text/plain"),
        log=store.put(b"", "text/plain"),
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


def test_ingestion_reports_a_statement_nested_too_deeply_as_unindexed(tmp_path: Path) -> None:
    class Indexing(MemoryKnowledge):
        """Reads a statement before storing it, as ``PostgresKnowledgeStore`` does."""

        def add_statement(
            self, object_id: UUID, statement: str, validity: ValidityScope = UNRESTRICTED
        ) -> None:
            index_statement(statement)
            super().add_statement(object_id, statement, validity)

    store = FileSystemArtifactStore(tmp_path)
    log = Log()
    deep_code = "theorem deep : " + "1" + " + 1" * 500 + " = 501"
    deep = lemma(log, "deep", manifest=stored_manifest(store, deep_code))
    good = lemma(log, "sq_le", manifest=stored_manifest(store, SQ))
    knowledge = Indexing()

    report = ingest_run(
        MemoryEvents(log.events),
        knowledge,
        log.run_id,
        VERSIONS,
        artifacts=store,
        statements=knowledge,
    )

    assert set(report.lemma_ids) == {deep, good}
    assert list(knowledge.statements) == [good]
    assert report.unindexed == (deep,)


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


# The domain of the lemma that states the target (ADR-0015; F-10.27).

TARGET = f"theorem target (n : {NAT}) : 0 < n + 1"
RENAMED_TARGET = f"theorem found (m : {NAT}) : 0 < m + 1"
HELPER = f"theorem helper (n : {NAT}) : 0 \u2264 n"
DOMAIN = ValidityScope(scope=("n is odd",), exceptions=("n = 3",))
LATER = ValidityScope(scope=("n is even",))
BEFORE, AFTER = T0 - timedelta(minutes=1), T0 + timedelta(minutes=1)


def started(target: str = TARGET, problem_id: UUID | None = None) -> tuple[Log, UUID]:
    """The log of a run on ``target`` and its problem."""
    log, problem_id = Log(), problem_id or uuid4()
    log.add(
        "run.created",
        {
            "problem_id": str(problem_id),
            "title": "positive successor",
            "mode": "BLIND_REDISCOVERY",
            "max_model_calls": 1,
            "max_runtime_seconds": 60,
            "statement_id": str(uuid4()),
            "statement_hash": statement_hash(target, ("Mathlib",), TOOLCHAIN),
            "lean_code": target,
        },
    )
    return log, problem_id


def run_on(
    store: FileSystemArtifactStore, target: str = TARGET, problem_id: UUID | None = None
) -> tuple[Log, UUID, dict[str, UUID]]:
    """A run on ``target`` that verified a lemma stating it and an auxiliary lemma."""
    log, problem_id = started(target, problem_id)
    ids = {
        "target": lemma(log, "found", manifest=stored_manifest(store, RENAMED_TARGET)),
        "helper": lemma(log, "helper", manifest=stored_manifest(store, HELPER)),
    }
    return log, problem_id, ids


def recorded_forms(problem_id: UUID, *versions: tuple[ValidityScope, datetime]) -> Log:
    """The problem stream with one ``problem.canonicalized`` per version."""
    problems = Log(PROBLEM_STREAM_ID)
    form: CanonicalForm | None = None
    for domain, at in versions:
        content = CanonicalContent(
            goal="0 < n + 1", scope=domain.scope, exceptions=domain.exceptions
        )
        if form is None:
            form = CanonicalForm.create(problem_id, content, id=uuid4(), created_at=at)
        else:
            form = form.revise(content, id=uuid4(), created_at=at, reason="other domain")
        problems.add("problem.canonicalized", canonicalized_payload(form), timestamp=at)
    return problems


def indexed(
    log: Log, problems: list[EventEnvelope], store: FileSystemArtifactStore
) -> tuple[MemoryKnowledge, tuple[UUID, ...]]:
    knowledge = MemoryKnowledge()
    events = MemoryEvents([*log.events, *problems])
    report = ingest_run(
        events, knowledge, log.run_id, VERSIONS, artifacts=store, statements=knowledge
    )
    return knowledge, report.unindexed


def test_only_the_lemma_stating_the_target_gets_the_domain_of_the_problem(tmp_path: Path) -> None:
    store = FileSystemArtifactStore(tmp_path)
    log, problem_id, ids = run_on(store)
    problems = recorded_forms(problem_id, (DOMAIN, BEFORE)).events
    other_problem = recorded_forms(uuid4(), (LATER, BEFORE)).events

    knowledge, unindexed = indexed(log, [*problems, *other_problem], store)

    assert unindexed == ()
    assert knowledge.domains == {ids["target"]: DOMAIN, ids["helper"]: UNRESTRICTED}


def test_domain_is_the_one_current_when_the_run_started(tmp_path: Path) -> None:
    store = FileSystemArtifactStore(tmp_path)
    log, problem_id, ids = run_on(store)
    problems = recorded_forms(problem_id, (DOMAIN, BEFORE), (LATER, AFTER)).events

    knowledge, _ = indexed(log, problems, store)

    assert knowledge.domains[ids["target"]] == DOMAIN


@pytest.mark.parametrize(
    ("target", "versions"),
    [
        (TARGET, ()),
        (TARGET, ((DOMAIN, AFTER),)),
        # a target with a context is no header the fingerprint compares
        (f"def f (n : {NAT}) := n\n\n{TARGET}", ((DOMAIN, BEFORE),)),
    ],
    ids=["no form", "form recorded after the start", "target with context"],
)
def test_lemma_stays_unrestricted_without_a_domain_to_inherit(
    tmp_path: Path, target: str, versions: tuple[tuple[ValidityScope, datetime], ...]
) -> None:
    store = FileSystemArtifactStore(tmp_path)
    log, problem_id, ids = run_on(store, target)

    knowledge, unindexed = indexed(log, recorded_forms(problem_id, *versions).events, store)

    assert unindexed == ()
    assert knowledge.domains[ids["target"]] == UNRESTRICTED


def test_target_lemma_is_not_indexed_when_its_domain_cannot_be_read(tmp_path: Path) -> None:
    store = FileSystemArtifactStore(tmp_path)
    log, problem_id, ids = run_on(store)
    second_only = recorded_forms(problem_id, (DOMAIN, BEFORE), (LATER, BEFORE)).events[1:]

    knowledge, unindexed = indexed(log, second_only, store)

    assert unindexed == (ids["target"],)
    assert knowledge.domains == {ids["helper"]: UNRESTRICTED}


def test_domain_given_with_the_approval_reaches_the_lemma(tmp_path: Path) -> None:
    store = FileSystemArtifactStore(tmp_path)
    imported = import_problem(
        ProblemInput(
            format=InputFormat.LEAN,
            content=TARGET,
            title="positive successor",
            informal_statement="Every successor is positive.",
        ),
        store,
        run_id=PROBLEM_STREAM_ID,
        trace_id=uuid4(),
        now=BEFORE,
    )
    register = Log(PROBLEM_STREAM_ID)
    register.add("problem.created", imported.draft.payload, timestamp=BEFORE)
    created = register.events[0].model_copy(update={"problem_id": imported.problem.id})
    _, drafts = review_statement(
        [created],
        registered_statement([created], imported.problem.id, store),
        reviewer="ada",
        checklist=dict.fromkeys(FidelityItem, True),
        notes=None,
        now=BEFORE,
        scope=DOMAIN.scope,
        exceptions=DOMAIN.exceptions,
    )
    problems = [EventEnvelope(**d.model_dump(), sequence=i) for i, d in enumerate(drafts, 2)]
    log, _, ids = run_on(store, problem_id=imported.problem.id)

    knowledge, unindexed = indexed(log, problems, store)

    assert unindexed == ()
    assert knowledge.domains == {ids["target"]: DOMAIN, ids["helper"]: UNRESTRICTED}


@pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")
def test_search_with_the_domain_finds_the_lemma_after_the_run(tmp_path: Path) -> None:
    assert URL is not None
    events, knowledge = PostgresEventStore(URL), PostgresKnowledgeStore(URL)
    events.migrate()
    knowledge.migrate()
    store = FileSystemArtifactStore(tmp_path)
    log, problem_id, ids = run_on(store)
    domain = ValidityScope(scope=(f"n is odd ({uuid4().hex[:8]})",))
    for e in [*recorded_forms(problem_id, (domain, BEFORE)).events, *log.events]:
        events.append(EventDraft(**e.model_dump(exclude={"sequence"})))

    result = post_process(
        events, knowledge, log.run_id, VERSIONS, artifacts=store, statements=knowledge
    )

    assert result is not None and not result.knowledge_failed
    assert [o.object_id for o in knowledge.search(validity=domain)] == [ids["target"]]
    helpers = knowledge.search(statement=statement_text(HELPER), validity=UNRESTRICTED)
    assert ids["helper"] in {o.object_id for o in helpers}


# Lemmas taken out of the proof of another run (F-25.08).


def extracted(log: Log, lemma_id: UUID, origin: UUID) -> dict[str, str]:
    """Record that ``lemma_id`` was taken out of the proof of the entry ``origin``."""
    source, result = uuid4(), uuid4()
    log.add(
        "run.postprocessing.recorded",
        {
            "source_run_id": str(source),
            "result": {
                "step": "lemmas",
                "proofs": 1,
                "lemmas": [
                    {
                        "lemma_id": str(lemma_id),
                        "name": "t_h",
                        "lean_code": "theorem t_h : 0 = 0",
                        "statement_hash": "hash",
                        "origin_verification_result_id": str(result),
                        "origin_entry_id": str(origin),
                    }
                ],
                "passed_over": [],
                "omitted": 0,
                "unread": [],
            },
        },
    )
    return {
        "source_run_id": str(source),
        "verification_result_id": str(result),
        "entry_id": str(origin),
        "statement_hash": "hash",
    }


def test_an_extracted_lemma_names_and_links_its_origin() -> None:
    first, second = Log(), Log()
    origin, taken = lemma(first, "origin"), lemma(second, "t_h")
    rejected = lemma(second, "t_k", verified=False)
    derived = extracted(second, taken, origin)
    extracted(second, rejected, origin)
    events, knowledge = MemoryEvents(first.events + second.events), MemoryKnowledge()
    ingest_run(events, knowledge, first.run_id, VERSIONS)
    report = ingest_run(events, knowledge, second.run_id, VERSIONS)

    assert set(knowledge.objects) == {origin, taken}
    entry = knowledge.objects[taken]
    assert entry.content["derived_from"] == derived
    assert entry.content["verification_result_id"] != derived["verification_result_id"]
    assert "derived_from" not in knowledge.objects[origin].content
    [edge] = knowledge.edges.values()
    assert (edge.relation, edge.from_object_id, edge.to_object_id) == (
        Relation.DERIVED_FROM,
        taken,
        origin,
    )
    # No checker looked at the derivation itself.
    assert edge.verification_status is VerificationStatus.OPEN and edge.proof_artifact_id is None
    assert report.edge_ids == (edge.edge_id,)
    assert ingest_run(events, knowledge, second.run_id, VERSIONS) == report


@pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")
def test_an_extracted_lemma_whose_origin_is_missing_is_ingested_without_edge() -> None:
    assert URL is not None
    events, knowledge = PostgresEventStore(URL), PostgresKnowledgeStore(URL)
    events.migrate()
    knowledge.migrate()
    first, second = Log(), Log()
    origin = lemma(first, "origin")
    known, orphan = lemma(second, "t_h"), lemma(second, "t_k")
    extracted(second, known, origin)
    derived = extracted(second, orphan, uuid4())
    for e in first.events + second.events:
        events.append(EventDraft(**e.model_dump(exclude={"sequence"})))
    ingest_run(events, knowledge, first.run_id, VERSIONS)
    report = ingest_run(events, knowledge, second.run_id, VERSIONS)
    assert set(report.lemma_ids) == {known, orphan}
    assert [e.to_object_id for e in knowledge.edges_from(known)] == [origin]
    assert knowledge.edges_from(orphan) == []
    stored = knowledge.get(orphan)
    assert stored is not None and stored.content["derived_from"] == derived


# The proven target statement (ARCH §11.1; F-10.28).

OTHER_TARGET = f"theorem other (k : {NAT}) : 0 < k + 2"


def proved(log: Log, manifest: str | None) -> UUID:
    """A checked step that completes the proof of the target; returns its verification result."""
    result_id = uuid4()
    fields = {} if manifest is None else {"artifact": manifest}
    step = step_verified(uuid4(), result_id, **fields)
    log.add("proof.step.verified", step, agent_id="verifier")
    completed = {"attempt_id": str(uuid4()), "verification_result_id": str(result_id)}
    log.add("proof.completed", completed, agent_id="verifier")
    return result_id


def test_proven_target_is_ingested_as_theorem_with_its_checked_proof(tmp_path: Path) -> None:
    store = FileSystemArtifactStore(tmp_path)
    log, _ = started()
    manifest = stored_manifest(store, TARGET)
    result_id = proved(log, manifest)
    log.add("run.completed", {"final_status": "COMPLETED"})
    events, knowledge = MemoryEvents(log.events), MemoryKnowledge()

    report = ingest_run(
        events, knowledge, log.run_id, VERSIONS, artifacts=store, statements=knowledge
    )

    [theorem] = knowledge.objects.values()
    assert report.theorem_id == theorem.object_id
    assert theorem.object_class is ObjectClass.THEOREM
    assert theorem.name == "target"
    assert theorem.source_id == log.run_id
    assert theorem.verification_status is VerificationStatus.VERIFIED
    assert theorem.proof_artifact_id == manifest
    assert theorem.content == {"verification_result_id": str(result_id)}
    assert knowledge.statements == {theorem.object_id: statement_text(TARGET)}
    [update] = events.of_type("knowledge.updated")
    [checked] = events.of_type("proof.step.verified")
    assert update.payload["entity_id"] == str(theorem.object_id)
    assert update.payload["entity_type"] == "Theorem"
    assert update.parent_event_id == checked.event_id


def test_a_later_proof_of_the_target_changes_nothing_on_reingestion() -> None:
    log, _ = started()
    first = artifact()
    proved(log, first)
    events, knowledge = MemoryEvents(log.events), MemoryKnowledge()
    report = ingest_run(events, knowledge, log.run_id, VERSIONS)

    proved(log, artifact())
    announced = events.of_type("knowledge.updated")
    events = MemoryEvents([*log.events, *announced])

    assert ingest_run(events, knowledge, log.run_id, VERSIONS) == report
    assert events.of_type("knowledge.updated") == announced
    assert [o.proof_artifact_id for o in knowledge.objects.values()] == [first]


@pytest.mark.parametrize("missing", ["run.created", "proof.step.verified", "proof.completed"])
def test_no_theorem_without_target_and_checked_proof(missing: str) -> None:
    log, _ = started()
    proved(log, artifact())
    events = MemoryEvents([e for e in log.events if e.type != missing])
    knowledge = MemoryKnowledge()

    report = ingest_run(events, knowledge, log.run_id, VERSIONS)

    assert report.theorem_id is None and report.skipped == ()
    assert knowledge.objects == {}
    assert events.of_type("knowledge.updated") == []


def test_proven_target_without_manifest_is_skipped() -> None:
    log, _ = started()
    proved(log, None)
    knowledge = MemoryKnowledge()

    report = ingest_run(MemoryEvents(log.events), knowledge, log.run_id, VERSIONS)

    assert report.theorem_id is None and len(report.skipped) == 1
    assert knowledge.objects == {}


def test_theorem_gets_the_domain_of_the_problem(tmp_path: Path) -> None:
    store = FileSystemArtifactStore(tmp_path)
    log, problem_id = started()
    proved(log, stored_manifest(store, TARGET))
    problems = recorded_forms(problem_id, (DOMAIN, BEFORE)).events

    knowledge, unindexed = indexed(log, problems, store)

    assert unindexed == ()
    assert list(knowledge.domains.values()) == [DOMAIN]


@pytest.mark.parametrize(
    ("target", "same_problem", "offered"),
    [
        (OTHER_TARGET, False, True),
        (TARGET, False, False),
        (RENAMED_TARGET, False, False),
        (OTHER_TARGET, True, False),
    ],
    ids=["other target", "same target", "equivalent target", "same problem"],
)
def test_blind_run_does_not_get_the_theorem_that_solves_its_target(
    tmp_path: Path, target: str, same_problem: bool, offered: bool
) -> None:
    store = FileSystemArtifactStore(tmp_path)
    log, problem_id = started()
    proved(log, stored_manifest(store, TARGET))
    knowledge, _ = indexed(log, [], store)
    source = FakeSource()
    source.objs, source.stmts = dict(knowledge.objects), dict(knowledge.statements)
    [theorem_id] = source.objs

    lemmas = blind_reuse(
        source,
        store,
        confirmed(target, problem_id if same_problem else None),
        run_problem={log.run_id: problem_id}.get,
    )

    # Retrieval finds the theorem every time; only the blind filter withholds it.
    assert [x.object_id for x in find_reusable(source, store, target)] == [theorem_id]
    assert lemmas is not None
    assert [x.object_id for x in lemmas.find(target)] == ([theorem_id] if offered else [])


@pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")
def test_search_with_the_domain_finds_the_theorem_after_the_run(tmp_path: Path) -> None:
    assert URL is not None
    events, knowledge = PostgresEventStore(URL), PostgresKnowledgeStore(URL)
    events.migrate()
    knowledge.migrate()
    store = FileSystemArtifactStore(tmp_path)
    log, problem_id = started()
    proved(log, stored_manifest(store, TARGET))
    log.add("run.completed", {"final_status": "COMPLETED"})
    domain = ValidityScope(scope=(f"n is odd ({uuid4().hex[:8]})",))
    for e in [*recorded_forms(problem_id, (domain, BEFORE)).events, *log.events]:
        events.append(EventDraft(**e.model_dump(exclude={"sequence"})))

    result = post_process(
        events, knowledge, log.run_id, VERSIONS, artifacts=store, statements=knowledge
    )

    assert result is not None and not result.knowledge_failed
    [theorem] = knowledge.search(validity=domain)
    assert result.knowledge_entry_ids == [theorem.object_id]
    assert theorem.object_class is ObjectClass.THEOREM and theorem.source_id == log.run_id
