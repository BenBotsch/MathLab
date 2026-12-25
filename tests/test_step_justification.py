"""Why a step of a checked proof is valid (F-13.06)."""

from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from mathlab.api import API_PREFIX, create_app
from mathlab.api.read import ReadBackend
from mathlab.core.status import VerificationStatus
from mathlab.proof_report import ProofReport
from mathlab.proofs.proof_steps import Premise, ProofStep, UsedHypothesis
from mathlab.step_justification import DependencyStatus, UnknownStepError, justify_step
from mathlab.storage.snapshots import InMemorySnapshotStore
from test_proof_report import Scene


def premise(name: str, kind: str = "theorem") -> Premise:
    return Premise(name=name, type="T", module="Init", kind=kind, cited=True)


def with_dependencies(report: ProofReport) -> ProofReport:
    """The recorded proof with two more steps that depend on each other."""
    [proof] = report.content.proofs
    assert proof.derivation is not None
    [first] = proof.derivation.steps
    opener = first.model_copy(update={"proved_by": (1,)})
    used = (
        UsedHypothesis(name="n", type="Nat", introduced_by=None),
        UsedHypothesis(name="h", type="P n", introduced_by=0),
        UsedHypothesis(name="lost", type="Q", introduced_by=7),
    )
    second: ProofStep = first.model_copy(
        update={
            "index": 1,
            "opened_by": (0,),
            "hypotheses": used,
            "premises": (
                premise("Nat.add_zero"),
                premise("propext", "axiom"),
                premise("sorryAx", "axiom"),
                premise("Cited.unused", "axiom"),
            ),
        }
    )
    derivation = proof.derivation.model_copy(update={"steps": (opener, second)})
    changed = proof.model_copy(update={"derivation": derivation})
    return report.model_copy(
        update={"content": report.content.model_copy(update={"proofs": (changed,)})}
    )


def test_confirmed_proof_names_and_marks_every_dependency(tmp_path: Path) -> None:
    report = with_dependencies(Scene(tmp_path).created())
    result = report.content.proofs[0].verification_result_id
    why = justify_step(report, result, 1)
    assert why.status is DependencyStatus.VERIFIED
    assert [(h.name, h.status.value) for h in why.hypotheses] == [
        ("n", "ASSUMPTION"),
        ("h", "INTRODUCED"),
        ("lost", "NOT_VERIFIED"),
    ]
    assert [(p.name, p.status.value) for p in why.premises] == [
        ("Nat.add_zero", "VERIFIED"),
        ("propext", "AXIOM"),
        ("sorryAx", "NOT_VERIFIED"),
        ("Cited.unused", "NOT_VERIFIED"),
    ]
    assert [(s.index, s.status.value) for s in why.builds_on] == [
        (0, "VERIFIED"),
        (7, "NOT_VERIFIED"),
    ]
    assert [s.index for s in justify_step(report, result, 0).closed_by] == [1]


@pytest.mark.parametrize(
    "check",
    [{"archive_confirms": False}, {"archive_confirms": None}, {"status": VerificationStatus.OPEN}],
)
def test_unconfirmed_proof_verifies_nothing(tmp_path: Path, check: dict[str, Any]) -> None:
    report = with_dependencies(Scene(tmp_path).created())
    proof = report.content.proofs[0]
    unconfirmed = proof.model_copy(
        update={"verification": proof.verification.model_copy(update=check)}
    )
    content = report.content.model_copy(update={"proofs": (unconfirmed,)})
    why = justify_step(
        report.model_copy(update={"content": content}), proof.verification_result_id, 1
    )
    statuses = [h.status for h in why.hypotheses]
    statuses += [p.status for p in why.premises]
    statuses += [s.status for s in why.builds_on]
    assert statuses
    assert {why.status, *statuses} == {DependencyStatus.NOT_VERIFIED}


def test_unknown_proof_step_or_missing_derivation(tmp_path: Path) -> None:
    report = Scene(tmp_path).created()
    result = report.content.proofs[0].verification_result_id
    with pytest.raises(UnknownStepError, match="no proof"):
        justify_step(report, uuid4(), 0)
    with pytest.raises(UnknownStepError, match="no step 5"):
        justify_step(report, result, 5)
    bare = report.content.proofs[0].model_copy(update={"derivation": None})
    content = report.content.model_copy(update={"proofs": (bare,)})
    with pytest.raises(UnknownStepError, match="no derivation"):
        justify_step(report.model_copy(update={"content": content}), result, 0)


def test_api_answers_for_a_stored_version(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    report = scene.created()
    result = report.content.proofs[0].verification_result_id
    client = TestClient(create_app(ReadBackend(scene.events, InMemorySnapshotStore(), scene.store)))
    base = f"{API_PREFIX}/runs/{scene.run_id}/reports"
    answer = client.get(f"{base}/1/proofs/{result}/steps/0")
    assert answer.status_code == 200
    assert answer.json() == justify_step(report, result, 0).model_dump(mode="json")
    for missing in (f"2/proofs/{result}/steps/0", f"1/proofs/{result}/steps/9"):
        assert client.get(f"{base}/{missing}").status_code == 404
