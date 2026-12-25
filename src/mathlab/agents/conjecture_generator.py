# ruff: noqa: RUF001, RUF002  (Lean notation)
"""Conjecture Generator: new statements from rules and a model (ARCH §6.1; F-07.13).

The agent takes one Lean statement, the *seed*, and proposes new statements near it. Every
proposal is stored as ``hypothesis.created`` at ``CONJECTURED``, the lowest level: a conjecture is
a question for the other agents (numerical test, counterexample search, proof), not a result. The
agent changes neither the level nor the verification status of any statement. Its role
``CONJECTURE_GENERATOR`` may call the model and write ``hypothesis.created``, nothing else.

First implementation from rules and an LLM (ARCH §6.1):

``drop_hypothesis``
    The seed without one hypothesis, a generalization.
``relax_hypothesis``
    A strict hypothesis ``<`` or ``>`` made non-strict, a generalization.
``strengthen_claim``
    A non-strict claim ``<=`` or ``>=`` made strict.
model
    The model replies with one Lean statement per line. Only a statement in the fragment of
    :mod:`mathlab.problems.target_conjecture` (variables over ``ℝ``, ``ℚ`` or ``ℤ``, relations over
    ``+ - * / ^``) is accepted, because only that fragment can be tested exactly.

Every proposal is checked at the exact special values of F-05.06 first. One that is violated there
is refuted and not stored. A proposal that is the seed, a copy of another or outside the fragment
is dropped as well. The stored statement and its structure are rebuilt from the parsed statement;
the model's text itself never reaches an event, because a model reply is untrusted (F-24.05) and
the seed may come from an imported problem.

Model proposals come first and the rules fill what remains of ``limit``. Without a model the
agent uses the rules alone. So does it when the model call fails (unavailable, timeout or engine
failure): the rule conjectures are stored, the result is ``PARTIAL_SUCCESS`` and names the failure
(F-07.24). A cancellation still ends the task.
"""

import asyncio
import logging
import re
from collections.abc import Iterable, Iterator, Mapping
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus
from mathlab.core.contracts import EngineCancelledError, EngineError, RequestContext
from mathlab.core.event_types import HypothesisCreated
from mathlab.model_adapter import InferenceConfig, ModelAdapter, ModelCall, ModelRequest
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.permissions import AgentRole, Tool
from mathlab.problems.target_conjecture import MAX_CHARACTERS, conjecture_from_lean
from mathlab.refutation import Conjecture, RefutationError, special_cases, split_relation
from mathlab.untrusted import ExternalKind, as_data, one_line, with_data_rule

log = logging.getLogger(__name__)

VERSION = "0.1.0"
PROMPT_VERSION = "conjecture-v1"
MAX_CONJECTURES = 10
"""The most conjectures one task stores."""
MAX_REPLY_STATEMENTS = 50
"""The most statements read from one model reply; further lines are ignored."""
SYSTEM_PROMPT = with_data_rule(
    "You propose conjectures in mathematics. A conjecture is a guess, not a theorem: you prove "
    "and verify nothing. Reply with one Lean 4 statement per line, without proof, in the form "
    "`theorem name (x : ℝ) (h : 0 < x) : x ^ 2 > 0`. Use variables over ℝ, ℚ or ℤ and the "
    "relations =, ≠, <, ≤, >, ≥ over + - * / ^ only, with one relation as the claim. Reply with "
    "`NONE` if you have no proposal."
)

_Found = tuple[Conjecture, dict[str, str]]
"""A stored conjecture with where it came from."""
_RELAX: Mapping[str, str] = {">": ">=", "<": "<="}
_STRENGTHEN: Mapping[str, str] = {">=": ">", "<=": "<"}
_DECLARATION = re.compile(r"^(?:theorem|lemma)\s", re.IGNORECASE)
_LINE_MARK = re.compile(r"^(?:[-*•]|\d+[.)])\s*")


class ConjectureInput(BaseModel):
    """What the agent reads from ``AgentTask.input``; every other key is dropped."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    statement_id: UUID
    """The seed statement the conjectures start from."""
    lean_statement: str = Field(min_length=1, max_length=MAX_CHARACTERS)
    limit: int = Field(default=5, ge=1, le=MAX_CONJECTURES)
    proof_node_id: UUID | None = None


def _with(seed: Conjecture, **changes: object) -> Conjecture:
    return seed.model_copy(update={"statement_id": uuid4(), **changes})


def _swap(relation: str, table: Mapping[str, str]) -> str | None:
    """``relation`` with its operator replaced as ``table`` says; ``None`` if it has no entry."""
    left, op, right = split_relation(relation)
    return f"{left} {table[op]} {right}" if op in table else None


def rule_candidates(seed: Conjecture) -> Iterator[tuple[str, Conjecture]]:
    """The rule-based neighbours of ``seed`` as ``(rule, conjecture)``, in a fixed order.

    Each gets a new ``statement_id``. Nothing here says whether a neighbour is true.

    Raises:
        RefutationError: If a relation of ``seed`` is none.
    """
    hypotheses = seed.hypotheses
    for i in range(len(hypotheses)):
        yield "drop_hypothesis", _with(seed, hypotheses=(*hypotheses[:i], *hypotheses[i + 1 :]))
    for i, hypothesis in enumerate(hypotheses):
        relaxed = _swap(hypothesis, _RELAX)
        if relaxed is not None:
            yield (
                "relax_hypothesis",
                _with(seed, hypotheses=(*hypotheses[:i], relaxed, *hypotheses[i + 1 :])),
            )
    stronger = _swap(seed.claim, _STRENGTHEN)
    if stronger is not None:
        yield "strengthen_claim", _with(seed, claim=stronger)


def parse_statements(text: str) -> list[str]:
    """The Lean statements in a model reply: lines that start with ``theorem`` or ``lemma``.

    A list mark or number in front is removed, ``lemma`` becomes ``theorem`` and a proof after
    ``:=`` is cut off, because only the statement is a conjecture. At most
    ``MAX_REPLY_STATEMENTS`` are returned.
    """
    statements: list[str] = []
    for line in text.splitlines():
        line = _LINE_MARK.sub("", line.strip()).strip("`")
        if not _DECLARATION.match(line):
            continue
        statement = line.split(":=", 1)[0].strip()
        statements.append(_DECLARATION.sub("theorem ", statement, count=1))
        if len(statements) == MAX_REPLY_STATEMENTS:
            break
    return statements


def _key(conjecture: Conjecture) -> tuple[object, ...]:
    """Identity of a statement up to spacing and the order of its hypotheses."""

    def squeeze(relation: str) -> str:
        return "".join(relation.split())

    return (
        tuple(sorted(conjecture.variables.items())),
        tuple(sorted(squeeze(h) for h in conjecture.hypotheses)),
        squeeze(conjecture.claim),
    )


def _refuted(conjecture: Conjecture) -> bool:
    """Whether an exact special value violates ``conjecture``; unusable counts as refuted."""
    try:
        return bool(special_cases(conjecture))
    except RefutationError:
        return True


def prompt(seed: str, limit: int) -> str:
    """The model's prompt: the seed as marked data and the task."""
    return (
        f"Statement:\n{as_data(seed, ExternalKind.PROBLEM_TEXT)}\n\n"
        f"Propose up to {limit} new conjectures near this statement: generalizations, "
        "strengthenings, special cases or analogues. Do not repeat the statement.\n"
    )


class ConjectureAgent:
    """Stores new conjectures near one seed statement per task."""

    role = AgentRole.CONJECTURE_GENERATOR

    def __init__(
        self,
        model: ModelAdapter | None = None,
        *,
        model_name: str | None = None,
        timeout_seconds: float = 300.0,
    ) -> None:
        if (model is None) != (model_name is None):
            raise ValueError("model and model_name go together")
        self._model = model
        self._config = (
            None
            if model_name is None
            else InferenceConfig(
                model=model_name, system_prompt=SYSTEM_PROMPT, prompt_version=PROMPT_VERSION
            )
        )
        self.timeout_seconds = timeout_seconds

    @property
    def version(self) -> str:
        return VERSION

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        """Store up to ``limit`` conjectures near the seed.

        The result is a ``FAILURE`` only if the seed is outside the fragment and no model is set
        or its call failed; without any surviving proposal, or after a failed model call, it is
        ``PARTIAL_SUCCESS``.

        Raises:
            pydantic.ValidationError: If the task input is not valid.
            EngineCancelledError: If the model call was cancelled.
        """
        data = ConjectureInput.model_validate(task.input)
        seed = conjecture_from_lean(data.lean_statement, data.statement_id)
        if seed is None and self._model is None:
            return _result(
                task,
                AgentResultStatus.FAILURE,
                action="the statement is outside the supported fragment and no model is set",
            )
        seen = {_key(seed)} if seed is not None else set()
        found: list[_Found] = []
        failure: str | None = None
        if self._model is not None and self._config is not None:
            await ctx.checkpoint()
            try:
                call = await self._ask(self._model, self._config, data, task, ctx)
            except EngineCancelledError:
                raise
            except EngineError as error:
                # An unavailable, hanging or failing model must not cost the rule conjectures.
                failure = type(error).__name__
                log.warning(
                    "conjecture generator: the model call failed (%s): %s",
                    failure,
                    one_line(str(error), 200),
                )
            else:
                origin = {"source": "model", "model_version": call.model_version}
                statements = parse_statements(call.text)
                found += await _admit(
                    ((conjecture_from_lean(s, uuid4()), origin) for s in statements),
                    seen,
                    data.limit,
                )
        if seed is None and failure is not None:
            return _result(
                task,
                AgentResultStatus.FAILURE,
                action=f"the model call failed ({failure}) and the statement is outside the "
                "supported fragment",
            )
        if seed is not None and len(found) < data.limit:
            found += await _admit(
                ((c, {"source": "rule", "rule": rule}) for rule, c in rule_candidates(seed)),
                seen,
                data.limit - len(found),
            )
        for conjecture, origin in found:
            ctx.emit(
                "hypothesis.created",
                HypothesisCreated(
                    hypothesis_id=conjecture.statement_id,
                    statement=conjecture.text,
                    epistemic_level="CONJECTURED",
                    findings={
                        **origin,
                        "derived_from": str(data.statement_id),
                        "variables": {**conjecture.variables},
                        "hypotheses": list(conjecture.hypotheses),
                        "claim": conjecture.claim,
                    },
                ),
                proof_node_id=data.proof_node_id,
            )
        action = (
            "test the conjectures numerically and search for counterexamples"
            if found
            else "no new conjecture survived the checks"
        )
        if failure is not None:
            action += f"; the model call failed ({failure}), so only rule conjectures were tried"
        return _result(
            task,
            AgentResultStatus.SUCCESS
            if found and failure is None
            else AgentResultStatus.PARTIAL_SUCCESS,
            evidence=[c.statement_id for c, _ in found],
            action=action,
        )

    async def _ask(
        self,
        model: ModelAdapter,
        config: InferenceConfig,
        data: ConjectureInput,
        task: AgentTask,
        ctx: AgentContext,
    ) -> ModelCall:
        with ctx.tool(Tool.MODEL_COMPLETE):
            call = await model.complete(
                ModelRequest(prompt=prompt(data.lean_statement, data.limit), config=config),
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
        return call


async def _admit(
    proposals: Iterable[tuple[Conjecture | None, dict[str, str]]],
    seen: set[tuple[object, ...]],
    room: int,
) -> list[_Found]:
    """The first ``room`` proposals that are new and not refuted at an exact special value.

    A proposal outside the fragment (``None``), the seed and a statement seen before are dropped.
    The exact check runs in a worker thread, so it does not stall the event loop.
    """
    admitted: list[_Found] = []
    for conjecture, origin in proposals:
        if len(admitted) == room:
            break
        if conjecture is None or _key(conjecture) in seen:
            continue
        seen.add(_key(conjecture))
        if not await asyncio.to_thread(_refuted, conjecture):
            admitted.append((conjecture, origin))
    return admitted


def _result(
    task: AgentTask,
    status: AgentResultStatus,
    *,
    evidence: list[UUID] | None = None,
    action: str | None = None,
) -> AgentResultMessage:
    return AgentResultMessage(
        task_id=task.task_id,
        agent=task.agent_id,
        status=status,
        method="conjecture generation",
        verification={},
        evidence_ids=tuple(str(e) for e in evidence or ()),
        generated_lemmas=(),
        remaining_goals=0,
        recommended_next_action=action,
    )


__all__ = [
    "MAX_CONJECTURES",
    "PROMPT_VERSION",
    "SYSTEM_PROMPT",
    "ConjectureAgent",
    "ConjectureInput",
    "parse_statements",
    "prompt",
    "rule_candidates",
]
