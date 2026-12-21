"""Confirmed targets of imported Lean problems, rebuilt from the problem register (F-14.27).

An imported Lean problem (F-03.01) is a draft until a person has compared it with the informal
text (F-03.05). ``review_statement`` turns that person's checklist into the events
``problem.formalized`` and ``statement.fidelity.reviewed``; ``confirmed_target`` reads them back
and issues the target. Nothing else is stored, so a confirmation survives a server restart.

The Lean text always comes from the archived original, never from the reviewer or from the
caller who starts a run. The latest review of the current content decides: a later rejection
withdraws an approval. The statement hash covers the toolchain, so after a toolchain change the
statement has to be reviewed again.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4, uuid5

from mathlab.core.entities import FormalStatement
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    ProblemCreated,
    ProblemFormalized,
    StatementFidelityReviewed,
    validate_payload,
)
from mathlab.core.event_versions import current_version
from mathlab.core.fidelity import FidelityError, FidelityItem, FidelityReview
from mathlab.core.fidelity_events import FIDELITY_REVIEWED, reviewed_payload
from mathlab.core.lean_context import split_context
from mathlab.core.target import ConfirmedStatement, statement_hash
from mathlab.engines.lean_check import TOOLCHAIN, theorem_parts
from mathlab.problems.problem_import import PROBLEM_STREAM_ID, InputFormat
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.events import EventDraft

PROBLEM_FORMALIZED = "problem.formalized"
IMPORTS = ("Mathlib",)


class UnknownProblemError(LookupError):
    """The register holds no such problem."""


class NotATargetError(ValueError):
    """The imported original cannot serve as a formal target."""


@dataclass(frozen=True)
class RegisteredStatement:
    """An imported Lean problem with the formal statement its original declares."""

    problem: ProblemCreated
    draft: FormalStatement
    statement_hash: str


def is_registered(events: Iterable[EventEnvelope], problem_id: UUID) -> bool:
    return any(e.type == "problem.created" and e.problem_id == problem_id for e in events)


def registered_statement(
    events: Iterable[EventEnvelope], problem_id: UUID, store: ArtifactStore
) -> RegisteredStatement:
    """The formal statement of an imported Lean problem under the current toolchain.

    Its id follows from problem and content, so every reading yields the same statement.

    Raises:
        UnknownProblemError: If ``events`` register no such problem.
        NotATargetError: If the original is not Lean or not a theorem signature, optionally below
            a context (F-04.20).
    """
    event = next(
        (e for e in events if e.type == "problem.created" and e.problem_id == problem_id), None
    )
    if event is None:
        raise UnknownProblemError(f"unknown problem {problem_id}")
    problem = validate_payload(event)
    assert isinstance(problem, ProblemCreated)
    if problem.input_format != InputFormat.LEAN.value or problem.original is None:
        raise NotATargetError(f"problem {problem_id} was not imported as a Lean statement")
    lean_code = store.get(problem.original).decode("utf-8")
    try:
        _, signature = split_context(lean_code)
        _, conclusion = theorem_parts(signature)
    except ValueError as error:
        raise NotATargetError(str(error)) from None
    if not conclusion or ":=" in signature or "sorry" in lean_code:
        raise NotATargetError("the statement must be a theorem signature without ':=' or 'sorry'")
    content_hash = statement_hash(lean_code, IMPORTS, TOOLCHAIN)
    draft = FormalStatement(
        id=uuid5(problem_id, content_hash),
        version=1,
        created_at=event.timestamp,
        problem_id=problem_id,
        lean_code=lean_code,
        imports=IMPORTS,
    )
    return RegisteredStatement(problem, draft, content_hash)


def review_statement(
    events: Iterable[EventEnvelope],
    statement: RegisteredStatement,
    *,
    reviewer: str,
    checklist: Mapping[FidelityItem, bool],
    notes: str | None,
    now: datetime,
) -> tuple[FidelityReview, list[EventDraft]]:
    """A person's review of ``statement`` and the events that record it.

    Raises:
        ValueError: If the checklist is incomplete or a rejection has no notes.
    """
    review = FidelityReview(
        id=uuid4(),
        version=1,
        created_at=now,
        formal_statement_id=statement.draft.id,
        statement_hash=statement.statement_hash,
        reviewer=reviewer,
        checklist=dict(checklist),
        notes=notes,
    )
    trace_id = uuid4()
    payloads = [(FIDELITY_REVIEWED, reviewed_payload(review))]
    if not any(
        e.type == PROBLEM_FORMALIZED and e.payload["formal_statement_id"] == str(statement.draft.id)
        for e in events
    ):
        formalized = ProblemFormalized(
            problem_id=statement.draft.problem_id,
            formal_statement_id=statement.draft.id,
            statement_hash=statement.statement_hash,
        )
        payloads.insert(0, (PROBLEM_FORMALIZED, formalized.model_dump(mode="json")))
    drafts = [
        EventDraft(
            event_id=uuid4(),
            timestamp=now,
            type=type_,
            schema_version=current_version(type_),
            run_id=PROBLEM_STREAM_ID,
            trace_id=trace_id,
            problem_id=statement.draft.problem_id,
            payload=payload,
        )
        for type_, payload in payloads
    ]
    return review, drafts


def confirmed_target(
    events: Iterable[EventEnvelope], statement: RegisteredStatement
) -> ConfirmedStatement:
    """The target of ``statement`` as its latest recorded review confirms it.

    Raises:
        FidelityError: If no review of exactly this content exists or the latest one rejected it.
    """
    review = None
    for event in events:
        if event.type != FIDELITY_REVIEWED:
            continue
        payload = validate_payload(event)
        assert isinstance(payload, StatementFidelityReviewed)
        if payload.formal_statement_id != statement.draft.id:
            continue
        review = FidelityReview(
            id=payload.fidelity_review_id,
            version=1,
            created_at=event.timestamp,
            formal_statement_id=payload.formal_statement_id,
            statement_hash=payload.statement_hash,
            reviewer=payload.reviewer,
            checklist={FidelityItem(k): v for k, v in payload.checklist.items()},
            notes=payload.notes,
        )
    if review is None:
        raise FidelityError("no fidelity review: a person has to confirm the statement first")
    return ConfirmedStatement.confirm(
        statement.draft,
        review=review,
        id=uuid5(statement.draft.id, "target"),
        created_at=review.created_at,
        toolchain=TOOLCHAIN,
    )


__all__ = [
    "NotATargetError",
    "RegisteredStatement",
    "UnknownProblemError",
    "confirmed_target",
    "is_registered",
    "registered_statement",
    "review_statement",
]
