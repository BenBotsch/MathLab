"""Escalation to a person that blocks only the affected branch (F-20.11, ARCH §21, UI §10)."""

import asyncio
import random
from collections.abc import Sequence
from typing import Any
from uuid import UUID

import pytest

from mathlab.access import HumanRole, Principal
from mathlab.api.control import HINT_MAX_BYTES, CommandRequest, CommandService
from mathlab.api.errors import ApiError, ErrorType
from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus
from mathlab.core.event_types import (
    CommandRejected,
    HumanEscalationRequested,
    HumanEscalationResolved,
)
from mathlab.core.run import Run, RunStatus
from mathlab.orchestrator import Agent, AgentContext, AgentTask, EscalationError, Orchestrator
from mathlab.search.proof_state import ActionKind
from mathlab.search.search_checkpoint import OpenGoal, Outcome, SearchSession
from mathlab.search.search_strategies import Strategy
from mathlab.search_budget import SearchLimits
from test_agent_follow_up import client_for
from test_api_control import NOW, TRACE, FakeController, MemoryStore, body, make_run, post
from test_search_checkpoint import Log

NODE = UUID(int=4)
ESCALATION = UUID(int=7)


class Formalizer:
    """Escalates an ambiguous reading, then waits until a person answers."""

    version = "1.0"

    def __init__(self) -> None:
        self.ids: list[UUID] = []
        self.blocked: list[bool] = []

    async def run(self, task: AgentTask, ctx: AgentContext) -> Any:
        self.ids.append(ctx.escalate(NODE, "AMBIGUOUS_FORMALIZATION", "Nat or Int?"))
        self.blocked.append(ctx.blocked(NODE))
        await ctx.wait_for_resolution()
        self.blocked.append(ctx.blocked(NODE))
        while True:
            await asyncio.sleep(0.01)
            await ctx.checkpoint()


def payloads(store: MemoryStore, type_: str) -> list[Any]:
    return [e for e in store.events if e.type == type_]


def test_escalation_is_an_event_with_reason_and_node_and_a_person_resolves_it() -> None:
    async def scenario() -> tuple[MemoryStore, Formalizer, Any]:
        store = MemoryStore()
        agent = Formalizer()
        orch = Orchestrator(
            make_run(), store, {"formalizer": agent}, clock=lambda: NOW, control_timeout=1.0
        )
        service = CommandService(store, {orch.run.id: orch.control}, clock=lambda: NOW)
        running = asyncio.create_task(
            orch.execute([AgentTask(task_id="t1", agent_id="formalizer", input={})])
        )
        await asyncio.sleep(0.05)
        [escalation_id] = agent.ids
        request = CommandRequest.model_validate(
            body(
                orch.run.id,
                "escalation.resolve",
                parameters={"escalation_id": str(escalation_id), "resolution": "Int"},
            )
        )
        ack = await service.submit(orch.run.id, request, TRACE)
        await asyncio.sleep(0.05)
        with pytest.raises(EscalationError, match="not open"):
            orch.control.resolve_escalation(escalation_id, "again")
        orch.stop()
        await asyncio.wait_for(running, 2)
        with pytest.raises(EscalationError, match="run has ended"):
            orch.control.resolve_escalation(escalation_id, "late")
        return store, agent, ack

    store, agent, ack = asyncio.run(scenario())
    assert not isinstance(ack, CommandRejected)
    [requested] = payloads(store, "human.escalation.requested")
    payload = HumanEscalationRequested.model_validate(requested.payload, strict=False)
    assert requested.proof_node_id == payload.proof_node_id == NODE
    assert payload.reason_code == "AMBIGUOUS_FORMALIZATION"
    assert payload.reason == "Nat or Int?" and payload.agent_id == "formalizer"
    [resolved] = payloads(store, "human.escalation.resolved")
    answer = HumanEscalationResolved.model_validate(resolved.payload, strict=False)
    assert (answer.escalation_id, answer.proof_node_id, answer.resolution) == (
        agent.ids[0],
        NODE,
        "Int",
    )
    assert agent.blocked == [True, False]


def test_an_agent_cannot_write_escalation_events_itself() -> None:
    class Forger:
        version = "1.0"

        async def run(self, task: AgentTask, ctx: AgentContext) -> Any:
            ctx.emit(
                "human.escalation.resolved",
                HumanEscalationResolved(
                    escalation_id=ESCALATION, proof_node_id=NODE, resolution="x"
                ),
            )

    async def scenario() -> MemoryStore:
        store = MemoryStore()
        orch = Orchestrator(make_run(), store, {"forger": Forger()}, clock=lambda: NOW)
        await orch.execute([AgentTask(task_id="t1", agent_id="forger", input={})])
        return store

    store = asyncio.run(scenario())
    assert payloads(store, "human.escalation.resolved") == []


def splitter(goal: str, rng: random.Random) -> Sequence[Outcome]:
    """Splits the root into two branches and each branch into two leaves."""
    if goal.count(".") >= 2:
        return []
    return [
        Outcome(
            action_kind=ActionKind.CASE_SPLIT, action="split", subgoals=(f"{goal}.a", f"{goal}.b")
        )
    ]


def test_search_skips_only_the_escalated_branch() -> None:
    session = SearchSession.start(
        "g",
        seed=1,
        limits=SearchLimits(max_iterations=100),
        expander=splitter,
        emit=Log(),
        strategy=Strategy.BREADTH_FIRST,
    )
    session.step()  # root -> g.a, g.b
    a, _ = sorted(session.frontier, key=lambda g: g.goal)
    blocked = {a.node_id}
    taken: list[OpenGoal] = []
    while (goal := session.take(blocked.__contains__)) is not None:
        taken.append(goal)
        session.apply(goal, splitter(goal.goal, random.Random()))
    # g.b and its leaves were searched; g.a waits with nothing below it expanded.
    assert [g.goal for g in taken] == ["g.b", "g.b.a", "g.b.b"]
    assert [g.goal for g in session.frontier] == ["g.a"]
    blocked.clear()
    assert session.take(blocked.__contains__) == a


def test_goals_below_an_escalated_node_are_blocked_too() -> None:
    child = OpenGoal(node_id=UUID(int=9), goal="g.a.b", ancestors=(UUID(int=1), NODE))
    assert child.within({NODE}.__contains__)
    assert not child.within({UUID(int=2)}.__contains__)
    # Checkpoints from before F-20.11 have no ancestors and still load.
    assert OpenGoal.model_validate({"node_id": str(NODE), "goal": "g"}).ancestors == ()


def resolve(run_id: UUID, **overrides: Any) -> dict[str, Any]:
    return (
        body(
            run_id,
            "escalation.resolve",
            parameters={"escalation_id": str(ESCALATION), "resolution": "Int"},
        )
        | overrides
    )


def test_the_command_reaches_the_run() -> None:
    controller = FakeController()
    client, _ = client_for(controller)
    response = post(client, controller.run.id, resolve(controller.run.id))
    assert response.status_code == 200, response.text
    assert controller.calls == [f"resolve_escalation:{ESCALATION}:Int"]


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"parameters": {"resolution": "Int"}}, "parameters.escalation_id must be a UUID"),
        (
            {"parameters": {"escalation_id": str(ESCALATION)}},
            "parameters.resolution must be a non-empty string",
        ),
        (
            {"parameters": {"escalation_id": str(ESCALATION), "resolution": " "}},
            "parameters.resolution must be a non-empty string",
        ),
        (
            {
                "parameters": {
                    "escalation_id": str(ESCALATION),
                    "resolution": "x" * (HINT_MAX_BYTES + 1),
                }
            },
            f"parameters.resolution exceeds {HINT_MAX_BYTES} bytes",
        ),
        ({"proof_node_id": str(NODE)}, "escalation.resolve applies to the whole run"),
    ],
)
def test_invalid_commands_are_rejected(overrides: dict[str, Any], reason: str) -> None:
    controller = FakeController()
    client, store = client_for(controller)
    response = post(client, controller.run.id, resolve(controller.run.id, **overrides))
    assert response.status_code == 422, response.text
    [audit] = store.audits()
    assert CommandRejected.model_validate(audit.payload, strict=False).reason == reason
    assert controller.calls == []


def test_unknown_escalation_is_a_conflict() -> None:
    async def scenario() -> Any:
        store = MemoryStore()
        orch = Orchestrator(make_run(), store, {}, clock=lambda: NOW)
        service = CommandService(store, {orch.run.id: orch.control}, clock=lambda: NOW)
        request = CommandRequest.model_validate(resolve(orch.run.id))
        return await service.submit(orch.run.id, request, TRACE)

    with pytest.raises(ApiError, match="is not open") as error:
        asyncio.run(scenario())
    assert error.value.error is ErrorType.CONFLICT


def test_viewer_may_not_resolve() -> None:
    controller = FakeController()
    client, _ = client_for(controller, Principal("viewer", HumanRole.OBSERVER))
    response = post(client, controller.run.id, resolve(controller.run.id))
    assert response.status_code == 403, response.text
    assert controller.calls == []


class Asker:
    """Asks a person and ends with the answer."""

    version = "1.0"

    async def run(self, task: AgentTask, ctx: AgentContext) -> Any:
        ctx.escalate(NODE, "OTHER", "Go on?")
        await ctx.wait_for_resolution()
        return result(task)


class Busy:
    """Computes until the run ends."""

    version = "1.0"

    async def run(self, task: AgentTask, ctx: AgentContext) -> Any:
        while True:
            await asyncio.sleep(0.01)
            await ctx.checkpoint()


def result(task: AgentTask) -> AgentResultMessage:
    return AgentResultMessage(
        task_id=task.task_id,
        agent=task.agent_id,
        status=AgentResultStatus.SUCCESS,
        method="ask",
        verification={},
        evidence_ids=(),
        generated_lemmas=(),
        remaining_goals=0,
        recommended_next_action=None,
    )


def short_run() -> Run:
    run = make_run()
    return run.model_copy(
        update={"budget": run.budget.model_copy(update={"max_runtime_seconds": 1})}
    )


@pytest.mark.parametrize("busy", [False, True], ids=["only waiting", "another agent computes"])
def test_only_a_run_that_does_nothing_but_wait_spends_no_runtime(busy: bool) -> None:
    async def scenario() -> tuple[MemoryStore, RunStatus]:
        store = MemoryStore()
        agents: dict[str, Agent] = {"asker": Asker(), "busy": Busy()}
        orch = Orchestrator(short_run(), store, agents, clock=lambda: NOW, control_timeout=1.0)
        names = ["asker", "busy"] if busy else ["asker"]
        running = asyncio.create_task(
            orch.execute([AgentTask(task_id=n, agent_id=n, input={}) for n in names])
        )
        await asyncio.sleep(1.4)
        if not busy:
            assert not running.done()
            [asked] = payloads(store, "human.escalation.requested")
            orch.control.resolve_escalation(UUID(asked.payload["escalation_id"]), "yes")
        return store, await asyncio.wait_for(running, 3)

    store, _ = asyncio.run(scenario())
    [ended] = payloads(store, "run.completed")
    assert (ended.payload["stop_reason"] == "RUNTIME_BUDGET") is busy
