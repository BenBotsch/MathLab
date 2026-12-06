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
"""

import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from mathlab.canonical import CanonicalContent, Quantifier, parse_lean
from mathlab.core.contracts import EngineFailureError, RequestContext
from mathlab.fingerprint import fingerprint
from mathlab.model_adapter import InferenceConfig, ModelAdapter, ModelCall, ModelRequest

PROMPT_VERSION = "autoformalizer-v1"
SYSTEM_PROMPT = (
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
    """Elaborates a statement with ``sorry``; ``LeanReplEngine`` implements it (F-04.02)."""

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
        self, content: CanonicalContent, ctx: RequestContext
    ) -> FormalizationOutcome:
        """Candidates until one elaborates in Lean or ``max_attempts`` is reached."""
        candidates: list[Candidate] = []
        calls: list[ModelCall] = []
        for _ in range(self._max_attempts):
            call = await self._model.complete(
                ModelRequest(prompt=self._prompt(content, candidates), config=self._config), ctx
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

    def _prompt(self, content: CanonicalContent, earlier: Sequence[Candidate]) -> str:
        prompt = f"Statement:\n{describe(content)}"
        if earlier:
            last = earlier[-1]
            prompt += (
                f"\n\nYour previous candidate:\n{last.statement}\n"
                f"Lean rejected it:\n{last.error}\nReply with a corrected signature."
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


__all__ = [
    "Autoformalizer",
    "Candidate",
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
