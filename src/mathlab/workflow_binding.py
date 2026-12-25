"""Binds the steps of a workflow to the agents of a run (F-22.09).

A workflow run is an ordinary run of one ``Orchestrator``, so stream, pause, stop and budgets
work as for every run. A step hands a task to that orchestrator and waits for its result. A
``CHECK`` step succeeds only if the Verification Agent reports a result of the verification
backend; the binding itself sets no verification status.

Bound so far are the checks of workflow C. Agent steps (F-22.09) and approvals (F-22.10) are
refused before the run starts.
"""

from uuid import UUID

from mathlab.agents.verification_agent import VerificationInput
from mathlab.core.agent_messages import AgentResultStatus
from mathlab.core.target import ConfirmedStatement, statement_hash
from mathlab.core.workflow import (
    AgentStep,
    ApprovalStep,
    CheckKind,
    CheckStep,
    CheckSubject,
    EndStep,
    StepResult,
    Workflow,
)
from mathlab.orchestrator import AgentTask, Orchestrator
from mathlab.workflow_execution import StepContext, StepHandlers, StepReport

VERIFY_AGENT = "verification"
RECHECK_AGENT = "recheck"
"""A second Verification Agent whose checker has no cache."""

PROOF_CHECKS = frozenset({CheckKind.KERNEL_VERIFICATION, CheckKind.INDEPENDENT_RECHECK})
"""Checks that run the verification backend; every bound check step needs one of them."""
BOUND_CHECKS = PROOF_CHECKS | {CheckKind.FORBIDDEN_CONSTRUCTS, CheckKind.TARGET_UNCHANGED}
"""The backend rejects forbidden constructs itself; the target hash is compared here."""


class UnboundStepError(ValueError):
    """The workflow holds a step this server cannot execute yet."""


def require_bound(workflow: Workflow) -> None:
    """Refuse a workflow with a step without a binding, before any event of a run.

    Raises:
        UnboundStepError: Names the first such step.
    """
    for step in workflow.steps:
        if isinstance(step, EndStep):
            continue
        if (
            isinstance(step, CheckStep)
            and step.subject is CheckSubject.TARGET
            and set(step.checks) <= BOUND_CHECKS
            and set(step.checks) & PROOF_CHECKS
        ):
            continue
        raise UnboundStepError(f"step {step.id!r} cannot be executed yet")


class ProofCheckBinding:
    """The step handlers of one run that checks one proof against its confirmed target."""

    def __init__(
        self,
        orchestrator: Orchestrator,
        target: ConfirmedStatement,
        proof: str,
        *,
        step_id: UUID,
        attempt_id: UUID,
    ) -> None:
        self._orchestrator = orchestrator
        self._target = target
        self._proof = proof
        self._step_id = step_id
        self._attempt_id = attempt_id

    def handlers(self) -> StepHandlers:
        """The handlers the ``WorkflowExecutor`` of this run calls."""
        return StepHandlers(agent=self._agent, check=self._check, approval=self._approval)

    async def _check(self, context: StepContext[CheckStep]) -> StepReport:
        await self._orchestrator.hold()
        step = context.step
        target = self._target
        if CheckKind.TARGET_UNCHANGED in step.checks:
            digest = statement_hash(target.lean_code, target.imports, target.toolchain)
            if digest != target.statement_hash:
                return StepReport(result=StepResult.FAILED)
        recheck = CheckKind.INDEPENDENT_RECHECK in step.checks
        # ``proof.completed`` follows the last check only, so it is given its attempt there.
        data = VerificationInput(
            statement_id=target.id,
            statement_hash=target.statement_hash,
            lean_statement=target.lean_code,
            proof_code=self._proof,
            step_id=self._step_id,
            attempt_id=self._attempt_id if recheck else None,
        )
        message = await self._orchestrator.assign(
            AgentTask(
                task_id=f"{step.id}-{context.visit}",
                agent_id=RECHECK_AGENT if recheck else VERIFY_AGENT,
                input=data.model_dump(mode="json"),
            )
        )
        verified = (
            message.status is AgentResultStatus.SUCCESS
            and "proof" in message.verification_result_ids
        )
        if verified:
            return StepReport(result=StepResult.SUCCEEDED)
        return StepReport(result=StepResult.FAILED)

    async def _agent(self, context: StepContext[AgentStep]) -> StepReport:
        raise UnboundStepError(f"step {context.step.id!r} cannot be executed yet")

    async def _approval(self, context: StepContext[ApprovalStep]) -> StepReport:
        raise UnboundStepError(f"step {context.step.id!r} cannot be executed yet")


__all__ = [
    "BOUND_CHECKS",
    "PROOF_CHECKS",
    "RECHECK_AGENT",
    "VERIFY_AGENT",
    "ProofCheckBinding",
    "UnboundStepError",
    "require_bound",
]
