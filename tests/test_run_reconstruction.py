"""A symbolic identity in a run is reconstructed without a manual step (F-05.12)."""

import asyncio
import logging
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from mathlab.api.runs import StartRunRequest
from mathlab.benchmarks.golden_suite import prepare_run
from mathlab.core.agent_messages import AgentResultMessage
from mathlab.core.contracts import EngineUnavailableError, RequestContext, VerifyRequest
from mathlab.core.event_types import (
    SymbolicCalculationCompleted,
    SymbolicReconstructionCompleted,
)
from mathlab.core.run import RunStatus
from mathlab.engines.lean_check import TOOLCHAIN, CheckOutcome
from mathlab.engines.verification_cache import Dependencies, VerificationCache
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.proofs.lemmas import LemmaTargets
from test_api_runs import ODD_SUM, system
from test_orchestrator import MemorySink, message, orchestrator, task
from test_reconstruction import FakeChecker, payload, target

CALCULATION = "symbolic.calculation.completed"
RECONSTRUCTION = "symbolic.reconstruction.completed"


class Calculating:
    """Agent that records ``calculations`` and finishes."""

    version = "1.0"

    def __init__(self, *calculations: SymbolicCalculationCompleted, calls: int = 0) -> None:
        self.calculations, self.calls = calculations, calls

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        for calculation in self.calculations:
            ctx.emit(CALCULATION, calculation, proof_node_id=UUID(int=7))
        await asyncio.sleep(0)
        for _ in range(self.calls):
            ctx.record_model_call(None)
        return message(task)


class LemmaChecker(FakeChecker):
    """Fake checker that takes the goal from the lemma targets of the launcher."""

    def __init__(self, accepted: set[str]) -> None:
        super().__init__(target(), accepted)
        self.lemmas: LemmaTargets | None = None

    def matches_target(self, request: VerifyRequest) -> bool:
        return True

    async def check_outcome(self, request: VerifyRequest, ctx: RequestContext) -> CheckOutcome:
        assert self.lemmas is not None
        goal = self.lemmas.get(request.statement_id)
        assert goal is not None
        self.goal = goal
        return await super().check_outcome(request, ctx)


def api_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    checker: LemmaChecker,
    *calculations: SymbolicCalculationCompleted,
    runs_to_start: int = 1,
    **launcher: Any,
) -> list[Any]:
    """Events of API runs whose search agent only records ``calculations``."""
    prepare = prepare_run

    def prepared(*args: Any, **kwargs: Any) -> Any:
        run, _, start = prepare(*args, **kwargs)
        return run, {start.agent_id: Calculating(*calculations)}, start

    monkeypatch.setattr("mathlab.api.services.start.prepare_run", prepared)

    async def scenario() -> list[Any]:
        store, _, runs, _, _ = system(
            tmp_path, model=lambda task: None, checker=checker, **launcher
        )
        checker.lemmas = runs._lemmas
        for _ in range(runs_to_start):
            started = await runs.start(StartRunRequest(golden_task_id=ODD_SUM))
            await asyncio.wait_for(runs.wait(started.run_id), 5)
        return list(store.events)

    return asyncio.run(scenario())


def test_identity_in_a_run_is_reconstructed_in_the_same_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_target = uuid4()
    calculation = payload().model_copy(update={"formal_statement_id": run_target})
    checker = LemmaChecker({"by ring_nf"})
    events = api_run(tmp_path, monkeypatch, checker, calculation)
    types = [e.type for e in events]
    assert types.index(CALCULATION) < types.index(RECONSTRUCTION) < types.index("run.completed")
    assert types[-1] == "run.completed"
    [event] = [e for e in events if e.type == RECONSTRUCTION]
    assert event.run_id == events[0].run_id and event.trace_id == events[0].trace_id
    assert event.agent_id is None and event.proof_node_id == UUID(int=7)
    assert event.payload["evidence_id"] == str(calculation.evidence_id)
    assert event.payload["epistemic_level"] == "FORMALLY_VERIFIED"
    assert event.payload["tactic"] == "by ring_nf"
    # The identity is proved, not the statement the calculation is evidence about.
    assert event.payload["formal_statement_id"] != str(run_target)


def test_unproved_identity_stays_symbolic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    events = api_run(tmp_path, monkeypatch, LemmaChecker(set()), payload())
    [event] = [e for e in events if e.type == RECONSTRUCTION]
    assert event.payload["epistemic_level"] == "SYMBOLICALLY_DERIVED"
    assert event.payload["verification_result_id"] is None


def test_calculations_without_translatable_identity_are_not_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    checker = LemmaChecker({"by ring"})
    events = api_run(
        tmp_path,
        monkeypatch,
        checker,
        payload("x**2 - 1", "[-1, 1]", "solve"),
        payload("1 + 1", "2", "evaluate"),
        payload("sin(x)**2 + cos(x)**2", "1", "simplify"),
        payload("x**(1/3)", "x**(1/4)", "simplify"),
        payload().model_copy(update={"evidence_id": None}),
    )
    types = [e.type for e in events]
    assert types.count(CALCULATION) == 5 and RECONSTRUCTION not in types
    assert checker.proofs == []
    assert events[-1].payload["final_status"] == "COMPLETED"


def test_a_second_run_takes_the_verdict_from_the_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    checker = LemmaChecker({"by ring"})
    cache = (VerificationCache(tmp_path / "cache"), Dependencies(toolchain=TOOLCHAIN, packages={}))
    events = api_run(tmp_path, monkeypatch, checker, payload(), runs_to_start=2, cache=cache)
    first, second = [e for e in events if e.type == RECONSTRUCTION]
    assert first.run_id != second.run_id
    assert second.payload["epistemic_level"] == "FORMALLY_VERIFIED"
    assert first.payload["verification_result_id"] == second.payload["verification_result_id"]
    assert checker.proofs == ["by ring"]


def verdict(calculation: SymbolicCalculationCompleted) -> SymbolicReconstructionCompleted:
    assert calculation.evidence_id is not None
    return SymbolicReconstructionCompleted(
        evidence_id=calculation.evidence_id,
        formal_statement_id=uuid4(),
        statement_id=uuid4(),
        statement_hash="h",
        attempts=4,
        epistemic_level="SYMBOLICALLY_DERIVED",
    )


def test_unavailable_checker_yields_no_verdict_and_does_not_end_the_run(
    caplog: pytest.LogCaptureFixture,
) -> None:
    broken, fine = payload(), payload()

    async def reconstruct(calculation: SymbolicCalculationCompleted, _: UUID) -> Any:
        if calculation is broken:
            raise EngineUnavailableError("no docker")
        return verdict(calculation)

    sink = MemorySink()
    orch = orchestrator(
        sink,
        {"a": Calculating(broken, fine)},
        reconstruct=reconstruct,
        fail_run_on_agent_failure=True,
    )
    with caplog.at_level(logging.ERROR):
        assert asyncio.run(orch.execute([task("a", "t")])) is RunStatus.COMPLETED
    assert [p["evidence_id"] for p in sink.of(RECONSTRUCTION)] == [str(fine.evidence_id)]
    assert str(broken.evidence_id) in caplog.text


@pytest.mark.parametrize("end", ["stop", "runtime", "model_calls"])
def test_a_hanging_reconstruction_ends_with_the_run(end: str) -> None:
    cancelled: list[bool] = []
    sink = MemorySink()

    async def scenario() -> None:
        async def hang(_: SymbolicCalculationCompleted, __: UUID) -> None:
            if end == "stop":
                asyncio.get_running_loop().call_soon(orch.stop)
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.append(True)

        budget = {"runtime": {"max_runtime_seconds": 1}, "model_calls": {"max_model_calls": 1}}
        orch = orchestrator(
            sink,
            {"a": Calculating(payload(), payload(), calls=int(end == "model_calls"))},
            reconstruct=hang,
            control_timeout=0.02,
            budget=budget.get(end, {}),
        )
        await asyncio.wait_for(orch.execute([task("a", "t")]), 5)

    asyncio.run(scenario())
    assert cancelled == [True]  # the second one never started
    assert RECONSTRUCTION not in sink.types() and sink.types()[-1] == "run.completed"


def test_a_paused_run_gets_the_verdict_after_resume() -> None:
    sink = MemorySink()

    async def scenario() -> None:
        started, release = asyncio.Event(), asyncio.Event()

        async def reconstruct(calculation: SymbolicCalculationCompleted, _: UUID) -> Any:
            started.set()
            await release.wait()
            return verdict(calculation)

        orch = orchestrator(sink, {"a": Calculating(payload())}, reconstruct=reconstruct)
        running = asyncio.create_task(orch.execute([task("a", "t")]))
        await started.wait()
        await orch.control.pause()
        release.set()
        await asyncio.sleep(0.02)
        assert RECONSTRUCTION not in sink.types() and not running.done()
        await orch.control.resume()
        assert await asyncio.wait_for(running, 5) is RunStatus.COMPLETED

    asyncio.run(scenario())
    types = sink.types()
    assert types.index("run.resumed") < types.index(RECONSTRUCTION) < types.index("run.completed")
