"""has_fts_table's TTL cache: keyed on the probed file, conn-free when warm."""

import os
import sqlite3
import sys
from pathlib import PureWindowsPath
from types import SimpleNamespace
from urllib.parse import unquote, urlsplit

import pytest

from db import connection, fts


@pytest.fixture(autouse=True)
def clean_fts_cache():
    fts.invalidate_fts_cache()
    yield
    fts.invalidate_fts_cache()


def _library(tmp_path, name, with_fts):
    path = str(tmp_path / name)
    conn = sqlite3.connect(path)
    if with_fts:
        conn.execute("CREATE TABLE photos_fts (rowid INTEGER)")
    conn.commit()
    return conn


def test_each_library_gets_its_own_answer(tmp_path):
    with_fts = _library(tmp_path, "with.db", True)
    without_fts = _library(tmp_path, "without.db", False)
    try:
        assert fts.has_fts_table(with_fts) is True
        assert fts.has_fts_table(without_fts) is False
        assert fts.has_fts_table(with_fts) is True
    finally:
        with_fts.close()
        without_fts.close()


def test_missing_default_library_is_not_created_or_cached(tmp_path, monkeypatch):
    path = tmp_path / "library #100%.db"
    monkeypatch.setattr(fts, "DEFAULT_DB_PATH", str(path))

    assert fts.has_fts_table() is False
    assert not path.exists()

    _library(tmp_path, path.name, with_fts=True).close()
    assert fts.has_fts_table() is True


def test_an_inaccessible_library_preserves_the_open_error(tmp_path, monkeypatch):
    path = str(tmp_path / "offline.db")
    monkeypatch.setattr(fts, "DEFAULT_DB_PATH", path)
    # Resolve the cache key before simulating an inaccessible parent directory.
    fts._resolved_default_path()
    real_stat = os.stat

    def inaccessible(name, *args, **kwargs):
        if name == path:
            raise PermissionError(name)
        return real_stat(name, *args, **kwargs)

    opened = []

    def refuse_open(name, **kwargs):
        opened.append((name, kwargs))
        raise sqlite3.OperationalError("cannot open fixture database")

    # Replace only db.fts's references, not the os and sqlite3 modules themselves.
    monkeypatch.setattr(fts, "os", SimpleNamespace(stat=inaccessible, path=os.path))
    monkeypatch.setattr(fts, "sqlite3", SimpleNamespace(
        connect=refuse_open, Connection=sqlite3.Connection,
        Error=sqlite3.Error, OperationalError=sqlite3.OperationalError))
    with pytest.raises(sqlite3.OperationalError, match="cannot open fixture database"):
        fts.has_fts_table()
    # The probe opens read-only, so it can never create the library it checks.
    assert opened == [(connection.read_only_uri(path), {"uri": True})]


def test_unc_share_is_part_of_the_filename_in_the_read_only_uri():
    path = PureWindowsPath("//server/share/library #100%.db")
    uri = urlsplit(connection._uri_for(path))
    assert uri.netloc == ""
    assert unquote(uri.path) == path.as_posix()
    assert uri.query == "mode=ro"


@pytest.mark.skipif(sys.platform != "win32", reason="UNC admin shares are Windows-only")
def test_read_only_connection_opens_a_library_through_its_unc_share(tmp_path):
    _library(tmp_path, "unc.db", with_fts=True).close()
    drive, rest = os.path.splitdrive(str(tmp_path))
    unc = f"\\\\localhost\\{drive[0]}${rest}\\unc.db"
    if not os.path.exists(unc):
        pytest.skip(f"admin share is not reachable: {unc}")
    with connection.get_connection(unc, read_only=True) as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
    assert "photos_fts" in tables


def test_warm_path_opens_no_connection_for_a_non_sqlite3_caller(monkeypatch):
    """The gallery passes an aiosqlite connection from the event loop: a warm
    answer must come from the cache, never from a fresh blocking connect."""
    monkeypatch.setattr(fts, "_fts_available", True)
    monkeypatch.setattr(fts, "_fts_checked_path", os.path.realpath(fts.DEFAULT_DB_PATH))
    monkeypatch.setattr(fts, "_fts_checked_at", fts.time.monotonic())

    def refuse(*args, **kwargs):
        raise AssertionError("has_fts_table opened a connection on a warm cache")

    monkeypatch.setattr(fts.sqlite3, "connect", refuse)
    assert fts.has_fts_table(object()) is True
    assert fts.has_fts_table() is True


def test_a_relative_default_path_shares_the_sync_callers_cache_entry(tmp_path, monkeypatch):
    """DB_PATH unset leaves DEFAULT_DB_PATH relative while PRAGMA database_list
    is absolute: alternating sync and async callers must not evict each other,
    or the async gallery reopens the database on the event loop every time."""
    library = _library(tmp_path, "photo_scores_pro.db", True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(fts, "DEFAULT_DB_PATH", "photo_scores_pro.db")
    connects = []
    real_connect = fts.sqlite3.connect
    monkeypatch.setattr(fts.sqlite3, "connect",
                        lambda *args, **kwargs: connects.append(args) or real_connect(*args, **kwargs))
    try:
        for _ in range(5):
            assert fts.has_fts_table(library) is True
            assert fts.has_fts_table(object()) is True
    finally:
        library.close()
    assert connects == []


def test_in_memory_databases_never_share_an_answer():
    """Every in-memory database reports '' as its file: those answers are
    probed live, never cached under a shared key."""
    with_fts = sqlite3.connect(":memory:")
    without_fts = sqlite3.connect(":memory:")
    with_fts.execute("CREATE TABLE photos_fts (rowid INTEGER)")
    try:
        assert fts.has_fts_table(with_fts) is True
        assert fts.has_fts_table(without_fts) is False
        assert fts.has_fts_table(with_fts) is True
    finally:
        with_fts.close()
        without_fts.close()
