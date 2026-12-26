"""Best-First against MCTS and HyperTree Proof Search at the same budget (F-08.09, F-11.10).

No model and no Lean tactic expander that yields subgoals is in the loop, so the comparison runs
on generated AND-OR problems with a known solution: every method gets the same problems, the same
value estimate, and the same number of goal expansions. The estimates are the hidden truth plus
seeded noise; ``Condition`` says how much. The result therefore describes how the searches use a
budget, not how well anything proves theorems.

Run ``python -m mathlab.benchmarks.tree_search_comparison --out <directory>``.
"""

import argparse
import math
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mathlab.core.event_types import Payload
from mathlab.search.proof_state import ActionKind
from mathlab.search.search_checkpoint import Outcome, SearchSession
from mathlab.search.search_strategies import Strategy
from mathlab.search.tree_search import TreeMethod, TreeSearch
from mathlab.search_budget import SearchLimits

DEPTH = 5
ALTERNATIVES = 3
BUDGETS = (10, 30, 100)
PROBLEMS = 200
SENSITIVITY_EXPLORATIONS = (0.0, 0.3, 3.0)
SENSITIVITY_BUDGETS = (10, 30)
METHODS = ("BEST_FIRST", "MCTS", "HTPS")
_VERIFIED = UUID(int=1, version=4)
"""Stands for the check result of a generated leaf; no checker runs here."""


class Condition(BaseModel):
    """How informative value and policy are; ``None`` is no information at all."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    value_noise: float | None
    policy_noise: float | None


CONDITIONS = (
    Condition(name="good value, good policy", value_noise=0.5, policy_noise=0.5),
    Condition(name="good value, no policy", value_noise=0.5, policy_noise=None),
    Condition(name="weak value, weak policy", value_noise=2.0, policy_noise=2.0),
    Condition(name="no information", value_noise=None, policy_noise=None),
)


class Row(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    condition: str
    budget: int
    method: str
    solved: int
    problems: int
    mean_expansions_when_solved: float | None


class Sensitivity(BaseModel):
    """A tree search at another exploration constant; best-first has none."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    exploration: float
    rows: tuple[Row, ...]


class Report(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    depth: int
    alternatives: int
    exploration: float
    problem_seeds: tuple[int, ...]
    conditions: tuple[Condition, ...]
    rows: tuple[Row, ...]
    sensitivity: tuple[Sensitivity, ...]


@dataclass(frozen=True)
class Problem:
    """A generated AND-OR problem; a goal is its path, so its subtree depends only on it."""

    seed: int

    def alternatives(self, goal: str) -> list[tuple[str, tuple[str, ...], bool]]:
        """``(action, subgoals, verified)``; without subgoals and unverified means rejected."""
        rng = random.Random(f"{self.seed}:{goal}")
        depth = goal.count("/")
        found: list[tuple[str, tuple[str, ...], bool]] = []
        for index in range(ALTERNATIVES):
            action = f"a{index}"
            roll = rng.random()
            if depth >= DEPTH or roll < 0.25:
                found.append((action, (), rng.random() < 0.15))
                continue
            count = 1 if roll < 0.55 else 2
            found.append((action, tuple(f"{goal}/{action}.{n}" for n in range(count)), False))
        return found


class _Truth:
    """The smallest proof size per goal of one problem, ``inf`` if it has none."""

    def __init__(self, problem: Problem) -> None:
        self.problem = problem
        self.size = cache(self._size)

    def _size(self, goal: str) -> float:
        return min(self.alternative(s, v) for _, s, v in self.problem.alternatives(goal))

    def alternative(self, subgoals: Sequence[str], verified: bool) -> float:
        if not subgoals:
            return 1.0 if verified else math.inf
        return 1.0 + sum(self.size(g) for g in subgoals)


def _sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def problem_seeds(count: int) -> tuple[int, ...]:
    """The first ``count`` seeds whose problem has a proof of at least three expansions."""
    seeds: list[int] = []
    seed = 0
    while len(seeds) < count:
        size = _Truth(Problem(seed)).size("g")
        if 3 <= size < math.inf:
            seeds.append(seed)
        seed += 1
    return tuple(seeds)


def solve(
    seed: int,
    method: str,
    condition: Condition,
    budget: int,
    *,
    exploration: float = 1.0,
    emit: Callable[[str, Payload], None] = lambda _type, _payload: None,
) -> int | None:
    """Expansions until the root was solved, ``None`` if the budget did not suffice.

    ``emit`` receives the events of the search.
    """
    problem = Problem(seed)
    truth = _Truth(problem)

    def value(goal: str) -> float:
        if condition.value_noise is None:
            return 0.5
        size = truth.size(goal)
        signal = -2.0 if size == math.inf else 2.0 - size / 10
        noise = random.Random(f"{seed}:value:{goal}").gauss(0, condition.value_noise)
        return _sigmoid(signal + noise)

    def policy(goal: str, actions: Sequence[str]) -> list[float]:
        if condition.policy_noise is None:
            return [1.0] * len(actions)
        options = {a: truth.alternative(s, v) for a, s, v in problem.alternatives(goal)}
        rng = random.Random(f"{seed}:policy:{goal}")
        return [
            math.exp(
                (0.0 if options[a] == math.inf else 2.0) + rng.gauss(0, condition.policy_noise)
            )
            for a in actions
        ]

    selector = (
        None
        if method == "BEST_FIRST"
        else TreeSearch(TreeMethod(method), value=value, policy=policy, exploration=exploration)
    )
    expanded: set[str] = set()

    def expand(goal: str, rng: random.Random) -> list[Outcome]:
        expanded.add(goal)
        return [
            Outcome(
                action_kind=ActionKind.TACTIC,
                action=action,
                subgoals=subgoals,
                # The generator plays the checker for steps and splits alike.
                verification_result_id=_VERIFIED if verified or subgoals else None,
                rejection=None if subgoals or verified else "generated dead end",
            )
            for action, subgoals, verified in problem.alternatives(goal)
        ]

    def proven(goal: str) -> bool:
        """The expansions made so far contain a proof; the same rule for every method."""
        return goal in expanded and any(
            verified or (bool(subgoals) and all(proven(g) for g in subgoals))
            for _, subgoals, verified in problem.alternatives(goal)
        )

    session = SearchSession.start(
        "g",
        seed=seed,
        limits=SearchLimits(
            max_iterations=budget, stage_iterations=budget + 1, branch_iterations=budget + 1
        ),
        expander=expand,
        emit=emit,
        strategy=Strategy.BEST_FIRST,
        heuristic=lambda goal: 1 - value(goal),
        selector=selector,
    )
    session.run(budget, until=lambda: proven("g"))
    return session.steps if proven("g") else None


def compare(
    *,
    problems: int = PROBLEMS,
    budgets: Sequence[int] = BUDGETS,
    conditions: Sequence[Condition] = CONDITIONS,
    exploration: float = 1.0,
) -> Report:
    seeds = problem_seeds(problems)
    return Report(
        depth=DEPTH,
        alternatives=ALTERNATIVES,
        exploration=exploration,
        problem_seeds=seeds,
        conditions=tuple(conditions),
        rows=_rows(seeds, budgets, conditions, METHODS, exploration),
        sensitivity=tuple(
            Sensitivity(
                exploration=other,
                rows=_rows(
                    seeds,
                    [b for b in budgets if b in SENSITIVITY_BUDGETS],
                    conditions,
                    METHODS[1:],
                    other,
                ),
            )
            for other in SENSITIVITY_EXPLORATIONS
        ),
    )


def _rows(
    seeds: Sequence[int],
    budgets: Sequence[int],
    conditions: Sequence[Condition],
    methods: Sequence[str],
    exploration: float,
) -> tuple[Row, ...]:
    rows: list[Row] = []
    for condition in conditions:
        for budget in budgets:
            for method in methods:
                steps = [
                    s
                    for seed in seeds
                    if (s := solve(seed, method, condition, budget, exploration=exploration))
                    is not None
                ]
                rows.append(
                    Row(
                        condition=condition.name,
                        budget=budget,
                        method=method,
                        solved=len(steps),
                        problems=len(seeds),
                        mean_expansions_when_solved=(
                            round(sum(steps) / len(steps), 1) if steps else None
                        ),
                    )
                )
    return tuple(rows)


def markdown(result: Report) -> str:
    """The table of the report and the one over the exploration constant."""
    main_table = _table(
        {(r.condition, r.budget, r.method): r for r in result.rows},
        [(r.condition, r.budget) for r in result.rows],
        METHODS,
    )
    values = {result.exploration: result.rows} | {s.exploration: s.rows for s in result.sensitivity}
    solved = {
        (r.condition, r.budget, f"{r.method} c={c:g}"): r
        for c, rows in values.items()
        for r in rows
    }
    columns = [f"{m} c={c:g}" for m in METHODS[1:] for c in sorted(values)]
    keys = [(r.condition, r.budget) for s in result.sensitivity for r in s.rows]
    return main_table + "\n" + _table(solved, keys, columns)


def _table(
    solved: dict[tuple[str, int, str], Row],
    keys: Sequence[tuple[str, int]],
    columns: Sequence[str],
) -> str:
    lines = [
        "| Bedingung | Budget | " + " | ".join(columns) + " |",
        "| --- | ---: | " + " | ".join("---:" for _ in columns) + " |",
    ]
    for condition, budget in dict.fromkeys(keys):
        cells = [solved[condition, budget, column] for column in columns]
        lines.append(
            f"| {condition} | {budget} | "
            + " | ".join(f"{c.solved}/{c.problems}" for c in cells)
            + " |"
        )
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--problems", type=int, default=PROBLEMS)
    args = parser.parse_args(argv)
    result = compare(problems=args.problems)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "report.json").write_text(result.model_dump_json(indent=2) + "\n", "utf-8")
    (args.out / "table.md").write_text(markdown(result), "utf-8")
    print(markdown(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
