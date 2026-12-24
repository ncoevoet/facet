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
  a folder that could not be listed or does not hold the photo), or a file type a
  companion does not apply to (RAW, PNG, ...). Matches neither side of the filter.
* ``''``    -- checked: the photo was listed and no RAW beside it.
* a name    -- the companion's file name as it is on disk (``DSC07625.ARW``).

The stem and extension match in any letter case, as the scan's pairing does
(``facet._pair_key``), because the column reports the RAW a scan skipped. The
RAW download probes exact names (``api.raw_processing._find_companion_raw_cached``,
``api.related_files``): on a case-sensitive file system it can miss a pair, such
as ``img_1.jpg`` and ``IMG_1.ARW``, that this column reports. With several RAWs of
one stem in the same letter case (``.ARW`` and ``.DNG``) both take the first by
extension.
"""

import logging
import os
from typing import Iterable, Mapping, NamedTuple, Optional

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

# Photos per batch: folders listed before their answers are written, rows written per commit.
BATCH_PHOTOS = 2000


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
        return "raw_companion > ''", []
    if value == 'no':
        # A bound value, so that api.page_query recognises the term: most photos match it.
        return "raw_companion = ?", ['']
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


class FolderListing(NamedTuple):
    """What the listing of one folder says about its RAW companions; names and stems in lower case."""

    photos: set[str]                # its JPEG/HEIF files
    raws: dict[str, Optional[str]]  # stem -> the RAW's name on disk; None = cannot tell if it is a file

    def companion_of(self, path: str) -> Optional[str]:
        """The RAW beside ``path``, ``''`` for none; None when the listing does not hold the photo itself.

        A mount point without its drive lists as an empty folder: that says nothing about the photo.
        """
        stem, ext = _stem_ext(os.path.basename(path))
        return self.raws.get(stem, '') if stem + ext in self.photos else None


def read_listing(entries: Iterable[os.DirEntry]) -> FolderListing:
    """The ``FolderListing`` of one folder's entries.

    The type comes with the listing (``DirEntry``), so only a link costs a stat.
    """
    listing = FolderListing(set(), {})
    candidates = []
    for entry in entries:
        stem, ext = _stem_ext(entry.name)
        if ext in COMPANION_SOURCE_EXTENSIONS:
            listing.photos.add(stem + ext)
        elif ext in RAW_EXTENSIONS:
            candidates.append((ext, entry.name, stem, entry))
    raws = listing.raws
    for _ext, name, stem, entry in sorted(candidates, key=lambda candidate: candidate[:2]):
        try:
            if entry.is_file() and raws.get(stem) is None:
                raws[stem] = name
        except OSError as e:
            logger.debug("Cannot tell whether %s is a file: %s", name, e)
            raws.setdefault(stem, None)
    return listing


def find_raw_companions(paths: Iterable[str],
                        listings: Optional[Mapping[str, FolderListing]] = None) -> dict[str, Optional[str]]:
    """For each JPEG/HEIF path, the file name of a same-stem RAW beside it.

    Returns ``{path: name | '' | None}`` for the JPEG/HEIF paths only (other
    types are absent). ``listings`` holds the folders the caller has listed already;
    each other folder is listed once (``os.scandir``; no image is opened). A directory
    named like a RAW does not count. A folder that cannot be listed (a NAS share
    offline), or that does not hold the photo, answers ``None`` = unknown, never
    ``''``: an unreachable share must not mark the whole library "no companion".
    So does a RAW whose type cannot be read, for its own stem.
    """
    result: dict[str, Optional[str]] = {}
    for folder, folder_paths in _sources_by_folder(paths).items():
        listing = listings.get(folder) if listings else None
        if listing is None:
            try:
                with os.scandir(folder) as entries:
                    listing = read_listing(entries)
            except OSError as e:
                logger.debug("Cannot list %s for RAW companions: %s", folder, e)
                listing = FolderListing(set(), {})
        for path in folder_paths:
            result[path] = listing.companion_of(path)
    return result


# Library-wide, and answered from idx_gallery_raw_companion alone: on an upgraded library
# the column lies behind the embedding, so reading the rows would walk the whole table.
STORED_SELECT = "SELECT path, raw_companion FROM photos"


def record_raw_companions(conn, companions: Mapping[str, Optional[str]],
                          stored: Optional[Iterable[tuple[str, Optional[str]]]] = None) -> int:
    """Write known companion values onto EXISTING rows; return how many rows changed.

    ``None`` (unknown) is never written over a known value. Paths with no row
    are no-ops (a new file gets its value through the scan's upsert instead).
    ``stored`` holds ``(path, value)`` as the library has them, when the caller has read them.
    Only the rows that differ are written, with a commit after every ``BATCH_PHOTOS``: a first
    scan of a large library must not lock out a rating saved in the viewer meanwhile.
    """
    rows = conn.execute(STORED_SELECT) if stored is None else stored
    changes = [(companions[path], path) for path, value in rows
               if companions.get(path) is not None and companions[path] != value]
    for start in range(0, len(changes), BATCH_PHOTOS):
        conn.executemany("UPDATE photos SET raw_companion = ? WHERE path = ?", changes[start:start + BATCH_PHOTOS])
        conn.commit()
    return len(changes)


def backfill_raw_companions(db_path, folder: str = '', verbose: bool = True) -> dict[str, int]:
    """Fill ``photos.raw_companion`` for existing JPEG/HEIF rows by listing their folders.

    Reads no image: one ``os.scandir`` per folder. A batch ends with a folder, so a stopped
    run keeps what it wrote. Idempotent (rows already holding the right value are not
    rewritten). ``folder`` limits it to the photos at or under that folder.
    Returns counts ``{'checked', 'with_raw', 'without_raw', 'unknown', 'updated'}``.
    """
    from db.connection import get_connection
    from processing.xmp_export import build_root_filter

    # Resolved as a scan resolves it: stored paths never go through a link to the folder.
    where, params = build_root_filter(os.path.realpath(folder)) if folder else ('', [])
    with get_connection(db_path, row_factory=False) as conn:
        stored = dict(conn.execute(f'{STORED_SELECT} {where}', params))
    by_folder = _sources_by_folder(stored)
    total = sum(map(len, by_folder.values()))
    counts = {'checked': 0, 'with_raw': 0, 'without_raw': 0, 'unknown': 0, 'updated': 0}

    def record(paths):
        companions = find_raw_companions(paths)
        for value in companions.values():
            counts['unknown' if value is None else 'with_raw' if value else 'without_raw'] += 1
        with get_connection(db_path, row_factory=False) as conn:
            counts['updated'] += record_raw_companions(conn, companions, [(path, stored[path]) for path in paths])
        counts['checked'] += len(paths)
        if verbose:
            logger.info("RAW companions: checked %d of %d photos...", counts['checked'], total)

    batch: list[str] = []
    for folder_paths in by_folder.values():
        batch += folder_paths
        if len(batch) >= BATCH_PHOTOS:
            record(batch)
            batch = []
    if batch:
        record(batch)
    if verbose:
        logger.info(
            "RAW companions: %d JPEG/HEIF photos checked, %d with a RAW beside them, "
            "%d without, %d unknown (folder unreachable, or the photo is not in it); %d rows updated.",
            counts['checked'], counts['with_raw'], counts['without_raw'],
            counts['unknown'], counts['updated'])
    return counts
