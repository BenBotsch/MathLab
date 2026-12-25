"""Versioned dataset splits and leakage checks (F-11.08)."""

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from mathlab.core.entities import VariantKind
from mathlab.core.fingerprint import fingerprint, parse_term
from mathlab.problems.leakage import (
    DatasetSplit,
    SplitItem,
    SplitStrategy,
    find_leaks,
    split_by_family,
    split_by_time,
)
from mathlab.problems.problem_variants import (
    VARIANT_CREATED,
    ProblemVariantProjection,
    new_variant,
    variant_payload,
)
from mathlab.testing.events import Log

NOW = datetime(2026, 12, 4, tzinfo=UTC)
NAT = "\N{DOUBLE-STRUCK CAPITAL N}"


def fp(text: str) -> str:
    return fingerprint(parse_term(text)).structure


def test_test_task_with_alpha_equivalent_train_task_is_reported() -> None:
    items = [
        SplitItem(id="a", family="induction", structure_fingerprint=fp(f"∀ x : {NAT}, x + 0 = x")),
        SplitItem(id="b", family="algebra", structure_fingerprint=fp(f"∀ y : {NAT}, y + 0 = y")),
        SplitItem(id="c", family="algebra", structure_fingerprint=fp(f"∀ y : {NAT}, y ≤ y")),
    ]
    split = split_by_family("m2", items, ["algebra"])
    assert split.train == ("a",) and split.test == ("b", "c")
    leaks = find_leaks(split, items)
    assert [(lk.test_id, lk.train_id, lk.reason) for lk in leaks] == [
        ("b", "a", "same structure fingerprint")
    ]


def test_recorded_variant_links_test_and_train() -> None:
    origin, other = uuid4(), uuid4()
    statement = parse_term(f"∀ n : {NAT}, n * 1 = n")
    variant = new_variant(
        id=uuid4(),
        created_at=NOW,
        problem_id=origin,
        kind=VariantKind.REFORMULATION,
        description="d",
        informal_statement="x",
        statement=statement,
    )
    log = Log()
    log.add(
        VARIANT_CREATED,
        variant_payload(variant),
    )
    projection = ProblemVariantProjection()
    for event in log.events:
        projection.apply(event)
    items = [
        SplitItem(id="train", family="f1", problem_id=origin),
        SplitItem(
            id="test",
            family="f2",
            problem_id=other,
            structure_fingerprint=fp(f"∀ m : {NAT}, m * 1 = m"),
        ),
        SplitItem(id="same", family="f2", problem_id=origin),
    ]
    split = split_by_family("s", items, ["f2"])
    found = {(lk.test_id, lk.reason) for lk in find_leaks(split, items, projection)}
    assert found == {("test", "linked by a problem variant"), ("same", "same origin problem")}
    # Without recorded variants only the shared origin remains.
    assert [lk.test_id for lk in find_leaks(split, items)] == ["same"]


def test_splits_are_versioned_and_immutable() -> None:
    split = DatasetSplit.create(
        name="s", strategy=SplitStrategy.FAMILY, train=["b", "a"], test=["c"]
    )
    assert split.version == 1 and split.train == ("a", "b")
    with pytest.raises(ValidationError):
        split.train = ("x",)  # type: ignore[misc]
    revised = split.revise(train=["a"], test=["b", "c"])
    assert revised.version == 2 and revised.split_hash != split.split_hash
    assert split.train == ("a", "b")
    with pytest.raises(ValueError, match="does not change"):
        split.revise(train=["a", "b"], test=["c"])
    with pytest.raises(ValidationError, match="split_hash"):
        DatasetSplit.model_validate(split.model_dump() | {"test": ("c", "d")})
    with pytest.raises(ValidationError, match="overlap"):
        DatasetSplit.create(name="s", strategy=SplitStrategy.FAMILY, train=["a"], test=["a"])
    assert DatasetSplit.model_validate_json(split.model_dump_json()) == split


def test_split_by_publication_time() -> None:
    items = [
        SplitItem(id="old", family="f", published=date(2020, 1, 1)),
        SplitItem(id="new", family="f", published=date(2026, 6, 1)),
    ]
    split = split_by_time("t", items, date(2025, 1, 1))
    assert split.train == ("old",) and split.test == ("new",)
    with pytest.raises(ValueError, match="publication date"):
        split_by_time("t", [SplitItem(id="x", family="f")], date(2025, 1, 1))
    with pytest.raises(ValueError, match="unknown test families"):
        split_by_family("t", items, ["g"])
    with pytest.raises(ValueError, match="unknown tasks"):
        find_leaks(split, items[:1])
