"""Composition of the run services; one object per server process."""

from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime
from uuid import UUID

from mathlab.access import (
    Principal,
)
from mathlab.api.run_models import (
    GoldenSuiteRequest,
    ProposalRequest,
    ProposalResult,
    StartedIntakeRun,
    StartedRun,
    StartedWorkflowRun,
    StartIntakeRunRequest,
    StartRunRequest,
    StartWorkflowRunRequest,
)
from mathlab.api.services.checkers import RunCheckers, TargetLookup
from mathlab.api.services.computations import ComputationPlanner
from mathlab.api.services.execution import DEFAULT_ENDED_RUNS, RunExecutor
from mathlab.api.services.fork import ForkService
from mathlab.api.services.golden_suite import GoldenSuiteService
from mathlab.api.services.ledger import RunLedger
from mathlab.api.services.problem_imports import ProblemImportService
from mathlab.api.services.profiles import ProfileService
from mathlab.api.services.proposals import ProposalService
from mathlab.api.services.register import ProblemRegister
from mathlab.api.services.source_imports import SourceImportService
from mathlab.api.services.start import RunStarter
from mathlab.api.services.workflow_runs import WorkflowRunService
from mathlab.api.services.workflow_standards import WorkflowStandardService
from mathlab.benchmarks.golden_suite import SuiteResult
from mathlab.bus import ResearchEventBus
from mathlab.computing_agents import Engines
from mathlab.core.contracts import (
    SimulationEngine,
    SymbolicEngine,
)
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    RunFork,
)
from mathlab.core.profile import ProfileRef
from mathlab.engines.lean_check import LeanChecker
from mathlab.engines.smt_engine import SmtEngine
from mathlab.engines.verification_cache import Dependencies, VerificationCache
from mathlab.knowledge.premise_index import PremiseSource
from mathlab.knowledge.retrieval import KnowledgeSource, SemanticSearch
from mathlab.model_adapter import ModelAdapter
from mathlab.ops.user_quota import UserQuota
from mathlab.permissions import tool_rights
from mathlab.problems.autoformalization import StatementChecker
from mathlab.problems.golden import GoldenList, GoldenTask, load_golden
from mathlab.search.parallel_candidates import ParallelConfig
from mathlab.search.run_fork import ForkState
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.profiles import ProfileStore
from mathlab.storage.workflows import InMemoryWorkflowStore, WorkflowStore
from mathlab.workflow_post_processing import PostProcessor
from mathlab.workflows import standard_workflows


class RunLauncher:
    """Wires the run services and keeps the executing runs as run controllers.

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
        workflows: Versioned workflows a workflow run may execute (F-22.09); ``None`` holds the
            standard workflows in memory.
        post_processor: Steps of a workflow that post-processes an ended run (F-22.11);
            ``None`` answers such a start with ``UNAVAILABLE``.
        statement_checker: Elaborates the candidates of a problem intake in Lean (F-22.10);
            ``None`` answers such a start with ``UNAVAILABLE``.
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
        workflows: WorkflowStore | None = None,
        post_processor: PostProcessor | None = None,
        statement_checker: StatementChecker | None = None,
    ) -> None:
        golden = golden or load_golden()
        checkers = RunCheckers(checker, artifacts, cache, clock)
        ledger = RunLedger(bus, clock, history, run_ids, user_quota)
        register = ProblemRegister(history, artifacts)
        self.profile_service = ProfileService(bus, clock, profile, profiles)
        self.problems = ProblemImportService(bus, artifacts, clock, register)
        self.sources = SourceImportService(bus, artifacts, clock, register)
        self.executor = RunExecutor(
            bus,
            artifacts,
            clock,
            checkers,
            ledger,
            control_timeout,
            investigators,
            on_run_end,
            on_late_proof,
            ended_runs,
        )
        self.starter = RunStarter(
            model,
            model_name,
            artifacts,
            clock,
            golden,
            history,
            checkers,
            ledger,
            self.executor,
            ComputationPlanner(model, model_name, artifacts, clock, symbolic, numeric),
            self.problems,
            self.profile_service,
            parallel,
            knowledge,
            semantic,
            premises,
        )
        if workflows is None:
            workflows = InMemoryWorkflowStore(tool_rights())
            for name, workflow in standard_workflows().items():
                workflows.save(name, workflow, clock())
        self.workflows = WorkflowRunService(
            workflows,
            artifacts,
            clock,
            checkers,
            ledger,
            self.executor,
            self.starter,
            self.profile_service,
            Engines(symbolic, numeric),
            register,
            post_processor,
            statement_checker,
        )
        self.workflow_standards = WorkflowStandardService(
            workflows, model, model_name, checker, artifacts, clock, golden
        )
        self.forks = ForkService(history, register, self.starter)
        self.proposals = ProposalService(bus, artifacts, clock, checkers, self.executor)
        self.suite = GoldenSuiteService(model, model_name, artifacts, clock, golden, checkers)
        self.controllers = self.executor.controllers
        """Executing runs; pass this mapping to the ``CommandService``."""
        # The shared state of the services, for diagnosis and tests.
        self._targets = checkers.targets
        self._lemmas = checkers.lemmas
        self._created = ledger.created
        self._runs = self.executor.runs
        self._tasks = self.executor.tasks

    async def close(self) -> None:
        """Cancel every executing run and wait until its events are stored (F-00.12)."""
        await self.executor.close()

    async def wait(self, run_id: UUID) -> None:
        """Wait until ``run_id`` has ended; returns at once if it is not executing."""
        await self.executor.wait(run_id)

    def current_profile(self) -> ProfileRef | None:
        """The profile version a run started now references (F-15.12)."""
        return self.profile_service.current_profile()

    async def start(
        self,
        request: StartRunRequest,
        *,
        forked_from: RunFork | None = None,
        fork: ForkState | None = None,
        principal: Principal | None = None,
    ) -> StartedRun:
        """See ``RunStarter.start``."""
        return await self.starter.start(
            request, forked_from=forked_from, fork=fork, principal=principal
        )

    async def start_workflow(
        self, request: StartWorkflowRunRequest, *, principal: Principal | None = None
    ) -> StartedWorkflowRun:
        """See ``WorkflowRunService.start``."""
        return await self.workflows.start(request, principal=principal)

    async def start_intake(
        self, request: StartIntakeRunRequest, *, principal: Principal | None = None
    ) -> StartedIntakeRun:
        """See ``WorkflowRunService.start_intake``."""
        return await self.workflows.start_intake(request, principal=principal)

    async def propose(self, run_id: UUID, request: ProposalRequest) -> ProposalResult:
        """See ``ProposalService.propose``."""
        return await self.proposals.propose(run_id, request)

    async def golden_suite(self, request: GoldenSuiteRequest) -> SuiteResult:
        """See ``GoldenSuiteService.golden_suite``."""
        return await self.suite.golden_suite(request)
