"""Versioned dataset splits and train/test leakage checks (ARCH §16.4, §21; F-11.08).

A ``DatasetSplit`` divides tasks into a training and a test set, either by problem family
(``split_by_family``) or by publication time (``split_by_time``). A split is immutable and
carries a content hash; a changed split is a new version (``DatasetSplit.revise``), the old
version stays valid, so results stay attributable to the split they were measured on.

``find_leaks`` reports test tasks that have a near variant in the training set:

* the same structure fingerprint (F-03.07), i.e. an alpha- or AC-equivalent statement,
* the same origin problem, or
* a recorded ``ProblemVariant`` (F-03.08) linking both problems, directly or via a variant whose
  structure fingerprint matches the other task.

A leak is reported, never silently repaired: the caller decides whether to revise the split.
"""

import hashlib
import json
from collections.abc import Iterable, Sequence
from datetime import date
from enum import StrEnum
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mathlab.problems.problem_variants import ProblemVariantProjection

FINGERPRINT_PATTERN = r"^sha256:[0-9a-f]{64}$"


class SplitStrategy(StrEnum):
    FAMILY = "FAMILY"
    PUBLICATION_TIME = "PUBLICATION_TIME"


class SplitItem(BaseModel):
    """A task as seen by the split: its family, date and what identifies near variants."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    family: str = Field(min_length=1)
    published: date | None = None
    problem_id: UUID | None = None
    structure_fingerprint: str | None = Field(default=None, pattern=FINGERPRINT_PATTERN)


def _split_hash(
    name: str, strategy: SplitStrategy, train: tuple[str, ...], test: tuple[str, ...]
) -> str:
    body = json.dumps(
        {"name": name, "strategy": strategy, "train": train, "test": test}, sort_keys=True
    )
    return "sha256:" + hashlib.sha256(body.encode("utf-8")).hexdigest()


class DatasetSplit(BaseModel):
    """An immutable, versioned train/test split. ``split_hash`` covers name, strategy and IDs."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1)
    version: int = Field(ge=1)
    strategy: SplitStrategy
    train: tuple[str, ...]
    test: tuple[str, ...]
    split_hash: str = Field(pattern=FINGERPRINT_PATTERN)

    @classmethod
    def create(
        cls,
        *,
        name: str,
        strategy: SplitStrategy,
        train: Iterable[str],
        test: Iterable[str],
        version: int = 1,
    ) -> Self:
        tr, te = tuple(sorted(set(train))), tuple(sorted(set(test)))
        return cls(
            name=name,
            version=version,
            strategy=strategy,
            train=tr,
            test=te,
            split_hash=_split_hash(name, strategy, tr, te),
        )

    @model_validator(mode="after")
    def _check(self) -> Self:
        if set(self.train) & set(self.test):
            raise ValueError("train and test overlap")
        if self.train != tuple(sorted(set(self.train))) or self.test != tuple(
            sorted(set(self.test))
        ):
            raise ValueError("task IDs must be unique and sorted")
        if self.split_hash != _split_hash(self.name, self.strategy, self.train, self.test):
            raise ValueError("split_hash does not match the content")
        return self

    def revise(self, *, train: Iterable[str], test: Iterable[str]) -> Self:
        """The next version with new sets. This instance stays unchanged.

        Raises:
            ValueError: If the revision would not change the split.
        """
        new = self.create(
            name=self.name,
            strategy=self.strategy,
            train=train,
            test=test,
            version=self.version + 1,
        )
        if new.split_hash == self.split_hash:
            raise ValueError("revision does not change the split")
        return new


def split_by_family(
    name: str, items: Sequence[SplitItem], test_families: Iterable[str]
) -> DatasetSplit:
    """Whole families go to test; every other family goes to train."""
    families = set(test_families)
    unknown = families - {i.family for i in items}
    if unknown:
        raise ValueError(f"unknown test families: {sorted(unknown)}")
    return DatasetSplit.create(
        name=name,
        strategy=SplitStrategy.FAMILY,
        train=(i.id for i in items if i.family not in families),
        test=(i.id for i in items if i.family in families),
    )


def split_by_time(name: str, items: Sequence[SplitItem], cutoff: date) -> DatasetSplit:
    """Tasks published on or after ``cutoff`` go to test.

    Raises:
        ValueError: If a task has no publication date.
    """
    undated = [i.id for i in items if i.published is None]
    if undated:
        raise ValueError(f"tasks without publication date: {undated}")
    return DatasetSplit.create(
        name=name,
        strategy=SplitStrategy.PUBLICATION_TIME,
        train=(i.id for i in items if i.published is not None and i.published < cutoff),
        test=(i.id for i in items if i.published is not None and i.published >= cutoff),
    )


class Leak(BaseModel):
    """A test task with a near variant in the training set."""

    model_config = ConfigDict(frozen=True)

    test_id: str
    train_id: str
    reason: str


def related_problems(
    problem_id: UUID | None,
    structure_fingerprint: str | None,
    variants: ProblemVariantProjection,
) -> tuple[set[UUID], set[str]]:
    """Problems and structure fingerprints reachable from a problem through recorded variants.

    The result includes ``problem_id`` and ``structure_fingerprint`` themselves. Knowledge reuse
    in ``BLIND_REDISCOVERY`` excludes the same set (ADR-0013).
    """
    problems = set() if problem_id is None else {problem_id}
    prints = set() if structure_fingerprint is None else {structure_fingerprint}
    if problem_id is not None:
        prints |= {
            v.structure_fingerprint
            for v in variants.variants_of(problem_id)
            if v.structure_fingerprint is not None
        }
    for fp in list(prints):
        problems |= {v.problem_id for v in variants.with_structure(fp)}
    return problems, prints


def find_leaks(
    split: DatasetSplit,
    items: Sequence[SplitItem],
    variants: ProblemVariantProjection | None = None,
) -> tuple[Leak, ...]:
    """All (test, train) pairs that are near variants, sorted by test and train ID.

    Raises:
        ValueError: If the split names a task missing from ``items``.
    """
    by_id = {i.id: i for i in items}
    missing = (set(split.train) | set(split.test)) - by_id.keys()
    if missing:
        raise ValueError(f"split names unknown tasks: {sorted(missing)}")
    projection = variants or ProblemVariantProjection()

    def related(item: SplitItem) -> tuple[set[UUID], set[str]]:
        return related_problems(item.problem_id, item.structure_fingerprint, projection)

    leaks = []
    for test_id in split.test:
        t = by_id[test_id]
        t_problems, t_prints = related(t)
        for train_id in split.train:
            r = by_id[train_id]
            r_problems, r_prints = related(r)
            if t.structure_fingerprint is not None and (
                t.structure_fingerprint == r.structure_fingerprint
            ):
                reason = "same structure fingerprint"
            elif t.problem_id is not None and t.problem_id == r.problem_id:
                reason = "same origin problem"
            elif t_prints & r_prints or t_problems & r_problems:
                reason = "linked by a problem variant"
            else:
                continue
            leaks.append(Leak(test_id=test_id, train_id=train_id, reason=reason))
    return tuple(leaks)


__all__ = [
    "DatasetSplit",
    "Leak",
    "SplitItem",
    "SplitStrategy",
    "find_leaks",
    "related_problems",
    "split_by_family",
    "split_by_time",
]
