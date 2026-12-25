"""Resource quotas and early stopping (ARCH §21 uncontrolled compute cost; F-24.06)."""

import asyncio
from typing import Any

import pytest
from pydantic import ValidationError

from mathlab.core.agent_messages import AgentResultMessage
from mathlab.core.run import AgentQuota, RunBudget, RunStatus, StopReason
from mathlab.orchestrator import AgentContext, AgentTask, Orchestrator
from test_orchestrator import NOW, MemorySink, make_run, message, task


class Spender:
    """Reports one call per round with the given cost and CPU time until it is stopped."""

    version = "0"

    def __init__(self, rounds: int = 10, cost: float | None = 0.1, cpu: float | None = None):
        self.rounds = rounds
        self.cost = cost
        self.cpu = cpu
        self.calls = 0

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        for _ in range(self.rounds):
            await ctx.checkpoint()
            self.calls += 1
            ctx.record_usage(
                "model.complete",
                input_tokens=10,
                output_tokens=10,
                cost=self.cost,
                cpu_seconds=self.cpu,
            )
            await asyncio.sleep(0)
        return message(task)


def execute(
    agents: dict[str, Spender], tasks: list[AgentTask], **budget: Any
) -> tuple[RunStatus, MemorySink]:
    sink = MemorySink()
    orch = Orchestrator(make_run(**budget), sink, agents, clock=lambda: NOW)
    status = asyncio.run(orch.execute(tasks))
    return status, sink


def completed(sink: MemorySink) -> dict[str, Any]:
    return [e for e in sink.events if e.type == "run.completed"][-1].payload


def quota_events(sink: MemorySink) -> list[dict[str, Any]]:
    return [e.payload for e in sink.events if e.type == "quota.exceeded"]


def test_a_run_at_its_cost_quota_stops_with_its_own_reason_and_event() -> None:
    spender = Spender(cost=0.1)
    status, sink = execute({"a": spender}, [task("a", "T1")], max_cost=0.25)
    assert status is RunStatus.COMPLETED
    assert completed(sink)["stop_reason"] == StopReason.COST_BUDGET.value
    (quota,) = quota_events(sink)
    assert quota["scope"] == "RUN" and quota["resource"] == "cost"
    assert quota["limit"] == 0.25 and quota["used"] == pytest.approx(0.3)
    assert spender.calls == 3  # early stop: no call after the quota
    assert sink.types().index("quota.exceeded") < sink.types().index("run.completed")


def test_unmeasured_costs_never_trigger_the_cost_quota() -> None:
    _, sink = execute({"a": Spender(rounds=5, cost=None)}, [task("a", "T1")], max_cost=0.0)
    assert completed(sink)["stop_reason"] == StopReason.ALL_TASKS_DONE.value
    assert quota_events(sink) == []


def test_the_cpu_quota_stops_the_run() -> None:
    _, sink = execute({"a": Spender(cost=None, cpu=2.0)}, [task("a", "T1")], max_cpu_seconds=5.0)
    assert completed(sink)["stop_reason"] == StopReason.CPU_BUDGET.value
    assert quota_events(sink)[0]["resource"] == "cpu_seconds"


def test_an_agent_at_its_quota_is_cancelled_while_the_run_goes_on() -> None:
    greedy, modest = Spender(rounds=10), Spender(rounds=2)
    status, sink = execute(
        {"greedy": greedy, "modest": modest},
        [task("greedy", "T1"), task("modest", "T2")],
        agent=AgentQuota(max_model_calls=3),
    )
    assert status is RunStatus.COMPLETED
    assert completed(sink)["stop_reason"] == StopReason.ALL_TASKS_DONE.value
    assert greedy.calls == 3 and modest.calls == 2
    (quota,) = quota_events(sink)
    assert (quota["scope"], quota["agent_id"], quota["resource"]) == (
        "AGENT",
        "greedy",
        "model_calls",
    )
    statuses = {
        e.payload["agent_id"]: (e.payload["status"], e.payload["reason"])
        for e in sink.events
        if e.type == "agent.status.changed"
    }
    assert statuses["greedy"] == ("CANCELLED", "quota exceeded: model_calls")
    assert statuses["modest"][0] == "FINISHED"


class Caller(Spender):
    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        for _ in range(self.rounds):
            await ctx.checkpoint()
            self.calls += 1
            ctx.record_model_call(20)
            await asyncio.sleep(0)
        return message(task)


def test_the_existing_token_budget_also_reports_its_quota() -> None:
    _, sink = execute({"a": Caller()}, [task("a", "T1")], max_tokens=50)
    assert completed(sink)["stop_reason"] == StopReason.TOKEN_BUDGET.value
    (quota,) = quota_events(sink)
    assert (quota["resource"], quota["limit"], quota["used"]) == ("tokens", 50, 60)


def test_quotas_cannot_be_negative() -> None:
    with pytest.raises(ValidationError):
        RunBudget(max_model_calls=1, max_runtime_seconds=1, max_cost=-1.0)
    with pytest.raises(ValidationError):
        AgentQuota(max_tokens=-1)
