"""Mathematical hints as versioned artifacts (F-20.05, UI §5.3, §10.1)."""

import asyncio
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from mathlab.access import LOCAL_PROFILE, HumanRole, Principal
from mathlab.api import create_app
from mathlab.api.control import HINT_MAX_BYTES, CommandRequest, CommandService
from mathlab.core.event_types import AgentStarted, CommandRejected, HintAdded
from mathlab.core.levels import EpistemicLevel
from mathlab.core.provenance import SourceKind, SourceRef
from mathlab.orchestrator import AgentContext, AgentTask, Hint, HintError, Orchestrator
from mathlab.storage.artifacts import FileSystemArtifactStore, artifact_ref
from test_api_control import NOW, TRACE, FakeController, MemoryStore, body, make_run, post

NODE = UUID(int=9)
ALICE = SourceRef(kind=SourceKind.HUMAN, identifier="alice")
REF = artifact_ref(b"hint")


class Recorder:
    """Records the hints its attempts see and ends at once."""

    version = "1.0"

    def __init__(self) -> None:
        self.seen: list[tuple[Hint, ...]] = []

    async def run(self, task: AgentTask, ctx: AgentContext) -> Any:
        self.seen.append(ctx.hints)


class Waiter:
    """Keeps the run alive until it is stopped."""

    version = "1.0"

    async def run(self, task: AgentTask, ctx: AgentContext) -> Any:
        while True:
            await asyncio.sleep(0.01)
            await ctx.checkpoint()


def orchestrator(store: MemoryStore, prover: Recorder, other: Recorder) -> Orchestrator:
    return Orchestrator(
        make_run(),
        store,
        {"prover": prover, "other": other, "waiter": Waiter()},
        clock=lambda: NOW,
        control_timeout=1.0,
        investigators={"prover": "prover", "other": "other"},
    )


def start(orch: Orchestrator) -> "asyncio.Task[Any]":
    return asyncio.create_task(orch.execute([AgentTask(task_id="w", agent_id="waiter")]))


def waiter_execution(store: MemoryStore) -> UUID:
    [started] = [
        AgentStarted.model_validate(e.payload, strict=False)
        for e in store.events
        if e.type == "agent.started"
    ]
    return started.execution_id


def hints(store: MemoryStore) -> list[HintAdded]:
    return [
        HintAdded.model_validate(e.payload, strict=False)
        for e in store.events
        if e.type == "hint.added"
    ]


def test_hint_command_stores_a_versioned_artifact_with_author(tmp_path: Path) -> None:
    artifacts = FileSystemArtifactStore(tmp_path)
    author = Principal("alice", HumanRole.RESEARCHER)

    async def scenario() -> tuple[MemoryStore, Recorder, list[Any]]:
        store = MemoryStore()
        prover = Recorder()
        orch = orchestrator(store, prover, Recorder())
        service = CommandService(
            store, {orch.run.id: orch.control}, clock=lambda: NOW, artifacts=artifacts
        )
        running = start(orch)
        await asyncio.sleep(0.02)
        first = {"text": "use induction on n"}
        await service.submit(
            orch.run.id,
            CommandRequest.model_validate(
                body(orch.run.id, "hint.add", proof_node_id=str(NODE), parameters=first)
            ),
            TRACE,
            author,
        )
        before = [e.model_copy() for e in store.events]
        revised = {"text": "use strong induction on n", "hint_id": str(hints(store)[0].hint_id)}
        await service.submit(
            orch.run.id,
            CommandRequest.model_validate(
                body(orch.run.id, "hint.add", proof_node_id=str(NODE), parameters=revised)
                | {
                    "command_id": "cmd-2",
                    "expected_state_version": await service.state_version(orch.run.id),
                }
            ),
            TRACE,
            author,
        )
        orch.control.follow_up(waiter_execution(store), model_profile="prover")
        await asyncio.sleep(0.05)
        orch.stop()
        await asyncio.wait_for(running, 2)
        return store, prover, before

    store, prover, before = asyncio.run(scenario())
    assert store.events[: len(before)] == before
    assert [e.type for e in store.audits()] == ["command.accepted", "command.accepted"]
    first, second = hints(store)
    assert first.hint_id == second.hint_id and (first.version, second.version) == (1, 2)
    assert (second.proof_node_id, second.agent_id) == (NODE, None)
    assert second.author == ALICE and second.command_id == "cmd-2"
    assert second.epistemic_level is EpistemicLevel.CONJECTURED
    assert artifacts.get(first.artifact) == b"use induction on n"
    assert second.artifact == artifact_ref(b"use strong induction on n")
    [[hint]] = prover.seen
    assert (hint.hint_id, hint.version, hint.text) == (
        first.hint_id,
        2,
        "use strong induction on n",
    )
    assert hint.epistemic_level is EpistemicLevel.CONJECTURED


def test_agent_hints_reach_only_that_agent() -> None:
    async def scenario() -> tuple[Recorder, Recorder]:
        store = MemoryStore()
        prover, other = Recorder(), Recorder()
        orch = orchestrator(store, prover, other)
        running = start(orch)
        await asyncio.sleep(0.02)
        orch.control.add_hint(
            text="node", artifact=REF, author=ALICE, command_id="c1", proof_node_id=NODE
        )
        orch.control.add_hint(
            text="agent", artifact=REF, author=ALICE, command_id="c2", agent_id="prover"
        )
        origin = waiter_execution(store)
        orch.control.follow_up(origin, model_profile="prover")
        orch.control.follow_up(origin, model_profile="other")
        await asyncio.sleep(0.05)
        orch.stop()
        await asyncio.wait_for(running, 2)
        return prover, other

    prover, other = asyncio.run(scenario())
    assert [h.text for h in prover.seen[0]] == ["node", "agent"]
    assert [h.text for h in other.seen[0]] == ["node"]


def test_unknown_agent_or_hint_changed_target_and_ended_run_are_refused() -> None:
    async def scenario() -> None:
        store = MemoryStore()
        orch = orchestrator(store, Recorder(), Recorder())
        running = start(orch)
        await asyncio.sleep(0.02)
        fields: dict[str, Any] = {"text": "t", "artifact": REF, "author": ALICE, "command_id": "c"}
        with pytest.raises(HintError, match="unknown agent 'nobody'"):
            orch.control.add_hint(**fields, agent_id="nobody")
        with pytest.raises(HintError, match="unknown hint"):
            orch.control.add_hint(**fields, proof_node_id=NODE, hint_id=uuid4())
        added = orch.control.add_hint(**fields, proof_node_id=NODE)
        with pytest.raises(HintError, match="keeps its target"):
            orch.control.add_hint(**fields, agent_id="prover", hint_id=added.hint_id)
        with pytest.raises(HintError, match="exactly one"):
            orch.control.add_hint(**fields)
        orch.stop()
        await asyncio.wait_for(running, 2)
        with pytest.raises(HintError, match="run has ended"):
            orch.control.add_hint(**fields, proof_node_id=NODE)

    asyncio.run(scenario())


def test_a_hint_is_at_most_conjectured_until_formally_checked() -> None:
    valid = {
        "hint_id": str(uuid4()),
        "version": 1,
        "artifact": REF,
        "proof_node_id": str(NODE),
        "author": {"kind": "HUMAN", "identifier": "alice"},
        "command_id": "c",
    }
    assert (
        HintAdded.model_validate(valid, strict=False).epistemic_level is EpistemicLevel.CONJECTURED
    )
    for level in EpistemicLevel:
        if level is EpistemicLevel.CONJECTURED:
            continue
        with pytest.raises(ValidationError, match="CONJECTURED"):
            HintAdded.model_validate(valid | {"epistemic_level": level.value}, strict=False)
    with pytest.raises(ValidationError, match="authored by a person"):
        HintAdded.model_validate(
            valid | {"author": {"kind": "AGENT", "identifier": "a"}}, strict=False
        )


def client_for(
    controller: FakeController,
    principal: Principal | None = None,
    artifacts: FileSystemArtifactStore | None = None,
) -> tuple[TestClient, MemoryStore]:
    store = MemoryStore()
    service = CommandService(
        store, {controller.run.id: controller}, clock=lambda: NOW, artifacts=artifacts
    )
    return TestClient(
        create_app(command_service=service, principal=principal or LOCAL_PROFILE),
        raise_server_exceptions=False,
    ), store


def hint(run_id: UUID, **overrides: Any) -> dict[str, Any]:
    return body(run_id, "hint.add", agent_id="prover", parameters={"text": "try"}) | overrides


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        (
            {"agent_id": None},
            "hint.add needs exactly one of proof_node_id and agent_id and no branch_id",
        ),
        (
            {"proof_node_id": str(NODE)},
            "hint.add needs exactly one of proof_node_id and agent_id and no branch_id",
        ),
        ({"parameters": {"text": " "}}, "parameters.text must be a non-empty string"),
        (
            {"parameters": {"text": "x" * (HINT_MAX_BYTES + 1)}},
            f"parameters.text exceeds {HINT_MAX_BYTES} bytes",
        ),
        (
            {"parameters": {"text": "x", "hint_id": "nope"}},
            "parameters.hint_id must be a UUID",
        ),
    ],
)
def test_invalid_hints_are_rejected(tmp_path: Path, overrides: dict[str, Any], reason: str) -> None:
    controller = FakeController()
    client, store = client_for(controller, artifacts=FileSystemArtifactStore(tmp_path))
    response = post(client, controller.run.id, hint(controller.run.id, **overrides))
    assert response.status_code == 422, response.text
    [audit] = store.audits()
    assert CommandRejected.model_validate(audit.payload, strict=False).reason == reason
    assert controller.calls == []


def test_without_artifact_store_a_hint_is_a_conflict() -> None:
    controller = FakeController()
    client, _ = client_for(controller)
    response = post(client, controller.run.id, hint(controller.run.id))
    assert response.status_code == 409, response.text
    assert controller.calls == []


def test_observer_may_not_give_hints(tmp_path: Path) -> None:
    controller = FakeController()
    observer = Principal("viewer", HumanRole.OBSERVER)
    client, _ = client_for(controller, observer, FileSystemArtifactStore(tmp_path))
    response = post(client, controller.run.id, hint(controller.run.id))
    assert response.status_code == 403, response.text
