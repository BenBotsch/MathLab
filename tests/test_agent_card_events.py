"""Events the agent card reads: role, goal, model, tool calls and tokens (UI §5.2; F-18.02)."""

import asyncio

import pytest

from mathlab.core.agent_messages import AgentResultMessage
from mathlab.model_adapter import InferenceConfig
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.permissions import AgentRole, PermissionDeniedError, Tool
from test_orchestrator import MemorySink, message, orchestrator


class ModelAgent:
    """Calls the model once inside ``ctx.tool``, optionally failing in the call."""

    version = "1"
    role = AgentRole.TACTIC_GENERATOR
    inference = InferenceConfig(
        model="claude-test",
        system_prompt="long",
        prompt_version="p1",
        parameters={"temperature": 0.2},
    )

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        with ctx.tool(Tool.MODEL_COMPLETE):
            ctx.record_model_call(120)
            if self.fail:
                raise RuntimeError("model unreachable")
        return message(task)


class ForbiddenTool:
    """Tries a tool outside the Tactic Generator role."""

    version = "1"
    role = AgentRole.TACTIC_GENERATOR

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        with pytest.raises(PermissionDeniedError), ctx.tool(Tool.SYMBOLIC_COMPUTE):
            pass
        return message(task)


def execute(agent: object, **task_input: str) -> MemorySink:
    sink = MemorySink()
    task = AgentTask(task_id="T1", agent_id="a", input=dict(task_input))
    asyncio.run(orchestrator(sink, {"a": agent}).execute([task]))
    return sink


def test_agent_started_names_role_goal_model_and_inference() -> None:
    sink = execute(ModelAgent(), goal="n + n = 2 * n")
    started = next(e.payload for e in sink.events if e.type == "agent.started")
    assert started["role"] == "TACTIC_GENERATOR"
    assert started["goal"] == "n + n = 2 * n"
    assert started["model"] == "claude-test"
    assert started["inference"] == {"prompt_version": "p1", "temperature": 0.2}


def test_an_agent_without_model_or_goal_leaves_them_empty() -> None:
    sink = execute(ForbiddenTool())
    started = next(e.payload for e in sink.events if e.type == "agent.started")
    assert (started["goal"], started["model"], started["inference"]) == (None, None, None)


def test_a_tool_call_is_recorded_with_its_tokens() -> None:
    sink = execute(ModelAgent())
    called, finished = (e.payload for e in sink.events if e.type.startswith("agent.tool."))
    assert called["tool"] == finished["tool"] == "model.complete"
    assert called["call_id"] == finished["call_id"]
    assert (finished["ok"], finished["tokens_used"]) == (True, 120)


def test_a_failing_tool_call_is_finished_as_not_ok() -> None:
    sink = execute(ModelAgent(fail=True))
    finished = [e.payload for e in sink.events if e.type == "agent.tool.finished"]
    assert [p["ok"] for p in finished] == [False]


def test_a_denied_tool_call_is_not_recorded() -> None:
    sink = execute(ForbiddenTool())
    assert not any(e.type.startswith("agent.tool.") for e in sink.events)


def test_agents_cannot_write_tool_events_themselves() -> None:
    class Forger:
        version = "1"

        async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
            with pytest.raises(ValueError, match="orchestrator"):
                ctx.emit("agent.tool.finished", None)  # type: ignore[arg-type]
            return message(task)

    sink = execute(Forger())
    assert "agent.result.reported" in sink.types()


class Verifier:
    """An agent in the verification role, whose Lean right is limited to some kinds."""

    version = "1"
    role = AgentRole.VERIFICATION

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        return message(task)


def test_agent_started_records_the_tool_rights_of_its_role() -> None:
    """F-17.13: the agent inspector shows these rights of the execution."""
    started = next(e.payload for e in execute(ModelAgent()).events if e.type == "agent.started")
    assert started["tool_grants"] == [
        {"tool": "model.complete", "parameters": {}},
        {"tool": "lean.verify", "parameters": {}},
    ]
    verifier = next(e.payload for e in execute(Verifier()).events if e.type == "agent.started")
    assert verifier["tool_grants"] == [
        {"tool": "lean.verify", "parameters": {"kind": ["LEMMA", "STEP"]}}
    ]
