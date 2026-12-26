"""Workflow D post-processes an ended run as a run of its own (F-22.11)."""

import asyncio
import json
import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from mathlab.api import API_PREFIX, create_app
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import validate_payload
from mathlab.core.payloads.run import MetricsResult, RunPostprocessingRecorded
from mathlab.core.run import RunStatus
from mathlab.core.workflow import Workflow
from mathlab.model_adapter import FakeModelAdapter
from mathlab.overview import RunInput, build_overview
from mathlab.permissions import tool_rights
from mathlab.post_run import post_process_on_end
from mathlab.problems.problem_import import PROBLEM_STREAM_ID
from mathlab.proof_report import ProofReport, ReportWriter, create_report
from mathlab.report_explainer import ModelCalls, limited, model_explainer
from mathlab.run_metrics import rebuild_run_metrics
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.workflows import InMemoryWorkflowStore
from mathlab.workflow_binding import Binding, UnboundStepError, require_bound
from mathlab.workflow_lemmas import LemmaExtractor
from mathlab.workflow_post_processing import RECORDED, PostProcessor
from mathlab.workflows import standard_workflows
from test_api_runs import ODD_SUM, VERSIONS, Gated, MemoryKnowledge, StoreWithRunIds, system
from test_cli import call, serve
from test_proof_report import lean
from test_tactic_generator import NOW

STEPS = ["metrics", "compare", "knowledge", "failures", "replay", "report"]
ATTEMPT = "proof.attempt.started"
EXPLANATIONS = ["Simplify. [[step 1]]", "An idea."]


class Setup:
    """A server in memory whose post-processor writes reports with a fake Lean and model."""

    def __init__(
        self,
        path: Path,
        *,
        knowledge: MemoryKnowledge | None = None,
        replies: list[str] | None = None,
        write: Callable[[UUID, ModelCalls], ProofReport | None] | None = None,
        lemmas: LemmaExtractor | None = None,
        **options: Any,
    ) -> None:
        self.store: StoreWithRunIds = options.pop("store", None) or StoreWithRunIds()
        self.knowledge = knowledge or MemoryKnowledge()
        artifacts = FileSystemArtifactStore(path / "artifacts")
        model = FakeModelAdapter(replies or [])
        explainer = model_explainer(lambda: model, artifacts, model_name="fake")

        def write_report(run_id: UUID, calls: ModelCalls) -> ProofReport | None:
            return create_report(
                self.store,
                artifacts,
                run_id,
                problem_stream=PROBLEM_STREAM_ID,
                runner=lean,
                explainer=limited(explainer, calls),
                retry_explanations=True,
                clock=lambda: NOW,
            )

        self.processor = PostProcessor(
            self.store,
            self.knowledge,
            VERSIONS,
            ReportWriter(lambda _: None),
            write or write_report,
            lemmas=lemmas,
            artifacts=artifacts,
            clock=lambda: NOW,
        )
        options = {"post_processor": self.processor, "store": self.store} | options
        _, bus, self.runs, commands, backend = system(path, **options)
        self.app = create_app(backend, bus, commands, self.runs)

    @contextmanager
    def client(self) -> Iterator[TestClient]:
        with TestClient(self.app) as client:
            yield client

    def finish(self, client: TestClient, started: Any) -> UUID:
        assert started.status_code == 202, started.text
        run_id = UUID(started.json()["run_id"])
        assert client.portal is not None
        client.portal.call(self.runs.wait, run_id)
        return run_id

    def source(self, client: TestClient, **body: Any) -> UUID:
        started = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM} | body)
        return self.finish(client, started)

    def start(self, client: TestClient, source: UUID, **body: Any) -> Any:
        request = {"workflow": "post_processing", "source_run_id": str(source)} | body
        return client.post(f"{API_PREFIX}/workflow-runs", json=request)

    def post_process(self, client: TestClient, source: UUID, **body: Any) -> list[EventEnvelope]:
        return self.store.read(self.finish(client, self.start(client, source, **body)))


def of_type(events: list[EventEnvelope], type_: str) -> list[EventEnvelope]:
    return [e for e in events if e.type == type_]


def results(events: list[EventEnvelope]) -> dict[str, Any]:
    recorded = [validate_payload(e) for e in of_type(events, RECORDED)]
    assert all(isinstance(r, RunPostprocessingRecorded) for r in recorded)
    return {r.result.step: r.result for r in recorded if isinstance(r, RunPostprocessingRecorded)}


def step_results(events: list[EventEnvelope]) -> dict[str, str]:
    finished: list[Any] = [e.payload for e in of_type(events, "workflow.step.finished")]
    return {str(p["step"]): str(p["result"]) for p in finished}


def test_workflow_d_runs_on_an_ended_run(tmp_path: Path) -> None:
    setup = Setup(tmp_path, replies=EXPLANATIONS)
    with setup.client() as client:
        source = setup.source(client, project="Sums")
        before = setup.store.read(source)
        events = setup.post_process(client, source)
        detail = client.get(f"{API_PREFIX}/runs/{events[0].run_id}").json()

    after = setup.store.read(source)
    assert detail["status"] == "COMPLETED"
    [finished] = of_type(events, "workflow.run.finished")
    assert (finished.payload["outcome"], finished.payload["step"]) == ("COMPLETED", "done")
    assert step_results(events) == dict.fromkeys(STEPS, "SUCCEEDED")
    # The new run names the source and carries its statement.
    created, original = events[0].payload, before[0].payload
    assert created["post_processes"] == str(source)
    for name in ("problem_id", "statement_id", "statement_hash", "lean_code", "mode", "project"):
        assert created[name] == original[name], name
    # Every step recorded what it found.
    found = results(events)
    assert list(found) == STEPS
    attempts = {
        UUID(str(e.payload["attempt_id"])) for e in of_type(before, "proof.attempt.started")
    }
    metrics = rebuild_run_metrics(before).get(source)
    assert metrics is not None and metrics.verified_proofs == 1
    assert found["metrics"] == MetricsResult(
        step="metrics",
        final_status="COMPLETED",
        metrics=metrics.model_dump(mode="json"),
    )
    assert {a.attempt_id for a in found["compare"].alternatives} == attempts
    assert found["knowledge"].entry_ids == [o.object_id for o in setup.knowledge.objects()] != []
    assert set(found["replay"].marked) == attempts and not found["replay"].already_marked
    assert (found["report"].created, found["report"].version) == (True, 1)
    # The source keeps its log; what post-processing always adds is appended.
    assert after[: len(before)] == before
    added = {e.type for e in after[len(before) :]}
    assert {"knowledge.updated", "replay.data.marked", "report.created"} <= added
    assert not added & {"run.completed", "proof.completed", RECORDED}
    # The new run verifies nothing and claims nothing.
    assert detail["run_metrics"]["verified_proofs"] == 0
    assert not of_type(events, "problem.classified") and not of_type(events, "proof.completed")
    [explained] = [
        e for e in of_type(events, "workflow.step.finished") if e.payload["step"] == "report"
    ]
    assert explained.payload["model_calls"] == 2


def test_repeating_it_adds_nothing_to_the_source(tmp_path: Path) -> None:
    store, knowledge = StoreWithRunIds(), MemoryKnowledge()
    setup = Setup(
        tmp_path,
        knowledge=knowledge,
        replies=EXPLANATIONS,
        store=store,
        on_run_end=post_process_on_end(store, knowledge, VERSIONS),
    )
    with setup.client() as client:
        source = setup.source(client)
        hooked = of_type(store.read(source), "run.postprocessed")
        first = setup.post_process(client, source)
        once = store.read(source)
        second = setup.post_process(client, source)

    assert store.read(source) == once and of_type(once, "run.postprocessed") == hooked
    # The end hook had marked and ingested everything already.
    assert not results(first)["replay"].marked and results(first)["replay"].already_marked
    a, b = results(first), results(second)
    assert a["knowledge"] == b["knowledge"] and a["compare"] == b["compare"]
    assert b["report"].created is False and b["report"].report_id == a["report"].report_id


def test_a_failing_step_is_logged_and_the_others_still_run(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    setup = Setup(tmp_path, knowledge=MemoryKnowledge(fail=True), replies=EXPLANATIONS)
    with setup.client() as client:
        source = setup.source(client)
        with caplog.at_level(logging.ERROR, logger="mathlab.workflow_post_processing"):
            events = setup.post_process(client, source)
        errors = [r.message for r in caplog.records if r.levelno == logging.ERROR]
        assert errors == ["post-processing step knowledge failed"]
        assert step_results(events) == dict.fromkeys(STEPS, "SUCCEEDED") | {"knowledge": "FAILED"}
        assert set(results(events)) == set(STEPS) - {"knowledge"}

        # Once the store works, another run catches up.
        setup.knowledge._fail = False
        again = setup.post_process(client, source)
    assert results(again)["knowledge"].entry_ids


def test_a_failed_ingestion_of_the_end_hook_is_closed(tmp_path: Path) -> None:
    store, knowledge = StoreWithRunIds(), MemoryKnowledge(fail=True)
    setup = Setup(
        tmp_path,
        knowledge=knowledge,
        replies=EXPLANATIONS,
        store=store,
        on_run_end=post_process_on_end(store, knowledge, VERSIONS),
    )
    with setup.client() as client:
        source = setup.source(client)
        [hook] = of_type(store.read(source), "run.postprocessed")
        assert hook.payload["knowledge_failed"] is True
        knowledge._fail = False
        events = setup.post_process(client, source)
    [closed] = of_type(store.read(source), "run.knowledge.ingested")
    entries = [str(e) for e in results(events)["knowledge"].entry_ids]
    assert closed.payload["knowledge_entry_ids"] == entries != []


def test_a_run_without_a_proof_is_post_processed_without_a_report(tmp_path: Path) -> None:
    setup = Setup(tmp_path, model=lambda task: FakeModelAdapter(["by\n  sorry"]))
    with setup.client() as client:
        source = setup.source(client)
        events = setup.post_process(client, source)
    assert step_results(events) == dict.fromkeys(STEPS, "SUCCEEDED")
    found = results(events)
    assert found["failures"].attempt_ids
    assert (found["report"].created, found["report"].report_id) == (False, None)


def test_the_report_keeps_to_the_model_budget_of_the_workflow(tmp_path: Path) -> None:
    workflows = InMemoryWorkflowStore(tool_rights())
    data = standard_workflows()["post_processing"].model_dump(mode="json")
    data["budget"]["max_model_calls"] = 1  # one call short of the two levels of explanation
    workflows.save("short", Workflow.model_validate(data), NOW)
    workflows.save("post_processing", standard_workflows()["post_processing"], NOW)
    setup = Setup(tmp_path, replies=EXPLANATIONS, workflows=workflows)
    with setup.client() as client:
        source = setup.source(client)
        events = setup.post_process(client, source, workflow="short")
        assert not of_type(setup.store.read(source), "explanation.created")
        later = setup.post_process(client, source)  # the standard workflow has the budget
    report = results(events)["report"]
    assert report.created is True
    assert len(of_type(setup.store.read(source), "explanation.created")) == 2
    assert (results(later)["report"].created, results(later)["report"].version) == (True, 2)
    assert all(e.payload["model_calls"] == 0 for e in of_type(events, "workflow.step.finished"))


def test_a_stopped_run_does_not_wait_for_a_report_that_hangs(tmp_path: Path) -> None:
    writing, release = threading.Event(), threading.Event()

    def hangs(run_id: UUID, calls: ModelCalls) -> None:
        writing.set()
        release.wait(30)

    setup = Setup(tmp_path, write=hangs)
    try:
        with setup.client() as client:
            source = setup.source(client)
            run_id = UUID(setup.start(client, source).json()["run_id"])
            assert writing.wait(10)
            run = f"{API_PREFIX}/runs/{run_id}"
            stop = {
                "command_id": "stop",
                "type": "run.stop",
                "run_id": str(run_id),
                "requested_by": "tester",
                "expected_state_version": client.get(run).json()["state_version"],
                "parameters": {"confirm": True},
            }
            answer = client.post(f"{run}/commands", json=stop)
            assert answer.status_code < 300, answer.text
            assert client.portal is not None
            client.portal.call(asyncio.wait_for, setup.runs.wait(run_id), 10)
    finally:
        release.set()
    [ended] = of_type(setup.store.read(run_id), "run.completed")
    assert ended.payload["final_status"] == "CANCELLED"


def test_refused_starts_create_no_run(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    with setup.client() as client:
        source = setup.source(client)
        before = setup.store.run_ids()
        url = f"{API_PREFIX}/workflow-runs"

        assert setup.start(client, uuid4()).status_code == 404
        assert setup.start(client, source, proof="by simp").status_code == 409
        assert setup.start(client, source, workflow="verification").status_code == 409
        by_task = {"workflow": "post_processing", "golden_task_id": ODD_SUM}
        assert client.post(url, json=by_task).status_code == 409
        assert client.post(url, json={"workflow": "post_processing"}).status_code == 422
        assert setup.start(client, source, golden_task_id=ODD_SUM).status_code == 422
        # The golden comparison needs a workflow that proves a target.
        promotion = {"workflow": "post_processing"}
        assert client.post(f"{API_PREFIX}/workflow-standards", json=promotion).status_code == 409
    assert setup.store.run_ids() == before


def test_a_server_without_post_processing_says_so(tmp_path: Path) -> None:
    setup = Setup(tmp_path, post_processor=None)
    with setup.client() as client:
        source = setup.source(client)
        assert setup.start(client, source).status_code == 503


def test_an_executing_run_is_refused(tmp_path: Path) -> None:
    gate = asyncio.Event()
    setup = Setup(tmp_path, model=lambda task: Gated(FakeModelAdapter(["by\n  sorry"] * 5), gate))
    with setup.client() as client:
        started = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM})
        source = UUID(started.json()["run_id"])
        refused = setup.start(client, source)
        assert client.portal is not None
        client.portal.call(gate.set)
        client.portal.call(setup.runs.wait, source)
        assert setup.start(client, source).status_code == 202
    assert refused.status_code == 409 and "has not ended" in refused.text


def test_a_post_processing_run_takes_no_proposals(tmp_path: Path) -> None:
    setup = Setup(tmp_path, replies=EXPLANATIONS)
    with setup.client() as client:
        run_id = setup.post_process(client, setup.source(client))[0].run_id
        url = f"{API_PREFIX}/runs/{run_id}/proposals"
        assert client.post(url, json={"proof": "by simp"}).status_code == 404


def test_the_cli_starts_it_on_a_run(tmp_path: Path) -> None:
    setup = Setup(tmp_path, replies=EXPLANATIONS)
    for url in serve(setup.app):
        _, text = call(url, "--json", "runs", "start", ODD_SUM)
        source = json.loads(text)["run_id"]
        assert call(url, "runs", "watch", source)[0] == 0
        begin = ("workflows", "start", "post_processing", "--run", source, "--watch")
        code, text = call(url, *begin)
        assert code == 0, text
        assert "post_processing v1" in text and text.count(RECORDED) == len(STEPS)


def test_a_post_processing_run_is_no_source_and_no_attempt(tmp_path: Path) -> None:
    store = StoreWithRunIds()
    setup = Setup(tmp_path, replies=EXPLANATIONS, store=store, history=store.read)
    with setup.client() as client:
        source = setup.source(client)
        run_id = setup.post_process(client, source)[0].run_id
        count = len(store.run_ids())
        assert setup.start(client, run_id).status_code == 409
        assert client.post(f"{API_PREFIX}/runs/{run_id}/fork", json={}).status_code == 409
        assert len(store.run_ids()) == count
    overview = build_overview(
        RunInput(run_id=i, status=RunStatus.COMPLETED, events=store.read(i))
        for i in store.run_ids()
    )
    [row] = overview.problems
    assert (row.runs, row.latest_run_id) == (1, source)
    assert (overview.success.runs, overview.success.runs_with_proof) == (1, 1)


def changed(step: str, **values: Any) -> Workflow:
    data = standard_workflows()["post_processing"].model_dump(mode="json")
    [found] = [s for s in data["steps"] if s["id"] == step]
    found.update(values)
    return Workflow.model_validate(data)


def test_the_standard_workflow_is_bound() -> None:
    workflow = standard_workflows()["post_processing"]
    assert require_bound(workflow) is Binding.POST_PROCESSING


@pytest.mark.parametrize(
    ("step", "values", "message"),
    [
        ("metrics", {"role": "CRITIC"}, "needs the role"),
        ("compare", {"tools": ["model.complete"]}, "other tools"),
        ("report", {"tools": []}, "other tools"),
        ("replay", {"parallel": 2}, "in parallel"),
    ],
)
def test_steps_that_ask_for_something_else_are_refused(
    step: str, values: dict[str, Any], message: str
) -> None:
    with pytest.raises(UnboundStepError, match=message):
        require_bound(changed(step, **values))


def test_an_unknown_step_is_refused() -> None:
    data = standard_workflows()["post_processing"].model_dump_json()
    renamed = Workflow.model_validate_json(data.replace('"compare"', '"train"'))
    with pytest.raises(UnboundStepError, match="'train' cannot be executed yet"):
        require_bound(renamed)
