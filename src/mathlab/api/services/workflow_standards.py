"""Setting the standard version of a workflow after its golden comparison (F-22.05).

The comparison runs the candidate and the standard of the moment over the cases of
``mathlab.benchmarks.workflow_suite``. These runs are measurements: their events stay in memory,
they reuse no knowledge or cached verdict, and no run of the server appears.
"""

import functools
from collections.abc import Callable
from datetime import datetime
from uuid import UUID, uuid4

from mathlab.access import Principal
from mathlab.api.errors import ApiError, ErrorType
from mathlab.api.run_models import PromoteWorkflowRequest, WorkflowPromotion
from mathlab.api.services.checkers import RunCheckers, TargetLookup
from mathlab.api.services.workflow_runs import WorkflowLauncher
from mathlab.attempt_recording import current_environment
from mathlab.benchmarks.golden_suite import EventList, confirm_task
from mathlab.benchmarks.workflow_suite import ProofCase, load_workflow_suite
from mathlab.core.environment import fingerprint as environment_hash
from mathlab.core.payloads.workflow import WorkflowRunFinished
from mathlab.core.run import OperatingMode, Run, RunBudget, RunStatus
from mathlab.core.target import ConfirmedStatement
from mathlab.core.workflow import StartInput
from mathlab.core.workflow_comparison import CaseResult, WorkflowComparison
from mathlab.engines.lean_check import LeanChecker
from mathlab.model_adapter import ModelAdapter
from mathlab.orchestrator import Orchestrator
from mathlab.problems.golden import GoldenList, GoldenTask
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.workflows import (
    PromotionRefusedError,
    UnknownWorkflowError,
    WorkflowStore,
    WorkflowVersion,
)
from mathlab.workflow_binding import Binding, UnboundStepError, require_bound
from mathlab.workflow_execution import decisions

SEED = 0


class _Isolated:
    """Launch inputs of a comparison: the model, and nothing earlier runs have learnt."""

    def __init__(self, model: Callable[[GoldenTask | None], ModelAdapter], name: str) -> None:
        self._model = model
        self._name = name

    def model(self, task: GoldenTask | None) -> tuple[ModelAdapter, str]:
        return self._model(task), self._name

    def reuse(self, target: ConfirmedStatement) -> None:
        return None

    def premise_index(self) -> None:
        return None


class WorkflowStandardService:
    """Compares a workflow version with the standard and sets it if the comparison allows."""

    def __init__(
        self,
        workflows: WorkflowStore,
        model: Callable[[GoldenTask | None], ModelAdapter],
        model_name: str,
        checker: Callable[[TargetLookup], LeanChecker],
        artifacts: ArtifactStore,
        clock: Callable[[], datetime],
        golden: GoldenList,
    ) -> None:
        self._workflows = workflows
        self._inputs = _Isolated(model, model_name)
        self._model_name = model_name
        self._checker = checker
        self._artifacts = artifacts
        self._clock = clock
        self._golden = golden

    async def promote(
        self, request: PromoteWorkflowRequest, *, principal: Principal | None = None
    ) -> WorkflowPromotion:
        """Compare the version on the golden cases, record that and set it as standard.

        Raises:
            ApiError: ``NOT_FOUND`` for an unknown workflow or version, ``CONFLICT`` for the
                current standard or a workflow this server cannot execute, ``UNAVAILABLE`` if a
                run of the comparison fails; nothing is recorded then.
        """
        name = request.workflow
        try:
            if request.version is not None:
                candidate = self._workflows.get(name, request.version)
            elif versions := self._workflows.versions(name):
                candidate = versions[-1]
            else:
                raise UnknownWorkflowError(f"unknown workflow {name!r}")
        except UnknownWorkflowError as error:
            raise ApiError(ErrorType.NOT_FOUND, str(error)) from None
        standard = self._workflows.standard(name)
        if standard is not None and standard.ref == candidate.ref:
            raise ApiError(ErrorType.CONFLICT, f"version {candidate.ref.version} is the standard")
        binding = self._binding(candidate)
        # A standard this server can no longer execute passes nothing; refusing the
        # comparison instead would leave the workflow with that standard for good.
        runnable = standard is not None
        if standard is not None:
            try:
                standard_binding = self._binding(standard)
            except ApiError:
                runnable = False
            else:
                if standard_binding is not binding:
                    raise ApiError(
                        ErrorType.CONFLICT,
                        "the version and the standard take different inputs and cannot be compared",
                    )
        suite, suite_hash = load_workflow_suite(self._golden)
        tasks = {t.id: t for t in self._golden.tasks}
        cases: list[tuple[str, GoldenTask, ProofCase | None]] = (
            [(c.id, tasks[c.task], c) for c in suite.proof_cases]
            if binding is Binding.PROOF
            else [(i, tasks[i], None) for i in suite.search_tasks]
        )
        candidate_results = [await self._case(candidate, *case) for case in cases]
        baseline_results: list[CaseResult] = []
        if standard is not None and runnable:
            baseline_results = [await self._case(standard, *case) for case in cases]
        elif standard is not None:
            baseline_results = [
                r.model_copy(update={"passed": False, "model_calls": 0}) for r in candidate_results
            ]
        comparison = WorkflowComparison(
            id=uuid4(),
            created_at=self._clock(),
            candidate=candidate.ref,
            baseline=None if standard is None else standard.ref,
            suite_hash=suite_hash,
            environment_fingerprint=environment_hash(current_environment()),
            model=self._model_name,
            candidate_results=tuple(candidate_results),
            baseline_results=tuple(baseline_results),
        )
        self._workflows.record_comparison(comparison)
        try:
            self._workflows.set_standard(
                comparison.id, self._clock(), None if principal is None else principal.name
            )
        except PromotionRefusedError as refused:
            return WorkflowPromotion(comparison=comparison, promoted=False, refusal=str(refused))
        return WorkflowPromotion(comparison=comparison, promoted=True, refusal=None)

    def _binding(self, stored: WorkflowVersion) -> Binding:
        workflow = stored.workflow
        try:
            binding = require_bound(workflow)
        except UnboundStepError as error:
            raise ApiError(ErrorType.CONFLICT, f"workflow {stored.ref.name!r}: {error}") from None
        if binding is Binding.REFUTATION:
            raise ApiError(
                ErrorType.CONFLICT,
                f"workflow {stored.ref.name!r} refutes statements; the golden cases hold proofs",
            )
        if workflow.start.input is not StartInput.CONFIRMED_STATEMENT or (
            workflow.start.modes and OperatingMode.BLIND_REDISCOVERY not in workflow.start.modes
        ):
            raise ApiError(
                ErrorType.CONFLICT,
                f"workflow {stored.ref.name!r} does not start from a confirmed statement",
            )
        return binding

    async def _case(
        self,
        stored: WorkflowVersion,
        case_id: str,
        task: GoldenTask,
        proof: ProofCase | None,
    ) -> CaseResult:
        # Checkers of their own, without cache: a verdict must come from this comparison.
        checkers = RunCheckers(self._checker, self._artifacts, None, self._clock)
        target = confirm_task(task, self._clock())
        checkers.targets[target.id] = target
        budget = stored.workflow.budget
        assert budget is not None  # stored workflows are valid (F-22.03)
        run = Run(
            id=uuid4(),
            version=1,
            created_at=self._clock(),
            problem_id=target.problem_id,
            mode=OperatingMode.BLIND_REDISCOVERY,
            budget=RunBudget(
                max_model_calls=budget.max_model_calls,
                max_runtime_seconds=budget.max_runtime_seconds,
            ),
        )
        launcher = WorkflowLauncher(
            self._workflows, self._artifacts, self._clock, checkers, self._inputs
        )
        attempt_id: UUID = uuid4()
        launch = (
            launcher.search_launch(run, target, attempt_id, stored, task, SEED)
            if proof is None
            else launcher.proof_launch(run, target, attempt_id, stored, proof.proof, SEED)
        )
        sink = EventList()
        orchestrator = Orchestrator(
            run,
            sink,
            launch.agents,
            clock=self._clock,
            fail_run_on_agent_failure=True,
            search_budget=launch.budget,
        )
        driver = functools.partial(launch.driver, orchestrator, sink)
        if await orchestrator.execute([], driver=driver) is RunStatus.FAILED:
            raise ApiError(
                ErrorType.UNAVAILABLE,
                f"the run on golden case {case_id} failed; nothing was recorded",
            )
        decided = decisions(sink.events)
        success = any(
            isinstance(d, WorkflowRunFinished) and d.outcome == "SUCCESS" for d in decided
        )
        ended = any(isinstance(d, WorkflowRunFinished) for d in decided)
        verified = any(e.type == "proof.step.verified" for e in sink.events)
        rejected = any(e.type == "proof.step.rejected" for e in sink.events)
        expects_success = proof is None or proof.accepted
        # A wrong proof counts only if the verifier rejected it, not if the run just stopped.
        passed = success and verified if expects_success else ended and rejected and not success
        return CaseResult(
            case_id=case_id,
            expects_success=expects_success,
            passed=passed,
            model_calls=orchestrator.model_calls,
        )


__all__ = ["WorkflowStandardService"]
