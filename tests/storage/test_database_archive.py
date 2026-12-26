"""Archive of all database tables (F-00.16).

The database tests need PostgreSQL and run when ``MATHLAB_TEST_DATABASE_URL`` is set, see
``tests/storage/test_events.py``. Each one creates its own databases on that server and drops them.
"""

import io
import json
import os
import re
import zipfile
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

import mathlab
from mathlab.benchmarks.benchmark_metrics import BenchmarkReport, Cost
from mathlab.benchmarks.golden_suite import Baseline
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.levels import EpistemicLevel
from mathlab.core.profile import AgentProfile
from mathlab.core.provenance import Provenance, SourceKind, SourceRef, VersionContext
from mathlab.core.run import RunBudget
from mathlab.core.status import VerificationStatus
from mathlab.core.workflow_comparison import CaseResult, WorkflowComparison
from mathlab.datasets import PostgresDatasetStore
from mathlab.model_registry import (
    ModelEvaluation,
    PostgresModelRegistry,
    RegisteredModel,
)
from mathlab.permissions import tool_rights
from mathlab.problems.leakage import DatasetSplit, SplitStrategy
from mathlab.replay_buffer import DatasetManifest, Recipe
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.backup import create_backup, main, restore_backup
from mathlab.storage.database_archive import (
    CREATE_TABLE,
    BackupError,
    PostgresArchive,
)
from mathlab.storage.embeddings import PostgresEmbeddingStore, TextKind
from mathlab.storage.events import EventDraft, PostgresEventStore
from mathlab.storage.knowledge import (
    KnowledgeEdge,
    KnowledgeObject,
    ObjectClass,
    PostgresKnowledgeStore,
    Relation,
)
from mathlab.storage.migrations import MIGRATIONS, VERSION_TABLE, migrate
from mathlab.storage.profiles import PostgresProfileStore
from mathlab.storage.projections import rebuild
from mathlab.storage.snapshots import SNAPSHOT_FORMAT_VERSION, PostgresSnapshotStore, Snapshot
from mathlab.storage.workflows import PostgresWorkflowStore
from mathlab.workflows import standard_workflows

URL = os.environ.get("MATHLAB_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")

NOW = datetime(2026, 12, 10, 12, 0, 0, 123456, tzinfo=UTC)
NAT = "\N{DOUBLE-STRUCK CAPITAL N}"
AWKWARD = f"∀ x ∈ {NAT}, x \\ 1\t\"a\"\r\nNULL \\N \\. 'b' \U0001d53d"
"""Characters that the text format of COPY has to escape."""
RUN = UUID(int=7)

BUDGET = AttemptBudget(model_calls=2, tokens=None, runtime_seconds=60)
SPLIT = DatasetSplit.create(name="m4", strategy=SplitStrategy.FAMILY, train=["a"], test=["b"])
BASELINE = Baseline(
    benchmark_version="m1",
    tasks=("b",),
    samples=1,
    budget=BUDGET,
    success_rate=0.5,
    pass_at_k={1: 0.5},
)


def draft(title: str = AWKWARD) -> EventDraft:
    return EventDraft(
        event_id=uuid4(),
        timestamp=NOW,
        type="problem.created",
        schema_version=1,
        run_id=RUN,
        trace_id=uuid4(),
        payload={"problem_id": str(uuid4()), "title": title},
    )


def lemma() -> KnowledgeObject:
    return KnowledgeObject(
        object_id=uuid4(),
        object_class=ObjectClass.LEMMA,
        name=AWKWARD,
        content={"lean": AWKWARD, "weight": 0.1},
        source_id=uuid4(),
        proof_artifact_id=None,
        verification_status=VerificationStatus.OPEN,
        created_at=NOW,
    )


def model(registry: str = "tactic-generator") -> RegisteredModel:
    report = BenchmarkReport(
        budget=BUDGET,
        problems=1,
        samples=1,
        solved_problems=1,
        pass_at_k={1: 1.0},
        times_to_proof_seconds=(),
        censored_runtimes_seconds=(),
        total_cost=Cost(model_calls=2, tokens=None, runtime_seconds=1),
        cost_per_proof=None,
        failures_by_class={},
    )
    return RegisteredModel.create(
        registry=registry,
        provider="ollama",
        name="prover",
        model_version="v1",
        code_commit="0" * 40,
        split=SPLIT,
        evaluation=ModelEvaluation(
            evaluation_run_id=uuid4(), test_split_hash=SPLIT.split_hash, report=report
        ),
        registered_at=NOW,
    )


@pytest.fixture
def new_database() -> Iterator[Callable[[], str]]:
    """Creates empty databases on the test server and drops them afterwards."""
    assert URL is not None
    with ExitStack() as cleanup:

        def create() -> str:
            assert URL is not None
            name = f"archive_{uuid4().hex}"
            with psycopg.connect(URL, autocommit=True) as conn:
                conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
            cleanup.push(lambda *_: drop(name))
            return make_conninfo(URL, dbname=name)

        yield create


def drop(name: str) -> None:
    assert URL is not None
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def source(new_database: Callable[[], str]) -> str:
    """A database with rows in every table."""
    url = new_database()
    events = PostgresEventStore(url)
    events.migrate()
    log = [events.append(draft()) for _ in range(3)]
    snapshots = PostgresSnapshotStore(url)
    snapshots.migrate()
    snapshots.save(
        Snapshot(
            run_id=RUN,
            sequence=3,
            snapshot_version=SNAPSHOT_FORMAT_VERSION,
            state=rebuild(log),
        )
    )
    profiles = PostgresProfileStore(url)
    profiles.migrate()
    for prompt in ("tactic-v1", AWKWARD):
        profile = AgentProfile(
            provider="ollama",
            model="qwen",
            model_version="2.5",
            parameters={"temperature": 0.2},
            prompt_version=prompt,
            methods=("induction",),
            budget=RunBudget(max_model_calls=8, max_runtime_seconds=60),
            permissions=("lean.check",),
        )
        profiles.save("prover", profile, NOW)
    knowledge = PostgresKnowledgeStore(url)
    knowledge.migrate()
    first, second = knowledge.add(lemma()), knowledge.add(lemma())
    knowledge.add_edge(
        KnowledgeEdge(
            edge_id=uuid4(),
            relation=Relation.DEPENDS_ON,
            from_object_id=first.object_id,
            to_object_id=second.object_id,
            source_id=uuid4(),
            proof_artifact_id=None,
            verification_status=VerificationStatus.OPEN,
            provenance=Provenance(
                source=SourceRef(kind=SourceKind.AGENT, identifier="tactic-generator"),
                conditions=("n : Nat",),
                epistemic_level=EpistemicLevel.CONJECTURED,
                version_context=VersionContext(toolchain="lean 4", library_versions={}),
            ),
            confidence=None,
            created_at=NOW,
        )
    )
    knowledge.add_statement(first.object_id, f"∀ x : {NAT}, x + 0 = x")
    PostgresEmbeddingStore(url).put(
        "embedder@1", [(first.object_id, TextKind.FORMAL, "0" * 64, (0.1, -2.5e-07))]
    )
    registry = PostgresModelRegistry(url)
    registry.migrate()
    registry.adopt(registry.register(model()).model_id, BASELINE, (), NOW)
    PostgresDatasetStore(url).add(
        DatasetManifest(
            name=SPLIT.name,
            version=SPLIT.version,
            builder="replay-buffer/1",
            recipe=Recipe(),
            streams={RUN: 3},
            split=SPLIT,
            content="sha256:" + "0" * 64,
            examples=2,
            sft_examples=1,
            excluded=(),
            created_at=NOW,
        )
    )
    workflows = PostgresWorkflowStore(url, tool_rights())
    version = workflows.save("intake", standard_workflows()["problem_intake"], NOW)
    comparison = WorkflowComparison(
        id=uuid4(),
        created_at=NOW,
        candidate=version.ref,
        baseline=None,
        suite_hash="sha256:" + "0" * 64,
        environment_fingerprint="env",
        model="replay",
        candidate_results=(
            CaseResult(case_id="c", expects_success=True, passed=True, model_calls=1),
        ),
        baseline_results=(),
    )
    workflows.record_comparison(comparison)
    workflows.set_standard(comparison.id, NOW, None)
    return url


def to_baseline(url: str) -> None:
    """Turn the database into one of schema version 1, the first that had a version."""
    with psycopg.connect(url) as conn:
        conn.execute(
            "ALTER TABLE model_gate_decisions DROP COLUMN active_evaluation,"
            " DROP COLUMN comparison, DROP COLUMN task_comparison"
        )
        conn.execute("ALTER TABLE knowledge_statements DROP COLUMN scope, DROP COLUMN exceptions")
        conn.execute("DROP TABLE workflow_standards, workflow_comparisons")
        conn.execute("DROP FUNCTION workflow_standards_reject_mutation")
        conn.execute("DROP TABLE workflow_versions")
        conn.execute("DROP FUNCTION workflow_versions_reject_mutation")
        conn.execute("DROP TABLE dataset_versions")
        conn.execute("DROP FUNCTION dataset_versions_reject_mutation")
        conn.execute("DROP TABLE knowledge_embeddings")
        conn.execute("DROP EXTENSION vector")
        conn.execute("DELETE FROM schema_migrations WHERE version > 1")


def rows(url: str) -> dict[str, list[str]]:
    """Every row of every store table as text."""
    with psycopg.connect(url) as conn:
        conn.execute("SET timezone = 'UTC'")
        names = [
            name
            for (name,) in conn.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1"
            )
            if name != VERSION_TABLE  # holds the time of the migration
        ]
        return {
            name: sorted(
                text
                for (text,) in conn.execute(
                    sql.SQL("SELECT t::text FROM {} t").format(sql.Identifier(name))
                )
            )
            for name in names
        }


def write(url: str, path: Path) -> Path:
    with path.open("wb") as out:
        PostgresArchive(url).dump(out, lambda _: None)
    return path


def load(url: str, path: Path) -> None:
    with PostgresArchive(url).load(path):
        pass


def edit_manifest(path: Path, change: Callable[[dict[str, object]], None]) -> None:
    with zipfile.ZipFile(path) as zf:
        entries = {name: zf.read(name) for name in zf.namelist()}
    manifest = json.loads(entries["manifest.json"])
    change(manifest)
    entries["manifest.json"] = json.dumps(manifest).encode()
    with zipfile.ZipFile(path, "w") as zf:
        for name, content in entries.items():
            zf.writestr(name, content)


def test_migrations_cover_every_table_of_the_code() -> None:
    """Tables belong in ``MIGRATIONS``, otherwise the database cannot be backed up."""
    package = Path(mathlab.__file__).parent
    statement = re.compile(r"CREATE TABLE (?:IF NOT EXISTS )?(\w+)")
    in_code = {
        name
        for path in package.rglob("*.py")
        for name in statement.findall(path.read_text(encoding="utf-8"))
        if path.name != "database_archive.py"
    }
    known = {name for step in MIGRATIONS for name in CREATE_TABLE.findall(step)}
    assert in_code == known | {VERSION_TABLE}


def test_unreachable_database_is_a_backup_error() -> None:
    archive = PostgresArchive("postgresql://u:geheim@127.0.0.1:1/x?connect_timeout=2")
    with pytest.raises(BackupError, match="database") as error:
        archive.dump(io.BytesIO(), lambda _: None)
    assert "geheim" not in str(error.value)


@needs_db
def test_set_restores_runs_profiles_and_knowledge_graph(
    source: str, new_database: Callable[[], str], tmp_path: Path
) -> None:
    data = tmp_path / "data"
    ref = FileSystemArtifactStore(data / "artifacts").put(b"lemma", "text/plain")
    before = rows(source)
    assert all(before.values()) and len(before) == 15  # nothing is compared empty
    result = create_backup(data, tmp_path / "b", PostgresArchive(source))
    assert result.rows == {name: len(content) for name, content in before.items()}
    assert rows(source) == before

    target = new_database()
    archive = next((tmp_path / "b").glob("artifacts-*.zip"))
    restore_backup(archive, tmp_path / "t", PostgresArchive(target))
    assert rows(target) == before
    assert FileSystemArtifactStore(tmp_path / "t" / "artifacts").get(ref) == b"lemma"

    old, new = PostgresEventStore(source), PostgresEventStore(target)
    assert new.run_ids() == old.run_ids() == [RUN]
    assert new.read(RUN) == old.read(RUN)
    assert PostgresSnapshotStore(target).latest(RUN, 3) == PostgresSnapshotStore(source).latest(
        RUN, 3
    )
    versions = PostgresProfileStore(target).versions("prover")
    assert versions == PostgresProfileStore(source).versions("prover") and len(versions) == 2
    graph, original = PostgresKnowledgeStore(target), PostgresKnowledgeStore(source)
    assert graph.objects() == original.objects()
    assert graph.edges() == original.edges()


@needs_db
def test_restored_database_accepts_new_rows_and_stays_append_only(
    source: str, new_database: Callable[[], str], tmp_path: Path
) -> None:
    target = new_database()
    load(target, write(source, tmp_path / "db.zip"))
    events = PostgresEventStore(target)
    events.migrate()
    assert events.append(draft()).sequence == 4
    registry = PostgresModelRegistry(target)
    registry.migrate()
    assert registry.active("tactic-generator") is not None
    other = registry.register(model("other"))  # its adoption needs the next value of the bigserial
    assert registry.adopt(other.model_id, BASELINE, (), NOW).passed
    assert registry.active("other") == other
    with psycopg.connect(target) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("DELETE FROM events")


@needs_db
def test_dump_is_one_snapshot_while_events_are_appended(
    source: str, new_database: Callable[[], str], tmp_path: Path
) -> None:
    before = rows(source)
    store = PostgresEventStore(source)
    seen: list[object] = []

    def append_meanwhile(envelope: object) -> None:
        if not seen:
            store.append(draft("appended during the dump"))
        seen.append(envelope)

    path = tmp_path / "db.zip"
    with path.open("wb") as out:
        PostgresArchive(source).dump(out, append_meanwhile)
    assert len(seen) == 3 and rows(source) != before
    target = new_database()
    load(target, path)
    assert rows(target) == before


@needs_db
def test_load_refuses_a_database_with_tables(source: str, tmp_path: Path) -> None:
    before = rows(source)
    path = write(source, tmp_path / "db.zip")
    with pytest.raises(BackupError, match="not empty"):
        load(source, path)
    assert rows(source) == before


@needs_db
def test_error_after_loading_leaves_the_database_empty(
    source: str, new_database: Callable[[], str], tmp_path: Path
) -> None:
    path = write(source, tmp_path / "db.zip")
    target = new_database()
    with pytest.raises(RuntimeError), PostgresArchive(target).load(path):
        raise RuntimeError("artifacts failed")
    assert rows(target) == {}
    load(target, path)  # a retry finds an empty database


def _newer_format(manifest: dict[str, object]) -> None:
    manifest["format_version"] = 3


def _newer_schema(manifest: dict[str, object]) -> None:
    manifest["schema_version"] = len(MIGRATIONS) + 1


def _unknown_column(manifest: dict[str, object]) -> None:
    manifest["tables"]["events"]["columns"].append("colour")  # type: ignore[index]


def _lost_row(manifest: dict[str, object]) -> None:
    manifest["tables"]["events"]["rows"] += 1  # type: ignore[index]


def _no_tables(manifest: dict[str, object]) -> None:
    del manifest["tables"]


@needs_db
@pytest.mark.parametrize(
    ("change", "message"),
    [
        (_newer_format, "format 3 is not supported"),
        (_newer_schema, "archive has schema version"),
        (_unknown_column, "no column.* colour in events"),
        (_lost_row, "events has 3 rows, expected 4"),
        (_no_tables, "manifest .* unreadable"),
    ],
)
def test_load_refuses_an_archive_that_does_not_fit(
    source: str,
    new_database: Callable[[], str],
    tmp_path: Path,
    change: Callable[[dict[str, object]], None],
    message: str,
) -> None:
    path = write(source, tmp_path / "db.zip")
    edit_manifest(path, change)
    target = new_database()
    with pytest.raises(BackupError, match=message):
        load(target, path)
    assert rows(target) == {}


NEXT = (
    *MIGRATIONS,
    """
    ALTER TABLE profile_versions ADD COLUMN label text;
    UPDATE knowledge_objects SET name = 'renamed';
    ALTER TABLE knowledge_statements RENAME COLUMN statement TO formal_statement;
    """,
)
"""A following version whose columns no longer match an archive of the current one."""


def _format_1(manifest: dict[str, object]) -> None:
    manifest["format_version"] = 1
    del manifest["schema_version"]


@needs_db
@pytest.mark.parametrize("old_format", [False, True], ids=["format-2", "format-1"])
def test_archive_of_the_previous_version_is_migrated_after_loading(
    source: str,
    new_database: Callable[[], str],
    tmp_path: Path,
    old_format: bool,
) -> None:
    if old_format:  # format 1 was only written for schema version 1
        to_baseline(source)
    path = write(source, tmp_path / "db.zip")
    if old_format:
        edit_manifest(path, _format_1)
    target = new_database()
    with PostgresArchive(target, migrations=NEXT).load(path):
        pass
    migrate(source, NEXT)  # the same result as migrating the live database
    assert rows(target) == rows(source)
    with psycopg.connect(target) as conn:
        assert conn.execute("SELECT max(version) FROM schema_migrations").fetchone() == (len(NEXT),)
        assert conn.execute("SELECT DISTINCT name FROM knowledge_objects").fetchall() == [
            ("renamed",)
        ]
        assert conn.execute(
            "SELECT count(formal_statement) FROM knowledge_statements"
        ).fetchone() == (1,)


@needs_db
def test_database_without_version_table_can_be_backed_up(
    source: str, new_database: Callable[[], str], tmp_path: Path
) -> None:
    to_baseline(source)
    with psycopg.connect(source) as conn:
        conn.execute("DROP TABLE schema_migrations")
    target = new_database()
    load(target, write(source, tmp_path / "db.zip"))
    migrate(source)  # the same result as migrating the live database
    assert rows(target) == rows(source)


@needs_db
def test_dump_refuses_a_newer_schema_version(source: str) -> None:
    migrate(source, NEXT)
    with pytest.raises(BackupError, match="database has schema version"):
        PostgresArchive(source).dump(io.BytesIO(), lambda _: None)


@needs_db
def test_dump_refuses_foreign_databases_and_unknown_tables(
    source: str, new_database: Callable[[], str]
) -> None:
    with pytest.raises(BackupError, match="no events table"):
        PostgresArchive(new_database()).dump(io.BytesIO(), lambda _: None)
    with psycopg.connect(source) as conn:
        conn.execute("CREATE TABLE notes (id int)")
    with pytest.raises(BackupError, match="unknown to this version: notes"):
        PostgresArchive(source).dump(io.BytesIO(), lambda _: None)


@needs_db
def test_cli_backs_up_and_restores_the_database(
    source: str, new_database: Callable[[], str], tmp_path: Path
) -> None:
    (tmp_path / "data").mkdir()
    env = {"MATHLAB_DATA_DIR": str(tmp_path / "data"), "MATHLAB_DATABASE_URL": source}
    assert main(["create", "--target", str(tmp_path / "b")], env) == 0
    archive = next((tmp_path / "b").glob("artifacts-*.zip"))
    target = new_database()
    restore = ["restore", str(archive), str(tmp_path / "t")]
    assert main(restore, env) == 1  # the source database is not empty
    assert main(restore, env | {"MATHLAB_DATABASE_URL": target}) == 0
    assert rows(target) == rows(source)
