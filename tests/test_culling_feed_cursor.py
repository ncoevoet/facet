"""The culling feed read page by page while its groups are being confirmed.

Each test owns a database built with ``db.schema.init_database``: a page is compared with the whole feed,
so no other row may take part in it.
"""

import base64
import json
import shutil
import sqlite3
from datetime import datetime, timedelta

import numpy as np
import pytest
from fastapi.testclient import TestClient

from api import config, database
from api.auth import CurrentUser
from api.routers import burst_culling
from db import logical_assets
from db.schema import init_database
from tests.conftest import _make_client_with_user

PER_PAGE = 4
AXES = 64
START = datetime(2026, 10, 1, 8, 0, 0)
CATEGORIES = ('landscape', 'macro', 'portrait')


def vector(axis, lean=0.0):
    values = np.zeros(AXES, dtype=np.float32)
    values[axis], values[-1] = 1.0, lean
    return values.tobytes()


class Library:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, params=()):
        with self.conn:
            return self.conn.execute(sql, params).fetchall()

    def add(self, name, minutes, aggregate, **columns):
        row = {'path': f'/photos/{name}.jpg', 'filename': f'{name}.jpg', 'aggregate': aggregate, 'aesthetic': aggregate,
               'tech_sharpness': aggregate, 'is_blink': 0, 'camera_model': 'X100',
               'date_taken': (START + timedelta(minutes=minutes)).strftime('%Y:%m:%d %H:%M:%S'), **columns}
        self.execute(f"INSERT INTO photos ({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values()))

    def bursts(self, count=11, folder=''):
        """Three frames each, the best one leading. Groups 0-4 score like 5-9: the feed has ties."""
        for b in range(count):
            for frame in range(3):
                self.add(f'{folder}burst{b:02d}-{frame}', 60 * b + frame / 10, 8 - frame * (1 + b % 5 * 0.3),
                         burst_group_id=b + 1, is_burst_lead=int(frame == 0), category=CATEGORIES[b % 3])

    def similar(self, count=11, frames=3):
        for s in range(count):
            for frame in range(frames):
                self.add(f'similar{s:02d}-{frame}', 60 * s + 20 + frame, 7 - frame * (1 + s % 5 * 0.3),
                         clip_embedding=vector(s, frame / 50), category=CATEGORIES[s % 3])

    def similar_with_a_burst_lead(self, axis=40):
        """One similar group whose best photo leads burst 0."""
        self.execute("UPDATE photos SET clip_embedding = ? WHERE path = '/photos/burst00-0.jpg'", (vector(axis),))
        for frame in (1, 2):
            self.add(f'beside-the-lead-{frame}', 30 + frame, 5 - frame, clip_embedding=vector(axis, frame / 50))

    def brackets(self, count=11):
        for b in range(count):
            for frame, offset in enumerate((0, -2, 2)):
                self.add(f'bracket{b:02d}-{frame}', 60 * b + 40 + frame / 10, 6 - frame, sequence_kind='bracket',
                         sequence_group_id=b + 1, sequence_ev_offset=offset, category=CATEGORIES[b % 3])

    def long_walk(self, count=170):
        """One run without a scene gap, longer than a scene may be: it is cut at its longest pauses."""
        minutes = 0.0
        for frame in range(count):
            minutes += 1 + frame * 7 % 11
            self.add(f'walk{frame:03d}', 5000 + minutes, 5 + frame % 4)


@pytest.fixture(scope='module')
def empty_database(tmp_path_factory):
    path = tmp_path_factory.mktemp('culling-feed') / 'empty.db'
    init_database(str(path))
    return path


@pytest.fixture
def library(empty_database, tmp_path, monkeypatch):
    path = tmp_path / 'library.db'
    shutil.copy(empty_database, path)
    monkeypatch.setitem(config._FULL_CONFIG, 'users', {})
    monkeypatch.setattr(database, 'DEFAULT_DB_PATH', str(path))
    monkeypatch.setattr(burst_culling, 'trigger_auto_retrain', lambda *args, **kwargs: None)
    conn = sqlite3.connect(path)
    conn.execute('PRAGMA foreign_keys = ON')
    yield Library(conn)
    conn.close()


def _account(user_id):
    return CurrentUser(user_id=user_id, role='admin', edition_authenticated=True)


@pytest.fixture(scope='module')
def app():
    return _make_client_with_user(_account('ann'))


@pytest.fixture
def client(app):
    return TestClient(app)


@pytest.fixture
def computed(monkeypatch):
    """One item per feed that was computed rather than taken from the store."""
    calls = []
    compute = burst_culling._compute_culling_feed

    def spy(*args, **kwargs):
        calls.append(args[1])
        return compute(*args, **kwargs)

    monkeypatch.setattr(burst_culling, '_compute_culling_feed', spy)
    return calls


def ask(client, cursor='', per_page=PER_PAGE, **params):
    return client.get('/api/culling-groups', params={**params, 'cursor': cursor, 'per_page': per_page})


def read(client, cursor='', per_page=PER_PAGE, **params):
    response = ask(client, cursor, per_page, **params)
    assert response.status_code == 200, response.text
    return response.json()


def pages(client, before_page=lambda: None, per_page=PER_PAGE, **params):
    cursor, served = '', 0
    while cursor is not None:
        before_page()
        body = read(client, cursor, per_page, **params)
        served += 1
        assert served < 50, 'the feed does not end'
        yield body['groups']
        cursor = body['next_cursor']


def names(groups):
    return [(group['type'], tuple(sorted(photo['path'] for photo in group['photos']))) for group in groups]


def weakest(photos):
    return min(photos, key=lambda photo: photo['aggregate'])


def best(photos):
    return max(photos, key=lambda photo: photo['aggregate'])


def earliest(photos):
    return min(photos, key=lambda photo: photo['date_taken'])


def confirm(client, group, reject=weakest):
    """Reject one photo: a pair keeps one, a larger group stays a group."""
    paths = [photo['path'] for photo in group['photos']]
    rejected = reject(group['photos'])['path']
    response = client.post('/api/culling-groups/confirm', json={
        'group_id': group['group_id'], 'type': group['type'], 'paths': paths,
        'keep_paths': [path for path in paths if path != rejected]})
    assert response.status_code == 200, response.text


FEEDS = [
    {'group_by': 'all', 'sort': 'easiest'},
    {'group_by': 'all', 'sort': 'easiest', 'direction': 'asc'},
    {'group_by': 'all', 'sort': 'redundant'},
    {'group_by': 'all', 'sort': 'needs_comparisons'},
    {'group_by': 'all', 'sort': 'needs_comparisons', 'direction': 'asc'},
    {'group_by': 'all', 'sort': 'chronological'},
    {'group_by': 'burst', 'sort': 'best'},
    {'group_by': 'burst', 'sort': 'chronological', 'direction': 'desc'},
    {'group_by': 'similar', 'sort': 'recent', 'seed': 7},
    {'group_by': 'similar', 'sort': 'easiest', 'direction': 'asc', 'exclude_rejected': 'false'},
    {'group_by': 'lookalike'},
    {'group_by': 'bracket', 'sort': 'needs_comparisons'},
    {'group_by': 'bracket', 'sort': 'chronological'},
]


def feed_id(params):
    return '-'.join(str(value) for value in params.values())


@pytest.fixture
def mixed_library(library):
    library.bursts()
    library.similar()
    library.similar_with_a_burst_lead()
    library.brackets()
    return library


def confirm_the_first_page(client, params, before_page=lambda: None):
    """``(names of the whole feed, names on the first page, names read afterwards)``."""
    whole = names(read(client, per_page=100, **params)['groups'])
    assert len(whole) > 2 * PER_PAGE and len(set(whole)) == len(whole)
    feed = pages(client, before_page, **params)
    first = next(feed)
    for group in first:
        confirm(client, group)
    return whole, names(first), [name for page in feed for name in names(page)]


@pytest.mark.parametrize('params', FEEDS, ids=feed_id)
def test_confirming_the_first_page_hides_no_later_group(client, mixed_library, computed, params):
    whole, first, later = confirm_the_first_page(client, params)
    assert first == whole[:PER_PAGE]
    assert later == whole[PER_PAGE:]
    # The whole read, and the first page where that read's own cache write made it stale: no later page.
    assert len(computed) <= 2


@pytest.mark.parametrize('params', FEEDS, ids=feed_id)
def test_another_worker_continues_from_the_same_place(client, mixed_library, params):
    whole, first, later = confirm_the_first_page(client, params, burst_culling.reset_culling_groups_cache)
    assert first == whole[:PER_PAGE]
    # A photo kept from a look-alike pair may now be in a pair that was not in the first list.
    assert [name for name in later if name in whole] == whole[PER_PAGE:]
    assert len(set(later)) == len(later)


@pytest.mark.parametrize('params', [
    {'group_by': 'all', 'sort': 'needs_comparisons', 'direction': 'asc'},
    {'group_by': 'lookalike'},
    {'group_by': 'bracket', 'sort': 'chronological'},
], ids=feed_id)
def test_a_second_read_catches_the_groups_a_new_list_moved(client, mixed_library, params):
    """Rejecting the best photo changes other groups too: a burst gets another lead, a photo another look-alike."""
    first_read = []
    for number, page in enumerate(pages(client, burst_culling.reset_culling_groups_cache, **params)):
        first_read += names(page)
        for group in page if number < 2 else ():
            confirm(client, group, reject=best)
    second_read = [name for page in pages(client, burst_culling.reset_culling_groups_cache, **params) for name in names(page)]
    assert second_read == names(read(client, per_page=100, **params)['groups'])
    assert set(second_read) - set(first_read)


def test_scenes_split_again_by_each_confirm_are_read_to_the_end(client, library):
    library.long_walk()
    seen, ends = set(), []
    for page in pages(client, per_page=1, group_by='scene'):
        for group in page:
            seen.update(photo['path'] for photo in group['photos'])
            ends.append(group['end'])
            confirm(client, group, reject=earliest)
    assert len(seen) == 170
    assert len(ends) > 3 and ends == sorted(set(ends))


@pytest.mark.parametrize('params, column', [
    ({'group_by': 'burst', 'sort': 'redundant'}, 'burst_group_id'),
    ({'group_by': 'bracket', 'sort': 'redundant'}, 'sequence_group_id'),
], ids=('burst', 'bracket'))
def test_a_scan_that_renumbers_the_library_shows_no_group_twice(client, mixed_library, computed, params, column):
    # Every group ties with every other: only their photos tell them apart.
    mixed_library.execute('UPDATE photos SET date_taken = NULL')
    whole = names(read(client, per_page=100, **params)['groups'])
    feed = pages(client, **params)
    first = names(next(feed))
    computed.clear()
    mixed_library.execute(f'UPDATE photos SET {column} = 100 - {column}')
    later = [group for page in feed for group in page]
    assert first + names(later) == whole
    assert all(group['group_id'] > 50 for group in later)
    assert len(computed) == 1


# --- ids ---------------------------------------------------------------------

def test_a_similar_group_keeps_its_id_under_another_seed(client, library):
    library.bursts(3)
    library.similar(5)

    def ids(seed):
        return {name: group['group_id'] for group in read(client, group_by='all', seed=seed, per_page=100)['groups']
                for name in names([group]) if group['type'] == 'similar'}

    assert len(ids(1)) == len(set(ids(1).values())) == 5
    assert ids(1) == ids(2)


def test_the_photos_left_out_of_a_large_group_come_back_under_another_id(client, library):
    # The feed shows the best 20 photos of a group; the first path is not among them.
    for i in range(30):
        library.add(f'large{i:02d}', i, 3 + i / 10, clip_embedding=vector(0, i / 1000))
    shown = read(client, **SIMILAR)['groups'][0]
    assert (shown['count'], len(shown['photos'])) == (30, 20)
    confirm(client, shown)
    rest = read(client, **SIMILAR)['groups'][0]
    assert rest['count'] == 10 and not {p['path'] for p in shown['photos']} & {p['path'] for p in rest['photos']}
    assert rest['group_id'] != shown['group_id']


def test_two_pairs_sharing_a_photo_have_two_ids(client, library):
    library.similar(1)

    def pair():
        [group] = read(client, group_by='lookalike')['groups']
        return group

    before = pair()
    confirm(client, before)
    after = pair()
    assert set(names([before])[0][1]) & set(names([after])[0][1])
    assert before['group_id'] != after['group_id']


def test_a_scene_keeps_its_id_when_an_earlier_one_goes(client, library):
    for scene in range(3):
        for frame in range(4):
            library.add(f'scene{scene}-{frame}', 600 * scene + frame, 6 - frame)
    before = {group['start']: group['group_id'] for group in read(client, group_by='scene')['groups']}
    library.execute("UPDATE photos SET is_rejected = 1 WHERE path LIKE '/photos/scene0%'")
    library.execute('DELETE FROM stats_cache')
    after = {group['start']: group['group_id'] for group in read(client, group_by='scene')['groups']}
    assert len(before) == 3 and len(after) == 2
    assert after.items() <= before.items()


def test_a_scene_split_otherwise_has_another_id(client, library):
    def scene():
        [group] = read(client, group_by='scene')['groups']
        return group

    for frame in range(4):
        library.add(f'scene-{frame}', frame, 6 - frame)
    before = scene()
    library.add('scene-4', 4, 5)
    library.execute('DELETE FROM stats_cache')
    after = scene()
    assert before['photos'][0]['path'] == after['photos'][0]['path'] and after['count'] == 5
    assert before['group_id'] != after['group_id']


@pytest.mark.parametrize('kind', ['burst', 'similar', 'scene'])
def test_the_auto_cull_plan_names_a_group_like_the_feed(client, library, kind):
    if kind == 'burst':
        library.bursts(5)
    else:
        # The feed shows 20 photos of a similar group: here without its first by path, the weakest.
        for g in range(5):
            for frame in range(25):
                library.add(f'group{g}-{frame:02d}', 600 * g + frame, 2 + frame / 5, clip_embedding=vector(g, frame / 50))

    def ids(groups):
        assert len(groups) == 5
        return {group['best_path']: group['group_id'] for group in groups}

    def post(route):
        response = client.post(f'/api/culling/{route}', json={'group_by': kind})
        assert response.status_code == 200, response.text
        return response.json()

    feed = ids(read(client, group_by=kind, per_page=100)['groups'])
    assert ids(post('auto')['preview']) == ids(post('plan')['groups']) == feed


# --- a page of a list computed before some commits ----------------------------

BURST = {'group_by': 'burst', 'sort': 'chronological'}
SIMILAR = {'group_by': 'similar', 'sort': 'chronological'}
PAIR = {'group_by': 'lookalike'}
BRACKET = {'group_by': 'bracket', 'sort': 'chronological'}
SHOW_REJECTED = {'exclude_rejected': 'false'}


def mark(columns):
    return f'UPDATE photos SET {columns} WHERE path = ?'


GONE = "INSERT INTO photo_file_state (photo_path, state) VALUES (?, 'trashed')"
MADE_FROM_ANOTHER = 'INSERT INTO photo_made_from (photo_path, source_path) SELECT ?1, MIN(path) FROM photos WHERE path <> ?1'

# (feed, statement run for a photo, how many photos of the group it is run for, how many the group then shows)
CHANGES = {
    'file gone': (BURST, GONE, 1, 2),
    'photo deleted': (BURST, 'DELETE FROM photos WHERE path = ?', 1, 2),
    'left the album': ({**BURST, 'album_id': 1}, 'DELETE FROM album_photos WHERE photo_path = ?', 1, 2),
    'rejected': (BURST, mark('is_rejected = 1'), 1, 2),
    'rejected but shown': ({**BURST, **SHOW_REJECTED}, mark('is_rejected = 1'), 1, 3),
    'joined a bracket': (BURST, mark("sequence_kind = 'bracket', sequence_group_id = 77"), 1, 2),
    'one photo left': (BURST, GONE, 2, 0),
    'burst with two to review': (BURST, mark('burst_reviewed = 1'), 1, 3),
    'burst with one to review': (BURST, mark('burst_reviewed = 1'), 2, 0),
    'burst with one to review, rejected shown': ({**BURST, **SHOW_REJECTED}, mark('burst_reviewed = 1'), 2, 3),
    'burst reviewed, rejected shown': ({**BURST, **SHOW_REJECTED}, mark('burst_reviewed = 1'), 3, 0),
    'similar photo reviewed': (SIMILAR, mark('similarity_reviewed = 1'), 1, 2),
    'similar photo joined a bracket': (SIMILAR, mark("sequence_kind = 'bracket', sequence_group_id = 77"), 1, 2),
    'similar photo behind a burst lead': (SIMILAR, mark('burst_group_id = 88, is_burst_lead = 0'), 1, 2),
    'similar photo made from another': (SIMILAR, MADE_FROM_ANOTHER, 1, 2),
    'similar photo alone in its burst': (SIMILAR, mark('burst_group_id = 99, is_burst_lead = 0'), 1, 3),
    'pair, one rejected': (PAIR, mark('is_rejected = 1'), 1, 0),
    'pair, one rejected, rejected shown': ({**PAIR, **SHOW_REJECTED}, mark('is_rejected = 1'), 1, 0),
    'pair, one made from another': (PAIR, MADE_FROM_ANOTHER, 1, 0),
    'pair, one decided': (PAIR, mark('is_kept = 1'), 1, 2),
    'pair, both reviewed': (PAIR, mark('similarity_reviewed = 1'), 2, 0),
    'pair, both burst-reviewed': (PAIR, mark('burst_reviewed = 1'), 2, 0),
    'pair, both kept': (PAIR, mark('is_kept = 1'), 2, 0),
    'pair, both favourites': (PAIR, mark('is_favorite = 1'), 2, 0),
    'pair, both rated': (PAIR, mark('star_rating = 3'), 2, 0),
    'pair in one burst': (PAIR, mark('burst_group_id = 77'), 2, 0),
    'set frame gone': (BRACKET, GONE, 1, 2),
    'set frame rejected': (BRACKET, mark('is_rejected = 1'), 1, 2),
}


@pytest.mark.parametrize('feed, statement, touched, left', CHANGES.values(), ids=CHANGES)
def test_a_kept_list_follows_what_was_committed_since(client, library, computed, feed, statement, touched, left):
    library.bursts(3)
    library.similar(3, frames=2 if feed['group_by'] == 'lookalike' else 3)
    library.brackets(3)
    for frame in range(2):
        library.add(f'elsewhere-{frame}', 9000 + frame / 10, 5, burst_group_id=88, is_burst_lead=int(frame == 0))
    library.execute("INSERT INTO albums (id, user_id, name) VALUES (1, 'ann', 'Chosen')")
    library.execute('INSERT INTO album_photos (album_id, photo_path) SELECT 1, path FROM photos')
    whole = read(client, per_page=100, **feed)['groups']
    cursor = read(client, per_page=1, **feed)['next_cursor']
    before, untouched = whole[1], whole[2:]
    others = [photo['path'] for photo in before['photos'] if photo['path'] != before['best_path']]
    changed = [before['best_path'], *others][:touched]
    computed.clear()

    for path in changed:
        library.execute(statement, (path,))
    later = read(client, cursor, per_page=100, **feed)['groups']

    assert computed == []
    assert later[-len(untouched):] == untouched
    kept = [photo['path'] for photo in before['photos'] if left == len(before['photos']) or photo['path'] not in changed]
    assert [([photo['path'] for photo in group['photos']], group['count'], group['best_path'], group['group_id'])
            for group in later[:-len(untouched)]] == ([(kept, left, before['best_path'] if before['best_path'] in kept
                                                       else kept[0], before['group_id'])] if left else [])
    # A list computed now holds the same groups.
    library.execute('DELETE FROM stats_cache')
    assert names(read(client, per_page=100, **feed)['groups'])[1:] == names(later)
    assert len(computed) == 1


@pytest.mark.parametrize('kind', ['burst', 'similar', 'bracket', 'panorama'])
def test_a_group_that_lost_its_best_photo_reads_as_a_new_list_would_show_it(client, library, computed, kind):
    for g in range(2):
        for frame, score in enumerate((4, 6, 9, 8, 5)):
            columns = {
                'burst': {'burst_group_id': g + 1, 'is_burst_lead': int(frame == 2)},
                'similar': {'clip_embedding': vector(g, frame / 50)},
                'bracket': {'sequence_kind': 'bracket', 'sequence_group_id': g + 1,
                            'sequence_ev_offset': (-4, -2, 0, 1, 4)[frame]},
                'panorama': {'sequence_kind': 'panorama', 'sequence_group_id': g + 1}}[kind]
            # The best photo of a burst is also its last one, so the burst gets shorter without it.
            taken = (0, 1, 9, 2, 3)[frame] if kind == 'burst' else frame
            library.add(f'{kind}{g}-{frame}', 600 * g + taken / 10, score, tech_sharpness=10 - frame,
                        category=CATEGORIES[frame % 3], **columns)
    feed = {'group_by': kind, 'sort': 'chronological'}
    [_, before] = read(client, **feed)['groups']
    cursor = read(client, per_page=1, **feed)['next_cursor']
    assert before['best_path'] == f'/photos/{kind}1-2.jpg'
    computed.clear()
    library.execute(GONE, (before['best_path'],))
    [after] = read(client, cursor, **feed)['groups']
    assert computed == []
    assert after['best_path'] == f'/photos/{kind}1-3.jpg'
    library.execute('DELETE FROM stats_cache')
    burst_culling.reset_culling_groups_cache()
    [_, anew] = read(client, **feed)['groups']
    assert after == {**anew, 'group_id': after['group_id']}


def test_a_photo_the_caller_may_not_see_is_absent(library):
    library.bursts(1)
    library.conn.row_factory = sqlite3.Row
    paths = [f'/photos/burst00-{frame}.jpg' for frame in range(3)]
    visible = burst_culling._photos_now(library.conn, paths, 'ann', 'photos.path <> ?', [paths[1]], '')
    assert set(visible) == {paths[0], paths[2]}


def test_a_kept_list_follows_the_marks_of_its_own_account(client, library, computed, monkeypatch):
    folders = {'directories': ['/photos']}
    monkeypatch.setitem(config._FULL_CONFIG, 'users', {'ann': folders, 'bob': folders})
    library.bursts(3)
    cursor = read(client, per_page=1, **BURST)['next_cursor']
    computed.clear()
    for user_id, frame in (('ann', 1), ('bob', 2)):
        library.execute('INSERT INTO user_preferences (user_id, photo_path, is_rejected) VALUES (?, ?, 1)',
                        (user_id, f'/photos/burst01-{frame}.jpg'))
    [group, _] = read(client, cursor, **BURST)['groups']
    assert [photo['path'] for photo in group['photos']] == ['/photos/burst01-0.jpg', '/photos/burst01-2.jpg']
    assert computed == []


def test_dropping_another_photo_keeps_the_best_one(client, library):
    library.bursts(2)
    cursor = read(client, per_page=1, **BURST)['next_cursor']
    library.execute(GONE, ('/photos/burst01-1.jpg',))
    [group] = read(client, cursor, **BURST)['groups']
    assert group['count'] == 2 and group['best_path'] == '/photos/burst01-0.jpg'


def test_a_page_is_filled_past_the_groups_decided_since(client, library, computed):
    library.bursts()
    whole = names(read(client, per_page=100, **BURST)['groups'])
    cursor = read(client, **BURST)['next_cursor']
    computed.clear()
    library.execute('UPDATE photos SET burst_reviewed = 1 WHERE burst_group_id BETWEEN 5 AND 7')
    second = read(client, cursor, **BURST)
    assert names(second['groups']) == whole[7:11]
    assert second['next_cursor'] is None and second['total_groups'] == 11
    assert computed == []


# --- the store ----------------------------------------------------------------

def test_a_first_page_is_computed_again_after_a_commit(client, library, computed):
    library.bursts(3)
    for _ in range(2):
        read(client, **BURST)
    assert len(computed) == 1
    library.execute('UPDATE photos SET burst_reviewed = 1 WHERE burst_group_id = 1')
    assert read(client, **BURST)['total_groups'] == 2
    assert len(computed) == 2


def test_a_first_page_does_not_reuse_a_list_past_its_age(client, library, computed, monkeypatch):
    library.bursts(3)
    cursor = read(client, per_page=1, **BURST)['next_cursor']
    monkeypatch.setattr(burst_culling, '_CULLING_GROUPS_CACHE_TTL', 0)
    read(client, cursor, **BURST)
    assert len(computed) == 1
    read(client, **BURST)
    assert len(computed) == 2


def test_another_account_does_not_get_the_list_of_the_first(client, app, library, monkeypatch):
    folders = {'directories': ['/photos']}
    monkeypatch.setitem(config._FULL_CONFIG, 'users', {'ann': folders, 'bob': folders})
    library.bursts(3)
    library.execute("INSERT INTO user_preferences (user_id, photo_path, is_rejected) VALUES ('bob', '/photos/burst01-2.jpg', 1)")
    cursor = read(client, per_page=1, **BURST)['next_cursor']
    for dependency in list(app.dependency_overrides):
        monkeypatch.setitem(app.dependency_overrides, dependency, lambda: _account('bob'))
    [group, _] = read(client, cursor, **BURST)['groups']
    assert [photo['path'] for photo in group['photos']] == ['/photos/burst01-0.jpg', '/photos/burst01-1.jpg']


def test_a_changed_directory_grant_does_not_get_the_list_of_the_old_one(client, library, monkeypatch):
    monkeypatch.setitem(config._FULL_CONFIG, 'users', {'ann': {'directories': ['/photos']}})
    library.bursts(3)
    library.execute("UPDATE photos SET path = replace(path, '/photos/', '/photos/private/') WHERE burst_group_id = 2")
    cursor = read(client, per_page=1, **BURST)['next_cursor']
    assert len(read(client, cursor, **BURST)['groups']) == 2
    library.execute("UPDATE photos SET path = replace(path, '/photos/b', '/photos/shared/b')")
    cursor = read(client, per_page=1, **BURST)['next_cursor']
    monkeypatch.setitem(config._FULL_CONFIG, 'users', {'ann': {'directories': ['/photos/shared']}})
    assert names(read(client, cursor, **BURST)['groups']) == [
        ('burst', tuple(f'/photos/shared/burst02-{frame}.jpg' for frame in range(3)))]


def test_the_store_forgets_the_list_used_longest_ago(client, library, computed):
    library.bursts(3)
    first, second = ({**BURST, 'seed': seed} for seed in (0, 1))
    cursors = [read(client, per_page=1, **feed)['next_cursor'] for feed in (first, second)]
    read(client, cursors[0], **first)
    for seed in (2, 3, 4):
        read(client, **BURST, seed=seed)
    computed.clear()
    read(client, cursors[0], **first)
    assert computed == []
    read(client, cursors[1], **second)
    assert len(computed) == 1


def test_a_list_too_old_for_a_later_page_is_computed_again(client, library, computed, monkeypatch):
    library.bursts(3)
    cursor = read(client, per_page=1, **BURST)['next_cursor']
    monkeypatch.setattr(burst_culling, '_CULLING_GROUPS_CURSOR_TTL', 0)
    assert len(read(client, cursor, **BURST)['groups']) == 2
    assert len(computed) == 2


def test_later_pages_are_computed_again_while_files_are_grouped_into_photos(client, library, computed):
    """Which files make one photo is not a column of ``photos``, so the re-check cannot see a pair being made."""
    library.bursts(3)
    raw, jpg = '/photos/burst01-0.CR2', '/photos/burst01-0.jpg'
    library.execute('INSERT INTO photos (path, filename, aggregate, burst_group_id, date_taken) '
                    "SELECT ?, 'burst01-0.CR2', 3, burst_group_id, date_taken FROM photos WHERE path = ?", (raw, jpg))
    library.conn.row_factory = sqlite3.Row

    def pair(*paths):
        with library.conn:
            library.conn.execute('BEGIN')
            logical_assets.create(library.conn, paths, paths[0], visibility_sql='1=1')

    library.execute("INSERT INTO photos (path, filename) VALUES ('/photos/alone.jpg', ''), ('/photos/alone.CR2', '')")
    pair('/photos/alone.jpg', '/photos/alone.CR2')
    cursor = read(client, per_page=1, **BURST)['next_cursor']
    assert read(client, cursor, **BURST)['groups'][0]['count'] == 4
    pair(jpg, raw)
    computed.clear()
    [group, _] = read(client, cursor, **BURST)['groups']
    assert group['count'] == 3 and raw not in {photo['path'] for photo in group['photos']}
    assert len(computed) == 1


# --- the cursor ---------------------------------------------------------------

def opened(cursor):
    return json.loads(base64.urlsafe_b64decode(cursor))


def closed(content):
    return base64.urlsafe_b64encode(json.dumps(content).encode()).decode()


@pytest.fixture
def three_bursts(library):
    library.bursts(3)
    return library


@pytest.mark.parametrize('cursor', [
    'x', '2', '!!!!', 'é', '%00', closed([]), closed(None), closed(7), closed({}), closed('[' * 30),
    base64.urlsafe_b64encode(b'[' * 40_000).decode(), base64.urlsafe_b64encode(b'\xff\xfe').decode(),
], ids=lambda cursor: cursor[:12])
def test_a_text_that_is_no_cursor_is_refused(client, three_bursts, cursor):
    assert ask(client, cursor, **BURST).status_code == 400


NEEDS = {'group_by': 'burst', 'sort': 'needs_comparisons'}


@pytest.mark.parametrize('feed, part, value', [
    (BURST, 'key', [3]), (BURST, 'key', []), (BURST, 'key', ['a', 'b']), (BURST, 'key', 'a'), (BURST, 'key', None),
    (BURST, 'key', {'0': 'a'}), (BURST, 'key', [None]), (BURST, 'key', [['a']]),
    (BURST, 'tie', [0, '']), (BURST, 'tie', [0, 1, 'x']), (BURST, 'tie', ['0', '', 'x']), (BURST, 'tie', [True, '', 'x']),
    (BURST, 'feed', None), (BURST, 'feed', ['x']),
    ({'group_by': 'burst', 'sort': 'best'}, 'key', ['8']), ({'group_by': 'burst', 'sort': 'best'}, 'key', [True]),
    ({'group_by': 'burst', 'sort': 'best'}, 'key', [float('nan')]),
    (NEEDS, 'key', [30]), (NEEDS, 'needs', None), (NEEDS, 'needs', [{}]), (NEEDS, 'needs', [[], 30]),
    (NEEDS, 'needs', [{}, '30']), (NEEDS, 'needs', [{'macro': '3'}, 30]), (NEEDS, 'needs', [{'macro': None}, 30]),
], ids=str)
def test_a_cursor_with_an_unexpected_value_is_refused(client, three_bursts, feed, part, value):
    cursor = read(client, per_page=1, **feed)['next_cursor']
    assert ask(client, closed(opened(cursor)), **feed).status_code == 200
    assert ask(client, closed({**opened(cursor), part: value}), **feed).status_code == 400


@pytest.mark.parametrize('other', [
    {'group_by': 'all'}, {'sort': 'recent'}, {'direction': 'desc'}, {'similarity_threshold': 0.9}, {'seed': 3},
    SHOW_REJECTED, {'album_id': 1}, {'date_from': '2026:10:01 00:00:00'}, {'date_to': '2026:12:01 00:00:00'},
], ids=feed_id)
def test_a_cursor_of_another_feed_is_refused(client, three_bursts, other):
    three_bursts.execute("INSERT INTO albums (id, user_id, name) VALUES (1, 'ann', 'Chosen')")
    cursor = read(client, per_page=1, **BURST)['next_cursor']
    assert ask(client, cursor, **BURST).status_code == 200
    assert ask(client, cursor, **{**BURST, **other}).status_code == 400


def test_a_look_alike_cursor_ignores_what_that_feed_ignores(client, library):
    library.similar(3)
    first = read(client, per_page=1, group_by='lookalike')
    assert 'confidence' not in first['groups'][0]
    assert ask(client, first['next_cursor'], group_by='lookalike', seed=5, sort='best', exclude_rejected='false').status_code == 200
