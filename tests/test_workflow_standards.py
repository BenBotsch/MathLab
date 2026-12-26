"""A workflow version becomes the standard only through a golden comparison (F-22.05)."""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from mathlab.api import API_PREFIX, create_app
from mathlab.api.control import CommandService
from mathlab.api.errors import ApiError, ErrorType
from mathlab.api.read import ReadBackend
from mathlab.api.runs import RunLauncher
from mathlab.benchmarks.workflow_suite import load_workflow_suite
from mathlab.bus import ResearchEventBus
from mathlab.core.contracts import RequestContext, VerifyRequest
from mathlab.core.workflow import Workflow
from mathlab.engines.lean_check import CheckOutcome
from mathlab.model_adapter import FakeModelAdapter
from mathlab.permissions import tool_rights
from mathlab.problems.golden import GoldenTask, load_golden
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.snapshots import InMemorySnapshotStore
from mathlab.storage.workflows import InMemoryWorkflowStore, WorkflowVersion
from mathlab.workflow_binding import Binding
from mathlab.workflows import standard_workflows
from test_api_runs import LEAN_IMAGE, REPLIES, StoreWithRunIds
from test_golden_suite import SorryRejecting
from test_tactic_generator import NOW

VERIFICATION = standard_workflows()["verification"]
SEARCH = standard_workflows()["strategic_exploration"]


class Sound(SorryRejecting):
    """Rejects the two proofs the suite expects to be rejected."""

    async def check_outcome(self, request: VerifyRequest, ctx: RequestContext) -> CheckOutcome:
        if request.proof_code == "by simp":
            request = request.model_copy(update={"proof_code": "sorry"})
        return await super().check_outcome(request, ctx)


class Setup:
    def __init__(self, tmp_path: Path, checker: Any = None, image: str | None = None) -> None:
        from mathlab.engines.lean_check import LeanChecker

        self.events = StoreWithRunIds()
        self.workflows = InMemoryWorkflowStore(tool_rights())
        bus = ResearchEventBus(self.events)
        artifacts = FileSystemArtifactStore(tmp_path / "artifacts")

        def model(task: GoldenTask | None) -> FakeModelAdapter:
            assert task is not None
            return FakeModelAdapter(list(REPLIES.get(task.id, ["by sorry"])) * 20)

        self.runs = RunLauncher(
            bus,
            (lambda targets: LeanChecker(image, targets=targets))
            if image
            else (lambda targets: checker or Sound()),
            model,
            artifacts,
            model_name="replay",
            clock=lambda: NOW,
            workflows=self.workflows,
        )
        commands = CommandService(self.events, self.runs.controllers, clock=lambda: NOW, bus=bus)
        backend = ReadBackend(self.events, InMemorySnapshotStore(), artifacts)
        self.app = create_app(backend, bus, commands, self.runs)

    def save(self, workflow: Workflow, name: str = "w") -> None:
        self.workflows.save(name, workflow, NOW)

    def promote(self, client: TestClient, **body: Any) -> Any:
        return client.post(f"{API_PREFIX}/workflow-standards", json={"workflow": "w"} | body)


def changed(workflow: Workflow, **update: Any) -> Workflow:
    return Workflow.model_validate(workflow.model_dump(mode="json") | update)


def test_a_version_becomes_the_standard_only_after_its_comparison(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    setup.save(VERIFICATION)
    assert setup.workflows.standard("w") is None

    with TestClient(setup.app) as client:
        first = setup.promote(client).json()
        assert first["promoted"] is True and first["comparison"]["baseline"] is None
        assert [r["passed"] for r in first["comparison"]["candidate_results"]] == [True] * 4

        setup.save(changed(VERIFICATION, description="changed"))
        second = setup.promote(client, version=2).json()
        assert setup.promote(client, version=2).status_code == 409  # already the standard

    assert second["promoted"] is True
    assert second["comparison"]["baseline"]["version"] == 1
    assert len(second["comparison"]["baseline_results"]) == 4
    standard = setup.workflows.standard("w")
    assert standard is not None and standard.ref.version == 2
    assert len(setup.workflows.comparisons("w")) == 2
    assert not setup.events.run_ids()  # measurements are no runs of the server


def test_a_start_without_a_version_takes_the_standard_not_the_latest(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    setup.save(VERIFICATION)
    with TestClient(setup.app) as client:
        assert setup.promote(client).json()["promoted"]
        setup.save(changed(VERIFICATION, description="not compared"))
        body = {"workflow": "w", "golden_task_id": "g08", "proof": "by ring"}
        started = client.post(f"{API_PREFIX}/workflow-runs", json=body)
        assert client.portal is not None
        client.portal.call(setup.runs.wait, started.json()["run_id"])
    assert started.json()["workflow"]["version"] == 1


def test_a_version_that_loses_a_golden_case_is_refused(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    setup.save(SEARCH)
    with TestClient(setup.app) as client:
        first = setup.promote(client).json()
        assert first["promoted"], first
        # One candidate and two calls: enough to prove g01, not g08.
        steps = SEARCH.model_dump(mode="json")["steps"]
        for step in steps:
            if step["id"] == "run_strategies":
                step["parallel"] = 1
        budget = {"max_model_calls": 2, "max_runtime_seconds": 3600}
        setup.save(changed(SEARCH, steps=steps, budget=budget))
        second = setup.promote(client).json()

    assert second["promoted"] is False and "g08" in second["refusal"]
    standard = setup.workflows.standard("w")
    assert standard is not None and standard.ref.version == 1
    assert len(setup.workflows.comparisons("w")) == 2  # a refused comparison stays on record


def test_a_version_that_passes_no_case_is_refused(tmp_path: Path) -> None:
    class Refusing(SorryRejecting):
        async def check_outcome(self, request: VerifyRequest, ctx: RequestContext) -> CheckOutcome:
            request = request.model_copy(update={"proof_code": "sorry"})
            return await super().check_outcome(request, ctx)

    setup = Setup(tmp_path, checker=Refusing())
    setup.save(SEARCH)
    with TestClient(setup.app) as client:
        result = setup.promote(client).json()
    assert result["promoted"] is False
    assert result["refusal"] == "the version verified no golden proof"
    assert setup.workflows.standard("w") is None


def test_rejecting_wrong_proofs_is_not_enough_to_become_the_standard(tmp_path: Path) -> None:
    class Refusing(SorryRejecting):
        async def check_outcome(self, request: VerifyRequest, ctx: RequestContext) -> CheckOutcome:
            request = request.model_copy(update={"proof_code": "sorry"})
            return await super().check_outcome(request, ctx)

    setup = Setup(tmp_path, checker=Refusing())
    setup.save(VERIFICATION)
    with TestClient(setup.app) as client:
        result = setup.promote(client).json()

    results = result["comparison"]["candidate_results"]
    assert [r["passed"] for r in results if not r["expects_success"]] == [True, True]
    assert result["promoted"] is False
    assert result["refusal"] == "the version verified no golden proof"


def test_a_standard_this_server_cannot_execute_can_still_be_replaced(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    setup.save(VERIFICATION)
    with TestClient(setup.app) as client:
        assert setup.promote(client).json()["promoted"]
        setup.save(changed(VERIFICATION, description="changed"))
        service = setup.runs.workflow_standards
        binding = service._binding

        def outdated(stored: WorkflowVersion) -> Binding:
            if stored.ref.version == 1:
                raise ApiError(ErrorType.CONFLICT, "no longer executable")
            return binding(stored)

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(service, "_binding", outdated)
            result = setup.promote(client).json()

    assert result["promoted"], result
    assert not any(r["passed"] for r in result["comparison"]["baseline_results"])


def test_a_failing_run_records_nothing(tmp_path: Path) -> None:
    class Broken(SorryRejecting):
        async def check_outcome(self, request: VerifyRequest, ctx: RequestContext) -> CheckOutcome:
            raise RuntimeError("checker down")

    setup = Setup(tmp_path, checker=Broken())
    setup.save(VERIFICATION)
    with TestClient(setup.app) as client:
        assert setup.promote(client).status_code == 503
    assert not setup.workflows.comparisons("w")
    assert setup.workflows.standard("w") is None


def test_unknown_and_unexecutable_workflows_are_refused(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    setup.save(standard_workflows()["refutation"])
    with TestClient(setup.app) as client:
        assert setup.promote(client).status_code == 409
        assert setup.promote(client, version=7).status_code == 404
        assert setup.promote(client, workflow="none").status_code == 404


def test_the_suite_names_tasks_of_the_golden_list(tmp_path: Path) -> None:
    golden = load_golden()
    suite, digest = load_workflow_suite(golden)
    assert {c.accepted for c in suite.proof_cases} == {True, False}
    assert digest.startswith("sha256:")

    wrong = tmp_path / "suite.json"
    content = suite.model_dump(mode="json") | {"search_tasks": ["g99"]}
    wrong.write_text(json.dumps(content), encoding="utf-8")
    with pytest.raises(ValueError, match="g99"):
        load_workflow_suite(golden, wrong)
    with pytest.raises(ValidationError):
        type(suite).model_validate(content | {"proof_cases": []})


@pytest.mark.skipif(LEAN_IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_the_proof_cases_hold_against_real_lean(tmp_path: Path) -> None:
    setup = Setup(tmp_path, image=LEAN_IMAGE)
    setup.save(VERIFICATION, name="w")
    with TestClient(setup.app) as client:
        result = setup.promote(client).json()
    assert [r["passed"] for r in result["comparison"]["candidate_results"]] == [True] * 4, result
    assert result["promoted"]
