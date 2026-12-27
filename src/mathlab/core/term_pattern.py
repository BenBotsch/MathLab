"""Subtree patterns with placeholders over normalized expression trees (ARCH §11.3; F-10.18).

A pattern is an expression of the Lean subset of ``parse_term`` in which ``?name`` is a
placeholder, e.g. ``?a + ?b = ?b + ?a``. It occurs in a statement if a subtree of the normalized
statement is an instance of it:

* A placeholder stands for any subtree; every occurrence of one name stands for the same subtree.
  A bound variable is the same only if it belongs to the same binder.
* Bound variables of the pattern match by their binder, not by their name. A free name of the
  pattern is a constant and matches only that constant, never a bound variable.
* A binder of the pattern without a type matches any type.
* Conjunctions, disjunctions, and ``+``, ``*`` with an operand of a commutative type and none of
  another known type match in any order and grouping. This is more generous than ``normalize``:
  an occurrence claims no equivalence. A placeholder
  there takes one or more operands, and the pattern may match a part of a longer sum or
  conjunction. Everywhere else order and grouping count as written.

Nothing else is rewritten; in particular the sides of ``=`` are not swapped. An occurrence says
nothing about equivalence or applicability (ARCH §11.2, §11.3 step 5).
"""

from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from functools import cached_property
from itertools import combinations, count

from mathlab.core.fingerprint import HOLE, Term, TermKind, ac_rule, normalize, parse_term

_PLACEHOLDER = "?"
_MEMBER = "∈"
_SYMBOL_KINDS = (TermKind.CONST, TermKind.OP, TermKind.BIND)


@dataclass(frozen=True)
class _Node:
    """A node of a statement, with every variable tied to its binder."""

    kind: TermKind
    name: str
    args: tuple["_Node", ...] = ()
    ac: bool = False
    """Whether the operands may be reordered and regrouped."""
    binder: int = -1
    """Of a ``BIND`` its own number, of a ``VAR`` the number of its binder."""

    # Matching operands compares the same subtrees many times.
    @cached_property
    def key(self) -> "_Key":
        return _key(self)

    @cached_property
    def order(self) -> str:
        return repr(self.key)


type _Key = tuple[object, ...]
type _Bound = Mapping[str, _Key]
"""Placeholder name to the key of the subtree it stands for."""
type _Env = Mapping[str, int]
"""Variable name of the pattern to the number of the statement binder it matched."""


@dataclass(frozen=True)
class TermPattern:
    """A parsed pattern, see ``parse_pattern``."""

    term: Term
    symbols: frozenset[str]
    """Operators, binders and constants every statement with an occurrence contains."""
    once: frozenset[str]
    """Placeholders that occur once."""

    def occurs_in(self, statement: Term) -> bool:
        """Whether a subtree of the normalized ``statement`` is an instance of the pattern."""
        tree = _annotate(normalize(statement)[0], [], [], count())
        return any(self._matches(node) for node in _subtrees(tree))

    def _matches(self, node: _Node) -> bool:
        matcher = _Matcher(self.once)
        if self.term.kind is TermKind.OP and node.ac and node.name == self.term.name:
            found = matcher.match_operands(self.term, node, {}, {}, partial=True)
        else:
            found = matcher.match(self.term, node, {}, {})
        return next(found, None) is not None


def parse_pattern(text: str) -> TermPattern:
    """Parse a pattern.

    Raises:
        ValueError: If ``text`` is outside the Lean subset of ``parse_term``, contains a
            placeholder without a name or uses a placeholder as the name of a bound variable.
    """
    term = parse_term(text)
    symbols: set[str] = set()
    placeholders: Counter[str] = Counter()
    for part in _parts(term):
        if part.kind is TermKind.BIND and part.binder.startswith(_PLACEHOLDER):
            raise ValueError(f"a placeholder cannot name a bound variable: {part.binder!r}")
        if part.kind is TermKind.CONST and part.name == _PLACEHOLDER:
            raise ValueError("placeholder without a name")
        if _is_placeholder(part):
            placeholders[part.name] += 1
        elif part.kind in _SYMBOL_KINDS:
            symbols.add(part.name)
    once = frozenset(name for name, seen in placeholders.items() if seen == 1)
    return TermPattern(term=term, symbols=frozenset(symbols), once=once)


def _parts(term: Term) -> Iterator[Term]:
    yield term
    for arg in term.args:
        yield from _parts(arg)


def _is_placeholder(term: Term) -> bool:
    return term.kind is TermKind.CONST and term.name.startswith(_PLACEHOLDER)


def _annotate(
    term: Term, scope: list[tuple[str, Term]], binders: list[int], numbers: Iterator[int]
) -> _Node:
    """The tree of a normalized ``term``; ``scope`` and ``binders`` describe what surrounds it."""
    if term.kind is TermKind.VAR:
        return _Node(TermKind.VAR, "", binder=binders[-1 - int(term.name)])
    if term.kind is TermKind.BIND:
        type_ = _annotate(term.args[0], scope, binders, numbers)
        bound = HOLE if term.name.endswith(_MEMBER) else term.args[0]
        number = next(numbers)
        body = _annotate(term.args[1], [*scope, ("", bound)], [*binders, number], numbers)
        return _Node(TermKind.BIND, term.name, (type_, body), binder=number)
    args = tuple(_annotate(a, scope, binders, numbers) for a in term.args)
    # Only regrouping yields more than two operands.
    ac = term.kind is TermKind.OP and (
        len(args) > 2 or ac_rule(term.name, term.args, scope, lenient=True) is not None
    )
    if ac:
        # ``normalize`` leaves chains grouped that it may not reorder for a fingerprint.
        args = tuple(_flatten(args, term.name))
    return _Node(term.kind, term.name, args, ac=ac)


def _flatten(args: tuple[_Node, ...], name: str) -> Iterator[_Node]:
    for arg in args:
        if arg.kind is TermKind.OP and arg.name == name:
            yield from _flatten(arg.args, name)
        else:
            yield arg


def _subtrees(node: _Node) -> Iterator[_Node]:
    yield node
    for arg in node.args:
        yield from _subtrees(arg)


def _key(node: _Node, inner: tuple[int, ...] = ()) -> _Key:
    """Equal for equal subtrees: own variables by position, outer variables by their binder."""
    if node.kind is TermKind.VAR:
        if node.binder in inner:
            return ("own", len(inner) - 1 - inner.index(node.binder))
        return ("outer", node.binder)
    if node.kind is TermKind.BIND:
        type_, body = node.args
        return (node.kind, node.name, _key(type_, inner), _key(body, (*inner, node.binder)))
    keys = [_key(a, inner) for a in node.args]
    if node.ac:
        keys.sort(key=repr)
    return (node.kind, node.name, *keys)


def _group_key(name: str, operands: list[_Node]) -> _Key:
    """The key the operands have as one node of the operator ``name``."""
    if len(operands) == 1:
        return operands[0].key
    return (TermKind.OP, name, *(o.key for o in sorted(operands, key=lambda o: o.order)))


def _bind(name: str, key: _Key, bound: _Bound) -> _Bound | None:
    if name not in bound:
        return {**bound, name: key}
    return bound if bound[name] == key else None


def _possible(pattern: Term, node: _Node) -> bool:
    """A cheap test that rules out ``node`` as an instance of ``pattern``."""
    if pattern.kind in (TermKind.HOLE, TermKind.VAR) or _is_placeholder(pattern):
        return True
    return node.kind is pattern.kind and node.name == pattern.name


def _operands(pattern: Term, name: str) -> Iterator[Term]:
    for arg in pattern.args:
        if arg.kind is TermKind.OP and arg.name == name:
            yield from _operands(arg, name)
        else:
            yield arg


def _without(name: str, value: _Key, free: tuple[_Node, ...]) -> tuple[_Node, ...] | None:
    """``free`` without the operands that make up ``value``, or ``None`` if one is missing."""
    parts = value[2:] if value[:2] == (TermKind.OP, name) else (value,)
    left = list(free)
    for part in parts:
        found = next((i for i, node in enumerate(left) if node.key == part), None)
        if found is None:
            return None
        del left[found]
    return tuple(left)


@dataclass(frozen=True)
class _Matcher:
    once: frozenset[str]
    """Placeholders that occur once in the pattern: what they stand for constrains nothing."""

    def match(self, pattern: Term, node: _Node, env: _Env, bound: _Bound) -> Iterator[_Bound]:
        """Every way ``node`` as a whole is an instance of ``pattern``."""
        if pattern.kind is TermKind.HOLE:
            yield bound
        elif _is_placeholder(pattern):
            extended = _bind(pattern.name, node.key, bound)
            if extended is not None:
                yield extended
        elif pattern.kind is TermKind.VAR:
            if node.kind is TermKind.VAR and env[pattern.name] == node.binder:
                yield bound
        elif not _possible(pattern, node):
            return
        elif node.ac:
            yield from self.match_operands(pattern, node, env, bound, partial=False)
        elif pattern.kind is TermKind.BIND:
            inner = {**env, pattern.binder: node.binder}
            for found in self.match(pattern.args[0], node.args[0], env, bound):
                yield from self.match(pattern.args[1], node.args[1], inner, found)
        elif len(pattern.args) == len(node.args) and all(map(_possible, pattern.args, node.args)):
            yield from self._match_each(pattern.args, node.args, env, bound)

    def _match_each(
        self, patterns: tuple[Term, ...], nodes: tuple[_Node, ...], env: _Env, bound: _Bound
    ) -> Iterator[_Bound]:
        if not patterns:
            yield bound
            return
        for found in self.match(patterns[0], nodes[0], env, bound):
            yield from self._match_each(patterns[1:], nodes[1:], env, found)

    def match_operands(
        self, pattern: Term, node: _Node, env: _Env, bound: _Bound, *, partial: bool
    ) -> Iterator[_Bound]:
        """Match the operands of a reorderable ``node``; ``partial`` allows operands to remain."""
        # Fixed operands first, they bind early; placeholders that constrain nothing last.
        patterns = sorted(
            _operands(pattern, node.name),
            key=lambda p: (_is_placeholder(p), _is_placeholder(p) and p.name in self.once),
        )
        yield from self._assign(node.name, tuple(patterns), node.args, env, bound, partial)

    def _assign(
        self,
        name: str,
        patterns: tuple[Term, ...],
        free: tuple[_Node, ...],
        env: _Env,
        bound: _Bound,
        partial: bool,
    ) -> Iterator[_Bound]:
        if not patterns:
            if partial or not free:
                yield bound
            return
        first, rest = patterns[0], patterns[1:]
        if not _is_placeholder(first):
            for i, node in enumerate(free):
                for found in self.match(first, node, env, bound):
                    left = free[:i] + free[i + 1 :]
                    yield from self._assign(name, rest, left, env, found, partial)
        elif first.name in self.once:
            # Only such placeholders remain: it is enough that each gets an operand.
            if len(free) >= len(patterns):
                yield bound
        elif first.name in bound:
            remaining = _without(name, bound[first.name], free)
            if remaining is not None:
                yield from self._assign(name, rest, remaining, env, bound, partial)
        else:
            # Every later pattern needs an operand; without a remainder the last one takes all.
            least = len(free) if not rest and not partial else 1
            for size in range(max(least, 1), len(free) - len(rest) + 1):
                for chosen in combinations(range(len(free)), size):
                    key = _group_key(name, [free[i] for i in chosen])
                    left = tuple(n for i, n in enumerate(free) if i not in chosen)
                    extended = {**bound, first.name: key}
                    yield from self._assign(name, rest, left, env, extended, partial)


__all__ = ["TermPattern", "parse_pattern"]
