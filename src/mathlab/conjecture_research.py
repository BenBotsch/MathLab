"""Workflows for conjecture research and exploration (ARCH §1.1, §3.3, §19; F-25.07).

The modes ``CONJECTURE_RESEARCH`` and ``MATHEMATICAL_EXPLORATION`` treat a statement nobody has
proved as a question, not as a result. :func:`research_conjecture` carries one conjecture through
the steps of its mode and writes every change of its epistemic level as
``hypothesis.level.changed``, so the path can be read from the event log:

``FORMULATE``
    ``hypothesis.created`` at ``CONJECTURED``. Skipped with ``announce=False`` if the Conjecture
    Generator (F-07.13) wrote it already.
``TEST_NUMERICALLY``
    Exact special values (F-05.06) and a sampled simulation run (F-05.04). If no point violates
    the claim and at least one special point satisfies the hypotheses, the exact tests and the run
    become numerical ``Evidence`` and the level moves to ``NUMERICALLY_SUPPORTED``. A violation
    is a counterexample candidate for the next step. If no tested point satisfies the hypotheses,
    the tests say nothing and the level stays ``CONJECTURED``.
``SEARCH_COUNTEREXAMPLES``
    The SMT solver searches for a model of the negation (F-05.03). Every candidate, from this step
    or the last, is checked exactly by the trusted checker (F-05.06). Only a checked
    counterexample moves the level to ``REFUTED``. A candidate that the checker does not confirm
    leaves the conjecture ``UNRESOLVED``: an exactly computed violation exists, but it is no
    refutation.
``ATTEMPT_PROOF``
    Only for a conjecture that is ``NUMERICALLY_SUPPORTED`` at this point. The checker tries a
    short portfolio of closing tactics on the Lean statement of the conjecture. A complete check
    moves the level to ``FORMALLY_VERIFIED``; if every attempt is rejected, the conjecture is
    ``UNRESOLVED``. A rejected tactic says nothing about the truth of the statement.

``MATHEMATICAL_EXPLORATION`` stops after the counterexample search: its results are experimental
findings and start no proof attempt (assumption of F-25.07, ARCH §3.3 gives no more). A conjecture
that survives it ends at ``NUMERICALLY_SUPPORTED``.

Levels come only from :func:`mathlab.core.epistemic.transition`: numerical evidence reaches at
most ``NUMERICALLY_SUPPORTED``, and only a complete ``VerificationResult`` of the checker reaches
``FORMALLY_VERIFIED``. The workflow decides nothing the checker has not confirmed. An unreachable
checker (``EngineUnavailableError``) ends the call with that error and no level change; the events
written so far remain a valid prefix.

``hypothesis.level.changed`` is an orchestrator event (agents cannot write it), so the caller
passes the orchestrator's ``emit``.
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import AwareDatetime

from mathlab.core.contracts import RequestContext, SimulationEngine, VerifyRequest
from mathlab.core.entities import Evidence, SimulationRun
from mathlab.core.epistemic import NUMERICAL, Justification, transition
from mathlab.core.event_types import (
    HypothesisCreated,
    HypothesisFormalized,
    HypothesisLevelChanged,
    Payload,
    SymbolicAssumption,
)
from mathlab.core.levels import EpistemicLevel
from mathlab.core.run import OperatingMode
from mathlab.core.status import VerificationStatus
from mathlab.core.target import ConfirmedStatement
from mathlab.engines.obligations import (
    ObligationKind,
    ObligationOutcome,
    ProofObligation,
    check_obligation,
)
from mathlab.engines.smt_engine import SmtEngine
from mathlab.refutation import (
    Candidate,
    Checker,
    Conjecture,
    Refutation,
    check_domains,
    confirm_candidates,
    confirming_special_points,
    conjecture_target,
    counterexample_found,
    ordered_candidates,
    random_cases,
    smt_cases,
    special_cases,
)
from mathlab.storage.artifacts import ArtifactStore

log = logging.getLogger(__name__)

Emit = Callable[[str, Payload], None]
"""Writes one event, e.g. ``Orchestrator._emit`` or the append of an event store."""

MAX_HINTS = 12
"""The most ``sq_nonneg`` hints in the ``nlinarith`` attempt."""


class ResearchModeError(ValueError):
    """The operating mode has no research workflow."""


class ResearchStep(StrEnum):
    """The steps of the research workflows."""

    FORMULATE = "FORMULATE"
    TEST_NUMERICALLY = "TEST_NUMERICALLY"
    SEARCH_COUNTEREXAMPLES = "SEARCH_COUNTEREXAMPLES"
    ATTEMPT_PROOF = "ATTEMPT_PROOF"


WORKFLOWS: dict[OperatingMode, tuple[ResearchStep, ...]] = {
    OperatingMode.CONJECTURE_RESEARCH: tuple(ResearchStep),
    OperatingMode.MATHEMATICAL_EXPLORATION: (
        ResearchStep.FORMULATE,
        ResearchStep.TEST_NUMERICALLY,
        ResearchStep.SEARCH_COUNTEREXAMPLES,
    ),
}
"""Steps per mode. Exploration starts no proof attempt, its results are experimental findings."""


def proof_tactics(conjecture: Conjecture) -> tuple[str, ...]:
    """The closing tactics tried in order, each a complete proof of the conjecture's statement.

    The variables and hypotheses are introduced by name (hypotheses as ``_h1``, ``_h2``, ...; a
    variable never starts with ``_``), so the ``nlinarith`` hints can mention the variables.
    """
    names = list(conjecture.variables)
    hypotheses = [f"_h{i}" for i in range(1, len(conjecture.hypotheses) + 1)]
    intro = f"intro {' '.join([*names, *hypotheses])}"
    hints = [f"sq_nonneg {v}" for v in names]
    hints += [f"sq_nonneg ({v} - 1)" for v in names]
    hints += [f"sq_nonneg ({a} - {b})" for i, a in enumerate(names) for b in names[i + 1 :]]
    return (
        f"by {intro}; linarith",
        f"by {intro}; nlinarith [{', '.join(hints[:MAX_HINTS])}]",
        f"by {intro}; positivity",
    )


@dataclass(frozen=True)
class ResearchOutcome:
    """What the workflow established about one conjecture."""

    conjecture: Conjecture
    mode: OperatingMode
    level: EpistemicLevel
    """The level at the end; ``changes`` hold every move that led there."""
    changes: tuple[HypothesisLevelChanged, ...]
    note: str
    """Why the workflow ended at ``level``."""
    evidence: Evidence | None = None
    refutation: Refutation | None = None
    proof_checks: tuple[ObligationOutcome, ...] = ()

    @property
    def trail(self) -> tuple[EpistemicLevel, ...]:
        """Every level the conjecture had, starting with ``CONJECTURED``."""
        return (EpistemicLevel.CONJECTURED, *(c.to_level for c in self.changes))


@dataclass
class _Research:
    conjecture: Conjecture
    mode: OperatingMode
    emit: Emit
    smt: SmtEngine
    numeric: SimulationEngine
    checker_for: Callable[[ConfirmedStatement], Checker]
    store: ArtifactStore
    ctx: RequestContext
    problem_id: UUID
    created_at: AwareDatetime
    seed: int
    announce: bool
    level: EpistemicLevel = EpistemicLevel.CONJECTURED
    changes: list[HypothesisLevelChanged] = field(default_factory=list)
    note: str = ""
    evidence: Evidence | None = None
    refutation: Refutation | None = None
    proofs: list[ObligationOutcome] = field(default_factory=list)
    candidates: list[Candidate] = field(default_factory=list)
    simulation_run: SimulationRun | None = None

    def move(
        self,
        target: EpistemicLevel,
        justification: Justification,
        reason: str,
        *,
        evidence_id: UUID | None = None,
        simulation_run_ids: tuple[UUID, ...] = (),
        counterexample_id: UUID | None = None,
        verification_result_id: UUID | None = None,
    ) -> None:
        """Change the level through the state machine and write the event."""
        new = transition(self.conjecture.statement_id, self.level, target, justification)
        change = HypothesisLevelChanged(
            hypothesis_id=self.conjecture.statement_id,
            from_level=self.level,
            to_level=new,
            reason=reason,
            evidence_id=evidence_id,
            simulation_run_ids=simulation_run_ids,
            counterexample_id=counterexample_id,
            verification_result_id=verification_result_id,
        )
        self.emit("hypothesis.level.changed", change)
        log.info("hypothesis %s: %s -> %s", change.hypothesis_id, change.from_level, new)
        self.changes.append(change)
        self.level = new

    async def formulate(self) -> None:
        if self.announce:
            c = self.conjecture
            self.emit(
                "hypothesis.created",
                HypothesisCreated(
                    hypothesis_id=c.statement_id,
                    statement=c.text,
                    epistemic_level="CONJECTURED",
                    findings={
                        "mode": self.mode.value,
                        "variables": {**c.variables},
                        "hypotheses": list(c.hypotheses),
                        "claim": c.claim,
                    },
                ),
            )
            target = conjecture_target(c, problem_id=self.problem_id, created_at=self.created_at)
            self.emit(
                "hypothesis.formalized",
                HypothesisFormalized(
                    hypothesis_id=c.statement_id,
                    formal_statement_id=target.formal_statement_id,
                    lean_code=target.lean_code,
                    domains=tuple(
                        SymbolicAssumption(symbol=name, domain=domain)
                        for name, domain in c.variables.items()
                    ),
                    preconditions=c.hypotheses,
                ),
            )
        self.note = "formulated"

    async def test_numerically(self) -> None:
        c = self.conjecture
        # Exact arithmetic over many points must not stall the event loop (F-07.20).
        special = await asyncio.to_thread(special_cases, c)
        outcome, sampled = await random_cases(
            self.numeric,
            c,
            self.ctx,
            problem_id=self.problem_id,
            created_at=self.created_at,
            seed=self.seed,
            store=self.store,
        )
        self.simulation_run = outcome.run
        self.emit("simulation.run.completed", outcome.completed())
        self.candidates = [*special, *sampled]
        if self.candidates:
            self.note = "a tested point violates the claim; the counterexample search follows"
            return
        points = await asyncio.to_thread(confirming_special_points, c)
        if not points:
            self.note = "no tested point satisfies the hypotheses, so the tests say nothing"
            return
        self.evidence = Evidence(
            id=uuid4(),
            version=1,
            created_at=self.created_at,
            subject_id=c.statement_id,
            kind=NUMERICAL,
            summary=(
                f"{points} exact special points and the simulation run {outcome.run.id} "
                f"({outcome.run.tool_version}) found no violation of {c.text}"
            ),
        )
        self.move(
            EpistemicLevel.NUMERICALLY_SUPPORTED,
            self.evidence,
            f"{points} exact special points and the sampled points confirm the claim",
            evidence_id=self.evidence.id,
            simulation_run_ids=(outcome.run.id,),
        )
        self.note = "numerically supported, no counterexample among the tested points"

    async def search_counterexamples(self) -> None:
        c = self.conjecture
        smt_result, solved = await smt_cases(self.smt, c, self.ctx)
        candidates = [*solved, *self.candidates]
        refutation = await confirm_candidates(
            c,
            candidates,
            current=self.level,
            smt=self.smt,
            checker_for=self.checker_for,
            store=self.store,
            ctx=self.ctx,
            problem_id=self.problem_id,
            created_at=self.created_at,
            simulation_run=self.simulation_run,
            smt_result=smt_result,
        )
        self.refutation = refutation
        log.info("counterexample search: SMT %s", smt_result.status.value)
        if (
            refutation.counterexample is not None
            and refutation.found is not None
            and refutation.checked is not None
            and refutation.check is not None
            and refutation.check.result is not None
        ):
            self.emit("counterexample.found", refutation.found)
            self.emit("counterexample.checked", refutation.checked)
            if refutation.restricted is not None:
                self.emit("hypothesis.created", refutation.restricted)
            self.move(
                EpistemicLevel.REFUTED,
                refutation.counterexample,
                "a counterexample was checked by the proof checker",
                counterexample_id=refutation.counterexample.id,
                verification_result_id=refutation.check.result.id,
            )
            self.note = "refuted by a checked counterexample"
        elif candidates:
            for candidate in ordered_candidates(candidates):
                self.emit("counterexample.found", counterexample_found(c, candidate))
            self.move(
                EpistemicLevel.UNRESOLVED,
                None,
                "an exactly computed violation exists, but the checker did not confirm it",
            )
            self.note = "a counterexample candidate is unconfirmed, so nothing is decided"

    async def attempt_proof(self) -> None:
        if self.level is not EpistemicLevel.NUMERICALLY_SUPPORTED:
            return
        c = self.conjecture
        target = conjecture_target(c, problem_id=self.problem_id, created_at=self.created_at)
        checker = self.checker_for(target)
        for tactic in proof_tactics(c):
            request = VerifyRequest(
                statement_id=target.id,
                statement_hash=target.statement_hash,
                lean_code=target.lean_code,
                proof_code=tactic,
            )
            obligation = ProofObligation(
                kind=ObligationKind.LEMMA, obligation_id=target.id, request=request
            )
            outcome = await check_obligation(
                checker,
                self.store,
                obligation,
                self.ctx,
                result_id=uuid4(),
                created_at=self.created_at,
            )
            self.proofs.append(outcome)
            self.emit(outcome.event_type, outcome.payload)
            if outcome.status is VerificationStatus.VERIFIED and outcome.result is not None:
                self.move(
                    EpistemicLevel.FORMALLY_VERIFIED,
                    outcome.result,
                    f"the checker accepted attempt {len(self.proofs)} of the proof",
                    verification_result_id=outcome.result.id,
                )
                self.note = "formally verified by the proof checker"
                return
        self.move(
            EpistemicLevel.UNRESOLVED,
            None,
            f"the checker rejected all {len(self.proofs)} proof attempts",
        )
        self.note = "no proof attempt succeeded, so the statement stays open"


async def research_conjecture(
    conjecture: Conjecture,
    *,
    mode: OperatingMode,
    emit: Emit,
    smt: SmtEngine,
    numeric: SimulationEngine,
    checker_for: Callable[[ConfirmedStatement], Checker],
    store: ArtifactStore,
    ctx: RequestContext,
    problem_id: UUID,
    created_at: AwareDatetime,
    seed: int = 0,
    announce: bool = True,
) -> ResearchOutcome:
    """Run the workflow of ``mode`` on ``conjecture`` and write its events through ``emit``.

    ``checker_for`` builds the trusted checker for a generated goal, as in
    :func:`mathlab.refutation.refute`. ``announce=False`` skips ``hypothesis.created`` for a
    conjecture that is stored already.

    Raises:
        ResearchModeError: If ``mode`` has no research workflow; nothing is written then.
        mathlab.refutation.RefutationError: If the conjecture is outside the supported fragment;
            nothing is written then.
        mathlab.core.contracts.EngineUnavailableError: If an engine cannot run; the events of the
            finished steps stay and the level does not change further.
    """
    if mode not in WORKFLOWS:
        raise ResearchModeError(f"{mode.value} has no research workflow")
    check_domains(conjecture)
    research = _Research(
        conjecture,
        mode,
        emit,
        smt,
        numeric,
        checker_for,
        store,
        ctx,
        problem_id,
        created_at,
        seed,
        announce,
    )
    handlers = {
        ResearchStep.FORMULATE: research.formulate,
        ResearchStep.TEST_NUMERICALLY: research.test_numerically,
        ResearchStep.SEARCH_COUNTEREXAMPLES: research.search_counterexamples,
        ResearchStep.ATTEMPT_PROOF: research.attempt_proof,
    }
    for step in WORKFLOWS[mode]:
        await handlers[step]()
    return ResearchOutcome(
        conjecture,
        mode,
        research.level,
        tuple(research.changes),
        research.note,
        research.evidence,
        research.refutation,
        tuple(research.proofs),
    )


__all__ = [
    "WORKFLOWS",
    "Emit",
    "ResearchModeError",
    "ResearchOutcome",
    "ResearchStep",
    "proof_tactics",
    "research_conjecture",
]
