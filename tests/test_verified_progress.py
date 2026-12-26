"""Verified progress of a run (ARCH §9.1, §10.1; F-09.07)."""

import json
import random
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from mathlab.benchmarks import verified_progress_validation as validation
from mathlab.benchmarks.tree_search_comparison import CONDITIONS
from mathlab.core.event import EventEnvelope
from mathlab.proofs.verified_progress import BELOW_PROOF, VerifiedProgress
from mathlab.run_metrics import rebuild_run_metrics
from mathlab.testing.events import Log, step_proposed, step_rejected, step_verified

VERDICTS = {"proof.step.verified", "lemma.verified", "proof.completed"}


def n(i: int) -> UUID:
    return UUID(int=i, version=4)


class Search(Log):
    """Short names for the events of a search; numbers stand for node and step IDs."""

    def goal(self, node: int, parent: int | None = None) -> "Search":
        payload: dict[str, Any] = {"proof_node_id": str(n(node)), "goal": f"g{node}"}
        if parent is not None:
            payload["parent_node_id"] = str(n(parent))
        self.add("proof.goal.created", payload, proof_node_id=n(node))
        return self

    def expand(
        self, expansion: int, goal: int, step: int | None = None, kind: str = "TACTIC"
    ) -> "Search":
        payload = {
            "expansion_id": str(n(expansion)),
            "goal_node_id": str(n(goal)),
            "action_kind": kind,
            "action": f"t{expansion}",
            "step_id": None if step is None else str(n(step)),
        }
        self.add("proof.expansion.created", payload)
        return self

    def split(self, expansion: int, goal: int, *subgoals: int, kind: str = "TACTIC") -> "Search":
        self.expand(expansion, goal, kind=kind)
        for subgoal in subgoals:
            self.goal(subgoal, expansion)
        return self

    def check_split(self, expansion: int, *subgoals: int) -> "Search":
        payload = {
            "expansion_id": str(n(expansion)),
            "subgoal_node_ids": [str(n(s)) for s in subgoals],
            "verification_result_id": str(uuid4()),
        }
        self.add("proof.expansion.checked", payload)
        return self

    def propose(self, step: int, goal: int) -> "Search":
        self.add("proof.step.proposed", step_proposed(n(step), n(900)), proof_node_id=n(goal))
        return self

    def accept(self, step: int) -> "Search":
        payload = {"step_id": str(n(step)), "state_after_fingerprint": None}
        self.add("proof.step.accepted", payload)
        return self

    def verify(self, step: int) -> "Search":
        self.add("proof.step.verified", step_verified(n(step), uuid4()))
        return self

    def reject(self, step: int) -> "Search":
        self.add("proof.step.rejected", step_rejected(n(step)))
        return self

    def abandon(self, goal: int, failed: int) -> "Search":
        payload = {
            "proof_node_id": str(n(goal)),
            "failed_node_id": str(n(failed)),
            "reason": "a sibling subgoal failed",
        }
        self.add("proof.goal.abandoned", payload)
        return self

    def lemma(self, lemma: int, *, announce: bool = False) -> "Search":
        if announce:
            self.add("lemma.discovered", {"lemma_id": str(n(lemma)), "name": f"l{lemma}"})
        else:
            payload = {"lemma_id": str(n(lemma)), "verification_result_id": str(uuid4())}
            self.add("lemma.verified", payload)
        return self

    def relate(self, relation: str, source: int, target: int) -> "Search":
        payload = {
            "relation": relation,
            "source_id": str(n(source)),
            "target_node_id": str(n(target)),
        }
        self.add("proof.relation.added", payload)
        return self

    def refute(self, counterexample: int, goal: int, status: str = "VERIFIED") -> "Search":
        self.relate("REFUTES", counterexample, goal)
        payload = {
            "counterexample_id": str(n(counterexample)),
            "verification_status": status,
            "verification_result_id": str(uuid4()),
        }
        self.add("counterexample.checked", payload)
        return self

    def complete(self) -> "Search":
        payload = {"attempt_id": str(uuid4()), "verification_result_id": str(uuid4())}
        self.add("proof.completed", payload)
        return self

    def solve(self, goal: int) -> "Search":
        """Close ``goal`` with a verified step of an expansion of its own."""
        return self.expand(goal + 500, goal, step=goal + 700).verify(goal + 700)

    @property
    def value(self) -> float:
        progress = VerifiedProgress()
        for event in self.events:
            progress.apply(event)
        return progress.value()


def test_unverified_proposals_do_not_raise_the_metric() -> None:
    search = Search().goal(1).split(10, 1, 2, 3)
    search.propose(20, 2).accept(20).propose(21, 3).accept(21).expand(11, 1, step=22)
    search.propose(23, 1).reject(23)
    assert search.value == 0.0
    assert search.verify(20).value == 0.5
    assert search.verify(21).value > 0.5


def test_more_open_subgoals_do_not_lower_the_metric() -> None:
    small = Search().goal(1).split(10, 1, 2, 3).solve(2)
    large = Search().goal(1).split(10, 1, 2, *range(100, 150)).solve(2)
    assert small.value == large.value == 0.5
    # Neither do a further split of an open subgoal and another alternative for the root.
    assert small.split(11, 3, 4, 5, 6).split(12, 1, 7, 8, 9).value == 0.5


def test_each_level_halves_the_contribution() -> None:
    search = Search().goal(1).split(10, 1, 2, 3).split(11, 2, 4, 5).solve(4)
    assert search.value == 0.25
    assert search.solve(5).value == 0.375  # nothing checked that 4 and 5 make up 2
    assert search.solve(2).value == 0.5


def test_many_verified_subgoals_never_reach_one_without_a_proof() -> None:
    search = Search().goal(1).split(10, 1, *range(100, 180), 2)
    for subgoal in range(100, 180):
        search.solve(subgoal)
    assert search.value == BELOW_PROOF < 1.0


def test_a_finer_decomposition_is_not_worse_when_a_subgoal_fails() -> None:
    """The search gives up the open siblings of a failed subgoal, and a finer split has more."""
    coarse = Search().goal(1).split(10, 1, 2, 3).solve(2).expand(11, 3, step=30).reject(30)
    fine = Search().goal(1).split(10, 1, 2, 3, 4, 5).solve(2).expand(11, 3, step=30).reject(30)
    fine.abandon(4, 10).abandon(5, 10)
    assert coarse.value == fine.value == 0.5


@pytest.mark.parametrize("checked", [False, True])
def test_proven_subgoals_are_no_proof_of_the_goal_above(checked: bool) -> None:
    """The metric waits for a verdict on the goal itself, even above a checked split."""
    search = Search().goal(1).split(10, 1, 2, 3).solve(2)
    if checked:
        search.check_split(10, 2, 3)
    search.solve(3)
    assert search.value == 0.75
    assert search.complete().value == 1.0


def test_a_step_on_the_goal_and_a_completed_proof_count_as_proof() -> None:
    assert Search().goal(1).propose(20, 1).verify(20).value == 1.0
    assert Search().complete().value == 1.0
    assert Search().value == 0.0


def test_parts_checked_as_lemmas_count_but_do_not_close_the_goal_above() -> None:
    """The induction agent checks base case and step on their own (F-07.07)."""
    search = Search().goal(1).split(10, 1, 2, 3).lemma(2, announce=True).lemma(3, announce=True)
    assert search.value == 0.0
    assert search.lemma(2).value == 0.5
    assert search.lemma(3).value == 0.75
    # A lemma named by its step counts at the node the step was proposed at.
    assert Search().goal(1).split(10, 1, 2, 3).propose(20, 2).lemma(20).value == 0.5


@pytest.mark.parametrize("announce", [True, False])
def test_a_free_lemma_is_no_progress_of_the_target(announce: bool) -> None:
    search = Search().goal(1).goal(2)
    if announce:
        search.lemma(2, announce=True)
    assert search.lemma(2).value == 0.0


def test_a_dependency_does_not_turn_a_checked_lemma_into_the_target() -> None:
    search = Search().goal(1).goal(2).split(10, 2, 3, 4).solve(3).lemma(2).goal(5)
    assert search.value == 0.0
    assert search.relate("DEPENDS_ON", 2, 5).value == 0.0


def test_dead_expansions_count_nothing_and_the_best_alternative_wins() -> None:
    search = Search().goal(1).split(10, 1, 2, 3).solve(2).split(11, 1, 4, 5).split(12, 4, 6, 7)
    search.solve(6)
    assert search.value == 0.5
    assert search.refute(50, 3, status="REJECTED").value == 0.5  # evidence is no verdict
    assert search.refute(51, 3).value == 0.25
    assert search.abandon(5, 11).value == 0.25  # giving up is no verdict
    assert search.refute(52, 1).value == 0.0


def test_a_closed_goal_that_was_given_up_stays_verified() -> None:
    search = Search().goal(1).split(10, 1, 2, 3).solve(2).abandon(2, 10)
    assert search.value == 0.5


def test_a_new_alternative_for_a_failed_goal_raises_nothing() -> None:
    search = Search().goal(1).split(10, 1, 2, 3).solve(2).expand(11, 3, step=30).reject(30)
    before = search.value
    assert search.expand(12, 3, step=31).value == before == 0.5


def test_an_open_dependency_holds_the_value_back() -> None:
    search = Search().goal(1).split(10, 1, 2, 3).goal(4).lemma(4, announce=True)
    search.solve(2).relate("DEPENDS_ON", 2, 4)
    assert search.value == 0.0
    assert search.lemma(4).value == 0.5
    on_expansion = Search().goal(1).goal(4).lemma(4, announce=True).expand(10, 1, step=30)
    on_expansion.relate("DEPENDS_ON", 10, 4).verify(30)
    assert on_expansion.value == 0.0
    assert on_expansion.lemma(4).value == 1.0


def test_a_dependency_cycle_confirms_nothing() -> None:
    search = Search().goal(1).split(10, 1, 2, 3, 4)
    search.relate("DEPENDS_ON", 2, 3).relate("DEPENDS_ON", 3, 2).solve(2).solve(3)
    assert search.value == 0.0


def random_search(seed: int) -> Search:
    """A random history of every event kind the metric reads, in any legal order."""
    rng = random.Random(seed)
    # The second root is no lemma until the history says so.
    search = Search().goal(1).goal(2)
    goals, expansions, steps, following = [1, 2], [], [], 2
    for _ in range(60):
        [kind] = rng.choices(
            ["split", "step", "verdict", "lemma", "abandon", "relate", "refute", "complete"],
            weights=[4, 6, 6, 1, 1, 1, 1, 0.02],
        )
        # A step at a root would end most histories at once.
        goal = rng.choice(goals[2:] if len(goals) > 2 and rng.random() < 0.9 else goals)
        following += 10
        if kind == "split":
            children = [following + i for i in range(1, rng.randint(2, 4))]
            search.split(following, goal, *children)
            goals += children
            expansions.append(following)
        elif kind == "step":
            search.expand(following, goal, step=following + 1).propose(following + 2, goal)
            steps += [following + 1, following + 2]
            expansions.append(following)
        elif kind == "verdict" and steps:
            step = steps.pop(rng.randrange(len(steps)))
            search.verify(step) if rng.random() < 0.6 else search.reject(step)
        elif kind == "lemma":
            search.lemma(goal, announce=rng.random() < 0.5)
        elif kind == "abandon" and expansions:
            search.abandon(goal, rng.choice(expansions))
        elif kind == "relate":
            search.relate("DEPENDS_ON", rng.choice(goals + expansions), rng.choice(goals))
        elif kind == "refute" and goal != 1:
            search.refute(following, goal)
        elif kind == "complete":
            search.complete()
    return search


@pytest.mark.parametrize("seed", range(60))
def test_only_a_verdict_ever_raises_the_metric(seed: int) -> None:
    search = random_search(seed)
    progress, before = VerifiedProgress(), 0.0
    for event in search.events:
        progress.apply(event)
        after = progress.value()
        assert 0.0 <= after <= 1.0
        assert after <= before or event.type in VERDICTS, event.type
        before = after


def test_random_searches_exercise_the_metric() -> None:
    values = {random_search(seed).value for seed in range(60)}
    assert 0.0 in values and 1.0 in values and len(values) > 5


def test_run_metrics_carry_the_value_per_run() -> None:
    first, second = Search().goal(1).split(10, 1, 2, 3).solve(2), Search().goal(1)
    metrics = rebuild_run_metrics([*first.events, *second.events]).state()
    assert metrics[first.run_id].verified_progress == 0.5
    assert metrics[second.run_id].verified_progress == 0.0
    # One goal more is open after the split, the value rises nevertheless.
    assert metrics[first.run_id].open_obligations > metrics[second.run_id].open_obligations


def test_validation_replays_generated_and_recorded_histories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(validation, "CONDITIONS", CONDITIONS[-1:])
    monkeypatch.setattr(validation, "METHODS", ("MCTS",))
    monkeypatch.setattr(validation, "WORKERS", 1)
    proven = Search().goal(1).propose(20, 1).verify(20)
    proven.complete()
    source = tmp_path / "events.jsonl"
    source.write_text("\n".join(e.model_dump_json() for e in proven.events), "utf-8")
    out = tmp_path / "out"
    assert validation.main(["--problems", "3", "--recorded", str(source), "--out", str(out)]) == 0
    report = json.loads((out / "report.json").read_text("utf-8"))
    assert report["histories"] == 3 and report["groups"][0]["method"] == "MCTS"
    assert report["recorded"] == {
        "runs": 1,
        "events": 4,
        "solved": 1,
        "with_subgoals": 0,
        "raised_without_verdict": 0,
        "one_without_proof": 0,
        "proof_without_one": 0,
    }


class _Eager(VerifiedProgress):
    """A broken metric that takes every opened goal for progress."""

    def value(self, level_weight: float = 0.5) -> float:
        return min(1.0, len(self._graph.goals) / 3)


def test_validation_detects_broken_promises(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[EventEnvelope] = Search().goal(1).split(10, 1, 2, 3).solve(2).events
    sound = validation.replay(events, solved=False)
    assert (sound.raised_without_verdict, sound.one_without_proof, sound.proven) == (0, 0, False)
    monkeypatch.setattr(validation, "VerifiedProgress", _Eager)
    broken = validation.replay(events, solved=False)
    assert broken.raised_without_verdict == 1
    assert broken.one_without_proof == 1


def test_validation_knows_when_a_target_was_checked() -> None:
    assert validation.replay(Search().goal(1).solve(1).events, solved=True).proven
    assert validation.replay(Search().goal(1).propose(20, 1).verify(20).events, True).proven
    parts = Search().goal(1).split(10, 1, 2).solve(2)
    assert not validation.replay(parts.events, solved=True).proven
    assert validation.replay(parts.complete().events, solved=True).proven


def test_validation_counts_open_goals_as_neither_expanded_nor_given_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(validation, "AT", 2)
    search = Search().goal(1).split(10, 1, 2, 3, 4, 5).expand(11, 2, step=30).reject(30)
    search.abandon(3, 10).expand(12, 4, step=31)
    at = validation.replay(search.events, solved=False).at
    assert at is not None and at["fewer open goals"] == -2.0  # 4 and 5


def test_auc_counts_ties_half_and_needs_both_kinds() -> None:
    assert validation.auc([1.0, 0.0], [0.0]) == 0.75
    assert validation.auc([], [0.0]) is None
