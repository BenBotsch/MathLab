"""Comparison reports over repeated seeds (ARCH §16.4, last point; F-11.12).

A single benchmark run says little about whether one configuration beats another: model
sampling, search order and timing vary. A comparison therefore repeats each configuration with
several seeds and reports the spread and a confidence interval, never a bare difference.

Rules:

* Each side is a set of ``SeededReport`` with distinct seeds, at least two per side, so a
  sample standard deviation exists. All reports share one budget (UI §12.2); otherwise
  ``BudgetMismatchError``.
* ``MetricSummary`` holds the seed count, mean, sample standard deviation (``n - 1``) and a
  two-sided Student t interval for the mean.
* The difference ``a - b`` uses Welch's interval (unequal variances, Welch-Satterthwaite degrees
  of freedom). Seeds are not paired, because the same seed does not reproduce the same run
  across configurations.
* ``ComparisonReport`` cannot be built without seed counts and intervals: all fields are
  required and validated, so no comparison report exists without them (F-11.12).
* If every seed gives the same value the interval collapses to the mean; this is reported, not
  hidden, since it usually means too few or too coarse problems.

Seeds do not cover the choice of the problems. ``compare_tasks`` (F-12.17) does: it takes two
configurations measured on the same tasks and applies the exact McNemar test. Only tasks solved by
one side alone count. If neither side were better, each of them would fall to either side with
probability 1/2, so the p-value is a binomial tail and holds for any number of tasks. The test
treats the tasks as independent draws; near variants among them make it too confident.

The t quantile is computed in pure Python from the regularized incomplete beta function, so no
statistics library is needed.
"""

from collections.abc import Callable, Mapping, Sequence
from math import comb, exp, lgamma, log, sqrt
from statistics import fmean, stdev
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mathlab.benchmarks.benchmark_metrics import BenchmarkReport, BudgetMismatchError


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class SeededReport(_Frozen):
    """The benchmark report of one repetition with its seed."""

    seed: int
    report: BenchmarkReport


class MetricSummary(_Frozen):
    """Spread and confidence interval of one metric over ``seeds`` repetitions."""

    seeds: int = Field(ge=2)
    mean: float
    std: float = Field(ge=0)
    ci_low: float
    ci_high: float

    @model_validator(mode="after")
    def _check(self) -> Self:
        if not self.ci_low <= self.mean <= self.ci_high:
            raise ValueError("the confidence interval must contain the mean")
        return self


class ComparisonReport(_Frozen):
    """Configuration ``a`` against ``b`` on one metric, with seeds and intervals."""

    metric: str = Field(min_length=1)
    confidence: float = Field(gt=0, lt=1)
    a: MetricSummary
    b: MetricSummary
    difference_mean: float
    difference_ci_low: float
    difference_ci_high: float

    @property
    def significant(self) -> bool:
        """The difference interval excludes zero."""
        return self.difference_ci_low > 0 or self.difference_ci_high < 0


class TaskComparison(_Frozen):
    """Configuration ``a`` against ``b`` task by task, with the exact McNemar test."""

    method: Literal["exact_mcnemar"] = "exact_mcnemar"
    confidence: float = Field(gt=0, lt=1)
    tasks: int = Field(ge=0)
    only_a: int = Field(ge=0)
    """Tasks solved by ``a`` alone."""
    only_b: int = Field(ge=0)
    """Tasks solved by ``b`` alone."""
    p_value: float = Field(ge=0, le=1)
    """Two-sided: chance of a split at least this uneven if neither side were better."""

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.only_a + self.only_b > self.tasks:
            raise ValueError("more differing tasks than tasks")
        return self

    @property
    def a_is_better(self) -> bool:
        """``a`` solves more tasks, and by more than chance explains."""
        return self.only_a > self.only_b and self.p_value < 1 - self.confidence


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction of the incomplete beta function (modified Lentz)."""
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1, a - 1
    c, d = 1.0, 1 - qab * x / qap
    d = 1 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        for aa in (
            m * (b - m) * x / ((qam + m2) * (a + m2)),
            -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2)),
        ):
            d = 1 + aa * d
            d = 1 / (d if abs(d) > tiny else tiny)
            c = 1 + aa / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1) < 1e-15:
            break
    return h


def _betainc(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta function I_x(a, b)."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = exp(lgamma(a + b) - lgamma(a) - lgamma(b) + a * log(x) + b * log(1 - x))
    if x < (a + 1) / (a + b + 2):
        return front * _betacf(a, b, x) / a
    return 1 - front * _betacf(b, a, 1 - x) / b


def _t_cdf(t: float, df: float) -> float:
    tail = 0.5 * _betainc(df / 2, 0.5, df / (df + t * t))
    return 1 - tail if t >= 0 else tail


def t_quantile(p: float, df: float) -> float:
    """The ``p`` quantile of Student's t distribution with ``df`` degrees of freedom.

    Raises:
        ValueError: If ``p`` is not in (0, 1) or ``df`` is not positive.
    """
    if not 0 < p < 1 or df <= 0:
        raise ValueError(f"need 0 < p < 1 and df > 0, got p={p}, df={df}")
    lo, hi = -1e6, 1e6
    for _ in range(200):
        mid = (lo + hi) / 2
        if _t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def summarize(values: Sequence[float], confidence: float = 0.95) -> MetricSummary:
    """Mean, sample standard deviation and t interval of ``values``.

    Raises:
        ValueError: With fewer than two values or ``confidence`` outside (0, 1).
    """
    if len(values) < 2:
        raise ValueError(f"need at least two seeds, got {len(values)}")
    if not 0 < confidence < 1:
        raise ValueError(f"confidence must be in (0, 1), got {confidence}")
    mean, std = fmean(values), stdev(values)
    half = t_quantile((1 + confidence) / 2, len(values) - 1) * std / sqrt(len(values))
    return MetricSummary(
        seeds=len(values), mean=mean, std=std, ci_low=mean - half, ci_high=mean + half
    )


def metric_success_rate(report: BenchmarkReport) -> float:
    return report.success_rate


def metric_pass_at(k: int) -> Callable[[BenchmarkReport], float]:
    """The ``Pass@k`` metric; a report without ``k`` raises ``KeyError``."""

    def metric(report: BenchmarkReport) -> float:
        return report.pass_at_k[k]

    return metric


def compare(
    a: Sequence[SeededReport],
    b: Sequence[SeededReport],
    *,
    metric: str = "success_rate",
    value: Callable[[BenchmarkReport], float] = metric_success_rate,
    confidence: float = 0.95,
) -> ComparisonReport:
    """Compares two configurations over their seeds; see the module docstring.

    Args:
        a: Repetitions of the first configuration.
        b: Repetitions of the second configuration.
        metric: Name of the metric in the report, e.g. ``success_rate`` or ``pass@1``.
        value: Extracts the metric from a report.
        confidence: Level of all intervals.

    Raises:
        ValueError: With fewer than two seeds per side or a repeated seed.
        BudgetMismatchError: If the reports were run under different budgets.
    """
    for name, side in (("a", a), ("b", b)):
        seeds = [s.seed for s in side]
        if len(set(seeds)) != len(seeds):
            raise ValueError(f"side {name} repeats a seed: {sorted(seeds)}")
    budgets = {s.report.budget for s in (*a, *b)}
    if len(budgets) > 1:
        raise BudgetMismatchError("reports of a comparison must share one budget")
    va, vb = [value(s.report) for s in a], [value(s.report) for s in b]
    sa, sb = summarize(va, confidence), summarize(vb, confidence)
    diff = sa.mean - sb.mean
    ea, eb = sa.std**2 / sa.seeds, sb.std**2 / sb.seeds
    se = sqrt(ea + eb)
    if se == 0:
        half = 0.0
    else:
        df = (ea + eb) ** 2 / (ea**2 / (sa.seeds - 1) + eb**2 / (sb.seeds - 1))
        half = t_quantile((1 + confidence) / 2, df) * se
    return ComparisonReport(
        metric=metric,
        confidence=confidence,
        a=sa,
        b=sb,
        difference_mean=diff,
        difference_ci_low=diff - half,
        difference_ci_high=diff + half,
    )


def compare_tasks(
    a: Mapping[str, bool], b: Mapping[str, bool], *, confidence: float = 0.95
) -> TaskComparison:
    """Compares two configurations on the same tasks; see the module docstring.

    Args:
        a: Solved or not per task, first configuration.
        b: The same for the second configuration.
        confidence: One minus the significance level.

    Raises:
        ValueError: The tasks differ.
    """
    if set(a) != set(b):
        raise ValueError("both sides must be measured on the same tasks")
    only_a = sum(solved and not b[task] for task, solved in a.items())
    only_b = sum(solved and not a[task] for task, solved in b.items())
    differing = only_a + only_b
    tail = sum(comb(differing, k) for k in range(min(only_a, only_b) + 1))
    return TaskComparison(
        confidence=confidence,
        tasks=len(a),
        only_a=only_a,
        only_b=only_b,
        p_value=min(1.0, 2 * tail / 2**differing),
    )


__all__ = [
    "ComparisonReport",
    "MetricSummary",
    "SeededReport",
    "TaskComparison",
    "compare",
    "compare_tasks",
    "metric_pass_at",
    "metric_success_rate",
    "summarize",
    "t_quantile",
]
