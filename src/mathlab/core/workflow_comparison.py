"""Golden comparison of a workflow version (F-22.05, UI §20).

A version becomes the standard of its name only through a ``WorkflowComparison``: the candidate
and the standard of that moment, run over the same golden cases. ``refusal`` is the gate. It says
nothing about any proof: whether a case passed rests on the verification backend alone.
"""

from typing import Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from mathlab.core.workflow import WorkflowRef


class CaseResult(BaseModel):
    """What one version did on one golden case."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str = Field(min_length=1)
    expects_success: bool
    """Whether the case asks for a verified proof; otherwise for the rejection of a wrong one."""
    passed: bool
    model_calls: int = Field(ge=0)


class WorkflowComparison(BaseModel):
    """Candidate and standard of a workflow on the same golden cases."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    created_at: AwareDatetime
    candidate: WorkflowRef
    baseline: WorkflowRef | None
    """The standard at the time of the comparison; ``None`` if the workflow had none."""
    suite_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    environment_fingerprint: str = Field(min_length=1)
    model: str = Field(min_length=1)
    candidate_results: tuple[CaseResult, ...] = Field(min_length=1)
    baseline_results: tuple[CaseResult, ...]

    @model_validator(mode="after")
    def _same_cases(self) -> Self:
        cases = [r.case_id for r in self.candidate_results]
        if len(set(cases)) != len(cases):
            raise ValueError("duplicate golden case")
        expected = [] if self.baseline is None else cases
        if [r.case_id for r in self.baseline_results] != expected:
            raise ValueError("candidate and baseline must run the same golden cases")
        if self.baseline is not None and self.baseline.name != self.candidate.name:
            raise ValueError("the baseline must be a version of the same workflow")
        return self

    def regressions(self) -> tuple[str, ...]:
        """Cases the baseline passed and the candidate did not."""
        passed = {r.case_id for r in self.candidate_results if r.passed}
        return tuple(
            r.case_id for r in self.baseline_results if r.passed and r.case_id not in passed
        )

    def refusal(self) -> str | None:
        """Why the candidate may not become the standard; ``None`` if it may."""
        # Rejecting wrong proofs alone says nothing: a version that accepts no proof does so too.
        if not any(r.passed and r.expects_success for r in self.candidate_results):
            return "the version verified no golden proof"
        lost = self.regressions()
        if lost:
            return f"golden cases the standard passes fail: {', '.join(lost)}"
        return None


__all__ = ["CaseResult", "WorkflowComparison"]
