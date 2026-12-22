"""Research Overview (F-15.11): one row per problem with the columns of UI §13.1."""

from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from mathlab.api import API_PREFIX, create_app
from mathlab.api.read import ReadBackend
from mathlab.core.run import RunStatus
from mathlab.overview import Overview, ProblemStatus, RunInput, build_overview
from mathlab.problems.problem_import import PROBLEM_STREAM_ID
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.snapshots import InMemorySnapshotStore
from mathlab.testing.events import T0, Log
from test_api_read import MemoryEventLog

GOLDEN = {"g01": "golden-m1"}


def created(problem_id: UUID, title: str, project: str | None = None) -> dict[str, Any]:
    return {
        **({} if project is None else {"project": project}),
        "problem_id": str(problem_id),
        "title": title,
        "mode": "BLIND_REDISCOVERY",
        "max_model_calls": 4,
        "max_runtime_seconds": 60,
        "statement_id": str(uuid4()),
        "statement_hash": "sha256:" + "0" * 64,
        "lean_code": "theorem t : True",
    }


def usage(tokens: int | None, cost: float | None) -> dict[str, Any]:
    return {
        "agent_id": "search",
        "execution_id": str(uuid4()),
        "operation": "model.complete",
        "input_tokens": tokens,
        "cost": cost,
    }


def at(minutes: int) -> dict[str, Any]:
    return {"timestamp": T0 + timedelta(minutes=minutes)}


def proved_run(problem: UUID) -> Log:
    log = Log()
    lemma = uuid4()
    log.add("run.created", created(problem, "g01"), **at(0))
    log.add("usage.recorded", usage(30, None), **at(1))
    log.add("lemma.discovered", {"lemma_id": str(lemma), "name": "two_pos"}, **at(2))
    log.add(
        "lemma.verified",
        {"lemma_id": str(lemma), "verification_result_id": str(uuid4())},
        **at(3),
    )
    log.add(
        "proof.completed",
        {"attempt_id": str(uuid4()), "verification_result_id": str(uuid4())},
        **at(4),
    )
    log.add("run.completed", {"final_status": "COMPLETED"}, **at(5))
    return log


def budget_run(problem: UUID, minute: int) -> Log:
    log = Log()
    log.add("run.created", created(problem, "Collatz"), **at(minute))
    log.add("usage.recorded", usage(None, None), **at(minute + 1))
    log.add(
        "run.completed",
        {"final_status": "COMPLETED", "stop_reason": "MODEL_CALL_BUDGET"},
        **at(minute + 2),
    )
    return log


def paused_run(problem: UUID) -> Log:
    log = Log()
    log.add("run.created", created(problem, "Goldbach"), **at(20))
    log.add("usage.recorded", usage(10, 0.5), **at(21))
    log.add("run.paused", {"reason": "review"}, **at(22))
    return log


def register(problem: UUID) -> Log:
    log = Log(PROBLEM_STREAM_ID)
    log.add("problem.created", {"problem_id": str(problem), "title": "Twin primes"}, **at(30))
    return log


def overview(*logs: tuple[Log, RunStatus], problems: Log | None = None) -> Overview:
    return build_overview(
        [RunInput(log.run_id, status, log.events) for log, status in logs],
        [] if problems is None else problems.events,
        GOLDEN,
    )


def test_each_problem_has_all_columns_of_ui_13_1() -> None:
    p1, p2, p3, p4 = (uuid4() for _ in range(4))
    proved = proved_run(p1)
    result = overview(
        (proved, RunStatus.COMPLETED),
        (budget_run(p2, 10), RunStatus.COMPLETED),
        (paused_run(p3), RunStatus.PAUSED),
        problems=register(p4),
    )
    rows = {row.problem_id: row for row in result.problems}

    row = rows[p1]
    assert row.title == "g01"
    assert row.status is ProblemStatus.PROVED
    assert row.last_activity == T0 + timedelta(minutes=5)
    assert row.agents_active == 0 and row.runs == 1 and row.active_runs == 0
    assert row.last_insight is not None
    assert (row.last_insight.kind, row.last_insight.run_id) == ("PROOF", proved.run_id)
    assert (row.cost.model_calls, row.cost.tokens, row.cost.cost) == (1, 30, None)
    assert row.benchmark is not None and row.benchmark.task_id == "g01"
    assert row.benchmark.list == "golden-m1"
    assert row.latest_run_id == proved.run_id
    assert row.recommendation.kind == "RULE" and row.recommendation.code == "REVIEW_PROOF"

    assert rows[p2].status is ProblemStatus.OPEN
    assert rows[p2].benchmark is None
    assert rows[p2].cost.tokens is None  # not measured is not 0
    assert rows[p2].recommendation.code == "RAISE_BUDGET"
    assert rows[p3].status is ProblemStatus.IN_PROGRESS
    assert rows[p3].cost.cost == 0.5
    assert rows[p3].recommendation.code == "RESUME_OR_STOP"
    assert rows[p4].status is ProblemStatus.NOT_STARTED
    assert rows[p4].title == "Twin primes" and rows[p4].runs == 0
    assert rows[p4].latest_run_id is None
    assert rows[p4].recommendation.code == "START_RUN"
    # Latest activity first.
    assert [r.problem_id for r in result.problems] == [p4, p3, p2, p1]


def test_runs_of_one_problem_are_aggregated() -> None:
    problem = uuid4()
    later = budget_run(problem, 10)
    result = overview(
        (later, RunStatus.COMPLETED),
        (budget_run(problem, 0), RunStatus.COMPLETED),
    )
    [row] = result.problems
    assert row.latest_run_id == later.run_id
    assert row.runs == 2
    assert row.cost.model_calls == 2
    assert row.last_activity == T0 + timedelta(minutes=12)


def test_a_row_lists_the_distinct_project_names_of_its_runs() -> None:
    """F-15.16, ADR-0014: names are compared exactly; without a name the row lists none."""
    named, unnamed, imported = uuid4(), uuid4(), uuid4()
    runs = []
    for name in ("number theory", "Primes", None, "Primes", "primes"):
        log = Log()
        log.add("run.created", created(named, "Collatz", name))
        runs.append((log, RunStatus.RUNNING))
    result = overview(
        *runs, (budget_run(unnamed, 0), RunStatus.COMPLETED), problems=register(imported)
    )
    rows = {row.problem_id: row.projects for row in result.problems}
    assert rows == {named: ("Primes", "number theory", "primes"), unnamed: (), imported: ()}


def test_lemma_is_the_last_insight_without_proof() -> None:
    problem = uuid4()
    log = proved_run(problem)
    log.events = [e for e in log.events if e.type != "proof.completed"]
    [row] = overview((log, RunStatus.COMPLETED)).problems
    assert row.status is ProblemStatus.OPEN
    assert row.last_insight is not None
    assert (row.last_insight.kind, row.last_insight.label) == ("LEMMA", "two_pos")
    assert row.recommendation.code == "CHANGE_STRATEGY"


def test_active_runs_warnings_and_success_metrics() -> None:
    p1, p2, p3 = uuid4(), uuid4(), uuid4()
    paused = paused_run(p3)
    budget = budget_run(p2, 10)
    result = overview(
        (proved_run(p1), RunStatus.COMPLETED),
        (budget, RunStatus.COMPLETED),
        (paused, RunStatus.PAUSED),
    )
    assert [r.run_id for r in result.active_runs] == [paused.run_id]
    assert {(w.code, w.run_id) for w in result.warnings} == {
        ("BUDGET_EXHAUSTED", budget.run_id),
        ("RUN_PAUSED", paused.run_id),
    }
    success = result.success
    assert (success.problems, success.problems_proved, success.runs) == (3, 1, 3)
    assert (success.runs_with_proof, success.verified_lemmas) == (1, 1)


def test_failed_run_is_a_warning_and_asks_for_inspection() -> None:
    log = Log()
    problem = uuid4()
    log.add("run.created", created(problem, "Fermat"))
    log.add("run.completed", {"final_status": "FAILED", "stop_reason": "AGENT_FAILED"})
    result = overview((log, RunStatus.FAILED))
    assert [w.code for w in result.warnings] == ["RUN_FAILED"]
    assert result.problems[0].recommendation.code == "INSPECT_FAILURE"


def test_overview_endpoint(tmp_path: Path) -> None:
    problem = uuid4()
    run = proved_run(problem)
    events = MemoryEventLog([run, register(uuid4())])
    backend = ReadBackend(events, InMemorySnapshotStore(), FileSystemArtifactStore(tmp_path))
    client = TestClient(create_app(backend))

    response = client.get(f"{API_PREFIX}/overview")
    assert response.status_code == 200
    body = Overview.model_validate(response.json())
    assert len(body.problems) == 2  # the register is a problem, not a run
    assert body.success.runs == 1
    [row] = [r for r in body.problems if r.problem_id == problem]
    assert row.status is ProblemStatus.PROVED
    assert row.benchmark is not None and row.benchmark.task_id == "g01"
