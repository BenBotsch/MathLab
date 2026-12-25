"""Parallel candidates with a stop rule and a beam of rejections (ARCH §8.1, §8.2; F-08.08).

A round asks for up to ``width`` candidates for one goal at once. Each candidate is produced and
checked by the caller's ``Produce`` function, typically a model call followed by the checker.
The round stops as soon as one candidate is accepted by the checker (the stop rule of ARCH
§8.2): the candidates still running are cancelled and their results discarded. Acceptance here
is the checker's answer only; ``VERIFIED`` stays with the Verification Agent.

Budget: a round never launches more candidates than iterations are left in the budget of the
``SearchBudgetController`` (F-08.04). Every launched candidate is charged to the branch as one
iteration, plus the usage it reports; a cancelled candidate is charged one iteration, because
its work was started. With no budget left the round launches nothing. A result marked
``charged`` was charged before, in a round a pause interrupted, and is not charged again.

Beam search: if no candidate is accepted, the round keeps the ``beam_width`` best rejected
candidates by ``score`` (lower is better, ties by index). They are the states the next round
builds on, e.g. as feedback in the next prompts. Beam search risks little methodical diversity
(ARCH §8.1), so each round measures ``diversity``: the share of distinct proofs among the
completed candidates, after whitespace normalization.

Results are ordered by candidate index, not by completion time, so a round with a deterministic
``Produce`` gives the same result regardless of scheduling, except which candidates the stop
rule cancels.
"""

import asyncio
from collections.abc import Awaitable, Callable
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mathlab.search_budget import SearchBudgetController, Usage


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ParallelConfig(_Frozen):
    """Parallelism of a search; ``width = 1`` is the sequential search."""

    width: int = Field(default=1, ge=1)
    """Candidates produced and checked at the same time."""
    beam_width: int = Field(default=1, ge=1)
    """Rejected candidates kept for the next round."""


class CandidateResult(_Frozen):
    """One produced and checked candidate."""

    index: int = Field(ge=0)
    proof: str
    accepted: bool
    """The checker accepted the proof; not a verification status."""
    feedback: str | None = None
    score: float = 0.0
    """Estimated distance to a proof; lower is better. Orders the beam."""
    usage: Usage = Field(default_factory=Usage)
    """Model calls and tokens of this candidate; the round adds one iteration."""
    charged: bool = False
    """Already charged in an earlier round that a pause interrupted; not charged again."""


Produce = Callable[[int], Awaitable[CandidateResult]]
"""Produce and check candidate ``index``."""


class RoundResult(_Frozen):
    launched: int = Field(ge=0)
    results: tuple[CandidateResult, ...]
    """Completed candidates, by index."""
    winner: CandidateResult | None
    cancelled: int = Field(ge=0)
    """Candidates stopped because another was accepted."""
    beam: tuple[CandidateResult, ...]
    """Best rejected candidates; empty when a candidate was accepted."""
    diversity: float = Field(ge=0, le=1)
    """Distinct proofs among the completed candidates; 0 without any."""


def remaining_iterations(budget: SearchBudgetController) -> int:
    return max(0, budget.limits.max_iterations - budget.total.iterations)


def diversity(results: tuple[CandidateResult, ...]) -> float:
    """Share of distinct proofs, whitespace-normalized; ``0.0`` for no results."""
    if not results:
        return 0.0
    return len({" ".join(r.proof.split()) for r in results}) / len(results)


async def run_round(
    produce: Produce,
    config: ParallelConfig,
    budget: SearchBudgetController,
    branch_id: UUID,
) -> RoundResult:
    """Produce up to ``config.width`` candidates in parallel; stop at the first accepted one."""
    launched = 0 if budget.exhausted() else min(config.width, remaining_iterations(budget))
    tasks = {asyncio.ensure_future(produce(i)): i for i in range(launched)}
    done: list[CandidateResult] = []
    winner: CandidateResult | None = None
    pending = set(tasks)
    try:
        while pending and winner is None:
            finished, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            for task in sorted(finished, key=tasks.__getitem__):
                result = task.result()
                if result.index != tasks[task]:
                    raise ValueError(f"candidate {tasks[task]} returned index {result.index}")
                done.append(result)
                if not result.charged:
                    budget.charge(branch_id, Usage(iterations=1) + result.usage)
                if result.accepted and winner is None:
                    winner = result
    finally:
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
    for _ in pending:
        budget.charge(branch_id, Usage(iterations=1))
    results = tuple(sorted(done, key=lambda r: r.index))
    rejected = sorted((r for r in results if not r.accepted), key=lambda r: (r.score, r.index))
    return RoundResult(
        launched=launched,
        results=results,
        winner=winner,
        cancelled=len(pending),
        beam=() if winner else tuple(rejected[: config.beam_width]),
        diversity=diversity(results),
    )


__all__ = [
    "CandidateResult",
    "ParallelConfig",
    "Produce",
    "RoundResult",
    "diversity",
    "remaining_iterations",
    "run_round",
]
