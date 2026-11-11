"""Each history entry says what recorded it, so a client can tell undo from redo.

A revert records the state it replaced as a new entry. Reverting an action
records an 'undo'; reverting that 'undo' records a 'redo', which a further
revert treats like an action again.
"""
import sqlite3

import pytest

from api.database import get_db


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

    assert edition_client.post(f"/api/organization_history/{action['id']}/revert").json() == {'changed': 1}
    assert _gps(path) == (1, 2, 0)
    undo, reverted_action = _entries(edition_client)
    assert reverted_action['id'] == action['id'] and reverted_action['reverted'] is True
    assert (undo['origin'], undo['reverted']) == ('undo', False)
    assert undo['id'] > action['id']
    # The undo entry holds the state the revert replaced, so reverting it is the redo.
    assert undo['changes'][0]['before'] == [3, 4, 1] and undo['changes'][0]['after'] == [1, 2, 0]

    assert edition_client.post(f"/api/organization_history/{undo['id']}/revert").json() == {'changed': 1}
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


def test_upgrade_adds_origin_and_reads_old_entries_as_actions(tmp_path):
    from db.organization_history import init_schema
    conn = sqlite3.connect(tmp_path / 'old.db')
    conn.execute('CREATE TABLE photos(path TEXT PRIMARY KEY,star_rating INTEGER,is_favorite INTEGER,is_rejected INTEGER,is_kept INTEGER,gps_latitude REAL,gps_longitude REAL,gps_manually_set INTEGER,date_taken TEXT,date_manually_set INTEGER)')
    conn.execute('CREATE TABLE user_preferences(user_id TEXT,photo_path TEXT,star_rating INTEGER,is_favorite INTEGER,is_rejected INTEGER,is_kept INTEGER,PRIMARY KEY(user_id,photo_path))')
    # The table as shipped before the origin column.
    conn.execute("""CREATE TABLE organization_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL, kind TEXT NOT NULL,
        scope TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        payload TEXT NOT NULL CHECK(length(CAST(payload AS BLOB)) <= 1048576),
        part INTEGER NOT NULL, parts INTEGER NOT NULL, reverted INTEGER NOT NULL DEFAULT 0)""")
    conn.execute("INSERT INTO organization_history(owner,kind,scope,payload,part,parts) VALUES ('','gps','','[]',1,1)")
    init_schema(conn)
    init_schema(conn)  # idempotent on the upgraded table
    assert conn.execute('SELECT origin FROM organization_history').fetchall() == [('action',)]
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO organization_history(owner,kind,scope,payload,part,parts,origin) VALUES ('','gps','','[]',1,1,'other')")
    conn.close()


def test_logical_restore_records_undo_then_redo(tmp_path):
    from db import logical_assets as assets, logical_review as review, logical_history as history
    from db.organization_history import init_schema
    labels = {'/a.jpg': dict(star_rating=5, is_favorite=0, is_rejected=0, is_kept=1),
              '/a.CR2': dict(star_rating=2, is_favorite=0, is_rejected=1, is_kept=0)}
    conn = sqlite3.connect(tmp_path / 'logical.db')
    conn.execute('CREATE TABLE photos(path TEXT PRIMARY KEY,star_rating INTEGER,is_favorite INTEGER,is_rejected INTEGER,is_kept INTEGER,gps_latitude REAL,gps_longitude REAL,gps_manually_set INTEGER,date_taken TEXT,date_manually_set INTEGER)')
    conn.execute('CREATE TABLE user_preferences(user_id TEXT,photo_path TEXT,star_rating INTEGER,is_favorite INTEGER,is_rejected INTEGER,is_kept INTEGER,PRIMARY KEY(user_id,photo_path))')
    assets.init_schema(conn)
    review.init_schema(conn)
    init_schema(conn)
    conn.executemany('INSERT INTO photos(path,star_rating,is_favorite,is_rejected,is_kept) VALUES (?,?,?,?,?)',
                     [(path, *values.values()) for path, values in labels.items()])
    conn.commit()
    conn.execute('BEGIN IMMEDIATE')
    key = assets.create(conn, list(labels), '/a.jpg', visibility_sql='1=1')
    review.seed(conn, key, '/a.jpg', 1, visibility_sql='1=1')
    before = history.capture(conn, key, 'alice', labels)
    review.set_fields(conn, key, 'alice', before['group_revision'], before['revision'], {'star_rating': 4},
                      origin='user', visibility_sql='1=1', file_labels=labels, input_token=before['input_token'])
    [entry] = history.record(conn, 'alice', 'alice', {key: before}, {key: history.capture(conn, key, 'alice', labels)})
    history.restore(conn, 'alice', 'alice', entry, labels, visibility_sql='1=1')
    undo = conn.execute('SELECT id,origin FROM organization_history ORDER BY id DESC LIMIT 1').fetchone()
    assert undo[1] == 'undo'
    history.restore(conn, 'alice', 'alice', undo[0], labels, visibility_sql='1=1')
    assert review.read(conn, key, 'alice', labels)['values']['star_rating'] == 4
    assert conn.execute('SELECT origin,reverted FROM organization_history ORDER BY id').fetchall() == [
        ('action', 1), ('undo', 1), ('redo', 0)]
    conn.commit()
    conn.close()
