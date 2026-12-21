"""Ingest verified results of a run into the knowledge graph (ARCH §7.2, §7.4, §18.4; F-10.03).

``ingest_run`` reads the events of one run and writes every lemma the checker confirmed
(``lemma.verified`` with archive manifest) as a ``Lemma`` object, plus every ``DEPENDS_ON``
relation of the proof graph between two such lemmas as a ``DEPENDS_ON`` edge. It does so whether
or not the main proof succeeded: a verified lemma stays verified when the main goal is open
(ARCH §7.2 step 6). Each newly added entry is announced with ``knowledge.updated`` in the run.

The lemma keeps its ID: ``lemma_id`` is the ``proof_node_id`` of the lemma's goal node in the
proof graph, so the lemma is found under the same ID in both graphs. The proof artifact is the
archive manifest of the verification result. A ``lemma.verified`` without manifest (payloads
before F-04.08) is skipped and reported, because a ``VERIFIED`` entry needs a proof artifact.

This module is the only writer of the knowledge graph. Agents reach it neither through
``AgentContext`` nor through events: no agent role may write ``knowledge.updated``
(``mathlab.permissions``), and the ingestion reads only ``lemma.verified``, which only the
``VERIFICATION`` role writes.

An indexed statement carries the domain it holds on (ADR-0015; F-10.27). Only the lemma that
states the target of its run inherits the scope restrictions and exceptions of the problem's
canonical form, in the version that was current when the run started. Every other lemma is
unrestricted: its assumptions are part of its statement, and it may be more general than the
problem.

``ingest_on_end`` wraps ``ingest_run`` for the server: the ``RunLauncher`` calls it after every
run it started has ended, whatever the final status (F-10.13). A failure there is logged and
swallowed, because the run has already ended and its final status must not change.

Re-ingesting a run changes nothing. Object and edge IDs come from the lemma and node IDs, event
IDs are derived deterministically, and both stores are idempotent.
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID, uuid5

from mathlab.core.canonical import CANONICALIZED, CanonicalFormProjection
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    KnowledgeUpdated,
    LemmaDiscovered,
    LemmaVerified,
    ProofRelationAdded,
    RunCreated,
    validate_payload,
)
from mathlab.core.event_versions import current_version
from mathlab.core.fingerprint import fingerprint, parse_term
from mathlab.core.levels import EpistemicLevel
from mathlab.core.provenance import Provenance, SourceKind, SourceRef, VersionContext
from mathlab.core.status import VerificationStatus
from mathlab.engines.lean_check import theorem_parts
from mathlab.engines.verification_archive import VerificationManifest
from mathlab.problem_import import PROBLEM_STREAM_ID
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.events import EventDraft
from mathlab.storage.knowledge import (
    UNRESTRICTED,
    KnowledgeEdge,
    KnowledgeObject,
    ObjectClass,
    Relation,
    ValidityScope,
)

log = logging.getLogger(__name__)

_NAMESPACE = UUID("6f1c2a52-6a3e-4f0e-9d43-3c1b5e0f7a10")
"""Namespace for the deterministic IDs of edges and ``knowledge.updated`` events."""


class RunEvents(Protocol):
    """Reading and appending side of ``PostgresEventStore``."""

    def read(self, run_id: UUID, after_sequence: int = 0) -> list[EventEnvelope]: ...

    def append(self, draft: EventDraft) -> EventEnvelope: ...


class KnowledgeSink(Protocol):
    """Writing side of ``PostgresKnowledgeStore``."""

    def add(self, obj: KnowledgeObject) -> KnowledgeObject: ...

    def add_edge(self, edge: KnowledgeEdge) -> KnowledgeEdge: ...


class StatementSink(Protocol):
    """Statement index of ``PostgresKnowledgeStore`` (F-10.17)."""

    def add_statement(
        self, object_id: UUID, statement: str, validity: ValidityScope = UNRESTRICTED
    ) -> object: ...


def statement_text(lean_code: str) -> str:
    """The closed statement of a theorem header: ``theorem n (a : T) (h : P) : Q`` becomes
    ``∀ (a : T), ∀ (h : P), Q``. Hypotheses bind like variables, as in ``statement_term``.

    Raises:
        ValueError: If ``lean_code`` is no theorem header.
    """
    binders, conclusion = theorem_parts(lean_code)
    groups: list[str] = []
    depth = 0
    start = 0
    for i, char in enumerate(binders):
        if char in "([{⦃":
            if depth == 0:
                start = i
            depth += 1
        elif char in ")]}⦄":
            depth -= 1
            if depth == 0:
                groups.append(binders[start : i + 1])
    if depth != 0 or "".join(groups).replace(" ", "") != binders.replace(" ", ""):
        raise ValueError("binders must be bracketed groups")
    return "".join(f"∀ {group}, " for group in groups) + conclusion


def structure_of(lean_code: str) -> str:
    """Structure fingerprint of a theorem header (F-03.07).

    Raises:
        ValueError: If ``lean_code`` is no theorem header the fingerprint parser reads.
    """
    return fingerprint(parse_term(statement_text(lean_code))).structure


@dataclass(frozen=True)
class IngestReport:
    """What one ingestion wrote; ``skipped`` lists verified lemmas without proof artifact."""

    lemma_ids: tuple[UUID, ...] = ()
    edge_ids: tuple[UUID, ...] = ()
    skipped: tuple[UUID, ...] = field(default=())
    unindexed: tuple[UUID, ...] = field(default=())
    """Ingested lemmas whose statement could not be indexed (F-10.17)."""


def ingest_run(
    events: RunEvents,
    knowledge: KnowledgeSink,
    run_id: UUID,
    version_context: VersionContext,
    *,
    artifacts: ArtifactStore | None = None,
    statements: StatementSink | None = None,
) -> IngestReport:
    """Write the verified lemmas and their dependencies of ``run_id`` into the knowledge graph.

    Args:
        events: Event store of the run; ``knowledge.updated`` is appended there.
        knowledge: Knowledge store.
        run_id: The run to ingest.
        version_context: Toolchain and library versions of the checker that verified the run.
        artifacts, statements: With both, the checked Lean statement of every ingested lemma is
            read from its archive manifest and indexed for ``search(statement=...)``
            (F-10.17), with the domain described above (F-10.27). A lemma whose statement
            cannot be read or parsed, or whose domain cannot be read, is reported under
            ``unindexed``; the ingestion itself goes on.

    Raises:
        KnowledgeObjectConflictError: If a lemma ID is stored with other content, e.g. from
            another run.
    """
    history = events.read(run_id)
    names: dict[UUID, str] = {}
    verified: dict[UUID, tuple[EventEnvelope, LemmaVerified]] = {}
    relations: list[tuple[EventEnvelope, ProofRelationAdded]] = []
    for event in history:
        payload = validate_payload(event)
        if isinstance(payload, LemmaDiscovered):
            names.setdefault(payload.lemma_id, payload.name)
        elif isinstance(payload, LemmaVerified):
            verified.setdefault(payload.lemma_id, (event, payload))
        elif isinstance(payload, ProofRelationAdded) and payload.relation == "DEPENDS_ON":
            relations.append((event, payload))

    lemmas: dict[UUID, KnowledgeObject] = {}
    announcements: list[tuple[EventEnvelope, UUID, str]] = []
    skipped: list[UUID] = []
    for lemma_id, (event, payload) in verified.items():
        if payload.artifact is None:
            skipped.append(lemma_id)
            continue
        lemma = knowledge.add(
            KnowledgeObject(
                object_id=lemma_id,
                object_class=ObjectClass.LEMMA,
                name=names.get(lemma_id, str(lemma_id)),
                content={"verification_result_id": str(payload.verification_result_id)},
                source_id=run_id,
                proof_artifact_id=payload.artifact,
                verification_status=VerificationStatus.VERIFIED,
                created_at=event.timestamp,
            )
        )
        lemmas[lemma_id] = lemma
        announcements.append((event, lemma_id, ObjectClass.LEMMA.value))

    unindexed: list[UUID] = []
    if artifacts is not None and statements is not None:
        for lemma_id, lemma in lemmas.items():
            if not _index(events, history, artifacts, statements, lemma):
                unindexed.append(lemma_id)

    edges: list[UUID] = []
    seen: set[tuple[UUID, UUID]] = set()
    for event, relation in relations:
        source, target = lemmas.get(relation.source_id), lemmas.get(relation.target_node_id)
        if source is None or target is None or source.object_id == target.object_id:
            continue
        if (source.object_id, target.object_id) in seen:
            continue
        seen.add((source.object_id, target.object_id))
        _, source_payload = verified[source.object_id]
        edge = knowledge.add_edge(
            KnowledgeEdge(
                edge_id=uuid5(_NAMESPACE, f"edge:{run_id}:{source.object_id}:{target.object_id}"),
                relation=Relation.DEPENDS_ON,
                from_object_id=source.object_id,
                to_object_id=target.object_id,
                source_id=run_id,
                proof_artifact_id=source.proof_artifact_id,
                verification_status=VerificationStatus.VERIFIED,
                provenance=Provenance(
                    source=SourceRef(
                        kind=SourceKind.VERIFIER,
                        identifier=str(source_payload.verification_result_id),
                    ),
                    epistemic_level=EpistemicLevel.FORMALLY_VERIFIED,
                    verification_result_id=source_payload.verification_result_id,
                    artifact=source.proof_artifact_id,
                    version_context=version_context,
                ),
                created_at=max(event.timestamp, source.created_at, target.created_at),
            )
        )
        edges.append(edge.edge_id)
        announcements.append((event, edge.edge_id, "KnowledgeEdge"))

    _announce(events, run_id, announcements)
    return IngestReport(tuple(lemmas), tuple(edges), tuple(skipped), tuple(unindexed))


def _validity(events: RunEvents, history: Sequence[EventEnvelope], lean_code: str) -> ValidityScope:
    """The domain of the lemma that states ``lean_code`` in the run of ``history`` (ADR-0015).

    Raises:
        ValueError: If the recorded canonical forms of the problem contradict each other.
    """
    created = next((e for e in history if e.type == "run.created"), None)
    if created is None:
        return UNRESTRICTED
    run = validate_payload(created)
    assert isinstance(run, RunCreated)
    try:
        states_target = structure_of(lean_code) == structure_of(run.lean_code)
    except ValueError:
        return UNRESTRICTED  # no lemma can be compared with a target outside the subset
    if not states_target:
        return UNRESTRICTED
    forms = CanonicalFormProjection()
    for event in events.read(PROBLEM_STREAM_ID):
        # A later version must not change what a re-ingestion of the run writes.
        if (
            event.type == CANONICALIZED
            and event.payload["problem_id"] == str(run.problem_id)
            and event.timestamp <= created.timestamp
        ):
            forms.apply(event)
    form = forms.current(run.problem_id)
    if form is None:
        return UNRESTRICTED
    return ValidityScope(
        scope=tuple(s for s in form.content.scope if s.strip()),
        exceptions=tuple(e for e in form.content.exceptions if e.strip()),
    )


def _index(
    events: RunEvents,
    history: Sequence[EventEnvelope],
    artifacts: ArtifactStore,
    statements: StatementSink,
    lemma: KnowledgeObject,
) -> bool:
    assert lemma.proof_artifact_id is not None  # ingested lemmas always have their manifest
    try:
        manifest = VerificationManifest.model_validate_json(artifacts.get(lemma.proof_artifact_id))
        lean_code = manifest.target.lean_code
        statement = statement_text(lean_code)
        # Never index without a known domain: the stored one cannot be changed.
        validity = _validity(events, history, lean_code)
        statements.add_statement(lemma.object_id, statement, validity)
    except Exception:
        log.warning("lemma statement not indexed", extra={"lemma_id": str(lemma.object_id)})
        return False
    return True


def ingest_on_end(
    events: RunEvents, knowledge: KnowledgeSink, version_context: VersionContext
) -> Callable[[UUID], None]:
    """``ingest_run`` as end-of-run hook that logs instead of raising (F-10.13)."""

    def ingest(run_id: UUID) -> None:
        try:
            report = ingest_run(events, knowledge, run_id, version_context)
        except Exception:
            log.exception("knowledge ingestion failed", extra={"run_id": str(run_id)})
            return
        log.info(
            "knowledge ingested",
            extra={
                "run_id": str(run_id),
                "lemmas": len(report.lemma_ids),
                "edges": len(report.edge_ids),
                "skipped": len(report.skipped),
            },
        )

    return ingest


def _announce(
    events: RunEvents, run_id: UUID, entries: Sequence[tuple[EventEnvelope, UUID, str]]
) -> None:
    for cause, entity_id, entity_type in entries:
        events.append(
            EventDraft(
                event_id=uuid5(_NAMESPACE, f"knowledge.updated:{run_id}:{entity_id}"),
                timestamp=cause.timestamp,
                type="knowledge.updated",
                schema_version=current_version("knowledge.updated"),
                run_id=run_id,
                trace_id=cause.trace_id,
                problem_id=cause.problem_id,
                parent_event_id=cause.event_id,
                payload=KnowledgeUpdated(
                    entity_id=entity_id, entity_type=entity_type, entity_version=1
                ).model_dump(mode="json"),
            )
        )


__all__ = [
    "IngestReport",
    "KnowledgeSink",
    "RunEvents",
    "StatementSink",
    "ingest_on_end",
    "ingest_run",
    "statement_text",
    "structure_of",
]
