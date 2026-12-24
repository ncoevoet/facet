"""A scan's save waits for a viewer that is writing, instead of failing at once.

SQLite waits (``busy_timeout``) only for a connection that asks for the write lock before it
has read anything in its transaction. One that reads first gets "database is locked" immediately.
"""

import sqlite3
import threading
from contextlib import closing

import pytest

pytest.importorskip("imagehash")
pytest.importorskip("cv2")

from db import get_connection  # noqa: E402
from processing import edited_photos, scorer  # noqa: E402
from tests import test_photo_tags_sync as _tags  # noqa: E402

lib = _tags.lib  # the fixture, shared rather than copied
_HOLD_SECONDS = 0.5


def _while_the_viewer_writes(db, save):
    """Run ``save`` while another connection holds the write lock for a moment."""
    with closing(sqlite3.connect(db, check_same_thread=False, isolation_level=None)) as viewer:
        viewer.execute('BEGIN IMMEDIATE')
        viewer.execute("INSERT INTO stats_cache (key, value, updated_at) VALUES ('viewer', '1', 1)")
        release = threading.Timer(_HOLD_SECONDS, viewer.execute, ('COMMIT',))
        release.start()
        try:
            save()
        finally:
            release.join()


def _column(db, column):
    with get_connection(db, row_factory=False) as conn:
        assert conn.execute("SELECT COUNT(*) FROM stats_cache WHERE key = 'viewer'").fetchone() == (1,)
        return [value for value, in conn.execute(f"SELECT {column} FROM photos ORDER BY path")]


def test_full_save_waits(lib):
    _while_the_viewer_writes(lib.db, lambda: lib.facet.save_photos_batch(
        [_tags._result(lib.a, 'a'), _tags._result(lib.b, 'b')]))
    assert _column(lib.db, 'tags') == ['a', 'b']


def test_single_pass_save_waits(lib):
    lib.facet.save_photos_batch([_tags._result(lib.a, 'a')])
    _while_the_viewer_writes(lib.db, lambda: lib.facet.save_photos_partial(
        [({**_tags._result(lib.a, 'a'), 'liqe_score': 2.5}, _tags._IMG, ('liqe_score',))], refresh_faces=False))
    assert _column(lib.db, 'liqe_score') == [2.5]


def test_check_of_edited_files_waits(lib, monkeypatch):
    lib.facet.save_photos_batch([{**_tags._result(lib.a, 'a'), 'file_size': 7}])
    with get_connection(lib.db) as conn:
        conn.execute("UPDATE photos SET ocr_text = 'old'")
        conn.commit()
    monkeypatch.setattr(edited_photos, '_check', lambda row: (row['path'], edited_photos._Found.EDITED, 8))
    _while_the_viewer_writes(lib.db, lambda: edited_photos.edited_photos(lib.db, {lib.a: 8}))
    assert _column(lib.db, 'ocr_text') == [None]


@pytest.mark.parametrize('partial', [False, True])
def test_pictures_are_compared_without_the_write_lock(lib, monkeypatch, partial):
    """Comparing decodes pictures, and the viewer must be able to save meanwhile."""
    in_transaction = []
    monkeypatch.setattr(scorer, 'shows_another_picture',
                        lambda conn, *_: in_transaction.append(conn.in_transaction))
    photos = [_tags._result(lib.a, 'a'), _tags._result(lib.b, 'b')]
    if partial:
        lib.facet.save_photos_partial([(photo, _tags._IMG, ('face_count',)) for photo in photos], refresh_faces=True)
    else:
        lib.facet.save_photos_batch(photos)
    assert in_transaction == [False, False]
