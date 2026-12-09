"""Cross-problem reuse of verified lemmas (ARCH §19 phase 3, §1.1 capability 6; F-10.09).

A lemma verified in one run is ingested into the knowledge graph with its archive manifest
as proof artifact (F-10.03). A later run on another problem finds it with the Knowledge Agent
(F-07.11) and applies it like this:

1. ``load_reusable`` reads the manifest and its archived source, checking every hash. Only a
   ``VERIFIED`` entry whose archive is intact can be reused.
2. ``inline`` turns the lemma into a ``have`` that the new proof starts with. The checker
   compiles only the confirmed statement of the new problem plus the proof, so the lemma must
   be part of the proof; Lean checks it again inside the new proof.
3. The proposing agent names the lemma in ``proof.step.proposed.sources`` with ``source_ref``.
   That reference is the documented provenance: knowledge object, and through it the origin
   run and the archive manifest of the first check.

``reuse_counts`` counts a reuse only when the step that names the lemma was verified by the
checker (``proof.step.verified``). A proposal, an accepted step or a rejected step counts
nothing (UI §12.2: only real reuse).
"""

from collections import Counter
from collections.abc import Iterable
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.event import EventEnvelope
from mathlab.core.primitives import ArtifactRef
from mathlab.core.provenance import SourceKind, SourceRef
from mathlab.core.status import VerificationStatus
from mathlab.engines.lean_check import theorem_name
from mathlab.engines.verification_archive import VerificationManifest
from mathlab.retrieval import KnowledgeSource
from mathlab.storage.artifacts import ArtifactStore

PREFIX = "knowledge:"
"""``SourceRef.identifier`` prefix of a reused knowledge object."""


class ReuseError(ValueError):
    """The knowledge object cannot be reused."""


class ReusableLemma(BaseModel):
    """A verified lemma with everything needed to apply it and to cite its origin."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    object_id: UUID
    name: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    proof_code: str = Field(min_length=1)
    origin_source_id: UUID
    """The run that verified the lemma."""
    manifest: ArtifactRef
    verification_result_id: UUID


def load_reusable(
    source: KnowledgeSource, artifacts: ArtifactStore, object_id: UUID
) -> ReusableLemma:
    """The lemma ``object_id`` from the knowledge graph and its verification archive.

    Raises:
        ReuseError: If the object is unknown, not ``VERIFIED`` or has no proof artifact.
        ArtifactNotFoundError, ArtifactIntegrityError: If an archived artifact is missing or
            was changed.
    """
    obj = source.get(object_id)
    if obj is None:
        raise ReuseError(f"unknown knowledge object {object_id}")
    if obj.verification_status is not VerificationStatus.VERIFIED or obj.proof_artifact_id is None:
        raise ReuseError(f"knowledge object {object_id} is not verified")
    manifest = VerificationManifest.model_validate_json(artifacts.get(obj.proof_artifact_id))
    for ref in (manifest.source, manifest.log, manifest.axiom_report, manifest.recheck):
        if ref is not None:
            artifacts.get(ref)  # raises if missing or tampered
    return ReusableLemma(
        object_id=obj.object_id,
        name=theorem_name(manifest.target.lean_code),
        statement=manifest.target.lean_code,
        proof_code=manifest.proof_code,
        origin_source_id=obj.source_id,
        manifest=obj.proof_artifact_id,
        verification_result_id=manifest.verification_result_id,
    )


def _split(statement: str) -> tuple[str, str]:
    """Binders and conclusion of ``theorem name binders : conclusion``."""
    rest = statement.split(None, 2)[2] if len(statement.split(None, 2)) == 3 else ""
    depth = 0
    for i, char in enumerate(rest):
        if char in "([{⦃⟨":
            depth += 1
        elif char in ")]}⦄⟩":
            depth -= 1
        elif char == ":" and depth == 0 and rest[i + 1 : i + 2] != "=":
            return rest[:i].strip(), rest[i + 1 :].strip()
    raise ReuseError("statement has no top-level ':'")


def inline(lemma: ReusableLemma) -> str:
    """The lemma as a ``have`` line for the start of a tactic proof."""
    binders, conclusion = _split(lemma.statement)
    body = f"(show {conclusion} from {lemma.proof_code.strip()})"
    value = f"fun {binders} => {body}" if binders else body
    return f"have {lemma.name} := {value}"


def source_ref(lemma: ReusableLemma) -> SourceRef:
    """The provenance an agent puts into ``proof.step.proposed.sources``."""
    return SourceRef(kind=SourceKind.VERIFIER, identifier=f"{PREFIX}{lemma.object_id}")


def reuse_counts(events: Iterable[EventEnvelope]) -> Counter[UUID]:
    """Verified steps per reused knowledge object; unverified steps count nothing."""
    cited: dict[str, set[UUID]] = {}
    verified: set[str] = set()
    for event in events:
        payload = event.payload
        if event.type == "proof.step.proposed":
            sources = payload.get("sources")
            ids = {
                UUID(str(s["identifier"])[len(PREFIX) :])
                for s in (sources if isinstance(sources, list) else [])
                if isinstance(s, dict) and str(s.get("identifier", "")).startswith(PREFIX)
            }
            if ids:
                cited[str(payload["step_id"])] = ids
        elif event.type == "proof.step.verified":
            verified.add(str(payload["step_id"]))
    return Counter(oid for step, ids in cited.items() if step in verified for oid in ids)
