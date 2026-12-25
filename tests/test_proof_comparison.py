"""Evaluation engine for proof comparisons (F-11.14).

The Lean test needs the Lean image (``MATHLAB_TEST_LEAN_IMAGE``).
"""

import os
from pathlib import Path

import pytest

from mathlab.agents.strategy_agents import ALGEBRA_METHOD, CONTRADICTION_METHOD, INDUCTION_METHOD
from mathlab.benchmarks.proof_comparison import (
    LENGTH_IS_NOT_TRUTH,
    ProofComparison,
    compare,
    main,
    markdown,
)
from test_alternative_proofs import ALGEBRAIC, BASE, STEP, route, search
from test_tactic_generator import NOW

IMAGE = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")


def odd_sum() -> ProofComparison:
    return compare(search(g08=ALGEBRAIC, g08_base=BASE, g08_step=STEP), NOW)


def test_odd_sum_routes_are_profiled_per_dimension() -> None:
    comparison = odd_sum()
    profiles = {p.method: p for p in comparison.profiles}
    assert set(profiles) == {ALGEBRA_METHOD, INDUCTION_METHOD}
    algebra, induction = profiles[ALGEBRA_METHOD], profiles[INDUCTION_METHOD]
    assert algebra.correctness.verified and induction.correctness.verified
    assert (algebra.length.parts, induction.length.parts) == (1, 2)
    assert induction.length.tactics == len(induction.structure)
    # The induction verifies two standalone lemmas; the algebraic proof none.
    assert induction.reusability.verified_lemmas == 2
    assert algebra.reusability.verified_lemmas == 0
    assert induction.cost.checks >= 1 and algebra.cost.checks >= 1
    assert comparison.unproved == (CONTRADICTION_METHOD,)
    assert comparison.rankings["reusability.verified_lemmas"][0] == INDUCTION_METHOD


def test_there_is_no_total_score_and_length_never_decides_truth() -> None:
    comparison = odd_sum()
    fields = set(type(comparison).model_fields)
    assert not fields & {"score", "total", "overall", "winner", "best"}
    assert "overall" not in comparison.rankings
    assert comparison.note == LENGTH_IS_NOT_TRUTH
    # Only verified routes appear: an unverified shorter script is not compared at all.
    assert all(p.correctness.verified for p in comparison.profiles)
    assert CONTRADICTION_METHOD not in {p.method for p in comparison.profiles}


def test_a_report_without_routes_compares_nothing() -> None:
    comparison = compare(search(g08_base=BASE), NOW)
    assert comparison.profiles == ()
    assert all(r == () for r in comparison.rankings.values())


def test_a_route_without_metrics_still_gets_a_profile() -> None:
    report = search(g08=ALGEBRAIC)
    bare = report.model_copy(update={"routes": (route(ALGEBRA_METHOD, "by\n  ring"),)})
    (only,) = compare(bare, NOW).profiles
    assert only.cost.checks == 0 and only.cost.time_to_result_seconds is None
    assert only.length.characters == len("byring")


def test_comparison_round_trips_and_renders() -> None:
    comparison = odd_sum()
    assert ProofComparison.model_validate_json(comparison.model_dump_json()) == comparison
    text = markdown(comparison, "g08", "Lean")
    assert "# Beweisvergleich g08" in text and "keine Gesamtnote" in text
    assert LENGTH_IS_NOT_TRUTH in text


@pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_main_compares_the_lean_verified_odd_sum_proofs(tmp_path: Path) -> None:
    assert IMAGE is not None
    out = tmp_path / "out"
    assert main(["--image", IMAGE, "--artifacts", str(tmp_path / "a"), "--output", str(out)]) == 0
    comparison = ProofComparison.model_validate_json((out / "g08.json").read_text("utf-8"))
    assert {p.method for p in comparison.profiles} == {ALGEBRA_METHOD, INDUCTION_METHOD}
    assert (out / "README.md").exists()
