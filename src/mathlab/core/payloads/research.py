"""Payloads of hypotheses, counterexamples, computations, simulations and figures."""

import math
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from mathlab.core.epistemic import ALLOWED_TRANSITIONS
from mathlab.core.levels import EpistemicLevel
from mathlab.core.payloads.base import Payload
from mathlab.core.primitives import ArtifactRef, JsonObject
from mathlab.core.provenance import LibraryReference, SourceRef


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


class VariableDomain(Payload):
    """One universally quantified variable and the domain it ranges over."""

    symbol: str = Field(min_length=1)
    domain: Literal["real", "rational", "integer"]


class CounterexampleConditions(Payload):
    """The statement an assignment violates: it meets every hypothesis and falsifies the claim.

    Relations are written in the conjecture language of ``mathlab.refutation``, e.g. ``x > 0``.
    The variables are a list, because their order is the one of the quantifiers.
    """

    variables: tuple[VariableDomain, ...] = Field(min_length=1)
    hypotheses: tuple[str, ...] = ()
    claim: str = Field(min_length=1)


class CounterexampleFound(Payload):
    """A counterexample to a formal statement was found; unchecked until ``.checked`` (F-05.07).

    F-05.07 adds assignment, description, source and artifact, F-21.10 the conditions needed to
    reproduce it. All have defaults, so earlier payloads stay valid.
    """

    counterexample_id: UUID
    formal_statement_id: UUID
    assignment: JsonObject = {}  # noqa: RUF012 - pydantic copies it
    description: str = ""
    source: SourceRef | None = None
    artifact: ArtifactRef | None = Field(default=None, min_length=1)
    conditions: CounterexampleConditions | None = None


class CounterexampleChecked(Payload):
    """An exact re-check of a counterexample finished (ARCH §7.5 step 4; F-05.07).

    ``VERIFIED`` means the assignment falsifies the statement, ``REJECTED`` that it does not.
    Both need the checker result. F-22.12 adds its archive with a default, so earlier payloads
    stay valid.
    """

    counterexample_id: UUID
    verification_status: Literal["VERIFIED", "REJECTED"]
    verification_result_id: UUID
    artifact: ArtifactRef | None = Field(default=None, min_length=1)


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


class ExperimentCompleted(Payload):
    """An experiment or evaluation run finished."""

    experiment_id: UUID
    summary: JsonObject
