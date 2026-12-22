"""The environment is read in one place and checked at start (F-26.10)."""

import ast
from collections.abc import Callable
from pathlib import Path

import pytest

import mathlab
from mathlab import cli, mcp_server
from mathlab.core import settings
from mathlab.placeholder_service import main as placeholder
from mathlab.server import ServerConfig

PACKAGE = Path(mathlab.__file__).parent
SETTINGS = PACKAGE / "core" / "settings.py"
DATABASE = {"MATHLAB_DATABASE_URL": "postgresql://unused"}


def environment_reads(source: str) -> list[int]:
    """Lines that read the process environment, through ``os`` or ``process_environment``."""
    names = {"environ", "environb", "getenv", "getenvb"}

    def whole_environment(node: ast.expr) -> bool:
        return (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name | ast.Attribute)
            and getattr(node.func, "id", getattr(node.func, "attr", "")) == "process_environment"
        )

    tree = ast.parse(source)
    modules = {
        alias.asname or alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
        if alias.name == "os"
    }
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            through_os = isinstance(node.value, ast.Name) and node.value.id in modules
            if (node.attr in names and through_os) or whole_environment(node.value):
                found.append(node.lineno)
        elif isinstance(node, ast.Subscript) and whole_environment(node.value):
            found.append(node.lineno)
        elif isinstance(node, ast.ImportFrom) and node.module == "os":
            found.extend(node.lineno for alias in node.names if alias.name in names)
    return found


@pytest.mark.parametrize(
    "source",
    [
        "import os\nos.environ.get('A')",
        "import os as o\no.getenv('A')",
        "from os import getenv",
        "process_environment().get('A')",
        "settings.process_environment()['A']",
    ],
)
def test_environment_reads_are_recognized(source: str) -> None:
    assert environment_reads(source)


def test_only_the_settings_module_reads_the_environment() -> None:
    reads = {
        str(path.relative_to(PACKAGE)): lines
        for path in PACKAGE.rglob("*.py")
        if path != SETTINGS and (lines := environment_reads(path.read_text(encoding="utf-8")))
    }
    assert reads == {}


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("MATHLAB_DATABASE_URL", "nonsense"),
        ("MATHLAB_LEAN_IMAGE", "  "),
        ("MATHLAB_OTEL_EXPORTER", "jaeger"),
        ("MATHLAB_SANDBOX_URL", "runner:8001"),
        ("MATHLAB_OLLAMA_URL", "localhost"),
        ("MATHLAB_OLLAMA_URL", "http://127.0.0.1:port"),
        ("MATHLAB_ALLOWED_HOSTS", "http://lab"),
        ("MATHLAB_PREMISES", "yes"),
        ("MATHLAB_USER_MAX_TOKENS", "many"),
        ("MATHLAB_DATA_DIR", __file__),
    ],
)
def test_an_invalid_value_stops_the_server_and_names_the_variable(name: str, value: str) -> None:
    with pytest.raises(ValueError, match=name):
        ServerConfig.from_env({**DATABASE, name: value})


def test_a_url_with_credentials_is_not_quoted_in_the_error() -> None:
    env = {**DATABASE, "MATHLAB_OLLAMA_URL": "ftp://user:hunter2@host"}
    with pytest.raises(ValueError) as error:
        ServerConfig.from_env(env)
    assert "hunter2" not in str(error.value)


def test_the_database_url_is_not_part_of_the_representation() -> None:
    config = ServerConfig.from_env({"MATHLAB_DATABASE_URL": "postgresql://u:hunter2@db/x"})
    assert "hunter2" not in repr(config)


def test_defaults_without_variables() -> None:
    config = ServerConfig.from_env(DATABASE)
    assert config.artifacts_dir == Path("D:/MathLabData") / "artifacts"
    assert config.lean_image == "mathlab-lean:latest"
    assert config.ollama_url == "http://127.0.0.1:11434"
    assert config.otel_exporter == "none"
    assert config.langfuse is None and config.user_quota is None
    assert settings.sandbox_remote({}) is None
    assert settings.api_url({}) == "http://127.0.0.1:8000"
    assert settings.database_address({}) == ("localhost", 5432)


@pytest.mark.parametrize(("main", "argv"), [(cli.main, ["runs", "list"]), (mcp_server.main, None)])
def test_clients_report_a_bad_url_without_a_traceback(
    main: Callable[..., int], argv: list[str] | None, capsys: pytest.CaptureFixture[str]
) -> None:
    env = {"MATHLAB_API_URL": "localhost:8000"}
    assert (main(env=env) if argv is None else main(argv, env)) == 1
    assert "MATHLAB_API_URL" in capsys.readouterr().err


@pytest.mark.parametrize("port", ["x", "0", "70000", "-1"])
def test_placeholder_service_rejects_a_bad_port(
    port: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("MATHLAB_DB_PORT", port)
    with pytest.raises(SystemExit):
        placeholder(["--check"])
    assert "MATHLAB_DB_PORT" in capsys.readouterr().err
