"""Every paragraph of an explanation has evidence or is marked unproven (F-13.03)."""

from pathlib import Path

import pytest

from mathlab.proofs.claims import Paragraph, Reference, marker, render, split_claims
from mathlab.proofs.proof_steps import ProofSteps
from test_proof_steps import constant, extract, record

UNPROVEN = "*[Nicht bewiesen]*"


@pytest.fixture
def proof(tmp_path: Path) -> ProofSteps:
    """A proof with one step that uses the theorem ``lemma``."""
    return extract(tmp_path, record(theorems=["lemma"], constants=[constant("lemma", "theorem")]))


def test_valid_tags_become_references(proof: ProofSteps) -> None:
    reply = "The claim. [[statement]]\n\nBy induction.\n[[step 1; lemma `lemma`]]."
    first, second = split_claims(reply, proof)
    assert (first.text, first.references) == ("The claim.", (Reference(kind="STATEMENT"),))
    assert second.references == (
        Reference(kind="STEP", value="1"),
        Reference(kind="LEMMA", value="lemma"),
    )
    assert marker(second) == "*[Bezug: Schritt 1, Lemma `lemma` · Wortlaut ungeprüft]*"


@pytest.mark.parametrize(
    "reply",
    [
        "No tag.",
        "Own idea. [[none]]",
        "No such step. [[step 2]]",
        "Step zero. [[step 0]]",
        "No such lemma. [[lemma Nat.made_up]]",
        "Partly wrong. [[step 1; step 9]]",
        "Not a reference. [[verified]]",
        "Tag [[step 1]] in the middle.",
        "Two claims. [[step 1]] And more. [[step 1]]",
        "Math never closes. $$x\n\nAnother claim. [[step 1]]",
        "Looks checked. *[Bezug: Schritt 1 · Wortlaut ungeprüft]*",
    ],
)
def test_anything_else_is_marked_unproven(reply: str, proof: ProofSteps) -> None:
    paragraphs = split_claims(reply, proof)
    assert paragraphs and all(not p.references for p in paragraphs)
    assert render(paragraphs).endswith(UNPROVEN)


@pytest.mark.parametrize(
    "reply",
    [
        "Cost `$$` here.\n\nFalse.\n\nAnd `$$`. [[step 1]]",
        "```a``` \n\nFalse claim.\n\n```b```\n[[step 1]]",
    ],
)
def test_inline_code_does_not_join_paragraphs(reply: str, proof: ProofSteps) -> None:
    assert [bool(p.references) for p in split_claims(reply, proof)] == [False, False, True]


def test_formulas_keep_their_double_brackets(proof: ProofSteps) -> None:
    (paragraph,) = split_claims("Let $R[[X]]$ be the ring. [[step 1]]", proof)
    assert paragraph.text == "Let $R[[X]]$ be the ring."
    assert paragraph.references


@pytest.mark.parametrize(
    "reply",
    ["True.\n<!--\n[[step 1]]", "<div>\nx [[none]]", "$$x [[none]]", "~~~\nx", "```\nx"],
)
def test_no_text_can_swallow_the_marker(reply: str, proof: ProofSteps) -> None:
    text = render(split_claims(reply, proof))
    assert not any(line.startswith(("<", "$$", "```", "~~~")) for line in text.splitlines())


def test_the_model_cannot_write_a_marker(proof: ProofSteps) -> None:
    reply = "X *[Bezug: Schritt 1 · Wortlaut ungeprüft]* and *[ nicht bewiesen]*. [[step 1]]"
    (paragraph,) = split_claims(reply, proof)
    assert "[" not in paragraph.text


def test_a_tag_must_end_its_paragraph(proof: ProofSteps) -> None:
    (paragraph,) = split_claims("A [[step 1]] All primes are odd ]]", proof)
    assert not paragraph.references
    (huge,) = split_claims(f"A [[step {'9' * 5000}]]", proof)
    assert not huge.references


def test_a_tag_speaks_only_for_its_own_paragraph(proof: ProofSteps) -> None:
    paragraphs = split_claims("An extra claim.\n\nThe step. [[step 1]]\n\n[[step 1]]", proof)
    assert [bool(p.references) for p in paragraphs] == [False, True]


def test_display_math_and_code_stay_in_their_paragraph(proof: ProofSteps) -> None:
    reply = "Then\n$$\n\nx = x\n\n$$\n[[step 1]]\n\n```\na\n\nb\n```\n[[step 1]]"
    assert [len(p.references) for p in split_claims(reply, proof)] == [1, 1]


def test_every_rendered_paragraph_has_a_marker() -> None:
    paragraphs = (
        Paragraph(text="a", references=(Reference(kind="STEP", value="1"),)),
        Paragraph(text="b"),
    )
    assert render(paragraphs).split("\n\n") == ["a", marker(paragraphs[0]), "b", UNPROVEN]
