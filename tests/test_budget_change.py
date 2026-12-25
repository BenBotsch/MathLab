"""Budget changes of a run through the Control API within quotas (F-20.02)."""

import asyncio
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from mathlab.access import BudgetQuota, HumanRole, Principal
from mathlab.api import create_app
from mathlab.api.control import CommandService
from mathlab.core.event_types import BudgetUpdated, CommandRejected
from mathlab.core.run import RunStatus
from mathlab.orchestrator import AgentTask, BudgetChangeError, Orchestrator
from test_api_control import NOW, FakeController, MemoryStore, Slow, body, make_run, post

QUOTA = BudgetQuota(max_model_calls=50, max_runtime_seconds=600)


def budget(run_id: UUID, limits: Any, **params: Any) -> dict[str, Any]:
    return body(run_id, "run.budget", parameters={"limits": limits} | params)


def client_for(
    controller: FakeController, principal: Principal | None = None
) -> tuple[TestClient, MemoryStore]:
    store = MemoryStore()
    service = CommandService(store, {controller.run.id: controller}, clock=lambda: NOW, quota=QUOTA)
    app = (
        create_app(command_service=service)
        if principal is None
        else create_app(command_service=service, principal=principal)
    )
    return TestClient(app, raise_server_exceptions=False), store


def rejection(store: MemoryStore) -> CommandRejected:
    [audit] = store.audits()
    assert audit.type == "command.rejected"
    return CommandRejected.model_validate(audit.payload, strict=False)


def test_change_within_the_quota_reaches_the_run() -> None:
    controller = FakeController()
    client, store = client_for(controller)
    limits = {"max_model_calls": 50, "max_runtime_seconds": 120}
    response = post(client, controller.run.id, budget(controller.run.id, limits, reason="more"))
    assert response.status_code == 200, response.text
    assert controller.calls == [f"budget:{limits}:more"]
    assert [e.type for e in store.audits()] == ["command.accepted"]


@pytest.mark.parametrize(
    ("limits", "reason"),
    [
        ({"max_model_calls": 51}, "max_model_calls 51 exceeds the quota of 50"),
        ({"max_runtime_seconds": 601}, "max_runtime_seconds 601 exceeds the quota of 600"),
        ({"max_tokens": 10}, "max_tokens has no quota and cannot be changed"),
    ],
)
def test_change_above_the_quota_is_rejected_with_its_reason(
    limits: dict[str, Any], reason: str
) -> None:
    controller = FakeController()
    client, store = client_for(controller)
    response = post(client, controller.run.id, budget(controller.run.id, limits))
    assert response.status_code == 422
    assert response.json()["error"] == "VALIDATION_ERROR"
    assert reason in response.json()["message"]
    assert reason in rejection(store).reason
    assert controller.calls == []


@pytest.mark.parametrize(
    "parameters",
    [
        {},
        {"limits": {}},
        {"limits": [1]},
        {"limits": {"max_model_calls": 1.5}},
        {"limits": {"max_model_calls": True}},
        {"limits": {"max_model_calls": -1}},
        {"limits": {"max_model_calls": 5}, "reason": 3},
    ],
)
def test_malformed_parameters_are_rejected(parameters: dict[str, Any]) -> None:
    controller = FakeController()
    client, store = client_for(controller)
    response = post(
        client, controller.run.id, body(controller.run.id, "run.budget", parameters=parameters)
    )
    assert response.status_code == 422
    assert rejection(store).error == "VALIDATION_ERROR"
    assert controller.calls == []


def test_observer_may_not_change_the_budget() -> None:
    controller = FakeController()
    client, store = client_for(controller, Principal(name="guest", role=HumanRole.OBSERVER))
    response = post(client, controller.run.id, budget(controller.run.id, {"max_model_calls": 5}))
    assert response.status_code == 403
    assert rejection(store).error == "FORBIDDEN"
    assert controller.calls == []


def test_a_finished_run_takes_no_budget_change() -> None:
    controller = FakeController(RunStatus.COMPLETED)
    client, store = client_for(controller)
    response = post(client, controller.run.id, budget(controller.run.id, {"max_model_calls": 5}))
    assert response.status_code == 409
    assert rejection(store).error == "CONFLICT"
    assert controller.calls == []


def _task() -> list[AgentTask]:
    return [AgentTask(task_id="t", agent_id="a", workflow_step=None)]


def test_orchestrator_records_new_limits_and_refuses_a_limit_below_usage() -> None:
    async def scenario() -> tuple[MemoryStore, Orchestrator]:
        store = MemoryStore()
        orch = Orchestrator(make_run(), store, {"a": Slow()}, clock=lambda: NOW)
        running = asyncio.create_task(orch.execute(_task()))
        await asyncio.sleep(0.05)
        orch.control.change_budget({"max_model_calls": 7}, "user")
        with pytest.raises(BudgetChangeError):
            orch.control.change_budget({"max_runtime_seconds": 0})
        with pytest.raises(BudgetChangeError):
            orch.control.change_budget({"agent": 1})
        orch.stop()
        await asyncio.wait_for(running, 2)
        with pytest.raises(BudgetChangeError):
            orch.control.change_budget({"max_model_calls": 8})
        return store, orch

    store, orch = asyncio.run(scenario())
    changes = [
        BudgetUpdated.model_validate(e.payload, strict=False)
        for e in store.events
        if e.type == "budget.updated" and e.payload.get("limits")
    ]
    assert [(c.limits, c.reason) for c in changes] == [({"max_model_calls": 7}, "user")]
    assert orch.run.budget.max_model_calls == 7


def test_raised_runtime_moves_the_deadline_of_the_run() -> None:
    async def scenario() -> tuple[RunStatus, float]:
        run = make_run()
        run = run.model_copy(
            update={"budget": run.budget.model_copy(update={"max_runtime_seconds": 1})}
        )
        orch = Orchestrator(run, MemoryStore(), {"a": Slow()}, clock=lambda: NOW)
        loop = asyncio.get_running_loop()
        start = loop.time()
        running = asyncio.create_task(orch.execute(_task()))
        await asyncio.sleep(0.1)
        orch.control.change_budget({"max_runtime_seconds": 2})
        status = await asyncio.wait_for(running, 5)
        return status, loop.time() - start

    status, elapsed = asyncio.run(scenario())
    assert status is not RunStatus.CANCELLED
    assert elapsed >= 1.8
