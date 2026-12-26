"""MCTS and HyperTree Proof Search over a search session (F-08.09)."""

import asyncio
import json
import random
from collections.abc import Sequence
from pathlib import Path
from uuid import UUID

import numpy as np
import pytest

from mathlab.benchmarks import tree_search_comparison as comparison
from mathlab.core.run import OperatingMode
from mathlab.core.status import ProofNodeStatus
from mathlab.learned_search import LearnedPolicy, LearnedValue
from mathlab.search.proof_state import ActionKind
from mathlab.search.search_checkpoint import (
    Expander,
    Outcome,
    SearchCheckpoint,
    SearchSession,
)
from mathlab.search.tree_search import (
    ActionPolicy,
    TreeMethod,
    TreeSearch,
    Value,
    uniform_policy,
)
from mathlab.search_budget import SearchLimits
from mathlab.training import FEATURE_DIM, TACTIC_HEAD, Head, Model
from mathlab.value_model import ValueModel
from test_search_checkpoint import Log

REPORT = Path(__file__).parents[1] / "benchmarks" / "reports" / "tree-search-m4"
CHECK = UUID(int=7, version=4)

# goal -> alternatives (action, subgoals, verified); no subgoals and unverified is rejected.
Graph = dict[str, list[tuple[str, tuple[str, ...], bool]]]
AND_GRAPH: Graph = {
    "root": [("split", ("left", "right"), False)],
    "left": [("close", (), True)],
    "right": [("close", (), True)],
}
OR_GRAPH: Graph = {
    "root": [("bad", ("dead",), False), ("good", ("easy",), False)],
    "dead": [("loop", ("dead2",), False)],
    "dead2": [("loop", ("dead3",), False)],
    "dead3": [("stop", (), False)],
    "easy": [("close", (), True)],
}


def _expander(graph: Graph, expanded: list[str]) -> Expander:
    def expand(goal: str, rng: random.Random) -> list[Outcome]:
        expanded.append(goal)
        return [
            Outcome(
                action_kind=ActionKind.TACTIC,
                action=action,
                subgoals=subgoals,
                verification_result_id=CHECK if verified or subgoals else None,
                rejection=None if subgoals or verified else "no",
            )
            for action, subgoals, verified in graph[goal]
        ]

    return expand


def _start(
    graph: Graph, selector: TreeSearch, expanded: list[str], budget: int = 20
) -> SearchSession:
    return SearchSession.start(
        "root",
        seed=1,
        limits=SearchLimits(max_iterations=budget),
        expander=_expander(graph, expanded),
        emit=lambda _type, _payload: None,
        selector=selector,
    )


def _values(table: dict[str, float]) -> Value:
    return lambda goal: table.get(goal, 0.5)


@pytest.mark.parametrize(("method", "selections"), [(TreeMethod.HTPS, 2), (TreeMethod.MCTS, 3)])
def test_and_node_is_solved_and_the_search_stops(method: TreeMethod, selections: int) -> None:
    selector = TreeSearch(method, value=_values({"left": 0.9, "right": 0.2}))
    expanded: list[str] = []
    session = _start(AND_GRAPH, selector, expanded)

    session.run(20)

    # MCTS follows the weaker subgoal first; HTPS takes both leaves of one partial tree.
    order = ["right", "left"] if method is TreeMethod.MCTS else ["left", "right"]
    assert expanded == ["root", *order]
    assert selector.solved(session.root_id)
    assert session.take() is None
    root = selector.state().goals[session.root_id]
    assert root.visits == selections - 1  # the first selection is the unexpanded root itself


def test_policy_prior_decides_between_equal_alternatives() -> None:
    def prefer(action: str) -> ActionPolicy:
        return lambda goal, actions: [10.0 if a == action else 1.0 for a in actions]

    for action, second in (("bad", "dead"), ("good", "easy")):
        expanded: list[str] = []
        session = _start(
            OR_GRAPH,
            TreeSearch(TreeMethod.HTPS, value=_values({}), policy=prefer(action)),
            expanded,
        )
        session.run(2)
        assert expanded == ["root", second]


def test_dead_branch_is_left_for_the_other_alternative() -> None:
    selector = TreeSearch(TreeMethod.MCTS, value=_values({"dead": 0.9, "easy": 0.1}))
    expanded: list[str] = []
    session = _start(OR_GRAPH, selector, expanded)

    session.run(20)

    assert selector.solved(session.root_id)
    assert expanded[-1] == "easy"
    assert len(expanded) == len(set(expanded))


def test_no_proof_ends_with_an_empty_selection() -> None:
    graph: Graph = {"root": [("stop", (), False)]}
    selector = TreeSearch(TreeMethod.HTPS, value=_values({}))
    session = _start(graph, selector, [])

    assert session.run(20) == 1
    assert not selector.solved(session.root_id)


UNCHECKED = Outcome(action_kind=ActionKind.TACTIC, action="plan", subgoals=("easy",))
CHECKED = UNCHECKED.model_copy(update={"action": "split", "verification_result_id": CHECK})
CLOSED = Outcome(action_kind=ActionKind.TACTIC, action="close", verification_result_id=CHECK)


@pytest.mark.parametrize("method", list(TreeMethod))
@pytest.mark.parametrize("split", [CHECKED, UNCHECKED])
def test_graph_and_tree_search_judge_a_split_alike(method: TreeMethod, split: Outcome) -> None:
    """The subgoals are proven either way; only the check closes the goal (F-08.22)."""
    log = Log()
    selector = TreeSearch(method, value=_values({}))
    session = SearchSession.start(
        "root",
        seed=1,
        limits=SearchLimits(max_iterations=20),
        expander=lambda goal, rng: [],
        emit=log,
        selector=selector,
    )
    root = session.take()
    assert root is not None
    session.apply(root, [split])
    (easy,) = session.frontier
    session.frontier.remove(easy)
    session.apply(easy, [CLOSED])

    graph = log.graph()
    assert graph.status(easy.node_id) is ProofNodeStatus.VERIFIED
    assert selector.solved(easy.node_id)
    assert selector.solved(session.root_id) is (split is CHECKED)
    assert (graph.status(session.root_id) is ProofNodeStatus.VERIFIED) is (split is CHECKED)


@pytest.mark.parametrize("method", list(TreeMethod))
def test_graph_and_tree_search_agree_on_every_goal(method: TreeMethod) -> None:
    proven_proposals = 0
    for seed in comparison.problem_seeds(6):
        problem = comparison.Problem(seed)
        rng = random.Random(seed)
        log = Log()
        selector = TreeSearch(method, value=lambda goal: random.Random(goal).random())
        session = SearchSession.start(
            "g",
            seed=seed,
            limits=SearchLimits(max_iterations=200),
            expander=lambda goal, _: [],
            emit=log,
            selector=selector,
        )
        for step in range(60):
            # The selector never expands below an unchecked split, so every other goal is random.
            goal = session.take() if step % 2 else None
            if goal is None:
                if not session.frontier:
                    break
                goal = session.frontier.pop(rng.randrange(len(session.frontier)))
            outcomes = [
                Outcome(
                    action_kind=ActionKind.TACTIC,
                    action=action,
                    subgoals=subgoals,
                    verification_result_id=CHECK
                    if verified or (subgoals and rng.random() < 0.6)
                    else None,
                    rejection=None if subgoals or verified else "no",
                )
                for action, subgoals, verified in problem.alternatives(goal.goal)
            ]
            session.apply(goal, outcomes)

        graph = log.graph()
        solved = {g for g in graph.goals if graph.status(g) is ProofNodeStatus.VERIFIED}
        assert solved == {g for g in graph.goals if selector.solved(g)}
        proven_proposals += sum(
            bool(children) and children <= solved and not graph.split_checked(e)
            for e in graph.expansions
            for children in [{g.id for g in graph.subgoals_of(e)}]
        )
    assert proven_proposals  # the case the two could judge differently did occur


@pytest.mark.parametrize("method", list(TreeMethod))
def test_a_split_without_a_check_is_not_pursued(method: TreeMethod) -> None:
    plan = {"root": [UNCHECKED, CHECKED], "easy": [CLOSED]}
    expanded: list[str] = []

    def expand(goal: str, rng: random.Random) -> list[Outcome]:
        expanded.append(goal)
        return plan[goal]

    def start(outcomes: list[Outcome]) -> tuple[SearchSession, TreeSearch]:
        plan["root"] = outcomes
        expanded.clear()
        # The prior favours the proposal, so only the missing check can rule it out.
        selector = TreeSearch(
            method,
            value=_values({}),
            policy=lambda goal, actions: [9.0 if a == "plan" else 1.0 for a in actions],
        )
        session = SearchSession.start(
            "root",
            seed=1,
            limits=SearchLimits(max_iterations=20),
            expander=expand,
            emit=lambda _type, _payload: None,
            selector=selector,
        )
        session.run(20)
        return session, selector

    session, selector = start([UNCHECKED, CHECKED])
    assert expanded == ["root", "easy"]
    assert selector.solved(session.root_id)
    session, selector = start([UNCHECKED])
    assert expanded == ["root"]
    assert not selector.solved(session.root_id) and session.take() is None


def test_blocked_goals_are_not_selected() -> None:
    selector = TreeSearch(TreeMethod.HTPS, value=_values({}))
    session = _start(AND_GRAPH, selector, [])
    session.step()
    left = next(g for g in session.frontier if g.goal == "left")

    taken = session.take(lambda node: node == left.node_id)

    assert taken is not None
    assert taken.goal == "right"
    assert session.take(lambda node: node == left.node_id) is None


def test_goal_returned_to_the_frontier_is_a_leaf_again() -> None:
    selector = TreeSearch(TreeMethod.MCTS, value=_values({}))
    session = _start({"root": [("try", (), False)]}, selector, [])
    root = session.take()
    assert root is not None
    session.apply(root, [Outcome(action_kind=ActionKind.TACTIC, action="waiting")])
    session.frontier.append(root)

    assert session.take() == root


@pytest.mark.parametrize("method", list(TreeMethod))
def test_resume_continues_like_an_uninterrupted_search(method: TreeMethod) -> None:
    problem = comparison.Problem(comparison.problem_seeds(3)[-1])

    def expand(goal: str, rng: random.Random) -> list[Outcome]:
        return [
            Outcome(
                action_kind=ActionKind.TACTIC,
                action=action,
                subgoals=subgoals,
                verification_result_id=CHECK if verified or subgoals else None,
                rejection=None if subgoals or verified else "no",
            )
            for action, subgoals, verified in problem.alternatives(goal)
        ]

    def value(goal: str) -> float:
        return random.Random(goal).random()

    def start(events: list[str]) -> SearchSession:
        return SearchSession.start(
            "g",
            seed=3,
            limits=SearchLimits(max_iterations=50),
            expander=expand,
            emit=lambda _type, payload: events.append(payload.model_dump_json()),
            selector=TreeSearch(method, value=value),
        )

    whole: list[str] = []
    start(whole).run(12)
    parts: list[str] = []
    first = start(parts)
    for _ in range(12):
        # Pause after every step, so pending leaves and chosen edges go through JSON.
        first.run(1)
        stored = SearchCheckpoint.model_validate_json(first.checkpoint().model_dump_json())
        first = SearchSession.resume(
            stored,
            expander=expand,
            emit=lambda event_type, payload: (
                None if event_type == "run.resumed" else parts.append(payload.model_dump_json())
            ),
            selector=TreeSearch(method, value=value),
        )

    assert parts == whole


def test_resume_needs_the_matching_selector() -> None:
    session = _start(AND_GRAPH, TreeSearch(TreeMethod.HTPS, value=_values({})), [])
    session.step()
    stored = session.checkpoint()

    def resume(selector: TreeSearch | None) -> None:
        SearchSession.resume(
            stored,
            expander=_expander(AND_GRAPH, []),
            emit=lambda _type, _payload: None,
            selector=selector,
        )

    with pytest.raises(ValueError, match="selector"):
        resume(None)
    with pytest.raises(ValueError, match="HTPS"):
        resume(TreeSearch(TreeMethod.MCTS, value=_values({})))


@pytest.mark.parametrize("weights", [[1.0], [-1.0, 1.0], [float("nan"), 1.0]])
def test_bad_policy_weights_are_rejected(weights: list[float]) -> None:
    def policy(goal: str, actions: Sequence[str]) -> list[float]:
        return weights

    session = _start(OR_GRAPH, TreeSearch(TreeMethod.HTPS, value=_values({}), policy=policy), [])

    with pytest.raises(ValueError, match="weight"):
        session.step()


def test_zero_weights_count_as_uniform() -> None:
    selector = TreeSearch(TreeMethod.HTPS, value=_values({}), policy=lambda g, a: [0.0] * len(a))
    session = _start(OR_GRAPH, selector, [])
    session.step()

    assert [e.prior for e in selector.state().edges.values()] == [0.5, 0.5]
    assert list(uniform_policy("g", ["a", "b"])) == [1.0, 1.0]


@pytest.mark.parametrize("exploration", [-1.0, float("inf")])
def test_exploration_must_be_a_finite_non_negative_number(exploration: float) -> None:
    with pytest.raises(ValueError, match="exploration"):
        TreeSearch(TreeMethod.MCTS, value=_values({}), exploration=exploration)


def _ranker() -> Model:
    weights = np.zeros((2, FEATURE_DIM))
    weights[1] = 1.0
    return Model(
        heads={
            TACTIC_HEAD: Head(
                labels=("intro", "simp"), weights=tuple(tuple(row) for row in weights.tolist())
            )
        }
    )


def test_learned_models_are_refused_in_blind_rediscovery() -> None:
    value = ValueModel(intercepts=(0.0,), strategies=(), domains=(), weights=(0.0,) * FEATURE_DIM)
    for build in (
        lambda mode: LearnedPolicy(_ranker(), mode=mode),
        lambda mode: LearnedValue(value, 4, mode=mode),
    ):
        with pytest.raises(ValueError, match="BLIND_REDISCOVERY"):
            build(OperatingMode.BLIND_REDISCOVERY)


def test_learned_value_and_policy_feed_the_search() -> None:
    model = ValueModel(intercepts=(0.0,), strategies=(), domains=(), weights=(0.0,) * FEATURE_DIM)
    value = LearnedValue(model, 4, mode=OperatingMode.ASSISTED_REDISCOVERY)
    policy = LearnedPolicy(_ranker(), mode=OperatingMode.ASSISTED_REDISCOVERY)

    assert value("theorem t : True") == pytest.approx(0.5)
    assert value.basis == "MODEL_ESTIMATE"
    assert value.name.startswith("value-model ")
    intro, simp, unknown = policy("theorem t : True", ["intro", "simp", "exotic"])
    assert simp == 1.0
    assert intro == unknown < 1.0


def test_learned_policy_needs_a_tactic_head() -> None:
    with pytest.raises(ValueError, match="tactic head"):
        LearnedPolicy(Model(heads={}), mode=OperatingMode.ASSISTED_REDISCOVERY)


def test_comparison_is_reproducible_and_written(tmp_path: Path) -> None:
    assert comparison.main(["--out", str(tmp_path), "--problems", "2"]) == 0

    written = comparison.Report.model_validate_json((tmp_path / "report.json").read_text("utf-8"))
    assert written == comparison.compare(problems=2)
    assert len(written.rows) == len(comparison.CONDITIONS) * len(comparison.BUDGETS) * 3
    assert all(r.solved <= r.problems == 2 for r in written.rows)


def test_committed_report_and_table_agree() -> None:
    stored = json.loads((REPORT / "report.json").read_text("utf-8"))
    result = comparison.Report.model_validate(stored)

    assert result.problem_seeds == comparison.problem_seeds(comparison.PROBLEMS)
    assert (REPORT / "table.md").read_text("utf-8") == comparison.markdown(result)
    assert (REPORT / "README.md").read_text("utf-8").count(comparison.markdown(result)) == 1


def test_an_alternative_with_a_subgoal_that_cannot_be_solved_is_left() -> None:
    graph: Graph = {
        "root": [("split", ("stuck", "deep"), False), ("other", ("easy",), False)],
        "stuck": [],
        "deep": [("more", ("deeper",), False)],
        "deeper": [("more", ("deepest",), False)],
        "easy": [("close", (), True)],
    }
    selector = TreeSearch(TreeMethod.HTPS, value=_values({"easy": 0.1}))
    expanded: list[str] = []
    session = _start(graph, selector, expanded)

    session.run(20)

    assert selector.solved(session.root_id)
    assert expanded == ["root", "stuck", "deep", "easy"]


def test_backup_counts_visits_and_adds_the_product_at_an_and_node() -> None:
    graph: Graph = {
        "root": [("split", ("a", "b"), False)],
        "a": [("more", ("a2",), False)],
        "b": [("more", ("b2",), False)],
    }
    values = {"a": 0.5, "b": 0.5, "a2": 0.8, "b2": 0.25}
    selector = TreeSearch(TreeMethod.HTPS, value=_values(values))
    session = _start(graph, selector, [])

    session.run(3)

    state = selector.state()
    (edge,) = [e for e in state.edges.values() if len(e.subgoals) == 2]
    assert edge.visits == 1
    assert edge.total == pytest.approx(0.8 * 0.25)
    assert state.goals[session.root_id].visits == 1


def test_earlier_results_change_a_later_selection() -> None:
    graph: Graph = {
        "root": [("first", ("a",), False), ("second", ("b",), False)],
        "a": [("more", ("a2",), False)],
        "b": [("more", ("b2",), False)],
    }
    # "a" looks better until its expansion shows a weak subgoal.
    values = {"a": 0.9, "b": 0.6, "a2": 0.05, "b2": 0.6}
    selector = TreeSearch(TreeMethod.MCTS, value=_values(values), exploration=0.1)
    expanded: list[str] = []
    session = _start(graph, selector, expanded)

    session.run(3)

    assert expanded == ["root", "a", "b"]


def test_a_session_with_a_selector_takes_no_policy() -> None:
    session = _start(AND_GRAPH, TreeSearch(TreeMethod.HTPS, value=_values({})), [])

    with pytest.raises(ValueError, match="selector"):
        asyncio.run(session.take_ranked(None, None))  # type: ignore[arg-type]
