"""Server entry point: the API with durable stores behind uvicorn (ARCH §18.3; F-14.14).

``uv run mathlab-server`` builds the app from environment variables and serves it. By default it
binds only to ``127.0.0.1``; another host has to be requested explicitly with ``--host``.

Configuration:

* ``MATHLAB_DATABASE_URL`` (required): PostgreSQL for events and snapshots. The schema is
  migrated at start; the migration is idempotent.
* ``MATHLAB_DATA_DIR``: data directory, artifacts live in ``<data dir>/artifacts`` (ADR-0006).
* ``MATHLAB_ALLOWED_HOSTS``: host names or addresses, comma separated, that the API answers
  besides the loopback ones (F-24.13). A specific ``--host`` address is added by itself.
* The web client: if ``web/dist`` holds a build (``pnpm build`` in ``web/``), the server serves it
  at ``/`` on the origin of the API (F-14.30). Without one it logs a hint and serves the API only.
* ``MATHLAB_LEAN_IMAGE``: image of the Lean checker, default ``mathlab-lean:latest``.
* ``MATHLAB_SYMPY_IMAGE`` with ``MATHLAB_SMT_IMAGE``, and ``MATHLAB_NUMERIC_IMAGE``: engine images
  of the Symbolic and the Experimental Agent (F-07.20). Without them runs start without the agent.
  The Conjecture Generator joins them, the Counterexample Generator needs both images (F-07.22).
  In a run with a model the Conjecture Generator asks it once for conjectures (F-07.23). If that
  call fails it keeps the rule conjectures and reports ``PARTIAL_SUCCESS`` (F-07.24).
* ``MATHLAB_CLAUDE_CLI_VERSION`` and ``MATHLAB_MODEL``: pinned Claude Code CLI and model id of
  the tactic generator (ADR-0003). Without them the server still serves reads and runs that only
  check proposals (F-14.27); starting any other run then answers with an
  ``EngineUnavailableError`` before any event is written.

Mathlib premises (F-10.24): with ``MATHLAB_PREMISES=on`` the server reads the premise index of
the pinned Mathlib from ``<data dir>/premises`` or, if it is missing or of another version, exports
it from the Lean image in the background (``premise_index.build_in_background``, about 20 minutes).
Runs started before it is ready run without premises. The knowledge graph suggests possible
premises from the same index (F-21.15). Off by default, because the export needs the Lean image and
takes long.

Semantic retrieval (F-10.19): ``MATHLAB_EMBEDDING_MODEL`` names an embedding model of the Ollama
instance at ``MATHLAB_OLLAMA_URL`` (default ``http://127.0.0.1:11434``). The server embeds the
knowledge graph in the background at start and after every run. Without the variable, or while
Ollama or the model is unavailable, lemmas are retrieved without the semantic stage.

Runs that were active when the previous server stopped are closed at start (F-14.13).

Proof reports (F-13.04): after a run with a checked proof the server creates its report in the
background (``proof_report.ReportWriter``). With a model configured the report also explains each
proof (F-13.12), two model calls per proof. Reports that are missing or incomplete are
caught up at start.

Verification cache (F-04.17, F-04.18): checks of proposals, of the proof search and its lemmas and
of the golden suite are cached in ``<data dir>/verification-cache`` under the toolchain and the
Lake package revisions of ``lean/lake-manifest.json``. At start the server reads these dependencies
and calls ``revalidate`` (F-04.15) before it serves: entries checked under other versions are
marked and checked again, and the report goes to the log, a changed verdict or a failed recheck as
a warning. Without a readable manifest the cache is off. If the checker is unavailable the server
still starts and the entries stay due for the next start.
"""

import argparse
import asyncio
import ipaddress
import logging
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from uuid import UUID, uuid4

import uvicorn
from fastapi import FastAPI

from mathlab.access import Principal
from mathlab.api import app as api_app
from mathlab.api import create_app
from mathlab.api.control import CommandService
from mathlab.api.read import ReadBackend
from mathlab.api.run_recovery import (
    close_orphaned_runs,
    ingest_missed_late_proofs,
    postprocess_missed_runs,
    retry_failed_ingestions,
)
from mathlab.api.runs import RunLauncher
from mathlab.api.ui import mount_ui
from mathlab.bus import BusRunEvents, ResearchEventBus
from mathlab.core.contracts import EngineUnavailableError, RequestContext
from mathlab.core.entities import VerificationResult
from mathlab.core.environment import mathlib_version
from mathlab.core.epistemic import is_complete
from mathlab.core.hosts import normalize_host
from mathlab.core.profile import AgentProfile, ProfileRef
from mathlab.core.provenance import VersionContext
from mathlab.core.secrets import secret_values
from mathlab.core.settings import (
    CLI_VERSION_ENV,
    MODEL_ENV,
    ServerConfig,
    process_environment,
)
from mathlab.core.target import ConfirmedStatement
from mathlab.core.tracing import (
    JsonLogFormatter,
    TraceIdFilter,
    add_span_exporter,
    span_exporter,
)
from mathlab.engines.lean_check import TOOLCHAIN, LeanChecker, StatementElaborator, TargetLookup
from mathlab.engines.lean_constants import used_theorems
from mathlab.engines.revalidation import RevalidationReport, revalidate
from mathlab.engines.smt_engine import SmtEngine
from mathlab.engines.sympy_engine import SymPyEngine
from mathlab.engines.verification_archive import load_manifest
from mathlab.engines.verification_cache import (
    CachedChecker,
    Dependencies,
    VerificationCache,
    dependencies_from_manifest,
)
from mathlab.knowledge.knowledge_ingest import ingest_on_end
from mathlab.knowledge.premise_index import (
    PremiseSource,
    build_in_background,
    export_premises,
    pinned_version,
)
from mathlab.knowledge.used_theorems import UsedTheoremRecorder
from mathlab.laboratory import Laboratory
from mathlab.model_adapter import ClaudeCliAdapter, ModelAdapter
from mathlab.model_registry import PostgresModelRegistry
from mathlab.ops.langfuse import LangfuseAdapter, LangfuseClient
from mathlab.ops.span_archive import SpanArchive
from mathlab.ops.user_quota import UserQuota, owner_usage, quota_used_up
from mathlab.permissions import tool_rights
from mathlab.post_run import post_process_on_end, retry_ingestion_on_start
from mathlab.problems.golden import REPO_ROOT, GoldenTask
from mathlab.problems.problem_import import PROBLEM_STREAM_ID
from mathlab.proof_report import (
    EventReader,
    Explainer,
    ProofReport,
    ReportWriter,
    create_report,
    runs_to_report,
)
from mathlab.proofs.proof_steps import run_extraction
from mathlab.report_explainer import ModelCalls, limited, model_explainer
from mathlab.semantic import OllamaEmbedder, SemanticIndex
from mathlab.simulation import NumericEngine
from mathlab.storage.artifacts import (
    ArtifactError,
    ArtifactStore,
    FileSystemArtifactStore,
)
from mathlab.storage.embeddings import PostgresEmbeddingStore
from mathlab.storage.events import PostgresEventStore
from mathlab.storage.knowledge import PostgresKnowledgeStore
from mathlab.storage.migrations import migrate
from mathlab.storage.profiles import PostgresProfileStore, ProfileStore
from mathlab.storage.snapshots import PostgresSnapshotStore
from mathlab.storage.workflows import PostgresWorkflowStore
from mathlab.workflow_lemmas import LemmaExtractor
from mathlab.workflow_post_processing import PostProcessor
from mathlab.workflows import standard_workflows

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
LAKE_MANIFEST = REPO_ROOT / "lean" / "lake-manifest.json"
REPORTS = REPO_ROOT / "benchmarks" / "reports"
WEB_DIST = REPO_ROOT / "web" / "dist"
REVALIDATION_TIMEOUT_SECONDS = 300.0
"""Time limit of each recheck at start, as for a proposal."""

log = logging.getLogger(__name__)


def quota_policy(config: ServerConfig) -> Callable[[Principal], UserQuota | None] | None:
    """The user quota the launcher checks every run start against; ``None`` checks none."""
    quota = config.user_quota
    return None if quota is None else lambda _: quota


def build_app(
    config: ServerConfig,
    *,
    checker: Callable[[TargetLookup], LeanChecker] | None = None,
    model: Callable[[GoldenTask | None], ModelAdapter] | None = None,
    lake_manifest: Path = LAKE_MANIFEST,
    web_dist: Path = WEB_DIST,
) -> FastAPI:
    """Wire the API to PostgreSQL and the file system artifact store.

    Before the app is returned, the verification cache is revalidated against the dependencies
    of ``lake_manifest`` (F-04.17).

    Args:
        config: Stores and engines from the environment.
        checker: Replaces the Lean checker; tests use it to run without the Lean image.
        model: Replaces the Claude CLI adapter; tests use it to replay fixed replies.
        lake_manifest: Source of the dependencies the cache is keyed under.
        web_dist: Build of the web client, served if present (F-14.30).
    """
    migrate(config.database_url)
    events = PostgresEventStore(config.database_url)
    snapshots = PostgresSnapshotStore(config.database_url)
    knowledge = PostgresKnowledgeStore(config.database_url)
    knowledge.reindex()
    profiles = PostgresProfileStore(config.database_url)
    workflows = PostgresWorkflowStore(config.database_url, tool_rights())
    for name, workflow in standard_workflows().items():
        workflows.save(name, workflow, datetime.now(UTC))  # no new version if unchanged
    profile = startup_profile(profiles, config, datetime.now(UTC))
    artifacts = FileSystemArtifactStore(config.artifacts_dir)
    bus = ResearchEventBus(events)

    def lean(targets: TargetLookup) -> LeanChecker:
        return LeanChecker(config.lean_image, targets=targets)

    def claude(_: GoldenTask | None) -> ModelAdapter:
        if config.cli_version is None or config.model is None:
            raise EngineUnavailableError(
                f"{CLI_VERSION_ENV} and {MODEL_ENV} must be set, no model available"
            )
        adapter: ModelAdapter = ClaudeCliAdapter(config.cli_version)
        if config.langfuse is not None:
            client = LangfuseClient(config.langfuse, secrets=config.masked_secrets)
            adapter = LangfuseAdapter(adapter, client)
        return adapter

    cache = VerificationCache(config.cache_dir)
    dependencies = current_dependencies(lake_manifest)
    if dependencies is not None:
        revalidate_on_start(cache, artifacts, checker or lean, dependencies)
    symbolic = None
    if config.symbolic_images is not None:
        sympy, smt = config.symbolic_images
        symbolic = (SymPyEngine(sympy), SmtEngine(smt))
    run_events = BusRunEvents(events, bus)
    post_process_run = post_process_on_end(
        run_events,
        knowledge,
        checker_versions(),
        artifacts=artifacts,
        statements=knowledge,
    )
    step_runner = run_extraction
    explainer = None
    if model is not None or (config.cli_version is not None and config.model is not None):
        explainer = model_explainer(
            lambda: (model or claude)(None), artifacts, model_name=config.model or "unconfigured"
        )

    def write_report(run_id: UUID, calls: ModelCalls | None = None) -> ProofReport | None:
        allowed = within_quota(explainer, config.user_quota, run_id, events)
        if allowed is not None and calls is not None:
            allowed = limited(allowed, calls)
        return create_report(
            run_events,
            artifacts,
            run_id,
            problem_stream=PROBLEM_STREAM_ID,
            runner=step_runner,
            explainer=allowed,
            retry_explanations=calls is not None,  # the limit of a post-processing workflow
        )

    reports = ReportWriter(write_report)
    post_processor = PostProcessor(
        run_events,
        knowledge,
        checker_versions(),
        reports,
        write_report,
        lemmas=LemmaExtractor(artifacts, knowledge),
        artifacts=artifacts,
        statements=knowledge,
    )

    semantic = semantic_index(config, knowledge)
    theorems = None
    if checker is None:  # reading a proof term needs the Lean image, as checking does
        theorems = UsedTheoremRecorder(
            run_events,
            knowledge,
            artifacts,
            partial(used_theorems, config.lean_image),
            checker_versions(),
        )
    ingest_proof = ingest_on_end(
        run_events,
        knowledge,
        checker_versions(),
        artifacts=artifacts,
        statements=knowledge,
    )

    def record_theorems() -> None:
        if theorems is not None:
            theorems.submit()  # in the background: reading a proof term needs Lean for a while

    def on_run_end(run_id: UUID) -> None:
        post_process_run(run_id)
        record_theorems()
        if semantic is not None:
            semantic.refresh_in_background()
        reports.submit(run_id)  # needs Lean for a while, so the run does not wait for it

    def on_late_proof(run_id: UUID) -> None:
        ingest_proof(run_id)  # post-processing runs once per run and had no proof (F-10.29)
        record_theorems()
        if semantic is not None:
            semantic.refresh_in_background()
        reports.submit(run_id)  # the report at the end of the run did not see it (F-13.13)

    premises = premise_source(config)  # once: it starts the background build
    runs = RunLauncher(
        bus,
        checker or lean,
        model or claude,
        artifacts,
        model_name=config.model or "unconfigured",
        on_run_end=on_run_end,
        on_late_proof=on_late_proof,
        cache=None if dependencies is None else (cache, dependencies),
        profile=profile,
        profiles=(profiles, DEFAULT_PROFILE),
        history=events.read,
        user_quota=quota_policy(config),
        run_ids=events.run_ids,
        symbolic=symbolic,
        numeric=None if config.numeric_image is None else NumericEngine(config.numeric_image),
        knowledge=knowledge,
        semantic=semantic,
        premises=premises,
        workflows=workflows,
        post_processor=post_processor,
        statement_checker=StatementElaborator(config.lean_image),
    )
    commands = CommandService(events, runs.controllers, bus=bus, artifacts=artifacts)
    read = ReadBackend(events, snapshots, artifacts, knowledge, premises, semantic)
    close_orphaned_runs(read, bus)  # no run executes yet, so every active run is orphaned
    retry_ingestion = retry_ingestion_on_start(
        run_events,
        knowledge,
        checker_versions(),
        artifacts=artifacts,
        statements=knowledge,
    )
    retry_failed_ingestions(read, retry_ingestion)  # first: one attempt per start (F-10.20)
    postprocess_missed_runs(read, post_process_run)  # also the runs closed just now (F-10.14)
    ingest_missed_late_proofs(read, ingest_proof)  # proofs accepted after post-processing
    record_theorems()  # also what an earlier stop left open (F-10.26)
    if semantic is not None:
        semantic.refresh_in_background()
    for run_id in runs_to_report(events):  # left over from the last shutdown (F-13.04)
        reports.submit(run_id)
    archive = None
    if config.spans_path is not None:
        archive = SpanArchive(config.spans_path)
        add_span_exporter(archive)
    app = create_app(
        read,
        bus,
        commands,
        runs,
        span_archive=archive,
        laboratory=Laboratory(REPORTS, PostgresModelRegistry(config.database_url)),
        allowed_hosts=(*api_app.DEFAULT_ALLOWED_HOSTS, *config.allowed_hosts),
    )
    mount_ui(app, web_dist)
    return app


def quota_used_up_for_owner_of(run_id: UUID, events: EventReader, quota: UserQuota) -> bool:
    """Whether the user who started ``run_id`` has nothing left of ``quota``."""
    started = next((e for e in events.read(run_id) if e.type == "run.created"), None)
    owner = None if started is None else started.payload.get("started_by")
    if not isinstance(owner, str):
        return False
    runs, used = owner_usage(owner, map(events.read, events.run_ids()))
    return quota_used_up(quota, runs.values(), used)


def within_quota(
    explainer: Explainer | None, quota: UserQuota | None, run_id: UUID, events: EventReader
) -> Explainer | None:
    """``None`` if the user who started the run has no quota left (F-13.14)."""
    if explainer is None or quota is None:
        return explainer
    if quota_used_up_for_owner_of(run_id, events, quota):
        log.warning("no explanations, user quota used up", extra={"run_id": str(run_id)})
        return None
    return explainer


def premise_source(config: ServerConfig) -> PremiseSource | None:
    """The premise index, built in the background from the Lean image (F-10.24)."""
    if config.premise_dir is None:
        return None
    return build_in_background(
        config.premise_dir,
        pinned_version(),
        lambda version: export_premises(config.lean_image, version),
    )


def semantic_index(config: ServerConfig, knowledge: PostgresKnowledgeStore) -> SemanticIndex | None:
    """The embeddings of the knowledge graph, if an embedding model is configured (F-10.19)."""
    if config.embedding_model is None:
        return None
    return SemanticIndex(
        knowledge,
        PostgresEmbeddingStore(config.database_url),
        OllamaEmbedder(config.embedding_model, config.ollama_url),
    )


DEFAULT_PROFILE = "default"
"""Name of the profile the server's runs use (F-07.15)."""


def startup_profile(store: ProfileStore, config: ServerConfig, now: datetime) -> ProfileRef:
    """The profile version new runs use after a start (F-15.22).

    The profile from the environment is stored only if ``DEFAULT_PROFILE`` has no version yet.
    Otherwise the latest stored version stays current, so a change saved from the UI (F-15.12)
    survives a restart instead of being covered by a new version from the environment.
    """
    versions = store.versions(DEFAULT_PROFILE)
    if versions:
        return versions[-1].ref
    return store.save(DEFAULT_PROFILE, server_profile(config), now).ref


def server_profile(config: ServerConfig) -> AgentProfile:
    """The agent profile of the configured model; it seeds ``DEFAULT_PROFILE`` on a first start."""
    return AgentProfile(
        provider="claude-cli",
        model=config.model or "unconfigured",
        model_version=config.cli_version or "unconfigured",
    )


def current_dependencies(manifest: Path) -> Dependencies | None:
    """Dependencies the cache is keyed under; ``None`` (cache off) if ``manifest`` is unreadable."""
    try:
        return dependencies_from_manifest(manifest)
    except ValueError as error:
        log.warning("verification cache off: %s", error)
        return None


def archived_targets(
    cache: VerificationCache, store: ArtifactStore
) -> dict[UUID, ConfirmedStatement]:
    """Confirmed targets of the cache entries that may be rechecked, from their archives.

    A recheck has to run against the target the entry was checked against; the server keeps no
    other copy of it. An entry whose archive cannot be read is left out, its recheck then fails
    with a semantic mismatch and is reported.
    """
    targets: dict[UUID, ConfirmedStatement] = {}
    for entry in cache.entries():
        if entry.superseded_by is not None:
            continue
        try:
            target = load_manifest(store, entry.result).target
        except (ArtifactError, ValueError):
            continue
        targets[target.id] = target
    return targets


def revalidate_on_start(
    cache: VerificationCache,
    store: ArtifactStore,
    checker: Callable[[TargetLookup], LeanChecker],
    dependencies: Dependencies,
    *,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> RevalidationReport | None:
    """Recheck the cache entries of other dependency versions and log the report (F-04.17).

    Returns ``None`` if the checker is unavailable; the remaining entries stay due.
    """
    front = CachedChecker(checker(archived_targets(cache, store).get), store, cache, dependencies)
    ctx = RequestContext(
        trace_id=uuid4(),
        idempotency_key=f"revalidation:{uuid4()}",
        timeout_seconds=REVALIDATION_TIMEOUT_SECONDS,
    )
    try:
        report = asyncio.run(revalidate(front, ctx, created_at=clock()))
    except EngineUnavailableError as error:
        log.warning("revalidation postponed, checker unavailable: %s", error)
        return None
    log_revalidation(report)
    return report


def _verdict(result: VerificationResult) -> str:
    return "complete" if is_complete(result) else "incomplete"


def log_revalidation(report: RevalidationReport) -> None:
    """One summary line; every changed verdict and every failed recheck as a warning."""
    log.info(
        "revalidation: %d marked, %d rechecked, %d changed, %d failed",
        len(report.marked),
        len(report.rechecked),
        len(report.changed),
        len(report.failed),
    )
    for item in report.changed:
        assert item.new_result is not None  # changed implies a new result
        log.warning(
            "revalidation changed verdict of %s (statement %s): %s -> %s, new entry %s",
            item.old_key,
            item.statement_hash,
            _verdict(item.old_result),
            _verdict(item.new_result),
            item.new_key,
        )
    for item in report.failed:
        log.warning(
            "revalidation failed for %s (statement %s): %s",
            item.old_key,
            item.statement_hash,
            item.error,
        )


def checker_versions(repo_root: Path = REPO_ROOT) -> VersionContext:
    """Toolchain and Mathlib revision the Lean checker is pinned to (F-10.13).

    The Mathlib revision comes from ``lean/lake-manifest.json``; without it the context names
    the toolchain alone.
    """
    mathlib = mathlib_version(repo_root / "lean" / "lake-manifest.json")
    return VersionContext(
        toolchain=TOOLCHAIN, library_versions={} if mathlib is None else {"Mathlib": mathlib}
    )


def configure_logging(env: Mapping[str, str]) -> logging.Handler:
    """JSON logs on stderr; every record names its trace id (F-23.01, F-23.05).

    Values of secret-named variables in ``env`` (e.g. the database URL) are masked.
    """
    handler = logging.StreamHandler()
    handler.addFilter(TraceIdFilter())
    handler.setFormatter(JsonLogFormatter(secret_values(env)))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    return handler


def bound_host(host: str) -> tuple[str, ...]:
    """The bind address as an allowed host; a wildcard or unusable address names none."""
    try:
        if ipaddress.ip_address(host).is_unspecified:
            return ()
    except ValueError:
        pass  # a name
    try:
        return (normalize_host(host),)
    except ValueError:
        return ()


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="mathlab-server", description="Serve the MathLab API.")
    parser.add_argument("--host", default=DEFAULT_HOST, help="default: %(default)s")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="default: %(default)s")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> None:
    args = parse_args(argv)
    source = process_environment() if env is None else env
    configure_logging(source)
    config = ServerConfig.from_env(source)
    exporter = span_exporter(config.otel_exporter)
    if exporter is not None:
        add_span_exporter(exporter)
    config = config.model_copy(
        update={"allowed_hosts": (*config.allowed_hosts, *bound_host(args.host))}
    )
    if args.host != DEFAULT_HOST:
        log.warning("binding to %s; the API has no authentication yet", args.host)
    uvicorn.run(build_app(config), host=args.host, port=args.port)


__all__ = [
    "DEFAULT_HOST",
    "ServerConfig",
    "build_app",
    "main",
    "parse_args",
]

if __name__ == "__main__":  # pragma: no cover
    main()
