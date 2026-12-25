"""Simulation workflow with seed and precision (ARCH §12.2, §12.1; UI §11.2; F-05.04).

``NumericEngine`` implements the ``SimulationEngine`` contract with NumPy in the container
sandbox (``docker/numeric.Dockerfile``, runner ``engines/numeric_runner.py``). ``simulate`` runs
the six steps of ARCH §12.2 as far as numerics reach:

1. ``SimulationSpec`` defines experiment, parameters with their ranges, seed, precision and
   tolerance.
2. The engine runs the experiment; the seed fixes the random points, so the same spec gives the
   same result.
3. The result names minimum and maximum, outliers (non-finite values or more than four standard
   deviations from the mean), violations of an optional claim as potential counterexamples and,
   for ``real_root_count``, the parameter intervals where the root count changes. ``scan`` names
   sign changes and discontinuities found on the grid.
4. and 5. Conjectures, symbolic candidates and the formal attempt are separate steps: callers
   pass the findings to the SymPy adapter, the reconstruction (F-04.10) and the checker.
6. Every result carries a ``ResultClass``. A simulation alone is always ``EXPERIMENTAL``;
   ``classify`` lifts it only from the epistemic level a later step reached.

The run is recorded as ``SimulationRun`` (seed, precision, tolerance, parameters, tool version,
requesting model version, result artifact). Events carry it as ``simulation.run.completed`` with
its settings and findings, and as ``simulation.sample.received`` per reported sample, at most 50
evenly spread over the run.
"""

import asyncio
import json
import tempfile
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from mathlab.core.contracts import (
    EngineFailureError,
    EngineInfo,
    EngineTimeoutError,
    EngineUnavailableError,
    FailureCode,
    RequestContext,
    SimulationEngine,
    SimulationRequest,
    SimulationResponse,
    call_engine,
)
from mathlab.core.entities import SimulationRun
from mathlab.core.event_types import SimulationRunCompleted, SimulationSampleReceived
from mathlab.core.failures import FailureClass
from mathlab.core.levels import EpistemicLevel
from mathlab.engines.sandbox import SandboxLimits, run_sandboxed
from mathlab.storage.artifacts import ArtifactStore

IMAGE = "mathlab-numeric:latest"
NUMPY_VERSION = "2.3.4"
"""Pinned in ``docker/numeric.Dockerfile``."""
EXPERIMENTS = ("sample", "real_root_count", "scan", "series")
_NOT_FINDINGS = {"samples", "precision", "tolerance"}
"""Parts of a summary that ``simulation.run.completed`` carries elsewhere."""
_RUNNER = Path(__file__).parent / "engines" / "numeric_runner.py"


class ResultClass(StrEnum):
    """The three classes of ARCH §12.2 step 6."""

    EXPERIMENTAL = "EXPERIMENTAL"
    SYMBOLIC = "SYMBOLIC"
    FORMALLY_VERIFIED = "FORMALLY_VERIFIED"


def classify(level: EpistemicLevel) -> ResultClass:
    """The class of a result at ``level``; anything not derived or verified is experimental."""
    if level is EpistemicLevel.FORMALLY_VERIFIED:
        return ResultClass.FORMALLY_VERIFIED
    if level is EpistemicLevel.SYMBOLICALLY_DERIVED:
        return ResultClass.SYMBOLIC
    return ResultClass.EXPERIMENTAL


class SimulationSpec(BaseModel):
    """Step 1: what to run, over which ranges, with which seed and precision."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    experiment: Literal["sample", "real_root_count", "scan", "series"]
    parameters: dict[str, Any] = Field(default_factory=dict)
    seed: int
    precision: Literal["float32", "float64"] = "float64"
    tolerance: float = Field(default=1e-9, ge=0)

    def request(self) -> SimulationRequest:
        parameters = {**self.parameters, "precision": self.precision, "tolerance": self.tolerance}
        return SimulationRequest(experiment=self.experiment, parameters=parameters, seed=self.seed)


class NumericEngine:
    """``SimulationEngine`` backed by NumPy in the container sandbox."""

    def __init__(self, image: str = IMAGE, limits: SandboxLimits | None = None) -> None:
        self._image = image
        self._limits = limits or SandboxLimits()
        self._info = EngineInfo(name="numpy", version=NUMPY_VERSION)

    @property
    def info(self) -> EngineInfo:
        return self._info

    async def simulate(self, request: SimulationRequest, ctx: RequestContext) -> SimulationResponse:
        if request.experiment not in EXPERIMENTS:
            raise EngineFailureError(
                f"unknown experiment {request.experiment}",
                FailureCode.SYNTAX_ERROR,
                trace_id=ctx.trace_id,
            )
        return await call_engine(asyncio.to_thread(self._run, request, ctx), ctx)

    def _run(self, request: SimulationRequest, ctx: RequestContext) -> SimulationResponse:
        limits = self._limits.model_copy(update={"timeout_seconds": ctx.timeout_seconds})
        with tempfile.TemporaryDirectory(prefix="mathlab-numeric-") as tmp:
            work = Path(tmp)
            (work / "request.json").write_text(request.model_dump_json(), encoding="utf-8")
            (work / "runner.py").write_text(_RUNNER.read_text(encoding="utf-8"), encoding="utf-8")
            try:
                result = run_sandboxed(self._image, ["python", "runner.py"], work, limits)
            except FileNotFoundError as error:
                raise EngineUnavailableError(
                    f"sandbox unavailable: {error}", trace_id=ctx.trace_id
                ) from error
        if result.failure_class is FailureClass.RESOURCE_EXHAUSTION:
            raise EngineTimeoutError(
                "simulation exceeded its sandbox limits", trace_id=ctx.trace_id
            )
        try:
            reply = json.loads(result.stdout.strip().splitlines()[-1])
        except (IndexError, json.JSONDecodeError) as error:
            raise EngineUnavailableError(
                f"numeric runner failed: {result.stderr[-500:]}", trace_id=ctx.trace_id
            ) from error
        if "error" in reply:
            raise EngineFailureError(
                str(reply.get("message", reply["error"])),
                FailureCode.SYNTAX_ERROR,
                trace_id=ctx.trace_id,
            )
        return SimulationResponse(summary=reply)


@dataclass(frozen=True)
class SimulationOutcome:
    run: SimulationRun
    summary: dict[str, Any]
    samples: tuple[SimulationSampleReceived, ...]
    """``simulation.sample.received`` payloads for the reported intermediate results."""
    result_class: ResultClass

    @property
    def counterexamples(self) -> list[dict[str, Any]]:
        """Sampled points that violate the claim (step 3); candidates, not proofs."""
        return list(self.summary.get("counterexamples", []))

    def completed(self) -> SimulationRunCompleted:
        """The ``simulation.run.completed`` payload: settings and findings without samples."""
        settings = self.run.model_dump(
            include={
                "experiment",
                "parameters",
                "seed",
                "precision",
                "tolerance",
                "tool_version",
                "model_version",
                "derived_from",
                "result_artifact",
            }
        )
        findings = {k: v for k, v in self.summary.items() if k not in _NOT_FINDINGS}
        return SimulationRunCompleted(
            simulation_run_id=self.run.id, version=self.run.version, findings=findings, **settings
        )


async def simulate(
    engine: SimulationEngine,
    spec: SimulationSpec,
    ctx: RequestContext,
    *,
    problem_id: UUID,
    created_at: AwareDatetime,
    store: ArtifactStore | None = None,
    model_version: str | None = None,
    version: int = 1,
    derived_from: UUID | None = None,
) -> SimulationOutcome:
    """Run ``spec`` (steps 1 to 3 and 6) and record it as a ``SimulationRun``.

    Raises:
        EngineFailureError: For an invalid experiment or expression.
        EngineTimeoutError: If the sandbox limits are exceeded.
        EngineUnavailableError: If the engine cannot run.
    """
    response = await engine.simulate(spec.request(), ctx)
    summary: dict[str, Any] = dict(response.summary)
    artifact = None
    if store is not None:
        data = json.dumps(summary, sort_keys=True).encode("utf-8")
        artifact = store.put(data, "application/json")
    run = SimulationRun(
        id=uuid4(),
        version=version,
        created_at=created_at,
        problem_id=problem_id,
        parameters=dict(spec.parameters),
        seed=spec.seed,
        precision=spec.precision,
        tolerance=float(spec.tolerance),
        experiment=spec.experiment,
        tool_version=f"{engine.info.name}@{engine.info.version}",
        model_version=model_version,
        derived_from=derived_from,
        result_artifact=artifact,
    )
    samples = tuple(
        SimulationSampleReceived(
            simulation_run_id=run.id,
            sample_index=int(row["index"]),
            values={k: v for k, v in row.items() if k != "index"},
        )
        for row in summary.get("samples", [])
    )
    return SimulationOutcome(
        run=run,
        summary=summary,
        samples=samples,
        result_class=classify(EpistemicLevel.NUMERICALLY_SUPPORTED),
    )


__all__ = [
    "EXPERIMENTS",
    "IMAGE",
    "NUMPY_VERSION",
    "NumericEngine",
    "ResultClass",
    "SimulationOutcome",
    "SimulationSpec",
    "classify",
    "simulate",
]
