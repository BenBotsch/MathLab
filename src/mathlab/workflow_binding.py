"""Binds the steps of a workflow to the agents of a run (F-22.09).

A workflow run is an ordinary run of one ``Orchestrator``, so stream, pause, stop and budgets
work as for every run. A step hands a task to that orchestrator and waits for its result. A
``CHECK`` step succeeds only if the Verification Agent reports a result of the verification
backend; no binding sets a verification status.

Two shapes of workflow are bound. ``require_bound`` tells which one a workflow has:

``PROOF``
    Only checks of the target, over a proof given at the start (workflow C).
``SEARCH``
    A proof search (workflow B). ``TACTIC_GENERATOR`` steps run the search agent, ``CRITIC``
    steps the critic, the ``KNOWLEDGE`` steps ``fetch_methods`` and ``find_lemmas`` the method
    register and the lemma lookup. The search agent has its accepted proof and its auxiliary
    lemmas checked while it runs, so the check steps read those results.

Approvals (F-22.10) and every other step are refused before the run starts.
"""

from collections.abc import Callable, MutableSequence
from enum import StrEnum
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import JsonValue

from mathlab.agents.critic_agent import CriticAgent
from mathlab.agents.verification_agent import VerificationInput
from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus
from mathlab.core.event_types import KnowledgeRetrieved
from mathlab.core.target import ConfirmedStatement, statement_hash
from mathlab.core.workflow import (
    AgentStep,
    ApprovalStep,
    CheckKind,
    CheckStep,
    CheckSubject,
    EndStep,
    StepResult,
    Workflow,
)
from mathlab.knowledge.knowledge_agent import entry
from mathlab.knowledge.knowledge_reuse import TargetLemmas
from mathlab.knowledge.retrieval import data_version
from mathlab.methods.registry import MethodRegistry
from mathlab.orchestrator import (
    AgentContext,
    AgentTask,
    AssignmentFailedError,
    Orchestrator,
)
from mathlab.permissions import AgentRole
from mathlab.search.search_agent import SearchAgent
from mathlab.untrusted import ExternalKind, as_data
from mathlab.workflow_execution import StepContext, StepHandlers, StepReport

VERIFY_AGENT = "verification"
RECHECK_AGENT = "recheck"
"""A second Verification Agent whose checker has no cache."""
SEARCH_STEP_AGENT = "search"
CRITIC_STEP_AGENT = "critic"
LEMMA_LOOKUP_AGENT = "lemma-lookup"

FETCH_METHODS = "fetch_methods"
FIND_LEMMAS = "find_lemmas"
"""The two ``KNOWLEDGE`` steps differ only in their id, so they are bound by it."""
PROPOSALS_PER_CANDIDATE = 2
"""Proposals one visit of a search step may make, per parallel candidate of the step."""

PROOF_CHECKS = frozenset({CheckKind.KERNEL_VERIFICATION, CheckKind.INDEPENDENT_RECHECK})
"""Checks that run the verification backend; every bound check step needs one of them."""
BOUND_CHECKS = PROOF_CHECKS | {CheckKind.FORBIDDEN_CONSTRUCTS, CheckKind.TARGET_UNCHANGED}
"""The backend rejects forbidden constructs itself; the target hash is compared here."""


class UnboundStepError(ValueError):
    """The workflow holds a step this server cannot execute yet."""


class Binding(StrEnum):
    PROOF = "PROOF"
    SEARCH = "SEARCH"


def _searches(step: object) -> bool:
    return isinstance(step, AgentStep) and step.role == AgentRole.TACTIC_GENERATOR.value


def require_bound(workflow: Workflow) -> Binding:
    """The binding of ``workflow``; refuse a step without one, before any event of a run.

    Raises:
        UnboundStepError: Names the first such step.
    """
    search = any(_searches(step) for step in workflow.steps)
    widths = {
        step.parallel for step in workflow.steps if isinstance(step, AgentStep) and _searches(step)
    }
    if len(widths) > 1:
        raise UnboundStepError("search steps of different widths cannot be executed yet")
    for step in workflow.steps:
        if isinstance(step, EndStep):
            continue
        if isinstance(step, CheckStep) and set(step.checks) & PROOF_CHECKS:
            allowed = BOUND_CHECKS if not search else BOUND_CHECKS - {CheckKind.INDEPENDENT_RECHECK}
            if set(step.checks) <= allowed and (search or step.subject is CheckSubject.TARGET):
                continue
        if search and isinstance(step, AgentStep):
            if step.model is not None or step.quota is not None or step.methods:
                raise UnboundStepError(
                    f"step {step.id!r} sets a model, quota or methods, which no binding applies yet"
                )
            calls_model = step.role in {
                AgentRole.TACTIC_GENERATOR.value,
                AgentRole.CRITIC.value,
            }
            if calls_model != ("model.complete" in step.tools):
                raise UnboundStepError(f"step {step.id!r} declares other tools than it uses")
            if step.role in {AgentRole.TACTIC_GENERATOR.value, AgentRole.CRITIC.value}:
                continue
            if step.role == AgentRole.KNOWLEDGE.value and step.id in {FETCH_METHODS, FIND_LEMMAS}:
                continue
        raise UnboundStepError(f"step {step.id!r} cannot be executed yet")
    return Binding.SEARCH if search else Binding.PROOF


def method_hint() -> str:
    """The executable methods of the register, for the prompts of a search.

    No method is selected: every method has preconditions, and none is established at the start.
    """
    registry = MethodRegistry()
    registry.load_directory(Path(__file__).parent / "methods")
    lines = [
        f"- {method.id}: {', '.join(method.strategy)}"
        for method in registry.latest()
        if method.execution == "executable"
    ]
    return "Proof methods you may use:\n" + "\n".join(lines) + "\n"


class LemmaLookupAgent:
    """Looks up the verified lemmas a search may reuse and records their origin."""

    role = AgentRole.KNOWLEDGE
    version = "0.1.0"

    def __init__(self, knowledge: TargetLemmas, lean_statement: str) -> None:
        self._knowledge = knowledge
        self._statement = lean_statement

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        await ctx.checkpoint()
        source = self._knowledge.source
        premises = []
        for lemma in self._knowledge.find(self._statement):
            obj = source.get(lemma.object_id)
            assert obj is not None  # find loaded it from this source
            premises.append(entry(obj, ("reuse",)))
        ctx.emit(
            "knowledge.retrieved",
            KnowledgeRetrieved(
                goal=self._statement,
                stages=("reuse",),
                data_version=data_version(source),
                premises=tuple(premises),
            ),
        )
        return AgentResultMessage(
            task_id=task.task_id,
            agent=task.agent_id,
            status=AgentResultStatus.SUCCESS,
            method="lemma reuse lookup",
            verification={},
            evidence_ids=(),
            generated_lemmas=(),
            remaining_goals=0,
            recommended_next_action=None if premises else "no reusable lemma found",
        )


def _verified(message: AgentResultMessage) -> bool:
    return (
        message.status is AgentResultStatus.SUCCESS and "proof" in message.verification_result_ids
    )


def _target_changed(step: CheckStep, target: ConfirmedStatement) -> bool:
    if CheckKind.TARGET_UNCHANGED not in step.checks:
        return False
    digest = statement_hash(target.lean_code, target.imports, target.toolchain)
    return digest != target.statement_hash


class ProofCheckBinding:
    """The step handlers of one run that checks one proof against its confirmed target."""

    def __init__(
        self,
        orchestrator: Orchestrator,
        target: ConfirmedStatement,
        proof: str,
        *,
        step_id: UUID,
        attempt_id: UUID,
        rechecks: bool = True,
    ) -> None:
        self._orchestrator = orchestrator
        self._target = target
        self._proof = proof
        self._step_id = step_id
        self._attempt_id = attempt_id
        self._rechecks = rechecks
        """Whether the workflow has an independent recheck."""

    def handlers(self) -> StepHandlers:
        """The handlers the ``WorkflowExecutor`` of this run calls."""
        return StepHandlers(agent=self._agent, check=self._check, approval=self._approval)

    async def _check(self, context: StepContext[CheckStep]) -> StepReport:
        await self._orchestrator.hold()
        step = context.step
        target = self._target
        if _target_changed(step, target):
            return StepReport(result=StepResult.FAILED)
        recheck = CheckKind.INDEPENDENT_RECHECK in step.checks
        # ``proof.completed`` follows the last check only, so it is given its attempt there.
        data = VerificationInput(
            statement_id=target.id,
            statement_hash=target.statement_hash,
            lean_statement=target.lean_code,
            proof_code=self._proof,
            step_id=self._step_id,
            attempt_id=self._attempt_id if recheck or not self._rechecks else None,
        )
        message = await self._orchestrator.assign(
            AgentTask(
                task_id=f"{step.id}-{context.visit}",
                agent_id=RECHECK_AGENT if recheck else VERIFY_AGENT,
                input=data.model_dump(mode="json"),
            )
        )
        if _verified(message):
            return StepReport(result=StepResult.SUCCEEDED)
        return StepReport(result=StepResult.FAILED)

    async def _agent(self, context: StepContext[AgentStep]) -> StepReport:
        raise UnboundStepError(f"step {context.step.id!r} cannot be executed yet")

    async def _approval(self, context: StepContext[ApprovalStep]) -> StepReport:
        raise UnboundStepError(f"step {context.step.id!r} cannot be executed yet")


class SearchBinding:
    """The step handlers of one run that searches a proof of its confirmed target.

    The agents are those of the run under ``SEARCH_STEP_AGENT``, ``CRITIC_STEP_AGENT`` and, if
    there is knowledge to reuse, ``LEMMA_LOOKUP_AGENT``. ``seed`` is the cell the search agent
    takes its seed from; every search step puts its own seed there.
    """

    def __init__(
        self,
        orchestrator: Orchestrator,
        target: ConfirmedStatement,
        search: SearchAgent,
        critic: CriticAgent,
        *,
        seed: MutableSequence[int],
        lookup: bool,
        methods: Callable[[], str] = method_hint,
    ) -> None:
        self._orchestrator = orchestrator
        self._target = target
        self._search = search
        self._critic = critic
        self._seed = seed
        self._lookup = lookup
        self._methods = methods
        self._hint: str | None = None
        """Method guidance of ``fetch_methods``."""
        self._repair: str | None = None
        """Findings of the last repair step."""
        self._searched = 0
        self._proved = False
        self._lemma_results: list[AgentResultMessage] = []

    def handlers(self) -> StepHandlers:
        """The handlers the ``WorkflowExecutor`` of this run calls."""
        return StepHandlers(agent=self._agent, check=self._check, approval=_no_approval)

    async def _agent(self, context: StepContext[AgentStep]) -> StepReport:
        await self._orchestrator.hold()
        before = self._orchestrator.model_calls
        step = context.step
        if step.role == AgentRole.TACTIC_GENERATOR.value:
            result = await self._run_search(context)
        elif step.role == AgentRole.CRITIC.value:
            result = await self._run_repair(context)
        elif step.id == FETCH_METHODS:
            self._hint = self._methods()
            result = StepResult.SUCCEEDED
        else:
            if self._lookup:
                await self._orchestrator.assign(
                    AgentTask(task_id=f"{step.id}-{context.visit}", agent_id=LEMMA_LOOKUP_AGENT)
                )
            result = StepResult.SUCCEEDED
        return StepReport(result=result, model_calls=self._orchestrator.model_calls - before)

    async def _run_search(self, context: StepContext[AgentStep]) -> StepResult:
        self._seed[0] = context.seed
        parts = [part for part in (self._hint, self._repair) if part]
        data: dict[str, JsonValue] = {"hint": "\n".join(parts)} if parts else {}
        if self._searched:
            # A further search is a new attempt on a branch with a root of its own.
            data |= {"branch_id": str(uuid4()), "attempt_id": str(uuid4())}
        self._searched += 1
        try:
            messages = await self._orchestrator.assign_tree(
                AgentTask(
                    task_id=f"{context.step.id}-{context.visit}",
                    agent_id=SEARCH_STEP_AGENT,
                    input=data,
                )
            )
        except AssignmentFailedError:  # stopped by a person or over its quota
            return StepResult.FAILED
        search, handed = messages[0], messages[1:]
        self._proved = any("-verify-" in m.task_id and _verified(m) for m in handed)
        self._lemma_results.extend(m for m in handed if "-lemma-" in m.task_id)
        if search.status is AgentResultStatus.PARTIAL_SUCCESS:
            return StepResult.SUCCEEDED
        return StepResult.FAILED

    async def _run_repair(self, context: StepContext[AgentStep]) -> StepResult:
        rejection = self._search.last_rejection
        if rejection is None or context.remaining_model_calls < 1:
            return StepResult.FAILED
        proof, feedback = rejection
        try:
            await self._orchestrator.assign(
                AgentTask(
                    task_id=f"{context.step.id}-{context.visit}",
                    agent_id=CRITIC_STEP_AGENT,
                    input={
                        "statement_id": str(self._target.id),
                        "lean_statement": self._target.lean_code,
                        "proof_code": proof or "<empty>",
                    },
                )
            )
        except AssignmentFailedError:
            return StepResult.FAILED
        findings = "\n".join(f"{f.kind}: {f.message}" for f in self._critic.last_findings)
        report = f"{feedback}\n{findings}"
        self._repair = (
            "An earlier search failed. Change the strategy. Checker output and review:\n"
            + as_data(report, ExternalKind.TOOL_OUTPUT, source="critic")
        )
        return StepResult.SUCCEEDED

    async def _check(self, context: StepContext[CheckStep]) -> StepReport:
        await self._orchestrator.hold()
        step = context.step
        if step.subject is CheckSubject.LEMMAS:
            passed = any(_verified(message) for message in self._lemma_results)
        else:
            passed = self._proved and not _target_changed(step, self._target)
        return StepReport(result=StepResult.SUCCEEDED if passed else StepResult.FAILED)


async def _no_approval(context: StepContext[ApprovalStep]) -> StepReport:
    raise UnboundStepError(f"step {context.step.id!r} cannot be executed yet")


__all__ = [
    "BOUND_CHECKS",
    "CRITIC_STEP_AGENT",
    "LEMMA_LOOKUP_AGENT",
    "PROOF_CHECKS",
    "RECHECK_AGENT",
    "SEARCH_STEP_AGENT",
    "VERIFY_AGENT",
    "Binding",
    "LemmaLookupAgent",
    "ProofCheckBinding",
    "SearchBinding",
    "UnboundStepError",
    "method_hint",
    "require_bound",
]
