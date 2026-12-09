"""Shared PostgreSQL connections for the stores (F-00.12).

Every store used to open a new TCP connection per call. On Windows a closed client connection
stays in TIME_WAIT for about two minutes, so a busy server or the full test suite ran out of
ephemeral ports (``Address already in use``, WSA 10048). ``connect`` hands out connections from
one pool per connection string instead, shared by every store of the process.

``connect`` behaves like ``psycopg.connect`` used as a context manager: the block runs in a
transaction that commits on success and rolls back on an exception, and the connection goes back
to the pool afterwards. Pools are created lazily, keep no idle connection open beyond
``max_idle`` and are closed at interpreter exit. Each connection is checked before it is handed
out, so a restarted database server does not leave broken connections in the pool.
"""

import atexit
import threading
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg_pool import ConnectionPool

MAX_SIZE = 8
"""Connections per pool; the stores hold a connection only for one short statement block."""

MAX_IDLE_SECONDS = 60.0

_pools: dict[str, ConnectionPool] = {}
_lock = threading.Lock()


def _pool(conninfo: str) -> ConnectionPool:
    with _lock:
        pool = _pools.get(conninfo)
        if pool is None:
            pool = ConnectionPool(
                conninfo,
                min_size=0,
                max_size=MAX_SIZE,
                max_idle=MAX_IDLE_SECONDS,
                check=ConnectionPool.check_connection,
                open=True,
                name="mathlab",
            )
            _pools[conninfo] = pool
        return pool


@contextmanager
def connect(conninfo: str) -> Iterator[psycopg.Connection]:
    """A pooled connection for one transaction block, like ``with psycopg.connect(...)``."""
    with _pool(conninfo).connection() as conn:
        yield conn


def close_pools() -> None:
    """Close every pool; later calls of ``connect`` open new ones."""
    with _lock:
        pools = list(_pools.values())
        _pools.clear()
    for pool in pools:
        pool.close()


atexit.register(close_pools)

__all__ = ["close_pools", "connect"]
