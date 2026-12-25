"""Evidence for every paragraph of an explanation (ARCH §14.3 step 6; F-13.03, ADR-0017).

The model ends each paragraph with a tag naming what the paragraph is about, for example
``[[step 1, 2]]``, ``[[lemma Nat.add_zero]]``, ``[[statement]]`` or ``[[none]]``.
``split_claims`` keeps a reference only if the archived proof has what it names. A paragraph
without a tag, with an unknown reference or with anything else in its tags is unproven.

A reference says which checked artifact a paragraph is about, not that the artifact covers the
wording: Lean checked the steps and lemmas, nobody checked the sentences. ``render`` says so
under every paragraph.
"""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from mathlab.proofs.proof_steps import ProofSteps

# Only the known kinds are tags, so that ``R[[X]]`` in a formula stays in the text.
_TAG = re.compile(r"\[\[\s*((?:statement|steps?|lemma|none)\b(?:[^\[\]]|\[[^\[\]]*\])*)\]\]")
_STEPS = re.compile(r"steps? +(\d{1,4}(?: *, *\d{1,4})*)")
_LEMMA = re.compile(r"lemma +(\S+)")
_FENCE = re.compile(r"\s*(`{3,}|~{3,})([^`]*)$")
_CODE_SPAN = re.compile(r"(?<!`)`[^`]+`(?!`)")
# A line starting with such a tag or comment can hide everything after it, markers included.
_HTML_START = re.compile(r"^([ \t>*+\-\d.)]*)<(?=[!?/A-Za-z])", re.MULTILINE)
# The model must not write text that looks like the marker of the code.
_FORGED = re.compile(r"\[(?=\s*(?:Bezug|Nicht bewiesen))", re.IGNORECASE)


class Reference(BaseModel):
    """One part of the checked proof that a paragraph names."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["STATEMENT", "STEP", "LEMMA"]
    value: str | None = None
    """The number of the step as shown (from 1) or the Lean name of the lemma."""


class Paragraph(BaseModel):
    """One paragraph of an explanation; without ``references`` it is not proven."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str = Field(min_length=1)
    references: tuple[Reference, ...] = ()


def _paragraphs(reply: str) -> list[tuple[str, bool]]:
    """Blocks between blank lines; display math and code fences are not split.

    The flag is ``False`` for a block whose math or fence never closes: it may hold several
    paragraphs, so no tag can be trusted for it.
    """
    blocks: list[tuple[str, bool]] = []
    lines: list[str] = []
    math = False
    fence = ""  # the opening run of the code fence we are in
    for line in [*reply.splitlines(), ""]:
        if not line.strip() and not math and not fence:
            if lines:
                blocks.append(("\n".join(lines).strip(), True))
                lines = []
            continue
        lines.append(line)
        found = _FENCE.match(line)
        if fence:
            if found and found[1].startswith(fence) and not found[2].strip():
                fence = ""
        elif found and not math:
            fence = found[1]
        elif _CODE_SPAN.sub("", line).count("$$") % 2:
            math = not math
    if rest := "\n".join(lines).strip():
        blocks.append((rest, False))
    return blocks


def _references(tag: str, proof: ProofSteps) -> tuple[Reference, ...]:
    """The references of one tag; empty if any part of it names nothing in ``proof``."""
    found: list[Reference] = []
    lemmas = {premise.name for premise in proof.premises}
    for part in (p.strip() for p in tag.split(";")):
        if part == "statement":
            found.append(Reference(kind="STATEMENT"))
        elif (steps := _STEPS.fullmatch(part)) is not None:
            numbers = [int(n) for n in steps[1].split(",")]
            if not all(1 <= n <= len(proof.steps) for n in numbers):
                return ()
            found += [Reference(kind="STEP", value=str(n)) for n in numbers]
        elif (lemma := _LEMMA.fullmatch(part)) is not None and lemma[1].strip("`") in lemmas:
            found.append(Reference(kind="LEMMA", value=lemma[1].strip("`")))
        else:
            return ()
    return tuple(found)


def _inert(text: str, *, closed: bool) -> str:
    """``text`` without anything that would hide or imitate a marker when rendered."""
    text = _FORGED.sub("(", _HTML_START.sub(r"\1\\<", text))
    if not closed:
        for opener in ("$$", "```", "~~~"):
            text = text.replace(opener, "".join("\\" + char for char in opener))
    return text


def split_claims(reply: str, proof: ProofSteps) -> tuple[Paragraph, ...]:
    """The paragraphs of a model reply with the references that hold for ``proof``."""
    paragraphs = []
    for block, closed in _paragraphs(reply):
        tags = list(_TAG.finditer(block))
        text = _TAG.sub("", block).strip()
        if not text:
            continue
        # Only one tag at the very end speaks for the whole paragraph.
        trusted = closed and len(tags) == 1 and not block[tags[0].end() :].strip(" .")
        references = _references(tags[0][1], proof) if trusted else ()
        paragraphs.append(Paragraph(text=_inert(text, closed=closed), references=references))
    return tuple(paragraphs)


def marker(paragraph: Paragraph) -> str:
    """What a reader sees under ``paragraph``."""
    if not paragraph.references:
        return "*[Nicht bewiesen]*"
    steps = [r.value for r in paragraph.references if r.kind == "STEP" and r.value]
    names = ["Aussage"] if any(r.kind == "STATEMENT" for r in paragraph.references) else []
    if steps:
        names.append(f"Schritt {', '.join(steps)}")
    names += [f"Lemma `{r.value}`" for r in paragraph.references if r.kind == "LEMMA"]
    return f"*[Bezug: {', '.join(names)} · Wortlaut ungeprüft]*"


def render(paragraphs: tuple[Paragraph, ...]) -> str:
    """Every paragraph followed by its marker."""
    return "\n\n".join(f"{p.text}\n\n{marker(p)}" for p in paragraphs)


__all__ = ["Paragraph", "Reference", "marker", "render", "split_claims"]
