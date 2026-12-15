"""Stored replay buffer versions are immutable and reproducible (F-12.07).

The database tests need PostgreSQL and run when ``MATHLAB_TEST_DATABASE_URL`` is set.
"""

import json
import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.types.json import Jsonb

from mathlab.replay_buffer import DatasetManifest, Recipe
from mathlab.replay_marks import MARKED, replay_marks
from mathlab.storage.artifacts import ArtifactIntegrityError, FileSystemArtifactStore
from mathlab.storage.datasets import (
    DatasetConflictError,
    DatasetMismatchError,
    PostgresDatasetStore,
    UnknownDatasetError,
    create_version,
    main,
    verify_version,
)
from mathlab.storage.events import EventDraft, PostgresEventStore
from mathlab.testing.events import Log, attempt_finished, attempt_started

URL = os.environ.get("MATHLAB_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")
NOW = datetime(2026, 12, 15, tzinfo=UTC)
NAT = "\N{DOUBLE-STRUCK CAPITAL N}"


@dataclass(frozen=True)
class Lab:
    url: str
    data: Path
    datasets: PostgresDatasetStore
    events: PostgresEventStore
    artifacts: FileSystemArtifactStore

    def add_run(self, relation: str) -> UUID:
        """Store a run with one marked, unproved attempt and return its problem."""
        log, problem, statement, attempt = Log(), uuid4(), uuid4(), uuid4()
        log.add(
            "run.created",
            {
                "problem_id": str(problem),
                "title": "t",
                "mode": "ASSISTED_REDISCOVERY",
                "max_model_calls": 1,
                "max_runtime_seconds": 1,
                "statement_id": str(statement),
                "statement_hash": relation,
                "lean_code": f"theorem t (x : {NAT}) : {relation}",
            },
        )
        started = attempt_started(
            attempt, problem_id=str(problem), formal_statement_id=str(statement)
        )
        log.add("proof.attempt.started", started)
        log.add("proof.attempt.finished", attempt_finished(attempt))
        for mark in replay_marks(log.events):
            log.add(MARKED, mark.model_dump(mode="json"))
        for event in log.events:
            self.events.append(EventDraft(**event.model_dump(exclude={"sequence"})))
        return problem

    def create(self, share: float = 0.5) -> tuple[DatasetManifest, bool]:
        recipe = Recipe(test_share=share)
        return create_version("replay", recipe, self.datasets, self.events, self.artifacts, NOW)

    def verify(self, version: int | None = None) -> DatasetManifest:
        return verify_version(
            "replay", version, self.datasets, self.events, self.artifacts
        ).manifest

    def command(self, *argv: str) -> int:
        return main(argv, {"MATHLAB_DATABASE_URL": self.url, "MATHLAB_DATA_DIR": str(self.data)})


@pytest.fixture
def lab(tmp_path: Path) -> Iterator[Lab]:
    """Stores on a database of their own, because a build reads every run."""
    assert URL is not None
    name = f"datasets_{uuid4().hex}"
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    url = make_conninfo(URL, dbname=name)
    datasets = PostgresDatasetStore(url)
    datasets.migrate()
    artifacts = FileSystemArtifactStore(tmp_path / "data" / "artifacts")
    yield Lab(url, tmp_path / "data", datasets, PostgresEventStore(url), artifacts)
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@needs_db
def test_every_version_is_reproduced_after_later_events(lab: Lab) -> None:
    lab.add_run("x + 0 = x")
    first, new = lab.create()
    assert new and first.version == 1
    for relation in ("x * 1 = x", "x ≤ x", "x = x"):
        lab.add_run(relation)
    second, new = lab.create()
    assert new and (second.version, second.examples) == (2, 4)
    assert lab.datasets.versions("replay") == [first, second]
    assert [lab.verify(1), lab.verify()] == [first, second]


@needs_db
def test_unchanged_data_stores_no_new_version(lab: Lab) -> None:
    lab.add_run("x + 0 = x")
    first, _ = lab.create()
    assert lab.create() == (first, False)
    assert lab.datasets.versions("replay") == [first]


@needs_db
@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE dataset_versions SET split_hash = content_ref",
        "DELETE FROM dataset_versions",
        "TRUNCATE dataset_versions",
    ],
)
def test_database_rejects_changes_of_a_version(lab: Lab, statement: str) -> None:
    lab.add_run("x + 0 = x")
    first, _ = lab.create()
    with (
        psycopg.connect(lab.url) as conn,
        pytest.raises(psycopg.errors.RaiseException, match="append-only"),
    ):
        conn.execute(statement.encode())
    assert lab.datasets.get("replay") == first


@needs_db
def test_version_number_is_assigned_once(lab: Lab) -> None:
    lab.add_run("x + 0 = x")
    first, _ = lab.create()
    with pytest.raises(DatasetConflictError, match="version 1 exists"):
        lab.datasets.add(first.model_copy(update={"examples": 7}))
    assert lab.datasets.get("replay") == first


@needs_db
def test_verify_reports_damage_and_foreign_builds(lab: Lab) -> None:
    lab.add_run("x + 0 = x")
    first, _ = lab.create()
    forged: dict[str, dict[str, Any]] = {
        "wrong-count": {"examples": 2},
        "old-builder": {"builder": "replay-buffer/0"},
    }
    with psycopg.connect(lab.url) as conn:
        for name, change in forged.items():
            split = first.split.create(
                name=name,
                strategy=first.split.strategy,
                train=first.split.train,
                test=first.split.test,
            )
            manifest = first.model_copy(update={"name": name, "split": split, **change})
            conn.execute(
                "INSERT INTO dataset_versions VALUES (%s, 1, %s, %s, %s, %s)",
                (
                    name,
                    manifest.content,
                    split.split_hash,
                    Jsonb(manifest.model_dump(mode="json")),
                    NOW,
                ),
            )
    stores = (lab.datasets, lab.events, lab.artifacts)
    with pytest.raises(DatasetMismatchError, match="differs from its rebuild"):
        verify_version("wrong-count", 1, *stores)
    with pytest.raises(DatasetMismatchError, match="was built by replay-buffer/0"):
        verify_version("old-builder", 1, *stores)
    with pytest.raises(UnknownDatasetError):
        lab.verify(9)
    lab.artifacts.path_of(first.content).write_bytes(b"{}")
    with pytest.raises(ArtifactIntegrityError):
        lab.verify()


@needs_db
def test_command_builds_verifies_and_exports(
    lab: Lab, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert lab.command("build") == 1
    assert "no marked attempt" in capsys.readouterr().err
    held_out = lab.add_run("x + 0 = x")
    lab.add_run("x ≤ x")
    assert lab.command("build", "--test-share", "0", "--test-problem", str(held_out)) == 0
    assert capsys.readouterr().out.startswith("stored: replay version 1, 2 examples")
    assert lab.command("build") == 0  # keeps the recipe of version 1
    assert capsys.readouterr().out.startswith("unchanged: replay version 1")
    assert lab.command("verify") == lab.command("list") == 0
    assert "reproduced: replay version 1" in capsys.readouterr().out

    target = tmp_path / "export"
    assert lab.command("export", str(target)) == 0
    test = [json.loads(line) for line in (target / "test.jsonl").read_bytes().splitlines()]
    train = (target / "train.jsonl").read_bytes().splitlines()
    assert [example["problem_id"] for example in test] == [str(held_out)] and len(train) == 1
    document = (target / "manifest.json").read_text(encoding="utf-8")
    assert DatasetManifest.model_validate_json(document) == lab.datasets.get("replay")
    assert lab.command("export", str(target)) == 1  # never overwrites


def test_command_needs_a_database(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["list"], {}) == 1
    assert "MATHLAB_DATABASE_URL is not set" in capsys.readouterr().err


def test_malformed_connection_string_is_not_printed(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["list"], {"MATHLAB_DATABASE_URL": "postgresql//u:geheim@host/x"}) == 1
    error = capsys.readouterr().err
    assert "not a valid connection string" in error and "geheim" not in error
