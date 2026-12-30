"""A photo made from other photos: linking it, scanning the new file, and reading the links."""

import os
import sqlite3

import pytest
from PIL import Image

from api.routers import made_from as made_from_router
from api.routers import scan as scan_router
from tests.conftest import _TEST_DB_FILE

URL = '/api/photo/made_from'


def _db():
    return sqlite3.connect(_TEST_DB_FILE.name)


@pytest.fixture()
def library(tmp_path, seed_photos_prefix, monkeypatch):
    """Four scanned frames in a real folder, the merged file an add-on just saved beside them, and a recorded scan call."""
    folder = tmp_path / 'library'
    folder.mkdir()
    prefix = str(folder) + os.sep
    frames = [f'{prefix}IMG_{number}.JPG' for number in range(1, 5)]
    seed_photos_prefix(prefix, [
        {'path': path, 'filename': os.path.basename(path), 'aggregate': 6.0, 'category': 'default',
         'date_taken': f'2026:02:01 10:00:0{second}', 'preview_revision': f'rev{second}'}
        for second, path in zip([3, 2, 1, 4], frames)])
    merged = f'{prefix}IMG_1_pano.jpg'
    Image.new('RGB', (16, 12)).save(merged, 'JPEG')
    scans = []
    monkeypatch.setattr(made_from_router, 'start_file_scan', lambda user, paths: scans.append(paths))
    yield {'folder': folder, 'prefix': prefix, 'frames': frames, 'merged': merged, 'scans': scans}
    with _db() as conn:
        for table, column in (('photo_made_from', 'photo_path'), ('photo_ai_edits', 'edit_path'),
                              ('photo_file_state', 'photo_path')):
            conn.execute(f'DELETE FROM {table} WHERE {column} LIKE ?', (prefix + '%',))


def _link(client, sources, name='IMG_1_pano.jpg', **extra):
    return client.post(URL, json={'sources': sources, 'name': name, **extra})


def _links(library):
    with _db() as conn:
        return {tuple(row) for row in conn.execute(
            'SELECT photo_path, source_path FROM photo_made_from WHERE photo_path LIKE ?', (library['prefix'] + '%',))}


def _add_photo(path, **values):
    row = {'path': path, 'filename': os.path.basename(path), 'aggregate': 5.0, 'category': 'default',
           'date_taken': '2026:02:01 10:00:09', **values}
    with _db() as conn:
        conn.execute(f"INSERT INTO photos ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))


def test_a_new_file_is_linked_and_only_it_is_scanned(edition_client, library):
    answer = _link(edition_client, library['frames'][:3])
    assert answer.status_code == 200, answer.text
    assert answer.json() == {'path': library['merged'], 'in_library': False,
                             'scan': {'started': True, 'detail': None, 'busy': False}}
    assert _links(library) == {(library['merged'], frame) for frame in library['frames'][:3]}
    assert library['scans'] == [[library['merged']]]


@pytest.mark.parametrize(('running', 'job', 'detail'), [
    (True, None, 'A scan is already running'), (False, 'Another job holds the library', 'Another job holds the library')])
def test_the_same_call_again_tries_the_scan_again_and_changes_nothing(
        edition_client, library, monkeypatch, running, job, detail):
    monkeypatch.setattr(made_from_router, 'start_file_scan', scan_router.start_file_scan)
    monkeypatch.setattr(scan_router, 'scan_feature_refusal', lambda user: None)
    monkeypatch.setattr(scan_router, 'scan_access_refusal', lambda *_: None)
    monkeypatch.setitem(scan_router._scan_state, 'running', running)
    monkeypatch.setattr(scan_router, '_library_job_conflict_detail', lambda: job)
    first = _link(edition_client, library['frames'])
    assert first.json()['scan'] == {'started': False, 'detail': detail, 'busy': True}
    links = _links(library)
    monkeypatch.setattr(made_from_router, 'start_file_scan', lambda user, paths: None)
    assert _link(edition_client, library['frames']).json()['scan']['started'] is True
    assert _links(library) == links and len(links) == 4


def test_a_photo_the_library_holds_is_linked_without_a_scan(edition_client, library):
    _add_photo(library['merged'])
    answer = _link(edition_client, library['frames']).json()
    assert (answer['in_library'], answer['scan']['started']) == (True, False)
    assert library['scans'] == [] and len(_links(library)) == 4


GROUP = 990_001  # no other test of the shared database uses it


def _group(paths, **values):
    """Put photos in one burst, one duplicate group and one bracket, as a scan before the link does. The last one leads."""
    with _db() as conn:
        conn.executemany(
            "UPDATE photos SET phash = 'ffff0000ffff0000', burst_group_id = ?, is_burst_lead = ?, duplicate_group_id = ?, "
            "is_duplicate_lead = ?, sequence_kind = 'bracket', sequence_group_id = ?, sequence_ev_offset = ? WHERE path = ?",
            [(GROUP, path == paths[-1], GROUP, path == paths[-1], GROUP, len(paths) - 1.0 - number, path)
             for number, path in enumerate(paths)])


def _state(*paths):
    with _db() as conn:
        rows = {row[0]: row[1:] for row in conn.execute(
            'SELECT path, burst_group_id, is_burst_lead, duplicate_group_id, is_duplicate_lead, sequence_kind, '
            f"sequence_group_id, sequence_ev_offset FROM photos WHERE path IN ({','.join('?' * len(paths))})", paths)}
    return [rows[path] for path in paths]


def test_a_photo_scanned_before_the_link_leaves_the_groups_of_its_sources(edition_client, library):
    """Until then it is hidden as a copy, or it hides them, and the next grouping pass can be weeks away."""
    frames, merged = library['frames'][:3], library['merged']
    _add_photo(merged)
    _group([*frames, merged])
    assert _link(edition_client, frames).json()['in_library'] is True
    assert _state(merged) == [(None, 1, None, 0, None, None, None)]
    state = _state(*frames)
    assert {row[0] for row in state} == {row[2] for row in state} == {row[5] for row in state} == {GROUP}
    assert sorted(row[1] for row in state) == sorted(row[3] for row in state) == [0, 0, 1]
    assert sorted(row[6] for row in state) == [0, 2, 3]


def test_the_ai_edits_of_a_photo_scanned_before_the_link_come_with_it(edition_client, library):
    frames, merged = library['frames'][:3], library['merged']
    edit = library['prefix'] + 'IMG_1_pano_agy_1.jpg'
    _add_photo(merged)
    _add_photo(edit, aggregate=9.0)
    with _db() as conn:
        conn.execute("INSERT INTO photo_ai_edits (edit_path, source_path, tool, revision) VALUES (?, ?, 'x', 1)", (edit, merged))
    _group([*frames, merged, edit])
    _link(edition_client, frames)
    own, theirs = _state(merged, edit), _state(*frames)
    assert own[0][0] == own[1][0] not in (None, GROUP)
    assert [row[1:] for row in own] == [(0, None, 0, None, None, None), (1, None, 0, None, None, None)]
    assert sorted(row[1] for row in theirs) == [0, 0, 1]
    _link(edition_client, frames)
    assert _state(merged, edit) == own


def test_a_set_the_photo_was_put_in_by_hand_keeps_it(edition_client, library):
    frames, merged = library['frames'][:3], library['merged']
    _add_photo(merged)
    _group([merged, *frames])
    with _db() as conn:
        conn.execute("INSERT INTO photo_sequence_overrides (photo_path, sequence_kind) VALUES (?, 'bracket')", (merged,))
    _link(edition_client, frames)
    assert _state(merged) == [(None, 1, None, 0, 'bracket', GROUP, 3)]


@pytest.mark.parametrize('kind', ['bracket', 'panorama'])
def test_a_set_made_by_hand_keeps_the_photo_that_stands_for_it(edition_client, library, kind):
    """Only the burst and the duplicate group get another lead: two base exposures would show the set twice."""
    frames, merged = library['frames'][:3], library['merged']
    _add_photo(merged)
    _group([*frames, merged])
    with _db() as conn:
        conn.executemany('INSERT INTO photo_sequence_overrides (photo_path, sequence_kind) VALUES (?, ?)',
                         [(path, kind) for path in [*frames, merged]])
        if kind == 'panorama':
            conn.executemany("UPDATE photos SET sequence_kind = 'panorama', sequence_ev_offset = NULL, is_sequence_lead = ? "
                             'WHERE path = ?', [(path == merged, path) for path in [*frames, merged]])
        stands_for_it = 'sequence_ev_offset = 0' if kind == 'bracket' else 'is_sequence_lead = 1'
    _link(edition_client, frames)
    with _db() as conn:
        assert conn.execute(f'SELECT path FROM photos WHERE sequence_kind = ? AND sequence_group_id = ? AND {stands_for_it}',
                            (kind, GROUP)).fetchall() == [(merged,)]
    assert sorted(row[1] for row in _state(*frames)) == [0, 0, 1]


def test_another_photo_under_the_name_of_a_deleted_one_does_not_keep_its_links(edition_client, library):
    frames, merged = library['frames'], library['merged']
    _link(edition_client, frames)
    _add_photo(merged)
    with _db() as conn:
        conn.execute("INSERT INTO photo_file_state (photo_path, state) VALUES (?, 'trashed')", (merged,))
        conn.execute("UPDATE photo_made_from SET created_at = datetime('now', '-1 day') WHERE photo_path = ?", (merged,))
    _link(edition_client, frames[:2])
    _link(edition_client, [frames[0], frames[2]])
    assert _links(library) == {(merged, path) for path in frames[:3]}


def test_a_photo_marked_gone_is_scanned_again(edition_client, library):
    _add_photo(library['merged'])
    with _db() as conn:
        conn.execute("INSERT INTO photo_file_state (photo_path, state) VALUES (?, 'trashed')", (library['merged'],))
    assert _link(edition_client, library['frames']).json()['in_library'] is False
    assert library['scans'] == [[library['merged']]]


def test_a_file_facet_cannot_reach_is_linked_but_not_scanned(edition_client, library, monkeypatch):
    os.remove(library['merged'])
    answer = _link(edition_client, library['frames']).json()
    assert answer['scan']['started'] is False and 'does not find the file' in answer['scan']['detail']
    assert answer['scan']['busy'] is False
    monkeypatch.setattr(made_from_router, '_is_path_mapped', lambda path: True)
    answer = _link(edition_client, library['frames']).json()
    assert answer['scan']['started'] is False and 'path_mapping' in answer['scan']['detail']
    assert library['scans'] == [] and len(_links(library)) == 4


def test_more_sources_are_added_by_a_second_call(edition_client, library):
    first, *others = library['frames']
    _link(edition_client, [first, others[0]])
    _link(edition_client, [first, *others[1:]])
    assert len(_links(library)) == 4


def test_remove_takes_only_the_named_links_away_and_starts_no_scan(edition_client, library):
    _link(edition_client, library['frames'])
    library['scans'].clear()
    answer = _link(edition_client, library['frames'][:2], remove=True)
    assert answer.status_code == 200 and answer.json()['scan']['started'] is False
    assert _links(library) == {(library['merged'], frame) for frame in library['frames'][2:]}
    assert library['scans'] == []


@pytest.mark.parametrize('name', [
    '../IMG_9.jpg', 'sub/IMG_9.jpg', 'sub\\IMG_9.jpg', '..', '.', 'IMG_9', 'IMG_9.txt', 'IMG_9.jpg ', 'IMG\n9.jpg',
    '\x00.jpg', 'IMG_2.JPG',
])
def test_a_name_that_is_not_a_new_photo_file_is_refused(edition_client, library, name):
    assert _link(edition_client, library['frames'], name=name).status_code == 422
    assert not _links(library) and library['scans'] == []


@pytest.mark.parametrize('name', ['pano:1.jpg', 'CON?.jpg', 'img_1.jpg', 'a|b.jpg'])
def test_a_windows_library_refuses_what_windows_cannot_name(edition_client, seed_photos_prefix, name):
    source = 'Z:\\made-from\\IMG_1.JPG'
    seed_photos_prefix('Z:\\made-from\\', [{'path': source, 'filename': 'IMG_1.JPG', 'aggregate': 6.0}])
    assert _link(edition_client, [source], name=name).status_code == 422


def test_a_windows_library_keeps_its_own_kind_of_path(edition_client, seed_photos_prefix):
    source = 'Z:\\made-from\\IMG_1.JPG'
    seed_photos_prefix('Z:\\made-from\\', [{'path': source, 'filename': 'IMG_1.JPG', 'aggregate': 6.0}])
    answer = _link(edition_client, [source], name='IMG_1_pano.jpg').json()
    assert answer['path'] == 'Z:\\made-from\\IMG_1_pano.jpg' and answer['scan']['started'] is False


def test_an_unknown_source_refuses_the_whole_call(edition_client, library):
    assert _link(edition_client, [*library['frames'], library['prefix'] + 'nope.jpg']).status_code == 404
    assert not _links(library) and library['scans'] == []


def test_an_ai_edit_is_not_a_photo_made_from_others(edition_client, library):
    with _db() as conn:
        conn.execute("INSERT INTO photo_ai_edits (edit_path, source_path, tool, revision) VALUES (?, ?, 'test', 1)",
                     (library['merged'], library['frames'][0]))
    assert _link(edition_client, library['frames']).status_code == 409
    assert not _links(library)


def test_a_photo_is_never_made_from_what_was_made_from_it(edition_client, library):
    _add_photo(library['merged'])
    assert _link(edition_client, library['frames']).status_code == 200
    assert _link(edition_client, [library['merged']], name='IMG_1.JPG').status_code == 409


def test_a_frame_of_another_set_is_refused_and_one_of_the_same_set_is_not(edition_client, library):
    _add_photo(library['merged'], sequence_kind='bracket', sequence_group_id=901)
    assert _link(edition_client, library['frames']).status_code == 409
    with _db() as conn:
        conn.execute("UPDATE photos SET sequence_kind = 'panorama', sequence_group_id = 901 WHERE path = ?",
                     (library['frames'][0],))
    assert _link(edition_client, library['frames']).status_code == 409, 'the same number, another kind'
    with _db() as conn:
        conn.execute("UPDATE photos SET sequence_kind = 'bracket' WHERE path = ?", (library['frames'][0],))
    assert _link(edition_client, library['frames']).status_code == 200


def test_reading_and_linking_need_an_account(client, regular_client, library):
    assert _link(regular_client, library['frames']).status_code in (401, 403)
    assert not _links(library)


def _read(client, path):
    answer = client.get(URL, params={'path': path})
    assert answer.status_code == 200, answer.text
    body = answer.json()
    return [photo['path'] for photo in body['made_from']], [photo['path'] for photo in body['used_in']]


def test_both_sides_show_only_photos_that_are_scanned_and_on_disk(edition_client, library):
    first, second, third, fourth = library['frames']
    _link(edition_client, library['frames'])
    assert _read(edition_client, library['merged']) == ([], []), 'not scanned yet'
    assert _read(edition_client, first) == ([], [])
    _add_photo(library['merged'])
    with _db() as conn:
        conn.execute("INSERT INTO photo_file_state (photo_path, state) VALUES (?, 'trashed')", (second,))
    assert _read(edition_client, library['merged']) == ([third, first, fourth], [])
    assert _read(edition_client, first) == ([], [library['merged']])
    assert _read(edition_client, second) == ([], [])
    answer = edition_client.get(URL, params={'path': library['merged']}).json()
    assert answer['made_from'][0].keys() == {'path', 'preview_revision'}


def test_another_accounts_folders_stay_hidden(edition_client, library, monkeypatch):
    _link(edition_client, library['frames'])
    _add_photo(library['merged'])
    hidden = library['frames'][0]
    monkeypatch.setattr(made_from_router, 'get_on_disk_visibility_clause',
                        lambda user_id: ('photos.path != ?', [hidden]))
    assert _read(edition_client, library['merged'])[0] == [library['frames'][2], library['frames'][1], library['frames'][3]]
    assert _read(edition_client, hidden) == ([], [])


def test_the_link_follows_a_moved_photo_and_goes_with_a_deleted_one(edition_client, library):
    _link(edition_client, library['frames'])
    _add_photo(library['merged'])
    moved, renamed = library['prefix'] + 'moved.jpg', library['prefix'] + 'renamed.JPG'
    with _db() as conn:
        conn.execute('PRAGMA foreign_keys = ON')
        conn.execute('UPDATE photos SET path = ? WHERE path = ?', (moved, library['merged']))
        conn.execute('UPDATE photos SET path = ? WHERE path = ?', (renamed, library['frames'][0]))
        conn.execute('DELETE FROM photos WHERE path = ?', (library['frames'][1],))
    assert _links(library) == {(moved, renamed), (moved, library['frames'][2]), (moved, library['frames'][3])}
    with _db() as conn:
        conn.execute('DELETE FROM photos WHERE path = ?', (moved,))
    assert not _links(library)
