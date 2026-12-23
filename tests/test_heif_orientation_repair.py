"""The pillow-heif 1.6 double-transpose repair (fix_double_transposed_heif_thumbnails).

A sideways stored HEIF row must come back upright from the stored thumbnail
alone -- no original re-decode -- with its dimensions swapped back and its
subject columns cleared for --recompute-saliency, and a second run must find
nothing through the watermark.
"""

import io
import sqlite3

import pytest
from PIL import Image

pytest.importorskip("pillow_heif")

from db import init_database  # noqa: E402
from db.thumbnails import thumbnail_sql  # noqa: E402
from processing.scorer import (  # noqa: E402
    HEIF_DOUBLE_TRANSPOSE_WATERMARK_KEY,
    fix_double_transposed_heif_thumbnails,
)
from tests.conftest import insert_photo  # noqa: E402

ROTATED_HIF = str(__import__('pathlib').Path(__file__).parent / 'fixtures' / 'canon_eos_r8_hdr_pq_rotated.hif')
UPRIGHT_HIF = str(__import__('pathlib').Path(__file__).parent / 'fixtures' / 'canon_eos_r8_hdr_pq.hif')


COMPOSITION = ('comp_score', 'power_point_score', 'leading_lines_score', 'composition_pattern')


def _sideways_blob():
    """What the broken decode stored: an upright portrait turned by the extra
    ROTATE_90 (counterclockwise), i.e. lying on its side. White on top, black
    below -- after the repair, top must be white again."""
    upright = Image.new('RGB', (60, 80))
    for y in range(80):
        for x in range(60):
            upright.putpixel((x, y), (255, 255, 255) if y < 40 else (0, 0, 0))
    sideways = upright.transpose(Image.Transpose.ROTATE_90)
    buf = io.BytesIO()
    sideways.save(buf, format='JPEG', quality=80)
    return buf.getvalue()


def _seed(db_path):
    init_database(db_path)
    conn = sqlite3.connect(db_path)
    insert_photo(conn, {
        'path': ROTATED_HIF, 'filename': 'rotated.hif', 'scanned_at': '2026-01-01 10:00:00',
        'image_width': 800, 'image_height': 600, 'thumbnail': _sideways_blob(),
        'subject_sharpness': 5.0, 'subject_prominence': 5.0, 'subject_placement': 5.0, 'bg_separation': 5.0,
        'subject_bbox': '[0.1, 0.1, 0.9, 0.9]', **dict.fromkeys(COMPOSITION, 5.0)})
    # An upright-in-file landscape frame: sideways in the size predicate but
    # nothing wrong with it -- it must be examined and left untouched.
    insert_photo(conn, {
        'path': UPRIGHT_HIF, 'filename': 'upright.hif', 'scanned_at': '2026-02-01 10:00:00',
        'image_width': 600, 'image_height': 400, 'thumbnail': _sideways_blob(), 'subject_prominence': 4.0,
        **dict.fromkeys(COMPOSITION, 4.0)})
    # Already upright in the DB (repaired, or scanned correctly): excluded.
    insert_photo(conn, {
        'path': '/x/portrait.hif', 'filename': 'portrait.hif', 'scanned_at': '2026-03-01 10:00:00',
        'image_width': 600, 'image_height': 800, 'thumbnail': b'\x00'})
    conn.commit()
    conn.close()


def _row(db_path, path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            f"SELECT {thumbnail_sql()} AS thumbnail, image_width, image_height, subject_sharpness, subject_prominence, "
            f"subject_placement, bg_separation, subject_bbox, {', '.join(COMPOSITION)} FROM photos WHERE path = ?",
            (path,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def test_repairs_the_sideways_row_from_its_thumbnail_alone(tmp_path):
    db = str(tmp_path / 't.db')
    _seed(db)
    before = _row(db, ROTATED_HIF)
    assert before['image_width'] == 800 and before['image_height'] == 600

    assert fix_double_transposed_heif_thumbnails(db) == 1

    after = _row(db, ROTATED_HIF)
    img = Image.open(io.BytesIO(after['thumbnail']))
    assert img.size == (60, 80)  # portrait again, at the synthetic thumbnail's scale
    # The white half is on TOP once more: the repair is the exact inverse turn,
    # not just any quarter rotation.
    rgb = img.convert('RGB')
    top = rgb.getpixel((30, 10))
    bottom = rgb.getpixel((30, 70))
    assert top[0] > 200 and bottom[0] < 50
    assert (after['image_width'], after['image_height']) == (600, 800)
    # Subject metrics scored from the sideways frame are handed to --recompute-saliency.
    assert [after[k] for k in ('subject_sharpness', 'subject_prominence', 'subject_placement',
                               'bg_separation', 'subject_bbox')] == [None] * 5
    # So are the composition values, to --backfill-composition.
    assert [after[k] for k in COMPOSITION] == [None] * 4


def test_the_backfill_rescores_the_repaired_row_and_the_log_names_the_way_back(tmp_path, caplog):
    pytest.importorskip("torch")
    from config.scoring_config import ScoringConfig
    from config_resolve import defaults_path
    from processing.scorer import Facet

    db = str(tmp_path / 't.db')
    _seed(db)
    with caplog.at_level('INFO', logger='facet.scorer'):
        fix_double_transposed_heif_thumbnails(db)
        hints = [r.getMessage() for r in caplog.records if '--recompute-composition-gpu' in r.getMessage()]
        assert len(hints) == 1 and '--recompute-average' in hints[0]
        fix_double_transposed_heif_thumbnails(db)   # nothing repaired: no second hint
    assert len([r for r in caplog.records if '--recompute-composition-gpu' in r.getMessage()]) == 1

    facet = Facet.__new__(Facet)   # bypass the model-loading __init__
    facet.db_path, facet.config = db, ScoringConfig(defaults_path(), validate=False)
    facet.recompute_composition_scores(missing_only=True)
    after = _row(db, ROTATED_HIF)
    # Two flat halves: no subject box and no line, as a rule-based scan scores them. SAMP-Net's
    # pattern was read from the sideways frame and stays empty.
    assert [after[k] for k in COMPOSITION] == [7.0, None, 0.0, None]
    assert [_row(db, UPRIGHT_HIF)[k] for k in COMPOSITION] == [4.0, 4.0, 4.0, '4.0']


def test_leaves_an_upright_in_file_landscape_untouched(tmp_path):
    db = str(tmp_path / 't.db')
    _seed(db)
    before = _row(db, UPRIGHT_HIF)
    fix_double_transposed_heif_thumbnails(db)
    after = _row(db, UPRIGHT_HIF)
    assert after['thumbnail'] == before['thumbnail']
    assert (after['image_width'], after['image_height']) == (600, 400)
    assert after['subject_prominence'] is not None  # untouched row keeps its scores
    assert None not in [after[k] for k in COMPOSITION]


def test_watermark_makes_the_second_run_a_noop(tmp_path):
    db = str(tmp_path / 't.db')
    _seed(db)
    assert fix_double_transposed_heif_thumbnails(db) == 1

    conn = sqlite3.connect(db)
    watermark = conn.execute(
        "SELECT value FROM stats_cache WHERE key = ?", (HEIF_DOUBLE_TRANSPOSE_WATERMARK_KEY,)
    ).fetchone()[0]
    conn.close()
    assert watermark == '2026-02-01 10:00:00'  # the newest examined row, repaired or not

    # A second run re-examines nothing already passed and finds nothing new.
    assert fix_double_transposed_heif_thumbnails(db) == 0


def test_rows_scanned_after_the_watermark_are_still_examined(tmp_path):
    db = str(tmp_path / 't.db')
    _seed(db)
    assert fix_double_transposed_heif_thumbnails(db) == 1

    # A NEW sideways row, scanned after the watermark: a copy of the rotated
    # fixture under its own path.
    later = tmp_path / 'rotated2.hif'
    later.write_bytes(__import__('pathlib').Path(ROTATED_HIF).read_bytes())
    conn = sqlite3.connect(db)
    insert_photo(conn, {'path': str(later), 'filename': 'rotated2.hif', 'scanned_at': '2026-04-01 10:00:00',
                        'image_width': 800, 'image_height': 600, 'thumbnail': _sideways_blob()})
    conn.commit()
    conn.close()

    assert fix_double_transposed_heif_thumbnails(db) == 1
    after = _row(db, str(later))
    assert (after['image_width'], after['image_height']) == (600, 800)


def test_faces_turn_with_the_thumbnail_and_stale_declines_go(tmp_path):
    """An upright face box (100, 200)-(200, 300) in the 600x800 frame was stored
    at (200, 400)-(300, 500) in the 800x600 sideways one; the repair must hand
    it back in upright coordinates, with its landmarks, and drop iqa_declined."""
    import numpy as np

    db = str(tmp_path / 't.db')
    _seed(db)
    conn = sqlite3.connect(db)
    conn.execute(
        "INSERT INTO faces (photo_path, face_index, embedding, bbox_x1, bbox_y1, bbox_x2, bbox_y2, "
        "landmark_2d_106) VALUES (?, 0, x'00', 200, 400, 300, 500, ?)",
        (ROTATED_HIF, np.array([[250.0, 450.0]] * 106, dtype=np.float32).tobytes()))
    conn.execute("INSERT INTO iqa_declined (photo_path, model, scan_fingerprint) VALUES (?, 'topiq_nr_face', 'x')",
                 (ROTATED_HIF,))
    conn.commit()
    conn.close()

    assert fix_double_transposed_heif_thumbnails(db) == 1

    conn = sqlite3.connect(db)
    box = conn.execute("SELECT bbox_x1, bbox_y1, bbox_x2, bbox_y2 FROM faces WHERE photo_path = ?",
                       (ROTATED_HIF,)).fetchone()
    landmarks = conn.execute("SELECT landmark_2d_106 FROM faces WHERE photo_path = ?",
                             (ROTATED_HIF,)).fetchone()[0]
    declined = conn.execute("SELECT COUNT(*) FROM iqa_declined WHERE photo_path = ?",
                            (ROTATED_HIF,)).fetchone()[0]
    conn.close()
    assert box == (100, 200, 200, 300)
    assert np.frombuffer(landmarks, dtype=np.float32).reshape(-1, 2)[0].tolist() == [150.0, 250.0]
    assert declined == 0


def test_an_unreadable_file_holds_the_watermark_for_the_next_run(tmp_path):
    """A row whose file cannot be read (an offline volume) must be examined
    again later, not passed by the watermark for good."""
    db = str(tmp_path / 't.db')
    _seed(db)
    offline = tmp_path / 'offline.hif'
    conn = sqlite3.connect(db)
    insert_photo(conn, {'path': str(offline), 'filename': 'offline.hif', 'scanned_at': '2026-01-15 10:00:00',
                        'image_width': 800, 'image_height': 600, 'thumbnail': _sideways_blob()})
    conn.commit()
    conn.close()

    assert fix_double_transposed_heif_thumbnails(db) == 1  # the readable rotated row only

    offline.write_bytes(__import__('pathlib').Path(ROTATED_HIF).read_bytes())
    assert fix_double_transposed_heif_thumbnails(db) == 1
    after = _row(db, str(offline))
    assert (after['image_width'], after['image_height']) == (600, 800)
