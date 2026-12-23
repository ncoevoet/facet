"""Four composition patterns are stored under the name of what SAMP-Net pools over.

Releases before that stored them under names shifted by one place: 'horizontal' marked photos
split into left and right. ``db.thumbnails.upgrade_library`` replaces the old names in photos and
in smart album rules together, so a rule keeps selecting the same photos. No new name repeats an
old one: an old row is recognised by its name alone, a stopped upgrade goes on where it was, and
rows that an older release writes later are found by the next one.
"""

from collections.abc import Callable

from db.connection import object_exists

RENAMED_PATTERNS = {
    'global': 'top_bottom',
    'horizontal': 'left_right',
    'vertical': 'diagonal_down',
    'triangular': 'diagonal_up',
}
RENAMED_PATTERN_SQL = (
    "CASE composition_pattern "
    + " ".join(f"WHEN '{old}' THEN '{new}'" for old, new in RENAMED_PATTERNS.items())
    + " ELSE composition_pattern END"
)

# Rewritten per commit: about 5 MB, because an update rewrites the embeddings of the row too.
_BATCH_PHOTOS = 500
_OLD_NAMES_SQL = ", ".join(f"'{old}'" for old in RENAMED_PATTERNS)
_RULE_SQL = ("json_extract(CASE WHEN json_valid(smart_filter_json) THEN smart_filter_json END, "
             "'$.composition_pattern')")


def rename_pending(conn) -> bool:
    """True when a photo or a smart album rule has an old name.

    Photos are looked up in their index only: without it (a library whose indexes are still being
    built) the answer would read the whole table, so it waits for a later call.
    """
    if object_exists(conn, 'index', 'idx_composition_pattern') and conn.execute(
            f"SELECT 1 FROM photos WHERE composition_pattern IN ({_OLD_NAMES_SQL}) LIMIT 1").fetchone():
        return True
    return object_exists(conn, 'table', 'albums') and conn.execute(
        f"SELECT 1 FROM albums WHERE {_RULE_SQL} IN ({_OLD_NAMES_SQL}) LIMIT 1").fetchone() is not None


def rename_patterns(conn, should_stop: Callable[[], bool], on_progress: Callable[[float], None]) -> bool:
    """Replace the old names. True once complete, False when stopped before.

    ``conn`` is an autocommit connection, so every statement is one short transaction.
    """
    conn.execute("DELETE FROM stats_cache WHERE key = 'composition_patterns'")
    total = conn.execute(
        f"SELECT COUNT(*) FROM photos WHERE composition_pattern IN ({_OLD_NAMES_SQL})").fetchone()[0]
    done = 0
    while done < total:
        if should_stop():
            return False
        changed = conn.execute(
            f"UPDATE photos SET composition_pattern = {RENAMED_PATTERN_SQL} WHERE rowid IN "
            f"(SELECT rowid FROM photos WHERE composition_pattern IN ({_OLD_NAMES_SQL}) LIMIT ?)",
            (_BATCH_PHOTOS,)).rowcount
        if not changed:
            break
        done += changed
        on_progress(done / total)
    for old, new in RENAMED_PATTERNS.items():
        conn.execute(
            "UPDATE albums SET smart_filter_json = json_set(smart_filter_json, '$.composition_pattern', ?) "
            f"WHERE {_RULE_SQL} = ?", (new, old))
    return True
