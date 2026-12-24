"""Visual similarity on shared evidence, pagination and the ranking cache.

Synthetic pHashes and embeddings in databases built by ``init_database``; no
models or images. Direct ranking tests use a private tmp database so they can
seed hundreds of rows; the API tests seed the shared session database through
``seed_photos_prefix`` and go through the real auth and visibility chain.
"""
import math
import re
import sqlite3
from unittest import mock

import numpy as np
import pytest

from api import config, visual_similarity
from api.db_helpers import get_visibility_clause
from api.routers import gallery
from api.routers.gallery import _similar_result
from api.visual_similarity import NO_VISUAL_FEATURES, find_visual_page
from db.schema import init_database
from utils.histogram import pack_histogram


@pytest.fixture(autouse=True)
def _clear_ranking_cache():
    visual_similarity.clear_ranking_cache()
    yield
    visual_similarity.clear_ranking_cache()


def _blob(values):
    return np.array(values, dtype=np.float32).tobytes()


@pytest.fixture(params=['with_index', 'without_index'])
def db(tmp_path, request):
    """A schema-initialised tmp database, with and without ``idx_post_scan``.

    The two variants take the two read strategies of ``_collect`` (index-backed
    pHash pass + embedding pass, or a single table pass); both must agree.
    """
    path = str(tmp_path / 'visual.db')
    init_database(path)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    if request.param == 'without_index':
        conn.execute('DROP INDEX idx_post_scan')
    yield conn
    conn.close()


def add(conn, path, phash=None, embedding=None):
    if embedding is not None and not isinstance(embedding, (bytes, str)):
        embedding = _blob(embedding)
    conn.execute(
        'INSERT INTO photos (path, filename, phash, clip_embedding) VALUES (?, ?, ?, ?)',
        (path, path, phash, embedding),
    )
    conn.commit()


def search(conn, source, threshold=0.0, vis=('1=1', [])):
    """The complete ranked list (one page as large as the library) and the message."""
    page, total, message = find_visual_page(
        conn, source, 'source', threshold, vis[0], list(vis[1]), 0, 10 ** 6, _similar_result,
    )
    assert total == len(page)
    return page, message


def test_phash_only_full_similarity(db):
    add(db, 'same', '0')
    results, _ = search(db, {'phash': '0'}, 0.95)
    assert results[0]['similarity'] == 1


def test_clip_only_source_and_candidates_not_hidden_by_other_phash(db):
    add(db, 'phash-only', 'f')
    add(db, 'embedding-only', None, [1, 0])
    results, _ = search(db, {'clip_embedding': _blob([1, 0])})
    assert [r['path'] for r in results] == ['embedding-only']


def test_pairwise_available_weights(db):
    add(db, 'hash', '0')
    add(db, 'clip', None, [1, 0])
    add(db, 'both', '0', [0, 1])
    results, _ = search(db, {'phash': '0', 'clip_embedding': _blob([1, 0])})
    assert {r['path']: r['similarity'] for r in results} == {'hash': 1.0, 'clip': 1.0, 'both': 0.3}


@pytest.mark.parametrize('broken', [
    b'x', _blob([float('nan'), 0]), _blob([1, 0, 0]), bytes(8),
], ids=['odd-bytes', 'nan', 'other-dimension', 'zero-norm'])
def test_bad_embedding_never_aborts_or_fake_matches_but_preserves_hash(db, broken):
    add(db, 'hash-fallback', '0', broken)
    add(db, 'invalid-only', None, broken)
    results, _ = search(db, {'phash': '0', 'clip_embedding': _blob([1, 0])})
    assert [r['path'] for r in results] == ['hash-fallback']


def test_invalid_hash_unknown_excluded_at_zero(db):
    add(db, 'bad', 'z')
    add(db, 'negative', '-1')
    add(db, 'too-wide', '1' * 17)
    add(db, 'unknown')
    assert search(db, {'phash': '0'})[0] == []


def test_missing_source_features_report_a_machine_code(db):
    add(db, 'indexed', '0')
    results, message = search(db, {})
    assert results == []
    assert message == NO_VISUAL_FEATURES


def test_identical_float32_embeddings_at_100_percent_boundary(db):
    rng = np.random.default_rng(42)
    for _ in range(100):
        vector = rng.normal(size=16).astype(np.float32).tobytes()
        db.execute('DELETE FROM photos')
        add(db, 'identical', None, vector)
        results, _ = search(db, {'clip_embedding': vector}, 1.0)
        assert results[0]['similarity'] == 1.0
    db.execute('DELETE FROM photos')
    add(db, 'near-but-not-identical', None, [1, 0.001])
    assert search(db, {'clip_embedding': _blob([1, 0])}, 1.0)[0] == []


def test_ranking_is_similarity_descending_then_path(db):
    # Hamming 0, 1, 1, 8 and 32 against the all-zero reference hash.
    add(db, 'far', '00000000ffffffff')
    add(db, 'mid', '00000000000000ff')
    add(db, 'one-b', '0000000000000001')
    add(db, 'one-a', '8000000000000000')
    add(db, 'exact', '0')
    results, _ = search(db, {'phash': '0'})
    assert [(r['path'], r['similarity']) for r in results] == [
        ('exact', 1.0), ('one-a', 0.9844), ('one-b', 0.9844), ('mid', 0.875), ('far', 0.5),
    ]


def test_full_set_not_silent_500_and_real_visibility(db):
    """Over 500 matches are all returned, and only what the user may see.

    Visibility comes from the real ``get_visibility_clause`` in multi-user mode,
    not a fabricated column: the user owns ``/mine/`` only.
    """
    for i in range(603):
        add(db, f'/mine/candidate-{i:04}', '0')
    add(db, '/theirs/hidden', '0')
    add(db, '/mine/unindexed')
    with (
        mock.patch('api.db_helpers.is_multi_user_enabled', return_value=True),
        mock.patch('api.db_helpers.get_user_directories', return_value=['/mine']),
    ):
        vis = get_visibility_clause('u1')
    assert vis[0] != '1=1'
    results, _ = search(db, {'phash': '0'}, vis=vis)
    paths = [r['path'] for r in results]
    assert len(paths) == 603
    assert paths == sorted(paths)
    assert '/theirs/hidden' not in paths
    assert len(search(db, {'phash': '0'})[0]) == 604  # the open clause sees it


@pytest.mark.parametrize('threshold', [-0.1, 1.1, float('nan'), float('inf')])
def test_invalid_threshold_rejected(db, threshold):
    with pytest.raises(ValueError):
        search(db, {'phash': '0'}, threshold)


def test_index_backed_pass_reads_hashes_from_the_covering_index(db):
    """With ``idx_post_scan`` present the pHash read never touches the table rows.

    ``phash`` is stored after the inline embedding; reading it from the
    table walks each row's overflow chain, which is what made this endpoint slow.
    """
    has_index = db.execute(
        "SELECT 1 FROM sqlite_master WHERE name = 'idx_post_scan'").fetchone() is not None
    add(db, 'candidate', '0', [1, 0])
    statements = []
    db.set_trace_callback(statements.append)
    search(db, {'phash': '0', 'clip_embedding': _blob([1, 0])})
    db.set_trace_callback(None)
    hash_reads = [s for s in statements if 'SELECT rowid, path, phash FROM' in s]
    if not has_index:  # one table pass serves both features
        assert not hash_reads
        assert len([s for s in statements if 'SELECT rowid, path, phash, clip_embedding FROM' in s]) == 1
        return
    assert len(hash_reads) == 1
    plan = ' '.join(r[3] for r in db.execute('EXPLAIN QUERY PLAN ' + hash_reads[0]))
    assert 'COVERING INDEX idx_post_scan' in plan


# --- Equivalence: vectorised ranking == the per-row formula it replaced -------

def _scalar_phash(value):
    if not isinstance(value, str) or re.fullmatch(r'[0-9a-fA-F]{1,16}', value) is None:
        return None
    return int(value, 16)


def _scalar_embedding(value):
    if not isinstance(value, (bytes, bytearray, memoryview)):
        return None
    try:
        vector = np.frombuffer(value, dtype=np.float32).astype(np.float64)
    except (ValueError, TypeError):
        return None
    if vector.size == 0 or not np.isfinite(vector).all():
        return None
    norm = float(np.linalg.norm(vector))
    if not math.isfinite(norm) or norm < 1e-10:
        return None
    return vector / norm


def _scalar_reference(conn, source, threshold):
    """The per-row scoring loop this PR first shipped, kept verbatim as the oracle."""
    reference_hash = _scalar_phash(source.get('phash'))
    reference_embedding = _scalar_embedding(source.get('clip_embedding'))
    matches = []
    for row in conn.execute('SELECT path, phash, clip_embedding FROM photos WHERE path != ?', ['source']):
        candidate_hash = _scalar_phash(row['phash'])
        weighted = weight = 0.0
        if reference_hash is not None and candidate_hash is not None:
            weighted += .3 * (1 - (reference_hash ^ candidate_hash).bit_count() / 64)
            weight += .3
        if reference_embedding is not None:
            candidate_embedding = _scalar_embedding(row['clip_embedding'])
            if candidate_embedding is not None and candidate_embedding.shape == reference_embedding.shape:
                cosine = float(np.dot(reference_embedding, candidate_embedding))
                roundoff = 8 * np.finfo(np.float64).eps * reference_embedding.size
                if abs(1.0 - cosine) <= roundoff:
                    cosine = 1.0
                weighted += .7 * min(1.0, max(0.0, cosine))
                weight += .7
        if not weight:
            continue
        similarity = weighted / weight
        if similarity >= threshold:
            matches.append((row['path'], round(similarity, 4)))
    matches.sort(key=lambda item: (-item[1], item[0]))
    return matches


def _random_rows(rng, reference_vector, count=500):
    """Candidates mixing valid, missing, invalid and other-dimension features."""
    def random_hash():
        kind = rng.integers(10)
        if kind == 0:
            return None
        if kind == 1:
            return str(rng.choice(['z', '-1', '1' * 17, '', ' 1', '0x1f', 'g0']))
        width = int(rng.integers(1, 17))
        return ''.join(rng.choice(list('0123456789abcdefABCDEF'), size=width))

    def random_embedding():
        kind = rng.integers(12)
        if kind == 0:
            return None
        if kind == 1:
            return b'xyz'
        if kind == 2:
            return _blob(rng.normal(size=24))  # other dimension
        if kind == 3:
            return _blob([np.nan] + list(rng.normal(size=15)))
        if kind == 4:
            return _blob([np.inf] + list(rng.normal(size=15)))
        if kind == 5:
            return bytes(64)  # zero norm
        if kind == 6:
            return reference_vector.tobytes()  # identical
        if kind == 7:
            return (reference_vector + rng.normal(scale=1e-3, size=16)).astype(np.float32).tobytes()
        return _blob(rng.normal(size=16))

    return [(f'/eq/{i:04}', random_hash(), random_embedding()) for i in range(count)]


@pytest.mark.parametrize('source_kind', ['both', 'hash_only', 'embedding_only'])
def test_vectorised_ranking_matches_the_scalar_formula(db, source_kind):
    rng = np.random.default_rng(216)
    reference_vector = rng.normal(size=16).astype(np.float32)
    for path, phash, embedding in _random_rows(rng, reference_vector):
        db.execute('INSERT INTO photos (path, filename, phash, clip_embedding) VALUES (?, ?, ?, ?)',
                   (path, path, phash, embedding))
    db.commit()
    source = {
        'phash': None if source_kind == 'embedding_only' else '3c3c3c3c00ff00ff',
        'clip_embedding': None if source_kind == 'hash_only' else reference_vector.tobytes(),
    }
    for threshold in (0.0, 0.35, 0.5, 0.7, 0.95, 1.0):
        expected = _scalar_reference(db, source, threshold)
        got = [(r['path'], r['similarity']) for r in search(db, source, threshold)[0]]
        assert got == expected, f'threshold {threshold}'
    assert len(_scalar_reference(db, source, 0.0)) > 200  # most of the mix is comparable


# --- The ranking cache --------------------------------------------------------

def test_cache_is_keyed_by_threshold_and_visibility(db):
    for i in range(10):
        add(db, f'/mine/{i}', f'{i:x}')
    add(db, '/theirs/0', '0')
    scope = ('db', 'token')

    def total(threshold, vis_sql, vis_params):
        return find_visual_page(db, {'phash': '0'}, 'source', threshold, vis_sql, vis_params,
                                0, 5, _similar_result, cache_scope=scope)[1]

    assert total(0.0, '1=1', []) == 11
    # Within one bit of 0: /mine/ hashes 0, 1, 2, 4, 8 and /theirs/0.
    assert total(0.98, '1=1', []) == 6
    assert total(0.0, "path LIKE ?", ['/mine/%']) == 10


def test_no_features_case_is_never_cached(db):
    add(db, 'indexed', '0')
    _, _, message = find_visual_page(db, {}, 'source', 0.0, '1=1', [], 0, 5, _similar_result,
                                     cache_scope=('db', 'token'))
    assert message == NO_VISUAL_FEATURES
    assert not visual_similarity._ranking_cache


def test_one_time_change_token_is_never_stored(db):
    add(db, 'indexed', '0')
    for token in ('x1', 'x2'):
        page, total, message = find_visual_page(db, {'phash': '0'}, 'source', 0.0, '1=1', [], 0, 5,
                                                _similar_result, cache_scope=('db', token))
        assert total == 1 and message is None
    assert not visual_similarity._ranking_cache
    find_visual_page(db, {'phash': '0'}, 'source', 0.0, '1=1', [], 0, 5, _similar_result,
                     cache_scope=('db', '3:1:2:4'))
    assert len(visual_similarity._ranking_cache) == 1


def test_cache_expires_and_stays_bounded(monkeypatch):
    ranking = (np.zeros(0, dtype=np.int64), np.zeros(0))
    visual_similarity._store_ranking('k', 100.0, ranking)
    assert visual_similarity._cached_ranking('k', 100.0 + 1) is ranking
    ttl = visual_similarity.RANKING_CACHE_TTL_SECONDS
    assert visual_similarity._cached_ranking('k', 100.0 + ttl) is None
    for i in range(visual_similarity.RANKING_CACHE_MAX_ENTRIES + 3):
        visual_similarity._store_ranking(i, 0.0, ranking)
    assert len(visual_similarity._ranking_cache) == visual_similarity.RANKING_CACHE_MAX_ENTRIES
    assert 0 not in visual_similarity._ranking_cache


# --- Through the API ----------------------------------------------------------

PREFIX = '/visual-similarity-api/'


def _row(name, phash='0', luminance=0.0):
    """A photo both modes can compare; by colour, ``luminance`` alone sets it apart from the source."""
    return {'path': PREFIX + name, 'filename': name, 'phash': phash, 'is_monochrome': 0, 'mean_saturation': 0.0,
            'mean_luminance': luminance, 'histogram_data': pack_histogram(*[np.ones(256)] * 4)}


def _seed_api_library(seed, count=603, candidate_hash='f' * 16):
    seed(PREFIX, [_row('source.jpg')] + [_row(f'candidate-{i:04}.jpg', candidate_hash) for i in range(count)])


def _similar(client, **params):
    resp = client.get(f'/api/similar_photos/{PREFIX}source.jpg', params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_api_zero_threshold_paginates_past_500(anonymous_client, seed_photos_prefix):
    _seed_api_library(seed_photos_prefix)
    first = _similar(anonymous_client, min_similarity=0, limit=500)
    second = _similar(anonymous_client, min_similarity=0, limit=500, offset=500)
    positive = _similar(anonymous_client, min_similarity=0.01)
    assert positive['total'] == 0
    assert all(r['similarity'] == 0 for r in first['similar'])
    assert first['total'] == second['total'] == 603
    assert first['has_more'] and not second['has_more']
    assert len(first['similar']) == 500 and len(second['similar']) == 103
    assert not {r['path'] for r in first['similar']} & {r['path'] for r in second['similar']}
    assert 'message' not in first


@pytest.mark.parametrize('mode, module, ranker, same_picture', [
    ('visual', visual_similarity, 'rank_visual', 1.0), ('color', gallery, '_rank_color', 0.89)])
def test_api_later_pages_slice_the_cached_ranking(anonymous_client, seed_photos_prefix, monkeypatch,
                                                  mode, module, ranker, same_picture):
    _seed_api_library(seed_photos_prefix, count=30, candidate_hash='0')
    calls = []
    rank = getattr(module, ranker)

    def counting(*args, **kwargs):
        calls.append(args[3])
        return rank(*args, **kwargs)

    monkeypatch.setattr(module, ranker, counting)
    pages = [_similar(anonymous_client, mode=mode, min_similarity=0.5, limit=10, offset=o) for o in (0, 10, 20)]
    assert len(calls) == 1
    assert [len(p['similar']) for p in pages] == [10, 10, 10]
    # A different threshold is a different ranking, never a slice of this one.
    assert _similar(anonymous_client, mode=mode, min_similarity=same_picture)['total'] == 30
    assert len(calls) == 2
    # Any committed write moves the database change token: the next page rescans.
    seed_photos_prefix(PREFIX, [_row('late.jpg')])
    assert _similar(anonymous_client, mode=mode, min_similarity=0.5, limit=10, offset=20)['total'] == 31
    assert len(calls) == 3


def test_api_colour_pages_join_up_to_the_500_best_in_order(anonymous_client, seed_photos_prefix):
    # Ties in pairs, stored worst first: neither the row order nor the names give the order by themselves.
    names = [f'{i:03}.jpg' for i in range(504)]
    seed_photos_prefix(PREFIX, [_row('source.jpg')] + [
        _row(name, luminance=(503 - i) // 2 * 0.01) for i, name in enumerate(names)])
    pages = [_similar(anonymous_client, mode='color', min_similarity=0.5, limit=120, offset=offset)
             for offset in range(0, 500, 120)]
    assert [page['total'] for page in pages] == [500] * 5
    assert [page['has_more'] for page in pages] == [True] * 4 + [False]
    best_first = [name for pair in range(502, -1, -2) for name in names[pair:pair + 2]]
    assert [photo['filename'] for page in pages for photo in page['similar']] == best_first[:500]


def test_api_accounts_and_modes_never_share_a_ranking(edition_client, regular_client, seed_photos_prefix, monkeypatch):
    seed_photos_prefix(PREFIX, [_row('shared/source.jpg'), _row('a/mine.jpg'), _row('b/theirs.jpg', luminance=2.0)])
    monkeypatch.setattr('api.db_helpers.is_multi_user_enabled', lambda: True)
    monkeypatch.setitem(config._FULL_CONFIG, 'users', {
        'test': {'directories': [PREFIX + 'shared', PREFIX + 'a']},
        'u1': {'directories': [PREFIX + 'shared', PREFIX + 'b']}})

    def found(client, mode):
        body = client.get(f'/api/similar_photos/{PREFIX}shared/source.jpg', params={'mode': mode}).json()
        return [(photo['filename'], photo['similarity']) for photo in body['similar']]

    for _ in range(2):
        assert found(edition_client, 'visual') == [('a/mine.jpg', 1.0)]
        assert found(regular_client, 'visual') == [('b/theirs.jpg', 1.0)]
        assert found(edition_client, 'color') == [('a/mine.jpg', 0.9)]
        assert found(regular_client, 'color') == [('b/theirs.jpg', 0.88)]
    assert len(visual_similarity._ranking_cache) == 4
    # Taking a folder away from an account applies to its next page.
    config._FULL_CONFIG['users']['test']['directories'] = [PREFIX + 'shared']
    assert found(edition_client, 'visual') == found(edition_client, 'color') == []


@pytest.mark.parametrize('mode, message', [('visual', NO_VISUAL_FEATURES), ('color', 'no_histogram')])
def test_api_reports_missing_features_as_a_code(anonymous_client, seed_photos_prefix, mode, message):
    seed_photos_prefix(PREFIX, [{'path': PREFIX + 'source.jpg', 'filename': 'source.jpg'}, _row('other.jpg')])
    body = _similar(anonymous_client, mode=mode, min_similarity=0)
    assert body['message'] == message
    assert body['similar'] == [] and body['total'] == 0 and body['has_more'] is False


@pytest.mark.parametrize('params', [
    {'offset': -1}, {'limit': 0}, {'limit': 501}, {'min_similarity': -0.1},
    {'min_similarity': 1.1}, {'min_similarity': 'nan'}, {'min_similarity': 'inf'},
])
def test_api_query_validation(anonymous_client, seed_photos_prefix, params):
    _seed_api_library(seed_photos_prefix, count=1)
    resp = anonymous_client.get(f'/api/similar_photos/{PREFIX}source.jpg', params=params)
    assert resp.status_code == 422
