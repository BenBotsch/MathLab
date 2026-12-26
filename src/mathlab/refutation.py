# ruff: noqa: RUF001, RUF002  (Lean notation)

"""Workflow E – refutations (ARCH §7.5, §12.3; F-05.06).

The five steps of ARCH §7.5 for a conjecture ``∀ vars, hypotheses → claim``:

1. ``Conjecture`` holds the formalized statement: variables with their domain (``real``,
   ``rational``, ``integer``), hypotheses and claim as relations over ``+ - * / **`` with
   integer exponents. ``check_domains`` rejects unknown domains, undeclared names, functions and
   ``/`` over integers before anything runs.
2. ``special_cases`` checks fixed values (0, ±1, ±1/2, ±2 and every bound from a hypothesis with
   its neighbours) exactly; ``random_cases`` samples with the simulation workflow (F-05.04) and
   rechecks each violation exactly, so a rounding artefact never becomes a candidate.
3. ``smt_cases`` asserts the hypotheses and the negated claim (F-05.03); a ``sat`` model is a
   candidate, ``unknown`` and ``unsat`` give none.
4. ``verify_counterexample`` lets the trusted Lean checker prove
   ``∃ vars, hypotheses ∧ ¬ claim`` with the candidate as witness. Only a complete check yields
   ``counterexample.checked`` with ``VERIFIED``; anything else leaves the candidate unconfirmed.
5. ``refute`` runs the steps and, after a verified counterexample, moves the statement to
   ``REFUTED`` through :func:`mathlab.core.epistemic.transition`. If the claim has a lower bound
   ``x > c`` or ``x ≥ c`` on a single variable, it proposes the restricted conjecture with the
   bound raised above every violation found, and keeps it only if the SMT solver finds no model
   of its negation. The restriction is a new ``CONJECTURED`` hypothesis, not a result.
"""

import math
import re
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import product
from typing import Any
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from mathlab.core.contracts import RequestContext, SimulationEngine, VerifyRequest
from mathlab.core.entities import Counterexample, SimulationRun
from mathlab.core.epistemic import transition
from mathlab.core.event_types import (
    CounterexampleChecked,
    CounterexampleConditions,
    CounterexampleFound,
    HypothesisCreated,
    VariableDomain,
)
from mathlab.core.levels import EpistemicLevel
from mathlab.core.provenance import SourceKind, SourceRef
from mathlab.core.status import VerificationStatus
from mathlab.core.target import ConfirmedStatement, statement_hash
from mathlab.engines.lean_check import TOOLCHAIN, LeanChecker
from mathlab.engines.obligations import (
    ObligationKind,
    ObligationOutcome,
    ProofObligation,
    check_obligation,
)
from mathlab.engines.smt_engine import SmtEngine, SmtRequest, SmtResult, SmtStatus
from mathlab.engines.verification_cache import CachedChecker
from mathlab.proofs.reconstruction import to_lean
from mathlab.simulation import SimulationOutcome, SimulationSpec, simulate
from mathlab.storage.artifacts import ArtifactStore

LEAN_TYPES = {"real": "ℝ", "rational": "ℚ", "integer": "ℤ"}
SMT_SORTS = {"real": "Real", "rational": "Real", "integer": "Int"}
IMPORTS = ("Mathlib",)
SAMPLE_RANGE = 10.0
"""Half-width of the sampled range when a hypothesis gives no bound."""
SAMPLES = 2000

_RELATION = re.compile(r"^(.+?)\s*(==|!=|>=|<=|>|<)\s*(.+)$")
_LEAN_RELATION = {"==": "=", "!=": "≠", ">=": "≥", "<=": "≤", ">": ">", "<": "<"}
_SMT_RELATION = {"==": "=", ">=": ">=", "<=": "<=", ">": ">", "<": "<"}
_TOKEN = re.compile(r"\s*(\d+\.\d+|\d+|[A-Za-z_][A-Za-z0-9_]*|\*\*|[-+*/()])")

Assignment = dict[str, Fraction]
Checker = LeanChecker | CachedChecker


class RefutationError(ValueError):
    """The conjecture cannot be handled (step 1)."""


class Conjecture(BaseModel):
    """``∀ variables, hypotheses → claim`` with explicit domains (step 1)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    statement_id: UUID
    variables: dict[str, str] = Field(min_length=1)
    """Name to domain: ``real``, ``rational`` or ``integer``."""
    hypotheses: tuple[str, ...] = ()
    claim: str = Field(min_length=1)

    @property
    def text(self) -> str:
        names = ", ".join(f"{v} ∈ {LEAN_TYPES[d]}" for v, d in self.variables.items())
        hyps = " ∧ ".join(self.hypotheses)
        return f"∀ {names}{', ' + hyps + ' →' if hyps else ','} {self.claim}"


# --- expressions --------------------------------------------------------------------------------


def _tokens(text: str) -> list[str]:
    tokens, pos, text = [], 0, text.strip()
    while pos < len(text):
        match = _TOKEN.match(text, pos)
        if match is None:
            raise RefutationError(f"unsupported character in {text!r}")
        tokens.append(match[1])
        pos = match.end()
    return tokens


class _Parser:
    """Recursive descent over ``+ - * / **``; returns a tree of tuples."""

    def __init__(self, text: str) -> None:
        self.tokens, self.i, self.text = _tokens(text), 0, text

    def parse(self) -> Any:
        node = self.sum()
        if self.i != len(self.tokens):
            raise RefutationError(f"unexpected {self.tokens[self.i]!r} in {self.text!r}")
        return node

    def peek(self) -> str | None:
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def take(self) -> str:
        token = self.peek()
        if token is None:
            raise RefutationError(f"unexpected end of {self.text!r}")
        self.i += 1
        return token

    def sum(self) -> Any:
        node = self.term()
        while self.peek() in ("+", "-"):
            node = (self.take(), node, self.term())
        return node

    def term(self) -> Any:
        node = self.unary()
        while self.peek() in ("*", "/"):
            node = (self.take(), node, self.unary())
        return node

    def unary(self) -> Any:
        if self.peek() == "-":
            self.take()
            return ("neg", self.unary())
        return self.power()

    def power(self) -> Any:
        base = self.atom()
        if self.peek() == "**":
            self.take()
            exponent = self.take()
            if not exponent.isdigit():
                raise RefutationError(f"exponent must be a natural number in {self.text!r}")
            return ("**", base, int(exponent))
        return base

    def atom(self) -> Any:
        token = self.take()
        if token == "(":
            node = self.sum()
            if self.take() != ")":
                raise RefutationError(f"missing ) in {self.text!r}")
            return node
        if token[0].isdigit():
            return ("num", Fraction(token))
        if token[0].isalpha() or token[0] == "_":
            if self.peek() == "(":
                raise RefutationError(f"function application in {self.text!r}")
            return ("var", token)
        raise RefutationError(f"unexpected {token!r} in {self.text!r}")


def _names(node: Any) -> set[str]:
    if node[0] == "var":
        return {node[1]}
    if node[0] == "num":
        return set()
    if node[0] in ("neg", "**"):
        return _names(node[1])
    return _names(node[1]) | _names(node[2])


def _has_division(node: Any) -> bool:
    if node[0] in ("var", "num"):
        return False
    if node[0] in ("neg", "**"):
        return _has_division(node[1])
    return node[0] == "/" or _has_division(node[1]) or _has_division(node[2])


def _exact(node: Any, env: Assignment) -> Fraction:
    match node:
        case ("num", value):
            return Fraction(value)
        case ("var", name):
            return env[name]
        case ("neg", inner):
            return -_exact(inner, env)
        case ("**", base, exponent):
            return _exact(base, env) ** int(exponent)
        case (op, left, right):
            a, b = _exact(left, env), _exact(right, env)
            if op == "+":
                return a + b
            if op == "-":
                return a - b
            if op == "*":
                return a * b
            if b == 0:
                raise ZeroDivisionError
            return a / b
    raise RefutationError(f"bad node {node!r}")


def _smt_number(value: Fraction, sort: str) -> str:
    suffix = ".0" if sort == "Real" else ""
    n, d = abs(value.numerator), value.denominator
    text = f"{n}{suffix}" if d == 1 else f"(/ {n}{suffix} {d}{suffix})"
    return f"(- {text})" if value < 0 else text


def _smt(node: Any, sort: str) -> str:
    match node:
        case ("num", value):
            return _smt_number(value, sort)
        case ("var", name):
            return str(name)
        case ("neg", inner):
            return f"(- {_smt(inner, sort)})"
        case ("**", base, exponent):
            if exponent == 0:
                return "1.0" if sort == "Real" else "1"
            if exponent == 1:
                return _smt(base, sort)
            return "(* " + " ".join([_smt(base, sort)] * exponent) + ")"
        case (op, left, right):
            return f"({op} {_smt(left, sort)} {_smt(right, sort)})"
    raise RefutationError(f"bad node {node!r}")


@dataclass(frozen=True)
class _Relation:
    text: str
    left: Any
    op: str
    right: Any

    def holds(self, env: Assignment) -> bool:
        a, b = _exact(self.left, env), _exact(self.right, env)
        return {
            "==": a == b,
            "!=": a != b,
            ">=": a >= b,
            "<=": a <= b,
            ">": a > b,
            "<": a < b,
        }[self.op]

    def smt(self, sort: str) -> str:
        left, right = _smt(self.left, sort), _smt(self.right, sort)
        if self.op == "!=":
            return f"(not (= {left} {right}))"
        return f"({_SMT_RELATION[self.op]} {left} {right})"

    def lean(self) -> str:
        match = _RELATION.match(self.text)
        assert match is not None
        left, op, right = match.groups()
        return f"{to_lean(left)} {_LEAN_RELATION[op]} {to_lean(right)}"


def split_relation(text: str) -> tuple[str, str, str]:
    """The left side, the operator and the right side of a relation.

    Raises:
        RefutationError: If ``text`` is no relation.
    """
    match = _RELATION.match(text.strip())
    if match is None:
        raise RefutationError(f"not a relation: {text!r}")
    left, op, right = match.groups()
    return left, op, right


def _relation(text: str) -> _Relation:
    left, op, right = split_relation(text)
    return _Relation(text.strip(), _Parser(left).parse(), op, _Parser(right).parse())


@dataclass(frozen=True)
class _Formal:
    conjecture: Conjecture
    hypotheses: tuple[_Relation, ...]
    claim: _Relation

    def sort(self) -> str:
        """The SMT sort; mixed integer and real variables are not supported."""
        sorts = {SMT_SORTS[d] for d in self.conjecture.variables.values()}
        if len(sorts) != 1:
            raise RefutationError("all variables must share one SMT sort")
        return sorts.pop()

    def violates(self, env: Assignment) -> bool:
        """Whether ``env`` satisfies every hypothesis and falsifies the claim, exactly."""
        try:
            return all(h.holds(env) for h in self.hypotheses) and not self.claim.holds(env)
        except ZeroDivisionError:
            return False

    def confirms(self, env: Assignment) -> bool:
        """Whether ``env`` satisfies every hypothesis and the claim, exactly."""
        try:
            return all(h.holds(env) for h in self.hypotheses) and self.claim.holds(env)
        except ZeroDivisionError:
            return False

    def in_domain(self, env: Assignment) -> bool:
        return all(
            d != "integer" or env[v].denominator == 1 for v, d in self.conjecture.variables.items()
        )


def relation_names(relation: _Relation) -> set[str]:
    """The variables ``relation`` mentions."""
    return _names(relation.left) | _names(relation.right)


def _weight(node: Any) -> int:
    match node:
        case ("num", value):
            return len(str(value))
        case ("var", _):
            return 1
        case ("neg", inner):
            return 1 + _weight(inner)
        case ("**", base, exponent):
            return _weight(base) * max(1, int(exponent))
        case (_, left, right):
            return 1 + _weight(left) + _weight(right)
    raise ValueError(f"bad node {node!r}")


def relation_weight(relation: _Relation) -> int:
    """The size of ``relation`` with every power multiplied out; bounds the cost of a check."""
    return _weight(relation.left) + _weight(relation.right)


class RelationValue(BaseModel):
    """A relation with the exact values of both sides at one assignment."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    relation: str
    left: str | None
    right: str | None
    """``None`` for a side that divides by zero."""
    holds: bool | None
    """``None`` if a side is undefined."""


def evaluate(formal: _Formal, env: Assignment) -> tuple[tuple[RelationValue, ...], RelationValue]:
    """The hypotheses and the claim with the exact values of both sides at ``env``."""

    def side(node: Any) -> str | None:
        try:
            value = _exact(node, env)
        except ZeroDivisionError:
            return None
        try:
            return str(value)
        except ValueError:  # Python refuses to print integers with thousands of digits
            return "too long to print"

    def row(relation: _Relation) -> RelationValue:
        left, right = side(relation.left), side(relation.right)
        defined = left is not None and right is not None
        return RelationValue(
            relation=relation.text,
            left=left,
            right=right,
            holds=relation.holds(env) if defined else None,
        )

    return tuple(map(row, formal.hypotheses)), row(formal.claim)


def check_domains(conjecture: Conjecture) -> _Formal:
    """Step 1: parse and check the conjecture.

    Raises:
        RefutationError: For an unknown domain, an undeclared name, a function, a non-natural
            exponent or ``/`` with integer variables.
    """
    for name, domain in conjecture.variables.items():
        if domain not in LEAN_TYPES:
            raise RefutationError(f"unknown domain {domain!r} of {name}")
        if not name.isidentifier() or name.startswith("_"):
            raise RefutationError(f"invalid variable name {name!r}")
    formal = _Formal(
        conjecture,
        tuple(_relation(h) for h in conjecture.hypotheses),
        _relation(conjecture.claim),
    )
    for relation in (*formal.hypotheses, formal.claim):
        if unknown := relation_names(relation) - set(conjecture.variables):
            raise RefutationError(f"undeclared {sorted(unknown)} in {relation.text!r}")
        if formal.sort() == "Int" and (
            _has_division(relation.left) or _has_division(relation.right)
        ):
            raise RefutationError(f"division over integers in {relation.text!r}")
        relation.lean()
    return formal


# --- steps 2 and 3 ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Candidate:
    assignment: Assignment
    source: SourceRef
    step: str
    """``special``, ``random`` or ``smt``."""

    def json(self) -> dict[str, Any]:
        return {k: _fraction_text(v) for k, v in self.assignment.items()}


def _fraction_text(value: Fraction) -> str | int:
    return value.numerator if value.denominator == 1 else f"{value.numerator}/{value.denominator}"


def _bounds(formal: _Formal, name: str) -> list[tuple[str, Fraction]]:
    """``(op, c)`` for each hypothesis ``name op c`` or ``c op name`` with a constant ``c``."""
    flipped = {">": "<", "<": ">", ">=": "<=", "<=": ">=", "==": "==", "!=": "!="}
    found = []
    for h in formal.hypotheses:
        if h.left == ("var", name) and not _names(h.right):
            found.append((h.op, _exact(h.right, {})))
        elif h.right == ("var", name) and not _names(h.left):
            found.append((flipped[h.op], _exact(h.left, {})))
    return found


def _special_points(formal: _Formal) -> Iterator[Assignment]:
    """Fixed values and hypothesis bounds with neighbours, within the variables' domains."""
    names = list(formal.conjecture.variables)
    values: dict[str, list[Fraction]] = {}
    for name in names:
        base = {Fraction(n, d) for n in (-2, -1, 0, 1, 2) for d in (1, 2)}
        for _, c in _bounds(formal, name):
            base |= {c, c - Fraction(1, 2), c + Fraction(1, 2), c - 1, c + 1}
        values[name] = sorted(base)
    for combo in product(*(values[n] for n in names)):
        env = dict(zip(names, combo, strict=True))
        if formal.in_domain(env):
            yield env


def special_cases(conjecture: Conjecture) -> list[Candidate]:
    """Step 2a: fixed values and hypothesis bounds with neighbours, checked exactly."""
    formal = check_domains(conjecture)
    source = SourceRef(kind=SourceKind.SYMBOLIC_ENGINE, identifier="exact-special-cases")
    return [
        Candidate(env, source, "special") for env in _special_points(formal) if formal.violates(env)
    ]


def confirming_special_points(conjecture: Conjecture) -> int:
    """How many special points satisfy the hypotheses and confirm the claim exactly.

    Zero means that the absence of a counterexample among them says nothing (F-07.08).
    """
    formal = check_domains(conjecture)
    return sum(formal.confirms(env) for env in _special_points(formal))


def _range(formal: _Formal, name: str) -> list[float]:
    low, high = -SAMPLE_RANGE, SAMPLE_RANGE
    for op, c in _bounds(formal, name):
        if op in (">", ">="):
            low = max(low, float(c))
        elif op in ("<", "<="):
            high = min(high, float(c))
    if low >= high:
        high = low + SAMPLE_RANGE
    if low == -SAMPLE_RANGE and high != SAMPLE_RANGE:
        low = high - 2 * SAMPLE_RANGE
    elif high == SAMPLE_RANGE and low != -SAMPLE_RANGE:
        high = low + SAMPLE_RANGE
    return [low, high]


async def random_cases(
    engine: SimulationEngine,
    conjecture: Conjecture,
    ctx: RequestContext,
    *,
    problem_id: UUID,
    created_at: AwareDatetime,
    seed: int = 0,
    store: ArtifactStore | None = None,
) -> tuple[SimulationOutcome, list[Candidate]]:
    """Step 2b: random points; each sampled violation is rechecked exactly.

    Raises:
        RefutationError: If a bound of the hypotheses is too large for the floats of the engine.
    """
    formal = check_domains(conjecture)
    try:
        ranges = {n: _range(formal, n) for n in conjecture.variables}
    except OverflowError as error:
        raise RefutationError("a hypothesis bound is too large to sample") from error
    claim = formal.claim
    match = _RELATION.match(claim.text)
    assert match is not None
    left, op, right = match.groups()
    if op == "!=":
        op, bound_relation = "==", True
    else:
        bound_relation = False
    spec = SimulationSpec(
        experiment="sample",
        parameters={
            "expression": f"({left}) - ({right})",
            "ranges": ranges,
            "samples": SAMPLES,
            "claim": {"relation": op, "bound": 0},
        },
        seed=seed,
        tolerance=0.0,
    )
    outcome = await simulate(
        engine, spec, ctx, problem_id=problem_id, created_at=created_at, store=store
    )
    source = SourceRef(
        kind=SourceKind.SIMULATION, identifier=f"{outcome.run.tool_version}#{outcome.run.id}"
    )
    found: list[Candidate] = []
    if bound_relation:
        return outcome, found
    for row in outcome.counterexamples:
        point = row.get("point") or {}
        env = {k: _rational(float(v), conjecture.variables[k]) for k, v in point.items()}
        if formal.in_domain(env) and formal.violates(env):
            found.append(Candidate(env, source, "random"))
    return outcome, found


def _rational(value: float, domain: str) -> Fraction:
    if domain == "integer":
        return Fraction(round(value))
    return Fraction(value).limit_denominator(10**6)


def smt_script(conjecture: Conjecture, *, negate_claim: bool = True) -> str:
    formal = check_domains(conjecture)
    sort = formal.sort()
    lines = [f"(declare-const {n} {sort})" for n in conjecture.variables]
    lines += [f"(assert {h.smt(sort)})" for h in formal.hypotheses]
    claim = formal.claim.smt(sort)
    lines.append(f"(assert (not {claim}))" if negate_claim else f"(assert {claim})")
    return "\n".join(lines)


def _model_value(value: Any) -> Fraction:
    if isinstance(value, bool):
        raise RefutationError("boolean model value")
    return Fraction(str(value))


async def smt_cases(
    smt: SmtEngine, conjecture: Conjecture, ctx: RequestContext
) -> tuple[SmtResult, list[Candidate]]:
    """Step 3: a model of ``hypotheses ∧ ¬ claim``; ``unknown`` and ``unsat`` give none.

    A model with an irrational value gives none either, because it cannot be checked exactly.
    """
    formal = check_domains(conjecture)
    result = await smt.check(SmtRequest(script=smt_script(conjecture)), ctx)
    if result.status is not SmtStatus.SAT:
        return result, []
    source = SourceRef(
        kind=SourceKind.SYMBOLIC_ENGINE, identifier=f"{result.solver.value}@{result.solver_version}"
    )
    try:
        env = {n: _model_value(result.model.get(n, 0)) for n in conjecture.variables}
    except ValueError:
        return result, []
    if not formal.violates(env):
        return result, []
    return result, [Candidate(env, source, "smt")]


def counterexample_found(conjecture: Conjecture, candidate: Candidate) -> CounterexampleFound:
    """The ``counterexample.found`` payload of ``candidate``; unchecked until step 4."""
    return CounterexampleFound(
        counterexample_id=uuid4(),
        formal_statement_id=conjecture.statement_id,
        assignment=candidate.json(),
        description=f"{candidate.step} case violating {conjecture.text}",
        source=candidate.source,
        conditions=CounterexampleConditions(
            variables=tuple(
                VariableDomain.model_validate({"symbol": name, "domain": domain})
                for name, domain in conjecture.variables.items()
            ),
            hypotheses=conjecture.hypotheses,
            claim=conjecture.claim,
        ),
    )


# --- step 4 -------------------------------------------------------------------------------------


def refutation_target(
    conjecture: Conjecture,
    *,
    problem_id: UUID,
    created_at: AwareDatetime,
    name: str = "counterexample",
) -> ConfirmedStatement:
    """The Lean goal ``∃ vars, hypotheses ∧ ¬ claim``, bound to the conjecture's statement."""
    formal = check_domains(conjecture)
    parts = [f"({h.lean()})" for h in formal.hypotheses] + [f"¬({formal.claim.lean()})"]
    lean_code = f"theorem {name} : ∃ {_binders(conjecture)}, {' ∧ '.join(parts)}"
    return _target(conjecture, lean_code, problem_id, created_at)


def conjecture_target(
    conjecture: Conjecture,
    *,
    problem_id: UUID,
    created_at: AwareDatetime,
    name: str = "conjecture",
) -> ConfirmedStatement:
    """The Lean goal ``∀ vars, hypotheses → claim`` of the conjecture itself (F-25.07).

    Its ``formal_statement_id`` is the conjecture's, so a complete check of it is the
    ``VerificationResult`` that :func:`mathlab.core.epistemic.transition` accepts for
    ``FORMALLY_VERIFIED``.
    """
    formal = check_domains(conjecture)
    parts = [f"({h.lean()})" for h in formal.hypotheses] + [f"({formal.claim.lean()})"]
    lean_code = f"theorem {name} : ∀ {_binders(conjecture)}, {' → '.join(parts)}"
    return _target(conjecture, lean_code, problem_id, created_at)


def _binders(conjecture: Conjecture) -> str:
    return " ".join(f"({v} : {LEAN_TYPES[d]})" for v, d in conjecture.variables.items())


def _target(
    conjecture: Conjecture, lean_code: str, problem_id: UUID, created_at: AwareDatetime
) -> ConfirmedStatement:
    return ConfirmedStatement(
        id=uuid4(),
        version=1,
        created_at=created_at,
        problem_id=problem_id,
        formal_statement_id=conjecture.statement_id,
        lean_code=lean_code,
        imports=IMPORTS,
        toolchain=TOOLCHAIN,
        statement_hash=statement_hash(lean_code, IMPORTS, TOOLCHAIN),
    )


def witness_proof(conjecture: Conjecture, assignment: Assignment) -> str:
    """``⟨w₁, …, by norm_num⟩`` with exact witnesses in the variables' types."""
    witnesses = []
    for name, domain in conjecture.variables.items():
        value = assignment[name]
        text = (
            str(value.numerator)
            if value.denominator == 1
            else (f"{value.numerator} / {value.denominator}")
        )
        witnesses.append(f"(({text}) : {LEAN_TYPES[domain]})")
    return f"⟨{', '.join(witnesses)}, by norm_num⟩"


async def verify_counterexample(
    conjecture: Conjecture,
    candidate: Candidate,
    target: ConfirmedStatement,
    checker: Checker,
    store: ArtifactStore,
    ctx: RequestContext,
    *,
    created_at: AwareDatetime,
    environment_fingerprint: str | None = None,
) -> ObligationOutcome:
    """Step 4: the checker proves ``target`` with the candidate as witness."""
    request = VerifyRequest(
        statement_id=target.id,
        statement_hash=target.statement_hash,
        lean_code=target.lean_code,
        proof_code=witness_proof(conjecture, candidate.assignment),
    )
    obligation = ProofObligation(
        kind=ObligationKind.LEMMA, obligation_id=target.id, request=request
    )
    return await check_obligation(
        checker,
        store,
        obligation,
        ctx,
        result_id=uuid4(),
        created_at=created_at,
        environment_fingerprint=environment_fingerprint,
    )


# --- step 5 -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Refutation:
    conjecture: Conjecture
    level: EpistemicLevel
    """``REFUTED`` only after a verified counterexample; otherwise unchanged."""
    candidates: tuple[Candidate, ...]
    simulation_run: SimulationRun | None
    smt_result: SmtResult | None
    target: ConfirmedStatement | None = None
    check: ObligationOutcome | None = None
    counterexample: Counterexample | None = None
    found: CounterexampleFound | None = None
    checked: CounterexampleChecked | None = None
    restricted: HypothesisCreated | None = None
    rejected: tuple[ObligationOutcome, ...] = field(default=())
    """Checks of candidates the checker did not confirm."""


def _restriction(
    formal: _Formal, candidates: Iterable[Candidate]
) -> tuple[int, str, Fraction] | None:
    """The lower-bound hypothesis to raise above every violation, if there is exactly one."""
    if len(formal.conjecture.variables) != 1:
        return None
    [name] = formal.conjecture.variables
    for index, h in enumerate(formal.hypotheses):
        if h.left == ("var", name) and h.op in (">", ">=") and not _names(h.right):
            values = [c.assignment[name] for c in candidates]
            if not values:
                return None
            top = max(values)
            bound = Fraction(math.ceil(top * 10), 10)
            if bound <= _exact(h.right, {}):
                return None
            return index, name, bound
    return None


async def refute(
    conjecture: Conjecture,
    *,
    current: EpistemicLevel,
    smt: SmtEngine,
    numeric: SimulationEngine,
    checker_for: Callable[[ConfirmedStatement], Checker],
    store: ArtifactStore,
    ctx: RequestContext,
    problem_id: UUID,
    created_at: AwareDatetime,
    seed: int = 0,
) -> Refutation:
    """Run the five steps; the statement becomes ``REFUTED`` only through a checked witness.

    ``checker_for`` builds the trusted checker for the generated goal, so its goal lookup knows
    the target.

    Raises:
        RefutationError: If step 1 rejects the conjecture.
    """
    candidates = special_cases(conjecture)  # step 1 runs first and may raise
    outcome, sampled = await random_cases(
        numeric,
        conjecture,
        ctx,
        problem_id=problem_id,
        created_at=created_at,
        seed=seed,
        store=store,
    )
    smt_result, solved = await smt_cases(smt, conjecture, ctx)
    return await confirm_candidates(
        conjecture,
        [*solved, *candidates, *sampled],
        current=current,
        smt=smt,
        checker_for=checker_for,
        store=store,
        ctx=ctx,
        problem_id=problem_id,
        created_at=created_at,
        simulation_run=outcome.run,
        smt_result=smt_result,
    )


async def confirm_candidates(
    conjecture: Conjecture,
    candidates: Sequence[Candidate],
    *,
    current: EpistemicLevel,
    smt: SmtEngine,
    checker_for: Callable[[ConfirmedStatement], Checker],
    store: ArtifactStore,
    ctx: RequestContext,
    problem_id: UUID,
    created_at: AwareDatetime,
    simulation_run: SimulationRun | None,
    smt_result: SmtResult | None,
) -> Refutation:
    """Steps 4 and 5 for candidates found by steps 2 and 3, for callers that ran those themselves.

    The candidates are not trusted: the statement becomes ``REFUTED`` only through a checked
    witness, exactly as in :func:`refute`. Without candidates nothing runs.

    Raises:
        RefutationError: If step 1 rejects the conjecture.
    """
    formal = check_domains(conjecture)
    result = Refutation(conjecture, current, tuple(candidates), simulation_run, smt_result)
    if not candidates:
        return result
    target = refutation_target(conjecture, problem_id=problem_id, created_at=created_at)
    checker = checker_for(target)
    rejected: list[ObligationOutcome] = []
    for candidate in ordered_candidates(candidates):
        check = await verify_counterexample(
            conjecture, candidate, target, checker, store, ctx, created_at=created_at
        )
        if check.status is not VerificationStatus.VERIFIED or check.result is None:
            rejected.append(check)
            continue
        found = counterexample_found(conjecture, candidate)
        counterexample = Counterexample(
            id=found.counterexample_id,
            version=1,
            created_at=created_at,
            formal_statement_id=conjecture.statement_id,
            assignment=found.assignment,
            description=found.description,
            source=candidate.source,
        )
        level = transition(conjecture.statement_id, current, EpistemicLevel.REFUTED, counterexample)
        checked = CounterexampleChecked(
            counterexample_id=counterexample.id,
            verification_status="VERIFIED",
            verification_result_id=check.result.id,
        )
        restricted = await _restricted(formal, candidates, smt, ctx)
        return Refutation(
            conjecture,
            level,
            tuple(candidates),
            simulation_run,
            smt_result,
            target=target,
            check=check,
            counterexample=counterexample,
            found=found,
            checked=checked,
            restricted=restricted,
            rejected=tuple(rejected),
        )
    return Refutation(
        conjecture,
        current,
        tuple(candidates),
        simulation_run,
        smt_result,
        target=target,
        rejected=tuple(rejected),
    )


def ordered_candidates(candidates: Sequence[Candidate], limit: int = 3) -> list[Candidate]:
    """SMT model first, then the simplest special case and one sampled point."""
    by_step: dict[str, Candidate] = {}
    for candidate in candidates:
        by_step.setdefault(candidate.step, candidate)
    return [by_step[s] for s in ("smt", "special", "random") if s in by_step][:limit]


def restricted_conjecture(
    conjecture: Conjecture, violations: Sequence[Candidate]
) -> Conjecture | None:
    """``conjecture`` with its lower bound raised above every violation.

    ``None`` unless it has one variable with a lower bound ``x > c`` or ``x ≥ c``, and if an exact
    point violates the result or none confirms it. Passing these points is no proof.
    """
    found = _restriction(check_domains(conjecture), violations)
    if found is None:
        return None
    index, name, bound = found
    hypotheses = list(conjecture.hypotheses)
    hypotheses[index] = f"{name} > {_fraction_text(bound)}"
    restricted = conjecture.model_copy(
        update={"statement_id": uuid4(), "hypotheses": tuple(hypotheses)}
    )
    formal = check_domains(restricted)
    # A narrow range may hold no special point, so points close to the new bound are added.
    near = [bound + Fraction(1, 2**k) for k in range(11)]
    near += [(bound + c) / 2 for op, c in _bounds(formal, name) if op in ("<", "<=")]
    points = [*_special_points(formal), *(p for v in near if formal.in_domain(p := {name: v}))]
    if any(formal.violates(p) for p in points) or not any(formal.confirms(p) for p in points):
        return None
    return restricted


async def _restricted(
    formal: _Formal, candidates: Sequence[Candidate], smt: SmtEngine, ctx: RequestContext
) -> HypothesisCreated | None:
    restricted = restricted_conjecture(formal.conjecture, candidates)
    if restricted is None:
        return None
    check = await smt.check(SmtRequest(script=smt_script(restricted)), ctx)
    if check.status is not SmtStatus.UNSAT:
        return None
    return HypothesisCreated(
        hypothesis_id=restricted.statement_id,
        statement=restricted.text,
        findings={
            "restricts": str(formal.conjecture.statement_id),
            "hypotheses": list(restricted.hypotheses),
            "claim": restricted.claim,
            "smt": check.status.value,
        },
    )


__all__ = [
    "Candidate",
    "Conjecture",
    "Refutation",
    "RefutationError",
    "RelationValue",
    "check_domains",
    "confirm_candidates",
    "confirming_special_points",
    "conjecture_target",
    "counterexample_found",
    "evaluate",
    "ordered_candidates",
    "random_cases",
    "refutation_target",
    "refute",
    "relation_weight",
    "restricted_conjecture",
    "smt_cases",
    "smt_script",
    "special_cases",
    "split_relation",
    "verify_counterexample",
    "witness_proof",
]
