"""Binds the steps of a problem intake to agents of a run (ARCH §7.1; UI §20; F-22.10).

Workflow A turns the text of an imported problem into a formal candidate statement. One
:class:`IntakeState` per run holds what the steps hand to each other; the agents fill it and
:class:`IntakeBinding` calls them through the orchestrator and records what they found:

``extract``
    A model reads the text as a canonical form and names the passages with several readings.
Approval
    :class:`ClarifyAgent` asks a person: which reading of a relevant ambiguity is meant, or
    whether a candidate states the problem that the comparison could not decide. An accepted
    candidate goes back to the check, which takes the answer over. The question is
    an escalation of the run, so it is answered with ``escalation.resolve``. Until then the run
    waits; it neither computes nor spends its runtime budget.
``formalize``
    A model writes a Lean statement for the form, which must elaborate in Lean. After an answer
    the text is first read again under the chosen readings, so the form states them too.
``SEMANTIC_FIDELITY`` check
    The candidate is compared with the canonical form. A difference goes back to ``formalize``,
    an undecided comparison to a person.
``classify``
    The rule classifier, without a model.

A candidate that passed is a proposal. The model that read the text also wrote the form it is
compared with, so the comparison cannot show that the text was understood. No step confirms a
target: a proof run still needs the fidelity review of a person (F-03.05).
"""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Annotated
from uuid import UUID, uuid4

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError, model_validator

from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus
from mathlab.core.canonical import (
    CanonicalContent,
    CanonicalForm,
    Hypothesis,
    Variable,
    canonicalized_payload,
)
from mathlab.core.contracts import (
    EngineCancelledError,
    EngineError,
    EngineInfo,
    RequestContext,
)
from mathlab.core.event_types import (
    Payload,
    ProblemAmbiguityRecorded,
    ProblemAmbiguityResolved,
    ProblemCandidateChecked,
    ProblemCanonicalized,
)
from mathlab.core.workflow import AgentStep, ApprovalStep, CheckStep, StepResult
from mathlab.model_adapter import InferenceConfig, ModelAdapter, ModelCall, ModelRequest
from mathlab.orchestrator import AgentContext, AgentTask, AssignmentFailedError, Orchestrator
from mathlab.permissions import AgentRole, Tool
from mathlab.problems.ambiguity import (
    RECORDED,
    RESOLVED,
    Ambiguity,
    AmbiguityResolution,
    OpenQuestion,
    Reading,
    chosen_readings,
    open_questions,
    recorded_payload,
    resolved_payload,
)
from mathlab.problems.autoformalization import Autoformalizer, StatementChecker, describe
from mathlab.problems.autoformalization import config as formalizer_config
from mathlab.problems.fidelity_check import FidelityCheck, FidelityStatus, check_fidelity
from mathlab.problems.problem_classifier import CLASSIFIED, RuleClassifier, classified
from mathlab.untrusted import MAX_CHARS, ExternalKind, as_data, one_line, with_data_rule
from mathlab.workflow_execution import StepContext, StepHandlers, StepReport

log = logging.getLogger(__name__)

EXTRACT_AGENT = "extract"
CLARIFY_AGENT = "clarify"
FORMALIZE_AGENT = "formalize"
CLASSIFY_AGENT = "classify"

CANDIDATE_CHECKED = "problem.candidate.checked"
CANONICALIZED = "problem.canonicalized"

MAX_PROBLEM_CHARS = MAX_CHARS
"""Longest problem text an intake reads; a prompt would cut a longer one silently."""
MAX_ATTEMPTS = 2
"""Model calls a step may spend until its reply is usable."""
MAX_AMBIGUITIES = 5
"""More questions than this at once mean that the text states no problem yet."""
MAX_SHOWN_CHARS = 300
"""Longest passage, reading or rationale shown to a person."""
MAX_ERROR_CHARS = 500

YES, NO = "JA", "NEIN"

PROMPT_VERSION = "problem-extraction-v1"
SYSTEM_PROMPT = with_data_rule(
    "You read a mathematical problem and reply with one JSON object and nothing else. Keys: "
    '"variables": list of {"name", "type", "quantifier"}, type in Lean 4 notation or null if the '
    'text leaves it open, quantifier "UNIVERSAL" or "EXISTENTIAL"; '
    '"hypotheses": list of {"name", "statement"}, names start with h, statements in Lean 4 '
    "notation; "
    '"goal": the claim in Lean 4 notation, or null if the text states no mathematical claim; '
    '"scope", "exceptions", "context": lists of strings; '
    f'"ambiguities": at most {MAX_AMBIGUITIES} objects {{"excerpt", "readings", "relevant", '
    '"rationale"}, readings being two or more {"label", "interpretation"}, label in upper case '
    "letters, digits and underscores. List every passage that allows several readings. It is "
    "relevant if the readings lead to different formal statements. Do not repair, strengthen or "
    "weaken the claim and do not solve the problem. Write excerpts exactly as in the text and "
    "interpretations and rationales in the language of the text."
)

_FENCE = re.compile(r"```(?:json|)\s*\n(.*?)```", re.S)

Record = Callable[[str, Payload], None]
"""Writes one event of the run, e.g. ``problem.candidate.checked``."""

Shown = Annotated[str, AfterValidator(lambda text: one_line(text, MAX_SHOWN_CHARS))]
"""Text of a model that a person reads: one plain line without hidden characters."""


class _Reply(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class ExtractedReading(_Reply):
    label: str = Field(pattern=r"^[A-Z0-9_]{1,40}$")
    interpretation: Shown = Field(min_length=1)


class ExtractedAmbiguity(_Reply):
    excerpt: Shown = Field(min_length=1)
    readings: tuple[ExtractedReading, ...] = Field(min_length=2, max_length=6)
    relevant: bool
    rationale: Shown = Field(min_length=1)

    @model_validator(mode="after")
    def _usable(self) -> "ExtractedAmbiguity":
        if len({r.label for r in self.readings}) != len(self.readings):
            raise ValueError("reading labels must be distinct")
        shown = [self.excerpt, self.rationale, *(r.interpretation for r in self.readings)]
        if not all(shown):
            raise ValueError("excerpt, rationale and interpretations must not be blank")
        return self


class Extraction(_Reply):
    """What a model read in the problem text; ``goal`` is ``None`` if it states no claim."""

    variables: tuple[Variable, ...] = ()
    hypotheses: tuple[Hypothesis, ...] = ()
    goal: str | None = Field(default=None, min_length=1)
    scope: tuple[str, ...] = ()
    exceptions: tuple[str, ...] = ()
    context: tuple[str, ...] = ()
    ambiguities: tuple[ExtractedAmbiguity, ...] = Field(default=(), max_length=MAX_AMBIGUITIES)

    @model_validator(mode="after")
    def _is_canonical(self) -> "Extraction":
        self.content()
        return self

    def content(self) -> CanonicalContent | None:
        if self.goal is None:
            return None
        return CanonicalContent(
            variables=self.variables,
            hypotheses=self.hypotheses,
            goal=self.goal,
            scope=self.scope,
            exceptions=self.exceptions,
            context=self.context,
        )


def parse_extraction(text: str) -> Extraction:
    """The extraction in a model reply, with or without a code fence.

    Raises:
        pydantic.ValidationError: If the reply is not the JSON object the prompt asks for.
    """
    match = _FENCE.search(text)
    return Extraction.model_validate_json((match.group(1) if match else text).strip())


@dataclass
class IntakeState:
    """What the steps of one run know about the problem."""

    problem_id: UUID
    text: str
    """The archived original, unchanged."""
    form: CanonicalForm | None = None
    ambiguities: list[Ambiguity] = field(default_factory=list)
    resolutions: list[AmbiguityResolution] = field(default_factory=list)
    considered: int = 0
    """Number of resolutions the current form takes into account."""
    candidate: str | None = None
    check: FidelityCheck | None = None
    """Comparison of ``candidate``; ``None`` until the check step ran."""
    accepted: bool = False
    """A person said that ``candidate`` states the problem."""
    feedback: str | None = None
    """Why the last candidate was refused, for the next one."""
    task_id: str | None = None
    """Task of the step that is running; an agent refuses every other one."""
    found: list[tuple[str, Payload]] = field(default_factory=list)
    """Events the binding writes when the task of the agent has ended."""

    @property
    def questions(self) -> tuple[OpenQuestion, ...]:
        return open_questions(self.ambiguities, self.resolutions)

    @property
    def undecided(self) -> bool:
        """Only a person can say whether the candidate states the problem."""
        return (
            self.check is not None
            and self.check.status is FidelityStatus.UNKNOWN
            and not self.accepted
        )

    @property
    def passed(self) -> bool:
        return self.accepted or (
            self.check is not None and self.check.status is FidelityStatus.MATCH
        )

    def propose(self, statement: str) -> None:
        self.candidate, self.check, self.accepted = statement, None, False

    def refuse(self, reason: str) -> None:
        """Drop the candidate; the next one is told why."""
        self.feedback = f"{self.candidate}\n{reason}"
        self.candidate, self.check, self.accepted = None, None, False


class _MeteredModel:
    """Model calls of one agent execution, recorded and charged like those of every agent."""

    def __init__(self, model: ModelAdapter, ctx: AgentContext) -> None:
        self._model = model
        self._ctx = ctx
        self.calls = 0

    @property
    def info(self) -> EngineInfo:
        return self._model.info

    async def complete(self, request: ModelRequest, ctx: RequestContext) -> ModelCall:
        await self._ctx.checkpoint()
        with self._ctx.tool(Tool.MODEL_COMPLETE):
            call = await self._model.complete(request, ctx)
        self.calls += 1
        reported = [n for n in (call.input_tokens, call.output_tokens) if n is not None]
        self._ctx.record_model_call(sum(reported) if reported else None)
        self._ctx.record_usage(
            Tool.MODEL_COMPLETE.value,
            model=call.model_version,
            input_tokens=call.input_tokens,
            output_tokens=call.output_tokens,
            cost=call.cost,
            gpu_seconds=call.gpu_seconds,
        )
        return call


class _MeteredChecker:
    """Elaborations of one agent execution, recorded as tool calls."""

    def __init__(self, checker: StatementChecker, ctx: AgentContext) -> None:
        self._checker = checker
        self._ctx = ctx

    async def open_goal(self, statement: str, ctx: RequestContext) -> object:
        await self._ctx.checkpoint()
        with self._ctx.tool(Tool.LEAN_VERIFY):
            return await self._checker.open_goal(statement, ctx)


class _StepAgent:
    role = AgentRole.GENERAL
    version = "0.1.0"
    method = ""

    def __init__(self, state: IntakeState, clock: Callable[[], datetime]) -> None:
        self._state = state
        self._clock = clock

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        """Do the work of the running step.

        A person can send a finished agent a follow-up. It belongs to no step, and its work would
        change the state between two steps, so it ends without any.
        """
        if task.task_id != self._state.task_id:
            return self._result(
                task, AgentResultStatus.FAILURE, "a problem intake takes no follow-up tasks"
            )
        return await self._work(task, ctx)

    async def _work(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        raise NotImplementedError

    def _result(
        self, task: AgentTask, status: AgentResultStatus, note: str | None = None
    ) -> AgentResultMessage:
        return AgentResultMessage(
            task_id=task.task_id,
            agent=task.agent_id,
            status=status,
            method=self.method,
            verification={},
            evidence_ids=(),
            generated_lemmas=(),
            remaining_goals=0,
            recommended_next_action=note,
        )


class _ModelAgent(_StepAgent):
    """An agent that reads the problem text with a model."""

    def __init__(
        self,
        state: IntakeState,
        model: ModelAdapter,
        *,
        model_name: str,
        timeout_seconds: float,
        clock: Callable[[], datetime],
    ) -> None:
        super().__init__(state, clock)
        self._model = model
        self._model_name = model_name
        self._timeout = timeout_seconds
        self._config = InferenceConfig(
            model=model_name, system_prompt=SYSTEM_PROMPT, prompt_version=PROMPT_VERSION
        )

    def _request(self, task: AgentTask, ctx: AgentContext, part: str) -> RequestContext:
        return RequestContext(
            trace_id=ctx.trace_id,
            idempotency_key=f"{task.task_id}:{ctx.execution_id}:{part}",
            timeout_seconds=self._timeout,
        )

    def _prompt(self, error: str | None) -> str:
        prompt = f"Problem:\n{as_data(self._state.text, ExternalKind.PROBLEM_TEXT)}"
        readings = chosen_readings(self._state.ambiguities, self._state.resolutions)
        if readings:
            # The passages come from the problem text, the readings are what a person chose.
            by_id = {a.id: a for a in self._state.ambiguities}
            passages = "\n".join(
                f"{number}. {by_id[id_].excerpt}" for number, id_ in enumerate(readings, start=1)
            )
            prompt += (
                "\n\nA person settled these ambiguous passages. State the problem under the "
                "confirmed readings and do not list the passages as ambiguities again.\n"
                + as_data(passages, ExternalKind.PROBLEM_TEXT)
            )
            for number, reading in enumerate(readings.values(), start=1):
                prompt += f"\nConfirmed reading of passage {number}: {reading.interpretation}"
        if error is not None:
            report = as_data(error, ExternalKind.TOOL_OUTPUT, source="schema")
            prompt += f"\n\nYour previous reply was not usable:\n{report}\nReply with valid JSON."
        return prompt

    async def _extract(
        self, task: AgentTask, ctx: AgentContext, model: ModelAdapter, attempts: int
    ) -> str | None:
        """Read the text and keep form and ambiguities; the reason if that failed.

        Raises:
            EngineError: If a model call failed.
        """
        error: str | None = "no model call is left"
        settled = len(self._state.resolutions)
        for attempt in range(1, attempts + 1):
            call = await model.complete(
                ModelRequest(
                    prompt=self._prompt(None if attempt == 1 else error), config=self._config
                ),
                self._request(task, ctx, f"extract-{attempt}"),
            )
            try:
                extraction = parse_extraction(call.text)
            except ValidationError as invalid:
                error = "; ".join(
                    f"{'.'.join(str(part) for part in e['loc']) or 'reply'}: {e['msg']}"
                    for e in invalid.errors(include_url=False, include_input=False)
                )[:MAX_ERROR_CHARS]
                continue
            content = extraction.content()
            if content is None:
                return "the text states no mathematical claim"
            self._keep(content, extraction.ambiguities)
            self._state.considered = settled
            return None
        return error

    def _keep(self, content: CanonicalContent, ambiguities: tuple[ExtractedAmbiguity, ...]) -> None:
        state, now = self._state, self._clock()
        if state.form is None:
            form = CanonicalForm.create(state.problem_id, content, id=uuid4(), created_at=now)
        elif state.form.content_hash == content.content_hash():
            form = state.form
        else:
            form = state.form.revise(
                content, id=uuid4(), created_at=now, reason="read under the confirmed readings"
            )
        if form is not state.form:
            state.form = form
            state.found.append(
                (
                    CANONICALIZED,
                    ProblemCanonicalized.model_validate(canonicalized_payload(form), strict=False),
                )
            )
        # A model may name a passage again although a person has settled it.
        known = {a.excerpt.casefold() for a in state.ambiguities}
        for item in ambiguities:
            if item.excerpt.casefold() in known:
                continue
            known.add(item.excerpt.casefold())
            ambiguity = Ambiguity(
                id=uuid4(),
                version=1,
                created_at=now,
                problem_id=state.problem_id,
                canonical_form_id=form.id,
                excerpt=item.excerpt,
                readings=tuple(
                    Reading(label=r.label, interpretation=r.interpretation) for r in item.readings
                ),
                relevant=item.relevant,
                rationale=item.rationale,
            )
            state.ambiguities.append(ambiguity)
            state.found.append(
                (
                    RECORDED,
                    ProblemAmbiguityRecorded.model_validate(
                        recorded_payload(ambiguity), strict=False
                    ),
                )
            )

    def _failed(self, task: AgentTask, error: EngineError) -> AgentResultMessage:
        note = f"{type(error).__name__}: {one_line(str(error) or 'no message', 200)}"
        log.warning("problem intake: %s failed (%s)", task.agent_id, note)
        return self._result(task, AgentResultStatus.FAILURE, note)


class ExtractAgent(_ModelAgent):
    """Step 1 and 2: canonical form and ambiguities of the problem text."""

    method = "problem extraction"

    async def _work(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        attempts = min(MAX_ATTEMPTS, int(str(task.input["model_calls"])))
        try:
            problem = await self._extract(task, ctx, _MeteredModel(self._model, ctx), attempts)
        except EngineCancelledError:
            raise
        except EngineError as error:
            return self._failed(task, error)
        if problem is not None:
            return self._result(task, AgentResultStatus.FAILURE, problem)
        if self._state.questions:
            return self._result(
                task, AgentResultStatus.PARTIAL_SUCCESS, "a person must choose a reading"
            )
        return self._result(task, AgentResultStatus.SUCCESS)


class FormalizeAgent(_ModelAgent):
    """Step 4: a Lean statement that elaborates, never a confirmed one."""

    method = "candidate formalization"

    def __init__(
        self,
        state: IntakeState,
        model: ModelAdapter,
        checker: StatementChecker,
        *,
        model_name: str,
        timeout_seconds: float,
        clock: Callable[[], datetime],
    ) -> None:
        super().__init__(
            state, model, model_name=model_name, timeout_seconds=timeout_seconds, clock=clock
        )
        self._checker = checker

    async def _work(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        state = self._state
        remaining = int(str(task.input["model_calls"]))
        model = _MeteredModel(self._model, ctx)
        try:
            if state.considered < len(state.resolutions):
                problem = await self._extract(task, ctx, model, min(MAX_ATTEMPTS, remaining))
                if problem is not None:
                    return self._result(task, AgentResultStatus.FAILURE, problem)
                remaining -= model.calls
                if state.questions:
                    return self._result(
                        task, AgentResultStatus.PARTIAL_SUCCESS, "a person must choose a reading"
                    )
            if remaining < 1:
                return self._result(task, AgentResultStatus.FAILURE, "no model call is left")
            assert state.form is not None  # see IntakeBinding
            formalizer = Autoformalizer(
                model,
                _MeteredChecker(self._checker, ctx),
                formalizer_config(self._model_name),
                max_attempts=min(MAX_ATTEMPTS, remaining),
            )
            readings = chosen_readings(state.ambiguities, state.resolutions)
            outcome = await formalizer.formalize(
                state.form.content,
                self._request(task, ctx, "formalize"),
                list(readings.values()),
                state.feedback,
            )
        except EngineCancelledError:
            raise
        except EngineError as error:
            return self._failed(task, error)
        if outcome.statement is None:
            last = one_line(outcome.candidates[-1].error or "no candidate", 200)
            return self._result(
                task, AgentResultStatus.FAILURE, f"no candidate elaborates in Lean: {last}"
            )
        state.propose(outcome.statement)
        return self._result(task, AgentResultStatus.SUCCESS, "compare it with the problem")


class ClarifyAgent(_StepAgent):
    """Step 3: puts one question to a person and waits for the answer (ARCH §4.2)."""

    method = "human clarification"

    async def _work(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        await ctx.checkpoint()
        state = self._state
        assert state.form is not None  # see IntakeBinding
        if state.questions:
            await self._reading(state.questions[0], state.form, ctx)
        else:
            await self._candidate(state.form, ctx)
        return self._result(task, AgentResultStatus.SUCCESS)

    async def _reading(
        self, question: OpenQuestion, form: CanonicalForm, ctx: AgentContext
    ) -> None:
        options = "; ".join(f"{r.label}: {r.interpretation}" for r in question.readings)
        text = f"{question.question} Antwort mit einer Lesart: {options}"
        labels = {r.label for r in question.readings}
        while True:
            escalation_id = ctx.escalate(form.id, "AMBIGUOUS_FORMALIZATION", text)
            answer = (await self._answer(ctx, escalation_id)).upper()  # labels are upper case
            if answer in labels:
                break
        resolution = AmbiguityResolution(
            id=uuid4(),
            version=1,
            created_at=self._clock(),
            ambiguity_id=question.ambiguity_id,
            chosen=answer,
            reviewer=f"escalation:{escalation_id}",
        )
        state = self._state
        ambiguity = next(a for a in state.ambiguities if a.id == question.ambiguity_id)
        state.resolutions.append(resolution)
        state.found.append(
            (
                RESOLVED,
                ProblemAmbiguityResolved.model_validate(
                    resolved_payload(resolution, ambiguity), strict=False
                ),
            )
        )

    async def _candidate(self, form: CanonicalForm, ctx: AgentContext) -> None:
        state = self._state
        assert state.candidate is not None  # ``undecided`` holds, see IntakeBinding
        # Shown in full: a person must not decide on a statement that was cut.
        shown = one_line(state.candidate, len(state.candidate) + 2)
        read = describe(form.content)
        text = (
            "Der Vergleich kann nicht entscheiden, ob der formale Kandidat das Problem wiedergibt. "
            f"Kandidat: {shown} — Gelesen wurde: {one_line(read, len(read) + 2)} — "
            f"Gibt der Kandidat die Aussage wieder? Antwort mit {YES} oder {NO}, "
            f"bei {NO} gern mit Grund: „{NO}: …“"
        )
        while True:
            answer = await self._answer(ctx, ctx.escalate(form.id, "OTHER", text))
            word, _, reason = answer.partition(":")
            verdict = word.strip().upper()
            if verdict == YES and not reason.strip():
                state.accepted = True
                return
            if verdict == NO:
                state.refuse(
                    "A person says that it does not state the problem. "
                    + one_line(reason, MAX_ERROR_CHARS)
                )
                return

    @staticmethod
    async def _answer(ctx: AgentContext, escalation_id: UUID) -> str:
        while (answer := ctx.resolution(escalation_id)) is None:
            await ctx.wait_for_resolution()
        return answer.strip()


class ClassifyAgent(_StepAgent):
    """Step 6: domain, methods and complexity of the candidate by rules."""

    method = "rule classification"

    async def _work(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        await ctx.checkpoint()
        state = self._state
        assert state.candidate is not None  # see IntakeBinding
        classifier = RuleClassifier()
        classification = classifier.classify(state.candidate)
        state.found.append((CLASSIFIED, classified(state.problem_id, classification, classifier)))
        return self._result(task, AgentResultStatus.SUCCESS)


_RESULTS = {
    AgentResultStatus.SUCCESS: StepResult.SUCCEEDED,
    AgentResultStatus.PARTIAL_SUCCESS: StepResult.PARTIAL,
}


class IntakeBinding:
    """The step handlers of one run that takes a problem in.

    The agents are those of the run under the ``*_AGENT`` ids; they share ``state`` with this
    binding. ``record`` writes what they found, so no agent role needs the right to. ``visits``
    is the number of times the workflow may enter ``formalize``.
    """

    def __init__(
        self,
        orchestrator: Orchestrator,
        state: IntakeState,
        record: Record,
        *,
        visits: int | None = None,
    ) -> None:
        self._orchestrator = orchestrator
        self._state = state
        self._record = record
        self._visits = visits
        self._visited = 0

    def handlers(self) -> StepHandlers:
        """The handlers the ``WorkflowExecutor`` of this run calls."""
        return StepHandlers(agent=self._agent, check=self._check, approval=self._approval)

    @property
    def _last_visit(self) -> bool:
        """No answer can lead to another candidate."""
        return self._visits is not None and self._visited >= self._visits

    async def _assign(self, task: AgentTask) -> StepResult:
        """The result of ``task``; a task without one was stopped by a person or its quota."""
        self._state.task_id = task.task_id
        try:
            message = await self._orchestrator.assign(task)
        except AssignmentFailedError:
            return StepResult.FAILED
        finally:
            self._state.task_id = None
            found, self._state.found = self._state.found, []
            for type_, payload in found:
                self._record(type_, payload)
        return _RESULTS.get(message.status, StepResult.FAILED)

    async def _agent(self, context: StepContext[AgentStep]) -> StepReport:
        await self._orchestrator.hold()
        before = self._orchestrator.model_calls
        result = await self._run(context)
        return StepReport(result=result, model_calls=self._orchestrator.model_calls - before)

    async def _run(self, context: StepContext[AgentStep]) -> StepResult:
        step, state = context.step.id, self._state
        if step == FORMALIZE_AGENT:
            self._visited += 1
        ready = {
            EXTRACT_AGENT: True,
            FORMALIZE_AGENT: state.form is not None and not state.questions,
            CLASSIFY_AGENT: state.passed,
        }
        if not ready[step]:
            return StepResult.FAILED
        result = await self._assign(
            AgentTask(
                task_id=f"{step}-{context.visit}",
                agent_id=step,
                input={"model_calls": context.remaining_model_calls},
            )
        )
        if step == FORMALIZE_AGENT and result is StepResult.PARTIAL and self._last_visit:
            return StepResult.FAILED
        return result

    async def _approval(self, context: StepContext[ApprovalStep]) -> StepReport:
        """Ask until nothing is open; without a question the step succeeds at once.

        ``PARTIAL`` says that a person accepted the candidate, so none has to be written.
        """
        await self._orchestrator.hold()
        asked = 0
        while self._state.questions or self._state.undecided:
            asked += 1
            task_id = f"{context.step.id}-{context.visit}-{asked}"
            result = await self._assign(AgentTask(task_id=task_id, agent_id=CLARIFY_AGENT))
            if result is not StepResult.SUCCEEDED:
                return StepReport(result=StepResult.FAILED)
        if self._state.accepted:
            return StepReport(result=StepResult.PARTIAL)
        if self._last_visit:
            return StepReport(result=StepResult.FAILED)
        return StepReport(result=StepResult.SUCCEEDED)

    async def _check(self, context: StepContext[CheckStep]) -> StepReport:
        await self._orchestrator.hold()
        state = self._state
        if state.accepted:
            return StepReport(result=StepResult.SUCCEEDED)
        if state.form is None or state.candidate is None:
            return StepReport(result=StepResult.FAILED)
        state.check = check = check_fidelity(state.form.content, state.candidate)
        findings = tuple(f"{f.item.value}: {f.detail}" for f in check.findings)
        self._record(
            CANDIDATE_CHECKED,
            ProblemCandidateChecked(
                problem_id=state.problem_id,
                canonical_form_id=state.form.id,
                lean_code=state.candidate,
                status=check.status.value,
                findings=findings,
            ),
        )
        if check.status is FidelityStatus.MATCH:
            return StepReport(result=StepResult.SUCCEEDED)
        if check.status is FidelityStatus.UNKNOWN:
            return StepReport(result=StepResult.PARTIAL)
        state.refuse("It differs from the problem. " + "; ".join(findings))
        return StepReport(result=StepResult.FAILED)


__all__ = [
    "CANDIDATE_CHECKED",
    "CLARIFY_AGENT",
    "CLASSIFY_AGENT",
    "EXTRACT_AGENT",
    "FORMALIZE_AGENT",
    "MAX_PROBLEM_CHARS",
    "ClarifyAgent",
    "ClassifyAgent",
    "ExtractAgent",
    "Extraction",
    "FormalizeAgent",
    "IntakeBinding",
    "IntakeState",
    "parse_extraction",
]
