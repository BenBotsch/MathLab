"""Parallel candidates, stop rule and beam (F-08.08)."""

import asyncio
from collections.abc import Collection
from uuid import UUID

import pytest

from mathlab.core.event_types import BudgetUpdated
from mathlab.search.parallel_candidates import (
    CandidateResult,
    ParallelConfig,
    Produce,
    RoundResult,
    diversity,
    run_round,
)
from mathlab.search_budget import SearchBudgetController, SearchLimits, Usage

BRANCH = UUID(int=1)


def controller(max_iterations: int = 100) -> tuple[SearchBudgetController, list[BudgetUpdated]]:
    events: list[BudgetUpdated] = []

    def emit(payload: object) -> None:
        if isinstance(payload, BudgetUpdated):
            events.append(payload)

    return SearchBudgetController(SearchLimits(max_iterations=max_iterations), emit), events


class Scripted:
    """Candidates that finish after ``delays[i]`` ticks; ``accept`` marks accepted indices."""

    def __init__(
        self,
        delays: list[float],
        accept: Collection[int] = (),
        proofs: list[str] | None = None,
    ) -> None:
        self.delays = delays
        self.accept = accept
        self.proofs = proofs or [f"proof {i}" for i in range(len(delays))]
        self.started: list[int] = []
        self.cancelled: list[int] = []

    async def __call__(self, index: int) -> CandidateResult:
        self.started.append(index)
        try:
            await asyncio.sleep(self.delays[index] * 0.01)
        except asyncio.CancelledError:
            self.cancelled.append(index)
            raise
        ok = index in self.accept
        return CandidateResult(
            index=index,
            proof=self.proofs[index],
            accepted=ok,
            feedback=None if ok else f"error {index}",
            score=float(len(self.delays) - index),
            usage=Usage(model_calls=1, tokens=10),
        )


def run(produce: Produce, config: ParallelConfig, budget: SearchBudgetController) -> RoundResult:
    return asyncio.run(run_round(produce, config, budget, BRANCH))


def test_candidates_run_in_parallel_up_to_the_width() -> None:
    produce = Scripted([5, 5, 5, 5, 5, 5])
    budget, _ = controller()

    async def scenario() -> float:
        loop = asyncio.get_running_loop()
        start = loop.time()
        await run_round(produce, ParallelConfig(width=4), budget, BRANCH)
        return loop.time() - start

    elapsed = asyncio.run(scenario())
    assert sorted(produce.started) == [0, 1, 2, 3]
    # Four candidates of 50 ms each take far less than 200 ms together.
    assert elapsed < 0.15


def test_stop_rule_cancels_the_rest_once_one_is_accepted() -> None:
    produce = Scripted([1, 30, 30, 30], accept={0})
    budget, _ = controller()
    result = run(produce, ParallelConfig(width=4), budget)
    assert result.winner is not None and result.winner.index == 0
    assert result.cancelled == 3 and sorted(produce.cancelled) == [1, 2, 3]
    assert [r.index for r in result.results] == [0]
    assert result.beam == ()


def test_without_acceptance_every_candidate_completes_and_the_beam_keeps_the_best() -> None:
    produce = Scripted([3, 1, 2, 4])
    budget, _ = controller()
    result = run(produce, ParallelConfig(width=4, beam_width=2), budget)
    assert result.winner is None and result.cancelled == 0
    assert [r.index for r in result.results] == [0, 1, 2, 3]
    # Lower score is better: score = 4 - index.
    assert [r.index for r in result.beam] == [3, 2]


def test_every_launched_candidate_is_charged_to_the_branch() -> None:
    produce = Scripted([1, 30, 30], accept={0})
    budget, events = controller()
    run(produce, ParallelConfig(width=3), budget)
    used = budget.usage(BRANCH)
    # One completed candidate with its model call, two cancelled ones with one iteration each.
    assert used.iterations == 3 and used.model_calls == 1 and used.tokens == 10
    assert len(events) == 3 and all(e.branch_id == BRANCH for e in events)


def test_parallelism_is_capped_by_the_remaining_budget() -> None:
    budget, _ = controller(max_iterations=5)
    budget.charge(BRANCH, Usage(iterations=3))
    produce = Scripted([1] * 8)
    result = run(produce, ParallelConfig(width=8), budget)
    assert result.launched == 2 and sorted(produce.started) == [0, 1]
    assert budget.exhausted() == "iterations"
    again = Scripted([1] * 8)
    assert run(again, ParallelConfig(width=8), budget).launched == 0 and again.started == []


def test_width_one_is_the_sequential_search() -> None:
    produce = Scripted([1, 1])
    budget, _ = controller()
    result = run(produce, ParallelConfig(), budget)
    assert result.launched == 1 and produce.started == [0]


def test_diversity_counts_distinct_normalized_proofs() -> None:
    produce = Scripted([1, 1, 1, 1], proofs=["by simp", "by  simp", "by omega", "by\nsimp"])
    budget, _ = controller()
    result = run(produce, ParallelConfig(width=4), budget)
    assert result.diversity == pytest.approx(2 / 4)
    assert diversity(()) == 0.0


def test_a_wrong_index_is_rejected() -> None:
    async def wrong(index: int) -> CandidateResult:
        return CandidateResult(index=index + 1, proof="p", accepted=False)

    budget, _ = controller()
    with pytest.raises(ValueError, match="returned index"):
        run(wrong, ParallelConfig(width=2), budget)


def test_a_failing_candidate_cancels_the_others() -> None:
    produce = Scripted([1, 30])

    async def failing(index: int) -> CandidateResult:
        if index == 0:
            await asyncio.sleep(0.01)
            raise RuntimeError("model down")
        return await produce(index)

    budget, _ = controller()
    with pytest.raises(RuntimeError, match="model down"):
        run(failing, ParallelConfig(width=2), budget)
    assert produce.cancelled == [1]
