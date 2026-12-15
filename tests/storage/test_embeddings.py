"""Vectors of knowledge objects in pgvector (F-10.19); see ``tests/storage/test_events.py``."""

import os
from datetime import UTC, datetime
from uuid import UUID, uuid4

import psycopg
import pytest

from mathlab.storage.embeddings import PostgresEmbeddingStore, TextKind
from mathlab.storage.knowledge import PostgresKnowledgeStore
from mathlab.storage.migrations import migrate
from mathlab.testing.knowledge import knowledge_object

URL = os.environ.get("MATHLAB_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")

NOW = datetime(2026, 12, 15, tzinfo=UTC)
FORMAL, NATURAL = TextKind.FORMAL, TextKind.NATURAL_LANGUAGE


@pytest.fixture
def model() -> str:
    return f"embedder:latest@{uuid4().hex[:12]}"


def objects(count: int) -> list[UUID]:
    assert URL is not None
    migrate(URL)
    store = PostgresKnowledgeStore(URL)
    return [store.add(knowledge_object(created_at=NOW)).object_id for _ in range(count)]


def test_nearest_orders_objects_by_their_closest_text(model: str) -> None:
    assert URL is not None
    a, b, c = objects(3)
    store = PostgresEmbeddingStore(URL)
    store.put(
        model,
        [
            (a, FORMAL, "a1", (0.0, 1.0)),
            (a, NATURAL, "a2", (1.0, 0.05)),
            (b, FORMAL, "b1", (1.0, 0.5)),
            (c, FORMAL, "c1", (-1.0, 0.0)),
        ],
    )
    assert store.nearest(model, (2.0, 0.0), 10) == [a, b, c]
    assert store.nearest(model, (2.0, 0.0), 1) == [a]


def test_put_replaces_and_models_stay_apart(model: str) -> None:
    assert URL is not None
    (a,) = objects(1)
    store = PostgresEmbeddingStore(URL)
    store.put(model, [(a, FORMAL, "old", (1.0, 0.0))])
    store.put(model, [(a, FORMAL, "new", (0.0, 1.0))])
    store.put(model + "x", [(a, FORMAL, "other", (1.0, 2.0, 3.0))])  # other dimensions
    assert store.hashes(model) == {(a, FORMAL): "new"}
    assert store.nearest(model, (0.0, 1.0), 5) == [a]
    assert store.nearest("unknown", (0.0, 1.0), 5) == []


def test_vector_needs_a_stored_object(model: str) -> None:
    assert URL is not None
    migrate(URL)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        PostgresEmbeddingStore(URL).put(model, [(uuid4(), FORMAL, "x", (1.0,))])
