"""Export and exact reproduction of counterexamples (UI §11.2; F-21.10).

The Lean test needs ``MATHLAB_TEST_LEAN_IMAGE``.
"""

import json
from collections.abc import Iterator
from fractions import Fraction
from io import BytesIO, TextIOWrapper
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from mathlab import cli
from mathlab.api import API_PREFIX, create_app
from mathlab.api.read import ReadBackend
from mathlab.core.provenance import SourceKind, SourceRef
from mathlab.counterexample_export import (
    MAX_FILE_BYTES,
    CounterexampleExport,
    NotReproducibleError,
    UnknownCounterexampleError,
    export_counterexample,
    reproduce,
)
from mathlab.engines.lean_check import DEFAULT_LIMITS, run_check
from mathlab.refutation import Candidate, Conjecture, counterexample_found
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.snapshots import InMemorySnapshotStore
from mathlab.testing.events import Log
from test_api_read import MemoryEventLog
from test_cli import serve
from test_refutation import LEAN, FakeNumeric
from test_workflow_refutation import FALSE, engines, refutation

STATEMENT = UUID(int=7)
CONJECTURE = Conjecture(
    statement_id=STATEMENT,
    variables={"y": "real", "x": "real"},
    hypotheses=("x > 0", "y >= x"),
    claim="x**2 + y > 2*x",
)
SOLVER = SourceRef(kind=SourceKind.SYMBOLIC_ENGINE, identifier="z3@4.15")


def recorded(log: Log, source: SourceRef = SOLVER) -> UUID:
    values = {"x": Fraction(1, 2), "y": Fraction(1, 2)}
    found = counterexample_found(CONJECTURE, Candidate(values, source, "smt"))
    log.add("counterexample.found", found.model_dump(mode="json"))
    return found.counterexample_id


def exported() -> CounterexampleExport:
    log = Log()
    return export_counterexample(log.events, recorded(log))


def changed(export: CounterexampleExport, **conditions: Any) -> CounterexampleExport:
    """``export`` as a file whose conditions or assignment someone edited."""
    data = export.model_dump(mode="json")
    if "assignment" in conditions:
        data["assignment"] = conditions.pop("assignment")
    data["conditions"].update(conditions)
    return CounterexampleExport.model_validate_json(json.dumps(data))


def test_an_exported_file_is_enough_to_reproduce_the_violation() -> None:
    file = exported().model_dump_json()
    result = reproduce(CounterexampleExport.model_validate_json(file))
    assert result.reproduced
    assert result.assignment == {"y": "1/2", "x": "1/2"}
    assert [(h.relation, h.left, h.right, h.holds) for h in result.hypotheses] == [
        ("x > 0", "1/2", "0", True),
        ("y >= x", "1/2", "1/2", True),
    ]
    claim = result.claim
    assert (claim.left, claim.right, claim.holds) == ("3/4", "1", False)


def test_the_file_keeps_the_conditions_and_the_order_of_the_variables() -> None:
    export = exported()
    assert [(v.symbol, v.domain) for v in export.conditions.variables] == [
        ("y", "real"),
        ("x", "real"),
    ]
    assert export.conditions.hypotheses == CONJECTURE.hypotheses
    assert export.conditions.claim == CONJECTURE.claim
    assert export.formal_statement_id == STATEMENT and export.source == SOLVER
    assert export.check.status.value == "OPEN" and export.simulation is None


@pytest.mark.parametrize(
    "assignment",
    [
        pytest.param({"x": 3, "y": 3}, id="claim-holds"),
        pytest.param({"x": "-1/2", "y": 0}, id="hypothesis-violated"),
    ],
)
def test_an_assignment_that_violates_nothing_is_not_reproduced(assignment: dict[str, Any]) -> None:
    assert not reproduce(changed(exported(), assignment=assignment)).reproduced


def test_division_by_zero_is_undefined_and_no_violation() -> None:
    result = reproduce(changed(exported(), claim="1/(x - 1/2) > 0"))
    assert not result.reproduced
    assert (result.claim.left, result.claim.holds) == (None, None)


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param({"assignment": {"x": 1}}, id="missing-value"),
        pytest.param({"assignment": {"x": 1, "y": 1, "z": 1}}, id="unknown-variable"),
        pytest.param({"assignment": {"x": 0.5, "y": 1}}, id="float"),
        pytest.param({"assignment": {"x": True, "y": 1}}, id="boolean"),
        pytest.param({"assignment": {"x": "1e999999999", "y": 1}}, id="exponent-notation"),
        pytest.param({"assignment": {"x": "1/0", "y": 1}}, id="zero-denominator"),
        pytest.param({"assignment": {"x": "1" * 1001, "y": 1}}, id="long-value"),
        pytest.param({"claim": "x**999999999 > 0"}, id="huge-power"),
        pytest.param({"claim": "((x**9999)**9999)**9999 > 0"}, id="nested-powers"),
        pytest.param({"claim": f"x**{'9' * 5000} > 0"}, id="endless-exponent"),
        pytest.param({"claim": "(" * 5000 + "x" + ")" * 5000 + " > 0"}, id="deep-nesting"),
        pytest.param({"claim": "x" + " " * 200_000 + "x"}, id="long-relation"),
        pytest.param({"hypotheses": ["x > 0"] * 20_000}, id="many-hypotheses"),
        pytest.param(
            {"variables": [{"symbol": f"v{i}", "domain": "real"} for i in range(20_000)]},
            id="many-variables",
        ),
        pytest.param({"claim": "exp(x) > 0"}, id="function"),
        pytest.param({"claim": "z > 0"}, id="undeclared"),
        pytest.param({"claim": "x"}, id="no-relation"),
        pytest.param(
            {
                "variables": [
                    {"symbol": "x", "domain": "real"},
                    {"symbol": "x", "domain": "real"},
                    {"symbol": "y", "domain": "real"},
                ]
            },
            id="declared-twice",
        ),
        pytest.param(
            {
                "variables": [
                    {"symbol": "x", "domain": "integer"},
                    {"symbol": "y", "domain": "integer"},
                ]
            },
            id="fraction-for-an-integer",
        ),
    ],
)
def test_a_file_that_cannot_be_computed_is_refused(edit: dict[str, Any]) -> None:
    with pytest.raises(NotReproducibleError):
        reproduce(changed(exported(), **edit))


def test_the_check_and_the_refuted_hypothesis_are_part_of_the_file() -> None:
    log, result, hypothesis = Log(), uuid4(), uuid4()
    found = recorded(log)
    archive = "sha256:" + "b" * 64
    log.add(
        "hypothesis.formalized",
        {
            "hypothesis_id": str(hypothesis),
            "formal_statement_id": str(STATEMENT),
            "lean_code": "theorem t : True",
        },
    )
    log.add(
        "counterexample.checked",
        {
            "counterexample_id": str(found),
            "verification_status": "VERIFIED",
            "verification_result_id": str(result),
            "artifact": archive,
        },
    )
    export = export_counterexample(log.events, found)
    assert export.hypothesis_id == hypothesis
    assert export.check.model_dump(mode="json") == {
        "status": "VERIFIED",
        "verification_result_id": str(result),
        "artifact": archive,
    }


def test_a_sampled_counterexample_names_the_settings_of_its_simulation() -> None:
    log, simulation = Log(), uuid4()
    for run_id in (uuid4(), simulation):
        log.add(
            "simulation.run.completed",
            {
                "simulation_run_id": str(run_id),
                "experiment": "sample",
                "parameters": {"expression": "x"},
                "seed": 11,
                "precision": "float64",
                "tolerance": 0.0,
                "tool_version": "numpy@2.3.4",
                "findings": {"violations": 3},
            },
        )
    source = SourceRef(kind=SourceKind.SIMULATION, identifier=f"numpy@2.3.4#{simulation}")
    export = export_counterexample(log.events, recorded(log, source=source))
    assert export.simulation is not None
    assert export.simulation.simulation_run_id == simulation
    assert (export.simulation.seed, export.simulation.findings) == (11, {})


def old_counterexample(log: Log) -> UUID:
    """A counterexample as it was recorded before F-21.10."""
    found = uuid4()
    log.add(
        "counterexample.found",
        {"counterexample_id": str(found), "formal_statement_id": str(STATEMENT)},
    )
    return found


def test_without_recorded_conditions_there_is_no_export() -> None:
    log = Log()
    found = old_counterexample(log)
    with pytest.raises(NotReproducibleError, match="without its conditions"):
        export_counterexample(log.events, found)
    with pytest.raises(UnknownCounterexampleError):
        export_counterexample(log.events, uuid4())


def test_every_counterexample_of_a_refutation_run_is_reproducible(tmp_path: Path) -> None:
    _, events = refutation(tmp_path, FALSE, **engines(FakeNumeric(), {"x": "1/2"}))
    found = [e.payload["counterexample_id"] for e in events if e.type == "counterexample.found"]
    assert found
    created = next(e for e in events if e.type == "hypothesis.created")
    for counterexample_id in found:
        export = export_counterexample(events, UUID(str(counterexample_id)))
        assert reproduce(export).reproduced
        assert str(export.hypothesis_id) == created.payload["hypothesis_id"]


@pytest.mark.skipif(LEAN is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_lean_accepts_the_exported_source() -> None:
    assert LEAN is not None
    source = exported().lean.source
    assert run_check(LEAN, source, DEFAULT_LIMITS).exit_code == 0
    assert run_check(LEAN, source.replace("(1 / 2)", "(3)"), DEFAULT_LIMITS).exit_code != 0


# --- API and command line -----------------------------------------------------------------------


def backend(log: Log, tmp_path: Path) -> ReadBackend:
    return ReadBackend(
        events=MemoryEventLog([log]),
        snapshots=InMemorySnapshotStore(),
        artifacts=FileSystemArtifactStore(tmp_path / "artifacts"),
    )


def started() -> Log:
    log = Log()
    log.add("problem.created", {"problem_id": str(uuid4()), "title": "False statement"})
    return log


def test_the_api_answers_with_a_file(tmp_path: Path) -> None:
    log = started()
    found, old = recorded(log), old_counterexample(log)
    client = TestClient(create_app(backend(log, tmp_path)))

    def get(run_id: UUID, counterexample_id: UUID) -> Any:
        return client.get(f"{API_PREFIX}/runs/{run_id}/counterexamples/{counterexample_id}/export")

    answer = get(log.run_id, found)
    assert answer.status_code == 200
    assert f'filename="counterexample-{found}.json"' in answer.headers["content-disposition"]
    assert reproduce(CounterexampleExport.model_validate_json(answer.content)).reproduced
    assert get(log.run_id, old).status_code == 409
    assert get(log.run_id, uuid4()).status_code == 404
    assert get(uuid4(), found).status_code == 404


@pytest.fixture
def served(tmp_path: Path) -> Iterator[tuple[str, Log, UUID]]:
    log = started()
    found = recorded(log)
    for url in serve(create_app(backend(log, tmp_path))):
        yield url, log, found


def test_the_command_line_exports_and_reproduces(
    served: tuple[str, Log, UUID],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    url, log, found = served
    file = tmp_path / "found.json"
    ids = (str(log.run_id), str(found))
    assert cli.main(["--url", url, "counterexamples", "export", *ids, "-o", str(file)], env={}) == 0

    def again(*flags: str) -> tuple[int, str]:
        # No server listens there: the reproduction must not need one.
        # A console of code page 1252 must be able to print the answer.
        raw = BytesIO()
        out = TextIOWrapper(raw, encoding="cp1252")
        argv = ["--url", "http://127.0.0.1:9", *flags, "counterexamples", "reproduce", str(file)]
        code = cli.main(argv, env={}, out=out)
        out.flush()
        return code, raw.getvalue().decode("cp1252")

    code, text = again()
    assert code == 0
    assert "x = 1/2 (real)" in text and "claim x**2 + y > 2*x: violated (left 3/4, right 1)" in text
    assert "formal check recorded in the file: OPEN; not repeated here" in text
    code, text = again("--json")
    assert code == 0 and json.loads(text)["reproduced"] is True

    data = json.loads(file.read_bytes())
    data["assignment"]["x"] = "1/4"
    data["assignment"]["y"] = 5
    file.write_text(json.dumps(data), encoding="utf-8")
    code, text = again()
    assert code == 1 and "not reproduced" in text

    file.write_bytes(b" " * (MAX_FILE_BYTES + 1))
    assert again()[0] == 2
    assert "more than" in capsys.readouterr().err

    file.write_text("{}", encoding="utf-8")
    assert again()[0] == 2
    file.unlink()
    assert again()[0] == 2
    assert "no reproducible counterexample" in capsys.readouterr().err
