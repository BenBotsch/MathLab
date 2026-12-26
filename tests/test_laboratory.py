"""Model and Benchmark Laboratory: stored measurements and their comparison (F-21.06)."""

import json
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from mathlab.api import create_app
from mathlab.benchmarks.benchmark_metrics import BenchmarkReport, Cost
from mathlab.benchmarks.comparison import ComparisonReport, SeededReport
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.laboratory import (
    ConfigurationKind,
    Laboratory,
    NotComparableError,
    UnknownConfigurationError,
)
from mathlab.model_registry import ModelEvaluation, RegisteredModel
from mathlab.problems.golden import REPO_ROOT
from mathlab.problems.leakage import DatasetSplit, SplitStrategy
from mathlab.testing.events import T0

REPORTS = REPO_ROOT / "benchmarks" / "reports"
STORED = Laboratory(REPORTS)
BUDGET = AttemptBudget(model_calls=2, tokens=None, runtime_seconds=60)
SPLIT = DatasetSplit.create(
    name="m4", strategy=SplitStrategy.FAMILY, train=["a"], test=[f"b{n}" for n in range(10)]
)


def report(solved: int, budget: AttemptBudget = BUDGET, tokens: float | None = 10) -> Any:
    return BenchmarkReport(
        budget=budget,
        problems=10,
        samples=10,
        solved_problems=solved,
        pass_at_k={1: solved / 10},
        times_to_proof_seconds=(),
        censored_runtimes_seconds=(),
        total_cost=Cost(model_calls=solved, tokens=tokens, runtime_seconds=4),
        cost_per_proof=None,
        failures_by_class={},
    )


def model(*solved: int, budget: AttemptBudget = BUDGET, split_hash: str = "") -> RegisteredModel:
    """A registry entry with one repetition per number; a single one is not repeated."""
    repeats = tuple(SeededReport(seed=s, report=report(n, budget)) for s, n in enumerate(solved))
    return RegisteredModel.create(
        registry="tactic-generator",
        provider="mathlab",
        name="prover",
        model_version="v" + "-".join(map(str, solved)),
        code_commit="0123456789abcdef0123456789abcdef01234567",
        split=SPLIT,
        evaluation=ModelEvaluation(
            evaluation_run_id=UUID(int=1),
            test_split_hash=split_hash or SPLIT.split_hash,
            report=repeats[0].report,
            repeats=repeats if len(repeats) > 1 else (),
        ),
        registered_at=T0,
        parameters={"checks": 3, "seeds": [0, 1], "training": {"secret_detail": 1}},
    )


class Models:
    def __init__(self, *models: RegisteredModel, active: RegisteredModel | None = None) -> None:
        self._models = list(models)
        self._active = active

    def models(self) -> list[RegisteredModel]:
        return self._models

    def active_ids(self) -> set[UUID]:
        return set() if self._active is None else {self._active.model_id}


def key(entry: RegisteredModel) -> str:
    return f"models/{entry.model_id}"


def test_lists_ablations_strategies_and_training_runs_of_the_repository() -> None:
    by_id = {c.id: c for c in STORED.configurations()}
    kinds = [c.kind for c in by_id.values()]
    assert kinds.count(ConfigurationKind.ABLATION) == 5
    assert kinds.count(ConfigurationKind.STRATEGY) == 3
    assert kinds.count(ConfigurationKind.TRAINING) == 30
    assert len(by_id) == 38, "the IDs are unique"
    assert len({(c.kind, c.name) for c in by_id.values()}) == 38, "the names tell them apart"

    ablation = by_id["ablations-m4/without_graph"]
    assert (ablation.name, ablation.description) == ("without_graph", "ohne Graph")
    assert [r.seed for r in ablation.runs] == [1, 2]
    assert ablation.budget == AttemptBudget(model_calls=3, tokens=None, runtime_seconds=600)
    assert ablation.settings["graph"] == "false"
    assert ablation.cost_per_run is not None and ablation.cost_per_run.model_calls == 10
    assert REPO_ROOT.joinpath(ablation.source).is_file()

    training = by_id["reward-default-m4/report/reward-2"]
    assert [r.seed for r in training.runs] == list(range(10, 20))
    assert training.cost_per_run is None, "replayed verdicts have no measured resources"
    assert training.settings["training.iterations"] == "1500"
    assert training.code_commit is not None


def test_a_single_run_is_listed_without_interval_and_cannot_be_compared() -> None:
    strategy = next(c for c in STORED.configurations() if c.kind is ConfigurationKind.STRATEGY)
    assert (strategy.spread, strategy.group, strategy.runs[0].seed) == (None, None, None)
    with pytest.raises(NotComparableError, match="at least 2 seeds"):
        STORED.compare("ablations-m4/full", strategy.id)


@pytest.mark.parametrize("name", ["llm_only", "strategy_allocation", "symbolic_only"])
def test_comparison_of_ablations_equals_the_published_one(name: str) -> None:
    stored = json.loads((REPORTS / "ablations-m4" / f"{name}.json").read_bytes())
    published = ComparisonReport.model_validate(stored["metrics"]["against_full"])
    assert STORED.compare(f"ablations-m4/{name}", "ablations-m4/full").report == published


@pytest.mark.parametrize("file", ["reward-ablations-m4/report", "reward-default-m4/report-100"])
def test_comparison_of_training_runs_equals_the_published_one(file: str) -> None:
    variants = json.loads((REPORTS / f"{file}.json").read_bytes())["variants"]
    published = ComparisonReport.model_validate(variants["reward-1"]["against"]["success_only"])
    result = STORED.compare(f"{file}/reward-1", f"{file}/success_only")
    assert result.report == published
    assert (result.report.a.seeds, result.report.b.seeds) == (10, 10)


def test_training_runs_of_different_reports_are_comparable_on_the_same_tasks() -> None:
    longer, shorter = "reward-ablations-m4/report/reward-1", "reward-default-m4/report-100/reward-1"
    assert STORED.compare(longer, shorter).budget.model_calls == 3


def test_ablations_and_training_runs_are_not_comparable() -> None:
    # Both budgets allow three calls but differ in runtime, so the budget is named first.
    with pytest.raises(NotComparableError, match="different budgets"):
        STORED.compare("ablations-m4/full", "reward-default-m4/report/reward-2")


def test_registered_models_are_compared_over_their_seeds(tmp_path: Path) -> None:
    old, new = model(2, 3, 2), model(8, 9, 8)
    laboratory = Laboratory(tmp_path, Models(old, new, active=old))
    listed = laboratory.configurations()
    assert [(c.name, c.active) for c in listed] == [
        ("prover v2-3-2", True),
        ("prover v8-9-8", False),
    ]
    assert listed[0].settings == {
        "registry": "tactic-generator",
        "provider": "mathlab",
        "training_split": "m4 v1",
        "checks": "3",
    }
    result = laboratory.compare(key(new), key(old))
    assert result.budget == BUDGET
    assert result.report.difference_mean == pytest.approx(0.6)
    assert result.report.difference_ci_low > 0
    assert result.significant
    reverse = laboratory.compare(key(old), key(new)).report
    assert reverse.difference_mean == pytest.approx(-0.6)


def test_comparison_needs_equal_budget_and_equal_tasks(tmp_path: Path) -> None:
    base, other_tasks = model(2, 3), model(4, 5, split_hash="sha256:other")
    other_budget = model(4, 5, budget=BUDGET.model_copy(update={"model_calls": 9}))
    once = model(7)
    laboratory = Laboratory(tmp_path, Models(base, other_tasks, other_budget, once))
    groups = [c.group for c in laboratory.configurations()]
    assert len({g for g in groups if g is not None}) == 3
    assert groups[3] is None
    for other, reason in (
        (other_tasks, "different tasks"),
        (other_budget, "different budgets"),
        (once, "not repeated"),
        (base, "two different"),
    ):
        with pytest.raises(NotComparableError, match=reason):
            laboratory.compare(key(base), key(other))
    with pytest.raises(UnknownConfigurationError):
        laboratory.compare(key(base), "models/unknown")


def test_model_versions_with_other_training_tasks_are_comparable(tmp_path: Path) -> None:
    def version(solved: int, train: list[str], test: list[str]) -> RegisteredModel:
        split = DatasetSplit.create(
            name="m4", strategy=SplitStrategy.FAMILY, train=train, test=test, version=len(train)
        )
        entry = model(solved, solved + 1)
        evaluation = ModelEvaluation(
            evaluation_run_id=UUID(int=solved),
            test_split_hash=split.split_hash,
            report=entry.evaluation.report,
            outcomes={task: n < solved for n, task in enumerate(test)},
            repeats=entry.evaluation.repeats,
        )
        return RegisteredModel.create(
            registry="tactic-generator",
            provider="mathlab",
            name="prover",
            model_version=f"v{solved}",
            code_commit=entry.code_commit,
            split=split,
            evaluation=evaluation,
            registered_at=T0,
            parameters={},
        )

    tasks = [f"b{n}" for n in range(10)]
    old, new = version(2, ["a"], tasks), version(6, ["a", "c"], tasks)
    other = version(4, ["a"], [*tasks[1:], "d"])
    laboratory = Laboratory(tmp_path, Models(old, new, other))
    result = laboratory.compare(key(new), key(old))
    assert result.report.difference_mean == pytest.approx(0.4)
    assert (result.a.benchmark, result.b.benchmark) == ("m4 v2, test split", "m4 v1, test split")
    with pytest.raises(NotComparableError, match="different tasks"):
        laboratory.compare(key(other), key(old))


def test_unmeasured_tokens_stay_unmeasured(tmp_path: Path) -> None:
    entry = model(2, 4)
    first, second = entry.evaluation.repeats
    without = SeededReport(seed=second.seed, report=report(4, tokens=None))
    evaluation = entry.evaluation.model_copy(update={"repeats": (first, without)})
    entry = entry.model_copy(update={"evaluation": evaluation})
    (listed,) = Laboratory(tmp_path, Models(entry)).configurations()
    assert listed.cost_per_run == Cost(model_calls=3, tokens=None, runtime_seconds=4)


def test_api_shows_budget_seeds_and_intervals() -> None:
    client = TestClient(create_app(laboratory=STORED))
    listed = client.get("/api/v1/laboratory/configurations").json()["configurations"]
    assert len(listed) == 38
    params = {"a": "ablations-m4/symbolic_only", "b": "ablations-m4/full"}
    body = client.get("/api/v1/laboratory/comparison", params=params).json()
    assert body["budget"] == {"model_calls": 3, "tokens": None, "runtime_seconds": 600}
    assert [r["seed"] for r in body["a"]["runs"]] == [1, 2]
    assert body["report"]["confidence"] == 0.95
    assert body["report"]["difference_ci_low"] <= body["report"]["difference_mean"] < 0


@pytest.mark.parametrize(
    ("a", "b", "status"),
    [
        ("ablations-m4/full", "unknown", 404),
        ("ablations-m4/full", "ablations-m4/full", 409),
        ("ablations-m4/full", "strategy-comparison-m2/proof.contradiction", 409),
        ("", "ablations-m4/full", 422),
    ],
)
def test_api_refuses_what_cannot_be_compared(a: str, b: str, status: int) -> None:
    client = TestClient(create_app(laboratory=STORED))
    response = client.get("/api/v1/laboratory/comparison", params={"a": a, "b": b})
    assert response.status_code == status


def test_api_without_laboratory_is_unavailable() -> None:
    response = TestClient(create_app()).get("/api/v1/laboratory/configurations")
    assert (response.status_code, response.json()["error"]) == (503, "UNAVAILABLE")


def test_the_backend_image_holds_every_report_directory_read() -> None:
    dockerfile = (REPO_ROOT / "docker" / "backend.Dockerfile").read_text(encoding="utf-8")
    for configuration in STORED.configurations():
        directory = Path(configuration.source).parent.as_posix()
        assert f"COPY {directory} {directory}\n" in dockerfile
