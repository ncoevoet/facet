"""Regression: a restricted single pass must not destroy prior data.

``run_single_pass`` (``--pass X``, ``--recompute-saliency``,
``--recompute-embeddings``) restricts the processor to one model, yet the chunk
still fell through to the full aggregate + save. The full save rebuilds a
~70-column result with defaults for everything the pass did not compute, so a
saliency backfill over an already-scored library reset ``aesthetic`` to 5.0,
NULLed ``tags``/``clip_embedding``/``liqe_score``/``composition_pattern``,
zeroed ``face_count`` and DELETEd every ``faces`` row (person assignments,
thumbnails, landmarks). It also bumped ``scanned_at`` (which ``--force-since``
reads) and re-encoded the thumbnail.

The restricted save must update ONLY the columns the executed pass produced.
"""

import struct
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

# scorer's image loader pulls in imagehash/cv2, which the minimal CI test job
# does not install; skip the whole module there (runs locally / full-dep envs).
pytest.importorskip("imagehash")
pytest.importorskip("cv2")

import numpy as np

from analyzers.main_faces import no_faces_result, unknown_faces_result
from db import init_database, get_connection
from db.thumbnails import thumbnail_sql
from processing.multi_pass import ChunkedMultiPassProcessor
from processing.scorer import Facet, _load_image_modules
from utils.photo_pixels import PhotoPixels

_load_image_modules()  # scorer.py lazily binds PIL Image, BytesIO, …

_IMG = Image.new('RGB', (64, 64), (100, 130, 160))
_EMBED = struct.pack('<4f', 0.1, 0.2, 0.3, 0.4)
_FACE = {
    'index': 0, 'embedding': b'\x01' * 8, 'bbox': [1, 1, 20, 20],
    'confidence': 0.95, 'thumbnail': b'facethumb',
    'landmark_2d_106': b'\x02' * 8, 'eyes_open_score': 8.0, 'smile_score': 6.0,
}


def _scored_result(path):
    """A fully-scored photo dict with every named column the full save binds."""
    return {
        'path': path, 'filename': path.rsplit('/', 1)[-1], 'category': 'portrait',
        'image_width': 64, 'image_height': 64, 'date_taken': '2026:01:01 00:00:00',
        'camera_model': 'X', 'lens_model': 'Y', 'iso': 100, 'f_stop': 2.8,
        'shutter_speed': '1/250', 'focal_length': 50.0, 'focal_length_35mm': 75.0,
        'aesthetic': 8.2, 'face_count': 1, 'face_quality': 7.1, 'eye_sharpness': 6.0,
        'face_sharpness': 5.5, 'face_ratio': 0.3, 'tech_sharpness': 6.0,
        'color_score': 5.0, 'exposure_score': 5.0, 'comp_score': 6.4,
        'isolation_bonus': 1.0, 'is_blink': 0, 'phash': 'seedhash', 'aggregate': 7.5,
        'thumbnail': b'seedthumb', 'clip_embedding': _EMBED, 'raw_sharpness_variance': 1.0,
        'histogram_data': None, 'histogram_spread': 1.0, 'mean_luminance': 0.5,
        'histogram_bimodality': 0.0, 'power_point_score': 5.0, 'raw_color_entropy': 1.0,
        'raw_eye_sharpness': 120.0, 'config_version': 'v1', 'shadow_clipped': 0,
        'highlight_clipped': 0, 'is_silhouette': 0, 'is_group_portrait': 0,
        'leading_lines_score': 5.0, 'face_confidence': 0.95, 'is_monochrome': 0,
        'mean_saturation': 0.4, 'dynamic_range_stops': 8.0, 'noise_sigma': 2.0,
        'contrast_score': 5.0, 'tags': '["portrait"]', 'quality_score': 8.0,
        'topiq_score': 8.2, 'composition_explanation': 'centered', 'scoring_model': 'topiq',
        'composition_pattern': 'rule_of_thirds', 'aesthetic_iaa': 6.0, 'face_quality_iqa': 7.0,
        'liqe_score': 3.7, 'qrealign_score': None, 'aesthetic_v25': None, 'deqa_score': None,
        'subject_sharpness': None, 'subject_prominence': None, 'subject_placement': None,
        'bg_separation': None, 'gps_latitude': None, 'gps_longitude': None,
        'face_details': [dict(_FACE)],
    }


@pytest.fixture()
def seeded(tmp_path):
    """A DB with one fully-scored photo (incl. a face) and a fixed scanned_at."""
    db = str(tmp_path / "single_pass.db")
    init_database(db)
    facet = Facet.__new__(Facet)  # bypass heavy __init__; only db_path/config used
    facet._pending_centroid_persons = set()
    facet.db_path = db
    facet.config = SimpleNamespace(version_hash='v1')
    # Resolved the same way production's _base_record (multi_pass.py) resolves
    # it, so the fixture's seeded row and the code-under-test's UPSERT target
    # the same path on every OS (Windows turns a bare '/p/seed.jpg' into
    # 'D:\\p\\seed.jpg', which would otherwise never match ON CONFLICT(path)).
    path = str(Path(tmp_path / 'seed.jpg').resolve())
    facet.save_photos_batch([_scored_result(path)])
    with get_connection(db, row_factory=False) as conn:
        conn.execute(
            "UPDATE photos SET scanned_at='2020-01-01 00:00:00', star_rating=5 WHERE path=?",
            (path,),
        )
        conn.commit()
    return path, facet, db


def _processor(facet, pass_groups, restricted=True):
    proc = ChunkedMultiPassProcessor.__new__(ChunkedMultiPassProcessor)
    proc.scorer = facet
    proc.restricted = restricted
    proc.pass_groups = pass_groups
    proc.on_error = None
    proc.metrics = {'photos_saved': 0}
    return proc


def _images(path):
    return {path: {'pixels': _IMG, 'width': 64, 'height': 64, 'exif': {}, 'phash': 'seedhash',
                  'thumbnail': b'thumb'}}


def _persist(proc, results, images):
    """Mirror ChunkedMultiPassProcessor._process_chunk's per-chunk persist.

    The ``hasattr`` guard keeps this test red if the restricted save path is
    missing or later removed: without it the chunk falls through to the full
    save, which is exactly the destructive behaviour under test.
    """
    if hasattr(proc, '_save_results_restricted'):
        proc._save_results_restricted(results, images)
    else:
        proc._save_results(results, images)


_SALIENCY = {
    'subject_sharpness': 7.0, 'subject_prominence': 5.0,
    'subject_placement': 6.0, 'bg_separation': 4.0,
    'subject_bbox': [0.1, 0.1, 0.9, 0.9],
}


def test_saliency_pass_preserves_scored_columns_and_faces(seeded):
    path, facet, db = seeded
    proc = _processor(facet, [['saliency']])

    _persist(proc, {path: dict(_SALIENCY)}, _images(path))
    assert proc.metrics['photos_saved'] == 1   # the restricted save counts what it wrote

    with get_connection(db, row_factory=True) as conn:
        row = conn.execute(
            "SELECT aesthetic, tags, clip_embedding, liqe_score, composition_pattern, "
            "topiq_score, face_count, aggregate, star_rating, subject_sharpness, "
            "subject_bbox, scanned_at FROM photos WHERE path=?",
            (path,),
        ).fetchone()
        # Columns the saliency pass did NOT compute survive untouched.
        assert row['aesthetic'] == 8.2
        assert row['tags'] == '["portrait"]'
        assert row['clip_embedding'] == _EMBED
        assert row['liqe_score'] == 3.7
        assert row['composition_pattern'] == 'rule_of_thirds'
        assert row['topiq_score'] == 8.2
        assert row['face_count'] == 1
        assert row['aggregate'] == 7.5
        assert row['star_rating'] == 5
        # scanned_at is not bumped (--force-since reads it).
        assert row['scanned_at'] == '2020-01-01 00:00:00'
        # The saliency columns the pass DID compute are written.
        assert row['subject_sharpness'] == 7.0
        assert row['subject_bbox'] == '[0.1, 0.1, 0.9, 0.9]'
        # The face row survives (person assignments, thumbnail, landmarks).
        assert conn.execute(
            "SELECT COUNT(*) FROM faces WHERE photo_path=?", (path,)
        ).fetchone()[0] == 1


def test_embeddings_pass_preserves_and_syncs_vec(seeded):
    path, facet, db = seeded
    proc = _processor(facet, [['clip']])
    new_embed = struct.pack('<4f', 0.9, 0.8, 0.7, 0.6)

    _persist(proc, {path: {'clip_embedding': new_embed}}, _images(path))

    with get_connection(db, row_factory=True) as conn:
        row = conn.execute(
            "SELECT aesthetic, tags, clip_embedding, liqe_score, face_count "
            "FROM photos WHERE path=?", (path,),
        ).fetchone()
        assert row['clip_embedding'] == new_embed   # refreshed
        assert row['aesthetic'] == 8.2              # preserved
        assert row['tags'] == '["portrait"]'
        assert row['liqe_score'] == 3.7
        assert row['face_count'] == 1
        assert conn.execute(
            "SELECT COUNT(*) FROM faces WHERE photo_path=?", (path,)
        ).fetchone()[0] == 1


def test_faces_refreshed_when_pass_is_insightface(seeded):
    path, facet, db = seeded
    proc = _processor(facet, [['insightface']])
    new_face = {
        'index': 0, 'embedding': b'\x09' * 8, 'bbox': [2, 2, 30, 30],
        'confidence': 0.8, 'thumbnail': b'newthumb',
        'landmark_2d_106': b'\x03' * 8, 'eyes_open_score': 5.0, 'smile_score': 3.0,
    }
    results = {path: {
        'face_count': 1, 'face_quality': 6.0, 'eye_sharpness': 5.0,
        'face_sharpness': 5.0, 'is_blink': 0, 'eyes_open_score': 5.0, 'is_group_portrait': 0,
        'face_confidence': 0.8, 'raw_eye_sharpness': 90.0, 'face_ratio': 0.25,
        'isolation_bonus': 1.0, 'face_details': [new_face],
    }}

    _persist(proc, results, _images(path))

    with get_connection(db, row_factory=True) as conn:
        # Non-face columns are untouched by the face pass.
        row = conn.execute(
            "SELECT aesthetic, tags, clip_embedding, eyes_open_score FROM photos WHERE path=?", (path,),
        ).fetchone()
        assert row['aesthetic'] == 8.2
        assert row['tags'] == '["portrait"]'
        assert row['clip_embedding'] == _EMBED
        assert row['eyes_open_score'] == 5.0
        # The face row is refreshed to the newly-detected face.
        faces = conn.execute(
            "SELECT embedding FROM faces WHERE photo_path=?", (path,),
        ).fetchall()
        assert len(faces) == 1
        assert faces[0]['embedding'] == b'\x09' * 8


@pytest.mark.parametrize('face, stored, expected', [
    ('dark', 0, 1), ('bright', 1, 0), ('none', 1, 0), ('unknown', 1, 1), ('analysis failed', 1, 1)])
def test_the_face_pass_stores_the_silhouette_flag(seeded, face, stored, expected):
    """A full scan judges it later; a failed analysis leaves the stored flag alone."""
    path, facet, db = seeded
    pixels = np.full((64, 64, 3), 230, dtype=np.uint8)
    pixels[20:44, 20:44] = 10 if face == 'dark' else 200
    found = unknown_faces_result() if face == 'unknown' else no_faces_result()
    if face not in ('none', 'unknown'):
        found.update(face_count=1, face_area=24 * 24, face_details=[{**_FACE, 'bbox': [20, 20, 44, 44]}],
                     face_sharpness=None if face == 'analysis failed' else 5.0)
    with get_connection(db, row_factory=False) as conn:
        conn.execute("UPDATE photos SET is_silhouette=? WHERE path=?", (stored, path))
        conn.commit()
    proc = _processor(facet, [['insightface']])
    proc.metrics['rebuild_time'] = 0
    images = {path: {**_images(path)[path], 'pixels': PhotoPixels(pixels)}}
    results = {path: {}}

    proc._pass_insightface(SimpleNamespace(analyze_faces=lambda img: found), images, results)
    _persist(proc, results, images)

    with get_connection(db, row_factory=False) as conn:
        assert conn.execute("SELECT is_silhouette FROM photos WHERE path=?", (path,)).fetchone()[0] == expected


def test_new_photo_gets_row_with_computed_columns_and_thumbnail(seeded, tmp_path):
    _, facet, db = seeded
    proc = _processor(facet, [['saliency']])
    newpath = str(Path(tmp_path / 'brand_new.jpg').resolve())

    _persist(proc, {newpath: dict(_SALIENCY)}, _images(newpath))

    with get_connection(db, row_factory=True) as conn:
        row = conn.execute(
            f"SELECT subject_sharpness, subject_bbox, {thumbnail_sql()} AS thumbnail, scanned_at, "
            "aesthetic, face_count FROM photos WHERE path=?", (newpath,),
        ).fetchone()
        assert row is not None
        assert row['subject_sharpness'] == 7.0
        assert row['subject_bbox'] == '[0.1, 0.1, 0.9, 0.9]'
        assert row['thumbnail'] is not None      # a genuinely new file gets a thumbnail
        assert row['scanned_at'] is not None
        assert row['aesthetic'] is None          # not computed by this pass


def test_full_scan_path_stores_a_computed_aesthetic(seeded):
    """Null-honesty only changes the absent case: a computed aesthetic is stored as is."""
    path, facet, db = seeded
    proc = _processor(facet, [['saliency']], restricted=False)

    proc._save_results({path: {**_SALIENCY, 'aesthetic': 7.25}}, _images(path))

    with get_connection(db, row_factory=True) as conn:
        assert conn.execute(
            "SELECT aesthetic FROM photos WHERE path=?", (path,)).fetchone()['aesthetic'] == 7.25


def test_full_save_stores_the_eyes_open_value(seeded):
    path, facet, db = seeded
    facet.save_photos_batch([{**_scored_result(path), 'eyes_open_score': 3.5}])
    with get_connection(db, row_factory=False) as conn:
        assert conn.execute("SELECT eyes_open_score FROM photos WHERE path=?", (path,)).fetchone() == (3.5,)


def test_full_save_without_aesthetic_or_face_pass_stores_unknown(seeded):
    """The non-restricted branch is null-honest (issue #185): a metric whose pass did
    not run is stored NULL rather than a neutral default, and a save with no face
    pass (face_details None) keeps the stored faces instead of dropping them."""
    path, facet, db = seeded
    proc = _processor(facet, [['saliency']], restricted=False)

    proc._save_results({path: dict(_SALIENCY)}, _images(path))

    with get_connection(db, row_factory=True) as conn:
        row = conn.execute(
            "SELECT aesthetic, tags, face_count, subject_sharpness FROM photos WHERE path=?",
            (path,),
        ).fetchone()
        assert row['aesthetic'] is None          # no aesthetic pass ran: unknown, stored NULL (was 5.0)
        assert row['tags'] is None
        assert row['face_count'] is None         # no face pass ran: unknown, stored NULL (was 0)
        assert row['subject_sharpness'] == 7.0
        assert conn.execute(
            "SELECT COUNT(*) FROM faces WHERE photo_path=?", (path,)
        ).fetchone()[0] == 1                      # no face pass ran (face_details None): stored face kept (was dropped)


def test_full_rescan_clears_decline_even_when_scan_fingerprint_is_identical(seeded, monkeypatch):
    from contextlib import contextmanager
    import processing.scorer as scorer_module

    path, facet, db = seeded

    @contextmanager
    def fixed_clock_connection(*args, **kwargs):
        with get_connection(*args, **kwargs) as conn:
            conn.create_function('datetime', -1, lambda *_: '2026-11-02 01:00:00')
            yield conn

    monkeypatch.setattr(scorer_module, 'get_connection', fixed_clock_connection)
    result = _scored_result(path)
    result['face_quality_iqa'] = None
    facet.save_photos_batch([result])
    with get_connection(db, row_factory=False) as conn:
        before = conn.execute(f'SELECT scanned_at, {thumbnail_sql()} FROM photos WHERE path=?', (path,)).fetchone()
        conn.execute("INSERT INTO iqa_declined SELECT path,'topiq_nr_face',scanned_at || '|' || thumbnail_bytes FROM photos WHERE path=?", (path,))
        conn.commit()
    facet.save_photos_batch([_scored_result(path) | {'face_quality_iqa': None}])
    with get_connection(db, row_factory=False) as conn:
        assert conn.execute(f'SELECT scanned_at, {thumbnail_sql()} FROM photos WHERE path=?', (path,)).fetchone() == before
        assert conn.execute('SELECT COUNT(*) FROM iqa_declined WHERE photo_path=?', (path,)).fetchone()[0] == 0
