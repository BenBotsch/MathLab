"""Versioned proof report of a run (ARCH §7.4 step 6, UI §13.4; F-13.04).

``build_content`` collects what the event log, the problem register and the verification archive
say about a run with a checked proof: the problem as submitted, the formal target, definitions and
methods, the verification with its axiom report, the derivation, lemmas, simulations and symbolic
results, sources, and every attempt with its result and run time. With an ``explainer`` each
derivation is also explained in natural language (F-13.12): the Explanation Agent writes the
missing texts, ``explanation.created`` records them, and the report shows the latest one per depth
with the reference or "not proven" mark of every paragraph (ADR-0017). ``pending`` names what a
version lacks, diagrams included, so a reader sees the gap.

``create_report`` stores the report as a JSON artifact and appends ``report.created``, which names
version, artifact and predecessor. Neither is ever changed: new content is a new version, equal
content creates none.

The report proves nothing. Its ``VERIFIED`` is the ``proof.completed`` the
verification backend wrote. The archive is read next to it, and ``archive_confirms`` says whether
the archived check still shows an accepted proof of the run's own target. If an artifact is missing
or Lean cannot repeat the elaboration, the report is created anyway and says so in ``notes``.

The derivation needs Lean for about 40 s per proof. ``ReportWriter`` therefore works in a thread of
its own, one report at a time. A report the last shutdown interrupted, and one that lacks its
derivation or a later accepted proof, is caught up at the next start by ``runs_to_report``.
"""

import logging
import queue
import threading
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import Future
from datetime import UTC, datetime
from functools import partial
from typing import Any, Literal, Protocol
from uuid import UUID, uuid5

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from mathlab.agents.explanation_agent import DEPTHS, Explanation, load_explanation
from mathlab.attempts import ProofAttemptRecord, rebuild_attempts
from mathlab.core.epistemic import is_complete
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    AttemptAlternative,
    ExplanationCreated,
    LemmaDiscovered,
    LemmaVerified,
    ProblemCreated,
    ProofCompleted,
    ProofStepProposed,
    ProofStepVerified,
    ProofVerificationRevoked,
    ReportCreated,
    RunCompleted,
    RunCreated,
    SimulationRunCompleted,
    StatementFidelityReviewed,
    StrategySelected,
    SymbolicCalculationCompleted,
    validate_payload,
)
from mathlab.core.event_versions import current_version
from mathlab.core.primitives import ArtifactRef
from mathlab.core.provenance import LibraryReference, SourceRef
from mathlab.core.revocation import REVOKED_TYPE, effective_events, revoked_results
from mathlab.core.status import VerificationStatus
from mathlab.engines.lean_check import AxiomReport, IndependentCheckReport, RecheckReport
from mathlab.engines.verification_archive import (
    JSON_MEDIA_TYPE,
    ArchiveError,
    VerificationManifest,
    archived_result,
    load_manifest,
)
from mathlab.knowledge.knowledge_ingest import RunEvents
from mathlab.post_run import alternative
from mathlab.proofs.proof_steps import ProofSteps, StepRunner, extract_steps, run_extraction
from mathlab.run_metrics import RunMetrics, rebuild_run_metrics
from mathlab.storage.artifacts import ArtifactError, ArtifactStore
from mathlab.storage.events import EventDraft

log = logging.getLogger(__name__)

CREATED = "report.created"
EXPLAINED = "explanation.created"
PROOF_COMPLETED = "proof.completed"
REPORT_SCHEME_VERSION = 1
_NAMESPACE = UUID("5d0f3c9a-7e1b-4c62-8a35-1f9b6e2d4c70")
"""Namespace for the deterministic IDs of reports and their events."""

NO_TOTAL_SCORE = (
    "Correctness, length, cost and method are separate dimensions without a total score. "
    "Length is no criterion of truth."
)


class _Part(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ProblemSection(_Part):
    """The problem as submitted."""

    problem_id: UUID | None
    title: str | None
    mode: str | None
    """Operating mode of the run."""
    input_format: str | None = None
    original: ArtifactRef | None = None
    original_text: str | None = None
    """Content of ``original``, unchanged."""
    informal_statement: str | None = None


class TargetSection(_Part):
    """The confirmed formal target the run worked on."""

    statement_id: UUID
    statement_hash: str
    lean_code: str
    latex: str | None = None
    fidelity_reviews: tuple[StatementFidelityReviewed, ...] = ()
    """Reviews of exactly this statement against the original."""


class VerificationSection(_Part):
    """The archived check of one proof."""

    status: VerificationStatus
    """As recorded by the verification backend; the report never sets it."""
    archive_confirms: bool | None
    """Whether the archive shows an accepted proof of the target; ``None`` if it is unreadable."""
    archive: ArtifactRef | None
    checker: str | None = None
    checker_version: str | None = None
    toolchain: str | None = None
    environment_fingerprint: str | None = None
    axioms: AxiomReport | None = None
    recheck: RecheckReport | None = None
    independent_check: IndependentCheckReport | None = None


type Explainer = Callable[
    [UUID, str, ProofSteps, Sequence[ExplanationCreated], Callable[[EventEnvelope], None]], None
]
"""Takes problem, natural statement, derivation and earlier explanations of the proof, and a
function that records each event of writing the explanations in the run as it happens."""


class ProofSection(_Part):
    """One checked proof of the target."""

    attempt_id: UUID
    verification_result_id: UUID
    verification: VerificationSection
    proof_code: str | None = None
    derivation: ProofSteps | None = None
    """Formal steps with goals, hypotheses and premises, plus the definitions used (F-13.01)."""
    explanations: tuple[Explanation, ...] = ()
    """The readable derivation, latest version per depth. No wording in it was checked."""


class LemmaSection(_Part):
    lemma_id: UUID
    name: str
    status: VerificationStatus
    verification_result_id: UUID | None = None
    archive: ArtifactRef | None = None
    statement: str | None = None
    proof_code: str | None = None


class AttemptSection(_Part):
    """One attempt with its origin, result and run time."""

    comparison: AttemptAlternative
    parent_attempt_id: UUID | None
    agent_id: str
    agent_version: str | None
    model_name: str | None
    model_version: str | None
    failure_code: str | None
    stop_reason: str | None


class ReportContent(_Part):
    """Everything a report says; two versions differ only if this differs."""

    final_status: str | None
    problem: ProblemSection
    target: TargetSection | None
    """``None`` for runs from before ``run.created`` (F-14.18)."""
    methods: tuple[StrategySelected, ...]
    """Selected methods with reason and rejected alternatives."""
    proofs: tuple[ProofSection, ...] = Field(min_length=1)
    lemmas: tuple[LemmaSection, ...]
    simulations: tuple[SimulationRunCompleted, ...]
    """Evidence of the class ``EXPERIMENTAL``, no proof."""
    symbolic_results: tuple[SymbolicCalculationCompleted, ...]
    """Evidence of the level ``SYMBOLICALLY_DERIVED``, no proof."""
    sources: tuple[SourceRef, ...]
    library_references: tuple[LibraryReference, ...]
    """Sources and library theorems the steps of the proving attempts name."""
    attempts: tuple[AttemptSection, ...]
    comparison_note: str = NO_TOTAL_SCORE
    metrics: RunMetrics
    pending: tuple[Literal["EXPLANATIONS", "DIAGRAMS"], ...] = ("EXPLANATIONS", "DIAGRAMS")
    """Contents of UI §13.4 that this version does not have."""
    notes: tuple[str, ...] = ()
    """What could not be read when the report was created."""


class ProofReport(_Part):
    """One immutable version of the report of a run."""

    scheme: int = REPORT_SCHEME_VERSION
    report_id: UUID
    run_id: UUID
    version: int = Field(ge=1)
    previous_report_id: UUID | None
    sequence: int = Field(ge=1)
    """Last event of the run the report covers."""
    created_at: AwareDatetime
    content: ReportContent


class EventReader(Protocol):
    def read(self, run_id: UUID, after_sequence: int = 0) -> list[EventEnvelope]: ...

    def run_ids(self) -> list[UUID]: ...


def _of[T](payloads: Iterable[object], kind: type[T]) -> list[T]:
    return [p for p in payloads if isinstance(p, kind)]


def _unique[T](items: Iterable[T]) -> tuple[T, ...]:
    found: list[T] = []
    for item in items:
        if item not in found:
            found.append(item)
    return tuple(found)


def _problem(
    created: RunCreated | None,
    problem: ProblemCreated | None,
    artifacts: ArtifactStore,
    notes: list[str],
) -> ProblemSection:
    text = None
    if problem is not None and problem.original is not None:
        try:
            text = artifacts.get(problem.original).decode("utf-8")
        except (ArtifactError, UnicodeDecodeError) as error:
            notes.append(f"original problem input unreadable: {type(error).__name__}")
    return ProblemSection(
        problem_id=created.problem_id if created else problem.problem_id if problem else None,
        title=problem.title if problem else created.title if created else None,
        mode=None if created is None else created.mode.value,
        input_format=None if problem is None else problem.input_format,
        original=None if problem is None else problem.original,
        original_text=text,
        informal_statement=(problem.informal_statement if problem else None)
        or (created.natural_statement if created else None),
    )


def _check(manifest: VerificationManifest, artifacts: ArtifactStore) -> dict[str, Any]:
    def read[M: BaseModel](ref: ArtifactRef | None, model: type[M]) -> M | None:
        return None if ref is None else model.model_validate_json(artifacts.get(ref))

    return {
        "checker": manifest.checker,
        "checker_version": manifest.checker_version,
        "toolchain": manifest.toolchain,
        "environment_fingerprint": manifest.environment_fingerprint,
        "axioms": read(manifest.axiom_report, AxiomReport),
        "recheck": read(manifest.recheck, RecheckReport),
        "independent_check": read(manifest.independent_check, IndependentCheckReport),
    }


def _proof(
    completed: ProofCompleted,
    archive: ArtifactRef | None,
    target_hash: str | None,
    artifacts: ArtifactStore,
    runner: StepRunner,
    checked_at: datetime,
    notes: list[str],
) -> ProofSection:
    result_id = completed.verification_result_id

    def section(
        confirms: bool | None, code: str | None = None, check: dict[str, Any] | None = None
    ) -> ProofSection:
        return ProofSection(
            attempt_id=completed.attempt_id,
            verification_result_id=result_id,
            proof_code=code,
            verification=VerificationSection(
                status=VerificationStatus.VERIFIED,
                archive_confirms=confirms,
                archive=archive,
                **(check or {}),
            ),
        )

    if archive is None:
        notes.append(f"proof {result_id}: the run names no archive")
        return section(None)
    try:
        result = archived_result(artifacts, archive, created_at=checked_at)
        if result.id != result_id:
            raise ArchiveError("manifest belongs to another verification result")
        manifest = load_manifest(artifacts, result)
        check = _check(manifest, artifacts)
    except (ArtifactError, ArchiveError, ValueError) as error:
        notes.append(f"proof {result_id}: archive unreadable ({type(error).__name__})")
        return section(None)
    if target_hash is not None and manifest.statement_hash != target_hash:
        notes.append(f"proof {result_id}: the archive holds a proof of another statement")
        return section(False)
    if not is_complete(result):
        notes.append(f"proof {result_id}: the archived check accepts no proof")
        return section(False, manifest.proof_code, check)
    found = section(True, manifest.proof_code, check)
    try:
        derivation = extract_steps(artifacts, result, runner=runner)
    except Exception as error:  # Docker missing, limits exceeded: the rest is still worth keeping
        log.warning("report without derivation", exc_info=True)
        notes.append(f"proof {result_id}: no derivation ({type(error).__name__})")
        return found
    return found.model_copy(update={"derivation": derivation})


def _lemmas(
    payloads: Sequence[object], artifacts: ArtifactStore, notes: list[str]
) -> tuple[LemmaSection, ...]:
    names = {p.lemma_id: p.name for p in _of(payloads, LemmaDiscovered)}
    verified = {p.lemma_id: p for p in _of(payloads, LemmaVerified)}
    found = []
    for lemma_id in dict.fromkeys([*names, *verified]):
        name, proof = names.get(lemma_id, str(lemma_id)), verified.get(lemma_id)
        if proof is None:
            found.append(LemmaSection(lemma_id=lemma_id, name=name, status=VerificationStatus.OPEN))
            continue
        manifest = None
        if proof.artifact is not None:
            try:
                manifest = VerificationManifest.model_validate_json(artifacts.get(proof.artifact))
            except (ArtifactError, ValueError) as error:
                notes.append(f"lemma {lemma_id}: archive unreadable ({type(error).__name__})")
        found.append(
            LemmaSection(
                lemma_id=lemma_id,
                name=name,
                status=VerificationStatus.VERIFIED,
                verification_result_id=proof.verification_result_id,
                archive=proof.artifact,
                statement=None if manifest is None else manifest.target.lean_code,
                proof_code=None if manifest is None else manifest.proof_code,
            )
        )
    return tuple(found)


def _attempt(record: ProofAttemptRecord) -> AttemptSection:
    return AttemptSection(
        comparison=alternative(record),
        parent_attempt_id=record.parent_attempt_id,
        agent_id=record.agent.id,
        agent_version=record.agent.version,
        model_name=record.model.name,
        model_version=record.model.version,
        failure_code=record.verification.failure_code,
        stop_reason=None if record.outcome is None else record.outcome.stop_reason,
    )


def build_content(
    history: Sequence[EventEnvelope],
    problems: Iterable[EventEnvelope],
    artifacts: ArtifactStore,
    *,
    runner: StepRunner = run_extraction,
) -> ReportContent | None:
    """The report of the run ``history`` belongs to; ``None`` without a checked proof.

    Args:
        history: All events of one run.
        problems: The register of imported problems; golden runs have no entry there.
        artifacts: Store with the originals and the verification archive.
        runner: Runs Lean for the derivation.
    """
    history = effective_events(history)
    payloads = [validate_payload(e) for e in history]
    proofs: dict[UUID, tuple[ProofCompleted, datetime]] = {}
    for event, payload in zip(history, payloads, strict=True):
        if isinstance(payload, ProofCompleted):
            proofs.setdefault(payload.verification_result_id, (payload, event.timestamp))
    if not proofs:
        return None
    run_id = history[0].run_id
    notes: list[str] = []
    created = next(iter(_of(payloads, RunCreated)), None)
    known = [*payloads, *(validate_payload(e) for e in problems)]
    problem_id = created.problem_id if created else history[0].problem_id
    problem = next((p for p in _of(known, ProblemCreated) if p.problem_id == problem_id), None)
    archives = {
        p.verification_result_id: p.artifact
        for p in payloads
        if isinstance(p, ProofStepVerified) and p.artifact is not None
    }
    target = None
    if (
        created is not None
        and created.statement_id is not None
        and created.statement_hash is not None
        and created.lean_code is not None
    ):
        target = TargetSection(
            statement_id=created.statement_id,
            statement_hash=created.statement_hash,
            lean_code=created.lean_code,
            latex=created.latex,
            fidelity_reviews=tuple(
                r
                for r in _of(known, StatementFidelityReviewed)
                if r.statement_hash == created.statement_hash
            ),
        )
    proving = {p.attempt_id for p, _ in proofs.values()}
    steps = [p for p in _of(payloads, ProofStepProposed) if p.attempt_id in proving]
    ends = _of(payloads, RunCompleted)
    return ReportContent(
        final_status=ends[-1].final_status.value if ends else None,
        problem=_problem(created, problem, artifacts, notes),
        target=target,
        methods=tuple(_of(payloads, StrategySelected)),
        proofs=tuple(
            _proof(
                completed,
                archives.get(result_id),
                None if created is None else created.statement_hash,
                artifacts,
                runner,
                checked_at,
                notes,
            )
            for result_id, (completed, checked_at) in proofs.items()
        ),
        lemmas=_lemmas(payloads, artifacts, notes),
        simulations=tuple(_of(payloads, SimulationRunCompleted)),
        symbolic_results=tuple(_of(payloads, SymbolicCalculationCompleted)),
        sources=_unique(s for step in steps for s in step.sources),
        library_references=_unique(r for step in steps for r in step.library_references),
        attempts=tuple(_attempt(a) for a in rebuild_attempts(history).state().values()),
        metrics=rebuild_run_metrics(history).get(run_id) or RunMetrics(),
        notes=tuple(notes),
    )


def _explained(history: Iterable[EventEnvelope], result_id: UUID) -> list[ExplanationCreated]:
    found = []
    for event in history:
        if event.type == EXPLAINED:
            payload = validate_payload(event)
            assert isinstance(payload, ExplanationCreated)
            if payload.verification_result_id == result_id:
                found.append(payload)
    return found


def _record(
    events: RunEvents,
    cause: EventEnvelope,
    appended: list[EventEnvelope],
    event: EventEnvelope,
) -> None:
    """Append ``event`` of the helper run to the run of ``cause``."""
    draft = EventDraft(**event.model_dump(exclude={"sequence"}))
    moved = {
        "run_id": cause.run_id,
        "trace_id": cause.trace_id,
        "problem_id": cause.problem_id,
        "parent_event_id": cause.event_id,
    }
    appended.append(events.append(draft.model_copy(update=moved)))


def _without_metrics(content: ReportContent) -> ReportContent:
    return content.model_copy(update={"metrics": RunMetrics()})


def _explain(
    events: RunEvents,
    artifacts: ArtifactStore,
    run_id: UUID,
    content: ReportContent,
    explainer: Explainer,
) -> list[EventEnvelope]:
    """Write the explanations the derivations of ``content`` still lack.

    Returns:
        The events appended to the run, usage of the model calls included.
    """
    appended: list[EventEnvelope] = []
    statement = content.problem.informal_statement or (
        None if content.target is None else content.target.lean_code
    )
    for proof in content.proofs:
        problem_id = content.problem.problem_id
        if proof.derivation is None or statement is None or problem_id is None:
            continue
        history = events.read(run_id)
        earlier = _explained(history, proof.verification_result_id)
        if {p.depth for p in earlier} >= set(DEPTHS):
            continue
        cause = history[-1]
        record = partial(_record, events, cause, appended)
        try:
            explainer(problem_id, statement, proof.derivation, tuple(earlier), record)
        except Exception:  # no model, limits exceeded: the rest is still worth keeping
            log.warning("report without explanation", exc_info=True)
    return appended


def _with_explanations(
    content: ReportContent, history: Sequence[EventEnvelope], artifacts: ArtifactStore
) -> ReportContent:
    proofs, notes = [], list(content.notes)
    for proof in content.proofs:
        latest: dict[str, ExplanationCreated] = {}
        for payload in _explained(history, proof.verification_result_id):
            if payload.depth not in latest or payload.version > latest[payload.depth].version:
                latest[payload.depth] = payload
        found = []
        for depth in DEPTHS:
            if depth not in latest:
                continue
            try:
                found.append(load_explanation(artifacts, latest[depth]))
            except (ArtifactError, ValueError) as error:
                notes.append(
                    f"proof {proof.verification_result_id}: explanation unreadable "
                    f"({type(error).__name__})"
                )
        proofs.append(proof.model_copy(update={"explanations": tuple(found)}))
    pending = content.pending
    if all(len(p.explanations) == len(DEPTHS) for p in proofs):
        pending = tuple(p for p in pending if p != "EXPLANATIONS")
    return content.model_copy(
        update={"proofs": tuple(proofs), "pending": pending, "notes": tuple(notes)}
    )


def created_reports(history: Iterable[EventEnvelope]) -> list[tuple[EventEnvelope, ReportCreated]]:
    """The reports of a run with their events, oldest first."""
    found = []
    for event in history:
        if event.type == CREATED:
            payload = validate_payload(event)
            assert isinstance(payload, ReportCreated)
            found.append((event, payload))
    return found


def load_report(artifacts: ArtifactStore, created: ReportCreated) -> ProofReport:
    """The stored report of a ``report.created`` event.

    Raises:
        ArtifactNotFoundError, ArtifactIntegrityError: From the store.
    """
    return ProofReport.model_validate_json(artifacts.get(created.artifact))


def without_withdrawn(report: ProofReport, history: Sequence[EventEnvelope]) -> ProofReport:
    """``report`` as it reads after later withdrawals (F-04.29).

    The stored version stays as written. A withdrawn proof, lemma or attempt reads as
    ``REJECTED``, so neither a view nor an export calls it verified, and a note says why.

    Args:
        report: A stored version.
        history: All events of its run, the withdrawals included.
    """
    reasons = {}
    for event in history:
        if event.type == REVOKED_TYPE:
            payload = validate_payload(event)
            assert isinstance(payload, ProofVerificationRevoked)
            reasons[payload.verification_result_id] = payload.reason
    content = report.content
    named = {p.verification_result_id for p in content.proofs}
    named |= {x.verification_result_id for x in content.lemmas if x.verification_result_id}
    withdrawn = named & reasons.keys()
    if not withdrawn:
        return report
    rejected = VerificationStatus.REJECTED
    attempts = {p.attempt_id for p in content.proofs if p.verification_result_id in withdrawn}
    proofs = tuple(
        p.model_copy(
            update={
                "verification": p.verification.model_copy(
                    update={"status": rejected, "archive_confirms": False}
                )
            }
        )
        if p.verification_result_id in withdrawn
        else p
        for p in content.proofs
    )
    attempts -= {p.attempt_id for p in proofs if p.verification.status is not rejected}
    # The events of this version end with its ``report.created``.
    cut = next(
        (e.sequence for e, c in created_reports(history) if c.report_id == report.report_id),
        report.sequence,
    )
    known = [e for e in effective_events(history) if e.sequence <= cut]
    changed = content.model_copy(
        update={
            "proofs": proofs,
            "lemmas": tuple(
                lemma.model_copy(update={"status": rejected})
                if lemma.verification_result_id in withdrawn
                else lemma
                for lemma in content.lemmas
            ),
            "attempts": tuple(
                a.model_copy(
                    update={
                        "comparison": a.comparison.model_copy(
                            update={"verification_status": rejected}
                        )
                    }
                )
                if a.comparison.attempt_id in attempts
                else a
                for a in content.attempts
            ),
            "metrics": rebuild_run_metrics(known).get(report.run_id) or RunMetrics(),
            "notes": (
                *content.notes,
                *(
                    f"Verification result {result_id} was withdrawn: {reasons[result_id]}"
                    for result_id in sorted(withdrawn, key=str)
                ),
            ),
        }
    )
    return report.model_copy(update={"content": changed})


def create_report(
    events: RunEvents,
    artifacts: ArtifactStore,
    run_id: UUID,
    *,
    problem_stream: UUID,
    runner: StepRunner = run_extraction,
    explainer: Explainer | None = None,
    retry_explanations: bool = False,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> ProofReport | None:
    """Create the next report version of ``run_id``.

    Args:
        retry_explanations: Ask ``explainer`` for missing explanations even if the report says
            nothing else new; for a report a person asked for (F-22.11).

    Returns:
        The new report; ``None`` if the run has no checked proof or the latest version already
        has the same content.
    """
    history = events.read(run_id)
    content = build_content(history, events.read(problem_stream), artifacts, runner=runner)
    if content is None:
        return None
    covered = history[-1].sequence  # what arrives while the model writes is not covered
    previous = [created for _, created in created_reports(history)]
    latest: ReportContent | None = None
    if previous:
        try:
            latest = load_report(artifacts, previous[-1]).content
        except (ArtifactError, ValueError):
            log.warning("latest report of run %s unreadable, creating a new version", run_id)
    current = _with_explanations(content, history, artifacts)
    # A report that would say nothing new asks no model: otherwise every start would pay again
    # for the failed explanations of a run that stays due.
    if explainer is not None and (
        retry_explanations
        or latest is None
        or _without_metrics(current) != _without_metrics(latest)
    ):
        appended = _explain(events, artifacts, run_id, content, explainer)
        own = {e.event_id for e in appended}
        history = events.read(run_id)
        for event in (e for e in history if e.sequence > covered):
            if event.event_id not in own:
                break
            covered = event.sequence
        history = [e for e in history if e.sequence <= covered or e.event_id in own]
        metrics = rebuild_run_metrics(history).get(run_id) or RunMetrics()
        current = _with_explanations(
            content.model_copy(update={"metrics": metrics}), history, artifacts
        )
    content = current
    if latest == content:
        return None
    version = len(previous) + 1
    cause = history[-1]
    report = ProofReport(
        report_id=uuid5(_NAMESPACE, f"report:{run_id}:{version}"),
        run_id=run_id,
        version=version,
        previous_report_id=previous[-1].report_id if previous else None,
        sequence=covered,
        created_at=clock(),
        content=content,
    )
    artifact = artifacts.put(report.model_dump_json(indent=2).encode("utf-8"), JSON_MEDIA_TYPE)
    events.append(
        EventDraft(
            event_id=uuid5(_NAMESPACE, f"{CREATED}:{run_id}:{version}"),
            timestamp=report.created_at,
            type=CREATED,
            schema_version=current_version(CREATED),
            run_id=run_id,
            trace_id=cause.trace_id,
            problem_id=cause.problem_id,
            parent_event_id=cause.event_id,
            payload=ReportCreated(
                report_id=report.report_id,
                version=version,
                artifact=artifact,
                previous_report_id=report.previous_report_id,
                covered_sequence=report.sequence,
                verification_result_ids=tuple(p.verification_result_id for p in content.proofs),
                complete=all(p.derivation is not None for p in content.proofs),
            ).model_dump(mode="json"),
        )
    )
    return report


def runs_to_report(events: EventReader) -> list[UUID]:
    """Ended runs with a checked proof whose report is missing or lacks something.

    A report lacks something without its derivation, when it shows a withdrawn result, or when
    the run got another accepted proof after it, as a proposal to an ended run does (F-13.13).

    Missing explanations alone do not make a run due: every start would pay for the same
    failing model call again.
    """
    due = []
    for run_id in events.run_ids():
        stored = events.read(run_id)
        revoked = revoked_results(stored)
        history = effective_events(stored)
        if not {PROOF_COMPLETED, "run.completed"} <= {e.type for e in history}:
            continue
        reports = created_reports(history)
        latest = reports[-1][1] if reports else None
        proven = {
            UUID(str(e.payload["verification_result_id"]))
            for e in history
            if e.type == PROOF_COMPLETED
        }
        if (
            latest is None
            or not latest.complete
            or proven - set(latest.verification_result_ids)
            or revoked & set(latest.verification_result_ids)
        ):
            due.append(run_id)
    return due


class ReportWriter:
    """Creates reports one after the other in a daemon thread; failures are logged.

    A shutdown does not wait for it. What it leaves undone is due again at the next start.
    """

    def __init__(self, create: Callable[[UUID], ProofReport | None]) -> None:
        self._create = create
        self._queue: queue.Queue[Callable[[], None]] = queue.Queue()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def submit(self, run_id: UUID) -> None:
        """Queue ``run_id``; returns at once."""
        self._put(partial(self._submitted, run_id))

    def run[T](self, job: Callable[[], T]) -> Future[T]:
        """Queue ``job``, which creates a report itself, and return its future result.

        A job whose future is cancelled before its turn is skipped.
        """
        future: Future[T] = Future()

        def work() -> None:
            if not future.set_running_or_notify_cancel():
                return
            try:
                result = job()
            except BaseException as error:
                future.set_exception(error)
            else:
                future.set_result(result)

        self._put(work)
        return future

    def _put(self, job: Callable[[], None]) -> None:
        self._queue.put(job)
        with self._lock:
            if self._thread is None:
                self._thread = threading.Thread(target=self._work, name="proof-report", daemon=True)
                self._thread.start()

    def join(self) -> None:
        """Wait until every submitted run is done."""
        self._queue.join()

    def _work(self) -> None:
        while True:
            job = self._queue.get()
            try:
                job()
            finally:
                self._queue.task_done()

    def _submitted(self, run_id: UUID) -> None:
        try:
            report = self._create(run_id)
            if report is not None:
                log.info("report %d of run %s created", report.version, run_id)
        except Exception:
            log.exception("proof report failed", extra={"run_id": str(run_id)})


__all__ = [
    "CREATED",
    "ProofReport",
    "ReportContent",
    "ReportWriter",
    "build_content",
    "create_report",
    "created_reports",
    "load_report",
    "runs_to_report",
]
