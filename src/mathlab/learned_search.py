"""The learned value and policy models as inputs of the tree search (F-08.09).

``LearnedValue`` reads the value model V(s, b) (F-12.03), ``LearnedPolicy`` the tactic head of a
trained ranker (F-12.09). Both were learned from recorded solutions, so neither can be built for
``BLIND_REDISCOVERY``. They were trained on target statements; on subgoals their estimates are
untested.
"""

from collections.abc import Sequence
from typing import Literal

import numpy as np

from mathlab.core.run import OperatingMode
from mathlab.training import TACTIC_HEAD, Model, features
from mathlab.value_model import ValueModel


def _require_open_mode(mode: OperatingMode) -> None:
    if mode is OperatingMode.BLIND_REDISCOVERY:
        raise ValueError("learned models come from recorded solutions, not for BLIND_REDISCOVERY")


class LearnedValue:
    """V(goal, budget) as value of the tree search and as ``SolvabilityEstimator``."""

    basis: Literal["MODEL_ESTIMATE"] = "MODEL_ESTIMATE"

    def __init__(self, model: ValueModel, budget: int, *, mode: OperatingMode) -> None:
        _require_open_mode(mode)
        self._model = model
        self._budget = budget
        self._ref = model.estimate("", budget).model

    @property
    def name(self) -> str:
        return f"value-model {self._ref} (budget {self._budget})"

    def __call__(self, goal: str) -> float:
        return self._model.estimate(goal, self._budget).value


class LearnedPolicy:
    """Priors from the tactic head: a softmax over its scores for the goal.

    An action the head has no label for gets the lowest score of the head, so it can still be
    explored.
    """

    def __init__(self, model: Model, *, mode: OperatingMode) -> None:
        """Raises ``ValueError`` without a tactic head or in ``BLIND_REDISCOVERY``."""
        _require_open_mode(mode)
        head = model.heads.get(TACTIC_HEAD)
        if head is None or not head.labels:
            raise ValueError("the model has no tactic head")
        self._labels = {label: i for i, label in enumerate(head.labels)}
        self._weights = np.array(head.weights)

    def __call__(self, goal: str, actions: Sequence[str]) -> Sequence[float]:
        scores = self._weights @ features(goal)
        lowest = float(scores.min())
        chosen = np.array(
            [scores[self._labels[a]] if a in self._labels else lowest for a in actions]
        )
        shifted = np.exp(chosen - chosen.max(initial=0.0))
        return [float(weight) for weight in shifted]


__all__ = ["LearnedPolicy", "LearnedValue"]
