"""Coverage per package and for the critical paths (F-26.03).

``coverage run -m pytest`` measures ``src/mathlab`` with branch coverage, ``coverage json`` writes
the result to ``.tmp/coverage.json``. ``coverage report`` lists every file and fails below
``fail_under`` of ``pyproject.toml``. This module adds the view the file list does not give: the
files grouped by package, and the paths whose failure would break an invariant of the system listed
on their own, so that a high total cannot hide a poorly tested core:

* ``engines/lean_check.py``: the formal check that alone may set ``VERIFIED``,
* ``orchestrator.py`` and ``run_control.py``: the control of the runs,
* ``storage/events.py``: the append-only event store.

The percentage is the one of ``coverage``: covered lines plus covered branches over statements plus
branches. ``python -m mathlab.coverage_report`` prints the report. Exit status 1 means the
measurement is missing or a critical path is not part of it, for example after a rename.
"""

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mathlab.proof_gate import REPO_ROOT

SOURCE_PREFIX = "src/mathlab/"
FLAT_MODULES = "(modules of mathlab)"
DEFAULT_REPORT = REPO_ROOT / ".tmp" / "coverage.json"

CRITICAL_PATHS: tuple[str, ...] = (
    "src/mathlab/engines/lean_check.py",
    "src/mathlab/orchestrator.py",
    "src/mathlab/run_control.py",
    "src/mathlab/storage/events.py",
)


@dataclass(frozen=True)
class Counts:
    """Statements and branches of one or more files."""

    statements: int = 0
    covered: int = 0
    branches: int = 0
    covered_branches: int = 0

    def __add__(self, other: "Counts") -> "Counts":
        return Counts(
            self.statements + other.statements,
            self.covered + other.covered,
            self.branches + other.branches,
            self.covered_branches + other.covered_branches,
        )

    @property
    def percent(self) -> float:
        """Coverage in percent; a file without statements counts as fully covered."""
        measured = self.statements + self.branches
        if measured == 0:
            return 100.0
        return 100.0 * (self.covered + self.covered_branches) / measured


def _counts(summary: Mapping[str, Any]) -> Counts:
    return Counts(
        statements=int(summary["num_statements"]),
        covered=int(summary["covered_lines"]),
        branches=int(summary.get("num_branches", 0)),
        covered_branches=int(summary.get("covered_branches", 0)),
    )


def read_report(path: Path) -> dict[str, Counts]:
    """Counts per source file, keyed by the path relative to the repository with ``/``.

    Raises:
        FileNotFoundError: The measurement was not exported with ``coverage json``.
        ValueError: The file is not a coverage report with branch data.
    """
    document = json.loads(path.read_text(encoding="utf-8"))
    files = document.get("files") if isinstance(document, dict) else None
    if not isinstance(files, dict):
        raise ValueError(f"{path} is not a coverage JSON report")
    counts: dict[str, Counts] = {}
    for name, entry in files.items():
        summary = entry.get("summary", {})
        if "num_branches" not in summary:
            raise ValueError(f"{path} has no branch data, measure with branch = true")
        counts[str(name).replace("\\", "/")] = _counts(summary)
    return counts


def package_of(path: str) -> str:
    """Top-level package of a file below ``src/mathlab``; modules directly in it are one group."""
    rest = path.removeprefix(SOURCE_PREFIX)
    return rest.split("/", 1)[0] if "/" in rest else FLAT_MODULES


def by_package(files: Mapping[str, Counts]) -> dict[str, Counts]:
    """Sum of the counts per package, sorted by name."""
    packages: dict[str, Counts] = {}
    for path, counts in files.items():
        name = package_of(path)
        packages[name] = packages.get(name, Counts()) + counts
    return dict(sorted(packages.items()))


def critical_paths(files: Mapping[str, Counts]) -> tuple[dict[str, Counts], list[str]]:
    """The counts of the critical paths and those of them that the measurement does not contain."""
    found = {path: files[path] for path in CRITICAL_PATHS if path in files}
    return found, [path for path in CRITICAL_PATHS if path not in files]


def _row(label: str, counts: Counts, width: int) -> str:
    return (
        f"{label:<{width}}  {counts.statements:>10}  {counts.branches:>8}  {counts.percent:>9.1f}%"
    )


def render(files: Mapping[str, Counts]) -> str:
    """The report as text: packages, critical paths and the total."""
    packages = by_package(files)
    critical, _ = critical_paths(files)
    labels = [*packages, *critical]
    width = max((len(label) for label in labels), default=7)
    header = f"{'':<{width}}  {'statements':>10}  {'branches':>8}  {'coverage':>10}"
    total = sum(files.values(), Counts())
    lines = ["Coverage per package", header]
    lines += [_row(name, counts, width) for name, counts in packages.items()]
    lines += ["", "Critical paths", header]
    lines += [_row(path, counts, width) for path, counts in critical.items()]
    lines += ["", _row("total", total, width)]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m mathlab.coverage_report", description=__doc__)
    parser.add_argument(
        "--report", type=Path, default=DEFAULT_REPORT, help="output of coverage json"
    )
    args = parser.parse_args(argv)
    try:
        files = read_report(args.report)
    except (FileNotFoundError, ValueError) as error:
        print(f"coverage report: {error}", file=sys.stderr)
        return 1
    print(render(files))
    _, missing = critical_paths(files)
    for path in missing:
        print(f"coverage report: critical path {path} is not in the measurement", file=sys.stderr)
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
