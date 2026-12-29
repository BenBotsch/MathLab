"""Command line over the HTTP API (F-14.09).

The CLI talks to a real uvicorn server on a free local port, so the requests go the same way as
those of the UI.
"""

import asyncio
import contextlib
import io
import json
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import uvicorn

from mathlab import cli
from mathlab.api import create_app
from mathlab.model_adapter import FakeModelAdapter
from test_api_runs import ODD_SUM, REPLIES, Gated, system


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
        return port


def serve(app: Any) -> Iterator[str]:
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "server did not start"
        time.sleep(0.02)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(10)


@pytest.fixture
def url(tmp_path: Path) -> Iterator[str]:
    _, bus, runs, commands, backend = system(tmp_path)
    yield from serve(create_app(backend, bus, commands, runs))


def call(url: str, *args: str) -> tuple[int, str]:
    out = io.StringIO()
    code = cli.main(["--url", url, *args], env={}, out=out)
    return code, out.getvalue()


def test_odd_sum_is_solved_and_fetched_over_the_cli(url: str, tmp_path: Path) -> None:
    code, text = call(url, "--json", "runs", "start", ODD_SUM)
    assert code == 0, text
    run_id = json.loads(text)["run_id"]

    code, text = call(url, "runs", "watch", run_id)
    assert code == 0
    assert text.splitlines()[0].split() == ["1", "run.created"]
    assert text.splitlines()[-1].endswith("run.completed")

    code, text = call(url, "--json", "runs", "result", run_id)
    res = json.loads(text)
    assert res["status"] == "COMPLETED" and res["verified_steps"]
    step = res["verified_steps"][0]
    assert step["tactic"] and step["artifact"].startswith("sha256:")

    code, text = call(url, "runs", "result", run_id)
    assert code == 0 and f"run {run_id}  COMPLETED" in text and "verified:" in text

    archive = tmp_path / "proof.tar"
    code, text = call(url, "artifacts", "get", step["artifact"], "-o", str(archive))
    assert code == 0 and archive.stat().st_size > 0

    code, text = call(url, "runs", "list")
    assert code == 0 and run_id in text and "COMPLETED" in text
    code, text = call(url, "runs", "show", run_id)
    assert code == 0 and text.startswith(run_id)


def test_start_with_watch_follows_until_the_end(url: str) -> None:
    code, text = call(url, "runs", "start", ODD_SUM, "--watch")
    assert code == 0 and text.startswith("started run ") and "run.completed" in text


def test_pause_resume_and_stop(tmp_path: Path) -> None:
    gate = asyncio.Event()
    _, bus, runs, commands, backend = system(
        tmp_path, model=lambda task: Gated(FakeModelAdapter(REPLIES[task.id]), gate)
    )
    for url in serve(create_app(backend, bus, commands, runs)):
        _, text = call(url, "--json", "runs", "start", ODD_SUM)
        run_id = json.loads(text)["run_id"]
        assert call(url, "runs", "pause", run_id, "--reason", "look") == (
            0,
            f"pause: run {run_id} is PAUSED\n",
        )
        assert call(url, "runs", "resume", run_id)[1] == f"resume: run {run_id} is RUNNING\n"
        assert call(url, "runs", "stop", run_id)[0] == 2  # needs --yes
        code, text = call(url, "runs", "stop", run_id, "--yes")
        assert code == 0 and "stop: run" in text
        code, text = call(url, "runs", "watch", run_id)
        assert code == 1 and "run.completed" in text  # cancelled, not completed
        assert call(url, "runs", "pause", run_id)[0] == 1  # server refuses: run ended


def test_golden_suite_prints_the_report(url: str) -> None:
    code, text = call(url, "golden-suite", "--task", ODD_SUM)
    assert code == 0
    report = json.loads(text)
    assert isinstance(report, dict) and ODD_SUM in text


def test_workflow_start_checks_a_proof(url: str) -> None:
    code, text = call(
        url, "workflows", "start", "verification", ODD_SUM, "--proof", "by simp", "--watch"
    )
    assert code == 0, text
    assert "verification v1" in text
    assert "workflow.run.finished" in text and "proof.completed" in text


def test_errors_and_unreachable_server(url: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert call(url, "runs", "start", "nope")[0] == 1
    assert "error:" in capsys.readouterr().err
    assert call(f"http://127.0.0.1:{free_port()}", "runs", "list")[0] == 2
    assert "not reachable" in capsys.readouterr().err


@contextlib.contextmanager
def stalling_server(answer: bytes) -> Iterator[str]:
    """Accepts one connection, sends ``answer`` and then stays silent."""
    done = threading.Event()
    with socket.create_server(("127.0.0.1", 0)) as listener:

        def accept() -> None:
            connection, _ = listener.accept()
            with connection:
                connection.sendall(answer)
                done.wait(30)

        thread = threading.Thread(target=accept, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{listener.getsockname()[1]}"
        finally:
            done.set()
            thread.join(10)


STALLS = [b"", b"HTTP/1.1 200 OK\r\nContent-Length: 10\r\n\r\n{"]
"""No answer at all, and an answer that stops in its body."""


@pytest.mark.parametrize("answer", STALLS)
def test_timeout_is_not_reported_as_unreachable(
    answer: bytes, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "PROPOSAL_TIMEOUT_SECONDS", 0.2)
    with stalling_server(answer) as url:
        assert call(url, "runs", "propose", "some-run", "by simp") == (3, "")
    err = capsys.readouterr().err
    assert "no answer within 0.2 s" in err and "may still take effect" in err
    assert "not reachable" not in err


def test_url_comes_from_the_environment(url: str) -> None:
    out = io.StringIO()
    assert cli.main(["runs", "list"], env={cli.API_URL_ENV: url}, out=out) == 0
    assert out.getvalue() == "no runs\n"


def test_start_passes_the_project_name_to_the_run(url: str) -> None:
    """F-15.16, ADR-0014."""
    code, text = call(url, "--json", "runs", "start", ODD_SUM, "--project", "Zahlentheorie")
    assert code == 0, text
    run_id = json.loads(text)["run_id"]
    assert call(url, "runs", "watch", run_id)[0] == 0
    _, detail = call(url, "--json", "runs", "show", run_id)
    assert json.loads(detail)["created"]["project"] == "Zahlentheorie"


@pytest.mark.parametrize(
    ("details", "text"),
    [
        ([{"loc": ["body", "a", 0], "msg": "too long"}], " (a.0: too long)"),
        ([{"loc": ["body"], "msg": "one of both"}], " (one of both)"),
        ([{"msg": "no place"}, "other", {"loc": ["body"]}], " (no place)"),
        ("text", ""),
        (None, ""),
    ],
)
def test_an_api_error_names_the_details_it_understands(details: object, text: str) -> None:
    error = cli.ApiError(422, {"error": "E", "message": "invalid", "details": details})
    assert str(error) == f"E: invalid{text}"
