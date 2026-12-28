"""Recheck stored ``VERIFIED`` results with today's recheck and withdraw rejected ones (F-04.26).

Results recorded before F-04.25 may rest on a forged run. ``reverify`` collects every verification
result the event log calls verified, repeats the recheck on the archived source and names each one
that does not pass. Only with ``apply`` it withdraws the rejected ones: it appends
``proof.verification.revoked`` to every run that names the result and quarantines the knowledge
entries resting on its archive. No stored event is changed.

A result is withdrawn only on a verdict about the proof itself: the checking step names a fault of
the module (another theorem, a forbidden axiom, a malformed module, a kernel error), or the run of
the proof ends successfully without writing a module. Everything else is reported as
``UNDECIDED`` and left as it is, also a proof that no longer compiles, as a changed library causes
that too.
"""

import argparse
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from enum import Enum
from typing import Protocol
from uuid import UUID, uuid4, uuid5

import psycopg
from pydantic import BaseModel, ConfigDict

from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    CounterexampleChecked,
    HypothesisLevelChanged,
    LemmaVerified,
    ProofCompleted,
    ProofStepVerified,
    ProofVerificationRevoked,
    SymbolicReconstructionCompleted,
    validate_payload,
)
from mathlab.core.event_versions import current_version
from mathlab.core.levels import EpistemicLevel
from mathlab.core.primitives import ArtifactRef
from mathlab.core.settings import process_environment
from mathlab.engines.lean_check import (
    TOOLCHAIN,
    AxiomPolicy,
    AxiomReport,
    RecheckReport,
    run_recheck,
    statement_source,
    theorem_name,
)
from mathlab.engines.obligations import MAX_MESSAGE_CHARS
from mathlab.engines.sandbox import SandboxLimits
from mathlab.engines.verification_archive import (
    JSON_MEDIA_TYPE,
    RecheckRunner,
    VerificationManifest,
)
from mathlab.storage.artifacts import ArtifactError, ArtifactStore, FileSystemArtifactStore
from mathlab.storage.events import (
    EventDraft,
    EventIdConflictError,
    PostgresEventStore,
    database_url,
)
from mathlab.storage.knowledge import PostgresKnowledgeStore

REVOKED = "proof.verification.revoked"
_NAMESPACE = UUID("8b1f6f0e-2c57-4f0a-9d38-6a4c1e7b5a21")
"""Namespace for the deterministic IDs of the withdrawal events."""
_NO_PROOF_MODULE = "lean wrote no module for the proof"
_NO_STATEMENT_MODULE = "lean wrote no module for the statement"
_VERDICTS = re.compile(
    r"^uncaught exception: (malformed module: |unknown theorem |the proof uses the axiom "
    r"|.+ differs from the statement$|leanchecker rejects the module: (?s:.)*\(kernel\))",
    re.MULTILINE,
)
"""The faults of a module the checking step of ``lean_module`` names."""
_EXHAUSTED = ("out of memory", "excessive memory", "PANIC", "deep recursion", "timeout", "overflow")
"""Words of a checker that gave up; then its output is no verdict."""


class EventLog(Protocol):
    def read(self, run_id: UUID, after_sequence: int = 0) -> list[EventEnvelope]: ...

    def run_ids(self) -> list[UUID]: ...

    def append(self, draft: EventDraft) -> EventEnvelope: ...


class Withdrawable(Protocol):
    def withdraw(self, artifact: ArtifactRef) -> int: ...


class Verdict(Enum):
    """What today's recheck says about a stored result."""

    CONFIRMED = "CONFIRMED"
    REJECTED = "REJECTED"
    UNDECIDED = "UNDECIDED"


class StoredResult(BaseModel):
    """One verification result the event log calls verified."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    verification_result_id: UUID
    artifact: ArtifactRef | None
    """Archive manifest; ``None`` if no event of the result names it."""
    events: tuple[EventEnvelope, ...]
    """The first event of each run that calls the result verified."""
    revoked_in: frozenset[UUID]
    """Runs that already withdrew it."""
    revocation: ProofVerificationRevoked | None = None
    """What those runs recorded."""


class Finding(BaseModel):
    """Verdict on one stored result."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    verification_result_id: UUID
    run_ids: tuple[UUID, ...]
    verdict: Verdict
    reason: str = ""
    withdrawn: bool = False
    """``proof.verification.revoked`` is recorded in every run that names the result."""
    unchecked: bool = False
    """No sandbox could be started, so nothing was checked."""


def _claim(payload: object) -> tuple[UUID, ArtifactRef | None] | None:
    """Result and archive the payload calls verified; ``None`` if it claims none."""
    match payload:
        case ProofStepVerified() | LemmaVerified():
            return payload.verification_result_id, payload.artifact
        case CounterexampleChecked(verification_status="VERIFIED"):
            return payload.verification_result_id, payload.artifact
        case ProofCompleted():
            return payload.verification_result_id, None
        case HypothesisLevelChanged(verification_result_id=UUID() as result_id) if (
            payload.to_level in (EpistemicLevel.FORMALLY_VERIFIED, EpistemicLevel.PARTIALLY_PROVEN)
        ):
            return result_id, None
        case SymbolicReconstructionCompleted(verification_result_id=UUID() as result_id):
            return result_id, None
    return None


def stored_results(events: EventLog, run_ids: Sequence[UUID]) -> list[StoredResult]:
    """Every verified result of ``run_ids``, in the order of the log."""
    artifacts: dict[UUID, ArtifactRef | None] = {}
    causes: dict[UUID, dict[UUID, EventEnvelope]] = {}
    revoked: dict[UUID, set[UUID]] = {}
    revocations: dict[UUID, ProofVerificationRevoked] = {}
    for run_id in run_ids:
        for event in events.read(run_id):
            payload = validate_payload(event)
            if isinstance(payload, ProofVerificationRevoked):
                revoked.setdefault(payload.verification_result_id, set()).add(run_id)
                revocations[payload.verification_result_id] = payload
            elif (claim := _claim(payload)) is not None:
                result_id, artifact = claim
                artifacts[result_id] = artifacts.get(result_id) or artifact
                causes.setdefault(result_id, {}).setdefault(run_id, event)
    return [
        StoredResult(
            verification_result_id=result_id,
            artifact=artifact,
            events=tuple(causes[result_id].values()),
            revoked_in=frozenset(revoked.get(result_id, ())),
            revocation=revocations.get(result_id),
        )
        for result_id, artifact in artifacts.items()
    ]


def _run_recheck(
    image: str,
    source: str,
    statement: str,
    theorem: str,
    policy: AxiomPolicy,
    limits: SandboxLimits,
    fresh: bool,
) -> RecheckReport:
    return run_recheck(image, source, statement, theorem, policy, limits, fresh=fresh)


class Recheck(BaseModel):
    """Today's recheck of one archived result."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    verdict: Verdict
    reason: str = ""
    report: RecheckReport | None = None
    unchecked: bool = False
    """No sandbox could be started, so nothing was checked."""


def find_archives(store: FileSystemArtifactStore, result_ids: set[UUID]) -> dict[UUID, ArtifactRef]:
    """The archive manifests of ``result_ids`` in ``store``, for results no event names one of."""
    found: dict[UUID, ArtifactRef] = {}
    for path in sorted((store.root / "sha256").glob("*/*")) if result_ids else []:
        with path.open("rb") as file:
            if file.read(1) != b"{":
                continue
        data = path.read_bytes()
        if b'"verification_result_id"' not in data:
            continue
        try:
            manifest = VerificationManifest.model_validate_json(data)
        except ValueError:
            continue
        if manifest.verification_result_id in result_ids:
            found.setdefault(manifest.verification_result_id, f"sha256:{path.name}")
    return found


def _rejects(recheck: RecheckReport) -> bool:
    """Whether a failed recheck is a verdict on the proof and not on the environment."""
    if _NO_PROOF_MODULE in recheck.output:
        # A proof that ends Lean with success before the module is written forged its run.
        return recheck.exit_code == 0
    if recheck.exit_code != 1 or _NO_STATEMENT_MODULE in recheck.output:
        return False
    if any(word in recheck.output for word in _EXHAUSTED):
        return False
    return _VERDICTS.search(recheck.output) is not None


def _undecided(reason: str) -> Recheck:
    return Recheck(verdict=Verdict.UNDECIDED, reason=reason)


def recheck_archived(
    artifacts: ArtifactStore,
    result_id: UUID,
    archive: ArtifactRef | None,
    *,
    rechecker: RecheckRunner = _run_recheck,
    image: str | None = None,
    timeout_seconds: float | None = None,
) -> Recheck:
    """Apply today's recheck to the source in ``archive``.

    Args:
        artifacts: Store holding the archive.
        result_id: The verification result the archive has to belong to.
        archive: Its manifest.
        rechecker: The recheck; ``run_recheck`` in fresh sandboxes by default.
        image: Overrides the recorded image name.
        timeout_seconds: Overrides the recorded time limit of each sandbox.
    """
    if archive is None:
        return _undecided("no event names an archive")
    try:
        manifest = VerificationManifest.model_validate_json(artifacts.get(archive))
        if manifest.verification_result_id != result_id:
            return _undecided("the archive belongs to another verification result")
        source = artifacts.get(manifest.source).decode("utf-8")
        report = (
            None
            if manifest.axiom_report is None
            else AxiomReport.model_validate_json(artifacts.get(manifest.axiom_report))
        )
        previous = (
            None
            if manifest.recheck is None
            else RecheckReport.model_validate_json(artifacts.get(manifest.recheck))
        )
        theorem = theorem_name(manifest.target.lean_code) if report is None else report.theorem
        statement = statement_source(manifest.target, theorem)
    except (ArtifactError, ValueError) as error:
        return _undecided(f"archive unreadable: {type(error).__name__}")
    if manifest.target.toolchain != TOOLCHAIN:
        return _undecided(f"checked with {manifest.target.toolchain}, today is {TOOLCHAIN}")
    name = image or manifest.image
    limits = manifest.limits
    if timeout_seconds is not None:
        limits = limits.model_copy(update={"timeout_seconds": timeout_seconds})
    fresh = previous is not None and previous.fresh
    try:
        recheck = rechecker(name, source, statement, theorem, manifest.policy, limits, fresh)
    except FileNotFoundError as error:  # e.g. an image that was removed; others may still exist
        return Recheck(
            verdict=Verdict.UNDECIDED, reason=f"no sandbox for {name}: {error}", unchecked=True
        )
    if recheck.passed:
        return Recheck(verdict=Verdict.CONFIRMED, report=recheck)
    reason = recheck.output.strip()[-MAX_MESSAGE_CHARS:] or "no output"
    if recheck.timed_out:
        return _undecided("the recheck exceeded its limits")
    if not _rejects(recheck):
        return _undecided(f"no verdict on the proof (exit code {recheck.exit_code}): {reason}")
    return Recheck(verdict=Verdict.REJECTED, reason=reason, report=recheck)


def _append(
    events: EventLog,
    stored: StoredResult,
    payload: ProofVerificationRevoked,
    *,
    trace_id: UUID,
    now: datetime,
) -> None:
    """Record ``payload`` in every run of ``stored`` that does not have it yet."""
    for cause in stored.events:
        if cause.run_id in stored.revoked_in:
            continue
        events.append(
            EventDraft(
                event_id=uuid5(_NAMESPACE, f"{cause.run_id}:{stored.verification_result_id}"),
                timestamp=now,
                type=REVOKED,
                schema_version=current_version(REVOKED),
                run_id=cause.run_id,
                trace_id=trace_id,
                problem_id=cause.problem_id,
                parent_event_id=cause.event_id,
                payload=payload.model_dump(mode="json"),
            )
        )


def reverify(
    events: EventLog,
    artifacts: ArtifactStore,
    knowledge: Withdrawable,
    *,
    apply: bool,
    run_ids: Sequence[UUID] | None = None,
    rechecker: RecheckRunner = _run_recheck,
    locate: Callable[[set[UUID]], Mapping[UUID, ArtifactRef]] = lambda _: {},
    image: str | None = None,
    timeout_seconds: float | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    report: Callable[[Finding], None] = lambda _: None,
) -> list[Finding]:
    """Recheck the verified results and, with ``apply``, withdraw the rejected ones.

    ``run_ids`` narrows the runs whose results are rechecked; a rejected result is withdrawn
    from every run that names it. ``locate`` finds the archives of results no event names one of.
    ``report`` receives each finding as soon as it is decided, so an interrupted run loses none.
    A result some run already withdrew is not rechecked: with ``apply`` the withdrawal is
    completed in the other runs and in the knowledge graph.
    """
    everything = stored_results(events, events.run_ids())
    located = locate({s.verification_result_id for s in everything if s.artifact is None})
    wanted = None if run_ids is None else set(run_ids)
    trace_id = uuid4()
    findings = []
    for stored in everything:
        runs = tuple(e.run_id for e in stored.events)
        if wanted is not None and wanted.isdisjoint(runs):
            continue
        revocation = stored.revocation
        if revocation is not None:
            if apply:
                _append(events, stored, revocation, trace_id=trace_id, now=clock())
                knowledge.withdraw(revocation.artifact)  # also after an interrupted run
            if stored.revoked_in.issuperset(runs):
                continue
            verdict, reason, unchecked = Verdict.REJECTED, revocation.reason, False
        else:
            archive = stored.artifact or located.get(stored.verification_result_id)
            recheck = recheck_archived(
                artifacts,
                stored.verification_result_id,
                archive,
                rechecker=rechecker,
                image=image,
                timeout_seconds=timeout_seconds,
            )
            verdict, reason, unchecked = recheck.verdict, recheck.reason, recheck.unchecked
            if apply and verdict is Verdict.REJECTED:
                assert archive is not None and recheck.report is not None  # both behind REJECTED
                payload = ProofVerificationRevoked(
                    verification_result_id=stored.verification_result_id,
                    artifact=archive,
                    recheck=artifacts.put(
                        recheck.report.model_dump_json().encode("utf-8"), JSON_MEDIA_TYPE
                    ),
                    reason=reason,
                )
                _append(events, stored, payload, trace_id=trace_id, now=clock())
                knowledge.withdraw(archive)
        finding = Finding(
            verification_result_id=stored.verification_result_id,
            run_ids=runs,
            verdict=verdict,
            reason=reason,
            withdrawn=apply and verdict is Verdict.REJECTED,
            unchecked=unchecked,
        )
        report(finding)
        findings.append(finding)
    return findings


def _print(finding: Finding) -> None:
    if finding.verdict is Verdict.CONFIRMED:
        return
    runs = ", ".join(str(run_id) for run_id in finding.run_ids)
    done = " withdrawn" if finding.withdrawn else ""
    reason = " ".join(finding.reason.split())
    print(
        f"{finding.verdict.value}{done} {finding.verification_result_id} (run {runs}): {reason}",
        flush=True,
    )


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    """Entry point of ``mathlab-reverify``; returns the exit code (1 on an error)."""
    env = process_environment() if env is None else env
    parser = argparse.ArgumentParser(
        prog="mathlab-reverify",
        description="Recheck stored VERIFIED results. Without --apply nothing is written.",
    )
    parser.add_argument("--apply", action="store_true", help="withdraw the rejected results")
    parser.add_argument("--run", type=UUID, action="append", metavar="ID", help="default: all")
    parser.add_argument("--image", help="default: the image recorded in each archive")
    parser.add_argument("--timeout", type=float, help="seconds per sandbox; default as recorded")
    args = parser.parse_args(argv)
    try:
        url = database_url(env)
        events = PostgresEventStore(url)
        events.migrate()
        artifacts = FileSystemArtifactStore.from_env(env)
        findings = reverify(
            events,
            artifacts,
            PostgresKnowledgeStore(url),
            apply=args.apply,
            run_ids=args.run,
            locate=lambda ids: find_archives(artifacts, ids),
            image=args.image,
            timeout_seconds=args.timeout,
            report=_print,
        )
    except KeyError as error:
        print(f"error: {error} is not set", file=sys.stderr)
        return 1
    except (OSError, ValueError, ArtifactError, EventIdConflictError, psycopg.Error) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    count = {verdict: sum(f.verdict is verdict for f in findings) for verdict in Verdict}
    print(
        f"{len(findings)} rechecked: {count[Verdict.CONFIRMED]} confirmed,"
        f" {count[Verdict.REJECTED]} rejected, {count[Verdict.UNDECIDED]} undecided"
    )
    if count[Verdict.REJECTED] and not args.apply:
        print("nothing was written; run again with --apply to withdraw the rejected results")
    unchecked = sum(f.unchecked for f in findings)
    if unchecked:
        print(f"error: {unchecked} results were not checked, no sandbox", file=sys.stderr)
    return 1 if unchecked else 0


__all__ = [
    "REVOKED",
    "Finding",
    "Recheck",
    "StoredResult",
    "Verdict",
    "find_archives",
    "main",
    "recheck_archived",
    "reverify",
    "stored_results",
]


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
