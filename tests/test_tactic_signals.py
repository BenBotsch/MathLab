"""Lean feedback per tactic of recorded proof steps (F-12.06)."""

import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid5

import pytest

from mathlab import tactic_signals
from mathlab.core.contracts import EngineTimeoutError, EngineUnavailableError
from mathlab.core.event_types import ProofTacticChecked, validate_payload
from mathlab.core.state_snapshot import SnapshotGoal, StateSnapshot
from mathlab.engines.lean_repl import LeanReplEngine
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.events import EventDraft
from mathlab.tactic_signals import (
    TacticReplayer,
    checked_steps,
    main,
    split_tactics,
)
from mathlab.testing.events import Log, step_proposed, step_rejected, step_verified

NOW = datetime(2026, 12, 23, tzinfo=UTC)
STATEMENT = "theorem t (n : Nat) : n + 0 = n ∧ 0 + n = n"
IMAGE = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")


def uid(text: str) -> UUID:
    return uuid5(UUID(int=0), text)


@pytest.mark.parametrize(
    ("proof", "tactics"),
    [
        ("by simp", ("simp",)),
        ("by intro x; simp", ("intro x; simp",)),
        ("by\n  intro n\n  -- note\n\n  simp", ("intro n", "simp")),
        (
            "by\n  induction n with\n  | zero => rfl\n  | succ k ih =>\n    simp\n  done",
            ("induction n with\n| zero => rfl\n| succ k ih =>\n  simp", "done"),
        ),
        ("by\n  constructor\n  · simp\n  · omega", ("constructor", "· simp", "· omega")),
        ("by\n  exact ⟨by simp,\n  by omega⟩", ("exact ⟨by simp,\nby omega⟩",)),
        ('by\n  trace "("\n  simp', ('trace "("', "simp")),
        ("by intro x\n  simp", ("intro x", "simp")),
        ("by\n  /- first (\n  second -/\n  simp\n  done", ("simp", "done")),
        ('by\n  trace "/-"\n  simp', ('trace "/-"', "simp")),
        ("Nat.add_zero n", ()),
        ("bytes n", ()),
    ],
)
def test_a_script_is_split_into_its_outermost_tactics(proof: str, tactics: tuple[str, ...]) -> None:
    assert split_tactics(proof) == tactics


def log(*steps: tuple[str, str, bool | None]) -> Log:
    """A run with one proposal per ``(name, proof, verdict)``; ``None`` means unchecked."""
    result = Log(uid("run"))
    result.add(
        "run.created",
        {
            "problem_id": str(uid("problem")),
            "title": "t",
            "mode": "ASSISTED_REDISCOVERY",
            "max_model_calls": 9,
            "max_runtime_seconds": 9,
            "statement_id": str(uid("statement")),
            "statement_hash": "hash",
            "lean_code": STATEMENT,
        },
    )
    for name, proof, verified in steps:
        step = uid(name)
        result.add("proof.step.proposed", step_proposed(step, uid("attempt"), tactic=proof))
        if verified:
            result.add("proof.step.verified", step_verified(step, uid(f"result {name}")))
        elif verified is False:
            result.add("proof.step.rejected", step_rejected(step))
    return result


class FakeRepl:
    """Stands for the REPL: a tactic named ``bad`` fails, ``slow`` times out."""

    def __init__(self) -> None:
        self.commands: list[str] = []

    def send(self, command: dict[str, Any]) -> dict[str, Any]:
        if "tactic" not in command:
            if "import" in command["cmd"]:
                return {"env": 0}
            return {"env": 1, "sorries": [{"proofState": 0, "goal": "⊢ goal"}]}
        tactic = command["tactic"]
        self.commands.append(tactic)
        if tactic == "bad":
            return {"message": "simp made no progress"}
        if tactic == "slow":
            raise TimeoutError
        goals = [] if tactic.startswith("close") else [f"⊢ after {tactic}"]
        return {"proofState": command["proofState"] + 1, "goals": goals}

    def kill(self) -> None:
        pass


class SlowEngine(LeanReplEngine):
    async def apply_tactic(self, state_id: int, tactic: str, ctx: Any) -> Any:
        if tactic == "slow":
            raise EngineTimeoutError("too slow", trace_id=ctx.trace_id)
        if tactic == "crash":
            raise EngineUnavailableError("gone", trace_id=ctx.trace_id)
        return await super().apply_tactic(state_id, tactic, ctx)


def replay(tmp_path: Path, events: Log, repl: FakeRepl) -> tuple[list[ProofTacticChecked], Any]:
    """Replay with a fake REPL and append the signals to ``events``."""
    replayer = TacticReplayer(lambda: SlowEngine(repl), lambda: NOW)
    steps = checked_steps(events.events, FileSystemArtifactStore(tmp_path))
    result = asyncio.run(replayer.replay(steps))
    replayer.close()
    payloads = []
    for draft in result.drafts:
        assert isinstance(draft, EventDraft)
        event = events.add(draft.type, draft.payload, parent_event_id=draft.parent_event_id)
        payload = validate_payload(event)
        assert isinstance(payload, ProofTacticChecked)
        payloads.append(payload)
    return payloads, result


def test_every_signal_is_bound_to_a_checked_step(tmp_path: Path) -> None:
    events = log(
        ("ok", "by\n  step\n  close", True),
        ("no", "by\n  step\n  bad\n  close", False),
        ("open", "by close", None),
        ("term", "Nat.le_refl 0", True),
    )
    verdicts = {e.payload["step_id"]: e.event_id for e in events.events if "step." in e.type[6:]}

    signals, result = replay(tmp_path, events, FakeRepl())

    assert [(s.step_id, s.index, s.tactic, s.goals_after) for s in signals] == [
        (uid("ok"), 0, "step", ("⊢ after step",)),
        (uid("ok"), 1, "close", ()),
        (uid("no"), 0, "step", ("⊢ after step",)),
        (uid("no"), 1, "bad", None),
    ]
    assert signals[1].goals_before == ("⊢ after step",)
    assert signals[3].message == "simp made no progress"
    assert result.skipped == ((uid("term"), "not a tactic proof"),)
    assert all(d.parent_event_id == verdicts[d.payload["step_id"]] for d in result.drafts)


def test_sorry_and_a_timeout_count_as_failures(tmp_path: Path) -> None:
    events = log(("a", "by\n  sorry\n  close", False), ("b", "by\n  slow\n  close", False))
    repl = FakeRepl()

    signals, _ = replay(tmp_path, events, repl)

    assert [(s.tactic, s.goals_after, s.message) for s in signals] == [
        ("sorry", None, "uses sorry or admit"),
        ("slow", None, "too slow"),
    ]
    assert repl.commands == []


def test_a_second_replay_only_completes_what_is_missing(tmp_path: Path) -> None:
    events = log(("ok", "by\n  step\n  close", True), ("no", "by bad", False))
    signals, _ = replay(tmp_path, events, FakeRepl())
    repl = FakeRepl()

    assert replay(tmp_path, events, repl)[0] == []
    assert repl.commands == []

    partial = log(("ok", "by\n  step\n  close", True))
    partial.add("proof.tactic.checked", signals[0].model_dump(mode="json"))
    assert [s.index for s in replay(tmp_path, partial, FakeRepl())[0]] == [1]


def test_a_failed_tactic_needs_a_message() -> None:
    values: dict[str, Any] = {
        "step_id": uid("s"),
        "attempt_id": uid("a"),
        "index": 0,
        "tactic": "simp",
        "goals_before": (),
        "goals_after": None,
        "checker": "lean-repl",
        "checker_version": "v",
    }
    with pytest.raises(ValueError, match="message"):
        ProofTacticChecked(**values)


def add_step(events: Log, name: str, goal: str, node: str) -> None:
    """A rejected step made for ``goal`` on ``node``."""
    before = StateSnapshot(goals=(SnapshotGoal(proof_node_id=uid(node), goal=goal),))
    proposal = step_proposed(uid(name), uid("attempt"), tactic="by close")
    proposal |= {
        "state_before": before.model_dump(mode="json"),
        "state_before_fingerprint": before.fingerprint,
    }
    events.add("proof.step.proposed", proposal, proof_node_id=uid(node))
    events.add("proof.step.rejected", step_rejected(uid(name)), proof_node_id=uid(node))


def test_a_step_is_replayed_against_the_statement_it_was_made_for(tmp_path: Path) -> None:
    events = log(("old lemma step", "by close", False))
    lemma = "theorem helper : True"
    add_step(events, "root", STATEMENT, "root node")
    add_step(events, "lemma", lemma, "lemma node")
    add_step(events, "state", "⊢ True", "root node")

    steps = checked_steps(events.events, FileSystemArtifactStore(tmp_path))

    assert {s.step_id: s.statement for s in steps} == {
        uid("old lemma step"): STATEMENT,
        uid("root"): STATEMENT,
        uid("lemma"): lemma,
        uid("state"): None,
    }
    _, result = replay(tmp_path, events, FakeRepl())
    assert result.skipped == ((uid("state"), "the checked statement is not recorded"),)


def test_a_crashing_repl_skips_only_its_step(tmp_path: Path) -> None:
    events = log(("a", "by crash", False), ("b", "by close", True))

    signals, result = replay(tmp_path, events, FakeRepl())

    assert [s.step_id for s in signals] == [uid("b")]
    assert result.skipped == ((uid("a"), "the REPL stopped: gone"),)


class FakeStore:
    """The part of the event store the command uses."""

    def __init__(self, *runs: Log) -> None:
        self.runs = {run.events[0].run_id: run for run in runs}
        self.drafts: dict[UUID, EventDraft] = {}

    def migrate(self) -> None:
        pass

    def run_ids(self) -> list[UUID]:
        return list(self.runs)

    def read(self, run_id: UUID) -> list[Any]:
        return list(self.runs[run_id].events)

    def append(self, draft: EventDraft) -> None:
        assert draft.event_id not in self.drafts
        self.drafts[draft.event_id] = draft
        self.runs[draft.run_id].add(draft.type, draft.payload)


def test_the_command_appends_the_signals_of_all_runs_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # A fork repeats the step id of its source in another run.
    source = log(("a", "by close", False))
    fork = Log(uid("fork"))
    for event in source.events:
        fork.add(event.type, event.payload)
    store = FakeStore(source, fork)
    monkeypatch.setattr(tactic_signals, "database_url", lambda env: "postgresql://test")
    monkeypatch.setattr(tactic_signals, "PostgresEventStore", lambda url: store)
    monkeypatch.setattr(tactic_signals, "LeanReplEngine", lambda image: SlowEngine(FakeRepl()))
    env = {"MATHLAB_ARTIFACT_DIR": str(tmp_path)}

    assert main(["replay"], env) == 0
    assert "2 tactic signals" in capsys.readouterr().out
    assert main(["replay"], env) == 0
    assert len(store.drafts) == 2


def test_the_command_reports_a_missing_database(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["replay"], {}) == 1
    assert capsys.readouterr().err.startswith("error: ")


@pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_real_lean_gives_feedback_per_tactic(tmp_path: Path) -> None:
    events = log(
        ("ok", "by\n  constructor\n  · simp\n  · simp", True),
        ("no", "by\n  constructor\n  exact rfl\n  exact rfl", False),
        (
            "arms",
            "by\n  constructor\n  · simp\n  · induction n with\n    | zero => rfl\n"
            "    | succ k ih => omega",
            True,
        ),
    )
    replayer = TacticReplayer(lambda: LeanReplEngine(image=str(IMAGE)), lambda: NOW)
    steps = checked_steps(events.events, FileSystemArtifactStore(tmp_path))
    try:
        result = asyncio.run(replayer.replay(steps))
    finally:
        replayer.close()

    assert result.skipped == ()
    signals = [ProofTacticChecked.model_validate_json(_json(d)) for d in result.drafts]
    ok = [s for s in signals if s.step_id == uid("ok")]
    assert [len(s.goals_after or ()) for s in ok] == [2, 1, 0]
    assert [s.goals_after for s in signals if s.step_id == uid("arms")][-1] == ()
    assert [s.goals_after is None for s in signals if s.step_id == uid("no")] == [
        False,
        False,
        True,
    ]


def _json(draft: EventDraft) -> str:
    return json.dumps(draft.payload)
