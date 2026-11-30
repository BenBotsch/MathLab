"""Backup and restore of the data directory (F-00.09)."""

import hashlib
import json
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from mathlab.core.event import EventEnvelope
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.backup import BackupError, create_backup, main, restore_backup

NOW = datetime(2026, 11, 30, 12, 0, 5, tzinfo=UTC)
STAMP = "20261130T120005Z"


def clock() -> datetime:
    return NOW


class Events:
    def __init__(self, refs: list[str]) -> None:
        self.run = uuid4()
        self.events = [
            EventEnvelope(
                event_id=uuid4(),
                sequence=i + 1,
                timestamp=NOW,
                type="artifact.stored",
                schema_version=1,
                run_id=self.run,
                trace_id=uuid4(),
                payload={"artifact": {"ref": ref}},
            )
            for i, ref in enumerate(refs)
        ]

    def run_ids(self) -> list[UUID]:
        return [self.run]

    def read(self, run_id: UUID, after_sequence: int = 0) -> list[EventEnvelope]:
        return [e for e in self.events if e.sequence > after_sequence]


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


def test_events_are_exported_and_references_covered(data: Path, tmp_path: Path) -> None:
    refs = [f"sha256:{p.name}" for p in (data / "artifacts").rglob("*") if p.is_file()]
    result = create_backup(data, tmp_path, Events(refs), now=clock)
    assert result.events == 2
    lines = (tmp_path / f"events-{STAMP}.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["payload"]["artifact"]["ref"] for line in lines] == refs
    assert (tmp_path / f"events-{STAMP}.jsonl.sha256").exists()


def test_missing_referenced_artifact_fails_without_leaving_a_set(
    data: Path, tmp_path: Path
) -> None:
    target = tmp_path / "backup"
    with pytest.raises(BackupError, match="missing"):
        create_backup(data, target, Events(["sha256:" + "0" * 64]), now=clock)
    assert list(target.iterdir()) == []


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
    assert main(["create", "--target", str(tmp_path / "b")], env) == 0
    archive = next((tmp_path / "b").glob("artifacts-*.zip"))
    assert main(["restore", str(archive), str(tmp_path / "t")], env) == 0
    assert capsys.readouterr().out.strip().endswith("2")
    assert main(["restore", str(archive), str(tmp_path / "t")], env) == 1
