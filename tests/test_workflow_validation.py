"""Static validation of workflows (F-22.03)."""

from typing import Any

import pytest

from mathlab.core.workflow import Workflow
from mathlab.core.workflow_validation import (
    InvalidWorkflowError,
    IssueCode,
    require_valid,
    validate_workflow,
)
from mathlab.permissions import tool_rights
from mathlab.workflows import standard_workflows

BUDGET = {"max_model_calls": 1, "max_runtime_seconds": 1}


def agent(step: str, **more: Any) -> dict[str, Any]:
    return {"kind": "AGENT", "id": step, "title": step, "role": "GENERAL"} | more


PROOF = ("KERNEL_VERIFICATION", "FORBIDDEN_CONSTRUCTS")


def check(step: str, *kinds: str, **more: Any) -> dict[str, Any]:
    return {"kind": "CHECK", "id": step, "title": step, "checks": list(kinds or PROOF)} | more


def end(step: str, outcome: str = "SUCCESS") -> dict[str, Any]:
    return {"kind": "END", "id": step, "title": step, "outcome": outcome}


def edge(source: str, target: str, when: str | None = None) -> dict[str, Any]:
    return {"source": source, "target": target, "when": when}


def codes(
    steps: list[dict[str, Any]],
    transitions: list[dict[str, Any]],
    start: str = "CONFIRMED_STATEMENT",
    budget: dict[str, int] | None = BUDGET,
) -> set[tuple[IssueCode, str | None]]:
    workflow = Workflow.model_validate(
        {
            "title": "t",
            "start": {"input": start},
            "entry": steps[0]["id"],
            "steps": steps,
            "transitions": transitions,
            "budget": budget,
        }
    )
    return {(i.code, i.step) for i in validate_workflow(workflow, tool_rights())}


@pytest.mark.parametrize("name", sorted(standard_workflows()))
def test_the_standard_workflows_are_valid(name: str) -> None:
    require_valid(standard_workflows()[name], tool_rights())


def test_success_without_a_verification_step_is_rejected() -> None:
    found = codes([agent("work"), end("done")], [edge("work", "done")])
    assert found == {(IssueCode.MISSING_CHECK, "done")}


@pytest.mark.parametrize(
    ("step", "when"),
    [
        (check("c"), None),  # taken for a failed check as well
        (check("c"), "PARTIAL"),
        (check("c", "COUNTEREXAMPLE"), "SUCCEEDED"),
        (check("c", subject="LEMMAS"), "SUCCEEDED"),
    ],
)
def test_only_a_passed_check_of_the_target_counts(step: dict[str, Any], when: str | None) -> None:
    found = codes([step, end("done")], [edge("c", "done", when)])
    assert found == {(IssueCode.MISSING_CHECK, "done")}


def test_one_path_around_the_check_is_enough_to_reject() -> None:
    steps = [agent("work"), check("c"), end("done")]
    passed = [edge("work", "c", "SUCCEEDED"), edge("c", "done", "SUCCEEDED")]
    assert codes(steps, passed) == set()
    assert codes(steps, [*passed, edge("work", "done")]) == {(IssueCode.MISSING_CHECK, "done")}


@pytest.mark.parametrize(
    ("start", "outcome", "kinds"),
    [
        ("CONFIRMED_STATEMENT", "SUCCESS", PROOF),
        ("RAW_PROBLEM", "SUCCESS", ("SEMANTIC_FIDELITY", *PROOF)),
        ("CONJECTURE", "REFUTED", ("COUNTEREXAMPLE",)),
        ("RAW_PROBLEM", "REFUTED", ("SEMANTIC_FIDELITY", "COUNTEREXAMPLE")),
        ("RAW_PROBLEM", "COMPLETED", ("SEMANTIC_FIDELITY",)),
        ("CONFIRMED_STATEMENT", "COMPLETED", PROOF),
    ],
)
def test_each_claim_needs_its_own_checks(start: str, outcome: str, kinds: tuple[str, ...]) -> None:
    passed = [edge("c", "done", "SUCCEEDED")]
    assert codes([check("c", *kinds), end("done", outcome)], passed, start) == set()
    for missing in kinds:
        others = [k for k in kinds if k != missing] or ["TARGET_UNCHANGED"]
        found = codes([check("c", *others), end("done", outcome)], passed, start)
        assert found == {(IssueCode.MISSING_CHECK, "done")}, missing


def test_the_checks_of_a_claim_may_be_separate_steps() -> None:
    steps = [check("k", PROOF[0]), check("f", PROOF[1]), end("done")]
    assert codes(steps, [edge("k", "f", "SUCCEEDED"), edge("f", "done", "SUCCEEDED")]) == set()


def test_a_default_edge_that_is_never_taken_does_not_count() -> None:
    every = [edge("c", "no", result) for result in ("PARTIAL", "FAILED")]
    every.append(edge("c", "yes", "SUCCEEDED"))
    ends = [end("yes"), end("no", "FAILURE")]
    assert codes([check("c"), *ends], [*every, edge("c", "yes")]) == set()
    found = codes(
        [check("c"), *ends, agent("lost")], [*every, edge("c", "lost"), edge("lost", "no")]
    )
    assert found == {(IssueCode.UNREACHABLE_STEP, "lost")}


def test_failure_and_follow_up_ends_need_no_check() -> None:
    assert codes([agent("work"), end("no", "FAILURE")], [edge("work", "no")]) == set()
    done = [agent("work"), end("done", "COMPLETED")]
    assert codes(done, [edge("work", "done")], "FINISHED_RUN") == set()


def test_unreachable_steps_and_steps_without_exit_are_reported() -> None:
    steps = [agent("work"), end("no", "FAILURE"), agent("lost"), agent("stuck")]
    found = codes(steps, [edge("work", "stuck", "SUCCEEDED"), edge("work", "no")])
    assert found == {
        (IssueCode.UNREACHABLE_STEP, "lost"),
        (IssueCode.NO_EXIT, "lost"),
        (IssueCode.NO_EXIT, "stuck"),
    }


@pytest.mark.parametrize("cycle", [("a",), ("a", "b"), ("a", "b", "c")])
def test_a_cycle_needs_a_step_with_max_visits(cycle: tuple[str, ...]) -> None:
    edges = [edge(s, cycle[(i + 1) % len(cycle)], "SUCCEEDED") for i, s in enumerate(cycle)]
    edges += [edge(s, "no") for s in cycle]
    found = codes([*map(agent, cycle), end("no", "FAILURE")], edges)
    assert found == {(IssueCode.UNBOUNDED_CYCLE, "a")}
    bounded = [agent(s, max_visits=2 if s == cycle[-1] else None) for s in cycle]
    assert codes([*bounded, end("no", "FAILURE")], edges) == set()


def test_a_bounded_cycle_does_not_hide_an_unbounded_one() -> None:
    steps = [agent("a"), agent("b", max_visits=2), end("no", "FAILURE")]
    edges = [
        edge("a", "b", "SUCCEEDED"),
        edge("b", "a", "SUCCEEDED"),
        edge("a", "a", "PARTIAL"),
        edge("a", "no"),
        edge("b", "no"),
    ]
    assert codes(steps, edges) == {(IssueCode.UNBOUNDED_CYCLE, "a")}


def test_budget_and_tool_rights_are_required() -> None:
    steps = [
        agent("work", role="CRITIC", tools=["lean.verify"]),
        agent("who", role="NOBODY"),
        end("no", "FAILURE"),
    ]
    found = codes(steps, [edge("work", "who"), edge("who", "no")], budget=None)
    assert found == {
        (IssueCode.MISSING_BUDGET, None),
        (IssueCode.TOOL_NOT_ALLOWED, "work"),
        (IssueCode.UNKNOWN_ROLE, "who"),
    }


def test_the_error_names_every_violation() -> None:
    workflow = standard_workflows()["verification"].model_copy(update={"budget": None})
    with pytest.raises(InvalidWorkflowError, match="no budget") as error:
        require_valid(workflow, tool_rights())
    assert [i.code for i in error.value.issues] == [IssueCode.MISSING_BUDGET]
