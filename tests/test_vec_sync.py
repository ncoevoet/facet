"""Writing the vector index must not read all of it."""
import sqlite3
from contextlib import closing, contextmanager

import numpy as np
import pytest

from db.connection import HAS_SQLITE_VEC, load_sqlite_vec
from db.maintenance import cleanup_missing_photos, export_viewer_db
from db.schema import init_database
from db.vec import delete_vec_rows, sync_vec_batch

pytestmark = pytest.mark.skipif(not HAS_SQLITE_VEC, reason='sqlite-vec is not installed')

PATHS = [f'/photos/{n}.jpg' for n in range(6)]


def _vector(value):
    return np.full(768, value, dtype=np.float32).tobytes()


@pytest.fixture
def library(tmp_path):
    db_path = str(tmp_path / 'library.db')
    init_database(db_path)
    conn = sqlite3.connect(db_path)
    load_sqlite_vec(conn)
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'photos_vec'").fetchone():
        conn.execute('CREATE VIRTUAL TABLE photos_vec USING vec0('
                     'path TEXT PRIMARY KEY, embedding float[768] distance_metric=cosine)')
    conn.executemany('INSERT INTO photos (path, filename) VALUES (?, ?)', [(p, p[-5:]) for p in PATHS])
    conn.executemany('INSERT INTO photos_vec (path, embedding) VALUES (?, ?)', [(p, _vector(1)) for p in PATHS])
    conn.commit()
    yield conn
    conn.close()


@pytest.fixture
def deletes(monkeypatch):
    """The statements ``delete_vec_rows`` runs, whoever calls it."""
    statements = []

    def traced(conn, paths):
        conn.set_trace_callback(statements.append)
        delete_vec_rows(conn, paths)
        conn.set_trace_callback(None)

    monkeypatch.setattr('db.vec.delete_vec_rows', traced)
    return statements


def _stored(conn):
    return dict(conn.execute('SELECT path, embedding FROM photos_vec'))


def _plan(conn, sql):
    return [row[3] for row in conn.execute('EXPLAIN QUERY PLAN ' + sql)]


def _assert_deletes_look_up_one_row(conn, statements):
    one_row = _plan(conn, "DELETE FROM photos_vec WHERE path = 'x'")
    assert one_row != _plan(conn, "DELETE FROM photos_vec WHERE path IN ('x', 'y')")
    deletes = [sql for sql in statements if sql.startswith('DELETE FROM photos_vec')]
    assert deletes
    for sql in deletes:
        assert _plan(conn, sql) == one_row, sql


def test_a_batch_replaces_and_adds_vectors_without_a_scan(library, deletes):
    sync_vec_batch(library, [(PATHS[0], _vector(2)), (PATHS[1], _vector(3)), ('/photos/new.jpg', _vector(4))])

    assert _stored(library) == {
        PATHS[0]: _vector(2), PATHS[1]: _vector(3), '/photos/new.jpg': _vector(4),
        **{path: _vector(1) for path in PATHS[2:]}}
    _assert_deletes_look_up_one_row(library, deletes)


def test_purged_photos_leave_the_index(library, deletes, tmp_path):
    kept = tmp_path / 'kept.jpg'
    kept.touch()
    library.execute('INSERT INTO photos (path, filename) VALUES (?, ?)', (str(kept), kept.name))
    sync_vec_batch(library, [(str(kept), _vector(5))])
    library.commit()
    deletes.clear()

    cleanup_missing_photos(str(tmp_path / 'library.db'), force=True, verbose=False, purge=True)

    assert _stored(library) == {str(kept): _vector(5)}
    _assert_deletes_look_up_one_row(library, deletes)


def test_a_photo_deleted_in_the_viewer_leaves_the_index(library, deletes, tmp_path, edition_client, monkeypatch):
    gone = str(tmp_path / 'gone.jpg')
    library.execute('INSERT INTO photos (path, filename) VALUES (?, ?)', (gone, 'gone.jpg'))
    sync_vec_batch(library, [(gone, _vector(5))])
    library.commit()
    deletes.clear()

    @contextmanager
    def library_db():
        with closing(sqlite3.connect(tmp_path / 'library.db')) as conn:
            conn.row_factory = sqlite3.Row
            yield conn

    monkeypatch.setattr('api.routers.export.get_db', library_db)
    monkeypatch.setattr('api.routers.export.VIEWER_CONFIG', {'cull': {'allow_trash': True}})
    response = edition_client.post(
        '/api/photo/delete', json={'paths': [gone], 'remove_missing': True, 'dry_run': False})

    assert response.json()['removed_missing'] == [gone]
    assert _stored(library) == {path: _vector(1) for path in PATHS}
    _assert_deletes_look_up_one_row(library, deletes)


def test_an_incremental_export_drops_the_vectors_of_deleted_photos(library, deletes, tmp_path):
    source, output = str(tmp_path / 'library.db'), str(tmp_path / 'viewer.db')
    export_viewer_db(source, output, verbose=False)
    library.execute('DELETE FROM photos WHERE path = ?', (PATHS[0],))
    library.commit()

    export_viewer_db(source, output, verbose=False)

    with closing(sqlite3.connect(output)) as conn:
        load_sqlite_vec(conn)
        assert _stored(conn) == {path: _vector(1) for path in PATHS[1:]}
        _assert_deletes_look_up_one_row(conn, deletes)
