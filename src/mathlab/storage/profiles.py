"""Versioned agent and model profiles in PostgreSQL (F-07.15).

``profile_versions`` holds one row per (name, version). Rows are append-only: triggers reject
``UPDATE``, ``DELETE`` and ``TRUNCATE``, so a version a run references never changes. ``save``
creates the next version only if the content differs from the latest one; concurrent saves of
one name are serialized by an advisory lock. See ``mathlab.core.profile``.
"""

from typing import Protocol

import psycopg
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, ConfigDict

from mathlab.core.profile import AgentProfile, ProfileRef, profile_hash

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS profile_versions (
    name text NOT NULL CHECK (name <> ''),
    version integer NOT NULL CHECK (version >= 1),
    content_hash text NOT NULL,
    content jsonb NOT NULL,
    created_at timestamptz NOT NULL,
    PRIMARY KEY (name, version)
);
CREATE OR REPLACE FUNCTION profile_versions_reject_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'profile versions are append-only: % is not allowed', TG_OP;
END;
$$;
CREATE OR REPLACE TRIGGER profile_versions_no_update_delete
    BEFORE UPDATE OR DELETE ON profile_versions
    FOR EACH ROW EXECUTE FUNCTION profile_versions_reject_mutation();
CREATE OR REPLACE TRIGGER profile_versions_no_truncate
    BEFORE TRUNCATE ON profile_versions
    FOR EACH STATEMENT EXECUTE FUNCTION profile_versions_reject_mutation();
"""


class ProfileVersion(BaseModel):
    """One stored version of a profile."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ref: ProfileRef
    profile: AgentProfile
    created_at: AwareDatetime


class UnknownProfileError(LookupError):
    """The profile or version does not exist."""


class ProfileStore(Protocol):
    """Versioned profiles; implemented in PostgreSQL and in memory."""

    def save(
        self, name: str, profile: AgentProfile, created_at: AwareDatetime
    ) -> ProfileVersion: ...

    def get(self, name: str, version: int) -> ProfileVersion: ...

    def versions(self, name: str) -> list[ProfileVersion]: ...

    def names(self) -> list[str]: ...


class InMemoryProfileStore:
    """Profile versions in memory, for tests and a server without a database (F-15.12)."""

    def __init__(self) -> None:
        self._versions: dict[str, list[ProfileVersion]] = {}

    def save(self, name: str, profile: AgentProfile, created_at: AwareDatetime) -> ProfileVersion:
        """Same contract as ``PostgresProfileStore.save``."""
        if not name:
            raise ValueError("profile name must not be empty")
        digest = profile_hash(profile)
        stored = self._versions.setdefault(name, [])
        if stored and stored[-1].ref.content_hash == digest:
            return stored[-1]
        version = ProfileVersion(
            ref=ProfileRef(name=name, version=len(stored) + 1, content_hash=digest),
            profile=profile,
            created_at=created_at,
        )
        stored.append(version)
        return version

    def get(self, name: str, version: int) -> ProfileVersion:
        """The stored version.

        Raises:
            UnknownProfileError: If it does not exist.
        """
        stored = self._versions.get(name, [])
        if not 1 <= version <= len(stored):
            raise UnknownProfileError(f"profile {name!r} has no version {version}")
        return stored[version - 1]

    def versions(self, name: str) -> list[ProfileVersion]:
        """All versions of ``name``, oldest first."""
        return list(self._versions.get(name, []))

    def names(self) -> list[str]:
        """All profile names, sorted."""
        return sorted(self._versions)


class PostgresProfileStore:
    """Profile versions in PostgreSQL."""

    def __init__(self, conninfo: str) -> None:
        self._conninfo = conninfo

    def migrate(self) -> None:
        """Create the table and triggers; safe to run repeatedly."""
        with psycopg.connect(self._conninfo) as conn:
            conn.execute(SCHEMA_SQL)

    def save(self, name: str, profile: AgentProfile, created_at: AwareDatetime) -> ProfileVersion:
        """Store ``profile`` as the next version of ``name``, unless it equals the latest.

        Raises:
            ValueError: If ``name`` is empty.
        """
        if not name:
            raise ValueError("profile name must not be empty")
        digest = profile_hash(profile)
        with psycopg.connect(self._conninfo) as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtext('profile:' || %s))", (name,))
            row = conn.execute(
                "SELECT version, content_hash, content, created_at FROM profile_versions"
                " WHERE name = %s ORDER BY version DESC LIMIT 1",
                (name,),
            ).fetchone()
            if row is not None and row[1] == digest:
                return _version(name, row)
            version = 1 if row is None else row[0] + 1
            conn.execute(
                "INSERT INTO profile_versions (name, version, content_hash, content, created_at)"
                " VALUES (%s, %s, %s, %s, %s)",
                (name, version, digest, Jsonb(profile.model_dump(mode="json")), created_at),
            )
        return ProfileVersion(
            ref=ProfileRef(name=name, version=version, content_hash=digest),
            profile=profile,
            created_at=created_at,
        )

    def get(self, name: str, version: int) -> ProfileVersion:
        """The stored version.

        Raises:
            UnknownProfileError: If it does not exist.
        """
        with psycopg.connect(self._conninfo) as conn:
            row = conn.execute(
                "SELECT version, content_hash, content, created_at FROM profile_versions"
                " WHERE name = %s AND version = %s",
                (name, version),
            ).fetchone()
        if row is None:
            raise UnknownProfileError(f"profile {name!r} has no version {version}")
        return _version(name, row)

    def resolve(self, ref: ProfileRef) -> ProfileVersion:
        """The version ``ref`` names, e.g. from a run's ``run.created``.

        Raises:
            UnknownProfileError: If it does not exist or its content hash differs.
        """
        stored = self.get(ref.name, ref.version)
        if stored.ref != ref:
            raise UnknownProfileError(f"profile {ref.name!r} v{ref.version} has another hash")
        return stored

    def versions(self, name: str) -> list[ProfileVersion]:
        """All versions of ``name``, oldest first."""
        with psycopg.connect(self._conninfo) as conn:
            rows = conn.execute(
                "SELECT version, content_hash, content, created_at FROM profile_versions"
                " WHERE name = %s ORDER BY version",
                (name,),
            ).fetchall()
        return [_version(name, r) for r in rows]

    def names(self) -> list[str]:
        """All profile names, sorted."""
        with psycopg.connect(self._conninfo) as conn:
            rows = conn.execute(
                "SELECT DISTINCT name FROM profile_versions ORDER BY name"
            ).fetchall()
        return [r[0] for r in rows]


def _version(name: str, row: tuple[object, ...]) -> ProfileVersion:
    version, digest, content, created_at = row
    return ProfileVersion.model_validate(
        {
            "ref": {"name": name, "version": version, "content_hash": digest},
            "profile": content,
            "created_at": created_at,
        }
    )
