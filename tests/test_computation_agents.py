"""Symbolic Agent and Experimental Agent (F-07.08).

The tests with real engines need ``MATHLAB_TEST_SYMPY_IMAGE``, ``MATHLAB_TEST_SMT_IMAGE`` and
``MATHLAB_TEST_NUMERIC_IMAGE``.
"""

import asyncio
import os
from typing import Any
from uuid import UUID

import pytest

from mathlab.agents.experimental_agent import ExperimentalAgent
from mathlab.agents.symbolic_agent import SymbolicAgent
from mathlab.core.contracts import (
    EngineFailureError,
    EngineInfo,
    EngineTimeoutError,
    EngineUnavailableError,
    FailureCode,
    RequestContext,
    SimulationRequest,
    SimulationResponse,
    SymbolicRequest,
    SymbolicResponse,
)
from mathlab.core.event_types import SymbolicCalculationCompleted, validate_payload
from mathlab.core.status import VerificationStatus
from mathlab.counterexamples import rebuild_counterexamples
from mathlab.engines.smt_engine import SmtEngine, SmtRequest, SmtResult, SmtSolver, SmtStatus
from mathlab.engines.sympy_engine import SymPyEngine
from mathlab.orchestrator import AgentTask
from mathlab.permissions import (
    ROLE_PERMISSIONS,
    VERIFICATION_WRITES,
    AgentRole,
    Tool,
)
from mathlab.proofs.reconstruction import UnsupportedExpressionError, identity_statement
from mathlab.simulation import NumericEngine
from mathlab.storage.artifacts import FileSystemArtifactStore
from test_orchestrator import NOW, MemorySink, orchestrator

SYMPY = os.environ.get("MATHLAB_TEST_SYMPY_IMAGE")
SMT = os.environ.get("MATHLAB_TEST_SMT_IMAGE")
NUMERIC = os.environ.get("MATHLAB_TEST_NUMERIC_IMAGE")
STATEMENT = str(UUID(int=4))
PROBLEM = str(UUID(int=2))
NODE = UUID(int=9)


class FakeCas:
    info = EngineInfo(name="sympy", version="1.13.3")

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    async def compute(self, request: SymbolicRequest, ctx: RequestContext) -> SymbolicResponse:
        if self.error is not None:
            raise self.error
        return SymbolicResponse(result=f"{request.operation}({request.expression})")


class FakeSmt(SmtEngine):
    def __init__(self, status: SmtStatus, model: dict[str, Any] | None = None) -> None:
        super().__init__("unused")
        self.status, self.model = status, model or {}

    async def check(self, request: SmtRequest, ctx: RequestContext) -> SmtResult:
        return SmtResult(
            status=self.status, solver=SmtSolver.Z3, solver_version="4.15.4.0", model=self.model
        )


class FakeNumeric:
    info = EngineInfo(name="numpy", version="2.3.4")

    def __init__(self, summary: dict[str, Any] | Exception) -> None:
        self.summary = summary

    async def simulate(self, request: SimulationRequest, ctx: RequestContext) -> SimulationResponse:
        if isinstance(self.summary, Exception):
            raise self.summary
        return SimulationResponse(summary=self.summary)


def execute(agent: Any, **data: Any) -> MemorySink:
    sink = MemorySink()
    task = AgentTask(task_id="t1", agent_id="a", input={"proof_node_id": str(NODE), **data})
    asyncio.run(orchestrator(sink, {"a": agent}).execute([task]))
    return sink


def result(sink: MemorySink) -> dict[str, Any]:
    [reported] = sink.of("agent.result.reported")
    message: dict[str, Any] = reported["message"]
    assert message["verification"] == {}
    return message


def symbolic(cas: Any = None, smt: SmtEngine | None = None) -> SymbolicAgent:
    return SymbolicAgent(
        cas or FakeCas(), smt or FakeSmt(SmtStatus.UNKNOWN), clock=lambda: NOW, timeout_seconds=60
    )


def calculation(**extra: Any) -> dict[str, Any]:
    return {
        "kind": "calculation",
        "formal_statement_id": STATEMENT,
        "expression": "(x + 1)**2",
        "operations": ["expand"],
        **extra,
    }


def conjecture(claim: str, *hypotheses: str, domain: str = "real") -> dict[str, Any]:
    return {
        "statement_id": STATEMENT,
        "variables": {"x": domain},
        "hypotheses": list(hypotheses),
        "claim": claim,
    }


def rows(*values: float) -> list[dict[str, Any]]:
    return [{"index": i, "point": {"x": v}, "value": v} for i, v in enumerate(values)]


SAMPLE = {
    "experiment": "sample",
    "seed": 7,
    "parameters": {
        "expression": "x**2",
        "ranges": {"x": [-1, 1]},
        "samples": 100,
        "claim": {"relation": ">=", "bound": 0},
    },
}


def test_roles_can_neither_verify_nor_call_the_checker() -> None:
    for role in (AgentRole.SYMBOLIC, AgentRole.EXPERIMENTAL):
        rights = ROLE_PERMISSIONS[role]
        assert not rights.events & (VERIFICATION_WRITES | {"counterexample.checked"})
        assert not rights.may_call(Tool.LEAN_VERIFY, {})
        assert not rights.may_call(Tool.MODEL_COMPLETE, {})
    assert not ROLE_PERMISSIONS[AgentRole.EXPERIMENTAL].may_emit("symbolic.calculation.completed")
    assert not ROLE_PERMISSIONS[AgentRole.SYMBOLIC].may_emit("hypothesis.created")


# --- Symbolic Agent -----------------------------------------------------------------------------


def test_calculation_is_symbolically_derived() -> None:
    assumption = {"symbol": "x", "domain": "real", "condition": None}
    sink = execute(
        symbolic(), **calculation(operations=["expand", "factor"], assumptions=[assumption])
    )
    [event] = [e for e in sink.events if e.type == "symbolic.calculation.completed"]
    assert event.payload["epistemic_level"] == "SYMBOLICALLY_DERIVED"
    assert event.payload["result"] == "factor(expand((x + 1)**2))"
    assert event.payload["formal_statement_id"] == STATEMENT
    assert event.payload["assumptions"] == [assumption]
    assert event.proof_node_id == NODE
    assert result(sink)["evidence_ids"] == [event.payload["evidence_id"]]
    assert [c["tool"] for c in sink.of("agent.tool.called")] == ["symbolic.compute"]


def test_calculation_input_cannot_raise_the_level() -> None:
    sink = execute(symbolic(), **calculation(epistemic_level="FORMALLY_VERIFIED"))
    [payload] = sink.of("symbolic.calculation.completed")
    assert payload["epistemic_level"] == "SYMBOLICALLY_DERIVED"


@pytest.mark.parametrize(
    "error", [EngineFailureError("bad input", FailureCode.SYNTAX_ERROR), EngineTimeoutError("slow")]
)
def test_failed_calculation_records_no_evidence(error: Exception) -> None:
    sink = execute(symbolic(FakeCas(error)), **calculation())
    assert sink.of("symbolic.calculation.completed") == []
    assert result(sink)["status"] == "FAILURE"
    assert result(sink)["recommended_next_action"] == str(error)
    assert [f["ok"] for f in sink.of("agent.tool.finished")] == [False]


def test_missing_engine_fails_the_agent() -> None:
    sink = execute(symbolic(FakeCas(EngineUnavailableError("no docker"))), **calculation())
    assert ("a", "FAILED") in sink.statuses()


def test_unsat_is_symbolic_evidence_without_an_identity() -> None:
    agent = symbolic(smt=FakeSmt(SmtStatus.UNSAT))
    sink = execute(agent, kind="solver", conjecture=conjecture("x**2 >= 0"))
    [event] = [e for e in sink.events if e.type == "symbolic.calculation.completed"]
    payload = validate_payload(event)
    assert isinstance(payload, SymbolicCalculationCompleted)
    assert payload.epistemic_level == "SYMBOLICALLY_DERIVED"
    assert (payload.operation, payload.source) == ("smt", "z3")
    with pytest.raises(UnsupportedExpressionError):
        identity_statement(payload, "t")


def test_sat_model_is_an_open_counterexample() -> None:
    agent = symbolic(smt=FakeSmt(SmtStatus.SAT, {"x": "1/2"}))
    sink = execute(agent, kind="solver", conjecture=conjecture("x**2 > x", "x > 0"))
    [view] = rebuild_counterexamples(sink.events).state().values()
    assert view.verification_status is VerificationStatus.OPEN
    assert view.counterexample.assignment == {"x": "1/2"}
    assert sink.of("symbolic.calculation.completed") == []


@pytest.mark.parametrize(
    ("status", "model"),
    [
        (SmtStatus.UNKNOWN, {}),
        (SmtStatus.SAT, {"x": "2"}),
        (SmtStatus.SAT, {"x": "1.4142135623?"}),
    ],
)
def test_undecided_solver_answer_records_nothing(status: SmtStatus, model: dict[str, Any]) -> None:
    sink = execute(
        symbolic(smt=FakeSmt(status, model)),
        kind="solver",
        conjecture=conjecture("x**2 > x", "x > 0"),
    )
    assert not {"symbolic.calculation.completed", "counterexample.found"} & set(sink.types())
    assert result(sink)["status"] == "FAILURE"


def test_unsupported_conjecture_is_a_failure_result() -> None:
    sink = execute(symbolic(), kind="solver", conjecture=conjecture("sin(x) > 0"))
    assert result(sink)["status"] == "FAILURE"
    assert "function" in result(sink)["recommended_next_action"]


# --- Experimental Agent -------------------------------------------------------------------------


def experimental(summary: dict[str, Any] | Exception, **kwargs: Any) -> ExperimentalAgent:
    return ExperimentalAgent(FakeNumeric(summary), clock=lambda: NOW, **kwargs)


@pytest.mark.parametrize("kind", ["simulation", "counterexample"])
def test_every_simulation_is_written_before_its_samples(kind: str) -> None:
    agent = experimental({"samples": rows(0.5), "count": 1, "violations": 0, "minimum": 0.5})
    data = {"spec": SAMPLE} if kind == "simulation" else {"conjecture": conjecture("x**2 >= 0")}
    sink = execute(agent, kind=kind, problem_id=PROBLEM, **data)
    [run] = sink.of("simulation.run.completed")
    [sample] = sink.of("simulation.sample.received")
    assert sample["simulation_run_id"] == run["simulation_run_id"]
    types = sink.types()
    assert types.index("simulation.run.completed") < types.index("simulation.sample.received")
    assert run["findings"] == {"count": 1, "violations": 0, "minimum": 0.5}
    assert run["tool_version"] == "numpy@2.3.4" and run["model_version"] is None


def test_unviolated_claim_is_numerically_supported(tmp_path: Any) -> None:
    store = FileSystemArtifactStore(tmp_path)
    agent = experimental(
        {"samples": rows(0.5, 0.7), "count": 100, "violations": 0, "counterexamples": []},
        store=store,
    )
    sink = execute(agent, kind="simulation", problem_id=PROBLEM, spec=SAMPLE)
    [hypothesis] = sink.of("hypothesis.created")
    assert hypothesis["epistemic_level"] == "NUMERICALLY_SUPPORTED"
    assert hypothesis["statement"] == "x**2 >= 0 for x in [-1, 1]"
    assert hypothesis["findings"]["seed"] == 7
    samples = sink.of("simulation.sample.received")
    assert len(samples) == 2
    assert hypothesis["simulation_run_ids"] == [samples[0]["simulation_run_id"]]
    assert result(sink)["evidence_ids"] == hypothesis["simulation_run_ids"]


def test_violated_claim_gets_no_level_and_keeps_the_violating_sample() -> None:
    bad = {"index": 42, "point": {"x": 0.1}, "value": -1.0}
    agent = experimental(
        {"samples": rows(0.5), "count": 100, "violations": 1, "counterexamples": [bad]}
    )
    sink = execute(agent, kind="simulation", problem_id=PROBLEM, spec=SAMPLE)
    assert not {"hypothesis.created", "counterexample.found"} & set(sink.types())
    assert [s["sample_index"] for s in sink.of("simulation.sample.received")] == [0, 42]
    assert result(sink)["recommended_next_action"] == "recheck the violating samples exactly"


def test_simulation_without_claim_supports_nothing() -> None:
    spec = {**SAMPLE, "parameters": {"expression": "x", "ranges": {"x": [0, 1]}}}
    agent = experimental({"samples": rows(0.5), "count": 100})
    sink = execute(agent, kind="simulation", problem_id=PROBLEM, spec=spec)
    assert sink.of("hypothesis.created") == []
    assert len(sink.of("simulation.sample.received")) == 1


def test_sweep_hypotheses_are_numerically_supported() -> None:
    agent = experimental({"samples": rows(1.0, 2.0), "sign_changes": [{"between": [1.0, 2.0]}]})
    sweep = {
        "study": "sign_changes",
        "expression": "x**2 - 2",
        "variable": "x",
        "low": 0,
        "high": 3,
    }
    sink = execute(agent, kind="sweep", problem_id=PROBLEM, sweep=sweep)
    [hypothesis] = sink.of("hypothesis.created")
    assert hypothesis["epistemic_level"] == "NUMERICALLY_SUPPORTED"
    assert len(hypothesis["simulation_run_ids"]) == 2
    assert result(sink)["evidence_ids"] == hypothesis["simulation_run_ids"]


def test_counterexamples_are_exact_and_stay_open() -> None:
    agent = experimental({"counterexamples": rows(0.9, 5.0)})
    sink = execute(
        agent,
        kind="counterexample",
        problem_id=PROBLEM,
        conjecture=conjecture("x**2 > x", "x > 0"),
    )
    views = list(rebuild_counterexamples(sink.events).state().values())
    assert [v.counterexample.assignment for v in views] == [{"x": "1/2"}, {"x": "9/10"}]
    assert {v.verification_status for v in views} == {VerificationStatus.OPEN}
    assert sink.of("hypothesis.created") == []


@pytest.mark.parametrize(
    ("hypotheses", "level", "status"),
    [
        ((), "NUMERICALLY_SUPPORTED", "SUCCESS"),
        (("x > 3", "x < 2"), "CONJECTURED", "PARTIAL_SUCCESS"),
    ],
)
def test_passed_counterexample_test_supports_only_if_a_point_applied(
    hypotheses: tuple[str, ...], level: str, status: str
) -> None:
    sink = execute(
        experimental({"counterexamples": []}),
        kind="counterexample",
        problem_id=PROBLEM,
        conjecture=conjecture("x**2 >= 0", *hypotheses),
    )
    [hypothesis] = sink.of("hypothesis.created")
    assert hypothesis["epistemic_level"] == level
    assert (hypothesis["findings"]["exact_points"] > 0) is (level == "NUMERICALLY_SUPPORTED")
    assert result(sink)["status"] == status


def test_failed_simulation_records_no_evidence() -> None:
    agent = experimental(EngineFailureError("unknown name y", FailureCode.SYNTAX_ERROR))
    sink = execute(agent, kind="simulation", problem_id=PROBLEM, spec=SAMPLE)
    assert not {"simulation.sample.received", "hypothesis.created"} & set(sink.types())
    assert result(sink)["status"] == "FAILURE"


# --- real engines -------------------------------------------------------------------------------


@pytest.mark.skipif(not (SYMPY and SMT), reason="SymPy or SMT image not set")
def test_symbolic_agent_with_real_engines() -> None:
    assert SYMPY and SMT
    agent = symbolic(SymPyEngine(SYMPY), SmtEngine(SMT))
    sink = execute(agent, **calculation())
    assert sink.of("symbolic.calculation.completed")[0]["result"] == "x**2 + 2*x + 1"
    sink = execute(agent, kind="solver", conjecture=conjecture("x**2 >= 0"))
    assert sink.of("symbolic.calculation.completed")[0]["result"] == "negation is unsat"
    sink = execute(agent, kind="solver", conjecture=conjecture("x**2 > x", "x > 0"))
    assert len(sink.of("counterexample.found")) == 1
    # The only violations are the irrational roots of two.
    sink = execute(agent, kind="solver", conjecture=conjecture("x**2 != 2"))
    assert sink.of("counterexample.found") == []
    assert result(sink)["status"] == "FAILURE"


@pytest.mark.skipif(not NUMERIC, reason="numeric image not set")
def test_experimental_agent_with_real_engine() -> None:
    assert NUMERIC
    agent = ExperimentalAgent(NumericEngine(NUMERIC), clock=lambda: NOW)
    series = {
        "experiment": "series",
        "seed": 0,
        "parameters": {"term": "2*k - 1", "compare": "n**2", "range": [1, 200]},
    }
    sink = execute(agent, kind="simulation", problem_id=PROBLEM, spec=series)
    [hypothesis] = sink.of("hypothesis.created")
    assert hypothesis["epistemic_level"] == "NUMERICALLY_SUPPORTED"
    assert hypothesis["statement"] == "Sum(2*k - 1, (k, 1, n)) == n**2 for integers n in [1, 200]"

    sweep = {
        "study": "root_count",
        "polynomial": "x^3 - a*x + 1",
        "coefficients": ["1", "0", "-a", "1"],
        "parameter": "a",
        "low": 0,
        "high": 4,
    }
    sink = execute(agent, kind="sweep", problem_id=PROBLEM, sweep=sweep)
    [hypothesis] = sink.of("hypothesis.created")
    assert hypothesis["findings"]["estimate"] == pytest.approx(1.88988, abs=1e-3)

    sink = execute(
        agent,
        kind="counterexample",
        problem_id=PROBLEM,
        conjecture=conjecture("x**2 > x", "x > 0"),
    )
    assert sink.of("counterexample.found")
    assert sink.of("hypothesis.created") == []


class LatexCas(FakeCas):
    async def compute(self, request: SymbolicRequest, ctx: RequestContext) -> SymbolicResponse:
        return SymbolicResponse(
            result="x**2 + 2*x + 1", expression_latex="(x+1)^2", result_latex="x^{2}+2x+1"
        )


def test_calculation_with_latex_publishes_an_equation() -> None:
    sink = execute(symbolic(LatexCas()), **calculation())
    [viz] = sink.of("visualization.published")
    [calc] = sink.of("symbolic.calculation.completed")
    assert viz["kind"] == "equation"
    assert viz["equation"] == "(x+1)^2 = x^{2}+2x+1"
    assert viz["epistemic_level"] == "SYMBOLICALLY_DERIVED"
    assert viz["visualization_id"] != calc["evidence_id"]
    types = sink.types()
    assert types.index("symbolic.calculation.completed") < types.index("visualization.published")


def test_calculation_without_latex_publishes_nothing() -> None:
    sink = execute(symbolic(), **calculation())
    assert sink.of("visualization.published") == []


def test_unviolated_samples_are_published_as_a_numerical_plot() -> None:
    summary = {"samples": rows(0.7, 0.5), "count": 100, "violations": 0, "counterexamples": []}
    sink = execute(experimental(summary), kind="simulation", problem_id=PROBLEM, spec=SAMPLE)
    [viz] = sink.of("visualization.published")
    assert viz["kind"] == "plot"
    assert viz["epistemic_level"] == "NUMERICALLY_SUPPORTED"
    assert viz["series"][0]["points"] == [[0.5, 0.5], [0.7, 0.7]]
    assert "not a proof" in viz["explanation"]


def test_samples_of_a_violated_claim_stay_unresolved() -> None:
    bad = {"index": 42, "point": {"x": 0.1}, "value": -1.0}
    summary = {"samples": rows(0.5), "count": 100, "violations": 1, "counterexamples": [bad]}
    sink = execute(experimental(summary), kind="simulation", problem_id=PROBLEM, spec=SAMPLE)
    [viz] = sink.of("visualization.published")
    assert viz["epistemic_level"] == "UNRESOLVED"


def test_samples_without_a_single_variable_publish_no_plot() -> None:
    two = [{"index": 0, "point": {"x": 1.0, "y": 2.0}, "value": 3.0}]
    sink = execute(
        experimental({"samples": two, "count": 1}),
        kind="simulation",
        problem_id=PROBLEM,
        spec=SAMPLE,
    )
    assert sink.of("visualization.published") == []
