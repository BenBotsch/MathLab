"""Versioned database migrations (F-02.11).

The database tests need PostgreSQL and run when ``MATHLAB_TEST_DATABASE_URL`` is set, see
``tests/storage/test_events.py``. Each one creates its own databases on that server and drops them.
"""

import hashlib
import os
import re
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import UTC, datetime
from enum import Enum
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from mathlab.core.status import VerificationStatus
from mathlab.storage.events import EventDraft, PostgresEventStore
from mathlab.storage.knowledge import ObjectClass, Relation
from mathlab.storage.migrations import (
    MIGRATIONS,
    SchemaVersionError,
    apply_migrations,
    migrate,
    stored_version,
)

URL = os.environ.get("MATHLAB_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")

RELEASED = (
    "2f45cab865fbc4edc5688c76ace5e2fb4cf6ae5b28b5a8f1369393287b65be0e",
    "d9ec4db5d2c5ce35ff55b1f1a48c466f351440d4442ce8dec9764d22f65cc232",
    "7fa8a93444958be7d420e3d87acb94bb6af6cdb7e974b2d7d2528eb08f4fd6f1",
    "e8857f4799eaa8bc33cc30cef48a6b284430d4848aeb056629070199d2054d13",
    "0fec8107fb09250c3d9a9e7b61438d693cc494aa84a33835249b1f74be2c83ea",
    "d5a24fc8910e371fcb3c45fd64bc01663150e426acf8c1a18deeb7ad6070b34c",
    "3fcbfc3000b36d7e2a0e830e692db4417c9a5b28fff80948d0f137bd618aeb87",
    "9eeb366c85585e82c09baec8b5e3c0c2b7f32f0a669304979e1e37fee2dae3fd",
    "17fc6cb3c02539e742cba4e5b46ed575361e10d8a04b96e7bc5be0604b811e56",
)
"""SHA-256 of every step; a new step adds a line, existing lines never change."""

ADD_LABEL = "ALTER TABLE events ADD COLUMN label text NOT NULL DEFAULT 'none';"
NEXT = (*MIGRATIONS, ADD_LABEL)


@pytest.fixture
def new_database() -> Iterator[Callable[[], str]]:
    """Creates empty databases on the test server and drops them afterwards."""
    assert URL is not None
    server = URL
    with ExitStack() as cleanup:

        def create() -> str:
            name = f"migrations_{uuid4().hex}"
            with psycopg.connect(server, autocommit=True) as conn:
                conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
            cleanup.callback(drop, name)
            return make_conninfo(server, dbname=name)

        yield create


def drop(name: str) -> None:
    assert URL is not None
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


def version(url: str) -> int | None:
    with psycopg.connect(url) as conn:
        return stored_version(conn)


def catalogue(url: str) -> list[tuple[object, ...]]:
    """Columns, constraints, indexes and triggers of the database."""
    with psycopg.connect(url) as conn:
        return [
            row
            for query in (
                "SELECT table_name, column_name, data_type, is_nullable, column_default"
                " FROM information_schema.columns WHERE table_schema = 'public' ORDER BY 1, 2",
                "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid)"
                " FROM pg_constraint WHERE connamespace = 'public'::regnamespace ORDER BY 1, 2",
                "SELECT indexdef FROM pg_indexes WHERE schemaname = 'public' ORDER BY 1",
                "SELECT pg_get_triggerdef(oid) FROM pg_trigger WHERE NOT tgisinternal ORDER BY 1",
            )
            for row in conn.execute(query).fetchall()
        ]


def draft() -> EventDraft:
    return EventDraft(
        event_id=uuid4(),
        timestamp=datetime(2026, 12, 10, tzinfo=UTC),
        type="run.paused",
        schema_version=1,
        run_id=uuid4(),
        trace_id=uuid4(),
        payload={"reason": None},
    )


def test_released_steps_are_unchanged() -> None:
    assert tuple(hashlib.sha256(step.encode()).hexdigest() for step in MIGRATIONS) == RELEASED


@needs_db
def test_empty_database_gets_the_latest_version_once(new_database: Callable[[], str]) -> None:
    url = new_database()
    assert version(url) is None
    migrate(url)
    migrate(url)
    with psycopg.connect(url) as conn:
        applied = conn.execute("SELECT version FROM schema_migrations ORDER BY 1").fetchall()
    assert applied == [(n + 1,) for n in range(len(MIGRATIONS))]


@needs_db
def test_database_from_before_versioning_is_adopted_with_its_rows(
    new_database: Callable[[], str],
) -> None:
    """Such a server created its tables without a version and never the model registry."""
    url, fresh = new_database(), new_database()
    with psycopg.connect(url) as conn:
        conn.execute(MIGRATIONS[0].encode())
        conn.execute(
            "DROP TABLE model_adoptions, model_gate_decisions, model_registry_models CASCADE"
        )
        conn.execute("DROP FUNCTION model_registry_reject_mutation")
    store = PostgresEventStore(url)
    event = store.append(draft())

    migrate(url)
    migrate(fresh)
    assert version(url) == len(MIGRATIONS)
    assert catalogue(url) == catalogue(fresh)
    assert store.read(event.run_id) == [event]


@needs_db
def test_previous_version_is_migrated_and_keeps_its_rows(
    new_database: Callable[[], str],
) -> None:
    url = new_database()
    migrate(url)
    store = PostgresEventStore(url)
    event = store.append(draft())
    migrate(url, NEXT)
    assert version(url) == len(NEXT)
    assert store.read(event.run_id) == [event]
    with psycopg.connect(url) as conn:
        assert conn.execute("SELECT label FROM events").fetchall() == [("none",)]


@needs_db
def test_failed_step_leaves_the_previous_version(new_database: Callable[[], str]) -> None:
    url = new_database()
    migrate(url)
    before = catalogue(url)
    with pytest.raises(psycopg.errors.UndefinedTable):
        migrate(url, (*NEXT, "ALTER TABLE missing ADD COLUMN x int;"))
    assert version(url) == len(MIGRATIONS)
    assert catalogue(url) == before


@needs_db
def test_newer_database_is_refused(new_database: Callable[[], str]) -> None:
    url = new_database()
    migrate(url, NEXT)
    with pytest.raises(SchemaVersionError, match=f"schema version {len(NEXT)}"):
        migrate(url)
    assert version(url) == len(NEXT)


@needs_db
def test_concurrent_migrations_apply_each_step_once(new_database: Callable[[], str]) -> None:
    url = new_database()

    def run(_: int) -> None:
        with psycopg.connect(url) as conn:
            apply_migrations(conn, NEXT)  # the second ADD COLUMN would fail

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(run, range(8)))
    assert version(url) == len(NEXT)


@needs_db
@pytest.mark.parametrize(
    ("constraint", "values"),
    [
        ("knowledge_objects_object_class_check", ObjectClass),
        ("knowledge_objects_verification_status_check", VerificationStatus),
        ("knowledge_edges_relation_check", Relation),
        ("knowledge_edges_verification_status_check", VerificationStatus),
    ],
)
def test_checks_list_every_enum_value(
    new_database: Callable[[], str], constraint: str, values: type[Enum]
) -> None:
    """A new enum value needs a migration, otherwise the database rejects it."""
    url = new_database()
    migrate(url)
    with psycopg.connect(url) as conn:
        row = conn.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = %s", (constraint,)
        ).fetchone()
    assert row is not None
    assert set(re.findall(r"'(\w+)'::text", row[0])) == {value.value for value in values}
