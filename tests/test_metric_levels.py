"""Metric levels of ARCH §10.1 (F-12.01)."""

import pytest
from pydantic import ValidationError

from mathlab.metric_levels import (
    BY_NAME,
    CATALOG,
    RUN_METRIC_FIELDS,
    Basis,
    MetricDefinition,
    MetricKind,
    MetricLevel,
    group_run_metrics,
)
from mathlab.run_metrics import RunMetrics


def test_every_metric_belongs_to_exactly_one_level_and_is_hard_or_soft() -> None:
    names = [m.name for m in CATALOG]
    assert len(names) == len(set(names))
    assert {m.level for m in CATALOG} == set(MetricLevel)
    assert all(isinstance(m.kind, MetricKind) for m in CATALOG)


def test_estimates_and_judgments_are_soft_and_checker_facts_hard() -> None:
    soft = {m.name for m in CATALOG if m.kind is MetricKind.SOFT}
    assert soft == {"value_estimate", "readability", "elegance"}
    assert BY_NAME["formal_success"].kind is MetricKind.HARD
    assert BY_NAME["unwanted_axioms"].kind is MetricKind.HARD


@pytest.mark.parametrize(
    ("kind", "basis"),
    [
        (MetricKind.HARD, {Basis.MODEL_ESTIMATE}),
        (MetricKind.SOFT, {Basis.CHECKER_VERDICT}),
    ],
)
def test_kind_must_match_the_basis(kind: MetricKind, basis: set[Basis]) -> None:
    with pytest.raises(ValidationError):
        MetricDefinition(name="x", level=MetricLevel.COST, kind=kind, basis=frozenset(basis))


def test_progress_from_the_number_of_subgoals_is_refused() -> None:
    with pytest.raises(ValidationError, match="number of goals"):
        MetricDefinition(
            name="subgoal_progress",
            level=MetricLevel.PROGRESS,
            kind=MetricKind.HARD,
            basis=frozenset({Basis.GOAL_COUNT, Basis.CHECKER_VERDICT}),
        )
    assert all(Basis.GOAL_COUNT not in m.basis for m in CATALOG if m.level is MetricLevel.PROGRESS)
    # Open obligations are counted, but as a correctness metric, not as progress.
    assert BY_NAME["open_obligations"].level is MetricLevel.CORRECTNESS


def test_every_run_metric_field_is_assigned_to_a_catalog_metric() -> None:
    assert set(RUN_METRIC_FIELDS) == set(RunMetrics.model_fields)
    assert {BY_NAME[m].source for m in RUN_METRIC_FIELDS.values()} == {"RunMetrics"}
    measured = {m.name for m in CATALOG if m.source == "RunMetrics"}
    assert measured == set(RUN_METRIC_FIELDS.values())


def test_run_metrics_are_grouped_by_level() -> None:
    metrics = RunMetrics(verified_proofs=1, open_obligations=3, tokens_used=40, verified_lemmas=2)
    grouped = group_run_metrics(metrics)
    assert set(grouped) == set(MetricLevel)
    assert grouped[MetricLevel.CORRECTNESS]["verified_proofs"] == 1
    assert grouped[MetricLevel.CORRECTNESS]["open_obligations"] == 3
    assert grouped[MetricLevel.COST]["tokens_used"] == 40
    assert grouped[MetricLevel.KNOWLEDGE_GAIN] == {"verified_lemmas": 2}
    assert grouped[MetricLevel.PROGRESS] == {
        "verified_progress": 0.0,
        "estimated_solvability": None,
    }
    assert grouped[MetricLevel.GENERALISATION] == {}
    fields = [f for level in grouped.values() for f in level]
    assert sorted(fields) == sorted(RunMetrics.model_fields)
