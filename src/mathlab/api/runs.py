"""Starting runs and the golden suite (ARCH §18.3, §19; F-14.12).

* ``POST /runs`` starts one attempt on a task of the golden list or on an imported problem with a
  confirmed target (F-14.27) inside the server process and answers ``202`` with the run id once
  ``run.created`` is stored, so the run is readable at once; if it cannot be stored, the answer is
  ``503`` and no run starts (F-14.26). The run executes in the background on the server's event loop
  (ADR-0004). Its events go through the research event bus, so ``/runs/{id}/stream`` shows them live
  and the read endpoints see them. While it executes, the run is registered as a controller of the
  ``CommandService``, so ``/runs/{id}/commands`` can pause and stop it. When the run has ended,
  whatever its final status, the launcher calls ``on_run_end`` with the run id in a worker thread;
  the server ingests the run into the knowledge graph there (F-10.13). ``wait`` returns only after
  that call. With ``proposals_only`` the run asks no model and stays open until a proposal is
  verified, its time limit is reached or a person stops it. If their engines are configured and the
  target is in the fragment of ``mathlab.problems.target_conjecture``, the Symbolic and the
  Experimental Agent get one task each next to the search (F-07.20), and so do the Conjecture
  Generator and, with the SMT and the numeric engine, the Counterexample Generator (F-07.22). They
  add evidence, conjectures and open counterexamples only, and their failure does not fail the run.
  Unless the run is ``proposals_only``, the Conjecture Generator also asks the model once for
  conjectures; that call counts against the run's model call limit, which is raised by it (F-07.23).
  With ``studies`` the client also asks for parameter studies and calculations, which the
  Experimental and the Symbolic Agent carry out next to the search (F-07.21). A study names a kind
  and numbers or a formula, bound to the run's own target; a missing engine refuses the request with
  ``503`` before any event. A fork does not repeat them.
* ``POST /runs/{id}/proposals`` takes a proof proposal from an outside agent such as Claude
  Code (ADR-0003, F-07.16). The body holds the proof text only. The server writes
  ``proof.step.proposed`` with the caller's provenance, checks the proof against the run's own
  confirmed target and appends the checker's verdict. The caller can neither name another
  target nor set a status.
* ``POST /problems`` imports a problem as text, LaTeX or Lean (F-03.01, F-07.18). The original
  goes to the artifact store and ``problem.created`` with the caller's provenance to the
  register stream ``PROBLEM_STREAM_ID``. An import confirms no target statement; the fidelity
  check stays with a person.
* ``POST /sources`` archives a paper, dataset or simulation model byte for byte and writes
  ``source.imported`` with the caller's provenance to the register stream (F-03.09, F-14.28).
  ``GET /sources/{id}`` shows kind, title, origin and, for a paper, its sections.
  ``POST /sources/{id}/problems`` makes one section a problem like ``POST /problems`` does, with
  a reference to the document and the character range. All of it comes from outside: title,
  origin and headings are reduced to one plain line, and nothing in a document is read as an
  instruction. A PDF is not read (F-03.15).
* ``POST /problems/{id}/fidelity-reviews`` records a person's fidelity check of an imported Lean
  problem (F-03.05, F-14.27). An approval confirms the archived statement as target. The body
  holds checklist and notes only; the reviewer is the caller's principal. The API has no
  authentication yet, so it cannot tell a person from a program here; the MCP server offers no
  tool for it.
* ``POST /golden-suite/runs`` runs the golden suite (F-11.03) in a worker thread and answers with
  its ``SuiteResult`` once it is done.

The client chooses task or problem, budget, the studies and the project name only. The target
statement comes from the golden list or from the archived original a person confirmed, never from
the start request, and the agents run in ``BLIND_REDISCOVERY``. The server's verification backend
alone decides ``VERIFIED``.
"""

import asyncio
import base64
import contextlib
import json
import logging
from collections import OrderedDict
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Annotated, Literal, Self
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    ValidationError,
    model_validator,
)

from mathlab.access import (
    MAX_RUN_MODEL_CALLS,
    MAX_RUN_RUNTIME_SECONDS,
    AccessDeniedError,
    Principal,
    Right,
    authorize,
)
from mathlab.agents.conjecture_generator import ConjectureAgent
from mathlab.agents.counterexample_generator import CounterexampleAgent
from mathlab.agents.experimental_agent import ExperimentalAgent
from mathlab.agents.symbolic_agent import SymbolicAgent
from mathlab.agents.tactic_generator import fingerprint
from mathlab.api.errors import ApiError, ErrorType
from mathlab.api.principal import current_principal
from mathlab.api.studies import MAX_STUDIES, AnyStudy, CalculationStudy, Study, task_input
from mathlab.benchmarks.golden_suite import (
    SEARCH_AGENT,
    SuiteResult,
    confirm_task,
    prepare_run,
    run_suite,
)
from mathlab.bus import DeferredSink, EventWriteError, ResearchEventBus
from mathlab.configuration import save_profile
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.contracts import (
    EngineUnavailableError,
    RequestContext,
    SimulationEngine,
    SymbolicEngine,
    VerifyRequest,
)
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    Payload,
    ProofAttemptStarted,
    ProofStepProposed,
    RunCompleted,
    RunCreated,
    RunFork,
    SymbolicCalculationCompleted,
    SymbolicReconstructionCompleted,
)
from mathlab.core.event_versions import current_version
from mathlab.core.fidelity import FidelityError, FidelityItem
from mathlab.core.primitives import ArtifactRef, JsonObject
from mathlab.core.profile import AgentProfile, ProfileRef
from mathlab.core.run import (
    AgentQuota,
    OperatingMode,
    Run,
    RunBudget,
    RunStatus,
    StopReason,
)
from mathlab.core.status import VerificationStatus
from mathlab.core.target import ConfirmedStatement
from mathlab.core.tracing import bound_trace
from mathlab.engines.lean_check import TOOLCHAIN, LeanChecker
from mathlab.engines.obligations import (
    ObligationKind,
    ProofObligation,
    check_obligation,
    completed_proof,
)
from mathlab.engines.smt_engine import SmtEngine
from mathlab.engines.verification_cache import CachedChecker, Dependencies, VerificationCache
from mathlab.knowledge.knowledge_reuse import TargetLemmas, blind_reuse
from mathlab.knowledge.premise_index import PremiseSource
from mathlab.knowledge.retrieval import KnowledgeSource, SemanticSearch
from mathlab.model_adapter import ModelAdapter
from mathlab.ops.user_quota import UserQuota, check_user_quota, record_rejection
from mathlab.orchestrator import Agent, AgentTask, Orchestrator
from mathlab.problems.golden import GoldenList, GoldenTask, load_golden
from mathlab.problems.problem_classifier import CLASSIFIED, RuleClassifier, classified
from mathlab.problems.problem_import import (
    PROBLEM_STREAM_ID,
    ImportResult,
    InputFormat,
    ProblemInput,
    import_problem,
)
from mathlab.problems.problem_targets import (
    NotATargetError,
    RegisteredStatement,
    UnknownProblemError,
    confirmed_target,
    is_registered,
    registered_statement,
    review_statement,
)
from mathlab.problems.problem_variants import ProblemVariantProjection
from mathlab.problems.source_import import (
    MAX_DOCUMENT_BYTES,
    MAX_MEDIA_TYPE_CHARS,
    MAX_ORIGIN_CHARS,
    MAX_TITLE_CHARS,
    MEDIA_TYPE_PATTERN,
    DocumentKind,
    ImportedSource,
    Section,
    SourceConflictError,
    SourceInput,
    document_text,
    import_section,
    import_source,
    imported_sources,
    paper_format,
    sections,
)
from mathlab.problems.target_conjecture import conjecture_from_target
from mathlab.proofs.lemmas import LemmaTargets
from mathlab.proofs.reconstruction import reconstruct_calculation
from mathlab.proposal_run import PROPOSAL_WAITER, ProposalWaiter
from mathlab.search.parallel_candidates import ParallelConfig
from mathlab.search.run_fork import ForkState, VerifiedPrefixError, fork_state
from mathlab.search_budget import SearchBudgetController, SearchLimits
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.events import EventDraft
from mathlab.storage.profiles import ProfileStore, ProfileVersion
from mathlab.untrusted import one_line

PROPOSAL_AGENT = "claude-code"
"""Provenance of proposals over the API: an outside agent without special rights."""
VERIFICATION_AGENT = "verification-backend"
"""Writer of the checker's verdict on a proposal."""
PROPOSAL_TIMEOUT_SECONDS = 300.0
RECONSTRUCTION_TIMEOUT_SECONDS = 300.0
"""Limit per tactic; the run's own time limit applies as well."""
SYMBOLIC_AGENT = "symbolic-agent"
EXPERIMENTAL_AGENT = "experimental-agent"
CONJECTURE_AGENT = "conjecture-generator"
COUNTEREXAMPLE_AGENT = "counterexample-generator"
MODEL_CALLS_OF_GENERATOR = 1
"""Model calls of the Conjecture Generator in a run; the run limit rises by this much (F-07.23)."""
COMPUTATION_TIMEOUT_SECONDS = 120.0
"""Longest time of a computing agent; at most half the run's time, so it never uses it up."""
DEFAULT_ENDED_RUNS = 1024
"""Ended runs whose target the launcher keeps, so proposals to them can still be checked."""

TargetLookup = Callable[[UUID], ConfirmedStatement | None]

log = logging.getLogger(__name__)


def requested_model_calls(limit: int, events: Iterable[EventEnvelope]) -> int:
    """The ``model_calls`` a run with ``max_model_calls`` of ``limit`` was started with, at least 1.

    The run limit in ``run.created`` lies above the request: ``prepare_run`` adds one call for
    the check of the last proposal, and the Conjecture Generator one more (F-07.23). The first
    attempt of the search records the request itself in its budget, so a fork takes it from
    there and does not drift upwards by one call per generation. Without that event (the run
    ended before its search began) the limit minus the call of ``prepare_run`` is the best
    estimate; it may exceed the request by the call of the generator.
    """
    for event in events:
        if event.type != "proof.attempt.started":
            continue
        try:
            started = ProofAttemptStarted.model_validate_json(json.dumps(event.payload))
        except ValidationError:
            break
        return max(started.setup.budget.model_calls, 1)
    return max(limit - 1, 1)


class _Body(BaseModel):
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


class StartRunRequest(_Body):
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


class ForkRunRequest(_Body):
    """Body of ``POST /runs/{id}/fork``; without a value the source run's limit applies."""

    sequence: int | None = Field(
        default=None, ge=1, description="Last source event of the fork; empty for a re-run."
    )
    model_calls: int | None = Field(default=None, ge=1, le=MAX_RUN_MODEL_CALLS)
    runtime_seconds: int | None = Field(default=None, ge=1, le=MAX_RUN_RUNTIME_SECONDS)


class StartedRun(_Body):
    run_id: UUID
    problem_id: UUID
    statement_id: UUID
    golden_task_id: str
    """Empty for a run on an imported problem; API v1 promises a string here."""


class ProposalRequest(_Body):
    """Body of ``POST /runs/{id}/proposals``: only the proof, never a target or a status."""

    proof: str = Field(min_length=1, max_length=100_000, description="Lean proof, e.g. `by simp`.")


class ProposalResult(_Body):
    step_id: UUID
    status: VerificationStatus
    """Verdict of the verification backend, ``VERIFIED`` or ``REJECTED``."""
    event_type: str
    """Type of the verdict event appended to the run."""


class ImportProblemRequest(_Body):
    """Body of ``POST /problems``: the input only, never a confirmed target or a status."""

    format: Literal["TEXT", "LATEX", "LEAN"]
    content: str = Field(min_length=1, max_length=100_000, description="Kept byte for byte.")
    title: str = Field(min_length=1, max_length=500)
    informal_statement: str | None = Field(
        default=None, min_length=1, max_length=100_000, description="Required for LEAN."
    )
    source: str | None = Field(default=None, min_length=1, max_length=2_000)


class ImportedProblem(_Body):
    problem_id: UUID
    stream_id: UUID
    """Run id of the problem register; read its events under ``/runs/{stream_id}/events``."""
    event_id: UUID
    original: ArtifactRef


_MAX_BASE64_CHARS = 4 * ((MAX_DOCUMENT_BYTES + 2) // 3)
_MAX_HEADING_SHOWN = 200


class ImportSourceRequest(_Body):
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


class ImportedDocument(_Body):
    source_id: UUID
    stream_id: UUID
    """Run id of the problem register; read its events under ``/runs/{stream_id}/events``."""
    event_id: UUID
    document: ArtifactRef


class SectionInfo(_Body):
    index: int
    level: int
    heading: str
    """One plain line; the document is untrusted."""
    start: int
    end: int
    """Character range in the decoded document; ``end`` is exclusive."""


class SourceDetail(_Body):
    source_id: UUID
    kind: DocumentKind
    title: str
    media_type: str
    origin: str | None
    document: ArtifactRef
    sections: list[SectionInfo] | None
    """The sections of a paper; ``None`` for a dataset or a simulation model."""


class ImportSectionRequest(_Body):
    """Body of ``POST /sources/{id}/problems``."""

    section: int = Field(ge=0, description="Index of the section from ``GET /sources/{id}``.")


class ImportedSection(ImportedProblem):
    source: str
    """Reference to the document and the character range of the section."""


class FidelityReviewRequest(_Body):
    """Body of ``POST /problems/{id}/fidelity-reviews``: a person's answers, never a statement."""

    checklist: dict[FidelityItem, StrictBool] = Field(
        description="Answer to every checklist item; only all true approves the statement."
    )
    notes: str | None = Field(
        default=None, min_length=1, max_length=10_000, description="Required for a rejection."
    )


class ReviewedStatement(_Body):
    problem_id: UUID
    fidelity_review_id: UUID
    approved: bool
    """Whether ``POST /runs`` now accepts the problem."""
    statement_hash: str
    lean_code: str
    """The reviewed statement, as archived at the import."""


class GoldenSuiteRequest(_Body):
    """Body of ``POST /golden-suite/runs``; without ``task_ids`` every task runs."""

    task_ids: list[str] | None = Field(default=None, min_length=1)
    samples: int = Field(default=1, ge=1, le=10)
    ks: list[Annotated[int, Field(ge=1)]] = Field(
        default=[1], min_length=1, description="The k of Pass@k, each at least 1."
    )
    model_calls: int = Field(default=4, ge=1, le=MAX_RUN_MODEL_CALLS)
    runtime_seconds: int = Field(default=300, ge=1, le=MAX_RUN_RUNTIME_SECONDS)


class RunLauncher:
    """Starts attempts on golden tasks and keeps the executing ones as run controllers.

    Args:
        bus: Event bus the runs write to; it persists in the event store.
        checker: Builds the Lean checker from the lookup of confirmed targets.
        model: Model adapter for a task, fresh per run; ``None`` stands for an imported problem.
        artifacts: Archive of the verification checks.
        model_name: Model the search agent asks.
        golden: Golden list the tasks come from.
        clock: Creation time of runs and statements.
        control_timeout: Deadline for agents to follow pause and stop.
        investigators: Model profile to agent for ``branch.investigate`` (F-20.04); by default
            the profile ``default`` names the run's search agent.
        on_run_end: Called with the run id after a run started here has ended; it must not
            raise, see ``mathlab.post_run.post_process_on_end``.
        on_late_proof: Called with the run id when a proposal proves the target after
            ``on_run_end`` has started, so that the proof still reaches the knowledge graph
            (F-10.29) and the proof report (F-13.13). It is called after ``on_run_end`` has
            finished and must not raise.
        cache: Verification cache and current dependencies; with it a proposal already checked
            under the same versions is answered from the cache (F-04.17).
        profile: Profile version every run started here references in ``run.created`` (F-07.15).
        parallel: Parallel candidates of the search agent in every run (F-08.16).
        history: Stored events of a run; ``fork`` reads the source run from it (F-19.08), and
            imported problems and their reviews are read from it (F-14.27).
        user_quota: Quota of a person over all runs they started (F-24.10); ``None`` or a
            missing quota means unlimited.
        run_ids: Ids of the stored runs; with ``history`` the user quota counts runs started
            before this launcher existed.
        profiles: Profile store and name of the system configuration (F-15.12). Every run start
            references the latest version of that name, so a change applies only to new runs;
            without a stored version ``profile`` is used.
        symbolic: CAS and SMT engine of the Symbolic Agent; ``None`` runs without it (F-07.20).
            Its SMT engine and ``numeric`` together serve the Counterexample Generator (F-07.22).
        numeric: Engine of the Experimental Agent; ``None`` runs without it (F-07.20).
            Without ``symbolic`` and ``numeric`` a run starts without any computing agent, also
            without the Conjecture Generator, which needs no engine itself (F-07.22). With a
            model the generator also asks it for conjectures (F-07.23).
        knowledge: Verified results of earlier runs; the search agent reuses their lemmas,
            filtered for ``BLIND_REDISCOVERY`` as ADR-0013 requires (F-10.22). ``None`` runs
            without them.
        semantic: Semantic retrieval stage for ``knowledge`` (F-10.19); ``None`` runs without it.
        premises: Source of the Mathlib premise index; each run takes the index available at
            its start, the search agent lists fitting premises in its prompts (F-10.24).
            ``None``, or a source still building, runs without them.
    """

    def __init__(
        self,
        bus: ResearchEventBus,
        checker: Callable[[TargetLookup], LeanChecker],
        model: Callable[[GoldenTask | None], ModelAdapter],
        artifacts: ArtifactStore,
        *,
        model_name: str,
        golden: GoldenList | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        control_timeout: float = 5.0,
        investigators: Mapping[str, str] | None = None,
        on_run_end: Callable[[UUID], None] | None = None,
        on_late_proof: Callable[[UUID], None] | None = None,
        cache: tuple[VerificationCache, Dependencies] | None = None,
        profile: ProfileRef | None = None,
        parallel: ParallelConfig | None = None,
        history: Callable[[UUID], list[EventEnvelope]] | None = None,
        profiles: tuple[ProfileStore, str] | None = None,
        user_quota: Callable[[Principal], UserQuota | None] | None = None,
        run_ids: Callable[[], Iterable[UUID]] | None = None,
        ended_runs: int = DEFAULT_ENDED_RUNS,
        symbolic: tuple[SymbolicEngine, SmtEngine] | None = None,
        numeric: SimulationEngine | None = None,
        knowledge: KnowledgeSource | None = None,
        semantic: SemanticSearch | None = None,
        premises: PremiseSource | None = None,
    ) -> None:
        if ended_runs < 0:
            raise ValueError("ended_runs must not be negative")
        self._ended_runs = ended_runs
        self._symbolic = symbolic
        self._numeric = numeric
        self._knowledge = knowledge
        self._semantic = semantic
        self._premises = premises
        self._ended: OrderedDict[UUID, None] = OrderedDict()
        """Ended runs whose target and attempt are still held for proposals, oldest first."""
        self._user_quota = user_quota
        self._run_ids = run_ids
        self._created: dict[UUID, RunCreated] = {}
        """``run.created`` of every run started here, also while it is being stored."""
        self.profiles = profiles
        """Store and name of the configured profile; the configuration endpoints use it."""
        self._bus = bus
        self._history = history
        self._parallel = parallel
        self._on_run_end = on_run_end
        self._on_late_proof = on_late_proof
        self._end_hooks: dict[UUID, bool] = {}
        """Runs whose end hook has not finished; ``True`` while it runs."""
        self._late_proofs: set[UUID] = set()
        """Runs a proposal proved while their end hook ran; it may have missed the proof."""
        self._investigators = dict(
            {"default": SEARCH_AGENT} if investigators is None else investigators
        )
        self._control_timeout = control_timeout
        self._targets: dict[UUID, ConfirmedStatement] = {}

        def cached(targets: TargetLookup) -> LeanChecker | CachedChecker:
            plain = checker(targets)
            return plain if cache is None else CachedChecker(plain, artifacts, *cache, clock=clock)

        # Search, lemmas, proposals and the golden suite share one cache (F-04.17, F-04.18).
        self._checker_factory = cached
        self._checker = cached(self._targets.get)
        # Lemma obligations get their own checker that knows only lemma targets (F-08.14).
        self._lemmas = LemmaTargets(TOOLCHAIN)
        self._lemma_checker = cached(self._lemmas.get)
        self._model = model
        self._artifacts = artifacts
        self._model_name = model_name
        self._profile = profile
        self._golden = golden or load_golden()
        self._clock = clock
        self.controllers: dict[UUID, Orchestrator] = {}
        """Executing runs; pass this mapping to the ``CommandService``."""
        self._tasks: dict[UUID, asyncio.Task[object]] = {}
        self._runs: dict[UUID, tuple[ConfirmedStatement, UUID]] = {}
        """Target and attempt of executing and recently ended runs; proposals check against them."""
        self._waiters: dict[UUID, ProposalWaiter] = {}
        """Waiting agents of the executing proposals-only runs."""

    def _runs_of(self, name: str) -> list[RunCreated]:
        """``run.created`` of every run ``name`` started, stored or started here."""
        found = dict(self._created)
        if self._run_ids is not None and self._history is not None:
            for run_id in self._run_ids():
                if run_id in found:
                    continue
                created = next((e for e in self._history(run_id) if e.type == "run.created"), None)
                if created is not None:
                    found[run_id] = RunCreated.model_validate_json(json.dumps(created.payload))
        return [c for c in found.values() if c.started_by == name]

    def _run_created(self, run_id: UUID) -> RunCreated | None:
        """``run.created`` of ``run_id``; ``None`` if unknown."""
        created = self._created.get(run_id)
        if created is not None or self._history is None:
            return created
        event = next((e for e in self._history(run_id) if e.type == "run.created"), None)
        return None if event is None else RunCreated.model_validate_json(json.dumps(event.payload))

    def _reuse(self, target: ConfirmedStatement) -> TargetLemmas | None:
        """Lemmas a run on ``target`` may reuse (ADR-0013; F-10.22).

        A run on the same statement counts as a run on the target's problem, whatever problem id
        it got: a golden task gets a new one at every start (F-10.23).
        """
        if self._knowledge is None:
            return None

        def run_problem(run_id: UUID) -> UUID | None:
            created = self._run_created(run_id)
            if created is None:
                return None
            if created.statement_hash == target.statement_hash:
                return target.problem_id
            return created.problem_id

        variants = ProblemVariantProjection()
        if self._history is not None:
            for event in self._history(PROBLEM_STREAM_ID):
                variants.apply(event)
        return blind_reuse(
            self._knowledge,
            self._artifacts,
            target,
            run_problem=run_problem,
            variants=variants,
            semantic=self._semantic,
        )

    def _check_user_quota(self, principal: Principal | None, created: RunCreated) -> None:
        """Refuse and audit a start that would exceed the user quota (F-24.10).

        Raises:
            ApiError: ``FORBIDDEN`` with the resource and the reserved amounts.
        """
        if principal is None or self._user_quota is None:
            return
        quota = self._user_quota(principal)
        if quota is None:
            return
        violation = check_user_quota(quota, self._runs_of(principal.name), created)
        if violation is None:
            return
        record_rejection(self._bus, principal, created.title, violation, self._clock())
        raise ApiError(ErrorType.FORBIDDEN, violation.reason)

    def current_profile(self) -> ProfileRef | None:
        """The profile version a run started now references (F-15.12)."""
        if self.profiles is None:
            return self._profile
        store, name = self.profiles
        versions = store.versions(name)
        return versions[-1].ref if versions else self._profile

    def save_profile(
        self, name: str, profile: AgentProfile, principal: Principal
    ) -> tuple[ProfileVersion, bool]:
        """Save a new configuration version with its audit event (F-15.12).

        Raises:
            ApiError: ``UNAVAILABLE`` without a profile store, ``VALIDATION_ERROR`` if the
                profile contains a secret.
        """
        store = self.profile_store()
        try:
            return save_profile(store, self._bus, name, profile, principal, self._clock())
        except ValueError as error:
            raise ApiError(ErrorType.VALIDATION_ERROR, str(error)) from None

    def profile_store(self) -> ProfileStore:
        """The configured profile store.

        Raises:
            ApiError: ``UNAVAILABLE`` if none is configured.
        """
        if self.profiles is None:
            raise ApiError(ErrorType.UNAVAILABLE, "profile store not configured")
        return self.profiles[0]

    def _task(self, task_id: str) -> GoldenTask:
        for task in self._golden.tasks:
            if task.id == task_id:
                return task
        raise ApiError(ErrorType.NOT_FOUND, f"unknown golden task {task_id!r}")

    def _register(self) -> list[EventEnvelope]:
        """Events of the problem register."""
        if self._history is None:
            raise ApiError(ErrorType.UNAVAILABLE, "run history not configured")
        return self._history(PROBLEM_STREAM_ID)

    def _statement(self, register: list[EventEnvelope], problem_id: UUID) -> RegisteredStatement:
        try:
            return registered_statement(register, problem_id, self._artifacts)
        except UnknownProblemError as error:
            raise ApiError(ErrorType.NOT_FOUND, str(error)) from None
        except NotATargetError as error:
            raise ApiError(ErrorType.VALIDATION_ERROR, str(error)) from None

    def review_problem(
        self, problem_id: UUID, request: FidelityReviewRequest, principal: Principal
    ) -> ReviewedStatement:
        """Record the fidelity review ``principal`` made of an imported Lean problem (F-14.27).

        Raises:
            ApiError: ``NOT_FOUND`` for an unknown problem, ``VALIDATION_ERROR`` if its original
                is no Lean theorem signature or the review is incomplete.
        """
        register = self._register()
        statement = self._statement(register, problem_id)
        try:
            review, drafts = review_statement(
                register,
                statement,
                reviewer=principal.name,
                checklist=request.checklist,
                notes=request.notes,
                now=self._clock(),
            )
        except ValueError as error:
            raise ApiError(ErrorType.VALIDATION_ERROR, str(error)) from None
        for draft in drafts:
            self._bus.append(draft)
        return ReviewedStatement(
            problem_id=problem_id,
            fidelity_review_id=review.id,
            approved=review.approved,
            statement_hash=statement.statement_hash,
            lean_code=statement.draft.lean_code,
        )

    def _problem_target(self, problem_id: UUID) -> tuple[ConfirmedStatement, str, str | None]:
        """Confirmed target, title and informal text of an imported problem.

        Raises:
            ApiError: As ``review_problem``, and ``CONFLICT`` without a valid approval.
        """
        register = self._register()
        statement = self._statement(register, problem_id)
        try:
            target = confirmed_target(register, statement)
        except FidelityError as error:
            raise ApiError(ErrorType.CONFLICT, f"problem {problem_id}: {error}") from None
        return target, statement.problem.title, statement.problem.informal_statement

    def _forget_target(self, target: ConfirmedStatement) -> None:
        """Drop ``target`` unless another held run uses it; runs on a problem share its target."""
        if all(held.id != target.id for held, _ in self._runs.values()):
            self._targets.pop(target.id, None)

    async def fork(
        self, source_id: UUID, request: ForkRunRequest, principal: Principal | None = None
    ) -> StartedRun:
        """Start a new run on the source run's task with provenance on source and sequence.

        The new run names ``source_id`` and ``request.sequence`` in ``run.created``. Limits the
        request leaves out and the project name come from the source's ``run.created``. Nothing
        is written to the source run. The search starts afresh on the same confirmed target; it
        does not yet rebuild the source's search state up to ``sequence``.
        """
        if self._history is None:
            raise ApiError(ErrorType.UNAVAILABLE, "run history not configured")
        events = self._history(source_id)
        created = next((e for e in events if e.type == "run.created"), None)
        if created is None:
            raise ApiError(ErrorType.NOT_FOUND, f"run {source_id} has no run.created")
        last = max(e.sequence for e in events)
        if request.sequence is not None and request.sequence > last:
            raise ApiError(
                ErrorType.VALIDATION_ERROR,
                f"sequence {request.sequence} is after the last event {last} of run {source_id}",
            )
        source = RunCreated.model_validate_json(json.dumps(created.payload))
        state = None
        if request.sequence is not None:
            started = next((e for e in events if e.type == "proof.attempt.started"), None)
            attempt = None if started is None else UUID(str(started.payload["attempt_id"]))
            try:
                state = fork_state(events, request.sequence, attempt)
            except VerifiedPrefixError as error:
                raise ApiError(
                    ErrorType.VALIDATION_ERROR,
                    f"run {source_id} {error}; its search ended with an accepted proof",
                ) from error
        imported = is_registered(self._register(), source.problem_id)
        return await self.start(
            StartRunRequest(
                golden_task_id=None if imported else source.title,
                problem_id=source.problem_id if imported else None,
                # Only a proposals-only run has no model calls; a fork may ask for some.
                proposals_only=source.max_model_calls == 0 and request.model_calls is None,
                model_calls=request.model_calls
                or requested_model_calls(source.max_model_calls, events),
                runtime_seconds=request.runtime_seconds or source.max_runtime_seconds,
                max_tokens=source.max_tokens,
                max_cost=source.max_cost,
                max_cpu_seconds=source.max_cpu_seconds,
                max_gpu_seconds=source.max_gpu_seconds,
                agent=source.agent_quota,
                project=source.project,
            ),
            forked_from=RunFork(run_id=source_id, sequence=request.sequence),
            fork=state,
            principal=principal,
        )

    def _computations(
        self,
        title: str,
        target: ConfirmedStatement,
        runtime_seconds: float,
        task: GoldenTask | None,
        studies: Sequence[AnyStudy] = (),
        *,
        ask_model: bool,
    ) -> tuple[dict[str, Agent], list[AgentTask]]:
        """The computing agents with configured engines and one task on ``target`` for each.

        The Conjecture Generator works from its rules and needs no engine, but it belongs to the
        same opt-in: with neither engine configured a run keeps its events as before (F-07.22).
        With ``ask_model`` it also asks the model for conjectures, through an adapter of its own
        so it does not draw on the replies of the search (F-07.23). That is one model call,
        which ``start`` adds to the run's limit (``MODEL_CALLS_OF_GENERATOR``). If that call
        fails the generator keeps its rule conjectures and the run goes on (F-07.24). The
        Counterexample Generator needs the SMT and the numeric engine.

        Every requested study adds a task of its own for the Symbolic or the Experimental Agent,
        also when the target lies outside the fragment of the generators (F-07.21).

        Raises:
            ApiError: ``UNAVAILABLE`` if a study needs an engine that is not configured; the run
                does not start then.
        """
        self._require_engines(studies)
        agents: dict[str, Agent] = {}
        tasks: list[AgentTask] = []
        if self._symbolic is None and self._numeric is None:
            return agents, tasks
        conjecture = conjecture_from_target(target)
        if conjecture is None and not studies:
            log.info("no computing agents for %s: target outside their fragment", title)
            return agents, tasks
        limit = min(COMPUTATION_TIMEOUT_SECONDS, runtime_seconds / 2)

        def add(agent_id: str, agent: Agent, name: str, data: JsonObject) -> None:
            agents[agent_id] = agent
            tasks.append(
                AgentTask(
                    task_id=f"{title}:{name}",
                    agent_id=agent_id,
                    input=data,
                    max_runtime_seconds=limit,
                )
            )

        symbolic = (
            None
            if self._symbolic is None
            else SymbolicAgent(*self._symbolic, timeout_seconds=limit, clock=self._clock)
        )
        experimental = (
            None
            if self._numeric is None
            else ExperimentalAgent(
                self._numeric, store=self._artifacts, timeout_seconds=limit, clock=self._clock
            )
        )
        if conjecture is not None:

            def goal(kind: str) -> JsonObject:
                return {
                    "kind": kind,
                    "goal": conjecture.text,
                    "problem_id": str(target.problem_id),
                    "conjecture": conjecture.model_dump(mode="json"),
                }

            if symbolic is not None:
                add(SYMBOLIC_AGENT, symbolic, "solver", goal("solver"))
            if experimental is not None:
                add(EXPERIMENTAL_AGENT, experimental, "counterexample", goal("counterexample"))
            generator = (
                ConjectureAgent(
                    self._model(task), model_name=self._model_name, timeout_seconds=limit
                )
                if ask_model
                else ConjectureAgent(timeout_seconds=limit)
            )
            add(
                CONJECTURE_AGENT,
                generator,
                "conjectures",
                {
                    "kind": "conjectures",
                    "statement_id": str(target.id),
                    "lean_statement": target.lean_code,
                },
            )
            if self._symbolic is not None and self._numeric is not None:
                refuter = CounterexampleAgent(
                    self._symbolic[1],
                    self._numeric,
                    store=self._artifacts,
                    timeout_seconds=limit,
                    clock=self._clock,
                )
                add(
                    COUNTEREXAMPLE_AGENT,
                    refuter,
                    "refutation",
                    {
                        "kind": "refutation",
                        "problem_id": str(target.problem_id),
                        "conjecture": conjecture.model_dump(mode="json"),
                    },
                )
        else:
            log.info("no generators for %s: target outside their fragment", title)
        for number, study in enumerate(studies, start=1):
            if isinstance(study, CalculationStudy):
                assert symbolic is not None  # checked by _require_engines
                add(SYMBOLIC_AGENT, symbolic, f"study-{number}", task_input(study, target))
            else:
                assert experimental is not None  # checked by _require_engines
                add(EXPERIMENTAL_AGENT, experimental, f"study-{number}", task_input(study, target))
        return agents, tasks

    def _require_engines(self, studies: Iterable[AnyStudy]) -> None:
        """Reject a study whose engine is not configured, before anything is written.

        Raises:
            ApiError: ``UNAVAILABLE`` naming the missing engine.
        """
        for study in studies:
            if isinstance(study, CalculationStudy):
                if self._symbolic is None:
                    raise ApiError(
                        ErrorType.UNAVAILABLE, "a calculation needs the symbolic engine images"
                    )
            elif self._numeric is None:
                raise ApiError(ErrorType.UNAVAILABLE, "a parameter study needs the numeric image")

    async def start(
        self,
        request: StartRunRequest,
        *,
        forked_from: RunFork | None = None,
        fork: ForkState | None = None,
        principal: Principal | None = None,
    ) -> StartedRun:
        """Start an attempt on the requested task or problem; it runs until it ends by itself.

        With ``fork`` the search continues from the source's state (F-19.11). The run quotas of
        the request go into the run budget and ``run.created``; ``principal`` is recorded as
        ``started_by`` and checked against its user quota (F-24.10).

        Raises:
            ApiError: ``FORBIDDEN`` if the start would exceed the user quota, ``CONFLICT`` if no
                person confirmed the problem's statement, ``UNAVAILABLE`` if ``run.created``
                cannot be stored; the run then does not start.
        """
        task: GoldenTask | None = None
        natural_statement: str | None
        if request.golden_task_id is not None:
            task = self._task(request.golden_task_id)
            target = confirm_task(task, self._clock())
            title, natural_statement = task.id, task.natural_statement
        else:
            assert request.problem_id is not None  # validated by the request
            target, title, natural_statement = self._problem_target(request.problem_id)
        budget = AttemptBudget(
            model_calls=request.model_calls,
            tokens=request.max_tokens,
            runtime_seconds=request.runtime_seconds,
        )
        attempt_id = uuid4()
        search: SearchBudgetController | None = None
        waiter: ProposalWaiter | None = None
        if request.proposals_only:
            waiter = ProposalWaiter()
            agents: dict[str, Agent] = {PROPOSAL_WAITER: waiter}
            start = AgentTask(task_id=title, agent_id=PROPOSAL_WAITER)
            run = Run(
                id=uuid4(),
                version=1,
                created_at=self._clock(),
                problem_id=target.problem_id,
                mode=OperatingMode.BLIND_REDISCOVERY,
                budget=RunBudget(
                    max_model_calls=0,
                    max_tokens=request.max_tokens,
                    max_runtime_seconds=request.runtime_seconds,
                ),
            )
        else:
            # The proof search shares its budget controller with the orchestrator, which writes
            # branch.prioritized for it (ADR-0009; F-20.14).
            search = SearchBudgetController(
                SearchLimits(
                    max_iterations=request.model_calls, branch_iterations=request.model_calls
                )
            )
            run, agents, start = prepare_run(
                title,
                target,
                self._model(task),
                self._checker,
                self._artifacts,
                budget,
                self._model_name,
                attempt_id,
                self._clock,
                search=search,
                lemmas=(self._lemmas, self._lemma_checker),
                parallel=self._parallel,
                fork=fork,
                knowledge=self._reuse(target),
                premises=None if self._premises is None else self._premises(),
            )
        computing, computations = self._computations(
            title,
            target,
            request.runtime_seconds,
            task,
            request.studies,
            ask_model=not request.proposals_only,
        )
        # The generator's call counts against the run, so the limit rises by it; otherwise the
        # run could end on its model call budget while the last proposal of the search is checked.
        asks_model = CONJECTURE_AGENT in computing and not request.proposals_only
        generator_calls = MODEL_CALLS_OF_GENERATOR if asks_model else 0
        run = run.model_copy(
            update={
                "budget": run.budget.model_copy(
                    update={
                        "max_model_calls": run.budget.max_model_calls + generator_calls,
                        "max_cost": request.max_cost,
                        "max_cpu_seconds": request.max_cpu_seconds,
                        "max_gpu_seconds": request.max_gpu_seconds,
                        "agent": request.agent,
                    }
                )
            }
        )
        created = RunCreated(
            problem_id=target.problem_id,
            title=title,
            mode=run.mode,
            max_model_calls=run.budget.max_model_calls,
            max_tokens=run.budget.max_tokens,
            max_runtime_seconds=run.budget.max_runtime_seconds,
            natural_statement=natural_statement,
            statement_id=target.id,
            statement_hash=target.statement_hash,
            lean_code=target.lean_code,
            profile=self.current_profile(),
            forked_from=forked_from,
            max_cost=run.budget.max_cost,
            max_cpu_seconds=run.budget.max_cpu_seconds,
            max_gpu_seconds=run.budget.max_gpu_seconds,
            agent_quota=run.budget.agent,
            started_by=None if principal is None else principal.name,
            project=request.project,
        )
        # No await lies between the check and the ledger entry, so concurrent starts of one user
        # cannot both pass on the same remaining quota.
        self._check_user_quota(principal, created)
        self._created[run.id] = created
        self._targets[target.id] = target
        self._runs[run.id] = (target, attempt_id)
        self._end_hooks[run.id] = False
        if waiter is not None:
            self._waiters[run.id] = waiter
        orchestrator = Orchestrator(
            run,
            DeferredSink(self._bus),  # writes do not stall stream and control API (F-14.15)
            {**agents, **computing},
            clock=self._clock,
            control_timeout=self._control_timeout,
            fail_run_on_agent_failure=True,  # a crashed agent fails the run (F-14.17)
            investigators=self._investigators,
            search_budget=search,
            reconstruct=self._reconstruct,
            auxiliary=computing,
        )
        self.controllers[run.id] = orchestrator
        try:
            # Event 1 of the run (F-14.18), stored before the answer and the first agent (F-14.26).
            await self._publish(orchestrator, "run.created", created)
        except BaseException as error:
            del self.controllers[run.id], self._created[run.id], self._runs[run.id]
            del self._end_hooks[run.id]
            self._waiters.pop(run.id, None)
            self._forget_target(target)
            if not isinstance(error, Exception):
                raise
            log.exception("could not store run.created of run %s", run.id)
            raise ApiError(ErrorType.UNAVAILABLE, "the run could not be stored") from error
        running: asyncio.Task[object] = asyncio.create_task(
            self._execute(run.id, orchestrator, [start, *computations])
        )
        self._tasks[run.id] = running

        def finished(_: asyncio.Task[object]) -> None:
            # Executing runs and the last ``ended_runs`` ended ones stay in memory (F-14.16), so
            # proposals to a recently ended run still find its target. With a store the user
            # quota reads ended runs from their stored run.created; without one the compact
            # ledger entry stays, otherwise ended runs would no longer count against the quota.
            self.controllers.pop(run.id, None)
            self._tasks.pop(run.id, None)
            self._waiters.pop(run.id, None)
            self._ended[run.id] = None
            while len(self._ended) > self._ended_runs:
                oldest = self._ended.popitem(last=False)[0]
                forgotten = self._runs.pop(oldest, None)
                if forgotten is not None:
                    self._forget_target(forgotten[0])
            if self._run_ids is not None and self._history is not None:
                self._created.pop(run.id, None)

        running.add_done_callback(finished)
        return StartedRun(
            run_id=run.id,
            problem_id=target.problem_id,
            statement_id=target.id,
            golden_task_id="" if task is None else task.id,
        )

    async def _reconstruct(
        self, calculation: SymbolicCalculationCompleted, trace_id: UUID
    ) -> SymbolicReconstructionCompleted | None:
        """Check the identity of a run's calculation in Lean, as its own lemma (F-05.12)."""
        return await reconstruct_calculation(
            calculation,
            self._lemmas,
            self._lemma_checker,
            self._artifacts,
            RequestContext(
                trace_id=trace_id,
                idempotency_key=f"reconstruct-{calculation.evidence_id}",
                timeout_seconds=RECONSTRUCTION_TIMEOUT_SECONDS,
            ),
            created_at=self._clock(),
        )

    async def _execute(
        self, run_id: UUID, orchestrator: Orchestrator, tasks: list[AgentTask]
    ) -> object:
        try:
            await self._classify(orchestrator)
            return await orchestrator.execute(tasks)
        except Exception:
            await self._record_crash(run_id, orchestrator)
            return None
        finally:
            # The run has ended only once its queued events are stored (F-14.15). A failed
            # write is already logged by the bus and must not skip the run-end hook.
            with contextlib.suppress(EventWriteError):
                await self._bus.flush(run_id)
            self._end_hooks[run_id] = True
            if self._on_run_end is not None:
                await asyncio.to_thread(self._on_run_end, run_id)
            del self._end_hooks[run_id]
            if run_id in self._late_proofs:
                self._late_proofs.discard(run_id)
                await self._late_proof(run_id)

    async def _late_proof(self, run_id: UUID) -> None:
        """Hand a proof the end hook did not see to ``on_late_proof`` (F-10.29).

        Before the hook has started there is nothing to do: the proof is stored already, so
        the hook reads it. While it runs, the call waits until it has finished.
        """
        if self._on_late_proof is None:
            return
        running = self._end_hooks.get(run_id)
        if running is None:
            await asyncio.to_thread(self._on_late_proof, run_id)
        elif running:
            self._late_proofs.add(run_id)

    async def _classify(self, orchestrator: Orchestrator) -> None:
        """Write ``problem.classified`` for a started run (ARCH §7.1 step 6; F-21.14).

        The classifier reads only the target statement. The result describes the problem and
        steers nothing here, so a run whose classification cannot be written goes on without.
        """
        run = orchestrator.run
        try:
            classifier = RuleClassifier()
            classification = classifier.classify(self._runs[run.id][0].lean_code)
            payload = classified(run.problem_id, classification, classifier)
            await self._publish(orchestrator, CLASSIFIED, payload)
        except Exception:
            log.exception("could not classify the problem of run %s", run.id)

    async def _record_crash(self, run_id: UUID, orchestrator: Orchestrator) -> None:
        """Log the exception being handled and end the run ``FAILED`` with ``INTERNAL_ERROR``.

        Nobody awaits a background run, so without this the exception would surface only as an
        asyncio warning and the run would stay ``RUNNING`` in the read model (F-14.17).
        ``publish`` bypasses the failed-run mark of the writer queue, so the closing event is
        stored even when the crash was a failed write.
        """
        with bound_trace(orchestrator.trace_id):
            log.exception("run %s crashed", run_id)
            completed = RunCompleted(
                final_status=RunStatus.FAILED, stop_reason=StopReason.INTERNAL_ERROR
            )
            try:
                await self._publish(orchestrator, "run.completed", completed)
            except Exception:
                # The next server start closes the run with BACKEND_RESTART (F-14.13).
                log.exception("could not store run.completed for crashed run %s", run_id)

    async def _publish(self, orchestrator: Orchestrator, type_: str, payload: Payload) -> None:
        """Write an event of the run itself and wait until it is stored."""
        await self._bus.publish(
            EventDraft(
                event_id=uuid4(),
                timestamp=self._clock(),
                type=type_,
                schema_version=current_version(type_),
                run_id=orchestrator.run.id,
                trace_id=orchestrator.trace_id,
                payload=payload.model_dump(mode="json"),
                problem_id=orchestrator.run.problem_id,
            )
        )

    async def close(self) -> None:
        """Cancel every executing run and wait until its events are stored (F-00.12).

        Call it while the loop still works. When the loop itself cancels the runs at its end, an
        agent may report its status only after the worker threads are gone, and it is lost.
        """
        running = list(self._tasks.values())
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)
        await self._bus.flush()

    async def wait(self, run_id: UUID) -> None:
        """Wait until ``run_id`` has ended; returns at once if it is not executing."""
        running = self._tasks.get(run_id)
        if running is not None:
            await asyncio.shield(running)

    async def propose(self, run_id: UUID, request: ProposalRequest) -> ProposalResult:
        """Record ``request`` as a proposal of ``PROPOSAL_AGENT`` and append the checker's verdict.

        The proof is checked against the run's confirmed target; the verdict is only what
        ``check_obligation`` decides.

        Raises:
            ApiError: ``NOT_FOUND`` if the run was not started by this server or ended too long
                ago, ``UNAVAILABLE`` if the checker cannot run; the proposal then stays unjudged.
        """
        known = self._runs.get(run_id)
        if known is None:
            raise ApiError(ErrorType.NOT_FOUND, f"no run {run_id} started by this server")
        target, attempt_id = known
        step_id, trace_id = uuid4(), uuid4()
        self._append(
            run_id,
            target,
            trace_id,
            "proof.step.proposed",
            ProofStepProposed(
                step_id=step_id,
                attempt_id=attempt_id,
                tactic=request.proof,
                state_before_fingerprint=fingerprint(target.lean_code),
                raw_response=request.proof,
                sources=(),
                library_references=(),
            ),
            PROPOSAL_AGENT,
        )
        obligation = ProofObligation(
            kind=ObligationKind.STEP,
            obligation_id=step_id,
            request=VerifyRequest(
                statement_id=target.id,
                statement_hash=target.statement_hash,
                lean_code=target.lean_code,
                proof_code=request.proof,
            ),
        )
        try:
            outcome = await check_obligation(
                self._checker,
                self._artifacts,
                obligation,
                RequestContext(
                    trace_id=trace_id,
                    idempotency_key=f"proposal:{step_id}",
                    timeout_seconds=PROPOSAL_TIMEOUT_SECONDS,
                ),
                result_id=uuid4(),
                created_at=self._clock(),
                attempt_id=attempt_id,
            )
        except EngineUnavailableError as error:
            raise ApiError(ErrorType.UNAVAILABLE, str(error)) from None
        self._append(
            run_id, target, trace_id, outcome.event_type, outcome.payload, VERIFICATION_AGENT
        )
        completed = completed_proof(outcome, attempt_id)
        if completed is not None:
            self._append(run_id, target, trace_id, "proof.completed", completed, VERIFICATION_AGENT)
        waiter = self._waiters.get(run_id)
        if waiter is not None and outcome.status is VerificationStatus.VERIFIED:
            waiter.accepted.set()
        if completed is not None:
            await self._late_proof(run_id)
        return ProposalResult(step_id=step_id, status=outcome.status, event_type=outcome.event_type)

    def _append(
        self,
        run_id: UUID,
        target: ConfirmedStatement,
        trace_id: UUID,
        type_: str,
        payload: Payload,
        agent_id: str,
    ) -> None:
        self._bus.append(
            EventDraft(
                event_id=uuid4(),
                timestamp=self._clock(),
                type=type_,
                schema_version=current_version(type_),
                run_id=run_id,
                trace_id=trace_id,
                payload=payload.model_dump(mode="json"),
                problem_id=target.problem_id,
                agent_id=agent_id,
            )
        )

    def import_problem(self, request: ImportProblemRequest, agent_id: str) -> ImportedProblem:
        """Archive the original and append ``problem.created`` written by ``agent_id``.

        Raises:
            ApiError: ``VALIDATION_ERROR`` if the input is invalid, e.g. Lean without text.
        """
        try:
            item = ProblemInput(
                format=InputFormat(request.format),
                content=request.content,
                title=request.title,
                informal_statement=request.informal_statement,
                source=request.source,
            )
        except ValueError as error:
            raise ApiError(ErrorType.VALIDATION_ERROR, str(error)) from None
        imported = import_problem(
            item,
            self._artifacts,
            run_id=PROBLEM_STREAM_ID,
            trace_id=uuid4(),
            now=self._clock(),
        )
        draft = imported.draft.model_copy(update={"agent_id": agent_id})
        self._bus.append(draft)
        assert imported.problem.original is not None
        return ImportedProblem(
            problem_id=imported.problem.id,
            stream_id=PROBLEM_STREAM_ID,
            event_id=draft.event_id,
            original=imported.problem.original,
        )

    def import_source(self, request: ImportSourceRequest, agent_id: str) -> ImportedDocument:
        """Archive the document and append ``source.imported`` written by ``agent_id``.

        Raises:
            ApiError: ``VALIDATION_ERROR`` if the content cannot be decoded, is over the size
                limit, or a paper is not text or LaTeX.
        """
        try:
            if request.content_encoding == "base64":
                content = base64.b64decode(request.content, validate=True)
            else:
                content = request.content.encode("utf-8")
        except ValueError:
            raise ApiError(
                ErrorType.VALIDATION_ERROR, f"the content is not valid {request.content_encoding}"
            ) from None
        try:
            item = SourceInput(
                kind=request.kind,
                content=content,
                title=request.title,
                media_type=request.media_type,
                origin=request.origin,
            )
        except ValidationError as error:
            # Without the input: the document must not come back in an error message.
            problems = "; ".join(
                f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}"
                for e in error.errors(include_input=False, include_url=False, include_context=False)
            )
            raise ApiError(ErrorType.VALIDATION_ERROR, problems) from None
        imported = import_source(
            item,
            self._artifacts,
            run_id=PROBLEM_STREAM_ID,
            trace_id=uuid4(),
            now=self._clock(),
        )
        draft = imported.draft.model_copy(update={"agent_id": agent_id})
        self._bus.append(draft)
        return ImportedDocument(
            source_id=imported.source.source_id,
            stream_id=PROBLEM_STREAM_ID,
            event_id=draft.event_id,
            document=imported.source.document,
        )

    def _source(self, source_id: UUID) -> ImportedSource:
        try:
            sources = imported_sources(self._register())
        except SourceConflictError as error:
            raise ApiError(ErrorType.CONFLICT, str(error)) from None
        if source_id not in sources:
            raise ApiError(ErrorType.NOT_FOUND, f"unknown source {source_id}")
        return sources[source_id]

    def _sections(self, source: ImportedSource) -> tuple[Section, ...]:
        """The sections of a paper, read from the archive; runs in a worker thread."""
        try:
            text = document_text(source, self._artifacts)
            return sections(text, paper_format(source.media_type), title=source.title)
        except ValueError as error:
            raise ApiError(ErrorType.VALIDATION_ERROR, str(error)) from None

    async def source_detail(self, source_id: UUID) -> SourceDetail:
        """Kind, title, origin and, for a paper, the sections of an imported source."""
        source = self._source(source_id)
        found = (
            await asyncio.to_thread(self._sections, source)
            if source.kind is DocumentKind.PAPER
            else None
        )
        return SourceDetail(
            source_id=source.source_id,
            kind=source.kind,
            title=source.title,
            media_type=source.media_type,
            origin=source.origin,
            document=source.document,
            sections=None
            if found is None
            else [
                SectionInfo(
                    index=s.index,
                    level=s.level,
                    heading=one_line(s.heading, _MAX_HEADING_SHOWN),
                    start=s.start,
                    end=s.end,
                )
                for s in found
            ],
        )

    def _section_problem(self, source: ImportedSource, index: int, now: datetime) -> ImportResult:
        """Build the problem of section ``index``; runs in a worker thread."""
        found = self._sections(source)
        if index >= len(found):
            raise ApiError(
                ErrorType.VALIDATION_ERROR,
                f"the paper has {len(found)} sections; there is no section {index}",
            )
        try:
            return import_section(
                source,
                found[index],
                self._artifacts,
                run_id=PROBLEM_STREAM_ID,
                trace_id=uuid4(),
                now=now,
            )
        except ValueError as error:
            raise ApiError(ErrorType.VALIDATION_ERROR, str(error)) from None

    async def import_section(
        self, source_id: UUID, request: ImportSectionRequest, agent_id: str
    ) -> ImportedSection:
        """Make one section of an imported paper a problem, written by ``agent_id``.

        Like ``import_problem`` it confirms no target; the fidelity check stays with a person.

        Raises:
            ApiError: ``NOT_FOUND`` for an unknown source; ``VALIDATION_ERROR`` if the source is
                no paper, the section does not exist or it is longer than a problem may be.
        """
        source = self._source(source_id)
        if source.kind is not DocumentKind.PAPER:
            raise ApiError(
                ErrorType.VALIDATION_ERROR,
                f"a {source.kind.value.lower()} has no sections to make a problem of",
            )
        imported = await asyncio.to_thread(
            self._section_problem, source, request.section, self._clock()
        )
        draft = imported.draft.model_copy(update={"agent_id": agent_id})
        self._bus.append(draft)
        assert imported.problem.original is not None and imported.problem.source is not None
        return ImportedSection(
            problem_id=imported.problem.id,
            stream_id=PROBLEM_STREAM_ID,
            event_id=draft.event_id,
            original=imported.problem.original,
            source=imported.problem.source,
        )

    async def golden_suite(self, request: GoldenSuiteRequest) -> SuiteResult:
        """Run the golden suite in a worker thread with its own checker and targets."""
        wanted = request.task_ids
        tasks = [t for t in self._golden.tasks if wanted is None or t.id in wanted]
        missing = set(wanted or ()) - {t.id for t in tasks}
        if missing:
            raise ApiError(ErrorType.NOT_FOUND, f"unknown golden tasks {sorted(missing)}")
        if request.samples < max(request.ks):
            raise ApiError(ErrorType.VALIDATION_ERROR, "samples must be at least the largest k")
        targets: dict[UUID, ConfirmedStatement] = {}
        confirmed: dict[str, ConfirmedStatement] = {}

        def target(task: GoldenTask) -> ConfirmedStatement:
            if task.id not in confirmed:
                confirmed[task.id] = confirm_task(task, self._clock())
                targets[confirmed[task.id].id] = confirmed[task.id]
            return confirmed[task.id]

        budget = AttemptBudget(
            model_calls=request.model_calls, tokens=None, runtime_seconds=request.runtime_seconds
        )
        return await asyncio.to_thread(
            run_suite,
            tasks,
            target,
            self._model,
            self._checker_factory(targets.get),
            self._artifacts,
            budget=budget,
            samples=request.samples,
            ks=sorted(set(request.ks)),
            model_name=self._model_name,
            benchmark_version=f"v{self._golden.version}",
            clock=self._clock,
        )


def launcher(request: Request) -> RunLauncher:
    value = getattr(request.app.state, "run_launcher", None)
    if value is None:
        raise ApiError(ErrorType.UNAVAILABLE, "run launcher not configured")
    result: RunLauncher = value
    return result


Launcher = Annotated[RunLauncher, Depends(launcher)]

router = APIRouter(tags=["runs"])


Caller = Annotated[Principal, Depends(current_principal)]


def _may_start(principal: Principal) -> None:
    try:
        authorize(principal, Right.RUN_START)
    except AccessDeniedError as denied:
        raise ApiError(ErrorType.FORBIDDEN, str(denied)) from None


@router.post("/runs", status_code=202)
async def start_run(runs: Launcher, principal: Caller, body: StartRunRequest) -> StartedRun:
    _may_start(principal)
    return await runs.start(body, principal=principal)


@router.post("/runs/{run_id}/fork", status_code=202)
async def fork_run(
    runs: Launcher, principal: Caller, run_id: UUID, body: ForkRunRequest
) -> StartedRun:
    """Fork a new run from a historical state of ``run_id``, or re-run it (F-19.08)."""
    _may_start(principal)
    return await runs.fork(run_id, body, principal)


@router.post("/problems", status_code=201)
async def import_problem_endpoint(
    runs: Launcher, principal: Caller, body: ImportProblemRequest
) -> ImportedProblem:
    """Import a problem; it gets no confirmed target until a person checks its fidelity."""
    _may_start(principal)
    return runs.import_problem(body, PROPOSAL_AGENT)


@router.post("/sources", status_code=201)
async def import_source_endpoint(
    runs: Launcher, principal: Caller, body: ImportSourceRequest
) -> ImportedDocument:
    """Archive a paper, dataset or simulation model; nothing in it is a claim."""
    _may_start(principal)
    return runs.import_source(body, PROPOSAL_AGENT)


@router.get("/sources/{source_id}")
async def read_source(runs: Launcher, source_id: UUID) -> SourceDetail:
    """Kind, title, origin and, for a paper, its sections."""
    return await runs.source_detail(source_id)


@router.post("/sources/{source_id}/problems", status_code=201)
async def import_section_endpoint(
    runs: Launcher, principal: Caller, source_id: UUID, body: ImportSectionRequest
) -> ImportedSection:
    """Make one section of a paper a problem; it gets no confirmed target until a fidelity check."""
    _may_start(principal)
    return await runs.import_section(source_id, body, PROPOSAL_AGENT)


@router.post("/problems/{problem_id}/fidelity-reviews", status_code=201)
async def review_problem_endpoint(
    runs: Launcher, principal: Caller, problem_id: UUID, body: FidelityReviewRequest
) -> ReviewedStatement:
    """Record a person's fidelity check; an approval confirms the statement as target."""
    try:
        authorize(principal, Right.STATEMENT_CONFIRM)
    except AccessDeniedError as denied:
        raise ApiError(ErrorType.FORBIDDEN, str(denied)) from None
    return runs.review_problem(problem_id, body, principal)


@router.post("/runs/{run_id}/proposals")
async def propose(
    runs: Launcher, principal: Caller, run_id: UUID, body: ProposalRequest
) -> ProposalResult:
    """Check a proof proposal of an outside agent against the run's target."""
    try:
        authorize(principal, Right.RUN_CONTROL)
    except AccessDeniedError as denied:
        raise ApiError(ErrorType.FORBIDDEN, str(denied)) from None
    return await runs.propose(run_id, body)


class ProfileSummary(_Body):
    """A configured profile with its latest version."""

    name: str
    latest: ProfileVersion
    applies_to: Literal["NEW_RUNS"] = "NEW_RUNS"


class SavedProfile(_Body):
    """Result of saving a configuration."""

    version: ProfileVersion
    created: bool
    """``False`` if the content equals the latest version; no event was written then."""
    applies_to: Literal["NEW_RUNS"] = "NEW_RUNS"


def _may_configure(principal: Principal) -> None:
    try:
        authorize(principal, Right.CONFIGURATION)
    except AccessDeniedError as denied:
        raise ApiError(ErrorType.FORBIDDEN, str(denied)) from None


@router.get("/profiles")
async def list_profiles(runs: Launcher) -> list[ProfileSummary]:
    """All configured profiles with their latest version (F-15.12)."""
    store = runs.profile_store()
    return [ProfileSummary(name=n, latest=store.versions(n)[-1]) for n in store.names()]


@router.get("/profiles/{name}/versions")
async def list_profile_versions(runs: Launcher, name: str) -> list[ProfileVersion]:
    """All versions of a profile, oldest first."""
    versions = runs.profile_store().versions(name)
    if not versions:
        raise ApiError(ErrorType.NOT_FOUND, f"unknown profile {name!r}")
    return versions


@router.put("/profiles/{name}")
async def save_profile_endpoint(
    runs: Launcher, principal: Caller, name: str, body: AgentProfile
) -> SavedProfile:
    """Save a new version of a profile; running runs keep the version they started with."""
    _may_configure(principal)
    version, created = runs.save_profile(name, body, principal)
    return SavedProfile(version=version, created=created)


@router.post("/golden-suite/runs")
async def start_golden_suite(
    runs: Launcher, principal: Caller, body: GoldenSuiteRequest
) -> SuiteResult:
    _may_start(principal)
    return await runs.golden_suite(body)


__all__ = [
    "PROPOSAL_AGENT",
    "FidelityReviewRequest",
    "ForkRunRequest",
    "GoldenSuiteRequest",
    "ImportProblemRequest",
    "ImportSectionRequest",
    "ImportSourceRequest",
    "ImportedDocument",
    "ImportedProblem",
    "ImportedSection",
    "ProfileSummary",
    "ProposalRequest",
    "ProposalResult",
    "ReviewedStatement",
    "RunLauncher",
    "SavedProfile",
    "SectionInfo",
    "SourceDetail",
    "StartRunRequest",
    "StartedRun",
    "router",
]
