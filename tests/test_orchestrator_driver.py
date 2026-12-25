"""A driver gives the orchestrator tasks while the run executes (F-22.09)."""

import asyncio
from uuid import uuid4

import pytest

from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus
from mathlab.core.run import RunStatus, StopReason
from mathlab.orchestrator import (
    AgentContext,
    AgentStoppedError,
    AgentTask,
    AssignmentFailedError,
    Orchestrator,
)
from test_orchestrator import MemorySink, make_run


class Worker:
    version = "1"

    def __init__(self, *, crash: bool = False, block: bool = False) -> None:
        self.crash, self.block = crash, block

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        if self.crash:
            raise RuntimeError("boom")
        if self.block:
            await asyncio.Event().wait()
        return AgentResultMessage(
            task_id=task.task_id,
            agent=task.agent_id,
            status=AgentResultStatus.SUCCESS,
            method="work",
            verification={},
            evidence_ids=(),
            generated_lemmas=(),
            remaining_goals=0,
            recommended_next_action=None,
        )


def task(name: str = "t") -> AgentTask:
    return AgentTask(task_id=name, agent_id="worker")


def test_assigned_tasks_return_results_and_keep_the_run_open() -> None:
    sink = MemorySink()
    orchestrator = Orchestrator(make_run(), sink, {"worker": Worker()})
    results: list[str] = []

    async def drive() -> None:
        for name in ("first", "second"):
            await orchestrator.hold()
            results.append((await orchestrator.assign(task(name))).task_id)

    status = asyncio.run(orchestrator.execute([], driver=drive))

    assert status is RunStatus.COMPLETED
    assert results == ["first", "second"]
    assert sink.types().count("agent.result.reported") == 2
    assert sink.types()[-1] == "run.completed"


def test_stop_releases_a_waiting_driver() -> None:
    sink = MemorySink()
    orchestrator = Orchestrator(
        make_run(), sink, {"worker": Worker(block=True)}, control_timeout=0.1
    )
    seen: list[BaseException] = []

    async def drive() -> None:
        try:
            await orchestrator.assign(task())
        except AgentStoppedError as error:
            seen.append(error)
            raise

    async def main() -> RunStatus:
        running = asyncio.create_task(orchestrator.execute([], driver=drive))
        await asyncio.sleep(0.05)
        orchestrator.stop()
        return await running

    assert asyncio.run(main()) is RunStatus.CANCELLED
    assert len(seen) == 1


def test_crashed_agent_is_reported_to_the_driver() -> None:
    orchestrator = Orchestrator(make_run(), MemorySink(), {"worker": Worker(crash=True)})
    seen: list[BaseException] = []

    async def drive() -> None:
        with pytest.raises(AssignmentFailedError) as error:
            await orchestrator.assign(task())
        seen.append(error.value)

    assert asyncio.run(orchestrator.execute([], driver=drive)) is RunStatus.COMPLETED
    assert len(seen) == 1


def test_failing_driver_fails_the_run() -> None:
    sink = MemorySink()
    orchestrator = Orchestrator(make_run(), sink, {"worker": Worker()})

    async def drive() -> None:
        raise RuntimeError(f"bug {uuid4()}")

    assert asyncio.run(orchestrator.execute([], driver=drive)) is RunStatus.FAILED
    assert sink.events[-1].payload["stop_reason"] == StopReason.INTERNAL_ERROR.value


class Delegating(Worker):
    """Hands back one task to each of ``children``."""

    def __init__(self, *children: str) -> None:
        super().__init__()
        self._children = children

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        for child in self._children:
            ctx.hand_back(AgentTask(task_id=f"{task.task_id}-{child}", agent_id=child))
        return await super().run(task, ctx)


def test_tree_waits_for_handed_back_tasks_and_skips_failed_ones() -> None:
    agents = {
        "parent": Delegating("worker", "broken"),
        "worker": Worker(),
        "broken": Worker(crash=True),
    }
    orchestrator = Orchestrator(make_run(), MemorySink(), agents)
    seen: list[list[str]] = []

    async def drive() -> None:
        results = await orchestrator.assign_tree(AgentTask(task_id="p", agent_id="parent"))
        seen.append([result.task_id for result in results])

    assert asyncio.run(orchestrator.execute([], driver=drive)) is RunStatus.COMPLETED
    assert seen == [["p", "p-worker"]]
