"""Search endpoint for theorems and lemmas (F-14.08)."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mathlab.api import API_PREFIX, create_app
from mathlab.api.read import ReadBackend
from mathlab.core.contracts import EngineUnavailableError
from mathlab.core.status import VerificationStatus
from mathlab.knowledge.retrieval import SemanticSearch, Stage
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.knowledge import ObjectClass, Relation, TrustLevel, ValidityScope
from mathlab.storage.snapshots import InMemorySnapshotStore
from mathlab.testing.knowledge import FakeSource
from test_possible_premises import NoEvents
from test_retrieval import Nearest

NAT = "\N{DOUBLE-STRUCK CAPITAL N}"
ALL = "\N{FOR ALL}"
GOAL = f"{ALL} a b : {NAT}, a + b = b + a"
COMMUTES = f"{ALL} x y : {NAT}, x + y = y + x"
URL = f"{API_PREFIX}/knowledge/search"


def client(
    tmp_path: Path, knowledge: FakeSource | None, semantic: SemanticSearch | None = None
) -> TestClient:
    backend = ReadBackend(
        NoEvents(),
        InMemorySnapshotStore(),
        FileSystemArtifactStore(tmp_path),
        knowledge,
        semantic=semantic,
    )
    return TestClient(create_app(backend), raise_server_exceptions=False)


def search(api: TestClient, **params: Any) -> dict[str, Any]:
    response = api.get(URL, params={"goal": GOAL, **params})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def ids(hits: list[dict[str, Any]]) -> list[str]:
    return [hit["entry"]["object_id"] for hit in hits]


def test_unverified_hits_are_rejected_and_marked(tmp_path: Path) -> None:
    source = FakeSource()
    verified = source.add("Nat.add_comm", COMMUTES, object_class=ObjectClass.THEOREM)
    open_one = source.add(
        "guess",
        f"{ALL} n m : {NAT}, n + m = m + n + 0",
        verification_status=VerificationStatus.OPEN,
        proof_artifact_id=None,
    )
    body = search(client(tmp_path, source))
    [usable], [rejected] = body["usable"], body["rejected"]

    assert (usable["entry"]["object_id"], usable["entry"]["trust_level"]) == (
        str(verified),
        TrustLevel.VERIFIED.value,
    )
    assert (usable["entry"]["quarantined"], usable["reason"]) == (False, "")
    assert usable["statement"] == COMMUTES
    assert rejected["entry"]["object_id"] == str(open_one)
    assert rejected["entry"]["trust_level"] == TrustLevel.PLAUSIBLE.value
    assert rejected["entry"]["verification_status"] == VerificationStatus.OPEN.value
    assert (rejected["entry"]["quarantined"], rejected["reason"]) == (True, "quarantined")
    assert body["rejected_total"] == 1


def test_only_theorems_and_lemmas_are_searched(tmp_path: Path) -> None:
    source = FakeSource()
    lemma = source.add("lemma", COMMUTES)
    definition = source.add("definition", COMMUTES, object_class=ObjectClass.DEFINITION)
    attempt = source.add("goal", COMMUTES, object_class=ObjectClass.FORMAL_STATEMENT)
    source.link(Relation.DEPENDS_ON, lemma, definition)

    result = search(client(tmp_path, source))

    found = ids(result["usable"] + result["rejected"])
    assert found == [str(lemma)]
    assert str(attempt) not in found


def test_name_hypothesis_and_domain(tmp_path: Path) -> None:
    source = FakeSource()
    named = source.add("Nat.succ_le", None)
    needing = source.add("needs", COMMUTES)
    assumption = source.add(
        "assumption", f"{ALL} x : {NAT}, 0 < x", object_class=ObjectClass.CONCEPT
    )
    source.link(Relation.REQUIRES_ASSUMPTION, needing, assumption)
    source.domains[needing] = ValidityScope(scope=("0 < x",))
    api = client(tmp_path, source)

    without = search(api, name="succ_le")
    with_hypothesis = search(api, hypothesis=f"{ALL} x : {NAT}, 0 < x")

    assert ids(without["usable"]) == [str(named)]
    assert ids(without["rejected"]) == [str(needing)]
    assert "not among hypotheses" in without["rejected"][0]["reason"]
    [hit] = with_hypothesis["usable"]
    assert (hit["entry"]["object_id"], hit["validity"]["scope"]) == (str(needing), ["0 < x"])


def test_limit_applies_to_both_lists(tmp_path: Path) -> None:
    source = FakeSource()
    for i in range(3):
        source.add(f"proved{i}", f"{ALL} x y : {NAT}, x + y = y + x + {i}")
        source.add(
            f"open{i}",
            f"{ALL} x y : {NAT}, x * y = y * x + {i}",
            verification_status=VerificationStatus.OPEN,
        )

    result = search(client(tmp_path, source), limit=2)

    assert (len(result["usable"]), len(result["rejected"]), result["rejected_total"]) == (2, 2, 3)


@pytest.mark.parametrize(
    ("error", "ran"),
    [(None, True), (EngineUnavailableError("down"), False)],
)
def test_semantic_stage_is_reported_when_it_ran(
    tmp_path: Path, error: Exception | None, ran: bool
) -> None:
    source = FakeSource()
    near = source.add("near", None)
    semantic = Nearest(near, error=error)

    result = search(client(tmp_path, source, semantic))

    assert (Stage.SEMANTIC.value in result["stages"]) is ran
    assert ids(result["usable"]) == ([str(near)] if ran else [])
    assert semantic.calls == 1


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"goal": ""},
        {"goal": "a +"},
        {"goal": "(" * 1500 + "a" + ")" * 1500},
        {"goal": "a" * 2001},
        # Read by the parser, but too deep for the normalization that follows.
        {"goal": "a" + " + a" * 499},
        {"goal": GOAL, "hypothesis": "a" + " + a" * 499},
        {"goal": GOAL, "hypothesis": "a +"},
        {"goal": GOAL, "name": ""},
        {"goal": GOAL, "name": ["a"] * 21},
        {"goal": GOAL, "limit": 0},
        {"goal": GOAL, "limit": 51},
    ],
)
def test_invalid_query(tmp_path: Path, params: dict[str, Any]) -> None:
    source = FakeSource()
    source.add("lemma", COMMUTES)

    response = client(tmp_path, source).get(URL, params=params)

    assert response.status_code == 422, response.text
    assert response.json()["error"] == "VALIDATION_ERROR"


def test_without_knowledge_store_the_search_is_unavailable(tmp_path: Path) -> None:
    response = client(tmp_path, None).get(URL, params={"goal": GOAL})

    assert (response.status_code, response.json()["error"]) == (503, "UNAVAILABLE")
