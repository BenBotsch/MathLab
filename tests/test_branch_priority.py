"""Search branch priorities and budget redistribution (F-20.03)."""

import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import BranchPrioritized, BudgetUpdated, validate_payload
from mathlab.core.run import BranchPriority
from mathlab.search.search_checkpoint import SearchSession
from mathlab.search_budget import (
    ControlAction,
    SearchBudgetController,
    SearchLimits,
    Signals,
    Usage,
)

A, B, C = UUID(int=1), UUID(int=2), UUID(int=3)


def controller(
    branch_iterations: int = 10,
) -> tuple[SearchBudgetController, list[BudgetUpdated | BranchPrioritized]]:
    events: list[BudgetUpdated | BranchPrioritized] = []
    limits = SearchLimits(max_iterations=1000, branch_iterations=branch_iterations)
    return SearchBudgetController(limits, events.append), events


def budget(allocation: tuple[object, ...]) -> dict[UUID, int]:
    return {a.branch_id: a.iterations for a in allocation}  # type: ignore[attr-defined]


def charged(c: SearchBudgetController, *branches: UUID) -> None:
    for b in branches:
        c.charge(b, Usage(iterations=1))


def test_raising_a_priority_moves_budget_from_the_siblings() -> None:
    c, events = controller()
    charged(c, A, B, C)
    payload = c.prioritize(A, BranchPriority.HIGH, "promising induction")
    assert budget(payload.old_budget) == {A: 10, B: 10, C: 10}
    assert budget(payload.new_budget) == {A: 15, B: 7, C: 7}
    assert payload.old_priority is BranchPriority.NORMAL
    assert payload.new_priority is BranchPriority.HIGH
    assert payload.reason == "promising induction"
    assert events[-1] == payload
    assert c.branch_limit(A) == 15 and c.branch_limit(B) == 7


def test_lowering_a_priority_gives_budget_to_the_siblings() -> None:
    c, _ = controller()
    charged(c, A, B)
    payload = c.prioritize(B, BranchPriority.LOW)
    assert budget(payload.new_budget) == {A: 13, B: 6}


def test_resetting_to_normal_restores_the_even_share() -> None:
    c, _ = controller()
    charged(c, A, B)
    c.prioritize(A, BranchPriority.HIGH)
    payload = c.prioritize(A, BranchPriority.NORMAL)
    assert budget(payload.new_budget) == {A: 10, B: 10}
    assert c.priority(A) is BranchPriority.NORMAL


def test_unchanged_priority_is_refused_without_event() -> None:
    c, events = controller()
    charged(c, A)
    before = len(events)
    with pytest.raises(ValueError, match="already has priority NORMAL"):
        c.prioritize(A, BranchPriority.NORMAL)
    assert len(events) == before


def test_branch_limit_decides_when_to_explore_wider() -> None:
    c, _ = controller(branch_iterations=4)
    charged(c, A, B)
    c.prioritize(A, BranchPriority.HIGH)
    charged(c, B, B)
    assert c.decide(B, Signals()).action is ControlAction.EXPLORE_WIDER
    charged(c, A, A, A)
    assert c.decide(A, Signals()).action is ControlAction.CONTINUE


def test_without_priorities_the_branch_limit_is_unchanged() -> None:
    c, _ = controller(branch_iterations=7)
    charged(c, A, B, C)
    assert [c.branch_limit(b) for b in (A, B, C, uuid4())] == [7, 7, 7, 7]


def test_priorities_survive_snapshot_and_restore() -> None:
    c, _ = controller()
    charged(c, A, B)
    c.prioritize(A, BranchPriority.HIGH)
    restored = SearchBudgetController.restore(
        type(c.snapshot()).model_validate_json(c.snapshot().model_dump_json())
    )
    assert restored.priority(A) is BranchPriority.HIGH
    assert restored.branch_limit(A) == c.branch_limit(A)


def test_redistribution_is_a_valid_catalogued_event() -> None:
    c, _ = controller()
    charged(c, A, B)
    payload = c.prioritize(B, BranchPriority.HIGH, "user")
    envelope = EventEnvelope(
        event_id=uuid4(),
        sequence=1,
        timestamp=datetime(2026, 12, 1, 12, tzinfo=UTC),
        type="branch.prioritized",
        schema_version=1,
        run_id=uuid4(),
        trace_id=uuid4(),
        payload=json.loads(payload.model_dump_json()),
    )
    assert validate_payload(envelope) == payload


def test_search_session_writes_the_redistribution_as_event() -> None:
    written: list[tuple[str, object]] = []
    session = SearchSession.start(
        "g",
        seed=1,
        limits=SearchLimits(max_iterations=10),
        expander=lambda goal, rng: [],
        emit=lambda type_, payload: written.append((type_, payload)),
    )
    session.budget.prioritize(A, BranchPriority.HIGH, "user")
    assert written[-1][0] == "branch.prioritized"
