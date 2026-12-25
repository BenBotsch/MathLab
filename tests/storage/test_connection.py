"""Stores share pooled connections instead of opening one per call (F-00.12)."""

import os

import psycopg
import pytest

from mathlab.storage.connection import close_pools, connect

URL = os.environ.get("MATHLAB_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")


def backend_pid() -> int:
    assert URL is not None
    with connect(URL) as conn:
        row = conn.execute("SELECT pg_backend_pid()").fetchone()
    assert row is not None
    return int(row[0])


def test_consecutive_calls_reuse_one_server_connection() -> None:
    close_pools()
    first = backend_pid()
    assert {backend_pid() for _ in range(50)} == {first}


def test_a_terminated_connection_is_replaced() -> None:
    assert URL is not None
    pid = backend_pid()
    with psycopg.connect(URL, autocommit=True) as admin:
        admin.execute("SELECT pg_terminate_backend(%s)", (pid,))
    assert backend_pid() != pid


def test_block_commits_on_success_and_rolls_back_on_error() -> None:
    assert URL is not None
    with connect(URL) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS pool_probe (n int)")
        conn.execute("DELETE FROM pool_probe")
    with connect(URL) as conn:
        conn.execute("INSERT INTO pool_probe VALUES (1)")
    with pytest.raises(RuntimeError), connect(URL) as conn:
        conn.execute("INSERT INTO pool_probe VALUES (2)")
        raise RuntimeError("abort")
    with connect(URL) as conn:
        rows = conn.execute("SELECT n FROM pool_probe ORDER BY n").fetchall()
        conn.execute("DROP TABLE pool_probe")
    assert rows == [(1,)]
