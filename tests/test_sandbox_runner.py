"""Sandbox runner for the Compose backend, which has no Docker of its own (F-14.23, ADR-0016).

The volume mount test runs only when ``MATHLAB_TEST_SANDBOX_IMAGE`` names a local image with
Python, e.g. ``python:3.12-slim``.
"""

import asyncio
import os
import socket
import subprocess
import threading
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
import uvicorn
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

from mathlab.core.contracts import (
    EngineUnavailableError,
    RequestContext,
    SymbolicRequest,
    VerifyRequest,
)
from mathlab.core.target import ConfirmedStatement, statement_hash
from mathlab.engines.lean_check import TOOLCHAIN, LeanChecker
from mathlab.engines.sandbox import (
    EXCHANGE_DIR_ENV,
    RUNNER_URL_ENV,
    SandboxLimits,
    SandboxResult,
    SandboxUnavailableError,
    docker_command,
    run_local,
    run_sandboxed,
)
from mathlab.engines.sandbox_runner import RunnerPolicy, create_app
from mathlab.engines.sympy_engine import SymPyEngine
from mathlab.retrieval_benchmark import export_theorems

IMAGE = os.environ.get("MATHLAB_TEST_SANDBOX_IMAGE")
needs_image = pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_SANDBOX_IMAGE not set")
ROOT = Path(__file__).resolve().parents[1]
WORKDIR_NAME = "a" * 32


def result(exit_code: int = 0, stdout: str = "") -> SandboxResult:
    return SandboxResult(
        exit_code=exit_code, stdout=stdout, stderr="", timed_out=False, failure_class=None
    )


def policy(exchange: Path, **changes: Any) -> RunnerPolicy:
    return RunnerPolicy(
        images=frozenset({"allowed:latest"}),
        volume="project_work",
        exchange_dir=exchange,
        **changes,
    )


class FakeRun:
    """Stands for ``run_local``; reads ``in.txt`` and leaves files like a container would."""

    def __init__(self, error: Exception | None = None, link_to: Path | None = None) -> None:
        self.calls: list[tuple[str, tuple[str, ...], Path, SandboxLimits, bool, str]] = []
        self.seen = ""
        self.error = error
        self.link_to = link_to

    def __call__(
        self,
        image: str,
        command: Sequence[str],
        workdir: Path,
        limits: SandboxLimits,
        measure_cpu: bool,
        mount: str,
    ) -> SandboxResult:
        self.calls.append((image, tuple(command), workdir, limits, measure_cpu, mount))
        if self.error:
            raise self.error
        source = workdir / "in.txt"
        if source.exists():
            self.seen = source.read_text(encoding="utf-8")
            (workdir / "out.txt").write_text("done", encoding="utf-8")
            (workdir / "nested").mkdir()
            (workdir / "nested" / "deep.txt").write_text("x", encoding="utf-8")
        if self.link_to:
            (workdir / "link.txt").symlink_to(self.link_to)
        return result(stdout="ran")


def body(**changes: Any) -> dict[str, Any]:
    return {
        "image": "allowed:latest",
        "command": ["true"],
        "workdir": WORKDIR_NAME,
        "limits": SandboxLimits().model_dump(),
        **changes,
    }


def client(exchange: Path, run: FakeRun, **options: Any) -> TestClient:
    options.setdefault("has_image", lambda image: True)
    options.setdefault("daemon", lambda: True)
    return TestClient(create_app(policy(exchange), run=run, **options))


def symlinks_work(directory: Path) -> bool:
    try:
        (directory / "probe").symlink_to(directory)
    except OSError:  # Windows without the privilege to create links
        return False
    (directory / "probe").unlink()
    return True


def test_configuration_requires_images_and_volume() -> None:
    with pytest.raises(ValueError, match="MATHLAB_RUNNER_IMAGES"):
        RunnerPolicy.from_env({"MATHLAB_RUNNER_VOLUME": "v1"})
    with pytest.raises(ValueError, match="MATHLAB_RUNNER_VOLUME"):
        RunnerPolicy.from_env({"MATHLAB_RUNNER_IMAGES": "a:latest"})
    read = RunnerPolicy.from_env(
        {"MATHLAB_RUNNER_IMAGES": "a:latest, b:latest,", "MATHLAB_RUNNER_VOLUME": "v1"}
    )
    assert read.images == {"a:latest", "b:latest"}
    assert read.exchange_dir == Path("/sandbox")


@pytest.mark.parametrize("volume", ["", "/var/run", "v,target=/x", "a b"])
def test_volume_name_cannot_extend_the_mount_option(tmp_path: Path, volume: str) -> None:
    with pytest.raises(ValueError):
        RunnerPolicy(images=frozenset({"a"}), volume=volume, exchange_dir=tmp_path)


def test_allowed_request_mounts_only_its_own_directory_of_the_volume(tmp_path: Path) -> None:
    (tmp_path / WORKDIR_NAME).mkdir()
    run = FakeRun()
    response = client(tmp_path, run).post("/run", json=body(measure_cpu=True))
    assert response.status_code == 200
    assert response.json()["stdout"] == "ran"
    [(image, command, workdir, _, measure_cpu, mount)] = run.calls
    assert (image, command, measure_cpu) == ("allowed:latest", ("true",), True)
    assert workdir == tmp_path / WORKDIR_NAME
    assert mount == f"type=volume,source=project_work,target=/work,volume-subpath={WORKDIR_NAME}"
    argv = docker_command(image, command, workdir, SandboxLimits(), "n", mount=mount)
    assert argv[argv.index("--mount") + 1] == mount
    assert not any(a.startswith("type=bind") for a in argv)
    assert argv[argv.index("--network") + 1] == "none"


@pytest.mark.parametrize(
    ("change", "status", "reason"),
    [
        ({"image": "alpine:3.20"}, 403, "is not allowed"),
        ({"limits": {"memory_bytes": 64 * 1024**3}}, 403, "memory limit"),
        ({"limits": {"cpus": 64}}, 403, "cpu limit"),
        ({"limits": {"pids": 100_000}}, 403, "process limit"),
        ({"workdir": "b" * 32}, 403, "not a directory of the exchange volume"),
        ({"workdir": "../../var/run"}, 422, "string_pattern_mismatch"),
        ({"mount": "type=bind,source=/,target=/host"}, 422, "extra_forbidden"),
        ({"privileged": True}, 422, "extra_forbidden"),
        ({"limits": {"user": "0:0"}}, 422, "string_pattern_mismatch"),
        ({"command": []}, 422, "too_short"),
    ],
)
def test_runner_refuses_whatever_would_leave_the_sandbox(
    tmp_path: Path, change: dict[str, Any], status: int, reason: str
) -> None:
    (tmp_path / WORKDIR_NAME).mkdir()
    run = FakeRun()
    response = client(tmp_path, run).post("/run", json=body(**change))
    assert response.status_code == status
    assert reason in response.text
    assert run.calls == []


def test_linked_workdir_is_refused(tmp_path: Path) -> None:
    if not symlinks_work(tmp_path):
        pytest.skip("symlinks not permitted")
    (tmp_path / WORKDIR_NAME).symlink_to(tmp_path, target_is_directory=True)
    run = FakeRun()
    assert client(tmp_path, run).post("/run", json=body()).status_code == 403
    assert run.calls == []


def test_time_limit_is_capped(tmp_path: Path) -> None:
    (tmp_path / WORKDIR_NAME).mkdir()
    run = FakeRun()
    client(tmp_path, run).post("/run", json=body(limits={"timeout_seconds": 10**9}))
    assert run.calls[0][3].timeout_seconds == 3 * 3600


def test_missing_image_is_unavailable_and_never_pulled(tmp_path: Path) -> None:
    (tmp_path / WORKDIR_NAME).mkdir()
    run = FakeRun()
    response = client(tmp_path, run, has_image=lambda image: False).post("/run", json=body())
    assert response.status_code == 503
    assert run.calls == []


def test_missing_docker_client_is_unavailable(tmp_path: Path) -> None:
    (tmp_path / WORKDIR_NAME).mkdir()
    run = FakeRun(error=FileNotFoundError("docker"))
    assert client(tmp_path, run).post("/run", json=body()).status_code == 503


@pytest.mark.parametrize(("reachable", "status"), [(True, 200), (False, 503)])
def test_health_reports_the_docker_daemon(tmp_path: Path, reachable: bool, status: int) -> None:
    app = client(tmp_path, FakeRun(), daemon=lambda: reachable)
    assert app.get("/health").status_code == status


@contextmanager
def serving(app: FastAPI) -> Iterator[str]:
    """The runner on a free loopback port, as the backend reaches it."""
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "server did not start"
        time.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    finally:
        server.should_exit = True
        thread.join(10)


def closed_port_url() -> str:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{probe.getsockname()[1]}"


def remote(monkeypatch: pytest.MonkeyPatch, url: str, exchange: Path) -> None:
    monkeypatch.setenv(RUNNER_URL_ENV, url)
    monkeypatch.setenv(EXCHANGE_DIR_ENV, str(exchange))


def test_run_goes_through_the_runner_and_the_shared_volume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    exchange, work = tmp_path / "exchange", tmp_path / "work"
    exchange.mkdir()
    work.mkdir()
    (work / "in.txt").write_text("source", encoding="utf-8")
    run = FakeRun()
    app = create_app(policy(exchange), run=run, has_image=lambda image: True, daemon=lambda: True)
    monkeypatch.setenv("HTTP_PROXY", closed_port_url())  # the runner is never behind a proxy
    with serving(app) as url:
        remote(monkeypatch, url, exchange)
        done = run_sandboxed("allowed:latest", ["true"], work)
    assert done.stdout == "ran"
    assert run.seen == "source"
    assert (work / "out.txt").read_text(encoding="utf-8") == "done"
    assert not (work / "nested").exists()
    assert list(exchange.iterdir()) == []


def test_links_left_in_the_sandbox_are_not_followed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not symlinks_work(tmp_path):
        pytest.skip("symlinks not permitted")
    exchange, work = tmp_path / "exchange", tmp_path / "work"
    exchange.mkdir()
    work.mkdir()
    (tmp_path / "private.txt").write_text("not for the sandbox", encoding="utf-8")
    run = FakeRun(link_to=tmp_path / "private.txt")
    app = create_app(policy(exchange), run=run, has_image=lambda image: True, daemon=lambda: True)
    with serving(app) as url:
        remote(monkeypatch, url, exchange)
        run_sandboxed("allowed:latest", ["true"], work)
    assert not (work / "link.txt").exists()
    assert (tmp_path / "private.txt").exists()


def test_refusal_and_unreachable_runner_count_as_no_docker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    exchange, work = tmp_path / "exchange", tmp_path / "work"
    exchange.mkdir()
    work.mkdir()
    app = create_app(policy(exchange), run=FakeRun(), daemon=lambda: True)
    with serving(app) as url:
        remote(monkeypatch, url, exchange)
        with pytest.raises(SandboxUnavailableError, match="answered 403"):
            run_sandboxed("other:latest", ["true"], work)
    remote(monkeypatch, closed_port_url(), exchange)
    with pytest.raises(FileNotFoundError, match="not usable"):
        run_sandboxed("allowed:latest", ["true"], work)
    assert list(exchange.iterdir()) == []


def test_unusable_exchange_directory_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "file").write_text("", encoding="utf-8")
    work = tmp_path / "work"
    work.mkdir()
    remote(monkeypatch, closed_port_url(), tmp_path / "file")
    with pytest.raises(SandboxUnavailableError, match="exchange directory"):
        run_sandboxed("allowed:latest", ["true"], work)


def verify_with_lean() -> None:
    statement = "theorem t (n : Nat) : n + 0 = n"
    target = ConfirmedStatement(
        id=uuid4(),
        version=1,
        created_at=datetime(2026, 12, 21, tzinfo=UTC),
        problem_id=uuid4(),
        formal_statement_id=uuid4(),
        lean_code=statement,
        imports=("Mathlib",),
        toolchain=TOOLCHAIN,
        statement_hash=statement_hash(statement, ("Mathlib",), TOOLCHAIN),
    )
    request = VerifyRequest(
        statement_id=target.id,
        statement_hash=target.statement_hash,
        lean_code=statement,
        proof_code="by simp",
    )
    context = RequestContext(trace_id=uuid4(), idempotency_key="k", timeout_seconds=60)
    checker = LeanChecker("mathlab-lean:latest", targets={target.id: target}.get)
    asyncio.run(checker.verify(request, context))


def test_lean_check_without_runner_stays_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    remote(monkeypatch, closed_port_url(), tmp_path)
    with pytest.raises(EngineUnavailableError, match="sandbox unavailable"):
        verify_with_lean()


@pytest.mark.parametrize(
    ("code", "stderr"),
    [
        (125, "docker: Error response from daemon: pull access denied for mathlab-lean"),
        (1, "error during connect: Get http://127.0.0.1:1/_ping: connection refused"),
        (1, "Cannot connect to the Docker daemon at unix:///var/run/docker.sock."),
        (1, "failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine"),
    ],
)
def test_lean_check_without_image_or_daemon_stays_open(
    monkeypatch: pytest.MonkeyPatch, code: int, stderr: str
) -> None:
    monkeypatch.delenv(RUNNER_URL_ENV, raising=False)

    def docker(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args=[], returncode=code, stdout="", stderr=stderr)

    monkeypatch.setattr("mathlab.engines.sandbox.subprocess.run", docker)
    with pytest.raises(EngineUnavailableError, match="sandbox unavailable: docker could not run"):
        verify_with_lean()


def test_other_callers_of_the_sandbox_stay_open_without_docker_image(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(RUNNER_URL_ENV, raising=False)

    def docker(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args=[], returncode=125, stdout="", stderr="no image")

    monkeypatch.setattr("mathlab.engines.sandbox.subprocess.run", docker)
    context = RequestContext(trace_id=uuid4(), idempotency_key="k", timeout_seconds=60)
    request = SymbolicRequest(operation="simplify", expression="x + 0")
    with pytest.raises(EngineUnavailableError, match="sandbox unavailable: docker could not run"):
        asyncio.run(SymPyEngine("missing:latest").compute(request, context))
    with pytest.raises(SandboxUnavailableError, match="docker could not run"):
        export_theorems("missing:latest")


def compose_services() -> dict[str, Any]:
    loaded = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    services: dict[str, Any] = loaded["services"]
    assert loaded["networks"]["sandbox"] == {"internal": True}
    return services


def test_only_the_runner_holds_the_docker_socket() -> None:
    services = compose_services()
    holders = [
        name
        for name, service in services.items()
        if any("docker.sock" in volume for volume in service.get("volumes", []))
    ]
    assert holders == ["runner"]
    assert not any(service.get("privileged") for service in services.values())


def test_runner_is_reachable_from_the_backend_alone() -> None:
    services = compose_services()
    runner = services["runner"]
    assert "ports" not in runner
    assert runner["networks"] == ["sandbox"]
    assert [n for n, s in services.items() if "sandbox" in s.get("networks", [])] == [
        "backend",
        "runner",
    ]
    assert runner["read_only"] is True
    assert runner["cap_drop"] == ["ALL"]


def test_backend_and_runner_share_the_volume_and_the_engine_images() -> None:
    services = compose_services()
    backend, runner = services["backend"], services["runner"]
    assert "sandbox-work:/sandbox" in backend["volumes"]
    assert "sandbox-work:/sandbox" in runner["volumes"]
    assert backend["environment"]["MATHLAB_SANDBOX_URL"] == "http://runner:8001"
    environment = runner["environment"]
    assert environment["MATHLAB_RUNNER_VOLUME"] == "${COMPOSE_PROJECT_NAME}_sandbox-work"
    engines = {s["image"] for s in services.values() if "engines" in s.get("profiles", [])}
    assert set(environment["MATHLAB_RUNNER_IMAGES"].split(",")) == engines


@needs_image
def test_container_sees_only_its_subpath_of_the_volume(tmp_path: Path) -> None:
    assert IMAGE is not None
    volume = f"mathlab-test-{uuid4().hex}"
    fill = (
        "import os; os.mkdir('/v/{own}'); os.mkdir('/v/{other}');"
        "open('/v/{own}/in.txt', 'w').write('mine'); open('/v/{other}/secret', 'w').write('x')"
    ).format(own=WORKDIR_NAME, other="b" * 32)
    try:
        subprocess.run(["docker", "volume", "create", volume], capture_output=True, check=True)
        setup = ["docker", "run", "--rm", "--network", "none", "-v", f"{volume}:/v", IMAGE]
        subprocess.run([*setup, "python", "-c", fill], capture_output=True, check=True)
        mount = RunnerPolicy(images=frozenset({IMAGE}), volume=volume, exchange_dir=tmp_path).mount(
            WORKDIR_NAME
        )
        code = "import os; print(open('in.txt').read(), os.listdir('/work'))"
        done = run_local(IMAGE, ["python", "-c", code], tmp_path, SandboxLimits(), mount=mount)
    finally:
        subprocess.run(["docker", "volume", "rm", "-f", volume], capture_output=True, check=False)
    assert done.exit_code == 0, done.stderr
    assert done.stdout.strip() == "mine ['in.txt']"
