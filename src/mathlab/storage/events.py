"""Append-only event store on PostgreSQL (ARCH §9.4, §17.2; UI §9.3, §17.2; F-02.03).

The server assigns ``sequence`` per run. ``append`` increments a counter row in
``event_sequences`` within the same transaction as the insert. The row lock serialises
concurrent writers of one run, and a failed append rolls back the counter as well, so
sequences stay gapless and unique. Writers of different runs do not block each other.

Triggers on ``events`` reject ``UPDATE``, ``DELETE`` and ``TRUNCATE`` at database level
(WORKFLOW invariant "append-only events"); corrections are new events.

Every payload is validated against its event type schema (F-02.02) and the inline size
limit (ADR-0006) before it is stored.

``append`` is idempotent per ``event_id`` (ARCH §18.4, UI §17.2; F-02.04): resubmitting an
identical draft returns the stored event and stores nothing. Reusing an ``event_id`` with
different content raises ``EventIdConflictError``. A rejected duplicate rolls its transaction
back, so it consumes no sequence number either.
"""

import os
from collections.abc import Mapping
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from mathlab.core.event import EVENT_TYPE_PATTERN, EventEnvelope
from mathlab.core.event_types import validate_payload
from mathlab.core.event_versions import current_version
from mathlab.core.primitives import JsonObject
from mathlab.storage.artifacts import DEFAULT_MAX_INLINE_BYTES, enforce_inline_limit
from mathlab.storage.connection import connect

DATABASE_URL_ENV = "MATHLAB_DATABASE_URL"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS event_sequences (
    run_id uuid PRIMARY KEY,
    last_sequence bigint NOT NULL CHECK (last_sequence >= 1)
);

CREATE TABLE IF NOT EXISTS events (
    event_id uuid PRIMARY KEY,
    run_id uuid NOT NULL,
    sequence bigint NOT NULL CHECK (sequence >= 1),
    type text NOT NULL,
    timestamp timestamptz NOT NULL,
    envelope jsonb NOT NULL,
    UNIQUE (run_id, sequence)
);

CREATE OR REPLACE FUNCTION events_reject_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'events are append-only: % is not allowed', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END;
$$;

CREATE OR REPLACE TRIGGER events_no_update_delete
    BEFORE UPDATE OR DELETE ON events
    FOR EACH ROW EXECUTE FUNCTION events_reject_mutation();

CREATE OR REPLACE TRIGGER events_no_truncate
    BEFORE TRUNCATE ON events
    FOR EACH STATEMENT EXECUTE FUNCTION events_reject_mutation();
"""

NEXT_SEQUENCE_SQL = """
INSERT INTO event_sequences (run_id, last_sequence) VALUES (%s, 1)
ON CONFLICT (run_id) DO UPDATE SET last_sequence = event_sequences.last_sequence + 1
RETURNING last_sequence
"""


class EventIdConflictError(Exception):
    """An ``event_id`` was resubmitted with content that differs from the stored event."""


class EventDraft(BaseModel):
    """An event as submitted by a writer; the store assigns ``sequence``."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    event_id: UUID
    timestamp: AwareDatetime
    type: str = Field(pattern=EVENT_TYPE_PATTERN)
    schema_version: int = Field(ge=1)
    run_id: UUID
    trace_id: UUID
    payload: JsonObject

    problem_id: UUID | None = None
    agent_id: str | None = Field(default=None, min_length=1)
    proof_node_id: UUID | None = None
    parent_event_id: UUID | None = None
    verification_artifact_id: UUID | None = None
    privacy_classification: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _current_schema_version(self) -> "EventDraft":
        # New events use the current payload version; older versions exist only in the store
        # and are migrated when read (F-02.09).
        expected = current_version(self.type)
        if self.schema_version != expected:
            raise ValueError(
                f"{self.type} must be written with schema_version {expected},"
                f" not {self.schema_version}"
            )
        return self


def database_url(env: Mapping[str, str] | None = None) -> str:
    """Connection string from ``MATHLAB_DATABASE_URL``.

    Raises:
        KeyError: If the variable is not set.
    """
    return (os.environ if env is None else env)[DATABASE_URL_ENV]


class PostgresEventStore:
    """Event store on one PostgreSQL database. Each call opens its own connection."""

    def __init__(self, conninfo: str, *, max_inline_bytes: int = DEFAULT_MAX_INLINE_BYTES):
        self._conninfo = conninfo
        self._max_inline_bytes = max_inline_bytes

    def migrate(self) -> None:
        """Create tables and triggers; safe to run repeatedly."""
        with connect(self._conninfo) as conn:
            conn.execute(SCHEMA_SQL)

    def append(self, draft: EventDraft) -> EventEnvelope:
        """Store ``draft`` with the next sequence number of its run.

        Raises:
            UnknownEventTypeError: If the type is not catalogued.
            pydantic.ValidationError: If the payload does not match its schema.
            InlineContentTooLargeError: If the payload exceeds the inline limit.
            EventIdConflictError: If ``event_id`` is stored with different content.
        """
        enforce_inline_limit(draft.payload, self._max_inline_bytes)
        try:
            return self._insert(draft)
        except psycopg.errors.UniqueViolation:
            existing = self.get(draft.event_id)
            if existing is None:  # pragma: no cover - the conflicting row cannot vanish
                raise
        if existing.model_dump(exclude={"sequence"}) != draft.model_dump():
            raise EventIdConflictError(
                f"event {draft.event_id} is already stored with different content"
            )
        return existing

    def get(self, event_id: UUID) -> EventEnvelope | None:
        """The stored event with ``event_id``, or ``None``."""
        with connect(self._conninfo) as conn:
            row = conn.execute(
                "SELECT envelope::text FROM events WHERE event_id = %s", (event_id,)
            ).fetchone()
        return None if row is None else EventEnvelope.model_validate_json(row[0])

    def _insert(self, draft: EventDraft) -> EventEnvelope:
        with connect(self._conninfo) as conn, conn.transaction():
            row = conn.execute(NEXT_SEQUENCE_SQL, (draft.run_id,)).fetchone()
            assert row is not None
            event = EventEnvelope(**dict(draft), sequence=row[0])
            validate_payload(event)
            conn.execute(
                "INSERT INTO events (event_id, run_id, sequence, type, timestamp, envelope)"
                " VALUES (%s, %s, %s, %s, %s, %s)",
                (
                    event.event_id,
                    event.run_id,
                    event.sequence,
                    event.type,
                    event.timestamp,
                    Jsonb(event.model_dump(mode="json")),
                ),
            )
        return event

    def read(self, run_id: UUID, after_sequence: int = 0) -> list[EventEnvelope]:
        """All events of ``run_id`` with ``sequence > after_sequence``, in order."""
        with connect(self._conninfo) as conn:
            rows = conn.execute(
                "SELECT envelope::text FROM events WHERE run_id = %s AND sequence > %s"
                " ORDER BY sequence",
                (run_id, after_sequence),
            ).fetchall()
        return [EventEnvelope.model_validate_json(text) for (text,) in rows]

    def run_ids(self) -> list[UUID]:
        """Every run with at least one stored event, ordered by ``run_id``."""
        with connect(self._conninfo) as conn:
            rows = conn.execute("SELECT run_id FROM event_sequences ORDER BY run_id").fetchall()
        return [run_id for (run_id,) in rows]


__all__ = [
    "DATABASE_URL_ENV",
    "SCHEMA_SQL",
    "EventDraft",
    "EventIdConflictError",
    "PostgresEventStore",
    "database_url",
]
