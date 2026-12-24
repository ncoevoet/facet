"""Private, visibility-checked organization history: whole-entry revert, and the newest change for the keys."""
import json
import logging
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Annotated, Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from api.auth import CurrentUser, is_multi_user_enabled, require_edition
from api.database import get_db
from api.db_helpers import (
    after_commit, follow_decisions, get_visibility_clause, is_locked_error, record_label_origin, retry_on_locked,
)
from api.models.organization_history import OrganizationHistory, OrganizationRevert, OrganizationStep
from db.logical_assets import AssetConflict
from db.organization_history import FIELDS, MAX_ENTRIES, STACK_FIELDS, RestorableWalk, can_restore, record, revert_origin, snapshot
from db import logical_history, stacks
from db.maintenance import evict_derived_stats_cache
from api.routers.stacks import stack_owner

router = APIRouter(tags=['organization_history'])

# Ctrl+Z leaves an older change to the dialog, by the clock of the database that dated it.
KEY_MAX_AGE_HOURS = 12
CONFLICT_DETAIL = 'Photos changed since this action; nothing was restored'
# The client keys its message on these two.
TOO_LARGE_DETAIL = 'too_large'
TOO_OLD_DETAIL = 'too_old'
_NO_STORE = {'Cache-Control': 'no-store'}
# The only recorded value that names a photo, and not always the one the change is about.
_COVER = STACK_FIELDS.index('cover_path')


@dataclass
class _Reach:
    """What of an entry the account can restore now."""
    recorded: list[dict[str, Any]]
    # The changes of the photos it can see, as recorded and as a response shows them.
    changes: list[dict[str, Any]] = field(default_factory=list)
    shown: list[dict[str, Any]] = field(default_factory=list)
    left_out: set[str] = field(default_factory=set)
    # Some but not all photos of a stack or a grouped photo are gone; it only goes back whole.
    broken: bool = False
    labels: dict[str, dict[str, Any]] = field(default_factory=dict)

    @property
    def gone(self) -> bool:
        return not self.changes and not self.broken


def _own_entries(conn: sqlite3.Connection, user: CurrentUser, entry_id: Optional[int] = None) -> sqlite3.Cursor:
    """The account's history, newest first, or only the entry named."""
    return conn.execute("""SELECT * FROM organization_history WHERE ((owner=? AND kind!='stack') OR (owner=? AND kind='stack'))
        AND (? IS NULL OR id=?) ORDER BY id DESC LIMIT ?""",
                        (user.user_id or '', stack_owner(user.user_id), entry_id, entry_id, MAX_ENTRIES))


def _reach(conn: sqlite3.Connection, user: CurrentUser, entry: sqlite3.Row) -> _Reach:
    reach = _Reach(json.loads(entry['payload']))
    if entry['kind'] == 'logical_review' and entry['scope'] != ((user.user_id or '') if is_multi_user_enabled() else ''):
        # Grouped reviews of the other mode, with accounts or without, are not what the account sees now.
        reach.left_out.update(change['path'] for change in reach.recorded)
        return reach
    # On purpose not get_on_disk_visibility_clause: a photo whose file was trashed or moved keeps its row,
    # which still trains My Taste, so its values go back with the others.
    clause, params = get_visibility_clause(user.user_id)
    is_stack = entry['kind'] == 'stack'
    named = {change['path'] for change in reach.recorded}
    if is_stack:
        named.update(values[_COVER] for change in reach.recorded for values in (change['before'], change['after']) if values)
    visible = stacks.visible_paths(conn, list(named), clause, params)
    for change in reach.recorded:
        path, reachable = change['path'], change['path'] in visible
        if 'asset_id' in change:
            members = [row[0] for row in conn.execute(
                'SELECT photo_path FROM logical_asset_members WHERE asset_id=? ORDER BY position', (change['asset_id'],))]
            labels = _group_labels(conn, user, change['asset_id'])
            if labels is None:
                reach.broken |= bool(reachable or stacks.visible_paths(conn, members, clause, params))
                reachable = False
            else:
                # Internal overrides/tokens and historical native paths stay private.
                reach.labels.update(labels)
                path, reachable = members[0], True
        if reachable:
            reach.changes.append(change)
            before, after = (_without_hidden_cover(change[side], visible) if is_stack else change[side] for side in ('before', 'after'))
            reach.shown.append(dict(path=path, before=before, after=after, revision=change['revision']))
        else:
            reach.left_out.add(change['path'])
    if is_stack and reach.changes and reach.left_out:
        reach.broken = True
    return reach


def _without_hidden_cover(values: list[Any], visible: set[str]) -> list[Any]:
    """The values of a stack change, without the path of a cover that is gone or hidden from the account."""
    return [None if index == _COVER and value not in visible else value for index, value in enumerate(values)]


def _group_labels(conn: sqlite3.Connection, user: CurrentUser, asset_id: str) -> Optional[dict[str, dict[str, Any]]]:
    """The labels of a grouped photo's files, or None once it is split up or a file of it is hidden."""
    from api import logical_reviews

    try:
        return logical_reviews.snapshot(conn, asset_id, user.user_id)[2]
    except HTTPException as error:
        if error.status_code == 404:
            return None
        raise


@router.get('/api/organization_history', response_model=OrganizationHistory)
def list_history(
    response: Response,
    user: CurrentUser = Depends(require_edition),
    max_changes: Annotated[Optional[int], Query(ge=1, description='Return at most this many changes per entry; all of them by default.')] = None,
) -> dict[str, Any]:
    response.headers['Cache-Control'] = 'no-store'
    with get_db() as conn, conn:
        conn.execute('BEGIN')
        entries = []
        walk = RestorableWalk()
        for row in _own_entries(conn, user):
            reach = _reach(conn, user, row)
            # Asked of every entry: one with no photo left supersedes older ones too.
            superseded = not walk.restorable(row, reach.recorded, frozenset(reach.left_out))
            entries.append({**{key: row[key] for key in ('id', 'kind', 'created_at', 'part', 'parts', 'reverted', 'origin')},
                            'superseded': superseded, 'restorable': not superseded and not reach.broken and bool(reach.changes),
                            'photos': len(reach.recorded), 'unavailable': len(reach.left_out), 'stays_reviewed': _stays_reviewed(row),
                            'changes': reach.shown[:max_changes]})
        return {'entries': entries}


@router.post('/api/organization_history/undo', response_model=OrganizationStep)
@retry_on_locked()
def undo_newest(response: Response, user: CurrentUser = Depends(require_edition)) -> dict[str, Any]:
    """Undo the newest change that is not undone, or none: a change it cannot undo is never skipped."""
    return _answer(response, lambda: _step(user, redo=False))


@router.post('/api/organization_history/redo', response_model=OrganizationStep)
@retry_on_locked()
def redo_newest(response: Response, user: CurrentUser = Depends(require_edition)) -> dict[str, Any]:
    """Redo the newest undo, unless something was changed since."""
    return _answer(response, lambda: _step(user, redo=True))


@router.post('/api/organization_history/{entry_id}/revert', response_model=OrganizationRevert)
@retry_on_locked()
def revert_history(entry_id: int, response: Response, user: CurrentUser = Depends(require_edition)) -> dict[str, Any]:
    return _answer(response, lambda: _revert(entry_id, user))


def _answer(response: Response, restore: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    response.headers.update(_NO_STORE)
    try:
        return restore()
    except sqlite3.Error as exc:
        if is_locked_error(exc):
            raise
        logging.getLogger(__name__).exception('Database error reverting organization history')
        raise HTTPException(500, 'Could not restore history', headers=_NO_STORE) from exc


def _revert(entry_id: int, user: CurrentUser) -> dict[str, Any]:
    with get_db() as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        entry = _own_entries(conn, user, entry_id).fetchone()
        if not entry:
            raise HTTPException(404, 'History entry not found', headers=_NO_STORE)
        reach = _reach(conn, user, entry)
        if not reach.changes and entry['kind'] != 'stack':
            raise HTTPException(404, 'History entry not available', headers=_NO_STORE)
        restored = _restore(conn, user, entry, reach)
    after_commit()
    return restored


def _step(user: CurrentUser, *, redo: bool) -> dict[str, Any]:
    with get_db() as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        target = _newest_open(conn, user, redo)
        if target is None:
            raise HTTPException(404, 'Nothing to restore', headers=_NO_STORE)
        entry, reach = target
        if _too_old(conn, entry, reach):
            raise HTTPException(412, TOO_OLD_DETAIL, headers=_NO_STORE)
        remaining = _remaining(conn, user, entry)
        restored = _restore(conn, user, entry, reach)
    after_commit()
    return {**restored, 'id': entry['id'], 'kind': entry['kind'], 'remaining': remaining}


def _newest_open(conn: sqlite3.Connection, user: CurrentUser, redo: bool) -> Optional[tuple[sqlite3.Row, _Reach]]:
    """The newest change still in place, a redone one included, or for a redo the newest undo with
    no change made since. Only an entry with no photo left is passed over: an older one is about
    other photos, so it must not stand in for one that cannot be restored."""
    for entry in _own_entries(conn, user):
        if redo and entry['origin'] == 'action':
            return None
        if entry['reverted'] or (entry['origin'] == 'undo') != redo:
            continue
        reach = _reach(conn, user, entry)
        if not reach.gone:
            return entry, reach
    return None


def _too_old(conn: sqlite3.Connection, entry: sqlite3.Row, reach: _Reach) -> bool:
    """Whether the keys leave the entry to the dialog. One without from_revision was recorded
    by a version that did not tell a revert from a change, so undoing it could redo."""
    if any('from_revision' not in change for change in reach.recorded):
        return True
    oldest = conn.execute("SELECT strftime('%Y-%m-%dT%H:%M:%fZ','now',?)", (f'-{KEY_MAX_AGE_HOURS} hours',)).fetchone()[0]
    return entry['created_at'] < oldest


def _remaining(conn: sqlite3.Connection, user: CurrentUser, target: sqlite3.Row) -> int:
    """How many photos the next presses still restore of the action ``target`` is a part of."""
    entries = {entry['id']: entry for entry in _own_entries(conn, user)}
    ranks = {entry_id: rank for rank, entry_id in enumerate(entries)}

    def action(entry: Optional[sqlite3.Row]) -> Optional[int]:
        while entry is not None and entry['reverts'] is not None:
            entry = entries.get(entry['reverts'])
        # The parts of an action have consecutive ids. The action of a pruned entry is not known.
        return None if entry is None else entry['id'] - entry['part']
    wanted = action(target)
    parts = [entry for entry in entries.values() if entry['id'] != target['id'] and not entry['reverted']
             and (entry['origin'] == 'undo') == (target['origin'] == 'undo') and action(entry) == wanted]
    if wanted is None or not parts:
        return 0
    clause, params = get_visibility_clause(user.user_id)
    photos = {entry['id']: [change['path'] for change in json.loads(entry['payload'])] for entry in parts}
    visible = stacks.visible_paths(conn, [path for paths in photos.values() for path in paths], clause, params)
    remaining = presses = 0
    for entry in parts:
        within_reach = sum(path in visible for path in photos[entry['id']])
        # Every press before, this one included, records an entry and so pushes the oldest one out.
        if within_reach and ranks[entry['id']] + presses + 1 < MAX_ENTRIES:
            remaining, presses = remaining + within_reach, presses + 1
    return remaining


def _restore(conn: sqlite3.Connection, user: CurrentUser, entry: sqlite3.Row, reach: _Reach) -> dict[str, Any]:
    """Restore the photos of the entry within reach, in the caller's transaction, and record that as an entry."""
    kind, scope, changes = entry['kind'], entry['scope'], reach.changes
    if reach.broken or not changes:
        raise HTTPException(409, 'Stack unavailable' if kind == 'stack' else CONFLICT_DETAIL, headers=_NO_STORE)
    paths = [change['path'] for change in changes if 'asset_id' not in change]
    if kind == 'logical_review':
        clause, params = get_visibility_clause(user.user_id)
        try:
            logical_history.restore(conn, user.user_id or '', scope, entry['id'], reach.labels, visibility_sql=clause,
                                    visibility_params=params, left_out=reach.left_out)
        except AssetConflict:
            raise HTTPException(409, CONFLICT_DETAIL, headers=_NO_STORE) from None
    else:
        current = snapshot(conn, kind, scope, paths)
        if not can_restore(conn, entry, changes, current):
            raise HTTPException(409, CONFLICT_DETAIL, headers=_NO_STORE)
        _write(conn, kind, scope, changes)
        try:
            record(conn, entry['owner'], kind, scope, current, origin=revert_origin(entry['origin']), reverts=entry['id'],
                   stays_reviewed=entry['stays_reviewed'])
        except ValueError as exc:
            raise HTTPException(409, TOO_LARGE_DETAIL, headers=_NO_STORE) from exc
        conn.execute('UPDATE organization_history SET reverted=1 WHERE id=?', (entry['id'],))
    if kind in ('review', 'logical_review'):
        follow_decisions(conn, [change['path'] for change in reach.shown], user.user_id)
        if paths:
            record_label_origin(conn, user.is_agent_request, user.user_id, paths)
    evict_derived_stats_cache(conn)
    return {'changed': len(changes), 'paths': [change['path'] for change in reach.shown],
            'unavailable': len(reach.left_out), 'stays_reviewed': _stays_reviewed(entry)}


def _stays_reviewed(entry: sqlite3.Row) -> bool:
    """Whether a restore leaves culling groups reviewed that were not before; after a redo they are meant to be."""
    return bool(entry['stays_reviewed']) and entry['origin'] != 'undo'


def _write(conn: sqlite3.Connection, kind: str, scope: str, changes: list[dict[str, Any]]) -> None:
    if kind == 'stack':
        try:
            stacks.restore(conn, scope, changes)
        except stacks.StackError as exc:
            raise HTTPException(exc.status, str(exc), headers=_NO_STORE) from exc
        return
    fields = FIELDS[kind]
    for change in changes:
        if kind == 'review' and scope:
            columns = ','.join(fields)
            updates = ','.join(f'{field}=excluded.{field}' for field in fields)
            marks = ','.join('?' for _ in range(2 + len(fields)))
            conn.execute(f'INSERT INTO user_preferences(user_id,photo_path,{columns}) VALUES ({marks}) ON CONFLICT(user_id,photo_path) DO UPDATE SET {updates}',
                         [scope, change['path'], *change['before']])
        else:
            conn.execute(f"UPDATE photos SET {','.join(f'{field}=?' for field in fields)} WHERE path=?",
                         [*change['before'], change['path']])
