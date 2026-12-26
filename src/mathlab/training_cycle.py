"""Controlled training cycles with replay and forgetting tests (ARCH §10.4 stage 4; F-12.11).

A cycle turns the next version of a replay dataset (F-12.07) into a candidate for the adoption
gate (F-12.13). The dataset is the replay: a version holds every marked attempt up to its time,
so the supervised ranker (F-12.09) is trained anew on old and new experience together. Tasks an
earlier version tested stay in the test split, which makes them the forgetting test.

``run_cycle`` measures the candidate and the active model on the test split of the new version:

* ``retention``: share of the old tasks solved before that are still solved,
* ``backward``: success rate on the old tasks after minus before the cycle (backward transfer),
* ``forward``: success rate of the active model on the new tasks, before it was trained on their
  version, minus that of a random order of the tactics it knows (forward transfer).

*Old* are the tasks the active model was adopted with. The cycle adopts nothing. Hand ``candidate``
and ``active_evaluation`` to ``PostgresModelRegistry.adopt``, whose gate rejects a candidate that
lost an old task. Its baseline is ``floor``: a candidate must solve more tasks than the rule that
always tries ``FIXED_CHOICE`` (ADR-0019), so a model that learned less than one tactic is not
adopted, not even as the first one. By how much is not tested for chance.

A task counts as solved if one of the first ``checks`` tactics of the model is recorded as verified
for it in the dataset. This replays verdicts of the checker and runs no Lean: a tactic nobody tried
counts as not solving, and the result says nothing about tasks without a verified attempt.
``checks`` is the budget of the evaluation, so the gate rejects a cycle that changes it. The default
is the first proposal alone: with three, the first model leaves too few tasks open for the gate to
ever adopt a better one (ADR-0019).

The gate wants a confidence interval over seeds (F-12.15). A cycle trains once per seed; the model
of the first seed is the candidate, the others show how much the training varies. The active model
is one fixed document that ranks deterministically, so its rate is the same for every seed. The gate
also compares both task by task (F-12.17), so a small test split adopts only a large lead.

``mathlab-cycle`` runs one cycle on an exported dataset, writes the candidate to a folder and enters
it in the registry (F-12.20). It does not call the gate.

``python -m mathlab.training_cycle`` splits one exported dataset into blocks of tasks, feeds them
to a chain of cycles and does the same without replay, where a cycle only sees its own block.

The models come from recorded solutions, so no agent may use one in ``BLIND_REDISCOVERY``.
"""

import argparse
import json
import re
import sys
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4, uuid5

import psycopg
from pydantic import BaseModel, ConfigDict, Field

from mathlab.benchmarks.benchmark_metrics import (
    BenchmarkReport,
    Cost,
    Sample,
    SampleOutcome,
    pass_at_k,
    report,
)
from mathlab.benchmarks.comparison import ComparisonReport, SeededReport, TaskComparison
from mathlab.benchmarks.golden_suite import Baseline
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.entities import EvaluationRun
from mathlab.core.settings import database_url, process_environment
from mathlab.model_registry import (
    ActiveEvaluation,
    ModelEvaluation,
    PostgresModelRegistry,
    RegisteredModel,
    adoption_gate,
)
from mathlab.problems.leakage import DatasetSplit
from mathlab.replay_buffer import Dataset, DatasetManifest, parse_examples
from mathlab.storage.artifacts import artifact_ref
from mathlab.storage.migrations import SchemaVersionError
from mathlab.training import (
    TACTIC_HEAD,
    Hyperparameters,
    Model,
    NoTrainingDataError,
    Stage,
    Trained,
    load_export,
    supervised_cases,
    train,
    write_run,
)

CHECKS = 1
"""Tactics a model may try per task (ADR-0019)."""
FIXED_CHOICE = "by grind"
"""The tactic of the rule every candidate must beat (ADR-0019)."""
SEEDS = (0, 1, 2, 3, 4)
"""Training seeds of a cycle; the first one makes the candidate."""
_THEOREM = re.compile(r"\b(?:theorem|lemma)\s+([^\s(:{\[]+)")


def registry_of(checks: int) -> str:
    """The registry of rankers measured with ``checks``; a registry keeps its budget."""
    return f"tactic-ranker-top{checks}"


def budget_of(checks: int) -> AttemptBudget:
    """The budget of an evaluation: every tactic the model proposes counts as one model call."""
    return AttemptBudget(model_calls=checks, tokens=None, runtime_seconds=0)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Transfer(_Frozen):
    """What a cycle did to old and new tasks; a value is ``None`` if no task supports it."""

    old_tasks: int = Field(ge=0)
    new_tasks: int = Field(ge=0)
    retention: float | None = Field(ge=0, le=1)
    backward: float | None = Field(ge=-1, le=1)
    forward: float | None = Field(ge=-1, le=1)
    forgotten: tuple[str, ...]
    """Old tasks solved before and not any more."""


def transfer(
    before: Mapping[str, bool],
    after: Mapping[str, bool],
    old: Collection[str],
    chance: Mapping[str, float],
) -> Transfer:
    """Compare the outcomes of the same tasks before and after a cycle.

    Args:
        before: Solved or not per task, with the model the cycle started from.
        after: The same with the new model.
        old: The tasks that were tested before the cycle; all others are new.
        chance: Success rate of a random order per new task.

    Raises:
        ValueError: The tasks differ, or an old task was not measured.
    """
    if set(before) != set(after) or not set(old) <= set(after):
        raise ValueError("both models must be measured on the same tasks, all old ones included")
    old_tasks = sorted(old)
    new_tasks = sorted(set(after) - set(old))
    solved = [task for task in old_tasks if before[task]]
    forgotten = tuple(task for task in solved if not after[task])
    return Transfer(
        old_tasks=len(old_tasks),
        new_tasks=len(new_tasks),
        retention=1 - len(forgotten) / len(solved) if solved else None,
        backward=_mean([after[t] - before[t] for t in old_tasks]),
        forward=_mean([before[t] - chance[t] for t in new_tasks]),
        forgotten=forgotten,
    )


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _solving(dataset: Dataset) -> dict[str, set[str]]:
    """The tactics recorded as verified per test task."""
    found: dict[str, set[str]] = {task: set() for task in dataset.manifest.split.test}
    for example in parse_examples(dataset.content):
        if example.task_id in found:
            found[example.task_id] |= {t for _, t in supervised_cases([example], TACTIC_HEAD)}
    return found


@dataclass(frozen=True)
class Evaluated:
    """The evaluation the gate reads and the run it names."""

    run: EvaluationRun
    evaluation: ModelEvaluation


def evaluate(model: bytes, dataset: Dataset, *, checks: int, now: datetime) -> Evaluated:
    """Measure a model document on the test split of ``dataset`` with recorded verdicts.

    Raises:
        ValueError: The test split is empty, ``checks`` is not positive or the model ranks no
            tactics.
    """
    if checks < 1:
        raise ValueError(f"checks must be >= 1, got {checks}")
    split = dataset.manifest.split
    if not split.test:
        raise ValueError(f"version {split.version} of {split.name} has no test task")
    ranker = Model.model_validate_json(model)
    if TACTIC_HEAD not in ranker.heads:
        raise ValueError("the model ranks no tactics")
    statements = {e.task_id: e.lean_code for e in parse_examples(dataset.content)}
    outcomes: dict[str, bool] = {}
    calls: dict[str, int] = {}
    for task, tactics in _solving(dataset).items():
        proposed = ranker.rank(TACTIC_HEAD, statements[task])[:checks]
        hits = [place for place, tactic in enumerate(proposed, 1) if tactic in tactics]
        outcomes[task] = bool(hits)
        calls[task] = hits[0] if hits else len(proposed)
    measured = report(
        [
            Sample(
                problem_id=uuid5(UUID(int=0), task),  # a problem may have several tasks
                budget=budget_of(checks),
                outcome=SampleOutcome.SOLVED if solved else SampleOutcome.FAILED,
                runtime_seconds=0,
                cost=Cost(model_calls=calls[task], tokens=None, runtime_seconds=0),
            )
            for task, solved in outcomes.items()
        ]
    )
    run = EvaluationRun(
        id=uuid4(),
        version=1,
        created_at=now,
        benchmark_id=split.name,
        benchmark_version=f"v{split.version}",
        configuration={
            "model": artifact_ref(model),
            "dataset": dataset.manifest.content,
            "split": split.split_hash,
            "checks": checks,
            "source": "recorded verdicts",
        },
        metrics=measured.model_dump(mode="json"),
    )
    return Evaluated(
        run=run,
        evaluation=ModelEvaluation(
            evaluation_run_id=run.id,
            test_split_hash=split.split_hash,
            report=measured,
            outcomes=outcomes,
        ),
    )


@dataclass(frozen=True)
class ActiveModel:
    """The active registry entry and its model document."""

    entry: RegisteredModel
    model: bytes


@dataclass(frozen=True)
class Cycle:
    """A candidate and everything the gate needs to judge it."""

    trained: Trained
    candidate: RegisteredModel
    evaluation_runs: tuple[EvaluationRun, ...]
    """The candidate, the other seeds in their order, then the active model."""
    active_evaluation: ActiveEvaluation | None
    """The active model on the test split of this cycle."""
    transfer: Transfer | None
    """``None`` in the first cycle."""
    floor: Baseline
    """What ``FIXED_CHOICE`` solves on the test split of this cycle; the baseline of the gate."""


def run_cycle(
    dataset: Dataset,
    active: ActiveModel | None,
    *,
    code_commit: str,
    seeds: Sequence[int] = SEEDS,
    now: datetime,
    registry: str | None = None,
    checks: int = CHECKS,
    hyperparameters: Hyperparameters | None = None,
) -> Cycle:
    """Train on ``dataset`` with every seed and compare the result with the active model.

    The candidate enters ``registry``, by default ``registry_of(checks)``.

    Raises:
        ValueError: There are fewer than two seeds or one comes twice, the document is not that of
            the active entry, the entry has no outcomes per task or the new version no longer
            tests all of them, or see ``evaluate``.
        NoTrainingDataError: The training split holds no verified tactic.
    """
    if len(seeds) < 2 or len(set(seeds)) != len(seeds):
        raise ValueError(f"need at least two different seeds, got {list(seeds)}")
    manifest = dataset.manifest
    models = [
        train(
            Stage.SUPERVISED,
            manifest,
            dataset.content,
            code_commit=code_commit,
            seed=seed,
            hyperparameters=hyperparameters,
        )
        for seed in seeds
    ]
    registry = registry or registry_of(checks)
    trained = models[0]
    if TACTIC_HEAD not in trained.report.train_cases:
        raise NoTrainingDataError("the training split holds no verified tactic")
    measured = [evaluate(model.model, dataset, checks=checks, now=now) for model in models]
    runs = tuple(item.run for item in measured)
    after = _repeated(measured[0], seeds, [item.evaluation.report for item in measured])
    candidate = RegisteredModel.create(
        registry=registry,
        provider="mathlab",
        name=f"{registry}-supervised",
        model_version=f"{manifest.name}-v{manifest.version}-s{seeds[0]}",
        code_commit=code_commit,
        split=manifest.split,
        evaluation=after,
        registered_at=now,
        parameters={
            "model": trained.report.model,
            "checks": checks,
            "seeds": list(seeds),
            "training": trained.report.run.model_dump(mode="json"),
        },
    )
    if active is None:
        return Cycle(trained, candidate, runs, None, None, floor_of(dataset, checks))
    if active.entry.parameters.get("model") != artifact_ref(active.model):
        raise ValueError("the model document is not that of the active entry")
    adopted = active.entry.evaluation.outcomes
    if adopted is None:
        raise ValueError("the active entry has no outcomes per task")
    before = evaluate(active.model, dataset, checks=checks, now=now)
    again = _repeated(before, seeds, [before.evaluation.report] * len(seeds))
    return Cycle(
        trained=trained,
        candidate=candidate,
        evaluation_runs=(*runs, before.run),
        active_evaluation=ActiveEvaluation(model_id=active.entry.model_id, **dict(again)),
        transfer=transfer(
            _outcomes(again), _outcomes(after), adopted, _chance(dataset, active.model, checks)
        ),
        floor=floor_of(dataset, checks),
    )


def floor_of(dataset: Dataset, checks: int) -> Baseline:
    """The success rate of always trying ``FIXED_CHOICE``, which a candidate must exceed.

    It is 0 if no test task has a recorded success of that tactic, also if nobody tried it.
    """
    solving = _solving(dataset)
    return Baseline(
        benchmark_version=f"v{dataset.manifest.version}",
        tasks=dataset.manifest.split.test,
        samples=1,
        budget=budget_of(checks),
        success_rate=sum(FIXED_CHOICE in tactics for tactics in solving.values()) / len(solving),
        pass_at_k={},
        exceed=True,
    )


def _repeated(
    first: Evaluated, seeds: Sequence[int], reports: Sequence[BenchmarkReport]
) -> ModelEvaluation:
    """The evaluation of ``first`` together with the reports of all seeds."""
    repeats = tuple(
        SeededReport(seed=seed, report=item) for seed, item in zip(seeds, reports, strict=True)
    )
    return ModelEvaluation(**(dict(first.evaluation) | {"repeats": repeats}))


def _outcomes(evaluation: ModelEvaluation) -> dict[str, bool]:
    assert evaluation.outcomes is not None  # set by ``evaluate``
    return evaluation.outcomes


def _chance(dataset: Dataset, model: bytes, checks: int) -> dict[str, float]:
    """Success rate per test task of a random order of the tactics ``model`` knows."""
    known = set(Model.model_validate_json(model).heads[TACTIC_HEAD].labels)
    tried = min(checks, len(known))
    return {
        task: pass_at_k(len(known), len(tactics & known), tried)
        for task, tactics in _solving(dataset).items()
    }


# --- a sequence of cycles from one dataset ----------------------------------------------------


class CycleRecord(_Frozen):
    """One cycle of a sequence."""

    block: str
    train_tasks: int
    test_tasks: int
    solved: dict[str, int]
    """Solved test tasks of the candidate per block seen so far."""
    fixed_choice: int
    """Test tasks ``FIXED_CHOICE`` solves; a candidate must solve more."""
    transfer: Transfer | None
    comparison: ComparisonReport | None
    """The candidate against the active model over the seeds."""
    task_comparison: TaskComparison | None
    """The candidate against the active model task by task."""
    adopted: bool
    reasons: tuple[str, ...]


class SequenceReport(_Frozen):
    """The same blocks with and without replay."""

    dataset: str
    """Content of the dataset the blocks were taken from."""
    code_commit: str
    """Commit of the training code, as given by the caller."""
    checks: int
    seeds: tuple[int, ...]
    test_tasks: dict[str, int]
    """Test tasks per block."""
    with_replay: tuple[CycleRecord, ...]
    without_replay: tuple[CycleRecord, ...]


def blocks_of(dataset: Dataset, prefixes: Sequence[str]) -> dict[str, str]:
    """The block of every task: the first prefix its theorem name starts with.

    Raises:
        ValueError: A task fits no prefix.
    """
    found: dict[str, str] = {}
    for example in parse_examples(dataset.content):
        match = _THEOREM.search(example.lean_code)
        name = match.group(1) if match else ""
        block = next((prefix for prefix in prefixes if name.startswith(prefix)), None)
        if block is None:
            raise ValueError(f"theorem {name!r} belongs to no block")
        found[example.task_id] = block
    return found


def version_of(
    dataset: Dataset, version: int, train_tasks: Collection[str], test_tasks: Collection[str]
) -> Dataset:
    """A dataset with only the given tasks, each on the side it has in ``dataset``.

    Whole tasks are left out and none changes its side, so the parts stay free of leaks.
    """
    split = dataset.manifest.split
    if not (set(train_tasks) <= set(split.train) and set(test_tasks) <= set(split.test)):
        raise ValueError("a task may not change its side of the split")
    kept = {*train_tasks, *test_tasks}
    lines = [line for line in dataset.content.split(b"\n") if line]
    pairs = [
        (line, example)
        for line, example in zip(lines, parse_examples(dataset.content), strict=True)
        if example.task_id in kept
    ]
    content = b"".join(line + b"\n" for line, _ in pairs)
    changed = {
        "version": version,
        "split": DatasetSplit.create(
            name=split.name,
            strategy=split.strategy,
            train=train_tasks,
            test=test_tasks,
            version=version,
        ),
        "content": artifact_ref(content),
        "examples": len(pairs),
        "sft_examples": sum(example.sft_eligible for _, example in pairs),
    }
    fields = {name: getattr(dataset.manifest, name) for name in DatasetManifest.model_fields}
    return Dataset(DatasetManifest(**(fields | changed)), content)


def run_sequence(
    dataset: Dataset,
    prefixes: Sequence[str],
    *,
    code_commit: str,
    seeds: Sequence[int] = SEEDS,
    checks: int = CHECKS,
    now: datetime | None = None,
) -> SequenceReport:
    """Feed the blocks in the order of ``prefixes`` to two chains of cycles.

    Both chains test on every block seen so far. A rejected candidate leaves the active model in
    place, as in the registry.
    """
    when = now or datetime.now(UTC)
    block = blocks_of(dataset, prefixes)
    split = dataset.manifest.split

    def chain(replay: bool) -> tuple[CycleRecord, ...]:
        active: ActiveModel | None = None
        records: list[CycleRecord] = []
        for number, prefix in enumerate(prefixes, 1):
            seen = prefixes[:number]
            part = version_of(
                dataset,
                number,
                [t for t in split.train if block[t] in (seen if replay else (prefix,))],
                [t for t in split.test if block[t] in seen],
            )
            cycle = run_cycle(
                part, active, code_commit=code_commit, seeds=seeds, checks=checks, now=when
            )
            decision = adoption_gate(
                cycle.candidate,
                active.entry if active else None,
                cycle.floor,
                (),
                when,
                active_evaluation=cycle.active_evaluation,
            )
            outcomes = _outcomes(cycle.candidate.evaluation)
            records.append(
                CycleRecord(
                    block=prefix,
                    train_tasks=len(part.manifest.split.train),
                    test_tasks=len(outcomes),
                    solved={
                        p: sum(ok for t, ok in outcomes.items() if block[t] == p) for p in seen
                    },
                    fixed_choice=round(cycle.floor.success_rate * len(outcomes)),
                    transfer=cycle.transfer,
                    comparison=decision.comparison,
                    task_comparison=decision.task_comparison,
                    adopted=decision.passed,
                    reasons=decision.reasons,
                )
            )
            if decision.passed:
                active = ActiveModel(cycle.candidate, cycle.trained.model)
        return tuple(records)

    return SequenceReport(
        dataset=dataset.manifest.content,
        code_commit=code_commit,
        checks=checks,
        seeds=tuple(seeds),
        test_tasks={p: sum(block[t] == p for t in split.test) for p in prefixes},
        with_replay=chain(True),
        without_replay=chain(False),
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run a sequence and write its report; returns the exit code (1 on an error)."""
    parser = argparse.ArgumentParser(
        prog="mathlab.training_cycle", description=(__doc__ or "").splitlines()[0]
    )
    parser.add_argument("dataset", type=Path, help="folder of mathlab-replay export")
    parser.add_argument("output", type=Path, help="JSON file that does not exist yet")
    parser.add_argument(
        "--block",
        action="append",
        required=True,
        help="prefix of theorem names, repeated in the order of the cycles; '' takes the rest",
    )
    parser.add_argument("--code-commit", required=True)
    parser.add_argument(
        "--seed",
        type=int,
        action="append",
        help=f"training seed, repeated; the first makes the candidate (default: {SEEDS})",
    )
    parser.add_argument("--checks", type=int, default=CHECKS)
    args = parser.parse_args(argv)
    try:
        result = run_sequence(
            Dataset(*load_export(args.dataset)),
            args.block,
            code_commit=args.code_commit,
            seeds=args.seed or SEEDS,
            checks=args.checks,
        )
        with args.output.open("x", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(result.model_dump(mode="json"), indent=1) + "\n")
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    for name, records in (
        ("with replay", result.with_replay),
        ("without replay", result.without_replay),
    ):
        for record in records:
            print(
                f"{name}, {record.block or 'rest'}: {'adopted' if record.adopted else 'rejected'}"
            )
    return 0


# --- one cycle into the registry ----------------------------------------------------------------


class CycleReport(_Frozen):
    """``cycle.json``: the registry entry and what the gate and the caller need beside it."""

    candidate: RegisteredModel
    evaluation_runs: tuple[EvaluationRun, ...]
    active_evaluation: ActiveEvaluation | None
    transfer: Transfer | None
    floor: Baseline


def _active_model(entry: RegisteredModel | None, folder: Path | None) -> ActiveModel | None:
    """The active entry with its document, which the registry does not hold."""
    if entry is None:
        if folder is not None:
            raise ValueError("the registry has no active model, leave out --active")
        return None
    if folder is None:
        raise ValueError(
            f"model {entry.model_id} is active in {entry.registry},"
            " name the folder with its model.json with --active"
        )
    return ActiveModel(entry, (folder / "model.json").read_bytes())


def register_main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    """Entry point of ``mathlab-cycle``; returns the exit code (1 on an error).

    The files are written before the entry, so no entry lacks its model document.
    """
    env = process_environment() if env is None else env
    parser = argparse.ArgumentParser(
        prog="mathlab-cycle",
        description="Run one training cycle and enter its candidate in the model registry.",
    )
    parser.add_argument("dataset", type=Path, help="folder of mathlab-replay export")
    parser.add_argument("output", type=Path, help="folder that does not exist yet")
    parser.add_argument("--code-commit", required=True)
    parser.add_argument(
        "--seed",
        type=int,
        action="append",
        help=f"training seed, repeated; the first makes the candidate (default: {SEEDS})",
    )
    parser.add_argument("--checks", type=int, default=CHECKS)
    parser.add_argument("--registry", help="default: tactic-ranker-top<checks>")
    parser.add_argument("--active", type=Path, help="folder with model.json of the active model")
    args = parser.parse_args(argv)
    try:
        registry = PostgresModelRegistry(database_url(env))
        if args.output.exists():
            raise FileExistsError(f"{args.output} exists already")
        dataset = Dataset(*load_export(args.dataset))
        registry.migrate()
        name = args.registry or registry_of(args.checks)
        cycle = run_cycle(
            dataset,
            _active_model(registry.active(name), args.active),
            code_commit=args.code_commit,
            seeds=args.seed or SEEDS,
            now=datetime.now(UTC),
            registry=name,
            checks=args.checks,
        )
        written = CycleReport(
            candidate=cycle.candidate,
            evaluation_runs=cycle.evaluation_runs,
            active_evaluation=cycle.active_evaluation,
            transfer=cycle.transfer,
            floor=cycle.floor,
        )
        write_run(args.output, cycle.trained)
        (args.output / "cycle.json").write_text(
            json.dumps(written.model_dump(mode="json"), indent=1) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        registry.register(cycle.candidate)
    except (OSError, SchemaVersionError, ValueError, psycopg.Error) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    measured = cycle.candidate.evaluation.report
    print(
        f"registered in {name}, not adopted: solves {measured.solved_problems} of"
        f" {measured.problems} test tasks, {FIXED_CHOICE!r} alone"
        f" {round(cycle.floor.success_rate * measured.problems)}"
    )
    print(f"model_id: {cycle.candidate.model_id}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
