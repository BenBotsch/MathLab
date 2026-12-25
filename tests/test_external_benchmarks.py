"""External benchmarks miniF2F, ProofNet and PutnamBench (F-11.06)."""

# ruff: noqa: RUF001

import asyncio
import hashlib
import json
import os
import re
from collections.abc import Mapping
from pathlib import Path

import pytest
from pydantic import ValidationError

from mathlab.benchmarks import external_benchmarks as eb
from mathlab.core.contracts import EngineTimeoutError, RequestContext, VerifyRequest, VerifyResponse
from mathlab.engines.lean_check import TOOLCHAIN
from mathlab.engines.lean_repl import LeanReplEngine

ROOT = Path(__file__).resolve().parents[1]
IMAGE = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")
NAMES = sorted(eb.SOURCES)
SIZES = {"minif2f": 500, "proofnet": 367, "putnambench": 672}
COMPATIBLE = {"minif2f": 497, "proofnet": 366, "putnambench": 652}

MINIF2F = """import MiniF2F.ProblemImports

open scoped Nat
open scoped Real

/-- What is $1+1$? -/
theorem first (x : ℕ) -- a comment
    (h : x = 1) : x + 1 = answer(2) := by
  sorry

-- TODO
/-- Second text. -/
theorem second : let a := 2; 194 % 11 = 7 ∧ a = a := by sorry

/-- Third text. -/
open scoped Polynomial in
theorem third.variants.Polynomial (f : ℂ[X]) (g : ℕ := 3) : f = f := rfl
"""

PUTNAM = """import Mathlib

open Nat

noncomputable abbrev putnam_1999_a1_solution : ℕ × ℕ := sorry
-- (4, 2)
/--
Find the pair.
-/
theorem putnam_1999_a1
(n : ℕ) : let (a, _) := putnam_1999_a1_solution; a = n :=
sorry
"""


def proofnet_row(**changes: str) -> str:
    row = {
        "name": "Book_exercise_1",
        "textbook": "Book",
        "header": "import Mathlib\n\nopen Real",
        "helper": "def two : ℕ := 2\n\n/-- step -/\nprivate lemma aux : two = 2 := rfl",
        "informal_stmt": "Show it.",
        "formal_stmt": "set_option maxRecDepth 2048 in\ntheorem Book_exercise_1 :\n"
        "  -- note\n  two = 2 := by\n  exact aux",
        "informal_proof": "Trivial.",
        "formal_proof": "secret",
    }
    return json.dumps(row | changes)


def test_minif2f_parser_keeps_statements_only() -> None:
    first, second, third = eb.parse_minif2f({"MiniF2F/Valid.lean": MINIF2F})
    assert first.lean_statement == "theorem first (x : ℕ)\n    (h : x = 1) : x + 1 = (2)"
    assert first.answer_form is eb.AnswerForm.IN_STATEMENT
    assert first.natural_statement == "What is $1+1$?"
    assert first.subset == "valid"
    assert second.lean_statement == "theorem second : let a := 2; 194 % 11 = 7 ∧ a = a"
    assert second.answer_form is eb.AnswerForm.UNMARKED
    assert second.context == "open scoped Nat\nopen scoped Real"
    assert third.id == "third.variants.Polynomial"
    assert third.lean_statement.endswith("(g : ℕ := 3) : f = f")
    assert third.context.endswith("open scoped Polynomial in")


def test_proofnet_parser_drops_proofs_and_helper_lemmas() -> None:
    (task,) = eb.parse_proofnet({"data.jsonl": proofnet_row()})
    assert task.context == "open Real\n\ndef two : ℕ := 2\n\nset_option maxRecDepth 2048 in"
    assert task.lean_statement == "theorem Book_exercise_1 :\n\n  two = 2"


def test_putnambench_parser_seals_the_answer() -> None:
    (task,) = eb.parse_putnambench({"lean4/src/putnam_1999_a1.lean": PUTNAM})
    assert task.answers == ("(4, 2)",)
    assert task.answer_form is eb.AnswerForm.SEALED
    assert task.subset == "1999"
    assert task.context == (
        "open Nat\n\nnoncomputable abbrev putnam_1999_a1_solution : ℕ × ℕ := sorry"
    )
    assert task.lean_statement.endswith("a = n")
    assert task.natural_statement == "Find the pair."


def test_putnambench_parser_rejects_an_open_definition_without_answer() -> None:
    with pytest.raises(eb.BenchmarkImportError, match="0 answers"):
        eb.parse_putnambench({"src/putnam_1999_a1.lean": PUTNAM.replace("-- (4, 2)\n", "")})


def test_a_checkout_of_another_commit_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "MiniF2F").mkdir()
    (tmp_path / "MiniF2F" / "Test.lean").write_text(MINIF2F, encoding="utf-8")
    with pytest.raises(eb.BenchmarkImportError, match="do not match commit"):
        eb.read_source("minif2f", tmp_path)


def test_write_keeps_answers_apart_and_never_replaces_a_version(tmp_path: Path) -> None:
    parsed = eb.parse_putnambench({"src/putnam_1999_a1.lean": PUTNAM})
    benchmark = eb.build("putnambench", parsed, {"putnam_1999_a1": eb.CheckResult()})
    eb.write(benchmark, parsed, tmp_path)
    assert eb.load_external("putnambench", root=tmp_path) == benchmark
    assert eb.load_answers("putnambench", root=tmp_path) == {"putnam_1999_a1": ("(4, 2)",)}
    assert "(4, 2)" not in eb.tasks_path("putnambench", root=tmp_path).read_text(encoding="utf-8")
    with pytest.raises(FileExistsError):
        eb.write(benchmark, parsed, tmp_path)


@pytest.mark.parametrize(
    "changes",
    [
        {"lean_statement": "theorem other : True"},
        {"lean_statement": "theorem putnam_1999_a1 : True := by sorry"},
        {"answer_form": "UNMARKED"},
        {"compatibility": "INCOMPATIBLE"},
        {"incompatibility_reason": "unknown identifier"},
        {
            "compatibility": "INCOMPATIBLE",
            "incompatibility_reason": "unknown identifier",
            "auto_implicit": True,
        },
        {"context": "lemma aux : True := trivial"},
    ],
)
def test_inconsistent_tasks_are_rejected(changes: Mapping[str, object]) -> None:
    parsed = eb.parse_putnambench({"src/putnam_1999_a1.lean": PUTNAM})
    task = eb.build("putnambench", parsed, {"putnam_1999_a1": eb.CheckResult()}).tasks[0]
    with pytest.raises(ValidationError):
        eb.ExternalTask.model_validate(task.model_dump() | dict(changes))


class FakeEngine:
    """Answers by source text; counts starts to show the restart after a timeout."""

    starts = 0

    async def start(self, ctx: RequestContext) -> None:
        FakeEngine.starts += 1

    async def verify(self, request: VerifyRequest, ctx: RequestContext) -> VerifyResponse:
        if "slow" in request.lean_code:
            raise EngineTimeoutError("too slow", trace_id=ctx.trace_id)
        strict = "autoImplicit false" in request.lean_code
        failed = "broken" in request.lean_code or (strict and "unbound" in request.lean_code)
        messages = ("error: unknown constant",) if failed else ()
        return VerifyResponse(
            checker="fake",
            checker_version="1",
            valid_steps=1,
            invalid_steps=len(messages),
            unresolved_goals=1,
            messages=messages,
        )

    def close(self) -> None:
        pass


def test_check_records_errors_timeouts_and_missing_goals() -> None:
    FakeEngine.starts = 0
    results = asyncio.run(
        eb.check_sources(
            [
                ("ok", "theorem ok : True"),
                ("broken", "theorem broken : True"),
                ("unbound", "theorem unbound : F = F"),
                ("slow", "theorem slow : True"),
                ("sealed", "abbrev s : ℕ := sorry\n\ntheorem sealed : True"),
            ],
            FakeEngine,  # type: ignore[arg-type]
            timeout_seconds=5,
        )
    )
    assert results == {
        "ok": eb.CheckResult(),
        "broken": eb.CheckResult(reason="unknown constant"),
        "unbound": eb.CheckResult(auto_implicit=True),
        "slow": eb.CheckResult(reason="no result within 5 s"),
        "sealed": eb.CheckResult(reason="1 open goals instead of 2"),
    }
    assert FakeEngine.starts == 2


@pytest.mark.parametrize("name", NAMES)
def test_imported_benchmark_is_complete_and_pinned(name: str) -> None:
    benchmark = eb.load_external(name)
    assert len(benchmark.tasks) == SIZES[name]
    assert benchmark.upstream == eb.SOURCES[name].upstream
    # A new toolchain needs a recheck and a new version.
    assert benchmark.toolchain == TOOLCHAIN
    without_text = sum(t.natural_statement_hash is None for t in benchmark.tasks)
    assert without_text == (45 if name == "minif2f" else 0)
    assert len(benchmark.compatible()) == COMPATIBLE[name]


@pytest.mark.parametrize("name", NAMES)
def test_imported_benchmark_has_no_proofs_texts_or_comments(name: str) -> None:
    for task in eb.load_external(name).tasks:
        assert not re.search(r"--|/-", task.source), task.id


def test_sealed_answers_belong_to_the_sealed_tasks() -> None:
    sealed = {t.id for t in eb.load_external("putnambench").tasks if t.answer_form == "SEALED"}
    assert set(eb.load_answers("putnambench")) == sealed
    assert len(sealed) == 346


@pytest.mark.parametrize("name", NAMES)
def test_licence_text_and_inventory_name_the_pinned_commit(name: str) -> None:
    upstream = eb.SOURCES[name].upstream
    licence = (ROOT / "benchmarks" / name / "LICENSE").read_text(encoding="utf-8")
    assert "Apache License" in licence
    inventory = (ROOT / "docs" / "licenses.md").read_text(encoding="utf-8")
    (row,) = [x for x in inventory.splitlines() if f"`benchmarks/{name}/v1/`" in x]
    assert f"`{upstream.commit[:8]}`" in row
    assert f"| {upstream.license} |" in row
    assert upstream.repository in row


@pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_recorded_compatibility_holds_for_a_sample() -> None:
    """The full recheck is ``python -m mathlab.benchmarks.external_benchmarks check``."""
    tasks: dict[str, eb.ExternalTask] = {}
    for name in NAMES:
        benchmark = eb.load_external(name)
        failed = [
            t
            for t in benchmark.tasks
            if t.incompatibility_reason and "no result" not in t.incompatibility_reason
        ]
        ranked = sorted(
            benchmark.compatible(), key=lambda t: hashlib.sha256(t.id.encode()).hexdigest()
        )
        tasks |= {t.id: t for t in (*ranked[:5], *failed[:2])}
    results = asyncio.run(
        eb.check_sources(
            [(t.id, t.source) for t in tasks.values()], lambda: LeanReplEngine(image=IMAGE or "")
        )
    )
    assert {i for i, r in results.items() if r.reason} == {
        i for i, t in tasks.items() if t.incompatibility_reason
    }
