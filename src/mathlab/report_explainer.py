"""Explanations for the proof report, written by the Explanation Agent (F-13.12).

A report is created after its run has ended. The agent therefore runs under an orchestrator of
its own, whose events stay here; only the ``explanation.created`` payloads go back to the caller,
who records them in the run.
"""

import asyncio
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from uuid import UUID, uuid4

from mathlab.agents.explanation_agent import DEPTHS, ExplanationAgent
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import ExplanationCreated, validate_payload
from mathlab.core.run import OperatingMode, Run, RunBudget
from mathlab.model_adapter import ModelAdapter
from mathlab.orchestrator import AgentTask, Orchestrator
from mathlab.proofs.proof_steps import ProofSteps
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.events import EventDraft


class _Events:
    def __init__(self) -> None:
        self.events: list[EventEnvelope] = []

    def append(self, draft: EventDraft) -> EventEnvelope:
        event = EventEnvelope(sequence=len(self.events) + 1, **draft.model_dump())
        self.events.append(event)
        return event


def model_explainer(
    model: Callable[[], ModelAdapter],
    store: ArtifactStore,
    *,
    model_name: str,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Callable[[UUID, str, ProofSteps, Sequence[ExplanationCreated]], list[ExplanationCreated]]:
    """An explainer that asks ``model`` for both depths of one proof.

    A failed call leaves its depth out of the result; the caller sees what is missing.
    """

    def explain(
        problem_id: UUID,
        natural_statement: str,
        steps: ProofSteps,
        previous: Sequence[ExplanationCreated],
    ) -> list[ExplanationCreated]:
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
        sink = _Events()
        orchestrator = Orchestrator(run, sink, {"explanation": agent}, clock=clock)
        asyncio.run(orchestrator.execute([task]))
        found = []
        for event in sink.events:
            if event.type == "explanation.created":
                payload = validate_payload(event)
                assert isinstance(payload, ExplanationCreated)
                found.append(payload)
        return found

    return explain
