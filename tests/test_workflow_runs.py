"""Workflow runs with the Verification Agent behind the check steps (F-22.09)."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from mathlab.api import API_PREFIX, create_app
from mathlab.api.control import CommandService
from mathlab.api.read import ReadBackend
from mathlab.api.runs import RunLauncher
from mathlab.bus import ResearchEventBus
from mathlab.core.contracts import RequestContext, VerifyRequest
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import validate_payload
from mathlab.core.payloads.workflow import WorkflowRunStarted
from mathlab.core.workflow import Workflow
from mathlab.engines.lean_check import CheckOutcome
from mathlab.method_selection import MethodSelectionAgent
from mathlab.model_adapter import FakeModelAdapter
from mathlab.orchestrator import AgentContext, AgentQuotaExceededError, AgentTask
from mathlab.permissions import tool_rights
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.snapshots import InMemorySnapshotStore
from mathlab.storage.workflows import InMemoryWorkflowStore
from mathlab.workflows import standard_workflows
from test_api_runs import LEAN_IMAGE, ODD_SUM, REPLIES, StoreWithRunIds, system
from test_golden_suite import SorryRejecting
from test_tactic_generator import NOW


class Counting(SorryRejecting):
    """Records the proofs this checker instance was asked to check."""

    def __init__(self, reject_after: int | None = None) -> None:
        super().__init__()
        self.proofs: list[str] = []
        self._reject_after = reject_after

    async def check_outcome(self, request: VerifyRequest, ctx: RequestContext) -> CheckOutcome:
        self.proofs.append(request.proof_code)
        if self._reject_after is not None and len(self.proofs) > self._reject_after:
            request = request.model_copy(update={"proof_code": "sorry"})
        return await super().check_outcome(request, ctx)


def run_workflow(
    tmp_path: Path, body: dict[str, Any], **options: Any
) -> tuple[dict[str, Any], list[EventEnvelope]]:
    store, bus, runs, commands, backend = system(tmp_path, **options)
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        response = client.post(f"{API_PREFIX}/workflow-runs", json=body)
        assert response.status_code == 202, response.text
        run_id = UUID(response.json()["run_id"])
        assert client.portal is not None
        client.portal.call(runs.wait, run_id)
        detail = client.get(f"{API_PREFIX}/runs/{run_id}").json()
    return detail, store.read(run_id)


def request(proof: str = "by simp", **changes: Any) -> dict[str, Any]:
    return {"workflow": "verification", "golden_task_id": ODD_SUM, "proof": proof} | changes


def of_type(events: list[EventEnvelope], type_: str) -> list[EventEnvelope]:
    return [e for e in events if e.type == type_]


def test_verified_proof_passes_both_checks(tmp_path: Path) -> None:
    checkers: list[Counting] = []

    def checker() -> Counting:
        checkers.append(Counting())
        return checkers[-1]

    store = StoreWithRunIds()
    bus = ResearchEventBus(store)
    artifacts = FileSystemArtifactStore(tmp_path / "artifacts")
    runs = RunLauncher(
        bus,
        lambda targets: checker(),
        lambda task: pytest.fail("the verification workflow asks no model"),
        artifacts,
        model_name="replay",
        clock=lambda: NOW,
    )
    commands = CommandService(store, runs.controllers, clock=lambda: NOW, bus=bus)
    backend = ReadBackend(store, InMemorySnapshotStore(), artifacts)
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        response = client.post(f"{API_PREFIX}/workflow-runs", json=request())
        assert response.status_code == 202, response.text
        assert response.json()["workflow"]["name"] == "verification"
        run_id = UUID(response.json()["run_id"])
        assert client.portal is not None
        client.portal.call(runs.wait, run_id)
        detail = client.get(f"{API_PREFIX}/runs/{run_id}").json()
    events = store.read(run_id)

    assert detail["status"] == "COMPLETED"
    assert detail["run_metrics"]["verified_proofs"] == 1
    [finished] = of_type(events, "workflow.run.finished")
    assert finished.payload["outcome"] == "SUCCESS" and finished.payload["step"] == "accepted"
    results = [e.payload["result"] for e in of_type(events, "workflow.step.finished")]
    assert results == ["SUCCEEDED", "SUCCEEDED"]
    verified = of_type(events, "proof.step.verified")
    assert len(verified) == 2
    [completed] = of_type(events, "proof.completed")
    assert (
        completed.payload["verification_result_id"]
        == (verified[1].payload["verification_result_id"])
    )
    # Cached checker for the check, a second, uncached one for the recheck.
    assert [c.proofs for c in checkers if c.proofs] == [["by simp"], ["by simp"]]
    assert len({e.trace_id for e in events}) == 1
    assert all(e.problem_id is not None for e in events)


def test_rejected_proof_fails_the_workflow_not_the_run(tmp_path: Path) -> None:
    detail, events = run_workflow(tmp_path, request("by sorry"))

    assert detail["status"] == "COMPLETED"
    [finished] = of_type(events, "workflow.run.finished")
    assert finished.payload["outcome"] == "FAILURE" and finished.payload["step"] == "refused"
    assert not of_type(events, "proof.step.verified")
    assert not of_type(events, "proof.completed")


def test_failed_recheck_completes_no_proof(tmp_path: Path) -> None:
    flaky = Counting(reject_after=1)  # one instance serves both checkers
    detail, events = run_workflow(tmp_path, request(), checker=flaky)

    assert detail["status"] == "COMPLETED"
    [finished] = of_type(events, "workflow.run.finished")
    assert finished.payload["outcome"] == "FAILURE"
    assert not of_type(events, "proof.completed")


def test_crashing_checker_fails_the_run(tmp_path: Path) -> None:
    class Broken(SorryRejecting):
        async def check_outcome(self, request: VerifyRequest, ctx: RequestContext) -> CheckOutcome:
            raise RuntimeError("checker down")

    detail, events = run_workflow(tmp_path, request(), checker=Broken())

    assert detail["status"] == "FAILED"
    [finished] = of_type(events, "workflow.run.finished")
    assert finished.payload["reason"] == "ABORTED"
    assert not of_type(events, "proof.completed")


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"workflow": "unknown"}, 404),
        ({"version": 7}, 404),
        ({"workflow": "strategic_exploration"}, 409),  # it takes no proof
        ({"golden_task_id": "nope"}, 404),
    ],
)
def test_refused_start_writes_no_event(
    tmp_path: Path, changes: dict[str, Any], status: int
) -> None:
    store, bus, runs, commands, backend = system(tmp_path)
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        response = client.post(f"{API_PREFIX}/workflow-runs", json=request() | changes)

    assert response.status_code == status, response.text
    assert store.events == []


def test_configured_workflow_store_is_used(tmp_path: Path) -> None:
    workflows = InMemoryWorkflowStore(tool_rights())
    workflows.save("own-check", standard_workflows()["verification"], NOW)
    detail, events = run_workflow(tmp_path, request(workflow="own-check"), workflows=workflows)

    [started] = of_type(events, "workflow.run.started")
    payload = validate_payload(started)
    assert isinstance(payload, WorkflowRunStarted)
    assert payload.workflow.name == "own-check"
    assert detail["status"] == "COMPLETED"


@pytest.mark.skipif(LEAN_IMAGE is None, reason="needs MATHLAB_TEST_LEAN_IMAGE")
def test_verification_workflow_with_lean(tmp_path: Path) -> None:
    detail, events = run_workflow(tmp_path, request(REPLIES[ODD_SUM][-1]), lean_image=LEAN_IMAGE)

    [finished] = of_type(events, "workflow.run.finished")
    assert finished.payload["outcome"] == "SUCCESS"
    assert detail["run_metrics"]["verified_proofs"] == 1


LEMMA_REPLY = """```lean
lemma helper (n : Nat) : n + 0 = n := by simp
```
```lean
by simp
```"""


def search_request(**changes: Any) -> dict[str, Any]:
    return {"workflow": "strategic_exploration", "golden_task_id": ODD_SUM} | changes


def search_workflow(
    tmp_path: Path, reply: Callable[[str], str]
) -> tuple[dict[str, Any], list[EventEnvelope], list[str]]:
    prompts: list[str] = []

    def answer(prompt: str) -> str:
        prompts.append(prompt)
        return reply(prompt)

    model = FakeModelAdapter(answer)
    store, bus, runs, commands, backend = system(tmp_path, model=lambda task: model)
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        response = client.post(f"{API_PREFIX}/workflow-runs", json=search_request())
        assert response.status_code == 202, response.text
        run_id = UUID(response.json()["run_id"])
        assert client.portal is not None
        client.portal.call(runs.wait, run_id)
        detail = client.get(f"{API_PREFIX}/runs/{run_id}").json()
    return detail, store.read(run_id), prompts


def steps(events: list[EventEnvelope]) -> list[tuple[str, str]]:
    finished = of_type(events, "workflow.step.finished")
    return [(str(e.payload["step"]), str(e.payload["result"])) for e in finished]


def test_search_workflow_proves_the_target(tmp_path: Path) -> None:
    detail, events, prompts = search_workflow(tmp_path, lambda prompt: "by simp")

    assert steps(events) == [
        ("fetch_methods", "SUCCEEDED"),
        ("find_lemmas", "SUCCEEDED"),
        ("run_strategies", "SUCCEEDED"),
        ("check_attempt", "SUCCEEDED"),
        ("check_lemmas", "FAILED"),  # no lemma, so no proof of one
    ]
    [finished] = of_type(events, "workflow.run.finished")
    assert finished.payload["outcome"] == "SUCCESS"
    assert len(of_type(events, "proof.completed")) == 1
    assert detail["status"] == "COMPLETED"
    [selected] = of_type(events, "strategy.selected")
    assert selected.agent_id == "method-selection"
    assert selected.payload["method"] == "proof.induction.natural_numbers"
    assert selected.payload["policy"] == "rules"
    assert selected.payload["problem_id"] == str(events[0].problem_id)
    assert "induction_variable_identified: n is a natural number" in str(selected.payload["reason"])
    # The model may prove the target otherwise, so no attempt counts for the method.
    assert "attempt_id" not in selected.payload or selected.payload["attempt_id"] is None
    assert "selected for this theorem:\n- proof.induction.natural_numbers" in prompts[0]
    assert "proof.inequality" not in prompts[0]  # no ordered field in the statement
    calls = [int(str(e.payload["model_calls"])) for e in of_type(events, "workflow.step.finished")]
    assert sum(calls) == len(prompts) == calls[2]


def test_stopped_method_selection_fails_its_step_and_the_search_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def stopped(self: MethodSelectionAgent, task: AgentTask, ctx: AgentContext) -> None:
        raise AgentQuotaExceededError("quota used up")

    monkeypatch.setattr(MethodSelectionAgent, "run", stopped)
    detail, events, prompts = search_workflow(tmp_path, lambda prompt: "by simp")

    assert detail["status"] == "COMPLETED"
    assert steps(events)[0] == ("fetch_methods", "FAILED")
    assert not of_type(events, "strategy.selected")
    assert "selected for this theorem" not in prompts[0]
    assert len(of_type(events, "proof.completed")) == 1


def test_failed_search_is_reviewed_and_searched_again(tmp_path: Path) -> None:
    def reply(prompt: str) -> str:
        if prompt.startswith("Theorem:"):  # the critic's prompt
            return "GAP: the step is missing"
        return "by simp" if "Change the strategy" in prompt else "by sorry"

    detail, events, prompts = search_workflow(tmp_path, reply)

    assert [step for step, _ in steps(events)] == [
        "fetch_methods",
        "find_lemmas",
        "run_strategies",
        "repair",
        "run_strategies",
        "check_attempt",
        "check_lemmas",
    ]
    assert len(of_type(events, "proof.critique.reported")) == 1
    assert any("the step is missing" in prompt for prompt in prompts)
    started = [e.payload["attempt_id"] for e in of_type(events, "proof.attempt.started")]
    finished = [e.payload["attempt_id"] for e in of_type(events, "proof.attempt.finished")]
    assert len(set(started)) == 2 and finished == started
    [completed] = of_type(events, "proof.completed")
    assert completed.payload["attempt_id"] == started[1]
    assert len(of_type(events, "proof.branch.created")) == 1
    assert len(of_type(events, "proof.completed")) == 1
    assert detail["status"] == "COMPLETED"


def test_hopeless_search_stops_at_the_visit_limit(tmp_path: Path) -> None:
    detail, events, prompts = search_workflow(tmp_path, lambda prompt: "by sorry")

    [finished] = of_type(events, "workflow.run.finished")
    assert finished.payload["reason"] == "VISIT_LIMIT"
    assert not of_type(events, "proof.completed")
    assert len(of_type(events, "proof.critique.reported")) == 3
    assert len(prompts) <= 40
    assert detail["status"] == "COMPLETED"


def test_lemma_of_a_search_is_checked_by_itself(tmp_path: Path) -> None:
    _, events, _ = search_workflow(tmp_path, lambda prompt: LEMMA_REPLY)

    assert ("check_lemmas", "SUCCEEDED") in steps(events)
    assert len(of_type(events, "lemma.verified")) == 1


def test_search_workflow_takes_no_proof(tmp_path: Path) -> None:
    store, bus, runs, commands, backend = system(tmp_path)
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        given = client.post(f"{API_PREFIX}/workflow-runs", json=search_request(proof="by simp"))
        missing = client.post(
            f"{API_PREFIX}/workflow-runs",
            json={"workflow": "verification", "golden_task_id": ODD_SUM},
        )

    assert (given.status_code, missing.status_code) == (409, 409)
    assert store.events == []


def saved(name: str, change: Callable[[dict[str, Any]], None]) -> InMemoryWorkflowStore:
    """A store with ``own``, the standard workflow ``name`` changed by ``change``."""
    data = standard_workflows()[name].model_dump(mode="json")
    change(data)
    workflows = InMemoryWorkflowStore(tool_rights())
    workflows.save("own", Workflow.model_validate_json(json.dumps(data)), NOW)
    return workflows


def test_workflow_without_recheck_completes_the_proof(tmp_path: Path) -> None:
    def drop_recheck(data: dict[str, Any]) -> None:
        data["steps"] = [s for s in data["steps"] if s["id"] != "recheck"]
        data["transitions"] = [
            t | {"target": "accepted"} if t["target"] == "recheck" else t
            for t in data["transitions"]
            if t["source"] != "recheck"
        ]

    workflows = saved("verification", drop_recheck)
    _, events = run_workflow(tmp_path, request(workflow="own"), workflows=workflows)

    assert len(of_type(events, "proof.completed")) == 1


@pytest.mark.parametrize(
    "change",
    [{"quota": {"max_model_calls": 2}}, {"methods": ["induction_natural_numbers"]}, {"tools": []}],
)
def test_step_settings_without_a_binding_are_refused(
    tmp_path: Path, change: dict[str, Any]
) -> None:
    def apply(data: dict[str, Any]) -> None:
        next(s for s in data["steps"] if s["id"] == "run_strategies").update(change)

    workflows = saved("strategic_exploration", apply)
    store, bus, runs, commands, backend = system(tmp_path, workflows=workflows)
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        response = client.post(f"{API_PREFIX}/workflow-runs", json=search_request(workflow="own"))

    assert response.status_code == 409, response.text
    assert store.events == []


def test_stopped_search_agent_fails_its_step_not_the_run(tmp_path: Path) -> None:
    def reply(prompt: str) -> str:
        raise AgentQuotaExceededError("quota used up")

    detail, events, _ = search_workflow(tmp_path, reply)

    assert ("run_strategies", "FAILED") in steps(events)
    assert detail["status"] == "COMPLETED"
