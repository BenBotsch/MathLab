# ruff: noqa: RUF001  (Lean notation)

"""Method selection of a proof search: preconditions, choice and prompt guidance (F-22.13).

A method may be used only if its preconditions are established (F-06.06). ``established_facts``
reads them off the target statement. Every check is a sufficient condition on the text of the
signature: a fact it returns holds, with the evidence next to it, and a fact it does not return is
open, not refuted. Statements with unusual notation therefore lose methods, never gain one. A
context above the theorem may define names and notation anew, so with one that does more than
``open`` namespaces and set options only the facts that need no reading are returned.

A fact says that a method can be applied, not that it leads to a proof.

``MethodSelectionAgent`` hands the facts and the classification to a ``StrategyPolicy``, records
its choice as ``strategy.selected`` and keeps the guidance for the prompts of the search. The event
names the problem but no attempt. The model is free to prove the target in another way, so the
attempt must not count as experience with the chosen method.
"""

import re
from dataclasses import dataclass
from uuid import UUID

from mathlab.agents.strategy_agents import (
    TheoremSignature,
    UnsupportedStatementError,
    induction_obligations,
    split_binders,
    theorem_signature,
)
from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus
from mathlab.core.event_types import StrategySelected
from mathlab.core.lean_context import mask_comments
from mathlab.method_policy import (
    NoEligibleMethodError,
    ProblemContext,
    Selection,
    StrategyPolicy,
    eligible_methods,
    selected_payload,
)
from mathlab.methods.registry import MethodRegistry
from mathlab.methods.schema import MethodDefinition
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.permissions import AgentRole
from mathlab.problems.problem_classifier import RuleClassifier

_OPENING, _CLOSING = "([{⦃⟨", ")]}⦄⟩"
_RELATION = re.compile(r"[=≠<>≤≥≡⊂⊆∣∧∨¬∈∉∃]")
_PREDICATE = re.compile(r"(?:Even|Odd|Irrational|(?:Nat\.)?Prime)\s")
_NONNEGATIVE = re.compile(r"(?<=[ℝℚ])≥0∞?")
"""``≥`` as a part of the type names ``ℝ≥0``, ``ℚ≥0`` and ``ℝ≥0∞``."""
_OPAQUE = re.compile(r"<\||\|>|\$|=>|↦|\b(?:if|match|let|have|fun|do)\b")
"""Syntax that binds weaker than a relation, so that the relation may not be the whole term."""
_ASCII = {"<->": "↔", "->": "→", "\\/": "∨", "/\\": "∧"}
_QUANTIFIED = re.compile(r"[∃∀∑∏λ∫⋃⋂⨆⨅ΣΠ]|\bfun\b")
_FILTERED = re.compile(r"∀[ᶠᵐˢ]")
_FIELD = re.compile(r":\s*([ℚℝ])(?![\w≥⁺])")
_RING = re.compile(r":\s*([ℤℚℝℂ])(?![\w≥⁺])")
_PARITY = re.compile(r"(?<![\w.])(?:Even|Odd)\b")
_RESIDUE = re.compile(r"%\s*([1-9]\d*)\b(?!\.)|(?<![\w.^*/+-])([1-9]\d*)\s*∣")
_NAMES = re.compile(r"[^\W\dᶠᵐˢ][\w']*(?:\s+[^\W\d][\w']*)*\s*:")
_PLACEHOLDER = re.compile(r"(?<![\w'])_(?![\w'])")
_SMALL_TYPE = re.compile(r"Bool|Fin \d+")
_WORD = re.compile(r"[^\W\d][\w'.]*")
_DECIDABLE_WORDS = frozenset({"Even", "Odd", "Fin", "Bool", "true", "false"})
_HARMLESS_CONTEXT = re.compile(r"(?:\s*(?:open|set_option)\s[^\n]*(?:\n|\Z))*\s*")
_INTEGER_TYPES = frozenset({"ℕ", "Nat", "ℤ", "Int"})


@dataclass(frozen=True)
class _Binder:
    names: tuple[str, ...]
    type: str


@dataclass(frozen=True)
class _Goal:
    """A statement with its leading ``∀`` and its implications introduced."""

    variables: tuple[_Binder, ...]
    hypotheses: tuple[str, ...]
    conclusion: str
    readable: bool
    """Whether every binder was understood."""


def _top_level(text: str, symbol: str) -> int:
    """Position of the first ``symbol`` outside all brackets, or -1."""
    depth = 0
    for index, char in enumerate(text):
        if char in _OPENING:
            depth += 1
        elif char in _CLOSING:
            depth -= 1
        elif depth == 0 and char == symbol:
            return index
    return -1


def _outside_brackets(text: str) -> str:
    """``text`` with the content of every bracket group left out."""
    out: list[str] = []
    depth = 0
    for char in text:
        if char in _CLOSING:
            depth -= 1
        if depth == 0:
            out.append(char)
        if char in _OPENING:
            depth += 1
    return "".join(out)


def _unwrapped(text: str) -> str:
    """``text`` without parentheses around the whole of it."""
    text = text.strip()
    while text.startswith("(") and _outside_brackets(text) == "()":
        text = text[1:-1].strip()
    return text


def _is_proposition(text: str) -> bool:
    """Whether the term is certainly a proposition and not a type of data.

    Only the outermost operator counts. A relation inside brackets, as in ``{x // 0 < x}``, belongs
    to an argument, and of an arrow the target decides: ``a = b → Nat`` is a type of functions.
    """
    outer = _NONNEGATIVE.sub("", _outside_brackets(_unwrapped(text)))
    if _OPAQUE.search(outer):
        return False
    target = outer.rsplit("→", 1)[-1].strip()
    return _RELATION.search(target) is not None or _PREDICATE.match(target) is not None


def _is_application(type_: str, *heads: str) -> bool:
    """Whether the type is one of ``heads`` applied to a single argument."""
    head, _, argument = _unwrapped(type_).partition(" ")
    return (
        head in heads
        and re.fullmatch(r"[\w.']+|\(\)", _outside_brackets(argument.strip())) is not None
    )


def _introduce(signature: TheoremSignature) -> _Goal:
    variables: list[_Binder] = []
    hypotheses: list[str] = []
    readable = True

    def add(group: str) -> bool:
        names, colon, type_ = group.partition(":")
        if not colon:
            return False
        if _is_proposition(type_.strip()):
            hypotheses.append(_unwrapped(type_))
        else:
            variables.append(_Binder(tuple(names.split()), type_.strip()))
        return True

    for binder in signature.binders:
        # An instance binder such as ``[Fintype T]`` may have no name; it is kept by its type.
        if binder[0] == "[" and ":" not in binder:
            variables.append(_Binder((), binder[1:-1].strip()))
        else:
            readable &= add(binder[1:-1])
    rest = signature.conclusion
    while True:
        if _FILTERED.match(rest):  # "eventually" and "almost everywhere" introduce nothing
            return _Goal(tuple(variables), tuple(hypotheses), rest, readable=False)
        if rest.startswith("∀"):
            comma = _top_level(rest, ",")
            if comma < 0:
                return _Goal(tuple(variables), tuple(hypotheses), rest, readable=False)
            try:
                groups, bare = split_binders(rest[1:comma])
            except UnsupportedStatementError:
                groups, bare = [], rest[1:comma]
            for group in groups:
                readable &= add(group[1:-1])
            if bare.strip():
                # ``∀ x ∈ s`` and ``∀ x > 0`` bound a variable without giving its type.
                readable &= not _is_proposition(bare.partition(":")[0]) and add(bare)
            rest = rest[comma + 1 :].strip()
            continue
        arrow = _top_level(rest, "→")
        premise = rest[:arrow].strip()
        if (
            arrow < 0
            or _top_level(rest, "↔") >= 0  # binds weaker than the arrow
            or _QUANTIFIED.search(premise)  # the arrow may belong to the body of a binder
            or not _is_proposition(premise)
        ):
            return _Goal(tuple(variables), tuple(hypotheses), rest, readable)
        hypotheses.append(_unwrapped(premise))
        rest = rest[arrow + 1 :].strip()


def _finite(goal: _Goal) -> bool:
    """Whether the statement is a decidable claim about finitely many values."""
    names = {name for binder in goal.variables for name in binder.names}
    if not (goal.readable and names):
        return False
    if not all(_SMALL_TYPE.fullmatch(binder.type) for binder in goal.variables):
        return False
    claims = (*goal.hypotheses, goal.conclusion)
    return not any(
        _QUANTIFIED.search(claim) or "√" in claim or "∞" in claim for claim in claims
    ) and all(set(_WORD.findall(claim)) <= names | _DECIDABLE_WORDS for claim in claims)


def _case_split(goal: _Goal) -> str | None:
    for hypothesis in goal.hypotheses:
        # Arrow and equivalence bind weaker than the disjunction.
        if (
            _top_level(hypothesis, "∨") >= 0
            and _top_level(hypothesis, "→") < 0
            and _top_level(hypothesis, "↔") < 0
            and not _QUANTIFIED.search(hypothesis)
        ):
            return f"the hypothesis {hypothesis} is a disjunction"
    integers = [
        name for binder in goal.variables if binder.type in _INTEGER_TYPES for name in binder.names
    ]
    if not integers:
        return None
    claims = " ; ".join((*goal.hypotheses, goal.conclusion))
    if _PARITY.search(claims):
        return f"{integers[0]} is even or odd"
    residue = _RESIDUE.search(claims)
    if residue is not None:
        modulus = residue[1] or residue[2]
        return f"{integers[0]} has one of finitely many residues modulo {modulus}"
    return None


def _witness_type(conclusion: str) -> str | None:
    """The type written for the first variable of ``∃``, if there is one."""
    if not conclusion.startswith("∃"):
        return None
    try:
        groups, rest = split_binders(conclusion[1:])
    except UnsupportedStatementError:
        return None
    binder = groups[0][1:-1] if groups else rest[: max(_top_level(rest, ","), 0)]
    if _NAMES.match(binder.strip()) is None:
        return None
    type_ = binder.partition(":")[2].strip()
    return None if not type_ or _PLACEHOLDER.search(type_) else type_


def established_facts(lean_statement: str) -> dict[str, str]:
    """The method preconditions that hold for the statement, each with its evidence."""
    facts = {"classical_logic_available": "Classical.em is part of Lean"}
    try:
        text = mask_comments(lean_statement)
        for ascii_form, symbol in _ASCII.items():
            text = text.replace(ascii_form, symbol)
        signature = theorem_signature(text)
    except (UnsupportedStatementError, ValueError):
        return facts
    facts["hypotheses_stated"] = "the theorem signature lists its hypotheses"
    if not _HARMLESS_CONTEXT.fullmatch(signature.context):
        return facts
    goal = _introduce(signature)
    conclusion = goal.conclusion
    if goal.hypotheses:
        facts["implication_goal"] = f"the target assumes {goal.hypotheses[0]}"
    written = " ".join((*signature.binders, signature.conclusion))
    if ring := _RING.search(written):
        facts["commutative_ring_available"] = f"{ring[1]} is a commutative ring"
    if ordered := _FIELD.search(written):
        facts["ordered_field_available"] = f"{ordered[1]} is an ordered field"
    try:
        variable = induction_obligations(text).variable
    except ValueError:  # no such variable, or a start value too long to read
        pass
    else:
        facts["induction_variable_identified"] = f"{variable} is a natural number"
        facts["well_founded_order_available"] = "< is well-founded on the natural numbers"
    for binder in goal.variables:
        if binder.names and _is_application(binder.type, "List"):
            facts["inductive_type_identified"] = f"{binder.names[0]} is a list"
        if binder.type.startswith("Fin ") or _is_application(binder.type, "Finset", "Fintype"):
            facts["finite_sets_identified"] = f"the statement is about {binder.type}"
    if split := _case_split(goal):
        facts["exhaustive_case_split_known"] = split
    if _finite(goal):
        facts["finite_decidable_domain"] = "every variable has finitely many values"
    if conclusion.startswith("∃!"):
        facts["unique_existence_goal"] = "the conclusion claims unique existence"
    elif witness := _witness_type(conclusion):
        facts["witness_type_known"] = f"the witness has type {witness}"
    return facts


class MethodSelectionAgent:
    """Chooses the proof method of one target and records the choice."""

    role = AgentRole.KNOWLEDGE
    version = "0.1.0"

    def __init__(
        self,
        registry: MethodRegistry,
        policy: StrategyPolicy,
        *,
        problem_id: UUID,
        lean_statement: str,
    ) -> None:
        """``policy`` has to choose from ``registry``."""
        self._registry = registry
        self._policy = policy
        self._problem_id = problem_id
        self._statement = lean_statement
        self.guidance: str | None = None
        """The methods for the prompts of a search; ``None`` before a choice."""

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        await ctx.checkpoint()
        facts = established_facts(self._statement)
        classification = RuleClassifier().classify(self._statement)
        context = ProblemContext(
            problem_class=classification.domain,
            suggested=classification.methods,
            facts=frozenset(facts),
            lean_statement=self._statement,
        )
        try:
            selection = self._policy.select(context)
        except NoEligibleMethodError as error:
            return self._result(task, AgentResultStatus.FAILURE, str(error))
        evidence = "; ".join(f"{p}: {facts[p]}" for p in selection.method.preconditions)
        selection = selection.model_copy(update={"reason": f"{selection.reason}; {evidence}"})
        ctx.emit(
            "strategy.selected",
            StrategySelected.model_validate(
                selected_payload(selection, self._policy, problem_id=self._problem_id),
                strict=False,
            ),
        )
        self.guidance = self._guidance(selection, context)
        return self._result(task, AgentResultStatus.SUCCESS, None)

    def _guidance(self, selection: Selection, context: ProblemContext) -> str:
        chosen = selection.method
        lines = [f"Proof method selected for this theorem:\n- {chosen.id}: {_steps(chosen)}"]
        others = [m for m in eligible_methods(self._registry, context)[0] if m.id != chosen.id]
        if others:
            lines.append("Other methods whose preconditions hold:")
            lines.extend(f"- {method.id}: {_steps(method)}" for method in others)
        return "\n".join(lines) + "\n"

    @staticmethod
    def _result(
        task: AgentTask, status: AgentResultStatus, recommendation: str | None
    ) -> AgentResultMessage:
        return AgentResultMessage(
            task_id=task.task_id,
            agent=task.agent_id,
            status=status,
            method="method selection",
            verification={},
            evidence_ids=(),
            generated_lemmas=(),
            remaining_goals=0,
            recommended_next_action=recommendation,
        )


def _steps(method: MethodDefinition) -> str:
    return ", ".join(method.strategy)


__all__ = ["MethodSelectionAgent", "established_facts"]
