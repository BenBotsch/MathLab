"""Stored measurements for the Model and Benchmark Laboratory (UI §2.1, §13.3; ARCH §14.1; F-21.06).

The laboratory starts no measurement. It reads what was measured before and compares two of them:

* ``ABLATION`` and ``STRATEGY``: the ``EvaluationRun`` documents under ``benchmarks/reports``. A
  prompt variant measured as an ``EvaluationRun`` is read the same way.
* ``TRAINING``: the reward variants of F-12.05 and F-12.19, one policy trained per seed. They are
  judged by the Lean verdicts recorded in the dataset, not by a new check.
* ``MODEL``: the entries of the model registry (F-12.13).

Two measurements of one kind are comparable if both were repeated with at least two seeds on the
same tasks under the same budget. ``Configuration.group`` is equal exactly for those. Models may
differ in their training tasks. A budget without runtime marks recorded verdicts that were replayed;
two dataset versions may hold different verdicts for the same task. The
numbers of a comparison come from ``mathlab.benchmarks.comparison.compare`` (F-11.12). Its intervals
cover the spread between seeds only, not the choice of the tasks.
"""

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from hashlib import sha256
from pathlib import Path
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, TypeAdapter

from mathlab.benchmarks.benchmark_metrics import BenchmarkReport, Cost
from mathlab.benchmarks.comparison import (
    ComparisonReport,
    MetricSummary,
    SeededReport,
    compare,
    metric_success_rate,
    summarize,
)
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.entities import EvaluationRun
from mathlab.model_registry import RegisteredModel

MIN_SEEDS = 2


class ConfigurationKind(StrEnum):
    MODEL = "MODEL"
    STRATEGY = "STRATEGY"
    ABLATION = "ABLATION"
    TRAINING = "TRAINING"


EVALUATION_RUNS = {
    "ablations-m4": ConfigurationKind.ABLATION,
    "strategy-comparison-m2": ConfigurationKind.STRATEGY,
}
"""Directories whose JSON files are one ``EvaluationRun`` each."""
REWARD_REPORTS = ("reward-ablations-m4", "reward-default-m4")
"""Directories whose ``report*.json`` files are an ``AblationReport`` of ``reward_ablations``."""


class UnknownConfigurationError(LookupError):
    """No stored measurement has this ID."""


class NotComparableError(ValueError):
    """The two measurements cannot be compared with intervals; the message says why."""


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class MeasuredRun(_Frozen):
    """One repetition."""

    seed: int | None
    """``None`` if the measurement recorded no seed."""
    problems: int
    solved: int
    success_rate: float


class Configuration(_Frozen):
    """One measured configuration."""

    id: str
    kind: ConfigurationKind
    name: str
    description: str | None
    source: str
    """The report file or the evaluation run the numbers come from."""
    benchmark: str
    budget: AttemptBudget
    runs: tuple[MeasuredRun, ...] = Field(min_length=1)
    spread: MetricSummary | None
    """Success rate over the seeds; ``None`` with fewer than two."""
    cost_per_run: Cost | None
    """Mean over the runs; ``None`` if no resources were measured."""
    code_commit: str | None
    settings: dict[str, str]
    """What sets the configuration apart, for display."""
    group: str | None
    """Equal for comparable measurements; ``None`` if it was not repeated."""
    active: bool = False
    """The model in use of its registry."""


class LaboratoryComparison(_Frozen):
    """Configuration ``a`` against ``b``."""

    a: Configuration
    b: Configuration
    budget: AttemptBudget
    report: ComparisonReport
    significant: bool
    """The interval of the difference excludes zero."""


class ModelSource(Protocol):
    """The reading side of ``PostgresModelRegistry``."""

    def models(self) -> list[RegisteredModel]: ...

    def active_ids(self) -> set[UUID]: ...


@dataclass(frozen=True)
class _Measurement:
    configuration: Configuration
    repeats: tuple[SeededReport, ...]


class _SeedResult(BaseModel):
    """The part of ``reward_ablations.SeedResult`` needed here; that module needs numpy."""

    seed: int
    solved: int


class _RewardVariant(BaseModel):
    reward: dict[str, JsonValue]
    seeds: tuple[_SeedResult, ...]


class _RewardReport(BaseModel):
    dataset: str
    code_commit: str
    steps: int
    test_tasks: int
    settings: dict[str, JsonValue]
    variants: dict[str, _RewardVariant]


_SEEDED = TypeAdapter(tuple[SeededReport, ...])


def _flat(values: Mapping[str, JsonValue], prefix: str = "") -> dict[str, str]:
    """``values`` as text, nested objects under dotted names, without empty entries."""
    flat: dict[str, str] = {}
    for name, value in values.items():
        if isinstance(value, dict):
            flat |= _flat(value, f"{prefix}{name}.")
        elif isinstance(value, list):
            if value:
                flat[prefix + name] = ", ".join(map(str, value))
        elif isinstance(value, bool):
            flat[prefix + name] = str(value).lower()
        elif value is not None:
            flat[prefix + name] = str(value)
    return flat


def _mean_cost(reports: Sequence[BenchmarkReport]) -> Cost | None:
    costs = [r.total_cost for r in reports]
    if not any(c.model_calls or c.tokens or c.runtime_seconds for c in costs):
        return None  # replayed verdicts, nothing was spent or measured
    tokens = [c.tokens for c in costs if c.tokens is not None]
    return Cost(
        model_calls=sum(c.model_calls for c in costs) / len(costs),
        tokens=sum(tokens) / len(costs) if len(tokens) == len(costs) else None,
        runtime_seconds=sum(c.runtime_seconds for c in costs) / len(costs),
    )


def _seeded(repeats: Iterable[SeededReport]) -> list[tuple[int | None, BenchmarkReport]]:
    return [(r.seed, r.report) for r in repeats]


def _measurement(
    *,
    id: str,
    kind: ConfigurationKind,
    name: str,
    source: str,
    benchmark: str,
    tasks: str,
    settings: dict[str, str],
    runs: Sequence[tuple[int | None, BenchmarkReport]],
    description: str | None = None,
    code_commit: str | None = None,
    active: bool = False,
) -> _Measurement:
    """``runs`` holds seed and report of every repetition; ``tasks`` identifies the task set."""
    if not runs:
        raise ValueError(f"{source} holds no result")
    reports = [report for _, report in runs]
    repeats = tuple(SeededReport(seed=s, report=r) for s, r in runs if s is not None)
    budget = reports[0].budget
    repeated = len(repeats) >= MIN_SEEDS
    key = json.dumps([kind, tasks, budget.model_dump(mode="json")])
    return _Measurement(
        configuration=Configuration(
            id=id,
            kind=kind,
            name=name,
            description=description,
            source=source,
            benchmark=benchmark,
            budget=budget,
            runs=tuple(
                MeasuredRun(
                    seed=seed,
                    problems=report.problems,
                    solved=report.solved_problems,
                    success_rate=report.success_rate,
                )
                for seed, report in runs
            ),
            spread=summarize([metric_success_rate(r) for r in reports]) if repeated else None,
            cost_per_run=_mean_cost(reports),
            code_commit=code_commit,
            settings=settings,
            group=sha256(key.encode()).hexdigest() if repeated else None,
            active=active,
        ),
        repeats=repeats,
    )


def _evaluation_run(path: Path, kind: ConfigurationKind) -> _Measurement:
    run = EvaluationRun.model_validate_json(path.read_bytes())
    shown = dict(run.configuration)
    tasks = shown.pop("tasks", None)
    for elsewhere in ("budget", "seeds", "samples"):
        shown.pop(elsewhere, None)
    variant = shown.pop("variant", None)
    if isinstance(variant, dict):
        shown = {**variant, **shown}
    name, description = shown.pop("name", path.stem), shown.pop("description", None)
    runs: list[tuple[int | None, BenchmarkReport]]
    if "seeds" in run.metrics:
        runs = _seeded(_SEEDED.validate_python(run.metrics["seeds"]))
    else:
        runs = [(None, BenchmarkReport.model_validate(run.metrics))]
    return _measurement(
        id=f"{path.parent.name}/{path.stem}",
        kind=kind,
        name=str(name),
        description=None if description is None else str(description),
        source=f"benchmarks/reports/{path.parent.name}/{path.name}",
        benchmark=f"{run.benchmark_id} {run.benchmark_version}",
        tasks=json.dumps(
            [
                run.benchmark_id,
                run.benchmark_version,
                sorted(map(str, tasks)) if isinstance(tasks, list) else tasks,
            ]
        ),
        settings=_flat(shown),
        runs=runs,
    )


def _reward_variants(path: Path) -> Iterable[_Measurement]:
    stored = _RewardReport.model_validate_json(path.read_bytes())
    # One model call stands for one step of the episode, as in ``reward_ablations``.
    budget = AttemptBudget(model_calls=stored.steps, tokens=None, runtime_seconds=0)
    for name, variant in stored.variants.items():
        runs = [
            (
                result.seed,
                BenchmarkReport(
                    budget=budget,
                    problems=stored.test_tasks,
                    samples=stored.test_tasks,
                    solved_problems=result.solved,
                    pass_at_k={1: result.solved / stored.test_tasks},
                    times_to_proof_seconds=(),
                    censored_runtimes_seconds=(),
                    total_cost=Cost(model_calls=0, tokens=None, runtime_seconds=0),
                    cost_per_proof=None,
                    failures_by_class={},
                ),
            )
            for result in variant.seeds
        ]
        reward = {k: v for k, v in variant.reward.items() if k not in ("version", "content_hash")}
        yield _measurement(
            id=f"{path.parent.name}/{path.stem}/{name}",
            kind=ConfigurationKind.TRAINING,
            name=f"{name}, {stored.settings.get('iterations')} iterations ({path.parent.name})",
            source=f"benchmarks/reports/{path.parent.name}/{path.name}",
            benchmark="recorded tactics, test split",
            tasks=stored.dataset,
            settings=_flat({"training": stored.settings, "reward": reward}),
            runs=runs,
            code_commit=stored.code_commit,
        )


def _registered(model: RegisteredModel, active: bool) -> _Measurement:
    evaluation = model.evaluation
    # The split hash also covers the training tasks, which differ between model versions.
    tasks = evaluation.test_split_hash
    if evaluation.outcomes is not None:
        tasks = json.dumps(sorted(evaluation.outcomes))
    own_split = evaluation.test_split_hash == model.split_hash
    # Nested parameters are the training record, which the registry entry keeps for tracing.
    shown = {k: v for k, v in model.parameters.items() if not isinstance(v, dict) and k != "seeds"}
    return _measurement(
        id=f"models/{model.model_id}",
        kind=ConfigurationKind.MODEL,
        name=f"{model.name} {model.model_version}",
        source=f"evaluation run {evaluation.evaluation_run_id}",
        benchmark=f"{model.split_name} v{model.split_version}, test split"
        if own_split
        else f"test split {evaluation.test_split_hash}",
        tasks=tasks,
        settings={
            "registry": model.registry,
            "provider": model.provider,
            "training_split": f"{model.split_name} v{model.split_version}",
        }
        | _flat(shown),
        runs=_seeded(evaluation.repeats) or [(None, evaluation.report)],
        code_commit=model.code_commit,
        active=active,
    )


@dataclass(frozen=True)
class Laboratory:
    """Reads measurements from ``reports`` and, if given, the model registry.

    A missing directory holds no measurements: an installation without the repository only shows
    its registry.
    """

    reports: Path
    models: ModelSource | None = None

    def _measurements(self) -> list[_Measurement]:
        found: list[_Measurement] = []
        if self.models is not None:
            active = self.models.active_ids()
            found += [_registered(m, m.model_id in active) for m in self.models.models()]
        for directory, kind in EVALUATION_RUNS.items():
            paths = sorted((self.reports / directory).glob("*.json"))
            found += [_evaluation_run(path, kind) for path in paths]
        for directory in REWARD_REPORTS:
            for path in sorted((self.reports / directory).glob("report*.json")):
                found += _reward_variants(path)
        return found

    def configurations(self) -> list[Configuration]:
        """Every stored measurement, also those that cannot be compared."""
        return [m.configuration for m in self._measurements()]

    def compare(self, a: str, b: str) -> LaboratoryComparison:
        """The success rate of ``a`` against that of ``b`` with 95% intervals.

        Raises:
            UnknownConfigurationError: An ID is not stored.
            NotComparableError: Same configuration twice, no repeated seeds, or another kind,
                task set or budget.
        """
        if a == b:
            raise NotComparableError("choose two different configurations")
        stored = {m.configuration.id: m for m in self._measurements()}
        for wanted in (a, b):
            if wanted not in stored:
                raise UnknownConfigurationError(f"no measurement {wanted!r}")
        left, right = stored[a], stored[b]
        for side in (left.configuration, right.configuration):
            if side.group is None:
                raise NotComparableError(
                    f"{side.name} was not repeated with at least {MIN_SEEDS} seeds,"
                    " so it has no confidence interval"
                )
        if left.configuration.budget != right.configuration.budget:
            raise NotComparableError("the configurations were measured under different budgets")
        if left.configuration.group != right.configuration.group:
            raise NotComparableError("the configurations were measured on different tasks")
        report = compare(left.repeats, right.repeats)
        return LaboratoryComparison(
            a=left.configuration,
            b=right.configuration,
            budget=left.configuration.budget,
            report=report,
            significant=report.significant,
        )


__all__ = [
    "Configuration",
    "ConfigurationKind",
    "Laboratory",
    "LaboratoryComparison",
    "MeasuredRun",
    "ModelSource",
    "NotComparableError",
    "UnknownConfigurationError",
]
