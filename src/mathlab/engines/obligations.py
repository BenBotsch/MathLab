"""Check single proof obligations independently of the main goal (ARCH §3.1, §7.2 step 6; F-04.08).

A ``ProofObligation`` is a subgoal of a proof step or an auxiliary lemma, formulated as its own
confirmed statement (``ConfirmedStatement``) with a candidate proof. ``check_obligation`` runs it
through ``LeanChecker`` with goal match (F-04.04) and archives every completed check (F-04.07).
Its verdict concerns only the obligation: a lemma can be ``VERIFIED`` while the main goal stays
open, because the main goal is a different statement with its own check.

Result per obligation, as payload and type of the event that the caller appends to the run:

* complete check (valid steps, no errors, no open goals, allowed axioms): ``VERIFIED`` with
  ``proof.step.verified`` or ``lemma.verified``, pointing to the ``VerificationResult`` and its
  archive manifest,
* anything else: ``REJECTED`` with ``proof.step.rejected``, the failure class from
  :func:`mathlab.core.failures.classify` and the first error. A rejected lemma also uses
  ``proof.step.rejected``, with the lemma ID as ``step_id``, because the catalogue has no
  ``lemma.rejected``. Goal mismatch and exceeded limits are rejected without a
  ``VerificationResult``, since Lean did not complete a check.

Cache (F-04.16, ARCH §18.4): given a ``CachedChecker`` instead of a bare ``LeanChecker``, an
obligation already checked with the same statement, proof, dependencies, checker version and
policy is answered from the verification cache (F-04.09) without a Lean run. The event then points
to the archived ``VerificationResult`` of the earlier check, and ``cache_hit`` is set. An entry
marked for revalidation after a version change is not served, so the obligation is checked again.

Complete proof (F-04.19): a ``STEP`` obligation of a proof attempt carries the attempt's whole
target statement and a whole proof, while subgoals with a statement of their own are ``LEMMA``
obligations. ``completed_proof`` therefore returns the ``proof.completed`` payload for a verified
``STEP`` and nothing for a lemma or a rejection. The caller appends it after the step event.

``EngineUnavailableError`` (Docker missing) is not caught: an unreachable checker leaves the
status open and is never taken as a result (E04 invariant).
"""

from enum import Enum
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict

from mathlab.core.contracts import (
    EngineFailureError,
    EngineTimeoutError,
    FailureCode,
    RequestContext,
    VerifyRequest,
)
from mathlab.core.entities import VerificationResult
from mathlab.core.epistemic import is_complete
from mathlab.core.event_types import (
    LemmaVerified,
    Payload,
    ProofCompleted,
    ProofStepRejected,
    ProofStepVerified,
)
from mathlab.core.failures import classify
from mathlab.core.state_snapshot import StateSnapshot
from mathlab.core.status import VerificationStatus
from mathlab.engines.lean_check import LeanChecker
from mathlab.engines.verification_archive import archive_check
from mathlab.engines.verification_cache import CachedChecker
from mathlab.storage.artifacts import ArtifactStore

MAX_MESSAGE_CHARS = 2000
"""Upper bound for the rejection message in the event; the full log is in the archive."""


class ObligationKind(Enum):
    STEP = "STEP"
    """Proof step, checked as a proof of the attempt's target; the ID is the step ID."""
    LEMMA = "LEMMA"
    """Auxiliary lemma; the ID is the lemma ID."""


class ProofObligation(BaseModel):
    """One obligation to check: a step subgoal or a lemma with a candidate proof."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: ObligationKind
    obligation_id: UUID
    request: VerifyRequest
    state_after_fingerprint: str | None = None
    """Proof state after the step, if known; copied into step events."""
    state_before: StateSnapshot | None = None
    """Open goals before the step (F-17.12); a rejected step leaves them as they are."""
    state_after: StateSnapshot | None = None
    """Open goals after a verified step (F-17.12); its fingerprint wins over
    ``state_after_fingerprint``."""


class ObligationOutcome(BaseModel):
    """Verdict on one obligation and the event that records it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    obligation: ProofObligation
    status: VerificationStatus
    event_type: str
    payload: Payload
    result: VerificationResult | None
    """``None`` if Lean did not complete a check (goal mismatch, limits exceeded)."""
    cache_hit: bool = False
    """``result`` is an earlier archived check, served by the verification cache."""


def _rejected(
    obligation: ProofObligation,
    code: FailureCode | None,
    message: str,
    result: VerificationResult | None,
) -> ObligationOutcome:
    unchanged = obligation.state_before
    payload = ProofStepRejected(
        step_id=obligation.obligation_id,
        failure_code=code,
        message=(message or "rejected by the checker")[:MAX_MESSAGE_CHARS],
        state_after_fingerprint=(
            obligation.state_after_fingerprint if unchanged is None else unchanged.fingerprint
        ),
        state_after=unchanged,
    )
    return ObligationOutcome(
        obligation=obligation,
        status=VerificationStatus.REJECTED,
        event_type="proof.step.rejected",
        payload=payload,
        result=result,
    )


def _first_error(messages: tuple[str, ...]) -> str:
    errors = [m for m in messages if m.startswith("error: ")]
    first = (errors or list(messages) or ["rejected by the checker"])[0]
    return first.splitlines()[0] if first.strip() else "rejected by the checker"


async def check_obligation(
    checker: LeanChecker | CachedChecker,
    store: ArtifactStore,
    obligation: ProofObligation,
    ctx: RequestContext,
    *,
    result_id: UUID,
    created_at: AwareDatetime,
    attempt_id: UUID | None = None,
    environment_fingerprint: str | None = None,
) -> ObligationOutcome:
    """Check ``obligation`` on its own and return status, event and archived result.

    With a ``CachedChecker`` the result is archived in the checker's own store, and ``store`` is
    not used.

    Raises:
        EngineUnavailableError: If the checker cannot run; the obligation stays open.
    """
    hit = False
    try:
        if isinstance(checker, CachedChecker):
            cached = await checker.check(
                obligation.request,
                ctx,
                result_id=result_id,
                created_at=created_at,
                attempt_id=attempt_id,
                environment_fingerprint=environment_fingerprint,
            )
            result, hit = cached.result, cached.hit
        else:
            outcome = await checker.check_outcome(obligation.request, ctx)
            result = archive_check(
                store,
                outcome,
                id=result_id,
                created_at=created_at,
                attempt_id=attempt_id,
                environment_fingerprint=environment_fingerprint,
            )
    except EngineTimeoutError as error:
        return _rejected(obligation, FailureCode.RESOURCE_EXHAUSTION, str(error), None)
    except EngineFailureError as error:
        return _rejected(obligation, error.failure_code, str(error), None)
    if not is_complete(result):
        code = classify("\n".join(result.messages)).failure_class.failure_code
        rejected = _rejected(obligation, code, _first_error(result.messages), result)
        return rejected.model_copy(update={"cache_hit": hit})
    payload: Payload
    if obligation.kind is ObligationKind.LEMMA:
        event_type = "lemma.verified"
        payload = LemmaVerified(
            lemma_id=obligation.obligation_id,
            verification_result_id=result.id,
            artifact=result.archive_artifact,
        )
    else:
        event_type = "proof.step.verified"
        after = obligation.state_after
        payload = ProofStepVerified(
            step_id=obligation.obligation_id,
            verification_result_id=result.id,
            state_after_fingerprint=(
                obligation.state_after_fingerprint if after is None else after.fingerprint
            ),
            artifact=result.archive_artifact,
            state_after=after,
        )
    return ObligationOutcome(
        obligation=obligation,
        status=VerificationStatus.VERIFIED,
        event_type=event_type,
        payload=payload,
        result=result,
        cache_hit=hit,
    )


def completed_proof(outcome: ObligationOutcome, attempt_id: UUID) -> ProofCompleted | None:
    """``proof.completed`` of ``attempt_id`` if ``outcome`` verified its target, else ``None``."""
    if (
        outcome.status is not VerificationStatus.VERIFIED
        or outcome.obligation.kind is not ObligationKind.STEP
        or outcome.result is None
    ):
        return None
    return ProofCompleted(attempt_id=attempt_id, verification_result_id=outcome.result.id)


__all__ = [
    "MAX_MESSAGE_CHARS",
    "ObligationKind",
    "ObligationOutcome",
    "ProofObligation",
    "check_obligation",
    "completed_proof",
]
