"""Module boundaries are checked by Import Linter (F-26.02, ADR-0005).

The contracts live in ``pyproject.toml``. The first test runs them against the repository. The
others copy the source tree, break one rule and expect the linter to fail and to name the import,
so that a new forbidden import cannot pass unnoticed.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LINT = "from importlinter.cli import lint_imports_command; lint_imports_command()"


def lint(tree: Path) -> subprocess.CompletedProcess[str]:
    """Runs ``lint-imports`` for the ``mathlab`` package below ``tree/src``."""
    return subprocess.run(
        [sys.executable, "-c", LINT],
        cwd=tree,
        env={**os.environ, "PYTHONPATH": str(tree / "src")},
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


def copy_of_repository(destination: Path) -> Path:
    shutil.copytree(ROOT / "src", destination / "src", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(ROOT / "pyproject.toml", destination / "pyproject.toml")
    return destination


def test_the_repository_keeps_its_import_contracts() -> None:
    result = lint(ROOT)
    assert result.returncode == 0, result.stdout
    assert "0 broken" in result.stdout


@pytest.mark.parametrize(
    ("module", "statement", "contract", "edge"),
    [
        (
            "core/primitives.py",
            "from mathlab import tracing",
            "core is the foundation",
            "mathlab.core.primitives -> mathlab.tracing",
        ),
        (
            "storage/artifacts.py",
            "from mathlab.engines import lean_check",
            "storage imports only core",
            "mathlab.storage.artifacts -> mathlab.engines.lean_check",
        ),
        (
            "methods/registry.py",
            "from mathlab.storage import events",
            "methods imports only core",
            "mathlab.methods.registry -> mathlab.storage.events",
        ),
        (
            "engines/lean_repl.py",
            "from mathlab import orchestrator",
            "engines import only core and storage",
            "mathlab.engines.lean_repl -> mathlab.orchestrator",
        ),
        (
            "engines/lean_check.py",
            "from mathlab.api import app",
            "engines import only core and storage",
            "mathlab.engines.lean_check -> mathlab.api.app",
        ),
        (
            "fingerprint.py",
            "from mathlab.api import app",
            "only the server imports the api package",
            "mathlab.fingerprint -> mathlab.api.app",
        ),
        (
            "bus.py",
            "from mathlab.testing import fakes",
            "test helpers stay out of production code",
            "mathlab.bus -> mathlab.testing.fakes",
        ),
        (
            "bus.py",
            "from mathlab import server",
            "entry points are imported by nothing",
            "mathlab.bus -> mathlab.server",
        ),
    ],
    ids=[
        "core-imports-a-flat-module",
        "storage-imports-engines",
        "methods-import-storage",
        "engines-import-a-flat-module",
        "engines-import-api",
        "a-flat-module-imports-api",
        "production-code-imports-test-helpers",
        "a-module-imports-the-server",
    ],
)
def test_a_new_forbidden_import_fails_the_linter(
    tmp_path: Path, module: str, statement: str, contract: str, edge: str
) -> None:
    tree = copy_of_repository(tmp_path)
    target = tree / "src" / "mathlab" / module
    target.write_text(target.read_text(encoding="utf-8") + f"\n{statement}\n", encoding="utf-8")

    result = lint(tree)

    assert result.returncode != 0, result.stdout
    assert contract in result.stdout and "BROKEN" in result.stdout
    assert edge in result.stdout


def test_an_exception_for_an_import_that_is_gone_fails_the_linter(tmp_path: Path) -> None:
    """The lists of known violations can only shrink: a stale entry is an error."""
    tree = copy_of_repository(tmp_path)
    config = tree / "pyproject.toml"
    old = '"mathlab.core.attempt_protocol -> mathlab.environment",'
    text = config.read_text(encoding="utf-8")
    assert old in text
    config.write_text(
        text.replace(old, old + ' "mathlab.core.primitives -> mathlab.tracing",'),
        encoding="utf-8",
    )

    result = lint(tree)

    assert result.returncode != 0, result.stdout
    assert "mathlab.core.primitives -> mathlab.tracing" in result.stdout + result.stderr
