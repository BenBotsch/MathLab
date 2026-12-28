"""Recheck stored ``VERIFIED`` results and withdraw rejected ones (F-04.26).

The database tests run when ``MATHLAB_TEST_DATABASE_URL`` is set, the container test when
``MATHLAB_TEST_LEAN_IMAGE`` names the Lean image.
"""

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from mathlab import reverification
from mathlab.core.contracts import VerifyRequest
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import validate_payload
from mathlab.core.levels import EpistemicLevel
from mathlab.core.primitives import ArtifactRef
from mathlab.core.provenance import Provenance, SourceKind, SourceRef, VersionContext
from mathlab.core.status import VerificationStatus
from mathlab.core.target import ConfirmedStatement, statement_hash
from mathlab.engines.lean_check import (
    DEFAULT_LIMITS,
    TOOLCHAIN,
    AxiomPolicy,
    AxiomReport,
    RecheckReport,
    classify_axioms,
    lean_source,
)
from mathlab.engines.sandbox import SandboxUnavailableError
from mathlab.engines.verification_archive import VerificationManifest
from mathlab.knowledge.knowledge_ingest import ingest_run
from mathlab.reverification import Verdict, find_archives, recheck_archived, reverify
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.events import EventDraft, PostgresEventStore
from mathlab.storage.knowledge import (
    KnowledgeEdge,
    KnowledgeObject,
    ObjectClass,
    PostgresKnowledgeStore,
    Relation,
)
from mathlab.testing.events import Log, step_verified

URL = os.environ.get("MATHLAB_TEST_DATABASE_URL")
IMAGE = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")
NOW = datetime(2026, 12, 28, tzinfo=UTC)
STATEMENT = "theorem t (n : Nat) : n + 0 = n"
MARKER = "MATHLAB-AXIOMS-test"
REJECTION = "uncaught exception: t differs from the statement"
NO_MODULE = "\nlean wrote no module for the proof"
KERNEL_BYPASS = (
    "by\n"
    "  set_option debug.skipKernelTC true in\n"
    "  run_tac Lean.addDecl (.thmDecl { name := `t.bad, levelParams := [], "
    "type := Lean.mkConst ``False, value := Lean.mkConst ``True.intro })\n"
    "  exact t.bad"
)
"""Adds a declaration of ``False`` without the kernel, as in ``test_lean_recheck``."""


class Events:
    def __init__(self, *logs: Log) -> None:
        self.events = [e for log in logs for e in log.events]

    def read(self, run_id: UUID, after_sequence: int = 0) -> list[EventEnvelope]:
        return [e for e in self.events if e.run_id == run_id and e.sequence > after_sequence]

    def run_ids(self) -> list[UUID]:
        return list(dict.fromkeys(e.run_id for e in self.events))

    def append(self, draft: EventDraft) -> EventEnvelope:
        event = EventEnvelope(**dict(draft), sequence=len(self.read(draft.run_id)) + 1)
        validate_payload(event)
        assert all(e.event_id != event.event_id for e in self.events)
        self.events.append(event)
        return event


class Knowledge:
    def __init__(self) -> None:
        self.withdrawn: list[ArtifactRef] = []

    def withdraw(self, artifact: ArtifactRef) -> int:
        self.withdrawn.append(artifact)
        return 1


class Rechecker:
    """Rejects every source that contains ``forged``; records the calls."""

    def __init__(self, **failure: Any) -> None:
        self.failure = {"exit_code": 1, "timed_out": False, "output": REJECTION} | failure
        self.calls: list[tuple[str, str, str, str, bool]] = []

    def __call__(
        self, image: str, source: str, statement: str, theorem: str, *args: Any
    ) -> RecheckReport:
        self.calls.append((image, source, statement, theorem, args[-1]))
        if "forged" in source:
            return RecheckReport(fresh=args[-1], passed=False, **self.failure)
        return RecheckReport(fresh=args[-1], passed=True, exit_code=0, timed_out=False, output="")


@pytest.fixture
def store(tmp_path: Path) -> FileSystemArtifactStore:
    return FileSystemArtifactStore(tmp_path / "artifacts")


def target(toolchain: str = TOOLCHAIN, lean_code: str = STATEMENT) -> ConfirmedStatement:
    imports = ("Mathlib",)
    return ConfirmedStatement(
        id=uuid4(),
        version=1,
        created_at=NOW,
        problem_id=uuid4(),
        formal_statement_id=uuid4(),
        lean_code=lean_code,
        imports=imports,
        toolchain=toolchain,
        statement_hash=statement_hash(lean_code, imports, toolchain),
    )


def archive(
    store: FileSystemArtifactStore,
    result_id: UUID,
    source: str,
    *,
    goal: ConfirmedStatement | None = None,
    image: str = "mathlab-lean:test",
) -> ArtifactRef:
    goal = goal or target()
    report: AxiomReport = classify_axioms("t", ["propext"], AxiomPolicy())
    manifest = VerificationManifest(
        verification_result_id=result_id,
        target=goal,
        statement_hash=goal.statement_hash,
        toolchain=goal.toolchain,
        checker="lean",
        checker_version="test",
        image=image,
        image_id=None,
        limits=DEFAULT_LIMITS,
        policy=AxiomPolicy(),
        marker=MARKER,
        environment_fingerprint=None,
        source=store.put(source.encode(), "text/plain"),
        log=store.put(b"", "text/plain"),
        axiom_report=store.put(report.model_dump_json().encode(), "application/json"),
        proof_code="by simp",
    )
    return store.put(manifest.model_dump_json().encode(), "application/json")


def verified_lemma(log: Log, result_id: UUID, artifact: ArtifactRef | None) -> UUID:
    lemma_id = uuid4()
    log.add("proof.goal.created", {"proof_node_id": str(lemma_id), "goal": "g"})
    log.add("lemma.discovered", {"lemma_id": str(lemma_id), "name": "l"})
    payload = {"lemma_id": str(lemma_id), "verification_result_id": str(result_id)}
    if artifact is not None:
        payload["artifact"] = artifact
    log.add("lemma.verified", payload, agent_id="verifier")
    return lemma_id


def two_results(store: FileSystemArtifactStore) -> tuple[Log, UUID, UUID, ArtifactRef]:
    """A run with one honest and one forged verified lemma."""
    log, good, bad = Log(), uuid4(), uuid4()
    verified_lemma(log, good, archive(store, good, "honest"))
    forged = archive(store, bad, "forged")
    verified_lemma(log, bad, forged)
    return log, good, bad, forged


def test_names_every_failed_result_and_writes_nothing_without_apply(
    store: FileSystemArtifactStore,
) -> None:
    log, good, bad, _ = two_results(store)
    events, knowledge, rechecker = Events(log), Knowledge(), Rechecker()

    findings = reverify(events, store, knowledge, apply=False, rechecker=rechecker)

    assert {f.verification_result_id: f.verdict for f in findings} == {
        good: Verdict.CONFIRMED,
        bad: Verdict.REJECTED,
    }
    assert not any(f.withdrawn for f in findings)
    assert events.events == log.events and knowledge.withdrawn == []
    assert [c[1] for c in rechecker.calls] == ["honest", "forged"]
    image, _, statement, theorem, fresh = rechecker.calls[0]
    assert (image, theorem, fresh) == ("mathlab-lean:test", "t", False)
    assert STATEMENT in statement and "sorry" in statement


def test_withdraws_by_a_new_event_and_leaves_stored_events(
    store: FileSystemArtifactStore,
) -> None:
    log, _, bad, forged = two_results(store)
    events, knowledge = Events(log), Knowledge()
    before = [e.model_dump_json() for e in events.events]

    reverify(events, store, knowledge, apply=True, rechecker=Rechecker())

    assert [e.model_dump_json() for e in events.events[:-1]] == before
    revoked = events.events[-1]
    assert revoked.type == "proof.verification.revoked" and revoked.run_id == log.run_id
    cause = next(e for e in log.events if e.payload.get("verification_result_id") == str(bad))
    assert revoked.parent_event_id == cause.event_id
    assert revoked.payload["verification_result_id"] == str(bad)
    assert revoked.payload["artifact"] == forged
    report = RecheckReport.model_validate_json(store.get(str(revoked.payload["recheck"])))
    assert not report.passed and revoked.payload["reason"] == REJECTION
    assert knowledge.withdrawn == [forged]


def test_withdraws_once_in_every_run_that_names_the_result(
    store: FileSystemArtifactStore,
) -> None:
    log, _, bad, forged = two_results(store)
    other = Log()
    other.add("proof.completed", {"attempt_id": str(uuid4()), "verification_result_id": str(bad)})
    events, rechecker = Events(log, other), Rechecker()

    reverify(events, store, Knowledge(), apply=True, rechecker=rechecker)
    count, calls = len(events.events), len(rechecker.calls)
    knowledge = Knowledge()
    again = reverify(events, store, knowledge, apply=True, rechecker=rechecker)

    revoked = [e for e in events.events if e.type == "proof.verification.revoked"]
    assert {e.run_id for e in revoked} == {log.run_id, other.run_id} and len(revoked) == 2
    assert len(events.events) == count
    assert bad not in {f.verification_result_id for f in again}
    assert len(rechecker.calls) == calls + 1  # only the honest one again
    assert knowledge.withdrawn == [forged]  # repeated, in case the first run stopped before it


def test_run_filter_withdraws_in_other_runs_too(store: FileSystemArtifactStore) -> None:
    log, _, bad, _ = two_results(store)
    other = Log()
    other.add("proof.completed", {"attempt_id": str(uuid4()), "verification_result_id": str(bad)})
    unrelated = Log()
    result_id = uuid4()
    verified_lemma(unrelated, result_id, archive(store, result_id, "honest elsewhere"))
    events = Events(log, other, unrelated)

    findings = reverify(
        events,
        store,
        Knowledge(),
        apply=True,
        run_ids=[other.run_id],
        rechecker=Rechecker(),
    )

    assert [f.verification_result_id for f in findings] == [bad]
    assert {e.run_id for e in events.events if e.type == "proof.verification.revoked"} == {
        log.run_id,
        other.run_id,
    }


@pytest.mark.parametrize(
    "failure",
    [
        {"timed_out": True},
        {"exit_code": 137},
        {"exit_code": None},
        {"output": "uncaught exception: leanchecker rejects the module: \n"},
        {"output": "uncaught exception: leanchecker rejects the module: PANIC: out of memory"},
        {"output": "uncaught exception: leanchecker rejects the module: (kernel) deep recursion"},
        {"output": "uncaught exception: lean rejects the module: unknown module prefix 'Mathlib'"},
        {"output": "Proof.lean:3:2: error: unknown identifier 'Nat.old_name'" + NO_MODULE},
        {"output": REJECTION + NO_MODULE},  # printed by the proof run, which failed
        {"output": "error: unknown module" + "\nlean wrote no module for the statement"},
    ],
)
def test_a_failure_that_is_no_verdict_on_the_proof_is_undecided(
    store: FileSystemArtifactStore, failure: dict[str, Any]
) -> None:
    log, _, bad, _ = two_results(store)
    events, knowledge = Events(log), Knowledge()

    findings = reverify(events, store, knowledge, apply=True, rechecker=Rechecker(**failure))

    [finding] = [f for f in findings if f.verification_result_id == bad]
    assert finding.verdict is Verdict.UNDECIDED and finding.reason and not finding.withdrawn
    assert events.events == log.events and knowledge.withdrawn == []


@pytest.mark.parametrize(
    "failure",
    [
        {"output": "uncaught exception: the proof uses the axiom sorryAx"},
        {"output": "uncaught exception: malformed module: names"},
        {"output": "uncaught exception: unknown theorem t"},
        {
            "output": "uncaught exception: leanchecker rejects the module: uncaught exception:"
            " while replaying t:\n(kernel) declaration type mismatch"
        },
        {"exit_code": 0, "output": "forged report" + NO_MODULE},
    ],
)
def test_a_verdict_on_the_proof_rejects(
    store: FileSystemArtifactStore, failure: dict[str, Any]
) -> None:
    rid = uuid4()
    ref = archive(store, rid, "forged")
    assert recheck_archived(store, rid, ref, rechecker=Rechecker(**failure)).verdict is (
        Verdict.REJECTED
    )


def test_an_archive_no_event_names_is_found_in_the_store(store: FileSystemArtifactStore) -> None:
    log, rid = Log(), uuid4()
    ref = archive(store, rid, "forged")
    log.add("proof.completed", {"attempt_id": str(uuid4()), "verification_result_id": str(rid)})
    events, knowledge = Events(log), Knowledge()

    [finding] = reverify(
        events,
        store,
        knowledge,
        apply=True,
        rechecker=Rechecker(),
        locate=lambda ids: find_archives(store, ids),
    )

    assert finding.withdrawn and knowledge.withdrawn == [ref]
    assert events.events[-1].payload["artifact"] == ref


def test_an_interrupted_withdrawal_is_completed_without_a_new_verdict(
    store: FileSystemArtifactStore,
) -> None:
    log, _, bad, forged = two_results(store)
    other = Log()
    other.add("proof.completed", {"attempt_id": str(uuid4()), "verification_result_id": str(bad)})
    events = Events(log)
    reverify(events, store, Knowledge(), apply=True, rechecker=Rechecker())
    events.events += other.events  # as if the run had stopped before this one
    knowledge = Knowledge()

    findings = reverify(
        events, store, knowledge, apply=True, rechecker=Rechecker(timed_out=True, exit_code=None)
    )

    [finding] = [f for f in findings if f.verification_result_id == bad]
    assert finding.withdrawn and finding.reason == REJECTION
    assert events.events[-1].run_id == other.run_id
    assert events.events[-1].type == "proof.verification.revoked"
    assert knowledge.withdrawn == [forged]


def test_an_unusable_archive_is_undecided(store: FileSystemArtifactStore) -> None:
    rid = uuid4()
    cases = {
        None: "no event names an archive",
        "sha256:" + "0" * 64: "unreadable",
        store.put(b"{}", "application/json"): "unreadable",
        archive(store, uuid4(), "forged"): "another verification result",
        archive(store, rid, "forged", goal=target("lean v4.0.0")): "lean v4.0.0",
    }
    for ref, reason in cases.items():
        recheck = recheck_archived(store, rid, ref, rechecker=Rechecker())
        assert recheck.verdict is Verdict.UNDECIDED and reason in recheck.reason


def test_without_a_sandbox_nothing_is_written_and_every_result_is_tried(
    store: FileSystemArtifactStore,
) -> None:
    log, *_ = two_results(store)
    events = Events(log)

    def unavailable(*args: object) -> RecheckReport:
        raise SandboxUnavailableError("no docker")

    findings = reverify(events, store, Knowledge(), apply=True, rechecker=unavailable)

    assert [(f.verdict, f.unchecked) for f in findings] == [(Verdict.UNDECIDED, True)] * 2
    assert events.events == log.events


@pytest.mark.parametrize("event", ["lemma.verified", "proof.completed"])
def test_ingest_leaves_out_a_withdrawn_result(store: FileSystemArtifactStore, event: str) -> None:
    """Also when a later check of the same entry passed: its ID is taken by the withdrawn one."""
    bad, later = uuid4(), uuid4()
    forged, honest = archive(store, bad, "forged"), archive(store, later, "honest")
    log = Log()
    log.add(
        "run.created",
        {
            "problem_id": str(uuid4()),
            "title": "add zero",
            "mode": "BLIND_REDISCOVERY",
            "max_model_calls": 1,
            "max_runtime_seconds": 60,
            "statement_id": str(uuid4()),
            "statement_hash": statement_hash(STATEMENT, ("Mathlib",), TOOLCHAIN),
            "lean_code": STATEMENT,
        },
    )
    lemma_id = uuid4()
    log.add("proof.goal.created", {"proof_node_id": str(lemma_id), "goal": "g"})
    log.add("lemma.discovered", {"lemma_id": str(lemma_id), "name": "l"})
    for result_id, ref in ((bad, forged), (later, honest)):
        if event == "lemma.verified":
            payload = {
                "lemma_id": str(lemma_id),
                "verification_result_id": str(result_id),
                "artifact": ref,
            }
        else:
            step_id = uuid4()
            log.add(
                "proof.step.verified",
                step_verified(step_id, result_id, artifact=ref),
                agent_id="verifier",
            )
            payload = {"attempt_id": str(uuid4()), "verification_result_id": str(result_id)}
        log.add(event, payload, agent_id="verifier")

    class Sink:
        def __init__(self) -> None:
            self.added: list[KnowledgeObject] = []

        def add(self, obj: KnowledgeObject) -> KnowledgeObject:
            self.added.append(obj)
            return obj

    before, after = Sink(), Sink()
    context = VersionContext(toolchain=TOOLCHAIN)
    ingest_run(Events(log), before, log.run_id, context)  # type: ignore[arg-type]
    events = Events(log)
    reverify(events, store, Knowledge(), apply=True, rechecker=Rechecker())
    ingest_run(events, after, log.run_id, context)  # type: ignore[arg-type]

    assert [o.proof_artifact_id for o in before.added] == [forged]
    assert after.added == []


def test_main_reports_a_missing_database(capsys: pytest.CaptureFixture[str]) -> None:
    assert reverification.main([], env={}) == 1
    assert "error:" in capsys.readouterr().err


def knowledge_entry(artifact: ArtifactRef) -> KnowledgeObject:
    return KnowledgeObject(
        object_id=uuid4(),
        object_class=ObjectClass.LEMMA,
        name="l",
        source_id=uuid4(),
        proof_artifact_id=artifact,
        verification_status=VerificationStatus.VERIFIED,
        created_at=NOW,
    )


def knowledge_edge(
    relation: Relation,
    ends: tuple[KnowledgeObject, KnowledgeObject],
    artifact: ArtifactRef,
    conditions: tuple[str, ...] = (),
) -> KnowledgeEdge:
    return KnowledgeEdge(
        edge_id=uuid4(),
        relation=relation,
        from_object_id=ends[0].object_id,
        to_object_id=ends[1].object_id,
        source_id=uuid4(),
        proof_artifact_id=artifact,
        verification_status=VerificationStatus.VERIFIED,
        provenance=Provenance(
            source=SourceRef(kind=SourceKind.VERIFIER, identifier="lean"),
            conditions=conditions,
            epistemic_level=EpistemicLevel.CONJECTURED,
            version_context=VersionContext(toolchain=TOOLCHAIN),
        ),
        created_at=NOW,
    )


@pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")
def test_knowledge_store_quarantines_what_rests_on_the_archive() -> None:
    assert URL is not None
    knowledge = PostgresKnowledgeStore(URL)
    knowledge.migrate()
    withdrawn, other = ("sha256:" + uuid4().hex * 2 for _ in range(2))
    first, second = knowledge_entry(withdrawn), knowledge_entry(other)
    knowledge.add(first)
    knowledge.add(second)
    edges = [
        knowledge_edge(Relation.DEPENDS_ON, (first, second), withdrawn),
        knowledge_edge(Relation.IS_EQUIVALENT_TO, (first, second), withdrawn),
        knowledge_edge(
            Relation.IS_EQUIVALENT_TO, (second, first), withdrawn, ("equivalence-rule:alpha",)
        ),
        knowledge_edge(Relation.DEPENDS_ON, (second, first), other),
    ]
    knowledge.add_edges(edges)

    assert knowledge.withdraw(withdrawn) == 4
    assert knowledge.withdraw(withdrawn) == 0

    entry, kept = knowledge.get(first.object_id), knowledge.get(second.object_id)
    assert entry is not None and entry.quarantined
    assert kept == second
    stored = [knowledge.get_edge(e.edge_id) for e in edges]
    assert [(e.relation, e.quarantined) for e in stored if e is not None] == [
        (Relation.DEPENDS_ON, True),
        (Relation.SIMILAR_TO, True),
        (Relation.IS_EQUIVALENT_TO, True),
        (Relation.DEPENDS_ON, False),
    ]


@pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")
def test_main_withdraws_on_the_database(
    store: FileSystemArtifactStore,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert URL is not None
    events = PostgresEventStore(URL)
    events.migrate()
    knowledge = PostgresKnowledgeStore(URL)
    run_id, result_id = uuid4(), uuid4()
    forged = archive(store, result_id, "forged")
    log = Log(run_id)
    verified_lemma(log, result_id, forged)
    for event in log.events:
        events.append(EventDraft(**event.model_dump(exclude={"sequence"})))
    entry = knowledge_entry(forged)
    knowledge.add(entry)
    before = events.read(run_id)
    monkeypatch.setattr(reverification, "run_recheck", lambda *a, fresh: Rechecker()(*a, fresh))
    env = {"MATHLAB_DATABASE_URL": URL, "MATHLAB_DATA_DIR": str(store.root.parent)}
    argv = ["--run", str(run_id)]

    assert reverification.main(argv, env) == 0
    assert events.read(run_id) == before
    assert "REJECTED" in capsys.readouterr().out
    assert reverification.main([*argv, "--apply"], env) == 0

    after = events.read(run_id)
    assert after[:-1] == before and after[-1].type == "proof.verification.revoked"
    stored = knowledge.get(entry.object_id)
    assert stored is not None and stored.verification_status is VerificationStatus.REJECTED
    out = capsys.readouterr().out
    assert f"REJECTED withdrawn {result_id}" in out and "1 rejected" in out


@pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_todays_recheck_confirms_a_proof_and_rejects_forged_ones(
    store: FileSystemArtifactStore,
) -> None:
    assert IMAGE is not None
    log = Log()
    results = {}
    for name, statement, proof in (
        ("honest", STATEMENT, "by simp"),
        ("unproven", STATEMENT, "by sorry"),
        ("kernel bypass", "theorem t : False", KERNEL_BYPASS),
        ("ends early", "theorem t : False", "by\n  run_tac (IO.Process.exit 0 : IO Unit)"),
        ("no longer compiles", STATEMENT, "by exact Nat.no_such_lemma n"),
    ):
        goal = target(lean_code=statement)
        request = VerifyRequest(
            statement_id=goal.id,
            statement_hash=goal.statement_hash,
            lean_code=goal.lean_code,
            proof_code=proof,
        )
        result_id = results[name] = uuid4()
        source = lean_source(request, goal.imports, MARKER)
        verified_lemma(log, result_id, archive(store, result_id, source, goal=goal, image=IMAGE))

    findings = reverify(Events(log), store, Knowledge(), apply=False)

    by_id = {f.verification_result_id: f for f in findings}
    assert {name: by_id[r].verdict for name, r in results.items()} == {
        "honest": Verdict.CONFIRMED,
        "unproven": Verdict.REJECTED,
        "kernel bypass": Verdict.REJECTED,
        "ends early": Verdict.REJECTED,
        "no longer compiles": Verdict.UNDECIDED,
    }, {name: by_id[r].reason for name, r in results.items()}
