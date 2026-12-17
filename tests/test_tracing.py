"""Trace-ID propagation (F-23.01).

An Odd-Sum run started over the API with a trace id: every event, every tool request (model and
Lean checker) and every log record written on the run's behalf carries that id.
"""

import logging
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from mathlab.api import API_PREFIX, TRACE_HEADER, create_app
from mathlab.core.contracts import RequestContext, VerifyRequest
from mathlab.core.tracing import TraceIdFilter, bound_trace, current_trace_id
from mathlab.engines.lean_check import CheckOutcome
from mathlab.model_adapter import FakeModelAdapter, ModelCall, ModelRequest
from test_api_runs import ODD_SUM, REPLIES, system
from test_golden_suite import SorryRejecting

tool_log = logging.getLogger("mathlab.test.tool")


class TracedChecker(SorryRejecting):
    def __init__(self) -> None:
        super().__init__()
        self.traces: list[UUID] = []

    async def check_outcome(self, request: VerifyRequest, ctx: RequestContext) -> CheckOutcome:
        self.traces.append(ctx.trace_id)
        tool_log.info("lean check")
        return await super().check_outcome(request, ctx)


class TracedModel(FakeModelAdapter):
    def __init__(self, replies: list[str]) -> None:
        super().__init__(replies)
        self.traces: list[UUID] = []

    async def complete(self, request: ModelRequest, ctx: RequestContext) -> ModelCall:
        self.traces.append(ctx.trace_id)
        tool_log.info("model call")
        return await super().complete(request, ctx)


def test_one_trace_id_finds_all_events_and_logs_of_an_odd_sum_run(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.handler.addFilter(TraceIdFilter())
    caplog.set_level(logging.INFO, logger="mathlab")
    checker = TracedChecker()
    model = TracedModel(REPLIES[ODD_SUM])
    store, bus, runs, commands, backend = system(
        tmp_path, model=lambda task: model, checker=checker
    )
    trace = uuid4()
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        r = client.post(
            f"{API_PREFIX}/runs",
            json={"golden_task_id": ODD_SUM},
            headers={TRACE_HEADER: str(trace)},
        )
        assert r.status_code == 202 and r.headers[TRACE_HEADER] == str(trace)
        run_id = UUID(r.json()["run_id"])
        assert client.portal is not None
        client.portal.call(runs.wait, run_id)
        events: list[dict[str, Any]] = client.get(f"{API_PREFIX}/runs/{run_id}/events").json()

    assert events[-1]["type"] == "run.completed"
    assert {e["trace_id"] for e in events} == {str(trace)}
    assert [e for e in store.events if e.trace_id == trace] == [
        e for e in store.events if e.run_id == run_id
    ]
    assert model.traces and set(model.traces) == {trace}
    assert checker.traces and set(checker.traces) == {trace}
    tools = [r for r in caplog.records if r.name == tool_log.name]
    assert len(tools) == len(model.traces) + len(checker.traces)
    assert {r.trace_id for r in tools} == {str(trace)}  # type: ignore[attr-defined]


def test_bound_trace_restores_the_outer_id_and_the_filter_marks_untraced_records() -> None:
    outer, inner = uuid4(), uuid4()
    record = logging.LogRecord("x", logging.INFO, __file__, 1, "m", None, None)
    assert TraceIdFilter().filter(record) and record.trace_id == "-"  # type: ignore[attr-defined]
    with bound_trace(outer):
        with bound_trace(inner):
            assert current_trace_id() == inner
        assert current_trace_id() == outer
    assert current_trace_id() is None


SECRET = "sk-test-0123456789"  # gitleaks:allow (dummy key for the redaction test)


def test_json_logs_carry_the_trace_id_and_never_a_known_secret() -> None:
    import io
    import json

    from mathlab.server import configure_logging

    env = {"MATHLAB_API_KEY": SECRET, "MATHLAB_DATABASE_URL": "postgresql://u:pw-1234@h/db"}
    handler = configure_logging(env)
    stream = io.StringIO()
    handler.setStream(stream)  # type: ignore[attr-defined]
    log = logging.getLogger("mathlab.test.secret")
    trace = uuid4()
    try:
        with bound_trace(trace):
            log.info("calling the provider with %s", SECRET)
            log.info("connecting to postgresql://u:pw-1234@h/db")
            try:
                raise RuntimeError(f"bad key {SECRET}")
            except RuntimeError:
                log.exception("call failed")
    finally:
        logging.getLogger().removeHandler(handler)
    output = stream.getvalue()
    assert SECRET not in output and "pw-1234" not in output
    lines = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
    assert lines[0]["message"] == "calling the provider with [REDACTED]"
    assert {e["trace_id"] for e in lines} == {str(trace)}
    assert "[REDACTED]" in lines[-1]["exception"]
