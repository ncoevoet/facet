"""Face jobs stop on a failed database batch and bound the work ahead of it."""

import os
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import numpy as np
import pytest
from PIL import Image

from db import get_connection, init_database
from db.embedding_space import SFACE_MODEL
from faces.clusterer import refill_face_thumbnails
from faces.processor import FaceProcessor
from licensing import LicenceError
from utils import load_image_for_face_crop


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
            items.append((face.lastrowid, photo, 8, 8, 60, 60, None))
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


# Each fake RAW file has 3 bytes; the sizes are the ones stored by the scan. 8192 bytes may be missing.
SCANNED_SIZES = {"cut.ARW": 3 + 8193, "trimmed.arw": 3 + 8192, "same.arw": 3, "grown.arw": 2,
                 "missing.arw": 3, "smaller.jpg": 10**6}
REFUSED = {"black.jpg": "all-black", "cut.ARW": "smaller"}


@pytest.mark.parametrize("photos", [
    ("missing.jpg", "missing.jpg"),
    ("photo.jpg", "photo.jpg"),
    ("missing.jpg", "photo.jpg"),
    ("black.jpg", "photo.jpg"),  # a cut RW2 can decode to such a frame
    ("dark_face.jpg", "photo.jpg"),
    ("cut.ARW", "cut.ARW"),
    ("trimmed.arw", "cut.ARW"),
    ("same.arw", "grown.arw"),
    ("unsized.arw", "smaller.jpg"),
    ("missing.arw", "no_row.jpg"),
], ids="-".join)
def test_forced_refill_replaces_only_the_thumbnails_it_can_make_again(tmp_path, monkeypatch, caplog, photos):
    job, items = _refill_job(tmp_path, 3, batch_size=2)
    Image.new("RGB", (160, 80)).save(tmp_path / "black.jpg")
    lit = Image.new("RGB", (160, 80))
    lit.paste("white", (112, 0, 160, 80))  # beyond the crop around the face
    lit.save(tmp_path / "dark_face.jpg")
    for name in ("smaller.jpg", "no_row.jpg"):
        Image.new("RGB", (80, 80), "navy").save(tmp_path / name)
    for name in ("cut.ARW", "trimmed.arw", "same.arw", "grown.arw", "unsized.arw"):
        (tmp_path / name).write_bytes(b"raw")
    decoded = set()

    def decode(path):
        decoded.add(os.path.basename(path))
        if path.lower().endswith(".arw") and os.path.exists(path):  # stands in for the RAW decoder
            return np.full((80, 80, 3), 128, np.uint8)
        return load_image_for_face_crop(path)

    monkeypatch.setattr("faces.processor.load_image_for_face_crop", decode)
    with get_connection(job.db_path) as conn:
        conn.execute("PRAGMA foreign_keys = OFF")  # for the face without a photos row
        conn.execute("UPDATE faces SET face_thumbnail = CAST('old' AS BLOB)")
        for name, item in zip(photos, items):
            path = str(tmp_path / name)
            if name != "no_row.jpg":
                conn.execute("INSERT OR IGNORE INTO photos (path, filename, file_size) VALUES (?, ?, ?)",
                             (path, name, SCANNED_SIZES.get(name)))
            conn.execute("UPDATE faces SET photo_path = ? WHERE id = ?", (path, item[0]))
        conn.execute("UPDATE faces SET bbox_x1 = NULL WHERE id = ?", (items[2][0],))
        conn.commit()
    runs = []
    monkeypatch.setattr("faces.clusterer.FaceProcessor",
                        lambda *args, **kwargs: runs.append(FaceProcessor(*args, **kwargs)) or runs[-1])

    refill_face_thumbnails(job.db_path, Mock(get_face_processing_settings=lambda: job.config), force=True)

    with get_connection(job.db_path) as conn:
        stored = [row[0] for row in conn.execute("SELECT face_thumbnail FROM faces ORDER BY id")]
    unreadable = {index for index, name in enumerate(photos) if name.startswith("missing") or name in REFUSED}
    kept = unreadable | {2}  # the last face has no box to cut from
    assert {index for index, thumbnail in enumerate(stored) if thumbnail == b"old"} == kept
    assert all(stored[index].startswith(b"\xff\xd8") for index in {0, 1, 2} - kept)
    assert (runs[0].metrics["processed"], runs[0].metrics["errors"]) == (2 - len(unreadable), len(unreadable))
    assert decoded == set(photos) - {"cut.ARW"}
    # Each refused photo is named once, with the reason; the image loader names the missing ones.
    lines = [record.getMessage() for record in caplog.records if record.name == "facet.face_processor"
             and record.levelname == "ERROR"]
    refused = REFUSED.keys() & set(photos)
    assert len(lines) == len(refused)
    assert all(str(tmp_path / name) in lines[0] and REFUSED[name] in lines[0] for name in refused)
    assert all(str(tmp_path / photos[index]) in caplog.text for index in unreadable)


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
