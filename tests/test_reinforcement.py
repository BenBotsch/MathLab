"""Stage 3: policy and value from checked Lean interactions (F-12.16)."""

import asyncio
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid5

import pytest

from mathlab.benchmarks.golden_suite import confirm_source
from mathlab.benchmarks.policy_baseline import training_stream
from mathlab.core.state_snapshot import content_fingerprint
from mathlab.core.status import VerificationStatus
from mathlab.reinforcement import COMPUTE_SHARE, goal_transitions, statement_transitions
from mathlab.replay_buffer import Dataset, Recipe, ReplayExample, build_dataset, parse_examples
from mathlab.replay_marks import MARKED, replay_marks
from mathlab.reward import DEFAULT_REWARD
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.tactic_signals import TacticReplayer, checked_steps
from mathlab.testing.events import (
    Log,
    attempt_finished,
    attempt_started,
    step_proposed,
    step_rejected,
    step_verified,
    tactic_checked,
)
from mathlab.training import (
    GOAL_TACTIC_HEAD,
    TACTIC_HEAD,
    Model,
    NoTrainingDataError,
    Stage,
    Trained,
    train,
    value_head,
)
from mathlab.training_cycle import evaluate

NOW = datetime(2026, 12, 25, tzinfo=UTC)
IMAGE = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")
SHAPED = DEFAULT_REWARD.model_copy(update={"version": "shaped", "gamma": 0.5})
START, GOOD, BAD = "start goal", "promising state", "dead end"
COST = DEFAULT_REWARD.weights.compute * COMPUTE_SHARE
ERROR = DEFAULT_REWARD.weights.errors

type Script = tuple[bool | None, list[tuple[str, list[str], list[str] | None]]]
"""The verdict of the checker and ``(tactic, goals before, goals after)`` per tactic."""

SOLVED: Script = (True, [("close", [GOOD], [])])
"""The promising state is solved, but in another task."""
SCRIPTS: list[Script] = [
    (False, [("towards", [START], [GOOD]), ("wrong", [GOOD], None)]),
    (False, [("away", [START], [BAD]), ("wrong", [BAD], None)]),
]
"""Both scripts fail with the same reward; only the states in between tell them apart."""


def uid(text: str) -> UUID:
    return uuid5(UUID(int=0), text)


def run(
    name: str, *scripts: Script, message: str = "type mismatch", fingerprint: str | None = None
) -> Log:
    log, statement = Log(uid(f"run {name}")), f"theorem t : {name}"
    attempt, statement_id = uid(f"attempt {name}"), uid(f"statement {name}")
    log.add(
        "run.created",
        {
            "problem_id": str(uid(name)),
            "title": name,
            "mode": "ASSISTED_REDISCOVERY",
            "max_model_calls": 9,
            "max_runtime_seconds": 9,
            "statement_id": str(statement_id),
            "statement_hash": f"hash of {name}",
            "lean_code": statement,
        },
    )
    log.add(
        "proof.attempt.started",
        attempt_started(attempt, problem_id=str(uid(name)), formal_statement_id=str(statement_id)),
    )
    for place, (verdict, tactics) in enumerate(scripts):
        step = uid(f"step {name} {place}")
        script = "by\n  " + "\n  ".join(tactic for tactic, _, _ in tactics)
        before = fingerprint or content_fingerprint([statement])
        log.add(
            "proof.step.proposed",
            step_proposed(step, attempt, tactic=script, state_before_fingerprint=before),
        )
        if verdict:
            log.add("proof.step.verified", step_verified(step, uid(f"result {step}")))
            log.add(
                "proof.completed",
                {"attempt_id": str(attempt), "verification_result_id": str(uid(f"result {step}"))},
            )
        elif verdict is False:
            log.add("proof.step.rejected", step_rejected(step, message=message))
        for index, (tactic, goals, after) in enumerate(tactics):
            log.add(
                "proof.tactic.checked", tactic_checked(step, attempt, index, tactic, goals, after)
            )
    log.add("proof.attempt.finished", attempt_finished(attempt))
    for item in replay_marks(log.events):
        log.add(MARKED, item.model_dump(mode="json"))
    return log


def dataset(tmp_path: Path, *logs: Log, test_problems: tuple[UUID, ...] = ()) -> Dataset:
    return build_dataset(
        "replay",
        {log.events[0].run_id: log.events for log in logs},
        Recipe(test_share=0.0, test_problems=test_problems),
        FileSystemArtifactStore(tmp_path),
        NOW,
    )


def examples(tmp_path: Path, *logs: Log) -> tuple[ReplayExample, ...]:
    return parse_examples(dataset(tmp_path, *logs).content)


def fit(data: Dataset) -> Trained:
    return train(Stage.REINFORCEMENT, data.manifest, data.content, code_commit="0" * 40, seed=1)


def test_an_episode_ends_with_the_verdict_and_pays_per_tactic(tmp_path: Path) -> None:
    proof: Script = (True, [("split", ["a"], ["b", "c"]), ("close", ["b", "c"], [])])
    first, last = goal_transitions(examples(tmp_path, run("x", proof)), DEFAULT_REWARD)

    assert (first.state, first.action, first.next_state) == ("a", "split", "b\n\nc")
    assert (last.state, last.next_state) == ("b\n\nc", None)
    assert first.reward == pytest.approx(-COST)
    assert last.reward == last.outcome == pytest.approx(1 - COST)
    assert first.outcome == pytest.approx(1 - 2 * COST)
    assert first.solved
    assert last.solved

    (whole,) = statement_transitions(examples(tmp_path, run("x", proof)), DEFAULT_REWARD)
    assert (whole.state, whole.action) == ("theorem t : x", "by\n  split\n  close")
    assert whole.outcome == pytest.approx(1 - COST)


def test_a_rejected_script_costs_one_error_at_its_last_tactic(tmp_path: Path) -> None:
    open_goal: Script = (False, [("towards", [START], [GOOD])])
    moves = goal_transitions(examples(tmp_path, run("x", SCRIPTS[0], open_goal)), DEFAULT_REWARD)

    assert [m.reward for m in moves] == pytest.approx([-COST, -COST - ERROR, -COST - ERROR])
    assert not any(m.solved for m in moves)


def test_shaping_uses_the_discount_of_the_reward_and_keeps_the_order(tmp_path: Path) -> None:
    proof: Script = (True, [("split", ["a"], ["b", "c"]), ("close", ["b", "c"], [])])
    first, last = goal_transitions(examples(tmp_path, run("x", proof)), SHAPED)

    # Potentials: -1/20 for one open goal, -2/20 for two, 0 at the end.
    assert last.reward == pytest.approx(1 - COST + 2 / 20)
    assert first.reward == pytest.approx(-COST - 0.5 * 2 / 20 + 1 / 20)
    # Shaping only adds -potential(first state) to the discounted sum.
    assert first.outcome == pytest.approx(-COST + 0.5 * (1 - COST) + 1 / 20)


@pytest.mark.parametrize(
    ("script", "message"),
    [
        ((None, [("close", [START], [])]), ""),  # never judged by the checker
        ((False, [("close", [START], [])]), "timeout"),  # the REPL closed it, the checker did not
        ((False, [("wrong", [START], None)]), "error: rejected axioms: sorryAx"),
        ((True, [("towards", [START], [GOOD])]), ""),  # feedback of an accepted script is cut off
        ((True, []), ""),
    ],
)
def test_unchecked_and_contradicting_steps_change_nothing(
    tmp_path: Path, script: Script, message: str
) -> None:
    found = examples(tmp_path / "a", run("x", script, message=message or "type mismatch"))
    assert goal_transitions(found, DEFAULT_REWARD) == []

    solved, others = run("known", SOLVED), run("tried", *SCRIPTS)
    if script[0] is None:
        extra = run("x", script)
        with_step = fit(dataset(tmp_path / "b", solved, others, extra))
        assert with_step.model == fit(dataset(tmp_path / "c", solved, others)).model


@pytest.mark.parametrize(
    ("message", "kept"),
    [
        ("warning: uses sorry\nerror: rejected axioms: sorryAx\naxioms: sorryAx", 0),
        ("error: rejected axioms: my.ax\naxioms: my.ax", 0),
        ("error: unsolved goals\nerror: rejected axioms: sorryAx, my.ax", 0),
        # Lean fills the gap of a failed proof with sorryAx, which is no use of an axiom.
        ("error: unsolved goals\nerror: rejected axioms: sorryAx\naxioms: sorryAx", 1),
    ],
)
def test_a_rejected_axiom_excludes_the_whole_script(
    tmp_path: Path, message: str, kept: int
) -> None:
    found = examples(tmp_path, run("x", (False, [("wrong", [START], None)]), message=message))

    assert len(statement_transitions(found, DEFAULT_REWARD)) == kept
    assert len(goal_transitions(found, DEFAULT_REWARD)) == kept


def test_steps_for_a_lemma_are_not_read(tmp_path: Path) -> None:
    found = examples(tmp_path, run("x", SCRIPTS[0], fingerprint="state of a lemma"))

    assert statement_transitions(found, DEFAULT_REWARD) == []
    assert goal_transitions(found, DEFAULT_REWARD) == []


def test_a_revoked_verdict_is_no_success(tmp_path: Path) -> None:
    (example,) = examples(tmp_path, run("x", SOLVED))
    revoked = example.model_copy(
        update={"verification_status": VerificationStatus.REJECTED, "sft_eligible": False}
    )

    assert len(goal_transitions([example], DEFAULT_REWARD)) == 1
    assert goal_transitions([revoked], DEFAULT_REWARD) == []
    assert statement_transitions([revoked], DEFAULT_REWARD) == []


def test_an_interrupted_replay_blames_no_tactic(tmp_path: Path) -> None:
    (example,) = examples(tmp_path, run("x", SCRIPTS[0]))
    (step,) = example.steps
    partial = step.model_copy(update={"tactics": step.tactics[:1]})

    cut = example.model_copy(update={"steps": (partial,)})
    assert goal_transitions([cut], DEFAULT_REWARD) == []
    assert len(statement_transitions([cut], DEFAULT_REWARD)) == 1


def test_tactic_feedback_tells_failed_scripts_apart(tmp_path: Path) -> None:
    trained = fit(dataset(tmp_path, run("known", SOLVED), run("tried", *SCRIPTS)))
    model = Model.model_validate_json(trained.model)

    ranked = model.rank(GOAL_TACTIC_HEAD, START)
    assert ranked.index("towards") < ranked.index("away")
    assert model.rank(GOAL_TACTIC_HEAD, GOOD)[0] == "close"
    values = [model.value(GOAL_TACTIC_HEAD, state) for state in (GOOD, BAD)]
    assert values[0] > values[1]
    assert model.value(TACTIC_HEAD, "theorem t : known") > model.value(
        TACTIC_HEAD, "theorem t : tried"
    )
    assert trained.report.train_cases == {
        TACTIC_HEAD: 3,
        value_head(TACTIC_HEAD): 3,
        GOAL_TACTIC_HEAD: 5,
        value_head(GOAL_TACTIC_HEAD): 5,
    }
    assert trained.report.train_score[GOAL_TACTIC_HEAD] == 1.0


def test_the_test_split_is_measured_per_state(tmp_path: Path) -> None:
    held = run("held", SOLVED, SCRIPTS[1])
    unsolved = run("held", SCRIPTS[1])
    train_logs = (run("known", SOLVED), run("tried", *SCRIPTS))
    measured, empty = (
        fit(dataset(tmp_path / name, *train_logs, log, test_problems=(uid("held"),)))
        for name, log in (("a", held), ("b", unsolved))
    )

    assert measured.model == empty.model
    assert measured.report.test_score[GOAL_TACTIC_HEAD] == 1.0
    assert empty.report.test_score[GOAL_TACTIC_HEAD] is None
    assert empty.report.test_score[value_head(TACTIC_HEAD)] is None
    assert measured.report.test_cases[GOAL_TACTIC_HEAD] == 3


def test_the_gate_can_measure_the_model(tmp_path: Path) -> None:
    logs = (run("known", SOLVED), run("tried", *SCRIPTS), run("held", SOLVED))
    data = dataset(tmp_path, *logs, test_problems=(uid("held"),))

    evaluation = evaluate(fit(data).model, data, checks=1, now=NOW).evaluation
    assert list((evaluation.outcomes or {}).values()) == [True]


def test_verdicts_without_tactic_feedback_are_not_enough(tmp_path: Path) -> None:
    with pytest.raises(NoTrainingDataError, match="mathlab-tactics replay"):
        fit(dataset(tmp_path, run("x", (True, []))))


@pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_real_lean_interactions_train_a_reproducible_model(tmp_path: Path) -> None:
    from mathlab.agents.verification_agent import VerificationAgent
    from mathlab.engines.lean_check import LeanChecker
    from mathlab.engines.lean_repl import LeanReplEngine

    store = FileSystemArtifactStore(tmp_path / "artifacts")
    statement = "theorem t (a b : Nat) (h : a = b) : b = a ∧ a + 0 = b"
    target = confirm_source(statement, "test", NOW)
    checker = LeanChecker(str(IMAGE), targets={target.id: target}.get)
    streams = {}
    replayer = TacticReplayer(lambda: LeanReplEngine(image=str(IMAGE)), lambda: NOW)
    try:
        for script in (
            "by\n  constructor\n  · exact h.symm\n  · exact h",
            "by\n  constructor\n  · exact h\n  · exact h",
            "by\n  exact h",
        ):
            events = training_stream(
                "t", target, script, checker, VerificationAgent(checker, store)
            )
            run_id = events[0].run_id
            assert run_id is not None
            result = asyncio.run(replayer.replay(checked_steps(events, store)))
            assert result.skipped == ()
            log = Log(run_id)
            log.events = list(events)
            for draft in result.drafts:
                log.add(draft.type, draft.payload)
            streams[run_id] = log.events
    finally:
        replayer.close()
    data = build_dataset("lean", streams, Recipe(test_share=0.0), store, NOW)

    first = fit(data)
    assert first == fit(data)
    # Three tactics of the proof, two of the script that fails at its second, one of the last.
    assert first.report.train_cases[GOAL_TACTIC_HEAD] == 6
    assert first.report.train_cases[TACTIC_HEAD] == 3
    model = Model.model_validate_json(first.model)
    start = goal_transitions(parse_examples(data.content), DEFAULT_REWARD)[0].state
    assert model.rank(GOAL_TACTIC_HEAD, start)[0] == "constructor"
    assert "constructor" in model.rank(TACTIC_HEAD, statement)[0]
