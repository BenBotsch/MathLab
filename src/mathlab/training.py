"""Training pipelines of the three learning stages (ARCH §10.4; F-12.09, F-12.16, ADR-0018).

All stages train small linear models with NumPy that rank proof methods and tactics for a target
statement or a proof state. The text is a hashed bag of its tokens without the theorem name.

``SUPERVISED`` (stage 1) learns from the verified attempts of the training split which method
closed a target and which tactics the checker accepted.

``PREFERENCE`` (stage 2) learns a method ranking from pairs of attempts on the same task under the
same budget: a verified attempt is preferred over an unverified one, and of two verified attempts
the one that used fewer model calls, then fewer tokens, then less time.

``REINFORCEMENT`` (stage 3) learns a policy and a value from checked Lean interactions with tactic
feedback (``mathlab.reinforcement``). It is an offline actor-critic: ridge regression fits the
value of a state to the discounted rewards that followed, and advantage-weighted regression (Peng
et al. 2019) fits the policy. An action weighs ``exp(advantage / TEMPERATURE)`` with the advantage
``r + gamma * V(s') - V(s)``, so a tactic that reaches a better state counts although its script
failed. New interactions enter only through a new dataset version.

A run is pinned by the dataset content hash, the split, the code commit, the seed, the
hyperparameters and the NumPy version (``TrainingRun``). ``verify`` trains again and compares the
bytes; this holds on the same machine and NumPy version. The test split is only measured, never
trained on. The models come from recorded solutions, so no agent may use one in
``BLIND_REDISCOVERY``. Training registers no model; adoption stays with the gate of F-12.13.
"""

import argparse
import hashlib
import json
import math
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from itertools import combinations
from pathlib import Path
from typing import Annotated, Self

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field, model_validator

from mathlab.core.status import VerificationStatus
from mathlab.problems.leakage import FINGERPRINT_PATTERN
from mathlab.reinforcement import (
    Transition,
    discount_of,
    goal_transitions,
    statement_transitions,
)
from mathlab.replay_buffer import DatasetManifest, ReplayExample, parse_examples
from mathlab.reward import DEFAULT_REWARD, RewardConfig
from mathlab.storage.artifacts import REF_PATTERN, artifact_ref

FEATURE_DIM = 256
METHOD_HEAD = "method"
TACTIC_HEAD = "tactic"
GOAL_TACTIC_HEAD = "goal_tactic"
"""Ranks single tactics for the open goals; ``TACTIC_HEAD`` ranks whole scripts for a statement."""
TEMPERATURE = 0.25
"""How sharply the policy of ``REINFORCEMENT`` prefers actions with a high advantage."""
MAX_ACTION_WEIGHT = 20.0
"""Limit of the weight of one action, so a single case cannot dominate the fit."""
_TOKEN = re.compile(r"\w+|[^\s\w]")
_COMMENT = re.compile(r"/-.*?-/|--[^\n]*", re.DOTALL)
_NAME = re.compile(r"\b(theorem|lemma)\s+[^\s(:{\[]+")
_Matrix = NDArray[np.float64]
_Weight = Annotated[float, Field(allow_inf_nan=False)]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Stage(StrEnum):
    SUPERVISED = "SUPERVISED"
    PREFERENCE = "PREFERENCE"
    REINFORCEMENT = "REINFORCEMENT"


class Hyperparameters(_Frozen):
    epochs: int = Field(default=200, ge=1)
    learning_rate: float = Field(default=0.5, gt=0, allow_inf_nan=False)
    l2: float = Field(default=1e-3, ge=0, allow_inf_nan=False)


class TrainingRun(_Frozen):
    """What a model was trained from."""

    stage: Stage
    dataset_name: str = Field(min_length=1)
    dataset_version: int = Field(ge=1)
    split_hash: str = Field(pattern=FINGERPRINT_PATTERN)
    content: str = Field(pattern=REF_PATTERN.pattern)
    code_commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    seed: int = Field(ge=0)
    hyperparameters: Hyperparameters
    numpy_version: str
    reward: RewardConfig
    """No default: every run names its reward (F-12.04), also in stages that do not use it.
    Only ``REINFORCEMENT`` computes with it."""


class Head(_Frozen):
    """A linear ranker: one weight row per label."""

    labels: tuple[str, ...]
    weights: tuple[tuple[_Weight, ...], ...]
    """Finite, so a diverged fit is an error and not a model."""

    @model_validator(mode="after")
    def _shape(self) -> Self:
        if len(self.weights) != len(self.labels) or any(
            len(row) != FEATURE_DIM for row in self.weights
        ):
            raise ValueError(f"a head needs {FEATURE_DIM} weights per label")
        return self


class Model(_Frozen):
    """The trained heads; ``PREFERENCE`` has no tactic head.

    ``REINFORCEMENT`` has a value head next to each policy head, see ``value_head``.
    """

    heads: dict[str, Head]

    def rank(self, head: str, lean_code: str) -> list[str]:
        """The labels of ``head``, the best for ``lean_code`` first.

        Raises:
            KeyError: The model has no such head.
        """
        chosen = self.heads[head]
        scores = np.array(chosen.weights) @ features(lean_code)
        return [chosen.labels[i] for i in np.argsort(-scores, kind="stable")]

    def value(self, head: str, state: str) -> float:
        """The expected reward from ``state`` under the recorded behaviour. An estimate, no proof.

        ``state`` is a statement for ``TACTIC_HEAD`` and the open goals, joined by blank lines,
        for ``GOAL_TACTIC_HEAD``.

        Raises:
            KeyError: The model has no value for this policy head.
        """
        return float(np.array(self.heads[value_head(head)].weights[0]) @ features(state))


class TrainingReport(_Frozen):
    """The result of one run; ``model`` is the artifact reference of the model document."""

    run: TrainingRun
    model: str = Field(pattern=REF_PATTERN.pattern)
    train_cases: dict[str, int]
    test_cases: dict[str, int]
    train_score: dict[str, float]
    test_score: dict[str, float | None]
    """Share of correct first choices, or of correctly ordered pairs; ``None`` without cases.

    ``REINFORCEMENT`` counts states: for a policy those with an accepted script, for a value the
    pairs of states with a different mean outcome.
    """


@dataclass(frozen=True)
class Trained:
    report: TrainingReport
    model: bytes
    """Canonical JSON of the ``Model``."""


class NoTrainingDataError(ValueError):
    """The training split holds nothing this stage can learn from."""


def value_head(head: str) -> str:
    """The name of the value head that belongs to a policy head."""
    return f"{head}_value"


def features(lean_code: str) -> NDArray[np.float64]:
    """Normalised token counts, hashed into ``FEATURE_DIM`` places.

    Comments and the names of theorems and lemmas are left out.
    """
    vector = np.zeros(FEATURE_DIM)
    for token in _TOKEN.findall(_NAME.sub(r"\1", _COMMENT.sub(" ", lean_code))):
        digest = hashlib.sha256(token.encode()).digest()
        vector[int.from_bytes(digest[:4]) % FEATURE_DIM] += 1
    norm = np.linalg.norm(vector)
    return vector / norm if norm else vector


def supervised_cases(examples: Iterable[ReplayExample], head: str) -> list[tuple[str, str]]:
    """``(lean_code, label)`` of verified attempts only."""
    cases: list[tuple[str, str]] = []
    for example in examples:
        if not example.sft_eligible:
            continue
        if head == METHOD_HEAD and example.strategy_id is not None:
            cases.append((example.lean_code, example.strategy_id))
        if head == TACTIC_HEAD:
            cases += [
                (example.lean_code, step.tactic)
                for step in example.steps
                if step.status is VerificationStatus.VERIFIED
            ]
    return cases


def preference_pairs(examples: Iterable[ReplayExample]) -> list[tuple[str, str, str]]:
    """``(lean_code, preferred method, other method)`` for comparable attempts."""
    tasks: dict[str, list[ReplayExample]] = {}
    for example in examples:
        if example.strategy_id is not None and example.budget is not None:
            tasks.setdefault(example.task_id, []).append(example)
    pairs: list[tuple[str, str, str]] = []
    for group in tasks.values():
        for first, second in combinations(group, 2):
            if first.budget != second.budget or first.strategy_id == second.strategy_id:
                continue
            order = _compare(first, second)
            if order:
                better, worse = (first, second) if order < 0 else (second, first)
                pairs.append((better.lean_code, str(better.strategy_id), str(worse.strategy_id)))
    return pairs


def _compare(first: ReplayExample, second: ReplayExample) -> int:
    """-1 if ``first`` is preferred, 1 if ``second`` is, 0 if neither."""
    solved = [e.verification_status is VerificationStatus.VERIFIED for e in (first, second)]
    if solved[0] != solved[1]:
        return -1 if solved[0] else 1
    if not solved[0]:
        return 0
    for a, b in zip(_cost(first), _cost(second), strict=True):
        if a is not None and b is not None and a != b:
            return -1 if a < b else 1
    return 0


def _cost(example: ReplayExample) -> tuple[int | None, int | None, int | None]:
    used = example.resources
    tokens = (
        None
        if used.input_tokens is None or used.output_tokens is None
        else used.input_tokens + used.output_tokens
    )
    return used.model_calls, tokens, used.duration_ms


def train(
    stage: Stage,
    manifest: DatasetManifest,
    content: bytes,
    *,
    code_commit: str,
    seed: int,
    hyperparameters: Hyperparameters | None = None,
    reward: RewardConfig = DEFAULT_REWARD,
) -> Trained:
    """Train ``stage`` on the training split of a dataset version.

    Raises:
        ValueError: ``content`` is not that of ``manifest``.
        NoTrainingDataError: The training split gives no case or pair, or for ``REINFORCEMENT``
            no tactic feedback.
        pydantic.ValidationError: The fit diverged.
    """
    if artifact_ref(content) != manifest.content:
        raise ValueError("content does not match the dataset manifest")
    settings = hyperparameters or Hyperparameters()
    run = TrainingRun(
        stage=stage,
        dataset_name=manifest.name,
        dataset_version=manifest.version,
        split_hash=manifest.split.split_hash,
        content=manifest.content,
        code_commit=code_commit,
        seed=seed,
        hyperparameters=settings,
        numpy_version=np.__version__,
        reward=reward,
    )
    test_tasks = set(manifest.split.test)
    sides: dict[bool, list[ReplayExample]] = {False: [], True: []}
    for example in parse_examples(content):
        sides[example.task_id in test_tasks].append(example)
    rng = np.random.default_rng(seed)
    heads: dict[str, Head] = {}
    counts: dict[bool, dict[str, int]] = {False: {}, True: {}}
    scores: dict[bool, dict[str, float | None]] = {False: {}, True: {}}
    if stage is Stage.SUPERVISED:
        for name in (METHOD_HEAD, TACTIC_HEAD):
            cases = supervised_cases(sides[False], name)
            if not cases:
                continue
            heads[name] = _fit_labels(cases, settings, rng)
            for test, examples in sides.items():
                chosen = supervised_cases(examples, name)
                counts[test][name] = len(chosen)
                model = Model(heads=heads)
                scores[test][name] = _share(
                    model.rank(name, code)[0] == label for code, label in chosen
                )
    elif stage is Stage.PREFERENCE:
        pairs = preference_pairs(sides[False])
        if pairs:
            heads[METHOD_HEAD] = _fit_pairs(pairs, settings, rng)
            model = Model(heads=heads)
            for test, examples in sides.items():
                chosen_pairs = preference_pairs(examples)
                counts[test][METHOD_HEAD] = len(chosen_pairs)
                scores[test][METHOD_HEAD] = _share(
                    _ordered(model, code, better, worse) for code, better, worse in chosen_pairs
                )
    else:
        if not goal_transitions(sides[False], reward):
            raise NoTrainingDataError(
                "the training split has no tactic feedback; run mathlab-tactics replay before the "
                "dataset is built"
            )
        for name, read in (
            (TACTIC_HEAD, statement_transitions),
            (GOAL_TACTIC_HEAD, goal_transitions),
        ):
            moves = read(sides[False], reward)
            heads |= _fit_actor_critic(name, moves, discount_of(reward), settings, rng)
            model = Model(heads=heads)
            for test, examples in sides.items():
                seen = read(examples, reward)
                counts[test][name] = counts[test][value_head(name)] = len(seen)
                scores[test][name] = _first_choices(model, name, seen)
                scores[test][value_head(name)] = _ordered_values(model, name, seen)
    if not heads:
        raise NoTrainingDataError(f"the training split gives {stage.value} nothing to learn")
    document = _canonical(Model(heads=heads))
    train_score = {name: value for name, value in scores[False].items() if value is not None}
    report = TrainingReport(
        run=run,
        model=artifact_ref(document),
        train_cases=counts[False],
        test_cases=counts[True],
        train_score=train_score,
        test_score=scores[True],
    )
    return Trained(report=report, model=document)


def _share(hits: Iterable[bool]) -> float | None:
    values = list(hits)
    return sum(values) / len(values) if values else None


def _ordered(model: Model, lean_code: str, better: str, worse: str) -> bool:
    """A method the model does not know cannot be ordered and counts as wrong."""
    ranked = model.rank(METHOD_HEAD, lean_code)
    return better in ranked and worse in ranked and ranked.index(better) < ranked.index(worse)


def _first_choices(model: Model, head: str, moves: Iterable[Transition]) -> float | None:
    """Share of the solved states whose first choice belongs to an accepted script."""
    good: dict[str, set[str]] = {}
    for move in moves:
        if move.solved:
            good.setdefault(move.state, set()).add(move.action)
    return _share(model.rank(head, state)[0] in actions for state, actions in good.items())


def _ordered_values(model: Model, head: str, moves: Iterable[Transition]) -> float | None:
    """Share of the pairs of states whose values are in the order of their mean outcomes."""
    outcomes: dict[str, list[float]] = {}
    for move in moves:
        outcomes.setdefault(move.state, []).append(move.outcome)
    means = np.array([sum(found) / len(found) for found in outcomes.values()])
    values = np.array([model.value(head, state) for state in outcomes])
    right = total = 0
    for i in range(len(means)):
        gap = means[i + 1 :] - means[i]
        differs = np.abs(gap) > 1e-9  # equal outcomes may differ by rounding
        total += int(differs.sum())
        right += int((((values[i + 1 :] - values[i]) * gap > 0) & differs).sum())
    return right / total if total else None


def _initial(labels: int, rng: np.random.Generator) -> _Matrix:
    return rng.normal(scale=0.01, size=(labels, FEATURE_DIM))


def _head(labels: Sequence[str], weights: _Matrix) -> Head:
    return Head(
        labels=tuple(labels),
        weights=tuple(tuple(round(float(w), 8) for w in row) for row in weights),
    )


def _fit_labels(
    cases: Sequence[tuple[str, str]],
    settings: Hyperparameters,
    rng: np.random.Generator,
    case_weights: _Matrix | None = None,
) -> Head:
    """Softmax regression by full-batch gradient descent; ``case_weights`` have the mean 1."""
    labels = sorted({label for _, label in cases})
    inputs = np.stack([features(code) for code, _ in cases])
    targets = np.zeros((len(cases), len(labels)))
    targets[np.arange(len(cases)), [labels.index(label) for _, label in cases]] = 1
    weights = _initial(len(labels), rng)
    for _ in range(settings.epochs):
        logits = inputs @ weights.T
        exp = np.exp(logits - logits.max(axis=1, keepdims=True))
        probabilities = exp / exp.sum(axis=1, keepdims=True)
        residual = probabilities - targets
        if case_weights is not None:
            residual *= case_weights[:, None]
        gradient = residual.T @ inputs / len(cases)
        weights -= settings.learning_rate * (gradient + settings.l2 * weights)
    return _head(labels, weights)


def _fit_pairs(
    pairs: Sequence[tuple[str, str, str]],
    settings: Hyperparameters,
    rng: np.random.Generator,
) -> Head:
    """Pairwise logistic ranking: the preferred method shall score higher."""
    labels = sorted({method for _, better, worse in pairs for method in (better, worse)})
    inputs = np.stack([features(code) for code, _, _ in pairs])
    better = np.array([labels.index(b) for _, b, _ in pairs])
    worse = np.array([labels.index(w) for _, _, w in pairs])
    rows = np.arange(len(pairs))
    weights = _initial(len(labels), rng)
    for _ in range(settings.epochs):
        scores = inputs @ weights.T
        margin = scores[rows, better] - scores[rows, worse]
        pull = np.exp(-np.logaddexp(0, margin))  # 1 / (1 + e^margin) without overflow
        direction = np.zeros((len(pairs), len(labels)))
        np.add.at(direction, (rows, better), -pull)
        np.add.at(direction, (rows, worse), pull)
        gradient = direction.T @ inputs / len(pairs)
        weights -= settings.learning_rate * (gradient + settings.l2 * weights)
    return _head(labels, weights)


def _fit_actor_critic(
    head: str,
    moves: Sequence[Transition],
    discount: float,
    settings: Hyperparameters,
    rng: np.random.Generator,
) -> dict[str, Head]:
    """The value head and the policy head fitted against it."""
    critic = _fit_value(moves, settings)
    model = Model(heads={value_head(head): critic})
    advantages = np.array(
        [
            move.reward
            + (0.0 if move.next_state is None else discount * model.value(head, move.next_state))
            - model.value(head, move.state)
            for move in moves
        ]
    )
    weights = np.exp(np.minimum(advantages / TEMPERATURE, math.log(MAX_ACTION_WEIGHT)))
    cases = [(move.state, move.action) for move in moves]
    actor = _fit_labels(cases, settings, rng, weights / weights.mean())
    return {head: actor, value_head(head): critic}


def _fit_value(moves: Sequence[Transition], settings: Hyperparameters) -> Head:
    """Ridge regression in closed form; ``epochs`` and ``learning_rate`` do not matter here."""
    inputs = np.stack([features(move.state) for move in moves])
    penalty = math.sqrt(settings.l2 * len(moves)) * np.eye(FEATURE_DIM)
    outcomes = np.array([move.outcome for move in moves])
    weights = np.linalg.lstsq(
        np.vstack([inputs, penalty]), np.concatenate([outcomes, np.zeros(FEATURE_DIM)]), rcond=None
    )[0]
    return _head(["value"], weights[None, :])


def _canonical(model: BaseModel) -> bytes:
    text = json.dumps(model.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return f"{text}\n".encode()


def write_run(output: Path, trained: Trained) -> None:
    """Write ``model.json`` and ``report.json`` to the new folder ``output``.

    Raises:
        FileExistsError: ``output`` exists.
    """
    output.mkdir(parents=True)
    (output / "model.json").write_bytes(trained.model)
    (output / "report.json").write_bytes(_canonical(trained.report))


def load_export(folder: Path) -> tuple[DatasetManifest, bytes]:
    """The manifest and content of a folder written by ``mathlab-replay export``.

    Raises:
        ValueError: The files do not add up to the content the manifest names.
    """
    manifest = DatasetManifest.model_validate_json((folder / "manifest.json").read_bytes())
    lines = [
        line
        for side in ("train", "test")
        for line in (folder / f"{side}.jsonl").read_bytes().split(b"\n")
        if line
    ]
    ordered = sorted(lines, key=lambda line: ReplayExample.model_validate_json(line).attempt_id)
    content = b"".join(line + b"\n" for line in ordered)
    if artifact_ref(content) != manifest.content:
        raise ValueError(f"{folder} does not match its manifest")
    return manifest, content


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point of ``mathlab-train``; returns the exit code (1 on an error)."""
    parser = argparse.ArgumentParser(
        prog="mathlab-train", description=(__doc__ or "").splitlines()[0]
    )
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="train and write report.json and model.json")
    run.add_argument("dataset", type=Path, help="folder of mathlab-replay export")
    run.add_argument("output", type=Path, help="folder that does not exist yet")
    run.add_argument("--stage", type=Stage, choices=list(Stage), required=True)
    run.add_argument("--code-commit", required=True)
    run.add_argument("--seed", type=int, default=0)
    defaults = Hyperparameters()
    run.add_argument("--epochs", type=int, default=defaults.epochs)
    run.add_argument("--learning-rate", type=float, default=defaults.learning_rate)
    run.add_argument("--l2", type=float, default=defaults.l2)
    verify = sub.add_parser("verify", help="train again and compare with a written run")
    verify.add_argument("output", type=Path)
    verify.add_argument("dataset", type=Path)
    args = parser.parse_args(argv)
    try:
        manifest, content = load_export(args.dataset)
        if args.command == "run":
            trained = train(
                args.stage,
                manifest,
                content,
                code_commit=args.code_commit,
                seed=args.seed,
                hyperparameters=Hyperparameters(
                    epochs=args.epochs, learning_rate=args.learning_rate, l2=args.l2
                ),
            )
            write_run(args.output, trained)
            print(_line(trained.report))
        else:
            written = (args.output / "report.json").read_bytes()
            stored = TrainingReport.model_validate_json(written)
            document = (args.output / "model.json").read_bytes()
            again = train(
                stored.run.stage,
                manifest,
                content,
                code_commit=stored.run.code_commit,
                seed=stored.run.seed,
                hyperparameters=stored.run.hyperparameters,
                reward=stored.run.reward,
            )
            if _canonical(again.report) != written or again.model != document:
                raise ValueError(f"{args.output} differs from its rebuild")
            print(f"reproduced: {_line(stored)}")
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


def _line(report: TrainingReport) -> str:
    scores: Mapping[str, float | None] = report.test_score
    test = ", ".join(f"{k}={'-' if v is None else f'{v:.3f}'}" for k, v in scores.items())
    return f"{report.run.stage.value} {report.model} test: {test}"


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
