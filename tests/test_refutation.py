# ruff: noqa: RUF001  (Lean notation)

"""Workflow E, refutations (F-05.06).

The end-to-end test needs ``MATHLAB_TEST_SMT_IMAGE``, ``MATHLAB_TEST_NUMERIC_IMAGE`` and
``MATHLAB_TEST_LEAN_IMAGE``.
"""

import asyncio
import os
from fractions import Fraction
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from mathlab.core.contracts import (
    EngineInfo,
    RequestContext,
    SimulationRequest,
    SimulationResponse,
    VerifyRequest,
)
from mathlab.core.levels import EpistemicLevel
from mathlab.core.provenance import SourceKind
from mathlab.core.status import VerificationStatus
from mathlab.core.target import ConfirmedStatement
from mathlab.engines.lean_check import (
    DEFAULT_LIMITS,
    AxiomPolicy,
    CheckOutcome,
    LeanChecker,
    classify_axioms,
    lean_source,
    response_from,
)
from mathlab.engines.sandbox import SandboxResult
from mathlab.engines.smt_engine import SmtEngine, SmtRequest, SmtResult, SmtSolver, SmtStatus
from mathlab.refutation import (
    Conjecture,
    RefutationError,
    check_domains,
    refutation_target,
    refute,
    smt_script,
    special_cases,
    witness_proof,
)
from mathlab.simulation import NumericEngine
from mathlab.storage.artifacts import FileSystemArtifactStore
from test_obligations import MARKER, NOW

SMT = os.environ.get("MATHLAB_TEST_SMT_IMAGE")
NUMERIC = os.environ.get("MATHLAB_TEST_NUMERIC_IMAGE")
LEAN = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")
SQUARE = Conjecture(
    statement_id=uuid4(), variables={"x": "real"}, hypotheses=("x > 0",), claim="x**2 > x"
)


def ctx() -> RequestContext:
    return RequestContext(trace_id=uuid4(), idempotency_key="k", timeout_seconds=300)


@pytest.mark.parametrize(
    ("variables", "hypotheses", "claim", "message"),
    [
        ({"x": "complex"}, (), "x > 0", "unknown domain"),
        ({"x": "real"}, (), "x + y > 0", "undeclared"),
        ({"x": "real"}, (), "sin(x) > 0", "function"),
        ({"n": "integer"}, (), "n / 2 > 0", "division over integers"),
        ({"x": "real"}, (), "x ** y > 0", "natural number"),
        ({"x": "real"}, (), "x", "not a relation"),
        ({"x": "real"}, (), "x > __import__", "undeclared"),
    ],
)
def test_step_one_rejects_unsupported_conjectures(
    variables: dict[str, str], hypotheses: tuple[str, ...], claim: str, message: str
) -> None:
    conjecture = Conjecture(
        statement_id=uuid4(), variables=variables, hypotheses=hypotheses, claim=claim
    )
    with pytest.raises(RefutationError, match=message):
        check_domains(conjecture)


def test_special_cases_find_exact_counterexamples() -> None:
    values = {c.assignment["x"] for c in special_cases(SQUARE)}
    assert Fraction(1, 2) in values and Fraction(1) in values
    assert all(0 < v <= 1 for v in values)


def test_goal_script_and_witness() -> None:
    script = smt_script(SQUARE)
    assert script.splitlines() == [
        "(declare-const x Real)",
        "(assert (> x 0.0))",
        "(assert (not (> (* x x) x)))",
    ]
    target = refutation_target(SQUARE, problem_id=uuid4(), created_at=NOW)
    assert target.lean_code == "theorem counterexample : ∃ (x : ℝ), (x > 0) ∧ ¬(x^2 > x)"
    assert target.formal_statement_id == SQUARE.statement_id
    assert witness_proof(SQUARE, {"x": Fraction(1, 2)}) == "⟨((1 / 2) : ℝ), by norm_num⟩"


class FakeSmt(SmtEngine):
    def __init__(self, model: dict[str, Any] | None) -> None:
        super().__init__("unused")
        self.model = model
        self.scripts: list[str] = []

    async def check(self, request: SmtRequest, ctx: RequestContext) -> SmtResult:
        self.scripts.append(request.script)
        first = len(self.scripts) == 1
        status = SmtStatus.SAT if first and self.model is not None else SmtStatus.UNSAT
        return SmtResult(
            status=status,
            solver=SmtSolver.Z3,
            solver_version="4.15.4.0",
            model=self.model if status is SmtStatus.SAT else {},
        )


class FakeNumeric:
    info = EngineInfo(name="numpy", version="2.3.4")

    async def simulate(self, request: SimulationRequest, ctx: RequestContext) -> SimulationResponse:
        rows = [{"index": 0, "point": {"x": 0.9}, "value": -0.09}]
        return SimulationResponse(summary={"samples": rows, "counterexamples": rows})


class FakeChecker(LeanChecker):
    def __init__(self, goal: ConfirmedStatement, accept: bool) -> None:
        super().__init__("unused", targets={goal.id: goal}.get)
        self.goal, self.accept = goal, accept
        self.proofs: list[str] = []

    async def check_outcome(self, request: VerifyRequest, ctx: RequestContext) -> CheckOutcome:
        self.proofs.append(request.proof_code)
        stdout = "" if self.accept else "/work/Proof.lean:3:40: error: norm_num failed\n"
        result = SandboxResult(
            exit_code=0 if self.accept else 1,
            stdout=stdout + f"{MARKER}\n'counterexample' depends on axioms: [propext]\n",
            stderr="",
            timed_out=False,
            failure_class=None,
        )
        axioms = classify_axioms("counterexample", ["propext"], AxiomPolicy())
        return CheckOutcome(
            target=self.goal,
            request=request,
            image="unused",
            limits=DEFAULT_LIMITS,
            policy=AxiomPolicy(),
            marker=MARKER,
            source=lean_source(request, self.goal.imports, MARKER),
            result=result,
            response=response_from(result, EngineInfo(name="lean", version="v4.36.0"), axioms),
            axioms=axioms,
        )


def run_refute(tmp_path: Path, smt: SmtEngine, numeric: Any, accept: bool) -> Any:
    checkers: list[FakeChecker] = []

    def checker_for(goal: ConfirmedStatement) -> FakeChecker:
        checkers.append(FakeChecker(goal, accept))
        return checkers[-1]

    result = asyncio.run(
        refute(
            SQUARE,
            current=EpistemicLevel.CONJECTURED,
            smt=smt,
            numeric=numeric,
            checker_for=checker_for,
            store=FileSystemArtifactStore(tmp_path),
            ctx=ctx(),
            problem_id=uuid4(),
            created_at=NOW,
        )
    )
    return result, checkers


def test_checked_counterexample_refutes_and_proposes_restriction(tmp_path: Path) -> None:
    smt = FakeSmt({"x": "1/2"})
    result, [checker] = run_refute(tmp_path, smt, FakeNumeric(), accept=True)
    assert result.level is EpistemicLevel.REFUTED
    assert checker.proofs == ["⟨((1 / 2) : ℝ), by norm_num⟩"]
    assert result.counterexample.assignment == {"x": "1/2"}
    assert result.counterexample.source.kind is SourceKind.SYMBOLIC_ENGINE
    assert (
        result.found.counterexample_id
        == result.counterexample.id
        == result.checked.counterexample_id
    )
    assert result.checked.verification_status == "VERIFIED"
    assert result.checked.verification_result_id == result.check.result.id
    restricted = result.restricted
    assert restricted is not None and restricted.epistemic_level == "CONJECTURED"
    assert restricted.findings["hypotheses"] == ["x > 1"]
    assert smt.scripts[1].splitlines()[1] == "(assert (> x 1.0))"


def test_without_exact_check_the_candidate_stays_unconfirmed(tmp_path: Path) -> None:
    result, [checker] = run_refute(tmp_path, FakeSmt({"x": "1/2"}), FakeNumeric(), accept=False)
    assert result.level is EpistemicLevel.CONJECTURED
    assert result.counterexample is None and result.checked is None and result.restricted is None
    assert result.candidates and len(checker.proofs) == 3
    assert all(r.status is not VerificationStatus.VERIFIED for r in result.rejected)


def test_true_statement_yields_no_candidate(tmp_path: Path) -> None:
    holds = SQUARE.model_copy(update={"hypotheses": ("x > 1",)})

    class Quiet(FakeNumeric):
        async def simulate(
            self, request: SimulationRequest, ctx: RequestContext
        ) -> SimulationResponse:
            return SimulationResponse(summary={"samples": [], "counterexamples": []})

    result = asyncio.run(
        refute(
            holds,
            current=EpistemicLevel.CONJECTURED,
            smt=FakeSmt(None),
            numeric=Quiet(),
            checker_for=lambda goal: FakeChecker(goal, True),
            store=FileSystemArtifactStore(tmp_path),
            ctx=ctx(),
            problem_id=uuid4(),
            created_at=NOW,
        )
    )
    assert result.candidates == () and result.level is EpistemicLevel.CONJECTURED
    assert result.smt_result is not None and result.smt_result.status is SmtStatus.UNSAT


@pytest.mark.skipif(
    None in (SMT, NUMERIC, LEAN), reason="SMT, numeric and Lean test images not all set"
)
def test_real_tools_refute_x_squared_greater_x(tmp_path: Path) -> None:
    assert SMT is not None and NUMERIC is not None and LEAN is not None
    result = asyncio.run(
        refute(
            SQUARE,
            current=EpistemicLevel.CONJECTURED,
            smt=SmtEngine(SMT),
            numeric=NumericEngine(NUMERIC),
            checker_for=lambda goal: LeanChecker(LEAN, targets={goal.id: goal}.get),
            store=FileSystemArtifactStore(tmp_path),
            ctx=ctx(),
            problem_id=uuid4(),
            created_at=NOW,
        )
    )
    assert result.level is EpistemicLevel.REFUTED, result.rejected
    assert result.check is not None and result.check.status is VerificationStatus.VERIFIED
    steps = {c.step for c in result.candidates}
    assert steps == {"smt", "special", "random"}
    assert result.restricted is not None
    assert result.restricted.findings["hypotheses"] == ["x > 1"]
