"""Fidelity approvals and rejections are recorded as events (F-03.12)."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from mathlab.core.entities import FormalStatement
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import StatementFidelityReviewed, validate_payload
from mathlab.core.fidelity import CHECKLIST, FidelityError, FidelityItem, FidelityReview
from mathlab.core.fidelity_events import FIDELITY_REVIEWED, approval_event, reviewed_payload
from mathlab.core.target import ConfirmedStatement, statement_hash

NOW = datetime(2026, 11, 30, tzinfo=UTC)
CHAIN = "leanprover/lean4:v4.36.0"
CODE = "theorem t (n : Nat) (h : 1 <= n) : n ^ 2 >= n"
DRAFT = FormalStatement(
    id=uuid4(), version=1, created_at=NOW, problem_id=uuid4(), lean_code=CODE, imports=()
)
HASH = statement_hash(CODE, (), CHAIN)


def review(*, failed: tuple[FidelityItem, ...] = (), id: UUID | None = None) -> FidelityReview:
    return FidelityReview(
        id=id or uuid4(),
        version=1,
        created_at=NOW,
        formal_statement_id=DRAFT.id,
        statement_hash=HASH,
        reviewer="reviewer-1",
        checklist={item: item not in failed for item in CHECKLIST},
        notes="Ziel abgeschwächt" if failed else None,
    )


def event(payload: dict[str, Any], sequence: int = 1) -> EventEnvelope:
    return EventEnvelope(
        event_id=uuid4(),
        sequence=sequence,
        timestamp=NOW,
        type=FIDELITY_REVIEWED,
        schema_version=1,
        run_id=uuid4(),
        trace_id=uuid4(),
        payload=payload,
    )


def confirm(rev: FidelityReview) -> ConfirmedStatement:
    return ConfirmedStatement.confirm(
        DRAFT, review=rev, id=uuid4(), created_at=NOW, toolchain=CHAIN
    )


@pytest.mark.parametrize("failed", [(), (FidelityItem.GOAL,)])
def test_approval_and_rejection_both_produce_an_event(failed: tuple[FidelityItem, ...]) -> None:
    rev = review(failed=failed)
    payload = validate_payload(event(reviewed_payload(rev)))
    assert isinstance(payload, StatementFidelityReviewed)
    assert payload.fidelity_review_id == rev.id
    assert payload.formal_statement_id == DRAFT.id
    assert payload.statement_hash == HASH
    assert payload.approved is rev.approved
    assert payload.checklist == rev.checklist


def test_confirmed_statement_finds_its_approval_event() -> None:
    rejected, approved = review(failed=(FidelityItem.GOAL,)), review()
    log = [event(reviewed_payload(rejected), 1), event(reviewed_payload(approved), 2)]
    statement = confirm(approved)
    assert approval_event(log, statement) is log[1]


def test_missing_approval_event_is_reported() -> None:
    statement = confirm(review())
    with pytest.raises(FidelityError, match="no event records"):
        approval_event([], statement)


def test_recorded_rejection_with_the_same_id_does_not_count() -> None:
    rev_id = uuid4()
    statement = confirm(review(id=rev_id))
    log = [event(reviewed_payload(review(id=rev_id, failed=(FidelityItem.DOMAIN,))))]
    with pytest.raises(FidelityError, match="did not approve"):
        approval_event(log, statement)


def test_event_cannot_claim_approval_against_its_checklist() -> None:
    payload = reviewed_payload(review(failed=(FidelityItem.GOAL,))) | {"approved": True}
    with pytest.raises(ValidationError, match="approved does not match"):
        validate_payload(event(payload))


def test_event_needs_the_complete_checklist() -> None:
    payload = reviewed_payload(review())
    payload["checklist"] = {FidelityItem.GOAL.value: True}
    with pytest.raises(ValidationError, match="checklist incomplete"):
        validate_payload(event(payload))
