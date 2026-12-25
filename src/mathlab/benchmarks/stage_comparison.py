"""Stage 3 against stage 1 and tactic frequency on recorded Lean verdicts (ARCH §10.4; F-12.21).

``collect`` tries every script of :data:`SCRIPTS` on miniF2F: the closing tactics of the policy
baseline (F-12.02) and scripts of two tactics, whose first one only changes the state. A screening
finds the tasks some script may close. On these the trusted checker then judges **every** script,
so the dataset holds the failures as well, and the Lean REPL adds the feedback per tactic
(F-12.06). The validation subset is for training, the test subset is held out (F-12.18).

``measure`` runs no Lean. It trains stage 1 (``SUPERVISED``) and stage 3 (``REINFORCEMENT``) on
the training split, once per seed, and compares on the test split:

* scripts: a policy solves a task if one of its first ``checks`` scripts was verified for it. The
  baselines are the order by successes in training, the fixed choice of ADR-0019 and the expected
  value of a random order.
* goals: in how many proof states, from which an accepted script went on, the first tactic of the
  policy belongs to such a script. Only stage 3 ranks tactics for a state, so the only baseline is
  the frequency.

The policies come from recorded solutions, so no agent may use one in ``BLIND_REDISCOVERY``.
"""

import argparse
import asyncio
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mathlab.benchmarks.comparison import TaskComparison, compare_tasks
from mathlab.benchmarks.external_benchmarks import load_external
from mathlab.benchmarks.golden_suite import confirm_source
from mathlab.benchmarks.policy_baseline import (
    ACTIONS,
    SCREEN_LIMITS,
    Order,
    _checker,
    bind_work,
    disjoint_from,
    frequency_order,
    held_out_recipe,
    outcomes,
    random_success,
    screen,
    screen_all,
    training_stream,
)
from mathlab.core.contracts import VerificationEngine
from mathlab.core.event import EventEnvelope
from mathlab.core.status import VerificationStatus
from mathlab.core.target import ConfirmedStatement
from mathlab.datasets import MEDIA_TYPE, export_version
from mathlab.engines.lean_repl import LeanReplEngine
from mathlab.engines.verification_archive import docker_image_id
from mathlab.orchestrator import Agent
from mathlab.problems.golden import GOLDEN_M1, REPO_ROOT, load_golden
from mathlab.reinforcement import Transition, goal_transitions
from mathlab.replay_buffer import Dataset, ReplayExample, build_dataset, parse_examples
from mathlab.reward import DEFAULT_REWARD, RewardConfig
from mathlab.storage.artifacts import ArtifactStore
from mathlab.tactic_signals import TacticReplayer, checked_steps
from mathlab.training import (
    GOAL_TACTIC_HEAD,
    TACTIC_HEAD,
    Model,
    Stage,
    load_export,
    supervised_cases,
    train,
)

DATASET_NAME = "stage-minif2f"
REPORT_DIR = REPO_ROOT / "benchmarks" / "reports" / "stage-comparison-m4"
OPENERS = ("norm_num at *", "ring_nf at *", "field_simp")
CLOSERS = ("linarith", "nlinarith", "omega", "grind")
SCRIPTS = (*ACTIONS, *(f"by\n  {first}\n  {last}" for first in OPENERS for last in CLOSERS))
"""Fixed before the first measurement, like seeds and budgets."""
SEEDS = (0, 1, 2, 3, 4)
CHECKS = (1, 3)
"""Scripts per task: the budget of the gate (ADR-0019) and that of the policy baseline."""
FIXED_CHOICE = "by grind"
_REPL_TASKS = 20
"""The REPL keeps every proof state, so it is replaced after this many tasks."""


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# --- data -------------------------------------------------------------------------------------


def interactions(
    title: str,
    target: ConfirmedStatement,
    script: str,
    checker: VerificationEngine,
    verifier: Agent,
    replay: Callable[[list[EventEnvelope]], Iterable[EventEnvelope]],
) -> list[EventEnvelope]:
    """The events of one judged script, followed by the feedback ``replay`` gives on it."""
    events = training_stream(title, target, script, checker, verifier)
    return [*events, *replay(events)]


def replay_with(
    replayer: TacticReplayer, store: ArtifactStore, runner: asyncio.Runner
) -> Callable[[list[EventEnvelope]], list[EventEnvelope]]:
    """Feedback per tactic as events that continue the given ones.

    Steps the REPL could not replay get none; ``Coverage`` counts them.
    """

    def replay(events: list[EventEnvelope]) -> list[EventEnvelope]:
        result = runner.run(replayer.replay(checked_steps(events, store)))
        return [
            EventEnvelope.model_validate(
                draft.model_dump() | {"sequence": events[-1].sequence + place}
            )
            for place, draft in enumerate(result.drafts, 1)
        ]

    return replay


# --- measurement ------------------------------------------------------------------------------


class Coverage(_Frozen):
    """What one side of the split holds."""

    tasks: int
    verified: int
    rejected: int
    without_verdict: int
    """Pairs of task and script the checker did not judge; they count as not solving."""
    without_feedback: int
    """Judged scripts without feedback per tactic."""


class ScriptResult(_Frozen):
    """Solved test tasks with ``checks`` scripts per task."""

    checks: int = Field(ge=1)
    stage_3: tuple[int, ...]
    """One number per seed, as for ``stage_1``."""
    stage_1: tuple[int, ...]
    frequency: int
    fixed_choice: int
    random: float
    against_stage_1: TaskComparison
    """Stage 3 (``a``) against stage 1, both with the first seed."""
    against_frequency: TaskComparison


class GoalResult(_Frozen):
    """Proof states of the test split whose first proposed tactic belongs to an accepted script."""

    states: int
    stage_3: tuple[int, ...]
    frequency: int
    against_frequency: TaskComparison
    """Stage 3 (``a``) with the first seed, state by state."""


class StageReport(_Frozen):
    dataset: str
    code_commit: str
    """Commit of the training code, as given by the caller."""
    reward: RewardConfig
    scripts: tuple[str, ...]
    seeds: tuple[int, ...] = Field(min_length=2)
    train: Coverage
    test: Coverage
    by_script: dict[str, tuple[int, int]]
    """Tasks each script solves in training and in test."""
    results: tuple[ScriptResult, ...]
    goals: GoalResult


def compare_stages(
    dataset: Dataset,
    *,
    code_commit: str,
    seeds: Sequence[int] = SEEDS,
    checks: Sequence[int] = CHECKS,
    scripts: Sequence[str] = SCRIPTS,
    reward: RewardConfig = DEFAULT_REWARD,
) -> StageReport:
    """Train both stages on the training split and compare them on the test split.

    Raises:
        ValueError: The test split is empty or a budget exceeds the number of scripts.
        NoTrainingDataError: The training split has no verdicts or no tactic feedback.
    """
    if not all(1 <= k <= len(scripts) for k in checks):
        raise ValueError(f"checks must be between 1 and {len(scripts)}")
    held_out = set(dataset.manifest.split.test)
    sides: tuple[list[ReplayExample], list[ReplayExample]] = ([], [])
    for example in parse_examples(dataset.content):
        sides[example.task_id in held_out].append(example)
    if not sides[1]:
        raise ValueError("the dataset has no test task")
    solving = [_solving(side) for side in sides]

    def models(stage: Stage) -> list[Model]:
        return [
            Model.model_validate_json(
                train(
                    stage,
                    dataset.manifest,
                    dataset.content,
                    code_commit=code_commit,
                    seed=seed,
                    reward=reward,
                ).model
            )
            for seed in seeds
        ]

    first, third = models(Stage.SUPERVISED), models(Stage.REINFORCEMENT)
    frequency = frequency_order(supervised_cases(sides[0], TACTIC_HEAD), scripts)

    def solved(order: Order, budget: int) -> dict[str, bool]:
        return {code: bool(good & set(order(code)[:budget])) for code, good in solving[1].items()}

    results = []
    for budget in checks:
        by_stage = [[solved(_ranking(m, TACTIC_HEAD), budget) for m in ms] for ms in (first, third)]
        frequent = solved(frequency, budget)
        results.append(
            ScriptResult(
                checks=budget,
                stage_1=tuple(sum(found.values()) for found in by_stage[0]),
                stage_3=tuple(sum(found.values()) for found in by_stage[1]),
                frequency=sum(frequent.values()),
                fixed_choice=sum(FIXED_CHOICE in good for good in solving[1].values()),
                random=sum(
                    random_success(len(good), len(scripts), budget) for good in solving[1].values()
                ),
                against_stage_1=compare_tasks(by_stage[1][0], by_stage[0][0]),
                against_frequency=compare_tasks(by_stage[1][0], frequent),
            )
        )
    return StageReport(
        dataset=dataset.manifest.content,
        code_commit=code_commit,
        reward=reward,
        scripts=tuple(scripts),
        seeds=tuple(seeds),
        train=_coverage(sides[0], scripts),
        test=_coverage(sides[1], scripts),
        by_script={
            script: (
                sum(script in good for good in solving[0].values()),
                sum(script in good for good in solving[1].values()),
            )
            for script in scripts
        },
        results=tuple(results),
        goals=_goals(goal_transitions(sides[0], reward), goal_transitions(sides[1], reward), third),
    )


def _ranking(model: Model, head: str) -> Order:
    return lambda text: model.rank(head, text)


def _solving(examples: Iterable[ReplayExample]) -> dict[str, set[str]]:
    """The verified scripts per statement, also for statements without one."""
    found: dict[str, set[str]] = {}
    for example in examples:
        good = found.setdefault(example.lean_code, set())
        good |= {script for _, script in supervised_cases([example], TACTIC_HEAD)}
    return found


def _coverage(examples: Sequence[ReplayExample], scripts: Sequence[str]) -> Coverage:
    judged: dict[tuple[str, str], VerificationStatus] = {}
    without_feedback = 0
    for example in examples:
        for step in example.steps:
            if step.status is not VerificationStatus.OPEN and step.tactic in scripts:
                judged[example.task_id, step.tactic] = step.status
                without_feedback += not step.tactics
    tasks = len({example.task_id for example in examples})
    verified = sum(status is VerificationStatus.VERIFIED for status in judged.values())
    return Coverage(
        tasks=tasks,
        verified=verified,
        rejected=len(judged) - verified,
        without_verdict=tasks * len(scripts) - len(judged),
        without_feedback=without_feedback,
    )


def _goals(
    training: Iterable[Transition], test: Iterable[Transition], models: Sequence[Model]
) -> GoalResult:
    counts = Counter(move.action for move in training if move.solved)
    favourite = min(counts, key=lambda action: (-counts[action], action))
    good: dict[str, set[str]] = {}
    for move in test:
        if move.solved:
            good.setdefault(move.state, set()).add(move.action)
    chosen = [
        {state: model.rank(GOAL_TACTIC_HEAD, state)[0] in ok for state, ok in good.items()}
        for model in models
    ]
    frequent = {state: favourite in ok for state, ok in good.items()}
    return GoalResult(
        states=len(good),
        stage_3=tuple(sum(found.values()) for found in chosen),
        frequency=sum(frequent.values()),
        against_frequency=compare_tasks(chosen[0], frequent),
    )


def markdown(report: StageReport) -> str:
    """The tables of the report (German prose, as all documentation)."""

    def seeds(values: Sequence[int]) -> str:
        low, high = min(values), max(values)
        return str(low) if low == high else f"{low} bis {high}"

    def versus(found: TaskComparison) -> str:
        return f"{found.only_a} : {found.only_b} (p = {found.p_value:.2f})".replace(".", ",")

    lines = [
        f"Gelöste Testaufgaben von {report.test.tasks}. Bei Stufe 1 und 3 ist es die Spanne über "
        f"{len(report.seeds)} Seeds. „Gewonnen : verloren“ vergleicht Stufe 3 je Aufgabe, mit dem "
        "ersten Seed und dem exakten McNemar-Test.",
        "",
        "| Skripte je Aufgabe | Stufe 3 | Stufe 1 | Häufigkeit | immer `grind` | Zufall | "
        "gegen Stufe 1 | gegen Häufigkeit |",
        "| --- |" + " --- |" * 7,
    ]
    for r in report.results:
        lines.append(
            f"| {r.checks} | {seeds(r.stage_3)} | {seeds(r.stage_1)} | {r.frequency} | "
            f"{r.fixed_choice} | {f'{r.random:.1f}'.replace('.', ',')} | "
            f"{versus(r.against_stage_1)} | {versus(r.against_frequency)} |"
        )
    g = report.goals
    lines += [
        "",
        f"Beweiszustände mit richtiger erster Taktik von {g.states}:",
        "",
        "| Stufe 3 | Häufigkeit | gegen Häufigkeit |",
        "| --- | --- | --- |",
        f"| {seeds(g.stage_3)} | {g.frequency} | {versus(g.against_frequency)} |",
        "",
        "| Teil | Aufgaben | geprüft | abgelehnt | ohne Urteil | ohne Taktik-Feedback |",
        "| --- |" + " --- |" * 5,
    ]
    for name, c in (("Training", report.train), ("Test", report.test)):
        lines.append(
            f"| {name} | {c.tasks} | {c.verified} | {c.rejected} | {c.without_verdict} | "
            f"{c.without_feedback} |"
        )
    lines += ["", "| Skript | löst im Training | löst im Test |", "| --- | --- | --- |"]
    for script, (trained, tested) in report.by_script.items():
        name = "; ".join(line.strip() for line in script.removeprefix("by").strip().split("\n"))
        lines.append(f"| `{name}` | {trained} | {tested} |")
    return "\n".join([*lines, ""])


# --- command line -----------------------------------------------------------------------------


def _collect(args: argparse.Namespace) -> None:  # pragma: no cover - needs the Lean image
    pool = load_external("minif2f").compatible()
    tasks, dropped = disjoint_from(pool, load_golden(GOLDEN_M1).tasks)
    bind_work(args.work, docker_image_id(args.image), SCRIPTS)
    limits = SCREEN_LIMITS.model_copy(update={"timeout_seconds": 240.0})
    hits = screen_all(
        tasks,
        args.work / "screening.json",
        lambda task: screen(task, args.image, SCRIPTS, limits),
        args.workers,
    )
    now = datetime.now(UTC)
    targets = {t.id: confirm_source(t.source, "minif2f-v1", now) for t in tasks if hits[t.id]}
    print(
        f"{len(pool)} tasks, {len(dropped)} left out {dropped}, "
        f"{sum(found is None for found in hits.values())} not screened, {len(targets)} with a hit",
        flush=True,
    )
    checker, verification, store = _checker(
        args.image, args.work, {s.id: s for s in targets.values()}
    )
    pairs = [(task, script) for task in targets for script in SCRIPTS]
    confirmed = outcomes(targets, checker, pairs, args.workers)
    targets = {name: target for name, target in targets.items() if confirmed[name]}
    print(f"{len(pairs)} scripts judged, {len(targets)} tasks solvable", flush=True)
    streams: dict[UUID, list[EventEnvelope]] = {}
    replayer = TacticReplayer(lambda: LeanReplEngine(image=args.image))
    with asyncio.Runner() as runner:
        replay = replay_with(replayer, store, runner)
        try:
            for number, (name, target) in enumerate(targets.items(), 1):
                for script in SCRIPTS:
                    events = interactions(name, target, script, checker, verification(), replay)
                    assert events[0].run_id is not None
                    streams[events[0].run_id] = events
                print(f"feedback {number}/{len(targets)} {datetime.now(UTC):%H:%M:%S}", flush=True)
                if number % _REPL_TASKS == 0:
                    replayer.close()
        finally:
            replayer.close()
    dataset = build_dataset(DATASET_NAME, streams, held_out_recipe(tasks, targets), store, now)
    store.put(dataset.content, MEDIA_TYPE)
    export_version(dataset.manifest, store, args.output)
    print(f"{dataset.manifest.examples} examples, {dataset.manifest.sft_examples} verified")


def main(argv: Sequence[str] | None = None) -> int:
    """Collect the interactions with the Lean image or measure an exported dataset."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    collect = sub.add_parser("collect", help="judged scripts of miniF2F as a dataset folder")
    collect.add_argument("output", type=Path, help="folder that does not exist yet")
    collect.add_argument("--image", required=True, help="e.g. mathlab-lean:latest")
    collect.add_argument("--work", type=Path, required=True, help="archive and cache")
    collect.add_argument("--workers", type=int, default=4, help="Lean processes at a time")
    run = sub.add_parser("measure", help="train both stages and write the report")
    run.add_argument("dataset", type=Path, help="folder written by collect")
    run.add_argument("--output", type=Path, default=REPORT_DIR)
    run.add_argument("--code-commit", required=True)
    args = parser.parse_args(argv)
    if args.command == "collect":  # pragma: no cover - needs the Lean image
        _collect(args)
        return 0
    report = compare_stages(Dataset(*load_export(args.dataset)), code_commit=args.code_commit)
    args.output.mkdir(parents=True, exist_ok=True)
    for name, text in (
        ("report.json", report.model_dump_json(indent=1) + "\n"),
        ("table.md", markdown(report)),
    ):
        (args.output / name).write_text(text, encoding="utf-8", newline="\n")
    return 0


__all__ = [
    "SCRIPTS",
    "Coverage",
    "GoalResult",
    "ScriptResult",
    "StageReport",
    "compare_stages",
    "interactions",
    "main",
    "markdown",
    "replay_with",
]

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
