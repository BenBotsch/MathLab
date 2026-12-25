"""Versioned proof report of a run (F-13.04).

The container test runs only when ``MATHLAB_TEST_LEAN_IMAGE`` names the Lean image. The others
replace Lean with a recorded answer.
"""

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from mathlab.api import API_PREFIX, create_app
from mathlab.api.read import ReadBackend
from mathlab.core.contracts import EngineUnavailableError
from mathlab.core.entities import VerificationResult
from mathlab.core.status import VerificationStatus
from mathlab.engines.lean_check import RecheckReport
from mathlab.engines.verification_archive import archive_check, archived_result
from mathlab.model_adapter import FakeModelAdapter
from mathlab.ops.user_quota import UserQuota, quota_used_up, report_usage
from mathlab.problems.problem_import import PROBLEM_STREAM_ID
from mathlab.proof_report import (
    CREATED,
    Explainer,
    ProofReport,
    ReportWriter,
    create_report,
    created_reports,
    load_report,
    runs_to_report,
)
from mathlab.proofs.proof_steps import run_extraction
from mathlab.report_explainer import model_explainer
from mathlab.run_metrics import rebuild_run_metrics
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.events import EventDraft
from mathlab.storage.snapshots import InMemorySnapshotStore
from mathlab.testing.events import Log, attempt_finished, step_proposed, step_verified
from test_knowledge_ingest import MemoryEvents
from test_proof_steps import IMAGE, needs_lean, record, step
from test_replay_marks import attempt
from test_tactic_generator import NOW
from test_verification_archive import outcome

ORIGINAL = "Show that n + 0 = n."
REFERENCE = {"library": "Mathlib", "library_version": "abc", "name": "Nat.add_zero"}
SOURCE = {"kind": "AGENT", "identifier": "induction_agent"}


class Scene:
    """An ended run: one attempt failed, one proved the target with the help of a lemma."""

    def __init__(self, path: Path, *, statement_hash: str | None = None) -> None:
        self.store = FileSystemArtifactStore(path)
        checked = outcome()
        self.result = archive_check(self.store, checked, id=uuid4(), created_at=NOW)
        lemma = archive_check(self.store, outcome(), id=uuid4(), created_at=NOW)
        problem, target = checked.target.problem_id, checked.target
        register = Log(PROBLEM_STREAM_ID)
        register.add("problem.created", {"problem_id": str(uuid4()), "title": "Another"})
        register.add(
            "problem.created",
            {
                "problem_id": str(problem),
                "title": "Adding zero",
                "input_format": "TEXT",
                "original": self.store.put(ORIGINAL.encode(), "text/plain"),
            },
        )
        log = Log()
        self.run_id = log.run_id
        log.add(
            "run.created",
            {
                "problem_id": str(problem),
                "title": "Adding zero",
                "mode": "BLIND_REDISCOVERY",
                "max_model_calls": 3,
                "max_runtime_seconds": 10,
                "natural_statement": "Adding zero changes nothing.",
                "statement_id": str(target.id),
                "statement_hash": statement_hash or target.statement_hash,
                "lean_code": target.lean_code,
            },
        )
        log.add("strategy.selected", {"method": "proof.direct", "reason": "simple"})
        self.failed, self.proved = attempt(log, problem), attempt(log, problem, finish=False)
        step_id, known, open_ = uuid4(), uuid4(), uuid4()
        log.add(
            "proof.step.proposed",
            step_proposed(
                step_id, self.proved, sources=[SOURCE, SOURCE], library_references=[REFERENCE]
            ),
        )
        log.add("lemma.discovered", {"lemma_id": str(known), "name": "helper"})
        log.add("lemma.discovered", {"lemma_id": str(open_), "name": "guess"})
        log.add(
            "lemma.verified",
            {
                "lemma_id": str(known),
                "verification_result_id": str(lemma.id),
                "artifact": lemma.archive_artifact,
            },
        )
        log.add(
            "symbolic.calculation.completed",
            {"operation": "simplify", "expression": "x + 0", "result": "x"},
        )
        log.add(
            "proof.step.verified",
            step_verified(step_id, self.result.id, artifact=self.result.archive_artifact),
        )
        log.add("proof.attempt.finished", attempt_finished(self.proved, stop_reason="proved"))
        done = {"attempt_id": str(self.proved), "verification_result_id": str(self.result.id)}
        log.add("proof.completed", done)
        log.add("run.completed", {"final_status": "COMPLETED"})
        self.events = MemoryEvents([*register.events, *log.events])

    def report(
        self, runner: Callable[..., str] | None = None, explainer: Explainer | None = None
    ) -> ProofReport | None:
        return create_report(
            self.events,
            self.store,
            self.run_id,
            problem_stream=PROBLEM_STREAM_ID,
            runner=runner or lean,
            explainer=explainer,
            clock=lambda: NOW,
        )

    def created(self) -> ProofReport:
        report = self.report()
        assert report is not None
        return report


def lean(*_: Any) -> str:
    return record(steps=[step(outcome().source, "simp", [])])


def no_lean(*_: Any) -> str:
    raise EngineUnavailableError("no docker")


def test_report_holds_problem_proof_lemmas_sources_and_attempts(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    content = scene.created().content
    assert content.final_status == "COMPLETED"
    assert (content.problem.title, content.problem.original_text) == ("Adding zero", ORIGINAL)
    assert content.problem.informal_statement == "Adding zero changes nothing."
    assert content.target is not None
    assert content.target.lean_code == outcome().target.lean_code
    assert [m.method for m in content.methods] == ["proof.direct"]
    [proof] = content.proofs
    assert (proof.attempt_id, proof.proof_code) == (scene.proved, "by simp")
    check = proof.verification
    assert check.status is VerificationStatus.VERIFIED and check.archive_confirms
    assert check.axioms is not None and check.axioms.axioms == ("propext",)
    assert proof.derivation is not None
    assert [s.text for s in proof.derivation.steps] == ["simp"]
    assert [(m.name, m.status.value, m.proof_code) for m in content.lemmas] == [
        ("helper", "VERIFIED", "by simp"),
        ("guess", "OPEN", None),
    ]
    assert [s.identifier for s in content.sources] == ["induction_agent"]
    assert [r.name for r in content.library_references] == ["Nat.add_zero"]
    assert [s.result for s in content.symbolic_results] == ["x"]
    attempts = {a.comparison.attempt_id: a for a in content.attempts}
    assert set(attempts) == {scene.failed, scene.proved}
    assert attempts[scene.proved].stop_reason == "proved"
    assert attempts[scene.failed].comparison.verification_status is VerificationStatus.OPEN
    assert all(a.comparison.duration_ms == 1 for a in attempts.values())
    assert content.metrics.proof_attempts == 2
    # What M5 adds is named as missing, not left out silently.
    assert content.pending == ("EXPLANATIONS", "DIAGRAMS") and content.notes == ()


def test_equal_content_creates_no_version_and_new_content_keeps_the_old_one(
    tmp_path: Path,
) -> None:
    scene = Scene(tmp_path)
    first = scene.report(no_lean)
    assert first is not None and first.content.proofs[0].derivation is None
    assert first.content.notes == (
        f"proof {scene.result.id}: no derivation (EngineUnavailableError)",
    )
    assert runs_to_report(scene.events) == [scene.run_id]
    assert scene.report(no_lean) is None  # a start without Docker adds nothing
    second = scene.created()
    assert (second.version, second.previous_report_id) == (2, first.report_id)
    assert runs_to_report(scene.events) == []
    assert scene.report() is None
    stored = [c for _, c in created_reports(scene.events.read(scene.run_id))]
    assert [load_report(scene.store, c) for c in stored] == [first, second]
    assert [c.complete for c in stored] == [False, True]


def test_a_proof_accepted_after_the_report_makes_the_run_due_again(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    first = scene.created()
    assert runs_to_report(scene.events) == []
    later = archive_check(scene.store, outcome(), id=uuid4(), created_at=NOW)
    log = Log(scene.run_id)
    log.add(
        "proof.step.verified",
        step_verified(uuid4(), later.id, artifact=later.archive_artifact),
    )
    done = {"attempt_id": str(scene.proved), "verification_result_id": str(later.id)}
    log.add("proof.completed", done)
    for event in log.events:
        scene.events.append(EventDraft(**event.model_dump(exclude={"sequence"})))

    assert runs_to_report(scene.events) == [scene.run_id]
    second = scene.created()

    assert (second.version, second.previous_report_id) == (2, first.report_id)
    assert [p.verification_result_id for p in second.content.proofs] == [scene.result.id, later.id]
    assert runs_to_report(scene.events) == []


def test_run_without_a_checked_proof_gets_no_report(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    scene.events.events = [e for e in scene.events.events if e.type != "proof.completed"]
    assert scene.report() is None and runs_to_report(scene.events) == []
    assert scene.events.of_type(CREATED) == []


def test_proof_of_another_statement_is_not_shown(tmp_path: Path) -> None:
    content = Scene(tmp_path, statement_hash="sha256:" + "0" * 64).created().content
    [proof] = content.proofs
    assert proof.verification.archive_confirms is False
    assert (proof.proof_code, proof.derivation) == (None, None)
    assert "another statement" in content.notes[0]


def test_damaged_archive_is_noted_and_the_rest_stays(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    assert scene.result.archive_artifact is not None
    digest = scene.result.archive_artifact.removeprefix("sha256:")
    [path] = [p for p in tmp_path.rglob("*") if p.is_file() and digest[4:] in p.name]
    path.chmod(0o644)
    path.write_bytes(b"{}")
    content = scene.created().content
    assert content.proofs[0].verification.archive_confirms is None
    assert "archive unreadable" in content.notes[0]
    assert len(content.attempts) == 2


def test_archived_result_repeats_the_verdict_of_the_check(tmp_path: Path) -> None:
    store = FileSystemArtifactStore(tmp_path)

    def again(result: VerificationResult) -> VerificationResult:
        assert result.archive_artifact is not None
        return archived_result(store, result.archive_artifact, created_at=NOW)

    accepted = archive_check(store, outcome(), id=uuid4(), created_at=NOW)
    assert again(accepted) == accepted
    failed = RecheckReport(fresh=False, exit_code=1, passed=False, timed_out=False, output="bad")
    checked = outcome().model_copy(update={"recheck": failed})
    rejected = again(archive_check(store, checked, id=uuid4(), created_at=NOW))
    assert (rejected.valid_steps, rejected.invalid_steps) == (0, 1)


def test_writer_logs_a_failure_and_goes_on(caplog: pytest.LogCaptureFixture) -> None:
    broken, fine = uuid4(), uuid4()
    seen: list[UUID] = []

    def create(run_id: UUID) -> None:
        seen.append(run_id)
        if run_id == broken:
            raise RuntimeError("store down")

    writer = ReportWriter(create)
    with caplog.at_level(logging.ERROR, logger="mathlab.proof_report"):
        writer.submit(broken)
        writer.submit(fine)
        writer.join()
    assert seen == [broken, fine]
    assert [r.message for r in caplog.records] == ["proof report failed"]


def test_api_lists_versions_and_returns_each(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    backend = ReadBackend(scene.events, InMemorySnapshotStore(), scene.store)
    client = TestClient(create_app(backend), raise_server_exceptions=False)
    url = f"{API_PREFIX}/runs/{scene.run_id}/reports"
    assert client.get(url).json() == {"run_id": str(scene.run_id), "reports": []}
    reports = [scene.report(no_lean), scene.report()]
    assert [r["version"] for r in client.get(url).json()["reports"]] == [1, 2]
    for version, report in enumerate(reports, start=1):
        assert ProofReport.model_validate_json(client.get(f"{url}/{version}").content) == report
    assert client.get(f"{url}/3").status_code == 404
    assert client.get(f"{API_PREFIX}/runs/{uuid4()}/reports").status_code == 404


@needs_lean
def test_report_contains_the_derivation_lean_gives(tmp_path: Path) -> None:
    assert IMAGE is not None
    scene = Scene(tmp_path)
    report = scene.report(lambda _, *args: run_extraction(IMAGE, *args))
    assert report is not None and report.content.notes == ()
    derivation = report.content.proofs[0].derivation
    assert derivation is not None and [s.text for s in derivation.steps] == ["simp"]


def explainer(scene: Scene, *replies: str) -> Explainer:
    model = FakeModelAdapter(list(replies))
    return model_explainer(lambda: model, scene.store, model_name="fake")


def test_report_holds_a_readable_derivation_with_its_marks(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    report = scene.report(explainer=explainer(scene, "Simplify. [[step 1]]", "An idea."))
    assert report is not None

    assert (report.version, report.content.pending) == (1, ("DIAGRAMS",))
    [proof] = report.content.proofs
    assert [(e.depth, e.text) for e in proof.explanations] == [
        ("BEGINNER", "Simplify.\n\n*[Bezug: Schritt 1 · Wortlaut ungeprüft]*"),
        ("EXPERT", "An idea.\n\n*[Nicht bewiesen]*"),
    ]
    assert len(scene.events.of_type("explanation.created")) == 2
    # The recorded explanations are reused: no further call, no further version.
    assert scene.report(explainer=explainer(scene)) is None
    assert scene.report() is None
    assert runs_to_report(scene.events) == []


def test_model_calls_of_the_explanations_count_in_the_run(tmp_path: Path) -> None:
    scene = Scene(tmp_path)

    report = scene.report(explainer=explainer(scene, "Simplify. [[step 1]]", ""))

    assert report is not None
    usage = scene.events.of_type("usage.recorded")
    assert [e.run_id for e in usage] == [scene.run_id] * len(usage) and usage
    assert {e.payload["agent_id"] for e in usage} == {"explanation"}
    assert scene.events.of_type("agent.started")
    # The empty second reply failed, and the run says so.
    statuses = [e.payload["status"] for e in scene.events.of_type("agent.status.changed")]
    assert "FAILED" in statuses
    # The helper run has a budget of its own; reaching it is no quota of the explained run.
    assert scene.events.of_type("quota.exceeded") == []
    assert len(scene.events.of_type("run.completed")) == 1
    assert report.content.metrics == rebuild_run_metrics(scene.events.read(scene.run_id)).get(
        scene.run_id
    )
    # The report covers its own events, so replaying up to there gives its metrics.
    assert report.sequence == usage[-1].sequence + sum(
        e.sequence > usage[-1].sequence and e.type != CREATED
        for e in scene.events.read(scene.run_id)
    )
    used = report_usage(scene.events.read(scene.run_id))
    assert quota_used_up(UserQuota(max_tokens=int(used["tokens"])), [], used)
    assert scene.report() is None


def test_usage_is_recorded_while_the_explanations_are_written(tmp_path: Path) -> None:
    scene = Scene(tmp_path)

    def stops_after_the_first_call(_: str) -> str:
        if scene.events.of_type("usage.recorded"):
            raise KeyboardInterrupt
        return "Simplify. [[step 1]]"

    model = FakeModelAdapter(stops_after_the_first_call)
    with pytest.raises(KeyboardInterrupt):
        scene.report(explainer=model_explainer(lambda: model, scene.store, model_name="fake"))

    assert len(scene.events.of_type("usage.recorded")) == 1


def test_a_failed_explanation_is_not_retried_at_start_but_by_the_next_report(
    tmp_path: Path,
) -> None:
    scene = Scene(tmp_path)
    first = scene.report(explainer=explainer(scene, "Only the first depth.", ""))
    assert first is not None
    assert [e.depth for e in first.content.proofs[0].explanations] == ["BEGINNER"]
    assert first.content.pending == ("EXPLANATIONS", "DIAGRAMS")
    assert runs_to_report(scene.events) == []

    events = len(scene.events.events)
    # Nothing new to say: no model call, so a start does not pay for the failure again.
    assert scene.report(explainer=explainer(scene, "Never asked.")) is None
    assert len(scene.events.events) == events

    another_proof(scene)
    second = scene.report(explainer=explainer(scene, "Only the first depth.", "The second."))
    assert second is not None and second.content.pending == ("DIAGRAMS",)
    assert [e.version for e in second.content.proofs[0].explanations] == [1, 1]


def another_proof(scene: Scene) -> VerificationResult:
    """A second proof accepted after the run ended."""
    later = archive_check(scene.store, outcome(), id=uuid4(), created_at=NOW)
    log = Log(scene.run_id)
    log.add(
        "proof.step.verified",
        step_verified(uuid4(), later.id, artifact=later.archive_artifact),
    )
    done = {"attempt_id": str(scene.proved), "verification_result_id": str(later.id)}
    log.add("proof.completed", done)
    for event in log.events:
        scene.events.append(EventDraft(**event.model_dump(exclude={"sequence"})))
    return later


def test_events_arriving_while_the_model_writes_are_not_covered(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    before = scene.events.read(scene.run_id)[-1].sequence
    inner = explainer(scene, "Simplify. [[step 1]]")

    def slow(*args: Any) -> Any:
        log = Log(scene.run_id)
        log.add("run.completed", {"final_status": "COMPLETED"})
        scene.events.append(EventDraft(**log.events[0].model_dump(exclude={"sequence"})))
        return inner(*args)

    report = scene.report(explainer=slow)
    assert report is not None
    # The foreign event is not covered, nor is anything after it.
    assert report.sequence == before


def test_without_a_model_the_report_is_created_and_says_what_is_pending(tmp_path: Path) -> None:
    def unavailable() -> FakeModelAdapter:
        raise EngineUnavailableError("no model")

    scene = Scene(tmp_path)
    report = scene.report(explainer=model_explainer(unavailable, scene.store, model_name="fake"))
    assert report is not None
    assert report.content.proofs[0].derivation is not None
    assert "EXPLANATIONS" in report.content.pending
