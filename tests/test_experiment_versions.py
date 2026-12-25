"""New experiment versions through the Control API (F-20.08, UI §10.1)."""

import asyncio
import json
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from mathlab.access import HumanRole, Principal
from mathlab.agents.experimental_agent import ExperimentalAgent
from mathlab.api.control import CommandRequest, CommandService
from mathlab.core.contracts import (
    EngineInfo,
    RequestContext,
    SimulationRequest,
    SimulationResponse,
)
from mathlab.core.event_types import (
    AgentStarted,
    CommandRejected,
    ExperimentVersionRequested,
    SimulationRunCompleted,
)
from mathlab.orchestrator import AgentContext, AgentTask, ExperimentChangeError, Orchestrator
from mathlab.storage.artifacts import FileSystemArtifactStore
from test_agent_follow_up import client_for
from test_api_control import NOW, TRACE, FakeController, MemoryStore, body, make_run, post

PROBLEM = UUID(int=2)
SPEC: dict[str, Any] = {
    "experiment": "sample",
    "parameters": {
        "expression": "x**2",
        "ranges": {"x": [-1, 1]},
        "samples": 10,
        "claim": {"relation": ">=", "bound": 0},
    },
    "seed": 7,
    "precision": "float64",
    "tolerance": 1e-9,
}
SIMULATION = UUID(int=11)


class SeededEngine:
    """Answers with what it was asked, so each version has a result of its own."""

    info = EngineInfo(name="numpy", version="2.3.4")

    def __init__(self) -> None:
        self.requests: list[SimulationRequest] = []

    async def simulate(self, request: SimulationRequest, ctx: RequestContext) -> SimulationResponse:
        self.requests.append(request)
        return SimulationResponse(
            summary={
                "count": request.parameters.get("samples", 1),
                "violations": 0,
                "seed": request.seed,
                "samples": [{"index": 0, "point": {"x": 0.5}, "value": request.seed}],
            }
        )


def simulation_task(**changes: Any) -> AgentTask:
    return AgentTask(
        task_id="t1",
        agent_id="experimental",
        input={"kind": "simulation", "problem_id": str(PROBLEM), "spec": {**SPEC, **changes}},
    )


def completed(store: MemoryStore) -> list[SimulationRunCompleted]:
    return [
        SimulationRunCompleted.model_validate(e.payload, strict=False)
        for e in store.events
        if e.type == "simulation.run.completed"
    ]


class Harness:
    """A run with the Experimental Agent that stays open until ``close``."""

    def __init__(self, artifacts: Path, task: AgentTask | None = None) -> None:
        self.store = MemoryStore()
        self.engine = SeededEngine()
        agent = ExperimentalAgent(
            self.engine, store=FileSystemArtifactStore(artifacts), clock=lambda: NOW
        )
        self.orch = Orchestrator(
            make_run(),
            self.store,
            {"experimental": agent, "idle": Idle()},
            clock=lambda: NOW,
            control_timeout=1.0,
        )
        self.service = CommandService(
            self.store, {self.orch.run.id: self.orch.control}, clock=lambda: NOW
        )
        self._tasks = [task or simulation_task(), AgentTask(task_id="idle", agent_id="idle")]
        self._running: asyncio.Task[Any] | None = None
        self._commands = 0

    async def start(self) -> None:
        self._running = asyncio.create_task(self.orch.execute(self._tasks))
        await asyncio.sleep(0.1)

    async def change(self, run_id: UUID, changes: dict[str, Any], **extra: Any) -> Any:
        parameters = {"simulation_run_id": str(run_id), "changes": changes} | extra
        self._commands += 1
        request = CommandRequest.model_validate(
            body(
                self.orch.run.id,
                "experiment.change_parameters",
                parameters=parameters,
                command_id=f"cmd-{self._commands}",
                expected_state_version=await self.service.state_version(self.orch.run.id),
            )
        )
        ack = await self.service.submit(self.orch.run.id, request, TRACE)
        await asyncio.sleep(0.1)
        return ack

    async def close(self) -> None:
        self.orch.stop()
        assert self._running is not None
        await asyncio.wait_for(self._running, 2)


class Idle:
    """Keeps the run open until it is stopped."""

    version = "1.0"

    async def run(self, task: AgentTask, ctx: AgentContext) -> Any:
        while True:
            await asyncio.sleep(0.01)
            await ctx.checkpoint()


def test_changed_parameters_make_a_new_version_and_keep_the_old_one(tmp_path: Path) -> None:
    async def scenario() -> Harness:
        h = Harness(tmp_path)
        await h.start()
        before = [e.model_copy() for e in h.store.events]
        [first] = completed(h.store)
        ack = await h.change(
            first.simulation_run_id,
            {"seed": 8, "parameters": {"samples": 20}},
            reason="more points",
        )
        assert not isinstance(ack, CommandRejected)
        assert h.store.events[: len(before)] == before
        await h.close()
        return h

    h = asyncio.run(scenario())
    first, second = completed(h.store)
    assert [first.version, second.version] == [1, 2]
    assert (first.derived_from, second.derived_from) == (None, first.simulation_run_id)
    assert second.simulation_run_id != first.simulation_run_id
    assert (first.seed, first.parameters["samples"]) == (7, 10)
    assert (second.seed, second.parameters["samples"]) == (8, 20)
    assert second.parameters["expression"] == "x**2"
    assert second.experiment == first.experiment == "sample"
    assert [r.seed for r in h.engine.requests] == [7, 8]
    [requested] = [
        ExperimentVersionRequested.model_validate(e.payload, strict=False)
        for e in h.store.events
        if e.type == "experiment.version.requested"
    ]
    assert requested.origin_simulation_run_id == first.simulation_run_id
    assert (requested.version, requested.reason) == (2, "more points")
    assert requested.changes == {"seed": 8, "parameters": {"samples": 20}}
    started = [
        AgentStarted.model_validate(e.payload, strict=False)
        for e in h.store.events
        if e.type == "agent.started"
    ]
    assert [s.task_id for s in started if s.agent_id == "experimental"][1] == requested.task_id


def test_the_results_of_both_versions_stay_separately_retrievable(tmp_path: Path) -> None:
    async def scenario() -> Harness:
        h = Harness(tmp_path)
        await h.start()
        [first] = completed(h.store)
        await h.change(first.simulation_run_id, {"seed": 99})
        await h.close()
        return h

    h = asyncio.run(scenario())
    first, second = completed(h.store)
    assert first.result_artifact is not None and second.result_artifact is not None
    assert first.result_artifact != second.result_artifact
    store = FileSystemArtifactStore(tmp_path)
    assert json.loads(store.get(first.result_artifact))["seed"] == 7
    assert json.loads(store.get(second.result_artifact))["seed"] == 99
    samples: dict[str, list[Any]] = {}
    for e in h.store.events:
        if e.type == "simulation.sample.received":
            samples.setdefault(str(e.payload["simulation_run_id"]), []).append(e.payload["values"])
    assert samples[str(first.simulation_run_id)][0]["value"] == 7
    assert samples[str(second.simulation_run_id)][0]["value"] == 99


def test_a_version_of_a_version_starts_from_its_settings_and_counts_on(tmp_path: Path) -> None:
    async def scenario() -> Harness:
        h = Harness(tmp_path)
        await h.start()
        [first] = completed(h.store)
        await h.change(first.simulation_run_id, {"seed": 8})
        second = completed(h.store)[1]
        await h.change(second.simulation_run_id, {"parameters": {"samples": 30}})
        await h.change(first.simulation_run_id, {"precision": "float32"})
        await h.close()
        return h

    h = asyncio.run(scenario())
    first, second, third, fourth = completed(h.store)
    assert [r.version for r in (first, second, third, fourth)] == [1, 2, 3, 4]
    assert third.derived_from == second.simulation_run_id
    assert (third.seed, third.parameters["samples"]) == (8, 30)
    assert fourth.derived_from == first.simulation_run_id
    assert (fourth.seed, fourth.precision) == (7, "float32")


def test_unusable_requests_are_refused(tmp_path: Path) -> None:
    async def scenario() -> None:
        h = Harness(tmp_path)
        await h.start()
        [first] = completed(h.store)
        run_id = first.simulation_run_id
        with pytest.raises(ExperimentChangeError, match="not part of this run"):
            h.orch.control.change_experiment(uuid4(), {"seed": 1})
        with pytest.raises(ExperimentChangeError, match="leave the settings"):
            h.orch.control.change_experiment(run_id, {"seed": 7})
        with pytest.raises(ExperimentChangeError, match="unknown settings"):
            h.orch.control.change_experiment(run_id, {"experiment": "scan"})
        with pytest.raises(ExperimentChangeError, match="invalid"):
            h.orch.control.change_experiment(run_id, {"precision": "float16"})
        with pytest.raises(ExperimentChangeError, match="must be an object"):
            h.orch.control.change_experiment(run_id, {"parameters": 3})
        assert [e.type for e in h.store.events if e.type == "experiment.version.requested"] == []
        await h.close()
        with pytest.raises(ExperimentChangeError, match="run has ended"):
            h.orch.control.change_experiment(run_id, {"seed": 1})

    asyncio.run(scenario())


def test_a_sweep_has_no_single_setting_to_change(tmp_path: Path) -> None:
    sweep = AgentTask(
        task_id="t1",
        agent_id="experimental",
        input={
            "kind": "sweep",
            "problem_id": str(PROBLEM),
            "sweep": {
                "study": "sign_changes",
                "expression": "x**2 - 2",
                "variable": "x",
                "low": 0,
                "high": 2,
            },
        },
    )

    async def scenario() -> None:
        h = Harness(tmp_path, sweep)
        await h.start()
        runs = completed(h.store)
        assert runs
        with pytest.raises(ExperimentChangeError, match="single simulation"):
            h.orch.control.change_experiment(runs[0].simulation_run_id, {"seed": 1})
        await h.close()

    asyncio.run(scenario())


def change(run_id: UUID, **overrides: Any) -> dict[str, Any]:
    parameters = {"simulation_run_id": str(SIMULATION), "changes": {"seed": 3}}
    return body(run_id, "experiment.change_parameters", parameters=parameters) | overrides


def test_the_command_reaches_the_run() -> None:
    controller = FakeController()
    client, _ = client_for(controller)
    payload = change(
        controller.run.id,
        parameters={
            "simulation_run_id": str(SIMULATION),
            "changes": {"seed": 3, "parameters": {"samples": 5}, "tolerance": 0.5},
            "reason": "finer",
        },
    )
    response = post(client, controller.run.id, payload)
    assert response.status_code == 200, response.text
    assert controller.calls == [
        f"change_experiment:{SIMULATION}:"
        "[('parameters', {'samples': 5}), ('seed', 3), ('tolerance', 0.5)]:finer"
    ]


@pytest.mark.parametrize(
    ("parameters", "reason"),
    [
        ({}, "parameters.simulation_run_id must be a UUID"),
        ({"simulation_run_id": "x"}, "parameters.simulation_run_id must be a UUID"),
        ({"simulation_run_id": str(SIMULATION)}, "parameters.changes must be a non-empty object"),
        (
            {"simulation_run_id": str(SIMULATION), "changes": {}},
            "parameters.changes must be a non-empty object",
        ),
        (
            {"simulation_run_id": str(SIMULATION), "changes": {"experiment": "scan"}},
            "parameters.changes names unknown settings ['experiment']; "
            "changeable: ['parameters', 'precision', 'seed', 'tolerance']",
        ),
        (
            {"simulation_run_id": str(SIMULATION), "changes": {"parameters": [1]}},
            "parameters.changes.parameters must be an object",
        ),
        (
            {"simulation_run_id": str(SIMULATION), "changes": {"seed": True}},
            "parameters.changes.seed must be an integer",
        ),
        (
            {"simulation_run_id": str(SIMULATION), "changes": {"precision": "float16"}},
            "parameters.changes.precision must be float32 or float64",
        ),
        (
            {"simulation_run_id": str(SIMULATION), "changes": {"tolerance": -1}},
            "parameters.changes.tolerance must be a number of at least 0",
        ),
        (
            {"simulation_run_id": str(SIMULATION), "changes": {"seed": 1}, "reason": ""},
            "parameters.reason must be a non-empty string",
        ),
    ],
)
def test_invalid_commands_are_rejected(parameters: dict[str, Any], reason: str) -> None:
    controller = FakeController()
    client, store = client_for(controller)
    payload = change(controller.run.id, parameters=parameters)
    response = post(client, controller.run.id, payload)
    assert response.status_code == 422, response.text
    [audit] = store.audits()
    assert CommandRejected.model_validate(audit.payload, strict=False).reason == reason
    assert controller.calls == []


def test_a_command_with_an_agent_is_rejected() -> None:
    controller = FakeController()
    client, _ = client_for(controller)
    response = post(client, controller.run.id, change(controller.run.id, agent_id="prover"))
    assert response.status_code == 422, response.text
    assert controller.calls == []


def test_viewer_may_not_change_an_experiment() -> None:
    controller = FakeController()
    client, _ = client_for(controller, Principal("viewer", HumanRole.OBSERVER))
    response = post(client, controller.run.id, change(controller.run.id))
    assert response.status_code == 403, response.text
    assert controller.calls == []
