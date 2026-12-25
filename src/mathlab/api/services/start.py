"""Starting an attempt on a golden task or an imported problem (F-14.12)."""

from collections.abc import Callable
from datetime import datetime
from uuid import UUID, uuid4

from mathlab.access import (
    Principal,
)
from mathlab.api.errors import ApiError, ErrorType
from mathlab.api.run_models import StartedRun, StartRunRequest
from mathlab.api.services.checkers import RunCheckers
from mathlab.api.services.computations import ComputationPlanner
from mathlab.api.services.execution import RunExecutor
from mathlab.api.services.ledger import RunLedger
from mathlab.api.services.problem_imports import ProblemImportService
from mathlab.api.services.profiles import ProfileService
from mathlab.benchmarks.golden_suite import (
    confirm_task,
    prepare_run,
)
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    RunCreated,
    RunFork,
)
from mathlab.core.run import (
    OperatingMode,
    Run,
    RunBudget,
)
from mathlab.core.target import ConfirmedStatement
from mathlab.knowledge.knowledge_reuse import TargetLemmas, blind_reuse
from mathlab.knowledge.premise_index import PremiseIndex, PremiseSource
from mathlab.knowledge.retrieval import KnowledgeSource, SemanticSearch
from mathlab.model_adapter import ModelAdapter
from mathlab.orchestrator import Agent, AgentTask
from mathlab.problems.golden import GoldenList, GoldenTask
from mathlab.problems.problem_import import (
    PROBLEM_STREAM_ID,
)
from mathlab.problems.problem_variants import ProblemVariantProjection
from mathlab.proposal_run import PROPOSAL_WAITER, ProposalWaiter
from mathlab.search.parallel_candidates import ParallelConfig
from mathlab.search.run_fork import ForkState
from mathlab.search_budget import SearchBudgetController, SearchLimits
from mathlab.storage.artifacts import ArtifactStore


class RunStarter:
    """Builds a run from a start request and hands it to the executor."""

    def __init__(
        self,
        model: Callable[[GoldenTask | None], ModelAdapter],
        model_name: str,
        artifacts: ArtifactStore,
        clock: Callable[[], datetime],
        golden: GoldenList,
        history: Callable[[UUID], list[EventEnvelope]] | None,
        checkers: RunCheckers,
        ledger: RunLedger,
        executor: RunExecutor,
        computations: ComputationPlanner,
        problems: ProblemImportService,
        profiles: ProfileService,
        parallel: ParallelConfig | None,
        knowledge: KnowledgeSource | None,
        semantic: SemanticSearch | None,
        premises: PremiseSource | None,
    ) -> None:
        self._model = model
        self._model_name = model_name
        self._artifacts = artifacts
        self._clock = clock
        self._golden = golden
        self._history = history
        self._checkers = checkers
        self._ledger = ledger
        self._executor = executor
        self._computations = computations
        self._problems = problems
        self._profiles = profiles
        self._parallel = parallel
        self._knowledge = knowledge
        self._semantic = semantic
        self._premises = premises

    def _task(self, task_id: str) -> GoldenTask:
        for task in self._golden.tasks:
            if task.id == task_id:
                return task
        raise ApiError(ErrorType.NOT_FOUND, f"unknown golden task {task_id!r}")

    def confirmed_target(
        self, golden_task_id: str | None, problem_id: UUID | None
    ) -> tuple[GoldenTask | None, ConfirmedStatement, str, str | None]:
        """Golden task if any, confirmed target, title and informal statement of a start.

        Raises:
            ApiError: ``NOT_FOUND`` for an unknown task or problem, ``CONFLICT`` if no person
                confirmed the problem's statement.
        """
        if golden_task_id is not None:
            task = self._task(golden_task_id)
            return task, confirm_task(task, self._clock()), task.id, task.natural_statement
        assert problem_id is not None  # validated by the request
        return (None, *self._problems.target(problem_id))

    def model(self, task: GoldenTask | None) -> tuple[ModelAdapter, str]:
        """Model adapter and model name of a start on ``task``."""
        return self._model(task), self._model_name

    def premise_index(self) -> PremiseIndex | None:
        return None if self._premises is None else self._premises()

    def reuse(self, target: ConfirmedStatement) -> TargetLemmas | None:
        """Lemmas a run on ``target`` may reuse (ADR-0013; F-10.22).

        A run on the same statement counts as a run on the target's problem, whatever problem id
        it got: a golden task gets a new one at every start (F-10.23).
        """
        if self._knowledge is None:
            return None

        def run_problem(run_id: UUID) -> UUID | None:
            created = self._ledger.run_created(run_id)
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
        task, target, title, natural_statement = self.confirmed_target(
            request.golden_task_id, request.problem_id
        )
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
                self._checkers.checker,
                self._artifacts,
                budget,
                self._model_name,
                attempt_id,
                self._clock,
                search=search,
                lemmas=(self._checkers.lemmas, self._checkers.lemma_checker),
                parallel=self._parallel,
                fork=fork,
                knowledge=self.reuse(target),
                premises=self.premise_index(),
            )
        computing, computations = self._computations.plan(
            title,
            target,
            request.runtime_seconds,
            task,
            request.studies,
            ask_model=not request.proposals_only,
        )
        # Model calls of computing agents count against the run, so the limit rises by them;
        # otherwise the run could end on its model call budget while the last proposal of the
        # search is checked (F-07.23).
        extra_calls = 0 if request.proposals_only else self._computations.model_calls(computing)
        run = run.model_copy(
            update={
                "budget": run.budget.model_copy(
                    update={
                        "max_model_calls": run.budget.max_model_calls + extra_calls,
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
            profile=self._profiles.current_profile(),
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
        self._ledger.check_quota(principal, created)
        await self._executor.launch(
            run,
            created,
            target,
            attempt_id,
            agents=agents,
            computing=computing,
            tasks=[start, *computations],
            search=search,
            waiter=waiter,
        )
        return StartedRun(
            run_id=run.id,
            problem_id=target.problem_id,
            statement_id=target.id,
            golden_task_id="" if task is None else task.id,
        )
