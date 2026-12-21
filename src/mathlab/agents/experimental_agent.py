"""Experimental Agent: simulations, parameter sweeps, counterexample tests (ARCH §6.2; F-07.08).

The agent runs one task of one of three kinds. Every simulation is written as
``simulation.run.completed`` with its settings and findings, followed by its samples (F-21.04):

``simulation``
    Runs a ``SimulationSpec`` (F-05.04) and writes its samples. If the experiment tested a claim
    (``sample`` with ``claim``, ``series``) and no point violated it, the claim, restricted to the
    tested range, becomes a ``hypothesis.created``. Violating samples are always written, but
    floating point alone yields no counterexample.
``sweep``
    Varies one parameter (F-05.05) and writes the samples and one hypothesis per critical value.
``counterexample``
    Tests a conjecture at special values and random points (F-05.06). Violations are rechecked with
    exact arithmetic and written as ``counterexample.found``, at most one per search step; they
    stay ``OPEN`` until a checker confirms them. Without a violation the conjecture is reported as
    a hypothesis.

Epistemic levels: a result is at most ``NUMERICALLY_SUPPORTED``. A counterexample test in which no
exactly checked point satisfied the hypotheses supports nothing, so that hypothesis stays
``CONJECTURED``. The agent changes neither the level nor the verification status of a statement.
Its role ``EXPERIMENTAL`` cannot call the checker or write verification results.
"""

import asyncio
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus
from mathlab.core.contracts import (
    EngineFailureError,
    EngineTimeoutError,
    RequestContext,
    SimulationEngine,
)
from mathlab.core.entities import SimulationRun
from mathlab.core.event_types import HypothesisCreated, SimulationSampleReceived
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.parameter_study import study_root_count, study_sign_changes
from mathlab.permissions import AgentRole, Tool
from mathlab.refutation import (
    Conjecture,
    RefutationError,
    confirming_special_points,
    counterexample_found,
    ordered_candidates,
    random_cases,
    special_cases,
)
from mathlab.simulation import SimulationOutcome, SimulationSpec, simulate
from mathlab.static_figure import with_static_figure
from mathlab.storage.artifacts import ArtifactStore
from mathlab.visualization_events import EVENT_TYPE as VISUALIZATION_EVENT
from mathlab.visualization_events import sample_plot

VERSION = "0.1.0"


class _Input(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    problem_id: UUID
    proof_node_id: UUID | None = None


class SimulationInput(_Input):
    kind: Literal["simulation"]
    spec: SimulationSpec
    version: int = Field(default=1, ge=1)
    """Experiment version; the orchestrator raises it when a person changes the settings."""
    derived_from: UUID | None = None
    """The simulation run whose settings were changed (F-20.08)."""


class RootCountSweep(BaseModel):
    """Where does the number of real roots change?"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    study: Literal["root_count"]
    polynomial: str = Field(min_length=1)
    coefficients: tuple[str, ...] = Field(min_length=2)
    parameter: str = Field(min_length=1)
    low: float
    high: float


class SignChangeSweep(BaseModel):
    """Where does an expression change its sign?"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    study: Literal["sign_changes"]
    expression: str = Field(min_length=1)
    variable: str = Field(min_length=1)
    low: float
    high: float


class SweepInput(_Input):
    kind: Literal["sweep"]
    sweep: Annotated[RootCountSweep | SignChangeSweep, Field(discriminator="study")]
    seed: int = 0


class CounterexampleInput(_Input):
    kind: Literal["counterexample"]
    conjecture: Conjecture
    seed: int = 0


_AnyInput = SimulationInput | SweepInput | CounterexampleInput
_INPUT: TypeAdapter[_AnyInput] = TypeAdapter(Annotated[_AnyInput, Field(discriminator="kind")])


def claim_under_test(spec: SimulationSpec) -> str | None:
    """The claim ``spec`` tests, restricted to the tested range; ``None`` if it tests none."""
    p = spec.parameters
    if spec.experiment == "sample" and p.get("claim") is not None:
        ranges = ", ".join(f"{n} in [{r[0]}, {r[1]}]" for n, r in sorted(p["ranges"].items()))
        return f"{p['expression']} {p['claim']['relation']} {p['claim']['bound']} for {ranges}"
    if spec.experiment == "series":
        index, variable = p.get("index", "k"), p.get("variable", "n")
        low, high = p["range"]
        return (
            f"Sum({p['term']}, ({index}, {p.get('start', 1)}, {variable})) == {p['compare']} "
            f"for integers {variable} in [{low}, {high}]"
        )
    return None


def simulation_hypothesis(
    spec: SimulationSpec, outcome: SimulationOutcome
) -> HypothesisCreated | None:
    """The tested claim at ``NUMERICALLY_SUPPORTED``; ``None`` if untested or violated."""
    claim = claim_under_test(spec)
    count = outcome.summary.get("count", 0)
    if claim is None or outcome.summary.get("violations") != 0 or count < 1:
        return None
    return HypothesisCreated(
        hypothesis_id=uuid4(),
        statement=claim,
        epistemic_level="NUMERICALLY_SUPPORTED",
        simulation_run_ids=(outcome.run.id,),
        findings={"tested_points": count, "violations": 0, **_settings(outcome.run)},
    )


def _settings(run: SimulationRun) -> dict[str, Any]:
    """What is needed to repeat ``run``."""
    return {
        "seed": run.seed,
        "precision": run.precision,
        "tolerance": run.tolerance,
        "tool_version": run.tool_version,
    }


def _samples(outcome: SimulationOutcome) -> list[SimulationSampleReceived]:
    """Reported samples plus the violating ones, which thinning may have dropped."""
    rows = {s.sample_index: s for s in outcome.samples}
    for row in outcome.counterexamples:
        index = int(row["index"])
        rows.setdefault(
            index,
            SimulationSampleReceived(
                simulation_run_id=outcome.run.id,
                sample_index=index,
                values={k: v for k, v in row.items() if k != "index"},
            ),
        )
    return [rows[i] for i in sorted(rows)]


class ExperimentalAgent:
    """Runs one numerical task with the injected simulation engine."""

    role = AgentRole.EXPERIMENTAL

    def __init__(
        self,
        engine: SimulationEngine,
        *,
        store: ArtifactStore | None = None,
        timeout_seconds: float = 120.0,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """``store`` keeps the full simulation results as artifacts."""
        self._engine = engine
        self._store = store
        self._clock = clock
        self.timeout_seconds = timeout_seconds

    @property
    def version(self) -> str:
        return VERSION

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        """Run ``task``; an unusable experiment or a timeout is a ``FAILURE`` result.

        Raises:
            pydantic.ValidationError: If the task input matches no kind.
            EngineUnavailableError: If the engine cannot run.
        """
        data = _INPUT.validate_python(task.input)
        await ctx.checkpoint()
        request = RequestContext(
            trace_id=ctx.trace_id,
            idempotency_key=f"{task.task_id}:{ctx.execution_id}",
            timeout_seconds=self.timeout_seconds,
        )
        try:
            if isinstance(data, SimulationInput):
                return await self._simulate(data, task, ctx, request)
            if isinstance(data, SweepInput):
                return await self._sweep(data, task, ctx, request)
            return await self._test(data, task, ctx, request)
        except (EngineFailureError, EngineTimeoutError, RefutationError) as error:
            return _result(task, data.kind, AgentResultStatus.FAILURE, action=str(error))

    async def _simulate(
        self, data: SimulationInput, task: AgentTask, ctx: AgentContext, request: RequestContext
    ) -> AgentResultMessage:
        with ctx.tool(Tool.SIMULATION_RUN):
            outcome = await simulate(
                self._engine,
                data.spec,
                request,
                problem_id=data.problem_id,
                created_at=self._clock(),
                store=self._store,
                version=data.version,
                derived_from=data.derived_from,
            )
        await emit_outcomes(ctx, [outcome], data.proof_node_id, store=self._store)
        hypothesis = simulation_hypothesis(data.spec, outcome)
        if hypothesis is not None:
            ctx.emit("hypothesis.created", hypothesis, proof_node_id=data.proof_node_id)
        violated = bool(outcome.counterexamples)
        return _result(
            task,
            data.kind,
            AgentResultStatus.SUCCESS,
            evidence=[outcome.run.id],
            action="recheck the violating samples exactly" if violated else None,
        )

    async def _sweep(
        self, data: SweepInput, task: AgentTask, ctx: AgentContext, request: RequestContext
    ) -> AgentResultMessage:
        sweep = data.sweep
        with ctx.tool(Tool.SIMULATION_RUN):
            if isinstance(sweep, RootCountSweep):
                study = await study_root_count(
                    self._engine,
                    request,
                    problem_id=data.problem_id,
                    polynomial=sweep.polynomial,
                    coefficients=sweep.coefficients,
                    parameter=sweep.parameter,
                    low=sweep.low,
                    high=sweep.high,
                    created_at=self._clock(),
                    seed=data.seed,
                    store=self._store,
                )
            else:
                study = await study_sign_changes(
                    self._engine,
                    request,
                    problem_id=data.problem_id,
                    expression=sweep.expression,
                    variable=sweep.variable,
                    low=sweep.low,
                    high=sweep.high,
                    created_at=self._clock(),
                    seed=data.seed,
                    store=self._store,
                )
        await emit_outcomes(ctx, study.outcomes, data.proof_node_id, store=self._store)
        for hypothesis in study.hypotheses:
            ctx.emit("hypothesis.created", hypothesis, proof_node_id=data.proof_node_id)
        return _result(
            task, data.kind, AgentResultStatus.SUCCESS, evidence=[r.id for r in study.runs]
        )

    async def _test(
        self, data: CounterexampleInput, task: AgentTask, ctx: AgentContext, request: RequestContext
    ) -> AgentResultMessage:
        conjecture = data.conjecture
        # Exact arithmetic over many points must not stall the server's event loop (F-07.20).
        special = await asyncio.to_thread(special_cases, conjecture)
        with ctx.tool(Tool.SIMULATION_RUN):
            outcome, sampled = await random_cases(
                self._engine,
                conjecture,
                request,
                problem_id=data.problem_id,
                created_at=self._clock(),
                seed=data.seed,
                store=self._store,
            )
        run = outcome.run
        await emit_outcomes(ctx, [outcome], data.proof_node_id, store=self._store)
        candidates = ordered_candidates([*special, *sampled])
        if candidates:
            events = [counterexample_found(conjecture, c) for c in candidates]
            for found in events:
                ctx.emit("counterexample.found", found, proof_node_id=data.proof_node_id)
            return _result(
                task,
                data.kind,
                AgentResultStatus.SUCCESS,
                evidence=[run.id, *(e.counterexample_id for e in events)],
                action="check the counterexample formally",
            )
        points = await asyncio.to_thread(confirming_special_points, conjecture)
        ctx.emit(
            "hypothesis.created",
            HypothesisCreated(
                hypothesis_id=uuid4(),
                statement=conjecture.text,
                epistemic_level="NUMERICALLY_SUPPORTED" if points else "CONJECTURED",
                simulation_run_ids=(run.id,),
                findings={
                    "formal_statement_id": str(conjecture.statement_id),
                    "exact_points": points,
                    "counterexamples": 0,
                    **_settings(run),
                },
            ),
            proof_node_id=data.proof_node_id,
        )
        return _result(
            task,
            data.kind,
            AgentResultStatus.SUCCESS if points else AgentResultStatus.PARTIAL_SUCCESS,
            evidence=[run.id],
            action=None if points else "no tested point satisfied the hypotheses",
        )


async def emit_outcomes(
    ctx: AgentContext,
    outcomes: Iterable[SimulationOutcome],
    proof_node_id: UUID | None,
    *,
    store: ArtifactStore | None = None,
) -> None:
    """Write each run with its settings and findings, then its samples.

    With a ``store``, a published plot also gets its static figure (F-21.18).
    """
    for outcome in outcomes:
        ctx.emit("simulation.run.completed", outcome.completed(), proof_node_id=proof_node_id)
        for sample in _samples(outcome):
            ctx.emit("simulation.sample.received", sample, proof_node_id=proof_node_id)
        plot = sample_plot(outcome)
        if plot is not None:
            if store is not None:
                plot = await with_static_figure(plot, store)
            ctx.emit(VISUALIZATION_EVENT, plot, proof_node_id=proof_node_id)


def _result(
    task: AgentTask,
    kind: str,
    status: AgentResultStatus,
    *,
    evidence: Iterable[UUID] = (),
    action: str | None = None,
) -> AgentResultMessage:
    return AgentResultMessage(
        task_id=task.task_id,
        agent=task.agent_id,
        status=status,
        method=f"experimental {kind}",
        verification={},
        evidence_ids=tuple(str(e) for e in evidence),
        generated_lemmas=(),
        remaining_goals=0,
        recommended_next_action=action,
    )


__all__ = [
    "VERSION",
    "CounterexampleInput",
    "ExperimentalAgent",
    "RootCountSweep",
    "SignChangeSweep",
    "SimulationInput",
    "SweepInput",
    "claim_under_test",
    "emit_outcomes",
    "simulation_hypothesis",
]
