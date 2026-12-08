"""Replay data marks keep versions, context and verification status (ARCH §7.4; F-12.08)."""

import ast
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

import mathlab.replay_marks as replay_marks_module
from mathlab.core.status import VerificationStatus
from mathlab.replay_marks import MARKED, MARKER, mark, replay_marks, sft_examples
from mathlab.testing.events import Log, attempt_finished, attempt_started, sample_setup


def attempt(log: Log, problem: UUID, *, finish: bool = True) -> UUID:
    attempt_id = uuid4()
    log.add("proof.attempt.started", attempt_started(attempt_id, problem_id=str(problem)))
    if finish:
        log.add("proof.attempt.finished", attempt_finished(attempt_id))
    return attempt_id


def scene() -> tuple[Log, UUID, UUID, UUID]:
    """A classified problem with one proved, one failed and one unfinished attempt."""
    log = Log()
    problem = uuid4()
    log.add(
        "problem.classified",
        {
            "problem_id": str(problem),
            "domain": "number_theory",
            "methods": ["proof.induction.natural_numbers"],
            "complexity": 1,
            "classifier": "rules",
            "classifier_version": "1",
        },
    )
    proved, failed = attempt(log, problem), attempt(log, problem)
    attempt(log, problem, finish=False)
    result = uuid4()
    log.add("proof.completed", {"attempt_id": str(proved), "verification_result_id": str(result)})
    return log, proved, failed, result


def test_marks_carry_versions_context_and_verification_status() -> None:
    log, proved, failed, result = scene()
    marks = {m.attempt_id: m for m in replay_marks(log.events)}
    assert set(marks) == {proved, failed}  # the unfinished attempt is not marked
    model = sample_setup()["model"]
    good = marks[proved]
    assert (good.marker, good.model_name, good.model_version, good.prompt_version) == (
        MARKER,
        model["name"],
        model["version"],
        model["prompt_version"],
    )
    assert (good.agent_id, good.agent_version) == ("induction_agent", "1.2.0")
    assert (good.problem_class, good.strategy_id) == (
        "number_theory",
        "proof.induction.natural_numbers",
    )
    assert good.verification_status is VerificationStatus.VERIFIED
    assert good.verification_result_id == result and good.sft_eligible
    bad = marks[failed]
    assert bad.verification_status is VerificationStatus.OPEN and not bad.sft_eligible


def test_unverified_attempts_are_excluded_from_sft() -> None:
    log, proved, _, _ = scene()
    assert [m.attempt_id for m in sft_examples(replay_marks(log.events))] == [proved]


def test_an_unverified_mark_cannot_claim_sft_eligibility() -> None:
    log, _, failed, _ = scene()
    (bad,) = (m for m in replay_marks(log.events) if m.attempt_id == failed)
    with pytest.raises(ValidationError):
        type(bad).model_validate(bad.model_dump() | {"sft_eligible": True})


def test_marked_attempts_are_not_marked_again() -> None:
    log, _, _, _ = scene()
    for m in replay_marks(log.events):
        log.add(MARKED, m.model_dump(mode="json"))
    assert replay_marks(log.events) == ()


def test_unclassified_problem_keeps_an_open_problem_class() -> None:
    log = Log()
    attempt(log, uuid4())
    (only,) = replay_marks(log.events)
    assert only.problem_class is None
    assert mark  # public for Workflow D


def test_marking_touches_no_model_weights() -> None:
    """The module imports nothing that could load or train a model."""
    source = Path(replay_marks_module.__file__).read_text(encoding="utf-8")
    imported = {
        name.split(".")[0] if isinstance(node, ast.Import) else (node.module or "")
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Import | ast.ImportFrom)
        for name in ([a.name for a in node.names] if isinstance(node, ast.Import) else [""])
    }
    assert all(m.startswith(("mathlab.", "collections")) for m in imported), imported
    assert not any("model_adapter" in m or "local_models" in m for m in imported)
