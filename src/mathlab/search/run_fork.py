"""Search state of a source run up to a fork point (UI §9.3, §10.1; F-19.11).

A fork from ``POST /runs/{run_id}/fork`` with a ``sequence`` continues the source's proof search
instead of starting it afresh. ``fork_state`` reads the source's events up to that sequence and
returns

* the graph events the fork writes into its own log, with the source's node IDs, so the fork's
  proof graph shows the source's nodes up to the fork point. The source run is only read;
* the open goals and the tree of the source's main search, from which the search agent continues;
* the iterations charged per goal and the proposals made, so the fork keeps the source's budget
  consumption.

Copied are ``proof.goal.created``, ``proof.expansion.created``, ``proof.goal.abandoned``,
``proof.node.assessed``, ``proof.relation.added``, ``proof.step.proposed`` and
``proof.step.rejected``, the graph events a search agent may write itself. A copied proposal keeps
the source's ``attempt_id``, so it stays attributed to the attempt that made it.
``proof.step.verified`` and ``proof.expansion.checked`` are never copied: only the verification
backend sets ``VERIFIED`` (WORKFLOW invariant "no VERIFIED without proof"). A source with one of
them up to the fork point is refused with ``VerifiedPrefixError``: after a verified step its search
has ended with an accepted proof, and a split without its check could no longer close its goal.
Checked counterexamples are verification events as well and are not copied.

The frontier follows the search agent: a goal stays open until an expansion gives it subgoals or
it is abandoned; a rejected step puts its goal back. Rejected steps are not marked failed in the
tree, as the agent does not record them there either; only abandoned goals are.
"""

from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    Payload,
    ProofExpansionCreated,
    ProofGoalAbandoned,
    ProofGoalCreated,
    ProofStepProposed,
    validate_payload,
)
from mathlab.search.search_checkpoint import OpenGoal, SearchTree

COPIED = frozenset(
    {
        "proof.goal.created",
        "proof.expansion.created",
        "proof.goal.abandoned",
        "proof.node.assessed",
        "proof.relation.added",
        "proof.step.proposed",
        "proof.step.rejected",
    }
)
"""Event types a fork takes over from its source."""


class VerifiedPrefixError(ValueError):
    """The source has a verified step or a checked split up to the fork point."""


class CopiedEvent(BaseModel):
    """A source event the fork writes again, on the same proof node."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    type: str
    payload: Payload
    proof_node_id: UUID | None


class ForkState(BaseModel):
    """What a fork takes over from its source up to ``sequence``."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    source_run_id: UUID
    sequence: int
    events: tuple[CopiedEvent, ...]
    root_id: UUID | None
    """Root goal of the source's main search; ``None`` if it had not started by ``sequence``."""
    frontier: tuple[OpenGoal, ...]
    tree: SearchTree
    steps: int
    """Expansions of the main search."""
    charged: dict[UUID, int]
    """Iterations charged per goal of the main search."""
    proposals: int
    """Proposals of the source's attempt."""
    next_order: int


def fork_state(source: list[EventEnvelope], sequence: int, attempt_id: UUID | None) -> ForkState:
    """The search state of ``source`` after event ``sequence``.

    ``attempt_id`` is the source's attempt; its ``proof.step.proposed`` events count as spent
    proposals.

    Raises:
        VerifiedPrefixError: If a step was verified or a split checked up to ``sequence``.
    """
    prefix = sorted((e for e in source if e.sequence <= sequence), key=lambda e: e.sequence)
    if any(e.type == "proof.step.verified" for e in prefix):
        raise VerifiedPrefixError(
            f"has a verified step up to sequence {sequence}; "
            "its search ended with an accepted proof"
        )
    if any(e.type == "proof.expansion.checked" for e in prefix):
        raise VerifiedPrefixError(
            f"has a checked split up to sequence {sequence}, which a fork cannot take over"
        )
    run_ids = {e.run_id for e in source}
    if len(run_ids) != 1:
        raise ValueError(f"events of {len(run_ids)} runs, expected one")
    copied: list[CopiedEvent] = []
    goals: dict[UUID, ProofGoalCreated] = {}
    expansions: dict[UUID, ProofExpansionCreated] = {}
    abandoned: set[UUID] = set()
    proposals = 0
    for event in prefix:
        if event.type not in COPIED:
            continue
        payload = validate_payload(event)
        if isinstance(payload, ProofStepProposed):
            proposals += payload.attempt_id == attempt_id
        copied.append(
            CopiedEvent(type=event.type, payload=payload, proof_node_id=event.proof_node_id)
        )
        if isinstance(payload, ProofGoalCreated):
            goals[payload.proof_node_id] = payload
        elif isinstance(payload, ProofExpansionCreated):
            expansions[payload.expansion_id] = payload
        elif isinstance(payload, ProofGoalAbandoned):
            abandoned.add(payload.proof_node_id)
    # The first root is the start task's search; later roots belong to branch tasks.
    root = next((g for g in goals.values() if g.parent_node_id is None), None)
    alternatives: dict[UUID, list[UUID]] = {}
    for e in expansions.values():
        alternatives.setdefault(e.goal_node_id, []).append(e.expansion_id)
    goal_parent = {
        g.proof_node_id: g.parent_node_id
        for g in goals.values()
        if g.parent_node_id is not None and g.parent_node_id in expansions
    }
    has_subgoals = {expansions[p].goal_node_id for p in goal_parent.values() if p in expansions}
    frontier: list[OpenGoal] = []
    main: set[UUID] = set()
    for order, goal in enumerate(goals.values()):
        path = _path(goal.proof_node_id, goal_parent, expansions)
        if root is None or (path[0][0] if path else goal.proof_node_id) != root.proof_node_id:
            continue
        main.add(goal.proof_node_id)
        if goal.proof_node_id in abandoned or goal.proof_node_id in has_subgoals:
            continue
        frontier.append(
            OpenGoal(
                node_id=goal.proof_node_id,
                goal=goal.goal,
                depth=len(path),
                order=order,
                ancestors=tuple(g for g, _ in path),
                expansions=tuple(x for _, x in path),
            )
        )
    charged: dict[UUID, int] = {}
    for e in expansions.values():
        if e.goal_node_id in main:
            charged[e.goal_node_id] = charged.get(e.goal_node_id, 0) + 1
    return ForkState(
        source_run_id=run_ids.pop(),
        sequence=sequence,
        events=tuple(copied),
        root_id=None if root is None else root.proof_node_id,
        frontier=tuple(frontier),
        tree=SearchTree(
            alternatives={g: tuple(x) for g, x in alternatives.items() if g in main},
            expansion_goal={
                x: e.goal_node_id for x, e in expansions.items() if e.goal_node_id in main
            },
            goal_parent={g: p for g, p in goal_parent.items() if g in main},
            failed=frozenset(abandoned & main),
        ),
        steps=sum(charged.values()),
        charged=charged,
        proposals=proposals,
        next_order=max(len(goals), 1),
    )


def _path(
    goal: UUID, goal_parent: dict[UUID, UUID], expansions: dict[UUID, ProofExpansionCreated]
) -> list[tuple[UUID, UUID]]:
    """Goal and expansion pairs from the root down to ``goal``, root first."""
    path: list[tuple[UUID, UUID]] = []
    seen = {goal}
    while (expansion := goal_parent.get(goal)) is not None:
        goal = expansions[expansion].goal_node_id
        if goal in seen:  # a malformed log with a cycle; stop instead of looping
            break
        seen.add(goal)
        path.append((goal, expansion))
    return path[::-1]
