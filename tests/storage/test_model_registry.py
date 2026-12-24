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
from mathlab.benchmarks.comparison import SeededReport
from mathlab.benchmarks.golden_suite import Baseline
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.model_registry import (
    ActiveEvaluation,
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


def _again(
    model: RegisteredModel,
    outcomes: dict[str, bool],
    split: DatasetSplit,
    budget: AttemptBudget = BUDGET,
) -> ActiveEvaluation:
    """``model`` measured again on ``split``."""
    measured = _evaluation(outcomes, budget=budget, split=split)
    return ActiveEvaluation(model_id=model.model_id, **dict(measured))


def _report(solved: int, budget: AttemptBudget = BUDGET, problems: int = 2) -> BenchmarkReport:
    rate = solved / problems
    return BenchmarkReport(
        budget=budget,
        problems=problems,
        samples=problems,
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
    split: DatasetSplit = SPLIT,
    outcomes: dict[str, bool] | None = None,
) -> RegisteredModel:
    """``solved`` of the tasks b and c, or ``outcomes`` on the test tasks of ``split``."""
    return RegisteredModel.create(
        registry=registry,
        provider="ollama",
        name="prover",
        model_version=f"v{solved}",
        code_commit=COMMIT,
        split=split,
        evaluation=_evaluation(
            outcomes or {"b": solved >= 1, "c": solved >= 2}, test_split_hash, budget, split
        ),
        registered_at=NOW,
    )


def _evaluation(
    outcomes: dict[str, bool],
    test_split_hash: str | None = None,
    budget: AttemptBudget = BUDGET,
    split: DatasetSplit = SPLIT,
) -> ModelEvaluation:
    """Measured with two seeds that gave the same result."""
    report = _report(sum(outcomes.values()), budget, len(outcomes))
    return ModelEvaluation(
        evaluation_run_id=uuid4(),
        test_split_hash=test_split_hash or split.split_hash,
        report=report,
        outcomes=outcomes,
        repeats=(SeededReport(seed=0, report=report), SeededReport(seed=1, report=report)),
    )


def _seeded(model: RegisteredModel, *solved: int) -> RegisteredModel:
    """``model`` with one repetition per number of solved tasks; its own result comes first."""
    problems = model.evaluation.report.problems
    repeats = tuple(
        SeededReport(seed=seed, report=_report(count, problems=problems))
        for seed, count in enumerate(solved)
    )
    evaluation = ModelEvaluation(**(dict(model.evaluation) | {"repeats": repeats}))
    return model.model_copy(update={"evaluation": evaluation})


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


def test_gate_rejects_a_candidate_whose_difference_interval_includes_zero() -> None:
    """The acceptance criterion: better on average and in its own run, but not beyond the noise."""
    active = _seeded(_model(1), 1, 1, 1)
    noisy = _seeded(_model(2), 2, 2, 1)
    decision = adoption_gate(noisy, active, BASELINE, (), NOW)
    assert decision.comparison is not None
    assert decision.comparison.difference_mean == pytest.approx(1 / 3)
    assert decision.comparison.difference_ci_low < 0 < decision.comparison.difference_ci_high
    (reason,) = decision.reasons
    assert reason.startswith("not measurably better: the 95% interval [-0.")


def test_gate_accepts_a_difference_beyond_the_noise_and_the_required_gain() -> None:
    active = _seeded(_model(1), 1, 1, 1, 1, 1, 1)
    steady = _seeded(_model(2), 2, 2, 2, 2, 2, 1)
    decision = adoption_gate(steady, active, BASELINE, (), NOW, min_improvement=0.2)
    assert decision.passed and decision.comparison is not None
    assert (decision.comparison.a.seeds, decision.comparison.b.seeds) == (6, 6)
    low = decision.comparison.difference_ci_low
    assert 0.2 < low < decision.comparison.difference_mean
    assert not adoption_gate(steady, active, BASELINE, (), NOW, min_improvement=low + 0.01).passed


def test_a_single_run_is_no_measurable_improvement() -> None:
    reason = "not measurably better: an evaluation has fewer than two seeds"
    for candidate, active in (
        (_seeded(_model(2)), _model(1)),
        (_seeded(_model(2), 2), _model(1)),
        (_model(2), _seeded(_model(1))),
    ):
        decision = adoption_gate(candidate, active, BASELINE, (), NOW)
        assert decision.reasons == (reason,) and decision.comparison is None
    assert adoption_gate(_seeded(_model(2)), None, BASELINE, (), NOW).passed  # nothing to compare


def test_a_poor_run_of_a_good_recipe_is_not_adopted() -> None:
    active = _seeded(_model(1), *[1] * 6)
    decision = adoption_gate(_seeded(_model(1), 1, *[2] * 9), active, BASELINE, (), NOW)
    assert decision.comparison is not None and decision.comparison.difference_ci_low > 0
    assert decision.reasons == ("success rate 0.500 not better than active model 0.500 (+0.000)",)


def test_repeats_must_belong_to_the_report() -> None:
    report = _report(1)
    for repeats, message in (
        ([(0, report), (0, report)], "a seed is repeated"),
        ([(0, _report(2)), (1, _report(0))], "not among its repeats"),
        ([(0, report), (1, _report(1, problems=3))], "budget or number of problems"),
    ):
        with pytest.raises(ValidationError, match=message):
            ModelEvaluation(
                evaluation_run_id=uuid4(),
                test_split_hash=SPLIT.split_hash,
                report=report,
                repeats=tuple(SeededReport(seed=seed, report=item) for seed, item in repeats),
            )


GROWN = SPLIT.revise(train=["a"], test=["b", "c", "d", "e"])
"""The next dataset version: b and c are old tasks, d and e are new."""


def test_gate_rejects_a_better_average_that_loses_an_old_task() -> None:
    active = _model(1)  # solves b
    again = _again(active, {"b": True, "c": False, "d": False, "e": False}, split=GROWN)
    forgetful = _model(0, split=GROWN, outcomes={"b": False, "c": True, "d": True, "e": True})
    kept = _model(0, split=GROWN, outcomes={"b": True, "c": False, "d": True, "e": False})

    decision = adoption_gate(forgetful, active, BASELINE, (), NOW, active_evaluation=again)
    assert decision.reasons == ("1 old tasks are no longer solved: b",)
    assert decision.active_evaluation == again
    assert adoption_gate(kept, active, BASELINE, (), NOW, active_evaluation=again).passed
    assert not adoption_gate(kept, active, BASELINE, (), NOW).passed  # measured on other splits


def test_a_poor_second_measurement_of_the_active_model_hides_no_loss() -> None:
    active = _model(1)
    again = _again(active, {"b": False, "c": False, "d": False, "e": False}, split=GROWN)
    forgetful = _model(0, split=GROWN, outcomes={"b": False, "c": True, "d": True, "e": False})
    decision = adoption_gate(forgetful, active, BASELINE, (), NOW, active_evaluation=again)
    assert decision.reasons == ("1 old tasks are no longer solved: b",)


def test_an_old_task_solved_only_in_the_second_measurement_counts_as_well() -> None:
    active = _model(1)
    again = _again(active, {"b": True, "c": True, "d": False, "e": False}, split=GROWN)
    forgetful = _model(0, split=GROWN, outcomes={"b": True, "c": False, "d": True, "e": True})
    decision = adoption_gate(forgetful, active, BASELINE, (), NOW, active_evaluation=again)
    assert decision.reasons == ("1 old tasks are no longer solved: c",)


def test_gate_rejects_unmeasured_old_tasks_and_missing_outcomes() -> None:
    active = _model(1)
    other = SPLIT.revise(train=["a"], test=["b", "d"])
    again = _again(active, {"b": True, "d": False}, split=other)
    dropped = _model(0, split=other, outcomes={"b": True, "d": True})
    decision = adoption_gate(dropped, active, BASELINE, (), NOW, active_evaluation=again)
    assert decision.reasons == ("1 old tasks were not measured: c",)

    candidate = _model(2)
    bare = candidate.evaluation.model_copy(update={"outcomes": None})
    without = candidate.model_copy(update={"evaluation": bare})
    for pair in ((without, active), (candidate, _model(1).model_copy(update={"evaluation": bare}))):
        reasons = adoption_gate(*pair, BASELINE, (), NOW).reasons
        assert any("forgetting cannot be ruled out" in reason for reason in reasons)


def test_gate_rejects_a_second_measurement_of_another_model() -> None:
    kept = _model(0, split=GROWN, outcomes={"b": True, "c": True, "d": True, "e": True})
    again = _again(_model(1), {"b": True, "c": False, "d": False, "e": False}, split=GROWN)
    decision = adoption_gate(kept, _model(1), BASELINE, (), NOW, active_evaluation=again)
    assert decision.reasons == ("the second measurement is not of the active model",)


def test_a_larger_budget_than_at_adoption_is_rejected() -> None:
    active = _model(1)
    larger = AttemptBudget(model_calls=9, tokens=None, runtime_seconds=60)
    outcomes = {"b": True, "c": True, "d": True, "e": True}
    candidate = _model(0, split=GROWN, outcomes=outcomes, budget=larger)
    again = _again(active, outcomes | {"c": False}, split=GROWN, budget=larger)
    floor = BASELINE.model_copy(update={"budget": larger})
    decision = adoption_gate(candidate, active, floor, (), NOW, active_evaluation=again)
    assert decision.reasons == ("candidate and active model were measured with different budgets",)


def test_outcomes_must_fit_the_report_and_the_split() -> None:
    with pytest.raises(ValidationError, match="do not add up"):
        ModelEvaluation(
            evaluation_run_id=uuid4(),
            test_split_hash=SPLIT.split_hash,
            report=_report(2),
            outcomes={"b": True, "c": False},
        )
    with pytest.raises(ValueError, match="exactly the test tasks"):
        _model(0, outcomes={"b": True, "x": True})


def test_gate_rejects_invalid_arguments() -> None:
    again = _again(_model(1), {"b": True, "c": False}, split=SPLIT)
    with pytest.raises(ValueError, match="without an active model"):
        adoption_gate(_model(1), None, BASELINE, (), NOW, active_evaluation=again)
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


@needs_db
def test_a_forgetful_cycle_leaves_the_active_model_in_place(
    registry: PostgresModelRegistry,
) -> None:
    name = f"r-{uuid4()}"
    active = registry.register(_model(1, registry=name))
    assert registry.adopt(active.model_id, BASELINE, (), NOW).passed
    again = _again(active, {"b": True, "c": False, "d": False, "e": False}, split=GROWN)
    forgetful, kept = (
        registry.register(_model(0, registry=name, split=GROWN, outcomes=outcomes))
        for outcomes in (
            {"b": False, "c": True, "d": True, "e": True},
            {"b": True, "c": True, "d": False, "e": False},
        )
    )

    rejected = registry.adopt(forgetful.model_id, BASELINE, (), NOW, active_evaluation=again)
    assert rejected.reasons == ("1 old tasks are no longer solved: b",)
    assert registry.active(name) == active
    assert registry.adopt(kept.model_id, BASELINE, (), NOW, active_evaluation=again).passed
    assert registry.active(name) == kept
    stored = {decision.candidate_id: decision for decision in registry.decisions(name)}
    assert stored[forgetful.model_id] == rejected
    assert stored[active.model_id].active_evaluation is None


@needs_db
def test_a_decision_is_stored_with_seed_counts_and_interval(
    registry: PostgresModelRegistry,
) -> None:
    name = f"r-{uuid4()}"
    active = registry.register(_seeded(_model(1, registry=name), 1, 1, 1))
    noisy = registry.register(_seeded(_model(2, registry=name), 2, 2, 1))
    assert registry.adopt(active.model_id, BASELINE, (), NOW).comparison is None
    rejected = registry.adopt(noisy.model_id, BASELINE, (), NOW)
    assert not rejected.passed and registry.active(name) == active

    stored = {decision.candidate_id: decision for decision in registry.decisions(name)}
    assert stored[noisy.model_id] == rejected
    comparison = stored[noisy.model_id].comparison
    assert comparison is not None and (comparison.a.seeds, comparison.b.seeds) == (3, 3)
    assert comparison.difference_ci_low < 0 < comparison.difference_ci_high
