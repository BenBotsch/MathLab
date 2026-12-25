"""Link between technical spans and mathematical events (F-23.04).

After an Odd-Sum run the spans of every ProofAttempt are readable over the API, and an event's
trace id leads to the spans of the same execution.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from mathlab.api import API_PREFIX, TRACE_HEADER, create_app
from mathlab.core.tracing import add_span_exporter, bound_span_attributes, bound_trace, span
from mathlab.ops.span_archive import SpanArchive
from test_api_runs import ODD_SUM, system
from test_otel_spans import SpanChecker


@pytest.fixture
def archive(tmp_path: Path) -> Iterator[SpanArchive]:
    archive = SpanArchive(tmp_path / "spans" / "spans.jsonl")
    stop = add_span_exporter(archive, batch=False)
    yield archive
    stop()


def test_spans_of_every_proof_attempt_are_readable(tmp_path: Path, archive: SpanArchive) -> None:
    _, bus, runs, commands, backend = system(tmp_path, checker=SpanChecker())
    trace = uuid4()
    with TestClient(create_app(backend, bus, commands, runs, span_archive=archive)) as client:
        r = client.post(
            f"{API_PREFIX}/runs",
            json={"golden_task_id": ODD_SUM},
            headers={TRACE_HEADER: str(trace)},
        )
        run_id = UUID(r.json()["run_id"])
        assert client.portal is not None
        client.portal.call(runs.wait, run_id)
        events: list[dict[str, Any]] = client.get(f"{API_PREFIX}/runs/{run_id}/events").json()
        attempts = {
            e["payload"]["attempt_id"] for e in events if e["type"] == "proof.attempt.started"
        }
        nodes = {e["payload"]["proof_node_id"] for e in events if e["type"] == "proof.goal.created"}
        assert attempts
        for attempt in attempts:
            r = client.get(f"{API_PREFIX}/runs/{run_id}/attempts/{attempt}/spans")
            assert r.status_code == 200
            spans = r.json()
            checks = [s for s in spans if s["name"] == "lean.check"]
            assert checks and any(s["name"] == "tool.lean.verify" for s in spans)
            for s in spans:
                assert s["attributes"]["run_id"] == str(run_id)
                assert s["attributes"]["attempt_id"] == attempt
                assert s["attributes"]["mathlab.trace_id"] == str(trace)
            assert {c["attributes"]["proof_node_id"] for c in checks} <= nodes

        # The other direction: from an event's trace id to the spans behind it.
        view = client.get(f"{API_PREFIX}/runs/{run_id}/traces/{trace}").json()
        assert len(view["events"]) == len(events)
        assert {s["name"] for s in view["spans"]} >= {"lean.check", "tool.lean.verify"}

        unknown = client.get(f"{API_PREFIX}/runs/{run_id}/attempts/{uuid4()}/spans")
        assert unknown.status_code == 404
        assert client.get(f"{API_PREFIX}/runs/{run_id}/traces/{uuid4()}").status_code == 404


def test_endpoints_answer_503_without_archive(tmp_path: Path) -> None:
    _, bus, runs, commands, backend = system(tmp_path)
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        r = client.get(f"{API_PREFIX}/runs/{uuid4()}/attempts/{uuid4()}/spans")
    assert r.status_code == 503


def test_archive_keeps_attributes_status_and_parent(archive: SpanArchive) -> None:
    assert archive.spans() == []
    attempt, run, trace = uuid4(), uuid4(), uuid4()
    with (
        bound_trace(trace),
        bound_span_attributes(run_id=str(run), attempt_id=str(attempt)),
        span("outer", tags=("a", "b")),
        pytest.raises(RuntimeError),
        span("inner", count=2),
    ):
        raise RuntimeError("boom")
    with span("other"):
        pass

    inner, outer = archive.for_attempt(run, attempt)
    assert (inner.name, outer.name) == ("inner", "outer")
    assert inner.parent_span_id == outer.span_id and outer.parent_span_id is None
    assert inner.status == "ERROR" and inner.attributes["count"] == 2
    assert inner.attributes["error.type"] == "RuntimeError"
    assert outer.attributes["tags"] == '["a", "b"]'
    assert inner.duration_seconds >= 0
    assert [s.name for s in archive.for_trace(trace)] == ["inner", "outer"]
    assert [s.name for s in archive.spans()] == ["inner", "outer", "other"]
