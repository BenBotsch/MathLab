"""Coordination and isolation rules of ARCH §6.4, enforced by the orchestrator (F-07.05)."""

import asyncio
import logging
from typing import Any

import pytest

from mathlab.core.agent_messages import AgentResultMessage
from mathlab.core.run import OperatingMode
from mathlab.orchestrator import (
    AgentContext,
    AgentTask,
    Orchestrator,
    ReferenceSolutionHiddenError,
)
from mathlab.permissions import AgentRole, PermissionDeniedError, Tool
from test_orchestrator import NOW, MemorySink, make_run, message, orchestrator, task


class Probe:
    """Runs ``action`` with its context and records what came back."""

    version = "0"

    def __init__(self, action: Any) -> None:
        self.action = action
        self.outcome: object = None

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        try:
            self.outcome = self.action(ctx)
        except Exception as error:  # the test inspects the refusal
            self.outcome = error
        return message(task)


class RoleProbe:
    """An agent in the Tactic Generator role that tries a tool outside that role."""

    version = "0"
    role = AgentRole.TACTIC_GENERATOR
    outcome: object = None

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        try:
            ctx.authorize(Tool.SYMBOLIC_COMPUTE)
        except PermissionDeniedError as error:
            self.outcome = error
        return message(task)


def run_with(mode: OperatingMode, probe: Probe) -> None:
    run = make_run().model_copy(update={"mode": mode})
    orch = Orchestrator(
        run, MemorySink(), {"a": probe}, clock=lambda: NOW, reference_solution="proof"
    )
    asyncio.run(orch.execute([task("a", "T1")]))


def test_a_tool_call_outside_the_role_is_refused_and_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    probe = RoleProbe()
    with caplog.at_level(logging.WARNING, logger="mathlab.permissions"):
        asyncio.run(orchestrator(MemorySink(), {"a": probe}).execute([task("a", "T1")]))
    assert isinstance(probe.outcome, PermissionDeniedError)
    assert "symbolic.compute" in caplog.text


def test_the_reference_solution_is_hidden_in_blind_rediscovery(
    caplog: pytest.LogCaptureFixture,
) -> None:
    probe = Probe(lambda ctx: ctx.reference_solution())
    with caplog.at_level(logging.WARNING, logger="mathlab.orchestrator"):
        run_with(OperatingMode.BLIND_REDISCOVERY, probe)
    assert isinstance(probe.outcome, ReferenceSolutionHiddenError)
    assert "reference solution denied" in caplog.text


def test_the_reference_solution_is_readable_where_the_mode_allows_it() -> None:
    probe = Probe(lambda ctx: ctx.reference_solution())
    run_with(OperatingMode.ALTERNATIVE_PROOF, probe)
    assert probe.outcome == "proof"


def test_an_agent_cannot_start_another_agent() -> None:
    sink = MemorySink()
    child = Probe(lambda ctx: None)
    parent = Probe(lambda ctx: ctx.hand_back(task("b", "T2")))
    asyncio.run(orchestrator(sink, {"a": parent, "b": child}).execute([task("a", "T1")]))
    public = {name for name in dir(AgentContext) if not name.startswith("_")}
    assert public.isdisjoint({"launch", "start", "spawn", "execute", "run_agent"})
    started = [e.payload for e in sink.events if e.type == "agent.started"]
    # The follow-up runs only because the orchestrator assigned it, as a child of T1.
    assert [(p["task_id"], p["parent_task_id"]) for p in started] == [
        ("T1", None),
        ("T2", "T1"),
    ]
