"""Versions of the canonical form in the event log (F-03.10)."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest

from mathlab.core.canonical import (
    CANONICALIZED,
    CanonicalContent,
    CanonicalForm,
    CanonicalFormProjection,
    CanonicalVersionError,
    canonicalized_payload,
    parse_lean,
)
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import validate_payload

T0 = datetime(2026, 11, 30, tzinfo=UTC)
RUN = uuid4()
PROBLEM = uuid4()


def recorded(
    form: CanonicalForm, sequence: int, payload: dict[str, Any] | None = None
) -> EventEnvelope:
    return EventEnvelope(
        event_id=uuid4(),
        sequence=sequence,
        timestamp=form.created_at,
        type=CANONICALIZED,
        schema_version=1,
        run_id=RUN,
        trace_id=uuid4(),
        problem_id=form.problem_id,
        payload=canonicalized_payload(form) if payload is None else payload,
    )


def three_versions(problem: UUID = PROBLEM) -> list[CanonicalForm]:
    v1 = CanonicalForm.create(
        problem, parse_lean("theorem t (n : Nat) : n + 0 = n"), id=uuid4(), created_at=T0
    )
    v2 = v1.revise(
        CanonicalContent(goal="n + 0 = n", variables=v1.content.variables, scope=("n ≥ 1",)),
        id=uuid4(),
        created_at=T0 + timedelta(minutes=1),
        reason="scope stated in the original",
    )
    v3 = v2.revise(
        CanonicalContent(goal="0 + n = n", variables=v1.content.variables),
        id=uuid4(),
        created_at=T0 + timedelta(minutes=2),
        reason="goal corrected",
    )
    return [v1, v2, v3]


def test_every_version_is_an_event_and_the_projection_returns_all() -> None:
    forms = three_versions()
    log = [recorded(f, i + 1) for i, f in enumerate(forms)]
    for event in log:
        validate_payload(event)  # each version is a valid catalogued event
    projection = CanonicalFormProjection()
    for event in log:
        projection.apply(event)
    assert projection.versions(PROBLEM) == tuple(forms)
    assert projection.current(PROBLEM) == forms[-1]
    assert projection.versions(PROBLEM)[0].content_hash == forms[0].content_hash


def test_replay_gives_the_same_state_and_reapplying_is_a_no_op() -> None:
    forms = three_versions()
    log = [recorded(f, i + 1) for i, f in enumerate(forms)]
    live = CanonicalFormProjection()
    for event in log + log[:2]:
        live.apply(event)
    replay = CanonicalFormProjection()
    for event in log:
        replay.apply(event)
    assert live.state() == replay.state()


def test_problems_are_kept_apart_and_other_events_are_ignored() -> None:
    other = uuid4()
    projection = CanonicalFormProjection()
    projection.apply(recorded(three_versions()[0], 1))
    projection.apply(recorded(three_versions(other)[0], 2))
    unrelated = recorded(three_versions()[0], 3).model_copy(
        update={"type": "problem.created", "payload": {"problem_id": str(PROBLEM), "title": "t"}}
    )
    projection.apply(unrelated)
    assert len(projection.versions(PROBLEM)) == 1
    assert len(projection.versions(other)) == 1
    assert projection.current(uuid4()) is None


def test_a_gap_in_the_version_chain_is_rejected() -> None:
    v1, _, v3 = three_versions()
    projection = CanonicalFormProjection()
    projection.apply(recorded(v1, 1))
    with pytest.raises(CanonicalVersionError, match="does not follow"):
        projection.apply(recorded(v3, 2))


def test_payload_fields_must_match_the_form() -> None:
    v1 = three_versions()[0]
    payload = canonicalized_payload(v1) | {"content_hash": "sha256:" + "1" * 64}
    with pytest.raises(CanonicalVersionError, match="contradict"):
        CanonicalFormProjection().apply(recorded(v1, 1, payload))


def test_tampered_form_content_is_rejected() -> None:
    v1 = three_versions()[0]
    payload = canonicalized_payload(v1)
    form = dict(payload["form"])  # type: ignore[arg-type]
    form["content"] = {**form["content"], "goal": "n = n"}  # type: ignore[dict-item]
    with pytest.raises(ValueError, match="content_hash"):
        CanonicalFormProjection().apply(recorded(v1, 1, payload | {"form": form}))
