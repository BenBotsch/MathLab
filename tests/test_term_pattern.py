"""Subtree patterns with placeholders (F-10.18)."""

import pytest

from mathlab.core.fingerprint import parse_term
from mathlab.core.term_pattern import parse_pattern
from mathlab.storage.knowledge import index_statement

NAT = "\N{DOUBLE-STRUCK CAPITAL N}"
INT = "\N{DOUBLE-STRUCK CAPITAL Z}"
DVD = "\N{DIVIDES}"
NATS = f"∀ x : {NAT}, ∀ y : {NAT}, ∀ z : {NAT}, "
MATRICES = "∀ A : M, ∀ B : M, ∀ C : M, "
"""``M`` is no known commutative structure, so order and grouping count."""

FOUND = [
    # commutativity and associativity where the type allows them
    ("?a + ?b = ?b + ?a", NATS + "x + y = y + x"),
    ("?a + ?b = ?b + ?a", NATS + "x + y + z = z + y + x"),
    ("?a + ?b = ?b + ?a", MATRICES + "A + B = B + A"),
    ("?a * 2", NATS + "x * y * 2 = 0"),
    # a sum of bare numerals inside a longer sum is regrouped as well
    ("z + 2", f"∀ n : {NAT}, f (2 + 2 + z + n) = 0"),
    ("?a + ?a", NATS + "f (x + y + x + y) = 0"),
    ("Nat.Prime ?p ∧ ?p > 2", NATS + "Nat.Prime x ∧ Odd y ∧ x > 2 → True"),
    ("f (?a + ?b)", NATS + "f (x + y + z) = 0"),
    ("?a + f ?a", NATS + "x + y + f (y + x) = 0"),
    ("x + y", "f (x + y)"),
    (f"x + (y : {NAT})", f"f (x + z + (y : {NAT}))"),
    # a subtree anywhere in the statement
    ("?f (?n + 0)", f"∀ n : {NAT}, P (g (n + 0)) ∧ Q n"),
    (f"?a {DVD} ?a", NATS + f"x {DVD} x"),
    ("?x > 0 → f ?x", NATS + "x > 0 → f x"),
    ("n + 0", "f (n + 0)"),
    ("a + b", "a + b + c = d"),
    ("?a + ?b", MATRICES + "A + B + C = 0"),
    ("?a - ?a", f"∀ n : {NAT}, n - n = 0"),
    # binders match by position, not by name; an omitted type matches any
    (f"∀ k : {NAT}, ?p", f"∀ n : {NAT}, n = n"),
    ("∀ k, ?p", f"∀ n : {INT}, n = n"),
    (f"∀ k, k {DVD} k", f"∀ x : {NAT}, x {DVD} x"),
    ("∑ k ∈ ?s, ?f k", "∑ i ∈ t, g i = 0"),
    ("(∃ x, P ?a) ∧ (∃ y, Q ?a)", NATS + "(∃ u, P x) ∧ (∃ v, Q x)"),
]

NOT_FOUND = [
    ("?a + ?b = ?b + ?a", NATS + "x + y = y + y"),
    ("?a + ?b = ?b + ?a", NATS + "x * y = y * x"),
    ("?a + ?b = ?b + ?a", MATRICES + "A + B = A + B"),
    ("?a + ?b + ?c", NATS + "x + y = 0"),
    ("?a + f ?a", NATS + "x + y + f (x + z) = 0"),
    (f"?a {DVD} ?a", NATS + f"x {DVD} y"),
    ("?a - ?a", NATS + "x - y = 0"),
    ("f (?a + ?a)", NATS + "f (x + y + x) = 0"),
    ("?x > 0 → f ?x", NATS + "x > 0 → f y"),
    ("?a = 0 + ?a", NATS + "0 + x = x"),  # the sides of = are not swapped
    # a free name of the pattern is a constant, not a bound variable
    ("n + 0", f"∀ n : {NAT}, n + 0 = n"),
    ("f (x + y)", "f (x + y + z) = 0"),
    # no AC without a commutative type
    ("b + c", "a + b + c = d"),
    ("b + a", "a + b + c = d"),
    # an operand with a dependent type blocks reordering, also inside a mixed subterm
    (
        "(c : \N{DOUBLE-STRUCK CAPITAL R}) * ?a = 0",
        f"∀ (n : {NAT}) (A : Matrix (Fin n) (Fin n) R) (x : \N{DOUBLE-STRUCK CAPITAL R}), "
        "(A * x) * (c : \N{DOUBLE-STRUCK CAPITAL R}) = 0",
    ),
    # the binder's type and whole body have to match
    (f"∀ k : {NAT}, ?p", f"∀ n : {INT}, n = n"),
    ("∃ k, ?p", f"∀ n : {NAT}, n = n"),
    (f"∀ k, k {DVD} k", f"∀ x : {NAT}, x {DVD} x ∧ True"),
    (f"∀ k, k {DVD} k", NATS + f"x {DVD} x"),  # the innermost binder is z, not x
    ("∀ x, ?p", "∀ x ∈ s, x = x"),
    # equally placed variables of different binders are different
    ("(∃ x, P ?a) ∧ (∃ y, Q ?a)", "(∃ u, P u) ∧ (∃ v, Q v)"),
]


@pytest.mark.parametrize(("pattern", "statement"), FOUND)
def test_pattern_occurs_in_statement(pattern: str, statement: str) -> None:
    parsed = parse_pattern(pattern)
    assert parsed.occurs_in(parse_term(statement))
    # The search preselects by symbols, so a match must have all of them.
    assert parsed.symbols <= set(index_statement(statement).symbols)


@pytest.mark.parametrize(("pattern", "statement"), NOT_FOUND)
def test_pattern_does_not_occur_in_statement(pattern: str, statement: str) -> None:
    assert not parse_pattern(pattern).occurs_in(parse_term(statement))


def test_long_sum_without_a_match_is_decided() -> None:
    names = [f"x{i}" for i in range(14)]
    statement = f"∀ ({' '.join(names)} : {NAT}), {' + '.join(names)} = {' + '.join(names[:-1])}"
    assert not parse_pattern("?a + ?b = ?b + ?a").occurs_in(parse_term(statement))
    assert not parse_pattern("?a + ?b + ?c = 1").occurs_in(parse_term(statement))


def test_symbols_leave_out_placeholders_and_bound_names() -> None:
    assert parse_pattern("?a + ?b = ?b + ?a").symbols == {"+", "="}
    assert parse_pattern(f"∀ n : {NAT}, ?f n").symbols == {"∀", NAT}


@pytest.mark.parametrize(
    ("pattern", "message"),
    [
        ("theorem foo := by simp", "unsupported|unexpected"),
        ("∀ ?x, ?x = ?x", "bound variable"),
        ("? + 1", "without a name"),
    ],
)
def test_invalid_pattern_is_rejected(pattern: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_pattern(pattern)
