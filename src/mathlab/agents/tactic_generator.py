"""Tactic Generator: a proof LLM proposes Lean proofs for a target statement (ARCH §6.1; F-07.04).

The generator is an ``Agent`` of the orchestrator (F-07.03). For one task it asks the model for
a complete tactic proof (``by ...``), records every proposal as ``proof.step.proposed`` and hands
it to the verification engine. A failed check becomes ``proof.step.rejected`` with the
F-09.03 classification. What follows depends on the failure class (F-08.07, ``repair``): a
repairable error puts the checker's message into the next prompt, at most ``max_proposals - 1``
repairs; a missing lemma, an exhausted or circular approach, a refuted conjecture or a wrong
formalisation ends the task at once with the matching ``recommended_next_action``.

The generator never claims verification. A proof the checker accepted is reported as part
``proof`` with ``UNRESOLVED`` and handed back as a task for the Verification Agent (F-07.09),
which records the checker result; only then can the proof count as ``VERIFIED``.

Task input (``AgentTask.input``): ``statement_id``, ``statement_hash``, ``lean_statement`` and
``attempt_id``; optional ``goal`` (the current proof state, default the statement) and
``proof_node_id`` (the node of the proof graph the task works on); ``kind`` ``LEMMA`` for a
statement confirmed through ``mathlab.proofs.lemmas.LemmaTargets``, whose accepted proof is handed
to the Verification Agent as a ``LEMMA`` obligation with the node as its id (F-07.07).

``system_prompt`` and ``prompt_version`` let a Strategy Agent steer the generator towards its
method (F-07.07).

With ``max_proposals`` 0 only the candidates are tried and the model is never asked (F-11.11).

Without ``proof_node_id`` the generator opens a root node with ``proof.goal.created`` for
the goal. Every proposal and rejection carries that node in the envelope, so the proof graph
of the run shows the node and the Verification Agent's ``proof.step.verified`` marks it
``VERIFIED`` (F-08.13).

With ``knowledge`` (``knowledge_reuse.TargetLemmas``, already filtered for the run's target as
ADR-0013 requires) the generator looks up verified lemmas once per task (F-10.21, F-10.09).
The prompt lists them as available; a proposed proof that names one gets the lemma inlined as
``have`` and cites it in ``proof.step.proposed.sources``, so ``knowledge_reuse.reuse_counts``
counts the reuse once the checker verified the step. Lean checks the inlined lemma again inside
the new proof.

With ``experience`` (``experience_memory.ExperienceRecall``, F-25.11) the generator searches the
frozen experience of earlier attempts once per task, right before its first model call, and puts
the found successes and failures into every prompt of the task as untrusted data. What it shows
is written as ``knowledge.experience.recalled``, also when nothing was found. A search that fails
ends the task: a run configured with a memory never continues silently without it. Without
``experience`` the prompt is unchanged.

For the ablations of contribution A (F-25.12) ``feedback=False`` starts every proposal anew,
``stop_by_class=False`` spends all proposals whatever class a failure has, and ``budget`` limits
the tokens of a task: a call whose prompt no longer fits is not made, and the proof of a call that
went over the limit is not proposed.

With ``attempts`` the generator writes ``proof.attempt.started`` before its first proposal and
``proof.attempt.finished`` when the task ends, both with the task's ``attempt_id`` (F-07.17).
"""

import asyncio
import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from mathlab.agents.repair import Response, decide
from mathlab.attempt_recording import AttemptLog, AttemptSpec
from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus, PartVerification
from mathlab.core.contracts import RequestContext, VerificationEngine, VerifyRequest, VerifyResponse
from mathlab.core.event_types import (
    ExperienceRecalled,
    ProofGoalCreated,
    ProofStepProposed,
    ProofStepRejected,
    RecalledExperience,
)
from mathlab.core.failures import classify
from mathlab.core.run import WorkflowStep
from mathlab.core.state_snapshot import SnapshotGoal, StateSnapshot
from mathlab.core.tracing import bound_span_attributes
from mathlab.engines.obligations import ObligationKind
from mathlab.knowledge.experience_memory import ExperienceRecall, Recalled
from mathlab.knowledge.knowledge_reuse import ReusableLemma, TargetLemmas, prompt_hint, with_lemmas
from mathlab.model_adapter import InferenceConfig, ModelAdapter, ModelRequest
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.permissions import AgentRole, Tool
from mathlab.untrusted import ExternalKind, as_data, with_data_rule

VERSION = "0.1.0"
PROMPT_VERSION = "tactic-generator-v2"
SYSTEM_PROMPT = with_data_rule(
    "You are a Lean 4 and Mathlib expert. Given a theorem statement, reply with a complete "
    "tactic proof only: start with `by`, no explanation, no code fence, no `sorry`."
)
STRATEGY = "complete-proof"
"""Strategy of the attempts the generator records (F-07.17)."""
VERIFICATION_AGENT = "verification-agent"
"""Agent that records checker results (F-07.09); receives accepted proofs."""

_FENCE = re.compile(r"```(?:lean4?|)\s*\n(.*?)```", re.S)


def record_check_usage(ctx: AgentContext, response: VerifyResponse) -> None:
    """Write the measured CPU time of one Lean check as ``usage.recorded`` (F-09.08).

    Nothing is written if the checker did not measure it; an unmeasured value stays unknown.
    """
    if response.cpu_seconds is not None:
        ctx.record_usage(Tool.LEAN_VERIFY.value, cpu_seconds=response.cpu_seconds)


class TacticInput(BaseModel):
    """Validated ``AgentTask.input`` of a generator task."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    statement_id: UUID
    statement_hash: str = Field(min_length=1)
    lean_statement: str = Field(min_length=1)
    attempt_id: UUID
    goal: str | None = None
    proof_node_id: UUID | None = None
    kind: ObligationKind = ObligationKind.STEP
    candidates: tuple[str, ...] = ()
    """Fixed Lean proofs tried first, without a model call and outside ``max_proposals``."""


def extract_proof(text: str) -> str:
    """The proof part of a model reply: code fence content if any, starting at ``by``."""
    match = _FENCE.search(text)
    body = (match.group(1) if match else text).strip()
    start = body.find("by")
    return body[start:].strip() if start >= 0 else body


def fingerprint(goal: str) -> str:
    return "sha256:" + hashlib.sha256(goal.encode("utf-8")).hexdigest()


def accepted(response: VerifyResponse) -> bool:
    return (
        response.valid_steps > 0 and response.invalid_steps == 0 and not response.unresolved_goals
    )


@dataclass(frozen=True)
class TokenBudget:
    """Tokens one task may use: the prompts as ``count`` measures them and the reported output."""

    limit: int
    count: Callable[[str], int]


@dataclass
class _Progress:
    """Search state of one task, kept across a cancel-and-requeue by a pause."""

    proposals: int = 0
    spent: int = 0
    """Tokens counted against the ``TokenBudget``."""
    feedback: str | None = None
    pending: tuple[UUID, str] | None = None
    """A proposal already written as ``proof.step.proposed`` but not yet judged."""
    tried: int = 0
    """How many portfolio candidates were proposed."""
    candidate: bool = False
    """Whether ``pending`` is a portfolio candidate rather than a model reply."""
    node: UUID | None = None
    """The proof node the task works on, once known or written."""
    lemmas: tuple[ReusableLemma, ...] | None = None
    """Verified lemmas found for the target, once looked up."""
    experience: tuple[Recalled, ...] | None = None
    """Experience shown in the prompts of the task, once searched."""


class TacticGenerator:
    """Proposes complete Lean proofs and lets the verification engine judge them."""

    def __init__(
        self,
        model: ModelAdapter,
        verifier: VerificationEngine,
        *,
        model_name: str,
        max_proposals: int = 3,
        timeout_seconds: float = 300.0,
        attempts: AttemptSpec | None = None,
        system_prompt: str = SYSTEM_PROMPT,
        prompt_version: str = PROMPT_VERSION,
        knowledge: TargetLemmas | None = None,
        experience: ExperienceRecall | None = None,
        feedback: bool = True,
        stop_by_class: bool = True,
        budget: TokenBudget | None = None,
    ) -> None:
        if max_proposals < 0:
            raise ValueError("max_proposals must not be negative")
        self._model = model
        self._verifier = verifier
        self._attempts = (
            None
            if attempts is None
            else AttemptLog(attempts, agent_version=VERSION, strategy_id=STRATEGY)
        )
        self._config = InferenceConfig(
            model=model_name,
            system_prompt=with_data_rule(system_prompt),
            prompt_version=prompt_version,
        )
        self.max_proposals = max_proposals
        self.timeout_seconds = timeout_seconds
        self._progress: dict[str, _Progress] = {}
        self._knowledge = knowledge
        self._experience = experience
        self._feedback = feedback
        self._stop_by_class = stop_by_class
        self._budget = budget

    @property
    def inference(self) -> InferenceConfig:
        """Model and inference settings, shown on the agent card (F-18.02)."""
        return self._config

    role = AgentRole.TACTIC_GENERATOR
    """Proposes and pre-checks proofs; it may not write verification results (F-24.02)."""

    @property
    def version(self) -> str:
        return VERSION

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        data = TacticInput.model_validate(task.input)
        goal = data.goal or data.lean_statement
        # A pause can cancel this coroutine and requeue the task (F-07.03). The progress kept
        # here lets the rerun continue at its checkpoint: same count, same feedback, and a
        # proposal already written is verified instead of asked for again (F-20.01).
        progress = self._progress.setdefault(task.task_id, _Progress())
        if progress.node is None:
            if data.proof_node_id is None:
                node = uuid4()
                ctx.emit(
                    "proof.goal.created",
                    # The node states what is checked; ``goal`` only guides the model.
                    ProofGoalCreated(proof_node_id=node, goal=data.lean_statement),
                    proof_node_id=node,
                )
                progress.node = node
            else:
                progress.node = data.proof_node_id
        node = progress.node
        # The state of this task is its one goal: open before a step and after a rejected one,
        # closed after an accepted one (F-17.12).
        before = StateSnapshot(goals=(SnapshotGoal(proof_node_id=node, goal=data.lean_statement),))
        if progress.lemmas is None:
            progress.lemmas = (
                () if self._knowledge is None else self._knowledge.find(data.lean_statement)
            )
        lemmas = progress.lemmas
        if self._attempts is not None:
            self._attempts.start(ctx, data.attempt_id, data.statement_id, self._config)
        while (
            progress.proposals < self.max_proposals
            or progress.pending is not None
            or progress.tried < len(data.candidates)
        ):
            if progress.pending is None and progress.tried < len(data.candidates):
                # A portfolio candidate costs no model call; a rejection moves on to the
                # next one without feedback and without spending a proposal.
                await ctx.checkpoint()
                proof, sources = with_lemmas(data.candidates[progress.tried], lemmas)
                step_id = uuid4()
                ctx.emit(
                    "proof.step.proposed",
                    ProofStepProposed(
                        step_id=step_id,
                        attempt_id=data.attempt_id,
                        tactic=proof,
                        state_before_fingerprint=before.fingerprint,
                        raw_response="",
                        sources=sources,
                        library_references=(),
                        state_before=before,
                    ),
                    proof_node_id=node,
                )
                progress.tried += 1
                progress.candidate = True
                progress.pending = (step_id, proof)
            elif progress.pending is None:
                await ctx.checkpoint()
                if self._experience is not None and progress.experience is None:
                    progress.experience = await self._recall(self._experience, data, ctx, node)
                prompt = self._prompt(
                    data.lean_statement,
                    goal,
                    progress.feedback if self._feedback else None,
                    lemmas,
                    progress.experience or (),
                )
                sent = 0
                if self._budget is not None:
                    sent = self._budget.count(f"{self._config.system_prompt}\n{prompt}")
                    if progress.spent + sent > self._budget.limit:
                        return self._over_budget(task, ctx, data.attempt_id)
                with ctx.tool(Tool.MODEL_COMPLETE):
                    call = await self._model.complete(
                        ModelRequest(prompt=prompt, config=self._config),
                        self._ctx(ctx, task),
                    )
                    ctx.record_model_call(_tokens(call.input_tokens, call.output_tokens))
                    if self._attempts is not None:
                        self._attempts.model_call(data.attempt_id, call)
                    ctx.record_usage(
                        Tool.MODEL_COMPLETE.value,
                        model=call.model_version,
                        input_tokens=call.input_tokens,
                        output_tokens=call.output_tokens,
                        cost=call.cost,
                        gpu_seconds=call.gpu_seconds,
                    )
                if self._budget is not None:
                    if call.output_tokens is None:
                        raise ValueError("a token budget needs the output tokens of every call")
                    progress.spent += sent + call.output_tokens
                    if progress.spent > self._budget.limit:
                        return self._over_budget(task, ctx, data.attempt_id)
                proof, sources = with_lemmas(extract_proof(call.text), lemmas)
                step_id = uuid4()
                ctx.emit(
                    "proof.step.proposed",
                    ProofStepProposed(
                        step_id=step_id,
                        attempt_id=data.attempt_id,
                        tactic=proof or "<empty>",
                        state_before_fingerprint=before.fingerprint,
                        raw_response=call.text,
                        sources=sources,
                        library_references=(),
                        state_before=before,
                    ),
                    proof_node_id=node,
                )
                progress.proposals += 1
                progress.candidate = False
                progress.pending = (step_id, proof)
            step_id, proof = progress.pending
            await ctx.checkpoint()
            with (
                bound_span_attributes(proof_node_id=str(node), attempt_id=str(data.attempt_id)),
                ctx.tool(Tool.LEAN_VERIFY),
            ):
                response = await self._verifier.verify(
                    VerifyRequest(
                        statement_id=data.statement_id,
                        statement_hash=data.statement_hash,
                        lean_code=data.lean_statement,
                        proof_code=proof,
                    ),
                    self._ctx(ctx, task),
                )
            record_check_usage(ctx, response)
            progress.pending = None
            if accepted(response):
                del self._progress[task.task_id]
                self._finish(ctx, data.attempt_id, "proof_accepted", 0)
                ctx.hand_back(
                    AgentTask(
                        task_id=f"{task.task_id}-verify-{step_id}",
                        agent_id=VERIFICATION_AGENT,
                        workflow_step=WorkflowStep.RECORD_PROGRESS,
                        input={
                            **{k: v for k, v in task.input.items() if k != "candidates"},
                            # A lemma is identified by its node (F-08.14), a step by its id.
                            "step_id": str(node if data.kind is ObligationKind.LEMMA else step_id),
                            "proof_code": proof,
                            "proof_node_id": str(node),
                            "state_before": before.model_dump(mode="json"),
                            "state_after": StateSnapshot(goals=()).model_dump(mode="json"),
                        },
                    )
                )
                return self._message(
                    task, AgentResultStatus.PARTIAL_SUCCESS, 0, "record verification"
                )
            progress.feedback = "\n".join(response.messages) or "the checker rejected the proof"
            failure_class = classify(progress.feedback).failure_class
            ctx.emit(
                "proof.step.rejected",
                ProofStepRejected(
                    step_id=step_id,
                    failure_code=failure_class.failure_code,
                    message=progress.feedback,
                    state_after_fingerprint=before.fingerprint,
                    state_after=before,
                ),
                proof_node_id=node,
            )
            if progress.candidate:
                progress.feedback = None
                continue
            if not self._stop_by_class:
                continue
            decision = decide(failure_class, progress.proposals - 1, self.max_proposals - 1)
            if decision.response is not Response.REPAIR:
                del self._progress[task.task_id]
                reason = (
                    "proposals_exhausted"
                    if progress.proposals >= self.max_proposals
                    else decision.response.value.lower()
                )
                self._finish(ctx, data.attempt_id, reason, 1)
                return self._message(task, AgentResultStatus.FAILURE, 1, decision.next_action)
        # Reached when the candidates ran out and the proposal limit was already spent.
        del self._progress[task.task_id]
        self._finish(ctx, data.attempt_id, "proposals_exhausted", 1)
        return self._message(task, AgentResultStatus.FAILURE, 1, "change strategy")

    async def _recall(
        self,
        experience: ExperienceRecall,
        data: TacticInput,
        ctx: AgentContext,
        node: UUID,
    ) -> tuple[Recalled, ...]:
        """Search the experience memory and record what the prompts will show."""
        # The embedder is a network call; other agents keep running meanwhile.
        found = await asyncio.to_thread(experience.find, data.lean_statement)
        ctx.emit(
            "knowledge.experience.recalled",
            ExperienceRecalled(
                attempt_id=data.attempt_id,
                memory_hash=experience.memory_hash,
                embedder=experience.embedder,
                successes_requested=experience.limits.successes,
                failures_requested=experience.limits.failures,
                entries=tuple(
                    RecalledExperience(
                        entry_id=entry.entry_id,
                        kind=entry.kind.value,
                        similarity=entry.similarity,
                        text=entry.text,
                        source_run_id=entry.run_id,
                        source_step_id=entry.step_id,
                    )
                    for entry in found
                ),
            ),
            proof_node_id=node,
        )
        return found

    def _over_budget(
        self, task: AgentTask, ctx: AgentContext, attempt_id: UUID
    ) -> AgentResultMessage:
        del self._progress[task.task_id]
        self._finish(ctx, attempt_id, "token_budget", 1)
        return self._message(task, AgentResultStatus.FAILURE, 1, "change strategy")

    def _finish(self, ctx: AgentContext, attempt_id: UUID, reason: str, remaining: int) -> None:
        if self._attempts is not None:
            self._attempts.finish(ctx, attempt_id, reason, remaining)

    def _prompt(
        self,
        statement: str,
        goal: str,
        feedback: str | None,
        lemmas: tuple[ReusableLemma, ...] = (),
        experience: tuple[Recalled, ...] = (),
    ) -> str:
        prompt = f"Prove this Lean 4 theorem:\n\n{statement}\n"
        prompt += prompt_hint(lemmas)
        prompt += _experience_hint(experience)
        if goal != statement:
            prompt += f"\nCurrent goal:\n{goal}\n"
        if feedback:
            prompt += (
                "\nYour previous proof failed with this checker output:\n"
                f"{as_data(feedback, ExternalKind.TOOL_OUTPUT, source='lean')}\n\n"
                "Give a corrected proof."
            )
        return prompt

    def _ctx(self, ctx: AgentContext, task: AgentTask) -> RequestContext:
        return RequestContext(
            trace_id=ctx.trace_id,
            idempotency_key=f"{task.task_id}:{ctx.execution_id}:{uuid4()}",
            timeout_seconds=self.timeout_seconds,
        )

    def _message(
        self, task: AgentTask, status: AgentResultStatus, remaining: int, next_action: str
    ) -> AgentResultMessage:
        return AgentResultMessage(
            task_id=task.task_id,
            agent=task.agent_id,
            status=status,
            method="complete-proof",
            verification={"proof": PartVerification.UNRESOLVED},
            evidence_ids=(),
            generated_lemmas=(),
            remaining_goals=remaining,
            recommended_next_action=next_action,
        )


def _experience_hint(experience: tuple[Recalled, ...]) -> str:
    """The prompt part with the recalled entries; empty without entries."""
    if not experience:
        return ""
    blocks = (
        as_data(e.text, ExternalKind.TOOL_OUTPUT, source=f"experience-{e.kind.value.lower()}")
        for e in experience
    )
    return (
        "\nExperience from proof attempts at other theorems, as a hint only:\n"
        + "\n".join(blocks)
        + "\n"
    )


def _tokens(input_tokens: int | None, output_tokens: int | None) -> int | None:
    if input_tokens is None and output_tokens is None:
        return None
    return (input_tokens or 0) + (output_tokens or 0)


__all__ = [
    "PROMPT_VERSION",
    "SYSTEM_PROMPT",
    "VERIFICATION_AGENT",
    "TacticGenerator",
    "TacticInput",
    "TokenBudget",
    "extract_proof",
]
