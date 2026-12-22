"""The unit of work the orchestrator hands to an agent (ARCH §6.4)."""

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.primitives import JsonObject
from mathlab.core.run import WorkflowStep


class AgentTask(BaseModel):
    """One unit of work for one agent. Carries only what the agent needs (ARCH §6.4)."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    task_id: str = Field(min_length=1)
    agent_id: str = Field(min_length=1)
    workflow_step: WorkflowStep | None = None
    input: JsonObject = Field(default_factory=dict)
    parent_task_id: str | None = Field(default=None, min_length=1)
    max_runtime_seconds: float | None = Field(default=None, gt=0)
    """Time budget of this task alone (F-20.04); the agent is cancelled when it is spent."""
