"""Alternative proofs and method diversity (F-08.10).

The Lean test needs the Lean image (``MATHLAB_TEST_LEAN_IMAGE``).
"""

import json
import os
from pathlib import Path

import pytest

from mathlab.agents.strategy_agents import (
    ALGEBRA_METHOD,
    CONTRADICTION_METHOD,
    INDUCTION_METHOD,
    PORTFOLIOS,
    strategy_agents,
)
from mathlab.agents.verification_agent import VerificationAgent
from mathlab.benchmarks.alternative_proofs import (
    AlternativeProofReport,
    ProofRoute,
    distance,
    diversity,
    find_alternatives,
    structure,
)
from mathlab.benchmarks.golden_suite import confirm_task
from mathlab.benchmarks.strategy_comparison import CATALOGUE
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.run import OperatingMode
from mathlab.engines.lean_check import TOOLCHAIN, LeanChecker
from mathlab.methods.registry import MethodRegistry
from mathlab.model_adapter import FakeModelAdapter
from mathlab.problems.golden import load_golden
from mathlab.proofs.lemmas import LemmaTargets
from mathlab.storage.artifacts import FileSystemArtifactStore
from test_strategy_comparison import ByTheorem, Recorder
from test_tactic_generator import NOW

IMAGE = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")
GOLDEN = {t.id: t for t in load_golden().tasks}
BUDGET = AttemptBudget(model_calls=1, tokens=None, runtime_seconds=60)
ALGEBRAIC = PORTFOLIOS[ALGEBRA_METHOD]["proof"][-1]
BASE = PORTFOLIOS[INDUCTION_METHOD]["base_case"][0]
STEP = PORTFOLIOS[INDUCTION_METHOD]["induction_step"][1]


def registry() -> MethodRegistry:
    catalogue = MethodRegistry()
    catalogue.load_directory(CATALOGUE)
    return catalogue


def route(method: str, *proofs: str) -> ProofRoute:
    return ProofRoute(method=method, proofs=proofs, structure=structure(proofs))


def test_structure_keeps_tactic_names_and_drops_names_terms_and_layout() -> None:
    assert structure([STEP]) == ("rw", "omega", "omega", "ring")
    renamed = STEP.replace("ih", "hyp").replace("\n  ", "\n    ")
    assert structure([renamed]) == structure([STEP])
    assert structure(["by simp"]) == ("simp",)


def test_distance_counts_method_and_structure_not_text() -> None:
    ring = route(ALGEBRA_METHOD, "by ring")
    # Another text, same method and structure: not a different proof (ARCH §3.3).
    assert distance(ring, route(ALGEBRA_METHOD, "by\n  ring")) == 0.0
    assert distance(ring, route(ALGEBRA_METHOD, "by ring_nf")) == 0.5
    assert distance(ring, route(INDUCTION_METHOD, "by ring")) == 0.5
    assert distance(ring, route(INDUCTION_METHOD, BASE, STEP)) == 1.0


def test_diversity_of_no_one_and_several_routes() -> None:
    assert diversity([]).mean_distance == 0.0
    single = diversity([route(ALGEBRA_METHOD, "by ring")])
    assert (single.routes, single.methods, single.mean_distance) == (1, 1, 0.0)
    measure = diversity(
        [
            route(ALGEBRA_METHOD, "by ring"),
            route(ALGEBRA_METHOD, "by\n ring"),
            route(INDUCTION_METHOD, BASE, STEP),
        ]
    )
    assert (measure.routes, measure.methods, measure.structures) == (3, 2, 2)
    assert measure.mean_distance == pytest.approx((0 + 1 + 1) / 3)


def search(first: ProofRoute | None = None, **valid: str) -> AlternativeProofReport:
    target = confirm_task(GOLDEN["g08"], NOW)
    checker = ByTheorem(**valid)
    agents = strategy_agents(
        registry(),
        FakeModelAdapter(["by rfl"]),
        checker,
        model_name="replay",
        lemmas=(LemmaTargets(TOOLCHAIN), checker),
        max_proposals=1,
        clock=lambda: NOW,
    )
    return find_alternatives(
        target,
        agents,
        Recorder,
        budget=BUDGET,
        first=first,
        clock=lambda: NOW,
        monotonic=iter(range(1000)).__next__,
    )


def test_odd_sum_has_an_algebraic_and_an_inductive_route() -> None:
    report = search(g08=ALGEBRAIC, g08_base=BASE, g08_step=STEP)
    assert report.mode is OperatingMode.ALTERNATIVE_PROOF
    routes = {r.method: r for r in report.routes}
    assert set(routes) == {ALGEBRA_METHOD, INDUCTION_METHOD}
    assert routes[ALGEBRA_METHOD].proofs == (ALGEBRAIC,)
    assert routes[INDUCTION_METHOD].proofs == (BASE, STEP)
    assert report.unproved == (CONTRADICTION_METHOD,)
    assert report.diversity.methods == 2 and report.diversity.mean_distance == 1.0
    # The measure is stored: the report round-trips through JSON.
    stored = json.loads(report.model_dump_json())
    assert stored["diversity"]["version"] == "method-structure-v1"
    assert AlternativeProofReport.model_validate(stored) == report


def test_the_first_method_is_not_searched_again() -> None:
    first = route(INDUCTION_METHOD, BASE, STEP)
    report = search(first, g08=ALGEBRAIC)
    assert report.first_method == INDUCTION_METHOD
    assert [r.method for r in report.routes] == [INDUCTION_METHOD, ALGEBRA_METHOD]


def test_a_partly_verified_induction_is_no_route() -> None:
    report = search(g08_base=BASE)
    assert report.routes == ()
    assert set(report.unproved) == {ALGEBRA_METHOD, CONTRADICTION_METHOD, INDUCTION_METHOD}
    assert report.diversity.routes == 0


@pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_both_odd_sum_routes_are_verified_in_lean(tmp_path: Path) -> None:
    """F-08.10: the algebraic (ARCH §15.2) and the inductive proof of g08, checked by Lean."""
    assert IMAGE is not None
    target = confirm_task(GOLDEN["g08"], NOW)
    lemmas = LemmaTargets(TOOLCHAIN)
    checker = LeanChecker(IMAGE, targets={target.id: target}.get)
    lemma_checker = LeanChecker(IMAGE, targets=lemmas.get)
    store = FileSystemArtifactStore(tmp_path / "artifacts")
    agents = strategy_agents(
        registry(),
        FakeModelAdapter(["by rfl"]),
        checker,
        model_name="replay",
        lemmas=(lemmas, lemma_checker),
        max_proposals=1,
        clock=lambda: NOW,
    )
    agents = {m: a for m, a in agents.items() if m != CONTRADICTION_METHOD}
    report = find_alternatives(
        target,
        agents,
        lambda: VerificationAgent(checker, store, lemma_checker=lemma_checker, clock=lambda: NOW),
        budget=AttemptBudget(model_calls=1, tokens=None, runtime_seconds=1800),
        clock=lambda: NOW,
    )
    assert {r.method for r in report.routes} == {ALGEBRA_METHOD, INDUCTION_METHOD}, report
    assert report.diversity.mean_distance == 1.0
