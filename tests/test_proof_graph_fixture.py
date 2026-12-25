"""The proof graph fixture shared with the web client (F-16.05).

``web/src/fixtures/proof-graph-deltas.json`` holds events and the graph the server projection
builds from them. The client test applies the same events as deltas and must reach the same
graph, so client and server cannot drift apart unnoticed.
"""

import json
from pathlib import Path

from mathlab.core.event import EventEnvelope
from mathlab.storage.projections import rebuild

FIXTURE = Path(__file__).parents[1] / "web" / "src" / "fixtures" / "proof-graph-deltas.json"


def test_fixture_graph_is_what_the_server_projects() -> None:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    events = [EventEnvelope.model_validate_json(json.dumps(e)) for e in fixture["events"]]
    assert [e.sequence for e in events] == list(range(1, len(events) + 1))
    graph = rebuild(events).proof_graphs[events[0].run_id].model_dump(mode="json")
    assert {"nodes": graph["nodes"], "steps": graph["steps"]} == fixture["graph"]
    statuses = {n["status"] for n in fixture["graph"]["nodes"].values()}
    assert statuses == {"VERIFIED", "WAITING"}
