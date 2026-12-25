"""Reuse of an object across problems: ``GET /knowledge-graph/{id}/reuse`` (F-21.16)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from mathlab.api import create_app
from mathlab.api.read import ReadBackend
from mathlab.core.event import EventEnvelope
from mathlab.core.status import VerificationStatus
from mathlab.knowledge.knowledge_reuse import PREFIX, ReusingProblem, reusing_problems
from mathlab.problems.problem_import import PROBLEM_STREAM_ID
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.knowledge import (
    KnowledgeEdge,
    KnowledgeObject,
    ObjectClass,
    ValidityScope,
)
from mathlab.storage.snapshots import InMemorySnapshotStore
from mathlab.testing.events import Log, step_proposed, step_rejected, step_verified

NOW = datetime(2026, 12, 21, tzinfo=UTC)

LEMMA = KnowledgeObject(
    object_id=uuid4(),
    object_class=ObjectClass.LEMMA,
    name="add_zero_again",
    content={},
    source_id=uuid4(),
    proof_artifact_id=f"sha256:{'0' * 64}",
    verification_status=VerificationStatus.VERIFIED,
    created_at=NOW,
)


def run(
    problem_id: UUID,
    statement: str,
    title: str,
    *,
    minute: int,
    outcome: str | None = "verified",
    run_id: UUID | None = None,
) -> Log:
    """A run of ``problem_id`` with one step citing the lemma, unless ``outcome`` is ``None``."""
    log = Log(run_id)
    at: dict[str, Any] = {"timestamp": NOW + timedelta(minutes=minute)}
    created = {
        "problem_id": str(problem_id),
        "title": title,
        "mode": "MATHEMATICAL_EXPLORATION",
        "max_model_calls": 10,
        "max_runtime_seconds": 60,
        "statement_id": str(uuid4()),
        "statement_hash": f"sha256:{statement * 64}",
        "lean_code": "theorem t : True",
    }
    log.add("run.created", created, **at)
    if outcome is None:
        return log
    step = uuid4()
    cited = [{"kind": "VERIFIER", "identifier": f"{PREFIX}{LEMMA.object_id}"}]
    log.add("proof.step.proposed", step_proposed(step, uuid4(), sources=cited), **at)
    if outcome == "verified":
        log.add("proof.step.verified", step_verified(step, uuid4()), **at)
    elif outcome == "rejected":
        log.add("proof.step.rejected", step_rejected(step), **at)
    elif outcome == "accepted":
        log.add("proof.step.accepted", {"step_id": str(step)}, **at)
    return log


def origin(problem_id: UUID) -> Log:
    return run(problem_id, "a", "origin", minute=0, outcome=None, run_id=LEMMA.source_id)


def reuse(*logs: Log) -> tuple[ReusingProblem, ...]:
    return reusing_problems(
        LEMMA.object_id, LEMMA.source_id, {log.run_id: log.events for log in logs}
    )


def test_a_verified_step_on_another_problem_is_reuse() -> None:
    problem = uuid4()
    later = run(problem, "b", "other", minute=2)
    earlier = run(problem, "b", "other", minute=1)

    assert reuse(origin(uuid4()), later, earlier) == (
        ReusingProblem(problem_id=problem, title="other", run_ids=(earlier.run_id, later.run_id)),
    )


def test_a_use_without_verification_does_not_count() -> None:
    logs = [
        run(uuid4(), str(minute), outcome, minute=minute, outcome=outcome)
        for minute, outcome in enumerate(("proposed", "accepted", "rejected"), start=1)
    ]

    assert reuse(origin(uuid4()), *logs) == ()


def test_only_the_runs_with_a_verified_step_are_listed() -> None:
    problem = uuid4()
    failed = run(problem, "b", "other", minute=1, outcome="rejected")
    proved = run(problem, "b", "other", minute=2)

    [found] = reuse(origin(uuid4()), failed, proved)

    assert found.run_ids == (proved.run_id,)


def test_the_origin_problem_is_not_another_problem() -> None:
    problem = uuid4()
    same_problem = run(problem, "a", "again", minute=1)
    # A golden task gets a new problem ID at every start (F-10.23), but keeps its statement.
    restarted = run(uuid4(), "a", "again", minute=2)
    # A new formalization keeps the problem ID; its restarts belong to the origin problem too.
    reformalized = run(problem, "c", "again", minute=3)
    restarted_reformalized = run(uuid4(), "c", "again", minute=4)

    assert (
        reuse(origin(problem), same_problem, restarted, reformalized, restarted_reformalized) == ()
    )


def test_restarts_of_one_statement_are_one_problem() -> None:
    first_problem = uuid4()
    first = run(first_problem, "b", "g01", minute=1)
    second = run(uuid4(), "b", "g01", minute=3)
    between = run(uuid4(), "d", "g02", minute=2)

    found = reuse(origin(uuid4()), second, between, first)

    assert [(p.title, p.run_ids) for p in found] == [
        ("g01", (first.run_id, second.run_id)),
        ("g02", (between.run_id,)),
    ]
    assert found[0].problem_id == first_problem


class Knowledge:
    def objects(self) -> list[KnowledgeObject]:
        return [LEMMA]

    def edges(self) -> list[KnowledgeEdge]:
        return []

    def get(self, object_id: UUID) -> KnowledgeObject | None:
        return LEMMA if object_id == LEMMA.object_id else None

    def statement(self, object_id: UUID) -> str | None:
        return None

    def edges_from(self, object_id: UUID) -> list[KnowledgeEdge]:
        return []

    def edges_to(self, object_id: UUID) -> list[KnowledgeEdge]:
        return []

    def validity(self, object_id: UUID) -> ValidityScope:
        return ValidityScope()


class Events:
    def __init__(self, *logs: Log) -> None:
        self._events = {log.run_id: log.events for log in logs}

    def read(self, run_id: UUID, after_sequence: int = 0) -> list[EventEnvelope]:
        return self._events.get(run_id, [])[after_sequence:]

    def run_ids(self) -> list[UUID]:
        return [PROBLEM_STREAM_ID, *self._events]


def get(tmp_path: Path, events: Events, object_id: UUID, *, store: bool = True) -> Any:
    backend = ReadBackend(
        events,
        InMemorySnapshotStore(),
        FileSystemArtifactStore(tmp_path),
        Knowledge() if store else None,
    )
    return TestClient(create_app(backend)).get(f"/api/v1/knowledge-graph/{object_id}/reuse")


def test_the_endpoint_lists_the_other_problems(tmp_path: Path) -> None:
    problem = uuid4()
    other = run(problem, "b", "other", minute=1)

    response = get(tmp_path, Events(origin(uuid4()), other), LEMMA.object_id)

    assert response.json() == {
        "object_id": str(LEMMA.object_id),
        "problems": [
            {"problem_id": str(problem), "title": "other", "run_ids": [str(other.run_id)]}
        ],
    }


def test_an_unknown_object_is_not_found(tmp_path: Path) -> None:
    response = get(tmp_path, Events(), uuid4())

    assert response.status_code == 404
    assert response.json()["error"] == "NOT_FOUND"


def test_without_a_knowledge_store_the_endpoint_is_unavailable(tmp_path: Path) -> None:
    response = get(tmp_path, Events(), LEMMA.object_id, store=False)

    assert response.status_code == 503
    assert response.json()["error"] == "UNAVAILABLE"
