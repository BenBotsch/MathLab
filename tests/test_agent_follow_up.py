"""Follow-up task and alternative model run through the Control API (F-20.06, UI §5.3, §10.1)."""

import asyncio
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from mathlab.access import LOCAL_PROFILE, HumanRole, Principal
from mathlab.api import create_app
from mathlab.api.control import CommandRequest, CommandService
from mathlab.core.event_types import AgentFollowUpRequested, AgentStarted, CommandRejected
from mathlab.orchestrator import AgentContext, AgentTask, FollowUpError, Orchestrator
from test_api_control import NOW, TRACE, FakeController, MemoryStore, body, make_run, post

ORIGIN_EXECUTION = UUID(int=7)


class Worker:
    """Records its inputs and keeps running until stopped."""

    def __init__(self, version: str) -> None:
        self.version = version
        self.inputs: list[dict[str, Any]] = []

    async def run(self, task: AgentTask, ctx: AgentContext) -> Any:
        self.inputs.append(dict(task.input))
        while True:
            await asyncio.sleep(0.01)
            await ctx.checkpoint()


def orchestrator(store: MemoryStore, prover: Worker, alt: Worker) -> Orchestrator:
    return Orchestrator(
        make_run(),
        store,
        {"prover": prover, "alt": alt},
        clock=lambda: NOW,
        control_timeout=1.0,
        investigators={"small_model": "alt"},
    )


def started(store: MemoryStore) -> list[AgentStarted]:
    return [
        AgentStarted.model_validate(e.payload, strict=False)
        for e in store.events
        if e.type == "agent.started"
    ]


def requests(store: MemoryStore) -> list[AgentFollowUpRequested]:
    return [
        AgentFollowUpRequested.model_validate(e.payload, strict=False)
        for e in store.events
        if e.type == "agent.follow_up.requested"
    ]


def test_alternative_model_run_is_linked_to_the_original_run() -> None:
    async def scenario() -> tuple[MemoryStore, list[Any], Worker]:
        store = MemoryStore()
        prover, alt = Worker("1.0"), Worker("2.0")
        orch = orchestrator(store, prover, alt)
        service = CommandService(store, {orch.run.id: orch.control}, clock=lambda: NOW)
        running = asyncio.create_task(
            orch.execute([AgentTask(task_id="t1", agent_id="prover", input={"goal": "x"})])
        )
        await asyncio.sleep(0.05)
        [origin] = started(store)
        before = [e.model_copy() for e in store.events]
        request = CommandRequest.model_validate(
            body(
                orch.run.id,
                "agent.follow_up",
                agent_id="prover",
                parameters={
                    "execution_id": str(origin.execution_id),
                    "model_profile": "small_model",
                    "reason": "compare models",
                },
            )
        )
        ack = await service.submit(orch.run.id, request, TRACE)
        assert not isinstance(ack, CommandRejected)
        await asyncio.sleep(0.05)
        orch.stop()
        await asyncio.wait_for(running, 2)
        return store, before, alt

    store, before, alt = asyncio.run(scenario())
    assert store.events[: len(before)] == before
    assert [e.type for e in store.audits()] == ["command.accepted"]
    origin, new = started(store)
    [requested] = requests(store)
    assert requested.origin_execution_id == origin.execution_id
    assert (requested.origin_agent_id, requested.origin_task_id) == ("prover", "t1")
    assert (requested.agent_id, requested.model_profile) == ("alt", "small_model")
    assert requested.instruction is None and requested.reason == "compare models"
    assert (new.agent_id, new.task_id, new.parent_task_id) == ("alt", requested.task_id, "t1")
    assert alt.inputs == [
        {
            "goal": "x",
            "follow_up_of": str(origin.execution_id),
            "instruction": None,
            "instruction_version": None,
            "model_profile": "small_model",
        }
    ]


def test_follow_up_tasks_carry_versioned_instructions() -> None:
    async def scenario() -> tuple[MemoryStore, Worker]:
        store = MemoryStore()
        prover = Worker("1.0")
        orch = orchestrator(store, prover, Worker("2.0"))
        running = asyncio.create_task(orch.execute([AgentTask(task_id="t1", agent_id="prover")]))
        await asyncio.sleep(0.03)
        origin = started(store)[0].execution_id
        orch.control.follow_up(origin, instruction="try induction on n")
        orch.control.follow_up(origin, instruction="use the lemma", model_profile="small_model")
        await asyncio.sleep(0.05)
        orch.stop()
        await asyncio.wait_for(running, 2)
        return store, prover

    store, prover = asyncio.run(scenario())
    first, second = requests(store)
    assert (first.agent_id, first.instruction, first.instruction_version) == (
        "prover",
        "try induction on n",
        1,
    )
    assert (second.agent_id, second.instruction_version) == ("alt", 2)
    assert prover.inputs[1]["instruction"] == "try induction on n"


def test_unknown_execution_profile_and_ended_run_are_refused() -> None:
    async def scenario() -> None:
        store = MemoryStore()
        orch = orchestrator(store, Worker("1.0"), Worker("2.0"))
        running = asyncio.create_task(orch.execute([AgentTask(task_id="t1", agent_id="prover")]))
        await asyncio.sleep(0.03)
        origin = started(store)[0].execution_id
        assert orch.control.execution_agent(origin) == "prover"
        with pytest.raises(FollowUpError, match="unknown agent execution"):
            orch.control.follow_up(uuid4(), instruction="x")
        with pytest.raises(FollowUpError, match="'cloud' has no agent"):
            orch.control.follow_up(origin, model_profile="cloud")
        with pytest.raises(FollowUpError, match="a strategy or a runtime"):
            orch.control.follow_up(origin)
        orch.stop()
        await asyncio.wait_for(running, 2)
        with pytest.raises(FollowUpError, match="run has ended"):
            orch.control.follow_up(origin, instruction="x")

    asyncio.run(scenario())


def client_for(
    controller: FakeController, principal: Principal | None = None
) -> tuple[TestClient, MemoryStore]:
    store = MemoryStore()
    service = CommandService(store, {controller.run.id: controller}, clock=lambda: NOW)
    return TestClient(
        create_app(command_service=service, principal=principal or LOCAL_PROFILE),
        raise_server_exceptions=False,
    ), store


def follow_up(run_id: UUID, **overrides: Any) -> dict[str, Any]:
    parameters = {"execution_id": str(ORIGIN_EXECUTION), "instruction": "retry"}
    return body(run_id, "agent.follow_up", agent_id="prover", parameters=parameters) | overrides


def test_the_command_reaches_the_run() -> None:
    controller = FakeController()
    controller.executions = {ORIGIN_EXECUTION: "prover"}
    client, _ = client_for(controller)
    response = post(client, controller.run.id, follow_up(controller.run.id))
    assert response.status_code == 200, response.text
    assert controller.calls == [
        f"follow_up:{ORIGIN_EXECUTION}:"
        "[('instruction', 'retry'), ('max_runtime_seconds', None), ('model_profile', None),"
        " ('reason', None), ('strategy', None)]"
    ]


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"agent_id": None}, "agent.follow_up needs agent_id and no branch_id or proof_node_id"),
        (
            {"branch_id": str(uuid4())},
            "agent.follow_up needs agent_id and no branch_id or proof_node_id",
        ),
        ({"parameters": {"instruction": "x"}}, "parameters.execution_id must be a UUID"),
        (
            {"parameters": {"execution_id": "nope", "instruction": "x"}},
            "parameters.execution_id must be a UUID",
        ),
        (
            {"parameters": {"execution_id": str(ORIGIN_EXECUTION), "instruction": " "}},
            "parameters.instruction must be a non-empty string",
        ),
        (
            {"parameters": {"execution_id": str(ORIGIN_EXECUTION)}},
            "agent.follow_up needs parameters.instruction, model_profile, strategy"
            " or max_runtime_seconds",
        ),
        (
            {"parameters": {"execution_id": str(ORIGIN_EXECUTION), "max_runtime_seconds": 0}},
            "parameters.max_runtime_seconds must be a positive number",
        ),
        (
            {"parameters": {"execution_id": str(ORIGIN_EXECUTION), "max_runtime_seconds": 1e9}},
            "max_runtime_seconds 1000000000.0 exceeds the quota of 3600",
        ),
    ],
)
def test_invalid_commands_are_rejected(overrides: dict[str, Any], reason: str) -> None:
    controller = FakeController()
    controller.executions = {ORIGIN_EXECUTION: "prover"}
    client, store = client_for(controller)
    response = post(client, controller.run.id, follow_up(controller.run.id, **overrides))
    assert response.status_code == 422, response.text
    [audit] = store.audits()
    assert CommandRejected.model_validate(audit.payload, strict=False).reason == reason
    assert controller.calls == []


def test_execution_of_another_agent_is_a_conflict() -> None:
    controller = FakeController()
    controller.executions = {ORIGIN_EXECUTION: "other"}
    client, _ = client_for(controller)
    response = post(client, controller.run.id, follow_up(controller.run.id))
    assert response.status_code == 409, response.text
    assert controller.calls == []


def test_viewer_may_not_send_follow_ups() -> None:
    controller = FakeController()
    controller.executions = {ORIGIN_EXECUTION: "prover"}
    viewer = Principal("viewer", HumanRole.OBSERVER)
    client, _ = client_for(controller, viewer)
    response = post(client, controller.run.id, follow_up(controller.run.id))
    assert response.status_code == 403, response.text


def test_new_attempt_with_strategy_and_runtime() -> None:
    async def scenario() -> tuple[MemoryStore, Worker]:
        store = MemoryStore()
        prover = Worker("1.0")
        orch = orchestrator(store, prover, Worker("2.0"))
        running = asyncio.create_task(
            orch.execute([AgentTask(task_id="t1", agent_id="prover", input={"goal": "x"})])
        )
        await asyncio.sleep(0.03)
        origin = started(store)[0].execution_id
        orch.control.follow_up(origin, strategy="induction", max_runtime_seconds=30)
        await asyncio.sleep(0.05)
        orch.stop()
        await asyncio.wait_for(running, 2)
        return store, prover

    store, prover = asyncio.run(scenario())
    [requested] = requests(store)
    assert (requested.strategy, requested.max_runtime_seconds) == ("induction", 30)
    assert requested.agent_id == "prover" and requested.instruction is None
    assert prover.inputs[1]["strategy"] == "induction"


def test_strategy_and_runtime_reach_the_run() -> None:
    controller = FakeController()
    controller.executions = {ORIGIN_EXECUTION: "prover"}
    client, _ = client_for(controller)
    parameters = {
        "execution_id": str(ORIGIN_EXECUTION),
        "strategy": "induction",
        "max_runtime_seconds": 30,
    }
    response = post(client, controller.run.id, follow_up(controller.run.id, parameters=parameters))
    assert response.status_code == 200, response.text
    assert controller.calls == [
        f"follow_up:{ORIGIN_EXECUTION}:"
        "[('instruction', None), ('max_runtime_seconds', 30), ('model_profile', None),"
        " ('reason', None), ('strategy', 'induction')]"
    ]
