"""Replay buffer: content, family split and reproducible builds (F-12.07)."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid5

import pytest
from pydantic import ValidationError

from mathlab.core.entities import VariantKind
from mathlab.core.event import EventEnvelope
from mathlab.core.fingerprint import parse_term
from mathlab.core.status import VerificationStatus
from mathlab.problems.problem_variants import VARIANT_CREATED, new_variant, variant_payload
from mathlab.replay_buffer import (
    Dataset,
    DatasetManifest,
    EmptyDatasetError,
    Recipe,
    ReplayExample,
    build_dataset,
    parse_examples,
)
from mathlab.replay_marks import MARKED, replay_marks
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.testing.events import (
    Log,
    attempt_finished,
    attempt_started,
    step_proposed,
    step_rejected,
    step_verified,
)

NOW = datetime(2026, 12, 15, tzinfo=UTC)
NAT = "\N{DOUBLE-STRUCK CAPITAL N}"
Streams = dict[UUID, list[EventEnvelope]]


def uid(text: str) -> UUID:
    return uuid5(UUID(int=0), text)


def run(key: str, problem: str, statement: str, *, proved: bool = True, mark: bool = True) -> Log:
    """A run with one attempt: a rejected step and, if ``proved``, a verified one.

    All IDs derive from ``key`` and ``problem``, so tests can pin the output.
    """
    log = Log(uid(f"run {key}"))
    attempt, statement_id = uid(f"attempt {key}"), uid(f"statement {key}")
    log.add(
        "run.created",
        {
            "problem_id": str(uid(problem)),
            "title": problem,
            "mode": "ASSISTED_REDISCOVERY",
            "max_model_calls": 1,
            "max_runtime_seconds": 1,
            "statement_id": str(statement_id),
            "statement_hash": f"hash of {statement}",
            "lean_code": statement,
        },
    )
    log.add(
        "proof.attempt.started",
        attempt_started(
            attempt, problem_id=str(uid(problem)), formal_statement_id=str(statement_id)
        ),
    )
    bad, good = uid(f"bad {key}"), uid(f"good {key}")
    log.add("proof.step.proposed", step_proposed(bad, attempt, tactic="ring"))
    log.add("proof.step.rejected", step_rejected(bad, failure_code="TYPE_ERROR"))
    if proved:
        log.add("proof.step.proposed", step_proposed(good, attempt))
        log.add("proof.step.verified", step_verified(good, uid(f"result {key}")))
        log.add(
            "proof.completed",
            {"attempt_id": str(attempt), "verification_result_id": str(uid(f"result {key}"))},
        )
    log.add("proof.attempt.finished", attempt_finished(attempt))
    if mark:
        add_marks(log)
    return log


def add_marks(log: Log) -> None:
    for item in replay_marks(log.events):
        log.add(MARKED, item.model_dump(mode="json"))


def nat(relation: str, variable: str = "x") -> str:
    return f"theorem t ({variable} : {NAT}) : {relation}"


def streams(*logs: Log) -> Streams:
    return {log.run_id: log.events for log in logs}


@pytest.fixture
def store(tmp_path: Path) -> FileSystemArtifactStore:
    return FileSystemArtifactStore(tmp_path / "artifacts")


def build(
    events: Streams,
    store: FileSystemArtifactStore,
    parent: DatasetManifest | None = None,
    **recipe: Any,
) -> Dataset:
    return build_dataset("replay", events, Recipe(**recipe), store, NOW, parent)


def task(problem: str, statement: str) -> str:
    return f"{uid(problem)}/hash of {statement}"


ADD, MUL, LE = nat("x + 0 = x"), nat("x * 1 = x"), nat("x ≤ x")


def test_example_keeps_statement_versions_and_checked_steps(
    store: FileSystemArtifactStore,
) -> None:
    dataset = build(streams(run("1", "p", ADD), run("2", "p", ADD, proved=False)), store)
    examples = {e.attempt_id: e for e in parse_examples(dataset.content)}
    good, bad = examples[uid("attempt 1")], examples[uid("attempt 2")]
    assert good.lean_code == ADD and good.prompt_version == "induction-v3"
    assert [(s.tactic, s.status, s.failure_code, s.message) for s in good.steps] == [
        ("ring", VerificationStatus.REJECTED, "TYPE_ERROR", "type mismatch"),
        ("simp", VerificationStatus.VERIFIED, None, None),
    ]
    assert good.sft_eligible and good.verification_result_id == uid("result 1")
    assert not bad.sft_eligible and bad.verification_status is VerificationStatus.OPEN
    assert (dataset.manifest.examples, dataset.manifest.sft_examples) == (2, 1)


def test_unverified_example_cannot_claim_sft_eligibility(store: FileSystemArtifactStore) -> None:
    (bad,) = parse_examples(build(streams(run("1", "p", ADD, proved=False)), store).content)
    with pytest.raises(ValidationError):
        ReplayExample.model_validate(bad.model_dump() | {"sft_eligible": True})


def test_attempt_rejected_after_marking_is_not_used_for_sft(
    store: FileSystemArtifactStore,
) -> None:
    log = run("1", "p", ADD)
    log.add(
        "proof.verification.failed",
        {"attempt_id": str(uid("attempt 1")), "failure_code": "TYPE_ERROR", "message": "recheck"},
    )
    (example,) = parse_examples(build(streams(log), store).content)
    assert example.verification_status is VerificationStatus.REJECTED
    assert not example.sft_eligible


def test_only_marked_attempts_enter_the_buffer(store: FileSystemArtifactStore) -> None:
    unmarked = run("2", "q", MUL, mark=False)
    dataset = build(streams(run("1", "p", ADD), unmarked), store)
    assert [e.attempt_id for e in parse_examples(dataset.content)] == [uid("attempt 1")]
    assert set(dataset.manifest.streams) == {uid("run 1")}
    with pytest.raises(EmptyDatasetError):
        build(streams(unmarked), store)


def test_attempt_without_known_statement_is_reported_as_excluded(
    store: FileSystemArtifactStore,
) -> None:
    log = Log(uid("run old"))
    attempt = uid("attempt old")
    log.add("proof.attempt.started", attempt_started(attempt))
    log.add("proof.attempt.finished", attempt_finished(attempt))
    add_marks(log)
    dataset = build(streams(run("1", "p", ADD), log), store)
    assert dataset.manifest.excluded == (attempt,)
    assert dataset.manifest.examples == 1


def test_texts_moved_to_artifacts_are_resolved(store: FileSystemArtifactStore) -> None:
    ref = store.put(ADD.encode(), "text/plain")
    moved, inline = run("1", "p", ADD), run("1", "p", ADD)
    payload = moved.events[0].payload | {"lean_code": ref}
    moved.events[0] = moved.events[0].model_copy(update={"payload": payload})
    assert build(streams(moved), store).content == build(streams(inline), store).content


def test_line_separators_inside_strings_survive(store: FileSystemArtifactStore) -> None:
    statement = f"{ADD}\N{LINE SEPARATOR}\u0085\n-- \\n"
    (example,) = parse_examples(build(streams(run("1", "p", statement)), store).content)
    assert example.lean_code == statement


@pytest.mark.parametrize(
    ("second_problem", "second_statement"),
    [("p", MUL), ("q", nat("y + 0 = y", "y"))],
    ids=["same problem", "alpha-equivalent statement"],
)
def test_near_variants_share_a_side(
    store: FileSystemArtifactStore, second_problem: str, second_statement: str
) -> None:
    logs = (run("1", "p", ADD), run("2", second_problem, second_statement), run("3", "r", LE))
    split = build(streams(*logs), store, test_share=0, test_problems=(uid("p"),)).manifest.split
    assert set(split.test) == {task("p", ADD), task(second_problem, second_statement)}
    assert split.train == (task("r", LE),)


def test_unreadable_statement_is_linked_by_its_hash(store: FileSystemArtifactStore) -> None:
    odd = "theorem t : ⟪?⟫"
    logs = (run("1", "p", odd), run("2", "q", odd), run("3", "r", LE))
    split = build(streams(*logs), store, test_share=0, test_problems=(uid("p"),)).manifest.split
    assert set(split.test) == {task("p", odd), task("q", odd)}


def variant_log(problem: str, text: str) -> Log:
    """Records the statement ``text`` as a variant of ``problem`` in a stream of its own."""
    variant = new_variant(
        id=uid(f"variant {problem}"),
        created_at=NOW,
        problem_id=uid(problem),
        kind=VariantKind.REFORMULATION,
        description="d",
        informal_statement="x",
        statement=parse_term(text),
    )
    log = Log(uid("problems"))
    log.add(VARIANT_CREATED, variant_payload(variant))
    return log


def test_recorded_variant_joins_families_and_pulls_them_to_test(
    store: FileSystemArtifactStore,
) -> None:
    logs = (run("1", "p", ADD), run("2", "q", MUL))
    recipe: dict[str, Any] = {"test_share": 0, "test_problems": (uid("p"),)}
    first = build(streams(*logs), store, **recipe).manifest
    assert first.split.train == (task("q", MUL),)
    linked = streams(*logs, variant_log("p", f"∀ x : {NAT}, x * 1 = x"))
    second = build(linked, store, first, test_share=0).manifest
    assert second.split.train == () and len(second.split.test) == 2
    assert uid("problems") in second.streams
    assert not second.same_data(first) and second.content == first.content


def test_later_version_never_trains_on_an_earlier_test_task(
    store: FileSystemArtifactStore,
) -> None:
    logs = [run(str(n), f"p{n}", nat(f"x + {n} = {n} + x * 1")) for n in range(1, 4)]
    first = build(streams(*logs), store, test_share=1).manifest
    assert first.version == 1 and not first.split.train
    logs.append(run("new", "new", LE))
    second = build(streams(*logs), store, first, test_share=0).manifest
    assert second.version == second.split.version == 2
    assert set(first.split.test) <= set(second.split.test)
    assert second.split.train == (task("new", LE),)
    third = build(streams(*logs), store, second, test_share=1).manifest
    assert third.split.split_hash == second.split.split_hash  # training tasks stay as well


def test_build_depends_neither_on_stream_order_nor_on_time(
    store: FileSystemArtifactStore,
) -> None:
    logs = [run(str(n), f"p{n}", nat(f"x = x + {n}")) for n in range(5)]
    first = build(streams(*logs), store)
    second = build_dataset(
        "replay", streams(*reversed(logs)), Recipe(), store, datetime(2030, 1, 1, tzinfo=UTC)
    )
    assert second.content == first.content
    assert second.manifest == first.manifest.model_copy(
        update={"created_at": second.manifest.created_at}
    )


def test_output_of_the_builder_version_is_pinned(store: FileSystemArtifactStore) -> None:
    """If this fails, the build rules changed: raise ``BUILDER`` and update the hashes."""
    manifest = build(streams(run("1", "p", ADD), run("2", "q", MUL, proved=False)), store).manifest
    assert (manifest.builder, manifest.content, manifest.split.split_hash) == (
        "replay-buffer/3",
        "sha256:a788e103c79a5396792d56895136d3c471684f2ff69b1cd36d100c232b406c0d",
        "sha256:c05cc37e3212916ac755b803591e7e077a6addfb95ce7d146a5a3431f65f5440",
    )


def test_invalid_requests_are_refused(store: FileSystemArtifactStore) -> None:
    events = streams(run("1", "p", ADD))
    with pytest.raises(ValueError, match="without marked attempt"):
        build(events, store, test_problems=(uid("missing"),))
    with pytest.raises(ValidationError):
        Recipe(test_share=1.5)
    with pytest.raises(ValidationError, match="unique and sorted"):
        Recipe(test_problems=(UUID(int=2), UUID(int=1)))
    manifest = build(events, store).manifest
    with pytest.raises(ValueError, match="parent belongs to"):
        build_dataset("other", events, Recipe(), store, NOW, manifest)
    with pytest.raises(ValidationError, match="split name and version"):
        DatasetManifest.model_validate(manifest.model_dump() | {"version": 2})
