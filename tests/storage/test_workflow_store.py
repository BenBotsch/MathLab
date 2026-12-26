"""Versioned workflows (F-22.01).

The database tests need PostgreSQL and run when ``MATHLAB_TEST_DATABASE_URL`` is set.
"""

import os
from datetime import UTC, datetime
from uuid import uuid4

import psycopg
import pytest

from mathlab.core.workflow import Workflow, WorkflowRef
from mathlab.core.workflow_comparison import CaseResult, WorkflowComparison
from mathlab.core.workflow_validation import InvalidWorkflowError
from mathlab.permissions import tool_rights
from mathlab.storage.workflows import (
    InMemoryWorkflowStore,
    PostgresWorkflowStore,
    PromotionRefusedError,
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
        "TRUNCATE workflow_versions CASCADE",
    ):
        with psycopg.connect(URL) as conn, pytest.raises(psycopg.errors.RaiseException):
            conn.execute(sql, (name,) if "%s" in sql else None)


def comparison(
    candidate: WorkflowRef, baseline: WorkflowRef | None = None, *, passed: bool = True
) -> WorkflowComparison:
    return WorkflowComparison(
        id=uuid4(),
        created_at=NOW,
        candidate=candidate,
        baseline=baseline,
        suite_hash="sha256:" + "0" * 64,
        environment_fingerprint="env",
        model="replay",
        candidate_results=(
            CaseResult(case_id="c", expects_success=True, passed=passed, model_calls=1),
        ),
        baseline_results=()
        if baseline is None
        else (CaseResult(case_id="c", expects_success=True, passed=True, model_calls=1),),
    )


def test_a_standard_needs_a_recorded_comparison_that_allows_it(store: WorkflowStore) -> None:
    name = f"w-{uuid4()}"
    v1 = store.save(name, WORKFLOW, NOW)
    v2 = store.save(name, WORKFLOW.model_copy(update={"description": "changed"}), NOW)
    assert store.standard(name) is None
    with pytest.raises(PromotionRefusedError):
        store.set_standard(uuid4(), NOW, None)

    first = comparison(v1.ref)
    store.record_comparison(first)
    assert store.set_standard(first.id, NOW, "ada").ref == v1.ref

    worse = comparison(v2.ref, v1.ref, passed=False)
    stale = comparison(v2.ref)  # compared before there was a standard
    for refused in (worse, stale):
        store.record_comparison(refused)
        with pytest.raises(PromotionRefusedError):
            store.set_standard(refused.id, NOW, None)
    standard = store.standard(name)
    assert standard is not None and standard.ref == v1.ref

    better = comparison(v2.ref, v1.ref)
    store.record_comparison(better)
    assert store.set_standard(better.id, NOW, None).ref == v2.ref
    assert store.standard(name) == store.get(name, 2)
    assert {c.id for c in store.comparisons(name)} == {first.id, worse.id, stale.id, better.id}


@needs_db
def test_the_database_keeps_comparisons_and_standards() -> None:
    assert URL is not None
    workflows = PostgresWorkflowStore(URL, tool_rights())
    workflows.migrate()
    name = f"w-{uuid4()}"
    version = workflows.save(name, WORKFLOW, NOW)
    record = comparison(version.ref)
    workflows.record_comparison(record)
    workflows.set_standard(record.id, NOW, None)
    for statement in (
        "DELETE FROM workflow_comparisons WHERE name = %s",
        "DELETE FROM workflow_standards WHERE name = %s",
        "UPDATE workflow_standards SET version = version WHERE name = %s",
    ):
        with psycopg.connect(URL) as conn, pytest.raises(psycopg.errors.RaiseException):
            conn.execute(statement, (name,))
    # No standard without a comparison of exactly that version, also past the store.
    with psycopg.connect(URL) as conn, pytest.raises(psycopg.errors.ForeignKeyViolation):
        conn.execute(
            "INSERT INTO workflow_standards (name, version, comparison_id, set_at)"
            " VALUES (%s, 1, %s, now())",
            (name, uuid4()),
        )
