"""Versioned workflows (F-22.01).

The database tests need PostgreSQL and run when ``MATHLAB_TEST_DATABASE_URL`` is set.
"""

import os
from datetime import UTC, datetime
from uuid import uuid4

import psycopg
import pytest

from mathlab.core.workflow import Workflow, WorkflowRef
from mathlab.core.workflow_validation import InvalidWorkflowError
from mathlab.permissions import tool_rights
from mathlab.storage.workflows import (
    InMemoryWorkflowStore,
    PostgresWorkflowStore,
    UnknownWorkflowError,
    WorkflowStore,
)
from mathlab.workflows import standard_workflows

URL = os.environ.get("MATHLAB_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")
NOW = datetime(2026, 12, 25, tzinfo=UTC)
WORKFLOW: Workflow = standard_workflows()["verification"]


@pytest.fixture(params=["memory", pytest.param("postgres", marks=needs_db)])
def store(request: pytest.FixtureRequest) -> WorkflowStore:
    if request.param == "memory":
        return InMemoryWorkflowStore(tool_rights())
    assert URL is not None
    workflows = PostgresWorkflowStore(URL, tool_rights())
    workflows.migrate()
    workflows.migrate()
    return workflows


def test_a_change_creates_a_new_version_and_old_ones_stay(store: WorkflowStore) -> None:
    name = f"w-{uuid4()}"
    v1 = store.save(name, WORKFLOW, NOW)
    assert v1.ref.version == 1
    assert store.save(name, WORKFLOW, NOW) == v1  # identical content: no new version

    changed = WORKFLOW.model_copy(update={"description": "changed"})
    v2 = store.save(name, changed, NOW)
    assert v2.ref.version == 2 and v2.ref.content_hash != v1.ref.content_hash
    assert store.resolve(v1.ref).workflow == WORKFLOW
    assert store.resolve(v2.ref).workflow == changed
    assert [v.ref.version for v in store.versions(name)] == [1, 2]
    assert name in store.names()
    # Going back to the old content is a new version, not a rewrite of history.
    assert store.save(name, WORKFLOW, NOW).ref.version == 3


def test_unknown_or_mismatching_references_fail(store: WorkflowStore) -> None:
    name = f"w-{uuid4()}"
    with pytest.raises(UnknownWorkflowError):
        store.get(name, 1)
    store.save(name, WORKFLOW, NOW)
    forged = WorkflowRef(name=name, version=1, content_hash="sha256:" + "0" * 64)
    with pytest.raises(UnknownWorkflowError, match="another hash"):
        store.resolve(forged)
    with pytest.raises(ValueError, match="empty"):
        store.save("", WORKFLOW, NOW)


def test_an_invalid_workflow_is_not_stored(store: WorkflowStore) -> None:
    name = f"w-{uuid4()}"
    with pytest.raises(InvalidWorkflowError, match="has no budget"):
        store.save(name, WORKFLOW.model_copy(update={"budget": None}), NOW)
    assert store.versions(name) == []


@needs_db
def test_versions_are_append_only() -> None:
    assert URL is not None
    workflows = PostgresWorkflowStore(URL, tool_rights())
    workflows.migrate()
    name = f"w-{uuid4()}"
    workflows.save(name, WORKFLOW, NOW)
    for sql in (
        "UPDATE workflow_versions SET content_hash = content_hash WHERE name = %s",
        "DELETE FROM workflow_versions WHERE name = %s",
        "TRUNCATE workflow_versions",
    ):
        with psycopg.connect(URL) as conn, pytest.raises(psycopg.errors.RaiseException):
            conn.execute(sql, (name,) if "%s" in sql else None)
