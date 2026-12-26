"""Rule-based method selection, the M2 Strategy Policy (ARCH §5.2, §6.1, §7.2; F-06.06).

Workflow B step 1 (ARCH §7.2) fetches the methods suitable for a problem from the registry.
``RulePolicy`` does that from three sources, in this order:

1. **Preconditions.** A method whose ``preconditions`` are not all among the established facts
   is not eligible. It is still listed as an alternative, with the missing preconditions.
2. **Classification.** Eligible methods are ranked by the position of their ``category`` in the
   classifier's method list (F-03.06). The classifier uses the golden ``method_hint`` names;
   ``CATEGORY_OF_HINT`` maps them to registry categories where the names differ. A method whose
   category the classifier did not suggest ranks after all suggested ones.
3. **Experience.** Within the same rank, the higher verified success rate of the method in the
   problem's class wins (F-06.05); a method without finished attempts there ranks after one
   with data. Remaining ties go by method id, so the result is deterministic.

The choice is stored as ``strategy.selected`` with the method version, the reason and every
alternative with its reason (``selected_payload``). The learned policy (``learned_strategy``,
F-06.07) uses the same interface, ``StrategyPolicy``.

``POLICY_VERSION`` changes with the selection rules, so a stored choice names the rules that
made it. Version 2 selects executable methods only (F-06.04) and maps the algebra hint
(F-06.08).
"""

from collections.abc import Sequence
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.event_types import StrategyAlternative, StrategySelected
from mathlab.core.primitives import JsonObject
from mathlab.methods.registry import MethodRegistry
from mathlab.methods.schema import MethodDefinition

POLICY = "rules"
POLICY_VERSION = "2"

CATEGORY_OF_HINT: dict[str, str] = {
    "algebraic_manipulation": "algebra",
    "mathematical_induction": "induction",
}
"""Classifier method names whose registry category is spelled differently."""


class ProblemContext(BaseModel):
    """What the policy knows about the problem when it chooses."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    problem_class: str = Field(min_length=1)
    """The classifier's domain, the class of the experience statistics."""
    suggested: tuple[str, ...]
    """The classifier's methods, most suitable first."""
    facts: frozenset[str] = frozenset()
    """Established preconditions, e.g. ``induction_variable_identified``."""
    lean_statement: str | None = None
    """The target statement. Only the learned policy reads it; the rules use the classification."""


class Selection(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    method: MethodDefinition
    reason: str
    alternatives: tuple[StrategyAlternative, ...]


class NoEligibleMethodError(LookupError):
    """No registered method has all its preconditions met; ``alternatives`` say why."""

    def __init__(self, alternatives: tuple[StrategyAlternative, ...]) -> None:
        super().__init__("no registered method has all preconditions met")
        self.alternatives = alternatives


class SuccessRates(Protocol):
    """Verified share of the finished attempts of a method in a class, e.g. MethodExperience."""

    def success_rate(self, method: str, problem_class: str) -> float | None: ...


class StrategyPolicy(Protocol):
    """The selection interface that ``RulePolicy`` and the learned policy share."""

    @property
    def name(self) -> str: ...

    @property
    def version(self) -> str: ...

    def select(self, context: ProblemContext) -> Selection: ...


def eligible_methods(
    registry: MethodRegistry, context: ProblemContext
) -> tuple[list[MethodDefinition], tuple[StrategyAlternative, ...]]:
    """The executable methods whose preconditions are met, and why the others are not eligible.

    Every policy filters with this, so none can choose a method with an open precondition.

    Raises:
        NoEligibleMethodError: No executable method has all its preconditions met.
    """
    eligible: list[MethodDefinition] = []
    ineligible: list[StrategyAlternative] = []
    for method in registry.latest():
        if method.execution != "executable":
            reason = "method is not executable"
        elif missing := sorted(set(method.preconditions) - context.facts):
            reason = f"preconditions not met: {', '.join(missing)}"
        else:
            eligible.append(method)
            continue
        ineligible.append(StrategyAlternative(method=method.id, reason=reason))
    if not eligible:
        raise NoEligibleMethodError(tuple(ineligible))
    return eligible, tuple(ineligible)


def ranked_selection(
    ranked: Sequence[tuple[MethodDefinition, str]], ineligible: tuple[StrategyAlternative, ...]
) -> Selection:
    """The first of ``ranked`` (method, reason) as choice, all others as alternatives."""
    (chosen, reason), *rest = ranked
    lower = tuple(
        StrategyAlternative(method=m.id, reason=f"ranked lower: {why}") for m, why in rest
    )
    return Selection(method=chosen, reason=reason, alternatives=lower + ineligible)


class RulePolicy:
    """Deterministic M2 policy over the registry, the classification and the statistics."""

    name = POLICY
    version = POLICY_VERSION

    def __init__(self, registry: MethodRegistry, experience: SuccessRates | None) -> None:
        """Without ``experience`` the third source is skipped, and the reason says so."""
        self._registry = registry
        self._experience = experience

    def select(self, context: ProblemContext) -> Selection:
        """Choose one method; every other registered method becomes an alternative.

        Raises:
            NoEligibleMethodError: No executable method has all its preconditions met.
        """
        categories = [CATEGORY_OF_HINT.get(hint, hint) for hint in context.suggested]
        methods, ineligible = eligible_methods(self._registry, context)
        ranked: list[tuple[tuple[int, int, float, str], MethodDefinition, str]] = []
        for method in methods:
            rank = categories.index(method.category) if method.category in categories else None
            rate = (
                None
                if self._experience is None
                else self._experience.success_rate(method.id, context.problem_class)
            )
            key = (
                len(categories) if rank is None else rank,
                1 if rate is None else 0,
                -(rate or 0.0),
                method.id,
            )
            ranked.append((key, method, self._why(method, rank, rate, context)))
        ranked.sort(key=lambda item: item[0])
        return ranked_selection([(method, why) for _, method, why in ranked], ineligible)

    def _why(
        self,
        method: MethodDefinition,
        rank: int | None,
        rate: float | None,
        context: ProblemContext,
    ) -> str:
        suggestion = (
            f"category {method.category} not suggested by the classifier"
            if rank is None
            else f"category {method.category} is suggestion {rank + 1} of the classifier"
        )
        if self._experience is None:
            return f"preconditions met; {suggestion}; experience not consulted"
        experience = (
            f"no finished attempts in class {context.problem_class}"
            if rate is None
            else f"success rate {rate:.2f} in class {context.problem_class}"
        )
        return f"preconditions met; {suggestion}; {experience}"


def selected_payload(selection: Selection, policy: StrategyPolicy, **ids: object) -> JsonObject:
    """Payload of ``strategy.selected``; ``ids`` may give ``problem_id`` and ``attempt_id``."""
    return StrategySelected.model_validate(
        {
            "method": selection.method.id,
            "method_version": selection.method.version,
            "reason": selection.reason,
            "alternatives": [a.model_dump() for a in selection.alternatives],
            "policy": policy.name,
            "policy_version": policy.version,
            **{k: str(v) for k, v in ids.items()},
        },
        strict=False,
    ).model_dump(mode="json", exclude_none=True)


__all__ = [
    "CATEGORY_OF_HINT",
    "NoEligibleMethodError",
    "ProblemContext",
    "RulePolicy",
    "Selection",
    "StrategyPolicy",
    "SuccessRates",
    "eligible_methods",
    "ranked_selection",
    "selected_payload",
]
