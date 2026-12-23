"""With a folder open (``path_prefix``), the filter lists and type counts describe that folder."""

import sqlite3
import types as pytypes
from urllib.parse import urlencode

import pytest

import api.types as facet_types
import db as db_module
from api.db_helpers import folder_filter_clause
from api.routers import filter_options, scan

ROOT = '/folder-lists/'
NO_HIDES = {name: '0' for name in (
    'hide_blinks', 'hide_bursts', 'hide_duplicates', 'hide_brackets', 'hide_panoramas', 'hide_rejected')}
# One folder per trap: a name that prefixes another, LIKE wildcards, and a Windows path.
FOLDERS = {
    'trip': (ROOT + 'trip', ROOT + 'trip/', 2),
    'trip2': (ROOT + 'trip2', ROOT + 'trip2/', 3),
    'percent': (ROOT + 'a%b', ROOT + 'a%b/', 1),
    'plain': (ROOT + 'aXXb', ROOT + 'aXXb/', 2),
    'underscore': (ROOT + 'c_d', ROOT + 'c_d/', 1),
    'underscore_twin': (ROOT + 'cXd', ROOT + 'cXd/', 2),
    'windows': ('C:\\folder-lists\\win', 'C:\\folder-lists\\win\\', 2),
}
LIST_ENDPOINTS = {'cameras': 'cameras', 'lenses': 'lenses', 'patterns': 'patterns'}


@pytest.fixture()
def library(seed_photos_prefix):
    for key, (_, prefix, count) in FOLDERS.items():
        seed_photos_prefix(prefix, [{
            'path': f'{prefix}{i}.jpg', 'filename': f'{i}.jpg',
            'camera_model': f'cam-{key}', 'lens_model': f'lens-{key}',
            'composition_pattern': f'pattern-{key}', 'color_temp': f'temp-{key}',
            'dominant_hue': 20.0, 'category': 'portrait',
        } for i in range(count)])


def _get(client, url, **params):
    response = client.get(url, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_clause_is_absent_without_a_folder():
    assert folder_filter_clause(None) == ('', [])
    assert folder_filter_clause('') == ('', [])


@pytest.mark.parametrize('key', FOLDERS)
def test_lists_and_type_counts_match_the_gallery(edition_client, library, key):
    folder, _, count = FOLDERS[key]
    assert _get(edition_client, '/api/photos/count', path_prefix=folder, **NO_HIDES)['total'] == count
    for endpoint, result_key in LIST_ENDPOINTS.items():
        data = _get(edition_client, f'/api/filter_options/{endpoint}', path_prefix=folder)
        name = {'cameras': 'cam', 'lenses': 'lens', 'patterns': 'pattern'}[endpoint]
        assert data[result_key] == [[f'{name}-{key}', count]], endpoint
    colors = _get(edition_client, '/api/filter_options/colors', path_prefix=folder)
    assert colors['temps'] == [[f'temp-{key}', count]]
    assert sum(n for _, n in colors['hue_buckets']) == count
    types = _get(edition_client, '/api/type_counts', path_prefix=folder, **NO_HIDES)['types']
    assert {t['id']: t['count'] for t in types}[''] == count


@pytest.mark.parametrize('url', ['/api/type_counts'] + [
    f'/api/filter_options/{name}' for name in ('cameras', 'lenses', 'tags', 'persons', 'patterns', 'colors')])
def test_over_long_folder_is_refused(edition_client, url):
    assert edition_client.get(f'{url}?{urlencode({"path_prefix": "x" * 4097})}').status_code == 422


@pytest.mark.parametrize('endpoint,result_key', [
    ('cameras', 'cameras'), ('lenses', 'lenses'), ('patterns', 'patterns'), ('tags', 'tags'),
    ('persons', 'persons'), ('colors', 'temps')])
def test_warm_library_cache_neither_answers_nor_is_overwritten(
        edition_client, library, monkeypatch, endpoint, result_key):
    written = []

    async def store(*args):
        written.append(args)

    monkeypatch.setattr(db_module, 'get_cached_stat', lambda *a, **k: ([['LEAKED', 9]], True))
    monkeypatch.setattr(filter_options, '_store_color_cache', store)
    data = _get(edition_client, f'/api/filter_options/{endpoint}', path_prefix=FOLDERS['trip'][0])
    assert data['cached'] is False
    assert 'LEAKED' not in str(data[result_key])
    assert written == []


# --- tags -------------------------------------------------------------------

@pytest.fixture()
def tagged(seed_photos_prefix, monkeypatch):
    """Two photos in the folder, one outside; 'beach' is both an AI and a manual tag on one photo."""
    folder, outside = ROOT + 'tags/', ROOT + 'tags2/'
    ai = {folder + 'a.jpg': ['beach', 'dog'], folder + 'b.jpg': ['dog'], outside + 'c.jpg': ['beach', 'car']}
    manual = {folder + 'a.jpg': ['beach', 'mine'], folder + 'b.jpg': ['beach'], outside + 'c.jpg': ['mine']}
    for prefix in (folder, outside):
        seed_photos_prefix(prefix, [
            {'path': path, 'filename': path.rsplit('/', 1)[1], 'tags': ','.join(tags)}
            for path, tags in ai.items() if path.startswith(prefix)])
    from tests.conftest import _TEST_DB_FILE
    with sqlite3.connect(_TEST_DB_FILE.name) as conn:
        conn.executemany('INSERT OR IGNORE INTO photo_tags (photo_path, tag) VALUES (?, ?)',
                         [(path, tag) for path, tags in ai.items() for tag in tags])
        conn.executemany("INSERT INTO photo_manual_tags (photo_path, tag, source) VALUES (?, ?, 'user')",
                         [(path, tag) for path, tags in manual.items() for tag in tags])
    yield folder
    with sqlite3.connect(_TEST_DB_FILE.name) as conn:
        for table in ('photo_tags', 'photo_manual_tags'):
            conn.execute(f'DELETE FROM {table} WHERE photo_path LIKE ?', (ROOT + 'tags%',))


@pytest.mark.parametrize('pair_table', [True, False])
def test_folder_tags_count_a_photo_once(edition_client, tagged, monkeypatch, pair_table):
    monkeypatch.setattr(filter_options, '_tag_tables_ready', lambda: (pair_table, True))
    data = _get(edition_client, '/api/filter_options/tags', path_prefix=tagged)
    assert data['tags'] == [['beach', 2], ['dog', 2], ['mine', 1]]
    narrowed = _get(edition_client, '/api/filter_options/tags', path_prefix=tagged, query='do')
    assert narrowed['tags'] == [['dog', 2]]


def test_folder_tags_equal_the_union_of_both_tables(edition_client, tagged, monkeypatch):
    monkeypatch.setattr(filter_options, '_tag_tables_ready', lambda: (True, True))
    from tests.conftest import _TEST_DB_FILE
    sql, params = folder_filter_clause(tagged, 'photo_path')
    with sqlite3.connect(_TEST_DB_FILE.name) as conn:
        expected = conn.execute(
            'SELECT tag, COUNT(*) AS cnt FROM (SELECT photo_path, tag FROM photo_tags'
            ' UNION SELECT photo_path, tag FROM photo_manual_tags)'
            f' WHERE {sql} GROUP BY tag ORDER BY cnt DESC, tag ASC', params).fetchall()
    data = _get(edition_client, '/api/filter_options/tags', path_prefix=tagged)
    assert data['tags'] == [list(row) for row in expected]


# --- persons ----------------------------------------------------------------

def test_person_threshold_is_the_library_count_and_the_number_the_folder_count(
        edition_client, seed_people, monkeypatch):
    monkeypatch.setitem(filter_options.VIEWER_CONFIG['dropdowns'], 'min_photos_for_person', 3)
    folder, other = ROOT + 'people/', ROOT + 'people2/'
    named, noise, elsewhere = (seed_people.person(n) for n in ('Named', 'Noise', 'Elsewhere'))
    hidden = seed_people.person('Hidden', is_hidden=1)
    first = seed_people.photo(folder, 'n0.jpg')
    seed_people.face(first, named)
    seed_people.face(first, named)
    seed_people.face(first, noise)
    seed_people.face(first, hidden)
    for i in range(3):
        path = seed_people.photo(other, f'o{i}.jpg')
        seed_people.face(path, named)
        seed_people.face(path, elsewhere)
        seed_people.face(path, hidden)

    def persons(**params):
        data = _get(edition_client, '/api/filter_options/persons', path_prefix=folder, **params)
        return {row[0]: row[2] for row in data['persons']}

    assert persons() == {named: 1}
    assert persons(query='Else') == {}
    assert persons(ids=f'{elsewhere},{noise}') == {named: 1, elsewhere: 0, noise: 1}


# --- type-count cache -------------------------------------------------------

@pytest.fixture()
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(facet_types, 'time', pytypes.SimpleNamespace(time=lambda: now[0]))
    monkeypatch.setattr(facet_types, 'viewer_cache_ttl', lambda: 100.0)
    facet_types._photo_types_cache['data'].clear()
    yield now
    facet_types._photo_types_cache['data'].clear()


def _total(folder):
    return next(t['count'] for t in facet_types.get_photo_types(path_prefix=folder) if t['id'] == '')


def test_one_folder_does_not_extend_another(seed_photos_prefix, clock):
    one, two = ROOT + 'one/', ROOT + 'two/'
    seed_photos_prefix(one, [{'path': one + 'a.jpg', 'filename': 'a.jpg'}])
    seed_photos_prefix(two, [{'path': two + 'a.jpg', 'filename': 'a.jpg'}])
    assert _total(one) == 1
    seed_photos_prefix(one, [{'path': one + 'b.jpg', 'filename': 'b.jpg'}])
    clock[0] += 90
    assert _total(two) == 1
    assert _total(one) == 1  # still fresh
    clock[0] += 20
    assert _total(one) == 2  # expired on its own clock


def test_a_finished_scan_drops_every_entry(seed_photos_prefix, clock, monkeypatch):
    one, two = ROOT + 'scan1/', ROOT + 'scan2/'
    for folder in (one, two):
        seed_photos_prefix(folder, [{'path': folder + 'a.jpg', 'filename': 'a.jpg'}])
        assert _total(folder) == 1
        seed_photos_prefix(folder, [{'path': folder + 'b.jpg', 'filename': 'b.jpg'}])
    proc = pytypes.SimpleNamespace(stdout=[], wait=lambda: 0, returncode=0, poll=lambda: 0)
    monkeypatch.setitem(scan._scan_state, 'process', proc)
    monkeypatch.setitem(scan._scan_state, 'cancel_requested', False)
    monkeypatch.setitem(scan._scan_state, 'running', True)
    monkeypatch.setitem(scan._scan_state, 'exit_code', None)
    scan._read_scan_output(proc)
    assert _total(one) == 2
    assert _total(two) == 2  # recounting one folder must not revive the other


def test_type_count_cache_is_bounded(clock):
    for i in range(70):
        facet_types.get_photo_types(path_prefix=f'{ROOT}none-{i}')
    keys = list(facet_types._photo_types_cache['data'])
    assert len(keys) == 64
    assert f'{ROOT}none-6/%' in str(keys[0])
