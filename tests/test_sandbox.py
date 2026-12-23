"""Container sandbox for generated code (F-24.01).

The container tests run only when ``MATHLAB_TEST_SANDBOX_IMAGE`` names a local image with
Python, e.g. ``python:3.12-slim``.
"""

import os
import subprocess
import time
from pathlib import Path

import pytest

from mathlab.core.failures import FailureClass
from mathlab.engines.sandbox import (
    CPU_STAT_FILE,
    SandboxLimits,
    SandboxResult,
    SandboxUnavailableError,
    docker_command,
    parse_cpu_stat,
    run_sandboxed,
)

IMAGE = os.environ.get("MATHLAB_TEST_SANDBOX_IMAGE")
needs_image = pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_SANDBOX_IMAGE not set")


def python(code: str, workdir: Path, limits: SandboxLimits | None = None) -> SandboxResult:
    assert IMAGE is not None
    return run_sandboxed(IMAGE, ["python", "-c", code], workdir, limits)


def test_command_isolates_network_privileges_and_host_files(tmp_path: Path) -> None:
    argv = docker_command("img", ["python", "x.py"], tmp_path, SandboxLimits(), "n")
    joined = " ".join(argv)
    for flag in (
        "--network none",
        "--read-only",
        "--cap-drop ALL",
        "--security-opt no-new-privileges",
        "--user 65534:65534",
        "--pids-limit 64",
    ):
        assert flag in joined
    assert sum(a.startswith("type=bind") for a in argv) == 1
    assert not any(a in ("-e", "--env", "--env-file", "--privileged", "-v") for a in argv)


@pytest.mark.parametrize("user", ["0:0", "0:1000", "1000:0", "root", "1000"])
def test_root_or_non_numeric_user_is_rejected(user: str) -> None:
    with pytest.raises(ValueError):
        SandboxLimits(user=user)


def test_unprivileged_image_user_is_passed_through(tmp_path: Path) -> None:
    argv = docker_command("img", ["x"], tmp_path, SandboxLimits(user="1000:1000"), "n")
    assert "--user 1000:1000" in " ".join(argv)


def test_invalid_input_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        run_sandboxed("img", [], tmp_path)
    with pytest.raises(ValueError):
        run_sandboxed("img", ["true"], tmp_path / "missing")


@needs_image
def test_code_reaches_neither_network_nor_host_files(tmp_path: Path) -> None:
    (tmp_path / "input.txt").write_text("ok", encoding="utf-8")
    code = """
import os, socket
print(open('/work/input.txt').read())
open('/work/out.txt', 'w').write('written')
try:
    socket.create_connection(('1.1.1.1', 53), timeout=2)
    print('NETWORK')
except OSError:
    print('no network')
try:
    open('/etc/probe', 'w')
    print('ROOTFS')
except OSError:
    print('read-only')
print('secret' if 'MATHLAB_SECRET_PROBE' in os.environ else 'no secret')
"""
    os.environ["MATHLAB_SECRET_PROBE"] = "x"
    try:
        r = python(code, tmp_path)
    finally:
        del os.environ["MATHLAB_SECRET_PROBE"]
    assert r.exit_code == 0 and r.failure_class is None, r.stderr
    assert r.stdout.split() == ["ok", "no", "network", "read-only", "no", "secret"]
    assert (tmp_path / "out.txt").read_text(encoding="utf-8") == "written"


def test_cpu_measurement_wraps_the_command_in_a_shell(tmp_path: Path) -> None:
    plain = docker_command("img", ["lean", "a.lean"], tmp_path, SandboxLimits(), "n")
    assert plain[plain.index("--entrypoint") + 1 :] == ["lean", "img", "a.lean"]
    argv = docker_command("img", ["lean", "a.lean"], tmp_path, SandboxLimits(), "n", True)
    entry = argv.index("--entrypoint")
    assert argv[entry + 1 : entry + 4] == ["/bin/sh", "img", "-c"]
    assert "/sys/fs/cgroup/cpu.stat" in argv[entry + 4] and CPU_STAT_FILE in argv[entry + 4]
    assert argv[entry + 5 :] == ["sh", "lean", "a.lean"]


def test_cpu_stat_is_parsed_in_seconds() -> None:
    assert parse_cpu_stat("usage_usec 2500000\nuser_usec 2000000\nsystem_usec 500000\n") == 2.5
    assert parse_cpu_stat("user_usec 1\n") is None
    assert parse_cpu_stat("") is None


@needs_image
def test_cpu_time_is_measured_from_the_cgroup(tmp_path: Path) -> None:
    r = run_sandboxed(IMAGE or "", ["python", "-c", "sum(range(10**7))"], tmp_path, None, True)
    assert r.exit_code == 0 and r.cpu_seconds is not None and r.cpu_seconds > 0
    assert not (tmp_path / CPU_STAT_FILE).exists()
    assert python("pass", tmp_path).cpu_seconds is None
    timeout = SandboxLimits(timeout_seconds=3)
    r = run_sandboxed(IMAGE or "", ["python", "-c", "while True: pass"], tmp_path, timeout, True)
    assert r.timed_out and r.cpu_seconds is None


@needs_image
def test_endless_loop_is_killed_and_classified(tmp_path: Path) -> None:
    start = time.monotonic()
    r = python("while True: pass", tmp_path, SandboxLimits(timeout_seconds=5))
    assert r.timed_out and r.exit_code is None
    assert r.failure_class is FailureClass.RESOURCE_EXHAUSTION
    assert time.monotonic() - start < 30


@needs_image
def test_memory_limit_and_failures_are_classified(tmp_path: Path) -> None:
    limits = SandboxLimits(memory_bytes=64 * 1024**2)
    r = python("x = bytearray(512 * 1024**2)", tmp_path, limits)
    assert r.failure_class is FailureClass.RESOURCE_EXHAUSTION
    r = python("raise SystemExit(3)", tmp_path)
    assert (r.exit_code, r.failure_class) == (3, FailureClass.UNCLASSIFIED)


@pytest.mark.skipif(os.name != "posix", reason="file modes are POSIX-specific")
def test_workdir_is_opened_for_the_container_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import subprocess

    work = tmp_path / "work"
    work.mkdir(mode=0o700)
    modes: list[int] = []

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        modes.append(work.stat().st_mode & 0o777)
        return subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")

    monkeypatch.setattr("mathlab.engines.sandbox.subprocess.run", fake_run)
    run_sandboxed("image", ["true"], work)
    assert modes == [0o777]


DOCKER_29_DAEMON_DOWN = (
    "failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine; "
    "check if the path is correct and if the daemon is running: open //./pipe/"
    "dockerDesktopLinuxEngine: The system cannot find the file specified."
)


def fake_docker(monkeypatch: pytest.MonkeyPatch, code: int, stderr: str) -> None:
    monkeypatch.delenv("MATHLAB_SANDBOX_URL", raising=False)

    def run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args=[], returncode=code, stdout="out", stderr=stderr)

    monkeypatch.setattr("mathlab.engines.sandbox.subprocess.run", run)


@pytest.mark.parametrize(
    ("code", "stderr"),
    [
        (125, "Unable to find image 'x:latest' locally\ndocker: pull access denied"),
        (125, ""),
        (1, "error during connect: Get http://127.0.0.1:1/_ping: connection refused"),
        (1, "  Cannot connect to the Docker daemon at unix:///var/run/docker.sock."),
        (1, DOCKER_29_DAEMON_DOWN),
    ],
)
def test_docker_failing_to_start_is_unavailable_not_a_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int, stderr: str
) -> None:
    fake_docker(monkeypatch, code, stderr)
    with pytest.raises(SandboxUnavailableError, match="docker could not run img"):
        run_sandboxed("img", ["true"], tmp_path)


@pytest.mark.parametrize(
    ("code", "stderr"),
    [
        (1, "error: unknown identifier 'foo'"),
        (1, "lean: error during connect"),
        (1, "lean: failed to connect to the docker API"),
        (2, "error during connect: only the exit code 1 counts as a docker client"),
        (3, ""),
        (137, ""),
    ],
)
def test_failing_command_stays_a_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int, stderr: str
) -> None:
    fake_docker(monkeypatch, code, stderr)
    result = run_sandboxed("img", ["true"], tmp_path)
    assert (result.exit_code, result.stderr) == (code, stderr)
