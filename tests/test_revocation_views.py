"""No view shows a withdrawn result as verified (F-04.29)."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from mathlab.api import API_PREFIX, create_app
from mathlab.api.read import ReadBackend
from mathlab.attempts import rebuild_attempts
from mathlab.core.event_types import validate_payload
from mathlab.core.revocation import claimed_result, effective_events
from mathlab.core.status import ProofNodeStatus, VerificationStatus
from mathlab.counterexamples import rebuild_counterexamples
from mathlab.engines.verification_cache import CacheEntry, Dependencies, VerificationCache
from mathlab.knowledge.knowledge_reuse import PREFIX, reuse_counts
from mathlab.knowledge.positive_memory import rebuild_positive_memory
from mathlab.messaging import VerificationResults
from mathlab.overview import RunInput, build_overview
from mathlab.proof_report import runs_to_report
from mathlab.replay_marks import replay_marks
from mathlab.run_metrics import rebuild_run_metrics
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.events import EventDraft
from mathlab.storage.projections import ResearchProjection, rebuild
from mathlab.storage.snapshots import InMemorySnapshotStore
from mathlab.testing.events import (
    Log,
    attempt_finished,
    attempt_started,
    step_proposed,
    step_verified,
)
from test_overview import created
from test_proof_report import Scene

ARTIFACT = "sha256:" + "a" * 64


def revoked(result_id: UUID) -> dict[str, Any]:
    return {
        "verification_result_id": str(result_id),
        "artifact": ARTIFACT,
        "recheck": "sha256:" + "b" * 64,
        "reason": "the recheck rejects the proof",
    }


@dataclass
class Proved:
    """A run with a verified step, lemma, proof and counterexample."""

    log: Log
    node: UUID
    step: UUID
    attempt: UUID
    proof: UUID
    lemma: UUID
    counterexample: UUID
    cited: UUID

    def withdraw(self, *result_ids: UUID) -> None:
        for result_id in result_ids:
            self.log.add("proof.verification.revoked", revoked(result_id))


def proved_run() -> Proved:
    log = Log()
    node, step, attempt = uuid4(), uuid4(), uuid4()
    proof, lemma, counterexample, cited = uuid4(), uuid4(), uuid4(), uuid4()
    problem, lemma_id = uuid4(), uuid4()
    log.add("run.created", created(problem, "Sums"))
    log.add("proof.attempt.started", attempt_started(attempt, problem_id=str(problem)))
    log.add("proof.goal.created", {"proof_node_id": str(node), "goal": "n + 0 = n"})
    source = {"kind": "LIBRARY", "identifier": f"{PREFIX}{cited}"}
    log.add(
        "proof.step.proposed",
        step_proposed(step, attempt, sources=[source]),
        proof_node_id=node,
    )
    log.add("proof.step.verified", step_verified(step, proof, artifact=ARTIFACT))
    log.add(
        "lemma.verified",
        {"lemma_id": str(lemma_id), "verification_result_id": str(lemma), "artifact": ARTIFACT},
    )
    found = uuid4()
    log.add(
        "counterexample.found",
        {
            "counterexample_id": str(found),
            "formal_statement_id": str(uuid4()),
            "assignment": {"n": 1},
        },
    )
    log.add(
        "counterexample.checked",
        {
            "counterexample_id": str(found),
            "verification_status": "VERIFIED",
            "verification_result_id": str(counterexample),
            "artifact": ARTIFACT,
        },
    )
    log.add("proof.attempt.finished", attempt_finished(attempt, stop_reason="proved"))
    log.add("proof.completed", {"attempt_id": str(attempt), "verification_result_id": str(proof)})
    log.add("run.completed", {"final_status": "COMPLETED"})
    return Proved(log, node, step, attempt, proof, lemma, counterexample, cited)


def test_effective_events_leave_out_only_the_claims_of_withdrawn_results() -> None:
    run = proved_run()
    assert effective_events(run.log.events) == run.log.events

    run.withdraw(run.proof)
    kept = effective_events(run.log.events)

    claims = [c[0] for e in kept if (c := claimed_result(validate_payload(e))) is not None]
    assert claims == [run.lemma, run.counterexample]
    assert len(kept) == len(run.log.events) - 2  # proof.step.verified and proof.completed
    assert kept[-1].type == "proof.verification.revoked"


def test_an_agent_message_citing_a_withdrawn_result_counts_as_unresolved() -> None:
    log, result_id = Log(), uuid4()
    log.add(
        "agent.result.reported",
        {
            "message": {
                "task_id": "TASK-1",
                "agent": "prover",
                "status": "PARTIAL_SUCCESS",
                "method": "induction",
                "verification": {"base_case": "VERIFIED", "step": "REJECTED"},
                "evidence_ids": [],
                "generated_lemmas": [],
                "remaining_goals": 0,
                "recommended_next_action": None,
                "verification_result_ids": {"base_case": str(result_id)},
            },
            "downgraded_parts": [],
        },
    )
    log.add("proof.verification.revoked", revoked(result_id))

    message = effective_events(log.events)[0].payload["message"]

    assert isinstance(message, dict)
    assert message["verification"] == {"base_case": "UNRESOLVED", "step": "REJECTED"}
    assert log.events[0].payload["message"]["verification"]["base_case"] == "VERIFIED"  # type: ignore[index, call-overload]


def test_attempts_metrics_marks_memory_counterexamples_and_reuse() -> None:
    run = proved_run()
    events = run.log.events
    assert rebuild_attempts(events).state()[run.attempt].terminal_success
    assert replay_marks(events)[0].sft_eligible
    assert rebuild_positive_memory(events)
    assert reuse_counts(events)[run.cited] == 1

    run.withdraw(run.proof, run.lemma, run.counterexample)

    attempt = rebuild_attempts(events).state()[run.attempt]
    assert attempt.verification.status is VerificationStatus.OPEN
    assert attempt.verification.valid_steps == 0
    metrics = rebuild_run_metrics(events).get(run.log.run_id)
    assert metrics is not None
    assert (metrics.verified_proofs, metrics.verified_lemmas, metrics.checks) == (0, 0, 0)
    mark = replay_marks(events)[0]
    assert (mark.verification_status, mark.sft_eligible) == (VerificationStatus.OPEN, False)
    assert rebuild_positive_memory(events) == ()
    (view,) = rebuild_counterexamples(events).state().values()
    assert view.verification_status is VerificationStatus.OPEN
    assert reuse_counts(events)[run.cited] == 0


def test_overview_counts_no_withdrawn_result() -> None:
    run = proved_run()
    status = rebuild(run.log.events).runs[run.log.run_id].status

    def success() -> tuple[int, int, int]:
        found = build_overview([RunInput(run.log.run_id, status, run.log.events)]).success
        return found.runs_with_proof, found.verified_lemmas, found.checked_counterexamples

    assert success() == (1, 1, 1)
    run.withdraw(run.proof, run.lemma, run.counterexample)
    assert success() == (0, 0, 0)


def test_runs_due_for_a_report_need_a_proof_that_stands() -> None:
    run = proved_run()

    class Events:
        def read(self, run_id: UUID, after_sequence: int = 0) -> list[Any]:
            return run.log.events

        def run_ids(self) -> list[UUID]:
            return [run.log.run_id]

    assert runs_to_report(Events()) == [run.log.run_id]
    run.withdraw(run.proof)
    assert runs_to_report(Events()) == []


@pytest.mark.parametrize("split", [False, True], ids=["from start", "from a snapshot"])
def test_research_projection_opens_what_the_result_had_verified(split: bool) -> None:
    run = proved_run()
    before = rebuild(run.log.events)
    graph = before.proof_graphs[run.log.run_id]
    assert graph.nodes[run.node].status is ProofNodeStatus.VERIFIED
    assert before.metrics[run.log.run_id].steps_verified == 1
    run.withdraw(run.proof)

    if split:
        projection = ResearchProjection.restore(before)
        projection.apply(run.log.events[-1])
        state = projection.state()
    else:
        state = rebuild(run.log.events)

    graph = state.proof_graphs[run.log.run_id]
    assert graph.nodes[run.node].status is ProofNodeStatus.WAITING
    assert graph.steps[run.step].verification is VerificationStatus.OPEN
    assert graph.steps[run.step].verification_result_id is None
    assert graph.attempts[run.attempt].verification is VerificationStatus.OPEN
    assert graph.attempts[run.attempt].verification_result_id is None
    assert state.metrics[run.log.run_id].steps_verified == 0


def test_a_goal_stays_verified_by_another_step() -> None:
    run = proved_run()
    other, result_id = uuid4(), uuid4()
    run.log.add("proof.step.proposed", step_proposed(other, run.attempt), proof_node_id=run.node)
    run.log.add("proof.step.verified", step_verified(other, result_id))
    run.withdraw(run.proof)

    graph = rebuild(run.log.events).proof_graphs[run.log.run_id]

    assert graph.nodes[run.node].status is ProofNodeStatus.VERIFIED


def test_agents_cannot_claim_a_withdrawn_result() -> None:
    run = proved_run()
    results = VerificationResults.from_events(run.log.events)
    assert run.proof in results

    run.withdraw(run.proof)
    replayed = VerificationResults.from_events(run.log.events)
    replayed.apply(run.log.events[4])  # the old verdict again

    assert run.proof not in replayed
    assert run.lemma in replayed


def test_report_views_and_exports_show_a_withdrawn_proof_as_rejected(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    stored = scene.created()
    backend = ReadBackend(scene.events, InMemorySnapshotStore(), scene.store)
    client = TestClient(create_app(backend), raise_server_exceptions=False)
    url = f"{API_PREFIX}/runs/{scene.run_id}/reports/1"
    assert "Status: VERIFIED" in client.get(f"{url}/export?format=markdown").text

    last = scene.events.read(scene.run_id)[-1]
    scene.events.append(
        EventDraft(
            **last.model_dump(
                exclude={"sequence", "event_id", "type", "payload", "schema_version"}
            ),
            event_id=uuid4(),
            type="proof.verification.revoked",
            schema_version=1,
            payload=revoked(scene.result.id),
        )
    )

    content = client.get(url).json()["content"]
    assert content["proofs"][0]["verification"]["status"] == "REJECTED"
    assert content["proofs"][0]["verification"]["archive_confirms"] is False
    compared = {a["comparison"]["attempt_id"]: a["comparison"] for a in content["attempts"]}
    assert compared[str(scene.proved)]["verification_status"] == "REJECTED"
    assert content["metrics"]["verified_proofs"] == 0
    assert any("withdrawn" in note for note in content["notes"])
    preview = client.get(f"{url}/preview").text
    assert "Status: VERIFIED" not in preview and "Status: REJECTED" in preview
    markdown = client.get(f"{url}/export?format=markdown").text
    assert "Status: VERIFIED" not in markdown
    assert "a helper: VERIFIED" in markdown  # rests on a result of its own
    assert "Withdrawn" in markdown
    assert client.get(f"{url}/export?format=lean").status_code == 404
    step = client.get(f"{url}/proofs/{scene.result.id}/steps/0").json()
    assert step["status"] == "NOT_VERIFIED"
    assert stored.content.proofs[0].verification.status is VerificationStatus.VERIFIED
    assert runs_to_report(scene.events) == []


def test_a_step_and_attempt_verified_twice_keep_the_other_result() -> None:
    run = proved_run()
    second = uuid4()
    run.log.add("proof.step.verified", step_verified(run.step, second))
    run.log.add(
        "proof.completed", {"attempt_id": str(run.attempt), "verification_result_id": str(second)}
    )
    run.withdraw(second)

    state = rebuild(run.log.events)
    graph = state.proof_graphs[run.log.run_id]
    assert graph.steps[run.step].verification_result_id == run.proof
    assert graph.steps[run.step].verification is VerificationStatus.VERIFIED
    assert graph.attempts[run.attempt].verification_result_id == run.proof
    assert graph.nodes[run.node].status is ProofNodeStatus.VERIFIED
    assert state.metrics[run.log.run_id].steps_verified == 1

    run.withdraw(run.proof)
    state = rebuild(run.log.events)
    graph = state.proof_graphs[run.log.run_id]
    assert graph.steps[run.step].verification is VerificationStatus.OPEN
    assert graph.attempts[run.attempt].verification is VerificationStatus.OPEN
    assert state.metrics[run.log.run_id].steps_verified == 0


def test_an_earlier_state_shows_no_withdrawn_result(tmp_path: Path) -> None:
    run = proved_run()
    before = run.log.events[-1].sequence
    run.withdraw(run.proof)

    class Events:
        def read(self, run_id: UUID, after_sequence: int = 0) -> list[Any]:
            return [e for e in run.log.events if e.sequence > after_sequence]

        def run_ids(self) -> list[UUID]:
            return [run.log.run_id]

    backend = ReadBackend(Events(), InMemorySnapshotStore(), FileSystemArtifactStore(tmp_path))
    client = TestClient(create_app(backend), raise_server_exceptions=False)
    url = f"{API_PREFIX}/runs/{run.log.run_id}/snapshot?at={before}"

    body = client.get(url).json()

    run_id = str(run.log.run_id)
    assert body["sequence"] == before
    graph = body["state"]["proof_graphs"][run_id]
    assert graph["steps"][str(run.step)]["verification"] == "OPEN"
    assert graph["nodes"][str(run.node)]["status"] == "WAITING"
    assert graph["attempts"][str(run.attempt)]["verification"] == "OPEN"
    assert body["state"]["metrics"][run_id]["steps_verified"] == 0


def test_the_cache_forgets_a_withdrawn_result(tmp_path: Path) -> None:
    scene = Scene(tmp_path / "scene")
    scene.created()
    result = scene.result
    cache = VerificationCache(tmp_path / "cache")
    key = "sha256:" + "c" * 64
    cache.put(
        CacheEntry(
            key=key,
            statement_hash="sha256:" + "d" * 64,
            dependencies=Dependencies(toolchain="lean", packages={}),
            result=result,
        )
    )

    assert cache.discard({uuid4()}) == 0
    assert cache.get(key) is not None
    assert cache.discard({result.id}) == 1
    assert cache.get(key) is None


def test_a_report_naming_a_withdrawn_proof_is_due_again() -> None:
    run = proved_run()
    second = uuid4()
    run.log.add(
        "proof.completed", {"attempt_id": str(run.attempt), "verification_result_id": str(second)}
    )
    run.log.add(
        "report.created",
        {
            "report_id": str(uuid4()),
            "version": 1,
            "artifact": ARTIFACT,
            "covered_sequence": run.log.events[-1].sequence,
            "verification_result_ids": [str(run.proof), str(second)],
            "complete": True,
        },
    )

    class Events:
        def read(self, run_id: UUID, after_sequence: int = 0) -> list[Any]:
            return run.log.events

        def run_ids(self) -> list[UUID]:
            return [run.log.run_id]

    assert runs_to_report(Events()) == []
    run.withdraw(second)
    assert runs_to_report(Events()) == [run.log.run_id]
