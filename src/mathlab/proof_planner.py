"""Proof Planner: a reasoning LLM splits a theorem into subgoals (ARCH §6.1; F-07.06).

The planner is an ``Agent`` of the orchestrator (F-07.03). For one task it asks the model for a
plan, one subgoal per line in the form ``have name : proposition``, and transfers it into the
AND-OR graph (F-08.02):

* the goal node: ``proof_node_id`` from the input, or a new root with ``proof.goal.created``;
* one ``proof.expansion.created`` with ``action_kind`` ``PLAN`` and the plan text as action;
  it is the AND node, all subgoals must be proven;
* one ``proof.goal.created`` per subgoal whose ``parent_node_id`` is the expansion.

A reply without a parsable subgoal is not written to the graph; the next prompt says why, up to
``max_plans`` replies. The planner proves nothing and checks nothing: its result lists the open
subgoals as ``remaining_goals`` and recommends proving them. Whether a subgoal holds is decided
only by the verification engine.

Task input (``AgentTask.input``): as for the Tactic Generator (``TacticInput``).
"""

import re
from dataclasses import dataclass
from uuid import UUID, uuid4

from mathlab.agents.tactic_generator import TacticInput
from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus
from mathlab.core.contracts import RequestContext
from mathlab.core.event_types import ProofExpansionCreated, ProofGoalCreated
from mathlab.model_adapter import InferenceConfig, ModelAdapter, ModelRequest
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.permissions import AgentRole, Tool

VERSION = "0.1.0"
PROMPT_VERSION = "proof-planner-v1"
ACTION_KIND = "PLAN"
"""``action_kind`` of the expansion that holds a plan's subgoals."""
SYSTEM_PROMPT = (
    "You are a Lean 4 and Mathlib expert who plans proofs. Split the theorem into the "
    "intermediate facts a proof needs. Reply with one subgoal per line in the form "
    "`have name : proposition`, in proof order, no proofs, no explanation, no code fence."
)
MAX_SUBGOALS = 12

_HAVE = re.compile(r"^\s*(?:[-*]\s*|\d+[.)]\s*)?have\s+([A-Za-z_][\w']*)\s*:\s*(.+?)\s*$")


@dataclass(frozen=True)
class Subgoal:
    name: str
    proposition: str


def parse_plan(text: str) -> tuple[Subgoal, ...]:
    """The subgoals of a model reply; lines that are not ``have name : proposition`` are ignored.

    A trailing ``:= ...`` or ``by ...`` is cut off; duplicate names keep the first line.
    """
    subgoals: dict[str, Subgoal] = {}
    for line in text.replace("```lean", "").replace("```", "").splitlines():
        match = _HAVE.match(line)
        if match is None:
            continue
        proposition = re.split(r"\s*:=|\s+by\s", match[2], maxsplit=1)[0].strip()
        if proposition and match[1] not in subgoals:
            subgoals[match[1]] = Subgoal(match[1], proposition)
    return tuple(subgoals.values())[:MAX_SUBGOALS]


class ProofPlanner:
    """Splits a goal into subgoals and writes them as an expansion of the goal node."""

    role = AgentRole.GENERAL
    """Writes goals and expansions; never proposals or verification results."""

    def __init__(
        self,
        model: ModelAdapter,
        *,
        model_name: str,
        max_plans: int = 2,
        timeout_seconds: float = 300.0,
    ) -> None:
        if max_plans < 1:
            raise ValueError("max_plans must be at least 1")
        self._model = model
        self._config = InferenceConfig(
            model=model_name, system_prompt=SYSTEM_PROMPT, prompt_version=PROMPT_VERSION
        )
        self.max_plans = max_plans
        self.timeout_seconds = timeout_seconds

    @property
    def inference(self) -> InferenceConfig:
        return self._config

    @property
    def version(self) -> str:
        return VERSION

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        data = TacticInput.model_validate(task.input)
        goal = data.goal or data.lean_statement
        feedback: str | None = None
        for _ in range(self.max_plans):
            await ctx.checkpoint()
            with ctx.tool(Tool.MODEL_COMPLETE):
                call = await self._model.complete(
                    ModelRequest(
                        prompt=_prompt(data.lean_statement, goal, feedback), config=self._config
                    ),
                    RequestContext(
                        trace_id=ctx.trace_id,
                        idempotency_key=f"{task.task_id}:{ctx.execution_id}:{uuid4()}",
                        timeout_seconds=self.timeout_seconds,
                    ),
                )
                tokens = None
                if call.input_tokens is not None or call.output_tokens is not None:
                    tokens = (call.input_tokens or 0) + (call.output_tokens or 0)
                ctx.record_model_call(tokens)
                ctx.record_usage(
                    Tool.MODEL_COMPLETE.value,
                    model=call.model_version,
                    input_tokens=call.input_tokens,
                    output_tokens=call.output_tokens,
                    cost=call.cost,
                    gpu_seconds=call.gpu_seconds,
                )
            subgoals = parse_plan(call.text)
            if subgoals:
                self._write(ctx, data.proof_node_id, goal, subgoals)
                return _message(
                    task, AgentResultStatus.PARTIAL_SUCCESS, len(subgoals), "prove subgoals"
                )
            feedback = "no line had the form `have name : proposition`"
        return _message(task, AgentResultStatus.FAILURE, 1, "change strategy")

    def _write(
        self, ctx: AgentContext, node: UUID | None, goal: str, subgoals: tuple[Subgoal, ...]
    ) -> None:
        if node is None:
            node = uuid4()
            ctx.emit(
                "proof.goal.created",
                ProofGoalCreated(proof_node_id=node, goal=goal),
                proof_node_id=node,
            )
        expansion = uuid4()
        ctx.emit(
            "proof.expansion.created",
            ProofExpansionCreated(
                expansion_id=expansion,
                goal_node_id=node,
                action_kind=ACTION_KIND,
                action="\n".join(f"have {s.name} : {s.proposition}" for s in subgoals),
            ),
            proof_node_id=node,
        )
        for subgoal in subgoals:
            child = uuid4()
            ctx.emit(
                "proof.goal.created",
                ProofGoalCreated(
                    proof_node_id=child, goal=subgoal.proposition, parent_node_id=expansion
                ),
                proof_node_id=child,
            )


def _prompt(statement: str, goal: str, feedback: str | None) -> str:
    prompt = f"Plan a proof of this Lean 4 theorem:\n\n{statement}\n"
    if goal != statement:
        prompt += f"\nCurrent goal:\n{goal}\n"
    if feedback:
        prompt += f"\nYour previous plan could not be used: {feedback}.\n"
    return prompt


def _message(
    task: AgentTask, status: AgentResultStatus, remaining: int, next_action: str
) -> AgentResultMessage:
    return AgentResultMessage(
        task_id=task.task_id,
        agent=task.agent_id,
        status=status,
        method="plan",
        verification={},
        evidence_ids=(),
        generated_lemmas=(),
        remaining_goals=remaining,
        recommended_next_action=next_action,
    )


__all__ = [
    "ACTION_KIND",
    "PROMPT_VERSION",
    "SYSTEM_PROMPT",
    "ProofPlanner",
    "Subgoal",
    "parse_plan",
]
