"""Fork with the source's search state (F-19.11)."""

from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from mathlab.api import API_PREFIX, create_app
from mathlab.model_adapter import FakeModelAdapter
from mathlab.search.run_fork import VerifiedPrefixError, fork_state
from test_api_runs import ODD_SUM, StoreWithRunIds, system
from test_proof_graph import Log, n


def abandon(log: Log, node: int, failed: int) -> Log:
    return log.add(
        "proof.goal.abandoned",
        proof_node_id=n(node),
        failed_node_id=n(failed),
        reason="a sibling subgoal failed",
    )


def tree() -> Log:
    """Root 1 with a rejected step 11 and a split 10 into subgoals 2 and 3; root 4 is a branch."""
    return (
        Log()
        .goal(1)
        .expand(11, 1, step=21)
        .reject(21)
        .expand(10, 1)
        .goal(2, parent=10)
        .goal(3, parent=10)
        .expand(12, 2, step=22)
        .goal(4)
    )


def test_fork_state_takes_the_graph_and_open_goals_up_to_the_sequence() -> None:
    log = tree()
    state = fork_state(log.events, sequence=len(log.events), attempt_id=None)
    assert state.root_id == n(1)
    assert [e.type for e in state.events] == [e.type for e in log.events]
    # Goal 1 has subgoals; goals 2 and 3 are open, goal 2 waits on its pending step.
    assert [g.node_id for g in state.frontier] == [n(2), n(3)]
    [two, _] = state.frontier
    assert (two.depth, two.ancestors, two.expansions) == (1, (n(1),), (n(10),))
    assert state.tree.alternatives == {n(1): (n(11), n(10)), n(2): (n(12),)}
    assert state.tree.goal_parent == {n(2): n(10), n(3): n(10)}
    assert state.charged == {n(1): 2, n(2): 1} and state.steps == 3
    # Only the prefix counts: after event 3 the root is open again after its rejected step.
    early = fork_state(log.events, sequence=3, attempt_id=None)
    assert [g.node_id for g in early.frontier] == [n(1)]
    assert len(early.events) == 3 and early.charged == {n(1): 1}


def test_abandoned_goals_leave_the_frontier() -> None:
    log = abandon(tree(), 3, 10)
    state = fork_state(log.events, sequence=len(log.events), attempt_id=None)
    assert [g.node_id for g in state.frontier] == [n(2)]
    assert state.tree.failed == frozenset({n(3)})


def test_a_verified_step_is_never_copied_and_refuses_the_fork() -> None:
    log = tree().verify(22)
    with pytest.raises(VerifiedPrefixError):
        fork_state(log.events, sequence=len(log.events), attempt_id=None)
    state = fork_state(log.events, sequence=len(log.events) - 1, attempt_id=None)
    assert "proof.step.verified" not in {e.type for e in state.events}


def test_a_checked_split_is_never_copied_and_refuses_the_fork() -> None:
    """Without its check the split could not close its goal in the fork (F-08.22)."""
    log = Log().goal(1).expand(10, 1).goal(2, parent=10).check_split(10, 2)
    with pytest.raises(VerifiedPrefixError, match="checked split"):
        fork_state(log.events, sequence=len(log.events), attempt_id=None)
    state = fork_state(log.events, sequence=len(log.events) - 1, attempt_id=None)
    assert [e.type for e in state.events] == [e.type for e in log.events[:-1]]


def test_proposals_of_the_source_attempt_count() -> None:
    attempt = n(99)
    log = Log().goal(1)
    for i, owner in enumerate((attempt, n(98), attempt)):
        log.add(
            "proof.step.proposed",
            step_id=n(50 + i),
            attempt_id=owner,
            tactic="simp",
            state_before_fingerprint="f",
            raw_response="",
            sources=[],
            library_references=[],
        )
    state = fork_state(log.events, sequence=len(log.events), attempt_id=attempt)
    assert state.proposals == 2
    assert [e.type for e in state.events].count("proof.step.proposed") == 3
    assert fork_state(log.events, sequence=0, attempt_id=attempt).root_id is None


def test_events_of_several_runs_are_refused() -> None:
    events = Log().goal(1).events + Log().goal(1).events
    other = events[1].model_copy(update={"run_id": n(7)})
    with pytest.raises(ValueError, match="2 runs"):
        fork_state([events[0], other], sequence=1, attempt_id=None)


def events_of(client: TestClient, run: UUID) -> list[dict[str, Any]]:
    body: list[dict[str, Any]] = client.get(f"{API_PREFIX}/runs/{run}/events").json()
    return body


def before_attempt(events: list[dict[str, Any]]) -> str:
    attempt: str = next(e for e in events if e["type"] == "proof.attempt.started")["payload"][
        "attempt_id"
    ]
    return attempt


def test_fork_shows_the_source_nodes_up_to_n_and_continues_its_search(tmp_path: Path) -> None:
    """Acceptance criterion of F-19.11; the source run stays unchanged."""
    store = StoreWithRunIds()
    _, bus, runs, commands, backend = system(
        tmp_path,
        store=store,
        history=store.read,
        model=lambda task: FakeModelAdapter(["by sorry"] * 8),
    )
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        assert client.portal is not None
        r = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM, "model_calls": 3})
        source = UUID(r.json()["run_id"])
        client.portal.call(runs.wait, source)
        before = events_of(client, source)
        second = [e for e in before if e["type"] == "proof.step.rejected"][1]["sequence"]
        r = client.post(f"{API_PREFIX}/runs/{source}/fork", json={"sequence": second})
        assert r.status_code == 202
        fork = UUID(r.json()["run_id"])
        client.portal.call(runs.wait, fork)
        assert events_of(client, source) == before

        def graph(run: UUID) -> dict[str, Any]:
            r = client.get(f"{API_PREFIX}/runs/{run}/proof-graph")
            body: dict[str, Any] = r.json()["graph"]
            return body

        source_graph, fork_graph = graph(source), graph(fork)
        [root] = source_graph["nodes"]
        assert list(fork_graph["nodes"]) == [root]  # the same goal node, not a new root
        prefix = [
            e["payload"]["step_id"]
            for e in before
            if e["type"] == "proof.expansion.created" and e["sequence"] <= second
        ]
        assert len(prefix) == 2
        assert set(prefix) < set(fork_graph["steps"])
        # The source spent two of three proposals by then; the fork makes the third.
        forked = events_of(client, fork)
        own = [e for e in forked if e["type"] == "proof.step.proposed"][len(prefix) :]
        assert len(own) == 1
        assert own[0]["payload"]["attempt_id"] != before_attempt(before)
        assert len(fork_graph["steps"]) == 3
        assert all(e["type"] != "proof.step.verified" for e in forked)


def test_fork_after_a_verified_step_is_refused(tmp_path: Path) -> None:
    store = StoreWithRunIds()
    _, bus, runs, commands, backend = system(tmp_path, store=store, history=store.read)
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        assert client.portal is not None
        r = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM})
        source = UUID(r.json()["run_id"])
        client.portal.call(runs.wait, source)
        last = len(events_of(client, source))
        refused = client.post(f"{API_PREFIX}/runs/{source}/fork", json={"sequence": last})
        assert refused.status_code == 422
        assert f"run {source} has a verified step up to sequence {last}" in refused.text
        assert "accepted proof" in refused.text
        assert len(store.run_ids()) == 1


@pytest.mark.parametrize("name", ["Zahlentheorie", None])
def test_a_re_run_keeps_the_project_of_its_source(tmp_path: Path, name: str | None) -> None:
    """F-15.16, ADR-0014."""
    store = StoreWithRunIds()
    _, bus, runs, commands, backend = system(tmp_path, store=store, history=store.read)
    with TestClient(create_app(backend, bus, commands, runs)) as client:
        assert client.portal is not None
        body = {"golden_task_id": ODD_SUM} | ({} if name is None else {"project": name})
        source = UUID(client.post(f"{API_PREFIX}/runs", json=body).json()["run_id"])
        client.portal.call(runs.wait, source)
        r = client.post(f"{API_PREFIX}/runs/{source}/fork", json={})
        assert r.status_code == 202, r.text
        fork = UUID(r.json()["run_id"])
        client.portal.call(runs.wait, fork)
        assert events_of(client, fork)[0]["payload"]["project"] == name
