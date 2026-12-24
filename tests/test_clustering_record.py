"""A face clustering whose faces, persons and settings did not change since the last one does nothing.

Every way to change them must make the next run work again.
"""

import logging
import sqlite3
import sys
from contextlib import closing
from types import SimpleNamespace

import numpy as np
import pytest

from db import init_database
from db.embedding_space import SFACE_MODEL
from db.maintenance import evict_derived_stats_cache
from db.schema import FACES_UPSERT_SQL, face_upsert_row
from faces import clusterer as clusterer_module
from faces import clustering_record
from faces.clusterer import FaceClusterer
from faces.clustering_record import ClusteringRecord
from faces.redetection import apply_redetection

DIM = 128
PEOPLE = 4
FACES_EACH = 5
LONE = PEOPLE * FACES_EACH + 1  # the id of a face that belongs to nobody
BOX = [0, 0, 100, 100]
SKIPPED = 'Nothing changed since the last face clustering'


def _vector(person, seed):
    rng = np.random.default_rng(seed)
    vector = np.zeros(DIM, np.float32)
    vector[person] = 1
    return (vector + rng.normal(scale=0.01, size=DIM).astype(np.float32)).tobytes()


def _face_row(path, vector):
    return face_upsert_row(path, {'index': 0, 'embedding': vector, 'bbox': BOX, 'thumbnail': b'crop'}, SFACE_MODEL)


def _add_face(conn, path, vector):
    conn.execute('INSERT OR IGNORE INTO photos(path) VALUES (?)', (path,))
    conn.execute(FACES_UPSERT_SQL, _face_row(path, vector))


@pytest.fixture
def library(tmp_path):
    path = str(tmp_path / 'faces.db')
    init_database(path)
    with closing(sqlite3.connect(path)) as conn:
        for i in range(LONE):
            _add_face(conn, f'/art/{i}.jpg', _vector(i // FACES_EACH, i))
        conn.commit()
    return path


@pytest.fixture
def runs(monkeypatch):
    """One entry for each time the faces were really compared."""
    calls = []
    real = clusterer_module.cluster_labels

    def counted(*args):
        calls.append(1)
        return real(*args)

    monkeypatch.setattr(clusterer_module, 'cluster_labels', counted)
    return calls


def _cluster(path, force=False, named=False, **settings):
    settings = {'min_faces': 2, 'min_samples': 2, 'algorithm': 'best', 'use_gpu': 'never',
                'embedding_model': SFACE_MODEL, **settings}
    FaceClusterer(path, **settings).cluster_faces(force=force, preserve_named_only=named)


def _edit(path, sql):
    with closing(sqlite3.connect(path)) as conn:
        conn.execute('PRAGMA foreign_keys = ON')
        assert conn.execute(sql).rowcount
        conn.commit()


def _state(path):
    with closing(sqlite3.connect(path)) as conn:
        return (conn.execute('SELECT id, person_id FROM faces ORDER BY id').fetchall(),
                conn.execute('SELECT * FROM persons ORDER BY id').fetchall())


@pytest.mark.parametrize('mode', [{}, {'named': True}])
def test_a_second_run_does_nothing_and_says_so(library, runs, mode, caplog):
    _cluster(library, **mode)
    state = _state(library)
    assert len(state[1]) == PEOPLE and state[0][-1] == (LONE, None)
    caplog.clear()
    with caplog.at_level(logging.INFO, logger='facet.face_cluster'):
        _cluster(library, **mode)
    assert len(runs) == 1
    assert _state(library) == state
    assert len(caplog.records) == 1 and SKIPPED in caplog.records[0].getMessage()


def _pictures(path):
    with closing(sqlite3.connect(path)) as conn:
        return [row[0] for row in conn.execute('SELECT DISTINCT face_thumbnail FROM persons')]


@pytest.mark.parametrize('mode', [{}, {'named': True}])
def test_a_missing_person_picture_is_tried_again_without_grouping_again(library, runs, monkeypatch, mode):
    _edit(library, 'UPDATE faces SET face_thumbnail = NULL')  # and no photo of /art can be read
    for _ in range(2):
        _cluster(library, **mode)
        assert _pictures(library) == [None]
    monkeypatch.setattr(clusterer_module, 'load_image_for_face_crop', lambda path: np.zeros((8, 8, 3), np.uint8))
    monkeypatch.setattr(clusterer_module, 'crop_face_with_padding', lambda *args, **kwargs: b'cut')
    _edit(library, 'UPDATE faces SET bbox_x1 = 1, bbox_y1 = 1, bbox_x2 = 5, bbox_y2 = 5')
    for _ in range(2):  # the new pictures are no reason to group again either
        _cluster(library, **mode)
        assert _pictures(library) == [b'cut']
    assert len(runs) == 1


def test_a_person_gets_the_crop_that_a_refill_stored(library, runs):
    _edit(library, 'UPDATE faces SET face_thumbnail = NULL')
    _cluster(library)
    _edit(library, "UPDATE faces SET face_thumbnail = x'01'")
    _cluster(library)
    assert _pictures(library) == [b'\x01']
    assert len(runs) == 1


def test_force_always_runs(library, runs):
    _cluster(library, force=True)
    _cluster(library, force=True)
    assert len(runs) == 2


EDITS = {
    'merge': 'UPDATE faces SET person_id = 1 WHERE person_id = 2',
    'move': 'UPDATE faces SET person_id = 2 WHERE id = 1',
    'take off': 'UPDATE faces SET person_id = NULL WHERE id = 1',
    'swap': 'UPDATE faces SET person_id = 3 - person_id WHERE id IN (1, 6)',
    'new person': "INSERT INTO persons(name, auto_clustered) VALUES ('Ann', 0)",
    'delete person': 'DELETE FROM persons WHERE id = 1',
    'name': "UPDATE persons SET name = 'Ann' WHERE id = 1",
    'hide': 'UPDATE persons SET is_hidden = 1 WHERE id = 1',
    'refused merge': 'INSERT INTO rejected_merge_suggestions(person_a_id, person_b_id) VALUES (1, 2)',
    'refused person of a face': 'INSERT INTO face_review_feedback(owner, face_id, person_id, identity_token, '
                                "receipt_id) VALUES ('', 21, 1, 't', 'r')",
    'face gone': 'DELETE FROM faces WHERE id = 21',
    'photo gone': "DELETE FROM photos WHERE path = '/art/20.jpg'",
    'face added by hand': 'INSERT INTO faces(photo_path, face_index, embedding, is_manual) '
                          "VALUES ('/art/0.jpg', 1, zeroblob(0), 1)",
    'vector replaced': 'UPDATE faces SET embedding = (SELECT embedding FROM faces WHERE id = 1) WHERE id = 21',
    'vector of another model': "UPDATE faces SET embedding_model = 'other' WHERE id = 21",
    'face marked as added by hand': 'UPDATE faces SET is_manual = 1 WHERE id = 21',
}


@pytest.mark.parametrize('sql', EDITS.values(), ids=EDITS.keys())
def test_every_edit_makes_the_next_run_work(library, runs, sql):
    _cluster(library)
    _edit(library, sql)
    _cluster(library)
    assert len(runs) == 2
    _cluster(library)
    assert len(runs) == 2


def test_a_scanned_photo_makes_the_next_run_work(library, runs):
    _cluster(library)
    for path in ('/art/new.jpg', '/art/20.jpg'):  # a new photo, then one scanned again with the same face
        with closing(sqlite3.connect(library)) as conn:
            _add_face(conn, path, _vector(PEOPLE, LONE - 1))
            conn.commit()
        before = len(runs)
        _cluster(library)
        assert len(runs) == before + 1


def test_a_face_found_again_in_place_makes_the_next_run_work(library, runs):
    """Re-detection keeps the id, and a face without a person leaves no other trace."""
    _cluster(library)
    with closing(sqlite3.connect(library)) as conn:
        result = apply_redetection(conn, '/art/20.jpg', [_face_row('/art/20.jpg', _vector(0, 99))], SFACE_MODEL)
        conn.commit()
    assert result == {'added': 0, 'refreshed': 1, 'removed': 0}
    _cluster(library)
    assert len(runs) == 2
    assert _state(library)[0][LONE - 1][1] is not None


@pytest.mark.parametrize('settings', [
    {'min_faces': 3}, {'min_samples': 1}, {'auto_merge_distance': 0.2}, {'leaf_size': 50}, {'merge_threshold': 0.7},
    {'named': True}, {'force': True},
], ids=str)
def test_another_setting_makes_the_next_run_work(library, runs, settings):
    _cluster(library)
    _cluster(library, **settings)
    assert len(runs) == 2


def test_another_algorithm_and_method_version_run_again(library, runs, monkeypatch):
    _cluster(library, algorithm='boruvka_balltree')
    _cluster(library)
    assert len(runs) == 1
    monkeypatch.setattr(clustering_record, 'METHOD_VERSION', clustering_record.METHOD_VERSION + 1)
    _cluster(library)
    assert len(runs) == 2


def test_an_edit_made_during_a_run_is_seen_by_the_next_one(library, runs, monkeypatch):
    real = FaceClusterer.load_embeddings

    def edited_meanwhile(self):
        loaded = real(self)
        with closing(sqlite3.connect(library)) as conn:
            _add_face(conn, '/art/new.jpg', _vector(0, 99))
            conn.commit()
        return loaded

    with monkeypatch.context() as patch:
        patch.setattr(FaceClusterer, 'load_embeddings', edited_meanwhile)
        _cluster(library)
    assert _state(library)[0][-1][1] is None
    _cluster(library)
    assert len(runs) == 2
    assert _state(library)[0][-1][1] is not None
    _cluster(library)
    assert len(runs) == 2


def test_a_run_whose_check_is_locked_out_keeps_its_result(library, runs, monkeypatch):
    real, checks = ClusteringRecord._committed, []

    def locked_out(self):
        checks.append(1)
        if len(checks) == 2:
            raise sqlite3.OperationalError('database is locked')
        return real(self)

    monkeypatch.setattr(ClusteringRecord, '_committed', locked_out)
    _cluster(library)
    assert len(_state(library)[1]) == PEOPLE
    for expected in (2, 2):  # works once more, then has its record
        _cluster(library)
        assert len(runs) == expected


def test_what_an_edit_without_faces_drops_is_not_the_record(library, runs):
    _cluster(library)
    with closing(sqlite3.connect(library)) as conn:
        evict_derived_stats_cache(conn)
        conn.commit()
    _cluster(library)
    assert len(runs) == 1


def test_the_gpu_is_tried_again_after_a_failure_and_with_another_version(library, runs, monkeypatch):
    fits = []

    class GpuHdbscan:
        def __init__(self, **settings):
            pass

        def fit_predict(self, vectors):
            fits.append(1)
            if len(fits) == 1:
                raise RuntimeError('out of memory')
            return np.append(np.repeat(np.arange(PEOPLE), FACES_EACH), -1)

    gpu = SimpleNamespace(__version__='1')
    monkeypatch.setitem(sys.modules, 'cuml', gpu)
    monkeypatch.setitem(sys.modules, 'cuml.cluster', SimpleNamespace(HDBSCAN=GpuHdbscan))
    monkeypatch.setitem(sys.modules, 'cupy', SimpleNamespace(asarray=np.asarray, asnumpy=np.asarray))
    monkeypatch.setattr(clusterer_module, '_check_cuml_available', lambda: True)
    for version, expected in (('1', 1), ('1', 2), ('1', 2), ('2', 3)):
        gpu.__version__ = version
        _cluster(library, use_gpu='always')
        assert len(fits) == expected
    assert len(runs) == 1  # the fallback of the first run


def test_a_run_stopped_while_it_made_pictures_leaves_them_to_the_next_one(library, runs, monkeypatch):
    _edit(library, 'UPDATE faces SET face_thumbnail = NULL')

    def stopped(self, conn, face_id):
        raise KeyboardInterrupt

    monkeypatch.setattr(FaceClusterer, '_generate_face_thumbnail', stopped)
    with pytest.raises(KeyboardInterrupt):
        _cluster(library, named=True)
    monkeypatch.setattr(FaceClusterer, '_generate_face_thumbnail', lambda *args: b'crop')
    _cluster(library, named=True)
    assert len(runs) == 1
    assert _pictures(library) == [b'crop']


def test_the_check_reads_the_faces_from_an_index(library):
    """The rows hold the vectors and the pictures: reading them takes seconds on a large library."""
    with closing(sqlite3.connect(library)) as conn:
        plan = [row[3] for row in conn.execute(f'EXPLAIN QUERY PLAN {clustering_record.FACES_SQL}')]
    assert len(plan) == 1 and plan[0].endswith('USING COVERING INDEX idx_faces_person')
