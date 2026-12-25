"""Stopping a single agent execution through the Control API (F-18.06, UI §10.1)."""

import asyncio
from typing import Any
from uuid import UUID, uuid4

import pytest

from mathlab.access import HumanRole, Principal
from mathlab.api.control import CommandRequest, CommandService
from mathlab.core.event_types import AgentStatusChanged, CommandRejected
from mathlab.orchestrator import AgentStopError, AgentTask, Orchestrator
from test_agent_follow_up import ORIGIN_EXECUTION, Worker, client_for, started
from test_api_control import NOW, TRACE, FakeController, MemoryStore, body, make_run, post


def stop(run_id: UUID, **overrides: Any) -> dict[str, Any]:
    parameters = {"execution_id": str(ORIGIN_EXECUTION), "confirm": True, "reason": "loops"}
    return body(run_id, "agent.stop", agent_id="prover", parameters=parameters) | overrides


def test_stop_cancels_only_that_execution() -> None:
    async def scenario() -> tuple[MemoryStore, Orchestrator, UUID]:
        store = MemoryStore()
        orch = Orchestrator(
            make_run(),
            store,
            {"prover": Worker("1.0"), "alt": Worker("2.0")},
            clock=lambda: NOW,
            control_timeout=1.0,
        )
        service = CommandService(store, {orch.run.id: orch.control}, clock=lambda: NOW)
        running = asyncio.create_task(
            orch.execute(
                [
                    AgentTask(task_id="t1", agent_id="prover"),
                    AgentTask(task_id="t2", agent_id="alt"),
                ]
            )
        )
        await asyncio.sleep(0.05)
        target = next(s.execution_id for s in started(store) if s.agent_id == "prover")
        request = CommandRequest.model_validate(
            body(
                orch.run.id,
                "agent.stop",
                agent_id="prover",
                parameters={"execution_id": str(target), "confirm": True, "reason": "loops"},
            )
        )
        ack = await service.submit(orch.run.id, request, TRACE)
        assert not isinstance(ack, CommandRejected)
        await asyncio.sleep(0.05)
        assert orch.run.status.name == "RUNNING"
        with pytest.raises(AgentStopError, match="not active"):
            orch.control.stop_agent(target)
        orch.stop()
        await asyncio.wait_for(running, 2)
        with pytest.raises(AgentStopError, match="run has ended"):
            orch.control.stop_agent(target)
        return store, orch, target

    store, _, target = asyncio.run(scenario())
    changes = [
        AgentStatusChanged.model_validate(e.payload, strict=False)
        for e in store.events
        if e.type == "agent.status.changed"
    ]
    mine = [c for c in changes if c.execution_id == target]
    assert mine[-1].status.name == "CANCELLED"
    assert mine[-1].reason == "stopped by a person: loops"
    others = [c for c in changes if c.execution_id != target]
    assert all(c.reason != "stopped by a person: loops" for c in others)


def test_the_command_reaches_the_run() -> None:
    controller = FakeController()
    controller.executions = {ORIGIN_EXECUTION: "prover"}
    client, _ = client_for(controller)
    response = post(client, controller.run.id, stop(controller.run.id))
    assert response.status_code == 200, response.text
    assert controller.calls == [f"stop_agent:{ORIGIN_EXECUTION}:loops"]


@pytest.mark.parametrize(
    ("overrides", "status", "reason"),
    [
        ({"agent_id": None}, 422, "agent.stop needs agent_id and no branch_id or proof_node_id"),
        (
            {"parameters": {"execution_id": str(ORIGIN_EXECUTION)}},
            422,
            "agent.stop needs parameters.confirm",
        ),
        ({"parameters": {"confirm": True}}, 422, "parameters.execution_id must be a UUID"),
        (
            {"parameters": {"execution_id": str(uuid4()), "confirm": True}},
            409,
            None,
        ),
    ],
)
def test_invalid_stops_are_rejected(
    overrides: dict[str, Any], status: int, reason: str | None
) -> None:
    controller = FakeController()
    controller.executions = {ORIGIN_EXECUTION: "prover"}
    client, store = client_for(controller)
    response = post(client, controller.run.id, stop(controller.run.id, **overrides))
    assert response.status_code == status, response.text
    [audit] = store.audits()
    if reason is not None:
        assert CommandRejected.model_validate(audit.payload, strict=False).reason == reason
    assert controller.calls == []


def test_viewer_may_not_stop_agents() -> None:
    controller = FakeController()
    controller.executions = {ORIGIN_EXECUTION: "prover"}
    client, _ = client_for(controller, Principal("viewer", HumanRole.OBSERVER))
    response = post(client, controller.run.id, stop(controller.run.id))
    assert response.status_code == 403, response.text
    assert controller.calls == []
