"""
Vector search table management for Facet.

Populates and syncs the photos_vec virtual table for sqlite-vec KNN queries.
"""

import logging
import re

from db.connection import get_connection, HAS_SQLITE_VEC
from db.schema import detect_embedding_dim

logger = logging.getLogger("facet.db_vec")

BATCH_SIZE = 5000


def _vec_table_exists(conn):
    row = conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='photos_vec'"
    ).fetchone()
    return row[0] > 0


def _vec_declared_dim(conn):
    """Embedding dimension photos_vec was declared with, or None if unknown.

    Parses the stored CREATE SQL (``embedding float[NNN]``). The vec0 table
    hard-codes its dimension at creation, so an index built for one profile's
    embeddings (e.g. CLIP 768) silently rejects or mis-stores another's
    (SigLIP 1152); comparing this against the live embedding dim catches a
    profile switch.
    """
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='photos_vec'"
    ).fetchone()
    if not row or not row[0]:
        return None
    match = re.search(r'float\s*\[\s*(\d+)\s*\]', row[0], re.IGNORECASE)
    return int(match.group(1)) if match else None


def populate_vec_table(db_path='photo_scores_pro.db'):
    """Bring photos_vec in line with the clip_embedding data.

    Creates the virtual table if it doesn't exist, detects embedding dimension
    from existing data, inserts the vectors that are missing and deletes the
    ones whose photo is gone or now has a vector of another dimension.

    Reading the indexed vectors back is slow, so one that differs from its photo's
    (or whose photo has none any more) is looked for only when vectors are missing:
    then the index was not told of every write.

    Returns:
        Number of embeddings in the index, or 0 if sqlite-vec is unavailable.
    """
    if not HAS_SQLITE_VEC:
        logger.warning("sqlite-vec not installed, skipping vector table population")
        return 0

    with get_connection(db_path, row_factory=False) as conn:
        dim = detect_embedding_dim(conn)
        if dim is None:
            logger.info("No embeddings found in database, nothing to populate")
            return 0

        expected_bytes = dim * 4

        # A library holding more than one embedding dimension (a half-finished
        # profile switch) can only be indexed for one of them — warn loudly
        # rather than silently indexing the majority and skipping the rest.
        if conn.execute("SELECT 1 FROM photos WHERE LENGTH(clip_embedding) != ? LIMIT 1", (expected_bytes,)).fetchone():
            logger.warning(
                "photos holds multiple embedding dimensions; indexing only dim=%d. "
                "Re-run the scan under one profile so all embeddings share a space.",
                dim,
            )

        # If an existing index was built for a different dimension (profile
        # switch), drop it so it is recreated at the current dim instead of
        # freezing the old space or silently rejecting new rows.
        if _vec_table_exists(conn):
            declared = _vec_declared_dim(conn)
            if declared is not None and declared != dim:
                logger.warning(
                    "photos_vec was built for dim=%d but embeddings are now dim=%d; "
                    "dropping and rebuilding the index.", declared, dim,
                )
                conn.execute("DROP TABLE photos_vec")
                conn.commit()

        if not _vec_table_exists(conn):
            conn.execute(f'''
                CREATE VIRTUAL TABLE IF NOT EXISTS photos_vec USING vec0(
                    path TEXT PRIMARY KEY,
                    embedding float[{dim}] distance_metric=cosine
                )
            ''')
            logger.info("Created photos_vec virtual table (dim=%d)", dim)

        conn.execute("BEGIN")  # one snapshot for all reads: a scan may be saving photos meanwhile
        # A dict keeps the order of the index: on a large one, deleting in any other is far slower
        surplus = dict.fromkeys(path for (path,) in conn.execute("SELECT path FROM photos_vec"))
        # Row numbers: read back in this order, the photos come off the disk in one pass
        missing = []
        for path, rowid, size in conn.execute("SELECT path, rowid, LENGTH(clip_embedding) FROM photos ORDER BY rowid"):
            if size == expected_bytes and path not in surplus:
                missing.append(rowid)
            elif size in (None, expected_bytes):
                surplus.pop(path, None)
        # Before the first delete: comparing takes seconds, and a delete locks out every other writer
        stale = [row for row in _stale_vec_rows(conn) if row[0] not in surplus] if missing else []
        conn.commit()

        delete_vec_rows(conn, surplus)
        delete_vec_rows(conn, [path for path, _, _ in stale])
        missing += [rowid for _, rowid, has_vector in stale if has_vector]
        conn.commit()

        for start in range(0, len(missing), BATCH_SIZE):
            batch = missing[start:start + BATCH_SIZE]
            conn.executemany(
                "INSERT INTO photos_vec (path, embedding) SELECT path, clip_embedding FROM photos WHERE rowid = ?",
                [(rowid,) for rowid in batch])
            conn.commit()
            logger.info("  %d/%d embeddings inserted...", start + len(batch), len(missing))

        held = conn.execute("SELECT COUNT(*) FROM photos_vec").fetchone()[0]
        logger.info("photos_vec holds %d embeddings (dim=%d): %d inserted, %d removed",
                    held, dim, len(missing), len(surplus) + len(stale))
        return held


def _stale_vec_rows(conn):
    """The index rows that do not hold their photo's own vector, as ``(path, photos.rowid, photo has a vector)``.

    SQLite compares one row at a time, so no more than two vectors are in memory. The viewer export
    empties ``clip_embedding`` and ``raw_sharpness_variance``: a photo without either came with it,
    so the index holds the only copy of its vector and its row is left out.
    """
    return conn.execute(
        "SELECT v.path, p.rowid, p.clip_embedding IS NOT NULL "
        "FROM photos_vec v CROSS JOIN photos p ON p.path = v.path "
        "WHERE p.clip_embedding IS NOT v.embedding "
        "AND (p.clip_embedding IS NOT NULL OR p.raw_sharpness_variance IS NOT NULL)"
    ).fetchall()


def sync_vec_row(conn, path, embedding_bytes):
    """Insert or update a single row in photos_vec.

    Called from the scoring pipeline when a new embedding is stored.
    No-op if sqlite-vec is not available or the table doesn't exist.
    """
    if not HAS_SQLITE_VEC:
        return
    if not _vec_table_exists(conn):
        return
    if embedding_bytes is None:
        return
    try:
        conn.execute("DELETE FROM photos_vec WHERE path = ?", (path,))
        conn.execute(
            "INSERT INTO photos_vec (path, embedding) VALUES (?, ?)",
            (path, embedding_bytes)
        )
    except Exception as e:
        logger.debug("Could not sync photos_vec for %s: %s", path, e)


def delete_vec_rows(conn, paths):
    """Delete the ``photos_vec`` rows of ``paths``, one path per statement.

    vec0 finds one row by ``path = ?``, but reads its whole path list for an ``IN`` list, however
    short: 32 rows took 690 ms that way in a 127,000-photo library, against 8 ms.
    """
    conn.executemany("DELETE FROM photos_vec WHERE path = ?", [(path,) for path in paths])


def sync_vec_batch(conn, records):
    """Batch insert/update rows in photos_vec.

    Args:
        conn: SQLite connection (with sqlite-vec loaded)
        records: List of (path, embedding_bytes) tuples
    """
    if not HAS_SQLITE_VEC:
        return
    if not records:
        return
    if not _vec_table_exists(conn):
        return
    try:
        delete_vec_rows(conn, [r[0] for r in records])
        conn.executemany(
            "INSERT INTO photos_vec (path, embedding) VALUES (?, ?)",
            records
        )
    except Exception as e:
        from utils.prepare_ahead import note_error  # not at import time: utils imports config, which imports db
        note_error(e)
        logger.debug("Could not batch sync photos_vec: %s", e)


def get_vec_count(db_path='photo_scores_pro.db'):
    """Return the number of rows in photos_vec, or 0 if unavailable."""
    if not HAS_SQLITE_VEC:
        return 0
    try:
        with get_connection(db_path, row_factory=False) as conn:
            if not _vec_table_exists(conn):
                return 0
            return conn.execute("SELECT COUNT(*) FROM photos_vec").fetchone()[0]
    except Exception:
        return 0
