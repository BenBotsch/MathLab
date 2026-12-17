"""Orchestrator core: runs agents per run under budget and control (ARCH §4.1, §6.4, §7.2; F-07.03).

ADR-0004 option B: agents are ``asyncio`` tasks in the orchestrator's process. Control is
cooperative. An agent calls ``AgentContext.checkpoint()`` between its steps; while the run is
paused the call blocks, after a stop it raises ``AgentStoppedError``. ``pause`` and ``stop`` wait
at most ``control_timeout`` seconds for every agent. An agent that misses the deadline is
cancelled: on pause its task is queued again for ``resume``, on stop it is gone.

Every state change becomes an event: ``agent.started`` (with task, workflow step and parent task),
``agent.status.changed``, ``agent.result.reported``, ``budget.updated``, ``run.paused``,
``run.resumed`` and ``run.completed``. Agents get only their task (ARCH §6.4) and hand follow-up
tasks back through ``AgentContext.hand_back`` instead of starting agents themselves. A task's
``workflow_step`` makes the six steps of workflow B traceable in the event history.

Stop criteria and final status:

* all tasks done: ``COMPLETED``;
* model-call, token, runtime, cost, CPU or GPU quota reached: ``quota.exceeded`` with scope
  ``RUN``, then ``COMPLETED`` if the run is running, otherwise ``CANCELLED`` (a paused run
  cannot complete, ``mathlab.core.run.ALLOWED_TRANSITIONS``); the ``stop_reason`` names the
  quota (F-24.06). Costs, CPU and GPU seconds come from ``usage.recorded`` (F-23.05);
* an agent reaches its ``RunBudget.agent`` quota: ``quota.exceeded`` with scope ``AGENT``, and
  the agent ends ``CANCELLED`` with the reason ``quota exceeded: <resource>``; the run goes on;
* ``stop()``: ``CANCELLED``;
* an agent crash: the exception is logged with its traceback and the agent is ``FAILED``; the
  run continues, or ends ``FAILED`` when ``fail_run_on_agent_failure`` is set. Runs started over
  the API set it (F-14.17). A crash of an ``auxiliary`` agent never ends the run (F-07.20).

A ``symbolic.calculation.completed`` of an agent triggers ``reconstruct`` without a further step
(F-05.12). The orchestrator, not an agent, writes the resulting
``symbolic.reconstruction.completed``. Reconstructions run one after the other, the run completes
only after them, and they end with the run's budget or stop. While the run is paused none starts
and no outcome is written. A failed one is logged; its calculation stays symbolic evidence.

``run.completed`` names the criterion that held first as ``stop_reason`` (F-08.04).
"""

import asyncio
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable, Collection, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol, runtime_checkable
from uuid import UUID, uuid4

from opentelemetry.trace import Span
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from mathlab.core.agent_messages import AgentResultMessage
from mathlab.core.event_types import (
    AgentFollowUpRequested,
    AgentStarted,
    AgentStatusChanged,
    AgentToolCalled,
    AgentToolFinished,
    BranchInvestigationRequested,
    BranchPrioritized,
    BudgetUpdated,
    EscalationReason,
    ExperimentVersionRequested,
    HintAdded,
    HumanEscalationRequested,
    HumanEscalationResolved,
    LemmaRecheckRequested,
    LemmaVerified,
    Payload,
    QuotaExceeded,
    ReferenceSolutionDenied,
    ResourceUsed,
    RunCompleted,
    RunPaused,
    RunResumed,
    SimulationRunCompleted,
    SymbolicCalculationCompleted,
    SymbolicReconstructionCompleted,
    ToolGrantRecord,
    UsageRecorded,
)
from mathlab.core.event_versions import current_version
from mathlab.core.levels import EpistemicLevel
from mathlab.core.primitives import ArtifactRef, JsonObject
from mathlab.core.provenance import SourceRef
from mathlab.core.run import (
    BranchPriority,
    Run,
    RunBudget,
    RunStatus,
    StopReason,
    WorkflowStep,
)
from mathlab.core.status import AgentStatus
from mathlab.core.tracing import (
    activate,
    bound_span_attributes,
    bound_trace,
    current_trace_id,
    end_span,
    span,
    start_span,
)
from mathlab.messaging import VerificationResults, adopt
from mathlab.model_adapter import InferenceConfig
from mathlab.permissions import ROLE_PERMISSIONS, AgentRole, Tool, check_emit, check_tool
from mathlab.search_budget import SearchBudgetController
from mathlab.simulation import SimulationSpec
from mathlab.storage.events import EventDraft

log = logging.getLogger(__name__)

ORCHESTRATOR_EVENTS = frozenset(
    {
        "agent.started",
        "agent.status.changed",
        "agent.result.reported",
        "agent.tool.called",
        "agent.tool.finished",
        "reference_solution.denied",
        "resource.used",
        "usage.recorded",
        "quota.exceeded",
        "budget.updated",
        "branch.investigation.requested",
        "agent.follow_up.requested",
        "hint.added",
        "lemma.recheck.requested",
        "experiment.version.requested",
        "human.escalation.requested",
        "human.escalation.resolved",
        "branch.prioritized",
        "symbolic.reconstruction.completed",
        "hypothesis.level.changed",
        "run.created",
        "run.paused",
        "run.resumed",
        "run.completed",
    }
)
"""Event types only the orchestrator writes; agents use ``AgentContext.emit`` for the rest."""


Reconstructor = Callable[
    [SymbolicCalculationCompleted, UUID], Awaitable[SymbolicReconstructionCompleted | None]
]
"""Reconstructs a calculation under a trace id; ``None`` if it claims no translatable identity."""


class EventSink(Protocol):
    """Where the orchestrator writes events; ``PostgresEventStore`` satisfies it.

    The return value is ignored, so a write-behind sink such as ``bus.DeferredSink`` that stores
    later also satisfies it (F-14.15).
    """

    def append(self, draft: EventDraft) -> object: ...


@runtime_checkable
class CapacityAwareSink(Protocol):
    """A write-behind sink that can tell the orchestrator to wait while its queue is full."""

    async def wait_for_capacity(self) -> None: ...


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


class AgentStoppedError(Exception):
    """Raised by ``AgentContext.checkpoint`` after the run was stopped."""


class AgentQuotaExceededError(AgentStoppedError):
    """Raised by ``AgentContext.record_usage`` when the agent reached its quota (F-24.06)."""


@runtime_checkable
class Agent(Protocol):
    """An agent the orchestrator can run.

    An agent may declare a ``role`` (:class:`~mathlab.permissions.AgentRole`); one without it
    has the rights of ``GENERAL``, which excludes writing verification results (F-24.02).
    """

    @property
    def version(self) -> str: ...

    async def run(self, task: AgentTask, ctx: "AgentContext") -> AgentResultMessage: ...


class ReferenceSolutionHiddenError(PermissionError):
    """An agent asked for the reference solution in a mode that hides it (ARCH §6.4 rule 5)."""


class UnknownAgentError(KeyError):
    """A task names an agent the orchestrator does not know."""


class AgentContext:
    """The agent's only handle on the orchestrator."""

    def __init__(
        self,
        orchestrator: "Orchestrator",
        task: AgentTask,
        execution_id: UUID,
        role: AgentRole = AgentRole.GENERAL,
    ) -> None:
        self._orchestrator = orchestrator
        self.task = task
        self.execution_id = execution_id
        self.role = role
        self._tokens: int | None = None
        self.hints = orchestrator.hints_for(task.agent_id)
        """Hints given before this attempt started (F-20.05); they are CONJECTURED."""

    def authorize(self, tool: Tool, **parameters: str) -> None:
        """Check the call of ``tool`` against the agent's role before the agent makes it.

        Raises:
            PermissionDeniedError: If the role may not call ``tool`` with these parameters.
        """
        check_tool(self.role, self.task.agent_id, tool, parameters)

    @contextmanager
    def tool(self, tool: Tool, **parameters: str) -> Iterator[None]:
        """Authorize ``tool`` and record the call around the ``with`` block (F-18.02).

        Writes ``agent.tool.called`` before and ``agent.tool.finished`` after the block, with
        ``ok=False`` if the block raised. The agent card shows the last call and the open ones.

        Raises:
            PermissionDeniedError: If the role may not call ``tool``; nothing is recorded then.
        """
        self.authorize(tool, **parameters)
        call_id = uuid4()
        agent_id = self.task.agent_id
        self._orchestrator._emit(
            "agent.tool.called",
            AgentToolCalled(
                agent_id=agent_id,
                execution_id=self.execution_id,
                call_id=call_id,
                tool=tool.value,
                parameters=parameters,
            ),
            agent_id=agent_id,
        )
        ok = False
        try:
            # Parameters stay in the event log; the span names only the call (F-23.02).
            # run_id and branch_id link this span and the ones inside it, e.g. the Lean
            # check, to the mathematical trace (F-23.04).
            branch = self.task.input.get("branch_id")
            with (
                bound_span_attributes(
                    run_id=str(self._orchestrator.run.id),
                    branch_id=None if branch is None else str(branch),
                ),
                span(
                    f"tool.{tool.value}",
                    agent_id=str(agent_id),
                    execution_id=str(self.execution_id),
                    call_id=str(call_id),
                ),
            ):
                yield
            ok = True
        finally:
            self._orchestrator._emit(
                "agent.tool.finished",
                AgentToolFinished(
                    agent_id=agent_id,
                    execution_id=self.execution_id,
                    call_id=call_id,
                    tool=tool.value,
                    ok=ok,
                    tokens_used=self._tokens,
                ),
                agent_id=agent_id,
            )

    @property
    def trace_id(self) -> UUID:
        """Trace id of the run; agents hand it to every tool request (F-23.01)."""
        return self._orchestrator.trace_id

    async def checkpoint(self) -> None:
        """Block while the run is paused.

        Raises:
            AgentStoppedError: If the run is stopping.
        """
        await self._orchestrator._checkpoint(self.execution_id)

    def reference_solution(self) -> str:
        """The known reference solution of the run's problem, where the mode allows it.

        Raises:
            ReferenceSolutionHiddenError: In ``BLIND_REDISCOVERY`` and every other mode whose
                rules hide the reference, and when the run has none. A refusal in a hiding mode
                is written as ``reference_solution.denied`` (F-11.02).
        """
        return self._orchestrator._reference_solution(self.task.agent_id, self.execution_id)

    def use_resource(self, kind: str, reference: str) -> None:
        """Record that the agent uses an external resource, e.g. a known lemma (F-11.02).

        Writes ``resource.used``, so every resource a run used is retrievable from its events,
        as ``ASSISTED_REDISCOVERY`` requires (ARCH §3.3).

        Raises:
            ValueError: If ``kind`` or ``reference`` is empty.
        """
        if not kind or not reference:
            raise ValueError("a used resource needs a kind and a reference")
        agent_id = self.task.agent_id
        self._orchestrator._emit(
            "resource.used",
            ResourceUsed(
                agent_id=agent_id,
                execution_id=self.execution_id,
                kind=kind,
                reference=reference,
            ),
            agent_id=agent_id,
        )

    def escalate(self, proof_node_id: UUID, reason_code: EscalationReason, reason: str) -> UUID:
        """Ask a person to decide on ``proof_node_id`` (ARCH §21, UI §10; F-20.11).

        Writes ``human.escalation.requested``. Until a person resolves it, ``blocked`` holds for
        the node, and the search skips it and the goals below it, so only that branch waits.

        Returns:
            The escalation id that ``escalation.resolve`` names.

        Raises:
            ValueError: If ``reason`` is empty.
        """
        if not reason:
            raise ValueError("an escalation needs a reason")
        return self._orchestrator._escalate(self, proof_node_id, reason_code, reason)

    def blocked(self, proof_node_id: UUID) -> bool:
        """An open escalation names ``proof_node_id`` (F-20.11)."""
        return proof_node_id in self._orchestrator._escalated.values()

    def resolution(self, escalation_id: UUID) -> str | None:
        """The person's answer to ``escalation_id``, ``None`` while it is open (F-03.14)."""
        return self._orchestrator._answers.get(escalation_id)

    async def wait_for_resolution(self) -> None:
        """Block until an escalation of the run is resolved or the run ends (F-20.11).

        Raises:
            AgentStoppedError: If the run is stopping.
        """
        await self._orchestrator._wait_for_resolution()

    def hand_back(self, task: AgentTask) -> None:
        """Queue a follow-up task for the orchestrator to assign (ARCH §6.4)."""
        self._orchestrator._enqueue(task.model_copy(update={"parent_task_id": self.task.task_id}))

    def emit(self, type_: str, payload: Payload, *, proof_node_id: UUID | None = None) -> None:
        """Write an event of this agent's work, e.g. ``proof.step.proposed``.

        ``proof_node_id`` puts the event on a node of the proof graph (F-08.13).

        Raises:
            ValueError: For an event type the orchestrator writes itself.
        """
        if type_ in ORCHESTRATOR_EVENTS:
            raise ValueError(f"{type_} is written by the orchestrator, not by an agent")
        check_emit(self.role, self.task.agent_id, type_)
        self._orchestrator._emit(
            type_, payload, agent_id=self.task.agent_id, proof_node_id=proof_node_id
        )
        if isinstance(payload, LemmaVerified):
            self._orchestrator._verified_lemmas[payload.lemma_id] = (
                self.execution_id,
                payload.verification_result_id,
            )
        if isinstance(payload, SimulationRunCompleted):
            self._orchestrator._simulations[payload.simulation_run_id] = (
                self.execution_id,
                payload.version,
                payload.derived_from,
            )
        if isinstance(payload, SymbolicCalculationCompleted):
            self._orchestrator._start_reconstruction(payload, proof_node_id)

    def record_usage(self, operation: str, **measured: float | int | str | None) -> None:
        """Write ``usage.recorded`` for one call of this agent (F-23.05).

        ``measured`` takes the optional fields of ``UsageRecorded`` (``model``, tokens, ``cost``,
        CPU and GPU seconds, peak memory); a missing value means not reported.

        Raises:
            ValueError: If ``operation`` is empty or a value is invalid.
        """
        if not operation:
            raise ValueError("a usage record needs an operation")
        agent_id = self.task.agent_id
        usage = UsageRecorded.model_validate(
            {"agent_id": agent_id, "execution_id": self.execution_id, "operation": operation}
            | measured
        )
        self._orchestrator._emit("usage.recorded", usage, agent_id=agent_id)
        self._orchestrator._record_usage(usage)

    def record_model_call(self, tokens: int | None) -> None:
        """Count one model call against the run budget; ``None`` means tokens not reported."""
        if tokens is not None:
            self._tokens = (self._tokens or 0) + tokens
        self._orchestrator._record_model_call(tokens)


@dataclass
class _Execution:
    task: AgentTask
    agent_id: str
    handle: "asyncio.Task[None]"
    attempt: Span
    """Span of this attempt, child of the task's span (F-23.06)."""
    requeue: bool = False
    stop_reason: str | None = None
    """Set when a person stops this execution alone (F-18.06)."""


@dataclass
class _TaskTrace:
    """Span of one task from its first enqueue to its end, over all attempts (F-23.06)."""

    task: AgentTask
    span: Span
    queued_at: float
    queue_seconds: float = 0.0
    attempts: int = 0


_CHANGEABLE_LIMITS = frozenset(
    {"max_model_calls", "max_tokens", "max_runtime_seconds", "max_cpu_seconds", "max_gpu_seconds"}
)
"""Limits a person may change during a run (F-20.02): time, tokens and compute."""


class BranchPriorityError(ValueError):
    """A priority change the run cannot take (F-20.13)."""


class InvestigationError(ValueError):
    """A new linked attempt the run cannot take (F-20.04)."""


class HintError(ValueError):
    """A hint the run cannot take (F-20.05)."""


class Hint(BaseModel):
    """The current version of a hint as an agent sees it in its context (F-20.05)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    hint_id: UUID
    version: int
    text: str
    proof_node_id: UUID | None
    agent_id: str | None
    epistemic_level: EpistemicLevel


class AgentStopError(ValueError):
    """An agent execution the run cannot stop (F-18.06)."""


class FollowUpError(ValueError):
    """A follow-up task or alternative model run the run cannot take (F-20.06)."""


class LemmaRecheckError(ValueError):
    """A lemma the run cannot verify again (F-20.07)."""


EXPERIMENT_CHANGES = frozenset({"parameters", "seed", "precision", "tolerance"})
"""Settings of a simulation a person may change; the experiment itself stays (F-20.08)."""


class ExperimentChangeError(ValueError):
    """Experiment settings the run cannot change into a new version (F-20.08)."""


class EscalationError(ValueError):
    """An escalation the run cannot resolve (F-20.11)."""


class BudgetChangeError(ValueError):
    """A budget change the run cannot take (F-20.02)."""


class Orchestrator:
    """Runs the agents of one run. One instance serves one ``execute`` call."""

    def __init__(
        self,
        run: Run,
        sink: EventSink,
        agents: Mapping[str, Agent],
        *,
        control_timeout: float = 5.0,
        fail_run_on_agent_failure: bool = False,
        results: VerificationResults | None = None,
        trace_id: UUID | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        monotonic: Callable[[], float] = time.monotonic,
        reference_solution: str | None = None,
        investigators: Mapping[str, str] | None = None,
        search_budget: SearchBudgetController | None = None,
        reconstruct: Reconstructor | None = None,
        auxiliary: Collection[str] = (),
    ) -> None:
        """``auxiliary`` names agents whose crash never fails the run (F-07.20)."""
        if run.status is not RunStatus.RUNNING:
            raise ValueError(f"run is {run.status.name}, not RUNNING")
        self.run = run
        self.control_timeout = control_timeout
        self.fail_run_on_agent_failure = fail_run_on_agent_failure
        self._sink = sink
        self._agents = dict(agents)
        self._results = results or VerificationResults()
        self._trace_id = trace_id or current_trace_id() or uuid4()
        self._clock = clock
        self._monotonic = monotonic
        self._queue: deque[AgentTask] = deque()
        self._task_traces: dict[int, _TaskTrace] = {}
        self._active: dict[UUID, _Execution] = {}
        self._launched: dict[UUID, AgentTask] = {}
        self._hints: dict[UUID, Hint] = {}
        self._instructions: dict[UUID, int] = {}
        self._verified_lemmas: dict[UUID, tuple[UUID, UUID]] = {}
        """Per lemma the execution and verification result of its latest ``lemma.verified``."""
        self._simulations: dict[UUID, tuple[UUID, int, UUID | None]] = {}
        """Per simulation run of this run its execution, experiment version and origin run."""
        self._experiment_versions: dict[UUID, int] = {}
        """Per first run of an experiment the highest version asked for so far (F-20.08)."""
        self._escalated: dict[UUID, UUID] = {}
        """Open escalations (F-20.11): escalation id to the affected proof node."""
        self._resolved = asyncio.Event()
        self._answers: dict[UUID, str] = {}
        """Answers of resolved escalations, so the asking agent can read them (F-03.14)."""
        self._waiting: set[UUID] = set()
        self._resumed = asyncio.Event()
        self._resumed.set()
        self._changed = asyncio.Event()
        self._wakeup = asyncio.Event()
        self._stopped = asyncio.Event()
        """Set when the run has its final status; ends the wait for sink capacity."""
        self._final: RunStatus | None = None
        self._stop_reason: StopReason | None = None
        self._model_calls = 0
        self._tokens: int | None = None
        self._started = 0.0
        # ``None`` until a call reports the value: not measured is not 0 (ADR-0003).
        self._cost: float | None = None
        self._cpu: float | None = None
        self._gpu: float | None = None
        self._agent_usage: dict[UUID, dict[str, float]] = {}
        self._runtime: asyncio.Timeout | None = None
        self._reference = reference_solution
        self._investigators = dict(investigators or {})
        self._search_budget = search_budget
        self._reconstruct = reconstruct
        self._auxiliary = frozenset(auxiliary)
        self._reconstructions: set[asyncio.Task[None]] = set()
        self._reconstructing = asyncio.Lock()

    # -- public control ---------------------------------------------------------------------

    @property
    def trace_id(self) -> UUID:
        """Trace id of every event of this run (F-23.01)."""
        return self._trace_id

    async def execute(self, tasks: Iterable[AgentTask]) -> RunStatus:
        """Assign ``tasks`` and every handed-back task until a stop criterion holds.

        The run's trace id is bound for the whole execution, so agent tasks and logs inherit it.
        ``run.created`` is stored by the caller before it executes the run (F-14.26).
        """
        with bound_trace(self._trace_id):
            return await self._execute(tasks)

    async def _execute(self, tasks: Iterable[AgentTask]) -> RunStatus:
        for task in tasks:
            self._enqueue(task)
        self._started = self._monotonic()
        try:
            async with asyncio.timeout(self.run.budget.max_runtime_seconds) as runtime:
                self._runtime = runtime
                await self._loop()
        except TimeoutError:
            budget = self.run.budget
            used = max(0.0, self._monotonic() - self._started)
            self._quota_reached(
                StopReason.RUNTIME_BUDGET, "runtime_seconds", budget.max_runtime_seconds, used
            )
        except asyncio.CancelledError:
            # The server stops. The agents write their CANCELLED before the run's task ends, so
            # its caller can flush them; run.completed follows at the next start (F-14.13).
            await self._cancel_agents()
            for record in list(self._task_traces.values()):
                self._close_task(record, "not_started")
            raise
        await self._shutdown()
        for record in list(self._task_traces.values()):  # queued, never started
            self._close_task(record, "not_started")
        assert self._final is not None
        if self.run.status is not self._final:
            self.run = self.run.transition(self._final)
        self._emit(
            "run.completed", RunCompleted(final_status=self._final, stop_reason=self._stop_reason)
        )
        return self._final

    async def pause(self, reason: str | None = None) -> None:
        """Pause all agents within ``control_timeout``; laggards are cancelled and requeued."""
        if self.run.status is not RunStatus.RUNNING or self._final is not None:
            return
        self.run = self.run.transition(RunStatus.PAUSED)
        self._resumed.clear()
        self._emit("run.paused", RunPaused(reason=reason))
        try:
            async with asyncio.timeout(self.control_timeout):
                while not set(self._active) <= self._waiting:
                    self._changed.clear()
                    await self._changed.wait()
        except TimeoutError:
            laggards = [self._active[i] for i in set(self._active) - self._waiting]
            for execution in laggards:
                execution.requeue = True
                execution.handle.cancel()
            await asyncio.gather(*(e.handle for e in laggards), return_exceptions=True)
        for execution_id in sorted(self._waiting & set(self._active)):
            self._status(execution_id, AgentStatus.PAUSED, reason)

    async def resume(self) -> None:
        """Let paused agents continue and start queued tasks again."""
        if self.run.status is not RunStatus.PAUSED or self._final is not None:
            return
        self.run = self.run.transition(RunStatus.RUNNING)
        self._emit("run.resumed", RunResumed())
        for execution_id in sorted(self._waiting & set(self._active)):
            self._status(execution_id, AgentStatus.RUNNING)
        self._resumed.set()
        self._wakeup.set()

    def stop(self) -> None:
        """End the run as ``CANCELLED``; ``execute`` ends all agents within ``control_timeout``."""
        self._finish(RunStatus.CANCELLED, StopReason.STOPPED)

    def stop_agent(self, execution_id: UUID, reason: str | None = None) -> None:
        """Cancel one running agent execution; the run and the other agents go on (F-18.06).

        The agent ends with ``agent.status.changed`` ``CANCELLED`` and the reason "stopped by a
        person", followed by ``reason`` if given. Its events stay; a new attempt is a follow-up.

        Raises:
            AgentStopError: The run has ended or the execution is not active.
        """
        if self._final is not None:
            raise AgentStopError("run has ended")
        execution = self._active.get(execution_id)
        if execution is None:
            raise AgentStopError(f"agent execution {execution_id} is not active")
        execution.stop_reason = "stopped by a person" + (f": {reason}" if reason else "")
        execution.handle.cancel()

    def change_budget(self, limits: Mapping[str, int | float], reason: str | None = None) -> None:
        """Raise or lower limits of the run budget while it runs or is paused (F-20.02).

        ``limits`` maps ``RunBudget`` fields to their new value. The change is written as
        ``budget.updated`` with the new ``limits`` and ``reason``; a new runtime limit moves the
        deadline of the running ``execute``. The caller checks quotas and rights.

        Raises:
            BudgetChangeError: The run has ended, a field is unknown or a limit would fall below
                what the run has used already.
        """
        if self._final is not None:
            raise BudgetChangeError("run has ended")
        unknown = set(limits) - _CHANGEABLE_LIMITS
        if unknown:
            raise BudgetChangeError(f"limits cannot be changed: {', '.join(sorted(unknown))}")
        used = self._used()
        for field, value in limits.items():
            spent = used[field]
            if spent is not None and value < spent:
                raise BudgetChangeError(f"{field} {value} is below the {spent:g} used")
        try:
            budget = RunBudget.model_validate(
                self.run.budget.model_dump() | dict(limits), strict=False
            )
        except ValidationError as error:
            raise BudgetChangeError(str(error.errors()[0]["msg"])) from None
        self.run = self.run.model_copy(update={"budget": budget})
        if "max_runtime_seconds" in limits and self._runtime is not None:
            loop = asyncio.get_running_loop()
            self._runtime.reschedule(
                loop.time() + budget.max_runtime_seconds - (used["max_runtime_seconds"] or 0.0)
            )
        self._emit(
            "budget.updated",
            BudgetUpdated(
                model_calls_used=self._model_calls,
                tokens_used=self._tokens,
                runtime_seconds_used=used["max_runtime_seconds"] or 0.0,
                limits={k: getattr(budget, k) for k in sorted(limits)},
                reason=reason,
            ),
        )

    def prioritize(
        self, branch_id: UUID, priority: BranchPriority, reason: str | None = None
    ) -> BranchPrioritized:
        """Change the priority of a branch of the run's proof search (UI §10.1; F-20.13).

        ``search_budget`` is the budget controller of the proof search this run drives. The
        orchestrator writes the returned ``branch.prioritized`` to the run log, so that
        controller must not write it to the run log itself.

        Raises:
            BranchPriorityError: The run has ended or has no proof search, the branch is unknown
                to the search, or it already has ``priority``.
        """
        if self._final is not None:
            raise BranchPriorityError("run has ended")
        search = self._search_budget
        if search is None:
            raise BranchPriorityError("run has no proof search")
        if not search.knows(branch_id):
            raise BranchPriorityError(f"branch {branch_id} is unknown to the proof search")
        try:
            payload = search.prioritize(branch_id, priority, reason)
        except ValueError as error:
            raise BranchPriorityError(str(error)) from None
        self._emit("branch.prioritized", payload)
        return payload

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
        """Start a new attempt linked to ``parent_branch_id`` (UI §10.3; F-20.04).

        ``model_profile`` names the agent through ``investigators``. The request is written as
        ``branch.investigation.requested`` with the new branch id, then a task with its own time
        budget is queued; a paused run starts it on resume. Nothing of the existing branch
        changes: the agent writes the new attempt with its own events.

        Returns:
            The id of the new branch.

        Raises:
            InvestigationError: The run has ended or the profile has no agent.
        """
        if self._final is not None:
            raise InvestigationError("run has ended")
        agent_id = self._investigators.get(model_profile)
        if agent_id is None or agent_id not in self._agents:
            raise InvestigationError(f"model profile {model_profile!r} has no agent")
        branch_id = uuid4()
        task = AgentTask(
            task_id=f"investigate-{branch_id}",
            agent_id=agent_id,
            input={
                "branch_id": str(branch_id),
                "parent_branch_id": str(parent_branch_id),
                "proof_node_id": None if proof_node_id is None else str(proof_node_id),
                "strategy": strategy,
                "model_profile": model_profile,
            },
            max_runtime_seconds=max_runtime_seconds,
        )
        self._emit(
            "branch.investigation.requested",
            BranchInvestigationRequested(
                branch_id=branch_id,
                parent_branch_id=parent_branch_id,
                proof_node_id=proof_node_id,
                task_id=task.task_id,
                agent_id=agent_id,
                strategy=strategy,
                max_runtime_seconds=max_runtime_seconds,
                model_profile=model_profile,
                reason=reason,
            ),
        )
        self._enqueue(task)
        return branch_id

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
    ) -> HintAdded:
        """Record a hint for a subgoal or an agent (UI §5.3, §10.1; F-20.05).

        Without ``hint_id`` this is version 1 of a new hint; with it, the next version of that
        hint, which must keep its target. ``hint.added`` is written first; attempts that start
        afterwards see the current version in ``AgentContext.hints``. Running attempts and
        earlier versions are not changed.

        Raises:
            HintError: The run has ended, the agent or the hint is unknown, or a new version
                changes the target.
        """
        if self._final is not None:
            raise HintError("run has ended")
        if agent_id is not None and agent_id not in self._agents:
            raise HintError(f"unknown agent {agent_id!r}")
        version = 1
        if hint_id is None:
            hint_id = uuid4()
        else:
            previous = self._hints.get(hint_id)
            if previous is None:
                raise HintError(f"unknown hint {hint_id}")
            if (previous.proof_node_id, previous.agent_id) != (proof_node_id, agent_id):
                raise HintError("a new version of a hint keeps its target")
            version = previous.version + 1
        try:
            payload = HintAdded(
                hint_id=hint_id,
                version=version,
                artifact=artifact,
                proof_node_id=proof_node_id,
                agent_id=agent_id,
                author=author,
                command_id=command_id,
            )
        except ValidationError as error:
            raise HintError(str(error)) from None
        self._emit("hint.added", payload)
        self._hints[hint_id] = Hint(
            hint_id=hint_id,
            version=version,
            text=text,
            proof_node_id=proof_node_id,
            agent_id=agent_id,
            epistemic_level=payload.epistemic_level,
        )
        return payload

    def hints_for(self, agent_id: str) -> tuple[Hint, ...]:
        """Current versions of all subgoal hints and of the hints addressed to ``agent_id``."""
        return tuple(h for h in self._hints.values() if h.agent_id in (None, agent_id))

    def execution_agent(self, execution_id: UUID) -> str | None:
        """The agent of an execution this orchestrator started, ``None`` if unknown."""
        task = self._launched.get(execution_id)
        return None if task is None else task.agent_id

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
        """Queue a new agent run linked to an earlier execution (UI §5.3, §10.1; F-20.06).

        With ``instruction`` the run gets a new versioned instruction (follow-up task); with
        ``model_profile`` it runs on the agent of that profile instead of the original agent
        (alternative model). ``strategy`` and ``max_runtime_seconds`` change the strategy and the
        time budget of the new attempt (F-18.06). The new task repeats the original input and adds
        the link fields. The request is written as ``agent.follow_up.requested``; the original
        execution and its events are not touched.

        Returns:
            The task id of the new run; its ``agent.started`` names it.

        Raises:
            FollowUpError: The run has ended, the execution is unknown, nothing is changed, or
                the profile has no agent.
        """
        if self._final is not None:
            raise FollowUpError("run has ended")
        if all(c is None for c in (instruction, model_profile, strategy, max_runtime_seconds)):
            raise FollowUpError(
                "a follow-up needs an instruction, a model profile, a strategy or a runtime"
            )
        origin = self._launched.get(origin_execution_id)
        if origin is None:
            raise FollowUpError(f"unknown agent execution {origin_execution_id}")
        agent_id = origin.agent_id
        if model_profile is not None:
            profile_agent = self._investigators.get(model_profile)
            if profile_agent is None or profile_agent not in self._agents:
                raise FollowUpError(f"model profile {model_profile!r} has no agent")
            agent_id = profile_agent
        version = None
        if instruction is not None:
            version = self._instructions.get(origin_execution_id, 0) + 1
            self._instructions[origin_execution_id] = version
        task = AgentTask(
            task_id=f"follow-up-{uuid4()}",
            agent_id=agent_id,
            workflow_step=origin.workflow_step,
            input={
                **origin.input,
                "follow_up_of": str(origin_execution_id),
                "instruction": instruction,
                "instruction_version": version,
                "model_profile": model_profile,
                **({} if strategy is None else {"strategy": strategy}),
            },
            parent_task_id=origin.task_id,
            max_runtime_seconds=(
                origin.max_runtime_seconds if max_runtime_seconds is None else max_runtime_seconds
            ),
        )
        self._emit(
            "agent.follow_up.requested",
            AgentFollowUpRequested(
                origin_execution_id=origin_execution_id,
                origin_agent_id=origin.agent_id,
                origin_task_id=origin.task_id,
                task_id=task.task_id,
                agent_id=agent_id,
                model_profile=model_profile,
                instruction=instruction,
                instruction_version=version,
                strategy=strategy,
                max_runtime_seconds=max_runtime_seconds,
                reason=reason,
            ),
        )
        self._enqueue(task)
        return task.task_id

    def recheck_lemma(self, lemma_id: UUID, reason: str | None = None) -> str:
        """Queue a new verification run of a lemma verified in this run (UI §10.1; F-20.07).

        The task of the execution that wrote the latest ``lemma.verified`` for ``lemma_id`` runs
        again on the same agent, with ``recheck_of`` naming the earlier verification result. The
        request is written as ``lemma.recheck.requested``. The new check archives its own result;
        the earlier result, its archive and its events are not touched.

        Returns:
            The task id of the new run; its ``agent.started`` names it.

        Raises:
            LemmaRecheckError: The run has ended or has no verified lemma ``lemma_id``.
        """
        if self._final is not None:
            raise LemmaRecheckError("run has ended")
        verified = self._verified_lemmas.get(lemma_id)
        if verified is None:
            raise LemmaRecheckError(f"lemma {lemma_id} has no verification in this run")
        execution_id, result_id = verified
        origin = self._launched[execution_id]
        task = AgentTask(
            task_id=f"lemma-recheck-{uuid4()}",
            agent_id=origin.agent_id,
            workflow_step=origin.workflow_step,
            input={**origin.input, "recheck_of": str(result_id)},
            parent_task_id=origin.task_id,
            max_runtime_seconds=origin.max_runtime_seconds,
        )
        self._emit(
            "lemma.recheck.requested",
            LemmaRecheckRequested(
                lemma_id=lemma_id,
                origin_execution_id=execution_id,
                origin_verification_result_id=result_id,
                task_id=task.task_id,
                agent_id=origin.agent_id,
                reason=reason,
            ),
        )
        self._enqueue(task)
        return task.task_id

    def change_experiment(
        self, simulation_run_id: UUID, changes: JsonObject, reason: str | None = None
    ) -> str:
        """Queue a new version of a simulation with changed settings (UI §10.1; F-20.08).

        ``changes`` may hold ``parameters`` (merged key by key into the settings of the run),
        ``seed``, ``precision`` and ``tolerance``. The task of the execution that wrote
        ``simulation.run.completed`` for ``simulation_run_id`` runs again on the same agent with
        the changed settings, so the new run starts from the settings of the run it is based on,
        also when that run was a version itself. The request is written as
        ``experiment.version.requested``. The new run has its own id, samples and result
        artifact and writes ``simulation.run.completed`` with ``version`` and ``derived_from``;
        the earlier run, its samples, artifact and events are not touched. A version number
        belongs to a request: if the run fails, its number stays unused.

        Returns:
            The task id of the new run; its ``agent.started`` names it.

        Raises:
            ExperimentChangeError: The run has ended, ``simulation_run_id`` is no simulation of
                this run, the task was no single ``simulation``, the settings are invalid or
                ``changes`` changes nothing.
        """
        if self._final is not None:
            raise ExperimentChangeError("run has ended")
        known = self._simulations.get(simulation_run_id)
        if known is None:
            raise ExperimentChangeError(f"simulation {simulation_run_id} is not part of this run")
        execution_id = known[0]
        unknown = sorted(set(changes) - EXPERIMENT_CHANGES)
        if unknown:
            raise ExperimentChangeError(
                f"unknown settings {unknown}; changeable: {sorted(EXPERIMENT_CHANGES)}"
            )
        origin = self._launched[execution_id]
        old = origin.input.get("spec")
        if origin.input.get("kind") != "simulation" or not isinstance(old, dict):
            raise ExperimentChangeError(
                "only the settings of a single simulation task can be changed"
            )
        new: JsonObject = {**old, **{k: v for k, v in changes.items() if k != "parameters"}}
        if "parameters" in changes:
            extra = changes["parameters"]
            before = old.get("parameters", {})
            if not isinstance(extra, dict) or not isinstance(before, dict):
                raise ExperimentChangeError("changes.parameters must be an object")
            new["parameters"] = {**before, **extra}
        try:
            SimulationSpec.model_validate(new)
        except ValueError as error:
            raise ExperimentChangeError(f"the changed settings are invalid: {error}") from None
        if new == old:
            raise ExperimentChangeError("the changes leave the settings as they are")
        root = self._root_simulation(simulation_run_id)
        version = self._experiment_versions.get(root, self._simulations[root][1]) + 1
        self._experiment_versions[root] = version
        task = AgentTask(
            task_id=f"experiment-version-{uuid4()}",
            agent_id=origin.agent_id,
            workflow_step=origin.workflow_step,
            input={
                **origin.input,
                "spec": new,
                "version": version,
                "derived_from": str(simulation_run_id),
            },
            parent_task_id=origin.task_id,
            max_runtime_seconds=origin.max_runtime_seconds,
        )
        self._emit(
            "experiment.version.requested",
            ExperimentVersionRequested(
                origin_simulation_run_id=simulation_run_id,
                origin_execution_id=execution_id,
                version=version,
                changes=dict(changes),
                task_id=task.task_id,
                agent_id=origin.agent_id,
                reason=reason,
            ),
        )
        self._enqueue(task)
        return task.task_id

    def _root_simulation(self, simulation_run_id: UUID) -> UUID:
        """The first run of the chain ``simulation_run_id`` belongs to."""
        current = simulation_run_id
        while (origin := self._simulations[current][2]) is not None and origin in self._simulations:
            current = origin
        return current

    def resolve_escalation(self, escalation_id: UUID, resolution: str) -> None:
        """Answer an open escalation; its branch is searched again (UI §10; F-20.11).

        Writes ``human.escalation.resolved`` and wakes agents waiting in
        ``AgentContext.wait_for_resolution``.

        Raises:
            EscalationError: The run has ended or ``escalation_id`` is not open.
        """
        if self._final is not None:
            raise EscalationError("run has ended")
        node_id = self._escalated.get(escalation_id)
        if node_id is None:
            raise EscalationError(f"escalation {escalation_id} is not open")
        self._emit(
            "human.escalation.resolved",
            HumanEscalationResolved(
                escalation_id=escalation_id, proof_node_id=node_id, resolution=resolution
            ),
            proof_node_id=node_id,
        )
        del self._escalated[escalation_id]
        self._answers[escalation_id] = resolution
        self._resolved.set()

    def _escalate(
        self,
        ctx: AgentContext,
        proof_node_id: UUID,
        reason_code: EscalationReason,
        reason: str,
    ) -> UUID:
        escalation_id = uuid4()
        agent_id = ctx.task.agent_id
        self._emit(
            "human.escalation.requested",
            HumanEscalationRequested(
                escalation_id=escalation_id,
                proof_node_id=proof_node_id,
                agent_id=agent_id,
                execution_id=ctx.execution_id,
                reason_code=reason_code,
                reason=reason,
            ),
            agent_id=agent_id,
            proof_node_id=proof_node_id,
        )
        self._escalated[escalation_id] = proof_node_id
        return escalation_id

    async def _wait_for_resolution(self) -> None:
        if self._final is not None:
            raise AgentStoppedError
        self._resolved.clear()
        await self._resolved.wait()
        if self._final is not None:
            raise AgentStoppedError

    def _used(self) -> dict[str, float | None]:
        """Consumption so far per changeable limit; ``None`` when not measured."""
        runtime = max(0.0, self._monotonic() - self._started) if self._started else 0.0
        return {
            "max_model_calls": self._model_calls,
            "max_tokens": self._tokens,
            "max_runtime_seconds": runtime,
            "max_cpu_seconds": self._cpu,
            "max_gpu_seconds": self._gpu,
        }

    # -- scheduling -------------------------------------------------------------------------

    async def _loop(self) -> None:
        while self._final is None:
            if self._resumed.is_set():
                while self._queue:
                    self._launch(self._queue.popleft())
            if not self._active and not self._queue and not self._reconstructions:
                self._finish(RunStatus.COMPLETED, StopReason.ALL_TASKS_DONE)
                return
            self._wakeup.clear()
            await self._wakeup.wait()
            await self._wait_for_sink()  # a stop during the wait ends the loop

    def _reference_solution(self, agent_id: str, execution_id: UUID) -> str:
        if not self.run.rules.reference_solution_access:
            self._emit(
                "reference_solution.denied",
                ReferenceSolutionDenied(
                    agent_id=agent_id, execution_id=execution_id, mode=self.run.mode.value
                ),
                agent_id=agent_id,
            )
        if not self.run.rules.reference_solution_access or self._reference is None:
            log.warning(
                "reference solution denied: agent %s in mode %s", agent_id, self.run.mode.value
            )
            raise ReferenceSolutionHiddenError(
                f"reference solution is not available in mode {self.run.mode.value}"
            )
        return self._reference

    def _enqueue(self, task: AgentTask) -> None:
        if task.agent_id not in self._agents:
            raise UnknownAgentError(task.agent_id)
        self._task_traces[id(task)] = _TaskTrace(
            task,
            start_span(
                "agent.task",
                run_id=str(self.run.id),
                agent_id=task.agent_id,
                task_id=task.task_id,
            ),
            self._monotonic(),
        )
        self._queue.append(task)
        self._wakeup.set()

    def _requeue(self, task: AgentTask) -> None:
        """Put ``task`` back at the head of the queue for another attempt."""
        if (record := self._task_traces.get(id(task))) is not None:
            record.queued_at = self._monotonic()
        self._queue.appendleft(task)

    def _begin_attempt(self, task: AgentTask, execution_id: UUID) -> Span:
        """Start the span of one attempt and count the time the task waited for it."""
        record = self._task_traces[id(task)]
        waited = max(0.0, self._monotonic() - record.queued_at)
        record.queue_seconds += waited
        record.attempts += 1
        return start_span(
            "agent.attempt",
            parent=record.span,
            run_id=str(self.run.id),
            agent_id=task.agent_id,
            task_id=task.task_id,
            execution_id=str(execution_id),
            attempt=record.attempts,
            queue_seconds=waited,
        )

    def _end_attempt(self, execution: _Execution, outcome: str, error: str | None = None) -> None:
        """End the attempt span; the task span too, unless the task is queued again."""
        execution.attempt.set_attribute("outcome", outcome)
        end_span(execution.attempt, error_type=error)
        record = self._task_traces.get(id(execution.task))
        if record is None or outcome == "requeued":
            return
        self._close_task(record, outcome, error)

    def _close_task(self, record: _TaskTrace, outcome: str, error: str | None = None) -> None:
        self._task_traces.pop(id(record.task), None)
        record.span.set_attribute("outcome", outcome)
        record.span.set_attribute("attempts", record.attempts)
        record.span.set_attribute("queue_seconds", record.queue_seconds)
        end_span(record.span, error_type=error)

    def _launch(self, task: AgentTask) -> None:
        agent = self._agents[task.agent_id]
        execution_id = uuid4()
        inference = getattr(agent, "inference", None)
        if not isinstance(inference, InferenceConfig):
            inference = None
        role = getattr(agent, "role", AgentRole.GENERAL)
        self._emit(
            "agent.started",
            AgentStarted(
                agent_id=task.agent_id,
                agent_version=agent.version,
                execution_id=execution_id,
                task_id=task.task_id,
                workflow_step=task.workflow_step,
                parent_task_id=task.parent_task_id,
                role=role.value,
                goal=_goal(task),
                model=inference.model if inference else None,
                inference=_inference(inference),
                tool_grants=[
                    ToolGrantRecord(
                        tool=grant.tool.value,
                        parameters={k: sorted(v) for k, v in sorted(grant.parameters.items())},
                    )
                    for grant in ROLE_PERMISSIONS[role].tools
                ],
            ),
            agent_id=task.agent_id,
        )
        handle = asyncio.create_task(self._execute_agent(agent, task, execution_id))
        self._active[execution_id] = _Execution(
            task, task.agent_id, handle, self._begin_attempt(task, execution_id)
        )
        self._launched[execution_id] = task

    async def _execute_agent(self, agent: Agent, task: AgentTask, execution_id: UUID) -> None:
        role = getattr(agent, "role", AgentRole.GENERAL)
        ctx = AgentContext(self, task, execution_id, role)
        execution = self._active[execution_id]
        outcome = "finished"
        error: str | None = None
        try:
            with activate(execution.attempt):  # tool and Lean spans become its children
                message = await _within(task.max_runtime_seconds, agent.run(task, ctx))
        except asyncio.CancelledError:
            outcome = "requeued" if execution.requeue and self._final is None else "cancelled"
            reason = (
                "missed the pause deadline"
                if execution.requeue
                else (execution.stop_reason or "stopped")
            )
            self._status(execution_id, AgentStatus.CANCELLED, reason)
            if outcome == "requeued":
                self._requeue(task)
        except AgentQuotaExceededError as exc:
            outcome = "cancelled"
            self._status(execution_id, AgentStatus.CANCELLED, str(exc))
        except AgentStoppedError:
            outcome = "cancelled"
            self._status(execution_id, AgentStatus.CANCELLED, "stopped")
        except Exception as exc:  # an agent crash must not end the orchestrator
            outcome, error = "failed", type(exc).__name__
            log.error(
                "agent %s failed in run %s (execution %s)",
                task.agent_id,
                self.run.id,
                execution_id,
                exc_info=exc,
            )
            self._status(execution_id, AgentStatus.FAILED, f"{type(exc).__name__}: {exc}")
            if self.fail_run_on_agent_failure and task.agent_id not in self._auxiliary:
                self._finish(RunStatus.FAILED, StopReason.AGENT_FAILED)
        else:
            self._emit(
                "agent.result.reported", adopt(message, self._results), agent_id=task.agent_id
            )
            self._status(execution_id, AgentStatus.FINISHED)
        finally:
            self._end_attempt(execution, outcome, error)
            self._active.pop(execution_id, None)
            self._waiting.discard(execution_id)
            self._changed.set()
            self._wakeup.set()

    def _start_reconstruction(
        self, calculation: SymbolicCalculationCompleted, proof_node_id: UUID | None
    ) -> None:
        if self._reconstruct is None or self._final is not None:
            return
        handle = asyncio.create_task(
            self._run_reconstruction(self._reconstruct, calculation, proof_node_id)
        )
        self._reconstructions.add(handle)

        def done(task: asyncio.Task[None]) -> None:
            self._reconstructions.discard(task)
            self._wakeup.set()

        handle.add_done_callback(done)

    async def _run_reconstruction(
        self,
        reconstruct: Reconstructor,
        calculation: SymbolicCalculationCompleted,
        proof_node_id: UUID | None,
    ) -> None:
        async with self._reconstructing:
            await self._resumed.wait()
            if self._final is not None:
                return
            try:
                payload = await reconstruct(calculation, self._trace_id)
            except Exception:  # no verdict: the calculation stays symbolic evidence
                log.exception(
                    "reconstruction of calculation %s failed in run %s",
                    calculation.evidence_id,
                    self.run.id,
                )
                return
            await self._resumed.wait()
            if payload is not None:
                self._emit(
                    "symbolic.reconstruction.completed", payload, proof_node_id=proof_node_id
                )

    async def _wait_for_sink(self) -> None:
        """Hold back while a write-behind sink is full; ``_emit`` itself cannot wait (F-14.24)."""
        if self._final is not None or not isinstance(self._sink, CapacityAwareSink):
            return
        capacity = asyncio.ensure_future(self._sink.wait_for_capacity())
        stopped = asyncio.ensure_future(self._stopped.wait())
        try:
            await asyncio.wait({capacity, stopped}, return_when=asyncio.FIRST_COMPLETED)
        finally:  # a stop must not wait for a store that does not answer
            capacity.cancel()
            stopped.cancel()

    async def _checkpoint(self, execution_id: UUID) -> None:
        await self._wait_for_sink()
        if self._final is not None:
            raise AgentStoppedError
        if not self._resumed.is_set():
            self._waiting.add(execution_id)
            self._changed.set()
            try:
                await self._resumed.wait()
            finally:
                self._waiting.discard(execution_id)
            if self._final is not None:
                raise AgentStoppedError

    async def _cancel_agents(self) -> None:
        handles = [e.handle for e in self._active.values()] + list(self._reconstructions)
        for handle in handles:
            handle.cancel()
        if handles:
            await asyncio.wait(handles, timeout=self.control_timeout)

    async def _shutdown(self) -> None:
        self._resumed.set()  # release paused agents so they see the stop
        handles = [e.handle for e in self._active.values()] + list(self._reconstructions)
        if not handles:
            return
        _, pending = await asyncio.wait(handles, timeout=self.control_timeout)
        for handle in pending:
            handle.cancel()
        await asyncio.gather(*pending, return_exceptions=True)

    # -- budget -----------------------------------------------------------------------------

    def _record_model_call(self, tokens: int | None) -> None:
        self._model_calls += 1
        if tokens is not None:
            self._tokens = (self._tokens or 0) + tokens
        self._emit(
            "budget.updated",
            BudgetUpdated(
                model_calls_used=self._model_calls,
                tokens_used=self._tokens,
                runtime_seconds_used=max(0.0, self._monotonic() - self._started),
            ),
        )
        budget = self.run.budget
        tokens_exhausted = (
            budget.max_tokens is not None
            and self._tokens is not None
            and self._tokens >= budget.max_tokens
        )
        if self._model_calls >= budget.max_model_calls:
            self._quota_reached(
                StopReason.MODEL_CALL_BUDGET,
                "model_calls",
                budget.max_model_calls,
                self._model_calls,
            )
        elif tokens_exhausted:
            assert budget.max_tokens is not None and self._tokens is not None
            self._quota_reached(StopReason.TOKEN_BUDGET, "tokens", budget.max_tokens, self._tokens)

    def _record_usage(self, usage: UsageRecorded) -> None:
        """Charge ``usage`` to the run and its agent; stop whatever reached a quota (F-24.06).

        Raises:
            AgentQuotaExceededError: If the agent reached its own quota.
        """
        self._cost = _add(self._cost, usage.cost)
        self._cpu = _add(self._cpu, usage.cpu_seconds)
        self._gpu = _add(self._gpu, usage.gpu_seconds)
        budget = self.run.budget
        for reason, resource, limit, used in (
            (StopReason.COST_BUDGET, "cost", budget.max_cost, self._cost),
            (StopReason.CPU_BUDGET, "cpu_seconds", budget.max_cpu_seconds, self._cpu),
            (StopReason.GPU_BUDGET, "gpu_seconds", budget.max_gpu_seconds, self._gpu),
        ):
            if limit is not None and used is not None and used >= limit:
                self._quota_reached(reason, resource, limit, used)
                break
        quota = budget.agent
        if quota is None:
            return
        charged = self._agent_usage.setdefault(usage.execution_id, {"model_calls": 0.0})
        charged["model_calls"] += 1
        if usage.input_tokens is not None or usage.output_tokens is not None:
            tokens = (usage.input_tokens or 0) + (usage.output_tokens or 0)
            charged["tokens"] = charged.get("tokens", 0.0) + tokens
        if usage.cost is not None:
            charged["cost"] = charged.get("cost", 0.0) + usage.cost
        for resource, limit in (
            ("model_calls", quota.max_model_calls),
            ("tokens", quota.max_tokens),
            ("cost", quota.max_cost),
        ):
            if limit is not None and charged.get(resource, -1.0) >= limit:
                self._emit(
                    "quota.exceeded",
                    QuotaExceeded(
                        scope="AGENT",
                        resource=resource,
                        limit=limit,
                        used=charged[resource],
                        agent_id=usage.agent_id,
                        execution_id=usage.execution_id,
                    ),
                    agent_id=usage.agent_id,
                )
                raise AgentQuotaExceededError(f"quota exceeded: {resource}")

    def _quota_reached(self, reason: StopReason, resource: str, limit: float, used: float) -> None:
        """Early stop of the run at a quota: ``quota.exceeded``, then the final status."""
        if self._final is None:
            self._emit(
                "quota.exceeded",
                QuotaExceeded(scope="RUN", resource=resource, limit=limit, used=used),
            )
        self._finish(self._budget_status(), reason)

    def _budget_status(self) -> RunStatus:
        return RunStatus.COMPLETED if self.run.status is RunStatus.RUNNING else RunStatus.CANCELLED

    # -- helpers ----------------------------------------------------------------------------

    def _finish(self, status: RunStatus, reason: StopReason) -> None:
        if self._final is None:
            self._final = status
            self._stop_reason = reason
        self._resumed.set()
        self._resolved.set()
        self._stopped.set()
        self._wakeup.set()

    def _status(self, execution_id: UUID, status: AgentStatus, reason: str | None = None) -> None:
        agent_id = self._active[execution_id].agent_id
        self._emit(
            "agent.status.changed",
            AgentStatusChanged(
                agent_id=agent_id, execution_id=execution_id, status=status, reason=reason
            ),
            agent_id=agent_id,
        )

    def _emit(
        self,
        type_: str,
        payload: Payload,
        *,
        agent_id: str | None = None,
        proof_node_id: UUID | None = None,
    ) -> None:
        draft = EventDraft(
            event_id=uuid4(),
            timestamp=self._clock(),
            type=type_,
            schema_version=current_version(type_),
            run_id=self.run.id,
            trace_id=self._trace_id,
            payload=payload.model_dump(mode="json"),
            problem_id=self.run.problem_id,
            agent_id=agent_id,
            proof_node_id=proof_node_id,
        )
        self._sink.append(draft)
        self._results.apply(draft)


async def _within(seconds: float | None, run: Awaitable[AgentResultMessage]) -> AgentResultMessage:
    """Await ``run`` within the task's own time budget; ``None`` means no own budget (F-20.04)."""
    try:
        async with asyncio.timeout(seconds) as limit:
            return await run
    except TimeoutError:
        if limit.expired():
            raise AgentQuotaExceededError(f"task runtime budget of {seconds:g} s spent") from None
        raise


def _goal(task: AgentTask) -> str | None:
    """Mathematical goal of the task: ``goal``, else ``lean_statement`` of its input."""
    for key in ("goal", "lean_statement"):
        value = task.input.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def _inference(config: InferenceConfig | None) -> JsonObject | None:
    """Inference settings for the agent card; the long system prompt stays out."""
    if config is None:
        return None
    return {"prompt_version": config.prompt_version, **config.parameters}


__all__ = [
    "ORCHESTRATOR_EVENTS",
    "Agent",
    "AgentContext",
    "AgentQuotaExceededError",
    "AgentStoppedError",
    "AgentTask",
    "BranchPriorityError",
    "BudgetChangeError",
    "EventSink",
    "InvestigationError",
    "Orchestrator",
    "ReferenceSolutionHiddenError",
    "UnknownAgentError",
]


def _add(total: float | None, value: float | None) -> float | None:
    """Sum that stays ``None`` until a value is reported."""
    return total if value is None else (total or 0.0) + value
