"""New linked attempt on a search branch through the Control API (F-20.04, UI §10.3)."""

import asyncio
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from mathlab.access import LOCAL_PROFILE, BudgetQuota, HumanRole, Principal
from mathlab.api import create_app
from mathlab.api.control import CommandRequest, CommandService
from mathlab.attempts import rebuild_attempts
from mathlab.core.event_types import (
    BranchInvestigationRequested,
    CommandRejected,
    ProofAttemptStarted,
    ProofBranchCreated,
)
from mathlab.orchestrator import AgentContext, AgentTask, InvestigationError, Orchestrator
from mathlab.testing.events import attempt_started
from test_api_control import NOW, TRACE, FakeController, MemoryStore, body, make_run, post

ORIGIN_BRANCH = UUID(int=3)
ORIGIN_NODE = UUID(int=4)
ORIGIN_ATTEMPT = UUID(int=5)
EXAMPLE = {
    "strategy": "algebraic_lemmas",
    "max_runtime_seconds": 900,
    "model_profile": "local_prover",
}
"""Parameters of the UI §16.3 reference command (UI §10.3: algebraic lemmas, new model, 15 min)."""


class Induction:
    """The existing attempt on the induction branch; keeps running until stopped."""

    version = "1.0"

    async def run(self, task: AgentTask, ctx: AgentContext) -> Any:
        ctx.emit("proof.branch.created", ProofBranchCreated(branch_id=ORIGIN_BRANCH))
        ctx.emit(
            "proof.attempt.started",
            ProofAttemptStarted.model_validate(attempt_started(ORIGIN_ATTEMPT), strict=False),
        )
        while True:
            await asyncio.sleep(0.01)
            await ctx.checkpoint()


class Prover:
    """Agent of the ``local_prover`` profile: opens the new branch and its own attempt."""

    version = "0.3"

    def __init__(self, seconds: float = 0.0) -> None:
        self.seconds = seconds
        self.inputs: list[dict[str, Any]] = []

    async def run(self, task: AgentTask, ctx: AgentContext) -> Any:
        self.inputs.append(dict(task.input))
        ctx.emit(
            "proof.branch.created",
            ProofBranchCreated(
                branch_id=UUID(str(task.input["branch_id"])),
                parent_branch_id=UUID(str(task.input["parent_branch_id"])),
            ),
        )
        ctx.emit(
            "proof.attempt.started",
            ProofAttemptStarted.model_validate(
                attempt_started(
                    uuid4(),
                    ORIGIN_ATTEMPT,
                    agent_id=task.agent_id,
                    strategy_id=str(task.input["strategy"]),
                ),
                strict=False,
            ),
        )
        await asyncio.sleep(self.seconds)
        while True:
            await asyncio.sleep(0.01)
            await ctx.checkpoint()


def orchestrator(store: MemoryStore, prover: Prover | None = None) -> Orchestrator:
    return Orchestrator(
        make_run(),
        store,
        {"induction": Induction(), "local_prover": prover or Prover()},
        clock=lambda: NOW,
        control_timeout=1.0,
        investigators={"local_prover": "local_prover"},
    )


def start(orch: Orchestrator) -> "asyncio.Task[Any]":
    return asyncio.create_task(orch.execute([AgentTask(task_id="t1", agent_id="induction")]))


def test_ui_example_creates_a_new_auditable_attempt_and_keeps_the_history() -> None:
    async def scenario() -> tuple[MemoryStore, list[Any], Prover]:
        store = MemoryStore()
        prover = Prover()
        orch = orchestrator(store, prover)
        service = CommandService(store, {orch.run.id: orch.control}, clock=lambda: NOW)
        running = start(orch)
        await asyncio.sleep(0.05)
        before = [e.model_copy() for e in store.events]
        request = CommandRequest.model_validate(
            body(
                orch.run.id,
                "branch.investigate",
                branch_id=str(ORIGIN_BRANCH),
                proof_node_id=str(ORIGIN_NODE),
                parameters=EXAMPLE | {"reason": "induction step stalls"},
            )
        )
        await service.submit(orch.run.id, request, TRACE)
        await asyncio.sleep(0.05)
        orch.stop()
        await asyncio.wait_for(running, 2)
        return store, before, prover

    store, before, prover = asyncio.run(scenario())
    assert store.events[: len(before)] == before
    [audit] = store.audits()
    assert audit.type == "command.accepted"
    [requested] = [
        BranchInvestigationRequested.model_validate(e.payload, strict=False)
        for e in store.events
        if e.type == "branch.investigation.requested"
    ]
    assert (requested.parent_branch_id, requested.proof_node_id) == (ORIGIN_BRANCH, ORIGIN_NODE)
    assert (requested.strategy, requested.max_runtime_seconds, requested.model_profile) == (
        "algebraic_lemmas",
        900,
        "local_prover",
    )
    assert requested.reason == "induction step stalls"
    assert prover.inputs[0]["branch_id"] == str(requested.branch_id)

    attempts = rebuild_attempts(store.events)
    [new] = attempts.children(ORIGIN_ATTEMPT)
    assert (new.agent.id, new.strategy.id) == ("local_prover", "algebraic_lemmas")
    origin = attempts.get(ORIGIN_ATTEMPT)
    assert origin is not None and origin.parent_attempt_id is None
    branches = [e.payload for e in store.events if e.type == "proof.branch.created"]
    assert branches[-1] == {
        "branch_id": str(requested.branch_id),
        "parent_branch_id": str(ORIGIN_BRANCH),
    }


def test_the_task_ends_when_its_own_time_budget_is_spent() -> None:
    async def scenario() -> MemoryStore:
        store = MemoryStore()
        orch = orchestrator(store)
        running = start(orch)
        await asyncio.sleep(0.02)
        orch.control.investigate(
            ORIGIN_BRANCH, strategy="s", max_runtime_seconds=0.05, model_profile="local_prover"
        )
        await asyncio.sleep(0.2)
        orch.stop()
        await asyncio.wait_for(running, 2)
        return store

    store = asyncio.run(scenario())
    statuses = [
        (p["agent_id"], p["status"], p.get("reason"))
        for p in (e.payload for e in store.events if e.type == "agent.status.changed")
    ]
    assert ("local_prover", "CANCELLED", "task runtime budget of 0.05 s spent") in statuses
    assert ("induction", "CANCELLED", "stopped") in statuses


def test_unknown_profile_and_ended_run_are_refused() -> None:
    async def scenario() -> None:
        orch = orchestrator(MemoryStore())
        running = start(orch)
        await asyncio.sleep(0.02)
        with pytest.raises(InvestigationError, match="'cloud' has no agent"):
            orch.control.investigate(
                ORIGIN_BRANCH, strategy="s", max_runtime_seconds=1, model_profile="cloud"
            )
        orch.stop()
        await asyncio.wait_for(running, 2)
        with pytest.raises(InvestigationError, match="run has ended"):
            orch.control.investigate(
                ORIGIN_BRANCH, strategy="s", max_runtime_seconds=1, model_profile="local_prover"
            )

    asyncio.run(scenario())


def client_for(
    controller: FakeController, principal: Principal | None = None
) -> tuple[TestClient, MemoryStore]:
    store = MemoryStore()
    service = CommandService(
        store,
        {controller.run.id: controller},
        clock=lambda: NOW,
        quota=BudgetQuota(max_runtime_seconds=1800),
    )
    return TestClient(
        create_app(command_service=service, principal=principal or LOCAL_PROFILE),
        raise_server_exceptions=False,
    ), store


def investigate(run_id: UUID, **overrides: Any) -> dict[str, Any]:
    return (
        body(run_id, "branch.investigate", branch_id=str(ORIGIN_BRANCH), parameters=EXAMPLE)
        | overrides
    )


def rejection(store: MemoryStore) -> CommandRejected:
    [audit] = store.audits()
    assert audit.type == "command.rejected"
    return CommandRejected.model_validate(audit.payload, strict=False)


def test_the_command_reaches_the_run_with_its_parameters() -> None:
    controller = FakeController()
    client, store = client_for(controller)
    response = post(client, controller.run.id, investigate(controller.run.id))
    assert response.status_code == 200, response.text
    assert controller.calls == [
        f"investigate:{ORIGIN_BRANCH}:"
        "[('max_runtime_seconds', 900), ('model_profile', 'local_prover'), "
        "('proof_node_id', None), ('reason', None), ('strategy', 'algebraic_lemmas')]"
    ]
    assert [e.type for e in store.audits()] == ["command.accepted"]


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"branch_id": None}, "branch.investigate needs branch_id and no agent_id"),
        ({"agent_id": "a"}, "branch.investigate needs branch_id and no agent_id"),
        (
            {"parameters": EXAMPLE | {"strategy": " "}},
            "parameters.strategy must be a non-empty string",
        ),
        (
            {"parameters": EXAMPLE | {"model_profile": 3}},
            "parameters.model_profile must be a non-empty string",
        ),
        (
            {"parameters": EXAMPLE | {"max_runtime_seconds": 0}},
            "parameters.max_runtime_seconds must be a positive number",
        ),
        (
            {"parameters": EXAMPLE | {"max_runtime_seconds": True}},
            "parameters.max_runtime_seconds must be a positive number",
        ),
        (
            {"parameters": EXAMPLE | {"max_runtime_seconds": 1801}},
            "max_runtime_seconds 1801 exceeds the quota of 1800",
        ),
    ],
)
def test_malformed_commands_are_rejected_with_their_reason(
    overrides: dict[str, Any], reason: str
) -> None:
    controller = FakeController()
    client, store = client_for(controller)
    response = post(client, controller.run.id, investigate(controller.run.id, **overrides))
    assert response.status_code == 422, response.text
    assert rejection(store).reason == reason
    assert controller.calls == []


def test_observer_may_not_start_an_attempt() -> None:
    controller = FakeController()
    client, store = client_for(controller, Principal("viewer", HumanRole.OBSERVER))
    response = post(client, controller.run.id, investigate(controller.run.id))
    assert response.status_code == 403
    assert rejection(store).error == "FORBIDDEN"
    assert controller.calls == []
