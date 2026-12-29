# ruff: noqa: RUF001
"""Context before the target statement: ``open`` lines, options and definitions (F-04.20).

The container tests need the Lean image (``MATHLAB_TEST_LEAN_IMAGE``).
"""

import asyncio
import os
from pathlib import Path
from uuid import uuid4

import pytest

from mathlab.agents.strategy_agents import UnsupportedStatementError, induction_obligations
from mathlab.benchmarks.external_benchmarks import load_external
from mathlab.core.canonical import parse_lean
from mathlab.core.contracts import EngineFailureError, FailureCode
from mathlab.core.lean_context import (
    join_source,
    split_context,
    split_scoped,
    strip_comments,
    with_proof,
)
from mathlab.core.target import statement_hash
from mathlab.engines.lean_check import (
    TOOLCHAIN,
    LeanChecker,
    equivalence_source,
    equivalent_form,
    lean_source,
    theorem_name,
    theorem_parts,
)
from mathlab.knowledge.knowledge_ingest import structure_of
from mathlab.knowledge.knowledge_reuse import find_reusable
from mathlab.problems.target_conjecture import conjecture_from_target
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.testing.knowledge import FakeSource
from test_lean_check import IMPORTS, TARGETS, confirmed, ctx, form_checker, request
from test_proof_steps import prove

IMAGE = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")
needs_image = pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")

CONTEXT = "open Nat\n\ndef IsSmall (n : Nat) : Prop := n < 2"
SIGNATURE = "theorem small (n : Nat) (h : n = 0) : IsSmall n"
CODE = join_source(CONTEXT, SIGNATURE)
WIDER = CODE.replace("n < 2", "n < 3")
PROOF = "by\n  subst h\n  unfold IsSmall\n  omega"


def test_context_and_signature_are_separated() -> None:
    assert split_context(CODE) == (CONTEXT, SIGNATURE)
    assert split_context(SIGNATURE) == ("", SIGNATURE)
    assert join_source("", SIGNATURE) == SIGNATURE
    assert theorem_name(CODE) == "small"


@pytest.mark.parametrize(
    "context",
    [
        "/-- A doc comment.\ntheorem fake : False\n-/",
        "/- outer /- inner -/\ntheorem fake : False\n-/",
        "-- theorem, sorry and axiom in a comment",
        'def s : String := "/- \\" sorry"',
        "def c : Char := '\"'",
        r"""def c : Char := '\"' -- sorry""",
        r"""def s := r"\" -- sorry""",
        """def s := r#"a" sorry /-"#""",
        """def s := s!"sorry /- {"theorem --"} axiom\"""",
        "def «a/-b» := 0 -- sorry",
        "def f' := 0 -- sorry '",
        "def noAxiom.sorry' : Nat := 0",
    ],
)
def test_comments_strings_and_longer_names_do_not_count(context: str) -> None:
    assert split_context(join_source(context, SIGNATURE)) == (context, SIGNATURE)


@pytest.mark.parametrize(
    "context",
    [
        "axiom cheat : False",
        "lemma helper : True := trivial",
        "private theorem helper : True := trivial",
        "def answer : Nat := sorry",
        "import Mathlib",
        "namespace Own",
        "/- never closed",
        """def s := s!"{(sorry : Nat)}\"""",
        """def s := s!"{1\"""",
        """def x : True ×' '"'.isDigit = false := ⟨trivial, rfl⟩\ndef y : Nat := sorry -- \"""",
        """def x := f ⁻¹' '"' def y := sorry -- \"""",
        """def x := f '' '"' def y := sorry -- \"""",
        """def x := a =' '"' def y := sorry -- \"""",
        """def x := xs[0]'h ++ "a" def y := sorry -- '""",
        """def s := r"\\" def c := sorry def d := "\"""",
    ],
)
def test_context_that_proves_assumes_or_renames_is_refused(context: str) -> None:
    code = join_source(context, SIGNATURE)
    with pytest.raises(ValueError):
        split_context(code)
    target = confirmed(code)
    with pytest.raises(EngineFailureError) as error:
        asyncio.run(
            LeanChecker("no-such-image", targets=TARGETS.get).verify(
                request("by simp", statement=code, target=target), ctx()
            )
        )
    assert error.value.failure_code is FailureCode.SYNTAX_ERROR


def test_commands_for_the_next_declaration_only_are_split_off() -> None:
    scoped = "open Real in\nset_option maxRecDepth 2048 in"
    assert split_scoped(f"{CONTEXT}\n\n{scoped}") == (CONTEXT, scoped)
    assert split_scoped(scoped) == ("", scoped)
    assert split_scoped(CONTEXT) == (CONTEXT, "")


def test_changed_context_changes_the_hash_and_is_rejected_before_lean() -> None:
    assert statement_hash(CODE, IMPORTS, TOOLCHAIN) != statement_hash(WIDER, IMPORTS, TOOLCHAIN)
    target = confirmed(CODE)
    engine = LeanChecker("no-such-image", targets=TARGETS.get)
    for changed in (WIDER, SIGNATURE, CODE.replace("open Nat", "open Int")):
        with pytest.raises(EngineFailureError) as error:
            asyncio.run(engine.verify(request(PROOF, statement=changed, target=target), ctx()))
        assert error.value.failure_code is FailureCode.SEMANTIC_MISMATCH


def test_proof_stands_after_context_and_signature() -> None:
    source = lean_source(request(PROOF, statement=CODE), IMPORTS, "M")
    assert source.startswith(f"import Mathlib\n\n{CODE} := {PROOF}\n")
    assert "#print axioms _root_.small" in source


def test_equivalent_form_needs_the_context_of_its_target() -> None:
    scoped = f"{CONTEXT}\n\nopen Real in"
    target = confirmed(join_source(scoped, SIGNATURE))
    other = "theorem f (n : Nat) (h : 0 = n) : IsSmall n"
    with pytest.raises(ValueError, match="context"):
        equivalent_form(target, other, "Iff.rfl", id=uuid4())
    form = equivalent_form(target, join_source(scoped, other), "Iff.rfl", id=uuid4())
    source = equivalence_source(target, form, PROOF, "M")
    assert source.count(CONTEXT) == 1
    assert source.index(CONTEXT) < source.index("def _mathlab_P_target")
    for command in (
        "def _mathlab_P_target",
        "def _mathlab_P_form",
        other,
        "theorem _mathlab_equiv",
    ):
        assert f"open Real in\n{command}" in source


def test_readers_of_the_bare_signature_refuse_a_context(tmp_path: Path) -> None:
    """Without the context the signature may mean something else."""
    for reader in (theorem_parts, parse_lean, structure_of):
        with pytest.raises(ValueError):
            reader(CODE)
    assert find_reusable(FakeSource(), FileSystemArtifactStore(tmp_path), CODE) == ()
    plain = "theorem t (x : ℝ) : x = x"
    assert conjecture_from_target(confirmed(plain)) is not None
    assert conjecture_from_target(confirmed(join_source("open Real", plain))) is None


def test_induction_obligations_keep_the_context() -> None:
    split = induction_obligations(join_source(CONTEXT, "theorem t (n : ℕ) : IsSmall (n - n)"))
    assert split.base.lean_statement == join_source(CONTEXT, "theorem t_base : IsSmall (0 - 0)")
    assert split_context(split.step.lean_statement)[0] == CONTEXT
    with pytest.raises(UnsupportedStatementError):
        induction_obligations(join_source("namespace N", SIGNATURE))


@pytest.mark.parametrize(("name", "supported"), [("minif2f", 497), ("proofnet", 366)])
def test_compatible_benchmark_tasks_are_separated_as_imported(name: str, supported: int) -> None:
    benchmark = load_external(name)
    for task in benchmark.compatible():
        assert split_context(task.source) == (task.context.strip(), task.lean_statement)
        target = statement_hash(task.source, benchmark.imports, benchmark.toolchain)
        assert target == task.statement_hash
    assert len(benchmark.compatible()) == supported


@needs_image
def test_container_proof_cannot_change_the_context() -> None:
    """``IsSmall 2`` is false with the confirmed definition, whatever the proof declares."""
    assert IMAGE is not None
    code = join_source(CONTEXT, "theorem two_small : IsSmall 2")
    engine = LeanChecker(IMAGE, targets=TARGETS.get)
    later = "\n\ndef IsSmall (n : Nat) : Prop := n < 3"
    proofs = (
        "by unfold IsSmall; omega",
        f"by unfold IsSmall; omega{later}",
        "by\n  let IsSmall (n : Nat) : Prop := n < 3\n  have h : IsSmall 2 := by decide\n  exact h",
        "test\nwhere\n  IsSmall (n : Nat) : Prop := n < 3\n  test : IsSmall 2 := by decide",
    )
    for proof in proofs:
        assert asyncio.run(engine.verify(request(proof, statement=code), ctx(300))).valid_steps == 0
    accepted = asyncio.run(engine.verify(request(PROOF, statement=CODE), ctx(300)))
    assert accepted.valid_steps == 1, accepted.messages


@needs_image
def test_container_checks_an_equivalent_form_in_context() -> None:
    context = f"{CONTEXT}\n\nopen Real in"
    target = confirmed(join_source(context, SIGNATURE))
    code = join_source(context, "theorem f (n : Nat) (h : 0 = n) : IsSmall n")
    iff = "⟨fun t n h => t n h.symm, fun f n h => f n h.symm⟩"
    form = equivalent_form(target, code, iff, id=uuid4())
    req = request(PROOF, statement=code, target=target)
    response = asyncio.run(form_checker(form).verify(req, ctx(300)))
    assert response.valid_steps == 1, response.messages


@needs_image
def test_container_steps_of_the_context_are_no_proof_steps(tmp_path: Path) -> None:
    context = "def two : {n : Nat // n = 2} := ⟨2, by rfl⟩"
    found = prove(tmp_path, join_source(context, "theorem t : two.1 = 2"), "by\n  exact two.2")
    assert [s.text for s in found.steps] == ["exact two.2"]
    term = prove(tmp_path, join_source(context, "theorem t : two.1 = 2"), "rfl")
    assert [(s.tactic, s.text, s.line) for s in term.steps] == [("term", "rfl", 5)]


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        ("theorem t : True", "theorem t : True := by trivial"),
        ("theorem t : True /- c -/", "theorem t : True /- c -/ := by trivial"),
        ("theorem t : True -- c", "theorem t : True -- c\n:= by trivial"),
        ("-- c\ntheorem t : True", "-- c\ntheorem t : True := by trivial"),
        ("theorem t : True -- c\n", "theorem t : True -- c\n := by trivial"),
    ],
)
def test_with_proof_does_not_put_the_proof_into_a_comment(statement: str, expected: str) -> None:
    assert with_proof(statement, "by trivial") == expected
    assert strip_comments(with_proof(statement, "by trivial")).endswith(":= by trivial")
