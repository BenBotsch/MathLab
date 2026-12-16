# ruff: noqa: RUF001  (Lean notation)

"""Parameter studies and calculations asked for in ``POST /runs`` (F-07.21)."""

import json
from pathlib import Path
from typing import Any, cast, get_args

import pytest
from pydantic import TypeAdapter, ValidationError

from mathlab.api.runs import (
    CONJECTURE_AGENT,
    COUNTEREXAMPLE_AGENT,
    EXPERIMENTAL_AGENT,
    SYMBOLIC_AGENT,
    StartRunRequest,
)
from mathlab.api.studies import (
    MAX_STUDIES,
    AnyStudy,
    CalculationStudy,
    Operation,
    RootCountStudy,
    SignChangeStudy,
    Study,
    task_input,
)
from mathlab.core.contracts import (
    EngineUnavailableError,
    RequestContext,
    SimulationRequest,
    SimulationResponse,
)
from mathlab.engines.sympy_engine import OPERATIONS
from mathlab.experimental_agent import SweepInput
from mathlab.model_adapter import FakeModelAdapter
from mathlab.symbolic_agent import CalculationInput
from test_api_runs import ODD_SUM, StoreWithRunIds
from test_computation_agents import FakeNumeric
from test_problem_runs import Api
from test_run_computations import COMPUTING, NO_VIOLATION, engines, golden_run, of
from test_tactic_generator import confirmed

CUBIC = {
    "study": "root_count",
    "polynomial": "x^3 - a*x + 1",
    "coefficients": ["1", "0", "-a", "1"],
    "parameter": "a",
    "low": 0,
    "high": 4,
}
SIGN = {"study": "sign_changes", "expression": "x^2 - 2", "variable": "x", "low": 0, "high": 3}
CALCULATION = {"study": "calculation", "expression": "(x + 1)^2", "operations": ["expand"]}
STUDIES = [CUBIC, SIGN, CALCULATION]
ADAPTER: TypeAdapter[AnyStudy] = TypeAdapter(Study)


class Studying(FakeNumeric):
    """Finds a change of the root count and a sign change; any other experiment finds nothing."""

    def __init__(self) -> None:
        super().__init__(NO_VIOLATION)

    async def simulate(self, request: SimulationRequest, ctx: RequestContext) -> SimulationResponse:
        if request.experiment not in {"real_root_count", "scan"}:
            return await super().simulate(request, ctx)
        low, high = cast("list[float]", request.parameters["range"])
        mid, width = (low + high) / 2, (high - low) / 1000
        rows = [{"index": i, "point": {"v": v}, "value": 0} for i, v in enumerate((low, high))]
        between = [mid - width, mid + width]
        if request.experiment == "scan":
            return SimulationResponse(
                summary={"samples": rows, "sign_changes": [{"between": between}]}
            )
        transitions = [{"between": between, "from": 1, "to": 3}]
        return SimulationResponse(summary={"samples": rows, "transitions": transitions})


def start(tmp_path: Path, task: str, studies: list[Any], **options: Any) -> tuple[Any, Any]:
    return golden_run(tmp_path, task, body={"studies": studies}, **options)[:2]


# --- the request ---------------------------------------------------------------------------


@pytest.mark.parametrize(("study", "kind"), [(CUBIC, RootCountStudy), (SIGN, SignChangeStudy)])
def test_a_sweep_request_becomes_the_input_the_experimental_agent_takes(
    study: dict[str, Any], kind: type
) -> None:
    parsed = ADAPTER.validate_python(study)
    assert isinstance(parsed, kind)
    data = task_input(parsed, confirmed("theorem t (x : ℝ) : x = x"))
    sweep = SweepInput.model_validate(data)
    assert sweep.sweep.model_dump(mode="json") == study
    assert str(sweep.problem_id) == data["problem_id"]


def test_a_calculation_is_evidence_about_the_target_of_the_run_only() -> None:
    target = confirmed("theorem t (x : ℝ) : x = x")
    parsed = ADAPTER.validate_python(CALCULATION)
    assert isinstance(parsed, CalculationStudy)
    data = CalculationInput.model_validate(task_input(parsed, target))
    assert data.formal_statement_id == target.id
    assert data.operations == ("expand",) and data.expression == "(x + 1)^2"
    # The client cannot name another statement, a node or a level.
    for forbidden in ({"formal_statement_id": str(target.id)}, {"epistemic_level": "VERIFIED"}):
        with pytest.raises(ValidationError):
            ADAPTER.validate_python({**CALCULATION, **forbidden})


def test_the_operations_are_those_of_the_symbolic_engine() -> None:
    assert set(get_args(Operation)) == set(OPERATIONS)


BAD_STUDIES = {
    "unknown kind": {"study": "simulation", "expression": "x"},
    "no kind": {"expression": "x", "operations": ["expand"]},
    "unknown operation": {**CALCULATION, "operations": ["exec"]},
    "no operation": {**CALCULATION, "operations": []},
    "too many operations": {**CALCULATION, "operations": ["expand"] * 9},
    "quote": {**CALCULATION, "expression": "__import__('os')"},
    "double underscore": {**CALCULATION, "expression": "x.__class__"},
    "bracket": {**CALCULATION, "expression": "[x for x in y]"},
    "newline": {**CALCULATION, "expression": "x\nimport os"},
    "empty formula": {**CALCULATION, "expression": ""},
    "long formula": {**CALCULATION, "expression": "x+" * 300},
    "one coefficient": {**CUBIC, "coefficients": ["1"]},
    "too many coefficients": {**CUBIC, "coefficients": ["1"] * 17},
    "name with a space": {**CUBIC, "parameter": "a b"},
    "name with a digit first": {**SIGN, "variable": "1x"},
    "empty range": {**SIGN, "low": 2, "high": 2},
    "reversed range": {**SIGN, "low": 3, "high": 0},
    "not a number": {**SIGN, "low": float("nan")},
    "infinite range": {**SIGN, "high": float("inf")},
    "extra field": {**SIGN, "seed": 1},
}


@pytest.mark.parametrize("study", BAD_STUDIES.values(), ids=BAD_STUDIES.keys())
def test_a_bad_study_is_rejected(study: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        StartRunRequest.model_validate({"golden_task_id": "g01", "studies": [study]})


def test_a_request_takes_a_limited_number_of_studies() -> None:
    assert StartRunRequest.model_validate({"golden_task_id": "g01"}).studies == ()
    request = {"golden_task_id": "g01", "studies": [SIGN] * MAX_STUDIES}
    assert len(StartRunRequest.model_validate(request).studies) == MAX_STUDIES
    with pytest.raises(ValidationError):
        StartRunRequest.model_validate({**request, "studies": [SIGN] * (MAX_STUDIES + 1)})


def test_the_schema_of_the_request_documents_the_studies() -> None:
    schema = json.dumps(StartRunRequest.model_json_schema())
    for name in ("RootCountStudy", "SignChangeStudy", "CalculationStudy"):
        assert name in schema


# --- the run -------------------------------------------------------------------------------


def test_a_run_carries_out_the_requested_studies(tmp_path: Path) -> None:
    detail, events = start(tmp_path, "g01", STUDIES, **engines(numeric=Studying()))
    assert detail["status"] == "COMPLETED"
    reported = {
        e.payload["message"]["task_id"]: e.payload["message"]
        for e in of(events, "agent.result.reported")
    }
    for number in (1, 2, 3):
        study = reported[f"g01:study-{number}"]
        assert study["status"] == "SUCCESS" and study["verification"] == {}
    # The root count and the sign change are numerically supported hypotheses ...
    sweeps = [
        e
        for e in of(events, "hypothesis.created")
        if e.agent_id == EXPERIMENTAL_AGENT and "changes" in e.payload["statement"]
    ]
    assert {e.payload["epistemic_level"] for e in sweeps} == {"NUMERICALLY_SUPPORTED"}
    statements = " ".join(e.payload["statement"] for e in sweeps)
    assert "real roots of x^3 - a*x + 1 changes from 1 to 3" in statements
    assert "x^2 - 2 changes sign" in statements
    assert of(events, "simulation.run.completed")
    # ... and the calculation is symbolic evidence about the run's own target.
    [calculation] = [
        e for e in of(events, "symbolic.calculation.completed") if e.payload["operation"] != "smt"
    ]
    assert calculation.agent_id == SYMBOLIC_AGENT
    assert calculation.payload["expression"] == "(x + 1)^2"
    assert calculation.payload["formal_statement_id"] == detail["created"]["statement_id"]
    # Evidence is no proof: only the checker's verdict on the proposal verifies.
    assert len(of(events, "proof.step.verified")) == 1
    assert not of(events, "counterexample.found")


def test_a_run_without_studies_keeps_its_events(tmp_path: Path) -> None:
    def types(body: dict[str, Any]) -> list[str]:
        _, events, _ = golden_run(tmp_path, "g01", body=body, **engines())
        return sorted(e.type for e in events)

    assert types({"studies": []}) == types({})


def test_studies_run_on_a_target_outside_the_fragment_of_the_generators(tmp_path: Path) -> None:
    detail, events = start(tmp_path, ODD_SUM, [SIGN, CALCULATION], **engines(numeric=Studying()))
    assert detail["status"] == "COMPLETED"
    # The target has sums: the generators have no task, but the studies run on their own.
    started = [e.agent_id for e in of(events, "agent.started")]
    assert sorted(a for a in started if a in COMPUTING) == sorted(COMPUTING)
    assert CONJECTURE_AGENT not in started
    assert [e.agent_id for e in of(events, "symbolic.calculation.completed")] == [SYMBOLIC_AGENT]
    assert of(events, "hypothesis.created")


def test_a_failing_engine_fails_the_study_and_not_the_run(tmp_path: Path) -> None:
    broken = FakeNumeric(EngineUnavailableError("docker not found"))
    detail, events = start(tmp_path, "g01", [SIGN, CALCULATION], **engines(numeric=broken))
    assert detail["status"] == "COMPLETED"
    failed = [e for e in of(events, "agent.status.changed") if e.payload["status"] == "FAILED"]
    assert {e.agent_id for e in failed} == {EXPERIMENTAL_AGENT, COUNTEREXAMPLE_AGENT}
    assert of(events, "symbolic.calculation.completed")
    assert of(events, "proof.completed")


@pytest.mark.parametrize(
    ("missing", "study"), [("numeric", SIGN), ("numeric", CUBIC), ("symbolic", CALCULATION)]
)
def test_a_study_without_its_engine_is_refused_before_the_run_starts(
    tmp_path: Path, missing: str, study: dict[str, Any]
) -> None:
    store = StoreWithRunIds()
    options = {**engines(), missing: None}
    with Api(tmp_path, store, model=lambda _: FakeModelAdapter(["by ring"]), **options) as api:
        refused = api.post("/runs", {"golden_task_id": "g01", "studies": [study]}, 503)
    assert refused["error"] == "UNAVAILABLE"
    assert "needs the" in refused["message"]
    assert not store.events


@pytest.mark.parametrize("options", [{}, engines()], ids=["no engines", "engines"])
def test_a_bad_study_in_a_request_is_a_validation_error_and_writes_nothing(
    tmp_path: Path, options: dict[str, Any]
) -> None:
    store = StoreWithRunIds()
    with Api(tmp_path, store, **options) as api:
        refused = api.post(
            "/runs",
            {"golden_task_id": "g01", "studies": [{**CALCULATION, "expression": "__x__"}]},
            422,
        )
    assert refused["error"] == "VALIDATION_ERROR"
    assert not store.events


def test_the_studies_do_not_change_the_model_calls_of_the_run(tmp_path: Path) -> None:
    detail, _ = start(tmp_path, "g01", STUDIES, **engines(numeric=Studying()))
    # The search keeps its 4 calls, the check one more and the Conjecture Generator one.
    assert detail["created"]["max_model_calls"] == 6
