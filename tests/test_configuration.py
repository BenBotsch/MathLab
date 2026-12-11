"""System configuration with versions and audit events (F-15.12)."""

from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient

from mathlab import server
from mathlab.access import HumanRole, Principal
from mathlab.api import API_PREFIX, create_app
from mathlab.configuration import CONFIGURATION_STREAM_ID, secret_keys
from mathlab.core.profile import AgentProfile
from mathlab.storage.profiles import InMemoryProfileStore
from test_api_runs import ODD_SUM, system
from test_tactic_generator import NOW

PROFILE = {"provider": "anthropic", "model": "claude", "model_version": "v1"}


def environment(model: str) -> server.ServerConfig:
    return server.ServerConfig.from_env(
        {
            "MATHLAB_DATABASE_URL": "postgresql://unused",
            "MATHLAB_MODEL": model,
            "MATHLAB_CLAUDE_CLI_VERSION": "1.0",
        }
    )


def client(tmp_path: Path, principal: Principal | None = None) -> tuple[TestClient, Any, Any]:
    store, bus, runs, commands, backend = system(
        tmp_path, profiles=(InMemoryProfileStore(), "default")
    )
    app = create_app(backend, bus, commands, runs)
    if principal is not None:
        app.state.principal = principal
    return TestClient(app), store, runs


def configuration_events(store: Any) -> list[Any]:
    return [e for e in store.events if e.run_id == CONFIGURATION_STREAM_ID]


def test_change_creates_version_and_audit_event(tmp_path: Path) -> None:
    http, store, _ = client(tmp_path)
    with http:
        first = http.put(f"{API_PREFIX}/profiles/default", json=PROFILE)
        second = http.put(
            f"{API_PREFIX}/profiles/default", json={**PROFILE, "parameters": {"temperature": 0.2}}
        )
        assert first.status_code == 200 and second.status_code == 200
        assert second.json()["version"]["ref"]["version"] == 2
        assert second.json()["applies_to"] == "NEW_RUNS"
        versions = http.get(f"{API_PREFIX}/profiles/default/versions").json()
        listed = http.get(f"{API_PREFIX}/profiles").json()
        runs = http.get(f"{API_PREFIX}/runs").json()
    assert [v["ref"]["version"] for v in versions] == [1, 2]
    assert listed[0]["name"] == "default" and listed[0]["latest"]["ref"]["version"] == 2
    events = configuration_events(store)
    assert [e.type for e in events] == ["configuration.changed"] * 2
    assert events[1].payload["previous_version"] == 1
    assert events[1].payload["changed_by"] == "local"
    assert events[1].payload["changed_by_role"] == "ADMIN"
    assert "parameters" not in events[1].payload
    assert all(r["run_id"] != str(CONFIGURATION_STREAM_ID) for r in runs["runs"])


def test_identical_content_writes_no_event(tmp_path: Path) -> None:
    http, store, _ = client(tmp_path)
    with http:
        http.put(f"{API_PREFIX}/profiles/default", json=PROFILE)
        again = http.put(f"{API_PREFIX}/profiles/default", json=PROFILE).json()
    assert again["created"] is False and again["version"]["ref"]["version"] == 1
    assert len(configuration_events(store)) == 1


def test_secret_is_rejected(tmp_path: Path) -> None:
    http, store, _ = client(tmp_path)
    with http:
        r = http.put(
            f"{API_PREFIX}/profiles/default",
            json={**PROFILE, "parameters": {"auth": {"API-Key": "x"}}},
        )
    assert r.status_code == 422
    assert "x" not in r.json().get("detail", "").split()
    assert configuration_events(store) == []


def test_secret_keys_finds_nested_keys() -> None:
    assert secret_keys({"temperature": 1, "max_tokens": 5, "a": [{"password": 1}]}) == [
        "a[0].password"
    ]


def test_observer_may_not_configure(tmp_path: Path) -> None:
    http, store, _ = client(tmp_path, Principal(name="observer", role=HumanRole.OBSERVER))
    with http:
        r = http.put(f"{API_PREFIX}/profiles/default", json=PROFILE)
        assert http.get(f"{API_PREFIX}/profiles").status_code == 200
    assert r.status_code == 403
    assert configuration_events(store) == []


def test_running_run_keeps_its_version_new_run_gets_the_new_one(tmp_path: Path) -> None:
    http, store, runs = client(tmp_path)
    with http:
        http.put(f"{API_PREFIX}/profiles/default", json=PROFILE)
        old = UUID(
            http.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM}).json()["run_id"]
        )
        http.put(f"{API_PREFIX}/profiles/default", json={**PROFILE, "model_version": "v2"})
        new = UUID(
            http.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM}).json()["run_id"]
        )
        assert http.portal is not None
        http.portal.call(runs.wait, old)
        http.portal.call(runs.wait, new)
    created = {e.run_id: e.payload for e in store.events if e.type == "run.created"}
    assert created[old]["profile"]["version"] == 1
    assert created[new]["profile"]["version"] == 2


def test_first_start_stores_the_profile_from_the_environment(tmp_path: Path) -> None:
    store = InMemoryProfileStore()
    ref = server.startup_profile(store, environment("model-a"), NOW)
    assert (ref.name, ref.version) == (server.DEFAULT_PROFILE, 1)
    assert store.get(ref.name, 1).profile.model == "model-a"
    assert server.startup_profile(store, environment("model-a"), NOW) == ref


def test_restart_keeps_the_version_saved_through_the_api(tmp_path: Path) -> None:
    profiles = InMemoryProfileStore()
    first = server.startup_profile(profiles, environment("model-a"), NOW)
    store, bus, runs, commands, backend = system(
        tmp_path, profiles=(profiles, server.DEFAULT_PROFILE), profile=first
    )
    with TestClient(create_app(backend, bus, commands, runs)) as http:
        saved = http.put(f"{API_PREFIX}/profiles/default", json=PROFILE).json()
    assert saved["version"]["ref"]["version"] == 2

    # The restart: a new launcher on the same profile store, started with another environment.
    current = server.startup_profile(profiles, environment("model-b"), NOW)
    assert current == profiles.versions(server.DEFAULT_PROFILE)[-1].ref
    assert current.version == 2 and len(profiles.versions(server.DEFAULT_PROFILE)) == 2
    store, bus, runs, commands, backend = system(
        tmp_path, profiles=(profiles, server.DEFAULT_PROFILE), profile=current
    )
    with TestClient(create_app(backend, bus, commands, runs)) as http:
        run = UUID(
            http.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM}).json()["run_id"]
        )
        assert http.portal is not None
        http.portal.call(runs.wait, run)
    created = next(e.payload for e in store.events if e.type == "run.created")
    profile = created["profile"]
    assert isinstance(profile, dict) and profile["version"] == 2
    assert profiles.get(server.DEFAULT_PROFILE, 2).profile.model == "claude"


def test_without_store_the_endpoints_are_unavailable(tmp_path: Path) -> None:
    _, bus, runs, commands, backend = system(tmp_path)
    with TestClient(create_app(backend, bus, commands, runs)) as http:
        assert http.get(f"{API_PREFIX}/profiles").status_code == 503
    assert runs.current_profile() is None
    assert AgentProfile.model_validate(PROFILE).provider == "anthropic"
