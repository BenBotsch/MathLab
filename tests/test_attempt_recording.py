"""Proof agents record their attempt as start and end events (F-07.17)."""

import asyncio
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient

from mathlab.api import API_PREFIX, create_app
from mathlab.api.control import CommandRequest
from mathlab.api.runs import StartRunRequest
from mathlab.attempt_recording import AttemptSpec, hardware
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.event import EventEnvelope
from mathlab.model_adapter import FakeModelAdapter
from mathlab.testing.events import SAMPLE_ENVIRONMENT
from test_api_runs import ODD_SUM, SecondCallWaits, system
from test_golden_suite import SorryRejecting
from test_tactic_generator import TARGET, ScriptedVerifier, solve

ATTEMPT = str(UUID(int=7))
SPEC = AttemptSpec(
    problem_id=TARGET.problem_id,
    budget=AttemptBudget(model_calls=3, tokens=None, runtime_seconds=60.0),
    environment=SAMPLE_ENVIRONMENT,
    hardware="test:1 cpus",
)


def attempt_events(events: list[EventEnvelope]) -> tuple[dict[str, Any], dict[str, Any]]:
    """The single start and end event; fails if there is not exactly one of each."""
    (started,) = [e.payload for e in events if e.type == "proof.attempt.started"]
    (finished,) = [e.payload for e in events if e.type == "proof.attempt.finished"]
    assert started["attempt_id"] == finished["attempt_id"]
    return started, finished


def test_generator_records_one_attempt_around_its_proposals() -> None:
    model = FakeModelAdapter(["by linarith", "by omega"])
    _, sink, _ = solve(model, ScriptedVerifier("by omega"), TARGET, attempts=SPEC)
    started, finished = attempt_events(sink.events)
    types = [e.type for e in sink.events]
    assert types.index("proof.attempt.started") < types.index("proof.step.proposed")
    assert types.index("proof.attempt.finished") < types.index("agent.result.reported")
    assert started["attempt_id"] == ATTEMPT
    assert started["problem_id"] == str(TARGET.problem_id)
    assert started["formal_statement_id"] == str(TARGET.id)
    assert started["agent_id"] == "tactic" and started["strategy_id"] == "complete-proof"
    assert started["parent_attempt_id"] is None
    setup = started["setup"]
    assert setup["model"]["name"] == "claude-haiku-5-5"
    assert setup["model"]["prompt_version"] == "tactic-generator-v1"
    assert setup["environment"]["git_commit"] == SAMPLE_ENVIRONMENT.git_commit
    assert setup["hardware"] == "test:1 cpus" and setup["seed"] == 0
    assert finished["stop_reason"] == "proof_accepted"
    assert finished["model_calls"] == 2 and finished["unresolved_goals"] == 0
    assert finished["remaining_budget"]["model_calls"] == 1
    assert finished["input_tokens"] is not None


def test_generator_that_gives_up_closes_its_attempt() -> None:
    model = FakeModelAdapter(["by simp"] * 2)
    _, sink, _ = solve(model, ScriptedVerifier(), TARGET, max_proposals=2, attempts=SPEC)
    _, finished = attempt_events(sink.events)
    assert finished["stop_reason"] == "proposals_exhausted"
    assert finished["unresolved_goals"] == 1 and finished["model_calls"] == 2


def test_generator_without_spec_records_no_attempt() -> None:
    _, sink, _ = solve(FakeModelAdapter(["by omega"]), ScriptedVerifier("by omega"), TARGET)
    assert not sink.of("proof.attempt.started") and not sink.of("proof.attempt.finished")


def test_run_over_the_api_counts_its_attempt(tmp_path: Path) -> None:
    store, bus, runs, commands, backend = system(tmp_path)
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        r = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM})
        run_id = UUID(r.json()["run_id"])
        assert client.portal is not None
        client.portal.call(runs.wait, run_id)
        detail = client.get(f"{API_PREFIX}/runs/{run_id}").json()
    events = [e for e in store.events if e.run_id == run_id]
    started, finished = attempt_events(events)
    proposed = [e.payload for e in events if e.type == "proof.step.proposed"]
    assert {p["attempt_id"] for p in proposed} == {started["attempt_id"]}
    assert started["problem_id"] == r.json()["problem_id"]
    assert started["formal_statement_id"] == r.json()["statement_id"]
    assert started["strategy_id"] == "proof-search"
    assert finished["stop_reason"] == "proof_accepted"
    assert finished["model_calls"] == len(proposed)
    assert detail["run_metrics"]["proof_attempts"] == 1


def test_run_whose_proposals_all_fail_closes_its_attempt(tmp_path: Path) -> None:
    async def scenario() -> list[EventEnvelope]:
        store, _, runs, _, _ = system(
            tmp_path, model=lambda task: FakeModelAdapter(["sorry"] * 5), checker=SorryRejecting()
        )
        started = await runs.start(StartRunRequest(golden_task_id=ODD_SUM, model_calls=2))
        await asyncio.wait_for(runs.wait(started.run_id), 5)
        return list(store.events)

    _, finished = attempt_events(asyncio.run(scenario()))
    assert finished["stop_reason"] in {"proposals_exhausted", "budget_exhausted"}
    assert finished["unresolved_goals"] == 1


def test_pause_and_resume_keep_one_attempt(tmp_path: Path) -> None:
    """A pause cancels and requeues the search task; its rerun does not start a second attempt."""
    gate = asyncio.Event()
    model = SecondCallWaits(["sorry", "by simp"], gate)

    async def scenario() -> list[EventEnvelope]:
        store, _, runs, commands, _ = system(
            tmp_path, model=lambda task: model, control_timeout=0.05
        )
        started = await runs.start(StartRunRequest(golden_task_id=ODD_SUM, model_calls=2))
        run_id = started.run_id
        while len(model.prompts) < 2:
            await asyncio.sleep(0.01)
        trace = UUID(int=9)
        paused = await commands.submit(
            run_id,
            CommandRequest(
                command_id="p",
                type="run.pause",
                run_id=run_id,
                requested_by="user",
                expected_state_version=0,
            ),
            trace,
        )
        await commands.submit(
            run_id,
            CommandRequest(
                command_id="r",
                type="run.resume",
                run_id=run_id,
                requested_by="user",
                expected_state_version=paused.state_version,
            ),
            trace,
        )
        gate.set()
        await asyncio.wait_for(runs.wait(run_id), 2)
        return list(store.events)

    events = asyncio.run(scenario())
    _, finished = attempt_events(events)
    # The cancelled call never returned, so only the two answered calls count.
    assert finished["model_calls"] == 2
    assert finished["stop_reason"] == "proof_accepted"


def test_hardware_names_machine_and_cpus() -> None:
    assert hardware().endswith(" cpus")
