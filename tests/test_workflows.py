"""Workflow schema and the standard workflows A to E (F-22.01)."""

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from mathlab.core.run import RunBudget
from mathlab.core.workflow import (
    AgentStep,
    CheckKind,
    CheckStep,
    EndStep,
    Outcome,
    StartInput,
    StepResult,
    Workflow,
    workflow_hash,
)
from mathlab.methods.registry import MethodRegistry
from mathlab.permissions import ROLE_PERMISSIONS, AgentRole, Tool
from mathlab.workflows import load_workflow, standard_workflows

STANDARD = standard_workflows()
METHODS = Path(__file__).resolve().parents[1] / "src" / "mathlab" / "methods"


def small(**changes: Any) -> dict[str, Any]:
    content: dict[str, Any] = {
        "title": "t",
        "start": {"input": "CONFIRMED_STATEMENT"},
        "entry": "work",
        "steps": [
            {"kind": "AGENT", "id": "work", "title": "w", "role": "GENERAL"},
            {"kind": "END", "id": "done", "title": "d", "outcome": "SUCCESS"},
        ],
        "transitions": [{"source": "work", "target": "done"}],
    }
    return content | changes


def test_the_standard_workflows_are_a_to_e_of_the_architecture_and_the_lemmas() -> None:
    assert {name: (w.title[:10], w.start.input) for name, w in STANDARD.items()} == {
        "problem_intake": ("Workflow A", StartInput.RAW_PROBLEM),
        "strategic_exploration": ("Workflow B", StartInput.CONFIRMED_STATEMENT),
        "verification": ("Workflow C", StartInput.CONFIRMED_STATEMENT),
        "post_processing": ("Workflow D", StartInput.FINISHED_RUN),
        "refutation": ("Workflow E", StartInput.CONJECTURE),
        "lemma_extraction": ("Lemma-Extr", StartInput.FINISHED_RUN),
    }


@pytest.mark.parametrize(
    ("name", "checks"),
    [
        ("problem_intake", {CheckKind.SEMANTIC_FIDELITY}),
        ("strategic_exploration", {CheckKind.KERNEL_VERIFICATION, CheckKind.FORBIDDEN_CONSTRUCTS}),
        (
            "verification",
            {
                CheckKind.KERNEL_VERIFICATION,
                CheckKind.FORBIDDEN_CONSTRUCTS,
                CheckKind.INDEPENDENT_RECHECK,
                CheckKind.TARGET_UNCHANGED,
            },
        ),
        ("post_processing", set()),
        ("lemma_extraction", {CheckKind.KERNEL_VERIFICATION, CheckKind.FORBIDDEN_CONSTRUCTS}),
        ("refutation", {CheckKind.COUNTEREXAMPLE}),
    ],
)
def test_each_standard_workflow_asks_for_its_checks(name: str, checks: set[CheckKind]) -> None:
    found = {c for s in STANDARD[name].steps if isinstance(s, CheckStep) for c in s.checks}
    assert found == checks


def test_every_step_is_reachable_and_an_end_is_reachable_from_it() -> None:
    for name, workflow in STANDARD.items():
        after = {s.id: set[str]() for s in workflow.steps}
        for transition in workflow.transitions:
            after[transition.source].add(transition.target)

        def reach(start: str, edges: dict[str, set[str]] = after) -> set[str]:
            seen, todo = {start}, [start]
            while todo:
                new = edges[todo.pop()] - seen
                seen |= new
                todo += new
            return seen

        ends = {s.id for s in workflow.steps if isinstance(s, EndStep)}
        assert reach(workflow.entry) == set(after), name
        assert all(reach(step) & ends for step in after), name


def test_exploration_succeeds_only_after_the_target_passed_its_check() -> None:
    workflow = STANDARD["strategic_exploration"]
    passed = ("check_attempt", StepResult.SUCCEEDED)
    after = {s.id: set[str]() for s in workflow.steps}
    for transition in workflow.transitions:
        if (transition.source, transition.when) != passed:
            after[transition.source].add(transition.target)
    seen, todo = {workflow.entry}, [workflow.entry]
    while todo:
        new = after[todo.pop()] - seen
        seen |= new
        todo += new
    assert "unsolved" in seen and "proven" not in seen


def test_agent_steps_name_existing_roles_with_the_right_to_their_tools() -> None:
    for name, workflow in STANDARD.items():
        for step in workflow.steps:
            if isinstance(step, AgentStep):
                rights = ROLE_PERMISSIONS[AgentRole(step.role)]
                assert all(rights.may_call(Tool(t), {}) for t in step.tools), (name, step.id)


def test_strategies_and_budget_of_a_step_can_be_named() -> None:
    registry = MethodRegistry()
    registry.load_directory(METHODS)
    workflow = Workflow.model_validate(
        small(
            steps=[
                {
                    "kind": "AGENT",
                    "id": "work",
                    "title": "w",
                    "role": "TACTIC_GENERATOR",
                    "methods": ["proof.direct"],
                    "quota": {"max_model_calls": 3},
                    "model": "prover",
                },
                {"kind": "END", "id": "done", "title": "d", "outcome": "SUCCESS"},
            ],
            models={
                "prover": {"name": "default", "version": 2, "content_hash": "sha256:" + "0" * 64}
            },
            budget={"max_model_calls": 10, "max_runtime_seconds": 60},
        )
    )

    step = workflow.steps[0]
    assert isinstance(step, AgentStep)
    assert registry.get(step.methods[0]).id == "proof.direct"
    assert workflow.budget == RunBudget(max_model_calls=10, max_runtime_seconds=60)
    end = workflow.steps[1]
    assert isinstance(end, EndStep) and end.outcome is Outcome.SUCCESS


def test_error_workflows_can_differ_per_failure_class() -> None:
    workflow = Workflow.model_validate(
        small(
            transitions=[
                {"source": "work", "target": "done", "when": "FAILED"},
                {
                    "source": "work",
                    "target": "work",
                    "when": "FAILED",
                    "failures": ["RESOURCE_EXHAUSTION"],
                },
            ]
        )
    )
    assert len(workflow.transitions) == 2


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"entry": "nowhere"}, "unknown entry step nowhere"),
        ({"transitions": [{"source": "work", "target": "gone"}]}, "unknown step gone"),
        ({"transitions": [{"source": "done", "target": "work"}]}, "end step done has a"),
        (
            {"transitions": [{"source": "work", "target": "done"}] * 2},
            "ambiguous transitions from work",
        ),
        (
            {"transitions": [{"source": "work", "target": "done", "failures": ["SYNTAX_ERROR"]}]},
            "failures are only allowed",
        ),
        ({"steps": small()["steps"] * 2}, "duplicate step work"),
        (
            {"steps": [{"kind": "AGENT", "id": "work", "title": "w", "role": "X", "model": "m"}]},
            "unknown model m",
        ),
        ({"verification_status": "VERIFIED"}, "Extra inputs are not permitted"),
    ],
)
def test_what_is_not_a_graph_is_rejected(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        Workflow.model_validate(small(**changes))


def test_the_hash_covers_the_content(tmp_path: Path) -> None:
    one = Workflow.model_validate(small())
    assert workflow_hash(one) == workflow_hash(Workflow.model_validate_json(one.model_dump_json()))
    assert workflow_hash(one) != workflow_hash(Workflow.model_validate(small(title="u")))

    path = tmp_path / "w.yaml"
    path.write_text("title: t\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        load_workflow(path)
