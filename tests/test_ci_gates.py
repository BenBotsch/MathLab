"""The CI workflow runs the gates, audits, coverage and web checks (F-00.11, F-24.08, F-26.03)."""

import json
import re
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml"


def steps(job: str) -> dict[str, dict[str, object]]:
    document = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return {s["name"]: s for s in document["jobs"][job]["steps"] if "name" in s}


@pytest.mark.parametrize(
    ("step", "command"),
    [
        ("Tests with coverage", "coverage run -m pytest"),
        ("Coverage gate", "coverage report"),
        ("Coverage per package", "mathlab.coverage_report"),
        ("Provenance gate", "mathlab.provenance_gate"),
        ("Security gate (container images)", "mathlab.security_gate"),
        ("Dependency audit (Python)", "pip-audit==2.10.1"),
        ("Dependency audit (web, runtime)", "audit --prod --audit-level=moderate"),
        ("Dependency audit (web, development)", "audit --audit-level=high"),
    ],
)
def test_the_checks_job_runs_the_gate(step: str, command: str) -> None:
    found = steps("checks")[step]

    assert command in str(found["run"])
    assert found.get("continue-on-error") is not True


def test_the_python_audit_ignores_only_the_documented_vulnerability() -> None:
    run = str(steps("checks")["Dependency audit (Python)"]["run"])

    assert re.findall(r"--ignore-vuln[ =](\S+)", run) == ["CVE-2026-137940"]


@pytest.mark.parametrize(
    ("step", "command"),
    [
        ("Pinned versions", "node scripts/check-pins.mjs"),
        ("Install", "install --frozen-lockfile"),
        ("API types", "run api:check"),
        ("Format", "run format:check"),
        ("Lint", "run lint"),
        ("Type check", "run typecheck"),
        ("Tests", "test"),
        ("Build", "run build"),
    ],
)
def test_the_web_job_runs_the_check_with_the_pinned_pnpm(step: str, command: str) -> None:
    package = json.loads((WORKFLOW.parents[2] / "web" / "package.json").read_text("utf-8"))
    expected = command if command.startswith("node ") else f"{package['packageManager']} {command}"

    assert str(steps("web")[step]["run"]).removeprefix("npx --yes ") == expected


@pytest.mark.parametrize("job", ["checks", "web"])
def test_no_step_of_the_job_may_fail_without_failing_the_job(job: str) -> None:
    tolerated = {n for n, s in steps(job).items() if s.get("continue-on-error") is True}

    assert tolerated == set()
