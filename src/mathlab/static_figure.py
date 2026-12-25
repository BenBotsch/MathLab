"""Static FigureKit drawings of plot visualizations (F-21.18; UI §11).

``visualization.published`` carries data, and the web view draws it interactively. The same data
is also drawn once with FigureKit as a fixed SVG per theme. Both files go into the artifact
store and the event references them by hash, so a replay shows the same file. The drawing depends
only on the payload and the locked library versions: rendering it twice gives the same bytes. Its
subtitle names the epistemic level, so that a copy taken out of context does not look like a
proof. A figure is an addition: if it cannot be drawn or stored, the plot is published without it.
"""

import asyncio
import logging
import tempfile
import threading
from importlib.metadata import version
from pathlib import Path

from mathlab.core.event_types import StaticFigure, VisualizationPublished
from mathlab.storage.artifacts import ArtifactStore

MEDIA_TYPE = "image/svg+xml"
_NAME = "visualization"
"""Fixed file name: FigureKit salts the SVG ids with it, so it must not depend on the run."""
_SIZE_INCHES = (6.4, 3.6)
_MARKERS = ("o", "s", "^")
"""Marker shapes by series, as in the web view, so series differ by more than colour."""
MATPLOTLIB_LOCK = threading.Lock()
"""matplotlib keeps its settings in process globals, so only one figure is drawn at a time."""

logger = logging.getLogger(__name__)


def _plain(text: str) -> str:
    """``text`` as plain matplotlib text: a ``$`` would start a formula."""
    return text.replace("$", r"\$")


def render_plot(plot: VisualizationPublished) -> tuple[bytes, bytes]:
    """Draw a plot visualization for the light and the dark theme.

    Args:
        plot: A visualization of kind ``plot``.

    Returns:
        The SVG files as ``(light, dark)``.

    Raises:
        ValueError: If the visualization is no plot, or FigureKit cannot fit or write its text.
    """
    if plot.kind != "plot":
        raise ValueError(f"only a plot has a static figure, not a {plot.kind}")
    # Imported here: matplotlib takes long to load and only drawing needs it.
    import figkit
    from matplotlib.figure import Figure

    def draw(theme: figkit.Theme) -> Figure:
        # A bare Figure needs no pyplot window backend and works in any thread.
        figure = Figure(figsize=_SIZE_INCHES)
        ax = figure.subplots()
        for index, series in enumerate(plot.series):
            ax.plot(
                [x for x, _ in series.points],
                [y for _, y in series.points],
                marker=_MARKERS[index % len(_MARKERS)],
                color=theme.series[index % len(theme.series)],
                label=_plain(series.label),
            )
        if len(plot.series) > 1:
            ax.legend()
        else:
            ax.set_ylabel(_plain(plot.series[0].label))
        figkit.grid(ax, "y")
        figkit.title(
            ax,
            _plain(plot.title),
            theme,
            subtitle=f"{plot.epistemic_level.value}, not a formal proof",
        )
        return figure

    with MATPLOTLIB_LOCK, tempfile.TemporaryDirectory(prefix="mathlab-figure-") as tmp:
        light, dark = figkit.render(
            Path(tmp), _NAME, draw, outputs=(figkit.SVG,), themes=(figkit.LIGHT, figkit.DARK)
        )
        return light.read_bytes(), dark.read_bytes()


async def with_static_figure(
    plot: VisualizationPublished, store: ArtifactStore
) -> VisualizationPublished:
    """Attach the stored drawings of ``plot``.

    Args:
        plot: A visualization of kind ``plot``.
        store: Artifact store that keeps the SVG files.

    Returns:
        ``plot`` with its ``figure`` references, or unchanged if drawing or storing failed.
    """
    try:
        # Drawing takes a noticeable time, so it must not stall the event loop.
        light, dark = await asyncio.to_thread(render_plot, plot)
        figure = StaticFigure(
            light=store.put(light, MEDIA_TYPE),
            dark=store.put(dark, MEDIA_TYPE),
            renderer=f"figurekit {version('figurekit')}",
        )
    except Exception:
        # The plot data is the result; a failing extra must not lose the agent's run.
        logger.warning(
            "static figure of visualization %s failed", plot.visualization_id, exc_info=True
        )
        return plot
    return plot.model_copy(update={"figure": figure})


__all__ = ["MEDIA_TYPE", "render_plot", "with_static_figure"]
