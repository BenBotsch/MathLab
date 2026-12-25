"""API with recorded runs for the browser tests of the web client (F-26.24).

The application is the real one with its read and stream endpoints; only the event store is in
memory, so the tests need neither PostgreSQL nor Lean. ``POST /e2e/runs/{run_id}/events``
publishes one more event, which lets a test watch the live stream. Never used in production.
"""

import argparse
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4, uuid5

import uvicorn
from fastapi import FastAPI

from mathlab.api import create_app
from mathlab.api.read import ReadBackend
from mathlab.bus import ResearchEventBus
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.events import EventDraft
from mathlab.storage.snapshots import InMemorySnapshotStore
from mathlab.testing.events import Log, attempt_started, step_proposed, step_verified
from test_api_read import created
from test_api_stream import MemoryStore

# More than the six HTTP/1.1 connections a browser opens per server.
RUNS = 8
START = datetime(2026, 1, 1, tzinfo=UTC)
# Fixed and gitignored: Playwright kills the server, so nothing could remove a temporary one.
ARTIFACTS = Path(__file__).resolve().parents[1] / ".tmp" / "e2e-artifacts"
NAMESPACE = UUID("00000000-0000-0000-0000-000000002624")


def recorded_run(number: int) -> Log:
    """A completed proof of one goal; run ``number`` has the title ``Browser run <number>``."""
    log = Log(uuid5(NAMESPACE, f"run-{number}"))
    attempt, node, step, result = (uuid4() for _ in range(4))
    log.add("run.created", created(title=f"Browser run {number}"))
    log.add(
        "agent.started", {"agent_id": "prover", "agent_version": "1", "execution_id": str(uuid4())}
    )
    log.add("proof.attempt.started", attempt_started(attempt, agent_id="prover"))
    log.add("proof.goal.created", {"proof_node_id": str(node), "goal": f"goal of run {number}"})
    log.add(
        "proof.step.proposed",
        step_proposed(step, attempt, tactic="induction n"),
        proof_node_id=node,
    )
    log.add("proof.step.accepted", {"step_id": str(step)})
    log.add("proof.step.verified", step_verified(step, result))
    return log


def seeded_store() -> MemoryStore:
    store = MemoryStore()
    for number in range(1, RUNS + 1):
        for event in recorded_run(number).events:
            fields = event.model_dump(exclude={"sequence"})
            store.append(EventDraft(**{**fields, "timestamp": START + timedelta(days=number)}))
    return store


def build(artifacts: Path) -> FastAPI:
    store = seeded_store()
    bus = ResearchEventBus(store)
    app = create_app(
        ReadBackend(store, InMemorySnapshotStore(), FileSystemArtifactStore(artifacts)),
        bus,
        keepalive_seconds=1,
    )

    @app.post("/e2e/runs/{run_id}/events", status_code=204)
    async def publish(run_id: UUID) -> None:
        await bus.publish(
            EventDraft(
                event_id=uuid4(),
                timestamp=datetime.now(UTC),
                type="agent.started",
                schema_version=1,
                run_id=run_id,
                trace_id=uuid4(),
                payload={
                    "agent_id": "late_agent",
                    "agent_version": "1",
                    "execution_id": str(uuid4()),
                },
            )
        )

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    uvicorn.run(build(ARTIFACTS), host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
