"""Versioned schema of the PostgreSQL database (ARCH §17.2; F-02.11).

``MIGRATIONS`` holds the steps that build the schema of all stores; step ``n`` (counted from 1)
takes a database from version ``n - 1`` to ``n``. The table ``schema_migrations`` has one row per
applied step, its highest ``version`` is the version of the database. ``migrate`` applies the
missing steps in one transaction, so after an error the database keeps its previous version.

Rules for a schema change:

* Append a new step and never edit an existing one: databases and backup sets already have it.
* Write values out instead of deriving them from code. An enum that a ``CHECK`` lists needs a new
  step when it gains a value.
* A step also runs on restored rows (``mathlab.storage.database_archive``), so it has to carry the
  data along. A new table is created with ``IF NOT EXISTS``, by which backups know it.
* Stored events stay unchanged, the triggers reject it. Payloads are migrated when read
  (``mathlab.core.event_versions``).

Databases from before F-02.11 have no ``schema_migrations``. Their tables equal those of step 1,
possibly without some stores, and step 1 creates only what is missing.
"""

from collections.abc import Sequence

import psycopg

from mathlab.storage.connection import connect

VERSION_TABLE = "schema_migrations"

_BASELINE = """
CREATE TABLE IF NOT EXISTS event_sequences (
    run_id uuid PRIMARY KEY,
    last_sequence bigint NOT NULL CHECK (last_sequence >= 1)
);

CREATE TABLE IF NOT EXISTS events (
    event_id uuid PRIMARY KEY,
    run_id uuid NOT NULL,
    sequence bigint NOT NULL CHECK (sequence >= 1),
    type text NOT NULL,
    timestamp timestamptz NOT NULL,
    envelope jsonb NOT NULL,
    UNIQUE (run_id, sequence)
);

CREATE OR REPLACE FUNCTION events_reject_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'events are append-only: % is not allowed', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END;
$$;

CREATE OR REPLACE TRIGGER events_no_update_delete
    BEFORE UPDATE OR DELETE ON events
    FOR EACH ROW EXECUTE FUNCTION events_reject_mutation();

CREATE OR REPLACE TRIGGER events_no_truncate
    BEFORE TRUNCATE ON events
    FOR EACH STATEMENT EXECUTE FUNCTION events_reject_mutation();

CREATE TABLE IF NOT EXISTS snapshots (
    run_id uuid NOT NULL,
    sequence bigint NOT NULL CHECK (sequence >= 1),
    snapshot_version integer NOT NULL,
    state jsonb NOT NULL,
    PRIMARY KEY (run_id, sequence, snapshot_version)
);

CREATE TABLE IF NOT EXISTS profile_versions (
    name text NOT NULL CHECK (name <> ''),
    version integer NOT NULL CHECK (version >= 1),
    content_hash text NOT NULL,
    content jsonb NOT NULL,
    created_at timestamptz NOT NULL,
    PRIMARY KEY (name, version)
);
CREATE OR REPLACE FUNCTION profile_versions_reject_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'profile versions are append-only: % is not allowed', TG_OP;
END;
$$;
CREATE OR REPLACE TRIGGER profile_versions_no_update_delete
    BEFORE UPDATE OR DELETE ON profile_versions
    FOR EACH ROW EXECUTE FUNCTION profile_versions_reject_mutation();
CREATE OR REPLACE TRIGGER profile_versions_no_truncate
    BEFORE TRUNCATE ON profile_versions
    FOR EACH STATEMENT EXECUTE FUNCTION profile_versions_reject_mutation();

CREATE TABLE IF NOT EXISTS knowledge_objects (
    object_id uuid PRIMARY KEY,
    object_class text NOT NULL CHECK (object_class IN (
        'Problem', 'FormalStatement', 'Definition', 'Theorem', 'Lemma', 'Equation',
        'Expression', 'Proof', 'ProofMethod', 'Concept', 'Counterexample', 'Experiment',
        'Model', 'Publication', 'AgentRun'
    )),
    name text NOT NULL CHECK (name <> ''),
    content jsonb NOT NULL,
    source_id uuid NOT NULL,
    proof_artifact_id text CHECK (proof_artifact_id <> ''),
    verification_status text NOT NULL CHECK (verification_status IN (
        'VERIFIED', 'OPEN', 'REJECTED'
    )),
    created_at timestamptz NOT NULL,
    CONSTRAINT knowledge_objects_verified_needs_proof
        CHECK (verification_status <> 'VERIFIED' OR proof_artifact_id IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS knowledge_objects_class_idx ON knowledge_objects (object_class);

CREATE TABLE IF NOT EXISTS knowledge_edges (
    edge_id uuid PRIMARY KEY,
    relation text NOT NULL CHECK (relation IN (
        'USES_THEOREM', 'DEPENDS_ON', 'IS_EQUIVALENT_TO', 'IMPLIES', 'GENERALIZES',
        'IS_SPECIAL_CASE_OF', 'USES_PROOF_METHOD', 'HAS_COUNTEREXAMPLE', 'PROVEN_BY',
        'SIMILAR_TO', 'DERIVED_FROM', 'REQUIRES_ASSUMPTION'
    )),
    from_object_id uuid NOT NULL REFERENCES knowledge_objects (object_id),
    to_object_id uuid NOT NULL REFERENCES knowledge_objects (object_id),
    source_id uuid NOT NULL,
    proof_artifact_id text CHECK (proof_artifact_id <> ''),
    verification_status text NOT NULL CHECK (verification_status IN (
        'VERIFIED', 'OPEN', 'REJECTED'
    )),
    provenance jsonb NOT NULL,
    confidence double precision CHECK (confidence BETWEEN 0 AND 1),
    created_at timestamptz NOT NULL,
    CONSTRAINT knowledge_edges_no_self_loop CHECK (from_object_id <> to_object_id),
    CONSTRAINT knowledge_edges_verified_needs_proof
        CHECK (verification_status <> 'VERIFIED' OR proof_artifact_id IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS knowledge_edges_from_idx ON knowledge_edges (from_object_id);
CREATE INDEX IF NOT EXISTS knowledge_edges_to_idx ON knowledge_edges (to_object_id);

CREATE TABLE IF NOT EXISTS knowledge_statements (
    object_id uuid PRIMARY KEY REFERENCES knowledge_objects (object_id),
    statement text NOT NULL CHECK (statement <> ''),
    scheme integer NOT NULL,
    structure text NOT NULL,
    dependencies text NOT NULL,
    symbols text[] NOT NULL
);

CREATE INDEX IF NOT EXISTS knowledge_statements_structure_idx
    ON knowledge_statements (scheme, structure);
CREATE INDEX IF NOT EXISTS knowledge_statements_symbols_idx
    ON knowledge_statements USING gin (symbols);

CREATE TABLE IF NOT EXISTS model_registry_models (
    model_id uuid PRIMARY KEY,
    registry text NOT NULL,
    entry jsonb NOT NULL,
    code_commit text NOT NULL CHECK (code_commit ~ '^[0-9a-f]{40}$'),
    split_hash text NOT NULL,
    evaluation_run_id uuid NOT NULL,
    registered_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS model_gate_decisions (
    decision_id uuid PRIMARY KEY,
    registry text NOT NULL,
    candidate_id uuid NOT NULL REFERENCES model_registry_models (model_id),
    active_id uuid REFERENCES model_registry_models (model_id),
    passed boolean NOT NULL,
    reasons text[] NOT NULL,
    leaks integer NOT NULL CHECK (leaks >= 0),
    decided_at timestamptz NOT NULL,
    CHECK (passed = (cardinality(reasons) = 0)),
    CHECK (NOT passed OR leaks = 0),
    UNIQUE (decision_id, passed)
);
CREATE TABLE IF NOT EXISTS model_adoptions (
    adoption_seq bigserial PRIMARY KEY,
    decision_id uuid NOT NULL UNIQUE,
    passed boolean NOT NULL CHECK (passed),
    registry text NOT NULL,
    model_id uuid NOT NULL REFERENCES model_registry_models (model_id),
    adopted_at timestamptz NOT NULL,
    FOREIGN KEY (decision_id, passed) REFERENCES model_gate_decisions (decision_id, passed)
);
CREATE INDEX IF NOT EXISTS model_adoptions_registry ON model_adoptions (registry, adoption_seq);
CREATE OR REPLACE FUNCTION model_registry_reject_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'model registry is append-only: % is not allowed', TG_OP;
END;
$$;
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['model_registry_models', 'model_gate_decisions', 'model_adoptions']
    LOOP
        EXECUTE format('CREATE OR REPLACE TRIGGER %I BEFORE UPDATE OR DELETE ON %I '
            'FOR EACH ROW EXECUTE FUNCTION model_registry_reject_mutation()',
            t || '_no_mutation', t);
        EXECUTE format('CREATE OR REPLACE TRIGGER %I BEFORE TRUNCATE ON %I '
            'FOR EACH STATEMENT EXECUTE FUNCTION model_registry_reject_mutation()',
            t || '_no_truncate', t);
    END LOOP;
END;
$$;
"""

_EMBEDDINGS = """
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;

CREATE TABLE IF NOT EXISTS knowledge_embeddings (
    object_id uuid NOT NULL REFERENCES knowledge_objects (object_id),
    kind text NOT NULL CHECK (kind IN ('FORMAL', 'NATURAL_LANGUAGE', 'LATEX')),
    model text NOT NULL CHECK (model <> ''),
    text_hash text NOT NULL,
    embedding public.vector NOT NULL,
    PRIMARY KEY (object_id, kind, model)
);
"""
"""Semantic retrieval (F-10.19). Needs a PostgreSQL image with pgvector and a superuser."""

_DATASETS = """
CREATE TABLE IF NOT EXISTS dataset_versions (
    name text NOT NULL CHECK (name <> ''),
    version integer NOT NULL CHECK (version >= 1),
    content_ref text NOT NULL CHECK (content_ref ~ '^sha256:[0-9a-f]{64}$'),
    split_hash text NOT NULL CHECK (split_hash ~ '^sha256:[0-9a-f]{64}$'),
    manifest jsonb NOT NULL,
    created_at timestamptz NOT NULL,
    PRIMARY KEY (name, version)
);
CREATE OR REPLACE FUNCTION dataset_versions_reject_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'dataset_versions is append-only: % is not allowed', TG_OP;
END;
$$;
CREATE OR REPLACE TRIGGER dataset_versions_no_mutation
    BEFORE UPDATE OR DELETE ON dataset_versions
    FOR EACH ROW EXECUTE FUNCTION dataset_versions_reject_mutation();
CREATE OR REPLACE TRIGGER dataset_versions_no_truncate
    BEFORE TRUNCATE ON dataset_versions
    FOR EACH STATEMENT EXECUTE FUNCTION dataset_versions_reject_mutation();
"""
"""Versions of the replay buffer (F-12.07)."""

_STATEMENT_DOMAINS = """
ALTER TABLE knowledge_statements
    ADD COLUMN IF NOT EXISTS scope text[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS exceptions text[] NOT NULL DEFAULT '{}';
"""
"""Scope restrictions and exceptions of indexed statements (F-10.18)."""

_ACTIVE_EVALUATIONS = """
ALTER TABLE model_gate_decisions ADD COLUMN IF NOT EXISTS active_evaluation jsonb;
"""
"""The active model measured again on the split of the candidate (F-12.11)."""

_GATE_COMPARISONS = """
ALTER TABLE model_gate_decisions ADD COLUMN IF NOT EXISTS comparison jsonb;
"""
"""Seed counts and confidence intervals a gate decision rests on (F-12.15)."""

_GATE_TASK_COMPARISONS = """
ALTER TABLE model_gate_decisions ADD COLUMN IF NOT EXISTS task_comparison jsonb;
"""
"""Candidate against active model task by task (F-12.17)."""

_WORKFLOWS = """
CREATE TABLE IF NOT EXISTS workflow_versions (
    name text NOT NULL CHECK (name <> ''),
    version integer NOT NULL CHECK (version >= 1),
    content_hash text NOT NULL CHECK (content_hash ~ '^sha256:[0-9a-f]{64}$'),
    content jsonb NOT NULL,
    created_at timestamptz NOT NULL,
    PRIMARY KEY (name, version)
);
CREATE OR REPLACE FUNCTION workflow_versions_reject_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'workflow_versions is append-only: % is not allowed', TG_OP;
END;
$$;
CREATE OR REPLACE TRIGGER workflow_versions_no_mutation
    BEFORE UPDATE OR DELETE ON workflow_versions
    FOR EACH ROW EXECUTE FUNCTION workflow_versions_reject_mutation();
CREATE OR REPLACE TRIGGER workflow_versions_no_truncate
    BEFORE TRUNCATE ON workflow_versions
    FOR EACH STATEMENT EXECUTE FUNCTION workflow_versions_reject_mutation();
"""
"""Versions of research workflows (F-22.01)."""

_WORKFLOW_STANDARDS = """
CREATE TABLE IF NOT EXISTS workflow_comparisons (
    id uuid PRIMARY KEY,
    name text NOT NULL,
    version integer NOT NULL,
    content jsonb NOT NULL,
    created_at timestamptz NOT NULL,
    UNIQUE (id, name, version),
    FOREIGN KEY (name, version) REFERENCES workflow_versions (name, version)
);
CREATE TABLE IF NOT EXISTS workflow_standards (
    sequence bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL,
    version integer NOT NULL,
    comparison_id uuid NOT NULL,
    set_at timestamptz NOT NULL,
    set_by text,
    FOREIGN KEY (comparison_id, name, version)
        REFERENCES workflow_comparisons (id, name, version)
);
CREATE OR REPLACE FUNCTION workflow_standards_reject_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is append-only: % is not allowed', TG_TABLE_NAME, TG_OP;
END;
$$;
CREATE OR REPLACE TRIGGER workflow_comparisons_no_mutation
    BEFORE UPDATE OR DELETE ON workflow_comparisons
    FOR EACH ROW EXECUTE FUNCTION workflow_standards_reject_mutation();
CREATE OR REPLACE TRIGGER workflow_comparisons_no_truncate
    BEFORE TRUNCATE ON workflow_comparisons
    FOR EACH STATEMENT EXECUTE FUNCTION workflow_standards_reject_mutation();
CREATE OR REPLACE TRIGGER workflow_standards_no_mutation
    BEFORE UPDATE OR DELETE ON workflow_standards
    FOR EACH ROW EXECUTE FUNCTION workflow_standards_reject_mutation();
CREATE OR REPLACE TRIGGER workflow_standards_no_truncate
    BEFORE TRUNCATE ON workflow_standards
    FOR EACH STATEMENT EXECUTE FUNCTION workflow_standards_reject_mutation();
"""
"""Golden comparisons and standard versions of workflows (F-22.05). A standard row references a
comparison of exactly its version, so none can exist without one."""

MIGRATIONS: tuple[str, ...] = (
    _BASELINE,
    _EMBEDDINGS,
    _DATASETS,
    _STATEMENT_DOMAINS,
    _ACTIVE_EVALUATIONS,
    _GATE_COMPARISONS,
    _GATE_TASK_COMPARISONS,
    _WORKFLOWS,
    _WORKFLOW_STANDARDS,
)

_LOCK_KEY = 0x6D6C_0211
"""Advisory lock that serialises migrating processes; any constant no other lock uses."""


class SchemaVersionError(Exception):
    """The database was migrated by a newer version of MathLab."""


def stored_version(conn: psycopg.Connection) -> int | None:
    """Version of the database, or ``None`` if it has no version table."""
    row = conn.execute("SELECT to_regclass(%s) IS NOT NULL", (VERSION_TABLE,)).fetchone()
    if row is None or not row[0]:
        return None
    row = conn.execute("SELECT coalesce(max(version), 0) FROM schema_migrations").fetchone()
    assert row is not None
    return int(row[0])


def apply_migrations(conn: psycopg.Connection, migrations: Sequence[str] = MIGRATIONS) -> None:
    """Apply the steps of ``migrations`` that the database lacks, in the transaction of ``conn``.

    Raises:
        SchemaVersionError: If the database has more steps than ``migrations``.
    """
    if _is_current(conn, migrations):
        return
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK_KEY,))
    if _is_current(conn, migrations):  # another process migrated while this one waited
        return
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " version integer PRIMARY KEY CHECK (version >= 1),"
        " applied_at timestamptz NOT NULL DEFAULT now())"
    )
    done = stored_version(conn) or 0
    for version, statements in enumerate(migrations[done:], start=done + 1):
        conn.execute(statements.encode())
        conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (version,))


def migrate(conninfo: str, migrations: Sequence[str] = MIGRATIONS) -> None:
    """Bring the database to the latest version; does nothing if it is there already.

    Raises:
        SchemaVersionError: If the database was migrated by a newer version of MathLab.
    """
    with connect(conninfo) as conn:
        apply_migrations(conn, migrations)


def _is_current(conn: psycopg.Connection, migrations: Sequence[str]) -> bool:
    version = stored_version(conn) or 0
    if version > len(migrations):
        raise SchemaVersionError(
            f"the database has schema version {version},"
            f" this version of MathLab supports up to {len(migrations)}"
        )
    return version == len(migrations)


__all__ = [
    "MIGRATIONS",
    "VERSION_TABLE",
    "SchemaVersionError",
    "apply_migrations",
    "migrate",
    "stored_version",
]
