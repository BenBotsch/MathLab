"""Proof search in a run started over ``POST /runs`` (ADR-0009; F-20.14).

The run's search agent shares its budget controller with the orchestrator, so
``branch.prioritize`` and ``branch.investigate`` act on the running search.
"""

import asyncio
from pathlib import Path
from typing import Any
from uuid import UUID

from mathlab.api.control import CommandRequest
from mathlab.api.runs import StartRunRequest
from mathlab.core.event_types import BranchPrioritized, ProofBranchCreated
from test_api_runs import ODD_SUM, REPLIES, SecondCallWaits, system

TRACE = UUID(int=9)


def command(run_id: UUID, cid: str, type_: str, version: int, **fields: Any) -> CommandRequest:
    return CommandRequest.model_validate(
        {
            "command_id": cid,
            "type": type_,
            "run_id": str(run_id),
            "requested_by": "user",
            "expected_state_version": version,
            "parameters": {},
        }
        | fields
    )


async def until(condition: Any, seconds: float = 2.0) -> None:
    async with asyncio.timeout(seconds):
        while not condition():
            await asyncio.sleep(0.01)


def test_prioritize_and_investigate_act_on_a_started_run(tmp_path: Path) -> None:
    async def scenario() -> tuple[Any, UUID, int, UUID]:
        gate = asyncio.Event()
        # The first proof fails, so the root branch has been charged; the retry waits.
        model = SecondCallWaits(["by sorry", REPLIES[ODD_SUM][-1]], gate)
        store, _, runs, commands, _ = system(tmp_path, model=lambda task: model)
        run_id = (await runs.start(StartRunRequest(golden_task_id=ODD_SUM))).run_id
        await until(lambda: any(e.type == "proof.step.rejected" for e in store.events))
        [root] = [e.proof_node_id for e in store.events if e.type == "proof.goal.created"]
        assert root is not None
        ack = await commands.submit(
            run_id,
            command(
                run_id,
                "p",
                "branch.prioritize",
                0,
                branch_id=str(root),
                parameters={"priority": "HIGH", "reason": "promising"},
            ),
            TRACE,
        )
        investigated = await commands.submit(
            run_id,
            command(
                run_id,
                "i",
                "branch.investigate",
                ack.state_version,
                branch_id=str(root),
                parameters={
                    "strategy": "complete-proof",
                    "max_runtime_seconds": 30,
                    "model_profile": "default",
                },
            ),
            TRACE,
        )
        gate.set()
        await asyncio.wait_for(runs.wait(run_id), 5)
        [requested] = [e for e in store.events if e.type == "branch.investigation.requested"]
        return store, root, investigated.state_version, UUID(str(requested.payload["branch_id"]))

    store, root, _, branch = asyncio.run(scenario())
    run_events = [e for e in store.events if e.type != "command.accepted"]
    [prioritized] = [e for e in run_events if e.type == "branch.prioritized"]
    payload = BranchPrioritized.model_validate(prioritized.payload, strict=False)
    assert (payload.branch_id, payload.new_priority.value) == (root, "HIGH")
    [created] = [e for e in run_events if e.type == "proof.branch.created"]
    assert ProofBranchCreated.model_validate(created.payload, strict=False).branch_id == branch
    goals = {e.proof_node_id for e in run_events if e.type == "proof.goal.created"}
    assert goals == {root, branch}
    assert [e.type for e in store.audits()] == ["command.accepted", "command.accepted"]
