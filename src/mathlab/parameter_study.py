"""Parameter studies (ARCH §12.2 example x³ − αx + 1, §3.1; UI §11.3; F-05.05).

A study varies one parameter systematically with the simulation workflow (F-05.04):

* ``study_root_count`` scans the real root count of a polynomial whose coefficients depend on
  the parameter. Every change of the count is a critical value; a second, finer run over the
  bracketing interval narrows it. Between the critical values the count is constant, which
  gives the parameter ranges.
* ``study_sign_changes`` scans an expression in one variable and narrows every sign change the
  same way.

Each finding becomes a ``hypothesis.created`` payload at ``NUMERICALLY_SUPPORTED`` that lists the
``SimulationRun`` entities it came from. The hypothesis states what the grid showed, with the
bracketing interval; the general statement still has to be proven separately (ARCH §12.2).
"""

# ruff: noqa: RUF002  (mathematical notation in docstrings)

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from pydantic import AwareDatetime

from mathlab.core.contracts import RequestContext, SimulationEngine
from mathlab.core.entities import SimulationRun
from mathlab.core.event_types import HypothesisCreated
from mathlab.simulation import SimulationOutcome, SimulationSpec, simulate
from mathlab.storage.artifacts import ArtifactStore

COARSE_STEPS = 1001
FINE_STEPS = 1001


@dataclass(frozen=True)
class CriticalValue:
    """A parameter value where the observed quantity changes, bracketed by ``[low, high]``."""

    low: float
    high: float
    before: Any
    after: Any

    @property
    def estimate(self) -> float:
        return (self.low + self.high) / 2

    @property
    def width(self) -> float:
        return self.high - self.low


@dataclass(frozen=True)
class ParameterRange:
    """A parameter interval with a constant root count."""

    low: float
    high: float
    count: int


@dataclass(frozen=True)
class ParameterStudy:
    outcomes: tuple[SimulationOutcome, ...]
    critical_values: tuple[CriticalValue, ...]
    ranges: tuple[ParameterRange, ...]
    hypotheses: tuple[HypothesisCreated, ...]

    @property
    def runs(self) -> tuple[SimulationRun, ...]:
        return tuple(o.run for o in self.outcomes)


class _Runner:
    def __init__(
        self,
        engine: SimulationEngine,
        ctx: RequestContext,
        problem_id: UUID,
        created_at: AwareDatetime,
        store: ArtifactStore | None,
        model_version: str | None,
        seed: int,
        tolerance: float,
    ) -> None:
        self.engine, self.ctx, self.problem_id = engine, ctx, problem_id
        self.created_at, self.store, self.model_version = created_at, store, model_version
        self.seed, self.tolerance = seed, tolerance
        self.outcomes: list[SimulationOutcome] = []

    async def __call__(self, experiment: str, parameters: dict[str, Any]) -> SimulationOutcome:
        spec = SimulationSpec.model_validate(
            {
                "experiment": experiment,
                "parameters": parameters,
                "seed": self.seed,
                "tolerance": self.tolerance,
            }
        )
        outcome = await simulate(
            self.engine,
            spec,
            self.ctx,
            problem_id=self.problem_id,
            created_at=self.created_at,
            store=self.store,
            model_version=self.model_version,
        )
        self.outcomes.append(outcome)
        return outcome


def _hypothesis(
    statement: str, critical: CriticalValue, runs: Sequence[SimulationRun], parameter: str
) -> HypothesisCreated:
    return HypothesisCreated(
        hypothesis_id=uuid4(),
        statement=statement,
        epistemic_level="NUMERICALLY_SUPPORTED",
        simulation_run_ids=tuple(r.id for r in runs),
        findings={
            "parameter": parameter,
            "estimate": critical.estimate,
            "interval": [critical.low, critical.high],
            "before": critical.before,
            "after": critical.after,
        },
    )


def _ranges(low: float, high: float, critical: Sequence[CriticalValue]) -> list[ParameterRange]:
    if not critical:
        return []
    bounds = [low, *(c.estimate for c in critical), high]
    counts = [critical[0].before, *(c.after for c in critical)]
    return [ParameterRange(bounds[i], bounds[i + 1], int(counts[i])) for i in range(len(counts))]


async def study_root_count(
    engine: SimulationEngine,
    ctx: RequestContext,
    *,
    problem_id: UUID,
    polynomial: str,
    coefficients: Sequence[str],
    parameter: str,
    low: float,
    high: float,
    created_at: AwareDatetime,
    seed: int = 0,
    tolerance: float = 1e-7,
    store: ArtifactStore | None = None,
    model_version: str | None = None,
) -> ParameterStudy:
    """Where does the real root count of ``polynomial`` change for ``parameter`` in a range?

    ``coefficients`` are the polynomial's coefficients, highest degree first, as expressions in
    ``parameter``; ``polynomial`` is only the text used in the hypothesis.
    """
    run = _Runner(engine, ctx, problem_id, created_at, store, model_version, seed, tolerance)
    base = {"coefficients": list(coefficients), "parameter": parameter}
    coarse = await run("real_root_count", {**base, "range": [low, high], "steps": COARSE_STEPS})
    critical: list[CriticalValue] = []
    hypotheses: list[HypothesisCreated] = []
    for transition in coarse.summary.get("transitions", []):
        a, b = transition["between"]
        fine = await run("real_root_count", {**base, "range": [a, b], "steps": FINE_STEPS})
        narrowed = [
            t
            for t in fine.summary.get("transitions", [])
            if (t["from"], t["to"]) == (transition["from"], transition["to"])
        ]
        lo, hi = narrowed[0]["between"] if narrowed else (a, b)
        value = CriticalValue(float(lo), float(hi), transition["from"], transition["to"])
        critical.append(value)
        statement = (
            f"The number of real roots of {polynomial} changes from {value.before} to "
            f"{value.after} at {parameter} ≈ {value.estimate:.6g} "
            f"(between {value.low:.8g} and {value.high:.8g})."
        )
        hypotheses.append(_hypothesis(statement, value, [coarse.run, fine.run], parameter))
    return ParameterStudy(
        outcomes=tuple(run.outcomes),
        critical_values=tuple(critical),
        ranges=tuple(_ranges(low, high, critical)),
        hypotheses=tuple(hypotheses),
    )


async def study_sign_changes(
    engine: SimulationEngine,
    ctx: RequestContext,
    *,
    problem_id: UUID,
    expression: str,
    variable: str,
    low: float,
    high: float,
    created_at: AwareDatetime,
    seed: int = 0,
    tolerance: float = 1e-9,
    store: ArtifactStore | None = None,
    model_version: str | None = None,
) -> ParameterStudy:
    """Where does ``expression`` change sign for ``variable`` in ``[low, high]``?"""
    run = _Runner(engine, ctx, problem_id, created_at, store, model_version, seed, tolerance)
    base = {"expression": expression, "variable": variable}
    coarse = await run("scan", {**base, "range": [low, high], "steps": COARSE_STEPS})
    critical: list[CriticalValue] = []
    hypotheses: list[HypothesisCreated] = []
    for change in coarse.summary.get("sign_changes", []):
        a, b = change["between"]
        fine = await run("scan", {**base, "range": [a, b], "steps": FINE_STEPS})
        narrowed = fine.summary.get("sign_changes", [])
        lo, hi = narrowed[0]["between"] if narrowed else (a, b)
        value = CriticalValue(float(lo), float(hi), "sign", "sign")
        critical.append(value)
        statement = (
            f"{expression} changes sign at {variable} ≈ {value.estimate:.6g} "
            f"(between {value.low:.8g} and {value.high:.8g})."
        )
        hypotheses.append(_hypothesis(statement, value, [coarse.run, fine.run], variable))
    return ParameterStudy(
        outcomes=tuple(run.outcomes),
        critical_values=tuple(critical),
        ranges=(),
        hypotheses=tuple(hypotheses),
    )


__all__ = [
    "COARSE_STEPS",
    "FINE_STEPS",
    "CriticalValue",
    "ParameterRange",
    "ParameterStudy",
    "study_root_count",
    "study_sign_changes",
]
