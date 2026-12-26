"""Versioned workflows in PostgreSQL (F-22.01).

``workflow_versions`` holds one row per (name, version). Rows are append-only: triggers reject
``UPDATE``, ``DELETE`` and ``TRUNCATE``, so a version a run references never changes. ``save``
creates the next version only if the content differs from the latest one; concurrent saves of
one name are serialized by an advisory lock. See ``mathlab.core.workflow``.

The standard of a name is set through a stored golden comparison only (F-22.05):
``set_standard`` takes the comparison, not the version. ``workflow_comparisons`` and
``workflow_standards`` are append-only too; the latest standard row of a name counts.
"""

from collections.abc import Mapping, Set
from typing import Protocol
from uuid import UUID

from psycopg import Connection
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, ConfigDict

from mathlab.core.workflow import Workflow, WorkflowRef, workflow_hash
from mathlab.core.workflow_comparison import WorkflowComparison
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


class PromotionRefusedError(Exception):
    """The comparison does not allow its candidate to become the standard."""


def _require_promotable(comparison: WorkflowComparison, standard: WorkflowRef | None) -> None:
    refusal = comparison.refusal()
    if refusal is None and comparison.baseline != standard:
        refusal = "the standard changed after the comparison"
    if refusal is not None:
        raise PromotionRefusedError(refusal)


class WorkflowStore(Protocol):
    """Versioned workflows; implemented in PostgreSQL and in memory."""

    def save(self, name: str, workflow: Workflow, created_at: AwareDatetime) -> WorkflowVersion: ...

    def get(self, name: str, version: int) -> WorkflowVersion: ...

    def versions(self, name: str) -> list[WorkflowVersion]: ...

    def names(self) -> list[str]: ...

    def resolve(self, ref: WorkflowRef) -> WorkflowVersion: ...

    def record_comparison(self, comparison: WorkflowComparison) -> None: ...

    def comparisons(self, name: str) -> list[WorkflowComparison]: ...

    def standard(self, name: str) -> WorkflowVersion | None: ...

    def set_standard(
        self, comparison_id: UUID, set_at: AwareDatetime, set_by: str | None
    ) -> WorkflowVersion: ...


class InMemoryWorkflowStore:
    """Workflow versions in memory, for tests and a server without a database (F-22.01)."""

    def __init__(self, tool_rights: Mapping[str, Set[str]]) -> None:
        self._tool_rights = tool_rights
        self._versions: dict[str, list[WorkflowVersion]] = {}
        self._comparisons: dict[UUID, WorkflowComparison] = {}
        self._standards: dict[str, WorkflowVersion] = {}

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

    def record_comparison(self, comparison: WorkflowComparison) -> None:
        """Same contract as ``PostgresWorkflowStore.record_comparison``."""
        self.resolve(comparison.candidate)
        if comparison.id in self._comparisons:
            raise ValueError(f"comparison {comparison.id} is already recorded")
        self._comparisons[comparison.id] = comparison

    def comparisons(self, name: str) -> list[WorkflowComparison]:
        """All comparisons of ``name``, oldest first."""
        return [c for c in self._comparisons.values() if c.candidate.name == name]

    def standard(self, name: str) -> WorkflowVersion | None:
        """The standard version of ``name``; ``None`` if none was ever set."""
        return self._standards.get(name)

    def set_standard(
        self, comparison_id: UUID, set_at: AwareDatetime, set_by: str | None
    ) -> WorkflowVersion:
        """Same contract as ``PostgresWorkflowStore.set_standard``."""
        comparison = self._comparisons.get(comparison_id)
        if comparison is None:
            raise PromotionRefusedError("no golden comparison with this id is recorded")
        name = comparison.candidate.name
        current = self._standards.get(name)
        _require_promotable(comparison, None if current is None else current.ref)
        self._standards[name] = self.resolve(comparison.candidate)
        return self._standards[name]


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

    def record_comparison(self, comparison: WorkflowComparison) -> None:
        """Store a golden comparison of a stored version.

        Raises:
            UnknownWorkflowError: If the candidate does not exist or its hash differs.
        """
        self.resolve(comparison.candidate)
        with connect(self._conninfo) as conn:
            conn.execute(
                "INSERT INTO workflow_comparisons (id, name, version, content, created_at)"
                " VALUES (%s, %s, %s, %s, %s)",
                (
                    comparison.id,
                    comparison.candidate.name,
                    comparison.candidate.version,
                    Jsonb(comparison.model_dump(mode="json")),
                    comparison.created_at,
                ),
            )

    def comparisons(self, name: str) -> list[WorkflowComparison]:
        """All comparisons of ``name``, oldest first."""
        with connect(self._conninfo) as conn:
            rows = conn.execute(
                "SELECT content FROM workflow_comparisons WHERE name = %s ORDER BY created_at, id",
                (name,),
            ).fetchall()
        return [WorkflowComparison.model_validate(r[0]) for r in rows]

    def standard(self, name: str) -> WorkflowVersion | None:
        """The standard version of ``name``; ``None`` if none was ever set."""
        with connect(self._conninfo) as conn:
            version = _standard_number(conn, name)
        return None if version is None else self.get(name, version)

    def set_standard(
        self, comparison_id: UUID, set_at: AwareDatetime, set_by: str | None
    ) -> WorkflowVersion:
        """Make the candidate of a recorded comparison the standard of its name.

        Raises:
            PromotionRefusedError: If there is no such comparison, it refuses the candidate or
                the standard is no longer its baseline.
        """
        with connect(self._conninfo) as conn:
            row = conn.execute(
                "SELECT content FROM workflow_comparisons WHERE id = %s", (comparison_id,)
            ).fetchone()
            if row is None:
                raise PromotionRefusedError("no golden comparison with this id is recorded")
            comparison = WorkflowComparison.model_validate(row[0])
            name, version = comparison.candidate.name, comparison.candidate.version
            conn.execute("SELECT pg_advisory_xact_lock(hashtext('workflow:' || %s))", (name,))
            current = _standard_number(conn, name)
            _require_promotable(
                comparison, None if current is None else self.get(name, current).ref
            )
            conn.execute(
                "INSERT INTO workflow_standards (name, version, comparison_id, set_at, set_by)"
                " VALUES (%s, %s, %s, %s, %s)",
                (name, version, comparison_id, set_at, set_by),
            )
        return self.get(name, version)


def _standard_number(conn: Connection, name: str) -> int | None:
    row = conn.execute(
        "SELECT version FROM workflow_standards WHERE name = %s ORDER BY sequence DESC LIMIT 1",
        (name,),
    ).fetchone()
    return None if row is None else row[0]


def _version(name: str, row: tuple[object, ...]) -> WorkflowVersion:
    version, digest, content, created_at = row
    return WorkflowVersion.model_validate(
        {
            "ref": {"name": name, "version": version, "content_hash": digest},
            "workflow": content,
            "created_at": created_at,
        }
    )
