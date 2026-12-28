"""The learned Strategy Policy against the rules on a fixed task set (ARCH §6.1; F-06.07).

Both policies choose one proof method per task. The chosen method then tries its fixed tactic
portfolio (``PORTFOLIOS``) without a model, so the budget is one method with at most ``MAX_CHECKS``
Lean checks. The rules read the success rates of the same training attempts the bandit learns from.

``collect`` finds out which method solves which task of miniF2F. Lean first tries every portfolio
of a task in one file, with the default heartbeat limit. That is only a hint. For every method the
hint calls solving, its Strategy Agent then runs with the Verification Agent, and only a verified
target counts as solved (for the induction, a verified base case and a verified step).

``evaluate`` trains on the validation subset, compares on the test subset and needs no Lean. The
rule for the adoption was fixed before the first measurement: the learned policy must

* beat the rules by more than chance explains (exact McNemar test, ``compare_tasks``), and
* solve more tasks than always taking the method that solves most training tasks, as in ADR-0019.

Otherwise it is rejected and ``RulePolicy`` stays. The measurement of 2026-12-26 adopted it, see the
report in ``REPORT_DIR``.
"""

import argparse
import hashlib
import json
import time
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict

from mathlab.agents.strategy_agents import (
    INDUCTION_METHOD,
    PORTFOLIOS,
    UnsupportedStatementError,
    induction_obligations,
    strategy_agents,
)
from mathlab.benchmarks.benchmark_metrics import SampleOutcome
from mathlab.benchmarks.comparison import TaskComparison, compare_tasks
from mathlab.benchmarks.external_benchmarks import ExternalTask, load_external
from mathlab.benchmarks.golden_suite import confirm_source
from mathlab.benchmarks.policy_baseline import (
    MODE,
    RUN_BUDGET,
    bind_work,
    check_alive,
    disjoint_from,
    likeness,
    run_trials,
    screen_all,
    trial_file,
)
from mathlab.benchmarks.strategy_comparison import execute
from mathlab.core.lean_context import with_proof
from mathlab.engines.lean_check import DEFAULT_LIMITS, TOOLCHAIN
from mathlab.engines.verification_archive import docker_image_id
from mathlab.learned_strategy import BanditModel, BanditPolicy, StrategyAttempt, fit
from mathlab.method_policy import ProblemContext, RulePolicy, StrategyPolicy, eligible_methods
from mathlab.methods.registry import CATALOGUE, MethodRegistry
from mathlab.model_adapter import FakeModelAdapter
from mathlab.problems.golden import GOLDEN_M1, REPO_ROOT, load_golden
from mathlab.problems.problem_classifier import RuleClassifier

REPORT_DIR = REPO_ROOT / "benchmarks" / "reports" / "strategy-policy-m4"
HEARTBEATS = 200_000
"""The default of Lean, which the trusted checker uses as well."""
LIMITS = DEFAULT_LIMITS.model_copy(update={"cpus": 1.0, "timeout_seconds": 900.0})
MAX_CHECKS = max(sum(map(len, parts.values())) for parts in PORTFOLIOS.values())
INDUCTION_FACT = "induction_variable_identified"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# --- outcomes ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Trial:
    label: str
    """``method|part|index`` of the tactic in the portfolio."""
    source: str


class Outcomes(_Frozen):
    """Which method solves which task, as found by ``collect``."""

    created_at: AwareDatetime
    toolchain: str
    image_id: str
    portfolio_hash: str
    portfolio_checks: dict[str, int]
    """Lean checks of a method that fails."""
    left_out: tuple[str, ...]
    """Tasks with the structure of a golden task, for which the portfolios were written."""
    unresolved: tuple[str, ...]
    """Tasks Lean did not get through in time. No verdict, so they do not count as unsolved."""
    unconfirmed: tuple[str, ...]
    """``task|method`` that the hint called solving and the Verification Agent did not verify."""
    solved: dict[str, dict[str, int]]
    """Per task the verified methods, each with the Lean checks up to its proof."""


def trials(source: str) -> list[Trial]:
    """Every tactic of every portfolio on the statement it has to prove.

    The induction is left out if the statement has no usable natural number variable.
    """
    found = []
    for method, parts in PORTFOLIOS.items():
        statements = {"proof": source}
        if method == INDUCTION_METHOD:
            try:
                split = induction_obligations(source)
            except UnsupportedStatementError:
                continue
            statements = {o.part: o.lean_statement for o in (split.base, split.step)}
        for part, proofs in parts.items():
            for index, proof in enumerate(proofs):
                found.append(Trial(f"{method}|{part}|{index}", with_proof(statements[part], proof)))
    return found


def solving(hits: Iterable[str]) -> dict[str, int]:
    """The methods with a hit for each of their parts, and the checks up to the last one."""
    first: dict[tuple[str, str], int] = {}
    for label in hits:
        method, part, index = label.split("|")
        first[method, part] = min(int(index), first.get((method, part), int(index)))
    return {
        method: sum(first[method, part] + 1 for part in parts)
        for method, parts in PORTFOLIOS.items()
        if all((method, part) in first for part in parts)
    }


def portfolio_hash() -> str:
    return "sha256:" + hashlib.sha256(json.dumps(PORTFOLIOS).encode()).hexdigest()


def catalogue() -> MethodRegistry:
    registry = MethodRegistry()
    registry.load_directory(CATALOGUE)
    return registry


# --- policies ---------------------------------------------------------------------------------


def context_of(source: str, registry: MethodRegistry) -> ProblemContext:
    """What every policy is told about a task.

    Only the induction variable is checked on the statement. The other preconditions of the
    catalogue are taken as met, for all policies alike. The comparison was measured this way,
    before ``mathlab.method_selection`` could establish them.
    """
    classification = RuleClassifier().classify(source)
    facts = {fact for method in registry.latest() for fact in method.preconditions}
    try:
        induction_obligations(source)
    except UnsupportedStatementError:
        facts.discard(INDUCTION_FACT)
    return ProblemContext(
        problem_class=classification.domain,
        suggested=classification.methods,
        facts=frozenset(facts),
        lean_statement=source,
    )


class RecordedRates:
    """``SuccessRates`` over the attempts of the training subset."""

    def __init__(self, attempts: Iterable[StrategyAttempt]) -> None:
        self._finished: Counter[tuple[str, str]] = Counter()
        self._solved: Counter[tuple[str, str]] = Counter()
        for attempt in attempts:
            key = (attempt.method, attempt.problem_class)
            self._finished[key] += 1
            self._solved[key] += attempt.solved

    def success_rate(self, method: str, problem_class: str) -> float | None:
        finished = self._finished[method, problem_class]
        return self._solved[method, problem_class] / finished if finished else None


def attempts_of(
    contexts: Mapping[str, ProblemContext],
    solved: Mapping[str, Mapping[str, int]],
    registry: MethodRegistry,
) -> list[StrategyAttempt]:
    """One attempt per task and eligible method."""
    return [
        StrategyAttempt(
            task=task,
            lean_statement=context.lean_statement or "",
            problem_class=context.problem_class,
            method=method.id,
            solved=method.id in solved[task],
        )
        for task, context in contexts.items()
        for method in eligible_methods(registry, context)[0]
    ]


class PolicyOutcome(_Frozen):
    policy: str
    version: str
    solved: int
    checks: int
    """Lean checks over all tasks."""
    choices: dict[str, str]


class Report(_Frozen):
    outcomes_created_at: AwareDatetime
    train_tasks: int
    test_tasks: int
    near_variants: tuple[str, ...]
    """Validation tasks left out of training because a test task differs only in names."""
    training_solved: dict[str, int]
    """Training tasks each method solves."""
    test_solved: dict[str, int]
    solvable: int
    """Test tasks at least one method solves: what a perfect choice reaches."""
    max_checks: int
    penalty: float
    fixed_method: str
    fixed_solved: int
    policies: tuple[PolicyOutcome, ...]
    comparison: TaskComparison
    """Side ``a`` is the learned policy, side ``b`` the rules."""
    reasons: tuple[str, ...]
    """Why the learned policy is rejected."""

    @property
    def adopted(self) -> bool:
        return not self.reasons


def run_policy(
    policy: StrategyPolicy,
    contexts: Mapping[str, ProblemContext],
    outcomes: Outcomes,
    name: str | None = None,
) -> PolicyOutcome:
    """The choices of ``policy`` and what they solve, read from the verified outcomes."""
    choices = {task: policy.select(context).method.id for task, context in contexts.items()}
    solved = [t for t, method in choices.items() if method in outcomes.solved[t]]
    return PolicyOutcome(
        policy=name or policy.name,
        version=policy.version,
        solved=len(solved),
        checks=sum(
            outcomes.solved[t].get(method, outcomes.portfolio_checks[method])
            for t, method in choices.items()
        ),
        choices=choices,
    )


def verdict(comparison: TaskComparison, learned: int, fixed: int) -> tuple[str, ...]:
    """The reasons against the learned policy, by the rule in the module docstring."""
    reasons = []
    if not comparison.a_is_better:
        reasons.append(
            f"not better than the rules: {comparison.only_a} tasks solved only by the learned"
            f" policy, {comparison.only_b} only by the rules (exact McNemar test,"
            f" p = {comparison.p_value:.3f})"
        )
    if learned <= fixed:
        reasons.append(f"{learned} tasks solved, the fixed best method solves {fixed}")
    return tuple(reasons)


def evaluate(
    tasks: Sequence[ExternalTask], outcomes: Outcomes, registry: MethodRegistry
) -> tuple[Report, BanditModel]:
    """Train on the validation subset and compare the policies on the test subset."""
    known = [task for task in tasks if task.id in outcomes.solved]
    test = [task for task in known if task.subset == "test"]
    held_out = {likeness(task) for task in test}
    valid = [task for task in known if task.subset == "valid"]
    near = tuple(task.id for task in valid if likeness(task) in held_out)
    train_contexts = {t.id: context_of(t.source, registry) for t in valid if t.id not in near}
    test_contexts = {t.id: context_of(t.source, registry) for t in test}
    attempts = attempts_of(train_contexts, outcomes.solved, registry)
    model = fit(attempts)
    learned = run_policy(BanditPolicy(registry, model, mode=MODE), test_contexts, outcomes)
    rules = run_policy(RulePolicy(registry, RecordedRates(attempts)), test_contexts, outcomes)
    unaware = RulePolicy(registry, RecordedRates([]))
    trained = Counter({method: 0 for method in sorted(outcomes.portfolio_checks)})
    trained.update(a.method for a in attempts if a.solved)
    measured = Counter({method: 0 for method in trained})
    measured.update(method for task in test_contexts for method in outcomes.solved[task])
    fixed = max(sorted(trained), key=lambda method: trained[method])
    comparison = compare_tasks(
        *(
            {task: method in outcomes.solved[task] for task, method in side.choices.items()}
            for side in (learned, rules)
        )
    )
    report = Report(
        outcomes_created_at=outcomes.created_at,
        train_tasks=len(train_contexts),
        test_tasks=len(test_contexts),
        near_variants=near,
        training_solved=dict(trained),
        test_solved=dict(measured),
        solvable=sum(bool(outcomes.solved[task]) for task in test_contexts),
        max_checks=max(outcomes.portfolio_checks.values()),
        penalty=model.penalty,
        fixed_method=fixed,
        fixed_solved=measured[fixed],
        policies=(
            learned,
            rules,
            run_policy(unaware, test_contexts, outcomes, "rules without experience"),
        ),
        comparison=comparison,
        reasons=verdict(comparison, learned.solved, measured[fixed]),
    )
    return report, model


def markdown(report: Report) -> str:
    """The tables of the report (German prose, as all documentation)."""
    names = {
        "contextual-bandit": "gelernt (`contextual-bandit`)",
        "rules": "Regeln (`RulePolicy`)",
        "rules without experience": "Regeln ohne Erfahrungswerte",
    }
    c = report.comparison
    p_value = "< 0,0001" if c.p_value < 1e-4 else f"= {c.p_value:.4f}".replace(".", ",")
    lines = [
        f"Trainiert auf {report.train_tasks} Aufgaben, verglichen auf {report.test_tasks}. "
        f"Budget je Aufgabe: eine Strategie mit höchstens {report.max_checks} Lean-Prüfungen.",
        "",
        "| Auswahl | gelöst | Lean-Prüfungen gesamt |",
        "| --- | --- | --- |",
        *(f"| {names[p.policy]} | {p.solved} | {p.checks} |" for p in report.policies),
        f"| immer `{report.fixed_method}` | {report.fixed_solved} | |",
        f"| beste Wahl je Aufgabe (Obergrenze) | {report.solvable} | |",
        "",
        f"Nur die gelernte Variante löst {c.only_a} Aufgaben, nur die Regelvariante {c.only_b} "
        f"(exakter McNemar-Test, p {p_value}).",
        "",
        f"**Entscheidung: {'übernommen' if report.adopted else 'verworfen'}.**",
        "",
        "| Methode | Training gelöst | Vergleichssatz gelöst | gelernt gewählt | Regeln gewählt |",
        "| --- | --- | --- | --- | --- |",
    ]
    learned, rules = (Counter(p.choices.values()) for p in report.policies[:2])
    for method, count in report.training_solved.items():
        lines.append(
            f"| `{method}` | {count} | {report.test_solved[method]} | {learned[method]} | "
            f"{rules[method]} |"
        )
    return "\n".join([*lines, ""])


# --- command line -----------------------------------------------------------------------------


def _verified(  # pragma: no cover - needs the Lean image
    task: ExternalTask, method: str, args: argparse.Namespace, registry: MethodRegistry
) -> bool:
    """One run of the Strategy Agent of ``method``, decided by the Verification Agent."""
    from mathlab.agents.verification_agent import VerificationAgent
    from mathlab.engines.lean_check import LeanChecker
    from mathlab.proofs.lemmas import LemmaTargets
    from mathlab.storage.artifacts import FileSystemArtifactStore

    now = datetime.now(UTC)
    target = confirm_source(task.source, "minif2f-v1", now)
    lemmas = LemmaTargets(TOOLCHAIN)
    checker = LeanChecker(args.image, targets={target.id: target}.get)
    lemma_checker = LeanChecker(args.image, targets=lemmas.get)
    store = FileSystemArtifactStore(args.work / "artifacts")
    agent = strategy_agents(
        registry, FakeModelAdapter([]), checker, model_name="none",
        lemmas=(lemmas, lemma_checker), methods=(method,), max_proposals=0,
    )[method]  # fmt: skip
    sample, events = execute(
        agent, target, VerificationAgent(checker, store, lemma_checker=lemma_checker), RUN_BUDGET,
        f"{task.id}-{method}", uuid4(), lambda: datetime.now(UTC), time.monotonic, mode=MODE,
    )  # fmt: skip
    check_alive(events)
    return sample.outcome is SampleOutcome.SOLVED


def _collect(args: argparse.Namespace) -> None:  # pragma: no cover - needs the Lean image
    pool = [t for t in load_external("minif2f").compatible() if t.subset in {"valid", "test"}]
    tasks, dropped = disjoint_from(pool, load_golden(GOLDEN_M1).tasks)
    tasks = tasks[: args.limit]
    image_id = docker_image_id(args.image)
    bind_work(args.work, image_id, [portfolio_hash()], HEARTBEATS)
    assert image_id is not None

    def screen_one(task: ExternalTask) -> tuple[str, ...] | None:
        found = trials(task.source)
        source, starts = trial_file([t.source for t in found], HEARTBEATS)
        return run_trials(source, starts, [t.label for t in found], args.image, LIMITS)

    hits = screen_all(tasks, args.work / "screening.json", screen_one, args.workers)
    hints = {task.id: solving(hits[task.id] or ()) for task in tasks if hits[task.id] is not None}
    by_id = {task.id: task for task in tasks}
    registry = catalogue()
    log = args.work / "verified.json"
    done: dict[str, bool] = json.loads(log.read_text(encoding="utf-8")) if log.exists() else {}
    pairs = [
        (task, method)
        for task, methods in hints.items()
        for method in methods
        if f"{task}|{method}" not in done
    ]
    print(f"{len(tasks)} tasks screened, {len(pairs)} runs to verify", flush=True)
    with ThreadPoolExecutor(args.workers) as executor:
        verdicts = executor.map(lambda p: _verified(by_id[p[0]], p[1], args, registry), pairs)
        for (task, method), ok in zip(pairs, verdicts, strict=True):
            done[f"{task}|{method}"] = ok
            log.write_text(json.dumps(done, indent=1) + "\n", encoding="utf-8")
    outcomes = Outcomes(
        created_at=datetime.now(UTC),
        toolchain=TOOLCHAIN,
        image_id=image_id,
        portfolio_hash=portfolio_hash(),
        portfolio_checks={m: sum(map(len, parts.values())) for m, parts in PORTFOLIOS.items()},
        left_out=tuple(dropped),
        unresolved=tuple(t.id for t in tasks if hits[t.id] is None),
        unconfirmed=tuple(
            f"{t}|{m}" for t, methods in hints.items() for m in methods if not done[f"{t}|{m}"]
        ),
        solved={
            t: {m: n for m, n in methods.items() if done[f"{t}|{m}"]}
            for t, methods in hints.items()
        },
    )
    args.output.mkdir(parents=True, exist_ok=True)
    _write(args.output / "outcomes.json", outcomes.model_dump_json(indent=1) + "\n")
    print(f"{sum(map(len, outcomes.solved.values()))} verified, unresolved {outcomes.unresolved}")


def _evaluate(args: argparse.Namespace) -> None:
    text = (args.output / "outcomes.json").read_text(encoding="utf-8")
    outcomes = Outcomes.model_validate_json(text)
    if (outcomes.portfolio_hash, outcomes.toolchain) != (portfolio_hash(), TOOLCHAIN):
        raise ValueError("the outcomes belong to other portfolios or another Lean, collect again")
    report, model = evaluate(load_external("minif2f").tasks, outcomes, catalogue())
    _write(args.output / "model.json", model.document().decode())
    _write(args.output / "report.json", report.model_dump_json(indent=1) + "\n")
    _write(args.output / "table.md", markdown(report))
    print("adopted" if report.adopted else f"rejected: {'; '.join(report.reasons)}")


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")


def main(argv: Sequence[str] | None = None) -> int:
    """Collect the outcomes with the Lean image or compare the policies on them."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    collect = sub.add_parser("collect", help="which method solves which task of miniF2F")
    collect.add_argument("--image", required=True, help="e.g. mathlab-lean:latest")
    collect.add_argument("--work", type=Path, required=True, help="an aborted run resumes here")
    collect.add_argument("--workers", type=int, default=5, help="Lean containers at a time")
    collect.add_argument("--limit", type=int, help="only the first tasks, for a trial run")
    compare = sub.add_parser("evaluate", help="train, compare and write the report")
    for command in (collect, compare):
        command.add_argument("--output", type=Path, default=REPORT_DIR)
    args = parser.parse_args(argv)
    (_collect if args.command == "collect" else _evaluate)(args)
    return 0


__all__ = [
    "MAX_CHECKS",
    "REPORT_DIR",
    "Outcomes",
    "PolicyOutcome",
    "RecordedRates",
    "Report",
    "Trial",
    "attempts_of",
    "catalogue",
    "context_of",
    "evaluate",
    "main",
    "markdown",
    "portfolio_hash",
    "run_policy",
    "solving",
    "trials",
    "verdict",
]

if __name__ == "__main__":
    raise SystemExit(main())
