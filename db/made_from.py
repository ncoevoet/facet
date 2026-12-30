"""Photos made from other photos: a merged panorama, a fused bracket, a stacked night sky.

Rows live in ``photo_made_from`` (see ``db/schema.py``), one per source, written by ``POST /api/photo/made_from``
after an add-on has saved its file. A made photo looks like its sources, and so do its own AI edits. The passes that
group photos would hide them as copies of a source or put them in its set, and culling would offer them as a choice
against it. All of them leave the made photo out: it stands alone, with its own AI edits.
"""

import sqlite3

from db.connection import object_exists

_EDITS_OF_SQL = ('UNION SELECT e.edit_path FROM photo_ai_edits e JOIN alone ON alone.path = e.source_path) '
                 'SELECT path FROM alone')
_STANDS_ALONE_SQL = f'WITH RECURSIVE alone(path) AS (SELECT photo_path FROM photo_made_from {_EDITS_OF_SQL}'


def made_photo_paths(conn) -> set[str]:
    """Every photo that was made from others, scanned or not. A database not yet upgraded has none."""
    return _paths(conn, 'SELECT DISTINCT photo_path FROM photo_made_from')


def stands_alone_paths(conn) -> set[str]:
    """``made_photo_paths`` and the AI edits of those photos."""
    return _paths(conn, _STANDS_ALONE_SQL)


def not_alone_sql(conn) -> str:
    """The clause on ``path`` that leaves those photos out; it keeps every photo of a database not yet upgraded."""
    return f'path NOT IN ({_STANDS_ALONE_SQL})' if object_exists(conn, 'table', 'photo_made_from') else '1=1'


def _paths(conn, sql: str) -> set[str]:
    try:
        return {path for (path,) in conn.execute(sql)}
    except sqlite3.OperationalError:
        return set()


def leave_groups(conn, made: str) -> None:
    """Take ``made`` and its AI edits out of the groups a scan put them in before the link was there.

    Without this the photo stays hidden as a copy of its source until the next grouping pass. The photos it leaves get
    a new lead when it was theirs. A set it was put in by hand keeps it, also as its lead. Does not commit.
    """
    from db.ai_edits import join_ai_edits_to_original_sets
    from db.file_state import reassign_removed_leads
    from db.maintenance import evict_derived_stats_cache

    alone = [path for (path,) in conn.execute(
        f'WITH RECURSIVE alone(path) AS (SELECT ? {_EDITS_OF_SQL}', (made,))]
    marks = ','.join('?' * len(alone))
    by_hand = {path for (path,) in conn.execute(
        f'SELECT photo_path FROM photo_sequence_overrides WHERE photo_path IN ({marks})', alone)}
    detected = 'sequence_kind IS NOT NULL AND path NOT IN (SELECT photo_path FROM photo_sequence_overrides)'
    if not conn.execute(
            f'SELECT 1 FROM photos WHERE path IN ({marks}) AND (duplicate_group_id IS NOT NULL OR ({detected}) OR EXISTS '
            f'(SELECT 1 FROM photos o WHERE o.burst_group_id = photos.burst_group_id AND o.path NOT IN ({marks}))) LIMIT 1',
            [*alone, *alone]).fetchone():
        return
    reassign_removed_leads(conn, alone, stay_in_set=by_hand)
    conn.execute('UPDATE photos SET burst_group_id = NULL, is_burst_lead = 1, duplicate_group_id = NULL, '
                 f'is_duplicate_lead = 0 WHERE path IN ({marks})', alone)
    conn.execute('UPDATE photos SET sequence_kind = NULL, sequence_group_id = NULL, sequence_ev_offset = NULL, '
                 f'is_sequence_lead = 0 WHERE path IN ({marks}) AND {detected}', alone)
    join_ai_edits_to_original_sets(conn, alone[1:])
    evict_derived_stats_cache(conn)


def leave_all_groups(conn) -> None:
    """``leave_groups`` for every made photo, in the transaction in which a grouping pass writes.

    The pass computes before that, so a link can arrive in between. Does not commit.
    """
    for path in made_photo_paths(conn):
        leave_groups(conn, path)
