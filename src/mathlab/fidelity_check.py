"""Automatic statement fidelity check and second independent formalization (F-03.11).

ARCH §7.1 step 5 and §13.2 ask for the formal statement to be checked against the original for
semantic deviation, and ARCH §21 names two independent formalizations as a countermeasure. The
human checklist review (F-03.05) stays mandatory; this check only adds findings for it.

``check_fidelity`` compares a candidate Lean signature with the canonical form of the original:

* Equal structure fingerprints (F-03.07) mean ``MATCH``.
* If one known edit turns the candidate into the original, the candidate deviates in exactly that
  way and the result is ``SEMANTIC_MISMATCH`` with the checklist item it violates: an added
  hypothesis (the classic weakening), a dropped hypothesis, a weakened relation in the goal
  (``≤`` for ``<`` or ``=``), a changed variable type or a changed quantifier.
* Anything else is ``UNKNOWN``: the check cannot decide, the human review has to.

``compare_formalizations`` compares two independent candidates. If their fingerprints differ, the
divergence is listed in ``for_review`` so the reviewer sees both statements side by side.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from itertools import combinations

from mathlab.core.canonical import CanonicalContent, Quantifier, parse_lean
from mathlab.core.contracts import FailureCode
from mathlab.core.fidelity import FidelityItem
from mathlab.core.fingerprint import fingerprint

MAX_EXTRA_HYPOTHESES = 3
"""Largest number of added or dropped hypotheses the check tries to explain."""

_STRONGER: dict[str, tuple[str, ...]] = {"≤": ("<", "="), "≥": (">", "=")}
"""Relation in a weakened goal to the stronger relations of the original it may replace."""


class FidelityStatus(StrEnum):
    MATCH = "MATCH"
    """Same structure fingerprint as the original."""
    SEMANTIC_MISMATCH = FailureCode.SEMANTIC_MISMATCH.value
    """The candidate provably differs from the original in the listed way."""
    UNKNOWN = "UNKNOWN"
    """The check cannot decide; only the human review can."""


@dataclass(frozen=True)
class Finding:
    item: FidelityItem
    detail: str


@dataclass(frozen=True)
class FidelityCheck:
    statement: str
    status: FidelityStatus
    findings: tuple[Finding, ...] = ()


@dataclass(frozen=True)
class FormalizationComparison:
    """Result of two independent formalizations of one original."""

    first: FidelityCheck
    second: FidelityCheck
    agree: bool
    """True if both candidates have the same structure fingerprint."""

    @property
    def for_review(self) -> tuple[str, ...]:
        """What the human reviewer must look at; empty if nothing stands out."""
        items: list[str] = []
        if not self.agree:
            items.append(
                "independent formalizations differ: "
                f"{self.first.statement!r} vs {self.second.statement!r}"
            )
        for check in (self.first, self.second):
            items += [f"{check.statement!r}: {f.item.value}: {f.detail}" for f in check.findings]
        return tuple(items)


def _same(a: CanonicalContent, b: CanonicalContent) -> bool:
    return fingerprint(a).structure == fingerprint(b).structure


def _explanations(original: CanonicalContent, candidate: CanonicalContent) -> Iterator[Finding]:
    """Each single known edit that turns ``candidate`` into ``original``."""
    hyps = candidate.hypotheses
    for k in range(1, min(MAX_EXTRA_HYPOTHESES, len(hyps)) + 1):
        for extra in combinations(hyps, k):
            kept = tuple(h for h in hyps if h not in extra)
            if _same(original, candidate.model_copy(update={"hypotheses": kept})):
                added = ", ".join(f"({h.name} : {h.statement})" for h in extra)
                yield Finding(FidelityItem.HYPOTHESES, f"added hypothesis {added} weakens it")
    orig_hyps = original.hypotheses
    for k in range(1, min(MAX_EXTRA_HYPOTHESES, len(orig_hyps)) + 1):
        for dropped in combinations(orig_hyps, k):
            kept = tuple(h for h in orig_hyps if h not in dropped)
            if _same(original.model_copy(update={"hypotheses": kept}), candidate):
                names = ", ".join(f"({h.name} : {h.statement})" for h in dropped)
                yield Finding(FidelityItem.HYPOTHESES, f"hypothesis {names} is missing")
    goal = candidate.goal
    for weak, strong_ones in _STRONGER.items():
        start = goal.find(weak)
        while start != -1:
            for strong in strong_ones:
                stronger = goal[:start] + strong + goal[start + len(weak) :]
                try:
                    same = _same(original, candidate.model_copy(update={"goal": stronger}))
                except ValueError:
                    same = False
                if same:
                    yield Finding(
                        FidelityItem.GOAL, f"goal uses {weak} where the original states {strong}"
                    )
            start = goal.find(weak, start + 1)
    if len(original.variables) == len(candidate.variables):
        for i, (want, got) in enumerate(zip(original.variables, candidate.variables, strict=True)):
            if want.type != got.type and want.type is not None:
                swapped = list(candidate.variables)
                swapped[i] = got.model_copy(update={"type": want.type})
                if _same(original, candidate.model_copy(update={"variables": tuple(swapped)})):
                    yield Finding(
                        FidelityItem.VARIABLES_AND_TYPES,
                        f"{got.name} has type {got.type}, the original {want.type}",
                    )
            if want.quantifier != got.quantifier:
                swapped = list(candidate.variables)
                swapped[i] = got.model_copy(update={"quantifier": want.quantifier})
                if _same(original, candidate.model_copy(update={"variables": tuple(swapped)})):
                    yield Finding(
                        FidelityItem.QUANTIFIERS,
                        f"{got.name} is {_word(got.quantifier)}, "
                        f"the original {_word(want.quantifier)}",
                    )


def _word(quantifier: Quantifier) -> str:
    return "universal" if quantifier is Quantifier.UNIVERSAL else "existential"


def check_fidelity(original: CanonicalContent, statement: str) -> FidelityCheck:
    """Compare the Lean signature ``statement`` with the canonical form of the original."""
    try:
        candidate = parse_lean(statement, context=original.context)
        if _same(original, candidate):
            return FidelityCheck(statement, FidelityStatus.MATCH)
        findings = tuple(dict.fromkeys(_explanations(original, candidate)))
    except ValueError as error:
        detail = f"not comparable: {error}"
        return FidelityCheck(
            statement, FidelityStatus.UNKNOWN, (Finding(FidelityItem.GOAL, detail),)
        )
    if findings:
        return FidelityCheck(statement, FidelityStatus.SEMANTIC_MISMATCH, findings)
    return FidelityCheck(statement, FidelityStatus.UNKNOWN)


def compare_formalizations(
    original: CanonicalContent, first: str, second: str
) -> FormalizationComparison:
    """Check two independent formalizations and whether they agree with each other."""
    a, b = check_fidelity(original, first), check_fidelity(original, second)
    try:
        agree = _same(parse_lean(first), parse_lean(second))
    except ValueError:
        agree = False
    return FormalizationComparison(first=a, second=b, agree=agree)


__all__ = [
    "MAX_EXTRA_HYPOTHESES",
    "FidelityCheck",
    "FidelityStatus",
    "Finding",
    "FormalizationComparison",
    "check_fidelity",
    "compare_formalizations",
]
