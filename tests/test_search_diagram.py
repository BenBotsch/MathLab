"""The proof search publishes the state of its derivation as a diagram (F-21.20)."""

import asyncio
from pathlib import Path
from typing import Any

from mathlab.api.runs import StartRunRequest
from mathlab.core.contracts import RequestContext, VerifyRequest
from mathlab.core.event_types import VisualizationPublished
from mathlab.core.levels import EpistemicLevel
from mathlab.search.parallel_candidates import ParallelConfig
from test_api_runs import LEMMA_REPLY, ODD_SUM, REPLIES, StoreWithRunIds, system
from test_golden_suite import SorryRejecting
from test_search_parallel import PerCall

GOOD = REPLIES[ODD_SUM][-1]
BAD = "by sorry"
SLOW = "by decide"


def run(tmp_path: Path, model: PerCall, **options: Any) -> StoreWithRunIds:
    async def scenario() -> StoreWithRunIds:
        store, _, runs, _, _ = system(tmp_path, model=lambda task: model, **options)
        run_id = (await runs.start(StartRunRequest(golden_task_id=ODD_SUM, model_calls=3))).run_id
        await asyncio.wait_for(runs.wait(run_id), 2)
        return store

    return asyncio.run(scenario())


def diagrams(store: StoreWithRunIds) -> list[VisualizationPublished]:
    return [
        VisualizationPublished.model_validate(e.payload, strict=False)
        for e in store.events
        if e.type == "visualization.published"
    ]


def states(diagram: VisualizationPublished) -> list[tuple[str, str | None]]:
    assert all(edge.target == "goal" for edge in diagram.edges)
    return [(edge.source, edge.label) for edge in diagram.edges]


def test_each_intermediate_state_of_the_search_is_published(tmp_path: Path) -> None:
    store = run(tmp_path, PerCall(lambda n: BAD if n == 1 else GOOD, lambda n: None))

    published = diagrams(store)
    assert [states(d) for d in published] == [
        [("proposal-1", "in check")],
        [("proposal-1", "rejected")],
        [("proposal-1", "rejected"), ("proposal-2", "in check")],
        [("proposal-1", "rejected"), ("proposal-2", "accepted")],
    ]
    assert {d.kind for d in published} == {"diagram"}
    # The search never claims verification, not even for the accepted proposal.
    assert {d.epistemic_level for d in published} == {EpistemicLevel.UNRESOLVED}
    assert len({d.visualization_id for d in published}) == 1
    [goal] = [e.proof_node_id for e in store.events if e.type == "proof.goal.created"]
    assert {e.proof_node_id for e in store.events if e.type == "visualization.published"} == {goal}


def test_an_auxiliary_lemma_stands_on_its_own(tmp_path: Path) -> None:
    store = run(tmp_path, PerCall(lambda n: LEMMA_REPLY, lambda n: None))

    last = diagrams(store)[-1]
    assert [node.label for node in last.nodes] == ["Goal", "Proposal 1", "Lemma two_pos"]
    assert states(last) == [("proposal-1", "accepted")]


class HangingChecker(SorryRejecting):
    """Never answers for ``SLOW``."""

    async def verify(self, request: VerifyRequest, ctx: RequestContext) -> Any:
        if request.proof_code == SLOW:
            await asyncio.Event().wait()
        return await super().verify(request, ctx)


def test_candidates_cancelled_by_the_winner_are_not_checked(tmp_path: Path) -> None:
    store = run(
        tmp_path,
        PerCall(lambda n: GOOD if n == 3 else SLOW, lambda n: None),
        checker=HangingChecker(),
        parallel=ParallelConfig(width=3),
    )

    assert states(diagrams(store)[-1]) == [
        ("proposal-1", "not checked"),
        ("proposal-2", "not checked"),
        ("proposal-3", "accepted"),
    ]
