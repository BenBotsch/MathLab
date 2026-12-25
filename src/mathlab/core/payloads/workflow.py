"""Events of a workflow execution (F-22.04).

They record which version ran, under which environment and seed, and the decisions taken. None
of them states anything about the correctness of a proof.
"""

from pydantic import Field

from mathlab.core.contracts import FailureCode
from mathlab.core.payloads.base import Payload
from mathlab.core.run import OperatingMode
from mathlab.core.workflow import Outcome, StepResult, StopReason, WorkflowRef


class WorkflowRunStarted(Payload):
    """A run began to execute a workflow version; enough to repeat it."""

    workflow: WorkflowRef
    environment_fingerprint: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    seed: int = Field(ge=0)
    mode: OperatingMode


class WorkflowStepStarted(Payload):
    """A step of the workflow was entered."""

    step: str = Field(min_length=1)
    visit: int = Field(ge=1)
    seed: int = Field(ge=0)
    """Derived from the run seed, the step and the visit."""


class WorkflowStepFinished(Payload):
    """A step ended; ``next_step`` is the decision taken from its result."""

    step: str = Field(min_length=1)
    visit: int = Field(ge=1)
    result: StepResult
    failure: FailureCode | None = None
    next_step: str | None = None
    """``None`` if no transition covers the result."""
    model_calls: int = Field(default=0, ge=0)


class WorkflowRunFinished(Payload):
    """The execution stopped; ``outcome`` is set only if an end step was reached."""

    reason: StopReason
    outcome: Outcome | None = None
    step: str = Field(min_length=1)
    """The step at which it stopped."""
