"""The CI workflow runs the provenance and security gates and the audits (F-24.08, F-24.12)."""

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


def test_no_step_of_the_checks_job_may_fail_without_failing_the_job() -> None:
    tolerated = {n for n, s in steps("checks").items() if s.get("continue-on-error") is True}

    assert tolerated == set()
