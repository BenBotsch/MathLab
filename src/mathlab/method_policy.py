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
alternative with its reason (``selected_payload``). A learned policy (Contextual Bandit or RL,
ARCH §6.1) replaces this in M4 and has to beat it on a fixed set at equal budget.

``POLICY_VERSION`` changes with the selection rules, so a stored choice names the rules that
made it. Version 2 selects executable methods only (F-06.04) and maps the algebra hint
(F-06.08).
"""

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.event_types import StrategyAlternative, StrategySelected
from mathlab.core.primitives import JsonObject
from mathlab.knowledge.method_experience import MethodExperience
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


class RulePolicy:
    """Deterministic M2 policy over the registry, the classification and the statistics."""

    name = POLICY
    version = POLICY_VERSION

    def __init__(self, registry: MethodRegistry, experience: MethodExperience) -> None:
        self._registry = registry
        self._experience = experience

    def select(self, context: ProblemContext) -> Selection:
        """Choose one method; every other registered method becomes an alternative.

        Raises:
            NoEligibleMethodError: No executable method has all its preconditions met.
        """
        categories = [CATEGORY_OF_HINT.get(hint, hint) for hint in context.suggested]
        eligible: list[tuple[tuple[int, int, float, str], MethodDefinition, str]] = []
        ineligible: list[StrategyAlternative] = []
        for method in self._registry.latest():
            if method.execution != "executable":
                ineligible.append(
                    StrategyAlternative(method=method.id, reason="method is not executable")
                )
                continue
            missing = sorted(set(method.preconditions) - context.facts)
            if missing:
                ineligible.append(
                    StrategyAlternative(
                        method=method.id,
                        reason=f"preconditions not met: {', '.join(missing)}",
                    )
                )
                continue
            rank = categories.index(method.category) if method.category in categories else None
            rate = self._experience.stats(method.id, context.problem_class).success_rate
            key = (
                len(categories) if rank is None else rank,
                1 if rate is None else 0,
                -(rate or 0.0),
                method.id,
            )
            eligible.append((key, method, self._why(method, rank, rate, context)))
        if not eligible:
            raise NoEligibleMethodError(tuple(ineligible))
        eligible.sort(key=lambda item: item[0])
        (_, chosen, reason), *rest = eligible
        ranked = tuple(
            StrategyAlternative(method=m.id, reason=f"ranked lower: {why}") for _, m, why in rest
        )
        return Selection(method=chosen, reason=reason, alternatives=ranked + tuple(ineligible))

    @staticmethod
    def _why(
        method: MethodDefinition, rank: int | None, rate: float | None, context: ProblemContext
    ) -> str:
        suggestion = (
            f"category {method.category} not suggested by the classifier"
            if rank is None
            else f"category {method.category} is suggestion {rank + 1} of the classifier"
        )
        experience = (
            f"no finished attempts in class {context.problem_class}"
            if rate is None
            else f"success rate {rate:.2f} in class {context.problem_class}"
        )
        return f"preconditions met; {suggestion}; {experience}"


def selected_payload(selection: Selection, policy: RulePolicy, **ids: object) -> JsonObject:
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
    "selected_payload",
]
