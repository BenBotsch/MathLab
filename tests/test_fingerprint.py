"""AST normalization and fingerprints (F-03.07)."""

from uuid import uuid4

import pytest

from mathlab.core.canonical import load_canonical, parse_lean
from mathlab.core.fingerprint import (
    EquivalenceStatus,
    Term,
    TermKind,
    alpha_normalize,
    equivalence,
    fingerprint,
    normalize,
    parse_term,
)
from mathlab.golden import GOLDEN_M1

NAT = "\N{DOUBLE-STRUCK CAPITAL N}"
REAL = "\N{DOUBLE-STRUCK CAPITAL R}"
OR = "\N{LOGICAL OR}"
INT = "\N{DOUBLE-STRUCK CAPITAL Z}"


@pytest.mark.parametrize(
    ("left", "right"),
    [
        (f"∀ x : {NAT}, x + 0 = x", f"∀ y : {NAT}, y + 0 = y"),
        (f"∀ (a b : {REAL}), a ≤ b", f"∀ (u v : {REAL}), u ≤ v"),
        ("∃ p, n ≤ p ∧ Nat.Prime p", "∃ q, n ≤ q ∧ Nat.Prime q"),
        ("fun x => f x", "λ z, f z"),
        ("∑ k ∈ Finset.range n, k ^ 2 = m", "∑ j ∈ Finset.range n, j ^ 2 = m"),
    ],
)
def test_alpha_equivalent_statements_share_the_fingerprint(left: str, right: str) -> None:
    a, b = fingerprint(parse_term(left)), fingerprint(parse_term(right))
    assert a.structure == b.structure
    assert a.dependencies == b.dependencies
    result = equivalence(parse_term(left), parse_term(right))
    assert result.status is EquivalenceStatus.EQUIVALENT


def test_canonical_forms_are_alpha_equivalent_across_binder_names() -> None:
    left = parse_lean(f"theorem a (x : {REAL}) (hx : 0 ≤ x) : 0 ≤ x * x")
    right = parse_lean(f"theorem b (y : {REAL}) (h : 0 ≤ y) : 0 ≤ y * y")
    assert fingerprint(left).structure == fingerprint(right).structure


@pytest.mark.parametrize(
    ("left", "right", "rule"),
    [
        (f"∀ (a b : {REAL}), a + b = 0", f"∀ (a b : {REAL}), b + a = 0", "add_ac"),
        (f"∀ (a b c : {NAT}), (a * b) * c = 1", f"∀ (a b c : {NAT}), a * (c * b) = 1", "mul_ac"),
        ("P ∧ Q", "Q ∧ P", "and_ac"),
        (f"P {OR} (Q {OR} R)", f"(R {OR} P) {OR} Q", "or_ac"),
    ],
)
def test_ac_rules_apply_within_a_commutative_structure(left: str, right: str, rule: str) -> None:
    result = equivalence(parse_term(left), parse_term(right))
    assert result.status is EquivalenceStatus.EQUIVALENT
    assert rule in result.rules


@pytest.mark.parametrize(
    ("left", "right"),
    [
        # Not equivalent at all.
        (f"∀ (a b : {REAL}), a - b = 0", f"∀ (a b : {REAL}), b - a = 0"),
        (f"∀ x : {NAT}, x ≤ 1", f"∀ x : {NAT}, 1 ≤ x"),
        (f"∀ x : {NAT}, ∃ y : {NAT}, x < y", f"∃ y : {NAT}, ∀ x : {NAT}, x < y"),
        # Matrix multiplication is not commutative; without a known commutative type no rule.
        (f"∀ (A B : Matrix n n {INT}), A * B = 0", f"∀ (A B : Matrix n n {INT}), B * A = 0"),
        ("∀ a b, a + b = 0", "∀ a b, b + a = 0"),
        # Free names are not bound, so renaming them changes the statement.
        ("n ≤ m", "m ≤ n"),
    ],
)
def test_equivalence_needs_a_rule_or_a_proof(left: str, right: str) -> None:
    a, b = parse_term(left), parse_term(right)
    assert fingerprint(a).structure != fingerprint(b).structure
    assert equivalence(a, b).status is EquivalenceStatus.UNKNOWN
    proof = uuid4()
    proven = equivalence(a, b, verification_result_id=proof)
    assert proven.status is EquivalenceStatus.EQUIVALENT
    assert proven.verification_result_id == proof
    assert proven.rules == frozenset()


def test_dependency_fingerprint_follows_constants_and_context() -> None:
    prime = fingerprint(parse_term("∃ p, n ≤ p ∧ Nat.Prime p"))
    odd = fingerprint(parse_term("∃ p, n ≤ p ∧ Odd p"))
    assert prime.constants == ("Nat.Prime", "n")
    assert prime.dependencies != odd.dependencies
    with_context = fingerprint(parse_term("∃ p, n ≤ p ∧ Nat.Prime p"), context=("import Mathlib",))
    assert with_context.structure == prime.structure
    assert with_context.dependencies != prime.dependencies


def test_scope_of_a_canonical_form_changes_the_structure() -> None:
    content = parse_lean(f"theorem t (n : {NAT}) : n = n")
    scoped = content.model_copy(update={"scope": ("n ≥ 1",)})
    assert fingerprint(content).structure != fingerprint(scoped).structure


def test_term_is_a_stored_tree() -> None:
    term = parse_term(f"1 + (n : {REAL}) * x ≤ (1 + x) ^ n")
    assert term.kind is TermKind.OP and term.name == "≤"
    assert Term.model_validate_json(term.model_dump_json()) == term
    normal, rules = normalize(term)
    assert normal == normalize(Term.model_validate_json(term.model_dump_json()))[0]
    assert rules == frozenset()  # x has no known type, so no reordering
    # A big operator binds tighter than the relation, as in Lean.
    total = parse_term("∑ k ∈ Finset.range n, 2 ^ k = 2 ^ n - 1")
    assert total.kind is TermKind.OP and total.name == "="
    assert total.args[0].kind is TermKind.BIND and total.args[0].name == "∑∈"


def test_every_golden_statement_has_a_fingerprint() -> None:
    forms = load_canonical(GOLDEN_M1.parent.parent / "canonical" / "v1.json")
    structures = {fingerprint(content).structure for content in forms.values()}
    assert len(forms) >= 10
    assert len(structures) == len(forms)


@pytest.mark.parametrize("bad", ["", "a +", "(a", "∀ , a", "a b)", "∀ x > 0, x = x"])
def test_unsupported_syntax_is_rejected(bad: str) -> None:
    with pytest.raises(ValueError):
        parse_term(bad)


def test_alpha_normalize_ignores_binder_names_and_nothing_else() -> None:
    def key(text: str) -> str:
        return alpha_normalize(parse_term(text)).key()

    nat = "\N{DOUBLE-STRUCK CAPITAL N}"
    assert key(f"∀ a b : {nat}, a + b = b + a") == key(f"∀ (x : {nat}) (y : {nat}), x + y = y + x")
    swapped = f"∀ a b : {nat}, b + a = a + b"
    assert key(f"∀ a b : {nat}, a + b = b + a") != key(swapped)
    assert fingerprint(parse_term(swapped)).structure == (
        fingerprint(parse_term(f"∀ a b : {nat}, a + b = b + a")).structure
    )
