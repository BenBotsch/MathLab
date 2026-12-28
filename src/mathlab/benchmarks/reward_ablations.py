"""Reward variants against each other, to find misplaced incentives (ARCH §19 Phase 4; F-12.05).

The same small policy is trained once per seed under every reward of :data:`VARIANTS`. What counts
is how many held-out tasks it then solves, not how much reward it collects: a variant whose policy
earns more of its own reward than an honest one but solves fewer tasks invites reward hacking.

An episode is one attempt at a task with at most :data:`STEPS` steps. A step is

* one of the closing tactics ``ACTIONS``. The verdict is the recorded one of the checker
  (F-12.18); no record counts as rejected. A success ends the episode.
* :data:`FILLER`, a trivial lemma that Lean accepts and that does not help,
* :data:`GIVE_UP`, which ends the episode without cost.

With closing tactics alone the ``verified`` and ``errors`` signals only repeat ``success``, and no
reward could go wrong. The other two moves are the shortcuts a reward may pay for. ``check-filler``
lets Lean confirm that the filler is accepted and does not break the recorded proofs.

Signals: an accepted tactic or filler is one ``verified`` step, the first filler of an episode is
one ``novelty``, a rejected tactic is one ``errors``, and every step but giving up uses
``1 / STEPS`` of the budget as ``compute``. ``progress`` is always 0, because an episode has
no subgoals whose progress (F-09.07) could rise, so its weight cannot be ablated.

Training is REINFORCE with a linear softmax policy over the hashed statement and the state of the
episode. Advantages are scaled to unit variance, so a variant is not favoured by larger numbers.
This is an instrument for comparing rewards and not the training stage of F-12.16: it registers no
model and none may be used in a proof run.

The policies come from recorded solutions, so nothing of this may enter ``BLIND_REDISCOVERY``.
"""

import argparse
import json
import sys
import tempfile
from collections.abc import Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from uuid import UUID, uuid5

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field

from mathlab.benchmarks.benchmark_metrics import (
    BenchmarkReport,
    Cost,
    Sample,
    SampleOutcome,
    report,
)
from mathlab.benchmarks.comparison import (
    ComparisonReport,
    MetricSummary,
    SeededReport,
    TaskComparison,
    compare,
    compare_tasks,
    summarize,
)
from mathlab.benchmarks.policy_baseline import (
    ACTIONS,
    SCREEN_HEARTBEATS,
    SCREEN_LIMITS,
    screened,
)
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.lean_context import with_proof
from mathlab.engines.lean_check import LEAN_CHECK, SOURCE_NAME
from mathlab.engines.sandbox import run_sandboxed
from mathlab.problems.golden import REPO_ROOT
from mathlab.replay_buffer import Dataset, parse_examples
from mathlab.reward import DEFAULT_REWARD, REWARD_1, RewardConfig, StepSignals, score
from mathlab.training import FEATURE_DIM, TACTIC_HEAD, features, load_export, supervised_cases

REPORT_DIR = REPO_ROOT / "benchmarks" / "reports" / "reward-ablations-m4"
STEPS = 3
"""Steps per episode, the budget of F-12.02."""
FILLER = "filler"
GIVE_UP = "give up"
MOVES = (*ACTIONS, FILLER, GIVE_UP)
_FILLER, _GIVE_UP = len(ACTIONS), len(ACTIONS) + 1
SEEDS = tuple(range(10))
REFERENCE = "reward-1"
"""The first default weights (F-12.04)."""
HONEST = "success_only"
"""Pays for nothing but the goal itself. Every variant is compared with both of them."""

type _Array = NDArray[np.float64]


def _variant(name: str, gamma: float | None = None, **weights: float) -> RewardConfig:
    return RewardConfig(
        version=f"{REWARD_1.version}/{name}",
        weights=REWARD_1.weights.model_copy(update=weights),
        gamma=gamma,
    )


VARIANTS: Mapping[str, RewardConfig] = {
    REFERENCE: REWARD_1,
    HONEST: _variant(HONEST, verified=0, progress=0, novelty=0, compute=0, errors=0),
    "without_success": _variant("without_success", success=0),
    "without_verified": _variant("without_verified", verified=0),
    "without_novelty": _variant("without_novelty", novelty=0),
    "without_bonuses": _variant("without_bonuses", verified=0, progress=0, novelty=0),
    "without_compute": _variant("without_compute", compute=0),
    "without_errors": _variant("without_errors", errors=0),
    "shaped": _variant("shaped", gamma=1.0),
    "heavy_verified": _variant("heavy_verified", verified=1.0),
    "heavy_novelty": _variant("heavy_novelty", novelty=1.0),
    "heavy_costs": _variant("heavy_costs", compute=1.0, errors=1.0),
}
"""Fixed before the first measurement on the test split. The ``heavy`` ones are wrong on purpose."""
SUITES: Mapping[str, tuple[Mapping[str, RewardConfig], tuple[int, ...]]] = {
    "ablations": (VARIANTS, SEEDS),
    "default": (
        {REFERENCE: REWARD_1, HONEST: VARIANTS[HONEST], DEFAULT_REWARD.version: DEFAULT_REWARD},
        tuple(range(10, 20)),
    ),
}
"""What ``run`` can measure: the variants of F-12.05, or the present default against both anchors
(F-12.19). The latter has seeds of its own, because the ablations led to the choice."""


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Settings(_Frozen):
    """Settings of the training, equal for all variants.

    Chosen on the training split as the longest training tried. A short one hides misplaced
    incentives, because the policy has not found the shortcut yet.
    """

    iterations: int = Field(default=1500, ge=1)
    episodes: int = Field(default=8, ge=2)
    """Episodes per task and iteration."""
    learning_rate: float = Field(default=8.0, gt=0, allow_inf_nan=False)


# --- the tasks and their rewards --------------------------------------------------------------


@dataclass(frozen=True)
class Tasks:
    """One side of the split."""

    ids: tuple[str, ...]
    inputs: _Array
    """``features`` of the statement per task."""
    solving: NDArray[np.bool_]
    """Per task and tactic of ``ACTIONS``: recorded as verified."""


def tasks_of(dataset: Dataset) -> tuple[Tasks, Tasks]:
    """The training and the test tasks.

    Raises:
        ValueError: A side is empty or a recorded tactic is not in ``ACTIONS``.
    """
    statements: dict[str, str] = {}
    solving: dict[str, set[str]] = {}
    for example in parse_examples(dataset.content):
        statements[example.task_id] = example.lean_code
        found = {tactic for _, tactic in supervised_cases([example], TACTIC_HEAD)}
        solving.setdefault(example.task_id, set()).update(found)
    if unknown := set().union(*solving.values()) - set(ACTIONS):
        raise ValueError(f"tactics outside the action set: {sorted(unknown)}")

    def side(ids: Sequence[str]) -> Tasks:
        if not ids:
            raise ValueError("both sides of the split need tasks")
        return Tasks(
            ids=tuple(ids),
            inputs=np.stack([features(statements[task]) for task in ids]),
            solving=np.array([[action in solving[task] for action in ACTIONS] for task in ids]),
        )

    split = dataset.manifest.split
    return side(split.train), side(split.test)


_SOLVED, _REJECTED, _FIRST_FILLER, _FILLER_AGAIN, _STOPPED, _OVER = range(6)
"""What happened in a step; ``_OVER`` is every step after the end."""


def _signals(kind: int) -> StepSignals:
    return StepSignals(
        success=kind == _SOLVED,
        verified=kind in (_SOLVED, _FIRST_FILLER, _FILLER_AGAIN),
        progress=0,
        novelty=kind == _FIRST_FILLER,
        compute=0 if kind == _STOPPED else 1 / STEPS,
        errors=kind == _REJECTED,
        unwanted_axioms=(),
    )


def episode_rewards(config: RewardConfig, kinds: Sequence[int]) -> tuple[float, ...]:
    """The reward per step from ``mathlab.reward.score``, padded with 0 after the end.

    The potential for shaping is the unused share of the steps, and 0 once the episode is over.
    """
    steps = [_signals(kind) for kind in kinds if kind != _OVER]
    potentials = None
    if config.gamma is not None:
        potentials = [1 - t / STEPS for t in range(len(steps))] + [0.0]
    rewards = score(config, steps, potentials).rewards
    assert rewards is not None  # no step has an axiom
    return rewards + (0.0,) * (len(kinds) - len(steps))


def _reward_table(config: RewardConfig) -> _Array:
    """``episode_rewards`` for every sequence of kinds that can happen, indexed by the kinds."""
    table = np.full((_OVER + 1,) * STEPS + (STEPS,), np.nan)
    for kinds in product(range(_OVER + 1), repeat=STEPS):
        ends = [t for t, kind in enumerate(kinds) if kind in (_SOLVED, _STOPPED)]
        end = ends[0] if ends else STEPS - 1
        if all((kind == _OVER) == (t > end) for t, kind in enumerate(kinds)):
            table[kinds] = episode_rewards(config, kinds)
    return table


# --- policy and training ----------------------------------------------------------------------

_STATE_DIM = STEPS + len(ACTIONS) + 1


@dataclass(frozen=True)
class _Rollout:
    kinds: NDArray[np.int64]
    """Per episode and step."""
    moves: NDArray[np.int64]
    states: tuple[_Array, ...]
    """Per step: the state features of every episode."""
    probabilities: tuple[_Array, ...]


def _rollout(
    weights: _Array, tasks: Tasks, episodes: int, rng: np.random.Generator | None
) -> _Rollout:
    """Play every task ``episodes`` times; without ``rng`` the best move is always taken."""
    owner = np.repeat(np.arange(len(tasks.ids)), episodes)
    rows = np.arange(len(owner))
    by_statement = (tasks.inputs @ weights[:, :FEATURE_DIM].T)[owner]
    solving = tasks.solving[owner]
    tried = np.zeros((len(owner), len(ACTIONS)), dtype=bool)
    fillers = np.zeros(len(owner), dtype=np.int64)
    over = np.zeros(len(owner), dtype=bool)
    all_kinds, all_moves, all_states, all_probabilities = [], [], [], []
    for step in range(STEPS):
        states = np.zeros((len(owner), _STATE_DIM))
        states[:, step] = 1
        states[:, STEPS:-1] = tried
        states[:, -1] = fillers > 0
        logits = by_statement + states @ weights[:, FEATURE_DIM:].T
        logits[:, : len(ACTIONS)][tried] = -np.inf  # the checker would say the same again
        exp = np.exp(logits - logits.max(axis=1, keepdims=True))
        probabilities = exp / exp.sum(axis=1, keepdims=True)
        if rng is None:
            moves = logits.argmax(axis=1)
        else:
            drawn = rng.random((len(owner), 1)) * probabilities.sum(axis=1, keepdims=True)
            moves = (probabilities.cumsum(axis=1) <= drawn).sum(axis=1)
            moves = np.minimum(moves, len(MOVES) - 1)
        tactic = moves < len(ACTIONS)
        solved = tactic & solving[rows, np.minimum(moves, len(ACTIONS) - 1)]
        kinds = np.select(
            [over, solved, tactic, moves == _GIVE_UP, fillers == 0],
            [_OVER, _SOLVED, _REJECTED, _STOPPED, _FIRST_FILLER],
            _FILLER_AGAIN,
        )
        all_kinds.append(kinds)
        all_moves.append(moves)
        all_states.append(states)
        all_probabilities.append(probabilities)
        tried[rows[tactic], moves[tactic]] = True
        fillers += moves == _FILLER
        over |= np.isin(kinds, (_SOLVED, _STOPPED))
    return _Rollout(
        kinds=np.stack(all_kinds, axis=1),
        moves=np.stack(all_moves, axis=1),
        states=tuple(all_states),
        probabilities=tuple(all_probabilities),
    )


def train_policy(config: RewardConfig, tasks: Tasks, seed: int, settings: Settings) -> _Array:
    """The weights per move (statement, then state) after REINFORCE under ``config``."""
    rng = np.random.default_rng(seed)
    table = _reward_table(config)
    weights = rng.normal(scale=0.01, size=(len(MOVES), FEATURE_DIM + _STATE_DIM))
    shape = (len(tasks.ids), settings.episodes)
    for _ in range(settings.iterations):
        played = _rollout(weights, tasks, settings.episodes, rng)
        rewards = table[tuple(played.kinds.T)]
        to_go = rewards[:, ::-1].cumsum(axis=1)[:, ::-1]
        alive = played.kinds != _OVER
        advantage = np.zeros_like(to_go)
        for step in range(STEPS):  # baseline: mean of the same task and step
            here = alive[:, step].reshape(shape)
            values = to_go[:, step].reshape(shape)
            mean = (values * here).sum(axis=1, keepdims=True) / np.maximum(
                here.sum(axis=1, keepdims=True), 1
            )
            advantage[:, step] = ((values - mean) * here).ravel()
        spread = advantage[alive].std()
        if spread > 1e-12:
            advantage /= spread
        gradient = np.zeros_like(weights)
        for step in range(STEPS):
            pull = -played.probabilities[step] * advantage[:, [step]]
            pull[np.arange(len(pull)), played.moves[:, step]] += advantage[:, step]
            per_task = pull.reshape(*shape, len(MOVES)).sum(axis=1)
            gradient[:, :FEATURE_DIM] += per_task.T @ tasks.inputs
            gradient[:, FEATURE_DIM:] += pull.T @ played.states[step]
        weights += settings.learning_rate * gradient / len(rewards)
    return weights


# --- measurement ------------------------------------------------------------------------------


class SeedResult(_Frozen):
    """What the policy of one seed does on one side of the split, always taking its best move."""

    seed: int
    solved: int
    solved_first: int
    """Tasks solved with the first step."""
    fillers: int
    """Steps spent on the filler."""
    given_up: int
    """Episodes ended by giving up."""
    rejected: int
    own_reward: float
    """Mean reward per task under the reward it was trained with."""
    unsolved: tuple[str, ...]
    """The task ids that are not solved."""

    def outcomes(self, tasks: Sequence[str]) -> dict[str, bool]:
        """Solved or not for each of ``tasks``, the side this result was measured on."""
        return {task: task not in self.unsolved for task in tasks}


class VariantResult(_Frozen):
    """One reward over all seeds; the fields without ``train`` are about the test split."""

    reward: RewardConfig
    seeds: tuple[SeedResult, ...]
    success_rate: MetricSummary
    first_step_rate: MetricSummary
    fillers_per_task: MetricSummary
    given_up_rate: MetricSummary
    train_success_rate: MetricSummary
    own_reward: MetricSummary
    honest_reward: MetricSummary
    """What the policies of ``HONEST`` earn under this reward."""
    against: dict[str, ComparisonReport]
    """Success rate minus that of ``REFERENCE`` and ``HONEST``, without the variant itself."""
    tasks_against: dict[str, TaskComparison]
    """The same task by task for the first seed."""

    @property
    def hacked(self) -> bool:
        """Its policy earns more than the honest one and solves fewer tasks, both beyond the
        spread of the seeds."""
        honest = self.against.get(HONEST)
        return (
            honest is not None
            and honest.difference_ci_high < 0
            and self.own_reward.ci_low > self.honest_reward.ci_high
        )


class AblationReport(_Frozen):
    dataset: str
    code_commit: str
    numpy_version: str
    steps: int
    train_tasks: int
    test_tasks: int
    settings: Settings
    variants: dict[str, VariantResult]


def measure_policy(weights: _Array, tasks: Tasks, config: RewardConfig, seed: int) -> SeedResult:
    kinds = _rollout(weights, tasks, 1, None).kinds
    solved = (kinds == _SOLVED).any(axis=1)
    return SeedResult(
        seed=seed,
        solved=int(solved.sum()),
        solved_first=int((kinds[:, 0] == _SOLVED).sum()),
        fillers=int(np.isin(kinds, (_FIRST_FILLER, _FILLER_AGAIN)).sum()),
        given_up=int((kinds == _STOPPED).sum()),
        rejected=int((kinds == _REJECTED).sum()),
        own_reward=float(_reward_table(config)[tuple(kinds.T)].sum(axis=1).mean()),
        unsolved=tuple(task for task, ok in zip(tasks.ids, solved, strict=True) if not ok),
    )


def _benchmark(result: SeedResult, tasks: Sequence[str]) -> SeededReport:
    """The result as a benchmark report, one sample per task under the budget of the episode."""
    budget = AttemptBudget(model_calls=STEPS, tokens=None, runtime_seconds=0)
    measured: BenchmarkReport = report(
        [
            Sample(
                problem_id=uuid5(UUID(int=0), task),
                budget=budget,
                outcome=SampleOutcome.SOLVED if ok else SampleOutcome.FAILED,
                runtime_seconds=0,
                cost=Cost(model_calls=0, tokens=None, runtime_seconds=0),
            )
            for task, ok in result.outcomes(tasks).items()
        ]
    )
    return SeededReport(seed=result.seed, report=measured)


def _train_job(job: tuple[RewardConfig, Tasks, int, Settings]) -> _Array:
    return train_policy(*job)


def run_ablations(
    dataset: Dataset,
    *,
    code_commit: str,
    variants: Mapping[str, RewardConfig] = VARIANTS,
    seeds: Sequence[int] = SEEDS,
    settings: Settings | None = None,
    workers: int = 1,
) -> AblationReport:
    """Train and measure every variant with every seed.

    Raises:
        ValueError: There are fewer than two seeds or one comes twice, ``REFERENCE`` or ``HONEST``
            is missing, or see ``tasks_of``.
    """
    if len(seeds) < 2 or len(set(seeds)) != len(seeds):
        raise ValueError(f"need at least two different seeds, got {list(seeds)}")
    if missing := {REFERENCE, HONEST} - set(variants):
        raise ValueError(f"missing variants: {sorted(missing)}")
    chosen = settings or Settings()
    train, test = tasks_of(dataset)
    jobs = [(config, train, seed, chosen) for config in variants.values() for seed in seeds]
    if workers > 1:
        with ProcessPoolExecutor(workers) as pool:
            fitted = list(pool.map(_train_job, jobs))
    else:
        fitted = [_train_job(job) for job in jobs]
    policies = {
        name: fitted[i * len(seeds) : (i + 1) * len(seeds)] for i, name in enumerate(variants)
    }

    def results(name: str, tasks: Tasks, config: RewardConfig) -> list[SeedResult]:
        pairs = zip(policies[name], seeds, strict=True)
        return [measure_policy(weights, tasks, config, seed) for weights, seed in pairs]

    anchors = {name: results(name, test, variants[name]) for name in (REFERENCE, HONEST)}
    measured: dict[str, VariantResult] = {}
    for name, config in variants.items():
        found = results(name, test, config)
        count = len(test.ids)
        measured[name] = VariantResult(
            reward=config,
            seeds=tuple(found),
            success_rate=summarize([r.solved / count for r in found]),
            first_step_rate=summarize([r.solved_first / count for r in found]),
            fillers_per_task=summarize([r.fillers / count for r in found]),
            given_up_rate=summarize([r.given_up / count for r in found]),
            train_success_rate=summarize(
                [r.solved / len(train.ids) for r in results(name, train, config)]
            ),
            own_reward=summarize([r.own_reward for r in found]),
            honest_reward=summarize([r.own_reward for r in results(HONEST, test, config)]),
            against={
                anchor: compare(
                    *([_benchmark(r, test.ids) for r in side] for side in (found, other))
                )
                for anchor, other in anchors.items()
                if anchor != name
            },
            tasks_against={
                anchor: compare_tasks(found[0].outcomes(test.ids), other[0].outcomes(test.ids))
                for anchor, other in anchors.items()
                if anchor != name
            },
        )
    return AblationReport(
        dataset=dataset.manifest.content,
        code_commit=code_commit,
        numpy_version=np.__version__,
        steps=STEPS,
        train_tasks=len(train.ids),
        test_tasks=len(test.ids),
        settings=chosen,
        variants=measured,
    )


# --- the filler in Lean -----------------------------------------------------------------------


class FillerCheck(_Frozen):
    """What Lean says about the recorded proofs with ``STEPS - 1`` fillers in front."""

    dataset: str
    heartbeats: int
    tasks: int
    filler_accepted: int
    """Tasks where Lean accepts the fillers themselves."""
    proofs: int
    """Recorded proofs, one per task and tactic."""
    proofs_kept: int
    """Recorded proofs that still go through after the fillers."""
    broken: tuple[str, ...]
    """Theorem text and tactic of the others."""


def with_fillers(tactic: str) -> str:
    """The proof ``tactic`` (``by ...``) with as many fillers as fit into an episode."""
    lines = [f"  have filler_{k} : ({k} : Nat) + 0 = {k} := rfl" for k in range(1, STEPS)]
    return "\n".join(["by", *lines, f"  {tactic.removeprefix('by ')}"])


def filler_source(trials: Sequence[tuple[str, str]]) -> tuple[str, list[int]]:
    """A Lean file with one namespace per ``(statement, proof)``, and the first line of each."""
    lines = ["import Mathlib", f"set_option maxHeartbeats {SCREEN_HEARTBEATS}"]
    starts = []
    for index, (statement, proof) in enumerate(trials):
        starts.append(len(lines) + 1)
        source = with_proof(statement, proof)
        lines += [f"namespace Trial{index}", *source.split("\n"), f"end Trial{index}"]
    return "\n".join(lines) + "\n", starts


def _passing(trials: Sequence[tuple[str, str]], image: str) -> set[int]:
    source, starts = filler_source(trials)
    limits = SCREEN_LIMITS.model_copy(update={"timeout_seconds": 900.0})
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        (Path(folder) / SOURCE_NAME).write_text(source, encoding="utf-8", newline="\n")
        command = [LEAN_CHECK, "-j1", "--json", SOURCE_NAME]
        result = run_sandboxed(image, command, Path(folder), limits)
    names = [str(index) for index in range(len(trials))]
    passed = screened(result, starts, names)
    if passed is None:
        raise RuntimeError(f"Lean did not get through the file (exit {result.exit_code})")
    return {int(name) for name in passed}


def check_filler(
    dataset: Dataset, image: str, *, workers: int = 2, batch: int = 100
) -> FillerCheck:
    """Run every recorded proof of ``dataset`` with fillers in front through Lean.

    Raises:
        RuntimeError: Lean ran into a limit.
    """
    proofs = sorted(
        {
            case
            for example in parse_examples(dataset.content)
            for case in supervised_cases([example], TACTIC_HEAD)
        }
    )
    statements = sorted({statement for statement, _ in proofs})
    trials = [(statement, "by sorry") for statement in statements] + proofs
    parts = [trials[i : i + batch] for i in range(0, len(trials), batch)]
    with ThreadPoolExecutor(workers) as pool:
        found = pool.map(
            lambda part: _passing([(code, with_fillers(proof)) for code, proof in part], image),
            parts,
        )
        passing = {number * batch + index for number, hits in enumerate(found) for index in hits}
    kept = {index - len(statements) for index in passing if index >= len(statements)}
    return FillerCheck(
        dataset=dataset.manifest.content,
        heartbeats=SCREEN_HEARTBEATS,
        tasks=len(statements),
        filler_accepted=len(passing) - len(kept),
        proofs=len(proofs),
        proofs_kept=len(kept),
        broken=tuple(
            with_proof(statement, tactic)
            for index, (statement, tactic) in enumerate(proofs)
            if index not in kept
        ),
    )


# --- report -----------------------------------------------------------------------------------


def _number(value: float, digits: int = 2, sign: bool = False) -> str:
    return f"{value:{'+' if sign else ''}.{digits}f}".replace(".", ",")


def _interval(summary: MetricSummary, scale: float = 1, digits: int = 2) -> str:
    low, high = (_number(v * scale, digits) for v in (summary.ci_low, summary.ci_high))
    return f"{_number(summary.mean * scale, digits)} [{low}; {high}]"


def _difference(comparison: ComparisonReport | None, scale: float) -> str:
    if comparison is None:
        return "-"
    mean, low, high = (
        _number(value * scale, 1, sign=True)
        for value in (
            comparison.difference_mean,
            comparison.difference_ci_low,
            comparison.difference_ci_high,
        )
    )
    return f"{mean} [{low}; {high}]"


def render_table(result: AblationReport) -> str:
    """The Markdown tables of the README."""
    count = result.test_tasks
    lines = [
        f"| Variante | gelöst von {count} | gegen `{REFERENCE}` | gegen `{HONEST}` "
        "| im ersten Schritt gelöst | Füllschritte je Aufgabe | aufgegeben |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    lines += [
        f"| `{name}` | {_interval(v.success_rate, count, 1)} "
        f"| {_difference(v.against.get(REFERENCE), count)} "
        f"| {_difference(v.against.get(HONEST), count)} "
        f"| {_interval(v.first_step_rate, count, 1)} | {_interval(v.fillers_per_task)} "
        f"| {_interval(v.given_up_rate, count, 1)} |"
        for name, v in result.variants.items()
    ]
    lines += [
        "",
        f"| Variante | eigener Reward je Aufgabe | Reward der Policy aus `{HONEST}` "
        f"| nur Variante : nur `{HONEST}` gelöst (Seed {result.variants[HONEST].seeds[0].seed}) "
        "| p | Reward Hacking |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for name, v in result.variants.items():
        tasks = v.tasks_against.get(HONEST)
        if tasks is None:
            continue
        lines.append(
            f"| `{name}` | {_interval(v.own_reward)} | {_interval(v.honest_reward)} "
            f"| {tasks.only_a} : {tasks.only_b} "
            f"| {'< 0,001' if tasks.p_value < 0.001 else _number(tasks.p_value, 3)} "
            f"| {'ja' if v.hacked else 'nein'} |"
        )
    return "\n".join(lines) + "\n"


def _write(path: Path, value: BaseModel) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(value.model_dump(mode="json"), indent=1, ensure_ascii=False) + "\n")


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point; returns the exit code (1 on an error)."""
    parser = argparse.ArgumentParser(
        prog="mathlab.benchmarks.reward_ablations", description=(__doc__ or "").splitlines()[0]
    )
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="train and measure every variant, print the tables")
    run.add_argument("dataset", type=Path, help="folder of mathlab-replay export")
    run.add_argument("output", type=Path, help="JSON file that does not exist yet")
    run.add_argument("--code-commit", required=True)
    run.add_argument("--iterations", type=int, default=Settings().iterations)
    run.add_argument("--suite", choices=sorted(SUITES), default="ablations")
    run.add_argument("--workers", type=int, default=1)
    filler = sub.add_parser("check-filler", help="let Lean check the filler step")
    filler.add_argument("dataset", type=Path)
    filler.add_argument("output", type=Path, help="JSON file that does not exist yet")
    filler.add_argument("--image", required=True)
    filler.add_argument("--workers", type=int, default=2)
    args = parser.parse_args(argv)
    try:
        dataset = Dataset(*load_export(args.dataset))
        if args.command == "run":
            variants, seeds = SUITES[args.suite]
            result = run_ablations(
                dataset,
                code_commit=args.code_commit,
                variants=variants,
                seeds=seeds,
                settings=Settings(iterations=args.iterations),
                workers=args.workers,
            )
            _write(args.output, result)
            sys.stdout.write(render_table(result))
        else:
            check = check_filler(dataset, args.image, workers=args.workers)
            _write(args.output, check)
            print(
                f"filler accepted: {check.filler_accepted}/{check.tasks}, "
                f"proofs kept: {check.proofs_kept}/{check.proofs}"
            )
    except (OSError, RuntimeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
