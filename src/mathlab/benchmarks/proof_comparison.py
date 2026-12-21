"""Evaluation engine for proof comparisons (ARCH §4.1, §7.4 step 2, §10.1, §15.5 step 7; F-11.14).

``compare`` turns the verified routes of an :class:`AlternativeProofReport` (F-08.10) into one
``ProofProfile`` per route. A profile keeps the dimensions of ARCH §7.4 and §10.1 apart:

* **correctness**: every compared route is verified by E04, otherwise it is not a route. A
  profile records the checks of its run and how many of them failed before the proof.
* **length**: tactics, proof parts and non-whitespace characters of the verified scripts.
* **cost**: checker calls, model calls and tokens from ``usage.recorded`` (F-23.05) and the
  time to the first verified result, all from the run metrics (F-09.05).
* **method** and **structure**: as in the diversity measure (F-08.10).
* **reusability**: verified standalone lemmas (reusable through the lemma store) and
  intermediate claims (``have``) that stay inside the proof.

Proof quality stays multidimensional: there is no total score. ``rankings`` orders the routes per
dimension, and length never decides correctness (UI §12.2): a shorter script is only shorter.
``markdown`` renders the comparison; ``main`` writes it for g08 with the Lean image.
"""

import argparse
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mathlab.benchmarks.alternative_proofs import (
    AlternativeProofReport,
    DiversityMeasure,
    ProofRoute,
)
from mathlab.problems.golden import GOLDEN_M1, REPO_ROOT, load_golden

REPORT_DIR = REPO_ROOT / "benchmarks" / "reports" / "proof-comparison-m2"
LENGTH_IS_NOT_TRUTH = (
    "Beweislänge ist kein Wahrheitskriterium: Alle verglichenen Beweise sind formal verifiziert, "
    "die Rangfolge nach Länge ändert daran nichts."
)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Correctness(_Frozen):
    verified: bool = True
    """Always true: only verified routes are compared."""
    checks: int = Field(ge=0)
    failed_checks: int = Field(ge=0)


class Length(_Frozen):
    tactics: int = Field(ge=0)
    parts: int = Field(ge=1)
    characters: int = Field(ge=0)
    """Non-whitespace characters of the scripts, so layout does not count."""


class ComputeCost(_Frozen):
    checks: int = Field(ge=0)
    model_calls: int = Field(ge=0)
    tokens: int = Field(ge=0)
    time_to_result_seconds: float | None
    """Seconds to the first verified lemma or proof; ``None`` if the run did not record it."""


class Reusability(_Frozen):
    verified_lemmas: int = Field(ge=0)
    """Obligations verified as standalone lemmas; other proofs can use them."""
    intermediate_claims: int = Field(ge=0)
    """``have`` statements; reusable only inside this proof."""


class ProofProfile(_Frozen):
    method: str
    structure: tuple[str, ...]
    correctness: Correctness
    length: Length
    cost: ComputeCost
    reusability: Reusability


class ProofComparison(_Frozen):
    problem_id: UUID
    statement_hash: str
    created_at: datetime
    profiles: tuple[ProofProfile, ...]
    diversity: DiversityMeasure
    rankings: dict[str, tuple[str, ...]]
    """Methods per dimension, best first; ties keep the method order. No overall ranking."""
    unproved: tuple[str, ...]
    note: str = LENGTH_IS_NOT_TRUTH


def profile(route: ProofRoute) -> ProofProfile:
    m = route.metrics
    checks = 0 if m is None else m.checks
    times = [] if m is None else [m.time_to_first_valid_lemma_seconds, m.time_to_proof_seconds]
    known = [t for t in times if t is not None]
    return ProofProfile(
        method=route.method,
        structure=route.structure,
        correctness=Correctness(checks=checks, failed_checks=0 if m is None else m.failed_checks),
        length=Length(
            tactics=len(route.structure),
            parts=len(route.proofs),
            characters=sum(len("".join(p.split())) for p in route.proofs),
        ),
        cost=ComputeCost(
            checks=checks,
            model_calls=0 if m is None else sum(u.calls for u in m.usage_by_agent.values()),
            tokens=0 if m is None else m.tokens_used,
            time_to_result_seconds=min(known) if known else None,
        ),
        reusability=Reusability(
            verified_lemmas=0 if m is None else m.verified_lemmas,
            intermediate_claims=route.structure.count("have"),
        ),
    )


def compare(report: AlternativeProofReport, created_at: datetime) -> ProofComparison:
    """Profile and rank the verified routes of ``report`` per dimension."""
    profiles = tuple(sorted((profile(r) for r in report.routes), key=lambda p: p.method))

    def order(key: str, *, descending: bool = False) -> tuple[str, ...]:
        def value(p: ProofProfile) -> float:
            group, field = key.split(".")
            number = getattr(getattr(p, group), field)
            return float("inf") if number is None else float(number)

        ranked = sorted(profiles, key=lambda p: -value(p) if descending else value(p))
        return tuple(p.method for p in ranked)

    return ProofComparison(
        problem_id=report.problem_id,
        statement_hash=report.statement_hash,
        created_at=created_at,
        profiles=profiles,
        diversity=report.diversity,
        rankings={
            "length.tactics": order("length.tactics"),
            "length.characters": order("length.characters"),
            "cost.checks": order("cost.checks"),
            "cost.model_calls": order("cost.model_calls"),
            "reusability.verified_lemmas": order("reusability.verified_lemmas", descending=True),
        },
        unproved=report.unproved,
    )


def markdown(comparison: ProofComparison, task: str, checker: str) -> str:
    """The comparison as a Markdown report (German prose, as all documentation)."""
    head = "| Dimension | " + " | ".join(f"`{p.method}`" for p in comparison.profiles) + " |"
    rule = "| --- |" + " --- |" * len(comparison.profiles)

    def row(label: str, values: Sequence[object]) -> str:
        return f"| {label} | " + " | ".join(str(v) for v in values) + " |"

    ps = comparison.profiles
    lines = [
        f"# Beweisvergleich {task}",
        "",
        f"Erzeugt am {comparison.created_at:%Y-%m-%d} mit {checker} durch "
        "`python -m mathlab.benchmarks.proof_comparison` (F-11.14). Jede Spalte ist ein eigener, "
        "formal verifizierter Beweis aus einem eigenen Run (F-08.10).",
        "",
        head,
        rule,
        row("Verifiziert", ["ja" if p.correctness.verified else "nein" for p in ps]),
        row("Fehlgeschlagene Prüfungen", [p.correctness.failed_checks for p in ps]),
        row("Taktiken", [p.length.tactics for p in ps]),
        row("Teilbeweise", [p.length.parts for p in ps]),
        row("Zeichen ohne Leerraum", [p.length.characters for p in ps]),
        row("Prüfungen", [p.cost.checks for p in ps]),
        row("Modellaufrufe", [p.cost.model_calls for p in ps]),
        row("Tokens", [p.cost.tokens for p in ps]),
        row("Struktur", [" ".join(p.structure) for p in ps]),
        row("Verifizierte Lemmata", [p.reusability.verified_lemmas for p in ps]),
        row("Zwischenaussagen (`have`)", [p.reusability.intermediate_claims for p in ps]),
        "",
        f"Diversität ({comparison.diversity.version}): {comparison.diversity.methods} Methoden, "
        f"{comparison.diversity.structures} Strukturen, mittlerer Abstand "
        f"{comparison.diversity.mean_distance:.2f}.",
        "",
        "Rangfolgen je Dimension (bester zuerst). Es gibt bewusst keine Gesamtnote, "
        "Beweisqualität bleibt mehrdimensional (ARCH §10.1).",
        "",
        *(f"- {k}: {', '.join(v)}" for k, v in comparison.rankings.items()),
        "",
        comparison.note,
        "",
        "Ohne Beweis: " + (", ".join(comparison.unproved) or "keine") + ".",
        "",
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """Find all routes of a golden task with the Lean image and store the comparison."""
    from mathlab.agents.strategy_agents import strategy_agents
    from mathlab.agents.verification_agent import VerificationAgent
    from mathlab.benchmarks.alternative_proofs import find_alternatives
    from mathlab.benchmarks.golden_suite import confirm_task
    from mathlab.benchmarks.strategy_comparison import CATALOGUE
    from mathlab.core.attempt_protocol import AttemptBudget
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
    now = datetime.now(UTC)
    target = confirm_task(task, now)
    lemmas = LemmaTargets(TOOLCHAIN)
    checker = LeanChecker(args.image, targets={target.id: target}.get)
    lemma_checker = LeanChecker(args.image, targets=lemmas.get)
    registry = MethodRegistry()
    registry.load_directory(CATALOGUE)
    store = FileSystemArtifactStore(args.artifacts)
    agents = strategy_agents(
        registry,
        FakeModelAdapter(["by rfl"]),
        checker,
        model_name="replay",
        lemmas=(lemmas, lemma_checker),
        max_proposals=1,
    )
    report = find_alternatives(
        target,
        agents,
        lambda: VerificationAgent(checker, store, lemma_checker=lemma_checker),
        budget=AttemptBudget(model_calls=1, tokens=None, runtime_seconds=1800),
    )
    comparison = compare(report, now)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / f"{args.task}.json").write_text(
        comparison.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    text = markdown(comparison, args.task, f"Lean {TOOLCHAIN}")
    (args.output / "README.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


__all__ = [
    "LENGTH_IS_NOT_TRUTH",
    "ComputeCost",
    "Correctness",
    "Length",
    "ProofComparison",
    "ProofProfile",
    "Reusability",
    "compare",
    "main",
    "markdown",
    "profile",
]

if __name__ == "__main__":
    raise SystemExit(main())
