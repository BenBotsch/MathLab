"""Confirmed targets of imported Lean problems, rebuilt from the problem register (F-14.27).

An imported Lean problem (F-03.01) is a draft until a person has compared it with the informal
text (F-03.05). ``review_statement`` turns that person's checklist into the events
``problem.formalized`` and ``statement.fidelity.reviewed``; ``confirmed_target`` reads them back
and issues the target. A confirmation therefore survives a server restart.

An approval also records the canonical form of the problem as ``problem.canonicalized`` (F-03.17),
with the scope and exceptions the reviewer states. Knowledge ingestion reads them from there.

The Lean text always comes from the archived original, never from the reviewer or from the
caller who starts a run. The latest review of the current content decides: a later rejection
withdraws an approval. The statement hash covers the toolchain, so after a toolchain change the
statement has to be reviewed again.
"""

import contextlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4, uuid5

from mathlab.core.canonical import (
    CANONICALIZED,
    CanonicalContent,
    CanonicalForm,
    CanonicalFormProjection,
    canonicalized_payload,
    parse_lean,
)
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
from mathlab.core.lean_context import split_context, strip_comments
from mathlab.core.target import ConfirmedStatement, statement_hash
from mathlab.engines.lean_check import TOOLCHAIN, theorem_parts
from mathlab.problems.problem_import import PROBLEM_STREAM_ID, InputFormat
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.events import EventDraft

PROBLEM_FORMALIZED = "problem.formalized"
IMPORTS = ("Mathlib",)

# The form is a nested value of its event, so it cannot be moved into an artifact and both limits
# together have to stay well below the inline limit of an event (16 KiB).
MAX_DOMAIN_BYTES = 8_000
"""Scope and exceptions of a review together, as JSON."""
MAX_FORM_CONTENT_BYTES = 6_000
"""A statement whose canonical content is larger is referenced instead of repeated."""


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
    scope: Sequence[str] | None = None,
    exceptions: Sequence[str] | None = None,
) -> tuple[FidelityReview, list[EventDraft]]:
    """A person's review of ``statement`` and the events that record it.

    ``scope`` and ``exceptions`` restrict the domain of the problem beyond what its statement
    says. ``None`` keeps what an earlier approval recorded, an empty sequence removes it.

    Raises:
        ValueError: If the checklist is incomplete, a rejection has no notes or states a domain,
            scope and exceptions exceed ``MAX_DOMAIN_BYTES``, or the recorded canonical forms of
            the problem contradict each other.
    """
    events = list(events)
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
    if not review.approved and (scope is not None or exceptions is not None):
        raise ValueError("scope and exceptions can only be given with an approval")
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
    if review.approved:
        form = _new_form(events, statement, scope, exceptions, now)
        if form is not None:
            payloads.append((CANONICALIZED, canonicalized_payload(form)))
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


def _new_form(
    events: Sequence[EventEnvelope],
    statement: RegisteredStatement,
    scope: Sequence[str] | None,
    exceptions: Sequence[str] | None,
    now: datetime,
) -> CanonicalForm | None:
    """The version of the canonical form an approval adds; ``None`` if nothing changed."""
    problem_id = statement.draft.problem_id
    forms = CanonicalFormProjection()
    for event in events:
        if event.type == CANONICALIZED and event.payload["problem_id"] == str(problem_id):
            forms.apply(event)
    current = forms.current(problem_id)

    context, signature = split_context(statement.draft.lean_code)
    if not strip_comments(context):
        context = ""  # only comments stand before the theorem
    signature = strip_comments(signature)
    content = CanonicalContent(goal=signature, context=(context,) if context else ())
    if not context:
        # Outside the subset the signature stays the goal as a whole.
        with contextlib.suppress(ValueError):
            content = parse_lean(signature)
    if len(content.model_dump_json().encode()) > MAX_FORM_CONTENT_BYTES:
        assert statement.problem.original is not None  # registered statements have one
        content = CanonicalContent(goal=statement.problem.original)
    previous = current.content if current else content
    new_scope = previous.scope if scope is None else tuple(scope)
    new_exceptions = previous.exceptions if exceptions is None else tuple(exceptions)
    domain = json.dumps([*new_scope, *new_exceptions], ensure_ascii=False)
    if len(domain.encode()) > MAX_DOMAIN_BYTES:
        raise ValueError(f"scope and exceptions exceed {MAX_DOMAIN_BYTES} bytes together")
    content = content.model_copy(update={"scope": new_scope, "exceptions": new_exceptions})

    if current is None:
        return CanonicalForm.create(problem_id, content, id=uuid4(), created_at=now)
    if current.content_hash == content.content_hash():
        return None
    return current.revise(
        content, id=uuid4(), created_at=now, reason="changed with a fidelity review"
    )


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
