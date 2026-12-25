"""Counterexample Generator: targeted counterexample search (ARCH §6.1 and §7.5; F-07.13).

The agent searches for a counterexample to one statement: a claim or an intermediate lemma, given
either as a ``Conjecture`` or as a Lean statement in the fragment of
:mod:`mathlab.problems.target_conjecture`. It combines the three steps of F-05.06, none of which
proves anything:

1. exact special values (``special_cases``), computed in a worker thread;
2. random points of the simulation engine, every violation rechecked exactly (``random_cases``);
3. a model of ``hypotheses ∧ ¬ claim`` from the SMT solver, rechecked exactly (``smt_cases``).

The runs of step 2 are written as ``simulation.run.completed`` and ``simulation.sample.received``.
Each candidate that survives the exact recheck becomes ``counterexample.found``, at most one per
step and none twice for the same point. Such a counterexample stays ``OPEN``: only a checker
confirms it, and this agent never calls one. Its role ``COUNTEREXAMPLE_GENERATOR`` may call the
SMT solver and the simulation engine and write these three event types, nothing else.

Without a candidate the agent writes no ``hypothesis.created`` and changes no epistemic level: not
finding a counterexample is not evidence for the statement, and the result says so. A step that
fails or times out does not discard the candidates of the other steps; if no candidate was found,
the result is a ``FAILURE`` that names the failed steps.
"""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mathlab.agents.experimental_agent import emit_outcomes
from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus
from mathlab.core.contracts import (
    EngineFailureError,
    EngineTimeoutError,
    RequestContext,
    SimulationEngine,
)
from mathlab.engines.smt_engine import SmtEngine
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.permissions import AgentRole, Tool
from mathlab.problems.target_conjecture import MAX_CHARACTERS, conjecture_from_lean
from mathlab.refutation import (
    Candidate,
    Conjecture,
    RefutationError,
    check_domains,
    counterexample_found,
    ordered_candidates,
    random_cases,
    smt_cases,
    special_cases,
)
from mathlab.storage.artifacts import ArtifactStore

VERSION = "0.1.0"

_STEP_ERRORS = (EngineFailureError, EngineTimeoutError, RefutationError)


class CounterexampleSearchInput(BaseModel):
    """What the agent reads from ``AgentTask.input``; every other key is dropped.

    The statement is either ``conjecture``, or ``statement_id`` together with ``lean_statement``.
    """

    model_config = ConfigDict(frozen=True, extra="ignore")

    problem_id: UUID
    conjecture: Conjecture | None = None
    statement_id: UUID | None = None
    lean_statement: str | None = Field(default=None, min_length=1, max_length=MAX_CHARACTERS)
    seed: int = 0
    """Seed of the random points, so that a repeated search samples the same points."""
    proof_node_id: UUID | None = None

    @model_validator(mode="after")
    def _one_statement(self) -> Self:
        given = self.statement_id is not None, self.lean_statement is not None
        if self.conjecture is not None:
            if any(given):
                raise ValueError("give a conjecture or a Lean statement, not both")
        elif not all(given):
            raise ValueError("give a conjecture or both statement_id and lean_statement")
        return self


class CounterexampleAgent:
    """Searches for counterexamples to one statement per task."""

    role = AgentRole.COUNTEREXAMPLE_GENERATOR

    def __init__(
        self,
        smt: SmtEngine,
        engine: SimulationEngine,
        *,
        store: ArtifactStore | None = None,
        timeout_seconds: float = 120.0,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """``store`` keeps the full simulation results as artifacts."""
        self._smt = smt
        self._engine = engine
        self._store = store
        self._clock = clock
        self.timeout_seconds = timeout_seconds

    @property
    def version(self) -> str:
        return VERSION

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        """Search for a counterexample; a statement that cannot be tested is a ``FAILURE``.

        Raises:
            pydantic.ValidationError: If the task input is not valid.
            EngineUnavailableError: If an engine cannot run.
        """
        data = CounterexampleSearchInput.model_validate(task.input)
        conjecture = data.conjecture
        if conjecture is None:
            assert data.statement_id is not None and data.lean_statement is not None
            conjecture = conjecture_from_lean(data.lean_statement, data.statement_id)
            if conjecture is None:
                return _result(
                    task,
                    AgentResultStatus.FAILURE,
                    action="the statement is outside the supported fragment",
                )
        await ctx.checkpoint()
        try:
            check_domains(conjecture)
            # Exact arithmetic over many points must not stall the server's event loop (F-07.20).
            found: list[Candidate] = await asyncio.to_thread(special_cases, conjecture)
        except RefutationError as error:
            return _result(task, AgentResultStatus.FAILURE, action=str(error))
        evidence: list[UUID] = []
        problems: list[str] = []
        solver: str | None = None

        try:
            with ctx.tool(Tool.SIMULATION_RUN):
                outcome, sampled = await random_cases(
                    self._engine,
                    conjecture,
                    self._request(task, ctx, "simulation"),
                    problem_id=data.problem_id,
                    created_at=self._clock(),
                    seed=data.seed,
                    store=self._store,
                )
        except _STEP_ERRORS as error:
            problems.append(f"random points: {error}")
        else:
            await emit_outcomes(ctx, [outcome], data.proof_node_id, store=self._store)
            evidence.append(outcome.run.id)
            found += sampled

        try:
            with ctx.tool(Tool.SMT_SOLVE):
                answer, solved = await smt_cases(
                    self._smt, conjecture, self._request(task, ctx, "smt")
                )
        except _STEP_ERRORS as error:
            problems.append(f"smt: {error}")
        else:
            solver = answer.status.value
            found += solved

        candidates = _distinct(ordered_candidates(found))
        if candidates:
            events = [counterexample_found(conjecture, c) for c in candidates]
            for event in events:
                ctx.emit("counterexample.found", event, proof_node_id=data.proof_node_id)
            return _result(
                task,
                AgentResultStatus.SUCCESS,
                evidence=[*evidence, *(e.counterexample_id for e in events)],
                action="check the counterexample formally",
            )
        if problems:
            return _result(
                task,
                AgentResultStatus.FAILURE,
                evidence=evidence,
                action=f"the search did not complete: {'; '.join(problems)}",
            )
        return _result(
            task,
            AgentResultStatus.PARTIAL_SUCCESS,
            evidence=evidence,
            action=f"no counterexample found (solver: {solver}); this does not prove the statement",
        )

    def _request(self, task: AgentTask, ctx: AgentContext, step: str) -> RequestContext:
        return RequestContext(
            trace_id=ctx.trace_id,
            idempotency_key=f"{task.task_id}:{ctx.execution_id}:{step}",
            timeout_seconds=self.timeout_seconds,
        )


def _distinct(candidates: list[Candidate]) -> list[Candidate]:
    """``candidates`` without a later one that has the assignment of an earlier one.

    The solver and the special values often name the same point; one event is enough for it.
    """
    kept: list[Candidate] = []
    for candidate in candidates:
        if all(candidate.assignment != other.assignment for other in kept):
            kept.append(candidate)
    return kept


def _result(
    task: AgentTask,
    status: AgentResultStatus,
    *,
    evidence: list[UUID] | None = None,
    action: str | None = None,
) -> AgentResultMessage:
    return AgentResultMessage(
        task_id=task.task_id,
        agent=task.agent_id,
        status=status,
        method="counterexample search",
        verification={},
        evidence_ids=tuple(str(e) for e in evidence or ()),
        generated_lemmas=(),
        remaining_goals=0,
        recommended_next_action=action,
    )


__all__ = [
    "VERSION",
    "CounterexampleAgent",
    "CounterexampleSearchInput",
]
