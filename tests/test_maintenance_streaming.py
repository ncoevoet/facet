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
from db.thumbnails import thumbnail_sql
from tests.conftest import insert_photo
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


def test_samp_skips_bad_first_thumbnail_and_keeps_inference_batches_across_pages(library, monkeypatch):
    pytest.importorskip('cv2')
    db, reads = library
    with get_connection(db) as conn:
        for i, blob in [(-3, b''), (-1, _jpeg(40)), (0, _jpeg(50)), (1, None),
                        (3, b'bad jpeg'), (10, _jpeg(60)), (12, _jpeg(70))]:
            insert_photo(conn, {'rowid': i, 'path': str(i), 'filename': 'a.jpg', 'thumbnail': blob, 'comp_score': 0})
        conn.commit()

    batches = []

    def score_batch(images):
        batches.append(([im.width for im in images], len(reads)))
        return [{'comp_score': im.width / 10, 'pattern': 'left_right'} for im in images]

    monkeypatch.setitem(sys.modules, 'models.samp_net', SimpleNamespace(
        SAMPNetScorer=lambda: SimpleNamespace(score_batch=score_batch)))
    scorer.Facet.rescan_samp_composition(SimpleNamespace(db_path=db), batch_size=2)

    assert batches == [([40, 50], 4), ([60, 70], 6)]
    with get_connection(db) as conn:
        assert dict(conn.execute('SELECT rowid, comp_score FROM photos')) == {
            -3: 0, -1: 4, 0: 5, 1: 0, 3: 0, 10: 6, 12: 7}


@pytest.mark.parametrize('missing_only,second_run', [(False, 5), (True, 3)])
def test_cpu_composition_commits_each_block_and_lets_the_viewer_save(library, monkeypatch, missing_only, second_run):
    pytest.importorskip('cv2')
    db, reads = library
    monkeypatch.setattr(scorer, '_COMPOSITION_COMMIT_BATCH', 2)
    with get_connection(db) as conn:
        for i in range(5):
            insert_photo(conn, {'path': str(i), 'filename': 'a.jpg', 'thumbnail': _jpeg(40 + i)})
        conn.commit()

    seen = []
    interrupt_at = [4]

    def placement(*args):
        with get_connection(db) as viewer:  # a save in the viewer must not wait for the run
            viewer.execute('PRAGMA busy_timeout = 0')
            viewer.execute("UPDATE photos SET star_rating = 1 WHERE path = '4'")
            viewer.commit()
        seen.append(len(reads))
        if len(seen) in interrupt_at:
            raise RuntimeError('interrupted')
        return {'score': 8.0}

    def recompute():
        scorer.Facet.recompute_composition_scores(
            SimpleNamespace(db_path=db, config=None), missing_only=missing_only)

    def done():
        with get_connection(db) as conn:
            return [r[0] for r in conn.execute('SELECT path FROM photos WHERE comp_score = 8 ORDER BY path')]

    scorer._load_image_modules()
    monkeypatch.setattr(scorer, 'CompositionAnalyzer', SimpleNamespace(
        get_placement_data=placement, detect_leading_lines=lambda image: {}))
    with pytest.raises(RuntimeError, match='interrupted'):
        recompute()
    assert seen == [2, 2, 4, 4]
    assert done() == ['0', '1']

    # A second run finishes: the backfill takes only what is left, last partial block included.
    seen.clear()
    interrupt_at.clear()
    recompute()
    assert len(seen) == second_run
    assert done() == ['0', '1', '2', '3', '4']


def test_rotation_interrupt_saves_progress_without_loading_the_rest(library, tmp_path, monkeypatch):
    db, reads = library
    photos = [tmp_path / f'{i}.jpg' for i in range(5)]
    for path in photos:
        path.touch()
    with get_connection(db) as conn:
        for i, p in enumerate(photos):
            insert_photo(conn, {'path': str(p), 'filename': p.name, 'thumbnail': _jpeg(40 + i)})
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
                 conn.execute(f'SELECT {thumbnail_sql()} FROM photos ORDER BY rowid')]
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
