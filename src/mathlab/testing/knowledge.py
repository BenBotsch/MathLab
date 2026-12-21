"""In-memory knowledge source for retrieval tests (F-10.06, F-07.11)."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from mathlab.core.levels import EpistemicLevel
from mathlab.core.provenance import Provenance, SourceKind, SourceRef, VersionContext
from mathlab.core.status import VerificationStatus
from mathlab.storage.knowledge import (
    UNRESTRICTED,
    KnowledgeEdge,
    KnowledgeObject,
    ObjectClass,
    Relation,
    ValidityScope,
)

NOW = datetime(2026, 12, 9, tzinfo=UTC)
PROVENANCE = Provenance(
    source=SourceRef(kind=SourceKind.AGENT, identifier="tactic-generator"),
    epistemic_level=EpistemicLevel.CONJECTURED,
    version_context=VersionContext(toolchain="lean 4", library_versions={"Mathlib": "abc123"}),
)


def knowledge_object(**overrides: object) -> KnowledgeObject:
    fields: dict[str, object] = {
        "object_id": uuid4(),
        "object_class": ObjectClass.LEMMA,
        "name": "lemma",
        "source_id": uuid4(),
        "proof_artifact_id": "sha256:" + uuid4().hex,
        "verification_status": VerificationStatus.VERIFIED,
        "created_at": NOW,
    }
    fields.update(overrides)
    return KnowledgeObject.model_validate(fields)


def knowledge_edge(relation: Relation, **overrides: object) -> KnowledgeEdge:
    fields: dict[str, object] = {
        "edge_id": uuid4(),
        "relation": relation,
        "source_id": uuid4(),
        "proof_artifact_id": None,
        "verification_status": VerificationStatus.OPEN,
        "provenance": PROVENANCE,
        "created_at": NOW,
    }
    fields.update(overrides)
    return KnowledgeEdge.model_validate(fields)


class FakeSource:
    """Implements ``mathlab.knowledge.retrieval.KnowledgeSource`` over dicts."""

    def __init__(self) -> None:
        self.objs: dict[UUID, KnowledgeObject] = {}
        self.stmts: dict[UUID, str] = {}
        self.domains: dict[UUID, ValidityScope] = {}
        self.edge_list: list[KnowledgeEdge] = []

    def add(self, name: str, statement: str | None, **kw: object) -> UUID:
        o = knowledge_object(name=name, **kw)
        self.objs[o.object_id] = o
        if statement is not None:
            self.stmts[o.object_id] = statement
        return o.object_id

    def link(self, relation: Relation, a: UUID, b: UUID) -> None:
        self.edge_list.append(
            knowledge_edge(
                relation,
                from_object_id=a,
                to_object_id=b,
                verification_status=VerificationStatus.VERIFIED,
                proof_artifact_id="sha256:" + uuid4().hex,
            )
        )

    def get(self, object_id: UUID) -> KnowledgeObject | None:
        return self.objs.get(object_id)

    def objects(self) -> list[KnowledgeObject]:
        return list(self.objs.values())

    def edges(self) -> list[KnowledgeEdge]:
        return list(self.edge_list)

    def edges_from(self, object_id: UUID) -> list[KnowledgeEdge]:
        return [e for e in self.edge_list if e.from_object_id == object_id]

    def edges_to(self, object_id: UUID) -> list[KnowledgeEdge]:
        return [e for e in self.edge_list if e.to_object_id == object_id]

    def statement(self, object_id: UUID) -> str | None:
        return self.stmts.get(object_id)

    def validity(self, object_id: UUID) -> ValidityScope:
        return self.domains.get(object_id, UNRESTRICTED)
