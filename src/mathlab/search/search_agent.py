"""Search agent: the proof search of a run as an agent of the orchestrator (ADR-0009; F-20.14).

The agent drives a ``SearchSession`` (F-08.05) over the run's target. It takes a goal from the
frontier, asks the model for a complete proof and writes it through the session as
``proof.expansion.created`` with a waiting step plus ``proof.step.proposed`` on the goal's node.
Then the verification engine checks it. A failed check becomes ``proof.step.rejected`` with the
F-09.03 classification, and the goal goes back to the frontier with the checker's message in
the next prompt.

The agent never claims verification. A proof the checker accepted stays a waiting step and is
handed to the Verification Agent (F-07.09), whose ``proof.step.verified`` marks the node
``VERIFIED``. The session's own run and budget events do not occur in agent mode: the budget
controller is shared with the orchestrator, which writes ``branch.prioritized`` itself, and
pause and resume belong to the orchestrator as well.

Branches of the search are goal nodes: the session charges each iteration to the node it
expanded, so ``branch.prioritize`` addresses a node id. A task with ``branch_id`` in its input
comes from ``branch.investigate`` (F-20.04). It writes ``proof.branch.created`` and searches the
target again in a new session whose root node is the new branch. The goal of ``proof_node_id``
or, without one, of ``parent_branch_id`` goes into the prompts as the goal to work on.

The checker only checks the target, so the agent proposes proofs only at goals that state the
target (F-08.19). Open subgoals of a forked source stay open in the graph.

With ``attempts`` the start task writes ``proof.attempt.started`` with the target's
``attempt_id`` and the session seed before its first proposal and ``proof.attempt.finished`` when
it ends (F-07.17). Branch tasks belong to the same attempt and write neither.

With ``lemmas`` the prompt allows auxiliary lemmas before the proof (F-08.14). The agent takes
them out of the reply with :func:`mathlab.proofs.lemmas.split_lemmas`; only the rest is the
proposal for the goal. Each lemma not seen before in this run gets its own goal node with
``proof.goal.created`` and ``lemma.discovered`` under the node id as ``lemma_id``, and a ``LEMMA``
task for the Verification Agent against the lemma's target from ``LemmaTargets``. The lemma is
checked whether or not the main proof succeeds; its ``lemma.verified`` comes from the
Verification Agent only.

With ``parallel.width`` > 1 the agent asks for several proofs of the taken goal at once in a
round of ``mathlab.search.parallel_candidates`` (F-08.08, F-08.16). Each candidate is written as its
own waiting step with ``proof.step.proposed`` as soon as the model answers, and is checked on its
own; a rejection is written as ``proof.step.rejected``. The first proof the checker accepts ends
the round: the others are cancelled, and steps already proposed for them stay waiting in the
log. Without an accepted proof the feedback of the ``beam_width`` rejections with the fewest
checker messages goes into the next prompts. Each candidate counts as one proposal against
``max_proposals`` and one iteration against the shared budget; a round never starts more
candidates than either allows. A pause cancels the running round; the candidates written and
checked so far are kept, so the resumed round neither loses a written step nor checks a
candidate again.

With ``knowledge`` (``knowledge_reuse.TargetLemmas`` for the run's target, filtered as ADR-0013
requires) the agent looks up verified lemmas from earlier runs once and lists them in every
prompt. A proposal that names one gets the lemma inlined as ``have`` and cites it in
``proof.step.proposed.sources`` (F-10.22), so ``knowledge_reuse.reuse_counts`` counts it once the
step is verified.

With ``premises`` (the ``premise_index.PremiseIndex`` of the pinned Mathlib) every prompt lists
the Mathlib theorems the index finds for the current goal, each with its exact reference. When a
proposal fails, the feedback also names the qualified theorem names it used that are no Mathlib
theorem of this version, so a hallucinated lemma is called out (F-10.24, ARCH §21).

With ``policy`` a ``SearchPolicy`` chooses the next goal of the frontier through
``SearchSession.take_ranked`` (F-08.12); without, the session's strategy does.

After each proposal and each check result the agent publishes the state of the task's search as
``visualization.published`` of kind ``diagram`` with the level ``UNRESOLVED`` (F-21.20). Later
states replace earlier ones under the same ``visualization_id``.
"""

import functools
import random
import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from mathlab.agents.tactic_generator import (
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    VERIFICATION_AGENT,
    accepted,
    extract_proof,
    record_check_usage,
)
from mathlab.attempt_recording import AttemptLog, AttemptSpec
from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus, PartVerification
from mathlab.core.contracts import (
    RequestContext,
    SearchPolicy,
    VerificationEngine,
    VerifyRequest,
)
from mathlab.core.event_types import (
    LemmaDiscovered,
    Payload,
    ProofBranchCreated,
    ProofExpansionCreated,
    ProofGoalCreated,
    ProofNodeAssessed,
    ProofStepProposed,
    ProofStepRejected,
)
from mathlab.core.failures import classify
from mathlab.core.lean_context import join_source, split_context
from mathlab.core.provenance import SourceRef
from mathlab.core.run import WorkflowStep
from mathlab.core.tracing import bound_span_attributes
from mathlab.knowledge.knowledge_reuse import ReusableLemma, TargetLemmas, prompt_hint, with_lemmas
from mathlab.knowledge.premise_index import PremiseIndex, premise_hint, unknown_names
from mathlab.model_adapter import InferenceConfig, ModelAdapter, ModelRequest
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.permissions import AgentRole, Tool
from mathlab.proofs.lemmas import LemmaCandidate, LemmaTargets, split_lemmas
from mathlab.search.parallel_candidates import CandidateResult, ParallelConfig, run_round
from mathlab.search.proof_state import ActionKind
from mathlab.search.run_fork import ForkState
from mathlab.search.search_checkpoint import (
    GoalSizeEstimator,
    OpenGoal,
    Outcome,
    SearchSession,
    SolvabilityEstimator,
)
from mathlab.search.search_strategies import Strategy, goal_size
from mathlab.search_budget import SearchBudgetController, Usage
from mathlab.untrusted import ExternalKind, as_data
from mathlab.visualization_events import EVENT_TYPE, ProposalState, derivation_diagram

VERSION = "0.1.0"
STRATEGY = "proof-search"
"""Strategy of the attempt the agent records (F-07.17)."""
PREMISE_COUNT = 8
"""Mathlib premises listed per prompt (F-10.24)."""
LEMMA_HINT = (
    "\nYou may state reusable auxiliary lemmas before the proof, each as its own "
    "`theorem name ... := by ...` block starting a line. They are checked separately; the "
    "final proof, starting with `by` on its own line, must not use them."
)
"""Added to the prompt when the agent collects lemmas (F-08.14)."""


class SearchTarget(BaseModel):
    """The confirmed target of the run the agent searches."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    statement_id: UUID
    statement_hash: str = Field(min_length=1)
    lean_statement: str = Field(min_length=1)
    attempt_id: UUID


class SearchInput(BaseModel):
    """``AgentTask.input`` of a search task; other keys, such as the target, are ignored."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    branch_id: UUID | None = None
    parent_branch_id: UUID | None = None
    proof_node_id: UUID | None = None
    hint: str | None = None
    """Guidance added to every prompt of the task, e.g. by a workflow step (F-22.09)."""
    attempt_id: UUID | None = None
    """A new attempt the task and everything after it belong to, recorded by this task."""


@dataclass
class _Candidate:
    """A candidate of the running round, kept across a pause."""

    step_id: UUID
    proof: str
    result: CandidateResult | None = None
    """Set once the checker answered."""


@dataclass
class _Search:
    """One task's search, kept across a cancel-and-requeue by a pause (F-20.01)."""

    ctx: AgentContext
    session: SearchSession | None = None
    proposals: int = 0
    feedback: str | None = None
    hint: str | None = None
    focus: str | None = None
    """Goal of the investigated node, shown to the model; the check stays the target's."""
    parked: tuple[OpenGoal, ...] = ()
    """Open goals of a forked source that the search cannot check; open, but never taken."""
    current: OpenGoal | None = None
    """The goal taken from the frontier and not yet written back."""
    pending: tuple[UUID, str] | None = None
    """Step and proof for ``current``, written as proposed but not yet checked."""
    step_nodes: dict[UUID, UUID] = field(default_factory=dict)
    last_step: UUID | None = None
    raw: str | None = None
    """Model reply of the proposal being written."""
    sources: tuple[SourceRef, ...] = ()
    """Reused knowledge the proposal being written cites (F-10.22)."""
    records_attempt: bool = False
    """True if this task writes the attempt events of the run (F-07.17)."""
    round: dict[int, _Candidate] = field(default_factory=dict)
    """Candidates of the running parallel round by index (F-08.16)."""
    round_width: int = 0
    """Width of the running round; a resumed round keeps it."""
    shown: dict[UUID, tuple[int, ProposalState]] = field(default_factory=dict)
    """Number and state of each proposal of this task by step, for the diagram."""
    lemma_names: list[str] = field(default_factory=list)
    """Auxiliary lemmas this task discovered, for the diagram."""


class SearchAgent:
    """Runs the proof search of one run; construct one per run."""

    role = AgentRole.GENERAL
    """Writes goals, expansions, proposals and rejections; never verification results."""

    def __init__(
        self,
        model: ModelAdapter,
        verifier: VerificationEngine,
        target: SearchTarget,
        budget: SearchBudgetController,
        *,
        model_name: str,
        max_proposals: int = 3,
        timeout_seconds: float = 300.0,
        seed: Callable[[], int] = lambda: secrets.randbits(64),
        attempts: AttemptSpec | None = None,
        lemmas: LemmaTargets | None = None,
        imports: tuple[str, ...] = ("Mathlib",),
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        parallel: ParallelConfig | None = None,
        policy: SearchPolicy | None = None,
        estimator: SolvabilityEstimator | None = None,
        fork: ForkState | None = None,
        knowledge: TargetLemmas | None = None,
        premises: PremiseIndex | None = None,
    ) -> None:
        if max_proposals < 1:
            raise ValueError("max_proposals must be at least 1")
        self._model = model
        self._verifier = verifier
        self.parallel = parallel or ParallelConfig()
        self._policy = policy
        self._estimator: SolvabilityEstimator = estimator or GoalSizeEstimator()
        """Assesses each goal on its first expansion (F-08.17)."""
        self._lemmas = lemmas
        self._imports = imports
        self._clock = clock
        self._lemma_nodes: dict[str, UUID] = {}
        """Lemma statement to its node and ``lemma_id``, across all tasks of the run."""
        self.target = target
        self.budget = budget
        """Shared with the orchestrator as its ``search_budget``."""
        self._config = InferenceConfig(
            model=model_name, system_prompt=SYSTEM_PROMPT, prompt_version=PROMPT_VERSION
        )
        self.max_proposals = max_proposals
        self.timeout_seconds = timeout_seconds
        self._seed = seed
        self._attempts = (
            None
            if attempts is None
            else AttemptLog(attempts, agent_version=VERSION, strategy_id=STRATEGY)
        )
        self._searches: dict[str, _Search] = {}
        self._goals: dict[UUID, str] = {}
        self._focus: dict[UUID, str] = {}
        """Goal a branch was asked to work on, by branch node."""
        self._fork = fork
        """Search state of the source run the start task continues from (F-19.11)."""
        self._knowledge = knowledge
        self._reusable: tuple[ReusableLemma, ...] | None = None
        """Verified lemmas found for the target, once looked up."""
        self._premises = premises
        self.last_rejection: tuple[str, str] | None = None
        """Proof and checker feedback of the last rejected proposal."""

    @property
    def inference(self) -> InferenceConfig:
        return self._config

    @property
    def version(self) -> str:
        return VERSION

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        search = self._searches.get(task.task_id)
        if search is None:
            search = self._searches[task.task_id] = _Search(ctx)
        search.ctx = ctx
        if search.session is None:
            data = SearchInput.model_validate(task.input)
            search.hint = data.hint
            if data.attempt_id is not None:
                self.target = self.target.model_copy(update={"attempt_id": data.attempt_id})
            seed = self._seed()
            fork, self._fork = (self._fork, None) if data.branch_id is None else (None, self._fork)
            search.session = (
                self._start(data, search, seed)
                if fork is None
                else self._continue(fork, search, seed)
            )
            # Branch tasks continue the run's attempt; only the start task opens and closes it.
            search.records_attempt = self._attempts is not None and (
                data.branch_id is None or data.attempt_id is not None
            )
            if search.records_attempt:
                assert self._attempts is not None
                self._attempts.start(
                    ctx, self.target.attempt_id, self.target.statement_id, self._config, seed
                )
        session = search.session
        if self.parallel.width > 1:
            return await self._run_parallel(search, session, task, ctx)
        stop_reason = "proposals_exhausted"
        while search.proposals < self.max_proposals or search.pending is not None:
            if search.pending is None:
                if search.current is None:
                    await ctx.checkpoint()
                    if self.budget.exhausted() is not None:
                        stop_reason = "budget_exhausted"
                        break
                    search.current = await self._take(session, ctx, task)
                    if search.current is None:
                        if session.frontier:
                            # Every open goal waits for a person (F-20.11).
                            await ctx.wait_for_resolution()
                            continue
                        stop_reason = "frontier_empty"
                        break
                await ctx.checkpoint()
                search.raw, proof, lemmas, search.sources = await self._ask(
                    search, search.current.goal, task, ctx
                )
                # The proposal is written before the check, as a step still waiting, so the
                # log keeps it even when the checker fails.
                session.apply(
                    search.current,
                    [Outcome(action_kind=ActionKind.TACTIC, action=proof or "<empty>")],
                )
                new = self._discover(lemmas, task, ctx)
                search.proposals += 1
                assert search.last_step is not None
                search.pending = (search.last_step, proof)
                search.lemma_names.extend(new)
                search.shown[search.last_step] = (search.proposals, "in check")
                self._show(search, task, search.current.node_id)
            step_id, proof = search.pending
            current = search.current
            assert current is not None
            await ctx.checkpoint()
            with (
                bound_span_attributes(
                    proof_node_id=str(current.node_id), attempt_id=str(self.target.attempt_id)
                ),
                ctx.tool(Tool.LEAN_VERIFY),
            ):
                response = await self._verifier.verify(
                    VerifyRequest(
                        statement_id=self.target.statement_id,
                        statement_hash=self.target.statement_hash,
                        lean_code=self.target.lean_statement,
                        proof_code=proof,
                    ),
                    self._ctx(ctx, task),
                )
            record_check_usage(ctx, response)
            search.current, search.pending = None, None
            if accepted(response):
                self._show(search, task, current.node_id, step_id, "accepted")
                del self._searches[task.task_id]
                self._finish(search, "proof_accepted", 0)
                ctx.hand_back(self._verification(task, step_id, proof, current, search))
                return self._message(
                    task, AgentResultStatus.PARTIAL_SUCCESS, 0, "record verification"
                )
            search.feedback = self._feedback(response.messages, proof)
            self.last_rejection = (proof, search.feedback)
            # A rejected step changes nothing: the goal stays open.
            unchanged = session.open_state(current, *search.parked)
            ctx.emit(
                "proof.step.rejected",
                ProofStepRejected(
                    step_id=step_id,
                    failure_code=classify(search.feedback).failure_class.failure_code,
                    message=search.feedback,
                    state_after_fingerprint=unchanged.fingerprint,
                    state_after=unchanged,
                ),
                proof_node_id=search.step_nodes[step_id],
            )
            self._show(search, task, current.node_id, step_id, "rejected")
            session.frontier.append(current)
        del self._searches[task.task_id]
        self._finish(search, stop_reason, 1)
        return self._message(task, AgentResultStatus.FAILURE, 1, "repair or change strategy")

    async def _take(
        self, session: SearchSession, ctx: AgentContext, task: AgentTask
    ) -> OpenGoal | None:
        if self._policy is None:
            return session.take(ctx.blocked)
        return await session.take_ranked(self._policy, self._ctx(ctx, task), ctx.blocked)

    async def _run_parallel(
        self, search: _Search, session: SearchSession, task: AgentTask, ctx: AgentContext
    ) -> AgentResultMessage:
        """The search loop with rounds of parallel candidates (F-08.16)."""
        stop_reason = "proposals_exhausted"
        while search.proposals < self.max_proposals or search.round:
            if search.current is None:
                await ctx.checkpoint()
                if self.budget.exhausted() is not None:
                    stop_reason = "budget_exhausted"
                    break
                search.current = await self._take(session, ctx, task)
                if search.current is None:
                    if session.frontier:
                        await ctx.wait_for_resolution()
                        continue
                    stop_reason = "frontier_empty"
                    break
            current = search.current
            if not search.round:
                search.round_width = min(self.parallel.width, self.max_proposals - search.proposals)
            config = self.parallel.model_copy(update={"width": search.round_width})
            result = await run_round(
                functools.partial(self._candidate, search, session, current, task=task, ctx=ctx),
                config,
                self.budget,
                current.node_id,
            )
            steps = {i: c.step_id for i, c in search.round.items()}
            # Candidates cancelled by the winner of the round stay proposed, unchecked.
            unchecked = [c.step_id for c in search.round.values() if c.result is None]
            search.round, search.current = {}, None
            for step_id in unchecked:
                search.shown[step_id] = (search.shown[step_id][0], "not checked")
            if unchecked:
                self._show(search, task, current.node_id)
            if result.winner is not None:
                del self._searches[task.task_id]
                self._finish(search, "proof_accepted", 0)
                step_id = steps[result.winner.index]
                ctx.hand_back(
                    self._verification(task, step_id, result.winner.proof, current, search)
                )
                return self._message(
                    task, AgentResultStatus.PARTIAL_SUCCESS, 0, "record verification"
                )
            session.frontier.append(current)
            if result.launched == 0:
                stop_reason = "budget_exhausted"
                break
            search.feedback = "\n\n".join(r.feedback or "" for r in result.beam) or None
        del self._searches[task.task_id]
        self._finish(search, stop_reason, 1)
        return self._message(task, AgentResultStatus.FAILURE, 1, "repair or change strategy")

    async def _candidate(
        self,
        search: _Search,
        session: SearchSession,
        current: OpenGoal,
        index: int,
        task: AgentTask,
        ctx: AgentContext,
    ) -> CandidateResult:
        """Propose and check candidate ``index``; reuse what an interrupted round did."""
        candidate = search.round.get(index)
        if candidate is not None and candidate.result is not None:
            return candidate.result.model_copy(update={"charged": True})
        if candidate is None:
            await ctx.checkpoint()
            raw, proof, lemmas, sources = await self._ask(search, current.goal, task, ctx)
            # No await between writing the step and reading its id: candidates run
            # concurrently, but each writes its proposal in one piece.
            search.raw, search.sources = raw, sources
            session.apply(
                current,
                [Outcome(action_kind=ActionKind.TACTIC, action=proof or "<empty>")],
                charge=False,
            )
            assert search.last_step is not None
            candidate = search.round[index] = _Candidate(search.last_step, proof)
            search.lemma_names.extend(self._discover(lemmas, task, ctx))
            search.proposals += 1
            search.shown[candidate.step_id] = (search.proposals, "in check")
            self._show(search, task, current.node_id)
        await ctx.checkpoint()
        with (
            bound_span_attributes(
                proof_node_id=str(current.node_id), attempt_id=str(self.target.attempt_id)
            ),
            ctx.tool(Tool.LEAN_VERIFY),
        ):
            response = await self._verifier.verify(
                VerifyRequest(
                    statement_id=self.target.statement_id,
                    statement_hash=self.target.statement_hash,
                    lean_code=self.target.lean_statement,
                    proof_code=candidate.proof,
                ),
                self._ctx(ctx, task),
            )
        record_check_usage(ctx, response)
        ok = accepted(response)
        feedback = None
        if not ok:
            feedback = self._feedback(response.messages, candidate.proof)
            self.last_rejection = (candidate.proof, feedback)
            unchanged = session.open_state(current, *search.parked)
            ctx.emit(
                "proof.step.rejected",
                ProofStepRejected(
                    step_id=candidate.step_id,
                    failure_code=classify(feedback).failure_class.failure_code,
                    message=feedback,
                    state_after_fingerprint=unchanged.fingerprint,
                    state_after=unchanged,
                ),
                proof_node_id=search.step_nodes[candidate.step_id],
            )
        self._show(
            search, task, current.node_id, candidate.step_id, "accepted" if ok else "rejected"
        )
        candidate.result = CandidateResult(
            index=index,
            proof=candidate.proof,
            accepted=ok,
            feedback=feedback,
            score=float(len(response.messages)),
        )
        return candidate.result

    def _show(
        self,
        search: _Search,
        task: AgentTask,
        goal_node_id: UUID,
        step_id: UUID | None = None,
        state: ProposalState | None = None,
    ) -> None:
        """Publish the diagram, after setting ``state`` on ``step_id`` if given."""
        if step_id is not None and state is not None:
            search.shown[step_id] = (search.shown[step_id][0], state)
        search.ctx.emit(
            EVENT_TYPE,
            derivation_diagram(
                f"{self.target.attempt_id}:{task.task_id}",
                goal_node_id,
                tuple(search.shown.values()),
                search.lemma_names,
            ),
            proof_node_id=goal_node_id,
        )

    def _discover(
        self, lemmas: tuple[LemmaCandidate, ...], task: AgentTask, ctx: AgentContext
    ) -> list[str]:
        """Open a node for every new lemma and hand it to the Verification Agent.

        Returns the names of the new lemmas.
        """
        names: list[str] = []
        if self._lemmas is None:
            return names
        try:
            context, _ = split_context(self.target.lean_statement)
        except ValueError:
            context = ""
        for lemma in lemmas:
            if lemma.lean_statement in self._lemma_nodes:
                continue
            # The model states a lemma in the context of the target it was shown (F-04.20).
            statement = join_source(context, lemma.lean_statement)
            target = self._lemmas.confirm(statement, self._imports, self._clock())
            node = uuid4()
            self._lemma_nodes[lemma.lean_statement] = node
            names.append(lemma.name)
            ctx.emit(
                "proof.goal.created",
                ProofGoalCreated(proof_node_id=node, goal=statement),
                proof_node_id=node,
            )
            ctx.emit(
                "lemma.discovered",
                LemmaDiscovered(lemma_id=node, name=lemma.name),
                proof_node_id=node,
            )
            ctx.hand_back(
                AgentTask(
                    task_id=f"{task.task_id}-lemma-{node}",
                    agent_id=VERIFICATION_AGENT,
                    workflow_step=WorkflowStep.RECORD_PROGRESS,
                    input={
                        "statement_id": str(target.id),
                        "statement_hash": target.statement_hash,
                        "lean_statement": target.lean_code,
                        "attempt_id": str(self.target.attempt_id),
                        "step_id": str(node),
                        "proof_node_id": str(node),
                        "proof_code": lemma.proof,
                        "kind": "LEMMA",
                    },
                )
            )
        return names

    def _finish(self, search: _Search, reason: str, remaining: int) -> None:
        if search.records_attempt:
            assert self._attempts is not None
            self._attempts.finish(search.ctx, self.target.attempt_id, reason, remaining)

    def _start(self, data: SearchInput, search: _Search, seed: int) -> SearchSession:
        # The checker only checks the target, so no root may carry another statement (F-08.19).
        goal = self.target.lean_statement
        if data.branch_id is not None:
            origin = data.proof_node_id or data.parent_branch_id
            if origin is not None:
                # A branch of a branch keeps the goal its parent was asked to work on.
                search.focus = self._focus.get(origin, self._goals.get(origin))
            if search.focus is not None:
                self._focus[data.branch_id] = search.focus
            search.ctx.emit(
                "proof.branch.created",
                ProofBranchCreated(
                    branch_id=data.branch_id, parent_branch_id=data.parent_branch_id
                ),
            )
        return SearchSession.start(
            goal,
            seed=seed,
            limits=self.budget.limits,
            expander=_no_expander,
            emit=lambda type_, payload: self._write(search, type_, payload),
            budget=self.budget,
            root_id=data.branch_id,
            estimator=self._estimator,
        )

    def _continue(self, fork: ForkState, search: _Search, seed: int) -> SearchSession:
        """Write the source's graph up to the fork point and continue its search (F-19.11).

        The copied events keep the source's node IDs; the budget controller is charged with the
        source's iterations and the proposals count on from the source's.
        """
        for event in fork.events:
            if isinstance(event.payload, ProofGoalCreated):
                self._goals[event.payload.proof_node_id] = event.payload.goal
            search.ctx.emit(event.type, event.payload, proof_node_id=event.proof_node_id)
        if fork.root_id is None:
            return self._start(SearchInput(), search, seed)
        for goal, iterations in fork.charged.items():
            self.budget.charge(goal, Usage(iterations=iterations))
        search.proposals = fork.proposals
        # A subgoal has no statement to check: a proof of the target would be recorded at it
        # as its proof (F-08.19). A split root states the target, so it takes the proposals.
        target = self.target.lean_statement
        frontier = [g for g in fork.frontier if g.goal == target]
        search.parked = tuple(g for g in fork.frontier if g.goal != target)
        root = fork.root_id
        if (
            all(g.node_id != root for g in frontier)
            and self._goals.get(root) == target
            and root not in fork.tree.failed
        ):
            frontier.append(OpenGoal(node_id=root, goal=target))
        return SearchSession(
            root_id=fork.root_id,
            frontier=frontier,
            rng=random.Random(seed),
            steps=fork.steps,
            budget=self.budget,
            expander=_no_expander,
            emit=lambda type_, payload: self._write(search, type_, payload),
            strategy=Strategy.RANDOM,
            next_order=fork.next_order,
            heuristic=goal_size,
            tree=fork.tree,
            estimator=self._estimator,
        )

    def _write(self, search: _Search, type_: str, payload: Payload) -> None:
        """Put the session's events on their nodes and add the proposal of each step."""
        ctx = search.ctx
        if isinstance(payload, ProofGoalCreated):
            self._goals[payload.proof_node_id] = payload.goal
            ctx.emit(type_, payload, proof_node_id=payload.proof_node_id)
        elif isinstance(payload, ProofExpansionCreated):
            node = payload.goal_node_id
            ctx.emit(type_, payload, proof_node_id=node)
            if payload.step_id is not None:
                search.step_nodes[payload.step_id] = node
                search.last_step = payload.step_id
                # The session writes a step only while it expands the goal taken from the
                # frontier, which is not in the frontier any more but still open.
                assert search.session is not None
                assert search.current is not None and search.current.node_id == node
                before = search.session.open_state(search.current, *search.parked)
                ctx.emit(
                    "proof.step.proposed",
                    ProofStepProposed(
                        step_id=payload.step_id,
                        attempt_id=self.target.attempt_id,
                        tactic=payload.action,
                        state_before_fingerprint=before.fingerprint,
                        raw_response=search.raw or "",
                        sources=search.sources,
                        library_references=(),
                        state_before=before,
                    ),
                    proof_node_id=node,
                )
        elif isinstance(payload, ProofNodeAssessed):
            ctx.emit(type_, payload, proof_node_id=payload.proof_node_id)
        else:
            raise ValueError(f"{type_} is not written by the search agent")

    async def _ask(
        self, search: _Search, goal: str, task: AgentTask, ctx: AgentContext
    ) -> tuple[str, str, tuple[LemmaCandidate, ...], tuple[SourceRef, ...]]:
        """Model reply, proposal with reused lemmas inlined, new lemmas and cited sources."""
        reusable = self._reused()
        goal = search.focus or goal
        with ctx.tool(Tool.MODEL_COMPLETE):
            call = await self._model.complete(
                ModelRequest(
                    prompt=self._prompt(goal, search.feedback)
                    + prompt_hint(reusable)
                    + self._premise_hint(goal)
                    + ("" if search.hint is None else f"\n{search.hint}"),
                    config=self._config,
                ),
                self._ctx(ctx, task),
            )
            tokens = (
                None
                if call.input_tokens is None and call.output_tokens is None
                else (call.input_tokens or 0) + (call.output_tokens or 0)
            )
            ctx.record_model_call(tokens)
            if search.records_attempt:
                assert self._attempts is not None
                self._attempts.model_call(self.target.attempt_id, call)
            ctx.record_usage(
                Tool.MODEL_COMPLETE.value,
                model=call.model_version,
                input_tokens=call.input_tokens,
                output_tokens=call.output_tokens,
                cost=call.cost,
                gpu_seconds=call.gpu_seconds,
            )
        lemmas: tuple[LemmaCandidate, ...] = ()
        rest = call.text
        if self._lemmas is not None:
            lemmas, rest = split_lemmas(call.text)
        proof, sources = with_lemmas(extract_proof(rest), reusable)
        return call.text, proof, lemmas, sources

    def _premise_hint(self, goal: str) -> str:
        if self._premises is None:
            return ""
        return premise_hint(self._premises.search(goal, PREMISE_COUNT))

    def _feedback(self, messages: Sequence[str], proof: str) -> str:
        """Checker messages of a failed ``proof``, plus the names no Mathlib theorem carries."""
        feedback = "\n".join(messages) or "the checker rejected the proof"
        if self._premises is not None:
            unknown = unknown_names(proof, self._premises)
            if unknown:
                feedback += "\nNot a Mathlib theorem of the pinned version: " + ", ".join(unknown)
        return feedback

    def _reused(self) -> tuple[ReusableLemma, ...]:
        if self._reusable is None:
            self._reusable = (
                () if self._knowledge is None else self._knowledge.find(self.target.lean_statement)
            )
        return self._reusable

    def _prompt(self, goal: str, feedback: str | None) -> str:
        statement = self.target.lean_statement
        prompt = f"Prove this Lean 4 theorem:\n\n{statement}\n"
        if goal != statement:
            prompt += f"\nCurrent goal:\n{goal}\n"
        if feedback:
            prompt += (
                "\nYour previous proof failed with this checker output:\n"
                f"{as_data(feedback, ExternalKind.TOOL_OUTPUT, source='lean')}\n\n"
                "Give a corrected proof."
            )
        if self._lemmas is not None:
            prompt += LEMMA_HINT
        return prompt

    def _verification(
        self, task: AgentTask, step_id: UUID, proof: str, current: OpenGoal, search: _Search
    ) -> AgentTask:
        """The task that has the accepted proof checked and recorded.

        It carries the open goals before the step, which stay open if the check rejects the
        proof, and after it, without the goal the proof closes (F-17.12).
        """
        session = search.session
        assert session is not None
        return AgentTask(
            task_id=f"{task.task_id}-verify-{step_id}",
            agent_id=VERIFICATION_AGENT,
            workflow_step=WorkflowStep.RECORD_PROGRESS,
            input={
                "statement_id": str(self.target.statement_id),
                "statement_hash": self.target.statement_hash,
                "lean_statement": self.target.lean_statement,
                "attempt_id": str(self.target.attempt_id),
                "step_id": str(step_id),
                "proof_code": proof,
                "proof_node_id": str(current.node_id),
                "state_before": session.open_state(current, *search.parked).model_dump(mode="json"),
                "state_after": session.open_state(*search.parked).model_dump(mode="json"),
            },
        )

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
            method="proof-search",
            verification={"proof": PartVerification.UNRESOLVED},
            evidence_ids=(),
            generated_lemmas=(),
            remaining_goals=remaining,
            recommended_next_action=next_action,
        )


def _no_expander(goal: str, rng: object) -> list[Outcome]:
    raise AssertionError("the search agent expands goals itself through take and apply")


__all__ = ["SearchAgent", "SearchInput", "SearchTarget"]
