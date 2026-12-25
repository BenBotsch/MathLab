"""Explanation Agent: a checked proof in natural language (ARCH §6.2, §14.3; F-13.02).

The agent gets the accepted steps and concepts of an archived proof (``proof_steps``, F-13.01)
and asks the model for one text per :class:`Depth`. Every paragraph of a reply names the step or
lemma it is about or is marked unproven (``proofs.claims``, F-13.03). Every text is stored as an
immutable :class:`Explanation` artifact and announced by ``explanation.created``. New content of
one proof and depth is a new version naming its predecessor; equal content creates none.

A text is not checked and proves nothing: the role ``EXPLANATION`` may call the model and write
``explanation.created``, nothing else.

The task input takes ``steps`` (a dumped ``ProofSteps``), ``natural_statement`` and ``previous``,
the ``explanation.created`` payloads that exist for the run.
"""

import json
from typing import Literal
from uuid import UUID, uuid4, uuid5

from pydantic import BaseModel, ConfigDict, Field, field_validator

from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus
from mathlab.core.contracts import RequestContext
from mathlab.core.event_types import ExplanationCreated
from mathlab.engines.verification_archive import JSON_MEDIA_TYPE
from mathlab.model_adapter import InferenceConfig, ModelAdapter, ModelRequest, prompt_sha256
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.permissions import AgentRole, Tool
from mathlab.proofs.claims import Paragraph, render, split_claims
from mathlab.proofs.proof_steps import ProofSteps
from mathlab.storage.artifacts import ArtifactStore
from mathlab.untrusted import ExternalKind, as_data, with_data_rule

VERSION = "0.2.0"
PROMPT_VERSION = "explanation-v2"
MAX_PROOF_CHARS = 24_000
Depth = Literal["BEGINNER", "EXPERT"]
DEPTHS: tuple[Depth, ...] = ("BEGINNER", "EXPERT")
_NAMESPACE = UUID("8a1f6c2e-3b47-4f0d-9c55-6e2d8b7a1c39")

_COMMON = (
    "You explain a proof that the Lean checker has accepted. Write in the language of the "
    "informal statement. Follow the given steps in order and claim nothing they do not contain. "
    "Write formulas in LaTeX between dollar signs. Reply with the explanation only. Write short "
    "paragraphs without headings, separated by blank lines. End every paragraph with one tag "
    "that names what it is about: [[step 2]] or [[step 2, 3]] with the step numbers, "
    "[[lemma Name]] with a Lean name from the proof, [[statement]] for the statement itself, or "
    "[[none]] for anything else, such as your own examples, intuition or additional facts. "
    "Separate several of these inside one tag with a semicolon."
)
SYSTEM_PROMPTS: dict[Depth, str] = {
    "BEGINNER": with_data_rule(
        f"{_COMMON} The reader is a beginner: explain every concept when it first appears, say "
        "why each step is taken and avoid Lean syntax."
    ),
    "EXPERT": with_data_rule(
        f"{_COMMON} The reader is an expert: be brief, name the method and the key lemmas by "
        "their Lean names and skip routine calculation."
    ),
}


class Explanation(BaseModel):
    """One immutable version of the explanation of one proof at one depth."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    explanation_id: UUID
    verification_result_id: UUID
    statement_hash: str
    depth: Depth
    version: int = Field(ge=1)
    previous_explanation_id: UUID | None
    paragraphs: tuple[Paragraph, ...] = Field(min_length=1)
    text: str = Field(min_length=1)
    """The paragraphs as shown, each with its reference or the mark that it is unproven."""
    model_version: str
    prompt_version: str
    prompt_sha256: str
    checked: Literal[False] = False
    """The text is no proof and no wording in it was checked."""


class ExplanationInput(BaseModel):
    """What the agent reads from ``AgentTask.input``; every other key is dropped."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    natural_statement: str = Field(min_length=1)
    steps: ProofSteps
    previous: tuple[ExplanationCreated, ...] = ()

    @field_validator("previous", mode="before")
    @classmethod
    def _from_json(cls, value: object) -> object:
        # Task input is JSON; the strict payload model reads its UUIDs from JSON only.
        if not isinstance(value, list):
            return value
        return tuple(ExplanationCreated.model_validate_json(json.dumps(item)) for item in value)


def prompt(data: ExplanationInput) -> str:
    """Statement, concepts and accepted steps; the same for both depths."""
    proof = data.steps
    lines = [f"Formal statement:\n{proof.statement}", "", "Concepts:"]
    lines += [f"- {c.name}: {c.type}" + (f" ({c.doc})" if c.doc else "") for c in proof.concepts]
    lines += ["", "Accepted steps:"]
    for step in proof.steps:
        lines.append(f"{step.index + 1}. {step.text}")
        lines += [f"   goal before: {g.target}" for g in step.goals_before]
        lines += [f"   goal after: {g.target}" for g in step.goals_after]
        if step.depends_on:
            lines.append(f"   builds on: {', '.join(str(i + 1) for i in step.depends_on)}")
        if step.premises:
            lines.append(f"   uses: {', '.join(p.name for p in step.premises if p.cited)}")
    return "\n\n".join(
        (
            "Informal statement:",
            as_data(data.natural_statement, ExternalKind.PROBLEM_TEXT),
            "Checked proof:",
            as_data(
                "\n".join(lines),
                ExternalKind.TOOL_OUTPUT,
                source="lean",
                max_chars=MAX_PROOF_CHARS,
            ),
        )
    )


class ExplanationAgent:
    """Writes both depths of explanation for one checked proof."""

    role = AgentRole.EXPLANATION

    def __init__(
        self,
        model: ModelAdapter,
        store: ArtifactStore,
        *,
        model_name: str,
        timeout_seconds: float = 300.0,
    ) -> None:
        self._model = model
        self._store = store
        self._model_name = model_name
        self.timeout_seconds = timeout_seconds

    @property
    def version(self) -> str:
        return VERSION

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        data = ExplanationInput.model_validate(task.input)
        written: list[str] = []
        for depth in DEPTHS:
            await ctx.checkpoint()
            request = ModelRequest(
                prompt=prompt(data),
                config=InferenceConfig(
                    model=self._model_name,
                    system_prompt=SYSTEM_PROMPTS[depth],
                    prompt_version=PROMPT_VERSION,
                ),
            )
            with ctx.tool(Tool.MODEL_COMPLETE):
                call = await self._model.complete(
                    request,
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
            paragraphs = split_claims(call.text, data.steps)
            if not paragraphs:
                raise ValueError(f"the model returned an empty {depth} explanation")
            created = self._store_version(
                data, depth, paragraphs, call.model_version, prompt_sha256(request)
            )
            if created is not None:
                ctx.emit("explanation.created", created)
                written.append(str(created.explanation_id))
        return AgentResultMessage(
            task_id=task.task_id,
            agent=task.agent_id,
            status=AgentResultStatus.SUCCESS,
            method="explanation",
            verification={},
            evidence_ids=(),
            generated_lemmas=(),
            remaining_goals=0,
            recommended_next_action=None,
        )

    def _store_version(
        self,
        data: ExplanationInput,
        depth: Depth,
        paragraphs: tuple[Paragraph, ...],
        model_version: str,
        sha: str,
    ) -> ExplanationCreated | None:
        """Store ``paragraphs`` as the next version; ``None`` if the latest one says the same."""
        text = render(paragraphs)
        result_id = data.steps.verification_result_id
        earlier = sorted(
            (p for p in data.previous if (p.verification_result_id, p.depth) == (result_id, depth)),
            key=lambda p: p.version,
        )
        latest = earlier[-1] if earlier else None
        if latest is not None:
            old = load_explanation(self._store, latest)
            if (old.text, old.prompt_sha256, old.model_version) == (text, sha, model_version):
                return None
        number = 1 if latest is None else latest.version + 1
        explanation = Explanation(
            explanation_id=uuid5(_NAMESPACE, f"{result_id}:{depth}:{number}"),
            verification_result_id=result_id,
            statement_hash=data.steps.statement_hash,
            depth=depth,
            version=number,
            previous_explanation_id=None if latest is None else latest.explanation_id,
            paragraphs=paragraphs,
            text=text,
            model_version=model_version,
            prompt_version=PROMPT_VERSION,
            prompt_sha256=sha,
        )
        artifact = self._store.put(
            explanation.model_dump_json(indent=2).encode("utf-8"), JSON_MEDIA_TYPE
        )
        return ExplanationCreated(
            explanation_id=explanation.explanation_id,
            verification_result_id=result_id,
            depth=depth,
            version=number,
            previous_explanation_id=explanation.previous_explanation_id,
            artifact=artifact,
            model_version=model_version,
            prompt_version=PROMPT_VERSION,
        )


def load_explanation(store: ArtifactStore, created: ExplanationCreated) -> Explanation:
    """The stored explanation of an ``explanation.created`` event.

    Raises:
        ArtifactNotFoundError, ArtifactIntegrityError: From the store.
    """
    return Explanation.model_validate_json(store.get(created.artifact))


__all__ = [
    "DEPTHS",
    "PROMPT_VERSION",
    "Depth",
    "Explanation",
    "ExplanationAgent",
    "ExplanationInput",
    "load_explanation",
    "prompt",
]
