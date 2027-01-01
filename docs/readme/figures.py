"""Draw the measured results of three reports for the README.

All numbers are read from the report files of this repository. Run from the repository root:

    uv run --no-project --with figurekit==1.7.0 python docs/readme/figures.py
"""

import json
from pathlib import Path

import figkit
import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.container import BarContainer
from matplotlib.figure import Figure

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]
REPORTS = ROOT / "benchmarks" / "reports"
# Scripts per task of the plotted stage comparison.
CHECKS = 3

# Report file of each ablation variant and its label. The last one runs without a model.
VARIANTS = (
    ("full", "Full system"),
    ("without_graph", "Without graph"),
    ("llm_only", "Model only"),
    ("strategy_allocation", "Other allocation, 1st strategy"),
    ("symbolic_only", "Portfolio, no model"),
)


def read(path: Path) -> dict:
    """Return the content of one JSON report."""
    return json.loads(path.read_text(encoding="utf-8"))


def ablations() -> tuple[list[tuple[str, int, int]], str]:
    """Return label, solved and all samples of each variant, and what was run."""
    rows = []
    for name, label in VARIANTS:
        seeds = read(REPORTS / "ablations-m4" / f"{name}.json")["metrics"]["seeds"]
        # The report lists one time to proof for every solved sample.
        solved = sum(len(seed["report"]["times_to_proof_seconds"]) for seed in seeds)
        samples = sum(seed["report"]["samples"] for seed in seeds)
        rows.append((label, solved, samples))
    setup = read(REPORTS / "ablations-m4" / "full.json")["configuration"]
    model = setup["model"].split()[0]
    return rows, f"{len(setup['tasks'])} problems, {len(setup['seeds'])} runs each, {model}"


def retrieval() -> tuple[list[tuple[str, float]], str]:
    """Return label and recall@10 of each retrieval setup, and the size of the test."""
    report = read(ROOT / "docs" / "reference" / "retrieval-benchmark.json")

    def at_10(entries: list[dict], all_stages: bool) -> float:
        return next(
            entry["recall"]
            for entry in entries
            if entry["k"] == 10 and (not all_stages or "EXACT" in entry["stages"])
        )

    rows = [("No semantic search", at_10(report["baseline"], all_stages=False))]
    for model in report["models"]:
        name = model["model_id"].split("@")[0].removesuffix(":latest")
        rows.append((name, at_10(model["test"], all_stages=True)))
    size = f"{report['test_queries']} test queries against {report['corpus']:,} theorems"
    return rows, size


def stages() -> tuple[list[tuple[str, int | float, int | float]], int, str]:
    """Return label, lowest and highest count of solved test tasks, and the set of tasks."""
    report = read(REPORTS / "stage-comparison-m4" / "report.json")
    result = next(entry for entry in report["results"] if entry["checks"] == CHECKS)
    learned = [
        (label, min(result[key]), max(result[key]))
        for key, label in (("stage_3", "Offline RL, stage 3"), ("stage_1", "Supervised, stage 1"))
    ]
    fixed = [
        (label, result[key], result[key])
        for key, label in (
            ("frequency", "Tactic frequency"),
            ("fixed_choice", "Always grind, one script"),
            ("random", "Random choice"),
        )
    ]
    tasks = report["test"]["tasks"]
    scope = (
        f"{tasks} tasks that one of the {len(report['scripts'])} scripts solves, "
        f"{CHECKS} scripts per task"
    )
    return learned + fixed, tasks, scope


def counted(low: int | float, high: int | float) -> str:
    """Return the label of a value or of a range of values."""
    if low != high:
        return f"{low} to {high}"
    return f"{low:.1f}" if isinstance(low, float) else str(low)


def bars(
    ax: Axes, labels: list[str], values: list[float], colors: list[str], end: float
) -> BarContainer:
    """Draw horizontal bars from the top to the bottom, without an x axis."""
    container = ax.barh(range(len(values)), values, height=0.64, color=colors)
    ax.set_yticks(range(len(values)), labels)
    ax.tick_params(axis="y", length=0)
    ax.set_xlim(0, end)
    ax.set_xticks([])
    ax.invert_yaxis()
    for side in ("top", "right", "bottom"):
        ax.spines[side].set_visible(False)
    return container


def draw(theme: figkit.Theme) -> Figure:
    """Return the three results as bar charts, one below the other."""
    figure, (first, second, third) = plt.subplots(
        3, 1, figsize=(6.4, 6.4), gridspec_kw={"height_ratios": (5, 6, 5), "hspace": 0.75}
    )
    accent, plain = theme.series[0], theme.muted

    rows, suite = ablations()
    container = bars(
        first,
        [label for label, _, _ in rows],
        [solved for _, solved, _ in rows],
        [accent] * 4 + [plain],
        max(all_ for _, _, all_ in rows) * 1.2,
    )
    figkit.bar_labels(
        first, container, theme, labels=[f"{solved} of {all_}" for _, solved, all_ in rows]
    )
    figkit.title(first, "Elementary proofs solved", theme, subtitle=suite)

    found, size = retrieval()
    container = bars(
        second,
        [label for label, _ in found],
        [recall * 100 for _, recall in found],
        [plain] + [accent] * (len(found) - 1),
        max(recall for _, recall in found) * 122,
    )
    figkit.bar_labels(
        second, container, theme, labels=[f"{recall * 100:.1f} %" for _, recall in found]
    )
    figkit.title(second, "Premise recall@10", theme, subtitle=size)

    tasks, total, scope = stages()
    colors = [accent, accent, plain, plain, plain]
    container = bars(
        third,
        [label for label, _, _ in tasks],
        [low for _, low, _ in tasks],
        colors,
        total * 1.22,
    )
    # The range over five seeds continues the bar in a faded shade.
    third.barh(
        range(len(tasks)),
        [high - low for _, low, high in tasks],
        left=[low for _, low, _ in tasks],
        height=0.64,
        color=colors,
        alpha=0.45,
    )
    for index, (_, low, high) in enumerate(tasks):
        third.annotate(
            counted(low, high),
            (high, index),
            xytext=(3, 0),
            textcoords="offset points",
            va="center",
            fontfamily=theme.type.mono,
            fontsize=theme.type.annotation,
            color=theme.secondary,
        )
    figkit.title(third, "miniF2F test tasks solved", theme, subtitle=scope)
    return figure


if __name__ == "__main__":
    figkit.render(OUT, "results", draw, outputs=(figkit.SVG,))
