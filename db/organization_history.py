"""Bounded organization snapshots and SQL revisions, independent of API connections.

Triggers observe photo-field writers (including imports and SQL tools). Private
stack mutations stamp revisions through their helpers; direct edits to stack tables
are unsupported. History is recorded by organization actions in their transaction.
"""
import json
import sqlite3
from typing import Any

FIELDS = {
    'gps': ('gps_latitude', 'gps_longitude', 'gps_manually_set'),
    'date': ('date_taken', 'date_manually_set'),
    'review': ('star_rating', 'is_favorite', 'is_rejected', 'is_kept'),
}
# The values of a ``stack`` change, in the order ``db.stacks`` records them.
STACK_FIELDS = ('stack_id', 'cover_path', 'position')
MAX_ENTRIES = 50
# What recorded an entry: an ordinary action, or a revert. A revert records the
# state it replaced as a new entry, so reverting an action records an 'undo' and
# reverting an 'undo' records a 'redo' (which a later undo treats like an action).
ORIGINS = ('action', 'undo', 'redo')
_ORIGIN_COLUMN = f"origin TEXT NOT NULL DEFAULT 'action' CHECK(origin IN {ORIGINS})"
# 1 when the action also marked culling groups as reviewed. No restore takes that mark
# back, so the group never returns to the culling feed and the viewer has to say so.
_STAYS_REVIEWED_COLUMN = 'stays_reviewed INTEGER NOT NULL DEFAULT 0'
MAX_PHOTOS = 1000
MAX_BYTES = 1024 * 1024

_REVISION_SCHEMA = """CREATE TABLE IF NOT EXISTS {table} (
    path TEXT NOT NULL REFERENCES photos(path) ON UPDATE CASCADE ON DELETE CASCADE,
    kind TEXT NOT NULL, scope TEXT NOT NULL, revision INTEGER NOT NULL,
    PRIMARY KEY(path,kind,scope))"""


def _init_revisions(conn: sqlite3.Connection) -> None:
    conn.execute(_REVISION_SCHEMA.format(table='organization_revisions'))
    foreign_keys = conn.execute('PRAGMA foreign_key_list(organization_revisions)').fetchall()
    if any(row[2] == 'photos' and row[3] == 'path' and row[5] == 'CASCADE' for row in foreign_keys):
        return
    # The initial history schema blocked parent path updates. Rebuild only its
    # revision cache, preserving history and the monotonic clock. Keep trigger
    # replacement and the table copy in the caller's migration transaction.
    if not conn.in_transaction:
        conn.execute('BEGIN IMMEDIATE')
    triggers = conn.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND name GLOB 'organization_*'").fetchall()
    for (name,) in triggers:
        conn.execute('DROP TRIGGER "' + name.replace('"', '""') + '"')
    conn.execute(_REVISION_SCHEMA.format(table='organization_revisions_new'))
    conn.execute('''INSERT INTO organization_revisions_new
        SELECT r.* FROM organization_revisions r JOIN photos p ON p.path=r.path''')
    conn.execute('DROP TABLE organization_revisions')
    conn.execute('ALTER TABLE organization_revisions_new RENAME TO organization_revisions')


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS organization_clock (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL)")
    # The read guard avoids taking a write lock on every current-schema startup.
    if not conn.execute('SELECT 1 FROM organization_clock').fetchone():
        conn.execute('INSERT INTO organization_clock VALUES (1,0)')
    _init_revisions(conn)
    conn.execute(f"""CREATE TABLE IF NOT EXISTS organization_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL, kind TEXT NOT NULL,
        scope TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        payload TEXT NOT NULL CHECK(length(CAST(payload AS BLOB)) <= 1048576),
        part INTEGER NOT NULL, parts INTEGER NOT NULL, reverted INTEGER NOT NULL DEFAULT 0,
        {_ORIGIN_COLUMN},
        reverts INTEGER, {_STAYS_REVIEWED_COLUMN})""")
    columns = {row[1] for row in conn.execute('PRAGMA table_info(organization_history)')}
    if 'origin' not in columns:
        # Entries recorded before reverts were labelled read as actions.
        conn.execute(f'ALTER TABLE organization_history ADD COLUMN {_ORIGIN_COLUMN}')
    if 'reverts' not in columns:
        # The id of the entry a revert restored; NULL for an action and for older reverts.
        conn.execute('ALTER TABLE organization_history ADD COLUMN reverts INTEGER')
    if 'stays_reviewed' not in columns:
        conn.execute(f'ALTER TABLE organization_history ADD COLUMN {_STAYS_REVIEWED_COLUMN}')
    conn.execute('CREATE INDEX IF NOT EXISTS organization_history_owner ON organization_history(owner,id DESC)')
    # Direct external SQLite writers may not enable FK enforcement. Remove all
    # scopes on deletion anyway, so recreating the same path cannot reuse a revision.
    conn.execute("""CREATE TRIGGER IF NOT EXISTS organization_photos_delete
        AFTER DELETE ON photos BEGIN
        DELETE FROM organization_revisions WHERE path=OLD.path;
        END""")
    # REPLACE does not run DELETE triggers unless recursive_triggers is enabled.
    # Its INSERT must invalidate old private scopes as well as global revisions.
    conn.execute("""CREATE TRIGGER IF NOT EXISTS organization_photos_replaced
        AFTER INSERT ON photos BEGIN
        DELETE FROM organization_revisions WHERE path=NEW.path AND scope!='';
        END""")
    # An FK-off writer can leave the old key behind. Private scopes must also
    # be invalidated when a path is moved away and later reused (rename ABA).
    conn.execute("""CREATE TRIGGER IF NOT EXISTS organization_photos_path_changed
        AFTER UPDATE OF path ON photos WHEN OLD.path IS NOT NEW.path BEGIN
        DELETE FROM organization_revisions
        WHERE path=OLD.path OR (path=NEW.path AND scope!='');
        END""")
    for kind, fields in FIELDS.items():
        sources = [('photos', 'path', "''")]
        if kind == 'review':
            sources.append(('user_preferences', 'photo_path', 'NEW.user_id'))
        for table, path, scope in sources:
            update = ' OR '.join(f'OLD.{field} IS NOT NEW.{field}' for field in fields)
            for event in ('INSERT', 'UPDATE', 'DELETE'):
                # DELETE of a preference must invalidate older snapshots, including
                # delete/recreate ABA. Photo cascade must never recreate an FK child.
                if event == 'DELETE' and table == 'photos':
                    continue
                reference = 'OLD' if event == 'DELETE' else 'NEW'
                actual_scope = scope.replace('NEW.', reference + '.')
                condition = f'EXISTS(SELECT 1 FROM photos WHERE path={reference}.{path})'
                if event == 'UPDATE':
                    changed = f'OLD.path IS NOT NEW.path OR ({update})' if table == 'photos' else update
                    condition += f' AND ({changed})'
                conn.execute(f"""CREATE TRIGGER IF NOT EXISTS organization_{table}_{kind}_{event.lower()}
                    AFTER {event} ON {table} WHEN {condition} BEGIN
                    UPDATE organization_clock SET revision=revision+1 WHERE id=1;
                    INSERT INTO organization_revisions(path,kind,scope,revision)
                    VALUES ({reference}.{path},'{kind}',{actual_scope},(SELECT revision FROM organization_clock WHERE id=1))
                    ON CONFLICT(path,kind,scope) DO UPDATE SET revision=excluded.revision;
                    END""")


def snapshot(conn: sqlite3.Connection, kind: str, scope: str, paths: list[str]) -> dict[str, dict[str, Any]]:
    result = {}
    fields = FIELDS.get(kind, ())
    for start in range(0, len(paths), 400):
        chunk = paths[start:start + 400]
        marks = ','.join('?' for _ in chunk)
        if kind == 'stack':
            rows = conn.execute(f'''SELECT p.path,m.stack_id,s.cover_path,m.position FROM photos p
                LEFT JOIN photo_stack_members m ON m.photo_path=p.path AND m.owner=?
                LEFT JOIN photo_stacks s ON s.id=m.stack_id AND s.owner=m.owner
                WHERE p.path IN ({marks})''', [scope, *chunk])
            values = {r[0]: list(r[1:]) if r[1] else [] for r in rows}
        elif kind == 'review' and scope:
            columns = ','.join(f'up.{field}' for field in fields)
            rows = conn.execute(f"SELECT p.path,{columns},up.photo_path FROM photos p LEFT JOIN user_preferences up ON up.photo_path=p.path AND up.user_id=? WHERE p.path IN ({marks})", [scope, *chunk])
            values = {r[0]: list(r[1:5]) if r[5] is not None else [0, 0, 0, 0] for r in rows}
        else:
            rows = conn.execute(f"SELECT path,{','.join(fields)} FROM photos WHERE path IN ({marks})", chunk)
            values = {r[0]: list(r[1:]) for r in rows}
        revisions = {r[0]: r[1] for r in conn.execute(f"SELECT path,revision FROM organization_revisions WHERE kind=? AND scope=? AND path IN ({marks})", [kind, scope, *chunk])}
        result.update({path: {'values': value, 'revision': revisions.get(path, 0)} for path, value in values.items()})
    return result


def encode(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, separators=(',', ':'), allow_nan=False)


def revert_origin(origin: str) -> str:
    """The origin of the entry a revert of an entry with ``origin`` records."""
    return 'redo' if origin == 'undo' else 'undo'


def record(conn: sqlite3.Connection, owner: str, kind: str, scope: str,
           before: dict[str, dict[str, Any]], *, origin: str = 'action',
           reverts: int | None = None, stays_reviewed: bool = False) -> list[int]:
    after = snapshot(conn, kind, scope, list(before))
    present = {path: old for path, old in before.items() if path in after}
    if all(old['values'] == after[path]['values'] for path, old in present.items()):
        return []
    # Whole-stack Undo must include unchanged retained members too. A stack
    # action cannot be split: each part would restore incomplete membership.
    # from_revision is the photo's revision before the edit: with revision (after it)
    # it lets a revert chain prove nothing else wrote in between (RestorableWalk).
    changes = [dict(path=path, before=old['values'], after=after[path]['values'], revision=after[path]['revision'],
                    from_revision=old['revision'])
               for path, old in present.items() if kind == 'stack' or old['values'] != after[path]['values']]
    # Parts preserve existing unbounded filtered-review edits. A single photo
    # that cannot be represented is rejected; the enclosing edit rolls back.
    parts: list[list[dict[str, Any]]] = []
    if kind == 'stack':
        if len(encode(changes).encode()) > MAX_BYTES:
            raise ValueError('Organization history entry is too large')
        parts.append(changes)
    else:
        parts = split_parts(changes, max_photos=MAX_PHOTOS, max_bytes=MAX_BYTES)
    return store_parts(conn, owner, kind, scope, parts, max_entries=MAX_ENTRIES, origin=origin, reverts=reverts,
                       stays_reviewed=stays_reviewed)


def split_parts(changes: list[dict[str, Any]], *, max_photos: int, max_bytes: int) -> list[list[dict[str, Any]]]:
    """Bound each JSON receipt by both item count and serialized UTF-8 bytes."""
    parts: list[list[dict[str, Any]]] = []
    part: list[dict[str, Any]] = []
    size = 2
    for change in changes:
        encoded_size = len(encode(change).encode('utf-8'))
        if encoded_size + 2 > max_bytes:
            raise ValueError('Organization history entry is too large')
        if part and (len(part) >= max_photos or size + encoded_size + 1 > max_bytes):
            parts.append(part)
            part, size = [], 2
        size += encoded_size + bool(part)
        part.append(change)
    if part:
        parts.append(part)
    return parts


def store_parts(conn: sqlite3.Connection, owner: str, kind: str, scope: str,
                parts: list[list[dict[str, Any]]], *, max_entries: int, origin: str = 'action',
                reverts: int | None = None, stays_reviewed: bool = False) -> list[int]:
    """Store prevalidated receipt parts within the caller's transaction."""
    entries: list[int] = []
    for index, part in enumerate(parts, 1):
        cursor = conn.execute('INSERT INTO organization_history(owner,kind,scope,payload,part,parts,origin,reverts,stays_reviewed) VALUES (?,?,?,?,?,?,?,?,?)',
                     (owner, kind, scope, encode(part), index, len(parts), origin, reverts, stays_reviewed))
        entry_id = cursor.lastrowid
        if entry_id is None:
            raise ValueError('Organization history entry ID is unavailable')
        entries.append(entry_id)
    conn.execute('DELETE FROM organization_history WHERE owner=? AND id NOT IN (SELECT id FROM organization_history WHERE owner=? ORDER BY id DESC LIMIT ?)', (owner, owner, max_entries))
    return entries


def _states(entry: sqlite3.Row, change: dict[str, Any]) -> tuple[tuple[str, str, str], tuple[Any, Any], tuple[Any, Any]]:
    """What a change edited, and the (values, revision) it left there and started from.

    Entries recorded before from_revision existed do not say where they started: None is
    no photo's revision, so nothing older matches.
    """
    if 'asset_id' in change:
        return (('logical_review', entry['scope'], change['asset_id']), (change['override_after'], change['revision']),
                (change['override_before'], change.get('from_revision')))
    # The plain photos reviewed together with a group share their revision with 'review'.
    kind = 'review' if entry['kind'] == 'logical_review' else entry['kind']
    return ((kind, entry['scope'], change['path']), (change['after'], change['revision']),
            (change['before'], change.get('from_revision')))


class RestorableWalk:
    """Which history entries can still be restored, asked entry by entry, newest first.

    Undoing B after A writes A's after-state back, but under a new revision, so a
    plain revision check would refuse to undo A next. The walk sets the undone change
    aside instead: from the revert record it goes to the entry that was restored (B),
    and from there to the state B started from, its before values and from_revision.
    Values and revisions must match at every step, so a change that is still in force
    (a redone one included) or a write that history did not record ends it.
    """

    def __init__(self, current: dict[tuple[str, str, str], tuple[Any, Any]] | None = None) -> None:
        # Per photo, the (values, revision) an older entry must have left to be restorable,
        # or the id of the undone entry to reach first, or None once nothing older can be.
        # A photo not seen yet counts as unchanged since its newest entry.
        self._states: dict[tuple[str, str, str], Any] = dict(current or {})

    def restorable(self, entry: sqlite3.Row, changes: list[dict[str, Any]],
                   left_out: frozenset[str] = frozenset()) -> bool:
        """``left_out`` names the photos a restore leaves alone, so they do not refuse it."""
        holds = not entry['reverted']
        for change in changes:
            key, left, started = _states(entry, change)
            state = self._states.setdefault(key, left)
            holds = holds and (state == left or change['path'] in left_out)
            if state == left:
                self._states[key] = entry['reverts']
            elif state == entry['id']:
                self._states[key] = started
        return holds


def can_restore(conn: sqlite3.Connection, entry: sqlite3.Row, changes: list[dict[str, Any]],
                current: dict[str, dict[str, Any]]) -> bool:
    """Whether ``current`` is what ``entry`` left, once the later changes that were undone are
    set aside. ``current`` holds the values and revision of each photo by its path, and of a
    grouped photo (its overrides are the values) by its asset id."""
    if entry['reverted']:
        return False
    states, unchanged = {}, True
    for change in changes:
        key, left, _ = _states(entry, change)
        now = current[change.get('asset_id', change['path'])]
        states[key] = (now['values'], now['revision'])
        unchanged = unchanged and states[key] == left
    if unchanged:
        return True
    walk = RestorableWalk(states)
    reviews = ('review', 'logical_review')
    kinds = reviews if entry['kind'] in reviews else (entry['kind'], entry['kind'])
    later_entries = conn.cursor()
    later_entries.row_factory = sqlite3.Row
    for later in later_entries.execute('SELECT * FROM organization_history WHERE owner=? AND kind IN (?,?) AND scope=? AND id>? ORDER BY id DESC',
                                       (entry['owner'], *kinds, entry['scope'], entry['id'])):
        walk.restorable(later, json.loads(later['payload']))
    return walk.restorable(entry, changes)
