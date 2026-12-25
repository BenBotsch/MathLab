"""Equivalence and similarity stay apart in the knowledge graph (ARCH §11.2, §11.4; F-10.11)."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from mathlab.benchmarks.special_suite import SimilarNotEquivalent, load_special
from mathlab.core.canonical import CanonicalContent
from mathlab.core.status import VerificationStatus
from mathlab.knowledge.knowledge_relations import relate
from mathlab.storage.knowledge import EQUIVALENCE_RULE, KnowledgeEdge, Relation, TrustLevel
from mathlab.testing.knowledge import PROVENANCE, knowledge_edge

NAT = "\N{DOUBLE-STRUCK CAPITAL N}"
ALL = "\N{FOR ALL}"
NOW = datetime(2026, 12, 9, tzinfo=UTC)


def link(
    left: str | CanonicalContent, right: str | CanonicalContent, similarity: float | None = None
) -> KnowledgeEdge | None:
    return relate(
        uuid4(),
        uuid4(),
        left,
        right,
        provenance=PROVENANCE,
        source_id=uuid4(),
        created_at=NOW,
        similarity=similarity,
    )


def test_similar_but_not_equivalent_theorems_get_no_equivalence_edge() -> None:
    (task,) = [t for t in load_special().tasks if isinstance(t, SimilarNotEquivalent)]
    assert link(task.left, task.right) is None
    similar = link(task.left, task.right, similarity=0.97)
    assert similar is not None and similar.relation is Relation.SIMILAR_TO
    assert similar.trust_level is TrustLevel.SIMILAR and similar.confidence == 0.97


def test_rule_based_equivalence_names_its_rules() -> None:
    found = link(f"{ALL} (a b : {NAT}), a + b = b + a", f"{ALL} (x y : {NAT}), y + x = x + y")
    assert found is not None and found.relation is Relation.IS_EQUIVALENT_TO
    assert found.verification_status is VerificationStatus.OPEN
    assert f"{EQUIVALENCE_RULE}alpha" in found.provenance.conditions
    assert found.trust_level is TrustLevel.PLAUSIBLE


def test_equivalence_edge_without_rule_or_proof_is_rejected() -> None:
    with pytest.raises(ValidationError, match="IS_EQUIVALENT_TO needs"):
        knowledge_edge(Relation.IS_EQUIVALENT_TO, from_object_id=uuid4(), to_object_id=uuid4())
    proved = knowledge_edge(
        Relation.IS_EQUIVALENT_TO,
        from_object_id=uuid4(),
        to_object_id=uuid4(),
        verification_status=VerificationStatus.VERIFIED,
        proof_artifact_id="sha256:" + "0" * 64,
    )
    assert proved.trust_level is TrustLevel.VERIFIED
