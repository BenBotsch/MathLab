"""Embeddings of knowledge objects in pgvector (ARCH §17.2, ADR-0012; F-10.19).

One row holds the vector of one text of one object under one model. The model id includes the
digest of the weights, so vectors of different models or versions are never compared. Embeddings
are derived data: they are replaced when their text changes and can be rebuilt at any time, they
prove nothing and change no status.

``nearest`` scans all vectors of the model exactly, without an approximate index. The knowledge
graph is small enough for that, and the result stays deterministic.
"""

from collections.abc import Sequence
from enum import Enum
from uuid import UUID

from mathlab.storage.connection import connect


class TextKind(Enum):
    """The texts of ARCH §11.3 step 2 that an object can be embedded by."""

    FORMAL = "FORMAL"
    """The normalized formal statement."""
    NATURAL_LANGUAGE = "NATURAL_LANGUAGE"
    LATEX = "LATEX"


class PostgresEmbeddingStore:
    """Vectors of knowledge objects; the schema comes from ``migrate``."""

    def __init__(self, conninfo: str) -> None:
        self._conninfo = conninfo

    def hashes(self, model: str) -> dict[tuple[UUID, TextKind], str]:
        """Hash of the embedded text per object and kind, for ``model``."""
        with connect(self._conninfo) as conn:
            rows = conn.execute(
                "SELECT object_id, kind, text_hash FROM knowledge_embeddings WHERE model = %s",
                (model,),
            ).fetchall()
        return {(row[0], TextKind(row[1])): row[2] for row in rows}

    def put(self, model: str, rows: Sequence[tuple[UUID, TextKind, str, Sequence[float]]]) -> None:
        """Store ``(object_id, kind, text_hash, vector)`` rows, replacing older vectors."""
        with connect(self._conninfo) as conn, conn.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO knowledge_embeddings (object_id, kind, model, text_hash, embedding)"
                " VALUES (%s, %s, %s, %s, %s::public.vector)"
                " ON CONFLICT (object_id, kind, model) DO UPDATE"
                " SET text_hash = excluded.text_hash, embedding = excluded.embedding",
                [(oid, kind.value, model, sha, _literal(vec)) for oid, kind, sha, vec in rows],
            )

    def nearest(self, model: str, vector: Sequence[float], limit: int) -> list[UUID]:
        """Up to ``limit`` objects by cosine distance of their closest text, nearest first."""
        with connect(self._conninfo) as conn:
            rows = conn.execute(
                "SELECT object_id FROM knowledge_embeddings WHERE model = %s GROUP BY object_id"
                " ORDER BY min(embedding OPERATOR(public.<=>) %s::public.vector), object_id"
                " LIMIT %s",
                (model, _literal(vector), limit),
            ).fetchall()
        return [row[0] for row in rows]


def _literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(map(repr, vector)) + "]"


__all__ = ["PostgresEmbeddingStore", "TextKind"]
