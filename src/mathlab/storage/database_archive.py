"""Archive of every database table, part of a backup set (ADR-0006; F-00.16).

``database-<stamp>.zip`` holds ``tables/<table>.copy`` per table, the output of PostgreSQL's
``COPY ... TO STDOUT`` in text format, and ``manifest.json`` with the format version, the schema
version of the database and the columns and row count of each table. ``COPY`` runs over the normal
connection, so neither ``pg_dump`` nor access to the database container is needed.

``dump`` reads everything in one ``REPEATABLE READ`` transaction: the archive is the state of a
single moment even while a server appends events. The tables come from the database catalogue, so
none can be forgotten. A table outside ``MIGRATIONS`` fails the dump, because ``load`` could not
create it again.

``load`` accepts only a database without tables. It creates the schema in the version of the
archive, fills the tables in the order of their foreign keys, advances their sequences and then
applies the newer migrations (``mathlab.storage.migrations``), all in one transaction: after any
error the database is empty again. Constraints are checked as for normal inserts and the
append-only triggers are in place. Archives of format 1 have no schema version, they come from
databases of version 1. A newer format or schema version and an unknown column are refused.
"""

import json
import re
import zipfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from graphlib import TopologicalSorter
from pathlib import Path
from typing import IO

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from pydantic import BaseModel, Field, ValidationError

from mathlab.storage.migrations import (
    MIGRATIONS,
    VERSION_TABLE,
    apply_migrations,
    stored_version,
)

FORMAT_VERSION = 2
"""2 since F-02.11: the manifest carries the schema version."""

CREATE_TABLE = re.compile(r"CREATE TABLE IF NOT EXISTS (\w+)")
_MANIFEST = "manifest.json"
_CHUNK = 1024 * 1024

_COLUMNS_SQL = """
SELECT c.relname, a.attname
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = current_schema()
JOIN pg_attribute a ON a.attrelid = c.oid
WHERE c.relkind IN ('r', 'p') AND a.attnum > 0 AND NOT a.attisdropped AND a.attgenerated = ''
ORDER BY c.relname, a.attnum
"""
_FOREIGN_KEYS_SQL = """
SELECT t.relname, r.relname
FROM pg_constraint k
JOIN pg_namespace n ON n.oid = k.connamespace AND n.nspname = current_schema()
JOIN pg_class t ON t.oid = k.conrelid
JOIN pg_class r ON r.oid = k.confrelid
WHERE k.contype = 'f' AND k.conrelid <> k.confrelid
"""


class BackupError(Exception):
    """A backup or restore could not be completed; nothing was left half written."""


class _Table(BaseModel):
    columns: list[str] = Field(min_length=1)
    rows: int = Field(ge=0)


class _Manifest(BaseModel):
    format_version: int
    schema_version: int = Field(default=1, ge=1)
    tables: dict[str, _Table]


class PostgresArchive:
    """Writes all tables of one PostgreSQL database to an archive and loads them back."""

    def __init__(self, conninfo: str, *, migrations: Sequence[str] = MIGRATIONS) -> None:
        try:
            conninfo_to_dict(conninfo)
        except psycopg.ProgrammingError:
            # The original message quotes the string and with it the password.
            raise BackupError("the database URL is not a valid connection string") from None
        self._conninfo = conninfo
        self._migrations = migrations

    def dump(self, out: IO[bytes], envelope: Callable[[object], None]) -> Mapping[str, int]:
        """Write every table to ``out`` and pass each event envelope to ``envelope``.

        Returns the number of rows per table.

        Raises:
            BackupError: If the database is unreachable, holds no events table, has a newer schema
                version or holds a table that ``load`` could not restore.
        """
        with _connect(self._conninfo) as conn:
            conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
            conn.read_only = True
            _use_portable_text(conn)
            columns = _columns(conn)
            if "events" not in columns:
                raise BackupError("the database holds no events table")
            # Databases from before F-02.11 have the tables of version 1 but no version table.
            version = stored_version(conn) or 1
            if version > len(self._migrations):
                raise BackupError(_too_new("the database", version, len(self._migrations)))
            columns.pop(VERSION_TABLE, None)  # ``load`` writes it while migrating
            known = {name for step in self._migrations for name in CREATE_TABLE.findall(step)}
            unknown = sorted(columns.keys() - known)
            if unknown:
                raise BackupError(f"table(s) unknown to this version: {', '.join(unknown)}")
            with conn.cursor(name="envelopes") as cursor:
                for (value,) in cursor.execute("SELECT envelope FROM events"):
                    envelope(value)
            tables: dict[str, _Table] = {}
            with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for table, names in columns.items():
                    with (
                        zf.open(_entry(table), "w", force_zip64=True) as part,
                        conn.cursor() as cursor,
                    ):
                        with cursor.copy(_copy(table, names, "TO STDOUT")) as copy:
                            for block in copy:
                                part.write(block)
                        tables[table] = _Table(columns=names, rows=cursor.rowcount)
                manifest = _Manifest(
                    format_version=FORMAT_VERSION, schema_version=version, tables=tables
                )
                zf.writestr(_MANIFEST, manifest.model_dump_json(indent=2))
        return {name: table.rows for name, table in tables.items()}

    @contextmanager
    def load(self, archive: Path) -> Iterator[Mapping[str, int]]:
        """Load ``archive`` into the empty database; commits when the block ends without error.

        Yields the number of rows per table.

        Raises:
            BackupError: If the database is unreachable or not empty, or the archive does not fit
                the schema of its version.
        """
        with zipfile.ZipFile(archive) as zf, _connect(self._conninfo) as conn:
            manifest = _read_manifest(zf)
            version = manifest.schema_version
            if version > len(self._migrations):
                raise BackupError(_too_new("the archive", version, len(self._migrations)))
            if _columns(conn):
                raise BackupError("restore target database is not empty")
            _use_portable_text(conn)
            apply_migrations(conn, self._migrations[:version])
            current = _columns(conn)
            for name, table in manifest.tables.items():
                unknown = set(table.columns) - set(current.get(name, ()))
                if unknown:
                    raise BackupError(
                        f"schema version {version} has no column(s)"
                        f" {', '.join(sorted(unknown))} in {name}"
                    )
            for name in _load_order(conn, current):
                if name in manifest.tables:
                    _load_table(conn, zf, name, manifest.tables[name])
            apply_migrations(conn, self._migrations)
            yield {name: table.rows for name, table in manifest.tables.items()}


@contextmanager
def _connect(conninfo: str) -> Iterator[psycopg.Connection]:
    """One connection and transaction; database errors become ``BackupError``."""
    try:
        with psycopg.connect(conninfo, client_encoding="utf8") as conn:
            yield conn
    except psycopg.Error as error:
        raise BackupError(f"database: {error}") from error


def _too_new(what: str, version: int, supported: int) -> str:
    return f"{what} has schema version {version}, this version supports up to {supported}"


def _use_portable_text(conn: psycopg.Connection) -> None:
    """Make the text form of values independent of the settings of either server."""
    conn.execute("SET LOCAL timezone = 'UTC'")
    conn.execute("SET LOCAL datestyle = 'ISO, YMD'")
    conn.execute("SET LOCAL extra_float_digits = 1")


def _columns(conn: psycopg.Connection) -> dict[str, list[str]]:
    """Stored columns of every table in the current schema."""
    tables: dict[str, list[str]] = {}
    for table, column in conn.execute(_COLUMNS_SQL):
        tables.setdefault(table, []).append(column)
    return tables


def _load_order(conn: psycopg.Connection, tables: Mapping[str, object]) -> Iterator[str]:
    """``tables`` with every referenced table before the tables that refer to it."""
    graph: dict[str, set[str]] = {table: set() for table in tables}
    for table, referenced in conn.execute(_FOREIGN_KEYS_SQL):
        graph[table].add(referenced)
    return iter(tuple(TopologicalSorter(graph).static_order()))


def _load_table(conn: psycopg.Connection, zf: zipfile.ZipFile, name: str, table: _Table) -> None:
    with conn.cursor() as cursor:
        with (
            _open_entry(zf, _entry(name)) as part,
            cursor.copy(_copy(name, table.columns, "FROM STDIN")) as copy,
        ):
            for chunk in iter(lambda: part.read(_CHUNK), b""):
                copy.write(chunk)
        if cursor.rowcount != table.rows:
            raise BackupError(f"{name} has {cursor.rowcount} rows, expected {table.rows}")
    identifier = sql.Identifier(name)
    for column in table.columns:
        row = conn.execute(
            "SELECT pg_get_serial_sequence(quote_ident(%s), %s)", (name, column)
        ).fetchone()
        if row is not None and row[0] is not None:
            conn.execute(
                sql.SQL(
                    "SELECT setval(%s::regclass, max({c})) FROM {t} HAVING max({c}) IS NOT NULL"
                ).format(c=sql.Identifier(column), t=identifier),
                (row[0],),
            )


def _read_manifest(zf: zipfile.ZipFile) -> _Manifest:
    with _open_entry(zf, _MANIFEST) as handle:
        text = handle.read()
    try:
        version = json.loads(text)["format_version"]
        if version not in (1, FORMAT_VERSION):
            raise BackupError(f"database archive format {version} is not supported")
        return _Manifest.model_validate_json(text)
    except (ValueError, KeyError, TypeError, ValidationError):
        raise BackupError("the manifest of the database archive is unreadable") from None


def _open_entry(zf: zipfile.ZipFile, name: str) -> IO[bytes]:
    try:
        return zf.open(name)
    except KeyError:
        raise BackupError(f"the database archive lacks {name}") from None


def _entry(table: str) -> str:
    return f"tables/{table}.copy"


def _copy(table: str, columns: list[str], direction: str) -> sql.Composed:
    return sql.SQL("COPY {} ({}) " + direction).format(
        sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, columns))
    )


__all__ = ["CREATE_TABLE", "FORMAT_VERSION", "BackupError", "PostgresArchive"]
