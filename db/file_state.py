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
_GONE_ROWIDS = "SELECT g.rowid FROM photo_file_state fs JOIN photos g ON g.path = fs.photo_path"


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
        "changed_at = datetime('now'), changed_by = excluded.changed_by",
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
    return cleared
