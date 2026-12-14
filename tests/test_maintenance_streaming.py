"""Maintenance scans should start work before all the BLOBs have been loaded."""
from contextlib import contextmanager
from io import BytesIO
import sqlite3
import sys
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from db import get_connection
from db.schema import init_database
from processing import scorer


@pytest.fixture
def library(tmp_path, monkeypatch):
    db = str(tmp_path / 'maintenance.db')
    init_database(db)
    # Observe actual BLOBs materialised by sqlite, regardless of the query plan.
    reads = []

    def count_row(cursor, values):
        row = sqlite3.Row(cursor, values)
        if 'thumbnail' in row.keys() or 'landmark_2d_106' in row.keys():
            reads.append(1)
        return row

    @contextmanager
    def tracked_connection(path):
        with get_connection(path) as conn:
            conn.row_factory = count_row
            yield conn

    monkeypatch.setattr(scorer, 'get_connection', tracked_connection)
    monkeypatch.setattr(scorer, '_MAINTENANCE_PAGE_SIZE', 2)
    return db, reads


def _jpeg(width: int) -> bytes:
    buf = BytesIO()
    Image.new('RGB', (width, 30)).save(buf, 'JPEG')
    return buf.getvalue()


def test_samp_skips_bad_first_thumbnail_and_keeps_inference_batches_across_pages(library, monkeypatch, caplog):
    pytest.importorskip('cv2')
    db, reads = library
    with get_connection(db) as conn:
        conn.executemany(
            'INSERT INTO photos(rowid, path, filename, thumbnail, comp_score) VALUES (?, ?, ?, ?, 0)',
            [(i, str(i), 'a.jpg', blob) for i, blob in [
                (-3, b''), (-1, _jpeg(40)), (0, _jpeg(50)), (1, None),
                (3, b'bad jpeg'), (10, _jpeg(60)), (12, _jpeg(70))]])
        conn.commit()

    batches = []

    def score_batch(images):
        batches.append(([im.width for im in images], len(reads)))
        return [{'comp_score': im.width / 10, 'pattern': 'horizontal'} for im in images]

    monkeypatch.setitem(sys.modules, 'models.samp_net', SimpleNamespace(
        SAMPNetScorer=lambda: SimpleNamespace(score_batch=score_batch)))
    with caplog.at_level('WARNING', logger=scorer.logger.name):
        scorer.Facet.rescan_samp_composition(SimpleNamespace(db_path=db), batch_size=2)

    # The size warning samples the first decodable thumbnail (40x30), once.
    warnings = [r.getMessage() for r in caplog.records if 'SAMP-Net requires' in r.getMessage()]
    assert warnings == ['WARNING: Thumbnails are 40x30, but SAMP-Net requires 384x384 minimum.']
    assert batches == [([40, 50], 4), ([60, 70], 6)]
    with get_connection(db) as conn:
        assert dict(conn.execute('SELECT rowid, comp_score FROM photos')) == {
            -3: 0, -1: 4, 0: 5, 1: 0, 3: 0, 10: 6, 12: 7}


def test_cpu_composition_keeps_its_single_transaction_across_pages(library, monkeypatch):
    pytest.importorskip('cv2')
    db, reads = library
    with get_connection(db) as conn:
        conn.executemany(
            'INSERT INTO photos(path, filename, thumbnail, comp_score) VALUES (?, ?, ?, 0)',
            [(str(i), 'a.jpg', _jpeg(40 + i)) for i in range(5)])
        conn.commit()

    seen = []

    def placement(*args):
        seen.append(len(reads))
        if len(seen) == 3:
            raise RuntimeError('second page')
        return {'score': 8.0}

    scorer._load_image_modules()
    monkeypatch.setattr(scorer, 'CompositionAnalyzer', SimpleNamespace(
        get_placement_data=placement, detect_leading_lines=lambda image: {}))
    with pytest.raises(RuntimeError, match='second page'):
        scorer.Facet.recompute_composition_scores(SimpleNamespace(db_path=db, config=None))
    assert seen == [2, 2, 4]
    with get_connection(db) as conn:
        assert conn.execute('SELECT COUNT(*) FROM photos WHERE comp_score = 0').fetchone()[0] == 5

    # Retry past the failed page and include the last, partial page.
    reads.clear()
    scorer.Facet.recompute_composition_scores(SimpleNamespace(db_path=db, config=None))
    assert seen[3:] == [2, 2, 4, 4, 5]
    with get_connection(db) as conn:
        assert conn.execute('SELECT COUNT(*) FROM photos WHERE comp_score = 8').fetchone()[0] == 5


def test_rotation_interrupt_saves_progress_without_loading_the_rest(library, tmp_path, monkeypatch):
    db, reads = library
    photos = [tmp_path / f'{i}.jpg' for i in range(5)]
    for path in photos:
        path.touch()
    with get_connection(db) as conn:
        conn.executemany('INSERT INTO photos (path, filename, thumbnail) VALUES (?, ?, ?)',
                         [(str(p), p.name, _jpeg(40 + i)) for i, p in enumerate(photos)])
        conn.commit()

    def orientation(path):
        if path == str(photos[2]):
            raise KeyboardInterrupt()
        return 6

    monkeypatch.setattr(scorer, '_get_exif_orientation', orientation)
    scorer.fix_thumbnail_rotation(db)
    assert len(reads) == 4
    with get_connection(db) as conn:
        sizes = [Image.open(BytesIO(blob)).size for blob, in
                 conn.execute('SELECT thumbnail FROM photos ORDER BY rowid')]
    assert sizes == [(30, 40), (30, 41), (42, 30), (43, 30), (44, 30)]


def test_landmarks_filter_and_count_bad_rows_across_pages(library):
    db, reads = library

    def good(n: int) -> bytes:
        return np.full((106, 2), n, dtype=np.float32).tobytes()

    with get_connection(db) as conn:
        conn.execute("INSERT INTO photos(path, filename) VALUES ('a', 'a')")
        conn.executemany(
            "INSERT INTO faces(photo_path, face_index, embedding, landmark_2d_106) VALUES ('a', ?, ?, ?)",
            [(i, np.full(512, i + 1, dtype=np.float32).tobytes(), landmark)
             for i, landmark in enumerate((good(0), good(1), None, b'bad', good(4)))])
        conn.commit()

    def compute(row, landmarks):
        assert landmarks[0, 0] == row['face_index']
        return row['face_index'], landmarks.shape, len(reads)

    results, total, missing, bad = scorer.Facet._foreach_face_landmark(
        db, 'face_index, landmark_2d_106', 'test', compute, where_extra=' AND face_index > 0')
    assert (total, missing, bad) == (3, 1, 1)
    assert results == [(1, (106, 2), 2), (4, (106, 2), 3)]
