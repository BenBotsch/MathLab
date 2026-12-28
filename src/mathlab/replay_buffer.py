"""Versioned training data from marked attempts (ARCH §10.4 stage 4, §19 Phase 4; F-12.07).

``build_dataset`` turns the attempts marked by F-12.08 into one ``Dataset``: a canonical JSONL
document with one line per attempt and a ``DatasetManifest`` that says how it was made. It is a
pure function of the events, the recipe and the split of the parent version, so the same inputs
give the same bytes. ``mathlab.datasets`` stores versions and rebuilds them.

An attempt enters the buffer with its versions, its target statement and its steps, each with the
checker's outcome. Failed attempts stay in as negative or preference examples. ``sft_eligible``
holds only if the attempt was verified both when it was marked and at the end of the events read.
The raw model response is left out; it stays in the event log under the attempt ID.

Tasks are split by problem family (F-11.08). A task is one target statement of one problem, and
a family is everything ``find_leaks`` would connect: the same problem, the same structure
fingerprint or a recorded variant, directly or over several tasks. Whole families go to one side:

1. Families with a problem named in ``Recipe.test_problems`` go to test.
2. Families with a test task of the parent version stay in test, so a later version never trains
   on a task an earlier one tested.
3. Other families with a task of the parent version stay in training.
4. New families go to test by a hash of dataset and family name with probability ``test_share``.

Rules 1 and 2 can move a task from training to test. A model is therefore only judged on the split
it was trained with, which the adoption gate enforces (F-12.13). With few families, rule 4 can
leave the test set empty; name test problems explicitly then.

The buffer contains solutions. No agent may read it in ``BLIND_REDISCOVERY``. It also contains
events of every privacy level, so it must not go to an external service (F-24.04). This module
trains nothing.
"""

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from mathlab.attempts import ProofAttemptProjection, ProofAttemptRecord, Resources
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    ProofStepProposed,
    ProofStepRejected,
    ProofStepVerified,
    ProofTacticChecked,
    ReplayDataMarked,
    RunCreated,
    validate_payload,
)
from mathlab.core.revocation import effective_events
from mathlab.core.status import VerificationStatus
from mathlab.knowledge.knowledge_ingest import structure_of
from mathlab.problems.leakage import (
    FINGERPRINT_PATTERN,
    DatasetSplit,
    SplitItem,
    find_leaks,
    related_problems,
    split_by_family,
)
from mathlab.problems.problem_variants import VARIANT_CREATED, ProblemVariantProjection
from mathlab.replay_marks import MARKED
from mathlab.storage.artifacts import REF_PATTERN, ArtifactStore, artifact_ref

BUILDER = "replay-buffer/3"
"""Name and version of the build rules. Any change that alters the output needs a new version."""


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ReplayTactic(_Frozen):
    """Lean feedback on one tactic of a step (``proof.tactic.checked``, F-12.06)."""

    index: int = Field(ge=0)
    tactic: str
    goals_before: tuple[str, ...]
    goals_after: tuple[str, ...] | None
    failure_code: str | None = None


class ReplayStep(_Frozen):
    """A proposed step and what the checker said; ``OPEN`` if it was never checked."""

    step_id: UUID
    tactic: str
    state_before_fingerprint: str
    state_after_fingerprint: str | None = None
    status: VerificationStatus = VerificationStatus.OPEN
    failure_code: str | None = None
    message: str | None = None
    tactics: tuple[ReplayTactic, ...] = ()
    """Empty unless ``mathlab-tactics replay`` ran before the dataset was built."""


class ReplayExample(_Frozen):
    """One marked attempt with everything a training run needs."""

    attempt_id: UUID
    task_id: str
    run_id: UUID
    marker: str
    agent_id: str
    agent_version: str | None
    model_name: str
    model_version: str
    prompt_version: str
    strategy_id: str | None
    problem_id: UUID
    problem_class: str | None
    statement_hash: str
    lean_code: str
    verification_status: VerificationStatus
    verification_result_id: UUID | None
    sft_eligible: bool
    steps: tuple[ReplayStep, ...]
    budget: AttemptBudget | None = None
    """Limits of the attempt; attempts are only compared under equal ones (F-12.09)."""
    resources: Resources = Resources()
    """What the attempt used."""

    @model_validator(mode="after")
    def _only_verified_for_sft(self) -> Self:
        if self.sft_eligible and self.verification_status is not VerificationStatus.VERIFIED:
            raise ValueError("only verified attempts are eligible for supervised training")
        return self


class Recipe(_Frozen):
    """The choices of a build that do not come from the events."""

    test_share: float = Field(default=0.2, ge=0, le=1)
    """Probability that a new family goes to test."""
    test_problems: tuple[UUID, ...] = ()
    """Problems whose families always go to test; unique and sorted."""

    @model_validator(mode="after")
    def _sorted(self) -> Self:
        if self.test_problems != tuple(sorted(set(self.test_problems))):
            raise ValueError("test_problems must be unique and sorted")
        return self


class DatasetManifest(_Frozen):
    """What a dataset version contains and everything needed to build it again."""

    name: str = Field(min_length=1)
    version: int = Field(ge=1)
    """The parent is ``version - 1``; version 1 has none."""
    builder: str = Field(min_length=1)
    recipe: Recipe
    streams: dict[UUID, int]
    """Last sequence read per event stream that contributes marks or problem variants."""
    split: DatasetSplit
    content: str = Field(pattern=FINGERPRINT_PATTERN)
    """Artifact reference of the JSONL document."""
    examples: int = Field(ge=0)
    sft_examples: int = Field(ge=0)
    excluded: tuple[UUID, ...]
    """Marked attempts left out because their run does not name their target statement."""
    created_at: AwareDatetime

    @model_validator(mode="after")
    def _split_belongs_to_version(self) -> Self:
        if (self.split.name, self.split.version) != (self.name, self.version):
            raise ValueError("split name and version must be those of the dataset")
        return self

    def same_data(self, other: "DatasetManifest") -> bool:
        """Whether both versions hold the same examples in the same split."""
        return (self.content, self.split.split_hash) == (other.content, other.split.split_hash)


@dataclass(frozen=True)
class Dataset:
    """A manifest and its JSONL document."""

    manifest: DatasetManifest
    content: bytes


class EmptyDatasetError(ValueError):
    """The events hold no marked attempt that can be used."""


def build_dataset(
    name: str,
    streams: Mapping[UUID, Iterable[EventEnvelope]],
    recipe: Recipe,
    artifacts: ArtifactStore,
    created_at: AwareDatetime,
    parent: DatasetManifest | None = None,
) -> Dataset:
    """The version after ``parent`` from the events in ``streams``.

    Args:
        name: Name of the dataset.
        streams: Events per stream in order. Streams without marks and variants are ignored.
        recipe: Split choices.
        artifacts: Holds payload texts that were too large for an event; only read.
        created_at: Time recorded in the manifest; nothing else depends on it.
        parent: The previous version of the same dataset.

    Raises:
        EmptyDatasetError: If no marked attempt can be used.
        ValueError: If ``recipe`` names a test problem without a marked attempt.
    """
    if parent is not None and parent.name != name:
        raise ValueError(f"parent belongs to dataset {parent.name!r}, not {name!r}")
    variants = ProblemVariantProjection()
    examples: dict[UUID, ReplayExample] = {}
    excluded: set[UUID] = set()
    read: dict[UUID, int] = {}
    for stream_id in sorted(streams):
        events = list(streams[stream_id])
        if not any(event.type in (MARKED, VARIANT_CREATED) for event in events):
            continue
        read[stream_id] = events[-1].sequence
        for event in events:
            variants.apply(event)
        found, left_out = _examples(events, artifacts)
        examples |= {example.attempt_id: example for example in found}
        excluded |= left_out
    if not examples:
        raise EmptyDatasetError("no marked attempt with a known target statement")
    ordered = [examples[key] for key in sorted(examples)]
    split = _split(name, ordered, variants, recipe, parent)
    content = "".join(f"{_canonical(example)}\n" for example in ordered).encode("utf-8")
    return Dataset(
        manifest=DatasetManifest(
            name=name,
            version=split.version,
            builder=BUILDER,
            recipe=recipe,
            streams=read,
            split=split,
            content=artifact_ref(content),
            examples=len(ordered),
            sft_examples=sum(example.sft_eligible for example in ordered),
            excluded=tuple(sorted(excluded)),
            created_at=created_at,
        ),
        content=content,
    )


def parse_examples(content: bytes) -> tuple[ReplayExample, ...]:
    """The examples of a JSONL document, in its order."""
    # Split on "\n" only: JSON strings may contain other line separators such as U+2028.
    lines = content.decode("utf-8").split("\n")
    return tuple(ReplayExample.model_validate_json(line) for line in lines if line)


def _canonical(example: ReplayExample) -> str:
    return json.dumps(
        example.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


def _examples(
    events: Iterable[EventEnvelope], artifacts: ArtifactStore
) -> tuple[list[ReplayExample], set[UUID]]:
    """Examples of one stream and the marked attempts it gives no target statement for."""
    attempts = ProofAttemptProjection()
    marks: dict[UUID, ReplayDataMarked] = {}
    steps: dict[UUID, ReplayStep] = {}
    target: RunCreated | None = None

    def text(value: str) -> str:
        """``value``, or the artifact the event bus moved it to because of its size."""
        return artifacts.get(value).decode("utf-8") if REF_PATTERN.match(value) else value

    for event in effective_events(events):
        attempts.apply(event)
        payload = validate_payload(event)
        if isinstance(payload, RunCreated):
            target = target or payload
        elif isinstance(payload, ReplayDataMarked):
            marks.setdefault(payload.attempt_id, payload)
        elif isinstance(payload, ProofStepProposed):
            steps[payload.step_id] = ReplayStep(
                step_id=payload.step_id,
                tactic=text(payload.tactic),
                state_before_fingerprint=payload.state_before_fingerprint,
            )
        elif isinstance(payload, ProofStepVerified) and payload.step_id in steps:
            steps[payload.step_id] = steps[payload.step_id].model_copy(
                update={
                    "status": VerificationStatus.VERIFIED,
                    "state_after_fingerprint": payload.state_after_fingerprint,
                }
            )
        elif isinstance(payload, ProofStepRejected) and payload.step_id in steps:
            code = payload.failure_code
            steps[payload.step_id] = steps[payload.step_id].model_copy(
                update={
                    "status": VerificationStatus.REJECTED,
                    "state_after_fingerprint": payload.state_after_fingerprint,
                    "failure_code": None if code is None else code.value,
                    "message": text(payload.message),
                }
            )
        elif isinstance(payload, ProofTacticChecked) and payload.step_id in steps:
            code = payload.failure_code
            signal = ReplayTactic(
                index=payload.index,
                tactic=payload.tactic,
                goals_before=payload.goals_before,
                goals_after=payload.goals_after,
                failure_code=None if code is None else code.value,
            )
            step = steps[payload.step_id]
            steps[payload.step_id] = step.model_copy(update={"tactics": (*step.tactics, signal)})
    found: list[ReplayExample] = []
    excluded: set[UUID] = set()
    for attempt_id, mark in marks.items():
        attempt = attempts.get(attempt_id)
        if (
            attempt is None
            or target is None
            or target.lean_code is None
            or target.statement_id != mark.formal_statement_id
        ):
            excluded.add(attempt_id)
            continue
        found.append(_example(mark, attempt, target, text(target.lean_code), steps))
    return found, excluded


def _example(
    mark: ReplayDataMarked,
    attempt: ProofAttemptRecord,
    target: RunCreated,
    lean_code: str,
    steps: Mapping[UUID, ReplayStep],
) -> ReplayExample:
    verification = attempt.verification
    return ReplayExample(
        attempt_id=mark.attempt_id,
        task_id=f"{mark.problem_id}/{target.statement_hash}",
        run_id=attempt.run_id,
        marker=mark.marker,
        agent_id=mark.agent_id,
        agent_version=mark.agent_version,
        model_name=mark.model_name,
        model_version=mark.model_version,
        prompt_version=mark.prompt_version,
        strategy_id=mark.strategy_id,
        problem_id=mark.problem_id,
        problem_class=mark.problem_class,
        statement_hash=target.statement_hash,
        lean_code=lean_code,
        verification_status=verification.status,
        verification_result_id=verification.verification_result_id,
        sft_eligible=mark.sft_eligible and attempt.terminal_success,
        steps=tuple(steps[step_id] for step_id in attempt.step_ids),
        budget=attempt.setup.budget,
        resources=attempt.resources,
    )


def _split(
    name: str,
    examples: Iterable[ReplayExample],
    variants: ProblemVariantProjection,
    recipe: Recipe,
    parent: DatasetManifest | None,
) -> DatasetSplit:
    items = _items({example.task_id: example for example in examples}, variants)
    unknown = set(recipe.test_problems) - {item.problem_id for item in items}
    if unknown:
        raise ValueError(f"test problems without marked attempt: {sorted(map(str, unknown))}")
    named = {item.family for item in items if item.problem_id in recipe.test_problems}
    old_test = set(parent.split.test) if parent else set()
    old_train = set(parent.split.train) if parent else set()
    tested = {item.family for item in items if item.id in old_test}
    trained = {item.family for item in items if item.id in old_train}
    drawn = {
        family
        for family in {item.family for item in items} - trained
        if _draw(name, family) < recipe.test_share
    }
    split = split_by_family(name, items, named | tested | drawn)
    leaks = find_leaks(split, items, variants)
    if leaks:  # pragma: no cover - families contain every link find_leaks knows
        raise AssertionError(f"families do not separate near variants: {leaks}")
    return DatasetSplit.create(
        name=name,
        strategy=split.strategy,
        train=split.train,
        test=split.test,
        version=1 if parent is None else parent.version + 1,
    )


def _draw(name: str, family: str) -> float:
    """A fixed pseudo-random number in [0, 1) for a family of a dataset."""
    digest = hashlib.sha256(f"{name}\n{family}".encode()).digest()
    return int.from_bytes(digest[:6]) / 2**48


def _items(
    tasks: Mapping[str, ReplayExample], variants: ProblemVariantProjection
) -> list[SplitItem]:
    """The tasks with their family: the smallest ID of all tasks connected to them."""
    structures = {task_id: _structure(task.lean_code) for task_id, task in tasks.items()}
    parent = {task_id: task_id for task_id in tasks}

    def root(task_id: str) -> str:
        while parent[task_id] != task_id:
            task_id = parent[task_id]
        return task_id

    owner: dict[tuple[str, object], str] = {}
    for task_id, task in sorted(tasks.items()):
        problems, prints = related_problems(task.problem_id, structures[task_id], variants)
        keys: list[tuple[str, object]] = [("statement", task.statement_hash)]
        keys += [("problem", problem) for problem in problems]
        keys += [("structure", structure) for structure in prints]
        for key in keys:
            first, second = sorted((root(owner.setdefault(key, task_id)), root(task_id)))
            parent[second] = first
    return [
        SplitItem(
            id=task_id,
            family=root(task_id),
            problem_id=task.problem_id,
            structure_fingerprint=structures[task_id],
        )
        for task_id, task in sorted(tasks.items())
    ]


def _structure(lean_code: str) -> str | None:
    """Structure fingerprint, ``None`` if the parser cannot read the statement.

    Such a task is still linked by its problem, its statement hash and recorded variants.
    """
    try:
        return structure_of(lean_code)
    except ValueError:
        return None


__all__ = [
    "BUILDER",
    "Dataset",
    "DatasetManifest",
    "EmptyDatasetError",
    "Recipe",
    "ReplayExample",
    "ReplayStep",
    "build_dataset",
    "parse_examples",
]
