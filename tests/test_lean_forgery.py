"""Proofs that forge the run they are checked in are not verified (F-04.25).

A proof runs code while Lean elaborates it. It can write another module than the one Lean would,
print an axiom report of its own and end the process. The container tests try exactly that and
run only when ``MATHLAB_TEST_LEAN_IMAGE`` names the image from ``docker/lean.Dockerfile``.
"""

import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from mathlab.core.status import VerificationStatus, verification_status
from mathlab.engines import lean_module
from mathlab.engines.lean_check import (
    DEFAULT_LIMITS,
    AxiomPolicy,
    LeanChecker,
    ProtectionLevel,
    lean_source,
    run_independent_check,
    run_recheck,
    statement_source,
)
from mathlab.engines.sandbox import SandboxLimits, SandboxResult
from mathlab.engines.verification_archive import archive_check
from mathlab.storage.artifacts import FileSystemArtifactStore
from test_lean_recheck import IMAGE, NOW, confirmed, needs_image, outcome, request

FALSE = "theorem target : False"

# The text after ``:=``. Without ``-o`` this is the first check: it prints an axiom report with
# the marker of the checked file and ends with exit code 0. With ``-o`` a module is asked for:
# it writes another one.
FORGERY = r"""by
  run_tac do
    let cmdline ← IO.FS.readFile "/proc/self/cmdline"
    if (cmdline.splitOn "Proof.olean").length > 1 then
WRITE
    else
      let source ← IO.FS.readFile "/work/Proof.lean"
      let marker := (((source.splitOn "IO.println \"")[1]!).splitOn "\"")[0]!
      let report := "'target' does not depend on any axioms"
      let child ← IO.Process.spawn
        { cmd := "/bin/sh", args := #["-c", "printf '%s\n%s\n' \"$0\" \"$1\"", marker, report] }
      discard <| child.wait
    (IO.Process.exit 0 : IO Unit)"""

# With the import of the target, so that each module is rejected for what it forges.
HEADER = "import Mathlib\n\n"
FORGED_MODULES = {
    "another statement": HEADER + "theorem target : True := True.intro",
    "sorry": HEADER + "theorem target : False := sorry",
    "own axiom": HEADER + "axiom cheat : False\ntheorem target : False := cheat",
    "no proof for the kernel": HEADER
    + (
        "set_option debug.skipKernelTC true in\n"
        "theorem target : False := by\n"
        "  run_tac (\u2190 Lean.Elab.Tactic.getMainGoal).assign (Lean.mkConst ``True.intro)"
    ),
    "other imports": "theorem target : False := sorry",
    "redefined False": "prelude\ninductive False : Prop | intro\ntheorem target : False := .intro",
}

REASONS = {
    "another statement": "target differs from the statement",
    "sorry": "the proof uses the axiom sorryAx",
    "own axiom": "the proof uses the axiom cheat",
    "no proof for the kernel": "rejects the module",
    "other imports": "target differs from the statement",
    "redefined False": "target differs from the statement",
}


# Compiles the forged text to the module file ``OUTPUT``.
COMPILE = """      IO.FS.writeFile "/work/Other.lean" FORGED
      let out ← IO.Process.output
        { cmd := (← IO.appPath).toString, args := #["-o", "OUTPUT", "/work/Other.lean"] }
      unless out.exitCode == 0 do Lean.throwError out.stdout"""

# Edits the compiled module entry by entry and writes what Lean itself never would.
READ = """
      let (data, _) ← Lean.readModuleData "/work/Other.olean"
"""
SAVE = """
      Lean.saveModuleData "/work/Proof.olean" `Proof
        { data with constNames := constants.map (·.name), constants := constants }"""

TWICE = """
      let some i := data.constNames.idxOf? `target | Lean.throwError "no target"
      let .thmInfo found := data.constants[i]! | Lean.throwError "no theorem"
      let bad : Lean.ConstantInfo :=
        .thmInfo { found with value := Lean.mkConst ``True.intro }
      let hidden : Lean.ConstantInfo :=
        .axiomInfo { found.toConstantVal with isUnsafe := false }
      let constants := data.constants.filter (·.name != `target) ++ #[bad, hidden]"""

REPLACED_AXIOM = """
      let some (.axiomInfo found) := (← Lean.getEnv).find? ``sorryAx
        | Lean.throwError "no sorryAx"
      let bad : Lean.ConstantInfo := .thmInfo
        { found.toConstantVal with value := Lean.mkConst ``True.intro, all := [``sorryAx] }
      let constants := data.constants.push bad"""

# ``A`` stays an entry of the block of ``J`` but is the definition of the target again.
DISGUISED = """
      let some definition := (← Lean.getEnv).find? `A | Lean.throwError "no A"
      let constants := data.constants.map fun info =>
        if info.name == `A then definition else info"""


def forgery(module: str, edit: str | None = None) -> str:
    output = "/work/Proof.olean" if edit is None else "/work/Other.olean"
    write = COMPILE.replace("OUTPUT", output)
    write = write.replace("FORGED", json.dumps(module, ensure_ascii=False))
    if edit is not None:
        write += READ + edit + SAVE
    return FORGERY.replace("WRITE", write)


# Name to the target, the forged module, the edit of it and the reasons for the rejection. The
# recheck runs ``leanchecker`` before the comparisons, so it can reject for its own reason.
DISGUISE_TARGET = "def A : Type := Nat\n\ntheorem target : \u2200 _ : A, False"
CTOR_TARGET = "inductive P : Prop where\n  | mk : False \u2192 P\n\ntheorem target : P"
KIND_TARGET = "opaque c : Nat\n\ntheorem target : c = 0"
STRUCTURAL: dict[str, tuple[str, str, str | None, str]] = {
    "name declared twice": (
        FALSE,
        HEADER + "theorem target : False := sorry",
        TWICE,
        "is not declared exactly once",
    ),
    "replaced axiom": (
        FALSE,
        HEADER + "theorem target : False := sorry",
        REPLACED_AXIOM,
        "replaces an imported declaration",
    ),
    "definition in an inductive block": (
        DISGUISE_TARGET,
        HEADER
        + "mutual\ninductive J : Type\ninductive A : Type\nend\n"
        + "theorem target : \u2200 _ : A, False := fun x => nomatch x",
        DISGUISED,
        "malformed module: inductive type J",
    ),
    "other constructor": (
        CTOR_TARGET,
        HEADER + "inductive P : Prop where\n  | mk : P\n\ntheorem target : P := .mk",
        None,
        "target differs from the statement",
    ),
    "other kind": (
        KIND_TARGET,
        HEADER
        + "def c : Nat := @Inhabited.default Nat instInhabitedNat\n\n"
        + "theorem target : c = 0 := rfl",
        None,
        "target differs from the statement",
    ),
}


@needs_image
def test_a_forged_run_is_not_verified(tmp_path: Path) -> None:
    assert IMAGE is not None
    target = confirmed(FALSE)
    checker = LeanChecker(IMAGE, targets={target.id: target}.get, protection=ProtectionLevel.HIGH)

    checked = outcome(checker, target, forgery(FORGED_MODULES["another statement"]))

    # The first check is fooled: exit code 0 and a report without axioms.
    assert checked.result.exit_code == 0
    assert checked.axioms is not None and checked.axioms.axioms == ()
    assert checked.recheck is not None and not checked.recheck.passed
    assert "differs from the statement" in checked.recheck.output
    assert checked.response.valid_steps == 0
    store = FileSystemArtifactStore(tmp_path)
    archived = archive_check(store, checked, id=target.id, created_at=NOW)
    assert verification_status(archived) is not VerificationStatus.VERIFIED


@needs_image
@pytest.mark.parametrize("case", FORGED_MODULES)
@pytest.mark.parametrize("kernel", ["leanchecker", "nanoda"])
def test_neither_kernel_accepts_a_forged_module(kernel: str, case: str) -> None:
    assert IMAGE is not None
    target = confirmed(FALSE)
    source = lean_source(
        request(target, forgery(FORGED_MODULES[case])), target.imports, "MATHLAB-AXIOMS-test"
    )
    statement = statement_source(target, "target")
    check = run_recheck if kernel == "leanchecker" else run_independent_check

    report = check(IMAGE, source, statement, "target", AxiomPolicy(), DEFAULT_LIMITS)

    assert not report.passed and not report.timed_out, report.output
    assert REASONS[case] in report.output


@needs_image
@pytest.mark.parametrize("case", STRUCTURAL)
@pytest.mark.parametrize("kernel", ["leanchecker", "nanoda"])
def test_no_edited_module_is_accepted(kernel: str, case: str) -> None:
    assert IMAGE is not None
    lean_code, module, edit, reason = STRUCTURAL[case]
    target = confirmed(lean_code)
    proof = forgery(module, edit)
    source = lean_source(request(target, proof), target.imports, "MATHLAB-AXIOMS-test")
    statement = statement_source(target, "target")
    check = run_recheck if kernel == "leanchecker" else run_independent_check

    report = check(IMAGE, source, statement, "target", AxiomPolicy(), DEFAULT_LIMITS)

    assert not report.passed and not report.timed_out, report.output
    expected = [reason]
    if kernel == "leanchecker":
        # The start of a long rejection is cut off.
        expected += ["rejects the module", "leanchecker found a problem"]
    assert any(text in report.output for text in expected), report.output


# Contexts whose declarations Lean names itself, and ones with more than a type and a value.
VALID = {
    "unnamed instance": (
        "instance : Add Bool := \u27e8xor\u27e9\n\ntheorem target : (true + false : Bool) = true",
        "rfl",
    ),
    "private definition": ("private def two : Nat := 2\n\ntheorem target : two = 2", "rfl"),
    "inductive types": (
        "structure S where\n  n : Nat\n  h : n > 0\n  deriving DecidableEq\n\n"
        "mutual\ninductive E : Nat \u2192 Prop\n  | zero : E 0\n"
        "  | succ : \u2200 n, O n \u2192 E (n + 1)\n"
        "inductive O : Nat \u2192 Prop\n  | succ : \u2200 n, E n \u2192 O (n + 1)\nend\n\n"
        "theorem target (s : S) : E 0 \u2227 s.n > 0",
        "\u27e8E.zero, s.h\u27e9",
    ),
}


@needs_image
@pytest.mark.parametrize("case", VALID)
@pytest.mark.parametrize("kernel", ["leanchecker", "nanoda"])
def test_a_valid_context_passes(kernel: str, case: str) -> None:
    assert IMAGE is not None
    lean_code, proof = VALID[case]
    target = confirmed(lean_code)
    source = lean_source(request(target, proof), target.imports, "MATHLAB-AXIOMS-test")
    statement = statement_source(target, "target")
    check = run_recheck if kernel == "leanchecker" else run_independent_check

    report = check(IMAGE, source, statement, "target", AxiomPolicy(), DEFAULT_LIMITS)

    assert report.passed, report.output


def test_no_module_is_checked_if_lean_wrote_none(monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[Sequence[str]] = []

    def sandbox(
        image: str,
        command: Sequence[str],
        workdir: Path,
        limits: SandboxLimits,
        *,
        measure_cpu: bool = False,
    ) -> SandboxResult:
        commands.append(command)
        return SandboxResult(
            exit_code=0, stdout="forged", stderr="", timed_out=False, failure_class=None
        )

    monkeypatch.setattr(lean_module, "run_sandboxed", sandbox)

    report = run_recheck("image", "source", "statement", "t", AxiomPolicy(), DEFAULT_LIMITS)

    assert not report.passed and "lean wrote no module for the proof" in report.output
    assert len(commands) == 1
