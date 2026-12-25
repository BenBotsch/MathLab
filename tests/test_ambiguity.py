"""Recorded ambiguities stop the formalisation until a person decides (F-03.03)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from mathlab.problems.ambiguity import (
    Ambiguity,
    AmbiguityError,
    AmbiguityPendingError,
    AmbiguityResolution,
    Reading,
    open_questions,
    require_unambiguous,
)

T0 = datetime(2026, 11, 30, tzinfo=UTC)
PROBLEM = uuid4()

# Test problem: "Für alle n gilt n - 1 < n." Over Nat subtraction truncates and n = 0 fails;
# over Int the claim holds. The readings give different formal statements, so it is relevant.
SUBTRACTION = Ambiguity(
    id=uuid4(),
    version=1,
    created_at=T0,
    problem_id=PROBLEM,
    excerpt="Für alle n gilt n - 1 < n",
    readings=(
        Reading(label="NAT", interpretation="n : Nat, abgeschnittene Subtraktion"),
        Reading(label="INT", interpretation="n : Int"),
    ),
    relevant=True,
    rationale="Für n = 0 ist die Aussage über Nat falsch, über Int wahr.",
)
NOTATION = Ambiguity(
    id=uuid4(),
    version=1,
    created_at=T0,
    problem_id=PROBLEM,
    excerpt="n - 1",
    readings=(
        Reading(label="MINUS", interpretation="Subtraktion"),
        Reading(label="DASH", interpretation="Gedankenstrich als Minus"),
    ),
    relevant=False,
    rationale="Beide Lesarten ergeben dieselbe formale Aussage.",
)


def resolve(chosen: str, at: datetime = T0) -> AmbiguityResolution:
    return AmbiguityResolution(
        id=uuid4(),
        version=1,
        created_at=at,
        ambiguity_id=SUBTRACTION.id,
        chosen=chosen,
        reviewer="reviewer-1",
    )


def test_ambiguous_problem_stops_before_formalisation_with_open_question() -> None:
    with pytest.raises(AmbiguityPendingError) as stop:
        require_unambiguous([SUBTRACTION, NOTATION], [])
    (question,) = stop.value.questions
    assert question.ambiguity_id == SUBTRACTION.id
    assert "n - 1 < n" in question.question
    assert [r.label for r in question.readings] == ["NAT", "INT"]


def test_confirmation_releases_the_gate_with_the_chosen_reading() -> None:
    chosen = require_unambiguous([SUBTRACTION, NOTATION], [resolve("INT")])
    assert chosen == {SUBTRACTION.id: SUBTRACTION.reading("INT")}


def test_irrelevant_ambiguity_is_recorded_but_does_not_block() -> None:
    assert open_questions([NOTATION], []) == ()
    assert require_unambiguous([NOTATION], []) == {}


def test_latest_resolution_counts() -> None:
    later = resolve("NAT", T0 + timedelta(minutes=1))
    assert require_unambiguous([SUBTRACTION], [later, resolve("INT")]) == {
        SUBTRACTION.id: SUBTRACTION.reading("NAT")
    }


def test_resolution_with_unknown_reading_is_rejected() -> None:
    with pytest.raises(AmbiguityError, match="unknown reading"):
        require_unambiguous([SUBTRACTION], [resolve("REAL")])


def test_resolution_for_unknown_ambiguity_is_rejected() -> None:
    with pytest.raises(AmbiguityError, match="unknown ambiguity"):
        open_questions([NOTATION], [resolve("INT")])


def test_ambiguity_needs_two_distinct_readings() -> None:
    one = (Reading(label="A", interpretation="a"),)
    with pytest.raises(ValidationError):
        Ambiguity.model_validate({**SUBTRACTION.model_dump(), "readings": one})
    twice = (*one, Reading(label="A", interpretation="b"))
    with pytest.raises(ValidationError, match="distinct"):
        Ambiguity.model_validate({**SUBTRACTION.model_dump(), "readings": twice})


def test_recorded_ambiguity_is_immutable_and_round_trips() -> None:
    with pytest.raises(ValidationError):
        SUBTRACTION.relevant = False  # type: ignore[misc]
    assert Ambiguity.model_validate_json(SUBTRACTION.model_dump_json()) == SUBTRACTION
