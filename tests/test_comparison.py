"""Comparison reports over repeated seeds (F-11.12)."""

import pytest
from pydantic import ValidationError

from mathlab.benchmarks.benchmark_metrics import BenchmarkReport, BudgetMismatchError, Cost
from mathlab.benchmarks.comparison import (
    ComparisonReport,
    SeededReport,
    TaskComparison,
    compare,
    compare_tasks,
    metric_pass_at,
    summarize,
    t_quantile,
)
from mathlab.core.attempt_protocol import AttemptBudget

BUDGET = AttemptBudget(model_calls=2, tokens=None, runtime_seconds=60)


def _seeded(seed: int, solved: int, budget: AttemptBudget = BUDGET) -> SeededReport:
    return SeededReport(
        seed=seed,
        report=BenchmarkReport(
            budget=budget,
            problems=10,
            samples=10,
            solved_problems=solved,
            pass_at_k={1: solved / 10},
            times_to_proof_seconds=(),
            censored_runtimes_seconds=(),
            total_cost=Cost(model_calls=10, tokens=None, runtime_seconds=1),
            cost_per_proof=None,
            failures_by_class={},
        ),
    )


@pytest.mark.parametrize(
    ("p", "df", "expected"),
    [(0.975, 1, 12.7062), (0.975, 4, 2.7764), (0.975, 30, 2.0423), (0.95, 9, 1.8331)],
)
def test_t_quantile_matches_tables(p: float, df: float, expected: float) -> None:
    assert t_quantile(p, df) == pytest.approx(expected, abs=1e-4)
    assert t_quantile(1 - p, df) == pytest.approx(-expected, abs=1e-4)


def test_summary_reports_seeds_spread_and_interval() -> None:
    s = summarize([0.4, 0.5, 0.6])
    assert s.seeds == 3 and s.mean == pytest.approx(0.5) and s.std == pytest.approx(0.1)
    half = 4.3027 * 0.1 / 3**0.5
    assert (s.ci_low, s.ci_high) == pytest.approx((0.5 - half, 0.5 + half), abs=1e-4)
    with pytest.raises(ValueError, match="two seeds"):
        summarize([0.5])
    with pytest.raises(ValueError, match="confidence"):
        summarize([0.4, 0.5], confidence=1)


def test_compare_reports_difference_with_welch_interval() -> None:
    better = [_seeded(s, n) for s, n in enumerate((8, 9, 8, 9))]
    worse = [_seeded(s, n) for s, n in enumerate((4, 5, 6, 5))]
    result = compare(better, worse)
    assert result.a.seeds == result.b.seeds == 4
    assert result.difference_mean == pytest.approx(0.35)
    assert result.difference_ci_low > 0 and result.significant

    noisy = [_seeded(s, n) for s, n in enumerate((2, 9, 5, 7))]
    assert not compare(noisy, worse).significant

    by_pass = compare(better, worse, metric="pass@1", value=metric_pass_at(1))
    assert by_pass.metric == "pass@1" and by_pass.difference_mean == pytest.approx(0.35)


def test_constant_values_collapse_the_interval() -> None:
    same = [_seeded(s, 5) for s in range(3)]
    result = compare(same, same)
    assert (result.difference_ci_low, result.difference_ci_high) == (0.0, 0.0)
    assert result.a.ci_low == result.a.ci_high == 0.5


def test_compare_rejects_missing_seeds_repeats_and_budget_mismatch() -> None:
    two = [_seeded(0, 5), _seeded(1, 6)]
    with pytest.raises(ValueError, match="two seeds"):
        compare([_seeded(0, 5)], two)
    with pytest.raises(ValueError, match="repeats a seed"):
        compare([_seeded(0, 5), _seeded(0, 6)], two)
    other = AttemptBudget(model_calls=3, tokens=None, runtime_seconds=60)
    with pytest.raises(BudgetMismatchError):
        compare([_seeded(0, 5, other), _seeded(1, 6, other)], two)


def test_no_comparison_report_without_seed_count_and_interval() -> None:
    result = compare([_seeded(0, 5), _seeded(1, 6)], [_seeded(0, 4), _seeded(1, 5)])
    data = result.model_dump()
    for path in (("a", "seeds"), ("b", "ci_low"), ("difference_ci_high",)):
        broken = {**data, path[0]: {**data[path[0]]}} if len(path) == 2 else dict(data)
        target = broken[path[0]] if len(path) == 2 else broken
        del target[path[-1]]
        with pytest.raises(ValidationError):
            ComparisonReport.model_validate(broken)
    one_seed = {**data, "a": {**data["a"], "seeds": 1}}
    with pytest.raises(ValidationError):
        ComparisonReport.model_validate(one_seed)


def _split(only_a: int, only_b: int, both: int = 0) -> tuple[dict[str, bool], dict[str, bool]]:
    a = [True] * only_a + [False] * only_b + [True] * both
    b = [False] * only_a + [True] * only_b + [True] * both
    return {str(n): s for n, s in enumerate(a)}, {str(n): s for n, s in enumerate(b)}


@pytest.mark.parametrize(
    ("only_a", "only_b", "p_value", "better"),
    [
        (0, 0, 1.0, False),
        (1, 0, 1.0, False),
        (5, 0, 0.0625, False),
        (6, 0, 0.03125, True),
        (8, 1, 0.0390625, True),
        (7, 1, 0.0703125, False),
        (0, 6, 0.03125, False),
        (3, 3, 1.0, False),
    ],
)
def test_exact_mcnemar_counts_only_differing_tasks(
    only_a: int, only_b: int, p_value: float, better: bool
) -> None:
    for both in (0, 50):
        result = compare_tasks(*_split(only_a, only_b, both))
        assert (result.tasks, result.only_a, result.only_b) == (
            only_a + only_b + both,
            only_a,
            only_b,
        )
        assert result.p_value == pytest.approx(p_value)
        assert result.a_is_better is better


def test_task_comparison_needs_the_same_tasks_and_consistent_counts() -> None:
    with pytest.raises(ValueError, match="same tasks"):
        compare_tasks({"a": True}, {"b": True})
    with pytest.raises(ValidationError, match="more differing tasks"):
        TaskComparison(confidence=0.95, tasks=1, only_a=1, only_b=1, p_value=1)
    assert not compare_tasks(*_split(6, 0), confidence=0.99).a_is_better
