"""Stage 3 against stage 1 and tactic frequency on recorded verdicts (F-12.21)."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from mathlab.benchmarks import stage_comparison
from mathlab.benchmarks.golden_suite import confirm_source
from mathlab.benchmarks.policy_baseline import ACTIONS
from mathlab.benchmarks.stage_comparison import (
    CHECKS,
    REPORT_DIR,
    SCRIPTS,
    SEEDS,
    StageReport,
    compare_stages,
    interactions,
    main,
    markdown,
    replay_with,
)
from mathlab.core.target import ConfirmedStatement
from mathlab.datasets import MEDIA_TYPE, export_version
from mathlab.reinforcement import goal_transitions
from mathlab.replay_buffer import Dataset, Recipe, build_dataset, parse_examples
from mathlab.reward import DEFAULT_REWARD
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.tactic_signals import TacticReplayer
from mathlab.training import NoTrainingDataError, load_export
from test_policy_baseline import Completing, PerStatement
from test_tactic_generator import NOW
from test_tactic_signals import SlowEngine

COMMIT = "0" * 40
SMALL = ("by grind", "by\n  norm_num at *\n  omega", "by crash")
"""``crash`` is judged by the checker, but ends the REPL."""
TRAINING = {
    "even1": "Even 2",
    "even2": "Even (n + 4)",
    "even3": "Even (6 * k)",
    "odd1": "Odd 3",
    "odd9": "Odd (k + 9)",
}
TEST = {"even4": "Even (m ^ 8)", "odd2": "Odd (n + 5)", "odd3": "Odd (7 * k)"}
FITTING = {"even": SMALL[0], "odd": SMALL[1]}


class GoalRepl:
    """Stands for the REPL: ``grind`` closes even goals, ``norm_num`` then ``omega`` odd ones."""

    def __init__(self) -> None:
        self.goal = ""

    def send(self, command: dict[str, Any]) -> dict[str, Any]:
        if "tactic" not in command:
            if "import" in command["cmd"]:
                return {"env": 0}
            self.goal = "⊢ Even n" if "Even" in command["cmd"] else "⊢ Odd n"
            return {"env": 1, "sorries": [{"proofState": 0, "goal": self.goal}]}
        goals = {
            ("grind", "⊢ Even n"): "",
            ("norm_num at *", "⊢ Even n"): "⊢ stuck",
            ("norm_num at *", "⊢ Odd n"): "⊢ simple",
            ("omega", "⊢ simple"): "",
        }
        after = goals.get((command["tactic"], self.goal))
        if after is None:
            return {"message": "tactic failed"}
        self.goal = after
        return {"proofState": command["proofState"] + 1, "goals": [after] if after else []}

    def kill(self) -> None:
        pass


def collected(tmp_path: Path, test: dict[str, str] = TEST, *, feedback: bool = True) -> Dataset:
    """Every script judged on every statement, as ``collect`` does it with Lean."""
    targets: dict[str, ConfirmedStatement] = {
        name: confirm_source(f"theorem {name} : {statement}", "test", NOW)
        for name, statement in (TRAINING | test).items()
    }
    pairs = [(name, FITTING[name.rstrip("0123456789")]) for name in targets]
    checker, store = PerStatement(*pairs), FileSystemArtifactStore(tmp_path / "artifacts")
    replayer = TacticReplayer(lambda: SlowEngine(GoalRepl()), lambda: NOW)
    streams = {}
    with asyncio.Runner() as runner:
        replay = replay_with(replayer, store, runner) if feedback else lambda _: []
        for name, target in targets.items():
            for script in SMALL:
                verifier = Completing(store, targets)
                events = interactions(name, target, script, checker, verifier, replay)
                assert events[0].run_id is not None
                streams[events[0].run_id] = events
        replayer.close()
    held_out = tuple(sorted(targets[name].problem_id for name in test))
    recipe = Recipe(test_share=0, test_problems=held_out)
    return build_dataset("stages", streams, recipe, store, NOW)


def compare(data: Dataset, **options: Any) -> StageReport:
    settings = {"code_commit": COMMIT, "seeds": (0, 1), "checks": (1, 2), "scripts": SMALL}
    return compare_stages(data, **(settings | options))


def test_scripts_are_the_actions_of_the_baseline_and_scripts_of_two_tactics() -> None:
    assert SCRIPTS[: len(ACTIONS)] == ACTIONS
    assert len(set(SCRIPTS)) == 24
    assert all(script.count("\n") == 2 for script in SCRIPTS[len(ACTIONS) :])


def test_feedback_continues_the_events_of_the_judged_script(tmp_path: Path) -> None:
    target = confirm_source("theorem odd1 : Odd 3", "test", NOW)
    store = FileSystemArtifactStore(tmp_path)
    replayer = TacticReplayer(lambda: SlowEngine(GoalRepl()), lambda: NOW)
    with asyncio.Runner() as runner:
        replay = replay_with(replayer, store, runner)
        by_script = {
            script: interactions(
                "t",
                target,
                script,
                PerStatement(("odd1", SMALL[1])),
                Completing(store, {"t": target}),
                replay,
            )
            for script in SMALL
        }
        replayer.close()

    def signals(script: str) -> list[tuple[object, object]]:
        checked = [e for e in by_script[script] if e.type == "proof.tactic.checked"]
        return [(e.payload["tactic"], e.payload["goals_after"]) for e in checked]

    assert signals(SMALL[0]) == [("grind", None)]
    assert signals(SMALL[1]) == [("norm_num at *", ["⊢ simple"]), ("omega", [])]
    assert signals(SMALL[2]) == []
    for events in by_script.values():
        assert [e.sequence for e in events] == list(range(1, len(events) + 1))
        assert len({e.run_id for e in events}) == 1


def test_both_stages_and_the_baselines_are_counted_on_the_test_split(tmp_path: Path) -> None:
    report = compare(collected(tmp_path))
    one, two = report.results

    assert (report.train.tasks, report.train.verified, report.train.rejected) == (5, 5, 10)
    assert (report.test.tasks, report.test.verified, report.test.rejected) == (3, 3, 6)
    assert (report.train.without_verdict, report.test.without_verdict) == (0, 0)
    assert (report.train.without_feedback, report.test.without_feedback) == (5, 3)
    assert report.by_script == {SMALL[0]: (3, 1), SMALL[1]: (2, 2), SMALL[2]: (0, 0)}
    # Training holds three even tasks and two odd ones, so the frequency proposes ``grind`` first.
    assert (one.frequency, one.fixed_choice) == (1, 1)
    assert (two.frequency, two.fixed_choice) == (3, 1)
    assert one.random == pytest.approx(1)
    assert two.random == pytest.approx(2)
    assert one.stage_1 == one.stage_3 == (3, 3)
    assert (one.against_frequency.only_a, one.against_frequency.only_b) == (2, 0)
    assert (one.against_stage_1.only_a, one.against_stage_1.only_b) == (0, 0)


def test_goals_count_states_an_accepted_script_went_on_from(tmp_path: Path) -> None:
    data = collected(tmp_path)
    goals = compare(data).goals

    solved = {
        move.state
        for move in goal_transitions(parse_examples(data.content), DEFAULT_REWARD)
        if move.solved
    }
    assert solved == {"⊢ Even n", "⊢ Odd n", "⊢ simple"}
    assert goals.states == 3
    assert goals.stage_3 == (3, 3)
    assert goals.frequency == 1  # ``grind`` closes the even goal only
    assert (goals.against_frequency.only_a, goals.against_frequency.only_b) == (2, 0)


def test_a_script_without_a_verdict_is_counted_as_missing(tmp_path: Path) -> None:
    report = compare(collected(tmp_path), scripts=(*SMALL, "by never"))

    assert (report.train.without_verdict, report.test.without_verdict) == (5, 3)
    assert report.by_script["by never"] == (0, 0)


def test_the_comparison_refuses_data_it_cannot_measure(tmp_path: Path) -> None:
    data = collected(tmp_path)
    for checks in ((0,), (4,)):
        with pytest.raises(ValueError, match="between 1 and 3"):
            compare(data, checks=checks)
    with pytest.raises(ValueError, match="no test task"):
        compare(collected(tmp_path / "untested", {}))
    with pytest.raises(NoTrainingDataError):
        compare(collected(tmp_path / "bare", feedback=False))


def test_the_tables_name_spans_and_scripts(tmp_path: Path) -> None:
    report = compare(collected(tmp_path))
    one, two = report.results
    wide = one.model_copy(update={"stage_3": (1, 3)})
    text = markdown(report.model_copy(update={"results": (wide, two)}))

    assert "Gelöste Testaufgaben von 3." in text
    assert "| 1 | 1 bis 3 | 3 | 1 | 1 | 1,0 | 0 : 0 (p = 1,00) | 2 : 0 (p = 0,50) |" in text
    assert "| 3 | 1 | 2 : 0 (p = 0,50) |" in text
    assert "| Test | 3 | 3 | 6 | 0 | 3 |" in text
    assert "| `norm_num at *; omega` | 2 | 2 |" in text


def test_measure_writes_the_report_of_an_exported_dataset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data, store = collected(tmp_path), FileSystemArtifactStore(tmp_path / "artifacts")
    store.put(data.content, MEDIA_TYPE)
    export_version(data.manifest, store, tmp_path / "dataset")
    seen: list[StageReport] = []

    def small(dataset: Dataset, *, code_commit: str) -> StageReport:
        seen.append(compare(dataset, code_commit=code_commit))
        return seen[0]

    monkeypatch.setattr(stage_comparison, "compare_stages", small)
    output = tmp_path / "deep" / "report"
    command = ["measure", str(tmp_path / "dataset"), "--output", str(output)]

    assert main([*command, "--code-commit", COMMIT]) == 0
    assert StageReport.model_validate_json((output / "report.json").read_bytes()) == seen[0]
    assert (output / "table.md").read_bytes().decode() == markdown(seen[0])
    assert seen[0].dataset == data.manifest.content


def test_the_committed_report_follows_from_its_dataset() -> None:
    stored = StageReport.model_validate_json((REPORT_DIR / "report.json").read_bytes())
    data = Dataset(*load_export(REPORT_DIR / "dataset"))

    assert (stored.scripts, stored.seeds) == (SCRIPTS, SEEDS)
    assert tuple(r.checks for r in stored.results) == CHECKS
    assert compare_stages(data, code_commit=stored.code_commit) == stored
    assert (REPORT_DIR / "table.md").read_text(encoding="utf-8") == markdown(stored)
