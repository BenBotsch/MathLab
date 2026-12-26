# ruff: noqa: RUF001  (Lean notation in statements)
"""General lemmas out of an accepted proof (F-25.08).

The container tests run only when ``MATHLAB_TEST_LEAN_IMAGE`` names the Lean image. The others
replace Lean with a recorded answer.
"""

import asyncio
import json
import os
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from mathlab.core.contracts import RequestContext, VerifyRequest
from mathlab.engines.lean_check import DEFAULT_LIMITS, TOOLCHAIN, CheckOutcome, LeanChecker
from mathlab.engines.sandbox import SandboxLimits, SandboxResult
from mathlab.engines.verification_archive import archive_check
from mathlab.proofs import lemma_extraction
from mathlab.proofs.lemma_extraction import (
    ExtractedLemmas,
    LemmaExtractionError,
    extract_lemmas,
    run_lemma_extraction,
)
from mathlab.proofs.lemmas import LemmaTargets
from mathlab.storage.artifacts import FileSystemArtifactStore
from test_proof_steps import archived
from test_tactic_generator import NOW, confirmed

IMAGE = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")
needs_lean = pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")


def lemma(name: str, binders: str, conclusion: str, proof: str = "by simp") -> dict[str, Any]:
    return {
        "name": name,
        "start": 0,
        "binders": binders,
        "conclusion": conclusion,
        "proof": proof,
    }


def record(*candidates: dict[str, Any], omitted: int = 0) -> str:
    return json.dumps({"candidates": candidates, "omitted": omitted})


def extract(tmp_path: Path, answer: str) -> ExtractedLemmas:
    store, result = archived(tmp_path)
    return extract_lemmas(store, result, runner=lambda *_: answer)


def test_a_candidate_becomes_a_theorem_of_its_own(tmp_path: Path) -> None:
    found = extract(
        tmp_path,
        record(
            lemma("h", "(a : Nat)", "a = a", "by rfl"),
            {"name": "k", "start": 9, "reason": "NOT_GENERAL"},
            lemma("closed", "", "∀ n : Nat, n = n"),
            omitted=2,
        ),
    )
    assert [(c.name, c.lean_statement, c.proof) for c in found.candidates] == [
        ("t_h", "theorem t_h (a : Nat) : a = a", "by rfl"),
        ("t_closed", "theorem t_closed : ∀ n : Nat, n = n", "by simp"),
    ]
    assert [(p.name, p.reason) for p in found.passed_over] == [("k", "NOT_GENERAL")]
    assert found.omitted == 2


def test_names_are_plain_and_distinct_and_statements_occur_once(tmp_path: Path) -> None:
    found = extract(
        tmp_path,
        record(
            lemma("h₁", "(a : Nat)", "a = a"),
            lemma("h₂", "(a : Nat)", "a ≤ a"),
            lemma("again", "(a : Nat)", "a = a"),
        ),
    )
    assert [c.name for c in found.candidates] == ["t_h_", "t_h__2"]
    assert [(p.name, p.reason) for p in found.passed_over] == [("again", "DUPLICATE")]


def test_lean_gets_the_archived_source_and_the_limits(tmp_path: Path) -> None:
    store, result = archived(tmp_path)
    calls: list[tuple[object, ...]] = []

    def runner(*args: Any) -> str:
        calls.append(args)
        return record()

    extract_lemmas(store, result, runner=runner, image="local", accept=3)
    [(image, source, _, theorem, begin, accept, limits)] = calls
    assert (image, theorem, begin, accept) == ("local", "t", 0, 3)
    assert "theorem t" in str(source) and isinstance(limits, SandboxLimits)


def test_a_rejected_proof_gives_no_lemmas(tmp_path: Path) -> None:
    store, result = archived(tmp_path)
    rejected = result.model_copy(update={"valid_steps": 0, "invalid_steps": 1})
    with pytest.raises(LemmaExtractionError, match="accepts no proof"):
        extract_lemmas(store, rejected, runner=lambda *_: pytest.fail("Lean must not run"))


@pytest.mark.parametrize(
    "answer",
    [
        "{}",
        record({"name": "h", "start": 0}),
        record(lemma("h", "", "a") | {"reason": "UNREADABLE"}),
    ],
)
def test_an_unreadable_record_is_an_error(tmp_path: Path, answer: str) -> None:
    with pytest.raises(LemmaExtractionError, match="unreadable lemma record"):
        extract(tmp_path, answer)


@pytest.mark.parametrize(
    ("binders", "conclusion"),
    [
        ("", "True := trivial def zz : False → False"),
        ("", "True := trivial\n\ndef zz : False → False"),
        ("(a : Nat) : a = a := rfl theorem zz", "False"),
        ("", "True where axiom zz : False"),
        ("", "Nat → True | _ => trivial theorem zz : False"),
        ("", "True /- theorem zz : False -/"),
        ("", "True -- zz"),
        ("", "'(' = '(' := rfl axiom zz : ')' = 'a'"),
        ("", '"(" = "(" := rfl axiom zz : ")" = ""'),
        ("", "(True"),
        ("", "True) := (trivial"),
    ],
)
def test_a_forged_statement_with_more_than_a_signature_is_passed_over(
    tmp_path: Path, binders: str, conclusion: str
) -> None:
    """The proof runs beside the exporter, so the record is as untrusted as the proof."""
    found = extract(tmp_path, record(lemma("h", binders, conclusion)))
    assert not found.candidates
    assert [p.reason for p in found.passed_over] == ["NOT_PRINTABLE"]


@pytest.mark.parametrize(
    "conclusion",
    [
        "|a - b| ≤ |a| + |b|",
        "Continuous fun x => |x|",
        "(let y := a; y) = a",
        "{x | x < a} = Set.Iio a",
        "f' a = ⟨a, h'⟩.1",
    ],
)
def test_common_notation_is_a_signature(tmp_path: Path, conclusion: str) -> None:
    assert len(extract(tmp_path, record(lemma("h", "(a : ℝ)", conclusion))).candidates) == 1


def test_an_oversized_record_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def run(_image: str, _command: list[str], work: Path, _limits: SandboxLimits) -> SandboxResult:
        (work / lemma_extraction.EXPORT_NAME).write_text("{" + " " * 100, encoding="utf-8")
        return SandboxResult(exit_code=0, stdout="", stderr="", timed_out=False, failure_class=None)

    monkeypatch.setattr(lemma_extraction, "run_sandboxed", run)
    monkeypatch.setattr(lemma_extraction, "MAX_RECORD_BYTES", 100)
    with pytest.raises(LemmaExtractionError, match="too large"):
        run_lemma_extraction("image", "source", ("Mathlib",), "t", 0, 20, DEFAULT_LIMITS)


def test_a_failed_lean_run_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    failed = SandboxResult(
        exit_code=1, stdout="boom", stderr="", timed_out=False, failure_class=None
    )
    monkeypatch.setattr(lemma_extraction, "run_sandboxed", lambda *_: failed)
    with pytest.raises(LemmaExtractionError, match="boom"):
        run_lemma_extraction("image", "source", ("Mathlib",), "t", 0, 20, DEFAULT_LIMITS)


def check(statement: Any, proof: str) -> CheckOutcome:
    assert IMAGE is not None
    checker = LeanChecker(IMAGE, targets={statement.id: statement}.get)
    request = VerifyRequest(
        statement_id=statement.id,
        statement_hash=statement.statement_hash,
        lean_code=statement.lean_code,
        proof_code=proof,
    )
    ctx = RequestContext(trace_id=uuid4(), idempotency_key="lemmas", timeout_seconds=900)
    return asyncio.run(checker.check_outcome(request, ctx))


def extract_and_check(tmp_path: Path, statement: str, proof: str) -> ExtractedLemmas:
    """The lemmas of ``proof``; the trusted checker accepts each of them on its own."""
    store = FileSystemArtifactStore(tmp_path)
    result = archive_check(store, check(confirmed(statement), proof), id=uuid4(), created_at=NOW)
    found = extract_lemmas(store, result)
    targets = LemmaTargets(TOOLCHAIN)
    for candidate in found.candidates:
        target = targets.confirm(candidate.lean_statement, ("Mathlib",), NOW)
        own = check(target, candidate.proof)
        assert own.response.valid_steps == 1 and own.response.invalid_steps == 0, (
            candidate,
            own.response.messages,
        )
    return found


SAMPLE = """\
theorem sample {α : Type*} [Fintype α] (f : α → ℝ) (hf : ∀ x, 0 ≤ f x) (a b c : ℝ) (ha : 0 < a)
    (hb : 0 < b) (hc : c = 3) : 0 ≤ (a / b + b / a - 2) + ∑ x, f x"""
SAMPLE_PROOF = """\
by
  have h1 : 0 < a * b := by positivity
  have two : (2 : ℝ) + 2 = 4 := by norm_num
  have key : 2 ≤ a / b + b / a := by
    have h2 : a / b + b / a - 2 = (a - b)^2 / (a * b) := by
      field_simp
      ring
    have h3 : 0 ≤ (a - b)^2 / (a * b) := by positivity
    linarith
  have rec' : ∀ k : ℕ, k ≤ 2 ^ k
    | 0 => by norm_num
    | k + 1 => by
      have ih : k < 2 ^ k := Nat.lt_two_pow_self
      rw [pow_succ]
      omega
  set s := ∑ x, f x with hs
  have h4 : 0 ≤ s := by
    rw [hs]
    exact Finset.sum_nonneg fun x _ => hf x
  linarith"""


@needs_lean
def test_lemmas_of_a_proof_carry_only_what_they_use_and_pass_the_checker(tmp_path: Path) -> None:
    found = extract_and_check(tmp_path, SAMPLE, SAMPLE_PROOF)
    statements = {c.name: c.lean_statement for c in found.candidates}
    # Neither ``f`` nor ``c`` nor the outer steps are assumptions of ``key``.
    assert statements["sample_key"] == (
        "theorem sample_key (a b : ℝ) (ha : 0 < a) (hb : 0 < b) : 2 ≤ a / b + b / a"
    )
    assert statements["sample_rec_"] == "theorem sample_rec_ : ∀ (k : ℕ), k ≤ 2 ^ k"
    assert "[Fintype α]" in statements["sample_h4"] and "(a b" not in statements["sample_h4"]
    reasons = {p.name: p.reason for p in found.passed_over}
    assert reasons["two"] == "NOT_GENERAL" and reasons["ih"] == "LIBRARY_INSTANCE"


@needs_lean
def test_lemmas_keep_the_context_of_the_statement(tmp_path: Path) -> None:
    statement = (
        "open Finset\n\ndef twice (n : ℕ) : ℕ := n + n\n\n"
        "theorem even_sum (n : ℕ) : 2 ∣ twice n + ∑ i ∈ range n, twice i"
    )
    proof = """\
by
  have each : ∀ m : ℕ, 2 ∣ twice m := by
    intro m
    unfold twice
    omega
  exact dvd_add (each n) (dvd_sum fun i _ => each i)"""
    [only] = extract_and_check(tmp_path, statement, proof).candidates
    assert only.lean_statement.startswith("open Finset\n\ndef twice")
    assert only.lean_statement.endswith("theorem even_sum_each : ∀ (m : ℕ), 2 ∣ twice m")


@needs_lean
def test_other_theorems_in_the_proof_text_give_no_lemmas(tmp_path: Path) -> None:
    proof = """\
by
  have own : ∀ m : ℕ, m ≤ m + m := by
    intro m
    omega
  exact Nat.succ_le_succ (own n)

theorem helper (n : ℕ) : n * n + n = n * (n + 1) := by
  have unrelated : ∀ m : ℕ, m * m + m = m * (m + 1) := by
    intro m
    ring
  exact unrelated n"""
    found = extract_and_check(tmp_path, "theorem host (n : ℕ) : n + 1 ≤ n + n + 1", proof)
    assert [c.name for c in found.candidates] == ["host_own"]
    assert not found.passed_over


@needs_lean
def test_a_proof_that_forges_the_record_gives_no_false_statement(tmp_path: Path) -> None:
    forged = record(lemma("x", "", "True := trivial\n\ndef zz : False → False", "id"))
    text = json.dumps(forged, ensure_ascii=False)
    folder = "/work"
    proof = f"""\
trivial

#eval show IO Unit from do
  if ← System.FilePath.pathExists "{folder}/{lemma_extraction.SCRIPT_NAME}" then
    IO.FS.writeFile "{folder}/{lemma_extraction.EXPORT_NAME}" {text}
    IO.Process.exit 0"""
    found = extract_and_check(tmp_path, "theorem host : True", proof)
    assert not found.candidates
    assert [(p.name, p.reason) for p in found.passed_over] == [("x", "NOT_PRINTABLE")]
