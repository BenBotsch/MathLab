"""Branch priority through the Control API (F-20.13, UI §10.1)."""

import asyncio
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from mathlab.access import HumanRole, Principal
from mathlab.api import create_app
from mathlab.api.control import CommandRequest, CommandService
from mathlab.api.errors import ApiError, ErrorType
from mathlab.core.event_types import BranchPrioritized, CommandRejected
from mathlab.core.run import BranchPriority
from mathlab.orchestrator import AgentTask, BranchPriorityError, Orchestrator
from mathlab.search_budget import SearchBudgetController, SearchLimits, Usage
from test_api_control import NOW, TRACE, FakeController, MemoryStore, Slow, body, make_run, post

A, B, UNKNOWN = UUID(int=1), UUID(int=2), UUID(int=9)


def search() -> SearchBudgetController:
    controller = SearchBudgetController(SearchLimits(max_iterations=100, branch_iterations=10))
    controller.charge(A, Usage(iterations=1))
    controller.charge(B, Usage(iterations=1))
    return controller


def request(run_id: UUID, cid: str, version: int, branch: UUID, **params: Any) -> CommandRequest:
    return CommandRequest.model_validate(
        body(
            run_id,
            "branch.prioritize",
            command_id=cid,
            expected_state_version=version,
            branch_id=str(branch),
            parameters=params,
        )
    )


def test_accepted_command_writes_old_and_new_budget_and_refusals_give_reasons() -> None:
    async def scenario() -> tuple[MemoryStore, list[str]]:
        store = MemoryStore()
        orch = Orchestrator(
            make_run(), store, {"a": Slow()}, clock=lambda: NOW, search_budget=search()
        )
        run_id = orch.run.id
        service = CommandService(store, {run_id: orch}, clock=lambda: NOW)
        running = asyncio.create_task(orch.execute([AgentTask(task_id="t", agent_id="a")]))
        await asyncio.sleep(0.02)
        ack = await service.submit(
            run_id, request(run_id, "c1", 0, A, priority="HIGH", reason="promising"), TRACE
        )
        reasons = []
        for cid, branch, priority in (("c2", A, "HIGH"), ("c3", UNKNOWN, "LOW")):
            with pytest.raises(ApiError) as refused:
                await service.submit(
                    run_id,
                    request(run_id, cid, ack.state_version, branch, priority=priority),
                    TRACE,
                )
            assert refused.value.error is ErrorType.CONFLICT
            reasons.append(str(refused.value.message))
        orch.stop()
        await asyncio.wait_for(running, 2)
        return store, reasons

    store, reasons = asyncio.run(scenario())
    [event] = [e for e in store.events if e.type == "branch.prioritized"]
    payload = BranchPrioritized.model_validate(event.payload, strict=False)
    assert {a.branch_id: a.iterations for a in payload.old_budget} == {A: 10, B: 10}
    assert {a.branch_id: a.iterations for a in payload.new_budget} == {A: 13, B: 6}
    assert (payload.new_priority, payload.reason) == (BranchPriority.HIGH, "promising")
    assert [e.type for e in store.audits()] == [
        "command.accepted",
        "command.rejected",
        "command.rejected",
    ]
    assert reasons == [
        f"branch {A} already has priority HIGH",
        f"branch {UNKNOWN} is unknown to the proof search",
    ]


def test_run_without_proof_search_refuses() -> None:
    async def scenario() -> None:
        orch = Orchestrator(make_run(), MemoryStore(), {"a": Slow()}, clock=lambda: NOW)
        running = asyncio.create_task(orch.execute([AgentTask(task_id="t", agent_id="a")]))
        await asyncio.sleep(0.02)
        with pytest.raises(BranchPriorityError, match="run has no proof search"):
            orch.prioritize(A, BranchPriority.LOW)
        orch.stop()
        await asyncio.wait_for(running, 2)

    asyncio.run(scenario())


def client_for(
    controller: FakeController, principal: Principal | None = None
) -> tuple[TestClient, MemoryStore]:
    store = MemoryStore()
    service = CommandService(store, {controller.run.id: controller}, clock=lambda: NOW)
    extra = {} if principal is None else {"principal": principal}
    app = create_app(command_service=service, **extra)
    return TestClient(app, raise_server_exceptions=False), store


def prioritize(run_id: UUID, **overrides: Any) -> dict[str, Any]:
    payload = body(run_id, "branch.prioritize", branch_id=str(A), parameters={"priority": "LOW"})
    return payload | overrides


def rejection(store: MemoryStore) -> CommandRejected:
    [audit] = store.audits()
    assert audit.type == "command.rejected"
    return CommandRejected.model_validate(audit.payload, strict=False)


def test_the_command_reaches_the_run() -> None:
    controller = FakeController()
    client, _ = client_for(controller)
    response = post(client, controller.run.id, prioritize(controller.run.id))
    assert response.status_code == 200, response.text
    assert controller.calls == [f"prioritize:{A}:LOW:None"]


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        (
            {"branch_id": None},
            "branch.prioritize needs branch_id and no agent_id or proof_node_id",
        ),
        (
            {"proof_node_id": str(B)},
            "branch.prioritize needs branch_id and no agent_id or proof_node_id",
        ),
        ({"parameters": {"priority": "URGENT"}}, "parameters.priority must be LOW, NORMAL or HIGH"),
        ({"parameters": {}}, "parameters.priority must be LOW, NORMAL or HIGH"),
        (
            {"parameters": {"priority": "HIGH", "reason": ""}},
            "parameters.reason must be a non-empty string",
        ),
    ],
)
def test_malformed_commands_are_rejected(overrides: dict[str, Any], reason: str) -> None:
    controller = FakeController()
    client, store = client_for(controller)
    response = post(client, controller.run.id, prioritize(controller.run.id, **overrides))
    assert response.status_code == 422, response.text
    assert rejection(store).reason == reason
    assert controller.calls == []


def test_observer_may_not_prioritize() -> None:
    controller = FakeController()
    client, store = client_for(controller, Principal("viewer", HumanRole.OBSERVER))
    response = post(client, controller.run.id, prioritize(controller.run.id))
    assert response.status_code == 403
    assert rejection(store).error == "FORBIDDEN"
