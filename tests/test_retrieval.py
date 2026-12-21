"""Hybrid premise retrieval (F-10.06)."""

from uuid import UUID, uuid4

import pytest

from mathlab.core.contracts import EngineFailureError, EngineUnavailableError, FailureCode
from mathlab.core.status import VerificationStatus
from mathlab.knowledge.retrieval import (
    ProofState,
    RecallQuery,
    RetrievalConfig,
    RetrievalPipeline,
    Stage,
    data_version,
    premise_recall,
    query_version,
)
from mathlab.storage.knowledge import Relation, ValidityScope
from mathlab.testing.knowledge import FakeSource

NAT = "\N{DOUBLE-STRUCK CAPITAL N}"
REAL = "\N{DOUBLE-STRUCK CAPITAL R}"
ALL = "\N{FOR ALL}"


GOAL = f"{ALL} a b : {NAT}, a + b = b + a"


@pytest.fixture
def src() -> FakeSource:
    return FakeSource()


def ids(result_part: tuple[object, ...]) -> set[UUID]:
    return {c.object_id for c in result_part}  # type: ignore[attr-defined]


def test_exact_stage_finds_same_structure_and_plan_names(src: FakeSource) -> None:
    comm = src.add("Nat.add_comm", f"{ALL} x y : {NAT}, x + y = y + x")
    named = src.add("Nat.succ_le", None)
    src.add("unrelated", f"{ALL} x : {REAL}, x * 0 = 0")
    result = RetrievalPipeline(src).retrieve(ProofState(goal=GOAL, plan=("succ_le",)))
    assert ids(result.usable) == {comm, named}
    assert result.usable[0].object_id == comm  # structure match ranks first


def test_graph_stage_adds_neighbors_and_can_be_switched_off(src: FakeSource) -> None:
    comm = src.add("Nat.add_comm", f"{ALL} x y : {NAT}, x + y = y + x")
    dep = src.add("Nat.add_succ", None)
    src.link(Relation.DEPENDS_ON, comm, dep)
    state = ProofState(goal=GOAL)
    full = RetrievalPipeline(src).retrieve(state)
    assert dep in ids(full.usable)
    assert Stage.GRAPH in next(c for c in full.usable if c.object_id == dep).stages
    no_graph = RetrievalConfig(stages=frozenset({Stage.EXACT, Stage.RERANK, Stage.VALIDATE}))
    assert dep not in ids(RetrievalPipeline(src, no_graph).retrieve(state).usable)


def test_every_stage_can_be_switched_off(src: FakeSource) -> None:
    src.add("Nat.add_comm", f"{ALL} x y : {NAT}, x + y = y + x")
    for stage in Stage:
        config = RetrievalConfig(stages=frozenset(set(Stage) - {stage}))
        RetrievalPipeline(src, config).retrieve(ProofState(goal=GOAL))
    empty = RetrievalPipeline(src, RetrievalConfig(stages=frozenset()))
    assert empty.retrieve(ProofState(goal=GOAL)).usable == ()


class Nearest:
    """Semantic search with a fixed answer."""

    def __init__(self, *found: UUID, error: Exception | None = None) -> None:
        self.found = found
        self.error = error
        self.calls = 0

    def nearest(self, goal: str, limit: int) -> list[UUID]:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return list(self.found[:limit])


def test_semantic_stage_adds_candidates_and_ranks_them_by_nearness(src: FakeSource) -> None:
    near = src.add("near", None)
    far = src.add("far", None)
    state = ProofState(goal=GOAL)
    assert RetrievalPipeline(src).retrieve(state).usable == ()
    result = RetrievalPipeline(src, semantic=Nearest(near, uuid4(), far)).retrieve(state)
    assert [c.object_id for c in result.usable] == [near, far]  # the unknown object is ignored
    assert result.usable[0].stages == (Stage.SEMANTIC,)
    assert result.stages == tuple(Stage)


def test_semantic_hits_still_have_to_pass_validation(src: FakeSource) -> None:
    wrong_type = src.add("Real.f", f"{ALL} x : {REAL}, f x = 0")
    result = RetrievalPipeline(src, semantic=Nearest(wrong_type)).retrieve(ProofState(goal=GOAL))
    assert result.usable == ()
    assert ids(result.rejected) == {wrong_type}


@pytest.mark.parametrize(
    "error",
    [EngineUnavailableError("down"), EngineFailureError("broken", FailureCode.SYNTAX_ERROR)],
)
def test_without_a_reachable_model_the_other_stages_answer(
    src: FakeSource, error: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    comm = src.add("Nat.add_comm", f"{ALL} x y : {NAT}, x + y = y + x")
    dep = src.add("Nat.add_succ", None)
    src.link(Relation.DEPENDS_ON, comm, dep)
    state = ProofState(goal=GOAL)
    result = RetrievalPipeline(src, semantic=Nearest(error=error)).retrieve(state)
    assert result == RetrievalPipeline(src).retrieve(state)
    assert ids(result.usable) == {comm, dep}
    assert Stage.SEMANTIC not in result.stages
    assert "semantic retrieval stage skipped" in caplog.text


def test_switched_off_semantic_stage_does_not_ask_the_model(src: FakeSource) -> None:
    search = Nearest()
    config = RetrievalConfig(stages=frozenset(Stage) - {Stage.SEMANTIC})
    RetrievalPipeline(src, config, search).retrieve(ProofState(goal=GOAL))
    assert search.calls == 0


def test_failed_validation_is_never_usable(src: FakeSource) -> None:
    wrong_type = src.add("Real.add_comm", f"{ALL} x y : {REAL}, x + y = y + x")
    needs = src.add("needs_pos", f"{ALL} x y : {NAT}, x + y = y + x")
    assumption = src.add("pos", f"{ALL} x : {NAT}, 0 < x")
    src.link(Relation.REQUIRES_ASSUMPTION, needs, assumption)
    unverified = src.add(
        "open_lemma",
        f"{ALL} x y : {NAT}, x + y = y + x",
        verification_status=VerificationStatus.OPEN,
        proof_artifact_id=None,
    )
    result = RetrievalPipeline(src).retrieve(ProofState(goal=GOAL))
    rejected = {c.object_id: c.reason for c in result.rejected}
    assert {wrong_type, needs, unverified} <= set(rejected)
    assert not {wrong_type, needs, unverified} & ids(result.usable)
    assert "types not in goal" in rejected[wrong_type]
    assert rejected[unverified] == "quarantined"
    with_hyp = RetrievalPipeline(src).retrieve(
        ProofState(goal=GOAL, hypotheses=(f"{ALL} x : {NAT}, 0 < x",))
    )
    assert needs in ids(with_hyp.usable)
    off = RetrievalConfig(stages=frozenset({Stage.EXACT, Stage.RERANK}))
    assert wrong_type in ids(RetrievalPipeline(src, off).retrieve(ProofState(goal=GOAL)).usable)


def test_k_limits_usable(src: FakeSource) -> None:
    for i in range(5):
        src.add(f"c{i}", f"{ALL} x y : {NAT}, x + y + {i} = y + x + {i}")
    pipe = RetrievalPipeline(src, RetrievalConfig(k=2))
    assert len(pipe.retrieve(ProofState(goal=GOAL)).usable) == 2


def test_recall_reports_data_and_query_version(src: FakeSource) -> None:
    comm = src.add("Nat.add_comm", f"{ALL} x y : {NAT}, x + y = y + x")
    other = src.add("Nat.mul_zero", None)
    queries = [
        RecallQuery(state=ProofState(goal=GOAL), relevant=frozenset({comm})),
        RecallQuery(state=ProofState(goal=GOAL), relevant=frozenset({comm, other})),
    ]
    report = premise_recall(RetrievalPipeline(src), src, queries)
    assert report.recall_at_k == pytest.approx(0.75)
    assert report.queries == 2 and report.k == 10
    assert report.data_version == data_version(src)
    assert report.query_version == query_version(queries)
    assert Stage.SEMANTIC not in report.stages
    before = report.data_version
    src.add("new", None)
    assert data_version(src) != before
    assert query_version(queries[:1]) != report.query_version
    with pytest.raises(ValueError):
        premise_recall(RetrievalPipeline(src), src, [])


COMM = f"{ALL} x y : {NAT}, x + y = y + x"
COPIES = (
    COMM,
    f"{ALL} a b : {NAT}, a + b = b + a",
    f"{ALL} (m : {NAT}) (n : {NAT}), m + n = n + m",
)


def test_equal_statements_take_one_place(src: FakeSource) -> None:
    copies = [src.add("comm", statement) for statement in COPIES]
    other = src.add("succ_le", None)
    state = ProofState(goal=GOAL, plan=("succ_le",))
    result = RetrievalPipeline(src, RetrievalConfig(k=2)).retrieve(state)
    holder = min(copies, key=str)
    assert [c.object_id for c in result.usable] == [holder, other]
    assert result.usable[0].duplicates == tuple(sorted(set(copies) - {holder}, key=str))
    assert result.usable[1].duplicates == ()
    assert result.rejected == ()
    # Folding removes nothing from the graph.
    assert ids(tuple(src.objects())) == {*copies, other}


def test_the_offered_entry_does_not_depend_on_the_storage_order(src: FakeSource) -> None:
    for statement in COPIES:
        src.add("comm", statement)
    pipeline = RetrievalPipeline(src)
    first = pipeline.retrieve(ProofState(goal=GOAL))
    src.objs = dict(reversed(src.objs.items()))
    assert pipeline.retrieve(ProofState(goal=GOAL)) == first


def test_another_domain_or_operand_order_keeps_its_own_place(src: FakeSource) -> None:
    everywhere = src.add("comm", COMM)
    restricted = src.add("comm_pos", COMM)
    src.domains[restricted] = ValidityScope(scope=("x > 0",))
    also_restricted = src.add("comm_pos_again", COMM)
    src.domains[also_restricted] = ValidityScope(scope=("x > 0",))
    # Same structure fingerprint as each other, but different premises.
    assoc = src.add("add_assoc", f"{ALL} a b c : {NAT}, a + b + c = a + (b + c)")
    left_comm = src.add("add_left_comm", f"{ALL} a b c : {NAT}, a + (b + c) = b + (a + c)")
    result = RetrievalPipeline(src).retrieve(ProofState(goal=GOAL))
    duplicates = {c.object_id: c.duplicates for c in result.usable}
    assert duplicates == {
        everywhere: (),
        restricted: (also_restricted,),
        assoc: (),
        left_comm: (),
    }


def test_rejected_copy_is_no_duplicate(src: FakeSource) -> None:
    open_copy = src.add(
        "a_open", COMM, verification_status=VerificationStatus.OPEN, proof_artifact_id=None
    )
    verified = src.add("b_verified", COMM)
    result = RetrievalPipeline(src).retrieve(ProofState(goal=GOAL))
    assert [(c.object_id, c.duplicates) for c in result.usable] == [(verified, ())]
    assert ids(result.rejected) == {open_copy}


def test_recall_counts_a_premise_whose_place_is_held_by_a_copy(src: FakeSource) -> None:
    first = src.add("comm_a", COMM)
    second = src.add("comm_b", COMM)
    queries = [RecallQuery(state=ProofState(goal=GOAL), relevant=frozenset({second}))]
    pipeline = RetrievalPipeline(src, RetrievalConfig(k=1))
    assert [c.object_id for c in pipeline.retrieve(queries[0].state).usable] == [first]
    assert premise_recall(pipeline, src, queries).recall_at_k == 1.0


TOO_DEEP = "a" + " + a" * 500


def test_a_stored_statement_nested_too_deeply_is_rejected(src: FakeSource) -> None:
    comm = src.add("Nat.add_comm", f"{ALL} x y : {NAT}, x + y = y + x")
    deep = src.add("deep", TOO_DEEP)
    needing = src.add("needing", f"{ALL} x y : {NAT}, x + y = y + x + 0")
    src.link(Relation.REQUIRES_ASSUMPTION, needing, deep)

    result = RetrievalPipeline(src).retrieve(ProofState(goal=GOAL, plan=("deep",)))

    reasons = {c.object_id: c.reason for c in result.rejected}
    assert ids(result.usable) == {comm}
    assert reasons[deep] == "statement outside the parsable subset"
    assert "not among hypotheses" in reasons[needing]


def test_a_goal_nested_too_deeply_is_unreadable(src: FakeSource) -> None:
    with pytest.raises(ValueError, match="nested too deeply"):
        RetrievalPipeline(src).retrieve(ProofState(goal=TOO_DEEP))
