"""Object classes and storage schema of the knowledge graph (F-10.01).

The database tests need PostgreSQL and run when ``MATHLAB_TEST_DATABASE_URL`` is set, see
``tests/storage/test_events.py``.
"""

import os
import tomllib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest
from pydantic import ValidationError

from mathlab.core.fingerprint import NORMALIZATION_REVISION
from mathlab.core.levels import EpistemicLevel
from mathlab.core.provenance import Provenance, SourceKind, SourceRef, VersionContext
from mathlab.core.status import VerificationStatus
from mathlab.storage.knowledge import (
    KnowledgeEdge,
    KnowledgeEdgeConflictError,
    KnowledgeObject,
    KnowledgeObjectConflictError,
    KnowledgeStatementConflictError,
    ObjectClass,
    PostgresKnowledgeStore,
    Relation,
    TrustLevel,
    UnknownKnowledgeObjectError,
    ValidityScope,
    index_statement,
)

URL = os.environ.get("MATHLAB_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)

ARCH_11_1 = [
    "Problem",
    "FormalStatement",
    "Definition",
    "Theorem",
    "Lemma",
    "Equation",
    "Expression",
    "Proof",
    "ProofMethod",
    "Concept",
    "Counterexample",
    "Experiment",
    "Model",
    "Publication",
    "AgentRun",
]
UI_6_1 = [
    "Problem",
    "FormalStatement",
    "Theorem",
    "Lemma",
    "Definition",
    "Equation",
    "Expression",
    "ProofMethod",
    "Concept",
    "Proof",
    "Counterexample",
    "Experiment",
    "Publication",
]


def obj(object_class: ObjectClass = ObjectClass.LEMMA, **overrides: object) -> KnowledgeObject:
    fields: dict[str, object] = {
        "object_id": uuid4(),
        "object_class": object_class,
        "name": "odd_add_odd",
        "content": {"lean": "theorem odd_add_odd : True := trivial"},
        "source_id": uuid4(),
        "proof_artifact_id": "sha256:" + uuid4().hex,
        "verification_status": VerificationStatus.VERIFIED,
        "created_at": NOW,
    }
    fields.update(overrides)
    return KnowledgeObject.model_validate(fields)


def test_object_classes_match_arch_and_include_ui_node_types() -> None:
    values = [c.value for c in ObjectClass]
    assert values == ARCH_11_1
    assert set(UI_6_1) <= set(values)


def test_verified_object_without_proof_artifact_is_rejected() -> None:
    with pytest.raises(ValidationError, match="proof_artifact_id"):
        obj(proof_artifact_id=None)
    assert obj(proof_artifact_id=None, verification_status=VerificationStatus.OPEN)


DERIVED = {"trust_level", "quarantined"}
NAT = "\N{DOUBLE-STRUCK CAPITAL N}"
DVD = "\N{DIVIDES}"


def test_entry_requires_source_and_verification_status() -> None:
    for missing in ("source_id", "verification_status", "proof_artifact_id"):
        data = obj().model_dump(exclude=DERIVED)
        del data[missing]
        with pytest.raises(ValidationError):
            KnowledgeObject.model_validate(data)


def test_no_graph_database_dependency_without_adr() -> None:
    pyproject = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    deps = " ".join(pyproject["project"]["dependencies"]).lower()
    for package in ("neo4j", "gremlin", "arango", "memgraph", "falkordb", "kuzu"):
        assert package not in deps


@pytest.fixture
def store() -> PostgresKnowledgeStore:
    assert URL is not None
    s = PostgresKnowledgeStore(URL)
    s.migrate()
    s.migrate()  # repeated migration is safe
    return s


@needs_db
def test_every_class_round_trips(store: PostgresKnowledgeStore) -> None:
    for object_class in ObjectClass:
        stored = obj(object_class)
        assert store.add(stored) == stored
        assert store.get(stored.object_id) == stored
        assert stored in store.by_class(object_class)


@needs_db
def test_add_is_idempotent_and_detects_conflicts(store: PostgresKnowledgeStore) -> None:
    stored = obj()
    store.add(stored)
    assert store.add(stored) == stored
    with pytest.raises(KnowledgeObjectConflictError):
        store.add(obj(object_id=stored.object_id, name="other"))
    assert store.get(stored.object_id) == stored


@needs_db
def test_unknown_object_is_none(store: PostgresKnowledgeStore) -> None:
    assert store.get(UUID(int=0)) is None


@needs_db
def test_database_rejects_verified_without_proof_and_unknown_class(
    store: PostgresKnowledgeStore,
) -> None:
    assert URL is not None
    insert = (
        "INSERT INTO knowledge_objects (object_id, object_class, name, content, source_id,"
        " proof_artifact_id, verification_status, created_at)"
        " VALUES (%s, %s, 'x', '{}', %s, NULL, %s, now())"
    )
    for object_class, status in (("Lemma", "VERIFIED"), ("Hunch", "OPEN")):
        with psycopg.connect(URL) as conn, pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(insert, (uuid4(), object_class, uuid4(), status))


ARCH_11_2 = [
    "USES_THEOREM",
    "DEPENDS_ON",
    "IS_EQUIVALENT_TO",
    "IMPLIES",
    "GENERALIZES",
    "IS_SPECIAL_CASE_OF",
    "USES_PROOF_METHOD",
    "HAS_COUNTEREXAMPLE",
    "PROVEN_BY",
    "SIMILAR_TO",
    "DERIVED_FROM",
    "REQUIRES_ASSUMPTION",
]

PROVENANCE = Provenance(
    source=SourceRef(kind=SourceKind.AGENT, identifier="tactic-generator"),
    conditions=("n : Nat",),
    epistemic_level=EpistemicLevel.CONJECTURED,
    version_context=VersionContext(toolchain="lean 4", library_versions={"Mathlib": "abc123"}),
)


def edge(relation: Relation = Relation.DEPENDS_ON, **overrides: object) -> KnowledgeEdge:
    fields: dict[str, object] = {
        "edge_id": uuid4(),
        "relation": relation,
        "from_object_id": uuid4(),
        "to_object_id": uuid4(),
        "source_id": uuid4(),
        "proof_artifact_id": None,
        "verification_status": VerificationStatus.OPEN,
        "provenance": PROVENANCE,
        "confidence": None,
        "created_at": NOW,
    }
    fields.update(overrides)
    return KnowledgeEdge.model_validate(fields)


def test_relations_match_arch_and_ui() -> None:
    assert [r.value for r in Relation] == ARCH_11_2


def test_edge_without_provenance_or_verification_status_is_rejected() -> None:
    for missing in ("provenance", "verification_status", "source_id", "proof_artifact_id"):
        data = edge().model_dump(exclude=DERIVED)
        del data[missing]
        with pytest.raises(ValidationError):
            KnowledgeEdge.model_validate(data)


def test_edge_invariants() -> None:
    with pytest.raises(ValidationError, match="proof_artifact_id"):
        edge(verification_status=VerificationStatus.VERIFIED)
    node = uuid4()
    with pytest.raises(ValidationError, match="itself"):
        edge(from_object_id=node, to_object_id=node)
    for confidence in (-0.1, 1.5):
        with pytest.raises(ValidationError):
            edge(confidence=confidence)
    assert edge(relation=Relation.SIMILAR_TO, confidence=0.8).confidence == 0.8


@needs_db
def test_every_relation_round_trips_with_direction(store: PostgresKnowledgeStore) -> None:
    lemma, theorem = store.add(obj()), store.add(obj(ObjectClass.THEOREM))
    for relation in Relation:
        stored = edge(
            relation,
            from_object_id=lemma.object_id,
            to_object_id=theorem.object_id,
            proof_artifact_id="sha256:" + uuid4().hex,
            verification_status=VerificationStatus.VERIFIED,
            confidence=0.5,
        )
        assert store.add_edge(stored) == stored
        assert store.get_edge(stored.edge_id) == stored
        assert stored in store.edges_from(lemma.object_id)
        assert stored in store.edges_to(theorem.object_id)
        assert stored not in store.edges_from(theorem.object_id)


@needs_db
def test_add_edge_is_idempotent_and_detects_conflicts(store: PostgresKnowledgeStore) -> None:
    a, b = store.add(obj()), store.add(obj())
    stored = edge(from_object_id=a.object_id, to_object_id=b.object_id)
    store.add_edge(stored)
    assert store.add_edge(stored) == stored
    with pytest.raises(KnowledgeEdgeConflictError):
        store.add_edge(stored.model_copy(update={"relation": Relation.IMPLIES}))
    assert store.get_edge(uuid4()) is None


@needs_db
def test_edge_to_unknown_object_is_rejected(store: PostgresKnowledgeStore) -> None:
    a = store.add(obj())
    with pytest.raises(UnknownKnowledgeObjectError):
        store.add_edge(edge(from_object_id=a.object_id))


@needs_db
def test_database_rejects_edge_without_provenance_or_status(
    store: PostgresKnowledgeStore,
) -> None:
    assert URL is not None
    a, b = store.add(obj()), store.add(obj())
    insert = (
        "INSERT INTO knowledge_edges (edge_id, relation, from_object_id, to_object_id,"
        " source_id, verification_status, provenance, created_at)"
        " VALUES (%s, 'IMPLIES', %s, %s, %s, %s, %s, now())"
    )
    for status, provenance in ((None, "{}"), ("OPEN", None), ("VERIFIED", "{}")):
        with psycopg.connect(URL) as conn, pytest.raises(psycopg.errors.IntegrityError):
            conn.execute(insert, (uuid4(), a.object_id, b.object_id, uuid4(), status, provenance))


def test_trust_level_follows_status_and_relation() -> None:
    proof = "sha256:" + uuid4().hex
    verified: dict[str, object] = {
        "verification_status": VerificationStatus.VERIFIED,
        "proof_artifact_id": proof,
    }
    assert obj().trust_level is TrustLevel.VERIFIED
    for status in (VerificationStatus.OPEN, VerificationStatus.REJECTED):
        assert obj(verification_status=status, proof_artifact_id=None).trust_level is (
            TrustLevel.PLAUSIBLE
        )
        assert edge(verification_status=status).trust_level is TrustLevel.PLAUSIBLE
    assert edge(Relation.DEPENDS_ON, **verified).trust_level is TrustLevel.VERIFIED
    # Similarity is never read as equivalence, not even with a verified status (ARCH §11.2).
    assert edge(Relation.SIMILAR_TO).trust_level is TrustLevel.SIMILAR
    assert edge(Relation.SIMILAR_TO, **verified).trust_level is TrustLevel.SIMILAR


def test_quarantined_entries_are_never_reported_as_verified() -> None:
    proof = "sha256:" + uuid4().hex
    entries: list[KnowledgeObject | KnowledgeEdge] = [
        obj(verification_status=status, proof_artifact_id=p)
        for status in VerificationStatus
        for p in (None, proof)
        if not (status is VerificationStatus.VERIFIED and p is None)
    ]
    entries += [
        edge(relation, verification_status=status, proof_artifact_id=p)
        for relation in Relation
        for status in VerificationStatus
        for p in (None, proof)
        if not (status is VerificationStatus.VERIFIED and p is None)
        and (relation is not Relation.IS_EQUIVALENT_TO or status is VerificationStatus.VERIFIED)
        and (relation is not Relation.IS_EQUIVALENT_TO or status is VerificationStatus.VERIFIED)
    ]
    for entry in entries:
        dumped = entry.model_dump(mode="json")
        assert dumped["quarantined"] is (dumped["trust_level"] != "VERIFIED")
        if entry.quarantined:
            assert entry.trust_level is not TrustLevel.VERIFIED
    assert any(e.quarantined for e in entries)
    assert any(not e.quarantined for e in entries)


def test_trust_level_cannot_be_supplied_by_a_caller() -> None:
    data = obj(verification_status=VerificationStatus.OPEN, proof_artifact_id=None).model_dump(
        exclude=DERIVED
    )
    with pytest.raises(ValidationError):
        KnowledgeObject.model_validate({**data, "trust_level": TrustLevel.VERIFIED})
    with pytest.raises(ValidationError):
        KnowledgeObject.model_validate({**data, "quarantined": False})


@needs_db
def test_queries_return_the_trust_level_of_every_hit(store: PostgresKnowledgeStore) -> None:
    hypothesis = store.add(obj(verification_status=VerificationStatus.OPEN, proof_artifact_id=None))
    lemma = store.add(obj())
    similar = store.add_edge(
        edge(Relation.SIMILAR_TO, from_object_id=hypothesis.object_id, to_object_id=lemma.object_id)
    )
    stored = store.get(hypothesis.object_id)
    assert stored is not None
    assert stored.trust_level is TrustLevel.PLAUSIBLE and stored.quarantined
    assert next(o for o in store.objects() if o.object_id == lemma.object_id).trust_level is (
        TrustLevel.VERIFIED
    )
    [found] = store.edges_from(hypothesis.object_id)
    assert found == similar
    assert found.trust_level is TrustLevel.SIMILAR and found.quarantined


def test_alpha_equivalent_statements_share_their_index() -> None:
    left = index_statement(f"∀ x : {NAT}, ∀ y : {NAT}, x + y = y + x")
    right = index_statement(f"∀ a : {NAT}, ∀ b : {NAT}, a + b = b + a")
    assert left == right
    assert {"∀", "+", "=", NAT} <= set(left.symbols)
    assert "x" not in left.symbols  # bound names are not symbols
    assert index_statement(f"∀ x : {NAT}, x - 1 = 1 - x") != index_statement(
        f"∀ x : {NAT}, 1 - x = x - 1"
    )


def test_unparsable_statement_is_rejected() -> None:
    with pytest.raises(ValueError):
        index_statement("theorem foo := by simp")


def _unique() -> str:
    return "c" + uuid4().hex


@needs_db
def test_alpha_equivalent_renaming_finds_the_same_lemma(store: PostgresKnowledgeStore) -> None:
    c = _unique()
    lemma = store.add(obj(name=f"Nat.{c}_comm"))
    other = store.add(obj(name=f"{c}_sub"))
    store.add_statement(lemma.object_id, f"∀ x : {NAT}, ∀ y : {NAT}, {c} (x + y) = {c} (y + x)")
    store.add_statement(other.object_id, f"∀ x : {NAT}, {c} (x - 1) = {c} x")

    renamed = f"∀ m : {NAT}, ∀ n : {NAT}, {c} (n + m) = {c} (m + n)"
    assert store.search(statement=renamed) == [lemma]
    [hit] = store.search(statement=renamed)
    assert hit.trust_level is TrustLevel.VERIFIED
    assert store.search(statement=f"∀ x : {NAT}, ∀ y : {NAT}, {c} (x - y) = {c} (y - x)") == []


@needs_db
def test_search_by_name_symbols_and_class(store: PostgresKnowledgeStore) -> None:
    c = _unique()
    lemma = store.add(obj(name=f"Nat.{c}"))
    theorem = store.add(obj(ObjectClass.THEOREM, name=f"{c}_prime"))
    store.add_statement(lemma.object_id, f"∀ n : {NAT}, {c} n {DVD} n")
    store.add_statement(theorem.object_id, f"∃ p, {c} p ∧ Nat.Prime p")

    assert store.search(name=c) == [lemma]  # without namespace
    assert store.search(name=f"Nat.{c}") == [lemma]
    assert store.search(name=c[:-1]) == []  # exact, not a substring
    assert sorted(store.search(symbols=(c,)), key=lambda o: o.object_id) == sorted(
        [lemma, theorem], key=lambda o: o.object_id
    )
    assert store.search(symbols=(c, "∃", "Nat.Prime")) == [theorem]
    assert store.search(symbols=(c, DVD, NAT)) == [lemma]
    assert store.search(symbols=(c,), object_class=ObjectClass.THEOREM) == [theorem]
    assert store.search(name=f"{c}_prime", object_class=ObjectClass.LEMMA) == []


@needs_db
def test_name_wildcards_are_literal(store: PostgresKnowledgeStore) -> None:
    c = _unique()
    store.add(obj(name=f"A.{c}xy"))
    assert store.search(name=f"{c}_y") == []
    assert store.search(name=f"{c}%") == []


@needs_db
def test_statement_errors(store: PostgresKnowledgeStore) -> None:
    c = _unique()
    lemma = store.add(obj(name=c))
    first = store.add_statement(lemma.object_id, f"∀ x : {NAT}, {c} x = x")
    assert store.add_statement(lemma.object_id, f"∀ x : {NAT}, {c} x = x") == first
    with pytest.raises(KnowledgeStatementConflictError):
        store.add_statement(lemma.object_id, f"∀ y : {NAT}, {c} y = y")
    with pytest.raises(UnknownKnowledgeObjectError):
        store.add_statement(uuid4(), f"∀ x : {NAT}, x = x")
    with pytest.raises(ValueError, match="criterion"):
        store.search()
    with pytest.raises(ValueError, match="limit"):
        store.search(name=c, limit=0)


@needs_db
def test_statement_returns_indexed_text(store: PostgresKnowledgeStore) -> None:
    lemma = store.add(obj(name=_unique()))
    assert store.statement(lemma.object_id) is None
    text = f"∀ n : {NAT}, n = n"
    store.add_statement(lemma.object_id, text)
    assert store.statement(lemma.object_id) == text


@needs_db
def test_search_by_pattern_returns_only_statements_with_the_subtree(
    store: PostgresKnowledgeStore,
) -> None:
    c = _unique()
    miss = store.add(obj(name=f"{c}_miss", created_at=NOW))
    hit = store.add(obj(name=f"{c}_hit", created_at=NOW + timedelta(seconds=1)))
    deep = store.add(obj(name=f"{c}_deep", created_at=NOW + timedelta(seconds=2)))
    store.add(obj(name=f"{c}_unindexed"))
    store.add_statement(miss.object_id, f"∀ x : {NAT}, ∀ y : {NAT}, {c} (x + y) = {c} (y + y)")
    store.add_statement(hit.object_id, f"∀ x : {NAT}, ∀ y : {NAT}, {c} (x + y) = {c} (y + x)")
    store.add_statement(deep.object_id, f"∀ n : {NAT}, P n → Q ({c} (n + 1) = {c} (1 + n))")

    pattern = f"{c} (?a + ?b) = {c} (?b + ?a)"
    assert store.search(pattern=pattern) == [hit, deep]
    # The limit counts matches: the earlier candidate without the subtree does not use it up.
    assert store.search(pattern=pattern, limit=1) == [hit]
    assert store.search(pattern=f"{c} (?a + ?a)") == [miss]
    assert store.search(pattern=f"{c} (?a * ?b)") == []
    assert store.search(pattern=pattern, name=f"{c}_deep") == [deep]
    with pytest.raises(ValueError):
        store.search(pattern="theorem foo := by simp")


@needs_db
def test_search_by_pattern_skips_a_stored_statement_nested_too_deeply(
    store: PostgresKnowledgeStore,
) -> None:
    c = _unique()
    old = store.add(obj(name=f"{c}_old", created_at=NOW))
    hit = store.add(obj(name=f"{c}_hit", created_at=NOW + timedelta(seconds=1)))
    store.add_statement(hit.object_id, f"∀ x : {NAT}, {c} x = x")
    store.add_statement(old.object_id, f"∀ y : {NAT}, {c} y = y")
    # A row written before the depth limit existed (F-10.32).
    assert URL is not None
    with psycopg.connect(URL) as conn:
        conn.execute(
            "UPDATE knowledge_statements SET statement = %s WHERE object_id = %s",
            (f"{c} x = x" + " + x" * 500, old.object_id),
        )

    assert store.search(pattern=f"{c} ?a = ?a") == [hit]


@needs_db
def test_search_with_validity_returns_only_that_domain(store: PostgresKnowledgeStore) -> None:
    c = _unique()
    everywhere, positive, but_two = (
        store.add(obj(name=f"{c}_{i}", created_at=NOW + timedelta(seconds=i))) for i in range(3)
    )
    store.add(obj(name=f"{c}_unindexed"))
    text = f"∀ n : {NAT}, {c} n"
    domain = ValidityScope(scope=("n ≥ 1", "n is odd"))
    narrower = ValidityScope(scope=("n ≥ 1", "n is odd"), exceptions=("n = 3",))
    store.add_statement(everywhere.object_id, text)
    store.add_statement(positive.object_id, text, domain)
    store.add_statement(but_two.object_id, text, narrower)

    reordered = ValidityScope(scope=("n is odd", " n ≥ 1", "n ≥ 1"))
    assert store.search(symbols=(c,), validity=reordered) == [positive]
    assert store.search(symbols=(c,), validity=narrower) == [but_two]
    assert store.search(symbols=(c,), validity=ValidityScope()) == [everywhere]
    assert store.search(symbols=(c,), validity=ValidityScope(scope=("n ≥ 1",))) == []
    assert store.search(symbols=(c,)) == [everywhere, positive, but_two]
    assert store.search(pattern=f"{c} ?n", validity=domain) == [positive]
    assert positive in store.search(validity=domain)
    assert everywhere not in store.search(validity=domain)
    assert store.validity(but_two.object_id) == narrower
    assert store.validity(everywhere.object_id) == ValidityScope()
    assert store.validity(uuid4()) == ValidityScope()

    store.add_statement(positive.object_id, text, reordered)  # the same domain: a no-op
    with pytest.raises(KnowledgeStatementConflictError):
        store.add_statement(positive.object_id, text)
    with pytest.raises(KnowledgeStatementConflictError):
        store.add_statement(positive.object_id, text, narrower)


def test_empty_restriction_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ValidityScope(scope=(" ",))
    with pytest.raises(ValidationError):
        ValidityScope(exceptions=("",))


@needs_db
@pytest.mark.parametrize("revision", range(1, NORMALIZATION_REVISION))
def test_reindex_recomputes_outdated_indexes_from_the_statement(
    store: PostgresKnowledgeStore, revision: int
) -> None:
    entry = store.add(obj())
    constant = _unique()
    statement = f"∀ (n : Nat) (h : 0 < n), {constant} n"
    index = store.add_statement(entry.object_id, statement)
    assert URL is not None
    with psycopg.connect(URL) as conn:
        conn.execute(
            "UPDATE knowledge_statements SET scheme = %s, structure = 'old' WHERE object_id = %s",
            (revision, entry.object_id),
        )
    assert store.search(statement=statement) == []

    assert store.reindex() >= 1

    assert store.search(statement=statement) == [entry]
    assert store.statement(entry.object_id) == statement
    assert store.add_statement(entry.object_id, statement) == index
    assert store.reindex() == 0
