# ruff: noqa: RUF001  (Lean notation)

"""Refutation workflows as runs on an imported statement (F-22.12).

The end-to-end test needs ``MATHLAB_TEST_SMT_IMAGE``, ``MATHLAB_TEST_NUMERIC_IMAGE`` and
``MATHLAB_TEST_LEAN_IMAGE``.
"""

from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from mathlab.core.contracts import (
    EngineFailureError,
    FailureCode,
    RequestContext,
    SimulationRequest,
    SimulationResponse,
)
from mathlab.core.event import EventEnvelope
from mathlab.core.workflow import Workflow
from mathlab.engines.smt_engine import SmtEngine, SmtRequest, SmtResult
from mathlab.orchestrator import AgentContext, AgentQuotaExceededError, AgentTask
from mathlab.permissions import tool_rights
from mathlab.simulation import NumericEngine
from mathlab.storage.workflows import InMemoryWorkflowStore
from mathlab.workflow_binding import Binding, UnboundStepError, require_bound
from mathlab.workflow_refutation import CheckAgent, FormalizeAgent
from mathlab.workflows import standard_workflows
from test_api_runs import ODD_SUM, StoreWithRunIds
from test_problem_runs import APPROVAL, Api
from test_refutation import LEAN, NUMERIC, SMT, FakeNumeric, FakeSmt
from test_tactic_generator import NOW
from test_workflow_runs import Counting, of_type

FALSE = "theorem own (x : ℝ) (h : x > 0) : x ^ 2 > x"
TRUE = "theorem own (x : ℝ) : x ^ 2 ≥ 0"
FAR = "theorem own (x : ℝ) : x ≠ 12345"
"""False only at a value no special case and no random point hits."""


class NoViolations(FakeNumeric):
    async def simulate(self, request: SimulationRequest, ctx: RequestContext) -> SimulationResponse:
        return SimulationResponse(summary={"samples": [], "counterexamples": []})


class BrokenNumeric(FakeNumeric):
    async def simulate(self, request: SimulationRequest, ctx: RequestContext) -> SimulationResponse:
        raise EngineFailureError("sandbox failed", FailureCode.RESOURCE_EXHAUSTION)


class SameModel(FakeSmt):
    """Answers every script with the same model."""

    async def check(self, request: SmtRequest, ctx: RequestContext) -> SmtResult:
        self.scripts.clear()
        return await super().check(request, ctx)


def engines(numeric: Any = None, model: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"symbolic": (None, SameModel(model)), "numeric": numeric or FakeNumeric()}


def refutation(
    tmp_path: Path, statement: str, **options: Any
) -> tuple[dict[str, Any], list[EventEnvelope]]:
    """A run of workflow E on ``statement`` after its import and review."""
    store = StoreWithRunIds()
    with Api(tmp_path, store, **{**engines(), **options}) as api:
        problem_id = api.imported(content=statement)
        api.review(problem_id, APPROVAL)
        body = {"workflow": "refutation", "problem_id": problem_id}
        run_id = api.post("/workflow-runs", body, 202)["run_id"]
        detail = api.wait(run_id)
    return detail, store.read(UUID(run_id))


def payloads(events: list[EventEnvelope], type_: str) -> list[Any]:
    return [e.payload for e in of_type(events, type_)]


def outcome(events: list[EventEnvelope]) -> tuple[Any, Any]:
    [finished] = of_type(events, "workflow.run.finished")
    return finished.payload["outcome"], finished.payload["step"]


def results(events: list[EventEnvelope]) -> list[tuple[Any, Any]]:
    return [
        (e.payload["step"], e.payload["result"]) for e in of_type(events, "workflow.step.finished")
    ]


def test_checked_counterexample_refutes_the_statement(tmp_path: Path) -> None:
    detail, events = refutation(tmp_path, FALSE)

    assert detail["status"] == "COMPLETED"
    assert outcome(events) == ("REFUTED", "refuted")
    assert results(events) == [
        ("formalize", "SUCCEEDED"),
        ("test_cases", "SUCCEEDED"),
        ("check_counterexample", "SUCCEEDED"),
        ("restrict", "SUCCEEDED"),
    ]
    created, restricted = payloads(events, "hypothesis.created")
    statement_id = detail["created"]["statement_id"]
    assert created["hypothesis_id"] == statement_id
    assert created["epistemic_level"] == "CONJECTURED"
    [formalized] = payloads(events, "hypothesis.formalized")
    assert formalized["domains"] == [{"symbol": "x", "domain": "real", "condition": None}]
    assert formalized["preconditions"] == ["x > 0"]

    [checked] = of_type(events, "counterexample.checked")
    found = {e.payload["counterexample_id"] for e in of_type(events, "counterexample.found")}
    assert checked.payload["counterexample_id"] in found
    assert checked.payload["verification_status"] == "VERIFIED" and checked.payload["artifact"]
    [changed] = of_type(events, "hypothesis.level.changed")
    assert changed.payload["hypothesis_id"] == statement_id
    assert changed.payload["to_level"] == "REFUTED"
    for name in ("counterexample_id", "verification_result_id"):
        assert changed.payload[name] == checked.payload[name]
    assert events.index(checked) < events.index(changed)

    # The special case x = 1 is the largest violation.
    assert restricted["findings"]["hypotheses"] == ["x > 1"]
    assert restricted["findings"]["restricts"] == statement_id
    assert restricted["epistemic_level"] == "CONJECTURED"
    # A refutation proves the negation, never the target.
    assert not of_type(events, "proof.completed")
    [message] = [
        p["message"]
        for p in payloads(events, "agent.result.reported")
        if p["message"]["verification"]
    ]
    assert message["verification"] == {"counterexample": "VERIFIED"}


def test_rejected_witness_never_refutes(tmp_path: Path) -> None:
    detail, events = refutation(tmp_path, FALSE, checker=Counting(reject_after=0))

    assert detail["status"] == "COMPLETED"
    assert outcome(events) == ("FAILURE", "open")
    assert len(of_type(events, "counterexample.found")) == 2
    assert not of_type(events, "counterexample.checked")
    assert not of_type(events, "hypothesis.level.changed")
    assert ("restrict", "SUCCEEDED") not in results(events)


def test_true_statement_stays_open(tmp_path: Path) -> None:
    detail, events = refutation(tmp_path, TRUE, numeric=NoViolations())

    assert detail["status"] == "COMPLETED"
    assert outcome(events) == ("FAILURE", "open")
    assert results(events) == [
        ("formalize", "SUCCEEDED"),
        ("test_cases", "FAILED"),
        ("solve", "FAILED"),
    ]
    assert not of_type(events, "counterexample.found")
    assert not of_type(events, "hypothesis.level.changed")


def test_solver_finds_what_the_cases_miss(tmp_path: Path) -> None:
    options = engines(NoViolations(), {"x": "12345"})
    _, events = refutation(tmp_path, FAR, **options)

    assert outcome(events) == ("REFUTED", "refuted")
    assert results(events)[1:] == [
        ("test_cases", "FAILED"),
        ("solve", "SUCCEEDED"),
        ("check_counterexample", "SUCCEEDED"),
        ("restrict", "FAILED"),  # without a lower bound there is nothing to raise
    ]
    [found] = payloads(events, "counterexample.found")
    assert found["assignment"] == {"x": 12345}
    assert len(of_type(events, "hypothesis.created")) == 1


def test_a_known_model_is_not_checked_twice(tmp_path: Path) -> None:
    checker = Counting(reject_after=0)
    options = engines(NoViolations(), {"x": "12345"})
    _, events = refutation(tmp_path, FAR, checker=checker, **options)

    assert outcome(events) == ("FAILURE", "open")
    assert len(of_type(events, "counterexample.found")) == 1
    assert sum("12345" in proof for proof in checker.proofs) == 1


def test_failed_simulation_keeps_the_exact_cases(tmp_path: Path) -> None:
    _, events = refutation(tmp_path, FALSE, numeric=BrokenNumeric())

    assert outcome(events) == ("REFUTED", "refuted")
    assert not of_type(events, "simulation.completed")


def test_statement_outside_the_fragment_stays_open(tmp_path: Path) -> None:
    detail, events = refutation(tmp_path, "theorem own (n : Nat) : n + 0 = n")

    assert detail["status"] == "COMPLETED"
    assert outcome(events) == ("FAILURE", "open")
    assert results(events) == [("formalize", "FAILED")]
    assert not of_type(events, "hypothesis.created")


@pytest.mark.parametrize(
    "statement",
    [
        "theorem own (h : x + 1 = 0) (x : ℤ) : x ≠ -1",
        "theorem own (h : x + 1 = 0) : ∀ x : ℤ, x ≠ -1",
    ],
)
def test_a_name_used_before_its_binder_is_not_refuted(tmp_path: Path, statement: str) -> None:
    # Lean binds the x of h automatically as another variable, so the statement is true.
    _, events = refutation(tmp_path, statement)

    assert outcome(events) == ("FAILURE", "open")
    assert results(events) == [("formalize", "FAILED")]


def test_a_bound_too_large_for_floats_keeps_the_exact_cases(tmp_path: Path) -> None:
    _, events = refutation(tmp_path, f"theorem own (x : ℝ) (h : x > {'9' * 400}) : x < 0")

    assert outcome(events) == ("REFUTED", "refuted")


@pytest.mark.parametrize(
    "bounds",
    [
        "(h1 : x > 0) (h2 : x < 3)",  # false on the narrow range 5/2 < x < 3 as well
        "(h1 : x > 0) (h2 : x ≤ 1)",  # nothing is left above the violation x = 1
    ],
)
def test_a_false_or_empty_restriction_is_dropped(tmp_path: Path, bounds: str) -> None:
    _, events = refutation(tmp_path, f"theorem own (x : ℝ) {bounds} : x ^ 2 > 100")

    assert outcome(events) == ("REFUTED", "refuted")
    assert results(events)[-1] == ("restrict", "FAILED")
    assert len(of_type(events, "hypothesis.created")) == 1


@pytest.mark.parametrize("agent", [FormalizeAgent, CheckAgent])
def test_stopped_agent_fails_its_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, agent: type
) -> None:
    async def stopped(self: Any, task: AgentTask, ctx: AgentContext) -> Any:
        raise AgentQuotaExceededError("quota used")

    monkeypatch.setattr(agent, "run", stopped)
    detail, events = refutation(tmp_path, FALSE)

    assert detail["status"] == "COMPLETED"
    assert outcome(events) == ("FAILURE", "open")
    assert not of_type(events, "hypothesis.level.changed")


def test_crashed_check_ends_the_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def crash(self: Any, task: AgentTask, ctx: AgentContext) -> Any:
        raise RuntimeError("checker down")

    monkeypatch.setattr(CheckAgent, "run", crash)
    detail, events = refutation(tmp_path, FALSE)

    assert detail["status"] == "FAILED"
    [finished] = of_type(events, "workflow.run.finished")
    assert finished.payload["reason"] == "ABORTED"
    assert not of_type(events, "hypothesis.level.changed")


@pytest.mark.parametrize(
    ("body", "options", "status", "message"),
    [
        ({"proof": "by simp"}, engines(), 409, "refutes a statement"),
        ({}, {}, 503, "engine images"),
        ({}, {**engines(), "numeric": None}, 503, "engine images"),
        ({"workflow": "from-statement"}, engines(), 409, "conjecture"),
    ],
)
def test_refused_start_writes_no_event(
    tmp_path: Path, body: dict[str, Any], options: dict[str, Any], status: int, message: str
) -> None:
    store = StoreWithRunIds()
    workflows = InMemoryWorkflowStore(tool_rights())
    standard = standard_workflows()["refutation"]
    workflows.save("refutation", standard, NOW)
    start = {"start": {"input": "CONFIRMED_STATEMENT"}}
    workflows.save("from-statement", changed(standard, **start), NOW)
    with Api(tmp_path, store, workflows=workflows, **options) as api:
        request = {"workflow": "refutation", "golden_task_id": ODD_SUM} | body
        error = api.post("/workflow-runs", request, status)
    assert message in str(error)
    assert store.events == []


def changed(workflow: Workflow, **changes: Any) -> Workflow:
    return Workflow.model_validate(workflow.model_dump(mode="json") | changes)


def with_step(name: str, **changes: Any) -> Workflow:
    data = standard_workflows()["refutation"].model_dump(mode="json")
    for step in data["steps"]:
        if step["id"] == name:
            step.update(changes)
    return Workflow.model_validate(data)


def test_the_standard_workflow_is_bound() -> None:
    assert require_bound(standard_workflows()["refutation"]) is Binding.REFUTATION


@pytest.mark.parametrize(
    ("step", "changes", "message"),
    [
        ("formalize", {"tools": ["lean.verify"]}, "other tools"),
        ("solve", {"tools": []}, "other tools"),
        ("solve", {"parallel": 2}, "parallel"),
        ("restrict", {"quota": {"max_model_calls": 1}}, "model, quota or methods"),
        ("test_cases", {"role": "PROOF"}, "cannot be executed"),
        (
            "check_counterexample",
            {"checks": ["COUNTEREXAMPLE", "KERNEL_VERIFICATION"]},
            "cannot be executed",
        ),
    ],
)
def test_other_shapes_are_refused(step: str, changes: dict[str, Any], message: str) -> None:
    with pytest.raises(UnboundStepError, match=message):
        require_bound(with_step(step, **changes))


@pytest.mark.skipif(
    None in (SMT, NUMERIC, LEAN), reason="SMT, numeric and Lean test images not all set"
)
@pytest.mark.parametrize(
    ("statement", "expected"),
    [(FALSE, ("REFUTED", "refuted")), (FAR, ("REFUTED", "refuted")), (TRUE, ("FAILURE", "open"))],
)
def test_refutation_with_real_tools(
    tmp_path: Path, statement: str, expected: tuple[str, str]
) -> None:
    assert SMT is not None and NUMERIC is not None and LEAN is not None
    detail, events = refutation(
        tmp_path,
        statement,
        lean_image=LEAN,
        symbolic=(None, SmtEngine(SMT)),
        numeric=NumericEngine(NUMERIC),
    )
    assert detail["status"] == "COMPLETED"
    assert outcome(events) == expected
    assert len(of_type(events, "counterexample.checked")) == (expected[0] == "REFUTED")
