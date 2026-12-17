"""Schema compatibility gate (F-00.06): incompatible schema changes fail, additions pass."""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from mathlab.api.schema_compat import breaking_changes_since, main, stored_breaking_changes

OLD: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "run_id": {"type": "string"},
        "status": {"enum": ["RUNNING", "DONE"], "type": "string"},
        "note": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "steps": {"type": "array", "items": {"$ref": "#/$defs/Step"}},
    },
    "required": ["run_id", "status"],
    "$defs": {"Step": {"type": "object", "properties": {"n": {"type": "integer"}}}},
}


def changed(**edits: Any) -> dict[str, Any]:
    new: dict[str, Any] = json.loads(json.dumps(OLD))
    for path, value in edits.items():
        *parents, last = path.split("__")
        target = new
        for part in parents:
            target = target[part]
        if value is None:
            del target[last]
        else:
            target[last] = value
    return new


@pytest.mark.parametrize(
    ("new", "problem"),
    [
        (changed(required=["run_id", "status", "note"]), "new required field note"),
        (changed(properties__run_id={"type": "integer"}), "changed type string -> integer"),
        (changed(properties__status={"enum": ["RUNNING"]}), "removed enum value 'DONE'"),
        (changed(properties__note=None), "removed field of a closed object note"),
        (changed(properties__note={"type": "string"}), "changed type null|string -> string"),
        (changed(**{"$defs__Step__properties__n": {"type": "string"}}), "steps[].n"),
    ],
)
def test_incompatible_change_is_reported(new: dict[str, Any], problem: str) -> None:
    problems = stored_breaking_changes(OLD, new, "Run.schema.json")
    assert any(problem in p for p in problems), problems
    assert all(p.endswith("on Run.schema.json") for p in problems)


@pytest.mark.parametrize(
    "new",
    [
        OLD,
        changed(properties__extra={"type": "string"}),
        changed(properties__status={"enum": ["RUNNING", "DONE", "PAUSED"]}),
        changed(properties__run_id={"type": ["string", "integer"]}),
        changed(required=["run_id"]),
        changed(additionalProperties=None, properties__note=None),
    ],
)
def test_compatible_change_passes(new: dict[str, Any]) -> None:
    assert stored_breaking_changes(OLD, new, "Run.schema.json") == []


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q")
    schemas = tmp_path / "schemas" / "core"
    schemas.mkdir(parents=True)
    (schemas / "Run.schema.json").write_text(json.dumps(OLD), encoding="utf-8")
    (schemas / "Gone.schema.json").write_text("{}", encoding="utf-8")
    (schemas / "README.md").write_text("not a schema", encoding="utf-8")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "--no-gpg-sign", "-m", "base")
    return tmp_path


def test_work_tree_is_compared_with_the_base_commit(repo: Path) -> None:
    base = git(repo, "rev-parse", "HEAD")
    assert breaking_changes_since(base, repo) == []

    schemas = repo / "schemas" / "core"
    (schemas / "New.schema.json").write_text(json.dumps(OLD), encoding="utf-8")
    assert breaking_changes_since(base, repo) == []  # a new schema breaks nothing

    (schemas / "Gone.schema.json").unlink()
    new = changed(required=["run_id", "status", "note"])
    (schemas / "Run.schema.json").write_text(json.dumps(new), encoding="utf-8")
    assert breaking_changes_since(base, repo) == [
        "removed schema schemas/core/Gone.schema.json",
        "new required field note on schemas/core/Run.schema.json",
    ]


def test_openapi_document_uses_the_client_rules(repo: Path) -> None:
    document: dict[str, Any] = {
        "openapi": "3.1.0",
        "paths": {
            "/runs": {
                "get": {
                    "responses": {
                        "200": {"content": {"application/json": {"schema": {"$ref": "#/r"}}}}
                    }
                }
            }
        },
    }
    path = repo / "docs" / "reference" / "openapi-v1.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(document), encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "--no-gpg-sign", "-m", "api")
    base = git(repo, "rev-parse", "HEAD")
    del document["paths"]["/runs"]
    path.write_text(json.dumps(document), encoding="utf-8")
    problems = breaking_changes_since(base, repo)
    assert problems and all(p.endswith("(docs/reference/openapi-v1.json)") for p in problems)


def test_main_passes_for_the_checked_in_schemas(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--base", "HEAD"]) == 0
    assert "0 incompatible change(s)" in capsys.readouterr().out
