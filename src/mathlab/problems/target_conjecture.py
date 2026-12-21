# ruff: noqa: RUF001, RUF002  (Lean notation)

"""A run's confirmed Lean target as conjecture for the computing agents (ARCH §7.2; F-07.20).

The Symbolic and the Experimental Agent work on a ``Conjecture``: variables over ``ℝ``, ``ℚ`` or
``ℤ`` and relations over ``+ - * / ^``. ``conjecture_from_target`` reads a confirmed target as
such a conjecture, or returns ``None``; ``conjecture_from_lean`` does the same for any Lean
statement, e.g. an intermediate lemma or a model's proposal (F-07.13). It never approximates,
because evidence about another statement than the target would mislead:

* ``ℕ`` is refused, since ``-`` is cut off at 0 and ``/`` rounds there.
* A relation without a variable is refused, since Lean reads its numerals as ``ℕ``.
* Coercions, functions, comments, connectives, existential and repeated binders are refused.

Every run on a translatable target starts the agents, so statements too large for the exact checks
on the server are refused as well.
"""

from typing import Any
from uuid import UUID

from mathlab.core.canonical import Quantifier, parse_lean
from mathlab.core.target import ConfirmedStatement
from mathlab.refutation import Conjecture, check_domains, relation_names

MAX_CHARACTERS = 1000
MAX_VARIABLES = 4
MAX_HYPOTHESES = 8
MAX_WEIGHT = 500
"""Limit for the size of all relations with every power multiplied out."""

_DOMAINS = {"ℝ": "real", "ℚ": "rational", "ℤ": "integer"}
_FOREIGN = ("--", "/-", "**", "==", "!=", "<=", ">=")
"""Comments, and notation that Lean and the conjecture language read differently."""
_NOTATION = (("≤", "<="), ("≥", ">="), ("≠", "!="), ("^", "**"))


def _relation(lean: str) -> str:
    text = " ".join(lean.replace("=", "==").split())
    for source, target in _NOTATION:
        text = text.replace(source, target)
    return text


def _weight(node: Any) -> int:
    match node:
        case ("num", value):
            return len(str(value))
        case ("var", _):
            return 1
        case ("neg", inner):
            return 1 + _weight(inner)
        case ("**", base, exponent):
            return _weight(base) * max(1, int(exponent))
        case (_, left, right):
            return 1 + _weight(left) + _weight(right)
    raise ValueError(f"bad node {node!r}")


def conjecture_from_target(target: ConfirmedStatement) -> Conjecture | None:
    """The conjecture ``target`` states; ``None`` if it is outside the supported fragment."""
    return conjecture_from_lean(target.lean_code, target.id)


def conjecture_from_lean(code: str, statement_id: UUID) -> Conjecture | None:
    """The conjecture the Lean statement ``code`` states; ``None`` outside the fragment.

    ``statement_id`` becomes the id of the conjecture; nothing about ``code`` is trusted.
    """
    if len(code) > MAX_CHARACTERS or any(token in code for token in _FOREIGN):
        return None
    try:
        content = parse_lean(code)
        names = [v.name for v in content.variables]
        if (
            not 1 <= len(names) <= MAX_VARIABLES
            or len(set(names)) != len(names)
            or len(content.hypotheses) > MAX_HYPOTHESES
            or any(
                v.quantifier is not Quantifier.UNIVERSAL or v.type not in _DOMAINS
                for v in content.variables
            )
        ):
            return None
        conjecture = Conjecture(
            statement_id=statement_id,
            variables={v.name: _DOMAINS[v.type or ""] for v in content.variables},
            hypotheses=tuple(_relation(h.statement) for h in content.hypotheses),
            claim=_relation(content.goal),
        )
        formal = check_domains(conjecture)
        relations = (*formal.hypotheses, formal.claim)
        if any(not relation_names(r) for r in relations):
            return None
        if sum(_weight(r.left) + _weight(r.right) for r in relations) > MAX_WEIGHT:
            return None
    except (ValueError, RecursionError):  # RefutationError is a ValueError
        return None
    return conjecture


__all__ = ["conjecture_from_lean", "conjecture_from_target"]
