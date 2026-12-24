"""File-type and Has-RAW-companion gallery filters (utils/file_types.py).

* the SQL for each file type, and that the four types partition the library;
* ``raw_companion``: yes / no, with NULL (unknown) matching neither;
* the companion recorded at scan time, on a save, and by the backfill;
* a smart album holding both filters round-trips through ``/api/albums/{id}/photos``.
"""

import json
import os
import sqlite3
import sys
from contextlib import closing
from types import SimpleNamespace
from unittest import mock

import pytest

import facet
import plugins
from processing.xmp_export import build_root_filter
from tests.conftest import symlink_or_skip
from tests.test_retry_failed_cleanup import _FakeFacet, _stub_scan
from utils.file_types import (
    FILE_TYPES, STORED_SELECT, backfill_raw_companions, file_type_clause, find_raw_companions,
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


def test_file_type_sql_partitions_paths_in_sqlite(tmp_path):
    """Every path matches exactly one type, case-insensitively, through the real SQL."""
    seen = {}
    with closing(sqlite3.connect(_db(tmp_path, EXPECTED_TYPE))) as conn:
        for t in FILE_TYPES:
            sql, params = file_type_clause([t])
            for (path,) in conn.execute(f'SELECT path FROM photos WHERE {sql}', params):
                assert path not in seen, f'{path} matched {seen.get(path)} and {t}'
                seen[path] = t
    assert {os.path.basename(p): t for p, t in seen.items()} == EXPECTED_TYPE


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


def test_a_folder_without_the_photo_says_nothing_about_it(tmp_path):
    """A mount point whose drive is not mounted is an empty folder that lists fine."""
    _touch(tmp_path, 'here.JPG', 'gone.ARW')
    here, gone = str(tmp_path / 'here.JPG'), str(tmp_path / 'gone.jpg')
    assert find_raw_companions([here, gone]) == {here: '', gone: None}


def test_backfill_keeps_the_names_of_an_empty_mount_point(tmp_path):
    db_path = _db(tmp_path, ['a.jpg'], companion='A.ARW')
    counts = backfill_raw_companions(db_path, verbose=False)
    assert counts == {'checked': 1, 'with_raw': 0, 'without_raw': 0, 'unknown': 1, 'updated': 0}
    assert _stored(db_path) == {'a.jpg': 'A.ARW'}


def test_the_raw_named_is_the_raw_downloaded(tmp_path, monkeypatch):
    """With two RAWs of one name, the badge and the download take the same one."""
    from api import raw_processing
    _touch(tmp_path, 'a.jpg', 'a.DNG', 'a.ARW')
    # The order of the frozenset changes from one process to the next.
    monkeypatch.setattr('utils.image_loading.RAW_EXTENSIONS', ('.dng', '.arw'))
    monkeypatch.setattr(raw_processing, '_companion_raw_cache', {})
    photo = str(tmp_path / 'a.jpg')
    assert find_raw_companions([photo]) == {photo: 'a.ARW'}
    assert raw_processing.find_companion_raw(photo) == str(tmp_path / 'a.ARW')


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
    conn.close()
    assert _stored(db_path) == {'a.jpg': ''}


def test_record_without_a_change_needs_no_write_lock(tmp_path):
    db_path = _db(tmp_path, ['a.jpg'], companion='A.ARW')
    with closing(sqlite3.connect(db_path)) as writer, closing(sqlite3.connect(db_path, timeout=0)) as conn:
        writer.execute('BEGIN IMMEDIATE')
        assert record_raw_companions(conn, {str(tmp_path / 'a.jpg'): 'A.ARW'}) == 0
        with pytest.raises(sqlite3.OperationalError, match='locked'):
            record_raw_companions(conn, {str(tmp_path / 'a.jpg'): ''})


def test_record_commits_after_every_batch(tmp_path, monkeypatch):
    """A rating saved in the viewer waits for one batch, not for the whole library."""
    monkeypatch.setattr('utils.file_types.BATCH_PHOTOS', 2)
    names = [f'{i}.jpg' for i in range(5)]
    db_path = _db(tmp_path, names)
    statements = []
    with closing(sqlite3.connect(db_path)) as conn:
        conn.set_trace_callback(statements.append)
        assert record_raw_companions(conn, {str(tmp_path / name): '' for name in names}) == 5
    assert statements.count('COMMIT') == 3
    assert _stored(db_path) == dict.fromkeys(names, '')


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


def test_backfill_lists_a_folder_once_and_still_writes_in_batches(tmp_path, monkeypatch):
    monkeypatch.setattr('utils.file_types.BATCH_PHOTOS', 3)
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
        counts = backfill_raw_companions(db_path, verbose=False)
    assert sorted(call.args[0] for call in scandir.call_args_list) == [str(folder) for folder in folders]
    assert [len(call.args[1]) for call in record.call_args_list] == [5, 3]
    assert counts == {'checked': 8, 'with_raw': 3, 'without_raw': 5, 'unknown': 0, 'updated': 8}
    assert _stored(db_path)['big0.jpg'] == 'big0.arw' and _stored(db_path)['big4.jpg'] == ''


@pytest.mark.parametrize('folder, filled', [
    (None, {'a.jpg', 'sub.jpg', 'old.jpg'}),
    ('2024', {'a.jpg', 'sub.jpg'}),                     # relative, as typed in the photo folder
    ('2024' + os.sep, {'a.jpg', 'sub.jpg'}),
    (os.path.join('2024', 'sub'), {'sub.jpg'}),
])
def test_the_backfill_command_fills_the_photos_at_or_under_the_folder(tmp_path, monkeypatch, folder, filled):
    names = [os.path.join('2024', 'a.jpg'), os.path.join('2024', 'sub', 'sub.jpg'), os.path.join('2024-old', 'old.jpg')]
    for name in names:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        _touch(tmp_path, name, name.replace('.jpg', '.nef'))
    db_path = _db(tmp_path, names)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, 'argv', [
        'facet.py', '--db', db_path, '--backfill-raw-companions', *([] if folder is None else [folder])])
    with pytest.raises(SystemExit) as ended:
        facet.main()
    assert not ended.value.code
    assert _stored(db_path) == {
        name: name.replace('.jpg', '.nef') if name in filled else None for name in ('a.jpg', 'sub.jpg', 'old.jpg')}


def test_the_backfill_reaches_the_photos_of_a_linked_folder(tmp_path):
    """A scan stores the resolved path, so the folder typed is not the one in the library."""
    (tmp_path / 'photos').mkdir()
    name = os.path.join('photos', 'a.jpg')
    _touch(tmp_path, name, os.path.join('photos', 'a.nef'))
    db_path = _db(tmp_path, [name])
    try:
        (tmp_path / 'link').symlink_to(tmp_path / 'photos', target_is_directory=True)
    except OSError:
        pytest.skip('this system does not allow links')
    assert backfill_raw_companions(db_path, str(tmp_path / 'link'), verbose=False)['checked'] == 1
    assert _stored(db_path) == {'a.jpg': 'a.nef'}


def test_the_backfill_flag_takes_the_library_lock():
    assert 'backfill_raw_companions' in facet.LIBRARY_JOB_ARGS


def test_reading_the_stored_names_never_walks_the_photos_table(tmp_path):
    """Every scan does it, and the column lies behind the embedding on an upgraded library."""
    where, params = build_root_filter(str(tmp_path))
    with closing(sqlite3.connect(_db(tmp_path, []))) as conn:
        for sql, binds in ((STORED_SELECT, ()), (f'{STORED_SELECT} {where}', params)):
            plan = ' '.join(row[-1] for row in conn.execute('EXPLAIN QUERY PLAN ' + sql, binds))
            assert 'COVERING INDEX idx_gallery_raw_companion' in plan, plan


@pytest.fixture
def scan(tmp_path, monkeypatch):
    """``scan(*names, config={})`` runs ``facet.main`` on names in ``photos``; one photo, DSC1.JPG, has a row.

    Returns the companions given to the scorer (None when nothing was new) and the folders listed.
    """
    folder = tmp_path / 'photos'
    folder.mkdir()
    _touch(folder, 'DSC1.JPG')
    db_path = _db(tmp_path, [os.path.join('photos', 'DSC1.JPG')])
    _stub_scan(monkeypatch)

    def run(*names, config=None):
        (tmp_path / 'config.json').write_text(json.dumps(config or {}), encoding='utf-8')
        scorers, listed = [], []

        class Scorer(_FakeFacet):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                scorers.append(self)

        def scandir(path='.', list_folder=os.scandir):
            listed.append(str(path))
            return list_folder(path)

        with monkeypatch.context() as patch:
            patch.setattr('processing.scorer.Facet', Scorer)
            patch.setattr(os, 'scandir', scandir)
            patch.setattr(sys, 'argv', ['facet.py', *(str(folder / name) for name in names or ('',)), '--db', db_path,
                                        '--config', str(tmp_path / 'config.json')])
            facet.main()
        return SimpleNamespace(hints=scorers[0].raw_companion_hints if scorers else None,
                               listed=listed.count(str(folder)))

    run.folder, run.db = folder, db_path
    return run


@pytest.mark.timeout(60)
@pytest.mark.parametrize('names, config', [
    ((), None), ((), {'scanning': {'skip_raw': True}}), (('DSC1.JPG',), None),
], ids=['folder', 'folder without its RAWs', 'single file'])
def test_a_scan_with_nothing_new_records_a_raw_added_or_deleted(scan, names, config):
    for change, stored in ((lambda: None, ''),
                           (lambda: _touch(scan.folder, 'DSC1.ARW'), 'DSC1.ARW'),
                           ((scan.folder / 'DSC1.ARW').unlink, ''),
                           ((scan.folder / 'DSC1.ARW').mkdir, '')):   # a folder named like a RAW
        change()
        result = scan(*names, config=config)
        assert _stored(scan.db) == {'DSC1.JPG': stored}
        assert result.hints is None
        assert result.listed == 1   # by the walk, or for a single file by the companion check


@pytest.mark.timeout(60)
def test_a_scan_gives_the_scorer_the_companion_of_a_new_photo(scan):
    _touch(scan.folder, 'DSC2.JPG', 'DSC2.ARW', 'DSC3.HIF')
    assert scan().hints == {str(scan.folder / 'DSC1.JPG'): '', str(scan.folder / 'DSC2.JPG'): 'DSC2.ARW',
                            str(scan.folder / 'DSC3.HIF'): ''}


@pytest.mark.timeout(60)
def test_a_linked_photo_takes_the_raw_beside_the_real_file(scan, tmp_path):
    """The row is the real file's, so its folder counts, though the walk listed the link's."""
    real = tmp_path / 'elsewhere'
    real.mkdir()
    _touch(real, 'DSC9.JPG', 'DSC9.ARW')
    symlink_or_skip(scan.folder / 'link.JPG', real / 'DSC9.JPG')
    assert scan().hints[str(real / 'DSC9.JPG')] == 'DSC9.ARW'


def test_scan_records_existing_rows_and_returns_hints_for_the_save(tmp_path):
    _touch(tmp_path, 'DSC1.JPG', 'DSC1.ARW', 'DSC2.JPG')
    db_path = _db(tmp_path, ['DSC1.JPG'])  # DSC2 is new: no row yet
    files = [tmp_path / 'DSC1.JPG', tmp_path / 'DSC1.ARW', tmp_path / 'DSC2.JPG']
    hints = facet._record_scan_raw_companions(files, str, SimpleNamespace(dry_run=False, db=db_path), {})
    assert _stored(db_path) == {'DSC1.JPG': 'DSC1.ARW'}
    assert hints == {str(tmp_path / 'DSC1.JPG'): 'DSC1.ARW', str(tmp_path / 'DSC2.JPG'): ''}


def test_scan_dry_run_records_nothing(tmp_path):
    _touch(tmp_path, 'DSC1.JPG', 'DSC1.ARW')
    db_path = _db(tmp_path, ['DSC1.JPG'])
    assert facet._record_scan_raw_companions(
        [tmp_path / 'DSC1.JPG'], str, SimpleNamespace(dry_run=True, db=db_path), {}) == {}
    assert _stored(db_path) == {'DSC1.JPG': None}


def test_save_photos_partial_inserts_the_companion(tmp_path):
    """A single pass over a new file writes the row, so also its companion."""
    from PIL import Image
    from tests import thumbnail_inputs as ti
    _touch(tmp_path, 'DSC1.JPG', 'DSC1.ARW')
    db_path = str(tmp_path / 'scan.db')
    path = str(tmp_path / 'DSC1.JPG')
    res = {**ti.base_result(path), 'path': path}
    ti.make_facet(db_path).save_photos_partial(
        [(res, Image.new('RGB', (64, 48)), ('aggregate',))], refresh_faces=False)
    assert _stored(db_path) == {'DSC1.JPG': 'DSC1.ARW'}


def test_save_photos_batch_writes_the_companion(tmp_path, monkeypatch):
    """A new row is inserted with its value; a rescan rewrites it when the disk changed."""
    from tests import thumbnail_inputs as ti
    monkeypatch.setattr(plugins, 'get_plugin_manager', lambda: None)
    _touch(tmp_path, 'DSC1.JPG', 'DSC1.ARW')
    db_path = str(tmp_path / 'scan.db')
    scorer = ti.make_facet(db_path)
    path = str(tmp_path / 'DSC1.JPG')

    def save():
        res = ti.base_result(path)
        res['path'] = path
        res['thumbnail'] = b'\xff\xd8thumb'
        scorer.save_photos_batch([res])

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
