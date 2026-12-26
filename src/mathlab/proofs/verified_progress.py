"""How far the checker has confirmed a run's proof, from 0 to 1 (ARCH §9.1, §10.1; F-09.07).

The value is computed from the proof graph and rises only when the checker confirms something. It
does not use the number of open goals, because a good decomposition can increase that number.

Model:

* A goal the checker confirmed has the value 1.
* Any other goal has the value of its best living expansion, or 0 without one.
* An expansion has the value ``1 - product(1 - value(subgoal) / 2)`` over its subgoals. An open
  subgoal contributes the factor 1, so adding open subgoals changes nothing. A subgoal counts half
  as much for the goal above it, and so on for every level (:data:`LEVEL_WEIGHT`).
* The run has the value of its best root goal, and 1 after ``proof.completed``. Below a proof the
  value stays strictly under 1.

What confirms a goal is a verdict on that goal itself:

* ``proof.step.verified`` of a step proposed at the goal, or of an expansion without subgoals.
* ``lemma.verified`` for the goal's node or for a step proposed at it. The parts of an induction
  are checked this way.

Confirmed subgoals never confirm the goal above them, however many there are: a plan is a proposal
of a model, and only a check of the composed proof shows that the parts make up the whole. The
graph status of :mod:`mathlab.proofs.proof_graph` accepts one more kind of evidence: above a split
with ``proof.expansion.checked``, proven subgoals make the goal ``VERIFIED``, while this metric
still waits.

A goal or expansion with an open ``DEPENDS_ON`` target is not confirmed; a cycle confirms nothing.
Goals without a parent that were announced as a lemma, or checked only as one, are not the target
of the run and are left out.

An expansion counts 0 if its step was rejected or one of its subgoals is refuted. A subgoal that
ran out of alternatives does not lower the value, because a new, unchecked alternative would then
raise it without any verdict. Neither does a goal the search gave up: it does so for the open
siblings of a failed subgoal, and a finer decomposition has more of them.

The definition, its validation and its limits are described in
``docs/reference/verified-progress.md``.
"""

import math
from collections import defaultdict
from collections.abc import Iterable
from uuid import UUID

from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    LemmaDiscovered,
    LemmaVerified,
    ProofCompleted,
    ProofStepProposed,
    ProofStepVerified,
    validate_payload,
)
from mathlab.proofs.proof_graph import ProofHypergraph

LEVEL_WEIGHT = 0.5
"""Share of a subgoal's value that counts for the goal above it; an assumption, not measured."""

BELOW_PROOF = math.nextafter(1.0, 0.0)
"""Largest value without a proof; rounding must not turn many subgoals into 1."""

_TYPES = frozenset(
    {
        "counterexample.checked",
        "lemma.discovered",
        "lemma.verified",
        "proof.completed",
        "proof.expansion.created",
        "proof.goal.created",
        "proof.relation.added",
        "proof.step.proposed",
        "proof.step.rejected",
        "proof.step.verified",
    }
)


class VerifiedProgress:
    """The verified progress of one run, built by applying its events in order."""

    def __init__(self) -> None:
        self._graph = ProofHypergraph()
        self._step_node: dict[UUID, UUID] = {}
        self._by_step: set[UUID] = set()
        """Goals with a verified step proposed at them."""
        self._by_lemma: set[UUID] = set()
        """Goals confirmed as a lemma of their own."""
        self._lemmas: set[UUID] = set()
        self._proven = False

    def apply(self, event: EventEnvelope) -> None:
        if event.type not in _TYPES:
            return
        self._graph.apply(event)
        payload = validate_payload(event)
        if isinstance(payload, ProofStepProposed):
            if event.proof_node_id is not None:
                self._step_node[payload.step_id] = event.proof_node_id
        elif isinstance(payload, ProofStepVerified):
            if payload.step_id in self._step_node:
                self._by_step.add(self._step_node[payload.step_id])
        elif isinstance(payload, LemmaDiscovered):
            self._lemmas.add(payload.lemma_id)
        elif isinstance(payload, LemmaVerified):
            self._by_lemma.add(self._step_node.get(payload.lemma_id, payload.lemma_id))
        elif isinstance(payload, ProofCompleted):
            self._proven = True

    def value(self, level_weight: float = LEVEL_WEIGHT) -> float:
        """The verified progress after the events applied so far.

        Another ``level_weight`` than the default is for comparisons only.
        """
        if self._proven:
            return 1.0
        evaluation = _Evaluation(self._graph, self._by_step, self._by_lemma)
        return evaluation.best_root(self._lemmas, level_weight)


class _Evaluation:
    """One pass over the graph, linear in its size unless dependencies form long chains.

    A subgoal is always created after the goal above it, so going through the goals backwards
    reaches every subgoal before its parent.
    """

    def __init__(self, graph: ProofHypergraph, by_step: set[UUID], by_lemma: set[UUID]) -> None:
        self._graph = graph
        self._by_step = by_step
        self._by_lemma = by_lemma
        self._order = tuple(reversed(graph.goals))
        self._expansions: defaultdict[UUID, list[UUID]] = defaultdict(list)
        for expansion in graph.expansions.values():
            self._expansions[expansion.goal_node_id].append(expansion.id)
        self._subgoals: defaultdict[UUID, list[UUID]] = defaultdict(list)
        for goal in graph.goals.values():
            if goal.parent_expansion_id is not None:
                self._subgoals[goal.parent_expansion_id].append(goal.id)
        self._needs = graph.dependencies()
        self._refuted = graph.refuted()
        self._confirmed: set[UUID] = set()
        self._confirm()
        self._dead = {e for e in graph.expansions if self._is_dead(e)}

    def _confirm(self) -> None:
        """Least fixed point, so that a dependency cycle confirms nothing."""
        before = -1
        while before != len(self._confirmed):
            before = len(self._confirmed)
            for goal in self._order:
                if goal not in self._refuted and self._needs_met(goal) and self._checked(goal):
                    self._confirmed.add(goal)

    def _checked(self, goal: UUID) -> bool:
        return (
            goal in self._by_step
            or goal in self._by_lemma
            or any(self._proves(e) and self._needs_met(e) for e in self._expansions[goal])
        )

    def _needs_met(self, node: UUID) -> bool:
        return all(target in self._confirmed for target in self._needs.get(node, ()))

    def _proves(self, expansion: UUID) -> bool:
        """The step of the expansion was verified and left no subgoal."""
        return self._graph.step_verified(expansion) and not self._subgoals[expansion]

    def _is_dead(self, expansion: UUID) -> bool:
        return self._graph.step_rejected(expansion) or any(
            g in self._refuted for g in self._subgoals[expansion]
        )

    def _is_target(self, root: UUID, lemmas: set[UUID]) -> bool:
        """Decided by the verdicts alone: a new dependency must not bring a lemma back."""
        if root in lemmas:
            return False
        by_step = root in self._by_step or any(self._proves(e) for e in self._expansions[root])
        return by_step or root not in self._by_lemma

    def best_root(self, lemmas: set[UUID], weight: float) -> float:
        values: dict[UUID, float] = {}
        for goal in self._order:
            if goal in self._confirmed:
                values[goal] = 1.0
            elif goal in self._refuted:
                values[goal] = 0.0
            else:
                values[goal] = max(
                    (
                        _credit((values[g] for g in self._subgoals[e]), weight)
                        for e in self._expansions[goal]
                        if e not in self._dead
                    ),
                    default=0.0,
                )
        roots = (g.id for g in self._graph.roots() if self._is_target(g.id, lemmas))
        return max((values[r] for r in roots), default=0.0)


def _credit(values: Iterable[float], weight: float) -> float:
    missing = math.prod(1 - weight * value for value in values)
    return min(1 - missing, BELOW_PROOF)


__all__ = ["BELOW_PROOF", "LEVEL_WEIGHT", "VerifiedProgress"]
