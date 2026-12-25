"""Quotas per user across all their runs and run quotas at the start (F-24.10)."""

import json
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from mathlab import server
from mathlab.access import HumanRole, Principal
from mathlab.api import API_PREFIX, create_app
from mathlab.api.read import list_runs
from mathlab.core.event_types import RunCreated
from mathlab.ops.user_quota import QUOTA_STREAM_ID, UserQuota, check_user_quota, report_usage
from mathlab.storage.events import EventDraft
from mathlab.testing.events import Log
from test_api_runs import ODD_SUM, StoreWithRunIds, system

RESEARCHER = Principal(name="r1", role=HumanRole.RESEARCHER)


def http(
    tmp_path: Path, quota: UserQuota | None, store: Any = None, principal: Principal = RESEARCHER
) -> tuple[TestClient, Any, Any, Any]:
    store, bus, runs, commands, backend = system(
        tmp_path,
        store=store,
        user_quota=lambda p: quota if p.name == principal.name else None,
        run_ids=lambda: store.run_ids(),
        history=lambda run_id: [e for e in store.events if e.run_id == run_id],
    )
    app = create_app(backend, bus, commands, runs)
    app.state.principal = principal
    return TestClient(app), store, runs, backend


def start(client: TestClient, **body: Any) -> Any:
    return client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM, **body})


def created(store: Any, run_id: UUID) -> dict[str, Any]:
    event = next(e for e in store.events if e.type == "run.created" and e.run_id == run_id)
    return dict(event.payload)


def finish(client: TestClient, runs: Any, *run_ids: UUID) -> None:
    assert client.portal is not None
    for run_id in run_ids:
        client.portal.call(runs.wait, run_id)


def test_run_quotas_are_set_at_start_and_named_in_run_created(tmp_path: Path) -> None:
    client, store, runs, _ = http(tmp_path, None)
    with client:
        r = start(
            client,
            max_tokens=5000,
            max_cost=0.5,
            max_cpu_seconds=30,
            max_gpu_seconds=0,
            agent={"max_model_calls": 2, "max_cost": 0.1},
        )
        assert r.status_code == 202
        run_id = UUID(r.json()["run_id"])
        finish(client, runs, run_id)
    payload = created(store, run_id)
    assert payload["max_tokens"] == 5000
    assert payload["max_cost"] == 0.5
    assert payload["max_cpu_seconds"] == 30
    assert payload["max_gpu_seconds"] == 0
    assert payload["agent_quota"]["max_model_calls"] == 2
    assert payload["agent_quota"]["max_cost"] == 0.1
    assert payload["started_by"] == "r1"


def test_start_over_the_user_quota_is_refused_and_audited(tmp_path: Path) -> None:
    client, store, runs, backend = http(tmp_path, UserQuota(max_cost=1.0, max_runtime_seconds=700))
    with client:
        first = start(client, max_cost=0.6, runtime_seconds=300)
        assert first.status_code == 202
        second = start(client, max_cost=0.6, runtime_seconds=300)
        third = start(client, max_cost=0.4, runtime_seconds=300)
        assert third.status_code == 202
        finish(client, runs, UUID(first.json()["run_id"]), UUID(third.json()["run_id"]))
        fourth = start(client, max_cost=0.0, runtime_seconds=300)
    assert second.status_code == 403
    assert "cost" in second.json()["message"]
    assert fourth.status_code == 403 and "runtime_seconds" in fourth.json()["message"]
    audit = [e for e in store.events if e.run_id == QUOTA_STREAM_ID]
    assert [e.type for e in audit] == ["run.start.rejected"] * 2
    assert audit[0].payload["resource"] == "cost"
    assert audit[0].payload["reserved"] == 0.6 and audit[0].payload["requested"] == 0.6
    assert audit[0].payload["started_by"] == "r1"
    assert audit[1].payload["resource"] == "runtime_seconds"
    assert len([e for e in store.events if e.type == "run.created"]) == 2
    assert all(s.run_id != QUOTA_STREAM_ID for s in list_runs(backend).runs)


def test_run_without_a_limit_on_a_covered_resource_is_refused(tmp_path: Path) -> None:
    client, store, _, _ = http(tmp_path, UserQuota(max_tokens=10_000))
    with client:
        r = start(client)
    assert r.status_code == 403
    assert "must limit it too" in r.json()["message"]
    assert not any(e.type == "run.created" for e in store.events)


def test_quota_counts_stored_runs_of_the_same_user_only(tmp_path: Path) -> None:
    client, store, runs, _ = http(tmp_path, UserQuota(max_cost=1.0))
    with client:
        run_id = UUID(start(client, max_cost=0.8).json()["run_id"])
        finish(client, runs, run_id)
    # A new launcher, e.g. after a restart, reads the earlier run from the store.
    again, store, _, _ = http(tmp_path, UserQuota(max_cost=1.0), store=store)
    with again:
        assert start(again, max_cost=0.5).status_code == 403
    other = Principal(name="r2", role=HumanRole.RESEARCHER)
    third, store, runs, _ = http(tmp_path, UserQuota(max_cost=1.0), store=store, principal=other)
    with third:
        r = start(third, max_cost=0.5)
        assert r.status_code == 202
        finish(third, runs, UUID(r.json()["run_id"]))


def test_fork_keeps_the_source_quotas_and_counts_against_the_user(tmp_path: Path) -> None:
    client, store, runs, _ = http(tmp_path, UserQuota(max_cost=1.0))
    with client:
        source = UUID(start(client, max_cost=0.5, max_cpu_seconds=10).json()["run_id"])
        finish(client, runs, source)
        fork = client.post(f"{API_PREFIX}/runs/{source}/fork", json={})
        assert fork.status_code == 202
        fork_id = UUID(fork.json()["run_id"])
        finish(client, runs, fork_id)
        refused = client.post(f"{API_PREFIX}/runs/{source}/fork", json={})
    assert created(store, fork_id)["max_cost"] == 0.5
    assert created(store, fork_id)["max_cpu_seconds"] == 10
    assert refused.status_code == 403


def test_check_user_quota_allows_exactly_the_limit() -> None:
    def run(cost: float | None) -> RunCreated:
        return RunCreated.model_validate_json(
            json.dumps(
                {
                    "problem_id": "00000000-0000-4000-8000-000000000001",
                    "title": "t",
                    "mode": "MATHEMATICAL_EXPLORATION",
                    "max_model_calls": 1,
                    "max_runtime_seconds": 1,
                    "statement_id": "00000000-0000-4000-8000-000000000002",
                    "statement_hash": "h",
                    "lean_code": "theorem t : True := trivial",
                    "max_cost": cost,
                }
            )
        )

    quota = UserQuota(max_cost=1.0)
    assert check_user_quota(quota, [run(0.5)], run(0.5)) is None
    violation = check_user_quota(quota, [run(0.5), run(None)], run(0.6))
    assert violation is not None and violation.reserved == 0.5
    assert check_user_quota(UserQuota(), [run(5)], run(None)) is None


def test_quota_from_the_server_configuration_refuses_a_start_over_it(tmp_path: Path) -> None:
    config = server.ServerConfig.from_env(
        {"MATHLAB_DATABASE_URL": "postgresql://unused", "MATHLAB_USER_MAX_COST": "1.0"}
    )
    store = StoreWithRunIds()
    _, bus, runs, commands, backend = system(
        tmp_path,
        store=store,
        user_quota=server.quota_policy(config),
        run_ids=lambda: store.run_ids(),
        history=lambda run_id: [e for e in store.events if e.run_id == run_id],
    )
    app = create_app(backend, bus, commands, runs)
    app.state.principal = RESEARCHER
    with TestClient(app) as client:
        first = start(client, max_cost=0.6)
        over = start(client, max_cost=0.6)
        unlimited = start(client)
        assert first.status_code == 202
        finish(client, runs, UUID(first.json()["run_id"]))
    assert over.status_code == 403 and "cost" in over.json()["message"]
    assert unlimited.status_code == 403 and "must limit it too" in unlimited.json()["message"]
    assert [e.type for e in store.events if e.run_id == QUOTA_STREAM_ID] == [
        "run.start.rejected"
    ] * 2


def report_call(store: Any, run_id: UUID, cost: float) -> None:
    """The usage a proof report records in its run."""
    log = Log(run_id)
    log.add(
        "usage.recorded",
        {
            "agent_id": "explanation",
            "execution_id": str(uuid4()),
            "operation": "model.generate",
            "model": "m",
            "input_tokens": 70,
            "output_tokens": 30,
            "cost": cost,
        },
    )
    store.append(EventDraft(**log.events[0].model_dump(exclude={"sequence"})))


def test_usage_of_report_explanations_counts_against_the_quota(tmp_path: Path) -> None:
    quota = UserQuota(max_cost=1.0)
    client, store, runs, _ = http(tmp_path, quota)
    with client:
        run_id = UUID(start(client, max_cost=0.4).json()["run_id"])
        finish(client, runs, run_id)
        assert not server.quota_used_up_for_owner_of(run_id, store, quota)
        report_call(store, run_id, 0.3)
        refused = start(client, max_cost=0.4)
        report_call(store, run_id, 0.3)
    assert refused.status_code == 403
    assert server.quota_used_up_for_owner_of(run_id, store, quota)
    assert not server.quota_used_up_for_owner_of(run_id, store, UserQuota(max_cost=2.0))
    used = report_usage([e for e in store.events if e.run_id == run_id])
    assert used == {"cost": 0.6, "tokens": 200, "runtime_seconds": 0.0}


def test_runtime_of_report_explanations_is_counted_and_stops_them(tmp_path: Path) -> None:
    client, store, runs, _ = http(tmp_path, UserQuota(max_runtime_seconds=1000))
    with client:
        run_id = UUID(start(client, runtime_seconds=300).json()["run_id"])
        finish(client, runs, run_id)
    execution = str(uuid4())
    log = Log(run_id)
    agent = {"agent_id": "explanation", "execution_id": execution}
    log.add(
        "agent.started",
        {**agent, "agent_version": "1", "task_id": "report-explanation", "role": "EXPLANATION"},
    )
    log.add("agent.status.changed", {**agent, "status": "FINISHED"})
    begin, end = (EventDraft(**e.model_dump(exclude={"sequence"})) for e in log.events)
    store.append(begin)
    store.append(end.model_copy(update={"timestamp": begin.timestamp + timedelta(seconds=800)}))

    def explain(*_: Any) -> None:
        raise AssertionError("never called here")

    used = report_usage([e for e in store.events if e.run_id == run_id])
    assert used["runtime_seconds"] == 800
    enough, spent = UserQuota(max_runtime_seconds=2000), UserQuota(max_runtime_seconds=1000)
    assert server.within_quota(explain, enough, run_id, store) is explain
    assert server.within_quota(explain, spent, run_id, store) is None
    assert server.within_quota(explain, None, run_id, store) is explain


def test_without_a_configured_quota_nothing_is_limited() -> None:
    config = server.ServerConfig.from_env({"MATHLAB_DATABASE_URL": "postgresql://unused"})
    assert config.user_quota is None and server.quota_policy(config) is None
