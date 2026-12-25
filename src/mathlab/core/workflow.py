"""Declarative, versioned research workflows (UI §13.5, §20 stage 3; F-22.01).

A workflow says which steps run, with which agents, models, methods, tools and checks, where a
failure leads and which limits hold. Its transitions steer tasks, they are **not** mathematical
implications (UI §13.5). No field sets a verification status: a ``CHECK`` step only asks for the
checker, and the outcome of an ``END`` step is how the workflow ended, not what is proven.

The model rejects what cannot be read as a graph, such as a transition to a missing step.
Whether a workflow is sensible (unreachable steps, loops without an end, success without a
check, tool rights) is validated by F-22.03. Versions work as for profiles (F-07.15): saving
changed content creates the next version, a stored version never changes. Storage is
``mathlab.storage.workflows``.
"""

import hashlib
import json
from collections import Counter
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from mathlab.core.contracts import FailureCode
from mathlab.core.profile import ProfileRef
from mathlab.core.run import AgentQuota, OperatingMode, RunBudget

StepId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]


class _Part(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class StartInput(StrEnum):
    """What a workflow starts from."""

    RAW_PROBLEM = "RAW_PROBLEM"
    CONFIRMED_STATEMENT = "CONFIRMED_STATEMENT"
    FINISHED_RUN = "FINISHED_RUN"
    CONJECTURE = "CONJECTURE"


class CheckKind(StrEnum):
    """What a check step asks for (ARCH §7.1, §7.3, §7.5)."""

    SEMANTIC_FIDELITY = "SEMANTIC_FIDELITY"
    KERNEL_VERIFICATION = "KERNEL_VERIFICATION"
    FORBIDDEN_CONSTRUCTS = "FORBIDDEN_CONSTRUCTS"
    """No ``sorry``, unapproved axiom or other trust construct."""
    TARGET_UNCHANGED = "TARGET_UNCHANGED"
    INDEPENDENT_RECHECK = "INDEPENDENT_RECHECK"
    COUNTEREXAMPLE = "COUNTEREXAMPLE"


class StepResult(StrEnum):
    """How a step ended, as far as the control of tasks is concerned."""

    SUCCEEDED = "SUCCEEDED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


class CheckSubject(StrEnum):
    """What a check step checks; a check of lemmas says nothing about the target."""

    TARGET = "TARGET"
    LEMMAS = "LEMMAS"


class Outcome(StrEnum):
    """How a workflow ended. Not a verification status."""

    SUCCESS = "SUCCESS"
    """The target was proved."""
    COMPLETED = "COMPLETED"
    """The work is done; no mathematical claim."""
    REFUTED = "REFUTED"
    FAILURE = "FAILURE"


class StopReason(StrEnum):
    """Why an execution of a workflow stopped."""

    END_REACHED = "END_REACHED"
    NO_TRANSITION = "NO_TRANSITION"
    VISIT_LIMIT = "VISIT_LIMIT"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    ABORTED = "ABORTED"
    """A step raised or was cancelled."""


class StartCondition(_Part):
    input: StartInput
    modes: tuple[OperatingMode, ...] = ()
    """Operating modes it may start in; empty means every mode."""


class _Step(_Part):
    id: StepId
    title: str = Field(min_length=1)
    max_visits: int | None = Field(default=None, ge=1)
    """How often a run may enter the step; ``None`` leaves it to the budget."""


class AgentStep(_Step):
    """Work of agents of one role."""

    kind: Literal["AGENT"] = "AGENT"
    role: str = Field(min_length=1)
    """A role of ``mathlab.permissions``."""
    tools: tuple[str, ...] = ()
    """Tools of ``mathlab.permissions`` the step uses."""
    methods: tuple[str, ...] = ()
    """Ids of proof methods (strategies); empty means the method register decides."""
    model: str | None = None
    """A name in ``Workflow.models``; ``None`` for a step without its own model."""
    parallel: int = Field(default=1, ge=1)
    quota: AgentQuota | None = None


class CheckStep(_Step):
    """A check by the trusted side, never by the agent that made the result."""

    kind: Literal["CHECK"] = "CHECK"
    checks: tuple[CheckKind, ...] = Field(min_length=1)
    subject: CheckSubject = CheckSubject.TARGET


class ApprovalStep(_Step):
    """A person decides; ``SUCCEEDED`` is their consent."""

    kind: Literal["APPROVAL"] = "APPROVAL"
    question: str = Field(min_length=1)


class EndStep(_Step):
    kind: Literal["END"] = "END"
    outcome: Outcome


Step = Annotated[AgentStep | CheckStep | ApprovalStep | EndStep, Field(discriminator="kind")]


class Transition(_Part):
    """After ``source`` ended with ``when``, ``target`` is the next task."""

    source: StepId
    target: StepId
    when: StepResult | None = None
    """``None``: every result no other transition of the source names."""
    failures: tuple[FailureCode, ...] = ()
    """Error workflow for these failure classes; empty means every failure."""

    @model_validator(mode="after")
    def _failures_need_a_failure(self) -> Self:
        if self.failures and self.when is not StepResult.FAILED:
            raise ValueError("failures are only allowed with when=FAILED")
        return self


class Workflow(_Part):
    """The content of one workflow version; the name and version live in the store."""

    title: str = Field(min_length=1)
    description: str = ""
    start: StartCondition
    entry: StepId
    steps: tuple[Step, ...] = Field(min_length=1)
    transitions: tuple[Transition, ...] = ()
    models: dict[str, ProfileRef] = Field(default_factory=dict)
    """Profile versions (F-07.15) the agent steps refer to by name."""
    budget: RunBudget | None = None

    @model_validator(mode="after")
    def _is_a_graph(self) -> Self:
        ids = Counter(step.id for step in self.steps)
        problems = [f"duplicate step {name}" for name, count in ids.items() if count > 1]
        if self.entry not in ids:
            problems.append(f"unknown entry step {self.entry}")
        ends = {step.id for step in self.steps if isinstance(step, EndStep)}
        for t in self.transitions:
            problems += [f"unknown step {n}" for n in (t.source, t.target) if n not in ids]
            if t.source in ends:
                problems.append(f"end step {t.source} has a transition")
        cases = Counter(
            (t.source, t.when, code) for t in self.transitions for code in t.failures or (None,)
        )
        problems += [f"ambiguous transitions from {s}" for (s, _, _), n in cases.items() if n > 1]
        problems += [
            f"step {step.id} names unknown model {step.model}"
            for step in self.steps
            if isinstance(step, AgentStep) and step.model and step.model not in self.models
        ]
        if problems:
            raise ValueError("; ".join(problems))
        return self


def workflow_hash(workflow: Workflow) -> str:
    """``sha256:`` hash of the canonical JSON of ``workflow``."""
    canonical = json.dumps(workflow.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode()).hexdigest()


class WorkflowRef(BaseModel):
    """One workflow version, e.g. the one a run executes."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    name: str = Field(min_length=1)
    version: int = Field(ge=1)
    content_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")


__all__ = [
    "AgentStep",
    "ApprovalStep",
    "CheckKind",
    "CheckStep",
    "EndStep",
    "Outcome",
    "StartCondition",
    "StartInput",
    "Step",
    "StepResult",
    "StopReason",
    "Transition",
    "Workflow",
    "WorkflowRef",
    "workflow_hash",
]
