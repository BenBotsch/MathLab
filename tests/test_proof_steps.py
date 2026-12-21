"""Accepted steps and concepts of an archived proof (F-13.01).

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
from mathlab.core.entities import VerificationResult
from mathlab.engines.lean_check import DEFAULT_LIMITS, LeanChecker
from mathlab.engines.sandbox import SandboxResult
from mathlab.engines.verification_archive import archive_check
from mathlab.problems.golden import load_golden
from mathlab.proofs import proof_steps
from mathlab.proofs.proof_steps import (
    ProofSteps,
    StepExtractionError,
    extract_steps,
    run_extraction,
)
from mathlab.storage.artifacts import ArtifactIntegrityError, FileSystemArtifactStore
from mathlab.storage.knowledge import ObjectClass
from test_reference_odd_sum import INDUCTION
from test_tactic_generator import NOW, confirmed
from test_verification_archive import outcome

IMAGE = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")
needs_lean = pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")


def archived(tmp_path: Path) -> tuple[FileSystemArtifactStore, VerificationResult]:
    store = FileSystemArtifactStore(tmp_path)
    return store, archive_check(store, outcome(), id=uuid4(), created_at=NOW)


def constant(name: str, kind: str, **fields: Any) -> dict[str, Any]:
    base = {"name": name, "kind": kind, "module": "M", "doc": None, "type": "T"}
    return base | {"internal": False, "instance": False, "uses": []} | fields


def goal(id_: str, *hypotheses: str) -> dict[str, Any]:
    hyps = [{"id": h, "name": h, "type": "H"} for h in hypotheses]
    return {"id": id_, "target": id_, "hypotheses": hyps}


def step(source: str, text: str, before: list[Any], **fields: Any) -> dict[str, Any]:
    start = source.encode().index(text.encode())
    base: dict[str, Any] = {"start": start, "stop": start + len(text.encode()), "kind": text}
    base |= {"declaration": "t", "goals_before": before, "goals_after": []}
    base |= {"solved": [g["id"] for g in before]}
    return base | {"opened": [], "hypotheses": [], "theorems": []} | fields


def record(**fields: Any) -> str:
    base: dict[str, Any] = {"statement": "S", "steps": [], "cited": [], "theorems": []}
    return json.dumps(base | {"statement_constants": [], "constants": []} | fields)


def extract(tmp_path: Path, answer: str) -> ProofSteps:
    store, result = archived(tmp_path)
    return extract_steps(store, result, runner=lambda *_: answer)


def test_dependencies_follow_goals_and_hypotheses(tmp_path: Path) -> None:
    # The archived source is ``theorem t (n : Nat) : n + 0 = n := by simp``; its words stand in
    # for three consecutive tactics.
    source = outcome().source
    answer = record(
        steps=[
            step(source, "simp", [goal("g2", "n", "h")], hypotheses=["n", "h"]),
            step(source, "theorem", [goal("g0", "n")], opened=["g1"]),
            step(source, "Nat", [goal("g1", "n", "h")], opened=["g2"]),
        ]
    )
    first, second, third = extract(tmp_path, answer).steps
    assert [s.text for s in (first, second, third)] == ["theorem", "Nat", "simp"]
    assert (first.depends_on, first.proved_by) == ((), (1,))
    assert (second.depends_on, second.proved_by) == ((0,), (2,))
    # ``h`` comes from the first step although the second one opened the goal.
    assert {h.name: h.introduced_by for h in third.hypotheses} == {"n": None, "h": 0}
    assert third.depends_on == (0, 1)


def test_a_tactic_run_on_several_goals_is_one_step(tmp_path: Path) -> None:
    source = outcome().source
    answer = record(steps=[step(source, "simp", [goal("a")]), step(source, "simp", [goal("b")])])
    (only,) = extract(tmp_path, answer).steps
    assert [g.target for g in only.goals_before] == ["a", "b"]


def test_alternatives_taken_back_are_no_steps(tmp_path: Path) -> None:
    source = outcome().source
    answer = record(
        steps=[
            step(source, "theorem", [goal("a")], opened=["b"]),
            step(source, "Nat", [goal("b")]),
            step(source, "simp", [goal("a")]),
        ]
    )
    assert [s.text for s in extract(tmp_path, answer).steps] == ["simp"]


def test_untraced_inner_goal_belongs_to_the_step_around_it(tmp_path: Path) -> None:
    source = outcome().source
    answer = record(
        steps=[
            step(source, "by simp", [goal("a")], theorems=["outer", "inner"]),
            step(source, "simp", [goal("b", "x")], theorems=["inner"], hypotheses=["x"]),
        ],
        constants=[constant("outer", "theorem"), constant("inner", "theorem")],
    )
    outer, inner = extract(tmp_path, answer).steps
    assert (inner.parent, inner.opened_by, outer.proved_by) == (0, (0,), (1,))
    assert inner.hypotheses[0].introduced_by == 0
    assert [p.name for p in outer.premises] == ["outer"]


def test_cited_theorems_are_told_from_those_automation_found(tmp_path: Path) -> None:
    source = outcome().source
    answer = record(
        steps=[step(source, "by simp", [goal("a")], theorems=["auto", "named"])],
        cited=[{"position": source.index("simp"), "name": "named"}],
        theorems=["auto", "named"],
        constants=[
            constant("named", "theorem", uses=["Extra", "inst"]),
            constant("auto", "theorem", uses=["Hidden"]),
            constant("Extra", "definition", doc="An extra."),
            constant("inst", "definition", instance=True),
            constant("Hidden", "definition"),
            constant("Shape", "structure"),
            constant("Shape.mk", "constructor"),
            constant("OfNat.ofNat", "definition"),
        ],
        statement_constants=["Shape", "Shape.mk", "OfNat.ofNat"],
    )
    found = extract(tmp_path, answer)
    assert [(p.name, p.cited) for p in found.steps[0].premises] == [
        ("named", True),
        ("auto", False),
    ]
    assert [(c.name, c.object_class, c.in_statement) for c in found.concepts] == [
        ("Shape", ObjectClass.CONCEPT, True),
        ("Extra", ObjectClass.DEFINITION, False),
    ]


def test_proof_without_tactics_is_one_term_step(tmp_path: Path) -> None:
    answer = record(theorems=["lemma"], constants=[constant("lemma", "theorem")])
    (only,) = extract(tmp_path, answer).steps
    assert (only.tactic, only.text, only.line) == ("term", "by simp", 3)
    assert [p.name for p in only.premises] == ["lemma"]


def test_rejected_proof_has_no_accepted_steps(tmp_path: Path) -> None:
    store, result = archived(tmp_path)
    rejected = result.model_copy(update={"valid_steps": 0, "invalid_steps": 1})
    with pytest.raises(StepExtractionError, match="accepts no proof"):
        extract_steps(store, rejected, runner=lambda *_: pytest.fail("Lean must not run"))


def test_changed_source_is_not_read(tmp_path: Path) -> None:
    store, result = archived(tmp_path)
    assert result.proof_artifact is not None
    digest = result.proof_artifact.removeprefix("sha256:")
    (path,) = [
        p for p in tmp_path.rglob("*") if p.is_file() and digest in p.as_posix().replace("/", "")
    ]
    path.chmod(0o644)
    path.write_text("theorem t : True := trivial", encoding="utf-8")
    with pytest.raises(ArtifactIntegrityError):
        extract_steps(store, result, runner=lambda *_: pytest.fail("Lean must not run"))


def test_unreadable_record_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(StepExtractionError, match="unreadable step record"):
        extract(tmp_path, "{}")


def test_failed_lean_run_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    failed = SandboxResult(
        exit_code=1, stdout="boom", stderr="", timed_out=False, failure_class=None
    )
    monkeypatch.setattr(proof_steps, "run_sandboxed", lambda *_: failed)
    with pytest.raises(StepExtractionError, match="boom"):
        run_extraction("image", "source", ("Mathlib",), "t", DEFAULT_LIMITS)


def prove(tmp_path: Path, statement: str, proof: str) -> ProofSteps:
    assert IMAGE is not None
    target = confirmed(statement)
    checker = LeanChecker(IMAGE, targets={target.id: target}.get)
    request = VerifyRequest(
        statement_id=target.id,
        statement_hash=target.statement_hash,
        lean_code=target.lean_code,
        proof_code=proof,
    )
    ctx = RequestContext(trace_id=uuid4(), idempotency_key="steps", timeout_seconds=900)
    checked = asyncio.run(checker.check_outcome(request, ctx))
    store = FileSystemArtifactStore(tmp_path)
    return extract_steps(store, archive_check(store, checked, id=uuid4(), created_at=NOW))


@needs_lean
def test_odd_sum_proof_yields_steps_with_dependencies(tmp_path: Path) -> None:
    task = next(t for t in load_golden().tasks if t.id == "g08")
    found = prove(tmp_path, task.lean_statement, INDUCTION)
    assert found.statement_hash == task.statement_hash
    steps = found.steps
    assert [s.text.split()[0] for s in steps] == [
        "induction", "omega", "rcases", "simp", "rw", "omega", "omega", "ring"
    ]  # fmt: skip
    assert [s.opened_by for s in steps] == [(), (0,), (0,), (2,), (2,), (4,), (4,), (4,)]
    assert [s.proved_by for s in steps] == [(1, 2), (), (3, 4), (), (5, 6, 7), (), (), ()]
    assert [s.parent for s in steps] == [None, 0, 0, 0, 0, 4, 4, 0]
    assert all(d < s.index for s in steps for d in s.depends_on)
    # The induction hypothesis comes from the induction, the case ``0 < m`` from the case split.
    rewrite = {h.name: h.introduced_by for h in steps[4].hypotheses}
    assert (rewrite["ih"], rewrite["hm"]) == (0, 2)
    assert steps[4].depends_on == (0, 2)
    assert [p.name for p in steps[2].premises if p.cited] == ["Nat.eq_zero_or_pos"]
    (top,) = [p for p in steps[4].premises if p.cited]
    assert (top.name, top.kind) == ("Finset.sum_Icc_succ_top", "theorem")
    assert top.module is not None and top.module.startswith("Mathlib.")
    concepts = {c.name: c for c in found.concepts}
    assert concepts["Finset.sum"].in_statement and concepts["Finset.Icc"].in_statement
    assert concepts["Finset.sum"].object_class is ObjectClass.DEFINITION
    assert concepts["Nat"].object_class is ObjectClass.CONCEPT
    assert concepts["Finset.Icc"].doc


@needs_lean
def test_tried_alternatives_and_calc_are_read_from_lean(tmp_path: Path) -> None:
    proof = """by
  have h : a < b + 1 := by
    calc a \u2264 b := hab
      _ < b + 1 := by simp
  constructor <;> first | exact h | (constructor; exact hab; exact h) | exact \u27e8h, hab\u27e9"""
    statement = (
        "theorem t (a b : Nat) (hab : a \u2264 b) : (a < b + 1 \u2227 a \u2264 b) \u2227 a < b + 1"
    )
    found = prove(tmp_path, statement, proof)
    assert [s.text.split()[0] for s in found.steps] == [
        "have", "calc", "simp", "constructor", "exact", "exact"
    ]  # fmt: skip
    have, calc, simp, split, first, last = found.steps
    assert simp.opened_by == (calc.index,) and calc.opened_by == (have.index,)
    assert (first.text, last.text) == ("exact h", "exact \u27e8h, hab\u27e9")
    assert first.opened_by == last.opened_by == (split.index,)
    assert {h.name: h.introduced_by for h in first.hypotheses} == {"h": have.index}


@needs_lean
def test_term_proof_is_read_from_lean(tmp_path: Path) -> None:
    found = prove(tmp_path, "theorem t (n : Nat) : n + 0 = n", "Nat.add_zero n")
    assert [(s.tactic, s.text) for s in found.steps] == [("term", "Nat.add_zero n")]
    assert [(p.name, p.cited) for p in found.premises] == [("Nat.add_zero", True)]
