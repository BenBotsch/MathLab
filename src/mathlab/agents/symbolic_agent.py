"""Symbolic Agent: CAS, exact transformations and symbolic solvers (ARCH §6.2; F-07.08).

The agent runs one task of one of two kinds:

``calculation``
    Applies CAS operations (``simplify``, ``expand``, ``factor``, ``solve``, ``evaluate``) with the
    pipeline of F-05.02 and writes ``symbolic.calculation.completed``. If the run has a
    reconstructor, the orchestrator then tries to prove the identity in Lean (F-05.12).
``solver``
    Gives the hypotheses and the negated claim of a conjecture to the SMT solver (F-05.03).
    ``unsat`` becomes a ``symbolic.calculation.completed`` with operation ``smt``. A ``sat`` model
    that violates the conjecture exactly becomes ``counterexample.found``, which stays ``OPEN``
    until a checker confirms it. ``unknown`` and any other model say nothing and write nothing.

Epistemic levels: a result is at most ``SYMBOLICALLY_DERIVED``. The level belongs to the
calculation; the agent changes neither the level nor the verification status of a statement. Its
role ``SYMBOLIC`` cannot call the checker or write verification results.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus
from mathlab.core.contracts import (
    EngineFailureError,
    EngineTimeoutError,
    RequestContext,
    SymbolicEngine,
)
from mathlab.core.event_types import SymbolicAssumption, SymbolicCalculationCompleted
from mathlab.core.levels import EpistemicLevel
from mathlab.engines.smt_engine import SmtEngine, supports_statement
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.permissions import AgentRole, Tool
from mathlab.refutation import Conjecture, RefutationError, counterexample_found, smt_cases
from mathlab.symbolic_pipeline import EVENT_TYPE, run_pipeline
from mathlab.visualization_events import EVENT_TYPE as VISUALIZATION_EVENT
from mathlab.visualization_events import calculation_equation

VERSION = "0.1.0"
SMT_OPERATION = "smt"


class CalculationInput(BaseModel):
    """CAS operations applied in order to ``expression``."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    kind: Literal["calculation"]
    formal_statement_id: UUID
    """The statement the calculation is evidence about."""
    expression: str = Field(min_length=1)
    operations: tuple[str, ...] = Field(min_length=1)
    assumptions: tuple[SymbolicAssumption, ...] = ()
    proof_node_id: UUID | None = None


class SolverInput(BaseModel):
    """A conjecture whose negation goes to the SMT solver."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    kind: Literal["solver"]
    conjecture: Conjecture
    proof_node_id: UUID | None = None


_INPUT: TypeAdapter[CalculationInput | SolverInput] = TypeAdapter(
    Annotated[CalculationInput | SolverInput, Field(discriminator="kind")]
)


class SymbolicAgent:
    """Runs one symbolic task with the injected CAS and SMT engines."""

    role = AgentRole.SYMBOLIC

    def __init__(
        self,
        cas: SymbolicEngine,
        smt: SmtEngine,
        *,
        timeout_seconds: float = 120.0,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._cas = cas
        self._smt = smt
        self._clock = clock
        self.timeout_seconds = timeout_seconds

    @property
    def version(self) -> str:
        return VERSION

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        """Run ``task``; an unusable input expression or a timeout is a ``FAILURE`` result.

        Raises:
            pydantic.ValidationError: If the task input matches neither kind.
            EngineUnavailableError: If an engine cannot run.
        """
        data = _INPUT.validate_python(task.input)
        await ctx.checkpoint()
        request = RequestContext(
            trace_id=ctx.trace_id,
            idempotency_key=f"{task.task_id}:{ctx.execution_id}",
            timeout_seconds=self.timeout_seconds,
        )
        try:
            if isinstance(data, CalculationInput):
                return await self._calculate(data, task, ctx, request)
            return await self._solve(data, task, ctx, request)
        except (EngineFailureError, EngineTimeoutError, RefutationError) as error:
            return _result(task, data.kind, AgentResultStatus.FAILURE, action=str(error))

    async def _calculate(
        self, data: CalculationInput, task: AgentTask, ctx: AgentContext, request: RequestContext
    ) -> AgentResultMessage:
        with ctx.tool(Tool.SYMBOLIC_COMPUTE):
            result = await run_pipeline(
                self._cas,
                data.expression,
                data.operations,
                formal_statement_id=data.formal_statement_id,
                # Only the level of this calculation is reported, not that of the statement.
                current_level=EpistemicLevel.CONJECTURED,
                ctx=request,
                assumptions=data.assumptions,
                now=self._clock(),
            )
        ctx.emit(EVENT_TYPE, result.payload, proof_node_id=data.proof_node_id)
        equation = calculation_equation(result.payload)
        if equation is not None:
            ctx.emit(VISUALIZATION_EVENT, equation, proof_node_id=data.proof_node_id)
        return _result(
            task,
            data.kind,
            AgentResultStatus.SUCCESS,
            evidence=(str(result.evidence.id),),
            action="prove the result formally",
        )

    async def _solve(
        self, data: SolverInput, task: AgentTask, ctx: AgentContext, request: RequestContext
    ) -> AgentResultMessage:
        conjecture = data.conjecture
        with ctx.tool(Tool.SMT_SOLVE):
            answer, candidates = await smt_cases(self._smt, conjecture, request)
        if supports_statement(answer):
            evidence_id = uuid4()
            payload = SymbolicCalculationCompleted(
                operation=SMT_OPERATION,
                expression=conjecture.text,
                result=f"negation is {answer.status.value}",
                source=answer.solver.value,
                source_version=answer.solver_version,
                assumptions=tuple(
                    SymbolicAssumption(symbol=name, domain=domain)
                    for name, domain in conjecture.variables.items()
                ),
                formal_statement_id=conjecture.statement_id,
                evidence_id=evidence_id,
            )
            ctx.emit(EVENT_TYPE, payload, proof_node_id=data.proof_node_id)
            return _result(
                task,
                data.kind,
                AgentResultStatus.SUCCESS,
                evidence=(str(evidence_id),),
                action="prove the result formally",
            )
        if candidates:
            found = counterexample_found(conjecture, candidates[0])
            ctx.emit("counterexample.found", found, proof_node_id=data.proof_node_id)
            return _result(
                task,
                data.kind,
                AgentResultStatus.SUCCESS,
                evidence=(str(found.counterexample_id),),
                action="check the counterexample formally",
            )
        reason = answer.reason or "no exact counterexample in the model"
        return _result(
            task,
            data.kind,
            AgentResultStatus.FAILURE,
            action=f"solver answered {answer.status.value}: {reason}",
        )


def _result(
    task: AgentTask,
    kind: str,
    status: AgentResultStatus,
    *,
    evidence: tuple[str, ...] = (),
    action: str | None = None,
) -> AgentResultMessage:
    return AgentResultMessage(
        task_id=task.task_id,
        agent=task.agent_id,
        status=status,
        method=f"symbolic {kind}",
        verification={},
        evidence_ids=evidence,
        generated_lemmas=(),
        remaining_goals=0,
        recommended_next_action=action,
    )


__all__ = ["SMT_OPERATION", "VERSION", "CalculationInput", "SolverInput", "SymbolicAgent"]
