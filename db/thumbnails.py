"""The stored 640 px thumbnails, one row of ``photo_thumbnails`` per photo that has one.

A thumbnail is about 46 KB. Stored inside its ``photos`` row it made every read of a
column behind it, and every update of any column, walk or rewrite those 46 KB, so it has
its own table. What the rest of the code reads from ``photos`` is ``thumbnail_bytes``,
its size, which is NULL exactly when the photo has no thumbnail. The triggers created
here keep it and ``preview_revision`` in step with every writer.

A library written by an older release still holds its thumbnails in ``photos.thumbnail``.
``move_thumbnails`` moves them once. It first writes ``photos`` again without them, in one
transaction: emptying the rows in place would leave them scattered over the file, and a
cold read of the whole table as slow as before. Then it moves the thumbnails out of the
old table in small commits, so a stopped move goes on from where it was. All of it takes
minutes on a large library and is never part of ``init_database``: whoever holds the
library lock calls it, a command line job before its own work and the viewer on a
background thread.

``upgrade_library`` also calculates ``photos.dynamic_range_stops`` again, once: releases up to
1.34 took gamma-coded grey values for light, so their numbers were about half the real stops.
The stored histogram gives the number of a scan (rarely one a few hundredths beside it). A stopped
calculation leaves both scales in the library; ``refill_pending`` is True until it is complete.

The empty ``photos.thumbnail`` column stays, with two triggers that refuse a value in it.
Without the column an older release would add it back and store thumbnails where nothing
reads them. The triggers also say that a library has been converted.
"""

import logging
import os
import sqlite3
import time
from collections.abc import Callable, Iterable
from contextlib import closing, contextmanager

from db.connection import object_exists
from db.pattern_names import RENAMED_PATTERN_SQL, rename_patterns, rename_pending
from db.problems import database_problem, is_disk_full

logger = logging.getLogger("facet.thumbnails")

GET_THUMBNAIL_SQL = "SELECT thumbnail FROM photo_thumbnails WHERE photo_path = ?"
_SAVE_SQL = (
    "INSERT INTO photo_thumbnails (photo_path, thumbnail) VALUES (?, ?) "
    "ON CONFLICT(photo_path) DO UPDATE SET thumbnail = excluded.thumbnail"
)

# Photos moved per commit: about 10 MB, so a writer that waits is not kept waiting long.
MOVE_BATCH_PHOTOS = 200
# Rewritten per commit: about 5 MB, because an update rewrites the embeddings of the row too.
REFILL_BATCH_PHOTOS = 500
# PRAGMA user_version of a library whose dynamic_range_stops are stops of light.
DYNAMIC_RANGE_VERSION = 2
_COPY_BATCH_PHOTOS = 2000
# The copy of a photo without its thumbnail, its indexes and the WAL: 7 KB in a viewer export without vectors,
# 13 KB with one 768-dimension vector, 27 KB with two of 1152.
_FREE_SPACE_BYTES_PER_PHOTO = 30_000
_FREE_SPACE_FLOOR_BYTES = 256 * 1024 * 1024
# What on_progress reports when photos is copied and only the thumbnails remain.
_COPY_SHARE = 0.4

# The old photos table, until its last thumbnail has been moved.
_OLD_TABLE = 'photos_before_move'
_GUARD_TRIGGER = 'photos_thumbnail_moved_update'
_GUARD_MESSAGE = 'this library was upgraded by a newer Facet: update Facet to add photos to it'
_GUARDS = {
    'photos_thumbnail_moved_insert': (
        "BEFORE INSERT ON photos WHEN NEW.thumbnail IS NOT NULL BEGIN "
        f"SELECT RAISE(ABORT, '{_GUARD_MESSAGE}'); END"),
    _GUARD_TRIGGER: (
        "BEFORE UPDATE OF thumbnail ON photos WHEN NEW.thumbnail IS NOT NULL BEGIN "
        f"SELECT RAISE(ABORT, '{_GUARD_MESSAGE}'); END"),
}
_THUMBNAIL_TRIGGERS = {
    'photo_thumbnails_added': (
        "AFTER INSERT ON photo_thumbnails BEGIN "
        "UPDATE photos SET thumbnail_bytes = length(NEW.thumbnail) WHERE path = NEW.photo_path; END"),
    'photo_thumbnails_changed': (
        "AFTER UPDATE OF thumbnail ON photo_thumbnails BEGIN "
        "UPDATE photos SET thumbnail_bytes = length(NEW.thumbnail), preview_revision = CASE "
        "WHEN OLD.thumbnail IS NOT NEW.thumbnail THEN lower(hex(randomblob(16))) ELSE preview_revision END "
        "WHERE path = NEW.photo_path; END"),
    'photo_thumbnails_removed': (
        "AFTER DELETE ON photo_thumbnails BEGIN "
        "UPDATE photos SET thumbnail_bytes = NULL WHERE path = OLD.photo_path; END"),
}
# Written by older releases, on the column that is empty now.
_OLD_PREVIEW_TRIGGER = 'photos_preview_revision'
_OLD_INDEX_TERM = 'length(thumbnail)'


class ThumbnailMoveError(RuntimeError):
    """The thumbnails could not be moved; the message says why, for the person running Facet."""


def thumbnail_sql(photos: str = 'photos') -> str:
    """The stored thumbnail of the row of ``photos`` (a table name or alias), NULL without one."""
    return f"(SELECT pt.thumbnail FROM photo_thumbnails pt WHERE pt.photo_path = {photos}.path)"


def get_thumbnail(conn, path) -> bytes | None:
    """The stored thumbnail of ``path``, or None."""
    row = conn.execute(GET_THUMBNAIL_SQL, (path,)).fetchone()
    return row[0] if row else None


def save_thumbnails(conn, thumbnails: Iterable[tuple[str, bytes]]) -> None:
    """Store ``(path, jpeg bytes)`` pairs, whose ``photos`` rows must exist already."""
    conn.executemany(_SAVE_SQL, thumbnails)


def move_pending(conn, schema='main') -> bool:
    """True when some thumbnails may not be in ``photo_thumbnails`` yet."""
    return object_exists(conn, 'table', 'photos', schema) and (
        not object_exists(conn, 'trigger', _GUARD_TRIGGER, schema) or object_exists(conn, 'table', _OLD_TABLE, schema))


def refill_pending(conn) -> bool:
    """True when ``photos.dynamic_range_stops`` still holds the numbers of a release up to 1.34."""
    return (conn.execute('PRAGMA user_version').fetchone()[0] < DYNAMIC_RANGE_VERSION
            and object_exists(conn, 'table', 'photos')
            and conn.execute('SELECT 1 FROM photos LIMIT 1').fetchone() is not None)


def upgrade_pending_at(db_path) -> bool:
    """True when ``upgrade_library`` has work to do in a database file. False when there is no file."""
    from db.connection import read_only_uri
    if not os.path.exists(db_path):
        return False
    with closing(sqlite3.connect(read_only_uri(db_path), uri=True)) as conn:
        return move_pending(conn) or rename_pending(conn) or refill_pending(conn)


def require_moved(db_path) -> None:
    """Refuse a database that still needs ``upgrade_library``, for a command that cannot run it."""
    if upgrade_pending_at(db_path):
        raise ThumbnailMoveError(
            f"{db_path} was last used by an older Facet and needs a one-time upgrade first. "
            f"Stop the viewer that uses it, then run: python database.py --db {db_path}")


def _holds_thumbnails(conn) -> bool:
    return conn.execute("SELECT 1 FROM photos WHERE thumbnail IS NOT NULL LIMIT 1").fetchone() is not None


def _create_triggers(conn, triggers) -> None:
    for name, body in triggers.items():
        conn.execute(f'CREATE TRIGGER IF NOT EXISTS {name} {body}')


def finish_if_nothing_to_move(conn) -> None:
    """Mark a database that has no thumbnail to move, a new or an empty one, as converted."""
    if not move_pending(conn) or object_exists(conn, 'table', _OLD_TABLE) or _holds_thumbnails(conn):
        return
    conn.execute(f'DROP TRIGGER IF EXISTS {_OLD_PREVIEW_TRIGGER}')
    for name, sql in conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type = 'index' AND tbl_name = 'photos'").fetchall():
        if _OLD_INDEX_TERM in (sql or ''):
            conn.execute(f'DROP INDEX {name}')
    # move_pending looks for _GUARD_TRIGGER, so that one comes last: a start stopped in between
    # is completed by the next.
    _create_triggers(conn, _THUMBNAIL_TRIGGERS)
    _create_triggers(conn, _GUARDS)


def upgrade_space_needed(conn) -> int:
    """Free bytes an upgrade needs beside the database; enough for building its indexes too."""
    photos = conn.execute('SELECT COUNT(*) FROM photos').fetchone()[0]
    return _FREE_SPACE_FLOOR_BYTES + photos * _FREE_SPACE_BYTES_PER_PHOTO


def upgrade_space_needed_at(db_path) -> int | None:
    """``upgrade_space_needed`` of a database file, None when it cannot be read."""
    from db.connection import read_only_uri
    try:
        with closing(sqlite3.connect(read_only_uri(db_path), uri=True)) as conn:
            return upgrade_space_needed(conn)
    except sqlite3.Error:
        return None


def _check_free_space(conn) -> None:
    db_path = conn.execute('PRAGMA database_list').fetchone()[2]
    if not db_path:
        return
    from db.maintenance import check_disk_space  # it imports this module
    ok, free, needed = check_disk_space(db_path, upgrade_space_needed(conn), margin=1)
    if not ok:
        raise ThumbnailMoveError(
            f"not enough free disk space next to the database: {needed / 1e9:.1f} GB needed, "
            f"{free / 1e9:.1f} GB free")


@contextmanager
def _transaction(conn):
    conn.execute('BEGIN IMMEDIATE')
    try:
        yield
        conn.execute('COMMIT')
    finally:
        if conn.in_transaction:
            conn.execute('ROLLBACK')


class _Stopped(Exception):
    """``should_stop`` answered True."""


def move_thumbnails(conn, should_stop: Callable[[], bool] = lambda: False,
                    on_progress: Callable[[float], None] = lambda share: None) -> bool:
    """Move every thumbnail out of ``photos``. True once complete, False when stopped before.

    ``conn`` is an autocommit connection (``isolation_level=None``) on a database that
    ``init_database`` has brought up to date; the caller holds the library lock.
    ``on_progress`` receives the share that is done, from 0 to 1.
    """
    if not move_pending(conn):
        return True
    try:
        if not object_exists(conn, 'table', _OLD_TABLE):
            _check_free_space(conn)
            _rewrite_photos(conn, should_stop, on_progress)
        _empty_old_table(conn, should_stop, on_progress)
    except _Stopped:
        return False
    return True


def _rowid_ranges(conn, table, size, should_stop):
    """``(after, upto, photos so far)`` for each batch of ``size`` rows; raises ``_Stopped``."""
    last, done = -1, 0
    while True:
        if should_stop():
            raise _Stopped
        upto, count = conn.execute(
            f'SELECT MAX(rowid), COUNT(*) FROM (SELECT rowid FROM {table} WHERE rowid > ? ORDER BY rowid LIMIT ?)',
            (last, size)).fetchone()
        if not count:
            return
        done += count
        yield last, upto, done
        last = upto


@contextmanager
def dynamic_range_function(conn):
    """``stored_dynamic_range`` for SQL. SQLite makes a Ctrl+C inside it an OperationalError; this makes it one again."""
    from analyzers.technical import stored_dynamic_range  # OpenCV, which no other use of this module needs
    failures = []

    def calculate(histogram):
        try:
            return stored_dynamic_range(histogram)
        except Exception as error:
            failures.append(error)
            raise

    conn.create_function('stored_dynamic_range', 1, calculate, deterministic=True)
    try:
        yield
    except sqlite3.OperationalError as ex:
        # Python mostly raises the interrupt before the first line of calculate, where nothing can note it.
        if not failures and 'user-defined function raised exception' in str(ex):
            raise KeyboardInterrupt from None
        raise


def _refill_dynamic_range(conn, should_stop, on_progress) -> bool:
    """Calculate ``dynamic_range_stops`` from the stored histograms. True once complete, False when stopped before.

    A stopped one starts over but writes only what is not right yet. Without a readable histogram
    the number is unknown and becomes NULL.
    """
    if not refill_pending(conn):
        return True
    from db.stats_cache import invalidate_metric_ranges
    total = conn.execute('SELECT COUNT(*) FROM photos').fetchone()[0]
    try:
        with dynamic_range_function(conn):
            for after, upto, done in _rowid_ranges(conn, 'photos', REFILL_BATCH_PHOTOS, should_stop):
                conn.execute(
                    'UPDATE photos SET dynamic_range_stops = stored_dynamic_range(histogram_data) '
                    'WHERE rowid > ? AND rowid <= ? '
                    'AND dynamic_range_stops IS NOT stored_dynamic_range(histogram_data)', (after, upto))
                on_progress(done / total)
    except _Stopped:
        return False
    invalidate_metric_ranges(conn)
    conn.execute(f'PRAGMA user_version = {DYNAMIC_RANGE_VERSION}')
    return True


def _rewrite_photos(conn, should_stop, on_progress) -> None:
    """Replace ``photos`` by a copy without thumbnails and keep the old table as ``_OLD_TABLE``.

    Row ids stay: photo frames and the full-text index refer to them. The two pragmas keep
    the other tables' references and triggers on the name ``photos`` through the renames.
    They are set before the transaction because ``foreign_keys`` cannot change inside one.
    """
    conn.execute('PRAGMA foreign_keys = OFF')
    conn.execute('PRAGMA legacy_alter_table = ON')
    try:
        with dynamic_range_function(conn), _transaction(conn):
            create = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'photos'").fetchone()[0]
            attached = conn.execute(
                "SELECT type, name, sql FROM sqlite_master WHERE tbl_name = 'photos' "
                "AND type IN ('index', 'trigger') AND sql IS NOT NULL").fetchall()
            conn.execute('CREATE TABLE photos_moved ' + create[create.index('('):])
            columns = [row[1] for row in conn.execute('PRAGMA table_info(photos)')]
            values = {'thumbnail': 'NULL', 'thumbnail_bytes': 'length(thumbnail)',
                      'composition_pattern': RENAMED_PATTERN_SQL,
                      'dynamic_range_stops': 'stored_dynamic_range(histogram_data)'}
            copy = (f"INSERT INTO photos_moved (rowid, {', '.join(columns)}) "
                    f"SELECT rowid, {', '.join(values.get(c, c) for c in columns)} FROM photos "
                    "WHERE rowid > ? AND rowid <= ? ORDER BY rowid")
            total = conn.execute('SELECT COUNT(*) FROM photos').fetchone()[0]
            for after, upto, done in _rowid_ranges(conn, 'photos', _COPY_BATCH_PHOTOS, should_stop):
                conn.execute(copy, (after, upto))
                on_progress(done / total * _COPY_SHARE)
            for kind, name, _sql in attached:
                conn.execute(f'DROP {kind} "{name}"')
            conn.execute(f'ALTER TABLE photos RENAME TO {_OLD_TABLE}')
            conn.execute('ALTER TABLE photos_moved RENAME TO photos')
            for _kind, name, sql in attached:
                if should_stop():
                    raise _Stopped
                if name != _OLD_PREVIEW_TRIGGER and _OLD_INDEX_TERM not in sql:
                    conn.execute(sql)
            _create_triggers(conn, _GUARDS)
            conn.execute('ANALYZE photos')
    finally:
        conn.execute('PRAGMA legacy_alter_table = OFF')
        conn.execute('PRAGMA foreign_keys = ON')


def _empty_old_table(conn, should_stop, on_progress) -> None:
    total = conn.execute('SELECT COUNT(*) FROM photos').fetchone()[0]
    left = conn.execute(f'SELECT COUNT(*) FROM {_OLD_TABLE}').fetchone()[0]
    for after, upto, done in _rowid_ranges(conn, _OLD_TABLE, MOVE_BATCH_PHOTOS, should_stop):
        with _transaction(conn):
            # A photo that left the library since photos was rewritten has no row to refer to.
            conn.execute(
                'INSERT INTO photo_thumbnails (photo_path, thumbnail) '
                f'SELECT old.path, old.thumbnail FROM {_OLD_TABLE} old JOIN photos ON photos.path = old.path '
                'WHERE old.rowid > ? AND old.rowid <= ? AND old.thumbnail IS NOT NULL', (after, upto))
            conn.execute(f'DELETE FROM {_OLD_TABLE} WHERE rowid > ? AND rowid <= ?', (after, upto))
        moved = (total - left + done) / total if total else 1
        on_progress(_COPY_SHARE + moved * (1 - _COPY_SHARE))
    with _transaction(conn):
        conn.execute(f'DROP TABLE {_OLD_TABLE}')
        _create_triggers(conn, _THUMBNAIL_TRIGGERS)


def upgrade_library(db_path, should_stop: Callable[[], bool] = lambda: False,
                    on_progress: Callable[[float], None] = lambda share: None,
                    on_connect: Callable[[sqlite3.Connection | None], None] = lambda conn: None,
                    name_backup: bool = True) -> bool:
    """Bring ``db_path`` up to date: move its thumbnails, rename its old composition patterns and
    calculate its dynamic range again.

    The caller holds the library lock. ``name_backup`` is False for a private copy, which needs none.

    ``on_connect`` receives the connection while it is open and None after, so another
    thread can interrupt it. True once complete, False when stopped before.

    Raises ``ThumbnailMoveError`` when the disk is or gets full; the next call goes on from there.
    """
    if name_backup:
        from db.maintenance import log_backup_state  # it imports this module
        log_backup_state(db_path)
    try:
        return _upgrade_library(db_path, should_stop, on_progress, on_connect)
    except sqlite3.OperationalError as ex:
        if not is_disk_full(ex):
            raise
        raise ThumbnailMoveError(database_problem(ex, db_path, upgrade_space_needed_at(db_path))) from ex


def _upgrade_library(db_path, should_stop, on_progress, on_connect) -> bool:
    from db.connection import apply_pragmas, load_sqlite_vec
    from db.schema import init_database
    init_database(db_path, build_photo_indexes=False)
    started = last_log = time.monotonic()

    def report(share):
        nonlocal last_log
        on_progress(share)
        if time.monotonic() - last_log >= 5:
            last_log = time.monotonic()
            logger.info("  %.0f %%", share * 100)

    with closing(sqlite3.connect(db_path, isolation_level=None, check_same_thread=False)) as conn:
        load_sqlite_vec(conn)
        apply_pragmas(conn)
        on_connect(conn)
        try:
            if move_pending(conn):
                logger.info("Moving the thumbnails to their own table, once. This takes minutes on a "
                            "large library. Stopping it is safe: the next start goes on from there.")
                # The copy of photos has the new names and numbers already, so the last two find little to do.
                complete = (move_thumbnails(conn, should_stop, report)
                            and rename_patterns(conn, should_stop, lambda share: None)
                            and _refill_dynamic_range(conn, should_stop, lambda share: None))
            else:
                complete = True
                if rename_pending(conn):
                    logger.info("Renaming four composition patterns")
                    complete = rename_patterns(conn, should_stop, report)
                if complete and refill_pending(conn):
                    logger.info("Calculating the dynamic range again from the stored histograms, once. "
                                "Stopping it is safe: the next start goes on from there.")
                    complete = _refill_dynamic_range(conn, should_stop, report)
        finally:
            on_connect(None)
    if complete:
        logger.info("Library upgraded in %.0f s", time.monotonic() - started)
    return complete
