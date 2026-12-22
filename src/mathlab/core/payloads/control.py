"""Payloads of the interventions of people and of the commands of the Control API."""

from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from mathlab.core.levels import EpistemicLevel
from mathlab.core.payloads.base import Payload
from mathlab.core.primitives import ArtifactRef, JsonObject
from mathlab.core.provenance import SourceKind, SourceRef
from mathlab.core.run import BranchPriority, RunStatus


class BranchAllocation(Payload):
    """Iteration budget of one search branch (F-20.03)."""

    branch_id: UUID
    iterations: int = Field(ge=1)


class BranchPrioritized(Payload):
    """The priority of a search branch changed and its budget was shared anew (F-20.03).

    ``old_budget`` and ``new_budget`` list the iteration budget of every known branch before
    and after the change, so the redistribution is visible without replaying the controller.
    """

    branch_id: UUID
    old_priority: BranchPriority
    new_priority: BranchPriority
    old_budget: tuple[BranchAllocation, ...] = Field(min_length=1)
    new_budget: tuple[BranchAllocation, ...] = Field(min_length=1)
    reason: str | None = Field(default=None, min_length=1)


class BranchInvestigationRequested(Payload):
    """A person asked for a new linked attempt on a search branch (UI §10.3, §16.3; F-20.04).

    The orchestrator opens the new branch ``branch_id`` below ``parent_branch_id`` and queues a
    task for the agent of ``model_profile``; that agent writes the new ``proof.attempt.started``.
    The existing branch and its attempts stay as they are.
    """

    branch_id: UUID
    parent_branch_id: UUID
    proof_node_id: UUID | None = None
    task_id: str = Field(min_length=1)
    agent_id: str = Field(min_length=1)
    strategy: str = Field(min_length=1)
    max_runtime_seconds: float = Field(gt=0)
    model_profile: str = Field(min_length=1)
    reason: str | None = Field(default=None, min_length=1)


class HintAdded(Payload):
    """A person gave a mathematical hint to a subgoal or an agent (UI §5.3, §10.1; F-20.05).

    The text lives in the artifact store under ``artifact`` (events carry only artifact ids,
    F-02.07). ``hint_id`` stays the same across versions; a revised hint is a new event with the
    next ``version``, earlier versions stay. Exactly one of ``proof_node_id`` (subgoal) and
    ``agent_id`` names the target. ``author`` is the person (``SourceKind.HUMAN``) and
    ``command_id`` the Control API command that recorded the hint, so the audit event is its
    provenance. A hint is evidence, not proof: its ``epistemic_level`` is ``CONJECTURED`` until a
    formal check raises it with an event of its own.
    """

    hint_id: UUID
    version: int = Field(ge=1)
    artifact: ArtifactRef = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    proof_node_id: UUID | None = None
    agent_id: str | None = Field(default=None, min_length=1)
    author: SourceRef
    command_id: str = Field(min_length=1)
    epistemic_level: EpistemicLevel = EpistemicLevel.CONJECTURED

    @model_validator(mode="after")
    def _check(self) -> "HintAdded":
        if (self.proof_node_id is None) == (self.agent_id is None):
            raise ValueError("a hint targets exactly one of proof_node_id and agent_id")
        if self.author.kind is not SourceKind.HUMAN:
            raise ValueError("a hint is authored by a person")
        if self.epistemic_level is not EpistemicLevel.CONJECTURED:
            raise ValueError("a hint is CONJECTURED until it is formally checked")
        return self


class AgentFollowUpRequested(Payload):
    """A person asked for a new agent run linked to an earlier one (UI §5.3, §10.1; F-20.06).

    ``origin_execution_id`` is the agent execution the request refers to. The orchestrator queues
    the task ``task_id`` with the input of the original task for ``agent_id``: the same agent for
    a follow-up task, the agent of ``model_profile`` for an alternative model. The new execution's
    ``agent.started`` names ``task_id``, which links it to this request and so to the original
    run. ``instruction`` is a new versioned instruction; ``instruction_version`` counts the
    instructions sent for the same original execution, starting at 1. The original execution and
    its events stay as they are. ``strategy`` and ``max_runtime_seconds`` change the strategy
    and the time budget of the new attempt (UI §5.3; F-18.06).
    """

    origin_execution_id: UUID
    origin_agent_id: str = Field(min_length=1)
    origin_task_id: str = Field(min_length=1)
    task_id: str = Field(min_length=1)
    agent_id: str = Field(min_length=1)
    model_profile: str | None = Field(default=None, min_length=1)
    instruction: str | None = Field(default=None, min_length=1)
    instruction_version: int | None = Field(default=None, ge=1)
    strategy: str | None = Field(default=None, min_length=1)
    max_runtime_seconds: float | None = Field(default=None, gt=0)
    reason: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _check(self) -> "AgentFollowUpRequested":
        changes = (self.model_profile, self.instruction, self.strategy, self.max_runtime_seconds)
        if all(change is None for change in changes):
            raise ValueError(
                "a follow-up needs an instruction, a model profile, a strategy or a runtime"
            )
        if (self.instruction is None) != (self.instruction_version is None):
            raise ValueError("instruction and instruction_version go together")
        return self


class LemmaRecheckRequested(Payload):
    """A person asked for a new verification run of a lemma (UI §10.1; F-20.07).

    ``origin_execution_id`` is the agent execution whose ``lemma.verified`` with
    ``origin_verification_result_id`` is checked again, e.g. after a Mathlib change. The
    orchestrator queues ``task_id`` for ``agent_id`` with the input of the original task. The new
    check writes its own ``lemma.verified`` or ``proof.step.rejected`` with a new verification
    result and archive; the earlier result, its archive and its events stay as they are.
    """

    lemma_id: UUID
    origin_execution_id: UUID
    origin_verification_result_id: UUID
    task_id: str = Field(min_length=1)
    agent_id: str = Field(min_length=1)
    reason: str | None = Field(default=None, min_length=1)


class ExperimentVersionRequested(Payload):
    """A person changed the settings of a simulation and so asked for a new version (UI §10.1;
    F-20.08).

    ``origin_simulation_run_id`` is the run whose settings were changed, ``changes`` holds only
    what differs (``parameters`` merged key by key, ``seed``, ``precision``, ``tolerance``).
    The orchestrator queues ``task_id`` for ``agent_id`` with the settings of the origin plus
    ``changes``. The new run writes its own ``simulation.run.completed`` with ``version`` and
    ``derived_from``; the origin run, its samples and its result artifact stay as they are.
    """

    origin_simulation_run_id: UUID
    origin_execution_id: UUID
    version: int = Field(ge=2)
    changes: JsonObject
    task_id: str = Field(min_length=1)
    agent_id: str = Field(min_length=1)
    reason: str | None = Field(default=None, min_length=1)


EscalationReason = Literal["AMBIGUOUS_FORMALIZATION", "DIVERGENT_FORMALIZATIONS", "OTHER"]
"""Why an agent asks for a person (ARCH §21, UI §10; F-20.11)."""


class HumanEscalationRequested(Payload):
    """An agent asks a person to decide, e.g. on an ambiguous formalization (F-20.11).

    ``proof_node_id`` is the affected node; the search does not expand it or any goal below it
    until ``human.escalation.resolved`` names ``escalation_id``. The rest of the run goes on.
    """

    escalation_id: UUID
    proof_node_id: UUID
    agent_id: str = Field(min_length=1)
    execution_id: UUID
    reason_code: EscalationReason
    reason: str = Field(min_length=1)


class HumanEscalationResolved(Payload):
    """A person answered an escalation; its branch is searched again (F-20.11)."""

    escalation_id: UUID
    proof_node_id: UUID
    resolution: str = Field(min_length=1)


class CommandRecord(Payload):
    """A command as submitted to the Control API (UI §10.2, §16.3; F-14.04).

    ``command_type`` is kept as sent, so a rejected unknown type is still auditable.
    """

    command_id: str = Field(min_length=1, max_length=128)
    command_type: str = Field(min_length=1, max_length=128)
    requested_by: str = Field(min_length=1)
    expected_state_version: int = Field(ge=0)
    branch_id: UUID | None = None
    agent_id: str | None = Field(default=None, min_length=1)
    proof_node_id: UUID | None = None
    parameters: JsonObject = {}  # noqa: RUF012 - pydantic copies it


class CommandAccepted(Payload):
    """The server executed a command; audit event of the Control API (F-14.04).

    ``sender`` and ``sender_role`` name the principal the rights check ran for (F-20.10);
    ``requested_by`` in ``command`` is what the client claimed. Both are ``None`` in events
    written before F-20.10.
    """

    command: CommandRecord
    run_status: RunStatus
    sender: str | None = Field(default=None, min_length=1)
    sender_role: str | None = Field(default=None, min_length=1)


class CommandRejected(Payload):
    """The server refused a command and did not execute it (F-14.04)."""

    command: CommandRecord
    error: str = Field(min_length=1)
    """``ErrorType`` of the answer, e.g. ``VALIDATION_ERROR`` or ``CONFLICT``."""
    reason: str = Field(min_length=1)
    sender: str | None = Field(default=None, min_length=1)
    """Principal the rights check ran for (F-20.10), see ``CommandAccepted``."""
    sender_role: str | None = Field(default=None, min_length=1)
