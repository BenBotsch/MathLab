"""Binds the steps of a refutation workflow to agents of a run (ARCH §7.5; F-22.12).

``mathlab.workflow_binding`` binds the workflows that prove a target. This module binds the ones
that try to refute it (workflow E). One :class:`RefutationState` per run holds what the steps hand
to each other: the conjecture, the violations found and the checked counterexample. The step
agents fill it, :class:`RefutationBinding` calls them through the orchestrator:

``GENERAL``
    Reads the confirmed statement as a conjecture with explicit domains. A statement outside the
    fragment of ``mathlab.problems.target_conjecture`` fails the step.
``EXPERIMENTAL``
    Exact special and boundary values, then random points of the simulation engine.
``COUNTEREXAMPLE_GENERATOR``
    A model of the hypotheses and the negated claim from the SMT solver.
``COUNTEREXAMPLE`` check
    The Lean checker proves ``∃ vars, hypotheses ∧ ¬ claim`` with a found violation as witness.
``CONJECTURE_GENERATOR``
    A conjecture on a smaller range that excludes every violation found.

A search step succeeds only if it found a violation nobody checked before. Violations are open
candidates: the statement moves to ``REFUTED`` in the check step alone, after the checker accepted
one of them. A rejected witness says nothing about the statement, so the candidate stays open. No
step asks a model.
"""

import asyncio
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from mathlab.agents.experimental_agent import emit_outcomes
from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus, PartVerification
from mathlab.core.contracts import (
    EngineFailureError,
    EngineTimeoutError,
    RequestContext,
    SimulationEngine,
)
from mathlab.core.entities import Counterexample, VerificationResult
from mathlab.core.epistemic import transition
from mathlab.core.event_types import (
    CounterexampleChecked,
    CounterexampleFound,
    HypothesisCreated,
    HypothesisFormalized,
    HypothesisLevelChanged,
    Payload,
    SymbolicAssumption,
)
from mathlab.core.levels import EpistemicLevel
from mathlab.core.status import VerificationStatus
from mathlab.core.target import ConfirmedStatement
from mathlab.core.workflow import AgentStep, CheckStep, StepResult
from mathlab.engines.smt_engine import SmtEngine
from mathlab.orchestrator import AgentContext, AgentTask, AssignmentFailedError, Orchestrator
from mathlab.permissions import AgentRole, Tool
from mathlab.problems.target_conjecture import conjecture_from_target
from mathlab.refutation import (
    Candidate,
    Checker,
    Conjecture,
    RefutationError,
    counterexample_found,
    ordered_candidates,
    random_cases,
    refutation_target,
    restricted_conjecture,
    smt_cases,
    special_cases,
    verify_counterexample,
)
from mathlab.storage.artifacts import ArtifactStore
from mathlab.workflow_binding import no_approval
from mathlab.workflow_execution import StepContext, StepHandlers, StepReport

log = logging.getLogger(__name__)

FORMALIZE_AGENT = "formalize-conjecture"
CASES_AGENT = "test-cases"
SOLVER_AGENT = "solve-counterexample"
CHECK_AGENT = "check-counterexample"
RESTRICT_AGENT = "restrict-conjecture"

STEP_AGENTS = {
    AgentRole.GENERAL.value: FORMALIZE_AGENT,
    AgentRole.EXPERIMENTAL.value: CASES_AGENT,
    AgentRole.COUNTEREXAMPLE_GENERATOR.value: SOLVER_AGENT,
    AgentRole.CONJECTURE_GENERATOR.value: RESTRICT_AGENT,
}
"""The agent of each role an agent step of the workflow may name."""

Record = Callable[[str, Payload], None]
"""Writes one event of the orchestrator, e.g. ``hypothesis.level.changed``."""


@dataclass
class RefutationState:
    """What the steps of one run know about the statement."""

    target: ConfirmedStatement
    conjecture: Conjecture | None = None
    violations: list[Candidate] = field(default_factory=list)
    """Every violation found, computed exactly but not checked by Lean."""
    open: list[tuple[Candidate, CounterexampleFound]] = field(default_factory=list)
    """Reported candidates the checker has not seen yet."""
    reported: list[Candidate] = field(default_factory=list)
    confirmed: tuple[Candidate, CounterexampleFound, VerificationResult] | None = None

    def report(self, candidates: Iterable[Candidate], ctx: AgentContext) -> list[UUID]:
        """Keep the violations and write those worth a check, each assignment once."""
        assert self.conjecture is not None  # the binding runs no search without one
        found = list(candidates)
        self.violations.extend(found)
        known = [c.assignment for c in self.reported]
        ids = []
        for candidate in ordered_candidates([c for c in found if c.assignment not in known]):
            event = counterexample_found(self.conjecture, candidate)
            ctx.emit("counterexample.found", event)
            self.open.append((candidate, event))
            self.reported.append(candidate)
            ids.append(event.counterexample_id)
        return ids


class _StepAgent:
    version = "0.1.0"
    method = ""

    def __init__(
        self,
        state: RefutationState,
        *,
        timeout_seconds: float,
        clock: Callable[[], datetime],
    ) -> None:
        self._state = state
        self._timeout = timeout_seconds
        self._clock = clock

    def _request(self, task: AgentTask, ctx: AgentContext) -> RequestContext:
        return RequestContext(
            trace_id=ctx.trace_id,
            idempotency_key=f"{task.task_id}:{ctx.execution_id}",
            timeout_seconds=self._timeout,
        )

    def _result(
        self,
        task: AgentTask,
        succeeded: bool,
        note: str | None = None,
        evidence: Iterable[UUID] = (),
        checked: VerificationResult | None = None,
    ) -> AgentResultMessage:
        return AgentResultMessage(
            task_id=task.task_id,
            agent=task.agent_id,
            status=AgentResultStatus.SUCCESS if succeeded else AgentResultStatus.FAILURE,
            method=self.method,
            verification={} if checked is None else {"counterexample": PartVerification.VERIFIED},
            evidence_ids=tuple(str(e) for e in evidence),
            generated_lemmas=(),
            remaining_goals=0,
            recommended_next_action=note,
            verification_result_ids={} if checked is None else {"counterexample": checked.id},
        )


class FormalizeAgent(_StepAgent):
    """Step 1: the statement as a conjecture with explicit domains."""

    role = AgentRole.GENERAL
    method = "conjecture formalization"

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        await ctx.checkpoint()
        target = self._state.target
        conjecture = conjecture_from_target(target)
        if conjecture is None:
            return self._result(
                task, False, "the statement is outside the fragment of the counterexample search"
            )
        ctx.emit(
            "hypothesis.created",
            HypothesisCreated(
                hypothesis_id=conjecture.statement_id,
                statement=conjecture.text,
                findings={
                    "variables": {**conjecture.variables},
                    "hypotheses": list(conjecture.hypotheses),
                    "claim": conjecture.claim,
                },
            ),
        )
        self._state.conjecture = conjecture
        return self._result(task, True, evidence=[conjecture.statement_id])


class CasesAgent(_StepAgent):
    """Step 2: special, boundary and random cases; ``seed`` in the input drives the last."""

    role = AgentRole.EXPERIMENTAL
    method = "test cases"

    def __init__(
        self,
        state: RefutationState,
        engine: SimulationEngine,
        store: ArtifactStore,
        *,
        timeout_seconds: float,
        clock: Callable[[], datetime],
    ) -> None:
        super().__init__(state, timeout_seconds=timeout_seconds, clock=clock)
        self._engine = engine
        self._store = store

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        conjecture = self._state.conjecture
        assert conjecture is not None  # see RefutationBinding
        await ctx.checkpoint()
        # Exact arithmetic over many points must not stall the server's event loop (F-07.20).
        candidates = await asyncio.to_thread(special_cases, conjecture)
        evidence: list[UUID] = []
        failure = None
        try:
            with ctx.tool(Tool.SIMULATION_RUN):
                outcome, sampled = await random_cases(
                    self._engine,
                    conjecture,
                    self._request(task, ctx),
                    problem_id=self._state.target.problem_id,
                    created_at=self._clock(),
                    seed=int(str(task.input["seed"])),
                    store=self._store,
                )
        except (EngineFailureError, EngineTimeoutError, RefutationError) as error:
            failure = f"the random cases failed: {error}"  # the exact cases still count
        else:
            await emit_outcomes(ctx, [outcome], None, store=self._store)
            candidates += sampled
            evidence.append(outcome.run.id)
        ids = self._state.report(candidates, ctx)
        return self._result(
            task, bool(ids), failure or (None if ids else "no new violation"), [*evidence, *ids]
        )


class SolverAgent(_StepAgent):
    """Step 3: a model of the negated claim."""

    role = AgentRole.COUNTEREXAMPLE_GENERATOR
    method = "counterexample by SMT solver"

    def __init__(
        self,
        state: RefutationState,
        smt: SmtEngine,
        *,
        timeout_seconds: float,
        clock: Callable[[], datetime],
    ) -> None:
        super().__init__(state, timeout_seconds=timeout_seconds, clock=clock)
        self._smt = smt

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        conjecture = self._state.conjecture
        assert conjecture is not None  # see RefutationBinding
        await ctx.checkpoint()
        try:
            with ctx.tool(Tool.SMT_SOLVE):
                result, candidates = await smt_cases(
                    self._smt, conjecture, self._request(task, ctx)
                )
        except (EngineFailureError, EngineTimeoutError, RefutationError) as error:
            return self._result(task, False, f"the solver failed: {error}")
        ids = self._state.report(candidates, ctx)
        note = None if ids else f"no new violation, the solver answered {result.status.value}"
        return self._result(task, bool(ids), note, ids)


class CheckAgent(_StepAgent):
    """Step 4: Lean checks the oldest open candidate as witness of the negated statement."""

    role = AgentRole.VERIFICATION
    method = "counterexample check"

    def __init__(
        self,
        state: RefutationState,
        checker_for: Callable[[ConfirmedStatement], Checker],
        store: ArtifactStore,
        environment: str,
        *,
        timeout_seconds: float,
        clock: Callable[[], datetime],
    ) -> None:
        super().__init__(state, timeout_seconds=timeout_seconds, clock=clock)
        self._checker_for = checker_for
        self._store = store
        self._environment = environment

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        state = self._state
        assert state.conjecture is not None and state.open  # see RefutationBinding
        await ctx.checkpoint()
        candidate, found = state.open[0]
        goal = refutation_target(
            state.conjecture, problem_id=state.target.problem_id, created_at=self._clock()
        )
        with ctx.tool(Tool.LEAN_VERIFY, kind="LEMMA"):
            check = await verify_counterexample(
                state.conjecture,
                candidate,
                goal,
                self._checker_for(goal),
                self._store,
                self._request(task, ctx),
                created_at=self._clock(),
                environment_fingerprint=self._environment,
            )
        state.open.pop(0)
        result = check.result
        if check.status is not VerificationStatus.VERIFIED or result is None:
            message = getattr(check.payload, "message", "")
            evidence = () if result is None else (result.id,)
            return self._result(task, False, f"not confirmed: {message}", evidence)
        ctx.emit(
            "counterexample.checked",
            CounterexampleChecked(
                counterexample_id=found.counterexample_id,
                verification_status="VERIFIED",
                verification_result_id=result.id,
                artifact=result.archive_artifact,
            ),
        )
        state.confirmed = (candidate, found, result)
        return self._result(task, True, None, (result.id,), checked=result)


class RestrictAgent(_StepAgent):
    """Step 5: a conjecture on a smaller range that no known violation contradicts."""

    role = AgentRole.CONJECTURE_GENERATOR
    method = "restricted conjecture"

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        state = self._state
        assert state.conjecture is not None  # see RefutationBinding
        await ctx.checkpoint()
        restricted = await asyncio.to_thread(
            restricted_conjecture, state.conjecture, state.violations
        )
        if restricted is None:
            return self._result(task, False, "no higher lower bound passes the exact points")
        ctx.emit(
            "hypothesis.created",
            HypothesisCreated(
                hypothesis_id=restricted.statement_id,
                statement=restricted.text,
                findings={
                    "restricts": str(state.conjecture.statement_id),
                    "variables": {**restricted.variables},
                    "hypotheses": list(restricted.hypotheses),
                    "claim": restricted.claim,
                },
            ),
        )
        return self._result(task, True, "test the conjecture", [restricted.statement_id])


class RefutationBinding:
    """The step handlers of one run that tries to refute its confirmed statement.

    The agents are those of the run under the ids in ``STEP_AGENTS`` and ``CHECK_AGENT``; they
    share ``state`` with this binding. ``record`` writes the events no agent may write.
    """

    def __init__(
        self,
        orchestrator: Orchestrator,
        state: RefutationState,
        record: Record,
        clock: Callable[[], datetime],
    ) -> None:
        self._orchestrator = orchestrator
        self._state = state
        self._record = record
        self._clock = clock

    def handlers(self) -> StepHandlers:
        """The handlers the ``WorkflowExecutor`` of this run calls."""
        return StepHandlers(agent=self._agent, check=self._check, approval=no_approval)

    async def _assign(self, task: AgentTask) -> AgentResultMessage | None:
        """The result of ``task``; ``None`` if a person stopped the agent or its quota is used."""
        try:
            return await self._orchestrator.assign(task)
        except AssignmentFailedError:
            return None

    async def _agent(self, context: StepContext[AgentStep]) -> StepReport:
        await self._orchestrator.hold()
        step, state = context.step, self._state
        formalizes = step.role == AgentRole.GENERAL.value
        if formalizes and state.conjecture is not None:
            return StepReport(result=StepResult.SUCCEEDED)
        restricts = step.role == AgentRole.CONJECTURE_GENERATOR.value
        if (not formalizes and state.conjecture is None) or (restricts and not state.confirmed):
            return StepReport(result=StepResult.FAILED)
        message = await self._assign(
            AgentTask(
                task_id=f"{step.id}-{context.visit}",
                agent_id=STEP_AGENTS[step.role],
                input={"seed": context.seed},
            )
        )
        if message is None or message.status is not AgentResultStatus.SUCCESS:
            return StepReport(result=StepResult.FAILED)
        if formalizes:
            self._formalized()
        return StepReport(result=StepResult.SUCCEEDED)

    def _formalized(self) -> None:
        conjecture, target = self._state.conjecture, self._state.target
        assert conjecture is not None  # the agent succeeded
        self._record(
            "hypothesis.formalized",
            HypothesisFormalized(
                hypothesis_id=conjecture.statement_id,
                formal_statement_id=target.id,
                lean_code=target.lean_code,
                domains=tuple(
                    SymbolicAssumption(symbol=name, domain=domain)
                    for name, domain in conjecture.variables.items()
                ),
                preconditions=conjecture.hypotheses,
            ),
        )

    async def _check(self, context: StepContext[CheckStep]) -> StepReport:
        await self._orchestrator.hold()
        state, tried = self._state, 0
        while state.confirmed is None and state.open:
            tried += 1
            task_id = f"{context.step.id}-{context.visit}-{tried}"
            message = await self._assign(AgentTask(task_id=task_id, agent_id=CHECK_AGENT))
            if message is None:
                return StepReport(result=StepResult.FAILED)
            if state.confirmed is not None:
                self._refuted()
        passed = state.confirmed is not None
        return StepReport(result=StepResult.SUCCEEDED if passed else StepResult.FAILED)

    def _refuted(self) -> None:
        assert self._state.confirmed is not None and self._state.conjecture is not None
        candidate, found, result = self._state.confirmed
        statement_id = self._state.conjecture.statement_id
        counterexample = Counterexample(
            id=found.counterexample_id,
            version=1,
            created_at=self._clock(),
            formal_statement_id=statement_id,
            assignment=found.assignment,
            description=found.description,
            source=candidate.source,
        )
        before = EpistemicLevel.CONJECTURED
        level = transition(statement_id, before, EpistemicLevel.REFUTED, counterexample)
        self._record(
            "hypothesis.level.changed",
            HypothesisLevelChanged(
                hypothesis_id=statement_id,
                from_level=before,
                to_level=level,
                reason="a counterexample was checked by the proof checker",
                counterexample_id=found.counterexample_id,
                verification_result_id=result.id,
            ),
        )
        log.info("statement %s refuted by counterexample %s", statement_id, counterexample.id)


__all__ = [
    "CASES_AGENT",
    "CHECK_AGENT",
    "FORMALIZE_AGENT",
    "RESTRICT_AGENT",
    "SOLVER_AGENT",
    "STEP_AGENTS",
    "CasesAgent",
    "CheckAgent",
    "FormalizeAgent",
    "RefutationBinding",
    "RefutationState",
    "RestrictAgent",
    "SolverAgent",
]
