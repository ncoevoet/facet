"""Ctrl+Z and Ctrl+Shift+Z act on the newest change of the history, or on nothing.

The server picks the entry. It never goes past one it cannot restore: an older
change is of other photos, and changing those is not what the key was asked.
"""
import json
import os

import pytest

from api.database import get_db
from db import logical_assets, logical_review, organization_history

PREFIX = '/history-keys/'
OLDER, NEWER, OTHER = (PREFIX + name for name in ('older.jpg', 'newer.jpg', 'other.jpg'))
UNDO, REDO = '/api/organization_history/undo', '/api/organization_history/redo'


@pytest.fixture(autouse=True)
def _clean_history():
    """The API tests share the session DB; start and leave it without history rows."""
    def clear():
        with get_db() as conn, conn:
            for table in ('organization_history', 'photo_stack_members', 'photo_stacks'):
                conn.execute(f'DELETE FROM {table}')
    clear()
    yield
    clear()


@pytest.fixture
def photos(seed_photos_prefix):
    seed_photos_prefix(PREFIX, [dict(path=path, filename=path.rpartition('/')[2], star_rating=0)
                                for path in (OLDER, NEWER, OTHER)])


@pytest.fixture
def grouped(seed_photos_prefix):
    """One grouped photo of a RAW and its JPEG, both rated 0; yields the JPEG, the RAW and the group."""
    jpg, raw = PREFIX + 'pair.jpg', PREFIX + 'pair.CR2'
    seed_photos_prefix(PREFIX + 'pair', [dict(path=path, filename=path.rpartition('/')[2], star_rating=0) for path in (jpg, raw)])
    with get_db() as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        key = logical_assets.create(conn, [jpg, raw], jpg, visibility_sql='1=1')
        logical_review.seed(conn, key, jpg, 1, visibility_sql='1=1')
    yield jpg, raw, key
    with get_db() as conn, conn:
        conn.execute('DELETE FROM logical_assets WHERE id=?', (key,))


def _sql(statement, *params):
    with get_db() as conn, conn:
        conn.execute(statement, params)


def _stars(*paths):
    with get_db() as conn:
        return [row[0] for path in paths for row in conn.execute('SELECT star_rating FROM photos WHERE path=?', (path,))]


def _rate(client, rating, *paths):
    assert client.post('/api/photos/batch_rating', json=dict(photo_paths=paths, rating=rating)).status_code == 200


def _entries(client):
    response = client.get('/api/organization_history')
    assert response.status_code == 200, response.text
    return response.json()['entries']


def _press(client, url=UNDO):
    response = client.post(url)
    assert response.status_code == 200, response.text
    return response.json()


def _refused(client, status, detail=None, url=UNDO):
    """The key changes no photo and no entry, however often it is pressed."""
    def state():
        with get_db() as conn:
            return [[tuple(row) for row in conn.execute(query)] for query in (
                f"SELECT path,star_rating,gps_latitude FROM photos WHERE path LIKE '{PREFIX}%' ORDER BY path",
                'SELECT id,reverted,payload FROM organization_history ORDER BY id')]
    before = state()
    for _ in range(2):
        response = client.post(url)
        assert response.status_code == status, response.text
        assert response.headers['cache-control'] == 'no-store'
        if detail:
            assert response.json()['detail'] == detail
    assert state() == before


# --- The newest change, or nothing ----------------------------------------------

def test_two_undos_then_two_redos_of_two_photos(edition_client, photos):
    _rate(edition_client, 1, OLDER)
    _rate(edition_client, 2, NEWER)
    newest = _entries(edition_client)[0]['id']
    assert _press(edition_client) == dict(id=newest, kind='review', changed=1, remaining=0, paths=[NEWER],
                                          unavailable=0, stays_reviewed=False)
    assert _stars(OLDER, NEWER) == [1, 0]
    assert _press(edition_client)['paths'] == [OLDER]
    _refused(edition_client, 404)
    assert [_press(edition_client, REDO)['paths'] for _ in range(2)] == [[OLDER], [NEWER]]
    assert _stars(OLDER, NEWER) == [1, 2]
    _refused(edition_client, 404, url=REDO)


def test_a_new_change_ends_the_redo_chain(edition_client, photos):
    _rate(edition_client, 1, OLDER)
    _press(edition_client)
    _rate(edition_client, 2, NEWER)
    _refused(edition_client, 404, url=REDO)


def test_stops_when_the_photo_changed_after_the_undo_of_a_later_change(edition_client, photos):
    _rate(edition_client, 1, OLDER)
    _rate(edition_client, 1, NEWER)
    _rate(edition_client, 2, NEWER)
    assert _press(edition_client)['paths'] == [NEWER]
    _sql('UPDATE photos SET star_rating=5 WHERE path=?', NEWER)
    _refused(edition_client, 409, 'Photos changed since this action; nothing was restored')
    assert _stars(OLDER, NEWER) == [1, 5]


def test_stops_when_a_write_no_entry_records_came_in_between(edition_client, photos):
    _rate(edition_client, 1, OLDER)
    _rate(edition_client, 1, NEWER)
    _sql('UPDATE photos SET star_rating=5 WHERE path=?', NEWER)
    _rate(edition_client, 2, NEWER)
    assert _press(edition_client)['paths'] == [NEWER]
    _refused(edition_client, 409)


def test_stops_when_another_account_changed_the_location(edition_client, photos):
    from api.auth import CurrentUser
    from api.routers.map import GpsUpdateRequest, api_update_gps
    _rate(edition_client, 1, OLDER)
    assert edition_client.put('/api/photo/gps', json=dict(path=NEWER, gps_latitude=1, gps_longitude=1)).status_code == 200
    api_update_gps(GpsUpdateRequest(path=NEWER, gps_latitude=2, gps_longitude=2), CurrentUser(user_id='bob', edition_authenticated=True))
    _refused(edition_client, 409)


def test_redo_stops_as_well(edition_client, photos):
    _rate(edition_client, 1, NEWER)
    _rate(edition_client, 1, OLDER)
    _press(edition_client)
    _press(edition_client)
    _sql('UPDATE photos SET star_rating=5 WHERE path=?', NEWER)
    _refused(edition_client, 409, url=REDO)
    assert _stars(OLDER, NEWER) == [0, 5]


# --- Photos that are gone -------------------------------------------------------

def test_leaves_deleted_photos_out_and_goes_on_only_once_all_are_gone(edition_client, photos):
    _rate(edition_client, 1, OLDER)
    _rate(edition_client, 2, NEWER, OTHER)
    _rate(edition_client, 3, NEWER, OTHER)
    _sql('DELETE FROM photos WHERE path=?', OTHER)
    [newest, *_] = _entries(edition_client)
    assert (newest['photos'], newest['unavailable'], newest['restorable']) == (2, 1, True)
    assert [change['path'] for change in newest['changes']] == [NEWER]
    assert _press(edition_client) == dict(id=newest['id'], kind='review', changed=1, remaining=0, paths=[NEWER],
                                          unavailable=1, stays_reviewed=False)
    assert _stars(OLDER, NEWER) == [1, 2]
    _sql('DELETE FROM photos WHERE path=?', NEWER)
    gone = next(entry for entry in _entries(edition_client) if entry['photos'] == 2 and not entry['reverted'])
    assert (gone['unavailable'], gone['changes'], gone['restorable']) == (2, [], False)
    assert edition_client.post(f"/api/organization_history/{gone['id']}/revert").status_code == 404
    assert _press(edition_client)['paths'] == [OLDER]


def test_the_dialog_restores_the_photos_that_are_left_too(edition_client, photos):
    _rate(edition_client, 2, NEWER, OTHER)
    _sql('DELETE FROM photos WHERE path=?', OTHER)
    [entry] = _entries(edition_client)
    assert edition_client.post(f"/api/organization_history/{entry['id']}/revert").json() == dict(
        changed=1, paths=[NEWER], unavailable=1, stays_reviewed=False)
    assert _stars(NEWER) == [0]


def test_a_recreated_photo_is_a_changed_photo(edition_client, photos):
    _rate(edition_client, 1, OLDER)
    _rate(edition_client, 2, NEWER, OTHER)
    _sql('DELETE FROM photos WHERE path=?', OTHER)
    _sql('INSERT INTO photos(path,star_rating) VALUES (?,2)', OTHER)
    _refused(edition_client, 409)


def test_hidden_photos_are_counted_and_never_named(edition_client, photos, seed_photos_prefix, monkeypatch):
    from api import config
    folder = '/history-keys-hidden/'
    seed_photos_prefix(folder, [dict(path=folder + 'a.jpg', filename='a.jpg')])

    def see(*directories):
        monkeypatch.setitem(config._FULL_CONFIG, 'users', {'test': {'directories': directories}})
    see(PREFIX, folder)
    _rate(edition_client, 1, OLDER)
    _rate(edition_client, 2, folder + 'a.jpg')
    see(PREFIX)
    listed = edition_client.get('/api/organization_history')
    assert folder not in listed.text
    assert [(entry['photos'], entry['unavailable']) for entry in listed.json()['entries']] == [(1, 1), (1, 0)]
    assert _press(edition_client)['paths'] == [OLDER]


def test_a_stack_never_names_a_cover_that_is_hidden(edition_client, photos, seed_photos_prefix, monkeypatch):
    from api import config
    folder = '/history-keys-hidden/'
    seed_photos_prefix(folder, [dict(path=folder + name, filename=name) for name in ('a.jpg', 'b.jpg')])

    def see(*directories):
        monkeypatch.setitem(config._FULL_CONFIG, 'users', {'test': {'directories': directories}})
    see(PREFIX, folder)
    stacked = [OLDER, folder + 'a.jpg', folder + 'b.jpg']
    created = edition_client.post('/api/stacks', json=dict(paths=stacked, cover_path=folder + 'a.jpg')).json()['stack']
    revision = created['revision']
    for cover in (folder + 'b.jpg', OLDER):
        response = edition_client.put(f"/api/stacks/{created['id']}", json=dict(paths=stacked, cover_path=cover, expected_revision=revision))
        assert response.status_code == 200, response.text
        revision = response.json()['stack']['revision']
    whole = _entries(edition_client)
    assert [change['before'][1] for change in whole[0]['changes']] == [folder + 'b.jpg'] * 3
    see(PREFIX)
    listed = edition_client.get('/api/organization_history')
    assert folder not in listed.text
    to_visible, to_hidden, new = listed.json()['entries']
    stack_id = created['id']
    assert [(change['path'], change['before'], change['after']) for entry in (to_visible, to_hidden, new) for change in entry['changes']] == [
        (OLDER, [stack_id, None, 0], [stack_id, OLDER, 0]), (OLDER, [stack_id, None, 0], [stack_id, None, 0]), (OLDER, [], [stack_id, None, 0])]
    assert {(entry['photos'], entry['unavailable'], entry['restorable']) for entry in (to_visible, to_hidden, new)} == {(3, 2, False)}
    for url in (UNDO, f"/api/organization_history/{to_visible['id']}/revert"):
        refused = edition_client.post(url)
        assert refused.status_code == 409 and folder not in refused.text
    # Nothing was lost: with the folder back, the entries read as before.
    see(PREFIX, folder)
    assert _entries(edition_client) == whole


def test_stops_at_a_stack_that_lost_a_photo_and_goes_past_one_that_is_gone(edition_client, photos):
    _rate(edition_client, 1, OLDER)
    response = edition_client.post('/api/stacks', json=dict(paths=[NEWER, OTHER], cover_path=NEWER))
    assert response.status_code == 201, response.text
    _sql('DELETE FROM photos WHERE path=?', OTHER)
    newest = _entries(edition_client)[0]
    assert (newest['kind'], newest['unavailable'], newest['restorable']) == ('stack', 1, False)
    _refused(edition_client, 409)
    _sql('DELETE FROM photos WHERE path=?', NEWER)
    assert _press(edition_client)['paths'] == [OLDER]


def test_stops_at_a_grouped_photo_that_was_split(edition_client, photos, grouped):
    jpg, raw, key = grouped
    _rate(edition_client, 1, OLDER)
    _rate(edition_client, 2, jpg)
    _sql('DELETE FROM logical_assets WHERE id=?', key)
    newest = _entries(edition_client)[0]
    assert (newest['kind'], newest['unavailable'], newest['restorable'], newest['changes']) == ('logical_review', 1, False, [])
    _refused(edition_client, 409)
    _sql('DELETE FROM photos WHERE path IN (?,?)', jpg, raw)
    assert _press(edition_client)['paths'] == [OLDER]


def test_a_grouped_review_of_the_other_user_mode_is_out_of_reach(edition_client, photos, grouped):
    """Reviews are shared without accounts and private with them, so switching modes parts an entry from its labels."""
    _rate(edition_client, 1, OLDER)
    _rate(edition_client, 2, grouped[0], NEWER)
    newest = _entries(edition_client)[0]
    assert (newest['kind'], newest['restorable']) == ('logical_review', True)
    _sql("UPDATE organization_history SET scope='alice' WHERE id=?", newest['id'])
    newest = _entries(edition_client)[0]
    assert (newest['photos'], newest['unavailable'], newest['restorable'], newest['changes']) == (2, 2, False, [])
    assert _press(edition_client)['paths'] == [OLDER]
    assert _stars(NEWER) == [2]


# --- Old changes ----------------------------------------------------------------

def _age(hours):
    _sql("UPDATE organization_history SET created_at=strftime('%Y-%m-%dT%H:%M:%fZ','now',?)", f'-{hours} hours')


def _recorded_by_an_older_version():
    """What an entry recorded before the keys existed lacks: from_revision, and the origin of a revert."""
    with get_db() as conn, conn:
        for entry_id, payload in conn.execute('SELECT id,payload FROM organization_history').fetchall():
            changes = [{key: value for key, value in change.items() if key != 'from_revision'} for change in json.loads(payload)]
            conn.execute("UPDATE organization_history SET payload=?,origin='action',reverts=NULL WHERE id=?", (json.dumps(changes), entry_id))


@pytest.mark.parametrize('url', [UNDO, REDO])
def test_takes_no_change_older_than_twelve_hours(edition_client, photos, url):
    _rate(edition_client, 1, OLDER)
    _rate(edition_client, 2, NEWER)
    if url == REDO:
        _press(edition_client)
    _age(13)
    _refused(edition_client, 412, 'too_old', url)
    _age(11)
    assert _press(edition_client, url)['paths'] == [NEWER]


def test_the_dialog_still_restores_an_old_change(edition_client, photos):
    _rate(edition_client, 2, NEWER)
    _age(13)
    [entry] = _entries(edition_client)
    assert entry['restorable'] is True
    assert edition_client.post(f"/api/organization_history/{entry['id']}/revert").status_code == 200
    assert _stars(NEWER) == [0]


def test_a_change_undone_before_the_upgrade_is_not_put_back(edition_client, photos):
    _rate(edition_client, 1, OLDER)
    _rate(edition_client, 2, NEWER)
    _press(edition_client)
    _recorded_by_an_older_version()
    _refused(edition_client, 412, 'too_old')
    assert _stars(OLDER, NEWER) == [1, 0]
    # The dialog names the entry and restores it as before.
    assert edition_client.post(f"/api/organization_history/{_entries(edition_client)[0]['id']}/revert").status_code == 200
    assert _stars(NEWER) == [2]


def test_changes_made_since_the_upgrade_are_undone_up_to_the_older_ones(edition_client, photos, grouped):
    jpg, _, _ = grouped
    _rate(edition_client, 1, jpg, OLDER)
    _recorded_by_an_older_version()
    _rate(edition_client, 2, jpg)
    _rate(edition_client, 2, NEWER)
    assert [_press(edition_client)['paths'] for _ in range(2)] == [[NEWER], [jpg]]
    _refused(edition_client, 412, 'too_old')


# --- Batches in several parts ---------------------------------------------------

@pytest.fixture
def batch(monkeypatch, seed_photos_prefix):
    """Five photos whose edits are recorded in parts of two."""
    monkeypatch.setattr(organization_history, 'MAX_PHOTOS', 2)
    paths = [f'{PREFIX}batch/{index}.jpg' for index in range(5)]
    seed_photos_prefix(PREFIX + 'batch/', [dict(path=path, filename=path[-5:], star_rating=0) for path in paths])
    return paths


def test_each_press_says_how_much_of_the_batch_is_left(edition_client, photos, batch):
    _rate(edition_client, 1, *batch)
    _rate(edition_client, 4, *batch)
    _rate(edition_client, 1, OLDER)
    assert _press(edition_client)['remaining'] == 0
    for url in (UNDO, REDO, UNDO):
        steps = [_press(edition_client, url) for _ in range(3)]
        assert sum(step['changed'] for step in steps) == 5
        assert [step['remaining'] for step in steps] == [5 - sum(s['changed'] for s in steps[:n]) for n in (1, 2, 3)]
        assert _stars(*batch) == [4 if url == REDO else 1] * 5


def test_counts_only_the_photos_the_next_presses_still_reach(edition_client, seed_photos_prefix, monkeypatch):
    # Each undo records an entry too, which pushes the oldest part out of the 50 kept.
    monkeypatch.setattr(organization_history, 'MAX_PHOTOS', 2)
    paths = [f'{PREFIX}many/{index}.jpg' for index in range(100)]
    seed_photos_prefix(PREFIX + 'many/', [dict(path=path, filename='x.jpg', star_rating=0) for path in paths])
    _rate(edition_client, 4, *paths)
    for url in (UNDO, REDO):
        steps = [_press(edition_client, url) for _ in range(25)]
        assert [step['remaining'] for step in steps] == [2 * left for left in range(24, -1, -1)]
        _refused(edition_client, 404, url=url)
        assert _stars(*paths).count(0) == (50 if url == UNDO else 0)


def test_a_deleted_photo_is_not_left_to_restore(edition_client, batch):
    _rate(edition_client, 4, *batch)
    first = _entries(edition_client)[-1]
    _sql('DELETE FROM photos WHERE path=?', first['changes'][0]['path'])
    assert _press(edition_client)['remaining'] == 5 - 1 - 1


def test_a_changed_part_stops_the_batch(edition_client, photos, batch):
    _rate(edition_client, 1, OLDER)
    _rate(edition_client, 4, *batch)
    middle = _entries(edition_client)[1]
    _sql('UPDATE photos SET star_rating=5 WHERE path=?', middle['changes'][0]['path'])
    assert _press(edition_client)['remaining'] == 4
    _refused(edition_client, 409)
    assert _stars(OLDER) == [1]


# --- An entry too large to revert -----------------------------------------------

def test_an_entry_too_large_to_revert_answers_409_and_blocks_no_older_one(edition_client, photos, seed_photos_prefix, monkeypatch):
    long = PREFIX + 'long/' + 'x' * 400 + '.jpg'
    seed_photos_prefix(PREFIX + 'long/', [dict(path=long, filename='x.jpg', star_rating=0)])
    _rate(edition_client, 1, OLDER)
    _rate(edition_client, 2, long)
    newest, older = _entries(edition_client)
    # A revert records an entry of its own, a little larger than the one it restores.
    monkeypatch.setattr(organization_history, 'MAX_BYTES', 400)
    _refused(edition_client, 409, 'too_large')
    _refused(edition_client, 409, 'too_large', f"/api/organization_history/{newest['id']}/revert")
    assert _stars(OLDER, long) == [1, 2]
    assert edition_client.post(f"/api/organization_history/{older['id']}/revert").status_code == 200
    assert _stars(OLDER, long) == [0, 2]


# --- RAW+JPEG pairs -------------------------------------------------------------

def _pair_stars(key):
    with get_db() as conn:
        row = conn.execute("SELECT value FROM logical_review_fields WHERE asset_id=? AND field='star_rating'", (key,)).fetchone()
        return row and row[0]


@pytest.mark.parametrize('mixed', [False, True], ids=['pair', 'pair and a plain photo'])
def test_a_pair_changed_twice_is_undone_twice_and_redone_twice(edition_client, photos, grouped, mixed):
    jpg, _, key = grouped
    paths = (jpg, OTHER) if mixed else (jpg,)
    original = _pair_stars(key)
    _rate(edition_client, 1, *paths)
    _rate(edition_client, 2, *paths)
    seen = []
    for url in (UNDO, UNDO, REDO, REDO, UNDO, UNDO):
        assert _press(edition_client, url)['changed'] == len(paths)
        seen.append((_pair_stars(key), *(_stars(OTHER) if mixed else ())))
    plain = {original: 0, 1: 1, 2: 2}
    assert seen == [(stars, *([plain[stars]] if mixed else ())) for stars in (1, original, 1, 2, 1, original)]


def test_a_plain_photo_and_the_batch_with_a_pair_undo_across_each_other(edition_client, photos, grouped):
    jpg, _, _ = grouped
    _rate(edition_client, 1, OTHER)
    _rate(edition_client, 2, jpg, OTHER)
    _rate(edition_client, 3, OTHER)
    seen = []
    for url in (UNDO, UNDO, UNDO, REDO, REDO, REDO):
        _press(edition_client, url)
        seen += _stars(OTHER)
    assert seen == [2, 1, 0, 1, 2, 3]


def test_a_changed_input_of_the_pair_still_stops_the_second_undo(edition_client, photos, grouped):
    jpg, raw, _ = grouped
    _rate(edition_client, 1, OLDER)
    _rate(edition_client, 1, jpg)
    _rate(edition_client, 2, jpg)
    _press(edition_client)
    # The physical rating of a file feeds the grouped review: the undo started from another state.
    _sql('UPDATE photos SET star_rating=5 WHERE path=?', raw)
    _refused(edition_client, 409)


# --- A photo moved and relinked --------------------------------------------------

@pytest.fixture
def moved(seed_photos_prefix, tmp_path, monkeypatch):
    """Three photos of one folder, and the relink of the files moved out of it."""
    from PIL import Image
    from db import relink
    from db.connection import DEFAULT_DB_PATH
    root = tmp_path.resolve()
    (root / 'before').mkdir()
    (root / 'after').mkdir()
    old = [str(root / 'before' / name) for name in ('a.jpg', 'b.jpg', 'c.jpg')]
    seed_photos_prefix(str(root), [dict(path=path, filename=os.path.basename(path), star_rating=0) for path in old])

    def move(*paths):
        new = [str(root / 'after' / f'moved-{os.path.basename(path)}') for path in paths]
        for width, path in enumerate(new, 4):
            Image.new('RGB', (width, 4)).save(path, 'JPEG')
        # Relinking checks that the file decodes; no RAW file is at hand here.
        monkeypatch.setattr('utils.manual_face_frame.source_identity', lambda path: '{"w": 4, "h": 4}')
        config = {'viewer': {'scan_directories': [str(root)]}, 'users': {}}
        plan = relink.preview_relinks(DEFAULT_DB_PATH, [dict(old=a, new=b) for a, b in zip(paths, new)], config)
        relink.apply_relinks(DEFAULT_DB_PATH, plan, config, acknowledge_plan=plan['plan_id'], acknowledge_unverified_identity=True)
        return new
    return old, move


def test_a_relinked_photo_takes_its_changes_along(edition_client, moved):
    """Its newest change must not count as gone: the key would then undo an older one, of another photo."""
    (photo, other, _), move = moved
    _rate(edition_client, 1, other)
    _rate(edition_client, 2, photo)
    _rate(edition_client, 3, photo, other)
    assert edition_client.put('/api/photo/gps', json=dict(path=photo, gps_latitude=1, gps_longitude=1)).status_code == 200
    [photo] = move(photo)
    assert [(entry['unavailable'], entry['superseded']) for entry in _entries(edition_client)] == [
        (0, False), (0, False), (0, True), (0, True)]
    paths = [_press(edition_client)['paths'] for _ in range(4)]
    assert [sorted(changed) for changed in paths] == [[photo], sorted([photo, other]), [photo], [other]]
    assert _stars(photo, other) == [0, 0]
    assert [sorted(_press(edition_client, REDO)['paths']) for _ in range(4)] == [sorted(changed) for changed in paths[::-1]]
    assert _stars(photo, other) == [3, 3]


def test_a_relink_does_not_hide_a_change_no_entry_records(edition_client, moved):
    (photo, other, _), move = moved
    _rate(edition_client, 1, other)
    _rate(edition_client, 2, photo)
    _sql('UPDATE photos SET star_rating=5 WHERE path=?', photo)
    move(photo)
    _refused(edition_client, 409)
    assert _stars(other) == [1]


def test_the_stack_of_a_relinked_photo_can_be_undone(edition_client, moved):
    (cover, member, third), move = moved
    _rate(edition_client, 1, third)
    created = edition_client.post('/api/stacks', json=dict(paths=[cover, member], cover_path=cover)).json()['stack']
    response = edition_client.put(f"/api/stacks/{created['id']}", json=dict(paths=[cover, member, third], cover_path=cover, expected_revision=created['revision']))
    assert response.status_code == 200, response.text
    [cover] = move(cover)

    def stack():
        with get_db() as conn:
            return [tuple(row) for row in conn.execute('''SELECT m.photo_path,s.cover_path FROM photo_stack_members m
                JOIN photo_stacks s ON s.id=m.stack_id ORDER BY m.position''')]
    whole = stack()
    assert whole == [(path, cover) for path in (cover, member, third)]
    seen = []
    for url in (UNDO, UNDO, REDO, REDO):
        assert _press(edition_client, url)['kind'] == 'stack'
        seen.append(stack())
    assert seen == [whole[:2], [], whole[:2], whole]
    assert _stars(third) == [1]


@pytest.mark.parametrize('both', [False, True], ids=['the JPEG', 'both files'])
def test_a_relinked_pair_is_undone_twice_and_redone_twice(edition_client, moved, both):
    (jpg, other, _), move = moved
    raw = jpg.replace('.jpg', '.CR2')
    _sql('INSERT INTO photos(path,filename,star_rating) VALUES (?,?,0)', raw, 'a.CR2')
    with get_db() as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        key = logical_assets.create(conn, [jpg, raw], jpg, visibility_sql='1=1')
        logical_review.seed(conn, key, jpg, 1, visibility_sql='1=1')
    try:
        _rate(edition_client, 1, other)
        _rate(edition_client, 2, jpg, other)
        _rate(edition_client, 3, jpg)
        move(jpg, *([raw] if both else []))
        seen = []
        for url in (UNDO, UNDO, REDO, REDO, UNDO):
            assert _press(edition_client, url)['kind'] == 'logical_review'
            seen.append((_pair_stars(key), *_stars(other)))
        assert seen == [(2, 2), (None, 1), (2, 2), (3, 2), (2, 2)]
    finally:
        _sql('DELETE FROM logical_assets WHERE id=?', key)


def test_a_relink_does_not_hide_a_changed_input_of_a_pair(edition_client, moved):
    (jpg, other, _), move = moved
    raw = jpg.replace('.jpg', '.CR2')
    _sql('INSERT INTO photos(path,filename,star_rating) VALUES (?,?,0)', raw, 'a.CR2')
    with get_db() as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        key = logical_assets.create(conn, [jpg, raw], jpg, visibility_sql='1=1')
    try:
        _rate(edition_client, 1, other)
        _rate(edition_client, 2, jpg)
        _sql('UPDATE photos SET star_rating=5 WHERE path=?', raw)
        move(jpg)
        response = edition_client.post(UNDO)
        assert (response.status_code, _pair_stars(key), _stars(other)) == (409, 2, [1])
    finally:
        _sql('DELETE FROM logical_assets WHERE id=?', key)


# --- One entry per culling confirm ----------------------------------------------

def _marked_reviewed(folder):
    """Whether the culling feeds leave the photos of the folder out as already decided."""
    with get_db() as conn:
        return bool(conn.execute('SELECT 1 FROM photos WHERE path LIKE ? AND (burst_reviewed=1 OR similarity_reviewed=1)',
                                 (folder + '%',)).fetchone())


@pytest.mark.parametrize('kind,returns', [('burst', False), ('similar', False), ('lookalike', False), ('scene', True),
                                          ('bracket', True), ('panorama', True)])
def test_one_press_undoes_one_culling_confirm(edition_client, photos, seed_photos_prefix, kind, returns):
    folder = PREFIX + 'cull/'
    paths = [f'{folder}{index}.jpg' for index in range(4)]
    group = dict(burst_group_id=476) if kind == 'burst' else (
        dict(sequence_kind=kind, sequence_group_id=476) if kind in ('bracket', 'panorama') else {})
    seed_photos_prefix(folder, [dict(path=path, filename=path[-5:], star_rating=3, is_rejected=0, is_kept=0, **group) for path in paths])

    def flags():
        with get_db() as conn:
            return [tuple(row) for row in conn.execute(
                'SELECT star_rating,is_rejected,is_kept FROM photos WHERE path LIKE ? ORDER BY path', (folder + '%',))]
    before = flags()
    try:
        response = edition_client.post('/api/culling-groups/confirm', json=dict(type=kind, group_id=476, paths=paths, keep_paths=paths[:2]))
        assert response.status_code == 200, response.text
        confirmed = flags()
        assert [row[1:] for row in confirmed] == [(0, 1), (0, 1), (1, 0), (1, 0)]
        [entry] = _entries(edition_client)
        assert entry['photos'] == 4
        assert entry['stays_reviewed'] is not returns
        undone = _press(edition_client)
        assert undone['changed'] == 4
        assert flags() == before
        # Nothing takes the reviewed mark back, so the answer has to say when there is one.
        assert _marked_reviewed(folder) is not returns
        assert undone['stays_reviewed'] is not returns
        assert _entries(edition_client)[0]['stays_reviewed'] is False
        redone = _press(edition_client, REDO)
        assert (redone['changed'], redone['stays_reviewed']) == (4, False)
        assert flags() == confirmed
        assert _press(edition_client)['stays_reviewed'] is not returns
    finally:
        _sql('DELETE FROM comparisons WHERE photo_a_path LIKE ? OR photo_b_path LIKE ?', folder + '%', folder + '%')


def _shoot(seed, *extra, burst=True, date='1976:04:07 10:00:0'):
    """One scene of a date of its own, or two bursts with the paths in ``extra`` added to the first."""
    folder = PREFIX + 'sweep/'
    paths = [f'{folder}{index}.jpg' for index in range(4)]
    seed(folder, [dict(path=path, filename=path[-5:], star_rating=0, is_rejected=0, is_kept=0, aggregate=9 - 3 * (index % 2),
                       date_taken=f'{date}{index}', burst_group_id=47600 + index // 2 if burst else None) for index, path in enumerate(paths)])
    for path in extra:
        _sql('UPDATE photos SET burst_group_id=47600,date_taken=?,aggregate=1 WHERE path=?', date + '1', path)
    return folder, paths


@pytest.mark.parametrize('kind,returns', [('burst', False), ('scene', True)])
def test_a_sweep_says_whether_it_marked_groups_as_reviewed(edition_client, photos, seed_photos_prefix, kind, returns):
    folder, _ = _shoot(seed_photos_prefix, burst=kind == 'burst')
    try:
        response = edition_client.post('/api/culling/auto', json=dict(dry_run=False, strictness=100, group_by=kind, date_from='1976-04-07',
                                                                      date_to='1976-04-07'))
        assert response.status_code == 200, response.text
        [entry] = _entries(edition_client)
        assert entry['photos'] == 4
        assert _marked_reviewed(folder) is entry['stays_reviewed'] is not returns
        assert _press(edition_client)['stays_reviewed'] is not returns
    finally:
        _sql('DELETE FROM comparisons WHERE photo_a_path LIKE ? OR photo_b_path LIKE ?', folder + '%', folder + '%')


def test_a_confirm_with_a_pair_says_that_the_group_stays_reviewed(edition_client, photos, seed_photos_prefix, grouped):
    jpg, raw, _ = grouped
    folder, paths = _shoot(seed_photos_prefix, jpg, raw)
    try:
        response = edition_client.post('/api/culling-groups/confirm', json=dict(
            type='burst', group_id=47600, paths=[*paths[:2], jpg, raw], keep_paths=paths[:1]))
        assert response.status_code == 200, response.text
        [entry] = _entries(edition_client)
        assert (entry['kind'], entry['stays_reviewed']) == ('logical_review', True)
        for url, stays in ((UNDO, True), (REDO, False), (UNDO, True)):
            assert _press(edition_client, url)['stays_reviewed'] is stays
    finally:
        _sql('DELETE FROM comparisons WHERE photo_a_path LIKE ? OR photo_b_path LIKE ?', PREFIX + '%', PREFIX + '%')
