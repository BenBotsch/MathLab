# ruff: noqa: RUF001, RUF002  (Lean type notation)

"""Reconstruction of symbolic results as Lean goals (ARCH §13.2; F-04.10).

A SymPy result is evidence (``SYMBOLICALLY_DERIVED``), never a proof. ``reconstruct`` turns the
identity a pipeline claims, ``input = output`` for ``simplify``, ``expand`` and ``factor``, into a
Lean theorem and lets the trusted checker (F-04.08) prove it with a fixed list of tactics. Only a
complete check yields a ``VerificationResult``, and only that lifts the level to
``FORMALLY_VERIFIED`` through :func:`mathlab.core.epistemic.transition`.

The level stays ``SYMBOLICALLY_DERIVED`` when

* an operation does not claim an identity (``solve``, ``evaluate``),
* an expression lies outside the supported subset (arithmetic with ``+ - * / **``, numbers and
  variable names; functions such as ``sin`` are not translated),
* no tactic gets through the checker.

The Lean statement is derived mechanically from the recorded input, output and assumptions, so its
fidelity holds by construction. It is still a ``ConfirmedStatement``: the checker's goal match
(F-04.04) applies, and a proof cannot change the stated theorem.

Variable types come from the assumption domains (``real`` → ``ℝ``, ``integer`` → ``ℤ``,
``natural`` → ``ℕ``, ``rational`` → ``ℚ``); without an assumption the type is ``ℂ``, SymPy's
default for a plain symbol. A condition of an assumption becomes a hypothesis, translated like
the expressions.

``reconstruction_event`` records the outcome as ``symbolic.reconstruction.completed`` (F-05.11),
so a view can tell a formally verified symbolic result from one that is only symbolically derived.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID, uuid4

from pydantic import AwareDatetime

from mathlab.core.contracts import RequestContext, VerifyRequest
from mathlab.core.entities import VerificationResult
from mathlab.core.epistemic import transition
from mathlab.core.event_types import (
    SymbolicAssumption,
    SymbolicCalculationCompleted,
    SymbolicReconstructionCompleted,
)
from mathlab.core.levels import EpistemicLevel
from mathlab.core.status import VerificationStatus
from mathlab.core.target import ConfirmedStatement, statement_hash
from mathlab.engines.lean_check import TOOLCHAIN, LeanChecker
from mathlab.engines.obligations import (
    ObligationKind,
    ObligationOutcome,
    ProofObligation,
    check_obligation,
)
from mathlab.engines.verification_cache import CachedChecker
from mathlab.storage.artifacts import ArtifactStore

IDENTITY_OPERATIONS = frozenset({"simplify", "expand", "factor"})
"""Operations whose result is equal to their input."""

TACTICS: tuple[str, ...] = ("by ring", "by ring_nf", "by field_simp; ring", "by norm_num")
"""Proofs tried in order; the first complete check wins."""

DOMAIN_TYPES = {"real": "ℝ", "integer": "ℤ", "natural": "ℕ", "rational": "ℚ", "complex": "ℂ"}
DEFAULT_TYPE = "ℂ"
IMPORTS = ("Mathlib",)

_ALLOWED = re.compile(r"^[A-Za-z0-9_+\-*/(). ]+$")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CONDITION = re.compile(r"^(.+?)\s*(==|!=|>=|<=|>|<)\s*(.+)$")
_RELATION = {"==": "=", "!=": "≠", ">=": "≥", "<=": "≤", ">": ">", "<": "<"}


class UnsupportedExpressionError(ValueError):
    """The expression lies outside the subset that is translated to Lean."""


def to_lean(expression: str) -> str:
    """Translate a SymPy expression of the supported subset to Lean syntax.

    Raises:
        UnsupportedExpressionError: For anything outside ``+ - * / **``, numbers and names.
    """
    if not _ALLOWED.match(expression):
        raise UnsupportedExpressionError(f"unsupported characters in {expression!r}")
    names = set(_NAME.findall(expression))
    if any(not n.isidentifier() or n[0] == "_" for n in names):
        raise UnsupportedExpressionError(f"unsupported name in {expression!r}")
    if re.search(r"[A-Za-z_][A-Za-z0-9_]*\s*\(", expression):
        raise UnsupportedExpressionError(f"function application in {expression!r}")
    return " ".join(expression.replace("**", "^").split())


def _variables(*expressions: str) -> list[str]:
    seen: dict[str, None] = {}
    for expression in expressions:
        for name in _NAME.findall(expression):
            seen.setdefault(name, None)
    return list(seen)


def _hypothesis(index: int, assumption: SymbolicAssumption) -> str:
    assert assumption.condition is not None
    match = _CONDITION.match(assumption.condition)
    if match is None:
        raise UnsupportedExpressionError(f"unsupported condition {assumption.condition!r}")
    left, op, right = match.groups()
    return f"(h{index} : {to_lean(left)} {_RELATION[op]} {to_lean(right)})"


def identity_statement(payload: SymbolicCalculationCompleted, name: str) -> str:
    """The Lean theorem ``∀ vars, hypotheses → input = output`` the pipeline claims.

    Raises:
        UnsupportedExpressionError: If an operation claims no identity or an expression or
            condition is outside the supported subset.
    """
    operations = [s.operation for s in payload.steps] or [payload.operation]
    if any(op not in IDENTITY_OPERATIONS for op in operations):
        raise UnsupportedExpressionError(f"no identity claimed by {operations}")
    lhs, rhs = to_lean(payload.expression), to_lean(payload.result)
    domains = {a.symbol: a.domain.lower() for a in payload.assumptions}
    binders: list[str] = []
    for variable in _variables(lhs, rhs):
        domain = domains.get(variable)
        type_ = DEFAULT_TYPE if domain is None else DOMAIN_TYPES.get(domain)
        if type_ is None:
            raise UnsupportedExpressionError(f"unsupported domain {domain!r} of {variable}")
        binders.append(f"({variable} : {type_})")
    conditions = [a for a in payload.assumptions if a.condition]
    binders += [_hypothesis(i, a) for i, a in enumerate(conditions)]
    return f"theorem {name} {' '.join(binders)} : {lhs} = {rhs}".replace("  ", " ")


def reconstruction_target(
    payload: SymbolicCalculationCompleted,
    *,
    problem_id: UUID,
    formal_statement_id: UUID,
    created_at: AwareDatetime,
    name: str = "sympy_identity",
) -> ConfirmedStatement:
    """The confirmed Lean statement of the identity, bound to ``formal_statement_id``."""
    lean_code = identity_statement(payload, name)
    return ConfirmedStatement(
        id=uuid4(),
        version=1,
        created_at=created_at,
        problem_id=problem_id,
        formal_statement_id=formal_statement_id,
        lean_code=lean_code,
        imports=IMPORTS,
        toolchain=TOOLCHAIN,
        statement_hash=statement_hash(lean_code, IMPORTS, TOOLCHAIN),
    )


@dataclass(frozen=True)
class Reconstruction:
    target: ConfirmedStatement
    attempts: tuple[ObligationOutcome, ...]
    level: EpistemicLevel
    """``FORMALLY_VERIFIED`` only with a complete check, else ``SYMBOLICALLY_DERIVED``."""

    @property
    def result(self) -> VerificationResult | None:
        """The verification result of the accepted proof, if any."""
        for attempt in self.attempts:
            if attempt.status is VerificationStatus.VERIFIED:
                return attempt.result
        return None


async def reconstruct(
    target: ConfirmedStatement,
    checker: LeanChecker | CachedChecker,
    store: ArtifactStore,
    ctx: RequestContext,
    *,
    created_at: AwareDatetime,
    tactics: Sequence[str] = TACTICS,
) -> Reconstruction:
    """Prove ``target`` with each tactic in turn until the checker accepts one.

    The checker must know ``target`` (its ``targets`` lookup), otherwise the goal match rejects
    every attempt.

    Raises:
        EngineUnavailableError: If the checker cannot run; the level stays as it was.
    """
    attempts: list[ObligationOutcome] = []
    level = EpistemicLevel.SYMBOLICALLY_DERIVED
    for tactic in tactics:
        request = VerifyRequest(
            statement_id=target.id,
            statement_hash=target.statement_hash,
            lean_code=target.lean_code,
            proof_code=tactic,
        )
        obligation = ProofObligation(
            kind=ObligationKind.LEMMA, obligation_id=target.id, request=request
        )
        outcome = await check_obligation(
            checker, store, obligation, ctx, result_id=uuid4(), created_at=created_at
        )
        attempts.append(outcome)
        if outcome.status is VerificationStatus.VERIFIED and outcome.result is not None:
            level = transition(
                target.formal_statement_id, level, EpistemicLevel.FORMALLY_VERIFIED, outcome.result
            )
            break
    return Reconstruction(target=target, attempts=tuple(attempts), level=level)


def reconstruction_event(
    calculation: SymbolicCalculationCompleted, reconstruction: Reconstruction
) -> SymbolicReconstructionCompleted:
    """The ``symbolic.reconstruction.completed`` payload for ``calculation``.

    Raises:
        ValueError: If ``calculation`` carries no ``evidence_id`` to refer to.
    """
    if calculation.evidence_id is None:
        raise ValueError("the calculation has no evidence to refer to")
    accepted = next(
        (
            a
            for a in reconstruction.attempts
            if a.status is VerificationStatus.VERIFIED and a.result is not None
        ),
        None,
    )
    verified = reconstruction.level is EpistemicLevel.FORMALLY_VERIFIED and accepted is not None
    result = accepted.result if verified and accepted is not None else None
    return SymbolicReconstructionCompleted(
        evidence_id=calculation.evidence_id,
        formal_statement_id=reconstruction.target.formal_statement_id,
        statement_id=reconstruction.target.id,
        statement_hash=reconstruction.target.statement_hash,
        attempts=len(reconstruction.attempts),
        tactic=accepted.obligation.request.proof_code if verified and accepted else None,
        epistemic_level="FORMALLY_VERIFIED" if verified else "SYMBOLICALLY_DERIVED",
        verification_result_id=result.id if result is not None else None,
    )


__all__ = [
    "DEFAULT_TYPE",
    "DOMAIN_TYPES",
    "IDENTITY_OPERATIONS",
    "TACTICS",
    "Reconstruction",
    "UnsupportedExpressionError",
    "identity_statement",
    "reconstruct",
    "reconstruction_event",
    "reconstruction_target",
    "to_lean",
]
