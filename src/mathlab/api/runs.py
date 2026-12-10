"""Starting runs and the golden suite (ARCH §18.3, §19; F-14.12).

* ``POST /runs`` starts one attempt on a task of the golden list inside the server process and
  answers ``202`` with the run id once ``run.created`` is stored, so the run is readable at
  once; if it cannot be stored, the answer is ``503`` and no run starts (F-14.26). The run
  executes in the background on the server's event loop (ADR-0004). Its events
  go through the research event bus, so ``/runs/{id}/stream`` shows
  them live and the read endpoints see them. While it executes, the run is registered as a
  controller of the ``CommandService``, so ``/runs/{id}/commands`` can pause and stop it.
  When the run has ended, whatever its final status, the launcher calls ``on_run_end`` with the
  run id in a worker thread; the server ingests the run into the knowledge graph there (F-10.13).
  ``wait`` returns only after that call.
* ``POST /runs/{id}/proposals`` takes a proof proposal from an outside agent such as Claude
  Code (ADR-0003, F-07.16). The body holds the proof text only. The server writes
  ``proof.step.proposed`` with the caller's provenance, checks the proof against the run's own
  confirmed target and appends the checker's verdict. The caller can neither name another
  target nor set a status.
* ``POST /problems`` imports a problem as text, LaTeX or Lean (F-03.01, F-07.18). The original
  goes to the artifact store and ``problem.created`` with the caller's provenance to the
  register stream ``PROBLEM_STREAM_ID``. An import confirms no target statement; the fidelity
  check stays with a person.
* ``POST /golden-suite/runs`` runs the golden suite (F-11.03) in a worker thread and answers with
  its ``SuiteResult`` once it is done.

The client chooses task and budget only. The target statement is confirmed by the server from
the golden list, and the agents run in ``BLIND_REDISCOVERY``. The server's verification
backend alone decides ``VERIFIED``.
"""

import asyncio
import contextlib
import json
import logging
from collections import OrderedDict
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from mathlab.access import (
    MAX_RUN_MODEL_CALLS,
    MAX_RUN_RUNTIME_SECONDS,
    AccessDeniedError,
    Principal,
    Right,
    authorize,
)
from mathlab.api.errors import ApiError, ErrorType
from mathlab.api.principal import current_principal
from mathlab.bus import DeferredSink, EventWriteError, ResearchEventBus
from mathlab.configuration import save_profile
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.contracts import EngineUnavailableError, RequestContext, VerifyRequest
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    Payload,
    ProofStepProposed,
    RunCompleted,
    RunCreated,
    RunFork,
)
from mathlab.core.event_versions import current_version
from mathlab.core.primitives import ArtifactRef
from mathlab.core.profile import AgentProfile, ProfileRef
from mathlab.core.run import AgentQuota, RunStatus, StopReason
from mathlab.core.status import VerificationStatus
from mathlab.core.target import ConfirmedStatement
from mathlab.engines.lean_check import TOOLCHAIN, LeanChecker
from mathlab.engines.obligations import ObligationKind, ProofObligation, check_obligation
from mathlab.engines.verification_cache import CachedChecker, Dependencies, VerificationCache
from mathlab.golden import GoldenList, GoldenTask, load_golden
from mathlab.golden_suite import SEARCH_AGENT, SuiteResult, confirm_task, prepare_run, run_suite
from mathlab.lemmas import LemmaTargets
from mathlab.model_adapter import ModelAdapter
from mathlab.orchestrator import AgentTask, Orchestrator
from mathlab.parallel_candidates import ParallelConfig
from mathlab.problem_import import PROBLEM_STREAM_ID, InputFormat, ProblemInput, import_problem
from mathlab.run_fork import ForkState, VerifiedPrefixError, fork_state
from mathlab.search_budget import SearchBudgetController, SearchLimits
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.events import EventDraft
from mathlab.storage.profiles import ProfileStore, ProfileVersion
from mathlab.tactic_generator import fingerprint
from mathlab.tracing import bound_trace
from mathlab.user_quota import UserQuota, check_user_quota, record_rejection

PROPOSAL_AGENT = "claude-code"
"""Provenance of proposals over the API: an outside agent without special rights."""
VERIFICATION_AGENT = "verification-backend"
"""Writer of the checker's verdict on a proposal."""
PROPOSAL_TIMEOUT_SECONDS = 300.0
DEFAULT_ENDED_RUNS = 1024
"""Ended runs whose target the launcher keeps, so proposals to them can still be checked."""

TargetLookup = Callable[[UUID], ConfirmedStatement | None]

log = logging.getLogger(__name__)


class _Body(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class StartRunRequest(_Body):
    """Body of ``POST /runs``."""

    golden_task_id: str = Field(min_length=1, description="Task id of the golden list.")
    model_calls: int = Field(default=4, ge=1, le=MAX_RUN_MODEL_CALLS)
    runtime_seconds: int = Field(default=300, ge=1, le=MAX_RUN_RUNTIME_SECONDS)
    max_tokens: int | None = Field(default=None, ge=0, description="Token limit of the run.")
    max_cost: float | None = Field(
        default=None, ge=0, description="Limit of reported costs (F-24.06); empty is unlimited."
    )
    max_cpu_seconds: float | None = Field(default=None, ge=0)
    max_gpu_seconds: float | None = Field(default=None, ge=0)
    agent: AgentQuota | None = Field(default=None, description="Quota of every agent execution.")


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
        model: Model adapter for a task, fresh per run.
        artifacts: Archive of the verification checks.
        model_name: Model the search agent asks.
        golden: Golden list the tasks come from.
        clock: Creation time of runs and statements.
        control_timeout: Deadline for agents to follow pause and stop.
        investigators: Model profile to agent for ``branch.investigate`` (F-20.04); by default
            the profile ``default`` names the run's search agent.
        on_run_end: Called with the run id after a run started here has ended; it must not
            raise, see ``mathlab.knowledge_ingest.ingest_on_end``.
        cache: Verification cache and current dependencies; with it a proposal already checked
            under the same versions is answered from the cache (F-04.17).
        profile: Profile version every run started here references in ``run.created`` (F-07.15).
        parallel: Parallel candidates of the search agent in every run (F-08.16).
        history: Stored events of a run; ``fork`` reads the source run from it (F-19.08).
        user_quota: Quota of a person over all runs they started (F-24.10); ``None`` or a
            missing quota means unlimited.
        run_ids: Ids of the stored runs; with ``history`` the user quota counts runs started
            before this launcher existed.
        profiles: Profile store and name of the system configuration (F-15.12). Every run start
            references the latest version of that name, so a change applies only to new runs;
            without a stored version ``profile`` is used.
    """

    def __init__(
        self,
        bus: ResearchEventBus,
        checker: Callable[[TargetLookup], LeanChecker],
        model: Callable[[GoldenTask], ModelAdapter],
        artifacts: ArtifactStore,
        *,
        model_name: str,
        golden: GoldenList | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        control_timeout: float = 5.0,
        investigators: Mapping[str, str] | None = None,
        on_run_end: Callable[[UUID], None] | None = None,
        cache: tuple[VerificationCache, Dependencies] | None = None,
        profile: ProfileRef | None = None,
        parallel: ParallelConfig | None = None,
        history: Callable[[UUID], list[EventEnvelope]] | None = None,
        profiles: tuple[ProfileStore, str] | None = None,
        user_quota: Callable[[Principal], UserQuota | None] | None = None,
        run_ids: Callable[[], Iterable[UUID]] | None = None,
        ended_runs: int = DEFAULT_ENDED_RUNS,
    ) -> None:
        if ended_runs < 0:
            raise ValueError("ended_runs must not be negative")
        self._ended_runs = ended_runs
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
        self._investigators = dict(
            {"default": SEARCH_AGENT} if investigators is None else investigators
        )
        self._control_timeout = control_timeout
        self._targets: dict[UUID, ConfirmedStatement] = {}
        self._checker = checker(self._targets.get)
        # Lemma obligations get their own checker that knows only lemma targets (F-08.14).
        self._lemmas = LemmaTargets(TOOLCHAIN)
        self._lemma_checker = checker(self._lemmas.get)
        self._checker_factory = checker
        self._proposal_checker: LeanChecker | CachedChecker = (
            self._checker if cache is None else CachedChecker(self._checker, artifacts, *cache)
        )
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

    async def fork(
        self, source_id: UUID, request: ForkRunRequest, principal: Principal | None = None
    ) -> StartedRun:
        """Start a new run on the source run's task with provenance on source and sequence.

        The new run names ``source_id`` and ``request.sequence`` in ``run.created``. Limits the
        request leaves out come from the source's ``run.created``. Nothing is written to the
        source run. The search starts afresh on the same confirmed target; it does not yet
        rebuild the source's search state up to ``sequence``.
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
        return await self.start(
            StartRunRequest(
                golden_task_id=source.title,
                model_calls=request.model_calls
                # prepare_run sets the run limit one call above the requested calls.
                or max(source.max_model_calls - 1, 1),
                runtime_seconds=request.runtime_seconds or source.max_runtime_seconds,
                max_tokens=source.max_tokens,
                max_cost=source.max_cost,
                max_cpu_seconds=source.max_cpu_seconds,
                max_gpu_seconds=source.max_gpu_seconds,
                agent=source.agent_quota,
            ),
            forked_from=RunFork(run_id=source_id, sequence=request.sequence),
            fork=state,
            principal=principal,
        )

    async def start(
        self,
        request: StartRunRequest,
        *,
        forked_from: RunFork | None = None,
        fork: ForkState | None = None,
        principal: Principal | None = None,
    ) -> StartedRun:
        """Start an attempt on ``request.golden_task_id``; it runs until it ends by itself.

        With ``fork`` the search continues from the source's state (F-19.11). The run quotas of
        the request go into the run budget and ``run.created``; ``principal`` is recorded as
        ``started_by`` and checked against its user quota (F-24.10).

        Raises:
            ApiError: ``FORBIDDEN`` if the start would exceed the user quota, ``UNAVAILABLE`` if
                ``run.created`` cannot be stored; the run then does not start.
        """
        task = self._task(request.golden_task_id)
        target = confirm_task(task, self._clock())
        self._targets[target.id] = target
        budget = AttemptBudget(
            model_calls=request.model_calls,
            tokens=request.max_tokens,
            runtime_seconds=request.runtime_seconds,
        )
        attempt_id = uuid4()
        # The proof search shares its budget controller with the orchestrator, which writes
        # branch.prioritized for it (ADR-0009; F-20.14).
        search = SearchBudgetController(
            SearchLimits(max_iterations=request.model_calls, branch_iterations=request.model_calls)
        )
        run, agents, start = prepare_run(
            task.id,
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
        )
        run = run.model_copy(
            update={
                "budget": run.budget.model_copy(
                    update={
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
            title=task.id,
            mode=run.mode,
            max_model_calls=run.budget.max_model_calls,
            max_tokens=run.budget.max_tokens,
            max_runtime_seconds=run.budget.max_runtime_seconds,
            natural_statement=task.natural_statement,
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
        )
        # No await lies between the check and the ledger entry, so concurrent starts of one user
        # cannot both pass on the same remaining quota.
        self._check_user_quota(principal, created)
        self._created[run.id] = created
        self._runs[run.id] = (target, attempt_id)
        orchestrator = Orchestrator(
            run,
            DeferredSink(self._bus),  # writes do not stall stream and control API (F-14.15)
            agents,
            clock=self._clock,
            control_timeout=self._control_timeout,
            fail_run_on_agent_failure=True,  # a crashed agent fails the run (F-14.17)
            investigators=self._investigators,
            search_budget=search,
        )
        self.controllers[run.id] = orchestrator
        try:
            # Event 1 of the run (F-14.18), stored before the answer and the first agent (F-14.26).
            await self._publish(orchestrator, "run.created", created)
        except BaseException as error:
            del self.controllers[run.id], self._created[run.id], self._runs[run.id]
            del self._targets[target.id]
            if not isinstance(error, Exception):
                raise
            log.exception("could not store run.created of run %s", run.id)
            raise ApiError(ErrorType.UNAVAILABLE, "the run could not be stored") from error
        running: asyncio.Task[object] = asyncio.create_task(
            self._execute(run.id, orchestrator, start)
        )
        self._tasks[run.id] = running

        def finished(_: asyncio.Task[object]) -> None:
            # Executing runs and the last ``ended_runs`` ended ones stay in memory (F-14.16), so
            # proposals to a recently ended run still find its target. With a store the user
            # quota reads ended runs from their stored run.created; without one the compact
            # ledger entry stays, otherwise ended runs would no longer count against the quota.
            self.controllers.pop(run.id, None)
            self._tasks.pop(run.id, None)
            self._ended[run.id] = None
            while len(self._ended) > self._ended_runs:
                oldest = self._ended.popitem(last=False)[0]
                forgotten = self._runs.pop(oldest, None)
                if forgotten is not None:
                    self._targets.pop(forgotten[0].id, None)
            if self._run_ids is not None and self._history is not None:
                self._created.pop(run.id, None)

        running.add_done_callback(finished)
        return StartedRun(
            run_id=run.id,
            problem_id=target.problem_id,
            statement_id=target.id,
            golden_task_id=task.id,
        )

    async def _execute(self, run_id: UUID, orchestrator: Orchestrator, start: AgentTask) -> object:
        try:
            return await orchestrator.execute([start])
        except Exception:
            await self._record_crash(run_id, orchestrator)
            return None
        finally:
            # The run has ended only once its queued events are stored (F-14.15). A failed
            # write is already logged by the bus and must not skip the run-end hook.
            with contextlib.suppress(EventWriteError):
                await self._bus.flush(run_id)
            if self._on_run_end is not None:
                await asyncio.to_thread(self._on_run_end, run_id)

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
                self._proposal_checker,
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
    "ForkRunRequest",
    "GoldenSuiteRequest",
    "ImportProblemRequest",
    "ImportedProblem",
    "ProfileSummary",
    "ProposalRequest",
    "ProposalResult",
    "RunLauncher",
    "SavedProfile",
    "StartRunRequest",
    "StartedRun",
    "router",
]
