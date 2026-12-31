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
reconstruction (F-04.10) of a symbolic result is on record, and ``workflow.run.started``,
``workflow.step.started``, ``workflow.step.finished`` and ``workflow.run.finished``, which
F-22.04 adds so a workflow execution can be repeated and its decisions compared, and
``run.postprocessing.recorded``, which F-22.11 adds for the results of a post-processing
workflow, and ``problem.candidate.checked``, which F-22.10 adds because no other event holds the
text of a formal candidate and its comparison with the original. Neither source defines payloads,
so the schemas are minimal: they carry the IDs that link an event to entities of the domain model
plus the few values the UI needs. Large content stays in entities or artifacts.

``proof.step.verified``, ``proof.expansion.checked`` (F-08.22), ``lemma.verified`` and
``proof.completed`` require a ``verification_result_id``: an event can only claim verification by
pointing at a checker result (WORKFLOW invariant "no VERIFIED without proof evidence"). Budgets
follow ADR-0003 (calls, tokens, runtime; no currency).

``proof.step.accepted`` (ARCH §9.4) and ``proof.step.verified`` (UI §8.1) differ: *accepted* means
the search kept the step in its attempt, which is an agent decision and says nothing about
correctness; *verified* means the checker confirmed it. A step can be accepted and later
rejected by the checker.

The schemas live in ``mathlab.core.payloads``, one module per domain. This module holds the
catalogue, the only place that registers an event type, and re-exports every schema.

Run ``uv run python -m mathlab.core.event_types`` to regenerate ``docs/reference/event-types.md``.
"""

import json
import sys
from pathlib import Path
from typing import Protocol

from mathlab.core.event_versions import current_version, upcast
from mathlab.core.payloads.agent import (
    AgentResultReported,
    AgentStarted,
    AgentStatusChanged,
    AgentToolCalled,
    AgentToolFinished,
    ReferenceSolutionDenied,
    ResourceUsed,
    ToolGrantRecord,
    UsageRecorded,
)
from mathlab.core.payloads.base import Payload
from mathlab.core.payloads.control import (
    AgentFollowUpRequested,
    BranchAllocation,
    BranchInvestigationRequested,
    BranchPrioritized,
    CommandAccepted,
    CommandRecord,
    CommandRejected,
    EscalationReason,
    ExperimentVersionRequested,
    HintAdded,
    HumanEscalationRequested,
    HumanEscalationResolved,
    LemmaRecheckRequested,
)
from mathlab.core.payloads.knowledge import (
    ExperienceRecalled,
    KnowledgeRetrieved,
    KnowledgeUpdated,
    KnowledgeWarning,
    ModelTrained,
    RecalledExperience,
    RetrievedKnowledge,
)
from mathlab.core.payloads.problem import (
    AmbiguityReadingRecord,
    ProblemAmbiguityRecorded,
    ProblemAmbiguityResolved,
    ProblemCandidateChecked,
    ProblemCanonicalized,
    ProblemClassified,
    ProblemCreated,
    ProblemFormalized,
    ProblemVariantCreated,
    SourceImported,
    StatementFidelityReviewed,
)
from mathlab.core.payloads.proof import (
    CritiqueFinding,
    ExplanationCreated,
    LemmaDiscovered,
    LemmaVerified,
    PlanBudget,
    PlanHypothesis,
    PlanQuestion,
    PlanRisk,
    ProofAttemptFinished,
    ProofAttemptStarted,
    ProofBranchCreated,
    ProofCompleted,
    ProofCritiqueReported,
    ProofExpansionChecked,
    ProofExpansionCreated,
    ProofGoalAbandoned,
    ProofGoalCreated,
    ProofNodeAssessed,
    ProofRelationAdded,
    ProofStepAccepted,
    ProofStepProposed,
    ProofStepRejected,
    ProofStepVerified,
    ProofTacticChecked,
    ProofVerificationFailed,
    ProofVerificationRevoked,
    ReplayDataMarked,
    ResearchPlanCreated,
    StrategyAlternative,
    StrategySelected,
)
from mathlab.core.payloads.research import (
    CounterexampleChecked,
    CounterexampleConditions,
    CounterexampleFound,
    DiagramEdge,
    DiagramNode,
    ExperimentCompleted,
    HypothesisCreated,
    HypothesisFormalized,
    HypothesisLevelChanged,
    PlotSeries,
    RelatedTheorem,
    SimulationRunCompleted,
    SimulationSampleReceived,
    StaticFigure,
    SymbolicAssumption,
    SymbolicCalculationCompleted,
    SymbolicReconstructionCompleted,
    SymbolicStep,
    VariableDomain,
    VisualizationPublished,
)
from mathlab.core.payloads.run import (
    TERMINAL_RUN_STATUSES,
    AttemptAlternative,
    BudgetUpdated,
    ConfigurationChanged,
    QuotaExceeded,
    ReportCreated,
    RunCompleted,
    RunCreated,
    RunFork,
    RunKnowledgeIngested,
    RunPaused,
    RunPostprocessed,
    RunPostprocessingRecorded,
    RunResumed,
    RunStartRejected,
)
from mathlab.core.payloads.workflow import (
    WorkflowRunFinished,
    WorkflowRunStarted,
    WorkflowStepFinished,
    WorkflowStepStarted,
)
from mathlab.core.primitives import JsonObject

EVENT_PAYLOADS: dict[str, type[Payload]] = {
    "problem.created": ProblemCreated,
    "source.imported": SourceImported,
    "configuration.changed": ConfigurationChanged,
    "run.start.rejected": RunStartRejected,
    "problem.formalized": ProblemFormalized,
    "problem.canonicalized": ProblemCanonicalized,
    "problem.ambiguity.recorded": ProblemAmbiguityRecorded,
    "problem.ambiguity.resolved": ProblemAmbiguityResolved,
    "problem.candidate.checked": ProblemCandidateChecked,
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
    "knowledge.experience.recalled": ExperienceRecalled,
    "proof.expansion.created": ProofExpansionCreated,
    "proof.expansion.checked": ProofExpansionChecked,
    "proof.relation.added": ProofRelationAdded,
    "proof.step.proposed": ProofStepProposed,
    "proof.step.accepted": ProofStepAccepted,
    "proof.step.verified": ProofStepVerified,
    "proof.step.rejected": ProofStepRejected,
    "proof.tactic.checked": ProofTacticChecked,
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
    "proof.verification.revoked": ProofVerificationRevoked,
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
    "run.postprocessing.recorded": RunPostprocessingRecorded,
    "run.knowledge.ingested": RunKnowledgeIngested,
    "report.created": ReportCreated,
    "explanation.created": ExplanationCreated,
    "command.accepted": CommandAccepted,
    "command.rejected": CommandRejected,
    "workflow.run.started": WorkflowRunStarted,
    "workflow.step.started": WorkflowStepStarted,
    "workflow.step.finished": WorkflowStepFinished,
    "workflow.run.finished": WorkflowRunFinished,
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
    "AgentFollowUpRequested",
    "AgentResultReported",
    "AgentStarted",
    "AgentStatusChanged",
    "AgentToolCalled",
    "AgentToolFinished",
    "AmbiguityReadingRecord",
    "AttemptAlternative",
    "BranchAllocation",
    "BranchInvestigationRequested",
    "BranchPrioritized",
    "BudgetUpdated",
    "CommandAccepted",
    "CommandRecord",
    "CommandRejected",
    "ConfigurationChanged",
    "CounterexampleChecked",
    "CounterexampleConditions",
    "CounterexampleFound",
    "CritiqueFinding",
    "DiagramEdge",
    "DiagramNode",
    "EscalationReason",
    "ExperienceRecalled",
    "ExperimentCompleted",
    "ExperimentVersionRequested",
    "ExplanationCreated",
    "HintAdded",
    "HumanEscalationRequested",
    "HumanEscalationResolved",
    "HypothesisCreated",
    "HypothesisFormalized",
    "HypothesisLevelChanged",
    "KnowledgeRetrieved",
    "KnowledgeUpdated",
    "KnowledgeWarning",
    "LemmaDiscovered",
    "LemmaRecheckRequested",
    "LemmaVerified",
    "ModelTrained",
    "Payload",
    "PlanBudget",
    "PlanHypothesis",
    "PlanQuestion",
    "PlanRisk",
    "PlotSeries",
    "ProblemAmbiguityRecorded",
    "ProblemAmbiguityResolved",
    "ProblemCandidateChecked",
    "ProblemCanonicalized",
    "ProblemClassified",
    "ProblemCreated",
    "ProblemFormalized",
    "ProblemVariantCreated",
    "ProofAttemptFinished",
    "ProofAttemptStarted",
    "ProofBranchCreated",
    "ProofCompleted",
    "ProofCritiqueReported",
    "ProofExpansionChecked",
    "ProofExpansionCreated",
    "ProofGoalAbandoned",
    "ProofGoalCreated",
    "ProofNodeAssessed",
    "ProofRelationAdded",
    "ProofStepAccepted",
    "ProofStepProposed",
    "ProofStepRejected",
    "ProofStepVerified",
    "ProofTacticChecked",
    "ProofVerificationFailed",
    "ProofVerificationRevoked",
    "QuotaExceeded",
    "RecalledExperience",
    "ReferenceSolutionDenied",
    "RelatedTheorem",
    "ReplayDataMarked",
    "ReportCreated",
    "ResearchPlanCreated",
    "ResourceUsed",
    "RetrievedKnowledge",
    "RunCompleted",
    "RunCreated",
    "RunFork",
    "RunKnowledgeIngested",
    "RunPaused",
    "RunPostprocessed",
    "RunPostprocessingRecorded",
    "RunResumed",
    "RunStartRejected",
    "SimulationRunCompleted",
    "SimulationSampleReceived",
    "SourceImported",
    "StatementFidelityReviewed",
    "StaticFigure",
    "StrategyAlternative",
    "StrategySelected",
    "SymbolicAssumption",
    "SymbolicCalculationCompleted",
    "SymbolicReconstructionCompleted",
    "SymbolicStep",
    "ToolGrantRecord",
    "UnknownEventTypeError",
    "UsageRecorded",
    "VariableDomain",
    "VisualizationPublished",
    "render_reference",
    "validate_payload",
]

if __name__ == "__main__":
    raise SystemExit(main())
