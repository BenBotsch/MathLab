"""Static FigureKit drawings of plot visualizations (F-21.18)."""

import asyncio
import logging
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from mathlab.agents.counterexample_generator import CounterexampleAgent
from mathlab.agents.experimental_agent import ExperimentalAgent
from mathlab.core.event_types import (
    PlotSeries,
    StaticFigure,
    VisualizationPublished,
)
from mathlab.core.levels import EpistemicLevel
from mathlab.engines.smt_engine import SmtStatus
from mathlab.static_figure import render_plot, with_static_figure
from mathlab.storage.artifacts import FileSystemArtifactStore, artifact_ref
from test_computation_agents import (
    PROBLEM,
    SAMPLE,
    FakeNumeric,
    FakeSmt,
    conjecture,
    execute,
    rows,
)
from test_orchestrator import NOW


def plot(*series: PlotSeries, title: str = "Samples of sample") -> VisualizationPublished:
    return VisualizationPublished(
        visualization_id=UUID(int=1),
        kind="plot",
        title=title,
        epistemic_level=EpistemicLevel.NUMERICALLY_SUPPORTED,
        series=series or (PlotSeries(label="value", points=((0.0, 0.0), (0.5, 0.25), (1.0, 1.0))),),
    )


def equation() -> VisualizationPublished:
    return VisualizationPublished(
        visualization_id=UUID(int=2),
        kind="equation",
        title="Identity",
        epistemic_level=EpistemicLevel.SYMBOLICALLY_DERIVED,
        equation="x = x",
    )


# --- drawing -------------------------------------------------------------------------------------


def test_a_plot_is_drawn_for_the_light_and_the_dark_theme() -> None:
    light, dark = render_plot(plot())
    assert light != dark
    for svg in (light, dark):
        text = svg.decode()
        assert "<svg" in text and "\r" not in text
        # Text is drawn as paths; matplotlib names it in a comment.
        assert "<!-- Samples of sample -->" in text
        assert "<!-- NUMERICALLY_SUPPORTED, not a formal proof -->" in text
        assert "<dc:date>" not in text


def test_drawing_twice_gives_the_same_bytes() -> None:
    assert render_plot(plot()) == render_plot(plot())


def test_another_process_draws_the_same_bytes(tmp_path: Path) -> None:
    """A replay runs in another process than the one that published the event."""
    payload = tmp_path / "plot.json"
    payload.write_text(plot().model_dump_json(), encoding="utf-8")
    script = (
        "import sys\n"
        "from pathlib import Path\n"
        "from mathlab.core.event_types import VisualizationPublished\n"
        "from mathlab.static_figure import render_plot\n"
        "from mathlab.storage.artifacts import artifact_ref\n"
        "text = Path(sys.argv[1]).read_text(encoding='utf-8')\n"
        "for svg in render_plot(VisualizationPublished.model_validate_json(text)):\n"
        "    print(artifact_ref(svg))\n"
    )
    out = subprocess.run(
        [sys.executable, "-c", script, str(payload)],
        check=True,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert out.stdout.split() == [artifact_ref(svg) for svg in render_plot(plot())]


def test_several_series_get_a_legend_and_formula_signs_stay_text() -> None:
    light, _ = render_plot(
        plot(
            PlotSeries(label="cost $", points=((0.0, 1.0),)),
            PlotSeries(label="flat", points=((0.0, 2.0), (1.0, 2.0))),
            title="Cost in $ and $",
        )
    )
    text = light.decode()
    assert "<!-- cost $ -->" in text and "<!-- flat -->" in text
    assert "<!-- Cost in $ and $ -->" in text


def test_only_a_plot_is_drawn() -> None:
    with pytest.raises(ValueError, match="only a plot"):
        render_plot(equation())


# --- storing -------------------------------------------------------------------------------------


def test_the_drawings_are_stored_and_referenced_by_hash(tmp_path: Path) -> None:
    store = FileSystemArtifactStore(tmp_path)
    published = asyncio.run(with_static_figure(plot(), store))
    assert published.figure is not None
    light, dark = render_plot(plot())
    assert store.get(published.figure.light) == light
    assert store.get(published.figure.dark) == dark
    assert published.figure.renderer == f"figurekit {version('figurekit')}"
    assert published == asyncio.run(with_static_figure(plot(), store))
    # The payload with references is a valid event payload.
    assert VisualizationPublished.model_validate_json(published.model_dump_json()) == published


def test_a_plot_that_cannot_be_drawn_is_published_without_a_figure(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    # No font of FigureKit has this character, so drawing fails.
    unwritable = plot(title="漢")
    with caplog.at_level(logging.WARNING, logger="mathlab.static_figure"):
        published = asyncio.run(with_static_figure(unwritable, FileSystemArtifactStore(tmp_path)))
    assert published == unwritable
    assert "static figure of visualization" in caplog.text


def test_only_a_plot_may_reference_a_figure() -> None:
    ref = f"sha256:{'0' * 64}"
    figure = StaticFigure(light=ref, dark=ref, renderer="figurekit 1.7.0")
    with pytest.raises(ValidationError, match="only a plot"):
        VisualizationPublished.model_validate({**dict(equation()), "figure": figure})
    with pytest.raises(ValidationError):
        StaticFigure(light="", dark=ref, renderer="figurekit 1.7.0")


# --- events --------------------------------------------------------------------------------------


def run_experiment(store: FileSystemArtifactStore) -> dict[str, Any]:
    summary = {"samples": rows(0.5, 0.7), "count": 100, "violations": 0, "counterexamples": []}
    agent = ExperimentalAgent(FakeNumeric(summary), clock=lambda: NOW, store=store)
    sink = execute(agent, kind="simulation", problem_id=PROBLEM, spec=SAMPLE)
    [published] = sink.of("visualization.published")
    return published


def test_the_event_of_a_run_holds_the_figure_hashes(tmp_path: Path) -> None:
    store = FileSystemArtifactStore(tmp_path)
    figure = run_experiment(store)["figure"]
    assert b"<svg" in store.get(figure["light"])
    assert b"<svg" in store.get(figure["dark"])
    # A second run draws its own event but the same two files.
    assert run_experiment(store)["figure"] == figure


def test_the_counterexample_agent_attaches_figures_too(tmp_path: Path) -> None:
    store = FileSystemArtifactStore(tmp_path)
    agent = CounterexampleAgent(
        FakeSmt(SmtStatus.UNKNOWN),
        FakeNumeric({"samples": rows(0.5, 0.7), "counterexamples": []}),
        clock=lambda: NOW,
        store=store,
    )
    sink = execute(agent, problem_id=PROBLEM, conjecture=conjecture("x**2 >= 0"))
    [published] = sink.of("visualization.published")
    assert store.exists(published["figure"]["light"])
    assert store.exists(published["figure"]["dark"])
