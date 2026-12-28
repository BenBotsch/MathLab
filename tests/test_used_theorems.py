"""The theorems a checked proof uses (F-10.26).

The Lean test needs the Lean image (``MATHLAB_TEST_LEAN_IMAGE``), the store tests PostgreSQL
(``MATHLAB_TEST_DATABASE_URL``).
"""

import json
import os
from collections.abc import Sequence
from functools import partial
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from mathlab.core.levels import EpistemicLevel
from mathlab.core.status import VerificationStatus
from mathlab.core.target import statement_hash
from mathlab.engines import lean_module
from mathlab.engines.lean_check import (
    GOAL_NAME,
    STANDARD_AXIOMS,
    TOOLCHAIN,
    AxiomReport,
    EquivalentForm,
    equivalence_source,
    statement_source,
)
from mathlab.engines.lean_constants import UsedTheorem, UsedTheoremsError, used_theorems
from mathlab.engines.sandbox import SandboxLimits, SandboxResult
from mathlab.engines.verification_archive import VerificationManifest
from mathlab.knowledge.knowledge_ingest import ingest_run
from mathlab.knowledge.knowledge_search import search_knowledge
from mathlab.knowledge.retrieval import ProofState, RetrievalPipeline
from mathlab.knowledge.used_theorems import UsedTheoremRecorder
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.events import EventDraft, PostgresEventStore
from mathlab.storage.knowledge import (
    LIBRARY_KEY,
    KnowledgeEdge,
    KnowledgeObject,
    ObjectClass,
    PostgresKnowledgeStore,
    Relation,
    UnknownKnowledgeObjectError,
    is_library_entry,
)
from mathlab.testing.events import Log
from mathlab.testing.knowledge import knowledge_edge, knowledge_object
from test_knowledge_ingest import (
    TARGET,
    VERSIONS,
    KnowledgeView,
    MemoryEvents,
    MemoryKnowledge,
    confirmed,
    lemma,
    proved,
    started,
    stored_manifest,
)

URL = os.environ.get("MATHLAB_TEST_DATABASE_URL")
IMAGE = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")
CHECKED_WITH = VERSIONS.model_copy(update={"toolchain": TOOLCHAIN})
MODULE = "Init.Core"

PROOF = """import Mathlib

theorem helper (n : Nat) : n + 0 = n := Nat.add_zero n

-- Nat.zero_add is only named in this comment
theorem target (n : Nat) : n + 0 = n \u2227 n * 1 = n := \u27e8helper n, Nat.mul_one n\u27e9
"""

STATEMENT = "theorem target : True := by sorry\n"
PROVEN = "theorem target (n : Nat) : n + 0 = n \u2227 n * 1 = n"


class Graph(KnowledgeView):
    def add(self, obj: KnowledgeObject) -> KnowledgeObject:
        return self.memory.add(obj)

    def add_edges(self, edges: Sequence[KnowledgeEdge]) -> None:
        for edge in edges:
            self.memory.add_edge(edge)


class Reader:
    """Answers like ``used_theorems``; records what it was asked to read."""

    def __init__(self, *names: str, failure: Exception | None = None) -> None:
        self.names = names
        self.failure = failure
        self.calls: list[tuple[str, str, str]] = []

    def __call__(
        self, source: str, statement: str, theorem: str, axioms: frozenset[str]
    ) -> list[UsedTheorem]:
        self.calls.append((source, statement, theorem))
        if self.failure is not None:
            raise self.failure
        return [UsedTheorem(name=name, module=MODULE) for name in self.names]


def checked_manifest(
    store: FileSystemArtifactStore, source: str = PROOF, theorem: str = "target"
) -> str:
    """The manifest of an accepted check of ``theorem`` in ``source``."""
    manifest = VerificationManifest.model_validate_json(store.get(stored_manifest(store, TARGET)))
    axioms = AxiomReport(
        theorem=theorem, axioms=(), rejected=(), sorry=(), extra_trust=(), custom=()
    )
    checked = manifest.model_copy(
        update={
            "target": confirmed(PROVEN),
            "source": store.put(source.encode(), "text/plain"),
            "axiom_report": store.put(axioms.model_dump_json().encode(), "application/json"),
        }
    )
    return store.put(checked.model_dump_json().encode(), "application/json")


def proven_run(store: FileSystemArtifactStore, manifest: str) -> tuple[Log, MemoryEvents, Graph]:
    """A run whose proven target is in the graph."""
    log, _ = started()
    proved(log, manifest)
    log.add("run.completed", {"final_status": "COMPLETED"})
    events, memory = MemoryEvents(log.events), MemoryKnowledge()
    ingest_run(events, memory, log.run_id, CHECKED_WITH)
    return log, events, Graph(memory)


def recorder(
    events: MemoryEvents, graph: Graph, store: FileSystemArtifactStore, reader: Reader
) -> UsedTheoremRecorder:
    return UsedTheoremRecorder(events, graph, store, reader, CHECKED_WITH)


def test_a_used_theorem_is_linked_with_the_evidence_of_the_check(tmp_path: Path) -> None:
    store = FileSystemArtifactStore(tmp_path)
    manifest = checked_manifest(store)
    log, events, graph = proven_run(store, manifest)
    [entry] = graph.objects()
    reader = Reader("Nat.add_zero", "Nat.mul_one")

    assert recorder(events, graph, store, reader).record_missing() == 2

    [(source, statement, theorem)] = reader.calls
    assert (source, theorem) == (PROOF, "target")
    assert statement == f"import Mathlib\n\n{PROVEN} := by sorry\n"
    used = [graph.get(e.to_object_id) for e in graph.edges_from(entry.object_id)]
    assert sorted(o.name for o in used if o) == ["Nat.add_zero", "Nat.mul_one"]
    for found in used:
        assert found is not None and is_library_entry(found)
        assert found.object_class is ObjectClass.THEOREM
        assert found.verification_status is VerificationStatus.OPEN
        assert found.quarantined
        assert found.content[LIBRARY_KEY] == "Init"
        assert found.content["module"] == MODULE
        assert found.content["library_version"] == TOOLCHAIN
    checked = VerificationManifest.model_validate_json(store.get(manifest))
    for edge in graph.edges():
        assert edge.relation is Relation.USES_THEOREM
        assert edge.verification_status is VerificationStatus.VERIFIED
        assert edge.proof_artifact_id == manifest
        assert edge.source_id == log.run_id
        assert edge.provenance.epistemic_level is EpistemicLevel.FORMALLY_VERIFIED
        assert edge.provenance.verification_result_id == checked.verification_result_id
        [reference] = edge.provenance.library_references
        assert reference.name in {"Nat.add_zero", "Nat.mul_one"}
    updates = events.of_type("knowledge.updated")
    assert [u.payload["entity_type"] for u in updates] == [
        "Theorem",
        "KnowledgeEdge",
        "KnowledgeEdge",
    ]


def test_lemmas_of_a_run_share_one_object_per_library_theorem(tmp_path: Path) -> None:
    store = FileSystemArtifactStore(tmp_path)
    log = Log()
    first = lemma(log, "a", manifest=checked_manifest(store))
    second = lemma(log, "b", manifest=checked_manifest(store))
    events, memory = MemoryEvents(log.events), MemoryKnowledge()
    ingest_run(events, memory, log.run_id, CHECKED_WITH)
    graph = Graph(memory)

    recorder(events, graph, store, Reader("Nat.add_zero")).record_missing()

    [one] = graph.edges_from(first)
    [other] = graph.edges_from(second)
    assert one.to_object_id == other.to_object_id
    assert one.edge_id != other.edge_id
    assert len(graph.objects()) == 3


def test_a_recorded_entry_is_not_read_again_after_a_restart(tmp_path: Path) -> None:
    store = FileSystemArtifactStore(tmp_path)
    _, events, graph = proven_run(store, checked_manifest(store))
    recorder(events, graph, store, Reader("Nat.add_zero")).record_missing()
    again = Reader("Nat.add_zero")

    assert recorder(events, graph, store, again).record_missing() == 0
    assert again.calls == []


def test_only_verified_entries_of_the_checker_toolchain_are_read(tmp_path: Path) -> None:
    store = FileSystemArtifactStore(tmp_path)
    _, events, graph = proven_run(store, checked_manifest(store))
    unverified = knowledge_object(
        verification_status=VerificationStatus.OPEN,
        proof_artifact_id=checked_manifest(store),
    )
    graph.add(unverified)
    reader = Reader("Nat.add_zero")
    other = CHECKED_WITH.model_copy(update={"toolchain": "leanprover/lean4:v4.0.0"})

    assert UsedTheoremRecorder(events, graph, store, reader, other).record_missing() == 0
    assert reader.calls == []
    assert recorder(events, graph, store, reader).record_missing() == 1
    assert graph.edges_from(unverified.object_id) == []


def test_a_failing_entry_does_not_stop_the_others_and_is_tried_once(tmp_path: Path) -> None:
    store = FileSystemArtifactStore(tmp_path)
    _, events, graph = proven_run(store, checked_manifest(store))
    broken = knowledge_object(proof_artifact_id="sha256:" + "0" * 64)
    graph.memory.objects = {broken.object_id: broken, **graph.memory.objects}
    reader = Reader("Nat.add_zero")
    subject = recorder(events, graph, store, reader)

    assert subject.record_missing() == 1
    assert subject.record_missing() == 0
    assert len(reader.calls) == 1


def test_without_a_sandbox_the_entry_is_tried_again(tmp_path: Path) -> None:
    store = FileSystemArtifactStore(tmp_path)
    _, events, graph = proven_run(store, checked_manifest(store))
    reader = Reader("Nat.add_zero", failure=FileNotFoundError("docker"))
    subject = recorder(events, graph, store, reader)

    assert subject.record_missing() == 0
    reader.failure = None
    assert subject.record_missing() == 1


def test_submit_records_in_the_background(tmp_path: Path) -> None:
    store = FileSystemArtifactStore(tmp_path)
    _, events, graph = proven_run(store, checked_manifest(store))
    subject = recorder(events, graph, store, Reader("Nat.add_zero"))

    subject.submit()
    subject.submit()
    subject.join()

    assert len(graph.edges()) == 1


def test_retrieval_and_search_leave_library_theorems_out(tmp_path: Path) -> None:
    store = FileSystemArtifactStore(tmp_path)
    _, events, graph = proven_run(store, checked_manifest(store))
    [entry] = graph.objects()
    recorder(events, graph, store, Reader("Nat.add_zero")).record_missing()
    state = ProofState(goal="\u2200 n : \u2115, n = n", plan=("target", "add_zero"))

    recalled = RetrievalPipeline(graph).retrieve(state)
    searched = search_knowledge(graph, state, 10)

    assert {c.object_id for c in (*recalled.usable, *recalled.rejected)} == {entry.object_id}
    assert {h.entry.object_id for h in (*searched.usable, *searched.rejected)} == {entry.object_id}


class Sandbox:
    """Stands for ``run_sandboxed``: writes the module, then prints ``lines``."""

    def __init__(self, *lines: str, compile_exit: int = 0, module: bool = True) -> None:
        self.lines = lines
        self.compile_exit = compile_exit
        self.module = module
        self.files: list[set[str]] = []

    def __call__(
        self,
        image: str,
        command: Sequence[str],
        workdir: Path,
        limits: SandboxLimits,
        *,
        measure_cpu: bool = False,
    ) -> SandboxResult:
        self.files.append({p.name for p in workdir.iterdir()})
        if "-o" in command:
            if self.module:
                output = command[command.index("-o") + 1].rsplit("/", 1)[1]
                (workdir / output).write_bytes(b"olean")
            return SandboxResult(
                exit_code=self.compile_exit,
                stdout="",
                stderr="",
                timed_out=False,
                failure_class=None,
            )
        return SandboxResult(
            exit_code=0,
            stdout="\n".join(self.lines),
            stderr="",
            timed_out=False,
            failure_class=None,
        )


def test_the_reading_sandbox_holds_no_source_of_the_proof(monkeypatch: pytest.MonkeyPatch) -> None:
    lines = [json.dumps({"name": name, "module": MODULE}) for name in ("b", "a")]
    sandbox = Sandbox(*lines)
    monkeypatch.setattr(lean_module, "run_sandboxed", sandbox)

    found = used_theorems("image", PROOF, STATEMENT, "target", ())

    assert [used.name for used in found] == ["a", "b"]
    assert sandbox.files == [
        {"Proof.lean"},
        {"Proof.lean"},
        {
            lean_module.OLEAN_NAME,
            lean_module.STATEMENT_DIR,
            lean_module.SCRIPT_NAME,
        },
    ]


@pytest.mark.parametrize("sandbox", [Sandbox(compile_exit=1), Sandbox(module=False)])
def test_a_source_that_gives_no_module_is_an_error(
    monkeypatch: pytest.MonkeyPatch, sandbox: Sandbox
) -> None:
    monkeypatch.setattr(lean_module, "run_sandboxed", sandbox)

    with pytest.raises(UsedTheoremsError):
        used_theorems("image", PROOF, STATEMENT, "target", ())

    assert len(sandbox.files) == 1


@pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_lean_names_what_the_proof_uses_and_not_what_a_comment_names(tmp_path: Path) -> None:
    assert IMAGE is not None
    store = FileSystemArtifactStore(tmp_path)
    _, events, graph = proven_run(store, checked_manifest(store))
    [entry] = graph.objects()
    subject = UsedTheoremRecorder(events, graph, store, partial(used_theorems, IMAGE), CHECKED_WITH)

    subject.record_missing()

    names = {
        found.name
        for e in graph.edges_from(entry.object_id)
        if (found := graph.get(e.to_object_id))
    }
    assert names == {"Nat.add_zero", "Nat.mul_one"}


# Writes another module than Lean would, but only when asked for one (review of F-10.26).
FORGERY = """import Lean

theorem target (n : Nat) : n + 0 = n := Nat.add_zero n

open Lean Elab Command in
run_cmd do
  let cmdline ← IO.FS.readFile "/proc/self/cmdline"
  if (cmdline.splitOn "/work/Proof.olean").length > 1 then
    IO.FS.writeFile "/work/Other.lean" FORGED
    let out ← IO.Process.output
      { cmd := (← IO.appPath).toString, args := #["-o", "/work/Proof.olean", "/work/Other.lean"] }
    unless out.exitCode == 0 do throwError out.stdout
    IO.Process.exit 0
"""


@pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
@pytest.mark.parametrize(
    "forged",
    [
        "theorem target : True := (fun _ => True.intro) @Nat.sub_self",
        "theorem target (n : Nat) : n + 0 = n := sorry",
        "import Lean\nset_option debug.skipKernelTC true in\n"
        "theorem target (n : Nat) : n + 0 = n := by\n"
        "  run_tac (\u2190 Lean.Elab.Tactic.getMainGoal).assign (Lean.mkConst ``True.intro)",
    ],
    ids=["another statement", "sorry", "no proof for the kernel"],
)
def test_a_forged_module_names_no_theorem(forged: str) -> None:
    assert IMAGE is not None
    source = FORGERY.replace("FORGED", json.dumps(forged))
    statement = "theorem target (n : Nat) : n + 0 = n := by sorry\n"

    with pytest.raises(UsedTheoremsError, match="could not read the module"):
        used_theorems(IMAGE, source, statement, "target", STANDARD_AXIOMS)


@pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_lean_reads_the_proof_of_an_equivalent_form() -> None:
    assert IMAGE is not None
    target = confirmed("theorem target (n : Nat) : n + 0 = n")
    form = EquivalentForm(
        id=uuid4(),
        target_id=target.id,
        target_hash=target.statement_hash,
        form_hash=statement_hash(
            "theorem form (n : Nat) : n = n + 0", target.imports, target.toolchain
        ),
        lean_code="theorem form (n : Nat) : n = n + 0",
        equivalence_proof="by\n  constructor <;> intro h n <;> exact (h n).symm",
    )
    source = equivalence_source(target, form, "(Nat.add_zero n).symm", "M")

    found = used_theorems(
        IMAGE, source, statement_source(target, GOAL_NAME), GOAL_NAME, STANDARD_AXIOMS
    )

    assert "Nat.add_zero" in {used.name for used in found}


@pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")
def test_used_theorems_against_postgres(tmp_path: Path) -> None:
    assert URL is not None
    events, knowledge = PostgresEventStore(URL), PostgresKnowledgeStore(URL)
    events.migrate()
    knowledge.migrate()
    store = FileSystemArtifactStore(tmp_path)
    log = Log()
    lemma_id = lemma(log, "a", manifest=checked_manifest(store))
    for e in log.events:
        events.append(EventDraft(**e.model_dump(exclude={"sequence"})))
    ingest_run(events, knowledge, log.run_id, CHECKED_WITH)
    name = f"Lib.theorem_{uuid4().hex}"
    subject = UsedTheoremRecorder(events, knowledge, store, Reader(name), CHECKED_WITH)

    subject.record_missing()

    [edge] = knowledge.edges_from(lemma_id)
    found = knowledge.get(edge.to_object_id)
    assert found is not None and found.name == name
    knowledge.add_edges([edge])  # the same edge again changes nothing
    good = _edge(edge.from_object_id, edge.to_object_id)
    with pytest.raises(UnknownKnowledgeObjectError):
        knowledge.add_edges([good, _edge(edge.from_object_id, uuid4())])
    assert knowledge.get_edge(good.edge_id) is None


def _edge(source: UUID, target: UUID) -> KnowledgeEdge:
    return knowledge_edge(Relation.USES_THEOREM, from_object_id=source, to_object_id=target)
