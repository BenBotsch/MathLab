"""Training runs in MLflow and dataset versions in DVC (ARCH §17.1; F-12.14, ADR-0011).

Both are a local copy to look at and compare. They decide nothing: datasets come from
``PostgresDatasetStore``, and only the gate of ``PostgresModelRegistry`` adopts a model. Everything
lies below ``<data dir>/tracking`` and nothing is sent to another machine:

* ``mlflow.db``: the SQLite store of MLflow,
* ``datasets/``: a DVC project without Git. ``<name>/v<version>`` is the export of a dataset
  version, ``<name>/v<version>.dvc`` its pointer. The pointer names content and split hash.

``track_dataset`` puts an export under DVC, ``checkout_dataset`` brings it back from the DVC cache
and compares it with the pointer. ``track_run`` records a run of ``mathlab-train`` or
``mathlab-cycle`` whose dataset version is under DVC, on request with its entry in the model
registry.

The datasets hold solutions of every privacy level. They must not go to a remote outside this
machine, and no agent may read them in ``BLIND_REDISCOVERY``.

MLflow and DVC are the optional dependency group ``tracking``.
"""

import argparse
import hashlib
import importlib.util
import re
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import yaml
from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.settings import (
    data_dir,
    database_url,
    process_environment,
    set_process_environment,
)
from mathlab.model_registry import PostgresModelRegistry, RegisteredModel, UnknownModelError
from mathlab.problems.leakage import FINGERPRINT_PATTERN
from mathlab.replay_buffer import parse_examples
from mathlab.storage.artifacts import REF_PATTERN, artifact_ref
from mathlab.training import TrainingReport, load_export

EXPERIMENT = "mathlab-training"
FILES = ("train.jsonl", "test.jsonl", "manifest.json")
_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]*")
_META = "mathlab"


class TrackingError(Exception):
    """A run or dataset cannot be tracked, or a tracked one is not what it should be."""


class DatasetPointer(BaseModel):
    """What the ``.dvc`` file of a dataset version says about it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    version: int = Field(ge=1)
    content: str = Field(pattern=REF_PATTERN.pattern)
    split_hash: str = Field(pattern=FINGERPRINT_PATTERN)
    files: dict[str, str]
    """SHA-256 reference per file; DVC itself only uses MD5."""


def tracking_dir(env: Mapping[str, str]) -> Path:
    """``<data dir>/tracking``."""
    return data_dir(env) / "tracking"


def _require(module: str) -> None:
    if importlib.util.find_spec(module) is None:
        raise TrackingError(f"{module} is not installed, run: uv sync --group tracking")


def _dvc(project: Path, *args: str) -> None:
    """Run DVC in ``project`` without telemetry, update check or files outside of it."""
    own = process_environment()
    env = {key: value for key, value in own.items() if not key.startswith("DVC_")}
    env |= {
        "DVC_NO_ANALYTICS": "1",
        "DVC_STUDIO_OFFLINE": "1",
        "DVC_GLOBAL_CONFIG_DIR": str(project / ".dvc" / "global"),
        "DVC_SYSTEM_CONFIG_DIR": str(project / ".dvc" / "system"),
        "DVC_SITE_CACHE_DIR": str(project / ".dvc" / "site"),
    }
    done = subprocess.run(
        # -I keeps the project folder, whose subfolders are named by datasets, out of sys.path
        [sys.executable, "-I", "-X", "utf8", "-m", "dvc", *args],
        cwd=project,
        env=env,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if done.returncode:
        raise TrackingError(f"dvc {args[0]} failed: {done.stderr.strip()}")


def _project(root: Path) -> Path:
    """The DVC project below ``root``, created on first use."""
    _require("dvc")
    project = root.resolve() / "datasets"
    if not (project / ".dvc" / "config").is_file():
        project.mkdir(parents=True, exist_ok=True)
        _dvc(project, "init", "--no-scm", "--force", "--quiet")
        _dvc(project, "config", "core.analytics", "false")
        _dvc(project, "config", "core.check_update", "false")
    return project


def dataset_folder(root: Path, name: str, version: int) -> Path:
    """Where the files of a dataset version lie; its pointer is ``<folder>.dvc``.

    Raises:
        TrackingError: ``name`` cannot be a folder name.
    """
    if not _NAME.fullmatch(name):
        raise TrackingError(f"dataset name {name!r} may only have letters, digits, '_' and '-'")
    return root.resolve() / "datasets" / name / f"v{version}"


def _pointer_file(folder: Path) -> Path:
    return folder.with_name(f"{folder.name}.dvc")


def _stored(folder: Path) -> tuple[DatasetPointer, str] | None:
    """Pointer and DVC hash, ``None`` if the version is not (completely) under DVC."""
    path = _pointer_file(folder)
    if not path.is_file():
        return None
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        meta = (document.get("meta") or {}).get(_META)
        # DVC writes the file before the link is added; without it the version counts as absent
        return None if meta is None else (DatasetPointer(**meta), str(document["outs"][0]["md5"]))
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, yaml.YAMLError) as error:
        raise TrackingError(f"{path} is damaged") from error


def dataset_pointer(root: Path, name: str, version: int) -> tuple[DatasetPointer, str]:
    """The pointer of a dataset version and the hash DVC stores it under.

    Raises:
        TrackingError: The version is not under DVC or its pointer is damaged.
    """
    stored = _stored(dataset_folder(root, name, version))
    if stored is None:
        raise TrackingError(f"{name} version {version} is not under DVC, track the dataset first")
    return stored


def _describe(folder: Path) -> DatasetPointer:
    manifest, _ = load_export(folder)
    # The content hash covers both files together, so it does not notice swapped sides
    for side, tasks in (("train", manifest.split.train), ("test", manifest.split.test)):
        examples = parse_examples((folder / f"{side}.jsonl").read_bytes())
        if not {example.task_id for example in examples} <= set(tasks):
            raise ValueError(f"{folder / side}.jsonl has tasks of the other side of the split")
    return DatasetPointer(
        name=manifest.name,
        version=manifest.version,
        content=manifest.content,
        split_hash=manifest.split.split_hash,
        files={name: artifact_ref((folder / name).read_bytes()) for name in FILES},
    )


def _damaged_cache(project: Path, folder: Path, dvc_hash: str) -> list[Path]:
    """The cache files of a version that are missing or do not have the MD5 they are named by.

    ``folder`` holds the files of the version, ``dvc_hash`` ends in ``.dir``.
    """
    contents = [(folder / name).read_bytes() for name in FILES]
    names = [hashlib.md5(content, usedforsecurity=False).hexdigest() for content in contents]
    damaged = []
    for name in (*names, dvc_hash):
        path = project / ".dvc" / "cache" / "files" / "md5" / name[:2] / name[2:]
        if (
            not path.is_file()
            or hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest()
            != name.partition(".")[0]
        ):
            damaged.append(path)
    return damaged


def track_dataset(root: Path, export: Path) -> tuple[DatasetPointer, bool]:
    """Put a folder of ``mathlab-replay export`` under DVC.

    Returns:
        The pointer and whether DVC stored the files. Tracking the same export again changes
        nothing, unless the DVC cache lost or damaged them.

    Raises:
        TrackingError: The version is under DVC with other files, or DVC failed.
        ValueError: The files do not match their manifest.
    """
    pointer = _describe(export)
    folder = dataset_folder(root, pointer.name, pointer.version)
    project = _project(root)
    stored = _stored(folder)
    if stored is not None:
        if stored[0] != pointer:
            raise TrackingError(
                f"{pointer.name} version {pointer.version} is under DVC with other files"
            )
        damaged = _damaged_cache(project, export, stored[1])
        if not damaged:
            return pointer, False
        for path in damaged:  # DVC trusts a file that is there and would keep it
            if path.exists():
                path.chmod(0o644)
                path.unlink()
    folder.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        shutil.copyfile(export / name, folder / name)
    _dvc(project, "add", "--quiet", folder.relative_to(project).as_posix())
    path = _pointer_file(folder)
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    document["meta"] = {_META: pointer.model_dump(mode="json")}
    partial = path.with_name(f"{path.name}.partial")
    partial.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8", newline="\n")
    partial.replace(path)
    return pointer, True


def checkout_dataset(root: Path, name: str, version: int) -> Path:
    """Restore a dataset version from the DVC cache and return its folder.

    Local changes in the folder are overwritten.

    Raises:
        TrackingError: The version is not under DVC, its data is missing in the cache, or the
            restored files are not those of the pointer.
    """
    pointer, _ = dataset_pointer(root, name, version)
    folder = dataset_folder(root, name, version)
    project = _project(root)
    # Without --quiet, which would also hide the cause of a failure
    _dvc(project, "checkout", "--force", _pointer_file(folder).relative_to(project).as_posix())
    try:
        restored = _describe(folder)
    except (OSError, ValueError) as error:
        raise TrackingError(f"{folder} cannot be read after the checkout: {error}") from error
    if restored != pointer:
        raise TrackingError(f"{folder} differs from its pointer")
    return folder


def _flat(prefix: str, value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {prefix: value}
    return {
        path: leaf
        for key, item in value.items()
        for path, leaf in _flat(f"{prefix}.{key}" if prefix else key, item).items()
    }


def _check_entry(report: TrainingReport, entry: RegisteredModel) -> None:
    """The entry must name the model and the run of ``report``, as ``run_cycle`` writes it."""
    if entry.parameters.get("model") != report.model:
        raise TrackingError(f"registry entry {entry.model_id} is of another model")
    if entry.parameters.get("training") != report.run.model_dump(mode="json") or (
        entry.code_commit,
        entry.split_name,
        entry.split_version,
        entry.split_hash,
    ) != (
        report.run.code_commit,
        report.run.dataset_name,
        report.run.dataset_version,
        report.run.split_hash,
    ):
        raise TrackingError(f"registry entry {entry.model_id} is of another training run")


def track_run(root: Path, output: Path, entry: RegisteredModel | None = None) -> str:
    """Record a folder of ``mathlab-train run`` or ``mathlab-cycle`` and return the MLflow run ID.

    The same report is recorded once. Tracking it again with ``entry`` adds the link to the
    registry. The times in MLflow are those of the recording, a report has none.

    Raises:
        TrackingError: The model is not that of the report, the dataset version is not under DVC
            or differs from that of the run, or ``entry`` belongs to another run or is not the one
            linked already.
        ValueError: The report is invalid.
    """
    root = root.resolve()
    document = (output / "report.json").read_bytes()
    report = TrainingReport.model_validate_json(document)
    if artifact_ref((output / "model.json").read_bytes()) != report.model:
        raise TrackingError(f"{output} holds another model than its report names")
    run = report.run
    pointer, dvc_hash = dataset_pointer(root, run.dataset_name, run.dataset_version)
    if (pointer.content, pointer.split_hash) != (run.content, run.split_hash):
        raise TrackingError(
            f"{run.dataset_name} version {run.dataset_version} under DVC is not that of the run"
        )
    if entry is not None:
        _check_entry(report, entry)

    _require("mlflow")
    # Read when MLflow is imported: no usage data to its makers, no hints for coding agents
    set_process_environment({"MLFLOW_DISABLE_TELEMETRY": "true", "MLFLOW_DISABLE_AGENT_HINT": "1"})
    from mlflow.entities import Metric, Param, RunTag
    from mlflow.tracking import MlflowClient

    client = MlflowClient(f"sqlite:///{(root / 'mlflow.db').as_posix()}")
    experiment = client.get_experiment_by_name(EXPERIMENT)
    experiment_id = (
        client.create_experiment(EXPERIMENT, artifact_location=(root / "mlartifacts").as_uri())
        if experiment is None
        else experiment.experiment_id
    )
    key = artifact_ref(document)
    found = client.search_runs([experiment_id], f"tags.`mathlab.report` = '{key}'")
    tracked = (
        found[0]
        if found
        else client.create_run(
            experiment_id,
            run_name=f"{run.dataset_name}-v{run.dataset_version}-{run.stage.value}-s{run.seed}",
            tags={
                "mathlab.report": key,
                "mathlab.model": report.model,
                "mathlab.dataset.content": run.content,
                "mathlab.dataset.split_hash": run.split_hash,
                "mathlab.dataset.dvc_md5": dvc_hash,
                "mlflow.source.git.commit": run.code_commit,
            },
        )
    )
    run_id = str(tracked.info.run_id)
    if tracked.info.status != "FINISHED":  # new, or left behind by an interrupted call
        parameters = _flat("", run.model_dump(mode="json"))
        metrics = _flat("", report.model_dump(mode="json", exclude={"run", "model"}))
        client.log_batch(
            run_id,
            metrics=[Metric(k, v, 0, 0) for k, v in metrics.items() if v is not None],
            params=[Param(k, str(v)) for k, v in parameters.items()],
        )
        client.set_terminated(run_id)
    if entry is not None:
        linked = tracked.data.tags.get("mathlab.registry.model_id")
        if linked not in (None, str(entry.model_id)):
            raise TrackingError(f"the run is linked to registry entry {linked} already")
        measured = entry.evaluation.report
        client.log_batch(
            run_id,
            metrics=[
                Metric("registry.success_rate", measured.success_rate, 0, 0),
                Metric("registry.solved_problems", measured.solved_problems, 0, 0),
                Metric("registry.problems", measured.problems, 0, 0),
            ],
            tags=[
                RunTag("mathlab.registry.name", entry.registry),
                RunTag("mathlab.registry.model_version", entry.model_version),
                RunTag(
                    "mathlab.registry.evaluation_run_id", str(entry.evaluation.evaluation_run_id)
                ),
                RunTag("mathlab.registry.model_id", str(entry.model_id)),
            ],
        )
    return run_id


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    """Entry point of ``mathlab-track``; returns the exit code (1 on an error)."""
    env = process_environment() if env is None else env
    parser = argparse.ArgumentParser(
        prog="mathlab-track", description=(__doc__ or "").splitlines()[0]
    )
    sub = parser.add_subparsers(dest="command", required=True)
    dataset = sub.add_parser("dataset", help="put a folder of mathlab-replay export under DVC")
    dataset.add_argument("export", type=Path)
    checkout = sub.add_parser("checkout", help="restore a dataset version from the DVC cache")
    checkout.add_argument("version", type=int)
    checkout.add_argument("--name", default="replay")
    run = sub.add_parser("run", help="record a folder of mathlab-train or mathlab-cycle in MLflow")
    run.add_argument("output", type=Path)
    run.add_argument("--model-id", type=UUID, help="entry of the model registry to link")
    args = parser.parse_args(argv)
    try:
        root = tracking_dir(env)
        if args.command == "dataset":
            pointer, new = track_dataset(root, args.export)
            print(
                f"{'tracked' if new else 'unchanged'}: {pointer.name} version {pointer.version},"
                f" {pointer.content}, split {pointer.split_hash}"
            )
        elif args.command == "checkout":
            print(f"reproduced: {checkout_dataset(root, args.name, args.version)}")
        else:
            entry = (
                None
                if args.model_id is None
                else PostgresModelRegistry(database_url(env)).get(args.model_id)
            )
            print(f"tracked: MLflow run {track_run(root, args.output, entry)}")
    except (OSError, TrackingError, UnknownModelError, ValueError, psycopg.Error) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
