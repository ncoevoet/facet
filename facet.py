#!/usr/bin/env python3
"""
Facet - AI-powered photo quality assessment system.

CLI entry point. The scoring engine is in processing/scorer.py.
"""
from typing import Any
import importlib
import atexit
import ctypes
import fnmatch
import functools
import math
import os
import signal
import stat
import sys
import threading
import time

import library_telemetry  # noqa: F401,E402  (before any library that reads these variables)
# Suppress noisy third-party library output
# Hub progress bars are per-shard weight-loading bars ("Loading weights: 100%
# ... Materializing param=..."). A multi-pass scan reloads models between every
# pass, so they redraw hundreds of times over a run and bury the scan's own
# progress bar. Downloads are logged separately, so nothing is hidden.
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
# Allow unsupported PyTorch MPS operators to run on CPU.  Set this before any
# dependency has a chance to import torch.
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
from utils.device import pair_mps_watermark_ratios  # noqa: E402
pair_mps_watermark_ratios()
import warnings
warnings.filterwarnings("ignore", message=".*unauthenticated requests.*")
# scikit-image 0.26 deprecated SimilarityTransform.estimate() but InsightFace
# 0.7.3 still uses the old call site. Remove this filter once upstream ships
# a fix using SimilarityTransform.from_estimate.
warnings.filterwarnings(
    "ignore", category=FutureWarning,
    message=r".*estimate.*deprecated.*", module=r"insightface\..*",
)

import logging
logging.getLogger("transformers").setLevel(logging.ERROR)
logging.getLogger("huggingface_hub").setLevel(logging.ERROR)
# timm announces every pretrained-weight fetch; pyiqa announces every network
# it builds ("Network [CFANet] is created."). Both fire once per model per
# pass, which on a multi-pass scan is hundreds of lines saying nothing.
for _noisy in ("timm", "pyiqa", "matplotlib", "PIL", "urllib3"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

logger = logging.getLogger("facet")


class _TqdmLoggingHandler(logging.StreamHandler):
    """Emit through ``tqdm.write`` so log lines do not shred the progress bar.

    A scan prints a live tqdm bar while every pass keeps logging. Writing to
    the stream directly leaves the record interleaved *into* the bar's line,
    which is why scan logs are full of half-eaten bars with a timestamp
    embedded mid-way. ``tqdm.write`` clears the bar, writes, and redraws it.
    Falls back to the plain StreamHandler behaviour if tqdm is absent.
    """

    def emit(self, record):
        try:
            from tqdm import tqdm
        except ImportError:
            return super().emit(record)
        try:
            tqdm.write(self.format(record), file=self.stream)
            self.flush()
        except RecursionError:
            raise
        except Exception:
            self.handleError(record)

# Ensure the script's directory is in Python path for local imports
# This allows running the script from any directory
_script_dir = os.path.dirname(os.path.abspath(__file__))
if _script_dir not in sys.path:
    sys.path.insert(0, _script_dir)

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from datetime import datetime
from db import (
    DEFAULT_DB_PATH, init_database, get_connection, check_disk_space, sort_by_stored_vectors,
    write_photo_tags,
)
from db.connection import read_only_uri, select_in_chunks, use_command_config
from db.problems import database_problem, exit_on_database_problem
from db.render_version import raw_path_predicate
from db.thumbnails import (
    ThumbnailMoveError, dynamic_range_function, get_thumbnail, refill_pending, require_moved, save_thumbnails,
    thumbnail_sql, upgrade_library, upgrade_pending_at,
    upgrade_space_needed_at,
)

try:
    from tqdm import tqdm
except ImportError:
    # Fallback: simple pass-through iterator
    def tqdm(iterable, **kwargs):
        desc = kwargs.get('desc', '')
        if desc:
            logger.info("%s...", desc)
        return iterable

# Import config module (lightweight, no cv2/torch dependency)
import licensing
from config import ScoringConfig, PercentileNormalizer
from config.scoring_config import resolve_scoring_config_path
from config_resolve import has_accounts
from metric_columns import JSON_LEGACY_SCORE_COLUMNS, JSON_SCORE_COLUMNS
from utils.image_loading import (
    RAW_EXTENSIONS, HEIF_EXTENSIONS, JPEG_EXTENSIONS, SCANNABLE_IMAGE_EXTENSIONS,
)
from utils.file_types import find_raw_companions, read_listing, record_raw_companions
from utils.exit_codes import (
    SUCCESS_EXIT_CODE, ERROR_EXIT_CODE, USAGE_EXIT_CODE, COPY_KEEPERS_FAILED_EXIT_CODE,
    LIBRARY_LOCK_HELD_EXIT_CODE, SAVED_NOTHING_EXIT_CODE, SCAN_DID_NOT_RUN_EXIT_CODE,
    INTERRUPTED_EXIT_CODE,
)
from utils.keep_awake import KeepAwake
from utils.network_files import SMB_FILESYSTEMS, filesystem_type




# ============================================
# EXECUTION
# ============================================
def _autotune_superadmin_allowed(config, username):
    """Whether the operator may run --auto-tune-categories.

    Auto-tuning mutates the SHARED global scoring weights from every user's
    pooled comparisons, so in multi-user mode it requires a superadmin operator
    (identified by --user). Single-user mode is always allowed — the local
    operator is the admin.
    """
    if not has_accounts(config):
        return True
    urec = config.get('users', {}).get(username) if username else None
    return isinstance(urec, dict) and urec.get('role') == 'superadmin'


def _resolve_cli_user(config, username):
    """Resolve a --user username to its stored user_id (the username itself).

    The DB user_id columns hold the username verbatim (TEXT), so resolution is
    validation: return the username when it is a configured user, else None so
    the caller can fail with a clean error.
    """
    users = config.get('users', {})
    urec = users.get(username) if username else None
    return username if isinstance(urec, dict) else None


def _resolve_trainer_cli_context(args):
    config_path = args.config
    user_id = None
    if args.user:
        cfg = ScoringConfig(config_path, validate=False)
        user_id = _resolve_cli_user(cfg.config, args.user)
        if user_id is None:
            logger.error(
                "Unknown --user '%s': not a configured user. Add them with "
                "'python database.py --add-user %s --role user' first.",
                args.user, args.user)
            exit(ERROR_EXIT_CODE)
    return config_path, user_id


def _scan_skip_globs(scanning_settings):
    """Return the validated ``scanning.skip_directories`` globs.

    A bare string is one glob; any other non-list value is a config mistake,
    warned about and treated as no globs; non-string list items are skipped.
    """
    value = scanning_settings.get('skip_directories', [])
    if isinstance(value, str):
        return [value]
    if not isinstance(value, list):
        logger.warning("scanning.skip_directories must be a list of directory-name globs, "
                       "got %s; no directories will be skipped by name", type(value).__name__)
        return []
    return [g for g in value if isinstance(g, str)]


def _prune_scan_dirs(dirs, skip_hidden, skip_globs):
    """Return the directory names the scan walk should still descend into."""
    return [d for d in dirs
            if not (skip_hidden and d.startswith('.'))
            and not any(fnmatch.fnmatchcase(d, g) for g in skip_globs)]


def _may_lead_elsewhere(entry):
    """Whether the listing leaves a doubt that ``entry`` is where its name says.

    Needs no request of its own: Windows sends the attributes with the listing, and
    a POSIX file system that reports no entry type was already asked by ``is_dir()``.
    On Windows every reparse point counts: links and junctions, but also a cloud
    placeholder or a deduplicated file.
    """
    if sys.platform == 'win32':
        return bool(entry.stat(follow_symlinks=False).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    try:
        return entry.is_symlink()
    except OSError:
        return True


# What asking for the file sizes may cost a scan: 2 s for 20,000 files, judged after the first second.
SIZE_SECONDS_PER_FILE = 2 / 20_000
SIZE_PATIENCE_SECONDS = 1


def _listed_size(entry):
    """The size of the file ``entry`` stands for, or None when it cannot be asked.

    Windows sends it with the listing; elsewhere, and for a link, it costs one request.
    """
    try:
        return entry.stat().st_size
    except OSError:
        return None


def _with_parents(folders):
    """The keys (``os.path.normcase``) of ``folders`` and of every folder on the way to them."""
    found = set()
    for folder in map(os.path.normcase, folders):
        while folder not in found:
            found.add(folder)
            folder = os.path.dirname(folder)
    return found


def _walk_scan_folders(top, skip_hidden, skip_globs, onerror, enter=None):
    """``os.walk(top)`` with the scan's pruning, keeping what each listing says about links.

    Yields ``(folder, [(directory entry, doubtful)])``. A doubtful file is a link or lies
    below a junction, so its real path may differ from ``folder/name``. Folders and
    files come in the order of ``os.walk``, which enters a junction but no linked
    folder. ``enter``, when given, holds the keys of the only folders to descend into.
    """
    stack = [(os.fspath(top), False)]
    while stack:
        folder, below_junction = stack.pop()
        dirs, files = {}, []
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    try:
                        is_dir = entry.is_dir()
                    except OSError:
                        is_dir = False
                    doubtful = below_junction or _may_lead_elsewhere(entry)
                    if not is_dir:
                        files.append((entry, doubtful))
                    elif not entry.is_symlink():
                        dirs[entry.name] = doubtful
        except OSError as error:
            onerror(error)
            continue
        yield folder, files
        for name in reversed(_prune_scan_dirs(dirs, skip_hidden, skip_globs)):
            path = os.path.join(folder, name)
            if enter is None or os.path.normcase(path) in enter:
                stack.append((path, dirs[name]))


def _has_utf8_form(path_str):
    """False for the name of a file whose bytes are not text: SQLite cannot be asked about it."""
    try:
        path_str.encode('utf-8')
    except UnicodeEncodeError:
        return False
    return True


def _gather_scan_files(photo_paths, scanning_settings, with_sizes=False, folders=None, unread=None,
                       listings=None):
    """Collect scannable image files under ``photo_paths`` (files or directories).

    Walk roots are never pruned; only their descendant directories are, by the
    hidden-directory rule and the ``skip_directories`` name globs. ``folders``, when
    given, limits the walk to the files right inside those folders; one that is gone,
    skipped by these rules or outside the roots gives nothing. ``unread``, when given, is a
    list that gets every folder that could not be read, at any depth.

    Returns ``(files, dead_roots, doubtful, sizes)``: the second list names every root
    that is missing or unreadable -- a dead NAS mount must be distinguishable from
    a library that is genuinely empty, or cron and ``--watch`` read a scan that
    never ran as a clean "nothing new". The third is the set of path strings whose
    real path may differ (see ``_walk_scan_folders``) or that have no UTF-8 form.
    The last maps path strings to file sizes; it is empty unless ``with_sizes`` and when a
    drive answers too slowly, and a file whose size is unknown is left out.

    ``listings``, a dict of the caller's, receives the ``FolderListing`` of every folder whose files are collected.
    It also names the RAWs that ``skip_raw`` keeps out of ``files``.
    """
    valid_suffixes = SCANNABLE_IMAGE_EXTENSIONS
    if scanning_settings.get('skip_raw', False):
        valid_suffixes = valid_suffixes - RAW_EXTENSIONS
    skip_hidden = scanning_settings.get('skip_hidden_directories', True)
    skip_globs = _scan_skip_globs(scanning_settings)
    all_files = []
    dead_roots = []
    doubtful = set()
    sizes = {}
    asking, waited = with_sizes, 0.0
    wanted = None if folders is None else set(map(os.path.normcase, folders))
    enter = None if folders is None else _with_parents(folders)

    def collect(path, may_differ, entry):
        nonlocal asking, waited
        all_files.append(path)
        if asking:
            # Right after the listing: a network drive then answers from its cache.
            start = time.perf_counter()
            size = _listed_size(entry)
            waited += time.perf_counter() - start
            if size is not None:
                sizes[str(path)] = size
            if waited > max(SIZE_PATIENCE_SECONDS, len(all_files) * SIZE_SECONDS_PER_FILE):
                asking = False
                sizes.clear()  # all files or none, or the result would depend on where it stopped
                logger.warning("Edited photos were not looked for in this scan: the drive answers too slowly. "
                               "To score edited photos again, scan their folder with --force.")
        if may_differ or not _has_utf8_form(str(path)):
            doubtful.add(str(path))

    unread = [] if unread is None else unread
    for path_str in photo_paths:
        try:
            base_path = Path(path_str).resolve()
            exists = base_path.exists()
            is_file = base_path.is_file() if exists else False
        except (OSError, RuntimeError) as root_error:  # RuntimeError: a link to itself, Python < 3.13
            logger.warning("Path is unreadable: %s (%s)", path_str, root_error)
            dead_roots.append(path_str)
            continue
        if not exists:
            logger.warning("Path does not exist: %s", path_str)
            dead_roots.append(path_str)
            continue
        if is_file:
            if base_path.suffix.lower() in valid_suffixes:
                collect(base_path, False, base_path)
            else:
                logger.warning("Unsupported file type: %s", path_str)
        else:
            walk_errors = []
            root_listed = False
            for root, files in _walk_scan_folders(base_path, skip_hidden, skip_globs, walk_errors.append, enter):
                # The walk yields a directory only once it listed it, so the root
                # appearing here means the root itself is readable.
                root_listed = root_listed or Path(root) == base_path
                if wanted is not None and os.path.normcase(root) not in wanted:
                    continue
                if listings is not None:
                    listings[root] = read_listing(entry for entry, _ in files)
                for entry, may_differ in files:
                    p = Path(root) / entry.name
                    if p.suffix.lower() in valid_suffixes:
                        collect(p, may_differ, entry)
            if not root_listed:
                # A root that could not be listed is unreadable, not empty: the
                # walk swallowed that failure silently before.
                logger.warning("Path is unreadable: %s", path_str)
                dead_roots.append(path_str)
            unread.extend(str(error.filename or base_path) for error in walk_errors)
            for error in walk_errors:
                # An unreadable subfolder (a root-owned lost+found, a restricted
                # album) loses only that folder, never the whole root.
                if error.filename is None or Path(error.filename) != base_path:
                    logger.warning("Skipping unreadable folder: %s", error.filename or error)
    return all_files, dead_roots, doubtful, sizes


JPEG_LIKE_EXTENSIONS = JPEG_EXTENSIONS | HEIF_EXTENSIONS


def _pair_key(path, path_str):
    """What a RAW and the JPEG/HEIF it is skipped for share: the folder and the stem in any case."""
    return os.path.dirname(path_str), path.stem.lower()


def _raws_beside_known_jpegs(files, must_resolve, doubtful):
    """The strings of ``must_resolve`` that need no resolve() because of the JPEG/HEIF beside them.

    A RAW skipped for its JPEG never gets a row, so the library cannot vouch for it.
    The JPEG can: its stored string proves the folder they share. A RAW the listing
    has a doubt about, or one beside a JPEG that must be resolved itself, stays.
    """
    known = {_pair_key(f, str(f)) for f in files
             if f.suffix.lower() in JPEG_LIKE_EXTENSIONS and str(f) not in must_resolve}
    return {str(f) for f in files
            if f.suffix.lower() in RAW_EXTENSIONS and str(f) in must_resolve and str(f) not in doubtful
            and _pair_key(f, str(f)) in known}


def _watch_scan_args(args):
    """The scan modifier flags --watch forwards to every scan it spawns. A flag
    the user started --watch with that quietly did nothing was a promise
    silently broken. --force is not here: it re-scores the whole library, so it
    applies to the initial scan only (``initial_scan_args``). --force-since is
    safe on every scan, since rows rescanned after the date drop out of it."""
    extra = []
    if args.force_since:
        extra += ['--force-since', args.force_since]
    if args.single_pass:
        extra.append('--single-pass')
    if args.single_pass_name:
        extra += ['--pass', args.single_pass_name]
    return extra


def _viewer_spawn_env(db_path):
    """The environment for a viewer this command spawns: it must open the same
    library the command targets, not viewer.py's CWD default -- without DB_PATH,
    a multi-library user's ``--db`` silently shows another library's persons."""
    return {**os.environ, 'DB_PATH': str(Path(db_path).resolve())}


def _paths_under(paths, roots):
    """The stored ``paths`` that are one of ``roots`` or live below one of them.

    Stored paths are resolved at scan time, so the roots are resolved the same way.
    A root matches whole path components only: ``/photos/trip`` does not claim
    ``/photos/trip2``.
    """
    resolved = tuple(os.path.realpath(str(r)) for r in roots)
    return [p for p in paths
            if any(p == root or p.startswith(root.rstrip(os.sep) + os.sep) for root in resolved)]


def _maybe_detect_duplicates(scorer):
    """Run the library-wide duplicate pass at the end of a scan when ``duplicate_detection.enabled``.

    Off by default: the pass reads every pHash and embedding in the library, and
    ``hide_duplicates`` defaults to on, so enabling it silently hides photos on the
    next scan. A failure is logged and never fails the scan.
    """
    if not scorer.config.get_duplicate_detection_settings().get('enabled', False):
        return
    from utils.duplicate import detect_duplicates
    try:
        detect_duplicates(scorer.db_path, config_path=scorer.config.config_path)
    except Exception:
        logger.warning("Duplicate detection failed (non-fatal)", exc_info=True)


def _record_scan_raw_companions(all_files, resolved, args, listings):
    """Record each scanned JPEG/HEIF's same-stem RAW companion (``photos.raw_companion``).

    Taken from the listings of the walk (``_gather_scan_files``) rather than from
    ``all_files``, which lacks the RAWs under ``skip_raw``. A folder the walk did not
    list is listed now: a single-file or ``--retry-failed`` scan does not hold the
    folder's RAWs. Rows that already exist are updated now -- a RAW added or
    deleted since their scan is picked up even when nothing new is scored --
    and the values are returned for the scorer, so a new row is inserted with its
    value. ``--dry-run`` saves nothing, so it records nothing either.
    """
    if args.dry_run:
        return {}
    companions = find_raw_companions(
        (path for path in map(resolved, all_files) if _has_utf8_form(path)), listings)
    if not companions:
        return {}
    with get_connection(args.db, row_factory=False) as conn:
        changed = record_raw_companions(conn, companions)
    with_raw = sum(1 for v in companions.values() if v)
    logger.info("RAW companions: %d of %d JPEG/HEIF files have a RAW beside them (%d rows updated).",
                with_raw, len(companions), changed)
    return companions


def _photos_saved(processor):
    """How many photos the scan's processor saved (``metrics['photos_saved']``)."""
    return processor.metrics['photos_saved']


def _print_scan_summary(db_path, todo_list, raw_paired_skipped):
    """Print a table of what landed in the DB from this scan.

    Counts photos in `todo_list` paths that ended up in the DB and how many of
    them are hidden by default (blinks, non-lead bursts, non-lead duplicates).
    Chunks the IN-list to stay under SQLite's variable-binding limit.
    """
    import sqlite3
    # Not from api: that loads the web server.
    from db.file_state import hidden_bursts_sql, hidden_duplicates_sql
    from utils.path_cache import cached_resolve
    if not todo_list:
        return
    paths = [cached_resolve(f) for f in todo_list]
    scored = blinks = bursts_non_lead = duplicates_non_lead = 0
    CHUNK = 500
    try:
        with get_connection(db_path, row_factory=False) as conn:
            for i in range(0, len(paths), CHUNK):
                chunk = paths[i:i + CHUNK]
                placeholders = ",".join("?" * len(chunk))
                row = conn.execute(
                    f"""SELECT
                        COUNT(*) AS scored,
                        COALESCE(SUM(CASE WHEN is_blink = 1 THEN 1 ELSE 0 END), 0) AS blinks,
                        COALESCE(SUM(CASE WHEN {hidden_bursts_sql()} THEN 1 ELSE 0 END), 0) AS bursts_non_lead,
                        COALESCE(SUM(CASE WHEN {hidden_duplicates_sql()} THEN 1 ELSE 0 END), 0) AS duplicates_non_lead
                    FROM photos WHERE path IN ({placeholders})""",
                    chunk,
                ).fetchone()
                if row:
                    scored += row[0]
                    blinks += row[1]
                    bursts_non_lead += row[2]
                    duplicates_non_lead += row[3]
    except sqlite3.Error:
        logger.exception("Failed to compute scan summary")
        return

    logger.info("")
    logger.info("=" * 60)
    logger.info("Scan summary")
    logger.info("=" * 60)
    logger.info("%-28s %d", "Scored:", scored)
    logger.info("%-28s %d", "Bursts (non-lead, hidden):", bursts_non_lead)
    logger.info("%-28s %d", "Duplicates (non-lead, hidden):", duplicates_non_lead)
    logger.info("%-28s %d", "Blinks (hidden):", blinks)
    logger.info("%-28s %d", "RAW paired w/ JPEG (skipped):", raw_paired_skipped)
    logger.info("=" * 60)


def _get_photo_column_count(db_path: str) -> int:
    """Return the number of columns currently on the photos table (0 if absent)."""
    import sqlite3
    try:
        with get_connection(db_path, row_factory=False) as conn:
            return len(list(conn.execute("PRAGMA table_info(photos)")))
    except sqlite3.Error:
        return 0


def _log_scan_db_destination(db_path: str):
    """Log the exact SQLite file written by the scan."""
    raw_path = str(db_path)
    resolved_path = os.path.realpath(raw_path)

    try:
        with get_connection(raw_path, row_factory=False) as conn:
            photo_count = conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0]
        size_bytes = os.path.getsize(resolved_path)
        size_mb = size_bytes / (1024 * 1024)
        summary = f"{photo_count} photos, {size_mb:.1f} MiB"
    except Exception as e:
        summary = f"summary unavailable ({e})"

    if raw_path == resolved_path:
        logger.info("Scan database file: %s (%s)", resolved_path, summary)
    else:
        logger.info(
            "Scan database file: %s (resolved to %s, %s)",
            raw_path, resolved_path, summary,
        )


RECOMPUTE_COMMIT_BATCH = 500


def _commit_in_chunks(conn, sql, rows, size=RECOMPUTE_COMMIT_BATCH):
    """Run ``conn.executemany(sql, ...)`` over ``rows`` in committed batches."""
    for k in range(0, len(rows), size):
        conn.executemany(sql, rows[k:k + size])
        conn.commit()


# Photos per read and per commit of the captioning and translating commands.
TEXT_COMMIT_BATCH = 100


def _write_texts(conn, paths, columns, make_values, update_sql, desc, task):
    """Run ``update_sql`` with ``make_values(row)`` for each photo of ``paths``, a block at a time.

    ``row`` holds the path and ``columns``. A block is read in full, then the model works, then its
    texts are saved together: no read is open and no lock is held meanwhile, so the viewer can save,
    and a stopped run keeps the finished blocks. A photo that fails is logged and left for the next run.
    """
    with tqdm(total=len(paths), desc=desc) as pbar:
        for start in range(0, len(paths), TEXT_COMMIT_BATCH):
            block = paths[start:start + TEXT_COMMIT_BATCH]
            rows = {row['path']: row for row in select_in_chunks(
                conn, f"SELECT path, {columns} FROM photos WHERE path IN ({{placeholders}})", block)}
            values = []
            for path in block:
                try:
                    if path in rows:  # else deleted since the start
                        values.append(make_values(rows[path]))
                except Exception as e:
                    logger.warning("%s failed for %s: %s", task, path, e)
                pbar.update(1)
            try:
                conn.executemany(update_sql, values)
                conn.commit()
            except sqlite3.OperationalError as e:
                conn.rollback()
                logger.warning("Could not save %d photos, run the command again for them: %s", len(values), e)


# Rows per read of the stored vectors: 130,000 photos' vectors together are 0.4 to 1.2 GB.
VECTOR_READ_ROWS = 900


def _read_in_blocks(db_path, columns, paths, read_only):
    """Yield the photo rows of ``paths``, in that order, VECTOR_READ_ROWS read at a time.

    A photo deleted since ``paths`` was read is left out.
    """
    with get_connection(db_path, read_only=read_only) as conn:
        for k in range(0, len(paths), VECTOR_READ_ROWS):
            block = paths[k:k + VECTOR_READ_ROWS]
            rows = {row['path']: row for row in select_in_chunks(
                conn, f"SELECT path, {columns} FROM photos WHERE path IN ({{placeholders}})", block)}
            yield from (rows[path] for path in block if path in rows)


def _saliency_recompute_where(force: bool) -> str:
    """WHERE clause selecting the photos ``--recompute-saliency`` runs on.

    Without ``force``, a row needs a run when its saliency was never stored or
    failed (all five columns NULL, so ``subject_prominence`` is NULL). A stored
    0.0 prominence is the measured "no subject" answer and its NULL bbox is the
    final result, not missing data; selecting on ``subject_bbox IS NULL`` alone
    would re-run BiRefNet on every such photo on every upgrade for the same
    outcome. A positive prominence beside a NULL bbox marks a row scored before
    the bbox column existed, which one more run backfills. A 0.0 prominence
    beside a non-NULL ``subject_sharpness`` is the neutral 5.0 versions before
    #184 stored for a no-subject photo, which one more run rewrites to NULL.
    """
    where = "thumbnail_bytes IS NOT NULL"
    if not force:
        where += (" AND subject_bbox IS NULL"
                  " AND (subject_prominence IS NULL OR subject_prominence > 0"
                  " OR subject_sharpness IS NOT NULL)")
    return where


def _flush_saliency_batch(conn, scorer_model, batch_paths, batch_pil, batch_cv):
    """Score one batch and UPDATE its photos; returns how many rows were written.

    A photo whose saliency failed (all-None result) is not written and not counted:
    an existing value survives ``--force``, and a photo that never had saliency
    keeps ``subject_prominence IS NULL`` so the next run selects it again.
    """
    scores = scorer_model.score_batch(batch_pil, batch_cv)
    written = 0
    for path, s in zip(batch_paths, scores):
        if all(s.get(k) is None for k in (
                'subject_sharpness', 'subject_prominence', 'subject_placement', 'bg_separation')):
            logger.error("Saliency failed for %s; leaving its saliency columns unchanged", path)
            continue
        conn.execute(
            "UPDATE photos SET subject_sharpness = ?, subject_prominence = ?, "
            "subject_placement = ?, bg_separation = ?, subject_bbox = ? "
            "WHERE path = ?",
            (s['subject_sharpness'], s['subject_prominence'],
             s['subject_placement'], s['bg_separation'],
             json.dumps(s['subject_bbox']) if s.get('subject_bbox') else None,
             path),
        )
        written += 1
    return written


def _flush_topiq_batch(conn, scorer_model, batch_paths, batch_images):
    """Score one batch with TOPIQ and UPDATE its photos; returns how many rows were written.

    ``score_batch`` yields ``None`` for an image it could not score. That photo is
    not written and not counted, so its stored ``topiq_score`` (or NULL) survives.
    """
    scores = scorer_model.score_batch(batch_images)
    written = 0
    for path, score in zip(batch_paths, scores):
        if score is None:
            continue
        conn.execute(
            "UPDATE photos SET topiq_score = ? WHERE path = ?",
            (round(score, 2), path)
        )
        written += 1
    return written


def _resolve_single_pass(requested, aesthetic_model, policy_=None):
    """Whether a requested single-pass scan can run; else warn and fall back to multi-pass.

    A profile scored with TOPIQ has no CLIP+MLP aesthetic head and single-pass
    never runs TOPIQ, so it would store a neutral 5.0 for every photo. Falling
    back (rather than refusing) keeps a shared config with
    ``processing.mode: single-pass`` from bricking a scan on a 16 GB card.
    """
    if not requested:
        return False
    from processing.routing import single_pass_unsupported_reason
    reason = single_pass_unsupported_reason(aesthetic_model, policy_)
    if reason is None:
        return True
    logger.warning("Single-pass was requested but %s; running multi-pass instead.", reason)
    return False


def _scan_route(args, single_pass):
    """Which processor a scan runs, and the ``scan_runs.mode`` label it records.

    ``single_pass`` is the resolved decision (``--single-pass`` or
    ``processing.mode: single-pass``, after ``_resolve_single_pass``), not the
    flag. Returns ``(route, scan_mode)``:

    * ``'pass'``: ``--pass NAME``, one pass of the multi-pass loader;
    * ``'multi'``: ``ChunkedMultiPassProcessor`` (the default, and the fallback
      for a profile with no aesthetic head);
    * ``'single-tuned'``: ``BatchProcessor`` with auto-tuning, for the explicit
      ``--single-pass`` flag;
    * ``'single-bare'``: ``BatchProcessor`` for ``processing.mode: single-pass``
      from config alone.

    ``--dry-run`` never reaches the processors, so it is not an input here.
    """
    if args.single_pass_name:
        return 'pass', f"pass:{args.single_pass_name}"
    if not single_pass:
        return 'multi', 'multi-pass'
    return ('single-tuned' if args.single_pass else 'single-bare'), 'single-pass'


def _report_dry_run(results, sample_count):
    """Print the dry-run results table and return the process exit code.

    Returns 0 when at least one sample scored, 1 when every sample failed
    (issue #15: a dry run where all sampled photos fail must not exit 0 and
    look like success). Partial success (>=1 scored) still exits 0.
    """
    if results:
        logger.info("=" * 80)
        logger.info("%-40s %-15s %6s %6s %6s %6s", "Filename", "Category", "Aes", "Comp", "Face", "Aggr")
        logger.info("%s %s %s %s %s %s", "-" * 40, "-" * 15, "-" * 6, "-" * 6, "-" * 6, "-" * 6)
        for r in results:
            # None: this profile has no single-image aesthetic (TOPIQ runs only in a real scan)
            aes = "n/a" if r['aesthetic'] is None else f"{r['aesthetic']:.2f}"
            logger.info("%-40s %-15s %6s %6.2f %6.2f %6.2f",
                        r['filename'][:39], r['category'][:14],
                        aes, r['comp_score'],
                        r['face_quality'], r['aggregate'])
        logger.info("=" * 80)
        avg_agg = sum(r['aggregate'] for r in results) / len(results)
        aesthetics = [r['aesthetic'] for r in results if r['aesthetic'] is not None]
        avg_aes = f"{sum(aesthetics) / len(aesthetics):.2f}" if aesthetics else "n/a"
        logger.info("Summary: %d photos scored", len(results))
        logger.info("  Average aggregate: %.2f", avg_agg)
        logger.info("  Average aesthetic: %s", avg_aes)
        return SUCCESS_EXIT_CODE
    logger.error("=" * 80)
    logger.error("DRY RUN FAILED: all %d sample photos failed to score (0 succeeded).", sample_count)
    logger.error("=" * 80)
    return ERROR_EXIT_CODE


def _top2_margin(probs):
    """Top-1/top-2 gap of an L0+L1 probability vector (None when not scorable)."""
    if probs is None or len(probs) < 2:
        return None
    import numpy as np
    s = np.sort(np.asarray(probs, dtype=np.float32))[::-1]
    return float(s[0] - s[1])


# Profile tagging-model name -> ModelManager.load_model_only VLM key. Profiles
# whose tagging_model is CLIP similarity (legacy/8gb) are absent -> no VLM.
_MOMENT_VLM_KEYS = {
    'qwen2.5-vl-7b': 'vlm_tagger',
    'qwen3-vl-2b': 'qwen3_vl_tagger',
    'qwen3.5-2b': 'qwen3_5_tagger',
    'qwen3.5-4b': 'qwen3_5_4b_tagger',
}


def _moment_vlm_tiebreak(db_path, config, model_manager, candidates, moments):
    """L3: re-classify low-confidence moment frames with the profile VLM.

    ``candidates`` is ``[(update_index, path, current_label), ...]``. Returns
    ``{path: new_label}`` only for frames the VLM relabelled. No-op (``{}``) when
    the active profile runs CLIP-similarity tagging (no VLM) or the model fails
    to load. Decodes each candidate's stored thumbnail (no original re-read) and
    asks the VLM to pick one label from the moment vocabulary or ``other``.
    """
    from models.moment_classifier import OTHER
    from models.vlm_backend import create_remote_vlm_tagger
    from PIL import Image
    import io

    vlm = create_remote_vlm_tagger(config.config, config)
    if vlm is None:
        vlm_key = _MOMENT_VLM_KEYS.get(config.get_model_for_task('tagging'))
        if not vlm_key:
            logger.info("VLM moment tie-break skipped: active profile has no VLM tagger")
            return {}
        vlm = model_manager.load_model_only(vlm_key)
        if vlm is None:
            logger.warning("VLM moment tie-break skipped: tagger failed to load")
            return {}

    label_for = {m: m.replace('_', ' ') for m in moments}
    key_for = {human.lower(): m for m, human in label_for.items()}
    options = ", ".join(label_for[m] for m in moments)
    prompt = (
        "Look at the photo and choose the single label that best describes its "
        f"scene or activity from this list: {options}, other. "
        "Reply with only the label, nothing else."
    )

    paths = [p for _, p, _ in candidates]
    placeholders = ",".join("?" * len(paths))
    with get_connection(db_path) as conn:
        thumbs = {r['path']: r['thumbnail'] for r in conn.execute(
            f"SELECT path, {thumbnail_sql()} AS thumbnail FROM photos WHERE path IN ({placeholders})", paths,
        ).fetchall()}

    result = {}
    for _, path, current in candidates:
        blob = thumbs.get(path)
        if not blob:
            continue
        try:
            img = Image.open(io.BytesIO(blob)).convert('RGB')
            answer = (vlm.generate(img, prompt, max_new_tokens=12) or "").strip().lower()
        except Exception as e:
            logger.debug("VLM tie-break failed for %s: %s", path, e)
            continue
        new_label = key_for.get(answer)
        if new_label is None:
            new_label = next((m for human, m in key_for.items() if human and human in answer), OTHER)
        if new_label != current:
            result[path] = new_label
    return result


def _manager_with_text_encoder(config, model_manager):
    """(manager, its text encoder) for a detection pass; without a manager, creates one.

    The encoder is None if it did not load; a manager created here is then unloaded.
    """
    from models.model_manager import ModelManager

    owns_manager = model_manager is None
    if owns_manager:
        config.check_vram_profile_compatibility(verbose=True)
        model_manager = ModelManager(config)
    clip = model_manager.load_text_encoder()
    if not clip and owns_manager:
        model_manager.unload_all()
    return model_manager, clip


# Photos looked at on each side of a run of new ones for labelled neighbours. With the default
# transitions, no label measured depended on a photo more than 16 places away.
MOMENT_CONTEXT_PHOTOS = 24


def _labelled_neighbours(conn, timeline):
    """``{path: date_taken}`` of the labelled photos next to or between the new ones of ``timeline``.

    New photos that the smoothing would keep in one segment are one run. Its neighbours
    are found in the index on (date_taken, path), so a scan does not read the library, and
    only a photo that is not new is looked up for its label. Each side of a run ends at the
    first gap that parts a segment: no photo beyond it is smoothed with the run. Photos
    without a readable date have no neighbours and are none.
    """
    from models.moment_smoothing import SEGMENT_GAP_SECONDS, segment_ranges
    from utils.date_utils import parse_date

    new = {row['path'] for row in timeline}
    dated = [(taken, (row['date_taken'], row['path'])) for row in timeline
             if (taken := parse_date(row['date_taken'])) is not None]
    if not dated:
        return {}
    found = {}
    for start, end in segment_ranges([taken for taken, _ in dated]):
        (early, first), (late, last) = dated[start], dated[end - 1]
        # step: the way in time a query walks from the run; 0 between its photos, which have no gap
        for where, values, near, step in (
            ("(date_taken, path) < (?, ?) ORDER BY date_taken DESC, path DESC LIMIT ?",
             (*first, MOMENT_CONTEXT_PHOTOS), early, -1),
            ("(date_taken, path) > (?, ?) AND (date_taken, path) < (?, ?)", (*first, *last), early, 0),
            ("(date_taken, path) > (?, ?) ORDER BY date_taken, path LIMIT ?",
             (*last, MOMENT_CONTEXT_PHOTOS), late, 1),
        ):
            for row in conn.execute(f"SELECT path, date_taken FROM photos WHERE {where}", values):
                taken = parse_date(row['date_taken'])
                if taken is None:
                    continue
                if step * (taken - near).total_seconds() > SEGMENT_GAP_SECONDS:
                    break
                near = taken
                if row['path'] not in new:
                    found[row['path']] = row['date_taken']
    return {row['path']: found[row['path']] for row in select_in_chunks(
        conn, "SELECT path FROM photos WHERE path IN ({placeholders}) AND narrative_moment IS NOT NULL", found)}


def run_moment_detection(db_path, config, model_manager=None, only_missing=True,
                         dry_run=False, verbose_count=0, limit=None):
    """Label photos with their narrative moment (zero-shot CLIP + L2 smoothing).

    Caption-semantic: each photo is scored on its stored caption-text embedding
    when a caption exists (the cleaner signal), else its stored image embedding.
    Caption embeddings are encoded once (a text-tower pass per new caption) and
    stored in ``caption_embedding``; the per-photo cosine afterwards is free — no
    image decode, no per-image model pass. A scan adds few captions so this stays
    cheap incrementally; the one-time full backfill is a manual ``--detect-moments``
    (GPU recommended on large libraries). Reuses ``model_manager`` (and the text
    encoder it holds) when given; otherwise loads its own. Loads nothing when no photo
    needs a label. With ``only_missing``, the labelled neighbours of the new photos
    take part in the smoothing and keep their own label. Returns a summary dict.
    """
    from collections import Counter
    from models.moment_classifier import MomentClassifier, OTHER
    from models.tagger import encode_text_prompts
    from models import moment_smoothing
    from utils.date_utils import parse_date
    from utils.embedding import embedding_to_bytes

    if not config.get_narrative_moments_config().get('enabled', False):
        return {'skipped': 'disabled'}

    where = "clip_embedding IS NOT NULL"
    if only_missing:
        where += " AND narrative_moment IS NULL"
    limit_sql = f" LIMIT {int(limit)}" if limit else ""
    # The whole timeline without its vectors, which are read in blocks below. No index
    # holds clip_embedding, so this reads rows: the first page for path and date_taken,
    # and for a caption without a vector also the pages of clip_embedding and
    # histogram_data, which are stored before it. The smoothing depends on the order, so
    # photos with the same date, or without one, are ordered by path.
    with get_connection(db_path, read_only=dry_run) as conn:
        timeline = conn.execute(
            f"SELECT path, date_taken, CASE WHEN caption_embedding IS NULL THEN caption END AS new_caption "
            f"FROM photos WHERE {where} ORDER BY date_taken, path{limit_sql}"
        ).fetchall()
        neighbours = _labelled_neighbours(conn, timeline) if only_missing else {}

    if not timeline:
        return {'labeled': 0, 'spread': {}}

    owns_manager = model_manager is None
    model_manager, clip = _manager_with_text_encoder(config, model_manager)
    if not clip:
        return {'skipped': 'no_model'}

    classifier = MomentClassifier(
        clip_model=clip['model'], device=model_manager.device, config=config,
        model_name=clip['model_name'], backend=clip['backend'],
        embedding_dim=clip['embedding_dim'],
    )
    transitions = config.get_moment_transitions()

    # Backfill: encode each missing caption's text once and store it. dry_run
    # scores in-memory but persists nothing (preview only). A caption changed since the
    # timeline was read gets no vector, and its photo is scored on its image.
    to_encode = [r for r in timeline if r['new_caption']]
    fresh_emb = {}
    if to_encode:
        with get_connection(db_path, read_only=dry_run) as conn:
            for k in tqdm(range(0, len(to_encode), 256), desc="Moments (caption embed)"):
                chunk = to_encode[k:k + 256]
                feats = encode_text_prompts(
                    clip['model'], clip['model_name'], clip['backend'],
                    model_manager.device, [r['new_caption'] for r in chunk])
                encoded = [(embedding_to_bytes(vec), r['path'], r['new_caption'])
                           for r, vec in zip(chunk, feats.detach().cpu().numpy())]
                if dry_run:
                    fresh_emb.update({(path, caption): blob for blob, path, caption in encoded})
                else:
                    _commit_in_chunks(
                        conn, "UPDATE photos SET caption_embedding = ? WHERE path = ? AND caption = ?",
                        encoded)

    # L0 + L1: per-frame probability vectors and the no-smoothing label. Each
    # photo is scored on its caption embedding (signal='caption') when present,
    # else its image embedding (signal='image') — each signal has its own gate.
    prob_vectors, raw_labels, timestamps, paths = [], [], [], []
    verbose_left = verbose_count
    dates = neighbours | {r['path']: r['date_taken'] for r in timeline}
    taken = {path: parse_date(date) for path, date in dates.items()}
    # Photos without a readable date come first, by path: anywhere else one would part a dated run.
    order = sorted(dates, key=lambda path: (taken[path] is not None, dates[path] if taken[path] else '', path))
    rows = _read_in_blocks(
        db_path, "clip_embedding, caption, caption_embedding, face_count, face_ratio, is_group_portrait, tags",
        order, read_only=dry_run)
    for row in tqdm(rows, total=len(order), desc="Moments (score)"):
        photo_data = {
            'face_count': row['face_count'], 'face_ratio': row['face_ratio'],
            'is_group_portrait': row['is_group_portrait'], 'tags': row['tags'],
        }
        cap_emb = fresh_emb.get((row['path'], row['caption']), row['caption_embedding'])
        if cap_emb is not None:
            emb_bytes, signal = cap_emb, 'caption'
        else:
            emb_bytes, signal = row['clip_embedding'], 'image'
        probs, raw_label = classifier.classify_with_probs(emb_bytes, photo_data, signal=signal)
        prob_vectors.append(probs)
        raw_labels.append(None if row['path'] in neighbours else raw_label)   # None: not stored
        timestamps.append(taken[row['path']])
        paths.append(row['path'])
        if verbose_left > 0 and row['path'] not in neighbours:
            scores = classifier.scores(emb_bytes)
            if scores:
                top3 = sorted(scores.items(), key=lambda kv: -kv[1])[:3]
                logger.info("  [%s] %s -> %s", signal, row['path'],
                            ", ".join(f"{m}={v:.3f}" for m, v in top3))
                verbose_left -= 1

    # L2: temporal smoothing along the timeline.
    smoothed = moment_smoothing.smooth(prob_vectors, timestamps, transitions)
    moments = classifier.moments
    OTHER_CONFIDENCE = 0.5
    vt = config.get_moment_vlm_tiebreak()
    updates = []
    tiebreak_candidates = []  # (update_index, path, current_label) for L3 VLM
    for i, (j, conf) in enumerate(smoothed):
        if j is None or raw_labels[i] is None:
            continue
        # The per-frame 'other' gate (low confidence/margin) overrides; an
        # otherwise-confident frame takes the smoothed moment with its
        # forward-backward posterior. 'other' is a gate outcome, not a moment
        # state, so it has no posterior — store a neutral 0.5 to keep the column
        # on one 0-1 scale (the smoothed posterior of some non-other state j is
        # meaningless for 'other').
        if raw_labels[i] == OTHER:
            label, frame_conf = OTHER, OTHER_CONFIDENCE
        else:
            label, frame_conf = moments[j], conf
        updates.append([label, round(float(frame_conf), 4) if frame_conf is not None else None, paths[i]])
        # L3 targeting: only frames whose posterior or top-1/top-2 margin is low.
        if vt['enabled']:
            margin = _top2_margin(prob_vectors[i])
            if (frame_conf is not None and frame_conf < vt['min_confidence']) \
                    or (margin is not None and margin < vt['min_margin']):
                tiebreak_candidates.append((len(updates) - 1, paths[i], label))

    # L3: optional VLM tie-break on the low-margin frames only (gated by profile +
    # config). Relabelled frames keep their stored posterior; a frame the VLM
    # pushes to 'other' is reset to the neutral 0.5 to stay on one scale.
    if vt['enabled'] and tiebreak_candidates and not dry_run:
        relabels = _moment_vlm_tiebreak(db_path, config, model_manager, tiebreak_candidates, moments)
        for idx, path, _old in tiebreak_candidates:
            new_label = relabels.get(path)
            if new_label is not None:
                updates[idx][0] = new_label
                if new_label == OTHER:
                    updates[idx][1] = OTHER_CONFIDENCE
        logger.info("VLM moment tie-break: %d low-margin frames checked, %d relabelled",
                    len(tiebreak_candidates), len(relabels))
    elif vt['enabled'] and tiebreak_candidates:
        logger.info("VLM moment tie-break (dry-run): %d low-margin frames would be re-checked",
                    len(tiebreak_candidates))

    updates = [tuple(u) for u in updates]
    spread = dict(Counter(u[0] for u in updates).most_common())
    if owns_manager:
        model_manager.unload_all()

    if dry_run:
        return {'labeled': 0, 'would_label': len(updates), 'spread': spread}

    with get_connection(db_path) as conn:
        _commit_in_chunks(
            conn,
            "UPDATE photos SET narrative_moment = ?, narrative_moment_confidence = ? "
            "WHERE path = ?", updates)
    return {'labeled': len(updates), 'spread': spread}


def run_junk_detection(db_path, config, model_manager=None, only_missing=True,
                       dry_run=False, verbose_count=0, limit=None):
    """Flag non-photo junk via zero-shot CLIP over the stored image embeddings.

    Scores each photo's stored image embedding against per-kind prompts
    (screenshot/document/receipt/meme/slide) gated by a ``not_junk`` contrast
    set (see ``models/junk_classifier.py``). Clean photos are persisted as the
    ``not_junk`` sentinel (like moments' ``other``) so ``--detect-junk`` scopes
    to genuinely unevaluated rows (``junk_kind IS NULL``) and never re-loads the
    whole clean library. Free after the first pass — no image decode, no
    per-image model. Reuses ``model_manager`` (and the text encoder it holds) when
    given; otherwise loads its own. Loads nothing when no photo needs a label. Returns
    a summary dict.
    """
    from collections import Counter
    from models.junk_classifier import JunkClassifier, NOT_JUNK

    if not config.get_junk_sweep_config().get('enabled', False):
        return {'skipped': 'disabled'}

    where = "clip_embedding IS NOT NULL"
    if only_missing:
        where += " AND junk_kind IS NULL"
    limit_sql = f" LIMIT {int(limit)}" if limit else ""
    with get_connection(db_path, read_only=dry_run) as conn:
        paths = [row['path'] for row in conn.execute(f"SELECT path FROM photos WHERE {where}{limit_sql}")]

    if not paths:
        return {'labeled': 0, 'junk_count': 0, 'spread': {}}

    owns_manager = model_manager is None
    model_manager, clip = _manager_with_text_encoder(config, model_manager)
    if not clip:
        return {'skipped': 'no_model'}

    classifier = JunkClassifier(
        clip_model=clip['model'], device=model_manager.device, config=config,
        model_name=clip['model_name'], backend=clip['backend'],
        embedding_dim=clip['embedding_dim'],
    )

    spread = Counter()
    updates = []
    verbose_left = verbose_count
    rows = _read_in_blocks(db_path, "clip_embedding", paths, read_only=dry_run)
    for row in tqdm(rows, total=len(paths), desc="Junk (score)"):
        kind, _conf = classifier.classify(row['clip_embedding'])
        if kind is None:
            continue
        spread[kind] += 1
        updates.append((kind, row['path']))
        if verbose_left > 0:
            scores = classifier.scores(row['clip_embedding'])
            if scores:
                top3 = sorted(scores.items(), key=lambda kv: -kv[1])[:3]
                logger.info("  %s -> %s (%s)", row['path'], kind,
                            ", ".join(f"{k}={v:.3f}" for k, v in top3))
                verbose_left -= 1

    if updates and not dry_run:
        with get_connection(db_path) as conn:
            # A "keep" set in the viewer since the photos were read stays.
            still = " AND junk_kind IS NULL" if only_missing else ""
            _commit_in_chunks(
                conn, f"UPDATE photos SET junk_kind = ? WHERE path = ?{still}", updates)

    if owns_manager:
        model_manager.unload_all()

    junk_count = sum(n for k, n in spread.items() if k != NOT_JUNK)
    labeled = sum(spread.values())
    return {
        'labeled': 0 if dry_run else labeled,
        'would_label': labeled if dry_run else 0,
        'junk_count': junk_count,
        'spread': dict(spread.most_common()),
    }


def _optional_import(name: str) -> Any:
    try:
        return importlib.import_module(name)
    except ImportError:
        return None


fcntl: Any = _optional_import('fcntl')
msvcrt: Any = _optional_import('msvcrt')

LIBRARY_LOCK_DIRNAME = '.facet_cache'
LIBRARY_LOCK_FILENAME = 'library.lock'
LIBRARY_LOCK_FILE_MODE = 0o644
LIBRARY_LOCK_READ_BYTES = 4096
LIBRARY_LOCK_WINDOWS_OFFSET = LIBRARY_LOCK_READ_BYTES
LIBRARY_LOCK_WINDOWS_BYTES = 1
LIBRARY_LOCK_RETRY_ATTEMPTS = 3
LIBRARY_LOCK_RETRY_SECONDS = 0.05
LIBRARY_LOCK_OVERRIDE_FLAG = '--force-library-lock'
JOB_ORIGIN_ENV_VAR = 'FACET_JOB_ORIGIN'
# The origin a lock taken inside the viewer process records (its start-up index build,
# its auto-retrain), and the one it hands to the facet.py jobs it spawns.
JOB_ORIGIN_VIEWER = 'viewer'
LIBRARY_JOB_SCAN = 'scan'
LIBRARY_JOB_RECOMPUTE = 'recompute'
LIBRARY_JOB_RETRAIN = 'retrain'
LIBRARY_JOB_MAINTENANCE = 'maintenance'
LIBRARY_JOB_TAGGING = 'tagging'
LIBRARY_JOB_REPAIR = 'repair'
LIBRARY_JOB_FACES = 'faces'
UNKNOWN_LIBRARY_JOB = {'pid': None, 'kind': 'library job', 'origin': 'unknown'}
DEFAULT_SCAN_STALE_SECONDS = 120

LIBRARY_JOB_ARGS = (
    'apply_recommendations',
    'backfill_clipping',
    'backfill_exif_meta',
    'backfill_composition',
    'backfill_focal_35mm',
    'backfill_raw_companions',
    'cluster_faces_force',
    'cluster_faces_incremental',
    'cluster_faces_incremental_named',
    'detect_duplicates',
    'detect_junk',
    'detect_moments',
    'detect_panoramas',
    'detect_sequences',
    'detect_text',
    'extract_faces_gpu_force',
    'extract_faces_gpu_incremental',
    'extract_gps',
    'fix_thumbnail_rotation',
    'generate_captions',
    'import_lightroom',
    'import_sidecars',
    'optimize_weights',
    'recompute_average',
    'recompute_blinks',
    'recompute_burst',
    'recompute_category',
    'recompute_colors',
    'recompute_composition_cpu',
    'recompute_composition_gpu',
    'recompute_distortions',
    'recompute_embeddings',
    'recompute_eyes_expression',
    'recompute_face_signals',
    'recompute_form',
    'recompute_iqa',
    'recompute_junk',
    'recompute_moments',
    'recompute_saliency',
    'recompute_silhouette',
    'recompute_skin_tone',
    'recompute_tags',
    'recompute_tags_vlm',
    'recompute_text',
    'refill_face_thumbnails_force',
    'refill_face_thumbnails_incremental',
    'refresh_thumbnails',
    'repair_int_columns',
    'repair_neutral_iqa',
    'rescan_gps',
    'score_topiq',
    'sync_label_comparisons',
    'tag_untagged',
    'train_keeper',
    'train_ranker',
    'translate_captions',
    'update_faces_job',
)

# Native previews explicitly keep database/config writes out of their handlers.
# Any other library job must refuse --dry-run before dispatch, locking, schema
# upgrades or model loading. Include file/config writers that are not DB jobs.
_LIBRARY_PREVIEW_ARGS = frozenset({
    'detect_junk', 'detect_moments', 'import_sidecars',
    'recompute_junk', 'recompute_moments', 'recompute_silhouette',
})
MUTATING_NO_DRY_RUN_FLAGS = tuple(sorted(
    {'--' + name.replace('_', '-') for name in LIBRARY_JOB_ARGS
     if name not in _LIBRARY_PREVIEW_ARGS}
    | {
        '--auto-tune-categories', '--check-raw-rendering', '--comparison-stats',
        '--compute-recommendations', '--discover-moments', '--eval-iqa-srcc',
        '--evaluate-models', '--export-csv', '--export-json', '--export-manifest',
        '--export-sidecars', '--immich-stacks-plan', '--mine-insights',
        '--report-unreviewed-bursts', '--suggest-person-merges',
        '--sweep-dedup-thresholds', '--upgrade-db', '--watch',
    }
))


def detect_all_sequences(db_path, config_path, incremental=False, contain_failure=True):
    """Label both kinds of deliberate multi-frame set, brackets first.

    The order is load-bearing, not incidental. An HDR panorama's frames are
    bracketed at every position, so the bracket pass claims them first and the
    panorama pass supersedes that label with `hdr_panorama` -- the panorama is
    the meaningful culling unit, and one `sequence_kind` column can hold only one
    answer. Running the bracket pass alone would leave those frames labelled as
    brackets until this ran again, so every caller goes through here, except
    `InterimGrouping`, which leaves a library that has panoramas alone.

    Args:
        db_path: Path to the SQLite database
        config_path: Path to scoring_config.json
        incremental: Reuse the cached raw detector result of every candidate run
            whose content is unchanged, measuring only the rest. For callers
            whose job is something else and who reach this as a tail step; an
            explicit re-run wants every run measured. Labels are re-derived
            either way.
        contain_failure: Swallow a panorama failure and carry on. False for the
            entry point whose whole purpose IS that pass, which must be able to
            report it failed.
    """
    from utils.sequence import detect_sequences
    from utils.panorama import detect_panoramas

    brackets = detect_sequences(db_path, config_path=config_path)
    if not contain_failure:
        return brackets, detect_panoramas(db_path, config_path=config_path,
                                          incremental=incremental)
    try:
        panoramas = detect_panoramas(db_path, config_path=config_path,
                                     incremental=incremental)
    except Exception:
        # Contained here rather than at each caller. The bracket pass is
        # arithmetic over stored columns and keeps failing loudly as it always
        # has; the panorama pass is a CV pass over thumbnails plus a process
        # pool, and it is new. Letting it fail a whole --recompute-average, or
        # abort a scan before tagging and moments, would trade work that
        # succeeded for a set-labelling step nothing downstream depends on.
        logger.warning("Panorama detection failed (non-fatal)", exc_info=True)
        panoramas = None
    return brackets, panoramas


REFRESH_THUMBNAILS_WATERMARK_KEY = 'refresh_thumbnails_watermark'
REFRESH_THUMBNAILS_CHUNK = 200


def _raw_rows_after(conn, watermark):
    """``(path, sequence_kind)`` for every RAW row past the watermark.

    The kind rides along because it selects the rendering — a bracketed frame
    is re-rendered with no correction at all (see
    ``utils.image_loading.renders_faithfully``).
    """
    where = f"({raw_path_predicate()})"
    params = ()
    if watermark:
        where += " AND path > ?"
        params = (watermark,)
    return [(row['path'], row['sequence_kind']) for row in conn.execute(
        f"SELECT path, sequence_kind FROM photos WHERE {where} ORDER BY path",
        params).fetchall()]


def _read_thumbnail_watermark(conn):
    row = conn.execute("SELECT value FROM stats_cache WHERE key = ?",
                       (REFRESH_THUMBNAILS_WATERMARK_KEY,)).fetchone()
    return row[0] if row and row[0] else None


def _write_thumbnail_watermark(conn, path):
    conn.execute(
        "INSERT OR REPLACE INTO stats_cache (key, value, updated_at) VALUES (?, ?, ?)",
        (REFRESH_THUMBNAILS_WATERMARK_KEY, path, time.time()))


def _clear_thumbnail_watermark(conn):
    conn.execute("DELETE FROM stats_cache WHERE key = ?",
                 (REFRESH_THUMBNAILS_WATERMARK_KEY,))


def _display_thumbnail_bytes(path, size, quality, sequence_kind=None):
    """Build one stored thumbnail from the display profile, or None if unusable.

    "Unusable" covers more than a failed decode. A severely truncated Panasonic
    RW2 decodes *successfully* into a zero-filled, full-size black frame, so a
    bare ``is None`` check would let a corrupt file overwrite a good stored
    thumbnail with a black one. Rejecting it here keeps the old thumbnail and
    leaves the row unstamped, so a repaired file is picked up on a later run.
    """
    from utils import generate_photo_thumbnail, load_display_image, thumbnail_has_signal
    img = load_display_image(path, sequence_kind=sequence_kind)
    if img is None:
        return None
    blob = generate_photo_thumbnail(img, size=size, quality=quality)
    if not thumbnail_has_signal(blob):
        logger.warning("Discarded a black render of %s (truncated or corrupt file?) — "
                       "kept the stored thumbnail", path)
        return None
    return blob


def refresh_thumbnails(db_path, config, workers):
    """Rebuild stored thumbnails for RAW rows from the display profile.

    Resumable: every committed chunk advances a watermark in ``stats_cache``,
    so an interrupted run picks up at the next path and a finished run clears
    it. The reads run on a pool of this function's own, NOT on the shared RAW
    decode pool: rendering a preview-less or bracketed RAW submits the demosaic
    to that pool and waits on its future, so dispatching this work there too
    would leave every worker blocked on a future queued behind the work those
    same workers still have to run.

    Every rewritten row is stamped with the rendering it was given, which is
    what drops it out of the viewer's migration-status count. Rows are NOT
    skipped on that stamp: a completed run starts over on purpose, so re-running
    after a ``raw_decode.bright`` change rebuilds everything.

    Sequence detection runs after a scan, so bracket membership is only known
    here — which is why a bracketed frame's uncorrected rendering, and the
    ``FAITHFUL_RENDER_VERSION`` stamp that says it was applied, are written at
    refresh time rather than at scan time.
    """
    from concurrent.futures import ThreadPoolExecutor

    from db.render_version import render_version_for
    from db.stats_cache import refresh_pending_render_stat
    from processing.edited_photos import shows_another_picture
    from utils import configure_raw_decode_profile, configure_raw_decoding

    configure_raw_decode_profile(config.get_raw_decode_settings())
    proc = config.get_processing_settings()
    thumbs = proc.get('thumbnails', {})
    size = thumbs.get('photo_size', 640)
    quality = thumbs.get('photo_quality', 80)
    configure_raw_decoding(concurrency=workers,
                           timeout_seconds=proc.get('raw_decode_timeout_seconds', 120))

    with get_connection(db_path) as conn:
        watermark = _read_thumbnail_watermark(conn)
        rows = _raw_rows_after(conn, watermark)
    if watermark:
        logger.info("Resuming thumbnail refresh after %s", watermark)
    if not rows:
        logger.info("No RAW photos left to refresh.")
        return 0, 0, False

    logger.info("Refreshing thumbnails for %d RAW photos (%d parallel reads)",
                len(rows), workers)
    updated = 0
    failed = 0
    interrupted = False
    pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix='thumbrefresh')
    try:
        with get_connection(db_path) as conn:
            with tqdm(total=len(rows), desc="Thumbnails") as pbar:
                for start in range(0, len(rows), REFRESH_THUMBNAILS_CHUNK):
                    chunk = rows[start:start + REFRESH_THUMBNAILS_CHUNK]
                    try:
                        futures = [(p, kind, pool.submit(_display_thumbnail_bytes, p, size, quality, kind))
                                   for p, kind in chunk]
                        rendered = [(p, kind, f.result()) for p, kind, f in futures]
                    except KeyboardInterrupt:
                        interrupted = True
                        break
                    for path, kind, blob in rendered:
                        if blob is None:
                            failed += 1
                            continue
                        conn.execute(
                            "UPDATE photos SET render_version = ? WHERE path = ?",
                            (render_version_for(kind), path))
                        size_now = os.path.getsize(path) if os.path.exists(path) else None
                        if shows_another_picture(conn, path, size_now, None, lambda blob=blob: blob):
                            # With the new thumbnail stored, no scan could see that the scores are of
                            # another picture.
                            conn.execute("UPDATE photos SET file_size = 0 WHERE path = ?", (path,))
                        save_thumbnails(conn, [(path, blob)])
                        # The rebuilt thumbnail is a different image but scanned_at is
                        # untouched, so a decline of the old one would still match its
                        # fingerprint whenever the byte length happens to agree.
                        conn.execute(
                            "DELETE FROM iqa_declined WHERE photo_path = ?", (path,))
                        updated += 1
                    _write_thumbnail_watermark(conn, chunk[-1][0])
                    conn.commit()
                    pbar.update(len(chunk))
            if not interrupted:
                _clear_thumbnail_watermark(conn)
            refresh_pending_render_stat(conn)
            conn.commit()
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    if interrupted:
        logger.warning("Interrupted after %d thumbnails — re-run --refresh-thumbnails to continue.",
                       updated)
    if failed:
        logger.warning("%d photos could not be re-rendered and kept their old thumbnail "
                       "(see the warnings above for which, and why).", failed)
    return updated, failed, interrupted


def _mean_luminance(pil_img):
    import numpy as np
    return float(np.asarray(pil_img.convert('L'), dtype=np.float32).mean())


def _render_raw_variants(path, sequence_kind=None):
    """Mean luminance of one RAW under the pre-fix, fixed and display renderings.

    The display rendering is kind-aware, exactly like a real scan or
    ``--refresh-thumbnails``: a bracketed ``sequence_kind`` renders through the
    faithful (no preview, no gain) profile instead of the ordinary preview.
    """
    import rawpy
    from PIL import Image
    from utils.image_loading import load_display_image, raw_postprocess_kwargs

    with rawpy.imread(path) as raw:
        previous = Image.fromarray(raw.postprocess(**raw_postprocess_kwargs(auto_bright=True)))
    with rawpy.imread(path) as raw:
        metrics = Image.fromarray(raw.postprocess(**raw_postprocess_kwargs()))
    display = load_display_image(path, sequence_kind=sequence_kind)
    return (_mean_luminance(previous), _mean_luminance(metrics),
            _mean_luminance(display) if display is not None else None)


def check_raw_rendering(db_path, config, sample_size):
    """Print how a sample of RAW files renders before and after the decode fix.

    Answers "what would a rescan change?" without running one: per-frame
    auto-brightness against the fixed ``raw_decode.bright`` gain, plus the
    display rendering the stored thumbnail and the viewer now use — camera
    preview for an ordinary photo, the uncorrected faithful demosaic for a
    bracketed frame. DB paths are mapped through ``viewer.path_mapping``
    before being read, same as the viewer does.
    """
    from api.config import map_disk_path
    from utils import configure_raw_decode_profile
    from utils.image_loading import renders_faithfully

    if not os.path.exists(db_path):
        logger.error("Database not found: %s", db_path)
        return ERROR_EXIT_CODE
    bright = configure_raw_decode_profile(config.get_raw_decode_settings())['bright']
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"SELECT path, sequence_kind FROM photos WHERE ({raw_path_predicate()}) "
            "ORDER BY RANDOM() LIMIT ?", (sample_size,)).fetchall()
    sample = [(map_disk_path(row['path']), row['sequence_kind']) for row in rows]
    sample = [(path, kind) for path, kind in sample if os.path.exists(path)]
    if not sample:
        logger.error("No readable RAW photos found in %s", db_path)
        return ERROR_EXIT_CODE

    logger.info("raw_decode.bright = %.2f — mean luminance per rendering (0-255)", bright)
    logger.info("%-40s %10s %10s %10s %10s %8s",
                "Filename", "auto-bright", "fixed", "display", "profile", "delta%")
    logger.info("%s %s %s %s %s %s", "-" * 40, "-" * 10, "-" * 10, "-" * 10, "-" * 10, "-" * 8)
    for path, sequence_kind in tqdm(sample, desc="Rendering"):
        try:
            previous, metrics, display = _render_raw_variants(path, sequence_kind)
        except Exception as ex:
            logger.warning("%-40s failed: %s", os.path.basename(path)[:39], ex)
            continue
        delta = (metrics - previous) / previous * 100 if previous else 0.0
        profile = "faithful" if renders_faithfully(sequence_kind) else "preview"
        logger.info("%-40s %10.1f %10.1f %10s %10s %+8.1f",
                    os.path.basename(path)[:39], previous, metrics,
                    "-" if display is None else f"{display:.1f}", profile, delta)
    logger.info("A bracket rendered under 'auto-bright' converges to one exposure; under "
                "'fixed' and 'display' it keeps its ladder — 'profile' shows which display "
                "rendering ('preview' or 'faithful') that row actually gets.")
    return SUCCESS_EXIT_CODE


class LibraryLockError(RuntimeError):
    """Raised when the library lock is held elsewhere, or cannot be used.

    ``holder`` is the payload of the process holding it (``pid``, ``kind``,
    ``origin``, ``started_at``) when the lock is held, else None.
    """

    def __init__(self, message, holder=None):
        super().__init__(message)
        self.holder = holder


class LibraryLockUnusableError(LibraryLockError):
    """The lock file itself cannot be created, opened or locked (``__cause__`` says why).

    Unlike a held lock this does not go away when another job ends, so a caller
    must not tell the user to simply wait or retry.
    """


class _FlockBackend:
    """POSIX advisory whole-file locks (``fcntl.flock``).

    The shared mode is what makes a peek harmless: it still conflicts with a
    holder's exclusive lock, so it answers "is anyone holding this?", but two
    concurrent peeks never exclude each other.
    """

    peek_open_flags = os.O_RDONLY

    @staticmethod
    def take_exclusive(fd):
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    @staticmethod
    def take_shared(fd):
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)

    @staticmethod
    def unlock(fd):
        fcntl.flock(fd, fcntl.LOCK_UN)


class _Overlapped(ctypes.Structure):
    """Win32 OVERLAPPED, defined once: ctypes caches every POINTER() type forever."""
    _fields_ = [('Internal', ctypes.c_size_t), ('InternalHigh', ctypes.c_size_t),
                ('Offset', ctypes.c_uint32), ('OffsetHigh', ctypes.c_uint32),
                ('hEvent', ctypes.c_void_p)]


LOCKFILE_FAIL_IMMEDIATELY = 0x1
LOCKFILE_EXCLUSIVE_LOCK = 0x2


@functools.cache
def _windows_kernel():
    """kernel32 with LockFileEx/UnlockFileEx prototypes configured, bound once."""
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.LockFileEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
                                  ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(_Overlapped)]
    kernel.LockFileEx.restype = ctypes.c_int
    kernel.UnlockFileEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
                                    ctypes.c_uint32, ctypes.POINTER(_Overlapped)]
    kernel.UnlockFileEx.restype = ctypes.c_int
    return kernel


class _WindowsLockBackend:
    """Native shared/exclusive Windows locks on one byte past the JSON payload.

    Shared LockFileEx probes coexist even while a polling thread is paused;
    exclusive jobs still conflict with every probe and other job. Windows
    mandatory range locks stay outside the payload so its JSON remains readable.
    """

    peek_open_flags = os.O_RDWR

    @staticmethod
    def _lock_reserved_byte(fd, exclusive):
        overlap = _Overlapped(Offset=LIBRARY_LOCK_WINDOWS_OFFSET)
        # EXCLUSIVE_LOCK is absent for a shared status probe.
        flags = LOCKFILE_FAIL_IMMEDIATELY | (LOCKFILE_EXCLUSIVE_LOCK if exclusive else 0)
        if not _windows_kernel().LockFileEx(msvcrt.get_osfhandle(fd), flags, 0,
                                            LIBRARY_LOCK_WINDOWS_BYTES, 0, ctypes.byref(overlap)):
            raise ctypes.WinError(ctypes.get_last_error())

    @staticmethod
    def _unlock_reserved_byte(fd):
        overlap = _Overlapped(Offset=LIBRARY_LOCK_WINDOWS_OFFSET)
        if not _windows_kernel().UnlockFileEx(msvcrt.get_osfhandle(fd), 0,
                                              LIBRARY_LOCK_WINDOWS_BYTES, 0, ctypes.byref(overlap)):
            raise ctypes.WinError(ctypes.get_last_error())

    @staticmethod
    def take_exclusive(fd):
        _WindowsLockBackend._lock_reserved_byte(fd, exclusive=True)

    @staticmethod
    def take_shared(fd):
        _WindowsLockBackend._lock_reserved_byte(fd, exclusive=False)

    @staticmethod
    def unlock(fd):
        _WindowsLockBackend._unlock_reserved_byte(fd)


def _select_os_lock_backend():
    """The one place that decides how this platform locks a file."""
    if fcntl is not None:
        return _FlockBackend
    if msvcrt is not None:
        return _WindowsLockBackend
    return None


_OS_LOCK = _select_os_lock_backend()


def _library_lock_path(db_path):
    db_dir = os.path.dirname(os.path.abspath(db_path))
    return os.path.join(db_dir, LIBRARY_LOCK_DIRNAME, LIBRARY_LOCK_FILENAME)


_host_local_lock_warned: set[str] = set()


def _warn_if_lock_is_host_local(lock_path):
    """Warn once when the lock file sits on a filesystem the lock cannot span.

    ``flock`` on an SMB/CIFS mount is arbitrated by the kernel that took it and
    nowhere else, so two machines scoring the same NAS library would each
    believe they hold this mutex. NFS is deliberately absent from the list:
    Linux implements ``flock`` there as a POSIX record lock, which the server
    does arbitrate between clients.

    Best-effort and never fatal -- an unreadable mount table, an unrecognised
    filesystem or a platform without ``/proc`` says nothing and locks anyway.
    """
    filesystem = filesystem_type(lock_path)
    if filesystem not in SMB_FILESYSTEMS or lock_path in _host_local_lock_warned:
        return
    _host_local_lock_warned.add(lock_path)
    logger.warning(
        "The library lock %s is on a %s mount: file locks there are local to this "
        "host, so a scan or recompute started on another machine is NOT excluded "
        "by it. Run library jobs from one machine at a time.",
        lock_path, filesystem,
    )


def _take_os_lock(fd, attempts=1):
    """True when this open file description now owns the exclusive OS lock.

    A job retries: a peek's probe holds the file for the microseconds it takes
    to read the payload, and a real conflict lasts minutes, so one unlucky
    overlap with a viewer poll must not refuse a job outright.
    """
    for attempt in range(attempts):
        try:
            _OS_LOCK.take_exclusive(fd)
            return True
        except OSError:
            if attempt + 1 < attempts:
                time.sleep(LIBRARY_LOCK_RETRY_SECONDS)
    return False


def _lock_is_free(fd):
    """Probe with a shared lock, which conflicts only with an exclusive job."""
    try:
        _OS_LOCK.take_shared(fd)
    except OSError:
        return False
    _OS_LOCK.unlock(fd)
    return True


def _decode_holder(raw):
    try:
        return json.loads(raw)
    except ValueError:
        return dict(UNKNOWN_LIBRARY_JOB)


def _read_holder(lock_path):
    """Payload of the process holding *lock_path*, or None when it is free.

    The probe never writes and is taken in shared mode on both backends (POSIX
    flock on a read-only descriptor, Windows LockFileEx on an O_RDWR one): two
    overlapping peeks that excluded each other would make one of them read a
    finished job's leftover payload as a live holder.

    An empty payload stays "held" on purpose: a holder whose _write_payload
    hit ENOSPC owns the lock with an empty file, and calling that free would
    be the worse error of the two.
    """
    if _OS_LOCK is None:
        return None
    try:
        fd = os.open(lock_path, _OS_LOCK.peek_open_flags)
    except OSError:
        return None
    try:
        if _lock_is_free(fd):
            return None
        return _decode_holder(os.read(fd, LIBRARY_LOCK_READ_BYTES))
    finally:
        os.close(fd)


def library_job_holder(db_path):
    """Info about the process holding the library lock, or None."""
    return _read_holder(_library_lock_path(db_path))


def library_job_conflict_message(holder, lock_path=None):
    started_at = holder.get('started_at')
    running_for = f", running for {int(max(0, time.time() - started_at))}s" if started_at else ""
    message = (
        f"A {holder.get('kind') or UNKNOWN_LIBRARY_JOB['kind']} is already running "
        f"(pid {holder.get('pid') or 'unknown'}, started from "
        f"{holder.get('origin') or 'unknown'}{running_for})."
    )
    return f"{message} Lock file: {lock_path}" if lock_path else message


def _warn_face_model_mismatch(db_path, config):
    """Warn when stored faces were embedded by a model other than the active one.

    Such faces are invisible to clustering, merge suggestions and similar-person
    search until they are re-extracted, so a scan that adds faces in the new
    space beside them should say so up front.
    """
    import sqlite3
    from db.embedding_space import (
        active_embedding_model, face_model_mismatch_message, mismatched_face_models,
    )
    active = active_embedding_model(config)
    try:
        with get_connection(db_path, row_factory=False) as conn:
            rows = mismatched_face_models(conn, active)
    except sqlite3.Error:
        return  # fresh or unreadable database: nothing stored to mismatch
    for model, count in rows:
        logger.warning("Face embedding model mismatch: %s",
                       face_model_mismatch_message(model, count, active))


def scan_stale_seconds(config):
    """Heartbeat age past which a ``scan_runs`` row stops counting as live."""
    return config.get('processing', {}).get('scan_stale_seconds', DEFAULT_SCAN_STALE_SECONDS)


class LibraryLock:
    """Cross-process mutex for jobs that rewrite the whole ``photos`` table.

    ``--recompute-average`` batches ~126k UPDATEs into one long transaction
    (``processing/scorer.py: update_all_aggregates``); a second writer that
    lands mid-transaction blocks for ``busy_timeout`` and then dies with
    ``sqlite3.OperationalError``. Every library-rewriting entry point of this
    module holds this lock -- the scan for its whole run, post-processing tail
    included -- so on one machine the two can never overlap.

    The mutex is the OS file lock (``fcntl.flock``, ``LockFileEx`` on
    Windows -- see ``_select_os_lock_backend``) on
    ``<db_dir>/.facet_cache/library.lock`` (the cache-dir convention from
    ``api/routers/cull_preview.py``), NOT the file's existence: the OS drops
    the lock when the holder dies or the machine reboots, so a leftover file
    can never wedge a later job, a recycled PID means nothing, and a
    half-written payload can never read as "free". The JSON payload is
    descriptive only -- who holds it, from where, since when.

    That exclusion is per-host, and the guarantee stops where the kernel's
    view does. On an SMB/CIFS-mounted library the lock is honoured only by the
    machine that took it, so two machines each take "the" lock and neither sees
    the other; ``_warn_if_lock_is_host_local`` says so at acquire time rather
    than letting the promise stand unqualified. NFS between Linux clients is
    unaffected. Run library jobs from one machine at a time on an SMB-mounted
    library (``docs/DEPLOYMENT.md``).

    Holding it also keeps a PC on mains power awake (``utils/keep_awake.py``), so
    every job that rewrites the library is covered, and watch mode, which only
    waits and never holds it, is not.
    """

    def __init__(self, db_path, kind, force=None, origin=None):
        self.lock_path = _library_lock_path(db_path)
        self.kind = kind
        # None: the viewer or a command without --force-library-lock, so no message may name it.
        self.force = force
        # An explicit origin wins: the viewer's own locks pass JOB_ORIGIN_VIEWER, since
        # the variable is only set in the environment of the jobs it spawns.
        self.origin = origin or os.environ.get(JOB_ORIGIN_ENV_VAR, 'cli')
        self._fd = None
        self._prev_sigterm_handler = None
        self._awake = KeepAwake()

    def acquire(self):
        try:
            self._acquire()
        except LibraryLockError as ex:
            if not self.force:
                # The file can be locked by now, with only its description missing.
                self.release()
                raise
            logger.warning("%s Running anyway (%s).", ex, LIBRARY_LOCK_OVERRIDE_FLAG)
        self._awake.start()
        return self

    def _acquire(self):
        if _OS_LOCK is None:
            logger.warning(
                "No OS file locking on this platform (neither fcntl nor msvcrt); "
                "library jobs run unguarded.")
            return
        _warn_if_lock_is_host_local(self.lock_path)
        try:
            self._open_and_hold()
        except OSError as ex:
            override = '' if self.force is None else f", or add {LIBRARY_LOCK_OVERRIDE_FLAG} to run unguarded"
            raise LibraryLockUnusableError(
                f"Cannot use the library lock file {self.lock_path}: {ex}. Check the free space and your "
                f"write access there, then run the same command again{override}."
            ) from ex

    def _open_and_hold(self):
        """Create the file, take the OS lock, then describe the holder.

        Cleanup is armed before the payload is written, so a full disk
        (ENOSPC/EDQUOT) surfaces as the same clear ``LibraryLockError`` as an
        unusable path instead of a raw traceback. A forced job goes on and
        keeps the lock, which is the actual mutex; any other job gives it back
        (``acquire``), since the viewer lives on and would refuse every later job.
        """
        os.makedirs(os.path.dirname(self.lock_path), exist_ok=True)
        fd = os.open(self.lock_path, os.O_CREAT | os.O_RDWR, LIBRARY_LOCK_FILE_MODE)
        if not _take_os_lock(fd, attempts=LIBRARY_LOCK_RETRY_ATTEMPTS):
            holder = _decode_holder(os.read(fd, LIBRARY_LOCK_READ_BYTES))
            os.close(fd)
            raise LibraryLockError(library_job_conflict_message(holder, self.lock_path),
                                   holder=holder)
        self._fd = fd
        self._install_sigterm_cleanup()
        atexit.register(self.release)
        self._write_payload()

    def _install_sigterm_cleanup(self):
        """Turn SIGTERM into an unwind that releases, when we may install it.

        Python only allows a handler in the main thread of the main
        interpreter, and the viewer's auto-retrain takes this lock on a daemon
        thread. There, the process already owns its own SIGTERM disposition and
        the kernel drops the lock with the process anyway, so skipping is
        correct rather than a degraded fallback.
        """
        if threading.current_thread() is not threading.main_thread():
            return
        self._prev_sigterm_handler = signal.signal(signal.SIGTERM, signal.default_int_handler)

    def _write_payload(self):
        os.ftruncate(self._fd, 0)
        os.lseek(self._fd, 0, os.SEEK_SET)
        os.write(self._fd, json.dumps({
            'pid': os.getpid(), 'kind': self.kind, 'origin': self.origin,
            'started_at': time.time(),
        }).encode())

    def release(self):
        """Empty the payload, then drop the OS lock.

        Truncating before the unlock is what stops a peek that loses a probe
        race from reading this finished job's identity and reporting it as
        still running.
        """
        self._awake.stop()
        if self._fd is None:
            return
        atexit.unregister(self.release)
        if self._prev_sigterm_handler is not None:
            signal.signal(signal.SIGTERM, self._prev_sigterm_handler)
            self._prev_sigterm_handler = None
        fd, self._fd = self._fd, None
        try:
            try:
                os.ftruncate(fd, 0)
            except OSError as ex:
                # The payload only describes the holder: failing here must not hide why a job was refused.
                logger.debug("Cannot empty %s: %s", self.lock_path, ex)
            _OS_LOCK.unlock(fd)
        finally:
            os.close(fd)

    def __enter__(self):
        return self.acquire()

    def __exit__(self, exc_type, exc, tb):
        self.release()
        return False


def _library_lock_exit_code(ex):
    """``LIBRARY_LOCK_HELD_EXIT_CODE`` when another job holds the lock, 1 when it is unusable."""
    return ERROR_EXIT_CODE if isinstance(ex, LibraryLockUnusableError) else LIBRARY_LOCK_HELD_EXIT_CODE


def _acquire_library_lock(args, kind):
    """Hold the library lock for this job, or exit with a clear message.

    A lock held by another job exits ``LIBRARY_LOCK_HELD_EXIT_CODE``, which the
    viewer answers 503 ``library_busy`` for the jobs it spawns; an unusable lock
    file exits 1. A ``--dry-run`` writes nothing, so it refuses a library that
    needs the one-time library upgrade instead of upgrading it.
    """
    if args.dry_run:
        _require_moved_or_exit(args.db)
    lock = LibraryLock(args.db, kind=kind, force=args.force_library_lock)
    return _lock_upgraded_library(lock, args.db, upgrade=not args.dry_run)


def _lock_upgraded_library(lock, db_path, upgrade=True):
    """Acquire ``lock`` and bring a library of an older release up to date, or exit with the reason."""
    try:
        lock.acquire()
        if upgrade and upgrade_pending_at(db_path):
            upgrade_library(db_path)
        return lock
    except LibraryLockError as ex:
        logger.error("%s", ex)
        sys.exit(_library_lock_exit_code(ex))
    except (ThumbnailMoveError, sqlite3.OperationalError) as ex:
        lock.release()
        reason = ex if isinstance(ex, ThumbnailMoveError) else database_problem(ex, db_path)
        if reason is None:
            raise
        logger.error("Cannot upgrade %s: %s", db_path, reason)
        sys.exit(ERROR_EXIT_CODE)


def hold_library_lock_or_exit(db_path, kind):
    """Take the library mutex for a job in a sibling CLI, or exit with the reason.

    ``database.py``, ``validate_db.py`` and ``tag_existing.py`` rewrite the same
    ``photos`` table this module's jobs do, so they contend for SQLite's single
    writer in exactly the same way and belong under the same mutex. They are
    short-lived, so the lock's own atexit hook is what releases it.
    """
    return _lock_upgraded_library(LibraryLock(db_path, kind=kind), db_path)


def _require_moved_or_exit(db_path):
    """Exit when a command that writes nothing is given a library that still needs the one-time upgrade."""
    try:
        require_moved(db_path)
    except ThumbnailMoveError as ex:
        logger.error("%s", ex)
        sys.exit(ERROR_EXIT_CODE)
    except sqlite3.Error:
        pass  # the command opens the same file next and says what is wrong with it


def _library_job_requested(args):
    """True when the parsed args select a job that rewrites the library."""
    return any(getattr(args, name) for name in LIBRARY_JOB_ARGS)


def _apply_licensing_policy(args):
    """Resolve the licensing policy from the config this run uses and install it.

    Honours ``--config`` (and ``$FACET_LICENSING_MODE``). Children spawned without
    ``--config`` resolve the same policy lazily through ``licensing.policy()``.
    """
    from config_resolve import load_resolved
    try:
        cfg = load_resolved(resolve_scoring_config_path(args.config))
        pol = licensing.resolve_policy(cfg)
    except (OSError, ValueError):
        if not args.doctor:
            raise
        # --doctor exists to diagnose a missing or invalid config and reports
        # the problem itself ("Licensing", "Config"); it must not crash first.
        # It loads no models, so the strictest reading the environment allows is
        # enough.
        try:
            pol = licensing.resolve_policy(None)
        except ValueError:
            # A bad $FACET_LICENSING_MODE: assume the strictest mode.
            pol = licensing.Policy(licensing.MODE_COMMERCIAL, False)
    licensing.set_policy(pol.mode, pol.allow_unclear)
    return pol


def _upgrade_iqa_step(args):
    """``(flag, label)`` of the ``--upgrade-db`` IQA step, or None when no IQA model is allowed.

    Default mode always has the pyiqa trio. Commercial mode has only Q-ReAlign,
    and only when ``iqa_extended.qrealign`` resolves on; with neither,
    ``--recompute-iqa`` would refuse every run, so the step is skipped instead.
    """
    if not licensing.is_commercial():
        return "--recompute-iqa", "TOPIQ IAA + NR-Face + LIQE"
    try:
        enabled = ScoringConfig(args.config, validate=False).get_extended_iqa_settings().get('qrealign')
    except (OSError, ValueError):
        enabled = False
    return ("--recompute-iqa", "Q-ReAlign quality score") if enabled else None


def _commercial_refusals(args):
    """CLI flags that cannot run under ``licensing.mode: commercial``, as (flag, reason) pairs."""
    refused = []
    if args.score_topiq:
        refused.append(('--score-topiq', "TOPIQ is a pyiqa model; use --recompute-iqa "
                                         "(Q-ReAlign) instead."))
    if args.recompute_composition_gpu and not licensing.loader_allowed('samp_net'):
        refused.append(('--recompute-composition-gpu',
                        "SAMP-Net is not permitted; use --recompute-composition-cpu, or set "
                        "licensing.allow_unclear."))
    return refused


def _upgrade_db_schema(args, db_path):
    """Migrate the schema under the library lock; returns the columns added.

    ``--upgrade-db`` is exempt from ``LIBRARY_JOB_ARGS`` because it runs the
    backfill steps as subprocesses that take this same lock -- a lock still held
    here would deadlock every one of them. But the ``ALTER TABLE``s below are
    library writes like any other: landing them inside a concurrent recompute's
    long transaction fails them and aborts the upgrade at step 0. So the lock is
    scoped to the migration alone and dropped before the chain starts.
    """
    before_columns = _get_photo_column_count(db_path)
    lock = _acquire_library_lock(args, LIBRARY_JOB_MAINTENANCE)
    try:
        with exit_on_database_problem(db_path, upgrade_space_needed_at(db_path)):
            init_database(db_path)
        return _get_photo_column_count(db_path) - before_columns
    finally:
        lock.release()


def _scan_writes_to_library(args):
    """False for a ``--dry-run`` preview, which saves nothing to the database.

    Taking the exclusive lock for it would refuse the preview whenever any job
    is running, and block a legitimate recompute for as long as the preview
    takes -- for a read-only sample of a handful of photos.
    """
    return not args.dry_run


def _record_outcome(lifecycle, status):
    """Close the job; an outcome that cannot be stored is a failure (exit 1)."""
    if not lifecycle.finish(status):
        logger.error('Scan job outcome could not be reliably recorded')
        raise SystemExit(ERROR_EXIT_CODE)


def _run_scan(args, resumed_run):
    """Track the complete pipeline while the caller holds LibraryLock."""
    from processing.scan_state import ScanJobLifecycle

    lifecycle = ScanJobLifecycle()
    try:
        completed = _run_scan_pipeline(args, resumed_run, lifecycle)
    except BaseException as exc:
        lifecycle.finish('interrupted' if isinstance(exc, KeyboardInterrupt) else 'failed')
        raise
    _record_outcome(lifecycle, 'completed' if completed else 'interrupted')
    return completed


def _clear_found_file_state(db_path, found_paths, dry_run):
    """A trashed or moved file found on disk again is an ordinary photo again.

    ``found_paths`` are the resolved paths of every file the scan walked; a dry
    run changes nothing.
    """
    if dry_run:
        return
    from db.file_state import clear as clear_file_state
    with get_connection(db_path, row_factory=False) as conn:
        if clear_file_state(conn, found_paths):
            conn.commit()


def _recorded_root(path):
    """The real path of a scan root, or the path as given when a dead share cannot be read."""
    try:
        return os.path.realpath(str(path))
    except OSError:
        return str(path)


def _interrupted_message(args):
    """The line for Ctrl+C during scoring: what is left, and which command does it.

    Every sentence has to be true for the command that was stopped, so it follows
    how ``_run_scan_pipeline`` builds the next worklist from the same options.
    """
    kept = "Interrupted: photos already saved are kept."
    if args.ai_edit or args.retry_plan:
        return kept
    if args.retry_failed:
        again = "Scan again with --retry-failed all: it tries every recorded failure again"
    elif args.force_since:
        again = ("Scan again with the same options: it takes the photos never scanned "
                 "or last scanned before the --force-since date")
    elif args.single_pass_name and args.force and args.resume:
        # A pass keeps the scanned_at of photos that have a row already, so --resume does those again.
        again = "Scan again with the same options: the pass skips only the photos this run added to the library"
    elif args.single_pass_name and args.force:
        again = "Scan again with the same options: the pass starts from the beginning"
    elif args.force and args.resume:
        again = "Scan again with --force --resume: it skips only the photos scored by this run, not those scored before it"
    elif args.force:
        again = "Scan again with --force --resume: it scores the photos that are left"
    else:
        again = "Scan again: it scores the photos that are left"
    return (f"{kept} The library-wide steps (bursts, sequences, tags, moments, junk, vectors) did not run. "
            f"{again}, then runs these steps.")


def _run_scan_pipeline(args, resumed_run, lifecycle):
    """Enumerate, score and post-process a scan, under the library lock.

    Extracted from ``main`` so the whole run -- the directory walk, the
    scoring loop AND the post-processing tail (bursts, tagging, moments,
    junk, the vec population) -- sits inside one held ``LibraryLock``.
    ``scan_run.finish('completed')`` fires before that tail, so a lock
    scoped to the scoring loop alone would leave those whole-library
    writers racing a ``--recompute-average``. A scan that saves nothing runs
    the tail alone when an earlier scan stopped before the end of it.

    ``main`` takes the lock before calling this, ahead of any directory
    enumeration, so a conflict costs nothing on a large library -- except for
    a ``--dry-run`` preview, which saves nothing and is run without it (see
    ``_scan_writes_to_library``).

    Returns True when the scan ran to completion (or found nothing new) and
    False when it was interrupted, so ``--auto-cull`` culls only a finished scan.
    """
    from processing.scan_state import viewer_job_id
    job_id = viewer_job_id()
    # Announce the first phase before the folders are listed and the heavy imports: a viewer
    # watching this scan otherwise shows no phase at all for as long as they take.
    from processing.progress import emit_progress
    emit_progress('gather', force=True)

    def report_progress(phase, *values, **options):
        lifecycle.progress(phase)
        emit_progress(phase, *values, **options)

    # The lock is already held here. Revalidate BEFORE the schema is prepared and
    # Facet is built, which may load heavy models.
    retry_plan = None
    if args.retry_plan:
        from processing.scan_retry import read_retry_manifest, retry_plan_paths, RetryPlanError
        try:
            retry_plan = read_retry_manifest(
                args.retry_plan, args.retry_plan_sha256, args.db, args.config,
            )
        except RetryPlanError as exc:
            logger.error('%s', exc)
            raise SystemExit(USAGE_EXIT_CODE) from exc

    from processing.scan_state import filter_unscanned_paths
    from processing.stage_timing import PhaseLedger
    from processing.watcher import read_deferred_watch_paths, read_watch_folders, report_unread_folders
    from config import ScoringConfig

    # Measurement only: where the wall a user waits for goes (see PhaseLedger).
    ledger = PhaseLedger.for_process()

    # Resolve the EFFECTIVE processing mode from config before building Facet.
    # `processing.mode: "single-pass"` in the JSON (with no --single-pass CLI flag)
    # drives the BatchProcessor path below, which needs the eager CLIP/tagger
    # models — so the scorer must NOT be built multi_pass=True (which leaves
    # model/preprocess None and TypeErrors per image). A specific --pass run
    # (single_pass_name) still uses the per-pass multi-pass loader.
    pre_config = ScoringConfig(args.config, validate=False)
    config_mode = pre_config.get_processing_settings().get('mode', 'auto')
    config_single_pass = config_mode == 'single-pass' and not args.single_pass_name
    single_pass = args.single_pass or config_single_pass

    config = ScoringConfig(args.config)
    init_database(args.db)
    _log_scan_db_destination(args.db)
    _warn_face_model_mismatch(args.db, config)

    def build_scorer():
        """Build the scorer, which loads PyTorch and the models' packages. A rescan that finds nothing to do never calls it."""
        nonlocal single_pass
        from plugins import init_global_plugin_manager
        from processing.scorer import Facet

        # A TOPIQ profile has no aesthetic head for single-pass to score with, so a
        # requested single-pass scan falls back to multi-pass. --pass NAME and
        # --dry-run are left alone: they never reach the scan loop's mode choice.
        if single_pass and not (args.single_pass_name or args.dry_run):
            single_pass = _resolve_single_pass(single_pass, pre_config.get_model_for_task('aesthetic'))

        # Full mode - initialize with GPU models for photo processing
        # Multi-pass mode skips eager loading of heavy GPU models (CLIP, SAMP-Net)
        # since multi-pass loads its own models per pass via ModelManager
        use_multi_pass = not (args.dry_run or single_pass)
        scorer = Facet(db_path=args.db, config=config, multi_pass=use_multi_pass)

        # Initialise plugin manager for scoring events
        init_global_plugin_manager(config=config.config)
        return scorer

    # Only a scan of whatever is new looks for edited photos too. A single pass would
    # refresh only its own columns of one, and the others name the photos to score.
    finds_edited = not (args.force or args.force_since or args.retry_failed
                        or args.single_pass_name)

    # 1. Gather files recursively from subfolders (or single files)
    unread, listings = [], {}
    if retry_plan is not None:
        all_files, dead_roots, sizes = retry_plan_paths(retry_plan), [], {}
        doubtful = {str(f) for f in all_files}  # no listing vouches for these
    else:
        all_files, dead_roots, doubtful, sizes = _gather_scan_files(
            args.photo_paths, config.get_scanning_settings(), with_sizes=finds_edited, folders=read_watch_folders(),
            unread=unread, listings=listings)

    # Some roots dead while others still hold the library: the scan proceeds,
    # but a warning that scrolls away is not enough for half a library.
    if dead_roots and len(dead_roots) < len(args.photo_paths):
        logger.error("Scan proceeds without %d missing/unreadable root(s): %s",
                     len(dead_roots), ', '.join(str(r) for r in dead_roots))
    report_unread_folders([*map(str, dead_roots), *unread])

    # Deduplicate (needed for case-insensitive filesystems like Windows).
    #
    # resolve() is a filesystem round-trip: measured against an SMB library of
    # 153,574 files, ~3.9 ms cold and ~2 ms warm per call, so 5 to 10 minutes when
    # every file is asked. A file the library already holds under exactly the
    # string the walk built is not asked: an earlier scan stored that string as
    # the file's resolved path, and the listing says it is still no link. Nor is a
    # RAW skipped for such a JPEG, which never gets a row of its own. That leaves
    # the new files, whose string becomes their key, and the doubtful ones.
    # New files must be asked because a listing can hide a link: Samba follows its
    # own and reports a plain file, then answers resolve() with the target. One
    # such case is accepted: a RAW that is a link only the server knows, added
    # beside a stored JPEG, is skipped as that JPEG's RAW, not taken for its target.
    # Every later caller takes the string from _resolved().
    _resolved_cache = {}

    def _resolved(path):
        """This path's resolved string, computed at most once per scan."""
        cached = _resolved_cache.get(path)
        if cached is None:
            cached = str(path.resolve())
            _resolved_cache[path] = cached
        return cached

    must_resolve = doubtful | filter_unscanned_paths(
        args.db, (s for s in map(str, all_files) if s not in doubtful))
    vouched_raws = _raws_beside_known_jpegs(all_files, must_resolve, doubtful)
    must_resolve -= vouched_raws
    deduplicated = {}
    for f in all_files:
        # Keyed on the resolved Path, not its string: Path equality is
        # case-insensitive on Windows, which is what makes this a dedup.
        try:
            resolved = f.resolve() if str(f) in must_resolve else f
        except RuntimeError as error:  # Python < 3.13: a link that leads back to itself
            logger.warning("Skipping a link that leads back to itself: %s (%s)", f, error)
            continue
        _resolved_cache[f] = str(resolved)
        deduplicated.setdefault(resolved, f)
    all_files = list(deduplicated.values())

    _clear_found_file_state(args.db, (_resolved(f) for f in all_files), args.dry_run)

    # --retry-failed: the worklist comes from scan_failures, not the dir walk
    if args.retry_failed:
        from processing.scan_state import get_failed_paths
        failed = [Path(p) for p in get_failed_paths(args.db, args.retry_failed)]
        all_files = [p for p in failed if p.exists()]
        missing = len(failed) - len(all_files)
        logger.info("Retrying %d failed files (%d no longer on disk)", len(all_files), missing)

    # Identify JPEGs to avoid double-processing if RAW+JPEG pairs exist. Pairing
    # is keyed on (resolved parent dir, stem) so a JPEG only suppresses a RAW that
    # sits beside it: an unrelated same-stem JPEG in another folder no longer hides
    # the RAW library-wide.
    jpeg_dir_stems = {
        _pair_key(f, _resolved(f)) for f in all_files if f.suffix.lower() in JPEG_LIKE_EXTENSIONS
    }

    def _raw_paired_with_jpeg(f):
        return f.suffix.lower() in RAW_EXTENSIONS and _pair_key(f, _resolved(f)) in jpeg_dir_stems

    from utils import (
        configure_raw_decode_profile,
        configure_raw_decoding,
        configure_hdr_pq_tonemap_profile,
    )
    _proc = config.get_processing_settings()
    configure_raw_decoding(
        concurrency=_proc.get('raw_decode_concurrency', 0),
        timeout_seconds=_proc.get('raw_decode_timeout_seconds', 120),
    )
    configure_raw_decode_profile(config.get_raw_decode_settings())
    configure_hdr_pq_tonemap_profile(config.get_hdr_pq_tonemap_settings())

    deferred_paths = read_deferred_watch_paths()
    if args.retry_failed or retry_plan is not None:
        unscanned = {_resolved(f) for f in all_files}
    elif args.force_since:
        from processing.scan_state import filter_paths_scanned_before
        unscanned = filter_paths_scanned_before(
            args.db, (_resolved(f) for f in all_files), args.force_since,
        )
    elif args.force:
        unscanned = {_resolved(f) for f in all_files}
        if args.resume and resumed_run:
            from processing.scan_state import filter_paths_scanned_since
            unscanned = filter_paths_scanned_since(
                args.db, unscanned, resumed_run['started_at'],
                config.version_hash,
            )
    else:
        unscanned = filter_unscanned_paths(args.db, (_resolved(f) for f in all_files))
        if sizes:
            from processing.edited_photos import edited_photos
            unscanned |= edited_photos(args.db, {
                _resolved(f): sizes[str(f)] for f in all_files
                if str(f) in sizes and _resolved(f) not in deferred_paths and not _raw_paired_with_jpeg(f)
            }, args.dry_run)

    # A RAW scanned before its JPEG was there has a row of its own, which --force and --force-since score again.
    raw_paired_resolved = {_resolved(f) for f in all_files if _raw_paired_with_jpeg(f)}
    raw_paired_unscanned = filter_unscanned_paths(args.db, raw_paired_resolved)
    skipped_raws = raw_paired_unscanned if args.force or args.force_since else raw_paired_resolved

    # Filter the list to only include new, edited or un-scanned files
    todo_list = [f for f in all_files if _resolved(f) in unscanned
                 and _resolved(f) not in deferred_paths and _resolved(f) not in skipped_raws]
    # A RAW kept above for its JPEG but scanned after all, for example because
    # --retry-failed names it: its string becomes a key, so ask as for any new file.
    for f in todo_list:
        if _resolved(f) in vouched_raws:
            _resolved_cache[f] = str(f.resolve())
    # The pipelines resolve each path again (EXIF lookup, chunk lookups, override
    # lookup, result dict); hand them the answers the walk above already paid for.
    from utils.path_cache import cached_resolve, seed_resolved
    todo_paths = [str(f) for f in todo_list]
    seed_resolved({p: _resolved(f) for p, f in zip(todo_paths, todo_list)})
    raw_paired_skipped = len(skipped_raws)

    # A RAW suppressed above by a newly-collected HEIF/JPEG sibling may already have
    # its own row from a scan run before that sibling extension was scannable (e.g.
    # .hif added to SCANNABLE_IMAGE_EXTENSIONS on an existing Canon RAW+HDR library).
    # That row is never deleted here -- it may carry ratings, tags or faces the user
    # set by hand -- so warn instead of silently leaving the library double-counted.
    if raw_paired_resolved:
        raw_paired_already_rowed = len(raw_paired_resolved) - len(raw_paired_unscanned)
        if raw_paired_already_rowed:
            logger.warning(
                "%d photo(s) are now stored twice, once as the RAW and once as the "
                "HEIF/JPEG beside it -- this library was scanned before that HEIF/JPEG "
                "extension was scannable, so the RAW's row from that earlier scan was "
                "never removed. It is left in place deliberately, since it may carry "
                "ratings, tags or faces you set by hand. To clean it up, delete the "
                "superseded RAW file(s) yourself, then run "
                "'python database.py --cleanup-missing-photos --purge' to remove their now-"
                "missing rows (cascades to faces, album memberships and the vector index).",
                raw_paired_already_rowed,
            )

    raw_companions = _record_scan_raw_companions(all_files, _resolved, args, listings)

    logger.info("Found %d total, processing %d new or edited files.", len(all_files), len(todo_list))

    # Every root gone is not "nothing new": the library was never seen. A
    # non-zero exit is what cron, wrapper scripts and --watch need to tell
    # a dead mount from a clean, empty run.
    # --retry-failed still walks the roots, but its worklist comes from
    # scan_failures, so dead roots must not turn it into a failure.
    if not todo_list and dead_roots and len(dead_roots) == len(args.photo_paths) and not args.retry_failed:
        logger.error(
            "Scan did not run: all %d scan root(s) are missing or unreadable: %s. "
            "If these live on a network mount, check that it is mounted.",
            len(dead_roots), ', '.join(str(r) for r in dead_roots))
        raise SystemExit(SCAN_DID_NOT_RUN_EXIT_CODE)

    from processing.scan_state import ScanRun, scan_in_progress
    recorded_args = {
        'directories': [_recorded_root(p) for p in args.photo_paths], 'force': args.force,
    }
    if retry_plan is not None:
        recorded_args.update(retry_of=retry_plan['run_id'], finalization=retry_plan['finalization'])
    elif args.ai_edit:
        recorded_args['finalization'] = 'skip_library_passes'

    if not todo_list:
        logger.info("No new files to process.")
        if not _finish_earlier_scan(args, build_scorer, lifecycle, recorded_args, ledger, report_progress):
            emit_progress('done', extra={'saved': 0}, force=True)
        return True

    scorer = build_scorer()
    scorer.raw_companion_hints = raw_companions

    # Dry-run mode - score sample photos without saving to database
    if args.dry_run:
        from processing.scorer import process_single_photo
        sample_count = min(args.dry_run_count, len(todo_list))
        sample_files = todo_list[:sample_count]
        logger.info("=" * 80)
        logger.info("DRY RUN MODE - Scoring %d sample photos (not saving to database)", sample_count)
        logger.info("=" * 80)

        # Resolve the face analyzer / commercial aesthetic scorer once, so a
        # startup refusal aborts here rather than failing every sample.
        scorer.preflight_models()

        results = []
        for i, photo_path in enumerate(sample_files, 1):
            logger.info("[%d/%d] Processing %s...", i, sample_count, photo_path.name)
            try:
                result, _ = process_single_photo(photo_path, scorer)
                if result:
                    results.append({
                        'filename': photo_path.name,
                        'category': result.get('category', 'unknown'),
                        'aesthetic': result.get('aesthetic', 0),
                        'comp_score': result.get('comp_score', 0),
                        'aggregate': result.get('aggregate', 0),
                        'face_quality': result.get('face_quality', 0),
                    })
                    logger.info("OK (aggregate: %.2f)", result.get('aggregate', 0))
                else:
                    logger.warning("FAILED")
            except Exception as e:
                licensing.reraise_if_refused()
                logger.error("ERROR: %s", e)

        # Print results table and exit non-zero if every sample failed (issue #15).
        exit(_report_dry_run(results, sample_count))

    # Pre-scan free-space guard: refuse to start if the volume can't hold the
    # thumbnails + embeddings this scan will write into the single-file DB.
    _proc_cfg = scorer.config.config.get('processing', {})
    bytes_per_photo = _proc_cfg.get('bytes_per_photo_estimate', 250 * 1024)
    safety_margin = _proc_cfg.get('disk_safety_margin', 1.2)
    _ok_space, _free, _required = check_disk_space(
        scorer.db_path, len(todo_list) * bytes_per_photo, margin=safety_margin)
    if not _ok_space and not args.force_low_space:
        logger.error(
            "Not enough free space for this scan: ~%.1f GB needed for %d photos, "
            "only %.1f GB free on %s.",
            _required / 1e9, len(todo_list), _free / 1e9,
            os.path.dirname(os.path.abspath(scorer.db_path)) or '.',
        )
        logger.error("Free up space or re-run with --force-low-space to override.")
        exit(ERROR_EXIT_CODE)

    # 2. Main Processing Loop
    # Concurrency guard: a run with a fresh heartbeat looks genuinely live.
    # Resuming on top of it would double-process, so refuse; a fresh scan only
    # warns (ScanRun.start always inserts a new row, never adopting the live id).
    stale_seconds = scan_stale_seconds(scorer.config.config)
    if scan_in_progress(args.db, stale_seconds):
        if args.resume:
            logger.error("A scan appears to be running (fresh heartbeat). Resume after it "
                         "finishes, or wait %ds for its heartbeat to go stale.", stale_seconds)
            exit(ERROR_EXIT_CODE)
        logger.warning("A scan appears to be running concurrently; starting a separate run.")

    route, scan_mode = _scan_route(args, single_pass)
    scan_run = ScanRun.start(
        args.db, scan_mode,
        recorded_args,
        len(todo_list),
        job_id=job_id,
    )
    lifecycle.attach(scan_run)
    _scan_t0 = time.time()

    def _on_photo_error(path, stage, error):
        # Under the path the photo is saved with: a linked folder is walked under another one.
        scan_run.record_failure(cached_resolve(path), stage, error)

    def _on_scan_progress(processed, total):
        scan_run.update_progress(processed)
        elapsed = time.time() - _scan_t0
        eta = (total - processed) * elapsed / processed if processed else None
        _scan_done[0] = processed
        # Forced: a chunk save lands right after the forced 'save' step, so the
        # throttle would drop the one event that advances the photo count.
        report_progress('scoring', processed, total, eta_seconds=eta, force=True)

    _scan_done = [0]

    def _on_scan_step(step, detail, fraction):
        # Between chunk saves: which step is running, and how far the whole scan is.
        elapsed = time.time() - _scan_t0
        eta = elapsed * (1 - fraction) / fraction if fraction >= 0.1 else None
        report_progress('scoring', _scan_done[0], len(todo_list), eta_seconds=eta, force=True,
                        extra={'step': step, 'detail': detail, 'fraction': round(fraction, 3)})

    from utils import fast_load
    ledger.begin('scoring', group='scoring')
    report_progress('scoring', 0, len(todo_list), force=True)
    processor = None
    calibration_saved = 0
    calibration_unprocessed = []
    try:
        # Check for single-pass mode or specific pass
        if route == 'pass':
            # Run specific pass only
            from processing.multi_pass import run_single_pass
            from models.model_manager import ModelManager

            model_manager = ModelManager(scorer.config)
            processed = run_single_pass(todo_paths, args.single_pass_name, scorer, model_manager)
            if processed == 0:
                # A pass the commercial policy refuses did nothing: say so in the
                # exit code. Default mode keeps its shipped behaviour (the pass logs
                # its own error, e.g. `--pass tags` on a CLIP-similarity profile,
                # and the scan still finishes as completed with exit 0).
                if licensing.is_commercial():
                    logger.error("Pass '%s' processed no photos.", args.single_pass_name)
                    scan_run.finish('failed')
                    exit(ERROR_EXIT_CODE)
            logger.info("Processed %d photos with %s pass", processed, args.single_pass_name)

        elif route == 'single-tuned':
            # Force single-pass mode (old --batch behavior - all models loaded at once)
            from processing.batch_processor import BatchProcessor
            from config import recalculate_batch_settings

            proc_settings = scorer.config.get_processing_settings()
            auto_tuning = proc_settings.get('auto_tuning', {})
            tuning_interval = auto_tuning.get('tuning_interval_images', 50)

            # Start with config defaults
            current_settings = {
                'batch_size': proc_settings.get('gpu_batch_size', 16),
                'num_workers': proc_settings.get('num_workers', 4),
                'auto_tuning': auto_tuning,
            }

            tuning_enabled = auto_tuning.get('enabled', True)

            logger.info("Single-pass mode: %d batch, %d workers",
                        current_settings['batch_size'], current_settings['num_workers'])

            processor = BatchProcessor(
                scorer,
                batch_size=current_settings['batch_size'],
                num_workers=current_settings['num_workers'],
                config=scorer.config.config,
                on_error=_on_photo_error,
                on_progress=_on_scan_progress,
            )

            calibration_done = [False]

            def calibration_callback(metrics):
                if calibration_done[0]:
                    return False
                old_workers = current_settings['num_workers']
                new_settings = recalculate_batch_settings(metrics, current_settings)
                current_settings.update(new_settings)
                calibration_done[0] = True
                if current_settings['num_workers'] != old_workers:
                    logger.info("  Calibrated: %d workers", current_settings['num_workers'])
                    return True
                return False

            def tuning_callback(metrics):
                old_batch_size = current_settings['batch_size']
                new_settings = recalculate_batch_settings(metrics, current_settings)
                current_settings.update(new_settings)
                if current_settings['batch_size'] != old_batch_size:
                    processor.batch_size = current_settings['batch_size']

            remaining_paths = processor.process_stream(
                iter(todo_paths), len(todo_paths),
                tuning_callback=tuning_callback if tuning_enabled else None,
                tuning_interval=tuning_interval,
                calibration_callback=calibration_callback if tuning_enabled else None
            )

            if remaining_paths:
                calibration_saved = _photos_saved(processor)
                # The calibration processor is replaced below: keep what its GPU
                # thread never reached, or that tail is neither scored nor recorded.
                calibration_unprocessed = list(processor.metrics.get('unprocessed_paths', []))
                processor = BatchProcessor(
                    scorer,
                    batch_size=current_settings['batch_size'],
                    num_workers=current_settings['num_workers'],
                    prefetch_multiplier=current_settings.get('prefetch_queue_multiplier', 2),
                    config=scorer.config.config,
                    on_error=_on_photo_error,
                    on_progress=_on_scan_progress,
                )
                processor.process_stream(
                    iter(remaining_paths), len(remaining_paths),
                    tuning_callback=tuning_callback if tuning_enabled else None,
                    tuning_interval=tuning_interval,
                    calibration_callback=None
                )

        else:
            # Default: Multi-pass processing (auto VRAM detection, sequential model loading)
            from processing.multi_pass import ChunkedMultiPassProcessor
            from models.model_manager import ModelManager

            model_manager = ModelManager(scorer.config)

            # `processing.mode: single-pass` from config, after the TOPIQ-profile fallback
            proc_settings = scorer.config.get_processing_settings()

            if route == 'multi':
                from processing.interim_grouping import InterimGrouping
                interim_grouping = InterimGrouping(scorer.db_path, scorer.config.config_path)

                def _on_chunk_saved(processed, total):
                    _on_scan_progress(processed, total)
                    if 'finalization' not in recorded_args:  # else this run leaves out the library-wide steps
                        interim_grouping.after_chunk(processed, total)

                processor = ChunkedMultiPassProcessor(
                    scorer, model_manager, scorer.config.config,
                    on_error=_on_photo_error,
                    on_progress=_on_chunk_saved,
                )
                # The moment and junk steps below encode text prompts. Hand them this
                # manager with their text encoder still in its RAM cache (open_clip's
                # CLIP), instead of the scorer's own idle one, which rebuilt the model
                # from disk. SigLIP's text tower is not in a scan: they load it.
                processor.keep_cached_after_scan = (model_manager.text_encoder_name,)
                fast_load.prefer_local_hub = True
                processor.on_step = _on_scan_step
                scorer.model_manager = model_manager
                processor.process_directory(todo_paths)
            else:
                # Force single-pass mode
                from processing.batch_processor import BatchProcessor

                processor = BatchProcessor(
                    scorer,
                    batch_size=proc_settings.get('gpu_batch_size', 16),
                    num_workers=proc_settings.get('num_workers', 4),
                    config=scorer.config.config,
                    on_error=_on_photo_error,
                    on_progress=_on_scan_progress,
                )
                processor.process_files(todo_paths)

    except KeyboardInterrupt:
        logger.info(_interrupted_message(args))
        scorer.commit()
        scan_run.finish('interrupted')
        return False
    except Exception:
        scan_run.finish('failed')
        raise
    else:
        saved_nothing = route != 'pass' and _photos_saved(processor) + calibration_saved == 0
        # The GPU thread dying mid-chunk is not a completed scan: everything it
        # never reached was neither scored nor recorded as a failure, and a
        # 'completed' mark would hide the gap from --resume and --retry-failed.
        metrics = getattr(processor, 'metrics', None) or {}
        unprocessed = calibration_unprocessed + list(metrics.get('unprocessed_paths', []))
        gpu_died = bool(calibration_unprocessed) or bool(metrics.get('gpu_thread_died'))
        if gpu_died:
            for path in unprocessed:
                _on_photo_error(path, 'gpu_thread', 'GPU thread exited before this photo was scored')
        recorded = scan_run.finish('failed' if (saved_nothing or gpu_died) else 'completed')
        if not recorded:
            scorer.commit()
            logger.error('Scan bookkeeping could not be saved. Existing failure records '
                         'were retained; inspect the library before creating a new preview.')
            raise SystemExit(ERROR_EXIT_CODE)
        if saved_nothing and not gpu_died:
            logger.error("Scan failed: saved 0 of %d photos (see the model load and pass "
                         "errors above, or `--retry-failed` after fixing them).", len(todo_list))
        elif retry_plan is not None:
            # Clear only this confirmed source run's old records. finish() has cleared
            # those of the photos saved now; a photo that failed again keeps its others.
            retried = {_resolved(f) for f in todo_list}
            with get_connection(scorer.db_path) as conn:
                conn.executemany(
                    'DELETE FROM scan_failures WHERE path = ? AND scan_run_id = ?',
                    [(item['recorded_path'], retry_plan['run_id']) for item in retry_plan['files']
                     if item['omission'] is None and item['path'] in retried],
                )
                conn.commit()
        elif args.retry_failed and todo_list:
            retried_paths = [_resolved(f) for f in todo_list]
            with get_connection(scorer.db_path) as conn:
                conn.executemany(
                    "DELETE FROM scan_failures WHERE path = ? AND scan_run_id != ?",
                    [(p, scan_run.run_id) for p in retried_paths],
                )
                conn.commit()
        if gpu_died:
            # After the retry cleanup, not before: the photos this retry did save
            # before the thread died must still drop their old failure records.
            logger.error(
                "Scan failed: the GPU thread exited before %d of %d photos were scored; "
                "the run is recorded as failed -- re-run with `--retry-failed` to finish them.",
                len(unprocessed), len(todo_list))
            exit(ERROR_EXIT_CODE)
    finally:
        fast_load.prefer_local_hub = False
        ledger.end('scoring')

    if saved_nothing:
        # A photo that fails every time is new to every scan: without this, the
        # library-wide steps an earlier scan left undone would never run.
        if _finish_earlier_scan(args, lambda: scorer, lifecycle, recorded_args, ledger, report_progress):
            _record_outcome(lifecycle, 'completed')
            lifecycle.attach(None)  # The exit code below is this scan's, not the outcome of the steps.
        exit(SAVED_NOTHING_EXIT_CODE)

    # 3. Finalization
    ledger.begin('finalize')
    scorer.commit()
    ledger.end('finalize')

    saved = _photos_saved(processor) + calibration_saved if processor is not None else None
    done_extra = None if saved is None else {'saved': saved}

    if retry_plan is not None:
        report_progress('done', force=True, extra=done_extra)
        logger.info('Captured retry ended. Library-wide burst, sequence, tagging, '
                    'moment, junk and vector finalization were not run.')
        return True

    return _run_library_steps(args, scorer, todo_list, raw_paired_skipped, ledger, report_progress, done_extra)


def _finish_earlier_scan(args, build_scorer, lifecycle, recorded_args, ledger, report_progress):
    """Run the library-wide steps an earlier scan left undone; True when they ran.

    For a scan that has nothing of its own to finish: no new files, or none it could save.
    The steps get their own ``post-scan`` row, which ``lifecycle`` then follows.
    ``build_scorer()`` returns the scorer they need; it is called only when they run, and
    before that row exists: a scorer that fails to load is no attempt at the steps.
    """
    from processing.scan_state import POST_SCAN_MODE, ScanRun, unfinished_post_scan_run, viewer_job_id
    if args.dry_run or 'finalization' in recorded_args:
        return False
    current = lifecycle.run  # The scan that saved nothing; None without new files.
    unfinished = unfinished_post_scan_run(args.db, current and current.run_id)
    if not unfinished:
        return False
    if (unfinished['mode'] == POST_SCAN_MODE and unfinished['job_status'] != 'interrupted'
            and not args.resume):
        # One automatic attempt per unfinished scan: a step that fails every time
        # must not fail every rescan (--watch gives up after three in a row).
        logger.warning(
            "The library-wide steps of an earlier scan are still not finished: run #%d tried again "
            "and stopped in '%s'. Fix the cause shown in its log, then run this once: "
            "facet.py <folders> --resume. A scan that saves new photos also runs them.",
            unfinished['id'], unfinished['job_phase'])
        return False
    logger.info("Scan run #%d stopped in '%s' before its library-wide steps were done; running them now.",
                unfinished['id'], unfinished['job_phase'])
    scorer = build_scorer()
    if current:
        lifecycle.finish('failed')
    # The viewer looks a job up by its id, so only one row may carry it.
    scan_run = ScanRun.start(args.db, POST_SCAN_MODE, recorded_args, 0, job_id=None if current else viewer_job_id())
    lifecycle.attach(scan_run)
    scan_run.finish('completed')
    return _run_library_steps(args, scorer, [], 0, ledger, report_progress, None if current else {'saved': 0})


def _run_library_steps(args, scorer, todo_list, raw_paired_skipped, ledger, report_progress, done_extra):
    """The steps after scoring, over the whole library; ``todo_list`` is what this run scored.

    It is empty when the run only finishes the steps an earlier scan left undone.
    """
    from processing.scorer import process_bursts

    # 3b. Caption newly scanned AI edits: the original's caption plus "AI: <note>".
    from db.ai_edits import apply_ai_edit_captions, join_ai_edits_to_original_sets
    with sqlite3.connect(scorer.db_path) as conn:
        if apply_ai_edit_captions(conn):
            conn.commit()

    # An AI-edit import scans only its new file: put it in its original's burst and stop
    # here, instead of re-running the library-wide passes below for one photo. A photo an
    # add-on made from others is scanned the same way, and stands alone.
    if args.ai_edit:
        # The scanned files, resolved the way the scan stored them: a relative argument or a
        # folder would otherwise match no edit_path and place nothing.
        from db.made_from import made_photo_paths
        from utils.path_cache import cached_resolve
        scanned = [cached_resolve(f) for f in todo_list]
        with sqlite3.connect(scorer.db_path) as conn:
            placed = join_ai_edits_to_original_sets(conn, scanned)
            made = len(made_photo_paths(conn).intersection(scanned))
            conn.commit()
        logger.info("Placed %d AI edit(s) in their original's burst and %d photo(s) made from others on their own.",
                    placed, made)
        if placed + made < len(scanned):
            logger.warning("%d scanned file(s) were not put in a burst: not a recorded AI edit, or "
                           "the edit or its original is missing or has no phash.", len(scanned) - placed - made)
        _log_scan_db_destination(scorer.db_path)
        report_progress('done', force=True, extra=done_extra)
        logger.info("All tasks complete.")
        return True

    # 4. Process bursts
    # Note: Run --cluster-faces-incremental separately if person_ids are needed for grouping
    ledger.begin('bursts')
    report_progress('bursts', force=True)
    process_bursts(scorer.db_path, scorer.config.config_path)
    ledger.end('bursts')

    # 5. Name the deliberate multi-exposure sets burst grouping just swallowed,
    # and move each group's lead onto its base exposure. Must follow the bursts
    # step: it is that grouping it corrects.
    ledger.begin('sequences')
    report_progress('sequences', force=True)
    detect_all_sequences(scorer.db_path, scorer.config.config_path, incremental=True)

    # 5b. Opt-in global near-duplicate detection
    _maybe_detect_duplicates(scorer)
    ledger.end('sequences')

    # 6. Auto-tag photos using stored CLIP/SigLIP embeddings
    ledger.begin('tagging')
    report_progress('tagging', force=True)
    from tag_existing import run_tagging, resolve_scan_tagger, count_untagged, tagging_enabled

    # Decide BEFORE resolve_scan_tagger: it loads the profile's embedding model,
    # which is wasted when tagging is disabled or no photo is pending. The
    # pending count uses the exact predicate the tagging query uses.
    if not tagging_enabled(scorer.config):
        logger.info("Tagging is disabled; skipping the post-scan tagging step.")
    elif count_untagged(scorer.db_path) == 0:
        logger.info("No new tags assigned (all photos already tagged, or none cleared the similarity threshold).")
    else:
        # In multi-pass mode the embedding model is loaded per-pass and released,
        # so resolve_scan_tagger reloads the profile's model to encode the tag
        # vocabulary (building a tagger from scorer.model is None yields no tags).
        tagger = resolve_scan_tagger(scorer)

        tagged = run_tagging(scorer.db_path, tagger, scorer.config)
        if tagged:
            logger.info("Tagged %d photos with missing tags.", tagged)
        elif tagged == 0:
            logger.info("No new tags assigned (all photos already tagged, or none cleared the similarity threshold).")
    ledger.end('tagging')

    # 7. Narrative moments — cheap (cosine over the embeddings just computed),
    # so label newly-scanned photos automatically. Reuses the scorer's
    # RAM-cached embedding model; no-ops when narrative_moments is disabled.
    if scorer.config.get_narrative_moments_config().get('enabled', False):
        ledger.begin('moments')
        report_progress('moments', force=True)
        try:
            result = run_moment_detection(
                scorer.db_path, scorer.config,
                model_manager=getattr(scorer, 'model_manager', None), only_missing=True,
            )
            if result.get('labeled'):
                logger.info("Labeled %d new photos with narrative moments.", result['labeled'])
        except Exception:
            logger.warning("Narrative-moment detection failed (non-fatal)", exc_info=True)
        ledger.end('moments')

    # 8. Junk sweep — cheap cosine over the same embeddings, so flag non-photo
    # junk (screenshots/documents/receipts/memes/slides) on newly-scanned
    # photos automatically. No-ops when junk_sweep is disabled.
    if scorer.config.get_junk_sweep_config().get('enabled', False):
        ledger.begin('junk')
        report_progress('junk', force=True)
        try:
            result = run_junk_detection(
                scorer.db_path, scorer.config,
                model_manager=getattr(scorer, 'model_manager', None), only_missing=True,
            )
            if result.get('junk_count'):
                logger.info("Flagged %d new photos as junk.", result['junk_count'])
        except Exception:
            logger.warning("Junk detection failed (non-fatal)", exc_info=True)
        ledger.end('junk')

    ledger.begin('summary')
    _print_scan_summary(scorer.db_path, todo_list, raw_paired_skipped)
    ledger.end('summary')

    # Auto-populate sqlite-vec table so semantic search is fast on first viewer
    # load after a scan. Idempotent: skips when already up-to-date, no-ops when
    # sqlite-vec isn't installed.
    ledger.begin('vec')
    report_progress('vec', force=True)
    try:
        from db.vec import populate_vec_table
        populate_vec_table(scorer.db_path)
    except Exception:
        logger.warning("Auto-populate of photos_vec failed (non-fatal)", exc_info=True)
    ledger.end('vec')

    _log_scan_db_destination(scorer.db_path)
    report_progress('done', force=True, extra=done_extra)
    logger.info("All tasks complete.")
    logger.info(ledger.summary_line())
    return True


def _paths_overlap(target, root):
    """True when ``target`` equals, lies inside, or contains ``root`` (both real paths)."""
    return (target == root
            or target.startswith(root.rstrip(os.sep) + os.sep)
            or root.startswith(target.rstrip(os.sep) + os.sep))


_NOTHING_COPIED_HINT = (
    "Nothing could be copied: none of the %d keepers resolved to a file "
    "inside an allowed scan directory. Add the library directory to "
    "users.*.directories (multi-user) or viewer.scan_directories.")


def _recorded_scan_roots(conn):
    """Every directory a past scan was pointed at, from ``scan_runs.args_json``.

    A library scanned from ``/lib`` holds photos in ``/lib/2024``, so a scoped
    run's own scope entries would let a target of ``/lib/keepers`` through.
    """
    roots = []
    for (args_json,) in conn.execute("SELECT args_json FROM scan_runs").fetchall():
        try:
            directories = json.loads(args_json or '{}').get('directories', [])
        except (json.JSONDecodeError, AttributeError):
            continue
        roots += [d for d in directories if isinstance(d, str)]
    return roots


def _refuse_overlapping_copy_target(target, roots):
    """Exit 1 when the keeper folder would sit in, or hold, the library.

    A target inside a scanned directory would be ingested as new photos by the
    next scan; one containing it would make the copy recurse into itself.
    """
    if os.path.exists(target) and not os.path.isdir(target):
        logger.error("--copy-keepers target exists and is not a directory: %s", target)
        exit(ERROR_EXIT_CODE)
    for root in roots:
        if _paths_overlap(target, os.path.realpath(root)):
            logger.error(
                "--copy-keepers target %s overlaps the library path %s; choose a folder "
                "outside every scanned directory.", target, root)
            exit(ERROR_EXIT_CODE)


def _run_auto_cull_cli(args, scope_paths, lock_held):
    """Headless auto-cull: ``facet.py --auto-cull`` (dry run unless ``--apply``).

    Rejects go through the same code as ``POST /api/culling/auto``; keepers are
    then COPIED to ``--copy-keepers`` (originals are never moved or deleted).
    ``scope_paths`` is the list of directories/files to confine to, or ``None``
    / empty for the whole library. ``lock_held`` is True in scan-then-cull,
    where the scan lock already covers this run.

    Exit codes: 0 success, 1 precondition/config/sqlite failure, 3 the cull
    succeeded but the copy step had errors or copied nothing.
    """
    import sqlite3
    apply = args.apply
    if not os.path.exists(args.db):
        logger.error("Database not found: %s", args.db)
        exit(ERROR_EXIT_CODE)
    multi_user = has_accounts(ScoringConfig(args.config, validate=False).config)
    if multi_user and not args.user:
        logger.error("Multi-user install: --auto-cull requires --user NAME to know whose "
                     "rejections to write.")
        exit(ERROR_EXIT_CODE)
    cli_user = None
    if multi_user:
        _config_path, cli_user = _resolve_trainer_cli_context(args)
    elif args.user:
        logger.warning("--user is ignored on a single-user install.")
    try:
        from fastapi import HTTPException
        from api import config as api_config
        from api.auth import VIEWER_PASSWORD_KEY, _is_open_install
        from api.db_helpers import build_path_scope
        from api.path_validation import map_disk_path
        from api.related_files import sidecar_owners
        from api.routers.burst_culling import (
            _get_auto_cull_config, list_keeper_paths, list_rejected_paths,
            reject_standalone_below, run_auto_cull,
        )
        from api.routers.export import _copy_files_into, _resolve_cull_files
        api_multi_user = api_config.is_multi_user_enabled()
    except (RuntimeError, ImportError) as ex:
        logger.error("Cannot load the API layer that --auto-cull shares with the viewer: %s", ex)
        exit(ERROR_EXIT_CODE)
    if api_multi_user != multi_user:
        logger.error(
            "--config and the server config disagree about multi-user mode; --auto-cull "
            "reads its cull rules and users from the server config (FACET_CONFIG or the "
            "install-root scoring_config.json). Point both at the same file.")
        exit(ERROR_EXIT_CODE)
    # A single-user install has no user ids, so use the viewer's own sentinels for
    # a logged-in session: with a truthy id the visibility clause is '1=1'. None
    # would resolve to "see nothing" behind a viewer password.
    if multi_user:
        user_id = cli_user
    else:
        user_id = '_anonymous' if _is_open_install(VIEWER_PASSWORD_KEY) else '_legacy'
    try:
        scope = build_path_scope(scope_paths)
    except ValueError as ex:
        logger.error("%s", ex)
        exit(ERROR_EXIT_CODE)
    scope_label = 'all' if scope is None else ','.join(scope.roots)
    strictness = args.cull_strictness
    if strictness is None:
        strictness = _get_auto_cull_config()['default_strictness']
    min_score = args.cull_min_score
    lock = None
    if apply and not lock_held:
        # Lock before the schema step: init_database ALTERs the library.
        lock = _acquire_library_lock(args, LIBRARY_JOB_MAINTENANCE)
    try:
        if apply:
            init_database(args.db)
            connection = get_connection(args.db)
        else:
            # A preview must not switch journal mode or migrate a released schema.
            connection = closing(sqlite3.connect(read_only_uri(args.db), uri=True))
        with connection as conn:
            if not apply:
                from db.connection import load_sqlite_vec
                conn.row_factory = sqlite3.Row
                load_sqlite_vec(conn)
            try:
                target = None
                if args.copy_keepers:
                    target = os.path.realpath(args.copy_keepers)
                    roots = _recorded_scan_roots(conn)
                    roots += api_config.get_all_scan_directories()
                    if scope is not None:
                        roots += scope.roots
                    else:
                        roots += {os.path.dirname(map_disk_path(p))
                                  for p in list_keeper_paths(conn, user_id, None)}
                    _refuse_overlapping_copy_target(target, roots)
                result = run_auto_cull(
                    conn, args.db, user_id, group_by=args.cull_group_by,
                    strictness=strictness, min_keep=args.cull_min_keep,
                    trim_brackets=args.cull_trim_brackets, dry_run=not apply,
                    path_scope=scope, use_cache=False,
                    membership_groups=min_score is not None,
                    decision_policy='replace' if args.cull_reconsider_existing else 'preserve',
                )
                standalone = []
                if min_score is not None:
                    standalone = reject_standalone_below(
                        conn, user_id, scope, min_score,
                        result.collected | result.decided, dry_run=not apply)
                if apply:
                    conn.execute("DELETE FROM stats_cache WHERE key LIKE 'scenes_%'")
                    conn.execute("DELETE FROM stats_cache WHERE key LIKE 'similarity_groups_%'")
                    conn.commit()
                if not apply:
                    print("DRY RUN - nothing written. Re-run with --apply to write.")
                print(f"scope={scope_label}  group_by={args.cull_group_by}  strictness={strictness}  "
                      f"min_keep={args.cull_min_keep}  "
                      f"min_score={'off' if min_score is None else min_score}")
                verb = 'rejected_' if apply else 'would_reject_'
                print(f"groups={result.processed}  kept={result.kept}  "
                      f"{verb}by_groups={result.rejected}  {verb}by_score={len(standalone)}  "
                      f"spanning_skipped={result.spanning_skipped}")
                print(f"decision_policy={'reconsider' if args.cull_reconsider_existing else 'preserve'}  "
                      f"existing_choices={result.existing_labels_count}  "
                      f"preserved_choices={result.preserved_labels_count}  "
                      f"revision_guard={'available' if result.decision_guard_available else 'unavailable'}")
                if target is None:
                    return
                rejected_now = set(result.reject_paths) | set(standalone)
                keepers = list_keeper_paths(
                    conn, user_id, scope, exclude_paths=() if apply else rejected_now)
                items, skipped = _resolve_cull_files(keepers, include_companions=True)
                # A rejected photo's own files must never ride along as a keeper's
                # companion (a same-stem RAW that is a row of its own, and that RAW's sidecars).
                rejected_disk = {
                    os.path.realpath(map_disk_path(p))
                    for p in list_rejected_paths(conn, user_id, None) | rejected_now}
                files = list(dict.fromkeys(
                    f for _, fs in items
                    for i, f in enumerate(fs)
                    if i == 0 or rejected_disk.isdisjoint(map(os.path.realpath, (f, *sidecar_owners(f))))))
                if not apply:
                    print(f"keepers={len(keepers)}  would_copy={len(files)}  skipped={len(skipped)}")
                    if skipped and not items:
                        logger.error(_NOTHING_COPIED_HINT, len(skipped))
                        exit(COPY_KEEPERS_FAILED_EXIT_CODE)
                    return
                copied, errors, already_present = _copy_files_into(
                    files, target, skip_identical=True)
                print(f"keepers={len(keepers)}  copied={copied}  "
                      f"already_present={already_present}  skipped={len(skipped)}  errors={errors}")
                if copied == 0 and skipped and already_present == 0:
                    logger.error(_NOTHING_COPIED_HINT, len(skipped))
                    exit(COPY_KEEPERS_FAILED_EXIT_CODE)
                if errors:
                    exit(COPY_KEEPERS_FAILED_EXIT_CODE)
            except sqlite3.OperationalError as ex:
                conn.rollback()
                if apply:
                    logger.error("Auto-cull failed: %s", ex)
                else:
                    logger.error("Auto-cull failed: %s (if the schema is out of date, run "
                                 "'python database.py')", ex)
                exit(ERROR_EXIT_CODE)
            except sqlite3.Error as ex:
                conn.rollback()
                logger.error("Auto-cull failed: %s", ex)
                exit(ERROR_EXIT_CODE)
            except HTTPException as ex:
                logger.error("Auto-cull failed: %s", ex.detail)
                exit(ERROR_EXIT_CODE)
    finally:
        if lock is not None:
            lock.release()


def _retag_photos_from_disk(conn, tagger, photos, batch_size, max_tags, desc, sorter=None):
    """Re-tag photo rows in batches from their full-resolution files.

    ``sorter`` (a ``models.tagger.VisionTagSorter``) sorts the tags of each photo by its
    stored vector; without one they stay in the order the vision model wrote them.
    A file that fails to load is skipped with a warning. Each batch's tags are
    written and committed before the next one loads, so an interrupted run keeps
    what it finished. Returns the number of photos whose tags were written.
    """
    from utils import load_image_from_path, tags_to_string
    updated = 0
    for i in tqdm(range(0, len(photos), batch_size), desc=desc):
        images = []
        paths = []
        for row in photos[i:i + batch_size]:
            try:
                pil_img, _ = load_image_from_path(row['path'])
                if pil_img:
                    images.append(pil_img)
                    paths.append(row['path'])
            except Exception as e:
                logger.warning("Failed to load %s: %s", row['path'], e)
        if images:
            tags_batch = tagger.tag_batch(images, max_tags=max_tags)
            tag_rows = [(path, tags_to_string(tag_list) if tag_list else None)
                        for path, tag_list in zip(paths, tags_batch)]
            by_model = {None: tag_rows}
            if sorter is not None:
                by_model = {}
                for path, (tags, tag_model) in sort_by_stored_vectors(conn, dict(tag_rows), sorter).items():
                    by_model.setdefault(tag_model, []).append((path, tags))
            for tag_model, rows in by_model.items():
                write_photo_tags(conn, rows, tag_model)
            updated += len(tag_rows)
        conn.commit()
    return updated


def main():
    import cli_args

    level_name = os.environ.get("FACET_LOG_LEVEL")
    if not level_name:
        try:
            from config_resolve import load_resolved
            level_name = load_resolved(resolve_scoring_config_path(None)).get("log_level")
        except Exception:
            pass
    level_name = (level_name or "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)-5s [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[_TqdmLoggingHandler()],
    )
    # open_clip logs through the *root* logger with bare logging.info() calls
    # ("Instantiating model architecture", "Loading full pretrained weights
    # from", "Model ViT-L-14 creation process complete"), so there is no name
    # to quiet. Raising root's own level silences those without touching us:
    # a logger's level gates only what is logged directly to it, and records
    # propagating up from "facet" still reach root's handlers. That requires
    # our own trees to carry an explicit level rather than inheriting root's --
    # "api" as well as "facet", since api.* modules name their loggers after
    # __name__ and the CLI does reach into them.
    for _ours in ("facet", "api"):
        logging.getLogger(_ours).setLevel(level)
    logging.getLogger().setLevel(max(level, logging.WARNING))

    parser = cli_args.build_parser()
    args = parser.parse_args()
    use_command_config(resolve_scoring_config_path(args.config))
    cli_args.validate_face_labels(parser, args)
    if args.dry_run:
        for flag in MUTATING_NO_DRY_RUN_FLAGS:
            value = getattr(args, flag.lstrip('-').replace('-', '_'))
            if value is not None and value is not False:
                parser.error(f"{flag} has no dry-run; drop --dry-run")
    if args.update_faces_job:
        if len(args.update_faces_job) != 32 or any(c not in '0123456789abcdef' for c in args.update_faces_job):
            parser.error('--update-faces-job requires a valid job identity')
        defaults = vars(parser.parse_args([]))
        allowed = {'update_faces_job', 'db', 'config'}
        if any(value != defaults[name] for name, value in vars(args).items() if name not in allowed):
            parser.error('--update-faces-job cannot be combined with other commands or scan modifiers')
        if not args.db or not Path(args.db).is_file():
            parser.error('--update-faces-job requires an existing database')
    if args.retry_plan or args.retry_plan_sha256:
        if not (args.retry_plan and args.retry_plan_sha256):
            parser.error('--retry-plan and --retry-plan-sha256 must be supplied together')
        # Validate before any of the maintenance-command dispatches below can
        # initialize or rewrite the database. The transport has one purpose.
        defaults = vars(parser.parse_args([]))
        allowed = {'retry_plan', 'retry_plan_sha256', 'db', 'config'}
        if any(value != defaults[name] for name, value in vars(args).items() if name not in allowed):
            parser.error('--retry-plan cannot be combined with other commands or scan modifiers')
    cli_args.validate_evaluate_models_positionals(parser, args)
    if args.stack_plan_out and not args.immich_stacks_plan:
        parser.error('--stack-plan-out requires --immich-stacks-plan')
    if args.ack_stack_plan and not args.immich_stacks_apply:
        parser.error('--ack-stack-plan requires --immich-stacks-apply')
    if args.immich_stack_ids and not args.immich_stacks_plan:
        parser.error('--stack-id requires --immich-stacks-plan')
    if args.immich_stacks_plan or args.immich_stacks_apply:
        if args.photo_paths or args.immich_sync or args.immich_test:
            parser.error('Stack exchange must run separately from scans and rating synchronization')
        if args.immich_stacks_apply and (not args.ack_stack_plan or args.dry_run):
            parser.error('Stack apply requires --ack-stack-plan and cannot be combined with --dry-run')
        from sync.immich_stacks import run_cli
        sys.exit(run_cli(args, ScoringConfig(args.config, validate=False).config))
    if (args.sidecar_fields is not None or args.overwrite_sidecar_review) and not args.import_sidecars:
        parser.error("--sidecar-fields and --overwrite-sidecar-review require --import-sidecars")
    if args.sidecar_fields is not None:
        from processing.xmp_import import SIDECAR_FIELDS
        if not set(args.sidecar_fields.split(',')) <= set(SIDECAR_FIELDS):
            parser.error(f"--sidecar-fields must select {','.join(SIDECAR_FIELDS)}")
    if args.sidecar_naming is not None and not args.import_sidecars:
        parser.error("--sidecar-naming requires --import-sidecars")
    if args.reconcile_keywords and not args.export_sidecars:
        parser.error("--reconcile-keywords requires --export-sidecars")
    if args.overwrite_manual_gps and not args.import_sidecars:
        parser.error("--overwrite-manual-gps requires --import-sidecars")

    policy = _apply_licensing_policy(args)
    if policy.mode == licensing.MODE_COMMERCIAL:
        for flag, reason in _commercial_refusals(args):
            parser.error(f"{flag} is refused in licensing.mode 'commercial': {reason}")

    # Validate argument dependencies
    if args.apply_recommendations and not args.compute_recommendations:
        parser.error("--apply-recommendations requires --compute-recommendations")
    if args.simulate and not args.compute_recommendations:
        parser.error("--simulate requires --compute-recommendations")

    if (args.simulate_gpu or args.simulate_vram is not None) and not args.doctor:
        parser.error("--simulate-gpu and --simulate-vram require --doctor")
    if args.simulate_vram is not None and not args.simulate_gpu:
        parser.error("--simulate-vram requires --simulate-gpu")

    if args.dry_run_count != cli_args.DEFAULT_DRY_RUN_COUNT and not args.dry_run:
        parser.error("--dry-run-count requires --dry-run")

    if (args.refresh_thumbnails_workers != cli_args.DEFAULT_REFRESH_THUMBNAIL_WORKERS
            and not args.refresh_thumbnails):
        parser.error("--refresh-thumbnails-workers requires --refresh-thumbnails")

    cull_modifiers = {
        '--apply': args.apply,
        '--copy-keepers': args.copy_keepers is not None,
        '--cull-strictness': args.cull_strictness is not None,
        '--cull-min-keep': args.cull_min_keep != 1,
        '--cull-group-by': args.cull_group_by != 'all',
        '--cull-min-score': args.cull_min_score is not None,
        '--cull-trim-brackets': args.cull_trim_brackets,
        '--cull-reconsider-existing': args.cull_reconsider_existing,
    }
    if not args.auto_cull:
        for flag, given in cull_modifiers.items():
            if given:
                parser.error(f"{flag} requires --auto-cull")
    else:
        if args.dry_run:
            parser.error("--dry-run previews a scan and cannot be combined with --auto-cull "
                         "(--auto-cull is already a dry run unless --apply is given)")
        if args.auto_cull != 'all' and args.photo_paths:
            parser.error("--auto-cull PATH cannot be combined with photo paths to scan: "
                         "use 'facet.py /photos --auto-cull' to scan then cull that path")
        for flag, given in (('--resume', args.resume), ('--retry-failed', args.retry_failed),
                            ('--watch', args.watch)):
            if given:
                parser.error(f"--auto-cull cannot be combined with {flag}: only an explicit "
                             "photo directory list means scan-then-cull")
        if args.cull_strictness is not None and not 0 <= args.cull_strictness <= 100:
            parser.error("--cull-strictness must be between 0 and 100")
        if args.cull_min_keep < 1:
            parser.error("--cull-min-keep must be at least 1")

    if args.watch_poll < 0:
        parser.error("--watch-poll must be at least 0")

    # Whole-library rewriters take the cross-process lock before any work, so
    # a conflict costs nothing. --upgrade-db is deliberately absent: it runs
    # the locked jobs below as subprocesses and would deadlock every one. Its
    # own schema DDL is locked separately, in _upgrade_db_schema.
    if _library_job_requested(args):
        _acquire_library_lock(args, LIBRARY_JOB_FACES if args.update_faces_job else LIBRARY_JOB_RECOMPUTE)

    if args.update_faces_job:
        from faces.update import run_face_update
        sys.exit(run_face_update(args.db, ScoringConfig(args.config, validate=False), args.update_faces_job))

    # Category validation mode (lightweight - no GPU needed)
    if args.validate_categories:
        config_path = args.config
        config = ScoringConfig(config_path, validate=False)
        config.validate_categories(verbose=True)
        logger.info("Categories in priority order:")
        for cat in config.get_categories():
            filters = cat.get('filters', {})
            filter_desc = ', '.join(f"{k}={v}" for k, v in filters.items()) or 'fallback'
            logger.info("  %3d. %-20s [%s]", cat['priority'], cat['name'], filter_desc)
        exit()

    # Doctor mode (lightweight - no GPU needed)
    if args.doctor:
        from diagnostics import run_doctor
        run_doctor(config_path=args.config, db_path=args.db,
                   simulate_gpu=args.simulate_gpu, simulate_vram=args.simulate_vram)
        exit()

    # Comparison statistics mode (lightweight - no GPU needed)
    if args.comparison_stats:
        from optimization import print_comparison_stats
        print_comparison_stats(args.db)
        exit()

    # Weight optimization mode (lightweight - no GPU needed)
    if args.optimize_weights:
        from optimization import run_weight_optimization
        config_path = args.config
        sources = None
        if args.optimize_sources:
            sources = [s.strip() for s in args.optimize_sources.split(',') if s.strip()]
        run_weight_optimization(
            db_path=args.db,
            config_path=config_path,
            sources=sources,
            category=args.optimize_category,
            force=args.optimize_force,
        )
        exit()

    # Auto-tune category weights (superadmin-only stub; readiness report).
    # Mutating the shared global weights from pooled comparisons is an
    # instance-wide operation, so in multi-user mode it requires a superadmin
    # operator. The auto-apply loop is deferred pending sufficient labels — this
    # reports per-category readiness and applies nothing.
    if args.auto_tune_categories:
        config_path = args.config
        cfg = ScoringConfig(config_path, validate=False)
        if not _autotune_superadmin_allowed(cfg.config, args.user):
            logger.error(
                "--auto-tune-categories is superadmin-only: pass --user <name> for a superadmin "
                "(it retunes the SHARED global weights from every user's comparisons)")
            exit(ERROR_EXIT_CODE)
        min_labels = cfg.get_comparison_mode_settings().get('min_comparisons_for_optimization', 50)
        init_database(args.db)
        with get_connection(args.db or DEFAULT_DB_PATH, row_factory=False) as conn:
            rows = conn.execute(
                "SELECT category, COUNT(*) FROM comparisons "
                "WHERE winner IN ('a', 'b', 'tie') GROUP BY category"
            ).fetchall()
        counts = {}
        for cat, n in rows:
            key = cat or 'others'
            counts[key] = counts.get(key, 0) + n
        logger.info("Auto-tune readiness (min %d comparison labels/category to optimize):", min_labels)
        ready = []
        for cat in cfg.get_all_category_names():
            n = counts.get(cat, 0)
            if n >= min_labels:
                ready.append(cat)
            logger.info("  %-18s %4d/%d  %s", cat, n, min_labels,
                        "READY" if n >= min_labels else f"needs {min_labels - n} more")
        logger.info("")
        logger.info("Auto-tuning is DEFERRED: this superadmin-gated command reports readiness only and "
                    "does not modify scoring_config.json.")
        if ready:
            logger.info("Ready categories can be optimized now via: "
                        "--optimize-weights --optimize-category <name>")
        exit()

    # Train the personal ranker -> learned_scores (lightweight - no GPU needed)
    if args.train_ranker:
        from optimization import train_ranker
        from optimization.personal_ranker import accuracy_text
        config_path, user_id = _resolve_trainer_cli_context(args)
        init_database(args.db)
        result = train_ranker(
            db_path=args.db or DEFAULT_DB_PATH,
            category=args.ranker_category,
            user_id=user_id,
            config_path=config_path,
            force=args.train_ranker_force,
        )
        if 'error' in result:
            logger.warning("Ranker not trained: %s", result['error'])
        else:
            logger.info("Ranker: %s; %s %d learned_scores", accuracy_text(result, 'aggregate baseline'),
                        'gated, wrote' if result.get('gated') else 'wrote', result.get('written', 0))
        exit()

    # Train the learned keeper-ranking head -> stats_cache snapshot (no GPU needed)
    if args.train_keeper:
        from optimization import train_keeper_head
        from optimization.personal_ranker import accuracy_text
        config_path, user_id = _resolve_trainer_cli_context(args)
        init_database(args.db)
        result = train_keeper_head(
            db_path=args.db or DEFAULT_DB_PATH,
            category=args.ranker_category,
            user_id=user_id,
            config_path=config_path,
            force=args.train_keeper_force,
        )
        if 'error' in result:
            logger.warning("Keeper head not trained: %s", result['error'])
        else:
            logger.info("Keeper head: %s; %s", accuracy_text(result, 'heuristic baseline'),
                        'written' if result.get('written')
                        else ('gated, not written' if result.get('gated') else 'not written'))
        exit()

    # Evaluate IQA metric SRCC vs star ratings (read-only, no GPU)
    if args.eval_iqa_srcc:
        from optimization.iqa_eval import print_iqa_srcc_report
        print_iqa_srcc_report(args.db or DEFAULT_DB_PATH)
        exit()

    # Evaluate candidate models against pairwise picks (read-only)
    if args.evaluate_models:
        from optimization.model_eval import evaluate
        candidates = [c.strip() for c in args.candidates.split(',') if c.strip()] if args.candidates else None
        evaluate(args.db or DEFAULT_DB_PATH, args.evaluate_models, candidates=candidates,
                 out=args.eval_out, config_path=args.config, limit=args.limit,
                 face_labels=args.face_labels)
        exit()

    # Report unreviewed burst groups (read-only, no GPU)
    if args.report_unreviewed_bursts:
        import sqlite3 as _sqlite3
        from api.routers.burst_culling import _count_unreviewed_burst_groups
        init_database(args.db)
        with get_connection(args.db or DEFAULT_DB_PATH) as conn:
            conn.row_factory = _sqlite3.Row
            total = _count_unreviewed_burst_groups(conn, '1=1', [])
            unreviewed = conn.execute(
                "SELECT COUNT(DISTINCT burst_group_id) FROM photos "
                "WHERE burst_group_id IS NOT NULL AND burst_reviewed IS NOT 1"
            ).fetchone()[0]
        logger.info("Unreviewed burst groups (>=2 photos): %d", total)
        logger.info("Distinct unreviewed burst_group_ids: %d", unreviewed)
        logger.info("FLAG (decision, not applied): the portrait leading-lines weight fix "
                    "(commit 90a892d, ~+3.1pp) is kept gated — apply via --optimize-category portrait "
                    "if desired; no scoring_config.json change is made by this report.")
        exit()

    # Sync rating-derived comparison pairs (lightweight - no GPU needed)
    if args.sync_label_comparisons:
        from optimization.label_pairs import sync_label_comparisons
        init_database(args.db)
        inserted = sync_label_comparisons(args.db)
        logger.info("Inserted %d rating-derived comparison pairs", inserted)
        exit()

    # Data-mining insights report (lightweight - no GPU needed)
    if args.mine_insights:
        from optimization.insights_miner import InsightsMiner, print_insights_report
        init_database(args.db)
        miner = InsightsMiner(args.db)
        report = miner.run()
        print_insights_report(report)
        if args.mine_insights != 'stdout':
            with open(args.mine_insights, 'w', encoding='utf-8') as f:
                json.dump(report, f, indent=2, default=str)
            logger.info("Report written to %s", args.mine_insights)
        exit()

    # List models mode (lightweight - no GPU needed)
    if args.list_models:
        from processing.multi_pass import list_available_models
        list_available_models()
        exit()

    # Compare RAW renderings before committing to a rescan (read-only, no GPU)
    if args.check_raw_rendering is not None:
        exit(check_raw_rendering(args.db, ScoringConfig(args.config),
                                 args.check_raw_rendering))

    # Rebuild RAW thumbnails from the display profile (storage-bound, no GPU)
    if args.refresh_thumbnails:
        init_database(args.db)
        updated, failed, interrupted = refresh_thumbnails(
            args.db, ScoringConfig(args.config), args.refresh_thumbnails_workers)
        logger.info("Thumbnail refresh %s: %d updated, %d unreadable.",
                    "stopped early" if interrupted else "complete", updated, failed)
        exit(INTERRUPTED_EXIT_CODE if interrupted else SUCCESS_EXIT_CODE)

    # Detect duplicate photos (lightweight - no GPU needed)
    if args.detect_duplicates:
        from utils.duplicate import detect_duplicates
        init_database(args.db)
        detect_duplicates(args.db, config_path=args.config)
        exit()

    # Detect exposure brackets (arithmetic over stored EXIF - no GPU, no decode)
    if args.detect_sequences or args.detect_panoramas:
        init_database(args.db)
        # An explicit re-run measures every run, and reports its own failure:
        # this is the command a user reaches for after editing a threshold, so
        # reusing labels or exiting 0 on a crash would both answer the wrong
        # question.
        detect_all_sequences(args.db, args.config, contain_failure=False)
        exit()

    # Evaluate near-dup cosine thresholds (read-only, no GPU)
    if args.sweep_dedup_thresholds is not None:
        from utils.duplicate import report_dedup_thresholds
        labels = args.sweep_dedup_thresholds or None
        report_dedup_thresholds(args.db or DEFAULT_DB_PATH, config_path=args.config, labels_path=labels)
        exit()

    # Import scorer (deferred: --help does not need it)
    from processing.scorer import Facet, process_bursts

    # Compute recommendations mode (lightweight - no GPU needed)
    if args.compute_recommendations:
        scorer = Facet(db_path=args.db, config_path=args.config, lightweight=True)
        norm_settings = scorer.config.get_normalization_settings()
        target_pct = norm_settings.get('percentile_target', 95) if norm_settings else 95
        per_category = norm_settings.get('per_category', False) if norm_settings else False
        category_min_samples = norm_settings.get('category_min_samples', 50) if norm_settings else 50
        normalizer = PercentileNormalizer(
            scorer.db_path,
            target_pct,
            per_category=per_category,
            category_min_samples=category_min_samples
        )
        normalizer.compute_percentiles()

        # Get recommendations if applying or simulating, otherwise just print stats
        apply_recs = getattr(args, 'apply_recommendations', False)
        simulate = getattr(args, 'simulate', False)
        verbose = getattr(args, 'verbose', False)
        recommendations = normalizer.print_database_statistics(
            config=scorer.config,
            return_recommendations=apply_recs or simulate,
            verbose=verbose
        )

        if simulate and recommendations:
            normalizer.simulate_recommendations(recommendations, scorer, conn_factory=get_connection)
        elif apply_recs and recommendations:
            logger.info("Applying recommendations...")
            backup = normalizer.apply_recommendations(recommendations, scorer.config)
            if backup:
                logger.info("Run 'python facet.py --recompute-average' to apply new weights to scores.")
        elif apply_recs:
            logger.info("No recommendations to apply.")

        exit()

    # Derive per-channel clipping from stored histograms (no image decode)
    if args.backfill_clipping:
        from db.maintenance import backfill_channel_clipping
        init_database(args.db)
        backfill_channel_clipping(args.db)
        exit()

    # Record same-stem RAW companions of JPEG/HEIF rows (folder listings only)
    # (bare flag = the whole library, True; with a value = at or under that folder)
    if args.backfill_raw_companions:
        from utils.file_types import backfill_raw_companions
        init_database(args.db)
        folder = '' if args.backfill_raw_companions is True else args.backfill_raw_companions
        backfill_raw_companions(args.db, folder)
        exit()

    # Re-derive the face-aware silhouette flag from stored thumbnails + face boxes
    # (no source image decode; honours --dry-run)
    if args.recompute_silhouette:
        from processing.silhouette_backfill import recompute_silhouette
        if not args.dry_run:
            init_database(args.db)
        recompute_silhouette(args.db, dry_run=args.dry_run)
        exit()

    # Repair INTEGER columns an external writer stored as REAL (no image decode)
    if args.repair_int_columns:
        from db.maintenance import repair_integer_columns
        init_database(args.db)
        repair_integer_columns(args.db)
        exit()

    # Clear the neutral 5.0 pre-1.20 versions stored in the supplementary IQA columns
    if args.repair_neutral_iqa:
        from db.maintenance import repair_neutral_iqa
        init_database(args.db)
        repair_neutral_iqa(args.db)
        exit()

    # Backfill file size and the extra EXIF fields (exposure compensation, flash,
    # white balance, metering, exposure mode, artist, copyright). Only rows whose file_size is still
    # NULL (no EXIF reader has run since the column was added) are re-read.
    if args.backfill_exif_meta:
        import shutil
        if shutil.which('exiftool') is None:
            logger.error("--backfill-exif-meta needs exiftool on PATH; install it and re-run.")
            sys.exit(ERROR_EXIT_CODE)
        from exiftool.exiftool_batch import EXIF_META_COLUMNS, get_exif_batch
        init_database(args.db)
        set_clause = ', '.join(f'{column} = ?' for column in EXIF_META_COLUMNS)
        with get_connection(args.db) as conn:
            # No covering index on purpose: the exiftool call per chunk dwarfs the overflow-page cost.
            paths = [row['path'] for row in conn.execute("SELECT path FROM photos WHERE file_size IS NULL")]
        if not paths:
            logger.info("No photos need EXIF metadata backfill.")
            exit()
        logger.info("Backfilling file size and EXIF metadata for %d photos...", len(paths))
        updated = 0
        for start in range(0, len(paths), 500):
            # Missing files are not sent (exiftool would only answer an 'Error' item for them);
            # they stay NULL and are counted below.
            chunk = [path for path in paths[start:start + 500] if os.path.isfile(path)]
            found = get_exif_batch(chunk, chunk_size=500, timeout_per_chunk=120)
            rows = []
            for path in chunk:
                exif = found.get(str(Path(path).resolve()))
                if exif is None or exif.get('file_size') is None:
                    continue
                rows.append((*(exif[column] for column in EXIF_META_COLUMNS), path))
            with get_connection(args.db) as conn:
                conn.executemany(f"UPDATE photos SET {set_clause} WHERE path = ?", rows)
                conn.commit()
            updated += len(rows)
        unreadable = len(paths) - updated
        logger.info("Updated EXIF metadata for %d/%d photos.", updated, len(paths))
        if unreadable:
            logger.info("%d photos could not be read (missing or unreadable file) and stay NULL; "
                        "run database.py --cleanup-missing-photos to hide photos whose file is gone.", unreadable)
        exit()

    # Backfill focal_length_35mm from EXIF (lightweight - no GPU needed)
    if args.backfill_focal_35mm:
        from exiftool import get_exif_batch
        init_database(args.db)
        with get_connection(args.db) as conn:
            cursor = conn.execute(
                "SELECT path FROM photos WHERE focal_length_35mm IS NULL AND focal_length IS NOT NULL"
            )
            paths = [row['path'] for row in cursor.fetchall()]

        if not paths:
            logger.info("No photos need focal_length_35mm backfill.")
            exit()

        logger.info("Backfilling focal_length_35mm for %d photos...", len(paths))
        raw_results = get_exif_batch(paths, chunk_size=500, timeout_per_chunk=120)

        updated = 0
        with get_connection(args.db) as conn:
            for path in paths:
                resolved = str(Path(path).resolve())
                exif = raw_results.get(resolved, {})
                val = exif.get('focal_length_35mm')
                if val is not None:
                    conn.execute(
                        "UPDATE photos SET focal_length_35mm = ? WHERE path = ?",
                        (val, path)
                    )
                    updated += 1
            conn.commit()

        logger.info("Updated focal_length_35mm for %d/%d photos.", updated, len(paths))
        exit()

    # Cluster faces mode (lightweight - no GPU needed)
    if args.cluster_faces_incremental or args.cluster_faces_incremental_named or args.cluster_faces_force:
        from faces import run_face_clustering
        init_database(args.db)
        config = ScoringConfig(args.config)
        force = args.cluster_faces_force
        preserve_named_only = args.cluster_faces_incremental_named
        run_face_clustering(args.db, config, force=force, preserve_named_only=preserve_named_only)
        logger.info("Face clustering complete.")
        exit()

    # Suggest person merges mode - opens web viewer
    if args.suggest_person_merges:
        import webbrowser
        import subprocess
        import socket

        threshold = args.merge_threshold
        if threshold is None:
            threshold = ScoringConfig(args.config).get_face_clustering_settings()['merge_threshold']
        port = int(os.environ.get('PORT', 5000))
        url = f"http://localhost:{port}/merge-suggestions?threshold={threshold}"

        def is_port_in_use(p):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                return s.connect_ex(('localhost', p)) == 0

        if not is_port_in_use(port):
            logger.info("Starting web viewer...")
            viewer_process = subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve().parent / 'viewer.py')],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=_viewer_spawn_env(args.db),
            )
            time.sleep(2)
        else:
            viewer_process = None
            logger.info("Viewer already running.")

        logger.info("Opening merge suggestions at %s", url)
        webbrowser.open(url)

        if viewer_process:
            logger.info("Press Ctrl+C to stop the viewer.")
            try:
                viewer_process.wait()
            except KeyboardInterrupt:
                viewer_process.terminate()
        exit()

    # Refill face thumbnails mode
    if args.refill_face_thumbnails_incremental or args.refill_face_thumbnails_force:
        from faces import refill_face_thumbnails
        init_database(args.db)  # Ensure schema is up to date
        config = ScoringConfig(args.config)
        force = args.refill_face_thumbnails_force
        refill_face_thumbnails(args.db, config, force=force)
        logger.info("Face thumbnail regeneration complete.")
        exit()

    # Fix thumbnail rotation using EXIF data (CPU only, fast)
    if args.fix_thumbnail_rotation:
        from processing.scorer import fix_thumbnail_rotation
        init_database(args.db)  # Ensure schema is up to date
        fix_thumbnail_rotation(args.db)
        exit()

    # Recompute blink detection using stored landmarks (CPU only, fast)
    if args.recompute_blinks:
        scorer = Facet(db_path=args.db, config_path=args.config, lightweight=True)
        scorer.recompute_blink_detection()
        exit()

    # Recompute eyes-open + expression scores from the stored faces (CPU only, fast)
    if args.recompute_eyes_expression:
        scorer = Facet(db_path=args.db, config_path=args.config, lightweight=True)
        scorer.recompute_eyes_expression()
        exit()

    # Backfill per-face eyes-open + smile scores using stored landmarks (CPU only, fast)
    if args.recompute_face_signals:
        init_database(args.db)  # Ensure the per-face signal columns exist
        scorer = Facet(db_path=args.db, config_path=args.config, lightweight=True)
        # Default is a backfill of faces missing a signal; --force rewrites all
        # of them from geometry (clobbering any stored MediaPipe blendshapes).
        scorer.recompute_face_signals(force=args.force)
        exit()

    # --upgrade-db: run the full backfill chain in dependency order by
    # re-invoking this script with each individual flag. Subprocess isolation
    # keeps model loads and GPU memory clean between steps. Idempotent — each
    # underlying recompute skips rows already populated.
    if args.upgrade_db:
        import subprocess
        logger.info("=" * 60)
        logger.info("Upgrading DB — running backfill chain")
        logger.info("=" * 60)

        # Step 0: schema migration FIRST so subsequent steps can read/write
        # any new columns added since the DB was last initialised.
        db_path = args.db or DEFAULT_DB_PATH
        logger.info("--- Schema migration (init_database) ---")
        added_columns = _upgrade_db_schema(args, db_path)
        if added_columns > 0:
            logger.info("  Added %d column(s) to photos table", added_columns)
        else:
            logger.info("  Schema already up to date")

        iqa_step = _upgrade_iqa_step(args)
        if iqa_step is None:
            logger.info("--- IQA metrics: skipped (no IQA model is permitted under the active "
                        "licensing policy) ---")

        # HEIF orientation repair, inline like the schema step rather than as a
        # subprocess flag: no model and no GPU, and idempotent through a
        # completed-pass scanned_at watermark; failed candidates remain eligible
        # for retry. Sideways rows leave with their subject columns NULLed,
        # which is exactly what the --recompute-saliency step below selects on.
        from processing.scorer import fix_double_transposed_heif_thumbnails
        logger.info("--- HEIF orientation rebuild (thumbnails + dimensions) ---")
        repaired = fix_double_transposed_heif_thumbnails(db_path)
        if repaired:
            logger.info("  %d sideways HEIF thumbnail(s) re-uprighted; "
                        "--recompute-saliency will rescore them", repaired)
        steps = [step for step in (
            ("--extract-gps", "GPS coordinates from EXIF"),
            iqa_step,
            ("--recompute-saliency", "Subject saliency (BiRefNet)"),
            ("--backfill-composition", "Missing composition values"),
            ("--recompute-face-signals", "Per-face eyes/smile signals from landmarks"),
            ("--recompute-blinks", "Blink detection from landmarks"),
            ("--recompute-eyes-expression", "Eyes-open + expression from stored faces"),
            ("--recompute-burst", "Burst detection grouping"),
            ("--detect-sequences", "Exposure-bracket sets from stored EXIF"),
            ("--recompute-average", "Aggregate scores"),
            ("--detect-duplicates", "Duplicate detection (pHash)"),  # picks its leads by the total score
        ) if step is not None]
        cmd_base = [sys.executable, os.path.abspath(__file__)]
        if args.db:
            cmd_base += ["--db", args.db]
        if args.config:
            cmd_base += ["--config", args.config]
        failures = []
        for flag, label in steps:
            logger.info("--- %s ---", label)
            result = subprocess.run(cmd_base + [flag])
            if result.returncode != 0:
                logger.warning("Step %s exited with code %d; continuing", flag, result.returncode)
                failures.append((flag, result.returncode))
        logger.info("=" * 60)
        if failures:
            logger.warning("Upgrade complete with %d failed step(s):", len(failures))
            for flag, code in failures:
                logger.warning("  %s exit=%d", flag, code)
        else:
            logger.info("Upgrade complete — all %d steps succeeded.", len(steps))
        logger.info("Captions and VLM tags are NOT part of --upgrade-db (heavy).")
        logger.info("Run them explicitly with --generate-captions / --recompute-tags-vlm if desired.")
        sys.exit(ERROR_EXIT_CODE if failures else SUCCESS_EXIT_CODE)

    # Extract faces mode (needs GPU for face analysis)
    if args.extract_faces_gpu_incremental or args.extract_faces_gpu_force:
        from faces import extract_faces_from_existing
        scorer = Facet(db_path=args.db, config_path=args.config)
        force = args.extract_faces_gpu_force
        extract_faces_from_existing(scorer, force=force)
        logger.info("Face extraction complete.")
        exit()

    # Rule-based composition (CPU only): rewrite every photo, or fill the gaps only
    if args.recompute_composition_cpu or args.backfill_composition:
        scorer = Facet(db_path=args.db, config_path=args.config, lightweight=True)
        scorer.recompute_composition_scores(missing_only=not args.recompute_composition_cpu)
        exit()

    # Recompute composition with SAMP-Net
    if args.recompute_composition_gpu:
        scorer = Facet(db_path=args.db, config_path=args.config, lightweight=True)
        batch_size = scorer.config.get_processing_settings().get('gpu_batch_size', 16)
        scorer.rescan_samp_composition(batch_size=batch_size)
        exit()

    # Recompute saliency metrics using BiRefNet from stored thumbnails (requires GPU)
    if args.recompute_saliency:
        import io
        import numpy as np
        import cv2
        from PIL import Image
        from models.saliency_scorer import SaliencyScorer, scorer_from_settings

        init_database(args.db)  # Ensure subject_bbox column exists

        config = ScoringConfig(args.config)
        # The smaller size of a processor does as well on whole photos only: on their 640 px
        # thumbnails the error of bg_separation grew.
        scorer_model = scorer_from_settings(
            config.get_model_config().get('saliency', {}), auto_resolution=SaliencyScorer.DEFAULT_RESOLUTION)

        # Source stored thumbnails, not originals: the recompute must work with
        # the library volume offline, and the API saliency overlay already
        # derives its mask from the same 640px thumbnail.
        where = _saliency_recompute_where(args.force)
        with get_connection(args.db) as conn:
            paths = [row['path'] for row in conn.execute(
                f"SELECT path FROM photos WHERE {where}"
            ).fetchall()]

        if args.photo_paths:
            paths = _paths_under(paths, args.photo_paths)

        if not paths:
            logger.info("No photos need saliency recompute (use --force to redo all).")
            exit()

        scorer_model.load()
        logger.info("Recomputing saliency for %d photos from stored thumbnails...", len(paths))

        batch_size = config.get_processing_settings().get('gpu_batch_size', 16)
        updated = 0

        # Fetch each thumbnail BLOB on demand (a fetchall would hold the whole
        # library's thumbnails in RAM). Commit before the model runs again: the
        # viewer cannot save while a write is open.
        with get_connection(args.db) as read_conn, get_connection(args.db) as conn:
            batch_paths, batch_pil, batch_cv = [], [], []
            for path in tqdm(paths, desc="Saliency"):
                blob = get_thumbnail(read_conn, path)
                if not blob:
                    continue
                try:
                    pil_img = Image.open(io.BytesIO(blob)).convert('RGB')
                except Exception:
                    continue
                batch_paths.append(path)
                batch_pil.append(pil_img)
                batch_cv.append(cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR))
                if len(batch_paths) >= batch_size:
                    updated += _flush_saliency_batch(conn, scorer_model, batch_paths, batch_pil, batch_cv)
                    conn.commit()
                    batch_paths, batch_pil, batch_cv = [], [], []
            if batch_paths:
                updated += _flush_saliency_batch(conn, scorer_model, batch_paths, batch_pil, batch_cv)
            conn.commit()

        scorer_model.unload()
        logger.info("Recomputed saliency for %d photos.", updated)
        logger.info("Run --recompute-average to update aggregate scores with saliency metrics.")
        exit()

    # Score TOPIQ from stored thumbnails (requires GPU). Re-scores every photo that
    # has a thumbnail (there is no NULL filter); a photo TOPIQ cannot score keeps its
    # stored topiq_score (see _flush_topiq_batch).
    if args.score_topiq:
        import numpy as np
        import cv2
        from PIL import Image
        from models.pyiqa_scorer import PyIQAScorer

        init_database(args.db)
        scorer_model = PyIQAScorer('topiq')
        scorer_model.load()

        # Fetch paths up front but each thumbnail BLOB on demand — a fetchall
        # of the BLOBs holds the whole library's thumbnails in RAM (OOM at 100k+).
        with get_connection(args.db) as conn:
            paths = [row['path'] for row in conn.execute(
                "SELECT path FROM photos WHERE thumbnail_bytes IS NOT NULL"
            ).fetchall()]

        logger.info("Scoring %d photos with TOPIQ...", len(paths))
        updated = 0
        batch_paths = []
        batch_images = []
        batch_size = 16

        with get_connection(args.db) as read_conn, get_connection(args.db) as conn:
            for path in tqdm(paths, desc="TOPIQ scoring"):
                thumbnail_blob = get_thumbnail(read_conn, path)
                if not thumbnail_blob:
                    continue

                try:
                    img_array = np.frombuffer(thumbnail_blob, dtype=np.uint8)
                    img_cv = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
                    if img_cv is None:
                        continue
                except Exception:
                    continue

                img_rgb = cv2.cvtColor(img_cv, cv2.COLOR_BGR2RGB)
                pil_img = Image.fromarray(img_rgb)

                batch_paths.append(path)
                batch_images.append(pil_img)

                if len(batch_images) >= batch_size:
                    updated += _flush_topiq_batch(conn, scorer_model, batch_paths, batch_images)
                    conn.commit()  # before the model runs again: the viewer cannot save while a write is open
                    batch_paths = []
                    batch_images = []

            # Flush remaining
            if batch_images:
                updated += _flush_topiq_batch(conn, scorer_model, batch_paths, batch_images)

            conn.commit()

        scorer_model.unload()
        logger.info("Updated topiq_score for %d photos.", updated)
        exit()

    # Recompute supplementary IQA metrics from thumbnails (requires GPU)
    if args.recompute_iqa:
        from processing.scorer import Facet
        facet = Facet(db_path=args.db, config_path=args.config, lightweight=True)
        facet.recompute_iqa_from_thumbnails()
        exit()

    # Shared scaffolding for the per-facet thumbnail recompute passes below
    # (OCR, colour facet): decode each stored thumbnail once and UPDATE the
    # columns the callback returns. ``compute(img, path)`` returns
    # ``(updates: dict[column -> value], counted: bool)``; columns come from a
    # literal dict at each call site (never user input). ``extra_where`` is a
    # literal SQL predicate (never user input) that lets an incremental pass
    # scope itself to never-evaluated rows. Returns (total, counted).
    def _recompute_from_thumbnails(desc, compute, extra_where=None):
        import io
        from PIL import Image
        where = "thumbnail_bytes IS NOT NULL"
        if extra_where:
            where += f" AND {extra_where}"
        # Fetch paths up front but each thumbnail BLOB one at a time (a full
        # fetchall of the BLOBs is ~6-12GB at 100k photos -> OOM on a NAS).
        with get_connection(args.db) as conn:
            paths = [row['path'] for row in conn.execute(
                f"SELECT path FROM photos WHERE {where}"
            ).fetchall()]
        counted = 0
        pending = []  # (sql, values), written together: no lock is held while ``compute`` works
        with get_connection(args.db) as read_conn, get_connection(args.db) as conn:
            def store():
                for sql, values in pending:
                    conn.execute(sql, values)
                conn.commit()
                pending.clear()

            for path in tqdm(paths, desc=desc):
                blob = get_thumbnail(read_conn, path)
                if not blob:
                    continue
                try:
                    img = Image.open(io.BytesIO(blob)).convert('RGB')
                except Exception:
                    continue
                updates, is_counted = compute(img, path)
                # An empty dict means "could not evaluate" — leave the row
                # untouched so the next incremental run retries it.
                if not updates:
                    continue
                set_sql = ", ".join(f"{col} = ?" for col in updates)
                pending.append((f"UPDATE photos SET {set_sql} WHERE path = ?", (*updates.values(), path)))
                if len(pending) >= RECOMPUTE_COMMIT_BATCH:
                    store()
                if is_counted:
                    counted += 1
            store()
        return len(paths), counted

    # Extract in-image text into ocr_text so the gallery can search it (opt-in).
    # --detect-text scopes to never-evaluated rows; --recompute-text re-reads all.
    if args.detect_text or args.recompute_text:
        from analyzers.ocr import configure as configure_ocr
        from analyzers.ocr import extract_text, is_ocr_available

        init_database(args.db)  # Ensure ocr_text column exists
        ocr_config = ScoringConfig(args.config).get_ocr_config()
        if not ocr_config.get('enabled', False):
            logger.error(
                "OCR is disabled in scoring_config.json — set ocr.enabled to true, "
                "then install easyocr (pip install easyocr) or the tesseract binary plus pytesseract."
            )
            exit(ERROR_EXIT_CODE)
        configure_ocr(ocr_config)
        if not is_ocr_available():
            logger.error(
                "No OCR engine installed — install easyocr (pip install easyocr), "
                "or the tesseract binary plus pytesseract."
            )
            exit(ERROR_EXIT_CODE)

        full_resolution = bool(ocr_config.get('full_resolution', False))
        if full_resolution:
            from utils.image_loading import load_image_from_path

        def _ocr_update(img, path):
            # full_resolution trades speed for small/distant text: OCR the
            # original instead of the 640px thumbnail, falling back to the
            # thumbnail when the original is gone (moved/offline volume).
            if full_resolution:
                original, _ = load_image_from_path(path)
                if original is not None:
                    img = original
            text = extract_text(img)
            # None means OCR could not run: write nothing so ocr_text stays
            # NULL ("never evaluated") and a later run retries this photo.
            if text is None:
                return {}, False
            return {'ocr_text': text}, bool(text)

        only_missing = args.detect_text and not args.recompute_text
        total, updated = _recompute_from_thumbnails(
            "OCR", _ocr_update,
            extra_where="ocr_text IS NULL" if only_missing else None)
        logger.info("OCR complete: %d/%d photos evaluated carry text.", updated, total)
        logger.info("Search it from the gallery, or with /api/search?scope=text.")
        exit()

    # Extract dominant hue + colour temperature from stored thumbnails (CPU, fast)
    if args.recompute_colors:
        from analyzers.color_facet import extract_color_facet

        init_database(args.db)  # Ensure dominant_hue / color_temp columns exist

        def _color_update(img, _path):
            hue, temp = extract_color_facet(img)
            return {'dominant_hue': hue, 'color_temp': temp}, temp is not None

        total, updated = _recompute_from_thumbnails("Color facet", _color_update)
        logger.info("Color facet extraction complete: %d/%d photos updated.", updated, total)
        exit()

    # Recompute form facet metrics + Matsuda colour harmony from stored thumbnails (CPU)
    if args.recompute_form:
        from analyzers.form_facet import compute_form_metrics

        init_database(args.db)  # Ensure form facet columns exist

        def _form_update(img, _path):
            metrics = compute_form_metrics(img)
            return metrics, metrics.get('form_symmetry') is not None

        total, updated = _recompute_from_thumbnails("Form facet", _form_update)
        logger.info("Form facet recompute complete: %d/%d photos updated.", updated, total)
        logger.info("Run --recompute-average to fold any configured form weights into aggregates.")
        exit()

    # Zero-shot distortion attributes from stored embeddings (advisory only,
    # never enters the aggregate). Prints the mandatory Spearman sanity report
    # vs stored liqe_score / noise_sigma before anyone trusts the signal.
    if args.recompute_distortions:
        import numpy as np
        from collections import Counter
        from scipy.stats import spearmanr
        from models.model_manager import ModelManager
        from models.distortion_classifier import DistortionClassifier

        init_database(args.db)  # Ensure distortion_attributes column exists
        config = ScoringConfig(args.config)
        if not config.config.get('distortion_attributes', {}).get('enabled', True):
            logger.error("distortion_attributes is disabled in scoring_config.json; nothing to do.")
            exit(SUCCESS_EXIT_CODE)
        config.check_vram_profile_compatibility(verbose=True)
        model_manager = ModelManager(config)
        clip = model_manager.load_text_encoder()
        if not clip:
            logger.error("Could not load the embedding model; aborting.")
            exit(ERROR_EXIT_CODE)
        classifier = DistortionClassifier(
            clip_model=clip['model'], device=model_manager.device, config=config,
            model_name=clip['model_name'], backend=clip['backend'],
            embedding_dim=clip['embedding_dim'],
        )
        updates, skipped = [], 0
        per_attr = {a: [] for a in classifier.attributes}
        liqe_vals, noise_vals = [], []
        flag_counts = Counter()
        with get_connection(args.db) as conn:
            total_rows = conn.execute(
                "SELECT COUNT(*) FROM photos WHERE clip_embedding IS NOT NULL"
            ).fetchone()[0]
            # Stream the cursor rather than fetchall() — the embeddings alone are
            # ~460MB at 100k photos; iterating frees each row after use.
            cursor = conn.execute(
                "SELECT path, clip_embedding, liqe_score, noise_sigma FROM photos "
                "WHERE clip_embedding IS NOT NULL"
            )
            for row in tqdm(cursor, desc="Distortions", total=total_rows):
                conf = classifier.confidences(row['clip_embedding'])
                if conf is None:
                    skipped += 1
                    continue
                hits = classifier.top_attributes(conf)
                updates.append((json.dumps(hits), row['path']))
                for hit in hits:
                    flag_counts[hit['attribute']] += 1
                for attr, p in conf.items():
                    per_attr[attr].append(p)
                liqe_vals.append(row['liqe_score'])
                noise_vals.append(row['noise_sigma'])
            _commit_in_chunks(
                conn, "UPDATE photos SET distortion_attributes = ? WHERE path = ?", updates)
        model_manager.unload_all()
        logger.info("Labeled %d photos (%d skipped: missing/mismatched embedding).",
                    len(updates), skipped)
        logger.info("Flagged attributes: %s",
                    ", ".join(f"{a}={n}" for a, n in flag_counts.most_common()) or "(none)")

        def _spearman(conf_v, metric):
            m = np.array([v if v is not None else np.nan for v in metric], dtype=np.float64)
            mask = ~np.isnan(m)
            if mask.sum() < 10 or np.std(conf_v[mask]) == 0 or np.std(m[mask]) == 0:
                return None
            return float(spearmanr(conf_v[mask], m[mask]).correlation)

        logger.info("Validation (Spearman of raw confidence vs stored metrics; "
                    "expect negative vs liqe_score, positive vs noise_sigma for noise):")
        logger.info("  %-22s %12s %12s", "attribute", "liqe_score", "noise_sigma")
        for attr in classifier.attributes:
            conf_v = np.asarray(per_attr[attr], dtype=np.float64)
            rho_liqe = _spearman(conf_v, liqe_vals)
            rho_noise = _spearman(conf_v, noise_vals)
            logger.info("  %-22s %12s %12s", attr,
                        f"{rho_liqe:+.3f}" if rho_liqe is not None else "n/a",
                        f"{rho_noise:+.3f}" if rho_noise is not None else "n/a")
        logger.info("Treat weak or n/a correlations as an unvalidated signal for this library.")
        exit()

    # Skin-tone naturalness from stored face crops + landmarks (CPU, no model)
    if args.recompute_skin_tone:
        from collections import Counter
        from analyzers.skin_tone import compute_photo_skin_tone

        init_database(args.db)  # Ensure skin_tone_delta / skin_tone_cast columns exist
        config = ScoringConfig(args.config)
        padding = float(config.get_face_processing_settings().get('crop_padding', 0.3))
        cast_threshold = float(
            config.config.get('skin_tone', {}).get('cast_delta_threshold', 12.0))
        with get_connection(args.db) as conn:
            photo_paths = [r['photo_path'] for r in conn.execute(
                "SELECT DISTINCT photo_path FROM faces "
                "WHERE face_thumbnail IS NOT NULL AND landmark_2d_106 IS NOT NULL"
            ).fetchall()]
        updates = []
        cast_counts = Counter()
        with get_connection(args.db) as conn:
            for path in tqdm(photo_paths, desc="Skin tone"):
                faces = conn.execute(
                    "SELECT bbox_x1, bbox_y1, bbox_x2, bbox_y2, landmark_2d_106, "
                    "face_thumbnail FROM faces WHERE photo_path = ? "
                    "AND face_thumbnail IS NOT NULL AND landmark_2d_106 IS NOT NULL",
                    (path,),
                ).fetchall()
                delta, cast = compute_photo_skin_tone(
                    faces, padding=padding, cast_threshold=cast_threshold)
                if delta is None:
                    continue
                updates.append((round(delta, 2), cast, path))
                cast_counts[cast or 'natural'] += 1
        with get_connection(args.db) as conn:
            _commit_in_chunks(
                conn,
                "UPDATE photos SET skin_tone_delta = ?, skin_tone_cast = ? WHERE path = ?",
                updates)
        logger.info("Skin tone measured for %d/%d photos with usable faces (%s).",
                    len(updates), len(photo_paths),
                    ", ".join(f"{c}={n}" for c, n in cast_counts.most_common()) or "none")
        exit()

    # Recompute burst detection
    if args.recompute_burst:
        config = ScoringConfig(args.config)
        process_bursts(args.db, config.config_path)
        # Regrouping bursts resets every lead, which would silently undo the
        # bracket centring; re-derive it rather than leave it stale.
        detect_all_sequences(args.db, config.config_path, incremental=True)
        logger.info("Burst detection complete.")
        exit()

    # Generate AI captions
    if args.generate_captions:
        from models.vlm_tagger import VLMTagger
        from PIL import Image
        from utils import load_display_image
        import io

        config = ScoringConfig(args.config)
        from models.vlm_backend import create_remote_vlm_tagger

        vlm = create_remote_vlm_tagger(config.config, config)
        if vlm is None:
            models_config = config.get_model_config()
            tag_model = config.get_model_for_task('tagging')
            model_key_map = {
                'qwen3-vl-2b': 'qwen3_vl_2b',
                'qwen2.5-vl-7b': 'qwen2_5_vl_7b',
                'qwen3.5-2b': 'qwen3_5_2b',
                'qwen3.5-4b': 'qwen3_5_4b',
            }
            config_key = model_key_map.get(tag_model)
            if not config_key or config_key not in models_config:
                logger.error("VLM tagger not available for profile %s (tagging_model=%s)",
                             models_config.get('vram_profile', 'legacy'), tag_model)
                sys.exit(ERROR_EXIT_CODE)
            vlm = VLMTagger(models_config[config_key], config)

        with get_connection(args.db) as conn:
            cols = {row[1] for row in conn.execute("PRAGMA table_info(photos)").fetchall()}
            if 'caption' not in cols:
                print("Error: 'caption' column not found. Run 'python database.py' to migrate the schema first.")
                sys.exit(ERROR_EXIT_CODE)

            # F5 quality gate: when narrative_moments.caption_min_confidence > 0,
            # only auto-caption photos with a confident, non-'other' moment so the
            # VLM budget goes to clearly-classified shots. Default 0 = caption all.
            caption_min_conf = config.get_caption_min_confidence()
            where_caption = "caption IS NULL"
            gate_params = []
            if caption_min_conf > 0 and {'narrative_moment', 'narrative_moment_confidence'} <= cols:
                where_caption += (" AND narrative_moment IS NOT NULL AND narrative_moment != 'other'"
                                  " AND narrative_moment_confidence >= ?")
                gate_params = [caption_min_conf]
                logger.info("Caption gate active: moment confidence >= %.2f, non-'other' only", caption_min_conf)

            paths = [path for path, in conn.execute(f"SELECT path FROM photos WHERE {where_caption}", gate_params)]
            logger.info("Generating captions for %d photos...", len(paths))
            vlm.load()

            def _caption(row):
                if row['thumbnail']:
                    img = Image.open(io.BytesIO(row['thumbnail'])).convert('RGB')
                else:
                    img = load_display_image(row['path'])
                    if img is None:
                        raise RuntimeError("image could not be decoded")
                    img.thumbnail((640, 640))
                caption = vlm.generate(img, "Describe this photo in one concise sentence.", max_new_tokens=100)
                return caption.strip(), row['path']

            # A caption written in the viewer meanwhile stays.
            _write_texts(conn, paths, f"{thumbnail_sql()} AS thumbnail", _caption,
                         "UPDATE photos SET caption = ? WHERE path = ? AND caption IS NULL", "Captioning", "Caption")
            vlm.unload()
        logger.info("Caption generation complete.")
        exit()

    # Translate existing captions
    if args.translate_captions:
        from models.caption_translator import CaptionTranslator, LANG_MODELS

        config = ScoringConfig(args.config)
        target_lang = config.config.get('translation', {}).get('target_language', '')
        if not target_lang:
            logger.error("No target_language configured in scoring_config.json → translation section.")
            sys.exit(ERROR_EXIT_CODE)
        if target_lang not in LANG_MODELS:
            logger.error("Unsupported target language: %r. Supported: %s",
                         target_lang, ', '.join(sorted(LANG_MODELS)))
            sys.exit(ERROR_EXIT_CODE)

        with get_connection(args.db) as conn:
            cols = {row[1] for row in conn.execute("PRAGMA table_info(photos)").fetchall()}
            if 'caption' not in cols or 'caption_translated' not in cols:
                print("Error: caption/caption_translated columns not found. "
                      "Run 'python database.py' to migrate the schema first.")
                sys.exit(ERROR_EXIT_CODE)

            paths = [path for path, in conn.execute(
                "SELECT path FROM photos WHERE caption IS NOT NULL "
                "AND caption != '' AND (caption_translated IS NULL OR caption_translated = '')")]
            logger.info("Translating %d captions to %s ...", len(paths), target_lang)

            translator = CaptionTranslator(target_lang)
            translator.load()

            # Not stored for a caption that was changed in the viewer meanwhile.
            _write_texts(conn, paths, "caption",
                         lambda row: (translator.translate(row['caption']), row['path'], row['caption']),
                         "UPDATE photos SET caption_translated = ? WHERE path = ? AND caption = ?",
                         f"Translating → {target_lang}", "Translation")
            translator.unload()
        logger.info("Caption translation complete.")
        exit()

    # Backfill GPS coordinates from EXIF
    if args.extract_gps or args.rescan_gps:
        from exiftool.exiftool_batch import get_exif_batch

        with get_connection(args.db) as conn:
            cols = {row[1] for row in conn.execute("PRAGMA table_info(photos)").fetchall()}
            if not {'gps_latitude', 'gps_longitude', 'gps_manually_set'}.issubset(cols):
                print("Error: GPS columns not found. Run 'python database.py' to migrate the schema first.")
                sys.exit(ERROR_EXIT_CODE)

            # Not a covering-index read on purpose: the per-photo exiftool call below dwarfs the overflow-page cost.
            if args.rescan_gps:
                rows = conn.execute("SELECT path FROM photos WHERE gps_manually_set = 0").fetchall()
            else:
                # Re-scans photos without GPS each run (idempotent). Photos lacking
                # GPS EXIF data remain NULL and will be re-checked on subsequent runs,
                # but the exiftool lookup is fast and this command is run manually.
                rows = conn.execute(
                    "SELECT path FROM photos WHERE gps_latitude IS NULL AND gps_manually_set = 0"
                ).fetchall()
            paths = [r['path'] for r in rows]
            logger.info("%s GPS for %d photos...", "Rescanning" if args.rescan_gps else "Extracting", len(paths))
            exif_data = get_exif_batch(paths)
            updated = 0
            for path, exif in tqdm(exif_data.items(), desc="GPS rescan" if args.rescan_gps else "GPS extraction"):
                lat = exif.get('gps_latitude')
                lng = exif.get('gps_longitude')
                if lat is not None and lng is not None:
                    cursor = conn.execute(
                        "UPDATE photos SET gps_latitude = ?, gps_longitude = ? WHERE path = ? AND gps_manually_set = 0",
                        (lat, lng, path)
                    )
                    updated += cursor.rowcount
            conn.commit()
            logger.info("Updated GPS for %d photos.", updated)
        exit()

    # Recompute embeddings (required after switching CLIP → SigLIP 2)
    if args.recompute_embeddings:
        from models.model_manager import ModelManager
        from processing.multi_pass import run_single_pass
        from processing.scorer import Facet

        config = ScoringConfig(args.config)
        config.check_vram_profile_compatibility(verbose=True)

        scorer = Facet(db_path=args.db, config_path=args.config, multi_pass=True)
        model_manager = ModelManager(config)

        # Get all photos from database
        with get_connection(args.db) as conn:
            cursor = conn.execute("SELECT path FROM photos")
            paths = [row['path'] for row in cursor.fetchall()]

        if not paths:
            logger.info("No photos in database.")
            exit()

        logger.info("Recomputing embeddings for %d photos...", len(paths))
        processed = run_single_pass(paths, 'embeddings', scorer, model_manager)
        logger.info("Recomputed embeddings for %d photos.", processed)
        logger.info("Run --recompute-tags and --recompute-average to update tags and scores.")
        exit()

    # Recompute tags using VLM model (loads images from disk)
    if args.recompute_tags_vlm:
        from models.model_manager import ModelManager
        from models.tagger import build_vision_tag_sorter
        from models.vlm_backend import create_remote_vlm_tagger
        from processing.multi_pass import tagging_model_to_key

        config = ScoringConfig(args.config)
        config.check_vram_profile_compatibility(verbose=True)  # Resolve 'auto' profile

        # Get all photos from database
        init_database(args.db)
        with get_connection(args.db) as conn:
            cursor = conn.execute("SELECT path FROM photos")
            photos = cursor.fetchall()

        tagger = create_remote_vlm_tagger(config.config, config)
        model_manager = ModelManager(config)
        sorter = build_vision_tag_sorter(config, model_manager)
        if tagger is not None:
            logger.info("Re-tagging %d photos using remote VLM backend...", len(photos))
        else:
            tag_model = config.get_model_for_task('tagging')
            model_key = tagging_model_to_key(tag_model, 'qwen3_vl_tagger')
            logger.info("Re-tagging %d photos using VLM (%s)...", len(photos), model_key)
            tagger = model_manager.load_model_only(model_key)
            if not tagger:
                logger.error("Failed to load VLM tagger")
                exit(ERROR_EXIT_CODE)

        tagging_settings = config.get_tagging_settings()
        max_tags = tagging_settings.get('max_tags', 5)

        with get_connection(args.db) as conn:
            updated = _retag_photos_from_disk(conn, tagger, photos, tagger.batch_size,
                                              max_tags, "VLM tagging", sorter)

        model_manager.unload_all()
        logger.info("Updated tags for %d photos", updated)
        exit()

    # Tag only what has no tags yet -- the same work the scan's tail does, made
    # reachable from the CLI everyone already reaches for. It lived only in
    # tag_existing.py, where even this repo's author went looking for it in
    # facet.py and concluded it did not exist. It also sorts the tags a vision
    # model wrote before they were sorted in the scan.
    if args.tag_untagged:
        from tag_existing import build_clip_tagger, sort_stored_vision_tags, tag_untagged_photos
        from utils import get_tag_params

        config = ScoringConfig(args.config)
        config.check_vram_profile_compatibility(verbose=True)  # Resolve 'auto' profile
        threshold, max_tags = get_tag_params(config)

        with get_connection(args.db) as conn:
            pending = conn.execute(
                "SELECT COUNT(*) FROM photos WHERE clip_embedding IS NOT NULL "
                "AND (tags IS NULL OR tags = '')"
            ).fetchone()[0]

        # First, so that its text encoder is gone before the next one loads.
        sorted_count = sort_stored_vision_tags(args.db, config)
        if sorted_count:
            logger.info("Sorted the tags of %d photo(s). Run --recompute-average to update their "
                        "categories and scores.", sorted_count)

        if not pending:
            logger.info("Every photo with an embedding already has tags.")
            exit()

        logger.info("Tagging %d photo(s) with no tags (threshold %.2f, max %d)...",
                    pending, threshold, max_tags)
        tagger = build_clip_tagger(config)
        tagged = tag_untagged_photos(args.db, tagger, threshold, max_tags,
                                     verbose=args.verbose)
        logger.info("Tagged %d photo(s).", tagged)
        exit()

    # Recompute tags mode (needs GPU for tagging model)
    if args.recompute_tags:
        from processing.scorer import Facet
        from models.model_manager import ModelManager
        from models.tagger import build_vision_tag_sorter
        from processing.multi_pass import TAGGING_MODELS, tagging_model_to_key

        config = ScoringConfig(args.config)
        config.check_vram_profile_compatibility(verbose=True)  # Resolve 'auto' profile
        tag_model = config.get_model_for_task('tagging')

        logger.info("Re-tagging photos using model: %s", tag_model)

        # Initialize model manager
        model_manager = ModelManager(config)

        # Count photos to re-tag
        with get_connection(args.db) as conn:
            photo_count = conn.execute(
                "SELECT COUNT(*) FROM photos WHERE clip_embedding IS NOT NULL"
            ).fetchone()[0]

        logger.info("Found %d photos to re-tag", photo_count)

        if tag_model == 'clip':
            # Use CLIP embeddings for tagging
            scorer = Facet(db_path=args.db, config_path=args.config)
            from utils import get_tag_params
            threshold, max_tags = get_tag_params(config)

            updated = 0
            with get_connection(args.db) as conn:
                from utils import tags_to_string
                cursor = conn.execute(
                    "SELECT path, clip_embedding FROM photos WHERE clip_embedding IS NOT NULL"
                )
                tag_rows = []
                for row in tqdm(cursor, desc="Tagging", total=photo_count):
                    if row['clip_embedding']:
                        tag_list = scorer.tagger.get_tags_from_embedding(
                            row['clip_embedding'], threshold=threshold, max_tags=max_tags
                        )
                        tag_rows.append((row['path'], tags_to_string(tag_list) if tag_list else None))
                # Written after the read cursor is drained: an UPDATE of the
                # table being iterated is avoided rather than relied upon.
                write_photo_tags(conn, tag_rows, scorer.tagger.model_name)
                updated = len(tag_rows)
                conn.commit()
            logger.info("Updated tags for %d photos", updated)

        elif tag_model in TAGGING_MODELS or tag_model == 'ram++':
            # Before the tagging model, so that the two are never in memory together
            sorter = None if tag_model == 'ram++' else build_vision_tag_sorter(config, model_manager)

            # Need to load images for VLM/RAM++ tagging
            logger.info("Loading %s model...", tag_model)
            model_key = 'ram_tagger' if tag_model == 'ram++' else tagging_model_to_key(tag_model)
            tagger = model_manager.load_model_only(model_key)
            if not tagger:
                logger.error("Failed to load %s", tag_model)
                exit(ERROR_EXIT_CODE)

            from utils import tags_to_string
            tagging_settings = config.get_tagging_settings()
            max_tags = tagging_settings.get('max_tags', 5)
            updated = 0

            if tag_model == 'ram++':
                # RAM++ uses stored thumbnails to avoid loading full-res images
                # (RAM++ needs ~5 GB+ at full resolution).
                from PIL import Image
                from io import BytesIO

                with get_connection(args.db) as conn:
                    cursor = conn.execute(
                        f"SELECT path, {thumbnail_sql()} AS thumbnail FROM photos "
                        "WHERE clip_embedding IS NOT NULL"
                    )
                    tag_rows = []
                    for row in tqdm(cursor, desc="Tagging (thumbnail)", total=photo_count):
                        thumb_blob = row['thumbnail']
                        if not thumb_blob:
                            continue
                        try:
                            pil_img = Image.open(BytesIO(thumb_blob)).convert('RGB')
                        except Exception as e:
                            logger.warning("Failed to decode thumbnail for %s: %s", row['path'], e)
                            continue

                        tag_list = tagger.tag_image(pil_img, max_tags=max_tags)
                        tag_rows.append((row['path'], tags_to_string(tag_list) if tag_list else None))
                    write_photo_tags(conn, tag_rows)
                    updated = len(tag_rows)
                    conn.commit()
            else:
                # VLM taggers load full images from disk
                with get_connection(args.db) as conn:
                    photos = conn.execute(
                        "SELECT path FROM photos WHERE clip_embedding IS NOT NULL"
                    ).fetchall()
                    updated = _retag_photos_from_disk(conn, tagger, photos, 16,
                                                      max_tags, "Tagging batches", sorter)

            model_manager.unload_all()
            logger.info("Updated tags for %d photos", updated)

        exit()

    if args.detect_moments or args.recompute_moments:
        if not args.dry_run:
            init_database(args.db)  # ensure narrative_moment columns exist
        config = ScoringConfig(args.config, validate=not args.dry_run)
        if not config.get_narrative_moments_config().get('enabled', False):
            logger.error("narrative_moments is disabled in scoring_config.json; nothing to do.")
            exit(SUCCESS_EXIT_CODE)
        logger.info("Detecting narrative moments (event type: %s)",
                    config.get_active_event_type())
        # --recompute-moments re-smooths the whole library; --detect-moments only
        # labels photos that have no moment yet.
        result = run_moment_detection(
            args.db, config,
            only_missing=args.detect_moments and not args.recompute_moments,
            dry_run=args.dry_run,
            verbose_count=args.dry_run_count if args.verbose else 0,
            limit=args.limit,
        )
        if result.get('skipped'):
            logger.error("Moment detection skipped: %s", result['skipped'])
            exit(ERROR_EXIT_CODE)
        spread = ", ".join(f"{m}={n}" for m, n in result.get('spread', {}).items())
        logger.info("Moment spread: %s", spread or "(none)")
        if args.dry_run:
            logger.info("Dry-run: %d photos would be labeled (no writes).",
                        result.get('would_label', 0))
        else:
            logger.info("Labeled %d photos with narrative moments", result.get('labeled', 0))
        exit()

    if args.detect_junk or args.recompute_junk:
        if not args.dry_run:
            init_database(args.db)  # ensure junk_kind column exists
        config = ScoringConfig(args.config, validate=not args.dry_run)
        if not config.get_junk_sweep_config().get('enabled', False):
            logger.error("junk_sweep is disabled in scoring_config.json; nothing to do.")
            exit(SUCCESS_EXIT_CODE)
        logger.info("Detecting junk photos (screenshots, documents, receipts, memes, slides)")
        result = run_junk_detection(
            args.db, config,
            only_missing=args.detect_junk and not args.recompute_junk,
            dry_run=args.dry_run,
            verbose_count=args.dry_run_count if args.verbose else 0,
            limit=args.limit,
        )
        if result.get('skipped'):
            logger.error("Junk detection skipped: %s", result['skipped'])
            exit(ERROR_EXIT_CODE)
        spread = ", ".join(f"{k}={n}" for k, n in result.get('spread', {}).items())
        logger.info("Junk spread: %s", spread or "(none)")
        if args.dry_run:
            logger.info("Dry-run: %d photos would be evaluated (%d junk); no writes.",
                        result.get('would_label', 0), result.get('junk_count', 0))
        else:
            logger.info("Evaluated %d photos, flagged %d as junk",
                        result.get('labeled', 0), result.get('junk_count', 0))
        exit()

    if args.discover_moments:
        init_database(args.db)  # ensure caption_embedding column exists (graceful skip if empty)
        from models.moment_discovery import run_discovery
        result = run_discovery(args.db, ScoringConfig(args.config, validate=False),
                               min_cluster_size=args.discover_min_cluster_size)
        if result.get('skipped') == 'no_caption_embeddings':
            logger.error("No caption embeddings found; run --detect-moments first to populate them.")
            exit(ERROR_EXIT_CODE)
        logger.info("Analyzed %d captions, found %d candidate moments",
                    result.get('analyzed', 0), result.get('clusters', 0))
        for c in result.get('summary', []):
            logger.info("  %-22s (%d photos) kw=%s e.g. %s",
                        c['name'], c['size'], ", ".join(c['keywords']) or "-",
                        " | ".join(c['sample']))
        if result.get('output'):
            logger.info("Wrote proposed vocabulary to %s — review it, then merge its "
                        "'discovered' block into narrative_moments.event_types in %s, set "
                        "default_event_type to 'discovered', and run --recompute-moments to adopt.",
                        result['output'], args.config)
        exit()

    # Recompute average scores (lightweight - no GPU needed)
    # The library lock is already held (LIBRARY_JOB_ARGS); scan_in_progress
    # additionally catches a scan started by a build that predates the lock.
    if args.recompute_average or args.recompute_category:
        from processing.scan_state import scan_in_progress
        stale_seconds = scan_stale_seconds(ScoringConfig(args.config, validate=False).config)
        if scan_in_progress(args.db, stale_seconds):
            logger.error("A scan appears to be running; wait for it to finish before recomputing.")
            exit(ERROR_EXIT_CODE)
        scorer = Facet(db_path=args.db, config_path=args.config, lightweight=True)
        normalizer = None
        norm_settings = scorer.config.get_normalization_settings()
        if norm_settings.get('method') == 'percentile':
            logger.info("Computing percentiles for normalization...")
            per_category = norm_settings.get('per_category', False)
            category_min_samples = norm_settings.get('category_min_samples', 50)
            normalizer = PercentileNormalizer(
                scorer.db_path,
                target_percentile=norm_settings.get('percentile_target', 95),
                per_category=per_category,
                category_min_samples=category_min_samples
            )
            normalizer.compute_percentiles()

        scorer.update_all_aggregates(
            use_embeddings=True,
            normalizer=normalizer,
            category_filter=args.recompute_category,
        )
        if normalizer is not None:
            with get_connection(scorer.db_path, row_factory=False) as conn:
                normalizer.save_to_stats_cache(conn)
                conn.commit()
            logger.info("Persisted percentile snapshot for drift tracking")
        if not args.recompute_category:
            process_bursts(scorer.db_path, scorer.config.config_path)
            detect_all_sequences(scorer.db_path, scorer.config.config_path,
                                 incremental=True)
        logger.info("Recalculation done.")
        exit()

    # Import XMP sidecars back into the DB (lightweight - no GPU needed)
    if args.import_sidecars:
        from processing.xmp_import import import_sidecars
        root = None if args.import_sidecars == 'all' else args.import_sidecars
        sidecar_naming = args.sidecar_naming or "full"
        try:
            if args.dry_run:
                # A preview must not migrate the DB, stamp edit clocks, or commit the caller's writes.
                connection = closing(sqlite3.connect(read_only_uri(args.db), uri=True))
            else:
                init_database(args.db)
                connection = get_connection(args.db)
            with connection as conn:
                if args.dry_run:
                    conn.row_factory = sqlite3.Row
                stats = import_sidecars(conn, root, user_id=args.user,
                                        overwrite_manual_gps=args.overwrite_manual_gps,
                                        dry_run=args.dry_run,
                                        fields=args.sidecar_fields.split(',') if args.sidecar_fields else None,
                                        overwrite_review=args.overwrite_sidecar_review,
                                        sidecar_naming=sidecar_naming)
        except (sqlite3.Error, OSError) as exc:
            if not args.dry_run:
                raise
            logger.error(
                "Sidecar import preview failed: %s. Check --db points to an existing, "
                "readable Facet database; preview does not create or upgrade it.", exc,
            )
            sys.exit(ERROR_EXIT_CODE)
        if args.dry_run:
            print(json.dumps(stats, ensure_ascii=False, indent=2))
        logger.info(
            "Sidecar import%s (%s): %d updated, %d unchanged, %d without sidecar, %d skipped "
            "(%d ambiguous, %d naming mismatches, %d full-name sidecars ignored, %d basename sidecars ignored), %d review conflicts, %d ratings older than the scan, %d untracked legacy review edits",
            " preview" if args.dry_run else "", sidecar_naming, stats['updated'], stats['unchanged'],
            stats['missing'], stats['skipped'], stats['ambiguous'], stats['naming_mismatch'], stats['full_ignored'],
            stats['basename_ignored'], stats['conflicts'], stats['older_than_scan'], stats['legacy_review_warnings'],
        )
        exit()

    # Export XMP sidecars from the DB (lightweight - no GPU needed)
    if args.export_sidecars:
        from processing.xmp_export import export_sidecars
        root = None if args.export_sidecars == 'all' else args.export_sidecars
        _export_cfg = ScoringConfig(args.config, validate=False).config
        with get_connection(args.db) as conn:
            stats = export_sidecars(
                conn, root, embed_original=args.embed_originals, user_id=args.user,
                xmp_export_cfg=_export_cfg.get('xmp_export', {}),
                derive_stars=args.score_to_stars,
                reconcile_keywords=args.reconcile_keywords,
            )
        logger.info(
            "Sidecar export: %d written, %d unchanged, %d embedded, %d missing, %d errors",
            stats['written'], stats['unchanged'], stats['embedded'], stats['missing'], stats['errors'],
        )
        sys.exit(ERROR_EXIT_CODE if stats['errors'] else SUCCESS_EXIT_CODE)

    # Headless auto-cull of photos already in the DB (no GPU needed). With
    # positional photo paths it is scan-then-cull instead, dispatched below.
    if args.auto_cull and not args.photo_paths:
        _run_auto_cull_cli(
            args, None if args.auto_cull == 'all' else [args.auto_cull], lock_held=False)
        exit()

    # Immich connectivity test (lightweight - no GPU needed)
    if args.immich_test:
        from sync.immich import ImmichClient
        _immich_cfg = ScoringConfig(args.config, validate=False).config.get('immich', {})
        try:
            client = ImmichClient(_immich_cfg.get('url', ''), _immich_cfg.get('api_key', ''),
                                  timeout=_immich_cfg.get('timeout_seconds', 30))
            about = client.ping()
            logger.info("Immich reachable at %s — version %s",
                        client.base_url, about.get('version', 'unknown'))
        except Exception as e:
            logger.error("Immich test failed: %s", e)
            sys.exit(ERROR_EXIT_CODE)
        exit()

    # Immich one-way push (lightweight - no GPU needed)
    if args.immich_sync:
        import urllib.error
        from sync.immich import sync_to_immich
        _immich_config = ScoringConfig(args.config, validate=False).config
        try:
            stats = sync_to_immich(args.db, _immich_config, user_id=args.user, dry_run=args.dry_run)
        except ValueError as e:
            logger.error("Immich sync aborted: %s", e)
            sys.exit(ERROR_EXIT_CODE)
        except (urllib.error.URLError, TimeoutError) as e:
            endpoint = getattr(e, 'url', None) or getattr(e, 'reason', e)
            status = getattr(e, 'code', None)
            logger.error(
                "Immich sync failed at %s%s: %s. Partial progress: %s",
                endpoint, f" (HTTP {status})" if status else "", e,
                getattr(e, 'partial_summary', {}),
            )
            sys.exit(ERROR_EXIT_CODE)
        logger.info(
            "Immich sync%s: %d matched, %d unmatched, %d updated, "
            "%d skipped (unrated), %d identity conflict(s), %d album(s) created, "
            "%d album asset(s) added, %d removed, %d removal failure(s)",
            " (dry-run)" if args.dry_run else "",
            stats['matched'], stats['unmatched'], stats['updated'],
            stats['skipped_unrated'], stats['identity_conflicts'], stats['albums_created'],
            stats['album_added'], stats['album_removed'], stats['album_remove_failed'],
        )
        exit()

    # Export CSV mode (lightweight - no GPU needed)
    if args.export_csv:
        import csv
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        if args.export_csv == 'auto':
            output_file = f"facet_export_{timestamp}.csv"
        else:
            output_file = args.export_csv

        # The JSON export refuses the same thing one branch above: 'w' truncates,
        # so a database-path typo here would destroy the library mid-export.
        if _refuse_db_alias(output_file, args.db):
            logger.error("CSV output %s must not overwrite the source database %s", output_file, args.db)
            sys.exit(ERROR_EXIT_CODE)
        with get_connection(args.db) as conn:
            cursor = conn.execute(
                'SELECT ' + ', '.join(_CSV_COLUMNS) + ' FROM photos ORDER BY aggregate DESC')

            with open(output_file, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(_CSV_COLUMNS)
                for row in cursor:
                    writer.writerow([row[column] for column in _CSV_COLUMNS])
        with open(output_file, encoding='utf-8') as f:
            row_count = sum(1 for _ in f) - 1
        logger.info("Exported %d photos to %s", row_count, output_file)
        exit()

    # Export JSON mode (lightweight - no GPU needed)
    if args.export_json:
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        if args.export_json == 'auto':
            output_file = f"facet_export_{timestamp}.json"
        else:
            output_file = args.export_json

        if _refuse_db_alias(output_file, args.db):
            logger.error("JSON output %s must not overwrite the source database %s", output_file, args.db)
            sys.exit(ERROR_EXIT_CODE)
        with get_connection(args.db) as conn, open(output_file, 'w', encoding='utf-8') as stream:
            count = write_json_export(conn, stream)
        logger.info("Exported %d photos to %s", count, output_file)
        exit()

    # Export manifest mode (lightweight - no GPU needed): a compact JSON feed
    # for external tools (e.g. a Lightroom Classic plugin) keyed by absolute
    # path. Unlike --export-json/--export-csv, the optional argument scopes
    # the export to a path subtree (reusing the sidecar exporter's own root
    # filter) rather than naming the output file — the manifest is meant to be
    # re-generated in place, so it always writes facet_manifest.json in the
    # working directory.
    if args.export_manifest:
        from processing.xmp_export import build_manifest

        root = None if args.export_manifest == 'all' else args.export_manifest
        # Ratings come from the same helper --export-sidecars uses, so --user
        # reaches the manifest too: on a multi-user install the viewer's ratings
        # live in user_preferences and the photos columns stay 0, which would
        # otherwise export an all-zero manifest and make the Lightroom plugin
        # report "Already up to date". No --user (or a single-user install)
        # keeps the global photos columns, unchanged for the plugin contract.
        output_file = "facet_manifest.json"

        # score_stars forcing (`enabled=True` for this computation only, never
        # mutating the live config) now lives inside build_manifest itself, so
        # the viewer's POST /api/lightroom/manifest route agrees with the CLI
        # without either caller having to remember to force it (I1).
        _sr_cfg = dict(ScoringConfig(args.config, validate=False).config.get('xmp_export', {}).get('score_to_rating', {}))

        manifest = build_manifest(args.db, root=root, score_to_rating=_sr_cfg, user=args.user)

        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(manifest, f, separators=(',', ':'))

        logger.info("Exported %d photos to manifest %s", len(manifest['photos']), output_file)
        pending = manifest.get('pending_corrections', 0)
        if pending > 0:
            print(
                f"{pending} pending sequence correction(s) — run "
                "`python facet.py --detect-panoramas` or use "
                "Compare › Panoramas › Re-run detection."
            )
        exit()

    # Import Lightroom's own rating/pick/reject state (Lightroom-wins), from
    # the plug-in's exported JSON (Step 5a's `facet-lightroom-state` format).
    if args.import_lightroom:
        from processing.lightroom_sync import (
            InvalidLightroomStateFile,
            import_lightroom_state,
            validate_lightroom_state,
        )

        cfg = ScoringConfig(args.config, validate=False).config
        multi_user = has_accounts(cfg)
        if multi_user and not args.user:
            logger.error(
                "Multi-user install: --import-lightroom requires --user NAME "
                "to know whose ratings to write.")
            exit(ERROR_EXIT_CODE)
        _config_path, user_id = _resolve_trainer_cli_context(args)

        try:
            with open(args.import_lightroom, 'r', encoding='utf-8-sig') as f:
                data = json.load(f)
            records = validate_lightroom_state(data)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, InvalidLightroomStateFile) as e:
            logger.error("Invalid Lightroom state file: %s", e)
            exit(ERROR_EXIT_CODE)

        # per_user is resolved HERE, from the config that just validated
        # `user_id`, and passed explicitly rather than letting
        # import_lightroom_state re-derive it from api.config.is_multi_user_enabled(),
        # which reads default_config_path()/$FACET_CONFIG -- a different file
        # from --config on a library carrying its own scoring_config.json.
        # That split let a validated multi-user write land in the GLOBAL
        # photos columns instead of user_preferences (I4).
        result = import_lightroom_state(args.db, records, user_id=user_id, per_user=multi_user)
        print(f"matched={result.matched} unmatched={result.unmatched} changed={result.changed}")
        exit()

    # Bare --resume needs a run with reusable directories; --retry-failed
    # needs none at all because its worklist comes from the database.
    resumed_run = None
    if args.resume:
        from processing.scan_state import get_last_resumable_run, recorded_scan_directories
        stale_seconds = scan_stale_seconds(ScoringConfig(args.config, validate=False).config)
        require_directories = not (args.photo_paths or args.retry_failed or args.retry_plan)
        resumed_run = get_last_resumable_run(args.db, stale_seconds, require_directories=require_directories)
        if not args.photo_paths:
            if not resumed_run:
                if require_directories:
                    logger.error("No interrupted or failed scan run with recorded photo paths found to resume. "
                                 "Supply paths explicitly, or use --retry-failed to retry individual failed files.")
                else:
                    logger.error("No interrupted or failed scan run found to resume")
                exit(ERROR_EXIT_CODE)
            args.photo_paths = recorded_scan_directories(resumed_run['args_json'])
            if resumed_run.get('status') == 'running':
                logger.info("Resuming hard-crashed scan run #%d (last heartbeat %s)",
                            resumed_run['id'], resumed_run.get('heartbeat_at') or resumed_run['started_at'])
            else:
                logger.info("Resuming scan run #%d (%s)", resumed_run['id'], resumed_run['started_at'])

    if not args.photo_paths and not args.retry_failed and not args.retry_plan:
        logger.error("photo_paths is required unless using --recompute-average or --compute-recommendations")
        parser.print_help()
        exit(ERROR_EXIT_CODE)

    # Watch mode: long-running daemon spawning incremental scans on changes
    if args.watch:
        # The more specific refusal first: `--watch --retry-failed` with no path
        # is a worklist misuse, not a missing path.
        if args.retry_failed or args.retry_plan:
            logger.error("--watch scans are incremental; --retry-failed and "
                         "--retry-plan are one-shot worklists and cannot be combined with --watch")
            exit(ERROR_EXIT_CODE)
        # An empty path list would watch nothing and never fire.
        if not args.photo_paths:
            logger.error("--watch needs at least one photo path to watch")
            exit(ERROR_EXIT_CODE)
        from processing.watcher import run_watch_loop
        scanning_settings = ScoringConfig(args.config, validate=False).get_scanning_settings()

        def list_photos(roots, folders=None):
            # Read again each time, as every scan does: what a scan skips may have changed.
            nonlocal scanning_settings
            try:
                scanning_settings = ScoringConfig(args.config, validate=False).get_scanning_settings()
            except (OSError, ValueError) as error:
                logger.warning("Listing the folders with the last scanning settings: %s", error)
            return _gather_scan_files(roots, scanning_settings, folders=folders)

        def library_job():
            holder = library_job_holder(args.db)
            return library_job_conflict_message(holder) if holder else None

        # Giving up after consecutive failures is a fault, not a clean stop:
        # supervisors (and --watch's own restart story) need a non-zero exit.
        watch_ok = run_watch_loop(
            [str(Path(p).resolve()) for p in args.photo_paths],
            db_path=args.db,
            config_path=args.config,
            debounce_seconds=args.watch_debounce,
            extra_scan_args=_watch_scan_args(args),
            # --force re-scores every file under the watched roots, so it runs
            # once at startup; each later change scan stays incremental.
            initial_scan_args=['--force'] if args.force else None,
            list_photos=list_photos,
            poll_seconds=args.watch_poll,
            library_job=library_job,
        )
        exit(SUCCESS_EXIT_CODE if watch_ok else ERROR_EXIT_CODE)

    lock = _acquire_library_lock(args, LIBRARY_JOB_SCAN) if _scan_writes_to_library(args) else None
    try:
        ok = _run_scan(args, resumed_run)
        if not ok:
            # An interrupted scan must not exit 0: wrapper scripts and --watch
            # read the exit status.
            if args.auto_cull:
                logger.warning("Scan did not complete; cull skipped.")
            exit(INTERRUPTED_EXIT_CODE)
        if args.auto_cull:
            _run_auto_cull_cli(args, args.photo_paths, lock_held=True)
    finally:
        if lock is not None:
            lock.release()


_CSV_COLUMNS = (
    ('path', 'filename', 'date_taken', 'category') + JSON_LEGACY_SCORE_COLUMNS
    + ('tags', 'camera_model', 'lens_model')
)


def _refuse_db_alias(output_file, db_path):
    """True when output_file is the source database or its -wal/-shm/-journal."""
    from db.maintenance import paths_overlap, sqlite_file_family
    return paths_overlap({Path(output_file).resolve()}, sqlite_file_family(db_path))


def _json_safe(value):
    """NULL for what JSON cannot carry: non-finite floats and BLOBs."""
    if isinstance(value, (bytes, bytearray, memoryview)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _export_rows(conn, columns):
    """``columns`` of every photo, best first."""
    select = f"SELECT {', '.join(columns)} FROM photos ORDER BY aggregate DESC"
    if 'dynamic_range_stops' not in columns or not refill_pending(conn):
        yield from conn.execute(select)
        return
    # Not upgraded yet, or stopped half-way: the column would mix the old scale with the new one.
    with dynamic_range_function(conn):
        yield from conn.execute(select.replace(
            'dynamic_range_stops', 'stored_dynamic_range(histogram_data) AS dynamic_range_stops'))


def write_json_export(conn, stream):
    """Write stored scores row by row, preserving the legacy JSON envelope.

    Optional metrics absent from older schemas are omitted, whereas stored NULL,
    zero, and text values are emitted verbatim. Non-finite floats and BLOBs are
    emitted as null. No model calls are used.
    """
    available = {row[1] for row in conn.execute('PRAGMA table_info(photos)')}
    score_columns = tuple(dict.fromkeys(
        JSON_LEGACY_SCORE_COLUMNS
        + tuple(column for column in JSON_SCORE_COLUMNS if column in available)
    ))
    metadata = ('path', 'filename', 'date_taken', 'category', 'tags', 'camera_model', 'lens_model')
    encoder = json.JSONEncoder(indent=2, allow_nan=False)
    stream.write('{\n  "photos": [')
    count = 0
    for row in _export_rows(conn, metadata + score_columns):
        photo = {
            'path': _json_safe(row['path']), 'filename': _json_safe(row['filename']),
            'date_taken': _json_safe(row['date_taken']), 'category': _json_safe(row['category']),
            'scores': {column: _json_safe(row[column]) for column in score_columns},
            'tags': _json_safe(row['tags']), 'camera_model': _json_safe(row['camera_model']),
            'lens_model': _json_safe(row['lens_model']),
        }
        stream.write(',\n' if count else '\n')
        stream.write('    ')
        for chunk in encoder.iterencode(photo):
            stream.write(chunk.replace('\n', '\n    '))
        count += 1
    if count:
        stream.write('\n  ')
    stream.write('],\n  "count": ' + str(count) + '\n}')
    return count


if __name__ == '__main__':
    main()
