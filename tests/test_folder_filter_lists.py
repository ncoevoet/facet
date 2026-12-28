"""With a folder open (``path_prefix``), the filter lists, the type counts, the statistics, the
timeline, the map and the search describe that folder."""

import sqlite3
import types as pytypes
from contextlib import closing
from urllib.parse import urlencode

import pytest

import api.types as facet_types
import db as db_module
from api.config import _FULL_CONFIG, invalidate_stats_cache
from api.db_helpers import folder_filter_clause, folder_scope
from api.routers import filter_options, scan, search
from db import file_state, logical_assets
from tests.conftest import _TEST_DB_FILE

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
            'date_taken': f'1932:05:0{i + 1} 10:00:00', 'gps_latitude': 10 + i / 1000, 'gps_longitude': 20.0,
            'iso': 200, 'f_stop': 2.8, 'focal_length': 35.0, 'shutter_speed': 0.01,
            'aggregate': 6.0, 'aesthetic': 5.0, 'caption': f'zebra {key}',
        } for i in range(count)])
    invalidate_stats_cache()
    yield
    invalidate_stats_cache()


def _get(client, url, **params):
    response = client.get(url, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_clause_is_absent_without_a_folder():
    assert folder_filter_clause(None) == ('', [])
    assert folder_filter_clause('') == ('', [])
    assert folder_scope(None) == folder_scope('') == ('', [])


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


def _counted(rows):
    return sum(row['count'] for row in rows)


# How many photos each page's answer counts. Every one must be the folder's number of photos.
BOUNDS = '9,19,11,21'
PAGES = {
    '/api/stats/overview': ({}, lambda d: d['total_photos']),
    '/api/stats/score_distribution': ({}, _counted),
    '/api/stats/categories': ({}, _counted),
    '/api/stats/gear': ({}, lambda d: _counted(d['cameras'])),
    '/api/stats/settings': ({}, lambda d: _counted(d['iso'])),
    '/api/stats/timeline': ({}, lambda d: _counted(d['yearly'])),
    '/api/stats/correlations': ({'x': 'camera_model', 'y': 'aggregate', 'min_samples': 1}, lambda d: sum(d['counts'])),
    '/api/timeline': ({}, lambda d: _counted(d['groups'])),
    '/api/timeline/years': ({}, lambda d: _counted(d['years'])),
    '/api/timeline/months': ({'year': 1932}, lambda d: _counted(d['months'])),
    '/api/timeline/dates': ({'year': 1932}, lambda d: _counted(d['dates'])),
    '/api/photos/map/count': ({}, lambda d: d['count']),
    '/api/photos/map': ({'bounds': BOUNDS, 'zoom': 3}, lambda d: _counted(d['clusters'])),
    '/api/search': ({'q': 'zebra', 'scope': 'text'}, lambda d: d['total']),
}


@pytest.mark.parametrize('url', PAGES)
def test_a_page_counts_the_photos_of_the_folder_only(edition_client, library, url):
    params, counted = PAGES[url]
    found = {key: counted(_get(edition_client, url, path_prefix=folder, **params))
             for key, (folder, _, _) in FOLDERS.items()}
    assert found == {key: count for key, (_, _, count) in FOLDERS.items()}
    assert counted(_get(edition_client, url, **params)) >= sum(found.values())


def test_two_filters_that_read_alike_do_not_share_a_cached_answer(edition_client, library):
    folder, _, count = FOLDERS['windows']
    drive, rest = folder.split(':')
    totals = [_get(edition_client, '/api/stats/overview', category=category, path_prefix=prefix)['total_photos']
              for category, prefix in ((f'portrait:{drive}', rest), ('portrait', folder))]
    assert totals == [0, count]


def test_map_points_and_the_timeline_photos_are_those_of_the_folder(edition_client, library):
    folder, prefix, count = FOLDERS['trip']
    expected = {f'{prefix}{i}.jpg' for i in range(count)}
    points = _get(edition_client, '/api/photos/map', path_prefix=folder, bounds=BOUNDS, zoom=18)['photos']
    assert {point['path'] for point in points} == expected
    groups = _get(edition_client, '/api/timeline', path_prefix=folder)['groups']
    assert {photo['path'] for group in groups for photo in group['photos']} == expected


def test_the_best_cameras_are_those_of_the_folder(edition_client, seed_photos_prefix):
    for name in ('best', 'best2'):
        prefix = f'{ROOT}{name}/'
        seed_photos_prefix(prefix, [
            {'path': f'{prefix}{i}.jpg', 'filename': f'{i}.jpg', 'camera_model': f'cam-{name}', 'aggregate': 9.9}
            for i in range(12)])
    invalidate_stats_cache()
    cameras = _get(edition_client, '/api/stats/top_cameras', path_prefix=ROOT + 'best')
    assert [(row['name'], row['count']) for row in cameras] == [('cam-best', 12)]


@pytest.mark.parametrize('url', ['/api/type_counts', *PAGES, '/api/stats/top_cameras'] + [
    f'/api/filter_options/{name}' for name in ('cameras', 'lenses', 'tags', 'persons', 'patterns', 'colors')])
def test_over_long_folder_is_refused(edition_client, url):
    params = {**PAGES.get(url, ({},))[0], 'path_prefix': 'x' * 4097}
    response = edition_client.get(f'{url}?{urlencode(params)}')
    assert response.status_code == 422
    assert [issue['loc'][-1] for issue in response.json()['detail']] == ['path_prefix']


def test_a_linked_pair_counts_in_the_folder_of_the_photo_that_stands_for_it(edition_client, seed_photos_prefix):
    raw, jpeg = ROOT + 'pair-raw/a.dng', ROOT + 'pair-jpeg/a.jpg'
    for path in (raw, jpeg):
        folder, name = path.rsplit('/', 1)
        seed_photos_prefix(folder + '/', [{'path': path, 'filename': name, 'date_taken': '1932:05:05 10:00:00',
                                           'gps_latitude': 10.0, 'gps_longitude': 20.0}])
    with closing(sqlite3.connect(_TEST_DB_FILE.name)) as conn:
        conn.execute('PRAGMA foreign_keys = ON')
        conn.execute('BEGIN IMMEDIATE')
        asset = logical_assets.create(conn, [raw, jpeg], jpeg, visibility_sql='1=1')
        conn.commit()
        try:
            for url in ('/api/timeline', '/api/timeline/years', '/api/timeline/months', '/api/timeline/dates',
                        '/api/photos/map/count', '/api/photos/map'):
                params, counted = PAGES[url]
                found = [counted(_get(edition_client, url, path_prefix=path.rsplit('/', 1)[0], **params))
                         for path in (jpeg, raw)]
                assert found == [1, 0], url
            shown = [_get(edition_client, '/api/photos/count', path_prefix=path.rsplit('/', 1)[0], **NO_HIDES)['total']
                     for path in (jpeg, raw)]
            assert shown == [1, 0]
        finally:
            conn.execute('DELETE FROM logical_assets WHERE id = ?', (asset,))
            conn.commit()


# --- the people and tag totals of the statistics ------------------------------

@pytest.fixture()
def tag_tables(monkeypatch):
    """Both tag tables answer, whatever another test left in the cached look-up."""
    monkeypatch.setattr('api.db_helpers.is_photo_tags_available', lambda: True)
    monkeypatch.setattr('api.db_helpers.is_manual_tags_available', lambda: True)


def _overview(client, **params):
    invalidate_stats_cache()
    data = _get(client, '/api/stats/overview', **params)
    return data['total_persons'], data['total_tags']


def test_overview_counts_the_people_and_tags_of_the_folder(edition_client, tagged, seed_people, tag_tables):
    inside, both, outside = (seed_people.person(name) for name in ('Inside', 'Both', 'Outside'))
    for path, people in ((tagged + 'a.jpg', (inside, inside, both, None)), (ROOT + 'tags2/c.jpg', (both, outside))):
        for person in people:
            seed_people.face(path, person)
    with sqlite3.connect(_TEST_DB_FILE.name) as conn:  # foreign keys off: the face of a person who is gone
        conn.execute('UPDATE faces SET person_id = 987654321 WHERE photo_path = ? AND person_id IS NULL',
                     (tagged + 'a.jpg',))
    assert _overview(edition_client, path_prefix=tagged) == (2, 3)  # beach, dog, mine
    assert _overview(edition_client, path_prefix=tagged, date_from='1901-01-01', date_to='1901-01-02') == (2, 3)
    library = _overview(edition_client)
    assert library[0] >= 3 and library[1] >= 4


def test_a_folder_tells_nothing_about_photos_the_account_may_not_see(
        edition_client, tagged, seed_people, tag_tables, monkeypatch):
    gone, hidden = tagged + 'b.jpg', ROOT + 'tags2/c.jpg'
    for path in (gone, hidden):
        seed_people.face(path, seed_people.person(path))
    with sqlite3.connect(_TEST_DB_FILE.name) as conn:
        file_state.record(conn, [(gone, file_state.FileState.MISSING, None)])
    monkeypatch.setattr('api.db_helpers.is_multi_user_enabled', lambda: True)
    monkeypatch.setitem(_FULL_CONFIG, 'users', {'test': {'directories': [tagged]}})
    try:
        assert _overview(edition_client, path_prefix=ROOT + 'tags2') == (0, 0)
        assert _overview(edition_client, path_prefix=tagged) == (0, 3)  # the photo with the face is gone
    finally:
        invalidate_stats_cache()


# --- search by meaning --------------------------------------------------------

def test_search_by_meaning_finds_a_folder_photo_below_the_cut(edition_client, seed_photos_prefix, monkeypatch):
    outside, inside = ROOT + 'meaning2/', ROOT + 'meaning/'
    better = [f'{outside}{i:03d}.jpg' for i in range(210)]
    seed_photos_prefix(outside, [{'path': path, 'filename': path[-7:]} for path in better])
    seed_photos_prefix(inside, [{'path': inside + 'last.jpg', 'filename': 'last.jpg'}])
    scores = {path: 0.9 - i / 1000 for i, path in enumerate([*better, inside + 'last.jpg'])}
    asked = []

    async def candidates(conn, *args):
        asked.append(args)
        return search.Candidates(embedding=scores, blended=scores, paths_json='[]')

    monkeypatch.setattr(search, 'semantic_candidates', candidates)
    whole = _get(edition_client, '/api/search', q='a boat', limit=200)
    assert whole['total'] == 200 and inside not in str(whole['photos'])
    found = _get(edition_client, '/api/search', q='a boat', limit=200, path_prefix=inside)
    assert [(photo['path'], photo['similarity']) for photo in found['photos']] == [
        (inside + 'last.jpg', round(scores[inside + 'last.jpg'], 4))]
    assert asked[0] == asked[1]  # the folder is not part of what the candidate cache keeps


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
