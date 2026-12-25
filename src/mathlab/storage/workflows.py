"""Versioned workflows in PostgreSQL (F-22.01).

``workflow_versions`` holds one row per (name, version). Rows are append-only: triggers reject
``UPDATE``, ``DELETE`` and ``TRUNCATE``, so a version a run references never changes. ``save``
creates the next version only if the content differs from the latest one; concurrent saves of
one name are serialized by an advisory lock. See ``mathlab.core.workflow``.
"""

from collections.abc import Mapping, Set
from typing import Protocol

from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, ConfigDict

from mathlab.core.workflow import Workflow, WorkflowRef, workflow_hash
from mathlab.core.workflow_validation import require_valid
from mathlab.storage.connection import connect
from mathlab.storage.migrations import migrate


class WorkflowVersion(BaseModel):
    """One stored version of a workflow."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ref: WorkflowRef
    workflow: Workflow
    created_at: AwareDatetime


class UnknownWorkflowError(LookupError):
    """The workflow or version does not exist."""


class WorkflowStore(Protocol):
    """Versioned workflows; implemented in PostgreSQL and in memory."""

    def save(self, name: str, workflow: Workflow, created_at: AwareDatetime) -> WorkflowVersion: ...

    def get(self, name: str, version: int) -> WorkflowVersion: ...

    def versions(self, name: str) -> list[WorkflowVersion]: ...

    def names(self) -> list[str]: ...

    def resolve(self, ref: WorkflowRef) -> WorkflowVersion: ...


class InMemoryWorkflowStore:
    """Workflow versions in memory, for tests and a server without a database (F-22.01)."""

    def __init__(self, tool_rights: Mapping[str, Set[str]]) -> None:
        self._tool_rights = tool_rights
        self._versions: dict[str, list[WorkflowVersion]] = {}

    def save(self, name: str, workflow: Workflow, created_at: AwareDatetime) -> WorkflowVersion:
        """Same contract as ``PostgresWorkflowStore.save``."""
        if not name:
            raise ValueError("workflow name must not be empty")
        require_valid(workflow, self._tool_rights)
        digest = workflow_hash(workflow)
        stored = self._versions.setdefault(name, [])
        if stored and stored[-1].ref.content_hash == digest:
            return stored[-1]
        version = WorkflowVersion(
            ref=WorkflowRef(name=name, version=len(stored) + 1, content_hash=digest),
            workflow=workflow,
            created_at=created_at,
        )
        stored.append(version)
        return version

    def get(self, name: str, version: int) -> WorkflowVersion:
        """The stored version.

        Raises:
            UnknownWorkflowError: If it does not exist.
        """
        stored = self._versions.get(name, [])
        if not 1 <= version <= len(stored):
            raise UnknownWorkflowError(f"workflow {name!r} has no version {version}")
        return stored[version - 1]

    def versions(self, name: str) -> list[WorkflowVersion]:
        """All versions of ``name``, oldest first."""
        return list(self._versions.get(name, []))

    def names(self) -> list[str]:
        """All workflow names, sorted."""
        return sorted(self._versions)

    def resolve(self, ref: WorkflowRef) -> WorkflowVersion:
        """The version ``ref`` names, e.g. one a run names.

        Raises:
            UnknownWorkflowError: If it does not exist or its content hash differs.
        """
        stored = self.get(ref.name, ref.version)
        if stored.ref != ref:
            raise UnknownWorkflowError(f"workflow {ref.name!r} v{ref.version} has another hash")
        return stored


class PostgresWorkflowStore:
    """Workflow versions in PostgreSQL."""

    def __init__(self, conninfo: str, tool_rights: Mapping[str, Set[str]]) -> None:
        self._conninfo = conninfo
        self._tool_rights = tool_rights

    def migrate(self) -> None:
        """Bring the whole database to the latest schema version; safe to run repeatedly."""
        migrate(self._conninfo)

    def save(self, name: str, workflow: Workflow, created_at: AwareDatetime) -> WorkflowVersion:
        """Store ``workflow`` as the next version of ``name``, unless it equals the latest.

        Raises:
            ValueError: If ``name`` is empty.
            InvalidWorkflowError: If the workflow violates a rule (F-22.03).
        """
        if not name:
            raise ValueError("workflow name must not be empty")
        require_valid(workflow, self._tool_rights)
        digest = workflow_hash(workflow)
        with connect(self._conninfo) as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtext('workflow:' || %s))", (name,))
            row = conn.execute(
                "SELECT version, content_hash, content, created_at FROM workflow_versions"
                " WHERE name = %s ORDER BY version DESC LIMIT 1",
                (name,),
            ).fetchone()
            if row is not None and row[1] == digest:
                return _version(name, row)
            version = 1 if row is None else row[0] + 1
            conn.execute(
                "INSERT INTO workflow_versions (name, version, content_hash, content, created_at)"
                " VALUES (%s, %s, %s, %s, %s)",
                (name, version, digest, Jsonb(workflow.model_dump(mode="json")), created_at),
            )
        return WorkflowVersion(
            ref=WorkflowRef(name=name, version=version, content_hash=digest),
            workflow=workflow,
            created_at=created_at,
        )

    def get(self, name: str, version: int) -> WorkflowVersion:
        """The stored version.

        Raises:
            UnknownWorkflowError: If it does not exist.
        """
        with connect(self._conninfo) as conn:
            row = conn.execute(
                "SELECT version, content_hash, content, created_at FROM workflow_versions"
                " WHERE name = %s AND version = %s",
                (name, version),
            ).fetchone()
        if row is None:
            raise UnknownWorkflowError(f"workflow {name!r} has no version {version}")
        return _version(name, row)

    def resolve(self, ref: WorkflowRef) -> WorkflowVersion:
        """The version ``ref`` names, e.g. one a run names.

        Raises:
            UnknownWorkflowError: If it does not exist or its content hash differs.
        """
        stored = self.get(ref.name, ref.version)
        if stored.ref != ref:
            raise UnknownWorkflowError(f"workflow {ref.name!r} v{ref.version} has another hash")
        return stored

    def versions(self, name: str) -> list[WorkflowVersion]:
        """All versions of ``name``, oldest first."""
        with connect(self._conninfo) as conn:
            rows = conn.execute(
                "SELECT version, content_hash, content, created_at FROM workflow_versions"
                " WHERE name = %s ORDER BY version",
                (name,),
            ).fetchall()
        return [_version(name, r) for r in rows]

    def names(self) -> list[str]:
        """All workflow names, sorted."""
        with connect(self._conninfo) as conn:
            rows = conn.execute(
                "SELECT DISTINCT name FROM workflow_versions ORDER BY name"
            ).fetchall()
        return [r[0] for r in rows]


def _version(name: str, row: tuple[object, ...]) -> WorkflowVersion:
    version, digest, content, created_at = row
    return WorkflowVersion.model_validate(
        {
            "ref": {"name": name, "version": version, "content_hash": digest},
            "workflow": content,
            "created_at": created_at,
        }
    )
