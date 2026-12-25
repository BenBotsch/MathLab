"""The agent usage fixture shared with the web client (F-18.04).

``web/src/fixtures/agent-usage.json`` holds events and the usage per agent the server run metrics
(F-09.05) compute from them. The client test sums the same events per agent and must reach the
same values, so the agent list and the run metrics cannot drift apart unnoticed.
"""

import json
from pathlib import Path

from mathlab.core.event import EventEnvelope
from mathlab.run_metrics import rebuild_run_metrics

FIXTURE = Path(__file__).parents[1] / "web" / "src" / "fixtures" / "agent-usage.json"


def test_fixture_usage_is_what_the_server_run_metrics_compute() -> None:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    events = [EventEnvelope.model_validate_json(json.dumps(e)) for e in fixture["events"]]
    assert [e.sequence for e in events] == list(range(1, len(events) + 1))
    metrics = rebuild_run_metrics(events).get(events[0].run_id)
    assert metrics is not None
    assert metrics.model_dump(mode="json")["usage_by_agent"] == fixture["usage_by_agent"]
    assert {a["calls_without_token_count"] for a in fixture["usage_by_agent"].values()} == {0, 1}
