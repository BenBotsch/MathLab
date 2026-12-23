"""Container sandbox for generated code (ARCH §21, §6.4; UI §18.3; F-24.01).

``run_sandboxed`` runs one command in a fresh Docker container and returns a ``SandboxResult``.
The container gets

* no network (``--network none``),
* limits for memory, CPU, processes and wall-clock time,
* a read-only root file system, no capabilities, ``no-new-privileges`` and an unprivileged
  user,
* exactly one host directory, the working directory, mounted at ``/work``; nothing else of the
  host file system,
* no environment of the host process: ``docker run`` passes no variables unless asked, so no
  secret reaches the code.

With ``measure_cpu`` the command runs under ``/bin/sh``, which copies the container's cgroup
``cpu.stat`` into the working directory after the command ends; ``SandboxResult.cpu_seconds``
is parsed from it (F-09.08). A run that times out or an image without the file yields ``None``.

A run that exceeds its time limit is killed and classified as ``RESOURCE_EXHAUSTION`` (ARCH
§9.3), as is a run the kernel kills for exceeding the memory limit (exit code 137).

With ``MATHLAB_SANDBOX_URL`` the process has no Docker of its own, as in the ``backend`` service
of Compose: ``run_sandboxed`` copies the working directory into the volume it shares with the
sandbox runner (``MATHLAB_SANDBOX_DIR``), lets the runner start the container there and copies
the regular files back (``mathlab.engines.sandbox_runner``, ADR-0016; F-14.23).
"""

import http.client
import os
import shutil
import subprocess
import urllib.error
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.failures import FailureClass
from mathlab.core.settings import (
    DEFAULT_EXCHANGE_DIR,
    SANDBOX_DIR_ENV,
    SANDBOX_URL_ENV,
    sandbox_remote,
)

WORKDIR = "/work"
CPU_STAT_FILE = ".mathlab-cpu.stat"
_CPU_WRAPPER = (
    f'"$@"; s=$?; cat /sys/fs/cgroup/cpu.stat > {WORKDIR}/{CPU_STAT_FILE} 2>/dev/null; exit $s'
)
_OOM_EXIT = 137
_DOCKER_FAILED_EXIT = 125
"""``docker run`` itself failed: no such image, no pull allowed, container not creatable."""
_DAEMON_DOWN_MARKERS = (
    "error during connect",
    "cannot connect to the docker daemon",
    "failed to connect to the docker api",
)
"""Start of the message of a ``docker`` client that reaches no daemon; its exit code is 1."""
_MAX_DOCKER_ERROR = 500
RUNNER_URL_ENV = SANDBOX_URL_ENV
EXCHANGE_DIR_ENV = SANDBOX_DIR_ENV
RUNNER_PATH = "/run"
_HTTP_MARGIN_SECONDS = 120.0
"""Time the runner gets beyond the limit of the run to start and kill the container."""
_MAX_REFUSAL_TEXT = 500


class SandboxUnavailableError(FileNotFoundError):
    """No sandbox could be started: the runner is unreachable or refuses the run.

    A ``FileNotFoundError``, which every caller already treats as a missing ``docker``: the
    result stays open and no proof is rejected for it.
    """


class SandboxLimits(BaseModel):
    """Resource limits of one sandbox run."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    timeout_seconds: float = Field(default=30.0, gt=0)
    memory_bytes: int = Field(default=512 * 1024**2, ge=6 * 1024**2)
    cpus: float = Field(default=1.0, gt=0)
    pids: int = Field(default=64, ge=1)
    user: str = Field(default="65534:65534", pattern=r"^[1-9][0-9]*:[1-9][0-9]*$")
    """Numeric ``uid:gid``; never root. Images whose files only their own user may read
    (the Lean image, F-04.03) run as that unprivileged user."""


class SandboxResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    exit_code: int | None
    stdout: str
    stderr: str
    timed_out: bool
    failure_class: FailureClass | None
    """``None`` on success; ``UNCLASSIFIED`` for other non-zero exits."""
    cpu_seconds: float | None = None
    """CPU time of the container from its cgroup; ``None`` if not measured."""


class SandboxRequest(BaseModel):
    """One run as the sandbox runner receives it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    image: str = Field(min_length=1)
    command: tuple[str, ...] = Field(min_length=1)
    workdir: str = Field(pattern=r"^[0-9a-f]{32}$")
    """Name of a directory directly below the exchange directory, never a path."""
    limits: SandboxLimits
    measure_cpu: bool = False


def docker_command(
    image: str,
    command: Sequence[str],
    workdir: Path,
    limits: SandboxLimits,
    name: str,
    measure_cpu: bool = False,
    mount: str | None = None,
) -> list[str]:
    """The ``docker run`` invocation; exposed so the isolation flags can be inspected.

    ``mount`` replaces the bind mount of ``workdir``. The sandbox runner passes a volume
    subpath, because its own paths do not exist on the Docker host.
    """
    if measure_cpu:
        command = ["/bin/sh", "-c", _CPU_WRAPPER, "sh", *command]
    return [
        "docker",
        "run",
        "--rm",
        "--name",
        name,
        "--network",
        "none",
        "--memory",
        str(limits.memory_bytes),
        "--memory-swap",
        str(limits.memory_bytes),
        "--cpus",
        str(limits.cpus),
        "--pids-limit",
        str(limits.pids),
        "--read-only",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=16m",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--user",
        limits.user,
        "--mount",
        mount or f"type=bind,source={workdir.resolve()},target={WORKDIR}",
        "--workdir",
        WORKDIR,
        "--entrypoint",
        command[0],
        image,
        *command[1:],
    ]


def run_sandboxed(
    image: str,
    command: Sequence[str],
    workdir: Path,
    limits: SandboxLimits | None = None,
    measure_cpu: bool = False,
) -> SandboxResult:
    """Run ``command`` in ``image`` with ``workdir`` as the only writable host directory.

    Raises:
        ValueError: If ``command`` is empty or ``workdir`` is not a directory.
        FileNotFoundError: If there is no ``docker``. ``SandboxUnavailableError``, a subclass, if
            docker cannot start the container (no image, no daemon) or the sandbox runner cannot
            run it.
    """
    if not command:
        raise ValueError("empty command")
    if not workdir.is_dir():
        raise ValueError(f"{workdir} is not a directory")
    limits = limits or SandboxLimits()
    remote = sandbox_remote()
    if remote is not None:
        return _run_remote(
            remote.url, remote.exchange_dir, image, command, workdir, limits, measure_cpu
        )
    return run_local(image, command, workdir, limits, measure_cpu)


def run_local(
    image: str,
    command: Sequence[str],
    workdir: Path,
    limits: SandboxLimits,
    measure_cpu: bool = False,
    mount: str | None = None,
) -> SandboxResult:
    """Start the container with the ``docker`` of this machine; see ``run_sandboxed``."""
    if os.name == "posix":
        # The container runs under its own uid (``--user``), which differs from the host uid.
        # ``tempfile.TemporaryDirectory`` creates the directory with mode 0700, so the container
        # could neither read the source nor write its outputs. The host keeps ownership and can
        # still delete everything the container creates in the directory.
        workdir.chmod(0o777)
    name = f"mathlab-sandbox-{uuid4().hex}"
    argv = docker_command(image, command, workdir, limits, name, measure_cpu, mount)
    try:
        done = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=limits.timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as expired:
        subprocess.run(["docker", "kill", name], capture_output=True, check=False)
        return SandboxResult(
            exit_code=None,
            stdout=_text(expired.stdout),
            stderr=_text(expired.stderr),
            timed_out=True,
            failure_class=FailureClass.RESOURCE_EXHAUSTION,
        )
    if _docker_failed(done.returncode, done.stderr):
        raise SandboxUnavailableError(
            f"docker could not run {image}: {done.stderr.strip()[:_MAX_DOCKER_ERROR]}"
        )
    failure: FailureClass | None = None
    if done.returncode == _OOM_EXIT:
        failure = FailureClass.RESOURCE_EXHAUSTION
    elif done.returncode != 0:
        failure = FailureClass.UNCLASSIFIED
    return SandboxResult(
        exit_code=done.returncode,
        stdout=done.stdout,
        stderr=done.stderr,
        timed_out=False,
        failure_class=failure,
        cpu_seconds=_read_cpu_seconds(workdir) if measure_cpu else None,
    )


def _docker_failed(returncode: int, stderr: str) -> bool:
    """Whether the ``docker`` client, not the command in the container, ended with this result.

    Without this a missing image or a stopped daemon looks like a failed command, and a proof
    that nobody checked would be rejected. A command that prints such a message at the start
    of its error output is taken for a failed docker too, which leaves the result open at worst.
    """
    if returncode == _DOCKER_FAILED_EXIT:
        return True
    return returncode == 1 and stderr.lstrip().lower().startswith(_DAEMON_DOWN_MARKERS)


def _run_remote(
    url: str,
    exchange_dir: Path,
    image: str,
    command: Sequence[str],
    workdir: Path,
    limits: SandboxLimits,
    measure_cpu: bool,
) -> SandboxResult:
    """Hand the run to the sandbox runner; ``workdir`` travels through the shared volume."""
    name = uuid4().hex
    exchange = exchange_dir / name
    request = SandboxRequest(
        image=image,
        command=tuple(command),
        workdir=name,
        limits=limits,
        measure_cpu=measure_cpu,
    )
    try:
        try:
            shutil.copytree(workdir, exchange)
        except OSError as error:
            raise SandboxUnavailableError(f"exchange directory unusable: {error}") from error
        result = _post(url, request)
        _copy_back(exchange, workdir)
        return result
    finally:
        shutil.rmtree(exchange, ignore_errors=True)


def _post(url: str, request: SandboxRequest) -> SandboxResult:
    # The runner is a service of the same network, so no proxy of the environment applies.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        message = urllib.request.Request(
            url.rstrip("/") + RUNNER_PATH,
            data=request.model_dump_json().encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        timeout = request.limits.timeout_seconds + _HTTP_MARGIN_SECONDS
        with opener.open(message, timeout=timeout) as response:
            return SandboxResult.model_validate_json(response.read())
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")[:_MAX_REFUSAL_TEXT]
        raise SandboxUnavailableError(f"sandbox runner answered {error.code}: {detail}") from error
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise SandboxUnavailableError(f"sandbox runner not usable: {error}") from error


def _copy_back(exchange: Path, workdir: Path) -> None:
    """Copy the files the run left at the top level; callers read no others.

    The code in the sandbox is untrusted: a link it left behind is skipped, so this process
    never reads a file of its own through it.
    """
    for path in exchange.iterdir():
        if path.is_symlink() or not path.is_file():
            continue
        try:
            shutil.copyfile(path, workdir / path.name)
        except OSError:
            continue  # unreadable output is missing output, the caller reports that


def _read_cpu_seconds(workdir: Path) -> float | None:
    """Parse ``usage_usec`` from the copied cgroup v2 ``cpu.stat`` and remove the file."""
    path = workdir / CPU_STAT_FILE
    try:
        text = path.read_text(encoding="utf-8")
        path.unlink()
    except OSError:
        return None
    return parse_cpu_stat(text)


def parse_cpu_stat(text: str) -> float | None:
    """CPU seconds from a cgroup v2 ``cpu.stat``; ``None`` without a ``usage_usec`` line."""
    for line in text.splitlines():
        key, _, value = line.partition(" ")
        if key == "usage_usec" and value.strip().isdigit():
            return int(value) / 1_000_000
    return None


def _text(value: str | bytes | None) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value or ""


__all__ = [
    "CPU_STAT_FILE",
    "DEFAULT_EXCHANGE_DIR",
    "EXCHANGE_DIR_ENV",
    "RUNNER_PATH",
    "RUNNER_URL_ENV",
    "WORKDIR",
    "SandboxLimits",
    "SandboxRequest",
    "SandboxResult",
    "SandboxUnavailableError",
    "docker_command",
    "parse_cpu_stat",
    "run_local",
    "run_sandboxed",
]
