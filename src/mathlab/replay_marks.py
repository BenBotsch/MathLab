"""Mark finished attempts as replay data for later training runs (ARCH §7.4 step 5; F-12.08).

``replay_marks`` derives one ``replay.data.marked`` payload per finished attempt of an event log
that has none yet, so a repeated call after a restart marks nothing twice. The payload carries
the versions of agent, model and prompt, the context (problem, problem class, method, formal
statement) and the verification status of the checker.

Marking trains nothing and changes no model: this module neither loads nor writes weights, and
the production run only appends events. A separate training run reads the marks later.
``sft_examples`` is the filter it must use for supervised fine-tuning: only marks with
``sft_eligible``, which the payload allows only for ``VERIFIED`` attempts.

Writing the events is left to the caller, Workflow D (F-09.06).
"""

from collections.abc import Iterable

from mathlab.attempts import ProofAttemptProjection, ProofAttemptRecord
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import ReplayDataMarked
from mathlab.core.revocation import effective_events
from mathlab.core.status import VerificationStatus
from mathlab.problems.problem_classifier import ProblemClassificationProjection

MARKER = "replay-marker/1"
MARKED = "replay.data.marked"


def mark(attempt: ProofAttemptRecord, problem_class: str | None) -> ReplayDataMarked:
    """The mark of one finished attempt."""
    model = attempt.setup.model
    status = attempt.verification.status
    return ReplayDataMarked(
        attempt_id=attempt.id,
        marker=MARKER,
        agent_id=attempt.agent.id,
        agent_version=attempt.agent.version,
        model_name=model.name,
        model_version=model.version,
        prompt_version=model.prompt_version,
        strategy_id=attempt.strategy.id,
        problem_id=attempt.problem_id,
        problem_class=problem_class,
        formal_statement_id=attempt.formal_statement_id,
        verification_status=status,
        verification_result_id=attempt.verification.verification_result_id,
        sft_eligible=status is VerificationStatus.VERIFIED,
    )


def replay_marks(events: Iterable[EventEnvelope]) -> tuple[ReplayDataMarked, ...]:
    """Marks for every finished attempt in ``events`` that is not marked yet."""
    attempts = ProofAttemptProjection()
    classes = ProblemClassificationProjection()
    marked: set[str] = set()
    for event in effective_events(events):
        attempts.apply(event)
        classes.apply(event)
        if event.type == MARKED:
            marked.add(str(event.payload["attempt_id"]))
    result = []
    for a in attempts.state().values():
        if not a.finished or str(a.id) in marked:
            continue
        classification = classes.get(a.problem_id)
        result.append(mark(a, None if classification is None else classification.domain))
    return tuple(result)


def sft_examples(marks: Iterable[ReplayDataMarked]) -> tuple[ReplayDataMarked, ...]:
    """The marks a supervised fine-tuning run may use: verified attempts only."""
    return tuple(m for m in marks if m.sft_eligible)


__all__ = ["MARKED", "MARKER", "mark", "replay_marks", "sft_examples"]
