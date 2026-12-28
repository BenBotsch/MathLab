# ruff: noqa: RUF001  (Lean notation)

"""Strategy Agents (F-07.07) and executable method strategies (F-06.03, F-06.04).

The Lean test needs the Lean image (``MATHLAB_TEST_LEAN_IMAGE``).
"""

import asyncio
import os
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from mathlab.agents.strategy_agents import (
    ACTION_KIND,
    ALGEBRA_METHOD,
    CASE_ANALYSIS_METHOD,
    CONTRADICTION_METHOD,
    CONTRAPOSITION_METHOD,
    DIRECT_METHOD,
    EXHAUSTIVE_SEARCH_METHOD,
    EXISTENCE_METHOD,
    INDUCTION_METHOD,
    INEQUALITY_METHOD,
    PIGEONHOLE_METHOD,
    PORTFOLIOS,
    STRUCTURAL_INDUCTION_METHOD,
    UNIQUENESS_METHOD,
    InductionAgent,
    StrategyAgent,
    UnsupportedStatementError,
    induction_obligations,
    strategy_agents,
)
from mathlab.agents.tactic_generator import VERIFICATION_AGENT
from mathlab.agents.verification_agent import VerificationAgent
from mathlab.core.contracts import EngineInfo, RequestContext
from mathlab.core.lean_context import strip_comments
from mathlab.core.run import OperatingMode, Run, RunBudget, RunStatus
from mathlab.engines.lean_check import TOOLCHAIN, LeanChecker
from mathlab.methods.registry import CATALOGUE, MethodRegistry
from mathlab.methods.schema import MethodDefinition
from mathlab.model_adapter import FakeModelAdapter, ModelAdapter, ModelCall, ModelRequest
from mathlab.orchestrator import Agent, AgentTask, Orchestrator
from mathlab.problems.golden import load_golden
from mathlab.proofs.lemmas import LemmaTargets
from mathlab.storage.artifacts import FileSystemArtifactStore
from test_tactic_generator import NOW, MemorySink, ScriptedVerifier, VerificationStub, confirmed

IMAGE = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")
ODD_SUM = next(t for t in load_golden().tasks if t.id == "g08").lean_statement
GOLDEN = {t.id: t.lean_statement for t in load_golden().tasks}

TEST_TASKS = {
    INDUCTION_METHOD: GOLDEN["g09"],
    ALGEBRA_METHOD: GOLDEN["g01"],
    CONTRADICTION_METHOD: GOLDEN["g20"],
    DIRECT_METHOD: GOLDEN["g05"],
    CASE_ANALYSIS_METHOD: GOLDEN["g23"],
    INEQUALITY_METHOD: GOLDEN["g03"],
    CONTRAPOSITION_METHOD: "theorem m_contraposition (n : ℕ) : Even (n ^ 2) → Even n",
    STRUCTURAL_INDUCTION_METHOD: (
        "theorem m_structural : ∀ l : List ℕ, (l.map (· + 1)).sum = l.sum + l.length"
    ),
    EXISTENCE_METHOD: "theorem m_existence (n : ℕ) : ∃ m : ℕ, n < m ∧ Even m",
    UNIQUENESS_METHOD: "theorem m_uniqueness (a b : ℝ) : ∃! x : ℝ, x + a = b",
    PIGEONHOLE_METHOD: (
        "theorem m_pigeonhole (f : Fin 4 → Fin 3) : ∃ a b : Fin 4, a ≠ b ∧ f a = f b"
    ),
    EXHAUSTIVE_SEARCH_METHOD: "theorem m_exhaustive : ∀ n < 50, n ^ 2 % 8 ≠ 3",
}
"""One test task per executable method (F-06.03, F-06.04)."""
BASE = "by simp"
STEP = """by
  rw [Finset.sum_Icc_succ_top (by omega), ih, show 2 * (m + 1) - 1 = 2 * m + 1 by omega]
  ring"""


def method(id_: str = "proof.induction.natural_numbers") -> MethodDefinition:
    registry = MethodRegistry()
    registry.load_directory(CATALOGUE)
    induction = registry.get("proof.induction.natural_numbers")
    if id_ == induction.id:
        return induction
    return induction.model_copy(update={"id": id_, "category": "algebra"})


def task(task_id: str, agent_id: str, lean_statement: str = ODD_SUM, **extra: Any) -> AgentTask:
    target = confirmed(lean_statement)
    return AgentTask(
        task_id=task_id,
        agent_id=agent_id,
        input={
            "statement_id": str(target.id),
            "statement_hash": target.statement_hash,
            "lean_statement": target.lean_code,
            "attempt_id": str(UUID(int=7)),
            **extra,
        },
    )


def execute(agents: dict[str, Agent], *tasks: AgentTask) -> tuple[RunStatus, MemorySink]:
    sink = MemorySink()
    run = Run(
        id=uuid4(),
        version=1,
        created_at=NOW,
        problem_id=UUID(int=2),
        mode=OperatingMode.BLIND_REDISCOVERY,
        budget=RunBudget(max_model_calls=20, max_runtime_seconds=1800),
    )
    return asyncio.run(Orchestrator(run, sink, agents).execute(list(tasks))), sink


def induction(model: ModelAdapter, lemma_verifier: Any, **kwargs: Any) -> InductionAgent:
    return InductionAgent(
        method(),
        model,
        ScriptedVerifier(),
        model_name="claude-haiku-5-5",
        lemmas=(LemmaTargets(TOOLCHAIN), lemma_verifier),
        clock=lambda: NOW,
        **kwargs,
    )


def test_induction_obligations_of_the_reference_example() -> None:
    split = induction_obligations(ODD_SUM)
    assert (split.variable, split.start) == ("n", 1)
    assert split.base.lean_statement == (
        "theorem g08_base : ∑ k ∈ Finset.Icc 1 1, (2 * k - 1) = 1 ^ 2"
    )
    assert split.step.lean_statement == (
        "theorem g08_step (m : ℕ) (hm : 1 ≤ m) (ih : ∑ k ∈ Finset.Icc 1 m, (2 * k - 1) = m ^ 2) : "
        "∑ k ∈ Finset.Icc 1 (m + 1), (2 * k - 1) = (m + 1) ^ 2"
    )


@pytest.mark.parametrize(
    ("statement", "start", "base", "step"),
    [
        (
            "theorem t (n : ℕ) : n + 0 = n",
            0,
            "theorem t_base : 0 + 0 = 0",
            "theorem t_step (m : ℕ) (ih : m + 0 = m) : (m + 1) + 0 = (m + 1)",
        ),
        (
            "theorem t (n a : Nat) (h : 0 < n) : a ≤ a * n",
            1,
            "theorem t_base (a : ℕ) : a ≤ a * 1",
            "theorem t_step (a : ℕ) (m : ℕ) (hm : 1 ≤ m) (ih : a ≤ a * m) : a ≤ a * (m + 1)",
        ),
        (
            "theorem t (m : ℕ) (hm : m ≥ 2) : m ≤ m * m",
            2,
            "theorem t_base : 2 ≤ 2 * 2",
            "theorem t_step (m' : ℕ) (hm' : 2 ≤ m') (ih : m' ≤ m' * m') : "
            "(m' + 1) ≤ (m' + 1) * (m' + 1)",
        ),
    ],
)
def test_induction_obligations_start_value_kept_binders_and_fresh_names(
    statement: str, start: int, base: str, step: str
) -> None:
    split = induction_obligations(statement)
    assert split.start == start
    assert (split.base.lean_statement, split.step.lean_statement) == (base, step)


@pytest.mark.parametrize(
    "statement",
    [
        "theorem t (x : ℝ) : x = x",
        "theorem t (n : ℕ) (h : n ≠ 5) : n = n",
        "example : True",
    ],
)
def test_induction_obligations_reject_unsupported_statements(statement: str) -> None:
    with pytest.raises(UnsupportedStatementError):
        induction_obligations(statement)


def test_induction_agent_proves_base_case_and_step_on_its_own_branch() -> None:
    lemma_verifier, stub = ScriptedVerifier(BASE, STEP), VerificationStub()
    agent = induction(FakeModelAdapter([BASE, STEP]), lemma_verifier)
    status, sink = execute({"induction": agent, VERIFICATION_AGENT: stub}, task("t1", "induction"))
    assert status is RunStatus.COMPLETED
    (selected,) = sink.of("strategy.selected")
    assert selected["method"] == "proof.induction.natural_numbers"
    assert selected["method_version"] == "1.0"
    assert len(sink.of("proof.branch.created")) == 1
    root, base, step = sink.of("proof.goal.created")
    assert root["goal"] == ODD_SUM and root["parent_node_id"] is None
    (expansion,) = sink.of("proof.expansion.created")
    assert expansion["action_kind"] == ACTION_KIND
    assert expansion["goal_node_id"] == root["proof_node_id"]
    assert {base["parent_node_id"], step["parent_node_id"]} == {expansion["expansion_id"]}
    split = induction_obligations(ODD_SUM)
    assert (base["goal"], step["goal"]) == (split.base.lean_statement, split.step.lean_statement)
    assert [d["name"] for d in sink.of("lemma.discovered")] == ["g08_base", "g08_step"]
    assert [p["tactic"] for p in sink.of("proof.step.proposed")] == [BASE, STEP]
    # Each part is checked against its own lemma target, never against the main goal.
    assert [r.lean_code for r in lemma_verifier.requests] == [
        split.base.lean_statement,
        split.step.lean_statement,
    ]
    assert all(
        r.statement_hash != confirmed(ODD_SUM).statement_hash for r in lemma_verifier.requests
    )
    # The Verification Agent gets both as LEMMA obligations named by their nodes.
    assert [(t.input["kind"], t.input["step_id"]) for t in stub.tasks] == [
        ("LEMMA", base["proof_node_id"]),
        ("LEMMA", step["proof_node_id"]),
    ]
    (message,) = (
        p["message"]
        for p in sink.of("agent.result.reported")
        if p["message"]["agent"] == "induction"
    )
    assert message["status"] == "PARTIAL_SUCCESS" and message["method"] == selected["method"]
    assert message["verification"] == {"base_case": "UNRESOLVED", "induction_step": "UNRESOLVED"}
    assert not sink.of("proof.step.verified") and not sink.of("lemma.verified")


def test_a_rejected_part_is_repaired_and_a_failed_part_is_reported() -> None:
    lemma_verifier = ScriptedVerifier(BASE)
    agent = induction(
        FakeModelAdapter(["by rfl", BASE, "by omega"]), lemma_verifier, max_proposals=2
    )
    _, sink = execute(
        {"induction": agent, VERIFICATION_AGENT: VerificationStub()}, task("t1", "induction")
    )
    assert [p["tactic"] for p in sink.of("proof.step.proposed")][:2] == ["by rfl", BASE]
    assert [r.proof_code for r in lemma_verifier.requests] == ["by rfl", BASE, "by omega", "by rfl"]
    (message,) = (
        p["message"]
        for p in sink.of("agent.result.reported")
        if p["message"]["agent"] == "induction"
    )
    assert message["status"] == "FAILURE"
    assert message["verification"] == {"base_case": "UNRESOLVED", "induction_step": "REJECTED"}
    assert message["remaining_goals"] == 1


class BothStarted:
    """Model whose calls wait until two calls have started, so it proves the agents overlap."""

    def __init__(self) -> None:
        self._inner = FakeModelAdapter(["by simp"] * 3)
        self._both = asyncio.Event()
        self.started = 0

    @property
    def info(self) -> EngineInfo:
        return self._inner.info

    async def complete(self, request: ModelRequest, ctx: RequestContext) -> ModelCall:
        self.started += 1
        if self.started >= 2:
            self._both.set()
        await asyncio.wait_for(self._both.wait(), 2)
        return await self._inner.complete(request, ctx)


def test_strategy_agents_run_in_parallel_on_separate_branches() -> None:
    model = BothStarted()
    algebra = StrategyAgent(
        method("proof.algebra.direct"),
        model,
        ScriptedVerifier("by simp"),
        model_name="claude-haiku-5-5",
    )
    agents: dict[str, Agent] = {
        "induction": induction(model, ScriptedVerifier("by simp")),
        "algebra": algebra,
        VERIFICATION_AGENT: VerificationStub(),
    }
    parent = UUID(int=11)
    status, sink = execute(
        agents,
        task("t1", "induction", parent_branch_id=str(parent)),
        task("t2", "algebra", parent_branch_id=str(parent)),
    )
    assert status is RunStatus.COMPLETED
    assert model.started == 3
    branches = sink.of("proof.branch.created")
    assert len({b["branch_id"] for b in branches}) == 2
    assert {b["parent_branch_id"] for b in branches} == {str(parent)}
    assert [s["method"] for s in sink.of("strategy.selected")] == [
        "proof.induction.natural_numbers",
        "proof.algebra.direct",
    ]
    reports = {
        p["message"]["agent"]: p["message"]["verification"]
        for p in sink.of("agent.result.reported")
    }
    assert reports["algebra"] == {"proof": "UNRESOLVED"}
    assert reports["induction"] == {"base_case": "UNRESOLVED", "induction_step": "UNRESOLVED"}
    # Each branch has its own root; the algebra agent proves the target itself.
    roots = [g for g in sink.of("proof.goal.created") if g["parent_node_id"] is None]
    assert len(roots) == 2 and {g["goal"] for g in roots} == {ODD_SUM}


def test_a_given_branch_id_is_used() -> None:
    branch = UUID(int=21)
    _, sink = execute(
        {
            "induction": induction(FakeModelAdapter([BASE, STEP]), ScriptedVerifier(BASE, STEP)),
            VERIFICATION_AGENT: VerificationStub(),
        },
        task("t1", "induction", branch_id=str(branch)),
    )
    assert sink.of("proof.branch.created")[0]["branch_id"] == str(branch)


def test_obligations_need_lemma_targets() -> None:
    agent = InductionAgent(
        method(), FakeModelAdapter([]), ScriptedVerifier(), model_name="claude-haiku-5-5"
    )
    _, sink = execute({"induction": agent}, task("t1", "induction"))
    assert not sink.of("proof.branch.created")
    assert [s["status"] for s in sink.of("agent.status.changed")][-1] == "FAILED"


@pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_induction_agent_proves_the_reference_example_in_lean(tmp_path: Path) -> None:
    """ARCH §15.3: base case and induction step of Σ (2k - 1) = n², each checked by Lean."""
    assert IMAGE is not None
    lemmas = LemmaTargets(TOOLCHAIN)
    lemma_checker = LeanChecker(IMAGE, targets=lemmas.get)
    main_checker = LeanChecker(IMAGE, targets=lambda target_id: None)
    agent = InductionAgent(
        method(),
        FakeModelAdapter([BASE, STEP]),
        main_checker,
        model_name="claude-haiku-5-5",
        lemmas=(lemmas, lemma_checker),
        clock=lambda: NOW,
    )
    verifier = VerificationAgent(
        main_checker,
        FileSystemArtifactStore(tmp_path / "artifacts"),
        lemma_checker=lemma_checker,
        clock=lambda: NOW,
    )
    status, sink = execute(
        {"induction": agent, VERIFICATION_AGENT: verifier}, task("odd-sum", "induction")
    )
    assert status is RunStatus.COMPLETED
    assert not sink.of("proof.step.rejected")
    discovered = [d["lemma_id"] for d in sink.of("lemma.discovered")]
    assert sorted(v["lemma_id"] for v in sink.of("lemma.verified")) == sorted(discovered)


class Prompts:
    """Model that answers ``by ring`` and keeps every prompt."""

    def __init__(self) -> None:
        self._inner = FakeModelAdapter(["by ring"])
        self.prompts: list[str] = []

    @property
    def info(self) -> EngineInfo:
        return self._inner.info

    async def complete(self, request: ModelRequest, ctx: RequestContext) -> ModelCall:
        self.prompts.append(request.prompt)
        return await self._inner.complete(request, ctx)


def test_portfolio_candidates_are_tried_before_the_model_without_feedback() -> None:
    verifier, stub = ScriptedVerifier("by ring"), VerificationStub()
    model = Prompts()
    agent = StrategyAgent(
        method("proof.algebra.manipulation"),
        model,
        verifier,
        model_name="claude-haiku-5-5",
        max_proposals=1,
        tactics={"proof": ("by simp", "by norm_num")},
        clock=lambda: NOW,
    )
    status, sink = execute({"algebra": agent, VERIFICATION_AGENT: stub}, task("a1", "algebra"))
    assert status is RunStatus.COMPLETED
    proposed = sink.of("proof.step.proposed")
    assert [p["tactic"] for p in proposed] == ["by simp", "by norm_num", "by ring"]
    # Candidates cost no model call; the model still gets its full proposal budget.
    assert [p["raw_response"] for p in proposed[:2]] == ["", ""]
    assert len(sink.of("proof.step.rejected")) == 2
    (prompt,) = model.prompts
    assert "failed with" not in prompt
    assert [t.input["proof_code"] for t in stub.tasks] == ["by ring"]
    assert "candidates" not in stub.tasks[0].input


def test_an_accepted_candidate_skips_the_model() -> None:
    stub = VerificationStub()
    model = BothStarted()
    agent = StrategyAgent(
        method("proof.algebra.manipulation"),
        model,
        ScriptedVerifier("by ring"),
        model_name="claude-haiku-5-5",
        tactics={"proof": ("by ring",)},
        clock=lambda: NOW,
    )
    status, sink = execute({"algebra": agent, VERIFICATION_AGENT: stub}, task("a2", "algebra"))
    assert status is RunStatus.COMPLETED
    assert [p["raw_response"] for p in sink.of("proof.step.proposed")] == [""]
    assert model.started == 0


def test_strategy_agents_builds_the_comparison_methods_by_default() -> None:
    registry = MethodRegistry()
    registry.load_directory(CATALOGUE)
    agents = strategy_agents(
        registry,
        FakeModelAdapter(["by rfl"]),
        ScriptedVerifier(),
        model_name="claude-haiku-5-5",
        lemmas=(LemmaTargets(TOOLCHAIN), ScriptedVerifier()),
    )
    assert set(agents) == {INDUCTION_METHOD, ALGEBRA_METHOD, CONTRADICTION_METHOD}
    assert isinstance(agents[INDUCTION_METHOD], InductionAgent)
    assert {a.method.category for a in agents.values()} == {
        "induction",
        "algebra",
        "contradiction",
    }
    assert set(PORTFOLIOS[INDUCTION_METHOD]) == {"base_case", "induction_step"}


def test_every_executable_method_has_a_portfolio_and_a_test_task() -> None:
    """F-06.04: the catalogue's ``execution`` matches what can actually be run."""
    registry = MethodRegistry()
    registry.load_directory(CATALOGUE)
    executable = {m.id for m in registry.latest() if m.execution == "executable"}

    assert len(executable) >= 10
    assert executable == set(PORTFOLIOS) == set(TEST_TASKS)
    agents = strategy_agents(
        registry,
        FakeModelAdapter(["by rfl"]),
        ScriptedVerifier(),
        model_name="claude-haiku-5-5",
        lemmas=(LemmaTargets(TOOLCHAIN), ScriptedVerifier()),
        methods=sorted(executable),
    )
    assert set(agents) == executable
    assert [i for i, a in agents.items() if isinstance(a, InductionAgent)] == [INDUCTION_METHOD]


def test_a_method_without_a_portfolio_gets_no_agent() -> None:
    registry = MethodRegistry()
    registry.load_directory(CATALOGUE)
    with pytest.raises(KeyError):
        strategy_agents(
            registry,
            FakeModelAdapter(["by rfl"]),
            ScriptedVerifier(),
            model_name="claude-haiku-5-5",
            lemmas=(LemmaTargets(TOOLCHAIN), ScriptedVerifier()),
            methods=["proof.symmetry"],
        )


@pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
@pytest.mark.parametrize("method_id", sorted(TEST_TASKS))
def test_each_strategy_proves_its_test_task_in_lean(tmp_path: Path, method_id: str) -> None:
    """F-06.03, F-06.04: each method closes its task from its portfolio, checked by Lean."""
    assert IMAGE is not None
    statement = TEST_TASKS[method_id]
    target = confirmed(statement)
    lemmas = LemmaTargets(TOOLCHAIN)
    lemma_checker = LeanChecker(IMAGE, targets=lemmas.get)
    main_checker = LeanChecker(IMAGE, targets={target.id: target}.get)
    registry = MethodRegistry()
    registry.load_directory(CATALOGUE)
    agent = strategy_agents(
        registry,
        FakeModelAdapter(["by rfl"]),
        main_checker,
        model_name="claude-haiku-5-5",
        lemmas=(lemmas, lemma_checker),
        max_proposals=1,
        methods=[method_id],
        clock=lambda: NOW,
    )[method_id]
    verifier = VerificationAgent(
        main_checker,
        FileSystemArtifactStore(tmp_path / "artifacts"),
        lemma_checker=lemma_checker,
        clock=lambda: NOW,
    )
    status, sink = execute(
        {"strategy": agent, VERIFICATION_AGENT: verifier}, task(method_id, "strategy", statement)
    )
    assert status is RunStatus.COMPLETED
    (message,) = (
        p["message"]
        for p in sink.of("agent.result.reported")
        if p["message"]["agent"] == "strategy"
    )
    assert message["status"] == "PARTIAL_SUCCESS", message
    assert all(p["raw_response"] == "" for p in sink.of("proof.step.proposed"))
    if method_id == INDUCTION_METHOD:
        discovered = [d["lemma_id"] for d in sink.of("lemma.discovered")]
        assert sorted(v["lemma_id"] for v in sink.of("lemma.verified")) == sorted(discovered)
    else:
        assert sink.of("proof.step.verified")


def test_induction_keeps_a_trailing_line_comment_out_of_the_step() -> None:
    split = induction_obligations("theorem t (n : ℕ) : n + 0 = n -- note")

    step = strip_comments(split.step.lean_statement)
    assert "(ih : m + 0 = m" in step
    assert step.rstrip().endswith("(m + 1) + 0 = (m + 1)")
