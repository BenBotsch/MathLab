"""OpenTelemetry spans (F-23.02).

A Lean call is the span ``lean.check`` with duration, result and ``proof_node_id``; it runs inside
the agent's ``tool.lean.verify`` span, which runs inside the API request span.
"""

import asyncio
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import opentelemetry.sdk.trace as sdk_trace
import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import ConsoleSpanExporter
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from mathlab.api import API_PREFIX, TRACE_HEADER, create_app
from mathlab.api.ui import mount_ui
from mathlab.core.contracts import EngineFailureError, RequestContext, VerifyRequest
from mathlab.core.tracing import (
    add_span_exporter,
    bound_span_attributes,
    bound_trace,
    exporter_from_env,
    span,
)
from mathlab.engines.lean_check import CheckOutcome, LeanChecker
from test_api_runs import ODD_SUM, system
from test_golden_suite import SorryRejecting
from test_lean_check import checker, ctx, needs_image, request


@pytest.fixture(autouse=True)
def spans() -> Iterator[InMemorySpanExporter]:
    exporter = InMemorySpanExporter()
    stop = add_span_exporter(exporter, batch=False)
    yield exporter
    stop()


FROZEN_NS = 1_800_000_000_000_000_000
"""A wall clock that does not advance: the limit of a coarse system clock (F-26.01)."""


def real_clock() -> int:
    return time.time_ns()


def frozen_clock() -> int:
    return FROZEN_NS


class SpanChecker(SorryRejecting):
    """The fake Lean run of ``SorryRejecting`` behind the real ``LeanChecker.check_outcome``."""

    async def check_outcome(self, request: VerifyRequest, ctx: RequestContext) -> CheckOutcome:
        return await LeanChecker.check_outcome(self, request, ctx)

    def _run(self, request: VerifyRequest, ctx: RequestContext) -> CheckOutcome:
        # Runs in a worker thread without an event loop.
        return asyncio.run(SorryRejecting.check_outcome(self, request, ctx))


def named(spans: InMemorySpanExporter, name: str) -> list[ReadableSpan]:
    return [s for s in spans.get_finished_spans() if s.name == name]


@pytest.mark.parametrize("clock", [real_clock, frozen_clock], ids=["real-clock", "frozen-clock"])
def test_lean_call_of_an_odd_sum_run_is_a_span_with_duration_result_and_node(
    tmp_path: Path,
    spans: InMemorySpanExporter,
    monkeypatch: pytest.MonkeyPatch,
    clock: Callable[[], int],
) -> None:
    # The fake Lean run takes a few milliseconds. Windows reads the system time in ticks of up to
    # 15.6 ms, so start and end of such a span can carry the same timestamp. The frozen clock makes
    # that case certain instead of sporadic.
    monkeypatch.setattr(sdk_trace, "time_ns", clock)
    _, bus, runs, commands, backend = system(tmp_path, checker=SpanChecker())
    trace = uuid4()
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        r = client.post(
            f"{API_PREFIX}/runs",
            json={"golden_task_id": ODD_SUM},
            headers={TRACE_HEADER: str(trace)},
        )
        run_id = UUID(r.json()["run_id"])
        assert client.portal is not None
        client.portal.call(runs.wait, run_id)
        events: list[dict[str, Any]] = client.get(f"{API_PREFIX}/runs/{run_id}/events").json()

    assert events[-1]["type"] == "run.completed"
    nodes = {e["payload"]["proof_node_id"] for e in events if e["type"] == "proof.goal.created"}
    checks = named(spans, "lean.check")
    assert checks
    for check in checks:
        attributes = dict(check.attributes or {})
        assert check.end_time is not None and check.start_time is not None
        assert check.end_time >= check.start_time  # a duration is never negative, but may be zero
        assert attributes["lean.result"] in ("passed", "failed")
        assert attributes["proof_node_id"] in nodes
        assert attributes["mathlab.trace_id"] == str(trace)
    assert dict(checks[-1].attributes or {})["lean.result"] == "passed"

    tools = {s.context.span_id: s for s in named(spans, "tool.lean.verify")}
    assert all(c.parent is not None and c.parent.span_id in tools for c in checks)
    request_span = named(spans, "http.request")[0]
    attributes = dict(request_span.attributes or {})
    assert attributes["http.route"] == f"{API_PREFIX}/runs"
    assert attributes["http.response.status_code"] == 202


@pytest.mark.parametrize(
    ("path", "route"),
    [
        ("/health", f"{API_PREFIX}/health"),  # registered on the app itself (F-14.32)
        (f"/runs/{UUID(int=1)}", f"{API_PREFIX}/runs/{{run_id}}"),  # from an included router
        ("/docs", f"{API_PREFIX}/docs"),  # plain Starlette routes (F-14.34)
        ("/openapi.json", f"{API_PREFIX}/openapi.json"),
        ("/nowhere", "unmatched"),
    ],
)
def test_request_span_names_the_route_with_one_prefix(
    spans: InMemorySpanExporter, path: str, route: str
) -> None:
    with TestClient(create_app()) as client:
        client.get(API_PREFIX + path)
    (request_span,) = named(spans, "http.request")
    assert dict(request_span.attributes or {})["http.route"] == route


@pytest.mark.parametrize(
    ("method", "path", "status", "route"),
    [
        ("GET", "/", 200, "/{path}"),
        ("GET", "/assets/index.js", 200, "/{path}"),
        ("GET", "/nowhere", 404, "unmatched"),
        ("POST", "/nowhere", 405, "unmatched"),
        ("GET", f"{API_PREFIX}/nowhere", 404, "unmatched"),
        ("GET", f"{API_PREFIX}/health", 200, f"{API_PREFIX}/health"),
    ],
)
def test_request_span_tells_the_web_client_from_an_unknown_path(
    spans: InMemorySpanExporter, tmp_path: Path, method: str, path: str, status: int, route: str
) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html>", encoding="utf-8")
    (tmp_path / "assets" / "index.js").write_text("export {};", encoding="utf-8")
    app = create_app()
    mount_ui(app, tmp_path)
    with TestClient(app) as client:
        assert client.request(method, path).status_code == status
    (request_span,) = named(spans, "http.request")
    assert dict(request_span.attributes or {})["http.route"] == route


def test_failed_lean_call_marks_its_span_as_error(spans: InMemorySpanExporter) -> None:
    node = str(uuid4())
    with bound_span_attributes(proof_node_id=node), pytest.raises(EngineFailureError):
        asyncio.run(LeanChecker("unused").check_outcome(request("by simp"), ctx()))
    (check,) = named(spans, "lean.check")
    assert check.status.status_code is StatusCode.ERROR
    attributes = dict(check.attributes or {})
    assert attributes["error.type"] == "EngineFailureError"
    assert attributes["proof_node_id"] == node
    assert "lean.result" not in attributes


def test_span_carries_bound_trace_and_attributes_only_inside_the_block(
    spans: InMemorySpanExporter,
) -> None:
    trace = uuid4()
    with bound_trace(trace), bound_span_attributes(proof_node_id="n1"), span("inner", k=1):
        pass
    with span("outer"):
        pass
    inner, outer = spans.get_finished_spans()
    assert dict(inner.attributes or {}) == {
        "proof_node_id": "n1",
        "k": 1,
        "mathlab.trace_id": str(trace),
    }
    assert dict(outer.attributes or {}) == {}


def test_exporter_comes_from_the_environment() -> None:
    assert exporter_from_env({}) is None
    assert exporter_from_env({"MATHLAB_OTEL_EXPORTER": "none"}) is None
    assert isinstance(exporter_from_env({"MATHLAB_OTEL_EXPORTER": "Console"}), ConsoleSpanExporter)
    with pytest.raises(ValueError, match="MATHLAB_OTEL_EXPORTER"):
        exporter_from_env({"MATHLAB_OTEL_EXPORTER": "jaeger"})


@needs_image
def test_real_lean_call_is_a_passed_span(spans: InMemorySpanExporter) -> None:
    with bound_span_attributes(proof_node_id="root"):
        asyncio.run(checker().verify(request("by simp"), ctx()))
    (check,) = named(spans, "lean.check")
    attributes = dict(check.attributes or {})
    assert attributes["lean.result"] == "passed" and attributes["proof_node_id"] == "root"
