"""Server entry point: the API with durable stores behind uvicorn (ARCH §18.3; F-14.14).

``uv run mathlab-server`` builds the app from environment variables and serves it. By default it
binds only to ``127.0.0.1``; another host has to be requested explicitly with ``--host``.

Configuration:

* ``MATHLAB_DATABASE_URL`` (required): PostgreSQL for events and snapshots. The schema is
  migrated at start; the migration is idempotent.
* ``MATHLAB_DATA_DIR``: data directory, artifacts live in ``<data dir>/artifacts`` (ADR-0006).
* ``MATHLAB_LEAN_IMAGE``: image of the Lean checker, default ``mathlab-lean:latest``.
* ``MATHLAB_CLAUDE_CLI_VERSION`` and ``MATHLAB_MODEL``: pinned Claude Code CLI and model id of
  the tactic generator (ADR-0003). Without them the server still serves reads; starting a run
  then answers with an ``EngineUnavailableError`` before any event is written.

Runs that were active when the previous server stopped are closed at start (F-14.13).
"""

import argparse
import logging
import os
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field

from mathlab.api import create_app
from mathlab.api.control import CommandService
from mathlab.api.read import ReadBackend
from mathlab.api.runs import RunLauncher
from mathlab.bus import ResearchEventBus
from mathlab.core.contracts import EngineUnavailableError
from mathlab.core.provenance import VersionContext
from mathlab.core.secrets import secret_values
from mathlab.engines.lean_check import IMAGE as DEFAULT_LEAN_IMAGE
from mathlab.engines.lean_check import TOOLCHAIN, LeanChecker, TargetLookup
from mathlab.environment import mathlib_version
from mathlab.golden import REPO_ROOT, GoldenTask
from mathlab.knowledge_ingest import ingest_on_end
from mathlab.model_adapter import ClaudeCliAdapter, ModelAdapter
from mathlab.run_recovery import close_orphaned_runs
from mathlab.storage.artifacts import FileSystemArtifactStore, data_dir
from mathlab.storage.events import DATABASE_URL_ENV, PostgresEventStore
from mathlab.storage.knowledge import PostgresKnowledgeStore
from mathlab.storage.snapshots import PostgresSnapshotStore
from mathlab.tracing import JsonLogFormatter, TraceIdFilter

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
LEAN_IMAGE_ENV = "MATHLAB_LEAN_IMAGE"
CLI_VERSION_ENV = "MATHLAB_CLAUDE_CLI_VERSION"
MODEL_ENV = "MATHLAB_MODEL"

log = logging.getLogger(__name__)


class ServerConfig(BaseModel):
    """Everything the server reads from its environment."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    database_url: str = Field(min_length=1)
    artifacts_dir: Path
    lean_image: str = Field(min_length=1)
    cli_version: str | None
    model: str | None

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "ServerConfig":
        """Raises:
        ValueError: If ``MATHLAB_DATABASE_URL`` is missing or empty.
        """
        url = env.get(DATABASE_URL_ENV, "")
        if not url:
            raise ValueError(f"{DATABASE_URL_ENV} is not set")
        return cls(
            database_url=url,
            artifacts_dir=data_dir(env) / "artifacts",
            lean_image=env.get(LEAN_IMAGE_ENV) or DEFAULT_LEAN_IMAGE,
            cli_version=env.get(CLI_VERSION_ENV) or None,
            model=env.get(MODEL_ENV) or None,
        )


def build_app(
    config: ServerConfig,
    *,
    checker: Callable[[TargetLookup], LeanChecker] | None = None,
    model: Callable[[GoldenTask], ModelAdapter] | None = None,
) -> FastAPI:
    """Wire the API to PostgreSQL and the file system artifact store.

    Args:
        config: Stores and engines from the environment.
        checker: Replaces the Lean checker; tests use it to run without the Lean image.
        model: Replaces the Claude CLI adapter; tests use it to replay fixed replies.
    """
    events = PostgresEventStore(config.database_url)
    events.migrate()
    snapshots = PostgresSnapshotStore(config.database_url)
    snapshots.migrate()
    knowledge = PostgresKnowledgeStore(config.database_url)
    knowledge.migrate()
    artifacts = FileSystemArtifactStore(config.artifacts_dir)
    bus = ResearchEventBus(events)

    def lean(targets: TargetLookup) -> LeanChecker:
        return LeanChecker(config.lean_image, targets=targets)

    def claude(_: GoldenTask) -> ModelAdapter:
        if config.cli_version is None or config.model is None:
            raise EngineUnavailableError(
                f"{CLI_VERSION_ENV} and {MODEL_ENV} must be set, no model available"
            )
        return ClaudeCliAdapter(config.cli_version)

    runs = RunLauncher(
        bus,
        checker or lean,
        model or claude,
        artifacts,
        model_name=config.model or "unconfigured",
        on_run_end=ingest_on_end(events, knowledge, checker_versions()),
    )
    commands = CommandService(events, runs.controllers, bus=bus)
    read = ReadBackend(events, snapshots, artifacts, knowledge)
    close_orphaned_runs(read, bus)  # no run executes yet, so every active run is orphaned
    return create_app(read, bus, commands, runs)


def checker_versions(repo_root: Path = REPO_ROOT) -> VersionContext:
    """Toolchain and Mathlib revision the Lean checker is pinned to (F-10.13).

    The Mathlib revision comes from ``lean/lake-manifest.json``; without it the context names
    the toolchain alone.
    """
    mathlib = mathlib_version(repo_root / "lean" / "lake-manifest.json")
    return VersionContext(
        toolchain=TOOLCHAIN, library_versions={} if mathlib is None else {"Mathlib": mathlib}
    )


def configure_logging(env: Mapping[str, str]) -> logging.Handler:
    """JSON logs on stderr; every record names its trace id (F-23.01, F-23.05).

    Values of secret-named variables in ``env`` (e.g. the database URL) are masked.
    """
    handler = logging.StreamHandler()
    handler.addFilter(TraceIdFilter())
    handler.setFormatter(JsonLogFormatter(secret_values(env)))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    return handler


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="mathlab-server", description="Serve the MathLab API.")
    parser.add_argument("--host", default=DEFAULT_HOST, help="default: %(default)s")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="default: %(default)s")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> None:
    args = parse_args(argv)
    source = os.environ if env is None else env
    configure_logging(source)
    config = ServerConfig.from_env(source)
    if args.host != DEFAULT_HOST:
        log.warning("binding to %s; the API has no authentication yet", args.host)
    uvicorn.run(build_app(config), host=args.host, port=args.port)


if __name__ == "__main__":  # pragma: no cover
    main()
