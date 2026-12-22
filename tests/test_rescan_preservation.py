"""Regression test for re-scan data loss (whole-project review Findings 20 & 21).

`INSERT OR REPLACE INTO photos` was DELETE-then-INSERT on a PK conflict, so a
`--force` re-scan cascade-deleted the photo's faces, tags, comparisons,
learned_scores and user_preferences, and NULLed every preserved column
(ratings, captions, moments, vlm_critique). The save path now UPSERTs, so a
re-save must leave all user/derived data intact and only refresh scored columns
and faces.
"""

import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

# processing.scorer's image loader pulls in imagehash/cv2, which the minimal CI
# test job does not install; skip the whole module there (it runs locally and in
# any full-dependency environment).
pytest.importorskip("imagehash")
pytest.importorskip("cv2")

from db import init_database, get_connection
from db.scoring_overrides import get_photo_scoring_overrides, set_photo_scoring_override
from processing.scorer import Facet, _load_image_modules
from tests import test_single_pass_preserves as _sp

_load_image_modules()  # scorer.py lazily binds PIL Image, cv2, BytesIO, …
_IMG = Image.new('RGB', (64, 64), (120, 120, 120))
seeded = _sp.seeded  # the fixture, shared rather than copied


def _base_result(path, aggregate):
    """A minimal scored-photo dict with every named column the save SQL binds."""
    cols = {
        'path': path, 'filename': path.rsplit('/', 1)[-1], 'category': 'landscape',
        'image_width': 100, 'image_height': 100, 'date_taken': '2026:01:01 00:00:00',
        'camera_model': 'X', 'lens_model': 'Y', 'iso': 100, 'f_stop': 2.8,
        'shutter_speed': '1/250', 'focal_length': 50.0, 'focal_length_35mm': 75.0,
        'aesthetic': 5.0, 'face_count': 0, 'face_quality': None, 'eye_sharpness': None,
        'face_sharpness': None, 'face_ratio': None, 'tech_sharpness': 5.0,
        'color_score': 5.0, 'exposure_score': 5.0, 'comp_score': 5.0,
        'isolation_bonus': None, 'is_blink': 0, 'phash': 'abc', 'aggregate': aggregate,
        'thumbnail': b'x', 'clip_embedding': None, 'raw_sharpness_variance': 1.0,
        'histogram_data': None, 'histogram_spread': 1.0, 'mean_luminance': 0.5,
        'histogram_bimodality': 0.0, 'power_point_score': 5.0, 'raw_color_entropy': 1.0,
        'raw_eye_sharpness': None, 'config_version': 'v1', 'shadow_clipped': 0,
        'highlight_clipped': 0, 'is_silhouette': 0, 'is_group_portrait': 0,
        'leading_lines_score': 5.0, 'face_confidence': None, 'is_monochrome': 0,
        'mean_saturation': 0.4, 'dynamic_range_stops': 8.0, 'noise_sigma': 2.0,
        'contrast_score': 5.0, 'tags': '["landscape"]', 'quality_score': 5.0,
        'topiq_score': 5.0, 'composition_explanation': '', 'scoring_model': 'test',
        'composition_pattern': 'center', 'aesthetic_iaa': 5.0, 'face_quality_iqa': None,
        'liqe_score': 5.0, 'qrealign_score': None, 'aesthetic_v25': None, 'deqa_score': None,
        'subject_sharpness': None, 'subject_prominence': None, 'subject_placement': None,
        'bg_separation': None, 'gps_latitude': None, 'gps_longitude': None,
        'face_details': [],
    }
    return cols


@pytest.fixture()
def scored_db(tmp_path):
    db = str(tmp_path / "rescan.db")
    init_database(db)
    facet = Facet.__new__(Facet)  # bypass heavy __init__; we only need db_path
    facet._pending_centroid_persons = set()
    facet.db_path = db
    facet.config = SimpleNamespace(version_hash='v1')
    # First scan: one photo.
    facet.save_photos_batch([_base_result('/p/a.jpg', 5.0)])
    # Simulate everything a user / later pass attaches to the photo.
    with get_connection(db, row_factory=False) as conn:
        conn.execute(
            "UPDATE photos SET star_rating=5, is_favorite=1, is_kept=1, caption=?, "
            "vlm_critique=?, narrative_moment=?, learned_score=? WHERE path='/p/a.jpg'",
            ("a lovely view", "great composition", "nature", 8.5),
        )
        conn.execute(
            "INSERT INTO photos (path, filename) VALUES ('/p/b.jpg', 'b.jpg')"
        )
        conn.execute(
            "INSERT INTO comparisons (photo_a_path, photo_b_path, winner, source) "
            "VALUES ('/p/a.jpg', '/p/b.jpg', 'a', 'vote')"
        )
        conn.execute(
            "INSERT INTO learned_scores (photo_path, learned_score) VALUES ('/p/a.jpg', 8.5)"
        )
        conn.execute(
            "INSERT INTO user_preferences (user_id, photo_path, star_rating, is_kept) "
            "VALUES ('alice', '/p/a.jpg', 4, 1)"
        )
        conn.commit()
    return db, facet


def test_rescan_preserves_user_and_derived_data(scored_db):
    db, facet = scored_db
    # Re-scan (--force): same path, new scores.
    facet.save_photos_batch([_base_result('/p/a.jpg', 9.9)])

    with get_connection(db, row_factory=True) as conn:
        row = conn.execute(
            "SELECT aggregate, star_rating, is_favorite, is_kept, caption, vlm_critique, "
            "narrative_moment, learned_score FROM photos WHERE path='/p/a.jpg'"
        ).fetchone()
        assert row['aggregate'] == 9.9                 # scored column refreshed
        assert row['star_rating'] == 5                 # rating preserved
        assert row['is_favorite'] == 1
        assert row['is_kept'] == 1
        assert conn.execute("SELECT is_kept FROM user_preferences WHERE user_id='alice'").fetchone()[0] == 1
        assert row['caption'] == "a lovely view"       # expensive AI preserved
        assert row['vlm_critique'] == "great composition"
        assert row['narrative_moment'] == "nature"
        assert row['learned_score'] == 8.5

        # Cascade tables survive (were destroyed by the old INSERT OR REPLACE).
        assert conn.execute("SELECT COUNT(*) FROM comparisons").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM learned_scores").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM user_preferences").fetchone()[0] == 1


def test_rescan_preserves_sticky_scoring_override(scored_db):
    """The whole reason photo_scoring_overrides is a side table and not columns
    on `photos`: a sticky category_override must survive the same INSERT OR
    REPLACE rescan that wipes an unlisted column. Prove it for the real write
    path (save_photos_batch), not just the recompute-average path.
    """
    db, facet = scored_db
    set_photo_scoring_override(db, '/p/a.jpg', category_override='sports', source='manual')

    # Re-scan (--force): same path, new scores, same INSERT OR REPLACE call
    # that (pre-fix) cascade-deleted comparisons/learned_scores/user_preferences.
    facet.save_photos_batch([_base_result('/p/a.jpg', 9.9)])

    overrides = get_photo_scoring_overrides(db)
    assert overrides['/p/a.jpg'] == {'scoring_context': None, 'category_override': 'sports'}


def test_rescan_refreshes_faces(scored_db):
    db, facet = scored_db
    face = {
        'index': 0, 'embedding': b'\x00' * 8, 'bbox': [1, 1, 2, 2],
        'confidence': 0.9, 'thumbnail': b'f',
        'landmark_2d_106': b'\x00' * 8, 'eyes_open_score': 8.0, 'smile_score': 6.0,
    }
    res = _base_result('/p/a.jpg', 7.0)
    res['face_count'] = 1
    res['face_details'] = [face]
    facet.save_photos_batch([res])
    with get_connection(db, row_factory=True) as conn:
        assert conn.execute("SELECT COUNT(*) FROM faces WHERE photo_path='/p/a.jpg'").fetchone()[0] == 1
    # Re-scan with zero faces must clear the stale face.
    facet.save_photos_batch([_base_result('/p/a.jpg', 7.5)])
    with get_connection(db, row_factory=True) as conn:
        assert conn.execute("SELECT COUNT(*) FROM faces WHERE photo_path='/p/a.jpg'").fetchone()[0] == 0


def test_rescan_preserves_manual_tags_and_cascade_removes_them(scored_db):
    """photo_manual_tags is a side table, so the rescan upsert must not touch it,
    and deleting the photo must drop its tags (ON DELETE CASCADE).

    Meaningful only on a foreign-keys-ON connection: with FKs ON a plain INSERT
    OR REPLACE would cascade-delete the child row, so the survival assertion
    discriminates; the PRAGMA is asserted so a connection that silently ignores
    FKs cannot make both halves pass or fail for the wrong reason.
    """
    db, facet = scored_db
    with get_connection(db, row_factory=False) as conn:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        conn.execute(
            "INSERT INTO photo_manual_tags (photo_path, tag, source) "
            "VALUES ('/p/a.jpg', 'trip-norway-2026', 'user')"
        )
        conn.commit()
    facet.save_photos_batch([_base_result('/p/a.jpg', 9.9)])
    with get_connection(db, row_factory=False) as conn:
        assert conn.execute(
            "SELECT tag, source FROM photo_manual_tags WHERE photo_path = '/p/a.jpg'"
        ).fetchall() == [('trip-norway-2026', 'user')]
        conn.execute("DELETE FROM photos WHERE path = '/p/a.jpg'")
        conn.commit()
        assert conn.execute("SELECT COUNT(*) FROM photo_manual_tags").fetchone()[0] == 0


def test_manual_tags_table_is_registered_everywhere(tmp_path):
    """init_database creates the table and its index, and db.info lists it."""
    from db.info import get_schema_info
    from db.schema import ALL_INDEX_GROUPS, PHOTO_MANUAL_TAGS_COLUMNS, _MIGRATED_TABLES

    db = str(tmp_path / "schema.db")
    init_database(db)
    with get_connection(db, row_factory=False) as conn:
        assert conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='photo_manual_tags'"
        ).fetchone()
        assert conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='index' AND name='idx_photo_manual_tags_tag'"
        ).fetchone()
        conn.execute("INSERT INTO photos (path, filename) VALUES ('/p/z.jpg', 'z.jpg')")
        with pytest.raises(Exception, match="CHECK"):
            conn.execute(
                "INSERT INTO photo_manual_tags (photo_path, tag, source) "
                "VALUES ('/p/z.jpg', 't', 'bogus')"
            )
    assert get_schema_info()['photo_manual_tags_columns'] == len(PHOTO_MANUAL_TAGS_COLUMNS)
    assert any(name == 'photo_manual_tags' for name, _ in _MIGRATED_TABLES)
    assert any(
        index[1] == 'photo_manual_tags' for group in ALL_INDEX_GROUPS for index in group
    )


@pytest.mark.parametrize('restricted', [False, True])
def test_real_save_keeps_manual_faces(scored_db, restricted):
    db, facet = scored_db
    with get_connection(db, row_factory=False) as conn:
        pid = conn.execute("INSERT INTO persons(name) VALUES ('Manual')").lastrowid
        fid = conn.execute("INSERT INTO faces(photo_path,face_index,embedding,person_id,is_manual,manual_key) "
                           "VALUES ('/p/a.jpg',-1,X'',?,1,'rescan-test')", (pid,)).lastrowid
        conn.commit()
    result = _base_result('/p/a.jpg', 9.1)
    if restricted:
        facet.save_photos_partial([(result, _IMG, ('aggregate',))], refresh_faces=True)
    else:
        facet.save_photos_batch([result])
    with get_connection(db, row_factory=False) as conn:
        assert conn.execute('SELECT person_id FROM faces WHERE id=?', (fid,)).fetchone() == (pid,)


@pytest.mark.parametrize('coordinates', [(12.5, -44.5), (None, None)])
@pytest.mark.parametrize('restricted', [False, True])
def test_real_save_preserves_manual_gps(scored_db, coordinates, restricted):
    db, facet = scored_db
    with get_connection(db, row_factory=False) as conn:
        conn.execute('UPDATE photos SET gps_latitude=?, gps_longitude=?, gps_manually_set=1 WHERE path=?',
                     (*coordinates, '/p/a.jpg'))
        conn.commit()
    result = _base_result('/p/a.jpg', 9.1)
    result.update(gps_latitude=1, gps_longitude=2)
    if restricted:
        facet.save_photos_partial([(result, _IMG, ('aggregate',))], refresh_faces=False)
    else:
        facet.save_photos_batch([result])
    with get_connection(db, row_factory=False) as conn:
        assert conn.execute('SELECT gps_latitude,gps_longitude,gps_manually_set,aggregate FROM photos WHERE path=?',
                            ('/p/a.jpg',)).fetchone() == (*coordinates, 1, 9.1)


def test_real_full_save_refreshes_unedited_exif_gps(scored_db):
    db, facet = scored_db
    result = _base_result('/p/a.jpg', 9.1)
    result.update(gps_latitude=1, gps_longitude=2)
    facet.save_photos_batch([result])
    with get_connection(db, row_factory=False) as conn:
        assert conn.execute('SELECT gps_latitude,gps_longitude,gps_manually_set FROM photos WHERE path=?',
                            ('/p/a.jpg',)).fetchone() == (1, 2, 0)


@pytest.mark.parametrize('mode', ['full', 'partial_faces', 'partial_no_faces'])
@pytest.mark.parametrize('change', ['unchanged', 'metadata', 'replacement', 'unavailable'])
def test_scan_validates_manual_review_without_write_lock(scored_db, tmp_path, monkeypatch, mode, change):
    import sqlite3
    from db import manual_faces
    db, facet = scored_db
    path = str(tmp_path / 'manual.png')
    _IMG.save(path)
    identity = manual_faces.source_identity(path)
    with get_connection(db, row_factory=False) as conn:
        conn.execute('INSERT INTO photos(path,filename) VALUES (?,?)', (path, 'manual.png'))
        fid = conn.execute("INSERT INTO faces(photo_path,face_index,embedding,is_manual,manual_source) "
                           "VALUES (?,-1,X'',1,?)", (path, identity)).lastrowid
        conn.commit()
    if change == 'metadata':
        from PIL.PngImagePlugin import PngInfo
        meta = PngInfo()
        meta.add_text('Description', 'metadata rewrite')
        _IMG.save(path, pnginfo=meta)
    elif change == 'replacement':
        written = Path(path).stat().st_mtime_ns
        Image.new('RGB', (64, 64), 'green').save(path)
        os.utime(path, ns=(written + 10**9, written + 10**9))
    elif change == 'unavailable':
        Path(path).unlink()
    original = manual_faces.is_current
    visited = []
    def unlocked(disk_path, source, *args):
        visited.append(disk_path)
        with sqlite3.connect(db, timeout=0) as conn:
            conn.execute('BEGIN IMMEDIATE')
            conn.rollback()
        return original(disk_path, source)
    monkeypatch.setattr(manual_faces, 'is_current', unlocked)
    results = [_base_result(path, 6), _base_result('/p/a.jpg', 7)]
    if mode == 'full':
        facet.save_photos_batch(results)
    else:
        facet.save_photos_partial([(r, _IMG, ('aggregate',)) for r in results],
                                  refresh_faces=mode == 'partial_faces')
    assert visited == [path]
    with get_connection(db, row_factory=False) as conn:
        assert conn.execute('SELECT manual_review_required FROM faces WHERE id=?', (fid,)).fetchone() == (
            int(change in ('replacement', 'unavailable')),)


@pytest.mark.parametrize('new, kept', [
    ({}, 7.5),                                                    # not planned, unchanged
    ({'phash': 'other'}, None),                                   # not planned, another picture
    ({'file_size': 2000}, None),                                  # not planned, another file
    ({'scoring_model': 'clip-mlp'}, 7.5),                         # single pass, another aesthetic model
    ({'scoring_model': 'qrealign'}, None),                        # single pass, commercial: Q-ReAlign ran
    ({'qrealign_planned': True}, None),                           # planned and failed
    ({'qrealign_planned': True, 'qrealign_score': 3.0}, 3.0),     # planned and scored
])
def test_full_rescan_keeps_the_qrealign_score_only_for_an_unscored_unchanged_file(scored_db, new, kept):
    db, facet = scored_db
    path = '/p/a.jpg'
    facet.save_photos_batch([{**_base_result(path, 5.0), 'file_size': 1000, 'qrealign_score': 7.5}])
    facet.save_photos_batch([{**_base_result(path, 9.9), 'file_size': 1000, **new}])
    with get_connection(db, row_factory=False) as conn:
        assert conn.execute("SELECT qrealign_score FROM photos WHERE path=?", (path,)).fetchone()[0] == kept


@pytest.mark.parametrize('groups, kept', [([['saliency']], 7.5), ([['saliency'], ['qrealign']], None)])
def test_multi_pass_save_says_whether_qrealign_was_planned(seeded, groups, kept):
    path, facet, db = seeded
    with get_connection(db, row_factory=False) as conn:
        conn.execute("UPDATE photos SET qrealign_score=7.5 WHERE path=?", (path,))
        conn.commit()
    _sp._processor(facet, groups, restricted=False)._save_results({path: {'aesthetic': 5.0}}, _sp._images(path))
    with get_connection(db, row_factory=False) as conn:
        assert conn.execute("SELECT qrealign_score FROM photos WHERE path=?", (path,)).fetchone()[0] == kept
