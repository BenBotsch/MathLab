# ruff: noqa: RUF001  (mathematical notation)
"""Research Agent: a research plan with hypotheses, sub-questions, risks and a budget (F-07.12).

The agent takes one statement, the *target*, a research mode and a budget, and stores one
``research.plan.created`` event. The plan is a proposal for the other agents. It changes no
epistemic level and no verification status, and the agent proves, tests and verifies nothing.
Its role ``RESEARCH`` may call the model and write ``research.plan.created``, nothing else.

A plan has

hypotheses
    The target itself, at most ``MAX_NEIGHBOURS`` neighbours of it by the rules of the Conjecture
    Generator (F-07.13) and, if a model is set, at most ``MAX_MODEL_ITEMS`` informal hypotheses
    from the model. Each is a guess at the level ``CONJECTURED``; its id is the statement id it
    gets when it is researched (``mathlab.conjecture_research``, F-25.07).
sub-questions
    One per step of the mode's workflow (``WORKFLOWS``): the target is formulated, tested
    numerically, searched for counterexamples and, in ``CONJECTURE_RESEARCH``, a proof is attempted.
    A neighbour gets a numerical test, a model hypothesis the question whether it can be stated
    precisely, and the model may add questions about the target. A statement outside the fragment of
    :mod:`mathlab.problems.target_conjecture` can be neither tested exactly nor proved by the
    workflow, so its plan asks only to restate it.
risks
    Always that numerical support is no proof. Rules add the others: a target outside the
    fragment, an exploration mode without a proof attempt, no model or a failed model call and a
    sub-question with too little time. The model may add some.
budget
    The budget of the task. The sub-questions share it by fixed weights, rounded down, so the
    shares add up to at most the budget and the rest is a reserve. The payload refuses a plan
    that exceeds it. The agent's own model call is not part of it: the run's budget counts it.

Model replies are untrusted (F-24.05): the statement is marked as data in the prompt, and a line
of the reply becomes one cleaned line of at most ``MAX_TEXT`` characters with the source
``model``. Without a model, or when its call fails (unavailable, timeout, engine failure), the
plan comes from the rules and the result is ``PARTIAL_SUCCESS`` after a failure. A cancellation
still ends the task.

Task input (``AgentTask.input``): ``statement_id``, ``lean_statement``, ``mode`` (default
``CONJECTURE_RESEARCH``; only a mode with a workflow) and ``budget``.
"""

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from math import floor
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from mathlab.agents.conjecture_generator import rule_candidates
from mathlab.conjecture_research import WORKFLOWS, ResearchStep
from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus
from mathlab.core.contracts import EngineCancelledError, EngineError, RequestContext
from mathlab.core.event_types import (
    PlanBudget,
    PlanHypothesis,
    PlanQuestion,
    PlanRisk,
    ResearchPlanCreated,
)
from mathlab.core.run import OperatingMode
from mathlab.model_adapter import InferenceConfig, ModelAdapter, ModelCall, ModelRequest
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.permissions import AgentRole, Tool
from mathlab.problems.target_conjecture import MAX_CHARACTERS, conjecture_from_lean
from mathlab.refutation import RefutationError
from mathlab.untrusted import ExternalKind, as_data, one_line, with_data_rule

log = logging.getLogger(__name__)

VERSION = "0.1.0"
PROMPT_VERSION = "research-plan-v1"
MAX_NEIGHBOURS = 3
"""The most rule neighbours of the target in a plan."""
MAX_MODEL_ITEMS = 3
"""The most hypotheses, questions and risks each that are taken from one model reply."""
MAX_TEXT = 300
"""The longest text of a model item; a longer one is cut."""
MIN_QUESTION_SECONDS = 30
"""A sub-question with less runtime than this is a ``MEDIUM`` risk of the plan."""
SYSTEM_PROMPT = with_data_rule(
    "You plan mathematical research on one statement. You propose; you prove and verify "
    "nothing. Reply with one item per line: `HYPOTHESIS: a guess worth testing`, `QUESTION: a "
    "sub-question to answer` or `RISK: LOW|MEDIUM|HIGH: what could go wrong`. At most "
    f"{MAX_MODEL_ITEMS} of each. Reply with `NONE` if you have nothing to add."
)

STEP_QUESTIONS: Mapping[ResearchStep, str] = {
    ResearchStep.FORMULATE: "Can the statement be stated precisely: variables, domains, "
    "hypotheses and claim?",
    ResearchStep.TEST_NUMERICALLY: "Do exact special values and random points support the claim?",
    ResearchStep.SEARCH_COUNTEREXAMPLES: "Is there a counterexample that the solver finds and the "
    "checker confirms?",
    ResearchStep.ATTEMPT_PROOF: "Does a closing tactic prove the statement in Lean?",
}
"""The sub-question that each workflow step answers for the target."""
STEP_WEIGHTS: Mapping[ResearchStep, int] = {
    ResearchStep.FORMULATE: 1,
    ResearchStep.TEST_NUMERICALLY: 2,
    ResearchStep.SEARCH_COUNTEREXAMPLES: 3,
    ResearchStep.ATTEMPT_PROOF: 4,
}
"""Shares of the budget; a proof attempt is the most expensive step."""
NEIGHBOUR_WEIGHT = 1
MODEL_HYPOTHESIS_WEIGHT = 1
MODEL_QUESTION_WEIGHT = 2

_ITEM = re.compile(r"^\s*(?:[-*•]|\d+[.)])?\s*(HYPOTHESIS|QUESTION|RISK)\s*:\s*(.+?)\s*$", re.I)
_SEVERITY = re.compile(r"^(LOW|MEDIUM|HIGH)\s*:\s*(.+)$", re.I)


class ResearchInput(BaseModel):
    """What the agent reads from ``AgentTask.input``; every other key is dropped."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    statement_id: UUID
    """The target statement, which the plan investigates."""
    lean_statement: str = Field(min_length=1, max_length=MAX_CHARACTERS)
    mode: OperatingMode = OperatingMode.CONJECTURE_RESEARCH
    budget: PlanBudget

    @field_validator("mode")
    @classmethod
    def _research_mode(cls, mode: OperatingMode) -> OperatingMode:
        if mode not in WORKFLOWS:
            raise ValueError(f"{mode} has no research workflow")
        return mode


@dataclass(frozen=True)
class ModelItems:
    """What a model reply adds to a plan, each as cleaned one-line text."""

    hypotheses: tuple[str, ...] = ()
    questions: tuple[str, ...] = ()
    risks: tuple[tuple[str, str], ...] = ()
    """Pairs of severity and text."""


def parse_reply(text: str) -> ModelItems:
    """The items of a model reply: lines ``HYPOTHESIS:``, ``QUESTION:`` and ``RISK:``.

    Each text is one line of at most ``MAX_TEXT`` characters. A risk without a severity is
    ``MEDIUM``. Other lines, empty items and repeats of an item are dropped, and at most
    ``MAX_MODEL_ITEMS`` of each kind remain.
    """
    hypotheses: list[str] = []
    questions: list[str] = []
    risks: list[tuple[str, str]] = []
    for line in text.splitlines():
        match = _ITEM.match(line)
        if match is None:
            continue
        kind, body = match[1].upper(), match[2]
        severity = "MEDIUM"
        if kind == "RISK" and (given := _SEVERITY.match(body)):
            severity, body = given[1].upper(), given[2]
        body = one_line(body, MAX_TEXT)
        if not body:
            continue
        if kind == "HYPOTHESIS":
            _add(hypotheses, body)
        elif kind == "QUESTION":
            _add(questions, body)
        elif (
            body.casefold() not in {r[1].casefold() for r in risks} and len(risks) < MAX_MODEL_ITEMS
        ):
            risks.append((severity, body))
    return ModelItems(tuple(hypotheses), tuple(questions), tuple(risks))


def _add(items: list[str], body: str) -> None:
    if len(items) < MAX_MODEL_ITEMS and body.casefold() not in {i.casefold() for i in items}:
        items.append(body)


def split_budget(budget: PlanBudget, weights: list[int]) -> list[tuple[int, int]]:
    """The ``(model_calls, runtime_seconds)`` share of each weight, rounded down.

    The shares add up to at most the budget; what rounding leaves over is a reserve.
    """
    total = sum(weights)
    return [
        (
            floor(budget.model_calls * w / total),
            floor(budget.runtime_seconds * w / total),
        )
        for w in weights
    ]


def make_plan(
    data: ResearchInput,
    *,
    plan_id: UUID,
    items: ModelItems | None = None,
    model_version: str | None = None,
    failure: str | None = None,
) -> ResearchPlanCreated:
    """The plan for ``data`` from the rules and, if given, the model's ``items``.

    ``failure`` names a failed model call; it becomes a risk of the plan.

    Raises:
        pydantic.ValidationError: If the plan is inconsistent, which the rules do not cause.
    """
    seed = conjecture_from_lean(data.lean_statement, data.statement_id)
    in_fragment = seed is not None
    hypotheses = [
        PlanHypothesis(
            hypothesis_id=data.statement_id,
            statement=seed.text if seed else one_line(data.lean_statement, MAX_TEXT),
            source="target",
        )
    ]
    # Each ask is (question, hypothesis id, step, source, weight of the budget share).
    asks: list[tuple[str, UUID, ResearchStep | None, str, int]] = []
    steps = WORKFLOWS[data.mode] if in_fragment else (ResearchStep.FORMULATE,)
    asks += [(STEP_QUESTIONS[s], data.statement_id, s, "rule", STEP_WEIGHTS[s]) for s in steps]
    if seed is not None:
        try:
            neighbours = list(rule_candidates(seed))
        except RefutationError:
            neighbours = []
        for rule, neighbour in neighbours[:MAX_NEIGHBOURS]:
            hypotheses.append(
                PlanHypothesis(
                    hypothesis_id=neighbour.statement_id, statement=neighbour.text, source="rule"
                )
            )
            asks.append(
                (
                    f"Does the neighbouring statement from `{rule}` hold at exact special values "
                    "and random points?",
                    neighbour.statement_id,
                    ResearchStep.TEST_NUMERICALLY,
                    "rule",
                    NEIGHBOUR_WEIGHT,
                )
            )
    for text in items.hypotheses if items else ():
        hypothesis = PlanHypothesis(hypothesis_id=uuid4(), statement=text, source="model")
        hypotheses.append(hypothesis)
        asks.append(
            (
                "Can the hypothesis be stated precisely enough to test it?",
                hypothesis.hypothesis_id,
                ResearchStep.FORMULATE,
                "model",
                MODEL_HYPOTHESIS_WEIGHT,
            )
        )
    asks += [
        (text, data.statement_id, None, "model", MODEL_QUESTION_WEIGHT)
        for text in (items.questions if items else ())
    ]
    shares = split_budget(data.budget, [a[4] for a in asks])
    questions = tuple(
        PlanQuestion.model_validate(
            {
                "question": text,
                "hypothesis_id": hypothesis_id,
                "step": step,
                "model_calls": calls,
                "runtime_seconds": seconds,
                "source": source,
            }
        )
        for (text, hypothesis_id, step, source, _), (calls, seconds) in zip(
            asks, shares, strict=True
        )
    )
    return ResearchPlanCreated(
        plan_id=plan_id,
        statement_id=data.statement_id,
        mode=data.mode,
        goal=seed.text if seed else one_line(data.lean_statement, MAX_TEXT),
        hypotheses=tuple(hypotheses),
        questions=questions,
        risks=_risks(data, questions, items, in_fragment=in_fragment, failure=failure),
        budget=data.budget,
        model_version=model_version if items is not None else None,
    )


def _risks(
    data: ResearchInput,
    questions: tuple[PlanQuestion, ...],
    items: ModelItems | None,
    *,
    in_fragment: bool,
    failure: str | None,
) -> tuple[PlanRisk, ...]:
    risks = [
        PlanRisk(
            description="Numerical support is evidence, not a proof; tests can miss a "
            "counterexample.",
            severity="MEDIUM",
            mitigation="Search for counterexamples exactly and attempt a formal proof before "
            "calling the statement verified.",
            source="rule",
        )
    ]
    if not in_fragment:
        risks.append(
            PlanRisk(
                description="The statement is outside the supported fragment (variables over ℝ, "
                "ℚ or ℤ, relations over + - * / ^), so exact tests, sampling and the solver "
                "search cannot run on it.",
                severity="HIGH",
                mitigation="Restate the statement in the fragment first.",
                source="rule",
            )
        )
    if ResearchStep.ATTEMPT_PROOF not in WORKFLOWS[data.mode]:
        risks.append(
            PlanRisk(
                description=f"The mode {data.mode.value} makes no proof attempt, so a finding "
                "stays at most numerically supported.",
                severity="LOW",
                mitigation="Research the statement in CONJECTURE_RESEARCH to attempt a proof.",
                source="rule",
            )
        )
    if failure is not None:
        risks.append(
            PlanRisk(
                description=f"The model call failed ({failure}), so the plan comes from rules "
                "alone and may miss hypotheses.",
                severity="MEDIUM",
                mitigation="Plan again when the model is available.",
                source="rule",
            )
        )
    elif items is None:
        risks.append(
            PlanRisk(
                description="The plan comes from rules alone, so it lists only neighbours of the "
                "statement as further hypotheses.",
                severity="LOW",
                mitigation="Plan with a model for further hypotheses and questions.",
                source="rule",
            )
        )
    if any(q.runtime_seconds < MIN_QUESTION_SECONDS for q in questions):
        risks.append(
            PlanRisk(
                description=f"A sub-question gets less than {MIN_QUESTION_SECONDS} s of the "
                f"{data.budget.runtime_seconds} s budget, too little to answer it.",
                severity="MEDIUM",
                mitigation="Raise the runtime budget or plan fewer hypotheses.",
                source="rule",
            )
        )
    risks += [
        PlanRisk.model_validate({"description": text, "severity": severity, "source": "model"})
        for severity, text in (items.risks if items else ())
    ]
    return tuple(risks)


def prompt(data: ResearchInput) -> str:
    """The model's prompt: the target as marked data, the mode and the task."""
    return (
        f"Statement:\n{as_data(data.lean_statement, ExternalKind.PROBLEM_TEXT)}\n\n"
        f"Mode: {data.mode}. Budget: {data.budget.model_calls} model calls, "
        f"{data.budget.runtime_seconds} s.\n"
        "Plan the research on this statement: further hypotheses, sub-questions and risks.\n"
    )


class ResearchAgent:
    """Stores one research plan per task."""

    role = AgentRole.RESEARCH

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
        """Store the plan of the task.

        The result is ``SUCCESS``, or ``PARTIAL_SUCCESS`` if the model call failed and the plan
        comes from the rules alone.

        Raises:
            pydantic.ValidationError: If the task input is not valid.
            EngineCancelledError: If the model call was cancelled.
        """
        data = ResearchInput.model_validate(task.input)
        items: ModelItems | None = None
        model_version: str | None = None
        failure: str | None = None
        if self._model is not None and self._config is not None:
            await ctx.checkpoint()
            try:
                call = await self._ask(self._model, self._config, data, task, ctx)
            except EngineCancelledError:
                raise
            except EngineError as error:
                failure = type(error).__name__
                log.warning(
                    "research agent: the model call failed (%s): %s",
                    failure,
                    one_line(str(error), 200),
                )
            else:
                items, model_version = parse_reply(call.text), call.model_version
        plan = make_plan(
            data, plan_id=uuid4(), items=items, model_version=model_version, failure=failure
        )
        ctx.emit("research.plan.created", plan)
        return AgentResultMessage(
            task_id=task.task_id,
            agent=task.agent_id,
            status=AgentResultStatus.SUCCESS
            if failure is None
            else AgentResultStatus.PARTIAL_SUCCESS,
            method="research planning",
            verification={},
            evidence_ids=(),
            generated_lemmas=(),
            remaining_goals=len(plan.questions),
            recommended_next_action="research the hypotheses of the plan within its budget"
            if failure is None
            else f"plan again when the model is available ({failure})",
        )

    async def _ask(
        self,
        model: ModelAdapter,
        config: InferenceConfig,
        data: ResearchInput,
        task: AgentTask,
        ctx: AgentContext,
    ) -> ModelCall:
        with ctx.tool(Tool.MODEL_COMPLETE):
            call = await model.complete(
                ModelRequest(prompt=prompt(data), config=config),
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


__all__ = [
    "MAX_MODEL_ITEMS",
    "MAX_NEIGHBOURS",
    "MAX_TEXT",
    "MIN_QUESTION_SECONDS",
    "PROMPT_VERSION",
    "STEP_QUESTIONS",
    "STEP_WEIGHTS",
    "SYSTEM_PROMPT",
    "ModelItems",
    "ResearchAgent",
    "ResearchInput",
    "make_plan",
    "parse_reply",
    "prompt",
    "split_budget",
]
