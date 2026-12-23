"""VACUUM keeps its working copy on disk beside the library, and fails safely."""

import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing, contextmanager
from pathlib import Path

import pytest

import database
import db.maintenance as maintenance
from db.schema import init_database
from db.thumbnails import thumbnail_sql
from tests.conftest import insert_photo, symlink_or_skip

_PHOTOS = 200
_BLOB = 20_000


@pytest.fixture
def library(tmp_path):
    folder = tmp_path / "library's folder"
    folder.mkdir()
    path = str(folder / 'library.db')
    init_database(path)
    with closing(sqlite3.connect(path)) as conn, conn:
        for i in range(_PHOTOS):
            insert_photo(conn, {'path': f'/p/{i}.jpg', 'filename': f'{i}.jpg', 'thumbnail': os.urandom(_BLOB)})
    return path


def _snapshot(path):
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        return conn.execute(f'SELECT path, {thumbnail_sql()} FROM photos ORDER BY path').fetchall()


def _temp_folders(folder):
    return sorted(name for name in os.listdir(folder) if name.startswith('.vacuum-'))


def _temp_files(folder):
    """SQLite temporary files currently open in a vacuum folder under ``folder``."""
    if sys.platform == 'win32':
        return [name for sub in _temp_folders(folder)
                for name in os.listdir(os.path.join(folder, sub)) if name.startswith('etilqs_')]
    # Unix unlinks a temporary file as soon as it opens it.
    prefix = os.path.join(os.path.realpath(folder), '.vacuum-')
    found = []
    for fd in os.listdir('/proc/self/fd'):
        try:
            target = os.readlink(f'/proc/self/fd/{fd}')
        except OSError:
            continue
        if target.startswith(prefix) and f'{os.sep}etilqs_' in target:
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
    assert _temp_folders(folder) == []
    assert _temp_directory_setting() == ''
    assert _snapshot(library) == before


def test_vacuum_asks_for_file_temp_storage(library, monkeypatch):
    statements = []
    connect = sqlite3.connect

    def traced(*args, **kwargs):
        conn = connect(*args, **kwargs)
        conn.set_trace_callback(statements.append)
        return conn

    monkeypatch.setattr(maintenance.sqlite3, 'connect', traced)

    maintenance.vacuum_database(library, verbose=False)

    before_vacuum = statements[:statements.index('VACUUM')]
    stores = [s for s in before_vacuum if s.startswith('PRAGMA temp_store =')]
    assert stores[-1] == 'PRAGMA temp_store = FILE'
    moves = [s for s in before_vacuum if s.startswith('PRAGMA temp_store_directory =')]
    beside = os.path.join(os.path.dirname(library), '.vacuum-')
    assert beside.replace("'", "''") in moves[-1]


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
        conn.execute('PRAGMA foreign_keys = ON')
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

    @contextmanager
    def spy(conn):
        with real(conn) as (database_file, ok):
            moved.append(os.path.dirname(database_file))
            yield database_file, ok

    monkeypatch.setattr(maintenance, '_temp_files_beside', spy)
    output = tmp_path / 'out' / 'viewer.db'
    output.parent.mkdir()

    maintenance.export_viewer_db(library, str(output), verbose=False)

    # The export builds in a private folder next to the destination.
    assert [os.path.dirname(folder) for folder in moved] == [str(output.parent)]
    assert _temp_directory_setting() == ''
    assert os.listdir(output.parent) == ['viewer.db']


@pytest.mark.skipif(sys.platform != 'win32', reason='the read-only folder attribute is a Windows one')
def test_vacuum_works_in_a_folder_with_the_read_only_attribute(library):
    folder = os.path.dirname(library)
    before = _snapshot(library)
    subprocess.run(['attrib', '+r', folder], check=True)
    try:
        assert os.stat(folder).st_file_attributes & 1, 'attrib did not set the flag'
        maintenance.vacuum_database(library, verbose=False)
        assert _temp_folders(folder) == []
    finally:
        subprocess.run(['attrib', '-r', folder], check=True)
    assert _snapshot(library) == before


def test_the_temporary_folder_name_stays_short(library):
    # The export vacuums inside its own private folder, and Windows limits a path to 260 characters.
    with closing(sqlite3.connect(library)) as conn, maintenance._temp_files_beside(conn):
        (name,) = _temp_folders(os.path.dirname(library))
    assert len(name) <= 16


def test_vacuum_leaves_the_folder_of_a_killed_run_alone(library):
    folder = os.path.dirname(library)
    stale = Path(folder, '.vacuum-deadbeef')
    stale.mkdir()
    (stale / 'etilqs_left').write_bytes(b'left behind')

    maintenance.vacuum_database(library, verbose=False)

    assert _temp_folders(folder) == [stale.name]
    assert (stale / 'etilqs_left').read_bytes() == b'left behind'


def test_vacuum_never_deletes_a_file_it_did_not_create(library, monkeypatch, caplog):
    folder = os.path.dirname(library)

    def intrude():
        for sub in _temp_folders(folder):
            Path(folder, sub, 'mine.txt').write_bytes(b'keep')
        return 0

    _on_vacuum_progress(monkeypatch, intrude)

    with caplog.at_level('WARNING', logger='facet.db_maintenance'):
        maintenance.vacuum_database(library, verbose=False)

    (kept,) = _temp_folders(folder)
    assert Path(folder, kept, 'mine.txt').read_bytes() == b'keep'
    assert 'Could not remove temporary directory' in caplog.text


def _refuse_mkdir(monkeypatch):
    real = os.mkdir

    def refuse(path, *args, **kwargs):
        if '.vacuum-' in str(path):
            raise PermissionError(13, 'Permission denied', path)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(maintenance.os, 'mkdir', refuse)


def test_vacuum_refuses_clearly_when_the_folder_cannot_be_written(library, monkeypatch):
    _refuse_mkdir(monkeypatch)
    before = Path(library).read_bytes()

    with pytest.raises(RuntimeError, match='no temporary folder can be created beside it'):
        maintenance.vacuum_database(library, verbose=False)

    assert Path(library).read_bytes() == before


@pytest.mark.skipif(sys.platform == 'win32' or os.geteuid() == 0,
                    reason='needs folder permissions that bind this user')
def test_vacuum_refuses_clearly_in_an_unwritable_folder(library):
    folder = os.path.dirname(library)
    before = Path(library).read_bytes()
    os.chmod(folder, 0o555)
    try:
        with pytest.raises(RuntimeError, match='no temporary folder can be created beside it'):
            maintenance.vacuum_database(library, verbose=False)
    finally:
        os.chmod(folder, 0o755)
    assert Path(library).read_bytes() == before


@pytest.mark.parametrize('command', ['--vacuum', '--optimize'])
def test_cli_reports_a_refusal_without_a_traceback(library, monkeypatch, caplog, command):
    _refuse_mkdir(monkeypatch)
    monkeypatch.setattr(database, '_hold_library_lock', lambda _args: None)
    monkeypatch.setattr(sys, 'argv', ['database.py', command, '--db', library])

    with caplog.at_level('ERROR', logger='facet.database'), pytest.raises(SystemExit) as stopped:
        database.main()

    assert stopped.value.code == 1
    assert 'no temporary folder can be created beside it' in caplog.text


def test_vacuum_goes_on_when_the_free_space_cannot_be_read(library, monkeypatch, caplog):
    def unreadable(_path):
        raise OSError(5, 'Input/output error')

    monkeypatch.setattr(maintenance.shutil, 'disk_usage', unreadable)
    before = _snapshot(library)

    with caplog.at_level('WARNING', logger='facet.db_maintenance'):
        maintenance.vacuum_database(library, verbose=False)

    assert 'Cannot read the free space' in caplog.text
    assert _snapshot(library) == before


def _spy_on_disk_usage(monkeypatch):
    probed = []
    real = shutil.disk_usage

    def spy(path):
        probed.append(str(path))
        return real(path)

    monkeypatch.setattr(maintenance.shutil, 'disk_usage', spy)
    return probed


def test_vacuum_uses_the_file_sqlite_reports_not_the_name_it_was_given(library, tmp_path, monkeypatch):
    # A symlink without a symlink: SQLite reports a file in another folder.
    elsewhere = tmp_path / 'other disk'
    elsewhere.mkdir()
    reported = str(elsewhere / 'library.db')
    created = []
    real_mkdir = os.mkdir
    connect = sqlite3.connect

    class Linked(sqlite3.Connection):
        def execute(self, sql, *args):
            if sql == 'PRAGMA database_list':
                return super().execute("SELECT 0, 'main', ?", (reported,))
            return super().execute(sql, *args)

    def mkdir(path, *args, **kwargs):
        created.append(os.path.dirname(path))
        return real_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(maintenance.sqlite3, 'connect', lambda *a, **kw: connect(*a, factory=Linked, **kw))
    monkeypatch.setattr(maintenance.os, 'mkdir', mkdir)
    probed = _spy_on_disk_usage(monkeypatch)

    maintenance.vacuum_database(library, verbose=False)

    assert created == [str(elsewhere)]
    assert probed == [str(elsewhere)]


@pytest.mark.skipif(sys.platform == 'win32',
                    reason="SQLite keeps a link's own name on Windows, and puts the WAL beside the link")
def test_vacuum_through_a_symlink_measures_the_disk_of_the_real_file(library, tmp_path, monkeypatch):
    elsewhere = tmp_path / 'links'
    elsewhere.mkdir()
    link = elsewhere / 'link.db'
    symlink_or_skip(link, library)
    probed = _spy_on_disk_usage(monkeypatch)

    maintenance.vacuum_database(str(link), verbose=False)

    assert probed == [os.path.realpath(os.path.dirname(library))]
    assert os.listdir(elsewhere) == ['link.db']
