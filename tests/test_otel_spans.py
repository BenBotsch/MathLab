"""OpenTelemetry spans (F-23.02).

A Lean call is the span ``lean.check`` with duration, result and ``proof_node_id``; it runs inside
the agent's ``tool.lean.verify`` span, which runs inside the API request span.
"""

import asyncio
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import ConsoleSpanExporter
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from mathlab.api import API_PREFIX, TRACE_HEADER, create_app
from mathlab.core.contracts import EngineFailureError, RequestContext, VerifyRequest
from mathlab.engines.lean_check import CheckOutcome, LeanChecker
from mathlab.tracing import (
    bound_span_attributes,
    bound_trace,
    configure_spans,
    exporter_from_env,
    span,
)
from test_api_runs import ODD_SUM, system
from test_golden_suite import SorryRejecting
from test_lean_check import checker, ctx, needs_image, request

# The global provider can be set once per process; this module owns it.
EXPORTER = InMemorySpanExporter()
configure_spans(EXPORTER, batch=False)


@pytest.fixture(autouse=True)
def spans() -> InMemorySpanExporter:
    EXPORTER.clear()
    return EXPORTER


class SpanChecker(SorryRejecting):
    """The fake Lean run of ``SorryRejecting`` behind the real ``LeanChecker.check_outcome``."""

    async def check_outcome(self, request: VerifyRequest, ctx: RequestContext) -> CheckOutcome:
        return await LeanChecker.check_outcome(self, request, ctx)

    def _run(self, request: VerifyRequest, ctx: RequestContext) -> CheckOutcome:
        # Runs in a worker thread without an event loop.
        return asyncio.run(SorryRejecting.check_outcome(self, request, ctx))


def named(spans: InMemorySpanExporter, name: str) -> list[ReadableSpan]:
    return [s for s in spans.get_finished_spans() if s.name == name]


def test_lean_call_of_an_odd_sum_run_is_a_span_with_duration_result_and_node(
    tmp_path: Path, spans: InMemorySpanExporter
) -> None:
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
        assert check.end_time > check.start_time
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
