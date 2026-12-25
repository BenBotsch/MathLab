"""Workflow runs with the Verification Agent behind the check steps (F-22.09)."""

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
from mathlab.engines.lean_check import CheckOutcome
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
        ({"workflow": "strategic_exploration"}, 409),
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
