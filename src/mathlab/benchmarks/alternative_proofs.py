"""Alternative proofs and method diversity (ARCH §3.3, §7.4, §15.2; UI §12.2; F-08.10).

After a first proof, ``find_alternatives`` runs every other executable method strategy (F-06.03)
on the same confirmed target in ``ALTERNATIVE_PROOF`` mode, each in its own orchestrator run with
the Verification Agent. A route counts only when the checker verified it: the target directly
(``proof.step.verified``) or every obligation of the method (``lemma.verified`` for each
``lemma.discovered``).

Different texts are not necessarily different methods (ARCH §3.3). The diversity measure
therefore compares two features of a verified route, never its text:

* the **method** (catalogue id), and
* the **structure**: the sequence of tactic names of the verified proof scripts, without
  identifiers, terms, lemma names or whitespace.

The distance of two routes is 0 when method and structure agree, 0.5 when one of them differs and
1 when both differ. ``DiversityMeasure`` stores the number of distinct methods and structures and
the mean pairwise distance (0 for fewer than two routes). ``AlternativeProofReport`` is stored as
JSON next to the benchmark reports; ``main`` writes it for a golden task with the Lean image.
"""

import argparse
import itertools
import re
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from mathlab.agents.strategy_agents import StrategyAgent
from mathlab.benchmarks.benchmark_metrics import SampleOutcome
from mathlab.benchmarks.golden_suite import confirm_task
from mathlab.benchmarks.strategy_comparison import _applicable, execute
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.event import EventEnvelope
from mathlab.core.run import OperatingMode
from mathlab.core.target import ConfirmedStatement
from mathlab.orchestrator import Agent
from mathlab.problems.golden import GOLDEN_M1, REPO_ROOT, load_golden
from mathlab.run_metrics import RunMetrics, rebuild_run_metrics

REPORT_DIR = REPO_ROOT / "benchmarks" / "reports" / "alternative-proofs-m2"
MEASURE_VERSION = "method-structure-v1"
"""Version of the distance definition; a change of the measure needs a new version."""

_SEPARATOR = re.compile(r"\n|;|<;>|\bby\b")
_LEADING = re.compile(r"\s*([a-z_][a-z_']*[?!]?)")
_NOT_TACTICS = frozenset({"by", "at", "with", "fun", "using", "only", "then", "else"})


class ProofRoute(BaseModel):
    """A verified proof of the target by one method."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    method: str = Field(min_length=1)
    proofs: tuple[str, ...] = Field(min_length=1)
    """Verified proof scripts in the order they were proposed (one per part)."""
    structure: tuple[str, ...]
    """Tactic names of ``proofs`` (see :func:`structure`)."""
    metrics: RunMetrics | None = None
    """Metrics of the run that found the route (F-09.05); ``None`` if not taken from a run."""


class DiversityMeasure(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    version: str = MEASURE_VERSION
    routes: int = Field(ge=0)
    methods: int = Field(ge=0)
    """Distinct methods among the routes."""
    structures: int = Field(ge=0)
    """Distinct proof structures among the routes."""
    mean_distance: float = Field(ge=0.0, le=1.0)


class AlternativeProofReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    problem_id: UUID
    statement_hash: str
    created_at: datetime
    mode: OperatingMode
    first_method: str | None
    """Method of the first proof; ``None`` when every method was tried as an alternative."""
    routes: tuple[ProofRoute, ...]
    unproved: tuple[str, ...]
    """Methods that ran or were not applicable without a verified route."""
    diversity: DiversityMeasure


def structure(proofs: Sequence[str]) -> tuple[str, ...]:
    """The tactic names of ``proofs``: the leading word of every tactic, nothing else.

    Lemma names (``Finset.sum_range_succ``), terms and hypotheses are not lowercase words at a
    tactic position and are dropped, so renaming or reformatting a proof leaves it unchanged.
    """
    names: list[str] = []
    for proof in proofs:
        for segment in _SEPARATOR.split(proof):
            match = _LEADING.match(segment)
            if match and match.group(1) not in _NOT_TACTICS:
                names.append(match.group(1))
    return tuple(names)


def distance(a: ProofRoute, b: ProofRoute) -> float:
    """0 for the same method and structure, 0.5 if one differs, 1 if both differ."""
    return ((a.method != b.method) + (a.structure != b.structure)) / 2


def diversity(routes: Sequence[ProofRoute]) -> DiversityMeasure:
    pairs = list(itertools.combinations(routes, 2))
    mean = sum(distance(a, b) for a, b in pairs) / len(pairs) if pairs else 0.0
    return DiversityMeasure(
        routes=len(routes),
        methods=len({r.method for r in routes}),
        structures=len({r.structure for r in routes}),
        mean_distance=mean,
    )


def verified_route(method: str, events: Sequence[EventEnvelope]) -> ProofRoute | None:
    """The route of a run, or ``None`` unless the target or every obligation was verified.

    A verified script is a proposed step that was not rejected: the tactic generator rejects
    every step the checker does not accept, and stops after the accepted one.
    """
    discovered = {e.payload["lemma_id"] for e in events if e.type == "lemma.discovered"}
    verified = {e.payload["lemma_id"] for e in events if e.type == "lemma.verified"}
    direct = any(e.type == "proof.step.verified" for e in events)
    if not (direct or (discovered and discovered <= verified)):
        return None
    rejected = {e.payload["step_id"] for e in events if e.type == "proof.step.rejected"}
    proofs = tuple(
        str(e.payload["tactic"])
        for e in events
        if e.type == "proof.step.proposed" and e.payload["step_id"] not in rejected
    )
    if not proofs:
        return None
    metrics = rebuild_run_metrics(events).get(events[0].run_id)
    return ProofRoute(method=method, proofs=proofs, structure=structure(proofs), metrics=metrics)


def find_alternatives(
    target: ConfirmedStatement,
    agents: Mapping[str, StrategyAgent],
    verification: Callable[[], Agent],
    *,
    budget: AttemptBudget,
    first: ProofRoute | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    monotonic: Callable[[], float] = time.monotonic,
) -> AlternativeProofReport:
    """Search a verified route per method other than ``first``'s and measure their diversity.

    Args:
        target: Confirmed target; the checkers behind the agents must know it. agents: Strategy
        agent per method id (e.g. :func:`mathlab.agents.strategy_agents.strategy_agents`).
        verification: Fresh Verification Agent for one run. budget: Budget of each alternative run.
        first: The first proof; its method is not searched again and it counts as a route. clock:
        Creation time of runs and report. monotonic: Runtime measurement of the runs.
    """
    routes: list[ProofRoute] = [] if first is None else [first]
    unproved: list[str] = []
    for method_id in sorted(agents):
        if first is not None and method_id == first.method:
            continue
        agent = agents[method_id]
        if not _applicable(agent, target):
            unproved.append(method_id)
            continue
        sample, events = execute(
            agent, target, verification(), budget, f"alternative-{method_id}", uuid4(),
            clock, monotonic, OperatingMode.ALTERNATIVE_PROOF,
        )  # fmt: skip
        route = (
            verified_route(method_id, events) if sample.outcome is SampleOutcome.SOLVED else None
        )
        if route is None:
            unproved.append(method_id)
        else:
            routes.append(route)
    return AlternativeProofReport(
        problem_id=target.problem_id,
        statement_hash=target.statement_hash,
        created_at=clock(),
        mode=OperatingMode.ALTERNATIVE_PROOF,
        first_method=None if first is None else first.method,
        routes=tuple(routes),
        unproved=tuple(unproved),
        diversity=diversity(routes),
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Search all method routes of a golden task with the Lean image and store the report."""
    from mathlab.agents.strategy_agents import strategy_agents
    from mathlab.agents.verification_agent import VerificationAgent
    from mathlab.benchmarks.strategy_comparison import CATALOGUE
    from mathlab.engines.lean_check import TOOLCHAIN, LeanChecker
    from mathlab.methods.registry import MethodRegistry
    from mathlab.model_adapter import FakeModelAdapter
    from mathlab.proofs.lemmas import LemmaTargets
    from mathlab.storage.artifacts import FileSystemArtifactStore

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--image", required=True, help="Lean image, e.g. mathlab-lean:latest")
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=REPORT_DIR)
    parser.add_argument("--task", default="g08")
    args = parser.parse_args(argv)

    task = next(t for t in load_golden(GOLDEN_M1).tasks if t.id == args.task)
    target = confirm_task(task, datetime.now(UTC))
    lemmas = LemmaTargets(TOOLCHAIN)
    checker = LeanChecker(args.image, targets={target.id: target}.get)
    lemma_checker = LeanChecker(args.image, targets=lemmas.get)
    registry = MethodRegistry()
    registry.load_directory(CATALOGUE)
    store = FileSystemArtifactStore(args.artifacts)
    budget = AttemptBudget(model_calls=1, tokens=None, runtime_seconds=1800)
    agents = strategy_agents(
        registry,
        FakeModelAdapter(["by rfl"]),
        checker,
        model_name="replay",
        lemmas=(lemmas, lemma_checker),
        max_proposals=1,
    )
    result = find_alternatives(
        target,
        agents,
        lambda: VerificationAgent(checker, store, lemma_checker=lemma_checker),
        budget=budget,
    )
    args.output.mkdir(parents=True, exist_ok=True)
    text = result.model_dump_json(indent=2) + "\n"
    (args.output / f"{args.task}.json").write_text(text, encoding="utf-8")
    print(text)
    return 0


__all__ = [
    "MEASURE_VERSION",
    "AlternativeProofReport",
    "DiversityMeasure",
    "ProofRoute",
    "distance",
    "diversity",
    "find_alternatives",
    "main",
    "structure",
    "verified_route",
]

if __name__ == "__main__":
    raise SystemExit(main())
