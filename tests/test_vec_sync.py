"""Writing the vector index must not read all of it."""
import sqlite3
from contextlib import closing, contextmanager

import numpy as np
import pytest

from db.connection import HAS_SQLITE_VEC, get_connection, load_sqlite_vec
from db.maintenance import cleanup_missing_photos, export_viewer_db
from db.schema import init_database
from db.vec import delete_vec_rows, populate_vec_table, sync_vec_batch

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


def _rowids(conn):
    """Which row of the index holds each path: a row that is written again gets a new number."""
    return dict(conn.execute('SELECT id, rowid FROM photos_vec_rowids'))


def _populate(conn, tmp_path):
    conn.commit()
    return populate_vec_table(str(tmp_path / 'library.db'))


def _embed(conn, paths, value):
    """What a scan stores; a viewer export empties both columns."""
    conn.executemany('UPDATE photos SET clip_embedding = ?, raw_sharpness_variance = 1 WHERE path = ?',
                     [(_vector(value), p) for p in paths])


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


def test_an_index_that_matches_is_left_as_it_is(library, tmp_path, deletes):
    _embed(library, PATHS, 1)
    before = _rowids(library)

    assert _populate(library, tmp_path) == len(PATHS)

    assert _rowids(library) == before
    assert not [sql for sql in deletes if sql.startswith('DELETE')]


def test_a_missing_vector_is_added_without_writing_the_others_again(library, tmp_path):
    _embed(library, PATHS, 1)
    delete_vec_rows(library, [PATHS[2]])
    before = _rowids(library)

    assert _populate(library, tmp_path) == len(PATHS)

    assert _stored(library) == {path: _vector(1) for path in PATHS}
    after = _rowids(library)
    assert {path: after[path] for path in before} == before


def test_as_many_vectors_as_photos_but_not_the_same_ones(library, tmp_path, deletes):
    """The number of rows says nothing about whose they are."""
    _embed(library, PATHS, 1)
    delete_vec_rows(library, [PATHS[2]])
    sync_vec_batch(library, [('/photos/no-longer-there.jpg', _vector(4))])
    deletes.clear()

    assert _populate(library, tmp_path) == len(PATHS)

    assert _stored(library) == {path: _vector(1) for path in PATHS}
    _assert_deletes_look_up_one_row(library, deletes)


def test_rows_leave_in_the_order_of_the_index(library, tmp_path, deletes):
    _embed(library, PATHS, 1)
    gone = [f'/photos/gone{n}.jpg' for n in (3, 7, 0, 5, 1, 6, 2, 4)]
    sync_vec_batch(library, [(path, _vector(4)) for path in gone])
    deletes.clear()

    assert _populate(library, tmp_path) == len(PATHS)

    assert [sql.split("'")[1] for sql in deletes if sql.startswith('DELETE FROM photos_vec ')] == gone


def test_another_program_can_store_photos_during_the_comparison(library, tmp_path, monkeypatch):
    _embed(library, PATHS, 1)
    delete_vec_rows(library, [PATHS[2]])
    sync_vec_batch(library, [('/photos/no-longer-there.jpg', _vector(4))])
    library.commit()
    library.execute('PRAGMA busy_timeout = 0')
    stored = []

    def store_a_photo(sql):
        if sql.startswith(('SELECT path', 'SELECT v.path')):
            path = f'/photos/new{len(stored)}.jpg'
            library.execute('INSERT INTO photos (path, filename) VALUES (?, ?)', (path, path[-8:]))
            _embed(library, [path], 1)
            library.execute('INSERT INTO photos_vec (path, embedding) VALUES (?, ?)', (path, _vector(1)))
            library.commit()
            stored.append(path)

    @contextmanager
    def traced(*args, **kwargs):
        with get_connection(*args, **kwargs) as conn:
            conn.set_trace_callback(store_a_photo)
            yield conn
            conn.set_trace_callback(None)

    monkeypatch.setattr('db.vec.get_connection', traced)

    assert _populate(library, tmp_path) == len(PATHS) + 3

    assert len(stored) == 3
    assert _stored(library) == {path: _vector(1) for path in PATHS + stored}


@pytest.mark.parametrize('missing', [[], PATHS[2:3]], ids=['complete index', 'a vector missing'])
def test_a_vector_of_another_dimension_leaves_the_index(library, tmp_path, missing):
    _embed(library, PATHS, 1)
    delete_vec_rows(library, missing)
    library.execute('UPDATE photos SET clip_embedding = ? WHERE path = ?', (_vector(1)[:512 * 4], PATHS[3]))

    assert _populate(library, tmp_path) == 5

    assert _stored(library) == {path: _vector(1) for path in PATHS if path != PATHS[3]}


@pytest.fixture
def columns_read(monkeypatch):
    """The ``(table, column)`` pairs ``populate_vec_table`` asks SQLite for."""
    pairs = set()

    @contextmanager
    def watched(*args, **kwargs):
        with get_connection(*args, **kwargs) as conn:
            def note(action, table, column, *rest):
                if action == sqlite3.SQLITE_READ:
                    pairs.add((table, column))
                return sqlite3.SQLITE_OK

            conn.set_authorizer(note)
            yield conn
            conn.set_authorizer(None)

    monkeypatch.setattr('db.vec.get_connection', watched)
    return pairs


def test_a_missing_vector_means_the_others_may_be_old_too(library, tmp_path, deletes, columns_read):
    """Vectors written without sqlite-vec: one changed, one gone, one never indexed."""
    _embed(library, PATHS, 1)
    _embed(library, [PATHS[1]], 3)
    # As after ``--pass embeddings``, which stores nothing else of a new photo
    library.execute('UPDATE photos SET raw_sharpness_variance = NULL WHERE path = ?', (PATHS[1],))
    library.execute('UPDATE photos SET clip_embedding = NULL WHERE path = ?', (PATHS[4],))
    delete_vec_rows(library, [PATHS[2]])
    before = _rowids(library)
    deletes.clear()

    assert _populate(library, tmp_path) == 5

    assert _stored(library) == {path: _vector(3 if path == PATHS[1] else 1) for path in PATHS if path != PATHS[4]}
    after = _rowids(library)
    assert {path for path in before if after.get(path) != before[path]} == {PATHS[1], PATHS[4]}
    assert ('photos_vec', 'embedding') in columns_read
    _assert_deletes_look_up_one_row(library, deletes)


def test_no_vector_is_read_when_none_is_missing(library, tmp_path, columns_read):
    _embed(library, PATHS, 1)
    _embed(library, [PATHS[1]], 3)

    assert _populate(library, tmp_path) == len(PATHS)

    assert ('photos_vec', 'path') in columns_read and ('photos_vec', 'embedding') not in columns_read
    assert _stored(library) == {path: _vector(1) for path in PATHS}


@pytest.mark.parametrize('scanned', [1, 3, 5])
def test_a_viewer_export_keeps_the_vectors_only_the_index_has(library, tmp_path, scanned):
    """Its photos have no vector of their own, but for those scanned into it later, few or most."""
    _embed(library, PATHS, 1)
    library.commit()
    output = str(tmp_path / 'viewer.db')
    export_viewer_db(str(tmp_path / 'library.db'), output, verbose=False)

    with closing(sqlite3.connect(output)) as conn:
        load_sqlite_vec(conn)
        _embed(conn, PATHS[:scanned], 3)
        delete_vec_rows(conn, [PATHS[0]])
        conn.commit()

        assert populate_vec_table(output) == len(PATHS)

        assert _stored(conn) == {path: _vector(3 if path in PATHS[:scanned] else 1) for path in PATHS}


def test_a_lost_vector_leaves_the_index_of_a_library_that_is_mostly_unscanned(library, tmp_path):
    _embed(library, PATHS[:2], 1)
    library.execute('UPDATE photos SET clip_embedding = NULL WHERE path = ?', (PATHS[1],))
    delete_vec_rows(library, [PATHS[0]])

    assert _populate(library, tmp_path) == len(PATHS) - 1

    assert PATHS[1] not in _stored(library)


def test_a_new_dimension_rebuilds_the_index(library, tmp_path):
    larger = np.full(1152, 1, dtype=np.float32).tobytes()
    library.execute('UPDATE photos SET clip_embedding = ?', (larger,))

    assert _populate(library, tmp_path) == len(PATHS)

    assert _stored(library) == {path: larger for path in PATHS}


def test_a_stop_while_filling_the_index_is_resumed(library, tmp_path, monkeypatch):
    _embed(library, PATHS, 1)
    delete_vec_rows(library, PATHS)
    monkeypatch.setattr('db.vec.BATCH_SIZE', 2)

    class Stopped(Exception):
        pass

    def stop_after_one_batch(message, *args):
        if 'embeddings inserted' in message:
            raise Stopped

    with monkeypatch.context() as patched:
        patched.setattr('db.vec.logger.info', stop_after_one_batch)
        with pytest.raises(Stopped):
            _populate(library, tmp_path)
    first = _rowids(library)
    assert sorted(first) == PATHS[:2]

    assert _populate(library, tmp_path) == len(PATHS)
    assert _stored(library) == {path: _vector(1) for path in PATHS}
    after = _rowids(library)
    assert {path: after[path] for path in first} == first
