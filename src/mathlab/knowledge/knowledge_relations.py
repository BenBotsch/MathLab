"""Keep equivalence and similarity apart (ARCH §11.2, §11.4; F-10.11).

``relate`` decides which edge two statements of the knowledge graph get. ``IS_EQUIVALENT_TO``
needs a basis: equal structure fingerprints (F-03.07), justified by alpha-renaming and the
normalization rules, or a proof of the equivalence that the verification backend checked.
Everything else, including a high embedding or structure similarity, yields at most
``SIMILAR_TO`` with the similarity as confidence. ``SIMILAR_TO`` is always on the third trust
level (F-10.04). ``KnowledgeEdge`` enforces the same rule on every stored edge.
"""

from datetime import datetime
from uuid import UUID, uuid4

from mathlab.core.canonical import CanonicalContent
from mathlab.core.fingerprint import EquivalenceStatus, Term, equivalence, parse_term
from mathlab.core.levels import EpistemicLevel
from mathlab.core.primitives import ArtifactRef
from mathlab.core.provenance import Provenance
from mathlab.core.status import VerificationStatus
from mathlab.storage.knowledge import EQUIVALENCE_RULE, KnowledgeEdge, Relation


def relate(
    from_object_id: UUID,
    to_object_id: UUID,
    left: str | CanonicalContent,
    right: str | CanonicalContent,
    *,
    provenance: Provenance,
    source_id: UUID,
    created_at: datetime,
    similarity: float | None = None,
    proof_artifact_id: ArtifactRef | None = None,
) -> KnowledgeEdge | None:
    """The edge between two statements, or ``None`` if nothing relates them.

    Args:
        left, right: Statements in the Lean subset of ``parse_term``, or canonical content.
        provenance: Origin of the claim; for a proof it carries the verification result.
        similarity: Embedding or structure similarity in [0, 1], if one was measured.
        proof_artifact_id: Artifact of a checked equivalence proof; with
            ``provenance.verification_result_id`` it makes the edge ``VERIFIED``.

    Raises:
        ValueError: If a statement cannot be parsed.
    """
    proved = proof_artifact_id is not None and provenance.verification_result_id is not None
    found = equivalence(_term(left), _term(right))
    fields: dict[str, object] = {
        "edge_id": uuid4(),
        "from_object_id": from_object_id,
        "to_object_id": to_object_id,
        "source_id": source_id,
        "created_at": created_at,
    }
    if found.status is EquivalenceStatus.EQUIVALENT or proved:
        rules = (f"{EQUIVALENCE_RULE}{r}" for r in sorted(found.rules | {"alpha"}))
        basis = () if proved else tuple(rules)
        level = provenance.epistemic_level if proved else EpistemicLevel.SYMBOLICALLY_DERIVED
        return KnowledgeEdge.model_validate(
            fields
            | {
                "relation": Relation.IS_EQUIVALENT_TO,
                "proof_artifact_id": proof_artifact_id if proved else None,
                "verification_status": (
                    VerificationStatus.VERIFIED if proved else VerificationStatus.OPEN
                ),
                "provenance": provenance.model_copy(
                    update={
                        "conditions": (*provenance.conditions, *basis),
                        "epistemic_level": level,
                    }
                ),
            }
        )
    if similarity is None:
        return None
    return KnowledgeEdge.model_validate(
        fields
        | {
            "relation": Relation.SIMILAR_TO,
            "proof_artifact_id": None,
            "verification_status": VerificationStatus.OPEN,
            "provenance": provenance,
            "confidence": similarity,
        }
    )


def _term(statement: str | CanonicalContent) -> Term | CanonicalContent:
    return parse_term(statement) if isinstance(statement, str) else statement


__all__ = ["relate"]
