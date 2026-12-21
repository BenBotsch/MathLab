"""F-06.06: rule-based method selection with reason and alternatives (ARCH §5.2, §6.1, §7.2)."""

from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

import mathlab.methods
from mathlab.core.event_types import StrategySelected
from mathlab.knowledge.method_experience import MethodExperience, rebuild_experience
from mathlab.method_policy import (
    NoEligibleMethodError,
    ProblemContext,
    RulePolicy,
    selected_payload,
)
from mathlab.methods.registry import MethodRegistry
from mathlab.methods.schema import MethodDefinition, load_method
from mathlab.problems.problem_classifier import Classification, RuleClassifier, classified_payload
from mathlab.testing.events import Log, attempt_finished, attempt_started, sample_setup

INDUCTION = load_method(Path(mathlab.methods.__file__).parent / "induction_natural_numbers.yaml")
FACTS = frozenset(INDUCTION.preconditions)


def method(method_id: str, category: str, preconditions: tuple[str, ...] = ()) -> MethodDefinition:
    return INDUCTION.model_copy(
        update={
            "id": method_id,
            "category": category,
            "preconditions": preconditions or INDUCTION.preconditions,
        }
    )


def registry(*methods: MethodDefinition) -> MethodRegistry:
    reg = MethodRegistry()
    for m in methods:
        reg.register(m)
    return reg


def context(*suggested: str, facts: frozenset[str] = FACTS) -> ProblemContext:
    return ProblemContext(problem_class="number_theory", suggested=suggested, facts=facts)


def test_classifier_rank_decides_and_alternatives_carry_reasons() -> None:
    reg = registry(
        INDUCTION,
        method("proof.contradiction.basic", "contradiction"),
        method("proof.cases.parity", "case_analysis", ("parity_split_known",)),
    )
    policy = RulePolicy(reg, MethodExperience())

    selection = policy.select(context("mathematical_induction", "contradiction", "case_analysis"))

    assert selection.method.id == INDUCTION.id
    assert "suggestion 1" in selection.reason
    assert [(a.method, a.reason.split(":")[0]) for a in selection.alternatives] == [
        ("proof.contradiction.basic", "ranked lower"),
        ("proof.cases.parity", "preconditions not met"),
    ]
    assert "parity_split_known" in selection.alternatives[1].reason


def test_success_rate_breaks_ties_within_the_same_category() -> None:
    strong = method("proof.induction.strong", "induction")
    log = Log()
    problem = uuid4()
    log.add(
        "problem.classified",
        classified_payload(
            problem,
            Classification(domain="number_theory", methods=("x",), complexity=1),
            RuleClassifier(),
        ),
    )
    attempt = uuid4()
    log.add(
        "proof.attempt.started",
        attempt_started(
            attempt, None, problem_id=str(problem), strategy_id=strong.id, setup=sample_setup()
        ),
    )
    log.add("proof.attempt.finished", attempt_finished(attempt))
    log.add("proof.completed", {"attempt_id": str(attempt), "verification_result_id": str(uuid4())})
    policy = RulePolicy(registry(INDUCTION, strong), rebuild_experience(log.events))

    selection = policy.select(context("mathematical_induction"))

    assert selection.method.id == strong.id
    assert "success rate 1.00" in selection.reason
    assert "no finished attempts" in selection.alternatives[0].reason


def test_selection_is_deterministic_and_stored_as_event_payload() -> None:
    reg = registry(method("proof.b", "contradiction"), method("proof.a", "contradiction"))
    policy = RulePolicy(reg, MethodExperience())
    first, second = policy.select(context()), policy.select(context())
    assert first == second and first.method.id == "proof.a"

    problem = uuid4()
    payload = selected_payload(first, policy, problem_id=problem)
    stored = StrategySelected.model_validate(payload, strict=False)
    assert (stored.method, stored.method_version, stored.problem_id) == (
        "proof.a",
        first.method.version,
        problem,
    )
    assert (stored.policy, stored.policy_version, stored.reason) == ("rules", "2", first.reason)
    assert [a.method for a in stored.alternatives] == ["proof.b"]


def test_no_eligible_method_raises_with_reasons() -> None:
    policy = RulePolicy(registry(INDUCTION), MethodExperience())
    with pytest.raises(NoEligibleMethodError) as error:
        policy.select(context(facts=frozenset()))
    assert [a.method for a in error.value.alternatives] == [INDUCTION.id]


def test_a_method_that_is_not_executable_is_never_selected() -> None:
    planned = method("proof.a.planned", "contradiction").model_copy(
        update={"execution": "not_executable"}
    )
    policy = RulePolicy(registry(planned, INDUCTION), MethodExperience())

    selection = policy.select(context("contradiction"))

    assert selection.method.id == INDUCTION.id
    assert [(a.method, a.reason) for a in selection.alternatives] == [
        ("proof.a.planned", "method is not executable")
    ]
    with pytest.raises(NoEligibleMethodError):
        RulePolicy(registry(planned), MethodExperience()).select(context())


def test_the_algebra_hint_of_the_classifier_suggests_algebraic_manipulation() -> None:
    directory = Path(mathlab.methods.__file__).parent
    algebra = load_method(directory / "algebraic_manipulation.yaml")
    contradiction = load_method(directory / "contradiction.yaml")
    facts = frozenset(algebra.preconditions + contradiction.preconditions)
    policy = RulePolicy(registry(algebra, contradiction), MethodExperience())

    selection = policy.select(context("algebraic_manipulation", "contradiction", facts=facts))

    assert selection.method.id == "proof.algebra.manipulation"
    assert "category algebra is suggestion 1" in selection.reason


def test_policy_choice_without_reason_is_rejected() -> None:
    with pytest.raises(ValidationError):
        StrategySelected.model_validate({"method": "proof.a", "policy": "rules"}, strict=False)
