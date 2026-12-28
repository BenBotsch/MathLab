"""Cross-problem reuse of verified lemmas (F-10.09).

The end-to-end test needs the Lean image (``MATHLAB_TEST_LEAN_IMAGE``); it checks two proofs
with recheck, about a minute.
"""

import asyncio
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from mathlab.core.contracts import RequestContext, VerifyRequest
from mathlab.core.lean_context import strip_comments
from mathlab.core.status import VerificationStatus
from mathlab.core.target import ConfirmedStatement, statement_hash
from mathlab.engines.lean_check import TOOLCHAIN, CheckOutcome, LeanChecker
from mathlab.engines.verification_archive import archive_check
from mathlab.knowledge.knowledge_agent import KnowledgeAgent, KnowledgeInput
from mathlab.knowledge.knowledge_ingest import statement_text
from mathlab.knowledge.knowledge_reuse import (
    ReusableLemma,
    ReuseError,
    TargetLemmas,
    find_reusable,
    inline,
    load_reusable,
    prompt_hint,
    reuse_counts,
    source_ref,
    with_lemmas,
)
from mathlab.storage.artifacts import ArtifactIntegrityError, FileSystemArtifactStore
from mathlab.storage.knowledge import ValidityScope
from mathlab.testing.events import Log, step_proposed, step_rejected, step_verified
from mathlab.testing.knowledge import FakeSource
from test_knowledge_ingest import stored_manifest

IMAGE = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")
needs_image = pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
NOW = datetime(2026, 12, 9, tzinfo=UTC)
NAT = "\N{DOUBLE-STRUCK CAPITAL N}"
ALL = "\N{FOR ALL}"


def lemma(statement: str, proof: str = "by omega") -> ReusableLemma:
    return ReusableLemma(
        object_id=uuid4(),
        name="aux",
        statement=statement,
        proof_code=proof,
        origin_source_id=uuid4(),
        manifest="sha256:" + "0" * 64,
        verification_result_id=uuid4(),
    )


def test_inline_turns_binders_into_a_function() -> None:
    found = inline(lemma("theorem aux (a b : Nat) (h : a ≤ b) : a < b + 1"))
    assert found == "have aux := fun (a b : Nat) (h : a ≤ b) => (show a < b + 1 from by omega)"
    assert inline(lemma("theorem aux : 2 + 2 = 4", "by norm_num")) == (
        "have aux := (show 2 + 2 = 4 from by norm_num)"
    )
    with pytest.raises(ReuseError):
        inline(lemma("theorem aux"))


def test_unknown_or_unverified_object_is_not_reusable(tmp_path: Path) -> None:
    src = FakeSource()
    store = FileSystemArtifactStore(tmp_path)
    with pytest.raises(ReuseError, match="unknown"):
        load_reusable(src, store, uuid4())
    open_id = src.add(
        "open", None, verification_status=VerificationStatus.OPEN, proof_artifact_id=None
    )
    with pytest.raises(ReuseError, match="not verified"):
        load_reusable(src, store, open_id)


def test_only_verified_steps_count_as_reuse() -> None:
    reused = lemma("theorem aux : True", "trivial")
    ref = source_ref(reused).model_dump(mode="json")
    log = Log()
    attempt = uuid4()
    verified, rejected, pending, plain = uuid4(), uuid4(), uuid4(), uuid4()
    for step in (verified, rejected, pending):
        log.add("proof.step.proposed", step_proposed(step, attempt, sources=[ref]))
    log.add("proof.step.proposed", step_proposed(plain, attempt))
    log.add("proof.step.verified", step_verified(verified, uuid4()))
    log.add("proof.step.verified", step_verified(plain, uuid4()))
    log.add("proof.step.rejected", step_rejected(rejected))
    log.add("proof.step.accepted", {"step_id": str(pending)})
    assert reuse_counts(log.events) == {reused.object_id: 1}


def confirmed(statement: str) -> ConfirmedStatement:
    imports = ("Mathlib",)
    return ConfirmedStatement(
        id=uuid4(),
        version=1,
        created_at=NOW,
        problem_id=uuid4(),
        formal_statement_id=uuid4(),
        lean_code=statement,
        imports=imports,
        toolchain=TOOLCHAIN,
        statement_hash=statement_hash(statement, imports, TOOLCHAIN),
    )


def check(checker: LeanChecker, target: ConfirmedStatement, proof: str) -> CheckOutcome:
    request = VerifyRequest(
        statement_id=target.id,
        statement_hash=target.statement_hash,
        lean_code=target.lean_code,
        proof_code=proof,
    )
    ctx = RequestContext(trace_id=uuid4(), idempotency_key=str(uuid4()), timeout_seconds=300)
    return asyncio.run(checker.check_outcome(request, ctx))


@needs_image
def test_lemma_of_one_problem_is_found_and_applied_to_another(tmp_path: Path) -> None:
    assert IMAGE is not None
    store = FileSystemArtifactStore(tmp_path / "artifacts")
    first = confirmed("theorem sq_sum_le (a b : Nat) : a * a + b * b ≤ (a + b) * (a + b)")
    second = confirmed("theorem two_sq_le (n : Nat) : n * n + n * n ≤ (n + n) * (n + n)")
    targets = {first.id: first, second.id: second}
    checker = LeanChecker(IMAGE, targets=targets.get)

    # Run 1 verifies the lemma; ingestion stores it with its archive manifest (F-10.03).
    outcome = check(checker, first, "by nlinarith [Nat.zero_le (a * b)]")
    assert outcome.response.valid_steps == 1, outcome.response.messages
    result = archive_check(store, outcome, id=uuid4(), created_at=NOW)
    run_one = uuid4()
    src = FakeSource()
    lemma_id = src.add(
        "sq_sum_le",
        f"∀ a b : {NAT}, a * a + b * b ≤ (a + b) * (a + b)",
        source_id=run_one,
        proof_artifact_id=result.archive_artifact,
    )

    # Run 2 on another problem finds the lemma with its provenance.
    found = KnowledgeAgent(src).lookup(
        KnowledgeInput(goal=f"∀ n : {NAT}, n * n + n * n ≤ (n + n) * (n + n)")
    )
    (hit,) = [p for p in found.premises if p.object_id == lemma_id]
    assert hit.usable and hit.trust_level == "VERIFIED" and hit.source_id == run_one

    reusable = load_reusable(src, store, lemma_id)
    assert reusable.origin_source_id == run_one
    assert reusable.manifest == result.archive_artifact
    proof = f"by\n  {inline(reusable)}\n  exact sq_sum_le n n"
    applied = check(checker, second, proof)
    assert applied.response.valid_steps == 1, applied.response.messages

    # Only the verified step counts as reuse.
    log = Log()
    step = uuid4()
    ref = source_ref(reusable).model_dump(mode="json")
    log.add("proof.step.proposed", step_proposed(step, uuid4(), tactic=proof, sources=[ref]))
    log.add("proof.step.verified", step_verified(step, uuid4()))
    assert reuse_counts(log.events) == {lemma_id: 1}

    # A changed archive is never reused.
    manifest = store.get(result.archive_artifact)
    source_path = next(
        p
        for p in (tmp_path / "artifacts").rglob("*")
        if p.is_file() and b"sq_sum_le" in p.read_bytes() and p.read_bytes() != manifest
    )
    source_path.write_bytes(b"tampered")
    with pytest.raises(ArtifactIntegrityError):
        load_reusable(src, store, lemma_id)


def test_with_lemmas_inlines_and_cites_only_named_lemmas() -> None:
    aux = lemma("theorem aux (a : Nat) : a ≤ a + 1")
    have = inline(aux)
    assert with_lemmas("by exact aux n", [aux]) == (
        f"by\n  {have}\n  exact aux n",
        (source_ref(aux),),
    )
    assert with_lemmas("by\n  have h := aux n\n  omega", [aux]) == (
        f"by\n  {have}\n  have h := aux n\n  omega",
        (source_ref(aux),),
    )
    # A longer name, a qualified name or no ``by`` is no use of ``aux``.
    for proof in ("by exact aux2 n", "by exact Nat.aux n", "fun n => aux n"):
        assert with_lemmas(proof, [aux]) == (proof, ())


TARGET = f"theorem t (a b : {NAT}) : a + b = b + a"


def entry_in_graph(
    src: FakeSource, store: FileSystemArtifactStore, name: str, header: str, run_id: UUID
) -> UUID:
    """A verified entry for ``header`` with its own archive."""
    return src.add(
        name,
        statement_text(header),
        source_id=run_id,
        proof_artifact_id=stored_manifest(store, header),
    )


def copy_in_graph(src: FakeSource, store: FileSystemArtifactStore, name: str, run_id: UUID) -> UUID:
    """A verified entry with its own archive for the same helper lemma."""
    return entry_in_graph(src, store, name, f"theorem aux (a : {NAT}) : a + 0 = a", run_id)


def test_copies_of_a_lemma_are_offered_once(tmp_path: Path) -> None:
    src, store = FakeSource(), FileSystemArtifactStore(tmp_path)
    runs = {name: uuid4() for name in ("a_copy", "b_copy")}
    copies = {name: copy_in_graph(src, store, name, run) for name, run in runs.items()}
    (found,) = find_reusable(src, store, TARGET)
    assert found.object_id == copies["a_copy"]
    proof, cited = with_lemmas("by exact aux a", [found])
    assert proof.count("have aux :=") == 1 and cited == (source_ref(found),)


def test_broken_or_excluded_copy_does_not_hide_another(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    src, store = FakeSource(), FileSystemArtifactStore(tmp_path)
    own_problem, run_on_it, other_run = uuid4(), uuid4(), uuid4()
    excluded = copy_in_graph(src, store, "a_copy", run_on_it)
    allowed = copy_in_graph(src, store, "b_copy", other_run)
    problems = {run_on_it: own_problem, other_run: uuid4()}
    target = TargetLemmas(src, store, frozenset({own_problem}), frozenset(), problems.get)
    assert [found.object_id for found in target.find(TARGET)] == [allowed]
    assert [found.object_id for found in find_reusable(src, store, TARGET)] == [excluded]

    broken = src.objs[excluded].model_copy(update={"proof_artifact_id": "sha256:" + "0" * 64})
    src.objs[excluded] = broken
    assert [found.object_id for found in find_reusable(src, store, TARGET)] == [allowed]
    assert f"knowledge object {excluded} not reusable" in caplog.text


def test_lemmas_of_one_name_are_offered_under_different_names(tmp_path: Path) -> None:
    src, store = FakeSource(), FileSystemArtifactStore(tmp_path)
    headers = (
        f"theorem aux (a : {NAT}) : a + 0 = a",
        f"theorem aux (a : {NAT}) : 0 + a = a",
    )
    ids = [
        entry_in_graph(src, store, name, header, uuid4())
        for name, header in zip(("a_entry", "b_entry"), headers, strict=True)
    ]

    found = find_reusable(src, store, TARGET)
    first, second = found
    assert [(lem.object_id, lem.name) for lem in found] == [(ids[0], "aux"), (ids[1], "aux_2")]
    assert second.statement == f"theorem aux_2 (a : {NAT}) : 0 + a = a"
    assert f"- {first.statement}\n- {second.statement}\n" in prompt_hint(found)

    for proof, named in (
        ("by exact aux a", [first]),
        ("by exact aux_2 a", [second]),
        ("by exact (aux a).trans (aux_2 a).symm", [first, second]),
    ):
        inlined, cited = with_lemmas(proof, found)
        assert [line.split()[1] for line in inlined.split("\n") if "have " in line] == [
            lem.name for lem in named
        ]
        assert cited == tuple(source_ref(lem) for lem in named)


def test_a_new_name_does_not_take_the_name_of_another_lemma(tmp_path: Path) -> None:
    src, store = FakeSource(), FileSystemArtifactStore(tmp_path)
    # The same statement on two domains keeps two places (F-10.30).
    low = entry_in_graph(src, store, "a_entry", f"theorem aux (a : {NAT}) : a + 0 = a", uuid4())
    high = entry_in_graph(src, store, "b_entry", f"theorem aux (a : {NAT}) : a + 0 = a", uuid4())
    other = entry_in_graph(src, store, "c_entry", f"theorem aux_2 (a : {NAT}) : 0 + a = a", uuid4())
    src.domains[high] = ValidityScope(scope=("a > 0",))

    found = find_reusable(src, store, TARGET)
    assert {lem.object_id: lem.name for lem in found} == {low: "aux", high: "aux_3", other: "aux_2"}


@needs_image
def test_lean_accepts_a_proof_that_uses_two_lemmas_of_one_name(tmp_path: Path) -> None:
    assert IMAGE is not None
    src, store = FakeSource(), FileSystemArtifactStore(tmp_path)
    for name, header in (
        ("a_entry", "theorem aux (a : Nat) : a + 0 = a"),
        ("b_entry", "theorem aux (a : Nat) : 0 + a = a"),
    ):
        entry_in_graph(src, store, name, header, uuid4())
    target = confirmed("theorem swap_zero (a : Nat) : a + 0 = 0 + a")
    checker = LeanChecker(IMAGE, targets={target.id: target}.get)

    proof, cited = with_lemmas(
        "by exact (aux a).trans (aux_2 a).symm", find_reusable(src, store, target.lean_code)
    )

    assert len(cited) == 2
    outcome = check(checker, target, proof)
    assert outcome.response.valid_steps == 1, outcome.response.messages


def test_inline_keeps_the_proof_out_of_line_comments() -> None:
    have = inline(lemma("theorem aux (n : Nat) : n + 0 = n -- note", "by simp -- done"))

    expected = "have aux := fun (n : Nat) => (show n + 0 = n from by simp )"
    assert " ".join(strip_comments(have).split()) == expected


@needs_image
def test_lean_accepts_an_inlined_lemma_with_line_comments() -> None:
    """Neither the statement's comment nor the proof's hides the rest of the line (F-03.22)."""
    target = confirmed("theorem uses_aux (n : Nat) : n + 0 = n")
    checker = LeanChecker(IMAGE or "unused", targets={target.id: target}.get)
    have = inline(lemma("theorem aux (n : Nat) : n + 0 = n -- note", "by simp -- done"))

    outcome = check(checker, target, f"by\n  {have}\n  exact aux n")

    assert outcome.response.valid_steps == 1, outcome.response.messages
