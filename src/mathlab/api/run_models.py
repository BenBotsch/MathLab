"""Request and response bodies of the run endpoints (``mathlab.api.runs``)."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    model_validator,
)

from mathlab.access import (
    MAX_RUN_MODEL_CALLS,
    MAX_RUN_RUNTIME_SECONDS,
)
from mathlab.api.studies import MAX_STUDIES, Study
from mathlab.core.fidelity import FidelityItem
from mathlab.core.primitives import ArtifactRef
from mathlab.core.run import (
    AgentQuota,
)
from mathlab.core.status import VerificationStatus
from mathlab.core.workflow import WorkflowRef
from mathlab.core.workflow_comparison import WorkflowComparison
from mathlab.problems.source_import import (
    MAX_DOCUMENT_BYTES,
    MAX_MEDIA_TYPE_CHARS,
    MAX_ORIGIN_CHARS,
    MAX_TITLE_CHARS,
    MEDIA_TYPE_PATTERN,
    DocumentKind,
)


class Body(BaseModel):
    """Base of the bodies: immutable, and unknown fields are refused."""

    model_config = ConfigDict(frozen=True, extra="forbid")


MAX_PROJECT_CHARS = 200
"""Longest project name ``POST /runs`` accepts (ADR-0014)."""

ProjectName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=MAX_PROJECT_CHARS,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
"""A single line without control characters; surrounding white space is dropped."""


class StartRunRequest(Body):
    """Body of ``POST /runs``: exactly one of ``golden_task_id`` and ``problem_id``."""

    golden_task_id: str | None = Field(
        default=None, min_length=1, description="Task id of the golden list."
    )
    problem_id: UUID | None = Field(
        default=None, description="Imported Lean problem whose statement a person confirmed."
    )
    proposals_only: bool = Field(
        default=False,
        description="Only check proposals from outside; needs no model and ignores model_calls.",
    )
    model_calls: int = Field(default=4, ge=1, le=MAX_RUN_MODEL_CALLS)
    runtime_seconds: int = Field(default=300, ge=1, le=MAX_RUN_RUNTIME_SECONDS)
    max_tokens: int | None = Field(default=None, ge=0, description="Token limit of the run.")
    max_cost: float | None = Field(
        default=None, ge=0, description="Limit of reported costs (F-24.06); empty is unlimited."
    )
    max_cpu_seconds: float | None = Field(default=None, ge=0)
    max_gpu_seconds: float | None = Field(default=None, ge=0)
    agent: AgentQuota | None = Field(default=None, description="Quota of every agent execution.")
    studies: tuple[Study, ...] = Field(
        default=(),
        max_length=MAX_STUDIES,
        description=(
            "Parameter studies and symbolic calculations the run carries out next to its search "
            "(F-07.21). They are evidence about the run's own target and need the engine images."
        ),
    )
    project: ProjectName | None = Field(
        default=None,
        description="Research project the run belongs to (ADR-0014); names are compared exactly.",
    )

    @model_validator(mode="after")
    def _one_source(self) -> Self:
        if (self.golden_task_id is None) == (self.problem_id is None):
            raise ValueError("give exactly one of golden_task_id and problem_id")
        return self


class ForkRunRequest(Body):
    """Body of ``POST /runs/{id}/fork``; without a value the source run's limit applies."""

    sequence: int | None = Field(
        default=None, ge=1, description="Last source event of the fork; empty for a re-run."
    )
    model_calls: int | None = Field(default=None, ge=1, le=MAX_RUN_MODEL_CALLS)
    runtime_seconds: int | None = Field(default=None, ge=1, le=MAX_RUN_RUNTIME_SECONDS)


class StartedRun(Body):
    run_id: UUID
    problem_id: UUID
    statement_id: UUID
    golden_task_id: str
    """Empty for a run on an imported problem; API v1 promises a string here."""


class StartWorkflowRunRequest(Body):
    """Body of ``POST /workflow-runs``: exactly one of ``golden_task_id``, ``problem_id``
    and ``source_run_id``.

    The budget comes from the workflow version, the target from the confirmed statement.
    """

    workflow: str = Field(min_length=1, max_length=200, description="Name of a stored workflow.")
    version: int | None = Field(
        default=None, ge=1, description="Empty means the standard, or the latest if none is set."
    )
    golden_task_id: str | None = Field(
        default=None, min_length=1, description="Task id of the golden list."
    )
    problem_id: UUID | None = Field(
        default=None, description="Imported Lean problem whose statement a person confirmed."
    )
    source_run_id: UUID | None = Field(
        default=None, description="Ended run that a post-processing workflow works on."
    )
    proof: str | None = Field(
        default=None,
        min_length=1,
        max_length=100_000,
        description="Lean proof the workflow checks; empty for a workflow that searches one.",
    )
    seed: int = Field(default=0, ge=0, le=2**32 - 1)
    project: ProjectName | None = Field(
        default=None,
        description="Research project the run belongs to (ADR-0014); names are compared exactly.",
    )

    @model_validator(mode="after")
    def _one_source(self) -> Self:
        given = (self.golden_task_id, self.problem_id, self.source_run_id)
        if sum(value is not None for value in given) != 1:
            raise ValueError("give exactly one of golden_task_id, problem_id and source_run_id")
        return self


class StartedWorkflowRun(StartedRun):
    workflow: WorkflowRef
    """The version the run executes."""


class StartIntakeRunRequest(Body):
    """Body of ``POST /intake-runs``: which imported text a problem intake reads (F-22.10)."""

    problem_id: UUID = Field(description="Problem imported as text or LaTeX.")
    workflow: str = Field(
        default="problem_intake",
        min_length=1,
        max_length=200,
        description="Name of a stored workflow that takes a problem in.",
    )
    version: int | None = Field(
        default=None, ge=1, description="Empty means the standard, or the latest if none is set."
    )
    seed: int = Field(default=0, ge=0, le=2**32 - 1)
    project: ProjectName | None = Field(
        default=None,
        description="Research project the run belongs to (ADR-0014); names are compared exactly.",
    )


class StartedIntakeRun(Body):
    """A started problem intake. It has no statement: finding a candidate is its purpose."""

    run_id: UUID
    problem_id: UUID
    workflow: WorkflowRef
    """The version the run executes."""


class PromoteWorkflowRequest(Body):
    """Body of ``POST /workflow-standards``."""

    workflow: str = Field(min_length=1, max_length=200, description="Name of a stored workflow.")
    version: int | None = Field(default=None, ge=1, description="Empty means the latest version.")


class WorkflowPromotion(Body):
    """A golden comparison and what it led to (F-22.05)."""

    comparison: WorkflowComparison
    promoted: bool
    refusal: str | None
    """Why the version did not become the standard."""


class ProposalRequest(Body):
    """Body of ``POST /runs/{id}/proposals``: only the proof, never a target or a status."""

    proof: str = Field(min_length=1, max_length=100_000, description="Lean proof, e.g. `by simp`.")


class ProposalResult(Body):
    step_id: UUID
    status: VerificationStatus
    """Verdict of the verification backend, ``VERIFIED`` or ``REJECTED``."""
    event_type: str
    """Type of the verdict event appended to the run."""


class ImportProblemRequest(Body):
    """Body of ``POST /problems``: the input only, never a confirmed target or a status."""

    format: Literal["TEXT", "LATEX", "LEAN"]
    content: str = Field(min_length=1, max_length=100_000, description="Kept byte for byte.")
    title: str = Field(min_length=1, max_length=500)
    informal_statement: str | None = Field(
        default=None, min_length=1, max_length=100_000, description="Required for LEAN."
    )
    source: str | None = Field(default=None, min_length=1, max_length=2_000)


class ImportedProblem(Body):
    problem_id: UUID
    stream_id: UUID
    """Run id of the problem register; read its events under ``/runs/{stream_id}/events``."""
    event_id: UUID
    original: ArtifactRef


_MAX_BASE64_CHARS = 4 * ((MAX_DOCUMENT_BYTES + 2) // 3)
_MAX_HEADING_SHOWN = 200


class ImportSourceRequest(Body):
    """Body of ``POST /sources``: the document and what it is, never a claim about its content."""

    kind: DocumentKind
    title: str = Field(min_length=1, max_length=MAX_TITLE_CHARS)
    content: str = Field(
        min_length=1,
        max_length=_MAX_BASE64_CHARS,
        description=f"The document, at most {MAX_DOCUMENT_BYTES} bytes once decoded.",
    )
    content_encoding: Literal["utf-8", "base64"] = Field(
        default="utf-8", description="Use base64 for a document that is not UTF-8 text."
    )
    media_type: str = Field(
        min_length=1,
        max_length=MAX_MEDIA_TYPE_CHARS,
        pattern=MEDIA_TYPE_PATTERN,
        description="A paper must be text or LaTeX, e.g. text/markdown or application/x-latex.",
    )
    origin: str | None = Field(
        default=None, min_length=1, max_length=MAX_ORIGIN_CHARS, description="Where it came from."
    )


class ImportedDocument(Body):
    source_id: UUID
    stream_id: UUID
    """Run id of the problem register; read its events under ``/runs/{stream_id}/events``."""
    event_id: UUID
    document: ArtifactRef


class SectionInfo(Body):
    index: int
    level: int
    heading: str
    """One plain line; the document is untrusted."""
    start: int
    end: int
    """Character range in the decoded document; ``end`` is exclusive."""


class SourceDetail(Body):
    source_id: UUID
    kind: DocumentKind
    title: str
    media_type: str
    origin: str | None
    document: ArtifactRef
    sections: list[SectionInfo] | None
    """The sections of a paper; ``None`` for a dataset or a simulation model."""


class ImportSectionRequest(Body):
    """Body of ``POST /sources/{id}/problems``."""

    section: int = Field(ge=0, description="Index of the section from ``GET /sources/{id}``.")


class ImportedSection(ImportedProblem):
    source: str
    """Reference to the document and the character range of the section."""


_DomainTerm = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2_000)
]


class FidelityReviewRequest(Body):
    """Body of ``POST /problems/{id}/fidelity-reviews``: a person's answers, never a statement."""

    checklist: dict[FidelityItem, StrictBool] = Field(
        description="Answer to every checklist item; only all true approves the statement."
    )
    notes: str | None = Field(
        default=None, min_length=1, max_length=10_000, description="Required for a rejection."
    )
    scope: list[_DomainTerm] | None = Field(
        default=None,
        max_length=50,
        description="Restrictions of the domain beyond the statement; only with an approval. "
        "Omitted keeps the recorded ones, [] removes them.",
    )
    exceptions: list[_DomainTerm] | None = Field(
        default=None, max_length=50, description="Excluded cases; same rules as scope."
    )


class ReviewedStatement(Body):
    problem_id: UUID
    fidelity_review_id: UUID
    approved: bool
    """Whether ``POST /runs`` now accepts the problem."""
    statement_hash: str
    lean_code: str
    """The reviewed statement, as archived at the import."""


class GoldenSuiteRequest(Body):
    """Body of ``POST /golden-suite/runs``; without ``task_ids`` every task runs."""

    task_ids: list[str] | None = Field(default=None, min_length=1)
    samples: int = Field(default=1, ge=1, le=10)
    ks: list[Annotated[int, Field(ge=1)]] = Field(
        default=[1], min_length=1, description="The k of Pass@k, each at least 1."
    )
    model_calls: int = Field(default=4, ge=1, le=MAX_RUN_MODEL_CALLS)
    runtime_seconds: int = Field(default=300, ge=1, le=MAX_RUN_RUNTIME_SECONDS)
