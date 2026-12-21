"""Model registry and adoption gate (F-12.13).

The database tests need PostgreSQL and run when ``MATHLAB_TEST_DATABASE_URL`` is set.
"""

import os
from datetime import UTC, datetime
from uuid import uuid4

import psycopg
import pytest
from pydantic import ValidationError

from mathlab.benchmarks.benchmark_metrics import BenchmarkReport, Cost
from mathlab.benchmarks.golden_suite import Baseline
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.model_registry import (
    ModelEvaluation,
    ModelRegistryConflictError,
    PostgresModelRegistry,
    RegisteredModel,
    UnknownModelError,
    adoption_gate,
)
from mathlab.problems.leakage import DatasetSplit, Leak, SplitStrategy

URL = os.environ.get("MATHLAB_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")

NOW = datetime(2026, 12, 5, tzinfo=UTC)
BUDGET = AttemptBudget(model_calls=2, tokens=None, runtime_seconds=60)
SPLIT = DatasetSplit.create(name="m4", strategy=SplitStrategy.FAMILY, train=["a"], test=["b", "c"])
BASELINE = Baseline(
    benchmark_version="m1",
    tasks=("b", "c"),
    samples=1,
    budget=BUDGET,
    success_rate=0.5,
    pass_at_k={1: 0.5},
)
COMMIT = "0123456789abcdef0123456789abcdef01234567"
LEAK = Leak(test_id="b", train_id="a", reason="same structure fingerprint")


def _report(solved: int, budget: AttemptBudget = BUDGET) -> BenchmarkReport:
    rate = solved / 2
    return BenchmarkReport(
        budget=budget,
        problems=2,
        samples=2,
        solved_problems=solved,
        pass_at_k={1: rate},
        times_to_proof_seconds=(),
        censored_runtimes_seconds=(),
        total_cost=Cost(model_calls=2, tokens=None, runtime_seconds=1),
        cost_per_proof=None,
        failures_by_class={},
    )


def _model(
    solved: int,
    *,
    registry: str = "tactic-generator",
    test_split_hash: str | None = None,
    budget: AttemptBudget = BUDGET,
) -> RegisteredModel:
    return RegisteredModel.create(
        registry=registry,
        provider="ollama",
        name="prover",
        model_version=f"v{solved}",
        code_commit=COMMIT,
        split=SPLIT,
        evaluation=ModelEvaluation(
            evaluation_run_id=uuid4(),
            test_split_hash=test_split_hash or SPLIT.split_hash,
            report=_report(solved, budget),
        ),
        registered_at=NOW,
    )


def test_model_is_traceable_to_data_commit_and_evaluation() -> None:
    model = _model(1)
    assert (model.split_name, model.split_version, model.split_hash) == (
        "m4",
        1,
        SPLIT.split_hash,
    )
    assert model.code_commit == COMMIT and model.evaluation.evaluation_run_id
    with pytest.raises(ValidationError):
        RegisteredModel.model_validate(model.model_dump() | {"code_commit": "main"})


def test_first_model_passes_when_it_meets_the_baseline() -> None:
    decision = adoption_gate(_model(1), None, BASELINE, (), NOW)
    assert decision.passed and decision.reasons == ()


@pytest.mark.parametrize(
    ("candidate", "leaks", "reason"),
    [
        (_model(0), (), "success rate 0.000 below baseline"),
        (_model(2, test_split_hash="f" * 64), (), "not measured on the test set"),
        (_model(2), (LEAK,), "test set is not untouched"),
    ],
)
def test_gate_rejects_regression_foreign_split_and_leaks(
    candidate: RegisteredModel, leaks: tuple[Leak, ...], reason: str
) -> None:
    decision = adoption_gate(candidate, None, BASELINE, leaks, NOW)
    assert not decision.passed
    assert any(reason in r for r in decision.reasons)


def test_gate_requires_measurable_improvement_over_active_model() -> None:
    active = _model(1)
    assert not adoption_gate(_model(1), active, BASELINE, (), NOW).passed
    assert adoption_gate(_model(2), active, BASELINE, (), NOW).passed
    assert not adoption_gate(_model(2), active, BASELINE, (), NOW, min_improvement=0.5).passed
    other_budget = AttemptBudget(model_calls=2, tokens=None, runtime_seconds=30)
    worse = adoption_gate(_model(2, budget=other_budget), active, BASELINE, (), NOW)
    assert any("budget" in r for r in worse.reasons)


def test_gate_rejects_invalid_arguments() -> None:
    with pytest.raises(ValueError, match="min_improvement"):
        adoption_gate(_model(1), None, BASELINE, (), NOW, min_improvement=-1)
    with pytest.raises(ValueError, match="registries differ"):
        adoption_gate(_model(2), _model(1, registry="other"), BASELINE, (), NOW)


@pytest.fixture
def registry() -> PostgresModelRegistry:
    assert URL is not None
    store = PostgresModelRegistry(URL)
    store.migrate()
    store.migrate()
    return store


@needs_db
def test_register_is_idempotent_and_rejects_conflicts(registry: PostgresModelRegistry) -> None:
    model = _model(1, registry=f"r-{uuid4()}")
    assert registry.register(model) == model
    assert registry.register(model) == model
    with pytest.raises(ModelRegistryConflictError):
        registry.register(model.model_copy(update={"model_version": "other"}))
    with pytest.raises(UnknownModelError):
        registry.get(uuid4())


@needs_db
def test_model_switch_only_through_passed_gate(registry: PostgresModelRegistry) -> None:
    name = f"r-{uuid4()}"
    first, worse, better = (registry.register(_model(s, registry=name)) for s in (1, 1, 2))
    assert registry.active(name) is None

    assert registry.adopt(first.model_id, BASELINE, (), NOW).passed
    assert registry.active(name) == first

    rejected = registry.adopt(worse.model_id, BASELINE, (), NOW)
    assert not rejected.passed and registry.active(name) == first
    assert not registry.adopt(better.model_id, BASELINE, (LEAK,), NOW).passed
    assert registry.active(name) == first

    assert registry.adopt(better.model_id, BASELINE, (), NOW).passed
    assert registry.active(name) == better
    assert [d.passed for d in registry.decisions(name)].count(False) == 2

    assert URL is not None
    with psycopg.connect(URL) as conn, pytest.raises(psycopg.errors.CheckViolation):
        # A rejected decision cannot back an adoption, not even through raw SQL.
        conn.execute(
            "INSERT INTO model_adoptions (decision_id, passed, registry, model_id, adopted_at)"
            " VALUES (%s, false, %s, %s, %s)",
            (rejected.decision_id, name, worse.model_id, NOW),
        )
    with psycopg.connect(URL) as conn, pytest.raises(psycopg.errors.ForeignKeyViolation):
        conn.execute(
            "INSERT INTO model_adoptions (decision_id, passed, registry, model_id, adopted_at)"
            " VALUES (%s, true, %s, %s, %s)",
            (rejected.decision_id, name, worse.model_id, NOW),
        )
    with psycopg.connect(URL) as conn, pytest.raises(psycopg.errors.RaiseException):
        conn.execute("UPDATE model_gate_decisions SET passed = true WHERE registry = %s", (name,))
    with psycopg.connect(URL) as conn, pytest.raises(psycopg.errors.RaiseException):
        conn.execute("DELETE FROM model_adoptions WHERE registry = %s", (name,))
