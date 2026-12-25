"""Ablation studies on the golden suite (ARCH §16.4; F-11.11).

An ablation switches off one part of the proof setup and runs the same tasks again. The variants
are configuration (:data:`VARIANTS`), selected with ``--variant``:

* ``full``: the Tactic Generator with the direct tactic portfolio, the knowledge graph and up to
  three model proposals,
* ``without_graph``: ``full`` without the knowledge graph,
* ``llm_only``: model proposals only, no portfolio and no graph,
* ``symbolic_only``: the portfolio only, the model is never asked,
* ``strategy_allocation``: instead of one generator, the Strategy Agents for algebra,
  contradiction and induction one after the other, one proposal per part, with the graph.

Ablations without Critic, Memory and RL need those parts to act in proof runs first (F-11.17).

The graph is frozen before a variant reads it: it holds the theorems E04 verified in the runs of
the :data:`SEED_VARIANTS`, which never read a graph. Every run is ``BLIND_REDISCOVERY``, so
``blind_reuse`` hides the lemmas of the same problem and of the same statement (ADR-0013).

Every finished sample is stored in the work directory with its events, so an interrupted
evaluation continues without paying for a model call twice. A run in which an agent crashed
(model or Lean unavailable) is not a measurement and is not stored. ``--max-model-calls`` stops
before a sample that could pass the limit. A work directory belongs to one set of settings (model,
checker, variants, tasks, seeds); a run with other settings is refused.
"""

import argparse
import json
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4, uuid5

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from mathlab.agents.strategy_agents import (
    ALGEBRA_METHOD,
    COMPARISON_METHODS,
    CONTRADICTION_METHOD,
    INDUCTION_METHOD,
    PORTFOLIOS,
    strategy_agents,
)
from mathlab.agents.strategy_agents import PROMPT_VERSION as STRATEGY_PROMPT_VERSION
from mathlab.agents.tactic_generator import PROMPT_VERSION, TacticGenerator
from mathlab.benchmarks.benchmark_metrics import Cost, Sample, SampleOutcome, report
from mathlab.benchmarks.comparison import ComparisonReport, SeededReport, compare
from mathlab.benchmarks.golden_suite import confirm_task
from mathlab.benchmarks.strategy_comparison import applicable, execute
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.contracts import RequestContext, VerificationEngine
from mathlab.core.entities import EvaluationRun
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import ProofStepVerified, validate_payload
from mathlab.core.status import AgentStatus, VerificationStatus
from mathlab.core.target import ConfirmedStatement
from mathlab.knowledge.knowledge_ingest import statement_text
from mathlab.knowledge.knowledge_reuse import TargetLemmas, blind_reuse, reuse_counts
from mathlab.methods.registry import MethodRegistry
from mathlab.model_adapter import ModelAdapter, ModelCall, ModelRequest
from mathlab.orchestrator import Agent
from mathlab.problems.golden import GOLDEN_M1, REPO_ROOT, GoldenTask, load_golden
from mathlab.proofs.lemmas import LemmaTargets
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.knowledge import (
    UNRESTRICTED,
    KnowledgeEdge,
    KnowledgeObject,
    ObjectClass,
    ValidityScope,
)

BENCHMARK_ID = "golden-m1-ablations"
REPORT_DIR = REPO_ROOT / "benchmarks" / "reports" / "ablations-m4"
DEFAULT_TASKS = (
    "g01", "g03", "g05", "g08", "g09", "g12", "g13", "g15", "g17", "g18", "g21", "g23",
)  # fmt: skip
BUDGET = AttemptBudget(model_calls=3, tokens=None, runtime_seconds=600)
"""Budget declared for every sample of every variant."""
ALLOCATION_WORST_CALLS = 4
"""Algebra and contradiction ask once, induction once per part."""


class AblationConfig(BaseModel):
    """One variant: which parts of the setup are switched on."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1)
    description: str
    portfolio: bool = True
    proposals: int = Field(ge=0, le=BUDGET.model_calls)
    """Model proposals of the generator; with ``methods``, of each part of each strategy."""
    graph: bool = True
    methods: tuple[str, ...] = ()
    """Strategy Agents tried in this order; empty means one Tactic Generator."""

    @property
    def worst_model_calls(self) -> int:
        return ALLOCATION_WORST_CALLS * self.proposals if self.methods else self.proposals


VARIANTS: dict[str, AblationConfig] = {
    c.name: c
    for c in (
        AblationConfig(name="full", description="Portfolio, Modell, Graph", proposals=3),
        AblationConfig(name="without_graph", description="ohne Graph", proposals=3, graph=False),
        AblationConfig(
            name="llm_only", description="nur LLM", proposals=3, portfolio=False, graph=False
        ),
        AblationConfig(
            name="symbolic_only", description="nur symbolisch", proposals=0, graph=False
        ),
        AblationConfig(
            name="strategy_allocation",
            description="andere Strategiezuteilung",
            proposals=1,
            methods=(ALGEBRA_METHOD, CONTRADICTION_METHOD, INDUCTION_METHOD),
        ),
    )
}
BASELINE = "full"
SEED_VARIANTS = ("symbolic_only", "llm_only")
"""Variants without a graph whose verified theorems make up the graph."""
DIRECT_PORTFOLIO = PORTFOLIOS[ALGEBRA_METHOD]["proof"] + PORTFOLIOS[CONTRADICTION_METHOD]["proof"]


class CallLimitError(RuntimeError):
    """The next sample could pass the allowed number of model calls."""


class BrokenRunError(RuntimeError):
    """An agent of the run crashed, so the run says nothing about the variant."""


class Cell(BaseModel):
    """One finished sample: variant, task and seed with its result and events."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    variant: str
    task: str
    seed: int
    sample: Sample
    solved_by: str | None
    """Method that solved it, ``generator`` without strategies, ``None`` if unsolved."""
    offered_lemmas: int
    events: tuple[EventEnvelope, ...]


class FrozenKnowledge:
    """In-memory ``KnowledgeSource`` with a fixed set of verified theorems."""

    def __init__(self, entries: Sequence[tuple[KnowledgeObject, str]]) -> None:
        self._objects = {obj.object_id: obj for obj, _ in entries}
        self._statements = {obj.object_id: statement for obj, statement in entries}

    def get(self, object_id: UUID) -> KnowledgeObject | None:
        return self._objects.get(object_id)

    def objects(self) -> list[KnowledgeObject]:
        return list(self._objects.values())

    def edges(self) -> list[KnowledgeEdge]:
        return []

    def edges_from(self, object_id: UUID) -> list[KnowledgeEdge]:
        return []

    def edges_to(self, object_id: UUID) -> list[KnowledgeEdge]:
        return []

    def statement(self, object_id: UUID) -> str | None:
        return self._statements.get(object_id)

    def validity(self, object_id: UUID) -> ValidityScope:
        return UNRESTRICTED


def knowledge_from(cells: Sequence[Cell], artifacts: ArtifactStore) -> FrozenKnowledge:
    """The theorems E04 verified in ``cells``, with their verification archives."""
    from mathlab.engines.lean_check import theorem_name
    from mathlab.engines.verification_archive import VerificationManifest

    entries: list[tuple[KnowledgeObject, str]] = []
    for cell in cells:
        for event in cell.events:
            if event.type != "proof.step.verified" or event.run_id is None:
                continue
            step = validate_payload(event)
            assert isinstance(step, ProofStepVerified)
            if step.artifact is None:
                continue
            manifest = VerificationManifest.model_validate_json(artifacts.get(step.artifact))
            lean_code = manifest.target.lean_code
            obj = KnowledgeObject(
                object_id=uuid5(event.run_id, str(step.step_id)),
                object_class=ObjectClass.THEOREM,
                name=theorem_name(lean_code),
                content={"verification_result_id": str(manifest.verification_result_id)},
                source_id=event.run_id,
                proof_artifact_id=step.artifact,
                verification_status=VerificationStatus.VERIFIED,
                created_at=event.timestamp,
            )
            entries.append((obj, statement_text(lean_code)))
    return FrozenKnowledge(entries)


class _CountingModel:
    """Counts every model call into a file, also those of runs that are not stored."""

    def __init__(self, model: ModelAdapter, ledger: Path) -> None:
        self._model = model
        self._ledger = ledger

    @property
    def info(self):  # type: ignore[no-untyped-def]
        return self._model.info

    async def complete(self, request: ModelRequest, ctx: RequestContext) -> ModelCall:
        self._ledger.write_text(str(used_calls(self._ledger) + 1), encoding="utf-8")
        return await self._model.complete(request, ctx)


def used_calls(ledger: Path) -> int:
    return int(ledger.read_text(encoding="utf-8")) if ledger.exists() else 0


@dataclass(frozen=True)
class Setup:
    """Everything a sample needs; the caller decides model, checkers and archive."""

    targets: Mapping[str, ConfirmedStatement]
    """Confirmed target per task id, the same for every variant."""
    model: Callable[[], ModelAdapter]
    checker: VerificationEngine
    lemma_checker: tuple[LemmaTargets, VerificationEngine]
    verification: Callable[[], Agent]
    registry: MethodRegistry
    artifacts: ArtifactStore
    model_name: str
    fingerprint: Mapping[str, str] = field(default_factory=dict)
    """Further settings the samples depend on, e.g. CLI version and Lean image."""
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    monotonic: Callable[[], float] = time.monotonic


def _check_alive(events: Sequence[EventEnvelope]) -> None:
    for event in events:
        if (
            event.type == "agent.status.changed"
            and event.payload["status"] == AgentStatus.FAILED.value
        ):
            raise BrokenRunError(str(event.payload.get("reason")))


def _generator_sample(
    config: AblationConfig,
    setup: Setup,
    target: ConfirmedStatement,
    model: ModelAdapter,
    knowledge: TargetLemmas | None,
    label: str,
) -> tuple[Sample, list[EventEnvelope], str | None]:
    agent = TacticGenerator(
        model,
        setup.checker,
        model_name=setup.model_name,
        max_proposals=config.proposals,
        knowledge=knowledge,
    )
    sample, events = execute(
        agent, target, setup.verification(), BUDGET, label, uuid4(), setup.clock,
        setup.monotonic, inputs={"candidates": list(DIRECT_PORTFOLIO if config.portfolio else ())},
    )  # fmt: skip
    _check_alive(events)
    return sample, events, "generator" if sample.outcome is SampleOutcome.SOLVED else None


def _allocation_sample(
    config: AblationConfig,
    setup: Setup,
    target: ConfirmedStatement,
    model: ModelAdapter,
    knowledge: TargetLemmas | None,
    label: str,
) -> tuple[Sample, list[EventEnvelope], str | None]:
    """The strategies in order until one solves the target; their costs add up."""
    agents = strategy_agents(
        setup.registry,
        model,
        setup.checker,
        model_name=setup.model_name,
        lemmas=setup.lemma_checker,
        methods=COMPARISON_METHODS,
        max_proposals=config.proposals,
        knowledge=knowledge,
        clock=setup.clock,
    )
    per_strategy = BUDGET.model_copy(update={"model_calls": config.proposals})
    samples: list[Sample] = []
    events: list[EventEnvelope] = []
    solved_by = None
    for method in config.methods:
        if not applicable(agents[method], target):
            continue
        sample, run_events = execute(
            agents[method], target, setup.verification(), per_strategy, f"{label}-{method}",
            uuid4(), setup.clock, setup.monotonic,
        )  # fmt: skip
        _check_alive(run_events)
        samples.append(sample)
        events.extend(run_events)
        if sample.outcome is SampleOutcome.SOLVED:
            solved_by = method
            break
    outcomes = {s.outcome for s in samples}
    if solved_by is not None:
        outcome = SampleOutcome.SOLVED
    elif outcomes <= {SampleOutcome.FAILED}:
        outcome = SampleOutcome.FAILED
    else:
        outcome = SampleOutcome.CENSORED
    runtime = sum(s.runtime_seconds for s in samples)
    tokens = [s.cost.tokens for s in samples if s.cost.tokens is not None]
    combined = Sample(
        problem_id=target.problem_id,
        budget=BUDGET,
        outcome=outcome,
        runtime_seconds=runtime,
        cost=Cost(
            model_calls=sum(s.cost.model_calls for s in samples),
            tokens=sum(tokens) if tokens else None,
            runtime_seconds=runtime,
        ),
        failure_class=samples[-1].failure_class
        if outcome is SampleOutcome.FAILED and samples
        else None,
    )
    return combined, events, solved_by


def run_cell(
    config: AblationConfig,
    task: str,
    seed: int,
    setup: Setup,
    knowledge: FrozenKnowledge | None,
    run_problem: Callable[[UUID], UUID | None],
    ledger: Path,
) -> Cell:
    """One sample of ``config`` on ``task``.

    Raises:
        BrokenRunError: If an agent crashed.
        ValueError: If ``config`` reads the graph and ``knowledge`` is missing.
    """
    target = setup.targets[task]
    lemmas = None
    if config.graph:
        if knowledge is None:
            raise ValueError(f"variant {config.name} needs the knowledge graph")
        lemmas = blind_reuse(knowledge, setup.artifacts, target, run_problem=run_problem)
    offered = 0 if lemmas is None else len(lemmas.find(target.lean_code))
    model = _CountingModel(setup.model(), ledger)
    sample_of = _allocation_sample if config.methods else _generator_sample
    sample, events, solved_by = sample_of(
        config, setup, target, model, lemmas, f"{config.name}-{task}-{seed}"
    )
    return Cell(
        variant=config.name,
        task=task,
        seed=seed,
        sample=sample,
        solved_by=solved_by,
        offered_lemmas=offered,
        events=tuple(events),
    )


def _check_settings(work: Path, tasks: Sequence[str], seeds: Sequence[int], setup: Setup) -> None:
    """Stored samples and the graph are only reused under the settings that made them."""
    current = json.dumps(
        {
            "model": setup.model_name,
            "fingerprint": dict(setup.fingerprint),
            "variants": {n: c.model_dump(mode="json") for n, c in VARIANTS.items()},
            "budget": BUDGET.model_dump(mode="json"),
            "prompts": [PROMPT_VERSION, STRATEGY_PROMPT_VERSION],
            "portfolio": DIRECT_PORTFOLIO,
            "tasks": list(tasks),
            "seeds": list(seeds),
        },
        sort_keys=True,
    )
    path = work / "settings.json"
    if not path.exists():
        path.write_text(current, encoding="utf-8")
    elif path.read_text(encoding="utf-8") != current:
        raise ValueError(f"{work} holds samples of other settings, use a new work directory")


def run_ablations(
    variants: Sequence[str],
    tasks: Sequence[str],
    seeds: Sequence[int],
    setup: Setup,
    work: Path,
    *,
    max_model_calls: int,
    progress: Callable[[Cell], None] = lambda cell: None,
) -> dict[str, list[Cell]]:
    """The samples of ``variants``, the seed variants first; stored samples are not run again.

    A variant that reads the graph brings the seed variants with it.

    Raises:
        KeyError: Unknown variant.
        CallLimitError: The next sample could pass ``max_model_calls``.
        BrokenRunError: An agent crashed; finished samples stay stored.
        ValueError: ``work`` holds samples of other settings.
    """
    selected = [VARIANTS[name] for name in variants]
    if any(c.graph for c in selected):
        selected += [VARIANTS[name] for name in SEED_VARIANTS]
    order = sorted(
        {c.name: c for c in selected}.values(),
        key=lambda c: (c.name not in SEED_VARIANTS, list(VARIANTS).index(c.name)),
    )
    directory = work / "cells"
    directory.mkdir(parents=True, exist_ok=True)
    _check_settings(work, tasks, seeds, setup)
    ledger = work / "model_calls.txt"
    cells: dict[str, list[Cell]] = {}
    problems: dict[UUID, UUID] = {}
    graph: FrozenKnowledge | None = None
    for config in order:
        if config.graph and graph is None:
            graph = knowledge_from(
                [cell for name in SEED_VARIANTS for cell in cells[name]], setup.artifacts
            )
        cells[config.name] = []
        for task in tasks:
            for seed in seeds:
                path = directory / f"{config.name}-{task}-{seed}.json"
                if path.exists():
                    cell = Cell.model_validate_json(path.read_bytes())
                    if cell.sample.problem_id != setup.targets[task].problem_id:
                        raise ValueError(f"{path} belongs to another target of {task}")
                else:
                    if used_calls(ledger) + config.worst_model_calls > max_model_calls:
                        raise CallLimitError(
                            f"{used_calls(ledger)} model calls used, limit {max_model_calls}"
                        )
                    cell = run_cell(config, task, seed, setup, graph, problems.get, ledger)
                    partial = path.with_suffix(".partial")
                    partial.write_text(cell.model_dump_json(), encoding="utf-8")
                    partial.replace(path)
                for event in cell.events:
                    if event.run_id is not None:
                        problems[event.run_id] = cell.sample.problem_id
                cells[config.name].append(cell)
                progress(cell)
    return cells


class VariantResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    config: AblationConfig
    evaluation_run: EvaluationRun
    seeds: tuple[SeededReport, ...]
    against_baseline: ComparisonReport | None
    """This variant minus ``full`` in success rate; ``None`` for ``full`` or with one seed."""
    solved: int
    samples: int
    solved_by_induction: int
    """Solved through base case and step, whose composition is not checked again."""
    model_calls: int
    runtime_seconds: float
    reused_steps: int
    samples_with_offered_lemmas: int
    solved_per_task: dict[str, int]
    solved_by: dict[str, int]
    """Solved samples per solver: ``generator`` or the method of the strategy."""


def _reusing_steps(events: Sequence[EventEnvelope]) -> int:
    """Verified steps that cite at least one reused lemma."""
    steps: dict[str, list[EventEnvelope]] = {}
    for event in events:
        if "step_id" in event.payload:
            steps.setdefault(str(event.payload["step_id"]), []).append(event)
    return sum(bool(reuse_counts(of_step)) for of_step in steps.values())


def evaluate(
    cells: Mapping[str, Sequence[Cell]],
    *,
    model: str,
    checker: str,
    created: datetime,
) -> list[VariantResult]:
    """Metrics per variant and the difference of each to ``full``."""
    seeded: dict[str, tuple[SeededReport, ...]] = {
        name: tuple(
            SeededReport(
                seed=seed,
                report=report([c.sample for c in group if c.seed == seed], (1,)),
            )
            for seed in sorted({c.seed for c in group})
        )
        for name, group in cells.items()
    }
    results = []
    for name in (n for n in VARIANTS if n in cells):
        group = cells[name]
        comparison = None
        if name != BASELINE and BASELINE in seeded and len(seeded[name]) > 1:
            comparison = compare(seeded[name], seeded[BASELINE])
        solved = [c for c in group if c.sample.outcome is SampleOutcome.SOLVED]
        per_task = Counter(c.task for c in solved)
        metrics: dict[str, JsonValue] = {
            "seeds": [s.model_dump(mode="json") for s in seeded[name]],
            "against_full": None if comparison is None else comparison.model_dump(mode="json"),
        }
        results.append(
            VariantResult(
                config=VARIANTS[name],
                evaluation_run=EvaluationRun(
                    id=uuid4(),
                    version=1,
                    created_at=created,
                    benchmark_id=BENCHMARK_ID,
                    benchmark_version="v1",
                    attempt_ids=tuple(
                        dict.fromkeys(
                            UUID(str(e.payload["attempt_id"]))
                            for c in group
                            for e in c.events
                            if e.type == "proof.step.proposed"
                        )
                    ),
                    configuration={
                        "variant": VARIANTS[name].model_dump(mode="json"),
                        "tasks": list[JsonValue](sorted({c.task for c in group})),
                        "seeds": list[JsonValue](sorted({c.seed for c in group})),
                        "budget": BUDGET.model_dump(mode="json"),
                        "model": model,
                        "checker": checker,
                    },
                    metrics=metrics,
                ),
                seeds=seeded[name],
                against_baseline=comparison,
                solved=len(solved),
                samples=len(group),
                solved_by_induction=sum(c.solved_by == INDUCTION_METHOD for c in solved),
                model_calls=int(sum(c.sample.cost.model_calls for c in group)),
                runtime_seconds=sum(c.sample.runtime_seconds for c in group),
                reused_steps=sum(_reusing_steps(c.events) for c in group),
                samples_with_offered_lemmas=sum(c.offered_lemmas > 0 for c in group),
                solved_per_task={t: per_task[t] for t in sorted({c.task for c in group})},
                solved_by=dict(Counter(str(c.solved_by) for c in solved)),
            )
        )
    return results


def markdown(
    results: Sequence[VariantResult], *, model: str, checker: str, created: datetime
) -> str:
    """The evaluation as a Markdown report (German prose, as all documentation)."""
    tasks = sorted(results[0].solved_per_task)
    seeds = len(results[0].seeds)
    lines = [
        "# Ablationsstudien (M4)",
        "",
        f"Erzeugt am {created:%Y-%m-%d} mit `python -m mathlab.benchmarks.ablations` (F-11.11).",
        "",
        f"- Aufgaben: {', '.join(tasks)} aus der Golden Suite M1 v1, {seeds} Wiederholung(en) je "
        "Variante",
        f"- Budget je Stichprobe: höchstens {BUDGET.model_calls} Modellvorschläge, Laufzeit "
        f"{BUDGET.runtime_seconds:.0f} s je Lauf. Die Strategiezuteilung stellt je Teilziel einen "
        f"Vorschlag und braucht bei Induktion bis zu {ALLOCATION_WORST_CALLS}.",
        f"- Modell: {model}",
        f"- Prüfer: {checker}, mit Verifikations-Cache. Die Laufzeiten sind deshalb zwischen den "
        "Varianten nicht vergleichbar.",
        "- Graph: die von E04 verifizierten Sätze der Varianten `symbolic_only` und `llm_only`, "
        "vor den übrigen Varianten eingefroren. Lemmas derselben Aufgabe bleiben verborgen "
        "(ADR-0013).",
        "",
        "| Variante | Ablation | gelöst | Differenz zu `full` (95 %) | Modellaufrufe | "
        "wiederverwendete Schritte | Stichproben mit Lemma-Angebot |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in results:
        c = r.against_baseline
        difference = (
            "—"
            if c is None
            else f"{c.difference_mean:+.2f} [{c.difference_ci_low:+.2f}, "
            f"{c.difference_ci_high:+.2f}]"
        )
        lines.append(
            f"| `{r.config.name}` | {r.config.description} | {r.solved}/{r.samples} | "
            f"{difference} | {r.model_calls} | {r.reused_steps} | "
            f"{r.samples_with_offered_lemmas} |"
        )
    lines += ["", "| Aufgabe | " + " | ".join(f"`{r.config.name}`" for r in results) + " |"]
    lines.append("| --- |" + " --- |" * len(results))
    for task in tasks:
        cells = [f"{r.solved_per_task[task]}/{seeds}" for r in results]
        lines.append(f"| {task} | " + " | ".join(cells) + " |")
    induction = sum(r.solved_by_induction for r in results)
    lines += ["", "## Grenzen", ""]
    if any(r.config.name == BASELINE and r.solved == r.samples for r in results):
        lines.append(
            "- `full` löst jede Stichprobe. Für dieses Modell sind die Aufgaben zu leicht, um "
            "Ablationen zu unterscheiden, die seine Vorschläge nur verändern (F-11.18). Ein "
            "Intervall der Breite null heißt hier, dass beide Seiten an der Obergrenze liegen."
        )
    lines += [
        f"- Die Intervalle erfassen nur die Streuung zwischen den {seeds} Wiederholungen, nicht "
        f"die Unsicherheit durch die Auswahl der {len(tasks)} Aufgaben. Ein schmales Intervall "
        "ist deshalb keine hohe Sicherheit, und eines um null belegt keine Gleichheit.",
        "- Portfolio und Prüfer sind deterministisch. Streuung entsteht nur durch das Modell.",
        "- Das Portfolio enthält Beweise, die für einzelne Aufgaben der Suite von Hand "
        "geschrieben wurden, so den Beweis aus ARCH §15.2 für g08. `symbolic_only` und jede "
        "Variante mit Portfolio profitieren davon, obwohl die Läufe `BLIND_REDISCOVERY` sind.",
        f"- {induction} Lösung(en) stammen aus der Induktion. Dort sind Anfang und Schritt je als "
        "Lemma verifiziert, die Zusammensetzung zum Ziel wird nicht erneut geprüft.",
        "- Ohne Critic, ohne Memory und ohne RL ist nicht ausgewertet, weil diese Teile noch "
        "nicht in Beweisläufe eingreifen (F-11.17).",
    ]
    for r in results:
        if r.config.methods and r.solved:
            first = r.solved_by.get(r.config.methods[0], 0)
            used = ", ".join(f"`{m}` {n}" for m, n in sorted(r.solved_by.items()))
            lines.append(f"- `{r.config.name}`, Lösungen je Strategie: {used}.")
            if first == r.samples:
                lines.append(
                    f"- In `{r.config.name}` löst die erste Strategie jede Stichprobe, die übrigen "
                    "liefen nie. Die Zuteilung selbst ist damit nicht geprüft: gemessen sind "
                    "Prompt, Portfolio und Vorschlagsgrenze der ersten Strategie (F-11.18)."
                )
    lines.append("")
    return "\n".join(lines)


def load_targets(work: Path, tasks: Sequence[GoldenTask]) -> dict[str, ConfirmedStatement]:
    """The confirmed targets of ``work``, confirmed once so stored samples keep matching."""
    path = work / "targets.json"
    stored = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    targets = {key: ConfirmedStatement.model_validate_json(value) for key, value in stored.items()}
    for task in tasks:
        if task.id not in targets:
            targets[task.id] = confirm_task(task, datetime.now(UTC))
    work.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({k: v.model_dump_json() for k, v in targets.items()}), encoding="utf-8"
    )
    return targets


def main(argv: Sequence[str] | None = None) -> int:
    """Run the ablations against the Lean image and the Claude CLI and write the report."""
    from mathlab.agents.verification_agent import VerificationAgent
    from mathlab.engines.lean_check import TOOLCHAIN, LeanChecker
    from mathlab.engines.verification_cache import (
        CachedChecker,
        Dependencies,
        VerificationCache,
    )
    from mathlab.methods.registry import CATALOGUE
    from mathlab.model_adapter import CLAUDE_CLI, ClaudeCliAdapter
    from mathlab.storage.artifacts import FileSystemArtifactStore

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--image", required=True, help="Lean image, e.g. mathlab-lean:latest")
    parser.add_argument("--work", type=Path, required=True, help="samples, archive and cache")
    parser.add_argument("--cli-version", required=True)
    parser.add_argument("--cli-executable", default=CLAUDE_CLI)
    parser.add_argument("--model", required=True)
    parser.add_argument("--output", type=Path, default=REPORT_DIR)
    parser.add_argument(
        "--variant", action="append", choices=list(VARIANTS), help="repeatable; default: all"
    )
    parser.add_argument("--tasks", nargs="+", default=list(DEFAULT_TASKS))
    parser.add_argument("--seeds", type=int, default=2)
    parser.add_argument("--max-model-calls", type=int, default=300)
    args = parser.parse_args(argv)

    golden = {t.id: t for t in load_golden(GOLDEN_M1).tasks}
    targets = load_targets(args.work, [golden[t] for t in args.tasks])
    confirmed = {s.id: s for s in targets.values()}
    store = FileSystemArtifactStore(args.work / "artifacts")
    cache = VerificationCache(args.work / "cache")
    dependencies = Dependencies(toolchain=TOOLCHAIN, packages={})
    lemmas = LemmaTargets(TOOLCHAIN)
    checker = CachedChecker(
        LeanChecker(args.image, targets=confirmed.get), store, cache, dependencies
    )
    lemma_checker = CachedChecker(
        LeanChecker(args.image, targets=lemmas.get), store, cache, dependencies
    )
    registry = MethodRegistry()
    registry.load_directory(CATALOGUE)
    setup = Setup(
        targets=targets,
        model=lambda: ClaudeCliAdapter(args.cli_version, executable=args.cli_executable),
        checker=checker,
        lemma_checker=(lemmas, lemma_checker),
        verification=lambda: VerificationAgent(checker, store, lemma_checker=lemma_checker),
        registry=registry,
        artifacts=store,
        model_name=args.model,
        fingerprint={"cli_version": args.cli_version, "image": args.image},
    )
    cells = run_ablations(
        args.variant or list(VARIANTS),
        args.tasks,
        range(1, args.seeds + 1),
        setup,
        args.work,
        max_model_calls=args.max_model_calls,
        progress=lambda c: print(
            f"{c.variant} {c.task} seed {c.seed}: {c.sample.outcome.value}, "
            f"{c.sample.cost.model_calls:.0f} model calls",
            flush=True,
        ),
    )
    now = datetime.now(UTC)
    model = f"{args.model} über die Claude-CLI {args.cli_version}"
    described = f"Lean {TOOLCHAIN}"
    results = evaluate(cells, model=model, checker=described, created=now)
    args.output.mkdir(parents=True, exist_ok=True)
    for r in results:
        path = args.output / f"{r.config.name}.json"
        path.write_text(r.evaluation_run.model_dump_json(indent=2) + "\n", encoding="utf-8")
    text = markdown(results, model=model, checker=described, created=now)
    (args.output / "README.md").write_text(text, encoding="utf-8")
    print(f"report written to {args.output}, {used_calls(args.work / 'model_calls.txt')} calls")
    return 0


__all__ = [
    "BENCHMARK_ID",
    "BUDGET",
    "VARIANTS",
    "AblationConfig",
    "BrokenRunError",
    "CallLimitError",
    "Cell",
    "FrozenKnowledge",
    "Setup",
    "VariantResult",
    "evaluate",
    "knowledge_from",
    "load_targets",
    "main",
    "markdown",
    "run_ablations",
    "run_cell",
]

if __name__ == "__main__":
    raise SystemExit(main())
