"""Evaluation and report of the experiment on failed proofs (F-25.12).

The unit is the task, as the plan says. Every measure is a ratio of sums over tasks: for a share per
task the numerator is the task's mean and the denominator 1, for compute per proof the tokens and
the proofs. One bootstrap draws the tasks once per replicate and applies it to all conditions, so
differences are paired. Only blocks with all five conditions count.
"""

import json
import math
import random
import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from mathlab.agents.tactic_generator import SYSTEM_PROMPT
from mathlab.benchmarks.ablations import used_calls
from mathlab.benchmarks.failed_proofs_experiment import (
    CONDITION_NAMES,
    Budget,
    Cell,
    ExperimentConfig,
    Selection,
    load_budget,
    load_memory,
    load_selection,
    main_blocks,
    stored,
)
from mathlab.benchmarks.failed_proofs_pilot import MAX_REPEATS, write_atomic
from mathlab.knowledge.experience_memory import dead_end_signature

REPLICATES = 10_000
PRIMARY = ("both", "successes")
SECONDARY = (
    ("none", "resample"),
    ("successes", "none"),
    ("failures", "none"),
    ("both", "none"),
    ("failures", "successes"),
    ("both", "resample"),
)
"""Their p-values are corrected after Holm."""

Values = Callable[[Sequence[Cell], frozenset[tuple[str, ...]]], tuple[float, float]]
"""Numerator and denominator of one task under one condition."""


def _share(value: Callable[[Cell], float]) -> Values:
    return lambda cells, memory: (statistics.fmean(map(value, cells)), 1.0)


def _pass_at(k: int) -> Values:
    return _share(lambda c: any(p.accepted for p in c.proposals[:k]))


def _per_proof(value: Callable[[Cell], float]) -> Values:
    return lambda cells, memory: (sum(map(value, cells)), sum(c.solved for c in cells))


def _dead_ends(cells: Sequence[Cell], memory: frozenset[tuple[str, ...]]) -> tuple[float, float]:
    repeated = rejected = 0
    for cell in cells:
        seen = set(memory)
        for proposal in cell.proposals:
            if proposal.message is None:
                continue
            signature = dead_end_signature(proposal.proof, proposal.message)
            rejected += 1
            repeated += signature in seen
            seen.add(signature)
    return repeated, rejected


def _recovery(cells: Sequence[Cell], memory: frozenset[tuple[str, ...]]) -> tuple[float, float]:
    failed = [c for c in cells if c.proposals and not c.proposals[0].accepted]
    return sum(c.solved for c in failed), len(failed)


@dataclass(frozen=True)
class Measure:
    name: str
    values: Values
    percent: bool = False
    per_proof: bool = False
    """Without a proof the value is infinite, not unknown."""


MEASURES = (
    Measure("Lösungsquote", _share(lambda c: c.solved), percent=True),
    Measure("Pass@1", _pass_at(1), percent=True),
    Measure("Pass@2", _pass_at(2), percent=True),
    Measure("Pass@4", _pass_at(4), percent=True),
    Measure("Tokens je Beweis", _per_proof(lambda c: c.tokens), per_proof=True),
    Measure("Modellaufrufe je Beweis", _per_proof(lambda c: len(c.calls)), per_proof=True),
    Measure("Laufzeit je Beweis (s)", _per_proof(lambda c: c.runtime_seconds), per_proof=True),
    Measure("Lean-Zeit je Beweis (s)", _per_proof(lambda c: c.lean_seconds), per_proof=True),
    Measure("Wiederholte Sackgassen", _dead_ends, percent=True),
    Measure("Correct Recovery Rate", _recovery, percent=True),
)


@dataclass(frozen=True)
class Estimate:
    value: float
    low: float
    high: float


@dataclass(frozen=True)
class Evaluation:
    tasks: tuple[str, ...]
    blocks: int
    estimates: dict[str, dict[str, Estimate]]
    """Measure, then condition."""
    differences: dict[str, dict[tuple[str, str], Estimate]]
    p_values: dict[tuple[str, str], float]
    """Of the solve rate: primary as tested, secondary after Holm."""

    @property
    def supported(self) -> bool:
        """The hypothesis: the interval of ``both`` minus ``successes`` lies above zero."""
        return self.differences["Lösungsquote"][PRIMARY].low > 0


def _ratio(numerator: float, denominator: float, per_proof: bool) -> float:
    if denominator:
        return numerator / denominator
    return math.inf if per_proof else math.nan


def _statistic(
    per_task: Sequence[tuple[float, float]], per_proof: bool
) -> Callable[[Sequence[int]], float]:
    """The ratio of sums over the tasks at the drawn indices."""
    numerators = [n for n, _ in per_task]
    denominators = [d for _, d in per_task]
    return lambda indices: _ratio(
        sum(map(numerators.__getitem__, indices)),
        sum(map(denominators.__getitem__, indices)),
        per_proof,
    )


def _interval(value: float, draws: Sequence[float]) -> Estimate:
    """The 95 % percentile interval; an undefined draw leaves it open on both sides."""
    lows = sorted(-math.inf if math.isnan(d) else d for d in draws)
    highs = sorted(math.inf if math.isnan(d) else d for d in draws)
    last = len(draws) - 1
    return Estimate(value, lows[math.floor(0.025 * last)], highs[math.ceil(0.975 * last)])


def permutation_p(differences: Sequence[float], seed: int, replicates: int = REPLICATES) -> float:
    """Two-sided p of a mean difference of zero, by swapping signs at random."""
    rng = random.Random(seed)
    observed = abs(sum(differences)) - 1e-12
    extreme = sum(
        abs(sum(d if rng.getrandbits(1) else -d for d in differences)) >= observed
        for _ in range(replicates)
    )
    return (1 + extreme) / (1 + replicates)


def holm(p_values: Mapping[tuple[str, str], float]) -> dict[tuple[str, str], float]:
    ordered = sorted(p_values, key=p_values.__getitem__)
    adjusted, highest = {}, 0.0
    for rank, key in enumerate(ordered):
        highest = max(highest, min(1.0, (len(ordered) - rank) * p_values[key]))
        adjusted[key] = highest
    return adjusted


def complete_blocks(cells: Sequence[Cell]) -> tuple[Cell, ...]:
    found: dict[tuple[str, int], set[str]] = {}
    for cell in cells:
        found.setdefault((cell.task, cell.rep), set()).add(cell.condition)
    return tuple(c for c in cells if found[c.task, c.rep] == set(CONDITION_NAMES))


def evaluate(
    cells: Sequence[Cell],
    memory: frozenset[tuple[str, ...]],
    *,
    seed: int,
    replicates: int = REPLICATES,
) -> Evaluation:
    """All measures of the complete blocks with their paired intervals.

    Raises:
        ValueError: No block is complete.
    """
    cells = complete_blocks(cells)
    if not cells:
        raise ValueError("no block is complete")
    tasks = sorted({c.task for c in cells})
    grouped: dict[tuple[str, str], list[Cell]] = {}
    for cell in sorted(cells, key=lambda c: c.key):
        grouped.setdefault((cell.condition, cell.task), []).append(cell)
    rng = random.Random(seed)
    draws = [rng.choices(range(len(tasks)), k=len(tasks)) for _ in range(replicates)]
    everyone = range(len(tasks))
    pairs = (PRIMARY, *SECONDARY)
    estimates: dict[str, dict[str, Estimate]] = {}
    differences: dict[str, dict[tuple[str, str], Estimate]] = {}
    for measure in MEASURES:
        values: dict[str, float] = {}
        replicated: dict[str, list[float]] = {}
        for condition in CONDITION_NAMES:
            per_task = [measure.values(grouped[condition, t], memory) for t in tasks]

            statistic = _statistic(per_task, measure.per_proof)
            values[condition] = statistic(everyone)
            replicated[condition] = [statistic(d) for d in draws]
        estimates[measure.name] = {c: _interval(values[c], replicated[c]) for c in CONDITION_NAMES}
        differences[measure.name] = {
            (a, b): _interval(
                values[a] - values[b],
                [x - y for x, y in zip(replicated[a], replicated[b], strict=True)],
            )
            for a, b in pairs
        }

    def solve_differences(a: str, b: str) -> list[float]:
        solved = MEASURES[0].values
        return [solved(grouped[a, t], memory)[0] - solved(grouped[b, t], memory)[0] for t in tasks]

    p_values = holm({p: permutation_p(solve_differences(*p), seed, replicates) for p in SECONDARY})
    p_values[PRIMARY] = permutation_p(solve_differences(*PRIMARY), seed, replicates)
    return Evaluation(
        tasks=tuple(tasks),
        blocks=len({(c.task, c.rep) for c in cells}),
        estimates=estimates,
        differences=differences,
        p_values=p_values,
    )


def _number(value: float, percent: bool, sign: bool = False) -> str:
    if math.isnan(value):
        return "—"
    if math.isinf(value):
        return "∞" if value > 0 else "-∞"
    scaled = value * 100 if percent else value
    text = f"{scaled:{'+' if sign else ''}.1f}".replace(".", ",")
    return f"{text} %" if percent and not sign else text


def _estimate(e: Estimate, percent: bool, sign: bool = False) -> str:
    value, low, high = (_number(v, percent, sign) for v in (e.value, e.low, e.high))
    return f"{value} [{low}; {high}]"


def _config_of(work: Path) -> ExperimentConfig:
    settings = json.loads((work / "main" / "settings.json").read_text(encoding="utf-8"))
    return ExperimentConfig.model_validate(settings["config"])


def _errors(work: Path, phase: str) -> dict[str, list[str]]:
    path = work / phase / "failures.json"
    found: dict[str, list[str]] = (
        json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    )
    return found


def _lost(work: Path, task: str, rep: int) -> bool:
    """Whether a cell of the block failed for good."""
    return any(
        f"{task}--{name}--{rep}" in _errors(work, "main")
        and len(_errors(work, "main")[f"{task}--{name}--{rep}"]) > MAX_REPEATS
        for name in CONDITION_NAMES
    )


def _missing_blocks(work: Path, selection: Selection, cells: Sequence[Cell]) -> list[str]:
    """Each block that does not count, with the reason."""
    done = {(c.task, c.rep) for c in cells}
    errors = _errors(work, "main")
    lines = []
    for task, rep, names in sorted(main_blocks(_config_of(work), selection)):
        if (task, rep) in done:
            continue
        failed = [
            f"{key}: {errors[key][-1][:200]}"
            for key in (f"{task}--{name}--{rep}" for name in names)
            if len(errors.get(key, ())) > MAX_REPEATS
        ]
        reason = "; ".join(failed) if failed else "nicht gelaufen"
        lines.append(f"  - `{task}`, Wiederholung {rep}: {reason}")
    return lines


def _runs(work: Path) -> list[str]:
    path = work / "runs.jsonl"
    records = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    found: dict[tuple[str, str], dict[str, str | None]] = {}
    for line in records:
        record = json.loads(line)
        found.setdefault((record["phase"], record["started_at"]), {}).update(record)
    lines = []
    for r in found.values():
        started = f"  - `{r['phase']}` ab {str(r['started_at'])[:16]} UTC, Commit `{r['commit']}`, "
        if "finished_at" not in r:
            lines.append(started + "ohne aufgezeichnetes Ende")
            continue
        outcome = "vollständig" if r["stopped"] is None else f"beendet: {r['stopped']}"
        lines.append(f"{started}bis {str(r['finished_at'])[:16]}, {outcome}")
    return lines


def _phases(work: Path) -> list[str]:
    lines = []
    for phase in ("experience", "preselect", "main"):
        folder = work / phase
        failures = folder / "failures.json"
        found = json.loads(failures.read_text(encoding="utf-8")) if failures.exists() else {}
        lines.append(
            f"- `{phase}`: {used_calls(folder / 'model_calls.txt')} Modellaufrufe, "
            f"{len(stored(work, phase))} Versuche, "
            f"{sum(map(len, found.values()))} technische Fehler"
            + (f" ({', '.join(sorted(found))})" if found else "")
        )
    return lines


def markdown(
    work: Path,
    cells: Sequence[Cell],
    result: Evaluation,
    budget: Budget,
    selection: Selection,
    memory_hash: str,
    created: datetime,
) -> str:
    """The report (German prose, as all documentation)."""
    settings = json.loads((work / "main" / "settings.json").read_text(encoding="utf-8"))
    rates = result.differences["Lösungsquote"]
    primary = rates[PRIMARY]
    verdict = (
        "Die Hypothese ist gestützt: Das Intervall liegt über null."
        if result.supported
        else "Die Hypothese ist nicht gestützt: Das Intervall liegt nicht über null."
    )
    if rates["both", "resample"].low <= 0:
        verdict += (
            " `both` liegt nicht nachweisbar über `resample`: "
            f"{_estimate(rates['both', 'resample'], True, True)} Punkte."
        )
    header = "| Messgröße | " + " | ".join(f"`{c}`" for c in CONDITION_NAMES) + " |"
    lines = [
        "# Versuch zu Beitrag A, Learning from Failed Proofs",
        "",
        f"Erzeugt am {created:%Y-%m-%d} mit "
        "`python -m mathlab.benchmarks.failed_proofs_experiment report`. Frage, Bedingungen und "
        "Auswertung stehen im "
        "[Versuchsplan](../../../docs/reference/experiment-failed-proofs.md).",
        "",
        "## Ergebnis",
        "",
        f"`both` gegen `successes`: {_estimate(primary, True, True)} Punkte, "
        f"p = {result.p_values[PRIMARY]:.4f}. {verdict}",
        "",
        f"Grundlage sind {result.blocks} vollständige Blöcke zu {len(result.tasks)} Aufgaben. "
        "Werte mit 95-%-Intervall aus einem gepaarten Bootstrap über Aufgaben.",
        "",
        "## Messgrößen",
        "",
        header,
        "| --- |" + " --- |" * len(CONDITION_NAMES),
        *(
            f"| {m.name} | "
            + " | ".join(_estimate(result.estimates[m.name][c], m.percent) for c in CONDITION_NAMES)
            + " |"
            for m in MEASURES
        ),
        "",
        "## Differenzen",
        "",
        "Bei Anteilen in Prozentpunkten. Die p-Werte gelten für die Lösungsquote, die der "
        "Nebenvergleiche sind nach Holm korrigiert. Alle übrigen Werte sind explorativ.",
        "",
        "| Messgröße | " + " | ".join(f"`{a}` - `{b}`" for a, b in (PRIMARY, *SECONDARY)) + " |",
        "| --- |" + " --- |" * (1 + len(SECONDARY)),
        *(
            f"| {m.name} | "
            + " | ".join(
                _estimate(result.differences[m.name][p], m.percent, True)
                for p in (PRIMARY, *SECONDARY)
            )
            + " |"
            for m in MEASURES
        ),
        "| p (Lösungsquote) | "
        + " | ".join(f"{result.p_values[p]:.4f}" for p in (PRIMARY, *SECONDARY))
        + " |",
        "",
        "## Verbrauch und Gedächtnis",
        "",
        header.replace("Messgröße", ""),
        "| --- |" + " --- |" * len(CONDITION_NAMES),
    ]
    by_condition = {c: [x for x in cells if x.condition == c] for c in CONDITION_NAMES}
    rows: list[tuple[str, Callable[[list[Cell]], str]]] = [
        ("Versuche", lambda g: str(len(g))),
        (
            "Gemeldete Tokens, Ein- und Ausgabe",
            lambda g: str(
                sum((call.input_tokens or 0) + call.output_tokens for c in g for call in c.calls)
            ),
        ),
        (
            "Sicherheitsgrenze erreicht",
            lambda g: str(sum(not c.solved and len(c.calls) >= budget.cap for c in g)),
        ),
        (
            "Gezeigte Einträge je Versuch",
            lambda g: f"{statistics.fmean(len(c.shown) for c in g):.2f}",
        ),
        (
            "Ähnlichkeit der Einträge, Median",
            lambda g: (
                f"{statistics.median(s):.3f}"
                if (s := [e.similarity for c in g for e in c.shown])
                else "—"
            ),
        ),
    ]
    lines += [
        f"| {name} | " + " | ".join(row(by_condition[c]) for c in CONDITION_NAMES) + " |"
        for name, row in rows
    ]
    planned = sum(selection.reps.values())
    lines += [
        "",
        "## Protokoll",
        "",
        f"- Konfiguration: `{json.dumps(settings['config'], sort_keys=True)}`",
        f"- Budget je Versuch: {budget.tokens} Tokens, höchstens {budget.cap} Aufrufe. Ein "
        f"Vorschlag der Vorauswahl auf den ausgewählten Aufgaben brauchte im Median "
        f"{budget.call_tokens} Tokens.",
        f"- Zählregel: `{settings['count_rule']}`, dazu die gemeldeten Ausgabetokens.",
        f"- Gedächtnis: `{memory_hash}`",
        f"- Prompt: `{settings['prompt'][0]}`, Hash des Systemprompts "
        f"`sha256:{settings['prompt'][1]}`",
        f"- Hash der Liste aller Zellen in ihrer Reihenfolge: `sha256:{settings['jobs']}`",
        f"- Zeitlimit je Lean-Prüfung: {settings['lean_timeout_seconds']:.0f} s, ohne "
        "Verifikations-Cache, Modus `BLIND_REDISCOVERY`.",
        *(f"- {name}: `{value}`" for name, value in settings["fingerprint"].items()),
        *_phases(work),
        f"- Blöcke: {result.blocks} von {planned} vollständig. Unvollständige Blöcke zählen nicht.",
        *_missing_blocks(work, selection, cells),
        f"- Vom Fingerprint-Parser nicht lesbare Aussagen in `test`: {selection.compared_by_text}.",
        f"- Ausgeschlossene Aufgaben: {len(selection.excluded)}",
        *(f"  - `{task}`: {reason}" for task, reason in sorted(selection.excluded.items())),
        "- Läufe:",
    ]
    lines += _runs(work)
    lines += [
        "- Jeder Versuch aller Phasen mit Vorschlägen, Lean-Antwort, Tokens, Laufzeit und "
        "gezeigten Einträgen steht in [cells.json](cells.json).",
        "",
        "## Prompt",
        "",
        "```text",
        SYSTEM_PROMPT.strip(),
        "```",
        "",
    ]
    return "\n".join(lines)


def write_report(
    work: Path,
    output: Path,
    created: datetime,
    replicates: int = REPLICATES,
    *,
    ended_early: bool = False,
) -> None:
    """``README.md`` and ``cells.json`` from the attempts stored in ``work``.

    Raises:
        ValueError: A phase is missing, no block is complete, or blocks are open and the run was
            not declared ended: nobody compares the conditions before the end.
    """
    budget, selection = load_budget(work), load_selection(work)
    frozen = load_memory(work)
    memory = frozenset(e.dead_end for e in frozen.entries if e.dead_end is not None)
    cells = complete_blocks(stored(work, "main"))
    done = {(c.task, c.rep) for c in cells}
    open_blocks = [
        f"{task}--{rep}"
        for task, rep, _ in main_blocks(_config_of(work), selection)
        if (task, rep) not in done and not _lost(work, task, rep)
    ]
    if open_blocks and not ended_early:
        raise ValueError(
            f"{len(open_blocks)} blocks of the main run are open; pass ended_early only once "
            "the run will not be continued"
        )
    result = evaluate(cells, memory, seed=_config_of(work).seed, replicates=replicates)
    text = markdown(work, cells, result, budget, selection, frozen.content_hash, created)
    output.mkdir(parents=True, exist_ok=True)
    rows = {
        phase: [c.model_dump(mode="json") for c in stored(work, phase)]
        for phase in ("experience", "preselect", "main")
    }
    write_atomic(output / "cells.json", json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
    write_atomic(output / "README.md", text)


__all__ = [
    "MEASURES",
    "PRIMARY",
    "SECONDARY",
    "Estimate",
    "Evaluation",
    "Measure",
    "complete_blocks",
    "evaluate",
    "holm",
    "markdown",
    "permutation_p",
    "write_report",
]
