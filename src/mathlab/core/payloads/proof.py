"""Payloads of the proof search: strategy, attempts, plan, graph, steps and lemmas."""

from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mathlab.core.attempt_protocol import AttemptBudget, AttemptSetup
from mathlab.core.contracts import FailureCode
from mathlab.core.payloads.base import Payload
from mathlab.core.primitives import ArtifactRef, JsonObject
from mathlab.core.provenance import LibraryReference, SourceRef
from mathlab.core.run import OperatingMode
from mathlab.core.state_snapshot import StateSnapshot
from mathlab.core.status import VerificationStatus


class StrategyAlternative(Payload):
    """A method the policy considered but did not choose, with the reason (F-06.06)."""

    method: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class StrategySelected(Payload):
    """A proof method was chosen.

    F-06.06 adds the method version, the problem, the reason and the alternatives considered,
    plus the policy that decided. They are optional so earlier payloads stay valid; a policy
    always fills them, and a payload naming a policy must give a reason.
    """

    method: str = Field(min_length=1)
    attempt_id: UUID | None = None
    method_version: str | None = Field(default=None, min_length=1)
    problem_id: UUID | None = None
    reason: str | None = Field(default=None, min_length=1)
    alternatives: tuple[StrategyAlternative, ...] = ()
    policy: str | None = Field(default=None, min_length=1)
    policy_version: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _policy_gives_reason(self) -> "StrategySelected":
        if self.policy is not None and self.reason is None:
            raise ValueError("a selection by a policy needs a reason")
        return self


class ProofAttemptStarted(Payload):
    """An agent began a proof attempt (ARCH §9.1); ``setup`` holds the ARCH §9.2 fields.

    ``parent_attempt_id`` is a required key; ``None`` marks a root attempt (F-09.02).
    """

    attempt_id: UUID
    problem_id: UUID
    formal_statement_id: UUID
    parent_attempt_id: UUID | None
    agent_id: str = Field(min_length=1)
    agent_version: str = Field(min_length=1)
    strategy_id: str = Field(min_length=1)
    strategy_parameters: JsonObject
    setup: AttemptSetup


class ProofAttemptFinished(Payload):
    """An attempt ended; search, resources, stop reason and estimates (ARCH §9.1, §9.2).

    Carries no verification claim: verification comes only from step and proof events that point
    at checker results. ``evaluation`` scores are estimates, not evidence. ``None`` tokens or
    memory mean "not measured" (ADR-0003), never 0.
    """

    attempt_id: UUID
    state_before_id: UUID | None = None
    state_after_id: UUID | None = None
    generated_lemma_ids: tuple[UUID, ...] = ()
    unresolved_goals: int = Field(default=0, ge=0)
    duration_ms: int = Field(ge=0)
    model_calls: int = Field(ge=0)
    input_tokens: int | None = Field(ge=0)
    output_tokens: int | None = Field(ge=0)
    peak_memory_bytes: int | None = Field(ge=0)
    retries: int = Field(ge=0)
    stop_reason: str = Field(min_length=1)
    remaining_budget: AttemptBudget
    recommended_next_experiment: str | None
    verified_progress: float | None = Field(default=None, ge=0, le=1)
    """Not written: the verdict is recorded after the attempt ends. The run metrics carry the
    verified progress of the run (F-09.07)."""
    novelty: float | None = Field(default=None, ge=0, le=1)
    estimated_solvability: float | None = Field(default=None, ge=0, le=1)
    next_actions: tuple[str, ...] = ()


class ReplayDataMarked(Payload):
    """A finished attempt was marked for later training runs (ARCH §7.4 step 5; F-12.08).

    Marking stores no data and trains nothing; it records which attempt a later, separate
    training run may read, with the versions and context of the attempt. ``verification_status``
    is copied from the checker's verdict, so an unverified attempt stays marked as unverified.
    ``sft_eligible`` is ``True`` only for ``VERIFIED``: unverified attempts are kept for
    preference or negative examples but never become supervised training targets.
    """

    attempt_id: UUID
    marker: str = Field(min_length=1)
    """Name and version of the marking rule, e.g. ``replay-marker/1``."""
    agent_id: str = Field(min_length=1)
    agent_version: str | None = None
    model_name: str = Field(min_length=1)
    model_version: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)
    strategy_id: str | None = None
    problem_id: UUID
    problem_class: str | None = None
    """Domain of the latest ``problem.classified``; ``None`` if the problem is unclassified."""
    formal_statement_id: UUID
    verification_status: VerificationStatus
    verification_result_id: UUID | None = None
    sft_eligible: bool

    @model_validator(mode="after")
    def _only_verified_for_sft(self) -> "ReplayDataMarked":
        if self.sft_eligible and self.verification_status is not VerificationStatus.VERIFIED:
            raise ValueError("only verified attempts are eligible for supervised training")
        return self


class ProofBranchCreated(Payload):
    """The search branched."""

    branch_id: UUID
    parent_branch_id: UUID | None = None


class ProofNodeAssessed(Payload):
    """Someone estimated how solvable a proof node is (UI §4.2; F-16.10).

    ``estimated_solvability`` is an estimate in ``0..1``, never evidence: it changes no status
    and no epistemic level. ``estimator`` names who estimated (a model profile, a heuristic or
    an agent), ``basis`` whether a model or a fixed heuristic produced the value. A later
    assessment of the same node replaces the earlier one in the view; both stay in the log.
    """

    proof_node_id: UUID
    estimated_solvability: float = Field(ge=0, le=1)
    estimator: str = Field(min_length=1)
    basis: Literal["MODEL_ESTIMATE", "HEURISTIC"]


class ProofGoalCreated(Payload):
    """A new (sub)goal appeared in the proof graph.

    ``latex`` is an optional rendering of ``goal`` for people (ADR-0008). It belongs to this node
    and this event, changes no hash and no epistemic level, and is ``None`` when nobody wrote one.
    """

    proof_node_id: UUID
    goal: str = Field(min_length=1)
    parent_node_id: UUID | None = None
    latex: str | None = Field(default=None, min_length=1)


class ProofGoalAbandoned(Payload):
    """An open goal is no longer pursued (backtracking, F-08.06).

    ``failed_node_id`` is the expansion whose failure made the goal pointless: one of its
    sibling subgoals failed, so the AND node can no longer be proven. The goal stays in the
    graph as ``ABANDONED``; an abandoned goal is never ``VERIFIED`` by this event.
    """

    proof_node_id: UUID
    failed_node_id: UUID
    reason: str = Field(min_length=1)


class CritiqueFinding(BaseModel):
    """One problem a critic found in a proof (F-07.10)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["CIRCULAR_REASONING", "MISSING_ASSUMPTION", "GAP", "PROBLEMATIC_STEP"]
    message: str = Field(min_length=1)
    source: Literal["rule", "model"]
    """``rule`` for a deterministic check, ``model`` for an LLM finding."""


class ProofCritiqueReported(Payload):
    """An independent critic reviewed a proof (ARCH §6.2, §6.4; F-07.10).

    A critique is a warning, not a verdict: it changes no verification status and no epistemic
    level. ``findings`` is empty when the critic found nothing.
    """

    statement_id: UUID
    step_id: UUID | None = None
    findings: tuple[CritiqueFinding, ...]
    model_version: str | None = None


class ExplanationCreated(Payload):
    """A natural language explanation of a checked proof (ARCH §14.3 steps 3, 4; F-13.02).

    ``artifact`` holds the text. It is not checked and proves nothing, so the event changes no
    verification status and no epistemic level. New content of one proof and depth is a new
    ``version``; earlier versions stay.
    """

    explanation_id: UUID
    verification_result_id: UUID
    depth: Literal["BEGINNER", "EXPERT"]
    version: int = Field(ge=1)
    previous_explanation_id: UUID | None = None
    artifact: ArtifactRef
    model_version: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)


class PlanHypothesis(BaseModel):
    """One hypothesis of a research plan, at the level ``CONJECTURED`` (F-07.12)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    hypothesis_id: UUID
    """The statement id the hypothesis gets when it is researched (``hypothesis.created``)."""
    statement: str = Field(min_length=1)
    source: Literal["target", "rule", "model"]
    """``target`` for the statement the plan is about, ``rule`` for a neighbour of it by rule."""


class PlanQuestion(BaseModel):
    """One sub-question of a research plan with its share of the budget (F-07.12)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    question: str = Field(min_length=1)
    hypothesis_id: UUID
    """The plan hypothesis the question is about."""
    step: Literal["FORMULATE", "TEST_NUMERICALLY", "SEARCH_COUNTEREXAMPLES", "ATTEMPT_PROOF"] | None
    """The step of the mode's workflow (F-25.07) that answers it; ``None`` for a model question."""
    model_calls: int = Field(ge=0)
    runtime_seconds: int = Field(ge=0)
    source: Literal["rule", "model"]


class PlanRisk(BaseModel):
    """One risk of a research plan (F-07.12)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    description: str = Field(min_length=1)
    severity: Literal["LOW", "MEDIUM", "HIGH"]
    mitigation: str | None = None
    source: Literal["rule", "model"]


class PlanBudget(BaseModel):
    """The budget a research plan stays within (F-07.12)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    model_calls: int = Field(ge=0)
    runtime_seconds: int = Field(ge=1)
    max_tokens: int | None = Field(default=None, ge=0)
    """``None`` when no token limit applies."""


class ResearchPlanCreated(Payload):
    """The Research Agent defined a research plan (ARCH §6.2; F-07.12).

    A plan has at least one hypothesis, one sub-question and one risk, and a budget. Every
    sub-question is about a hypothesis of the plan, and the sub-questions' shares of model calls
    and runtime add up to at most the budget, so a plan that does not fit is not stored. A plan
    is a proposal: it changes no epistemic level and no verification status.
    """

    plan_id: UUID
    statement_id: UUID
    """The statement the plan investigates."""
    mode: OperatingMode
    goal: str = Field(min_length=1)
    hypotheses: tuple[PlanHypothesis, ...] = Field(min_length=1)
    questions: tuple[PlanQuestion, ...] = Field(min_length=1)
    risks: tuple[PlanRisk, ...] = Field(min_length=1)
    budget: PlanBudget
    model_version: str | None = None
    """The model that added items; ``None`` for a plan from rules alone."""

    @model_validator(mode="after")
    def _consistent(self) -> "ResearchPlanCreated":
        ids = [h.hypothesis_id for h in self.hypotheses]
        if len(set(ids)) != len(ids):
            raise ValueError("hypothesis ids must be unique")
        if any(q.hypothesis_id not in ids for q in self.questions):
            raise ValueError("every question must be about a hypothesis of the plan")
        if sum(q.model_calls for q in self.questions) > self.budget.model_calls:
            raise ValueError("the questions use more model calls than the budget allows")
        if sum(q.runtime_seconds for q in self.questions) > self.budget.runtime_seconds:
            raise ValueError("the questions use more runtime than the budget allows")
        return self


class ProofExpansionCreated(Payload):
    """An action was applied to a goal; its subgoals must all be proven (AND node, F-08.02).

    The subgoals are ``proof.goal.created`` events whose ``parent_node_id`` is ``expansion_id``.
    ``step_id`` names the checked step of the action, if any; an expansion without subgoals is
    closed only by ``proof.step.verified`` for that step. Proven subgoals close the expansion only
    if ``proof.expansion.checked`` names them as the checker's result (F-08.22).
    """

    expansion_id: UUID
    goal_node_id: UUID
    action_kind: str = Field(min_length=1)
    action: str = Field(min_length=1)
    step_id: UUID | None = None


class ProofExpansionChecked(Payload):
    """The checker applied the action of an expansion and returned these subgoals (F-08.22).

    It proves that the goal follows from the subgoals, not that the subgoals hold.
    ``subgoal_node_ids`` are the nodes of exactly the goals in ``verification_result_id``.
    """

    expansion_id: UUID
    subgoal_node_ids: tuple[UUID, ...] = Field(min_length=1)
    verification_result_id: UUID


class ProofRelationAdded(Payload):
    """A cross edge of the proof hypergraph (UI §4.1; F-08.02).

    ``DEPENDS_ON`` and ``REUSES`` point from node ``source_id`` to node ``target_node_id``.
    ``REFUTES`` points from the counterexample ``source_id`` to the goal it refutes.
    """

    relation: Literal["DEPENDS_ON", "REUSES", "REFUTES"]
    source_id: UUID
    target_node_id: UUID


def _same_state(fingerprint: str | None, state: StateSnapshot | None, field: str) -> None:
    """A fingerprint next to a state text must be the fingerprint of that text (F-17.12)."""
    if state is not None and fingerprint != state.fingerprint:
        raise ValueError(f"{field} is not the fingerprint of the recorded open goals")


class ProofStepProposed(Payload):
    """A tactic or tool call was proposed. Not yet checked.

    Records the state fingerprint before the step, the raw model response and the provenance of
    every theorem and datum the step relies on (ARCH §9.2); empty tuples mean "none used".

    ``state_before`` holds the texts of the open goals before the step (F-17.12), so the state
    diff can show the goals the step leaves alone. If set, ``state_before_fingerprint`` is the
    fingerprint of exactly these goals; the field is optional for older payloads.
    """

    step_id: UUID
    attempt_id: UUID
    tactic: str = Field(min_length=1)
    state_before_fingerprint: str = Field(min_length=1)
    raw_response: str
    sources: tuple[SourceRef, ...]
    library_references: tuple[LibraryReference, ...]
    state_before: StateSnapshot | None = None

    @model_validator(mode="after")
    def _fingerprint_matches_state(self) -> Self:
        _same_state(self.state_before_fingerprint, self.state_before, "state_before_fingerprint")
        return self


class ProofStepAccepted(Payload):
    """Search accepted a proposed step into the attempt; no formal check implied (ARCH §9.4)."""

    step_id: UUID


class ProofStepVerified(Payload):
    """The trusted checker confirmed a step; needs a verification result (UI §8.1).

    ``state_after`` holds the texts of the open goals after the step (F-17.12). If set,
    ``state_after_fingerprint`` is the fingerprint of exactly these goals.
    """

    step_id: UUID
    verification_result_id: UUID
    state_after_fingerprint: str | None = Field(min_length=1)
    artifact: ArtifactRef | None = Field(default=None, min_length=1)
    """Archive manifest of the verification result (F-04.08); optional for older payloads."""
    state_after: StateSnapshot | None = None

    @model_validator(mode="after")
    def _fingerprint_matches_state(self) -> Self:
        _same_state(self.state_after_fingerprint, self.state_after, "state_after_fingerprint")
        return self


class ProofStepRejected(Payload):
    """A step was rejected; ``failure_code`` follows ARCH §9.3, ``None`` if unclassified.

    The key is mandatory: :func:`mathlab.failures.classify` decides, and ``None`` records an
    ``UNCLASSIFIED`` result explicitly instead of omitting the classification.

    ``state_after`` holds the texts of the open goals after the step (F-17.12). A rejected step
    changes nothing, so these are the goals before it. If set, ``state_after_fingerprint`` is the
    fingerprint of exactly these goals.
    """

    step_id: UUID
    failure_code: FailureCode | None
    message: str = Field(min_length=1)
    state_after_fingerprint: str | None = Field(min_length=1)
    state_after: StateSnapshot | None = None

    @model_validator(mode="after")
    def _fingerprint_matches_state(self) -> Self:
        _same_state(self.state_after_fingerprint, self.state_after, "state_after_fingerprint")
        return self


class ProofTacticChecked(Payload):
    """Lean feedback on one tactic of a checked step, replayed afterwards (F-12.06).

    Bound to the step by ``step_id``; the envelope names the verdict event as parent. It is a
    learning signal and no verification. ``goals_after`` is ``None`` exactly if the tactic
    failed, and then ``message`` says why.
    """

    step_id: UUID
    attempt_id: UUID
    index: int = Field(ge=0)
    """Position among the outermost tactics of the script."""
    tactic: str = Field(min_length=1)
    goals_before: tuple[str, ...]
    goals_after: tuple[str, ...] | None
    failure_code: FailureCode | None = None
    message: str | None = Field(default=None, min_length=1)
    checker: str = Field(min_length=1)
    checker_version: str = Field(min_length=1)

    @model_validator(mode="after")
    def _failure_has_a_message(self) -> Self:
        failed = self.goals_after is None
        if failed != (self.message is not None) or (not failed and self.failure_code):
            raise ValueError("a failed tactic has a message, a successful one neither")
        return self


class LemmaDiscovered(Payload):
    """A candidate lemma was found."""

    lemma_id: UUID
    name: str = Field(min_length=1)


class LemmaVerified(Payload):
    """The checker confirmed a lemma."""

    lemma_id: UUID
    verification_result_id: UUID
    artifact: ArtifactRef | None = Field(default=None, min_length=1)
    """Archive manifest of the verification result (F-04.08); optional for older payloads."""


class ProofCompleted(Payload):
    """A complete proof was checked."""

    attempt_id: UUID
    verification_result_id: UUID


class ProofVerificationRevoked(Payload):
    """A later recheck rejected a result that was recorded as verified (F-04.26).

    The verdict events stay as they are; this event withdraws what they claim. ``artifact`` is the
    archive of the withdrawn result, ``recheck`` the report of the check that rejected it.
    """

    verification_result_id: UUID
    artifact: ArtifactRef = Field(min_length=1)
    recheck: ArtifactRef = Field(min_length=1)
    reason: str = Field(min_length=1)


class ProofVerificationFailed(Payload):
    """Checking a proof failed."""

    attempt_id: UUID
    failure_code: FailureCode
    message: str = ""
