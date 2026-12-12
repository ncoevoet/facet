"""Face jobs stop on a failed database batch and bound the work ahead of it."""

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest
from PIL import Image

from db import get_connection, init_database
from db.embedding_space import SFACE_MODEL
from faces.clusterer import refill_face_thumbnails
from faces.processor import FaceProcessor
from licensing import LicenceError


def _refill_job(tmp_path, count, batch_size):
    db = str(tmp_path / "library.db")
    photo = str(tmp_path / "photo.jpg")
    Image.new("RGB", (80, 80), "navy").save(photo)
    init_database(db)
    items = []
    with get_connection(db) as conn:
        conn.execute("INSERT INTO photos (path, filename) VALUES (?, 'photo.jpg')", (photo,))
        for index in range(count):
            face = conn.execute(
                "INSERT INTO faces (photo_path, face_index, embedding, embedding_model, "
                "bbox_x1, bbox_y1, bbox_x2, bbox_y2) VALUES (?, ?, ?, ?, 8, 8, 60, 60)",
                (photo, index, b"face", SFACE_MODEL))
            items.append((face.lastrowid, photo, 8, 8, 60, 60))
        conn.commit()
    job = FaceProcessor(db, {"auto_tuning": {"enabled": False}},
                        num_workers=2, batch_size=batch_size, mode="refill")
    return job, items


def test_failed_batch_rolls_back_reports_failure_and_can_be_retried(tmp_path):
    job, items = _refill_job(tmp_path, 6, batch_size=2)
    with get_connection(job.db_path) as conn:
        conn.execute("""
            CREATE TRIGGER fail_during_second_batch BEFORE UPDATE OF face_thumbnail ON faces
            WHEN (SELECT COUNT(*) FROM faces WHERE face_thumbnail IS NOT NULL) = 3
            BEGIN SELECT RAISE(ABORT, 'fixture write failed'); END
        """)
        conn.commit()

    with pytest.raises(sqlite3.IntegrityError, match="fixture write failed"):
        job.run(items)
    assert job.metrics["processed"] == 2
    assert job.metrics["errors"] == 2
    with get_connection(job.db_path) as conn:
        saved = dict(conn.execute("SELECT id, face_thumbnail FROM faces WHERE face_thumbnail IS NOT NULL"))
        assert len(saved) == 2
        assert job.metrics["total_bytes"] == sum(map(len, saved.values()))
        conn.execute("DROP TRIGGER fail_during_second_batch")
        conn.execute("""
            CREATE TRIGGER keep_committed BEFORE UPDATE OF face_thumbnail ON faces
            WHEN OLD.face_thumbnail IS NOT NULL
            BEGIN SELECT RAISE(ABORT, 'incremental retry rewrote a saved thumbnail'); END
        """)
        conn.commit()

    config = Mock()
    config.get_face_processing_settings.return_value = job.config
    refill_face_thumbnails(job.db_path, config)
    with get_connection(job.db_path) as conn:
        completed = dict(conn.execute("SELECT id, face_thumbnail FROM faces WHERE face_thumbnail IS NOT NULL"))
    assert len(completed) == len(items)
    assert all(completed[key] == thumbnail for key, thumbnail in saved.items())


def test_slow_database_bounds_work_ahead_and_finishes_every_item(tmp_path, monkeypatch):
    job, items = _refill_job(tmp_path, 48, batch_size=2)
    writing = threading.Event()
    release = threading.Event()
    write_batch = job._write_batch
    committed = 0
    peak = 0

    class MeasuredItems(list):
        def __iter__(self):
            nonlocal peak
            for issued, item in enumerate(super().__iter__(), 1):
                peak = max(peak, issued - committed)
                yield item

    def slow_write(results):
        nonlocal committed
        writing.set()
        assert release.wait(5), "writer was not released"
        counts = write_batch(results)
        committed += len(results)
        return counts

    monkeypatch.setattr(job, "_write_batch", slow_write)
    with ThreadPoolExecutor(max_workers=1) as caller:
        run = caller.submit(job.run, MeasuredItems(items))
        try:
            assert writing.wait(5), "writer never received a batch"
        finally:
            release.set()
        run.result(timeout=10)
    assert peak <= 2 * job.num_workers + job.batch_size
    assert committed == job.metrics["processed"] == len(items)
    with get_connection(job.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM faces WHERE face_thumbnail IS NOT NULL").fetchone()[0] == len(items)


def test_refill_counts_only_faces_still_in_the_library(tmp_path):
    job, items = _refill_job(tmp_path, 2, batch_size=2)
    with get_connection(job.db_path) as conn:
        conn.execute("DELETE FROM faces WHERE id = ?", (items[0][0],))
        conn.commit()
    job.run(items)
    assert (job.metrics["processed"], job.metrics["skipped"]) == (1, 1)
    with get_connection(job.db_path) as conn:
        stored_bytes = conn.execute("SELECT length(face_thumbnail) FROM faces").fetchone()[0]
    assert job.metrics["total_bytes"] == stored_bytes > 0


def test_extract_saves_detections_and_counts_unreadable_photos(tmp_path):
    refill, items = _refill_job(tmp_path, 1, batch_size=2)
    analyzer = Mock()
    analyzer.analyze_faces.return_value = {"face_details": [
        {"index": 7, "embedding": b"new embedding", "bbox": [8, 8, 60, 60]}]}
    job = FaceProcessor(refill.db_path, refill.config, num_workers=2, batch_size=2,
                        mode="extract", face_analyzer=analyzer)
    job.run([items[0][1], str(tmp_path / "missing.jpg")])
    assert (job.metrics["processed"], job.metrics["errors"]) == (1, 1)
    with get_connection(job.db_path) as conn:
        assert conn.execute("SELECT embedding FROM faces WHERE face_index=7").fetchone()[0] == b"new embedding"


def test_extract_counts_a_photo_with_no_saved_face_as_skipped(tmp_path):
    refill, items = _refill_job(tmp_path, 1, batch_size=2)
    analyzer = Mock()
    analyzer.analyze_faces.return_value = {"face_details": [{"index": 7, "bbox": [8, 8, 60, 60]}]}
    job = FaceProcessor(refill.db_path, refill.config, num_workers=2, batch_size=2,
                        mode="extract", face_analyzer=analyzer)
    job.run([items[0][1]])
    assert (job.metrics["processed"], job.metrics["skipped"], job.metrics["errors"]) == (0, 1, 0)
    with get_connection(job.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM faces WHERE face_index=7").fetchone()[0] == 0


@pytest.mark.parametrize("error", [KeyboardInterrupt, LicenceError])
@pytest.mark.timeout(30)
def test_fatal_worker_error_stops_the_job(tmp_path, monkeypatch, error):
    job, items = _refill_job(tmp_path, 12, batch_size=2)

    def abort(path):
        raise error("fixture stop")

    monkeypatch.setattr("faces.processor.load_image_for_face_crop", abort)
    with pytest.raises(error, match="fixture stop"):
        job.run(items)
    assert job.metrics["processed"] == 0
    with get_connection(job.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM faces WHERE face_thumbnail IS NOT NULL").fetchone()[0] == 0
