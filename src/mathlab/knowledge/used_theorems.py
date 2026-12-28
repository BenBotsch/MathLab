"""Record which theorems the checked proof of an entry uses (ARCH §11.2, UI §6.3; F-10.26).

For every verified lemma or theorem of the graph without ``USES_THEOREM`` edges, the theorems are
read from the proof term of its archived, checked source (``mathlab.engines.lean_constants``),
never from a proposal or a comment. Each one gets an edge from the entry, backed by the
verification result of the entry.

A used theorem of a Lean library is a ``Theorem`` object of its own, one per name and library
version. It is ``OPEN``: the graph did not check it, only that the proof of the entry refers to
it. Retrieval leaves these objects out (``is_library_entry``).

Reading needs Lean for a while, so ``UsedTheoremRecorder.submit`` does it in a daemon thread. It
looks at the whole graph, so it also catches up what an earlier stop or failure left open. Each
entry is tried once per process. An entry whose proof uses no theorem has nothing to show for it
and is read again after a restart, which changes nothing.

With the writer in ``knowledge_ingest`` this is what writes the graph after a run. Entries of
another toolchain than the checker's are left alone: their source would be read by another Lean.
"""

import logging
import threading
from collections.abc import Callable, Sequence
from typing import Protocol
from uuid import UUID, uuid5

from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import KnowledgeUpdated
from mathlab.core.event_versions import current_version
from mathlab.core.levels import EpistemicLevel
from mathlab.core.provenance import (
    LibraryReference,
    Provenance,
    SourceKind,
    SourceRef,
    VersionContext,
)
from mathlab.core.status import VerificationStatus
from mathlab.engines.lean_check import AxiomReport, statement_source
from mathlab.engines.lean_constants import UsedTheorem
from mathlab.engines.verification_archive import VerificationManifest
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.events import EventDraft
from mathlab.storage.knowledge import (
    LIBRARY_KEY,
    KnowledgeEdge,
    KnowledgeObject,
    ObjectClass,
    Relation,
    is_library_entry,
)

log = logging.getLogger(__name__)

_NAMESPACE = UUID("0d6c6a3b-8f0a-4a57-9b0e-2f6d7c1e9a44")
"""Namespace for the deterministic IDs of library theorems, edges and events."""

_CITING = frozenset({ObjectClass.LEMMA, ObjectClass.THEOREM})

TheoremReader = Callable[[str, str, str, frozenset[str]], Sequence[UsedTheorem]]
"""Source, statement, theorem name and permitted axioms to the used theorems of imported
modules, as ``mathlab.engines.lean_constants.used_theorems``."""


class RunEvents(Protocol):
    """Reading and appending side of ``PostgresEventStore``."""

    def read(self, run_id: UUID, after_sequence: int = 0) -> list[EventEnvelope]: ...

    def append(self, draft: EventDraft) -> EventEnvelope: ...


class KnowledgeGraph(Protocol):
    """The parts of ``PostgresKnowledgeStore`` the recording needs."""

    def objects(self) -> list[KnowledgeObject]: ...

    def edges(self) -> list[KnowledgeEdge]: ...

    def get(self, object_id: UUID) -> KnowledgeObject | None: ...

    def add(self, obj: KnowledgeObject) -> KnowledgeObject: ...

    def add_edges(self, edges: Sequence[KnowledgeEdge]) -> None: ...


class UsedTheoremRecorder:
    """Writes the ``USES_THEOREM`` edges of verified entries."""

    def __init__(
        self,
        events: RunEvents,
        knowledge: KnowledgeGraph,
        artifacts: ArtifactStore,
        read_theorems: TheoremReader,
        version_context: VersionContext,
    ) -> None:
        self._events = events
        self._knowledge = knowledge
        self._artifacts = artifacts
        self._read_theorems = read_theorems
        self._versions = version_context
        self._tried: set[UUID] = set()
        self._lock = threading.Lock()
        self._wanted = False
        self._thread: threading.Thread | None = None

    def submit(self) -> None:
        """Record what is missing in a daemon thread; returns at once.

        A shutdown does not wait for it. What it leaves undone is found again at the next start.
        """
        with self._lock:
            self._wanted = True
            if self._thread is None:
                self._thread = threading.Thread(
                    target=self._work, name="used-theorems", daemon=True
                )
                self._thread.start()

    def join(self) -> None:
        """Wait until everything submitted is done."""
        with self._lock:
            thread = self._thread
        if thread is not None:
            thread.join()

    def _work(self) -> None:
        while True:
            with self._lock:
                if not self._wanted:
                    self._thread = None
                    return
                self._wanted = False
            try:
                self.record_missing()
            except Exception:
                log.exception("used theorems not recorded")

    def record_missing(self) -> int:
        """Record the theorems of every verified entry that lacks them; returns the edges written.

        A failing entry is logged and does not stop the others. If no sandbox can be started,
        the pass ends and the next one tries the remaining entries.
        """
        recorded: dict[UUID, list[KnowledgeEdge]] = {}
        for edge in self._knowledge.edges():
            if edge.relation is Relation.USES_THEOREM:
                recorded.setdefault(edge.from_object_id, []).append(edge)
        written = 0
        for entry in self._knowledge.objects():
            if (
                entry.object_class not in _CITING
                or entry.verification_status is not VerificationStatus.VERIFIED
                or is_library_entry(entry)
                or entry.object_id in self._tried
            ):
                continue
            if entry.object_id in recorded:
                # A stop between the edges and their events would lose the events for good.
                try:
                    self._announce(entry, recorded[entry.object_id])
                    self._tried.add(entry.object_id)
                except Exception:
                    log.exception(
                        "used theorems not announced", extra={"object_id": str(entry.object_id)}
                    )
                continue
            try:
                written += self._record(entry)
            except FileNotFoundError:
                log.warning("used theorems not recorded, no sandbox", exc_info=True)
                break
            except Exception:
                log.exception(
                    "used theorems not recorded", extra={"object_id": str(entry.object_id)}
                )
            self._tried.add(entry.object_id)
        return written

    def _record(self, entry: KnowledgeObject) -> int:
        assert entry.proof_artifact_id is not None  # VERIFIED entries always have one
        manifest = VerificationManifest.model_validate_json(
            self._artifacts.get(entry.proof_artifact_id)
        )
        if manifest.target.toolchain != self._versions.toolchain or manifest.axiom_report is None:
            return 0
        source = self._artifacts.get(manifest.source).decode("utf-8")
        checked = AxiomReport.model_validate_json(self._artifacts.get(manifest.axiom_report))
        found = self._read_theorems(
            source,
            statement_source(manifest.target, checked.theorem),
            checked.theorem,
            manifest.policy.allowed,
        )
        edges = [self._edge(entry, manifest, used) for used in found]
        if edges:
            self._knowledge.add_edges(edges)
            self._announce(entry, edges)
        return len(edges)

    def _edge(
        self, entry: KnowledgeObject, manifest: VerificationManifest, used: UsedTheorem
    ) -> KnowledgeEdge:
        """Store the object of ``used`` if it is new and return the edge of ``entry`` to it."""
        library = used.module.split(".")[0]
        # Core libraries ship with the toolchain.
        version = self._versions.library_versions.get(library, self._versions.toolchain)
        object_id = uuid5(
            _NAMESPACE, f"theorem:{self._versions.toolchain}:{library}@{version}:{used.name}"
        )
        if self._knowledge.get(object_id) is None:
            self._knowledge.add(
                KnowledgeObject(
                    object_id=object_id,
                    object_class=ObjectClass.THEOREM,
                    name=used.name,
                    content={
                        LIBRARY_KEY: library,
                        "library_version": version,
                        "module": used.module,
                        "toolchain": self._versions.toolchain,
                    },
                    source_id=uuid5(_NAMESPACE, f"library:{library}@{version}"),
                    proof_artifact_id=None,
                    verification_status=VerificationStatus.OPEN,
                    created_at=entry.created_at,
                )
            )
        return KnowledgeEdge(
            edge_id=uuid5(_NAMESPACE, f"uses:{entry.object_id}:{object_id}"),
            relation=Relation.USES_THEOREM,
            from_object_id=entry.object_id,
            to_object_id=object_id,
            source_id=entry.source_id,
            proof_artifact_id=entry.proof_artifact_id,
            verification_status=VerificationStatus.VERIFIED,
            provenance=Provenance(
                source=SourceRef(
                    kind=SourceKind.VERIFIER, identifier=str(manifest.verification_result_id)
                ),
                epistemic_level=EpistemicLevel.FORMALLY_VERIFIED,
                verification_result_id=manifest.verification_result_id,
                artifact=entry.proof_artifact_id,
                version_context=self._versions,
                library_references=(
                    LibraryReference(library=library, library_version=version, name=used.name),
                ),
            ),
            created_at=entry.created_at,
        )

    def _announce(self, entry: KnowledgeObject, edges: Sequence[KnowledgeEdge]) -> None:
        """``knowledge.updated`` for the edges, in the run that added the entry.

        The library objects are not announced: an announced ``Theorem`` means the proven target
        of the run (``mathlab.api.run_recovery``).
        """
        run_id = entry.source_id
        cause = next(
            (
                e
                for e in self._events.read(run_id)
                if e.type == "knowledge.updated" and e.payload["entity_id"] == str(entry.object_id)
            ),
            None,
        )
        if cause is None:
            return
        for edge in edges:
            self._events.append(
                EventDraft(
                    event_id=uuid5(_NAMESPACE, f"knowledge.updated:{run_id}:{edge.edge_id}"),
                    timestamp=cause.timestamp,
                    type="knowledge.updated",
                    schema_version=current_version("knowledge.updated"),
                    run_id=run_id,
                    trace_id=cause.trace_id,
                    problem_id=cause.problem_id,
                    parent_event_id=cause.event_id,
                    payload=KnowledgeUpdated(
                        entity_id=edge.edge_id, entity_type="KnowledgeEdge", entity_version=1
                    ).model_dump(mode="json"),
                )
            )


__all__ = ["KnowledgeGraph", "RunEvents", "TheoremReader", "UsedTheoremRecorder"]
