"""Parallel candidates of the search agent in a run (F-08.16)."""

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import UUID

from mathlab.api.control import CommandRequest
from mathlab.api.runs import StartRunRequest
from mathlab.core.contracts import EngineInfo, RequestContext
from mathlab.model_adapter import FakeModelAdapter, ModelCall, ModelRequest
from mathlab.search.parallel_candidates import ParallelConfig
from mathlab.testing.untrusted import inside_data, outside_data
from test_api_runs import ODD_SUM, REPLIES, StoreWithRunIds, system

GOOD = REPLIES[ODD_SUM][-1]
BAD = "by sorry"
TRACE = UUID(int=9)


class PerCall:
    """Model whose ``n``-th call (from 1) answers ``reply(n)`` after ``wait(n)``."""

    def __init__(
        self, reply: Callable[[int], str], wait: Callable[[int], asyncio.Event | None]
    ) -> None:
        self._reply, self._wait = reply, wait
        self.calls = 0
        self.prompts: list[str] = []

    @property
    def info(self) -> EngineInfo:
        return FakeModelAdapter([]).info

    async def complete(self, request: ModelRequest, ctx: RequestContext) -> ModelCall:
        self.calls += 1
        n = self.calls
        self.prompts.append(request.prompt)
        gate = self._wait(n)
        if gate is not None:
            await gate.wait()
        return await FakeModelAdapter([self._reply(n)]).complete(request, ctx)


def proposed(store: StoreWithRunIds) -> list[str]:
    return [str(e.payload["tactic"]) for e in store.events if e.type == "proof.step.proposed"]


def types(store: StoreWithRunIds) -> list[str]:
    return [e.type for e in store.events]


def test_first_accepted_candidate_ends_the_round(tmp_path: Path) -> None:
    never = asyncio.Event()
    model = PerCall(lambda n: GOOD if n == 1 else BAD, lambda n: None if n == 1 else never)

    async def scenario() -> StoreWithRunIds:
        store, _, runs, _, _ = system(
            tmp_path, model=lambda task: model, parallel=ParallelConfig(width=3)
        )
        run_id = (await runs.start(StartRunRequest(golden_task_id=ODD_SUM, model_calls=3))).run_id
        await asyncio.wait_for(runs.wait(run_id), 2)
        return store

    store = asyncio.run(scenario())
    # Three candidates started at once; the two waiting ones were cancelled by the stop rule.
    assert model.calls == 3
    assert proposed(store) == [GOOD]
    assert "proof.step.rejected" not in types(store)
    assert "proof.step.verified" in types(store)
    assert store.events[-1].payload["final_status"] == "COMPLETED"


def test_rejections_of_a_round_feed_the_next_round(tmp_path: Path) -> None:
    model = PerCall(lambda n: BAD if n <= 2 else GOOD, lambda n: None)

    async def scenario() -> StoreWithRunIds:
        store, _, runs, _, _ = system(
            tmp_path, model=lambda task: model, parallel=ParallelConfig(width=2, beam_width=1)
        )
        run_id = (await runs.start(StartRunRequest(golden_task_id=ODD_SUM, model_calls=4))).run_id
        await asyncio.wait_for(runs.wait(run_id), 2)
        return store

    store = asyncio.run(scenario())
    assert proposed(store)[:2] == [BAD, BAD] and GOOD in proposed(store)[2:]
    assert types(store).count("proof.step.rejected") == 2
    assert all("linarith failed" not in p for p in model.prompts[:2])
    assert all("linarith failed" in p for p in model.prompts[2:])
    # The checker output is marked as data, not left among the instructions (F-24.05).
    assert all("linarith failed" in inside_data(p) for p in model.prompts[2:])
    assert all("linarith failed" not in outside_data(p) for p in model.prompts[2:])
    assert "proof.step.verified" in types(store)


def test_width_and_proposals_cap_the_candidates(tmp_path: Path) -> None:
    model = PerCall(lambda n: BAD, lambda n: None)

    async def scenario() -> StoreWithRunIds:
        store, _, runs, _, _ = system(
            tmp_path, model=lambda task: model, parallel=ParallelConfig(width=4)
        )
        run_id = (await runs.start(StartRunRequest(golden_task_id=ODD_SUM, model_calls=3))).run_id
        await asyncio.wait_for(runs.wait(run_id), 2)
        return store

    store = asyncio.run(scenario())
    assert model.calls == 3 and proposed(store) == [BAD] * 3
    assert "proof.step.verified" not in types(store)


def command(run_id: UUID, cid: str, type_: str, version: int) -> CommandRequest:
    return CommandRequest(
        command_id=cid,
        type=type_,
        run_id=run_id,
        requested_by="user",
        expected_state_version=version,
    )


def test_pause_during_a_round_keeps_written_candidates(tmp_path: Path) -> None:
    """Two candidates are checked, the third is in its model call when the run pauses."""
    gate = asyncio.Event()
    model = PerCall(lambda n: BAD if n <= 2 else GOOD, lambda n: gate if n >= 3 else None)

    async def scenario() -> tuple[StoreWithRunIds, Any]:
        store, _, runs, commands, _ = system(
            tmp_path,
            model=lambda task: model,
            control_timeout=0.05,
            parallel=ParallelConfig(width=3),
        )
        run_id = (await runs.start(StartRunRequest(golden_task_id=ODD_SUM, model_calls=3))).run_id
        async with asyncio.timeout(2):
            while types(store).count("proof.step.rejected") < 2 or model.calls < 3:
                await asyncio.sleep(0.01)
        paused = await commands.submit(run_id, command(run_id, "p", "run.pause", 0), TRACE)
        resumed = await commands.submit(
            run_id, command(run_id, "r", "run.resume", paused.state_version), TRACE
        )
        gate.set()
        await asyncio.wait_for(runs.wait(run_id), 2)
        return store, resumed

    store, resumed = asyncio.run(scenario())
    assert resumed.run_status.value == "RUNNING"
    seen = types(store)
    assert seen.index("run.paused") < seen.index("run.resumed")
    # The cancelled third candidate is asked again; the checked ones are neither proposed nor
    # rejected a second time.
    assert model.calls == 4
    assert proposed(store) == [BAD, BAD, GOOD]
    assert seen.count("proof.step.rejected") == 2
    assert "proof.step.verified" in seen
    assert store.events[-1].payload["final_status"] == "COMPLETED"
