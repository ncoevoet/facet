"""Person and colour similarity (``GET /api/similar_photos``) scored in batches."""

import sqlite3

import numpy as np
import pytest

from api.routers import gallery
from db.embedding_space import active_embedding_model, expected_dim
from db.schema import init_database
from utils.histogram import pack_histogram


class _SmallCap:
    """A connection on which a 50,000-row cap is reached after 3 rows."""

    def __init__(self, conn):
        self._conn = conn

    def execute(self, sql, params=()):
        return self._conn.execute(sql.replace('LIMIT 50000', 'LIMIT 3'), params)


@pytest.fixture
def library(tmp_path, monkeypatch):
    monkeypatch.setattr(gallery, 'get_visibility_clause', lambda *a, **k: ('1=1', []))
    monkeypatch.setattr(gallery, '_SIMILAR_BATCH', 2)
    db = str(tmp_path / 'similar.db')
    init_database(db)
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()


def _face(conn, path, *cosines):
    """A photo whose faces have the given cosine similarity to the axis 0."""
    conn.execute(
        "INSERT INTO photos (path, filename, date_taken, aggregate, aesthetic)"
        " VALUES (?, ?, '2024:01:02 03:04:05', 7.5, 6.5)", (path, f'name of {path}'))
    model = active_embedding_model()
    for index, cosine in enumerate(cosines):
        vector = np.zeros(expected_dim(model), dtype=np.float32)
        vector[0], vector[1] = cosine, (1 - cosine ** 2) ** 0.5
        conn.execute(
            "INSERT INTO faces (photo_path, face_index, embedding, embedding_model)"
            " VALUES (?, ?, ?, ?)", (path, index, (vector * 3).tobytes(), model))


def _person(conn, min_similarity=0.0):
    results, message = gallery._find_similar_person(conn, {}, 'src.jpg', min_similarity, '1=1', [])
    assert message is None
    return [(r['path'], r['similarity']) for r in results]


def test_person_finds_the_best_match_past_the_old_cap(library):
    _face(library, 'src.jpg', 1.0)
    for index in range(6):
        _face(library, f'weak{index}.jpg', 0.1)
    _face(library, 'best.jpg', 0.9)

    assert _person(_SmallCap(library))[0] == ('best.jpg', 0.9)


def test_person_keeps_each_photo_once_in_row_order_among_ties(library):
    _face(library, 'src.jpg', 1.0)
    _face(library, 'tie1.jpg', 0.5)
    _face(library, 'two_faces.jpg', 0.8, 0.2)
    _face(library, 'low.jpg', 0.3)
    _face(library, 'tie2.jpg', 0.5)

    assert _person(library, min_similarity=0.5) == [
        ('two_faces.jpg', 0.8), ('tie1.jpg', 0.5), ('tie2.jpg', 0.5)]


def test_person_takes_the_closest_of_several_source_faces(library):
    _face(library, 'src.jpg', 1.0, 0.0)
    _face(library, 'like_first.jpg', 0.9)
    _face(library, 'like_second.jpg', 0.0)

    assert _person(library) == [('like_second.jpg', 1.0), ('like_first.jpg', 0.9)]


def test_person_compares_the_rounded_similarity_with_the_minimum(library):
    _face(library, 'src.jpg', 1.0)
    _face(library, 'rounds_up.jpg', 0.49996)
    _face(library, 'rounds_down.jpg', 0.49994)

    assert _person(library, min_similarity=0.5) == [('rounds_up.jpg', 0.5)]


def test_person_skips_embeddings_it_cannot_compare(library):
    _face(library, 'src.jpg', 1.0)
    _face(library, 'good.jpg', 0.5)
    for name, blob in (('empty.jpg', b''), ('short.jpg', b'\x01' * 5),
                       ('zero.jpg', bytes(4 * expected_dim(active_embedding_model())))):
        _face(library, name, 0.9)
        library.execute("UPDATE faces SET embedding = ? WHERE photo_path = ?", (blob, name))

    assert _person(library) == [('good.jpg', 0.5)]


def test_person_leaves_out_photos_the_account_may_not_see(library, monkeypatch):
    _face(library, 'src.jpg', 1.0)
    _face(library, 'hidden.jpg', 0.9)
    _face(library, 'seen.jpg', 0.5)
    monkeypatch.setattr(gallery, 'get_visibility_clause',
                        lambda *a, **k: ('p.path != ?', ['hidden.jpg']))

    assert _person(library) == [('seen.jpg', 0.5)]


def test_a_match_carries_its_own_photo_fields(library):
    _face(library, 'src.jpg', 1.0)
    _face(library, 'a.jpg', 0.5)

    results, _ = gallery._find_similar_person(library, {}, 'src.jpg', 0.0, '1=1', [])
    assert results == [{'path': 'a.jpg', 'filename': 'name of a.jpg', 'similarity': 0.5,
                        'date_taken': '2024:01:02 03:04:05', 'aggregate': 7.5, 'aesthetic': 6.5}]


def _counts(peak):
    """Half the pixels in bin 0 and half in ``peak``."""
    counts = np.zeros(256)
    counts[0] = counts[peak] = 0.5
    return counts


def _histogram(peak, legacy=False, rgb_peak=None):
    """A stored histogram; ``legacy`` holds luminance alone, as scans once wrote it."""
    luma = _counts(peak)
    if legacy:
        return luma.astype('<f4').tobytes()
    return pack_histogram(luma, *[luma if rgb_peak is None else _counts(rgb_peak)] * 3)


def _colour_photo(conn, path, blob, monochrome=0):
    conn.execute(
        "INSERT INTO photos (path, filename, histogram_data, mean_saturation,"
        " mean_luminance, is_monochrome) VALUES (?, ?, ?, 0, 0, ?)", (path, path, blob, monochrome))


def _colour(conn, min_similarity=0.0):
    source = dict(conn.execute("SELECT * FROM photos WHERE path = 'src.jpg'").fetchone())
    results, total, message = gallery._find_similar_color(
        conn, source, 'src.jpg', min_similarity, '1=1', [], 0, 500, 'x')
    assert message is None and total == len(results)
    return [(r['path'], r['similarity']) for r in results]


def test_colour_scores_every_batch_and_keeps_row_order_among_ties(library):
    _colour_photo(library, 'src.jpg', _histogram(10))
    _colour_photo(library, 'half1.jpg', _histogram(20))
    _colour_photo(library, 'broken.jpg', b'\x00' * 12)
    _colour_photo(library, 'half2.jpg', _histogram(30))
    _colour_photo(library, 'same.jpg', _histogram(10))

    assert _colour(library) == [('same.jpg', 0.9), ('half1.jpg', 0.55), ('half2.jpg', 0.55)]
    assert _colour(library, min_similarity=0.6) == [('same.jpg', 0.9)]


def test_colour_one_legacy_candidate_in_a_later_batch_puts_all_on_luma(library):
    luma, other = np.zeros(256), np.zeros(256)
    luma[10] = other[200] = 1.0
    _colour_photo(library, 'src.jpg', pack_histogram(luma, luma, luma, luma))
    _colour_photo(library, 'other_rgb.jpg', pack_histogram(luma, other, other, other))
    _colour_photo(library, 'filler.jpg', _histogram(20))
    assert dict(_colour(library))['other_rgb.jpg'] == 0.48

    _colour_photo(library, 'legacy.jpg', _histogram(30, legacy=True))
    for index in range(4):
        _colour_photo(library, f'later{index}.jpg', _histogram(20))
    assert dict(_colour(library))['other_rgb.jpg'] == 0.9


def test_colour_mixed_formats_keep_row_order_among_ties(library, monkeypatch):
    monkeypatch.setattr(gallery, '_SIMILAR_BATCH', 10)
    _colour_photo(library, 'src.jpg', _histogram(10))
    _colour_photo(library, 'legacy1.jpg', _histogram(20, legacy=True))
    _colour_photo(library, 'current.jpg', _histogram(30))
    _colour_photo(library, 'legacy2.jpg', _histogram(40, legacy=True))

    assert [path for path, _ in _colour(library)] == ['legacy1.jpg', 'current.jpg', 'legacy2.jpg']


def test_colour_a_legacy_source_is_compared_on_luma_alone(library):
    _colour_photo(library, 'src.jpg', _histogram(10, legacy=True))
    _colour_photo(library, 'half.jpg', _histogram(20, legacy=True))
    _colour_photo(library, 'other_rgb.jpg', _histogram(10, rgb_peak=200))
    assert _colour(library) == [('other_rgb.jpg', 0.9), ('half.jpg', 0.55)]

    library.execute("DELETE FROM photos WHERE path = 'half.jpg'")
    assert _colour(library) == [('other_rgb.jpg', 0.9)]


def test_colour_a_monochrome_source_matches_monochrome_photos_only(library):
    _colour_photo(library, 'src.jpg', _histogram(10), monochrome=1)
    _colour_photo(library, 'colour.jpg', _histogram(10))
    _colour_photo(library, 'half.jpg', _histogram(20), monochrome=1)
    _colour_photo(library, 'same.jpg', _histogram(10), monochrome=1)

    assert _colour(library) == [('same.jpg', 1.0), ('half.jpg', 0.65)]


def test_colour_compares_the_exact_similarity_with_the_minimum(library):
    _colour_photo(library, 'src.jpg', _histogram(10))
    _colour_photo(library, 'just_under.jpg', _histogram(10))
    library.execute("UPDATE photos SET mean_saturation = 0.004 WHERE path = 'just_under.jpg'")

    assert _colour(library) == [('just_under.jpg', 0.9)]
    assert _colour(library, min_similarity=0.9) == []


def test_the_list_stops_at_the_500_best(library, monkeypatch):
    monkeypatch.setattr(gallery, '_SIMILAR_BATCH', 100)
    _colour_photo(library, 'src.jpg', _histogram(10))
    for index in range(500):
        _colour_photo(library, f'half{index}.jpg', _histogram(20))
    _colour_photo(library, 'same.jpg', _histogram(10))

    paths = [path for path, _ in _colour(library)]
    assert len(paths) == 500
    assert paths[0] == 'same.jpg' and paths[-1] == 'half498.jpg'
