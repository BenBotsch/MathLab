"""The contextual bandit behind the interface of the rule policy (F-06.07)."""

import pytest
from pydantic import ValidationError

from mathlab.core.event_types import StrategySelected
from mathlab.core.run import OperatingMode
from mathlab.learned_strategy import BanditModel, BanditPolicy, StrategyAttempt, fit
from mathlab.method_policy import NoEligibleMethodError, ProblemContext, selected_payload
from test_strategy_policy import FACTS, method, registry

OPEN = OperatingMode.ASSISTED_REDISCOVERY
SUM, STAR = "proof.sum", "proof.star"
REGISTRY = registry(method(SUM, "algebra"), method(STAR, "algebra"))


def attempts(count: int = 10) -> list[StrategyAttempt]:
    """``proof.sum`` solves exactly the sums, ``proof.star`` exactly the products."""
    return [
        StrategyAttempt(
            task=f"{symbol}{i}",
            lean_statement=f"theorem t{i} : a{i} {symbol} b{i}",
            problem_class="algebra",
            method=arm,
            solved=(symbol == "+") == (arm == SUM),
        )
        for i in range(count)
        for symbol in "+*"
        for arm in (SUM, STAR)
    ]


def context(statement: str | None, facts: frozenset[str] = FACTS) -> ProblemContext:
    return ProblemContext(
        problem_class="algebra", suggested=("algebra",), facts=facts, lean_statement=statement
    )


def test_the_policy_chooses_by_statement_and_gives_its_estimates_as_reason() -> None:
    policy = BanditPolicy(REGISTRY, fit(attempts()), mode=OPEN)

    chosen = policy.select(context("theorem new : x + y"))

    assert chosen.method.id == SUM
    assert policy.select(context("theorem new : x * y")).method.id == STAR
    assert chosen.reason.startswith("preconditions met; estimated reward ")
    assert [a.method for a in chosen.alternatives] == [STAR]
    assert chosen.alternatives[0].reason.startswith("ranked lower: preconditions met; estimated")


def test_the_choice_is_stored_like_that_of_the_rules_and_names_the_weights() -> None:
    model = fit(attempts())
    policy = BanditPolicy(REGISTRY, model, mode=OPEN)

    payload = selected_payload(policy.select(context("theorem new : x + y")), policy)

    stored = StrategySelected.model_validate(payload, strict=False)
    assert (stored.method, stored.policy) == (SUM, "contextual-bandit")
    assert stored.policy_version == policy.version
    other = BanditPolicy(REGISTRY, fit(attempts(), penalties=(7.0,)), mode=OPEN)
    assert other.version != policy.version


def test_a_method_with_an_open_precondition_is_never_chosen() -> None:
    reg = registry(method(SUM, "algebra", ("ring",)), method(STAR, "algebra"))
    policy = BanditPolicy(reg, fit(attempts()), mode=OPEN)

    selection = policy.select(context("theorem new : x + y"))

    assert selection.method.id == STAR
    assert selection.alternatives[0].reason == "preconditions not met: ring"
    with pytest.raises(NoEligibleMethodError):
        policy.select(context("theorem new : x + y", facts=frozenset()))


def test_a_method_without_training_attempts_ranks_last() -> None:
    reg = registry(method("proof.a", "algebra"), method(SUM, "algebra"), method(STAR, "algebra"))

    selection = BanditPolicy(reg, fit(attempts()), mode=OPEN).select(context("theorem n : x"))

    assert selection.alternatives[-1].method == "proof.a"
    assert "no training attempts" in selection.alternatives[-1].reason


def test_the_policy_needs_a_statement_and_is_closed_in_blind_runs() -> None:
    model = fit(attempts())
    with pytest.raises(ValueError, match="target statement"):
        BanditPolicy(REGISTRY, model, mode=OPEN).select(context(None))
    with pytest.raises(ValueError, match="BLIND_REDISCOVERY"):
        BanditPolicy(REGISTRY, model, mode=OperatingMode.BLIND_REDISCOVERY)


def test_the_fit_is_deterministic_and_survives_storage() -> None:
    model = fit(attempts())

    assert fit(reversed(attempts())) == model
    assert BanditModel.model_validate_json(model.document()) == model


def test_the_fit_takes_the_largest_of_equally_good_penalties() -> None:
    assert fit(attempts(), penalties=(0.1, 0.2)).penalty == 0.2
    # With an enormous penalty both arms look alike, so cross-validation prefers the small one.
    assert fit(attempts(), penalties=(0.1, 1e12)).penalty == 0.1
    assert fit(attempts(2), penalties=(0.1, 0.2)).penalty == 0.2  # too few tasks for the folds


def test_nothing_is_learned_without_a_solved_attempt() -> None:
    with pytest.raises(ValueError, match="no solved attempt"):
        fit([a for a in attempts() if not a.solved])


def test_weights_that_do_not_fit_the_inputs_are_rejected() -> None:
    document = fit(attempts()).model_dump()
    with pytest.raises(ValidationError, match="do not fit"):
        BanditModel.model_validate({**document, "classes": ("algebra", "other")})
