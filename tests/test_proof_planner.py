# ruff: noqa: RUF001  (Lean notation)

"""Proof Planner (F-07.06)."""

import asyncio
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest

from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import validate_payload
from mathlab.core.run import OperatingMode, Run, RunBudget, RunStatus
from mathlab.core.status import ProofNodeStatus
from mathlab.model_adapter import FakeModelAdapter
from mathlab.orchestrator import AgentTask, Orchestrator
from mathlab.proofs.proof_graph import rebuild_hypergraph
from mathlab.search.proof_planner import ACTION_KIND, ProofPlanner, Subgoal, parse_plan
from mathlab.storage.events import EventDraft

NOW = datetime(2026, 12, 6, tzinfo=UTC)
STATEMENT = "theorem sq (n : ℕ) : (n + 1) ^ 2 = n ^ 2 + 2 * n + 1"
PLAN = """Here is the plan:
```lean
have h1 : (n + 1) ^ 2 = (n + 1) * (n + 1) := by ring
have h2 : (n + 1) * (n + 1) = n * n + 2 * n + 1
- have h3 : n * n = n ^ 2 by ring
```"""


class MemorySink:
    def __init__(self) -> None:
        self.events: list[EventEnvelope] = []

    def append(self, draft: EventDraft) -> EventEnvelope:
        event = EventEnvelope(sequence=len(self.events) + 1, **draft.model_dump())
        validate_payload(event)
        self.events.append(event)
        return event

    def of(self, type_: str) -> list[dict[str, Any]]:
        return [e.payload for e in self.events if e.type == type_]


def plan(replies: list[str], **task_input: Any) -> tuple[RunStatus, MemorySink, FakeModelAdapter]:
    sink, model = MemorySink(), FakeModelAdapter(replies)
    run = Run(
        id=uuid4(),
        version=1,
        created_at=NOW,
        problem_id=UUID(int=2),
        mode=OperatingMode.BLIND_REDISCOVERY,
        budget=RunBudget(max_model_calls=10, max_runtime_seconds=900),
    )
    planner = ProofPlanner(model, model_name="claude-opus-5-5")
    task = AgentTask(
        task_id="p1",
        agent_id="planner",
        input={
            "statement_id": str(UUID(int=4)),
            "statement_hash": "sha256:x",
            "lean_statement": STATEMENT,
            "attempt_id": str(UUID(int=7)),
            **task_input,
        },
    )
    return asyncio.run(Orchestrator(run, sink, {"planner": planner}).execute([task])), sink, model


def test_parse_plan_reads_have_lines_and_cuts_proofs() -> None:
    assert parse_plan(PLAN) == (
        Subgoal("h1", "(n + 1) ^ 2 = (n + 1) * (n + 1)"),
        Subgoal("h2", "(n + 1) * (n + 1) = n * n + 2 * n + 1"),
        Subgoal("h3", "n * n = n ^ 2"),
    )
    assert parse_plan("have h : a = b\nhave h : c = d") == (Subgoal("h", "a = b"),)
    assert parse_plan("first expand, then simplify") == ()


def test_a_plan_creates_a_goal_event_per_subgoal_below_one_expansion() -> None:
    status, sink, _ = plan([PLAN])
    assert status is RunStatus.COMPLETED
    root, *subgoals = sink.of("proof.goal.created")
    assert root["goal"] == STATEMENT and root["parent_node_id"] is None
    (expansion,) = sink.of("proof.expansion.created")
    assert expansion["action_kind"] == ACTION_KIND
    assert expansion["goal_node_id"] == root["proof_node_id"]
    assert [s["goal"] for s in subgoals] == [s.proposition for s in parse_plan(PLAN)]
    assert {s["parent_node_id"] for s in subgoals} == {expansion["expansion_id"]}
    # The plan is an AND node of the graph; nothing is proven by planning.
    graph = rebuild_hypergraph(sink.events)
    (node,) = graph.roots()
    (and_node,) = graph.expansions_of(node.id)
    assert len(graph.subgoals_of(and_node.id)) == 3
    assert graph.status(node.id) is ProofNodeStatus.WAITING
    message = sink.of("agent.result.reported")[0]["message"]
    assert message["status"] == "PARTIAL_SUCCESS" and message["remaining_goals"] == 3
    assert not sink.of("proof.step.proposed") and not sink.of("proof.step.verified")


def test_an_existing_node_is_expanded_without_a_new_root() -> None:
    node = UUID(int=9)
    _, sink, _ = plan(["have h : 1 = 1"], proof_node_id=str(node), goal="1 = 1 ∧ 2 = 2")
    (goal,) = sink.of("proof.goal.created")
    assert goal["goal"] == "1 = 1"
    assert sink.of("proof.expansion.created")[0]["goal_node_id"] == str(node)


def test_an_unusable_reply_is_retried_and_finally_fails() -> None:
    _, sink, model = plan(["just use induction", "still prose"])
    assert model.calls == 2
    assert not sink.of("proof.goal.created") and not sink.of("proof.expansion.created")
    assert sink.of("agent.result.reported")[0]["message"]["status"] == "FAILURE"
    _, sink, model = plan(["prose", "have h : 0 = 0"])
    assert model.calls == 2 and len(sink.of("proof.goal.created")) == 2


def test_max_plans_must_be_positive() -> None:
    with pytest.raises(ValueError, match="max_plans"):
        ProofPlanner(FakeModelAdapter([]), model_name="m", max_plans=0)
