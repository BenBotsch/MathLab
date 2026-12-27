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
* ``POST /workflow-runs`` starts a run that executes a stored workflow version instead of the
  proof search (F-22.09); so far the verification of a given proof.
* ``POST /intake-runs`` starts a problem intake on the text of an imported problem (F-22.10). It
  has no target statement, so it has a request and an answer of its own.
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
  problem (F-03.05, F-14.27). An approval confirms the archived statement as target and records
  the canonical form with the scope and exceptions given (F-03.17). The body holds no statement;
  the reviewer is the caller's principal. The API has no authentication yet, so it cannot tell a
  person from a program here; the MCP server offers no tool for it.
* ``POST /workflow-standards`` compares a workflow version with the standard on fixed golden
  cases and sets it as standard only if that comparison allows it (F-22.05); it needs the right
  to configure the system.
* ``POST /golden-suite/runs`` runs the golden suite (F-11.03) in a worker thread and answers with
  its ``SuiteResult`` once it is done.

The client chooses task or problem, budget, the studies and the project name only. The target
statement comes from the golden list or from the archived original a person confirmed, never from
the start request, and the agents run in ``BLIND_REDISCOVERY``. The server's verification backend
alone decides ``VERIFIED``.
"""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from mathlab.access import (
    AccessDeniedError,
    Principal,
    Right,
    authorize,
)
from mathlab.api.body_limits import (
    SOURCE_MAX_BODY_BYTES,
    TEXT_MAX_BODY_BYTES,
    LimitedRoute,
    max_body_bytes,
)
from mathlab.api.errors import ApiError, ErrorType
from mathlab.api.principal import current_principal
from mathlab.api.run_models import (
    Body,
    FidelityReviewRequest,
    ForkRunRequest,
    GoldenSuiteRequest,
    ImportedDocument,
    ImportedProblem,
    ImportedSection,
    ImportProblemRequest,
    ImportSectionRequest,
    ImportSourceRequest,
    PromoteWorkflowRequest,
    ProposalRequest,
    ProposalResult,
    ReviewedStatement,
    SectionInfo,
    SourceDetail,
    StartedIntakeRun,
    StartedRun,
    StartedWorkflowRun,
    StartIntakeRunRequest,
    StartRunRequest,
    StartWorkflowRunRequest,
    WorkflowPromotion,
)
from mathlab.api.services.computations import (
    CONJECTURE_AGENT,
    COUNTEREXAMPLE_AGENT,
    EXPERIMENTAL_AGENT,
    SYMBOLIC_AGENT,
)
from mathlab.api.services.fork import requested_model_calls
from mathlab.api.services.launcher import RunLauncher
from mathlab.api.services.proposals import PROPOSAL_AGENT, PROPOSAL_TIMEOUT_SECONDS
from mathlab.benchmarks.golden_suite import (
    SuiteResult,
)
from mathlab.core.profile import AgentProfile
from mathlab.storage.profiles import ProfileVersion


def launcher(request: Request) -> RunLauncher:
    value = getattr(request.app.state, "run_launcher", None)
    if value is None:
        raise ApiError(ErrorType.UNAVAILABLE, "run launcher not configured")
    result: RunLauncher = value
    return result


Launcher = Annotated[RunLauncher, Depends(launcher)]

router = APIRouter(tags=["runs"], route_class=LimitedRoute)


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


@router.post("/workflow-runs", status_code=202, openapi_extra=max_body_bytes(TEXT_MAX_BODY_BYTES))
async def start_workflow_run(
    runs: Launcher, principal: Caller, body: StartWorkflowRunRequest
) -> StartedWorkflowRun:
    """Start a run that executes a stored workflow version (F-22.09)."""
    _may_start(principal)
    return await runs.start_workflow(body, principal=principal)


@router.post("/intake-runs", status_code=202)
async def start_intake_run(
    runs: Launcher, principal: Caller, body: StartIntakeRunRequest
) -> StartedIntakeRun:
    """Start a run that turns an imported text into a formal candidate (F-22.10).

    It waits for a person wherever the text has several readings.
    """
    _may_start(principal)
    return await runs.start_intake(body, principal=principal)


@router.post("/runs/{run_id}/fork", status_code=202)
async def fork_run(
    runs: Launcher, principal: Caller, run_id: UUID, body: ForkRunRequest
) -> StartedRun:
    """Fork a new run from a historical state of ``run_id``, or re-run it (F-19.08)."""
    _may_start(principal)
    return await runs.forks.fork(run_id, body, principal)


@router.post("/problems", status_code=201, openapi_extra=max_body_bytes(TEXT_MAX_BODY_BYTES))
async def import_problem_endpoint(
    runs: Launcher, principal: Caller, body: ImportProblemRequest
) -> ImportedProblem:
    """Import a problem; it gets no confirmed target until a person checks its fidelity."""
    _may_start(principal)
    return runs.problems.import_problem(body, PROPOSAL_AGENT)


@router.post("/sources", status_code=201, openapi_extra=max_body_bytes(SOURCE_MAX_BODY_BYTES))
async def import_source_endpoint(
    runs: Launcher, principal: Caller, body: ImportSourceRequest
) -> ImportedDocument:
    """Archive a paper, dataset or simulation model; nothing in it is a claim."""
    _may_start(principal)
    return runs.sources.import_source(body, PROPOSAL_AGENT)


@router.get("/sources/{source_id}")
async def read_source(runs: Launcher, source_id: UUID) -> SourceDetail:
    """Kind, title, origin and, for a paper, its sections."""
    return await runs.sources.source_detail(source_id)


@router.post("/sources/{source_id}/problems", status_code=201)
async def import_section_endpoint(
    runs: Launcher, principal: Caller, source_id: UUID, body: ImportSectionRequest
) -> ImportedSection:
    """Make one section of a paper a problem; it gets no confirmed target until a fidelity check."""
    _may_start(principal)
    return await runs.sources.import_section(source_id, body, PROPOSAL_AGENT)


@router.post("/problems/{problem_id}/fidelity-reviews", status_code=201)
async def review_problem_endpoint(
    runs: Launcher, principal: Caller, problem_id: UUID, body: FidelityReviewRequest
) -> ReviewedStatement:
    """Record a person's fidelity check; an approval confirms the statement as target."""
    try:
        authorize(principal, Right.STATEMENT_CONFIRM)
    except AccessDeniedError as denied:
        raise ApiError(ErrorType.FORBIDDEN, str(denied)) from None
    return runs.problems.review_problem(problem_id, body, principal)


@router.post("/runs/{run_id}/proposals", openapi_extra=max_body_bytes(TEXT_MAX_BODY_BYTES))
async def propose(
    runs: Launcher, principal: Caller, run_id: UUID, body: ProposalRequest
) -> ProposalResult:
    """Check a proof proposal of an outside agent against the run's target."""
    try:
        authorize(principal, Right.RUN_CONTROL)
    except AccessDeniedError as denied:
        raise ApiError(ErrorType.FORBIDDEN, str(denied)) from None
    return await runs.propose(run_id, body)


class ProfileSummary(Body):
    """A configured profile with its latest version."""

    name: str
    latest: ProfileVersion
    applies_to: Literal["NEW_RUNS"] = "NEW_RUNS"


class SavedProfile(Body):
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
    store = runs.profile_service.profile_store()
    return [ProfileSummary(name=n, latest=store.versions(n)[-1]) for n in store.names()]


@router.get("/profiles/{name}/versions")
async def list_profile_versions(runs: Launcher, name: str) -> list[ProfileVersion]:
    """All versions of a profile, oldest first."""
    versions = runs.profile_service.profile_store().versions(name)
    if not versions:
        raise ApiError(ErrorType.NOT_FOUND, f"unknown profile {name!r}")
    return versions


@router.put("/profiles/{name}")
async def save_profile_endpoint(
    runs: Launcher, principal: Caller, name: str, body: AgentProfile
) -> SavedProfile:
    """Save a new version of a profile; running runs keep the version they started with."""
    _may_configure(principal)
    version, created = runs.profile_service.save_profile(name, body, principal)
    return SavedProfile(version=version, created=created)


@router.post("/workflow-standards")
async def promote_workflow(
    runs: Launcher, principal: Caller, body: PromoteWorkflowRequest
) -> WorkflowPromotion:
    """Compare a workflow version on the golden cases and set it as standard (F-22.05)."""
    _may_configure(principal)
    return await runs.workflow_standards.promote(body, principal=principal)


@router.post("/golden-suite/runs")
async def start_golden_suite(
    runs: Launcher, principal: Caller, body: GoldenSuiteRequest
) -> SuiteResult:
    _may_start(principal)
    return await runs.suite.golden_suite(body)


__all__ = [
    "CONJECTURE_AGENT",
    "COUNTEREXAMPLE_AGENT",
    "EXPERIMENTAL_AGENT",
    "PROPOSAL_AGENT",
    "PROPOSAL_TIMEOUT_SECONDS",
    "SYMBOLIC_AGENT",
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
    "StartIntakeRunRequest",
    "StartRunRequest",
    "StartWorkflowRunRequest",
    "StartedIntakeRun",
    "StartedRun",
    "StartedWorkflowRun",
    "requested_model_calls",
    "router",
]
