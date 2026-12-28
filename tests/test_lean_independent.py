"""Independent kernel check with nanoda for protection level HIGH (F-04.13).

Container tests run only when ``MATHLAB_TEST_LEAN_IMAGE`` names the image from
``docker/lean.Dockerfile``.
"""

import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from mathlab.core.contracts import EngineUnavailableError, RequestContext, VerifyRequest
from mathlab.core.status import VerificationStatus, verification_status
from mathlab.core.target import ConfirmedStatement, statement_hash
from mathlab.engines import lean_check
from mathlab.engines.lean_check import (
    DEFAULT_LIMITS,
    TOOLCHAIN,
    AxiomPolicy,
    CheckOutcome,
    IndependentCheckReport,
    LeanChecker,
    ProtectionLevel,
    RecheckReport,
    lean_source,
    nanoda_config,
    run_independent_check,
    statement_source,
)
from mathlab.engines.sandbox import SandboxLimits, SandboxResult
from mathlab.engines.verification_archive import archive_check, load_manifest
from mathlab.engines.verification_cache import Dependencies, cache_key
from mathlab.storage.artifacts import FileSystemArtifactStore

IMAGE = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")
needs_image = pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
NOW = datetime(2026, 12, 4, tzinfo=UTC)
STATEMENT = "theorem t (n : Nat) : n + 0 = n"
FALSE = "theorem t : False"
KERNEL_BYPASS = (
    "by\n"
    "  set_option debug.skipKernelTC true in\n"
    "  run_tac Lean.addDecl (.thmDecl { name := `t.bad, levelParams := [], "
    "type := Lean.mkConst ``False, value := Lean.mkConst ``True.intro })\n"
    "  exact t.bad"
)


def confirmed(statement: str) -> ConfirmedStatement:
    imports = ("Mathlib",)
    return ConfirmedStatement(
        id=uuid4(),
        version=1,
        created_at=NOW,
        problem_id=uuid4(),
        formal_statement_id=uuid4(),
        lean_code=statement,
        imports=imports,
        toolchain=TOOLCHAIN,
        statement_hash=statement_hash(statement, imports, TOOLCHAIN),
    )


def request(target: ConfirmedStatement, proof: str) -> VerifyRequest:
    return VerifyRequest(
        statement_id=target.id,
        statement_hash=target.statement_hash,
        lean_code=target.lean_code,
        proof_code=proof,
    )


def ctx() -> RequestContext:
    return RequestContext(trace_id=uuid4(), idempotency_key="k", timeout_seconds=300)


def outcome(checker: LeanChecker, target: ConfirmedStatement, proof: str) -> CheckOutcome:
    return asyncio.run(checker.check_outcome(request(target, proof), ctx()))


def high(target: ConfirmedStatement, image: str = "unused") -> LeanChecker:
    return LeanChecker(image, targets={target.id: target}.get, protection=ProtectionLevel.HIGH)


@pytest.fixture
def no_docker(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Fake sandbox runs; nanoda rejects the proof ``by exact bad``. Returns checked theorems.

    The runs take 1.0, 0.5 and 0.25 CPU seconds; the recheck of a source containing
    ``unmeasured`` reports none.
    """
    theorems: list[str] = []

    def check(image: str, source: str, limits: SandboxLimits) -> SandboxResult:
        marker = source.split('IO.println "')[1].split('"')[0]
        axiom = "sorryAx" if "sorry" in source else "propext"
        stdout = f"{marker}\n't' depends on axioms: [{axiom}]\n"
        return SandboxResult(
            exit_code=0,
            stdout=stdout,
            stderr="",
            timed_out=False,
            failure_class=None,
            cpu_seconds=1.0,
        )

    def recheck(
        image: str,
        source: str,
        statement: str,
        theorem: str,
        policy: AxiomPolicy,
        limits: SandboxLimits,
        *,
        fresh: bool,
    ) -> RecheckReport:
        passed = "recheck-fails" not in source
        cpu = None if "unmeasured" in source else 0.5
        return RecheckReport(
            fresh=fresh, passed=passed, exit_code=0, timed_out=False, output="", cpu_seconds=cpu
        )

    def independent(
        image: str,
        source: str,
        statement: str,
        theorem: str,
        policy: AxiomPolicy,
        limits: SandboxLimits,
    ) -> IndependentCheckReport:
        theorems.append(theorem)
        # The whole proof text: the random hex marker in the source can contain "bad".
        passed = "by exact bad" not in source
        return IndependentCheckReport(
            theorem=theorem,
            passed=passed,
            exit_code=0 if passed else 1,
            timed_out=False,
            output="" if passed else "Error: declaration type mismatch",
            cpu_seconds=0.25,
        )

    monkeypatch.setattr(lean_check, "run_check", check)
    monkeypatch.setattr(lean_check, "run_recheck", recheck)
    monkeypatch.setattr(lean_check, "run_independent_check", independent)
    return theorems


def test_high_protection_runs_the_independent_kernel(no_docker: list[str]) -> None:
    target = confirmed(STATEMENT)
    checked = outcome(high(target), target, "by simp")
    assert no_docker == ["t"]
    assert checked.independent is not None and checked.independent.passed
    assert checked.response.valid_steps == 1
    assert checked.response.messages[-1] == "independent check: nanoda passed"


def test_rejection_by_the_independent_kernel_is_not_verified(no_docker: list[str]) -> None:
    target = confirmed(STATEMENT)
    checked = outcome(high(target), target, "by exact bad")
    assert checked.independent is not None and not checked.independent.passed
    assert checked.response.valid_steps == 0 and checked.response.invalid_steps == 1
    assert "error: nanoda independent check failed" in checked.response.messages[-1]


def test_marker_does_not_decide_the_fake_kernel_result(
    no_docker: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """F-04.21: the random marker is hexadecimal and may contain ``bad``."""
    marker = UUID("00000bad-0000-4000-8000-000000000000")
    monkeypatch.setattr(lean_check, "uuid4", lambda: marker)
    target = confirmed(STATEMENT)
    accepted = outcome(high(target), target, "by simp").independent
    rejected = outcome(high(target), target, "by exact bad").independent
    assert accepted is not None and accepted.passed
    assert rejected is not None and not rejected.passed


def test_independent_kernel_runs_only_when_needed(no_docker: list[str]) -> None:
    target = confirmed(STATEMENT)
    standard = LeanChecker("unused", targets={target.id: target}.get)
    assert outcome(standard, target, "by simp").independent is None
    assert outcome(high(target), target, "by sorry").independent is None
    assert outcome(high(target), target, "by simp -- recheck-fails").independent is None
    assert no_docker == []


def test_response_reports_the_cpu_time_of_all_runs_of_the_check(no_docker: list[str]) -> None:
    """F-09.08: check, recheck and independent kernel add up; an unmeasured run leaves it open."""
    target = confirmed(STATEMENT)
    standard = LeanChecker("unused", targets={target.id: target}.get)
    assert outcome(high(target), target, "by simp").response.cpu_seconds == 1.75
    assert outcome(standard, target, "by simp").response.cpu_seconds == 1.5
    assert outcome(standard, target, "by sorry").response.cpu_seconds == 1.0
    assert outcome(standard, target, "by simp -- unmeasured").response.cpu_seconds is None


def test_missing_docker_for_independent_check_is_unavailable(
    no_docker: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(*_: object) -> IndependentCheckReport:
        raise FileNotFoundError("docker")

    monkeypatch.setattr(lean_check, "run_independent_check", missing)
    target = confirmed(STATEMENT)
    with pytest.raises(EngineUnavailableError):
        outcome(high(target), target, "by simp")


def test_independent_report_is_archived(no_docker: list[str], tmp_path: Path) -> None:
    target = confirmed(STATEMENT)
    checked = outcome(high(target), target, "by simp")
    store = FileSystemArtifactStore(tmp_path / "artifacts")
    result = archive_check(store, checked, id=uuid4(), created_at=NOW)
    manifest = load_manifest(store, result)
    assert manifest.independent_check is not None
    archived = json.loads(store.get(manifest.independent_check))
    assert archived["tool"] == "nanoda" and archived["passed"] is True
    assert archived["theorem"] == "t"


def test_nanoda_permits_only_the_policy_axioms() -> None:
    config = json.loads(nanoda_config(AxiomPolicy(allowed=frozenset({"propext"}))))
    assert config["permitted_axioms"] == ["propext"]
    assert config["use_stdin"] is True and config["unpermitted_axiom_hard_error"] is True


def test_protection_level_is_part_of_the_cache_key() -> None:
    target = confirmed(STATEMENT)
    deps = Dependencies(toolchain=TOOLCHAIN, packages={"mathlib": "a" * 40})
    keys = {
        cache_key(
            request(target, "by simp"),
            deps,
            checker_version="v",
            policy=AxiomPolicy(),
            fresh_recheck=False,
            protection=level,
        )
        for level in ProtectionLevel
    }
    assert len(keys) == 2


@needs_image
def test_container_high_protection_accepts_a_valid_proof() -> None:
    assert IMAGE is not None
    target = confirmed(STATEMENT)
    checked = outcome(high(target, IMAGE), target, "by simp")
    assert checked.response.valid_steps == 1, checked.response.messages
    assert checked.independent is not None and checked.independent.passed


@needs_image
def test_container_high_protection_verifies_a_name_with_an_apostrophe(tmp_path: Path) -> None:
    assert IMAGE is not None
    target = confirmed("theorem foo' (n : Nat) : n + 0 = n")
    checked = outcome(high(target, IMAGE), target, "by simp")
    assert checked.response.valid_steps == 1, checked.response.messages
    assert checked.independent is not None and checked.independent.theorem == "foo'"
    store = FileSystemArtifactStore(tmp_path / "artifacts")
    result = archive_check(store, checked, id=uuid4(), created_at=NOW)
    assert verification_status(result) is VerificationStatus.VERIFIED


@needs_image
def test_container_nanoda_rejects_kernel_bypass_and_sorry() -> None:
    assert IMAGE is not None
    target = confirmed(FALSE)
    for proof, text in [(KERNEL_BYPASS, ""), ("by sorry", "sorryAx")]:
        source = lean_source(request(target, proof), target.imports, None)
        statement = statement_source(target, "t")
        report = run_independent_check(IMAGE, source, statement, "t", AxiomPolicy(), DEFAULT_LIMITS)
        assert not report.passed and report.exit_code not in (0, None), report.output
        assert text in report.output


@needs_image
def test_container_high_protection_checks_an_equivalent_form() -> None:
    assert IMAGE is not None
    from test_lean_check import FORM, IFF_PROOF

    target = confirmed(STATEMENT)
    form = lean_check.equivalent_form(target, FORM, IFF_PROOF, id=uuid4())
    checker = LeanChecker(
        IMAGE,
        targets={target.id: target}.get,
        forms=lambda _, form_hash: form if form_hash == form.form_hash else None,
        protection=ProtectionLevel.HIGH,
    )
    req = request(target, "by simp").model_copy(update={"lean_code": FORM})
    checked = asyncio.run(checker.check_outcome(req, ctx()))
    assert checked.response.valid_steps == 1, checked.response.messages
    assert checked.independent is not None and checked.independent.passed
    assert checked.independent.theorem == "_mathlab_goal"
