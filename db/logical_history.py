"""Private logical review receipts; caller owns authorization and transaction.

Uses the existing private organization_history table (excluded from viewer
exports). Restores sparse authority, never physical photo/preference labels.
API/list/UI integration is separate from this storage layer.
"""
import json
import sqlite3

from db import logical_review as review
from db.logical_assets import AssetConflict, _members
from db.organization_history import (
    MAX_BYTES, MAX_ENTRIES, MAX_PHOTOS, can_restore, revert_origin, snapshot, split_parts, store_parts, FIELDS as PHYSICAL_FIELDS,
)

FIELDS = ('star_rating', 'is_favorite', 'is_rejected', 'is_kept')


def capture(conn, asset_id, owner, file_labels):
    state = review.read(conn, asset_id, owner, file_labels)
    group = conn.execute('SELECT revision FROM logical_assets WHERE id=?', (asset_id,)).fetchone()
    members = [row[0] for row in conn.execute(
        'SELECT photo_path FROM logical_asset_members WHERE asset_id=? ORDER BY position', (asset_id,))]
    if group is None or not members or not set(members) <= file_labels.keys():
        raise AssetConflict('Logical review unavailable')
    overrides = [list(row) for row in conn.execute(
        'SELECT field,value,origin FROM logical_review_fields WHERE asset_id=? AND owner=? ORDER BY field', (asset_id, owner))]
    return dict(asset_id=asset_id, owner=owner, path=members[0], group_revision=group[0],
                revision=state['revision'], input_token=state['input_token'],
                values=[state['values'][field] for field in FIELDS], overrides=overrides)


def expected_inputs(conn, change, owner):
    """The group revision and input token that a restore of ``change`` needs, in the group as it is now."""
    members = [row[0] for row in conn.execute('SELECT photo_path FROM logical_asset_members WHERE asset_id=?', (change['asset_id'],))]
    # As the API reads them: an account without a row for a file, or with an empty field in it, has no label there.
    labels = {path: dict(zip(PHYSICAL_FIELDS['review'], [value or 0 if owner else value for value in state['values']]))
              for path, state in snapshot(conn, 'review', owner, members).items()}
    group = conn.execute('SELECT revision FROM logical_assets WHERE id=?', (change['asset_id'],)).fetchone()
    return group[0], review.read(conn, change['asset_id'], owner, labels, change['override_after'])['input_token']


def record(conn, actor, owner, before, after, *, physical_before=None, origin='action', reverts=None, stays_reviewed=False):
    if not conn.in_transaction or not isinstance(actor, str) or not isinstance(owner, str):
        raise AssetConflict('A scoped history transaction is required')
    changes = []
    for key, old in before.items():
        new = after[key]
        if old['owner'] != owner or new['owner'] != owner or old['asset_id'] != key or new['asset_id'] != key:
            raise AssetConflict('Logical history scope changed')
        if old['revision'] == new['revision'] and old['overrides'] == new['overrides']:
            continue
        changes.append(dict(path=new['path'], asset_id=key, before=old['values'], after=new['values'],
                            override_before=old['overrides'], override_after=new['overrides'],
                            group_revision=new['group_revision'], revision=new['revision'], from_revision=old['revision'],
                            input_token=new['input_token']))
    physical_before = physical_before or {}
    physical_after = snapshot(conn, 'review', owner, list(physical_before))
    for path, old in physical_before.items():
        new = physical_after.get(path)
        if new is None:
            raise AssetConflict('Physical review disappeared')
        if old['values'] != new['values']:
            changes.append(dict(path=path, before=old['values'], after=new['values'], revision=new['revision'], from_revision=old['revision']))
    if not changes:
        return []
    try:
        parts = split_parts(changes, max_photos=MAX_PHOTOS, max_bytes=MAX_BYTES)
    except ValueError as exc:
        raise AssetConflict('Logical history entry is too large') from exc
    with review._transaction(conn):
        return store_parts(conn, actor, 'logical_review', owner, parts, max_entries=MAX_ENTRIES, origin=origin, reverts=reverts,
                           stays_reviewed=stays_reviewed)


def restore(conn, actor, owner, entry_id, file_labels, *, visibility_sql, visibility_params=(), left_out=frozenset()):
    """Preflight every member/clock/input before restoring one receipt, but for the photos ``left_out`` names."""
    if not conn.in_transaction:
        raise AssetConflict('A history write transaction is required')
    cursor = conn.cursor()
    cursor.row_factory = sqlite3.Row
    entry = cursor.execute("SELECT * FROM organization_history WHERE id=? AND owner=? AND scope=? AND kind='logical_review'",
                           (entry_id, actor, owner)).fetchone()
    if not entry:
        raise AssetConflict('Logical history entry unavailable')
    changes = [change for change in json.loads(entry['payload']) if change['path'] not in left_out]
    current = {}
    physical = [change for change in changes if 'asset_id' not in change]
    paths = [change['path'] for change in physical]
    physical_current = snapshot(conn, 'review', owner, paths)
    for change in physical:
        now = physical_current.get(change['path'])
        visible = conn.execute(f'SELECT 1 FROM photos WHERE path=? AND ({visibility_sql})',
                               [change['path'], *visibility_params]).fetchone()
        grouped = conn.execute('SELECT 1 FROM logical_asset_members WHERE photo_path=?', [change['path']]).fetchone()
        if not visible or grouped or now is None:
            raise AssetConflict('Physical review changed; nothing was restored')
    for change in changes:
        if 'asset_id' not in change:
            continue
        key = change['asset_id']
        _members(conn, key, change['group_revision'], visibility_sql, visibility_params)
        now = capture(conn, key, owner, file_labels)
        if now['input_token'] != change['input_token']:
            raise AssetConflict('Logical review changed; nothing was restored')
        current[key] = now
    states = {key: dict(values=now['overrides'], revision=now['revision']) for key, now in current.items()}
    if not can_restore(conn, entry, changes, {**physical_current, **states}):
        raise AssetConflict('Review changed; nothing was restored')
    with review._transaction(conn):
        for change in changes:
            if 'asset_id' not in change:
                continue
            key = change['asset_id']
            now = current[key]
            review.reset_fields(conn, key, owner, now['group_revision'], now['revision'], list(review.FIELDS),
                                visibility_sql=visibility_sql, visibility_params=visibility_params,
                                file_labels=file_labels, input_token=now['input_token'])
            conn.executemany('INSERT INTO logical_review_fields VALUES (?,?,?,?,?)',
                             [(key, owner, field, value, origin) for field, value, origin in change['override_before']])
        fields = PHYSICAL_FIELDS['review']
        for change in physical:
            if owner:
                marks = ','.join('?' for _ in range(2 + len(fields)))
                updates = ','.join(f'{field}=excluded.{field}' for field in fields)
                conn.execute(f'INSERT INTO user_preferences(user_id,photo_path,{",".join(fields)}) VALUES ({marks}) '
                             f'ON CONFLICT(user_id,photo_path) DO UPDATE SET {updates}',
                             [owner, change['path'], *change['before']])
            else:
                conn.execute(f'UPDATE photos SET {",".join(f"{field}=?" for field in fields)} WHERE path=?',
                             [*change['before'], change['path']])
        restored = {key: capture(conn, key, owner, file_labels) for key in current}
        record(conn, actor, owner, current, restored, physical_before=physical_current, origin=revert_origin(entry['origin']), reverts=entry_id,
               stays_reviewed=entry['stays_reviewed'])
        conn.execute('UPDATE organization_history SET reverted=1 WHERE id=?', (entry_id,))
    return len(changes)
