"""The fixed golden cases a workflow version is compared on (F-22.05).

``benchmarks/workflows/suite.json`` names the tasks a searching workflow has to prove,
and for a workflow that checks a given proof, proofs with the verdict it must reach. The tasks
are those of the golden list (F-11.01). The hash of the file goes into every comparison.
"""

import hashlib
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from mathlab.problems.golden import REPO_ROOT, GoldenList

WORKFLOW_SUITE = REPO_ROOT / "benchmarks" / "workflows" / "suite.json"


class ProofCase(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    task: str
    proof: str = Field(min_length=1)
    accepted: bool
    """Whether a sound workflow ends with success on this proof."""


class WorkflowSuite(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    version: int = Field(ge=1)
    search_tasks: tuple[str, ...] = Field(min_length=1)
    proof_cases: tuple[ProofCase, ...] = Field(min_length=1)


def load_workflow_suite(
    golden: GoldenList, path: Path = WORKFLOW_SUITE
) -> tuple[WorkflowSuite, str]:
    """The suite and its hash.

    Raises:
        ValueError: If it names a task the golden list does not hold.
    """
    content = path.read_bytes()
    suite = WorkflowSuite.model_validate_json(content)
    named = {*suite.search_tasks, *(c.task for c in suite.proof_cases)}
    unknown = named - {t.id for t in golden.tasks}
    if unknown:
        raise ValueError(f"the workflow suite names unknown golden tasks {sorted(unknown)}")
    normalized = content.replace(b"\r\n", b"\n")
    return suite, "sha256:" + hashlib.sha256(normalized).hexdigest()


__all__ = ["WORKFLOW_SUITE", "ProofCase", "WorkflowSuite", "load_workflow_suite"]
