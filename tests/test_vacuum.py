"""VACUUM keeps its working copy on disk beside the library, and fails safely."""

import os
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest

import db.maintenance as maintenance
from db.schema import init_database

_PHOTOS = 200
_BLOB = 20_000


@pytest.fixture
def library(tmp_path):
    folder = tmp_path / "library's folder"
    folder.mkdir()
    path = str(folder / 'library.db')
    init_database(path)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executemany(
            'INSERT INTO photos (path, filename, thumbnail) VALUES (?, ?, ?)',
            [(f'/p/{i}.jpg', f'{i}.jpg', os.urandom(_BLOB)) for i in range(_PHOTOS)])
    return path


def _snapshot(path):
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        return conn.execute('SELECT path, thumbnail FROM photos ORDER BY path').fetchall()


def _temp_files(folder):
    """SQLite temporary files currently open in ``folder``."""
    if sys.platform == 'win32':
        return [name for name in os.listdir(folder) if name.startswith('etilqs_')]
    # Unix unlinks a temporary file as soon as it opens it.
    found = []
    for fd in os.listdir('/proc/self/fd'):
        try:
            target = os.readlink(f'/proc/self/fd/{fd}')
        except OSError:
            continue
        if target.startswith(os.path.join(os.path.realpath(folder), 'etilqs_')):
            found.append(target)
    return found


def _on_vacuum_progress(monkeypatch, callback):
    """Call ``callback`` while VACUUM runs, with a page cache small enough to spill."""
    real = maintenance.apply_pragmas

    def patched(conn):
        real(conn)
        conn.execute('PRAGMA cache_size = -200')
        conn.set_progress_handler(callback, 100)

    monkeypatch.setattr(maintenance, 'apply_pragmas', patched)


def _temp_directory_setting():
    with closing(sqlite3.connect(':memory:')) as conn:
        row = conn.execute('PRAGMA temp_store_directory').fetchone()
        return row[0] if row else ''


@pytest.mark.skipif(sys.platform == 'darwin', reason='no way to list unlinked temporary files')
def test_vacuum_writes_its_copy_to_a_file_beside_the_database(library, monkeypatch):
    folder = os.path.dirname(library)
    seen = []
    _on_vacuum_progress(monkeypatch, lambda: seen.extend(_temp_files(folder)) or 0)
    before = _snapshot(library)

    maintenance.vacuum_database(library, verbose=False)

    assert seen, 'no temporary file beside the database while VACUUM ran'
    assert _temp_files(folder) == []
    assert not [name for name in os.listdir(folder) if name.startswith('etilqs_')]
    assert _temp_directory_setting() == ''
    assert _snapshot(library) == before


def test_vacuum_asks_for_file_temp_storage(library, monkeypatch):
    statements = []
    real = maintenance.apply_pragmas

    def patched(conn):
        conn.set_trace_callback(statements.append)
        real(conn)

    monkeypatch.setattr(maintenance, 'apply_pragmas', patched)

    maintenance.vacuum_database(library, verbose=False)

    before_vacuum = statements[:statements.index('VACUUM')]
    stores = [s for s in before_vacuum if s.startswith('PRAGMA temp_store =')]
    assert stores[-1] == 'PRAGMA temp_store = FILE'
    moves = [s for s in before_vacuum if s.startswith('PRAGMA temp_store_directory =')]
    assert os.path.dirname(library).replace("'", "''") in moves[-1]


def test_vacuum_refuses_without_room_for_two_copies(library, monkeypatch):
    size = os.path.getsize(library)
    # Room for one copy of the data, not for the copy and the write-ahead log.
    monkeypatch.setattr(maintenance.shutil, 'disk_usage',
                        lambda _path: shutil._ntuple_diskusage(size * 4, size * 2.5, int(size * 1.5)))
    before = Path(library).read_bytes()
    statements = []
    real = maintenance.apply_pragmas

    def patched(conn):
        conn.set_trace_callback(statements.append)
        real(conn)

    monkeypatch.setattr(maintenance, 'apply_pragmas', patched)

    with pytest.raises(RuntimeError, match='Not enough free space to vacuum'):
        maintenance.vacuum_database(library, verbose=False)

    assert 'VACUUM' not in statements
    assert Path(library).read_bytes() == before
    assert _temp_directory_setting() == ''


def test_vacuum_space_check_ignores_free_pages(library, monkeypatch):
    with closing(sqlite3.connect(library)) as conn, conn:
        conn.execute("DELETE FROM photos WHERE path != '/p/0.jpg'")
    size = os.path.getsize(library)
    monkeypatch.setattr(maintenance.shutil, 'disk_usage',
                        lambda _path: shutil._ntuple_diskusage(size * 4, size * 3, size))

    old_size, new_size = maintenance.vacuum_database(library, verbose=False)

    assert new_size < old_size / 2


def test_failed_vacuum_leaves_the_database_and_folder_as_they_were(library, monkeypatch):
    folder = os.path.dirname(library)
    before = _snapshot(library)
    files_before = sorted(os.listdir(folder))
    calls = []

    def interrupt():
        # Half-way: once the temporary copy is on disk (not listable on macOS).
        if sys.platform == 'darwin' or _temp_files(folder):
            calls.append(None)
        return 1 if len(calls) > 3 else 0

    _on_vacuum_progress(monkeypatch, interrupt)

    with pytest.raises(sqlite3.OperationalError, match='interrupted'):
        maintenance.vacuum_database(library, verbose=False)

    assert sorted(os.listdir(folder)) == files_before
    assert _temp_directory_setting() == ''
    assert _snapshot(library) == before


def test_viewer_export_vacuums_beside_its_output(library, tmp_path, monkeypatch):
    moved = []
    real = maintenance._temp_files_beside

    def spy(conn, db_path):
        moved.append(os.path.dirname(db_path))
        return real(conn, db_path)

    monkeypatch.setattr(maintenance, '_temp_files_beside', spy)
    output = tmp_path / 'out' / 'viewer.db'
    output.parent.mkdir()

    maintenance.export_viewer_db(library, str(output), verbose=False)

    # The export builds in a private folder next to the destination.
    assert [os.path.dirname(folder) for folder in moved] == [str(output.parent)]
    assert _temp_directory_setting() == ''
