# ruff: noqa: RUF001  (Lean notation)

"""Studies and calculations asked for in ``POST /runs`` (F-07.21), by MCP and CLI too (F-07.25)."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast, get_args

import pytest
from pydantic import TypeAdapter, ValidationError

from mathlab import mcp_server
from mathlab.agents.experimental_agent import SweepInput
from mathlab.agents.symbolic_agent import CalculationInput
from mathlab.api import create_app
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
from mathlab.cli import Client
from mathlab.core.contracts import (
    EngineUnavailableError,
    RequestContext,
    SimulationRequest,
    SimulationResponse,
)
from mathlab.engines.sympy_engine import OPERATIONS
from mathlab.model_adapter import FakeModelAdapter
from test_api_runs import ODD_SUM, StoreWithRunIds, system
from test_cli import call, serve
from test_computation_agents import FakeNumeric
from test_mcp_server import Session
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


# --- MCP and CLI (F-07.25) -----------------------------------------------------------------


@pytest.fixture
def url(tmp_path: Path) -> Iterator[str]:
    """A server without engine images."""
    _, bus, runs, commands, backend = system(tmp_path)
    yield from serve(create_app(backend, bus, commands, runs))


@pytest.fixture
def engine_url(tmp_path: Path) -> Iterator[str]:
    """A server with the symbolic and the numeric engine, so a run can carry out studies."""
    _, bus, runs, commands, backend = system(tmp_path, **engines(numeric=Studying()))
    yield from serve(create_app(backend, bus, commands, runs))


BAD_STUDY = {**CALCULATION, "expression": "__x__"}


def no_runs(url: str) -> bool:
    return not Client(url).get("/runs")["runs"]


def test_the_schema_of_start_run_describes_the_studies_of_the_api() -> None:
    tool = next(t for t in mcp_server.TOOLS if t["name"] == "start_run")
    studies = tool["inputSchema"]["properties"]["studies"]
    api = StartRunRequest.model_json_schema()["properties"]["studies"]
    assert studies["maxItems"] == api["maxItems"] == MAX_STUDIES
    shapes = {s["properties"]["study"]["const"]: s for s in studies["items"]["oneOf"]}
    models = (RootCountStudy, SignChangeStudy, CalculationStudy)
    assert set(shapes) == {m.model_json_schema()["properties"]["study"]["const"] for m in models}
    for model in models:
        schema = model.model_json_schema()
        shape = shapes[schema["properties"]["study"]["const"]]
        assert set(shape["properties"]) == set(schema["properties"])
        assert set(shape["required"]) == set(schema["required"])
        assert shape["additionalProperties"] is False
    operations = shapes["calculation"]["properties"]["operations"]["items"]["enum"]
    assert operations == list(get_args(Operation))


@pytest.mark.parametrize("studies", [[SIGN, CALCULATION], [CUBIC]], ids=["two", "sweep"])
def test_claude_code_starts_a_run_with_studies(
    engine_url: str, studies: list[dict[str, Any]]
) -> None:
    mcp = Session(engine_url)
    started = mcp.tool("start_run", golden_task_id=ODD_SUM, studies=studies)
    types = [e["type"] for e in mcp.finished(started["run_id"])]
    calculations = sum(s["study"] == "calculation" for s in studies)
    assert types.count("symbolic.calculation.completed") == calculations
    assert types.count("hypothesis.created") == len(studies) - calculations


@pytest.mark.parametrize("studies", ["x", [1], [[SIGN]]], ids=["text", "number", "list"])
def test_mcp_refuses_studies_of_the_wrong_type(url: str, studies: Any) -> None:
    params = {"name": "start_run", "arguments": {"golden_task_id": ODD_SUM, "studies": studies}}
    answer = Session(url).send("tools/call", params)
    assert answer["error"]["code"] == mcp_server.INVALID_PARAMS
    assert no_runs(url)


def test_the_server_refuses_a_bad_study_and_starts_no_run(engine_url: str) -> None:
    arguments = {"golden_task_id": ODD_SUM, "studies": [BAD_STUDY]}
    answer = Session(engine_url).send("tools/call", {"name": "start_run", "arguments": arguments})
    result = answer["result"]
    assert result["isError"] is True
    assert json.loads(result["content"][0]["text"])["status"] == 422
    assert no_runs(engine_url)


def test_a_server_without_the_engine_refuses_the_study(url: str) -> None:
    arguments = {"golden_task_id": ODD_SUM, "studies": [CALCULATION]}
    answer = Session(url).send("tools/call", {"name": "start_run", "arguments": arguments})
    result = answer["result"]
    assert result["isError"] is True
    assert json.loads(result["content"][0]["text"])["status"] == 503
    assert no_runs(url)


@pytest.mark.parametrize("via", ["json", "file"])
def test_cli_starts_a_run_with_studies(engine_url: str, tmp_path: Path, via: str) -> None:
    def argument(study: dict[str, Any]) -> str:
        if via == "json":
            return json.dumps(study)
        path = tmp_path / f"{study['study']}.json"
        path.write_text(json.dumps(study), encoding="utf-8")
        return f"@{path}"

    code, text = call(
        engine_url,
        "--json",
        "runs",
        "start",
        ODD_SUM,
        "--study",
        argument(SIGN),
        "--study",
        argument(CALCULATION),
    )
    assert code == 0, text
    types = [e["type"] for e in Session(engine_url).finished(json.loads(text)["run_id"])]
    assert types.count("symbolic.calculation.completed") == 1
    assert types.count("hypothesis.created") == 1


@pytest.mark.parametrize("study", ["{not json", "[1, 2]", "42", "@missing.json"])
def test_cli_refuses_a_study_it_cannot_read(
    url: str, study: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    study = study.replace("@", f"@{tmp_path}/")
    with pytest.raises(SystemExit) as refused:
        call(url, "runs", "start", ODD_SUM, "--study", study)
    assert refused.value.code == 2
    assert "--study" in capsys.readouterr().err
    assert no_runs(url)


@pytest.mark.parametrize(
    ("study", "error", "server"),
    [(BAD_STUDY, "VALIDATION_ERROR", "engine_url"), (CALCULATION, "UNAVAILABLE", "url")],
)
def test_cli_prints_the_refusal_of_the_server(
    study: dict[str, Any],
    error: str,
    server: str,
    request: pytest.FixtureRequest,
    capsys: pytest.CaptureFixture[str],
) -> None:
    address = request.getfixturevalue(server)
    code, _ = call(address, "runs", "start", ODD_SUM, "--study", json.dumps(study))
    assert code == 1
    assert f"error: {error}" in capsys.readouterr().err
    assert no_runs(address)
