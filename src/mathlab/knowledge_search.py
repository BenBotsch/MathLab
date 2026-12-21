"""Theorem and lemma search over the knowledge graph (F-14.08).

The search is the retrieval pipeline of F-10.06 over the objects of the classes ``Theorem`` and
``Lemma``. ``usable`` holds the premises the pipeline would offer for the goal. ``rejected`` holds
the hits it found and sorted out, each with the reason; every unverified hit is there, because
validation never lets one through. Every hit carries its stored entry, so ``trust_level`` and
``quarantined`` say how far it can be trusted. The search proves and stores nothing.
"""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.fingerprint import parse_term
from mathlab.retrieval import (
    Candidate,
    KnowledgeSource,
    ProofState,
    RetrievalConfig,
    RetrievalPipeline,
    SemanticSearch,
    Stage,
)
from mathlab.storage.knowledge import (
    KnowledgeEdge,
    KnowledgeObject,
    ObjectClass,
    ValidityScope,
)

SEARCHED_CLASSES = frozenset({ObjectClass.THEOREM, ObjectClass.LEMMA})


class KnowledgeHit(BaseModel):
    """One theorem or lemma the search found."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    entry: KnowledgeObject = Field(
        description="The stored object; trust_level and quarantined mark an unverified one."
    )
    statement: str | None = Field(description="Formal statement; null if none is stored.")
    validity: ValidityScope = Field(description="Domain of the statement beyond its types.")
    score: float
    stages: tuple[Stage, ...] = Field(description="Retrieval stages that found the hit.")
    reason: str = Field(description="Why validation rejected the hit; empty for a usable one.")
    duplicates: tuple[UUID, ...] = Field(
        description="Further usable entries with the same statement and domain."
    )


class KnowledgeSearchResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    usable: tuple[KnowledgeHit, ...] = Field(description="Best first; only verified entries.")
    rejected: tuple[KnowledgeHit, ...] = Field(
        description="Best first; unverified or unsuitable for the goal, see reason."
    )
    rejected_total: int = Field(description="Number of rejected hits before the limit.")
    stages: tuple[Stage, ...] = Field(
        description="Stages that ran; without SEMANTIC if no embedding model answered."
    )


class _Citable:
    """A knowledge source reduced to the objects of ``SEARCHED_CLASSES``."""

    def __init__(self, source: KnowledgeSource) -> None:
        self._source = source

    def get(self, object_id: UUID) -> KnowledgeObject | None:
        return self._source.get(object_id)

    def objects(self) -> list[KnowledgeObject]:
        return [o for o in self._source.objects() if o.object_class in SEARCHED_CLASSES]

    def edges(self) -> list[KnowledgeEdge]:
        return self._source.edges()

    def edges_from(self, object_id: UUID) -> list[KnowledgeEdge]:
        return self._source.edges_from(object_id)

    def edges_to(self, object_id: UUID) -> list[KnowledgeEdge]:
        return self._source.edges_to(object_id)

    def statement(self, object_id: UUID) -> str | None:
        return self._source.statement(object_id)

    def validity(self, object_id: UUID) -> ValidityScope:
        return self._source.validity(object_id)


def _check_readable(state: ProofState) -> None:
    """The pipeline would drop an unreadable hypothesis silently; a search must not."""
    for text in (state.goal, *state.hypotheses):
        parse_term(text)


def search_knowledge(
    source: KnowledgeSource,
    state: ProofState,
    limit: int,
    semantic: SemanticSearch | None = None,
) -> KnowledgeSearchResult:
    """Theorems and lemmas for ``state``, at most ``limit`` usable and ``limit`` rejected.

    Raises:
        ValueError: If the goal or a hypothesis cannot be parsed or is nested too deeply.
    """
    pipeline = RetrievalPipeline(_Citable(source), RetrievalConfig(k=limit), semantic)
    try:
        _check_readable(state)
        result = pipeline.retrieve(state)
    except RecursionError as error:
        # A long chain such as ``a + a + ... + a`` is parsed, but its normalization recurses.
        raise ValueError("statement nested too deeply") from error

    def hit(candidate: Candidate) -> KnowledgeHit:
        entry = source.get(candidate.object_id)
        assert entry is not None  # entries are never removed
        return KnowledgeHit(
            entry=entry,
            statement=source.statement(entry.object_id),
            validity=source.validity(entry.object_id),
            score=candidate.score,
            stages=candidate.stages,
            reason=candidate.reason,
            duplicates=candidate.duplicates,
        )

    return KnowledgeSearchResult(
        usable=tuple(hit(c) for c in result.usable),
        rejected=tuple(hit(c) for c in result.rejected[:limit]),
        rejected_total=len(result.rejected),
        stages=result.stages,
    )
