"""Visualization payloads of the computation agents (F-21.19; UI §11.1).

The symbolic and the numerical agent publish their intermediate results as
``visualization.published`` so that the live view shows them while the run goes on. The payloads
carry data, not images, and the epistemic level of the result they show: a symbolic derivation
is ``SYMBOLICALLY_DERIVED``, numerical samples are ``NUMERICALLY_SUPPORTED``, and samples of a
violated claim stay ``UNRESOLVED``. Nothing here can reach a checked level.
"""

import math
from uuid import NAMESPACE_URL, uuid5

from mathlab.core.event_types import (
    PlotSeries,
    SymbolicCalculationCompleted,
    VisualizationPublished,
)
from mathlab.core.levels import EpistemicLevel
from mathlab.simulation import SimulationOutcome

EVENT_TYPE = "visualization.published"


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


__all__ = ["EVENT_TYPE", "calculation_equation", "sample_plot"]
