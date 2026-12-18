# ruff: noqa: RUF001  (Lean notation)

"""Workflows for conjecture research and exploration (F-25.07).

The tools are the fakes of ``test_refutation``; the end-to-end run with the real SMT, numeric and
Lean images is not part of this file.
"""

import asyncio
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from mathlab.conjecture_research import (
    WORKFLOWS,
    ResearchModeError,
    ResearchOutcome,
    ResearchStep,
    proof_tactics,
    research_conjecture,
)
from mathlab.core.agent_messages import AgentResultMessage
from mathlab.core.contracts import (
    EngineUnavailableError,
    RequestContext,
    SimulationRequest,
    SimulationResponse,
    VerifyRequest,
)
from mathlab.core.event_types import (
    EVENT_PAYLOADS,
    HypothesisFormalized,
    HypothesisLevelChanged,
    Payload,
)
from mathlab.core.levels import EpistemicLevel
from mathlab.core.run import OperatingMode
from mathlab.core.target import ConfirmedStatement
from mathlab.engines.lean_check import CheckOutcome
from mathlab.engines.smt_engine import SmtEngine
from mathlab.orchestrator import ORCHESTRATOR_EVENTS, AgentContext, AgentTask
from mathlab.refutation import Conjecture, RefutationError, conjecture_target
from mathlab.storage.artifacts import FileSystemArtifactStore
from test_obligations import NOW
from test_orchestrator import MemorySink, Scripted, message, orchestrator, task
from test_refutation import FakeChecker, FakeNumeric, FakeSmt, ctx

L = EpistemicLevel
RESEARCH = OperatingMode.CONJECTURE_RESEARCH
EXPLORATION = OperatingMode.MATHEMATICAL_EXPLORATION

FALSE_SQUARE = (("x > 0",), "x**2 > x")
"""Violated by x = 1/2, which the exact special values find."""
TRUE_SQUARE = (("x > 1",), "x**2 > x")
"""True; every tested point confirms it."""
LATE_VIOLATION = (("x > 0",), "x**2 < 100*x")
"""False from x = 100 on; no special value reaches that far, only the SMT solver does."""
VACUOUS = (("x > 1", "x < 0"), "x > 5")
"""The hypotheses contradict each other, so no tested point satisfies them."""


def conjecture(hypotheses: tuple[str, ...], claim: str) -> Conjecture:
    return Conjecture(
        statement_id=uuid4(), variables={"x": "real"}, hypotheses=hypotheses, claim=claim
    )


class Quiet(FakeNumeric):
    """A simulation that samples no violation."""

    async def simulate(self, request: SimulationRequest, ctx: RequestContext) -> SimulationResponse:
        return SimulationResponse(summary={"samples": [], "counterexamples": []})


class Picky(FakeChecker):
    """Accepts the proofs for which ``accepts`` is true."""

    def __init__(
        self, goal: ConfirmedStatement, accepts: Callable[[str], bool], *, down: bool = False
    ) -> None:
        super().__init__(goal, accept=False)
        self.accepts, self.down = accepts, down

    async def check_outcome(self, request: VerifyRequest, ctx: RequestContext) -> CheckOutcome:
        if self.down and "∃" not in request.lean_code:
            raise EngineUnavailableError("docker is not running")
        self.accept = self.accepts(request.proof_code)
        return await super().check_outcome(request, ctx)


class Run:
    """One workflow run with its events and the checkers built for the generated goals."""

    def __init__(self, tmp_path: Path) -> None:
        self.tmp_path = tmp_path
        self.events: list[tuple[str, Payload]] = []
        self.checkers: list[FakeChecker] = []

    def types(self) -> list[str]:
        return [t for t, _ in self.events]

    def changes(self) -> list[HypothesisLevelChanged]:
        return [p for t, p in self.events if isinstance(p, HypothesisLevelChanged)]

    def go(
        self,
        statement: Conjecture,
        *,
        mode: OperatingMode = RESEARCH,
        smt: SmtEngine | None = None,
        numeric: Any = None,
        accepts: Callable[[str], bool] = lambda _: True,
        down: bool = False,
        announce: bool = True,
    ) -> ResearchOutcome:
        def checker_for(goal: ConfirmedStatement) -> FakeChecker:
            self.checkers.append(Picky(goal, accepts, down=down))
            return self.checkers[-1]

        return asyncio.run(
            research_conjecture(
                statement,
                mode=mode,
                emit=lambda t, p: self.events.append((t, p)),
                smt=smt or FakeSmt(None),
                numeric=numeric or Quiet(),
                checker_for=checker_for,
                store=FileSystemArtifactStore(self.tmp_path),
                ctx=ctx(),
                problem_id=uuid4(),
                created_at=NOW,
                announce=announce,
            )
        )


@pytest.fixture
def run(tmp_path: Path) -> Run:
    return Run(tmp_path)


# --- the path of a conjecture -------------------------------------------------------------------


def test_true_conjecture_is_supported_and_then_formally_verified(run: Run) -> None:
    statement = conjecture(*TRUE_SQUARE)
    outcome = run.go(statement)
    assert outcome.trail == (L.CONJECTURED, L.NUMERICALLY_SUPPORTED, L.FORMALLY_VERIFIED)
    assert outcome.level is L.FORMALLY_VERIFIED
    assert run.types() == [
        "hypothesis.created",
        "hypothesis.formalized",
        "simulation.run.completed",
        "hypothesis.level.changed",
        "lemma.verified",
        "hypothesis.level.changed",
    ]
    supported, verified = run.changes()
    assert supported.hypothesis_id == verified.hypothesis_id == statement.statement_id
    assert (supported.from_level, supported.to_level) == (L.CONJECTURED, L.NUMERICALLY_SUPPORTED)
    assert (verified.from_level, verified.to_level) == (
        L.NUMERICALLY_SUPPORTED,
        L.FORMALLY_VERIFIED,
    )
    evidence = outcome.evidence
    assert evidence is not None and supported.evidence_id == evidence.id
    assert evidence.kind == "numerical" and evidence.subject_id == statement.statement_id
    [check] = outcome.proof_checks
    assert check.result is not None and verified.verification_result_id == check.result.id
    assert check.result.formal_statement_id == statement.statement_id
    assert "sampled" in supported.reason and supported.simulation_run_ids


def test_proof_goal_is_the_conjecture_itself(run: Run) -> None:
    statement = conjecture(*TRUE_SQUARE)
    run.go(statement)
    target = conjecture_target(statement, problem_id=uuid4(), created_at=NOW)
    assert target.lean_code == "theorem conjecture : ∀ (x : ℝ), (x > 1) → (x^2 > x)"
    assert target.formal_statement_id == statement.statement_id
    [checker] = run.checkers
    assert checker.goal.lean_code == target.lean_code
    assert checker.proofs == ["by intro x _h1; linarith"]


def test_false_conjecture_is_refuted_by_a_checked_counterexample(run: Run) -> None:
    statement = conjecture(*FALSE_SQUARE)
    outcome = run.go(statement, smt=FakeSmt({"x": "1/2"}), numeric=FakeNumeric())
    assert outcome.trail == (L.CONJECTURED, L.REFUTED)
    assert run.types() == [
        "hypothesis.created",
        "hypothesis.formalized",
        "simulation.run.completed",
        "counterexample.found",
        "counterexample.checked",
        "hypothesis.created",
        "hypothesis.level.changed",
    ]
    found = next(p for t, p in run.events if t == "counterexample.found")
    checked = next(p for t, p in run.events if t == "counterexample.checked")
    [change] = run.changes()
    assert change.to_level is L.REFUTED
    assert change.counterexample_id == found.counterexample_id  # type: ignore[attr-defined]
    assert change.verification_result_id == checked.verification_result_id  # type: ignore[attr-defined]
    assert outcome.evidence is None
    assert len(run.checkers) == 1, "a refuted conjecture gets no proof attempt"


def test_counterexample_that_sampling_misses_refutes_a_supported_conjecture(run: Run) -> None:
    outcome = run.go(conjecture(*LATE_VIOLATION), smt=FakeSmt({"x": "100"}))
    assert outcome.trail == (L.CONJECTURED, L.NUMERICALLY_SUPPORTED, L.REFUTED)
    assert outcome.evidence is not None
    assert [c.to_level for c in run.changes()] == [L.NUMERICALLY_SUPPORTED, L.REFUTED]
    assert len(run.checkers) == 1


def test_proof_attempts_try_the_next_tactic(run: Run) -> None:
    outcome = run.go(conjecture(*TRUE_SQUARE), accepts=lambda proof: "nlinarith" in proof)
    assert outcome.level is L.FORMALLY_VERIFIED
    [checker] = run.checkers
    assert [p.split("; ")[1].split(" ")[0] for p in checker.proofs] == ["linarith", "nlinarith"]
    assert run.types()[-3:] == ["proof.step.rejected", "lemma.verified", "hypothesis.level.changed"]
    assert [c.status.value for c in outcome.proof_checks] == ["REJECTED", "VERIFIED"]


def test_rejected_proof_attempts_leave_the_conjecture_unresolved(run: Run) -> None:
    outcome = run.go(conjecture(*TRUE_SQUARE), accepts=lambda _: False)
    assert outcome.trail == (L.CONJECTURED, L.NUMERICALLY_SUPPORTED, L.UNRESOLVED)
    assert run.types().count("proof.step.rejected") == 3
    assert "lemma.verified" not in run.types()
    last = run.changes()[-1]
    assert last.verification_result_id is None and "all 3" in last.reason
    assert "stays open" in outcome.note


def test_unconfirmed_counterexample_decides_nothing(run: Run) -> None:
    outcome = run.go(
        conjecture(*FALSE_SQUARE),
        smt=FakeSmt({"x": "1/2"}),
        numeric=FakeNumeric(),
        accepts=lambda _: False,
    )
    assert outcome.trail == (L.CONJECTURED, L.UNRESOLVED)
    assert "counterexample.found" in run.types()
    assert "counterexample.checked" not in run.types()
    assert L.REFUTED not in outcome.trail


def test_unconfirmed_late_counterexample_stops_before_the_proof_attempt(run: Run) -> None:
    outcome = run.go(
        conjecture(*LATE_VIOLATION), smt=FakeSmt({"x": "100"}), accepts=lambda _: False
    )
    assert outcome.trail == (L.CONJECTURED, L.NUMERICALLY_SUPPORTED, L.UNRESOLVED)
    assert len(run.checkers) == 1, "only the counterexample was checked, no proof was tried"


def test_tests_that_satisfy_no_hypothesis_prove_nothing(run: Run) -> None:
    outcome = run.go(conjecture(*VACUOUS))
    assert outcome.trail == (L.CONJECTURED,)
    assert outcome.evidence is None and run.checkers == []
    assert "say nothing" in outcome.note
    assert run.types() == [
        "hypothesis.created",
        "hypothesis.formalized",
        "simulation.run.completed",
    ]


# --- modes --------------------------------------------------------------------------------------


def test_exploration_ends_at_the_experimental_finding(run: Run) -> None:
    outcome = run.go(conjecture(*TRUE_SQUARE), mode=EXPLORATION)
    assert outcome.trail == (L.CONJECTURED, L.NUMERICALLY_SUPPORTED)
    assert run.checkers == [] or all("∃" in c.goal.lean_code for c in run.checkers)
    assert "lemma.verified" not in run.types()


def test_exploration_still_refutes(run: Run) -> None:
    outcome = run.go(
        conjecture(*FALSE_SQUARE),
        mode=EXPLORATION,
        smt=FakeSmt({"x": "1/2"}),
        numeric=FakeNumeric(),
    )
    assert outcome.level is L.REFUTED


def test_workflows_name_their_steps() -> None:
    assert WORKFLOWS[RESEARCH] == tuple(ResearchStep)
    assert ResearchStep.ATTEMPT_PROOF not in WORKFLOWS[EXPLORATION]
    assert set(WORKFLOWS) == {RESEARCH, EXPLORATION}


@pytest.mark.parametrize(
    "mode",
    [
        OperatingMode.BLIND_REDISCOVERY,
        OperatingMode.ASSISTED_REDISCOVERY,
        OperatingMode.ALTERNATIVE_PROOF,
    ],
)
def test_other_modes_have_no_research_workflow(run: Run, mode: OperatingMode) -> None:
    with pytest.raises(ResearchModeError, match=mode.value):
        run.go(conjecture(*TRUE_SQUARE), mode=mode)
    assert run.events == []


# --- records ------------------------------------------------------------------------------------


def test_conjecture_outside_the_fragment_writes_nothing(run: Run) -> None:
    with pytest.raises(RefutationError, match="function"):
        run.go(conjecture((), "sin(x) > 0"))
    assert run.events == []


def test_announce_false_skips_the_stored_hypothesis(run: Run) -> None:
    run.go(conjecture(*TRUE_SQUARE), announce=False)
    assert "hypothesis.created" not in run.types()


def test_hypothesis_is_announced_as_conjectured_with_its_mode(run: Run) -> None:
    statement = conjecture(*TRUE_SQUARE)
    run.go(statement, mode=EXPLORATION)
    _, created = run.events[0]
    assert created.hypothesis_id == statement.statement_id  # type: ignore[attr-defined]
    assert created.epistemic_level == "CONJECTURED"  # type: ignore[attr-defined]
    assert created.findings["mode"] == "MATHEMATICAL_EXPLORATION"  # type: ignore[attr-defined]


def test_hypothesis_is_linked_to_its_formal_statement(run: Run) -> None:
    statement = conjecture(*TRUE_SQUARE)
    run.go(statement)
    target = conjecture_target(statement, problem_id=uuid4(), created_at=NOW)
    formalized = next(p for t, p in run.events if t == "hypothesis.formalized")
    assert isinstance(formalized, HypothesisFormalized)
    assert formalized.hypothesis_id == formalized.formal_statement_id == statement.statement_id
    assert formalized.lean_code == target.lean_code
    assert [(d.symbol, d.domain) for d in formalized.domains] == [("x", "real")]
    assert formalized.preconditions == statement.hypotheses


def test_announce_false_writes_no_formalization(run: Run) -> None:
    run.go(conjecture(*TRUE_SQUARE), announce=False)
    assert "hypothesis.formalized" not in run.types()


def test_every_event_belongs_to_the_catalogue(run: Run) -> None:
    run.go(conjecture(*FALSE_SQUARE), smt=FakeSmt({"x": "1/2"}), numeric=FakeNumeric())
    run.go(conjecture(*TRUE_SQUARE))
    for event_type, payload in run.events:
        assert isinstance(payload, EVENT_PAYLOADS[event_type])


def test_unreachable_checker_keeps_the_events_written_so_far(run: Run) -> None:
    with pytest.raises(EngineUnavailableError):
        run.go(conjecture(*TRUE_SQUARE), accepts=lambda _: True, down=True)
    assert run.types() == [
        "hypothesis.created",
        "hypothesis.formalized",
        "simulation.run.completed",
        "hypothesis.level.changed",
    ]
    assert [c.to_level for c in run.changes()] == [L.NUMERICALLY_SUPPORTED]


def test_level_changes_form_one_unbroken_chain(run: Run) -> None:
    cases: list[tuple[Conjecture, dict[str, Any]]] = [
        (conjecture(*TRUE_SQUARE), {}),
        (conjecture(*TRUE_SQUARE), {"accepts": lambda _: False}),
        (conjecture(*FALSE_SQUARE), {"smt": FakeSmt({"x": "1/2"}), "numeric": FakeNumeric()}),
        (conjecture(*LATE_VIOLATION), {"smt": FakeSmt({"x": "100"})}),
    ]
    for statement, options in cases:
        run.events.clear()
        outcome = run.go(statement, **options)
        chain = run.changes()
        assert chain[0].from_level is L.CONJECTURED
        assert all(a.to_level is b.from_level for a, b in pairwise(chain))
        assert chain[-1].to_level is outcome.level
        assert {c.hypothesis_id for c in chain} == {statement.statement_id}


def test_agents_cannot_write_level_changes() -> None:
    assert "hypothesis.level.changed" in ORCHESTRATOR_EVENTS

    class Forger(Scripted):
        async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
            ctx.emit(
                "hypothesis.level.changed",
                HypothesisLevelChanged(
                    hypothesis_id=uuid4(),
                    from_level=L.CONJECTURED,
                    to_level=L.UNRESOLVED,
                    reason="forged",
                ),
            )
            return message(task)

    sink = MemorySink()
    asyncio.run(orchestrator(sink, {"f": Forger()}).execute([task("f", "t1")]))
    assert ("f", "FAILED") in sink.statuses()
    assert sink.of("hypothesis.level.changed") == []


# --- tactics ------------------------------------------------------------------------------------


def test_tactics_introduce_the_variables_and_hypotheses_by_name() -> None:
    statement = Conjecture(
        statement_id=uuid4(),
        variables={"a": "real", "b": "real"},
        hypotheses=("a > 0", "b > 0"),
        claim="a*b > 0",
    )
    linarith, nlinarith, positivity = proof_tactics(statement)
    assert linarith == "by intro a b _h1 _h2; linarith"
    assert nlinarith == (
        "by intro a b _h1 _h2; nlinarith "
        "[sq_nonneg a, sq_nonneg b, sq_nonneg (a - 1), sq_nonneg (b - 1), sq_nonneg (a - b)]"
    )
    assert positivity == "by intro a b _h1 _h2; positivity"


def test_tactic_hints_are_capped() -> None:
    names = [f"v{i}" for i in range(6)]
    statement = Conjecture(
        statement_id=uuid4(),
        variables=dict.fromkeys(names, "real"),
        claim=" + ".join(names) + " > 0",
    )
    hints = proof_tactics(statement)[1].split("[")[1].rstrip("]").split(", ")
    assert len(hints) == 12
