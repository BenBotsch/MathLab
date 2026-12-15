"""Hybrid premise retrieval (F-10.06)."""

from uuid import UUID, uuid4

import pytest

from mathlab.core.contracts import EngineFailureError, EngineUnavailableError, FailureCode
from mathlab.core.status import VerificationStatus
from mathlab.retrieval import (
    ProofState,
    RecallQuery,
    RetrievalConfig,
    RetrievalPipeline,
    Stage,
    data_version,
    premise_recall,
    query_version,
)
from mathlab.storage.knowledge import Relation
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
        src.add(f"c{i}", f"{ALL} x y : {NAT}, x + y = y + x")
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
