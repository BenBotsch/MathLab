"""Reproducible execution of workflows (F-22.04)."""

import asyncio
import random
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest

from mathlab.core.contracts import FailureCode
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import validate_payload
from mathlab.core.payloads.workflow import WorkflowRunFinished, WorkflowStepFinished
from mathlab.core.run import OperatingMode
from mathlab.core.workflow import Outcome, StepResult, StopReason, Workflow, WorkflowRef
from mathlab.core.workflow_validation import InvalidWorkflowError
from mathlab.permissions import tool_rights
from mathlab.storage.events import EventDraft
from mathlab.storage.workflows import InMemoryWorkflowStore
from mathlab.workflow_execution import (
    EnvironmentChangedError,
    StepContext,
    StepHandlers,
    StepReport,
    WorkflowExecutor,
    decisions,
    next_step,
    recorded_setup,
)
from mathlab.workflows import standard_workflows

FINGERPRINT = "sha256:" + "1" * 64
NOW = datetime(2026, 12, 25, tzinfo=UTC)
MODE = OperatingMode.BLIND_REDISCOVERY
Handler = Callable[[StepContext[Any]], Awaitable[StepReport]]


async def random_report(context: StepContext[Any]) -> StepReport:
    """Stands for a model that is deterministic for a given seed."""
    result = random.Random(context.seed).choice(list(StepResult))
    return StepReport(result=result)


async def succeed(context: StepContext[Any]) -> StepReport:
    return StepReport(result=StepResult.SUCCEEDED)


class MemoryEvents:
    """Numbers and validates events as the PostgreSQL store does."""

    def __init__(self) -> None:
        self._events: list[EventEnvelope] = []

    def append(self, draft: EventDraft) -> None:
        event = EventEnvelope(**dict(draft), sequence=len(self.read(draft.run_id)) + 1)
        validate_payload(event)
        self._events.append(event)

    def read(self, run_id: UUID) -> list[EventEnvelope]:
        return [event for event in self._events if event.run_id == run_id]


class Setup:
    def __init__(
        self,
        workflow: Workflow,
        handler: Handler = random_report,
        fingerprint: str = FINGERPRINT,
        clock: Callable[[], datetime] = lambda: NOW,
    ) -> None:
        self.workflows = InMemoryWorkflowStore(tool_rights())
        self.ref = self.workflows.save("w", workflow, NOW).ref
        self.events = MemoryEvents()
        self.handlers = StepHandlers(handler, handler, handler)
        self.executor = WorkflowExecutor(
            self.workflows,
            self.events.append,
            self.handlers,
            environment_fingerprint=fingerprint,
            tool_rights=tool_rights(),
            clock=clock,
        )

    def run(self, seed: int = 1) -> tuple[WorkflowRunFinished, list[Any]]:
        run_id = uuid4()
        finished = asyncio.run(self.executor.execute(self.ref, run_id=run_id, seed=seed, mode=MODE))
        return finished, self.events.read(run_id)


def loop(**more: Any) -> Workflow:
    """A step that repeats until it succeeds, at most three times."""
    content: dict[str, Any] = {
        "title": "t",
        "start": {"input": "CONFIRMED_STATEMENT"},
        "entry": "work",
        "steps": [
            {
                "kind": "AGENT",
                "id": "work",
                "title": "w",
                "role": "GENERAL",
                "max_visits": 3,
                "tools": ["model.complete"],
            },
            {"kind": "END", "id": "no", "title": "n", "outcome": "FAILURE"},
        ],
        "transitions": [
            {"source": "work", "target": "work", "when": "PARTIAL"},
            {"source": "work", "target": "no", "when": "SUCCEEDED"},
        ],
        "budget": {"max_model_calls": 10, "max_runtime_seconds": 60},
    }
    return Workflow.model_validate(content | more)


def always(result: StepResult, **more: Any) -> Handler:
    async def handler(context: StepContext[Any]) -> StepReport:
        return StepReport(result=result, **more)

    return handler


@pytest.mark.parametrize("name", sorted(standard_workflows()))
def test_the_same_version_and_seed_take_the_same_decisions(name: str) -> None:
    setup = Setup(standard_workflows()[name])
    for seed in range(20):
        first, events = setup.run(seed)
        second, again = setup.run(seed)
        assert first == second
        assert decisions(events) == decisions(again)


def test_another_seed_can_take_other_decisions() -> None:
    setup = Setup(standard_workflows()["strategic_exploration"])
    paths = {str(decisions(setup.run(seed)[1])) for seed in range(20)}
    assert len(paths) > 1


def test_a_run_records_version_environment_and_seed_and_can_be_repeated() -> None:
    setup = Setup(standard_workflows()["verification"])
    _, events = setup.run(seed=7)

    recorded = recorded_setup(events)
    assert (recorded.workflow, recorded.environment_fingerprint, recorded.seed) == (
        setup.ref,
        FINGERPRINT,
        7,
    )
    run_id = uuid4()
    asyncio.run(setup.executor.repeat(events, run_id=run_id))
    again = setup.events.read(run_id)
    assert decisions(again) == decisions(events)
    assert recorded_setup(again) == recorded
    with pytest.raises(ValueError, match="new run"):
        asyncio.run(setup.executor.repeat(events, run_id=events[0].run_id))
    assert setup.events.read(events[0].run_id) == events


def test_a_repetition_in_another_environment_is_refused() -> None:
    _, events = Setup(standard_workflows()["verification"]).run()
    other = Setup(standard_workflows()["verification"], fingerprint="sha256:" + "2" * 64)
    with pytest.raises(EnvironmentChangedError):
        asyncio.run(other.executor.repeat(events, run_id=uuid4()))
    with pytest.raises(ValueError, match="no workflow execution"):
        recorded_setup([])


def test_a_successful_run_ends_at_the_end_step() -> None:
    finished, _ = Setup(standard_workflows()["verification"], succeed).run()
    assert (finished.reason, finished.outcome, finished.step) == (
        StopReason.END_REACHED,
        Outcome.SUCCESS,
        "accepted",
    )


@pytest.mark.parametrize(
    ("handler", "reason", "visits"),
    [
        (always(StepResult.PARTIAL), StopReason.VISIT_LIMIT, 3),
        (always(StepResult.FAILED), StopReason.NO_TRANSITION, 1),
        (always(StepResult.PARTIAL, model_calls=5), StopReason.BUDGET_EXHAUSTED, 2),
        (always(StepResult.SUCCEEDED, model_calls=11), StopReason.BUDGET_EXHAUSTED, 1),
    ],
)
def test_a_run_stops_at_its_limits(handler: Handler, reason: StopReason, visits: int) -> None:
    finished, events = Setup(loop(), handler).run()
    assert (finished.reason, finished.outcome) == (reason, None)
    steps = [d for d in decisions(events) if isinstance(d, WorkflowStepFinished)]
    assert len(steps) == visits


def test_the_runtime_budget_stops_a_run() -> None:
    times = iter([NOW, NOW, NOW, *[NOW + timedelta(seconds=61)] * 20])
    setup = Setup(loop(), always(StepResult.PARTIAL), clock=lambda: next(times))
    finished, _ = setup.run()
    assert finished.reason is StopReason.BUDGET_EXHAUSTED


def test_a_failing_handler_is_recorded_and_raised() -> None:
    async def broken(context: StepContext[Any]) -> StepReport:
        raise RuntimeError("boom")

    setup = Setup(loop(), broken)
    run_id = uuid4()
    with pytest.raises(RuntimeError, match="boom"):
        asyncio.run(setup.executor.execute(setup.ref, run_id=run_id, seed=1, mode=MODE))
    last = decisions(setup.events.read(run_id))[-1]
    assert isinstance(last, WorkflowRunFinished) and last.reason is StopReason.ABORTED


def test_nothing_is_recorded_for_a_run_that_may_not_start() -> None:
    limited = loop(start={"input": "CONFIRMED_STATEMENT", "modes": ["ASSISTED_REDISCOVERY"]})
    setup = Setup(limited)
    run_id = uuid4()
    with pytest.raises(ValueError, match="may not start"):
        asyncio.run(setup.executor.execute(setup.ref, run_id=run_id, seed=1, mode=MODE))
    forged = WorkflowRef(name="w", version=1, content_hash=FINGERPRINT)
    with pytest.raises(LookupError):
        asyncio.run(setup.executor.execute(forged, run_id=run_id, seed=1, mode=MODE))
    strict = WorkflowExecutor(
        setup.workflows,
        setup.events.append,
        setup.handlers,
        environment_fingerprint=FINGERPRINT,
        tool_rights={},
    )
    with pytest.raises(InvalidWorkflowError):
        asyncio.run(strict.execute(setup.ref, run_id=run_id, seed=1, mode=MODE))
    assert setup.events.read(run_id) == []


def test_the_error_workflow_of_a_failure_code_goes_first() -> None:
    code, other = list(FailureCode)[:2]
    workflow = loop(
        transitions=[
            {"source": "work", "target": "no"},
            {"source": "work", "target": "work", "when": "FAILED", "failures": [code]},
        ]
    )
    assert next_step(workflow, "work", StepResult.FAILED, code) == "work"
    assert next_step(workflow, "work", StepResult.FAILED, other) == "no"
    assert next_step(workflow, "no", StepResult.FAILED, None) is None
