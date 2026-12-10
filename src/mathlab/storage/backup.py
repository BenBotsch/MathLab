"""Backup of the data directory to ``D:/Sicherungen/MathLab`` (ADR-0006; F-00.09).

A backup set shares one UTC stamp ``YYYYMMDDTHHMMSSZ`` and consists of

* ``artifacts-<stamp>.zip``: every stored artifact below ``<data dir>/artifacts``, at its path
  relative to the data directory (``artifacts/sha256/<2 hex>/<hex>``);
* ``events-<stamp>.jsonl`` (only with an event store): every event envelope, one JSON object
  per line, ordered by run and sequence;
* one ``<part>.sha256`` per part in ``sha256sum`` format, so ``sha256sum -c`` checks it.

Consistency with the event store: artifacts are immutable and written before an event refers
to them, and the store never deletes one (ADR-0006). The events are therefore exported first and
the artifacts copied afterwards; every artifact an exported event names is then in the archive.
The backup checks exactly that and fails without leaving a set if a reference is missing.
Events also carry checksums in the same ``sha256:<hex>`` form that name no artifact, such as
``statement_hash`` or ``environment_fingerprint``. They are told apart by field name; every other
field counts as a reference, so an unknown field fails the backup instead of hiding a gap (F-00.15).
Artifacts whose bytes no longer match their hash fail the backup as well, and temporary files of
unfinished writes (``.tmp-*``) are skipped. The data directory is only read, never changed.

Parts are written to a temporary file in the target directory and renamed into place; the
``.sha256`` files come last, so a set without them is incomplete. Retention: none in M1, every
set is kept, in line with "nothing is deleted" of ADR-0006.

``restore`` unpacks an artifact archive into an empty directory after checking the archive
against its ``.sha256`` and every artifact against its content hash. Loading the event export
back into PostgreSQL is not part of this module.

Command line::

    uv run mathlab-backup create [--data-dir DIR] [--target DIR]
    uv run mathlab-backup restore <artifacts-<stamp>.zip> <empty directory>

``create`` reads the data directory from ``MATHLAB_DATA_DIR`` (default ``D:/MathLabData``) and
exports the event store if ``MATHLAB_DATABASE_URL`` is set.
"""

import argparse
import hashlib
import json
import logging
import os
import re
import sys
import tempfile
import zipfile
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import IO, Protocol
from uuid import UUID

from mathlab.core.event import EventEnvelope
from mathlab.storage.artifacts import REF_PATTERN, data_dir

log = logging.getLogger(__name__)

DEFAULT_BACKUP_DIR = Path("D:/Sicherungen/MathLab")
STAMP_FORMAT = "%Y%m%dT%H%M%SZ"
_ARTIFACT_PATH = re.compile(r"^artifacts/sha256/([0-9a-f]{2})/([0-9a-f]{64})$")
_CHECKSUM_FIELD = re.compile(r"(^|_)(hash|fingerprint|weights)$")
"""Payload fields whose ``sha256:<hex>`` value is a checksum, not an artifact reference."""
_CHUNK = 1024 * 1024


class BackupError(Exception):
    """A backup or restore could not be completed; nothing was left half written."""


class EventSource(Protocol):
    """The read side of the event store a backup needs."""

    def run_ids(self) -> list[UUID]: ...

    def read(self, run_id: UUID, after_sequence: int = 0) -> list[EventEnvelope]: ...


@dataclass(frozen=True)
class BackupSet:
    stamp: str
    parts: tuple[Path, ...]
    artifacts: int
    events: int | None


def create_backup(
    data: Path,
    target: Path,
    events: EventSource | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> BackupSet:
    """Write one backup set of ``data`` (and of ``events``, if given) into ``target``.

    Raises:
        BackupError: If ``data`` is missing, an artifact is corrupt, an event names an artifact
            the archive lacks, or a set with the same stamp already exists.
    """
    if not data.is_dir():
        raise BackupError(f"data directory {data} does not exist")
    stamp = now().astimezone(UTC).strftime(STAMP_FORMAT)
    target.mkdir(parents=True, exist_ok=True)
    names = [f"artifacts-{stamp}.zip"] + ([f"events-{stamp}.jsonl"] if events else [])
    for name in names:
        if (target / name).exists() or (target / f"{name}.sha256").exists():
            raise BackupError(f"backup set {stamp} already exists in {target}")

    written: list[Path] = []
    try:
        referenced: set[str] = set()
        event_count: int | None = None
        if events is not None:
            path = target / f"events-{stamp}.jsonl"
            event_count = _write_atomic(path, lambda f: _export_events(events, f, referenced))
            written.append(path)
        archive = target / f"artifacts-{stamp}.zip"
        stored: set[str] = set()
        _write_atomic(archive, lambda f: _archive_artifacts(data, f, stored))
        written.append(archive)
        missing = referenced - stored
        if missing:
            raise BackupError(
                f"{len(missing)} referenced artifact(s) missing from the data directory, "
                f"e.g. {sorted(missing)[0]}"
            )
        sums = [_write_checksum(part) for part in written]
    except BaseException:
        for part in written:
            part.unlink(missing_ok=True)
        raise
    log.info("backup %s written to %s: %d artifacts", stamp, target, len(stored))
    return BackupSet(stamp, tuple(written + sums), len(stored), event_count)


def restore_backup(archive: Path, target: Path) -> int:
    """Unpack the artifact archive ``archive`` into the empty or missing directory ``target``.

    Returns the number of restored artifacts.

    Raises:
        BackupError: If ``target`` is not empty, the checksum file is missing or wrong, the
            archive holds an unexpected path, or an artifact does not match its hash.
    """
    if target.exists() and any(target.iterdir()):
        raise BackupError(f"restore target {target} is not empty")
    _verify_checksum(archive)
    count = 0
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            match = _ARTIFACT_PATH.match(info.filename)
            if match is None or match.group(2)[:2] != match.group(1):
                raise BackupError(f"unexpected entry {info.filename!r} in {archive.name}")
            dest = target.joinpath(*PurePosixPath(info.filename).parts)
            dest.parent.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            with zf.open(info) as src, dest.open("xb") as out:
                for chunk in iter(lambda: src.read(_CHUNK), b""):
                    digest.update(chunk)
                    out.write(chunk)
            if digest.hexdigest() != match.group(2):
                raise BackupError(f"artifact {match.group(2)} does not match its hash")
            count += 1
    log.info("restored %d artifacts from %s to %s", count, archive.name, target)
    return count


def _export_events(events: EventSource, out: IO[bytes], referenced: set[str]) -> int:
    count = 0
    for run_id in sorted(events.run_ids()):
        for event in events.read(run_id):
            line = event.model_dump_json()
            referenced.update(_refs(json.loads(line)))
            out.write(line.encode("utf-8") + b"\n")
            count += 1
    return count


def _refs(value: object) -> Iterator[str]:
    """Artifact digests of every ``sha256:<hex>`` string inside ``value``, without checksums."""
    if isinstance(value, str):
        match = REF_PATTERN.match(value)
        if match:
            yield match.group(1)
    elif isinstance(value, Mapping):
        for key, item in value.items():
            if not (isinstance(item, str) and _CHECKSUM_FIELD.search(key)):
                yield from _refs(item)
    elif isinstance(value, list):
        for item in value:
            yield from _refs(item)


def _artifact_files(data: Path) -> Iterable[tuple[str, Path]]:
    root = data / "artifacts" / "sha256"
    if not root.is_dir():
        return []
    files = []
    for path in sorted(root.glob("*/*")):
        if path.name.startswith(".tmp-") or not path.is_file():
            continue  # an unfinished write; its event does not exist yet
        relative = path.relative_to(data).as_posix()
        match = _ARTIFACT_PATH.match(relative)
        if match is None or match.group(2)[:2] != match.group(1):
            raise BackupError(f"unexpected file {relative} in the artifact store")
        files.append((match.group(2), path))
    return files


def _archive_artifacts(data: Path, out: IO[bytes], stored: set[str]) -> int:
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for digest, path in _artifact_files(data):
            if _sha256(path) != digest:
                raise BackupError(f"artifact {digest} does not match its hash")
            zf.write(path, path.relative_to(data).as_posix())
            stored.add(digest)
    return len(stored)


def _write_atomic(path: Path, write: Callable[[IO[bytes]], int]) -> int:
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w+b") as handle:
            result = write(handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return result


def _write_checksum(part: Path) -> Path:
    path = part.with_name(f"{part.name}.sha256")
    line = f"{_sha256(part)}  {part.name}\n".encode("ascii")
    _write_atomic(path, lambda f: f.write(line))
    return path


def _verify_checksum(part: Path) -> None:
    sums = part.with_name(f"{part.name}.sha256")
    try:
        expected, name = sums.read_text(encoding="ascii").split(maxsplit=1)
    except (OSError, ValueError):
        raise BackupError(f"checksum file {sums.name} is missing or unreadable") from None
    if name.strip() != part.name or expected != _sha256(part):
        raise BackupError(f"{part.name} does not match {sums.name}")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    """Entry point of ``mathlab-backup``; returns the exit code (1 on a backup error)."""
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(prog="mathlab-backup", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create", help="write a timestamped backup set")
    create.add_argument("--data-dir", type=Path, default=None)
    create.add_argument("--target", type=Path, default=DEFAULT_BACKUP_DIR)
    restore = sub.add_parser("restore", help="unpack an artifact archive into an empty directory")
    restore.add_argument("archive", type=Path)
    restore.add_argument("target", type=Path)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    try:
        if args.command == "create":
            source = _event_source(env)
            result = create_backup(args.data_dir or data_dir(env), args.target, source)
            for part in result.parts:
                print(part)
        else:
            print(restore_backup(args.archive, args.target))
    except BackupError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


def _event_source(env: Mapping[str, str]) -> EventSource | None:
    from mathlab.storage.events import DATABASE_URL_ENV, PostgresEventStore

    url = env.get(DATABASE_URL_ENV, "")
    return PostgresEventStore(url) if url else None


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "DEFAULT_BACKUP_DIR",
    "BackupError",
    "BackupSet",
    "EventSource",
    "create_backup",
    "main",
    "restore_backup",
]
