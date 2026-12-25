"""Auxiliary lemmas from model replies and their checker targets (F-08.14)."""

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from mathlab.agents.tactic_generator import extract_proof
from mathlab.benchmarks.golden_suite import confirm_task
from mathlab.core.contracts import EngineFailureError, FailureCode, RequestContext, VerifyRequest
from mathlab.engines.lean_check import TOOLCHAIN, LeanChecker
from mathlab.problems.golden import load_golden
from mathlab.proofs.lemmas import REVIEWER, LemmaTargets, split_lemmas

NOW = datetime(2026, 12, 3, tzinfo=UTC)
HELPER = "theorem odd_add_odd (a b : Nat) (ha : Odd a) (hb : Odd b) : Even (a + b)"
REPLY = f"""{HELPER} := by
  exact Odd.add_odd ha hb

lemma two_pos : 0 < 2 := by norm_num
by
  simp
"""


def test_lemma_blocks_are_split_off_and_the_main_proof_remains() -> None:
    lemmas, rest = split_lemmas(REPLY)
    assert [(lemma.name, lemma.lean_statement) for lemma in lemmas] == [
        ("odd_add_odd", HELPER),
        ("two_pos", "theorem two_pos : 0 < 2"),  # ``lemma`` is checked as ``theorem``
    ]
    assert lemmas[0].proof == "by\n  exact Odd.add_odd ha hb"
    assert lemmas[1].proof == "by norm_num"
    assert extract_proof(rest) == "by\n  simp"


@pytest.mark.parametrize(
    "reply",
    [
        "by simp",
        "```lean\nby\n  omega\n```",
        "theorem broken : True",  # no ``:=``: not a lemma
        "Here is the proof, by induction:\nby\n  simp",
    ],
)
def test_replies_without_lemma_blocks_are_unchanged(reply: str) -> None:
    lemmas, rest = split_lemmas(reply)
    assert lemmas == ()
    assert rest == reply


def test_lemma_in_a_code_fence_is_split_off() -> None:
    lemmas, rest = split_lemmas(f"```lean\n{HELPER} := by simp\n```\n```lean\nby omega\n```")
    assert [lemma.proof for lemma in lemmas] == ["by simp"]
    assert extract_proof(rest) == "by omega"


def test_lemma_target_is_confirmed_by_the_system_and_stable() -> None:
    targets = LemmaTargets(TOOLCHAIN)
    first = targets.confirm(HELPER, ("Mathlib",), NOW)
    assert targets.confirm(HELPER, ("Mathlib",), NOW) == first
    assert targets.get(first.id) == first
    assert first.lean_code == HELPER and first.imports == ("Mathlib",)
    assert first.toolchain == TOOLCHAIN
    other = targets.confirm("theorem two_pos : 0 < 2", ("Mathlib",), NOW)
    assert other.id != first.id
    assert REVIEWER == "lemma-obligation"


def test_lemma_target_and_run_target_never_verify_each_other() -> None:
    """The goal match rejects before Lean runs, so no Docker is needed."""
    lemmas = LemmaTargets(TOOLCHAIN)
    lemma = lemmas.confirm(HELPER, ("Mathlib",), NOW)
    main = confirm_task(load_golden().tasks[0], NOW)
    main_checker = LeanChecker("unused", targets={main.id: main}.get)
    lemma_checker = LeanChecker("unused", targets=lemmas.get)
    ctx = RequestContext(trace_id=uuid4(), idempotency_key="k", timeout_seconds=5)

    for checker, target in ((main_checker, lemma), (lemma_checker, main)):
        request = VerifyRequest(
            statement_id=target.id,
            statement_hash=target.statement_hash,
            lean_code=target.lean_code,
            proof_code="by simp",
        )
        with pytest.raises(EngineFailureError) as error:
            asyncio.run(checker.check_outcome(request, ctx))
        assert error.value.failure_code is FailureCode.SEMANTIC_MISMATCH
