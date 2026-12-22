"""Backup of artifacts and database to ``D:/Sicherungen/MathLab`` (ADR-0006; F-00.09, F-00.16).

A backup set shares one UTC stamp ``YYYYMMDDTHHMMSSZ`` and consists of

* ``artifacts-<stamp>.zip``: every stored artifact below ``<data dir>/artifacts``, at its path
  relative to the data directory (``artifacts/sha256/<2 hex>/<hex>``);
* ``database-<stamp>.zip``: every table of the database, see ``mathlab.storage.database_archive``;
* one ``<part>.sha256`` per part in ``sha256sum`` format, so ``sha256sum -c`` checks it.

Consistency between both parts: artifacts are immutable and written before an event refers to them,
and the store never deletes one (ADR-0006). The database is therefore read first, in a single
snapshot, and the artifacts are copied afterwards; every artifact a saved event names is then in the
archive, also while a server is running. The backup checks exactly that and fails without leaving a
set if a reference is missing.
Events also carry checksums in the same ``sha256:<hex>`` form that name no artifact, such as
``statement_hash`` or ``environment_fingerprint``. They are told apart by field name; every other
field counts as a reference, so an unknown field fails the backup instead of hiding a gap (F-00.15).
Artifacts whose bytes no longer match their hash fail the backup as well, and temporary files of
unfinished writes (``.tmp-*``) are skipped. Data directory and database are only read.

Parts are written to a temporary file in the target directory and renamed into place; the
``.sha256`` files come last, so a set without them is incomplete. Retention: none in M1, every
set is kept, in line with "nothing is deleted" of ADR-0006.

``restore`` loads a set into an empty directory and an empty database. It checks both parts against
their ``.sha256`` before it writes anything and every artifact against its content hash. If one
half fails, the other is undone, so a retry finds empty targets again.

Command line::

    uv run mathlab-backup create [--data-dir DIR] [--target DIR] [--artifacts-only]
    uv run mathlab-backup restore <artifacts-<stamp>.zip> <empty directory> [--artifacts-only]

``create`` reads the data directory from ``MATHLAB_DATA_DIR`` (default ``D:/MathLabData``). Both
commands use the database of ``MATHLAB_DATABASE_URL`` and fail without it, so no incomplete set
passes for a whole one; ``--artifacts-only`` leaves the database out on purpose. Sets written before
F-00.16 have an ``events-<stamp>.jsonl`` instead of the database archive and restore only with
``--artifacts-only``.
"""

import argparse
import hashlib
import logging
import os
import re
import shutil
import sys
import tempfile
import zipfile
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import IO, Protocol

from mathlab.core.settings import database_url, process_environment
from mathlab.storage.artifacts import REF_PATTERN, data_dir
from mathlab.storage.database_archive import BackupError, PostgresArchive

log = logging.getLogger(__name__)

DEFAULT_BACKUP_DIR = Path("D:/Sicherungen/MathLab")
STAMP_FORMAT = "%Y%m%dT%H%M%SZ"
_ARTIFACT_PATH = re.compile(r"^artifacts/sha256/([0-9a-f]{2})/([0-9a-f]{64})$")
_CHECKSUM_FIELD = re.compile(r"(^|_)(hash|fingerprint|weights)$")
"""Payload fields whose ``sha256:<hex>`` value is a checksum, not an artifact reference."""
_CHUNK = 1024 * 1024


class Database(Protocol):
    """The database side of a backup set."""

    def dump(self, out: IO[bytes], envelope: Callable[[object], None]) -> Mapping[str, int]:
        """Write all tables to ``out``, pass each event envelope on and return the row counts."""
        ...

    def load(self, archive: Path) -> AbstractContextManager[Mapping[str, int]]:
        """Load ``archive``; the change is kept only if the block ends without an error."""
        ...


@dataclass(frozen=True)
class BackupSet:
    stamp: str
    parts: tuple[Path, ...]
    artifacts: int
    rows: Mapping[str, int] | None
    """Rows per table, ``None`` without a database."""


def create_backup(
    data: Path,
    target: Path,
    database: Database | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> BackupSet:
    """Write one backup set of ``data`` (and of ``database``, if given) into ``target``.

    Raises:
        BackupError: If ``data`` is missing, the database cannot be read, an artifact is corrupt,
            an event names an artifact the archive lacks, or a set with the same stamp exists.
    """
    if not data.is_dir():
        raise BackupError(f"data directory {data} does not exist")
    stamp = now().astimezone(UTC).strftime(STAMP_FORMAT)
    target.mkdir(parents=True, exist_ok=True)
    names = [f"artifacts-{stamp}.zip"] + ([f"database-{stamp}.zip"] if database else [])
    for name in names:
        if (target / name).exists() or (target / f"{name}.sha256").exists():
            raise BackupError(f"backup set {stamp} already exists in {target}")

    written: list[Path] = []
    try:
        referenced: set[str] = set()
        rows: Mapping[str, int] | None = None
        if database is not None:
            path = target / f"database-{stamp}.zip"
            rows = _write_atomic(
                path, lambda f: database.dump(f, lambda e: referenced.update(_refs(e)))
            )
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
    log.info("backup %s written to %s: %d artifacts, rows %s", stamp, target, len(stored), rows)
    return BackupSet(stamp, tuple(written + sums), len(stored), rows)


def restore_backup(archive: Path, target: Path, database: Database | None = None) -> int:
    """Restore the set of the artifact archive ``archive``.

    The artifacts go into the empty or missing directory ``target``, the tables into ``database``
    if it is given. Returns the number of restored artifacts.

    Raises:
        BackupError: If a target is not empty, a part or its checksum file is missing or wrong, the
            archive holds an unexpected path, or an artifact does not match its hash.
    """
    if target.exists() and any(target.iterdir()):
        raise BackupError(f"restore target {target} is not empty")
    _verify_checksum(archive)
    tables = _database_part(archive)
    if database is not None:
        if not tables.exists():
            raise BackupError(
                f"{tables.name} is missing; without it only --artifacts-only restores the set"
            )
        _verify_checksum(tables)
    try:
        with nullcontext() if database is None else database.load(tables) as rows:
            count = _unpack_artifacts(archive, target)
    except BaseException:
        shutil.rmtree(target / "artifacts", ignore_errors=True)  # the target was empty
        raise
    log.info("restored %d artifacts, rows %s from %s to %s", count, rows, archive.name, target)
    return count


def _database_part(archive: Path) -> Path:
    """The database archive of the same set."""
    return archive.with_name(f"database-{archive.name.removeprefix('artifacts-')}")


def _unpack_artifacts(archive: Path, target: Path) -> int:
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


def _write_atomic[T](path: Path, write: Callable[[IO[bytes]], T]) -> T:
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
    if not part.is_file():
        raise BackupError(f"{part} does not exist")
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
    env = process_environment() if env is None else env
    parser = argparse.ArgumentParser(prog="mathlab-backup", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create", help="write a timestamped backup set")
    create.add_argument("--data-dir", type=Path, default=None)
    create.add_argument("--target", type=Path, default=DEFAULT_BACKUP_DIR)
    restore = sub.add_parser("restore", help="load a set into an empty directory and database")
    restore.add_argument("archive", type=Path)
    restore.add_argument("target", type=Path)
    for command in (create, restore):
        command.add_argument("--artifacts-only", action="store_true", help="skip the database")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    try:
        database = None if args.artifacts_only else _database(env)
        if args.command == "create":
            result = create_backup(args.data_dir or data_dir(env), args.target, database)
            for part in result.parts:
                print(part)
        else:
            print(restore_backup(args.archive, args.target, database))
    except (BackupError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


def _database(env: Mapping[str, str]) -> Database:
    try:
        return PostgresArchive(database_url(env))
    except ValueError as error:
        raise BackupError(f"{error}; --artifacts-only skips the database") from None


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "DEFAULT_BACKUP_DIR",
    "BackupError",
    "BackupSet",
    "Database",
    "create_backup",
    "main",
    "restore_backup",
]
