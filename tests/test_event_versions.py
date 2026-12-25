"""Payload versions and migration of stored events (F-02.09)."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from mathlab.api.schema_compat import breaking_changes_since
from mathlab.core import event_versions
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import EVENT_PAYLOADS, RunCompleted, validate_payload
from mathlab.core.event_versions import (
    UnsupportedSchemaVersionError,
    current_version,
    missing_upcasters,
    upcast,
)
from mathlab.core.run import RunStatus
from mathlab.core.schema import render_event_schemas
from mathlab.overview import RunInput, build_overview
from mathlab.storage.events import EventDraft
from mathlab.testing.events import Log
from test_schema_compat import git

TYPE = "run.completed"


def rename_v1(payload: dict[str, Any]) -> dict[str, Any]:
    """Hypothetical version 1 of ``run.completed`` named its fields ``status`` and ``stop``."""
    old = dict(payload)
    renamed = {"final_status": old.pop("status")}
    if "stop" in old:
        renamed["stop_reason"] = old.pop("stop")
    return old | renamed


@pytest.fixture
def run_completed_v2(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Pretend ``run.completed`` is at version 2 with an upcaster from version 1."""
    monkeypatch.setitem(event_versions.SCHEMA_VERSIONS, TYPE, 2)
    monkeypatch.setitem(event_versions.UPCASTERS, (TYPE, 1), rename_v1)
    yield


def old_event(log: Log, payload: dict[str, Any]) -> EventEnvelope:
    """Append an event as it was stored under version 1."""
    event = log.add(TYPE, {"final_status": "COMPLETED"})
    old = event.model_copy(update={"schema_version": 1, "payload": payload})
    log.events[-1] = old
    return old


def test_every_type_is_at_version_one_and_every_step_has_an_upcaster() -> None:
    assert {current_version(t) for t in EVENT_PAYLOADS} == {1}
    assert missing_upcasters() == []


@pytest.mark.usefixtures("run_completed_v2")
def test_event_with_older_schema_version_is_projected() -> None:
    problem = uuid4()
    log = Log()
    log.add(
        "run.created",
        {
            "problem_id": str(problem),
            "title": "Collatz",
            "mode": "BLIND_REDISCOVERY",
            "max_model_calls": 4,
            "max_runtime_seconds": 60,
            "statement_id": str(uuid4()),
            "statement_hash": "sha256:" + "0" * 64,
            "lean_code": "theorem t : True",
        },
    )
    stored = old_event(log, {"status": "COMPLETED", "stop": "MODEL_CALL_BUDGET"})

    payload = validate_payload(stored)
    assert isinstance(payload, RunCompleted)
    assert payload.stop_reason is not None and payload.stop_reason.value == "MODEL_CALL_BUDGET"
    assert stored.payload == {"status": "COMPLETED", "stop": "MODEL_CALL_BUDGET"}  # unchanged

    overview = build_overview([RunInput(log.run_id, RunStatus.COMPLETED, log.events)], [], {})
    [row] = overview.problems
    assert row.recommendation.code == "RAISE_BUDGET"
    assert [w.code for w in overview.warnings] == ["BUDGET_EXHAUSTED"]


@pytest.mark.usefixtures("run_completed_v2")
def test_current_version_is_read_as_is_and_old_shape_needs_the_old_version() -> None:
    log = Log()
    current = log.add(TYPE, {"final_status": "FAILED"})
    assert current.schema_version == 2
    assert isinstance(validate_payload(current), RunCompleted)
    # The old shape under the current version is not migrated and fails validation.
    with pytest.raises(ValidationError):
        validate_payload(current.model_copy(update={"payload": {"status": "FAILED"}}))


@pytest.mark.usefixtures("run_completed_v2")
def test_newer_version_and_missing_upcaster_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(UnsupportedSchemaVersionError, match="newer than the supported 2"):
        upcast(TYPE, 3, {})
    monkeypatch.delitem(event_versions.UPCASTERS, (TYPE, 1))
    assert missing_upcasters() == [f"{TYPE} 1 -> 2"]
    with pytest.raises(UnsupportedSchemaVersionError, match="no upcaster"):
        upcast(TYPE, 1, {"status": "COMPLETED"})


@pytest.mark.usefixtures("run_completed_v2")
def test_writers_must_use_the_current_version() -> None:
    fields: dict[str, Any] = {
        "event_id": uuid4(),
        "timestamp": Log().add(TYPE, {"final_status": "COMPLETED"}).timestamp,
        "type": TYPE,
        "run_id": uuid4(),
        "trace_id": uuid4(),
        "payload": {"final_status": "COMPLETED"},
    }
    assert EventDraft(schema_version=2, **fields).schema_version == 2
    with pytest.raises(ValidationError, match="must be written with schema_version 2"):
        EventDraft(schema_version=1, **fields)


def test_schema_gate_allows_an_incompatible_change_only_with_a_new_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events = tmp_path / "schemas" / "events"
    events.mkdir(parents=True)
    path = events / f"{TYPE}.schema.json"
    path.write_text(render_event_schemas()[path.name], encoding="utf-8")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "--no-gpg-sign", "-m", "base")
    base = git(tmp_path, "rev-parse", "HEAD")

    schema = json.loads(path.read_text(encoding="utf-8"))
    schema["required"] = [*schema["required"], "summary"]
    schema["properties"]["summary"] = {"type": "string"}
    path.write_text(json.dumps(schema), encoding="utf-8")
    [problem] = breaking_changes_since(base, tmp_path)
    assert problem.startswith("new required field summary")

    schema["x-schema-version"] = 2
    path.write_text(json.dumps(schema), encoding="utf-8")
    assert breaking_changes_since(base, tmp_path) == []

    git(tmp_path, "commit", "-qam", "v2", "--no-gpg-sign")
    schema["x-schema-version"] = 1
    path.write_text(json.dumps(schema), encoding="utf-8")
    assert breaking_changes_since(git(tmp_path, "rev-parse", "HEAD"), tmp_path) == [
        f"lowered schema version 2 -> 1 of schemas/events/{TYPE}.schema.json"
    ]
