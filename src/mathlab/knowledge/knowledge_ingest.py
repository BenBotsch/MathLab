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

A proven target statement becomes a ``Theorem`` object (ARCH §11.1; F-10.28). Its evidence is the
``proof.step.verified`` that the first ``proof.completed`` of the run refers to by its
verification result: a checked proof of the target from ``run.created``. A run has no node for its
target, so the theorem ID is derived from the run ID; ``source_id`` leads back to the run.

A lemma extracted from a verified proof (F-25.08) is taken in like every other one: by its own
``lemma.verified``. Its content names the proof it comes from, and a ``DERIVED_FROM`` edge leads
to the entry of that proof. The edge is ``OPEN``: the checker accepted both statements, but
nobody checked that one was taken from the other.

Besides ``mathlab.knowledge.used_theorems``, which adds what a checked proof uses (F-10.26), this
module is the only writer of the knowledge graph. Agents reach it neither through
``AgentContext`` nor through events: no agent role may write ``knowledge.updated``
(``mathlab.permissions``), and the ingestion takes only what a checker result backs
(``lemma.verified``, ``proof.step.verified``).

An indexed statement carries the domain it holds on (ADR-0015; F-10.27). Only an entry that
states the target of its run inherits the scope restrictions and exceptions of the problem's
canonical form, in the version that was current when the run started. Every other lemma is
unrestricted: its assumptions are part of its statement, and it may be more general than the
problem.

``ingest_on_end`` wraps ``ingest_run`` as hook for an ended run. The server ingests every run
it started as part of ``mathlab.post_run`` (F-10.13), whatever the final status, and calls this
hook again when a proposal proves the target only after that (F-10.29). A failure there is logged
and swallowed, because the run has already ended and its final status must not change.

Re-ingesting a run changes nothing. Object and edge IDs come from the lemma and node IDs, event
IDs are derived deterministically, and both stores are idempotent.
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID, uuid5

from pydantic import JsonValue

from mathlab.core.canonical import CANONICALIZED, CanonicalFormProjection
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    KnowledgeUpdated,
    LemmaDiscovered,
    LemmaVerified,
    ProofCompleted,
    ProofRelationAdded,
    ProofStepVerified,
    ProofVerificationRevoked,
    RunCreated,
    validate_payload,
)
from mathlab.core.event_versions import current_version
from mathlab.core.fingerprint import fingerprint, parse_term
from mathlab.core.levels import EpistemicLevel
from mathlab.core.payloads.run import DerivedLemma, LemmasResult, RunPostprocessingRecorded
from mathlab.core.provenance import Provenance, SourceKind, SourceRef, VersionContext
from mathlab.core.status import VerificationStatus
from mathlab.engines.lean_check import theorem_name, theorem_parts
from mathlab.engines.verification_archive import VerificationManifest
from mathlab.problems.problem_import import PROBLEM_STREAM_ID
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.events import EventDraft
from mathlab.storage.knowledge import (
    UNRESTRICTED,
    KnowledgeEdge,
    KnowledgeObject,
    ObjectClass,
    Relation,
    UnknownKnowledgeObjectError,
    ValidityScope,
)

log = logging.getLogger(__name__)

_NAMESPACE = UUID("6f1c2a52-6a3e-4f0e-9d43-3c1b5e0f7a10")
"""Namespace for the deterministic IDs of edges and ``knowledge.updated`` events."""


EXTRACTION = "lemma-extraction"
"""Source of the ``DERIVED_FROM`` edges of extracted lemmas."""


def theorem_entry_id(run_id: UUID) -> UUID:
    """The ID of the proven target of ``run_id`` in the knowledge graph."""
    return uuid5(_NAMESPACE, f"theorem:{run_id}")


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
    """What one ingestion wrote; ``skipped`` lists verified results without proof artifact."""

    lemma_ids: tuple[UUID, ...] = ()
    edge_ids: tuple[UUID, ...] = ()
    skipped: tuple[UUID, ...] = field(default=())
    unindexed: tuple[UUID, ...] = field(default=())
    """Ingested entries whose statement could not be indexed (F-10.17)."""
    theorem_id: UUID | None = None
    """The proven target of the run (F-10.28); ``None`` without a checked proof of it."""


def ingest_run(
    events: RunEvents,
    knowledge: KnowledgeSink,
    run_id: UUID,
    version_context: VersionContext,
    *,
    artifacts: ArtifactStore | None = None,
    statements: StatementSink | None = None,
) -> IngestReport:
    """Write what was verified in ``run_id`` into the knowledge graph.

    These are the verified lemmas, their dependencies and the proven target statement.

    Args:
        events: Event store of the run; ``knowledge.updated`` is appended there.
        knowledge: Knowledge store.
        run_id: The run to ingest.
        version_context: Toolchain and library versions of the checker that verified the run.
        artifacts, statements: With both, the checked Lean statement of every ingested entry is
            read from its archive manifest and indexed for ``search(statement=...)``
            (F-10.17), with the domain described above (F-10.27). An entry whose statement
            cannot be read or parsed, or whose domain cannot be read, is reported under
            ``unindexed``; the ingestion itself goes on.

    Raises:
        KnowledgeObjectConflictError: If an entry ID is stored with other content, e.g. from
            another run.
    """
    history = events.read(run_id)
    revoked = revoked_results(history)
    names: dict[UUID, str] = {}
    verified: dict[UUID, tuple[EventEnvelope, LemmaVerified]] = {}
    relations: list[tuple[EventEnvelope, ProofRelationAdded]] = []
    derived: dict[UUID, tuple[UUID, DerivedLemma]] = {}
    for event in history:
        payload = validate_payload(event)
        if isinstance(payload, LemmaDiscovered):
            names.setdefault(payload.lemma_id, payload.name)
        elif isinstance(payload, LemmaVerified):
            verified.setdefault(payload.lemma_id, (event, payload))
        elif isinstance(payload, ProofRelationAdded) and payload.relation == "DEPENDS_ON":
            relations.append((event, payload))
        elif isinstance(payload, RunPostprocessingRecorded) and isinstance(
            payload.result, LemmasResult
        ):
            for found in payload.result.lemmas:
                derived.setdefault(found.lemma_id, (payload.source_run_id, found))
    # The first check of a lemma counts, also if withdrawn: its entry ID is taken by it.
    verified = {k: v for k, v in verified.items() if v[1].verification_result_id not in revoked}

    lemmas: dict[UUID, KnowledgeObject] = {}
    announcements: list[tuple[EventEnvelope, UUID, str]] = []
    skipped: list[UUID] = []
    for lemma_id, (event, payload) in verified.items():
        if payload.artifact is None:
            skipped.append(lemma_id)
            continue
        content: dict[str, JsonValue] = {
            "verification_result_id": str(payload.verification_result_id)
        }
        if lemma_id in derived:
            content["derived_from"] = _origin(*derived[lemma_id])
        lemma = knowledge.add(
            KnowledgeObject(
                object_id=lemma_id,
                object_class=ObjectClass.LEMMA,
                name=names.get(lemma_id, str(lemma_id)),
                content=content,
                source_id=run_id,
                proof_artifact_id=payload.artifact,
                verification_status=VerificationStatus.VERIFIED,
                created_at=event.timestamp,
            )
        )
        lemmas[lemma_id] = lemma
        announcements.append((event, lemma_id, ObjectClass.LEMMA.value))

    theorem: KnowledgeObject | None = None
    proof = proven_target(history)
    if proof is not None:
        lean_code, event, step = proof
        theorem_id = theorem_entry_id(run_id)
        if step.artifact is None:
            skipped.append(theorem_id)
        else:
            theorem = knowledge.add(
                KnowledgeObject(
                    object_id=theorem_id,
                    object_class=ObjectClass.THEOREM,
                    name=_name(lean_code, theorem_id),
                    content={"verification_result_id": str(step.verification_result_id)},
                    source_id=run_id,
                    proof_artifact_id=step.artifact,
                    verification_status=VerificationStatus.VERIFIED,
                    created_at=event.timestamp,
                )
            )
            announcements.append((event, theorem_id, ObjectClass.THEOREM.value))

    unindexed: list[UUID] = []
    if artifacts is not None and statements is not None:
        for entry in [*lemmas.values(), *([theorem] if theorem else [])]:
            if not _index(events, history, artifacts, statements, entry):
                unindexed.append(entry.object_id)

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

    for lemma_id, (_, found) in derived.items():
        if lemma_id not in lemmas:
            continue
        event, _ = verified[lemma_id]
        try:
            edge = knowledge.add_edge(_derivation(run_id, event, found, version_context))
        except UnknownKnowledgeObjectError:
            # The proof was never taken in; the content of the lemma still names it.
            log.warning("origin not in the graph", extra={"object_id": str(lemma_id)})
            continue
        edges.append(edge.edge_id)
        announcements.append((event, edge.edge_id, "KnowledgeEdge"))

    _announce(events, run_id, announcements)
    return IngestReport(
        tuple(lemmas),
        tuple(edges),
        tuple(skipped),
        tuple(unindexed),
        theorem.object_id if theorem else None,
    )


def _origin(source_run_id: UUID, lemma: DerivedLemma) -> dict[str, JsonValue]:
    return {
        "source_run_id": str(source_run_id),
        "verification_result_id": str(lemma.origin_verification_result_id),
        "entry_id": str(lemma.origin_entry_id),
        "statement_hash": lemma.statement_hash,
    }


def _derivation(
    run_id: UUID, event: EventEnvelope, lemma: DerivedLemma, version_context: VersionContext
) -> KnowledgeEdge:
    """The edge from an extracted lemma to the entry whose proof it was taken from."""
    origin = lemma.origin_entry_id
    return KnowledgeEdge(
        edge_id=uuid5(_NAMESPACE, f"derived:{run_id}:{lemma.lemma_id}:{origin}"),
        relation=Relation.DERIVED_FROM,
        from_object_id=lemma.lemma_id,
        to_object_id=origin,
        source_id=run_id,
        proof_artifact_id=None,
        verification_status=VerificationStatus.OPEN,
        provenance=Provenance(
            source=SourceRef(kind=SourceKind.AGENT, identifier=EXTRACTION),
            conditions=(
                f"taken from proof with verification result {lemma.origin_verification_result_id}",
            ),
            epistemic_level=EpistemicLevel.UNRESOLVED,
            version_context=version_context,
        ),
        created_at=event.timestamp,
    )


def revoked_results(history: Sequence[EventEnvelope]) -> set[UUID]:
    """The verification results ``proof.verification.revoked`` withdrew (F-04.26)."""
    found = set()
    for event in history:
        if event.type == "proof.verification.revoked":
            payload = validate_payload(event)
            assert isinstance(payload, ProofVerificationRevoked)
            found.add(payload.verification_result_id)
    return found


def proven_target(
    history: Sequence[EventEnvelope],
) -> tuple[str, EventEnvelope, ProofStepVerified] | None:
    """The Lean target of the run and the checked step that proves it; ``None`` without one.

    The first ``proof.completed`` counts, so a later proof does not change what a re-ingestion
    writes. If its result was withdrawn, there is none: the entry ID is taken by it.
    """
    revoked = revoked_results(history)
    target: RunCreated | None = None
    completed: UUID | None = None
    checked: dict[UUID, tuple[EventEnvelope, ProofStepVerified]] = {}
    for event in history:
        payload = validate_payload(event)
        if isinstance(payload, RunCreated):
            target = target or payload
        elif isinstance(payload, ProofStepVerified):
            checked.setdefault(payload.verification_result_id, (event, payload))
        elif isinstance(payload, ProofCompleted):
            completed = completed or payload.verification_result_id
    if target is None or target.lean_code is None:
        return None  # an intake run has no target (F-22.10)
    if completed is None or completed in revoked or completed not in checked:
        return None
    return (target.lean_code, *checked[completed])


def _name(lean_code: str, object_id: UUID) -> str:
    try:
        return theorem_name(lean_code)
    except ValueError:
        return str(object_id)


def _validity(events: RunEvents, history: Sequence[EventEnvelope], lean_code: str) -> ValidityScope:
    """The domain of the entry that states ``lean_code`` in the run of ``history`` (ADR-0015).

    Raises:
        ValueError: If the recorded canonical forms of the problem contradict each other.
    """
    created = next((e for e in history if e.type == "run.created"), None)
    if created is None:
        return UNRESTRICTED
    run = validate_payload(created)
    assert isinstance(run, RunCreated)
    if run.lean_code is None:
        return UNRESTRICTED
    try:
        states_target = structure_of(lean_code) == structure_of(run.lean_code)
    except ValueError:
        return UNRESTRICTED  # nothing can be compared with a target outside the subset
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
    entry: KnowledgeObject,
) -> bool:
    assert entry.proof_artifact_id is not None  # ingested entries always have their manifest
    try:
        manifest = VerificationManifest.model_validate_json(artifacts.get(entry.proof_artifact_id))
        lean_code = manifest.target.lean_code
        statement = statement_text(lean_code)
        # Never index without a known domain: the stored one cannot be changed.
        validity = _validity(events, history, lean_code)
        statements.add_statement(entry.object_id, statement, validity)
    except Exception:
        log.warning("statement not indexed", extra={"object_id": str(entry.object_id)})
        return False
    return True


def ingest_on_end(
    events: RunEvents,
    knowledge: KnowledgeSink,
    version_context: VersionContext,
    *,
    artifacts: ArtifactStore | None = None,
    statements: StatementSink | None = None,
) -> Callable[[UUID], None]:
    """``ingest_run`` as hook for an ended run that logs instead of raising (F-10.13)."""

    def ingest(run_id: UUID) -> None:
        try:
            report = ingest_run(
                events,
                knowledge,
                run_id,
                version_context,
                artifacts=artifacts,
                statements=statements,
            )
            if report.unindexed:
                log.warning(
                    "statements not indexed",
                    extra={"run_id": str(run_id), "unindexed": len(report.unindexed)},
                )
        except Exception:
            log.exception("knowledge ingestion failed", extra={"run_id": str(run_id)})
            return
        log.info(
            "knowledge ingested",
            extra={
                "run_id": str(run_id),
                "lemmas": len(report.lemma_ids),
                "theorems": int(report.theorem_id is not None),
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
    "proven_target",
    "statement_text",
    "structure_of",
    "theorem_entry_id",
]
