# ruff: noqa: RUF001, RUF002  (Lean notation)

"""Strategy Agents: one agent per proof method on its own branch (ARCH §6.2, §7.2, §15.5; F-07.07).

A Strategy Agent pursues exactly one method of the catalogue (``MethodDefinition``, F-06.02)
independently of the others. Each task opens a branch of its own: ``strategy.selected`` with the
method and its version, ``proof.branch.created`` with a new ``branch_id`` (or the one from the
input) and a root ``proof.goal.created`` for the target. Several Strategy Agents run in parallel
as tasks of the orchestrator (ARCH §7.2 step 3); none of them reads another one's branch.

The method decides the proof obligations of the branch:

* ``StrategyAgent`` proves the target directly. The model is told the method and its steps.
* ``InductionAgent`` (ARCH §15.5) splits a statement over a natural number into the base case
  and the induction step with :func:`induction_obligations`. Both become goals below one
  ``proof.expansion.created`` with ``action_kind`` ``METHOD``, each announced with
  ``lemma.discovered``. They are checked on their own as ``LEMMA`` obligations against targets
  of ``mathlab.proofs.lemmas.LemmaTargets`` with the lemma checker, so they can never verify the
  main goal.

Each obligation is proven by a ``TacticGenerator`` (F-07.04) with a method-specific system
prompt; it proposes, pre-checks, repairs and hands an accepted proof to the Verification Agent.
The Strategy Agent itself never claims verification: its result names every part
(``proof`` or ``base_case`` and ``induction_step``) as ``UNRESOLVED`` when the checker accepted
it and the Verification Agent still has to record it, or ``REJECTED``.

A pause can cancel and requeue the task. The branch, its nodes and the parts already finished are
kept per task, so a rerun opens no second branch and proves no part again.

Task input (``AgentTask.input``): ``statement_id``, ``statement_hash``, ``lean_statement`` and
``attempt_id``; optional ``branch_id`` and ``parent_branch_id``.

Executable strategies (F-06.03, F-06.04): every method the catalogue marks ``executable`` has a
tactic portfolio in :data:`PORTFOLIOS`. :func:`strategy_agents` builds agents for the requested
methods, by default the three of the milestone M2 comparison. Each part first tries its portfolio
without a model call; only when every candidate fails does the model propose.
"""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from mathlab.agents.tactic_generator import SYSTEM_PROMPT, TacticGenerator
from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus, PartVerification
from mathlab.core.contracts import VerificationEngine
from mathlab.core.event_types import (
    LemmaDiscovered,
    ProofBranchCreated,
    ProofExpansionCreated,
    ProofGoalCreated,
    StrategySelected,
)
from mathlab.core.lean_context import close_line_comment, join_source, split_context
from mathlab.engines.obligations import ObligationKind
from mathlab.knowledge.knowledge_reuse import TargetLemmas
from mathlab.methods.registry import MethodRegistry
from mathlab.methods.schema import MethodDefinition
from mathlab.model_adapter import ModelAdapter
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.permissions import AgentRole
from mathlab.proofs.lemmas import LemmaTargets

VERSION = "0.1.0"
PROMPT_VERSION = "strategy-agent-v1"
INDUCTION_METHOD = "proof.induction.natural_numbers"
ALGEBRA_METHOD = "proof.algebra.manipulation"
CONTRADICTION_METHOD = "proof.contradiction"
DIRECT_METHOD = "proof.direct"
CONTRAPOSITION_METHOD = "proof.contraposition"
STRUCTURAL_INDUCTION_METHOD = "proof.induction.structural"
CASE_ANALYSIS_METHOD = "proof.case_analysis"
EXISTENCE_METHOD = "proof.existence.constructive"
UNIQUENESS_METHOD = "proof.uniqueness"
PIGEONHOLE_METHOD = "proof.pigeonhole"
INEQUALITY_METHOD = "proof.inequality"
EXHAUSTIVE_SEARCH_METHOD = "proof.exhaustive_search"
COMPARISON_METHODS = (INDUCTION_METHOD, ALGEBRA_METHOD, CONTRADICTION_METHOD)
"""The methods of the milestone M2 comparison, built by default (F-06.03)."""
ACTION_KIND = "METHOD"
"""``action_kind`` of the expansion that holds a method's obligations."""

_HEAD = re.compile(r"^\s*(?:theorem|lemma)\s+([^\s:({\[⦃]+)\s*(.*)$", re.S)
_OPEN = {"(": ")", "{": "}", "[": "]", "⦃": "⦄"}
_NAT = {"ℕ", "Nat"}


class UnsupportedStatementError(ValueError):
    """The statement does not have the shape a method needs."""


@dataclass(frozen=True)
class Obligation:
    """One part of a method's proof, checked against its own statement."""

    part: str
    """Name of the part in the result message, e.g. ``base_case``."""
    name: str
    lean_statement: str


@dataclass(frozen=True)
class InductionObligations:
    variable: str
    start: int
    base: Obligation
    step: Obligation


def _word(name: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w.']){re.escape(name)}(?![\w'])")


@dataclass(frozen=True)
class TheoremSignature:
    """The parts of a target statement, as they are written."""

    context: str
    name: str
    binders: tuple[str, ...]
    """The binder groups after the name, each with its brackets."""
    conclusion: str


def theorem_signature(lean_statement: str) -> TheoremSignature:
    """Split ``theorem name binders : conclusion`` and the context above it.

    Raises:
        UnsupportedStatementError: The statement does not have this shape.
    """
    try:
        context, signature = split_context(lean_statement)
    except ValueError as error:
        raise UnsupportedStatementError(str(error)) from None
    head = _HEAD.match(signature)
    if head is None:
        raise UnsupportedStatementError("not a theorem declaration")
    binders, rest = split_binders(head[2])
    if not rest.startswith(":"):
        raise UnsupportedStatementError("no conclusion after the binders")
    return TheoremSignature(
        context=context,
        name=head[1],
        binders=tuple(binders),
        conclusion=rest[1:].split(":=")[0].strip(),
    )


def split_binders(text: str) -> tuple[list[str], str]:
    """The leading binder groups of ``text`` and the rest after them."""
    binders: list[str] = []
    i = 0
    while True:
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text) or text[i] not in _OPEN:
            return binders, text[i:]
        depth, j = 0, i
        while j < len(text):
            if text[j] in _OPEN:
                depth += 1
            elif text[j] in _OPEN.values():
                depth -= 1
                if depth == 0:
                    break
            j += 1
        if depth != 0:
            raise UnsupportedStatementError("unbalanced binder")
        binders.append(text[i : j + 1])
        i = j + 1


def _lower_bound(hypothesis: str, variable: str) -> int | None:
    """The start value a hypothesis like ``1 ≤ n`` or ``0 < n`` gives, else ``None``."""
    v = re.escape(variable)
    for pattern, offset in (
        (rf"^(\d+)\s*≤\s*{v}$", 0),
        (rf"^{v}\s*≥\s*(\d+)$", 0),
        (rf"^(\d+)\s*<\s*{v}$", 1),
        (rf"^{v}\s*>\s*(\d+)$", 1),
    ):
        match = re.match(pattern, hypothesis.strip())
        if match:
            return int(match[1]) + offset
    if re.match(rf"^{v}\s*≠\s*0$", hypothesis.strip()):
        return 1
    return None


def _fresh(base: str, taken: str) -> str:
    name = base
    while _word(name).search(taken):
        name += "'"
    return name


def induction_obligations(lean_statement: str) -> InductionObligations:
    """Base case and induction step of a statement over a natural number (ARCH §15.3).

    The variable is the first binder of type ``ℕ`` that occurs in the conclusion. Hypotheses
    ``c ≤ n``, ``n ≥ c``, ``c < n``, ``n > c`` and ``n ≠ 0`` set the start value; the base case is
    the conclusion at the start value, the step assumes it at a fresh ``m ≥ start`` and proves it
    at ``m + 1``. Other binders are kept in both, and both stand below the statement's context.

    Raises:
        UnsupportedStatementError: No such variable, or another hypothesis mentions it, so
            induction would need a stronger hypothesis than this split gives.
    """
    signature = theorem_signature(lean_statement)
    context, name = signature.context, signature.name
    binders, conclusion = signature.binders, close_line_comment(signature.conclusion)
    variable, index = None, -1
    for i, binder in enumerate(binders):
        names, colon, type_ = binder[1:-1].partition(":")
        if binder[0] == "(" and colon and type_.strip() in _NAT:
            for candidate in names.split():
                if _word(candidate).search(conclusion):
                    variable, index = candidate, i
                    break
        if variable is not None:
            break
    if variable is None:
        raise UnsupportedStatementError("no natural number variable in the conclusion")
    group = binders[index][1:-1].partition(":")[0].split()
    others = [f"({' '.join(n for n in group if n != variable)} : ℕ)"] if len(group) > 1 else []
    start = 0
    word = _word(variable)
    for i, binder in enumerate(binders):
        if i == index:
            continue
        if not word.search(binder):
            others.append(binder)
            continue
        hypothesis = binder[1:-1].partition(":")[2]
        bound = _lower_bound(hypothesis, variable)
        if bound is None:
            raise UnsupportedStatementError(f"the hypothesis {binder} mentions {variable}")
        start = max(start, bound)
    kept = "".join(f" {b}" for b in others)
    m = _fresh("m", lean_statement)
    ih = _fresh("ih", lean_statement)
    hm = _fresh("hm", lean_statement)
    base = f"theorem {name}_base{kept} : {word.sub(str(start), conclusion)}"
    bound_binder = f" ({hm} : {start} ≤ {m})" if start > 0 else ""
    step = (
        f"theorem {name}_step{kept} ({m} : ℕ){bound_binder} ({ih} : {word.sub(m, conclusion)}) : "
        f"{word.sub(f'({m} + 1)', conclusion)}"
    )
    return InductionObligations(
        variable=variable,
        start=start,
        base=Obligation("base_case", f"{name}_base", join_source(context, base)),
        step=Obligation("induction_step", f"{name}_step", join_source(context, step)),
    )


class StrategyInput(BaseModel):
    """What a Strategy Agent reads from ``AgentTask.input``; other keys are ignored."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    statement_id: UUID
    statement_hash: str = Field(min_length=1)
    lean_statement: str = Field(min_length=1)
    attempt_id: UUID
    branch_id: UUID | None = None
    parent_branch_id: UUID | None = None


@dataclass
class _Branch:
    """State of one task, kept across a cancel-and-requeue by a pause."""

    branch_id: UUID
    parts: list[tuple[Obligation | None, UUID]] = field(default_factory=list)
    """Each obligation with its node; ``None`` stands for the target itself."""
    verdicts: dict[str, PartVerification] = field(default_factory=dict)


class StrategyAgent:
    """Pursues one proof method on a branch of its own."""

    role = AgentRole.GENERAL
    """Writes branch, goal and step events and calls model and checker, like the search."""

    def __init__(
        self,
        method: MethodDefinition,
        model: ModelAdapter,
        verifier: VerificationEngine,
        *,
        model_name: str,
        max_proposals: int = 3,
        timeout_seconds: float = 300.0,
        lemmas: tuple[LemmaTargets, VerificationEngine] | None = None,
        imports: Sequence[str] = ("Mathlib",),
        tactics: Mapping[str, Sequence[str]] | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        knowledge: TargetLemmas | None = None,
    ) -> None:
        self.method = method
        self._lemmas = None if lemmas is None else lemmas[0]
        self._imports = tuple(imports)
        self._tactics = {part: tuple(proofs) for part, proofs in (tactics or {}).items()}
        """Portfolio per part (``proof`` or an obligation's part), tried before the model."""
        self._clock = clock
        prompt = (
            f"{SYSTEM_PROMPT} Use the proof method {method.id} ({method.category}) with the "
            f"steps: {', '.join(method.strategy)}."
        )

        def prover(engine: VerificationEngine) -> TacticGenerator:
            return TacticGenerator(
                model,
                engine,
                model_name=model_name,
                max_proposals=max_proposals,
                timeout_seconds=timeout_seconds,
                system_prompt=prompt,
                prompt_version=PROMPT_VERSION,
                knowledge=knowledge,
            )

        self._prover = prover(verifier)
        self._lemma_prover = None if lemmas is None else prover(lemmas[1])
        self._branches: dict[str, _Branch] = {}

    @property
    def version(self) -> str:
        return VERSION

    def obligations(self, data: StrategyInput) -> tuple[Obligation, ...]:
        """The parts the method splits the target into; empty proves the target directly."""
        return ()

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        data = StrategyInput.model_validate(task.input)
        branch = self._branches.get(task.task_id)
        if branch is None:
            branch = self._open(data, ctx)
            self._branches[task.task_id] = branch
        for obligation, node in branch.parts:
            part = "proof" if obligation is None else obligation.part
            if part in branch.verdicts:
                continue
            message = await self._prove(task, data, obligation, node, ctx)
            branch.verdicts[part] = (
                PartVerification.UNRESOLVED
                if message.status is AgentResultStatus.PARTIAL_SUCCESS
                else PartVerification.REJECTED
            )
        del self._branches[task.task_id]
        failed = sum(v is PartVerification.REJECTED for v in branch.verdicts.values())
        return AgentResultMessage(
            task_id=task.task_id,
            agent=task.agent_id,
            status=AgentResultStatus.FAILURE if failed else AgentResultStatus.PARTIAL_SUCCESS,
            method=self.method.id,
            verification=dict(branch.verdicts),
            evidence_ids=(),
            generated_lemmas=tuple(
                str(node) for obligation, node in branch.parts if obligation is not None
            ),
            remaining_goals=failed,
            recommended_next_action="change strategy" if failed else "record verification",
        )

    def _open(self, data: StrategyInput, ctx: AgentContext) -> _Branch:
        """Write the branch, its root goal and the method's obligations."""
        obligations = self.obligations(data)
        if obligations and self._lemmas is None:
            raise ValueError(f"method {self.method.id} needs lemma targets for its obligations")
        branch = _Branch(branch_id=data.branch_id or uuid4())
        ctx.emit(
            "strategy.selected",
            StrategySelected(
                method=self.method.id,
                attempt_id=data.attempt_id,
                method_version=self.method.version,
                reason=f"strategy agent for {self.method.id}",
            ),
        )
        ctx.emit(
            "proof.branch.created",
            ProofBranchCreated(branch_id=branch.branch_id, parent_branch_id=data.parent_branch_id),
        )
        root = uuid4()
        ctx.emit(
            "proof.goal.created",
            ProofGoalCreated(proof_node_id=root, goal=data.lean_statement),
            proof_node_id=root,
        )
        if not obligations:
            branch.parts.append((None, root))
            return branch
        expansion = uuid4()
        ctx.emit(
            "proof.expansion.created",
            ProofExpansionCreated(
                expansion_id=expansion,
                goal_node_id=root,
                action_kind=ACTION_KIND,
                action=self.method.id,
            ),
            proof_node_id=root,
        )
        for obligation in obligations:
            node = uuid4()
            ctx.emit(
                "proof.goal.created",
                ProofGoalCreated(
                    proof_node_id=node, goal=obligation.lean_statement, parent_node_id=expansion
                ),
                proof_node_id=node,
            )
            ctx.emit(
                "lemma.discovered",
                LemmaDiscovered(lemma_id=node, name=obligation.name),
                proof_node_id=node,
            )
            branch.parts.append((obligation, node))
        return branch

    async def _prove(
        self,
        task: AgentTask,
        data: StrategyInput,
        obligation: Obligation | None,
        node: UUID,
        ctx: AgentContext,
    ) -> AgentResultMessage:
        if obligation is None:
            prover = self._prover
            target = {
                "statement_id": str(data.statement_id),
                "statement_hash": data.statement_hash,
                "lean_statement": data.lean_statement,
            }
            suffix = "proof"
        else:
            assert self._lemmas is not None and self._lemma_prover is not None
            prover = self._lemma_prover
            confirmed = self._lemmas.confirm(
                obligation.lean_statement, self._imports, self._clock()
            )
            target = {
                "statement_id": str(confirmed.id),
                "statement_hash": confirmed.statement_hash,
                "lean_statement": confirmed.lean_code,
                "kind": ObligationKind.LEMMA.value,
            }
            suffix = obligation.part
        return await prover.run(
            AgentTask(
                task_id=f"{task.task_id}-{suffix}",
                agent_id=task.agent_id,
                workflow_step=task.workflow_step,
                input={
                    **target,
                    "attempt_id": str(data.attempt_id),
                    "proof_node_id": str(node),
                    "candidates": list(self._tactics.get(suffix, ())),
                },
            ),
            ctx,
        )


class InductionAgent(StrategyAgent):
    """Proves base case and induction step separately (ARCH §15.3, §15.5)."""

    def obligations(self, data: StrategyInput) -> tuple[Obligation, ...]:
        split = induction_obligations(data.lean_statement)
        return (split.base, split.step)


PORTFOLIOS: dict[str, dict[str, tuple[str, ...]]] = {
    INDUCTION_METHOD: {
        "base_case": ("by simp", "by norm_num", "by decide"),
        "induction_step": (
            "by\n  rw [Finset.sum_range_succ, mul_add, ih]\n  ring",
            "by\n  rw [Finset.sum_Icc_succ_top (by omega), ih,"
            " show 2 * (m + 1) - 1 = 2 * m + 1 by omega]\n  ring",
        ),
    },
    ALGEBRA_METHOD: {
        "proof": (
            "by ring",
            "by ring_nf",
            "by\n  field_simp\n  ring",
            # ARCH §15.2: sum (2k - 1) = 2 * sum k - n = n(n + 1) - n = n^2 (Gauss sum).
            "by\n"
            "  have split : ∑ k ∈ Finset.Icc 1 n, (2 * k - 1) + ∑ k ∈ Finset.Icc 1 n, 1 =\n"
            "      2 * ∑ k ∈ Finset.Icc 1 n, k := by\n"
            "    rw [← Finset.sum_add_distrib, Finset.mul_sum]\n"
            "    exact Finset.sum_congr rfl fun k hk => by\n"
            "      have := (Finset.mem_Icc.mp hk).1\n"
            "      omega\n"
            "  have gauss := Finset.sum_range_id_mul_two (n + 1)\n"
            "  rw [Finset.range_eq_Ico, Finset.sum_eq_sum_Ico_succ_bot (by omega)] at gauss\n"
            "  simp at gauss split\n"
            "  have e : Finset.Icc 1 n = Finset.Ico 1 (n + 1) := rfl\n"
            "  rw [e] at split ⊢\n"
            "  nlinarith",
        )
    },
    CONTRADICTION_METHOD: {
        "proof": (
            "by\n  intro n\n  by_contra h\n  push_neg at h\n"
            "  obtain ⟨p, hp, hprime⟩ := Nat.exists_infinite_primes n\n"
            "  exact h p hp hprime",
            "by\n  by_contra h\n  push_neg at h\n  simp_all",
        ),
    },
    DIRECT_METHOD: {
        "proof": (
            "by\n  intros\n  omega",
            "by\n  simp [parity_simps, Nat.even_or_odd]",
        )
    },
    CONTRAPOSITION_METHOD: {"proof": ("by\n  contrapose\n  intro h\n  simp_all [parity_simps]",)},
    STRUCTURAL_INDUCTION_METHOD: {
        "proof": (
            "by\n  intro x\n  induction x <;> simp_all <;> omega",
            "by\n  induction ‹List _› <;> simp_all <;> omega",
        )
    },
    CASE_ANALYSIS_METHOD: {
        "proof": ("by\n  rcases Nat.even_or_odd' ‹ℕ› with ⟨k, rfl | rfl⟩ <;> ring_nf <;> omega",)
    },
    EXISTENCE_METHOD: {
        "proof": ("by\n  refine ⟨2 * ‹ℕ› + 2, by omega, ?_⟩\n  simp [parity_simps]",)
    },
    UNIQUENESS_METHOD: {
        "proof": (
            "by\n  refine existsUnique_of_exists_of_unique ⟨_, sub_add_cancel _ _⟩"
            " fun y z hy hz => ?_\n  linarith",
        )
    },
    PIGEONHOLE_METHOD: {
        "proof": ("by\n  exact Fintype.exists_ne_map_eq_of_card_lt ‹_ → _› (by simp)",)
    },
    INEQUALITY_METHOD: {
        "proof": (
            "by positivity",
            "by\n  nlinarith [sq_nonneg (‹ℝ› - 1)]",
            "by\n  nlinarith [sq_nonneg (a - b)]",
            "by\n  nlinarith [sq_nonneg (a * d - b * c)]",
        )
    },
    EXHAUSTIVE_SEARCH_METHOD: {"proof": ("by decide",)},
}
"""Fixed tactic portfolios per method and part, tried before the model is asked.

Every method the catalogue marks ``executable`` has an entry here (F-06.04).
"""


def strategy_agents(
    registry: MethodRegistry,
    model: ModelAdapter,
    verifier: VerificationEngine,
    *,
    model_name: str,
    lemmas: tuple[LemmaTargets, VerificationEngine],
    methods: Sequence[str] = COMPARISON_METHODS,
    **options: Any,
) -> dict[str, StrategyAgent]:
    """Strategy agents for ``methods``, keyed by method id (F-06.03, F-06.04).

    Raises:
        KeyError: A method is not in ``registry`` or has no portfolio.
    """
    return {
        method_id: (InductionAgent if method_id == INDUCTION_METHOD else StrategyAgent)(
            registry.get(method_id),
            model,
            verifier,
            model_name=model_name,
            lemmas=lemmas,
            tactics=PORTFOLIOS[method_id],
            **options,
        )
        for method_id in methods
    }


__all__ = [
    "ACTION_KIND",
    "ALGEBRA_METHOD",
    "CASE_ANALYSIS_METHOD",
    "COMPARISON_METHODS",
    "CONTRADICTION_METHOD",
    "CONTRAPOSITION_METHOD",
    "DIRECT_METHOD",
    "EXHAUSTIVE_SEARCH_METHOD",
    "EXISTENCE_METHOD",
    "INDUCTION_METHOD",
    "INEQUALITY_METHOD",
    "PIGEONHOLE_METHOD",
    "PORTFOLIOS",
    "STRUCTURAL_INDUCTION_METHOD",
    "UNIQUENESS_METHOD",
    "InductionAgent",
    "InductionObligations",
    "Obligation",
    "StrategyAgent",
    "StrategyInput",
    "UnsupportedStatementError",
    "induction_obligations",
    "strategy_agents",
]
