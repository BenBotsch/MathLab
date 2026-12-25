"""Coverage report per package and for the critical paths (F-26.03)."""

import json
import tomllib
from pathlib import Path

import pytest

from mathlab.coverage_report import (
    CRITICAL_PATHS,
    FLAT_MODULES,
    Counts,
    by_package,
    critical_paths,
    main,
    package_of,
    read_report,
    render,
)
from mathlab.proof_gate import REPO_ROOT


def summary(
    statements: int, covered: int, branches: int = 0, covered_branches: int = 0
) -> dict[str, int]:
    return {
        "num_statements": statements,
        "covered_lines": covered,
        "num_branches": branches,
        "covered_branches": covered_branches,
    }


def write_report(path: Path, files: dict[str, dict[str, int]]) -> Path:
    document = {"files": {name: {"summary": value} for name, value in files.items()}}
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def all_critical(statements: int = 10, covered: int = 10) -> dict[str, dict[str, int]]:
    return {path: summary(statements, covered) for path in CRITICAL_PATHS}


def test_the_percentage_counts_lines_and_branches_like_coverage() -> None:
    counts = Counts(statements=8, covered=6, branches=2, covered_branches=1)

    assert counts.percent == pytest.approx(70.0)


def test_a_file_without_statements_counts_as_covered() -> None:
    assert Counts().percent == 100.0


@pytest.mark.parametrize(
    ("path", "package"),
    [
        ("src/mathlab/engines/lean_check.py", "engines"),
        ("src/mathlab/storage/events.py", "storage"),
        ("src/mathlab/api/routes/runs.py", "api"),
        ("src/mathlab/orchestrator.py", FLAT_MODULES),
    ],
)
def test_a_file_belongs_to_its_top_level_package(path: str, package: str) -> None:
    assert package_of(path) == package


def test_the_counts_of_a_package_are_summed() -> None:
    files = {
        "src/mathlab/core/a.py": Counts(10, 5, 4, 2),
        "src/mathlab/core/b.py": Counts(10, 10, 0, 0),
        "src/mathlab/engines/c.py": Counts(4, 1, 0, 0),
    }

    packages = by_package(files)

    assert list(packages) == ["core", "engines"]
    assert packages["core"] == Counts(20, 15, 4, 2)


def test_the_report_is_read_with_forward_slashes(tmp_path: Path) -> None:
    report = write_report(tmp_path / "c.json", {"src\\mathlab\\core\\a.py": summary(4, 3, 2, 1)})

    assert read_report(report) == {"src/mathlab/core/a.py": Counts(4, 3, 2, 1)}


def test_a_report_without_branch_data_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "c.json"
    path.write_text(
        json.dumps({"files": {"a.py": {"summary": {"num_statements": 1, "covered_lines": 1}}}}),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="branch"):
        read_report(path)


def test_a_file_that_is_not_a_coverage_report_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "c.json"
    path.write_text("[]", encoding="utf-8")

    with pytest.raises(ValueError, match="coverage JSON"):
        read_report(path)


def test_the_critical_paths_are_reported_apart_from_the_packages() -> None:
    files = {path: Counts(10, 5) for path in CRITICAL_PATHS}
    files["src/mathlab/core/a.py"] = Counts(10, 10)

    text = render(files)
    packages, critical = text.split("Critical paths")

    assert "core" in packages
    assert all(path in critical for path in CRITICAL_PATHS)
    assert "50.0%" in critical
    assert "total" in critical


def test_a_missing_critical_path_is_found() -> None:
    found, missing = critical_paths({"src/mathlab/core/a.py": Counts(1, 1)})

    assert found == {}
    assert missing == list(CRITICAL_PATHS)


def test_the_main_function_prints_the_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = {**all_critical(), "src/mathlab/core/a.py": summary(2, 1)}
    report = write_report(tmp_path / "c.json", files)

    assert main(["--report", str(report)]) == 0

    output = capsys.readouterr().out
    assert "Coverage per package" in output
    assert "core" in output


def test_the_main_function_fails_when_a_critical_path_is_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = write_report(tmp_path / "c.json", {"src/mathlab/core/a.py": summary(2, 1)})

    assert main(["--report", str(report)]) == 1

    assert "engines/lean_check.py is not in the measurement" in capsys.readouterr().err


def test_the_main_function_fails_without_a_measurement(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--report", str(tmp_path / "missing.json")]) == 1

    assert "coverage report:" in capsys.readouterr().err


@pytest.mark.parametrize("path", CRITICAL_PATHS)
def test_every_critical_path_is_a_file_of_the_repository(path: str) -> None:
    assert (REPO_ROOT / path).is_file()


def test_the_configuration_measures_branches_of_the_package_and_has_a_baseline() -> None:
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    coverage = pyproject["tool"]["coverage"]

    assert coverage["run"]["branch"] is True
    assert coverage["run"]["source"] == ["src/mathlab"]
    assert coverage["report"]["fail_under"] > 0
