"""Problem variants with origin and kind of change (F-03.08)."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from mathlab.core.canonical import parse_lean
from mathlab.core.entities import ProblemVariant, VariantKind
from mathlab.core.event_types import validate_payload
from mathlab.core.fingerprint import parse_term
from mathlab.problems.problem_variants import (
    VARIANT_CREATED,
    ProblemVariantProjection,
    VariantConflictError,
    new_variant,
    variant_payload,
)
from mathlab.testing.events import Log

NOW = datetime(2026, 12, 3, tzinfo=UTC)
NAT = "\N{DOUBLE-STRUCK CAPITAL N}"


def rebuild(log: Log) -> ProblemVariantProjection:
    projection = ProblemVariantProjection()
    for event in log.events:
        projection.apply(event)
    return projection


def test_variants_are_stored_with_origin_and_kind() -> None:
    origin, other = uuid4(), uuid4()
    special = new_variant(
        id=uuid4(),
        created_at=NOW,
        problem_id=origin,
        kind=VariantKind.SPECIALIZATION,
        description="n fixed to 3",
        informal_statement="1 + 2 + 3 = 6",
    )
    renamed = new_variant(
        id=uuid4(),
        created_at=NOW,
        problem_id=origin,
        kind=VariantKind.PERTURBATION,
        description="variable renamed",
        informal_statement="sum of the first m odd numbers is m squared",
        statement=parse_lean(f"theorem v (m : {NAT}) : m + 0 = m"),
    )
    unrelated = new_variant(
        id=uuid4(),
        created_at=NOW,
        problem_id=other,
        kind=VariantKind.REFORMULATION,
        description="in words",
        informal_statement="x",
    )
    log = Log()
    log.add("problem.created", {"problem_id": str(origin), "title": "t"})
    for variant in (special, renamed, unrelated):
        log.add(VARIANT_CREATED, variant_payload(variant), problem_id=variant.problem_id)

    projection = rebuild(log)
    assert projection.variants_of(origin) == (special, renamed)
    stored = projection.get(renamed.id)
    assert stored is not None
    assert stored.problem_id == origin
    assert stored.kind is VariantKind.PERTURBATION
    assert stored.description == "variable renamed"
    assert stored.structure_fingerprint is not None
    assert stored.dependency_fingerprint is not None
    assert special.structure_fingerprint is None


def test_alpha_equivalent_variants_share_the_structure_fingerprint() -> None:
    origin = uuid4()
    first, second = (
        new_variant(
            id=uuid4(),
            created_at=NOW,
            problem_id=origin,
            kind=VariantKind.REFORMULATION,
            description=name,
            informal_statement="x",
            statement=parse_term(f"∀ {name} : {NAT}, {name} + 0 = {name}"),
        )
        for name in ("a", "b")
    )
    log = Log()
    for variant in (first, second):
        log.add(VARIANT_CREATED, variant_payload(variant))
    assert first.structure_fingerprint is not None
    assert rebuild(log).with_structure(first.structure_fingerprint) == (first, second)


def test_replay_is_idempotent_and_changes_are_conflicts() -> None:
    variant = new_variant(
        id=uuid4(),
        created_at=NOW,
        problem_id=uuid4(),
        kind=VariantKind.GENERALIZATION,
        description="for all fields",
        informal_statement="x",
    )
    log = Log()
    log.add(VARIANT_CREATED, variant_payload(variant))
    log.add(VARIANT_CREATED, variant_payload(variant))
    assert rebuild(log).variants_of(variant.problem_id) == (variant,)

    changed = variant.model_copy(update={"description": "for all rings"})
    log.add(VARIANT_CREATED, variant_payload(changed))
    with pytest.raises(VariantConflictError, match="changed"):
        rebuild(log)


def test_payload_fields_must_agree_with_the_variant() -> None:
    variant = new_variant(
        id=uuid4(),
        created_at=NOW,
        problem_id=uuid4(),
        kind=VariantKind.SPECIALIZATION,
        description="d",
        informal_statement="x",
    )
    payload = variant_payload(variant) | {"kind": "GENERALIZATION"}
    log = Log()
    log.add(VARIANT_CREATED, payload)
    with pytest.raises(VariantConflictError, match="contradict"):
        rebuild(log)


def test_a_recorded_variant_needs_a_kind() -> None:
    bare = ProblemVariant(
        id=uuid4(),
        version=1,
        created_at=NOW,
        problem_id=uuid4(),
        description="d",
        informal_statement="x",
    )
    with pytest.raises(ValueError, match="kind"):
        variant_payload(bare)
    event = Log().add(
        VARIANT_CREATED,
        {"problem_id": str(bare.problem_id), "variant_id": str(bare.id), "variant": {}},
    )
    with pytest.raises(ValidationError):
        validate_payload(event)
