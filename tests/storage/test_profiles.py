"""Versioned agent and model profiles (F-07.15).

The database tests need PostgreSQL and run when ``MATHLAB_TEST_DATABASE_URL`` is set.
"""

import os
from datetime import UTC, datetime
from uuid import uuid4

import psycopg
import pytest

from mathlab.core.profile import AgentProfile, ProfileRef, profile_hash
from mathlab.core.run import RunBudget
from mathlab.storage.profiles import PostgresProfileStore, UnknownProfileError

URL = os.environ.get("MATHLAB_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")
NOW = datetime(2026, 12, 5, tzinfo=UTC)
PROFILE = AgentProfile(
    provider="ollama",
    model="qwen",
    model_version="2.5",
    parameters={"temperature": 0.2},
    prompt_version="tactic-v3",
    methods=("induction",),
    budget=RunBudget(max_model_calls=8, max_runtime_seconds=60),
    permissions=("lean.check",),
)


def test_profile_hash_covers_the_content() -> None:
    assert profile_hash(PROFILE) == profile_hash(PROFILE.model_copy())
    changed = PROFILE.model_copy(update={"parameters": {"temperature": 0.7}})
    assert profile_hash(changed) != profile_hash(PROFILE)
    assert profile_hash(PROFILE).startswith("sha256:")


@pytest.fixture
def store() -> PostgresProfileStore:
    assert URL is not None
    profiles = PostgresProfileStore(URL)
    profiles.migrate()
    profiles.migrate()
    return profiles


@needs_db
def test_a_change_creates_a_new_version_and_old_ones_stay(store: PostgresProfileStore) -> None:
    name = f"p-{uuid4()}"
    v1 = store.save(name, PROFILE, NOW)
    assert v1.ref.version == 1
    assert store.save(name, PROFILE, NOW) == v1  # identical content: no new version

    changed = PROFILE.model_copy(update={"prompt_version": "tactic-v4"})
    v2 = store.save(name, changed, NOW)
    assert v2.ref.version == 2 and v2.ref.content_hash != v1.ref.content_hash
    assert store.resolve(v1.ref).profile == PROFILE
    assert store.resolve(v2.ref).profile == changed
    assert [v.ref.version for v in store.versions(name)] == [1, 2]
    # Going back to the old content is a new version, not a rewrite of history.
    assert store.save(name, PROFILE, NOW).ref.version == 3


@needs_db
def test_unknown_or_mismatching_references_fail(store: PostgresProfileStore) -> None:
    name = f"p-{uuid4()}"
    with pytest.raises(UnknownProfileError):
        store.get(name, 1)
    v1 = store.save(name, PROFILE, NOW)
    forged = ProfileRef(name=name, version=1, content_hash="sha256:" + "0" * 64)
    assert forged != v1.ref
    with pytest.raises(UnknownProfileError, match="another hash"):
        store.resolve(forged)
    with pytest.raises(ValueError, match="empty"):
        store.save("", PROFILE, NOW)


@needs_db
def test_versions_are_append_only(store: PostgresProfileStore) -> None:
    assert URL is not None
    name = f"p-{uuid4()}"
    store.save(name, PROFILE, NOW)
    for sql in (
        "UPDATE profile_versions SET content_hash = 'x' WHERE name = %s",
        "DELETE FROM profile_versions WHERE name = %s",
    ):
        with psycopg.connect(URL) as conn, pytest.raises(psycopg.errors.RaiseException):
            conn.execute(sql, (name,))
