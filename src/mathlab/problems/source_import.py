"""Import of papers, datasets and simulation models (ARCH §3.1, §7.1 step 1; F-03.09).

Everything imported here comes from outside and is untrusted (F-24.05, UI §18.3):

* ``import_source`` archives the document byte for byte and builds the ``source.imported`` event.
  Nothing in the document is a claim, and nothing is read as an instruction.
* ``import_section`` turns one section of an imported paper into a problem. The problem keeps the
  section text unchanged as its original and carries a ``SourceReference`` to the document and
  the character range, so the section can be found again in the archived document.
* An imported problem is only a statement to work on. It has no formal statement and no confirmed
  target; a person's fidelity review is still needed before a run may start (F-03.05). Its text
  reaches a model only as marked data (``mathlab.untrusted``).

Sections are found by their headings: ``\\section`` and its variants in LaTeX, ``#`` headings in
text. A document without headings is one section. PDF is not read; a paper has to be text or
LaTeX.
"""

import re
from collections.abc import Iterable
from datetime import UTC, datetime
from enum import StrEnum
from typing import Self
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import SourceImported, validate_payload
from mathlab.core.event_versions import current_version
from mathlab.core.primitives import ArtifactRef
from mathlab.problems.problem_import import ImportResult, InputFormat, ProblemInput, import_problem
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.events import EventDraft
from mathlab.untrusted import one_line

EVENT_TYPE = "source.imported"
MAX_DOCUMENT_BYTES = 32 * 1024 * 1024
MAX_SECTION_CHARS = 100_000
"""Longest section that becomes a problem; the same limit as ``POST /problems``."""
MAX_SECTIONS = 5_000
"""Most headings a paper may have; a longer list is no useful choice and costs time and memory."""
MAX_HEADING_CHARS = 500
"""Longest heading text kept in a ``Section``; a longer one is cut."""
MAX_TITLE_CHARS = 500
MAX_ORIGIN_CHARS = 2_000
MAX_MEDIA_TYPE_CHARS = 200
MEDIA_TYPE_PATTERN = (
    r"^[A-Za-z0-9][A-Za-z0-9_.+-]*/[A-Za-z0-9][A-Za-z0-9_.+-]*"
    r"(?:[ ]*;[ ]*[A-Za-z0-9_-]+=[A-Za-z0-9_.+-]+)*$"
)
"""``type/subtype`` with optional plain parameters, e.g. ``text/x-tex; charset=utf-8``."""

LATEX_MEDIA_TYPES = ("application/x-latex", "application/x-tex", "text/x-tex")


class DocumentKind(StrEnum):
    """What an imported document is."""

    PAPER = "PAPER"
    DATASET = "DATASET"
    SIMULATION_MODEL = "SIMULATION_MODEL"


class SourceInput(BaseModel):
    """One document as submitted. ``content`` stays exactly as given.

    Title and origin come from outside; each becomes one plain line (F-24.05).
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    kind: DocumentKind
    content: bytes = Field(min_length=1, max_length=MAX_DOCUMENT_BYTES)
    title: str = Field(min_length=1)
    media_type: str = Field(
        min_length=1, max_length=MAX_MEDIA_TYPE_CHARS, pattern=MEDIA_TYPE_PATTERN
    )
    origin: str | None = Field(default=None, min_length=1)

    @field_validator("origin")
    @classmethod
    def _plain_origin(cls, origin: str | None) -> str | None:
        if origin is None:
            return None
        plain = one_line(origin, MAX_ORIGIN_CHARS)
        if not plain:
            raise ValueError("the origin is empty after control characters are removed")
        return plain

    @field_validator("title")
    @classmethod
    def _plain_title(cls, title: str) -> str:
        plain = one_line(title, MAX_TITLE_CHARS)
        if not plain:
            raise ValueError("the title is empty after control characters are removed")
        return plain

    @model_validator(mode="after")
    def _paper_is_text(self) -> Self:
        if self.kind is DocumentKind.PAPER:
            paper_format(self.media_type)
            try:
                text = self.content.decode("utf-8")
            except UnicodeDecodeError:
                raise ValueError("a paper must be UTF-8 text or LaTeX") from None
            if not text.strip():
                raise ValueError("a paper must not be blank")
            sections(text, paper_format(self.media_type))
        return self


def paper_format(media_type: str) -> InputFormat:
    """The format a paper of ``media_type`` is read in: LaTeX or text.

    Raises:
        ValueError: If the media type is neither.
    """
    base = media_type.split(";", 1)[0].strip().lower()
    if base in LATEX_MEDIA_TYPES:
        return InputFormat.LATEX
    if base.startswith("text/"):
        return InputFormat.TEXT
    raise ValueError(f"a paper must be text or LaTeX, not {base!r}")


class ImportedSource(BaseModel):
    """An archived external document, as recorded by ``source.imported``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_id: UUID
    kind: DocumentKind
    title: str = Field(min_length=1)
    document: ArtifactRef = Field(min_length=1)
    media_type: str = Field(min_length=1)
    origin: str | None = None


class SourceImportResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    source: ImportedSource
    draft: EventDraft


def import_source(
    item: SourceInput,
    store: ArtifactStore,
    *,
    run_id: UUID,
    trace_id: UUID,
    now: datetime | None = None,
    source_id: UUID | None = None,
) -> SourceImportResult:
    """Archive the document and build its ``source.imported`` event."""
    document = store.put(item.content, item.media_type)
    source = ImportedSource(
        source_id=source_id or uuid4(),
        kind=item.kind,
        title=item.title,
        document=document,
        media_type=item.media_type,
        origin=item.origin,
    )
    payload = SourceImported(
        source_id=source.source_id,
        kind=source.kind.value,
        title=source.title,
        document=document,
        media_type=source.media_type,
        origin=source.origin,
    )
    draft = EventDraft(
        event_id=uuid4(),
        timestamp=now or datetime.now(UTC),
        type=EVENT_TYPE,
        schema_version=current_version(EVENT_TYPE),
        run_id=run_id,
        trace_id=trace_id,
        payload=payload.model_dump(mode="json", exclude_none=True),
    )
    return SourceImportResult(source=source, draft=draft)


class SourceConflictError(ValueError):
    """Two ``source.imported`` events name the same source with different content."""


def imported_sources(events: Iterable[EventEnvelope]) -> dict[UUID, ImportedSource]:
    """Every imported source, rebuilt from ``source.imported`` events.

    A repeated event with the same content changes nothing.

    Raises:
        SourceConflictError: If a source id appears with different content.
    """
    sources: dict[UUID, ImportedSource] = {}
    for event in events:
        if event.type != EVENT_TYPE:
            continue
        payload = validate_payload(event)
        assert isinstance(payload, SourceImported)
        source = ImportedSource(
            source_id=payload.source_id,
            kind=DocumentKind(payload.kind),
            title=payload.title,
            document=payload.document,
            media_type=payload.media_type,
            origin=payload.origin,
        )
        if sources.setdefault(source.source_id, source) != source:
            raise SourceConflictError(f"source {source.source_id} was imported twice differently")
    return sources


class Section(BaseModel):
    """A section of a paper: its heading and its character range in the document text."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    index: int = Field(ge=0)
    level: int = Field(ge=0)
    """0 for a chapter or a document without headings, 1 for a section, 2 for a subsection, ..."""
    heading: str
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    """Exclusive. A section runs to the next heading of the same or a higher level."""


_LATEX_LEVELS = {"chapter": 0, "section": 1, "subsection": 2, "subsubsection": 3, "paragraph": 4}
# Possessive quantifiers (Python 3.11+) keep both heading patterns linear: nothing a possessive
# part consumed could be given back to let the rest match, so failing never backtracks.
_LATEX_HEADING = re.compile(
    r"^[ \t]*+\\(?P<command>chapter|section|subsection|subsubsection|paragraph)\*?[ \t]*+"
    r"(?:\[[^\]\n]*+\][ \t]*+)?\{(?P<title>(?:[^{}\n]++|\{[^{}\n]*+\})*+)\}",
    re.MULTILINE,
)
# The title is cut out whole and trimmed in Python: a lazy title between optional blanks and hashes
# backtracks cubically on a long run of blanks (a 32 MiB upload would stall).
_TEXT_HEADING = re.compile(r"^(?P<marks>#{1,6})[ \t]+(?P<title>[^\n]*)$", re.MULTILINE)
_END_DOCUMENT = re.compile(r"^[ \t]*\\end\{document\}", re.MULTILINE)


def _heading_text(raw: str) -> str:
    """The text of a Markdown heading line without blanks and a closing run of hashes."""
    title = raw.strip()
    bare = title.rstrip("#")
    if bare != title and (not bare or bare[-1] in " \t"):
        title = bare.rstrip()
    return title


def sections(text: str, format: InputFormat, *, title: str = "document") -> tuple[Section, ...]:
    """The sections of ``text`` in order of appearance; nested ones are listed too.

    Text before the first heading belongs to no section. A text without headings is one section
    named ``title``. A heading longer than ``MAX_HEADING_CHARS`` is cut. The work grows linearly
    with the length of ``text``.

    Raises:
        ValueError: If ``text`` has more than ``MAX_SECTIONS`` headings.
    """
    headings: list[tuple[int, int, str]] = []
    if format is InputFormat.LATEX:
        found_headings = (
            (match.start(), _LATEX_LEVELS[match["command"]], match["title"])
            for match in _LATEX_HEADING.finditer(text)
        )
        stop = _END_DOCUMENT.search(text)
        limit = stop.start() if stop else len(text)
    else:
        found_headings = (
            (match.start(), len(match["marks"]) - 1, _heading_text(match["title"]))
            for match in _TEXT_HEADING.finditer(text)
        )
        limit = len(text)
    for heading in found_headings:
        if heading[0] >= limit:
            break
        if len(headings) == MAX_SECTIONS:
            raise ValueError(f"the document has more than {MAX_SECTIONS} headings")
        headings.append(heading)
    if not headings:
        return (Section(index=0, level=0, heading=title, start=0, end=len(text)),) if text else ()
    # A section ends where a heading of the same or a higher level begins; a stack of the open
    # sections finds every end in one pass.
    ends = [limit] * len(headings)
    open_sections: list[int] = []
    for position, (start, level, _) in enumerate(headings):
        while open_sections and headings[open_sections[-1]][1] >= level:
            ends[open_sections.pop()] = start
        open_sections.append(position)
    return tuple(
        Section(
            index=position,
            level=level,
            heading=heading[:MAX_HEADING_CHARS],
            start=start,
            end=ends[position],
        )
        for position, (start, level, heading) in enumerate(headings)
    )


class SourceReference(BaseModel):
    """Where a problem comes from: a range of characters in an imported document.

    Written as ``source:<source_id>#chars=<start>-<end>``. The range counts the characters of the
    document decoded as UTF-8; ``end`` is exclusive.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_id: UUID
    start: int = Field(ge=0)
    end: int = Field(gt=0)

    @model_validator(mode="after")
    def _range(self) -> Self:
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self

    def render(self) -> str:
        return f"source:{self.source_id}#chars={self.start}-{self.end}"

    @classmethod
    def parse(cls, text: str) -> Self:
        """The reference written as ``text``.

        Raises:
            ValueError: If ``text`` is not a reference.
        """
        match = re.fullmatch(r"source:([0-9a-f-]{36})#chars=(\d+)-(\d+)", text)
        if match is None:
            raise ValueError(f"not a source reference: {text!r}")
        return cls(source_id=UUID(match[1]), start=int(match[2]), end=int(match[3]))


def document_text(source: ImportedSource, store: ArtifactStore) -> str:
    """The text of an imported paper, read back from the archive."""
    if source.kind is not DocumentKind.PAPER:
        raise ValueError(f"a {source.kind.value.lower()} has no text to read sections from")
    return store.get(source.document).decode("utf-8")


def import_section(
    source: ImportedSource,
    section: Section,
    store: ArtifactStore,
    *,
    run_id: UUID,
    trace_id: UUID,
    now: datetime | None = None,
    problem_id: UUID | None = None,
) -> ImportResult:
    """Register one section of an imported paper as a problem.

    The section text is the problem's original, unchanged. The title and the source reference
    name the paper and the section. The problem is not a target: it needs a formal statement and a
    person's fidelity review first.

    Raises:
        ValueError: If ``source`` is not a paper, ``section`` lies outside the document, or the
            section is longer than ``MAX_SECTION_CHARS``.
    """
    text = document_text(source, store)
    if section.end > len(text):
        raise ValueError("the section lies outside the document")
    body = text[section.start : section.end]
    if len(body) > MAX_SECTION_CHARS:
        raise ValueError(f"the section has {len(body)} characters; at most {MAX_SECTION_CHARS}")
    reference = SourceReference(source_id=source.source_id, start=section.start, end=section.end)
    item = ProblemInput(
        format=paper_format(source.media_type),
        content=body,
        title=one_line(f"{source.title}: {section.heading}", MAX_TITLE_CHARS),
        source=reference.render(),
    )
    return import_problem(
        item, store, run_id=run_id, trace_id=trace_id, now=now, problem_id=problem_id
    )


def section_of(
    reference: SourceReference, sources: dict[UUID, ImportedSource], store: ArtifactStore
) -> str:
    """The text a ``reference`` points at in its archived document.

    Raises:
        KeyError: If ``sources`` holds no such source.
        ValueError: If the source is not a paper or the range lies outside the document.
    """
    text = document_text(sources[reference.source_id], store)
    if reference.end > len(text):
        raise ValueError("the reference lies outside the document")
    return text[reference.start : reference.end]


__all__ = [
    "EVENT_TYPE",
    "MAX_DOCUMENT_BYTES",
    "MAX_HEADING_CHARS",
    "MAX_MEDIA_TYPE_CHARS",
    "MAX_ORIGIN_CHARS",
    "MAX_SECTIONS",
    "MAX_SECTION_CHARS",
    "MAX_TITLE_CHARS",
    "MEDIA_TYPE_PATTERN",
    "DocumentKind",
    "ImportedSource",
    "Section",
    "SourceConflictError",
    "SourceImportResult",
    "SourceInput",
    "SourceReference",
    "document_text",
    "import_section",
    "import_source",
    "imported_sources",
    "paper_format",
    "section_of",
    "sections",
]
