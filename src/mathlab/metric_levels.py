"""The seven metric levels of ARCH §10.1 as a typed catalog (F-12.01).

Every metric has one ``MetricDefinition`` in ``CATALOG``: its level, whether it is hard or soft,
and the signals it is computed from. A name occurs once, so a metric belongs to exactly one
level.

Hard and soft (ARCH §10.1 heading, §10.3):

* ``HARD`` metrics are facts of the run: checker verdicts, counts of events, measured resources.
  Replaying the event log gives the same value.
* ``SOFT`` metrics are estimates or judgments, from a model or a person, such as the value
  estimate or the elegance of a proof. They steer the search and must not be read as verified
  quantities (UI §12.2); they are never mixed into a hard metric.

ARCH §10.1 warns that the number of open goals can rise with a good decomposition. A ``PROGRESS``
metric therefore must not be computed from the number of goals or subgoals: ``MetricDefinition``
refuses that basis on that level. ``verified_progress`` has its own model on checker verdicts
(:mod:`mathlab.proofs.verified_progress`, F-09.07).

``RUN_METRIC_FIELDS`` assigns every field of :class:`mathlab.run_metrics.RunMetrics` to a catalog
metric, and :func:`group_run_metrics` returns the values of one run grouped by level. Metrics
without a source yet (``source`` is ``None``) are listed in the catalog but have no value.
"""

from collections.abc import Mapping
from enum import Enum
from typing import Self

from pydantic import BaseModel, ConfigDict, model_validator

from mathlab.run_metrics import RunMetrics


class MetricLevel(Enum):
    CORRECTNESS = "CORRECTNESS"
    PROGRESS = "PROGRESS"
    COST = "COST"
    SEARCH_BEHAVIOUR = "SEARCH_BEHAVIOUR"
    KNOWLEDGE_GAIN = "KNOWLEDGE_GAIN"
    PROOF_QUALITY = "PROOF_QUALITY"
    GENERALISATION = "GENERALISATION"


class MetricKind(Enum):
    HARD = "HARD"
    SOFT = "SOFT"


class Basis(Enum):
    """What a metric is computed from."""

    CHECKER_VERDICT = "CHECKER_VERDICT"
    EVENT_COUNT = "EVENT_COUNT"
    MEASUREMENT = "MEASUREMENT"
    GOAL_COUNT = "GOAL_COUNT"
    """Number of goals or subgoals of the proof graph."""
    MODEL_ESTIMATE = "MODEL_ESTIMATE"
    JUDGMENT = "JUDGMENT"
    BENCHMARK = "BENCHMARK"


_SOFT_BASES = frozenset({Basis.MODEL_ESTIMATE, Basis.JUDGMENT})


class MetricDefinition(BaseModel):
    """One metric of ARCH §10.1."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    level: MetricLevel
    kind: MetricKind
    basis: frozenset[Basis]
    source: str | None = None
    """Where the value comes from today, e.g. ``RunMetrics``; ``None`` if not yet measured."""

    @model_validator(mode="after")
    def _check(self) -> Self:
        if not self.basis:
            raise ValueError(f"metric {self.name} needs a basis")
        if self.level is MetricLevel.PROGRESS and Basis.GOAL_COUNT in self.basis:
            raise ValueError(
                f"progress metric {self.name} must not be computed from the number of goals "
                "(ARCH §10.1)"
            )
        soft = bool(self.basis & _SOFT_BASES)
        if soft != (self.kind is MetricKind.SOFT):
            raise ValueError(
                f"metric {self.name} is {self.kind.value} but its basis says otherwise: an "
                "estimate or judgment is soft, everything else hard"
            )
        return self


def _m(name: str, level: MetricLevel, *basis: Basis, source: str | None = None) -> MetricDefinition:
    kind = MetricKind.SOFT if set(basis) & _SOFT_BASES else MetricKind.HARD
    return MetricDefinition(
        name=name, level=level, kind=kind, basis=frozenset(basis), source=source
    )


_L = MetricLevel
_B = Basis
_RUN = "RunMetrics"

CATALOG: tuple[MetricDefinition, ...] = (
    # Korrektheit
    _m("formal_success", _L.CORRECTNESS, _B.CHECKER_VERDICT, source=_RUN),
    _m("checks", _L.CORRECTNESS, _B.CHECKER_VERDICT, source=_RUN),
    _m("invalid_actions", _L.CORRECTNESS, _B.CHECKER_VERDICT, source=_RUN),
    _m("failures_by_class", _L.CORRECTNESS, _B.CHECKER_VERDICT, source=_RUN),
    _m("open_obligations", _L.CORRECTNESS, _B.GOAL_COUNT, source=_RUN),
    _m("unwanted_axioms", _L.CORRECTNESS, _B.CHECKER_VERDICT),
    # Fortschritt
    _m("verified_progress", _L.PROGRESS, _B.CHECKER_VERDICT, source=_RUN),
    _m("verified_subgoals", _L.PROGRESS, _B.CHECKER_VERDICT),
    _m("value_estimate", _L.PROGRESS, _B.MODEL_ESTIMATE, source=_RUN),
    _m("reusable_lemmas", _L.PROGRESS, _B.CHECKER_VERDICT),
    # Kosten
    _m("time_to_proof", _L.COST, _B.MEASUREMENT, source=_RUN),
    _m("time_to_first_valid_lemma", _L.COST, _B.MEASUREMENT, source=_RUN),
    _m("cpu_seconds", _L.COST, _B.MEASUREMENT, source=_RUN),
    _m("gpu_seconds", _L.COST, _B.MEASUREMENT, source=_RUN),
    _m("tokens", _L.COST, _B.MEASUREMENT, source=_RUN),
    _m("unmeasured_token_counts", _L.COST, _B.EVENT_COUNT, source=_RUN),
    _m("cost", _L.COST, _B.MEASUREMENT, source=_RUN),
    _m("usage_by_agent", _L.COST, _B.MEASUREMENT, source=_RUN),
    _m("peak_memory", _L.COST, _B.MEASUREMENT, source=_RUN),
    _m("model_calls", _L.COST, _B.EVENT_COUNT),
    # Suchverhalten
    _m("proof_attempts", _L.SEARCH_BEHAVIOUR, _B.EVENT_COUNT, source=_RUN),
    _m("branches", _L.SEARCH_BEHAVIOUR, _B.EVENT_COUNT, source=_RUN),
    _m("repeats", _L.SEARCH_BEHAVIOUR, _B.EVENT_COUNT, source=_RUN),
    _m("agents", _L.SEARCH_BEHAVIOUR, _B.EVENT_COUNT, source=_RUN),
    _m("depth", _L.SEARCH_BEHAVIOUR, _B.EVENT_COUNT),
    _m("backtracks", _L.SEARCH_BEHAVIOUR, _B.EVENT_COUNT),
    _m("strategy_diversity", _L.SEARCH_BEHAVIOUR, _B.EVENT_COUNT),
    _m("stop_reason", _L.SEARCH_BEHAVIOUR, _B.EVENT_COUNT),
    # Wissensgewinn
    _m("verified_new_lemmas", _L.KNOWLEDGE_GAIN, _B.CHECKER_VERDICT, source=_RUN),
    _m("checked_counterexamples", _L.KNOWLEDGE_GAIN, _B.CHECKER_VERDICT),
    _m("reused_methods", _L.KNOWLEDGE_GAIN, _B.EVENT_COUNT),
    # Beweisqualität
    _m("proof_length", _L.PROOF_QUALITY, _B.MEASUREMENT),
    _m("readability", _L.PROOF_QUALITY, _B.JUDGMENT),
    _m("computational_effort", _L.PROOF_QUALITY, _B.MEASUREMENT),
    _m("elegance", _L.PROOF_QUALITY, _B.JUDGMENT),
    _m("diversity", _L.PROOF_QUALITY, _B.MEASUREMENT),
    # Generalisierung
    _m("success_on_variants", _L.GENERALISATION, _B.BENCHMARK),
    _m("transfer_between_classes", _L.GENERALISATION, _B.BENCHMARK),
    _m("ood_robustness", _L.GENERALISATION, _B.BENCHMARK),
)

BY_NAME: Mapping[str, MetricDefinition] = {m.name: m for m in CATALOG}
if len(BY_NAME) != len(CATALOG):  # pragma: no cover - guards edits of the catalog
    raise RuntimeError("metric names in CATALOG must be unique")

RUN_METRIC_FIELDS: Mapping[str, str] = {
    "verified_proofs": "formal_success",
    "checks": "checks",
    "failed_checks": "invalid_actions",
    "failures_by_class": "failures_by_class",
    "open_obligations": "open_obligations",
    "verified_progress": "verified_progress",
    "estimated_solvability": "value_estimate",
    "time_to_proof_seconds": "time_to_proof",
    "time_to_first_valid_lemma_seconds": "time_to_first_valid_lemma",
    "cpu_seconds": "cpu_seconds",
    "gpu_seconds": "gpu_seconds",
    "tokens_used": "tokens",
    "calls_without_token_count": "unmeasured_token_counts",
    "attempts_without_token_count": "unmeasured_token_counts",
    "cost": "cost",
    "usage_by_agent": "usage_by_agent",
    "peak_memory_bytes": "peak_memory",
    "proof_attempts": "proof_attempts",
    "search_branches": "branches",
    "retries": "repeats",
    "agents_active": "agents",
    "agents_completed": "agents",
    "verified_lemmas": "verified_new_lemmas",
}
"""Field of ``RunMetrics`` to the catalog metric it measures."""


def group_run_metrics(metrics: RunMetrics) -> dict[MetricLevel, dict[str, object]]:
    """The fields of ``metrics`` by level; every level is present, possibly empty."""
    grouped: dict[MetricLevel, dict[str, object]] = {level: {} for level in MetricLevel}
    for field, metric in RUN_METRIC_FIELDS.items():
        grouped[BY_NAME[metric].level][field] = getattr(metrics, field)
    return grouped


__all__ = [
    "BY_NAME",
    "CATALOG",
    "RUN_METRIC_FIELDS",
    "Basis",
    "MetricDefinition",
    "MetricKind",
    "MetricLevel",
    "group_run_metrics",
]
