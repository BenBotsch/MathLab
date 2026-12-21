"""Reconstruction of SymPy results as Lean goals (F-04.10) and its event (F-05.11).

The container test runs only when ``MATHLAB_TEST_LEAN_IMAGE`` names the Lean image.
"""

# ruff: noqa: RUF001  (Lean notation in statements)

import asyncio
import json
import os
from pathlib import Path
from uuid import uuid4

import pytest

from mathlab.core.contracts import EngineInfo, RequestContext, VerifyRequest
from mathlab.core.event_types import (
    SymbolicAssumption,
    SymbolicCalculationCompleted,
    SymbolicReconstructionCompleted,
    SymbolicStep,
    validate_payload,
)
from mathlab.core.levels import EpistemicLevel
from mathlab.core.status import VerificationStatus
from mathlab.core.target import ConfirmedStatement
from mathlab.engines.lean_check import (
    DEFAULT_LIMITS,
    TOOLCHAIN,
    AxiomPolicy,
    CheckOutcome,
    LeanChecker,
    classify_axioms,
    lean_source,
    response_from,
)
from mathlab.engines.sandbox import SandboxResult
from mathlab.permissions import ROLE_PERMISSIONS
from mathlab.proofs.lemmas import LemmaTargets
from mathlab.proofs.reconstruction import (
    Reconstruction,
    UnsupportedExpressionError,
    identity_statement,
    reconstruct,
    reconstruct_calculation,
    reconstruction_event,
    reconstruction_target,
    to_lean,
)
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.testing.events import Log
from test_obligations import MARKER, NOW

IMAGE = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")


def payload(
    expression: str = "(x + 1)**2",
    result: str = "x**2 + 2*x + 1",
    operation: str = "expand",
    assumptions: tuple[SymbolicAssumption, ...] = (),
) -> SymbolicCalculationCompleted:
    return SymbolicCalculationCompleted(
        operation=operation,
        expression=expression,
        result=result,
        steps=(SymbolicStep(operation=operation, input=expression, output=result),),
        source="sympy",
        source_version="1.14.0",
        assumptions=assumptions,
        evidence_id=uuid4(),
    )


def target(data: SymbolicCalculationCompleted | None = None) -> ConfirmedStatement:
    return reconstruction_target(
        data or payload(), problem_id=uuid4(), formal_statement_id=uuid4(), created_at=NOW
    )


class FakeChecker(LeanChecker):
    """Accepts only the proofs in ``accepted``; records every proof it was asked to check."""

    def __init__(self, goal: ConfirmedStatement, accepted: set[str]) -> None:
        super().__init__("unused", targets={goal.id: goal}.get)
        self.goal, self.accepted = goal, accepted
        self.proofs: list[str] = []

    async def check_outcome(self, request: VerifyRequest, ctx: RequestContext) -> CheckOutcome:
        self.proofs.append(request.proof_code)
        ok = request.proof_code in self.accepted
        stdout = "" if ok else "/work/Proof.lean:3:40: error: ring failed\n"
        result = SandboxResult(
            exit_code=0 if ok else 1,
            stdout=stdout + f"{MARKER}\n'sympy_identity' depends on axioms: [propext]\n",
            stderr="",
            timed_out=False,
            failure_class=None,
        )
        axioms = classify_axioms("sympy_identity", ["propext"], AxiomPolicy())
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


def ctx() -> RequestContext:
    return RequestContext(trace_id=uuid4(), idempotency_key="k", timeout_seconds=300)


def test_identity_becomes_a_lean_goal_with_types_and_hypotheses() -> None:
    assert identity_statement(payload(), "t") == "theorem t (x : ℂ) : (x + 1)^2 = x^2 + 2*x + 1"
    data = payload(
        "x/x",
        "1",
        "simplify",
        (SymbolicAssumption(symbol="x", domain="real", condition="x != 0"),),
    )
    assert identity_statement(data, "t") == "theorem t (x : ℝ) (h0 : x ≠ 0) : x/x = 1"


@pytest.mark.parametrize(
    "data",
    [
        payload(operation="solve"),
        payload("sin(x)**2 + cos(x)**2", "1", "simplify"),
        payload(assumptions=(SymbolicAssumption(symbol="x", domain="matrix"),)),
        # Lean would read these with another meaning (F-05.12).
        payload("x**(1/3)", "x**(1/4)", "simplify"),
        payload("x**(2 - 3)", "1", "simplify"),
        payload("n/2", "n/2", "simplify", (SymbolicAssumption(symbol="n", domain="integer"),)),
        payload("n - n - 1", "0", "simplify", (SymbolicAssumption(symbol="n", domain="natural"),)),
        payload(assumptions=(SymbolicAssumption(symbol="x", domain="real", condition="1/2 > 0"),)),
        payload(
            assumptions=(SymbolicAssumption(symbol="x", domain="real", condition="x**(1/2) > 0"),)
        ),
        payload("x +", "x", "simplify"),
    ],
)
def test_no_identity_or_unsupported_expression_is_not_reconstructed(
    data: SymbolicCalculationCompleted,
) -> None:
    with pytest.raises(UnsupportedExpressionError):
        identity_statement(data, "t")


def test_identity_of_numbers_is_not_stated_over_the_naturals() -> None:
    data = payload("2/4", "1/2", "simplify")
    assert identity_statement(data, "t") == "theorem t : (2/4 : ℂ) = 1/2"


def test_to_lean_rejects_injection() -> None:
    with pytest.raises(UnsupportedExpressionError):
        to_lean("x := by sorry")


def test_checked_reconstruction_reaches_formally_verified(tmp_path: Path) -> None:
    goal = target()
    checker = FakeChecker(goal, {"by ring_nf"})
    outcome = asyncio.run(
        reconstruct(goal, checker, FileSystemArtifactStore(tmp_path), ctx(), created_at=NOW)
    )
    assert checker.proofs == ["by ring", "by ring_nf"]
    assert [a.status for a in outcome.attempts] == [
        VerificationStatus.REJECTED,
        VerificationStatus.VERIFIED,
    ]
    assert outcome.level is EpistemicLevel.FORMALLY_VERIFIED
    assert outcome.result is not None
    assert outcome.result.formal_statement_id == goal.formal_statement_id


def test_without_successful_reconstruction_the_level_stays_symbolic(tmp_path: Path) -> None:
    goal = target()
    outcome = asyncio.run(
        reconstruct(
            goal, FakeChecker(goal, set()), FileSystemArtifactStore(tmp_path), ctx(), created_at=NOW
        )
    )
    assert outcome.level is EpistemicLevel.SYMBOLICALLY_DERIVED
    assert outcome.result is None
    assert all(a.status is VerificationStatus.REJECTED for a in outcome.attempts)


def run_reconstruction(tmp_path: Path, accepted: set[str]) -> Reconstruction:
    goal = target()
    checker = FakeChecker(goal, accepted)
    return asyncio.run(
        reconstruct(goal, checker, FileSystemArtifactStore(tmp_path), ctx(), created_at=NOW)
    )


def as_event(data: SymbolicReconstructionCompleted) -> object:
    return validate_payload(
        Log().add("symbolic.reconstruction.completed", json.loads(data.model_dump_json()))
    )


def test_verified_reconstruction_is_recorded_with_its_result(tmp_path: Path) -> None:
    calculation = payload()
    outcome = run_reconstruction(tmp_path, {"by ring_nf"})
    event = reconstruction_event(calculation, outcome)
    assert outcome.result is not None
    assert event.epistemic_level == "FORMALLY_VERIFIED"
    assert event.verification_result_id == outcome.result.id
    assert (event.evidence_id, event.formal_statement_id, event.statement_id) == (
        calculation.evidence_id,
        outcome.target.formal_statement_id,
        outcome.target.id,
    )
    assert (event.tactic, event.attempts) == ("by ring_nf", 2)
    assert event.statement_hash == outcome.target.statement_hash
    assert as_event(event) == event


def test_failed_reconstruction_is_recorded_as_symbolic(tmp_path: Path) -> None:
    event = reconstruction_event(payload(), run_reconstruction(tmp_path, set()))
    assert event.epistemic_level == "SYMBOLICALLY_DERIVED"
    assert event.verification_result_id is None and event.tactic is None
    assert event.attempts == 4
    assert as_event(event) == event


@pytest.mark.parametrize(
    ("level", "result_id", "tactic"),
    [
        ("FORMALLY_VERIFIED", None, "by ring"),
        ("FORMALLY_VERIFIED", uuid4(), None),
        ("SYMBOLICALLY_DERIVED", uuid4(), None),
        ("SYMBOLICALLY_DERIVED", None, "by ring"),
        ("PLAUSIBLE", None, None),
    ],
)
def test_reconstruction_event_rejects_inconsistent_claims(
    level: str, result_id: object, tactic: str | None
) -> None:
    with pytest.raises(ValueError):
        SymbolicReconstructionCompleted.model_validate_json(
            json.dumps(
                {
                    "evidence_id": str(uuid4()),
                    "formal_statement_id": str(uuid4()),
                    "statement_id": str(uuid4()),
                    "statement_hash": "h",
                    "attempts": 1,
                    "tactic": tactic,
                    "epistemic_level": level,
                    "verification_result_id": None if result_id is None else str(result_id),
                }
            )
        )


def test_calculation_without_evidence_has_no_reconstruction_event(tmp_path: Path) -> None:
    calculation = payload().model_copy(update={"evidence_id": None})
    with pytest.raises(ValueError, match="no evidence"):
        reconstruction_event(calculation, run_reconstruction(tmp_path, {"by ring"}))


def test_no_agent_role_may_emit_a_reconstruction() -> None:
    assert not any(
        p.may_emit("symbolic.reconstruction.completed") for p in ROLE_PERMISSIONS.values()
    )


@pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_real_lean_reconstructs_a_sympy_expansion(tmp_path: Path) -> None:
    assert IMAGE is not None
    store = FileSystemArtifactStore(tmp_path)
    good = target(payload(assumptions=(SymbolicAssumption(symbol="x", domain="real"),)))
    wrong = target(
        payload(result="x**2 + 1", assumptions=(SymbolicAssumption(symbol="x", domain="real"),))
    )
    lookup = {good.id: good, wrong.id: wrong}.get
    checker = LeanChecker(IMAGE, targets=lookup)
    verified = asyncio.run(reconstruct(good, checker, store, ctx(), created_at=NOW))
    assert verified.level is EpistemicLevel.FORMALLY_VERIFIED
    refused = asyncio.run(reconstruct(wrong, checker, store, ctx(), created_at=NOW))
    assert refused.level is EpistemicLevel.SYMBOLICALLY_DERIVED


@pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_real_lean_decides_calculations_over_the_complex_numbers(tmp_path: Path) -> None:
    """``1/2 = 1/3`` holds for natural division, so it must not be stated there (F-05.12)."""
    assert IMAGE is not None
    targets = LemmaTargets(TOOLCHAIN)
    checker = LeanChecker(IMAGE, targets=targets.get)
    store = FileSystemArtifactStore(tmp_path)
    levels = []
    for data in (payload(), payload("2/4", "1/2", "simplify"), payload("1/2", "1/3", "simplify")):
        event = asyncio.run(
            reconstruct_calculation(data, targets, checker, store, ctx(), created_at=NOW)
        )
        assert event is not None
        levels.append(event.epistemic_level)
    assert levels == ["FORMALLY_VERIFIED", "FORMALLY_VERIFIED", "SYMBOLICALLY_DERIVED"]
