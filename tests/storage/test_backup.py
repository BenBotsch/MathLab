"""Backup sets of artifacts and database (F-00.09, F-00.16).

The database is a fake here; ``test_database_archive.py`` covers PostgreSQL.
"""

import hashlib
import json
import zipfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import IO
from uuid import uuid4

import pytest

from mathlab.core.event_types import EVENT_PAYLOADS
from mathlab.core.primitives import JsonObject
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.backup import BackupError, create_backup, main, restore_backup
from mathlab.testing.events import attempt_started

NOW = datetime(2026, 11, 30, 12, 0, 5, tzinfo=UTC)
STAMP = "20261130T120005Z"


def clock() -> datetime:
    return NOW


class FakeDatabase:
    """Holds event payloads; ``loaded`` is set once a load is committed."""

    def __init__(self, refs: Sequence[str] = (), payloads: Sequence[JsonObject] = ()) -> None:
        artifacts: list[JsonObject] = [{"artifact": {"ref": ref}} for ref in refs]
        self.payloads = [*artifacts, *payloads]
        self.loaded: bytes | None = None

    def dump(self, out: IO[bytes], envelope: Callable[[object], None]) -> Mapping[str, int]:
        for payload in self.payloads:
            envelope({"type": "artifact.stored", "payload": payload})
        out.write(b"tables")
        return {"events": len(self.payloads)}

    @contextmanager
    def load(self, archive: Path) -> Iterator[Mapping[str, int]]:
        content = archive.read_bytes()
        yield {"events": len(self.payloads)}
        self.loaded = content


def tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.fixture
def data(tmp_path: Path) -> Path:
    root = tmp_path / "data"
    store = FileSystemArtifactStore(root / "artifacts")
    store.put(b"lemma", "text/plain")
    store.put(b"proof" * 1000, "text/x-lean")
    return root


def test_backup_restores_into_empty_directory_with_matching_hashes(
    data: Path, tmp_path: Path
) -> None:
    before = tree(data)
    result = create_backup(data, tmp_path / "backup", now=clock)
    assert result.stamp == STAMP
    assert result.artifacts == 2
    assert sorted(p.name for p in result.parts) == [
        f"artifacts-{STAMP}.zip",
        f"artifacts-{STAMP}.zip.sha256",
    ]
    assert tree(data) == before  # the data directory is not changed

    restored = tmp_path / "restored"
    assert restore_backup(tmp_path / "backup" / f"artifacts-{STAMP}.zip", restored) == 2
    assert tree(restored) == before
    for name, content in tree(restored).items():
        assert name.rsplit("/", 1)[1] == hashlib.sha256(content).hexdigest()


def test_checksum_file_has_sha256sum_format(data: Path, tmp_path: Path) -> None:
    create_backup(data, tmp_path, now=clock)
    archive = tmp_path / f"artifacts-{STAMP}.zip"
    line = (tmp_path / f"artifacts-{STAMP}.zip.sha256").read_text(encoding="ascii")
    assert line == f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n"


def test_database_is_part_of_the_set_and_restored_with_it(data: Path, tmp_path: Path) -> None:
    refs = [f"sha256:{p.name}" for p in (data / "artifacts").rglob("*") if p.is_file()]
    database = FakeDatabase(refs)
    result = create_backup(data, tmp_path / "b", database, now=clock)
    assert result.rows == {"events": 2}
    assert sorted(tree(tmp_path / "b")) == [
        f"artifacts-{STAMP}.zip",
        f"artifacts-{STAMP}.zip.sha256",
        f"database-{STAMP}.zip",
        f"database-{STAMP}.zip.sha256",
    ]
    restore_backup(tmp_path / "b" / f"artifacts-{STAMP}.zip", tmp_path / "t", database)
    assert database.loaded == b"tables"
    assert tree(tmp_path / "t") == tree(data)


def test_failed_artifacts_undo_the_database_and_leave_an_empty_target(
    data: Path, tmp_path: Path
) -> None:
    database = FakeDatabase()
    create_backup(data, tmp_path / "b", database, now=clock)
    archive = tmp_path / "b" / f"artifacts-{STAMP}.zip"
    with zipfile.ZipFile(archive, "a") as zf:
        zf.writestr(f"artifacts/sha256/ff/{'f' * 64}", b"wrong content")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    Path(f"{archive}.sha256").write_text(f"{digest}  {archive.name}\n", encoding="ascii")
    with pytest.raises(BackupError, match="does not match its hash"):
        restore_backup(archive, tmp_path / "t", database)
    assert database.loaded is None
    assert tree(tmp_path / "t") == {} and not (tmp_path / "t" / "artifacts").exists()


def test_restore_needs_an_intact_database_part(data: Path, tmp_path: Path) -> None:
    database = FakeDatabase()
    create_backup(data, tmp_path / "b", database, now=clock)
    archive = tmp_path / "b" / f"artifacts-{STAMP}.zip"
    part = tmp_path / "b" / f"database-{STAMP}.zip"
    part.write_bytes(b"tampered")
    with pytest.raises(BackupError, match="does not match"):
        restore_backup(archive, tmp_path / "t", database)
    part.unlink()
    with pytest.raises(BackupError, match="--artifacts-only"):
        restore_backup(archive, tmp_path / "t", database)
    assert database.loaded is None and not (tmp_path / "t").exists()
    assert restore_backup(archive, tmp_path / "t") == 2  # a set from before F-00.16


def test_missing_referenced_artifact_fails_without_leaving_a_set(
    data: Path, tmp_path: Path
) -> None:
    target = tmp_path / "backup"
    with pytest.raises(BackupError, match="missing"):
        create_backup(data, target, FakeDatabase(["sha256:" + "0" * 64]), now=clock)
    assert list(target.iterdir()) == []


def test_checksums_that_name_no_artifact_do_not_fail_the_backup(data: Path, tmp_path: Path) -> None:
    """F-00.15: a run records hashes of statements, profiles, states and environments."""
    digest = "sha256:" + "a" * 64
    payloads: list[JsonObject] = [
        {"statement_hash": digest, "profile": {"name": "p", "version": 1, "content_hash": digest}},
        attempt_started(uuid4()),  # environment_fingerprint and model weights
        {"state_before_fingerprint": digest, "state_after_fingerprint": digest},
    ]
    assert create_backup(data, tmp_path, FakeDatabase([], payloads), now=clock).rows == {
        "events": 3
    }


def test_missing_artifact_next_to_a_checksum_still_fails(data: Path, tmp_path: Path) -> None:
    payload: JsonObject = {
        "state_after_fingerprint": "sha256:" + "a" * 64,
        "artifact": "sha256:" + "b" * 64,
    }
    with pytest.raises(BackupError, match=r"1 referenced artifact\(s\) missing.*b{64}"):
        create_backup(data, tmp_path, FakeDatabase([], [payload]), now=clock)


def sha256_fields(schema: object) -> Iterator[str]:
    """Names of all properties in a JSON schema whose pattern is ``sha256:<hex>``."""
    if isinstance(schema, dict):
        for name, field in schema.get("properties", {}).items():
            if "^sha256:[0-9a-f]{64}$" in json.dumps(field):
                yield name
        for item in schema.values():
            yield from sha256_fields(item)
    elif isinstance(schema, list):
        for item in schema:
            yield from sha256_fields(item)


def test_every_checksum_field_of_the_event_schemas_is_known(data: Path, tmp_path: Path) -> None:
    """A new checksum field must not break the backup of real runs again (F-00.15)."""
    names = {n for s in EVENT_PAYLOADS.values() for n in sha256_fields(s.model_json_schema())}
    assert {"artifact", "content_hash", "environment_fingerprint"} <= names
    payload: JsonObject = {name: "sha256:" + "a" * 64 for name in names - {"artifact"}}
    create_backup(data, tmp_path, FakeDatabase([], [payload]), now=clock)


def test_corrupt_artifact_fails_the_backup(data: Path, tmp_path: Path) -> None:
    next(p for p in (data / "artifacts").rglob("*") if p.is_file()).write_bytes(b"x")
    with pytest.raises(BackupError, match="does not match its hash"):
        create_backup(data, tmp_path / "backup", now=clock)
    assert list((tmp_path / "backup").iterdir()) == []


def test_unfinished_writes_are_skipped(data: Path, tmp_path: Path) -> None:
    shard = next(p for p in (data / "artifacts" / "sha256").iterdir())
    (shard / ".tmp-abc").write_bytes(b"partial")
    result = create_backup(data, tmp_path, now=clock)
    assert result.artifacts == 2


def test_existing_set_is_not_overwritten(data: Path, tmp_path: Path) -> None:
    create_backup(data, tmp_path, now=clock)
    with pytest.raises(BackupError, match="already exists"):
        create_backup(data, tmp_path, now=clock)


def test_restore_refuses_non_empty_target(data: Path, tmp_path: Path) -> None:
    create_backup(data, tmp_path / "b", now=clock)
    target = tmp_path / "t"
    target.mkdir()
    (target / "x").write_text("keep")
    with pytest.raises(BackupError, match="not empty"):
        restore_backup(tmp_path / "b" / f"artifacts-{STAMP}.zip", target)
    assert tree(target) == {"x": b"keep"}


def test_restore_rejects_tampered_archive(data: Path, tmp_path: Path) -> None:
    create_backup(data, tmp_path / "b", now=clock)
    archive = tmp_path / "b" / f"artifacts-{STAMP}.zip"
    archive.write_bytes(archive.read_bytes() + b"\0")
    with pytest.raises(BackupError, match="does not match"):
        restore_backup(archive, tmp_path / "t")


def test_restore_rejects_unexpected_entries(tmp_path: Path) -> None:
    archive = tmp_path / "evil.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("../escape", b"x")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (tmp_path / "evil.zip.sha256").write_text(f"{digest}  evil.zip\n", encoding="ascii")
    with pytest.raises(BackupError, match="unexpected entry"):
        restore_backup(archive, tmp_path / "t")
    assert not (tmp_path / "escape").exists()


def test_cli_create_and_restore(
    data: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env = {"MATHLAB_DATA_DIR": str(data)}
    create = ["create", "--artifacts-only", "--target", str(tmp_path / "b")]
    assert main(create, env) == 0
    archive = next((tmp_path / "b").glob("artifacts-*.zip"))
    restore = ["restore", "--artifacts-only", str(archive), str(tmp_path / "t")]
    assert main(restore, env) == 0
    assert capsys.readouterr().out.strip().endswith("2")
    assert main(restore, env) == 1


def test_cli_does_not_leave_out_the_database_silently(
    data: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env = {"MATHLAB_DATA_DIR": str(data)}
    assert main(["create", "--target", str(tmp_path / "b")], env) == 1
    assert "MATHLAB_DATABASE_URL is not set" in capsys.readouterr().err
    assert not (tmp_path / "b").exists()
    broken = env | {"MATHLAB_DATABASE_URL": "postgresql//user:geheim@host/db"}
    assert main(["create", "--target", str(tmp_path / "b")], broken) == 1
    assert "geheim" not in capsys.readouterr().err
