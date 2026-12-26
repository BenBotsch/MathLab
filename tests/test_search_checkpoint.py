"""Checkpoint and resume of a proof search (F-08.05); decomposition and backtracking (F-08.06)."""

import random
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

import pytest

from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    Payload,
    ProofExpansionChecked,
    ProofExpansionCreated,
    ProofNodeAssessed,
    validate_payload,
)
from mathlab.core.status import ProofNodeStatus
from mathlab.proofs.proof_graph import ProofHypergraph, rebuild_hypergraph
from mathlab.search.proof_state import ActionKind
from mathlab.search.search_checkpoint import (
    CheckpointVersionError,
    GoalSizeEstimator,
    Outcome,
    SearchCheckpoint,
    SearchSession,
)
from mathlab.search.search_strategies import Strategy
from mathlab.search_budget import SearchBudgetController, SearchLimits, Signals, Usage

RUN = uuid4()
NOW = datetime(2026, 11, 26, tzinfo=UTC)
LIMITS = SearchLimits(max_iterations=1000)
SPLIT_CHECK = UUID(int=2, version=4)


class Log:
    def __init__(self) -> None:
        self.events: list[EventEnvelope] = []

    def __call__(self, type_: str, payload: Payload) -> None:
        self.events.append(
            EventEnvelope(
                event_id=uuid4(),
                sequence=len(self.events) + 1,
                timestamp=NOW,
                type=type_,
                schema_version=1,
                run_id=RUN,
                trace_id=RUN,
                payload=payload.model_dump(mode="json"),
            )
        )

    def graph(self) -> ProofHypergraph:
        return rebuild_hypergraph(self.events)

    def search_events(self) -> list[tuple[str, object]]:
        """Events without the pause and resume markers."""
        return [
            (e.type, e.payload) for e in self.events if e.type not in ("run.paused", "run.resumed")
        ]


def expander(goal: str, rng: random.Random) -> Sequence[Outcome]:
    """Random but seed-determined alternatives: splits, verified and rejected leaves."""
    depth = goal.count(".")
    outcomes = []
    for i in range(rng.randint(1, 3)):
        roll = rng.random()
        if depth < 3 and roll < 0.5:
            parts = tuple(f"{goal}.{i}{c}" for c in "ab"[: rng.randint(1, 2)])
            outcomes.append(
                Outcome(
                    action_kind=ActionKind.CASE_SPLIT,
                    action=f"split{i}",
                    subgoals=parts,
                    # Every other split is a proposal without a check.
                    verification_result_id=SPLIT_CHECK if i % 2 == 0 else None,
                )
            )
        elif roll < 0.8:
            outcomes.append(
                Outcome(
                    action_kind=ActionKind.TACTIC,
                    action=f"simp{i}",
                    verification_result_id=UUID(int=rng.getrandbits(128)),
                )
            )
        else:
            outcomes.append(
                Outcome(action_kind=ActionKind.TACTIC, action=f"bad{i}", rejection="type mismatch")
            )
    return outcomes


def uninterrupted(seed: int) -> Log:
    log = Log()
    SearchSession.start("g", seed=seed, limits=LIMITS, expander=expander, emit=log).run(10_000)
    return log


def assert_same_graph(a: ProofHypergraph, b: ProofHypergraph) -> None:
    assert a.goals == b.goals and a.expansions == b.expansions and a.edges == b.edges
    for node in [*a.goals, *a.expansions]:
        assert a.status(node) is b.status(node)


@pytest.mark.parametrize("seed", range(8))
@pytest.mark.parametrize("pause_after", [0, 1, 3, 7])
def test_pause_and_resume_yield_the_same_graph(seed: int, pause_after: int) -> None:
    reference = uninterrupted(seed)
    log = Log()
    session = SearchSession.start("g", seed=seed, limits=LIMITS, expander=expander, emit=log)
    session.run(pause_after)
    # The checkpoint survives serialization, as it would in storage.
    stored = session.pause("operator").model_dump_json()
    del session
    resumed = SearchSession.resume(
        SearchCheckpoint.model_validate_json(stored), expander=expander, emit=log
    )
    resumed.run(10_000)
    assert resumed.done
    assert log.search_events() == reference.search_events()
    assert_same_graph(log.graph(), reference.graph())
    types = [e.type for e in log.events]
    assert types.count("run.paused") == 1 and types.count("run.resumed") == 1


def test_repeated_pauses_and_budget_state_survive() -> None:
    reference = uninterrupted(3)
    log = Log()
    session = SearchSession.start("g", seed=3, limits=LIMITS, expander=expander, emit=log)
    while not session.done:
        session.run(2)
        session = SearchSession.resume(session.pause(), expander=expander, emit=log)
    assert log.search_events() == reference.search_events()
    ref = SearchSession.start("g", seed=3, limits=LIMITS, expander=expander, emit=Log())
    ref.run(10_000)
    assert session.budget.snapshot() == ref.budget.snapshot()
    assert session.steps == ref.steps > 1


def test_different_seeds_search_differently() -> None:
    assert uninterrupted(1).search_events() != uninterrupted(2).search_events()


def test_budget_controller_restores_decision_state() -> None:
    a, b = UUID(int=1), UUID(int=2)
    c = SearchBudgetController(SearchLimits(max_iterations=10, max_increases=1))
    c.charge(a, Usage(iterations=10, tokens=5))
    assert c.decide(a, Signals(verified_progress=True)).action == "INCREASE_BUDGET"
    assert c.decide(b, Signals(repetitions=5)).action == "RETRIEVE_LEMMAS"
    restored = SearchBudgetController.restore(c.snapshot())
    assert restored.snapshot() == c.snapshot()
    assert restored.usage(a) == c.usage(a) and set(restored.branches()) == {a}
    assert restored.decide(b, Signals(repetitions=5)).action == "SWITCH_METHOD"
    restored.charge(a, Usage(iterations=5))
    assert restored.decide(a, Signals(verified_progress=True)).action == "STOP"


def test_unknown_checkpoint_format_is_rejected() -> None:
    session = SearchSession.start("g", seed=0, limits=LIMITS, expander=expander, emit=Log())
    old = session.checkpoint().model_copy(update={"format_version": 99})
    with pytest.raises(CheckpointVersionError):
        SearchSession.resume(old, expander=expander, emit=Log())


def test_verified_leaves_carry_a_check_result() -> None:
    log = uninterrupted(5)
    verified = [e for e in log.events if e.type == "proof.step.verified"]
    assert verified and all(e.payload["verification_result_id"] for e in verified)


@pytest.mark.parametrize("strategy", [s for s in Strategy if s is not Strategy.RANDOM])
def test_resume_keeps_the_strategy_and_its_order(strategy: Strategy) -> None:
    def start(log: Log) -> SearchSession:
        return SearchSession.start(
            "g", seed=4, limits=LIMITS, expander=expander, emit=log, strategy=strategy
        )

    reference = Log()
    start(reference).run(10_000)
    log = Log()
    session = start(log)
    session.run(3)
    stored = SearchCheckpoint.model_validate_json(session.pause().model_dump_json())
    assert stored.strategy is strategy
    SearchSession.resume(stored, expander=expander, emit=log).run(10_000)
    assert log.search_events() == reference.search_events()


# Decomposition and backtracking (F-08.06)

PLAN = {
    # Two ways to prove the root: a split into A and B, or a split into C.
    "root": [
        Outcome(
            action_kind=ActionKind.CASE_SPLIT,
            action="split-ab",
            subgoals=("A", "B"),
            verification_result_id=SPLIT_CHECK,
        ),
        Outcome(
            action_kind=ActionKind.CASE_SPLIT,
            action="split-c",
            subgoals=("C",),
            verification_result_id=SPLIT_CHECK,
        ),
    ],
    # A cannot be proven; its only alternative is rejected by the checker.
    "A": [Outcome(action_kind=ActionKind.TACTIC, action="bad", rejection="linarith failed")],
    "B": [Outcome(action_kind=ActionKind.CASE_SPLIT, action="split-b", subgoals=("B1",))],
    "C": [
        Outcome(action_kind=ActionKind.TACTIC, action="simp", verification_result_id=UUID(int=1))
    ],
}


def plan_expand(goal: str, rng: random.Random) -> Sequence[Outcome]:
    return PLAN.get(goal, [])


def backtracking_search(strategy: Strategy = Strategy.BREADTH_FIRST) -> tuple[SearchSession, Log]:
    log = Log()
    session = SearchSession.start(
        "root", seed=3, limits=LIMITS, expander=plan_expand, emit=log, strategy=strategy
    )
    return session, log


def node(log: Log, goal: str) -> UUID:
    graph = log.graph()
    return next(g.id for g in graph.goals.values() if g.goal == goal)


def test_a_failed_branch_is_abandoned_and_the_alternative_is_pursued() -> None:
    session, log = backtracking_search()
    # root, then A (breadth first, first subgoal): A fails, so split-ab cannot succeed.
    session.run(2)
    assert [g.goal for g in session.frontier] == ["C"]
    (abandoned,) = [e.payload for e in log.events if e.type == "proof.goal.abandoned"]
    assert abandoned["proof_node_id"] == str(node(log, "B"))
    graph = log.graph()
    split_ab, split_c = graph.expansions_of(session.root_id)
    assert abandoned["failed_node_id"] == str(split_ab.id)
    assert graph.status(node(log, "A")) is ProofNodeStatus.FAILED
    assert graph.status(node(log, "B")) is ProofNodeStatus.ABANDONED
    assert graph.status(split_ab.id) is ProofNodeStatus.FAILED
    # The alternative is searched next and proves the root.
    session.run(10)
    assert session.done
    graph = log.graph()
    assert graph.status(split_c.id) is ProofNodeStatus.VERIFIED
    assert graph.status(session.root_id) is ProofNodeStatus.VERIFIED
    # Failed and abandoned nodes stay visible.
    assert graph.status(node(log, "B")) is ProofNodeStatus.ABANDONED
    assert not any(g.goal == "B1" for g in graph.goals.values())


def test_a_checked_split_names_its_subgoals_and_the_check() -> None:
    """The graph closes a split only with this evidence (F-08.22)."""
    session, log = backtracking_search()
    session.run(10)
    checks = {
        p.expansion_id: p
        for e in log.events
        if isinstance(p := validate_payload(e), ProofExpansionChecked)
    }
    graph = log.graph()
    split_ab, split_c = graph.expansions_of(session.root_id)
    assert set(checks) == {split_ab.id, split_c.id}
    for split in (split_ab, split_c):
        children = tuple(g.id for g in graph.subgoals_of(split.id))
        assert checks[split.id].subgoal_node_ids == children
        assert checks[split.id].verification_result_id == SPLIT_CHECK
    assert graph.status(session.root_id) is ProofNodeStatus.VERIFIED
    without = [e for e in log.events if e.type != "proof.expansion.checked"]
    assert rebuild_hypergraph(without).status(session.root_id) is ProofNodeStatus.WAITING


def test_a_proposed_split_writes_no_check_and_never_closes_the_goal() -> None:
    log = Log()
    plan = {
        "root": [Outcome(action_kind=ActionKind.CASE_SPLIT, action="s", subgoals=("C",))],
        "C": PLAN["C"],
    }
    session = SearchSession.start(
        "root", seed=1, limits=LIMITS, expander=lambda g, _: plan[g], emit=log
    )
    session.run(5)
    assert session.done
    assert not [e for e in log.events if e.type == "proof.expansion.checked"]
    assert log.graph().status(node(log, "C")) is ProofNodeStatus.VERIFIED
    assert log.graph().status(session.root_id) is ProofNodeStatus.WAITING


def test_without_alternatives_the_failure_reaches_the_root() -> None:
    log = Log()
    plan = {
        "root": [Outcome(action_kind=ActionKind.CASE_SPLIT, action="s", subgoals=("A", "B"))],
        "A": [Outcome(action_kind=ActionKind.TACTIC, action="bad", rejection="no")],
    }
    session = SearchSession.start(
        "root",
        seed=1,
        limits=LIMITS,
        expander=lambda g, _: plan.get(g, []),
        emit=log,
        strategy=Strategy.BREADTH_FIRST,
    )
    session.run(5)
    assert session.done
    assert session.root_id in session.failed
    assert log.graph().status(session.root_id) is ProofNodeStatus.FAILED


def test_a_goal_with_an_open_alternative_does_not_fail() -> None:
    log = Log()
    plan = {
        "root": [
            Outcome(action_kind=ActionKind.TACTIC, action="bad", rejection="no"),
            Outcome(action_kind=ActionKind.CASE_SPLIT, action="s", subgoals=("A",)),
        ],
    }
    session = SearchSession.start(
        "root", seed=1, limits=LIMITS, expander=lambda g, _: plan.get(g, []), emit=log
    )
    session.step()
    assert session.root_id not in session.failed
    assert [g.goal for g in session.frontier] == ["A"]
    assert not [e for e in log.events if e.type == "proof.goal.abandoned"]


def test_backtracking_state_survives_pause_and_resume() -> None:
    session, log = backtracking_search()
    session.step()
    checkpoint = session.pause()
    resumed = SearchSession.resume(checkpoint, expander=plan_expand, emit=log)
    resumed.step()
    assert [g.goal for g in resumed.frontier] == ["C"]
    uninterrupted, other = backtracking_search()
    uninterrupted.run(2)
    assert uninterrupted.checkpoint().tree == resumed.checkpoint().tree
    assert [e.type for e in other.events] == [
        e.type for e in log.events if e.type not in ("run.paused", "run.resumed")
    ]


class FixedEstimator:
    name = "fixed/1"
    basis: Literal["MODEL_ESTIMATE", "HEURISTIC"] = "MODEL_ESTIMATE"

    def __init__(self) -> None:
        self.calls: list[str] = []

    def __call__(self, goal: str) -> float:
        self.calls.append(goal)
        return 0.75


def test_each_expanded_goal_is_assessed_once_and_the_controller_gets_the_value() -> None:
    log = Log()
    estimator = FixedEstimator()
    session = SearchSession.start(
        "g", seed=4, limits=LIMITS, expander=expander, emit=log, estimator=estimator
    )
    session.run(10_000)
    assessed = [e for e in log.events if e.type == "proof.node.assessed"]
    expanded = {
        p.goal_node_id
        for e in log.events
        if isinstance(p := validate_payload(e), ProofExpansionCreated)
    }
    payloads = [p for e in assessed if isinstance(p := validate_payload(e), ProofNodeAssessed)]
    assert len(payloads) == len(assessed)
    nodes = [p.proof_node_id for p in payloads]
    assert len(nodes) == len(set(nodes)) == session.steps  # one per expanded goal, never twice
    assert set(nodes) == expanded
    for p in payloads:
        assert (p.estimated_solvability, p.estimator, p.basis) == (
            0.75,
            "fixed/1",
            "MODEL_ESTIMATE",
        )
        assert session.budget.value_estimate(p.proof_node_id) == 0.75
    # The estimate is no evidence: without the assessments the graph is the same.
    without = [e for e in log.events if e.type != "proof.node.assessed"]
    assert_same_graph(rebuild_hypergraph(without), log.graph())


def test_assessments_survive_pause_and_resume() -> None:
    reference = Log()
    SearchSession.start(
        "g", seed=5, limits=LIMITS, expander=expander, emit=reference, estimator=FixedEstimator()
    ).run(10_000)
    log = Log()
    session = SearchSession.start(
        "g", seed=5, limits=LIMITS, expander=expander, emit=log, estimator=FixedEstimator()
    )
    while not session.done:
        session.run(1)
        stored = session.pause().model_dump_json()
        session = SearchSession.resume(
            SearchCheckpoint.model_validate_json(stored),
            expander=expander,
            emit=log,
            estimator=FixedEstimator(),
        )
    assert log.search_events() == reference.search_events()


def test_goal_size_estimator_prefers_short_goals() -> None:
    estimator = GoalSizeEstimator()
    short, long = estimator("a = a"), estimator(" + ".join(f"x{i}" for i in range(30)) + " = 0")
    assert 0 < long < short <= 1
    assert estimator.basis == "HEURISTIC" and estimator.name.startswith("goal-size-heuristic/1")
    with pytest.raises(ValueError, match="scale"):
        GoalSizeEstimator(scale=0)
