"""The learned Strategy Policy: a contextual bandit over the proof methods (ARCH §6.1; F-06.07).

The context is the target statement and its problem class, the arms are the executable methods, the
reward is 1 if the checker verified the attempt and 0 otherwise. ``fit`` estimates the reward of
every method with a ridge regression of its own (NumPy, ADR-0018) from recorded attempts.
``BanditPolicy`` chooses the eligible method with the highest estimate. It does not explore: the
training attempts cover every eligible method on every task, so no reward is missing.

``BanditPolicy`` has the interface of ``RulePolicy`` (``StrategyPolicy``) and filters with the same
``eligible_methods``. Its estimates are never evidence. They come from recorded solutions, so the
policy cannot be built for ``BLIND_REDISCOVERY``. Whether it may replace the rules is decided by
``mathlab.benchmarks.strategy_policy``.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Annotated, Self

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field, model_validator

from mathlab.core.run import OperatingMode
from mathlab.method_policy import ProblemContext, Selection, eligible_methods, ranked_selection
from mathlab.methods.registry import MethodRegistry
from mathlab.storage.artifacts import artifact_ref
from mathlab.training import FEATURE_DIM, features

POLICY = "contextual-bandit"
PENALTIES = (0.1, 0.3, 1.0, 3.0, 10.0, 30.0)
"""Ridge penalties ``fit`` chooses from, fixed before the first measurement."""
FOLDS = 5

_Array = NDArray[np.float64]
_Weight = Annotated[float, Field(allow_inf_nan=False)]


@dataclass(frozen=True)
class StrategyAttempt:
    """One finished attempt of a method on a task, with the verdict of the checker."""

    task: str
    lean_statement: str
    problem_class: str
    method: str
    solved: bool


class Arm(BaseModel):
    """The linear reward estimate of one method."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    intercept: _Weight
    weights: tuple[_Weight, ...]


class BanditModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    penalty: float = Field(gt=0, allow_inf_nan=False)
    classes: tuple[str, ...]
    """Problem classes seen in training; another class adds nothing to the estimate."""
    arms: dict[str, Arm] = Field(min_length=1)

    @model_validator(mode="after")
    def _shape(self) -> Self:
        if any(len(a.weights) != FEATURE_DIM + len(self.classes) for a in self.arms.values()):
            raise ValueError("the weights do not fit the inputs")
        return self

    def estimates(self, lean_statement: str, problem_class: str) -> dict[str, float]:
        """The estimated reward of every trained method. A linear value, no probability."""
        x = _inputs(lean_statement, problem_class, self.classes)
        return {m: arm.intercept + float(x @ np.array(arm.weights)) for m, arm in self.arms.items()}

    def document(self) -> bytes:
        return (self.model_dump_json(indent=1) + "\n").encode()


class BanditPolicy:
    """Selects the eligible method with the highest estimated reward."""

    name = POLICY

    def __init__(
        self, registry: MethodRegistry, model: BanditModel, *, mode: OperatingMode
    ) -> None:
        """Raises ``ValueError`` in ``BLIND_REDISCOVERY``."""
        if mode is OperatingMode.BLIND_REDISCOVERY:
            raise ValueError("the policy comes from recorded solutions, not for BLIND_REDISCOVERY")
        self._registry = registry
        self._model = model
        self.version = artifact_ref(model.document())
        """The hash of the model, so a stored choice names the weights that made it."""

    def select(self, context: ProblemContext) -> Selection:
        """Choose one method; every other registered method becomes an alternative.

        A method without training attempts ranks last. Ties go by method id.

        Raises:
            NoEligibleMethodError: No executable method has all its preconditions met.
            ValueError: The context has no target statement.
        """
        if context.lean_statement is None:
            raise ValueError("the learned policy needs the target statement")
        methods, ineligible = eligible_methods(self._registry, context)
        estimates = self._model.estimates(context.lean_statement, context.problem_class)
        methods.sort(key=lambda m: (m.id not in estimates, -estimates.get(m.id, 0.0), m.id))
        return ranked_selection(
            [
                (
                    m,
                    f"preconditions met; estimated reward {estimates[m.id]:.3f}"
                    if m.id in estimates
                    else "preconditions met; no training attempts",
                )
                for m in methods
            ],
            ineligible,
        )


def fit(attempts: Iterable[StrategyAttempt], penalties: Sequence[float] = PENALTIES) -> BanditModel:
    """Fit one arm per method. Deterministic, there is no seed.

    The penalty is the one whose choices solve the most tasks in a ``FOLDS``-fold cross-validation
    over the tasks of ``attempts``; of equal ones the largest.

    Raises:
        ValueError: No attempt is solved, so there is nothing to learn.
    """
    found = list(attempts)
    if not any(a.solved for a in found):
        raise ValueError("no solved attempt to learn from")
    tasks = sorted({a.task for a in found})
    fold = {task: index % FOLDS for index, task in enumerate(tasks)}
    ranked = sorted(penalties, reverse=True)
    if len(tasks) < FOLDS or len(ranked) == 1:
        return _fit(found, ranked[0])
    solved = []
    for penalty in ranked:
        total = 0
        for held_out in range(FOLDS):
            model = _fit([a for a in found if fold[a.task] != held_out], penalty)
            total += _solved(model, [a for a in found if fold[a.task] == held_out])
        solved.append(total)
    return _fit(found, ranked[solved.index(max(solved))])


def _solved(model: BanditModel, attempts: Sequence[StrategyAttempt]) -> int:
    """Tasks whose attempt with the highest estimate is solved."""
    best: dict[str, tuple[float, StrategyAttempt]] = {}
    estimates: dict[str, dict[str, float]] = {}
    for attempt in sorted(attempts, key=lambda a: (a.task, a.method)):
        if attempt.task not in estimates:
            estimates[attempt.task] = model.estimates(attempt.lean_statement, attempt.problem_class)
        value = estimates[attempt.task].get(attempt.method, float("-inf"))
        if attempt.task not in best or value > best[attempt.task][0]:
            best[attempt.task] = (value, attempt)
    return sum(attempt.solved for _, attempt in best.values())


def _fit(attempts: Sequence[StrategyAttempt], penalty: float) -> BanditModel:
    classes = tuple(sorted({a.problem_class for a in attempts}))
    one = {a.task: a for a in attempts}  # all attempts on a task share its statement and class
    inputs = {t: _inputs(a.lean_statement, a.problem_class, classes) for t, a in one.items()}
    arms = {}
    for method in sorted({a.method for a in attempts}):
        own = [a for a in attempts if a.method == method]
        x = np.stack([inputs[a.task] for a in own])
        y = np.array([float(a.solved) for a in own])
        # The intercept carries no penalty: centre both sides, then solve the ridge equations.
        centre, mean = x.mean(axis=0), float(y.mean())
        shifted = x - centre
        gram = shifted.T @ shifted + penalty * np.eye(x.shape[1])
        weights = np.linalg.solve(gram, shifted.T @ (y - mean))
        arms[method] = Arm(
            intercept=round(mean - float(centre @ weights), 8),
            weights=tuple(round(float(w), 8) for w in weights),
        )
    return BanditModel(penalty=penalty, classes=classes, arms=arms)


def _inputs(lean_statement: str, problem_class: str, classes: Sequence[str]) -> _Array:
    known = np.array([float(problem_class == c) for c in classes])
    return np.concatenate([features(lean_statement), known])


__all__ = [
    "FOLDS",
    "PENALTIES",
    "Arm",
    "BanditModel",
    "BanditPolicy",
    "StrategyAttempt",
    "fit",
]
