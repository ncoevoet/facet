"""The image routes' kept read-only connections (api/read_pool.py)."""

import os
import shutil
import sqlite3
import sys
import threading
import time

import pytest

from api import database, read_pool
from db.schema import init_database

_READ = "SELECT filename FROM photos WHERE path = '/a.jpg'"


def _make_db(path, filename):
    init_database(str(path))
    conn = sqlite3.connect(path)
    conn.execute("INSERT INTO photos (path, filename) VALUES ('/a.jpg', ?)", (filename,))
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    return str(path)


def _read():
    with read_pool.get_read_db() as conn:
        return conn.execute(_READ).fetchone()["filename"]


@pytest.fixture()
def library(tmp_path, monkeypatch):
    path = _make_db(tmp_path / "library.db", "old")
    monkeypatch.setattr(database, "DEFAULT_DB_PATH", path)
    read_pool.close_read_pool()
    yield path
    read_pool.close_read_pool()


def test_a_connection_is_reused_and_sees_later_commits(library):
    with read_pool.get_read_db() as first:
        first.execute(_READ).fetchone()
    writer = sqlite3.connect(library)
    writer.execute("UPDATE photos SET filename = 'new'")
    writer.commit()
    with read_pool.get_read_db() as second:
        assert second is first
        assert second.execute(_READ).fetchone()["filename"] == "new"
    writer.close()


def test_a_borrowed_connection_cannot_write(library):
    with pytest.raises(sqlite3.OperationalError, match="readonly"), read_pool.get_read_db() as conn:
        conn.execute("UPDATE photos SET filename = 'x'")


@pytest.mark.skipif(sys.platform == "win32", reason="an open database cannot be replaced on Windows")
@pytest.mark.parametrize("replace", [os.replace, shutil.copyfile])
def test_a_replaced_database_is_reopened(library, tmp_path, replace):
    assert _read() == "old"
    replace(_make_db(tmp_path / "restored.db", "restored"), library)
    assert _read() == "restored"


def test_idle_connections_are_bounded_and_do_not_block_a_checkpoint(library):
    borrowers = read_pool._MAX_IDLE + 4
    barrier = threading.Barrier(borrowers)

    def borrow():
        with read_pool.get_read_db() as conn:
            barrier.wait(timeout=30)
            conn.execute(_READ).fetchone()

    threads = [threading.Thread(target=borrow) for _ in range(borrowers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(read_pool._idle) == read_pool._MAX_IDLE
    writer = sqlite3.connect(library)
    writer.execute("UPDATE photos SET filename = 'new'")
    writer.commit()
    assert writer.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0
    writer.close()


def test_a_connection_whose_borrower_raised_is_not_kept(library):
    with pytest.raises(ValueError), read_pool.get_read_db() as conn:
        raise ValueError
    assert read_pool._idle == []
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute(_READ)


def test_a_connection_borrowed_across_a_close_is_closed_on_return(library):
    with read_pool.get_read_db():
        read_pool.close_read_pool()
    assert read_pool._idle == []


def test_shutdown_leaves_no_wal_behind(library):
    from fastapi.testclient import TestClient

    from api import create_app
    with TestClient(create_app()) as client:
        client.get("/thumbnail", params={"path": "/a.jpg"})
        # SQLite fails an UPDATE that is prepared while the build changes the schema.
        client.app.state.index_build.wait()
        writer = sqlite3.connect(library)
        writer.execute("UPDATE photos SET filename = 'new'")
        writer.commit()
        writer.close()
    # A startup thread may still be closing its own connection.
    deadline = time.monotonic() + 5
    while os.path.exists(library + "-wal") and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not os.path.exists(library + "-wal")
