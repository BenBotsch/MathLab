# ruff: noqa: RUF001  (Lean notation in statements)

"""F-22.13: preconditions read off the target statement and the recorded method choice."""

import asyncio
from uuid import uuid4

import pytest

from mathlab.benchmarks.golden_suite import EventList
from mathlab.core.event_types import StrategySelected
from mathlab.core.run import OperatingMode, Run, RunBudget, RunStatus
from mathlab.method_policy import RulePolicy
from mathlab.method_selection import MethodSelectionAgent, established_facts
from mathlab.methods.registry import CATALOGUE, MethodRegistry
from mathlab.orchestrator import AgentTask, Orchestrator
from mathlab.problems.golden import GOLDEN_M1, load_golden
from test_tactic_generator import NOW

ALWAYS = {"classical_logic_available", "hypotheses_stated"}
INDUCTION = {"induction_variable_identified", "well_founded_order_available"}


def catalogue() -> MethodRegistry:
    registry = MethodRegistry()
    registry.load_directory(CATALOGUE)
    return registry


@pytest.mark.parametrize(
    ("signature", "facts"),
    [
        ("(a b : ℤ) : a * b = b * a", {"commutative_ring_available"}),
        ("(x : ℝ) : 0 ≤ x ^ 2", {"commutative_ring_available", "ordered_field_available"}),
        ("(x : ℝ≥0) : 0 ≤ x", set()),
        ("(n : ℕ) : n + 0 = n", INDUCTION),
        ("(n m : ℕ) (h : n < m) : n ≠ m", {"implication_goal"}),
        (
            "(n : ℤ) : Even (n * (n + 1))",
            {"commutative_ring_available", "exhaustive_case_split_known"},
        ),
        ("(x : ℚ) (h : x = 1 ∨ x = 2) : x ≠ 0", {
            "commutative_ring_available",
            "ordered_field_available",
            "exhaustive_case_split_known",
            "implication_goal",
        }),
        ("(a b : Bool) : (a && b) = (b && a)", {"finite_decidable_domain"}),
        (": ∀ x : Fin 5, x = x", {"finite_decidable_domain", "finite_sets_identified"}),
        ("(a : Fin 5) (f : ℕ → ℕ) : f a = f a", {"finite_sets_identified"}),
        ("(a : Fin 5) : foo a", {"finite_sets_identified"}),
        ("(f : Fin 3 → Fin 2) : ¬Function.Injective f", {"finite_sets_identified"}),
        ("(a b : ℚ) (h : {a, b} ⊂ Finset.Icc 0 9) : a = a", {
            "commutative_ring_available",
            "ordered_field_available",
            "implication_goal",
        }),
        (": ∃ n : ℕ, n * n = 4", {"witness_type_known"}),
        (": ∃ n, n * n = 4", set()),
        (": ∃! n : ℕ, n + 1 = 1", {"unique_existence_goal"}),
        ("(l : List ℕ) : l.reverse.reverse = l", {"inductive_type_identified"}),
        (": ∀ n : ℕ, Even n → Even (n + 2)", {"implication_goal", "exhaustive_case_split_known"}),
        # The arrow is no implication of the whole statement.
        (": ∀ f : ℕ → ℕ, f = f", set()),
        (": ∃ n, n = 1 → n = 2", set()),
        (": (1 = 1 → 2 = 2) ↔ 3 = 3", set()),
        (": 1 = 1 → 2 = 2 ↔ 3 = 3", set()),
        (": 1 = 1 -> 2 = 2 <-> 3 = 3", set()),
        (": ∀ᶠ x in f, x = 1 → x = 2", set()),
        # A relation inside a type makes no hypothesis.
        ("(x : ↑{y : ℕ | 0 < y}) : x = x", set()),
        ("(x : {y : ℕ // 0 < y}) : x = x", set()),
        ("(x : Set.Elem {n : ℕ | n < 3}) : x = x", set()),
        ("(n : Fin (if 0 = 0 then 1 else 2)) : n = n", {"finite_sets_identified"}),
        ("[inst : DecidableRel ((· < ·) : α → α → Prop)] : 1 = 1", set()),
        ("(x : if 0 = 0 then ℕ else ℤ) : x = x", set()),
        ("(f : a = b → ℕ) : f = f", set()),
        ("(x : Subtype Even) : x = x", set()),
        ("(h : (a = b)) : b = a", {"implication_goal"}),
        # Only a disjunction as a whole splits into cases.
        ("(h : ((p ∨ q))) : 1 = 1", {"implication_goal", "exhaustive_case_split_known"}),
        ("(h : p ∨ q → p) : 1 = 1", set()),
        ("(h : p ∨ q → 1 = 2) : 1 = 1", {"implication_goal"}),
        ("(h : p ∨ q ↔ 1 = 2) : 1 = 1", {"implication_goal"}),
        ("(l : List ℕ → ℕ) : l = l", set()),
        ("(l : List (Fin 3)) : l = l", {"inductive_type_identified"}),
        ("(f : Finset ℕ → ℕ) : f = f", set()),
        (": ∃ n : _, n = 4", set()),
        (": ∃ (n : ℕ) (m : ℕ), n = m", {"witness_type_known"}),
        (": ∃ᶠ n : ℕ in f, n = 4", set()),
        # A start value too long for Python to read.
        (f"(n : ℕ) (h : {'9' * 5000} ≤ n) : n = n", {"implication_goal"}),
        # A comment is no part of the statement.
        ("/- (x : ℝ) Even -/ : 1 = 1", set()),
    ],
)  # fmt: skip
def test_facts_of_a_statement(signature: str, facts: set[str]) -> None:
    assert set(established_facts(f"theorem t {signature}")) == ALWAYS | facts


def test_context_that_may_redefine_names_establishes_nothing_further() -> None:
    theorem = "theorem t (x : ℝ) : x = x"

    assert "ordered_field_available" in established_facts(f"open Real Nat\n\n{theorem}")
    assert set(established_facts(f'local notation "ℝ" => Nat\n\n{theorem}')) == ALWAYS
    assert set(established_facts(f"open Real\ndef Even (n : Nat) := n\n\n{theorem}")) == ALWAYS


def test_unreadable_statement_keeps_only_classical_logic() -> None:
    assert set(established_facts("example : True")) == {"classical_logic_available"}
    assert set(established_facts("theorem t /- open")) == {"classical_logic_available"}


def test_every_precondition_of_an_executable_method_can_be_established() -> None:
    statements = [
        "(x : ℝ) (h : 0 < x) : x ≠ 0",
        "(n : ℕ) : Even (n * (n + 1))",
        "(a : Fin 5) : a = a",
        "(l : List ℕ) : l = l",
        ": ∃ n : ℕ, n = 4",
        ": ∃! n : ℕ, n = 4",
    ]
    established = {fact for s in statements for fact in established_facts(f"theorem t {s}")}
    needed = {
        p for m in catalogue().latest() if m.execution == "executable" for p in m.preconditions
    }
    assert needed == established


def select(statement: str, registry: MethodRegistry) -> tuple[MethodSelectionAgent, EventList]:
    problem = uuid4()
    agent = MethodSelectionAgent(
        registry, RulePolicy(registry, None), problem_id=problem, lean_statement=statement
    )
    run = Run(
        id=uuid4(),
        version=1,
        created_at=NOW,
        problem_id=problem,
        mode=OperatingMode.BLIND_REDISCOVERY,
        budget=RunBudget(max_model_calls=1, max_runtime_seconds=60),
    )
    sink = EventList()
    orchestrator = Orchestrator(run, sink, {"methods": agent}, clock=lambda: NOW)
    status = asyncio.run(orchestrator.execute([AgentTask(task_id="t", agent_id="methods")]))
    assert status is RunStatus.COMPLETED
    return agent, sink


def test_choice_is_recorded_with_evidence_and_alternatives() -> None:
    agent, sink = select("theorem t (n : ℕ) : ∑ k ∈ Finset.range n, k = n", catalogue())

    [event] = [e for e in sink.events if e.type == "strategy.selected"]
    payload = StrategySelected.model_validate(event.payload, strict=False)
    assert payload.method == "proof.induction.natural_numbers"
    assert payload.problem_id == event.problem_id and payload.attempt_id is None
    assert payload.reason is not None
    assert "experience not consulted" in payload.reason
    assert "induction_variable_identified: n is a natural number" in payload.reason
    reasons = {a.method: a.reason for a in payload.alternatives}
    assert reasons["proof.inequality"] == "preconditions not met: ordered_field_available"
    assert agent.guidance is not None
    offered = [line.split(":")[0] for line in agent.guidance.splitlines() if line.startswith("- ")]
    assert offered[0] == "- proof.induction.natural_numbers"
    assert set(offered[1:]) == {"- proof.contradiction", "- proof.direct"}


def test_without_an_eligible_method_nothing_is_recorded() -> None:
    registry = MethodRegistry()
    registry.register(catalogue().get("proof.inequality"))
    agent, sink = select("theorem t (n : ℕ) : n = n", registry)

    assert not [e for e in sink.events if e.type == "strategy.selected"]
    [result] = [e for e in sink.events if e.type == "agent.result.reported"]
    message = result.payload["message"]
    assert isinstance(message, dict) and message["status"] == "FAILURE"
    assert agent.guidance is None


def test_no_golden_task_gets_a_method_without_its_preconditions() -> None:
    registry = catalogue()
    for task in load_golden(GOLDEN_M1).tasks:
        _, sink = select(task.lean_statement, registry)
        [event] = [e for e in sink.events if e.type == "strategy.selected"]
        method = registry.get(str(event.payload["method"]))
        assert set(method.preconditions) <= set(established_facts(task.lean_statement))
