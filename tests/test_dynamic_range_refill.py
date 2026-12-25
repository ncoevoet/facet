"""``upgrade_library`` puts the dynamic range of an older library on the scale of a scan (``db.thumbnails``)."""

import io
import json
import sqlite3
import sys

import numpy as np
import pytest

from analyzers import technical
from analyzers.technical import TechnicalAnalyzer
from db import thumbnails
from db.maintenance import export_viewer_db
from db.schema import SCHEMA_VERSION, init_database
from tests._released_library import PHOTOS, connect, make_released_library, photo_path

OLD_VALUE = 3.21
WITHOUT_HISTOGRAM = 4


def _measured(i):
    """The histogram and the dynamic range a scan stores for photo ``i``."""
    rng = np.random.default_rng(i)
    img = np.clip(rng.normal(40 + 4 * i, 10 + i, (300, 400, 3)), 0, 255).astype(np.uint8)
    return (TechnicalAnalyzer.get_histogram_data(img)['histogram_bytes'],
            float(TechnicalAnalyzer.get_dynamic_range(img)['dynamic_range_stops']))


MEASURED = {i: _measured(i) for i in range(1, PHOTOS + 1)}
RIGHT = [None if i == WITHOUT_HISTOGRAM else MEASURED[i][1] for i in range(1, PHOTOS + 1)]


def _store_old_values(db):
    with connect(db) as conn:
        conn.executemany(
            'UPDATE photos SET dynamic_range_stops = ?, histogram_data = ? WHERE path = ?',
            [(OLD_VALUE, None if i == WITHOUT_HISTOGRAM else MEASURED[i][0], photo_path(i))
             for i in range(1, PHOTOS + 1)])


def _values(db):
    with sqlite3.connect(db) as conn:
        return [row[0] for row in conn.execute('SELECT dynamic_range_stops FROM photos ORDER BY path')]


def _version(db):
    with sqlite3.connect(db) as conn:
        return conn.execute('PRAGMA user_version').fetchone()[0]


@pytest.fixture()
def library(tmp_path):
    """A library as 1.34 left it."""
    db = tmp_path / 'library.db'
    init_database(db)
    with connect(db) as conn:
        conn.executemany('INSERT INTO photos (path, filename) VALUES (?, ?)',
                         [(photo_path(i), f'{i:03d}.jpg') for i in range(1, PHOTOS + 1)])
        conn.execute("INSERT OR REPLACE INTO stats_cache (key, value, updated_at) VALUES ('metric_ranges', '{}', 0)")
        conn.execute('PRAGMA user_version = 1')
    _store_old_values(db)
    return db


def test_opening_a_library_of_1_34_leaves_the_work_to_the_upgrade(library):
    init_database(library)
    assert _values(library) == [OLD_VALUE] * PHOTOS
    with pytest.raises(thumbnails.ThumbnailMoveError, match='python database.py --db'):
        thumbnails.require_moved(library)


def test_every_photo_gets_the_number_of_a_scan(library):
    shares = []
    assert thumbnails.upgrade_library(library, on_progress=shares.append)
    assert _values(library) == RIGHT
    assert shares == sorted(shares) and shares[-1] == 1
    assert _version(library) == SCHEMA_VERSION
    with sqlite3.connect(library) as conn:
        # A viewer that read the old numbers before must not store them after.
        value, updated_at = conn.execute(
            "SELECT value, updated_at FROM stats_cache WHERE key = 'metric_ranges'").fetchone()
        assert value is None and updated_at > 0
    thumbnails.require_moved(library)


def test_a_stopped_refill_is_completed_by_the_next_one(library, monkeypatch):
    monkeypatch.setattr(thumbnails, 'REFILL_BATCH_PHOTOS', 10)
    answers = iter([False, True])
    assert not thumbnails.upgrade_library(library, should_stop=lambda: next(answers))
    assert _values(library) == RIGHT[:10] + [OLD_VALUE] * (PHOTOS - 10)
    assert thumbnails.upgrade_pending_at(library)

    with connect(library) as conn:  # what was right already is not written again
        conn.execute('CREATE TABLE written (path)')
        conn.execute('CREATE TRIGGER note_written AFTER UPDATE ON photos BEGIN '
                     'INSERT INTO written VALUES (NEW.path); END')
    assert thumbnails.upgrade_library(library)
    assert _values(library) == RIGHT
    with sqlite3.connect(library) as conn:
        assert conn.execute('SELECT COUNT(*) FROM written').fetchone() == (PHOTOS - 10,)


def test_the_copy_of_an_older_library_has_the_new_numbers(tmp_path, monkeypatch):
    db = tmp_path / 'released.db'
    make_released_library(db)
    _store_old_values(db)
    copied = []
    empty_old_table = thumbnails._empty_old_table
    monkeypatch.setattr(thumbnails, '_empty_old_table',
                        lambda *args: (copied.append(_values(db)), empty_old_table(*args)))
    assert thumbnails.upgrade_library(db)
    assert copied == [RIGHT] and _values(db) == RIGHT
    assert not thumbnails.upgrade_pending_at(db)


@pytest.fixture()
def ctrl_c_on_entry():
    """Raise a Ctrl+C before the first line of the fifth call of a function, where Python mostly raises it."""
    def install(name):
        calls = []

        def profile(frame, event, _arg):
            if event == 'call' and frame.f_code.co_name == name:
                calls.append(name)
                if len(calls) == 5:
                    raise KeyboardInterrupt

        sys.setprofile(profile)

    before = sys.getprofile()
    yield install
    sys.setprofile(before)


@pytest.mark.parametrize('released', [False, True])
@pytest.mark.parametrize('function', ['calculate', 'stored_dynamic_range'])
def test_ctrl_c_during_the_calculation_ends_as_ctrl_c(library, tmp_path, ctrl_c_on_entry, released, function):
    db = library
    if released:  # the calculation is part of the copy
        db = tmp_path / 'released.db'
        make_released_library(db)
        _store_old_values(db)
    ctrl_c_on_entry(function)
    with pytest.raises(KeyboardInterrupt):
        thumbnails.upgrade_library(db)
    assert thumbnails.upgrade_pending_at(db)
    assert thumbnails.upgrade_library(db)
    assert _values(db) == RIGHT


def test_a_calculation_that_fails_is_no_ctrl_c(library, monkeypatch):
    def broken(histogram):
        raise ValueError

    monkeypatch.setattr(technical, 'stored_dynamic_range', broken)
    with pytest.raises(sqlite3.OperationalError, match='user-defined function'):
        thumbnails.upgrade_library(library)
    assert thumbnails.upgrade_pending_at(library)


def test_ctrl_c_during_a_json_export_ends_as_ctrl_c(library, ctrl_c_on_entry):
    from facet import write_json_export
    with connect(library) as conn:
        conn.row_factory = sqlite3.Row
        ctrl_c_on_entry('calculate')
        with pytest.raises(KeyboardInterrupt):
            write_json_export(conn, io.StringIO())


def test_a_json_export_never_mixes_the_two_scales(library, monkeypatch):
    from facet import write_json_export
    monkeypatch.setattr(thumbnails, 'REFILL_BATCH_PHOTOS', 10)
    answers = iter([False, True])
    assert not thumbnails.upgrade_library(library, should_stop=lambda: next(answers))
    stream = io.StringIO()
    with connect(library) as conn:
        conn.row_factory = sqlite3.Row
        write_json_export(conn, stream)
    exported = {photo['path']: photo['scores']['dynamic_range_stops'] for photo in json.loads(stream.getvalue())['photos']}
    assert [exported[photo_path(i)] for i in range(1, PHOTOS + 1)] == RIGHT
    assert _values(library) == RIGHT[:10] + [OLD_VALUE] * (PHOTOS - 10)


def test_a_viewer_export_never_mixes_the_two_scales(library, tmp_path):
    output = str(tmp_path / 'viewer.db')
    export_viewer_db(library, output_path=output)
    assert _values(output) == RIGHT

    with pytest.raises(thumbnails.ThumbnailMoveError):  # the library itself is still an old one
        export_viewer_db(library, output_path=output)
    thumbnails.upgrade_library(library)
    export_viewer_db(library, output_path=output)
    assert _values(output) == RIGHT


def test_an_old_library_without_photos_needs_no_upgrade(tmp_path):
    db = tmp_path / 'empty.db'
    init_database(db)
    with connect(db) as conn:
        conn.execute('PRAGMA user_version = 1')
    assert not thumbnails.upgrade_pending_at(db)
    init_database(db)
    assert _version(db) == SCHEMA_VERSION
