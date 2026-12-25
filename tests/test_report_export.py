"""Exports of a report version as Markdown, LaTeX, PDF and Lean (F-13.05).

The container test runs only when ``MATHLAB_TEST_LEAN_IMAGE`` names the Lean image.
"""

import warnings
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from mathlab.api import API_PREFIX, create_app
from mathlab.api.read import ReadBackend
from mathlab.engines.lean_check import DEFAULT_LIMITS, run_check
from mathlab.proof_report import ProofReport
from mathlab.proofs.claims import Paragraph
from mathlab.report_export import (
    Block,
    ExportFormat,
    NoCheckedSourceError,
    _Document,
    _paragraph,
    document,
    export_report,
    pdf_lines,
    to_latex,
    to_markdown,
    to_pdf,
)
from mathlab.storage.snapshots import InMemorySnapshotStore
from test_proof_report import ORIGINAL, Scene
from test_proof_steps import IMAGE, needs_lean
from test_verification_archive import outcome

HOSTILE = "# not a heading <script> ``` $\\input{x}$ \\end{Verbatim} 100% a_b ∀ n : ℕ"  # noqa: RUF001


def test_document_holds_every_content_of_ui_13_4(tmp_path: Path) -> None:
    report = Scene(tmp_path).created()
    blocks = document(report)
    assert [b.text for b in blocks if b.kind == "section"] == [
        "Problem as submitted",
        "Formal target statement",
        "Definitions and proof methods",
        "Verification status and axiom report",
        "Explanations",
        "Diagrams and simulations",
        "Referenced sources",
        "Attempts and comparison of results",
    ]
    texts = "\n".join(b.text for b in blocks)
    for expected in (ORIGINAL, outcome().target.lean_code, "propext", "induction_agent",
                     "proof.direct", "Diagrams are missing",
                     "Derivation of proof 1", "Step 1 (source", "Status: VERIFIED"):  # fmt: skip
        assert expected in texts


def test_all_formats_name_the_same_report_version(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    report = scene.created()
    formats: tuple[ExportFormat, ...] = ("markdown", "latex", "lean")
    for fmt in formats:
        text = export_report(report, fmt, scene.store).decode("utf-8")
        text = text.replace("\\allowbreak{}", "")
        assert str(report.report_id) in text and "version 1" in text
    lines = "".join(line for line, _, _ in pdf_lines(document(report)))
    assert str(report.report_id) in lines
    pdf = export_report(report, "pdf", scene.store)
    assert pdf.startswith(b"%PDF") and pdf == export_report(report, "pdf", scene.store)


def test_untrusted_text_stays_literal() -> None:
    blocks = [Block("text", HOSTILE), Block("code", HOSTILE)]
    markdown = to_markdown(blocks)
    assert "\\# not a heading \\<script\\>" in markdown
    assert f"````\n{HOSTILE}\n````" in markdown
    latex = to_latex(blocks)
    assert "\\textbackslash{}input\\{x\\}\\$" in latex
    assert latex.count("\\end{Verbatim}") == 0
    assert "\\textbackslash{}" in latex
    assert to_pdf(blocks).startswith(b"%PDF")


def test_pdf_wraps_long_lines_and_breaks_pages() -> None:
    blocks = [Block("code", "x" * 200)] + [Block("item", f"entry {n}") for n in range(100)]
    lines = [line for line, _, _ in pdf_lines(blocks)]
    assert max(len(line) for line in lines) <= 90
    assert "".join(lines[:3]) == "x" * 200
    assert to_pdf(blocks).count(b"/Type /Page ") == 2


def test_lean_export_needs_a_confirmed_source(tmp_path: Path) -> None:
    scene = Scene(tmp_path, statement_hash="0" * 64)
    report = scene.created()
    with pytest.raises(NoCheckedSourceError):
        export_report(report, "lean", scene.store)
    assert export_report(report, "markdown", scene.store)


def test_api_exports_a_stored_version(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    report: ProofReport = scene.created()
    reads = ReadBackend(scene.events, InMemorySnapshotStore(), scene.store)
    client = TestClient(create_app(reads))
    base = f"{API_PREFIX}/runs/{scene.run_id}/reports/1/export"
    suffixes: tuple[tuple[ExportFormat, str], ...] = (
        ("markdown", "md"),
        ("latex", "tex"),
        ("pdf", "pdf"),
        ("lean", "lean"),
    )
    for fmt, suffix in suffixes:
        answer = client.get(base, params={"format": fmt})
        assert answer.status_code == 200
        assert answer.content == export_report(report, fmt, scene.store)
        name = f'filename="report-{scene.run_id}-v1.{suffix}"'
        assert name in answer.headers["content-disposition"]
    assert client.get(base, params={"format": "docx"}).status_code in (400, 422)
    assert client.get(base).status_code in (400, 422)
    missing = f"{API_PREFIX}/runs/{uuid4()}/reports/1/export"
    assert client.get(missing, params={"format": "pdf"}).status_code == 404


def test_characters_without_a_glyph_stay_visible() -> None:
    blocks = [Block("title", "t"), Block("code", "⦃x⦄ 𝓝 ⨆ 漢 ∀ ℕ")]  # noqa: RUF001
    latex = to_latex(blocks)
    assert "<U+1D4DD>" in latex and "<U+6F22>" in latex and "∀ ℕ" in latex  # noqa: RUF001
    assert "Characters without a glyph" in latex
    assert "Characters without a glyph" not in to_latex([Block("code", "∀ ℕ")])  # noqa: RUF001
    assert "𝓝" in to_markdown(blocks)  # noqa: RUF001
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert to_pdf(blocks).startswith(b"%PDF")


def test_explanation_keeps_code_and_lists() -> None:
    doc = _Document()
    text = "We compute:\n```lean\nintro n -- base\n\nsimp\n```\n- first\n- second"
    _paragraph(doc, Paragraph(text=text))
    assert [(b.kind, b.text) for b in doc.blocks] == [
        ("text", "We compute:"),
        ("code", "```lean\nintro n -- base\n\nsimp\n```"),
        ("item", "first"),
        ("item", "second"),
        ("text", "[Nicht bewiesen]"),
    ]


def test_api_previews_every_content_of_ui_13_4(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    report = scene.created()
    client = TestClient(create_app(ReadBackend(scene.events, InMemorySnapshotStore(), scene.store)))
    answer = client.get(f"{API_PREFIX}/runs/{scene.run_id}/reports/1/preview")
    assert answer.status_code == 200
    blocks = answer.json()["blocks"]
    assert blocks == [{"kind": b.kind, "text": b.text} for b in document(report)]
    assert len([b for b in blocks if b["kind"] == "section"]) == 8
    missing = f"{API_PREFIX}/runs/{scene.run_id}/reports/2/preview"
    assert client.get(missing).status_code == 404


@needs_lean
def test_lean_export_compiles_with_the_pinned_toolchain(tmp_path: Path) -> None:
    assert IMAGE is not None
    scene = Scene(tmp_path)
    source = export_report(scene.created(), "lean", scene.store).decode("utf-8")
    result = run_check(IMAGE, source, DEFAULT_LIMITS)
    assert result.exit_code == 0 and not result.timed_out, result.stdout + result.stderr
