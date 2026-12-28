"""Exports of one report version as Markdown, LaTeX, PDF and Lean (UI §13.4; F-13.05).

``document`` turns a stored ``ProofReport`` into a flat list of blocks, and Markdown, LaTeX and PDF
render that list, so the three say the same about the same version. The Lean export is not
rendered: it is the archived source the checker compiled for a proof of the report, with a comment
naming the version in front.

PDF and LaTeX use the DejaVu fonts. A character a font has no glyph for would be dropped without a
word, so it is written as ``<U+XXXX>`` and the document says so.

Problem texts, proofs and model output are untrusted. Each renderer shows them literally: Markdown
in fences or escaped, LaTeX escaped or in ``verbatim``, PDF as plain text.

The LaTeX source needs LuaLaTeX or XeLaTeX, because proofs contain Unicode symbols.
"""

import io
import re
import textwrap
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from mathlab.core.lean_context import with_proof
from mathlab.core.status import VerificationStatus
from mathlab.engines.verification_archive import VerificationManifest
from mathlab.proof_report import ProofReport, ProofSection
from mathlab.proofs.claims import Paragraph, marker
from mathlab.proofs.proof_steps import ProofSteps
from mathlab.static_figure import MATPLOTLIB_LOCK
from mathlab.storage.artifacts import ArtifactStore

if TYPE_CHECKING:
    from matplotlib.backends.backend_pdf import PdfPages
    from matplotlib.figure import Figure

type ExportFormat = Literal["markdown", "latex", "pdf", "lean"]

MEDIA_TYPES: dict[ExportFormat, tuple[str, str]] = {
    "markdown": ("text/markdown; charset=utf-8", "md"),
    "latex": ("application/x-tex; charset=utf-8", "tex"),
    "pdf": ("application/pdf", "pdf"),
    "lean": ("text/x-lean; charset=utf-8", "lean"),
}
"""Media type and file suffix of each format."""


class NoCheckedSourceError(Exception):
    """The report has no proof with a confirmed source, so there is nothing to export as Lean."""


@dataclass(frozen=True)
class Block:
    """One part of the exported document."""

    kind: Literal["title", "section", "subsection", "text", "item", "code"]
    text: str


_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _clean(text: str) -> str:
    return _CONTROL.sub("", text.replace("\r\n", "\n").replace("\t", "    "))


def _line(text: str) -> str:
    """``text`` on one line, for headings, paragraphs and list items."""
    return " ".join(_clean(text).split())


class _Document:
    def __init__(self) -> None:
        self.blocks: list[Block] = []

    def add(
        self, kind: Literal["title", "section", "subsection", "text", "item"], text: str
    ) -> None:
        self.blocks.append(Block(kind, _line(text)))

    def code(self, text: str) -> None:
        self.blocks.append(Block("code", _clean(text).rstrip("\n")))

    def items(self, entries: Iterable[str], empty: str = "None recorded.") -> None:
        found = False
        for entry in entries:
            self.add("item", entry)
            found = True
        if not found:
            self.add("text", empty)


def _verification(doc: _Document, proof: ProofSection) -> None:
    check = proof.verification
    confirms = {True: "yes", False: "no", None: "unknown"}[check.archive_confirms]
    doc.add("item", f"Status: {check.status.value}")
    if check.status is VerificationStatus.REJECTED:
        doc.add("item", "Withdrawn: a later recheck rejected this result.")
    doc.add("item", f"Verification result: {proof.verification_result_id}")
    doc.add("item", f"Archived check confirms the proof: {confirms}")
    if check.checker is not None:
        doc.add("item", f"Checker: {check.checker} {check.checker_version}")
        doc.add("item", f"Toolchain: {check.toolchain}")
    if check.axioms is None:
        doc.add("item", "Axiom report: not available")
    else:
        doc.add("item", f"Axioms: {', '.join(check.axioms.axioms) or 'none'}")
        for name, found in (
            ("Rejected axioms", check.axioms.rejected),
            ("Unfinished parts (sorry)", check.axioms.sorry),
            ("Extra trust", check.axioms.extra_trust),
        ):
            if found:
                doc.add("item", f"{name}: {', '.join(found)}")
    for name, report in (
        ("Independent recheck", check.recheck),
        ("External kernel check", check.independent_check),
    ):
        result = "not run" if report is None else "passed" if report.passed else "failed"
        doc.add("item", f"{name}: {result}")


_FENCE = re.compile(r"\s*(`{3,}|~{3,})")
_LIST_ENTRY = re.compile(r"\s*(?:[-*+]|\d+[.)])\s+")


def _paragraph(doc: _Document, paragraph: Paragraph) -> None:
    """One paragraph of an explanation with its marker; code and lists keep their lines."""
    prose: list[str] = []
    verbatim: list[str] = []
    closing = ""

    def flush() -> None:
        if prose:
            doc.add("text", " ".join(prose))
            prose.clear()

    for line in _clean(paragraph.text).split("\n"):
        fence = _FENCE.match(line)
        if closing:
            verbatim.append(line)
            if closing in line:
                doc.code("\n".join(verbatim))
                verbatim.clear()
                closing = ""
        elif fence or line.count("$$") % 2:
            flush()
            verbatim.append(line)
            closing = fence[1] if fence else "$$"
        elif entry := _LIST_ENTRY.match(line):
            flush()
            doc.add("item", line[entry.end() :])
        elif line.strip():
            prose.append(line)
        else:
            flush()
    flush()
    if verbatim:
        doc.code("\n".join(verbatim))
    doc.add("text", marker(paragraph).strip("*"))


def _derivation(doc: _Document, derivation: ProofSteps) -> None:
    """The accepted steps, numbered as the explanations refer to them."""
    for step in derivation.steps:
        number = step.index + 1
        doc.add("text", f"Step {number} (source line {step.line})")
        doc.code(step.text)
        for label, goals in (("Goal before", step.goals_before), ("Goal after", step.goals_after)):
            for goal in goals:
                hypotheses = [f"{h.name} : {h.type}" for h in goal.hypotheses]
                doc.add("item", f"{label}:")
                doc.code("\n".join([*hypotheses, f"⊢ {goal.target}"]))
        if step.depends_on:
            doc.add("item", f"Builds on step {', '.join(str(i + 1) for i in step.depends_on)}")
        for premise in step.premises:
            doc.add("item", f"Uses {premise.name} : {premise.type}")


def document(report: ProofReport) -> list[Block]:
    """The contents of ``report`` in the order of UI §13.4."""
    content, doc = report.content, _Document()
    problem, target = content.problem, content.target
    doc.add("title", f"Proof report: {problem.title or report.run_id}")
    doc.add("item", f"Run: {report.run_id}")
    doc.add("item", f"Report: version {report.version}, {report.report_id}")
    doc.add("item", f"Created: {report.created_at.isoformat()}")
    doc.add("item", f"Mode: {problem.mode or 'unknown'}")
    doc.add("item", f"Final status: {content.final_status or 'not ended'}")
    if any(p.verification.status is VerificationStatus.REJECTED for p in content.proofs):
        doc.add("item", "Warning: a proof of this report was withdrawn.")

    doc.add("section", "Problem as submitted")
    original = problem.original_text or problem.informal_statement
    if original is None:
        doc.add("text", "Not available.")
    else:
        doc.code(original)

    doc.add("section", "Formal target statement")
    if target is None:
        doc.add("text", "Not recorded for this run.")
    else:
        doc.add("text", f"Statement hash: {target.statement_hash}")
        doc.code(target.lean_code)
        doc.items(
            (f"Fidelity review: {r.model_dump_json()}" for r in target.fidelity_reviews),
            "No fidelity review recorded.",
        )

    doc.add("section", "Definitions and proof methods")
    definitions = {c.name: c for p in content.proofs if p.derivation for c in p.derivation.concepts}
    doc.add("subsection", "Definitions")
    doc.items(f"{c.name} : {c.type}" for c in definitions.values())
    doc.add("subsection", "Methods")
    doc.items(
        entry
        for m in content.methods
        for entry in (
            f"{m.method}: {m.reason or 'no reason recorded'}",
            *(f"Rejected alternative {a.method}: {a.reason}" for a in m.alternatives),
        )
    )
    for number, proof in enumerate(content.proofs, start=1):
        doc.add("subsection", f"Derivation of proof {number}")
        if proof.derivation is None:
            doc.add("text", "Not available in this version.")
        else:
            _derivation(doc, proof.derivation)

    doc.add("section", "Verification status and axiom report")
    for number, proof in enumerate(content.proofs, start=1):
        doc.add("subsection", f"Proof {number}")
        _verification(doc, proof)
        if proof.proof_code is not None:
            doc.code(proof.proof_code)
    for lemma in content.lemmas:
        doc.add("subsection", f"Lemma {lemma.name}: {lemma.status.value}")
        if lemma.statement is not None:
            doc.code(with_proof(lemma.statement, str(lemma.proof_code)))

    doc.add("section", "Explanations")
    doc.add("text", "The wording of an explanation was not checked and proves nothing.")
    for number, proof in enumerate(content.proofs, start=1):
        for explanation in proof.explanations:
            doc.add("subsection", f"Proof {number}, depth {explanation.depth}")
            for paragraph in explanation.paragraphs:
                _paragraph(doc, paragraph)
    if "EXPLANATIONS" in content.pending:
        doc.add("text", "Explanations are missing in this version.")

    doc.add("section", "Diagrams and simulations")
    if "DIAGRAMS" in content.pending:
        doc.add("text", "Diagrams are missing in this version.")
    doc.add("subsection", "Simulations (experimental evidence, no proof)")
    doc.items(s.model_dump_json() for s in content.simulations)
    doc.add("subsection", "Symbolic results (symbolically derived, no proof)")
    doc.items(s.model_dump_json() for s in content.symbolic_results)

    doc.add("section", "Referenced sources")
    doc.items(
        [
            *(f"{s.kind.value}: {s.identifier}" for s in content.sources),
            *(f"{r.library} {r.library_version}: {r.name}" for r in content.library_references),
        ]
    )

    doc.add("section", "Attempts and comparison of results")
    doc.add("text", content.comparison_note)
    for attempt in content.attempts:
        compared = attempt.comparison
        doc.add("subsection", f"Attempt {compared.attempt_id}")
        doc.add("item", f"Agent: {attempt.agent_id} {attempt.agent_version or ''}")
        doc.add("item", f"Model: {attempt.model_name or 'none'} {attempt.model_version or ''}")
        doc.add("item", f"Result: {compared.model_dump_json(exclude={'attempt_id'})}")
        if attempt.failure_code or attempt.stop_reason:
            doc.add("item", f"Ended: {attempt.failure_code or attempt.stop_reason}")

    if content.notes:
        doc.add("section", "Notes on this version")
        doc.items(content.notes)
    return doc.blocks


# --- Markdown ---------------------------------------------------------------------------------

_MARKDOWN_SPECIAL = re.compile(r"([\\`*_\[\]<>#|~$])")
_MARKDOWN_START = re.compile(r"^([-+=]|\d+(?=[.)]))")


def _markdown_text(text: str) -> str:
    escaped = _MARKDOWN_SPECIAL.sub(r"\\\1", text).replace("&", "&amp;")
    return _MARKDOWN_START.sub(lambda m: f"{m[1]}\\" if m[1].isdigit() else f"\\{m[1]}", escaped)


def _fence(code: str) -> str:
    longest = max((len(run) for run in re.findall(r"`+", code)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}\n{code}\n{fence}"


def to_markdown(blocks: Iterable[Block]) -> str:
    """``blocks`` as CommonMark."""
    parts: list[str] = []
    previous = None
    prefixes = {"title": "# ", "section": "## ", "subsection": "### ", "item": "- ", "text": ""}
    for block in blocks:
        text = (
            _fence(block.text)
            if block.kind == "code"
            else prefixes[block.kind] + _markdown_text(block.text)
        )
        if parts:
            parts.append("\n" if previous == block.kind == "item" else "\n\n")
        parts.append(text)
        previous = block.kind
    return "".join(parts) + "\n"


# --- Fonts ------------------------------------------------------------------------------------


def _glyphs(family: str, *, bold: bool) -> frozenset[int]:
    """The code points the DejaVu font of ``family`` can draw."""
    from matplotlib.font_manager import FontProperties, findfont, get_font

    font = FontProperties(family=family, weight="bold" if bold else "normal")
    return frozenset(get_font(findfont(font)).get_charmap())


def _printable(blocks: Iterable[Block], family: str, code_family: str) -> list[Block]:
    """``blocks`` with every character the font lacks written as ``<U+XXXX>``."""
    found: dict[tuple[str, bool], frozenset[int]] = {}
    result, changed = [], False
    for block in blocks:
        key = (code_family if block.kind == "code" else family, block.kind in _HEADINGS)
        if key not in found:
            found[key] = _glyphs(key[0], bold=key[1])
        text = "".join(
            c if c == "\n" or ord(c) in found[key] else f"<U+{ord(c):04X}>" for c in block.text
        )
        changed = changed or text != block.text
        result.append(Block(block.kind, text))
    if changed:
        note = "Characters without a glyph are written as <U+XXXX>. The Markdown export keeps them."
        result.insert(1, Block("text", note))
    return result


# --- LaTeX ------------------------------------------------------------------------------------

_LATEX = str.maketrans(
    {
        "\\": r"\textbackslash{}",
        "{": r"\{",
        "}": r"\}",
        "$": r"\$",
        "&": r"\&",
        "#": r"\#",
        "%": r"\%",
        "_": r"\_",
        "^": r"\textasciicircum{}",
        "~": r"\textasciitilde{}",
        "[": "{[}",
        "]": "{]}",
    }
)

_PREAMBLE = r"""% Compile with lualatex or xelatex.
\documentclass[11pt,a4paper]{article}
\usepackage{fontspec}
% No TeX ligatures: "--" and quotes stay as written.
\defaultfontfeatures[\rmfamily,\sffamily]{}
\setmainfont{DejaVuSans.ttf}[BoldFont=DejaVuSans-Bold.ttf]
\setmonofont{DejaVuSansMono.ttf}[Scale=0.9]
\usepackage[margin=2.5cm]{geometry}
\usepackage{fvextra}
\setlength{\parindent}{0pt}
\setlength{\parskip}{0.6em}
\sloppy
\begin{document}
"""


_LONG_WORD = re.compile(r"\S{31,}")


def _latex_text(text: str) -> str:
    """``text`` escaped; hashes and other long words may break anywhere."""

    def escape(word: str) -> str:
        return word.translate(_LATEX)

    parts, end = [], 0
    for match in _LONG_WORD.finditer(text):
        parts.append(escape(text[end : match.start()]))
        parts.append(r"\allowbreak{}".join(escape(character) for character in match[0]))
        end = match.end()
    parts.append(escape(text[end:]))
    return "".join(parts)


def _latex_line(line: str) -> str:
    """One line of code outside ``Verbatim``, with its spaces."""
    characters = ("~" if c == " " else c.translate(_LATEX) for c in line)
    body = r"\allowbreak{}".join(characters)
    return rf"\noindent\texttt{{\mbox{{}}{body}}}\par"


def to_latex(blocks: Iterable[Block]) -> str:
    """``blocks`` as a LaTeX document."""
    lines = [_PREAMBLE]
    commands = {"title": "section*", "section": "subsection*", "subsection": "subsubsection*"}
    listing = False
    for block in _printable(blocks, "DejaVu Sans", "DejaVu Sans Mono"):
        if listing and block.kind != "item":
            lines.append(r"\end{itemize}")
            listing = False
        if block.kind == "code":
            code = block.text
            # Nothing but this exact string ends the environment; such code is set line by line.
            if r"\end{Verbatim}" in code:
                lines += [_latex_line(line) for line in code.split("\n")]
                continue
            lines.append(
                "\\begin{Verbatim}[breaklines,breakanywhere,fontsize=\\small]\n"
                f"{code}\n\\end{{Verbatim}}"
            )
            continue
        text = _latex_text(block.text)
        if block.kind == "item":
            if not listing:
                lines.append(r"\begin{itemize}")
                listing = True
            lines.append(rf"\item {text}")
        elif block.kind == "text":
            lines.append(f"{text}\n")
        else:
            lines.append(rf"\{commands[block.kind]}{{{text}}}")
    if listing:
        lines.append(r"\end{itemize}")
    lines.append(r"\end{document}")
    return "\n".join(lines) + "\n"


# --- PDF --------------------------------------------------------------------------------------

_PAGE = (8.27, 11.69)
"""A4 in inches."""
_MARGIN = 50.0
_WIDTH = 90
"""Characters of the monospaced font per line at the body size."""
_SIZES = {"title": 14.0, "section": 12.0, "subsection": 10.0, "text": 9.0, "item": 9.0, "code": 9.0}
_HEADINGS = ("title", "section", "subsection")


def pdf_lines(blocks: Iterable[Block]) -> Iterator[tuple[str, float, bool]]:
    """The wrapped lines of ``blocks`` with font size and whether they are bold."""
    previous = None
    for block in blocks:
        size = _SIZES[block.kind]
        width = int(_WIDTH * _SIZES["text"] / size)
        if previous is not None and not previous == block.kind == "item":
            yield "", _SIZES["text"], False
        first, rest = ("- ", "  ") if block.kind == "item" else ("", "")
        for source in block.text.split("\n"):
            wrapped = textwrap.wrap(
                source,
                width=width,
                initial_indent=first,
                subsequent_indent=rest,
                replace_whitespace=False,
                drop_whitespace=block.kind != "code",
            )
            for line in wrapped or [""]:
                yield line, size, block.kind in _HEADINGS
            first = rest
        previous = block.kind


def to_pdf(blocks: Iterable[Block]) -> bytes:
    """``blocks`` as an A4 PDF; equal blocks give equal bytes."""
    # Imported here: matplotlib takes long to load and only drawing needs it.
    from matplotlib.backends.backend_pdf import PdfPages
    from matplotlib.figure import Figure

    with MATPLOTLIB_LOCK:
        return _draw(blocks, PdfPages, Figure)


def _draw(
    blocks: Iterable[Block], pdf_pages: type["PdfPages"], new_figure: type["Figure"]
) -> bytes:
    output = io.BytesIO()
    height = _PAGE[1] * 72
    with pdf_pages(output, metadata={"CreationDate": None}) as pages:
        figure: Figure | None = None
        y = 0.0
        mono = "DejaVu Sans Mono"
        for line, size, bold in pdf_lines(_printable(blocks, mono, mono)):
            step = size * 1.35
            if figure is None or y - step < _MARGIN:
                if figure is not None:
                    pages.savefig(figure)
                figure = new_figure(figsize=_PAGE)
                y = height - _MARGIN
            y -= step
            if line:
                figure.text(
                    _MARGIN / (_PAGE[0] * 72),
                    y / height,
                    line,
                    family=mono,
                    size=size,
                    weight="bold" if bold else "normal",
                    parse_math=False,
                )
        if figure is not None:
            pages.savefig(figure)
    return output.getvalue()


# --- Lean -------------------------------------------------------------------------------------


def to_lean(report: ProofReport, artifacts: ArtifactStore) -> str:
    """The checked source of the first proof of ``report`` that its archive confirms.

    Every proof of a run declares the same theorem, so one file holds one of them.

    Raises:
        NoCheckedSourceError: If the report has no such proof.
        ArtifactError: From the store.
    """
    for proof in report.content.proofs:
        archive = proof.verification.archive
        if proof.verification.archive_confirms and archive is not None:
            manifest = VerificationManifest.model_validate_json(artifacts.get(archive))
            source = artifacts.get(manifest.source).decode("utf-8")
            # Only IDs go into the comment: free text could close it.
            return (
                f"/- MathLab proof report {report.report_id}, version {report.version}, "
                f"run {report.run_id}.\nVerification result {proof.verification_result_id}, "
                f"toolchain {manifest.toolchain}. -/\n{source}"
            )
    raise NoCheckedSourceError("the report has no proof with a confirmed source")


def export_report(report: ProofReport, fmt: ExportFormat, artifacts: ArtifactStore) -> bytes:
    """``report`` in the given format.

    Raises:
        NoCheckedSourceError, ArtifactError: Only for ``lean``.
    """
    if fmt == "lean":
        return to_lean(report, artifacts).encode("utf-8")
    blocks = document(report)
    if fmt == "pdf":
        return to_pdf(blocks)
    text = to_markdown(blocks) if fmt == "markdown" else to_latex(blocks)
    return text.encode("utf-8")
