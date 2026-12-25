"""Runs that only check proof proposals from outside and need no model (ADR-0003; F-14.27).

The only agent waits. It proposes nothing and judges nothing: the run launcher reports a
proposal that the verification backend accepted, and the agent ends, which completes the run.
Until then the run ends only through its time limit or a stop.
"""

import asyncio
import contextlib

from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus
from mathlab.orchestrator import AgentContext, AgentTask

PROPOSAL_WAITER = "proposal-waiter"
POLL_SECONDS = 0.5
"""Longest delay until the agent follows pause and stop; below the default control timeout."""


class ProposalWaiter:
    """Keeps a run open until ``accepted`` is set."""

    version = "1"

    def __init__(self) -> None:
        self.accepted = asyncio.Event()
        """Set by the launcher after the verdict ``VERIFIED`` has been stored."""

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        await ctx.checkpoint()
        while not self.accepted.is_set():
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(POLL_SECONDS):
                    await self.accepted.wait()
            await ctx.checkpoint()
        return AgentResultMessage(
            task_id=task.task_id,
            agent=PROPOSAL_WAITER,
            status=AgentResultStatus.SUCCESS,
            method="external-proposals",
            verification={},
            evidence_ids=(),
            generated_lemmas=(),
            remaining_goals=0,
            recommended_next_action=None,
        )


__all__ = ["PROPOSAL_WAITER", "ProposalWaiter"]
