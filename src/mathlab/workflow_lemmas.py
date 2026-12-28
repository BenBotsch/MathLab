"""General lemmas out of the verified proofs of an ended run (ARCH §19 Phase 6; F-25.08).

``LemmaExtractor`` reads the accepted proofs of a run from the archive: the first proof of the
target and one proof per verified lemma. ``mathlab.proofs.lemma_extraction`` takes the candidates
out of each. A candidate the knowledge graph already holds is passed over.

Nothing here is evidence. The candidates become ``lemma.discovered`` in the run that executes the
workflow, and its check step has the verification backend check each one as a statement of its
own. The knowledge graph takes the accepted ones like every other lemma, together with the origin
that ``LemmasResult`` names (``mathlab.knowledge.knowledge_ingest``).
"""

import logging
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID, uuid4

from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import LemmaVerified, validate_payload
from mathlab.core.lean_context import split_context
from mathlab.core.payloads.run import DerivedLemma, LemmasResult, PassedOverHave, UnreadProof
from mathlab.core.primitives import ArtifactRef
from mathlab.core.revocation import effective_events
from mathlab.core.status import VerificationStatus
from mathlab.core.target import statement_hash
from mathlab.engines.lean_check import TOOLCHAIN
from mathlab.engines.verification_archive import (
    ArchiveError,
    VerificationManifest,
    archived_result,
    load_manifest,
)
from mathlab.knowledge.knowledge_ingest import proven_target, statement_text, theorem_entry_id
from mathlab.proofs.lemma_extraction import (
    ExtractedLemmas,
    LemmaRunner,
    extract_lemmas,
    run_lemma_extraction,
)
from mathlab.proofs.lemmas import LemmaCandidate
from mathlab.storage.artifacts import ArtifactError, ArtifactStore
from mathlab.storage.knowledge import UNRESTRICTED, KnowledgeObject, ObjectClass, ValidityScope

log = logging.getLogger(__name__)

MAX_PROOFS = 10
"""Proofs of one run that are read; each one costs a Lean run."""
MAX_LEMMAS = 10
"""New lemmas of one run; each one costs a full check."""
KNOWN = "KNOWN"
"""Reason of a candidate whose statement the knowledge graph already holds."""


class LemmaGraph(Protocol):
    """Reading side of ``PostgresKnowledgeStore`` that finds a known statement."""

    def search(
        self,
        *,
        name: str | None = None,
        statement: str | None = None,
        validity: ValidityScope | None = None,
        object_class: ObjectClass | None = None,
    ) -> list[KnowledgeObject]: ...


@dataclass(frozen=True)
class LemmaWork:
    """A candidate with what its check needs."""

    lemma_id: UUID
    name: str
    lean_statement: str
    proof: str
    imports: tuple[str, ...]


@dataclass(frozen=True)
class FoundLemmas:
    result: LemmasResult
    work: tuple[LemmaWork, ...]
    """One entry per lemma of ``result``, in the same order."""


@dataclass(frozen=True)
class _Origin:
    entry_id: UUID
    """Its entry in the knowledge graph."""
    verification_result_id: UUID
    archive: ArtifactRef | None


def _origins(history: Sequence[EventEnvelope]) -> list[_Origin]:
    """The accepted proofs of a run: the target first, then its lemmas in the order checked."""
    found: list[_Origin] = []
    proof = proven_target(history)
    if proof is not None:
        _, event, step = proof
        found.append(
            _Origin(theorem_entry_id(event.run_id), step.verification_result_id, step.artifact)
        )
    seen: set[UUID] = set()
    for event in effective_events(history):
        payload = validate_payload(event)
        if isinstance(payload, LemmaVerified) and payload.lemma_id not in seen:
            seen.add(payload.lemma_id)
            found.append(
                _Origin(payload.lemma_id, payload.verification_result_id, payload.artifact)
            )
    return found


class LemmaExtractor:
    """Finds the lemma candidates of an ended run; runs Lean, so it takes a while."""

    def __init__(
        self,
        artifacts: ArtifactStore,
        graph: LemmaGraph,
        *,
        runner: LemmaRunner = run_lemma_extraction,
    ) -> None:
        self._artifacts = artifacts
        self._graph = graph
        self._runner = runner

    def extract(self, history: Sequence[EventEnvelope]) -> Iterator[FoundLemmas | None]:
        """The new lemma candidates of the proofs in ``history``.

        Yields ``None`` after each proof that was read and the result at the end. The caller can
        let other work pass in between or stop there, since each proof costs a Lean run. A proof
        that cannot be read is named in the result; the others still count.
        """
        origins = _origins(history)
        lemmas: list[DerivedLemma] = []
        work: list[LemmaWork] = []
        passed: list[PassedOverHave] = []
        unread: list[UnreadProof] = []
        statements: set[str] = set()
        omitted = 0
        for index, origin in enumerate(origins):
            result_id = origin.verification_result_id
            if index >= MAX_PROOFS or len(work) >= MAX_LEMMAS:
                unread.append(UnreadProof(verification_result_id=result_id, reason="LIMIT"))
                continue
            if origin.archive is None:
                unread.append(UnreadProof(verification_result_id=result_id, reason="NO_ARCHIVE"))
                continue
            try:
                found, imports = self._read(origin.archive, result_id, history[-1])
            except (ArtifactError, ArchiveError, ValueError):
                log.warning("archived proof not readable", exc_info=True)
                unread.append(
                    UnreadProof(verification_result_id=result_id, reason="ARCHIVE_UNREADABLE")
                )
                continue
            except Exception:  # Docker missing, limits exceeded: the other proofs still count
                log.warning("lemma extraction failed", exc_info=True)
                unread.append(
                    UnreadProof(verification_result_id=result_id, reason="EXTRACTION_FAILED")
                )
                continue
            omitted += found.omitted
            passed += [PassedOverHave(name=p.name, reason=p.reason) for p in found.passed_over]
            for candidate in found.candidates:
                digest = statement_hash(candidate.lean_statement, imports, TOOLCHAIN)
                if digest in statements or self._known(candidate, digest):
                    passed.append(PassedOverHave(name=candidate.name, reason=KNOWN))
                    continue
                if len(work) >= MAX_LEMMAS:
                    omitted += 1
                    continue
                statements.add(digest)
                lemma_id = uuid4()
                work.append(
                    LemmaWork(
                        lemma_id,
                        candidate.name,
                        candidate.lean_statement,
                        candidate.proof,
                        imports,
                    )
                )
                lemmas.append(
                    DerivedLemma(
                        lemma_id=lemma_id,
                        name=candidate.name,
                        lean_code=candidate.lean_statement,
                        statement_hash=digest,
                        origin_verification_result_id=result_id,
                        origin_entry_id=origin.entry_id,
                    )
                )
            yield None
        result = LemmasResult(
            step="lemmas",
            proofs=len(origins),
            lemmas=lemmas,
            passed_over=passed,
            omitted=omitted,
            unread=unread,
        )
        yield FoundLemmas(result, tuple(work))

    def _read(
        self, archive: ArtifactRef, result_id: UUID, last: EventEnvelope
    ) -> tuple[ExtractedLemmas, tuple[str, ...]]:
        result = archived_result(self._artifacts, archive, created_at=last.timestamp)
        if result.id != result_id:
            raise ArchiveError("manifest belongs to another verification result")
        imports = load_manifest(self._artifacts, result).target.imports
        return extract_lemmas(self._artifacts, result, runner=self._runner), imports

    def _known(self, candidate: LemmaCandidate, digest: str) -> bool:
        """Whether the graph holds the statement as a verified entry.

        An extracted lemma is recognised by the hash of its statement, any other entry by the
        structure of its statement, as far as the index can read it.
        """
        for hit in self._graph.search(name=candidate.name, object_class=ObjectClass.LEMMA):
            origin = hit.content.get("derived_from")
            if isinstance(origin, dict) and origin.get("statement_hash") == digest:
                return True
        try:
            hits = self._graph.search(
                statement=statement_text(candidate.lean_statement), validity=UNRESTRICTED
            )
            context, _ = split_context(candidate.lean_statement)
        except ValueError:
            return False
        return any(self._states_in(hit, context) for hit in hits)

    def _states_in(self, hit: KnowledgeObject, context: str) -> bool:
        """Whether ``hit`` is verified in the same context: a name may mean something else there."""
        if (
            hit.verification_status is not VerificationStatus.VERIFIED
            or hit.proof_artifact_id is None
        ):
            return False
        try:
            data = self._artifacts.get(hit.proof_artifact_id)
            manifest = VerificationManifest.model_validate_json(data)
            return split_context(manifest.target.lean_code)[0] == context
        except (ArtifactError, ValueError):
            return False


__all__ = [
    "KNOWN",
    "MAX_LEMMAS",
    "MAX_PROOFS",
    "FoundLemmas",
    "LemmaExtractor",
    "LemmaGraph",
    "LemmaWork",
]
