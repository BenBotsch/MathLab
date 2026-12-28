"""Every environment variable of MathLab, read and validated here and nowhere else (F-26.10).

Each program builds its typed settings from a mapping of variables when it starts and stops with
a ``ValueError`` naming the variable if a value is invalid. An unset or empty variable means the
default. The module lives in ``core`` so that every layer may use it.

``tests/test_settings.py`` fails if another module of the package reads the environment.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
from psycopg.conninfo import conninfo_to_dict
from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.hosts import normalize_host
from mathlab.core.privacy import PrivacyClassification
from mathlab.core.secrets import secret_values

ALLOWED_HOSTS_ENV = "MATHLAB_ALLOWED_HOSTS"
API_URL_ENV = "MATHLAB_API_URL"
BLAS_THREADS_ENV = "OPENBLAS_NUM_THREADS"
CLI_VERSION_ENV = "MATHLAB_CLAUDE_CLI_VERSION"
DATABASE_URL_ENV = "MATHLAB_DATABASE_URL"
DATA_DIR_ENV = "MATHLAB_DATA_DIR"
DB_HOST_ENV = "MATHLAB_DB_HOST"
DB_PORT_ENV = "MATHLAB_DB_PORT"
EMBEDDING_MODEL_ENV = "MATHLAB_EMBEDDING_MODEL"
LANGFUSE_HOST_ENV = "LANGFUSE_HOST"
LANGFUSE_PUBLIC_KEY_ENV = "LANGFUSE_PUBLIC_KEY"
LANGFUSE_SECRET_KEY_ENV = "LANGFUSE_SECRET_KEY"
LANGFUSE_CLASSIFICATION_ENV = "MATHLAB_LANGFUSE_PROMPT_CLASSIFICATION"
LEAN_IMAGE_ENV = "MATHLAB_LEAN_IMAGE"
MODEL_ENV = "MATHLAB_MODEL"
NUMERIC_IMAGE_ENV = "MATHLAB_NUMERIC_IMAGE"
OLLAMA_URL_ENV = "MATHLAB_OLLAMA_URL"
OTEL_EXPORTER_ENV = "MATHLAB_OTEL_EXPORTER"
PREMISES_ENV = "MATHLAB_PREMISES"
RUNNER_IMAGES_ENV = "MATHLAB_RUNNER_IMAGES"
RUNNER_VOLUME_ENV = "MATHLAB_RUNNER_VOLUME"
SANDBOX_DIR_ENV = "MATHLAB_SANDBOX_DIR"
SANDBOX_URL_ENV = "MATHLAB_SANDBOX_URL"
SMT_IMAGE_ENV = "MATHLAB_SMT_IMAGE"
SYMPY_IMAGE_ENV = "MATHLAB_SYMPY_IMAGE"
USER_MAX_COST_ENV = "MATHLAB_USER_MAX_COST"
USER_MAX_TOKENS_ENV = "MATHLAB_USER_MAX_TOKENS"
USER_MAX_RUNTIME_ENV = "MATHLAB_USER_MAX_RUNTIME_SECONDS"

DEFAULT_API_URL = "http://127.0.0.1:8000"
DEFAULT_DATA_DIR = Path("D:/MathLabData")
DEFAULT_EXCHANGE_DIR = Path("/sandbox")
DEFAULT_LEAN_IMAGE = "mathlab-lean:latest"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"


def process_environment() -> Mapping[str, str]:
    """The environment of this process."""
    return os.environ


def set_process_environment(values: Mapping[str, str]) -> None:
    """Set variables of this process, for libraries that take a switch only from there."""
    os.environ.update(values)


def limit_blas_threads() -> None:
    """Let OpenBLAS use one thread, unless the caller set ``OPENBLAS_NUM_THREADS``.

    Training and ranking compute many small matrix products. OpenBLAS splits each over all cores,
    where the threads mostly wait for each other: one stage 1 run took 28 s instead of 1 s on
    twelve cores (F-26.27). OpenBLAS reads the variable when NumPy is first imported, so this has
    to run before.
    """
    os.environ.setdefault(BLAS_THREADS_ENV, "1")


def data_dir(env: Mapping[str, str] | None = None) -> Path:
    """Data directory from ``MATHLAB_DATA_DIR``, else ``D:/MathLabData`` (ADR-0006).

    Raises:
        ValueError: If the variable names an existing file.
    """
    env = process_environment() if env is None else env
    value = env.get(DATA_DIR_ENV)
    if not value:
        return DEFAULT_DATA_DIR
    path = Path(value)
    if path.is_file():
        raise ValueError(f"{DATA_DIR_ENV} must name a directory, {value!r} is a file")
    return path


def database_url(env: Mapping[str, str]) -> str:
    """The connection string of ``MATHLAB_DATABASE_URL``.

    Raises:
        ValueError: If it is not set or not a connection string of PostgreSQL.
    """
    url = env.get(DATABASE_URL_ENV, "")
    if not url:
        raise ValueError(f"{DATABASE_URL_ENV} is not set")
    try:
        conninfo_to_dict(url)
    except psycopg.ProgrammingError:
        # The original message quotes the string and with it the password.
        raise ValueError(f"{DATABASE_URL_ENV} is not a valid connection string") from None
    return url


def _image(env: Mapping[str, str], name: str) -> str:
    value = env.get(name, "")
    if any(c.isspace() for c in value):
        raise ValueError(f"{name} must be an image name without spaces, got {value!r}")
    return value


def _http_url(name: str, value: str) -> str:
    try:
        parts = urlsplit(value)
        valid = parts.scheme in ("http", "https") and bool(parts.hostname)
        _ = parts.port  # raises for a port that is no number
    except ValueError:
        valid = False
    if not valid:
        # The value is not quoted: a URL may carry credentials.
        raise ValueError(f"{name} must be an http or https URL")
    return value


def api_url(env: Mapping[str, str]) -> str:
    """Base URL of the server the command line and MCP clients talk to.

    Raises:
        ValueError: If ``MATHLAB_API_URL`` is not an HTTP URL.
    """
    value = env.get(API_URL_ENV)
    return _http_url(API_URL_ENV, value) if value else DEFAULT_API_URL


def otel_exporter(env: Mapping[str, str]) -> str:
    """``console`` or ``none``, from ``MATHLAB_OTEL_EXPORTER``.

    Raises:
        ValueError: If the variable names an unknown exporter.
    """
    name = env.get(OTEL_EXPORTER_ENV, "").strip().lower() or "none"
    if name not in ("console", "none"):
        raise ValueError(f"{OTEL_EXPORTER_ENV} must be 'console' or 'none', got {name!r}")
    return name


def allowed_hosts(env: Mapping[str, str]) -> tuple[str, ...]:
    """Hosts answered besides loopback, comma separated in ``MATHLAB_ALLOWED_HOSTS``.

    Raises:
        ValueError: If an entry is not a plain host; a typo must not pass unnoticed.
    """
    entries = [e for e in env.get(ALLOWED_HOSTS_ENV, "").split(",") if e.strip()]
    try:
        return tuple(normalize_host(e) for e in entries)
    except ValueError as error:
        raise ValueError(f"{ALLOWED_HOSTS_ENV}: {error}") from None


class SandboxRemote(BaseModel):
    """The sandbox runner and the directory shared with it (F-24.08)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    url: str = Field(min_length=1)
    exchange_dir: Path = DEFAULT_EXCHANGE_DIR


def sandbox_remote(env: Mapping[str, str] | None = None) -> SandboxRemote | None:
    """The sandbox runner, or ``None`` to start containers with the local ``docker``.

    Raises:
        ValueError: If ``MATHLAB_SANDBOX_URL`` is not an HTTP URL.
    """
    env = process_environment() if env is None else env
    url = env.get(SANDBOX_URL_ENV)
    if not url:
        return None
    return SandboxRemote(
        url=_http_url(SANDBOX_URL_ENV, url),
        exchange_dir=Path(env.get(SANDBOX_DIR_ENV) or DEFAULT_EXCHANGE_DIR),
    )


class RunnerSettings(BaseModel):
    """What the sandbox runner reads."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    images: frozenset[str]
    volume: str
    exchange_dir: Path


def runner_settings(env: Mapping[str, str]) -> RunnerSettings:
    """Raises:
    ValueError: If the images or the volume are not set.
    """
    images = frozenset(i.strip() for i in env.get(RUNNER_IMAGES_ENV, "").split(",") if i.strip())
    volume = env.get(RUNNER_VOLUME_ENV)
    if not images or not volume:
        raise ValueError(f"{RUNNER_IMAGES_ENV} and {RUNNER_VOLUME_ENV} must be set")
    return RunnerSettings(
        images=images,
        volume=volume,
        exchange_dir=Path(env.get(SANDBOX_DIR_ENV) or DEFAULT_EXCHANGE_DIR),
    )


def database_address(env: Mapping[str, str]) -> tuple[str, int]:
    """Host and port of the database the placeholder service waits for.

    Raises:
        ValueError: If ``MATHLAB_DB_PORT`` is not a port number.
    """
    text = env.get(DB_PORT_ENV) or "5432"
    if not (text.isascii() and text.isdigit() and 0 < int(text) < 65536):
        raise ValueError(f"{DB_PORT_ENV} must be a port number, got {text!r}")
    return env.get(DB_HOST_ENV) or "localhost", int(text)


class LangfuseConfig(BaseModel):
    """Connection and prompt classification of the Langfuse export."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    host: str = Field(min_length=1)
    public_key: str = Field(min_length=1)
    secret_key: str = Field(min_length=1, repr=False)
    prompt_classification: PrivacyClassification = PrivacyClassification.CONFIDENTIAL

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "LangfuseConfig | None":
        """The configuration from ``env``, or ``None`` if Langfuse is not configured.

        Raises:
            ValueError: If only some of the three connection variables are set, the host is
                not an HTTP URL or the classification is unknown.
        """
        names = (LANGFUSE_HOST_ENV, LANGFUSE_PUBLIC_KEY_ENV, LANGFUSE_SECRET_KEY_ENV)
        values = [env.get(n, "") for n in names]
        if not any(values):
            return None
        if not all(values):
            raise ValueError(f"{names[0]}, {names[1]} and {names[2]} must be set together")
        host, public, secret = values
        text = env.get(LANGFUSE_CLASSIFICATION_ENV, "")
        try:
            level = PrivacyClassification(text or PrivacyClassification.CONFIDENTIAL)
        except ValueError:
            known = ", ".join(PrivacyClassification)
            raise ValueError(
                f"{LANGFUSE_CLASSIFICATION_ENV} must be one of {known}, got {text!r}"
            ) from None
        return cls(
            host=_http_url(LANGFUSE_HOST_ENV, host).rstrip("/"),
            public_key=public,
            secret_key=secret,
            prompt_classification=level,
        )


@dataclass(frozen=True)
class UserQuota:
    """Upper bounds one person may reserve over all their runs; ``None`` is unlimited."""

    max_cost: float | None = None
    max_tokens: int | None = None
    max_runtime_seconds: int | None = None
    """Compute time as the sum of the runs' wall-clock limits."""


def _positive[T: (int, float)](env: Mapping[str, str], name: str, kind: type[T]) -> T | None:
    text = env.get(name, "").strip()
    if not text:
        return None
    try:
        value = kind(text)
    except ValueError:
        raise ValueError(f"{name} must be a number, got {text!r}") from None
    if not value > 0 or value == float("inf"):
        raise ValueError(f"{name} must be a positive finite number, got {text!r}")
    return value


def user_quota(env: Mapping[str, str]) -> UserQuota | None:
    """The quota every person gets from ``MATHLAB_USER_MAX_*``; ``None`` if none is set (F-24.11).

    Raises:
        ValueError: If a value is not a positive number; a typo must not switch the quota off.
    """
    cost = _positive(env, USER_MAX_COST_ENV, float)
    tokens = _positive(env, USER_MAX_TOKENS_ENV, int)
    runtime = _positive(env, USER_MAX_RUNTIME_ENV, int)
    if cost is None and tokens is None and runtime is None:
        return None
    return UserQuota(max_cost=cost, max_tokens=tokens, max_runtime_seconds=runtime)


def premise_dir(env: Mapping[str, str]) -> Path | None:
    """``<data dir>/premises`` if ``MATHLAB_PREMISES`` is ``on``, else ``None`` (F-10.24).

    Raises:
        ValueError: If the value is neither ``on``, ``off`` nor empty.
    """
    value = env.get(PREMISES_ENV, "").strip().lower()
    if value not in ("", "on", "off"):
        raise ValueError(f"{PREMISES_ENV} must be on or off, got {value!r}")
    return data_dir(env) / "premises" if value == "on" else None


class ServerConfig(BaseModel):
    """Everything the server reads from its environment."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    database_url: str = Field(min_length=1, repr=False)
    artifacts_dir: Path
    cache_dir: Path
    lean_image: str = Field(min_length=1)
    symbolic_images: tuple[str, str] | None = None
    """SymPy and SMT image of the Symbolic Agent; ``None`` runs without it."""
    numeric_image: str | None = None
    """Image of the Experimental Agent; ``None`` runs without it."""
    cli_version: str | None
    model: str | None
    spans_path: Path | None = None
    """JSON-lines archive of finished spans (F-23.04); ``None`` keeps no archive."""
    otel_exporter: str = "none"
    """Span exporter besides the archive, ``console`` or ``none`` (F-23.02)."""
    langfuse: LangfuseConfig | None = None
    """Optional Langfuse export of model calls (F-23.03); ``None`` runs without Langfuse."""
    masked_secrets: frozenset[str] = Field(default=frozenset(), repr=False)
    """Secret values of the environment, masked in every exported text."""
    premise_dir: Path | None = None
    """Directory of the Mathlib premise index (F-10.24); ``None`` runs without premises."""
    embedding_model: str | None = None
    """Ollama model of the semantic retrieval stage (F-10.19); ``None`` runs without it."""
    ollama_url: str = DEFAULT_OLLAMA_URL
    allowed_hosts: tuple[str, ...] = ()
    user_quota: UserQuota | None = None
    """What each person may reserve over all their runs (F-24.11); ``None`` is unlimited."""

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "ServerConfig":
        """Raises:
        ValueError: If ``MATHLAB_DATABASE_URL`` is missing or empty, only one of the two
            images of the Symbolic Agent is set, or any other variable has an invalid value;
            the message names the variable.
        """
        url = database_url(env)
        sandbox_remote(env)  # checked at start; each sandbox run reads it again
        sympy, smt = _image(env, SYMPY_IMAGE_ENV), _image(env, SMT_IMAGE_ENV)
        if bool(sympy) != bool(smt):
            raise ValueError(f"{SYMPY_IMAGE_ENV} and {SMT_IMAGE_ENV} must be set together")
        ollama = env.get(OLLAMA_URL_ENV)
        data = data_dir(env)
        return cls(
            database_url=url,
            artifacts_dir=data / "artifacts",
            cache_dir=data / "verification-cache",
            lean_image=_image(env, LEAN_IMAGE_ENV) or DEFAULT_LEAN_IMAGE,
            symbolic_images=(sympy, smt) if sympy else None,
            numeric_image=_image(env, NUMERIC_IMAGE_ENV) or None,
            cli_version=env.get(CLI_VERSION_ENV) or None,
            model=env.get(MODEL_ENV) or None,
            spans_path=data / "spans" / "spans.jsonl",
            otel_exporter=otel_exporter(env),
            langfuse=LangfuseConfig.from_env(env),
            masked_secrets=secret_values(env),
            user_quota=user_quota(env),
            premise_dir=premise_dir(env),
            embedding_model=env.get(EMBEDDING_MODEL_ENV) or None,
            ollama_url=_http_url(OLLAMA_URL_ENV, ollama) if ollama else DEFAULT_OLLAMA_URL,
            allowed_hosts=allowed_hosts(env),
        )
