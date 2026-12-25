"""Simulation workflow with seed and precision (F-05.04).

Container tests run only when ``MATHLAB_TEST_NUMERIC_IMAGE`` names the image from
``docker compose --profile engines build numeric`` (``mathlab-numeric:latest``).
"""

import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from mathlab.core.contracts import (
    EngineFailureError,
    EngineInfo,
    FailureCode,
    RequestContext,
    SimulationEngine,
    SimulationRequest,
    SimulationResponse,
)
from mathlab.core.event_types import EVENT_PAYLOADS, SimulationRunCompleted
from mathlab.core.levels import EpistemicLevel
from mathlab.simulation import (
    NumericEngine,
    ResultClass,
    SimulationSpec,
    classify,
    simulate,
)
from mathlab.storage.artifacts import FileSystemArtifactStore

IMAGE = os.environ.get("MATHLAB_TEST_NUMERIC_IMAGE")
needs_image = pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_NUMERIC_IMAGE not set")
NOW = datetime(2026, 12, 6, tzinfo=UTC)
CRITICAL = 3 / 4 ** (1 / 3)
"""Value of a at which x^3 - a*x + 1 goes from one to three real roots."""


def ctx() -> RequestContext:
    return RequestContext(trace_id=uuid4(), idempotency_key="k", timeout_seconds=120)


class CannedEngine:
    """Returns a fixed summary and records the request."""

    info = EngineInfo(name="numpy", version="2.3.4")

    def __init__(self, summary: dict[str, Any]) -> None:
        self.summary = summary
        self.requests: list[SimulationRequest] = []

    async def simulate(self, request: SimulationRequest, ctx: RequestContext) -> SimulationResponse:
        self.requests.append(request)
        return SimulationResponse(summary=self.summary)


SUMMARY: dict[str, Any] = {
    "samples": [
        {"index": 0, "point": {"x": 0.5}, "value": -0.25},
        {"index": 9, "point": {"x": 2.0}, "value": 2.0},
    ],
    "counterexamples": [{"index": 0, "point": {"x": 0.5}, "value": -0.25}],
}


def run(engine: SimulationEngine, spec: SimulationSpec, **kwargs: Any) -> Any:
    return asyncio.run(simulate(engine, spec, ctx(), problem_id=uuid4(), created_at=NOW, **kwargs))


def test_classify_maps_levels_to_the_three_classes() -> None:
    assert classify(EpistemicLevel.FORMALLY_VERIFIED) is ResultClass.FORMALLY_VERIFIED
    assert classify(EpistemicLevel.SYMBOLICALLY_DERIVED) is ResultClass.SYMBOLIC
    for level in (EpistemicLevel.NUMERICALLY_SUPPORTED, EpistemicLevel.CONJECTURED):
        assert classify(level) is ResultClass.EXPERIMENTAL
    assert {classify(level) for level in EpistemicLevel} == set(ResultClass)


def test_run_records_seed_precision_tolerance_and_versions(tmp_path: Path) -> None:
    engine = CannedEngine(SUMMARY)
    spec = SimulationSpec(
        experiment="sample",
        parameters={"expression": "x**2 - x", "ranges": {"x": [0, 3]}},
        seed=42,
        precision="float32",
        tolerance=1e-6,
    )
    store = FileSystemArtifactStore(tmp_path)
    outcome = run(engine, spec, store=store, model_version="model-x@1")
    request = engine.requests[0]
    assert request.seed == 42
    assert request.parameters["precision"] == "float32"
    assert request.parameters["tolerance"] == 1e-6
    r = outcome.run
    assert (r.seed, r.precision, r.tolerance, r.experiment) == (42, "float32", 1e-6, "sample")
    assert r.tool_version == "numpy@2.3.4" and r.model_version == "model-x@1"
    assert r.result_artifact is not None
    assert json.loads(store.get(r.result_artifact)) == SUMMARY
    assert outcome.result_class is ResultClass.EXPERIMENTAL
    assert outcome.counterexamples == SUMMARY["counterexamples"]


def test_samples_become_simulation_sample_received_payloads() -> None:
    outcome = run(CannedEngine(SUMMARY), SimulationSpec(experiment="sample", seed=1))
    assert [s.sample_index for s in outcome.samples] == [0, 9]
    assert all(s.simulation_run_id == outcome.run.id for s in outcome.samples)
    assert outcome.samples[1].values == {"point": {"x": 2.0}, "value": 2.0}
    assert EVENT_PAYLOADS["simulation.sample.received"] is type(outcome.samples[0])


def test_completed_payload_has_settings_and_findings_but_no_samples() -> None:
    spec = SimulationSpec(experiment="sample", parameters={"expression": "x"}, seed=3)
    summary = {**SUMMARY, "precision": "float64", "tolerance": 1e-9}
    outcome = run(CannedEngine(summary), spec, model_version="model-x@1")
    payload = outcome.completed()
    assert EVENT_PAYLOADS["simulation.run.completed"] is type(payload)
    assert isinstance(payload, SimulationRunCompleted)
    assert payload.simulation_run_id == outcome.run.id
    assert (payload.seed, payload.precision, payload.tolerance) == (3, "float64", 1e-9)
    assert (payload.tool_version, payload.model_version) == ("numpy@2.3.4", "model-x@1")
    assert payload.parameters == {"expression": "x"}
    assert payload.findings == {"counterexamples": SUMMARY["counterexamples"]}
    assert payload.result_class == "EXPERIMENTAL"
    with pytest.raises(ValidationError):
        type(payload).model_validate({**payload.model_dump(), "result_class": "FORMALLY_VERIFIED"})


def test_unknown_experiment_is_rejected_without_container() -> None:
    request = SimulationRequest(experiment="nope", seed=1)
    with pytest.raises(EngineFailureError) as error:
        asyncio.run(NumericEngine("unused").simulate(request, ctx()))
    assert error.value.failure_code is FailureCode.SYNTAX_ERROR


def numeric(spec: SimulationSpec) -> Any:
    return run(NumericEngine(IMAGE or "unused"), spec)


@needs_image
def test_same_seed_gives_identical_results_and_another_seed_differs() -> None:
    parameters = {"expression": "sin(x) * y", "ranges": {"x": [0, 6], "y": [-1, 1]}, "samples": 500}
    spec = SimulationSpec(experiment="sample", parameters=parameters, seed=7)
    first, second = numeric(spec), numeric(spec)
    assert first.summary == second.summary
    other = numeric(spec.model_copy(update={"seed": 8}))
    assert other.summary["samples"] != first.summary["samples"]


@needs_image
def test_claim_violations_are_counterexample_candidates() -> None:
    spec = SimulationSpec(
        experiment="sample",
        parameters={
            "expression": "x^2 - x",
            "ranges": {"x": [0, 2]},
            "samples": 1000,
            "claim": {"relation": ">", "bound": 0},
        },
        seed=3,
    )
    outcome = numeric(spec)
    assert outcome.summary["violations"] > 0
    assert all(0 <= c["point"]["x"] <= 1 for c in outcome.counterexamples)
    assert outcome.summary["minimum"]["value"] == pytest.approx(-0.25, abs=1e-3)
    assert len(outcome.samples) == 50


@needs_image
def test_outliers_and_precision_are_reported() -> None:
    spec = SimulationSpec(
        experiment="sample",
        parameters={"expression": "1 / x", "ranges": {"x": [-1, 1]}, "samples": 2000},
        seed=5,
        precision="float32",
    )
    outcome = numeric(spec)
    assert outcome.summary["precision"] == "float32"
    assert outcome.summary["outliers"]


@needs_image
def test_root_count_transition_of_the_cubic_is_found() -> None:
    spec = SimulationSpec(
        experiment="real_root_count",
        parameters={
            "coefficients": ["1", "0", "-a", "1"],
            "parameter": "a",
            "range": [0, 4],
            "steps": 4001,
        },
        seed=0,
        tolerance=1e-7,
    )
    outcome = numeric(spec)
    [transition] = outcome.summary["transitions"]
    low, high = transition["between"]
    assert low <= CRITICAL <= high and high - low < 2e-3
    assert (transition["from"], transition["to"]) == (1, 3)


@needs_image
def test_unsafe_expression_is_a_syntax_error() -> None:
    spec = SimulationSpec(
        experiment="sample",
        parameters={"expression": "__import__('os').system('x')", "ranges": {"x": [0, 1]}},
        seed=1,
    )
    with pytest.raises(EngineFailureError) as error:
        numeric(spec)
    assert error.value.failure_code is FailureCode.SYNTAX_ERROR


@needs_image
@pytest.mark.parametrize(
    ("expression", "steps", "expected"),
    [
        ("1 / (x - 1)", 1000, [1.0]),
        ("1 / (x - 1)", 5, [1.0]),  # the pole is a grid point
        ("abs(x - 0.3) / (x - 0.3)", 1000, [0.3]),
        ("log(x - 1)", 1000, [1.0]),
        ("x^3 - 2*x + 1", 1000, []),
        ("sqrt(abs(x - 1))", 1000, []),
        ("2 + 0*x", 1000, []),
    ],
)
def test_scan_reports_discontinuities(expression: str, steps: int, expected: list[float]) -> None:
    parameters = {"expression": expression, "variable": "x", "range": [0, 2], "steps": steps}
    summary = numeric(SimulationSpec(experiment="scan", parameters=parameters, seed=0)).summary
    middles = [sum(d["between"]) / 2 for d in summary["discontinuities"]]
    assert middles == pytest.approx(expected, abs=1e-6)


@needs_image
def test_scan_reports_extreme_values() -> None:
    parameters = {"expression": "(x - 1)^2", "variable": "x", "range": [0, 3], "steps": 301}
    summary = numeric(SimulationSpec(experiment="scan", parameters=parameters, seed=0)).summary
    assert summary["minimum"]["point"]["x"] == pytest.approx(1.0)
    assert (summary["maximum"]["value"], summary["non_finite"]) == (pytest.approx(4.0), 0)
