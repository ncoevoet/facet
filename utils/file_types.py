"""A photo's file type and its same-stem RAW companion.

Two gallery filters read these:

* **File type** (``file_type``): JPEG / RAW / HEIF / other, derived from the
  extension of ``photos.path`` with the scanner's own extension sets
  (``utils.image_loading``), so nothing here can drift from what a scan collects.
* **Has RAW companion** (``raw_companion``): a JPEG or HEIF row whose folder
  also holds a RAW of the same stem. When both exist the scan scores only the
  JPEG/HEIF and skips the RAW (``RAW paired w/ JPEG (skipped)``), so without this
  column the RAW is invisible to the library.

``photos.raw_companion`` is derived from disk, never set by a user, so it lives
on ``photos`` and is rewritten by every scan of the folder:

* ``NULL``  -- unknown: never checked (a row scanned before the column existed,
  a folder that could not be listed), or a file type a companion does not apply
  to (RAW, PNG, ...). Matches neither side of the filter.
* ``''``    -- checked, no RAW beside it.
* a name    -- the companion's file name as it is on disk (``DSC07625.ARW``).

The stem and extension match in any letter case, as the scan's pairing does
(``facet._pair_key``), because the column reports the RAW a scan skipped. The
RAW download probes exact names (``api.raw_processing._find_companion_raw_cached``,
``api.related_files``): on a case-sensitive file system it can miss a pair, such
as ``img_1.jpg`` and ``IMG_1.ARW``, that this column reports.
"""

import logging
import os
from typing import Iterable, Optional

from utils.image_loading import JPEG_EXTENSIONS, KNOWN_HEIF_EXTENSIONS, RAW_EXTENSIONS

logger = logging.getLogger("facet.file_types")

# The container sets, not the decoder-gated HEIF_EXTENSIONS: a stored row's
# type is a fact about its name, whatever this install can decode today.
FILE_TYPE_EXTENSIONS = {
    'jpeg': JPEG_EXTENSIONS,
    'raw': RAW_EXTENSIONS,
    'heif': KNOWN_HEIF_EXTENSIONS,
}
# 'other' is every extension none of the sets above names (PNG, TIFF, WebP, ...).
FILE_TYPES = ('jpeg', 'raw', 'heif', 'other')

# The rows a RAW can stand behind: the scan pairs a RAW with a same-stem JPEG or HEIF.
COMPANION_SOURCE_EXTENSIONS = JPEG_EXTENSIONS | KNOWN_HEIF_EXTENSIONS

RAW_COMPANION_VALUES = ('yes', 'no')


def parse_file_types(value) -> list[str]:
    """The valid file types in a comma-separated filter value, in canonical order.

    Unknown tokens are dropped, the way the gallery drops an unknown ``color_temp``.
    """
    if not value:
        return []
    given = {token.strip().lower() for token in str(value).split(',')}
    return [t for t in FILE_TYPES if t in given]


def _extension_likes(extensions) -> list[str]:
    # LIKE is ASCII case-insensitive in SQLite (case_sensitive_like is never set),
    # so '%.jpg' matches DSC.JPG too. No extension holds a LIKE wildcard.
    return [f'%{ext}' for ext in sorted(extensions)]


def file_type_clause(types: list[str]) -> tuple[Optional[str], list[str]]:
    """``(sql, params)`` matching rows whose path is any of ``types``; ``(None, [])`` for none.

    'other' is the negation of all three known sets, so the four types partition
    the library: every row matches exactly one.
    """
    if not types:
        return None, []
    parts, params = [], []
    for t in types:
        if t == 'other':
            likes = [like for exts in FILE_TYPE_EXTENSIONS.values() for like in _extension_likes(exts)]
            parts.append('(' + ' AND '.join('path NOT LIKE ?' for _ in likes) + ')')
        else:
            likes = _extension_likes(FILE_TYPE_EXTENSIONS[t])
            parts.append('(' + ' OR '.join('path LIKE ?' for _ in likes) + ')')
        params.extend(likes)
    return '(' + ' OR '.join(parts) + ')', params


def raw_companion_clause(value) -> tuple[Optional[str], list]:
    """``(sql, params)`` for the Has-RAW-companion filter; ``(None, [])`` when unset or invalid.

    NULL (unknown) matches neither ``yes`` nor ``no``.
    """
    if value == 'yes':
        return "(raw_companion IS NOT NULL AND raw_companion != '')", []
    if value == 'no':
        return "raw_companion = ''", []
    return None, []


def _stem_ext(name: str) -> tuple[str, str]:
    stem, ext = os.path.splitext(name)
    return stem.lower(), ext.lower()


def _sources_by_folder(paths: Iterable[str]) -> dict[str, list[str]]:
    """The JPEG/HEIF paths among ``paths``, grouped by folder."""
    by_folder: dict[str, list[str]] = {}
    for path in paths:
        if os.path.splitext(path)[1].lower() in COMPANION_SOURCE_EXTENSIONS:
            by_folder.setdefault(os.path.dirname(path), []).append(path)
    return by_folder


def _raws_in(folder: str) -> dict[str, Optional[str]]:
    """``{stem: first RAW file name}`` of ``folder``; ``None`` when no RAW of the stem is known to be a file.

    The type comes with the listing (``DirEntry``), so only a link costs a stat.
    """
    raws: dict[str, Optional[str]] = {}
    with os.scandir(folder) as entries:
        candidates = sorted((entry for entry in entries if _stem_ext(entry.name)[1] in RAW_EXTENSIONS),
                            key=lambda entry: entry.name)
    for entry in candidates:
        stem = _stem_ext(entry.name)[0]
        try:
            if entry.is_file() and raws.get(stem) is None:
                raws[stem] = entry.name
        except OSError as e:
            logger.debug("Cannot tell whether %s in %s is a file: %s", entry.name, folder, e)
            raws.setdefault(stem, None)
    return raws


def find_raw_companions(paths: Iterable[str]) -> dict[str, Optional[str]]:
    """For each JPEG/HEIF path, the file name of a same-stem RAW beside it.

    Returns ``{path: name | '' | None}`` for the JPEG/HEIF paths only (other
    types are absent). Each distinct folder is listed once (``os.scandir``; no
    image is opened), and a directory named like a RAW does not count. A folder
    that cannot be listed (a NAS share offline) answers ``None`` = unknown for its
    paths, never ``''``: an unreachable share must not mark the whole library "no
    companion". So does a RAW whose type cannot be read, for its own stem.
    With several RAWs of one stem (``.ARW`` and ``.DNG``) the first by name wins.
    """
    result: dict[str, Optional[str]] = {}
    for folder, folder_paths in _sources_by_folder(paths).items():
        try:
            raws = _raws_in(folder)
        except OSError as e:
            logger.debug("Cannot list %s for RAW companions: %s", folder, e)
            result.update(dict.fromkeys(folder_paths))
            continue
        for path in folder_paths:
            result[path] = raws.get(_stem_ext(os.path.basename(path))[0], '')
    return result


_RECORD_SQL = "UPDATE photos SET raw_companion = ? WHERE path = ? AND raw_companion IS NOT ?"


def record_raw_companions(conn, companions: dict[str, Optional[str]]) -> int:
    """Write known companion values onto EXISTING rows; return how many rows changed.

    ``None`` (unknown) is never written over a known value. Paths with no row
    are no-ops (a new file gets its value through the scan's upsert instead).
    The caller commits.
    """
    payload = [(value, path, value) for path, value in companions.items() if value is not None]
    if not payload:
        return 0
    before = conn.total_changes
    conn.executemany(_RECORD_SQL, payload)
    return conn.total_changes - before


# The backfill's one library-wide read: ``path`` only, which the PRIMARY KEY's
# autoindex covers, so it never walks the BLOB columns' overflow pages.
BACKFILL_SELECT = "SELECT path FROM photos"


def backfill_raw_companions(db_path, path_prefix: str = '', batch_size: int = 2000,
                            verbose: bool = True) -> dict[str, int]:
    """Fill ``photos.raw_companion`` for existing JPEG/HEIF rows by listing their folders.

    Reads no image: one ``os.scandir`` per folder, however many batches its rows
    fill; rows are written ``batch_size`` at a time. Idempotent (rows already
    holding the right value are not rewritten). ``path_prefix`` is compared as text:
    ``/photos/a`` also takes ``/photos/archive``, ``/photos/a/`` only that folder.
    Returns counts ``{'checked', 'with_raw', 'without_raw', 'unknown', 'updated'}``.
    """
    from db.connection import get_connection

    with get_connection(db_path) as conn:
        by_folder = _sources_by_folder(
            row[0] for row in conn.execute(BACKFILL_SELECT) if row[0].startswith(path_prefix))

    total = sum(map(len, by_folder.values()))
    counts = {'checked': 0, 'with_raw': 0, 'without_raw': 0, 'unknown': 0, 'updated': 0}

    def record(batch):
        for _, value in batch:
            counts['unknown' if value is None else 'with_raw' if value else 'without_raw'] += 1
        with get_connection(db_path) as conn:
            counts['updated'] += record_raw_companions(conn, dict(batch))
            conn.commit()
        counts['checked'] += len(batch)
        if verbose:
            logger.info("RAW companions: checked %d of %d photos...", counts['checked'], total)

    pending: list[tuple[str, Optional[str]]] = []
    for folder_paths in by_folder.values():
        pending.extend(find_raw_companions(folder_paths).items())
        while len(pending) >= batch_size:
            record(pending[:batch_size])
            del pending[:batch_size]
    if pending:
        record(pending)
    if verbose:
        logger.info(
            "RAW companions: %d JPEG/HEIF photos checked, %d with a RAW beside them, "
            "%d without, %d unknown (folder unreachable); %d rows updated.",
            counts['checked'], counts['with_raw'], counts['without_raw'],
            counts['unknown'], counts['updated'])
    return counts
