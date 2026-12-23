"""Kept read-only connections for the small, frequent reads of the image routes.

Opening a connection makes SQLite parse the whole schema (334 objects on a real
library, 4-5 ms), and parallel opens in one process queue on SQLite's allocator
lock, so six browser requests cost ~50 ms each before reading a byte. A kept
connection reads a thumbnail in well under a millisecond.

* Every borrow compares the file's identity with the one the idle connections
  were opened on, so a replaced or overwritten database is reopened.
* No mmap and SQLite's default 2 MB page cache: a mapping kept between requests
  would crash the process (SIGBUS) if the file were truncated in place.
* A borrower that raises has its connection closed, never reused: an unfinished
  statement would pin a read transaction and stall the WAL checkpoint.
* The lifespan closes the pool before its final checkpoint, like the
  change-token sentinels.
"""

import os
import sqlite3
import threading
from contextlib import contextmanager

# A browser opens six connections per origin. Extra borrowers open their own
# connection and close it on return, so a burst never waits here.
_MAX_IDLE = 8

_lock = threading.Lock()
_idle: list[sqlite3.Connection] = []
_identity: tuple | None = None


def _file_identity(path: str) -> tuple:
    st = os.stat(path)
    return path, st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


def _close_all(connections: list[sqlite3.Connection]) -> None:
    for conn in connections:
        conn.close()


def _open(path: str) -> sqlite3.Connection:
    from db.connection import read_only_uri
    conn = sqlite3.connect(read_only_uri(path), uri=True, timeout=5.0,
                           isolation_level=None, check_same_thread=False)
    conn.execute("PRAGMA mmap_size = 0")
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def get_read_db():
    """Borrow a read-only connection: one autocommit SELECT at a time, rows fetched before leaving."""
    global _identity, _idle
    from api import database
    path = os.fspath(database.DEFAULT_DB_PATH)
    identity = _file_identity(path)
    stale: list[sqlite3.Connection] = []
    with _lock:
        if identity != _identity:
            stale, _idle, _identity = _idle, [], identity
        conn = _idle.pop() if _idle else None
    _close_all(stale)
    if conn is None:
        conn = _open(path)
    try:
        yield conn
    except BaseException:
        conn.close()
        raise
    with _lock:
        keep = identity == _identity and len(_idle) < _MAX_IDLE
        if keep:
            _idle.append(conn)
    if not keep:
        conn.close()


def close_read_pool() -> None:
    """Close the idle connections; one still borrowed is closed on return. Idempotent."""
    global _identity, _idle
    with _lock:
        stale, _idle, _identity = _idle, [], None
    _close_all(stale)
