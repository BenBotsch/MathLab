"""Reference example sum of odd numbers, M2 part (F-11.15).

The end-to-end test needs the Lean image (``MATHLAB_TEST_LEAN_IMAGE``) and the numeric image
(``MATHLAB_TEST_NUMERIC_IMAGE``).
"""

import asyncio
import os
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from mathlab.agents.strategy_agents import ALGEBRA_METHOD, INDUCTION_METHOD, strategy_agents
from mathlab.benchmarks.golden_suite import confirm_task
from mathlab.benchmarks.reference_example import (
    STATEMENT,
    Observation,
    ReferenceReport,
    main,
    observe,
    separate_routes,
)
from mathlab.core.contracts import RequestContext
from mathlab.core.event_types import EVENT_PAYLOADS
from mathlab.engines.lean_check import TOOLCHAIN
from mathlab.model_adapter import FakeModelAdapter
from mathlab.problems.golden import load_golden
from mathlab.proofs.lemmas import LemmaTargets
from mathlab.simulation import NumericEngine, SimulationSpec, simulate
from test_alternative_proofs import ALGEBRAIC, BASE, BUDGET, STEP, registry
from test_simulation import CannedEngine
from test_strategy_comparison import ByTheorem, Recorder
from test_tactic_generator import NOW

LEAN = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")
NUMERIC = os.environ.get("MATHLAB_TEST_NUMERIC_IMAGE")
GOLDEN = {t.id: t for t in load_golden().tasks}


def ctx() -> RequestContext:
    return RequestContext(trace_id=uuid4(), idempotency_key="k", timeout_seconds=120)


def table(*sums: int) -> dict[str, Any]:
    rows = [
        {"index": i, "point": {"n": i + 1}, "value": s, "compare": (i + 1) ** 2,
         "match": s == (i + 1) ** 2}
        for i, s in enumerate(sums)
    ]  # fmt: skip
    bad = [r for r in rows if not r["match"]]
    return {"samples": rows, "count": len(rows), "violations": len(bad), "counterexamples": bad}


def look(summary: dict[str, Any]) -> tuple[Observation, CannedEngine]:
    engine = CannedEngine(summary)
    result = asyncio.run(observe(engine, ctx(), problem_id=uuid4(), created_at=NOW))
    return result, engine


def test_the_table_becomes_a_numerically_supported_hypothesis() -> None:
    observation, engine = look(table(1, 4, 9, 16, 25))
    (request,) = engine.requests
    assert request.experiment == "series"
    assert request.parameters["range"] == [1, 5]
    hypothesis = observation.hypothesis
    assert hypothesis is not None
    assert hypothesis.epistemic_level == "NUMERICALLY_SUPPORTED"
    assert hypothesis.statement == STATEMENT
    assert hypothesis.simulation_run_ids == (observation.simulation.run.id,)
    assert hypothesis.findings["table"] == [
        {"n": n, "sum": n * n, "square": n * n} for n in range(1, 6)
    ]
    # The payload is a registered event payload and survives storage as JSON.
    assert (
        EVENT_PAYLOADS["hypothesis.created"].model_validate_json(hypothesis.model_dump_json())
        == hypothesis
    )


def test_a_disagreeing_row_gives_no_hypothesis() -> None:
    observation, _ = look(table(1, 4, 10, 16, 25))
    assert observation.hypothesis is None
    assert observation.simulation.counterexamples[0]["point"] == {"n": 3}


def test_algebra_and_induction_are_proved_in_separate_runs() -> None:
    target = confirm_task(GOLDEN["g08"], NOW)
    checker = ByTheorem(g08=ALGEBRAIC, g08_base=BASE, g08_step=STEP)
    agents = strategy_agents(
        registry(),
        FakeModelAdapter(["by rfl"]),
        checker,
        model_name="replay",
        lemmas=(LemmaTargets(TOOLCHAIN), checker),
        max_proposals=1,
        clock=lambda: NOW,
    )
    report = separate_routes(target, agents, Recorder, budget=BUDGET, clock=lambda: NOW)
    assert [r.method for r in report.routes] == [ALGEBRA_METHOD, INDUCTION_METHOD]
    assert report.unproved == ()
    with pytest.raises(ValueError, match="missing strategy agents"):
        separate_routes(target, {}, Recorder, budget=BUDGET)


@pytest.mark.skipif(NUMERIC is None, reason="MATHLAB_TEST_NUMERIC_IMAGE not set")
def test_the_series_experiment_computes_the_table_in_the_sandbox() -> None:
    assert NUMERIC is not None
    engine = NumericEngine(NUMERIC)
    good = asyncio.run(
        simulate(
            engine,
            SimulationSpec(
                experiment="series",
                parameters={"term": "2*k - 1", "compare": "n^2", "range": [1, 5]},
                seed=0,
            ),
            ctx(),
            problem_id=uuid4(),
            created_at=NOW,
        )
    )
    assert [r["value"] for r in good.summary["samples"]] == [1, 4, 9, 16, 25]
    assert good.summary["violations"] == 0
    bad = asyncio.run(
        simulate(
            engine,
            SimulationSpec(
                experiment="series",
                parameters={"term": "2*k", "compare": "n^2", "range": [1, 3]},
                seed=0,
            ),
            ctx(),
            problem_id=uuid4(),
            created_at=NOW,
        )
    )
    assert bad.summary["violations"] == 3


@pytest.mark.skipif(
    LEAN is None or NUMERIC is None,
    reason="MATHLAB_TEST_LEAN_IMAGE or MATHLAB_TEST_NUMERIC_IMAGE not set",
)
def test_reference_example_end_to_end(tmp_path: Path) -> None:
    """F-11.15: both proofs verified separately by Lean, the table stored as evidence."""
    assert LEAN is not None and NUMERIC is not None
    argv = ["--lean-image", LEAN, "--numeric-image", NUMERIC]
    argv += ["--artifacts", str(tmp_path / "artifacts"), "--output", str(tmp_path / "out")]
    assert main(argv) == 0
    stored = (tmp_path / "out" / "g08.json").read_text(encoding="utf-8")
    report = ReferenceReport.model_validate_json(stored)
    assert report.hypothesis is not None
    assert report.hypothesis.epistemic_level == "NUMERICALLY_SUPPORTED"
    assert report.simulation_run.experiment == "series"
    assert report.simulation_run.result_artifact is not None
    assert {r.method for r in report.proofs.routes} == {ALGEBRA_METHOD, INDUCTION_METHOD}
