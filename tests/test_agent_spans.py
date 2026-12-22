"""Spans of agent tasks: queue time and one child span per attempt (F-23.06)."""

import asyncio
from collections.abc import Iterator

import pytest
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from mathlab.core.run import RunStatus
from mathlab.core.tracing import add_span_exporter
from test_agent_card_events import ModelAgent
from test_orchestrator import MemorySink, Scripted, orchestrator, task


@pytest.fixture(autouse=True)
def spans() -> Iterator[InMemorySpanExporter]:
    exporter = InMemorySpanExporter()
    stop = add_span_exporter(exporter, batch=False)
    yield exporter
    stop()


def named(spans: InMemorySpanExporter, name: str) -> list[ReadableSpan]:
    return [s for s in spans.get_finished_spans() if s.name == name]


def attributes(span: ReadableSpan) -> dict[str, object]:
    return dict(span.attributes or {})


def test_a_task_is_a_span_with_one_child_span_for_its_attempt(
    spans: InMemorySpanExporter,
) -> None:
    orch = orchestrator(MemorySink(), {"a": Scripted()})

    assert asyncio.run(orch.execute([task("a", "t1")])) is RunStatus.COMPLETED

    [parent] = named(spans, "agent.task")
    [attempt] = named(spans, "agent.attempt")
    assert attempt.parent is not None
    assert attempt.parent.span_id == parent.context.span_id
    assert attempt.context.trace_id == parent.context.trace_id
    assert attributes(parent)["agent_id"] == "a"
    assert attributes(parent)["task_id"] == "t1"
    assert attributes(parent)["attempts"] == 1
    assert attributes(parent)["outcome"] == "finished"
    assert attributes(parent)["run_id"] == str(orch.run.id)
    assert attributes(attempt)["attempt"] == 1
    assert attributes(attempt)["outcome"] == "finished"
    assert attributes(attempt)["queue_seconds"] >= 0  # type: ignore[operator]
    assert attributes(parent)["mathlab.trace_id"] == str(orch.trace_id)


def test_a_repeated_task_shows_queue_time_and_a_child_span_per_attempt(
    spans: InMemorySpanExporter,
) -> None:
    stubborn = Scripted(steps=1, delay=0.3, cooperative=False)
    orch = orchestrator(MemorySink(), {"s": stubborn}, control_timeout=0.05)

    async def scenario() -> RunStatus:
        running = asyncio.create_task(orch.execute([task("s", "t1")]))
        await asyncio.sleep(0.01)
        await orch.control.pause()
        await asyncio.sleep(0.1)  # the requeued task waits while the run is paused
        await orch.control.resume()
        return await running

    assert asyncio.run(scenario()) is RunStatus.COMPLETED

    [parent] = named(spans, "agent.task")
    first, second = sorted(named(spans, "agent.attempt"), key=lambda s: s.start_time or 0)
    assert [attributes(first)["attempt"], attributes(second)["attempt"]] == [1, 2]
    assert attributes(first)["outcome"] == "requeued"
    assert attributes(second)["outcome"] == "finished"
    for attempt in (first, second):
        assert attempt.parent is not None
        assert attempt.parent.span_id == parent.context.span_id
    assert attributes(second)["queue_seconds"] >= 0.09  # type: ignore[operator]
    assert attributes(parent)["attempts"] == 2
    assert attributes(parent)["queue_seconds"] >= 0.09  # type: ignore[operator]
    assert attributes(parent)["outcome"] == "finished"


def test_a_crashed_agent_marks_its_task_and_attempt_as_failed(
    spans: InMemorySpanExporter,
) -> None:
    orch = orchestrator(MemorySink(), {"a": Scripted(crash=True)})

    asyncio.run(orch.execute([task("a", "t1")]))

    [parent] = named(spans, "agent.task")
    [attempt] = named(spans, "agent.attempt")
    for finished in (parent, attempt):
        assert finished.status.status_code is StatusCode.ERROR
        assert attributes(finished)["error.type"] == "RuntimeError"
        assert attributes(finished)["outcome"] == "failed"


def test_a_stopped_task_ends_its_span_as_cancelled(spans: InMemorySpanExporter) -> None:
    orch = orchestrator(MemorySink(), {"a": Scripted(steps=1000, delay=0.01)})

    async def scenario() -> RunStatus:
        running = asyncio.create_task(orch.execute([task("a", "t1")]))
        await asyncio.sleep(0.05)
        orch.stop()
        return await running

    assert asyncio.run(scenario()) is RunStatus.CANCELLED

    [parent] = named(spans, "agent.task")
    [attempt] = named(spans, "agent.attempt")
    assert attributes(parent)["outcome"] == "cancelled"
    assert attributes(attempt)["outcome"] == "cancelled"


def test_a_tool_call_of_an_agent_is_a_child_span_of_its_attempt(
    spans: InMemorySpanExporter,
) -> None:
    orch = orchestrator(MemorySink(), {"m": ModelAgent()})

    asyncio.run(orch.execute([task("m", "t1")]))

    [attempt] = named(spans, "agent.attempt")
    [tool] = named(spans, "tool.model.complete")
    assert tool.parent is not None
    assert tool.parent.span_id == attempt.context.span_id
