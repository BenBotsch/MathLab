"""Operating modes enforced in the run: blind and assisted rediscovery (ARCH §3.3; F-11.02)."""

import asyncio
from typing import Any

import pytest

from mathlab.core.agent_messages import AgentResultMessage
from mathlab.core.run import OperatingMode
from mathlab.orchestrator import AgentContext, AgentTask, Orchestrator
from test_orchestrator import NOW, MemorySink, make_run, message, task


class Probe:
    """Runs ``action`` with its context and keeps a raised error."""

    version = "0"

    def __init__(self, action: Any) -> None:
        self.action = action
        self.error: Exception | None = None

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        try:
            self.action(ctx)
        except Exception as error:  # the test inspects the refusal
            self.error = error
        return message(task)


def run_with(mode: OperatingMode, probe: Probe, reference: str | None = "proof") -> MemorySink:
    sink = MemorySink()
    run = make_run().model_copy(update={"mode": mode})
    orch = Orchestrator(run, sink, {"a": probe}, clock=lambda: NOW, reference_solution=reference)
    asyncio.run(orch.execute([task("a", "T1")]))
    return sink


@pytest.mark.parametrize(
    "mode", [OperatingMode.BLIND_REDISCOVERY, OperatingMode.ASSISTED_REDISCOVERY]
)
def test_a_reference_access_in_a_hiding_mode_is_denied_as_an_event(mode: OperatingMode) -> None:
    probe = Probe(lambda ctx: ctx.reference_solution())
    sink = run_with(mode, probe)
    assert probe.error is not None
    denied = [e for e in sink.events if e.type == "reference_solution.denied"]
    assert len(denied) == 1
    assert denied[0].payload["mode"] == mode.value
    assert denied[0].payload["agent_id"] == "a"
    assert denied[0].agent_id == "a"


def test_an_allowed_reference_access_writes_no_denial() -> None:
    sink = run_with(OperatingMode.ALTERNATIVE_PROOF, Probe(lambda ctx: ctx.reference_solution()))
    assert "reference_solution.denied" not in sink.types()


def test_a_missing_reference_in_an_open_mode_is_no_denial() -> None:
    probe = Probe(lambda ctx: ctx.reference_solution())
    sink = run_with(OperatingMode.ALTERNATIVE_PROOF, probe, reference=None)
    assert probe.error is not None
    assert "reference_solution.denied" not in sink.types()


def test_every_used_resource_is_retrievable_in_assisted_mode() -> None:
    def use(ctx: AgentContext) -> None:
        ctx.use_resource("lemma", "Nat.add_comm")
        ctx.use_resource("search_hit", "https://example.org/paper")

    sink = run_with(OperatingMode.ASSISTED_REDISCOVERY, Probe(use))
    used = [
        (e.payload["kind"], e.payload["reference"])
        for e in sink.events
        if e.type == "resource.used"
    ]
    assert used == [("lemma", "Nat.add_comm"), ("search_hit", "https://example.org/paper")]


def test_a_resource_needs_kind_and_reference() -> None:
    probe = Probe(lambda ctx: ctx.use_resource("lemma", ""))
    sink = run_with(OperatingMode.ASSISTED_REDISCOVERY, probe)
    assert isinstance(probe.error, ValueError)
    assert "resource.used" not in sink.types()


@pytest.mark.parametrize("type_", ["reference_solution.denied", "resource.used"])
def test_agents_cannot_write_mode_events_themselves(type_: str) -> None:
    probe = Probe(lambda ctx: ctx.emit(type_, None))
    sink = run_with(OperatingMode.BLIND_REDISCOVERY, probe)
    assert isinstance(probe.error, ValueError)
    assert type_ not in sink.types()


def test_usage_is_recorded_by_the_orchestrator_and_validated() -> None:
    def use(ctx: AgentContext) -> None:
        ctx.record_usage("model.complete", input_tokens=10, output_tokens=5, cost=0.25)

    sink = run_with(OperatingMode.ALTERNATIVE_PROOF, Probe(use))
    (usage,) = [e for e in sink.events if e.type == "usage.recorded"]
    assert (usage.agent_id, usage.payload["cost"], usage.payload["cpu_seconds"]) == (
        "a",
        0.25,
        None,
    )
    probe = Probe(lambda ctx: ctx.record_usage("model.complete", input_tokens=-1))
    assert "usage.recorded" not in run_with(OperatingMode.ALTERNATIVE_PROOF, probe).types()
    assert probe.error is not None
