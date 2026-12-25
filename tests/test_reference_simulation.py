"""Reference scenario x^3 - a*x + 1 of the simulation workspace (UI §11.3; F-21.04).

One run sweeps the parameter, derives the factorisation at a double root symbolically and has the
identity checked by Lean. The test with real engines needs ``MATHLAB_TEST_NUMERIC_IMAGE``,
``MATHLAB_TEST_SYMPY_IMAGE`` and ``MATHLAB_TEST_LEAN_IMAGE``.
"""

import asyncio
import os
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from pydantic import JsonValue

from mathlab.agents.experimental_agent import ExperimentalAgent
from mathlab.agents.symbolic_agent import SymbolicAgent
from mathlab.core.contracts import (
    RequestContext,
    SimulationRequest,
    SimulationResponse,
    SymbolicRequest,
    SymbolicResponse,
)
from mathlab.core.event_types import SymbolicCalculationCompleted, SymbolicReconstructionCompleted
from mathlab.engines.lean_check import TOOLCHAIN, LeanChecker
from mathlab.engines.smt_engine import SmtStatus
from mathlab.engines.sympy_engine import SymPyEngine
from mathlab.orchestrator import AgentTask
from mathlab.proofs.lemmas import LemmaTargets
from mathlab.proofs.reconstruction import reconstruct_calculation
from mathlab.simulation import NumericEngine
from mathlab.storage.artifacts import FileSystemArtifactStore
from test_computation_agents import PROBLEM, STATEMENT, FakeCas, FakeNumeric, FakeSmt
from test_orchestrator import NOW, MemorySink, orchestrator
from test_run_reconstruction import LemmaChecker

NUMERIC = os.environ.get("MATHLAB_TEST_NUMERIC_IMAGE")
SYMPY = os.environ.get("MATHLAB_TEST_SYMPY_IMAGE")
LEAN = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")
CRITICAL = 3 / 4 ** (1 / 3)
SIMULATION = "simulation.run.completed"
CALCULATION = "symbolic.calculation.completed"
RECONSTRUCTION = "symbolic.reconstruction.completed"


class CubicNumeric(FakeNumeric):
    """Answers a root count sweep with the known critical value."""

    def __init__(self) -> None:
        super().__init__({})

    async def simulate(self, request: SimulationRequest, ctx: RequestContext) -> SimulationResponse:
        low, high = cast("list[float]", request.parameters["range"])
        width = (high - low) / 1000
        between = [CRITICAL - width / 2, CRITICAL + width / 2]
        rows = [
            {"index": i, "point": {"a": a}, "value": count}
            for i, (a, count) in enumerate([(low, 1), (high, 3)])
        ]
        transitions = [{"between": between, "from": 1, "to": 3}]
        return SimulationResponse(summary={"samples": rows, "transitions": transitions})


class CubicCas(FakeCas):
    async def compute(self, request: SymbolicRequest, ctx: RequestContext) -> SymbolicResponse:
        return SymbolicResponse(result="2*r**3 - 3*r**2*x + x**3")


def reference_run(
    tmp_path: Path, numeric: Any, cas: Any, checker: Any, lemmas: LemmaTargets
) -> MemorySink:
    """With a double root r, x^3 - a*x + 1 = (x - r)^2 (x + 2r), so a = 3r^2 and 2r^3 = 1."""
    store = FileSystemArtifactStore(tmp_path)

    async def reconstruct(
        calculation: SymbolicCalculationCompleted, trace_id: UUID
    ) -> SymbolicReconstructionCompleted | None:
        ctx = RequestContext(trace_id=trace_id, idempotency_key=str(uuid4()), timeout_seconds=300)
        return await reconstruct_calculation(
            calculation, lemmas, checker, store, ctx, created_at=NOW
        )

    agents = {
        "experimental": ExperimentalAgent(numeric, clock=lambda: NOW),
        "symbolic": SymbolicAgent(
            cas, FakeSmt(SmtStatus.UNKNOWN), clock=lambda: NOW, timeout_seconds=60
        ),
    }
    sweep: dict[str, JsonValue] = {
        "study": "root_count",
        "polynomial": "x^3 - a*x + 1",
        "coefficients": ["1", "0", "-a", "1"],
        "parameter": "a",
        "low": 0,
        "high": 4,
    }
    calculation: dict[str, JsonValue] = {
        "kind": "calculation",
        "formal_statement_id": STATEMENT,
        "expression": "(x - r)**2*(x + 2*r)",
        "operations": ["expand"],
        "assumptions": [{"symbol": s, "domain": "real"} for s in ("x", "r")],
    }
    tasks = [
        AgentTask(
            task_id="sweep",
            agent_id="experimental",
            input={"kind": "sweep", "problem_id": PROBLEM, "seed": 7, "sweep": sweep},
        ),
        AgentTask(task_id="derive", agent_id="symbolic", input=calculation),
    ]
    sink = MemorySink()
    run = orchestrator(sink, agents, reconstruct=reconstruct, budget={"max_runtime_seconds": 600})
    asyncio.run(run.execute(tasks))
    return sink


def check_separate_events(sink: MemorySink) -> None:
    coarse, fine = sink.of(SIMULATION)
    for simulation in (coarse, fine):
        assert simulation["experiment"] == "real_root_count"
        assert simulation["parameters"]["parameter"] == "a"
        assert (simulation["seed"], simulation["precision"]) == (7, "float64")
        assert simulation["tool_version"] == "numpy@2.3.4"
        assert simulation["result_class"] == "EXPERIMENTAL"
    [hypothesis] = sink.of("hypothesis.created")
    assert hypothesis["epistemic_level"] == "NUMERICALLY_SUPPORTED"
    assert hypothesis["findings"]["estimate"] == pytest.approx(CRITICAL, abs=1e-3)
    runs = [coarse["simulation_run_id"], fine["simulation_run_id"]]
    assert hypothesis["simulation_run_ids"] == runs

    [calculation] = sink.of(CALCULATION)
    assert calculation["epistemic_level"] == "SYMBOLICALLY_DERIVED"
    [check] = sink.of(RECONSTRUCTION)
    assert check["evidence_id"] == calculation["evidence_id"]


def test_numeric_symbolic_and_formal_results_have_separate_events(tmp_path: Path) -> None:
    for accepted, level in (
        ({"by ring"}, "FORMALLY_VERIFIED"),
        (set[str](), "SYMBOLICALLY_DERIVED"),
    ):
        checker = LemmaChecker(accepted)
        checker.lemmas = lemmas = LemmaTargets(TOOLCHAIN)
        sink = reference_run(tmp_path, CubicNumeric(), CubicCas(), checker, lemmas)
        check_separate_events(sink)
        [check] = sink.of(RECONSTRUCTION)
        assert check["epistemic_level"] == level
        assert (check["verification_result_id"] is not None) == bool(accepted)


@pytest.mark.skipif(not (NUMERIC and SYMPY and LEAN), reason="engine test images not all set")
def test_reference_scenario_with_real_engines(tmp_path: Path) -> None:
    assert NUMERIC and SYMPY and LEAN
    lemmas = LemmaTargets(TOOLCHAIN)
    checker = LeanChecker(LEAN, targets=lemmas.get)
    sink = reference_run(tmp_path, NumericEngine(NUMERIC), SymPyEngine(SYMPY), checker, lemmas)
    check_separate_events(sink)
    assert sink.of(RECONSTRUCTION)[0]["epistemic_level"] == "FORMALLY_VERIFIED"
