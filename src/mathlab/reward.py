"""Reward function and potential-based shaping (ARCH §10.3; F-12.04).

``R = w_s·success + w_v·verified + w_p·progress + w_n·novelty - w_c·compute - w_e·errors``

The formula and the default weights are a **design hypothesis**, not a validated reward
(ARCH §10.3). F-12.05 compared variants: under the first weights, ``REWARD_1``, a trivial verified
lemma earns more than it costs, so a trained policy pads its proofs. ``DEFAULT_REWARD`` therefore
pays for nothing but the whole target (F-12.19): a step that does not finish the proof never earns
anything, and using budget or being rejected costs. Denser feedback belongs into shaping.
``RewardConfig`` names the weights with a version and stores their values, and every
``mathlab.training.TrainingRun`` carries one.

Unwanted axioms are not a term of the sum. A trajectory with such an axiom in any step is
excluded: it gets no reward at all, so no choice of weights can trade it against other signals.
The reward only steers training; it never sets a verification status.

Shaping (optional, ``gamma`` set) adds ``gamma·Φ(s_{t+1}) - Φ(s_t)`` to each step. The potential
of the final state must be 0, otherwise shaping could change which policy is best. The learner must
also discount the rewards with the same ``gamma``: a plain sum is only safe with ``gamma = 1``.
"""

import hashlib
import math
from collections.abc import Sequence
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

from mathlab.problems.leakage import FINGERPRINT_PATTERN

Weight = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Signal = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class RewardWeights(_Frozen):
    """The six weights; costs are subtracted, so all of them are non-negative."""

    success: Weight
    verified: Weight
    progress: Weight
    novelty: Weight
    compute: Weight
    errors: Weight


class RewardConfig(_Frozen):
    """A versioned reward; change ``version`` whenever a value changes."""

    version: str = Field(min_length=1)
    weights: RewardWeights
    gamma: float | None = Field(default=None, ge=0, le=1)
    """Discount of the potential-based shaping; ``None`` switches shaping off."""

    @computed_field  # type: ignore[prop-decorator]
    @property
    def content_hash(self) -> str:
        """Over version and values, so a changed value under an old version is visible."""
        body = self.model_dump_json(exclude={"content_hash"})
        return f"sha256:{hashlib.sha256(body.encode()).hexdigest()}"

    @model_validator(mode="before")
    @classmethod
    def _check_stored_hash(cls, data: object) -> object:
        if not isinstance(data, dict) or "content_hash" not in data:
            return data
        rest = {key: value for key, value in data.items() if key != "content_hash"}
        if cls.model_validate(rest).content_hash != data["content_hash"]:
            raise ValueError("content_hash does not match the reward values")
        return rest


REWARD_1 = RewardConfig(
    version="reward-1",
    weights=RewardWeights(
        success=1.0, verified=0.1, progress=0.1, novelty=0.05, compute=0.1, errors=0.02
    ),
)
"""The first default (F-12.04), kept for comparison. It pays for padding, do not train with it."""

DEFAULT_REWARD = RewardConfig(
    version="reward-2",
    weights=RewardWeights(
        success=1.0, verified=0.0, progress=0.0, novelty=0.0, compute=0.1, errors=0.02
    ),
)
"""``REWARD_1`` without its three bonuses. ``progress`` keeps the weight 0: verified progress
(F-09.07) can be raised with trivial subgoals. A weight for it needs a new version and a check that
padding does not pay."""


class StepSignals(_Frozen):
    """What one step of a trajectory showed; all from checked or measured facts."""

    success: bool
    """The checker accepted the whole target with this step."""
    verified: Signal
    """Proof steps or lemmas the checker accepted."""
    progress: Signal
    """Rise of the run's ``verified_progress`` in this step (F-09.07); no caller fills it yet."""
    novelty: Signal
    """Verified lemmas that were new."""
    compute: Signal
    """Share of the attempt budget this step used."""
    errors: Signal
    """Steps the checker rejected."""
    unwanted_axioms: tuple[str, ...]
    """``AxiomReport.rejected`` of the check; required, so it cannot be left out."""


class TrajectoryReward(_Frozen):
    """The rewards of a trajectory, or the axioms that exclude it."""

    config_hash: str = Field(pattern=FINGERPRINT_PATTERN)
    rewards: tuple[Annotated[float, Field(allow_inf_nan=False)], ...] | None
    """One per step, shaped if ``gamma`` is set; ``None`` if the trajectory is excluded."""
    excluded_axioms: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _excluded_has_no_reward(self) -> Self:
        if (self.rewards is None) != bool(self.excluded_axioms):
            raise ValueError("a trajectory has rewards exactly when no axiom excludes it")
        return self


def step_reward(weights: RewardWeights, step: StepSignals) -> float:
    """The unshaped sum for a step without unwanted axioms.

    Raises:
        ValueError: The step has unwanted axioms and therefore no reward.
    """
    if step.unwanted_axioms:
        raise ValueError("a step with unwanted axioms has no reward")
    return (
        weights.success * step.success
        + weights.verified * step.verified
        + weights.progress * step.progress
        + weights.novelty * step.novelty
        - weights.compute * step.compute
        - weights.errors * step.errors
    )


def score(
    config: RewardConfig,
    steps: Sequence[StepSignals],
    potentials: Sequence[float] | None = None,
) -> TrajectoryReward:
    """The reward of a trajectory under ``config``.

    Args:
        config: Weights and, for shaping, ``gamma``.
        steps: The signals in order.
        potentials: ``Φ(s_0) … Φ(s_n)``, one more than ``steps``, ending with 0. Required
            exactly when ``config.gamma`` is set.

    Raises:
        ValueError: ``potentials`` do not fit the config and the steps, or a potential or
            reward is not finite.
    """
    if (potentials is None) != (config.gamma is None):
        raise ValueError("potentials are needed exactly when gamma is set")
    if potentials is not None and (len(potentials) != len(steps) + 1 or potentials[-1] != 0):
        raise ValueError("potentials need one value per state and end with 0")
    if potentials is not None and not all(map(math.isfinite, potentials)):
        raise ValueError("potentials must be finite")
    axioms = tuple(sorted({axiom for step in steps for axiom in step.unwanted_axioms}))
    if axioms:
        return TrajectoryReward(
            config_hash=config.content_hash, rewards=None, excluded_axioms=axioms
        )
    rewards = [step_reward(config.weights, step) for step in steps]
    if potentials is not None and config.gamma is not None:
        rewards = [
            reward + config.gamma * potentials[t + 1] - potentials[t]
            for t, reward in enumerate(rewards)
        ]
    return TrajectoryReward(config_hash=config.content_hash, rewards=tuple(rewards))
