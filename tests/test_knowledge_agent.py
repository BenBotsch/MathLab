"""Knowledge Agent and Premise Retriever (F-07.11)."""

import asyncio
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest

from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import validate_payload
from mathlab.core.run import OperatingMode, Run, RunBudget, RunStatus
from mathlab.core.status import VerificationStatus
from mathlab.knowledge.knowledge_agent import KnowledgeAgent, KnowledgeInput
from mathlab.orchestrator import AgentTask, Orchestrator
from mathlab.permissions import ROLE_PERMISSIONS, AgentRole, PermissionDeniedError, check_emit
from mathlab.storage.events import EventDraft
from mathlab.storage.knowledge import ObjectClass, Relation
from mathlab.testing.knowledge import FakeSource

NAT = "\N{DOUBLE-STRUCK CAPITAL N}"
ALL = "\N{FOR ALL}"
GOAL = f"{ALL} a b : {NAT}, a + b = b + a"
NOW = datetime(2026, 12, 9, tzinfo=UTC)


class MemorySink:
    def __init__(self) -> None:
        self.events: list[EventEnvelope] = []

    def append(self, draft: EventDraft) -> EventEnvelope:
        event = EventEnvelope(sequence=len(self.events) + 1, **draft.model_dump())
        validate_payload(event)
        self.events.append(event)
        return event

    def of(self, type_: str) -> list[dict[str, Any]]:
        return [e.payload for e in self.events if e.type == type_]


@pytest.fixture
def src() -> FakeSource:
    return FakeSource()


def test_hits_carry_trust_level_and_origin(src: FakeSource) -> None:
    comm = src.add("Nat.add_comm", f"{ALL} x y : {NAT}, x + y = y + x")
    method = src.add("induction", None, object_class=ObjectClass.PROOF_METHOD)
    counter = src.add(
        "add_comm_fails_for_strings",
        None,
        object_class=ObjectClass.COUNTEREXAMPLE,
        verification_status=VerificationStatus.OPEN,
        proof_artifact_id=None,
    )
    src.link(Relation.USES_PROOF_METHOD, comm, method)
    src.link(Relation.HAS_COUNTEREXAMPLE, comm, counter)
    found = KnowledgeAgent(src).lookup(KnowledgeInput(goal=GOAL))

    (premise,) = [p for p in found.premises if p.object_id == comm]
    obj = src.objs[comm]
    assert premise.usable and premise.trust_level == "VERIFIED"
    assert premise.source_id == obj.source_id
    assert premise.proof_artifact_id == obj.proof_artifact_id
    assert premise.verification_status is VerificationStatus.VERIFIED
    assert "EXACT" in premise.found_by
    related = {r.object_id: r for r in found.related}
    assert related[method].found_by == ("USES_PROOF_METHOD",)
    assert related[counter].found_by == ("HAS_COUNTEREXAMPLE",)
    assert related[counter].trust_level == "PLAUSIBLE"
    assert found.data_version.startswith("sha256:")
    assert "SEMANTIC" not in found.stages


def test_copies_share_one_premise_and_keep_their_links(src: FakeSource) -> None:
    holder = src.add("a_comm", f"{ALL} x y : {NAT}, x + y = y + x")
    copy = src.add("b_comm", f"{ALL} m n : {NAT}, m + n = n + m")
    method = src.add("induction", None, object_class=ObjectClass.PROOF_METHOD)
    src.link(Relation.USES_PROOF_METHOD, copy, method)
    src.link(Relation.DEPENDS_ON, holder, copy)
    found = KnowledgeAgent(src).lookup(KnowledgeInput(goal=GOAL))
    assert [(p.object_id, p.duplicates) for p in found.premises if p.object_id != method] == [
        (holder, (copy,))
    ]
    assert [r.object_id for r in found.related if r.object_id == copy] == []
    assert method in {p.object_id for p in (*found.premises, *found.related)}


def test_semantic_hits_are_marked_as_such(src: FakeSource) -> None:
    near = src.add("near", None)

    class Search:
        def nearest(self, goal: str, limit: int) -> list[UUID]:
            assert goal == GOAL
            return [near]

    found = KnowledgeAgent(src, semantic=Search()).lookup(KnowledgeInput(goal=GOAL))
    (premise,) = found.premises
    assert premise.object_id == near and premise.found_by == ("SEMANTIC",)
    assert "SEMANTIC" in found.stages


def test_rejected_hits_are_reported_as_not_usable(src: FakeSource) -> None:
    lemma = src.add(
        "open_comm",
        f"{ALL} x y : {NAT}, x + y = y + x",
        verification_status=VerificationStatus.OPEN,
        proof_artifact_id=None,
    )
    found = KnowledgeAgent(src).lookup(KnowledgeInput(goal=GOAL))
    (premise,) = found.premises
    assert premise.object_id == lemma
    assert not premise.usable and premise.reason == "quarantined"
    assert premise.trust_level == "PLAUSIBLE"


def test_agent_writes_one_event_through_the_orchestrator(src: FakeSource) -> None:
    src.add("Nat.add_comm", f"{ALL} x y : {NAT}, x + y = y + x")
    sink = MemorySink()
    run = Run(
        id=uuid4(),
        version=1,
        created_at=NOW,
        problem_id=UUID(int=2),
        mode=OperatingMode.BLIND_REDISCOVERY,
        budget=RunBudget(max_model_calls=5, max_runtime_seconds=900),
    )
    node = UUID(int=9)
    task = AgentTask(
        task_id="k1",
        agent_id="knowledge",
        input={"goal": GOAL, "proof_node_id": str(node), "ignored": "x"},
    )
    agents = {"knowledge": KnowledgeAgent(src)}
    status = asyncio.run(Orchestrator(run, sink, agents).execute([task]))
    assert status is RunStatus.COMPLETED
    (event,) = [e for e in sink.events if e.type == "knowledge.retrieved"]
    assert event.proof_node_id == node
    premises = event.payload["premises"]
    assert isinstance(premises, list) and isinstance(premises[0], dict)
    assert premises[0]["name"] == "Nat.add_comm"


def test_knowledge_role_may_only_report_retrievals_and_the_method_choice() -> None:
    rights = ROLE_PERMISSIONS[AgentRole.KNOWLEDGE]
    assert rights.events == {"knowledge.retrieved", "strategy.selected"}
    assert rights.tools == ()
    with pytest.raises(PermissionDeniedError):
        check_emit(AgentRole.KNOWLEDGE, "knowledge", "proof.step.verified")
