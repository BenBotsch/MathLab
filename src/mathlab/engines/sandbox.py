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
"""

import os
import subprocess
from collections.abc import Sequence
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.failures import FailureClass

WORKDIR = "/work"
CPU_STAT_FILE = ".mathlab-cpu.stat"
_CPU_WRAPPER = (
    f'"$@"; s=$?; cat /sys/fs/cgroup/cpu.stat > {WORKDIR}/{CPU_STAT_FILE} 2>/dev/null; exit $s'
)
_OOM_EXIT = 137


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


def docker_command(
    image: str,
    command: Sequence[str],
    workdir: Path,
    limits: SandboxLimits,
    name: str,
    measure_cpu: bool = False,
) -> list[str]:
    """The ``docker run`` invocation; exposed so the isolation flags can be inspected."""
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
        f"type=bind,source={workdir.resolve()},target={WORKDIR}",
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
    """
    if not command:
        raise ValueError("empty command")
    if not workdir.is_dir():
        raise ValueError(f"{workdir} is not a directory")
    if os.name == "posix":
        # The container runs under its own uid (``--user``), which differs from the host uid.
        # ``tempfile.TemporaryDirectory`` creates the directory with mode 0700, so the container
        # could neither read the source nor write its outputs. The host keeps ownership and can
        # still delete everything the container creates in the directory.
        workdir.chmod(0o777)
    limits = limits or SandboxLimits()
    name = f"mathlab-sandbox-{uuid4().hex}"
    argv = docker_command(image, command, workdir, limits, name, measure_cpu)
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
    "WORKDIR",
    "SandboxLimits",
    "SandboxResult",
    "docker_command",
    "parse_cpu_stat",
    "run_sandboxed",
]
