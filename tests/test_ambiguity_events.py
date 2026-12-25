"""Ambiguities and resolutions as events; open questions rebuilt from them (F-03.13)."""

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import ProblemAmbiguityRecorded, validate_payload
from mathlab.problems.ambiguity import (
    RECORDED,
    RESOLVED,
    Ambiguity,
    AmbiguityError,
    AmbiguityProjection,
    AmbiguityResolution,
    open_questions,
    recorded_payload,
    resolved_payload,
)
from test_ambiguity import NOTATION, PROBLEM, SUBTRACTION, T0, resolve

RUN = uuid4()


class Log:
    """An append-only event sequence of one run, as the store would hand it to a projection."""

    def __init__(self) -> None:
        self.events: list[EventEnvelope] = []

    def append(self, type_: str, payload: dict[str, Any], at: datetime = T0) -> EventEnvelope:
        event = EventEnvelope(
            event_id=uuid4(),
            sequence=len(self.events) + 1,
            timestamp=at,
            type=type_,
            schema_version=1,
            run_id=RUN,
            trace_id=uuid4(),
            problem_id=PROBLEM,
            payload=payload,
        )
        validate_payload(event)
        self.events.append(event)
        return event

    def record(self, ambiguity: Ambiguity) -> EventEnvelope:
        return self.append(RECORDED, recorded_payload(ambiguity), ambiguity.created_at)

    def resolve(self, resolution: AmbiguityResolution, ambiguity: Ambiguity) -> EventEnvelope:
        return self.append(RESOLVED, resolved_payload(resolution, ambiguity), resolution.created_at)

    def project(self) -> AmbiguityProjection:
        projection = AmbiguityProjection()
        for event in self.events:
            projection.apply(event)
        return projection


def test_recorded_ambiguity_carries_problem_and_readings() -> None:
    payload = validate_payload(Log().record(SUBTRACTION))
    assert isinstance(payload, ProblemAmbiguityRecorded)
    assert payload.problem_id == PROBLEM
    assert payload.ambiguity_id == SUBTRACTION.id
    assert [r.label for r in payload.readings] == ["NAT", "INT"]
    assert payload.relevant is True


def test_resolution_carries_problem_reading_and_pseudonymous_reviewer() -> None:
    log = Log()
    log.record(SUBTRACTION)
    payload = log.resolve(resolve("INT"), SUBTRACTION).payload
    assert payload["problem_id"] == str(PROBLEM)
    assert payload["ambiguity_id"] == str(SUBTRACTION.id)
    assert payload["chosen"] == "INT"
    assert payload["reviewer"] == "reviewer-1"


def test_open_questions_are_rebuilt_from_the_event_log() -> None:
    log = Log()
    log.record(SUBTRACTION)
    log.record(NOTATION)
    projection = log.project()
    # Same answer as the model-level function of F-03.03; the irrelevant one does not ask.
    assert projection.open_questions(PROBLEM) == open_questions([SUBTRACTION, NOTATION], [])
    (question,) = projection.open_questions(PROBLEM)
    assert question.ambiguity_id == SUBTRACTION.id
    assert [r.label for r in question.readings] == ["NAT", "INT"]

    log.resolve(resolve("INT"), SUBTRACTION)
    assert log.project().open_questions(PROBLEM) == ()


def test_latest_decision_in_the_log_counts_and_history_stays() -> None:
    log = Log()
    log.record(SUBTRACTION)
    log.resolve(resolve("NAT", T0 + timedelta(minutes=1)), SUBTRACTION)
    log.resolve(resolve("INT", T0 + timedelta(minutes=2)), SUBTRACTION)
    projection = log.project()
    assert [r.chosen for r in projection.resolutions(PROBLEM)] == ["NAT", "INT"]
    assert projection.open_questions(PROBLEM) == ()
    assert len(log.events) == 3  # a changed decision is a new event, nothing is overwritten


def test_other_problems_and_event_types_are_kept_apart() -> None:
    other = SUBTRACTION.model_copy(update={"id": uuid4(), "problem_id": uuid4()})
    log = Log()
    log.record(SUBTRACTION)
    log.record(other)
    log.append("problem.created", {"problem_id": str(PROBLEM), "title": "n - 1"})
    projection = log.project()
    assert [q.ambiguity_id for q in projection.open_questions(PROBLEM)] == [SUBTRACTION.id]
    assert [q.ambiguity_id for q in projection.open_questions(other.problem_id)] == [other.id]
    assert projection.open_questions(uuid4()) == ()


def test_replaying_the_log_twice_gives_the_same_questions() -> None:
    log = Log()
    log.record(SUBTRACTION)
    log.resolve(resolve("INT"), SUBTRACTION)
    projection = log.project()
    for event in log.events:
        projection.apply(event)
    assert projection.resolutions(PROBLEM) == log.project().resolutions(PROBLEM)
    assert projection.open_questions(PROBLEM) == ()


def test_resolution_payload_must_fit_its_ambiguity() -> None:
    with pytest.raises(AmbiguityError, match="unknown reading"):
        resolved_payload(resolve("REAL"), SUBTRACTION)
    with pytest.raises(AmbiguityError, match="another ambiguity"):
        resolved_payload(resolve("INT"), NOTATION)


def _resolved(ambiguity_id: UUID, chosen: str, problem_id: UUID = PROBLEM) -> dict[str, Any]:
    return {
        "resolution_id": str(uuid4()),
        "ambiguity_id": str(ambiguity_id),
        "problem_id": str(problem_id),
        "chosen": chosen,
        "reviewer": "reviewer-1",
    }


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        (_resolved(uuid4(), "INT"), "unknown ambiguity"),
        (_resolved(SUBTRACTION.id, "REAL"), "unknown reading"),
        (_resolved(SUBTRACTION.id, "INT", uuid4()), "problem differs"),
    ],
)
def test_projection_refuses_resolutions_that_do_not_fit(
    payload: dict[str, Any], message: str
) -> None:
    log = Log()
    log.record(SUBTRACTION)
    log.append(RESOLVED, payload)
    with pytest.raises(AmbiguityError, match=message):
        log.project()


def test_reused_ambiguity_id_with_other_content_is_refused() -> None:
    log = Log()
    log.record(SUBTRACTION)
    log.record(SUBTRACTION.model_copy(update={"relevant": False}))
    with pytest.raises(AmbiguityError, match="other content"):
        log.project()


@pytest.mark.parametrize(
    "change",
    [
        {"readings": [{"label": "NAT", "interpretation": "n : Nat"}]},  # one reading only
        {"problem_id": None},
        {"status": "VERIFIED"},
    ],
)
def test_recorded_payload_is_validated(change: dict[str, Any]) -> None:
    payload = {**recorded_payload(SUBTRACTION), **change}
    with pytest.raises(ValidationError):
        Log().append(RECORDED, payload)


def test_resolution_without_reviewer_is_invalid() -> None:
    payload = _resolved(SUBTRACTION.id, "INT")
    del payload["reviewer"]
    with pytest.raises(ValidationError):
        Log().append(RESOLVED, payload)
