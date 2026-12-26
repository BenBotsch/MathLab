# ruff: noqa: RUF001  (Lean notation in statements)
"""The learned Strategy Policy against the rules on the test subset of miniF2F (F-06.07)."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from mathlab.agents.strategy_agents import (
    ALGEBRA_METHOD,
    CONTRADICTION_METHOD,
    INDUCTION_METHOD,
    INEQUALITY_METHOD,
    PORTFOLIOS,
)
from mathlab.benchmarks.comparison import compare_tasks
from mathlab.benchmarks.external_benchmarks import ExternalTask, load_external
from mathlab.benchmarks.strategy_policy import (
    INDUCTION_FACT,
    REPORT_DIR,
    Outcomes,
    RecordedRates,
    Report,
    attempts_of,
    catalogue,
    context_of,
    evaluate,
    main,
    markdown,
    portfolio_hash,
    solving,
    trials,
    verdict,
)
from mathlab.engines.lean_check import TOOLCHAIN
from mathlab.learned_strategy import BanditModel, StrategyAttempt

MINIF2F = load_external("minif2f")
REGISTRY = catalogue()
CHECKS = {method: sum(map(len, parts.values())) for method, parts in PORTFOLIOS.items()}
ON_NAT = "theorem t (n : ℕ) : n + 0 = n"
ON_REAL = "theorem t (x : ℝ) : x + 0 = x"


def task(name: str, subset: str, statement: str) -> ExternalTask:
    return MINIF2F.tasks[0].model_copy(
        update={"id": name, "subset": subset, "lean_statement": f"theorem {name} {statement}"}
    )


def outcomes(solved: dict[str, dict[str, int]]) -> Outcomes:
    return Outcomes(
        created_at=datetime(2026, 12, 26, tzinfo=UTC),
        toolchain="lean",
        image_id="sha256:1",
        portfolio_hash="sha256:2",
        portfolio_checks=CHECKS,
        left_out=(),
        unresolved=(),
        unconfirmed=(),
        solved=solved,
    )


def test_every_tactic_is_tried_on_the_statement_it_has_to_prove() -> None:
    found = {t.label: t.source for t in trials(ON_NAT)}

    assert len(found) == sum(CHECKS.values())
    assert found[f"{ALGEBRA_METHOD}|proof|0"] == f"{ON_NAT} := by ring"
    assert found[f"{INDUCTION_METHOD}|base_case|0"] == "theorem t_base : 0 + 0 = 0 := by simp"
    assert "(m + 1) + 0 = (m + 1)" in found[f"{INDUCTION_METHOD}|induction_step|0"]
    assert not any(INDUCTION_METHOD in t.label for t in trials(ON_REAL))


def test_a_method_solves_only_with_a_hit_for_each_part() -> None:
    base, step = f"{INDUCTION_METHOD}|base_case|", f"{INDUCTION_METHOD}|induction_step|"

    assert solving([base + "0", f"{ALGEBRA_METHOD}|proof|2", f"{ALGEBRA_METHOD}|proof|1"]) == {
        ALGEBRA_METHOD: 2
    }
    assert solving([base + "2", step + "1"]) == {INDUCTION_METHOD: 5}
    assert solving([]) == {}


def test_the_induction_fact_is_checked_on_the_statement() -> None:
    assert INDUCTION_FACT in context_of(ON_NAT, REGISTRY).facts
    context = context_of(ON_REAL, REGISTRY)
    assert INDUCTION_FACT not in context.facts
    methods = {a.method for a in attempts_of({"t": context}, {"t": {}}, REGISTRY)}
    assert methods == set(PORTFOLIOS) - {INDUCTION_METHOD}


def test_the_rates_count_per_method_and_class() -> None:
    rates = RecordedRates(
        StrategyAttempt(str(i), "", "algebra", ALGEBRA_METHOD, solved=i == 0) for i in range(4)
    )

    assert rates.success_rate(ALGEBRA_METHOD, "algebra") == 0.25
    assert rates.success_rate(ALGEBRA_METHOD, "other") is None


def test_the_comparison_trains_on_valid_only_and_drops_near_variants() -> None:
    tasks = [
        *(task(f"v{i}", "valid", f"(x : ℝ) : x * {i} = {i} * x") for i in range(6)),
        task("twin", "valid", "(y : ℝ) : y * 9 = 9 * y"),
        task("t1", "test", "(x : ℝ) : x * 9 = 9 * x"),
        task("t2", "test", "(x : ℝ) : x * 8 = 8 * x"),
        task("t3", "test", "(x : ℝ) : x = 8 * x"),
        task("skipped", "test", "(x : ℝ) : x = x"),  # unresolved, so not in the outcomes
    ]
    # The rules take the algebra method for an equation. The training says: inequality.
    solved = {t.id: {INEQUALITY_METHOD: 3} for t in tasks if t.id != "skipped"}
    solved["twin"] = {CONTRADICTION_METHOD: 1}
    solved["t2"] = {ALGEBRA_METHOD: 1}
    solved["t3"] = {}

    report, model = evaluate(tasks, outcomes(solved), REGISTRY)

    learned, rules, unaware = report.policies
    assert (report.train_tasks, report.test_tasks, report.near_variants) == (6, 3, ("twin",))
    assert report.training_solved[CONTRADICTION_METHOD] == 0
    assert set(learned.choices.values()) == {INEQUALITY_METHOD}
    assert set(rules.choices.values()) == {ALGEBRA_METHOD}
    assert (learned.solved, rules.solved, unaware.solved, report.solvable) == (1, 1, 1, 2)
    assert (learned.checks, rules.checks) == (3 + 4 + 4, 4 + 1 + 4)
    assert (report.fixed_method, report.fixed_solved) == (INEQUALITY_METHOD, 1)
    assert (report.comparison.only_a, report.comparison.only_b) == (1, 1)
    assert not report.adopted
    assert "verworfen" in markdown(report)
    assert model.penalty == report.penalty


@pytest.mark.parametrize(
    ("only_learned", "only_rules", "learned", "fixed", "reasons"),
    [
        (6, 0, 6, 5, 0),  # the smallest lead that is no chance
        (5, 0, 5, 4, 1),
        (0, 6, 6, 5, 1),
        (6, 0, 6, 6, 1),  # no better than a constant choice
        (5, 0, 5, 5, 2),
    ],
)
def test_the_learned_policy_must_beat_the_rules_and_a_constant_choice(
    only_learned: int, only_rules: int, learned: int, fixed: int, reasons: int
) -> None:
    tasks = range(only_learned + only_rules)
    comparison = compare_tasks(
        {str(i): i < only_learned for i in tasks}, {str(i): i >= only_learned for i in tasks}
    )

    assert len(verdict(comparison, learned, fixed)) == reasons


def recorded() -> Outcomes:
    return Outcomes.model_validate_json((REPORT_DIR / "outcomes.json").read_bytes())


def test_the_stored_report_and_weights_follow_from_the_recorded_outcomes() -> None:
    """Training and comparison are repeated, only the Lean verdicts are taken as recorded."""
    report, model = evaluate(MINIF2F.tasks, recorded(), REGISTRY)

    stored = Report.model_validate_json((REPORT_DIR / "report.json").read_bytes())
    weights = BanditModel.model_validate_json((REPORT_DIR / "model.json").read_bytes())
    # The last digits of the weights, and with them their hash, may depend on the BLAS library.
    learned, *others = report.policies
    learned = learned.model_copy(update={"version": stored.policies[0].version})
    assert report.model_copy(update={"policies": (learned, *others)}) == stored
    assert (model.penalty, model.classes) == (weights.penalty, weights.classes)
    assert model.arms.keys() == weights.arms.keys()
    for method, arm in model.arms.items():
        assert arm.weights == pytest.approx(weights.arms[method].weights, abs=1e-6)
    assert not recorded().solved.keys() & set(recorded().unresolved)


def test_the_command_writes_the_table_of_the_readme(tmp_path: Path) -> None:
    current = {"portfolio_hash": portfolio_hash(), "toolchain": TOOLCHAIN}
    text = recorded().model_copy(update=current).model_dump_json()
    (tmp_path / "outcomes.json").write_text(text, encoding="utf-8")

    assert main(["evaluate", "--output", str(tmp_path)]) == 0

    table = (tmp_path / "table.md").read_text(encoding="utf-8")
    assert table.strip() in (REPORT_DIR / "README.md").read_text(encoding="utf-8")


def test_outcomes_of_other_portfolios_are_not_evaluated(tmp_path: Path) -> None:
    text = outcomes({}).model_dump_json()
    (tmp_path / "outcomes.json").write_text(text, encoding="utf-8")

    with pytest.raises(ValueError, match="collect again"):
        main(["evaluate", "--output", str(tmp_path)])
