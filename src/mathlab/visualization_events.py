"""Visualization payloads of the computation and search agents (F-21.19, F-21.20; UI §11.1).

The symbolic and the numerical agent publish their intermediate results as
``visualization.published`` so that the live view shows them while the run goes on. The payloads
carry data, not images, and the epistemic level of the result they show: a symbolic derivation
is ``SYMBOLICALLY_DERIVED``, numerical samples are ``NUMERICALLY_SUPPORTED``, and samples of a
violated claim stay ``UNRESOLVED``. The derivation diagram of the proof search is ``UNRESOLVED``
too, because the search never claims verification. Nothing here can reach a checked level.
"""

import math
from collections.abc import Sequence
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from mathlab.core.event_types import (
    DiagramEdge,
    DiagramNode,
    PlotSeries,
    SymbolicCalculationCompleted,
    VisualizationPublished,
)
from mathlab.core.levels import EpistemicLevel
from mathlab.simulation import SimulationOutcome

EVENT_TYPE = "visualization.published"
ProposalState = Literal["in check", "rejected", "accepted", "not checked"]
"""What the search knows about a proposal; ``accepted`` is not yet recorded as verified."""
_LABEL = 16
"""Longest node label that fits a box of the diagram."""


def calculation_equation(
    calculation: SymbolicCalculationCompleted,
) -> VisualizationPublished | None:
    """The calculation as ``input = result`` in LaTeX, or ``None`` if the engine gave no LaTeX."""
    if not calculation.expression_latex or not calculation.result_latex:
        return None
    return VisualizationPublished(
        visualization_id=uuid5(NAMESPACE_URL, f"visualization:{calculation.evidence_id}"),
        kind="equation",
        title=f"Symbolic result: {calculation.operation}",
        explanation=(
            f"Computed with {calculation.source} {calculation.source_version}. "
            "A symbolic derivation, not a formal proof."
        ),
        epistemic_level=EpistemicLevel.SYMBOLICALLY_DERIVED,
        equation=f"{calculation.expression_latex} = {calculation.result_latex}",
    )


def sample_plot(outcome: SimulationOutcome) -> VisualizationPublished | None:
    """The finite samples of a one-variable run as ``value`` over the variable, if any."""
    points: list[tuple[float, float]] = []
    variable: str | None = None
    for sample in outcome.samples:
        point = sample.values.get("point")
        value = sample.values.get("value")
        if not isinstance(point, dict) or len(point) != 1 or isinstance(value, bool):
            continue
        ((name, x),) = point.items()
        if variable not in (None, name):
            return None
        if not isinstance(x, int | float) or not isinstance(value, int | float):
            continue
        if math.isfinite(x) and math.isfinite(value):
            variable = name
            points.append((float(x), float(value)))
    if variable is None or not points:
        return None
    violated = bool(outcome.counterexamples)
    return VisualizationPublished(
        visualization_id=uuid5(NAMESPACE_URL, f"visualization:{outcome.run.id}"),
        kind="plot",
        title=f"Samples of {outcome.run.experiment}",
        explanation=(
            f"{len(points)} reported samples over {variable}, seed {outcome.run.seed}."
            + (" Some samples violate the claim." if violated else "")
            + " Numerical evidence, not a proof."
        ),
        epistemic_level=(
            EpistemicLevel.UNRESOLVED if violated else EpistemicLevel.NUMERICALLY_SUPPORTED
        ),
        series=(PlotSeries(label="value", points=tuple(sorted(points))),),
    )


def derivation_diagram(
    key: str,
    goal_node_id: UUID,
    proposals: Sequence[tuple[int, ProposalState]],
    lemmas: Sequence[str],
) -> VisualizationPublished:
    """The current state of the search for one goal as a diagram.

    Each proposal points to the goal and carries its state on the edge. Auxiliary lemmas stand
    on their own, since the proof of the goal must not use them. The same ``key`` gives the same
    ``visualization_id``, so a later state replaces the earlier one in the live view.
    """
    nodes = [DiagramNode(node_id="goal", label="Goal")]
    edges = []
    for number, state in proposals:
        node_id = f"proposal-{number}"
        nodes.append(DiagramNode(node_id=node_id, label=f"Proposal {number}"))
        edges.append(DiagramEdge(source=node_id, target="goal", label=state))
    for index, name in enumerate(lemmas):
        label = f"Lemma {name}"
        if len(label) > _LABEL:
            label = label[: _LABEL - 1] + "…"
        nodes.append(DiagramNode(node_id=f"lemma-{index}", label=label))
    return VisualizationPublished(
        visualization_id=uuid5(NAMESPACE_URL, f"visualization:{key}"),
        kind="diagram",
        title=f"Proof search, goal {str(goal_node_id)[:8]}",
        explanation=(
            f"Proposals: {len(proposals)}, rejected by the checker: "
            f"{sum(state == 'rejected' for _, state in proposals)}, auxiliary lemmas: "
            f"{len(lemmas)}. The state of the search, not a proof."
        ),
        epistemic_level=EpistemicLevel.UNRESOLVED,
        nodes=tuple(nodes),
        edges=tuple(edges),
    )


__all__ = [
    "EVENT_TYPE",
    "ProposalState",
    "calculation_equation",
    "derivation_diagram",
    "sample_plot",
]
