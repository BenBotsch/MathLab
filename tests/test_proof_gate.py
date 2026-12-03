"""CI gate for released proof artifacts (F-00.06).

The axiom check needs the Lean image (``MATHLAB_TEST_LEAN_IMAGE``, e.g. ``mathlab-lean:latest``).
"""

import os
from pathlib import Path

import pytest

from mathlab.proof_gate import (
    LEAN_PROJECT,
    check_axioms,
    main,
    parse_report,
    released_artifacts,
    scan,
)

IMAGE = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")
lean = pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")

PROOF = "import Mathlib.Tactic\n\ntheorem t (n : Nat) : 2 * n = n + n := by\n  omega\n"


def write(tmp_path: Path, source: str) -> Path:
    path = tmp_path / "Released.lean"
    path.write_text(source, encoding="utf-8")
    return path


def test_released_artifacts_are_the_library_modules() -> None:
    paths = released_artifacts()
    assert paths[0] == LEAN_PROJECT / "MathlabLean.lean"
    assert LEAN_PROJECT / "MathlabLean" / "OddSum.lean" in paths


def test_released_artifacts_pass_the_scan() -> None:
    assert [f for p in released_artifacts() for f in scan(p)] == []


@pytest.mark.parametrize(
    ("source", "line", "message"),
    [
        ("theorem t : 1 = 1 := by\n  sorry\n", 2, "`sorry`"),
        ("theorem t : 1 = 1 := by admit\n", 1, "`admit`"),
        ("theorem t : 1 = 1 := by\n  first | rfl | sorry\n", 2, "`sorry`"),
        ("axiom bad : False\n", 1, "`axiom` declaration"),
        ("private axiom bad : False\n", 1, "`axiom` declaration"),
        ("@[simp] axiom bad : 1 = 2\n", 1, "`axiom` declaration"),
    ],
)
def test_scan_refuses_unfinished_proofs_and_axioms(
    tmp_path: Path, source: str, line: int, message: str
) -> None:
    [finding] = scan(write(tmp_path, source))
    assert finding.line == line
    assert message in finding.message


def test_scan_ignores_comments_strings_and_names(tmp_path: Path) -> None:
    source = (
        "/-! A doc comment may say sorry. /- nested sorry -/ still a comment -/\n"
        "-- sorry in a line comment\n"
        'def msg : String := "sorry \\" axiom"\n'
        "theorem no_sorry_here : True := trivial\n"
        "theorem sorry' : True := trivial\n"
        "-- axiom in a comment\n"
        "def axioms : Nat := 0\n"
        "theorem uses_Foo.sorry : True := trivial\n"
    )
    assert scan(write(tmp_path, source)) == []


def test_main_fails_on_a_sorry(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = write(tmp_path, PROOF)
    bad = tmp_path / "Bad.lean"
    bad.write_text(PROOF.replace("omega", "sorry"), encoding="utf-8")
    assert main([str(good)]) == 0
    assert main([str(good), str(bad)]) == 1
    assert f"REFUSED: {bad}:4: `sorry`" in capsys.readouterr().err


def test_report_counts_only_after_the_last_marker() -> None:
    output = "x\tpropext\nM\nfake\t\nM\nt\tpropext,sorryAx\nu\t\n"
    assert parse_report(output, "M") == {"t": ("propext", "sorryAx"), "u": ()}
    assert parse_report("t\tpropext\n", "M") is None


@lean
def test_released_artifacts_use_only_standard_axioms() -> None:
    assert IMAGE is not None
    assert [f for p in released_artifacts() for f in check_axioms(p, IMAGE)] == []


@lean
def test_axiom_check_refuses_what_the_scan_cannot_see(tmp_path: Path) -> None:
    assert IMAGE is not None
    # A macro hides `sorry` from the source scan; the axiom report still shows `sorryAx`.
    hidden = (
        "import Mathlib.Tactic\n\n"
        'macro "later" : tactic => `(tactic| exact sorryAx _ false)\n\n'
        "theorem t (n : Nat) : n = n := by later\n\n"
        "theorem fast : 2 ^ 10 = 1024 := by native_decide\n"
    )
    path = write(tmp_path, hidden)
    assert [f for f in scan(path) if "sorry" in f.message] == []
    messages = [f.message for f in check_axioms(path, IMAGE)]
    assert any(m.startswith("t uses sorryAx") for m in messages), messages
    assert any(m.startswith("fast uses fast._native.") for m in messages), messages
    assert check_axioms(write(tmp_path, PROOF), IMAGE) == []


@lean
def test_axiom_check_refuses_a_file_that_does_not_compile(tmp_path: Path) -> None:
    assert IMAGE is not None
    [finding] = check_axioms(write(tmp_path, "theorem t : 1 = 2 := rfl\n"), IMAGE)
    assert finding.message.startswith("does not compile")
