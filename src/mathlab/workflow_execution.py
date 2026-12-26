"""Reproducible execution of a workflow version (F-22.04, UI §20 stage 3).

The executor walks the graph and records every decision as an event. What a step does is up to
injected handlers; binding them to the agents and the checker is F-22.09. The executor sets no
verification status: a ``CHECK`` step only calls the check handler.

A run records the workflow version, the environment fingerprint, the seed and the mode.
Every step visit
gets a seed derived from them, so handlers that draw their randomness from it, with models
configured deterministically, repeat the same decisions.
"""

import hashlib
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence, Set
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.contracts import FailureCode
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import validate_payload
from mathlab.core.event_versions import current_version
from mathlab.core.payloads.base import Payload
from mathlab.core.payloads.workflow import (
    WorkflowRunFinished,
    WorkflowRunStarted,
    WorkflowStepFinished,
    WorkflowStepStarted,
)
from mathlab.core.run import OperatingMode
from mathlab.core.workflow import (
    AgentStep,
    ApprovalStep,
    CheckStep,
    EndStep,
    StepResult,
    StopReason,
    Workflow,
    WorkflowRef,
)
from mathlab.core.workflow_validation import require_valid
from mathlab.storage.events import EventDraft
from mathlab.storage.workflows import WorkflowStore


class EnvironmentChangedError(RuntimeError):
    """A repetition was asked for in another environment than the recorded one."""


class StepReport(BaseModel):
    """What a handler says about its step."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    result: StepResult
    failure: FailureCode | None = None
    model_calls: int = Field(default=0, ge=0)


@dataclass(frozen=True)
class StepContext[S]:
    """One visit of one step."""

    run_id: UUID
    step: S
    visit: int
    seed: int
    remaining_model_calls: int


@dataclass(frozen=True)
class StepHandlers:
    """What the three kinds of steps do."""

    agent: Callable[[StepContext[AgentStep]], Awaitable[StepReport]]
    check: Callable[[StepContext[CheckStep]], Awaitable[StepReport]]
    approval: Callable[[StepContext[ApprovalStep]], Awaitable[StepReport]]


def step_seed(seed: int, step: str, visit: int) -> int:
    """The seed of one visit, stable across processes and platforms."""
    digest = hashlib.sha256(f"{seed}:{step}:{visit}".encode()).digest()
    return int.from_bytes(digest[:4])


def next_step(
    workflow: Workflow, source: str, result: StepResult, failure: FailureCode | None
) -> str | None:
    """The target of the most specific transition, or ``None`` if none covers the result."""
    edges = [t for t in workflow.transitions if t.source == source]
    for matches in (
        [t for t in edges if t.when is result and failure in t.failures],
        [t for t in edges if t.when is result and not t.failures],
        [t for t in edges if t.when is None],
    ):
        if matches:
            return matches[0].target
    return None


class WorkflowExecutor:
    """Executes stored workflow versions and records them as events of a run."""

    def __init__(
        self,
        workflows: WorkflowStore,
        append: Callable[[EventDraft], object],
        handlers: StepHandlers,
        *,
        environment_fingerprint: str,
        tool_rights: Mapping[str, Set[str]],
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._workflows = workflows
        self._append = append
        self._handlers = handlers
        self._fingerprint = environment_fingerprint
        self._tool_rights = tool_rights
        self._clock = clock

    async def execute(
        self,
        ref: WorkflowRef,
        *,
        run_id: UUID,
        seed: int,
        mode: OperatingMode,
        trace_id: UUID | None = None,
        problem_id: UUID | None = None,
    ) -> WorkflowRunFinished:
        """Run the version ``ref`` once, for a run that executes nothing else.

        ``trace_id`` and ``problem_id`` are those of the run; without ``trace_id`` the
        execution gets its own.

        Raises:
            UnknownWorkflowError: If the version does not exist or its hash differs.
            InvalidWorkflowError: If it violates a rule of F-22.03.
            ValueError: If it may not start in ``mode``.
        """
        workflow = self._workflows.resolve(ref).workflow
        require_valid(workflow, self._tool_rights)
        if workflow.start.modes and mode not in workflow.start.modes:
            raise ValueError(f"workflow {ref.name!r} may not start in mode {mode}")
        trace = trace_id or uuid4()

        def emit(type_: str, payload: Payload) -> None:
            self._append(
                EventDraft(
                    event_id=uuid4(),
                    timestamp=self._clock(),
                    type=type_,
                    schema_version=current_version(type_),
                    run_id=run_id,
                    trace_id=trace,
                    payload=payload.model_dump(mode="json"),
                    problem_id=problem_id,
                )
            )

        emit(
            "workflow.run.started",
            WorkflowRunStarted(
                workflow=ref, environment_fingerprint=self._fingerprint, seed=seed, mode=mode
            ),
        )
        return await self._walk(workflow, run_id, seed, emit)

    async def repeat(
        self, recorded: Sequence[EventEnvelope], *, run_id: UUID
    ) -> WorkflowRunFinished:
        """Execute version, seed and mode of a recorded run again, as the new run ``run_id``.

        Raises:
            ValueError: If ``recorded`` holds no workflow execution or belongs to ``run_id``.
            EnvironmentChangedError: If the environment fingerprint differs.
        """
        setup = recorded_setup(recorded)
        if any(event.run_id == run_id for event in recorded):
            raise ValueError("a repetition needs a new run")
        if setup.environment_fingerprint != self._fingerprint:
            raise EnvironmentChangedError(
                f"recorded {setup.environment_fingerprint}, now {self._fingerprint}"
            )
        return await self.execute(setup.workflow, run_id=run_id, seed=setup.seed, mode=setup.mode)

    async def _walk(
        self,
        workflow: Workflow,
        run_id: UUID,
        seed: int,
        emit: Callable[[str, Payload], None],
    ) -> WorkflowRunFinished:
        budget = workflow.budget
        assert budget is not None  # require_valid
        steps = {step.id: step for step in workflow.steps}
        visits: Counter[str] = Counter()
        started = self._clock()
        waited = 0.0  # for a person; an answer may take longer than the workflow may compute
        calls = 0
        current = workflow.entry

        def finish(reason: StopReason) -> WorkflowRunFinished:
            step = steps[current]
            outcome = step.outcome if isinstance(step, EndStep) else None
            finished = WorkflowRunFinished(
                reason=reason,
                outcome=outcome if reason is StopReason.END_REACHED else None,
                step=current,
            )
            emit("workflow.run.finished", finished)
            return finished

        while True:
            step = steps[current]
            if isinstance(step, EndStep):
                return finish(StopReason.END_REACHED)
            if step.max_visits is not None and visits[current] >= step.max_visits:
                return finish(StopReason.VISIT_LIMIT)
            elapsed = (self._clock() - started).total_seconds() - waited
            needs_model = isinstance(step, AgentStep) and "model.complete" in step.tools
            if elapsed >= budget.max_runtime_seconds or (
                needs_model and calls >= budget.max_model_calls
            ):
                return finish(StopReason.BUDGET_EXHAUSTED)
            visits[current] += 1
            visit, own = visits[current], step_seed(seed, current, visits[current])
            emit("workflow.step.started", WorkflowStepStarted(step=current, visit=visit, seed=own))
            remaining = max(budget.max_model_calls - calls, 0)
            try:
                match step:
                    case AgentStep():
                        report = await self._handlers.agent(
                            StepContext(run_id, step, visit, own, remaining)
                        )
                    case CheckStep():
                        report = await self._handlers.check(
                            StepContext(run_id, step, visit, own, remaining)
                        )
                    case ApprovalStep():
                        asked = self._clock()
                        report = await self._handlers.approval(
                            StepContext(run_id, step, visit, own, remaining)
                        )
                        waited += (self._clock() - asked).total_seconds()
            except BaseException:
                finish(StopReason.ABORTED)
                raise
            calls += report.model_calls
            target = next_step(workflow, current, report.result, report.failure)
            emit(
                "workflow.step.finished",
                WorkflowStepFinished(
                    step=current,
                    visit=visit,
                    result=report.result,
                    failure=report.failure,
                    next_step=target,
                    model_calls=report.model_calls,
                ),
            )
            if calls > budget.max_model_calls:
                return finish(StopReason.BUDGET_EXHAUSTED)
            if target is None:
                return finish(StopReason.NO_TRANSITION)
            current = target


def recorded_setup(events: Iterable[EventEnvelope]) -> WorkflowRunStarted:
    """What the run of ``events`` executed.

    Raises:
        ValueError: If there is no workflow execution in ``events``.
    """
    for event in events:
        if event.type == "workflow.run.started":
            payload = validate_payload(event)
            assert isinstance(payload, WorkflowRunStarted)
            return payload
    raise ValueError("the events hold no workflow execution")


def decisions(events: Iterable[EventEnvelope]) -> Sequence[Payload]:
    """The sequence of decisions of a run, comparable between runs."""
    kinds = {"workflow.step.started", "workflow.step.finished", "workflow.run.finished"}
    return [validate_payload(event) for event in events if event.type in kinds]
