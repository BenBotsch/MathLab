"""Isolated Lean proof check (F-04.03), axiom report (F-04.05) and goal match (F-04.04).

Container tests run only when ``MATHLAB_TEST_LEAN_IMAGE`` names the image from
``docker/lean.Dockerfile``. Each one loads Mathlib in a fresh sandbox (about 5 s).
"""

import asyncio
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from mathlab.core.contracts import (
    EngineFailureError,
    EngineTimeoutError,
    EngineUnavailableError,
    FailureCode,
    RequestContext,
    VerificationEngine,
    VerifyRequest,
    VerifyResponse,
)
from mathlab.core.failures import FailureClass
from mathlab.core.target import ConfirmedStatement, statement_hash
from mathlab.engines.lean_check import (
    DEFAULT_LIMITS,
    TOOLCHAIN,
    AxiomPolicy,
    AxiomReport,
    EquivalentForm,
    LeanChecker,
    StatementElaborator,
    classify_axioms,
    equivalence_source,
    equivalent_form,
    goal_mismatches,
    goal_type_matches,
    lean_source,
    parse_axiom_report,
    response_from,
    run_check,
    statement_source,
    theorem_name,
)
from mathlab.engines.sandbox import SandboxResult, docker_command
from mathlab.problems.autoformalization import STRICT

IMAGE = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")
needs_image = pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
STATEMENT = "theorem t (n : Nat) : n + 0 = n"
IMPORTS = ("Mathlib",)
TARGETS: dict[UUID, ConfirmedStatement] = {}
"""Confirmed targets of all requests built by ``request``; the checkers look them up here."""


def confirmed(statement: str, toolchain: str = TOOLCHAIN) -> ConfirmedStatement:
    target = ConfirmedStatement(
        id=uuid4(),
        version=1,
        created_at=datetime(2026, 11, 26, tzinfo=UTC),
        problem_id=uuid4(),
        formal_statement_id=uuid4(),
        lean_code=statement,
        imports=IMPORTS,
        toolchain=toolchain,
        statement_hash=statement_hash(statement, IMPORTS, toolchain),
    )
    TARGETS[target.id] = target
    return target


def request(
    proof: str, statement: str = STATEMENT, target: ConfirmedStatement | None = None
) -> VerifyRequest:
    """A request for ``statement``; its confirmed target is ``target`` or ``statement`` itself."""
    goal = target or confirmed(statement)
    return VerifyRequest(
        statement_id=goal.id,
        statement_hash=goal.statement_hash,
        lean_code=statement,
        proof_code=proof,
    )


def checker() -> LeanChecker:
    return LeanChecker(IMAGE or "unused", targets=TARGETS.get)


def ctx(timeout: float = 120.0) -> RequestContext:
    return RequestContext(trace_id=uuid4(), idempotency_key="k", timeout_seconds=timeout)


def verify(req: VerifyRequest, timeout: float = 120.0) -> VerifyResponse:
    return asyncio.run(checker().verify(req, ctx(timeout)))


def run(stdout: str, exit_code: int = 0) -> SandboxResult:
    return SandboxResult(
        exit_code=exit_code, stdout=stdout, stderr="", timed_out=False, failure_class=None
    )


def test_satisfies_the_contract() -> None:
    checker = LeanChecker()
    assert isinstance(checker, VerificationEngine)
    assert (checker.info.name, checker.info.version) == ("lean", "v4.36.0")


def test_source_is_imports_statement_and_proof() -> None:
    assert lean_source(request("by simp"), ("Mathlib",)) == (
        f"import Mathlib\n\n{STATEMENT} := by simp\n"
    )


def test_sandbox_has_no_network_and_no_root() -> None:
    argv = " ".join(docker_command("img", ["x"], Path("."), DEFAULT_LIMITS, "n"))
    assert "--network none" in argv and "--read-only" in argv
    assert "--user 1000:1000" in argv and "--cap-drop ALL" in argv


def test_response_counts_errors_sorry_and_unsolved_goals() -> None:
    info = LeanChecker().info
    clean = response_from(run(""), info)
    assert (clean.valid_steps, clean.invalid_steps, clean.unresolved_goals) == (1, 0, 0)
    sorry = response_from(run("/work/Proof.lean:3:8: warning: declaration uses 'sorry'\n"), info)
    assert (sorry.valid_steps, sorry.unresolved_goals) == (0, 1)
    backticks = response_from(
        run("/work/Proof.lean:3:8: warning: declaration uses `sorry`\n"), info
    )
    assert (backticks.valid_steps, backticks.unresolved_goals) == (0, 1)
    failed = response_from(
        run(
            "/work/Proof.lean:3:40: error: unsolved goals\nn : Nat\n⊢ False\n"
            "/work/Proof.lean:4:0: error: unknown identifier 'foo'\n",
            exit_code=1,
        ),
        info,
    )
    assert (failed.valid_steps, failed.invalid_steps, failed.unresolved_goals) == (0, 2, 1)
    assert failed.messages[0].startswith("error: unsolved goals")
    coded = response_from(
        run("/work/Proof.lean:3:1: error(lean.invalidField): Invalid field\n", exit_code=1), info
    )
    assert coded.messages == ("error: Invalid field",)
    crashed = response_from(run("", exit_code=134), info)
    assert crashed.valid_steps == 0 and crashed.invalid_steps == 1


@needs_image
def test_valid_proof_is_accepted() -> None:
    result = verify(request("by simp"))
    assert (result.valid_steps, result.invalid_steps, result.unresolved_goals) == (1, 0, 0)


@needs_image
def test_sorry_and_wrong_proof_are_not_accepted() -> None:
    sorry = verify(request("by sorry"))
    assert sorry.valid_steps == 0 and sorry.unresolved_goals == 1
    wrong = verify(request("by rfl", statement="theorem t (n : Nat) : n + 1 = n"))
    assert wrong.valid_steps == 0 and wrong.invalid_steps >= 1


@needs_image
def test_endless_loop_ends_with_resource_exhaustion() -> None:
    loop = "trivial\n\npartial def loop (n : Nat) : Nat := loop (n + 1)\n#eval loop 0\n-- "
    with pytest.raises(EngineTimeoutError) as error:
        verify(request(loop, statement="theorem t : True"), timeout=30)
    assert error.value.failure_code is FailureCode.RESOURCE_EXHAUSTION


@needs_image
def test_check_sees_only_loopback_interface() -> None:
    shell = '#["-c", "echo NET[$(ls /sys/class/net)]"]'
    probe = (
        "#eval do\n"
        f'  let out \N{LEFTWARDS ARROW} IO.Process.output {{ cmd := "sh", args := {shell} }}\n'
        "  IO.println out.stdout\n"
    )
    assert IMAGE is not None
    result = run_check(IMAGE, probe, DEFAULT_LIMITS)
    assert result.exit_code == 0, result.stdout
    assert "NET[lo]" in result.stdout


MARKER = "MATHLAB-AXIOMS-test"
POLICY = AxiomPolicy()


def test_theorem_name_is_read_from_statement() -> None:
    assert theorem_name("theorem g09 (n : Nat) : n = n") == "g09"
    assert theorem_name("  theorem Foo.bar : True") == "Foo.bar"
    with pytest.raises(ValueError):
        theorem_name("lemma t : True")


def test_source_queries_axioms_from_root_after_marker() -> None:
    source = lean_source(request("by simp"), ("Mathlib",), MARKER)
    assert source.endswith(f'#eval IO.println "{MARKER}"\n#print axioms _root_.t\n')


def test_axioms_are_classified_against_policy() -> None:
    report = classify_axioms(
        "t", ["propext", "sorryAx", "bad", "Lean.ofReduceBool", "t._native.native_decide.ax_1"],
        POLICY,
    )  # fmt: skip
    assert report.sorry == ("sorryAx",)
    assert report.custom == ("bad",)
    assert report.extra_trust == ("Lean.ofReduceBool", "t._native.native_decide.ax_1")
    assert not report.accepted
    assert classify_axioms("t", ["propext", "Classical.choice", "Quot.sound"], POLICY).accepted


def test_report_is_read_only_after_last_marker_and_for_the_theorem() -> None:
    forged = f"{MARKER}\n't' does not depend on any axioms\n"
    real = f"{MARKER}\n't' depends on axioms: [propext, sorryAx]\n"
    report = parse_axiom_report(forged + real, MARKER, "t", POLICY)
    assert report is not None and report.axioms == ("propext", "sorryAx")
    clean = parse_axiom_report(
        f"{MARKER}\n't' does not depend on any axioms\n", MARKER, "t", POLICY
    )
    assert clean is not None and clean.accepted and clean.axioms == ()
    assert parse_axiom_report("'t' does not depend on any axioms\n", MARKER, "t", POLICY) is None
    other = f"{MARKER}\n'X.t' does not depend on any axioms\n"
    assert parse_axiom_report(other, MARKER, "t", POLICY) is None


@pytest.mark.parametrize("name", ["t'", "t''", "a'b", "Foo.bar'", "x'.y'"])
def test_report_names_with_apostrophes_are_read_whole(name: str) -> None:
    clean = parse_axiom_report(
        f"{MARKER}\n'{name}' does not depend on any axioms\n", MARKER, name, POLICY
    )
    assert clean is not None and clean.accepted and clean.theorem == name
    output = f"{MARKER}\n'{name}' depends on axioms: [propext,\n sorryAx,\n bad']\n"
    listed = parse_axiom_report(output, MARKER, name, POLICY)
    assert listed is not None and not listed.accepted
    assert listed.sorry == ("sorryAx",) and listed.custom == ("bad'",)


@pytest.mark.parametrize(("reported", "asked"), [("t'", "t"), ("t", "t'"), ("a'b", "b")])
def test_report_for_a_name_differing_by_an_apostrophe_is_refused(reported: str, asked: str) -> None:
    output = f"{MARKER}\n'{reported}' does not depend on any axioms\n"
    assert parse_axiom_report(output, MARKER, asked, POLICY) is None


def test_response_rejects_disallowed_or_missing_axioms() -> None:
    info = LeanChecker().info
    bad = classify_axioms("t", ["bad"], POLICY)
    rejected = response_from(run(""), info, bad)
    assert rejected.valid_steps == 0 and "error: rejected axioms: bad" in rejected.messages
    missing = response_from(run(""), info, require_axioms=True)
    assert missing.valid_steps == 0 and "error: axiom report missing" in missing.messages
    ok = response_from(run(""), info, classify_axioms("t", ["propext"], POLICY))
    assert ok.valid_steps == 1 and ok.messages == ("axioms: propext",)


def check(req: VerifyRequest) -> tuple[VerifyResponse, AxiomReport | None]:
    return asyncio.run(checker().check(req, ctx()))


@needs_image
def test_container_reports_standard_axioms_and_accepts() -> None:
    response, report = check(request("by simp"))
    assert response.valid_steps == 1, response.messages
    assert report is not None and set(report.axioms) <= {
        "propext",
        "Classical.choice",
        "Quot.sound",
    }


@needs_image
def test_container_rejects_sorry_custom_axiom_and_native_decide() -> None:
    sorry, report = check(request("by sorry"))
    assert sorry.valid_steps == 0 and report is not None and report.sorry == ("sorryAx",)
    source = (
        "axiom bad : False\n\ntheorem t : False := bad\n"
        f'\n#eval IO.println "{MARKER}"\n#print axioms _root_.t\n'
    )
    assert IMAGE is not None
    raw = run_check(IMAGE, source, DEFAULT_LIMITS)
    custom = parse_axiom_report(raw.stdout, MARKER, "t", POLICY)
    assert custom is not None and custom.custom == ("bad",) and not custom.accepted
    assert response_from(raw, LeanChecker().info, custom).valid_steps == 0
    native, report = check(request("by native_decide", statement="theorem t : 2 + 2 = 4"))
    assert native.valid_steps == 0 and report is not None and report.extra_trust


@needs_image
def test_container_checks_a_theorem_with_an_apostrophe_in_its_name() -> None:
    statement = "theorem foo' (n : Nat) : n + 0 = n"
    valid, report = check(request("by simp", statement=statement))
    assert valid.valid_steps == 1 and valid.invalid_steps == 0, valid.messages
    assert report is not None and report.theorem == "foo'" and report.accepted
    sorry, report = check(request("by sorry", statement=statement))
    assert sorry.valid_steps == 0 and report is not None and report.sorry == ("sorryAx",)
    native, report = check(request("by native_decide", statement="theorem foo' : 2 + 2 = 4"))
    assert native.valid_steps == 0 and report is not None and report.extra_trust
    source = (
        "axiom bad' : False\n\ntheorem foo' : False := bad'\n"
        f'\n#eval IO.println "{MARKER}"\n#print axioms _root_.foo\'\n'
    )
    assert IMAGE is not None
    raw = run_check(IMAGE, source, DEFAULT_LIMITS)
    custom = parse_axiom_report(raw.stdout, MARKER, "foo'", POLICY)
    assert custom is not None and custom.custom == ("bad'",) and not custom.accepted
    assert response_from(raw, LeanChecker().info, custom).valid_steps == 0


@needs_image
def test_container_namespace_cannot_redirect_axiom_query() -> None:
    proof = "trivial\n\nnamespace X\ntheorem t : True := trivial\n-- "
    response, report = check(request(proof, statement="theorem t : True"))
    assert report is not None and report.theorem == "t"
    assert response.valid_steps == 1


WEAK = r"theorem t (n : Nat) : n + 0 = n \/ True"


def test_matching_request_has_no_goal_mismatch() -> None:
    target = confirmed(STATEMENT)
    assert goal_mismatches(request("by simp", target=target), target) == ()
    # Only normalisation that leaves the hash unchanged is tolerated.
    spaced = request("by simp", statement=STATEMENT + "   \r\n", target=target)
    assert goal_mismatches(spaced, target) == ()


def test_weakened_or_changed_statement_is_a_goal_mismatch() -> None:
    target = confirmed(STATEMENT)
    weak = goal_mismatches(request("by simp", statement=WEAK, target=target), target)
    assert weak == ("lean_code differs from the confirmed target statement",)
    other = request("by simp", target=confirmed("theorem t (n : Nat) : 0 + n = n"))
    assert "statement_hash differs from the confirmed target" in goal_mismatches(other, target)
    assert "statement_id differs from the confirmed target" in goal_mismatches(other, target)
    assert goal_mismatches(other, None)[0].startswith("no confirmed target")


def test_target_for_another_toolchain_is_a_goal_mismatch() -> None:
    old = confirmed(STATEMENT, toolchain="leanprover/lean4:v4.15.0")
    (reason,) = goal_mismatches(request("by simp", target=old), old)
    assert "toolchain" in reason


def test_checker_rejects_mismatch_before_running_lean() -> None:
    # A mismatch must not start a container, so the image name is never used.
    weak = request("by simp", statement=WEAK, target=confirmed(STATEMENT))
    for engine, req in [
        (LeanChecker("no-such-image", targets=TARGETS.get), weak),
        (LeanChecker("no-such-image"), request("by simp")),
    ]:
        with pytest.raises(EngineFailureError) as error:
            asyncio.run(engine.verify(req, ctx()))
        assert error.value.failure_code is FailureCode.SEMANTIC_MISMATCH


@needs_image
def test_container_rejects_compiling_proof_of_weakened_goal() -> None:
    proof = "Or.inr trivial"
    assert verify(request(proof, statement=WEAK)).valid_steps == 1  # it compiles
    weakened = request(proof, statement=WEAK, target=confirmed(STATEMENT))
    with pytest.raises(EngineFailureError) as error:
        verify(weakened)
    assert error.value.failure_code is FailureCode.SEMANTIC_MISMATCH


@needs_image
def test_container_checks_confirmed_statement_not_request_copy() -> None:
    # Normalisation keeps the hash, so the request passes the match; Lean then checks the target.
    target = confirmed("theorem t (n : Nat) : n + 1 = n")
    req = request("by simp", statement="theorem t (n : Nat) : n + 1 = n\n", target=target)
    response = verify(req)
    assert response.valid_steps == 0 and response.invalid_steps >= 1


# Controlled equivalent form (F-04.12).

FORM = "theorem f (n : Nat) : n = n + 0"
IFF_PROOF = "⟨fun h n => (h n).symm, fun h n => (h n).symm⟩"


def form_checker(*forms: EquivalentForm, image: str | None = None) -> LeanChecker:
    archive = {(f.target_id, f.form_hash): f for f in forms}
    return LeanChecker(
        image or IMAGE or "unused",
        targets=TARGETS.get,
        forms=lambda target_id, form_hash: archive.get((target_id, form_hash)),
    )


def test_equivalent_form_is_hashed_under_the_target() -> None:
    target = confirmed(STATEMENT)
    form = equivalent_form(target, FORM, IFF_PROOF, id=uuid4())
    assert form.form_hash == statement_hash(FORM, IMPORTS, TOOLCHAIN)
    assert (form.target_id, form.target_hash) == (target.id, target.statement_hash)
    with pytest.raises(ValueError, match="equals"):
        equivalent_form(target, STATEMENT, IFF_PROOF, id=uuid4())
    with pytest.raises(ValueError):
        equivalent_form(target, "lemma f : True", IFF_PROOF, id=uuid4())


def test_equivalence_source_fixes_both_propositions_before_untrusted_text() -> None:
    target = confirmed(STATEMENT)
    form = equivalent_form(target, FORM, IFF_PROOF, id=uuid4())
    source = equivalence_source(target, form, "by simp", "M")
    prop_target = source.index("def _mathlab_P_target : Prop := ∀ (n : Nat), n + 0 = n")
    prop_form = source.index("def _mathlab_P_form : Prop := ∀ (n : Nat), n = n + 0")
    proof = source.index(f"{FORM} := by simp")
    assert prop_target < prop_form < proof
    assert "theorem _mathlab_equiv : _mathlab_P_target ↔ _mathlab_P_form := " + IFF_PROOF in source
    assert "theorem _mathlab_goal : _mathlab_P_target := _mathlab_equiv.mpr _root_.f" in source
    assert source.rstrip().endswith("#check @_root_._mathlab_goal")


def test_goal_type_is_read_after_the_last_marker() -> None:
    good = "M\n'_mathlab_goal' depends on axioms: []\n_mathlab_goal : _mathlab_P_target\n"
    assert goal_type_matches(good, "M")
    assert not goal_type_matches("_mathlab_goal : _mathlab_P_target\n", "M")
    assert not goal_type_matches("M\n_mathlab_goal : True\n", "M")
    forged = "M\n_mathlab_goal : _mathlab_P_target\nM\n_mathlab_goal : True\n"
    assert not goal_type_matches(forged, "M")


def test_form_without_archived_equivalence_is_rejected_before_lean() -> None:
    target = confirmed(STATEMENT)
    other = confirmed(STATEMENT)
    foreign = equivalent_form(other, FORM, IFF_PROOF, id=uuid4())
    req = request("by simp", statement=FORM, target=target)
    for engine in (
        form_checker(image="no-such-image"),
        form_checker(foreign, image="no-such-image"),
    ):
        with pytest.raises(EngineFailureError) as error:
            asyncio.run(engine.verify(req, ctx()))
        assert error.value.failure_code is FailureCode.SEMANTIC_MISMATCH


def test_sources_keep_the_proof_out_of_a_trailing_line_comment() -> None:
    target = confirmed("theorem t (n : Nat) : n + 0 = n -- target")
    form = equivalent_form(target, FORM + " -- form", IFF_PROOF, id=uuid4())
    direct = lean_source(request("by simp", statement=target.lean_code, target=target), IMPORTS)
    assert "-- target\n:= by simp" in direct
    assert "-- target\n:= by sorry" in statement_source(target, "t")
    assert "-- form\n:= by simp" in equivalence_source(target, form, "by simp", "M")


@needs_image
def test_container_accepts_a_statement_ending_in_a_line_comment() -> None:
    """The proof is not part of the comment (F-03.22)."""
    target = confirmed("theorem t (n : Nat) : n + 0 = n -- target")
    checker = LeanChecker(IMAGE or "unused", targets=TARGETS.get)
    req = request("by simp", statement=target.lean_code, target=target)
    outcome = asyncio.run(checker.check_outcome(req, ctx(300)))
    assert outcome.response.valid_steps == 1
    assert outcome.recheck is not None and outcome.recheck.passed


@needs_image
def test_container_accepts_equivalent_form_and_names_the_equivalence() -> None:
    target = confirmed(STATEMENT)
    form = equivalent_form(target, FORM, IFF_PROOF, id=uuid4())
    req = request("by simp", statement=FORM, target=target)
    outcome = asyncio.run(form_checker(form).check_outcome(req, ctx(300)))
    assert outcome.response.valid_steps == 1
    assert f"equivalence: {form.id}" in outcome.response.messages
    assert outcome.equivalence == form
    assert outcome.recheck is not None and outcome.recheck.passed


@needs_image
def test_container_accepts_equivalent_form_of_statements_with_comments() -> None:
    """A ``)`` or a line comment in a signature does not break the propositions (F-03.21)."""
    target = confirmed("theorem t (n : Nat /- ) -/) : n + 0 = n -- target")
    commented = "theorem f (n : Nat) -- )\n    : n = n + 0"
    form = equivalent_form(target, commented, IFF_PROOF, id=uuid4())
    req = request("by simp", statement=commented, target=target)
    outcome = asyncio.run(form_checker(form).check_outcome(req, ctx(300)))
    assert outcome.response.valid_steps == 1
    assert f"equivalence: {form.id}" in outcome.response.messages


@needs_image
def test_container_reads_comment_marks_in_literals_as_text() -> None:
    """Raw and interpolated strings, characters and names, each next to a comment (F-03.23)."""
    literals = (
        r"""(r"\" ++ "/- a -/").length = 8 ∧ (r#"a"/- b -/"#).length = 9 """
        r"""∧ s!"{"/- a -/"} -- {1 /- } -/}" = "/- a -/ -- 1" ∧ '\"' ≠ 'a' ∧ «a--b» = «a--b»"""
    )
    target = confirmed(f"theorem t («a--b» : Nat /- ) -/) : {literals} -- target")
    commented = f"theorem f («a--b» : Nat) : /- ( -/ {literals}"
    form = equivalent_form(target, commented, "Iff.rfl", id=uuid4())
    proof = "by\n  refine ⟨?_, ?_, ?_, ?_, rfl⟩ <;> decide"
    req = request(proof, statement=commented, target=target)
    outcome = asyncio.run(form_checker(form).check_outcome(req, ctx(600)))
    assert outcome.response.valid_steps == 1, outcome.response.messages
    assert f"equivalence: {form.id}" in outcome.response.messages


@needs_image
def test_container_rejects_one_sided_implication() -> None:
    target = confirmed(STATEMENT)
    # The form implies the target, but only one direction is proven.
    one_way = equivalent_form(target, FORM, "fun h n => (h n).symm", id=uuid4())
    req = request("by simp", statement=FORM, target=target)
    outcome = asyncio.run(form_checker(one_way).check_outcome(req, ctx(300)))
    assert outcome.response.valid_steps == 0
    assert not any(m.startswith("equivalence:") for m in outcome.response.messages)


@pytest.mark.parametrize(
    ("result", "error"),
    [
        (run("T.lean:3:8: warning: declaration uses 'sorry'\n"), None),
        (run("T.lean:3:20: error: unknown identifier 'm'\n", 1), EngineFailureError),
        (run(""), EngineFailureError),
        (run("", 125), EngineUnavailableError),
        (
            run("").model_copy(update={"failure_class": FailureClass.RESOURCE_EXHAUSTION}),
            EngineTimeoutError,
        ),
        (FileNotFoundError("docker"), EngineUnavailableError),
    ],
    ids=["elaborates", "error", "no statement", "sandbox failed", "limits", "no docker"],
)
def test_elaborator_tells_a_bad_statement_from_a_broken_sandbox(
    monkeypatch: pytest.MonkeyPatch,
    result: SandboxResult | Exception,
    error: type[Exception] | None,
) -> None:
    sources: list[str] = []

    def fake(image: str, source: str, limits: object) -> SandboxResult:
        sources.append(source)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr("mathlab.engines.lean_check.run_check", fake)
    asked = StatementElaborator("image").open_goal(STATEMENT, ctx())
    if error is None:
        asyncio.run(asked)
    else:
        with pytest.raises(error):
            asyncio.run(asked)
    assert sources == [f"import Mathlib\n\n{STATEMENT} := by sorry\n"]


@needs_image
def test_container_elaborates_statements() -> None:
    elaborator = StatementElaborator(IMAGE or "unused")
    asyncio.run(elaborator.open_goal(STRICT + STATEMENT, ctx()))
    # Without ``STRICT`` Lean would bind the unknown ``m`` itself.
    with pytest.raises(EngineFailureError, match="m"):
        asyncio.run(elaborator.open_goal(STRICT + "theorem t (n : Nat) : m = n", ctx()))
