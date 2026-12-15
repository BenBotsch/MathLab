"""Stored versions of the replay buffer (ADR-0011; F-12.07).

``dataset_versions`` holds one manifest per (name, version); triggers reject ``UPDATE``,
``DELETE`` and ``TRUNCATE``. The examples are one JSONL artifact, addressed by its hash, so
neither part of a version can change unnoticed. Both are part of the backup (F-00.16).

``create_version`` builds the next version from the current events. ``verify_version`` builds a
stored version again from the event sequences, the recipe and the parent split named in its
manifest and compares the result. Events are append-only, so events stored later do not matter.

The command ``mathlab-replay`` offers ``build``, ``verify``, ``list`` and ``export``. It starts no
training.
"""

import argparse
import json
import os
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.types.json import Jsonb

from mathlab.replay_buffer import (
    BUILDER,
    Dataset,
    DatasetManifest,
    Recipe,
    build_dataset,
    parse_examples,
)
from mathlab.storage.artifacts import ArtifactError, ArtifactStore, FileSystemArtifactStore
from mathlab.storage.connection import connect
from mathlab.storage.events import DATABASE_URL_ENV, PostgresEventStore
from mathlab.storage.migrations import SchemaVersionError, migrate

MEDIA_TYPE = "application/jsonl"


class DatasetConflictError(Exception):
    """Another process stored this version first."""


class UnknownDatasetError(LookupError):
    """The dataset version does not exist."""


class DatasetMismatchError(Exception):
    """A stored version cannot be reproduced."""


class PostgresDatasetStore:
    """Dataset manifests in PostgreSQL."""

    def __init__(self, conninfo: str) -> None:
        self._conninfo = conninfo

    def migrate(self) -> None:
        """Bring the whole database to the latest schema version; safe to run repeatedly."""
        migrate(self._conninfo)

    def add(self, manifest: DatasetManifest) -> None:
        """Store a new version.

        Raises:
            DatasetConflictError: If the version exists.
        """
        try:
            with connect(self._conninfo) as conn:
                conn.execute(
                    "INSERT INTO dataset_versions (name, version, content_ref, split_hash,"
                    " manifest, created_at) VALUES (%s, %s, %s, %s, %s, %s)",
                    (
                        manifest.name,
                        manifest.version,
                        manifest.content,
                        manifest.split.split_hash,
                        Jsonb(manifest.model_dump(mode="json")),
                        manifest.created_at,
                    ),
                )
        except psycopg.errors.UniqueViolation:
            raise DatasetConflictError(
                f"{manifest.name} version {manifest.version} exists already"
            ) from None

    def versions(self, name: str) -> list[DatasetManifest]:
        """All versions of ``name``, oldest first."""
        with connect(self._conninfo) as conn:
            rows = conn.execute(
                "SELECT manifest FROM dataset_versions WHERE name = %s ORDER BY version", (name,)
            ).fetchall()
        return [DatasetManifest.model_validate(manifest) for (manifest,) in rows]

    def get(self, name: str, version: int | None = None) -> DatasetManifest:
        """One version, by default the latest.

        Raises:
            UnknownDatasetError: If it does not exist.
        """
        for manifest in reversed(self.versions(name)):
            if version is None or manifest.version == version:
                return manifest
        raise UnknownDatasetError(f"no dataset {name!r}{f' version {version}' if version else ''}")


def create_version(
    name: str,
    recipe: Recipe,
    datasets: PostgresDatasetStore,
    events: PostgresEventStore,
    artifacts: ArtifactStore,
    created_at: datetime,
) -> tuple[DatasetManifest, bool]:
    """Build and store the next version of ``name``.

    Returns:
        The manifest and ``True``, or the latest version and ``False`` if nothing changed.

    Raises:
        EmptyDatasetError: If no marked attempt can be used.
        DatasetConflictError: If another process stored the same version meanwhile.
    """
    existing = datasets.versions(name)
    parent = existing[-1] if existing else None
    streams = {run_id: events.read(run_id) for run_id in events.run_ids()}
    dataset = build_dataset(name, streams, recipe, artifacts, created_at, parent)
    if parent is not None and dataset.manifest.same_data(parent):
        return parent, False
    artifacts.put(dataset.content, MEDIA_TYPE)  # first, so a manifest never lacks its content
    datasets.add(dataset.manifest)
    return dataset.manifest, True


def verify_version(
    name: str,
    version: int | None,
    datasets: PostgresDatasetStore,
    events: PostgresEventStore,
    artifacts: ArtifactStore,
) -> Dataset:
    """Build a stored version again and compare manifest and content.

    Raises:
        UnknownDatasetError: If the version does not exist.
        ArtifactError: If the stored content is missing or damaged.
        DatasetMismatchError: If other build rules made the version or the result differs.
    """
    stored = datasets.get(name, version)
    label = f"{name} version {stored.version}"
    content = artifacts.get(stored.content)
    if stored.builder != BUILDER:
        raise DatasetMismatchError(f"{label} was built by {stored.builder}, this is {BUILDER}")
    streams = {
        run_id: [event for event in events.read(run_id) if event.sequence <= last]
        for run_id, last in stored.streams.items()
    }
    parent = datasets.get(name, stored.version - 1) if stored.version > 1 else None
    rebuilt = build_dataset(name, streams, stored.recipe, artifacts, stored.created_at, parent)
    if rebuilt.manifest != stored or rebuilt.content != content:
        raise DatasetMismatchError(f"{label} differs from its rebuild")
    return rebuilt


def export_version(manifest: DatasetManifest, artifacts: ArtifactStore, target: Path) -> None:
    """Write ``train.jsonl``, ``test.jsonl`` and ``manifest.json`` into the new folder ``target``.

    Raises:
        FileExistsError: If ``target`` exists.
    """
    content = artifacts.get(manifest.content)
    lines = content.decode("utf-8").split("\n")[:-1]
    examples = parse_examples(content)
    test = set(manifest.split.test)
    target.mkdir(parents=True)
    for side in ("train", "test"):
        chosen = [
            f"{line}\n"
            for line, example in zip(lines, examples, strict=True)
            if (example.task_id in test) == (side == "test")
        ]
        (target / f"{side}.jsonl").write_bytes("".join(chosen).encode("utf-8"))
    document = json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=True)
    (target / "manifest.json").write_text(document + "\n", encoding="utf-8", newline="\n")


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    """Entry point of ``mathlab-replay``; returns the exit code (1 on an error)."""
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(prog="mathlab-replay", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build", help="store a new version if the data changed")
    build.add_argument("--test-share", type=float, default=None)
    build.add_argument("--test-problem", type=UUID, action="append", default=None, metavar="ID")
    listing = sub.add_parser("list", help="show all versions")
    verify = sub.add_parser("verify", help="build a version again and compare it")
    export = sub.add_parser("export", help="write train.jsonl, test.jsonl and manifest.json")
    for command in (build, listing, verify, export):
        command.add_argument("--name", default="replay")
    for command in (verify, export):
        command.add_argument("--version", type=int, default=None, help="default: the latest")
    export.add_argument("target", type=Path, help="folder that does not exist yet")
    args = parser.parse_args(argv)
    url = env.get(DATABASE_URL_ENV, "")
    if not url:
        print(f"error: {DATABASE_URL_ENV} is not set", file=sys.stderr)
        return 1
    try:
        conninfo_to_dict(url)
    except psycopg.ProgrammingError:
        # The original message quotes the string and with it the password.
        print(f"error: {DATABASE_URL_ENV} is not a valid connection string", file=sys.stderr)
        return 1
    datasets, events = PostgresDatasetStore(url), PostgresEventStore(url)
    artifacts = FileSystemArtifactStore.from_env(env)
    try:
        datasets.migrate()
        if args.command == "build":
            recipe = _recipe(args.test_share, args.test_problem, datasets.versions(args.name))
            manifest, new = create_version(
                args.name, recipe, datasets, events, artifacts, datetime.now(UTC)
            )
            print(f"{'stored' if new else 'unchanged'}: {_line(manifest)}")
        elif args.command == "list":
            for manifest in datasets.versions(args.name):
                print(_line(manifest))
        elif args.command == "verify":
            rebuilt = verify_version(args.name, args.version, datasets, events, artifacts)
            print(f"reproduced: {_line(rebuilt.manifest)}")
        else:
            manifest = datasets.get(args.name, args.version)
            export_version(manifest, artifacts, args.target)
            print(f"exported: {_line(manifest)}")
    except (
        ArtifactError,
        DatasetConflictError,
        DatasetMismatchError,
        OSError,
        SchemaVersionError,
        UnknownDatasetError,
        ValueError,
        psycopg.Error,
    ) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


def _recipe(
    share: float | None, problems: Sequence[UUID] | None, existing: Sequence[DatasetManifest]
) -> Recipe:
    """The given options; an omitted one keeps the value of the latest version."""
    base = existing[-1].recipe if existing else Recipe()
    return Recipe(
        test_share=base.test_share if share is None else share,
        test_problems=base.test_problems if problems is None else tuple(sorted(set(problems))),
    )


def _line(manifest: DatasetManifest) -> str:
    split = manifest.split
    return (
        f"{manifest.name} version {manifest.version}, {manifest.examples} examples"
        f" ({manifest.sft_examples} for SFT, {len(manifest.excluded)} excluded),"
        f" {len(split.train)} train and {len(split.test)} test tasks, {manifest.content}"
    )


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "DatasetConflictError",
    "DatasetMismatchError",
    "PostgresDatasetStore",
    "UnknownDatasetError",
    "create_version",
    "export_version",
    "main",
    "verify_version",
]
