"""AST normalization and fingerprints (F-03.07)."""

from uuid import uuid4

import pytest

from mathlab.core.canonical import (
    CanonicalContent,
    Quantifier,
    Variable,
    load_canonical,
    parse_lean,
)
from mathlab.core.fingerprint import (
    MAX_TERM_DEPTH,
    EquivalenceStatus,
    Term,
    TermKind,
    alpha_normalize,
    equivalence,
    fingerprint,
    normalize,
    parse_term,
    statement_term,
)
from mathlab.core.term_pattern import parse_pattern
from mathlab.problems.golden import GOLDEN_M1
from mathlab.semantic import normal_text
from mathlab.storage.knowledge import index_statement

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


DEEP_SHAPES = {
    "left chain": lambda depth: "a" + " + a" * (depth - 1),
    "right chain": lambda depth: "a" + " → a" * (depth - 1),
    "negations": lambda depth: "¬" * (depth - 1) + "a",
    "binders": lambda depth: f"∀ x : {NAT}, " * (depth - 2) + "x = x",
}


def _below(frames: int, text: str) -> None:
    """Every recursive step on ``text``, with ``frames`` further frames on the stack."""
    if frames:
        _below(frames - 1, text)
        return
    term = parse_term(text)
    fingerprint(term)
    alpha_normalize(term).key()
    index_statement(text)
    normal_text(text)
    parse_pattern("a + ?x").occurs_in(term)


@pytest.mark.parametrize("shape", DEEP_SHAPES)
def test_statement_at_the_depth_limit_passes_every_step_deep_in_the_stack(shape: str) -> None:
    _below(300, DEEP_SHAPES[shape](MAX_TERM_DEPTH))


@pytest.mark.parametrize("shape", DEEP_SHAPES)
@pytest.mark.parametrize("depth", [MAX_TERM_DEPTH + 1, 3000])
def test_statement_beyond_the_depth_limit_is_unreadable(shape: str, depth: int) -> None:
    for step in (parse_term, index_statement, normal_text):
        with pytest.raises(ValueError, match="nested too deeply"):
            step(DEEP_SHAPES[shape](depth))


def test_parentheses_beyond_the_parser_are_unreadable() -> None:
    with pytest.raises(ValueError, match="nested too deeply"):
        parse_term("(" * 3000 + "a" + ")" * 3000)


@pytest.mark.parametrize(
    "content",
    [
        CanonicalContent(goal="a" + " + a" * 3000),
        CanonicalContent(goal="¬" * 3000 + "a"),
        CanonicalContent(
            variables=tuple(
                Variable(name=f"x{i}", type=NAT, quantifier=Quantifier.UNIVERSAL)
                for i in range(MAX_TERM_DEPTH)
            ),
            goal="x0 = x0",
        ),
    ],
    ids=["long goal", "negations", "many variables"],
)
def test_canonical_form_beyond_the_depth_limit_is_unreadable(content: CanonicalContent) -> None:
    for step in (statement_term, fingerprint):
        with pytest.raises(ValueError, match="nested too deeply"):
            step(content)


@pytest.mark.parametrize(
    ("grouped", "nested"),
    [
        (f"∀ (n : {NAT}) (h : 0 < n), P n", f"∀ (n : {NAT}), ∀ (h : 0 < n), P n"),
        (f"∀ (n : {NAT}) (a b : Fin n), a = b", f"∀ (n : {NAT}), ∀ (a b : Fin n), a = b"),
        (f"∃ (n : {NAT}) (h : 0 < n), P n h", f"∃ (n : {NAT}), ∃ (h : 0 < n), P n h"),
    ],
)
def test_later_binder_groups_see_earlier_names(grouped: str, nested: str) -> None:
    assert fingerprint(parse_term(grouped)) == fingerprint(parse_term(nested))
    assert "n" not in fingerprint(parse_term(grouped)).constants


def test_a_type_bound_by_an_earlier_group_is_not_a_free_constant() -> None:
    bound = fingerprint(parse_term(f"∀ (n : {NAT}) (h : 0 < n), True"))
    free = fingerprint(parse_term(f"∀ (m : {NAT}) (h : 0 < n), True"))
    assert bound.structure != free.structure


def test_binder_type_using_a_name_of_its_own_group_is_rejected() -> None:
    with pytest.raises(ValueError, match="own group"):
        parse_term(f"∀ (n : {NAT}), ∀ (n m : Fin n), m = m")


@pytest.mark.parametrize("op", ["+", "*"])
def test_chains_with_numerals_ignore_grouping_and_order(op: str) -> None:
    chains = [
        "2 . 2 . 1 . z",
        "z . 1 . 2 . 2",
        "2 . (1 . (z . 2))",
        "(2 . 2) . (1 . z)",
        "((2 . 1) . 2) . z",
    ]
    prints = {
        fingerprint(parse_term(f"∀ (z : {REAL}), {chain.replace('.', op)} = z")).structure
        for chain in chains
    }
    assert len(prints) == 1


@pytest.mark.parametrize(
    "template",
    [
        f"∀ (n : {NAT}) (A B : Matrix (Fin n) (Fin n) {REAL}) (k : {NAT}), {{}} = 0",
        f"∀ (n : {NAT}), ∀ (A : Matrix (Fin n) (Fin n) {REAL}), "
        f"∀ (B : Matrix (Fin n) (Fin n) {REAL}), ∀ (k : {NAT}), {{}} = 0",
    ],
)
def test_operands_of_a_dependent_type_are_not_reordered(template: str) -> None:
    left, right = (parse_term(template.format(p)) for p in ("A * B * k", "B * A * k"))
    assert fingerprint(left).structure != fingerprint(right).structure


def test_binder_type_may_bind_a_name_of_its_group_itself() -> None:
    parse_term("∀ a b : (∀ a, a = a), a = b")


@pytest.mark.parametrize(
    "template",
    [
        f"∀ (k : {NAT}), {{}} = 0",
        f"∀ (k : {NAT}), ∀ A B, {{}} = 0",
        f"∀ (k : {NAT}), ∀ A ∈ s, ∀ B ∈ s, {{}} = 0",
    ],
)
@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("A * B * k", "B * A * k"),
        ("A + B + k", "B + A + k"),
        ("f A * f B * k", "f B * f A * k"),
        ("(A * k) * (B * k) * k", "(B * k) * (A * k) * k"),
        ("(A - 1) * (B - 1) * k", "(B - 1) * (A - 1) * k"),
        ("2 ^ A * 2 ^ B * k", "2 ^ B * 2 ^ A * k"),
    ],
)
def test_operands_of_unknown_type_keep_their_order(template: str, left: str, right: str) -> None:
    a, b = (fingerprint(parse_term(template.format(p))) for p in (left, right))
    assert a.structure != b.structure


def test_operands_of_evident_type_are_still_reordered() -> None:
    template = f"∀ (x y : {REAL}), {{}} = 0"
    left = parse_term(template.format("x ^ 2 * y + 2 * 3 + (x - 1) / 2"))
    right = parse_term(template.format("(x - 1) / 2 + y * x ^ 2 + 2 * 3"))
    assert fingerprint(left).structure == fingerprint(right).structure
