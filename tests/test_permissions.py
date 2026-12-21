"""Tool and write rights per agent role (F-24.02)."""

import asyncio
import logging
from typing import Any
from uuid import uuid4

import pytest

from mathlab.agents.tactic_generator import TacticGenerator
from mathlab.core.agent_messages import AgentResultMessage
from mathlab.core.event_types import ProofStepProposed, ProofStepVerified
from mathlab.model_adapter import FakeModelAdapter
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.permissions import (
    ROLE_PERMISSIONS,
    VERIFICATION_WRITES,
    AgentRole,
    PermissionDeniedError,
    Tool,
    check_emit,
    check_tool,
)
from test_orchestrator import MemorySink, message, orchestrator, task
from test_tactic_generator import ScriptedVerifier

VERIFIED = ProofStepVerified(
    step_id=uuid4(), verification_result_id=uuid4(), state_after_fingerprint=None
)


class ForgingTactic(TacticGenerator):
    """A Tactic Generator that tries to mark its own step as verified."""

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        ctx.emit("proof.step.verified", VERIFIED)
        return message(task)


class Untagged:
    """Agent without a declared role: it gets the rights of GENERAL."""

    version = "0"

    def __init__(self, action: str) -> None:
        self.action = action

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        if self.action == "verified":
            ctx.emit("proof.step.verified", VERIFIED)
        elif self.action == "lemma-check":
            ctx.authorize(Tool.LEAN_VERIFY, kind="LEMMA")
        else:
            ctx.emit(
                "proof.step.proposed",
                ProofStepProposed(
                    step_id=uuid4(),
                    attempt_id=uuid4(),
                    tactic="simp",
                    state_before_fingerprint="g",
                    raw_response="simp",
                    sources=(),
                    library_references=(),
                ),
            )
        return message(task)


def test_tactic_generator_cannot_write_a_verification_status(
    caplog: pytest.LogCaptureFixture,
) -> None:
    sink = MemorySink()
    agent = ForgingTactic(FakeModelAdapter([]), ScriptedVerifier(), model_name="m")
    assert agent.role is AgentRole.TACTIC_GENERATOR
    with caplog.at_level(logging.WARNING, logger="mathlab.permissions"):
        asyncio.run(orchestrator(sink, {"tactic": agent}).execute([task("tactic", "t1")]))
    assert sink.of("proof.step.verified") == []
    assert ("tactic", "FAILED") in sink.statuses()
    [denied] = [r for r in caplog.records if r.name == "mathlab.permissions"]
    assert "tactic" in denied.getMessage() and "proof.step.verified" in denied.getMessage()


@pytest.mark.parametrize(
    ("action", "allowed"), [("verified", False), ("lemma-check", False), ("propose", True)]
)
def test_an_agent_without_role_has_general_rights(action: str, allowed: bool) -> None:
    sink = MemorySink()
    asyncio.run(orchestrator(sink, {"a": Untagged(action)}).execute([task("a", "t1")]))
    assert (("a", "FAILED") in sink.statuses()) is not allowed
    assert sink.of("proof.step.verified") == []


def test_only_the_verification_role_writes_verification_results() -> None:
    writers = {r for r, p in ROLE_PERMISSIONS.items() if p.events & VERIFICATION_WRITES}
    assert writers == {AgentRole.VERIFICATION}
    for event in VERIFICATION_WRITES:
        check_emit(AgentRole.VERIFICATION, "v", event)


@pytest.mark.parametrize(
    ("role", "tool", "params", "allowed"),
    [
        (AgentRole.TACTIC_GENERATOR, Tool.MODEL_COMPLETE, {}, True),
        (AgentRole.TACTIC_GENERATOR, Tool.LEAN_VERIFY, {}, True),
        (AgentRole.TACTIC_GENERATOR, Tool.SYMBOLIC_COMPUTE, {}, False),
        (AgentRole.VERIFICATION, Tool.LEAN_VERIFY, {"kind": "STEP"}, True),
        (AgentRole.VERIFICATION, Tool.LEAN_VERIFY, {"kind": "LEMMA"}, True),
        (AgentRole.VERIFICATION, Tool.LEAN_VERIFY, {"kind": "OTHER"}, False),
        (AgentRole.VERIFICATION, Tool.LEAN_VERIFY, {"timeout": "9"}, False),
        (AgentRole.VERIFICATION, Tool.MODEL_COMPLETE, {}, False),
    ],
)
def test_tool_grants_limit_tools_and_parameters(
    role: AgentRole, tool: Tool, params: dict[str, Any], allowed: bool
) -> None:
    if allowed:
        check_tool(role, "x", tool, params)
    else:
        with pytest.raises(PermissionDeniedError):
            check_tool(role, "x", tool, params)
