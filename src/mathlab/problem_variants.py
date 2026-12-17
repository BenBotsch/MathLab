"""Problem variants with origin and kind of change (ARCH §18.1, §16.4; F-03.08).

A ``ProblemVariant`` is a reformulation, specialisation, generalisation or perturbation of a
problem. It serves robustness checks (the same task in another form) and leakage detection
(F-11.08): a variant of a test task in the training data must stay visible.

``new_variant`` creates the entity; given a formal statement it stores the structure and
dependency fingerprints of F-03.07, so alpha-equivalent formulations of different variants can
be found. A variant is recorded as a ``problem.variant.created`` event (``variant_payload``);
``ProblemVariantProjection`` restores all variants from the event log and answers which
variants a problem has and which variants share a structure fingerprint. Variants are
immutable: a corrected variant is a new variant.
"""

import json
from datetime import datetime
from uuid import UUID

from mathlab.core.canonical import CanonicalContent
from mathlab.core.entities import ProblemVariant, VariantKind
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import ProblemVariantCreated, validate_payload
from mathlab.core.fingerprint import Term, fingerprint
from mathlab.core.primitives import JsonObject

VARIANT_CREATED = "problem.variant.created"


class VariantConflictError(ValueError):
    """A recorded variant contradicts its event fields or an earlier record of the same ID."""


def new_variant(
    *,
    id: UUID,
    created_at: datetime,
    problem_id: UUID,
    kind: VariantKind,
    description: str,
    informal_statement: str,
    statement: Term | CanonicalContent | None = None,
) -> ProblemVariant:
    """A variant of ``problem_id``; with ``statement`` it carries its fingerprints."""
    prints = None if statement is None else fingerprint(statement)
    return ProblemVariant(
        id=id,
        version=1,
        created_at=created_at,
        problem_id=problem_id,
        kind=kind,
        description=description,
        informal_statement=informal_statement,
        structure_fingerprint=None if prints is None else prints.structure,
        dependency_fingerprint=None if prints is None else prints.dependencies,
    )


def variant_payload(variant: ProblemVariant) -> JsonObject:
    """Payload of the ``problem.variant.created`` event that records ``variant``.

    Raises:
        ValueError: If the variant has no kind.
    """
    if variant.kind is None:
        raise ValueError("a recorded variant needs its kind of change")
    return ProblemVariantCreated(
        problem_id=variant.problem_id,
        variant_id=variant.id,
        kind=variant.kind,
        variant=variant.model_dump(mode="json"),
    ).model_dump(mode="json")


class ProblemVariantProjection:
    """All recorded variants, rebuilt from ``problem.variant.created``.

    Other event types are ignored. Re-applying a recorded variant is a no-op, so replays are
    safe; a different variant under a known ID is a conflict.
    """

    def __init__(self) -> None:
        self._variants: dict[UUID, ProblemVariant] = {}

    def apply(self, event: EventEnvelope) -> None:
        if event.type != VARIANT_CREATED:
            return
        payload = validate_payload(event)
        assert isinstance(payload, ProblemVariantCreated)
        variant = ProblemVariant.model_validate_json(json.dumps(payload.variant))
        if (
            variant.id != payload.variant_id
            or variant.problem_id != payload.problem_id
            or variant.kind is not payload.kind
        ):
            raise VariantConflictError(f"event {event.event_id}: payload fields contradict variant")
        known = self._variants.get(variant.id)
        if known is not None and known != variant:
            raise VariantConflictError(f"event {event.event_id}: variant {variant.id} changed")
        self._variants[variant.id] = variant

    def get(self, variant_id: UUID) -> ProblemVariant | None:
        return self._variants.get(variant_id)

    def variants_of(self, problem_id: UUID) -> tuple[ProblemVariant, ...]:
        """Variants of the problem in the order they were recorded."""
        return tuple(v for v in self._variants.values() if v.problem_id == problem_id)

    def with_structure(self, structure_fingerprint: str) -> tuple[ProblemVariant, ...]:
        """Variants whose formal statement has this structure fingerprint."""
        return tuple(
            v for v in self._variants.values() if v.structure_fingerprint == structure_fingerprint
        )


__all__ = [
    "VARIANT_CREATED",
    "ProblemVariantProjection",
    "VariantConflictError",
    "new_variant",
    "variant_payload",
]
