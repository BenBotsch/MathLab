"""Recorded ambiguities of a problem and the stop before formalisation (ARCH §7.1, §4.2; F-03.03).

Step 3 of workflow A documents every ambiguity found while building the canonical form, with the
readings it allows, and asks for confirmation when it matters (ARCH §7.1). Human override (ARCH
§4.2 principle 7) means a person, not an agent, settles a relevant ambiguity.

An ``Ambiguity`` lists at least two readings and says whether it is relevant, that is whether the
readings lead to different formal statements. Irrelevant ambiguities stay on record but do not
block. A relevant one blocks the formalisation until an ``AmbiguityResolution`` picks one of its
readings. ``open_questions`` lists what is still open and ``require_unambiguous`` is the gate the
formalisation (F-03.04) calls first. Both entities are immutable; a changed decision is a new
resolution, the latest one counts. Events for both follow separately.
"""

from collections.abc import Iterable
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mathlab.core.entities import Entity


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


__all__ = [
    "Ambiguity",
    "AmbiguityError",
    "AmbiguityPendingError",
    "AmbiguityResolution",
    "OpenQuestion",
    "Reading",
    "chosen_readings",
    "open_questions",
    "require_unambiguous",
]
