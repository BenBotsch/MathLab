"""Recorded ambiguities of a problem and the stop before formalisation (ARCH §7.1, §4.2; F-03.03).

Step 3 of workflow A documents every ambiguity found while building the canonical form, with the
readings it allows, and asks for confirmation when it matters (ARCH §7.1). Human override (ARCH
§4.2 principle 7) means a person, not an agent, settles a relevant ambiguity.

An ``Ambiguity`` lists at least two readings and says whether it is relevant, that is whether the
readings lead to different formal statements. Irrelevant ambiguities stay on record but do not
block. A relevant one blocks the formalisation until an ``AmbiguityResolution`` picks one of its
readings. ``open_questions`` lists what is still open and ``require_unambiguous`` is the gate the
formalisation (F-03.04) calls first. Both entities are immutable; a changed decision is a new
resolution, the latest one counts.

Both are recorded as events (F-03.13): ``problem.ambiguity.recorded`` and
``problem.ambiguity.resolved``. ``AmbiguityProjection`` rebuilds ambiguities and resolutions
from the event log, so the open questions of a problem follow from the events alone.
"""

from collections.abc import Iterable
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mathlab.core.entities import Entity
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    AmbiguityReadingRecord,
    ProblemAmbiguityRecorded,
    ProblemAmbiguityResolved,
    validate_payload,
)
from mathlab.core.primitives import JsonObject

RECORDED = "problem.ambiguity.recorded"
RESOLVED = "problem.ambiguity.resolved"


class Reading(BaseModel):
    """One interpretation an ambiguous passage allows."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    label: str = Field(min_length=1)
    """Short, stable key the resolution refers to, e.g. ``"NAT_TRUNCATED"``."""
    interpretation: str = Field(min_length=1)


class Ambiguity(Entity):
    """An ambiguity found in a problem statement, with its possible readings."""

    problem_id: UUID
    canonical_form_id: UUID | None = None
    """Version of the canonical form (F-03.02) the ambiguity was found in, if any."""
    excerpt: str = Field(min_length=1)
    """The passage of the original statement that is ambiguous."""
    readings: tuple[Reading, ...] = Field(min_length=2)
    relevant: bool
    """True if the readings lead to different formal statements."""
    rationale: str = Field(min_length=1)

    @model_validator(mode="after")
    def _distinct_readings(self) -> Self:
        labels = [r.label for r in self.readings]
        if len(set(labels)) != len(labels):
            raise ValueError("reading labels must be distinct")
        return self

    def reading(self, label: str) -> Reading:
        for candidate in self.readings:
            if candidate.label == label:
                return candidate
        raise KeyError(label)


class AmbiguityResolution(Entity):
    """A person's choice of one reading of an ambiguity."""

    ambiguity_id: UUID
    chosen: str = Field(min_length=1)
    """Label of the chosen reading."""
    reviewer: str = Field(min_length=1)
    """Pseudonymous reviewer ID, never a name or e-mail address."""
    notes: str | None = None


class OpenQuestion(BaseModel):
    """A relevant ambiguity still waiting for a person's decision."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    ambiguity_id: UUID
    question: str
    readings: tuple[Reading, ...]


class AmbiguityError(ValueError):
    """A resolution does not fit its ambiguity."""


class AmbiguityPendingError(Exception):
    """The formalisation must wait: relevant ambiguities are unresolved."""

    def __init__(self, questions: tuple[OpenQuestion, ...]) -> None:
        super().__init__(f"{len(questions)} relevant ambiguity(ies) need confirmation")
        self.questions = questions


def chosen_readings(
    ambiguities: Iterable[Ambiguity], resolutions: Iterable[AmbiguityResolution]
) -> dict[UUID, Reading]:
    """The reading each resolved ambiguity currently stands for; the latest resolution counts.

    Raises:
        AmbiguityError: If a resolution names an unknown ambiguity or reading.
    """
    by_id = {a.id: a for a in ambiguities}
    latest: dict[UUID, AmbiguityResolution] = {}
    for resolution in resolutions:
        ambiguity = by_id.get(resolution.ambiguity_id)
        if ambiguity is None:
            raise AmbiguityError(f"resolution {resolution.id} names an unknown ambiguity")
        try:
            ambiguity.reading(resolution.chosen)
        except KeyError:
            raise AmbiguityError(
                f"resolution {resolution.id} chooses unknown reading {resolution.chosen!r}"
            ) from None
        current = latest.get(resolution.ambiguity_id)
        if current is None or resolution.created_at >= current.created_at:
            latest[resolution.ambiguity_id] = resolution
    return {aid: by_id[aid].reading(r.chosen) for aid, r in latest.items()}


def open_questions(
    ambiguities: Iterable[Ambiguity], resolutions: Iterable[AmbiguityResolution]
) -> tuple[OpenQuestion, ...]:
    """Relevant ambiguities without a resolution, in the given order."""
    ambiguities = list(ambiguities)
    chosen = chosen_readings(ambiguities, resolutions)
    return tuple(
        OpenQuestion(
            ambiguity_id=a.id,
            question=f"Welche Lesart von „{a.excerpt}“ ist gemeint?",
            readings=a.readings,
        )
        for a in ambiguities
        if a.relevant and a.id not in chosen
    )


def require_unambiguous(
    ambiguities: Iterable[Ambiguity], resolutions: Iterable[AmbiguityResolution]
) -> dict[UUID, Reading]:
    """Gate before formalisation; returns the chosen readings the formalisation must follow.

    Raises:
        AmbiguityPendingError: If a relevant ambiguity is unresolved; carries the open questions.
        AmbiguityError: If a resolution does not fit its ambiguity.
    """
    ambiguities = list(ambiguities)
    resolutions = list(resolutions)
    questions = open_questions(ambiguities, resolutions)
    if questions:
        raise AmbiguityPendingError(questions)
    return chosen_readings(ambiguities, resolutions)


def recorded_payload(ambiguity: Ambiguity) -> JsonObject:
    """Payload of the ``problem.ambiguity.recorded`` event that records ``ambiguity``."""
    return ProblemAmbiguityRecorded(
        ambiguity_id=ambiguity.id,
        problem_id=ambiguity.problem_id,
        canonical_form_id=ambiguity.canonical_form_id,
        excerpt=ambiguity.excerpt,
        readings=tuple(
            AmbiguityReadingRecord(label=r.label, interpretation=r.interpretation)
            for r in ambiguity.readings
        ),
        relevant=ambiguity.relevant,
        rationale=ambiguity.rationale,
    ).model_dump(mode="json")


def resolved_payload(resolution: AmbiguityResolution, ambiguity: Ambiguity) -> JsonObject:
    """Payload of the ``problem.ambiguity.resolved`` event that records ``resolution``.

    Raises:
        AmbiguityError: If the resolution belongs to another ambiguity or names no reading of it.
    """
    _check_fits(resolution, ambiguity)
    return ProblemAmbiguityResolved(
        resolution_id=resolution.id,
        ambiguity_id=resolution.ambiguity_id,
        problem_id=ambiguity.problem_id,
        chosen=resolution.chosen,
        reviewer=resolution.reviewer,
        notes=resolution.notes,
    ).model_dump(mode="json")


def _check_fits(resolution: AmbiguityResolution, ambiguity: Ambiguity) -> None:
    if resolution.ambiguity_id != ambiguity.id:
        raise AmbiguityError(f"resolution {resolution.id} belongs to another ambiguity")
    try:
        ambiguity.reading(resolution.chosen)
    except KeyError:
        raise AmbiguityError(
            f"resolution {resolution.id} chooses unknown reading {resolution.chosen!r}"
        ) from None


class AmbiguityProjection:
    """Ambiguities and resolutions per problem, rebuilt from the two ambiguity events.

    Other event types are ignored. Entities take the event timestamp as ``created_at``, so the
    latest resolution is the latest decision in the log. Re-applying an event is a no-op, so
    replays are safe.
    """

    def __init__(self) -> None:
        self._ambiguities: dict[UUID, Ambiguity] = {}
        self._resolutions: dict[UUID, AmbiguityResolution] = {}

    def apply(self, event: EventEnvelope) -> None:
        """Apply one event.

        Raises:
            AmbiguityError: If a resolution names an unknown ambiguity or reading, or another
                problem than its ambiguity, or an id is reused with different content.
        """
        if event.type == RECORDED:
            payload = validate_payload(event)
            assert isinstance(payload, ProblemAmbiguityRecorded)
            ambiguity = Ambiguity(
                id=payload.ambiguity_id,
                version=1,
                created_at=event.timestamp,
                problem_id=payload.problem_id,
                canonical_form_id=payload.canonical_form_id,
                excerpt=payload.excerpt,
                readings=tuple(
                    Reading(label=r.label, interpretation=r.interpretation)
                    for r in payload.readings
                ),
                relevant=payload.relevant,
                rationale=payload.rationale,
            )
            _record_once(self._ambiguities, ambiguity, event.event_id)
        elif event.type == RESOLVED:
            resolved = validate_payload(event)
            assert isinstance(resolved, ProblemAmbiguityResolved)
            known = self._ambiguities.get(resolved.ambiguity_id)
            if known is None:
                raise AmbiguityError(
                    f"event {event.event_id}: resolution of unknown ambiguity "
                    f"{resolved.ambiguity_id}"
                )
            if resolved.problem_id != known.problem_id:
                raise AmbiguityError(
                    f"event {event.event_id}: problem differs from the ambiguity's problem"
                )
            resolution = AmbiguityResolution(
                id=resolved.resolution_id,
                version=1,
                created_at=event.timestamp,
                ambiguity_id=resolved.ambiguity_id,
                chosen=resolved.chosen,
                reviewer=resolved.reviewer,
                notes=resolved.notes,
            )
            _check_fits(resolution, known)
            _record_once(self._resolutions, resolution, event.event_id)

    def ambiguities(self, problem_id: UUID) -> tuple[Ambiguity, ...]:
        """Recorded ambiguities of the problem in log order."""
        return tuple(a for a in self._ambiguities.values() if a.problem_id == problem_id)

    def resolutions(self, problem_id: UUID) -> tuple[AmbiguityResolution, ...]:
        """Resolutions of the problem's ambiguities in log order."""
        ids = {a.id for a in self.ambiguities(problem_id)}
        return tuple(r for r in self._resolutions.values() if r.ambiguity_id in ids)

    def open_questions(self, problem_id: UUID) -> tuple[OpenQuestion, ...]:
        """Relevant ambiguities of the problem still waiting for a person's decision."""
        return open_questions(self.ambiguities(problem_id), self.resolutions(problem_id))


def _record_once[T: Entity](seen: dict[UUID, T], entity: T, event_id: UUID) -> None:
    """Store ``entity``; a replayed event with the same content is a no-op.

    Raises:
        AmbiguityError: If the id was already recorded with different content.
    """
    previous = seen.get(entity.id)
    if previous is not None and previous.model_dump(exclude={"created_at"}) != entity.model_dump(
        exclude={"created_at"}
    ):
        raise AmbiguityError(f"event {event_id}: id {entity.id} was recorded with other content")
    if previous is None:
        seen[entity.id] = entity


__all__ = [
    "RECORDED",
    "RESOLVED",
    "Ambiguity",
    "AmbiguityError",
    "AmbiguityPendingError",
    "AmbiguityProjection",
    "AmbiguityResolution",
    "OpenQuestion",
    "Reading",
    "chosen_readings",
    "open_questions",
    "recorded_payload",
    "require_unambiguous",
    "resolved_payload",
]
