"""Workflow D runs the six steps of ARCH §7.4 after every run (F-09.06)."""

import ast
import logging
from pathlib import Path
from uuid import UUID

import pytest

import mathlab.post_run as post_run_module
from mathlab.core.event_types import validate_payload
from mathlab.core.provenance import VersionContext
from mathlab.core.run import RunStatus
from mathlab.core.status import VerificationStatus
from mathlab.post_run import POSTPROCESSED, post_process, post_process_on_end
from mathlab.replay_marks import MARKED
from mathlab.storage.knowledge import KnowledgeEdge, KnowledgeObject
from test_knowledge_ingest import MemoryEvents, MemoryKnowledge
from test_replay_marks import scene

VERSIONS = VersionContext(toolchain="leanprover/lean4:v4.0.0")


def ended_run() -> tuple[MemoryEvents, UUID, UUID, UUID]:
    log, proved, failed, _ = scene()
    log.add("run.completed", {"final_status": "COMPLETED"})
    return MemoryEvents(log.events), log.run_id, proved, failed


def test_every_step_leaves_an_event() -> None:
    events, run_id, proved, failed = ended_run()
    result = post_process(events, MemoryKnowledge(), run_id, VERSIONS)
    assert result is not None
    [recorded] = events.of_type(POSTPROCESSED)
    assert validate_payload(recorded) == result
    # 1: final status and metrics
    assert result.final_status is RunStatus.COMPLETED
    assert result.metrics["proof_attempts"] == 3
    # 2: every attempt with its dimensions, no total score
    alternatives = {a.attempt_id: a for a in result.alternatives}
    assert len(alternatives) == 3
    assert alternatives[proved].verification_status is VerificationStatus.VERIFIED
    assert alternatives[proved].method == "proof.induction.natural_numbers"
    # 3: knowledge ingestion ran (no verified lemma in this run)
    assert (result.knowledge_entry_ids, result.knowledge_failed) == ([], False)
    # 4: the failed attempt is negative evidence, the proved one is not
    assert result.negative_evidence == [failed]
    # 5: finished attempts are marked as replay data with their own events
    assert set(result.replay_marked) == {proved, failed}
    assert {e.payload["attempt_id"] for e in events.of_type(MARKED)} == {str(proved), str(failed)}
    # 6: the proof report is requested
    assert result.report == "REQUESTED"


def test_a_second_run_of_the_workflow_writes_nothing() -> None:
    events, run_id, _, _ = ended_run()
    post_process(events, MemoryKnowledge(), run_id, VERSIONS)
    count = len(events.events)
    assert post_process(events, MemoryKnowledge(), run_id, VERSIONS) is None
    assert len(events.events) == count


class FailingKnowledge(MemoryKnowledge):
    def add(self, obj: KnowledgeObject) -> KnowledgeObject:
        raise RuntimeError("store down")

    def add_edge(self, edge: KnowledgeEdge) -> KnowledgeEdge:
        raise RuntimeError("store down")


def test_failed_ingestion_is_recorded_and_the_other_steps_still_run(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    events, run_id, proved, failed = ended_run()

    def broken(*_: object) -> None:
        raise RuntimeError("store down")

    monkeypatch.setattr(post_run_module, "ingest_run", broken)
    with caplog.at_level(logging.ERROR, logger="mathlab.post_run"):
        post_process_on_end(events, FailingKnowledge(), VERSIONS)(run_id)
    assert [r.message for r in caplog.records] == ["knowledge ingestion failed"]
    [recorded] = events.of_type(POSTPROCESSED)
    assert recorded.payload["knowledge_failed"] is True
    marked = recorded.payload["replay_marked"]
    assert isinstance(marked, list)
    assert set(marked) == {str(proved), str(failed)}


def test_an_unknown_run_is_not_post_processed() -> None:
    events, _, _, _ = ended_run()
    assert post_process(events, MemoryKnowledge(), UUID(int=0), VERSIONS) is None


def test_workflow_d_changes_no_model_weights() -> None:
    """Neither Workflow D nor the replay marks import a training or tensor library."""
    forbidden = {"torch", "transformers", "safetensors", "optuna", "ray", "peft", "trl"}
    for module in ("post_run", "replay_marks"):
        tree = ast.parse(
            Path(post_run_module.__file__).with_name(f"{module}.py").read_text("utf-8")
        )
        imported = {
            name.split(".")[0]
            for node in ast.walk(tree)
            if isinstance(node, ast.Import | ast.ImportFrom)
            for name in (
                [a.name for a in node.names]
                if isinstance(node, ast.Import)
                else [node.module or ""]
            )
        }
        assert not imported & forbidden, module
