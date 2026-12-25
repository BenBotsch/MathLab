"""A verdict counts only at a node that states the checked statement (F-08.20)."""

import asyncio
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from mathlab.agents.verification_agent import VerificationAgent
from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus
from mathlab.core.event_types import ProofGoalCreated
from mathlab.orchestrator import Agent, AgentContext, AgentTask, Orchestrator
from mathlab.storage.artifacts import FileSystemArtifactStore
from test_api_control import MemoryStore, make_run

CHECKED = "theorem target : True"
NODE = UUID(int=1)


class Planner:
    """Opens a node with ``goal`` and hands a proof of ``CHECKED`` to it for verification."""

    version = "0"

    def __init__(self, goal: str, kind: str) -> None:
        self.goal = goal
        self.kind = kind

    async def run(self, task: AgentTask, ctx: AgentContext) -> Any:
        ctx.emit(
            "proof.goal.created",
            ProofGoalCreated(proof_node_id=NODE, goal=self.goal),
            proof_node_id=NODE,
        )
        ctx.hand_back(
            AgentTask(
                task_id="verify",
                agent_id="verification-agent",
                input={
                    "statement_id": str(uuid4()),
                    "statement_hash": "h",
                    "lean_statement": CHECKED,
                    "proof_code": "by trivial",
                    # A lemma is identified by its node, so ``step_id`` alone names it.
                    "step_id": str(NODE if self.kind == "LEMMA" else uuid4()),
                    "proof_node_id": None if self.kind == "LEMMA" else str(NODE),
                    "kind": self.kind,
                },
            )
        )
        return AgentResultMessage(
            task_id=task.task_id,
            agent=task.agent_id,
            status=AgentResultStatus.SUCCESS,
            method="stub",
            verification={},
            evidence_ids=(),
            generated_lemmas=(),
            remaining_goals=0,
            recommended_next_action=None,
        )


class Checker:
    def __init__(self) -> None:
        self.calls = 0

    async def check_outcome(self, *args: Any, **kwargs: Any) -> Any:
        self.calls += 1
        raise RuntimeError("the checker was asked")


def run(tmp_path: Path, goal: str, kind: str) -> tuple[MemoryStore, Checker]:
    store, checker = MemoryStore(), Checker()
    agents: dict[str, Agent] = {
        "planner": Planner(goal, kind),
        "verification-agent": VerificationAgent(
            checker,  # type: ignore[arg-type]
            FileSystemArtifactStore(tmp_path),
        ),
    }
    asyncio.run(
        Orchestrator(make_run(), store, agents).execute(
            [AgentTask(task_id="t", agent_id="planner")]
        )
    )
    return store, checker


@pytest.mark.parametrize("kind", ["STEP", "LEMMA"])
def test_a_proof_is_not_recorded_at_a_node_with_another_statement(
    tmp_path: Path, kind: str
) -> None:
    store, checker = run(tmp_path, "lemma helper : 1 = 1", kind)
    assert checker.calls == 0
    types = [e.type for e in store.events]
    assert "proof.step.verified" not in types and "lemma.verified" not in types
    assert any("states another goal" in str(e.payload) for e in store.events)


@pytest.mark.parametrize("kind", ["STEP", "LEMMA"])
def test_a_node_stating_the_checked_statement_is_checked(tmp_path: Path, kind: str) -> None:
    _, checker = run(tmp_path, CHECKED, kind)
    assert checker.calls == 1


def test_a_spelling_that_differs_only_in_line_ends_states_the_same_statement(
    tmp_path: Path,
) -> None:
    """A lemma target keeps the text of its first spelling (``LemmaTargets.confirm``)."""
    _, checker = run(tmp_path, f"\n{CHECKED}   \r\n", "LEMMA")
    assert checker.calls == 1
