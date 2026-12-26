"""Autoformalization: a model turns the canonical form into a Lean statement (ARCH §7.1; F-03.04).

``Autoformalizer.formalize`` asks the model for a Lean 4 theorem signature without proof and
elaborates every candidate with ``sorry`` in Lean before anything else sees it. A candidate that
does not elaborate (with ``autoImplicit`` off) goes back to the model with Lean's message, up
to ``max_attempts`` candidates. Only a ``FormalizationOutcome`` with ``statement`` set may go on
to the statement fidelity check (F-03.05); a type-checked statement is neither confirmed nor proven.

``measure`` runs a fixed task set (``benchmarks/formalization/``) and reports the share of
tasks with a type-checked candidate and the Semantic Formalization Accuracy (ARCH §16.3).
A candidate counts as semantically correct only if its structure fingerprint (F-03.07) equals
the reference statement's. The metric is a lower bound: an equivalent candidate in another
form counts as wrong until an automatic fidelity check (F-03.11) can decide more.

``FormalizationAgent`` runs the autoformalizer in a run (F-03.14). Before it formalizes, the
ambiguity gate (F-03.03) must pass: each open relevant ambiguity becomes a
``human.escalation.requested`` with ``AMBIGUOUS_FORMALIZATION``, and the agent waits for the
answer. An answer that names a reading resolves the ambiguity; any other answer is asked again.
The chosen readings go into the prompt.
"""

import json
import re
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus, PartVerification
from mathlab.core.canonical import CanonicalContent, Quantifier, parse_lean
from mathlab.core.contracts import EngineFailureError, RequestContext
from mathlab.core.fingerprint import fingerprint
from mathlab.model_adapter import InferenceConfig, ModelAdapter, ModelCall, ModelRequest
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.problems.ambiguity import (
    Ambiguity,
    AmbiguityPendingError,
    AmbiguityResolution,
    Reading,
    require_unambiguous,
)
from mathlab.untrusted import ExternalKind, as_data, with_data_rule

PROMPT_VERSION = "autoformalizer-v2"
SYSTEM_PROMPT = with_data_rule(
    "You are a Lean 4 and Mathlib expert. Translate the given statement into one Lean theorem "
    "signature: start with `theorem`, give binders and the statement, no `:=`, no proof, no "
    "explanation, no code fence."
)
STRICT = "set_option autoImplicit false in\n"
"""Prefix of every check: without it Lean binds an unknown name as an implicit variable, so a
candidate with a typo would elaborate and change the statement silently."""
DEFAULT_MAX_ATTEMPTS = 3
MAX_FEEDBACK = 500
"""Characters of a Lean message that go back into the next prompt."""

_FENCE = re.compile(r"```(?:lean4?|)\s*\n(.*?)```", re.S)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class StatementChecker(Protocol):
    """Elaborates a statement with ``sorry``.

    ``LeanReplEngine`` (F-04.02) and ``StatementElaborator`` (F-22.10) implement it.
    """

    async def open_goal(self, statement: str, ctx: RequestContext) -> object: ...


class Candidate(_Frozen):
    """One proposed statement and Lean's verdict on its elaboration."""

    statement: str
    error: str | None = None
    """Lean's message if the candidate did not elaborate; ``None`` means it type-checked."""


class FormalizationOutcome(_Frozen):
    candidates: tuple[Candidate, ...]
    calls: tuple[ModelCall, ...]

    @property
    def statement(self) -> str | None:
        """The type-checked candidate, the only one that may go to the fidelity check."""
        last = self.candidates[-1] if self.candidates else None
        return last.statement if last is not None and last.error is None else None


def extract_statement(text: str) -> str:
    """The theorem signature of a model reply: fence content, from ``theorem``, before ``:=``."""
    match = _FENCE.search(text)
    body = (match.group(1) if match else text).strip()
    start = body.find("theorem")
    body = body[start:] if start >= 0 else body
    return body.split(":=", 1)[0].strip()


def describe(content: CanonicalContent) -> str:
    """Plain text of the canonical content for the prompt."""
    lines: list[str] = []
    for v in content.variables:
        kind = "for all" if v.quantifier == Quantifier.UNIVERSAL else "there exists"
        lines.append(f"Variable ({kind}): {v.name}" + (f" : {v.type}" if v.type else ""))
    lines += [f"Hypothesis {h.name}: {h.statement}" for h in content.hypotheses]
    lines.append(f"Goal: {content.goal}")
    lines += [f"Scope: {s}" for s in content.scope]
    lines += [f"Exception: {e}" for e in content.exceptions]
    lines += [f"Context: {c}" for c in content.context]
    return "\n".join(lines)


class Autoformalizer:
    def __init__(
        self,
        model: ModelAdapter,
        checker: StatementChecker,
        config: InferenceConfig,
        *,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self._model = model
        self._checker = checker
        self._config = config
        self._max_attempts = max_attempts

    async def formalize(
        self,
        content: CanonicalContent,
        ctx: RequestContext,
        readings: Sequence[Reading] = (),
        feedback: str | None = None,
    ) -> FormalizationOutcome:
        """Candidates until one elaborates in Lean or ``max_attempts`` is reached.

        ``readings`` are the readings a person chose for ambiguities; the model must follow them.
        ``feedback`` says why an earlier statement that did elaborate was not accepted; it is
        shown as data.
        """
        candidates: list[Candidate] = []
        calls: list[ModelCall] = []
        for _ in range(self._max_attempts):
            call = await self._model.complete(
                ModelRequest(
                    prompt=self._prompt(content, readings, candidates, feedback),
                    config=self._config,
                ),
                ctx,
            )
            calls.append(call)
            statement = extract_statement(call.text)
            if not statement.startswith("theorem"):
                candidates.append(
                    Candidate(statement=statement, error="reply contains no theorem signature")
                )
                continue
            try:
                await self._checker.open_goal(STRICT + statement, ctx)
            except EngineFailureError as err:
                candidates.append(Candidate(statement=statement, error=str(err)[:MAX_FEEDBACK]))
                continue
            candidates.append(Candidate(statement=statement))
            break
        return FormalizationOutcome(candidates=tuple(candidates), calls=tuple(calls))

    def _prompt(
        self,
        content: CanonicalContent,
        readings: Sequence[Reading],
        earlier: Sequence[Candidate],
        feedback: str | None,
    ) -> str:
        # The statement comes from an imported problem or paper, so it is marked as data. The
        # readings are what a person chose, so they stay outside the block as instructions.
        statement = as_data(describe(content), ExternalKind.PROBLEM_TEXT)
        prompt = f"Statement:\n{statement}"
        prompt += "".join(f"\nConfirmed reading: {r.interpretation}" for r in readings)
        if feedback is not None:
            report = as_data(feedback, ExternalKind.TOOL_OUTPUT, source="fidelity")
            prompt += f"\n\nAn earlier statement was not accepted:\n{report}"
        if earlier:
            last = earlier[-1]
            error = as_data(last.error or "", ExternalKind.TOOL_OUTPUT, source="lean")
            prompt += (
                f"\n\nYour previous candidate:\n{last.statement}\n"
                f"Lean rejected it:\n{error}\nReply with a corrected signature."
            )
        return prompt


def config(model: str) -> InferenceConfig:
    """Inference configuration of the autoformalizer for ``model``."""
    return InferenceConfig(model=model, system_prompt=SYSTEM_PROMPT, prompt_version=PROMPT_VERSION)


class FormalizationTask(_Frozen):
    task_id: str = Field(min_length=1)
    content: CanonicalContent
    reference: str = Field(min_length=1)
    """Reference Lean statement; never shown to the model."""


class TaskResult(_Frozen):
    task_id: str
    statement: str | None
    typechecked: bool
    semantically_correct: bool


class FormalizationReport(_Frozen):
    tasks: tuple[TaskResult, ...]

    @property
    def typecheck_rate(self) -> float:
        return sum(t.typechecked for t in self.tasks) / len(self.tasks) if self.tasks else 0.0

    @property
    def accuracy(self) -> float:
        """Semantic Formalization Accuracy (ARCH §16.3), a lower bound, see the module doc."""
        return (
            sum(t.semantically_correct for t in self.tasks) / len(self.tasks) if self.tasks else 0.0
        )


def load_tasks(path: Path) -> tuple[FormalizationTask, ...]:
    """Load a checked-in task set ``{"tasks": [...]}`` such as ``benchmarks/formalization/``."""
    data = json.loads(path.read_text(encoding="utf-8"))
    return tuple(FormalizationTask.model_validate_json(json.dumps(t)) for t in data["tasks"])


def matches_reference(statement: str, reference: str) -> bool:
    """Equal structure fingerprints; a signature outside the parsed subset never matches."""
    try:
        return (
            fingerprint(parse_lean(statement)).structure
            == fingerprint(parse_lean(reference)).structure
        )
    except ValueError:
        return False


async def measure(
    formalizer: Autoformalizer, tasks: Sequence[FormalizationTask], ctx: RequestContext
) -> FormalizationReport:
    """Formalize every task and compare type-checked candidates with the references."""
    results: list[TaskResult] = []
    for task in tasks:
        outcome = await formalizer.formalize(task.content, ctx)
        statement = outcome.statement
        results.append(
            TaskResult(
                task_id=task.task_id,
                statement=statement,
                typechecked=statement is not None,
                semantically_correct=statement is not None
                and matches_reference(statement, task.reference),
            )
        )
    return FormalizationReport(tasks=tuple(results))


class FormalizationInput(_Frozen):
    """Validated ``AgentTask.input`` of a formalization task."""

    problem_id: UUID
    proof_node_id: UUID
    """Node the escalation names; the branch below it waits for the answer."""
    content: CanonicalContent
    ambiguities: tuple[Ambiguity, ...] = ()
    resolutions: tuple[AmbiguityResolution, ...] = ()


class FormalizationAgent:
    """Orchestrator agent: ambiguity gate with escalation, then autoformalization (F-03.14)."""

    version = "0.1.0"

    def __init__(
        self,
        formalizer: Autoformalizer,
        *,
        timeout_seconds: float = 120.0,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._formalizer = formalizer
        self.timeout_seconds = timeout_seconds
        self._clock = clock
        self.outcome: FormalizationOutcome | None = None
        """Outcome of the last task, for the caller that hands the statement to F-03.05."""

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        data = FormalizationInput.model_validate_json(json.dumps(task.input))
        resolutions = list(data.resolutions)
        while True:
            try:
                readings = require_unambiguous(data.ambiguities, resolutions)
                break
            except AmbiguityPendingError as pending:
                question = pending.questions[0]
                labels = [r.label for r in question.readings]
                options = "; ".join(f"{r.label}: {r.interpretation}" for r in question.readings)
                escalation_id = ctx.escalate(
                    data.proof_node_id,
                    "AMBIGUOUS_FORMALIZATION",
                    f"{question.question} Antwort mit einer Lesart: {options}",
                )
                answer = await self._answer(ctx, escalation_id)
                if answer in labels:
                    resolutions.append(
                        AmbiguityResolution(
                            id=uuid4(),
                            version=1,
                            created_at=self._clock(),
                            ambiguity_id=question.ambiguity_id,
                            chosen=answer,
                            reviewer=f"escalation:{escalation_id}",
                        )
                    )
        request = RequestContext(
            trace_id=ctx.trace_id,
            idempotency_key=f"{task.task_id}:{ctx.execution_id}",
            timeout_seconds=self.timeout_seconds,
        )
        outcome = await self._formalizer.formalize(data.content, request, list(readings.values()))
        self.outcome = outcome
        for call in outcome.calls:
            ctx.record_model_call(_tokens(call.input_tokens, call.output_tokens))
        ok = outcome.statement is not None
        return AgentResultMessage(
            task_id=task.task_id,
            agent=task.agent_id,
            status=AgentResultStatus.SUCCESS if ok else AgentResultStatus.FAILURE,
            method="autoformalization",
            verification={"statement": PartVerification.UNRESOLVED},
            evidence_ids=(),
            generated_lemmas=(),
            remaining_goals=0 if ok else 1,
            recommended_next_action="statement fidelity review" if ok else "revise formalization",
        )

    @staticmethod
    async def _answer(ctx: AgentContext, escalation_id: UUID) -> str:
        while (answer := ctx.resolution(escalation_id)) is None:
            await ctx.wait_for_resolution()
        return answer.strip()


def _tokens(input_tokens: int | None, output_tokens: int | None) -> int | None:
    if input_tokens is None and output_tokens is None:
        return None
    return (input_tokens or 0) + (output_tokens or 0)


__all__ = [
    "Autoformalizer",
    "Candidate",
    "FormalizationAgent",
    "FormalizationInput",
    "FormalizationOutcome",
    "FormalizationReport",
    "FormalizationTask",
    "StatementChecker",
    "TaskResult",
    "config",
    "describe",
    "extract_statement",
    "load_tasks",
    "matches_reference",
    "measure",
]
