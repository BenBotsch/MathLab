"""The search records a proof only at a node whose goal is the checked statement (F-08.19)."""

import asyncio
from uuid import UUID, uuid4

from mathlab.core.contracts import RequestContext
from mathlab.core.state_snapshot import StateSnapshot
from mathlab.model_adapter import FakeModelAdapter, ModelCall, ModelRequest
from mathlab.orchestrator import Agent, AgentTask, Orchestrator
from mathlab.search.run_fork import ForkState, fork_state
from mathlab.search.search_agent import SearchAgent, SearchTarget
from mathlab.search_budget import SearchBudgetController, SearchLimits
from test_api_control import MemoryStore, make_run
from test_proof_graph import Log, n
from test_tactic_generator import ScriptedVerifier, VerificationStub

TARGET = "theorem target : True"
SUBGOAL = "lemma helper : 1 = 1"
PROOF = "by trivial"


class Prompts(FakeModelAdapter):
    def __init__(self) -> None:
        super().__init__([PROOF] * 4)
        self.prompts: list[str] = []

    async def complete(self, request: ModelRequest, ctx: RequestContext) -> ModelCall:
        self.prompts.append(request.prompt)
        return await super().complete(request, ctx)


def split_fork() -> ForkState:
    """A source whose root, the target, is split into two open subgoals."""
    log = (
        Log()
        .add("proof.goal.created", proof_node_id=n(1), goal=TARGET)
        .expand(10, 1)
        .add("proof.goal.created", proof_node_id=n(2), goal=SUBGOAL, parent_node_id=n(10))
        .add("proof.goal.created", proof_node_id=n(3), goal="g3", parent_node_id=n(10))
    )
    return fork_state(log.events, sequence=len(log.events), attempt_id=None)


def search(
    *tasks: AgentTask,
) -> tuple[MemoryStore, ScriptedVerifier, Prompts, VerificationStub]:
    """Run ``tasks`` one after the other on one agent that continues the split fork."""
    store, verifier, model, record = (
        MemoryStore(),
        ScriptedVerifier(PROOF),
        Prompts(),
        VerificationStub(),
    )
    agent = SearchAgent(
        model,
        verifier,
        SearchTarget(
            statement_id=uuid4(), statement_hash="h", lean_statement=TARGET, attempt_id=uuid4()
        ),
        SearchBudgetController(SearchLimits(max_iterations=8, branch_iterations=8)),
        model_name="fake",
        fork=split_fork(),
    )
    agents: dict[str, Agent] = {"search": agent, "verification-agent": record}

    async def scenario() -> None:
        for task in tasks:
            await Orchestrator(make_run(), store, agents).execute([task])

    asyncio.run(scenario())
    return store, verifier, model, record


START = AgentTask(task_id="start", agent_id="search")


def goals(store: MemoryStore) -> dict[UUID, str]:
    return {
        UUID(str(e.payload["proof_node_id"])): str(e.payload["goal"])
        for e in store.events
        if e.type == "proof.goal.created"
    }


def expanded_at(store: MemoryStore) -> set[UUID]:
    return {
        UUID(str(e.payload["goal_node_id"]))
        for e in store.events
        if e.type == "proof.expansion.created"
    }


def test_a_fork_proves_the_target_at_the_root_and_leaves_subgoals_open() -> None:
    store, verifier, _, record = search(START)
    [request] = verifier.requests
    assert request.lean_code == TARGET
    # Expansion 10 is the source's split of the root; the proposal is the fork's own.
    assert expanded_at(store) == {n(1)}
    [recorded] = record.tasks
    assert recorded.input["proof_node_id"] == str(n(1))
    state = StateSnapshot.model_validate(recorded.input["state_after"], strict=False)
    open_after = {g.proof_node_id for g in state.goals}
    assert open_after == {n(2), n(3)}


def test_an_investigated_subgoal_is_a_hint_and_the_branch_proves_the_target() -> None:
    branch = uuid4()
    task = AgentTask(
        task_id="t",
        agent_id="search",
        input={
            "branch_id": str(branch),
            "parent_branch_id": str(n(1)),
            "proof_node_id": str(n(2)),
        },
    )
    # The start task copies the fork's goals; the branch task runs on the same agent.
    store, verifier, model, record = search(START, task)
    request = verifier.requests[-1]
    assert request.lean_code == TARGET
    assert goals(store)[branch] == TARGET
    recorded = record.tasks[-1]
    assert recorded.input["proof_node_id"] == str(branch)
    assert f"Current goal:\n{SUBGOAL}" in model.prompts[-1]
    assert branch in expanded_at(store) and n(2) not in expanded_at(store)


def test_a_branch_of_a_branch_keeps_the_investigated_goal_as_hint() -> None:
    first, second = uuid4(), uuid4()
    tasks = [
        AgentTask(
            task_id="a",
            agent_id="search",
            input={"branch_id": str(first), "proof_node_id": str(n(2))},
        ),
        AgentTask(
            task_id="b",
            agent_id="search",
            input={"branch_id": str(second), "parent_branch_id": str(first)},
        ),
    ]
    _, _, model, record = search(START, *tasks)
    assert f"Current goal:\n{SUBGOAL}" in model.prompts[-1]
    assert record.tasks[-1].input["proof_node_id"] == str(second)
