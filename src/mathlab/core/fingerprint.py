"""Normalized expression trees and fingerprints of statements (ARCH §11.4; F-03.07).

``parse_term`` turns a statement in the Lean subset of the golden list into a ``Term`` tree, so
statements are compared as trees and not as strings. ``normalize`` makes the tree canonical:

* Bound variables become de Bruijn indices, so alpha-equivalent statements get the same tree
  (``∀ x, x = x`` and ``∀ y, y = y``).
* Conjunction and disjunction are flattened and sorted (rules ``and_ac``, ``or_ac``), valid for any
  proposition.
* ``+`` and ``*`` are flattened and sorted (rules ``add_ac``, ``mul_ac``) only when every operand
  is a numeral or has the same evident type, and that type is a known commutative structure
  (``COMMUTATIVE_TYPES``). Otherwise the order stays as written, e.g. for matrices, a type Lean
  infers, a free name or a function application.

No other rewriting happens, in particular no symbolic simplification; ``a - b`` and ``b - a``
stay different. ``fingerprint`` hashes the normalized tree (structure fingerprint) and the sorted
constants it uses together with the context (dependency fingerprint).

``equivalence`` claims equivalence only on a basis: the same structure fingerprint, justified by
alpha-renaming and the listed rules, or a verification result that proves it. Different
fingerprints without a proof give ``UNKNOWN``, never "not equivalent".

The parser covers binders (``∀``, ``∃``, ``fun``, ``λ``, ``∑``, ``∏``, also over a set as in
``∑ k ∈ s,``), the logical, relational and arithmetic
operators, application, type ascription ``(e : T)`` and numerals. It is not a Lean parser; any
other syntax raises ``ValueError``. So does a statement whose tree is deeper than
``MAX_TERM_DEPTH`` (F-10.32): every step on a tree is recursive.
"""

import hashlib
import json
import re
from collections.abc import Iterator, Sequence
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mathlab.core.canonical import CanonicalContent, Quantifier

FINGERPRINT_SCHEME_VERSION = 1
"""Part of every hash. Raising it changes all fingerprints, also those recorded in events."""

NORMALIZATION_REVISION = 3
"""Raised when the tree of some statements changes; stored indexes of older ones are recomputed
from their statement text. Other statements keep their fingerprints (F-03.16, F-03.18)."""

MAX_TERM_DEPTH = 200
"""Deepest tree of a statement. A chain of ``∀`` exhausts Python's recursion limit of 1000 at
about 330 levels, at 230 with 300 frames already on the stack; the rest is room for the caller."""

_TOO_DEEP = "statement nested too deeply"

_OR = "\N{LOGICAL OR}"
_DVD = "\N{DIVIDES}"

COMMUTATIVE_TYPES = frozenset(
    {
        "\N{DOUBLE-STRUCK CAPITAL N}",
        "\N{DOUBLE-STRUCK CAPITAL Z}",
        "\N{DOUBLE-STRUCK CAPITAL Q}",
        "\N{DOUBLE-STRUCK CAPITAL R}",
        "\N{DOUBLE-STRUCK CAPITAL C}",
        "Nat",
        "Int",
        "Rat",
        "Real",
        "Complex",
    }
)
"""Types whose ``+`` and ``*`` are commutative and associative."""

_PROP_AC = {"∧": "and_ac", _OR: "or_ac"}
_TYPED_AC = {"+": "add_ac", "*": "mul_ac"}
_ARITHMETIC = {*_TYPED_AC, "-", "/", "%", "^", "neg"}
_RELATIONS = {"=", "≠", "<", "≤", ">", "≥", _DVD, "∈", "∉"}


class TermKind(StrEnum):
    CONST = "CONST"
    """A free name: a constant, a definition or an unbound variable."""
    VAR = "VAR"
    """A bound variable; ``name`` is its binder name, after ``normalize`` its de Bruijn index."""
    NUM = "NUM"
    OP = "OP"
    """An operator; ``name`` is the symbol, ``args`` the operands (more than two after AC)."""
    APP = "APP"
    """Application of ``args[0]`` to ``args[1:]``."""
    BIND = "BIND"
    """A binder ``∀``/``∃``/``fun``; ``binder`` names the variable, ``args`` are type and body."""
    ASCRIBE = "ASCRIBE"
    """Type ascription; ``args`` are expression and type."""
    HOLE = "HOLE"
    """A type Lean infers."""


class Term(BaseModel):
    """An immutable expression tree that can be stored as JSON."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: TermKind
    name: str = ""
    args: tuple["Term", ...] = ()
    binder: str = ""

    def key(self) -> str:
        """Compact serialization of the tree without binder names; equal trees, equal keys."""
        return json.dumps(_key(self), ensure_ascii=False, separators=(",", ":"))


def _key(term: Term) -> Any:
    return [term.kind.value, term.name, [_key(a) for a in term.args]]


HOLE = Term(kind=TermKind.HOLE)

_DEPENDENT = Term(kind=TermKind.HOLE, name="dependent")
"""Lenient typing only: the type of a variable whose type mentions a bound variable, e.g.
``Matrix (Fin n) (Fin n) R``. It is never known to commute and blocks reordering for search."""

# --- parser -------------------------------------------------------------------------------

_TOKEN = re.compile(
    rf"\s*(?:(?P<num>\d+(?:\.\d+)?)|(?P<op>=>|↔|→|∧|{_OR}|¬|≠|≤|≥|{_DVD}|∈|∉|[-=<>+*/^%(),:])"
    rf"|(?P<name>[^\s()=<>+\-*/^%,:↔→∧{_OR}¬≠≤≥{_DVD}∈∉]+))"
)
_INFIX: dict[str, tuple[int, bool]] = {
    "↔": (20, False),
    "→": (25, True),
    _OR: (30, True),
    "∧": (35, True),
    **{r: (50, False) for r in _RELATIONS},
    "+": (65, False),
    "-": (65, False),
    "*": (70, False),
    "/": (70, False),
    "%": (70, False),
    "^": (75, True),
}
"""Operator to (binding power, right associative), after Lean's precedence."""
_BINDERS = {"∀": "∀", "∃": "∃", "fun": "fun", "λ": "fun", "∑": "∑", "∏": "∏"}
_BIG_OPERATORS = {"∑", "∏"}
"""Their body binds tighter than ``+``: ``∑ k ∈ s, f k = t`` is ``(∑ k ∈ s, f k) = t``."""
_MEMBER = "∈"
"""Suffix of a binder over the elements of a set, e.g. ``∀ x ∈ s,`` or ``∑ k ∈ s,``."""


def _tokens(text: str) -> list[str]:
    tokens: list[str] = []
    pos = 0
    while pos < len(text):
        if text[pos:].strip() == "":
            break
        match = _TOKEN.match(text, pos)
        if match is None or match.end() == pos:
            raise ValueError(f"unsupported syntax at {text[pos : pos + 20]!r}")
        tokens.append(match.group(match.lastgroup or ""))
        pos = match.end()
    return tokens


class _Parser:
    def __init__(self, text: str) -> None:
        self._tokens = _tokens(text)
        self._pos = 0

    def parse(self) -> Term:
        term = self._expr(0, ())
        if self._peek() is not None:
            raise ValueError(f"unexpected {self._peek()!r}")
        return term

    def _peek(self) -> str | None:
        return self._tokens[self._pos] if self._pos < len(self._tokens) else None

    def _next(self) -> str:
        token = self._peek()
        if token is None:
            raise ValueError("unexpected end of statement")
        self._pos += 1
        return token

    def _expect(self, token: str) -> None:
        if self._next() != token:
            raise ValueError(f"expected {token!r}")

    def _expr(self, power: int, scope: tuple[str, ...]) -> Term:
        left = self._prefix(scope)
        while (token := self._peek()) in _INFIX:
            strength, right_assoc = _INFIX[token]
            if strength < power or (strength == power and not right_assoc):
                break
            self._next()
            right = self._expr(strength if right_assoc else strength + 1, scope)
            left = Term(kind=TermKind.OP, name=token, args=(left, right))
        return left

    def _prefix(self, scope: tuple[str, ...]) -> Term:
        token = self._peek()
        if token in _BINDERS:
            return self._binder(scope)
        if token == "¬":
            self._next()
            return Term(kind=TermKind.OP, name="¬", args=(self._expr(40, scope),))
        if token == "-":
            self._next()
            return Term(kind=TermKind.OP, name="neg", args=(self._expr(75, scope),))
        head = self._atom(scope)
        args: list[Term] = []
        while self._starts_atom():
            args.append(self._atom(scope))
        return Term(kind=TermKind.APP, args=(head, *args)) if args else head

    def _starts_atom(self) -> bool:
        token = self._peek()
        return token is not None and (
            token == "("
            or (
                token not in _INFIX
                and token not in _BINDERS
                and token not in {")", ",", ":", "=>", "¬"}
            )
        )

    def _atom(self, scope: tuple[str, ...]) -> Term:
        token = self._next()
        if token == "(":
            inner = self._expr(0, scope)
            if self._peek() == ":":
                self._next()
                inner = Term(kind=TermKind.ASCRIBE, args=(inner, self._expr(0, scope)))
            self._expect(")")
            return inner
        if token[0].isdigit():
            return Term(kind=TermKind.NUM, name=token)
        if token in _INFIX or token in {")", ",", ":", "=>", "¬"} or token in _BINDERS:
            raise ValueError(f"unexpected {token!r}")
        kind = TermKind.VAR if token in scope else TermKind.CONST
        return Term(kind=kind, name=token)

    def _binder(self, scope: tuple[str, ...]) -> Term:
        quantifier = _BINDERS[self._next()]
        groups: list[tuple[list[str], Term]] = []
        if self._peek() == "(":
            while self._peek() == "(":
                self._next()
                names = self._names()
                self._expect(":")
                # A later group sees the names of the earlier ones, as in Lean.
                seen = scope + tuple(n for earlier, _ in groups for n in earlier)
                groups.append((names, self._expr(0, seen)))
                self._expect(")")
        else:
            names = self._names()
            type_ = HOLE
            if self._peek() in {":", _MEMBER}:
                if self._next() == _MEMBER:
                    quantifier += _MEMBER
                type_ = self._expr(_INFIX[_MEMBER][0] + 1, scope)
            groups.append((names, type_))
        for names, type_ in groups:
            # One BIND per name would bind the earlier names inside the type of the later ones.
            if _mentions_name(type_, frozenset(names[:-1])):
                raise ValueError("a binder type uses a name of its own group")
        self._expect("=>" if quantifier == "fun" and self._peek() == "=>" else ",")
        inner = scope + tuple(n for names, _ in groups for n in names)
        body = self._expr(67 if quantifier[0] in _BIG_OPERATORS else 0, inner)
        for names, type_ in reversed(groups):
            for name in reversed(names):
                body = Term(kind=TermKind.BIND, name=quantifier, binder=name, args=(type_, body))
        return body

    def _names(self) -> list[str]:
        names: list[str] = []
        while (token := self._peek()) is not None and token not in {":", ",", "=>", ")", _MEMBER}:
            if token in _INFIX or token in _BINDERS or token == "(":
                raise ValueError(f"unsupported binder syntax at {token!r}")
            names.append(self._next())
        if not names:
            raise ValueError("binder without a name")
        return names


def _mentions_name(term: Term, names: frozenset[str]) -> bool:
    if term.kind in (TermKind.CONST, TermKind.VAR) and term.name in names:
        return True
    if term.kind is TermKind.BIND:
        type_, body = term.args
        return _mentions_name(type_, names) or _mentions_name(body, names - {term.binder})
    return any(_mentions_name(a, names) for a in term.args)


def parse_term(text: str) -> Term:
    """Parse one statement or expression of the supported Lean subset.

    Raises:
        ValueError: If the text is outside the subset or nested too deeply.
    """
    try:
        term = _Parser(text).parse()
    except RecursionError as error:  # nested parentheses or negations
        raise ValueError(_TOO_DEEP) from error
    return _bounded(term)


def _bounded(term: Term) -> Term:
    """``term`` if it is at most ``MAX_TERM_DEPTH`` deep; walks it level by level."""
    level: tuple[Term, ...] = (term,)
    for _ in range(MAX_TERM_DEPTH):
        level = tuple(arg for node in level for arg in node.args)
        if not level:
            return term
    raise ValueError(_TOO_DEEP)


def statement_term(content: CanonicalContent) -> Term:
    """The closed statement of a canonical form: its variables and hypotheses bind the goal.

    Hypotheses bind like variables whose type is their statement, so their names do not count.

    Raises:
        ValueError: If a part is outside the subset or the closed statement is nested too deeply.
    """
    try:
        term = _closed(content)
    except RecursionError as error:
        raise ValueError(_TOO_DEEP) from error
    return _bounded(term)


def _closed(content: CanonicalContent) -> Term:
    scope: tuple[str, ...] = ()
    binders: list[tuple[str, str, Term]] = []
    for variable in content.variables:
        quantifier = "∀" if variable.quantifier is Quantifier.UNIVERSAL else "∃"
        type_ = HOLE if variable.type is None else _Parser(variable.type)._expr(0, scope)
        binders.append((quantifier, variable.name, type_))
        scope += (variable.name,)
    for hypothesis in content.hypotheses:
        binders.append(("∀", hypothesis.name, _parse_in(hypothesis.statement, scope)))
        scope += (hypothesis.name,)
    body = _parse_in(content.goal, scope)
    for quantifier, name, type_ in reversed(binders):
        body = Term(kind=TermKind.BIND, name=quantifier, binder=name, args=(type_, body))
    return body


def _parse_in(text: str, scope: tuple[str, ...]) -> Term:
    parser = _Parser(text)
    term = parser._expr(0, scope)
    if parser._peek() is not None:
        raise ValueError(f"unexpected {parser._peek()!r}")
    return term


# --- normalization ------------------------------------------------------------------------


def normalize(term: Term) -> tuple[Term, frozenset[str]]:
    """The canonical tree of ``term`` and the names of the rules applied to reach it."""
    rules: set[str] = set()
    return _normalize(term, [], rules), frozenset(rules)


def alpha_normalize(term: Term) -> Term:
    """``term`` with de Bruijn indices for bound variables and every operand where it was.

    Equal trees differ at most in the names of bound variables. Unlike ``normalize``, this keeps
    ``a + b`` and ``b + a`` apart.
    """
    return _normalize(term, [], set(), reorder=False)


def _normalize(
    term: Term, scope: list[tuple[str, Term]], rules: set[str], *, reorder: bool = True
) -> Term:
    if term.kind is TermKind.VAR:
        for index, (name, _) in enumerate(reversed(scope)):
            if name == term.name:
                return Term(kind=TermKind.VAR, name=str(index))
        return Term(kind=TermKind.CONST, name=term.name)
    if term.kind is TermKind.BIND:
        type_ = _normalize(term.args[0], scope, rules, reorder=reorder)
        # Over a set the bound variable has the element type, which is not evident.
        bound = HOLE if term.name.endswith(_MEMBER) else type_
        body = _normalize(term.args[1], [*scope, (term.binder, bound)], rules, reorder=reorder)
        return Term(kind=TermKind.BIND, name=term.name, args=(type_, body))
    args = tuple(_normalize(a, scope, rules, reorder=reorder) for a in term.args)
    if reorder and term.kind is TermKind.OP:
        rule = ac_rule(term.name, args, scope)
        if rule is not None:
            ordered = sorted(_chain(term.name, args), key=Term.key)
            if ordered != list(args):
                rules.add(rule)
            args = tuple(ordered)
    return Term(kind=term.kind, name=term.name, args=args)


def _chain(name: str, args: Sequence[Term]) -> Iterator[Term]:
    """``args`` with every nested application of the operator ``name`` taken apart."""
    for arg in args:
        if arg.kind is TermKind.OP and arg.name == name:
            yield from _chain(name, arg.args)
        else:
            yield arg


def ac_rule(
    name: str, args: Sequence[Term], scope: list[tuple[str, Term]], *, lenient: bool = False
) -> str | None:
    """The rule by which the operands of ``name`` may be reordered and regrouped, if any.

    ``args`` are normalized operands and ``scope`` holds the name and type of every binder
    around them, innermost last. The type of a binder over a set is ``HOLE``. With ``lenient``,
    operands of unknown type are passed over; that is for search, which claims no equivalence.
    """
    if name in _PROP_AC:
        return _PROP_AC[name]
    if name in _TYPED_AC and _commutative(name, args, scope, lenient):
        return _TYPED_AC[name]
    return None


def _commutative(
    name: str, args: Sequence[Term], scope: list[tuple[str, Term]], lenient: bool
) -> bool:
    """Whether the operands of the chain that are no numerals have one commutative type.

    An operand of unknown type counts against it unless ``lenient``.
    """
    operands = args if lenient else [a for a in _chain(name, args) if not _is_numeral(a)]
    types = [_type_of(a, scope, lenient) for a in operands]
    keys = {None if t is None else t.key() for t in types}
    if lenient:
        keys.discard(None)
    if len(keys) != 1:
        return False
    (only,) = keys
    return only in {Term(kind=TermKind.CONST, name=n).key() for n in COMMUTATIVE_TYPES}


def _is_numeral(term: Term) -> bool:
    """Whether ``term`` consists of numerals only, so it takes the type of its surroundings."""
    if term.kind is TermKind.NUM:
        return True
    return (
        term.kind is TermKind.OP
        and term.name in _ARITHMETIC
        and all(_is_numeral(a) for a in term.args)
    )


def _type_of(term: Term, scope: list[tuple[str, Term]], lenient: bool) -> Term | None:
    """The type of a normalized term if it is evident; ``None`` for numerals and unknowns."""
    if term.kind is TermKind.VAR:
        type_ = scope[-1 - int(term.name)][1]
        if type_.kind is TermKind.HOLE:
            return None
        if not _mentions_bound(type_):
            return type_
        # Relative to its own binder, so unknown. Search passes over unknowns, not over this.
        return _DEPENDENT if lenient else None
    if term.kind is TermKind.ASCRIBE:
        return term.args[1]
    if term.kind is TermKind.OP and term.name == "^":
        return _type_of(term.args[0], scope, lenient)
    if term.kind is TermKind.OP and term.name in _ARITHMETIC:
        # One operand of unknown or another type leaves the type of the whole unknown.
        # A numeral has no type, so only operands without one need the (recursive) numeral check.
        types = [
            t
            for a in term.args
            if (t := _type_of(a, scope, lenient)) is not None or not _is_numeral(a)
        ]
        found = {None if t is None else t.key(): t for t in types}
        if lenient:
            found.pop(None, None)
            if _DEPENDENT.key() in found:
                return _DEPENDENT
        return next(iter(found.values())) if len(found) == 1 else None
    return None


def _mentions_bound(term: Term) -> bool:
    return term.kind is TermKind.VAR or any(_mentions_bound(a) for a in term.args)


# --- fingerprints and equivalence ---------------------------------------------------------


class Fingerprint(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    structure: str
    """Hash of the normalized tree."""
    dependencies: str
    """Hash of the constants the statement uses and of its context."""
    constants: tuple[str, ...]
    rules: frozenset[str]
    """Rules applied by ``normalize``; alpha-renaming always applies and is not listed."""


def _hash(payload: object) -> str:
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _constants(term: Term) -> set[str]:
    found = {term.name} if term.kind is TermKind.CONST else set()
    for arg in term.args:
        found |= _constants(arg)
    return found


def fingerprint(
    statement: Term | CanonicalContent, *, context: tuple[str, ...] = ()
) -> Fingerprint:
    """Structure and dependency fingerprint of a statement.

    A canonical form contributes its scope and exceptions to the structure and its context to
    the dependencies, because they change what the statement says or relies on.
    """
    extra: dict[str, object] = {}
    if isinstance(statement, CanonicalContent):
        context = context or statement.context
        extra = {"scope": sorted(statement.scope), "exceptions": sorted(statement.exceptions)}
        statement = statement_term(statement)
    normal, rules = normalize(statement)
    constants = tuple(sorted(_constants(normal)))
    scheme = FINGERPRINT_SCHEME_VERSION
    return Fingerprint(
        structure=_hash({"scheme": scheme, "tree": _key(normal), **extra}),
        dependencies=_hash({"scheme": scheme, "constants": constants, "context": sorted(context)}),
        constants=constants,
        rules=rules,
    )


class EquivalenceStatus(StrEnum):
    EQUIVALENT = "EQUIVALENT"
    UNKNOWN = "UNKNOWN"
    """No rule and no proof; the statements may or may not be equivalent."""


class Equivalence(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: EquivalenceStatus
    rules: frozenset[str] = frozenset()
    """Rules beyond alpha-renaming that justify a rule-based claim."""
    verification_result_id: UUID | None = None
    """The verification result that proves a claim not covered by the rules."""


def equivalence(
    left: Term | CanonicalContent,
    right: Term | CanonicalContent,
    *,
    verification_result_id: UUID | None = None,
) -> Equivalence:
    """Whether ``left`` and ``right`` are known to be equivalent, and on which basis.

    Equal structure fingerprints are justified by alpha-renaming and the rules ``normalize``
    applied. Otherwise only ``verification_result_id`` of a proof of the equivalence, checked by
    the verification backend, supports the claim.
    """
    a, b = fingerprint(left), fingerprint(right)
    if a.structure == b.structure:
        return Equivalence(status=EquivalenceStatus.EQUIVALENT, rules=a.rules | b.rules)
    if verification_result_id is not None:
        return Equivalence(
            status=EquivalenceStatus.EQUIVALENT, verification_result_id=verification_result_id
        )
    return Equivalence(status=EquivalenceStatus.UNKNOWN)


__all__ = [
    "COMMUTATIVE_TYPES",
    "FINGERPRINT_SCHEME_VERSION",
    "HOLE",
    "MAX_TERM_DEPTH",
    "NORMALIZATION_REVISION",
    "Equivalence",
    "EquivalenceStatus",
    "Fingerprint",
    "Term",
    "TermKind",
    "ac_rule",
    "alpha_normalize",
    "equivalence",
    "fingerprint",
    "normalize",
    "parse_term",
    "statement_term",
]
