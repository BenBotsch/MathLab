"""The open goals in the step events (F-17.12)."""

import asyncio
import json
import random
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from mathlab.benchmarks.golden_suite import confirm_task, prepare_run
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    ProofStepProposed,
    ProofStepRejected,
    ProofStepVerified,
    validate_payload,
)
from mathlab.core.state_snapshot import SnapshotGoal, StateSnapshot, content_fingerprint
from mathlab.model_adapter import FakeModelAdapter
from mathlab.orchestrator import Orchestrator
from mathlab.problems.golden import load_golden
from mathlab.search.proof_state import ActionKind, state_fingerprint
from mathlab.search.run_fork import fork_state
from mathlab.search.search_checkpoint import Outcome, SearchSession
from mathlab.search_budget import SearchBudgetController, SearchLimits
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.events import EventDraft
from test_golden_suite import SorryRejecting
from test_proof_graph import Log, n

NOW = datetime(2026, 12, 17, tzinfo=UTC)


def snapshot(*goals: tuple[int, str]) -> StateSnapshot:
    return StateSnapshot(goals=tuple(SnapshotGoal(proof_node_id=n(i), goal=g) for i, g in goals))


def test_the_fingerprint_comes_from_the_goal_texts_in_order() -> None:
    state = snapshot((1, "a = a"), (2, "b = b"))
    assert state.fingerprint == state_fingerprint(
        ("a = a", "b = b"), frozenset(), frozenset(), frozenset()
    )
    # Only the text counts, not the node; the order of the goals does.
    assert snapshot((7, "a = a"), (8, "b = b")).fingerprint == state.fingerprint
    assert snapshot((2, "b = b"), (1, "a = a")).fingerprint != state.fingerprint
    assert snapshot().fingerprint == content_fingerprint([])
    assert snapshot().fingerprint != state.fingerprint


def test_a_node_appears_once_and_a_goal_has_text() -> None:
    with pytest.raises(ValidationError, match="appears twice"):
        snapshot((1, "a = a"), (1, "b = b"))
    with pytest.raises(ValidationError):
        snapshot((1, ""))


def test_a_snapshot_survives_the_json_form_of_a_task_input() -> None:
    state = snapshot((1, "a = a"), (2, "b = b"))
    assert StateSnapshot.model_validate(state.model_dump(mode="json")) == state


def proposed(**fields: Any) -> ProofStepProposed:
    return ProofStepProposed(
        step_id=uuid4(),
        attempt_id=uuid4(),
        tactic="by simp",
        raw_response="",
        sources=(),
        library_references=(),
        **fields,
    )


def test_a_step_event_with_open_goals_carries_their_fingerprint() -> None:
    state = snapshot((1, "a = a"), (2, "b = b"))
    event = proposed(state_before_fingerprint=state.fingerprint, state_before=state)
    assert ProofStepProposed.model_validate_json(event.model_dump_json()) == event
    rejected = ProofStepRejected(
        step_id=uuid4(),
        failure_code=None,
        message="no",
        state_after_fingerprint=state.fingerprint,
        state_after=state,
    )
    assert ProofStepRejected.model_validate_json(rejected.model_dump_json()) == rejected
    verified = ProofStepVerified(
        step_id=uuid4(),
        verification_result_id=uuid4(),
        state_after_fingerprint=state.fingerprint,
        state_after=state,
    )
    assert ProofStepVerified.model_validate_json(verified.model_dump_json()) == verified


def test_a_fingerprint_that_is_not_the_one_of_the_goals_is_refused() -> None:
    state = snapshot((1, "a = a"))
    other = snapshot((1, "b = b")).fingerprint
    with pytest.raises(ValidationError, match="state_before_fingerprint"):
        proposed(state_before_fingerprint=other, state_before=state)
    with pytest.raises(ValidationError, match="state_after_fingerprint"):
        ProofStepRejected(
            step_id=uuid4(),
            failure_code=None,
            message="no",
            state_after_fingerprint=None,
            state_after=state,
        )
    with pytest.raises(ValidationError, match="state_after_fingerprint"):
        ProofStepVerified(
            step_id=uuid4(),
            verification_result_id=uuid4(),
            state_after_fingerprint=other,
            state_after=state,
        )


def test_older_step_events_without_open_goals_stay_valid() -> None:
    old = json.dumps(
        {
            "step_id": str(uuid4()),
            "attempt_id": str(uuid4()),
            "tactic": "by simp",
            "state_before_fingerprint": "s0",
            "raw_response": "",
            "sources": [],
            "library_references": [],
        }
    )
    assert ProofStepProposed.model_validate_json(old).state_before is None


def expander(goal: str, rng: random.Random) -> list[Outcome]:
    return [Outcome(action_kind=ActionKind.CASE_SPLIT, action="split", subgoals=("left", "right"))]


def test_the_open_state_is_the_frontier_and_the_goal_taken_from_it() -> None:
    session = SearchSession.start(
        "root",
        seed=1,
        limits=SearchLimits(max_iterations=10),
        expander=expander,
        emit=lambda *_: None,
    )
    root = session.take()
    assert root is not None
    assert [g.goal for g in session.open_state(root).goals] == ["root"]
    session.apply(root, expander(root.goal, random.Random(1)))
    first = session.take()
    assert first is not None
    # The goal taken is open until its step is decided; the creation order is kept.
    before = session.open_state(first)
    assert [g.goal for g in before.goals] == ["left", "right"]
    after = session.open_state()
    assert [g.goal for g in after.goals] == [g.goal for g in session.frontier]
    assert len(after.goals) == 1 and after.goals[0].proof_node_id != first.node_id


class Sink:
    def __init__(self) -> None:
        self.events: list[EventEnvelope] = []

    def append(self, draft: EventDraft) -> EventEnvelope:
        event = EventEnvelope(sequence=len(self.events) + 1, **draft.model_dump())
        validate_payload(event)
        self.events.append(event)
        return event

    def of(self, type_: str) -> list[dict[str, Any]]:
        return [e.payload for e in self.events if e.type == type_]


def goals_of(payload: dict[str, Any], key: str) -> list[tuple[str, str]]:
    return [(g["proof_node_id"], g["goal"]) for g in payload[key]["goals"]]


def test_a_search_with_two_open_goals_records_them_with_every_step(tmp_path: Path) -> None:
    """Acceptance criteria of F-17.12: untouched goals are in the state, text and fingerprint
    come from the same step event."""
    # The source run has split its root; goals g2 and g3 are open when the fork continues.
    # Only the root states the target, so the search works there (F-08.19).
    task = next(t for t in load_golden().tasks if t.id == "g08")
    target = confirm_task(task, NOW)
    log = (
        Log()
        .add("proof.goal.created", proof_node_id=n(1), goal=target.lean_code)
        .expand(10, 1)
        .goal(2, parent=10)
        .goal(3, parent=10)
    )
    fork = fork_state(log.events, sequence=len(log.events), attempt_id=None)
    search = SearchBudgetController(SearchLimits(max_iterations=5, branch_iterations=5))
    run, agents, start = prepare_run(
        "t",
        target,
        FakeModelAdapter(["by sorry", "by ring"]),
        SorryRejecting(),
        FileSystemArtifactStore(tmp_path / "artifacts"),
        AttemptBudget(model_calls=2, tokens=None, runtime_seconds=60),
        "fake",
        uuid4(),
        lambda: NOW,
        search=search,
        fork=fork,
    )
    sink = Sink()
    asyncio.run(
        Orchestrator(run, sink, agents, clock=lambda: NOW, search_budget=search).execute([start])
    )

    untouched = [(str(n(2)), "g2"), (str(n(3)), "g3")]
    open_goals = [(str(n(1)), target.lean_code), *untouched]
    first, second = sink.of("proof.step.proposed")
    (rejected,) = sink.of("proof.step.rejected")
    (verified,) = sink.of("proof.step.verified")
    assert rejected["step_id"] == first["step_id"] and verified["step_id"] == second["step_id"]

    # Before the first step all goals are open, in creation order.
    assert goals_of(first, "state_before") == open_goals
    # The rejected step changed nothing: the same goals, so the same fingerprint.
    assert goals_of(rejected, "state_after") == open_goals
    assert rejected["state_after_fingerprint"] == first["state_before_fingerprint"]
    # The goal is back in the frontier; the second step starts from the same goals.
    assert goals_of(second, "state_before") == open_goals
    assert second["state_before_fingerprint"] == first["state_before_fingerprint"]
    # The accepted proof closes the goal that was expanded and leaves the others untouched.
    assert _expanded(sink, second["step_id"]) == str(n(1))
    assert goals_of(verified, "state_after") == untouched
    for event in (first, second):
        assert event["state_before_fingerprint"] == state_fingerprint(
            tuple(g for _, g in open_goals), frozenset(), frozenset(), frozenset()
        )
    assert verified["state_after_fingerprint"] == state_fingerprint(
        tuple(g for _, g in untouched), frozenset(), frozenset(), frozenset()
    )


def _expanded(sink: Sink, step_id: str) -> str:
    [node] = [
        p["goal_node_id"] for p in sink.of("proof.expansion.created") if p["step_id"] == step_id
    ]
    return str(node)


def test_a_single_goal_search_closes_it(tmp_path: Path) -> None:
    task = next(t for t in load_golden().tasks if t.id == "g08")
    target = confirm_task(task, NOW)
    search = SearchBudgetController(SearchLimits(max_iterations=5, branch_iterations=5))
    run, agents, start = prepare_run(
        "t",
        target,
        FakeModelAdapter(["by ring"]),
        SorryRejecting(),
        FileSystemArtifactStore(tmp_path / "artifacts"),
        AttemptBudget(model_calls=2, tokens=None, runtime_seconds=60),
        "fake",
        uuid4(),
        lambda: NOW,
        search=search,
    )
    sink = Sink()
    asyncio.run(
        Orchestrator(run, sink, agents, clock=lambda: NOW, search_budget=search).execute([start])
    )
    (proposed_,) = sink.of("proof.step.proposed")
    (verified,) = sink.of("proof.step.verified")
    assert [g for _, g in goals_of(proposed_, "state_before")] == [task.lean_statement]
    assert verified["state_after"] == {"goals": []}
    assert verified["state_after_fingerprint"] == content_fingerprint([])
    assert verified["state_after_fingerprint"] != proposed_["state_before_fingerprint"]
