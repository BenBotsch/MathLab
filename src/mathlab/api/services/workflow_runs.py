"""Starting a run that executes a stored workflow version (F-22.09)."""

from collections.abc import Callable
from datetime import datetime
from typing import NamedTuple, Protocol
from uuid import UUID, uuid4

from mathlab.access import Principal
from mathlab.agents.critic_agent import CriticAgent
from mathlab.agents.tactic_generator import VERIFICATION_AGENT, fingerprint
from mathlab.agents.verification_agent import VerificationAgent
from mathlab.api.errors import ApiError, ErrorType
from mathlab.api.run_models import (
    StartedIntakeRun,
    StartedWorkflowRun,
    StartIntakeRunRequest,
    StartWorkflowRunRequest,
)
from mathlab.api.services.checkers import RunCheckers
from mathlab.api.services.computations import COMPUTATION_TIMEOUT_SECONDS
from mathlab.api.services.execution import RunDriver, RunExecutor
from mathlab.api.services.ledger import RunLedger
from mathlab.api.services.profiles import ProfileService
from mathlab.api.services.proposals import PROPOSAL_AGENT
from mathlab.api.services.register import ProblemRegister
from mathlab.api.services.start import RunStarter
from mathlab.attempt_recording import AttemptSpec, current_environment
from mathlab.computing_agents import Engines
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.environment import fingerprint as environment_hash
from mathlab.core.event_types import (
    Payload,
    ProblemCreated,
    ProofStepProposed,
    RunCreated,
    validate_payload,
)
from mathlab.core.event_versions import current_version
from mathlab.core.run import OperatingMode, Run, RunBudget
from mathlab.core.target import ConfirmedStatement
from mathlab.core.workflow import AgentStep, CheckKind, CheckStep, StartInput
from mathlab.engines.lean_check import LeanChecker
from mathlab.engines.verification_cache import CachedChecker
from mathlab.knowledge.knowledge_reuse import TargetLemmas
from mathlab.knowledge.premise_index import PremiseIndex
from mathlab.method_policy import RulePolicy
from mathlab.method_selection import MethodSelectionAgent
from mathlab.methods.registry import CATALOGUE, MethodRegistry
from mathlab.model_adapter import ModelAdapter
from mathlab.orchestrator import Agent, EventSink, Orchestrator
from mathlab.permissions import AgentRole, tool_rights
from mathlab.problems.autoformalization import StatementChecker
from mathlab.problems.golden import GoldenTask
from mathlab.problems.problem_import import EVENT_TYPE, InputFormat
from mathlab.search.parallel_candidates import ParallelConfig
from mathlab.search.search_agent import SearchAgent, SearchTarget
from mathlab.search_budget import SearchBudgetController, SearchLimits
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.events import EventDraft
from mathlab.storage.workflows import UnknownWorkflowError, WorkflowStore, WorkflowVersion
from mathlab.workflow_binding import (
    CRITIC_STEP_AGENT,
    LEMMA_LOOKUP_AGENT,
    METHOD_SELECTION_AGENT,
    PROPOSALS_PER_CANDIDATE,
    RECHECK_AGENT,
    SEARCH_STEP_AGENT,
    VERIFY_AGENT,
    Binding,
    LemmaLookupAgent,
    ProofCheckBinding,
    SearchBinding,
    UnboundStepError,
    checks_lemmas,
    require_bound,
)
from mathlab.workflow_execution import StepHandlers, WorkflowExecutor
from mathlab.workflow_intake import (
    CLARIFY_AGENT,
    CLASSIFY_AGENT,
    EXTRACT_AGENT,
    MAX_PROBLEM_CHARS,
    ClarifyAgent,
    ClassifyAgent,
    ExtractAgent,
    IntakeBinding,
    IntakeState,
)
from mathlab.workflow_intake import FORMALIZE_AGENT as FORMALIZE_CANDIDATE_AGENT
from mathlab.workflow_intake import FormalizeAgent as FormalizeCandidateAgent
from mathlab.workflow_post_processing import (
    PostProcessingBinding,
    PostProcessor,
    post_processing_agents,
)
from mathlab.workflow_refutation import (
    CASES_AGENT,
    CHECK_AGENT,
    FORMALIZE_AGENT,
    RESTRICT_AGENT,
    SOLVER_AGENT,
    CasesAgent,
    CheckAgent,
    FormalizeAgent,
    RefutationBinding,
    RefutationState,
    RestrictAgent,
    SolverAgent,
)

INTAKE_TIMEOUT_SECONDS = 120.0
"""Deadline of one model call and of one elaboration in Lean during a problem intake."""


class WorkflowLaunch(NamedTuple):
    """What an orchestrator needs to run one bound workflow."""

    agents: dict[str, Agent]
    driver: RunDriver
    budget: SearchBudgetController | None


class LaunchInputs(Protocol):
    """What a search takes from outside the workflow; ``RunStarter`` for a run of a person."""

    def model(self, task: GoldenTask | None) -> tuple[ModelAdapter, str]: ...

    def reuse(self, target: ConfirmedStatement) -> TargetLemmas | None: ...

    def premise_index(self) -> PremiseIndex | None: ...


class WorkflowLauncher:
    """Builds the agents and the driver that execute a stored workflow version."""

    def __init__(
        self,
        workflows: WorkflowStore,
        artifacts: ArtifactStore,
        clock: Callable[[], datetime],
        checkers: RunCheckers,
        inputs: LaunchInputs,
    ) -> None:
        self._workflows = workflows
        self._artifacts = artifacts
        self._clock = clock
        self._checkers = checkers
        self._inputs = inputs

    async def _execute(
        self,
        stored: WorkflowVersion,
        handlers: StepHandlers,
        orchestrator: Orchestrator,
        sink: EventSink,
        run: Run,
        seed: int,
        environment: str,
    ) -> None:
        executor = WorkflowExecutor(
            self._workflows,
            sink.append,
            handlers,
            environment_fingerprint=environment,
            tool_rights=tool_rights(),
            clock=self._clock,
        )
        await executor.execute(
            stored.ref,
            run_id=run.id,
            seed=seed,
            mode=run.mode,
            trace_id=orchestrator.trace_id,
            problem_id=run.problem_id,
        )

    def _recorder(
        self, run: Run, orchestrator: Orchestrator, sink: EventSink
    ) -> Callable[[str, Payload], None]:
        """Writes the events of a driver that no agent may write."""

        def record(type_: str, payload: Payload) -> None:
            sink.append(
                EventDraft(
                    event_id=uuid4(),
                    timestamp=self._clock(),
                    type=type_,
                    schema_version=current_version(type_),
                    run_id=run.id,
                    trace_id=orchestrator.trace_id,
                    payload=payload.model_dump(mode="json"),
                    problem_id=run.problem_id,
                )
            )

        return record

    def _verification_agent(
        self,
        checker: LeanChecker | CachedChecker,
        environment: str,
        lemma_checker: LeanChecker | CachedChecker | None = None,
    ) -> VerificationAgent:
        return VerificationAgent(
            checker,
            self._artifacts,
            environment_fingerprint=environment,
            lemma_checker=lemma_checker,
            clock=self._clock,
        )

    def proof_launch(
        self,
        run: Run,
        target: ConfirmedStatement,
        attempt_id: UUID,
        stored: WorkflowVersion,
        proof: str,
        seed: int,
    ) -> WorkflowLaunch:
        environment = environment_hash(current_environment())
        step_id = uuid4()

        async def drive(orchestrator: Orchestrator, sink: EventSink) -> None:
            proposed = ProofStepProposed(
                step_id=step_id,
                attempt_id=attempt_id,
                tactic=proof,
                state_before_fingerprint=fingerprint(target.lean_code),
                raw_response=proof,
                sources=(),
                library_references=(),
            )
            sink.append(
                EventDraft(
                    event_id=uuid4(),
                    timestamp=self._clock(),
                    type="proof.step.proposed",
                    schema_version=current_version("proof.step.proposed"),
                    run_id=run.id,
                    trace_id=orchestrator.trace_id,
                    payload=proposed.model_dump(mode="json"),
                    problem_id=target.problem_id,
                    agent_id=PROPOSAL_AGENT,
                )
            )
            rechecks = any(
                isinstance(step, CheckStep) and CheckKind.INDEPENDENT_RECHECK in step.checks
                for step in stored.workflow.steps
            )
            binding = ProofCheckBinding(
                orchestrator,
                target,
                proof,
                step_id=step_id,
                attempt_id=attempt_id,
                rechecks=rechecks,
            )
            await self._execute(
                stored, binding.handlers(), orchestrator, sink, run, seed, environment
            )

        agents: dict[str, Agent] = {
            VERIFY_AGENT: self._verification_agent(self._checkers.checker, environment),
            RECHECK_AGENT: self._verification_agent(self._checkers.uncached, environment),
        }
        return WorkflowLaunch(agents, drive, None)

    def search_launch(
        self,
        run: Run,
        target: ConfirmedStatement,
        attempt_id: UUID,
        stored: WorkflowVersion,
        task: GoldenTask | None,
        seed: int,
    ) -> WorkflowLaunch:
        environment = environment_hash(current_environment())
        calls = run.budget.max_model_calls
        budget = SearchBudgetController(
            SearchLimits(max_iterations=max(calls, 1), branch_iterations=max(calls, 1))
        )
        width = max(
            step.parallel
            for step in stored.workflow.steps
            if isinstance(step, AgentStep) and step.role == AgentRole.TACTIC_GENERATOR.value
        )
        model, model_name = self._inputs.model(task)
        knowledge = self._inputs.reuse(target)
        cell = [seed]
        search = SearchAgent(
            model,
            self._checkers.checker,
            SearchTarget(
                statement_id=target.id,
                statement_hash=target.statement_hash,
                lean_statement=target.lean_code,
                attempt_id=attempt_id,
            ),
            budget,
            model_name=model_name,
            max_proposals=width * PROPOSALS_PER_CANDIDATE,
            seed=lambda: cell[0],
            attempts=AttemptSpec(
                problem_id=target.problem_id,
                budget=AttemptBudget(
                    model_calls=max(calls, 1),
                    tokens=None,
                    runtime_seconds=run.budget.max_runtime_seconds,
                ),
                environment=current_environment(),
            ),
            lemmas=self._checkers.lemmas,
            imports=target.imports,
            clock=self._clock,
            parallel=ParallelConfig(width=width),
            knowledge=knowledge,
            premises=self._inputs.premise_index(),
        )
        critic = CriticAgent(model, model_name=model_name)
        registry = MethodRegistry()
        registry.load_directory(CATALOGUE)
        # Every workflow run is a BLIND_REDISCOVERY, for which the learned policy cannot be built.
        # Success rates are not read either: they would include runs on the same problem.
        methods = MethodSelectionAgent(
            registry,
            RulePolicy(registry, experience=None),
            problem_id=target.problem_id,
            lean_statement=target.lean_code,
        )
        agents: dict[str, Agent] = {
            SEARCH_STEP_AGENT: search,
            CRITIC_STEP_AGENT: critic,
            METHOD_SELECTION_AGENT: methods,
            VERIFICATION_AGENT: self._verification_agent(
                self._checkers.checker, environment, self._checkers.lemma_checker
            ),
        }
        if knowledge is not None:
            agents[LEMMA_LOOKUP_AGENT] = LemmaLookupAgent(knowledge, target.lean_code)

        async def drive(orchestrator: Orchestrator, sink: EventSink) -> None:
            binding = SearchBinding(
                orchestrator,
                target,
                search,
                critic,
                methods,
                seed=cell,
                lookup=knowledge is not None,
            )
            await self._execute(
                stored, binding.handlers(), orchestrator, sink, run, seed, environment
            )

        return WorkflowLaunch(agents, drive, budget)

    def refutation_launch(
        self,
        run: Run,
        target: ConfirmedStatement,
        stored: WorkflowVersion,
        engines: Engines,
        seed: int,
    ) -> WorkflowLaunch:
        assert engines.symbolic is not None and engines.numeric is not None  # see start
        environment = environment_hash(current_environment())
        state = RefutationState(target)
        timeout = min(COMPUTATION_TIMEOUT_SECONDS, run.budget.max_runtime_seconds / 2)
        clock = self._clock

        def checker_for(goal: ConfirmedStatement) -> LeanChecker | CachedChecker:
            return self._checkers.factory({goal.id: goal}.get)

        agents: dict[str, Agent] = {
            FORMALIZE_AGENT: FormalizeAgent(state, timeout_seconds=timeout, clock=clock),
            CASES_AGENT: CasesAgent(
                state, engines.numeric, self._artifacts, timeout_seconds=timeout, clock=clock
            ),
            SOLVER_AGENT: SolverAgent(
                state, engines.symbolic[1], timeout_seconds=timeout, clock=clock
            ),
            CHECK_AGENT: CheckAgent(
                state,
                checker_for,
                self._artifacts,
                environment,
                timeout_seconds=timeout,
                clock=clock,
            ),
            RESTRICT_AGENT: RestrictAgent(state, timeout_seconds=timeout, clock=clock),
        }

        async def drive(orchestrator: Orchestrator, sink: EventSink) -> None:
            record = self._recorder(run, orchestrator, sink)
            binding = RefutationBinding(orchestrator, state, record, clock)
            await self._execute(
                stored, binding.handlers(), orchestrator, sink, run, seed, environment
            )

        return WorkflowLaunch(agents, drive, None)

    def post_processing_launch(
        self,
        run: Run,
        source: UUID,
        stored: WorkflowVersion,
        processor: PostProcessor,
        seed: int,
    ) -> WorkflowLaunch:
        workers = post_processing_agents(processor, source)
        agents: dict[str, Agent] = dict(workers)
        environment = environment_hash(current_environment())
        lemmas = self._checkers.lemmas
        if checks_lemmas(stored.workflow):
            # It knows lemma targets only, so this run can never check the target of its source.
            agents[VERIFY_AGENT] = self._verification_agent(
                self._checkers.uncached_lemmas, environment
            )

        async def drive(orchestrator: Orchestrator, sink: EventSink) -> None:
            record = self._recorder(run, orchestrator, sink)
            binding = PostProcessingBinding(
                orchestrator,
                workers,
                source,
                record,
                lambda lemma: lemmas.confirm(lemma.lean_statement, lemma.imports, self._clock()),
            )
            await self._execute(
                stored, binding.handlers(), orchestrator, sink, run, seed, environment
            )

        return WorkflowLaunch(agents, drive, None)

    def intake_launch(
        self,
        run: Run,
        text: str,
        stored: WorkflowVersion,
        checker: StatementChecker,
        seed: int,
    ) -> WorkflowLaunch:
        state = IntakeState(run.problem_id, text)
        model, name = self._inputs.model(None)
        timeout = min(INTAKE_TIMEOUT_SECONDS, run.budget.max_runtime_seconds / 2)
        clock = self._clock
        agents: dict[str, Agent] = {
            EXTRACT_AGENT: ExtractAgent(
                state, model, model_name=name, timeout_seconds=timeout, clock=clock
            ),
            CLARIFY_AGENT: ClarifyAgent(state, clock),
            FORMALIZE_CANDIDATE_AGENT: FormalizeCandidateAgent(
                state, model, checker, model_name=name, timeout_seconds=timeout, clock=clock
            ),
            CLASSIFY_AGENT: ClassifyAgent(state, clock),
        }
        visits = next(
            (s.max_visits for s in stored.workflow.steps if s.id == FORMALIZE_CANDIDATE_AGENT), None
        )

        async def drive(orchestrator: Orchestrator, sink: EventSink) -> None:
            record = self._recorder(run, orchestrator, sink)
            binding = IntakeBinding(orchestrator, state, record, visits=visits)
            environment = environment_hash(current_environment())
            await self._execute(
                stored, binding.handlers(), orchestrator, sink, run, seed, environment
            )

        return WorkflowLaunch(agents, drive, None)


class WorkflowRunService:
    """Builds a run from a workflow version and hands it to the executor."""

    def __init__(
        self,
        workflows: WorkflowStore,
        artifacts: ArtifactStore,
        clock: Callable[[], datetime],
        checkers: RunCheckers,
        ledger: RunLedger,
        executor: RunExecutor,
        starter: RunStarter,
        profiles: ProfileService,
        engines: Engines,
        register: ProblemRegister,
        post_processor: PostProcessor | None = None,
        statement_checker: StatementChecker | None = None,
    ) -> None:
        self._workflows = workflows
        self._artifacts = artifacts
        self._register = register
        self._statement_checker = statement_checker
        self._clock = clock
        self._ledger = ledger
        self._executor = executor
        self._starter = starter
        self._profiles = profiles
        self._engines = engines
        self._post_processor = post_processor
        self._launcher = WorkflowLauncher(workflows, artifacts, clock, checkers, starter)

    def _version(self, name: str, version: int | None) -> WorkflowVersion:
        try:
            if version is not None:
                return self._workflows.get(name, version)
            standard = self._workflows.standard(name)
            if standard is not None:
                return standard
            stored = self._workflows.versions(name)
            if not stored:
                raise UnknownWorkflowError(f"unknown workflow {name!r}")
            return stored[-1]
        except UnknownWorkflowError as error:
            raise ApiError(ErrorType.NOT_FOUND, str(error)) from None

    async def start(
        self, request: StartWorkflowRunRequest, *, principal: Principal | None = None
    ) -> StartedWorkflowRun:
        """Start the workflow on a confirmed target or an ended run; it ends by itself.

        Raises:
            ApiError: ``NOT_FOUND`` for an unknown workflow, task, problem or source run,
                ``CONFLICT`` for a workflow this server cannot execute, a problem intake, an
                unconfirmed statement or a source run that has not ended,
                ``FORBIDDEN`` over the user quota,
                ``UNAVAILABLE`` if ``run.created`` cannot be stored, a refutation has no engine
                for its search or the server has no post-processing.
        """
        stored = self._version(request.workflow, request.version)
        workflow, mode = stored.workflow, OperatingMode.BLIND_REDISCOVERY
        binding = self._binding(stored)
        if binding is Binding.INTAKE:
            raise ApiError(
                ErrorType.CONFLICT,
                f"workflow {request.workflow!r} takes a problem in; start it as an intake run",
            )
        if (binding is Binding.POST_PROCESSING) != (request.source_run_id is not None):
            raise ApiError(
                ErrorType.CONFLICT,
                f"workflow {request.workflow!r} "
                + (
                    "works on an ended run and needs source_run_id"
                    if request.source_run_id is None
                    else "does not work on an ended run"
                ),
            )
        if request.source_run_id is not None:
            return await self._post_process(request, request.source_run_id, stored, principal)
        # A conjecture is a statement a person confirmed as the intended one, not as true.
        refutes = binding is Binding.REFUTATION
        expected = StartInput.CONJECTURE if refutes else StartInput.CONFIRMED_STATEMENT
        if workflow.start.input is not expected or (
            workflow.start.modes and mode not in workflow.start.modes
        ):
            raise ApiError(
                ErrorType.CONFLICT,
                f"workflow {request.workflow!r} does not start from a "
                + ("conjecture" if refutes else "confirmed statement"),
            )
        if (binding is Binding.PROOF) != (request.proof is not None):
            reason = "refutes a statement" if refutes else "searches its proof itself"
            raise ApiError(
                ErrorType.CONFLICT,
                f"workflow {request.workflow!r} "
                + ("needs a proof" if request.proof is None else reason),
            )
        if refutes and (self._engines.symbolic is None or self._engines.numeric is None):
            raise ApiError(
                ErrorType.UNAVAILABLE, "a refutation needs the symbolic and numeric engine images"
            )
        task, target, title, natural_statement = self._starter.confirmed_target(
            request.golden_task_id, request.problem_id
        )
        run = self._run(stored, target.problem_id, mode)
        created = RunCreated(
            problem_id=target.problem_id,
            title=title,
            mode=run.mode,
            max_model_calls=run.budget.max_model_calls,
            max_tokens=None,
            max_runtime_seconds=run.budget.max_runtime_seconds,
            natural_statement=natural_statement,
            statement_id=target.id,
            statement_hash=target.statement_hash,
            lean_code=target.lean_code,
            profile=self._profiles.current_profile(),
            started_by=None if principal is None else principal.name,
            project=request.project,
        )
        attempt_id = uuid4()
        if refutes:
            launch = self._launcher.refutation_launch(
                run, target, stored, self._engines, request.seed
            )
        elif request.proof is not None:
            launch = self._launcher.proof_launch(
                run, target, attempt_id, stored, request.proof, request.seed
            )
        else:
            launch = self._launcher.search_launch(
                run, target, attempt_id, stored, task, request.seed
            )
        # No await lies between the check and the ledger entry, see ``RunStarter.start``.
        self._ledger.check_quota(principal, created)
        await self._executor.launch(
            run,
            created,
            target,
            attempt_id,
            agents=launch.agents,
            computing={},
            tasks=[],
            search=launch.budget,
            waiter=None,
            driver=launch.driver,
        )
        return StartedWorkflowRun(
            run_id=run.id,
            problem_id=target.problem_id,
            statement_id=target.id,
            golden_task_id="" if task is None else task.id,
            workflow=stored.ref,
        )

    @staticmethod
    def _binding(stored: WorkflowVersion) -> Binding:
        try:
            return require_bound(stored.workflow)
        except UnboundStepError as error:
            raise ApiError(ErrorType.CONFLICT, f"workflow {stored.ref.name!r}: {error}") from None

    async def start_intake(
        self, request: StartIntakeRunRequest, *, principal: Principal | None = None
    ) -> StartedIntakeRun:
        """Start a problem intake on the text of an imported problem (F-22.10).

        The run has no statement: its candidate is a proposal until a person confirms one. It
        waits for the answer of a person wherever the text has several readings.

        Raises:
            ApiError: ``NOT_FOUND`` for an unknown workflow or problem, ``CONFLICT`` for a
                workflow that takes no problem in and for a problem that is no text or too long,
                ``FORBIDDEN`` over the user quota, ``UNAVAILABLE`` if ``run.created`` cannot be
                stored or the server has no Lean to elaborate a candidate.
        """
        name, mode = request.workflow, OperatingMode.BLIND_REDISCOVERY
        stored = self._version(name, request.version)
        if self._binding(stored) is not Binding.INTAKE:
            raise ApiError(ErrorType.CONFLICT, f"workflow {name!r} takes no problem in")
        if stored.workflow.start.modes and mode not in stored.workflow.start.modes:
            raise ApiError(ErrorType.CONFLICT, f"workflow {name!r} may not start in mode {mode}")
        if self._statement_checker is None:
            raise ApiError(ErrorType.UNAVAILABLE, "a problem intake needs the Lean sandbox")
        problem, text = self._problem_text(request.problem_id)
        run = self._run(stored, problem.problem_id, mode)
        created = RunCreated(
            problem_id=problem.problem_id,
            title=problem.title,
            mode=run.mode,
            max_model_calls=run.budget.max_model_calls,
            max_tokens=None,
            max_runtime_seconds=run.budget.max_runtime_seconds,
            natural_statement=text,
            profile=self._profiles.current_profile(),
            started_by=None if principal is None else principal.name,
            project=request.project,
        )
        launch = self._launcher.intake_launch(
            run, text, stored, self._statement_checker, request.seed
        )
        # No await lies between the check and the ledger entry, see ``RunStarter.start``.
        self._ledger.check_quota(principal, created)
        await self._executor.launch(
            run,
            created,
            None,
            uuid4(),
            agents=launch.agents,
            computing={},
            tasks=[],
            search=None,
            waiter=None,
            driver=launch.driver,
        )
        return StartedIntakeRun(run_id=run.id, problem_id=problem.problem_id, workflow=stored.ref)

    def _problem_text(self, problem_id: UUID) -> tuple[ProblemCreated, str]:
        """The registered problem and its archived original, if an intake can read it."""
        for event in self._register.events():
            if event.type != EVENT_TYPE or event.problem_id != problem_id:
                continue
            problem = validate_payload(event)
            assert isinstance(problem, ProblemCreated)
            if problem.input_format == InputFormat.LEAN.value or problem.original is None:
                raise ApiError(
                    ErrorType.CONFLICT, f"problem {problem_id} is no text; it needs no intake"
                )
            text = self._artifacts.get(problem.original).decode("utf-8")
            if len(text) > MAX_PROBLEM_CHARS:
                raise ApiError(
                    ErrorType.CONFLICT,
                    f"the text has {len(text)} characters, an intake reads {MAX_PROBLEM_CHARS}",
                )
            return problem, text
        raise ApiError(ErrorType.NOT_FOUND, f"unknown problem {problem_id}")

    def _run(self, stored: WorkflowVersion, problem_id: UUID, mode: OperatingMode) -> Run:
        budget = stored.workflow.budget
        assert budget is not None  # stored workflows are valid (F-22.03)
        return Run(
            id=uuid4(),
            version=1,
            created_at=self._clock(),
            problem_id=problem_id,
            mode=mode,
            budget=RunBudget(
                max_model_calls=budget.max_model_calls,
                max_runtime_seconds=budget.max_runtime_seconds,
            ),
        )

    async def _post_process(
        self,
        request: StartWorkflowRunRequest,
        source_id: UUID,
        stored: WorkflowVersion,
        principal: Principal | None,
    ) -> StartedWorkflowRun:
        """Start a post-processing workflow on the ended run ``source_id`` (F-22.11).

        The new run takes problem, statement and mode from the source and has no target of its
        own, because it checks no proof of it; extracted lemmas are statements of their own
        (F-25.08).
        """
        if request.proof is not None:
            raise ApiError(ErrorType.CONFLICT, f"workflow {request.workflow!r} takes no proof")
        if self._post_processor is None:
            raise ApiError(ErrorType.UNAVAILABLE, "post-processing not configured")
        if checks_lemmas(stored.workflow) and not self._post_processor.extracts_lemmas:
            raise ApiError(ErrorType.UNAVAILABLE, "lemma extraction not configured")
        history = self._post_processor.history(source_id)
        source = self._ledger.run_created(source_id)
        if source is None:
            raise ApiError(ErrorType.NOT_FOUND, f"no run {source_id} with a run.created")
        if source.post_processes is not None:
            raise ApiError(
                ErrorType.CONFLICT, f"run {source_id} is a post-processing itself and has no result"
            )
        if source.statement_id is None:
            raise ApiError(
                ErrorType.CONFLICT, f"run {source_id} took a problem in and proved nothing"
            )
        # An executing run is in ``tasks`` until its own post-processing has finished.
        if source_id in self._executor.tasks or all(e.type != "run.completed" for e in history):
            raise ApiError(ErrorType.CONFLICT, f"run {source_id} has not ended yet")
        modes = stored.workflow.start.modes
        if modes and source.mode not in modes:
            raise ApiError(
                ErrorType.CONFLICT,
                f"workflow {request.workflow!r} may not start in mode {source.mode}",
            )
        run = self._run(stored, source.problem_id, source.mode)
        created = RunCreated(
            problem_id=source.problem_id,
            title=source.title,
            mode=run.mode,
            max_model_calls=run.budget.max_model_calls,
            max_tokens=None,
            max_runtime_seconds=run.budget.max_runtime_seconds,
            natural_statement=source.natural_statement,
            statement_id=source.statement_id,
            statement_hash=source.statement_hash,
            lean_code=source.lean_code,
            latex=source.latex,
            profile=self._profiles.current_profile(),
            started_by=None if principal is None else principal.name,
            project=request.project or source.project,
            post_processes=source_id,
        )
        launch = self._launcher.post_processing_launch(
            run, source_id, stored, self._post_processor, request.seed
        )
        # No await lies between the check and the ledger entry, see ``RunStarter.start``.
        self._ledger.check_quota(principal, created)
        await self._executor.launch(
            run,
            created,
            None,
            uuid4(),
            agents=launch.agents,
            computing={},
            tasks=[],
            search=None,
            waiter=None,
            driver=launch.driver,
        )
        return StartedWorkflowRun(
            run_id=run.id,
            problem_id=source.problem_id,
            statement_id=source.statement_id,
            golden_task_id="",  # it works on a run, not on a task
            workflow=stored.ref,
        )


__all__ = ["LaunchInputs", "WorkflowLaunch", "WorkflowLauncher", "WorkflowRunService"]
