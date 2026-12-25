import itertools

import pytest
from pydantic import ValidationError

from mathlab.engines.lean_check import AxiomReport
from mathlab.reward import (
    DEFAULT_REWARD,
    REWARD_1,
    RewardConfig,
    RewardWeights,
    StepSignals,
    score,
    step_reward,
)


def step(**values: object) -> StepSignals:
    base: dict[str, object] = {
        "success": False,
        "verified": 0,
        "progress": 0,
        "novelty": 0,
        "compute": 0,
        "errors": 0,
        "unwanted_axioms": (),
    }
    return StepSignals.model_validate(base | values)


def config(gamma: float | None = None, **weights: float) -> RewardConfig:
    values = dict.fromkeys(RewardWeights.model_fields, 0.0) | weights
    return RewardConfig(version="test", weights=RewardWeights(**values), gamma=gamma)


def test_the_sum_adds_gains_and_subtracts_costs() -> None:
    weights = config(success=10, verified=2, progress=3, novelty=5, compute=7, errors=11).weights
    signals = step(success=True, verified=1, progress=1, novelty=1, compute=1, errors=1)

    assert step_reward(weights, signals) == 10 + 2 + 3 + 5 - 7 - 11


@pytest.mark.parametrize("values", list(itertools.product((0.0, 1e12), repeat=6)))
def test_unwanted_axioms_exclude_whatever_the_weights(values: tuple[float, ...]) -> None:
    weights = dict(zip(RewardWeights.model_fields, values, strict=True))
    report = AxiomReport(
        theorem="t",
        axioms=("sorryAx",),
        rejected=("sorryAx",),
        sorry=("sorryAx",),
        extra_trust=(),
        custom=(),
    )
    # The bad step is not the successful one: the whole trajectory is excluded.
    steps = [
        step(verified=5, unwanted_axioms=report.rejected),
        step(success=True, verified=5, progress=1, novelty=5),
    ]

    result = score(config(**weights), steps)

    assert result.rewards is None
    assert result.excluded_axioms == ("sorryAx",)


def test_a_single_step_with_unwanted_axioms_has_no_sum() -> None:
    with pytest.raises(ValueError, match="no reward"):
        step_reward(DEFAULT_REWARD.weights, step(unwanted_axioms=("myAxiom",)))


def test_shaping_adds_the_discounted_potential_difference() -> None:
    steps = [step(verified=1), step(success=True)]

    shaped = score(config(gamma=0.5, success=1, verified=1), steps, [2.0, 4.0, 0.0])

    assert shaped.rewards == (1 + 0.5 * 4 - 2, 1 + 0.5 * 0 - 4)


@pytest.mark.parametrize(
    ("gamma", "potentials"),
    [(0.9, None), (None, [0.0, 0.0]), (0.9, [1.0]), (0.9, [0.0, 1.0])],
)
def test_potentials_must_fit(gamma: float | None, potentials: list[float] | None) -> None:
    with pytest.raises(ValueError, match="potentials"):
        score(config(gamma=gamma), [step()], potentials)


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_non_finite_potentials_and_rewards_are_refused(bad: float) -> None:
    with pytest.raises(ValueError, match="finite"):
        score(config(gamma=0.9), [step()], [bad, 0.0])
    with pytest.raises(ValueError, match="finite"):
        score(config(verified=1e308), [step(verified=10)])


@pytest.mark.parametrize(
    ("reward", "version", "content_hash"),
    [
        (
            REWARD_1,
            "reward-1",
            "sha256:c9fefdfc62f51f56276cf56d9cf8baeede68253d671ddf85d81c67c5ae4e37cc",
        ),
        (
            DEFAULT_REWARD,
            "reward-2",
            "sha256:9af772458be7a2a8459e81c24b258a6b1e4d9456b2ba34047e0ffe6deb6378fd",
        ),
    ],
)
def test_the_named_values_belong_to_their_version(
    reward: RewardConfig, version: str, content_hash: str
) -> None:
    # A changed default needs a new version and a new hash here.
    assert (reward.version, reward.content_hash) == (version, content_hash)


@pytest.mark.parametrize(
    "signals",
    list(itertools.product((0.0, 1.0, 1e6), (0.0, 1.0, 1e6), (0.0, 1.0, 1e6), (0.0, 1.0))),
)
def test_the_default_never_pays_for_a_step_that_does_not_finish_the_proof(
    signals: tuple[float, ...],
) -> None:
    verified, progress, novelty, errors = signals
    values = {"verified": verified, "progress": progress, "novelty": novelty, "errors": errors}

    assert step_reward(DEFAULT_REWARD.weights, step(**values)) <= 0
    assert step_reward(DEFAULT_REWARD.weights, step(**values, compute=0.01)) < 0
    # The finishing step earns no more by accepting more on the way.
    assert step_reward(DEFAULT_REWARD.weights, step(success=True, **values)) <= 1


def test_weights_are_non_negative_and_finite() -> None:
    for bad in (-1.0, float("nan"), float("inf")):
        with pytest.raises(ValidationError):
            config(errors=bad)


def test_a_changed_weight_under_an_old_version_is_refused() -> None:
    stored = DEFAULT_REWARD.model_dump()
    stored["weights"]["errors"] = 0.0

    with pytest.raises(ValidationError, match="content_hash"):
        RewardConfig.model_validate(stored)
    assert config(errors=1).content_hash != config(errors=2).content_hash
