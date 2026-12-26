"""Checks ``verified_progress`` against search histories (F-09.07).

Two sources, reported apart:

* Generated searches: the AND-OR problems of :mod:`mathlab.benchmarks.tree_search_comparison`,
  searched by the real ``SearchSession``. Their solution is known, no checker runs.
* Recorded runs: event envelopes of real runs, one JSON object per line (``--recorded``).

Every history is replayed and measured right before and right after each verdict, so a net rise
between two verdicts shows. The report counts broken promises of the metric: a rise without a
checker verdict, a value of 1 without a checked target, a checked target without the value 1. A
target is checked by a verified step at a root or by ``proof.completed``. A search that is solved
through subgoals has neither, because nothing checked the composed proof. The report then asks
whether the value means anything: among searches unsolved after ``AT`` expansions, how often does a
search solved within the budget have a higher value than one that is not (AUC, 0.5 is chance)?
The same is asked of two naive measures, the verified steps per goal and the number of open
goals, that is of goals neither expanded nor given up.

Run ``python -m mathlab.benchmarks.verified_progress_validation --out <directory>``.
"""

import argparse
from collections.abc import Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from functools import partial
from itertools import groupby
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mathlab.benchmarks.tree_search_comparison import CONDITIONS, METHODS, problem_seeds, solve
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import Payload
from mathlab.proofs.verified_progress import LEVEL_WEIGHT, VerifiedProgress

PROBLEMS = 200
BUDGET = 30
AT = 10
WEIGHTS = (0.25, LEVEL_WEIGHT, 0.75)
WORKERS = 6
VERDICTS = frozenset({"proof.step.verified", "lemma.verified", "proof.completed"})
_RUN = UUID(int=1, version=4)
_TIME = datetime(2026, 1, 1, tzinfo=UTC)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class History(_Frozen):
    """What the replay of one history showed."""

    events: int
    solved: bool
    proven: bool
    """The checker confirmed a target."""
    final: float
    raised_without_verdict: int
    one_without_proof: int
    """Measurements of 1 before a target was checked."""
    at: dict[str, float] | None
    """Measures after ``AT`` expansions; ``None`` if it was solved or over by then."""


class Group(_Frozen):
    condition: str
    method: str
    histories: int
    solved: int
    compared: int
    """Histories still unsolved after ``AT`` expansions."""
    compared_solved: int
    auc: dict[str, float | None]


class Recorded(_Frozen):
    runs: int
    events: int
    solved: int
    with_subgoals: int
    raised_without_verdict: int
    one_without_proof: int
    proof_without_one: int


class Report(_Frozen):
    problems: int
    budget: int
    at: int
    level_weight: float
    histories: int
    events: int
    solved: int
    proven: int
    """Histories in which the checker confirmed a target."""
    raised_without_verdict: int
    one_without_proof: int
    proof_without_one: int
    groups: tuple[Group, ...]
    recorded: Recorded | None


def replay(events: Iterable[EventEnvelope], solved: bool) -> History:
    """Replay one history and measure it. ``solved`` says how the search ended."""
    history = list(events)
    progress = VerifiedProgress()
    value, raised, early = 0.0, 0, 0
    goals: set[object] = set()
    roots: set[object] = set()
    expanded: set[object] = set()
    given_up: set[object] = set()
    at_root: set[object] = set()
    verified, proven = 0, False
    at: dict[str, float] | None = None
    for index, event in enumerate(history):
        if event.type == "proof.expansion.created":
            goal = event.payload["goal_node_id"]
            if goal not in expanded and len(expanded) == AT and at is None:
                # The expansion number AT is complete once the next goal is taken.
                open_goals = len(goals - expanded - given_up)
                at = _measures(progress, len(goals), verified, open_goals)
            expanded.add(goal)
            if goal in roots:
                at_root.add(event.payload.get("step_id"))
        elif event.type == "proof.goal.created":
            goals.add(event.payload["proof_node_id"])
            if event.payload.get("parent_node_id") is None:
                roots.add(event.payload["proof_node_id"])
        elif event.type == "proof.goal.abandoned":
            given_up.add(event.payload["proof_node_id"])
        elif event.type == "proof.step.proposed" and str(event.proof_node_id) in roots:
            at_root.add(event.payload["step_id"])
        elif event.type == "proof.step.verified":
            verified += 1
            proven = proven or event.payload["step_id"] in at_root
        elif event.type == "proof.completed":
            proven = True
        verdict = event.type in VERDICTS
        if verdict:
            before = progress.value()
            raised += before > value
            value = before
        progress.apply(event)
        if verdict or index == len(history) - 1:
            new = progress.value()
            raised += new > value and not verdict
            early += new == 1.0 and not proven
            value = new
    return History(
        events=len(history),
        solved=solved,
        proven=proven,
        final=value,
        raised_without_verdict=raised,
        one_without_proof=early,
        at=at,
    )


def _measures(
    progress: VerifiedProgress, goals: int, verified: int, open_goals: int
) -> dict[str, float]:
    return {
        **{f"weight {w}": progress.value(w) for w in WEIGHTS},
        "verified per goal": verified / goals,
        "fewer open goals": float(-open_goals),
    }


def auc(positive: Sequence[float], negative: Sequence[float]) -> float | None:
    """Share of pairs ranked correctly, ties count half; ``None`` without both kinds."""
    if not positive or not negative:
        return None
    won = sum((p > n) + 0.5 * (p == n) for p in positive for n in negative)
    return round(won / (len(positive) * len(negative)), 3)


def _generated(seed: int, method: str, condition: int) -> History:
    events: list[EventEnvelope] = []

    def emit(type_: str, payload: Payload) -> None:
        events.append(
            EventEnvelope(
                event_id=UUID(int=len(events) + 1, version=4),
                sequence=len(events) + 1,
                timestamp=_TIME,
                type=type_,
                schema_version=1,
                run_id=_RUN,
                trace_id=_RUN,
                payload=payload.model_dump(mode="json"),
            )
        )

    steps = solve(seed, method, CONDITIONS[condition], BUDGET, emit=emit)
    return replay(events, steps is not None)


def _group(condition: str, method: str, histories: Sequence[History]) -> Group:
    compared = [(h.solved, h.at) for h in histories if h.at is not None]
    names = compared[0][1] if compared else {}
    return Group(
        condition=condition,
        method=method,
        histories=len(histories),
        solved=sum(h.solved for h in histories),
        compared=len(compared),
        compared_solved=sum(solved for solved, _ in compared),
        auc={
            name: auc(
                [at[name] for solved, at in compared if solved],
                [at[name] for solved, at in compared if not solved],
            )
            for name in names
        },
    )


def recorded_runs(events: Iterable[EventEnvelope]) -> Recorded:
    """The same promises for real runs; ``proof.completed`` says whether a run has a proof."""
    ordered = sorted(events, key=lambda e: (str(e.run_id), e.sequence))
    runs = [list(run) for _, run in groupby(ordered, key=lambda e: e.run_id)]
    histories = [replay(run, any(e.type == "proof.completed" for e in run)) for run in runs]
    return Recorded(
        runs=len(runs),
        events=len(ordered),
        solved=sum(h.solved for h in histories),
        with_subgoals=sum(
            any(e.type == "proof.goal.created" and e.payload.get("parent_node_id") for e in run)
            for run in runs
        ),
        raised_without_verdict=sum(h.raised_without_verdict for h in histories),
        one_without_proof=sum(h.one_without_proof for h in histories),
        proof_without_one=sum(h.proven and h.final != 1.0 for h in histories),
    )


def validate(problems: int = PROBLEMS, recorded: Iterable[EventEnvelope] = ()) -> Report:
    seeds = problem_seeds(problems)
    groups: list[Group] = []
    everything: list[History] = []
    with ProcessPoolExecutor(max_workers=WORKERS) as pool:
        for index, condition in enumerate(CONDITIONS):
            for method in METHODS:
                run = partial(_generated, method=method, condition=index)
                histories = list(pool.map(run, seeds, chunksize=10))
                groups.append(_group(condition.name, method, histories))
                everything += histories
    real = tuple(recorded)
    return Report(
        problems=problems,
        budget=BUDGET,
        at=AT,
        level_weight=LEVEL_WEIGHT,
        histories=len(everything),
        events=sum(h.events for h in everything),
        solved=sum(h.solved for h in everything),
        proven=sum(h.proven for h in everything),
        raised_without_verdict=sum(h.raised_without_verdict for h in everything),
        one_without_proof=sum(h.one_without_proof for h in everything),
        proof_without_one=sum(h.proven and h.final != 1.0 for h in everything),
        groups=tuple(groups),
        recorded=recorded_runs(real) if real else None,
    )


def markdown(report: Report) -> str:
    names = list(next((g.auc for g in report.groups if g.auc), {}))
    lines = [
        "| Bedingung | Verfahren | offen | später gelöst | " + " | ".join(names) + " |",
        "| --- | --- | ---: | ---: |" + " ---: |" * len(names),
    ]
    for g in report.groups:
        cells = ["-" if (v := g.auc.get(n)) is None else f"{v:.3f}" for n in names]
        lines.append(
            f"| {g.condition} | {g.method} | {g.compared} | {g.compared_solved} | "
            + " | ".join(cells)
            + " |"
        )
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--problems", type=int, default=PROBLEMS)
    parser.add_argument("--recorded", type=Path, help="event envelopes, one JSON object per line")
    args = parser.parse_args(argv)
    recorded: list[EventEnvelope] = []
    if args.recorded is not None:
        lines = args.recorded.read_text("utf-8").splitlines()
        recorded = [EventEnvelope.model_validate_json(line) for line in lines if line]
    report = validate(args.problems, recorded)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "report.json").write_text(report.model_dump_json(indent=2) + "\n", "utf-8")
    (args.out / "table.md").write_text(markdown(report), "utf-8")
    print(markdown(report))
    broken = report.raised_without_verdict + report.one_without_proof + report.proof_without_one
    return 1 if broken else 0


if __name__ == "__main__":
    raise SystemExit(main())
