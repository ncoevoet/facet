"""What becomes of a photo whose file Facet trashed or moved: ``photo_file_state``.

The ``photos`` row and its decisions stay (they train the taste model); the
side table is what takes the photo out of the default gallery and the culling
feed, and a scan or relink that finds the file again clears it.
"""
import os
import sqlite3
from unittest import mock

import pytest

from api.routers import filter_options
from db import file_state, relink
from db.file_state import FileState
from db.maintenance import cleanup_missing_photos, delete_photo_rows
from tests.conftest import _TEST_DB_FILE
from tests.test_cull import _EXPORT_MODULE, _PANORAMA, _db, _db_cm, _lead_paths, _make_file

_PREFIX = '/filestate/'


def test_cli_cleanup_keeps_surviving_panorama_and_burst_leads(tmp_path):
    pano = str(tmp_path / 'gone-panorama.jpg')
    burst = str(tmp_path / 'gone-burst.jpg')
    pano_member = _make_file(tmp_path, 'panorama-frame.jpg')
    burst_member = _make_file(tmp_path, 'burst-frame.jpg')
    db = _db(tmp_path, [(path, 1) for path in (pano, burst, pano_member, burst_member)])
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE photos SET sequence_group_id = 1, sequence_kind = 'panorama' WHERE path IN (?, ?)",
                     (pano, pano_member))
        conn.execute("UPDATE photos SET is_sequence_lead = 1 WHERE path = ?", (pano,))
        conn.execute("UPDATE photos SET burst_group_id = 1, phash = '0' WHERE path IN (?, ?)",
                     (burst, burst_member))
        conn.execute("UPDATE photos SET is_burst_lead = 1 WHERE path = ?", (burst,))

    assert cleanup_missing_photos(db, verbose=False) == 2
    assert set(_states(db)) == {pano, burst}
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT path FROM photos WHERE is_sequence_lead = 1').fetchall() == [(pano_member,)]
        assert conn.execute('SELECT path FROM photos WHERE is_burst_lead = 1').fetchall() == [(burst_member,)]


def _states(db):
    with sqlite3.connect(db) as conn:
        return {r[0]: (r[1], r[2]) for r in conn.execute(
            'SELECT photo_path, state, moved_to FROM photo_file_state')}


def _trash(client, db, paths, send=None, **body):
    send = send or mock.MagicMock()
    with (
        mock.patch(f'{_EXPORT_MODULE}.get_db', _db_cm(db)),
        mock.patch(f'{_EXPORT_MODULE}.VIEWER_CONFIG', {'cull': {'allow_trash': True}}),
        mock.patch.dict('sys.modules', {'send2trash': mock.Mock(send2trash=send)}),
    ):
        return client.post('/api/cull/apply', json={
            'paths': paths, 'action': 'trash_rejects', 'dry_run': False, **body})


class TestCullRecordsFileState:
    def test_trash_keeps_row_and_training_pair_and_marks_it_trashed(self, edition_client, tmp_path):
        rejected = _make_file(tmp_path, 'rejected.jpg')
        kept = _make_file(tmp_path, 'kept.jpg')
        db = _db(tmp_path, [(rejected, 1), (kept, 0)])
        with sqlite3.connect(db) as conn:
            conn.execute("INSERT INTO comparisons (photo_a_path, photo_b_path, winner, source) "
                         "VALUES (?, ?, 'b', 'culling')", (rejected, kept))

        resp = _trash(edition_client, db, [rejected])

        assert resp.status_code == 200, resp.text
        assert resp.json()['trashed'] == 1
        assert _states(db) == {rejected: ('trashed', None)}
        with sqlite3.connect(db) as conn:
            assert conn.execute('SELECT is_rejected FROM photos WHERE path = ?', (rejected,)).fetchone() == (1,)
            assert conn.execute('SELECT COUNT(*) FROM comparisons').fetchone() == (1,)

    def test_a_failed_trash_records_nothing(self, edition_client, tmp_path):
        rejected = _make_file(tmp_path, 'rejected.jpg')
        db = _db(tmp_path, [(rejected, 1)])

        with mock.patch(f'{_EXPORT_MODULE}._invalidate_file_state_views') as invalidate:
            resp = _trash(edition_client, db, [rejected], send=mock.Mock(side_effect=OSError('busy')))

        assert resp.status_code == 200, resp.text
        assert resp.json()['errors'] == 1
        assert _states(db) == {}
        invalidate.assert_not_called()

    def test_a_database_error_after_trashing_still_reports_the_trash(self, edition_client, tmp_path):
        rejected = _make_file(tmp_path, 'rejected.jpg')
        db = _db(tmp_path, [(rejected, 1)])

        with mock.patch(f'{_EXPORT_MODULE}.mark_gone', side_effect=sqlite3.OperationalError('locked')):
            resp = _trash(edition_client, db, [rejected])

        assert resp.status_code == 200, resp.text
        assert resp.json()['trashed'] == 1
        assert _states(db) == {}

    def test_companion_with_its_own_row_is_marked_too(self, edition_client, tmp_path):
        jpeg = _make_file(tmp_path, 'shot.jpg')
        raw = _make_file(tmp_path, 'shot.cr2')
        db = _db(tmp_path, [(jpeg, 1), (raw, 1)])

        resp = _trash(edition_client, db, [jpeg], include_companions=True)

        assert resp.status_code == 200, resp.text
        assert _states(db) == {jpeg: ('trashed', None), raw: ('trashed', None)}

    @pytest.mark.parametrize('library', ['/scanner/library', 'D:\\scanner\\library'], ids=['posix', 'windows'])
    def test_companion_is_marked_under_its_library_path_through_a_path_mapping(
            self, edition_client, tmp_path, monkeypatch, library):
        """The companion file is a path on this host; its row is keyed by the scanner's path."""
        import api.config as api_config
        _make_file(tmp_path, 'shot.jpg')
        _make_file(tmp_path, 'shot.cr2')
        separator = '\\' if '\\' in library else '/'
        jpeg, raw = (library + separator + name for name in ('shot.jpg', 'shot.cr2'))
        monkeypatch.setitem(api_config.VIEWER_CONFIG, 'path_mapping', {library: str(tmp_path)})
        db = _db(tmp_path, [(jpeg, 1), (raw, 1)])

        resp = _trash(edition_client, db, [jpeg], include_companions=True)

        assert resp.status_code == 200, resp.text
        assert resp.json()['trashed'] == 2
        assert _states(db) == {jpeg: ('trashed', None), raw: ('trashed', None)}

    def test_move_records_where_the_file_went(self, edition_client, tmp_path):
        rejected = _make_file(tmp_path, 'rejected.jpg')
        db = _db(tmp_path, [(rejected, 1)])
        target = tmp_path / 'out'
        with (
            mock.patch(f'{_EXPORT_MODULE}.get_db', _db_cm(db)),
            mock.patch(f'{_EXPORT_MODULE}._allowed_export_roots', return_value=[str(tmp_path)]),
        ):
            resp = edition_client.post('/api/cull/apply', json={
                'paths': [rejected], 'action': 'move_rejects', 'target_dir': str(target), 'dry_run': False})

        assert resp.status_code == 200, resp.text
        [(state, moved_to)] = _states(db).values()
        assert state == 'moved'
        assert os.path.isfile(moved_to) and os.path.dirname(moved_to) == os.path.realpath(target)

    def test_dry_run_lists_each_photo_with_what_identifies_it(self, edition_client, tmp_path):
        jpeg = _make_file(tmp_path, 'shot.jpg', b'JPEG-BYTES')
        raw = _make_file(tmp_path, 'shot.cr2', b'RAW')
        db = _db(tmp_path, [(jpeg, 1)])
        with sqlite3.connect(db) as conn:
            conn.execute("UPDATE photos SET date_taken = '2026:11:01 16:11:28', aggregate = 6.5, "
                         "category = 'landscape' WHERE path = ?", (jpeg,))
        with (
            mock.patch(f'{_EXPORT_MODULE}.get_db', _db_cm(db)),
            mock.patch(f'{_EXPORT_MODULE}.VIEWER_CONFIG', {'cull': {'allow_trash': True}}),
            mock.patch.dict('sys.modules', {'send2trash': mock.Mock()}),
        ):
            resp = edition_client.post('/api/cull/apply', json={
                'paths': [jpeg], 'action': 'trash_rejects', 'include_companions': True})

        assert resp.status_code == 200, resp.text
        assert resp.json()['items'] == [{
            'path': jpeg, 'files': [os.path.realpath(jpeg), os.path.realpath(raw)], 'size_bytes': 13,
            'date_taken': '2026:11:01 16:11:28', 'aggregate': 6.5, 'category': 'landscape',
        }]
        assert _states(db) == {}


    def test_dry_run_lists_newest_capture_first_and_undated_last(self, edition_client, tmp_path):
        old, new, undated = (_make_file(tmp_path, n) for n in ('old.jpg', 'new.jpg', 'undated.jpg'))
        db = _db(tmp_path, [(old, 1), (undated, 1), (new, 1)])
        with sqlite3.connect(db) as conn:
            conn.execute("UPDATE photos SET date_taken = '2025:01:01 10:00:00' WHERE path = ?", (old,))
            conn.execute("UPDATE photos SET date_taken = '2026:06:01 10:00:00' WHERE path = ?", (new,))
            conn.execute("UPDATE photos SET date_taken = NULL WHERE path = ?", (undated,))
        with (
            mock.patch(f'{_EXPORT_MODULE}.get_db', _db_cm(db)),
            mock.patch(f'{_EXPORT_MODULE}.VIEWER_CONFIG', {'cull': {'allow_trash': True}}),
            mock.patch.dict('sys.modules', {'send2trash': mock.Mock()}),
        ):
            resp = edition_client.post('/api/cull/apply', json={
                'paths': [old, undated, new], 'action': 'trash_rejects'})

        assert resp.status_code == 200, resp.text
        assert [i['path'] for i in resp.json()['items']] == [new, old, undated]


class TestMarkMissing:
    def _post(self, client, db, paths):
        with mock.patch(f'{_EXPORT_MODULE}.get_db', _db_cm(db)):
            return client.post('/api/photos/mark_missing', json={'paths': paths})

    def test_marks_only_confirmed_missing_files(self, edition_client, tmp_path):
        present = _make_file(tmp_path, 'present.jpg')
        gone = str(tmp_path / 'gone.jpg')
        unmounted = str(tmp_path / 'volume' / 'offline.jpg')
        trashed = str(tmp_path / 'trashed.jpg')
        db = _db(tmp_path, [(present, 1), (gone, 1), (unmounted, 1), (trashed, 1)])
        with sqlite3.connect(db) as conn:
            file_state.record(conn, [(trashed, FileState.TRASHED, None)])

        resp = self._post(edition_client, db, [present, gone, unmounted, trashed, '/not/in/library.jpg'])

        assert resp.status_code == 200, resp.text
        assert resp.json() == {'marked': [gone], 'already_marked': 1, 'unconfirmed': 3}
        assert _states(db) == {gone: ('missing', None), trashed: ('trashed', None)}

    def test_marking_a_panorama_lead_gone_hands_the_lead_to_a_surviving_frame(self, edition_client, tmp_path):
        lead = str(tmp_path / 'lead.jpg')  # never created
        f1, f2 = _make_file(tmp_path, 'f1.jpg'), _make_file(tmp_path, 'f2.jpg')
        pano = {'sequence_kind': _PANORAMA, 'sequence_group_id': 1}
        db = _db(tmp_path, [(lead, 1, {**pano, 'is_sequence_lead': 1}),
                            (f1, 0, {**pano, 'is_sequence_lead': 0}), (f2, 0, {**pano, 'is_sequence_lead': 0})])

        assert self._post(edition_client, db, [lead]).json()['marked'] == [lead]

        leads = _lead_paths(db, _PANORAMA, 1)
        assert len(leads) == 1 and leads[0] in (f1, f2)

    def test_mark_missing_preserves_a_move_recorded_during_the_check(self, edition_client, tmp_path):
        path = str(tmp_path / 'photo.jpg')
        destination = str(tmp_path / 'moved' / 'photo.jpg')
        db = _db(tmp_path, [(path, 1)])

        def confirm(paths):
            assert paths == [path]
            with sqlite3.connect(db) as conn:
                file_state.record(conn, [(path, FileState.MOVED, destination)])
            return [path]

        with mock.patch(f'{_EXPORT_MODULE}._confirmed_gone', side_effect=confirm):
            response = self._post(edition_client, db, [path])

        assert response.status_code == 200
        assert response.json() == {'marked': [], 'already_marked': 1, 'unconfirmed': 0}
        assert _states(db) == {path: ('moved', destination)}

    def test_a_folder_the_user_emptied_or_removed_counts_while_the_library_is_mounted(self, edition_client, tmp_path):
        library = tmp_path / 'library'
        (library / 'kept').mkdir(parents=True)
        _make_file(library / 'kept', 'other.jpg')
        (library / 'emptied').mkdir()
        in_emptied = str(library / 'emptied' / 'a.jpg')
        in_removed = str(library / 'removed' / 'b.jpg')
        db = _db(tmp_path, [(in_emptied, 1), (in_removed, 1)])

        with self._scan_dirs([str(library)]):
            resp = self._post(edition_client, db, [in_emptied, in_removed])

        assert resp.status_code == 200, resp.text
        assert sorted(resp.json()['marked']) == sorted([in_emptied, in_removed])

    def test_marked_photos_leave_the_preview_and_the_cached_views(self, edition_client, tmp_path):
        on_disk = _make_file(tmp_path, 'on_disk.jpg')
        gone = str(tmp_path / 'gone.jpg')
        db = _db(tmp_path, [(on_disk, 1), (gone, 1)])

        with mock.patch(f'{_EXPORT_MODULE}._invalidate_file_state_views') as invalidate:
            assert self._post(edition_client, db, [on_disk, gone]).json()['marked'] == [gone]
            invalidate.assert_called_once_with()
            assert self._post(edition_client, db, [on_disk, gone]).json()['marked'] == []
            invalidate.assert_called_once_with()
        with (
            mock.patch(f'{_EXPORT_MODULE}.get_db', _db_cm(db)),
            mock.patch(f'{_EXPORT_MODULE}.VIEWER_CONFIG', {'cull': {'allow_trash': True}}),
        ):
            preview = edition_client.post('/api/cull/apply', json={
                'paths': [on_disk, gone], 'action': 'trash_rejects', 'dry_run': True})

        assert preview.status_code == 200, preview.text
        assert preview.json()['would_trash'] == [on_disk]
        assert preview.json()['skipped'] == []

    @pytest.mark.parametrize('mount_point', ['missing', 'empty'])
    def test_an_unplugged_library_marks_nothing(self, edition_client, tmp_path, mount_point):
        library = tmp_path / 'volume'
        if mount_point == 'empty':
            library.mkdir()
        photo = str(library / 'DCIM' / 'a.jpg')
        db = _db(tmp_path, [(photo, 1)])

        with self._scan_dirs([str(library)]):
            resp = self._post(edition_client, db, [photo])

        assert resp.status_code == 200, resp.text
        assert resp.json() == {'marked': [], 'already_marked': 0, 'unconfirmed': 1}
        assert _states(db) == {}

    def test_a_drive_mounted_below_a_scan_directory_is_judged_by_its_own_mount(self, edition_client, tmp_path):
        """Scan directories ``lib`` and ``lib/usb``: an empty ``usb`` is an unplugged drive, however full ``lib`` is."""
        library = tmp_path / 'lib'
        usb = library / 'usb'
        usb.mkdir(parents=True)
        _make_file(library, 'other.jpg')
        photo = str(usb / 'DCIM' / 'a.jpg')
        db = _db(tmp_path, [(photo, 1)])

        with self._scan_dirs([str(library), str(usb)]):
            unplugged = self._post(edition_client, db, [photo])
            _make_file(usb, 'present.jpg')
            plugged = self._post(edition_client, db, [photo])

        assert unplugged.json() == {'marked': [], 'already_marked': 0, 'unconfirmed': 1}
        assert plugged.json() == {'marked': [photo], 'already_marked': 0, 'unconfirmed': 0}

    @staticmethod
    def _scan_dirs(dirs):
        from contextlib import ExitStack
        stack = ExitStack()
        for target in ('api.path_validation.get_all_scan_directories', f'{_EXPORT_MODULE}.get_all_scan_directories'):
            stack.enter_context(mock.patch(target, return_value=dirs))
        return stack

    def test_requires_edition(self, regular_client):
        resp = regular_client.post('/api/photos/mark_missing', json={'paths': ['/a.jpg']})
        assert resp.status_code in (401, 403)


class TestGalleryFileStateFilter:
    @pytest.fixture()
    def seeded(self, seed_photos_prefix):
        on_disk, trashed = _PREFIX + 'on_disk.jpg', _PREFIX + 'trashed.jpg'
        seed_photos_prefix(_PREFIX, [
            {'path': on_disk, 'filename': 'on_disk.jpg', 'is_rejected': 1},
            {'path': trashed, 'filename': 'trashed.jpg', 'is_rejected': 1},
        ])
        with sqlite3.connect(_TEST_DB_FILE.name) as conn:
            file_state.record(conn, [(trashed, FileState.TRASHED, None)])
        return on_disk, trashed

    def _get(self, client, **params):
        resp = client.get('/api/photos', params={
            'path_prefix': _PREFIX, 'hide_rejected': '0', 'per_page': 50, **params})
        assert resp.status_code == 200, resp.text
        return {p['path']: p.get('file_state') for p in resp.json()['photos']}

    def test_default_view_shows_only_photos_on_disk(self, edition_client, seeded):
        on_disk, _ = seeded
        assert self._get(edition_client) == {on_disk: None}

    def test_gone_view_shows_the_trashed_photo_with_its_state(self, edition_client, seeded):
        _, trashed = seeded
        assert self._get(edition_client, file_state='gone') == {trashed: 'trashed'}

    def test_gone_view_shows_rejects_even_while_rejects_are_hidden(self, edition_client, seeded):
        _, trashed = seeded
        assert self._get(edition_client, file_state='gone', hide_rejected='1') == {trashed: 'trashed'}

    def test_all_shows_both(self, edition_client, seeded):
        on_disk, trashed = seeded
        assert self._get(edition_client, file_state='all') == {on_disk: None, trashed: 'trashed'}

    def test_all_shows_the_trashed_reject_while_rejects_are_hidden(self, edition_client, seeded):
        _, trashed = seeded
        assert self._get(edition_client, file_state='all', hide_rejected='1').get(trashed) == 'trashed'

    def test_unknown_value_is_refused(self, edition_client, seeded):
        resp = edition_client.get('/api/photos', params={'path_prefix': _PREFIX, 'file_state': 'trashed'})
        assert resp.status_code == 422


class TestLibraryCountsLeaveOutGonePhotos:
    """Sidebar counts, timeline, map and search count only photos still on disk."""

    _COUNTS = _PREFIX + 'counts/'

    @pytest.fixture()
    def seeded(self, seed_photos_prefix):
        on_disk, gone = self._COUNTS + 'on_disk.jpg', self._COUNTS + 'gone.jpg'
        row = {'camera_model': 'FileStateCam', 'date_taken': '1901:06:01 12:00:00', 'tags': 'filestatetag',
               'category': 'filestatecat', 'aggregate': 5.0, 'gps_latitude': 10.0, 'gps_longitude': 20.0,
               'caption': 'filestatecaption'}
        seed_photos_prefix(self._COUNTS, [
            {'path': on_disk, 'filename': 'on_disk.jpg', **row},
            {'path': gone, 'filename': 'gone.jpg', **row},
        ])
        with sqlite3.connect(_TEST_DB_FILE.name) as conn:
            conn.execute("INSERT INTO photo_tags (photo_path, tag) VALUES (?, 'filestatetag'), (?, 'filestatetag')",
                         (on_disk, gone))
            file_state.record(conn, [(gone, FileState.MISSING, None)])
        yield
        with sqlite3.connect(_TEST_DB_FILE.name) as conn:
            conn.execute("DELETE FROM photo_tags WHERE tag = 'filestatetag'")

    def _json(self, client, url, **params):
        resp = client.get(url, params=params)
        assert resp.status_code == 200, resp.text
        return resp.json()

    def test_filter_option_counts(self, edition_client, seeded):
        assert self._json(edition_client, '/api/filter_options/cameras', query='FileStateCam')['cameras'] == [['FileStateCam', 1]]
        assert self._json(edition_client, '/api/filter_options/tags', query='filestatetag')['tags'] == [['filestatetag', 1]]

    @pytest.mark.parametrize('indexed', [False, True], ids=['split-tags', 'photo_tags'])
    def test_whole_library_tag_counts(self, edition_client, seeded, indexed):
        with mock.patch('api.routers.filter_options._tag_tables_ready', return_value=(indexed, True)):
            tags = dict(self._json(edition_client, '/api/filter_options/tags')['tags'])
        assert tags.get('filestatetag') == 1

    def _statement_plan(self, client, url, table):
        """The query plan of the statement ``url`` runs over ``table``."""
        ran, fetch_all = [], filter_options._fetch_all

        async def spy(conn, sql, params=None):
            ran.append((sql, params or []))
            return await fetch_all(conn, sql, params)

        with mock.patch.object(filter_options, '_fetch_all', spy), \
                mock.patch.object(filter_options, '_tag_tables_ready', return_value=(True, True)):
            self._json(client, url)
        [(sql, params)] = [(sql, params) for sql, params in ran if table in sql]
        with sqlite3.connect(_TEST_DB_FILE.name) as conn:
            return [row[3] for row in conn.execute('EXPLAIN QUERY PLAN ' + sql, params)]

    def test_the_person_list_counts_faces_without_listing_the_library(self, edition_client, seeded):
        on_disk, gone = self._COUNTS + 'on_disk.jpg', self._COUNTS + 'gone.jpg'
        with sqlite3.connect(_TEST_DB_FILE.name) as conn:
            person = conn.execute("INSERT INTO persons (name) VALUES ('filestateperson')").lastrowid
            conn.executemany("INSERT INTO faces (photo_path, face_index, embedding, person_id) VALUES (?, 0, x'00', ?)",
                             [(on_disk, person), (gone, person)])
        try:
            with mock.patch.dict(filter_options.VIEWER_CONFIG['dropdowns'], min_photos_for_person=1):
                rows = self._json(edition_client, '/api/filter_options/persons', query='filestateperson')['persons']
            assert [(row[1], row[2]) for row in rows] == [('filestateperson', 1)]
            plan = self._statement_plan(edition_client, '/api/filter_options/persons', 'faces')
        finally:
            with sqlite3.connect(_TEST_DB_FILE.name) as conn:
                conn.execute('DELETE FROM faces WHERE person_id = ?', (person,))
                conn.execute('DELETE FROM persons WHERE id = ?', (person,))
        assert not [step for step in plan if 'photos' in step], plan

    def test_the_tag_list_starts_from_the_gone_photos(self, edition_client, seeded):
        plan = self._statement_plan(edition_client, '/api/filter_options/tags', 'photo_tags')
        gone_scan = next(i for i, step in enumerate(plan) if step.startswith('SCAN fs'))
        assert plan[gone_scan + 1].startswith('SEARCH t USING'), plan

    def test_folders_and_timeline(self, edition_client, seeded):
        folders = self._json(edition_client, '/api/folders', prefix=_PREFIX.rstrip('/'))['folders']
        assert [(f['name'], f['photo_count']) for f in folders if f['name'] == 'counts'] == [('counts', 1)]
        years = self._json(edition_client, '/api/timeline/years', date_from='1901-01-01', date_to='1901-12-31')['years']
        assert [(y['year'], y['count']) for y in years] == [('1901', 1)]

    def test_statistics(self, edition_client, seeded):
        from api.config import invalidate_stats_cache
        invalidate_stats_cache()
        categories = self._json(edition_client, '/api/stats/categories')
        assert [c['count'] for c in categories if c['category'] == 'filestatecat'] == [1]
        metric = self._json(edition_client, '/api/stats/metric_distribution', category='filestatecat')
        assert metric['count'] == 1

    def test_map_and_type_counts(self, edition_client, seeded, monkeypatch):
        """Library-wide totals: one more photo once the gone one is back on disk."""
        import api.types as types

        def totals():
            monkeypatch.setattr(types, '_photo_types_cache', {'data': {}, 'expires': 0})
            type_counts = self._json(edition_client, '/api/type_counts')['types']
            return (self._json(edition_client, '/api/photos/map/count')['count'],
                    next(t['count'] for t in type_counts if t['id'] == ''))

        map_count, all_count = totals()
        with sqlite3.connect(_TEST_DB_FILE.name) as conn:
            file_state.clear(conn, [self._COUNTS + 'gone.jpg'])
        assert totals() == (map_count + 1, all_count + 1)

    def test_text_search(self, edition_client, seeded):
        found = self._json(edition_client, '/api/search', q='filestatecaption', scope='text')
        assert [p['path'] for p in found['photos']] == [self._COUNTS + 'on_disk.jpg']

    def test_a_gone_text_hit_never_takes_the_only_slot(self, edition_client, seed_photos_prefix):
        """The gone photo is the better FTS match, yet the one slot goes to the photo on disk."""
        gone, kept = _PREFIX + 'fts/gone.jpg', _PREFIX + 'fts/kept.jpg'
        seed_photos_prefix(_PREFIX + 'fts/', [
            {'path': gone, 'filename': 'gone.jpg', 'caption': 'filestateword filestateword filestateword'},
            {'path': kept, 'filename': 'kept.jpg', 'caption': 'filestateword and a much longer caption with other words'},
        ])
        with sqlite3.connect(_TEST_DB_FILE.name) as conn:
            file_state.record(conn, [(gone, FileState.TRASHED, None)])
        try:
            found = self._json(edition_client, '/api/search', q='filestateword', scope='text', limit=1)
        finally:
            with sqlite3.connect(_TEST_DB_FILE.name) as conn:
                file_state.clear(conn, [gone])
        assert [p['path'] for p in found['photos']] == [kept]

    def test_memories(self, edition_client, seeded):
        body = self._json(edition_client, '/api/memories', date='1902-06-01')
        paths = {p['path'] for year in body['years'] for p in year['photos']}
        assert {path for path in paths if path.startswith(self._COUNTS)} == {self._COUNTS + 'on_disk.jpg'}

    def test_cached_capsule_photos(self, edition_client, seeded, monkeypatch):
        """A capsule cached before its photo was trashed drops it when served."""
        import time
        on_disk, gone = self._COUNTS + 'on_disk.jpg', self._COUNTS + 'gone.jpg'
        capsule = {'id': 'filestate', 'type': 'golden', 'title': 'Best', 'title_key': '', 'title_params': {},
                   'subtitle': '', 'cover_photo_path': gone, 'photo_count': 2, 'icon': 'star',
                   'params': {'paths': [gone, on_disk]}}
        monkeypatch.setattr('api.routers.capsules._capsule_cache',
                            {('test', '', ''): {'data': [capsule], 'ts': time.time()}})

        body = self._json(edition_client, '/api/capsules/filestate/photos')

        assert [p['path'] for p in body['photos']] == [on_disk]
        assert body['capsule']['cover_photo_path'] == on_disk

    def test_shared_clause_used_by_map_search_and_memories(self, edition_client, seeded):
        from api.db_helpers import get_on_disk_visibility_clause
        vis_sql, vis_params = get_on_disk_visibility_clause(None)
        with sqlite3.connect(_TEST_DB_FILE.name) as conn:
            rows = conn.execute(f"SELECT path FROM photos WHERE path LIKE ? AND {vis_sql}",
                                [self._COUNTS + '%', *vis_params]).fetchall()
        assert rows == [(self._COUNTS + 'on_disk.jpg',)]

    @pytest.mark.parametrize('has_table', [True, False], ids=['file-state', 'released-schema'])
    def test_precomputed_stats_cache(self, tmp_path, has_table):
        from db.schema import init_database
        from db.stats_cache import refresh_stats_cache
        db = str(tmp_path / 'stats.db')
        init_database(db)
        with sqlite3.connect(db) as conn:
            conn.executemany(
                "INSERT INTO photos (path, filename, camera_model, lens_model, category, composition_pattern, "
                "f_stop, focal_length) VALUES (?, ?, 'Cam', 'Lens', 'cat', 'rule_of_thirds', 2.8, 50)",
                [('/a.jpg', 'a.jpg'), ('/b.jpg', 'b.jpg')])
            conn.executemany("INSERT INTO photo_tags (photo_path, tag) VALUES (?, 'tree')", [('/a.jpg',), ('/b.jpg',)])
            file_state.record(conn, [('/b.jpg', FileState.TRASHED, None)])
            if not has_table:
                conn.execute('DROP TABLE photo_file_state')
        stats = refresh_stats_cache(db, verbose=False)
        n = 1 if has_table else 2
        assert stats['total_photos'] == n
        for key, value in [('cameras', 'Cam'), ('lenses', 'Lens'), ('categories', 'cat'),
                           ('composition_patterns', 'rule_of_thirds'), ('apertures', 2.8),
                           ('focal_lengths', 50), ('tags', 'tree')]:
            assert stats[key] == [(value, n)], key


class TestReleasedSchemaWithoutTheTable:
    """A failed start-up migration leaves the server on a schema without ``photo_file_state``."""

    @pytest.fixture()
    def released(self, tmp_path, monkeypatch):
        rejected, frame = _make_file(tmp_path, 'rejected.jpg'), _make_file(tmp_path, 'frame.jpg')
        pano = {'sequence_kind': _PANORAMA, 'sequence_group_id': 1}
        db = _db(tmp_path, [(rejected, 1, {**pano, 'is_sequence_lead': 1}), (frame, 0, {**pano, 'is_sequence_lead': 0})])
        with sqlite3.connect(db) as conn:
            conn.execute('DROP TABLE photo_file_state')
        # Every connection and the process-wide table probe answer for this database.
        monkeypatch.setattr('api.database.DEFAULT_DB_PATH', db)
        monkeypatch.setattr('api.db_helpers._side_table_present', {})
        return rejected

    def test_cull_preview(self, edition_client, released):
        with (
            mock.patch(f'{_EXPORT_MODULE}.VIEWER_CONFIG', {'cull': {'allow_trash': True}}),
            mock.patch.dict('sys.modules', {'send2trash': mock.Mock()}),
        ):
            resp = edition_client.post('/api/cull/apply', json={'paths': [released], 'action': 'trash_rejects'})

        assert resp.status_code == 200, resp.text
        assert resp.json()['would_trash'] == [os.path.realpath(released)]
        assert resp.json()['sequence_siblings'] == 1

    def test_mark_missing_asks_for_the_upgrade(self, edition_client, released):
        resp = edition_client.post('/api/photos/mark_missing', json={'paths': [released]})

        assert resp.status_code == 412, resp.text
        assert 'database.py' in resp.json()['detail']


class TestClearingAndCascade:
    def _library(self, tmp_path):
        a, b = str(tmp_path / 'a.jpg'), str(tmp_path / 'b.jpg')
        db = _db(tmp_path, [(a, 1), (b, 1)])
        conn = sqlite3.connect(db)
        conn.execute('PRAGMA foreign_keys = ON')
        file_state.record(conn, [(a, FileState.TRASHED, None), (b, FileState.MISSING, None)])
        conn.commit()
        return conn, a, b

    def test_recording_drops_cached_counts_but_keeps_library_state(self, tmp_path):
        conn, a, _ = self._library(tmp_path)
        conn.executemany("INSERT OR REPLACE INTO stats_cache (key, value, updated_at) VALUES (?, '1', 0)",
                         [('cameras',), ('percentiles_snapshot',), ('auto_retrain_pending:u',)])
        file_state.record(conn, [(a, FileState.MISSING, None)])
        assert {r[0] for r in conn.execute('SELECT key FROM stats_cache')} == {
            'percentiles_snapshot', 'auto_retrain_pending:u'}

    def test_clear_drops_only_the_named_paths(self, tmp_path):
        conn, a, b = self._library(tmp_path)
        conn.executemany("INSERT INTO stats_cache (key, value, updated_at) VALUES (?, '1', 0)",
                         [('cameras',), ('auto_retrain_pending:u',)])
        assert file_state.clear(conn, [a, '/unrelated.jpg']) == 1
        assert [r[0] for r in conn.execute('SELECT photo_path FROM photo_file_state')] == [b]
        assert conn.execute('SELECT key FROM stats_cache').fetchall() == [('auto_retrain_pending:u',)]

    def test_deleting_the_photo_row_drops_its_state(self, tmp_path):
        conn, a, b = self._library(tmp_path)
        delete_photo_rows(conn, [a])
        assert [r[0] for r in conn.execute('SELECT photo_path FROM photo_file_state')] == [b]

    def test_culling_visibility_leaves_out_gone_photos(self, tmp_path):
        from api.routers.burst_culling import _culling_visibility_clause
        conn, a, b = self._library(tmp_path)
        c = str(tmp_path / 'c.jpg')
        conn.execute('INSERT INTO photos (path, filename) VALUES (?, ?)', (c, 'c.jpg'))
        with mock.patch('api.routers.burst_culling.get_visibility_clause', return_value=('1=1', [])):
            vis_sql, vis_params = _culling_visibility_clause(conn, 'test')
        assert [r[0] for r in conn.execute(f'SELECT path FROM photos WHERE {vis_sql}', vis_params)] == [c]

    def test_culling_visibility_on_a_released_schema_without_the_table(self, tmp_path, monkeypatch):
        from api.routers.burst_culling import _culling_visibility_clause
        from db.schema import init_database
        db = str(tmp_path / 'released.db')
        init_database(db)
        conn = sqlite3.connect(db)
        conn.execute('DROP TABLE photo_file_state')
        # The table probe is cached per process; start it cold so this connection answers it.
        monkeypatch.setattr('api.db_helpers._side_table_present', {})
        conn.execute("INSERT INTO photos (path, filename) VALUES ('/a.jpg', 'a.jpg')")
        with mock.patch('api.routers.burst_culling.get_visibility_clause', return_value=('1=1', [])):
            vis_sql, vis_params = _culling_visibility_clause(conn, 'test')
        assert [r[0] for r in conn.execute(f'SELECT path FROM photos WHERE {vis_sql}', vis_params)] == ['/a.jpg']


def test_relink_clears_the_state_of_a_moved_photo(tmp_path):
    from PIL import Image
    root = tmp_path.resolve()
    (root / 'before').mkdir()
    (root / 'after').mkdir()
    old, new = str(root / 'before' / 'a.jpg'), str(root / 'after' / 'a.jpg')
    Image.new('RGB', (40, 30), 'blue').save(new)
    db = str(root / 'library.db')
    from db.schema import init_database
    init_database(db)
    with sqlite3.connect(db) as conn:
        conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('INSERT INTO photos(path,filename,image_width,image_height) VALUES (?,?,40,30)', (old, 'a.jpg'))
        file_state.record(conn, [(old, FileState.MOVED, new)])
    config = {'viewer': {'scan_directories': [str(root)]}, 'users': {}}
    plan = relink.preview_relinks(db, [{'old': old, 'new': new}], config, None)

    relink.apply_relinks(db, plan, config, acknowledge_plan=plan['plan_id'], acknowledge_unverified_identity=True)

    assert _states(db) == {}


@pytest.mark.parametrize('dry_run', [False, True], ids=['scan', 'dry-run'])
def test_a_scan_clears_the_state_of_files_it_finds_again(tmp_path, dry_run):
    import facet

    found, still_gone = str(tmp_path / 'found.jpg'), str(tmp_path / 'still_gone.jpg')
    db = _db(tmp_path, [(found, 1), (still_gone, 1)])
    with sqlite3.connect(db) as conn:
        file_state.record(conn, [(found, FileState.TRASHED, None), (still_gone, FileState.MISSING, None)])

    facet._clear_found_file_state(db, iter([found]), dry_run)

    assert set(_states(db)) == ({found, still_gone} if dry_run else {still_gone})


@pytest.mark.parametrize('dry_run', [False, True], ids=['scan', 'dry-run'])
def test_the_scan_pipeline_clears_the_state_of_the_resolved_files_it_walked(tmp_path, monkeypatch, dry_run):
    """The walk goes through a symlinked root; the clear must get the stored (resolved) path and the run's dry_run.

    The recorder stops the pipeline there, so nothing past the walk runs.
    """
    import cli_args
    import facet
    import plugins
    import processing.scorer
    from config import ScoringConfig
    from PIL import Image

    real = tmp_path / 'real'
    real.mkdir()
    Image.new('RGB', (8, 8), 'blue').save(real / 'a.jpg')
    (tmp_path / 'link').symlink_to(real, target_is_directory=True)
    config_path = tmp_path / 'scoring_config.json'
    config_path.write_text('{}', encoding='utf-8')
    db = str(tmp_path / 'library.db')

    class _Stop(Exception):
        pass

    class _Scorer:
        def __init__(self, db_path, config_path, multi_pass):
            self.db_path, self.config = db_path, ScoringConfig(config_path, validate=False)

        def filter_unscanned_paths(self, paths):
            return set(paths)

    calls = []

    def record(db_path, found_paths, dry_run):
        calls.append((db_path, list(found_paths), dry_run))
        raise _Stop

    monkeypatch.setattr(processing.scorer, 'Facet', _Scorer)
    monkeypatch.setattr(plugins, 'init_global_plugin_manager', lambda config: None)
    monkeypatch.setattr(facet, '_clear_found_file_state', record)
    args = cli_args.build_parser().parse_args([str(tmp_path / 'link'), '--db', db, '--config', str(config_path)])
    args.dry_run = dry_run

    with pytest.raises(_Stop):
        facet._run_scan_pipeline(args, None, None)

    assert calls == [(db, [str((real / 'a.jpg').resolve())], dry_run)]
