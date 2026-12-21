"""Repair and strategy change after a failed check (ARCH §7.2 step 5, §9.3; F-08.07).

The failure catalogue (F-09.03) gives every failure class one ``Reaction``. This module turns
the reaction into what a proving agent does next:

``REPAIR``
    Ask the model again with the checker's message (Kimina-style repair, ARCH §2.1). Used for
    errors in the proof text itself: syntax, types, an inference Lean does not accept, and
    unclassified output.
``RETRIEVE_LEMMA``
    A needed lemma is missing; the goal goes to lemma retrieval or generation (F-07.11).
``CHANGE_STRATEGY``
    The approach is exhausted, circular or too expensive; another strategy takes over.
``ABORT``
    Retrying cannot help: the conjecture is refuted or the formalisation is wrong. The goal
    goes back to statement work, not to more proof attempts.

Repairs are limited: once ``max_repairs`` repairs were spent, a ``REPAIR`` becomes
``CHANGE_STRATEGY``. Nothing here changes a verification status.
"""

from dataclasses import dataclass
from enum import Enum

from mathlab.core.failures import REACTIONS, FailureClass, Reaction


class Response(Enum):
    """What the agent does after a failed check."""

    REPAIR = "REPAIR"
    RETRIEVE_LEMMA = "RETRIEVE_LEMMA"
    CHANGE_STRATEGY = "CHANGE_STRATEGY"
    ABORT = "ABORT"


RESPONSES: dict[Reaction, Response] = {
    Reaction.FIX_GENERATION: Response.REPAIR,
    Reaction.INSPECT_STATEMENT_AND_TYPES: Response.REPAIR,
    Reaction.REVERT_STEP: Response.REPAIR,
    Reaction.REVIEW_MANUALLY: Response.REPAIR,
    Reaction.RETRIEVE_OR_GENERATE_LEMMA: Response.RETRIEVE_LEMMA,
    Reaction.MARK_REMAINING_ALTERNATIVES: Response.CHANGE_STRATEGY,
    Reaction.CHECK_DEPENDENCY_GRAPH: Response.CHANGE_STRATEGY,
    Reaction.ADJUST_BUDGET_OR_STRATEGY: Response.CHANGE_STRATEGY,
    Reaction.CORRECT_CONDITIONS: Response.ABORT,
    Reaction.CHECK_FORMULATION: Response.ABORT,
}

NEXT_ACTIONS: dict[Response, str] = {
    Response.REPAIR: "repair proof",
    Response.RETRIEVE_LEMMA: "retrieve or generate lemma",
    Response.CHANGE_STRATEGY: "change strategy",
    Response.ABORT: "check statement",
}
"""``recommended_next_action`` of the agent result per response."""


@dataclass(frozen=True)
class Decision:
    failure_class: FailureClass
    response: Response

    @property
    def next_action(self) -> str:
        return NEXT_ACTIONS[self.response]


def decide(failure_class: FailureClass, repairs_done: int, max_repairs: int) -> Decision:
    """The response to ``failure_class`` after ``repairs_done`` of ``max_repairs`` repairs."""
    if max_repairs < 0 or repairs_done < 0:
        raise ValueError("repair counts must not be negative")
    response = RESPONSES[REACTIONS[failure_class]]
    if response is Response.REPAIR and repairs_done >= max_repairs:
        response = Response.CHANGE_STRATEGY
    return Decision(failure_class, response)


__all__ = ["NEXT_ACTIONS", "RESPONSES", "Decision", "Response", "decide"]
