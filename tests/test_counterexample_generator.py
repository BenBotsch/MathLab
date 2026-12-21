# ruff: noqa: RUF001  (Lean notation)
"""Counterexample Generator (F-07.13).

The agent combines exact special values, random points and the SMT solver; the fakes below stand
in for the engines. The engines themselves are tested with real images in
``test_computation_agents``.
"""

import asyncio
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from mathlab.agents.counterexample_generator import CounterexampleAgent, CounterexampleSearchInput
from mathlab.core.contracts import (
    EngineFailureError,
    EngineTimeoutError,
    EngineUnavailableError,
    FailureCode,
    RequestContext,
    SimulationRequest,
    SimulationResponse,
)
from mathlab.core.status import VerificationStatus
from mathlab.counterexamples import rebuild_counterexamples
from mathlab.engines.smt_engine import SmtEngine, SmtRequest, SmtResult, SmtStatus
from mathlab.orchestrator import AgentTask
from mathlab.permissions import (
    ROLE_PERMISSIONS,
    VERIFICATION_WRITES,
    AgentRole,
    PermissionDeniedError,
    Tool,
    check_emit,
)
from test_computation_agents import FakeNumeric, FakeSmt, conjecture, rows
from test_orchestrator import NOW, MemorySink, orchestrator

STATEMENT = UUID(int=4)
PROBLEM = str(UUID(int=2))
NODE = UUID(int=9)
LEMMA = "theorem lemma_x (x : ℝ) (h : 0 < x) : x ^ 2 > x"
# Special value 1/2, sample 9/10 and the solver's 3/4 all violate x² > x for 0 < x.
CLAIM = conjecture("x**2 > x", "x > 0")


class RecordingNumeric(FakeNumeric):
    def __init__(self, summary: dict[str, Any] | Exception) -> None:
        super().__init__(summary)
        self.requests: list[SimulationRequest] = []

    async def simulate(self, request: SimulationRequest, ctx: RequestContext) -> SimulationResponse:
        self.requests.append(request)
        return await super().simulate(request, ctx)


class FailingSmt(SmtEngine):
    def __init__(self, error: Exception) -> None:
        super().__init__("unused")
        self.error = error

    async def check(self, request: SmtRequest, ctx: RequestContext) -> SmtResult:
        raise self.error


def agent(smt: SmtEngine | None = None, numeric: FakeNumeric | None = None) -> CounterexampleAgent:
    return CounterexampleAgent(
        smt or FakeSmt(SmtStatus.UNKNOWN),
        numeric or FakeNumeric({"counterexamples": []}),
        clock=lambda: NOW,
    )


def execute(subject: CounterexampleAgent, **data: Any) -> MemorySink:
    sink = MemorySink()
    task = AgentTask(
        task_id="t1",
        agent_id="a",
        input={"problem_id": PROBLEM, "proof_node_id": str(NODE), **data},
    )
    asyncio.run(orchestrator(sink, {"a": subject}).execute([task]))
    return sink


def result(sink: MemorySink) -> dict[str, Any]:
    [reported] = sink.of("agent.result.reported")
    message: dict[str, Any] = reported["message"]
    assert message["verification"] == {}
    return message


def assignments(sink: MemorySink) -> list[dict[str, Any]]:
    return [p["assignment"] for p in sink.of("counterexample.found")]


# --- finding counterexamples --------------------------------------------------------------------


def test_every_step_contributes_one_open_counterexample() -> None:
    subject = agent(
        FakeSmt(SmtStatus.SAT, {"x": "3/4"}), FakeNumeric({"counterexamples": rows(0.9, 5.0)})
    )
    sink = execute(subject, conjecture=CLAIM)
    # Solver first, then the simplest special value, then a sampled point.
    assert assignments(sink) == [{"x": "3/4"}, {"x": "1/2"}, {"x": "9/10"}]
    views = list(rebuild_counterexamples(sink.events).state().values())
    assert {v.verification_status for v in views} == {VerificationStatus.OPEN}
    assert {p["formal_statement_id"] for p in sink.of("counterexample.found")} == {str(STATEMENT)}
    assert sink.of("hypothesis.created") == []
    assert not {t for t in sink.types() if t.startswith(("proof.", "lemma.", "symbolic."))}
    assert "counterexample.checked" not in sink.types()


def test_the_run_is_written_before_its_samples_and_the_counterexamples() -> None:
    subject = agent(numeric=FakeNumeric({"samples": rows(0.5), "counterexamples": rows(0.9)}))
    sink = execute(subject, conjecture=CLAIM)
    types = sink.types()
    assert (
        types.index("simulation.run.completed")
        < types.index("simulation.sample.received")
        < types.index("counterexample.found")
    )
    [run] = sink.of("simulation.run.completed")
    message = result(sink)
    assert message["status"] == "SUCCESS"
    assert message["evidence_ids"][0] == run["simulation_run_id"]
    found = [p["counterexample_id"] for p in sink.of("counterexample.found")]
    assert message["evidence_ids"][1:] == found
    assert message["recommended_next_action"] == "check the counterexample formally"
    assert [c["tool"] for c in sink.of("agent.tool.called")] == [
        Tool.SIMULATION_RUN.value,
        Tool.SMT_SOLVE.value,
    ]
    assert all(e.proof_node_id == NODE for e in sink.events if e.type == "counterexample.found")


def test_a_point_named_twice_is_written_once() -> None:
    subject = agent(FakeSmt(SmtStatus.SAT, {"x": "1/2"}), FakeNumeric({"counterexamples": []}))
    sink = execute(subject, conjecture=CLAIM)
    assert assignments(sink) == [{"x": "1/2"}]


def test_a_model_that_is_no_violation_is_dropped() -> None:
    subject = agent(FakeSmt(SmtStatus.SAT, {"x": "2"}))
    sink = execute(subject, conjecture=CLAIM)
    assert assignments(sink) == [{"x": "1/2"}]


def test_a_lemma_is_given_as_a_lean_statement() -> None:
    sink = execute(agent(), statement_id=str(STATEMENT), lean_statement=LEMMA)
    [found] = sink.of("counterexample.found")
    assert found["assignment"] == {"x": "1/2"}
    assert found["formal_statement_id"] == str(STATEMENT)
    assert result(sink)["status"] == "SUCCESS"


def test_the_seed_of_the_sampling_comes_from_the_input() -> None:
    numeric = RecordingNumeric({"counterexamples": []})
    execute(agent(numeric=numeric), conjecture=CLAIM, seed=42)
    execute(agent(numeric=numeric), conjecture=CLAIM)
    assert [r.seed for r in numeric.requests] == [42, 0]


def test_input_cannot_verify_a_counterexample() -> None:
    sink = execute(agent(), conjecture=CLAIM, verification_status="VERIFIED", checked=True)
    [view] = rebuild_counterexamples(sink.events).state().values()
    assert view.verification_status is VerificationStatus.OPEN


# --- finding none -------------------------------------------------------------------------------


def test_no_counterexample_is_no_evidence_for_the_statement() -> None:
    subject = agent(FakeSmt(SmtStatus.UNSAT))
    sink = execute(subject, conjecture=conjecture("x**2 >= 0"))
    assert not {t for t in sink.types() if t.startswith(("counterexample.", "hypothesis."))}
    [run] = sink.of("simulation.run.completed")
    message = result(sink)
    assert message["status"] == "PARTIAL_SUCCESS"
    assert message["evidence_ids"] == [run["simulation_run_id"]]
    assert "unsat" in message["recommended_next_action"]
    assert "does not prove" in message["recommended_next_action"]


# --- failures -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "error", [EngineFailureError("bad input", FailureCode.SYNTAX_ERROR), EngineTimeoutError("slow")]
)
def test_a_failed_step_with_nothing_found_is_a_failure(error: Exception) -> None:
    sink = execute(agent(numeric=FakeNumeric(error)), conjecture=conjecture("x**2 >= 0"))
    message = result(sink)
    assert message["status"] == "FAILURE"
    assert (
        message["recommended_next_action"] == f"the search did not complete: random points: {error}"
    )
    assert [f["ok"] for f in sink.of("agent.tool.finished")] == [False, True]
    assert sink.of("simulation.run.completed") == []


def test_a_failed_solver_keeps_the_written_run() -> None:
    sink = execute(
        agent(FailingSmt(EngineTimeoutError("slow"))), conjecture=conjecture("x**2 >= 0")
    )
    [run] = sink.of("simulation.run.completed")
    message = result(sink)
    assert message["status"] == "FAILURE"
    assert message["evidence_ids"] == [run["simulation_run_id"]]
    assert message["recommended_next_action"] == "the search did not complete: smt: slow"


def test_a_failed_step_does_not_discard_the_other_counterexamples() -> None:
    failing = FakeNumeric(EngineTimeoutError("slow"))
    sink = execute(agent(FakeSmt(SmtStatus.SAT, {"x": "3/4"}), failing), conjecture=CLAIM)
    assert assignments(sink) == [{"x": "3/4"}, {"x": "1/2"}]
    assert result(sink)["status"] == "SUCCESS"
    sink = execute(agent(FailingSmt(EngineTimeoutError("slow"))), conjecture=CLAIM)
    assert assignments(sink) == [{"x": "1/2"}]
    assert result(sink)["status"] == "SUCCESS"


def test_a_statement_outside_the_fragment_is_a_failure_without_engine_calls() -> None:
    for data in (
        {"statement_id": str(STATEMENT), "lean_statement": "theorem t (n : ℕ) : n + 0 = n"},
        {"conjecture": conjecture("sin(x) > 0")},
    ):
        sink = execute(agent(), **data)
        assert result(sink)["status"] == "FAILURE"
        assert sink.of("agent.tool.called") == []
        assert sink.of("simulation.run.completed") == []


def test_a_missing_engine_fails_the_agent() -> None:
    sink = execute(agent(FailingSmt(EngineUnavailableError("no docker"))), conjecture=CLAIM)
    assert ("a", "FAILED") in sink.statuses()


# --- input --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "extra",
    [
        {},
        {"conjecture": CLAIM, "lean_statement": LEMMA, "statement_id": str(STATEMENT)},
        {"conjecture": CLAIM, "lean_statement": LEMMA},
        {"conjecture": CLAIM, "statement_id": str(STATEMENT)},
        {"lean_statement": LEMMA},
        {"statement_id": str(STATEMENT)},
        {"lean_statement": "x" * 1001, "statement_id": str(STATEMENT)},
        {"lean_statement": "", "statement_id": str(STATEMENT)},
    ],
)
def test_exactly_one_statement_is_required(extra: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        CounterexampleSearchInput.model_validate({"problem_id": PROBLEM, **extra})


def test_either_form_of_statement_is_valid() -> None:
    for extra in (
        {"conjecture": CLAIM},
        {"statement_id": str(STATEMENT), "lean_statement": LEMMA},
    ):
        assert CounterexampleSearchInput.model_validate({"problem_id": PROBLEM, **extra}).seed == 0


# --- role ---------------------------------------------------------------------------------------


def test_the_role_cannot_verify_check_or_propose() -> None:
    rights = ROLE_PERMISSIONS[AgentRole.COUNTEREXAMPLE_GENERATOR]
    assert rights.events == {
        "counterexample.found",
        "simulation.run.completed",
        "simulation.sample.received",
        "visualization.published",
    }
    assert {g.tool for g in rights.tools} == {Tool.SMT_SOLVE, Tool.SIMULATION_RUN}
    assert not rights.events & (VERIFICATION_WRITES | {"counterexample.checked"})
    for tool in (Tool.LEAN_VERIFY, Tool.MODEL_COMPLETE, Tool.SYMBOLIC_COMPUTE):
        assert not rights.may_call(tool, {})
    for event in ("hypothesis.created", "counterexample.checked", "proof.step.verified"):
        with pytest.raises(PermissionDeniedError):
            check_emit(AgentRole.COUNTEREXAMPLE_GENERATOR, "counterexample", event)
