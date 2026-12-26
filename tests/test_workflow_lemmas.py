# ruff: noqa: RUF001  (Lean notation in statements)
"""General lemmas out of an ended run, each one checked on its own (F-25.08).

The end-to-end test with Lean runs only when ``MATHLAB_TEST_LEAN_IMAGE`` names the image. The
others replace the extraction with a recorded answer and the checker with a fake.
"""

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from mathlab.core.event import EventEnvelope
from mathlab.core.status import VerificationStatus
from mathlab.core.target import statement_hash
from mathlab.core.workflow import Workflow
from mathlab.engines.lean_check import TOOLCHAIN
from mathlab.engines.verification_archive import archive_check
from mathlab.engines.verification_cache import Dependencies, VerificationCache
from mathlab.knowledge.knowledge_ingest import theorem_entry_id
from mathlab.model_adapter import FakeModelAdapter
from mathlab.orchestrator import AgentStoppedError
from mathlab.post_run import post_process_on_end
from mathlab.proof_report import ReportWriter
from mathlab.proofs.lemma_extraction import LemmaRunner
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.knowledge import (
    KnowledgeObject,
    ObjectClass,
    Relation,
    ValidityScope,
    index_statement,
)
from mathlab.testing.events import Log
from mathlab.workflow_binding import Binding, UnboundStepError, require_bound
from mathlab.workflow_lemmas import MAX_LEMMAS, MAX_PROOFS, FoundLemmas, LemmaExtractor
from mathlab.workflow_post_processing import PostProcessor
from mathlab.workflows import standard_workflows
from test_api_runs import (
    LEAN_IMAGE,
    VERSIONS,
    CountingSorryRejecting,
    MemoryKnowledge,
    StoreWithRunIds,
)
from test_lemma_extraction import lemma, record
from test_tactic_generator import NOW
from test_verification_archive import outcome
from test_workflow_post_processing import Setup, of_type, results, step_results

TWO = record(
    lemma("h1", "(a : Nat)", "a = a", "by rfl"),
    lemma("h2", "(a : Nat)", "a ≤ a", "by simp"),
    {"name": "h3", "start": 0, "reason": "NOT_GENERAL"},
)
REAL_PROOF = """\
by
  have square : ∀ k : ℕ, (k + 1) ^ 2 = k ^ 2 + (2 * k + 1) := by
    intro k
    ring
  induction n with
  | zero => omega
  | succ m ih =>
    rcases Nat.eq_zero_or_pos m with rfl | hm
    · simp
    · have odd : 2 * (m + 1) - 1 = 2 * m + 1 := by omega
      rw [Finset.sum_Icc_succ_top (by omega), ih hm, odd, square]"""


class Graph(MemoryKnowledge):
    """Knowledge store in memory with the search of ``PostgresKnowledgeStore``."""

    def __init__(self) -> None:
        super().__init__()
        self.statements: dict[UUID, str] = {}

    def search(
        self,
        *,
        name: str | None = None,
        statement: str | None = None,
        validity: ValidityScope | None = None,
        object_class: ObjectClass | None = None,
    ) -> list[KnowledgeObject]:
        structure = None if statement is None else index_statement(statement).structure
        return [
            o
            for o in self.objects()
            if (name is None or o.name == name)
            and (object_class is None or o.object_class is object_class)
            and (structure is None or self._structure(o.object_id) == structure)
        ]

    def _structure(self, object_id: UUID) -> str | None:
        text = self.statements.get(object_id)
        return None if text is None else index_statement(text).structure


def lemma_setup(
    path: Path, runner: LemmaRunner | None, graph: Graph | None = None, **options: Any
) -> tuple[Setup, Graph]:
    """A server in memory that extracts lemmas and ingests every ended run."""
    graph = graph or Graph()
    store = StoreWithRunIds()
    extra = {} if runner is None else {"runner": runner}
    extractor = LemmaExtractor(FileSystemArtifactStore(path / "artifacts"), graph, **extra)
    setup = Setup(
        path,
        knowledge=graph,
        store=store,
        lemmas=extractor,
        on_run_end=post_process_on_end(store, graph, VERSIONS),
        **options,
    )
    return setup, graph


def extract(setup: Setup, client: Any, source: UUID) -> list[EventEnvelope]:
    return setup.post_process(client, source, workflow="lemma_extraction")


def outcome_of(events: list[EventEnvelope]) -> Any:
    [finished] = of_type(events, "workflow.run.finished")
    return finished.payload["outcome"]


def test_each_extracted_lemma_gets_a_verification_result_of_its_own(tmp_path: Path) -> None:
    setup, graph = lemma_setup(tmp_path, lambda *_: TWO)
    with setup.client() as client:
        source = setup.source(client)
        before = setup.store.read(source)
        events = extract(setup, client, source)

    assert outcome_of(events) == "COMPLETED"
    assert step_results(events) == dict.fromkeys(
        ("knowledge", "lemmas", "check_lemmas"), "SUCCEEDED"
    )
    found = results(events)["lemmas"]
    assert found.proofs == 1 and [p.reason for p in found.passed_over] == ["NOT_GENERAL"]
    assert len(found.lemmas) == 2
    [proof] = of_type(before, "proof.step.verified")
    origin = proof.payload["verification_result_id"]
    assert {str(m.origin_verification_result_id) for m in found.lemmas} == {origin}

    checked = {e.payload["lemma_id"]: e for e in of_type(events, "lemma.verified")}
    assert set(checked) == {str(m.lemma_id) for m in found.lemmas}
    evidence = {e.payload["verification_result_id"] for e in checked.values()}
    archives = {e.payload["artifact"] for e in checked.values()}
    assert len(evidence) == len(archives) == 2 and origin not in evidence and None not in archives

    theorem = graph.get(theorem_entry_id(source))
    assert theorem is not None
    for derived in found.lemmas:
        entry = graph.get(derived.lemma_id)
        assert entry is not None and entry.object_class is ObjectClass.LEMMA
        assert entry.verification_status is VerificationStatus.VERIFIED
        assert entry.source_id == events[0].run_id
        event = checked[str(derived.lemma_id)]
        assert entry.content["verification_result_id"] == event.payload["verification_result_id"]
        assert entry.proof_artifact_id == event.payload["artifact"]
        assert entry.content["derived_from"] == {
            "source_run_id": str(source),
            "verification_result_id": origin,
            "entry_id": str(theorem.object_id),
            "statement_hash": derived.statement_hash,
        }
        [edge] = graph.edges_from(derived.lemma_id)
        assert (edge.relation, edge.to_object_id) == (Relation.DERIVED_FROM, theorem.object_id)
        assert edge.verification_status is VerificationStatus.OPEN
    # A blind run on the same task tells by these fields that the lemmas come from its solution.
    for field in ("problem_id", "statement_hash"):
        assert events[0].payload[field] == before[0].payload[field]
    # The run proves nothing about the target of its source.
    assert not of_type(events, "proof.step.verified") and not of_type(events, "proof.completed")
    assert setup.store.read(source)[: len(before)] == before


def test_a_rejected_lemma_does_not_reach_the_graph(tmp_path: Path) -> None:
    answer = record(
        lemma("good", "(a : Nat)", "a = a", "by rfl"),
        lemma("bad", "(a : Nat)", "a < a", "by sorry"),
    )
    setup, graph = lemma_setup(tmp_path, lambda *_: answer)
    with setup.client() as client:
        events = extract(setup, client, setup.source(client))
    assert step_results(events)["check_lemmas"] == "PARTIAL"
    assert outcome_of(events) == "COMPLETED"
    good, bad = results(events)["lemmas"].lemmas
    assert [e.payload["lemma_id"] for e in of_type(events, "lemma.verified")] == [
        str(good.lemma_id)
    ]
    assert graph.get(good.lemma_id) is not None and graph.get(bad.lemma_id) is None


def test_a_run_whose_lemmas_are_all_rejected_ends_open(tmp_path: Path) -> None:
    answer = record(lemma("bad", "(a : Nat)", "a < a", "by sorry"))
    setup, graph = lemma_setup(tmp_path, lambda *_: answer)
    with setup.client() as client:
        source = setup.source(client)
        entries = len(graph.objects())
        events = extract(setup, client, source)
    assert step_results(events)["check_lemmas"] == "FAILED"
    [finished] = of_type(events, "workflow.run.finished")
    assert finished.payload["step"] == "open"
    assert len(graph.objects()) == entries == 1


def test_repeating_it_finds_the_lemmas_known(tmp_path: Path) -> None:
    setup, graph = lemma_setup(tmp_path, lambda *_: TWO)
    with setup.client() as client:
        source = setup.source(client)
        extract(setup, client, source)
        entries = graph.objects()
        again = extract(setup, client, source)
    found = results(again)["lemmas"]
    assert not found.lemmas and [p.reason for p in found.passed_over].count("KNOWN") == 2
    assert step_results(again)["check_lemmas"] == "SUCCEEDED"
    assert graph.objects() == entries


def test_the_check_of_a_lemma_never_comes_from_the_cache(tmp_path: Path) -> None:
    checker = CountingSorryRejecting()
    deps = Dependencies(toolchain=TOOLCHAIN, packages={"mathlib": "a" * 40})
    cache = (VerificationCache(tmp_path / "cache"), deps)
    setup, graph = lemma_setup(tmp_path, lambda *_: TWO, checker=checker, cache=cache)
    evidence: set[Any] = set()
    with setup.client() as client:
        source = setup.source(client)
        calls = checker.calls
        for _ in range(2):
            events = extract(setup, client, source)
            evidence |= {
                e.payload["verification_result_id"] for e in of_type(events, "lemma.verified")
            }
            graph._objects.clear()  # the second run does not know the lemmas
    assert checker.calls == calls + 4 and len(evidence) == 4


def test_a_failed_extraction_is_recorded_and_ends_open(tmp_path: Path) -> None:
    def broken(*_: Any) -> str:
        raise RuntimeError("no docker")

    setup, _ = lemma_setup(tmp_path, broken)
    with setup.client() as client:
        events = extract(setup, client, setup.source(client))
    assert step_results(events) == {"knowledge": "SUCCEEDED", "lemmas": "FAILED"}
    assert [u.reason for u in results(events)["lemmas"].unread] == ["EXTRACTION_FAILED"]
    [finished] = of_type(events, "workflow.run.finished")
    assert finished.payload["step"] == "open"


def test_other_reports_pass_and_a_stop_holds_between_two_proofs(tmp_path: Path) -> None:
    """The extraction shares one thread with the reports, and each proof costs a Lean run."""
    source = Source(tmp_path)
    for _ in range(3):
        source.lemma(source.archived())
    order: list[str] = []
    writer = ReportWriter(lambda _: None)

    def runner(*_: Any) -> str:
        order.append("proof")
        if len(order) == 1:
            writer.run(lambda: order.append("report"))
        return record()

    class Events:
        def read(self, _: UUID) -> list[EventEnvelope]:
            return source.log.events

    async def checkpoint() -> None:
        if order.count("proof") == 2:
            raise AgentStoppedError("stopped")

    extractor = LemmaExtractor(source.artifacts, Graph(), runner=runner)
    unused: Any = None
    processor = PostProcessor(Events(), unused, VERSIONS, writer, unused, lemmas=extractor)  # type: ignore[arg-type]
    with pytest.raises(AgentStoppedError):
        asyncio.run(processor.extract(uuid4(), checkpoint))
    writer.join()
    assert order == ["proof", "report", "proof"]


def test_a_run_without_a_verified_proof_gives_nothing(tmp_path: Path) -> None:
    setup, _ = lemma_setup(
        tmp_path,
        lambda *_: pytest.fail("there is no proof to read"),
        model=lambda task: FakeModelAdapter(["by\n  sorry"]),
    )
    with setup.client() as client:
        events = extract(setup, client, setup.source(client))
    found = results(events)["lemmas"]
    assert (found.proofs, found.lemmas, found.unread) == (0, [], [])
    assert outcome_of(events) == "COMPLETED"


def test_a_server_without_extraction_says_so(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    with setup.client() as client:
        source = setup.source(client)
        before = setup.store.run_ids()
        refused = setup.start(client, source, workflow="lemma_extraction")
    assert refused.status_code == 503 and "lemma extraction" in refused.text
    assert setup.store.run_ids() == before


# Reading the proofs of a run


class Source:
    """The log of a run with archived proofs."""

    def __init__(self, path: Path) -> None:
        self.artifacts = FileSystemArtifactStore(path)
        self.log = Log()

    def archived(self) -> dict[str, str]:
        result = archive_check(self.artifacts, outcome(), id=uuid4(), created_at=NOW)
        assert result.archive_artifact is not None
        return {"verification_result_id": str(result.id), "artifact": result.archive_artifact}

    def lemma(self, payload: dict[str, str]) -> UUID:
        lemma_id = uuid4()
        event = {"lemma_id": str(lemma_id)} | payload
        self.log.add("lemma.verified", event, agent_id="verifier")
        return lemma_id

    def extract(self, answer: Callable[[int], str], graph: Graph | None = None) -> FoundLemmas:
        calls = iter(range(1000))
        extractor = LemmaExtractor(
            self.artifacts, graph or Graph(), runner=lambda *_: answer(next(calls))
        )
        *_, found = extractor.extract(self.log.events)
        assert found is not None
        return found


def test_the_verified_lemmas_of_a_run_are_read_too(tmp_path: Path) -> None:
    source = Source(tmp_path)
    first, second = source.lemma(source.archived()), source.lemma(source.archived())
    found = source.extract(lambda n: record(lemma(f"h{n}", "(a : Nat)", f"a = a + {n}")))
    assert found.result.proofs == 2
    assert [m.origin_entry_id for m in found.result.lemmas] == [first, second]
    assert [(w.lemma_id, w.lean_statement) for w in found.work] == [
        (m.lemma_id, m.lean_code) for m in found.result.lemmas
    ]


def test_the_same_statement_of_two_proofs_is_taken_once(tmp_path: Path) -> None:
    source = Source(tmp_path)
    source.lemma(source.archived())
    source.lemma(source.archived())
    found = source.extract(lambda _: record(lemma("h", "(a : Nat)", "a = a")))
    assert len(found.work) == 1
    assert [p.reason for p in found.result.passed_over] == ["KNOWN"]


def test_unreadable_proofs_are_named_and_the_others_count(tmp_path: Path) -> None:
    source = Source(tmp_path)
    source.lemma({"verification_result_id": str(uuid4())})
    source.lemma({"verification_result_id": str(uuid4()), "artifact": "sha256:" + "a" * 64})
    foreign = source.archived() | {"verification_result_id": str(uuid4())}
    source.lemma(foreign)  # the archive of another check
    source.lemma(source.archived())
    found = source.extract(lambda _: record(lemma("h", "(a : Nat)", "a = a")))
    assert [u.reason for u in found.result.unread] == [
        "NO_ARCHIVE",
        "ARCHIVE_UNREADABLE",
        "ARCHIVE_UNREADABLE",
    ]
    assert found.result.proofs == 4 and len(found.work) == 1


def test_the_number_of_proofs_and_lemmas_is_limited(tmp_path: Path) -> None:
    source = Source(tmp_path)
    for _ in range(MAX_PROOFS + 1):
        source.lemma(source.archived())
    nothing = source.extract(lambda _: record())
    assert [u.reason for u in nothing.result.unread] == ["LIMIT"]

    many = [lemma(f"h{n}", "(a : Nat)", f"a = a + {n}") for n in range(MAX_LEMMAS + 2)]
    full = source.extract(lambda _: record(*many, omitted=1))
    assert len(full.work) == MAX_LEMMAS and full.result.omitted == 3
    assert len(full.result.unread) == MAX_PROOFS


@pytest.mark.parametrize("known", [True, False])
def test_a_verified_entry_with_the_statement_makes_a_candidate_known(
    tmp_path: Path, known: bool
) -> None:
    """Another name is no obstacle, but an unverified entry is no reason to pass one over."""
    source = Source(tmp_path)
    archive = source.archived()
    source.lemma(archive)
    status = VerificationStatus.VERIFIED if known else VerificationStatus.OPEN
    graph = Graph()
    entry = KnowledgeObject(
        object_id=uuid4(),
        object_class=ObjectClass.LEMMA,
        name="other",
        content={},
        source_id=uuid4(),
        proof_artifact_id=archive["artifact"],
        verification_status=status,
        created_at=NOW,
    )
    graph.add(entry)
    graph.statements[entry.object_id] = "∀ (b : Nat), b = b"
    found = source.extract(lambda _: record(lemma("h", "(a : Nat)", "a = a")), graph)
    assert len(found.work) == (0 if known else 1)


def test_the_hash_is_the_one_the_check_is_bound_to(tmp_path: Path) -> None:
    source = Source(tmp_path)
    source.lemma(source.archived())
    found = source.extract(lambda _: record(lemma("h", "(a : Nat)", "a = a")))
    [derived], [work] = found.result.lemmas, found.work
    assert derived.statement_hash == statement_hash(work.lean_statement, work.imports, TOOLCHAIN)


# The workflow and its binding


def changed(edit: Callable[[dict[str, Any]], None]) -> Workflow:
    data = standard_workflows()["lemma_extraction"].model_dump(mode="json")
    edit({s["id"]: s for s in data["steps"]})
    return Workflow.model_validate(data)


def test_the_standard_workflow_is_bound() -> None:
    assert require_bound(standard_workflows()["lemma_extraction"]) is Binding.POST_PROCESSING


@pytest.mark.parametrize(
    ("step", "values", "message"),
    [
        ("lemmas", {"role": "CRITIC"}, "needs the role"),
        ("lemmas", {"max_visits": 2}, "max_visits 1"),
        ("check_lemmas", {"subject": "TARGET"}, "cannot be executed yet"),
        ("check_lemmas", {"checks": ["FORBIDDEN_CONSTRUCTS"]}, "cannot be executed yet"),
    ],
)
def test_changed_steps_are_refused(step: str, values: dict[str, Any], message: str) -> None:
    workflow = changed(lambda steps: steps[step].update(values))
    with pytest.raises(UnboundStepError, match=message):
        require_bound(workflow)


def test_lemmas_without_a_check_are_refused() -> None:
    data = standard_workflows()["lemma_extraction"].model_dump(mode="json")
    data["steps"] = [s for s in data["steps"] if s["id"] != "check_lemmas"]
    data["transitions"] = [
        {"source": "knowledge", "target": "lemmas"},
        {"source": "lemmas", "target": "done", "when": "SUCCEEDED"},
        {"source": "lemmas", "target": "open"},
    ]
    with pytest.raises(UnboundStepError, match="needs a check of its lemmas"):
        require_bound(Workflow.model_validate(data))


@pytest.mark.skipif(LEAN_IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_lean_extracts_and_checks_the_lemmas_of_a_real_proof(tmp_path: Path) -> None:
    setup, graph = lemma_setup(
        tmp_path,
        None,
        lean_image=LEAN_IMAGE,
        model=lambda task: FakeModelAdapter([REAL_PROOF]),
    )
    with setup.client() as client:
        events = extract(setup, client, setup.source(client))
    found = results(events)["lemmas"]
    assert found.lemmas and not found.unread
    assert step_results(events)["check_lemmas"] == "SUCCEEDED"
    checked = [e.payload for e in of_type(events, "lemma.verified")]
    assert len({p["verification_result_id"] for p in checked}) == len(found.lemmas)
    assert all(graph.get(m.lemma_id) is not None for m in found.lemmas)
