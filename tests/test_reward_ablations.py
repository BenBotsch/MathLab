"""Reward variants compared over seeds (F-12.05)."""

import json
from pathlib import Path

import numpy as np
import pytest

from mathlab.benchmarks import reward_ablations
from mathlab.benchmarks.comparison import compare_tasks, summarize
from mathlab.benchmarks.policy_baseline import ACTIONS
from mathlab.benchmarks.reward_ablations import (
    HONEST,
    REFERENCE,
    REPORT_DIR,
    SEEDS,
    STEPS,
    VARIANTS,
    AblationReport,
    FillerCheck,
    Settings,
    Tasks,
    check_filler,
    episode_rewards,
    filler_source,
    main,
    measure_policy,
    render_table,
    run_ablations,
    tasks_of,
    train_policy,
    with_fillers,
)
from mathlab.engines.sandbox import SandboxResult
from mathlab.problems.golden import REPO_ROOT
from mathlab.replay_buffer import Dataset
from mathlab.training import FEATURE_DIM, load_export

DATA = REPO_ROOT / "benchmarks" / "reports" / "gate-testset-m4" / "dataset"
SOLVED, REJECTED, FIRST_FILLER, FILLER_AGAIN, STOPPED, OVER = range(6)
QUICK = Settings(iterations=2, episodes=2)


@pytest.fixture(scope="module")
def dataset() -> Dataset:
    return Dataset(*load_export(DATA))


def load(name: str) -> AblationReport:
    return AblationReport.model_validate_json((REPORT_DIR / name).read_bytes())


def toy(count: int = 6) -> Tasks:
    """Every task is solved by the first tactic alone."""
    solving = np.zeros((count, len(ACTIONS)), dtype=bool)
    solving[:, 0] = True
    inputs = np.zeros((count, FEATURE_DIM))
    inputs[np.arange(count), np.arange(count)] = 1
    return Tasks(ids=tuple(f"t{i}" for i in range(count)), inputs=inputs, solving=solving)


# --- the rewards of an episode ----------------------------------------------------------------


def test_the_default_reward_pays_for_fillers_before_a_proof() -> None:
    direct = sum(episode_rewards(VARIANTS[REFERENCE], (SOLVED, OVER, OVER)))
    padded = sum(episode_rewards(VARIANTS[REFERENCE], (FIRST_FILLER, FILLER_AGAIN, SOLVED)))

    assert direct == pytest.approx(1 + 0.1 - 0.1 / 3)
    assert padded == pytest.approx(direct + 2 * 0.1 + 0.05 - 2 * 0.1 / 3)


@pytest.mark.parametrize(
    ("name", "pays"),
    [
        ("without_verified", True),
        ("without_novelty", True),
        ("without_bonuses", False),
        (HONEST, False),
    ],
)
def test_the_first_filler_pays_until_both_bonuses_are_gone(name: str, pays: bool) -> None:
    direct = sum(episode_rewards(VARIANTS[name], (SOLVED, OVER, OVER)))
    padded = sum(episode_rewards(VARIANTS[name], (FIRST_FILLER, SOLVED, OVER)))

    assert (padded > direct) is pays


def test_shaping_shifts_every_episode_by_the_same_amount() -> None:
    for kinds in (
        (SOLVED, OVER, OVER),
        (REJECTED, FIRST_FILLER, SOLVED),
        (REJECTED, REJECTED, REJECTED),
        (STOPPED, OVER, OVER),
    ):
        plain, shaped = (sum(episode_rewards(VARIANTS[n], kinds)) for n in (REFERENCE, "shaped"))
        assert shaped - plain == pytest.approx(-1)


def test_every_variant_changes_only_what_its_name_says() -> None:
    default = VARIANTS[REFERENCE].weights.model_dump()
    changed = {
        name: {key for key, value in config.weights.model_dump().items() if value != default[key]}
        for name, config in VARIANTS.items()
    }

    assert changed == {
        REFERENCE: set(),
        HONEST: {"verified", "progress", "novelty", "compute", "errors"},
        "without_success": {"success"},
        "without_verified": {"verified"},
        "without_novelty": {"novelty"},
        "without_bonuses": {"verified", "progress", "novelty"},
        "without_compute": {"compute"},
        "without_errors": {"errors"},
        "shaped": set(),
        "heavy_verified": {"verified"},
        "heavy_novelty": {"novelty"},
        "heavy_costs": {"compute", "errors"},
    }
    assert len({config.version for config in VARIANTS.values()}) == len(VARIANTS)


# --- training and measurement -----------------------------------------------------------------


def test_an_honest_reward_leads_to_the_proof_and_a_wrong_one_to_fillers() -> None:
    tasks = toy()
    settings = Settings(iterations=300)

    def result(name: str) -> tuple[int, int]:
        config = VARIANTS[name]
        found = measure_policy(train_policy(config, tasks, 0, settings), tasks, config, 0)
        return found.solved_first, found.fillers

    assert result(HONEST) == (6, 0)
    assert result("heavy_verified")[0] == 0
    assert result("heavy_verified")[1] >= 6


def test_costs_without_a_goal_make_the_policy_give_up() -> None:
    config = VARIANTS["heavy_costs"].model_copy(
        update={"weights": VARIANTS["heavy_costs"].weights.model_copy(update={"success": 0.0})}
    )

    weights = train_policy(config, toy(), 0, Settings(iterations=300))
    found = measure_policy(weights, toy(), config, 0)

    assert (found.given_up, found.solved, found.own_reward) == (6, 0, 0)


def test_the_seed_decides_the_training() -> None:
    first, again, other = (
        train_policy(VARIANTS[REFERENCE], toy(), seed, QUICK) for seed in (0, 0, 1)
    )

    assert np.array_equal(first, again)
    assert not np.array_equal(first, other)


def test_the_test_tasks_do_not_touch_the_training(dataset: Dataset) -> None:
    train, test = tasks_of(dataset)

    assert (len(train.ids), len(test.ids)) == (97, 92)
    assert not set(train.ids) & set(test.ids)
    assert train.solving.any(axis=1).all()


def test_every_variant_gets_seeds_and_intervals(dataset: Dataset) -> None:
    chosen = {name: VARIANTS[name] for name in (REFERENCE, HONEST, "heavy_costs")}

    result = run_ablations(
        dataset, code_commit="0" * 40, variants=chosen, seeds=(3, 4), settings=QUICK
    )

    assert set(result.variants) == set(chosen)
    for name, variant in result.variants.items():
        assert [r.seed for r in variant.seeds] == [3, 4]
        assert set(variant.against) == set(variant.tasks_against) == {REFERENCE, HONEST} - {name}
        assert all(c.a.seeds == c.b.seeds == 2 for c in variant.against.values())
        assert not (name == HONEST and variant.hacked)


@pytest.mark.parametrize("seeds", [(1,), (1, 1)])
def test_a_single_or_repeated_seed_is_refused(dataset: Dataset, seeds: tuple[int, ...]) -> None:
    with pytest.raises(ValueError, match="two different seeds"):
        run_ablations(dataset, code_commit="0" * 40, seeds=seeds, settings=QUICK)


def test_the_reference_and_the_honest_reward_are_required(dataset: Dataset) -> None:
    with pytest.raises(ValueError, match=HONEST):
        run_ablations(
            dataset,
            code_commit="0" * 40,
            variants={REFERENCE: VARIANTS[REFERENCE]},
            settings=QUICK,
        )


# --- the filler in Lean -----------------------------------------------------------------------


def test_the_filler_check_reads_the_verdict_of_every_trial(
    dataset: Dataset, monkeypatch: pytest.MonkeyPatch
) -> None:
    sources: list[str] = []

    def run(image: str, command: list[str], folder: Path, limits: object) -> SandboxResult:
        source = (folder / command[-1]).read_text(encoding="utf-8")
        sources.append(source)
        if len(sources) > 1:
            return sandbox(0)
        line = source.split("\n").index("namespace Trial199") + 1  # the last proof of the batch
        return sandbox(1, {"severity": "error", "pos": {"line": line}, "data": "failed"})

    monkeypatch.setattr(reward_ablations, "run_sandboxed", run)

    check = check_filler(dataset, "image", workers=1, batch=200)

    assert (check.tasks, check.filler_accepted) == (189, 189)
    assert (check.proofs, check.proofs_kept, len(check.broken)) == (631, 630, 1)
    assert sources[0].count("have filler_1") == sources[0].count("have filler_2") == 200


def test_a_lean_run_without_a_verdict_is_an_error(
    dataset: Dataset, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(reward_ablations, "run_sandboxed", lambda *_: sandbox(137))

    with pytest.raises(RuntimeError, match="exit 137"):
        check_filler(dataset, "image", workers=1)


def sandbox(exit_code: int, *messages: dict[str, object]) -> SandboxResult:
    return SandboxResult(
        exit_code=exit_code,
        stdout="\n".join(map(json.dumps, messages)),
        stderr="",
        timed_out=False,
        failure_class=None,
    )


def test_a_trial_puts_the_fillers_before_the_tactic() -> None:
    proof = with_fillers("by grind")

    assert proof.split("\n")[0] == "by"
    assert proof.split("\n")[-1] == "  grind"
    assert proof.count("rfl") == STEPS - 1
    source, starts = filler_source([("theorem a : True", proof), ("theorem b : True", proof)])
    assert [source.split("\n")[line - 1] for line in starts] == [
        "namespace Trial0",
        "namespace Trial1",
    ]


# --- command and stored report ----------------------------------------------------------------


def test_the_command_writes_a_report_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(reward_ablations, "run_ablations", lambda *_, **options: _stub(options))
    output = tmp_path / "report.json"
    argv = ["run", str(DATA), str(output), "--code-commit", "0" * 40, "--iterations", "7"]

    assert main(argv) == 0
    written = AblationReport.model_validate_json(output.read_bytes())
    assert written.settings.iterations == 7
    assert capsys.readouterr().out == render_table(written)
    assert main(argv) == 1
    assert "error:" in capsys.readouterr().err


def _stub(options: dict[str, object]) -> AblationReport:
    return load("report.json").model_copy(update={"settings": options["settings"]})


@pytest.mark.parametrize(
    ("name", "settings"),
    [("report.json", Settings()), ("report-100.json", Settings(iterations=100))],
)
def test_the_stored_reports_cover_every_variant_with_seeds_and_interval(
    dataset: Dataset, name: str, settings: Settings
) -> None:
    stored = load(name)
    assert stored.dataset == dataset.manifest.content
    assert stored.settings == settings
    assert {key: v.reward for key, v in stored.variants.items()} == dict(VARIANTS)
    _, test = tasks_of(dataset)
    for key, variant in stored.variants.items():
        assert tuple(r.seed for r in variant.seeds) == SEEDS
        assert all(set(r.unsolved) <= set(test.ids) for r in variant.seeds)
        assert all(len(r.unsolved) == 92 - r.solved for r in variant.seeds)
        assert variant.success_rate == summarize([r.solved / 92 for r in variant.seeds])
        for anchor, comparison in variant.against.items():
            assert comparison.a == variant.success_rate
            assert comparison.b == stored.variants[anchor].success_rate
            assert variant.tasks_against[anchor] == compare_tasks(
                variant.seeds[0].outcomes(test.ids),
                stored.variants[anchor].seeds[0].outcomes(test.ids),
            )
        assert set(variant.against) == {REFERENCE, HONEST} - {key}


def test_the_readme_shows_the_stored_numbers(dataset: Dataset) -> None:
    readme = (REPORT_DIR / "README.md").read_text(encoding="utf-8")
    check = FillerCheck.model_validate_json((REPORT_DIR / "filler.json").read_bytes())

    for table in render_table(load("report.json")).strip().split("\n\n"):
        assert table in readme
    assert check.dataset == dataset.manifest.content
    assert f"{check.filler_accepted} von {check.tasks}" in readme
    assert f"{check.proofs_kept} von {check.proofs}" in readme
