"""Automatic statement fidelity check and independent formalizations (F-03.11)."""

# ruff: noqa: RUF001  (Lean notation in statements)

import pytest

from mathlab.core.canonical import CanonicalContent, Hypothesis, Quantifier, Variable
from mathlab.core.fidelity import FidelityItem
from mathlab.problems.fidelity_check import FidelityStatus, check_fidelity, compare_formalizations

ORIGINAL = CanonicalContent(
    variables=(Variable(name="a", type="ℕ"), Variable(name="b", type="ℕ")),
    hypotheses=(Hypothesis(name="h", statement="0 < b"),),
    goal="a < a + b",
)


def test_equivalent_renaming_matches() -> None:
    check = check_fidelity(ORIGINAL, "theorem t (x y : ℕ) (hy : 0 < y) : x < x + y")
    assert check.status is FidelityStatus.MATCH
    assert check.findings == ()


@pytest.mark.parametrize(
    ("statement", "item", "detail"),
    [
        (
            "theorem t (a b : ℕ) (h : 0 < b) (h2 : 0 < a) : a < a + b",
            FidelityItem.HYPOTHESES,
            "added hypothesis (h2 : 0 < a)",
        ),
        ("theorem t (a b : ℕ) : a < a + b", FidelityItem.HYPOTHESES, "(h : 0 < b) is missing"),
        ("theorem t (a b : ℕ) (h : 0 < b) : a ≤ a + b", FidelityItem.GOAL, "uses ≤"),
        (
            "theorem t (a : ℕ) (b : ℤ) (h : 0 < b) : a < a + b",
            FidelityItem.VARIABLES_AND_TYPES,
            "b has type ℤ",
        ),
    ],
)
def test_weakened_or_changed_formalization_is_a_semantic_mismatch(
    statement: str, item: FidelityItem, detail: str
) -> None:
    check = check_fidelity(ORIGINAL, statement)
    assert check.status is FidelityStatus.SEMANTIC_MISMATCH
    assert check.status.value == "SEMANTIC_MISMATCH"
    assert [f.item for f in check.findings] == [item]
    assert detail in check.findings[0].detail


def test_changed_quantifier_is_a_mismatch() -> None:
    original = CanonicalContent(
        variables=(Variable(name="n", type="ℕ", quantifier=Quantifier.EXISTENTIAL),),
        goal="n = 0",
    )
    check = check_fidelity(original, "theorem t : ∀ n : ℕ, n = 0")
    assert check.status is FidelityStatus.SEMANTIC_MISMATCH
    assert check.findings[0].item is FidelityItem.QUANTIFIERS


def test_unexplained_difference_and_unparsable_statement_are_unknown() -> None:
    assert check_fidelity(ORIGINAL, "theorem t (a b : ℕ) (h : 0 < b) : b < a + b").status is (
        FidelityStatus.UNKNOWN
    )
    unparsable = check_fidelity(ORIGINAL, "lemma x : True")
    assert unparsable.status is FidelityStatus.UNKNOWN
    assert "not comparable" in unparsable.findings[0].detail


def test_diverging_independent_formalizations_go_to_review() -> None:
    first = "theorem t (a b : ℕ) (h : 0 < b) : a < a + b"
    second = "theorem u (a b : ℕ) (h : 0 < b) (h2 : 0 < a) : a < a + b"
    comparison = compare_formalizations(ORIGINAL, first, second)
    assert not comparison.agree
    assert comparison.first.status is FidelityStatus.MATCH
    review = comparison.for_review
    assert "independent formalizations differ" in review[0]
    assert first in review[0] and second in review[0]
    assert any("HYPOTHESES" in line and "h2" in line for line in review[1:])


def test_agreeing_formalizations_need_no_extra_review() -> None:
    comparison = compare_formalizations(
        ORIGINAL,
        "theorem t (a b : ℕ) (h : 0 < b) : a < a + b",
        "theorem u (p q : ℕ) (hq : 0 < q) : p < p + q",
    )
    assert comparison.agree
    assert comparison.for_review == ()
