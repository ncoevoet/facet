"""Each history entry says what recorded it, so a client can tell undo from redo.

A revert records the state it replaced as a new entry. Reverting an action
records an 'undo'; reverting that 'undo' records a 'redo', which a further
revert treats like an action again.
"""
import json
import sqlite3

import pytest

from api.database import get_db
from db import logical_assets, logical_review
from db.schema import init_database


@pytest.fixture(autouse=True)
def _clean_history():
    """The API tests share the session DB; start and leave it without history rows."""
    with get_db() as conn, conn:
        conn.execute('DELETE FROM organization_history')
    yield
    with get_db() as conn, conn:
        conn.execute('DELETE FROM organization_history')


def _gps(path):
    with get_db() as conn:
        return tuple(conn.execute('SELECT gps_latitude,gps_longitude,gps_manually_set FROM photos WHERE path=?', (path,)).fetchone())


def _entries(client):
    response = client.get('/api/organization_history')
    assert response.status_code == 200
    return response.json()['entries']


def test_revert_chain_records_undo_then_redo(edition_client, seed_photos_prefix):
    path = '/history-redo/a.jpg'
    seed_photos_prefix('/history-redo/', [dict(path=path, filename='a.jpg', gps_latitude=1, gps_longitude=2, gps_manually_set=0)])
    assert edition_client.put('/api/photo/gps', json=dict(path=path, gps_latitude=3, gps_longitude=4)).status_code == 200
    [action] = _entries(edition_client)
    assert (action['origin'], action['reverted']) == ('action', False)

    assert edition_client.post(f"/api/organization_history/{action['id']}/revert").json() == {'changed': 1, 'paths': [path], 'unavailable': 0, 'stays_reviewed': False}
    assert _gps(path) == (1, 2, 0)
    undo, reverted_action = _entries(edition_client)
    assert reverted_action['id'] == action['id'] and reverted_action['reverted'] is True
    assert (undo['origin'], undo['reverted']) == ('undo', False)
    assert undo['id'] > action['id']
    # The undo entry holds the state the revert replaced, so reverting it is the redo.
    assert undo['changes'][0]['before'] == [3, 4, 1] and undo['changes'][0]['after'] == [1, 2, 0]

    assert edition_client.post(f"/api/organization_history/{undo['id']}/revert").json() == {'changed': 1, 'paths': [path], 'unavailable': 0, 'stays_reviewed': False}
    assert _gps(path) == (3, 4, 1)
    redo = _entries(edition_client)[0]
    assert (redo['origin'], redo['reverted']) == ('redo', False)

    # Undoing a redo is an undo again, not a redo.
    assert edition_client.post(f"/api/organization_history/{redo['id']}/revert").status_code == 200
    assert _gps(path) == (1, 2, 0)
    assert [(e['origin'], e['reverted']) for e in _entries(edition_client)] == [
        ('undo', False), ('redo', True), ('undo', True), ('action', True)]


def test_redo_refuses_when_photos_changed_since_the_undo(edition_client, seed_photos_prefix):
    path = '/history-redo/b.jpg'
    seed_photos_prefix('/history-redo/', [dict(path=path, filename='b.jpg', gps_latitude=1, gps_longitude=2, gps_manually_set=0)])
    assert edition_client.put('/api/photo/gps', json=dict(path=path, gps_latitude=3, gps_longitude=4)).status_code == 200
    [action] = _entries(edition_client)
    assert edition_client.post(f"/api/organization_history/{action['id']}/revert").status_code == 200
    undo = _entries(edition_client)[0]
    assert edition_client.put('/api/photo/gps', json=dict(path=path, gps_latitude=5, gps_longitude=6)).status_code == 200
    refused = edition_client.post(f"/api/organization_history/{undo['id']}/revert")
    assert refused.status_code == 409
    assert refused.json()['detail'] == 'Photos changed since this action; nothing was restored'
    assert _gps(path) == (5, 6, 1)
    assert [e['origin'] for e in _entries(edition_client)] == ['action', 'undo', 'action']


def test_review_revert_in_user_scope_records_undo(edition_client, seed_photos_prefix):
    path = '/history-redo/c.jpg'
    seed_photos_prefix('/history-redo/', [dict(path=path, filename='c.jpg')])
    assert edition_client.post('/api/photos/batch_review', json=dict(photo_paths=[path], decision='kept')).status_code == 200
    action = _entries(edition_client)[0]
    assert (action['kind'], action['origin']) == ('review', 'action')
    assert edition_client.post(f"/api/organization_history/{action['id']}/revert").status_code == 200
    assert [(e['kind'], e['origin']) for e in _entries(edition_client)] == [('review', 'undo'), ('review', 'action')]


@pytest.mark.parametrize('target', ['paths', 'filters'])
@pytest.mark.parametrize('route,body,changed', [
    ('batch_rating', {'rating': 2}, (2, 0, 0, 0)),
    ('batch_favorite', {}, (4, 1, 0, 0)),
    ('batch_reject', {}, (0, 0, 1, 0)),
    ('batch_review', {'decision': 'kept'}, (4, 0, 0, 1)),
    ('batch_review', {'decision': 'rejected'}, (0, 0, 1, 0)),
])
def test_a_batch_names_its_entry_so_its_own_undo_counts_as_an_undo(edition_client, seed_photos_prefix, target, route, body, changed):
    prefix = '/history-redo/batch/'
    paths = [prefix + name for name in ('a.jpg', 'b.jpg')]
    seed_photos_prefix(prefix, [dict(path=p, filename=p[-5:], camera_model='HistoryRedoCam', star_rating=0) for p in paths])

    def flags():
        with get_db() as conn:
            return [tuple(r) for r in conn.execute(
                'SELECT star_rating,is_favorite,is_rejected,is_kept FROM photos WHERE path LIKE ? ORDER BY path', (prefix + '%',))]
    assert edition_client.post('/api/photos/batch_rating', json=dict(photo_paths=paths, rating=4)).status_code == 200
    earlier = _entries(edition_client)[0]['id']

    scope = dict(photo_paths=paths) if target == 'paths' else dict(filters=dict(camera='HistoryRedoCam'))
    entry = edition_client.post(f'/api/photos/{route}', json={**scope, **body}).json()['undo_entry_id']
    assert entry == _entries(edition_client)[0]['id'] and entry != earlier
    assert flags() == [changed] * 2
    assert edition_client.post(f'/api/organization_history/{entry}/revert').status_code == 200
    assert flags() == [(4, 0, 0, 0)] * 2
    undo = _entries(edition_client)[0]
    assert undo['origin'] == 'undo'

    # Redo brings the batch back, and undoing it again leaves the change before it next in line.
    assert edition_client.post(f"/api/organization_history/{undo['id']}/revert").status_code == 200
    assert flags() == [changed] * 2
    assert edition_client.post(f"/api/organization_history/{_entries(edition_client)[0]['id']}/revert").status_code == 200
    target_entry = next(e for e in _entries(edition_client) if not e['reverted'] and e['origin'] != 'undo')
    assert target_entry['id'] == earlier
    assert edition_client.post(f'/api/organization_history/{earlier}/revert').status_code == 200
    assert flags() == [(0, 0, 0, 0)] * 2


def test_a_batch_that_changes_nothing_names_no_entry(edition_client, seed_photos_prefix):
    path = '/history-redo/same.jpg'
    seed_photos_prefix('/history-redo/', [dict(path=path, filename='same.jpg', star_rating=2)])
    result = edition_client.post('/api/photos/batch_rating', json=dict(photo_paths=[path], rating=2)).json()
    assert result == {'success': True, 'count': 1}
    assert _entries(edition_client) == []


def test_upgrade_adds_origin_and_reads_old_entries_as_actions(tmp_path):
    from db.organization_history import init_schema
    database = str(tmp_path / 'old.db')
    init_database(database)
    conn = sqlite3.connect(database)
    # The table as shipped before the origin column.
    conn.execute('DROP TABLE organization_history')
    conn.execute("""CREATE TABLE organization_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL, kind TEXT NOT NULL,
        scope TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        payload TEXT NOT NULL CHECK(length(CAST(payload AS BLOB)) <= 1048576),
        part INTEGER NOT NULL, parts INTEGER NOT NULL, reverted INTEGER NOT NULL DEFAULT 0)""")
    conn.execute("INSERT INTO organization_history(owner,kind,scope,payload,part,parts) VALUES ('','gps','','[]',1,1)")
    init_schema(conn)
    init_schema(conn)  # idempotent on the upgraded table
    assert conn.execute('SELECT origin,reverts,stays_reviewed FROM organization_history').fetchall() == [('action', None, 0)]
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO organization_history(owner,kind,scope,payload,part,parts,origin) VALUES ('','gps','','[]',1,1,'other')")
    conn.close()


def test_logical_restore_records_undo_then_redo(tmp_path):
    from db import logical_history as history
    labels = {'/a.jpg': dict(star_rating=5, is_favorite=0, is_rejected=0, is_kept=1),
              '/a.CR2': dict(star_rating=2, is_favorite=0, is_rejected=1, is_kept=0)}
    database = str(tmp_path / 'logical.db')
    init_database(database)
    conn = sqlite3.connect(database)
    conn.executemany('INSERT INTO photos(path,star_rating,is_favorite,is_rejected,is_kept) VALUES (?,?,?,?,?)',
                     [(path, *values.values()) for path, values in labels.items()])
    conn.commit()
    conn.execute('BEGIN IMMEDIATE')
    key = logical_assets.create(conn, list(labels), '/a.jpg', visibility_sql='1=1')
    logical_review.seed(conn, key, '/a.jpg', 1, visibility_sql='1=1')
    before = history.capture(conn, key, 'alice', labels)
    logical_review.set_fields(conn, key, 'alice', before['group_revision'], before['revision'], {'star_rating': 4},
                              origin='user', visibility_sql='1=1', file_labels=labels, input_token=before['input_token'])
    [entry] = history.record(conn, 'alice', 'alice', {key: before}, {key: history.capture(conn, key, 'alice', labels)})
    history.restore(conn, 'alice', 'alice', entry, labels, visibility_sql='1=1')
    undo = conn.execute('SELECT id,origin FROM organization_history ORDER BY id DESC LIMIT 1').fetchone()
    assert undo[1] == 'undo'
    history.restore(conn, 'alice', 'alice', undo[0], labels, visibility_sql='1=1')
    assert logical_review.read(conn, key, 'alice', labels)['values']['star_rating'] == 4
    assert conn.execute('SELECT origin,reverted,reverts FROM organization_history ORDER BY id').fetchall() == [
        ('action', 1, None), ('undo', 1, entry), ('redo', 0, undo[0])]
    conn.commit()
    conn.close()


# --- Revert chains: consecutive undos and redos on the same photo ---------------

def _rate(client, path, rating):
    assert client.post('/api/photos/batch_rating', json=dict(photo_paths=[path], rating=rating)).status_code == 200


def _stars(path):
    with get_db() as conn:
        return conn.execute('SELECT star_rating FROM photos WHERE path=?', (path,)).fetchone()[0]


def _undo(client):
    """Restore, in the dialog, the newest entry still restorable that is not an undo."""
    target = next(e for e in _entries(client) if not e['superseded'] and e['origin'] != 'undo')
    return client.post(f"/api/organization_history/{target['id']}/revert")


def _redo(client):
    """Restore, in the dialog, the newest undo still restorable."""
    target = next(e for e in _entries(client) if e['origin'] == 'undo' and not e['superseded'])
    return client.post(f"/api/organization_history/{target['id']}/revert")


@pytest.mark.parametrize('ratings', [(3, 4), (3, 4, 5)])
def test_consecutive_undos_on_one_photo_walk_back_to_the_original(edition_client, seed_photos_prefix, ratings):
    path = '/history-chain/a.jpg'
    seed_photos_prefix('/history-chain/', [dict(path=path, filename='a.jpg', star_rating=0)])
    for rating in ratings:
        _rate(edition_client, path, rating)
    for expected in reversed((0, *ratings[:-1])):
        response = _undo(edition_client)
        assert response.status_code == 200, response.text
        assert _stars(path) == expected


def test_undo_undo_redo_redo_returns_to_the_latest_rating(edition_client, seed_photos_prefix):
    path = '/history-chain/b.jpg'
    seed_photos_prefix('/history-chain/', [dict(path=path, filename='b.jpg', star_rating=0)])
    _rate(edition_client, path, 3)
    _rate(edition_client, path, 4)
    for step, expected in ((_undo, 3), (_undo, 0), (_redo, 3), (_redo, 4)):
        response = step(edition_client)
        assert response.status_code == 200, response.text
        assert _stars(path) == expected
    # And back down again through the redone entries.
    assert _undo(edition_client).status_code == 200 and _stars(path) == 3
    assert _undo(edition_client).status_code == 200 and _stars(path) == 0


def test_an_external_write_after_the_undo_still_refuses(edition_client, seed_photos_prefix):
    path = '/history-chain/c.jpg'
    seed_photos_prefix('/history-chain/', [dict(path=path, filename='c.jpg', star_rating=0)])
    _rate(edition_client, path, 3)
    _rate(edition_client, path, 4)
    assert _undo(edition_client).status_code == 200
    with get_db() as conn, conn:
        # Changed and changed back: the value matches, the revision does not.
        conn.execute('UPDATE photos SET star_rating=5 WHERE path=?', (path,))
        conn.execute('UPDATE photos SET star_rating=3 WHERE path=?', (path,))
    refused = _undo(edition_client)
    assert refused.status_code == 409
    assert refused.json()['detail'] == 'Photos changed since this action; nothing was restored'
    assert _stars(path) == 3


def test_an_external_write_between_the_two_actions_still_refuses(edition_client, seed_photos_prefix):
    path = '/history-chain/d.jpg'
    seed_photos_prefix('/history-chain/', [dict(path=path, filename='d.jpg', star_rating=0)])
    _rate(edition_client, path, 3)
    with get_db() as conn, conn:
        conn.execute('UPDATE photos SET star_rating=1 WHERE path=?', (path,))
        conn.execute('UPDATE photos SET star_rating=3 WHERE path=?', (path,))
    _rate(edition_client, path, 4)
    assert _undo(edition_client).status_code == 200
    assert _stars(path) == 3
    first = _entries(edition_client)[-1]
    assert first['superseded'] is True, 'the second action did not start where the first one ended'
    assert edition_client.post(f"/api/organization_history/{first['id']}/revert").status_code == 409
    assert _stars(path) == 3


def test_a_later_ordinary_change_back_is_not_crossed(edition_client, seed_photos_prefix):
    path = '/history-chain/e.jpg'
    seed_photos_prefix('/history-chain/', [dict(path=path, filename='e.jpg', star_rating=0)])
    _rate(edition_client, path, 3)
    first = _entries(edition_client)[0]
    _rate(edition_client, path, 4)
    _rate(edition_client, path, 3)
    # The value is back to what the first action left, but by a new action, not an undo.
    assert edition_client.post(f"/api/organization_history/{first['id']}/revert").status_code == 409
    assert _stars(path) == 3


def test_list_stops_calling_an_entry_superseded_once_later_ones_were_undone(edition_client, seed_photos_prefix):
    path = '/history-chain/g.jpg'
    seed_photos_prefix('/history-chain/', [dict(path=path, filename='g.jpg', star_rating=0)])
    _rate(edition_client, path, 3)
    _rate(edition_client, path, 4)
    assert [e['superseded'] for e in _entries(edition_client)] == [False, True]
    assert _undo(edition_client).status_code == 200
    # Newest first: the undo entry, the reverted 4 (its own undo supersedes it), the 3 (restorable again).
    assert [(e['origin'], e['reverted'], e['superseded']) for e in _entries(edition_client)] == [
        ('undo', False, False), ('action', True, True), ('action', False, False)]
    _rate(edition_client, path, 5)
    assert _entries(edition_client)[-1]['superseded'] is True


# --- The list and the restore agree ---------------------------------------------

@pytest.fixture
def group_photos(seed_photos_prefix):
    """Factory: make one grouped photo of a RAW and its JPEG."""
    keys = []

    def group(jpg, raw):
        with get_db() as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            keys.append(logical_assets.create(conn, [jpg, raw], jpg, visibility_sql='1=1'))
            logical_review.seed(conn, keys[-1], jpg, 1, visibility_sql='1=1')
    yield group
    with get_db() as conn, conn:
        conn.executemany('DELETE FROM logical_assets WHERE id=?', [(key,) for key in keys])


def _forget_from_revision(entry_ids):
    """Leave these entries as a version before from_revision recorded them."""
    with get_db() as conn, conn:
        for entry_id in entry_ids:
            payload = conn.execute('SELECT payload FROM organization_history WHERE id=?', (entry_id,)).fetchone()[0]
            changes = [{k: v for k, v in c.items() if k != 'from_revision'} for c in json.loads(payload)]
            conn.execute('UPDATE organization_history SET payload=? WHERE id=?', (json.dumps(changes), entry_id))


# Each history: its steps, then what the list says of every entry, newest first, as
# "origin" for a restorable entry and "-origin" for a superseded one. A step is a rating
# as (photos, stars), 'undo', 'redo', a location as ('gps', latitude), 'upgrade' (all
# entries so far were recorded by an older version) or 'edit' (a write that no entry
# records). "a", "b" and "c" are plain photos, "G" is a grouped RAW and JPEG.
HISTORIES = {
    'one change': ([('a', 1)], 'action'),
    'a later change': ([('a', 1), ('a', 2)], 'action -action'),
    'the later change undone': ([('a', 1), ('a', 2), 'undo'], 'undo -action action'),
    'undone, then redone': ([('a', 1), ('a', 2), 'undo', 'redo'], 'redo -undo -action -action'),
    'undone, redone, undone': (
        [('a', 1), ('a', 2), 'undo', 'redo', 'undo'], 'undo -redo -undo -action action'),
    'both undone': ([('a', 1), ('a', 2), 'undo', 'undo'], 'undo -undo -action -action'),
    'both undone, one redone': (
        [('a', 1), ('a', 2), 'undo', 'undo', 'redo'], 'redo -undo undo -action -action'),
    'a new change after an undo': ([('a', 1), ('a', 2), 'undo', ('a', 3)], 'action -undo -action -action'),
    'a later batch sharing one photo': ([('ab', 1), ('bc', 2)], 'action -action'),
    'the later batch undone': ([('ab', 1), ('bc', 2), 'undo'], 'undo -action action'),
    'only one of two later changes undone': (
        [('ab', 1), ('a', 2), ('b', 3), 'undo'], 'undo -action action -action'),
    'unrelated photos and kinds': ([('a', 1), ('b', 2), ('gps', 3)], 'action action action'),
    'locations undone, then redone': ([('gps', 1), ('gps', 2), 'undo', 'redo'], 'redo -undo -action -action'),
    'an unrecorded write in between': ([('a', 1), 'edit', ('a', 2), 'undo'], 'undo -action -action'),
    'old entries': ([('a', 1), ('a', 2), 'upgrade'], 'action -action'),
    'an old later change undone': ([('a', 1), ('a', 2), 'upgrade', 'undo'], 'undo -action -action'),
    'an old entry before a new change undone': ([('a', 1), 'upgrade', ('a', 2), 'undo'], 'undo -action action'),
    'grouped photo': ([('G', 1), ('G', 2)], 'action -action'),
    'grouped photo, the later change undone': ([('G', 1), ('G', 2), 'undo'], 'undo -action action'),
    'grouped photo, both undone': ([('G', 1), ('G', 2), 'undo', 'undo'], 'undo -undo -action -action'),
    'grouped photo, both undone, one redone': (
        [('G', 1), ('G', 2), 'undo', 'undo', 'redo'], 'redo -undo undo -action -action'),
    'grouped photo, an old later change undone': ([('G', 1), ('G', 2), 'upgrade', 'undo'], 'undo -action -action'),
    'grouped photo, undone, then redone': ([('G', 1), 'undo', 'redo'], 'redo -undo -action'),
    'a plain change, then a batch with a group': ([('a', 1), ('Ga', 2)], 'action -action'),
    'a plain change, then that batch undone': ([('a', 1), ('Ga', 2), 'undo'], 'undo -action action'),
    'a batch with a group, then a plain change': ([('Ga', 1), ('a', 2)], 'action -action'),
    'a batch with a group, the plain change undone': ([('Ga', 1), ('a', 2), 'undo'], 'undo -action action'),
}


@pytest.mark.parametrize('steps,expected', HISTORIES.values(), ids=HISTORIES)
def test_an_entry_is_restorable_exactly_when_the_list_does_not_call_it_superseded(
        edition_client, seed_photos_prefix, group_photos, steps, expected):
    def play(folder):
        paths = {name: f'{folder}{name}.jpg' for name in 'abcG'}
        seed_photos_prefix(folder, [dict(path=path, filename=path[len(folder):], star_rating=0)
                                    for path in (*paths.values(), f'{folder}G.CR2')])
        group_photos(paths['G'], f'{folder}G.CR2')
        with get_db() as conn, conn:
            conn.execute('DELETE FROM organization_history')
        for step in steps:
            if step == 'upgrade':
                _forget_from_revision([e['id'] for e in _entries(edition_client)])
            elif step == 'edit':
                with get_db() as conn, conn:
                    for stars in (5, 1):
                        conn.execute('UPDATE photos SET star_rating=? WHERE path=?', (stars, paths['a']))
            elif step in ('undo', 'redo'):
                response = {'undo': _undo, 'redo': _redo}[step](edition_client)
                assert response.status_code == 200, response.text
            elif step[0] == 'gps':
                assert edition_client.put('/api/photo/gps', json=dict(
                    path=paths['a'], gps_latitude=step[1], gps_longitude=0)).status_code == 200
            else:
                assert edition_client.post('/api/photos/batch_rating', json=dict(
                    photo_paths=[paths[name] for name in step[0]], rating=step[1])).status_code == 200
        return _entries(edition_client)

    # A restore changes the history, so each entry is tried on its own copy of it.
    for index, label in enumerate(expected.split()):
        entries = play(f'/history-agree/{index}/')
        assert ' '.join('-' * e['superseded'] + e['origin'] for e in entries) == expected
        assert all(e['restorable'] is not e['superseded'] for e in entries)
        response = edition_client.post(f"/api/organization_history/{entries[index]['id']}/revert")
        assert response.status_code == (409 if label.startswith('-') else 200), (label, response.text)


def test_restoring_a_batch_reads_the_later_entries_once_and_only_when_needed(edition_client, seed_photos_prefix):
    from db.organization_history import can_restore, snapshot
    paths = [f'/history-chain/{name}.jpg' for name in 'xyz']
    seed_photos_prefix('/history-chain/', [dict(path=path, filename=path[-5:], star_rating=0) for path in paths])

    def history_reads():
        with get_db() as conn:
            entry = conn.execute("SELECT * FROM organization_history WHERE origin='action' ORDER BY id LIMIT 1").fetchone()
            statements = []
            conn.set_trace_callback(statements.append)
            assert can_restore(conn, entry, json.loads(entry['payload']), snapshot(conn, entry['kind'], entry['scope'], paths))
            return sum('FROM organization_history' in statement for statement in statements)
    for rating in (3, 4):
        assert edition_client.post('/api/photos/batch_rating', json=dict(photo_paths=paths, rating=rating)).status_code == 200
        if rating == 3:
            assert history_reads() == 0
    assert _undo(edition_client).status_code == 200
    assert history_reads() == 1
