"""Object classes and storage schema of the knowledge graph (F-10.01).

The database tests need PostgreSQL and run when ``MATHLAB_TEST_DATABASE_URL`` is set, see
``tests/storage/test_events.py``.
"""

import os
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest
from pydantic import ValidationError

from mathlab.core.status import VerificationStatus
from mathlab.storage.knowledge import (
    KnowledgeObject,
    KnowledgeObjectConflictError,
    ObjectClass,
    PostgresKnowledgeStore,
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
        "proof_artifact_id": uuid4(),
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


def test_entry_requires_source_and_verification_status() -> None:
    for missing in ("source_id", "verification_status", "proof_artifact_id"):
        data = obj().model_dump()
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
