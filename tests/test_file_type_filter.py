"""File-type and Has-RAW-companion gallery filters (utils/file_types.py).

* the SQL for each file type, and that the four types partition the library;
* ``raw_companion``: yes / no, with NULL (unknown) matching neither;
* the companion recorded at scan time, on a save, and by the backfill;
* a smart album holding both filters round-trips through ``/api/albums/{id}/photos``.
"""

import json
import os
import sqlite3
from types import SimpleNamespace
from unittest import mock

import pytest

from utils.file_types import (
    BACKFILL_SELECT, FILE_TYPES, backfill_raw_companions, file_type_clause, find_raw_companions,
    parse_file_types, raw_companion_clause, record_raw_companions,
)

PREFIX = '/ftype-filter/'
# name -> raw_companion; the extension decides the file type.
ROWS = {
    'a.jpg': 'A.ARW',      # JPEG with a RAW beside it
    'b.JPG': '',           # JPEG, checked, no RAW
    'c.jpeg': None,        # JPEG never checked (unknown)
    'd.heic': 'D.CR3',     # HEIF with a RAW
    'e.HIF': '',           # HEIF without
    'f.ARW': None,         # RAW on its own row (no JPEG beside it)
    'g.dng': None,         # RAW
    'h.png': None,         # other
    'i.tif': None,         # other
}
EXPECTED_TYPE = {
    'a.jpg': 'jpeg', 'b.JPG': 'jpeg', 'c.jpeg': 'jpeg', 'd.heic': 'heif', 'e.HIF': 'heif',
    'f.ARW': 'raw', 'g.dng': 'raw', 'h.png': 'other', 'i.tif': 'other',
}


@pytest.fixture
def ftype_photos(seed_photos_prefix):
    seed_photos_prefix(PREFIX, [
        dict(path=PREFIX + name, filename=name, aggregate=7.0, raw_companion=companion)
        for name, companion in ROWS.items()
    ])
    return PREFIX


def _names(client, **params):
    response = client.get('/api/photos', params={'path_prefix': PREFIX, 'per_page': 100, **params})
    assert response.status_code == 200, response.text
    data = response.json()
    names = {p['path'][len(PREFIX):] for p in data['photos']}
    assert data['total'] == len(names)
    return names


# --- pure helpers ----------------------------------------------------------- #

def test_parse_file_types_canonical_order_and_unknown_tokens_dropped():
    assert parse_file_types('raw, JPEG,bogus') == ['jpeg', 'raw']
    assert parse_file_types('') == []
    assert parse_file_types('bogus') == []


def test_clauses_for_nothing_are_none():
    assert file_type_clause([]) == (None, [])
    assert raw_companion_clause('') == (None, [])
    assert raw_companion_clause('maybe') == (None, [])


def test_file_type_sql_partitions_paths_in_sqlite():
    """Every path matches exactly one type, case-insensitively, through the real SQL."""
    conn = sqlite3.connect(':memory:')
    conn.execute('CREATE TABLE photos (path TEXT PRIMARY KEY)')
    conn.executemany('INSERT INTO photos VALUES (?)', [(PREFIX + n,) for n in EXPECTED_TYPE])
    seen = {}
    for t in FILE_TYPES:
        sql, params = file_type_clause([t])
        for (path,) in conn.execute(f'SELECT path FROM photos WHERE {sql}', params):
            assert path not in seen, f'{path} matched {seen.get(path)} and {t}'
            seen[path] = t
    assert {p[len(PREFIX):]: t for p, t in seen.items()} == EXPECTED_TYPE


# --- the gallery endpoint ----------------------------------------------------- #

@pytest.mark.parametrize('value,expected', [
    ('jpeg', {'a.jpg', 'b.JPG', 'c.jpeg'}),
    ('raw', {'f.ARW', 'g.dng'}),
    ('heif', {'d.heic', 'e.HIF'}),
    ('other', {'h.png', 'i.tif'}),
    ('jpeg,raw', {'a.jpg', 'b.JPG', 'c.jpeg', 'f.ARW', 'g.dng'}),
])
def test_gallery_file_type_filter(anonymous_client, ftype_photos, value, expected):
    assert _names(anonymous_client, file_type=value) == expected


def test_gallery_unknown_file_type_is_ignored(anonymous_client, ftype_photos):
    assert _names(anonymous_client, file_type='bogus') == set(ROWS)


def test_gallery_raw_companion_yes_no_and_null_is_neither(anonymous_client, ftype_photos):
    assert _names(anonymous_client, raw_companion='yes') == {'a.jpg', 'd.heic'}
    assert _names(anonymous_client, raw_companion='no') == {'b.JPG', 'e.HIF'}
    assert _names(anonymous_client, raw_companion='yes', file_type='jpeg') == {'a.jpg'}
    # c.jpeg was never checked: it is in neither answer.
    assert 'c.jpeg' not in _names(anonymous_client, raw_companion='yes') | _names(anonymous_client, raw_companion='no')


def test_photo_payload_carries_raw_companion(anonymous_client, ftype_photos):
    response = anonymous_client.get('/api/photos', params={'path_prefix': PREFIX, 'per_page': 100})
    by_name = {p['path'][len(PREFIX):]: p for p in response.json()['photos']}
    assert by_name['a.jpg']['raw_companion'] == 'A.ARW'
    assert by_name['b.JPG']['raw_companion'] == ''
    assert by_name['c.jpeg']['raw_companion'] is None


def test_several_accounts_get_the_presence_and_not_the_name(regular_client, ftype_photos, monkeypatch):
    from api import db_helpers

    monkeypatch.setattr(db_helpers, 'is_multi_user_enabled', lambda: True)
    monkeypatch.setattr(db_helpers, 'get_user_directories', lambda user_id: [PREFIX.rstrip('/')])
    assert _names(regular_client, raw_companion='yes') == {'a.jpg', 'd.heic'}
    response = regular_client.get('/api/photos', params={'path_prefix': PREFIX, 'per_page': 100})
    companions = {p['path'][len(PREFIX):]: p.get('raw_companion') for p in response.json()['photos']}
    assert companions == {name: 'yes' if value else value for name, value in ROWS.items()}
    assert 'A.ARW' not in response.text
    single = regular_client.get('/api/photo', params={'path': PREFIX + 'a.jpg'})
    assert single.status_code == 200 and single.json()['raw_companion'] == 'yes'


def test_smart_album_round_trip(edition_client, ftype_photos):
    """The JSON the client stores (`smartAlbumFilterJson`) narrows the album the same way."""
    stored = {'path_prefix': PREFIX, 'file_type': 'jpeg,heif', 'raw_companion': 'yes'}
    created = edition_client.post('/api/albums', json={
        'name': 'ftype-smart', 'is_smart': True, 'smart_filter_json': json.dumps(stored)})
    assert created.status_code == 200, created.text
    album_id = created.json()['id']
    try:
        response = edition_client.get(f'/api/albums/{album_id}/photos', params={'per_page': 100})
        assert response.status_code == 200, response.text
        names = {p['path'][len(PREFIX):] for p in response.json()['photos']}
        assert names == {'a.jpg', 'd.heic'}
        assert json.loads(edition_client.get(f'/api/albums/{album_id}').json()['smart_filter_json']) == stored
    finally:
        edition_client.delete(f'/api/albums/{album_id}')


# --- recording the companion ---------------------------------------------------- #

def _touch(folder, *names):
    for name in names:
        (folder / name).write_bytes(b'x')


def test_find_raw_companions_lists_each_folder(tmp_path):
    _touch(tmp_path, 'DSC07625.JPG', 'DSC07625.ARW', 'DSC07630.JPG', 'pano.heic', 'PANO.dng',
           'solo.ARW', 'x.png')
    paths = [str(tmp_path / n) for n in ('DSC07625.JPG', 'DSC07630.JPG', 'pano.heic', 'solo.ARW', 'x.png')]
    with mock.patch('utils.file_types.os.scandir', wraps=os.scandir) as scandir:
        result = find_raw_companions(paths)
    assert scandir.call_count == 1
    assert result == {
        str(tmp_path / 'DSC07625.JPG'): 'DSC07625.ARW',
        str(tmp_path / 'DSC07630.JPG'): '',
        str(tmp_path / 'pano.heic'): 'PANO.dng',
    }


class _Entry:
    """A directory entry whose type cannot be read."""

    def __init__(self, name):
        self.name = name

    def is_file(self):
        raise PermissionError(self.name)


def test_a_folder_named_like_a_raw_is_no_companion(tmp_path):
    _touch(tmp_path, 'a.jpg', 'b.jpg', 'b.DNG')
    (tmp_path / 'a.ARW').mkdir()
    (tmp_path / 'b.ARW').mkdir()
    a, b = str(tmp_path / 'a.jpg'), str(tmp_path / 'b.jpg')
    assert find_raw_companions([a, b]) == {a: '', b: 'b.DNG'}


def test_a_raw_of_unreadable_type_is_unknown_unless_another_raw_is_sure(tmp_path):
    _touch(tmp_path, 'a.jpg', 'b.jpg', 'b.DNG', 'c.jpg')
    with os.scandir(tmp_path) as entries:
        listing = mock.MagicMock()
        listing.__enter__.return_value = [*entries, _Entry('a.ARW'), _Entry('b.ARW'), _Entry('c.txt')]
    paths = {name: str(tmp_path / name) for name in ('a.jpg', 'b.jpg', 'c.jpg')}
    with mock.patch('utils.file_types.os.scandir', return_value=listing):
        result = find_raw_companions(paths.values())
    assert result == {paths['a.jpg']: None, paths['b.jpg']: 'b.DNG', paths['c.jpg']: ''}


def test_unlistable_folder_is_unknown_never_none_found(tmp_path):
    missing = tmp_path / 'offline-share' / 'a.jpg'
    assert find_raw_companions([str(missing)]) == {str(missing): None}


def _db(tmp_path, names, companion=None):
    from db.schema import init_database
    db_path = str(tmp_path / 'lib.db')
    init_database(db_path)
    conn = sqlite3.connect(db_path)
    conn.executemany('INSERT INTO photos (path, filename, raw_companion) VALUES (?, ?, ?)',
                     [(str(tmp_path / n), n, companion) for n in names])
    conn.commit()
    conn.close()
    return db_path


def _stored(db_path):
    conn = sqlite3.connect(db_path)
    try:
        return {os.path.basename(p): v for p, v in conn.execute('SELECT path, raw_companion FROM photos')}
    finally:
        conn.close()


def test_record_never_writes_unknown_over_known(tmp_path):
    db_path = _db(tmp_path, ['a.jpg'], companion='A.ARW')
    conn = sqlite3.connect(db_path)
    assert record_raw_companions(conn, {str(tmp_path / 'a.jpg'): None}) == 0
    assert record_raw_companions(conn, {str(tmp_path / 'a.jpg'): 'A.ARW'}) == 0  # unchanged: no write
    assert record_raw_companions(conn, {str(tmp_path / 'a.jpg'): ''}) == 1
    conn.commit()
    conn.close()
    assert _stored(db_path) == {'a.jpg': ''}


def test_backfill_fills_and_is_idempotent(tmp_path):
    _touch(tmp_path, 'DSC1.JPG', 'DSC1.ARW', 'DSC2.JPG', 'DSC3.ARW')
    db_path = _db(tmp_path, ['DSC1.JPG', 'DSC2.JPG', 'DSC3.ARW'])
    counts = backfill_raw_companions(db_path, verbose=False)
    assert counts == {'checked': 2, 'with_raw': 1, 'without_raw': 1, 'unknown': 0, 'updated': 2}
    assert _stored(db_path) == {'DSC1.JPG': 'DSC1.ARW', 'DSC2.JPG': '', 'DSC3.ARW': None}
    assert backfill_raw_companions(db_path, verbose=False)['updated'] == 0
    # A RAW deleted from disk is picked up by the next run.
    (tmp_path / 'DSC1.ARW').unlink()
    assert backfill_raw_companions(db_path, verbose=False)['updated'] == 1
    assert _stored(db_path)['DSC1.JPG'] == ''


def test_backfill_lists_a_folder_once_and_still_writes_in_batches(tmp_path):
    folders = [tmp_path / 'big', tmp_path / 'small', tmp_path / 'tiny']
    names = []
    for folder, count in zip(folders, (5, 2, 1)):
        folder.mkdir()
        photos = [f'{folder.name}{i}.jpg' for i in range(count)]
        _touch(folder, *photos, f'{folder.name}0.arw')
        names += [os.path.join(folder.name, photo) for photo in photos]
    db_path = _db(tmp_path, names[::2] + names[1::2])
    with mock.patch('utils.file_types.os.scandir', wraps=os.scandir) as scandir, \
            mock.patch('utils.file_types.record_raw_companions', wraps=record_raw_companions) as record:
        counts = backfill_raw_companions(db_path, batch_size=2, verbose=False)
    assert sorted(call.args[0] for call in scandir.call_args_list) == [str(folder) for folder in folders]
    assert [len(call.args[1]) for call in record.call_args_list] == [2, 2, 2, 2]
    assert counts == {'checked': 8, 'with_raw': 3, 'without_raw': 5, 'unknown': 0, 'updated': 8}
    assert _stored(db_path)['big0.jpg'] == 'big0.arw' and _stored(db_path)['big4.jpg'] == ''


def test_backfill_path_prefix_is_literal(tmp_path):
    for name in ('a', 'archive'):
        (tmp_path / name).mkdir()
        _touch(tmp_path / name, f'{name}.jpg')
    db_path = _db(tmp_path, [os.path.join('a', 'a.jpg'), os.path.join('archive', 'archive.jpg')])
    folder = str(tmp_path / 'a')
    assert backfill_raw_companions(db_path, path_prefix=folder, verbose=False)['checked'] == 2
    assert backfill_raw_companions(db_path, path_prefix=folder + os.sep, verbose=False)['checked'] == 1


def test_backfill_path_prefix_limits_the_rows(tmp_path):
    (tmp_path / 'one').mkdir()
    (tmp_path / 'two').mkdir()
    _touch(tmp_path / 'one', 'a.jpg', 'a.nef')
    _touch(tmp_path / 'two', 'b.jpg', 'b.nef')
    db_path = _db(tmp_path, [os.path.join('one', 'a.jpg'), os.path.join('two', 'b.jpg')])
    counts = backfill_raw_companions(db_path, path_prefix=str(tmp_path / 'one'), verbose=False)
    assert counts['checked'] == 1
    assert _stored(db_path) == {'a.jpg': 'a.nef', 'b.jpg': None}


def test_backfill_read_is_covered_by_the_primary_key_index(tmp_path):
    """The one library-wide read never walks the BLOB columns (CLAUDE.md covering-index rule)."""
    db_path = _db(tmp_path, [])
    conn = sqlite3.connect(db_path)
    plan = ' '.join(row[-1] for row in conn.execute('EXPLAIN QUERY PLAN ' + BACKFILL_SELECT))
    conn.close()
    assert 'COVERING INDEX' in plan, plan


def test_scan_records_existing_rows_and_returns_hints_for_the_save(tmp_path):
    import facet
    _touch(tmp_path, 'DSC1.JPG', 'DSC1.ARW', 'DSC2.JPG')
    db_path = _db(tmp_path, ['DSC1.JPG'])  # DSC2 is new: no row yet
    files = [tmp_path / 'DSC1.JPG', tmp_path / 'DSC1.ARW', tmp_path / 'DSC2.JPG']
    hints = facet._record_scan_raw_companions(files, str, SimpleNamespace(dry_run=False, db=db_path))
    assert _stored(db_path) == {'DSC1.JPG': 'DSC1.ARW'}
    assert hints == {str(tmp_path / 'DSC1.JPG'): 'DSC1.ARW', str(tmp_path / 'DSC2.JPG'): ''}


def test_scan_dry_run_records_nothing(tmp_path):
    import facet
    _touch(tmp_path, 'DSC1.JPG', 'DSC1.ARW')
    db_path = _db(tmp_path, ['DSC1.JPG'])
    assert facet._record_scan_raw_companions(
        [tmp_path / 'DSC1.JPG'], str, SimpleNamespace(dry_run=True, db=db_path)) == {}
    assert _stored(db_path) == {'DSC1.JPG': None}


def test_save_photos_batch_writes_the_companion(tmp_path):
    """A new row is inserted with its value; a rescan rewrites it when the disk changed."""
    from tests import thumbnail_inputs as ti
    _touch(tmp_path, 'DSC1.JPG', 'DSC1.ARW')
    db_path = str(tmp_path / 'scan.db')
    facet = ti.make_facet(db_path)
    path = str(tmp_path / 'DSC1.JPG')

    def save():
        res = ti.base_result(path)
        res['path'] = path
        res['thumbnail'] = b'\xff\xd8thumb'
        with mock.patch('processing.scorer.get_plugin_manager', return_value=None, create=True):
            facet.save_photos_batch([res])

    save()
    assert _stored(db_path) == {'DSC1.JPG': 'DSC1.ARW'}
    # The folder cannot be listed during this save: the known answer stays.
    with mock.patch('utils.file_types.os.scandir', side_effect=PermissionError):
        save()
    assert _stored(db_path) == {'DSC1.JPG': 'DSC1.ARW'}
    (tmp_path / 'DSC1.ARW').unlink()
    save()
    assert _stored(db_path) == {'DSC1.JPG': ''}
    with mock.patch('utils.file_types.os.scandir', side_effect=PermissionError):
        save()
    assert _stored(db_path) == {'DSC1.JPG': ''}
