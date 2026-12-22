"""Payloads of the agents: lifecycle, tool calls, resources and usage."""

from uuid import UUID

from pydantic import Field

from mathlab.core.agent_messages import AgentResultMessage
from mathlab.core.payloads.base import Payload
from mathlab.core.primitives import JsonObject
from mathlab.core.run import WorkflowStep
from mathlab.core.status import AgentStatus


class AgentResultReported(Payload):
    """An agent reported a result (ARCH §6.3; F-07.02).

    ``message`` is the adopted message: a ``VERIFIED`` part without a known checker result is
    stored as ``UNRESOLVED`` and listed in ``downgraded_parts``.
    """

    message: AgentResultMessage
    downgraded_parts: tuple[str, ...] = ()


class ToolGrantRecord(Payload):
    """One tool right of an agent execution (F-17.13).

    ``parameters`` limits named parameters to the listed values; empty means unrestricted.
    """

    tool: str = Field(min_length=1)
    parameters: dict[str, list[str]] = Field(default_factory=dict)


class AgentStarted(Payload):
    """An agent execution started."""

    agent_id: str = Field(min_length=1)
    agent_version: str = Field(min_length=1)
    execution_id: UUID
    task_id: str | None = Field(default=None, min_length=1)
    """Task the orchestrator assigned to this execution (F-07.03)."""
    workflow_step: WorkflowStep | None = None
    """Step of workflow B (ARCH §7.2) the task belongs to, if any."""
    parent_task_id: str | None = Field(default=None, min_length=1)
    """Task whose agent handed this task back to the orchestrator (ARCH §6.4)."""
    role: str | None = Field(default=None, min_length=1)
    """Permission role of the agent (F-24.02); ``None`` in payloads before F-18.02."""
    goal: str | None = Field(default=None, min_length=1)
    """Mathematical goal of the task, if its input names one (F-18.02)."""
    model: str | None = Field(default=None, min_length=1)
    """Model the agent asks, if it uses one (F-18.02)."""
    inference: JsonObject | None = None
    """Inference configuration besides the model, e.g. prompt version and temperature."""
    tool_grants: list[ToolGrantRecord] | None = None
    """Tool rights of the execution's role (F-17.13); ``None`` in payloads before F-17.13."""


class AgentToolCalled(Payload):
    """An agent passed the permission check for a tool and called it (F-18.02).

    Written by the orchestrator; the call stays open until ``agent.tool.finished``.
    """

    agent_id: str = Field(min_length=1)
    execution_id: UUID
    call_id: UUID
    tool: str = Field(min_length=1)
    parameters: dict[str, str] = Field(default_factory=dict)


class AgentToolFinished(Payload):
    """A tool call of ``agent.tool.called`` returned; ``ok`` is false if it raised (F-18.02).

    ``tokens_used`` is the execution's model tokens so far, ``None`` if none were reported.
    """

    agent_id: str = Field(min_length=1)
    execution_id: UUID
    call_id: UUID
    tool: str = Field(min_length=1)
    ok: bool
    tokens_used: int | None = Field(default=None, ge=0)


class ReferenceSolutionDenied(Payload):
    """An agent asked for the reference solution in a mode that hides it (F-11.02).

    Written by the orchestrator; ``mode`` is the run's operating mode.
    """

    agent_id: str = Field(min_length=1)
    execution_id: UUID
    mode: str = Field(min_length=1)


class ResourceUsed(Payload):
    """An agent used an external resource, e.g. a known lemma or a search hit (F-11.02).

    ``kind`` names the resource type and ``reference`` identifies it, e.g. a Mathlib name or a
    URL. Written by the orchestrator, so every used resource of a run is retrievable.
    """

    agent_id: str = Field(min_length=1)
    execution_id: UUID
    kind: str = Field(min_length=1)
    reference: str = Field(min_length=1)


class UsageRecorded(Payload):
    """Resources and cost of one call of an agent, e.g. a model call (F-23.05; ARCH §9.2).

    Written by the orchestrator. ``operation`` names the call, e.g. ``model.complete``. Every
    measurement is ``None`` when not reported, which is not 0 (ADR-0003). ``cost`` is the
    provider's figure without a currency conversion.
    """

    agent_id: str = Field(min_length=1)
    execution_id: UUID
    operation: str = Field(min_length=1)
    model: str | None = Field(default=None, min_length=1)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    cost: float | None = Field(default=None, ge=0)
    cpu_seconds: float | None = Field(default=None, ge=0)
    gpu_seconds: float | None = Field(default=None, ge=0)
    peak_memory_bytes: int | None = Field(default=None, ge=0)


class AgentStatusChanged(Payload):
    """An agent execution changed its technical status (F-07.03).

    ``FAILED`` means the agent crashed, ``CANCELLED`` that the orchestrator ended it.
    """

    agent_id: str = Field(min_length=1)
    execution_id: UUID
    status: AgentStatus
    reason: str | None = None
