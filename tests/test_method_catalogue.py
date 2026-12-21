"""F-06.04: the method catalogue covers the table of ARCH §5.1 and its special methods."""

from mathlab.knowledge.method_experience import MethodExperience
from mathlab.method_policy import ProblemContext, RulePolicy
from mathlab.methods.registry import CATALOGUE, MethodRegistry

TABLE = {
    "proof.direct": "Direkter Beweis",
    "proof.contradiction": "Widerspruch",
    "proof.contraposition": "Kontraposition",
    "proof.induction.natural_numbers": "Vollständige Induktion",
    "proof.induction.structural": "Strukturelle Induktion",
    "proof.case_analysis": "Fallunterscheidung",
    "proof.existence.constructive": "Konstruktiver Existenzbeweis",
    "proof.uniqueness": "Eindeutigkeit",
    "proof.extremal_principle": "Extremalprinzip",
    "proof.invariant": "Invarianten",
    "proof.monovariant": "Monovarianten",
    "proof.bijection": "Bijektion",
    "proof.pigeonhole": "Schubfachprinzip",
    "proof.symmetry": "Symmetrie",
    "proof.inequality": "Ungleichungen",
    "proof.algebra.manipulation": "Algebraische Umformung",
    "proof.geometry.synthetic": "Geometrischer Beweis",
    "proof.probabilistic": "Probabilistische Methode",
    "proof.generating_functions": "Erzeugende Funktionen",
    "proof.linear_algebra": "Lineare Algebra",
    "proof.reduction": "Reduktion",
    "proof.interval": "Intervallbeweis",
    "proof.exhaustive_search": "Exhaustive Suche",
}

SPECIAL = {
    "proof.special.compactness": "Kompaktheit",
    "proof.special.fixed_point": "Fixpunktsätze",
    "proof.special.diagonalization": "Diagonalisierung",
    "proof.special.analytic_continuation": "analytische Fortsetzung",
    "proof.special.groebner_basis": "Gröbnerbasen",
    "proof.special.algebraic_geometry": "algebraische Geometrie",
    "proof.special.inversion_theorem": "Inversionssätze",
    "proof.special.representations": "Darstellungen",
    "proof.special.spectral": "Spektralmethoden",
}


def catalogue() -> MethodRegistry:
    registry = MethodRegistry()
    registry.load_directory(CATALOGUE)
    return registry


def test_the_catalogue_holds_the_table_and_the_special_methods() -> None:
    methods = {m.id: m for m in catalogue().latest()}

    assert len(TABLE) == 23
    assert set(methods) == set(TABLE) | set(SPECIAL)
    assert all(methods[i].execution == "not_executable" for i in SPECIAL)


def test_the_policy_only_selects_executable_methods_from_the_catalogue() -> None:
    registry = catalogue()
    facts = frozenset(f for m in registry.latest() for f in m.preconditions)
    selection = RulePolicy(registry, MethodExperience()).select(
        ProblemContext(problem_class="number_theory", suggested=("spectral",), facts=facts)
    )

    planned = {m.id for m in registry.latest() if m.execution == "not_executable"}
    assert selection.method.id not in planned
    assert {
        a.method for a in selection.alternatives if a.reason == "method is not executable"
    } == planned
