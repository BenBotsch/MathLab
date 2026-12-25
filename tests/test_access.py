"""Roles and rights of people (F-24.03).

Every command and every run start passes the rights check, also for the single-user profile.
"""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mathlab import access
from mathlab.access import (
    COMMAND_RIGHTS,
    LOCAL_PROFILE,
    ROLE_RIGHTS,
    AccessDeniedError,
    HumanRole,
    Principal,
    Right,
    authorize,
    authorize_command,
)
from mathlab.api import API_PREFIX, create_app
from mathlab.api import control as control_module
from mathlab.api.control import COMMAND_TYPES, CommandService
from test_api_control import FakeController, MemoryStore, body, post
from test_api_runs import ODD_SUM, system
from test_tactic_generator import NOW

OBSERVER = Principal(name="guest", role=HumanRole.OBSERVER)


def client_for(
    controller: FakeController, principal: Principal = LOCAL_PROFILE
) -> tuple[TestClient, MemoryStore]:
    store = MemoryStore()
    service = CommandService(store, {controller.run.id: controller}, clock=lambda: NOW)
    app = create_app(command_service=service, principal=principal)
    return TestClient(app, raise_server_exceptions=False), store


def test_every_command_type_needs_a_right() -> None:
    assert set(COMMAND_RIGHTS) == COMMAND_TYPES
    with pytest.raises(AccessDeniedError):
        authorize_command(LOCAL_PROFILE, "run.delete")


def test_single_user_commands_pass_the_rights_check(monkeypatch: pytest.MonkeyPatch) -> None:
    checked: list[tuple[str, str]] = []

    def recording(principal: Principal, command_type: str) -> None:
        checked.append((principal.name, command_type))
        authorize_command(principal, command_type)

    monkeypatch.setattr(control_module, "authorize_command", recording)
    controller = FakeController()
    run_id = controller.run.id
    client, store = client_for(controller)
    for n, (type_, params) in enumerate(
        [("run.pause", {}), ("run.resume", {}), ("run.stop", {"confirm": True})]
    ):
        version = store.audits()[-1].sequence if store.audits() else 0
        r = post(
            client,
            run_id,
            body(
                run_id,
                type_,
                command_id=f"c{n}",
                parameters=params,
                expected_state_version=version,
            ),
        )
        assert r.status_code == 200, r.json()
    assert checked == [("local", "run.pause"), ("local", "run.resume"), ("local", "run.stop")]


@pytest.mark.parametrize(
    ("type_", "params"),
    [("run.pause", {}), ("run.stop", {"confirm": True})],
)
def test_a_command_without_the_right_is_forbidden_and_audited(
    type_: str, params: dict[str, Any]
) -> None:
    controller = FakeController()
    run_id = controller.run.id
    client, store = client_for(controller, OBSERVER)
    r = post(client, run_id, body(run_id, type_, parameters=params))
    assert r.status_code == 403 and r.json()["error"] == "FORBIDDEN"
    assert controller.calls == []
    [audit] = store.audits()
    assert audit.type == "command.rejected" and audit.payload["error"] == "FORBIDDEN"


def test_starting_runs_needs_the_start_right(tmp_path: Path) -> None:
    _, bus, runs, commands, backend = system(tmp_path)
    app = create_app(backend, bus, commands, runs, principal=OBSERVER)
    with TestClient(app) as client:
        r = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM})
        assert r.status_code == 403 and r.json()["error"] == "FORBIDDEN"
        r = client.post(f"{API_PREFIX}/golden-suite/runs", json={"task_ids": [ODD_SUM]})
        assert r.status_code == 403
    assert runs.controllers == {}


@pytest.mark.parametrize(
    ("role", "allowed"),
    [
        (HumanRole.ADMIN, set(Right)),
        (
            HumanRole.RESEARCHER,
            {
                Right.RUN_START,
                Right.RUN_CONTROL,
                Right.RUN_STOP,
                Right.BUDGET_CHANGE,
                Right.STATEMENT_CONFIRM,
            },
        ),
        (HumanRole.OBSERVER, set()),
    ],
)
def test_role_rights(
    role: HumanRole, allowed: set[Right], caplog: pytest.LogCaptureFixture
) -> None:
    assert ROLE_RIGHTS[role] == allowed
    principal = Principal(name="p", role=role)
    for right in Right:
        if right in allowed:
            authorize(principal, right)
        else:
            with pytest.raises(AccessDeniedError):
                authorize(principal, right)
    denied = [r for r in caplog.records if r.name == access.__name__]
    assert len(denied) == len(Right) - len(allowed)


def test_forbidden_command_is_audited_with_sender_and_without_secrets() -> None:
    controller = FakeController()
    run_id = controller.run.id
    client, store = client_for(controller, OBSERVER)
    params = {"reason": "look", "api_key": "sk-1", "nested": {"access_token": "t"}, "max_tokens": 5}
    response = post(client, run_id, body(run_id, parameters=params))
    assert response.status_code == 403
    (event,) = store.audits()
    assert event.type == "command.rejected"
    payload = event.payload
    assert payload["sender"] == "guest"
    assert payload["sender_role"] == "OBSERVER"
    assert payload["error"] == "FORBIDDEN"
    command = payload["command"]
    assert isinstance(command, dict)
    assert command["command_type"] == "run.pause"
    assert command["parameters"] == {
        "reason": "look",
        "api_key": "[REDACTED]",
        "nested": {"access_token": "[REDACTED]"},
        "max_tokens": 5,
    }
    assert event.timestamp is not None
    assert "sk-1" not in event.model_dump_json()


def test_accepted_command_records_the_checked_sender() -> None:
    controller = FakeController()
    client, store = client_for(controller)
    assert post(client, controller.run.id, body(controller.run.id)).status_code == 200
    (event,) = store.audits()
    assert event.payload["sender"] == LOCAL_PROFILE.name
    assert event.payload["sender_role"] == LOCAL_PROFILE.role.value
