"""A new verification run of a lemma through the Control API (F-20.07, UI §10.1)."""

import asyncio
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from mathlab.access import HumanRole, Principal
from mathlab.agents.tactic_generator import VERIFICATION_AGENT
from mathlab.agents.verification_agent import VerificationAgent
from mathlab.api.control import CommandRequest, CommandService
from mathlab.core.event_types import (
    AgentStarted,
    CommandRejected,
    LemmaRecheckRequested,
    LemmaVerified,
)
from mathlab.orchestrator import AgentContext, AgentTask, LemmaRecheckError, Orchestrator
from mathlab.permissions import AgentRole
from mathlab.storage.artifacts import FileSystemArtifactStore
from test_agent_follow_up import client_for
from test_api_control import NOW, TRACE, FakeController, MemoryStore, body, make_run, post
from test_obligations import FakeChecker, confirmed

LEMMA = UUID(int=5)


class Verifier:
    """Writes ``lemma.verified`` with a fresh verification result per run, like E04 does."""

    role = AgentRole.VERIFICATION
    version = "1.0"

    def __init__(self) -> None:
        self.inputs: list[dict[str, Any]] = []

    async def run(self, task: AgentTask, ctx: AgentContext) -> Any:
        self.inputs.append(dict(task.input))
        ctx.emit("lemma.verified", LemmaVerified(lemma_id=LEMMA, verification_result_id=uuid4()))
        while True:
            await asyncio.sleep(0.01)
            await ctx.checkpoint()


def verified(store: MemoryStore) -> list[LemmaVerified]:
    return [
        LemmaVerified.model_validate(e.payload, strict=False)
        for e in store.events
        if e.type == "lemma.verified"
    ]


def test_recheck_adds_a_new_verification_and_keeps_the_old_one() -> None:
    async def scenario() -> tuple[MemoryStore, list[Any], Verifier]:
        store = MemoryStore()
        verifier = Verifier()
        orch = Orchestrator(
            make_run(), store, {"verifier": verifier}, clock=lambda: NOW, control_timeout=1.0
        )
        service = CommandService(store, {orch.run.id: orch.control}, clock=lambda: NOW)
        running = asyncio.create_task(
            orch.execute([AgentTask(task_id="t1", agent_id="verifier", input={"kind": "LEMMA"})])
        )
        await asyncio.sleep(0.05)
        before = [e.model_copy() for e in store.events]
        request = CommandRequest.model_validate(
            body(
                orch.run.id,
                "lemma.recheck",
                parameters={"lemma_id": str(LEMMA), "reason": "Mathlib update"},
            )
        )
        ack = await service.submit(orch.run.id, request, TRACE)
        assert not isinstance(ack, CommandRejected)
        await asyncio.sleep(0.05)
        orch.stop()
        await asyncio.wait_for(running, 2)
        return store, before, verifier

    store, before, verifier = asyncio.run(scenario())
    assert store.events[: len(before)] == before
    assert [e.type for e in store.audits()] == ["command.accepted"]
    old, new = verified(store)
    assert old.verification_result_id != new.verification_result_id
    [requested] = [
        LemmaRecheckRequested.model_validate(e.payload, strict=False)
        for e in store.events
        if e.type == "lemma.recheck.requested"
    ]
    origin, again = (
        AgentStarted.model_validate(e.payload, strict=False)
        for e in store.events
        if e.type == "agent.started"
    )
    assert requested.lemma_id == LEMMA and requested.reason == "Mathlib update"
    assert requested.origin_execution_id == origin.execution_id
    assert requested.origin_verification_result_id == old.verification_result_id
    assert (again.task_id, again.parent_task_id) == (requested.task_id, "t1")
    assert verifier.inputs[1] == {
        "kind": "LEMMA",
        "recheck_of": str(old.verification_result_id),
    }


def test_unknown_lemma_and_ended_run_are_refused() -> None:
    async def scenario() -> None:
        store = MemoryStore()
        orch = Orchestrator(
            make_run(), store, {"verifier": Verifier()}, clock=lambda: NOW, control_timeout=1.0
        )
        running = asyncio.create_task(orch.execute([AgentTask(task_id="t1", agent_id="verifier")]))
        await asyncio.sleep(0.03)
        with pytest.raises(LemmaRecheckError, match="has no verification"):
            orch.control.recheck_lemma(uuid4())
        orch.stop()
        await asyncio.wait_for(running, 2)
        with pytest.raises(LemmaRecheckError, match="run has ended"):
            orch.control.recheck_lemma(LEMMA)

    asyncio.run(scenario())


def recheck(run_id: UUID, **overrides: Any) -> dict[str, Any]:
    return body(run_id, "lemma.recheck", parameters={"lemma_id": str(LEMMA)}) | overrides


def test_the_command_reaches_the_run() -> None:
    controller = FakeController()
    client, _ = client_for(controller)
    response = post(client, controller.run.id, recheck(controller.run.id))
    assert response.status_code == 200, response.text
    assert controller.calls == [f"recheck_lemma:{LEMMA}:None"]


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"parameters": {}}, "parameters.lemma_id must be a UUID"),
        ({"parameters": {"lemma_id": "x"}}, "parameters.lemma_id must be a UUID"),
        (
            {"parameters": {"lemma_id": str(LEMMA), "reason": ""}},
            "parameters.reason must be a non-empty string",
        ),
        ({"agent_id": "prover"}, "lemma.recheck applies to the whole run"),
    ],
)
def test_invalid_commands_are_rejected(overrides: dict[str, Any], reason: str) -> None:
    controller = FakeController()
    client, store = client_for(controller)
    response = post(client, controller.run.id, recheck(controller.run.id, **overrides))
    assert response.status_code == 422, response.text
    [audit] = store.audits()
    assert CommandRejected.model_validate(audit.payload, strict=False).reason == reason
    assert controller.calls == []


def test_viewer_may_not_recheck() -> None:
    controller = FakeController()
    client, _ = client_for(controller, Principal("viewer", HumanRole.OBSERVER))
    response = post(client, controller.run.id, recheck(controller.run.id))
    assert response.status_code == 403, response.text
    assert controller.calls == []


class Idle:
    """Keeps the run open until it is stopped."""

    version = "1.0"

    async def run(self, task: AgentTask, ctx: AgentContext) -> Any:
        while True:
            await asyncio.sleep(0.01)
            await ctx.checkpoint()


def test_recheck_with_the_verification_agent_archives_its_own_result(tmp_path: Path) -> None:
    store = FileSystemArtifactStore(tmp_path / "artifacts")
    target = confirmed("theorem helper (n : Nat) : n + 0 = n")
    lemma_id = UUID(int=8)
    verify = AgentTask(
        task_id="v1",
        agent_id=VERIFICATION_AGENT,
        input={
            "statement_id": str(target.id),
            "statement_hash": target.statement_hash,
            "lean_statement": target.lean_code,
            "step_id": str(lemma_id),
            "proof_code": "by simp",
            "kind": "LEMMA",
        },
    )

    async def scenario() -> MemoryStore:
        events = MemoryStore()
        orch = Orchestrator(
            make_run(),
            events,
            {VERIFICATION_AGENT: VerificationAgent(FakeChecker(), store), "idle": Idle()},
            clock=lambda: NOW,
            control_timeout=1.0,
        )
        running = asyncio.create_task(
            orch.execute([verify, AgentTask(task_id="i1", agent_id="idle")])
        )
        while not verified(events):
            await asyncio.sleep(0.01)
        orch.control.recheck_lemma(lemma_id, "Mathlib update")
        while len(verified(events)) < 2:
            await asyncio.sleep(0.01)
        orch.stop()
        await asyncio.wait_for(running, 2)
        return events

    old, new = verified(asyncio.run(asyncio.wait_for(scenario(), 5)))
    assert old.lemma_id == new.lemma_id == lemma_id
    assert old.verification_result_id != new.verification_result_id
    assert old.artifact is not None and new.artifact is not None
    assert old.artifact != new.artifact
    assert store.get(old.artifact) and store.get(new.artifact)
