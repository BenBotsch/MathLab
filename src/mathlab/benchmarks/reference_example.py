"""Reference example sum of odd numbers, M2 part (ARCH §15.1 to §15.3, §19 Phase 2; F-11.15).

M1 (F-11.04) verified one induction proof of golden task g08. M2 adds two things:

* **Observation** (ARCH §15.1): ``observe`` runs the ``series`` experiment of the simulation
  workflow (F-05.04): the partial sums of ``2k - 1`` for ``n = 1 … 5`` compared with ``n²``. If
  every row agrees, the table becomes a hypothesis at ``NUMERICALLY_SUPPORTED`` with the
  simulation run as its origin. Agreement is a hint, not a proof; the level stays below every
  formal level (``HypothesisCreated`` allows nothing higher).
* **Separate routes** (ARCH §15.2, §15.3): ``separate_routes`` lets the algebra and the induction
  strategy prove the target, each in its own run with the Verification Agent (F-08.10).

``ReferenceReport`` holds both and is stored as JSON; ``main`` writes it with the Lean and the
numeric image.
"""

import argparse
import asyncio
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, JsonValue

from mathlab.agents.strategy_agents import ALGEBRA_METHOD, INDUCTION_METHOD, StrategyAgent
from mathlab.benchmarks.alternative_proofs import AlternativeProofReport, find_alternatives
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.contracts import RequestContext, SimulationEngine
from mathlab.core.entities import SimulationRun
from mathlab.core.event_types import HypothesisCreated
from mathlab.core.target import ConfirmedStatement
from mathlab.orchestrator import Agent
from mathlab.problems.golden import GOLDEN_M1, REPO_ROOT, load_golden
from mathlab.simulation import SimulationOutcome, SimulationSpec, simulate
from mathlab.storage.artifacts import ArtifactStore

TASK_ID = "g08"
ROUTES = (ALGEBRA_METHOD, INDUCTION_METHOD)
"""The proof methods of ARCH §15.2 and §15.3."""
STATEMENT = "∑_{k=1}^{n} (2k - 1) = n² für alle n ≥ 1"
TABLE = SimulationSpec(
    experiment="series",
    parameters={"term": "2*k - 1", "compare": "n^2", "range": [1, 5]},
    seed=0,
)
"""ARCH §15.1: partial sums for n = 1 … 5 against n²; exact in float64, so no randomness."""
REPORT_DIR = REPO_ROOT / "benchmarks" / "reports" / "reference-odd-sum-m2"


@dataclass(frozen=True)
class Observation:
    simulation: SimulationOutcome
    hypothesis: HypothesisCreated | None
    """``None`` if a row disagrees; the disagreeing rows are the counterexample candidates."""


class ReferenceReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    simulation_run: SimulationRun
    hypothesis: HypothesisCreated | None
    proofs: AlternativeProofReport


async def observe(
    engine: SimulationEngine,
    ctx: RequestContext,
    *,
    problem_id: UUID,
    created_at: datetime,
    store: ArtifactStore | None = None,
) -> Observation:
    """Run the table of ARCH §15.1 and state it as a numerically supported hypothesis."""
    outcome = await simulate(
        engine, TABLE, ctx, problem_id=problem_id, created_at=created_at, store=store
    )
    if outcome.summary.get("violations", 1) != 0:
        return Observation(outcome, None)
    table: list[JsonValue] = [
        {"n": int(row["point"]["n"]), "sum": int(row["value"]), "square": int(row["compare"])}
        for row in outcome.summary["samples"]
    ]
    hypothesis = HypothesisCreated(
        hypothesis_id=uuid4(),
        statement=STATEMENT,
        epistemic_level="NUMERICALLY_SUPPORTED",
        simulation_run_ids=(outcome.run.id,),
        findings={"table": table, "note": "Hinweis, kein allgemeiner Beweis (ARCH §15.1)"},
    )
    return Observation(outcome, hypothesis)


def separate_routes(
    target: ConfirmedStatement,
    agents: Mapping[str, StrategyAgent],
    verification: Callable[[], Agent],
    *,
    budget: AttemptBudget,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> AlternativeProofReport:
    """Algebra and induction prove ``target``, each in its own run (F-08.10)."""
    missing = set(ROUTES) - set(agents)
    if missing:
        raise ValueError(f"missing strategy agents: {sorted(missing)}")
    chosen = {method: agents[method] for method in ROUTES}
    return find_alternatives(target, chosen, verification, budget=budget, clock=clock)


def main(argv: Sequence[str] | None = None) -> int:
    """Observe, prove both routes against the images and store the report."""
    from mathlab.agents.strategy_agents import strategy_agents
    from mathlab.agents.verification_agent import VerificationAgent
    from mathlab.benchmarks.golden_suite import confirm_task
    from mathlab.benchmarks.strategy_comparison import CATALOGUE
    from mathlab.engines.lean_check import TOOLCHAIN, LeanChecker
    from mathlab.methods.registry import MethodRegistry
    from mathlab.model_adapter import FakeModelAdapter
    from mathlab.proofs.lemmas import LemmaTargets
    from mathlab.simulation import NumericEngine
    from mathlab.storage.artifacts import FileSystemArtifactStore

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lean-image", required=True, help="e.g. mathlab-lean:latest")
    parser.add_argument("--numeric-image", required=True, help="e.g. mathlab-numeric:latest")
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=REPORT_DIR)
    args = parser.parse_args(argv)

    task = next(t for t in load_golden(GOLDEN_M1).tasks if t.id == TASK_ID)
    now = datetime.now(UTC)
    target = confirm_task(task, now)
    store = FileSystemArtifactStore(args.artifacts)
    ctx = RequestContext(trace_id=uuid4(), idempotency_key="reference-odd-sum", timeout_seconds=300)
    observation = asyncio.run(
        observe(
            NumericEngine(args.numeric_image),
            ctx,
            problem_id=target.problem_id,
            created_at=now,
            store=store,
        )
    )
    lemmas = LemmaTargets(TOOLCHAIN)
    checker = LeanChecker(args.lean_image, targets={target.id: target}.get)
    lemma_checker = LeanChecker(args.lean_image, targets=lemmas.get)
    registry = MethodRegistry()
    registry.load_directory(CATALOGUE)
    agents = strategy_agents(
        registry,
        FakeModelAdapter(["by rfl"]),
        checker,
        model_name="replay",
        lemmas=(lemmas, lemma_checker),
        max_proposals=1,
    )
    proofs = separate_routes(
        target,
        agents,
        lambda: VerificationAgent(checker, store, lemma_checker=lemma_checker),
        budget=AttemptBudget(model_calls=1, tokens=None, runtime_seconds=1800),
    )
    report = ReferenceReport(
        simulation_run=observation.simulation.run,
        hypothesis=observation.hypothesis,
        proofs=proofs,
    )
    args.output.mkdir(parents=True, exist_ok=True)
    text = report.model_dump_json(indent=2) + "\n"
    (args.output / f"{TASK_ID}.json").write_text(text, encoding="utf-8")
    print(text)
    return 0


__all__ = [
    "ROUTES",
    "STATEMENT",
    "TABLE",
    "Observation",
    "ReferenceReport",
    "main",
    "observe",
    "separate_routes",
]

if __name__ == "__main__":
    raise SystemExit(main())
