"""SMT adapter for Z3 and cvc5 (F-05.03).

Container tests run only when ``MATHLAB_TEST_SMT_IMAGE`` names the image from
``docker compose --profile engines build smt`` (``mathlab-smt:latest``).
"""

import asyncio
import os
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from mathlab.core.contracts import EngineFailureError, FailureCode, RequestContext
from mathlab.core.provenance import SourceKind
from mathlab.engines.smt_engine import (
    SmtEngine,
    SmtRequest,
    SmtSolver,
    SmtStatus,
    counterexample_candidate,
    parse_reply,
    supports_statement,
)

IMAGE = os.environ.get("MATHLAB_TEST_SMT_IMAGE")
needs_image = pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_SMT_IMAGE not set")
NOW = datetime(2026, 12, 6, tzinfo=UTC)
# Negation of "x * x > x for every real x": a model is a counterexample candidate.
NEGATED = "(declare-const x Real)\n(assert (not (> (* x x) x)))"
# Negation of "x * x >= 0 for every integer x": unsat.
HOLDS = "(declare-const x Int)\n(assert (not (>= (* x x) 0)))"


def ctx() -> RequestContext:
    return RequestContext(trace_id=uuid4(), idempotency_key="k", timeout_seconds=60)


def check(script: str, solver: SmtSolver = SmtSolver.Z3) -> object:
    engine = SmtEngine(IMAGE or "unused")
    return asyncio.run(engine.check(SmtRequest(script=script, solver=solver), ctx()))


def test_unknown_is_never_confirmation_and_gives_no_candidate() -> None:
    result = parse_reply({"status": "unknown", "reason": "incomplete"}, SmtSolver.Z3, ctx())
    assert result.status is SmtStatus.UNKNOWN and result.reason == "incomplete"
    assert not supports_statement(result)
    assert counterexample_candidate(result, formal_statement_id=uuid4(), created_at=NOW) is None


def test_sat_model_becomes_counterexample_candidate() -> None:
    statement = uuid4()
    result = parse_reply({"status": "sat", "model": {"x": "1/2"}}, SmtSolver.Z3, ctx())
    assert not supports_statement(result)
    candidate = counterexample_candidate(result, formal_statement_id=statement, created_at=NOW)
    assert candidate is not None
    counterexample, found = candidate
    assert counterexample.formal_statement_id == statement
    assert counterexample.assignment == {"x": "1/2"} == found.assignment
    assert found.counterexample_id == counterexample.id
    assert counterexample.source is not None
    assert counterexample.source.kind is SourceKind.SYMBOLIC_ENGINE
    assert counterexample.source.identifier == "z3@4.15.4.0"


def test_unsat_supports_but_gives_no_candidate() -> None:
    result = parse_reply({"status": "unsat", "proof": "(proof)"}, SmtSolver.CVC5, ctx())
    assert supports_statement(result)
    assert result.proof == "(proof)"
    assert counterexample_candidate(result, formal_statement_id=uuid4(), created_at=NOW) is None


@pytest.mark.parametrize("command", ["(check-sat)", "(get-model)", "( set-option :x 1)", "(exit)"])
def test_script_with_solver_commands_is_rejected_without_container(command: str) -> None:
    with pytest.raises(EngineFailureError) as error:
        check(f"{HOLDS}\n{command}")
    assert error.value.failure_code is FailureCode.SYNTAX_ERROR


def test_runner_error_is_a_syntax_error() -> None:
    with pytest.raises(EngineFailureError) as error:
        parse_reply({"error": "SYNTAX_ERROR", "message": "bad"}, SmtSolver.Z3, ctx())
    assert error.value.failure_code is FailureCode.SYNTAX_ERROR


@needs_image
@pytest.mark.parametrize("solver", list(SmtSolver))
def test_real_solvers_separate_sat_and_unsat(solver: SmtSolver) -> None:
    sat = check(NEGATED, solver)
    assert sat.status is SmtStatus.SAT  # type: ignore[attr-defined]
    x = sat.model["x"]  # type: ignore[attr-defined]
    value = float(eval(str(x).replace("/", "/1.0/")))
    assert not value * value > value
    unsat = check(HOLDS, solver)
    assert unsat.status is SmtStatus.UNSAT  # type: ignore[attr-defined]
    assert (unsat.proof is not None) == (solver is SmtSolver.CVC5)  # type: ignore[attr-defined]


@needs_image
def test_real_solver_reports_script_errors() -> None:
    with pytest.raises(EngineFailureError) as error:
        check("(assert (> y 0))")
    assert error.value.failure_code is FailureCode.SYNTAX_ERROR
