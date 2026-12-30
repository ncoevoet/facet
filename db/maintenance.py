"""
Database maintenance functions for Facet.

VACUUM, ANALYZE, optimization, and viewer database export.
"""

import glob
import hashlib
import json
import logging
import os
import re
import secrets
import shlex
import shutil
import sqlite3
import time
from contextlib import closing, contextmanager, suppress
from datetime import datetime
from functools import partial
from io import BytesIO
from pathlib import Path

from int_affinity import storable_int
from db.connection import apply_pragmas, read_only_uri, read_write_uri
from db.thumbnails import upgrade_pending_at, require_moved, save_thumbnails, upgrade_library
from db.picture_pool import picture_pool
from db.problems import (
    ViewerExportDamagedError,
    ViewerExportError,
    ViewerExportIntegrityError,
    is_disk_full,
)
from db.file_state import FileState, gone_lead_paths, mark_gone, reassign_removed_leads
from db.made_from import leave_groups
from db.schema import table_exists
from db.stats_cache import FACE_CLUSTERING_KEY, PERCENTILES_SNAPSHOT_KEY, invalidate_metric_ranges

logger = logging.getLogger("facet.db_maintenance")

_PATH_PRESENT = 'present'
_PATH_DELETED = 'deleted'
_PATH_INACCESSIBLE = 'inaccessible'

_MIN_BACKUPS_TO_KEEP = 1

# Rows per batch of the viewer export: its IN (...) lists and its pages of pictures.
_EXPORT_BATCH_SIZE = 200

# TEMP space an incremental export may use for thumbnails prepared before it
# reserves the viewer's writer.
_PREPARED_THUMBNAIL_CAP = 256 * 1024 * 1024

# stats_cache rows that are library STATE rather than an aggregate derived from
# the photo rows, so a photo delete keeps them while it invalidates the rest.
# GLOB patterns, not LIKE: GLOB is case-sensitive and `_` is literal in it. The
# writers live above db in the import graph (sync, optimization, facet, api), so
# the keys are spelled here; tests/test_cleanup_missing_photos.py builds each one
# through its producer's own key function and fails if a pattern drifts.
DURABLE_STATS_CACHE_KEY_GLOBS: tuple[str, ...] = (
    PERCENTILES_SNAPSHOT_KEY,          # the distribution stored aggregates were normalized with
    FACE_CLUSTERING_KEY,               # faces.clustering_record: compared with the faces, so it cannot be stale
    'immich_synced_paths:*',           # sync.immich: paths last pushed active (drives explicit clears)
    'immich_webhook_pending:*',        # sync.immich: webhook assets Facet has not scored yet
    'keeper_head:*',                   # optimization.keeper_head: trained head weights
    'ranker_metrics:*',                # optimization.personal_ranker: last-train metrics
    'refresh_thumbnails_watermark',    # facet --refresh-thumbnails resume point
    'thumbnail_dims_repaired',         # api.db_helpers one-shot repair marker
)
# optimization.auto_retrain's per-scope "comparisons since last train" counters,
# kept only when the caller asks (see delete_photo_rows).
AUTO_RETRAIN_COUNTER_KEY_GLOB = 'auto_retrain_pending:*'


def evict_derived_stats_cache(cursor, preserve_auto_retrain_counters=True):
    """Drop every stats_cache row derived from the photo rows, keeping library state."""
    kept = DURABLE_STATS_CACHE_KEY_GLOBS
    if preserve_auto_retrain_counters:
        kept += (AUTO_RETRAIN_COUNTER_KEY_GLOB,)
    cursor.execute(
        "DELETE FROM stats_cache WHERE NOT (" + " OR ".join(["key GLOB ?"] * len(kept)) + ")",
        kept)


def _classify_missing_path(path):
    """Classify a stored photo path as present, genuinely deleted, or merely
    inaccessible (permission denied or an unmounted/absent parent).

    A path is deletable only when its own entry is absent (``ENOENT``) and its
    parent directory exists and is readable+searchable. A ``chmod 000`` parent,
    an unreadable share, or a whole missing subtree (unmounted root) surfaces as
    ``ENOENT``/``EACCES`` and is classified inaccessible so it is preserved
    rather than cascade-deleted.
    """
    try:
        os.lstat(path)
        return _PATH_PRESENT
    except FileNotFoundError:
        pass
    except OSError:
        return _PATH_INACCESSIBLE
    parent = os.path.dirname(path) or os.sep
    try:
        os.lstat(parent)
    except OSError:
        return _PATH_INACCESSIBLE
    if not os.access(parent, os.R_OK | os.X_OK):
        return _PATH_INACCESSIBLE
    return _PATH_DELETED


def is_path_deleted(path):
    """True only when ``path`` is genuinely gone: its entry is absent and its parent is readable."""
    return _classify_missing_path(path) == _PATH_DELETED


def _make_private_directory(parent, prefix):
    """Create a fresh 0700 directory in ``parent``.

    Not ``tempfile.mkdtemp``: on Windows it takes a refused create for a name
    collision and retries billions of times.
    """
    while True:
        directory = str(parent / f'{prefix}{secrets.token_hex(4)}')
        try:
            os.mkdir(directory, 0o700)
        except FileExistsError:
            continue
        return directory


def _remove_private_directory(directory, remove):
    """Remove a directory from _make_private_directory, warning when it stays."""
    # A cleanup failure must neither hide the body's error nor turn completed
    # work into one.
    with suppress(OSError):
        remove(directory)
    if os.path.lexists(directory):
        logger.warning("Could not remove temporary directory %s; remove it once no database command runs",
                       directory)


@contextmanager
def _temp_files_beside(conn):
    """Make SQLite write its temporary files into a private folder beside the database.

    VACUUM builds a second copy of the library in a temporary file, which by
    default lands on the system drive. ``temp_store_directory`` is the one
    setting that works on every platform: SQLite reads ``SQLITE_TMPDIR`` once,
    when it initialises, so setting it from Python is too late on Linux and
    macOS. The pragma is deprecated and process-wide, so it is restored on exit
    and only single-threaded commands may use this. It refuses a folder with the
    Windows read-only flag (common on Pictures and Documents), hence a new
    subfolder rather than the database's own folder.

    Yields ``(database_file, moved)``. ``database_file`` is the path SQLite has
    open, with symlinks resolved where the write-ahead log follows them; ``moved``
    is False when this SQLite build ignores the pragma.

    Raises:
        RuntimeError: the folder beside the database cannot be written.
    """
    database_file = next(row[2] for row in conn.execute('PRAGMA database_list') if row[1] == 'main')

    def current():
        row = conn.execute('PRAGMA temp_store_directory').fetchone()
        return row[0] if row else ''

    def assign(value):
        quoted = value.replace("'", "''")
        conn.execute(f"PRAGMA temp_store_directory = '{quoted}'")

    try:
        # A short name: the export vacuums inside its own private folder, and Windows
        # limits the whole path to 260 characters.
        directory = _make_private_directory(Path(database_file).absolute().parent, '.vacuum-')
    except OSError as ex:
        raise RuntimeError(
            f'Cannot vacuum {database_file}: no temporary folder can be created beside it '
            f'({ex.strerror or ex}). Make its folder writable and retry.') from ex
    try:
        previous = current()
        assign(directory)
        try:
            yield database_file, current() == directory
        finally:
            assign(previous)
    finally:
        # rmdir: only ever our own, empty folder.
        _remove_private_directory(directory, os.rmdir)


def vacuum_database(db_path='photo_scores_pro.db', verbose=True):
    """Run VACUUM to reclaim space and defragment the database.

    The working copy goes to a temporary file beside the database, not to
    memory. Refuses to start unless that volume has room for the copy and the
    write-ahead log, each as large as the data; when its free space cannot be
    read, warns and goes on, since a VACUUM that fills the disk rolls back.

    Args:
        db_path: Path to SQLite database
        verbose: If True, print progress

    Returns:
        Tuple of (old_size, new_size) in bytes

    Raises:
        RuntimeError: not enough free disk space, or the database's folder cannot
            be written; the database is not touched.
    """
    old_size = os.path.getsize(db_path) if os.path.exists(db_path) else 0

    if verbose:
        logger.info("Running VACUUM on %s...", db_path)
        logger.info("  Before: %.2f MB", old_size / 1024 / 1024)

    # closing(): a failed or refused VACUUM must not leave the connection open.
    with closing(sqlite3.connect(db_path)) as conn:
        _vacuum_in_place(conn)

    new_size = os.path.getsize(db_path)

    if verbose:
        logger.info("  After: %.2f MB", new_size / 1024 / 1024)
        saved = old_size - new_size
        if saved > 0:
            logger.info("  Saved: %.2f MB (%.1f%%)", saved / 1024 / 1024, saved / old_size * 100)
        else:
            logger.info("  No space reclaimed (database was already compacted)")

    return old_size, new_size


def _vacuum_in_place(conn):
    # busy_timeout lets VACUUM wait for a concurrent viewer reader instead of
    # failing instantly with "database is locked"; isolation_level=None keeps
    # VACUUM out of an implicit transaction (it cannot run inside one).
    conn.isolation_level = None

    def pragma(name):
        return conn.execute(f"PRAGMA {name}").fetchone()[0]

    # First, so that an unwritable folder is refused before anything writes to it.
    with _temp_files_beside(conn) as (database_file, moved):
        apply_pragmas(conn)
        # apply_pragmas asks for in-memory temp storage, under which VACUUM holds
        # its whole copy of the database in RAM.
        conn.execute("PRAGMA temp_store = FILE")
        live_bytes = (pragma('page_count') - pragma('freelist_count')) * pragma('page_size')
        if not moved:
            logger.warning("  This SQLite build cannot move its temporary files; VACUUM also needs "
                           "~%.1f GB free in the system temp folder", live_bytes / 1e9)
        # The temporary copy and the write-ahead log that carries it back.
        try:
            ok, free, required = check_disk_space(database_file, 2 * live_bytes, margin=1.1)
        except OSError as ex:
            logger.warning("  Cannot read the free space for %s (%s); VACUUM needs ~%.1f GB there",
                           database_file, ex, 2.2 * live_bytes / 1e9)
        else:
            if not ok:
                raise RuntimeError(
                    f'Not enough free space to vacuum {database_file}: need ~{required / 1e9:.1f} GB '
                    f'on its drive, only {free / 1e9:.1f} GB free')
        conn.execute("VACUUM")


def analyze_database(db_path='photo_scores_pro.db', verbose=True):
    """Run ANALYZE to update query planner statistics.

    Args:
        db_path: Path to SQLite database
        verbose: If True, print progress
    """
    if verbose:
        logger.info("Running ANALYZE on %s...", db_path)

    conn = sqlite3.connect(db_path)
    apply_pragmas(conn)  # busy_timeout so ANALYZE waits out a concurrent reader
    conn.execute("ANALYZE")
    conn.close()

    if verbose:
        logger.info("  Query planner statistics updated.")


def optimize_database(db_path='photo_scores_pro.db', verbose=True):
    """Run VACUUM + ANALYZE for full database optimization.

    Args:
        db_path: Path to SQLite database
        verbose: If True, print progress
    """
    if verbose:
        logger.info("Optimizing database: %s", db_path)

    vacuum_database(db_path, verbose)
    analyze_database(db_path, verbose)

    if verbose:
        logger.info("Database optimization complete.")


def check_disk_space(target_path, needed_bytes, margin=1.2):
    """Check whether the volume holding target_path has room for needed_bytes.

    Args:
        target_path: A file or directory on the volume to probe.
        needed_bytes: Raw bytes the operation is expected to write.
        margin: Safety multiplier applied to needed_bytes (default 1.2).

    Returns:
        Tuple of (ok, free_bytes, required_bytes).
    """
    probe_dir = target_path if os.path.isdir(target_path) else os.path.dirname(os.path.abspath(target_path)) or '.'
    free = shutil.disk_usage(probe_dir).free
    required = int(needed_bytes * margin)
    return free >= required, free, required


_SQLITE_COMPANION_SUFFIXES = ('-wal', '-shm', '-journal')


@contextmanager
def _private_database_path(target_path, purpose):
    """Yield a not-yet-created database path inside a private sibling directory.

    The 0700 directory keeps the copy and its journals unreadable while they are
    built; SQLite creates the database file itself with its default mode, as a
    direct connect to the destination would, so once linked into place it is as
    readable as any other new database. Everything is removed on every exit, except while another
    program holds the copy open.
    """
    target = Path(target_path).absolute()
    directory = _make_private_directory(target.parent, f'.{target.name}.{purpose}-')
    copy = os.path.join(directory, target.name)

    def remove(folder):
        # A copy that stays keeps the lock file of its backup: by it, a later backup removes the folder.
        with suppress(FileNotFoundError):
            os.remove(copy)
        shutil.rmtree(folder, ignore_errors=True)

    try:
        yield copy
    finally:
        _remove_private_directory(directory, remove)


_SQLITE_BUSY, _SQLITE_LOCKED = 5, 6  # Python 3.10 has no names for them


def _sqlite_backup(source, destination, pages):
    """Copy in one SQLite destination transaction, with bounded lock contention.

    A live source must be copied with pages=-1: SQLite restarts a stepped copy
    whenever another connection writes the source between two steps, so a busy
    library could keep a stepped copy from ever finishing. One step reads one
    snapshot instead. Step only a private source that nobody else writes.

    sqlite3.backup otherwise retries BUSY/LOCKED indefinitely. Reset the deadline
    on progress so a large, actively copying database has no arbitrary timeout.
    An exception from progress aborts and rolls back SQLite's backup transaction.
    """
    busy_since = None

    def progress(status, remaining, total):
        nonlocal busy_since
        if status in (_SQLITE_BUSY, _SQLITE_LOCKED):
            now = time.monotonic()
            if busy_since is None:
                busy_since = now
            elif now - busy_since >= 5:
                raise sqlite3.OperationalError('database is locked (another program kept it busy during the whole copy)')
        else:
            busy_since = None

    source.backup(destination, pages=pages, progress=progress, sleep=0.1)


def _database_disk_size(path):
    """Include uncheckpointed pages when estimating space for a live database."""
    size = os.path.getsize(path)
    try:
        size += os.path.getsize(str(path) + '-wal')
    except FileNotFoundError:
        pass  # The final WAL connection may checkpoint/remove it concurrently.
    return size


def _check_new_database_companions(output_path):
    # A surviving WAL can override a newly published main file with old data.
    # Never delete these files: an unlinked database may still have live users.
    for suffix in _SQLITE_COMPANION_SUFFIXES:
        companion = str(output_path) + suffix
        if os.path.lexists(companion):
            raise FileExistsError(
                f'Cannot publish database at {output_path}: SQLite companion '
                f'{companion} exists without its main database; close its users '
                'and recover the database before retrying')


def _publish_new_database(staging_path, output_path):
    """Publish without replacing any existing file; fail closed on unsupported FS."""
    _check_new_database_companions(output_path)
    try:
        os.link(staging_path, output_path)
    except FileExistsError:
        raise
    except OSError as ex:
        raise OSError(
            f'Cannot publish database atomically at {output_path}: the destination '
            'filesystem must support hard links; use a local filesystem and retry') from ex


def _check_export_space(output_path, needed_bytes):
    ok, free, required = check_disk_space(output_path, needed_bytes)
    if not ok:
        raise RuntimeError(
            f'Not enough free space for viewer export: need ~{required / 1e9:.1f} GB, '
            f'only {free / 1e9:.1f} GB free (including staging/journal space)')


def sqlite_file_family(path):
    """The literal and resolved paths of a database and of its SQLite companions."""
    return {
        Path(base + suffix).resolve()
        for base in {str(path), str(Path(path).resolve())}
        for suffix in ('', *_SQLITE_COMPANION_SUFFIXES)
    }


def paths_overlap(first, second):
    """True when a path of one set names, or is a hard link of, a path of the other."""
    if first & second:
        return True
    for one in first:
        for other in second:
            try:
                if one.samefile(other):
                    return True
            except FileNotFoundError:
                pass  # An idle SQLite connection can remove a WAL/SHM file.
    return False


def _check_export_paths(source_db, output_path):
    # Compare both families: a source called viewer.db-wal is destroyed when
    # SQLite first opens viewer.db, even if viewer.db does not exist yet.
    if paths_overlap(sqlite_file_family(source_db), sqlite_file_family(output_path)):
        raise ViewerExportError('Source and output cannot use the same database or SQLite companion paths')


def _check_viewer_integrity(conn):
    from db.connection import load_sqlite_vec
    load_sqlite_vec(conn)
    result = conn.execute('PRAGMA main.quick_check').fetchall()
    if result != [('ok',)]:
        raise ViewerExportDamagedError(f'Viewer export validation failed: {result[:3]}')


def _foreign_key_tables(conn, schema):
    return {row[0] for row in conn.execute(f'PRAGMA {schema}.foreign_key_check')}


def _foreign_key_error(tables, databases):
    """The refusal for rows whose parent is missing.

    ``databases`` are the files the rows can have come from, named in the error
    so the user knows what to inspect: the source for a full export, and also
    the viewer database itself for an incremental one, which keeps viewer-owned
    rows the source never had.
    """
    listing = ' '.join(
        f'`python validate_db.py --report-only --db {shlex.quote(os.path.abspath(path))}`' for path in databases
    )
    return ViewerExportIntegrityError(
        f'Viewer export foreign key validation failed: rows in {", ".join(sorted(tables))} '
        f'reference a missing parent row. Find them with {listing}, '
        'then repair or delete them and export again.'
    )


def _check_viewer_foreign_keys(conn, databases):
    """Refuse an export holding rows whose parent is missing."""
    tables = _foreign_key_tables(conn, 'main')
    if tables:
        raise _foreign_key_error(tables, databases)


def _validate_viewer_copy(conn, source_db):
    _check_viewer_integrity(conn)
    _check_viewer_foreign_keys(conn, (source_db,))


def _backup_snapshots(db_path, base_dir):
    """List existing backup snapshots from oldest to newest.

    Covers both the current `.backup-<ts>` (dash) and legacy `.backup.<ts>`
    (dot) naming, sorted by mtime so the two timestamp schemes still prune by
    age rather than by lexical order of their differing separators. The files SQLite
    leaves beside a snapshot that was opened are not snapshots.
    """
    prefix = glob.escape(os.path.join(base_dir, os.path.basename(db_path)))
    patterns = (f"{prefix}.backup-*", f"{prefix}.backup.*")
    snapshots = []
    for pat in patterns:
        for path in glob.glob(pat):
            if path.endswith(_SQLITE_COMPANION_SUFFIXES):
                continue
            try:
                snapshots.append((os.path.getmtime(path), path))
            except FileNotFoundError:
                pass  # Another completed backup may be rotating concurrently.
    return [path for _, path in sorted(snapshots)]


def _rotate_backups(previous, keep):
    """Remove the oldest entries of the list captured before publication, with their SQLite companions."""
    excess = previous[:-keep] if keep > 0 else previous
    for old in excess:
        for path in (old, *(old + suffix for suffix in _SQLITE_COMPANION_SUFFIXES)):
            try:
                os.remove(path)
            except FileNotFoundError:
                pass  # No such companion, or another completed backup already removed it.
            except OSError as ex:
                logger.warning("Could not remove old backup %s: %s", path, ex)
                break  # A snapshot that stays may need its WAL.


# What backup_database appends to the library's name. In earlier versions the random ending was not
# hexadecimal; one without a digit looks like a word somebody added, so that copy stays.
_BACKUP_STAMP = re.compile(r'\.backup(?:-[0-9]{8}-[0-9]{6}(?:-(?:[0-9a-f]{8}|(?=[a-z_]*[0-9])[0-9a-z_]{8}))?|\.[0-9]{8}_[0-9]{6})')


def _named_by_backup(path, db_path):
    """Whether ``backup_database`` gave ``path`` its name; somebody's own copy is theirs to delete."""
    # Not removeprefix: Windows also finds the files when --db spells the name in another case.
    return bool(_BACKUP_STAMP.fullmatch(os.path.basename(path)[len(os.path.basename(db_path)):]))


def _remove_companions_without_backup(db_path, base_dir):
    """Remove the SQLite companions of snapshots that are gone. The library's own never match."""
    prefix = glob.escape(os.path.join(base_dir, os.path.basename(db_path)))
    for separator in '-.':
        for suffix in _SQLITE_COMPANION_SUFFIXES:
            for path in glob.glob(f'{prefix}.backup{separator}*{suffix}'):
                snapshot = path.removesuffix(suffix)
                if not _named_by_backup(snapshot, db_path) or os.path.lexists(snapshot):
                    continue
                try:
                    os.remove(path)
                except FileNotFoundError:
                    pass  # Another completed backup already removed it.
                except OSError as ex:
                    logger.warning("Could not remove %s, left by a backup that is gone: %s", path, ex)


BACKUPS_TO_KEEP = 3

# A running backup holds an exclusive SQLite lock on this file in its private folder. The system drops
# the lock when the process ends, however it ends, and another container on the same volume sees it too.
_BACKUP_LOCK_NAME = 'running.lock'
_PENDING_STAMP = re.compile(r'\.backup-[0-9]{8}-[0-9]{6}\.pending-[0-9a-z_]{8}')


@contextmanager
def _marked_as_running(directory):
    """Hold the lock that keeps another backup from removing this folder."""
    with closing(sqlite3.connect(os.path.join(directory, _BACKUP_LOCK_NAME), isolation_level=None)) as lock:
        lock.execute('PRAGMA journal_mode = MEMORY')
        lock.execute('PRAGMA locking_mode = EXCLUSIVE')  # kept after the commit, until closed
        lock.execute('BEGIN EXCLUSIVE')
        lock.execute('CREATE TABLE backup_running (x)')
        lock.execute('COMMIT')
        yield


def _backup_has_stopped(lock_path):
    """Whether the backup that marked this lock file no longer runs; False when that cannot be told."""
    try:
        with closing(sqlite3.connect(read_write_uri(lock_path), uri=True, timeout=0)) as lock:
            return lock.execute("SELECT 1 FROM sqlite_master WHERE name = 'backup_running'").fetchone() is not None
    except sqlite3.Error:  # locked by its running backup, or not a file of ours
        return False


def _remove_stopped_backup_folders(db_path, base_dir):
    """Remove the private folders of backups that were killed; each can hold a copy of the whole library."""
    db_name = os.path.basename(db_path)
    pattern = os.path.join(glob.escape(base_dir), f'.{glob.escape(db_name)}.backup-*.pending-*')
    for folder in glob.glob(pattern):
        name = os.path.basename(folder)
        if not _PENDING_STAMP.fullmatch(name[len(db_name) + 1:]) or os.path.islink(folder):
            continue
        lock_path = os.path.join(folder, _BACKUP_LOCK_NAME)
        if not os.path.exists(lock_path):
            if os.path.lexists(folder):  # else its backup has just ended
                logger.warning("Kept %s: it cannot be told whether its backup still runs. Delete it when "
                               "no backup is running.", folder)
            continue
        if not _backup_has_stopped(lock_path):
            continue
        copy = os.path.join(folder, name[1:].rsplit('.pending-', 1)[0])
        try:
            # Only the files a backup writes, the lock last: anything else keeps the folder.
            for path in (*(copy + suffix for suffix in ('', *_SQLITE_COMPANION_SUFFIXES)), lock_path):
                with suppress(FileNotFoundError):
                    os.remove(path)
            os.rmdir(folder)
        except OSError as ex:
            if os.path.lexists(folder):  # else its backup has just ended and removed it
                logger.warning("Could not remove %s, left by a backup that was stopped: %s", folder, ex)
        else:
            logger.info("Removed %s, left by a backup that was stopped.", folder)


def log_backup_state(db_path):
    """Say in one line, before a job rewrites the library, which backup lies beside it and how to make one."""
    snapshots = _backup_snapshots(db_path, os.path.dirname(os.path.abspath(db_path)))
    state = f"Newest backup: {snapshots[-1]}." if snapshots else f"There is no backup beside {db_path}."
    logger.info('%s To make a backup first, stop now and run: python database.py --db "%s" --backup', state, db_path)


def backup_database(db_path='photo_scores_pro.db', keep=BACKUPS_TO_KEEP, dest_dir=None, verbose=True):
    """Write a timestamped, WAL-safe snapshot of the DB before a destructive op.

    Uses sqlite3's online backup API, which handles the -wal/-shm sidecars
    correctly (a naive file copy would not). The fresh snapshot takes one
    retention slot; older snapshots are rotated by modification time. Overlapping
    publications can temporarily retain extra snapshots until the next backup.
    The private folders that killed backups left behind are removed first.

    Args:
        db_path: Path to the source SQLite database.
        keep: Retention target including the snapshot just written.
        dest_dir: Directory for the backup; defaults to the DB's own directory so
            the snapshot lands on the same volume the user already sized for the DB.
        verbose: If True, log the backup path and size, and what all backups take.

    Returns:
        The path of the backup file written.

    Raises:
        RuntimeError: there is not enough free space, before the copy or during it.
    """
    if not os.path.exists(db_path):
        raise FileNotFoundError(f"Database not found: {db_path}")

    if keep < _MIN_BACKUPS_TO_KEEP:
        raise ValueError(
            f"keep must be at least {_MIN_BACKUPS_TO_KEEP} (got {keep}); a lower value "
            "would rotate away the snapshot this call just wrote"
        )

    source_size = _database_disk_size(db_path)
    base_dir = dest_dir or os.path.dirname(os.path.abspath(db_path))
    os.makedirs(base_dir, exist_ok=True)
    _remove_stopped_backup_folders(db_path, base_dir)  # before the space check: it frees space

    try:
        ok, free, required = check_disk_space(base_dir, source_size)
    except OSError as ex:
        logger.warning("Cannot read the free space on %s (%s); the backup needs %.1f GB there",
                       base_dir, ex, source_size / 1e9)
    else:
        if not ok:
            raise RuntimeError(
                f"Not enough free space to back up the database: need ~{required / 1e9:.1f} GB "
                f"(DB is {source_size / 1e9:.1f} GB), only {free / 1e9:.1f} GB free on {base_dir}"
            )

    db_name = os.path.basename(db_path)
    timestamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    backup_base = os.path.join(base_dir, f"{db_name}.backup-{timestamp}")

    src = sqlite3.connect(read_only_uri(db_path), uri=True)
    try:
        with _private_database_path(backup_base, 'pending') as staging_path, \
                _marked_as_running(os.path.dirname(staging_path)):
            with closing(sqlite3.connect(staging_path)) as dst:
                _sqlite_backup(src, dst, pages=-1)
            # The reserved random suffix prevents same-second collisions; link
            # publishes without ever overwriting an existing completed backup.
            backup_path = backup_base + '-' + Path(staging_path).parent.name.rsplit('-', 1)[-1]
            # Capture candidates before publishing so this snapshot and
            # any backups not yet published stay out of this rotation.
            previous = [path for path in _backup_snapshots(db_path, base_dir) if _named_by_backup(path, db_path)]
            backup_size = os.path.getsize(staging_path) if verbose else 0
            _publish_new_database(staging_path, backup_path)
    except sqlite3.OperationalError as ex:
        if not is_disk_full(ex):
            raise
        raise RuntimeError(
            f"Not enough free space to back up the database: the disk of {base_dir} filled up during the "
            f"copy of {source_size / 1e9:.1f} GB. No backup was made; free some space and run the command again."
        ) from ex
    finally:
        src.close()

    _rotate_backups(previous, keep - 1)
    _remove_companions_without_backup(db_path, base_dir)

    if verbose:
        logger.info("Backed up DB to %s (%.1f GB)", backup_path, backup_size / 1e9)
        _log_backup_total(db_path, base_dir)
    return backup_path


def _log_backup_total(db_path, base_dir):
    sizes = []
    for path in _backup_snapshots(db_path, base_dir):
        if _named_by_backup(path, db_path):
            with suppress(FileNotFoundError):  # another backup may be rotating it away
                sizes.append(os.path.getsize(path))
    logger.info("%d backup%s %.1f GB. To keep another number, add --keep N (default %d).",
                len(sizes), ' takes' if len(sizes) == 1 else 's take', sum(sizes) / 1e9, BACKUPS_TO_KEEP)


def _prune_immich_synced_paths(cursor, paths):
    """Drop deleted paths from every ``immich_synced_paths:*`` blob.

    The blob is ``{path: {"rating": bool, "favorite": bool}}`` (sync.immich);
    the push only revisits paths still in ``photos``, so an entry for a deleted
    photo would otherwise stay forever. The writer sits above db in the import
    graph, so the format is handled minimally here.
    """
    try:
        rows = cursor.execute(
            "SELECT key, value FROM stats_cache WHERE key GLOB 'immich_synced_paths:*'"
        ).fetchall()
    except sqlite3.OperationalError:
        return
    gone = set(paths)
    for key, value in rows:
        try:
            state = json.loads(value) if value else None
        except (TypeError, ValueError):
            continue
        if not isinstance(state, dict) or gone.isdisjoint(state):
            continue
        cursor.execute("UPDATE stats_cache SET value = ? WHERE key = ?",
                       (json.dumps({k: v for k, v in state.items() if k not in gone}), key))


def delete_photo_rows(conn, paths: list[str], *, preserve_auto_retrain_counters: bool = False) -> dict:
    """Delete photo rows and their cascade-adjacent side effects.

    The row + cascade portion of :func:`cleanup_missing_photos`, extracted so
    ``POST /api/photo/delete`` (``api/routers/export.py``) can run the SAME
    delete on a connection the REQUEST already opened, in the SAME
    transaction as its own sequence-lead re-pick, rather than duplicating the
    cascade list on a second, private connection the way this module's own
    CLI caller does.

    Deletes each path from ``photos`` (the FK cascade cleans up faces, tags,
    comparisons, learned scores and per-user preferences), then cleans the
    stores that have no cascade of their own: ``album_photos`` membership,
    ``album_client_picks``, ``rating_provenance``, and the ``albums.cover_photo_path``
    back-reference. Refreshes ``persons.face_count`` afterward so the viewer
    stays accurate, and invalidates ``stats_cache`` -- every row except the
    library state in ``DURABLE_STATS_CACHE_KEY_GLOBS`` (the percentile snapshot
    the last recompute normalized every stored aggregate with, the Immich push
    state, trained keeper heads, ranker metrics, the thumbnail-refresh
    watermark, the dimension-repair marker and the record of the last face
    clustering). Those survive the delete; only
    the Immich push state is edited, to drop the deleted paths from it.

    ``preserve_auto_retrain_counters`` (default off, ``cleanup_missing_photos``'s
    behaviour unchanged) scopes that invalidation to spare
    ``optimization.auto_retrain``'s per-scope ``auto_retrain_pending:<scope>``
    counters: an unqualified wholesale wipe (the CLI path's own, offline,
    batch-oriented behaviour) resets every user's "new comparisons since last
    train" progress to zero on every single-photo delete reachable from
    ``POST /api/photo/delete``, so a user who rates and prunes in the same
    session never crosses ``auto_retrain.threshold``. ``POST /api/photo/delete``
    passes ``True``; ``cleanup_missing_photos`` leaves the default, unscoped
    wipe in place -- it is an intentional offline maintenance pass, not a
    per-click UI action, so resetting the counter alongside every other
    aggregate is acceptable there.

    Deliberately does NOT ``conn.commit()`` and does NOT touch ``photos_vec``:
    both are call-site-specific. ``cleanup_missing_photos`` commits
    immediately after this returns and cleans ``photos_vec`` best-effort right
    after that, on its own private connection it opened and will close. The
    delete endpoint instead commits this together with its lead re-pick as ONE
    transaction on the request's own connection, and cleans ``photos_vec``
    outside that transaction, afterward.

    Returns ``{"deleted": n, "emptied_persons": n}`` where ``deleted`` is
    ``len(paths)`` -- every named path is deleted unconditionally; bounding
    ``paths`` to what should actually be removed is the caller's job -- and
    ``emptied_persons`` is the count of persons left with zero faces after
    the cascade.
    """
    if not paths:
        return {"deleted": 0, "emptied_persons": 0}
    cursor = conn.cursor()
    batch_size = 500
    for i in range(0, len(paths), batch_size):
        params = [(p,) for p in paths[i:i + batch_size]]
        cursor.executemany("DELETE FROM photos WHERE path = ?", params)
        # album_photos.photo_path has no ON DELETE CASCADE — drop memberships explicitly.
        cursor.executemany("DELETE FROM album_photos WHERE photo_path = ?", params)
        # album_client_picks cascades on album_id only, not photo_path — drop picks explicitly.
        cursor.executemany("DELETE FROM album_client_picks WHERE photo_path = ?", params)
        # rating_provenance has no foreign key: a stale mark would hide a later re-import's label from the taste model.
        cursor.executemany("DELETE FROM rating_provenance WHERE photo_path = ?", params)
        # An album cover may point at a now-deleted photo.
        cursor.executemany("UPDATE albums SET cover_photo_path = NULL WHERE cover_photo_path = ?", params)

    # Faces were cascade-deleted; refresh person face counts so the viewer stays accurate.
    cursor.execute(
        "UPDATE persons SET face_count = "
        "(SELECT COUNT(*) FROM faces WHERE faces.person_id = persons.id)"
    )
    emptied_persons = cursor.execute(
        "SELECT COUNT(*) FROM persons WHERE face_count = 0"
    ).fetchone()[0]

    _prune_immich_synced_paths(cursor, paths)

    # Invalidate stats cache since photo counts and details have changed.
    try:
        evict_derived_stats_cache(cursor, preserve_auto_retrain_counters)
        # Tombstone rather than absence, so a viewer computing the ranges right
        # now cannot write its pre-deletion result back (invalidate_metric_ranges).
        invalidate_metric_ranges(cursor)
    except sqlite3.OperationalError as ex:
        # Tolerated (an old schema can lack the cache tables), but never
        # silently: a swallowed failure here leaves stale counts and lets a
        # concurrent viewer write its pre-deletion result back.
        logger.warning("Stats cache invalidation after delete failed (stale "
                       "counts may remain until the next refresh): %s", ex)

    return {"deleted": len(paths), "emptied_persons": emptied_persons}


def cleanup_missing_photos(db_path='photo_scores_pro.db', dry_run=False, force=False, verbose=True, purge=False):
    """Mark photos whose file is no longer on disk as gone, or delete them with ``purge``.

    Marking records them as ``missing`` in ``photo_file_state``: the row, and the
    decisions and comparisons that train the taste model, stay, and the photo
    is hidden like a trashed one until a scan or relink finds the file again.
    A photo already recorded as trashed or moved keeps that state.

    With ``purge``, cascading foreign keys clean up faces, tags, comparisons, learned scores
    and per-user preferences. Stores without a cascade are cleaned explicitly
    so no orphans remain: album memberships (album_photos), client proofing
    picks (album_client_picks), album covers, and the sqlite-vec index
    (photos_vec).

    Args:
        db_path: Path to SQLite database
        dry_run: If True, only preview what would be marked or deleted
        force: If True, proceed even when every photo appears missing. Off by
            default so a temporarily unmounted volume (e.g. a NAS share) cannot
            hide or wipe the whole library.
        verbose: If True, print progress
        purge: If True, delete the rows instead of marking them

    Returns:
        Number of photos marked or deleted (or that would be, in dry-run)
    """
    if not os.path.exists(db_path):
        raise FileNotFoundError(f"Database not found: {db_path}")

    if verbose:
        logger.info("Checking for missing photos in %s...", db_path)

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    cursor = conn.cursor()

    cursor.execute("SELECT path FROM photos")
    all_paths = [row[0] for row in cursor.fetchall()]

    if verbose:
        logger.info("Found %d photos in the database. Checking filesystem...", len(all_paths))

    deleted_paths = []
    inaccessible_paths = []
    for path in all_paths:
        status = _classify_missing_path(path)
        if status == _PATH_DELETED:
            deleted_paths.append(path)
        elif status == _PATH_INACCESSIBLE:
            inaccessible_paths.append(path)

    if inaccessible_paths and verbose:
        if force:
            logger.warning(
                "%d photo(s) are on an unreadable or unmounted path — removing them "
                "anyway (--force):", len(inaccessible_paths))
        else:
            logger.warning(
                "%d photo(s) are on an unreadable or unmounted path — preserving them "
                "(re-run with --force to remove anyway):", len(inaccessible_paths))
        for p in inaccessible_paths[:10]:
            logger.warning("    %s", p)
        if len(inaccessible_paths) > 10:
            logger.warning("    ... and %d more.", len(inaccessible_paths) - 10)

    targets = deleted_paths + inaccessible_paths if force else deleted_paths
    # Judged before already-gone photos drop out, or one trashed photo would disarm it.
    everything_missing = len(targets) == len(all_paths)
    if not purge:
        if table_exists(conn, 'photo_file_state'):
            already_gone = {row[0] for row in cursor.execute("SELECT photo_path FROM photo_file_state")}
            targets = [p for p in targets if p not in already_gone]
        elif not dry_run:
            conn.close()
            raise RuntimeError("This database predates photo_file_state. Run 'python database.py' "
                               "to upgrade it first.")

    if not targets:
        if verbose:
            if inaccessible_paths:
                logger.info("No deletable missing files — only inaccessible paths, which were preserved.")
            else:
                logger.info("No missing files found. The database is up to date.")
        conn.close()
        return 0

    if verbose:
        logger.info("Found %d photos in the database that are missing on disk.", len(targets))

    if dry_run:
        if verbose:
            logger.info("DRY RUN: The following files would be %s:", "removed" if purge else "marked as gone")
            for p in targets[:10]:
                logger.info("  - %s", p)
            if len(targets) > 10:
                logger.info("  ... and %d more.", len(targets) - 10)
        conn.close()
        return len(targets)

    if everything_missing and not force:
        conn.close()
        raise RuntimeError(
            f"All {len(all_paths)} photos appear missing on disk — refusing to "
            f"{'wipe the database' if purge else 'hide the whole library'}. Check that the "
            "photo volume is mounted, preview with --dry-run, then re-run with --force if "
            "this is intended."
        )

    if not purge:
        with closing(conn), conn:
            conn.execute('BEGIN IMMEDIATE')
            eligible = set(conn.execute(
                'SELECT path FROM photos WHERE path NOT IN (SELECT photo_path FROM photo_file_state)'
            ))
            targets = [path for path in targets if (path,) in eligible]
            mark_gone(conn, [(p, FileState.MISSING, None) for p in targets])
        if verbose:
            logger.info("Marked %d missing files as gone. Their rows and decisions are kept; "
                        "--purge deletes them instead.", len(targets))
        return len(targets)

    if verbose:
        logger.info("Removing missing files from the database (cascading deletes will clean up faces, tags, etc.)...")

    result = delete_photo_rows(conn, targets)
    emptied_persons = result["emptied_persons"]

    conn.commit()

    # photos_vec (sqlite-vec) has no FK or trigger. Clean it best-effort after the
    # main delete commits — the vector index is derived and rebuildable.
    from db.connection import HAS_SQLITE_VEC, load_sqlite_vec
    from db.vec import _vec_table_exists, delete_vec_rows
    load_sqlite_vec(conn)
    if HAS_SQLITE_VEC and _vec_table_exists(conn):
        try:
            delete_vec_rows(conn, targets)
            conn.commit()
        except sqlite3.Error as ex:
            logger.warning("Could not clean photos_vec entries (rebuild with --populate-vec): %s", ex)

    if verbose:
        logger.info("Successfully removed %d missing files from the database.", len(targets))
        if emptied_persons:
            logger.info(
                "%d person(s) now have no faces — run --cleanup-orphaned-persons to remove them.",
                emptied_persons,
            )

    conn.close()
    return len(targets)

def cleanup_orphaned_persons(db_path='photo_scores_pro.db', verbose=True):
    """Delete persons with no assigned faces.

    Args:
        db_path: Path to SQLite database
        verbose: If True, print progress

    Returns:
        Number of persons deleted
    """
    if verbose:
        logger.info("Cleaning up orphaned persons in %s...", db_path)

    conn = sqlite3.connect(db_path)
    # foreign_keys=ON so deleting a person cascades to rejected_merge_suggestions
    # (its person_a_id/person_b_id FKs are ON DELETE CASCADE); without it those
    # dismissed-merge rows would be left orphaned. busy_timeout comes along too.
    apply_pragmas(conn)
    cursor = conn.cursor()

    # Count orphaned persons before deletion
    cursor.execute("""
        SELECT COUNT(*) FROM persons
        WHERE id NOT IN (SELECT DISTINCT person_id FROM faces WHERE person_id IS NOT NULL)
    """)
    count = cursor.fetchone()[0]

    if count > 0:
        cursor.execute("""
            DELETE FROM persons
            WHERE id NOT IN (SELECT DISTINCT person_id FROM faces WHERE person_id IS NOT NULL)
        """)
        conn.commit()

    conn.close()

    if verbose:
        if count > 0:
            logger.info("  Deleted %d orphaned person(s)", count)
        else:
            logger.info("  No orphaned persons found")

    return count


def _reinsert_faces(dest_conn, face_insert_cols, face_resync_paths, batch_size):
    face_select_exprs = ', '.join(
        'zeroblob(0)' if c == 'embedding'
        else 'NULL' if c == 'landmark_2d_106'
        else '(SELECT dest_id FROM source_person_map WHERE source_id=sf.person_id)' if c == 'person_id'
        else f'sf.{c}'
        for c in face_insert_cols
    )
    face_col_list = ', '.join(face_insert_cols)
    source_cols = {r[1] for r in dest_conn.execute('PRAGMA src.table_info(faces)')}
    source_auto = 'sf.is_manual=0 AND ' if 'is_manual' in source_cols else ''

    for i in range(0, len(face_resync_paths), batch_size):
        batch = face_resync_paths[i:i + batch_size]
        placeholders = ','.join('?' * len(batch))
        dest_conn.execute(
            f"DELETE FROM main.faces WHERE is_manual=0 AND photo_path IN ({placeholders})", batch
        )
        dest_conn.execute(
            f"INSERT OR IGNORE INTO main.faces ({face_col_list}) "
            f"SELECT {face_select_exprs} FROM src.faces sf WHERE {source_auto}sf.photo_path IN ({placeholders})",
            batch
        )


def downsized_jpeg(jpeg, thumbnail_size):
    """``jpeg`` at ``thumbnail_size``, or None when it is no larger. Raises OSError or ValueError."""
    from PIL import Image

    img = Image.open(BytesIO(jpeg))
    if max(img.size) <= thumbnail_size:
        return None
    img.thumbnail((thumbnail_size, thumbnail_size), Image.Resampling.LANCZOS)
    buf = BytesIO()
    img.save(buf, format='JPEG', quality=80)
    return buf.getvalue()


def _downsized_or_error(jpeg, thumbnail_size):
    # An unreadable picture comes back as a value: pool.map stops at the first
    # exception and would lose the rest of the batch.
    try:
        return downsized_jpeg(jpeg, thumbnail_size)
    except (OSError, ValueError) as ex:
        return ex


def _downsize_batch(pool, jpegs, thumbnail_size):
    """``downsized_jpeg`` of each picture, in order; its OSError or ValueError in place of a failed one."""
    return pool.map(partial(_downsized_or_error, thumbnail_size=thumbnail_size), jpegs)


def _downsize_face_rows(dest_conn, pool, rows, thumbnail_size):
    """Shrink one batch of ``(face id, jpeg)`` rows in place; returns how many."""
    updates = []
    for (face_id, _), smaller in zip(rows, _downsize_batch(pool, [jpeg for _, jpeg in rows], thumbnail_size)):
        if isinstance(smaller, Exception):
            logger.warning('Skipping corrupt face thumbnail %s', face_id)
        elif smaller:
            updates.append((smaller, face_id))
    if updates:
        dest_conn.executemany("UPDATE main.faces SET face_thumbnail = ? WHERE id = ?", updates)
    return len(updates)


def _downsize_face_thumbnails(dest_conn, face_resync_paths, thumbnail_size, batch_size):
    face_resized = 0
    with picture_pool() as pool:
        for i in range(0, len(face_resync_paths), batch_size):
            batch = face_resync_paths[i:i + batch_size]
            placeholders = ','.join('?' * len(batch))
            rows = dest_conn.execute(
                f"SELECT id, face_thumbnail FROM main.faces "
                f"WHERE photo_path IN ({placeholders}) AND face_thumbnail IS NOT NULL",
                batch
            ).fetchall()
            face_resized += _downsize_face_rows(dest_conn, pool, rows, thumbnail_size)
    return face_resized


def _review_decision_assignments(table: str, source_kept: str, source_rejected: str,
                                 *, preserve_edits=False) -> dict[str, str]:
    """Keep/reject is one decision: a decided viewer wins, otherwise use the source."""
    decided = f"(COALESCE({table}.is_kept, 0) != 0 OR COALESCE({table}.is_rejected, 0) != 0)"
    if preserve_edits:
        from db.metadata_edits import viewer_review_preserved
        decided = viewer_review_preserved(table, 'is_kept', per_user=table.endswith('user_preferences'))
    kept = f"CASE WHEN {decided} THEN {table}.is_kept ELSE {source_kept} END"
    rejected = f"CASE WHEN {decided} THEN {table}.is_rejected ELSE {source_rejected} END"
    # Old preview builds could hold both flags. Rejection wins, like the gallery filter.
    return {
        'is_kept': f"is_kept = CASE WHEN COALESCE(({rejected}), 0) != 0 THEN 0 ELSE COALESCE(({kept}), 0) END",
        'is_rejected': f"is_rejected = COALESCE(({rejected}), 0)",
    }


def _normalize_review_decisions(conn: sqlite3.Connection) -> None:
    """Repair contradictory decisions on copied/new rows without changing ratings."""
    for table in ('photos', 'user_preferences'):
        columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        if {'is_kept', 'is_rejected'} <= columns:
            conn.execute(f"UPDATE {table} SET is_kept = 0 WHERE is_kept != 0 AND is_rejected != 0")


def _incremental_update_viewer_db(source_db, output_path, thumbnail_size, verbose, path_mapping):
    """Sync one source snapshot in one destination transaction.

    The canonical schema upgrade commits first and is safe to retry. All later
    data changes, including viewer edit receipts, either commit together or roll
    back. The existing inode stays in place for live SQLite/WAL connections.
    """
    from db.connection import load_sqlite_vec
    from db.schema import init_database

    _check_export_paths(source_db, output_path)
    source_size = os.path.getsize(source_db)
    if verbose:
        logger.info("  Output exists — running incremental update...")
        logger.info("  Source: %.1f MB", source_size / 1024 / 1024)
    # A running viewer of an older release would lose its thumbnails under it.
    require_moved(source_db)
    require_moved(output_path)

    # Schema migrations have their own transactions. If data sync fails, leave
    # the upgraded schema in place and retry the same incremental export.
    init_database(output_path, build_photo_indexes=False)
    with closing(sqlite3.connect(read_write_uri(output_path), uri=True)) as dest_conn:
        dest_conn.execute("PRAGMA foreign_keys = ON")
        load_sqlite_vec(dest_conn)
        source_uri = read_only_uri(source_db)
        dest_conn.execute("ATTACH DATABASE ? AS src", (source_uri,))
        # Viewer writes wait at most busy_timeout for the writer reserved
        # below, so the slow read-only work runs before it is taken.
        _check_viewer_integrity(dest_conn)
        new_thumbnail_bytes = _prepare_new_thumbnails(dest_conn, thumbnail_size, verbose)
        # The source is read in place. The destination journal can hold a
        # rewritten copy of the viewer pages plus the new thumbnails.
        _check_export_space(output_path, _database_disk_size(output_path) + 2 * new_thumbnail_bytes)
        try:
            # Reserve the destination writer before reading source or viewer
            # authority. The attached source is read-only and shares this
            # transaction's snapshot throughout every phase below; prepared
            # thumbnails are used only where they match that snapshot.
            dest_conn.execute("BEGIN IMMEDIATE")
            _sync_viewer_db(dest_conn, thumbnail_size, verbose, path_mapping)
            if verbose:
                logger.info("  Running ANALYZE...")
            dest_conn.execute("ANALYZE main")
            _check_viewer_foreign_keys(dest_conn, (source_db, output_path))
            dest_conn.commit()
        except sqlite3.IntegrityError as ex:
            dest_conn.rollback()
            # With foreign_keys=ON the sync's own write of an orphaned row fails
            # first, with SQLite's bare message; name the tables instead.
            if 'FOREIGN KEY constraint failed' not in str(ex):
                raise
            tables = _foreign_key_tables(dest_conn, 'src') | _foreign_key_tables(dest_conn, 'main')
            if not tables:
                raise
            raise _foreign_key_error(tables, (source_db, output_path)) from ex
        except BaseException:
            dest_conn.rollback()
            raise

    output_size = os.path.getsize(output_path)
    if verbose:
        logger.info("  Output: %s (%.1f MB)", output_path, output_size / 1024 / 1024)
    return source_size, output_size


def _thumbnail_digest(blob):
    return hashlib.blake2b(blob, digest_size=16).digest()


def _downsized_thumbnails(pool, rows, thumbnail_size):
    """The export thumbnail of each ``(path, jpeg)`` row, in order; raises on the first unreadable one."""
    thumbnails = []
    results = _downsize_batch(pool, [jpeg for _, jpeg in rows], thumbnail_size)
    for (path, jpeg), smaller in zip(rows, results):
        if isinstance(smaller, Exception):
            # Publishing a new photo with NULL here would make the next
            # incremental run skip it forever. Roll back, then retry
            # after repairing the source thumbnail instead.
            raise ViewerExportError(f'Cannot export thumbnail for {path}; repair the source and retry') from smaller
        thumbnails.append(smaller or jpeg)
    return thumbnails


def _prepare_new_thumbnails(dest_conn, thumbnail_size, verbose):
    """Downsize the new photos' thumbnails before the destination writer is taken.

    Each result lands in a connection-private TEMP table with a digest of the
    source bytes it came from, so _sync_viewer_db uses it only when its own
    snapshot still holds those bytes. TEMP lives in SQLite's temporary
    directory, so preparation stops at _PREPARED_THUMBNAIL_CAP and the rest are
    downsized under the lock as before. Returns the bytes the new thumbnails
    add: prepared sizes, plus source sizes as an upper bound beyond the cap.
    """
    dest_conn.execute(
        "CREATE TEMP TABLE viewer_export_thumbnails("
        "path TEXT PRIMARY KEY, source_digest BLOB NOT NULL, thumbnail BLOB NOT NULL)")
    new_paths = [r[0] for r in dest_conn.execute(
        "SELECT path FROM src.photos EXCEPT SELECT path FROM main.photos"
    ).fetchall()]
    if verbose and new_paths:
        logger.info("  Downsizing thumbnails for %d new photos to %dpx...", len(new_paths), thumbnail_size)
    new_bytes = 0
    with picture_pool() as pool:
        for i in range(0, len(new_paths), _EXPORT_BATCH_SIZE):
            batch = new_paths[i:i + _EXPORT_BATCH_SIZE]
            placeholders = ','.join('?' * len(batch))
            if new_bytes >= _PREPARED_THUMBNAIL_CAP:
                new_bytes += dest_conn.execute(
                    f"SELECT COALESCE(SUM(thumbnail_bytes), 0) FROM src.photos WHERE path IN ({placeholders})",
                    batch
                ).fetchone()[0]
                continue
            rows = dest_conn.execute(
                f"SELECT photo_path, thumbnail FROM src.photo_thumbnails WHERE photo_path IN ({placeholders})",
                batch
            ).fetchall()
            prepared = [(path, _thumbnail_digest(thumb), smaller) for (path, thumb), smaller
                        in zip(rows, _downsized_thumbnails(pool, rows, thumbnail_size))]
            dest_conn.executemany("INSERT INTO temp.viewer_export_thumbnails VALUES (?, ?, ?)", prepared)
            # Release the read snapshots; nothing outside TEMP has been written.
            dest_conn.commit()
            new_bytes += sum(len(thumbnail) for _, _, thumbnail in prepared)
    return new_bytes


def _sync_viewer_db(dest_conn, thumbnail_size, verbose, path_mapping):
    """Apply data changes inside the caller's transaction; never commit here."""
    from db.metadata_edits import viewer_review_preserved, viewer_review_sync

    from db.logical_asset_sync import prepare_sync as prepare_asset_sync, sync_imports as sync_asset_imports
    preserved_assets = prepare_asset_sync(dest_conn)

    from db.keyword_hierarchy_sync import prepare_hierarchy_sync
    hierarchy_sync = prepare_hierarchy_sync(dest_conn)

    from db.manual_face_export import prepare_person_sync, merge_manual_faces
    source_face_columns = prepare_person_sync(dest_conn)

    # --- Delta detection ---
    new_paths = [r[0] for r in dest_conn.execute(
        "SELECT path FROM src.photos EXCEPT SELECT path FROM main.photos"
    ).fetchall()]
    deleted_paths = [r[0] for r in dest_conn.execute(
        "SELECT path FROM main.photos EXCEPT SELECT path FROM src.photos"
    ).fetchall()]

    if verbose:
        existing_count = dest_conn.execute("SELECT COUNT(*) FROM main.photos").fetchone()[0]
        logger.info("  Photos: %d existing, %d new, %d deleted", existing_count, len(new_paths), len(deleted_paths))

    # --- Delete removed photos (faces cascade via FK ON DELETE CASCADE) ---
    if deleted_paths:
        dest_conn.executemany(
            "DELETE FROM main.photos WHERE path = ?", [(p,) for p in deleted_paths]
        )
        if verbose:
            logger.info("  Removed %d deleted photos", len(deleted_paths))

    dest_tables = {r[0] for r in dest_conn.execute(
        "SELECT name FROM main.sqlite_master WHERE type='table'"
    ).fetchall()}
    src_tables = {r[0] for r in dest_conn.execute(
        "SELECT name FROM src.sqlite_master WHERE type='table'"
    ).fetchall()}

    # --- Update metadata for existing photos ---
    # Use intersection of src/dest columns to handle any schema skew gracefully
    src_photo_cols = [r[1] for r in dest_conn.execute("PRAGMA src.table_info(photos)").fetchall()]
    dest_photo_col_set = {r[1] for r in dest_conn.execute("PRAGMA main.table_info(photos)").fetchall()}
    _STRIP_COLS = {'clip_embedding', 'raw_sharpness_variance', 'caption_embedding', 'thumbnail_bytes', 'path'}
    # On-demand caches (VLM critique, caption) may be generated on the viewer
    # deployment itself, while the source scan DB keeps them NULL. COALESCE onto
    # the current destination value so a re-export never overwrites that
    # GPU-expensive cache with a NULL from source.
    _CACHE_COLS = {'vlm_critique', 'vlm_critique_translated', 'caption', 'caption_translated'}
    _RATING_COLS = {'star_rating', 'is_favorite'}
    update_cols = [c for c in src_photo_cols if c not in _STRIP_COLS and c in dest_photo_col_set]
    photo_decisions = _review_decision_assignments(
        'main.photos',
        "(SELECT is_kept FROM src.photos WHERE src.photos.path = main.photos.path)" if 'is_kept' in src_photo_cols else '0',
        "(SELECT is_rejected FROM src.photos WHERE src.photos.path = main.photos.path)",
        preserve_edits=True,
    )

    def _photo_set_expr(col):
        """SET expression that propagates source metadata while preserving
        viewer-side edits. Cache columns keep the destination value when source
        is NULL. A rating column keeps a *set* viewer value (non-NULL and
        non-zero: star > 0 or favorite = 1), else takes the source value.
        Keep/reject instead moves together as one decision: a decided viewer
        wins, otherwise the source decision is used. Thus later viewer edits survive
        a re-export, and scan ratings still reach a never-rated photo. A rating
        cleared to 0 is preserved when a post-upgrade edit receipt exists;
        untracked legacy zeros retain the earlier source-fallback policy."""
        src_val = f"(SELECT {col} FROM src.photos WHERE src.photos.path = main.photos.path)"
        if col in ('date_taken', 'date_manually_set'):
            return (f"{col} = CASE WHEN main.photos.date_manually_set = 1 "
                    f"THEN main.photos.{col} ELSE {src_val} END")
        if col in ('gps_latitude', 'gps_longitude', 'gps_manually_set'):
            return (f"{col} = CASE WHEN main.photos.gps_manually_set = 1 "
                    f"THEN main.photos.{col} ELSE {src_val} END")
        if col in _CACHE_COLS:
            return f"{col} = COALESCE({src_val}, {col})"
        if col in photo_decisions:
            return photo_decisions[col]
        if col in _RATING_COLS:
            return (f"{col} = CASE WHEN {viewer_review_preserved('main.photos', col)} "
                    f"THEN main.photos.{col} ELSE {src_val} END")
        return f"{col} = {src_val}"

    # --- Merge photo_camera_dates (the camera time kept beside a corrected date) ---
    # The camera row follows the date merge in _photo_set_expr, so it is decided before that
    # changes date_manually_set: a viewer photo without a correction takes the source's date and
    # its camera row (a "Use file date" in the source refreshed it). A corrected one keeps its
    # own, even when the source has the same date by now: that date can have another camera time.
    merge_camera_dates = 'photo_camera_dates' in dest_tables and 'photo_camera_dates' in src_tables
    if merge_camera_dates:
        follows_source = "COALESCE(m.date_manually_set, 0) = 0" if 'date_manually_set' in dest_photo_col_set else '1'
        dest_conn.execute(
            "INSERT OR REPLACE INTO main.photo_camera_dates (photo_path, camera_date, recorded_at) "
            "SELECT s.photo_path, s.camera_date, s.recorded_at FROM src.photo_camera_dates s "
            f"JOIN main.photos m ON m.path = s.photo_path WHERE {follows_source}"
        )

    if update_cols:
        set_clause = ', '.join(_photo_set_expr(c) for c in update_cols)
        with viewer_review_sync(dest_conn, 'photos'):
            dest_conn.execute(f"UPDATE main.photos SET {set_clause}")
        if verbose:
            logger.info("  Updated metadata for existing photos")

    # --- Insert new photos with stripped BLOBs; their thumbnails follow ---
    batch_size = _EXPORT_BATCH_SIZE
    if new_paths:
        common_photo_cols = [c for c in src_photo_cols if c in dest_photo_col_set]
        _BLOB_STRIP = {'clip_embedding', 'raw_sharpness_variance', 'caption_embedding', 'thumbnail_bytes'}
        select_exprs = ', '.join(
            f"NULL AS {c}" if c in _BLOB_STRIP else c
            for c in common_photo_cols
        )
        col_list = ', '.join(common_photo_cols)

        with viewer_review_sync(dest_conn, 'photos'):
            for i in range(0, len(new_paths), batch_size):
                batch = new_paths[i:i + batch_size]
                placeholders = ','.join('?' * len(batch))
                dest_conn.execute(
                    f"INSERT OR IGNORE INTO main.photos ({col_list}) "
                    f"SELECT {select_exprs} FROM src.photos WHERE path IN ({placeholders})",
                    batch
                )
        if verbose:
            logger.info("  Inserted %d new photos", len(new_paths))

        # Thumbnails of new photos, prepared before the writer was reserved
        processed = 0
        with picture_pool() as pool:
            for i in range(0, len(new_paths), batch_size):
                batch = new_paths[i:i + batch_size]
                placeholders = ','.join('?' * len(batch))
                rows = dest_conn.execute(
                    f"SELECT s.photo_path, s.thumbnail, t.source_digest, t.thumbnail FROM src.photo_thumbnails s "
                    f"LEFT JOIN temp.viewer_export_thumbnails t ON t.path = s.photo_path "
                    f"WHERE s.photo_path IN ({placeholders})",
                    batch
                ).fetchall()
                updates, stale = {}, []
                for path, thumb_bytes, digest, prepared in rows:
                    if prepared is None or digest != _thumbnail_digest(thumb_bytes):
                        # New, or changed, since the thumbnails were prepared.
                        stale.append((path, thumb_bytes))
                    updates[path] = prepared
                for (path, _), smaller in zip(stale, _downsized_thumbnails(pool, stale, thumbnail_size)):
                    updates[path] = smaller
                processed += len(updates)
                save_thumbnails(dest_conn, updates.items())
        if verbose:
            logger.info("    Processed %d thumbnails", processed)

    # --- Sync faces ---
    if 'faces' in dest_tables and 'faces' in src_tables:
        src_face_cols = [r[1] for r in dest_conn.execute("PRAGMA src.table_info(faces)").fetchall()]
        dest_face_col_set = {r[1] for r in dest_conn.execute("PRAGMA main.table_info(faces)").fetchall()}
        # Exclude 'id' so AUTOINCREMENT generates new IDs for inserted faces
        face_insert_cols = [c for c in src_face_cols if c != 'id' and c in dest_face_col_set]

        if face_insert_cols:
            source_auto = ' AND sf.is_manual=0' if 'is_manual' in source_face_columns else ''
            face_resync_paths = [r[0] for r in dest_conn.execute(
                "SELECT p.path FROM main.photos p WHERE "
                f"(SELECT COUNT(*) FROM src.faces sf WHERE sf.photo_path = p.path{source_auto}) != "
                "(SELECT COUNT(*) FROM main.faces df WHERE df.photo_path = p.path AND df.is_manual=0)"
            ).fetchall()]

            if face_resync_paths:
                _reinsert_faces(dest_conn, face_insert_cols, face_resync_paths, batch_size)
                face_resized = _downsize_face_thumbnails(
                    dest_conn, face_resync_paths, thumbnail_size, batch_size
                )
                if verbose:
                    logger.info("  Resynced faces for %d photos, downsized %d face thumbnails",
                                len(face_resync_paths), face_resized)

        # Refresh mutable per-face signals for existing faces (re-clustering,
        # recomputed blink/smile) without a full face re-insert. eyes_open_score
        # and smile_score drive the viewer's face-signal badges, so they must
        # propagate on every incremental export, not just person_id.
        _FACE_SYNC_COLS = ['person_id', 'eyes_open_score', 'smile_score']
        face_sync_cols = [c for c in _FACE_SYNC_COLS if c in src_face_cols and c in dest_face_col_set]
        if face_sync_cols:
            face_set_clause = ', '.join(
                (f"{c} = (SELECT mp.dest_id FROM src.faces AS sf LEFT JOIN source_person_map mp ON mp.source_id=sf.person_id "
                 if c == 'person_id' else f"{c} = (SELECT sf.{c} FROM src.faces AS sf ") +
                "WHERE sf.photo_path = main.faces.photo_path "
                "AND sf.face_index = main.faces.face_index)"
                for c in face_sync_cols
            )
            dest_conn.execute(f"UPDATE main.faces SET {face_set_clause} WHERE is_manual=0")
            if verbose:
                logger.info("  Updated person assignments and face signals for existing faces")

    # Stable person identities were reconciled before face synchronization.
    merge_manual_faces(dest_conn, source_face_columns)
    from db.ignored_faces import merge_viewer_corrections
    merge_viewer_corrections(dest_conn, path_mapping)

    # --- Sync photo_tags (full replace — fast, no BLOBs) ---
    if 'photo_tags' in dest_tables and 'photo_tags' in src_tables:
        dest_conn.execute("DELETE FROM main.photo_tags")
        dest_conn.execute("INSERT INTO main.photo_tags SELECT * FROM src.photo_tags")
        if verbose:
            count = dest_conn.execute("SELECT COUNT(*) FROM main.photo_tags").fetchone()[0]
            logger.info("  Synced %d photo_tags", count)

    # --- Sync user_preferences (multi-user per-user ratings) ---
    # Mirror the photos rating-preservation logic (F30): a per-user rating set on
    # the viewer deployment survives re-export, while scan-side ratings still reach
    # (user, photo) pairs the viewer has not rated. Keep/reject stays a single
    # decision, with a decided viewer taking precedence over the source.
    # Rows for deleted photos cascade
    # out with the photos delete above (FK ON DELETE CASCADE, foreign_keys=ON).
    if 'user_preferences' in dest_tables and 'user_preferences' in src_tables:
        src_pref_cols = [r[1] for r in dest_conn.execute("PRAGMA src.table_info(user_preferences)").fetchall()]
        dest_pref_col_set = {r[1] for r in dest_conn.execute("PRAGMA main.table_info(user_preferences)").fetchall()}
        common_pref_cols = [c for c in src_pref_cols if c in dest_pref_col_set]
        pref_rating_cols = [c for c in common_pref_cols if c not in ('user_id', 'photo_path')]
        pref_match = ("sp.user_id = main.user_preferences.user_id "
                      "AND sp.photo_path = main.user_preferences.photo_path")
        pref_decisions = _review_decision_assignments(
            'main.user_preferences',
            f"(SELECT sp.is_kept FROM src.user_preferences sp WHERE {pref_match})" if 'is_kept' in src_pref_cols else '0',
            f"(SELECT sp.is_rejected FROM src.user_preferences sp WHERE {pref_match})",
            preserve_edits=True,
        )
        with viewer_review_sync(dest_conn, 'user_preferences'):
            if pref_rating_cols:
                set_clause = ', '.join(
                    pref_decisions[c] if c in pref_decisions else
                    f"{c} = CASE WHEN {viewer_review_preserved('main.user_preferences', c, per_user=True)} "
                    f"THEN main.user_preferences.{c} "
                    f"ELSE (SELECT sp.{c} FROM src.user_preferences sp WHERE {pref_match}) END"
                    for c in pref_rating_cols
                )
                dest_conn.execute(
                    f"UPDATE main.user_preferences SET {set_clause} "
                    f"WHERE EXISTS (SELECT 1 FROM src.user_preferences sp WHERE {pref_match})"
                )
            if common_pref_cols:
                col_list = ', '.join(common_pref_cols)
                dest_conn.execute(
                    f"INSERT OR IGNORE INTO main.user_preferences ({col_list}) "
                    f"SELECT {col_list} FROM src.user_preferences"
                )
        if verbose:
            count = dest_conn.execute("SELECT COUNT(*) FROM main.user_preferences").fetchone()[0]
            logger.info("  Synced user preferences (%d rows)", count)

    _normalize_review_decisions(dest_conn)

    # --- Merge photo_manual_tags (user-authored tags; additive only) ---
    # Never replaced wholesale: a tag added on the viewer deployment survives a
    # re-export, and a source tag is added when absent. The photo guard keeps an
    # orphan source row (photo absent from the destination) from tripping the FK.
    # Both sides must have the table: an older scan DB or viewer DB without it
    # must not abort the export.
    if 'photo_manual_tags' in dest_tables and 'photo_manual_tags' in src_tables:
        src_tag_cols = [r[1] for r in dest_conn.execute("PRAGMA src.table_info(photo_manual_tags)").fetchall()]
        dest_tag_col_set = {r[1] for r in dest_conn.execute("PRAGMA main.table_info(photo_manual_tags)").fetchall()}
        common_tag_cols = [c for c in src_tag_cols if c in dest_tag_col_set]
        if 'photo_path' in common_tag_cols and 'tag' in common_tag_cols:
            col_list = ', '.join(common_tag_cols)
            dest_conn.execute(
                f"INSERT OR IGNORE INTO main.photo_manual_tags ({col_list}) "
                f"SELECT {col_list} FROM src.photo_manual_tags "
                f"WHERE photo_path IN (SELECT path FROM main.photos)"
            )
            if verbose:
                count = dest_conn.execute("SELECT COUNT(*) FROM main.photo_manual_tags").fetchone()[0]
                logger.info("  Merged manual tags (%d rows)", count)

    # --- Merge album_tags (which manual tags are organisation; additive only) ---
    # Same contract: a tag marked on either side stays marked. No photo guard,
    # the registry is keyed by tag alone.
    if 'album_tags' in dest_tables and 'album_tags' in src_tables:
        dest_conn.execute(
            "INSERT OR IGNORE INTO main.album_tags (tag, created_by, created_at) "
            "SELECT tag, created_by, created_at FROM src.album_tags"
        )

    # Use the attached source snapshot for imported marks. Local viewer marks
    # win even if the source changes its status or restores the original.
    if 'photo_file_state' in dest_tables and 'photo_file_state' in src_tables:
        dest_conn.execute(
            "DELETE FROM main.photo_file_state WHERE viewer_imported = 1 "
            "AND NOT EXISTS (SELECT 1 FROM src.photo_file_state s WHERE s.photo_path = main.photo_file_state.photo_path)"
        )
        dest_conn.execute(
            "INSERT INTO main.photo_file_state (photo_path, state, changed_at, viewer_imported) "
            "SELECT photo_path, state, changed_at, 1 FROM src.photo_file_state "
            "WHERE photo_path IN (SELECT path FROM main.photos) "
            "ON CONFLICT(photo_path) DO UPDATE SET state = excluded.state, changed_at = excluded.changed_at "
            "WHERE photo_file_state.viewer_imported = 1"
        )
    if 'photo_file_state' in dest_tables:
        reassign_removed_leads(dest_conn, gone_lead_paths(dest_conn, 'main'))

    # New photos, and corrected ones without a camera row, get the source's (the rest was
    # merged before the date). The photo join keeps the FK satisfied.
    if merge_camera_dates:
        dest_conn.execute(
            "INSERT OR IGNORE INTO main.photo_camera_dates (photo_path, camera_date, recorded_at) "
            "SELECT s.photo_path, s.camera_date, s.recorded_at FROM src.photo_camera_dates s "
            "JOIN main.photos m ON m.path = s.photo_path"
        )
    # The source's present correction can be in the file too ("Write metadata to file"), and a
    # viewer that keeps its own date would not know it from the past ones alone.
    if 'photo_date_corrections' in dest_tables and 'date_manually_set' in src_photo_cols:
        dest_conn.execute(
            "INSERT OR IGNORE INTO main.photo_date_corrections (photo_path, corrected_date) "
            "SELECT s.path, s.date_taken FROM src.photos s JOIN main.photos m ON m.path = s.path "
            "WHERE s.date_manually_set = 1 AND s.date_taken IS NOT NULL"
        )
    if 'photo_date_corrections' in dest_tables and 'photo_date_corrections' in src_tables:
        dest_conn.execute(
            "INSERT OR IGNORE INTO main.photo_date_corrections (photo_path, corrected_date) "
            "SELECT s.photo_path, s.corrected_date FROM src.photo_date_corrections s "
            "JOIN main.photos m ON m.path = s.photo_path"
        )

    # Past manual locations, and the source's present one, for the same reason. NOT EXISTS because
    # a cleared location is NULL, which the primary key never finds twice.
    if 'photo_past_locations' in dest_tables:
        past_locations = []
        if 'gps_manually_set' in src_photo_cols:
            past_locations.append("SELECT path, gps_latitude AS latitude, gps_longitude AS longitude "
                                  "FROM src.photos WHERE gps_manually_set = 1")
        if 'photo_past_locations' in src_tables:
            past_locations.append("SELECT photo_path AS path, latitude, longitude FROM src.photo_past_locations")
        for held in past_locations:
            dest_conn.execute(
                "INSERT INTO main.photo_past_locations (photo_path, latitude, longitude) "
                f"SELECT s.path, s.latitude, s.longitude FROM ({held}) s JOIN main.photos m ON m.path = s.path "
                "WHERE NOT EXISTS (SELECT 1 FROM main.photo_past_locations p WHERE p.photo_path = s.path "
                "AND p.latitude IS s.latitude AND p.longitude IS s.longitude)"
            )

    # --- Merge photo_objects (user-marked labelled boxes; additive only) ---
    # Same contract as photo_manual_tags. The table has an AUTOINCREMENT id that
    # must not be copied (it would collide with the destination's own), so a row
    # is identified by (photo_path, label, box) and added only when absent. The
    # photo guard keeps an orphan source row from tripping the FK.
    if 'photo_objects' in dest_tables and 'photo_objects' in src_tables:
        src_obj_cols = [r[1] for r in dest_conn.execute("PRAGMA src.table_info(photo_objects)").fetchall()]
        dest_obj_col_set = {r[1] for r in dest_conn.execute("PRAGMA main.table_info(photo_objects)").fetchall()}
        key_cols = ['photo_path', 'label', 'x1', 'y1', 'x2', 'y2']
        common_obj_cols = [c for c in src_obj_cols if c in dest_obj_col_set and c != 'id']
        if all(c in common_obj_cols for c in key_cols):
            col_list = ', '.join(common_obj_cols)
            same = ' AND '.join(f"d.{c} = o.{c}" for c in key_cols)
            dest_conn.execute(
                f"INSERT INTO main.photo_objects ({col_list}) "
                f"SELECT {', '.join('o.' + c for c in common_obj_cols)} FROM src.photo_objects o "
                f"WHERE o.photo_path IN (SELECT path FROM main.photos) "
                f"AND NOT EXISTS (SELECT 1 FROM main.photo_objects d WHERE {same})"
            )
            if verbose:
                count = dest_conn.execute("SELECT COUNT(*) FROM main.photo_objects").fetchone()[0]
                logger.info("  Merged marked objects (%d rows)", count)

    # --- Merge photo_annotations (plugin overlays; one row per photo and source) ---
    # The scan side is where plugins write, so a source row replaces the destination's
    # row of the same (photo, source) when it is at least as new (a plugin re-run lands on
    # the viewer deployment); a row that exists only on the viewer side is kept. The photo
    # guard keeps an orphan source row from tripping the FK.
    if 'photo_annotations' in dest_tables and 'photo_annotations' in src_tables:
        dest_conn.execute(
            "INSERT INTO main.photo_annotations (photo_path, source, payload, created_at) "
            "SELECT photo_path, source, payload, created_at FROM src.photo_annotations "
            "WHERE photo_path IN (SELECT path FROM main.photos) "
            "ON CONFLICT(photo_path, source) DO UPDATE SET "
            "payload = excluded.payload, created_at = excluded.created_at "
            "WHERE COALESCE(excluded.created_at, '') >= COALESCE(photo_annotations.created_at, '')"
        )
        if verbose:
            count = dest_conn.execute("SELECT COUNT(*) FROM main.photo_annotations").fetchone()[0]
            logger.info("  Merged photo annotations (%d rows)", count)

    if hierarchy_sync is not None:
        try:
            hierarchy_sync.apply(dest_conn)
            hierarchy_sync.close(dest_conn)
        except BaseException:
            try:
                hierarchy_sync.close(dest_conn)
            except Exception:
                logger.warning('Could not clean hierarchy export snapshot', exc_info=True)
            raise

    # --- Merge photo_ai_edits (AI edit -> original links; additive only) ---
    # Same contract as photo_manual_tags. A row is keyed by edit_path, so an edit linked on the
    # viewer deployment survives a re-export and a source link is added when absent. The guard
    # keeps a row whose original is absent from the destination from tripping the FK.
    if 'photo_ai_edits' in dest_tables and 'photo_ai_edits' in src_tables:
        src_edit_cols = [r[1] for r in dest_conn.execute("PRAGMA src.table_info(photo_ai_edits)").fetchall()]
        dest_edit_col_set = {r[1] for r in dest_conn.execute("PRAGMA main.table_info(photo_ai_edits)").fetchall()}
        common_edit_cols = [c for c in src_edit_cols if c in dest_edit_col_set]
        if all(c in common_edit_cols for c in ('edit_path', 'source_path', 'tool', 'revision')):
            col_list = ', '.join(common_edit_cols)
            dest_conn.execute(
                f"INSERT OR IGNORE INTO main.photo_ai_edits ({col_list}) "
                f"SELECT {col_list} FROM src.photo_ai_edits "
                f"WHERE source_path IN (SELECT path FROM main.photos)"
            )
            if verbose:
                count = dest_conn.execute("SELECT COUNT(*) FROM main.photo_ai_edits").fetchone()[0]
                logger.info("  Merged AI edit links (%d rows)", count)

    # --- Merge photo_made_from (photo made from others -> its sources; additive only, as above) ---
    if 'photo_made_from' in dest_tables and 'photo_made_from' in src_tables:
        dest_conn.execute(
            "INSERT OR IGNORE INTO main.photo_made_from (photo_path, source_path, created_by, created_at) "
            "SELECT photo_path, source_path, created_by, created_at FROM src.photo_made_from "
            "WHERE source_path IN (SELECT path FROM main.photos)"
        )
        # The groups came from the source, where a photo linked on the viewer is still in those of its sources.
        for (made,) in dest_conn.execute(
                "SELECT DISTINCT photo_path FROM main.photo_made_from "
                "WHERE photo_path NOT IN (SELECT photo_path FROM src.photo_made_from)").fetchall():
            leave_groups(dest_conn, made)
        if verbose:
            count = dest_conn.execute("SELECT COUNT(*) FROM main.photo_made_from").fetchone()[0]
            logger.info("  Merged made-from links (%d rows)", count)

    # --- Sync photos_vec (sqlite-vec KNN index; no FK/trigger, hand-synced) ---
    # The viewer DB nulls out photos.clip_embedding, so photos_vec is the ONLY
    # place embeddings survive on the deployment — the NumPy search fallback has
    # no data there. An incremental export that added new photos but left the
    # vec index untouched made those photos invisible to semantic search while
    # the index still looked healthy. Mirror the photos delta into it: drop the
    # deleted paths, add the new ones from src (which keeps clip_embedding).
    from db.connection import HAS_SQLITE_VEC, load_sqlite_vec
    from db.vec import delete_vec_rows
    if HAS_SQLITE_VEC and 'photos_vec' in dest_tables:
        load_sqlite_vec(dest_conn)
        try:
            delete_vec_rows(dest_conn, deleted_paths)
            for i in range(0, len(new_paths), batch_size):
                chunk = new_paths[i:i + batch_size]
                placeholders = ','.join('?' * len(chunk))
                records = dest_conn.execute(
                    f"SELECT path, clip_embedding FROM src.photos "
                    f"WHERE path IN ({placeholders}) AND clip_embedding IS NOT NULL",
                    chunk,
                ).fetchall()
                if records:
                    # DELETE-then-INSERT (vec0 has no OR REPLACE/IGNORE); new
                    # paths are not yet in the index, so this is just an insert.
                    delete_vec_rows(dest_conn, chunk)
                    dest_conn.executemany(
                        "INSERT INTO main.photos_vec (path, embedding) VALUES (?, ?)",
                        records)
            if verbose and (new_paths or deleted_paths):
                logger.info("  Synced photos_vec (+%d, -%d)", len(new_paths), len(deleted_paths))
        except sqlite3.Error as ex:
            raise sqlite3.DatabaseError('Could not sync photos_vec; viewer export rolled back') from ex

    # Catalog logical groups ship, unlike owner-private manual stacks. Capture
    # viewer intent before photo cleanup and retain it through every re-export.
    imported_assets = sync_asset_imports(dest_conn, preserved_assets)
    from db.logical_review_sync import sync_imports as sync_logical_review_imports
    sync_logical_review_imports(dest_conn, imported_assets, preserved_assets)

    # --- Clear stats_cache (viewer regenerates on demand) ---
    if 'stats_cache' in dest_tables:
        dest_conn.execute("DELETE FROM main.stats_cache")
        invalidate_metric_ranges(dest_conn)



# Tables a viewer database export must not carry (the DROP list of the full export).
VIEWER_EXPORT_EXCLUDED_TABLES = ('logical_review_imports', 'logical_asset_imports', 'mcp_tokens', 'mcp_access', 'rating_provenance', 'organization_history',
                                 'face_review_feedback',
                                 'face_update_items', 'face_update_jobs',
                                 'person_centroid_dirty',
                                 'scan_failures', 'scan_runs', 'scan_retry_receipts',
                                 'photo_stack_members', 'photo_stacks', 'stack_suggestion_dismissals',
                                 'immich_stack_links', 'immich_stack_receipts', 'immich_stack_send_claims')


# Private state whose schema remains usable immediately on the destination.
VIEWER_EXPORT_CLEARED_TABLES = ('photo_metadata_edits', 'saved_places', 'recent_places')


def _omit_private_stack_albums(conn) -> int:
    """A full source snapshot must not publish filters naming excluded stacks.

    Incremental exports do not copy albums at all; destination-owned albums and
    private stacks therefore remain untouched on that path. Unreadable filter
    documents are omitted conservatively because their private scope is unknown.
    """
    from db.schema import table_exists
    if not table_exists(conn, 'albums'):
        return 0
    columns = {row[1] for row in conn.execute('PRAGMA table_info(albums)')}
    if not {'id', 'is_smart', 'smart_filter_json'} <= columns:
        return 0
    # Query objects are normally a few KiB. Bound the text handed to the JSON
    # decoder rather than materializing an arbitrary database BLOB in Python.
    max_filter_bytes = 1024 * 1024
    rows = conn.execute("""SELECT id, CASE
        WHEN typeof(smart_filter_json)='text' AND length(CAST(smart_filter_json AS BLOB))<=?
        THEN smart_filter_json ELSE NULL END
        FROM albums WHERE is_smart!=0 AND smart_filter_json IS NOT NULL""", (max_filter_bytes,))
    excluded = []
    for album_id, raw in rows:
        if raw == '':
            continue
        try:
            filters = json.loads(raw) if raw is not None else None
        except (ValueError, TypeError, RecursionError):
            filters = None
        if not isinstance(filters, dict) or filters.get('stack_id'):
            excluded.append(album_id)
    for start in range(0, len(excluded), 300):
        batch = excluded[start:start + 300]
        placeholders = ','.join('?' for _ in batch)
        for table in ('album_photos', 'album_client_picks'):
            if table_exists(conn, table):
                conn.execute(f'DELETE FROM {table} WHERE album_id IN ({placeholders})', batch)
        conn.execute(f'DELETE FROM albums WHERE id IN ({placeholders})', batch)
    return len(excluded)


def export_viewer_db(source_db='photo_scores_pro.db', output_path=None, thumbnail_size=320, verbose=True, force=False, *, path_mapping=None):
    """Export a lightweight, validated snapshot for viewer-only deployment.

    Full exports are built privately, sanitized and compacted before publication.
    New outputs appear atomically; forced replacements use SQLite's transactional
    backup to retain the destination inode and respect its WAL/readers. Existing
    outputs otherwise receive a transactional incremental sync preserving edits.

    Returns:
        Tuple of (source_size, output_size) in bytes.
    """
    if output_path is None:
        output_path = 'photo_scores_viewer.db'
    # Some SQLite builds parse relative file: names as URIs by default. Every
    # destination open must use the same literal path as the filesystem checks.
    output_path = str(Path(output_path).absolute())
    if not os.path.exists(source_db):
        raise FileNotFoundError(f"Source database not found: {source_db}")
    _check_export_paths(source_db, output_path)
    source_size = os.path.getsize(source_db)
    if verbose:
        logger.info("Exporting viewer database from %s", source_db)
        logger.info("  Source: %.1f MB", source_size / 1024 / 1024)

    if os.path.exists(output_path) and not force:
        # viewer.path_mapping describes the viewer host's filesystem; the export
        # runs on the scoring host, where originals sit at their stored paths.
        if path_mapping is None:
            path_mapping = {}
        if not isinstance(path_mapping, dict):
            path_mapping = {}
        # Refuse before any destination writes: offline originals cannot prove
        # that a source face is still the detection this viewer ignored.
        from db.ignored_faces import preflight_viewer_corrections
        preflight_viewer_corrections(source_db, output_path, path_mapping)
        return _incremental_update_viewer_db(source_db, output_path, thumbnail_size, verbose, path_mapping)

    if not os.path.exists(output_path):
        _check_new_database_companions(output_path)

    # Budget the snapshot, VACUUM scratch space, and final destination journal.
    source_disk_size = _database_disk_size(source_db)
    output_disk_size = _database_disk_size(output_path) if os.path.exists(output_path) else 0
    _check_export_space(output_path, 3 * source_disk_size + output_disk_size)
    with _private_database_path(output_path, 'export') as staging_path:
        with closing(sqlite3.connect(read_only_uri(source_db), uri=True)) as src_conn:
            with closing(sqlite3.connect(staging_path)) as dst_conn:
                if verbose:
                    logger.info("  Copying database...")
                _sqlite_backup(src_conn, dst_conn, pages=-1)
        if upgrade_pending_at(staging_path):
            upgrade_library(staging_path, name_backup=False)
        with closing(sqlite3.connect(staging_path)) as dst_conn:
            _prepare_full_viewer_copy(dst_conn, thumbnail_size, verbose, source_db)

        # Check again before publishing: never open an alias of the source for writing.
        _check_export_paths(source_db, output_path)
        if os.path.exists(output_path):
            if not force:
                raise FileExistsError(f'Output appeared during export: {output_path}; retry to update it')
            # Replacing an open SQLite inode with rename can strand its readers
            # and leave a WAL belonging to the previous database. Backup instead
            # publishes in one SQLite transaction, rolling back on interruption.
            try:
                with closing(sqlite3.connect(staging_path)) as prepared:
                    with closing(sqlite3.connect(output_path)) as destination:
                        _sqlite_backup(prepared, destination, pages=256)
            except sqlite3.DatabaseError as ex:
                if type(ex) is not sqlite3.DatabaseError:
                    raise  # Busy, locked or misused: keep the output.
                # Not a database, or a corrupt one: nothing can be using it,
                # and SQLite cannot back up into it, so replace the file.
                _check_new_database_companions(output_path)
                os.replace(staging_path, output_path)
        else:
            # Same-volume no-overwrite publication of the completed private file.
            # A competing writer creating this path makes link fail safely.
            _publish_new_database(staging_path, output_path)

    output_size = os.path.getsize(output_path)
    if verbose:
        logger.info("  Output: %s (%.1f MB)", output_path, output_size / 1024 / 1024)
    return source_size, output_size


def _prepare_full_viewer_copy(dst_conn, thumbnail_size, verbose, source_db):
    """Sanitize only the private copy; the public destination is untouched here."""
    from db.keyword_hierarchy_sync import reset_viewer_hierarchy_authority

    reset_viewer_hierarchy_authority(dst_conn)

    _normalize_review_decisions(dst_conn)
    dst_conn.commit()

    # A copied database may contain an older active row alongside a deletion
    # learned from another deployment. UUID deletion wins in full copies too.
    from db.schema import table_exists
    if table_exists(dst_conn, 'manual_face_deletions'):
        from db.manual_faces import prune_deleted_manual_faces
        from db.person_carry_over import refresh_person_counts
        refresh_person_counts(dst_conn, prune_deleted_manual_faces(dst_conn))
        dst_conn.commit()

    # Strip unused columns from the copy
    if verbose:
        logger.info("  Stripping unused BLOB columns...")

    # photos: clip_embedding, raw_sharpness_variance, caption_embedding
    # (caption_embedding is the scan-side moment signal, ~4.6KB/captioned photo,
    # and is never read by the viewer — stripping it keeps the export lightweight).
    # histogram_data is NOT stripped: /api/photo/histogram serves it to the
    # viewer's RGB histogram widget, which falls back to sampling a subsampled
    # thumbnail when it is absent. It costs ~2KB/photo.
    dst_conn.execute("UPDATE photos SET clip_embedding = NULL, "
                     "raw_sharpness_variance = NULL, caption_embedding = NULL")
    dst_conn.commit()

    omitted_albums = _omit_private_stack_albums(dst_conn)
    if verbose and omitted_albums:
        logger.info('  Omitted %d private or unreadable smart albums', omitted_albums)

    # Owner-private stacks and their path-bearing revision scopes never ship.
    # Their photo triggers reference the excluded tables; remove them together.
    for (trigger,) in dst_conn.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND name GLOB 'organization_stack_*'").fetchall():
        dst_conn.execute('DROP TRIGGER "' + trigger.replace('"', '""') + '"')
    if table_exists(dst_conn, 'organization_revisions'):
        dst_conn.execute("DELETE FROM organization_revisions WHERE kind='stack'")
    if table_exists(dst_conn, 'photo_file_state'):
        from db.schema import PHOTO_FILE_STATE_COLUMNS, _migrate_add_missing_columns
        _migrate_add_missing_columns(dst_conn, 'photo_file_state', PHOTO_FILE_STATE_COLUMNS)
        # A full copy starts with source-owned marks and no source-local detail.
        dst_conn.execute('UPDATE photo_file_state SET moved_to = NULL, changed_by = NULL, viewer_imported = 1')

    # Drop source-private jobs, credentials, owner history, stacks and import receipts.
    # The destination builds its own import baselines below; incremental sync keeps
    # destination-owned records instead of copying these source tables. Derived
    # organization_revisions/organization_clock counters remain, with private stack
    # scopes removed above, and the destination's triggers keep advancing them.
    for table in VIEWER_EXPORT_EXCLUDED_TABLES:
        dst_conn.execute(f"DROP TABLE IF EXISTS {table}")
    dst_conn.commit()

    # Imported asset baselines belong to this viewer, never to the source DB.
    # Catalog memberships themselves are durable catalog data and remain copied.
    from db.logical_asset_sync import capture_imports as capture_asset_imports
    capture_asset_imports(dst_conn)
    from db.logical_review_sync import omit_retired as omit_retired_reviews, capture_imports as capture_review_imports
    omit_retired_reviews(dst_conn)
    capture_review_imports(dst_conn)
    dst_conn.commit()

    # Receipt authority and private source paths belong to this database only.
    # Keep its schema/triggers usable, but start a fresh viewer with no records.
    for table in VIEWER_EXPORT_CLEARED_TABLES:
        if table_exists(dst_conn, table):
            dst_conn.execute(f'DELETE FROM {table}')
    dst_conn.commit()

    # faces: embedding (NOT NULL constraint — use empty blob), landmark_2d_106
    dst_conn.execute("UPDATE faces SET embedding = zeroblob(0), landmark_2d_106 = NULL")
    # Detection corrections are durable annotations, not operational history.
    # Carry their Restore data, but strip recognition vectors just as for faces.
    if table_exists(dst_conn, 'ignored_face_detections'):
        dst_conn.execute('UPDATE ignored_face_detections SET embedding=zeroblob(0),landmark_2d_106=NULL')
    dst_conn.commit()

    # Downsize photo thumbnails
    if verbose:
        row = dst_conn.execute("SELECT COUNT(*) FROM photo_thumbnails").fetchone()
        total = row[0]
        logger.info("  Downsizing %d thumbnails to %dpx...", total, thumbnail_size)

    try:
        from tqdm import tqdm  # noqa: F401 — import is the availability probe
        use_tqdm = True
    except ImportError:
        use_tqdm = False

    # Pages follow the rowid: an OFFSET rescans, and path order reads rows at random.
    batch_size = _EXPORT_BATCH_SIZE
    last_rowid = -2 ** 63
    processed = 0
    resized = 0

    with picture_pool() as pool:
        while True:
            rows = dst_conn.execute(
                "SELECT rowid, photo_path, thumbnail FROM photo_thumbnails "
                "WHERE rowid > ? ORDER BY rowid LIMIT ?",
                (last_rowid, batch_size)
            ).fetchall()
            if not rows:
                break
            last_rowid = rows[-1][0]

            updates = []
            results = _downsize_batch(pool, [row[2] for row in rows], thumbnail_size)
            for (_, path, _), smaller in zip(rows, results):
                if isinstance(smaller, Exception):
                    logger.warning('Skipping corrupt thumbnail for %s', path)
                elif smaller:
                    updates.append((path, smaller))
                    resized += 1

            if updates:
                save_thumbnails(dst_conn, updates)
                dst_conn.commit()

            processed += len(rows)
            if verbose and not use_tqdm:
                logger.info("    Processed %d thumbnails...", processed)

    if verbose:
        logger.info("    Resized %d thumbnails", resized)

    # Downsize face thumbnails
    if verbose:
        row = dst_conn.execute("SELECT COUNT(*) FROM faces WHERE face_thumbnail IS NOT NULL").fetchone()
        face_total = row[0]
        logger.info("  Downsizing %d face thumbnails...", face_total)

    last_id = -2 ** 63
    face_resized = 0

    with picture_pool() as pool:
        while True:
            rows = dst_conn.execute(
                "SELECT id, face_thumbnail FROM faces "
                "WHERE id > ? AND face_thumbnail IS NOT NULL ORDER BY id LIMIT ?",
                (last_id, batch_size)
            ).fetchall()
            if not rows:
                break
            last_id = rows[-1][0]
            face_resized += _downsize_face_rows(dst_conn, pool, rows, thumbnail_size)
            dst_conn.commit()

    if verbose:
        logger.info("    Resized %d face thumbnails", face_resized)

    # VACUUM + ANALYZE
    if verbose:
        logger.info("  Running VACUUM...")
    # The export's space check counts VACUUM's temporary file on the output volume.
    with _temp_files_beside(dst_conn):
        dst_conn.execute("VACUUM")
    if verbose:
        logger.info("  Running ANALYZE...")
    dst_conn.execute("ANALYZE")
    dst_conn.commit()
    _validate_viewer_copy(dst_conn, source_db)


# Rows are claimed by the current blob format, not by "the column is NULL":
# a legacy 1024-byte blob has no per-channel data and must STAY NULL, and
# selecting on NULL alone would re-read every one of those rows on every run.
_CLIPPING_BACKFILL_SELECT = """
    SELECT path, histogram_data FROM photos
    WHERE channel_clip_highlight_pct IS NULL
      AND length(histogram_data) = ?
    LIMIT ?
"""


def backfill_channel_clipping(db_path='photo_scores_pro.db', batch_size=2000, verbose=True):
    """Derive the per-channel clipping columns from already-stored histograms.

    No image decode: the ratio of a bin to its channel's total survives the
    uint16 packing (all four channels share one scale factor), so the numbers
    come straight out of the BLOB. Commits per batch and re-selects only rows
    still missing the columns, so an interrupted run resumes where it stopped.

    Rows still holding a legacy luminance-only blob are never selected — they
    have no per-channel data, so their answer is unknown and stays NULL.
    """
    from db.connection import get_connection
    from utils.histogram import HISTOGRAM_BLOB_SIZE, max_clip_percents, unpack_histogram

    updated = 0
    while True:
        with get_connection(db_path) as conn:
            rows = conn.execute(
                _CLIPPING_BACKFILL_SELECT, (HISTOGRAM_BLOB_SIZE, batch_size)).fetchall()
            if not rows:
                break
            payload = []
            for row in rows:
                shadow_pct, highlight_pct = max_clip_percents(unpack_histogram(row['histogram_data']))
                if highlight_pct is None:
                    continue
                payload.append((shadow_pct, highlight_pct, row['path']))
            if not payload:
                break
            conn.executemany(
                "UPDATE photos SET channel_clip_shadow_pct = ?, channel_clip_highlight_pct = ? "
                "WHERE path = ?", payload)
            conn.commit()
            updated += len(payload)
        if verbose:
            logger.info("Derived per-channel clipping for %d photos...", updated)
    if verbose:
        with get_connection(db_path) as conn:
            legacy = conn.execute(
                "SELECT COUNT(*) FROM photos WHERE histogram_data IS NOT NULL "
                "AND length(histogram_data) != ?", (HISTOGRAM_BLOB_SIZE,)).fetchone()[0]
        logger.info("Per-channel clipping: %d photos updated.", updated)
        if legacy:
            logger.info(
                "%d photos still hold a luminance-only histogram and stay unknown — "
                "rescan them to measure the channels.", legacy)
    return updated


def repair_integer_columns(db_path='photo_scores_pro.db', verbose=True):
    """Rewrite INTEGER-affinity `photos` columns an external writer stored as REAL.

    SQLite affinity is advisory, not a constraint: a column declared INTEGER
    still accepts a fractional REAL and keeps it as one (GitHub #142's trigger
    was an Immich-sourced EXIF exposure index landing in `iso` as e.g.
    `63.4525478595867`), and the gallery response model then rejects it. The
    read path now coerces what it can and the EXIF writers now round on the
    way in; this is only the one-time repair for rows an existing library
    already holds before those fixes existed.

    The target columns are derived from `db.schema.PHOTOS_COLUMNS` by SQLite's
    own affinity rule (`'INT' in coltype.upper()`), not by an `== 'INTEGER'`
    equality — the stored type strings are decorated with defaults and CHECK
    clauses (e.g. `'INTEGER DEFAULT 0 CHECK (star_rating >= 0 ...)'`) and an
    equality match would silently select nothing.

    This does one full-table scan, then a targeted per-row UPDATE touching
    only the offending columns of that row -- never one
    ``UPDATE ... WHERE typeof(col)='real'`` per column, for three reasons:

    - `photos` stores `clip_embedding`, `caption_embedding` and `histogram_data`
      inline, so any scan of the table walks each row's BLOB overflow chain
      to reach columns declared after them (`star_rating`, `is_favorite`,
      `is_rejected`, `render_version`). Scanning per-column pays that cost
      once per column (22 times today); scanning once pays it once.
    - Several of these columns carry CHECK constraints (db/schema.py, e.g. on
      `star_rating`, `is_blink`, `face_count`) and the REPAIRED column itself
      can be one of them: the rounded value may violate that column's own
      CHECK. (SQLite skips a CHECK that references no updated column, so an
      unrelated violation does not matter -- only the repaired columns' own
      CHECKs do.) A bulk statement would abort on the first such row and
      repair nothing; a per-row UPDATE isolates the failure: it is caught as
      `sqlite3.IntegrityError`, the row's path is logged, and the rest of the
      rows are still repaired.
    - `int_affinity.storable_int` is the same function the API response
      model's coercer applies to a REAL-stored integer, so the value this
      repair writes and the value already being served can never disagree --
      SQLite's own `ROUND()` breaks a `.5` tie away from zero where Python's
      goes to even, and it would also round `1e20` to an int this process
      cannot bind.

    A REAL SQLite cannot store faithfully (`nan`, `inf`, or a magnitude beyond
    `JS_SAFE_INT`) is repaired to NULL rather than rounded: NULL is the
    column's own word for "unknown", and it is what the response model already
    serves for such a value. Rounding it instead would raise -- `OverflowError`
    for the oversized case, which is not an `IntegrityError` and so would abort
    the whole job on that row, leaving every later row unrepaired on this and
    on every subsequent run. Oversized is not hypothetical: a REAL survives an
    INTEGER column either by having a fractional part or by not fitting int64.
    TEXT-stored junk
    (e.g. an `iso` written as `'Auto'`) is deliberately left untouched: the API
    nulls what it cannot parse, and the database has no way to know what the
    original writer meant.

    Returns the total number of rows repaired.
    """
    from db.connection import get_connection
    from db.schema import PHOTOS_COLUMNS

    int_columns = [name for name, coltype in PHOTOS_COLUMNS if 'INT' in coltype.upper()]
    select_cols = ", ".join(int_columns)
    typeof_clause = " OR ".join(f"typeof({col}) = 'real'" for col in int_columns)
    select_sql = f"SELECT rowid, path, {select_cols} FROM photos WHERE {typeof_clause}"

    per_column = {col: 0 for col in int_columns}
    rows_repaired = 0
    with get_connection(db_path) as conn:
        rows = conn.execute(select_sql).fetchall()
        for row in rows:
            offending = {col: storable_int(row[col])
                         for col in int_columns if isinstance(row[col], float)}
            if not offending:
                continue
            set_clause = ", ".join(f"{col} = ?" for col in offending)
            params = list(offending.values()) + [row['rowid']]
            try:
                conn.execute(f"UPDATE photos SET {set_clause} WHERE rowid = ?", params)
                conn.commit()
            except sqlite3.IntegrityError:
                conn.rollback()
                if verbose:
                    logger.warning(
                        "Skipped %s: repaired value violates a CHECK constraint "
                        "on the row", row['path'])
                continue
            rows_repaired += 1
            for col in offending:
                per_column[col] += 1

    if verbose:
        for col, count in per_column.items():
            if count:
                logger.info("Repaired %d REAL-stored value(s) in %s", count, col)
        logger.info("Integer column repair: %d rows repaired.", rows_repaired)
    return rows_repaired


# The supplementary IQA columns that, before 1.20, stored a neutral 5.0 for a photo
# their model could not score. Deliberately NOT here: `topiq_score`, `aesthetic`,
# `aesthetic_v25` and `quality_score` -- a genuine rounded 5.00 is indistinguishable
# from the fake there, and `aesthetic` is also the CLIP-MLP column on legacy/8gb
# where 5.0 is an ordinary value.
NEUTRAL_IQA_COLUMNS = ('aesthetic_iaa', 'face_quality_iqa', 'liqe_score')


def repair_neutral_iqa(db_path='photo_scores_pro.db', verbose=True):
    """NULL the fake neutral 5.0 that pre-1.20 versions stored in the IQA columns.

    One ``UPDATE ... SET col = NULL WHERE col = 5.0`` per column of
    ``NEUTRAL_IQA_COLUMNS``, all in ONE transaction: the repair is all-or-nothing,
    and a failure on any column leaves every column as it was. Each column is
    indexed, so the statement is an index seek rather than a walk over the BLOBs
    stored inline in ``photos``.

    Exact equality is deliberate: the writers round to two decimals, so a stored
    neutral value is exactly ``5.0``. A genuine value that rounds to 5.00 is cleared
    too; ``--recompute-iqa`` refills it with the same number. A NULL metric is scored
    as a neutral 5.0 at full weight in the aggregate, so no aggregate moves.

    When anything changed, the cached gallery metric ranges are invalidated in the
    same transaction, since they are computed from these columns.

    Returns ``{column: rows cleared}``.
    """
    from db.connection import get_connection

    cleared = {}
    with get_connection(db_path) as conn:
        for col in NEUTRAL_IQA_COLUMNS:
            cleared[col] = conn.execute(
                f"UPDATE photos SET {col} = NULL WHERE {col} = 5.0").rowcount
        if sum(cleared.values()):
            invalidate_metric_ranges(conn)
        conn.commit()

    if verbose:
        for col, count in cleared.items():
            logger.info("Cleared %d neutral 5.0 value(s) in %s", count, col)
        total = sum(cleared.values())
        logger.info("Neutral IQA repair: %d value(s) cleared.", total)
        if total:
            logger.info(
                "Run --recompute-iqa to re-score these photos, then --recompute-average. "
                "(Aggregates are unchanged by the repair itself: a NULL still scores neutral.)")
    return cleared
