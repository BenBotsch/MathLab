"""Static validation of workflows (F-22.03, UI §20 stage 3).

The rules look at the graph only. They do not replace the verification backend: a workflow that
passes them still cannot set a verification status.
"""

from collections.abc import Callable, Mapping, Set
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from mathlab.core.workflow import (
    AgentStep,
    CheckKind,
    CheckStep,
    CheckSubject,
    EndStep,
    Outcome,
    StartInput,
    StepResult,
    Transition,
    Workflow,
)


class IssueCode(StrEnum):
    MISSING_CHECK = "MISSING_CHECK"
    UNREACHABLE_STEP = "UNREACHABLE_STEP"
    NO_EXIT = "NO_EXIT"
    UNBOUNDED_CYCLE = "UNBOUNDED_CYCLE"
    MISSING_BUDGET = "MISSING_BUDGET"
    UNKNOWN_ROLE = "UNKNOWN_ROLE"
    TOOL_NOT_ALLOWED = "TOOL_NOT_ALLOWED"


class Issue(BaseModel):
    """One violated rule; ``step`` is ``None`` for the workflow as a whole."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: IssueCode
    step: str | None
    message: str


class InvalidWorkflowError(ValueError):
    """A workflow violates at least one rule."""

    def __init__(self, issues: tuple[Issue, ...]) -> None:
        super().__init__("; ".join(issue.message for issue in issues))
        self.issues = issues


def validate_workflow(workflow: Workflow, tool_rights: Mapping[str, Set[str]]) -> tuple[Issue, ...]:
    """All violations of ``workflow``; empty if it is valid.

    Args:
        workflow: The workflow to check.
        tool_rights: The tools each agent role may call, by role name.
    """
    return (
        *_missing_checks(workflow),
        *_unreachable_and_stuck(workflow),
        *_unbounded_cycles(workflow),
        *_missing_budget(workflow),
        *_tool_rights(workflow, tool_rights),
    )


def require_valid(workflow: Workflow, tool_rights: Mapping[str, Set[str]]) -> None:
    """Raise unless ``workflow`` is valid.

    Raises:
        InvalidWorkflowError: With every violation.
    """
    if issues := validate_workflow(workflow, tool_rights):
        raise InvalidWorkflowError(issues)


def _live(workflow: Workflow) -> list[Transition]:
    """The transitions that can be taken.

    A default transition is dead if every result of its step has a transition of its own.
    """
    covered: dict[str, set[StepResult]] = {}
    for t in workflow.transitions:
        if t.when is not None and not t.failures:
            covered.setdefault(t.source, set()).add(t.when)
    return [
        t
        for t in workflow.transitions
        if t.when is not None or covered.get(t.source, set()) != set(StepResult)
    ]


def _reach(workflow: Workflow, start: str, follow: Callable[[Transition], bool]) -> set[str]:
    seen, todo = {start}, [start]
    while todo:
        source = todo.pop()
        for transition in _live(workflow):
            target = transition.target
            if transition.source == source and target not in seen and follow(transition):
                seen.add(target)
                todo.append(target)
    return seen


_PROOF = (CheckKind.KERNEL_VERIFICATION, CheckKind.FORBIDDEN_CONSTRUCTS)


def _required_checks(start: StartInput, outcome: Outcome) -> tuple[CheckKind, ...]:
    """The checks a run must have passed to end with ``outcome``."""
    # A statement formalised from raw text may not say what was asked.
    fidelity = (CheckKind.SEMANTIC_FIDELITY,) if start is StartInput.RAW_PROBLEM else ()
    if outcome is Outcome.SUCCESS:
        return (*fidelity, *_PROOF)
    if outcome is Outcome.REFUTED:
        return (*fidelity, CheckKind.COUNTEREXAMPLE)
    if outcome is Outcome.COMPLETED and start is not StartInput.FINISHED_RUN:
        # An intake and a follow-up of a finished run end without a claim about a proof.
        return fidelity or _PROOF
    return ()


def _missing_checks(workflow: Workflow) -> list[Issue]:
    issues = []
    for end in workflow.steps:
        if not isinstance(end, EndStep):
            continue
        for check in _required_checks(workflow.start.input, end.outcome):
            passing = {
                s.id
                for s in workflow.steps
                if isinstance(s, CheckStep)
                and s.subject is CheckSubject.TARGET
                and check in s.checks
            }

            def without_passing(t: Transition, passing: set[str] = passing) -> bool:
                return not (t.source in passing and t.when is StepResult.SUCCEEDED)

            if end.id in _reach(workflow, workflow.entry, without_passing):
                message = f"end step {end.id} is reachable without a passed {check} of the target"
                issues.append(Issue(code=IssueCode.MISSING_CHECK, step=end.id, message=message))
    return issues


def _unreachable_and_stuck(workflow: Workflow) -> list[Issue]:
    reachable = _reach(workflow, workflow.entry, lambda _: True)
    ends = {s.id for s in workflow.steps if isinstance(s, EndStep)}
    issues = []
    for step in workflow.steps:
        if step.id not in reachable:
            message = f"step {step.id} cannot be reached"
            issues.append(Issue(code=IssueCode.UNREACHABLE_STEP, step=step.id, message=message))
        if not _reach(workflow, step.id, lambda _: True) & ends:
            message = f"no end step can be reached from {step.id}"
            issues.append(Issue(code=IssueCode.NO_EXIT, step=step.id, message=message))
    return issues


def _unbounded_cycles(workflow: Workflow) -> list[Issue]:
    """Every cycle needs a step with ``max_visits``."""
    unbounded = {s.id for s in workflow.steps if s.max_visits is None}
    issues = []
    reported: set[str] = set()
    for step in workflow.steps:
        if step.id not in unbounded or step.id in reported:
            continue
        after = {
            t.target for t in workflow.transitions if t.source == step.id and t.target in unbounded
        }
        back: set[str] = set()
        for target in after:
            back |= _reach(workflow, target, lambda t: t.target in unbounded)
        if step.id in back:
            cycle = {
                other
                for other in back
                if step.id in _reach(workflow, other, lambda t: t.target in unbounded)
            }
            reported |= cycle
            message = f"cycle through {', '.join(sorted(cycle))} has no step with max_visits"
            issues.append(Issue(code=IssueCode.UNBOUNDED_CYCLE, step=step.id, message=message))
    return issues


def _missing_budget(workflow: Workflow) -> list[Issue]:
    if workflow.budget is not None:
        return []
    return [Issue(code=IssueCode.MISSING_BUDGET, step=None, message="the workflow has no budget")]


def _tool_rights(workflow: Workflow, tool_rights: Mapping[str, Set[str]]) -> list[Issue]:
    issues = []
    for step in workflow.steps:
        if not isinstance(step, AgentStep):
            continue
        if step.role not in tool_rights:
            message = f"step {step.id} names the unknown role {step.role}"
            issues.append(Issue(code=IssueCode.UNKNOWN_ROLE, step=step.id, message=message))
            continue
        for tool in step.tools:
            if tool not in tool_rights[step.role]:
                message = f"role {step.role} may not call {tool} (step {step.id})"
                issues.append(Issue(code=IssueCode.TOOL_NOT_ALLOWED, step=step.id, message=message))
    return issues
