"""What became of a photo's file: the ``photo_file_state`` side table.

A row means the photo's file is no longer where its ``photos`` row says:
Facet trashed it, moved it, or the user confirmed it is gone. The ``photos``
row is kept on purpose, so the decisions and comparisons that train the taste
model survive the file. The gallery, culling, and library-wide counts, timeline,
map and search leave these rows out unless asked (the gallery's ``file_state``
filter).
"""
from enum import Enum

from db.schema import table_exists


class FileState(str, Enum):
    TRASHED = 'trashed'
    MOVED = 'moved'
    MISSING = 'missing'


_CHUNK = 500


# Matched on rowid, which every index carries, so a count served from a covering
# index stays covering; SQLite builds the list once from a usually empty table.
# CROSS JOIN keeps that table the outer loop: after ``ANALYZE photos`` it has no
# statistics, and a plain JOIN was then planned from photos, walking every path.
_GONE_ROWIDS = "SELECT g.rowid FROM photo_file_state fs CROSS JOIN photos g ON g.path = fs.photo_path"


def gone_sql(alias: str = 'photos', correlated: bool = False) -> str:
    """True for a photo whose file Facet recorded as gone.

    ``correlated`` probes the side table per row instead, for a query pinned to one photo.
    """
    if correlated:
        return f"EXISTS (SELECT 1 FROM photo_file_state fs WHERE fs.photo_path = {alias}.path)"
    return f"{alias}.rowid IN ({_GONE_ROWIDS})"


def on_disk_sql(alias: str = 'photos', correlated: bool = False) -> str:
    """True for a photo with no recorded file state: the default view."""
    if correlated:
        return f"NOT {gone_sql(alias, correlated=True)}"
    return f"{alias}.rowid NOT IN ({_GONE_ROWIDS})"


def path_on_disk_sql(path_col: str) -> str:
    """``on_disk_sql`` for a side table keyed by photo path (faces, tags)."""
    return f"{path_col} NOT IN (SELECT photo_path FROM photo_file_state)"


def lead_held_sql(alias: str = '') -> str:
    """True for the frame the default view shows for its set: a burst, duplicate or
    panorama lead, or a bracket's base exposure (``sequence_ev_offset = 0``).

    ``alias`` qualifies the columns, for a query that joins another table.
    """
    from utils.sequence import BRACKET  # not at import time: utils imports config, which imports db

    p = f'{alias}.' if alias else ''
    return (f"({p}is_sequence_lead = 1 OR {p}is_burst_lead = 1 OR {p}is_duplicate_lead = 1 "
            f"OR ({p}sequence_kind = '{BRACKET}' AND {p}sequence_ev_offset = 0))")


def _hide_group_sql(lead: str, group_id: str, table_alias: str) -> str:
    """The rule of ``hide_bursts_sql`` and ``hide_duplicates_sql``: a group shows its lead.

    A NULL group id means the photo belongs to no group at all, so it is always
    visible: an interrupted scan whose burst post-processing never ran leaves
    ``is_burst_lead = 0`` on standalone photos, and without this guard they would
    vanish from the gallery.
    """
    from utils.sequence import BRACKET  # not at import time, as in lead_held_sql

    p = f"{table_alias}." if table_alias else ""
    # `is_sequence_lead` is exempted because the hide clauses are ANDed and pick
    # their representative on unrelated criteria: the group's lead is score-ranked,
    # the panorama lead is the middle frame by capture. A sweep is routinely
    # shredded across several burst groups, so with all toggles on -- all ship on --
    # the clauses could agree on no frame at all and the whole set vanished from
    # the gallery. A bracket's base exposure is exempted for the same reason: the
    # scored lead can be a flanking exposure, which hide-brackets hides.
    return (f"({p}{lead} = 1 OR {p}{lead} IS NULL "
            f"OR {p}{group_id} IS NULL OR {p}is_sequence_lead = 1 "
            f"OR ({p}sequence_kind = '{BRACKET}' AND {p}sequence_ev_offset = 0))")


def hide_bursts_sql(table_alias: str = '') -> str:
    """WHERE fragment keeping only photos that hide-bursts must not hide."""
    return _hide_group_sql('is_burst_lead', 'burst_group_id', table_alias)


def hide_duplicates_sql(table_alias: str = '') -> str:
    """WHERE fragment keeping only photos that hide-duplicates must not hide."""
    return _hide_group_sql('is_duplicate_lead', 'duplicate_group_id', table_alias)


# The complements are `IS NOT 1`, not NOT: a hide clause is NULL, which hides the
# row, when a column it compares is NULL.
def hidden_bursts_sql(table_alias: str = '') -> str:
    """True for the photos hide-bursts hides."""
    return f"({hide_bursts_sql(table_alias)} IS NOT 1)"


def hidden_duplicates_sql(table_alias: str = '') -> str:
    """True for the photos hide-duplicates hides."""
    return f"({hide_duplicates_sql(table_alias)} IS NOT 1)"


def gone_paths(conn) -> set:
    """Paths of the photos whose file is gone."""
    if not table_exists(conn, 'photo_file_state'):
        return set()
    return {path for (path,) in conn.execute("SELECT photo_path FROM photo_file_state")}


def gone_lead_paths(conn, schema: str = 'main') -> list:
    """Paths of gone photos that still hold a lead in ``schema``.

    CROSS JOIN keeps the usually empty side table the outer loop, for the same
    reason as ``_GONE_ROWIDS``.
    """
    return [path for (path,) in conn.execute(
        f"SELECT p.path FROM {schema}.photo_file_state fs CROSS JOIN {schema}.photos p "
        f"ON p.path = fs.photo_path WHERE {lead_held_sql('p')}")]


def reassign_removed_leads(conn, removed_paths, visibility_sql='1=1', visibility_params=(), *, stay_in_set=frozenset()):
    """Promote a surviving frame wherever a gone photo was what the default view shows.

    The default gallery shows one frame per set: a burst or duplicate lead, a
    panorama's marked middle frame, a bracket's base exposure (``ev_offset = 0``).
    When that frame is gone the whole set would vanish, so the caller's
    transaction promotes a survivor. A bracket base that also led its burst or
    duplicate group hands both roles to the same frame, since the default view
    ANDs the hides.
    Access-scoped callers supply the same visibility filter for both the removed
    leads and their possible replacements.
    The photos of ``stay_in_set`` leave only their burst and their duplicate group.
    """
    if not removed_paths:
        return
    from utils.panorama import KINDS
    from utils.selection import pick_burst_lead, pick_duplicate_lead
    from utils.sequence import BRACKET

    removed = set(removed_paths)
    out_of_set = removed.difference(stay_in_set)
    paths = list(removed)
    on_disk = on_disk_sql(correlated=True)
    bursts, duplicates, burst_bases, dup_bases = {}, {}, {}, {}
    for offset in range(0, len(paths), _CHUNK):
        batch = paths[offset:offset + _CHUNK]
        placeholders = ','.join('?' * len(batch))
        leads = conn.execute(
            "SELECT path, sequence_kind, sequence_group_id, is_sequence_lead, burst_group_id, is_burst_lead, "
            "duplicate_group_id, is_duplicate_lead, sequence_ev_offset "
            f"FROM photos WHERE path IN ({placeholders}) AND {visibility_sql} AND {lead_held_sql()}",
            (*batch, *visibility_params),
        ).fetchall()
        for path, kind, sequence, sequence_lead, burst, burst_lead, duplicate, duplicate_lead, ev_offset in leads:
            if sequence_lead and kind in KINDS and path in out_of_set:
                members = conn.execute(
                    "SELECT path FROM photos WHERE sequence_kind = ? AND sequence_group_id = ? "
                    f"AND {visibility_sql} AND {on_disk} ORDER BY date_taken, path",
                    (kind, sequence, *visibility_params),
                )
                survivors = [member for (member,) in members if member not in out_of_set]
                if survivors:
                    conn.execute('UPDATE photos SET is_sequence_lead = 0 WHERE path = ?', (path,))
                    conn.execute('UPDATE photos SET is_sequence_lead = 1 WHERE path = ?',
                                 (survivors[len(survivors) // 2],))
            if kind == BRACKET and ev_offset == 0 and path in out_of_set:
                # shortcut: relabels the surviving frame nearest the base as 0 EV so the set stays
                # visible; the next bracket pass recomputes every offset from the frames it finds.
                members = conn.execute(
                    "SELECT path, burst_group_id, duplicate_group_id FROM photos "
                    "WHERE sequence_kind = ? AND sequence_group_id = ? "
                    f"AND {visibility_sql} AND {on_disk} "
                    "ORDER BY ABS(COALESCE(sequence_ev_offset, 0)), path",
                    (kind, sequence, *visibility_params),
                )
                survivors = [row for row in members if row[0] not in out_of_set]
                if survivors:
                    base, base_burst, base_duplicate = survivors[0]
                    conn.execute('UPDATE photos SET sequence_ev_offset = 0 WHERE path = ?', (base,))
                    if burst is not None and base_burst == burst:
                        burst_bases[burst] = base
                    if duplicate is not None and base_duplicate == duplicate:
                        dup_bases[duplicate] = base
            if burst_lead and burst is not None:
                bursts.setdefault(burst, []).append(path)
            if duplicate_lead and duplicate is not None:
                duplicates.setdefault(duplicate, []).append(path)
    # The duplicates first: ``pick_burst_lead`` reads their leads.
    duplicate_leads = _repick_group_leads(
        conn, pick_duplicate_lead, 'duplicate_group_id', 'is_duplicate_lead', duplicates, removed,
        '', visibility_sql, visibility_params, preferred=dup_bases)
    _repick_group_leads(conn, pick_burst_lead, 'burst_group_id', 'is_burst_lead', bursts, removed,
                        "AND phash IS NOT NULL", visibility_sql, visibility_params, preferred=burst_bases)
    hand_over_burst_leads(conn, duplicate_leads, visibility_sql, visibility_params)


def hand_over_burst_leads(conn, duplicate_leads, visibility_sql='1=1', visibility_params=()):
    """Let each of ``duplicate_leads`` lead its burst in place of a copy it hides, as ``pick_burst_lead`` would.

    A burst that is one whole bracket keeps its lead: its base exposure is never hidden.
    Does not commit.
    """
    from db.connection import select_in_chunks
    from db.stacks import visibility_chunk_size
    from utils.sequence import ONE_WHOLE_BRACKET_SQL

    # Read in chunks: without good statistics SQLite reads most of ``photos`` for each of these reads,
    # and one per lead kept the library locked for over a minute (8,000 leads).
    lead_of = {(duplicate, burst): lead for lead, duplicate, burst in select_in_chunks(
        conn, "SELECT path, duplicate_group_id, burst_group_id FROM photos "
              "WHERE path IN ({placeholders}) AND is_burst_lead IS NOT 1 AND burst_group_id IS NOT NULL",
        duplicate_leads)}
    copies = [(path, duplicate, burst) for path, duplicate, burst in select_in_chunks(
        conn, "SELECT path, duplicate_group_id, burst_group_id FROM photos "
              "WHERE duplicate_group_id IN ({placeholders}) "
              f"AND is_burst_lead = 1 AND is_duplicate_lead = 0 AND {visibility_sql}",
        [duplicate for duplicate, _burst in lead_of], after=visibility_params,
        chunk=visibility_chunk_size(len(visibility_params))) if (duplicate, burst) in lead_of]
    brackets = {burst for (burst,) in select_in_chunks(
        conn, "SELECT burst_group_id FROM photos WHERE burst_group_id IN ({placeholders}) "
              f"GROUP BY burst_group_id HAVING {ONE_WHOLE_BRACKET_SQL}",
        {burst for _path, _duplicate, burst in copies})}
    changes = [change for path, duplicate, burst in copies if burst not in brackets
               for change in ((1, lead_of[duplicate, burst]), (0, path))]
    conn.executemany('UPDATE photos SET is_burst_lead = ? WHERE path = ?', changes)


def _repick_group_leads(conn, pick, group_col, lead_col, groups, removed, extra_sql, visibility_sql, visibility_params,
                        preferred=None):
    """Hand each group's gone lead over to a survivor: ``preferred[group]`` when it
    survives, which then becomes the group's only lead, else the one ``pick`` chooses
    unless a survivor already leads. Returns the new leads."""
    from db.connection import accounts_in_use
    from utils.selection import lead_columns_sql

    columns = lead_columns_sql(accounts_in_use())
    new_leads = []
    for group, dead_paths in groups.items():
        cur = conn.execute(
            f"SELECT path, {lead_col}, image_width, image_height, {columns} FROM photos "
            f"WHERE {group_col} = ? {extra_sql} AND {visibility_sql} AND {on_disk_sql(correlated=True)}",
            (group, *visibility_params),
        )
        names = [column[0] for column in cur.description]
        survivors = [dict(zip(names, row)) for row in cur if row[0] not in removed]
        if not survivors:
            continue
        conn.executemany(f'UPDATE photos SET {lead_col} = 0 WHERE path = ?', [(path,) for path in dead_paths])
        chosen = (preferred or {}).get(group)
        if any(row['path'] == chosen for row in survivors):
            conn.executemany(f'UPDATE photos SET {lead_col} = 0 WHERE path = ?',
                             [(row['path'],) for row in survivors if row[lead_col] and row['path'] != chosen])
        elif any(row[lead_col] for row in survivors):
            continue
        else:
            chosen = pick(survivors)['path']
        conn.execute(f'UPDATE photos SET {lead_col} = 1 WHERE path = ?', (chosen,))
        new_leads.append(chosen)
    return new_leads


def reassign_gone_leads(db_path) -> None:
    """Re-pick the lead of every set whose lead is gone, after a grouping pass.

    The bracket and panorama passes read every photo row, gone ones included, so a
    rescan can elect a trashed frame again. Only gone rows still holding a lead are
    handed over.
    """
    from db.connection import get_connection

    with get_connection(db_path, row_factory=False) as conn:
        if not table_exists(conn, 'photo_file_state'):
            return
        gone = gone_lead_paths(conn)
        if gone:
            reassign_removed_leads(conn, gone)
            conn.commit()


def mark_gone(conn, entries, user_id=None, visibility_sql='1=1', visibility_params=()) -> int:
    """Record ``(photo_path, FileState, moved_to)`` entries as gone, handing every set
    one of them represented over to a survivor first. Does not commit."""
    entries = list(entries)
    reassign_removed_leads(conn, {path for path, _, _ in entries}, visibility_sql, visibility_params)
    return record(conn, entries, user_id)


def record(conn, entries, user_id=None) -> int:
    """Upsert ``(photo_path, FileState, moved_to)`` entries and drop the cached counts. Does not commit."""
    from db.maintenance import evict_derived_stats_cache  # db.maintenance imports this module

    rows = [(path, FileState(state).value, moved_to, user_id) for path, state, moved_to in entries]
    if not rows:
        return 0
    evict_derived_stats_cache(conn, preserve_auto_retrain_counters=True)
    conn.executemany(
        "INSERT INTO photo_file_state (photo_path, state, moved_to, changed_by) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(photo_path) DO UPDATE SET state = excluded.state, moved_to = excluded.moved_to, "
        "changed_at = datetime('now'), changed_by = excluded.changed_by, viewer_imported = 0",
        rows)
    return len(rows)


def clear(conn, paths) -> int:
    """Drop the state of ``paths`` whose file is back on disk. Does not commit.

    Skips the per-path deletes entirely while the table is empty, which it is
    on every library that never trashed anything.
    """
    if not table_exists(conn, 'photo_file_state'):
        return 0
    if conn.execute("SELECT 1 FROM photo_file_state LIMIT 1").fetchone() is None:
        return 0
    paths = list(paths)
    cleared = 0
    for i in range(0, len(paths), _CHUNK):
        batch = paths[i:i + _CHUNK]
        cur = conn.execute(
            f"DELETE FROM photo_file_state WHERE photo_path IN ({','.join('?' * len(batch))})", batch)
        cleared += cur.rowcount
    if cleared:
        from db.maintenance import evict_derived_stats_cache

        evict_derived_stats_cache(conn, preserve_auto_retrain_counters=True)
    return cleared
