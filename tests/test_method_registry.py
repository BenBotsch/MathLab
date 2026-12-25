"""F-06.02: method registry (ARCH §5.2, §4.1)."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

import mathlab.methods
from mathlab.core.entities import ProofAttempt
from mathlab.methods.registry import MethodRegistry, proof_method_id
from mathlab.methods.schema import MethodDefinition, load_method

CATALOGUE = Path(mathlab.methods.__file__).parent
INDUCTION = load_method(CATALOGUE / "induction_natural_numbers.yaml")


def method(
    method_id: str, category: str = "induction", version: str = "1.0", **changes: object
) -> MethodDefinition:
    return INDUCTION.model_copy(
        update={"id": method_id, "category": category, "version": version, **changes}
    )


def test_query_by_category_is_ordered_by_id_regardless_of_load_order() -> None:
    methods = [
        method("proof.induction.strong"),
        method("proof.contradiction.basic", "contradiction"),
        method("proof.induction.natural_numbers"),
        method("proof.induction.structural"),
    ]
    forward, backward = MethodRegistry(), MethodRegistry()
    for m in methods:
        forward.register(m)
    for m in reversed(methods):
        backward.register(m)

    ids = [m.id for m in forward.by_category("induction")]
    assert ids == [
        "proof.induction.natural_numbers",
        "proof.induction.strong",
        "proof.induction.structural",
    ]
    assert backward.by_category("induction") == forward.by_category("induction")
    assert forward.by_category("unknown") == ()


def test_queries_by_applicability_and_precondition() -> None:
    registry = MethodRegistry()
    registry.register(INDUCTION)
    registry.register(
        method(
            "proof.contradiction.basic",
            "contradiction",
            applicable_to=("negations",),
            preconditions=("negation_available",),
        )
    )

    assert [m.id for m in registry.applicable_to("recursive_structures")] == [INDUCTION.id]
    assert [m.id for m in registry.requiring("negation_available")] == ["proof.contradiction.basic"]


def test_a_changed_method_gets_a_new_version_and_old_attempts_keep_the_old_one() -> None:
    registry = MethodRegistry()
    old_ref = registry.register(INDUCTION)
    attempt = ProofAttempt(
        id=uuid4(),
        version=1,
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
        problem_id=uuid4(),
        formal_statement_id=uuid4(),
        agent_id="search",
        agent_version="0.1.0",
        proof_method_id=old_ref,
    )
    changed = INDUCTION.model_copy(update={"tools": ("lean4",)})

    with pytest.raises(ValueError, match="needs a new version"):
        registry.register(changed)

    new_ref = registry.register(changed.model_copy(update={"version": "1.1"}))
    assert new_ref != old_ref
    assert registry.versions(INDUCTION.id) == ("1.0", "1.1")
    assert registry.get(INDUCTION.id).tools == ("lean4",)
    assert attempt.proof_method_id is not None
    assert registry.resolve(attempt.proof_method_id) == INDUCTION
    assert registry.by_category("induction") == (registry.get(INDUCTION.id, "1.1"),)


def test_versions_compare_numerically() -> None:
    registry = MethodRegistry()
    registry.register(method(INDUCTION.id, version="1.10"))
    registry.register(method(INDUCTION.id, version="1.9"))
    assert registry.get(INDUCTION.id).version == "1.10"
    assert registry.versions(INDUCTION.id) == ("1.9", "1.10")


def test_loading_the_catalogue_is_idempotent_and_ids_are_stable() -> None:
    registry = MethodRegistry()
    first = registry.load_directory(CATALOGUE)
    assert registry.load_directory(CATALOGUE) == first
    assert proof_method_id(INDUCTION.id, "1.0") in first
    assert len(first) == 32
    assert registry.get(INDUCTION.id) == INDUCTION


def test_unknown_lookups_raise() -> None:
    registry = MethodRegistry()
    registry.register(INDUCTION)
    with pytest.raises(KeyError):
        registry.get("proof.unknown.method")
    with pytest.raises(KeyError):
        registry.get(INDUCTION.id, "2.0")
    with pytest.raises(KeyError):
        registry.resolve(uuid4())
