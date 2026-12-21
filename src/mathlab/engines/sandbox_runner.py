"""Sandbox runner, the only service of Compose with the Docker socket (ADR-0016; F-14.23).

Whoever may create containers through the Docker API controls the host, and a proxy that filters
API paths cannot tell a sandbox from a container that mounts the host. The ``backend`` service
therefore gets neither socket nor Docker client. It asks this service, which builds the
``docker run`` call itself (``mathlab.engines.sandbox``): a request chooses one of the configured
images, a command inside it, resource limits below the ceilings and a directory of the shared
volume. It cannot choose mounts, network, capabilities or environment.

``python -m mathlab.engines.sandbox_runner`` serves ``POST /run`` and ``GET /health``.
Configuration:

* ``MATHLAB_RUNNER_IMAGES`` (required): comma-separated images that may run.
* ``MATHLAB_RUNNER_VOLUME`` (required): name of the Docker volume shared with the backend.
* ``MATHLAB_SANDBOX_DIR``: where that volume is mounted here, default ``/sandbox``.

The service has no authentication: it belongs on an internal network that only the backend
shares, without a published port.
"""

import argparse
import logging
import os
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.tracing import JsonLogFormatter
from mathlab.engines.sandbox import (
    DEFAULT_EXCHANGE_DIR,
    EXCHANGE_DIR_ENV,
    RUNNER_PATH,
    WORKDIR,
    SandboxLimits,
    SandboxRequest,
    SandboxResult,
    run_local,
)
from mathlab.engines.verification_archive import docker_image_id

IMAGES_ENV = "MATHLAB_RUNNER_IMAGES"
VOLUME_ENV = "MATHLAB_RUNNER_VOLUME"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8001

log = logging.getLogger(__name__)

Run = Callable[[str, Sequence[str], Path, SandboxLimits, bool, str], SandboxResult]
"""``image, command, workdir, limits, measure_cpu, mount``, see ``sandbox.run_local``."""


class RunnerPolicy(BaseModel):
    """What a request may ask for."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    images: frozenset[str] = Field(min_length=1)
    volume: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]+$")
    exchange_dir: Path
    max_memory_bytes: int = 16 * 1024**3
    max_cpus: float = 8.0
    max_pids: int = 512
    max_timeout_seconds: float = 3 * 3600
    """The premise export is the longest run (``premise_index.EXPORT_LIMITS``)."""

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "RunnerPolicy":
        """Raises:
        ValueError: If the images or the volume are not set.
        """
        images = frozenset(i.strip() for i in env.get(IMAGES_ENV, "").split(",") if i.strip())
        if not images or not env.get(VOLUME_ENV):
            raise ValueError(f"{IMAGES_ENV} and {VOLUME_ENV} must be set")
        return cls(
            images=images,
            volume=env[VOLUME_ENV],
            exchange_dir=Path(env.get(EXCHANGE_DIR_ENV) or DEFAULT_EXCHANGE_DIR),
        )

    def refusals(self, request: SandboxRequest) -> list[str]:
        """Why ``request`` is not allowed; empty if it is."""
        limits = request.limits
        reasons = []
        if request.image not in self.images:
            reasons.append(f"image {request.image!r} is not allowed")
        if limits.memory_bytes > self.max_memory_bytes:
            reasons.append("memory limit above the ceiling")
        if limits.cpus > self.max_cpus:
            reasons.append("cpu limit above the ceiling")
        if limits.pids > self.max_pids:
            reasons.append("process limit above the ceiling")
        return reasons

    def mount(self, workdir: str) -> str:
        """Mount of one directory of the volume; the rest of it stays invisible."""
        return f"type=volume,source={self.volume},target={WORKDIR},volume-subpath={workdir}"


def daemon_reachable() -> bool:
    try:
        done = subprocess.run(
            ["docker", "version", "--format", "{{.Server.Version}}"],
            capture_output=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def image_present(image: str) -> bool:
    return docker_image_id(image) is not None


def create_app(
    policy: RunnerPolicy,
    *,
    run: Run = run_local,
    has_image: Callable[[str], bool] = image_present,
    daemon: Callable[[], bool] = daemon_reachable,
) -> FastAPI:
    """The runner API; ``run``, ``has_image`` and ``daemon`` are replaced in tests."""
    app = FastAPI(title="MathLab sandbox runner", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health")
    def health() -> dict[str, str]:
        if not daemon():
            raise HTTPException(503, "Docker daemon not reachable")
        return {"status": "ok"}

    @app.post(RUNNER_PATH)
    def start(request: SandboxRequest) -> SandboxResult:
        workdir = policy.exchange_dir / request.workdir
        refusals = policy.refusals(request)
        if workdir.is_symlink() or not workdir.is_dir():
            refusals.append("workdir is not a directory of the exchange volume")
        if refusals:
            log.warning("sandbox run refused: %s", "; ".join(refusals))
            raise HTTPException(403, "; ".join(refusals))
        # Without this check docker would try to pull a missing image, and its exit code would
        # read like a failed proof.
        if not has_image(request.image):
            raise HTTPException(503, f"image {request.image!r} is missing or Docker unreachable")
        limits = request.limits.model_copy(
            update={
                "timeout_seconds": min(request.limits.timeout_seconds, policy.max_timeout_seconds)
            }
        )
        try:
            result = run(
                request.image,
                request.command,
                workdir,
                limits,
                request.measure_cpu,
                policy.mount(request.workdir),
            )
        except FileNotFoundError as error:
            raise HTTPException(503, f"sandbox unavailable: {error}") from error
        log.info("sandbox run in %s ended with %s", request.image, result.exit_code)
        return result

    return app


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="sandbox-runner", description="Serve sandbox runs.")
    parser.add_argument("--host", default=DEFAULT_HOST, help="default: %(default)s")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="default: %(default)s")
    args = parser.parse_args(argv)
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter(frozenset()))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    uvicorn.run(create_app(RunnerPolicy.from_env(os.environ)), host=args.host, port=args.port)


if __name__ == "__main__":  # pragma: no cover
    main()
