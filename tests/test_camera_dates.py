"""Camera time kept beside a hand-corrected capture time (db/camera_dates.py)."""
import re
import sqlite3

import pytest

from api.database import get_db
from db.camera_dates import capture_times
from exiftool.exiftool_batch import parse_exif_data
from utils.capture_dates import format_time_correction, time_correction_seconds

PREFIX = '/camtime/'


def seed(seed_photos_prefix, dates, **extra):
    paths = [f'{PREFIX}{i}.jpg' for i in range(len(dates))]
    seed_photos_prefix(PREFIX, [dict(path=p, filename=p.rsplit('/', 1)[1], date_taken=d, **extra)
                                for p, d in zip(paths, dates)])
    return paths


def apply(client, **body):
    preview = client.post('/api/photos/capture_date/preview', json=body)
    assert preview.status_code == 200, preview.text
    applied = client.post('/api/photos/capture_date/apply', json={**body, 'preview_token': preview.json()['preview_token']})
    assert applied.status_code == 200, applied.text
    return preview.json()


def stored(paths):
    with get_db() as conn:
        rows = dict(conn.execute(f"SELECT photo_path, camera_date FROM photo_camera_dates WHERE photo_path IN "
                                 f"({','.join('?' * len(paths))})", paths).fetchall())
        dates = [conn.execute('SELECT date_taken, date_manually_set FROM photos WHERE path=?', (p,)).fetchone() for p in paths]
    return [(tuple(d), rows.get(p, 'absent')) for p, d in zip(paths, dates)]


@pytest.mark.parametrize('seconds,text', [(0, '0s'), (180, '+3m'), (-34860, '-9h41m'), (93605, '+1d2h5s'),
                                          (-1, '-1s'), (86400, '+1d')])
def test_correction_text(seconds, text):
    assert format_time_correction(seconds) == text


def test_correction_needs_two_full_walltimes():
    assert time_correction_seconds('2024:01:01 00:00:00', '2024-01-01T00:03:00') == 180
    assert time_correction_seconds(None, '2024:01:01 00:00:00') is None
    assert time_correction_seconds('2024:01:01', '2024:01:01 00:00:00') is None


@pytest.mark.parametrize('camera,corrected,text,seconds', [
    ('2024:12:31 23:59:30', '2025:01:01 00:00:30', '+1m', 60),        # across the year end
    ('2024:03:10 00:00:10', '2024:03:09 23:59:50', '-20s', -20),      # back across midnight
    ('2024:02:28 23:00:00', '2024:03:01 01:00:00', '+1d2h', 93600),   # across a leap day
])
def test_correction_is_plain_walltime_arithmetic(camera, corrected, text, seconds):
    assert time_correction_seconds(camera, corrected) == seconds
    assert format_time_correction(seconds) == text


def test_capture_times_resolution():
    assert capture_times('2024:01:01 00:00:00', 0, 'stale') == {
        'date_taken_camera': '2024:01:01 00:00:00', 'time_correction': None, 'time_correction_seconds': None}
    assert capture_times('2024:01:01 00:03:00', 1, '2024:01:01 00:00:00') == {
        'date_taken_camera': '2024:01:01 00:00:00', 'time_correction': '+3m', 'time_correction_seconds': 180}
    assert capture_times('2024:01:01 00:03:00', 1, None) == {
        'date_taken_camera': None, 'time_correction': None, 'time_correction_seconds': None}


class _Failing:
    """Delegates to a real connection, but a read of the camera-time table fails with ``message``."""

    def __init__(self, conn, message):
        self._conn, self._message = conn, message

    def execute(self, sql, *params):
        if 'photo_camera_dates' in sql:
            raise sqlite3.OperationalError(self._message)
        return self._conn.execute(sql, *params)

    def __getattr__(self, name):
        return getattr(self._conn, name)


def test_only_a_missing_table_reads_as_nothing_recorded():
    from db.camera_dates import camera_dates
    conn = sqlite3.connect(':memory:')
    assert camera_dates(_Failing(conn, 'no such table: photo_camera_dates'), ['/a.jpg']) == {}
    # A busy or locked read must fail its caller, never pass as "no camera time recorded".
    with pytest.raises(sqlite3.OperationalError):
        camera_dates(_Failing(conn, 'database is locked'), ['/a.jpg'])


def test_schema_table_and_triggers(tmp_path):
    from db.schema import init_database
    db = str(tmp_path / 's.db')
    init_database(db)
    conn = sqlite3.connect(db)
    try:
        cols = [r[1] for r in conn.execute('PRAGMA table_info(photo_camera_dates)')]
        assert cols == ['photo_path', 'camera_date', 'recorded_at']
        conn.execute("INSERT INTO photos(path, filename) VALUES ('/a.jpg', 'a.jpg')")
        conn.execute("INSERT INTO photo_camera_dates(photo_path, camera_date) VALUES ('/a.jpg', '2024:01:01 00:00:00')")
        conn.execute("UPDATE photos SET path='/b.jpg' WHERE path='/a.jpg'")
        assert conn.execute('SELECT photo_path FROM photo_camera_dates').fetchall() == [('/b.jpg',)]
        # With foreign keys ON (the app's connections) the path-update trigger moves the row inside
        # the same statement, so the FK without ON UPDATE CASCADE (the form of the neighbouring
        # photo_scoring_overrides / photo_file_state tables) is satisfied.
        conn.commit()  # the pragma does nothing inside a transaction
        conn.execute('PRAGMA foreign_keys=ON')
        assert conn.execute('PRAGMA foreign_keys').fetchone() == (1,)
        conn.execute("UPDATE photos SET path='/c.jpg' WHERE path='/b.jpg'")
        assert conn.execute('SELECT photo_path FROM photo_camera_dates').fetchall() == [('/c.jpg',)]
        assert conn.execute('PRAGMA foreign_key_check(photo_camera_dates)').fetchall() == []
        conn.execute("DELETE FROM photos WHERE path='/c.jpg'")
        assert conn.execute('SELECT COUNT(*) FROM photo_camera_dates').fetchone() == (0,)
        conn.commit()
        init_database(db)  # idempotent upgrade
    finally:
        conn.close()


def test_a_library_without_the_manual_flag_gets_the_correction_trigger(tmp_path):
    """Its upgrade renames a table before the column is added, and SQLite checks every trigger on a rename."""
    from db.schema import COMPARISONS_COLUMNS, _build_create_table_sql, init_database
    db = str(tmp_path / 'old.db')
    init_database(db)
    conn = sqlite3.connect(db)
    try:
        for (trigger,) in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND sql LIKE '%date_manually_set%'").fetchall():
            conn.execute(f'DROP TRIGGER {trigger}')
        conn.execute('ALTER TABLE photos DROP COLUMN date_manually_set')
        conn.execute('DROP TABLE comparisons')
        conn.execute(_build_create_table_sql('comparisons', COMPARISONS_COLUMNS, constraints=['UNIQUE(photo_a_path, photo_b_path)']))
        conn.commit()
        for _ in range(2):
            init_database(db)
        conn.execute("INSERT INTO photos(path, filename, date_taken, date_manually_set) VALUES ('/a.jpg', 'a.jpg', '2024:01:01 00:01:00', 1)")
        conn.execute("UPDATE photos SET date_taken='2024:01:01 00:00:00', date_manually_set=0")
        assert conn.execute('SELECT * FROM photo_date_corrections').fetchall() == [('/a.jpg', '2024:01:01 00:01:00')]
    finally:
        conn.close()


def test_a_page_costs_one_indexed_read_of_the_past_corrections(tmp_path):
    from db.camera_dates import capture_records, dates_after_reset
    from db.schema import init_database
    db = str(tmp_path / 'page.db')
    init_database(db)
    conn = sqlite3.connect(db)
    try:
        page = [dict(path=f'/{i}.jpg', date_taken='2024:01:01 00:00:00', date_manually_set=0) for i in range(100)]
        statements = []
        conn.set_trace_callback(statements.append)
        assert capture_records(conn, page) == ({}, set())
        assert dates_after_reset(conn, {row['path']: row['date_taken'] for row in page}) == {}
        conn.set_trace_callback(None)
        assert len(statements) == 2
        for statement in statements:
            plan = [row[3] for row in conn.execute('EXPLAIN QUERY PLAN ' + statement)]
            assert not [step for step in plan if step.startswith('SCAN')], plan
    finally:
        conn.close()


def test_single_exact_correction_keeps_camera_value(edition_client, seed_photos_prefix):
    paths = seed(seed_photos_prefix, ['2024:12:20 21:00:10'])
    preview = apply(edition_client, photo_paths=paths, offset_seconds=180)
    assert preview['samples'][0]['camera_date'] == '2024:12:20 21:00:10'
    assert (preview['samples'][0]['time_correction'], preview['samples'][0]['time_correction_seconds']) == ('+3m', 180)
    assert stored(paths) == [(('2024:12:20 21:03:10', 1), '2024:12:20 21:00:10')]
    photo = edition_client.get('/api/photo', params={'path': paths[0]}).json()
    assert (photo['date_taken'], photo['date_taken_camera'], photo['time_correction'], photo['time_correction_seconds']) == (
        '2024:12:20 21:03:10', '2024:12:20 21:00:10', '+3m', 180)


def test_recorrection_never_overwrites_the_camera_value(edition_client, seed_photos_prefix):
    paths = seed(seed_photos_prefix, ['2024:12:20 21:00:10'])
    apply(edition_client, photo_paths=paths, offset_seconds=180)
    preview = apply(edition_client, photo_paths=paths, offset_seconds=-34860 - 180)
    assert preview['samples'][0]['camera_date'] == '2024:12:20 21:00:10'
    assert preview['samples'][0]['already_corrected'] is True and preview['already_corrected'] == 1
    assert stored(paths) == [(('2024:12:20 11:19:10', 1), '2024:12:20 21:00:10')]
    photo = edition_client.get('/api/photo', params={'path': paths[0]}).json()
    assert (photo['time_correction'], photo['time_correction_seconds']) == ('-9h41m', -34860)


def test_preview_counts_photos_a_shift_would_add_to(edition_client, seed_photos_prefix):
    """A shift is relative to the time a photo has now: the preview says how many already carry a correction."""
    paths = seed(seed_photos_prefix, ['2024:12:20 21:00:00', '2024:12:20 22:00:00'])
    apply(edition_client, photo_paths=[paths[0]], offset_seconds=60)
    preview = edition_client.post('/api/photos/capture_date/preview', json=dict(photo_paths=paths, offset_seconds=60)).json()
    assert (preview['changed'], preview['already_corrected']) == (2, 1)
    by_path = {sample['path']: sample for sample in preview['samples']}
    assert (by_path[paths[0]]['already_corrected'], by_path[paths[0]]['time_correction']) == (True, '+2m')
    assert (by_path[paths[1]]['already_corrected'], by_path[paths[1]]['time_correction']) == (False, '+1m')


def test_shift_across_the_year_end(edition_client, seed_photos_prefix):
    paths = seed(seed_photos_prefix, ['2024:12:31 23:59:30'])
    apply(edition_client, photo_paths=paths, offset_seconds=60)
    assert _times(edition_client, paths[0]) == ('2025:01:01 00:00:30', '2024:12:31 23:59:30', '+1m')


def test_shift_back_across_midnight(edition_client, seed_photos_prefix):
    paths = seed(seed_photos_prefix, ['2024:03:10 00:00:10'])
    apply(edition_client, photo_paths=paths, offset_seconds=-20)
    assert _times(edition_client, paths[0]) == ('2024:03:09 23:59:50', '2024:03:10 00:00:10', '-20s')


def test_bulk_shift_records_each_camera_value(edition_client, seed_photos_prefix):
    dates = ['2024:12:20 21:00:00', '2024:12:20 21:05:00', '2024:12:20 21:10:00']
    paths = seed(seed_photos_prefix, dates)
    apply(edition_client, photo_paths=paths, offset_seconds=3600)
    assert [row[1] for row in stored(paths)] == dates
    listing = edition_client.get('/api/photos', params={'path_prefix': PREFIX, 'per_page': 10}).json()['photos']
    by_path = {p['path']: p for p in listing}
    for path, camera in zip(paths, dates):
        assert by_path[path]['date_taken_camera'] == camera
        assert (by_path[path]['time_correction'], by_path[path]['time_correction_seconds']) == ('+1h', 3600)


def test_filter_scope_bulk_shift(edition_client, seed_photos_prefix):
    paths = seed(seed_photos_prefix, ['2024:12:20 21:00:00', '2024:12:20 22:00:00'])
    apply(edition_client, filters={'path_prefix': PREFIX}, offset_seconds=-60)
    assert [row for row in stored(paths)] == [
        (('2024:12:20 20:59:00', 1), '2024:12:20 21:00:00'), (('2024:12:20 21:59:00', 1), '2024:12:20 22:00:00')]


def test_uncorrected_rows_report_their_own_date_as_camera_time(edition_client, seed_photos_prefix):
    paths = seed(seed_photos_prefix, ['2024:12:20 21:00:00', None])
    by_path = {p['path']: p for p in edition_client.get('/api/photos', params={'path_prefix': PREFIX}).json()['photos']}
    assert (by_path[paths[0]]['date_taken_camera'], by_path[paths[0]]['time_correction']) == ('2024:12:20 21:00:00', None)
    assert (by_path[paths[1]]['date_taken_camera'], by_path[paths[1]]['time_correction']) == (None, None)


def test_correction_older_than_the_record_reports_camera_unknown(edition_client, seed_photos_prefix):
    paths = seed(seed_photos_prefix, ['2024:12:20 21:00:00'], date_manually_set=1)
    photo = edition_client.get('/api/photo', params={'path': paths[0]}).json()
    assert (photo['date_taken_camera'], photo['time_correction'], photo['time_correction_seconds']) == (None, None, None)


def test_rescan_fills_the_camera_time_of_a_legacy_correction(tmp_path):
    """A photo corrected before the record existed gets the scanned file time; a recorded one is kept."""
    pytest.importorskip('imagehash')
    pytest.importorskip('cv2')
    from types import SimpleNamespace
    from db import get_connection
    from db.schema import init_database
    from processing.scorer import Facet
    from tests.test_photo_tags_sync import _result
    db = str(tmp_path / 'rescan.db')
    init_database(db)
    facet = Facet.__new__(Facet)  # bypass the model-loading __init__
    facet._pending_centroid_persons = set()
    facet.db_path = db
    facet.config = SimpleNamespace(version_hash='v1')
    legacy, recorded, embedded, plain = paths = [str((tmp_path / f'{name}.jpg').resolve())
                                                  for name in ('legacy', 'recorded', 'embedded', 'plain')]
    facet.save_photos_batch([_result(path, None) for path in paths])
    with get_connection(db, row_factory=False) as conn:
        conn.execute("UPDATE photos SET date_taken='2026:01:01 00:05:00', date_manually_set=1 WHERE path IN (?, ?)",
                     (legacy, recorded))
        # The correction was written into the file, so the scan reads the correction back, not a camera time.
        conn.execute("UPDATE photos SET date_manually_set=1 WHERE path=?", (embedded,))
        conn.execute("INSERT INTO photo_camera_dates(photo_path, camera_date) VALUES (?, '2025:12:31 23:00:00')", (recorded,))
        conn.commit()
    facet.save_photos_batch([_result(path, None) for path in paths])  # file time 2026:01:01 00:00:00
    with get_connection(db, row_factory=False) as conn:
        rows = dict(conn.execute('SELECT photo_path, camera_date FROM photo_camera_dates').fetchall())
        dates = dict(conn.execute('SELECT path, date_taken FROM photos').fetchall())
    assert rows == {legacy: '2026:01:01 00:00:00', recorded: '2025:12:31 23:00:00'}
    assert dates[legacy] == dates[recorded] == '2026:01:01 00:05:00'


def test_a_forced_rescan_never_brings_an_embedded_correction_back(tmp_path):
    """Each file holds 2026:01:01 00:00:00. For ``reset`` and ``undated`` that is a correction the photo no longer has."""
    pytest.importorskip('imagehash')
    pytest.importorskip('cv2')
    from types import SimpleNamespace
    from db import get_connection
    from db.schema import init_database
    from processing.scorer import Facet
    from tests.test_photo_tags_sync import _result
    db = str(tmp_path / 'rescan.db')
    init_database(db)
    facet = Facet.__new__(Facet)  # bypass the model-loading __init__
    facet._pending_centroid_persons = set()
    facet.db_path = db
    facet.config = SimpleNamespace(version_hash='v1')
    reset, undated, unrecorded, plain, new = paths = [
        str((tmp_path / f'{name}.jpg').resolve()) for name in ('reset', 'undated', 'unrecorded', 'plain', 'new')]
    in_file, camera = '2026:01:01 00:00:00', '2025:12:31 23:00:00'
    facet.save_photos_batch([_result(path, None) for path in paths[:-1]])
    with get_connection(db, row_factory=False) as conn:
        conn.executemany('INSERT INTO photo_camera_dates(photo_path, camera_date) VALUES (?, ?)', [(reset, camera), (undated, None)])
        conn.execute('UPDATE photos SET date_manually_set=1 WHERE path IN (?, ?, ?)', (reset, undated, unrecorded))
        conn.executemany('UPDATE photos SET date_taken=?, date_manually_set=0 WHERE path=?', [(camera, reset), (None, undated), (camera, unrecorded)])
        conn.commit()
        revisions = "SELECT path, revision FROM organization_revisions WHERE kind='date' AND path IN (?, ?) ORDER BY path"
        before = conn.execute(revisions, (reset, undated)).fetchall()
    facet.save_photos_batch([_result(path, None) for path in paths])
    with get_connection(db, row_factory=False) as conn:
        assert dict(conn.execute('SELECT path, date_taken FROM photos').fetchall()) == {
            reset: camera, undated: None, unrecorded: in_file, plain: in_file, new: in_file}
        # Not even for a moment: a changed date would block an undo of the reset.
        assert conn.execute(revisions, (reset, undated)).fetchall() == before


def test_undated_photo_set_exact_records_no_camera_time(edition_client, seed_photos_prefix):
    paths = seed(seed_photos_prefix, [None])
    preview = apply(edition_client, photo_paths=paths, set_date='2024-12-20T21:00:00')
    assert preview['samples'][0]['camera_date'] is None and preview['samples'][0]['time_correction'] is None
    assert stored(paths) == [(('2024:12:20 21:00:00', 1), None)]


def test_reset_restores_file_time_and_refreshes_record(edition_client, files):
    (path,), in_file = files(['2024:12:20 21:00:00'])
    apply(edition_client, photo_paths=[path], offset_seconds=60)
    in_file[path] = '2024:12:20 20:59:59'
    response = edition_client.delete('/api/photo/capture_date', params={'path': path})
    assert response.status_code == 200
    assert response.json() == dict(date_taken='2024:12:20 20:59:59', date_manually_set=0,
                                   date_taken_camera='2024:12:20 20:59:59', time_correction=None,
                                   time_correction_seconds=None)
    assert stored([path]) == [(('2024:12:20 20:59:59', 0), '2024:12:20 20:59:59')]
    # Undo of "Use file date": the correction comes back, measured from the refreshed camera time
    # (the record only ever holds the file's own time, so it needs no history entry of its own).
    _revert(edition_client, _latest_history_id(edition_client))
    assert _times(edition_client, path) == ('2024:12:20 21:01:00', '2024:12:20 20:59:59', '+1m1s')


def test_use_file_date_on_a_file_without_a_date_keeps_the_camera_record(edition_client, files):
    (path,), in_file = files(['2024:12:20 21:00:00'])
    apply(edition_client, photo_paths=[path], offset_seconds=3600)
    in_file[path] = None
    response = edition_client.delete('/api/photo/capture_date', params={'path': path})
    assert response.status_code == 200
    assert _times(edition_client, path) == (None, None, None)
    _revert(edition_client, _latest_history_id(edition_client))
    assert _times(edition_client, path) == ('2024:12:20 22:00:00', '2024:12:20 21:00:00', '+1h')


def test_use_file_date_gives_back_a_year_only_date(edition_client, files):
    (path,), in_file = files(['2019'])
    apply(edition_client, photo_paths=[path], set_date='2019:06:01 10:00:00')
    in_file[path] = 2019  # ExifTool's JSON gives a year alone as a number
    assert _reset(edition_client, path)['date_taken'] == '2019'
    assert stored([path]) == [(('2019', 0), '2019')]


def test_use_file_date_on_an_uncorrected_photo_writes_no_camera_row(edition_client, files):
    (path,), in_file = files(['2024:12:20 21:00:00'])
    in_file[path] = '2024:12:20 21:00:05'
    assert edition_client.delete('/api/photo/capture_date', params={'path': path}).status_code == 200
    assert stored([path]) == [(('2024:12:20 21:00:05', 0), 'absent')]


@pytest.fixture
def files(seed_photos_prefix, tmp_path, monkeypatch):
    """Photos on disk whose file date the test sets: ``files(dates)`` -> ``(paths, the date in each file)``."""
    from api.routers import capture_dates

    def make(dates):
        paths = []
        for index, _ in enumerate(dates):
            image = tmp_path / f'{index}.jpg'
            image.write_bytes(b'original')
            paths.append(str(image))
        in_file = dict(zip(paths, dates))
        seed_photos_prefix(str(tmp_path), [dict(path=p, filename=f'{i}.jpg', date_taken=in_file[p]) for i, p in enumerate(paths)])
        # Through the real parser: ExifTool's JSON types are part of what a file date is.
        monkeypatch.setattr(capture_dates, 'get_exif_batch',
                            lambda wanted: {p: parse_exif_data({'DateTimeOriginal': in_file[p]}) for p in wanted})
        return paths, in_file
    return make


def _embed(in_file, paths):
    """What "Write metadata to file" does to an EXIF date: the photo's present date replaces it."""
    for path, ((date, _), _) in zip(paths, stored(paths)):
        in_file[path] = date


def _reset(client, path):
    response = client.delete('/api/photo/capture_date', params={'path': path})
    assert response.status_code == 200, response.text
    return response.json()


CAMERA = ['2024:12:20 21:00:00', '2024:12:20 22:00:00', '2024:12:20 23:00:00']


def test_use_file_date_after_an_embed_gives_back_the_camera_time(edition_client, files):
    """The file holds the correction by then: the recorded camera time is the only one left, on every photo."""
    paths, in_file = files(CAMERA)
    apply(edition_client, photo_paths=paths, offset_seconds=60)
    _embed(in_file, paths)
    for path, camera in zip(paths, CAMERA):
        answer = _reset(edition_client, path)
        assert (answer['date_taken'], answer['date_taken_camera'], answer['time_correction']) == (camera, camera, None)
    assert stored(paths) == [((camera, 0), camera) for camera in CAMERA]


def test_an_earlier_correction_in_the_file_is_not_the_camera_time_either(edition_client, files):
    """Embed the first correction, correct again without an embed, reset."""
    paths, in_file = files(CAMERA)
    apply(edition_client, photo_paths=paths, offset_seconds=60)
    _embed(in_file, paths)
    apply(edition_client, photo_paths=paths, offset_seconds=60)
    for path in paths:
        _reset(edition_client, path)
    assert stored(paths) == [((camera, 0), camera) for camera in CAMERA]


def test_reset_after_an_embed_survives_history_undo_and_a_new_correction(edition_client, files):
    paths, in_file = files(CAMERA)
    apply(edition_client, photo_paths=paths, offset_seconds=60)
    corrected = [date for (date, _), _ in stored(paths)]
    _embed(in_file, paths)
    _reset(edition_client, paths[0])
    _revert(edition_client, _latest_history_id(edition_client))    # undo the reset
    assert stored(paths) == [((date, 1), camera) for date, camera in zip(corrected, CAMERA)]
    for path in paths:
        _reset(edition_client, path)
    assert stored(paths) == [((camera, 0), camera) for camera in CAMERA]
    apply(edition_client, photo_paths=paths, offset_seconds=-60)
    assert [row[1] for row in stored(paths)] == CAMERA


def test_reset_after_undoing_the_correction_that_was_embedded(edition_client, files):
    paths, in_file = files(CAMERA)
    apply(edition_client, photo_paths=paths, offset_seconds=60)
    entry = _latest_history_id(edition_client)
    _embed(in_file, paths)
    _revert(edition_client, entry)
    for path in paths:
        assert _reset(edition_client, path)['date_taken'] == CAMERA[paths.index(path)]
    assert stored(paths) == [((camera, 0), camera) for camera in CAMERA]


def test_a_rescanned_correction_is_never_recorded_as_the_camera_time(edition_client, files):
    """A rescan of an uncorrected photo reads the embedded correction as its date; the record outlives that."""
    paths, in_file = files(CAMERA)
    apply(edition_client, photo_paths=paths, offset_seconds=60)
    _embed(in_file, paths)
    for path in paths:
        _reset(edition_client, path)
    with get_db() as conn, conn:
        conn.executemany('UPDATE photos SET date_taken=? WHERE path=?', [(in_file[path], path) for path in paths])
    apply(edition_client, photo_paths=paths, offset_seconds=3600)
    assert [row[1] for row in stored(paths)] == CAMERA


def test_a_correction_read_back_from_the_file_is_not_shown_as_the_camera_time(edition_client, files):
    """An uncorrected photo can carry one: the photo, the list and the preview say so, and apply agrees with the preview."""
    paths, in_file = files(CAMERA)
    apply(edition_client, photo_paths=paths, offset_seconds=60)
    _embed(in_file, paths)
    _reset(edition_client, paths[0])
    _reset(edition_client, paths[1])
    with get_db() as conn, conn:
        conn.execute('UPDATE photos SET date_taken=? WHERE path=?', (in_file[paths[0]], paths[0]))
    assert _times(edition_client, paths[0]) == ('2024:12:20 21:01:00', CAMERA[0], '+1m')
    listed = {p['path']: p for p in edition_client.post('/api/photos/by_paths', json={'paths': paths}).json()['photos']}
    assert [(listed[p]['date_taken_camera'], listed[p]['time_correction']) for p in paths] == [
        (CAMERA[0], '+1m'), (CAMERA[1], None), (CAMERA[2], '+1m')]
    preview = apply(edition_client, photo_paths=paths, offset_seconds=60)
    samples = {s['path']: s for s in preview['samples']}
    assert preview['already_corrected'] == 2
    assert [(samples[p]['camera_date'], samples[p]['time_correction'], samples[p]['already_corrected']) for p in paths] == [
        (CAMERA[0], '+2m', True), (CAMERA[1], '+1m', False), (CAMERA[2], '+2m', True)]
    for path in paths:
        assert _times(edition_client, path) == (samples[path]['new_date'], samples[path]['camera_date'], samples[path]['time_correction'])


def test_a_preview_is_stale_once_the_camera_time_is_filled_in(edition_client, files):
    """A refresh fills the record without touching the photo's row; Apply must not give another correction than previewed."""
    from db.camera_dates import fill_camera_dates
    paths, _ = files(['2024:12:20 21:03:00'])
    with get_db() as conn, conn:
        conn.execute('UPDATE photos SET date_manually_set=1 WHERE path=?', (paths[0],))
    body = dict(photo_paths=paths, offset_seconds=60)
    preview = edition_client.post('/api/photos/capture_date/preview', json=body).json()
    assert preview['samples'][0]['time_correction'] is None
    with get_db() as conn, conn:
        fill_camera_dates(conn, [(paths[0], CAMERA[0])])
    stale = edition_client.post('/api/photos/capture_date/apply', json={**body, 'preview_token': preview['preview_token']})
    assert stale.status_code == 409
    assert apply(edition_client, **body)['samples'][0]['time_correction'] == '+4m'


def test_a_correction_read_back_with_no_recorded_camera_time_is_unknown(edition_client, files):
    """Corrected and embedded before the record existed: the file holds the correction and nothing knows the camera time."""
    paths, _ = files(CAMERA[:1])
    with get_db() as conn, conn:
        conn.execute('UPDATE photos SET date_manually_set=1 WHERE path=?', (paths[0],))
    answer = _reset(edition_client, paths[0])
    assert (answer['date_taken'], answer['date_taken_camera'], answer['time_correction']) == (CAMERA[0], None, None)
    assert _times(edition_client, paths[0]) == (CAMERA[0], None, None)
    preview = edition_client.post('/api/photos/capture_date/preview', json=dict(photo_paths=paths, offset_seconds=60)).json()
    assert (preview['samples'][0]['camera_date'], preview['samples'][0]['time_correction']) == (None, None)


def test_a_photo_corrected_back_to_its_camera_time_and_reset_shows_no_correction(edition_client, files):
    paths, _ = files(CAMERA[:1])
    apply(edition_client, photo_paths=paths, offset_seconds=60)
    apply(edition_client, photo_paths=paths, offset_seconds=-60)
    _reset(edition_client, paths[0])
    assert _times(edition_client, paths[0]) == (CAMERA[0], CAMERA[0], None)
    preview = edition_client.post('/api/photos/capture_date/preview', json=dict(photo_paths=paths, offset_seconds=60)).json()
    assert preview['already_corrected'] == 0


def test_a_rescan_fills_no_earlier_correction(edition_client, files):
    """A correction from before the record existed was embedded, then replaced: the file's date is that correction."""
    from db.camera_dates import fill_camera_dates
    paths, in_file = files(CAMERA)
    with get_db() as conn, conn:
        conn.executemany('UPDATE photos SET date_manually_set=1 WHERE path=?', [(path,) for path in paths])
    apply(edition_client, photo_paths=paths, offset_seconds=60)
    with get_db() as conn, conn:
        fill_camera_dates(conn, list(in_file.items()))
    assert [row[1] for row in stored(paths)] == ['absent'] * 3


def test_an_undated_photo_becomes_undated_again_after_an_embed(edition_client, files):
    paths, in_file = files([None])
    apply(edition_client, photo_paths=paths, set_date='1987:06:01 10:00:00')
    _embed(in_file, paths)
    assert _reset(edition_client, paths[0])['date_taken'] is None
    assert stored(paths) == [((None, 0), None)]


def test_a_partial_date_can_be_corrected_and_comes_back(edition_client, files):
    paths, _ = files(['1987:06:01'])
    apply(edition_client, photo_paths=paths, set_date='1987:06:01 10:00:00')
    assert _reset(edition_client, paths[0])['date_taken'] == '1987:06:01'
    assert stored(paths) == [(('1987:06:01', 0), '1987:06:01')]


def test_a_date_changed_in_the_file_by_another_program_is_read_and_recorded(edition_client, files):
    paths, in_file = files(CAMERA[:1])
    apply(edition_client, photo_paths=paths, offset_seconds=60)
    in_file[paths[0]] = '2024:12:20 20:30:00'
    assert _reset(edition_client, paths[0])['date_taken'] == '2024:12:20 20:30:00'
    assert stored(paths) == [(('2024:12:20 20:30:00', 0), '2024:12:20 20:30:00')]


def _latest_history_id(client):
    entries = client.get('/api/organization_history').json()['entries']
    return entries[0]['id']


def _revert(client, entry_id):
    response = client.post(f'/api/organization_history/{entry_id}/revert')
    assert response.status_code == 200, response.text


def _times(client, path):
    photo = client.get('/api/photo', params={'path': path}).json()
    return photo['date_taken'], photo['date_taken_camera'], photo['time_correction']


def test_history_undo_leaves_no_stale_correction(edition_client, seed_photos_prefix):
    """Organization-history undo puts date_taken back; the derived correction follows, the record stays."""
    paths = seed(seed_photos_prefix, ['2024:12:20 21:00:00'])
    apply(edition_client, photo_paths=paths, offset_seconds=60)
    assert _times(edition_client, paths[0]) == ('2024:12:20 21:01:00', '2024:12:20 21:00:00', '+1m')
    _revert(edition_client, _latest_history_id(edition_client))
    assert _times(edition_client, paths[0]) == ('2024:12:20 21:00:00', '2024:12:20 21:00:00', None)
    # A new correction after the undo measures from the camera time again.
    apply(edition_client, photo_paths=paths, offset_seconds=-120)
    assert _times(edition_client, paths[0]) == ('2024:12:20 20:58:00', '2024:12:20 21:00:00', '-2m')
    assert stored(paths)[0][1] == '2024:12:20 21:00:00'


def test_history_undo_of_a_second_correction_keeps_the_first_camera_time(edition_client, seed_photos_prefix):
    paths = seed(seed_photos_prefix, ['2024:12:20 21:00:00'])
    apply(edition_client, photo_paths=paths, offset_seconds=60)
    apply(edition_client, photo_paths=paths, offset_seconds=60)
    _revert(edition_client, _latest_history_id(edition_client))
    assert _times(edition_client, paths[0]) == ('2024:12:20 21:01:00', '2024:12:20 21:00:00', '+1m')


def test_rows_without_the_manual_flag_assert_no_camera_time():
    import asyncio
    from db.camera_dates import attach_capture_times_async
    rows = [{'path': '/x.jpg', 'date_taken': '2024:12:20 21:01:00'}]
    asyncio.run(attach_capture_times_async(None, rows))
    assert (rows[0]['date_taken_camera'], rows[0]['time_correction'], rows[0]['time_correction_seconds']) == (None, None, None)


def test_album_photos_carry_capture_times(edition_client, seed_photos_prefix):
    """Every listing that returns Photo rows resolves the pair, not only the gallery (an album here)."""
    paths = seed(seed_photos_prefix, ['2024:12:20 21:00:00'])
    apply(edition_client, photo_paths=paths, offset_seconds=60)
    album = edition_client.post('/api/albums', json={'name': 'camera time'}).json()
    try:
        assert edition_client.post(f"/api/albums/{album['id']}/photos", json={'photo_paths': paths}).status_code == 200
        listed = edition_client.get(f"/api/albums/{album['id']}/photos").json()['photos']
        assert (listed[0]['date_taken_camera'], listed[0]['time_correction'], listed[0]['time_correction_seconds']) == (
            '2024:12:20 21:00:00', '+1m', 60)
    finally:
        edition_client.delete(f"/api/albums/{album['id']}")


def test_every_route_that_splits_photo_tags_also_attaches_capture_times():
    """A Photo-row listing builds its rows with split_photo_tags; each such router must also
    resolve the camera time, or its rows carry null (unknown) for every corrected photo."""
    import pathlib
    routers = pathlib.Path(__file__).resolve().parent.parent / 'api' / 'routers'
    listing = sorted(p.name for p in routers.glob('*.py') if re.search(r'\bsplit_photo_tags\(', p.read_text(encoding='utf-8')))
    assert {'albums.py', 'capsules.py', 'gallery.py', 'memories.py', 'search.py', 'timeline.py'} <= set(listing)
    for name in listing:
        source = (routers / name).read_text(encoding='utf-8')
        assert len(re.findall(r'\bsplit_photo_tags\(', source)) <= len(re.findall(r'\battach_capture_times(?:_async)?\(', source)), name


def test_a_set_date_counts_no_photo_as_added_to(edition_client, seed_photos_prefix):
    paths = seed(seed_photos_prefix, [None])
    with get_db() as conn:
        conn.execute('UPDATE photos SET date_manually_set=1 WHERE path=?', (paths[0],))
        conn.commit()
    preview = edition_client.post('/api/photos/capture_date/preview', json={'photo_paths': paths, 'set_date': '2024:12:20 21:00:00'}).json()
    assert (preview['changed'], preview['already_corrected']) == (1, 0)


def test_share_guests_never_see_the_capture_edit():
    from api.shared_assets import public_photo_fields
    photo = {'path': '/a.jpg', 'date_taken': '2024:12:20 21:01:00', 'date_manually_set': 1,
             'date_taken_camera': '2024:12:20 21:00:00', 'time_correction': '+1m', 'time_correction_seconds': 60}
    assert public_photo_fields(photo) == {'date_taken': '2024:12:20 21:01:00'}


def test_a_share_token_on_the_photo_route_hides_the_capture_edit(edition_client, seed_photos_prefix):
    paths = seed(seed_photos_prefix, ['2024:12:20 21:00:00'])
    apply(edition_client, photo_paths=paths, offset_seconds=60)
    photo = edition_client.get('/api/photo', params={'path': paths[0], 'token': 'x'}).json()
    assert photo['date_taken'] == '2024:12:20 21:01:00'
    assert not {'date_manually_set', 'date_taken_camera', 'time_correction', 'time_correction_seconds'} & set(photo)


def test_gallery_sorts_by_corrected_time(edition_client, seed_photos_prefix):
    paths = seed(seed_photos_prefix, ['2024:12:20 21:00:00', '2024:12:20 22:00:00'])
    apply(edition_client, photo_paths=[paths[0]], offset_seconds=7200)
    listing = edition_client.get('/api/photos', params={'path_prefix': PREFIX, 'sort': 'date_taken', 'sort_direction': 'ASC'}).json()['photos']
    assert [p['path'] for p in listing] == [paths[1], paths[0]]


def test_corrections_need_edition(regular_client):
    body = dict(photo_paths=[f'{PREFIX}0.jpg'], offset_seconds=60, preview_token='x')
    assert regular_client.post('/api/photos/capture_date/apply', json=body).status_code in (401, 403)


def test_viewer_export_carries_the_past_corrections(tmp_path):
    """The viewer reads the same files, so it needs the same list, and rows follow a deleted or moved photo."""
    from db.schema import init_database
    from db.maintenance import export_viewer_db
    src, dest = str(tmp_path / 'src.db'), str(tmp_path / 'dest.db')
    init_database(src)
    listed = 'SELECT photo_path, corrected_date FROM photo_date_corrections ORDER BY photo_path'
    with sqlite3.connect(src) as conn:
        conn.executemany("INSERT INTO photos(path, filename, date_taken, date_manually_set) VALUES (?, 'x.jpg', ?, 1)",
                         [('/x.jpg', '2024:01:01 00:01:00'), ('/y.jpg', '2024:01:01 00:02:00')])
    export_viewer_db(src, dest)
    with sqlite3.connect(src) as conn:
        conn.execute("UPDATE photos SET date_taken='2024:01:01 00:00:00', date_manually_set=0")
        conn.execute("UPDATE photos SET path='/z.jpg' WHERE path='/y.jpg'")
        assert conn.execute(listed).fetchall() == [('/x.jpg', '2024:01:01 00:01:00'), ('/z.jpg', '2024:01:01 00:02:00')]
        conn.execute("DELETE FROM photos WHERE path='/z.jpg'")
        assert conn.execute(listed).fetchall() == [('/x.jpg', '2024:01:01 00:01:00')]
    export_viewer_db(src, dest)
    with sqlite3.connect(dest) as conn:
        assert ('/x.jpg', '2024:01:01 00:01:00') in conn.execute(listed).fetchall()


def test_a_correction_of_an_undated_photo_keeps_the_recorded_camera_time(tmp_path):
    """The file lost its date, so "Use file date" left no date beside the record; the next correction must not empty it."""
    from db.camera_dates import camera_dates, record_camera_dates
    from db.schema import init_database
    db = str(tmp_path / 'x.db')
    init_database(db)
    with sqlite3.connect(db) as conn:
        conn.executemany("INSERT INTO photos(path, filename) VALUES (?, 'x.jpg')", [('/known.jpg',), ('/never.jpg',)])
        conn.execute("INSERT INTO photo_camera_dates(photo_path, camera_date) VALUES ('/known.jpg', '2024:01:01 21:00:00')")
        record_camera_dates(conn, [dict(path=path, date_taken=None, date_manually_set=0) for path in ('/known.jpg', '/never.jpg')])
        assert camera_dates(conn, ['/known.jpg', '/never.jpg']) == {'/known.jpg': '2024:01:01 21:00:00', '/never.jpg': None}


def test_the_preview_of_an_undated_photo_uses_the_kept_camera_time(edition_client, files):
    """Preview, answer of Apply and photo page agree on the camera time after the file lost its date."""
    paths, _ = files(['2024:12:20 21:00:00'])
    with get_db() as conn, conn:
        conn.execute('UPDATE photos SET date_taken=NULL WHERE path=?', (paths[0],))
        conn.execute("INSERT INTO photo_camera_dates(photo_path, camera_date) VALUES (?, '2024:12:20 21:00:00')", (paths[0],))
    sample = apply(edition_client, photo_paths=paths, set_date='2024:12:20 23:00:00')['samples'][0]
    assert (sample['camera_date'], sample['time_correction']) == ('2024:12:20 21:00:00', '+2h')
    assert _times(edition_client, paths[0]) == ('2024:12:20 23:00:00', '2024:12:20 21:00:00', '+2h')


def _export_beside_a_viewer_correction(tmp_path, *source_updates):
    """Export a photo with camera time 10:00, correct it to 11:00 in the viewer, change the source, export again."""
    from db.camera_dates import record_camera_dates
    from db.maintenance import export_viewer_db
    from db.schema import init_database
    src, dest = str(tmp_path / 'src.db'), str(tmp_path / 'dest.db')
    row = dict(path='/x.jpg', date_taken='2024:01:01 10:00:00', date_manually_set=0)
    init_database(src)
    with sqlite3.connect(src) as conn:
        conn.execute("INSERT INTO photos(path, filename, date_taken) VALUES (:path, 'x.jpg', :date_taken)", row)
    export_viewer_db(src, dest)
    with sqlite3.connect(dest) as conn:
        record_camera_dates(conn, [row])
        conn.execute("UPDATE photos SET date_taken='2024:01:01 11:00:00', date_manually_set=1")
    with sqlite3.connect(src) as conn:
        for camera, corrected in source_updates:
            record_camera_dates(conn, [dict(row, date_taken=camera)])
            conn.execute('UPDATE photos SET date_taken=?, date_manually_set=1', (corrected,))
    export_viewer_db(src, dest)
    return dest


def test_viewer_export_keeps_the_camera_time_of_a_viewer_correction_equal_to_the_sources(tmp_path):
    """The source corrected another camera time to the same date: the viewer keeps its own 10:00 and +1h."""
    dest = _export_beside_a_viewer_correction(tmp_path, ('2024:01:01 09:00:00', '2024:01:01 11:00:00'))
    with sqlite3.connect(dest) as conn:
        assert conn.execute('SELECT date_taken, date_manually_set FROM photos').fetchall() == [('2024:01:01 11:00:00', 1)]
        assert conn.execute('SELECT camera_date FROM photo_camera_dates').fetchall() == [('2024:01:01 10:00:00',)]


def test_viewer_export_carries_the_sources_present_correction(tmp_path):
    """It can be in the file, so the viewer must know it when its own correction is dropped."""
    from db.camera_dates import date_after_reset
    dest = _export_beside_a_viewer_correction(tmp_path, ('2024:01:01 10:00:00', '2024:01:01 12:00:00'))
    with sqlite3.connect(dest) as conn:
        assert conn.execute('SELECT date_taken FROM photos').fetchall() == [('2024:01:01 11:00:00',)]
        conn.execute("UPDATE photos SET date_taken='2024:01:01 12:00:00', date_manually_set=0")
        assert date_after_reset(conn, '/x.jpg', '2024:01:01 12:00:00') == '2024:01:01 10:00:00'


def test_viewer_export_camera_row_follows_the_date(tmp_path):
    from db.schema import init_database
    from db.maintenance import export_viewer_db
    src = str(tmp_path / 'src.db')
    init_database(src)
    with sqlite3.connect(src) as conn:
        conn.execute("INSERT INTO photos(path, filename, date_taken, date_manually_set) VALUES ('/x.jpg','x.jpg','2024:01:01 00:01:00',1)")
        conn.execute("INSERT INTO photo_camera_dates(photo_path, camera_date) VALUES ('/x.jpg','2024:01:01 00:00:00')")
    dest = str(tmp_path / 'dest.db')
    export_viewer_db(src, dest)
    with sqlite3.connect(dest) as conn:
        assert conn.execute('SELECT camera_date FROM photo_camera_dates').fetchall() == [('2024:01:01 00:00:00',)]
        conn.execute('UPDATE photos SET date_manually_set=0')
        conn.execute("UPDATE photo_camera_dates SET camera_date='2024:01:01 00:00:30'")
    # The viewer photo has no correction and takes the source's, so the source's camera row replaces a stale one.
    export_viewer_db(src, dest)
    with sqlite3.connect(dest) as conn:
        assert conn.execute('SELECT date_taken, date_manually_set FROM photos').fetchall() == [('2024:01:01 00:01:00', 1)]
        assert conn.execute('SELECT camera_date FROM photo_camera_dates').fetchall() == [('2024:01:01 00:00:00',)]
        # A correction made in the viewer keeps its own date, so its own camera row stays.
        conn.execute("UPDATE photos SET date_taken='2024:01:01 00:09:00' WHERE path='/x.jpg'")
        conn.execute("UPDATE photo_camera_dates SET camera_date='2024:01:01 00:00:30'")
    export_viewer_db(src, dest)
    with sqlite3.connect(dest) as conn:
        assert conn.execute('SELECT date_taken FROM photos').fetchall() == [('2024:01:01 00:09:00',)]
        assert conn.execute('SELECT camera_date FROM photo_camera_dates').fetchall() == [('2024:01:01 00:00:30',)]

