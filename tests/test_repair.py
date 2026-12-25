"""Repair and strategy change after a failed check (F-08.07).

The generator side is tested in ``test_tactic_generator.py``.
"""

import pytest

from mathlab.agents.repair import NEXT_ACTIONS, RESPONSES, Response, decide
from mathlab.core.failures import REACTIONS, FailureClass


def test_every_failure_class_has_a_response() -> None:
    assert set(RESPONSES) == set(REACTIONS.values())
    assert set(NEXT_ACTIONS) == set(Response)
    expected = {
        FailureClass.SYNTAX_ERROR: Response.REPAIR,
        FailureClass.TYPE_ERROR: Response.REPAIR,
        FailureClass.INVALID_INFERENCE: Response.REPAIR,
        FailureClass.UNCLASSIFIED: Response.REPAIR,
        FailureClass.MISSING_LEMMA: Response.RETRIEVE_LEMMA,
        FailureClass.SEARCH_EXHAUSTED: Response.CHANGE_STRATEGY,
        FailureClass.CIRCULAR_DEPENDENCY: Response.CHANGE_STRATEGY,
        FailureClass.RESOURCE_EXHAUSTION: Response.CHANGE_STRATEGY,
        FailureClass.COUNTEREXAMPLE_FOUND: Response.ABORT,
        FailureClass.SEMANTIC_MISMATCH: Response.ABORT,
    }
    assert {c: decide(c, 0, 2).response for c in FailureClass} == expected


def test_the_repair_limit_turns_a_repair_into_a_strategy_change() -> None:
    assert decide(FailureClass.SYNTAX_ERROR, 1, 2).response is Response.REPAIR
    assert decide(FailureClass.SYNTAX_ERROR, 2, 2).response is Response.CHANGE_STRATEGY
    assert decide(FailureClass.SYNTAX_ERROR, 0, 0).next_action == "change strategy"
    with pytest.raises(ValueError, match="negative"):
        decide(FailureClass.SYNTAX_ERROR, -1, 2)
