"""Archiving papers, datasets and models (F-03.09, F-14.28)."""

import asyncio
import base64
from collections.abc import Callable
from datetime import datetime
from uuid import UUID, uuid4

from pydantic import (
    ValidationError,
)

from mathlab.api.errors import ApiError, ErrorType
from mathlab.api.run_models import (
    ImportedDocument,
    ImportedSection,
    ImportSectionRequest,
    ImportSourceRequest,
    SectionInfo,
    SourceDetail,
)
from mathlab.api.services.register import ProblemRegister
from mathlab.bus import ResearchEventBus
from mathlab.problems.problem_import import (
    PROBLEM_STREAM_ID,
    ImportResult,
)
from mathlab.problems.source_import import (
    DocumentKind,
    ImportedSource,
    Section,
    SourceConflictError,
    SourceInput,
    document_text,
    import_section,
    import_source,
    imported_sources,
    paper_format,
    sections,
)
from mathlab.storage.artifacts import ArtifactStore
from mathlab.untrusted import one_line

_MAX_HEADING_SHOWN = 200


class SourceImportService:
    """Source import, its details and problems made of sections."""

    def __init__(
        self,
        bus: ResearchEventBus,
        artifacts: ArtifactStore,
        clock: Callable[[], datetime],
        register: ProblemRegister,
    ) -> None:
        self._bus = bus
        self._artifacts = artifacts
        self._clock = clock
        self._register = register

    def import_source(self, request: ImportSourceRequest, agent_id: str) -> ImportedDocument:
        """Archive the document and append ``source.imported`` written by ``agent_id``.

        Raises:
            ApiError: ``VALIDATION_ERROR`` if the content cannot be decoded, is over the size
                limit, or a paper is not text or LaTeX.
        """
        try:
            if request.content_encoding == "base64":
                content = base64.b64decode(request.content, validate=True)
            else:
                content = request.content.encode("utf-8")
        except ValueError:
            raise ApiError(
                ErrorType.VALIDATION_ERROR, f"the content is not valid {request.content_encoding}"
            ) from None
        try:
            item = SourceInput(
                kind=request.kind,
                content=content,
                title=request.title,
                media_type=request.media_type,
                origin=request.origin,
            )
        except ValidationError as error:
            # Without the input: the document must not come back in an error message.
            problems = "; ".join(
                f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}"
                for e in error.errors(include_input=False, include_url=False, include_context=False)
            )
            raise ApiError(ErrorType.VALIDATION_ERROR, problems) from None
        imported = import_source(
            item,
            self._artifacts,
            run_id=PROBLEM_STREAM_ID,
            trace_id=uuid4(),
            now=self._clock(),
        )
        draft = imported.draft.model_copy(update={"agent_id": agent_id})
        self._bus.append(draft)
        return ImportedDocument(
            source_id=imported.source.source_id,
            stream_id=PROBLEM_STREAM_ID,
            event_id=draft.event_id,
            document=imported.source.document,
        )

    def _source(self, source_id: UUID) -> ImportedSource:
        try:
            sources = imported_sources(self._register.events())
        except SourceConflictError as error:
            raise ApiError(ErrorType.CONFLICT, str(error)) from None
        if source_id not in sources:
            raise ApiError(ErrorType.NOT_FOUND, f"unknown source {source_id}")
        return sources[source_id]

    def _sections(self, source: ImportedSource) -> tuple[Section, ...]:
        """The sections of a paper, read from the archive; runs in a worker thread."""
        try:
            text = document_text(source, self._artifacts)
            return sections(text, paper_format(source.media_type), title=source.title)
        except ValueError as error:
            raise ApiError(ErrorType.VALIDATION_ERROR, str(error)) from None

    async def source_detail(self, source_id: UUID) -> SourceDetail:
        """Kind, title, origin and, for a paper, the sections of an imported source."""
        source = self._source(source_id)
        found = (
            await asyncio.to_thread(self._sections, source)
            if source.kind is DocumentKind.PAPER
            else None
        )
        return SourceDetail(
            source_id=source.source_id,
            kind=source.kind,
            title=source.title,
            media_type=source.media_type,
            origin=source.origin,
            document=source.document,
            sections=None
            if found is None
            else [
                SectionInfo(
                    index=s.index,
                    level=s.level,
                    heading=one_line(s.heading, _MAX_HEADING_SHOWN),
                    start=s.start,
                    end=s.end,
                )
                for s in found
            ],
        )

    def _section_problem(self, source: ImportedSource, index: int, now: datetime) -> ImportResult:
        """Build the problem of section ``index``; runs in a worker thread."""
        found = self._sections(source)
        if index >= len(found):
            raise ApiError(
                ErrorType.VALIDATION_ERROR,
                f"the paper has {len(found)} sections; there is no section {index}",
            )
        try:
            return import_section(
                source,
                found[index],
                self._artifacts,
                run_id=PROBLEM_STREAM_ID,
                trace_id=uuid4(),
                now=now,
            )
        except ValueError as error:
            raise ApiError(ErrorType.VALIDATION_ERROR, str(error)) from None

    async def import_section(
        self, source_id: UUID, request: ImportSectionRequest, agent_id: str
    ) -> ImportedSection:
        """Make one section of an imported paper a problem, written by ``agent_id``.

        Like ``import_problem`` it confirms no target; the fidelity check stays with a person.

        Raises:
            ApiError: ``NOT_FOUND`` for an unknown source; ``VALIDATION_ERROR`` if the source is
                no paper, the section does not exist or it is longer than a problem may be.
        """
        source = self._source(source_id)
        if source.kind is not DocumentKind.PAPER:
            raise ApiError(
                ErrorType.VALIDATION_ERROR,
                f"a {source.kind.value.lower()} has no sections to make a problem of",
            )
        imported = await asyncio.to_thread(
            self._section_problem, source, request.section, self._clock()
        )
        draft = imported.draft.model_copy(update={"agent_id": agent_id})
        self._bus.append(draft)
        assert imported.problem.original is not None and imported.problem.source is not None
        return ImportedSection(
            problem_id=imported.problem.id,
            stream_id=PROBLEM_STREAM_ID,
            event_id=draft.event_id,
            original=imported.problem.original,
            source=imported.problem.source,
        )
