"""Explanations for the proof report, written by the Explanation Agent (F-13.12).

A report is created after its run has ended. The agent therefore runs under an orchestrator of
its own. What the agent did, used and wrote is handed to the caller as it happens, to be recorded in
the run, so usage, cost and failures count there even if the process stops in between (F-13.14).
The lifecycle of that helper run stays here.
"""

import asyncio
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from mathlab.agents.explanation_agent import DEPTHS, ExplanationAgent
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import ExplanationCreated
from mathlab.core.run import OperatingMode, Run, RunBudget
from mathlab.model_adapter import ModelAdapter
from mathlab.orchestrator import AgentTask, Orchestrator
from mathlab.proof_report import Explainer
from mathlab.proofs.proof_steps import ProofSteps
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.events import EventDraft

log = logging.getLogger(__name__)

RECORDED = frozenset(
    {
        "agent.started",
        "agent.status.changed",
        "agent.result.reported",
        "agent.tool.called",
        "agent.tool.finished",
        "usage.recorded",
        "quota.exceeded",
        "explanation.created",
    }
)
"""Events of the helper run that belong to the explained run."""


@dataclass
class ModelCalls:
    """A limit of model calls and what was used of it."""

    limit: int
    used: int = 0


def limited(explainer: Explainer, calls: ModelCalls) -> Explainer:
    """``explainer`` counted in ``calls``; it leaves out a proof the limit has no room for."""

    def explain(
        problem_id: UUID,
        natural_statement: str,
        steps: ProofSteps,
        previous: Sequence[ExplanationCreated],
        record: Callable[[EventEnvelope], None],
    ) -> None:
        if calls.limit - calls.used < len(DEPTHS):
            log.warning("no explanations, %d of %d model calls used", calls.used, calls.limit)
            return

        def counted(event: EventEnvelope) -> None:
            if event.type == "agent.tool.called":  # the agent calls no tool but the model
                calls.used += 1
            record(event)

        explainer(problem_id, natural_statement, steps, previous, counted)

    return explain


class _Events:
    def __init__(self, record: Callable[[EventEnvelope], None]) -> None:
        self.events: list[EventEnvelope] = []
        self._record = record

    def append(self, draft: EventDraft) -> EventEnvelope:
        event = EventEnvelope(sequence=len(self.events) + 1, **draft.model_dump())
        self.events.append(event)
        # The helper run's own call budget is not a quota of the explained run.
        run_quota = event.type == "quota.exceeded" and event.payload["scope"] == "RUN"
        if event.type in RECORDED and not run_quota:
            self._record(event)
        return event


def model_explainer(
    model: Callable[[], ModelAdapter],
    store: ArtifactStore,
    *,
    model_name: str,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Explainer:
    """An explainer that asks ``model`` for both depths of one proof.

    A failed call leaves its depth out of the result; the caller sees what is missing.
    """

    def explain(
        problem_id: UUID,
        natural_statement: str,
        steps: ProofSteps,
        previous: Sequence[ExplanationCreated],
        record: Callable[[EventEnvelope], None],
    ) -> None:
        run = Run(
            id=uuid4(),
            version=1,
            created_at=clock(),
            problem_id=problem_id,
            mode=OperatingMode.BLIND_REDISCOVERY,
            budget=RunBudget(max_model_calls=len(DEPTHS), max_runtime_seconds=900),
        )
        agent = ExplanationAgent(model(), store, model_name=model_name)
        task = AgentTask(
            task_id="report-explanation",
            agent_id="explanation",
            input={
                "natural_statement": natural_statement,
                "steps": steps.model_dump(mode="json"),
                "previous": [p.model_dump(mode="json") for p in previous],
            },
        )
        sink = _Events(record)
        orchestrator = Orchestrator(run, sink, {"explanation": agent}, clock=clock)
        asyncio.run(orchestrator.execute([task]))

    return explain
