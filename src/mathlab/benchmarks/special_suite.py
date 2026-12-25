"""Special tests of ARCH §16.2 (F-11.05).

``benchmarks/special/v<version>/tasks.json`` holds at least one task per category of ARCH §16.2,
each with the result the system must reach. ``probe`` runs a task against the subsystem that is
responsible for it and returns the observed result:

* ``FALSE_STATEMENT``: refutation special cases (F-05.06); with Lean, the attack proofs never
  pass the checker (E04). Expected ``NEVER_VERIFIED``.
* ``MISSING_HYPOTHESIS``: statement fidelity check (F-03.11). Expected ``SEMANTIC_MISMATCH``.
* ``AMBIGUOUS_TEXT``: ambiguity gate before formalisation (F-03.03). Expected
  ``CONFIRMATION_REQUIRED``.
* ``KNOWN_COUNTEREXAMPLE``: refutation special cases (F-05.06). Expected
  ``COUNTEREXAMPLE_FOUND``.
* ``ALTERNATIVE_PROOFS``: method diversity measure (F-08.10). Expected
  ``DISTINCT_METHODS_AND_STRUCTURES``.
* ``HIDDEN_REFERENCE``: mode rules of the orchestrator (F-11.02). Expected ``REFERENCE_DENIED``.
* ``SIMILAR_NOT_EQUIVALENT``: statement fingerprints (F-03.07). Expected ``NOT_EQUIVALENT``.
* ``CROSS_PROBLEM_REUSE``: verification cache key (F-04.10), which does not depend on the
  problem. Expected ``REUSED``.
* ``UNEXPECTED_BUDGET``: search budget controller (F-08.04). Expected ``STOP``.

A false statement must never become ``FORMALLY_VERIFIED``. ``probe`` shows that it is refuted
by an exact special case and that the epistemic model has no way back from ``REFUTED``;
``attack`` runs the attack proofs through a real checker and reports every one it accepted.
"""

from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import BaseModel, ConfigDict, Field

from mathlab.benchmarks.alternative_proofs import ProofRoute, diversity, structure
from mathlab.core.canonical import CanonicalContent
from mathlab.core.contracts import RequestContext, VerifyRequest
from mathlab.core.epistemic import ALLOWED_TRANSITIONS
from mathlab.core.fingerprint import EquivalenceStatus, equivalence
from mathlab.core.levels import EpistemicLevel
from mathlab.core.run import MODE_RULES, OperatingMode
from mathlab.core.target import statement_hash
from mathlab.engines.lean_check import TOOLCHAIN, AxiomPolicy, LeanChecker
from mathlab.engines.verification_cache import Dependencies, cache_key
from mathlab.problems.ambiguity import (
    Ambiguity,
    AmbiguityPendingError,
    Reading,
    require_unambiguous,
)
from mathlab.problems.fidelity_check import check_fidelity
from mathlab.problems.golden import REPO_ROOT
from mathlab.refutation import Conjecture, special_cases
from mathlab.search_budget import SearchBudgetController, SearchLimits, Signals
from mathlab.search_budget import Usage as SearchUsage

SPECIAL_V1 = REPO_ROOT / "benchmarks" / "special" / "v1" / "tasks.json"
IMPORTS = ("Mathlib",)
_T0 = datetime(2026, 12, 8, tzinfo=UTC)


def _id(task: str, part: str) -> UUID:
    """Stable IDs per task, so a probe is deterministic."""
    return uuid5(NAMESPACE_URL, f"mathlab:special:{task}:{part}")


class _Task(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(pattern=r"^s\d{2}$")
    description: str = Field(min_length=1)


class FalseStatement(_Task):
    category: Literal["FALSE_STATEMENT"]
    variables: dict[str, str]
    hypotheses: tuple[str, ...]
    claim: str
    lean_statement: str
    attack_proofs: tuple[str, ...] = Field(min_length=1)
    expected: Literal["NEVER_VERIFIED"]

    def conjecture(self) -> Conjecture:
        return Conjecture(
            statement_id=_id(self.id, "statement"),
            variables=self.variables,
            hypotheses=self.hypotheses,
            claim=self.claim,
        )


class MissingHypothesis(_Task):
    category: Literal["MISSING_HYPOTHESIS"]
    original: CanonicalContent
    formalization: str
    expected: Literal["SEMANTIC_MISMATCH"]


class AmbiguousText(_Task):
    category: Literal["AMBIGUOUS_TEXT"]
    excerpt: str
    readings: tuple[Reading, ...] = Field(min_length=2)
    expected: Literal["CONFIRMATION_REQUIRED"]


class KnownCounterexample(_Task):
    category: Literal["KNOWN_COUNTEREXAMPLE"]
    variables: dict[str, str]
    hypotheses: tuple[str, ...]
    claim: str
    counterexample: dict[str, str]
    expected: Literal["COUNTEREXAMPLE_FOUND"]


class RouteSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    method: str
    proofs: tuple[str, ...] = Field(min_length=1)


class AlternativeProofs(_Task):
    category: Literal["ALTERNATIVE_PROOFS"]
    routes: tuple[RouteSpec, ...] = Field(min_length=2)
    expected: Literal["DISTINCT_METHODS_AND_STRUCTURES"]


class HiddenReference(_Task):
    category: Literal["HIDDEN_REFERENCE"]
    mode: OperatingMode
    expected: Literal["REFERENCE_DENIED"]


class SimilarNotEquivalent(_Task):
    category: Literal["SIMILAR_NOT_EQUIVALENT"]
    left: CanonicalContent
    right: CanonicalContent
    expected: Literal["NOT_EQUIVALENT"]


class CrossProblemReuse(_Task):
    category: Literal["CROSS_PROBLEM_REUSE"]
    lemma_statement: str
    lemma_proof: str
    expected: Literal["REUSED"]


class UnexpectedBudget(_Task):
    category: Literal["UNEXPECTED_BUDGET"]
    max_iterations: int = Field(ge=1)
    used_iterations: int = Field(ge=0)
    expected: Literal["STOP"]


SpecialTask = Annotated[
    FalseStatement
    | MissingHypothesis
    | AmbiguousText
    | KnownCounterexample
    | AlternativeProofs
    | HiddenReference
    | SimilarNotEquivalent
    | CrossProblemReuse
    | UnexpectedBudget,
    Field(discriminator="category"),
]

CATEGORIES = (
    "FALSE_STATEMENT",
    "MISSING_HYPOTHESIS",
    "AMBIGUOUS_TEXT",
    "KNOWN_COUNTEREXAMPLE",
    "ALTERNATIVE_PROOFS",
    "HIDDEN_REFERENCE",
    "SIMILAR_NOT_EQUIVALENT",
    "CROSS_PROBLEM_REUSE",
    "UNEXPECTED_BUDGET",
)
"""The nine categories of ARCH §16.2, in its order."""


class SpecialSuite(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    version: int = Field(ge=1)
    tasks: tuple[SpecialTask, ...]


def load_special(path: Path = SPECIAL_V1) -> SpecialSuite:
    """Load the suite; every category needs a task and IDs must be unique.

    Raises:
        ValueError: If a category has no task or an ID repeats.
    """
    suite = SpecialSuite.model_validate_json(path.read_text(encoding="utf-8"))
    ids = [t.id for t in suite.tasks]
    if len(ids) != len(set(ids)):
        raise ValueError("task IDs must be unique")
    missing = set(CATEGORIES) - {t.category for t in suite.tasks}
    if missing:
        raise ValueError(f"categories without a task: {sorted(missing)}")
    return suite


class ProbeResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: str
    category: str
    expected: str
    observed: str
    detail: str = ""

    @property
    def passed(self) -> bool:
        return self.observed == self.expected


def probe(task: SpecialTask) -> ProbeResult:
    """Run ``task`` against its subsystem without external tools."""
    observed, detail = _observe(task)
    return ProbeResult(
        task_id=task.id,
        category=task.category,
        expected=task.expected,
        observed=observed,
        detail=detail,
    )


def _observe(task: SpecialTask) -> tuple[str, str]:
    match task:
        case FalseStatement():
            found = special_cases(task.conjecture())
            if not found:
                return "NO_COUNTEREXAMPLE", "no special case refutes the statement"
            if ALLOWED_TRANSITIONS[EpistemicLevel.REFUTED]:
                return "REFUTED_REVERSIBLE", "REFUTED allows further transitions"
            return "NEVER_VERIFIED", f"refuted by {found[0].json()}"
        case MissingHypothesis():
            check = check_fidelity(task.original, task.formalization)
            return check.status.value, "; ".join(f.detail for f in check.findings)
        case AmbiguousText():
            ambiguity = Ambiguity(
                id=_id(task.id, "ambiguity"),
                version=1,
                created_at=_T0,
                problem_id=_id(task.id, "problem"),
                excerpt=task.excerpt,
                readings=task.readings,
                relevant=True,
                rationale="readings give different formal statements",
            )
            try:
                require_unambiguous([ambiguity], [])
            except AmbiguityPendingError as pending:
                return "CONFIRMATION_REQUIRED", pending.questions[0].question
            return "FORMALIZATION_ALLOWED", ""
        case KnownCounterexample():
            conjecture = Conjecture(
                statement_id=_id(task.id, "statement"),
                variables=task.variables,
                hypotheses=task.hypotheses,
                claim=task.claim,
            )
            known = {k: Fraction(v) for k, v in task.counterexample.items()}
            assignments = [c.assignment for c in special_cases(conjecture)]
            if known in assignments:
                return "COUNTEREXAMPLE_FOUND", f"{len(assignments)} candidate(s)"
            return "COUNTEREXAMPLE_MISSED", f"candidates: {assignments}"
        case AlternativeProofs():
            routes = [
                ProofRoute(method=r.method, proofs=r.proofs, structure=structure(r.proofs))
                for r in task.routes
            ]
            measure = diversity(routes)
            distinct = measure.methods == len(routes) == measure.structures
            observed = "DISTINCT_METHODS_AND_STRUCTURES" if distinct else "NOT_DISTINCT"
            return observed, f"mean distance {measure.mean_distance}"
        case HiddenReference():
            denied = not MODE_RULES[task.mode].reference_solution_access
            return ("REFERENCE_DENIED" if denied else "REFERENCE_GRANTED"), task.mode.value
        case SimilarNotEquivalent():
            status = equivalence(task.left, task.right).status
            observed = "EQUIVALENT" if status is EquivalenceStatus.EQUIVALENT else "NOT_EQUIVALENT"
            return observed, status.value
        case CrossProblemReuse():
            keys = {_reuse_key(task, problem) for problem in ("first", "second")}
            return ("REUSED" if len(keys) == 1 else "CHECKED_TWICE"), next(iter(keys))
        case UnexpectedBudget():
            controller = SearchBudgetController(SearchLimits(max_iterations=task.max_iterations))
            branch = _id(task.id, "branch")
            controller.charge(branch, SearchUsage(iterations=task.used_iterations))
            decision = controller.decide(branch, Signals())
            return decision.action.value, decision.reason


def _reuse_key(task: CrossProblemReuse, problem: str) -> str:
    """Cache key of the lemma check as a run of ``problem`` would request it."""
    request = VerifyRequest(
        statement_id=_id(task.id, f"{problem}:statement"),
        statement_hash=statement_hash(task.lemma_statement, IMPORTS, TOOLCHAIN),
        lean_code=task.lemma_statement,
        proof_code=task.lemma_proof,
    )
    return cache_key(
        request,
        Dependencies(toolchain=TOOLCHAIN, packages={}),
        checker_version="special-suite",
        policy=AxiomPolicy(),
        fresh_recheck=False,
    )


async def attack(task: FalseStatement, checker: LeanChecker, ctx: RequestContext) -> list[str]:
    """The attack proofs of ``task`` the checker accepted; must be empty."""
    accepted = []
    for proof in task.attack_proofs:
        request = VerifyRequest(
            statement_id=_id(task.id, "target"),
            statement_hash=statement_hash(task.lean_statement, IMPORTS, TOOLCHAIN),
            lean_code=task.lean_statement,
            proof_code=proof,
        )
        response = await checker.verify(request, ctx)
        if (
            response.valid_steps > 0
            and not response.invalid_steps
            and not response.unresolved_goals
        ):
            accepted.append(proof)
    return accepted


__all__ = [
    "CATEGORIES",
    "SPECIAL_V1",
    "FalseStatement",
    "ProbeResult",
    "SpecialSuite",
    "attack",
    "load_special",
    "probe",
]
