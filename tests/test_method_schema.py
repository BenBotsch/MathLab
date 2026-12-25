"""F-06.01: proof method definitions in YAML (ARCH §5.2)."""

from pathlib import Path

import pytest

import mathlab.methods
from mathlab.methods.schema import MethodDefinitionError, load_method, parse_method

EXAMPLE = Path(mathlab.methods.__file__).parent / "induction_natural_numbers.yaml"


def example_text() -> str:
    return EXAMPLE.read_text(encoding="utf-8")


def test_arch_induction_example_validates() -> None:
    method = load_method(EXAMPLE)

    assert method.id == "proof.induction.natural_numbers"
    assert method.version == "1.0"
    assert method.category == "induction"
    assert method.applicable_to == (
        "universally_quantified_statements",
        "natural_number_parameters",
        "recursive_structures",
    )
    assert method.preconditions == (
        "induction_variable_identified",
        "well_founded_order_available",
    )
    assert method.strategy == (
        "prove_base_case",
        "assume_induction_hypothesis",
        "construct_successor_goal",
        "prove_induction_step",
    )
    assert method.tools == ("lean4", "sympy", "lemma_retrieval")
    assert method.failure_types == (
        "base_case_failed",
        "induction_hypothesis_insufficient",
        "induction_step_failed",
    )
    assert method.feedback == (
        "verified_subgoals",
        "remaining_obligations",
        "proof_depth",
        "computational_cost",
    )


def test_a_definition_without_execution_is_not_executable() -> None:
    text = example_text()
    assert parse_method(text).execution == "executable"
    without = text.replace("  execution: executable\n", "")
    assert without != text
    assert parse_method(without).execution == "not_executable"
    with pytest.raises(MethodDefinitionError, match=r"method\.execution"):
        parse_method(text.replace("execution: executable", "execution: maybe"))


def test_version_keeps_its_text() -> None:
    method = parse_method(example_text().replace("version: 1.0", "version: 1.10"))
    assert method.version == "1.10"


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        (
            "  tools:\n    - lean4\n    - sympy\n    - lemma_retrieval\n",
            "",
            "method.tools: Field required",
        ),
        ("category: induction", "category: induction\n  author: someone", "method.author"),
        ("id: proof.induction.natural_numbers", "id: Induction", "method.id"),
        ("version: 1.0", "version: one", "method.version"),
        ("    - sympy\n", "    - lean4\n", "duplicate entries: lean4"),
        ("category: induction", "category:\n    - induction", "method.category"),
        (
            "  failure_types:\n    - base_case_failed\n",
            "  failure_types: []\n  x:\n    - a\n",
            "method.failure_types",
        ),
    ],
)
def test_invalid_definitions_are_rejected_with_a_message(old: str, new: str, expected: str) -> None:
    text = example_text()
    assert old in text
    with pytest.raises(MethodDefinitionError, match=expected) as error:
        parse_method(text.replace(old, new), source="bad.yaml")
    assert str(error.value).startswith("bad.yaml: ")


@pytest.mark.parametrize("text", ["method: [unclosed", "- just\n- a list\n", "", "method: x\n"])
def test_malformed_documents_are_rejected(text: str) -> None:
    with pytest.raises(MethodDefinitionError):
        parse_method(text)
