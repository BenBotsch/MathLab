# ruff: noqa: RUF001  (Lean notation)

"""Computing agents and generators in runs started over ``POST /runs`` (F-07.20, F-07.22).

The run with real engines needs ``MATHLAB_TEST_SYMPY_IMAGE``, ``MATHLAB_TEST_SMT_IMAGE`` and
``MATHLAB_TEST_NUMERIC_IMAGE``.
"""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from mathlab.api.runs import (
    CONJECTURE_AGENT,
    COUNTEREXAMPLE_AGENT,
    EXPERIMENTAL_AGENT,
    SYMBOLIC_AGENT,
)
from mathlab.core.contracts import (
    EngineUnavailableError,
    RequestContext,
    SimulationRequest,
    SimulationResponse,
)
from mathlab.engines.smt_engine import SmtEngine, SmtStatus
from mathlab.engines.sympy_engine import SymPyEngine
from mathlab.golden import load_golden
from mathlab.model_adapter import FakeModelAdapter
from mathlab.refutation import Conjecture
from mathlab.simulation import NumericEngine
from mathlab.target_conjecture import conjecture_from_target
from test_api_runs import ODD_SUM, REPLIES, StoreWithRunIds
from test_computation_agents import NUMERIC, SMT, SYMPY, FakeCas, FakeNumeric, FakeSmt
from test_problem_runs import APPROVAL, Api
from test_tactic_generator import confirmed

COMPUTING = {SYMBOLIC_AGENT, EXPERIMENTAL_AGENT}
GENERATORS = {CONJECTURE_AGENT, COUNTEREXAMPLE_AGENT}
NO_VIOLATION = {"count": 2000, "violations": 0, "samples": [], "counterexamples": []}


def engines(
    status: SmtStatus = SmtStatus.UNSAT, numeric: Any = None, model: dict[str, Any] | None = None
) -> dict[str, Any]:
    return {
        "symbolic": (FakeCas(), FakeSmt(status, model)),
        "numeric": numeric or FakeNumeric(NO_VIOLATION),
    }


def golden_run(
    tmp_path: Path, task: str, **options: Any
) -> tuple[dict[str, Any], list[Any], dict[str, Any]]:
    """Run detail, events and start parameters of a golden run with a proof accepted at once."""
    store = StoreWithRunIds()
    extra = options.pop("body", {})
    replies = REPLIES.get(task, ["by ring"])
    with Api(tmp_path, store, model=lambda _: FakeModelAdapter(list(replies)), **options) as api:
        started = api.post("/runs", {"golden_task_id": task, **extra}, 202)
        detail = api.wait(started["run_id"])
    return detail, list(store.events), started


def of(events: list[Any], type_: str) -> list[Any]:
    return [e for e in events if e.type == type_]


def problem_run(tmp_path: Path, lean: str, **options: Any) -> tuple[list[Any], dict[str, Any]]:
    """Events and start parameters of a proposals-only run on an approved imported problem."""
    store = StoreWithRunIds()
    with Api(tmp_path, store, **options) as api:
        problem = api.imported(content=lean)
        api.review(problem, APPROVAL)
        started = api.start(problem, runtime_seconds=2)
        api.wait(started["run_id"])
    return list(store.events), started


def test_started_run_stores_one_result_of_each_agent(tmp_path: Path) -> None:
    detail, events, started = golden_run(tmp_path, "g01", **engines())
    assert detail["status"] == "COMPLETED"
    agents = [e.agent_id for e in of(events, "agent.started")]
    assert sorted(a for a in agents if a in COMPUTING) == sorted(COMPUTING)
    reported = {e.agent_id: e.payload["message"] for e in of(events, "agent.result.reported")}
    for agent in COMPUTING:
        assert reported[agent]["status"] == "SUCCESS" and reported[agent]["verification"] == {}
    [calculation] = of(events, "symbolic.calculation.completed")
    assert calculation.agent_id == SYMBOLIC_AGENT
    assert calculation.payload["formal_statement_id"] == started["statement_id"]
    [hypothesis] = [e for e in of(events, "hypothesis.created") if e.agent_id == EXPERIMENTAL_AGENT]
    assert hypothesis.payload["epistemic_level"] == "NUMERICALLY_SUPPORTED"
    assert hypothesis.payload["findings"]["formal_statement_id"] == started["statement_id"]
    # Only the checker's verdict on the search agent's proof verifies.
    assert len(of(events, "proof.step.verified")) == 1


@pytest.mark.parametrize(
    ("task", "options"),
    [("g01", {}), (ODD_SUM, engines())],
    ids=["without engines", "target outside the fragment"],
)
def test_run_starts_as_before(tmp_path: Path, task: str, options: dict[str, Any]) -> None:
    detail, events, _ = golden_run(tmp_path, task, **options)
    assert detail["status"] == "COMPLETED"
    assert [e.agent_id for e in of(events, "agent.started")] == ["search", "verification-agent"]
    assert not (COMPUTING | GENERATORS) & {e.agent_id for e in events}


@pytest.mark.parametrize(
    ("missing", "expected"),
    [
        ("symbolic", {EXPERIMENTAL_AGENT, CONJECTURE_AGENT}),
        ("numeric", {SYMBOLIC_AGENT, CONJECTURE_AGENT}),
    ],
)
def test_each_agent_needs_only_its_own_engines(
    tmp_path: Path, missing: str, expected: set[str]
) -> None:
    detail, events, _ = golden_run(tmp_path, "g01", **{**engines(), missing: None})
    assert detail["status"] == "COMPLETED"
    # The Counterexample Generator needs the SMT and the numeric engine, the Conjecture Generator
    # none; it runs only because some computing engine is configured (F-07.22).
    started = {e.agent_id for e in of(events, "agent.started")}
    assert (COMPUTING | GENERATORS) & started == expected


def test_unavailable_engine_does_not_fail_the_run(tmp_path: Path) -> None:
    broken = FakeNumeric(EngineUnavailableError("docker not found"))
    detail, events, _ = golden_run(tmp_path, "g01", **engines(numeric=broken))
    assert detail["status"] == "COMPLETED"
    failed = [e for e in of(events, "agent.status.changed") if e.payload["status"] == "FAILED"]
    # Both agents that use the numeric engine fail; the others and the search go on.
    assert {e.agent_id for e in failed} == {EXPERIMENTAL_AGENT, COUNTEREXAMPLE_AGENT}
    assert all("docker not found" in e.payload["reason"] for e in failed)
    assert of(events, "proof.completed")


class Hanging(FakeNumeric):
    async def simulate(self, request: SimulationRequest, ctx: RequestContext) -> SimulationResponse:
        await asyncio.Event().wait()
        raise AssertionError


def test_hanging_engine_does_not_use_up_the_time_of_the_run(tmp_path: Path) -> None:
    options = engines(numeric=Hanging(NO_VIOLATION))
    detail, events, _ = golden_run(tmp_path, "g01", body={"runtime_seconds": 2}, **options)
    assert detail["status"] == "COMPLETED"
    changed = {(e.payload["status"], e.agent_id) for e in of(events, "agent.status.changed")}
    assert {("CANCELLED", EXPERIMENTAL_AGENT), ("CANCELLED", COUNTEREXAMPLE_AGENT)} <= changed


def test_proposals_only_run_on_a_false_problem_reports_open_counterexamples(
    tmp_path: Path,
) -> None:
    events, started = problem_run(
        tmp_path,
        "theorem own (x : ℝ) (hx : 0 < x) : x ≤ x ^ 2",
        **engines(SmtStatus.SAT, model={"x": "1/2"}),
    )
    found = of(events, "counterexample.found")
    assert {e.agent_id for e in found} == COMPUTING | {COUNTEREXAMPLE_AGENT}
    assert all(e.payload["assignment"] == {"x": "1/2"} for e in found)
    assert all(e.payload["formal_statement_id"] == started["statement_id"] for e in found)
    assert not of(events, "counterexample.checked")
    reported = {e.agent_id: e.payload["message"] for e in of(events, "agent.result.reported")}
    assert reported[COUNTEREXAMPLE_AGENT]["status"] == "SUCCESS"
    # A counterexample is no verdict: the generator cannot verify anything (F-07.13).
    assert not of(events, "proof.step.verified")


def test_generators_store_the_result_of_one_task_each(tmp_path: Path) -> None:
    detail, events, _ = golden_run(tmp_path, "g03", **engines())
    assert detail["status"] == "COMPLETED"
    started = [e.agent_id for e in of(events, "agent.started") if e.agent_id in GENERATORS]
    assert sorted(started) == sorted(GENERATORS)
    reported = {e.agent_id: e.payload["message"] for e in of(events, "agent.result.reported")}
    # Nothing new survives for g03, and no counterexample exists: evidence is not a proof.
    for agent in GENERATORS:
        assert (
            reported[agent]["status"] == "PARTIAL_SUCCESS" and reported[agent]["verification"] == {}
        )
    assert not of(events, "counterexample.found")
    assert not [e for e in of(events, "hypothesis.created") if e.agent_id == CONJECTURE_AGENT]
    # The random points of the Counterexample Generator are stored as a simulation run.
    runs = [e for e in of(events, "simulation.run.completed") if e.agent_id == COUNTEREXAMPLE_AGENT]
    assert len(runs) == 1


def test_conjecture_generator_stores_rule_based_conjectures_without_a_model(
    tmp_path: Path,
) -> None:
    # The run has no model (proposals only), and the launcher builds the generator without one.
    events, started = problem_run(
        tmp_path, "theorem own (x : ℝ) (hx : 0 < x) : 0 ≤ x ^ 2", **engines()
    )
    reported = {e.agent_id: e.payload["message"] for e in of(events, "agent.result.reported")}
    assert reported[CONJECTURE_AGENT]["status"] == "SUCCESS"
    stored = [e for e in of(events, "hypothesis.created") if e.agent_id == CONJECTURE_AGENT]
    assert {e.payload["findings"]["rule"] for e in stored} == {
        "drop_hypothesis",
        "relax_hypothesis",
        "strengthen_claim",
    }
    for event in stored:
        assert event.payload["epistemic_level"] == "CONJECTURED"
        assert event.payload["findings"]["derived_from"] == started["statement_id"]
    assert not of(events, "proof.step.verified")
    assert reported[COUNTEREXAMPLE_AGENT]["status"] == "PARTIAL_SUCCESS"
    assert not of(events, "counterexample.found")


@pytest.mark.skipif(not (SYMPY and SMT and NUMERIC), reason="engine images not set")
def test_started_run_with_real_engines(tmp_path: Path) -> None:
    assert SYMPY and SMT and NUMERIC
    detail, events, _ = golden_run(
        tmp_path,
        "g03",
        symbolic=(SymPyEngine(SYMPY), SmtEngine(SMT)),
        numeric=NumericEngine(NUMERIC),
    )
    assert detail["status"] == "COMPLETED"
    [calculation] = of(events, "symbolic.calculation.completed")
    assert calculation.payload["result"] == "negation is unsat"
    [hypothesis] = [e for e in of(events, "hypothesis.created") if e.agent_id == EXPERIMENTAL_AGENT]
    assert hypothesis.payload["epistemic_level"] == "NUMERICALLY_SUPPORTED"


def conjecture(lean: str) -> Conjecture | None:
    return conjecture_from_target(confirmed(lean))


def test_target_becomes_the_same_conjecture() -> None:
    target = confirmed("theorem t (x y : ℚ) (hx : x ≠ 0) (h : 1 ≤ y) : ∀ z : ℚ, x / y = z ^ 2")
    assert conjecture_from_target(target) == Conjecture(
        statement_id=target.id,
        variables={"x": "rational", "y": "rational", "z": "rational"},
        hypotheses=("x != 0", "1 <= y"),
        claim="x / y == z ** 2",
    )


def test_supported_golden_tasks() -> None:
    supported = {t.id for t in load_golden().tasks if conjecture(t.lean_statement)}
    assert supported == {"g01", "g02", "g03", "g04", "g06", "g07", "g22"}


@pytest.mark.parametrize(
    "lean",
    [
        "theorem t (n : ℕ) : n - 1 ≤ n",
        "theorem t (x : ℝ) : 1 / 2 = 0",  # Lean reads the numerals as natural numbers
        "theorem t (x : ℝ) (h : 1 / 2 = 0) : x = 0",
        "theorem t (n : ℤ) : n / 2 ≤ n",
        "theorem t (n : ℤ) (x : ℝ) : n ≤ x",
        "theorem t : ∃ x : ℝ, x = 0",
        "theorem t (x : ℝ) : ∀ x : ℝ, x = 0",
        "theorem t (x y : ℝ) : x = y --x",
        "theorem t (x y : ℝ) : x = x /-y-/",
        "theorem t (x : ℝ) : 0 < x → 0 < x ^ 2",
        "theorem t (x y : ℝ) : x < y ∧ y < x",
        "theorem t (x y : ℝ) : 0 < x < y",
        "theorem t (x : ℝ) : x ^ 2 ^ 3 = x",
        "theorem t (x : ℝ) : (x : ℝ) = x",
        "theorem t (f : ℝ → ℝ) (x : ℝ) : f x = x",
        "theorem t {x : ℝ} : x = x",
        "theorem t (a b c d e : ℝ) : a + b + c + d + e = 0",
        "theorem t (x : ℝ) : x ^ 1000000000 = x",
        "theorem t (x : ℝ) : " + "(" * 480 + "x" + ")" * 480 + " = x",
        "theorem t (x : ℝ) : x = " + "x + " * 300 + "x",
    ],
)
def test_other_targets_give_no_conjecture(lean: str) -> None:
    assert conjecture(lean) is None
