"""Module boundaries are checked by Import Linter (F-26.02, F-26.06, ADR-0005).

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
            "from mathlab import bus",
            "core is the foundation",
            "mathlab.core.primitives -> mathlab.bus",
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
            "workflows/__init__.py",
            "from mathlab import permissions",
            "workflows imports only core",
            "mathlab.workflows -> mathlab.permissions",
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
            "access.py",
            "from mathlab.api import app",
            "only the server imports the api package",
            "mathlab.access -> mathlab.api.app",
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
        (
            "proofs/lemmas.py",
            "from mathlab.problems import golden",
            "proofs imports only",
            "mathlab.proofs.lemmas -> mathlab.problems.golden",
        ),
        (
            "problems/golden.py",
            "from mathlab.knowledge import retrieval",
            "problems imports only",
            "mathlab.problems.golden -> mathlab.knowledge.retrieval",
        ),
        (
            "knowledge/retrieval.py",
            "from mathlab.agents import critic_agent",
            "knowledge imports only",
            "mathlab.knowledge.retrieval -> mathlab.agents.critic_agent",
        ),
        (
            "agents/critic_agent.py",
            "from mathlab.search import proof_state",
            "agents imports only",
            "mathlab.agents.critic_agent -> mathlab.search.proof_state",
        ),
        (
            "search/proof_state.py",
            "from mathlab.benchmarks import benchmark_metrics",
            "search imports only",
            "mathlab.search.proof_state -> mathlab.benchmarks.benchmark_metrics",
        ),
        (
            "benchmarks/benchmark_metrics.py",
            "from mathlab.ops import langfuse",
            "benchmarks imports only",
            "mathlab.benchmarks.benchmark_metrics -> mathlab.ops.langfuse",
        ),
        (
            "ops/langfuse.py",
            "from mathlab.search import proof_state",
            "ops imports only",
            "mathlab.ops.langfuse -> mathlab.search.proof_state",
        ),
    ],
    ids=[
        "core-imports-a-flat-module",
        "storage-imports-engines",
        "methods-import-storage",
        "workflows-import-a-flat-module",
        "engines-import-a-flat-module",
        "engines-import-api",
        "a-flat-module-imports-api",
        "production-code-imports-test-helpers",
        "a-module-imports-the-server",
        "proofs-import-problems",
        "problems-import-knowledge",
        "knowledge-imports-agents",
        "agents-import-search",
        "search-imports-benchmarks",
        "benchmarks-import-ops",
        "ops-imports-search",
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
    old = '"mathlab.storage.** -> mathlab.core.**",'
    stale = "mathlab.storage.artifacts -> mathlab.bus"
    text = config.read_text(encoding="utf-8")
    assert text.count(old) == 1
    config.write_text(text.replace(old, f'{old} "{stale}",'), encoding="utf-8")

    result = lint(tree)

    assert result.returncode != 0, result.stdout
    assert stale in result.stdout + result.stderr
