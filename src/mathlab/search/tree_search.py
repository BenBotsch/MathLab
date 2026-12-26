"""Monte-Carlo tree search and HyperTree Proof Search (ARCH §8.1, §2.1; F-08.09).

``TreeSearch`` chooses which open goal of a ``SearchSession`` to expand next. It descends the
AND-OR hypergraph from the root and picks at each goal the alternative with the highest PUCT
score ``Q + c * P * sqrt(N(goal)) / (1 + N(alternative))``: ``P`` is the prior of an
``ActionPolicy``, ``Q`` the mean value of earlier selections through the alternative, before the
first one the product of the value estimates of its subgoals.

The two methods differ at an AND node. ``HTPS`` descends into every unsolved subgoal, so one
selection is a partial proof tree whose open leaves are expanded one after the other and whose
value is the product over its leaves. ``MCTS`` follows a single path, into the subgoal with the
lowest value (the one most likely to sink the alternative).

A goal is solved when one alternative was verified by the checker and has only solved subgoals or
none. ``ProofHypergraph`` asks for the same evidence of an expansion (F-08.22); it also honours
``DEPENDS_ON`` and ``REFUTES`` edges, which a session does not write. This is bookkeeping of the
search and sets no verification status. Value and priors are estimates and no evidence either.

An alternative is only selected while all its subgoals can still be solved: a subgoal that was
expanded without giving an open alternative and is not in the frontier ends it. A blocked goal is
in the frontier, so it only waits. A split the checker did not make cannot solve its goal, so its
subgoals are not selected.
"""

import math
from collections.abc import Callable, Collection, Sequence
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Value = Callable[[str], float]
"""Estimate in ``0..1`` that a goal can be proven; deterministic for the same goal."""

ActionPolicy = Callable[[str, Sequence[str]], Sequence[float]]
"""``(goal, actions) -> weights``, one non-negative weight per action."""


class TreeMethod(StrEnum):
    MCTS = "MCTS"
    HTPS = "HTPS"


def uniform_policy(goal: str, actions: Sequence[str]) -> Sequence[float]:
    return [1.0] * len(actions)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Alternative(_Frozen):
    """One alternative the session wrote for a goal."""

    expansion_id: UUID
    action: str
    subgoals: tuple[tuple[UUID, str], ...] = ()
    verified: bool = False
    """The checker verified the step, or returned exactly these subgoals for the action."""


class GoalStats(_Frozen):
    value: float = Field(ge=0, le=1)
    visits: int = Field(default=0, ge=0)
    expansions: tuple[UUID, ...] = ()
    expanded: bool = False
    """Recorded at least once, possibly without any alternative."""


class EdgeStats(_Frozen):
    prior: float = Field(ge=0, le=1)
    subgoals: tuple[UUID, ...] = ()
    verified: bool = False
    visits: int = Field(default=0, ge=0)
    total: float = Field(default=0.0, ge=0)


class TreeSearchState(_Frozen):
    """The statistics of a tree search, part of the search checkpoint."""

    method: TreeMethod
    goals: dict[UUID, GoalStats] = Field(default_factory=dict)
    edges: dict[UUID, EdgeStats] = Field(default_factory=dict)
    chosen: dict[UUID, UUID] = Field(default_factory=dict)
    """Alternative per goal of the running selection."""
    pending: tuple[UUID, ...] = ()
    """Open leaves of the running selection that were not handed out yet."""


class TreeSearch:
    """Selection and backup over the tree one ``SearchSession`` builds."""

    def __init__(
        self,
        method: TreeMethod,
        *,
        value: Value,
        policy: ActionPolicy = uniform_policy,
        exploration: float = 1.0,
    ) -> None:
        if not (math.isfinite(exploration) and exploration >= 0):
            raise ValueError(f"exploration must be finite and not negative, got {exploration}")
        self.method = method
        self._value = value
        self._policy = policy
        self._exploration = exploration
        self._goals: dict[UUID, GoalStats] = {}
        self._edges: dict[UUID, EdgeStats] = {}
        self._chosen: dict[UUID, UUID] = {}
        self._pending: list[UUID] = []
        self._failed: Collection[UUID] = ()
        self._open: Collection[UUID] = ()
        """The frontier at the running selection, blocked goals included."""
        self._solved: set[UUID] = set()
        """Cache: a solved goal stays solved."""

    def state(self) -> TreeSearchState:
        return TreeSearchState(
            method=self.method,
            goals=dict(self._goals),
            edges=dict(self._edges),
            chosen=dict(self._chosen),
            pending=tuple(self._pending),
        )

    def load(self, state: TreeSearchState, failed: Collection[UUID]) -> None:
        """Restore the statistics of a checkpoint.

        Raises:
            ValueError: The checkpoint was written by the other method.
        """
        if state.method is not self.method:
            raise ValueError(f"checkpoint of {state.method}, this search is {self.method}")
        self._goals = dict(state.goals)
        self._edges = dict(state.edges)
        self._chosen = dict(state.chosen)
        self._pending = list(state.pending)
        self._failed = failed
        self._solved = set()

    def add_goal(self, node_id: UUID, goal: str) -> None:
        """Register a goal and estimate it once.

        Raises:
            ValueError: The estimate is outside ``0..1``.
        """
        if node_id not in self._goals:
            self._goals[node_id] = GoalStats(value=self._value(goal))

    def record(
        self,
        node_id: UUID,
        goal: str,
        alternatives: Sequence[Alternative],
        failed: Collection[UUID],
    ) -> None:
        """Add the alternatives of an expanded goal; backs up when the selection is complete.

        Raises:
            ValueError: The policy returned the wrong number of weights or a bad weight.
        """
        self._failed = failed
        self.add_goal(node_id, goal)
        priors = self._priors(goal, [a.action for a in alternatives])
        for alternative, prior in zip(alternatives, priors, strict=True):
            for child_id, child in alternative.subgoals:
                self.add_goal(child_id, child)
            self._edges[alternative.expansion_id] = EdgeStats(
                prior=prior,
                subgoals=tuple(child_id for child_id, _ in alternative.subgoals),
                verified=alternative.verified,
            )
        stats = self._goals[node_id]
        added = tuple(a.expansion_id for a in alternatives)
        self._goals[node_id] = stats.model_copy(
            update={"expansions": stats.expansions + added, "expanded": True}
        )
        if not self._pending:
            self._backup()

    def select(
        self,
        root_id: UUID,
        free: Collection[UUID],
        failed: Collection[UUID],
        frontier: Collection[UUID],
    ) -> UUID | None:
        """The next of the ``free`` goals to expand; ``None`` if none can help the root.

        ``frontier`` holds all open goals, ``free`` those of them that may be taken now.
        """
        self._failed = failed
        self._open = frontier
        self._pending = [g for g in self._pending if g in free and g not in failed]
        if not self._pending:
            self._backup()
            if not self._reachable(root_id, free):
                return None
            self._pending = self._descend(root_id, free)
        return self._pending.pop(0)

    def solved(self, node_id: UUID) -> bool:
        if node_id in self._solved:
            return True
        stats = self._goals.get(node_id)
        if stats is None or not any(self._edge_solved(e) for e in stats.expansions):
            return False
        self._solved.add(node_id)
        return True

    def _priors(self, goal: str, actions: list[str]) -> list[float]:
        if not actions:
            return []
        weights = list(self._policy(goal, actions))
        if len(weights) != len(actions) or not all(math.isfinite(w) and w >= 0 for w in weights):
            raise ValueError(
                f"the policy must give one finite weight >= 0 per action, got {weights}"
            )
        total = sum(weights)
        if total == 0:
            return [1 / len(actions)] * len(actions)
        return [w / total for w in weights]

    def _edge_solved(self, expansion_id: UUID) -> bool:
        edge = self._edges[expansion_id]
        return edge.verified and all(self.solved(g) for g in edge.subgoals)

    def _goal_value(self, node_id: UUID) -> float:
        if self.solved(node_id):
            return 1.0
        if node_id in self._failed:
            return 0.0
        stats = self._goals[node_id]
        if not stats.expansions:
            return stats.value
        return max(self._edge_value(node_id, e) for e in stats.expansions)

    def _edge_value(self, node_id: UUID, expansion_id: UUID) -> float:
        if self._edge_solved(expansion_id):
            return 1.0
        if expansion_id in self._failed:
            return 0.0
        edge = self._edges[expansion_id]
        if not edge.verified:
            # A step or split without a check says nothing new about its goal.
            return self._goals[node_id].value
        return math.prod(self._goal_value(g) for g in edge.subgoals)

    def _reachable(self, node_id: UUID, free: Collection[UUID]) -> bool:
        """An unsolved goal with an open leaf at or below it."""
        if node_id in self._failed or self.solved(node_id):
            return False
        if node_id in free:
            return True
        stats = self._goals.get(node_id)
        return stats is not None and any(self._edge_reachable(e, free) for e in stats.expansions)

    def _edge_reachable(self, expansion_id: UUID, free: Collection[UUID]) -> bool:
        if expansion_id in self._failed or self._edge_solved(expansion_id):
            return False
        edge = self._edges[expansion_id]
        if not edge.verified or not all(self._completable(g) for g in edge.subgoals):
            return False
        return any(self._reachable(g, free) for g in edge.subgoals)

    def _completable(self, node_id: UUID) -> bool:
        """The goal is solved or can still become so."""
        if self.solved(node_id):
            return True
        if node_id in self._failed:
            return False
        stats = self._goals[node_id]
        if node_id in self._open or not stats.expanded:
            return True
        return any(
            e not in self._failed
            and self._edges[e].verified
            and all(self._completable(g) for g in self._edges[e].subgoals)
            for e in stats.expansions
        )

    def _score(self, node_id: UUID, expansion_id: UUID) -> float:
        edge = self._edges[expansion_id]
        q = edge.total / edge.visits if edge.visits else self._edge_value(node_id, expansion_id)
        visits = max(self._goals[node_id].visits, 1)
        return q + self._exploration * edge.prior * math.sqrt(visits) / (1 + edge.visits)

    def _descend(self, node_id: UUID, free: Collection[UUID]) -> list[UUID]:
        """Open leaves of the selection below a reachable goal; records the chosen edges."""
        if node_id in free:
            return [node_id]
        options = [e for e in self._goals[node_id].expansions if self._edge_reachable(e, free)]
        best = max(options, key=lambda e: self._score(node_id, e))
        self._chosen[node_id] = best
        children = [g for g in self._edges[best].subgoals if self._reachable(g, free)]
        if self.method is TreeMethod.MCTS:
            children = [min(children, key=self._goal_value)]
        return [leaf for child in children for leaf in self._descend(child, free)]

    def _backup(self) -> None:
        """Count the finished selection and add its value to every chosen alternative."""
        updates: dict[UUID, float] = {}

        def tree_value(node_id: UUID) -> float:
            expansion_id = self._chosen.get(node_id)
            if expansion_id is None or self.solved(node_id) or node_id in self._failed:
                return self._goal_value(node_id)
            edge = self._edges[expansion_id]
            if self._edge_solved(expansion_id):
                return 1.0
            if expansion_id in self._failed:
                return 0.0
            return math.prod(tree_value(g) for g in edge.subgoals)

        for node_id, expansion_id in self._chosen.items():
            edge = self._edges[expansion_id]
            if self._edge_solved(expansion_id):
                updates[expansion_id] = 1.0
            elif expansion_id in self._failed:
                updates[expansion_id] = 0.0
            else:
                updates[expansion_id] = math.prod(tree_value(g) for g in edge.subgoals)
            stats = self._goals[node_id]
            self._goals[node_id] = stats.model_copy(update={"visits": stats.visits + 1})
        for expansion_id, value in updates.items():
            edge = self._edges[expansion_id]
            self._edges[expansion_id] = edge.model_copy(
                update={"visits": edge.visits + 1, "total": edge.total + value}
            )
        self._chosen = {}


__all__ = [
    "ActionPolicy",
    "Alternative",
    "EdgeStats",
    "GoalStats",
    "TreeMethod",
    "TreeSearch",
    "TreeSearchState",
    "Value",
    "uniform_policy",
]
