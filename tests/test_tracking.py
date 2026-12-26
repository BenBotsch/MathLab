"""Training runs in MLflow and dataset versions in DVC (F-12.14).

The tests need the dependency group ``tracking``, which the CI job ``checks`` installs. The one
with the model registry also needs PostgreSQL (``MATHLAB_TEST_DATABASE_URL``).
"""

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
import yaml

from mathlab import tracking
from mathlab.datasets import export_version
from mathlab.model_registry import PostgresModelRegistry, RegisteredModel
from mathlab.replay_buffer import Dataset
from mathlab.storage.artifacts import FileSystemArtifactStore, artifact_ref
from mathlab.tracking import (
    EXPERIMENT,
    TrackingError,
    checkout_dataset,
    dataset_folder,
    dataset_pointer,
    main,
    track_dataset,
    track_run,
)
from mathlab.training import TrainingReport
from mathlab.training import main as train_main
from mathlab.training_cycle import register_main, run_cycle
from test_training import COMMIT, NOW, dataset, logs, uid

URL = os.environ.get("MATHLAB_TEST_DATABASE_URL")


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """An export, two training runs of it and a data directory with the export under DVC."""
    pytest.importorskip("dvc")
    pytest.importorskip("mlflow")
    folder = tmp_path_factory.mktemp("tracking")
    data = _data(folder)
    export_version(data.manifest, FileSystemArtifactStore(folder / "artifacts"), folder / "export")
    for stage, output in (("SUPERVISED", "run"), ("PREFERENCE", "other")):
        arguments = [str(folder / "export"), str(folder / output), "--stage", stage]
        assert train_main(["run", *arguments, "--code-commit", COMMIT, "--seed", "1"]) == 0
    assert main(["dataset", str(folder / "export")], _env(folder)) == 0
    return folder


@pytest.fixture
def work(base: Path, tmp_path: Path) -> Path:
    """An own copy of ``base``."""
    return Path(shutil.copytree(base, tmp_path / "work"))


def _env(folder: Path) -> dict[str, str]:
    return {"MATHLAB_DATA_DIR": str(folder / "data")}


def _data(folder: Path) -> Dataset:
    return dataset(folder, *logs(), test_problems=(uid("held"),))


def _entry(folder: Path) -> RegisteredModel:
    """The registry entry of ``run``, as a training cycle makes it."""
    return run_cycle(_data(folder), None, code_commit=COMMIT, seeds=(1, 2), now=NOW).candidate


def _report_run(output: Path) -> dict[str, Any]:
    report = TrainingReport.model_validate_json((output / "report.json").read_bytes())
    return report.run.model_dump(mode="json")


def _runs(folder: Path) -> list[Any]:
    from mlflow.tracking import MlflowClient

    client = MlflowClient(f"sqlite:///{(folder / 'data/tracking/mlflow.db').as_posix()}")
    experiment = client.get_experiment_by_name(EXPERIMENT)
    return list(client.search_runs([experiment.experiment_id]))


def test_a_dataset_version_is_restored_from_dvc_with_its_split_hash(
    work: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = work / "data/tracking"
    manifest = _data(work).manifest
    folder = dataset_folder(root, "replay", 1)
    pointer, dvc_hash = dataset_pointer(root, "replay", 1)
    assert (pointer.content, pointer.split_hash) == (manifest.content, manifest.split.split_hash)
    written = yaml.safe_load(folder.with_name("v1.dvc").read_text(encoding="utf-8"))
    assert written["outs"][0]["md5"] == dvc_hash
    assert written["meta"]["mathlab"]["split_hash"] == manifest.split.split_hash

    shutil.rmtree(folder)
    assert main(["checkout", "1"], _env(work)) == 0
    assert "reproduced" in capsys.readouterr().out
    for name in tracking.FILES:
        assert (folder / name).read_bytes() == (work / "export" / name).read_bytes()

    (folder / "train.jsonl").write_bytes(b"changed\n")
    checkout_dataset(root, "replay", 1)
    assert (folder / "train.jsonl").read_bytes() == (work / "export/train.jsonl").read_bytes()
    # DVC keeps its own state inside the project
    assert (root / "datasets/.dvc/site").is_dir()


def test_a_version_is_tracked_once(work: Path) -> None:
    root = work / "data/tracking"
    assert track_dataset(root, work / "export")[1] is False
    # the same examples on other sides: the content hash alone would not notice
    train, test = work / "export/train.jsonl", work / "export/test.jsonl"
    test.write_bytes(test.read_bytes() + train.read_bytes())
    train.write_bytes(b"")
    with pytest.raises(ValueError, match="other side of the split"):
        track_dataset(root, work / "export")
    with pytest.raises(ValueError, match="other side of the split"):
        track_dataset(work / "empty", work / "export")
    assert not (work / "empty").exists()


def test_other_files_of_a_tracked_version_are_rejected(work: Path) -> None:
    manifest = work / "export/manifest.json"
    manifest.write_bytes(manifest.read_bytes() + b"\n")
    with pytest.raises(TrackingError, match="other files"):
        track_dataset(work / "data/tracking", work / "export")


def test_a_lost_or_damaged_cache_is_filled_again(work: Path) -> None:
    root = work / "data/tracking"
    folder = dataset_folder(root, "replay", 1)
    cache = root / "datasets/.dvc/cache"
    pointer = folder.with_name("v1.dvc").read_bytes()

    def restored() -> None:
        assert folder.with_name("v1.dvc").read_bytes() == pointer
        shutil.rmtree(folder)
        checkout_dataset(root, "replay", 1)
        assert track_dataset(root, work / "export")[1] is False

    cache.rename(work / "lost")
    assert track_dataset(root, work / "export")[1] is True
    restored()

    for cached in [path for path in cache.rglob("*") if path.is_file()]:
        cached.chmod(0o644)
        cached.write_bytes(b"damaged\n")
        assert track_dataset(root, work / "export")[1] is True
        restored()


def test_dvc_sends_nothing_and_stays_in_its_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, str]] = []

    def run(command: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
        calls.append(options["env"])
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("subprocess.run", run)
    monkeypatch.setenv("DVC_NO_ANALYTICS", "")
    monkeypatch.setenv("DVC_REMOTE", "elsewhere")
    tracking._dvc(tmp_path, "status")
    (env,) = calls
    assert env["DVC_NO_ANALYTICS"] == env["DVC_STUDIO_OFFLINE"] == "1"
    assert "DVC_REMOTE" not in env
    for kind in ("GLOBAL_CONFIG", "SYSTEM_CONFIG", "SITE_CACHE"):
        assert Path(env[f"DVC_{kind}_DIR"]).is_relative_to(tmp_path)


def test_an_interrupted_call_is_repeated(work: Path) -> None:
    root = work / "data/tracking"
    path = dataset_folder(root, "replay", 1).with_name("v1.dvc")
    before = path.read_bytes()
    document = yaml.safe_load(before)
    del document["meta"]  # what DVC writes before the link is added
    path.write_text(yaml.safe_dump(document), encoding="utf-8")
    with pytest.raises(TrackingError, match="not under DVC"):
        checkout_dataset(root, "replay", 1)
    assert track_dataset(root, work / "export")[1] is True
    assert yaml.safe_load(path.read_bytes()) == yaml.safe_load(before)


def test_lost_or_changed_data_is_not_restored(work: Path) -> None:
    root = work / "data/tracking"
    path = dataset_folder(root, "replay", 1).with_name("v1.dvc")
    document = yaml.safe_load(path.read_bytes())
    document["meta"]["mathlab"]["files"]["test.jsonl"] = artifact_ref(b"")
    good = path.read_bytes()
    path.write_text(yaml.safe_dump(document), encoding="utf-8")
    with pytest.raises(TrackingError, match="differs from its pointer"):
        checkout_dataset(root, "replay", 1)

    path.write_text("outs: []\nmeta: {mathlab: {}}\n", encoding="utf-8")
    with pytest.raises(TrackingError, match="damaged"):
        dataset_pointer(root, "replay", 1)

    path.write_bytes(good)
    folder = dataset_folder(root, "replay", 1)
    shutil.rmtree(folder)
    cache = root / "datasets/.dvc/cache"
    md5 = hashlib.md5((work / "export/train.jsonl").read_bytes()).hexdigest()
    cached = cache / "files/md5" / md5[:2] / md5[2:]
    cached.chmod(0o644)  # DVC writes its cache read-only
    cached.write_bytes(b"damaged\n")
    # DVC restores the damaged file without an error, the comparison with the pointer finds it
    with pytest.raises(TrackingError, match="cannot be read after the checkout"):
        checkout_dataset(root, "replay", 1)

    shutil.rmtree(folder)
    cache.rename(work / "lost")
    with pytest.raises(TrackingError, match=r"dvc checkout failed: .*\S"):
        checkout_dataset(root, "replay", 1)


@pytest.mark.parametrize("name", ["", "..", "a/b", "a\\b", "C:", "-x"])
def test_a_dataset_name_cannot_leave_the_folder(tmp_path: Path, name: str) -> None:
    with pytest.raises(TrackingError, match="dataset name"):
        dataset_folder(tmp_path, name, 1)


def test_a_run_is_in_mlflow_with_parameters_metrics_and_registry_entry(work: Path) -> None:
    root, output = work / "data/tracking", work / "run"
    report = TrainingReport.model_validate_json((output / "report.json").read_bytes())
    run_id = track_run(root, output)
    (tracked,) = _runs(work)
    assert (tracked.info.run_id, tracked.info.status) == (run_id, "FINISHED")
    params, tags = tracked.data.params, tracked.data.tags
    assert params["stage"] == "SUPERVISED"
    assert params["hyperparameters.epochs"] == str(report.run.hyperparameters.epochs)
    assert params["reward.version"] == report.run.reward.version
    assert tracked.data.metrics["test_score.method"] == report.test_score["method"]
    assert tracked.data.metrics["train_cases.tactic"] == report.train_cases["tactic"]
    assert tags["mathlab.model"] == report.model
    assert tags["mathlab.dataset.split_hash"] == report.run.split_hash
    assert tags["mathlab.dataset.dvc_md5"] == dataset_pointer(root, "replay", 1)[1]
    assert "mathlab.registry.model_id" not in tags

    # registered later: the same MLflow run gets the link
    entry = _entry(work)
    assert track_run(root, output, entry) == run_id
    assert track_run(root, output, entry) == run_id
    (tracked,) = _runs(work)
    assert tracked.data.tags["mathlab.registry.model_id"] == str(entry.model_id)
    assert tracked.data.metrics["registry.success_rate"] == entry.evaluation.report.success_rate
    with pytest.raises(TrackingError, match="linked to registry entry"):
        track_run(root, output, entry.model_copy(update={"model_id": uuid4()}))

    assert track_run(root, work / "other") != run_id
    assert len(_runs(work)) == 2


def test_an_unfinished_record_is_completed(work: Path) -> None:
    from mlflow.tracking import MlflowClient

    root, output = work / "data/tracking", work / "run"
    run_id = track_run(root, output)
    client = MlflowClient(f"sqlite:///{(root / 'mlflow.db').as_posix()}")
    client.update_run(run_id, status="RUNNING")
    assert track_run(root, output) == run_id
    (tracked,) = _runs(work)
    assert tracked.info.status == "FINISHED"


def test_a_registry_entry_must_be_that_of_the_run(work: Path) -> None:
    root, output, entry = work / "data/tracking", work / "run", _entry(work)
    training = _report_run(output) | {"seed": 7}
    with pytest.raises(TrackingError, match="another model"):
        track_run(root, work / "other", entry)
    for change in (
        {"parameters": entry.parameters | {"training": training}},
        {"code_commit": "1" * 40},
        {"split_hash": "sha256:" + "1" * 64},
    ):
        with pytest.raises(TrackingError, match="another training run"):
            track_run(root, output, entry.model_copy(update=change))
    assert not (root / "mlflow.db").exists()


def test_a_run_needs_its_own_model_and_dataset_version(
    work: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, output = work / "data/tracking", work / "run"
    with pytest.raises(TrackingError, match="not under DVC"):
        track_run(work / "empty", output)

    path = dataset_folder(root, "replay", 1).with_name("v1.dvc")
    document = yaml.safe_load(path.read_bytes())
    document["meta"]["mathlab"]["split_hash"] = "sha256:" + "0" * 64
    path.write_text(yaml.safe_dump(document), encoding="utf-8")
    with pytest.raises(TrackingError, match="not that of the run"):
        track_run(root, output)

    shutil.copyfile(work / "other/model.json", output / "model.json")
    assert main(["run", str(output)], _env(work)) == 1
    assert "another model than its report" in capsys.readouterr().err


def test_a_missing_dependency_group_is_named(
    work: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("importlib.util.find_spec", lambda name: None)
    for command in (["dataset", str(work / "export")], ["run", str(work / "run")]):
        assert main(command, _env(work)) == 1
        assert "uv sync --group tracking" in capsys.readouterr().err


def test_mlflow_reports_no_usage_data(work: Path) -> None:
    """In a process of its own: MLflow switches its telemetry off under pytest and in CI anyway."""
    script = (
        "import sys; from mathlab.tracking import main; assert main(['run', sys.argv[1]]) == 0;"
        "from mlflow.telemetry.utils import is_telemetry_disabled; assert is_telemetry_disabled()"
    )
    ignored = ("MLFLOW_", "DO_NOT_TRACK", "PYTEST_", "CI", "GITHUB_")
    env = {key: value for key, value in os.environ.items() if not key.startswith(ignored)}
    done = subprocess.run(
        [sys.executable, "-c", script, str(work / "run")],
        env=env | _env(work),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert "tracked: MLflow run" in done.stdout


@pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")
def test_the_command_links_the_entry_of_the_registry(
    work: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert URL is not None
    registry = PostgresModelRegistry(URL)
    registry.migrate()
    entry = registry.register(_entry(work))
    env = _env(work) | {"MATHLAB_DATABASE_URL": URL}
    command = ["run", str(work / "run"), "--model-id"]
    assert main([*command, str(uuid4())], env) == 1
    assert "is not registered" in capsys.readouterr().err
    assert main([*command, str(entry.model_id)], env) == 0
    (tracked,) = _runs(work)
    assert tracked.data.tags["mathlab.registry.model_id"] == str(entry.model_id)


@pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")
def test_the_model_id_of_a_training_cycle_can_be_linked_as_printed(
    work: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert URL is not None
    env = _env(work) | {"MATHLAB_DATABASE_URL": URL}
    command = [str(work / "export"), str(work / "cycle"), "--code-commit", COMMIT]
    assert register_main([*command, "--registry", f"cycle-{uuid4()}"], env) == 0
    model_id = capsys.readouterr().out.splitlines()[-1].removeprefix("model_id: ")
    assert main(["run", str(work / "cycle"), "--model-id", model_id], env) == 0
    (tracked,) = _runs(work)
    assert tracked.data.tags["mathlab.registry.model_id"] == model_id
