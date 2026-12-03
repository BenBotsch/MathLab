"""Server entry point (F-14.14).

The restart test needs PostgreSQL and runs when ``MATHLAB_TEST_DATABASE_URL`` is set.
"""

import asyncio
import os
import time
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from mathlab import server
from mathlab.api import API_PREFIX
from mathlab.engines.lean_check import TOOLCHAIN
from mathlab.model_adapter import FakeModelAdapter
from mathlab.server import DEFAULT_HOST, ServerConfig, build_app, main, parse_args
from mathlab.storage.events import PostgresEventStore
from test_api_runs import ODD_SUM, REPLIES
from test_golden_suite import SorryRejecting

URL = os.environ.get("MATHLAB_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")


def test_config_reads_the_environment() -> None:
    config = ServerConfig.from_env(
        {"MATHLAB_DATABASE_URL": "postgresql://db", "MATHLAB_DATA_DIR": "E:/data"}
    )
    assert config.database_url == "postgresql://db"
    assert config.artifacts_dir == Path("E:/data") / "artifacts"
    assert config.lean_image == "mathlab-lean:latest"
    assert config.cli_version is None and config.model is None

    custom = ServerConfig.from_env(
        {
            "MATHLAB_DATABASE_URL": "postgresql://db",
            "MATHLAB_LEAN_IMAGE": "lean:test",
            "MATHLAB_CLAUDE_CLI_VERSION": "2.1.322",
            "MATHLAB_MODEL": "claude-haiku-5-5",
        }
    )
    assert (custom.lean_image, custom.cli_version, custom.model) == (
        "lean:test",
        "2.1.322",
        "claude-haiku-5-5",
    )


@pytest.mark.parametrize("env", [{}, {"MATHLAB_DATABASE_URL": ""}])
def test_config_requires_a_database(env: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="MATHLAB_DATABASE_URL"):
        ServerConfig.from_env(env)


def test_binds_to_localhost_by_default() -> None:
    args = parse_args([])
    assert (args.host, args.port) == (DEFAULT_HOST, 8000) == ("127.0.0.1", 8000)
    assert parse_args(["--host", "0.0.0.0", "--port", "9000"]).port == 9000


def test_main_serves_the_configured_app(monkeypatch: pytest.MonkeyPatch) -> None:
    served: dict[str, Any] = {}
    monkeypatch.setattr(server, "build_app", lambda config: ("app", config))
    monkeypatch.setattr(
        "uvicorn.run", lambda app, host, port: served.update(app=app, host=host, port=port)
    )
    main(["--port", "8123"], {"MATHLAB_DATABASE_URL": "postgresql://db"})
    assert served["host"] == "127.0.0.1" and served["port"] == 8123
    assert served["app"][1].database_url == "postgresql://db"


def test_main_fails_without_a_database() -> None:
    with pytest.raises(ValueError, match="MATHLAB_DATABASE_URL"):
        main([], {})


def config(tmp_path: Path) -> ServerConfig:
    assert URL is not None
    return ServerConfig.from_env({"MATHLAB_DATABASE_URL": URL, "MATHLAB_DATA_DIR": str(tmp_path)})


def replaying(tmp_path: Path) -> Any:
    return build_app(
        config(tmp_path),
        checker=lambda targets: SorryRejecting(),
        model=lambda task: FakeModelAdapter(REPLIES[task.id]),
    )


@needs_db
def test_runs_survive_a_server_restart(tmp_path: Path) -> None:
    with TestClient(replaying(tmp_path)) as client:
        started = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM})
        assert started.status_code == 202, started.text
        run_id = started.json()["run_id"]
        deadline = time.monotonic() + 30
        while client.get(f"{API_PREFIX}/runs/{run_id}").json()["status"] != "COMPLETED":
            assert time.monotonic() < deadline, "run did not complete"
            time.sleep(0.1)
        before = client.get(f"{API_PREFIX}/runs/{run_id}").json()

    with TestClient(replaying(tmp_path)) as restarted:
        runs = restarted.get(f"{API_PREFIX}/runs")
        assert runs.status_code == 200
        assert run_id in {r["run_id"] for r in runs.json()["runs"]}
        after = restarted.get(f"{API_PREFIX}/runs/{run_id}").json()
    assert after == before


@needs_db
@pytest.mark.parametrize("extra", [{}, {"MATHLAB_CLAUDE_CLI_VERSION": "2.1.322"}])
def test_starting_a_run_without_a_model_is_refused_before_any_event(
    tmp_path: Path, extra: dict[str, str]
) -> None:
    assert URL is not None
    env = {"MATHLAB_DATABASE_URL": URL, "MATHLAB_DATA_DIR": str(tmp_path), **extra}
    app = build_app(ServerConfig.from_env(env))
    with TestClient(app, raise_server_exceptions=False) as client:
        count = len(client.get(f"{API_PREFIX}/runs").json()["runs"])
        refused = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM})
        assert refused.status_code == 503, refused.text
        assert "MATHLAB_CLAUDE_CLI_VERSION" in refused.json()["message"]
        assert len(client.get(f"{API_PREFIX}/runs").json()["runs"]) == count


class Hanging:
    """Model whose call never returns, so the run is still active when the server stops."""

    def __init__(self, task: Any) -> None:
        self._inner = FakeModelAdapter(REPLIES[task.id])

    @property
    def info(self) -> Any:
        return self._inner.info

    async def complete(self, request: Any, ctx: Any) -> Any:
        await asyncio.Event().wait()


@needs_db
def test_a_run_active_at_shutdown_is_closed_at_the_next_start(tmp_path: Path) -> None:
    app = build_app(
        config(tmp_path),
        checker=lambda targets: SorryRejecting(),
        model=Hanging,
    )
    with TestClient(app) as client:
        started = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM})
        run_id = started.json()["run_id"]
        deadline = time.monotonic() + 10
        while client.get(f"{API_PREFIX}/runs/{run_id}").json()["last_sequence"] < 2:
            assert time.monotonic() < deadline, "run did not start"
            time.sleep(0.05)
        assert client.get(f"{API_PREFIX}/runs/{run_id}").json()["status"] == "RUNNING"
    store = PostgresEventStore(config(tmp_path).database_url)
    before = store.read(UUID(run_id))
    assert before[-1].type != "run.completed"

    with TestClient(replaying(tmp_path)) as restarted:
        detail = restarted.get(f"{API_PREFIX}/runs/{run_id}").json()
        commanded = restarted.post(
            f"{API_PREFIX}/runs/{run_id}/commands",
            json={
                "command_id": str(uuid4()),
                "type": "run.pause",
                "run_id": run_id,
                "requested_by": "test",
                "expected_state_version": detail["state_version"],
            },
        )
    after = store.read(UUID(run_id))
    assert detail["status"] == "FAILED"
    assert after[: len(before)] == before
    assert [e.sequence for e in after] == list(range(1, len(after) + 1))
    closing = after[len(before)]
    assert closing.type == "run.completed"
    assert closing.payload == {"final_status": "FAILED", "stop_reason": "BACKEND_RESTART"}
    assert commanded.status_code == 409, commanded.text


def test_checker_versions_come_from_toolchain_and_lake_manifest(tmp_path: Path) -> None:
    assert server.checker_versions(tmp_path).library_versions == {}
    (tmp_path / "lean").mkdir()
    (tmp_path / "lean" / "lake-manifest.json").write_text(
        '{"packages": [{"name": "mathlib", "rev": "abc123"}]}', encoding="utf-8"
    )
    versions = server.checker_versions(tmp_path)
    assert versions.toolchain == TOOLCHAIN
    assert versions.library_versions == {"Mathlib": "abc123"}
