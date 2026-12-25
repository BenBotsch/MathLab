"""Problem Classifier: domain, suitable methods and estimated complexity (ARCH §3.1, §6.1; F-03.06).

Workflow A step 6 (ARCH §7.1) classifies a problem and notes its estimated complexity. ARCH §6.1
plans the classifier as rules plus a language model first and a learned classifier later. This
module is the rule stage: ``RuleClassifier`` reads the Lean target statement and matches the
symbols that decide the method in the golden tasks (sums, divisibility, ``Irrational``,
binomial coefficients, comparisons). A language-model stage and a learned classifier can be put
behind the same ``Classification`` result later.

Method names are the ``method_hint`` names of the golden list, so the hit rate is measured
against the known class of each golden task (``measure``). The rules were written while looking
at that list; the measured rate is therefore an upper bound for unseen problems, not a
generalisation estimate.

The result is stored as a ``problem.classified`` event (``classified``). The ``RunExecutor``
writes it when a run starts (F-21.14); ``latest_domain`` reads it for the knowledge graph.
``ProblemClassificationProjection`` rebuilds the current classification per problem from the
log; it is what the Strategy Engine (F-06.06) reads. A later event supersedes an earlier one.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import ProblemClassified, validate_payload
from mathlab.core.primitives import JsonObject
from mathlab.problems.golden import GoldenTask

CLASSIFIED = "problem.classified"
CLASSIFIER = "rules"
CLASSIFIER_VERSION = "1"


class Classification(BaseModel):
    """Domain, methods (most suitable first) and estimated complexity of one problem."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    domain: str = Field(min_length=1)
    methods: tuple[str, ...] = Field(min_length=1)
    complexity: int = Field(ge=1, le=3)


@dataclass(frozen=True)
class _Rule:
    pattern: re.Pattern[str]
    domain: str
    method: str
    complexity: int


_VARIABLE_POWER = re.compile(r"\^ [a-z]\b")
"""An exponent that is a variable, as in ``2 ^ n``: growth statements proved by induction."""

_RULES: tuple[_Rule, ...] = (
    _Rule(re.compile(r"Irrational|Nat\.Prime|Infinite"), "number_theory", "contradiction", 3),
    _Rule(re.compile(r"Nat\.choose"), "combinatorics", "combinatorics", 3),
    _Rule(re.compile(r"∑[^=]*/"), "sequences_and_series", "telescoping", 3),
    _Rule(re.compile(r"∑|Nat\.fib"), "sequences_and_series", "mathematical_induction", 2),
    _Rule(re.compile(r"∣"), "number_theory", "divisibility", 2),  # noqa: RUF001 (Lean notation)
    _Rule(re.compile(r"%|\bEven\b|\bOdd\b"), "number_theory", "case_analysis", 1),
)
"""Ordered: the first matching rule gives domain, primary method and complexity."""

_FALLBACK = ("algebraic_manipulation", "case_analysis", "contradiction")


class RuleClassifier:
    """Rule stage of the Problem Classifier; deterministic and offline."""

    name = CLASSIFIER
    version = CLASSIFIER_VERSION

    def classify(self, lean_statement: str) -> Classification:
        """Classify a Lean target statement (``theorem name binders : goal``)."""
        goal = lean_statement.split(" : ", 1)[-1] if " : " in lean_statement else lean_statement
        variables = len(set(re.findall(r"\b([a-z])\b", lean_statement.split(" : ")[0])))
        for rule in _RULES:
            if rule.pattern.search(goal):
                return self._result(rule.domain, rule.method, rule.complexity)
        if re.search(r"≤|<|≥|>", goal):
            if _VARIABLE_POWER.search(goal):
                return self._result("inequalities", "mathematical_induction", 2)
            complexity = 3 if "Real.sqrt" in goal or variables >= 4 else 1
            return self._result("inequalities", "inequality", complexity)
        return self._result("algebra", "algebraic_manipulation", 1)

    @staticmethod
    def _result(domain: str, method: str, complexity: int) -> Classification:
        fallbacks = tuple(m for m in _FALLBACK if m != method)
        return Classification(domain=domain, methods=(method, *fallbacks), complexity=complexity)


def classified(
    problem_id: UUID, classification: Classification, classifier: RuleClassifier
) -> ProblemClassified:
    """The ``problem.classified`` payload that stores ``classification``."""
    return ProblemClassified.model_validate(
        {
            "problem_id": problem_id,
            **classification.model_dump(),
            "classifier": classifier.name,
            "classifier_version": classifier.version,
        },
        strict=False,
    )


def classified_payload(
    problem_id: UUID, classification: Classification, classifier: RuleClassifier
) -> JsonObject:
    """``classified`` as the JSON payload of an event."""
    return classified(problem_id, classification, classifier).model_dump(mode="json")


def latest_domain(events: Iterable[EventEnvelope]) -> str | None:
    """Domain of the last ``problem.classified`` of one run's events; ``None`` without one."""
    domain = None
    for event in events:
        if event.type == CLASSIFIED:
            payload = validate_payload(event)
            assert isinstance(payload, ProblemClassified)
            domain = payload.domain
    return domain


class ProblemClassificationProjection:
    """Current classification per problem, rebuilt from ``problem.classified`` events."""

    def __init__(self) -> None:
        self._current: dict[UUID, ProblemClassified] = {}

    def apply(self, event: EventEnvelope) -> None:
        if event.type != CLASSIFIED:
            return
        payload = validate_payload(event)
        assert isinstance(payload, ProblemClassified)
        self._current[payload.problem_id] = payload

    def get(self, problem_id: UUID) -> ProblemClassified | None:
        """The latest classification of the problem, ``None`` if it was never classified."""
        return self._current.get(problem_id)


class HitRate(BaseModel):
    """Measured agreement with the known classes of the golden tasks."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tasks: int
    method_hits: int
    complexity_hits: int
    misses: tuple[str, ...]
    """IDs of tasks whose primary method differs from the known class."""

    @property
    def method_rate(self) -> float:
        return self.method_hits / self.tasks

    @property
    def complexity_rate(self) -> float:
        return self.complexity_hits / self.tasks


def measure(classifier: RuleClassifier, tasks: Iterable[GoldenTask]) -> HitRate:
    """Compare the primary method with ``method_hint`` and the complexity with ``level``."""
    total = method_hits = complexity_hits = 0
    misses: list[str] = []
    for task in tasks:
        result = classifier.classify(task.lean_statement)
        total += 1
        if result.methods[0] == task.method_hint:
            method_hits += 1
        else:
            misses.append(task.id)
        complexity_hits += result.complexity == task.level
    if total == 0:
        raise ValueError("no tasks to measure")
    return HitRate(
        tasks=total,
        method_hits=method_hits,
        complexity_hits=complexity_hits,
        misses=tuple(misses),
    )


__all__ = [
    "CLASSIFIED",
    "Classification",
    "HitRate",
    "ProblemClassificationProjection",
    "RuleClassifier",
    "classified_payload",
    "measure",
]
