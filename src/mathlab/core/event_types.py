"""Event type catalogue with one payload schema per type (ARCH §9.4, UI §8.1; F-02.02).

The catalogue is the union of the event types named in both sources plus
``proof.attempt.finished``, which F-09.01 adds so an ARCH §9.1 attempt can be rebuilt from
events, ``agent.result.reported``, which F-07.02 adds so every ARCH §6.3 agent message is
logged, ``agent.status.changed`` and ``run.resumed``, which F-07.03 adds for the orchestrator's
state changes, ``command.accepted`` and ``command.rejected``, which F-14.04 adds as audit events
of the Control API, ``counterexample.checked``, which F-05.07 adds for the exact re-check
of ARCH §7.5, and ``agent.tool.called`` and ``agent.tool.finished``, which F-18.02 adds for the
last tool call and the open tool results of the agent card (UI §5.2), and
``reference_solution.denied`` and ``resource.used``, which F-11.02 adds so the limits of the
operating modes (ARCH §3.3) are visible in the run, and ``usage.recorded``, which F-23.05 adds
for the resources and costs of every call (ARCH §9.2, UI §12.1), and ``quota.exceeded``,
which F-24.06 adds for early stopping at a quota (ARCH §21), and ``problem.canonicalized``,
which F-03.10 adds so every version of the canonical form (F-03.02) is stored, and
``statement.fidelity.reviewed``, which F-03.12 adds so every fidelity approval and rejection
(F-03.05) is on record, and ``problem.classified``, which F-03.06 adds so the Problem
Classifier's result is stored for the Strategy Engine, and ``problem.variant.created``, which
F-03.08 adds so variants are stored with origin and kind of change, and
``source.imported``, which F-03.09 adds so an imported paper, dataset or simulation model is on
record with its archived bytes, and
``symbolic.reconstruction.completed``, which F-05.11 adds so the outcome of a Lean
reconstruction (F-04.10) of a symbolic result is on record. Neither source
defines payloads, so the schemas below are minimal: they carry the IDs
that link an event to entities of the domain model plus the few values the UI needs.
Large content stays in entities or artifacts.

``proof.step.verified``, ``lemma.verified`` and ``proof.completed`` require a
``verification_result_id``: an event can only claim verification by pointing at a checker result
(WORKFLOW invariant "no VERIFIED without proof evidence"). Budgets follow ADR-0003 (calls, tokens,
runtime; no currency).

``proof.step.accepted`` (ARCH §9.4) and ``proof.step.verified`` (UI §8.1) differ: *accepted* means
the search kept the step in its attempt, which is an agent decision and says nothing about
correctness; *verified* means the checker confirmed it. A step can be accepted and later
rejected by the checker.

Run ``uv run python -m mathlab.core.event_types`` to regenerate ``docs/reference/event-types.md``.
"""

import json
import math
import sys
from pathlib import Path
from typing import Literal, Protocol, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from mathlab.core.agent_messages import AgentResultMessage
from mathlab.core.attempt_protocol import AttemptBudget, AttemptSetup
from mathlab.core.contracts import FailureCode
from mathlab.core.entities import VariantKind
from mathlab.core.epistemic import ALLOWED_TRANSITIONS
from mathlab.core.event_versions import current_version, upcast
from mathlab.core.fidelity import CHECKLIST, FidelityItem
from mathlab.core.levels import EpistemicLevel
from mathlab.core.primitives import ArtifactRef, JsonObject
from mathlab.core.profile import ProfileRef
from mathlab.core.provenance import LibraryReference, SourceKind, SourceRef
from mathlab.core.run import (
    AgentQuota,
    BranchPriority,
    OperatingMode,
    RunStatus,
    StopReason,
    WorkflowStep,
)
from mathlab.core.state_snapshot import StateSnapshot
from mathlab.core.status import AgentStatus, VerificationStatus


class Payload(BaseModel):
    """Base of all payloads: immutable, strict, no unknown fields."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class ProblemCreated(Payload):
    """A problem was registered.

    F-03.01 adds the input format and the artifact holding the unchanged original input, both
    optional so earlier payloads stay valid. F-14.27 adds the informal text given next to a Lean
    statement, which the fidelity review compares it with. F-03.09 adds ``source``, where the
    problem comes from; for a paper section it is a ``SourceReference`` to a ``source.imported``
    event.
    """

    problem_id: UUID
    title: str = Field(min_length=1)
    input_format: Literal["TEXT", "LATEX", "LEAN"] | None = None
    original: ArtifactRef | None = Field(default=None, min_length=1)
    informal_statement: str | None = Field(default=None, min_length=1)
    source: str | None = Field(default=None, min_length=1)


class SourceImported(Payload):
    """An external document was archived unchanged (F-03.09).

    A paper, a dataset or a simulation model comes from outside and is untrusted (F-24.05): the
    event records the archived bytes and where they came from, and nothing in it is a claim.
    ``document`` is the artifact holding the bytes exactly as given. ``origin`` names where they
    came from (a DOI, an arXiv id, a URL). A problem taken from a paper section points at this
    event by ``source_id`` in the ``source`` of its ``problem.created`` event.
    """

    source_id: UUID
    kind: Literal["PAPER", "DATASET", "SIMULATION_MODEL"]
    title: str = Field(min_length=1)
    document: ArtifactRef = Field(min_length=1)
    media_type: str = Field(min_length=1)
    origin: str | None = Field(default=None, min_length=1)


class ProblemFormalized(Payload):
    """A formal statement was produced for a problem."""

    problem_id: UUID
    formal_statement_id: UUID
    statement_hash: str = Field(min_length=1)


class ProblemCanonicalized(Payload):
    """A new version of the canonical form of a problem was created (F-03.10).

    ``form`` is the complete ``mathlab.canonical.CanonicalForm`` as JSON, so a projection can
    restore every version. The core does not import the problem engine, so the form stays a
    JSON object here; ``CanonicalFormProjection`` validates it and checks it against the fields
    copied alongside for lookup.
    """

    problem_id: UUID
    canonical_form_id: UUID
    version: int = Field(ge=1)
    content_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    supersedes_id: UUID | None = None
    form: JsonObject


class AmbiguityReadingRecord(BaseModel):
    """One reading of an ambiguity in an event; mirrors ``mathlab.problems.ambiguity.Reading``."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    label: str = Field(min_length=1)
    interpretation: str = Field(min_length=1)


class ProblemAmbiguityRecorded(Payload):
    """An ambiguity in a problem statement was found, with its readings (F-03.13).

    Mirrors ``mathlab.problems.ambiguity.Ambiguity``. A relevant ambiguity stays an open question
    until ``problem.ambiguity.resolved`` picks one of its readings.
    """

    ambiguity_id: UUID
    problem_id: UUID
    canonical_form_id: UUID | None = None
    excerpt: str = Field(min_length=1)
    readings: tuple[AmbiguityReadingRecord, ...] = Field(min_length=2)
    relevant: bool
    rationale: str = Field(min_length=1)


class ProblemAmbiguityResolved(Payload):
    """A person chose one reading of a recorded ambiguity (F-03.13).

    Mirrors ``mathlab.problems.ambiguity.AmbiguityResolution``. A changed decision is a new event;
    the latest one counts.
    """

    resolution_id: UUID
    ambiguity_id: UUID
    problem_id: UUID
    chosen: str = Field(min_length=1)
    """Label of the chosen reading."""
    reviewer: str = Field(min_length=1)
    """Pseudonymous reviewer ID, never a name or e-mail address."""
    notes: str | None = None


class StatementFidelityReviewed(Payload):
    """A person approved or rejected a formal statement against the original (F-03.12).

    Mirrors ``mathlab.core.fidelity.FidelityReview``; ``approved`` must agree with the
    checklist, so an event cannot claim an approval the checklist does not support.
    """

    fidelity_review_id: UUID
    formal_statement_id: UUID
    statement_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    reviewer: str = Field(min_length=1)
    """Pseudonymous reviewer ID, never a name or e-mail address."""
    checklist: dict[FidelityItem, bool]
    approved: bool
    notes: str | None = None

    @model_validator(mode="after")
    def _approval_matches_checklist(self) -> "StatementFidelityReviewed":
        if set(self.checklist) != set(CHECKLIST):
            raise ValueError("checklist incomplete")
        if self.approved != all(self.checklist.values()):
            raise ValueError("approved does not match the checklist")
        return self


class ProblemClassified(Payload):
    """The Problem Classifier assigned a domain, suitable methods and a complexity (F-03.06).

    ``methods`` is ordered, most suitable first. ``complexity`` is an estimate on the golden
    levels 1 to 3, not evidence. A later event for the same problem supersedes an earlier one.
    """

    problem_id: UUID
    domain: str = Field(min_length=1)
    methods: tuple[str, ...] = Field(min_length=1)
    complexity: int = Field(ge=1, le=3)
    classifier: str = Field(min_length=1)
    classifier_version: str = Field(min_length=1)


class ProblemVariantCreated(Payload):
    """A variant of a problem was recorded with its origin and kind of change (F-03.08).

    ``variant`` is the complete ``ProblemVariant`` as JSON; ``problem_id`` and ``kind`` are
    copied alongside for lookup. ``ProblemVariantProjection`` checks that they agree.
    """

    problem_id: UUID
    variant_id: UUID
    kind: VariantKind
    variant: JsonObject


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


class RetrievedKnowledge(BaseModel):
    """One knowledge entry a retrieval returned, with trust level and origin (F-07.11)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    object_id: UUID
    name: str = Field(min_length=1)
    object_class: str = Field(min_length=1)
    trust_level: Literal["VERIFIED", "PLAUSIBLE", "SIMILAR"]
    verification_status: VerificationStatus
    source_id: UUID
    """The run, import or agent the entry came from."""
    proof_artifact_id: ArtifactRef | None = None
    found_by: tuple[str, ...]
    """Retrieval stages (``EXACT``, ``GRAPH`` ...) or the relation that led to the entry."""
    usable: bool
    """False if validation against the proof state rejected the entry."""
    reason: str = ""
    duplicates: tuple[UUID, ...] = ()
    """Further usable entries with the same statement and domain; they got no entry of their own."""


class KnowledgeWarning(BaseModel):
    """A known dead end for the looked-up goal in its context (F-10.08).

    It names a failed attempt whose context matches the request (F-09.04). A warning is a hint,
    not a refutation: the method may still work with another budget or other assumptions.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    attempt_id: UUID
    method: str = Field(min_length=1)
    failure_code: str | None
    stop_reason: str = Field(min_length=1)
    message: str = Field(min_length=1)


class KnowledgeRetrieved(Payload):
    """The Knowledge Agent looked up premises, methods and negative results (F-07.11).

    A hit is a suggestion, not evidence: it changes no status. ``data_version`` names the state
    of the knowledge graph the lookup saw.
    """

    goal: str = Field(min_length=1)
    stages: tuple[str, ...]
    data_version: str = Field(min_length=1)
    premises: tuple[RetrievedKnowledge, ...]
    related: tuple[RetrievedKnowledge, ...] = ()
    """Methods, counterexamples and dependencies linked to usable premises."""
    warnings: tuple[KnowledgeWarning, ...] = ()
    """Known dead ends for the goal in the requested context (F-10.08)."""


class ProofCritiqueReported(Payload):
    """An independent critic reviewed a proof (ARCH §6.2, §6.4; F-07.10).

    A critique is a warning, not a verdict: it changes no verification status and no epistemic
    level. ``findings`` is empty when the critic found nothing.
    """

    statement_id: UUID
    step_id: UUID | None = None
    findings: tuple[CritiqueFinding, ...]
    model_version: str | None = None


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
    closed only by ``proof.step.verified`` for that step.
    """

    expansion_id: UUID
    goal_node_id: UUID
    action_kind: str = Field(min_length=1)
    action: str = Field(min_length=1)
    step_id: UUID | None = None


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


class HypothesisCreated(Payload):
    """A hypothesis was formulated.

    F-05.05 adds level, generating simulation runs and findings with defaults, so earlier
    payloads stay valid. A hypothesis is never above ``NUMERICALLY_SUPPORTED``.
    """

    hypothesis_id: UUID
    statement: str = Field(min_length=1)
    epistemic_level: Literal["CONJECTURED", "NUMERICALLY_SUPPORTED"] = "CONJECTURED"
    simulation_run_ids: tuple[UUID, ...] = ()
    """The ``SimulationRun`` entities whose findings motivated the hypothesis."""
    findings: JsonObject = Field(default_factory=dict)


class HypothesisLevelChanged(Payload):
    """The epistemic level of a hypothesis changed (ARCH §1.2; F-25.07).

    ``hypothesis.created`` records the start at ``CONJECTURED`` or ``NUMERICALLY_SUPPORTED``; every
    later move is one event of this type, so the path of a conjecture can be read from the log.
    The move must be one of ``mathlab.core.epistemic.ALLOWED_TRANSITIONS`` and name its basis:
    numerical or symbolic evidence for ``NUMERICALLY_SUPPORTED`` and ``SYMBOLICALLY_DERIVED``, a
    checker result for ``PARTIALLY_PROVEN`` and ``FORMALLY_VERIFIED``, a checked counterexample or
    the checker result of the negation for ``REFUTED``. ``UNRESOLVED`` needs only the ``reason``.
    Only the orchestrator writes it, never an agent, because a level above ``CONJECTURED`` is a
    claim that the verification backend or an exact check backs.
    """

    hypothesis_id: UUID
    from_level: EpistemicLevel
    to_level: EpistemicLevel
    reason: str = Field(min_length=1)
    evidence_id: UUID | None = None
    """The numerical or symbolic ``Evidence`` behind the move."""
    simulation_run_ids: tuple[UUID, ...] = ()
    """The ``SimulationRun`` entities the evidence is based on."""
    counterexample_id: UUID | None = None
    verification_result_id: UUID | None = None
    """The ``VerificationResult`` of the proof, or of the check of the counterexample."""

    @model_validator(mode="after")
    def _justified(self) -> "HypothesisLevelChanged":
        if self.to_level not in ALLOWED_TRANSITIONS[self.from_level]:
            raise ValueError(f"{self.from_level} -> {self.to_level} is not allowed")
        needs: dict[EpistemicLevel, tuple[bool, str]] = {
            EpistemicLevel.NUMERICALLY_SUPPORTED: (self.evidence_id is not None, "evidence_id"),
            EpistemicLevel.SYMBOLICALLY_DERIVED: (self.evidence_id is not None, "evidence_id"),
            EpistemicLevel.PARTIALLY_PROVEN: (
                self.verification_result_id is not None,
                "verification_result_id",
            ),
            EpistemicLevel.FORMALLY_VERIFIED: (
                self.verification_result_id is not None,
                "verification_result_id",
            ),
            EpistemicLevel.REFUTED: (
                self.counterexample_id is not None or self.verification_result_id is not None,
                "counterexample_id or verification_result_id",
            ),
        }
        given, name = needs.get(self.to_level, (True, ""))
        if not given:
            raise ValueError(f"{self.to_level} needs {name}")
        return self


class CounterexampleFound(Payload):
    """A counterexample to a formal statement was found; unchecked until ``.checked`` (F-05.07).

    F-05.07 adds assignment, description, source and artifact with defaults, so earlier payloads
    stay valid.
    """

    counterexample_id: UUID
    formal_statement_id: UUID
    assignment: JsonObject = {}
    description: str = ""
    source: SourceRef | None = None
    artifact: ArtifactRef | None = Field(default=None, min_length=1)


class CounterexampleChecked(Payload):
    """An exact re-check of a counterexample finished (ARCH §7.5 step 4; F-05.07).

    ``VERIFIED`` means the assignment falsifies the statement, ``REJECTED`` that it does not.
    Both need the checker result.
    """

    counterexample_id: UUID
    verification_status: Literal["VERIFIED", "REJECTED"]
    verification_result_id: UUID


class SymbolicAssumption(Payload):
    """Type, domain or precondition of one variable, e.g. ``n`` in ``integer, n >= 1``."""

    symbol: str = Field(min_length=1)
    domain: str = Field(min_length=1)
    condition: str | None = None


class RelatedTheorem(Payload):
    """A known theorem that relates to a hypothesis, with the kind of relation."""

    name: str = Field(min_length=1)
    relation: Literal["IMPLIES", "IMPLIED_BY", "SPECIAL_CASE", "GENERALIZATION", "RELATED"]
    reference: LibraryReference | None = None
    """Exact library reference; ``None`` when the theorem is not from a versioned library."""


class HypothesisFormalized(Payload):
    """A hypothesis was linked to its formal statement, domains and related theorems (F-17.14).

    The event records the Lean text of the formal statement and what the hypothesis assumes; it
    does not claim the formalisation is faithful and never raises the epistemic level. The proof
    stays open until ``hypothesis.level.changed`` records ``FORMALLY_VERIFIED`` with a checker
    result. Counterexamples belong to the hypothesis through ``formal_statement_id`` of
    ``counterexample.found``.
    """

    hypothesis_id: UUID
    formal_statement_id: UUID
    lean_code: str = Field(min_length=1)
    domains: tuple[SymbolicAssumption, ...] = ()
    """Type or domain of each variable of the statement."""
    preconditions: tuple[str, ...] = ()
    related_theorems: tuple[RelatedTheorem, ...] = ()


class SymbolicStep(Payload):
    """One intermediate result of a symbolic pipeline.

    F-05.10 adds the optional LaTeX forms of input and output for display.
    """

    operation: str = Field(min_length=1)
    input: str = Field(min_length=1)
    output: str
    input_latex: str | None = None
    output_latex: str | None = None


class SymbolicCalculationCompleted(Payload):
    """A symbolic computation finished. Evidence only, never a proof (ARCH §13.2).

    F-05.02 adds intermediate steps, transformation source and version, assumptions, the
    statement and evidence it belongs to, and the fixed level ``SYMBOLICALLY_DERIVED``. All
    additions have defaults, so earlier payloads stay valid. F-05.10 adds the optional LaTeX
    forms of expression and result, produced by the engine, for display only.
    """

    operation: str = Field(min_length=1)
    expression: str = Field(min_length=1)
    result: str
    expression_latex: str | None = None
    result_latex: str | None = None
    steps: tuple[SymbolicStep, ...] = ()
    source: str | None = Field(default=None, min_length=1)
    source_version: str | None = Field(default=None, min_length=1)
    assumptions: tuple[SymbolicAssumption, ...] = ()
    formal_statement_id: UUID | None = None
    evidence_id: UUID | None = None
    epistemic_level: Literal["SYMBOLICALLY_DERIVED"] = "SYMBOLICALLY_DERIVED"


class SymbolicReconstructionCompleted(Payload):
    """A Lean reconstruction of a symbolic result finished (ARCH §13.2; F-04.10, F-05.11).

    ``evidence_id`` is the one of the ``symbolic.calculation.completed`` it reconstructs.
    ``FORMALLY_VERIFIED`` needs the checker result of the accepted proof; a failed reconstruction
    keeps ``SYMBOLICALLY_DERIVED`` and carries no verification result.
    """

    evidence_id: UUID
    formal_statement_id: UUID
    statement_id: UUID
    statement_hash: str = Field(min_length=1)
    attempts: int = Field(ge=0)
    tactic: str | None = Field(default=None, min_length=1)
    epistemic_level: Literal["SYMBOLICALLY_DERIVED", "FORMALLY_VERIFIED"]
    verification_result_id: UUID | None = None

    @model_validator(mode="after")
    def _verified_needs_a_result(self) -> "SymbolicReconstructionCompleted":
        verified = self.epistemic_level == "FORMALLY_VERIFIED"
        if verified != (self.verification_result_id is not None):
            raise ValueError("FORMALLY_VERIFIED requires a verification result and vice versa")
        if verified != (self.tactic is not None):
            raise ValueError("only a verified reconstruction names its tactic")
        return self


class SimulationRunCompleted(Payload):
    """A simulation finished: its settings and findings (UI §11.2; F-21.04). Evidence only.

    The settings suffice to repeat the run. ``findings`` is the summary without the samples, which
    follow as ``simulation.sample.received``. ``result_class`` is fixed: symbolic derivations and
    formal checks have their own events.
    """

    simulation_run_id: UUID
    experiment: str = Field(min_length=1)
    parameters: JsonObject
    seed: int
    precision: str = Field(min_length=1)
    tolerance: float | None = Field(default=None, ge=0)
    tool_version: str = Field(min_length=1)
    model_version: str | None = None
    """``None`` if no model requested the simulation."""
    version: int = Field(default=1, ge=1)
    """Experiment version (F-20.08): 1 for a run as planned, higher after a person changed the
    settings of an earlier run. Each version has its own run id, samples and result."""
    derived_from: UUID | None = None
    """The run whose settings were changed; it keeps its own result."""
    findings: JsonObject = Field(default_factory=dict)
    result_class: Literal["EXPERIMENTAL"] = "EXPERIMENTAL"
    result_artifact: ArtifactRef | None = None


class SimulationSampleReceived(Payload):
    """A simulation delivered one sample. Evidence only."""

    simulation_run_id: UUID
    sample_index: int = Field(ge=0)
    values: JsonObject


class PlotSeries(Payload):
    """One data series of a plot: a label and its points as ``(x, y)`` pairs."""

    label: str = Field(min_length=1)
    points: tuple[tuple[float, float], ...] = Field(min_length=1)

    @field_validator("points")
    @classmethod
    def _finite(cls, points: tuple[tuple[float, float], ...]) -> tuple[tuple[float, float], ...]:
        if not all(math.isfinite(v) for point in points for v in point):
            raise ValueError("plot points must be finite numbers")
        return points


class DiagramNode(Payload):
    """A node of a diagram; ``node_id`` is local to the visualization."""

    node_id: str = Field(min_length=1)
    label: str = Field(min_length=1)


class DiagramEdge(Payload):
    """A directed edge of a diagram between two of its nodes."""

    source: str = Field(min_length=1)
    target: str = Field(min_length=1)
    label: str | None = None


class StaticFigure(Payload):
    """A plot drawn once as a fixed SVG per theme, referenced by content hash (F-21.18).

    ``renderer`` names the library and version that drew the files.
    """

    light: ArtifactRef = Field(min_length=1)
    dark: ArtifactRef = Field(min_length=1)
    renderer: str = Field(min_length=1)


class VisualizationPublished(Payload):
    """An agent published a structured visualization for the live view (F-21.13).

    The agent delivers data, not an image: a LaTeX equation, plot series or diagram nodes and
    edges, each with an explanatory text. ``epistemic_level`` is what the content claims. A
    visualization is evidence or a derivation and never a proof, so ``PARTIALLY_PROVEN`` and
    ``FORMALLY_VERIFIED`` are rejected: only the verification backend, through a checker result,
    moves a statement there. Each ``kind`` carries exactly its own content. F-21.18 adds
    ``figure``, the static drawing of a plot, optional so earlier payloads stay valid.
    """

    visualization_id: UUID
    kind: Literal["equation", "plot", "diagram"]
    title: str = Field(min_length=1)
    explanation: str = ""
    epistemic_level: EpistemicLevel
    equation: str | None = Field(default=None, min_length=1)
    """LaTeX source of an ``equation``."""
    series: tuple[PlotSeries, ...] = ()
    nodes: tuple[DiagramNode, ...] = ()
    edges: tuple[DiagramEdge, ...] = ()
    figure: StaticFigure | None = None
    """Static drawing of a ``plot``."""

    @model_validator(mode="after")
    def _consistent(self) -> "VisualizationPublished":
        if self.epistemic_level in (
            EpistemicLevel.PARTIALLY_PROVEN,
            EpistemicLevel.FORMALLY_VERIFIED,
        ):
            raise ValueError(f"{self.epistemic_level} needs a checker result, not a visualization")
        content = {
            "equation": self.equation is not None,
            "plot": bool(self.series),
            "diagram": bool(self.nodes) or bool(self.edges),
        }
        if not content[self.kind]:
            raise ValueError(f"a {self.kind} needs its content")
        if self.figure is not None and self.kind != "plot":
            raise ValueError("only a plot has a static figure")
        extra = [name for name, present in content.items() if present and name != self.kind]
        if extra:
            raise ValueError(f"a {self.kind} must not carry {extra[0]} content")
        ids = [node.node_id for node in self.nodes]
        if len(set(ids)) != len(ids):
            raise ValueError("diagram node ids must be unique")
        for edge in self.edges:
            if edge.source not in ids or edge.target not in ids:
                raise ValueError("a diagram edge must join two nodes of the diagram")
        return self


class ProofCompleted(Payload):
    """A complete proof was checked."""

    attempt_id: UUID
    verification_result_id: UUID


class AgentResultReported(Payload):
    """An agent reported a result (ARCH §6.3; F-07.02).

    ``message`` is the adopted message: a ``VERIFIED`` part without a known checker result is
    stored as ``UNRESOLVED`` and listed in ``downgraded_parts``.
    """

    message: AgentResultMessage
    downgraded_parts: tuple[str, ...] = ()


class ProofVerificationFailed(Payload):
    """Checking a proof failed."""

    attempt_id: UUID
    failure_code: FailureCode
    message: str = ""


class ExperimentCompleted(Payload):
    """An experiment or evaluation run finished."""

    experiment_id: UUID
    summary: JsonObject


class KnowledgeUpdated(Payload):
    """An entity of the knowledge base was added or changed (as a new version)."""

    entity_id: UUID
    entity_type: str = Field(min_length=1)
    entity_version: int = Field(ge=1)


class ModelTrained(Payload):
    """A new model version was trained."""

    model_version_id: UUID


class ToolGrantRecord(Payload):
    """One tool right of an agent execution (F-17.13).

    ``parameters`` limits named parameters to the listed values; empty means unrestricted.
    """

    tool: str = Field(min_length=1)
    parameters: dict[str, list[str]] = Field(default_factory=dict)


class AgentStarted(Payload):
    """An agent execution started."""

    agent_id: str = Field(min_length=1)
    agent_version: str = Field(min_length=1)
    execution_id: UUID
    task_id: str | None = Field(default=None, min_length=1)
    """Task the orchestrator assigned to this execution (F-07.03)."""
    workflow_step: WorkflowStep | None = None
    """Step of workflow B (ARCH §7.2) the task belongs to, if any."""
    parent_task_id: str | None = Field(default=None, min_length=1)
    """Task whose agent handed this task back to the orchestrator (ARCH §6.4)."""
    role: str | None = Field(default=None, min_length=1)
    """Permission role of the agent (F-24.02); ``None`` in payloads before F-18.02."""
    goal: str | None = Field(default=None, min_length=1)
    """Mathematical goal of the task, if its input names one (F-18.02)."""
    model: str | None = Field(default=None, min_length=1)
    """Model the agent asks, if it uses one (F-18.02)."""
    inference: JsonObject | None = None
    """Inference configuration besides the model, e.g. prompt version and temperature."""
    tool_grants: list[ToolGrantRecord] | None = None
    """Tool rights of the execution's role (F-17.13); ``None`` in payloads before F-17.13."""


class AgentToolCalled(Payload):
    """An agent passed the permission check for a tool and called it (F-18.02).

    Written by the orchestrator; the call stays open until ``agent.tool.finished``.
    """

    agent_id: str = Field(min_length=1)
    execution_id: UUID
    call_id: UUID
    tool: str = Field(min_length=1)
    parameters: dict[str, str] = Field(default_factory=dict)


class AgentToolFinished(Payload):
    """A tool call of ``agent.tool.called`` returned; ``ok`` is false if it raised (F-18.02).

    ``tokens_used`` is the execution's model tokens so far, ``None`` if none were reported.
    """

    agent_id: str = Field(min_length=1)
    execution_id: UUID
    call_id: UUID
    tool: str = Field(min_length=1)
    ok: bool
    tokens_used: int | None = Field(default=None, ge=0)


class ReferenceSolutionDenied(Payload):
    """An agent asked for the reference solution in a mode that hides it (F-11.02).

    Written by the orchestrator; ``mode`` is the run's operating mode.
    """

    agent_id: str = Field(min_length=1)
    execution_id: UUID
    mode: str = Field(min_length=1)


class ResourceUsed(Payload):
    """An agent used an external resource, e.g. a known lemma or a search hit (F-11.02).

    ``kind`` names the resource type and ``reference`` identifies it, e.g. a Mathlib name or a
    URL. Written by the orchestrator, so every used resource of a run is retrievable.
    """

    agent_id: str = Field(min_length=1)
    execution_id: UUID
    kind: str = Field(min_length=1)
    reference: str = Field(min_length=1)


class UsageRecorded(Payload):
    """Resources and cost of one call of an agent, e.g. a model call (F-23.05; ARCH §9.2).

    Written by the orchestrator. ``operation`` names the call, e.g. ``model.complete``. Every
    measurement is ``None`` when not reported, which is not 0 (ADR-0003). ``cost`` is the
    provider's figure without a currency conversion.
    """

    agent_id: str = Field(min_length=1)
    execution_id: UUID
    operation: str = Field(min_length=1)
    model: str | None = Field(default=None, min_length=1)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    cost: float | None = Field(default=None, ge=0)
    cpu_seconds: float | None = Field(default=None, ge=0)
    gpu_seconds: float | None = Field(default=None, ge=0)
    peak_memory_bytes: int | None = Field(default=None, ge=0)


class QuotaExceeded(Payload):
    """A quota was reached; the orchestrator stops the run or the agent (F-24.06; ARCH §21).

    ``scope`` is ``RUN`` or ``AGENT``; for ``AGENT`` the agent and its execution are named.
    ``resource`` is ``model_calls``, ``tokens``, ``cost``, ``cpu_seconds``, ``gpu_seconds`` or
    ``runtime_seconds``. ``used`` is the consumption when the stop was decided.
    """

    scope: Literal["RUN", "AGENT"]
    resource: str = Field(min_length=1)
    limit: float = Field(ge=0)
    used: float = Field(ge=0)
    agent_id: str | None = Field(default=None, min_length=1)
    execution_id: UUID | None = None


class AgentStatusChanged(Payload):
    """An agent execution changed its technical status (F-07.03).

    ``FAILED`` means the agent crashed, ``CANCELLED`` that the orchestrator ended it.
    """

    agent_id: str = Field(min_length=1)
    execution_id: UUID
    status: AgentStatus
    reason: str | None = None


class BudgetUpdated(Payload):
    """Consumed budget so far (ADR-0003), or a change of the limits (F-08.04).

    ``branch_id`` names the search branch the update belongs to, ``None`` for the whole run.
    ``limits`` holds the new limits after a change, ``reason`` the rule that caused it. Both
    are ``None`` for a plain consumption update, so earlier payloads stay valid.
    """

    model_calls_used: int = Field(ge=0)
    tokens_used: int | None = Field(default=None, ge=0)
    runtime_seconds_used: float = Field(ge=0)
    branch_id: UUID | None = None
    limits: JsonObject | None = None
    reason: str | None = Field(default=None, min_length=1)


class BranchAllocation(Payload):
    """Iteration budget of one search branch (F-20.03)."""

    branch_id: UUID
    iterations: int = Field(ge=1)


class BranchPrioritized(Payload):
    """The priority of a search branch changed and its budget was shared anew (F-20.03).

    ``old_budget`` and ``new_budget`` list the iteration budget of every known branch before
    and after the change, so the redistribution is visible without replaying the controller.
    """

    branch_id: UUID
    old_priority: BranchPriority
    new_priority: BranchPriority
    old_budget: tuple[BranchAllocation, ...] = Field(min_length=1)
    new_budget: tuple[BranchAllocation, ...] = Field(min_length=1)
    reason: str | None = Field(default=None, min_length=1)


class BranchInvestigationRequested(Payload):
    """A person asked for a new linked attempt on a search branch (UI §10.3, §16.3; F-20.04).

    The orchestrator opens the new branch ``branch_id`` below ``parent_branch_id`` and queues a
    task for the agent of ``model_profile``; that agent writes the new ``proof.attempt.started``.
    The existing branch and its attempts stay as they are.
    """

    branch_id: UUID
    parent_branch_id: UUID
    proof_node_id: UUID | None = None
    task_id: str = Field(min_length=1)
    agent_id: str = Field(min_length=1)
    strategy: str = Field(min_length=1)
    max_runtime_seconds: float = Field(gt=0)
    model_profile: str = Field(min_length=1)
    reason: str | None = Field(default=None, min_length=1)


class HintAdded(Payload):
    """A person gave a mathematical hint to a subgoal or an agent (UI §5.3, §10.1; F-20.05).

    The text lives in the artifact store under ``artifact`` (events carry only artifact ids,
    F-02.07). ``hint_id`` stays the same across versions; a revised hint is a new event with the
    next ``version``, earlier versions stay. Exactly one of ``proof_node_id`` (subgoal) and
    ``agent_id`` names the target. ``author`` is the person (``SourceKind.HUMAN``) and
    ``command_id`` the Control API command that recorded the hint, so the audit event is its
    provenance. A hint is evidence, not proof: its ``epistemic_level`` is ``CONJECTURED`` until a
    formal check raises it with an event of its own.
    """

    hint_id: UUID
    version: int = Field(ge=1)
    artifact: ArtifactRef = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    proof_node_id: UUID | None = None
    agent_id: str | None = Field(default=None, min_length=1)
    author: SourceRef
    command_id: str = Field(min_length=1)
    epistemic_level: EpistemicLevel = EpistemicLevel.CONJECTURED

    @model_validator(mode="after")
    def _check(self) -> "HintAdded":
        if (self.proof_node_id is None) == (self.agent_id is None):
            raise ValueError("a hint targets exactly one of proof_node_id and agent_id")
        if self.author.kind is not SourceKind.HUMAN:
            raise ValueError("a hint is authored by a person")
        if self.epistemic_level is not EpistemicLevel.CONJECTURED:
            raise ValueError("a hint is CONJECTURED until it is formally checked")
        return self


class AgentFollowUpRequested(Payload):
    """A person asked for a new agent run linked to an earlier one (UI §5.3, §10.1; F-20.06).

    ``origin_execution_id`` is the agent execution the request refers to. The orchestrator queues
    the task ``task_id`` with the input of the original task for ``agent_id``: the same agent for
    a follow-up task, the agent of ``model_profile`` for an alternative model. The new execution's
    ``agent.started`` names ``task_id``, which links it to this request and so to the original
    run. ``instruction`` is a new versioned instruction; ``instruction_version`` counts the
    instructions sent for the same original execution, starting at 1. The original execution and
    its events stay as they are. ``strategy`` and ``max_runtime_seconds`` change the strategy
    and the time budget of the new attempt (UI §5.3; F-18.06).
    """

    origin_execution_id: UUID
    origin_agent_id: str = Field(min_length=1)
    origin_task_id: str = Field(min_length=1)
    task_id: str = Field(min_length=1)
    agent_id: str = Field(min_length=1)
    model_profile: str | None = Field(default=None, min_length=1)
    instruction: str | None = Field(default=None, min_length=1)
    instruction_version: int | None = Field(default=None, ge=1)
    strategy: str | None = Field(default=None, min_length=1)
    max_runtime_seconds: float | None = Field(default=None, gt=0)
    reason: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _check(self) -> "AgentFollowUpRequested":
        changes = (self.model_profile, self.instruction, self.strategy, self.max_runtime_seconds)
        if all(change is None for change in changes):
            raise ValueError(
                "a follow-up needs an instruction, a model profile, a strategy or a runtime"
            )
        if (self.instruction is None) != (self.instruction_version is None):
            raise ValueError("instruction and instruction_version go together")
        return self


class LemmaRecheckRequested(Payload):
    """A person asked for a new verification run of a lemma (UI §10.1; F-20.07).

    ``origin_execution_id`` is the agent execution whose ``lemma.verified`` with
    ``origin_verification_result_id`` is checked again, e.g. after a Mathlib change. The
    orchestrator queues ``task_id`` for ``agent_id`` with the input of the original task. The new
    check writes its own ``lemma.verified`` or ``proof.step.rejected`` with a new verification
    result and archive; the earlier result, its archive and its events stay as they are.
    """

    lemma_id: UUID
    origin_execution_id: UUID
    origin_verification_result_id: UUID
    task_id: str = Field(min_length=1)
    agent_id: str = Field(min_length=1)
    reason: str | None = Field(default=None, min_length=1)


class ExperimentVersionRequested(Payload):
    """A person changed the settings of a simulation and so asked for a new version (UI §10.1;
    F-20.08).

    ``origin_simulation_run_id`` is the run whose settings were changed, ``changes`` holds only
    what differs (``parameters`` merged key by key, ``seed``, ``precision``, ``tolerance``).
    The orchestrator queues ``task_id`` for ``agent_id`` with the settings of the origin plus
    ``changes``. The new run writes its own ``simulation.run.completed`` with ``version`` and
    ``derived_from``; the origin run, its samples and its result artifact stay as they are.
    """

    origin_simulation_run_id: UUID
    origin_execution_id: UUID
    version: int = Field(ge=2)
    changes: JsonObject
    task_id: str = Field(min_length=1)
    agent_id: str = Field(min_length=1)
    reason: str | None = Field(default=None, min_length=1)


EscalationReason = Literal["AMBIGUOUS_FORMALIZATION", "DIVERGENT_FORMALIZATIONS", "OTHER"]
"""Why an agent asks for a person (ARCH §21, UI §10; F-20.11)."""


class HumanEscalationRequested(Payload):
    """An agent asks a person to decide, e.g. on an ambiguous formalization (F-20.11).

    ``proof_node_id`` is the affected node; the search does not expand it or any goal below it
    until ``human.escalation.resolved`` names ``escalation_id``. The rest of the run goes on.
    """

    escalation_id: UUID
    proof_node_id: UUID
    agent_id: str = Field(min_length=1)
    execution_id: UUID
    reason_code: EscalationReason
    reason: str = Field(min_length=1)


class HumanEscalationResolved(Payload):
    """A person answered an escalation; its branch is searched again (F-20.11)."""

    escalation_id: UUID
    proof_node_id: UUID
    resolution: str = Field(min_length=1)


class RunFork(BaseModel):
    """Provenance of a run forked from a historical state of another run (UI §9.3; F-19.08).

    ``sequence`` is the last event of ``run_id`` the fork starts from; ``None`` marks a re-run
    with the same configuration from the start. The source run stays as it is.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: UUID
    sequence: int | None = Field(default=None, ge=1)


class RunCreated(Payload):
    """First event of a run: what it works on and under which limits (F-14.18).

    ``title`` names the problem for people, e.g. the golden task id. The statement fields are
    those of the confirmed formal target, so the run header needs no other source.
    """

    problem_id: UUID
    title: str = Field(min_length=1)
    mode: OperatingMode
    max_model_calls: int = Field(ge=0)
    max_tokens: int | None = Field(default=None, ge=0)
    max_runtime_seconds: int = Field(ge=1)
    natural_statement: str | None = None
    statement_id: UUID
    statement_hash: str = Field(min_length=1)
    lean_code: str = Field(min_length=1)
    latex: str | None = Field(default=None, min_length=1)
    """Optional LaTeX rendering of the target statement (ADR-0008); not part of the hash."""
    profile: ProfileRef | None = None
    """Agent and model profile version the run uses (F-07.15); ``None`` for runs without one."""
    forked_from: RunFork | None = None
    """Source run and sequence of a fork or re-run (F-19.08); ``None`` for a new run."""
    max_cost: float | None = Field(default=None, ge=0)
    """Run quotas of F-24.06 set at the start (F-24.10); ``None`` is unlimited."""
    max_cpu_seconds: float | None = Field(default=None, ge=0)
    max_gpu_seconds: float | None = Field(default=None, ge=0)
    agent_quota: AgentQuota | None = None
    started_by: str | None = Field(default=None, min_length=1)
    """Principal who started the run; user quotas sum over it (F-24.10)."""
    project: str | None = Field(default=None, min_length=1)
    """Name of the research project the run belongs to (ADR-0014); ``None`` if not given."""


class RunStartRejected(Payload):
    """A run start was refused because it would exceed a user quota (F-24.10; ARCH §21).

    ``reserved`` is the sum the user's earlier runs reserved; ``requested`` is the new run's
    limit, ``None`` if it sets none for a resource the quota covers. No run was created.
    """

    title: str = Field(min_length=1)
    resource: Literal["cost", "tokens", "runtime_seconds"]
    limit: float = Field(ge=0)
    reserved: float = Field(ge=0)
    requested: float | None = Field(default=None, ge=0)
    reason: str = Field(min_length=1)
    started_by: str = Field(min_length=1)
    started_by_role: str = Field(min_length=1)


class RunPaused(Payload):
    """The run was paused."""

    reason: str | None = None


class RunResumed(Payload):
    """A paused run continues (F-07.03)."""


TERMINAL_RUN_STATUSES = frozenset({RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED})


class RunCompleted(Payload):
    """The run ended in a terminal status; ``stop_reason`` says why (F-08.04)."""

    final_status: RunStatus
    stop_reason: StopReason | None = None

    @field_validator("final_status")
    @classmethod
    def _terminal(cls, value: RunStatus) -> RunStatus:
        if value not in TERMINAL_RUN_STATUSES:
            raise ValueError(f"{value.name} is not a terminal run status")
        return value


class AttemptAlternative(BaseModel):
    """One attempt of a run as compared by Workflow D (ARCH §7.4 step 2; F-09.06).

    The dimensions stay separate: correctness (checker status and step counts), length (steps),
    compute cost (model calls, tokens, duration) and method. There is no total score.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    attempt_id: UUID
    method: str | None
    """Strategy ID of the attempt; ``None`` if no strategy was selected."""
    verification_status: VerificationStatus
    valid_steps: int = Field(ge=0)
    invalid_steps: int = Field(ge=0)
    steps: int = Field(ge=0)
    """Proposed proof steps of the attempt."""
    model_calls: int | None = Field(default=None, ge=0)
    tokens: int | None = Field(default=None, ge=0)
    duration_ms: int | None = Field(default=None, ge=0)


class RunPostprocessed(Payload):
    """Workflow D ran after the end of the run (ARCH §7.4; F-09.06).

    One field per step: (1) final status and metrics, (2) attempts as alternatives,
    (3) knowledge graph entries, (4) failed attempts kept as negative evidence, (5) attempts
    marked as replay data and (6) the requested proof report. Steps 3 and 5 write their own
    events (``knowledge.updated``, ``replay.data.marked``); this event lists their IDs.
    ``knowledge_failed`` marks an ingestion that raised; the other steps still ran.
    """

    final_status: RunStatus | None
    """Status of ``run.completed``; ``None`` if the run has not ended."""
    metrics: JsonObject
    """``RunMetrics`` of the run (F-09.05) as JSON."""
    alternatives: list[AttemptAlternative]
    knowledge_entry_ids: list[UUID]
    knowledge_skipped: list[UUID]
    knowledge_failed: bool = False
    negative_evidence: list[UUID]
    """Finished attempts without a checked proof (F-09.04)."""
    replay_marked: list[UUID]
    """Attempts marked in this run of Workflow D (F-12.08)."""
    report: Literal["REQUESTED"] = "REQUESTED"
    """The proof report (F-13.04) is requested; it is produced outside this workflow."""


class ReportCreated(Payload):
    """A new version of the proof report was stored (UI §13.4; F-13.04).

    The report itself is the immutable JSON artifact; a correction is a new version that names its
    predecessor. The report describes the checks of ``verification_result_ids`` and is no check.
    """

    report_id: UUID
    version: int = Field(ge=1)
    artifact: ArtifactRef
    previous_report_id: UUID | None = None
    covered_sequence: int = Field(ge=1)
    """Last event of the run the report covers."""
    verification_result_ids: tuple[UUID, ...] = Field(min_length=1)
    complete: bool
    """``False`` if a proof has no derivation, e.g. because Lean was unavailable."""


class CommandRecord(Payload):
    """A command as submitted to the Control API (UI §10.2, §16.3; F-14.04).

    ``command_type`` is kept as sent, so a rejected unknown type is still auditable.
    """

    command_id: str = Field(min_length=1, max_length=128)
    command_type: str = Field(min_length=1, max_length=128)
    requested_by: str = Field(min_length=1)
    expected_state_version: int = Field(ge=0)
    branch_id: UUID | None = None
    agent_id: str | None = Field(default=None, min_length=1)
    proof_node_id: UUID | None = None
    parameters: JsonObject = {}


class CommandAccepted(Payload):
    """The server executed a command; audit event of the Control API (F-14.04).

    ``sender`` and ``sender_role`` name the principal the rights check ran for (F-20.10);
    ``requested_by`` in ``command`` is what the client claimed. Both are ``None`` in events
    written before F-20.10.
    """

    command: CommandRecord
    run_status: RunStatus
    sender: str | None = Field(default=None, min_length=1)
    sender_role: str | None = Field(default=None, min_length=1)


class CommandRejected(Payload):
    """The server refused a command and did not execute it (F-14.04)."""

    command: CommandRecord
    error: str = Field(min_length=1)
    """``ErrorType`` of the answer, e.g. ``VALIDATION_ERROR`` or ``CONFLICT``."""
    reason: str = Field(min_length=1)
    sender: str | None = Field(default=None, min_length=1)
    """Principal the rights check ran for (F-20.10), see ``CommandAccepted``."""
    sender_role: str | None = Field(default=None, min_length=1)


class ConfigurationChanged(Payload):
    """A new version of a system configuration was saved (F-15.12, UI §2.1).

    ``changed_by`` and ``changed_by_role`` name the principal the rights check ran for. The
    event carries only name, version and content hash; the content lives in the versioned store,
    so a configuration never puts a secret into the event log.
    """

    kind: Literal["PROFILE"]
    name: str = Field(min_length=1)
    version: int = Field(ge=1)
    content_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    previous_version: int | None = Field(default=None, ge=1)
    changed_by: str = Field(min_length=1)
    changed_by_role: str = Field(min_length=1)


EVENT_PAYLOADS: dict[str, type[Payload]] = {
    "problem.created": ProblemCreated,
    "source.imported": SourceImported,
    "configuration.changed": ConfigurationChanged,
    "run.start.rejected": RunStartRejected,
    "problem.formalized": ProblemFormalized,
    "problem.canonicalized": ProblemCanonicalized,
    "problem.ambiguity.recorded": ProblemAmbiguityRecorded,
    "problem.ambiguity.resolved": ProblemAmbiguityResolved,
    "statement.fidelity.reviewed": StatementFidelityReviewed,
    "problem.classified": ProblemClassified,
    "problem.variant.created": ProblemVariantCreated,
    "strategy.selected": StrategySelected,
    "proof.attempt.started": ProofAttemptStarted,
    "proof.attempt.finished": ProofAttemptFinished,
    "replay.data.marked": ReplayDataMarked,
    "proof.branch.created": ProofBranchCreated,
    "proof.goal.created": ProofGoalCreated,
    "proof.node.assessed": ProofNodeAssessed,
    "proof.goal.abandoned": ProofGoalAbandoned,
    "proof.critique.reported": ProofCritiqueReported,
    "research.plan.created": ResearchPlanCreated,
    "knowledge.retrieved": KnowledgeRetrieved,
    "proof.expansion.created": ProofExpansionCreated,
    "proof.relation.added": ProofRelationAdded,
    "proof.step.proposed": ProofStepProposed,
    "proof.step.accepted": ProofStepAccepted,
    "proof.step.verified": ProofStepVerified,
    "proof.step.rejected": ProofStepRejected,
    "lemma.discovered": LemmaDiscovered,
    "lemma.verified": LemmaVerified,
    "hypothesis.created": HypothesisCreated,
    "hypothesis.formalized": HypothesisFormalized,
    "hypothesis.level.changed": HypothesisLevelChanged,
    "counterexample.found": CounterexampleFound,
    "counterexample.checked": CounterexampleChecked,
    "symbolic.calculation.completed": SymbolicCalculationCompleted,
    "symbolic.reconstruction.completed": SymbolicReconstructionCompleted,
    "simulation.run.completed": SimulationRunCompleted,
    "simulation.sample.received": SimulationSampleReceived,
    "visualization.published": VisualizationPublished,
    "proof.completed": ProofCompleted,
    "proof.verification.failed": ProofVerificationFailed,
    "experiment.completed": ExperimentCompleted,
    "knowledge.updated": KnowledgeUpdated,
    "model.trained": ModelTrained,
    "agent.started": AgentStarted,
    "agent.result.reported": AgentResultReported,
    "agent.status.changed": AgentStatusChanged,
    "agent.tool.called": AgentToolCalled,
    "agent.tool.finished": AgentToolFinished,
    "reference_solution.denied": ReferenceSolutionDenied,
    "resource.used": ResourceUsed,
    "usage.recorded": UsageRecorded,
    "quota.exceeded": QuotaExceeded,
    "budget.updated": BudgetUpdated,
    "branch.prioritized": BranchPrioritized,
    "branch.investigation.requested": BranchInvestigationRequested,
    "agent.follow_up.requested": AgentFollowUpRequested,
    "hint.added": HintAdded,
    "lemma.recheck.requested": LemmaRecheckRequested,
    "experiment.version.requested": ExperimentVersionRequested,
    "human.escalation.requested": HumanEscalationRequested,
    "human.escalation.resolved": HumanEscalationResolved,
    "run.created": RunCreated,
    "run.paused": RunPaused,
    "run.resumed": RunResumed,
    "run.completed": RunCompleted,
    "run.postprocessed": RunPostprocessed,
    "report.created": ReportCreated,
    "command.accepted": CommandAccepted,
    "command.rejected": CommandRejected,
}
"""Event type name to payload schema."""


class UnknownEventTypeError(ValueError):
    """The event type is not in the catalogue."""


class TypedPayload(Protocol):
    """What ``validate_payload`` reads: an ``EventEnvelope`` or a not yet stored ``EventDraft``."""

    @property
    def type(self) -> str: ...

    @property
    def schema_version(self) -> int: ...

    @property
    def payload(self) -> JsonObject: ...


def validate_payload(event: TypedPayload) -> Payload:
    """Validate the payload of ``event`` against the current schema of its type.

    A payload with an older ``schema_version`` is migrated first (``event_versions.upcast``);
    the stored event stays unchanged.

    Raises:
        UnknownEventTypeError: If ``event.type`` is not catalogued.
        UnsupportedSchemaVersionError: If the version is newer than supported or cannot be
            migrated.
        pydantic.ValidationError: If the payload does not match the schema.
    """
    try:
        schema = EVENT_PAYLOADS[event.type]
    except KeyError:
        raise UnknownEventTypeError(f"unknown event type {event.type!r}") from None
    # JSON round trip: strict schemas, but UUIDs and enums arrive as strings, as in the store.
    payload = upcast(event.type, event.schema_version, event.payload)
    return schema.model_validate_json(json.dumps(payload))


def _field_summary(schema: type[Payload]) -> str:
    parts = []
    for name, info in schema.model_fields.items():
        parts.append(f"`{name}`" if info.is_required() else f"`{name}`?")
    return ", ".join(parts)


def render_reference() -> str:
    """Render the Markdown reference of the catalogue (German prose, English identifiers)."""
    lines = [
        "# Eventtypen",
        "",
        "Generiert aus `src/mathlab/core/event_types.py` mit",
        "`uv run python -m mathlab.core.event_types`. Nicht von Hand bearbeiten.",
        "",
        "Felder mit `?` sind optional. „Version“ ist die `schema_version`, mit der neue Ereignisse",
        "geschrieben werden.",
        "",
        "Kompatible Änderungen behalten die Version: ein neues optionales Feld mit Vorgabewert,",
        "ein neuer Enum-Wert, ein weiterer Typ. Inkompatible Änderungen erhöhen die Version",
        "um eins und registrieren in `src/mathlab/core/event_versions.py` einen Upcaster von der",
        "Vorversion: ein neues Pflichtfeld, ein umbenanntes oder entferntes Feld, ein engerer Typ,",
        "ein entfernter Enum-Wert. Gespeicherte Ereignisse werden nie umgeschrieben, sondern beim",
        "Lesen migriert. Das Schema-Gate der CI lässt eine inkompatible Änderung eines",
        "Payload-Schemas nur mit höherer Version zu.",
        "",
        "| Eventtyp | Version | Payload | Felder | Beschreibung |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name, schema in EVENT_PAYLOADS.items():
        doc = (schema.__doc__ or "").strip().splitlines()[0]
        lines.append(
            f"| `{name}` | {current_version(name)} | `{schema.__name__}` |"
            f" {_field_summary(schema)} | {doc} |"
        )
    return "\n".join(lines) + "\n"


REFERENCE_PATH = Path("docs/reference/event-types.md")


def main(argv: list[str] | None = None) -> int:
    """Write the reference to the path in ``argv[0]`` or to ``REFERENCE_PATH``."""
    args = sys.argv[1:] if argv is None else argv
    path = Path(args[0]) if args else REFERENCE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_reference(), encoding="utf-8", newline="\n")
    print(path)
    return 0


__all__ = [
    "EVENT_PAYLOADS",
    "TERMINAL_RUN_STATUSES",
    "Payload",
    "RunFork",
    "UnknownEventTypeError",
    "render_reference",
    "validate_payload",
]

if __name__ == "__main__":
    raise SystemExit(main())
