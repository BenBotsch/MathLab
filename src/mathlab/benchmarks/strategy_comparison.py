"""Strategy comparison under a fixed budget (ARCH §19 Phase 2, §16.4, §22 step 7; F-11.10).

``compare_strategies`` runs every executable method strategy (F-06.03) on the same golden tasks
with the same ``AttemptBudget``, the same Lean checker (one toolchain, one set of solver limits)
and a fresh model adapter per sample. Each sample is its own orchestrator run in
``BLIND_REDISCOVERY`` with the strategy agent and the Verification Agent.

A sample is

* ``SOLVED`` when E04 verified the target (``proof.step.verified``) or, for a method that splits
  the target into obligations, every obligation (``lemma.verified`` for each
  ``lemma.discovered``). The composition of base case and step into the target is not checked
  again; the report says so.
* ``FAILED`` when the method is not applicable to the statement (no run is started, zero cost)
  or every agent reported without a verified proof,
* ``CENSORED`` otherwise.

The result per strategy is a ``BenchmarkReport`` and an ``EvaluationRun`` (F-11.03); ``markdown``
renders the comparison as a report. ``main`` writes it for the default task set with the Lean
image.
"""

import argparse
import asyncio
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, JsonValue

from mathlab.agents.strategy_agents import (
    StrategyAgent,
    StrategyInput,
    UnsupportedStatementError,
    strategy_agents,
)
from mathlab.agents.tactic_generator import VERIFICATION_AGENT
from mathlab.agents.verification_agent import VerificationAgent
from mathlab.benchmarks.benchmark_metrics import (
    BenchmarkReport,
    Cost,
    Sample,
    SampleOutcome,
    report,
)
from mathlab.benchmarks.golden_suite import EventList, confirm_task, sample_from_events
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.contracts import VerificationEngine
from mathlab.core.entities import EvaluationRun
from mathlab.core.event import EventEnvelope
from mathlab.core.run import OperatingMode, Run, RunBudget
from mathlab.core.target import ConfirmedStatement
from mathlab.engines.lean_check import LeanChecker
from mathlab.methods.registry import CATALOGUE, MethodRegistry
from mathlab.model_adapter import FakeModelAdapter, ModelAdapter
from mathlab.orchestrator import Agent, AgentTask, Orchestrator
from mathlab.problems.golden import GOLDEN_M1, REPO_ROOT, GoldenTask, load_golden
from mathlab.proofs.lemmas import LemmaTargets

BENCHMARK_ID = "golden-m1-strategies"
STRATEGY = "strategy"
"""Agent id of the strategy under test in each run."""
DEFAULT_TASKS = ("g01", "g02", "g06", "g08", "g09", "g19", "g20")
REPORT_DIR = REPO_ROOT / "benchmarks" / "reports" / "strategy-comparison-m2"


class StrategyResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    method: str
    evaluation_run: EvaluationRun
    report: BenchmarkReport
    samples: tuple[Sample, ...]
    outcomes: dict[str, SampleOutcome]
    """Outcome per task id (the last sample of the task)."""


def outcome(events: Sequence[EventEnvelope], base: Sample) -> Sample:
    """``base`` with SOLVED when every obligation of the branch was verified."""
    envelopes = events
    discovered = {e.payload["lemma_id"] for e in envelopes if e.type == "lemma.discovered"}
    verified = {e.payload["lemma_id"] for e in envelopes if e.type == "lemma.verified"}
    if base.outcome is not SampleOutcome.SOLVED and discovered and discovered <= verified:
        return base.model_copy(update={"outcome": SampleOutcome.SOLVED, "failure_class": None})
    return base


def applicable(agent: StrategyAgent, target: ConfirmedStatement) -> bool:
    try:
        agent.obligations(
            StrategyInput(
                statement_id=target.id,
                statement_hash=target.statement_hash,
                lean_statement=target.lean_code,
                attempt_id=uuid4(),
            )
        )
    except UnsupportedStatementError:
        return False
    return True


def compare_strategies(
    tasks: Sequence[GoldenTask],
    targets: Callable[[GoldenTask], ConfirmedStatement],
    model: Callable[[GoldenTask], ModelAdapter],
    checker: VerificationEngine,
    lemma_checker: tuple[LemmaTargets, VerificationEngine],
    verification: Callable[[], Agent],
    *,
    budget: AttemptBudget,
    model_name: str,
    registry: MethodRegistry,
    samples: int = 1,
    benchmark_version: str = "v1",
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    monotonic: Callable[[], float] = time.monotonic,
) -> list[StrategyResult]:
    """Run every strategy on every task ``samples`` times under the same ``budget``.

    Args:
        tasks: Golden tasks, the same for every strategy.
        targets: Confirmed target of a task; ``checker`` must know it.
        model: Model adapter for a task, fresh per sample.
        checker: Lean checker of the targets, shared by all strategies.
        lemma_checker: Lemma targets and the checker that looks only them up.
        verification: Fresh Verification Agent for one run, sharing the checkers.
        budget: Fixed budget per sample; each part gets ``budget.model_calls`` proposals.
        model_name: Model the strategies ask after their portfolio.
        registry: Method catalogue the strategies are built from.
        samples: Samples per task and strategy.
        benchmark_version: Version of the golden list.
        clock: Creation time of runs and evaluation runs.
        monotonic: Wall-clock runtime per sample.
    """
    if budget.model_calls < 1:
        raise ValueError("the budget must allow at least one model call")
    confirmed = {task.id: targets(task) for task in tasks}
    methods = sorted(_build(registry, model(tasks[0]), checker, lemma_checker, budget, clock))
    results: list[StrategyResult] = []
    for method_id in methods:
        collected: list[Sample] = []
        attempts: list[UUID] = []
        outcomes: dict[str, SampleOutcome] = {}
        for task in tasks:
            target = confirmed[task.id]
            for index in range(samples):
                agent = _build(registry, model(task), checker, lemma_checker, budget, clock)[
                    method_id
                ]
                attempts.append(uuid4())
                if not applicable(agent, target):
                    sample = Sample(
                        problem_id=target.problem_id,
                        budget=budget,
                        outcome=SampleOutcome.FAILED,
                        runtime_seconds=0.0,
                        cost=Cost(model_calls=0, tokens=None, runtime_seconds=0.0),
                    )
                else:
                    sample = _sample(
                        agent, target, verification(), budget, f"{task.id}-{index}",
                        attempts[-1], clock, monotonic,
                    )  # fmt: skip
                collected.append(sample)
                outcomes[task.id] = sample.outcome
        metrics = report(collected, (1,))
        evaluation = EvaluationRun(
            id=uuid4(),
            version=1,
            created_at=clock(),
            benchmark_id=BENCHMARK_ID,
            benchmark_version=benchmark_version,
            attempt_ids=tuple(attempts),
            configuration={
                "method": method_id,
                "tasks": [t.id for t in tasks],
                "samples": samples,
                "budget": budget.model_dump(mode="json"),
                "model": model_name,
                "checker": checker.info.model_dump(mode="json"),
            },
            metrics=metrics.model_dump(mode="json"),
        )
        results.append(
            StrategyResult(
                method=method_id,
                evaluation_run=evaluation,
                report=metrics,
                samples=tuple(collected),
                outcomes=outcomes,
            )
        )
    return results


def _build(
    registry: MethodRegistry,
    model: ModelAdapter,
    checker: VerificationEngine,
    lemma_checker: tuple[LemmaTargets, VerificationEngine],
    budget: AttemptBudget,
    clock: Callable[[], datetime],
) -> dict[str, StrategyAgent]:
    return strategy_agents(
        registry,
        model,
        checker,
        model_name="comparison",
        lemmas=lemma_checker,
        max_proposals=budget.model_calls,
        clock=clock,
    )


def _sample(
    agent: StrategyAgent,
    target: ConfirmedStatement,
    verifier: Agent,
    budget: AttemptBudget,
    label: str,
    attempt_id: UUID,
    clock: Callable[[], datetime],
    monotonic: Callable[[], float],
) -> Sample:
    return execute(agent, target, verifier, budget, label, attempt_id, clock, monotonic)[0]


def execute(
    agent: Agent,
    target: ConfirmedStatement,
    verifier: Agent,
    budget: AttemptBudget,
    label: str,
    attempt_id: UUID,
    clock: Callable[[], datetime],
    monotonic: Callable[[], float],
    mode: OperatingMode = OperatingMode.BLIND_REDISCOVERY,
    inputs: Mapping[str, JsonValue] | None = None,
) -> tuple[Sample, list[EventEnvelope]]:
    """One orchestrator run of ``agent`` with ``verifier`` in ``mode``: its sample and events.

    ``inputs`` are further keys of the start task, e.g. ``candidates``.
    """
    # Two parts of an induction each get the proposal limit, so the run limit allows both.
    run = Run(
        id=uuid4(),
        version=1,
        created_at=clock(),
        problem_id=target.problem_id,
        mode=mode,
        budget=RunBudget(
            max_model_calls=2 * budget.model_calls + 1,
            max_tokens=budget.tokens,
            max_runtime_seconds=max(1, int(budget.runtime_seconds)),
        ),
    )
    agents: dict[str, Agent] = {STRATEGY: agent, VERIFICATION_AGENT: verifier}
    start = AgentTask(
        task_id=label,
        agent_id=STRATEGY,
        input={
            "statement_id": str(target.id),
            "statement_hash": target.statement_hash,
            "lean_statement": target.lean_code,
            "attempt_id": str(attempt_id),
            **(inputs or {}),
        },
    )
    sink = EventList()
    began = monotonic()
    asyncio.run(Orchestrator(run, sink, agents, clock=clock).execute([start]))
    base = sample_from_events(target.problem_id, budget, sink.events, monotonic() - began)
    return outcome(sink.events, base), list(sink.events)


_SYMBOL = {SampleOutcome.SOLVED: "gelöst", SampleOutcome.FAILED: "—"}


def markdown(
    results: Sequence[StrategyResult], tasks: Sequence[str], checker: str, created: datetime
) -> str:
    """The comparison as a Markdown report (German prose, as all documentation)."""
    budget = results[0].report.budget
    lines = [
        "# Strategievergleich bei festem Budget (M2)",
        "",
        f"Erzeugt am {created:%Y-%m-%d} mit "
        "`python -m mathlab.benchmarks.strategy_comparison` (F-11.10).",
        "",
        f"- Aufgaben: {', '.join(tasks)} aus der Golden Suite M1 v1",
        f"- Budget je Stichprobe: {budget.model_calls} Modellaufruf(e) je Teilziel, "
        f"Tokens {budget.tokens or 'unbegrenzt'}, Laufzeit {budget.runtime_seconds:.0f} s",
        f"- Prüfer: {checker}, für alle Strategien derselbe",
        "- Modell: festes Ersatzmodell, das immer `by rfl` vorschlägt. Verglichen werden damit "
        "die Methoden und ihre Taktikportfolios, nicht die Modellqualität.",
        "- Eine Stichprobe je Aufgabe. Portfolio und Ersatzmodell sind deterministisch, "
        "deshalb sind weitere Seeds bei dieser Konfiguration ohne Aussage.",
        "",
        "| Strategie | gelöst | Erfolgsquote | Modellaufrufe | Laufzeit gesamt (s) |",
        "| --- | --- | --- | --- | --- |",
    ]
    for r in results:
        m = r.report
        lines.append(
            f"| `{r.method}` | {m.solved_problems}/{m.problems} | {m.success_rate:.2f} | "
            f"{m.total_cost.model_calls:.0f} | {m.total_cost.runtime_seconds:.0f} |"
        )
    lines += ["", "| Aufgabe | " + " | ".join(f"`{r.method}`" for r in results) + " |"]
    lines.append("| --- |" + " --- |" * len(results))
    for task in tasks:
        cells = [_SYMBOL.get(r.outcomes[task], r.outcomes[task].value) for r in results]
        lines.append(f"| {task} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "Gelöst heißt: E04 hat das Ziel verifiziert oder, bei der Induktion, Induktionsanfang "
        "und Induktionsschritt je als Lemma. Die Zusammensetzung beider Teile zum Ziel wird "
        "nicht erneut geprüft. Nicht anwendbare Methoden zählen als nicht gelöst ohne Kosten.",
        "",
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the comparison against the Lean image and write report and evaluation runs."""
    from mathlab.engines.lean_check import TOOLCHAIN
    from mathlab.storage.artifacts import FileSystemArtifactStore

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--image", required=True, help="Lean image, e.g. mathlab-lean:latest")
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=REPORT_DIR)
    parser.add_argument("--tasks", nargs="+", default=list(DEFAULT_TASKS))
    parser.add_argument("--model-calls", type=int, default=1)
    parser.add_argument("--runtime-seconds", type=float, default=1800)
    args = parser.parse_args(argv)

    golden = {t.id: t for t in load_golden(GOLDEN_M1).tasks}
    tasks = [golden[t] for t in args.tasks]
    now = datetime.now(UTC)
    confirmed: dict[UUID, ConfirmedStatement] = {}

    def target(task: GoldenTask) -> ConfirmedStatement:
        statement = confirm_task(task, now)
        confirmed[statement.id] = statement
        return statement

    lemmas = LemmaTargets(TOOLCHAIN)
    checker = LeanChecker(args.image, targets=confirmed.get)
    registry = MethodRegistry()
    registry.load_directory(CATALOGUE)
    lemma_checker = LeanChecker(args.image, targets=lemmas.get)
    store = FileSystemArtifactStore(args.artifacts)
    budget = AttemptBudget(
        model_calls=args.model_calls, tokens=None, runtime_seconds=args.runtime_seconds
    )
    results = compare_strategies(
        tasks,
        target,
        lambda task: FakeModelAdapter(["by rfl"]),
        checker,
        (lemmas, lemma_checker),
        lambda: VerificationAgent(checker, store, lemma_checker=lemma_checker),
        budget=budget,
        model_name="replay",
        registry=registry,
    )
    args.output.mkdir(parents=True, exist_ok=True)
    for r in results:
        path = args.output / f"{r.method}.json"
        path.write_text(r.evaluation_run.model_dump_json(indent=2) + "\n", encoding="utf-8")
    text = markdown(results, args.tasks, f"Lean {TOOLCHAIN}", now)
    (args.output / "README.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


__all__ = [
    "BENCHMARK_ID",
    "CATALOGUE",
    "DEFAULT_TASKS",
    "StrategyResult",
    "compare_strategies",
    "main",
    "markdown",
    "outcome",
]

if __name__ == "__main__":
    raise SystemExit(main())
