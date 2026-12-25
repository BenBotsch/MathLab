"""Training cycles, transfer measures and forgetting (F-12.11)."""

import re
from collections.abc import Mapping
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid5

import pytest

from mathlab.benchmarks.external_benchmarks import load_external
from mathlab.benchmarks.policy_baseline import REPORT_DIR as POLICY_DIR
from mathlab.core.status import VerificationStatus
from mathlab.knowledge.knowledge_ingest import structure_of
from mathlab.model_registry import GateDecision, adoption_gate
from mathlab.problems.golden import REPO_ROOT
from mathlab.replay_buffer import Dataset, Recipe, build_dataset, parse_examples
from mathlab.replay_marks import MARKED, replay_marks
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.testing.events import (
    Log,
    attempt_finished,
    attempt_started,
    step_proposed,
    step_verified,
)
from mathlab.training import NoTrainingDataError, Stage, load_export, train
from mathlab.training_cycle import (
    ActiveModel,
    Cycle,
    SequenceReport,
    blocks_of,
    evaluate,
    main,
    run_cycle,
    run_sequence,
    transfer,
    version_of,
)

NOW = datetime(2026, 12, 24, tzinfo=UTC)
COMMIT = "0" * 40
POLICY_DATA = POLICY_DIR / "dataset"
REPORTS = REPO_ROOT / "benchmarks" / "reports" / "forgetting-m4"
HELD_OUT = REPO_ROOT / "benchmarks" / "reports" / "gate-testset-m4"
BLOCKS = ("mathd_numbertheory", "mathd_algebra", "")
_NAME = re.compile(r"\btheorem\s+(\S+)")


def uid(text: str) -> UUID:
    return uuid5(UUID(int=0), text)


def solved_run(problem: str, statement: str, tactic: str) -> Log:
    """A run that proves ``statement`` with ``tactic``, marked for the replay buffer."""
    log = Log(uid(f"run {problem}"))
    attempt, step, result = (uid(f"{kind} {problem}") for kind in ("attempt", "step", "result"))
    log.add(
        "run.created",
        {
            "problem_id": str(uid(problem)),
            "title": problem,
            "mode": "ASSISTED_REDISCOVERY",
            "max_model_calls": 9,
            "max_runtime_seconds": 9,
            "statement_id": str(uid(f"statement {problem}")),
            "statement_hash": f"hash of {problem}",
            "lean_code": statement,
        },
    )
    log.add(
        "proof.attempt.started",
        attempt_started(
            attempt,
            problem_id=str(uid(problem)),
            formal_statement_id=str(uid(f"statement {problem}")),
        ),
    )
    log.add("proof.step.proposed", step_proposed(step, attempt, tactic=tactic))
    log.add("proof.step.verified", step_verified(step, result))
    log.add("proof.completed", {"attempt_id": str(attempt), "verification_result_id": str(result)})
    log.add("proof.attempt.finished", attempt_finished(attempt))
    for item in replay_marks(log.events):
        log.add(MARKED, item.model_dump(mode="json"))
    return log


OLD = {
    "old train": ("theorem a (n : Nat) : n + 0 = n", "by simp"),
    "old test": ("theorem b (n k : Nat) : n + k + 0 = n + k", "by simp"),
}
NEW = {
    **{
        f"new train {i}": (f"theorem c (n k : Nat) : n + k + {i} = k + n + {i}", "by omega")
        for i in range(1, 7)
    },
    **{
        f"new test {i}": (
            f"theorem d (n k m : Nat) : n + k + m + {i} = m + k + n + {i}",
            "by omega",
        )
        for i in range(1, 10)
    },
}


def version(
    tmp_path: Path, problems: Mapping[str, tuple[str, str]], parent: Dataset | None = None
) -> Dataset:
    """A dataset version built from events; problems named ``test`` are held out."""
    logs = [solved_run(name, *task) for name, task in problems.items()]
    store = FileSystemArtifactStore(tmp_path / "artifacts")
    store.put(b"", "text/plain")
    return build_dataset(
        "replay",
        {log.events[0].run_id: log.events for log in logs},
        Recipe(test_share=0, test_problems=tuple(sorted(uid(n) for n in problems if "test" in n))),
        store,
        NOW,
        None if parent is None else parent.manifest,
    )


def cycle(dataset: Dataset, active: ActiveModel | None = None, checks: int = 1) -> Cycle:
    return run_cycle(dataset, active, code_commit=COMMIT, seeds=(1, 2, 3), now=NOW, checks=checks)


def judge(result: Cycle, active: ActiveModel | None) -> GateDecision:
    return adoption_gate(
        result.candidate,
        active.entry if active else None,
        result.floor,
        (),
        NOW,
        active_evaluation=result.active_evaluation,
    )


@pytest.fixture
def first(tmp_path: Path) -> tuple[Dataset, ActiveModel]:
    data = version(tmp_path, OLD)
    result = cycle(data)
    assert result.transfer is None and judge(result, None).passed
    return data, ActiveModel(result.candidate, result.trained.model)


def test_the_gate_rejects_a_cycle_that_worsens_old_tasks(
    tmp_path: Path, first: tuple[Dataset, ActiveModel]
) -> None:
    """The acceptance criterion: the average rises, one old task is lost, the gate says no."""
    data, active = first
    result = cycle(version(tmp_path, OLD | NEW, data), active)
    old_task = data.manifest.split.test[0]

    assert result.active_evaluation is not None and result.transfer is not None
    gained = result.candidate.evaluation.report.success_rate
    assert gained > result.active_evaluation.report.success_rate
    assert (result.transfer.old_tasks, result.transfer.new_tasks) == (1, 9)
    assert (result.transfer.retention, result.transfer.backward) == (0.0, -1.0)
    assert result.transfer.forgotten == (old_task,)
    assert judge(result, active).reasons == (f"1 old tasks are no longer solved: {old_task}",)


def test_a_cycle_that_keeps_old_tasks_and_gains_new_ones_passes(tmp_path: Path) -> None:
    old = {
        "old train": OLD["old train"],
        "old test": ("theorem b (n : Nat) : n * 1 + 0 = n", "by simp"),
    }
    data = version(tmp_path, old)
    start = cycle(data)
    active = ActiveModel(start.candidate, start.trained.model)
    more = {
        f"more train {i}": (f"theorem f (n : Nat) : n * 1 + 0 * {i} = n", "by simp")
        for i in range(1, 5)
    }
    result = cycle(version(tmp_path, old | more | NEW, data), active)

    assert result.transfer is not None and result.active_evaluation is not None
    assert (result.transfer.retention, result.transfer.backward) == (1.0, 0.0)
    assert result.transfer.forward == 0.0  # the active model knows no tactic of the new tasks
    assert judge(result, active).passed
    runs = [run.id for run in result.evaluation_runs]
    assert len(set(runs)) == 4  # three seeds and the active model
    assert (runs[0], runs[-1]) == (
        result.candidate.evaluation.evaluation_run_id,
        result.active_evaluation.evaluation_run_id,
    )
    tasks = judge(result, active).task_comparison
    assert tasks is not None and (tasks.tasks, tasks.only_a, tasks.only_b) == (10, 9, 0)
    comparison = judge(result, active).comparison
    assert comparison is not None and (comparison.a.seeds, comparison.b.seeds) == (3, 3)
    assert comparison.b.std == 0  # the active model is one fixed document


def test_a_gain_on_three_tasks_is_not_enough(tmp_path: Path) -> None:
    few = {name: task for name, task in NEW.items() if name[:8] != "new test" or name[-1] in "12"}
    old = {
        "old train": OLD["old train"],
        "old test": ("theorem b (n k : Nat) : n + k = k + n", "by omega"),
    }
    data = version(tmp_path, old)
    start = cycle(data)
    active = ActiveModel(start.candidate, start.trained.model)
    result = cycle(version(tmp_path, old | few, data), active)
    (reason,) = judge(result, active).reasons
    assert reason.startswith("the lead may be chance: 3 tasks solved only by the candidate, 0 only")


@pytest.mark.parametrize(
    ("tactics", "floor", "reasons"),
    [
        (("by simp", "by simp", "by simp"), 0.0, ()),
        (("by simp", "by simp", "by grind"), 0.5, ("success rate 0.500 only equals the baseline",)),
        (("by simp", "by grind", "by grind"), 1.0, ("success rate 0.000 below baseline 1.000",)),
    ],
)
def test_even_the_first_model_must_beat_the_fixed_choice(
    tmp_path: Path, tactics: tuple[str, str, str], floor: float, reasons: tuple[str, ...]
) -> None:
    statements = {
        "old train": "theorem a (n : Nat) : n + 0 = n",
        "old test 1": "theorem b (n k : Nat) : n + k + 0 = n + k",
        "old test 2": "theorem c (n k m : Nat) : n + k + m + 0 = n + k + m",
    }
    tasks = zip(statements.items(), tactics, strict=True)
    result = cycle(version(tmp_path, {name: (code, tactic) for (name, code), tactic in tasks}))
    assert result.floor.success_rate == floor
    assert judge(result, None).reasons == reasons


def test_every_seed_is_trained_and_the_first_makes_the_candidate(
    first: tuple[Dataset, ActiveModel],
) -> None:
    data, _ = first
    result = cycle(data)
    assert result.trained.report.run.seed == 1
    assert [repeat.seed for repeat in result.candidate.evaluation.repeats] == [1, 2, 3]
    assert result.candidate.parameters["seeds"] == [1, 2, 3]
    assert result.candidate.registry == "tactic-ranker-top1"
    assert cycle(data, checks=3).candidate.registry == "tactic-ranker-top3"
    assert len({str(run.configuration["model"]) for run in result.evaluation_runs}) == 3
    for seeds in ((1,), (1, 1)):
        with pytest.raises(ValueError, match="two different seeds"):
            run_cycle(data, None, code_commit=COMMIT, seeds=seeds, now=NOW)


def test_more_checks_do_not_hide_a_lost_task(
    tmp_path: Path, first: tuple[Dataset, ActiveModel]
) -> None:
    data, active = first
    more = version(tmp_path, OLD | NEW, data)
    with pytest.raises(ValueError, match="registries differ"):
        judge(cycle(more, active, checks=2), active)
    result = run_cycle(
        more,
        active,
        code_commit=COMMIT,
        seeds=(1, 2, 3),
        now=NOW,
        checks=2,
        registry=active.entry.registry,
    )
    assert result.transfer is not None and result.transfer.forgotten == ()
    assert judge(result, active).reasons == (
        "candidate and active model were measured with different budgets",
    )


def test_transfer_measures_follow_their_definitions() -> None:
    before = {"a": True, "b": True, "c": False, "x": True, "y": False}
    after = {"a": True, "b": False, "c": True, "x": True, "y": True}
    result = transfer(before, after, ["a", "b", "c"], {"x": 0.25, "y": 0.25})

    assert (result.retention, result.backward, result.forward) == (0.5, 0.0, 0.25)
    assert result.forgotten == ("b",)
    alone = transfer({"a": False}, {"a": True}, ["a"], {})
    assert (alone.retention, alone.backward, alone.forward) == (None, 1.0, None)
    with pytest.raises(ValueError, match="same tasks"):
        transfer(before, {"a": True}, ["a"], {})
    with pytest.raises(ValueError, match="same tasks"):
        transfer({"a": True}, {"a": True}, ["a", "gone"], {})


def test_the_active_model_is_only_measured_with_its_own_document(
    first: tuple[Dataset, ActiveModel],
) -> None:
    data, active = first
    other = train(Stage.SUPERVISED, data.manifest, data.content, code_commit=COMMIT, seed=9)
    with pytest.raises(ValueError, match="not that of the active entry"):
        cycle(data, ActiveModel(active.entry, other.model))
    bare = active.entry.evaluation.model_copy(update={"outcomes": None})
    entry = active.entry.model_copy(update={"evaluation": bare})
    with pytest.raises(ValueError, match="no outcomes per task"):
        cycle(data, ActiveModel(entry, active.model))


def test_nothing_to_test_or_to_learn_is_refused(
    tmp_path: Path, first: tuple[Dataset, ActiveModel]
) -> None:
    data, active = first
    with pytest.raises(ValueError, match="checks"):
        evaluate(active.model, data, checks=0, now=NOW)
    with pytest.raises(ValueError, match="ranks no tactics"):
        evaluate(b'{"heads":{}}', data, checks=1, now=NOW)
    with pytest.raises(ValueError, match="no test task"):
        cycle(version(tmp_path, {"old train": OLD["old train"]}))
    with pytest.raises(NoTrainingDataError):
        cycle(version(tmp_path, {"old test": OLD["old test"]}))


def test_a_part_of_a_dataset_keeps_the_sides_of_its_split(
    first: tuple[Dataset, ActiveModel],
) -> None:
    data, _ = first
    split = data.manifest.split
    part = version_of(data, 7, [], split.test)
    assert (part.manifest.version, part.manifest.examples) == (7, 1)
    with pytest.raises(ValueError, match="change its side"):
        version_of(data, 7, split.test, [])


@pytest.mark.parametrize("checks", [1, 3])
@pytest.mark.parametrize(
    ("reports", "data"), [(REPORTS, POLICY_DATA), (HELD_OUT, HELD_OUT / "dataset")]
)
def test_the_committed_report_follows_from_its_dataset(
    reports: Path, data: Path, checks: int
) -> None:
    written = (reports / f"checks-{checks}.json").read_bytes()
    stored = SequenceReport.model_validate_json(written)
    again = run_sequence(
        Dataset(*load_export(data)),
        BLOCKS,
        code_commit=stored.code_commit,
        seeds=stored.seeds,
        checks=checks,
        now=NOW,
    )
    assert again == stored


def test_the_held_out_dataset_tests_on_the_upstream_test_subset() -> None:
    manifest, content = load_export(HELD_OUT / "dataset")
    tasks = {task.id: task for task in load_external("minif2f").tasks}
    code = {e.task_id: e.lean_code for e in parse_examples(content)}

    def names(ids: tuple[str, ...]) -> list[str]:
        return [match.group(1) for t in ids if (match := _NAME.search(code[t]))]

    def bare(ids: tuple[str, ...]) -> set[str]:
        """The statements without the theorem name, the only thing that may hide a twin."""
        return {" ".join(_NAME.sub("theorem", code[task]).split()) for task in ids}

    def structures(names: list[str]) -> set[str]:
        """Without the ``open`` lines, which the fingerprint parser cannot read."""
        found = set()
        for name in names:
            with suppress(ValueError):
                found.add(structure_of(tasks[name].lean_statement))
        return found

    trained, tested = names(manifest.split.train), names(manifest.split.test)
    assert {tasks[name].subset for name in trained} == {"valid"}
    assert {tasks[name].subset for name in tested} == {"test"}
    assert len(tested) >= 56
    assert structures(trained) and structures(tested)
    assert not structures(trained) & structures(tested)
    assert not bare(manifest.split.train) & bare(manifest.split.test)
    assert all(
        e.verification_status is VerificationStatus.VERIFIED for e in parse_examples(content)
    )


@pytest.mark.parametrize(("checks", "unsolved"), [(1, 19), (3, 3)])
def test_the_gate_can_only_adopt_a_successor_with_one_check(checks: int, unsolved: int) -> None:
    """It wants at least six tasks that the active model leaves unsolved (F-12.17, ADR-0019)."""
    dataset = Dataset(*load_export(HELD_OUT / "dataset"))
    block = blocks_of(dataset, BLOCKS)
    split = dataset.manifest.split
    first = [task for task in split.train if block[task] == BLOCKS[0]]
    part = version_of(dataset, 1, first, split.test)
    model = train(Stage.SUPERVISED, part.manifest, part.content, code_commit=COMMIT, seed=0).model

    outcomes = evaluate(model, dataset, checks=checks, now=NOW).evaluation.outcomes

    assert outcomes is not None
    assert sum(not solved for solved in outcomes.values()) == unsolved


def test_cli_writes_a_report_once_and_names_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "report.json"
    command = [str(POLICY_DATA), str(out), "--code-commit", COMMIT, "--seed", "3", "--seed", "4"]
    assert main([*command, "--block", "mathd_algebra"]) == 1
    assert "belongs to no block" in capsys.readouterr().err
    assert not out.exists()

    blocks = [part for prefix in BLOCKS for part in ("--block", prefix)]
    assert main([*command, *blocks]) == 0
    assert "without replay, mathd_algebra: rejected" in capsys.readouterr().out
    written = SequenceReport.model_validate_json(out.read_bytes())
    assert (written.checks, written.seeds) == (1, (3, 4))
    assert main([*command, *blocks]) == 1  # never overwrites
