"""Claude Code operates MathLab over MCP and the CLI (F-07.16).

The MCP server talks to a real uvicorn server, as the CLI tests do. The checker is the fake of
the golden-suite tests: it accepts every proof except ``sorry``.
"""

import io
import json
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from mathlab import cli, mcp_server
from mathlab.api import API_PREFIX, create_app
from mathlab.api.runs import PROPOSAL_TIMEOUT_SECONDS
from mathlab.cli import ApiError, Client
from mathlab.problems.problem_import import PROBLEM_STREAM_ID
from test_api_runs import ODD_SUM, system
from test_cli import STALLS, call, serve, stalling_server


@pytest.fixture
def url(tmp_path: Path) -> Iterator[str]:
    _, bus, runs, commands, backend = system(tmp_path)
    yield from serve(create_app(backend, bus, commands, runs))


class Session:
    """Sends JSON-RPC messages through ``mcp_server.serve`` as Claude Code would."""

    def __init__(self, url: str) -> None:
        self._client = Client(url)
        self._next = 0

    def send(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._next += 1
        message = {"jsonrpc": "2.0", "id": self._next, "method": method, "params": params or {}}
        out = io.StringIO()
        mcp_server.serve(self._client, io.StringIO(json.dumps(message) + "\n"), out)
        answer: dict[str, Any] = json.loads(out.getvalue())
        assert answer["id"] == self._next
        return answer

    def tool(self, name: str, **arguments: Any) -> Any:
        result = self.send("tools/call", {"name": name, "arguments": arguments})["result"]
        assert result["isError"] is False, result
        return json.loads(result["content"][0]["text"])

    def finished(self, run_id: str) -> list[dict[str, Any]]:
        deadline = time.monotonic() + 30
        while True:
            events: list[dict[str, Any]] = self.tool("read_events", run_id=run_id)
            if events and events[-1]["type"] == "run.completed":
                return events
            assert time.monotonic() < deadline, "run did not end"
            time.sleep(0.05)


def test_claude_code_starts_a_run_and_reads_its_events(url: str) -> None:
    mcp = Session(url)
    init = mcp.send("initialize", {"protocolVersion": mcp_server.PROTOCOL_VERSION})["result"]
    assert init["serverInfo"]["name"] == "mathlab" and "tools" in init["capabilities"]
    names = {t["name"] for t in mcp.send("tools/list")["result"]["tools"]}
    assert names == {
        "start_run",
        "get_run",
        "read_events",
        "propose_proof",
        "import_problem",
        "import_source",
        "read_source",
        "import_section",
    }

    started = mcp.tool("start_run", golden_task_id=ODD_SUM)
    events = mcp.finished(started["run_id"])
    assert events[0]["type"] == "run.created"
    later = mcp.tool("read_events", run_id=started["run_id"], after_sequence=1)
    assert [e["sequence"] for e in later] == [e["sequence"] for e in events[1:]]
    assert mcp.tool("get_run", run_id=started["run_id"])["status"] == "COMPLETED"


@pytest.mark.parametrize(("proof", "status"), [("by omega", "VERIFIED"), ("by sorry", "REJECTED")])
def test_proposal_is_recorded_as_claude_code_and_judged_by_the_backend(
    url: str, proof: str, status: str
) -> None:
    mcp = Session(url)
    run_id = mcp.tool("start_run", golden_task_id=ODD_SUM)["run_id"]
    before = mcp.finished(run_id)
    verdict = mcp.tool("propose_proof", run_id=run_id, proof=proof)
    assert verdict["status"] == status

    new = mcp.tool("read_events", run_id=run_id, after_sequence=before[-1]["sequence"])
    proposed, judged, *completed = new
    assert proposed["type"] == "proof.step.proposed"
    assert proposed["agent_id"] == "claude-code"
    assert proposed["payload"]["tactic"] == proof
    assert proposed["payload"]["step_id"] == verdict["step_id"]
    assert judged["type"] == verdict["event_type"]
    assert judged["agent_id"] == "verification-backend"
    assert judged["payload"]["step_id"] == verdict["step_id"]
    expected = "proof.step.verified" if status == "VERIFIED" else "proof.step.rejected"
    assert judged["type"] == expected
    # Only an accepted proof completes the attempt (F-04.19).
    assert [(e["type"], e["agent_id"]) for e in completed] == (
        [("proof.completed", "verification-backend")] if status == "VERIFIED" else []
    )


@pytest.mark.parametrize(
    "extra",
    [
        {"status": "VERIFIED"},
        {"verification_status": "FORMALLY_VERIFIED"},
        {"statement_hash": "sha256:" + "0" * 64},
        {"lean_code": "theorem t : True"},
    ],
)
def test_mcp_cannot_set_verified_or_change_the_target(url: str, extra: dict[str, str]) -> None:
    mcp = Session(url)
    run_id = mcp.tool("start_run", golden_task_id=ODD_SUM)["run_id"]
    before = mcp.finished(run_id)
    target = before[0]["payload"]
    answer = mcp.send(
        "tools/call",
        {"name": "propose_proof", "arguments": {"run_id": run_id, "proof": "by sorry", **extra}},
    )
    assert answer["error"]["code"] == mcp_server.INVALID_PARAMS
    # A rejected proof stays rejected, whatever the caller claims; the target is unchanged.
    assert mcp.tool("propose_proof", run_id=run_id, proof="by sorry")["status"] == "REJECTED"
    after = mcp.tool("read_events", run_id=run_id)
    assert after[0]["payload"] == target
    assert (
        mcp.tool("get_run", run_id=run_id)["created"]["statement_hash"]
        == (target["statement_hash"])
    )
    for tool in mcp.send("tools/list")["result"]["tools"]:
        schema = tool["inputSchema"]
        assert schema["additionalProperties"] is False
        assert not {"status", "statement_hash", "lean_code"} & set(schema["properties"])


def test_proposal_endpoint_rejects_extra_fields_and_unknown_runs(tmp_path: Path) -> None:
    _, bus, runs, commands, backend = system(tmp_path)
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        run_id = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM}).json()[
            "run_id"
        ]
        r = client.post(
            f"{API_PREFIX}/runs/{run_id}/proposals", json={"proof": "by omega", "status": "X"}
        )
        assert r.status_code == 422
        unknown = "00000000-0000-4000-8000-000000000000"
        r = client.post(f"{API_PREFIX}/runs/{unknown}/proposals", json={"proof": "by omega"})
        assert r.status_code == 404


def test_mcp_protocol_errors(url: str) -> None:
    mcp = Session(url)
    assert mcp.send("nope")["error"]["code"] == mcp_server.METHOD_NOT_FOUND
    bad_tool = mcp.send("tools/call", {"name": "set_status", "arguments": {}})
    assert bad_tool["error"]["code"] == mcp_server.INVALID_PARAMS
    path = mcp.send("tools/call", {"name": "get_run", "arguments": {"run_id": "../runs"}})
    assert path["error"]["code"] == mcp_server.INVALID_PARAMS
    missing = mcp.send("tools/call", {"name": "get_run", "arguments": {"run_id": "0" * 8}})
    assert missing["error"]["code"] == mcp_server.INVALID_PARAMS
    out = io.StringIO()
    notification = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})
    mcp_server.serve(Client(url), io.StringIO(f"{notification}\nnot json\n"), out)
    (only,) = out.getvalue().splitlines()
    assert json.loads(only)["error"]["code"] == mcp_server.PARSE_ERROR


def test_server_errors_come_back_as_tool_errors(url: str) -> None:
    mcp = Session(url)
    result = mcp.send("tools/call", {"name": "start_run", "arguments": {"golden_task_id": "x"}})
    assert result["result"]["isError"] is True
    assert "unknown golden task" in result["result"]["content"][0]["text"]


def test_cli_propose(url: str) -> None:
    mcp = Session(url)
    run_id = mcp.tool("start_run", golden_task_id=ODD_SUM)["run_id"]
    mcp.finished(run_id)
    code, text = call(url, "runs", "propose", run_id, "by omega")
    assert code == 0 and text.strip().endswith("VERIFIED")
    code, text = call(url, "--json", "runs", "propose", run_id, "by sorry")
    assert code == 1 and json.loads(text)["status"] == "REJECTED"


def test_clients_wait_as_long_as_the_server_may_check(
    url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    mcp = Session(url)
    run_id = mcp.tool("start_run", golden_task_id=ODD_SUM)["run_id"]
    mcp.finished(run_id)
    waits: list[float] = []
    urlopen = urllib.request.urlopen

    def recording(request: Any, timeout: float) -> Any:
        waits.append(timeout)
        return urlopen(request, timeout=timeout)

    monkeypatch.setattr(urllib.request, "urlopen", recording)
    mcp.tool("propose_proof", run_id=run_id, proof="by omega")
    assert call(url, "runs", "propose", run_id, "by omega")[0] == 0
    assert len(waits) == 2 and min(waits) > PROPOSAL_TIMEOUT_SECONDS


@pytest.mark.parametrize("answer", STALLS)
def test_timeout_comes_back_as_its_own_tool_error(
    answer: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "PROPOSAL_TIMEOUT_SECONDS", 0.2)
    with stalling_server(answer) as stalled:
        arguments = {"run_id": str(uuid4()), "proof": "by simp"}
        params = {"name": "propose_proof", "arguments": arguments}
        result = Session(stalled).send("tools/call", params)["result"]
    text = result["content"][0]["text"]
    assert result["isError"] is True and "no answer within 0.2 s" in text
    assert "not reachable" not in text


LEAN_PROBLEM = "theorem two_eq : (2 : Nat) = 1 + 1"


def test_claude_code_imports_a_problem_with_its_provenance(url: str) -> None:
    mcp = Session(url)
    names = {t["name"] for t in mcp.send("tools/list")["result"]["tools"]}
    assert "import_problem" in names
    imported = mcp.tool(
        "import_problem",
        format="LEAN",
        content=LEAN_PROBLEM,
        title="two",
        informal_statement="Two is one plus one.",
    )
    assert imported["stream_id"] == str(PROBLEM_STREAM_ID)
    events = mcp.tool("read_events", run_id=imported["stream_id"])
    (created,) = [e for e in events if e["event_id"] == imported["event_id"]]
    assert created["type"] == "problem.created"
    assert created["agent_id"] == "claude-code"
    assert created["problem_id"] == imported["problem_id"]
    assert created["payload"]["input_format"] == "LEAN"
    assert Client(url).download(f"/artifacts/{imported['original']}").decode() == LEAN_PROBLEM


def test_import_confirms_no_target_and_is_not_a_run(url: str) -> None:
    mcp = Session(url)
    imported = mcp.tool("import_problem", format="TEXT", content="Is 7 prime?", title="seven")
    events = mcp.tool("read_events", run_id=imported["stream_id"])
    # Only the import itself: no formalization, no confirmed statement, no verdict.
    assert {e["type"] for e in events} == {"problem.created"}
    assert not {"statement_hash", "lean_code", "statement_id"} & set(imported)
    runs = Client(url).get("/runs")["runs"]
    assert str(PROBLEM_STREAM_ID) not in {r["run_id"] for r in runs}


@pytest.mark.parametrize(
    "arguments",
    [
        {"format": "LEAN", "content": LEAN_PROBLEM, "title": "t"},  # Lean without informal text
        {"format": "PDF", "content": "x", "title": "t"},
        {"format": "TEXT", "content": " ", "title": "t"},
    ],
)
def test_invalid_imports_are_refused(url: str, arguments: dict[str, str]) -> None:
    mcp = Session(url)
    result = mcp.send("tools/call", {"name": "import_problem", "arguments": arguments})["result"]
    assert result["isError"] is True


def test_import_rejects_target_or_status_fields(url: str) -> None:
    mcp = Session(url)
    for extra in ({"status": "VERIFIED"}, {"statement_hash": "sha256:" + "0" * 64}):
        args = {"format": "TEXT", "content": "x", "title": "t", **extra}
        answer = mcp.send("tools/call", {"name": "import_problem", "arguments": args})
        assert answer["error"]["code"] == mcp_server.INVALID_PARAMS
    r = Client(url)
    with pytest.raises(ApiError) as refused:
        r.post("/problems", {"format": "TEXT", "content": "x", "title": "t", "status": "VERIFIED"})
    assert refused.value.status == 422


def test_cli_imports_a_file_unchanged(url: str, tmp_path: Path) -> None:
    source = tmp_path / "p.tex"
    source.write_bytes(b"\\forall n,\r\n n + 0 = n ")
    code, text = call(
        url, "--json", "problems", "import", str(source), "--format", "LATEX", "--title", "zero"
    )
    assert code == 0, text
    imported = json.loads(text)
    assert Client(url).download(f"/artifacts/{imported['original']}") == source.read_bytes()


def test_claude_code_names_the_project_of_a_run(url: str) -> None:
    """F-15.16, ADR-0014."""
    mcp = Session(url)
    run_id = mcp.tool("start_run", golden_task_id=ODD_SUM, project="Zahlentheorie")["run_id"]
    events = mcp.finished(run_id)
    assert events[0]["payload"]["project"] == "Zahlentheorie"
    refused = mcp.send(
        "tools/call", {"name": "start_run", "arguments": {"golden_task_id": ODD_SUM, "project": 1}}
    )
    assert refused["error"]["code"] == mcp_server.INVALID_PARAMS
