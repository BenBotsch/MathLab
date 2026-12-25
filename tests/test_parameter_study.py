"""Parameter studies (F-05.05).

Container tests run only when ``MATHLAB_TEST_NUMERIC_IMAGE`` names ``mathlab-numeric:latest``.
"""

import asyncio
import os
from datetime import UTC, datetime
from typing import Any, cast
from uuid import uuid4

import pytest

from mathlab.core.contracts import (
    EngineInfo,
    RequestContext,
    SimulationRequest,
    SimulationResponse,
)
from mathlab.core.event_types import HypothesisCreated
from mathlab.parameter_study import ParameterStudy, study_root_count, study_sign_changes
from mathlab.simulation import NumericEngine

IMAGE = os.environ.get("MATHLAB_TEST_NUMERIC_IMAGE")
needs_image = pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_NUMERIC_IMAGE not set")
NOW = datetime(2026, 12, 6, tzinfo=UTC)
CRITICAL = 3 / 4 ** (1 / 3)


def ctx() -> RequestContext:
    return RequestContext(trace_id=uuid4(), idempotency_key="k", timeout_seconds=120)


class BracketingEngine:
    """Answers each run with the grid cell around ``CRITICAL`` (1 to 3 roots)."""

    info = EngineInfo(name="numpy", version="2.3.4")

    def __init__(self) -> None:
        self.requests: list[SimulationRequest] = []

    async def simulate(self, request: SimulationRequest, ctx: RequestContext) -> SimulationResponse:
        self.requests.append(request)
        low, high = (float(v) for v in cast(list[float], request.parameters["range"]))
        steps = cast(int, request.parameters["steps"])
        h = (high - low) / (steps - 1)
        i = int((CRITICAL - low) // h)
        between = [low + i * h, low + (i + 1) * h]
        return SimulationResponse(
            summary={"samples": [], "transitions": [{"between": between, "from": 1, "to": 3}]}
        )


COEFFICIENTS = ["1", "0", "-a", "1"]


def root_study(engine: Any) -> ParameterStudy:
    return asyncio.run(
        study_root_count(
            engine,
            ctx(),
            problem_id=uuid4(),
            polynomial="x^3 - a*x + 1",
            coefficients=COEFFICIENTS,
            parameter="a",
            low=0.0,
            high=4.0,
            created_at=NOW,
        )
    )


def check_cubic(study: ParameterStudy) -> None:
    [critical] = study.critical_values
    assert critical.low <= CRITICAL <= critical.high
    assert critical.width < 1e-5
    assert (critical.before, critical.after) == (1, 3)
    [hypothesis] = study.hypotheses
    assert isinstance(hypothesis, HypothesisCreated)
    assert hypothesis.epistemic_level == "NUMERICALLY_SUPPORTED"
    assert hypothesis.simulation_run_ids == tuple(r.id for r in study.runs)
    assert len(study.runs) == 2
    assert "from 1 to 3" in hypothesis.statement and "1.88988" in hypothesis.statement
    assert hypothesis.findings["interval"] == [critical.low, critical.high]
    assert [(r.count, r.low, r.high) for r in study.ranges] == [
        (1, 0.0, critical.estimate),
        (3, critical.estimate, 4.0),
    ]


def test_root_count_study_refines_the_transition_into_a_hypothesis() -> None:
    engine = BracketingEngine()
    check_cubic(root_study(engine))
    coarse, fine = engine.requests
    assert fine.parameters["range"] == pytest.approx([1.888, 1.892])
    assert coarse.seed == fine.seed


def test_hypothesis_payload_stays_valid_without_new_fields() -> None:
    payload = HypothesisCreated(hypothesis_id=uuid4(), statement="s")
    assert payload.epistemic_level == "CONJECTURED" and payload.simulation_run_ids == ()


class QuietEngine:
    info = EngineInfo(name="numpy", version="2.3.4")

    async def simulate(self, request: SimulationRequest, ctx: RequestContext) -> SimulationResponse:
        return SimulationResponse(summary={"samples": [], "transitions": []})


def test_no_transition_gives_no_hypothesis() -> None:
    study = root_study(QuietEngine())
    assert study.hypotheses == () and study.ranges == () and len(study.runs) == 1


@needs_image
def test_real_cubic_transition_is_found_at_three_over_cube_root_of_four() -> None:
    check_cubic(root_study(NumericEngine(IMAGE or "unused")))


@needs_image
def test_real_sign_changes_are_found_and_narrowed() -> None:
    study = asyncio.run(
        study_sign_changes(
            NumericEngine(IMAGE or "unused"),
            ctx(),
            problem_id=uuid4(),
            expression="x^2 - 2",
            variable="x",
            low=-3.0,
            high=3.0,
            created_at=NOW,
        )
    )
    estimates = [c.estimate for c in study.critical_values]
    assert estimates == pytest.approx([-(2**0.5), 2**0.5], abs=1e-5)
    assert len(study.hypotheses) == 2 and len(study.runs) == 3
    assert all(h.epistemic_level == "NUMERICALLY_SUPPORTED" for h in study.hypotheses)
