"""Frontier strategies through the SearchPolicy contract (F-08.12)."""

import asyncio
import random
from uuid import uuid4

import pytest

from mathlab.core.contracts import (
    EngineInfo,
    FrontierEntry,
    RequestContext,
    SearchPolicy,
    SelectRequest,
    SelectResponse,
)
from mathlab.search.search_checkpoint import OpenGoal, SearchCheckpoint, SearchSession
from mathlab.search.search_strategies import (
    Heuristic,
    Strategy,
    StrategyPolicy,
    goal_size,
    pick,
    unit_cost,
)
from test_search_checkpoint import LIMITS, Log, expander

HEURISTICS: dict[str, Heuristic] = {"goal_size": goal_size, "unit_cost": unit_cost}


def ctx() -> RequestContext:
    return RequestContext(trace_id=uuid4(), idempotency_key="k", timeout_seconds=5)


def frontier(rng: random.Random) -> list[FrontierEntry]:
    """Random frontier with ties in depth and goal size."""
    orders = rng.sample(range(50), rng.randint(1, 8))
    return [
        FrontierEntry(goal="x" + " + y" * rng.randint(0, 3), depth=rng.randint(0, 3), order=o)
        for o in orders
    ]


@pytest.mark.parametrize("strategy", list(Strategy))
@pytest.mark.parametrize("heuristic", HEURISTICS)
def test_strategy_policy_ranks_the_goal_pick_chooses_first(
    strategy: Strategy, heuristic: str
) -> None:
    h = HEURISTICS[heuristic]
    policy = StrategyPolicy(strategy, h)
    assert isinstance(policy, SearchPolicy)
    rng = random.Random(0)
    for _ in range(200):
        entries = frontier(rng)
        seed = rng.getrandbits(64)
        request = SelectRequest(
            goals=tuple(e.goal for e in entries),
            candidates=(),
            remaining_model_calls=0,
            frontier=tuple(entries),
            seed=seed,
        )
        response = asyncio.run(policy.select_actions(request, ctx()))
        assert sorted(response.frontier_order) == list(range(len(entries)))
        assert response.frontier_order[0] == pick(strategy, entries, h, random.Random(seed))
        assert response.actions == ()


@pytest.mark.parametrize("strategy", [s for s in Strategy if s is not Strategy.RANDOM])
def test_ranking_is_the_order_of_repeated_picks(strategy: Strategy) -> None:
    rng = random.Random(1)
    for _ in range(100):
        entries = frontier(rng)
        ranked = StrategyPolicy(strategy).order(entries, seed=None)
        remaining = list(range(len(entries)))
        repeated = []
        while remaining:
            i = pick(strategy, [entries[j] for j in remaining], goal_size, random.Random())
            repeated.append(remaining.pop(i))
        assert list(ranked) == repeated


def chosen_goals(log: Log) -> list[str]:
    """Goal texts in the order they were expanded, independent of the node ids."""
    texts = {
        e.payload["proof_node_id"]: str(e.payload["goal"])
        for e in log.events
        if e.type == "proof.goal.created"
    }
    return [
        texts[e.payload["goal_node_id"]] for e in log.events if e.type == "proof.expansion.created"
    ]


async def run_with(session: SearchSession, policy: SearchPolicy, max_steps: int) -> None:
    for _ in range(max_steps):
        goal = await session.take_ranked(policy, ctx())
        if goal is None:
            return
        session.apply(goal, expander(goal.goal, session._rng))


@pytest.mark.parametrize("strategy", [s for s in Strategy if s is not Strategy.RANDOM])
@pytest.mark.parametrize("seed", range(4))
def test_policy_in_session_expands_like_the_strategy(strategy: Strategy, seed: int) -> None:
    """The policy leaves the generator alone, so the events are those of the strategy."""
    reference = Log()
    SearchSession.start(
        "g", seed=seed, limits=LIMITS, expander=expander, emit=reference, strategy=strategy
    ).run(10_000)
    log = Log()
    session = SearchSession.start("g", seed=seed, limits=LIMITS, expander=expander, emit=log)
    asyncio.run(run_with(session, StrategyPolicy(strategy), 10_000))
    assert session.done
    assert log.search_events() == reference.search_events()
    assert chosen_goals(log) == chosen_goals(reference)


@pytest.mark.parametrize("strategy", list(Strategy))
@pytest.mark.parametrize("pause_after", [0, 2, 5])
def test_pause_and_resume_with_a_policy_are_deterministic(
    strategy: Strategy, pause_after: int
) -> None:
    policy = StrategyPolicy(strategy)
    reference = Log()
    ref = SearchSession.start("g", seed=6, limits=LIMITS, expander=expander, emit=reference)
    asyncio.run(run_with(ref, policy, 10_000))

    log = Log()
    session = SearchSession.start("g", seed=6, limits=LIMITS, expander=expander, emit=log)
    asyncio.run(run_with(session, policy, pause_after))
    stored = session.pause().model_dump_json()
    resumed = SearchSession.resume(
        SearchCheckpoint.model_validate_json(stored), expander=expander, emit=log
    )
    asyncio.run(run_with(resumed, policy, 10_000))
    assert resumed.done
    assert log.search_events() == reference.search_events()


class LongestGoalFirst:
    """A policy that is no built-in strategy."""

    info = EngineInfo(name="longest", version="1")

    async def select_actions(self, request: SelectRequest, ctx: RequestContext) -> SelectResponse:
        order = sorted(range(len(request.frontier)), key=lambda i: -len(request.frontier[i].goal))
        return SelectResponse(actions=(), frontier_order=tuple(order))


class Fixed:
    info = EngineInfo(name="fixed", version="1")

    def __init__(self, order: tuple[int, ...]) -> None:
        self.order = order

    async def select_actions(self, request: SelectRequest, ctx: RequestContext) -> SelectResponse:
        return SelectResponse(actions=(), frontier_order=self.order)


def session_with(goals: list[str]) -> SearchSession:
    session = SearchSession.start("root", seed=0, limits=LIMITS, expander=expander, emit=Log())
    session.frontier = [
        OpenGoal(node_id=uuid4(), goal=g, depth=1, order=i + 1) for i, g in enumerate(goals)
    ]
    return session


def test_session_expands_the_goal_a_custom_policy_ranks_first() -> None:
    session = session_with(["a", "abc", "ab"])
    taken = asyncio.run(session.take_ranked(LongestGoalFirst(), ctx()))
    assert taken is not None and taken.goal == "abc"
    assert [g.goal for g in session.frontier] == ["a", "ab"]


def test_blocked_goals_are_not_sent_to_the_policy() -> None:
    session = session_with(["a", "abc", "ab"])
    blocked = {session.frontier[1].node_id}
    taken = asyncio.run(session.take_ranked(LongestGoalFirst(), ctx(), blocked.__contains__))
    assert taken is not None and taken.goal == "ab"
    session.frontier = [g for g in session.frontier if g.node_id in blocked]
    assert asyncio.run(session.take_ranked(LongestGoalFirst(), ctx(), blocked.__contains__)) is None


@pytest.mark.parametrize("order", [(), (3,), (-1,)])
def test_invalid_ranking_is_rejected_and_keeps_the_frontier(order: tuple[int, ...]) -> None:
    session = session_with(["a", "b", "c"])
    with pytest.raises(ValueError, match="fixed"):
        asyncio.run(session.take_ranked(Fixed(order), ctx()))
    assert len(session.frontier) == 3
