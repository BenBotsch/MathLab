"""Checking proof proposals of outside agents (ADR-0003, F-07.16)."""

from collections.abc import Callable
from datetime import datetime
from uuid import UUID, uuid4

from mathlab.agents.tactic_generator import fingerprint
from mathlab.api.errors import ApiError, ErrorType
from mathlab.api.run_models import ProposalRequest, ProposalResult
from mathlab.api.services.checkers import RunCheckers
from mathlab.api.services.execution import RunExecutor
from mathlab.bus import ResearchEventBus
from mathlab.core.contracts import (
    EngineUnavailableError,
    RequestContext,
    VerifyRequest,
)
from mathlab.core.event_types import (
    Payload,
    ProofStepProposed,
)
from mathlab.core.event_versions import current_version
from mathlab.core.status import VerificationStatus
from mathlab.core.target import ConfirmedStatement
from mathlab.engines.obligations import (
    ObligationKind,
    ProofObligation,
    check_obligation,
    completed_proof,
)
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.events import EventDraft

PROPOSAL_AGENT = "claude-code"
"""Provenance of proposals over the API: an outside agent without special rights."""
VERIFICATION_AGENT = "verification-backend"
"""Writer of the checker's verdict on a proposal."""
PROPOSAL_TIMEOUT_SECONDS = 300.0


class ProposalService:
    """Records a proposal and appends the checker's verdict."""

    def __init__(
        self,
        bus: ResearchEventBus,
        artifacts: ArtifactStore,
        clock: Callable[[], datetime],
        checkers: RunCheckers,
        executor: RunExecutor,
    ) -> None:
        self._bus = bus
        self._artifacts = artifacts
        self._clock = clock
        self._checkers = checkers
        self._executor = executor

    async def propose(self, run_id: UUID, request: ProposalRequest) -> ProposalResult:
        """Record ``request`` as a proposal of ``PROPOSAL_AGENT`` and append the checker's verdict.

        The proof is checked against the run's confirmed target; the verdict is only what
        ``check_obligation`` decides.

        Raises:
            ApiError: ``NOT_FOUND`` if the run was not started by this server or ended too long
                ago, ``UNAVAILABLE`` if the checker cannot run; the proposal then stays unjudged.
        """
        known = self._executor.runs.get(run_id)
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
                self._checkers.checker,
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
        waiter = self._executor.waiters.get(run_id)
        if waiter is not None and outcome.status is VerificationStatus.VERIFIED:
            waiter.accepted.set()
        if completed is not None:
            await self._executor.late_proof(run_id)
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
