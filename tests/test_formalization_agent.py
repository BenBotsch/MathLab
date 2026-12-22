"""Autoformalization in a run with ambiguity gate and escalation (F-03.14)."""

# ruff: noqa: RUF001  (Lean notation in statements)

import asyncio
from typing import Any, cast
from uuid import UUID

from mathlab.core.agent_messages import AgentResultStatus
from mathlab.core.canonical import CanonicalContent, Variable
from mathlab.core.contracts import RequestContext
from mathlab.model_adapter import FakeModelAdapter
from mathlab.orchestrator import AgentTask, Orchestrator
from mathlab.problems.ambiguity import Ambiguity, AmbiguityResolution, Reading
from mathlab.problems.autoformalization import (
    Autoformalizer,
    FormalizationAgent,
    FormalizationInput,
    config,
)
from test_api_control import NOW, MemoryStore, make_run

PROBLEM = UUID(int=1)
NODE = UUID(int=4)
AMBIGUITY = Ambiguity(
    id=UUID(int=9),
    version=1,
    created_at=NOW,
    problem_id=PROBLEM,
    excerpt="for every number n",
    readings=(
        Reading(label="nat", interpretation="n ranges over the natural numbers"),
        Reading(label="int", interpretation="n ranges over the integers"),
    ),
    relevant=True,
    rationale="n - 1 < n fails for 0 in ℕ with truncated subtraction",
)
CONTENT = CanonicalContent(variables=(Variable(name="n", type="?"),), goal="n - 1 < n")


class Checker:
    async def open_goal(self, statement: str, ctx: RequestContext) -> object:
        return object()


class Model:
    def __init__(self) -> None:
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return "theorem t (n : ℤ) : n - 1 < n"


def task_input(**extra: Any) -> dict[str, Any]:
    data = FormalizationInput(
        problem_id=PROBLEM, proof_node_id=NODE, content=CONTENT, ambiguities=(AMBIGUITY,), **extra
    )
    return data.model_dump(mode="json")


async def start(model: Model, input_: dict[str, Any]) -> tuple[Orchestrator, MemoryStore, Any, Any]:
    store = MemoryStore()
    agent = FormalizationAgent(
        Autoformalizer(FakeModelAdapter(model), Checker(), config("fake")), clock=lambda: NOW
    )
    orch = Orchestrator(
        make_run(), store, {"formalizer": agent}, clock=lambda: NOW, control_timeout=1.0
    )
    running = asyncio.create_task(
        orch.execute([AgentTask(task_id="t1", agent_id="formalizer", input=input_)])
    )
    await asyncio.sleep(0.05)
    return orch, store, agent, running


def escalations(store: MemoryStore) -> list[Any]:
    return [e.payload for e in store.events if e.type == "human.escalation.requested"]


def eid(request: dict[str, Any]) -> UUID:
    return UUID(request["escalation_id"])


def test_open_ambiguity_escalates_and_the_answer_selects_the_reading() -> None:
    async def scenario() -> None:
        model = Model()
        orch, store, agent, running = await start(model, task_input())
        [request] = escalations(store)
        assert request["reason_code"] == "AMBIGUOUS_FORMALIZATION"
        assert request["proof_node_id"] == str(NODE)
        assert "nat:" in request["reason"] and "int:" in request["reason"]
        assert model.prompts == []  # nothing is formalized while the reading is open
        orch.control.resolve_escalation(eid(request), "int")
        await asyncio.wait_for(running, 2)
        assert "Confirmed reading: n ranges over the integers" in model.prompts[0]
        assert agent.outcome.statement == "theorem t (n : ℤ) : n - 1 < n"
        [result] = [cast(Any, e.payload) for e in store.events if e.type == "agent.result.reported"]
        assert result["message"]["status"] == AgentResultStatus.SUCCESS.value

    asyncio.run(scenario())


def test_answer_that_names_no_reading_is_asked_again() -> None:
    async def scenario() -> None:
        model = Model()
        orch, store, _, running = await start(model, task_input())
        [first] = escalations(store)
        orch.control.resolve_escalation(eid(first), "maybe both?")
        await asyncio.sleep(0.05)
        assert model.prompts == []
        second = escalations(store)[1]
        assert eid(second) != eid(first)
        orch.control.resolve_escalation(eid(second), " nat ")
        await asyncio.wait_for(running, 2)
        assert "natural numbers" in model.prompts[0]

    asyncio.run(scenario())


def test_resolved_ambiguity_formalizes_without_escalation() -> None:
    async def scenario() -> None:
        model = Model()
        resolution = AmbiguityResolution(
            id=UUID(int=10),
            version=1,
            created_at=NOW,
            ambiguity_id=AMBIGUITY.id,
            chosen="int",
            reviewer="reviewer",
        )
        _, store, agent, running = await start(model, task_input(resolutions=(resolution,)))
        await asyncio.wait_for(running, 2)
        assert escalations(store) == []
        assert "integers" in model.prompts[0]
        assert agent.outcome.statement is not None

    asyncio.run(scenario())


def test_context_exposes_the_resolution_text() -> None:
    async def scenario() -> None:
        orch, store, _, running = await start(Model(), task_input())
        [request] = escalations(store)
        orch.control.resolve_escalation(eid(request), "int")
        await asyncio.wait_for(running, 2)
        assert orch._answers[eid(request)] == "int"

    asyncio.run(scenario())
