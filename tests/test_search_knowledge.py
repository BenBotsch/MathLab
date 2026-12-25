"""Verified lemmas (F-10.22) and Mathlib premises (F-10.24) in the search agent of POST /runs."""

import asyncio
import os
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from mathlab.api.runs import StartRunRequest
from mathlab.knowledge.knowledge_reuse import reuse_counts
from mathlab.knowledge.premise_index import MathlibVersion, Premise, PremiseIndex
from mathlab.model_adapter import FakeModelAdapter
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.knowledge import PostgresKnowledgeStore
from mathlab.testing.knowledge import FakeSource, knowledge_object
from test_api_runs import LEAN_IMAGE, ODD_SUM, REPLIES, StoreWithRunIds, system
from test_problem_runs import APPROVAL, Api
from test_tactic_generator import OTHER_PROBLEM, stored_lemma

# Retrieval offers only lemmas relevant to the goal of g08, the sum of the first n odd numbers,
# which is stated over ``\u2115`` (escaped for the ambiguous-character lint).
NAT = "\u2115"
ODD_STEP = (
    f"theorem odd_step (m : {NAT}) : ∑ k ∈ Finset.Icc 1 (m + 1), (2 * k - 1)"
    " = ∑ k ∈ Finset.Icc 1 m, (2 * k - 1) + (2 * m + 1)"
)
SAME_AS_TARGET = (
    f"theorem odd_sum (m : {NAT}) (hm : 1 ≤ m) : ∑ k ∈ Finset.Icc 1 m, (2 * k - 1) = m ^ 2"
)
ODD_STEP_PROOF = "by rw [Finset.sum_Icc_succ_top (by omega)]; omega"
# Proves g08 by induction with the reused step; Lean checks it with the inlined lemma.
PROOF_WITH_STEP = (
    "by\n"
    "  induction n with\n"
    "  | zero => omega\n"
    "  | succ m ih =>\n"
    "    rcases Nat.eq_zero_or_pos m with h | h\n"
    "    · subst h; simp\n"
    "    · rw [odd_step, ih h]; ring"
)
# Lemmas relevant to ``own (n : Nat) : n + 0 = n`` of the imported problem.
SAME_PROBLEM_LEMMA = "theorem zero_add_right (m : Nat) : m + 0 + 0 = m"
OTHER_LEMMA = "theorem add_zero_twice (m k : Nat) : m + 0 + k = m + k"
USES_LEMMA = "by\n  induction n <;> simp_all [odd_step]"


class Recording:
    """Model that answers ``reply`` and records every prompt."""

    def __init__(self, reply: str) -> None:
        self.prompts: list[str] = []
        self._reply = reply

    def __call__(self, task: Any) -> FakeModelAdapter:
        def answer(prompt: str) -> str:
            self.prompts.append(prompt)
            return self._reply

        return FakeModelAdapter(answer)


def start(runs: Any, calls: int = 1) -> tuple[UUID, UUID]:
    async def scenario() -> tuple[UUID, UUID]:
        started = await runs.start(StartRunRequest(golden_task_id=ODD_SUM, model_calls=calls))
        await asyncio.wait_for(runs.wait(started.run_id), 600)
        return started.run_id, started.problem_id

    return asyncio.run(scenario())


def proposals(store: StoreWithRunIds, run_id: UUID) -> list[dict[str, Any]]:
    return [
        e.payload for e in store.events if e.run_id == run_id and e.type == "proof.step.proposed"
    ]


def test_a_run_reuses_and_cites_a_lemma_of_another_problem(tmp_path: Path) -> None:
    source = FakeSource()
    artifacts = FileSystemArtifactStore(tmp_path / "artifacts")
    object_id = stored_lemma(artifacts, source, ODD_STEP, OTHER_PROBLEM, uuid4())
    model = Recording(USES_LEMMA)
    store, _, runs, _, _ = system(tmp_path, model=model, knowledge=source)
    run_id, _ = start(runs)
    assert ODD_STEP in model.prompts[0]
    (proposed,) = proposals(store, run_id)
    assert proposed["tactic"].startswith("by\n  have odd_step := fun (m : " + NAT + ") =>")
    assert proposed["sources"] == [{"kind": "VERIFIER", "identifier": f"knowledge:{object_id}"}]
    # Counted from the stored events, once the step is verified.
    assert reuse_counts(e for e in store.events if e.run_id == run_id) == {object_id: 1}


def test_a_lemma_of_a_run_on_the_same_problem_is_not_offered(tmp_path: Path) -> None:
    store = StoreWithRunIds()
    source = FakeSource()
    model = Recording("by sorry")
    with Api(tmp_path, store, model=model, knowledge=source) as api:
        problem_id = api.imported()
        api.review(problem_id, APPROVAL)
        first = api.start(problem_id)["run_id"]
        api.post(f"/runs/{first}/proposals", {"proof": "by simp"}, 200)
        artifacts = FileSystemArtifactStore(tmp_path / "artifacts")
        stored_lemma(artifacts, source, SAME_PROBLEM_LEMMA, OTHER_PROBLEM, UUID(first))
        stored_lemma(artifacts, source, OTHER_LEMMA, OTHER_PROBLEM, uuid4())
        second = api.start(problem_id, proposals_only=False, model_calls=1)["run_id"]
        api.wait(second)
    assert OTHER_LEMMA in model.prompts[0]
    assert "zero_add_right" not in model.prompts[0]


def test_a_lemma_of_an_earlier_run_on_the_same_golden_task_is_not_offered(
    tmp_path: Path,
) -> None:
    # Every start of a golden task gets a new problem id; the statement hash ties them (F-10.23).
    store, _, runs, _, _ = system(tmp_path, model=lambda task: FakeModelAdapter(REPLIES[task.id]))
    first, first_problem = start(runs, calls=len(REPLIES[ODD_SUM]))
    source = FakeSource()
    artifacts = FileSystemArtifactStore(tmp_path / "artifacts")
    stored_lemma(artifacts, source, ODD_STEP, OTHER_PROBLEM, first)
    model = Recording("by sorry")
    _, _, again, _, _ = system(
        tmp_path,
        model=model,
        store=store,
        history=store.read,
        run_ids=store.run_ids,
        knowledge=source,
    )
    run_id, problem_id = start(again)
    assert problem_id != first_problem
    assert all("odd_step" not in p for p in model.prompts)
    assert all(p["sources"] == [] for p in proposals(store, run_id))


def test_a_lemma_equivalent_to_the_target_is_not_offered(tmp_path: Path) -> None:
    source = FakeSource()
    artifacts = FileSystemArtifactStore(tmp_path / "artifacts")
    stored_lemma(artifacts, source, SAME_AS_TARGET, OTHER_PROBLEM, uuid4())
    stored_lemma(artifacts, source, ODD_STEP, OTHER_PROBLEM, uuid4())
    model = Recording("by sorry")
    _, _, runs, _, _ = system(tmp_path, model=model, knowledge=source)
    start(runs)
    assert ODD_STEP in model.prompts[0]
    assert "odd_sum" not in model.prompts[0]


def test_without_knowledge_the_prompt_offers_no_lemmas(tmp_path: Path) -> None:
    model = Recording("by sorry")
    store, _, runs, _, _ = system(tmp_path, model=model)
    run_id, _ = start(runs)
    assert all("verified lemmas" not in p for p in model.prompts)
    assert all(p["sources"] == [] for p in proposals(store, run_id))


DATABASE_URL = os.environ.get("MATHLAB_TEST_DATABASE_URL")


class PostgresLibrary:
    """``FakeSource.add`` on the knowledge store of the server."""

    def __init__(self, url: str) -> None:
        self.store = PostgresKnowledgeStore(url)
        self.store.migrate()

    def add(self, name: str, statement: str, **kw: object) -> UUID:
        stored = self.store.add(knowledge_object(name=name, **kw))
        self.store.add_statement(stored.object_id, statement)
        return stored.object_id


@pytest.mark.skipif(LEAN_IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
@pytest.mark.parametrize("database", [False, True], ids=["fake", "postgres"])
def test_lean_verifies_a_run_that_reuses_a_lemma(tmp_path: Path, database: bool) -> None:
    if database and DATABASE_URL is None:
        pytest.skip("MATHLAB_TEST_DATABASE_URL not set")
    source: Any = PostgresLibrary(DATABASE_URL) if database and DATABASE_URL else FakeSource()
    artifacts = FileSystemArtifactStore(tmp_path / "artifacts")
    object_id = stored_lemma(
        artifacts, source, ODD_STEP, OTHER_PROBLEM, uuid4(), proof_code=ODD_STEP_PROOF
    )
    knowledge = source.store if database else source
    store, _, runs, _, _ = system(
        tmp_path, model=Recording(PROOF_WITH_STEP), lean_image=LEAN_IMAGE, knowledge=knowledge
    )
    run_id, _ = start(runs)
    events = [e for e in store.events if e.run_id == run_id]
    assert "proof.step.verified" in [e.type for e in events]
    assert reuse_counts(events) == {object_id: 1}


PINNED = MathlibVersion(mathlib_rev="c" * 40, toolchain="leanprover/lean4:v4.36.0")
SUM_STEP = Premise(
    name="Finset.sum_Icc_succ_top",
    module="Mathlib.Algebra.BigOperators.Intervals",
    type="a ≤ b + 1 → ∑ k ∈ Finset.Icc a (b + 1), f k = ...",
    dependencies=("Finset.sum", "Finset.Icc", "HAdd.hAdd", "LE.le"),
    version=PINNED,
)
UNRELATED = Premise(
    name="Real.sqrt_nonneg",
    module="Mathlib.Analysis.SpecialFunctions.Pow.NNRpow",
    type="0 ≤ √x",
    dependencies=("Real.sqrt", "LE.le"),
    version=PINNED,
)


def test_a_run_lists_mathlib_premises_with_their_reference(tmp_path: Path) -> None:
    index = PremiseIndex(PINNED, [SUM_STEP, UNRELATED])
    model = Recording("by rw [Finset.sum_Icc_succ_top]; omega")
    _, _, runs, _, _ = system(tmp_path, model=model, premises=lambda: index)
    start(runs)
    assert SUM_STEP.reference in model.prompts[0]
    assert SUM_STEP.reference.startswith(f"Mathlib@{'c' * 40}/Mathlib.")


def test_a_hallucinated_premise_is_named_in_the_next_prompt(tmp_path: Path) -> None:
    index = PremiseIndex(PINNED, [SUM_STEP, UNRELATED])
    model = Recording("by rw [Finset.sum_Icc_odd_square]; sorry")
    _, _, runs, _, _ = system(tmp_path, model=model, premises=lambda: index)
    start(runs, calls=2)
    assert len(model.prompts) >= 2
    assert (
        "Not a Mathlib theorem of the pinned version: Finset.sum_Icc_odd_square"
        in (model.prompts[1])
    )


def test_a_run_started_while_the_index_builds_has_no_premises(tmp_path: Path) -> None:
    model = Recording("by rw [Finset.sum_Icc_odd_square]; sorry")
    _, _, runs, _, _ = system(tmp_path, model=model, premises=lambda: None)
    start(runs, calls=2)
    assert all("Mathlib@" not in p and "Not a Mathlib theorem" not in p for p in model.prompts)
