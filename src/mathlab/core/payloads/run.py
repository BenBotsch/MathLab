"""Payloads of the run (start, budget, quotas, pause, end, follow-up work) and of
configuration changes."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from mathlab.core.payloads.base import Payload
from mathlab.core.primitives import ArtifactRef, JsonObject
from mathlab.core.profile import ProfileRef
from mathlab.core.run import AgentQuota, OperatingMode, RunStatus, StopReason
from mathlab.core.status import VerificationStatus


class QuotaExceeded(Payload):
    """A quota was reached; the orchestrator stops the run or the agent (F-24.06; ARCH §21).

    ``scope`` is ``RUN`` or ``AGENT``; for ``AGENT`` the agent and its execution are named.
    ``resource`` is ``model_calls``, ``tokens``, ``cost``, ``cpu_seconds``, ``gpu_seconds`` or
    ``runtime_seconds``. ``used`` is the consumption when the stop was decided.
    """

    scope: Literal["RUN", "AGENT"]
    resource: str = Field(min_length=1)
    limit: float = Field(ge=0)
    used: float = Field(ge=0)
    agent_id: str | None = Field(default=None, min_length=1)
    execution_id: UUID | None = None


class BudgetUpdated(Payload):
    """Consumed budget so far (ADR-0003), or a change of the limits (F-08.04).

    ``branch_id`` names the search branch the update belongs to, ``None`` for the whole run.
    ``limits`` holds the new limits after a change, ``reason`` the rule that caused it. Both
    are ``None`` for a plain consumption update, so earlier payloads stay valid.
    """

    model_calls_used: int = Field(ge=0)
    tokens_used: int | None = Field(default=None, ge=0)
    runtime_seconds_used: float = Field(ge=0)
    branch_id: UUID | None = None
    limits: JsonObject | None = None
    reason: str | None = Field(default=None, min_length=1)


class RunFork(BaseModel):
    """Provenance of a run forked from a historical state of another run (UI §9.3; F-19.08).

    ``sequence`` is the last event of ``run_id`` the fork starts from; ``None`` marks a re-run
    with the same configuration from the start. The source run stays as it is.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: UUID
    sequence: int | None = Field(default=None, ge=1)


class RunCreated(Payload):
    """First event of a run: what it works on and under which limits (F-14.18).

    ``title`` names the problem for people, e.g. the golden task id. The statement fields are
    those of the confirmed formal target, so the run header needs no other source. They are
    ``None`` together for a run that takes a problem in (Workflow A, F-22.10): it looks for the
    formal statement, so there is no confirmed one yet.
    """

    problem_id: UUID
    title: str = Field(min_length=1)
    mode: OperatingMode
    max_model_calls: int = Field(ge=0)
    max_tokens: int | None = Field(default=None, ge=0)
    max_runtime_seconds: int = Field(ge=1)
    natural_statement: str | None = None
    statement_id: UUID | None = None
    statement_hash: str | None = Field(default=None, min_length=1)
    lean_code: str | None = Field(default=None, min_length=1)
    latex: str | None = Field(default=None, min_length=1)
    """Optional LaTeX rendering of the target statement (ADR-0008); not part of the hash."""
    profile: ProfileRef | None = None
    """Agent and model profile version the run uses (F-07.15); ``None`` for runs without one."""
    forked_from: RunFork | None = None
    """Source run and sequence of a fork or re-run (F-19.08); ``None`` for a new run."""
    max_cost: float | None = Field(default=None, ge=0)
    """Run quotas of F-24.06 set at the start (F-24.10); ``None`` is unlimited."""
    max_cpu_seconds: float | None = Field(default=None, ge=0)
    max_gpu_seconds: float | None = Field(default=None, ge=0)
    agent_quota: AgentQuota | None = None
    started_by: str | None = Field(default=None, min_length=1)
    """Principal who started the run; user quotas sum over it (F-24.10)."""
    project: str | None = Field(default=None, min_length=1)
    """Name of the research project the run belongs to (ADR-0014); ``None`` if not given."""
    post_processes: UUID | None = None
    """Ended run this run post-processes (Workflow D, F-22.11); the statement is that run's."""

    @model_validator(mode="after")
    def _whole_statement(self) -> "RunCreated":
        given = {v is not None for v in (self.statement_id, self.statement_hash, self.lean_code)}
        if len(given) != 1:
            raise ValueError("statement_id, statement_hash and lean_code belong together")
        return self


class RunStartRejected(Payload):
    """A run start was refused because it would exceed a user quota (F-24.10; ARCH §21).

    ``reserved`` is the sum the user's earlier runs reserved; ``requested`` is the new run's
    limit, ``None`` if it sets none for a resource the quota covers. No run was created.
    """

    title: str = Field(min_length=1)
    resource: Literal["cost", "tokens", "runtime_seconds"]
    limit: float = Field(ge=0)
    reserved: float = Field(ge=0)
    requested: float | None = Field(default=None, ge=0)
    reason: str = Field(min_length=1)
    started_by: str = Field(min_length=1)
    started_by_role: str = Field(min_length=1)


class RunPaused(Payload):
    """The run was paused."""

    reason: str | None = None


class RunResumed(Payload):
    """A paused run continues (F-07.03)."""


TERMINAL_RUN_STATUSES = frozenset({RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED})


class RunCompleted(Payload):
    """The run ended in a terminal status; ``stop_reason`` says why (F-08.04)."""

    final_status: RunStatus
    stop_reason: StopReason | None = None

    @field_validator("final_status")
    @classmethod
    def _terminal(cls, value: RunStatus) -> RunStatus:
        if value not in TERMINAL_RUN_STATUSES:
            raise ValueError(f"{value.name} is not a terminal run status")
        return value


class AttemptAlternative(BaseModel):
    """One attempt of a run as compared by Workflow D (ARCH §7.4 step 2; F-09.06).

    The dimensions stay separate: correctness (checker status and step counts), length (steps),
    compute cost (model calls, tokens, duration) and method. There is no total score.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    attempt_id: UUID
    method: str | None
    """Strategy ID of the attempt; ``None`` if no strategy was selected."""
    verification_status: VerificationStatus
    valid_steps: int = Field(ge=0)
    invalid_steps: int = Field(ge=0)
    steps: int = Field(ge=0)
    """Proposed proof steps of the attempt."""
    model_calls: int | None = Field(default=None, ge=0)
    tokens: int | None = Field(default=None, ge=0)
    duration_ms: int | None = Field(default=None, ge=0)


class RunPostprocessed(Payload):
    """Workflow D ran after the end of the run (ARCH §7.4; F-09.06).

    One field per step: (1) final status and metrics, (2) attempts as alternatives,
    (3) knowledge graph entries, (4) failed attempts kept as negative evidence, (5) attempts
    marked as replay data and (6) the requested proof report. Steps 3 and 5 write their own
    events (``knowledge.updated``, ``replay.data.marked``); this event lists their IDs.
    ``knowledge_failed`` marks an ingestion that raised; the other steps still ran.
    """

    final_status: RunStatus | None
    """Status of ``run.completed``; ``None`` if the run has not ended."""
    metrics: JsonObject
    """``RunMetrics`` of the run (F-09.05) as JSON."""
    alternatives: list[AttemptAlternative]
    knowledge_entry_ids: list[UUID]
    knowledge_skipped: list[UUID]
    knowledge_failed: bool = False
    negative_evidence: list[UUID]
    """Finished attempts without a checked proof (F-09.04)."""
    replay_marked: list[UUID]
    """Attempts marked in this run of Workflow D (F-12.08)."""
    report: Literal["REQUESTED"] = "REQUESTED"
    """The proof report (F-13.04) is requested; it is produced outside this workflow."""


class _StepResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class MetricsResult(_StepResult):
    """Final status and ``RunMetrics`` of the source run (step 1)."""

    step: Literal["metrics"]
    final_status: RunStatus | None
    metrics: JsonObject


class ComparisonResult(_StepResult):
    """The attempts of the source run side by side, without a total score (step 2)."""

    step: Literal["compare"]
    alternatives: list[AttemptAlternative]


class KnowledgeResult(_StepResult):
    """Entries of the knowledge graph the source run backs, new ones and earlier ones (step 3)."""

    step: Literal["knowledge"]
    entry_ids: list[UUID]
    skipped: list[UUID]
    """Verified results without an archived proof, which the graph does not take."""


class FailuresResult(_StepResult):
    """Failed attempts of the source run, kept as negative evidence with its context (step 4)."""

    step: Literal["failures"]
    attempt_ids: list[UUID]


class ReplayResult(_StepResult):
    """Attempts marked as replay data by this step and before it (step 5)."""

    step: Literal["replay"]
    marked: list[UUID]
    already_marked: list[UUID]


class ReportResult(_StepResult):
    """The latest proof report of the source run (step 6); no ID if it has no checked proof."""

    step: Literal["report"]
    created: bool
    """``False`` if the latest version already says the same, or there is nothing to report."""
    report_id: UUID | None = None
    version: int | None = Field(default=None, ge=1)
    complete: bool | None = None
    """As in ``report.created``: ``False`` if a proof has no derivation."""


class DerivedLemma(_StepResult):
    """A lemma candidate from a verified proof; its own check decides whether it holds."""

    lemma_id: UUID
    """Its ``lemma.discovered`` and, once checked, its ``lemma.verified`` in the same run."""
    name: str = Field(min_length=1)
    lean_code: str = Field(min_length=1)
    statement_hash: str = Field(min_length=1)
    origin_verification_result_id: UUID
    """The accepted check of the proof it was taken from."""
    origin_entry_id: UUID
    """The entry of the knowledge graph that this proof belongs to."""


class PassedOverHave(_StepResult):
    """A ``have`` of a proof that gives no lemma, with the reason."""

    name: str
    reason: str = Field(min_length=1)


class UnreadProof(_StepResult):
    """A verified proof of the source run no lemmas were taken from."""

    verification_result_id: UUID
    reason: Literal["NO_ARCHIVE", "ARCHIVE_UNREADABLE", "EXTRACTION_FAILED", "LIMIT"]


class LemmasResult(_StepResult):
    """General lemmas found in the verified proofs of the source run; none is checked (F-25.08)."""

    step: Literal["lemmas"]
    proofs: int = Field(ge=0)
    """Verified proofs of the source run."""
    lemmas: list[DerivedLemma]
    passed_over: list[PassedOverHave]
    omitted: int = Field(ge=0)
    """Candidates beyond the limits."""
    unread: list[UnreadProof]


type PostprocessingResult = Annotated[
    MetricsResult
    | ComparisonResult
    | KnowledgeResult
    | FailuresResult
    | ReplayResult
    | ReportResult
    | LemmasResult,
    Field(discriminator="step"),
]


class RunPostprocessingRecorded(Payload):
    """A step of a Workflow D run finished its work on ``source_run_id`` (ARCH §7.4; F-22.11).

    The event belongs to the run that executes the workflow. ``run.postprocessed`` is the record
    of the automatic post-processing and stands in the source run itself.
    """

    source_run_id: UUID
    result: PostprocessingResult


class RunKnowledgeIngested(Payload):
    """A later start repeated the knowledge ingestion of a run successfully (F-10.20).

    Follows a ``run.postprocessed`` with ``knowledge_failed``, which stays as it is.
    """

    knowledge_entry_ids: list[UUID]
    knowledge_skipped: list[UUID]


class ReportCreated(Payload):
    """A new version of the proof report was stored (UI §13.4; F-13.04).

    The report itself is the immutable JSON artifact; a correction is a new version that names its
    predecessor. The report describes the checks of ``verification_result_ids`` and is no check.
    """

    report_id: UUID
    version: int = Field(ge=1)
    artifact: ArtifactRef
    previous_report_id: UUID | None = None
    covered_sequence: int = Field(ge=1)
    """Last event of the run the report covers."""
    verification_result_ids: tuple[UUID, ...] = Field(min_length=1)
    complete: bool
    """``False`` if a proof has no derivation, e.g. because Lean was unavailable."""


class ConfigurationChanged(Payload):
    """A new version of a system configuration was saved (F-15.12, UI §2.1).

    ``changed_by`` and ``changed_by_role`` name the principal the rights check ran for. The
    event carries only name, version and content hash; the content lives in the versioned store,
    so a configuration never puts a secret into the event log.
    """

    kind: Literal["PROFILE"]
    name: str = Field(min_length=1)
    version: int = Field(ge=1)
    content_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    previous_version: int | None = Field(default=None, ge=1)
    changed_by: str = Field(min_length=1)
    changed_by_role: str = Field(min_length=1)
