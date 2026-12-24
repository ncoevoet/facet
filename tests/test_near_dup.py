"""
Unit tests for the two-stage near-duplicate gate (utils/duplicate.py),
Topic 4 steps 1-2.

Stage 1: loose pHash Hamming candidates. Stage 2: SigLIP/CLIP cosine gate.
A pair that is a strong pHash candidate but has low embedding cosine must NOT
be merged; a DB with no embeddings must reproduce the original pHash-only groups.
"""

import json
import sqlite3
import tracemalloc
from contextlib import closing

import numpy as np
import pytest

from config_resolve import defaults_path
from db.schema import init_database
from tests._post_scan_reference_dup import _build_embedding_matrix as reference_matrix
from utils.duplicate import _build_embedding_matrix, _two_stage_union, detect_duplicates
from utils.embedding import embedding_to_bytes


MAX_D = 6           # strict pHash-only gate (~90% similarity)
PREFILTER = 12      # loose stage-1 gate
COS = 0.90          # stage-2 cosine gate


def _norm(v):
    v = np.asarray(v, dtype=np.float32)
    return v / np.linalg.norm(v)


# hashes with controlled Hamming distances to h0 = 0, with set bits in DISJOINT
# regions so the only candidate links are the intended ones (no transitive bridge):
#   h1 = 0b111            -> Hamming 3   (strict candidate)
#   h2 = 0xFF << 32       -> Hamming 8   (loose-only candidate: 6 < 8 <= 12)
#   h3 = 0x1FFFF << 40    -> Hamming 17  (beyond prefilter, never a candidate)
# Cross distances are all > prefilter except h1~h2 (=11) which the cosine gate handles.
_HASHES = np.array([0, 0b111, 0xFF << 32, 0x1FFFF << 40], dtype=np.uint64)


def _decode(blobs):
    return _build_embedding_matrix(len(blobs), lambda: enumerate(blobs))


def _matrix(vecs):
    return _decode([embedding_to_bytes(_norm(v)) for v in vecs])


def test_high_phash_low_cosine_not_merged():
    """h0~h1 are near-identical pHash but orthogonal embeddings -> NOT merged."""
    # e0 vs e1 orthogonal (cos 0); e2 == e0 (cos 1)
    matrix, has_emb = _matrix([[1, 0, 0, 0], [0, 1, 0, 0], [1, 0, 0, 0], [0, 0, 1, 0]])
    uf = _two_stage_union(_HASHES, matrix, has_emb, MAX_D, PREFILTER, COS)
    assert uf.find(0) != uf.find(1)   # strong pHash, low cosine -> rejected (precision)
    assert uf.find(0) == uf.find(2)   # loose pHash (8) + cosine 1.0 -> merged (recall)
    assert uf.find(0) != uf.find(3)   # Hamming 17 > prefilter -> never a candidate


def test_high_phash_high_cosine_merged():
    """h0~h1 near-identical pHash AND near-identical embedding -> merged."""
    matrix, has_emb = _matrix([[1, 0, 0, 0], [0.99, 0.01, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]])
    uf = _two_stage_union(_HASHES, matrix, has_emb, MAX_D, PREFILTER, COS)
    assert uf.find(0) == uf.find(1)


def test_missing_embedding_falls_back_to_strict_phash():
    """If either photo lacks an embedding, the strict pHash gate decides."""
    # Only h0 has an embedding; h1 (Hamming 3, strict) and h2 (Hamming 8, loose) lack one.
    matrix, has_emb = _decode([
        embedding_to_bytes(_norm([1, 0, 0, 0])), None, None, None,
    ])
    uf = _two_stage_union(_HASHES, matrix, has_emb, MAX_D, PREFILTER, COS)
    assert uf.find(0) == uf.find(1)   # Hamming 3 <= strict 6 -> merged on pHash alone
    assert uf.find(0) != uf.find(2)   # Hamming 8 > strict 6 -> not merged (no loose gate without both embeddings)


def test_no_embeddings_identical_to_pure_phash():
    """With no embeddings at all, groups match the original pHash-only detector."""
    matrix, has_emb = _decode([None, None, None, None])
    assert matrix is None and not has_emb.any()
    uf = _two_stage_union(_HASHES, matrix, has_emb, MAX_D, PREFILTER, COS)
    # Pure pHash <= 6: only h0~h1 (Hamming 3) group together.
    assert uf.find(0) == uf.find(1)
    assert uf.find(0) != uf.find(2)
    assert uf.find(0) != uf.find(3)


def test_build_embedding_matrix_drops_minority_dim():
    """Mixed-dimension DBs keep the dominant dim; the odd one out is marked absent."""
    a = embedding_to_bytes(_norm([1, 0, 0, 0]))
    b = embedding_to_bytes(_norm([0, 1, 0, 0]))
    odd = embedding_to_bytes(_norm([1, 2, 3]))   # dim 3, minority
    matrix, has_emb = _decode([a, b, odd])
    assert matrix.shape == (3, 4)
    assert has_emb.tolist() == [True, True, False]


def _assert_same_as_reference(blobs, order):
    matrix, has_emb = _build_embedding_matrix(len(blobs), lambda: ((idx, blobs[idx]) for idx in order))
    expected, expected_has = reference_matrix(blobs)
    assert np.array_equal(matrix, expected) and matrix.dtype == expected.dtype
    assert np.array_equal(has_emb, expected_has)


@pytest.mark.parametrize('seed', range(12))
def test_the_matrix_is_the_one_of_the_whole_list_in_any_read_order(seed):
    """Bit for bit, with unknown, zero and other-size vectors, whichever dimension is read first."""
    rng = np.random.default_rng(seed)
    blobs = []
    for size in rng.choice([0, 5, 8, 8, 9] if seed % 3 else [5, 8], size=40 + seed):
        vector = rng.normal(size=size, scale=rng.choice([1e-3, 1, 900])).astype(np.float32)
        blobs.append(None if size == 0 else embedding_to_bytes(vector * rng.choice([0, 1, 1, 1])))
    _assert_same_as_reference(blobs, rng.permutation(len(blobs)).tolist())


def test_between_two_equally_frequent_sizes_the_lowest_row_decides():
    blobs = [embedding_to_bytes(np.ones(size)) for size in (9, 5, 5, 9)]
    _assert_same_as_reference(blobs, [0, 1, 2, 3])
    _assert_same_as_reference(blobs, [1, 0, 3, 2])


def test_the_embeddings_are_never_in_memory_twice(tmp_path):
    photos, dim = 60, 60_000
    db_path = str(tmp_path / 'library.db')
    init_database(db_path)
    rng = np.random.default_rng(4)
    with closing(sqlite3.connect(db_path)) as conn:
        conn.executemany('INSERT INTO photos (path, filename, phash, clip_embedding) VALUES (?, ?, ?, ?)', (
            (f'/l/{n}.jpg', f'{n}.jpg', f'{int(rng.integers(2 ** 63)):016x}', rng.random(dim, dtype=np.float32).tobytes())
            for n in range(photos)))
        conn.commit()
    detect_duplicates(db_path, defaults_path())  # imports and caches are not part of the measurement
    tracemalloc.start()
    try:
        detect_duplicates(db_path, defaults_path())
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    one_copy = photos * dim * 4
    assert one_copy < peak < 1.5 * one_copy


@pytest.mark.parametrize('settings, bits, grouped', [
    ({}, 4, True),
    ({}, 6, True),
    ({}, 7, False),
    ({'prefilter_hamming': 12}, 8, True),
])
def test_photos_that_look_alike_are_copies_only_when_their_hashes_nearly_match(tmp_path, settings, bits, grouped):
    """The next frame of a series has almost the same embedding; its hash tells it from a copy."""
    config_path = tmp_path / 'scoring_config.json'
    config_path.write_text(json.dumps({'duplicate_detection': settings}), encoding='utf-8')
    db_path = str(tmp_path / 'library.db')
    init_database(db_path)
    with closing(sqlite3.connect(db_path)) as conn:
        conn.executemany('INSERT INTO photos (path, filename, phash, clip_embedding) VALUES (?, ?, ?, ?)', [
            (f'/l/{name}.jpg', f'{name}.jpg', f'{phash:016x}', embedding_to_bytes(_norm([1, 0, 0, 0])))
            for name, phash in (('a', 0), ('b', 2 ** bits - 1))])
        conn.commit()
        detect_duplicates(db_path, str(config_path))
        groups = {group for (group,) in conn.execute('SELECT duplicate_group_id FROM photos')}
    assert groups == ({1} if grouped else {None})


@pytest.mark.parametrize('sizes, lead', [
    ([(6000, 4000), (3000, 2000)], 0),
    ([(6000, 4000), (2000, 3000)], 0),
    ([(6000, 4000), (5640, 3760)], 0),       # 88 % of the pixels
    ([(6000, 4000), (5700, 3800)], 1),       # 90 %, as a RAW and its JPEG: the score decides
    ([(6000, 4000), (641, 427)], 0),
    ([(6000, 4000), (640, 427)], 1),         # the size of the thumbnail: unknown
    ([(480, 640), (320, 480)], 1),
    ([(4000, 6000), (6000, 4000)], 1),       # a copy stored turned is as large as its original
    ([(6000, 4000), (None, None)], 1),       # an unknown size counts as full size
    ([(6000, 4000), (0, 0)], 1),
    ([(None, None), (None, None)], 1),
    ([(6000, 4000), (6000, 4000), (1500, 1000)], 1),
])
def test_the_best_scored_full_size_copy_leads_its_group(tmp_path, sizes, lead):
    """Every member scores higher than the one before it."""
    db_path = str(tmp_path / 'library.db')
    init_database(db_path)
    with closing(sqlite3.connect(db_path)) as conn:
        conn.executemany(
            'INSERT INTO photos (path, filename, phash, aggregate, image_width, image_height) VALUES (?, ?, ?, ?, ?, ?)',
            [(f'/l/{n}.jpg', f'{n}.jpg', f'{0:016x}', 6 + n, *size) for n, size in enumerate(sizes)])
        conn.commit()
        detect_duplicates(db_path, defaults_path())
        leads = [path for (path,) in conn.execute('SELECT path FROM photos WHERE is_duplicate_lead = 1')]
    assert leads == [f'/l/{lead}.jpg']


def test_evaluate_dedup_thresholds_precision_recall():
    from utils.duplicate import evaluate_dedup_thresholds
    # 3 true dups at high cosine, 2 non-dups at low cosine.
    pairs = [(0.97, True), (0.95, True), (0.91, True), (0.70, False), (0.60, False)]
    res = {r['threshold']: r for r in evaluate_dedup_thresholds(pairs, [0.90, 0.96])}
    # At 0.90: all 3 dups predicted, no false positives -> perfect.
    assert res[0.90]['precision'] == 1.0 and res[0.90]['recall'] == 1.0
    # At 0.96: only the 0.97 dup predicted -> precision 1.0, recall 1/3.
    assert res[0.96]['tp'] == 1 and res[0.96]['fn'] == 2
    assert res[0.96]['precision'] == 1.0
    assert round(res[0.96]['recall'], 2) == 0.33
