"""A locked, full or read-only library ends a command with one sentence, and the next run completes the work."""

import argparse
import itertools
import os
import shutil
import sqlite3
import stat
from contextlib import closing
from pathlib import Path

import pytest

import database
import db.schema
import db.vec
import facet
from db import maintenance, thumbnails
from db.connection import HAS_SQLITE_VEC, load_sqlite_vec
from db.problems import database_problem
from db.schema import init_database, missing_photo_indexes
from facet import LIBRARY_JOB_MAINTENANCE
from tests._keyword_helpers import assign_path
from tests._released_library import PHOTOS, make_released_library


@pytest.fixture()
def library(tmp_path):
    db = str(tmp_path / 'library.db')
    make_released_library(db)
    return db


@pytest.fixture()
def lacks_an_index(tmp_path, monkeypatch):
    """A current library whose next ``database.py`` builds one index; the in-process lock is left out."""
    db = str(tmp_path / 'current.db')
    init_database(db)
    with closing(sqlite3.connect(db)) as conn:
        conn.execute('DROP INDEX idx_file_size')
        conn.execute('VACUUM')  # no free page to build it in
    monkeypatch.setattr(database, '_hold_library_lock', lambda args: None)
    return db


def _upgrade(db):
    facet.hold_library_lock_or_exit(db, LIBRARY_JOB_MAINTENANCE).release()


def _database_py(monkeypatch, db, *args):
    monkeypatch.setattr('sys.argv', ['database.py', '--db', db, *args])
    database.main()


def _refused(caplog, run, *args):
    """The one error line of a command that ended with exit code 1."""
    with pytest.raises(SystemExit) as ended:
        run(*args)
    assert ended.value.code == 1
    lines = [record.getMessage() for record in caplog.records if record.levelname == 'ERROR']
    assert len(lines) == 1 and '\n' not in lines[0]
    return lines[0]


def _assert_complete(db):
    assert not thumbnails.upgrade_pending_at(db)
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute('SELECT COUNT(*) FROM photos').fetchone()[0] == PHOTOS
        assert conn.execute('SELECT COUNT(*) FROM photo_thumbnails').fetchone()[0] == conn.execute(
            'SELECT COUNT(*) FROM photos WHERE thumbnail_bytes IS NOT NULL').fetchone()[0] > 0
        assert conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'


def _no_room(conn):
    pages = conn.execute('PRAGMA page_count').fetchone()[0]
    conn.execute(f'PRAGMA max_page_count = {pages}')


def _disk_full(*args):
    raise sqlite3.OperationalError('database or disk is full')


@pytest.fixture()
def held():
    """Another program with a write that does not end, as an older viewer in use."""
    others = []

    def hold(db):
        other = sqlite3.connect(db, isolation_level=None)
        others.append(other)
        other.execute('BEGIN IMMEDIATE')
        return other

    yield hold
    for other in others:
        other.close()


def test_an_upgrade_of_a_library_in_use(library, held, caplog):
    other = held(library)
    line = _refused(caplog, _upgrade, library)
    assert f'another program is using {library}' in line and 'run the same command again' in line
    other.close()
    _upgrade(library)
    _assert_complete(library)


@pytest.mark.parametrize('args', [(), ('--migrate-tags',)])
def test_database_py_on_a_library_in_use(lacks_an_index, held, monkeypatch, caplog, args):
    other = held(lacks_an_index)
    assert 'Close it' in _refused(caplog, _database_py, monkeypatch, lacks_an_index, *args)
    other.close()
    _database_py(monkeypatch, lacks_an_index, *args)


@pytest.mark.parametrize('step', ['schema', 'copy', 'thumbnails'])
def test_a_disk_that_gets_full_during_the_upgrade(library, monkeypatch, caplog, step):
    monkeypatch.setattr(thumbnails, 'MOVE_BATCH_PHOTOS', 5)
    with monkeypatch.context() as full:
        if step == 'schema':
            real_pragmas = db.schema.apply_pragmas
            full.setattr(db.schema, 'apply_pragmas', lambda conn: (real_pragmas(conn), _no_room(conn)))
        else:
            name = {'copy': '_rewrite_photos', 'thumbnails': '_empty_old_table'}[step]
            real = getattr(thumbnails, name)
            full.setattr(thumbnails, name, lambda conn, *args: (_no_room(conn), real(conn, *args)))
        line = _refused(caplog, _upgrade, library)
    assert f'no space left on the disk for {library}: 0.3 GB must be free there' in line
    _upgrade(library)
    _assert_complete(library)


def test_database_py_on_a_full_disk(lacks_an_index, monkeypatch, caplog):
    with monkeypatch.context() as full:
        real = db.schema.create_photo_indexes
        full.setattr(db.schema, 'create_photo_indexes', lambda conn: (_no_room(conn), real(conn)))
        line = _refused(caplog, _database_py, full, lacks_an_index)
    assert f'no space left on the disk for {lacks_an_index}: 0.3 GB must be free there' in line
    _database_py(monkeypatch, lacks_an_index)
    with closing(sqlite3.connect(lacks_an_index)) as conn:
        assert missing_photo_indexes(conn) == []


def test_a_read_only_library(library, caplog):
    os.chmod(library, stat.S_IREAD)
    try:
        if os.access(library, os.W_OK):
            pytest.skip('this account writes to read-only files')
        line = _refused(caplog, _upgrade, library)
    finally:
        os.chmod(library, stat.S_IREAD | stat.S_IWRITE)
    assert f'{library} cannot be written' in line and 'write access' in line
    _upgrade(library)
    _assert_complete(library)


def test_a_lock_file_that_cannot_be_written(library, monkeypatch, caplog):
    lock_file = Path(library).parent / '.facet_cache' / 'library.lock'
    lock_file.mkdir(parents=True)   # opening it fails as a read-only file does
    line = _refused(caplog, _database_py, monkeypatch, library)
    assert str(lock_file) in line and 'write access' in line
    assert facet.LIBRARY_LOCK_OVERRIDE_FLAG not in line   # an option of facet.py only
    lock_file.rmdir()
    _upgrade(library)
    _assert_complete(library)


def test_a_folder_that_does_not_exist(tmp_path, monkeypatch, caplog):
    missing = tmp_path / 'typo'
    line = _refused(caplog, _database_py, monkeypatch, str(missing / 'library.db'), '--stats-info')
    assert f'the folder {missing} does not exist' in line and 'write access' not in line


@pytest.mark.parametrize('problem', ['output in use', 'full disk'])
def test_an_export_that_cannot_be_written_does_not_blame_the_library(library, held, tmp_path, monkeypatch, caplog, problem):
    monkeypatch.setattr(database, '_hold_library_lock', lambda args: None)
    output = str(tmp_path / 'viewer.db')
    if problem == 'full disk':
        monkeypatch.setattr(thumbnails, '_upgrade_library', _disk_full)
    else:
        thumbnails.upgrade_library(library)
        _database_py(monkeypatch, library, '--export-viewer-db', output)
        held(output)
    with open(library, 'rb') as file:
        before = file.read()
    line = _refused(caplog, _database_py, monkeypatch, library, '--export-viewer-db', output)
    assert f'the viewer database {output} was not updated' in line and 'Close the programs' in line
    assert 'finished steps' not in line
    with open(library, 'rb') as file:
        assert file.read() == before


@pytest.mark.parametrize('case', ['needs the upgrade', 'little space', 'no folder'])
def test_an_export_that_stops_for_another_reason_names_it(library, tmp_path, monkeypatch, caplog, case):
    monkeypatch.setattr(database, '_hold_library_lock', lambda args: None)
    output, expected = str(tmp_path / 'viewer.db'), 'needs a one-time upgrade first'
    if case == 'needs the upgrade':
        init_database(output)
    elif case == 'little space':
        monkeypatch.setattr(maintenance, 'check_disk_space', lambda *args, **kwargs: (False, 1, 2))
        expected = 'Not enough free space'
    else:
        output = expected = str(tmp_path / 'typo' / 'viewer.db')
    line = _refused(caplog, _database_py, monkeypatch, library, '--export-viewer-db', output)
    assert expected in line and 'Close the programs' not in line


def test_an_export_that_fails_for_a_fault_of_facet_keeps_its_traceback(library, tmp_path, monkeypatch):
    def broken(*args, **kwargs):
        raise sqlite3.OperationalError('no such table: photos')

    monkeypatch.setattr(database, '_hold_library_lock', lambda args: None)
    monkeypatch.setattr(database, 'export_viewer_db', broken)
    with pytest.raises(sqlite3.OperationalError):
        _database_py(monkeypatch, library, '--export-viewer-db', str(tmp_path / 'viewer.db'))


def _write(db, *statements):
    with closing(sqlite3.connect(db)) as conn, conn:
        for sql, *params in statements:
            conn.execute(sql, params)


def _photo(path):
    return ('INSERT INTO photos (path, filename) VALUES (?, ?)', path, path[1:])


def _ignored(ignore_id, path):
    return ('INSERT INTO ignored_face_detections (ignore_id, source, updated_at, face_id, photo_path, face_index, '
            "embedding) VALUES (?, '{}', 1, 1, ?, 0, X'')", ignore_id, path)


def _manual_face(path):
    return ('INSERT INTO faces (photo_path, face_index, embedding, is_manual, manual_key) '
            "VALUES (?, -1, X'', 1, 'key')", path)


_ORPHAN = ('INSERT INTO photo_tags (photo_path, tag) VALUES (?, ?)', '/gone.jpg', 'sky')


def _same_file(source, output):
    return source


def _orphan_in_the_library(source, output):
    _write(source, _ORPHAN)


def _orphan_new_since_the_last_export(source, output):
    maintenance.export_viewer_db(source, output, verbose=False)
    _write(source, _ORPHAN)


def _orphan_in_the_viewer_database(source, output):
    maintenance.export_viewer_db(source, output, verbose=False)
    _write(output, ('INSERT INTO faces (photo_path, face_index, embedding) VALUES (?, 0, ?)', '/gone.jpg', b''))


def _originals_offline(source, output):
    maintenance.export_viewer_db(source, output, verbose=False)
    _write(output, _ignored('a', '/a.jpg'))


def _ignored_identity_reused(source, output):
    maintenance.export_viewer_db(source, output, verbose=False)
    _write(source, _ignored('a', '/a.jpg'))
    _write(output, _photo('/b.jpg'), _ignored('a', '/b.jpg'))


def _manual_face_key_reused(source, output):
    maintenance.export_viewer_db(source, output, verbose=False)
    _write(source, _manual_face('/a.jpg'))
    _write(output, _photo('/b.jpg'), _manual_face('/b.jpg'))


def _unreadable_thumbnail(source, output):
    maintenance.export_viewer_db(source, output, verbose=False)
    _write(source, _photo('/new.jpg'))
    with closing(sqlite3.connect(source)) as conn, conn:
        thumbnails.save_thumbnails(conn, [('/new.jpg', b'not a picture')])


def _keyword_conflict(source, output):
    maintenance.export_viewer_db(source, output, verbose=False)
    for path in (output, source):
        with closing(sqlite3.connect(path)) as conn, conn:
            assign_path(conn, '/a.jpg', ['Independent'])


def _damaged_viewer_database(source, output):
    maintenance.export_viewer_db(source, output, verbose=False)
    _write(output, ('CREATE TABLE extra (x INTEGER CHECK (x > 0))',), ('PRAGMA ignore_check_constraints = ON',),
           ('INSERT INTO extra VALUES (-1)',))


@pytest.fixture()
def current(tmp_path, monkeypatch):
    """A current library with one photo and where to export it; the in-process lock is left out."""
    source, output = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    init_database(source)
    _write(source, _photo('/a.jpg'))
    monkeypatch.setattr(database, '_hold_library_lock', lambda args: None)
    return source, output


@pytest.mark.parametrize('arrange, expected', [
    (_same_file, 'Source and output cannot use the same database'),
    (_orphan_in_the_library, 'rows in photo_tags reference a missing parent row'),
    (_orphan_new_since_the_last_export, 'rows in photo_tags reference a missing parent row'),
    (_orphan_in_the_viewer_database, 'rows in faces reference a missing parent row'),
    (_originals_offline, 'Mount the original photos'),
    (_ignored_identity_reused, 'Ignored detection identity belongs to different photos'),
    (_manual_face_key_reused, 'Manual face key belongs to different photos'),
    (_unreadable_thumbnail, 'Cannot export thumbnail for /new.jpg'),
    (_keyword_conflict, 'keyword definitions conflict'),
    (_damaged_viewer_database, "Viewer export validation failed: [('CHECK constraint failed in extra',)]"),
])
def test_an_export_that_facet_refuses_says_why_in_one_line(current, monkeypatch, caplog, arrange, expected):
    source, output = current
    output = arrange(source, output) or output
    caplog.clear()
    line = _refused(caplog, _database_py, monkeypatch, source, '--export-viewer-db', output)
    assert f'the viewer database {output} was not updated' in line and expected in line
    assert 'Close the programs' not in line


@pytest.mark.skipif(not HAS_SQLITE_VEC, reason='sqlite-vec is not installed')
@pytest.mark.parametrize('cause, stops', [
    ('database or disk is full', True),
    ('no such table: photos_vec', False),
])
def test_an_export_whose_vector_index_cannot_be_written(current, monkeypatch, caplog, cause, stops):
    source, output = current
    with closing(sqlite3.connect(source)) as conn, conn:
        load_sqlite_vec(conn)
        conn.execute('CREATE VIRTUAL TABLE IF NOT EXISTS photos_vec USING vec0(path TEXT PRIMARY KEY, embedding float[2])')
    maintenance.export_viewer_db(source, output, verbose=False)

    def fail(*args):
        raise sqlite3.OperationalError(cause)

    monkeypatch.setattr(db.vec, 'delete_vec_rows', fail)
    caplog.clear()
    if stops:
        line = _refused(caplog, _database_py, monkeypatch, source, '--export-viewer-db', output)
        assert f'was not updated: {cause}' in line and 'Close the programs' in line
    else:
        with pytest.raises(sqlite3.DatabaseError, match='photos_vec'):
            _database_py(monkeypatch, source, '--export-viewer-db', output)


def test_a_copy_that_another_program_blocks_says_so(library, monkeypatch):
    class Blocked:
        def backup(self, destination, *, pages, progress, sleep):
            for _ in range(2):
                progress(5, 1, 1)

    monkeypatch.setattr(maintenance.time, 'monotonic', itertools.count(0, 10).__next__)
    with pytest.raises(sqlite3.OperationalError) as stopped:
        maintenance._sqlite_backup(Blocked(), None, pages=-1)
    assert f'another program is using {library}' in database_problem(stopped.value, library)


def test_a_copy_on_python_3_10_which_names_no_sqlite_codes(monkeypatch):
    for name in ('SQLITE_BUSY', 'SQLITE_LOCKED'):
        monkeypatch.delattr(sqlite3, name, raising=False)
    with closing(sqlite3.connect(':memory:')) as source, closing(sqlite3.connect(':memory:')) as copy:
        source.execute('CREATE TABLE photos (path TEXT)')
        maintenance._sqlite_backup(source, copy, pages=-1)
        assert copy.execute('SELECT COUNT(*) FROM photos').fetchone()[0] == 0


def test_a_folder_this_account_may_not_open(tmp_path, monkeypatch):
    def denied(self, **kwargs):
        raise PermissionError(13, 'Permission denied', str(self))

    monkeypatch.setattr(Path, 'stat', denied)
    problem = database_problem(sqlite3.OperationalError('unable to open database file'), tmp_path / 'library.db')
    assert 'write access' in problem


def test_the_schema_step_of_upgrade_db(library, monkeypatch, caplog):
    thumbnails.upgrade_library(library)
    args = argparse.Namespace(db=library, dry_run=False, force_library_lock=False)

    def locked(db_path):
        raise sqlite3.OperationalError('database is locked')

    monkeypatch.setattr(facet, 'init_database', locked)
    assert 'Close it' in _refused(caplog, facet._upgrade_db_schema, args, library)
    facet.LibraryLock(library, kind=LIBRARY_JOB_MAINTENANCE).acquire().release()


def test_another_error_keeps_its_traceback(lacks_an_index, monkeypatch):
    def broken(*args, **kwargs):
        raise sqlite3.OperationalError('database table is locked')

    monkeypatch.setattr(database, 'init_database', broken)
    with pytest.raises(sqlite3.OperationalError):
        _database_py(monkeypatch, lacks_an_index)


@pytest.mark.parametrize('dry_run', [False, True])
def test_the_face_crop_conversion_names_the_backup_before_it_writes(library, monkeypatch, caplog, dry_run):
    thumbnails.upgrade_library(library)
    caplog.set_level('INFO')
    caplog.clear()
    monkeypatch.setattr(database, '_hold_library_lock', lambda args: None)
    shutil.copy(library, library + '.backup-20260101-000000-abcdef01')
    _database_py(monkeypatch, library, '--shrink-face-thumbnails', *(['--dry-run'] if dry_run else []))
    lines = [record.getMessage() for record in caplog.records]
    assert any('.backup-20260101-000000-abcdef01' in line for line in lines[:1]) is not dry_run
