"""Possible premises of a knowledge object: ``GET /knowledge-graph/{id}/premises`` (F-21.15)."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from mathlab.api import create_app
from mathlab.api.read import SUGGESTED_PREMISES, ReadBackend
from mathlab.core.event import EventEnvelope
from mathlab.core.status import VerificationStatus
from mathlab.knowledge.premise_index import MathlibVersion, Premise, PremiseIndex, PremiseSource
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.knowledge import (
    KnowledgeEdge,
    KnowledgeObject,
    ObjectClass,
    ValidityScope,
)
from mathlab.storage.snapshots import InMemorySnapshotStore

VERSION = MathlibVersion(mathlib_rev="a" * 40, toolchain="leanprover/lean4:v4.36.0")
STATEMENT = "\N{FOR ALL} (n : Nat), n + 0 = n"


def premise(name: str, *deps: str) -> Premise:
    return Premise(
        name=name,
        module="Mathlib.Algebra.Group.Basic",
        type=f"type of {name}",
        dependencies=deps,
        version=VERSION,
    )


INDEX = PremiseIndex(
    VERSION,
    [premise("Nat.add_zero", "HAdd.hAdd", "Nat", "Eq"), premise("Set.univ_union", "Set")],
)

LEMMA = KnowledgeObject(
    object_id=uuid4(),
    object_class=ObjectClass.LEMMA,
    name="add_zero_again",
    content={},
    source_id=uuid4(),
    proof_artifact_id=f"sha256:{'0' * 64}",
    verification_status=VerificationStatus.VERIFIED,
    created_at=datetime(2026, 12, 21, tzinfo=UTC),
)


class Knowledge:
    def __init__(self, statement: str | None) -> None:
        self._statement = statement

    def objects(self) -> list[KnowledgeObject]:
        return [LEMMA]

    def edges(self) -> list[KnowledgeEdge]:
        return []

    def get(self, object_id: UUID) -> KnowledgeObject | None:
        return LEMMA if object_id == LEMMA.object_id else None

    def statement(self, object_id: UUID) -> str | None:
        return self._statement if object_id == LEMMA.object_id else None

    def edges_from(self, object_id: UUID) -> list[KnowledgeEdge]:
        return []

    def edges_to(self, object_id: UUID) -> list[KnowledgeEdge]:
        return []

    def validity(self, object_id: UUID) -> ValidityScope:
        return ValidityScope()


class NoEvents:
    def read(self, run_id: UUID, after_sequence: int = 0) -> list[EventEnvelope]:
        return []

    def run_ids(self) -> list[UUID]:
        return []


def client(
    tmp_path: Path, premises: PremiseSource | None, statement: str | None = STATEMENT
) -> TestClient:
    backend = ReadBackend(
        NoEvents(),
        InMemorySnapshotStore(),
        FileSystemArtifactStore(tmp_path),
        Knowledge(statement),
        premises,
    )
    return TestClient(create_app(backend))


def url(object_id: UUID = LEMMA.object_id) -> str:
    return f"/api/v1/knowledge-graph/{object_id}/premises"


def test_suggestions_carry_the_library_reference_and_add_nothing_to_the_graph(
    tmp_path: Path,
) -> None:
    api = client(tmp_path, lambda: INDEX)
    body = api.get(url()).json()

    assert body == {
        "object_id": str(LEMMA.object_id),
        "availability": "AVAILABLE",
        "premises": [
            {
                "name": "Nat.add_zero",
                "type": "type of Nat.add_zero",
                "reference": f"Mathlib@{'a' * 40}/Mathlib.Algebra.Group.Basic:Nat.add_zero",
            }
        ],
    }
    graph = api.get("/api/v1/knowledge-graph").json()
    assert graph["edges"] == [] and [o["name"] for o in graph["objects"]] == ["add_zero_again"]


def test_the_number_of_suggestions_is_limited(tmp_path: Path) -> None:
    index = PremiseIndex(VERSION, [premise(f"Nat.l{i}", "Nat") for i in range(20)])
    body = client(tmp_path, lambda: index).get(url()).json()

    assert len(body["premises"]) == SUGGESTED_PREMISES


@pytest.mark.parametrize(
    ("premises", "statement", "availability"),
    [
        (None, STATEMENT, "NOT_CONFIGURED"),
        (lambda: None, STATEMENT, "NOT_READY"),
        (lambda: INDEX, None, "NO_STATEMENT"),
    ],
)
def test_an_empty_list_says_why(
    tmp_path: Path, premises: PremiseSource | None, statement: str | None, availability: str
) -> None:
    body = client(tmp_path, premises, statement).get(url()).json()

    assert body["availability"] == availability
    assert body["premises"] == []


def test_an_unknown_object_is_not_found(tmp_path: Path) -> None:
    response = client(tmp_path, lambda: INDEX).get(url(uuid4()))

    assert response.status_code == 404
    assert response.json()["error"] == "NOT_FOUND"


def test_without_a_knowledge_store_the_endpoint_is_unavailable(tmp_path: Path) -> None:
    backend = ReadBackend(NoEvents(), InMemorySnapshotStore(), FileSystemArtifactStore(tmp_path))
    response = TestClient(create_app(backend)).get(url())

    assert response.status_code == 503
    assert response.json()["error"] == "UNAVAILABLE"
