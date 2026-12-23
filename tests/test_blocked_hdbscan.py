"""Face clustering in blocks gives the labels of the hdbscan package.

``faces.blocked_hdbscan`` replaces the package's pair-by-pair tree for
``clustering_algorithm: "best"``. The labels depend on the ORDER of the tree's edges
wherever distances are equal, so most cases here are built to have many equal, or
almost equal, distances, and the tree itself is compared as well as the labels.
All vectors are artificial.
"""

import contextlib
import logging
import signal
import sqlite3

import hdbscan
import numpy as np
import pytest

from db.embedding_space import SFACE_MODEL
from db.schema import init_database
from faces import blocked_hdbscan, clusterer as clusterer_module
from faces.clusterer import FaceClusterer

DIM = 128  # SFace's length; ArcFace's 512 only makes the same steps slower
EPSILON = float(np.sqrt(2 * 0.15))  # auto_merge_distance_percent: 15
SETTINGS = [(2, 2, EPSILON), (5, 5, 0.0), (3, 1, float(np.sqrt(2 * 0.275)))]


def _unit(vectors):
    vectors = np.asarray(vectors, np.float32)
    return vectors / (np.linalg.norm(vectors, axis=1, keepdims=True) + 1e-10)


def _people(n, seed=0, dim=DIM):
    """Persons of 1 to 40 vectors, spread unequally around one or two sessions, in random order."""
    rng = np.random.default_rng(seed)
    parts, left = [], n
    while left > 0:
        size = min(left, int(rng.pareto(1.0) * 2) + 1, 40)
        person = _unit(rng.normal(size=(1, dim)))
        sessions = rng.normal(size=(2, dim)) * 0.3
        spread = rng.normal(size=(size, dim)) * rng.uniform(0.05, 0.9)
        parts.append(person + (sessions[np.arange(size) % 2] + spread) / dim ** 0.5)
        left -= size
    return _unit(np.concatenate(parts)[rng.permutation(n)])


def _copies(n):
    """Every vector three to four times."""
    return _people(n // 4 + 1, seed=1)[np.random.default_rng(1).permutation(np.arange(n) % (n // 4 + 1))]


def _equal_distances(n):
    """Vectors with two entries of +-1: only a handful of different distances exist."""
    rng = np.random.default_rng(2)
    vectors = np.zeros((n, DIM))
    for row in vectors:
        row[rng.choice(24, 2, replace=False)] = rng.choice([-1.0, 1.0], 2)
    return _unit(vectors)


def _almost_equal(n):
    """Two persons whose vectors differ by less than a float32 product can tell."""
    rng = np.random.default_rng(3)
    people = rng.normal(size=(2, DIM))
    return _unit(people[np.arange(n) % 2] + rng.normal(size=(n, DIM)) * 1e-4)


CASES = {
    'people': _people(700),
    'people in ArcFace length': _people(300, seed=4, dim=512),
    'copies': _copies(400),
    'equal distances': _equal_distances(400),
    'almost equal distances': _almost_equal(300),
    'one vector many times': np.repeat(_people(1), 90, axis=0),
    'no groups': _unit(np.random.default_rng(5).normal(size=(200, DIM))),
    'some vectors of length 0': np.concatenate([_people(100, seed=6), np.zeros((3, DIM), np.float32)]),
    **{f'{n} faces': _people(n, seed=n) for n in (2, 3, 4, 7, 63, 64, 65, 66, 129)},
}


def _package(points, min_cluster_size, min_samples, epsilon, algorithm='best'):
    return hdbscan.HDBSCAN(
        min_cluster_size=min_cluster_size, min_samples=min_samples, metric='euclidean',
        cluster_selection_epsilon=epsilon, algorithm=algorithm, gen_min_span_tree=True).fit(points)


def _tree(points, min_samples):
    core = blocked_hdbscan._core_distances(points, min(min_samples, len(points) - 1))
    edges = blocked_hdbscan._spanning_tree(points, core)
    return edges[np.argsort(edges.T[2]), :]


@pytest.mark.parametrize('settings', SETTINGS, ids=str)
@pytest.mark.parametrize('case', CASES)
def test_same_tree_and_labels_as_the_package(case, settings):
    points = CASES[case]
    expected = _package(points, *settings)
    np.testing.assert_array_equal(_tree(points, settings[1]), expected._min_spanning_tree)
    np.testing.assert_array_equal(blocked_hdbscan.cluster_labels(points, *settings), expected.labels_)


def test_the_cases_have_groups_noise_and_equal_distances():
    """The comparison above would prove little on data with nothing to decide."""
    labels = blocked_hdbscan.cluster_labels(CASES['people'], *SETTINGS[0])
    assert labels.max() > 20 and (labels < 0).sum() > 20
    apart = blocked_hdbscan.cluster_labels(CASES['people'], *SETTINGS[0][:2], 0.0)
    assert apart.max() > labels.max(), "EPSILON must join some sessions"
    for case in ('copies', 'equal distances'):
        weights = _tree(CASES[case], 2)[:, 2]
        assert len(np.unique(weights)) < len(weights) / 2


@pytest.mark.parametrize('ahead', [1, 2, 7, 10_000])
@pytest.mark.parametrize('case', ['people', 'equal distances', '65 faces'])
def test_block_sizes_do_not_change_the_tree(case, ahead, monkeypatch):
    expected = _tree(CASES[case], 2)
    monkeypatch.setattr(blocked_hdbscan, 'AHEAD', ahead)
    monkeypatch.setattr(blocked_hdbscan, 'EXACT_ROWS', 3)
    np.testing.assert_array_equal(_tree(CASES[case], 2), expected)


def test_a_damaged_vector_gets_no_group_and_leaves_the_others_alone():
    points = CASES['65 faces'].copy()
    points[[0, 40], 5] = np.nan, np.inf
    expected = _package(points, *SETTINGS[0]).labels_
    labels = blocked_hdbscan.cluster_labels(points, *SETTINGS[0])
    np.testing.assert_array_equal(labels, expected)
    assert labels[0] == labels[40] == -1 and labels.max() >= 0


def test_progress_is_logged_only_when_it_takes_long(caplog, monkeypatch):
    caplog.set_level(logging.INFO, logger='facet.face_cluster')
    blocked_hdbscan.cluster_labels(CASES['people'], *SETTINGS[0])
    assert not caplog.records
    monkeypatch.setattr(blocked_hdbscan, 'PROGRESS_SECONDS', 0)
    blocked_hdbscan.cluster_labels(CASES['people'], *SETTINGS[0])
    text = [r.getMessage() for r in caplog.records]
    assert 'Core distances: 0%' in text[0] and 'Grouping faces:' in text[-1]


# --- FaceClusterer.cluster_faces ----------------------------------------------


@pytest.fixture
def library(tmp_path):
    """A database with one face per vector, plus one stored with a wrong length."""
    path = str(tmp_path / 'faces.db')
    init_database(path)
    vectors = CASES['people'] * np.linspace(0.5, 20, len(CASES['people']), dtype=np.float32)[:, None]
    blobs = [v.tobytes() for v in vectors]
    blobs.insert(10, vectors[0, :7].tobytes())
    conn = sqlite3.connect(path)
    conn.executemany('INSERT INTO photos(path) VALUES (?)', [(f'/art/{i}.jpg',) for i in range(len(blobs))])
    conn.executemany(
        'INSERT INTO faces(photo_path, face_index, embedding, embedding_model, face_thumbnail) VALUES (?, 0, ?, ?, ?)',
        [(f'/art/{i}.jpg', b, SFACE_MODEL, b'crop') for i, b in enumerate(blobs)])
    conn.commit()
    conn.close()
    return path


def _clusterer(path, algorithm='best', min_faces=2):
    return FaceClusterer(path, min_faces=min_faces, min_samples=2, algorithm=algorithm, use_gpu='never',
                         embedding_model=SFACE_MODEL)


def _owners(path):
    conn = sqlite3.connect(path)
    try:
        return conn.execute('SELECT id, person_id FROM faces ORDER BY id').fetchall()
    finally:
        conn.close()


def _renumbered(owners):
    """``owners`` with the persons counted from 0: every forced run gives new ids, in the same order."""
    first = min(p for _, p in owners if p)
    return [(face, p and p - first) for face, p in owners]


def _no_package(*args, **kwargs):
    raise AssertionError('the package must not cluster here')


@pytest.fixture
def blocks(monkeypatch):
    """The vectors of every call of the block method, which then finds no group.

    It must not raise: an error only makes the package take over.
    """
    calls = []

    def record(points, *settings):
        calls.append(points.copy())
        return np.full(len(points), -1)

    monkeypatch.setattr(clusterer_module, 'cluster_labels', record)
    return calls


@pytest.mark.parametrize('algorithm', ['prims_kdtree', 'prims_balltree'])
def test_best_stores_the_same_persons_as_the_exact_package_algorithms(library, algorithm, monkeypatch):
    _clusterer(library, algorithm).cluster_faces(force=True)
    expected = _owners(library)
    monkeypatch.setattr(hdbscan, 'HDBSCAN', _no_package)
    _clusterer(library).cluster_faces(force=True)
    owners = _owners(library)
    assert _renumbered(owners) == _renumbered(expected)
    assert len({p for _, p in owners}) > 20


def test_a_named_algorithm_stays_with_the_package(library, blocks):
    _clusterer(library, 'boruvka_balltree').cluster_faces()
    assert not blocks
    assert any(person for _, person in _owners(library))


@pytest.mark.parametrize('error', [MemoryError(), RuntimeError('no such function')])
def test_the_package_takes_over_when_the_blocks_fail(library, error, monkeypatch, caplog):
    _clusterer(library).cluster_faces(force=True)
    expected = _renumbered(_owners(library))

    def fail(*args):
        raise error

    monkeypatch.setattr(blocked_hdbscan, '_spanning_tree', fail)
    with caplog.at_level(logging.WARNING, logger='facet.face_cluster'):
        _clusterer(library).cluster_faces(force=True)
    assert _renumbered(_owners(library)) == expected
    assert any('Clustering in blocks failed' in r.getMessage() for r in caplog.records)


def test_ctrl_c_stops_the_run_and_changes_nothing(library, monkeypatch):
    calls = []
    real = blocked_hdbscan._exact_distances

    def interrupted(*args):
        calls.append(1)
        if len(calls) == 900:  # in the middle of the tree, after the 700 core distances
            signal.raise_signal(signal.SIGINT)
        return real(*args)

    monkeypatch.setattr(blocked_hdbscan, '_exact_distances', interrupted)
    monkeypatch.setattr(hdbscan, 'HDBSCAN', _no_package)
    with pytest.raises(KeyboardInterrupt):
        _clusterer(library).cluster_faces()
    assert len(calls) == 900
    assert not any(person for _, person in _owners(library))


def test_too_few_faces_are_not_clustered(library, blocks):
    conn = sqlite3.connect(library)
    for keep in (1, 0):
        conn.execute('DELETE FROM faces WHERE id > ?', (keep,))
        conn.commit()
        _clusterer(library).cluster_faces()
        assert _owners(library) == [(1, None)][:keep]
    conn.close()
    assert not blocks


def test_faces_added_while_the_vectors_load_wait_for_the_next_run(library, monkeypatch):
    """The matrix is sized from a count; a scan must not add rows between the two reads."""
    real = clusterer_module.get_connection

    class Busy:
        def __init__(self, conn):
            self.conn = conn

        def execute(self, sql, *params):
            if 'ORDER BY id' in sql:
                scan = sqlite3.connect(library)
                scan.execute("INSERT INTO photos(path) VALUES ('/art/new.jpg')")
                scan.execute("INSERT INTO faces(photo_path, face_index, embedding, embedding_model) "
                             "SELECT '/art/new.jpg', id, embedding, embedding_model FROM faces")
                scan.commit()
                scan.close()
            return self.conn.execute(sql, *params)

    @contextlib.contextmanager
    def busy(path, row_factory=True):
        with real(path, row_factory=row_factory) as conn:
            yield Busy(conn)

    monkeypatch.setattr(clusterer_module, 'get_connection', busy)
    face_ids, vectors = _clusterer(library).load_embeddings()
    assert len(face_ids) == len(vectors) == 700


def test_normalising_in_place_gives_the_same_bits(library, blocks, monkeypatch):
    """Row by row the values of ``vectors / (length + 1e-10)`` over the whole matrix."""
    face_ids, raw = _clusterer(library).load_embeddings()
    assert len(face_ids) == len(raw) == 700 and 11 not in face_ids  # 11 has the wrong length
    monkeypatch.setattr(clusterer_module, 'NORMALIZE_ROWS', 64)
    _clusterer(library).cluster_faces()
    np.testing.assert_array_equal(blocks[0], raw / (np.linalg.norm(raw, axis=1, keepdims=True) + 1e-10))
