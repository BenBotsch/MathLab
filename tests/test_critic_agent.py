"""Critic Agent and independent review (F-07.10)."""

import asyncio
from datetime import UTC, datetime
from typing import Any, ClassVar
from uuid import UUID, uuid4

import pytest

from mathlab.agents.critic_agent import CriticAgent, parse_findings, rule_findings
from mathlab.core.contracts import RequestContext
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import validate_payload
from mathlab.core.run import OperatingMode, Run, RunBudget, RunStatus
from mathlab.model_adapter import FakeModelAdapter, ModelAdapter
from mathlab.orchestrator import AgentTask, Orchestrator
from mathlab.permissions import ROLE_PERMISSIONS, AgentRole, PermissionDeniedError, check_emit
from mathlab.storage.events import EventDraft

NOW = datetime(2026, 12, 6, tzinfo=UTC)

CIRCULAR = (
    "theorem add_comm' (a b : Nat) : a + b = b + a",
    "by\n  exact add_comm' a b",
)
MISSING = (
    "theorem pos_sq (x : Int) : 0 < x * x",
    "by\n  nlinarith [hx]",
)
SOUND = (
    "theorem le_sq (x : Int) (hx : 0 ≤ x) : x ≤ x * x + x",
    "by\n  intro\n  have h2 : 0 ≤ x * x := mul_self_nonneg x\n  obtain ⟨k, hk⟩ := ⟨x, rfl⟩\n"
    "  induction k with\n  | zero => nlinarith [hx, h2, hk]\n  | succ n ih => nlinarith",
)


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


def review(
    statement: str, proof: str, model: ModelAdapter | None = None, **extra: Any
) -> MemorySink:
    sink = MemorySink()
    run = Run(
        id=uuid4(),
        version=1,
        created_at=NOW,
        problem_id=UUID(int=2),
        mode=OperatingMode.BLIND_REDISCOVERY,
        budget=RunBudget(max_model_calls=5, max_runtime_seconds=900),
    )
    critic = CriticAgent(model, model_name=None if model is None else "claude-opus-5-5")
    task = AgentTask(
        task_id="c1",
        agent_id="critic",
        input={
            "statement_id": str(UUID(int=4)),
            "lean_statement": statement,
            "proof_code": proof,
            "step_id": str(UUID(int=8)),
            **extra,
        },
    )
    status = asyncio.run(Orchestrator(run, sink, {"critic": critic}).execute([task]))
    assert status is RunStatus.COMPLETED
    return sink


def kinds(sink: MemorySink) -> list[str]:
    (critique,) = sink.of("proof.critique.reported")
    return [f["kind"] for f in critique["findings"]]


def test_a_circular_proof_is_flagged() -> None:
    sink = review(*CIRCULAR)
    assert kinds(sink) == ["CIRCULAR_REASONING"]
    message = sink.of("agent.result.reported")[0]["message"]
    assert message["remaining_goals"] == 1 and message["recommended_next_action"] == "repair proof"


def test_a_proof_with_a_missing_assumption_is_flagged() -> None:
    sink = review(*MISSING)
    assert kinds(sink) == ["MISSING_ASSUMPTION"]
    assert "`hx`" in sink.of("proof.critique.reported")[0]["findings"][0]["message"]


def test_a_sound_proof_gets_no_rule_finding() -> None:
    assert rule_findings(*SOUND) == ()
    sink = review(*SOUND)
    assert kinds(sink) == []
    assert sink.of("agent.result.reported")[0]["message"]["recommended_next_action"] is None


def test_gaps_and_qualified_names_are_told_apart() -> None:
    statement = "theorem t (a : Nat) : a = a"
    assert [f.kind for f in rule_findings(statement, "by\n  sorry")] == ["GAP"]
    # A namespaced lemma with the same last component is not the theorem itself.
    assert rule_findings(statement, "by exact Nat.t a") == ()


def test_model_findings_are_added_and_the_prompt_holds_only_statement_and_proof() -> None:
    class Spy(FakeModelAdapter):
        prompts: ClassVar[list[str]] = []

        async def complete(self, request: Any, ctx: RequestContext) -> Any:
            self.prompts.append(request.prompt)
            return await super().complete(request, ctx)

    model = Spy(["PROBLEMATIC_STEP: nlinarith hides the case split\nnot a finding\nNONE"])
    sink = review(
        *SOUND,
        model=model,
        raw_response="I reasoned that the claim is obvious",
        rationale="generator notes",
    )
    (critique,) = sink.of("proof.critique.reported")
    assert [(f["kind"], f["source"]) for f in critique["findings"]] == [
        ("PROBLEMATIC_STEP", "model")
    ]
    assert critique["model_version"] == "claude-opus-5-5"
    (sent,) = model.prompts
    assert SOUND[0] in sent and SOUND[1] in sent
    assert "obvious" not in sent and "generator notes" not in sent


def test_parse_findings_accepts_spaced_kinds_and_bullets() -> None:
    found = parse_findings("- missing assumption: needs x ≠ 0\nCIRCULAR_REASONING:\nGAP: step 3")
    assert [(f.kind, f.message) for f in found] == [
        ("MISSING_ASSUMPTION", "needs x ≠ 0"),
        ("GAP", "step 3"),
    ]


def test_the_critic_cannot_verify_propose_or_check() -> None:
    rights = ROLE_PERMISSIONS[AgentRole.CRITIC]
    assert rights.events == {"proof.critique.reported"}
    assert [g.tool.value for g in rights.tools] == ["model.complete"]
    for event in ("proof.step.verified", "proof.step.proposed", "lemma.verified"):
        with pytest.raises(PermissionDeniedError):
            check_emit(AgentRole.CRITIC, "critic", event)


def test_model_and_model_name_go_together() -> None:
    with pytest.raises(ValueError, match="together"):
        CriticAgent(FakeModelAdapter([]))
