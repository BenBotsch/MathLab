"""Object classes and storage schema of the knowledge graph (ARCH §11.1, §17.2, §18.4; F-10.01).

The knowledge graph is a projection in PostgreSQL, not a separate graph database (ARCH §17.2).
A graph database is introduced only through an ADR with a performance measurement. This module
holds the nodes, one row per object in ``knowledge_objects``. Typed relations follow in F-10.02.

An object reuses the ID of the domain entity it describes, so a lemma is found under the same ID
in the proof graph and in the knowledge graph (F-10.03). Every entry carries ``source_id``,
``proof_artifact_id`` and ``verification_status`` (ARCH §18.4). ``VERIFIED`` requires a proof
artifact, both in the model and as a database constraint (invariant "no VERIFIED without proof").

Objects are immutable. Adding an identical object again is a no-op, adding different content
under an existing ID raises ``KnowledgeObjectConflictError``. A changed object is a new object.
"""

from enum import Enum
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from mathlab.core.primitives import JsonObject
from mathlab.core.status import VerificationStatus


class ObjectClass(Enum):
    """The 15 object classes of ARCH §11.1; they include the node types of UI §6.1."""

    PROBLEM = "Problem"
    FORMAL_STATEMENT = "FormalStatement"
    DEFINITION = "Definition"
    THEOREM = "Theorem"
    LEMMA = "Lemma"
    EQUATION = "Equation"
    EXPRESSION = "Expression"
    PROOF = "Proof"
    PROOF_METHOD = "ProofMethod"
    CONCEPT = "Concept"
    COUNTEREXAMPLE = "Counterexample"
    EXPERIMENT = "Experiment"
    MODEL = "Model"
    PUBLICATION = "Publication"
    AGENT_RUN = "AgentRun"


_CLASS_VALUES = ", ".join(f"'{c.value}'" for c in ObjectClass)
_STATUS_VALUES = ", ".join(f"'{s.value}'" for s in VerificationStatus)

SCHEMA_SQL = f"""
CREATE TABLE IF NOT EXISTS knowledge_objects (
    object_id uuid PRIMARY KEY,
    object_class text NOT NULL CHECK (object_class IN ({_CLASS_VALUES})),
    name text NOT NULL CHECK (name <> ''),
    content jsonb NOT NULL,
    source_id uuid NOT NULL,
    proof_artifact_id uuid,
    verification_status text NOT NULL CHECK (verification_status IN ({_STATUS_VALUES})),
    created_at timestamptz NOT NULL,
    CONSTRAINT knowledge_objects_verified_needs_proof
        CHECK (verification_status <> 'VERIFIED' OR proof_artifact_id IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS knowledge_objects_class_idx ON knowledge_objects (object_class);
"""


class KnowledgeObjectConflictError(Exception):
    """An ``object_id`` was added again with content that differs from the stored object."""


class KnowledgeObject(BaseModel):
    """One node of the knowledge graph."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    object_id: UUID
    object_class: ObjectClass
    name: str = Field(min_length=1)
    content: JsonObject = Field(default_factory=dict)
    source_id: UUID
    proof_artifact_id: UUID | None
    verification_status: VerificationStatus
    created_at: AwareDatetime

    @model_validator(mode="after")
    def _verified_needs_proof(self) -> "KnowledgeObject":
        if self.verification_status is VerificationStatus.VERIFIED and (
            self.proof_artifact_id is None
        ):
            raise ValueError("a VERIFIED knowledge object needs a proof_artifact_id")
        return self


_COLUMNS = (
    "object_id, object_class, name, content, source_id, proof_artifact_id,"
    " verification_status, created_at"
)


class PostgresKnowledgeStore:
    """Knowledge objects on one PostgreSQL database. Each call opens its own connection."""

    def __init__(self, conninfo: str) -> None:
        self._conninfo = conninfo

    def migrate(self) -> None:
        """Create the table and index; safe to run repeatedly."""
        with psycopg.connect(self._conninfo) as conn:
            conn.execute(SCHEMA_SQL)

    def add(self, obj: KnowledgeObject) -> KnowledgeObject:
        """Store ``obj``; returns the stored object.

        Raises:
            KnowledgeObjectConflictError: If ``object_id`` is stored with different content.
        """
        with psycopg.connect(self._conninfo) as conn:
            inserted = conn.execute(
                f"INSERT INTO knowledge_objects ({_COLUMNS})"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (object_id) DO NOTHING",
                (
                    obj.object_id,
                    obj.object_class.value,
                    obj.name,
                    Jsonb(obj.content),
                    obj.source_id,
                    obj.proof_artifact_id,
                    obj.verification_status.value,
                    obj.created_at,
                ),
            ).rowcount
        if inserted:
            return obj
        existing = self.get(obj.object_id)
        if existing != obj:
            raise KnowledgeObjectConflictError(
                f"knowledge object {obj.object_id} is already stored with different content"
            )
        return obj

    def get(self, object_id: UUID) -> KnowledgeObject | None:
        """The stored object with ``object_id``, or ``None``."""
        with psycopg.connect(self._conninfo) as conn:
            row = conn.execute(
                f"SELECT {_COLUMNS} FROM knowledge_objects WHERE object_id = %s", (object_id,)
            ).fetchone()
        return None if row is None else _from_row(row)

    def by_class(self, object_class: ObjectClass) -> list[KnowledgeObject]:
        """All objects of ``object_class``, ordered by ``created_at`` and ``object_id``."""
        with psycopg.connect(self._conninfo) as conn:
            rows = conn.execute(
                f"SELECT {_COLUMNS} FROM knowledge_objects WHERE object_class = %s"
                " ORDER BY created_at, object_id",
                (object_class.value,),
            ).fetchall()
        return [_from_row(row) for row in rows]


def _from_row(row: tuple[object, ...]) -> KnowledgeObject:
    names = [c.strip() for c in _COLUMNS.split(",")]
    values = dict(zip(names, row, strict=True))
    return KnowledgeObject.model_validate(
        {
            **values,
            "object_class": ObjectClass(values["object_class"]),
            "verification_status": VerificationStatus(values["verification_status"]),
        }
    )


__all__ = [
    "SCHEMA_SQL",
    "KnowledgeObject",
    "KnowledgeObjectConflictError",
    "ObjectClass",
    "PostgresKnowledgeStore",
]
