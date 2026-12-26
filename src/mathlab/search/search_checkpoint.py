"""Checkpoint and resume of a proof search (ARCH §8.2, §19 phase 2; UI §10.1; F-08.05).

``SearchSession`` drives a seeded search over the AND-OR hypergraph of F-08.02. Each step takes
one open goal from the frontier, asks the ``Expander`` for its alternatives and writes them as
events: ``proof.expansion.created`` per alternative, ``proof.goal.created`` per subgoal,
``proof.expansion.checked`` for a split the checker made, and ``proof.step.verified`` or
``proof.step.rejected`` for leaves. The graph itself is never part of
the checkpoint; it is a projection of these events and is rebuilt from the log.

A ``SearchCheckpoint`` holds everything else a search needs to go on:

* the frontier (open goals in order),
* the state of the random generator, from which goal choice and all node ids are drawn,
* the step count and the budget controller state (F-08.04).

``pause()`` writes ``run.paused`` and returns the checkpoint; ``SearchSession.resume`` restores
it and writes ``run.resumed``. Because ids and choices come from the restored generator, a
paused and resumed search produces the same events, and therefore the same graph, as an
uninterrupted search with the same seed, provided the expander is deterministic for the same
goal and generator state. That is the contract of ``Expander``; a model adapter meets it with
its recorded replay (F-07.03), a checker with its cache (F-04.07).

Backtracking (F-08.06): the session keeps the tree of goals and expansions it wrote. A goal
fails when every alternative it was given has failed: a leaf the checker rejected, or an AND
node with a failed subgoal. Then the expansion above it fails as well, its subgoals still in the
frontier are removed and written as ``proof.goal.abandoned``, and the failure is propagated to
the goal above. The search goes on with the remaining alternatives in the frontier; the failed
and abandoned nodes stay in the graph. The tree is part of the checkpoint.

The next goal is chosen by a ``Strategy`` (F-08.03, ``mathlab.search.search_strategies``); the
strategy and the insertion counter are part of the checkpoint, the heuristic is passed again on
resume like the expander. ``run`` stops when the budget controller reports an exhausted budget
or when the ``until`` predicate holds, e.g. the root goal is ``VERIFIED`` in the graph.

Instead of the strategy, any ``SearchPolicy`` (F-01.04) can choose the next goal through
``take_ranked`` (F-08.12): the session sends the free part of the frontier with depth and
insertion order and a seed derived from its generator without advancing it, and expands the
first goal of the returned ranking. Like the expander and the heuristic, the policy is passed
again after a resume; a deterministic policy therefore keeps pause and resume deterministic.
``StrategyPolicy`` wraps the built-in strategies and ranks the same goal first as ``take``.

With a ``selector`` (``mathlab.search.tree_search.TreeSearch``; F-08.09) ``take`` leaves the
choice to Monte-Carlo tree search or HyperTree Proof Search over the written tree; the strategy
is not used then. ``take`` returns ``None`` once the root is solved or out of reach. The
statistics are part of the checkpoint, the selector is passed again on resume.

Solvability estimates (UI §4.2; F-08.17): with a ``SolvabilityEstimator`` the session writes
``proof.node.assessed`` the first time it expands a goal, naming the estimator and its basis,
and passes the same value to the budget controller (``assess``). The estimate is never
evidence: it changes no verification status and no epistemic level. Whether a goal was
assessed is kept by the controller and therefore survives a checkpoint.
"""

import math
import random
from collections.abc import Callable, Sequence
from typing import Literal, Protocol, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.contracts import (
    FrontierEntry,
    RequestContext,
    SearchPolicy,
    SelectRequest,
    call_engine,
)
from mathlab.core.event_types import (
    BranchPrioritized,
    BudgetUpdated,
    Payload,
    ProofExpansionChecked,
    ProofExpansionCreated,
    ProofGoalAbandoned,
    ProofGoalCreated,
    ProofNodeAssessed,
    ProofStepRejected,
    ProofStepVerified,
    RunPaused,
    RunResumed,
)
from mathlab.core.state_snapshot import SnapshotGoal, StateSnapshot
from mathlab.search.proof_state import ActionKind
from mathlab.search.search_strategies import Heuristic, Strategy, goal_size, pick
from mathlab.search.tree_search import Alternative, TreeSearch, TreeSearchState
from mathlab.search_budget import BudgetState, SearchBudgetController, SearchLimits, Usage

CHECKPOINT_FORMAT_VERSION = 1

Emit = Callable[[str, Payload], None]
"""``(event type, payload)``; in a run this appends to the event log."""


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Outcome(_Frozen):
    """One alternative for a goal.

    With ``subgoals`` the alternative is an AND node to be expanded further. If the checker
    returned exactly these subgoals, ``verification_result_id`` is that check, and proving them
    closes the goal. Without it the split is a proposal and never closes the goal (F-08.22).
    Without ``subgoals`` it is a leaf the checker has already decided: ``verification_result_id``
    for a verified step (no ``VERIFIED`` without a check result), ``rejection`` for a rejected
    one, neither for a step still waiting.
    """

    action_kind: ActionKind
    action: str = Field(min_length=1)
    subgoals: tuple[str, ...] = ()
    verification_result_id: UUID | None = None
    rejection: str | None = Field(default=None, min_length=1)


class Expander(Protocol):
    def __call__(self, goal: str, rng: random.Random) -> Sequence[Outcome]:
        """Alternatives for ``goal``; must depend only on ``goal`` and ``rng``."""
        ...


class SolvabilityEstimator(Protocol):
    """Estimates how solvable a goal is, in ``0..1``; deterministic for the same goal."""

    @property
    def name(self) -> str:
        """Who estimates, written as ``estimator``; includes a version."""
        ...

    @property
    def basis(self) -> Literal["MODEL_ESTIMATE", "HEURISTIC"]: ...

    def __call__(self, goal: str) -> float: ...


class GoalSizeEstimator:
    """Heuristic: a shorter goal is more likely solvable, ``exp(-size / scale)``.

    ``size`` is ``goal_size`` (symbols of the goal). The scale is an assumption, the source names
    no formula; the value only orders goals and feeds the budget rules, it is no probability.
    """

    basis: Literal["HEURISTIC"] = "HEURISTIC"

    def __init__(self, scale: float = 40.0) -> None:
        if scale <= 0:
            raise ValueError(f"scale must be positive, got {scale}")
        self._scale = scale

    @property
    def name(self) -> str:
        return f"goal-size-heuristic/1 (scale {self._scale:g})"

    def __call__(self, goal: str) -> float:
        return math.exp(-goal_size(goal) / self._scale)


class OpenGoal(_Frozen):
    node_id: UUID
    goal: str
    depth: int = Field(default=0, ge=0)
    """Expansions between the root and this goal."""
    order: int = Field(default=0, ge=0)
    """Insertion counter; breaks ties and orders depth- and breadth-first."""
    ancestors: tuple[UUID, ...] = ()
    """Goal nodes between the root and this goal, root first; an escalation of any of them
    blocks this goal (F-20.11). Empty in checkpoints written before F-20.11."""
    expansions: tuple[UUID, ...] = ()
    """Expansions between the root and this goal, root first; a failure of any of them makes
    this goal pointless (F-08.06). Empty in checkpoints written before F-08.06."""

    def within(self, blocked: Callable[[UUID], bool]) -> bool:
        """This goal or one of its ancestors is ``blocked``."""
        return blocked(self.node_id) or any(blocked(a) for a in self.ancestors)


class SearchTree(_Frozen):
    """The structure the session needs for backtracking; the graph itself stays a projection."""

    alternatives: dict[UUID, tuple[UUID, ...]] = Field(default_factory=dict)
    """Expansions per goal."""
    expansion_goal: dict[UUID, UUID] = Field(default_factory=dict)
    """Goal of each expansion."""
    goal_parent: dict[UUID, UUID] = Field(default_factory=dict)
    """Expansion above each subgoal."""
    failed: frozenset[UUID] = frozenset()
    """Failed goals and expansions."""


class SearchCheckpoint(_Frozen):
    """Everything a search needs besides its event log (see module docstring)."""

    format_version: int = CHECKPOINT_FORMAT_VERSION
    root_id: UUID
    steps: int = Field(ge=0)
    strategy: Strategy
    next_order: int = Field(ge=1)
    frontier: tuple[OpenGoal, ...]
    rng_state: tuple[int, tuple[int, ...], float | None]
    budget: BudgetState
    tree: SearchTree = Field(default_factory=SearchTree)
    """Goals, expansions and failures written so far (F-08.06)."""
    tree_search: TreeSearchState | None = None
    """Statistics of the tree search, if the session has a selector (F-08.09). Checkpoints written
    before F-08.22 hold no check for their splits, so these splits stay unsolved."""


class CheckpointVersionError(ValueError):
    pass


class SearchSession:
    """A seeded, checkpointable search; construct with ``start`` or ``resume``."""

    def __init__(
        self,
        *,
        root_id: UUID,
        frontier: list[OpenGoal],
        rng: random.Random,
        steps: int,
        budget: SearchBudgetController,
        expander: Expander,
        emit: Emit,
        strategy: Strategy,
        next_order: int,
        heuristic: Heuristic,
        tree: SearchTree | None = None,
        estimator: SolvabilityEstimator | None = None,
        selector: TreeSearch | None = None,
    ) -> None:
        tree = tree or SearchTree()
        self._alternatives = {g: list(e) for g, e in tree.alternatives.items()}
        self._expansion_goal = dict(tree.expansion_goal)
        self._goal_parent = dict(tree.goal_parent)
        self.failed = set(tree.failed)
        self.root_id = root_id
        self.strategy = strategy
        self._next_order = next_order
        self._heuristic = heuristic
        self.frontier = frontier
        self.steps = steps
        self.budget = budget
        self._rng = rng
        self._expander = expander
        self._emit = emit
        self._estimator = estimator
        self.selector = selector

    @classmethod
    def start(
        cls,
        goal: str,
        *,
        seed: int,
        limits: SearchLimits,
        expander: Expander,
        emit: Emit,
        strategy: Strategy = Strategy.RANDOM,
        heuristic: Heuristic = goal_size,
        budget: SearchBudgetController | None = None,
        root_id: UUID | None = None,
        estimator: SolvabilityEstimator | None = None,
        selector: TreeSearch | None = None,
    ) -> Self:
        """A new search for ``goal``; writes the root ``proof.goal.created``.

        ``budget`` is a controller shared with others, e.g. the orchestrator of a run, which then
        writes the budget events itself (F-20.14); its limits replace ``limits``. ``root_id``
        names the root node, e.g. after a new branch was requested for it. ``estimator`` assesses
        each goal when it is first expanded (F-08.17). ``selector`` chooses the goals by tree
        search (F-08.09) and must be new.
        """
        rng = random.Random(seed)
        root = OpenGoal(node_id=_uuid(rng) if root_id is None else root_id, goal=goal)
        session = cls(
            root_id=root.node_id,
            frontier=[root],
            rng=rng,
            steps=0,
            budget=_controller(limits, emit) if budget is None else budget,
            expander=expander,
            emit=emit,
            strategy=strategy,
            next_order=1,
            heuristic=heuristic,
            estimator=estimator,
            selector=selector,
        )
        if selector is not None:
            selector.add_goal(root.node_id, goal)
        emit("proof.goal.created", ProofGoalCreated(proof_node_id=root.node_id, goal=goal))
        return session

    @classmethod
    def resume(
        cls,
        checkpoint: SearchCheckpoint,
        *,
        expander: Expander,
        emit: Emit,
        heuristic: Heuristic = goal_size,
        estimator: SolvabilityEstimator | None = None,
        selector: TreeSearch | None = None,
    ) -> Self:
        """Continue the search of ``checkpoint``; writes ``run.resumed``."""
        if checkpoint.format_version != CHECKPOINT_FORMAT_VERSION:
            raise CheckpointVersionError(
                f"checkpoint format {checkpoint.format_version}, "
                f"expected {CHECKPOINT_FORMAT_VERSION}"
            )
        if (selector is None) != (checkpoint.tree_search is None):
            raise ValueError("a selector is needed exactly for a checkpoint of a tree search")
        rng = random.Random()
        rng.setstate(checkpoint.rng_state)
        session = cls(
            root_id=checkpoint.root_id,
            frontier=list(checkpoint.frontier),
            rng=rng,
            steps=checkpoint.steps,
            budget=SearchBudgetController.restore(checkpoint.budget, _budget_emit(emit)),
            expander=expander,
            emit=emit,
            strategy=checkpoint.strategy,
            next_order=checkpoint.next_order,
            heuristic=heuristic,
            tree=checkpoint.tree,
            estimator=estimator,
            selector=selector,
        )
        if selector is not None and checkpoint.tree_search is not None:
            selector.load(checkpoint.tree_search, session.failed)
        emit("run.resumed", RunResumed())
        return session

    @property
    def done(self) -> bool:
        return not self.frontier

    def run(self, max_steps: int, until: Callable[[], bool] = lambda: False) -> int:
        """Run up to ``max_steps`` steps; returns the number of steps taken.

        Stops early when ``until()`` holds, the frontier is empty or the budget is exhausted.
        """
        taken = 0
        while taken < max_steps and not until() and self.budget.exhausted() is None and self.step():
            taken += 1
        return taken

    def step(self) -> bool:
        """Expand one open goal; ``False`` if the frontier is empty."""
        current = self.take()
        if current is None:
            return False
        self.apply(current, self._expander(current.goal, self._rng))
        return True

    def take(self, blocked: Callable[[UUID], bool] = lambda _: False) -> OpenGoal | None:
        """Remove the next goal from the frontier; ``None`` if no goal is free.

        ``take`` and ``apply`` split ``step`` for an expander that has to wait, such as a model
        and a checker behind an agent (F-20.14). Goals in a ``blocked`` branch, e.g. one waiting
        for a person (F-20.11), stay in the frontier and are not taken.
        """
        free = [i for i, g in enumerate(self.frontier) if not g.within(blocked)]
        if not free:
            return None
        if self.selector is not None:
            ids = {self.frontier[i].node_id: i for i in free}
            selected = self.selector.select(
                self.root_id, ids.keys(), self.failed, {g.node_id for g in self.frontier}
            )
            return None if selected is None else self.frontier.pop(ids[selected])
        chosen = pick(self.strategy, [self.frontier[i] for i in free], self._heuristic, self._rng)
        return self.frontier.pop(free[chosen])

    def open_state(self, *taken: OpenGoal) -> StateSnapshot:
        """The open goals of the search: the frontier and the ``taken`` goals, in creation order.

        A goal removed by ``take`` is still open until its step is decided, so the caller adds it
        to the state before the step (and after a rejected one) and leaves it out after an
        accepted one (F-17.12).
        """
        goals = sorted([*self.frontier, *taken], key=lambda g: g.order)
        return StateSnapshot(
            goals=tuple(SnapshotGoal(proof_node_id=g.node_id, goal=g.goal) for g in goals)
        )

    async def take_ranked(
        self,
        policy: SearchPolicy,
        ctx: RequestContext,
        blocked: Callable[[UUID], bool] = lambda _: False,
        *,
        remaining_model_calls: int = 0,
    ) -> OpenGoal | None:
        """Like ``take``, but ``policy`` chooses the goal by ranking the free frontier.

        Raises:
            ValueError: If the ranking is empty or names a goal outside the frontier, or if the
                session has a selector, which already chooses the goals.
        """
        if self.selector is not None:
            raise ValueError("a session with a selector takes no search policy")
        free = [i for i, g in enumerate(self.frontier) if not g.within(blocked)]
        if not free:
            return None
        goals = [self.frontier[i] for i in free]
        request = SelectRequest(
            goals=tuple(g.goal for g in goals),
            candidates=(),
            remaining_model_calls=remaining_model_calls,
            frontier=tuple(FrontierEntry(goal=g.goal, depth=g.depth, order=g.order) for g in goals),
            seed=self._policy_seed(),
        )
        response = await call_engine(policy.select_actions(request, ctx), ctx)
        if not response.frontier_order or not 0 <= response.frontier_order[0] < len(goals):
            raise ValueError(
                f"policy {policy.info.name} returned no valid frontier index: "
                f"{response.frontier_order!r} for {len(goals)} goals"
            )
        return self.frontier.pop(free[response.frontier_order[0]])

    def _policy_seed(self) -> int:
        """Seed from a copy of the generator, so the search's own draws stay unchanged."""
        copy = random.Random()
        copy.setstate(self._rng.getstate())
        return copy.getrandbits(64) ^ self.steps

    def apply(self, current: OpenGoal, outcomes: Sequence[Outcome], *, charge: bool = True) -> None:
        """Write the alternatives of a taken goal and charge one iteration to its branch.

        ``charge=False`` leaves the charge to the caller, e.g. a round of parallel candidates
        that charges each candidate itself (F-08.16).
        """
        self._assess(current)
        alternatives = [self._expand(current, outcome) for outcome in outcomes]
        self._backtrack(current.node_id)
        if self.selector is not None:
            self.selector.record(current.node_id, current.goal, alternatives, self.failed)
        self.steps += 1
        if charge:
            self.budget.charge(current.node_id, Usage(iterations=1))

    def _assess(self, goal: OpenGoal) -> None:
        """Write the estimate of a goal on its first expansion and hand it to the controller."""
        estimator = self._estimator
        if estimator is None or self.budget.value_estimate(goal.node_id) is not None:
            return
        value = estimator(goal.goal)
        self._emit(
            "proof.node.assessed",
            ProofNodeAssessed(
                proof_node_id=goal.node_id,
                estimated_solvability=value,
                estimator=estimator.name,
                basis=estimator.basis,
            ),
        )
        self.budget.assess(goal.node_id, value)

    def _expand(self, goal: OpenGoal, outcome: Outcome) -> Alternative:
        expansion_id = _uuid(self._rng)
        step_id = None if outcome.subgoals else _uuid(self._rng)
        self._alternatives.setdefault(goal.node_id, []).append(expansion_id)
        self._expansion_goal[expansion_id] = goal.node_id
        self._emit(
            "proof.expansion.created",
            ProofExpansionCreated(
                expansion_id=expansion_id,
                goal_node_id=goal.node_id,
                action_kind=outcome.action_kind.value,
                action=outcome.action,
                step_id=step_id,
            ),
        )
        children: list[tuple[UUID, str]] = []
        for text in outcome.subgoals:
            child = OpenGoal(
                node_id=_uuid(self._rng),
                goal=text,
                depth=goal.depth + 1,
                order=self._next_order,
                ancestors=(*goal.ancestors, goal.node_id),
                expansions=(*goal.expansions, expansion_id),
            )
            self._goal_parent[child.node_id] = expansion_id
            self._next_order += 1
            self._emit(
                "proof.goal.created",
                ProofGoalCreated(
                    proof_node_id=child.node_id, goal=text, parent_node_id=expansion_id
                ),
            )
            self.frontier.append(child)
            children.append((child.node_id, text))
        alternative = Alternative(
            expansion_id=expansion_id,
            action=outcome.action,
            subgoals=tuple(children),
            verified=outcome.verification_result_id is not None,
        )
        if step_id is None:
            if outcome.verification_result_id is not None:
                self._emit(
                    "proof.expansion.checked",
                    ProofExpansionChecked(
                        expansion_id=expansion_id,
                        subgoal_node_ids=tuple(child_id for child_id, _ in children),
                        verification_result_id=outcome.verification_result_id,
                    ),
                )
            return alternative
        if outcome.verification_result_id is not None:
            self._emit(
                "proof.step.verified",
                ProofStepVerified(
                    step_id=step_id,
                    verification_result_id=outcome.verification_result_id,
                    state_after_fingerprint=None,
                ),
            )
        elif outcome.rejection is not None:
            self._emit(
                "proof.step.rejected",
                ProofStepRejected(
                    step_id=step_id,
                    failure_code=None,
                    message=outcome.rejection,
                    state_after_fingerprint=None,
                ),
            )
            self.failed.add(expansion_id)
        return alternative

    def _backtrack(self, goal_id: UUID) -> None:
        """Propagate failures upwards from ``goal_id`` and abandon pointless open goals."""
        while goal_id not in self.failed:
            options = self._alternatives.get(goal_id, [])
            if not options or not all(e in self.failed for e in options):
                return
            self.failed.add(goal_id)
            expansion = self._goal_parent.get(goal_id)
            if expansion is None or expansion in self.failed:
                return
            self.failed.add(expansion)
            for open_goal in [g for g in self.frontier if expansion in g.expansions]:
                self.frontier.remove(open_goal)
                self._emit(
                    "proof.goal.abandoned",
                    ProofGoalAbandoned(
                        proof_node_id=open_goal.node_id,
                        failed_node_id=expansion,
                        reason="a sibling subgoal failed",
                    ),
                )
            goal_id = self._expansion_goal[expansion]

    def checkpoint(self) -> SearchCheckpoint:
        version, internal, gauss = self._rng.getstate()
        return SearchCheckpoint(
            root_id=self.root_id,
            steps=self.steps,
            strategy=self.strategy,
            next_order=self._next_order,
            frontier=tuple(self.frontier),
            rng_state=(version, tuple(internal), gauss),
            budget=self.budget.snapshot(),
            tree=SearchTree(
                alternatives={g: tuple(e) for g, e in self._alternatives.items()},
                expansion_goal=dict(self._expansion_goal),
                goal_parent=dict(self._goal_parent),
                failed=frozenset(self.failed),
            ),
            tree_search=None if self.selector is None else self.selector.state(),
        )

    def pause(self, reason: str | None = None) -> SearchCheckpoint:
        """Write ``run.paused`` and return the checkpoint to resume from."""
        self._emit("run.paused", RunPaused(reason=reason))
        return self.checkpoint()


def _uuid(rng: random.Random) -> UUID:
    return UUID(int=rng.getrandbits(128), version=4)


def _budget_emit(emit: Emit) -> Callable[[BudgetUpdated | BranchPrioritized], None]:
    return lambda payload: emit(
        "branch.prioritized" if isinstance(payload, BranchPrioritized) else "budget.updated",
        payload,
    )


def _controller(limits: SearchLimits, emit: Emit) -> SearchBudgetController:
    return SearchBudgetController(limits, _budget_emit(emit))


__all__ = [
    "CHECKPOINT_FORMAT_VERSION",
    "CheckpointVersionError",
    "Emit",
    "Expander",
    "GoalSizeEstimator",
    "OpenGoal",
    "Outcome",
    "SearchCheckpoint",
    "SearchSession",
    "SearchTree",
    "SolvabilityEstimator",
]
