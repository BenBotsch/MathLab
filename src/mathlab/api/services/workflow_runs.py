"""Starting a run that executes a stored workflow version (F-22.09)."""

from collections.abc import Callable
from datetime import datetime
from uuid import uuid4

from mathlab.access import Principal
from mathlab.agents.tactic_generator import fingerprint
from mathlab.agents.verification_agent import VerificationAgent
from mathlab.api.errors import ApiError, ErrorType
from mathlab.api.run_models import StartedWorkflowRun, StartWorkflowRunRequest
from mathlab.api.services.checkers import RunCheckers
from mathlab.api.services.execution import RunExecutor
from mathlab.api.services.ledger import RunLedger
from mathlab.api.services.profiles import ProfileService
from mathlab.api.services.proposals import PROPOSAL_AGENT
from mathlab.api.services.start import RunStarter
from mathlab.attempt_recording import current_environment
from mathlab.core.environment import fingerprint as environment_hash
from mathlab.core.event_types import ProofStepProposed, RunCreated
from mathlab.core.event_versions import current_version
from mathlab.core.run import OperatingMode, Run, RunBudget
from mathlab.core.workflow import StartInput
from mathlab.orchestrator import EventSink, Orchestrator
from mathlab.permissions import tool_rights
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.events import EventDraft
from mathlab.storage.workflows import UnknownWorkflowError, WorkflowStore, WorkflowVersion
from mathlab.workflow_binding import (
    RECHECK_AGENT,
    VERIFY_AGENT,
    ProofCheckBinding,
    UnboundStepError,
    require_bound,
)
from mathlab.workflow_execution import WorkflowExecutor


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
    ) -> None:
        self._workflows = workflows
        self._artifacts = artifacts
        self._clock = clock
        self._checkers = checkers
        self._ledger = ledger
        self._executor = executor
        self._starter = starter
        self._profiles = profiles

    def _version(self, name: str, version: int | None) -> WorkflowVersion:
        try:
            if version is not None:
                return self._workflows.get(name, version)
            stored = self._workflows.versions(name)
            if not stored:
                raise UnknownWorkflowError(f"unknown workflow {name!r}")
            return stored[-1]
        except UnknownWorkflowError as error:
            raise ApiError(ErrorType.NOT_FOUND, str(error)) from None

    async def start(
        self, request: StartWorkflowRunRequest, *, principal: Principal | None = None
    ) -> StartedWorkflowRun:
        """Start the workflow on a confirmed target; it runs until it ends by itself.

        Raises:
            ApiError: ``NOT_FOUND`` for an unknown workflow, task or problem, ``CONFLICT`` for a
                workflow this server cannot execute or an unconfirmed statement, ``FORBIDDEN``
                over the user quota, ``UNAVAILABLE`` if ``run.created`` cannot be stored.
        """
        stored = self._version(request.workflow, request.version)
        workflow, mode = stored.workflow, OperatingMode.BLIND_REDISCOVERY
        try:
            require_bound(workflow)
        except UnboundStepError as error:
            raise ApiError(ErrorType.CONFLICT, f"workflow {request.workflow!r}: {error}") from None
        if workflow.start.input is not StartInput.CONFIRMED_STATEMENT or (
            workflow.start.modes and mode not in workflow.start.modes
        ):
            raise ApiError(
                ErrorType.CONFLICT,
                f"workflow {request.workflow!r} does not start from a confirmed statement",
            )
        task, target, title, natural_statement = self._starter.confirmed_target(
            request.golden_task_id, request.problem_id
        )
        budget = workflow.budget
        assert budget is not None  # stored workflows are valid (F-22.03)
        run = Run(
            id=uuid4(),
            version=1,
            created_at=self._clock(),
            problem_id=target.problem_id,
            mode=mode,
            budget=RunBudget(
                max_model_calls=budget.max_model_calls,
                max_runtime_seconds=budget.max_runtime_seconds,
            ),
        )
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
        environment = environment_hash(current_environment())
        verifiers = {
            agent_id: VerificationAgent(
                checker,
                self._artifacts,
                environment_fingerprint=environment,
                clock=self._clock,
            )
            for agent_id, checker in (
                (VERIFY_AGENT, self._checkers.checker),
                (RECHECK_AGENT, self._checkers.uncached),
            )
        }
        step_id, attempt_id = uuid4(), uuid4()

        async def drive(orchestrator: Orchestrator, sink: EventSink) -> None:
            proposed = ProofStepProposed(
                step_id=step_id,
                attempt_id=attempt_id,
                tactic=request.proof,
                state_before_fingerprint=fingerprint(target.lean_code),
                raw_response=request.proof,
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
            binding = ProofCheckBinding(
                orchestrator, target, request.proof, step_id=step_id, attempt_id=attempt_id
            )
            executor = WorkflowExecutor(
                self._workflows,
                sink.append,
                binding.handlers(),
                environment_fingerprint=environment,
                tool_rights=tool_rights(),
                clock=self._clock,
            )
            await executor.execute(
                stored.ref,
                run_id=run.id,
                seed=request.seed,
                mode=mode,
                trace_id=orchestrator.trace_id,
                problem_id=target.problem_id,
            )

        # No await lies between the check and the ledger entry, see ``RunStarter.start``.
        self._ledger.check_quota(principal, created)
        await self._executor.launch(
            run,
            created,
            target,
            attempt_id,
            agents=dict(verifiers),
            computing={},
            tasks=[],
            search=None,
            waiter=None,
            driver=drive,
        )
        return StartedWorkflowRun(
            run_id=run.id,
            problem_id=target.problem_id,
            statement_id=target.id,
            golden_task_id="" if task is None else task.id,
            workflow=stored.ref,
        )
