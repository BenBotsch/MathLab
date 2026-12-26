"""Control API with server acknowledgement (UI §5.3, §10.2, §16.3; F-14.04).

``POST /runs/{run_id}/commands`` executes one command and answers with a ``CommandAck`` that
carries the run status and the new state version, or with a typed error. The router is
separate from the read endpoints (UI §5.3); the UI shows a state such as "paused" only after
the acknowledgement (UI §10.2).

Command types; all but ``branch.investigate``, ``branch.prioritize``, ``agent.follow_up``,
``agent.stop`` and ``hint.add`` are run-wide; ``lemma.recheck``, ``escalation.resolve`` and
``experiment.change_parameters`` name their lemma, escalation or simulation in the parameters:

* ``run.pause``: needs a running run; ``parameters.reason`` is optional.
* ``run.resume``: needs a paused run.
* ``run.stop``: needs a running or paused run and ``parameters.confirm == true``, because
  stopping is destructive (UI §10.2). The run ends with ``run.completed`` (``CANCELLED``) once
  the orchestrator has wound its agents down, so the acknowledgement still names the status
  at the time of the request.
* ``run.budget``: needs a running or paused run; ``parameters.limits`` maps budget fields
  (``max_model_calls``, ``max_tokens``, ``max_runtime_seconds``, ``max_cpu_seconds``,
  ``max_gpu_seconds``) to their new value, ``parameters.reason`` is optional (F-20.02). A value
  above the ``BudgetQuota`` is rejected as ``VALIDATION_ERROR`` naming the quota, and a field
  without a quota cannot be changed. A value below what the run used already is a ``CONFLICT``.
  The run writes ``budget.updated`` with the new limits.
* ``branch.investigate``: needs a running or paused run and ``branch_id``, optionally
  ``proof_node_id`` (UI §10.3, §16.3; F-20.04). ``parameters.strategy`` and
  ``parameters.model_profile`` are non-empty strings, ``parameters.max_runtime_seconds`` a
  positive number within the runtime quota, ``parameters.reason`` is optional. The run writes
  ``branch.investigation.requested`` with a new branch id and starts a linked attempt; a profile
  without an agent is a ``CONFLICT``.
* ``branch.prioritize``: needs a running or paused run and ``branch_id`` (UI §10.1; F-20.13).
  ``parameters.priority`` is ``LOW``, ``NORMAL`` or ``HIGH``, ``parameters.reason`` is
  optional. The run shares the branch budget of its proof search anew and writes
  ``branch.prioritized`` with the old and new budget. A branch unknown to the search, an
  unchanged priority or a run without proof search is a ``CONFLICT``.

* ``agent.follow_up``: needs a running or paused run and the ``agent_id`` of the original agent
  (UI §5.3, §10.1; F-20.06). ``parameters.execution_id`` names the original agent execution,
  ``parameters.instruction`` is a new instruction (follow-up task) and
  ``parameters.model_profile`` an alternative model, ``parameters.strategy`` a changed strategy
  and ``parameters.max_runtime_seconds`` a time budget within the runtime quota (F-18.06); at
  least one of them is given, the strings are non-empty, ``parameters.reason`` is optional.
  The run writes
  ``agent.follow_up.requested`` and starts a new agent run linked to the original one; the
  original history stays as it is. An unknown execution, an execution of another agent or a
  profile without an agent is a ``CONFLICT``.

* ``agent.stop``: needs a running or paused run, the ``agent_id`` and
  ``parameters.execution_id`` of one active execution of that agent and
  ``parameters.confirm == true`` (UI §10.1; F-18.06); ``parameters.reason`` is optional. Only
  that execution is cancelled and ends ``CANCELLED``; the run and the other agents go on. An
  execution of another agent or one that is not active is a ``CONFLICT``.

* ``lemma.recheck``: needs a running or paused run; ``parameters.lemma_id`` names a lemma this
  run has verified, ``parameters.reason`` is optional (UI §10.1; F-20.07). The run writes
  ``lemma.recheck.requested`` and checks the lemma again with the original verification task;
  the new check archives its own verification result, the earlier one stays. A lemma without
  verification in this run is a ``CONFLICT``.

* ``experiment.change_parameters``: needs a running or paused run; ``parameters.simulation_run_id``
  names a simulation this run has completed and ``parameters.changes`` the new settings, at
  least one of ``parameters`` (an object, merged key by key into the settings of that run),
  ``seed`` (integer), ``precision`` (``float32`` or ``float64``) and ``tolerance`` (a number of
  at least 0); ``parameters.reason`` is optional (UI §10.1; F-20.08). The run writes
  ``experiment.version.requested`` and starts the simulation again with the changed settings as
  the next version of the experiment. The new run has its own result and samples; the earlier
  version stays retrievable under its run id. A simulation of another run, a task that is not a
  single simulation, settings the engine rejects and changes that change nothing are a
  ``CONFLICT``.

* ``escalation.resolve``: needs a running or paused run; ``parameters.escalation_id`` names an
  open ``human.escalation.requested``, ``parameters.resolution`` is the person's non-empty answer
  (ARCH §21, UI §10; F-20.11). The run writes ``human.escalation.resolved`` and searches the
  blocked branch again. An escalation that is not open is a ``CONFLICT``.

* ``hint.add``: needs a running or paused run and exactly one target, ``proof_node_id`` for a
  subgoal or ``agent_id`` for an agent (UI §5.3, §10.1; F-20.05). ``parameters.text`` is the
  non-empty hint of at most ``HINT_MAX_BYTES`` bytes, ``parameters.hint_id`` optionally names an
  earlier hint to revise. The text goes to the artifact store as ``text/markdown``; the run
  writes ``hint.added`` with the artifact, the next version, the sender as author and the
  ``command_id``, at level ``CONJECTURED``. An unknown agent or hint, a changed target or a
  service without artifact store is a ``CONFLICT``.

Any other type is rejected. In particular there is no command that sets a verification status:
only the verification backend sets ``VERIFIED`` (WORKFLOW invariant).

Every command that names a run gets exactly one audit event, ``command.accepted`` or
``command.rejected``. Its ``event_id`` is derived from ``(run_id, command_id)``, so a resent
command finds the earlier outcome in the event store and returns it without running again. A
resent ``command_id`` with a different body is a ``CONFLICT``; that refusal is audited under a
fresh ``event_id``. A lock serialises commands in this process (ADR-0004), so a retry that
arrives while the first attempt runs waits for its outcome. If the process dies between
executing a command and storing its audit event, a retry executes it again; ADR-0004 accepts
this loss window.

``expected_state_version`` detects concurrent commands (UI §10.2, §18.2; F-14.05). The state
version of a run is the sequence of its last *accepted* command audit event, 0 before the first
one; the acknowledgement returns it as ``state_version``. Agent events do not change it, so a
client can pause a busy run without racing the agents. A command whose expected version differs
is rejected with ``CONFLICT`` naming the current version; the client reloads and resends under a
new ``command_id``. A resend of an already answered ``command_id`` repeats the first answer and
is not checked again. The version is read from the event store once per run and then kept in
memory, so it survives a restart.
"""

import asyncio
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Protocol
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from mathlab.access import (
    DEFAULT_BUDGET_QUOTA,
    LOCAL_PROFILE,
    AccessDeniedError,
    BudgetQuota,
    Principal,
    authorize_command,
)
from mathlab.api.body_limits import LimitedRoute
from mathlab.api.errors import ApiError, ErrorType
from mathlab.api.principal import current_principal
from mathlab.bus import ResearchEventBus
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import CommandAccepted, CommandRecord, CommandRejected
from mathlab.core.event_versions import current_version
from mathlab.core.primitives import ArtifactRef, JsonObject
from mathlab.core.provenance import SourceKind, SourceRef
from mathlab.core.run import BranchPriority, Run, RunStatus
from mathlab.core.secrets import redact
from mathlab.orchestrator import (
    EXPERIMENT_CHANGES,
    AgentStopError,
    BranchPriorityError,
    BudgetChangeError,
    EscalationError,
    ExperimentChangeError,
    FollowUpError,
    HintError,
    InvestigationError,
    LemmaRecheckError,
)
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.events import EventDraft

COMMAND_NAMESPACE = uuid5(NAMESPACE_URL, "urn:mathlab:command")


class CommandSink(Protocol):
    """Idempotent append plus lookup by ``event_id``, as ``PostgresEventStore`` offers."""

    def append(self, draft: EventDraft) -> EventEnvelope: ...

    def get(self, event_id: UUID) -> EventEnvelope | None: ...

    def read(self, run_id: UUID, after_sequence: int = 0) -> list[EventEnvelope]: ...


class RunController(Protocol):
    """Control surface of a running run; ``RunControl`` satisfies it."""

    @property
    def run(self) -> Run: ...

    async def pause(self, reason: str | None = None) -> None: ...

    async def resume(self) -> None: ...

    def stop(self) -> None: ...

    def change_budget(self, limits: Mapping[str, int | float], reason: str | None = None) -> None:
        """Raises ``BudgetChangeError`` if the run cannot take the new limits."""
        ...

    def investigate(
        self,
        parent_branch_id: UUID,
        *,
        strategy: str,
        max_runtime_seconds: float,
        model_profile: str,
        proof_node_id: UUID | None = None,
        reason: str | None = None,
    ) -> UUID:
        """Raises ``InvestigationError`` if the run cannot start the attempt."""
        ...

    def prioritize(
        self, branch_id: UUID, priority: BranchPriority, reason: str | None = None
    ) -> object:
        """Raises ``BranchPriorityError`` if the run cannot change the priority."""
        ...

    def follow_up(
        self,
        origin_execution_id: UUID,
        *,
        instruction: str | None = None,
        model_profile: str | None = None,
        strategy: str | None = None,
        max_runtime_seconds: float | None = None,
        reason: str | None = None,
    ) -> str:
        """Raises ``FollowUpError`` if the run cannot start the new agent run."""
        ...

    def recheck_lemma(self, lemma_id: UUID, reason: str | None = None) -> str:
        """Raises ``LemmaRecheckError`` if the run has no verified lemma ``lemma_id``."""
        ...

    def change_experiment(
        self, simulation_run_id: UUID, changes: JsonObject, reason: str | None = None
    ) -> str:
        """Raises ``ExperimentChangeError`` if the run cannot start the new version."""
        ...

    def resolve_escalation(self, escalation_id: UUID, resolution: str) -> None:
        """Raises ``EscalationError`` if ``escalation_id`` is not open."""
        ...

    def stop_agent(self, execution_id: UUID, reason: str | None = None) -> None:
        """Raises ``AgentStopError`` if the execution is not active."""
        ...

    def execution_agent(self, execution_id: UUID) -> str | None:
        """The agent of an execution of this run, ``None`` if unknown."""
        ...

    def add_hint(
        self,
        *,
        text: str,
        artifact: ArtifactRef,
        author: SourceRef,
        command_id: str,
        proof_node_id: UUID | None = None,
        agent_id: str | None = None,
        hint_id: UUID | None = None,
    ) -> object:
        """Raises ``HintError`` if the run cannot take the hint."""
        ...


class CommandRequest(BaseModel):
    """Body of ``POST /runs/{run_id}/commands`` (UI §16.3)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    command_id: str = Field(min_length=1, max_length=128)
    type: str = Field(min_length=1, max_length=128)
    run_id: UUID
    branch_id: UUID | None = None
    agent_id: str | None = Field(default=None, min_length=1)
    proof_node_id: UUID | None = None
    requested_by: str = Field(min_length=1)
    expected_state_version: int = Field(ge=0)
    parameters: JsonObject = {}

    def record(self) -> CommandRecord:
        return CommandRecord(
            command_id=self.command_id,
            command_type=self.type,
            requested_by=self.requested_by,
            expected_state_version=self.expected_state_version,
            branch_id=self.branch_id,
            agent_id=self.agent_id,
            proof_node_id=self.proof_node_id,
            # Audit events carry no secrets (UI §18.3, F-20.10).
            parameters=redact(self.parameters),
        )


class CommandAck(BaseModel):
    """Server acknowledgement of an executed command."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: Literal["accepted"] = "accepted"
    command_id: str
    run_id: UUID
    run_status: RunStatus
    state_version: int = Field(description="Sequence of the audit event; the new state version.")
    audit_event_id: UUID
    duplicate: bool = Field(description="True if this repeats the answer to an earlier send.")


COMMAND_TYPES = frozenset(
    {
        "run.pause",
        "run.resume",
        "run.stop",
        "run.budget",
        "branch.investigate",
        "branch.prioritize",
        "agent.follow_up",
        "agent.stop",
        "hint.add",
        "lemma.recheck",
        "experiment.change_parameters",
        "escalation.resolve",
    }
)
_REQUIRED_STATUS = {
    "run.pause": {RunStatus.RUNNING},
    "run.resume": {RunStatus.PAUSED},
    "run.stop": {RunStatus.RUNNING, RunStatus.PAUSED},
    "run.budget": {RunStatus.RUNNING, RunStatus.PAUSED},
    "branch.investigate": {RunStatus.RUNNING, RunStatus.PAUSED},
    "branch.prioritize": {RunStatus.RUNNING, RunStatus.PAUSED},
    "agent.follow_up": {RunStatus.RUNNING, RunStatus.PAUSED},
    "agent.stop": {RunStatus.RUNNING, RunStatus.PAUSED},
    "lemma.recheck": {RunStatus.RUNNING, RunStatus.PAUSED},
    "experiment.change_parameters": {RunStatus.RUNNING, RunStatus.PAUSED},
    "escalation.resolve": {RunStatus.RUNNING, RunStatus.PAUSED},
    "hint.add": {RunStatus.RUNNING, RunStatus.PAUSED},
}
HINT_MAX_BYTES = 16 * 1024
"""Upper bound of a hint text, the inline limit of the artifact store (F-02.07)."""
_INTEGER_LIMITS = frozenset({"max_model_calls", "max_tokens", "max_runtime_seconds"})


class _RejectedError(Exception):
    def __init__(self, error: ErrorType, reason: str) -> None:
        self.error, self.reason = error, reason


def audit_event_id(run_id: UUID, command_id: str) -> UUID:
    return uuid5(COMMAND_NAMESPACE, f"{run_id}/{command_id}")


class CommandService:
    """Validates, executes and audits commands for the runs that ``controllers`` serves."""

    def __init__(
        self,
        sink: CommandSink,
        controllers: Mapping[UUID, RunController],
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        bus: ResearchEventBus | None = None,
        quota: BudgetQuota = DEFAULT_BUDGET_QUOTA,
        artifacts: ArtifactStore | None = None,
    ) -> None:
        """Audit events go through ``bus`` if given, so the live stream shows them.

        ``quota`` bounds every ``run.budget`` change (F-20.02). ``artifacts`` stores hint texts
        (F-20.05); without it ``hint.add`` is refused.
        """
        self._quota = quota
        self._artifacts = artifacts
        self._sink = sink
        self._bus = bus
        self._controllers = controllers
        self._clock = clock
        self._lock = asyncio.Lock()
        self._versions: dict[UUID, int] = {}

    async def submit(
        self,
        run_id: UUID,
        request: CommandRequest,
        trace: UUID,
        principal: Principal = LOCAL_PROFILE,
    ) -> CommandAck:
        """Execute ``request`` once if ``principal`` holds its right (F-24.03).

        Raises:
            ApiError: The command was rejected; the rejection is audited.
        """
        async with self._lock:
            event_id = audit_event_id(run_id, request.command_id)
            earlier = await asyncio.to_thread(self._sink.get, event_id)
            if earlier is not None:
                if _recorded(earlier) == request.record():
                    return _replay(earlier)
                reason = "command_id was used for another command"
                payload = CommandRejected(
                    command=request.record(),
                    error=ErrorType.CONFLICT.value,
                    reason=reason,
                    **_sender(principal),
                )
                await self._audit(uuid4(), run_id, "command.rejected", payload, trace)
                raise ApiError(ErrorType.CONFLICT, reason)
            try:
                status = await self._execute(run_id, request, principal)
            except _RejectedError as rejection:
                payload = CommandRejected(
                    command=request.record(),
                    error=rejection.error.value,
                    reason=rejection.reason,
                    **_sender(principal),
                )
                await self._audit(event_id, run_id, "command.rejected", payload, trace)
                raise ApiError(rejection.error, rejection.reason) from None
            event = await self._audit(
                event_id,
                run_id,
                "command.accepted",
                CommandAccepted(command=request.record(), run_status=status, **_sender(principal)),
                trace,
            )
            self._versions[run_id] = event.sequence
            return _ack(event, request.command_id, status, duplicate=False)

    async def state_version(self, run_id: UUID) -> int:
        """Sequence of the last accepted command of ``run_id``, 0 if there is none."""
        if run_id not in self._versions:
            events = await asyncio.to_thread(self._sink.read, run_id)
            accepted = [e.sequence for e in events if e.type == "command.accepted"]
            self._versions[run_id] = max(accepted, default=0)
        return self._versions[run_id]

    async def _execute(
        self, run_id: UUID, request: CommandRequest, principal: Principal
    ) -> RunStatus:
        if request.run_id != run_id:
            raise _RejectedError(ErrorType.VALIDATION_ERROR, "run_id differs from the path")
        current_version = await self.state_version(run_id)
        if request.expected_state_version != current_version:
            raise _RejectedError(
                ErrorType.CONFLICT,
                f"state version is {current_version}, expected"
                f" {request.expected_state_version}; reload and resend",
            )
        if request.type not in COMMAND_TYPES:
            raise _RejectedError(
                ErrorType.VALIDATION_ERROR, f"unknown command type {request.type!r}"
            )
        try:
            authorize_command(principal, request.type)
        except AccessDeniedError as denied:
            raise _RejectedError(ErrorType.FORBIDDEN, str(denied)) from None
        if request.type == "branch.investigate":
            if request.branch_id is None or request.agent_id:
                raise _RejectedError(
                    ErrorType.VALIDATION_ERROR, "branch.investigate needs branch_id and no agent_id"
                )
        elif request.type == "branch.prioritize":
            if request.branch_id is None or request.agent_id or request.proof_node_id:
                raise _RejectedError(
                    ErrorType.VALIDATION_ERROR,
                    "branch.prioritize needs branch_id and no agent_id or proof_node_id",
                )
        elif request.type in {"agent.follow_up", "agent.stop"}:
            if not request.agent_id or request.branch_id or request.proof_node_id:
                raise _RejectedError(
                    ErrorType.VALIDATION_ERROR,
                    f"{request.type} needs agent_id and no branch_id or proof_node_id",
                )
        elif request.type == "hint.add":
            if request.branch_id or (request.agent_id is None) == (request.proof_node_id is None):
                raise _RejectedError(
                    ErrorType.VALIDATION_ERROR,
                    "hint.add needs exactly one of proof_node_id and agent_id and no branch_id",
                )
        elif request.branch_id or request.agent_id or request.proof_node_id:
            raise _RejectedError(
                ErrorType.VALIDATION_ERROR, f"{request.type} applies to the whole run"
            )
        controller = self._controllers.get(run_id)
        if controller is None:
            raise _RejectedError(ErrorType.CONFLICT, "run is not active")
        current = controller.run.status
        if current not in _REQUIRED_STATUS[request.type]:
            raise _RejectedError(
                ErrorType.CONFLICT, f"{request.type} is not possible, run is {current.name}"
            )
        if request.type == "run.pause":
            reason = request.parameters.get("reason")
            if reason is not None and not isinstance(reason, str):
                raise _RejectedError(
                    ErrorType.VALIDATION_ERROR, "parameters.reason must be a string"
                )
            await controller.pause(reason)
        elif request.type == "run.resume":
            await controller.resume()
        elif request.type == "run.budget":
            limits, reason = self._budget_change(request.parameters)
            try:
                controller.change_budget(limits, reason)
            except BudgetChangeError as error:
                raise _RejectedError(ErrorType.CONFLICT, str(error)) from None
        elif request.type == "branch.investigate":
            assert request.branch_id is not None
            try:
                controller.investigate(
                    request.branch_id,
                    proof_node_id=request.proof_node_id,
                    **self._investigation(request.parameters),
                )
            except InvestigationError as error:
                raise _RejectedError(ErrorType.CONFLICT, str(error)) from None
        elif request.type == "branch.prioritize":
            assert request.branch_id is not None
            priority, reason = _priority(request.parameters)
            try:
                controller.prioritize(request.branch_id, priority, reason)
            except BranchPriorityError as error:
                raise _RejectedError(ErrorType.CONFLICT, str(error)) from None
        elif request.type == "agent.follow_up":
            execution_id, fields = _follow_up(request.parameters)
            if fields.get("max_runtime_seconds") is not None:
                self._runtime(fields["max_runtime_seconds"])
            if controller.execution_agent(execution_id) != request.agent_id:
                raise _RejectedError(
                    ErrorType.CONFLICT,
                    f"agent {request.agent_id} has no execution {execution_id} in this run",
                )
            try:
                controller.follow_up(execution_id, **fields)
            except FollowUpError as error:
                raise _RejectedError(ErrorType.CONFLICT, str(error)) from None
        elif request.type == "lemma.recheck":
            lemma_id = _uuid(request.parameters, "lemma_id")
            reason = _optional_text(request.parameters, "reason")
            try:
                controller.recheck_lemma(lemma_id, reason)
            except LemmaRecheckError as error:
                raise _RejectedError(ErrorType.CONFLICT, str(error)) from None
        elif request.type == "experiment.change_parameters":
            simulation_run_id = _uuid(request.parameters, "simulation_run_id")
            changes = _experiment_changes(request.parameters)
            reason = _optional_text(request.parameters, "reason")
            try:
                controller.change_experiment(simulation_run_id, changes, reason)
            except ExperimentChangeError as error:
                raise _RejectedError(ErrorType.CONFLICT, str(error)) from None
        elif request.type == "escalation.resolve":
            escalation_id = _uuid(request.parameters, "escalation_id")
            resolution = _optional_text(request.parameters, "resolution")
            if resolution is None:
                raise _RejectedError(
                    ErrorType.VALIDATION_ERROR, "parameters.resolution must be a non-empty string"
                )
            if len(resolution.encode()) > HINT_MAX_BYTES:
                raise _RejectedError(
                    ErrorType.VALIDATION_ERROR,
                    f"parameters.resolution exceeds {HINT_MAX_BYTES} bytes",
                )
            try:
                controller.resolve_escalation(escalation_id, resolution)
            except EscalationError as error:
                raise _RejectedError(ErrorType.CONFLICT, str(error)) from None
        elif request.type == "agent.stop":
            execution_id = _execution_id(request.parameters)
            if request.parameters.get("confirm") is not True:
                raise _RejectedError(
                    ErrorType.VALIDATION_ERROR, "agent.stop needs parameters.confirm"
                )
            reason = _optional_text(request.parameters, "reason")
            if controller.execution_agent(execution_id) != request.agent_id:
                raise _RejectedError(
                    ErrorType.CONFLICT,
                    f"agent {request.agent_id} has no execution {execution_id} in this run",
                )
            try:
                controller.stop_agent(execution_id, reason)
            except AgentStopError as error:
                raise _RejectedError(ErrorType.CONFLICT, str(error)) from None
        elif request.type == "hint.add":
            text, hint_id = _hint(request.parameters)
            if self._artifacts is None:
                raise _RejectedError(ErrorType.CONFLICT, "no artifact store for hints")
            artifact = self._artifacts.put(text.encode(), "text/markdown")
            try:
                controller.add_hint(
                    text=text,
                    artifact=artifact,
                    author=SourceRef(kind=SourceKind.HUMAN, identifier=principal.name),
                    command_id=request.command_id,
                    proof_node_id=request.proof_node_id,
                    agent_id=request.agent_id,
                    hint_id=hint_id,
                )
            except HintError as error:
                raise _RejectedError(ErrorType.CONFLICT, str(error)) from None
        else:
            if request.parameters.get("confirm") is not True:
                raise _RejectedError(
                    ErrorType.VALIDATION_ERROR, "run.stop needs parameters.confirm"
                )
            controller.stop()
        return controller.run.status

    def _investigation(self, parameters: JsonObject) -> dict[str, Any]:
        """Validate ``branch.investigate`` parameters; the runtime must fit the run quota."""
        fields: dict[str, Any] = {}
        for name in ("strategy", "model_profile"):
            value = parameters.get(name)
            if not isinstance(value, str) or not value.strip():
                raise _RejectedError(
                    ErrorType.VALIDATION_ERROR, f"parameters.{name} must be a non-empty string"
                )
            fields[name] = value
        reason = parameters.get("reason")
        if reason is not None and (not isinstance(reason, str) or not reason.strip()):
            raise _RejectedError(
                ErrorType.VALIDATION_ERROR, "parameters.reason must be a non-empty string"
            )
        fields["reason"] = reason
        fields["max_runtime_seconds"] = self._runtime(parameters.get("max_runtime_seconds"))
        return fields

    def _runtime(self, seconds: object) -> float:
        """Validate a runtime parameter: a positive number within the runtime quota."""
        if isinstance(seconds, bool) or not isinstance(seconds, int | float) or seconds <= 0:
            raise _RejectedError(
                ErrorType.VALIDATION_ERROR,
                "parameters.max_runtime_seconds must be a positive number",
            )
        quota = self._quota.limit("max_runtime_seconds")
        if quota is not None and seconds > quota:
            raise _RejectedError(
                ErrorType.VALIDATION_ERROR,
                f"max_runtime_seconds {seconds} exceeds the quota of {quota:g}",
            )
        return seconds

    def _budget_change(self, parameters: JsonObject) -> tuple[dict[str, int | float], str | None]:
        """Validate ``run.budget`` parameters against the quota; the reason names the bound."""
        reason = parameters.get("reason")
        if reason is not None and not isinstance(reason, str):
            raise _RejectedError(ErrorType.VALIDATION_ERROR, "parameters.reason must be a string")
        raw = parameters.get("limits")
        if not isinstance(raw, dict) or not raw:
            raise _RejectedError(
                ErrorType.VALIDATION_ERROR, "run.budget needs parameters.limits with a new limit"
            )
        limits: dict[str, int | float] = {}
        for field, value in raw.items():
            quota = self._quota.limit(field)
            if quota is None:
                raise _RejectedError(
                    ErrorType.VALIDATION_ERROR, f"{field} has no quota and cannot be changed"
                )
            number = (int,) if field in _INTEGER_LIMITS else (int, float)
            if isinstance(value, bool) or not isinstance(value, number) or value < 0:
                kind = "an integer" if field in _INTEGER_LIMITS else "a number"
                raise _RejectedError(
                    ErrorType.VALIDATION_ERROR, f"{field} must be {kind} of at least 0"
                )
            if value > quota:
                raise _RejectedError(
                    ErrorType.VALIDATION_ERROR,
                    f"{field} {value} exceeds the quota of {quota:g}",
                )
            limits[field] = value
        return limits, reason

    async def _audit(
        self,
        event_id: UUID,
        run_id: UUID,
        type_: str,
        payload: CommandAccepted | CommandRejected,
        trace: UUID,
    ) -> EventEnvelope:
        draft = EventDraft(
            event_id=event_id,
            timestamp=self._clock(),
            type=type_,
            schema_version=current_version(type_),
            run_id=run_id,
            trace_id=trace,
            payload=payload.model_dump(mode="json"),
            proof_node_id=payload.command.proof_node_id,
        )
        if self._bus is not None:
            return await self._bus.publish(draft)
        return await asyncio.to_thread(self._sink.append, draft)


def _hint(parameters: JsonObject) -> tuple[str, UUID | None]:
    """Validate ``hint.add`` parameters."""
    text = parameters.get("text")
    if not isinstance(text, str) or not text.strip():
        raise _RejectedError(
            ErrorType.VALIDATION_ERROR, "parameters.text must be a non-empty string"
        )
    if len(text.encode()) > HINT_MAX_BYTES:
        raise _RejectedError(
            ErrorType.VALIDATION_ERROR, f"parameters.text exceeds {HINT_MAX_BYTES} bytes"
        )
    raw = parameters.get("hint_id")
    if raw is None:
        return text, None
    try:
        hint_id = UUID(raw) if isinstance(raw, str) else None
    except ValueError:
        hint_id = None
    if hint_id is None:
        raise _RejectedError(ErrorType.VALIDATION_ERROR, "parameters.hint_id must be a UUID")
    return text, hint_id


def _uuid(parameters: JsonObject, name: str) -> UUID:
    raw = parameters.get(name)
    try:
        value = UUID(raw) if isinstance(raw, str) else None
    except ValueError:
        value = None
    if value is None:
        raise _RejectedError(ErrorType.VALIDATION_ERROR, f"parameters.{name} must be a UUID")
    return value


def _execution_id(parameters: JsonObject) -> UUID:
    return _uuid(parameters, "execution_id")


def _optional_text(parameters: JsonObject, name: str) -> str | None:
    value = parameters.get(name)
    if value is not None and (not isinstance(value, str) or not value.strip()):
        raise _RejectedError(
            ErrorType.VALIDATION_ERROR, f"parameters.{name} must be a non-empty string"
        )
    return value


def _follow_up(parameters: JsonObject) -> tuple[UUID, dict[str, Any]]:
    """Validate ``agent.follow_up`` parameters; the runtime quota is checked by the caller."""
    execution_id = _execution_id(parameters)
    fields: dict[str, Any] = {
        name: _optional_text(parameters, name)
        for name in ("instruction", "model_profile", "strategy", "reason")
    }
    seconds = parameters.get("max_runtime_seconds")
    if seconds is not None and (
        isinstance(seconds, bool) or not isinstance(seconds, int | float) or seconds <= 0
    ):
        raise _RejectedError(
            ErrorType.VALIDATION_ERROR, "parameters.max_runtime_seconds must be a positive number"
        )
    fields["max_runtime_seconds"] = seconds
    if all(fields[n] is None for n in ("instruction", "model_profile", "strategy")) and (
        seconds is None
    ):
        raise _RejectedError(
            ErrorType.VALIDATION_ERROR,
            "agent.follow_up needs parameters.instruction, model_profile, strategy"
            " or max_runtime_seconds",
        )
    return execution_id, fields


def _experiment_changes(parameters: JsonObject) -> JsonObject:
    """Validate ``parameters.changes`` of ``experiment.change_parameters`` (F-20.08)."""
    changes = parameters.get("changes")
    if not isinstance(changes, dict) or not changes:
        raise _RejectedError(
            ErrorType.VALIDATION_ERROR, "parameters.changes must be a non-empty object"
        )
    unknown = sorted(set(changes) - EXPERIMENT_CHANGES)
    if unknown:
        raise _RejectedError(
            ErrorType.VALIDATION_ERROR,
            f"parameters.changes names unknown settings {unknown}; "
            f"changeable: {sorted(EXPERIMENT_CHANGES)}",
        )
    if "parameters" in changes and not isinstance(changes["parameters"], dict):
        raise _RejectedError(
            ErrorType.VALIDATION_ERROR, "parameters.changes.parameters must be an object"
        )
    seed = changes.get("seed", 0)
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise _RejectedError(
            ErrorType.VALIDATION_ERROR, "parameters.changes.seed must be an integer"
        )
    if "precision" in changes and changes["precision"] not in {"float32", "float64"}:
        raise _RejectedError(
            ErrorType.VALIDATION_ERROR, "parameters.changes.precision must be float32 or float64"
        )
    tolerance = changes.get("tolerance", 0)
    if isinstance(tolerance, bool) or not isinstance(tolerance, int | float) or tolerance < 0:
        raise _RejectedError(
            ErrorType.VALIDATION_ERROR,
            "parameters.changes.tolerance must be a number of at least 0",
        )
    return changes


def _priority(parameters: JsonObject) -> tuple[BranchPriority, str | None]:
    """Validate ``branch.prioritize`` parameters (F-20.13)."""
    raw = parameters.get("priority")
    if not isinstance(raw, str) or raw not in BranchPriority.__members__:
        raise _RejectedError(
            ErrorType.VALIDATION_ERROR, "parameters.priority must be LOW, NORMAL or HIGH"
        )
    reason = parameters.get("reason")
    if reason is not None and (not isinstance(reason, str) or not reason.strip()):
        raise _RejectedError(
            ErrorType.VALIDATION_ERROR, "parameters.reason must be a non-empty string"
        )
    return BranchPriority(raw), reason


def _sender(principal: Principal) -> dict[str, str]:
    """Audit fields of the principal the rights check ran for (F-20.10)."""
    return {"sender": principal.name, "sender_role": principal.role.value}


def _recorded(event: EventEnvelope) -> CommandRecord:
    payload = CommandAccepted if event.type == "command.accepted" else CommandRejected
    return payload.model_validate(event.payload, strict=False).command


def _replay(earlier: EventEnvelope) -> CommandAck:
    """The answer of the first send, as a successful ack or as the same error."""
    if earlier.type == "command.accepted":
        accepted = CommandAccepted.model_validate(earlier.payload, strict=False)
        return _ack(earlier, accepted.command.command_id, accepted.run_status, duplicate=True)
    rejected = CommandRejected.model_validate(earlier.payload, strict=False)
    raise ApiError(ErrorType(rejected.error), rejected.reason)


def _ack(
    event: EventEnvelope, command_id: str, status: RunStatus, *, duplicate: bool
) -> CommandAck:
    return CommandAck(
        command_id=command_id,
        run_id=event.run_id,
        run_status=status,
        state_version=event.sequence,
        audit_event_id=event.event_id,
        duplicate=duplicate,
    )


def command_service(request: Request) -> CommandService:
    value = getattr(request.app.state, "command_service", None)
    if value is None:
        raise ApiError(ErrorType.UNAVAILABLE, "control API not configured")
    result: CommandService = value
    return result


router = APIRouter(tags=["control"], route_class=LimitedRoute)


@router.post("/runs/{run_id}/commands")
async def post_command(
    request: Request,
    service: Annotated[CommandService, Depends(command_service)],
    principal: Annotated[Principal, Depends(current_principal)],
    run_id: UUID,
    body: CommandRequest,
) -> CommandAck:
    trace: UUID = request.state.trace_id  # set by the trace middleware (F-14.01)
    return await service.submit(run_id, body, trace, principal)


__all__ = [
    "COMMAND_TYPES",
    "CommandAck",
    "CommandRequest",
    "CommandService",
    "CommandSink",
    "RunController",
    "audit_event_id",
    "router",
]
