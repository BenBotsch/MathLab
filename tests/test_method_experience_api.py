"""Experience statistics per method: ``GET /methods/experience`` (F-21.17)."""

from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from mathlab.api import create_app
from mathlab.api.read import ReadBackend
from mathlab.core.event import EventEnvelope
from mathlab.methods.registry import CATALOGUE, MethodRegistry
from mathlab.problems.problem_classifier import Classification, RuleClassifier, classified_payload
from mathlab.problems.problem_import import PROBLEM_STREAM_ID
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.snapshots import InMemorySnapshotStore
from mathlab.testing.events import T0, Log, attempt_finished, attempt_started

STRATEGY = "complete-proof"
INDUCTION = "proof.induction.natural_numbers"


def run(problem: UUID, domain: str, method: str, *, proved: bool, minute: int = 0) -> Log:
    log = Log()
    at: dict[str, Any] = {"timestamp": T0 + timedelta(minutes=minute)}
    result = Classification(domain=domain, methods=("x",), complexity=1)
    log.add("problem.classified", classified_payload(problem, result, RuleClassifier()), **at)
    attempt = uuid4()
    started = attempt_started(attempt, None, problem_id=str(problem), strategy_id=method)
    log.add("proof.attempt.started", started, **at)
    log.add("proof.attempt.finished", attempt_finished(attempt, model_calls=2), **at)
    if proved:
        payload = {"attempt_id": str(attempt), "verification_result_id": str(uuid4())}
        log.add("proof.completed", payload, **at)
    return log


class Events:
    def __init__(self, *logs: Log) -> None:
        self._events = {log.run_id: log.events for log in logs}

    def read(self, run_id: UUID, after_sequence: int = 0) -> list[EventEnvelope]:
        assert run_id != PROBLEM_STREAM_ID, "the register is not a run"
        return self._events.get(run_id, [])[after_sequence:]

    def run_ids(self) -> list[UUID]:
        return [PROBLEM_STREAM_ID, *self._events]


def get(tmp_path: Path, *logs: Log, **params: str) -> Any:
    backend = ReadBackend(Events(*logs), InMemorySnapshotStore(), FileSystemArtifactStore(tmp_path))
    response = TestClient(create_app(backend)).get("/api/v1/methods/experience", params=params)
    assert response.status_code == 200
    return response.json()


def by_id(body: Any) -> dict[str, Any]:
    return {stats["method"]: stats for stats in body["methods"]}


def catalogue() -> set[str]:
    registry = MethodRegistry()
    registry.load_directory(CATALOGUE)
    return {m.id for m in registry.latest()}


def test_statistics_cover_the_catalogue_and_every_strategy_with_attempts(tmp_path: Path) -> None:
    body = get(
        tmp_path,
        run(uuid4(), "algebra", STRATEGY, proved=True),
        run(uuid4(), "number_theory", STRATEGY, proved=False),
    )

    assert body["problem_class"] is None
    assert body["problem_classes"] == ["algebra", "number_theory"]
    assert [m["method"] for m in body["methods"]] == sorted(catalogue() | {STRATEGY})
    stats = by_id(body)[STRATEGY]
    assert (stats["attempts"], stats["finished"], stats["verified"]) == (2, 2, 1)
    assert stats["success_rate"] == 0.5
    assert stats["success_by_class"] == {"algebra": 1.0, "number_theory": 0.0}
    assert stats["observed_valid_classes"] == ["algebra"]
    assert stats["mean_model_calls"] == 2.0
    assert [m["attempts"] for m in stats["preferred_models"]] == [2]
    unused = by_id(body)[INDUCTION]
    assert (unused["attempts"], unused["success_rate"]) == (0, None)


def test_one_problem_class_restricts_the_statistics_but_not_the_choice(tmp_path: Path) -> None:
    body = get(
        tmp_path,
        run(uuid4(), "algebra", STRATEGY, proved=True),
        run(uuid4(), "number_theory", STRATEGY, proved=False),
        problem_class="number_theory",
    )

    assert body["problem_class"] == "number_theory"
    assert body["problem_classes"] == ["algebra", "number_theory"]
    stats = by_id(body)[STRATEGY]
    assert (stats["attempts"], stats["verified"], stats["success_rate"]) == (1, 0, 0.0)


def test_the_latest_classification_of_a_problem_wins_across_runs(tmp_path: Path) -> None:
    problem = uuid4()
    later = run(problem, "number_theory", STRATEGY, proved=False, minute=2)
    earlier = run(problem, "algebra", STRATEGY, proved=False, minute=1)

    # The store lists runs by ID, not by time.
    for logs in ((later, earlier), (earlier, later)):
        assert get(tmp_path, *logs)["problem_classes"] == ["number_theory"]


def test_without_attempts_every_catalogue_method_is_listed_empty(tmp_path: Path) -> None:
    body = get(tmp_path)

    assert body["problem_classes"] == []
    assert {m["method"] for m in body["methods"]} == catalogue()
    assert all(m["attempts"] == 0 for m in body["methods"])
