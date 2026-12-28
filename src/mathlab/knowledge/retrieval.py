"""Hybrid premise retrieval: the five stages of ARCH §11.3 (F-10.06).

The pipeline proposes premises; it never proves anything. Every stage can be switched off
for ablations (F-11.11). The semantic stage (F-10.19, ADR-0012) needs a ``SemanticSearch``; without
one, or while its model is unavailable, it is skipped and the other stages answer alone.
``RetrievalResult.stages`` names the stages that really ran. A candidate that fails validation is
reported under ``rejected`` and never under ``usable``.

Several usable entries with the same statement and domain take one of the ``k`` places (F-10.30),
for example the copies of a lemma that several runs proved. The best ranked entry holds the place
and lists the others in ``Candidate.duplicates``; no entry is changed or removed. The same
statement means equal up to the names of bound variables: ``add_comm`` and ``add_left_comm`` have
one structure fingerprint, but they are different premises.
"""

import hashlib
import json
import logging
from collections.abc import Iterable, Sequence
from enum import Enum
from functools import lru_cache
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.contracts import EngineFailureError, EngineUnavailableError
from mathlab.core.fingerprint import Term, TermKind, alpha_normalize, normalize, parse_term
from mathlab.storage.knowledge import (
    KnowledgeEdge,
    KnowledgeObject,
    Relation,
    StatementIndex,
    ValidityScope,
    index_statement,
    is_library_entry,
)

log = logging.getLogger(__name__)


class KnowledgeSource(Protocol):
    """The read side of ``PostgresKnowledgeStore`` the pipeline needs."""

    def get(self, object_id: UUID) -> KnowledgeObject | None: ...
    def objects(self) -> list[KnowledgeObject]: ...
    def edges(self) -> list[KnowledgeEdge]: ...
    def edges_from(self, object_id: UUID) -> list[KnowledgeEdge]: ...
    def edges_to(self, object_id: UUID) -> list[KnowledgeEdge]: ...
    def statement(self, object_id: UUID) -> str | None: ...
    def validity(self, object_id: UUID) -> ValidityScope: ...


class SemanticSearch(Protocol):
    """The side of ``mathlab.semantic.SemanticIndex`` the pipeline needs."""

    def nearest(self, goal: str, limit: int) -> list[UUID]:
        """Objects nearest to ``goal``, nearest first.

        Raises:
            EngineUnavailableError, EngineFailureError: If the model cannot answer.
        """
        ...


class Stage(Enum):
    EXACT = "EXACT"
    SEMANTIC = "SEMANTIC"
    GRAPH = "GRAPH"
    RERANK = "RERANK"
    VALIDATE = "VALIDATE"


_GRAPH_RELATIONS = frozenset(
    {
        Relation.DEPENDS_ON,
        Relation.USES_THEOREM,
        Relation.IMPLIES,
        Relation.GENERALIZES,
        Relation.IS_SPECIAL_CASE_OF,
        Relation.IS_EQUIVALENT_TO,
        Relation.SIMILAR_TO,
    }
)


class RetrievalConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    stages: frozenset[Stage] = frozenset(Stage)
    """SEMANTIC only runs if the pipeline has a ``SemanticSearch``."""
    k: int = Field(default=10, ge=1)
    graph_depth: int = Field(default=1, ge=0)
    semantic_k: int = Field(default=50, ge=1)
    """Candidates of the semantic stage."""
    semantic_weight: float = Field(default=1.0, ge=0)
    """Score the nearest candidate gains; it falls linearly to zero at rank ``semantic_k``.
    Chosen by measurement, see ``docs/reference/retrieval-benchmark.md``."""


class ProofState(BaseModel):
    """The current goal, the available hypotheses and the premise names of the search plan."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    goal: str = Field(min_length=1)
    hypotheses: tuple[str, ...] = ()
    plan: tuple[str, ...] = ()


class Candidate(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    object_id: UUID
    name: str
    score: float
    stages: tuple[Stage, ...]
    """The stages that found the candidate."""
    reason: str = ""
    """Why validation rejected it; empty for usable candidates."""
    duplicates: tuple[UUID, ...] = ()
    """Further usable entries with the same statement and domain, best ranked first."""


class RetrievalResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    usable: tuple[Candidate, ...]
    rejected: tuple[Candidate, ...]
    stages: tuple[Stage, ...]
    """The stages that ran; without SEMANTIC if its model was unavailable."""


@lru_cache(maxsize=16384)
def _index(text: str) -> StatementIndex | None:
    try:
        return index_statement(text)
    except ValueError:
        return None


def _binder_types(term: Term) -> set[str]:
    found: set[str] = set()
    if term.kind is TermKind.BIND and term.args:
        found |= {t.name for t in _walk(term.args[0]) if t.kind is TermKind.CONST}
    for arg in term.args:
        found |= _binder_types(arg)
    return found


@lru_cache(maxsize=16384)
def _types(statement: str) -> frozenset[str]:
    return frozenset(_binder_types(normalize(parse_term(statement))[0]))


@lru_cache(maxsize=16384)
def _identity(statement: str) -> str:
    return alpha_normalize(parse_term(statement)).key()


def _walk(term: Term) -> Iterable[Term]:
    yield term
    for arg in term.args:
        yield from _walk(arg)


class RetrievalPipeline:
    def __init__(
        self,
        source: KnowledgeSource,
        config: RetrievalConfig | None = None,
        semantic: SemanticSearch | None = None,
    ) -> None:
        self._source = source
        self._semantic = semantic
        self.config = config or RetrievalConfig()

    def retrieve(self, state: ProofState) -> RetrievalResult:
        """Run the enabled stages for ``state``.

        Raises:
            ValueError: If the goal cannot be parsed.
        """
        goal = index_statement(state.goal)
        hyps = [i for i in (_index(h) for h in state.hypotheses) if i is not None]
        on = self.config.stages
        # Library theorems only record what proofs use; the premise index retrieves them.
        objects = {o.object_id: o for o in self._source.objects() if not is_library_entry(o)}
        indexes: dict[UUID, StatementIndex | None] = {}

        def idx(object_id: UUID) -> StatementIndex | None:
            if object_id not in indexes:
                text = self._source.statement(object_id)
                indexes[object_id] = None if text is None else _index(text)
            return indexes[object_id]

        found: dict[UUID, list[Stage]] = {}
        if Stage.EXACT in on:
            for oid, obj in objects.items():
                i = idx(oid)
                same = i is not None and (
                    i.structure == goal.structure or set(i.symbols) & set(goal.symbols)
                )
                named = any(obj.name == p or obj.name.endswith("." + p) for p in state.plan)
                if same or named:
                    found.setdefault(oid, []).append(Stage.EXACT)
        similar = self._similar(state.goal)
        for oid in similar or ():
            if oid in objects:
                found.setdefault(oid, []).append(Stage.SEMANTIC)
        nearness = {
            oid: self.config.semantic_weight * (1 - rank / self.config.semantic_k)
            for rank, oid in enumerate(similar or ())
        }
        if Stage.GRAPH in on:
            frontier = set(found)
            for _ in range(self.config.graph_depth):
                nxt: set[UUID] = set()
                for oid in frontier:
                    for e in self._source.edges_from(oid) + self._source.edges_to(oid):
                        if e.relation not in _GRAPH_RELATIONS or e.quarantined:
                            continue
                        other = e.to_object_id if e.from_object_id == oid else e.from_object_id
                        if other in objects and Stage.GRAPH not in found.get(other, []):
                            found.setdefault(other, []).append(Stage.GRAPH)
                            nxt.add(other)
                frontier = nxt

        hyp_structures = {h.structure for h in hyps}
        hyp_symbols = set().union(*(h.symbols for h in hyps)) if hyps else set()

        def score(oid: UUID) -> float:
            if Stage.RERANK not in on:
                return 0.0
            i = idx(oid)
            s = 0.0
            if i is not None:
                if i.structure == goal.structure:
                    s += 2.0
                both = set(i.symbols)
                s += len(both & set(goal.symbols)) / max(len(both | set(goal.symbols)), 1)
                s += 0.5 * len(both & hyp_symbols) / max(len(both), 1)
            if any(objects[oid].name.endswith(p) for p in state.plan):
                s += 1.0
            if Stage.EXACT not in found[oid]:
                s -= 0.25
            return s + nearness.get(oid, 0.0)

        ranked = sorted(found, key=lambda o: (-score(o), objects[o].name, str(o)))
        usable: list[Candidate] = []
        rejected: list[Candidate] = []
        copies: dict[UUID, list[UUID]] = {}
        places: dict[str, list[UUID]] = {}
        goal_types = _types(state.goal) | set(goal.symbols)
        for oid in ranked:
            reason = self._validate(oid, idx(oid), goal_types, hyp_structures, objects)
            cand = Candidate(
                object_id=oid,
                name=objects[oid].name,
                score=score(oid),
                stages=tuple(found[oid]),
                reason=reason,
            )
            if reason:
                rejected.append(cand)
                continue
            key = self._statement_key(oid)
            placed = [] if key is None else places.setdefault(key, [])
            holder = self._holder(oid, placed)
            if holder is not None:
                copies.setdefault(holder, []).append(oid)
            elif len(usable) < self.config.k:
                usable.append(cand)
                placed.append(oid)
        usable = [
            c.model_copy(update={"duplicates": tuple(copies.get(c.object_id, ()))}) for c in usable
        ]
        ran = on if similar is not None else on - {Stage.SEMANTIC}
        return RetrievalResult(
            usable=tuple(usable),
            rejected=tuple(rejected),
            stages=tuple(s for s in Stage if s in ran),
        )

    def _holder(self, oid: UUID, placed: list[UUID]) -> UUID | None:
        """The candidate of ``placed``, all with the statement of ``oid``, on its domain."""
        if not placed:
            return None
        domain = self._source.validity(oid)
        return next((p for p in placed if self._source.validity(p) == domain), None)

    def _statement_key(self, oid: UUID) -> str | None:
        text = self._source.statement(oid)
        if text is None:
            return None
        try:
            return _identity(text)
        except ValueError:
            return None

    def _similar(self, goal: str) -> list[UUID] | None:
        """Hits of the semantic stage; ``None`` if it is off or its model is unavailable."""
        if self._semantic is None or Stage.SEMANTIC not in self.config.stages:
            return None
        try:
            return self._semantic.nearest(goal, self.config.semantic_k)
        except (EngineUnavailableError, EngineFailureError) as error:
            log.warning("semantic retrieval stage skipped, model unavailable: %s", error)
            return None

    def _validate(
        self,
        oid: UUID,
        index: StatementIndex | None,
        goal_types: frozenset[str] | set[str],
        hyp_structures: set[str],
        objects: dict[UUID, KnowledgeObject],
    ) -> str:
        if Stage.VALIDATE not in self.config.stages:
            return ""
        if objects[oid].quarantined:
            return "quarantined"
        text = self._source.statement(oid)
        if text is not None and index is None:
            return "statement outside the parsable subset"
        if text is not None:
            missing = _types(text) - goal_types
            if missing:
                return "types not in goal: " + ", ".join(sorted(missing))
        for edge in self._source.edges_from(oid):
            if edge.relation is not Relation.REQUIRES_ASSUMPTION:
                continue
            need = self._source.statement(edge.to_object_id)
            need_index = None if need is None else _index(need)
            if need_index is None or need_index.structure not in hyp_structures:
                return f"assumption {edge.to_object_id} not among hypotheses"
        return ""


class RecallQuery(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    state: ProofState
    relevant: frozenset[UUID] = Field(min_length=1)


class RecallReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    k: int
    recall_at_k: float
    queries: int
    data_version: str
    query_version: str
    stages: tuple[Stage, ...]
    """The stages that ran for every query."""


def data_version(source: KnowledgeSource) -> str:
    """Hash of objects, edges and statements; changes whenever the retrievable data does."""
    objs = sorted(source.objects(), key=lambda o: str(o.object_id))
    payload = {
        "objects": [o.model_dump(mode="json") for o in objs],
        "edges": sorted(
            (e.model_dump(mode="json") for e in source.edges()), key=lambda e: e["edge_id"]
        ),
        "statements": {str(o.object_id): source.statement(o.object_id) for o in objs},
    }
    return _sha(payload)


def query_version(queries: Sequence[RecallQuery]) -> str:
    payload = [q.model_dump(mode="json") for q in queries]
    for q in payload:
        q["relevant"] = sorted(q["relevant"])
    return _sha(payload)


def _sha(payload: object) -> str:
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def premise_recall(
    pipeline: RetrievalPipeline, source: KnowledgeSource, queries: Sequence[RecallQuery]
) -> RecallReport:
    """Mean share of relevant premises among the usable top-k (F-11.09).

    A premise counts as retrieved if a candidate with the same statement holds its place.

    Raises:
        ValueError: If ``queries`` is empty.
    """
    if not queries:
        raise ValueError("recall needs at least one query")
    total = 0.0
    ran = set(Stage)
    for q in queries:
        result = pipeline.retrieve(q.state)
        ran.intersection_update(result.stages)
        got = {oid for c in result.usable for oid in (c.object_id, *c.duplicates)}
        total += len(got & q.relevant) / len(q.relevant)
    return RecallReport(
        k=pipeline.config.k,
        recall_at_k=total / len(queries),
        queries=len(queries),
        data_version=data_version(source),
        query_version=query_version(queries),
        stages=tuple(s for s in Stage if s in ran),
    )
