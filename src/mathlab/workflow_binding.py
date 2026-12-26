"""Binds the steps of a workflow to the agents of a run (F-22.09).

A workflow run is an ordinary run of one ``Orchestrator``, so stream, pause, stop and budgets
work as for every run. A step hands a task to that orchestrator and waits for its result. A
``CHECK`` step succeeds only if the Verification Agent reports a result of the verification
backend; no binding sets a verification status.

Five shapes of workflow are bound. ``require_bound`` tells which one a workflow has:

``PROOF``
    Only checks of the target, over a proof given at the start (workflow C).
``SEARCH``
    A proof search (workflow B). ``TACTIC_GENERATOR`` steps run the search agent, ``CRITIC``
    steps the critic, the ``KNOWLEDGE`` steps ``fetch_methods`` and ``find_lemmas`` the method
    selection (F-22.13) and the lemma lookup. The search agent has its accepted proof and its
    auxiliary lemmas checked while it runs, so the check steps read those results.
``REFUTATION``
    A search for a checked counterexample (workflow E), bound in ``mathlab.workflow_refutation``.
``POST_PROCESSING``
    The post-processing of an ended run (workflow D) and the extraction of lemmas from its
    proofs (F-25.08), bound in ``mathlab.workflow_post_processing``. Its only check is that of
    the extracted lemmas.
``INTAKE``
    Taking a problem in (workflow A), bound in ``mathlab.workflow_intake``. Only this shape has
    ``APPROVAL`` steps: the run waits there for the answer of a person.

Every other step is refused before the run starts.
"""

from collections.abc import MutableSequence
from enum import StrEnum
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
    StartInput,
    StepResult,
    Workflow,
)
from mathlab.knowledge.knowledge_agent import entry
from mathlab.knowledge.knowledge_reuse import TargetLemmas
from mathlab.knowledge.retrieval import data_version
from mathlab.method_selection import MethodSelectionAgent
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
METHOD_SELECTION_AGENT = "method-selection"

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
    REFUTATION = "REFUTATION"
    POST_PROCESSING = "POST_PROCESSING"
    INTAKE = "INTAKE"


REFUTATION_TOOLS: dict[str, frozenset[str]] = {
    AgentRole.GENERAL.value: frozenset(),
    AgentRole.EXPERIMENTAL.value: frozenset({"simulation.run"}),
    AgentRole.COUNTEREXAMPLE_GENERATOR.value: frozenset({"smt.solve"}),
    AgentRole.CONJECTURE_GENERATOR.value: frozenset(),
}
"""The roles a refutation workflow may use and the tools their agents call."""


POST_PROCESSING_STEPS: dict[str, tuple[str, frozenset[str]]] = {
    "metrics": (AgentRole.GENERAL.value, frozenset()),
    "compare": (AgentRole.CRITIC.value, frozenset()),
    "knowledge": (AgentRole.KNOWLEDGE.value, frozenset()),
    "failures": (AgentRole.KNOWLEDGE.value, frozenset()),
    "replay": (AgentRole.GENERAL.value, frozenset()),
    "report": (AgentRole.EXPLANATION.value, frozenset({"model.complete"})),
    "lemmas": (AgentRole.GENERAL.value, frozenset()),
}
"""Role and tools of each step of a post-processing workflow; it is bound by its id."""


LEMMAS_STEP = "lemmas"
"""Takes lemma candidates out of the verified proofs of a run (F-25.08)."""


def checks_lemmas(workflow: Workflow) -> bool:
    """Whether a post-processing workflow has extracted lemmas checked."""
    return any(isinstance(step, CheckStep) for step in workflow.steps)


INTAKE_STEPS: dict[str, frozenset[str]] = {
    "extract": frozenset({"model.complete"}),
    "formalize": frozenset({"model.complete", "lean.verify"}),
    "classify": frozenset(),
}
"""Tools of each agent step of an intake workflow; it is bound by its id, role ``GENERAL``."""


def _refuses_options(step: AgentStep) -> None:
    if step.model is not None or step.quota is not None or step.methods:
        raise UnboundStepError(
            f"step {step.id!r} sets a model, quota or methods, which no binding applies yet"
        )


def _require_post_processing(workflow: Workflow) -> None:
    extracts = any(step.id == LEMMAS_STEP for step in workflow.steps)
    if extracts and not checks_lemmas(workflow):
        raise UnboundStepError(f"step {LEMMAS_STEP!r} needs a check of its lemmas")
    for step in workflow.steps:
        if isinstance(step, EndStep):
            continue
        if (
            extracts
            and isinstance(step, CheckStep)
            and step.subject is CheckSubject.LEMMAS
            and CheckKind.KERNEL_VERIFICATION in step.checks
            and set(step.checks) <= {CheckKind.KERNEL_VERIFICATION, CheckKind.FORBIDDEN_CONSTRUCTS}
        ):
            continue
        if not isinstance(step, AgentStep) or step.id not in POST_PROCESSING_STEPS:
            raise UnboundStepError(f"step {step.id!r} cannot be executed yet")
        role, tools = POST_PROCESSING_STEPS[step.id]
        if step.role != role:
            raise UnboundStepError(f"step {step.id!r} needs the role {role}")
        if step.id == LEMMAS_STEP and step.max_visits != 1:
            raise UnboundStepError(
                f"step {step.id!r} needs max_visits 1: a second visit would find the same lemmas"
            )
        _refuses_options(step)
        if step.parallel != 1:
            raise UnboundStepError(f"step {step.id!r} cannot run in parallel yet")
        if set(step.tools) != tools:
            raise UnboundStepError(f"step {step.id!r} declares other tools than it uses")


def _require_intake(workflow: Workflow) -> None:
    for step in workflow.steps:
        if isinstance(step, EndStep):
            continue
        if isinstance(step, ApprovalStep):
            if not any(
                t.source == step.id and t.when is StepResult.PARTIAL for t in workflow.transitions
            ):
                raise UnboundStepError(
                    f"step {step.id!r} needs a PARTIAL transition for an accepted candidate"
                )
            continue
        if (
            isinstance(step, CheckStep)
            and set(step.checks) == {CheckKind.SEMANTIC_FIDELITY}
            and step.subject is CheckSubject.TARGET
        ):
            continue
        if not isinstance(step, AgentStep) or step.id not in INTAKE_STEPS:
            raise UnboundStepError(f"step {step.id!r} cannot be executed yet")
        if step.role != AgentRole.GENERAL.value:
            raise UnboundStepError(f"step {step.id!r} needs the role {AgentRole.GENERAL.value}")
        _refuses_options(step)
        if step.parallel != 1:
            raise UnboundStepError(f"step {step.id!r} cannot run in parallel yet")
        if set(step.tools) != INTAKE_STEPS[step.id]:
            raise UnboundStepError(f"step {step.id!r} declares other tools than it uses")


def _require_refutation(workflow: Workflow) -> None:
    for step in workflow.steps:
        if isinstance(step, EndStep):
            continue
        if isinstance(step, AgentStep) and step.role in REFUTATION_TOOLS:
            _refuses_options(step)
            if step.parallel != 1:
                raise UnboundStepError(f"step {step.id!r} cannot run in parallel yet")
            if set(step.tools) != REFUTATION_TOOLS[step.role]:
                raise UnboundStepError(f"step {step.id!r} declares other tools than it uses")
            continue
        if (
            isinstance(step, CheckStep)
            and set(step.checks) == {CheckKind.COUNTEREXAMPLE}
            and step.subject is CheckSubject.TARGET
        ):
            continue
        raise UnboundStepError(f"step {step.id!r} cannot be executed yet")


def _searches(step: object) -> bool:
    return isinstance(step, AgentStep) and step.role == AgentRole.TACTIC_GENERATOR.value


def require_bound(workflow: Workflow) -> Binding:
    """The binding of ``workflow``; refuse a step without one, before any event of a run.

    Raises:
        UnboundStepError: Names the first such step.
    """
    if workflow.start.input is StartInput.FINISHED_RUN:
        _require_post_processing(workflow)
        return Binding.POST_PROCESSING
    if workflow.start.input is StartInput.RAW_PROBLEM:
        _require_intake(workflow)
        return Binding.INTAKE
    if any(
        isinstance(step, CheckStep) and CheckKind.COUNTEREXAMPLE in step.checks
        for step in workflow.steps
    ):
        _require_refutation(workflow)
        return Binding.REFUTATION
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
            _refuses_options(step)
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


def verified(message: AgentResultMessage) -> bool:
    """Whether the Verification Agent reports a result of the verification backend."""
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
        if verified(message):
            return StepReport(result=StepResult.SUCCEEDED)
        return StepReport(result=StepResult.FAILED)

    async def _agent(self, context: StepContext[AgentStep]) -> StepReport:
        raise UnboundStepError(f"step {context.step.id!r} cannot be executed yet")

    async def _approval(self, context: StepContext[ApprovalStep]) -> StepReport:
        raise UnboundStepError(f"step {context.step.id!r} cannot be executed yet")


class SearchBinding:
    """The step handlers of one run that searches a proof of its confirmed target.

    The agents are those of the run under ``SEARCH_STEP_AGENT``, ``CRITIC_STEP_AGENT``,
    ``METHOD_SELECTION_AGENT`` and, if there is knowledge to reuse, ``LEMMA_LOOKUP_AGENT``.
    ``seed`` is the cell the search agent takes its seed from; every search step puts its own
    seed there.
    """

    def __init__(
        self,
        orchestrator: Orchestrator,
        target: ConfirmedStatement,
        search: SearchAgent,
        critic: CriticAgent,
        methods: MethodSelectionAgent,
        *,
        seed: MutableSequence[int],
        lookup: bool,
    ) -> None:
        self._orchestrator = orchestrator
        self._target = target
        self._search = search
        self._critic = critic
        self._seed = seed
        self._lookup = lookup
        self._methods = methods
        self._repair: str | None = None
        """Findings of the last repair step."""
        self._searched = 0
        self._proved = False
        self._lemma_results: list[AgentResultMessage] = []

    def handlers(self) -> StepHandlers:
        """The handlers the ``WorkflowExecutor`` of this run calls."""
        return StepHandlers(agent=self._agent, check=self._check, approval=no_approval)

    async def _agent(self, context: StepContext[AgentStep]) -> StepReport:
        await self._orchestrator.hold()
        before = self._orchestrator.model_calls
        step = context.step
        if step.role == AgentRole.TACTIC_GENERATOR.value:
            result = await self._run_search(context)
        elif step.role == AgentRole.CRITIC.value:
            result = await self._run_repair(context)
        elif step.id == FETCH_METHODS:
            result = await self._run_selection(context)
        else:
            if self._lookup:
                await self._orchestrator.assign(
                    AgentTask(task_id=f"{step.id}-{context.visit}", agent_id=LEMMA_LOOKUP_AGENT)
                )
            result = StepResult.SUCCEEDED
        return StepReport(result=result, model_calls=self._orchestrator.model_calls - before)

    async def _run_selection(self, context: StepContext[AgentStep]) -> StepResult:
        try:
            message = await self._orchestrator.assign(
                AgentTask(
                    task_id=f"{context.step.id}-{context.visit}", agent_id=METHOD_SELECTION_AGENT
                )
            )
        except AssignmentFailedError:  # the search can do without guidance
            return StepResult.FAILED
        chosen = message.status is AgentResultStatus.SUCCESS
        return StepResult.SUCCEEDED if chosen else StepResult.FAILED

    async def _run_search(self, context: StepContext[AgentStep]) -> StepResult:
        self._seed[0] = context.seed
        parts = [part for part in (self._methods.guidance, self._repair) if part]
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
        self._proved = any("-verify-" in m.task_id and verified(m) for m in handed)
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
            passed = any(verified(message) for message in self._lemma_results)
        else:
            passed = self._proved and not _target_changed(step, self._target)
        return StepReport(result=StepResult.SUCCEEDED if passed else StepResult.FAILED)


async def no_approval(context: StepContext[ApprovalStep]) -> StepReport:
    """The approval handler of a binding without approvals."""
    raise UnboundStepError(f"step {context.step.id!r} cannot be executed yet")


__all__ = [
    "BOUND_CHECKS",
    "CRITIC_STEP_AGENT",
    "INTAKE_STEPS",
    "LEMMAS_STEP",
    "LEMMA_LOOKUP_AGENT",
    "METHOD_SELECTION_AGENT",
    "POST_PROCESSING_STEPS",
    "PROOF_CHECKS",
    "RECHECK_AGENT",
    "REFUTATION_TOOLS",
    "SEARCH_STEP_AGENT",
    "VERIFY_AGENT",
    "Binding",
    "LemmaLookupAgent",
    "ProofCheckBinding",
    "SearchBinding",
    "UnboundStepError",
    "checks_lemmas",
    "no_approval",
    "require_bound",
    "verified",
]
