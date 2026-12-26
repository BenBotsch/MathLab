"""Orchestrator core: runs agents per run under budget and control (ARCH §4.1, §6.4, §7.2; F-07.03).

ADR-0004 option B: agents are ``asyncio`` tasks in the orchestrator's process. Control is
cooperative. An agent calls ``AgentContext.checkpoint()`` between its steps; while the run is
paused the call blocks, after a stop it raises ``AgentStoppedError``. ``pause`` and ``stop`` wait
at most ``control_timeout`` seconds for every agent. An agent that misses the deadline is
cancelled: on pause its task is queued again for ``resume``, on stop it is gone.

Interventions of people go through ``Orchestrator.control`` (``mathlab.run_control``, F-26.08).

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
  the API set it (F-14.17). A crash of an ``auxiliary`` agent never ends the run (F-07.20). A
  result that cannot be reported counts as a crash (F-07.26).

Every execution gets a final status, also one stopped before its first step (F-07.26).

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
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol, runtime_checkable
from uuid import UUID, uuid4

from opentelemetry.trace import Span

from mathlab.agent_task import AgentTask
from mathlab.core.agent_messages import AgentResultMessage
from mathlab.core.event_types import (
    AgentStarted,
    AgentStatusChanged,
    AgentToolCalled,
    AgentToolFinished,
    BudgetUpdated,
    EscalationReason,
    HumanEscalationRequested,
    LemmaVerified,
    Payload,
    ProofGoalCreated,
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
from mathlab.core.primitives import JsonObject
from mathlab.core.run import (
    Run,
    RunBudget,
    RunStatus,
    StopReason,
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
from mathlab.run_control import (
    EXPERIMENT_CHANGES,
    AgentStopError,
    BranchPriorityError,
    BudgetChangeError,
    EscalationError,
    ExperimentChangeError,
    FollowUpError,
    Hint,
    HintError,
    InvestigationError,
    LemmaRecheckError,
    RunControl,
)
from mathlab.search_budget import SearchBudgetController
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
        "problem.candidate.checked",
        "run.created",
        "run.paused",
        "run.resumed",
        "run.completed",
        "run.postprocessing.recorded",
        "workflow.run.started",
        "workflow.step.started",
        "workflow.step.finished",
        "workflow.run.finished",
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


class AgentStoppedError(Exception):
    """Raised by ``AgentContext.checkpoint`` after the run was stopped."""


class AgentQuotaExceededError(AgentStoppedError):
    """Raised by ``AgentContext.record_usage`` when the agent reached its quota (F-24.06)."""


@dataclass
class _Family:
    """A task a driver waits for, with the tasks handed back from it."""

    root: AgentTask
    result: asyncio.Future[tuple[AgentResultMessage, ...]]
    open: set[int]
    messages: list[AgentResultMessage] = field(default_factory=list)
    failure: str | None = None


class AssignmentFailedError(RuntimeError):
    """An assigned task ended without a result: its agent crashed or was cancelled."""


Driver = Callable[[], Awaitable[None]]
"""Decides while the run executes which tasks to assign, e.g. a workflow (F-22.09)."""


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
        self.hints = orchestrator.control.hints_for(task.agent_id)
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

        While every active execution waits here, the run spends no runtime budget (F-22.10): a
        person may take longer to answer than the run may compute. The agent counts as held at a
        checkpoint, so a pause does not cancel it, and an answer given while the run is paused
        takes effect when it resumes.

        Raises:
            AgentStoppedError: If the run is stopping.
        """
        await self._orchestrator._wait_for_resolution(self.execution_id)

    def hand_back(self, task: AgentTask) -> None:
        """Queue a follow-up task for the orchestrator to assign (ARCH §6.4)."""
        self._orchestrator._enqueue(task.model_copy(update={"parent_task_id": self.task.task_id}))

    def goal_of(self, proof_node_id: UUID) -> str | None:
        """The goal the run's graph shows at a node; ``None`` if the run wrote no such node."""
        return self._orchestrator._node_goals.get(proof_node_id)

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


class _Controlled:
    """The view of an orchestrator that its ``RunControl`` acts on (``ControlledRun``)."""

    def __init__(self, orchestrator: "Orchestrator") -> None:
        self._o = orchestrator

    @property
    def run(self) -> Run:
        return self._o.run

    @property
    def ended(self) -> bool:
        return self._o._final is not None

    @property
    def agents(self) -> Collection[str]:
        return self._o._agents.keys()

    @property
    def launched(self) -> Mapping[UUID, AgentTask]:
        return self._o._launched

    @property
    def verified_lemmas(self) -> Mapping[UUID, tuple[UUID, UUID]]:
        return self._o._verified_lemmas

    @property
    def simulations(self) -> Mapping[UUID, tuple[UUID, int, UUID | None]]:
        return self._o._simulations

    async def pause(self, reason: str | None) -> None:
        await self._o._pause(reason)

    async def resume(self) -> None:
        await self._o._resume()

    def stop(self) -> None:
        self._o.stop()

    def cancel_execution(self, execution_id: UUID, reason: str) -> bool:
        return self._o._cancel_execution(execution_id, reason)

    def used(self) -> dict[str, float | None]:
        return self._o._used()

    def apply_budget(
        self,
        budget: RunBudget,
        changed: Collection[str],
        runtime_used: float,
        reason: str | None,
    ) -> None:
        self._o._apply_budget(budget, changed, runtime_used, reason)

    def escalated_node(self, escalation_id: UUID) -> UUID | None:
        return self._o._escalated.get(escalation_id)

    def close_escalation(self, escalation_id: UUID, resolution: str) -> None:
        self._o._close_escalation(escalation_id, resolution)

    def enqueue(self, task: AgentTask) -> None:
        self._o._enqueue(task)

    def emit(self, type_: str, payload: Payload, *, proof_node_id: UUID | None = None) -> None:
        self._o._emit(type_, payload, proof_node_id=proof_node_id)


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
        self._verified_lemmas: dict[UUID, tuple[UUID, UUID]] = {}
        """Per lemma the execution and verification result of its latest ``lemma.verified``."""
        self._simulations: dict[UUID, tuple[UUID, int, UUID | None]] = {}
        """Per simulation run of this run its execution, experiment version and origin run."""
        self._node_goals: dict[UUID, str] = {}
        """Goal of every proof node the run wrote (F-08.20)."""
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
        self._asking: set[UUID] = set()
        """Executions waiting for the answer of a person (F-22.10)."""
        self._idle_since: float | None = None
        """Since when the run only waits for a person; its runtime does not count then."""
        self._idle_seconds = 0.0
        # ``None`` until a call reports the value: not measured is not 0 (ADR-0003).
        self._cost: float | None = None
        self._cpu: float | None = None
        self._gpu: float | None = None
        self._agent_usage: dict[UUID, dict[str, float]] = {}
        self._runtime: asyncio.Timeout | None = None
        self._reference = reference_solution
        self._reconstruct = reconstruct
        self._auxiliary = frozenset(auxiliary)
        self._reconstructions: set[asyncio.Task[None]] = set()
        self._reconstructing = asyncio.Lock()
        self._drivers: set[asyncio.Task[None]] = set()
        self._families: dict[str, _Family] = {}
        """Tasks a driver waits for, and the tasks they handed back, by ``task_id``."""
        self._messages: dict[int, AgentResultMessage] = {}
        self.control = RunControl(
            _Controlled(self), investigators=investigators, search_budget=search_budget
        )
        """Interventions of people into this run."""

    # -- lifecycle --------------------------------------------------------------------------

    @property
    def model_calls(self) -> int:
        """Model calls counted against the run budget so far."""
        return self._model_calls

    @property
    def trace_id(self) -> UUID:
        """Trace id of every event of this run (F-23.01)."""
        return self._trace_id

    async def execute(
        self, tasks: Iterable[AgentTask], *, driver: Driver | None = None
    ) -> RunStatus:
        """Assign ``tasks`` and every handed-back task until a stop criterion holds.

        The run's trace id is bound for the whole execution, so agent tasks and logs inherit it.
        ``run.created`` is stored by the caller before it executes the run (F-14.26).
        ``driver`` runs next to the tasks and gives the orchestrator further ones with
        ``assign``; the run is not done while it runs. A driver that fails fails the run.
        """
        with bound_trace(self._trace_id):
            return await self._execute(tasks, driver)

    async def assign(self, task: AgentTask) -> AgentResultMessage:
        """Queue ``task`` for a driver and wait for its agent's reported result.

        Raises:
            AgentStoppedError: If the run ends before the task has a result.
            AssignmentFailedError: If the agent crashed or a person stopped it.
        """
        return (await self.assign_tree(task))[0]

    async def assign_tree(self, task: AgentTask) -> tuple[AgentResultMessage, ...]:
        """Like ``assign``, but wait for every task ``task`` hands back as well.

        Returns the result of ``task`` first, then those of the handed-back tasks that reported
        one; a handed-back task that crashed or was stopped is missing.

        Raises:
            AgentStoppedError: If the run ends before all of these tasks are done.
            AssignmentFailedError: If ``task`` itself crashed or a person stopped it.
        """
        if self._final is not None:
            raise AgentStoppedError
        result: asyncio.Future[tuple[AgentResultMessage, ...]]
        result = asyncio.get_running_loop().create_future()
        family = _Family(task, result, {id(task)})
        self._families[task.task_id] = family
        self._enqueue(task)
        return await result

    async def hold(self) -> None:
        """Block a driver while the run is paused.

        Raises:
            AgentStoppedError: If the run is stopping.
        """
        await self._resumed.wait()
        if self._final is not None:
            raise AgentStoppedError

    async def _execute(self, tasks: Iterable[AgentTask], driver: Driver | None) -> RunStatus:
        for task in tasks:
            self._enqueue(task)
        self._started = self._monotonic()
        if driver is not None:
            self._start_driver(driver)
        try:
            async with asyncio.timeout(self.run.budget.max_runtime_seconds) as runtime:
                self._runtime = runtime
                await self._loop()
        except TimeoutError:
            self._quota_reached(
                StopReason.RUNTIME_BUDGET,
                "runtime_seconds",
                self.run.budget.max_runtime_seconds,
                self._elapsed(),
            )
        except asyncio.CancelledError:
            # The server stops. The agents write their CANCELLED before the run's task ends, so
            # its caller can flush them; run.completed follows at the next start (F-14.13).
            await self._cancel_agents()
            for record in list(self._task_traces.values()):
                self._close_task(record, "not_started")
            raise
        finally:
            self._runtime = None  # it cannot be moved any more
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

    async def _pause(self, reason: str | None) -> None:
        """Close the gate and write ``run.paused``; the run must be running."""
        self.run = self.run.transition(RunStatus.PAUSED)
        self._resumed.clear()
        self._emit("run.paused", RunPaused(reason=reason))
        try:
            async with asyncio.timeout(self.control_timeout):
                while not set(self._active) <= self._held():
                    self._changed.clear()
                    await self._changed.wait()
        except TimeoutError:
            laggards = [self._active[i] for i in set(self._active) - self._held()]
            for execution in laggards:
                execution.requeue = True
                execution.handle.cancel()
            await asyncio.gather(*(e.handle for e in laggards), return_exceptions=True)
        for execution_id in sorted(self._held() & set(self._active)):
            self._status(execution_id, AgentStatus.PAUSED, reason)

    def _held(self) -> set[UUID]:
        """Executions that do nothing: at a checkpoint or waiting for a person."""
        return self._waiting | self._asking

    async def _resume(self) -> None:
        """Open the gate and write ``run.resumed``; the run must be paused."""
        self.run = self.run.transition(RunStatus.RUNNING)
        self._emit("run.resumed", RunResumed())
        for execution_id in sorted(self._held() & set(self._active)):
            self._status(execution_id, AgentStatus.RUNNING)
        self._resumed.set()
        self._wakeup.set()

    def stop(self) -> None:
        """End the run as ``CANCELLED``; ``execute`` ends all agents within ``control_timeout``."""
        self._finish(RunStatus.CANCELLED, StopReason.STOPPED)

    def _apply_budget(
        self,
        budget: RunBudget,
        changed: Collection[str],
        runtime_used: float,
        reason: str | None,
    ) -> None:
        """Take the checked ``budget``, move the deadline and write ``budget.updated``."""
        self.run = self.run.model_copy(update={"budget": budget})
        if "max_runtime_seconds" in changed and self._idle_since is None:
            self._move_deadline(runtime_used)
        self._emit(
            "budget.updated",
            BudgetUpdated(
                model_calls_used=self._model_calls,
                tokens_used=self._tokens,
                runtime_seconds_used=runtime_used,
                limits={k: getattr(budget, k) for k in sorted(changed)},
                reason=reason,
            ),
        )

    def _cancel_execution(self, execution_id: UUID, reason: str) -> bool:
        """Cancel one active execution for ``reason``; ``False`` if it is not active."""
        execution = self._active.get(execution_id)
        if execution is None:
            return False
        execution.stop_reason = reason
        execution.handle.cancel()
        return True

    def _close_escalation(self, escalation_id: UUID, resolution: str) -> None:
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

    async def _wait_for_resolution(self, execution_id: UUID) -> None:
        if self._final is not None:
            raise AgentStoppedError
        self._resolved.clear()
        self._asking.add(execution_id)
        self._changed.set()
        self._update_idle()
        try:
            await self._resolved.wait()
            await self._checkpoint(execution_id)  # an answer during a pause waits for its end
        finally:
            self._asking.discard(execution_id)
            self._update_idle()

    def _update_idle(self) -> None:
        """Stop the runtime while the run only waits for a person, and go on afterwards."""
        idle = (
            self._final is None
            and bool(self._active)
            and set(self._active) <= self._asking
            and not self._reconstructions
        )
        if idle and self._idle_since is None:
            self._idle_since = self._monotonic()
            if self._runtime is not None and not self._runtime.expired():
                self._runtime.reschedule(None)
        elif not idle and self._idle_since is not None:
            self._idle_seconds += max(0.0, self._monotonic() - self._idle_since)
            self._idle_since = None
            self._move_deadline(self._elapsed())

    def _move_deadline(self, runtime_used: float) -> None:
        if self._runtime is not None and not self._runtime.expired():
            left = self.run.budget.max_runtime_seconds - runtime_used
            self._runtime.reschedule(asyncio.get_running_loop().time() + left)

    def _elapsed(self) -> float:
        """Runtime charged so far, without the time the run only waited for a person."""
        if not self._started:
            return 0.0
        now = self._monotonic() if self._idle_since is None else self._idle_since
        return max(0.0, now - self._started - self._idle_seconds)

    def _used(self) -> dict[str, float | None]:
        """Consumption so far per changeable limit; ``None`` when not measured."""
        return {
            "max_model_calls": self._model_calls,
            "max_tokens": self._tokens,
            "max_runtime_seconds": self._elapsed(),
            "max_cpu_seconds": self._cpu,
            "max_gpu_seconds": self._gpu,
        }

    # -- scheduling -------------------------------------------------------------------------

    async def _loop(self) -> None:
        while self._final is None:
            if self._resumed.is_set():
                while self._queue:
                    self._launch(self._queue.popleft())
            busy = self._active or self._queue or self._reconstructions or self._drivers
            if not busy:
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
        if task.parent_task_id is not None and (family := self._families.get(task.parent_task_id)):
            family.open.add(id(task))
            self._families[task.task_id] = family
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
        self._resolve_assignment(record.task, outcome)
        record.span.set_attribute("outcome", outcome)
        record.span.set_attribute("attempts", record.attempts)
        record.span.set_attribute("queue_seconds", record.queue_seconds)
        end_span(record.span, error_type=error)

    def _resolve_assignment(self, task: AgentTask, outcome: str) -> None:
        message = self._messages.pop(id(task), None)
        family = self._families.get(task.task_id)
        if family is None or id(task) not in family.open:
            return
        family.open.discard(id(task))
        if message is not None:
            if task is family.root:
                family.messages.insert(0, message)
            else:
                family.messages.append(message)
        elif task is family.root:
            family.failure = outcome
        if family.open or family.result.done():
            return
        if self._final is not None:
            family.result.set_exception(AgentStoppedError())
        elif family.failure is not None:
            family.result.set_exception(
                AssignmentFailedError(f"task {family.root.task_id} {family.failure}")
            )
        else:
            family.result.set_result(tuple(family.messages))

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
        self._update_idle()
        handle.add_done_callback(lambda _: self._end_unstarted(execution_id))

    async def _execute_agent(self, agent: Agent, task: AgentTask, execution_id: UUID) -> None:
        role = getattr(agent, "role", AgentRole.GENERAL)
        ctx = AgentContext(self, task, execution_id, role)
        execution = self._active[execution_id]
        outcome = "finished"
        error: str | None = None
        try:
            with activate(execution.attempt):  # tool and Lean spans become its children
                message = await _within(task.max_runtime_seconds, agent.run(task, ctx))
            # Inside the try: a result that cannot be reported fails the execution (F-07.26).
            self._emit(
                "agent.result.reported", adopt(message, self._results), agent_id=task.agent_id
            )
            if task.task_id in self._families:
                self._messages[id(task)] = message
        except asyncio.CancelledError:
            outcome = self._report_cancelled(execution_id, execution)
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
            self._status(execution_id, AgentStatus.FINISHED)
        finally:
            self._release(execution_id, execution, outcome, error)

    def _report_cancelled(self, execution_id: UUID, execution: _Execution) -> str:
        """Write ``CANCELLED`` and queue a pause laggard again; returns the attempt's outcome."""
        requeue = execution.requeue and self._final is None
        reason = (
            "missed the pause deadline"
            if execution.requeue
            else (execution.stop_reason or "stopped")
        )
        self._status(execution_id, AgentStatus.CANCELLED, reason)
        if requeue:
            self._requeue(execution.task)
        return "requeued" if requeue else "cancelled"

    def _end_unstarted(self, execution_id: UUID) -> None:
        """End an execution cancelled before its first step, whose code never ran (F-07.26)."""
        execution = self._active.get(execution_id)
        if execution is None or not execution.handle.cancelled():
            return
        outcome = "cancelled"
        try:
            outcome = self._report_cancelled(execution_id, execution)
        finally:
            self._release(execution_id, execution, outcome)

    def _release(
        self, execution_id: UUID, execution: _Execution, outcome: str, error: str | None = None
    ) -> None:
        """Close the attempt and tell ``pause`` and the loop that the execution is gone."""
        self._end_attempt(execution, outcome, error)
        self._active.pop(execution_id, None)
        self._waiting.discard(execution_id)
        self._update_idle()
        self._changed.set()
        self._wakeup.set()

    def _start_driver(self, driver: Driver) -> None:
        async def drive() -> None:
            try:
                await driver()
            except AgentStoppedError:
                pass  # the run has its final status already
            except Exception:
                log.exception("driver of run %s failed", self.run.id)
                self._finish(RunStatus.FAILED, StopReason.INTERNAL_ERROR)

        handle = asyncio.create_task(drive())
        self._drivers.add(handle)

        def done(task: asyncio.Task[None]) -> None:
            self._drivers.discard(task)
            self._wakeup.set()

        handle.add_done_callback(done)

    def _abandon_assignments(self) -> None:
        """Tell waiting drivers that the run ends without further results."""
        for family in self._families.values():
            if not family.result.done():
                family.result.set_exception(AgentStoppedError())
        self._families.clear()

    def _start_reconstruction(
        self, calculation: SymbolicCalculationCompleted, proof_node_id: UUID | None
    ) -> None:
        if self._reconstruct is None or self._final is not None:
            return
        handle = asyncio.create_task(
            self._run_reconstruction(self._reconstruct, calculation, proof_node_id)
        )
        self._reconstructions.add(handle)
        self._update_idle()

        def done(task: asyncio.Task[None]) -> None:
            self._reconstructions.discard(task)
            self._update_idle()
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
        handles = [e.handle for e in self._active.values()]
        handles += [*self._reconstructions, *self._drivers]
        for handle in handles:
            handle.cancel()
        if handles:
            await asyncio.wait(handles, timeout=self.control_timeout)

    async def _shutdown(self) -> None:
        self._resumed.set()  # release paused agents so they see the stop
        self._abandon_assignments()
        handles = [e.handle for e in self._active.values()]
        handles += [*self._reconstructions, *self._drivers]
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
                runtime_seconds_used=self._elapsed(),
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
        if isinstance(payload, ProofGoalCreated):
            self._node_goals[payload.proof_node_id] = payload.goal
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
    "EXPERIMENT_CHANGES",
    "ORCHESTRATOR_EVENTS",
    "Agent",
    "AgentContext",
    "AgentQuotaExceededError",
    "AgentStopError",
    "AgentStoppedError",
    "AgentTask",
    "AssignmentFailedError",
    "BranchPriorityError",
    "BudgetChangeError",
    "Driver",
    "EscalationError",
    "EventSink",
    "ExperimentChangeError",
    "FollowUpError",
    "Hint",
    "HintError",
    "InvestigationError",
    "LemmaRecheckError",
    "Orchestrator",
    "ReferenceSolutionHiddenError",
    "RunControl",
    "UnknownAgentError",
]


def _add(total: float | None, value: float | None) -> float | None:
    """Sum that stays ``None`` until a value is reported."""
    return total if value is None else (total or 0.0) + value
