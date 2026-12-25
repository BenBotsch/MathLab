"""Value model V(s, b) with censored calibration (F-12.03)."""

import json
from pathlib import Path
from uuid import UUID

import pytest

from mathlab.datasets import export_version
from mathlab.replay_buffer import Dataset, parse_examples
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.value_model import (
    NoValueDataError,
    Observation,
    ValueModel,
    calibrate,
    kaplan_meier,
    main,
    observations,
    render,
    train,
)
from test_training import ADD, COMMIT, MUL, dataset, run, uid


def case(calls: int, solved: bool) -> Observation:
    return Observation(goal=ADD, strategy=None, domain=None, calls=calls, solved=solved)


def test_censored_attempts_count_only_up_to_their_budget() -> None:
    cases = [case(1, True), case(1, False), case(2, True), case(3, False)]

    assert kaplan_meier(cases, 1) == pytest.approx(0.25)
    # Counting the censored attempts as failures would give 0.5.
    assert kaplan_meier(cases, 2) == pytest.approx(0.625)
    assert kaplan_meier(cases, 3) == pytest.approx(0.625)
    assert kaplan_meier(cases, 4) is None
    assert kaplan_meier([case(1, True)], 9) == 1.0


def data(tmp_path: Path) -> Dataset:
    logs = [
        run("add", ADD, ("induction", True, 1), ("algebra", True, 2)),
        run("mul", MUL, ("algebra", False, 3), ("induction", False, 3)),
        run("held", "theorem h : True", ("algebra", True, 1), ("induction", False, 0)),
    ]
    held: UUID = uid("held")
    return dataset(tmp_path, *logs, test_problems=(held,))


def test_a_version_has_a_calibration_report(tmp_path: Path) -> None:
    built = data(tmp_path)

    trained = train(built.manifest, built.content, code_commit=COMMIT)
    report = trained.report
    model = ValueModel.model_validate_json(trained.model)

    assert report.attempts == {"train": 4, "test": 1}
    assert report.censored == {"train": 2, "test": 0}
    assert report.left_out == 1
    assert report.horizon == 3
    assert [(c.split, c.budget) for c in report.calibration] == [
        ("train", 1),
        ("train", 2),
        ("train", 3),
        ("test", 1),
        ("test", 2),
        ("test", 3),
    ]
    assert all(
        sum(b.attempts for b in c.bins) == report.attempts[c.split] for c in report.calibration
    )
    assert trained == train(built.manifest, built.content, code_commit=COMMIT)

    assert model.estimate(ADD, 2).value > model.estimate(MUL, 2).value
    curve = model.curve(ADD)
    assert list(curve) == sorted(curve)
    beyond = model.estimate(ADD, 50)
    assert (beyond.kind, beyond.extrapolated, beyond.value) == ("ESTIMATE", True, curve[-1])
    with pytest.raises(ValueError, match="at least one"):
        model.estimate(ADD, 0)


def test_the_bins_mark_censored_and_unknown_attempts(tmp_path: Path) -> None:
    built = data(tmp_path)
    model = ValueModel.model_validate_json(
        train(built.manifest, built.content, code_commit=COMMIT).model
    )

    found = calibrate(model, [case(1, False)], "train", 3)

    assert [(b.censored, b.solved, b.observed) for b in found.bins] == [(1, 0, None)]
    assert found.error is None


def test_a_solved_candidate_without_a_model_call_counts_as_one(tmp_path: Path) -> None:
    built = dataset(tmp_path, run("add", ADD, ("induction", True, 0)))

    found, left_out = observations(parse_examples(built.content))

    assert ([(c.calls, c.solved) for c in found], left_out) == ([(1, True)], 0)


def test_calls_without_any_success_do_not_raise_the_estimate(tmp_path: Path) -> None:
    built = dataset(
        tmp_path,
        run("add", ADD, ("induction", True, 1), ("algebra", False, 1), ("other", False, 100)),
    )

    trained = train(built.manifest, built.content, code_commit=COMMIT)
    model = ValueModel.model_validate_json(trained.model)

    curve = model.curve(ADD, "induction")
    assert model.horizon == 64  # longer attempts are censored there
    assert curve[0] > 0
    assert set(curve) == {curve[0]}
    assert "No test attempts" in render(trained.report)


def test_a_success_beyond_the_horizon_counts_as_censored(tmp_path: Path) -> None:
    built = dataset(tmp_path, run("add", ADD, ("induction", True, 1), ("algebra", True, 100)))

    model = ValueModel.model_validate_json(
        train(built.manifest, built.content, code_commit=COMMIT).model
    )

    assert model.intercepts[-1] is None


def test_strategies_have_their_own_estimate(tmp_path: Path) -> None:
    built = data(tmp_path)
    model = ValueModel.model_validate_json(
        train(built.manifest, built.content, code_commit=COMMIT).model
    )

    none = model.estimate(ADD, 2).value
    assert model.estimate(ADD, 2, "induction").value != model.estimate(ADD, 2, "algebra").value
    assert model.estimate(ADD, 2, "never seen", "never seen").value == none


def test_without_a_solved_attempt_there_is_no_model(tmp_path: Path) -> None:
    built = dataset(tmp_path, run("add", ADD, ("induction", False, 2)))

    with pytest.raises(NoValueDataError):
        train(built.manifest, built.content, code_commit=COMMIT)


def test_the_command_trains_verifies_and_estimates(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    built = data(tmp_path)
    store = FileSystemArtifactStore(tmp_path / "artifacts")
    export_version(built.manifest, store, tmp_path / "export")
    out, export = str(tmp_path / "model"), str(tmp_path / "export")

    assert main(["train", export, out, "--code-commit", COMMIT]) == 0
    assert "calibration" in (tmp_path / "model" / "report.md").read_text("utf-8")
    assert main(["verify", out, export]) == 0
    capsys.readouterr()
    assert main(["estimate", out, ADD, "--budget", "2"]) == 0
    assert json.loads(capsys.readouterr().out)["kind"] == "ESTIMATE"

    (tmp_path / "model" / "report.md").write_text("changed", encoding="utf-8")
    assert main(["verify", out, export]) == 1
    assert main(["train", export, out, "--code-commit", COMMIT]) == 1
    assert capsys.readouterr().err.startswith("error: ")
