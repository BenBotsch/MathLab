"""Training pipelines of all stages (F-12.09); test_reinforcement.py covers stage 3."""

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid5

import numpy as np
import pytest

from mathlab.attempts import Resources
from mathlab.core.state_snapshot import content_fingerprint
from mathlab.datasets import export_version
from mathlab.replay_buffer import Dataset, Recipe, build_dataset, parse_examples
from mathlab.replay_marks import MARKED, replay_marks
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.testing.events import (
    Log,
    attempt_finished,
    attempt_started,
    step_proposed,
    step_verified,
    tactic_checked,
)
from mathlab.training import (
    METHOD_HEAD,
    TACTIC_HEAD,
    Hyperparameters,
    Model,
    NoTrainingDataError,
    Stage,
    Trained,
    TrainingRun,
    features,
    load_export,
    main,
    preference_pairs,
    train,
)

NOW = datetime(2026, 12, 15, tzinfo=UTC)
COMMIT = "0" * 40
ADD = "theorem a (n : Nat) : n + 0 = n"
MUL = "theorem m (n : Nat) : n * 1 = n"


def uid(text: str) -> UUID:
    return uuid5(UUID(int=0), text)


def run(problem: str, statement: str, *attempts: tuple[str, bool, int]) -> Log:
    """A run with one attempt per ``(method, proved, model_calls)``."""
    log = Log(uid(f"run {problem}"))
    statement_id = uid(f"statement {problem}")
    log.add(
        "run.created",
        {
            "problem_id": str(uid(problem)),
            "title": problem,
            "mode": "ASSISTED_REDISCOVERY",
            "max_model_calls": 9,
            "max_runtime_seconds": 9,
            "statement_id": str(statement_id),
            "statement_hash": f"hash of {statement}",
            "lean_code": statement,
        },
    )
    for method, proved, calls in attempts:
        attempt = uid(f"{problem} {method}")
        log.add(
            "proof.attempt.started",
            attempt_started(
                attempt,
                problem_id=str(uid(problem)),
                formal_statement_id=str(statement_id),
                strategy_id=method,
            ),
        )
        if proved:
            step = uid(f"step {problem} {method}")
            log.add(
                "proof.step.proposed",
                step_proposed(
                    step,
                    attempt,
                    tactic=f"by {method}",
                    state_before_fingerprint=content_fingerprint([statement]),
                ),
            )
            log.add("proof.step.verified", step_verified(step, uid(f"result {step}")))
            log.add(
                "proof.tactic.checked", tactic_checked(step, attempt, 0, method, [statement], [])
            )
            log.add(
                "proof.completed",
                {"attempt_id": str(attempt), "verification_result_id": str(uid(f"result {step}"))},
            )
        log.add("proof.attempt.finished", attempt_finished(attempt, model_calls=calls))
    for item in replay_marks(log.events):
        log.add(MARKED, item.model_dump(mode="json"))
    return log


def dataset(tmp_path: Path, *logs: Log, **recipe: Any) -> Dataset:
    store = FileSystemArtifactStore(tmp_path / "artifacts")
    store.put(b"", "text/plain")
    built = build_dataset(
        "replay",
        {log.events[0].run_id: log.events for log in logs},
        Recipe(**({"test_share": 0.0} | recipe)),
        store,
        NOW,
    )
    store.put(built.content, "application/jsonl")
    return built


def logs() -> list[Log]:
    return [
        run("add", ADD, ("induction", True, 1), ("algebra", False, 3)),
        run("mul", MUL, ("algebra", True, 1), ("induction", True, 3)),
        run("held", "theorem h : True", ("algebra", True, 1), ("induction", False, 1)),
    ]


def fit(data: Dataset, stage: Stage, seed: int = 1) -> Trained:
    return train(stage, data.manifest, data.content, code_commit=COMMIT, seed=seed)


@pytest.fixture
def data(tmp_path: Path) -> Dataset:
    return dataset(tmp_path, *logs(), test_problems=(uid("held"),))


@pytest.mark.parametrize("stage", list(Stage))
def test_a_stage_is_reproducible_from_data_and_seed(data: Dataset, stage: Stage) -> None:
    first, second, other = fit(data, stage), fit(data, stage), fit(data, stage, seed=2)

    assert first == second
    assert first.model != other.model
    run_record = first.report.run
    assert (run_record.content, run_record.split_hash, run_record.seed) == (
        data.manifest.content,
        data.manifest.split.split_hash,
        1,
    )
    assert run_record.reward.version == "reward-2"
    assert TrainingRun.model_validate_json(run_record.model_dump_json()) == run_record
    with pytest.raises(ValueError, match="reward"):
        TrainingRun.model_validate(run_record.model_dump(exclude={"reward"}))


def test_supervised_learns_methods_and_tactics_of_the_training_split(data: Dataset) -> None:
    trained = fit(data, Stage.SUPERVISED)
    model = Model.model_validate_json(trained.model)

    # "add" has one verified attempt, "mul" two; the held out task is not learned from.
    assert trained.report.train_cases == {METHOD_HEAD: 3, TACTIC_HEAD: 3}
    assert trained.report.test_cases == {METHOD_HEAD: 1, TACTIC_HEAD: 1}
    assert model.rank(METHOD_HEAD, ADD)[0] == "induction"
    assert model.rank(TACTIC_HEAD, ADD)[0] == "by induction"


def test_preference_prefers_success_and_then_fewer_model_calls(data: Dataset) -> None:
    trained = fit(data, Stage.PREFERENCE)
    model = Model.model_validate_json(trained.model)

    assert trained.report.train_cases == {METHOD_HEAD: 2}
    assert trained.report.train_score == {METHOD_HEAD: 1.0}
    assert model.rank(METHOD_HEAD, ADD) == ["induction", "algebra"]
    assert model.rank(METHOD_HEAD, MUL) == ["algebra", "induction"]


def test_only_attempts_under_the_same_budget_are_compared(data: Dataset) -> None:
    examples = [e for e in parse_examples(data.content) if e.problem_id == uid("add")]
    assert examples[0].budget is not None
    other = examples[0].budget.model_copy(update={"model_calls": 99})

    assert len(preference_pairs(examples)) == 1
    assert preference_pairs([examples[0].model_copy(update={"budget": other}), examples[1]]) == []


def test_the_test_split_does_not_change_the_model(tmp_path: Path) -> None:
    changed = [*logs()[:2], run("held", "theorem h : True", ("induction", True, 1))]
    first = dataset(tmp_path / "a", *logs(), test_problems=(uid("held"),))
    second = dataset(tmp_path / "b", *changed, test_problems=(uid("held"),))

    for stage in Stage:
        assert fit(first, stage).model == fit(second, stage).model


@pytest.mark.parametrize(
    "prefix", ["", "@[simp] ", "private ", "/-- about a -/\n", "import Mathlib\n\n-- a\n"]
)
def test_the_theorem_name_and_comments_are_not_features(prefix: str) -> None:
    renamed = ADD.replace("theorem a ", "theorem other ")

    assert (features(prefix + ADD) == features(prefix + renamed)).all()
    assert (features("/- x -/ " + ADD) == features(ADD)).all()


def test_fewer_tokens_then_less_time_decide_and_missing_values_are_skipped(
    data: Dataset,
) -> None:
    first, second = [e for e in parse_examples(data.content) if e.problem_id == uid("mul")]

    def preferred(left: dict[str, int | None], right: dict[str, int | None]) -> list[str]:
        attempts = [
            e.model_copy(update={"resources": Resources.model_validate(used)})
            for e, used in ((first, left), (second, right))
        ]
        return [better for _, better, _ in preference_pairs(attempts)]

    cheap: dict[str, int | None] = {"input_tokens": 1, "output_tokens": 1, "duration_ms": 9}
    fast: dict[str, int | None] = {"input_tokens": 2, "output_tokens": 2, "duration_ms": 1}

    assert preferred(cheap, fast) == [first.strategy_id]
    assert preferred(fast, cheap) == [second.strategy_id]
    assert preferred(cheap | {"output_tokens": None}, fast) == [second.strategy_id]
    assert preferred(cheap, cheap) == []


def test_a_diverged_fit_is_refused(tmp_path: Path, data: Dataset) -> None:
    exported, output = tmp_path / "export", tmp_path / "out"
    export_version(data.manifest, FileSystemArtifactStore(tmp_path / "artifacts"), exported)
    command = ["run", str(exported), str(output), "--stage", "SUPERVISED", "--code-commit", COMMIT]

    with np.errstate(all="ignore"):
        assert main([*command, "--learning-rate", "1e5"]) == 1
    assert not output.exists()


def test_nothing_to_learn_and_changed_content_are_refused(tmp_path: Path, data: Dataset) -> None:
    failed = dataset(tmp_path / "f", run("add", ADD, ("induction", False, 1)))

    for stage in Stage:
        with pytest.raises(NoTrainingDataError):
            fit(failed, stage)
    with pytest.raises(ValueError, match="does not match"):
        fit(replace(data, content=data.content + b"\n"), Stage.SUPERVISED)


@pytest.mark.parametrize("stage", ["PREFERENCE", "REINFORCEMENT"])
def test_cli_trains_from_an_export_and_verifies(
    tmp_path: Path, data: Dataset, capsys: pytest.CaptureFixture[str], stage: str
) -> None:
    exported, output = tmp_path / "export", tmp_path / "out"
    export_version(data.manifest, FileSystemArtifactStore(tmp_path / "artifacts"), exported)

    assert load_export(exported) == (data.manifest, data.content)
    command = ["run", str(exported), str(output), "--stage", stage, "--code-commit", COMMIT]
    assert main([*command, "--epochs", "50"]) == 0
    assert main(["verify", str(output), str(exported)]) == 0
    assert "reproduced" in capsys.readouterr().out

    report = output / "report.json"
    written = report.read_bytes()
    report.write_bytes(written + b"\n")
    assert main(["verify", str(output), str(exported)]) == 1
    report.write_bytes(written)

    model = output / "model.json"
    model.write_bytes(model.read_bytes().replace(b"induction", b"tampered"))
    assert main(["verify", str(output), str(exported)]) == 1
    with (exported / "train.jsonl").open("ab") as file:
        file.write((exported / "test.jsonl").read_bytes())
    assert main(["verify", str(output), str(exported)]) == 1


def test_hyperparameters_are_checked() -> None:
    for values in ({"epochs": 0}, {"learning_rate": 0}, {"l2": float("inf")}):
        with pytest.raises(ValueError, match="Hyperparameters"):
            Hyperparameters.model_validate(values)
