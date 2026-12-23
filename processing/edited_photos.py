"""Find the photos that were edited or replaced under their stored path.

A scan knows a photo by its path, so it would keep the old scores of such a file for good.
The hint is a file size other than the stored one, which the folder listing gives. A new size
does not mean a new picture: many programs, Facet too, write ratings and keywords into the
file. So each file with a new size is decoded and compared with its stored thumbnail. The same
picture only gets its size stored; another one is scored again. A RAW file that lost more than
``RAW_SIZE_TOLERANCE`` but shows the same picture was probably cut short: it keeps its stored size
and is checked again by each scan. Whatever scan or face pass then replaces the faces of an edited
photo asks ``shows_another_picture`` how to give the names back.

Not noticed: another picture of exactly the same size in bytes, and a photo whose stored size
is NULL (a row from before Facet stored sizes, see ``--backfill-exif-meta``).
"""

import io
import logging
import os
import sqlite3
import time
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from enum import Enum

from db import get_connection
from db.maintenance import downsized_jpeg
from db.thumbnails import thumbnail_sql
from processing.progress import emit_progress
from utils.image_loading import RAW_EXTENSIONS, load_display_image
from utils.image_transforms import generate_photo_thumbnail, thumbnail_has_signal

logger = logging.getLogger("facet.edited_photos")

# A file changed this recently may still be written: a copy can have its final size long
# before its content.
SETTLE_SECONDS = 10
# Photos checked between two commits, so a stopped check goes on from there.
BATCH_PHOTOS = 200
CHECK_WORKERS = 4
# Largest difference (0-255) of an 8x8 block between two thumbnails of one picture. A metadata
# write gives 0 and saving a JPEG again up to 6; 0.1 stop of exposure gives 6 to 12, nearly always over 6.
SAME_BLOCK_TOLERANCE = 6
# Perceptual hash distance above which two pictures show something else, not one edited photo.
SAME_SCENE_DISTANCE = 10
# A RAW file that grew by more was scored while its copy was cut off: its preview lies in front,
# so it shows the whole picture then too. Metadata adds up to 4 KB.
RAW_METADATA_BYTES = 32 * 1024
# A RAW file may lack this much of its scanned size: rewriting its metadata, as Facet does
# too, can drop some padding. Real files cut by this much gave nearly the same face crops.
RAW_SIZE_TOLERANCE = 8 * 1024

# What Facet derived from the picture and a rescan does not write. The passes that fill these
# columns look for NULL. Kept: the caption and 'not_junk', which can be the user's own.
_FORGET_SQL = (
    "UPDATE photos SET narrative_moment = NULL, narrative_moment_confidence = NULL, "
    "junk_kind = CASE WHEN junk_kind = 'not_junk' THEN junk_kind END, ocr_text = NULL, "
    "vlm_critique = NULL, vlm_critique_translated = NULL, dominant_hue = NULL, color_temp = NULL, "
    "distortion_attributes = NULL, skin_tone_delta = NULL, skin_tone_cast = NULL, "
    "aesthetic_clip = NULL, eyes_open_score = NULL, expression_score = NULL WHERE path = ?"
)


_SIZES_SQL = "SELECT path, file_size FROM photos"  # read from idx_file_size alone


def raw_is_cut_short(path, file_size, scanned_size):
    """Whether the RAW file at ``path`` lost more than metadata since the scan that stored ``scanned_size``."""
    return os.path.splitext(path)[1].lower() in RAW_EXTENSIONS and file_size < scanned_size - RAW_SIZE_TOLERANCE


class _Found(Enum):
    SAME = 'same picture'
    EDITED = 'edited'
    UNSETTLED = 'unreadable or still being written'


def same_picture(row, path, file_size, dimensions, thumbnail):
    """Whether a file with a new size still shows the picture that was scored for ``row``.

    ``row`` holds the stored ``file_size``, ``image_width``, ``image_height`` and
    ``thumbnail``. The other arguments describe the file now, with the ``thumbnail`` made from
    a full decode: one at reduced scale gives another thumbnail than the scan made.
    """
    from PIL import Image, ImageChops

    # Size 0: a refresh already stored the thumbnail of another picture.
    if row['file_size'] == 0 or row['thumbnail'] is None:
        return False
    try:
        stored = Image.open(io.BytesIO(row['thumbnail'])).convert('RGB')
    except OSError:  # nothing to compare with
        return False
    shown = Image.open(io.BytesIO(thumbnail)).convert('RGB')
    if os.path.splitext(path)[1].lower() in RAW_EXTENSIONS:
        # No program changes the picture of a RAW file, and an older Facet may have made its
        # thumbnail from another render: only the scene and the size tell.
        import imagehash  # not part of a viewer-only install

        same_scene = imagehash.phash(stored) - imagehash.phash(shown) <= SAME_SCENE_DISTANCE
        return same_scene and file_size - row['file_size'] <= RAW_METADATA_BYTES
    known_size = row['image_width'] and row['image_height']
    # Other dimensions: stored face boxes and sharpness belong to the old ones.
    if known_size and dimensions != (row['image_width'], row['image_height']):
        return False
    smaller = downsized_jpeg(thumbnail, max(stored.size))  # a viewer export stores smaller ones
    if smaller:
        shown = Image.open(io.BytesIO(smaller)).convert('RGB')
    if shown.size != stored.size:
        return False
    blocks = ImageChops.difference(stored.reduce(8), shown.reduce(8))
    return max(high for _, high in blocks.getextrema()) <= SAME_BLOCK_TOLERANCE


_OTHER_SIZE_SQL = (
    f"SELECT file_size, image_width, image_height, {thumbnail_sql()} AS thumbnail FROM photos "
    "WHERE path = ? AND file_size != ?"
)
_HAS_NAME_SQL = (
    " AND EXISTS (SELECT 1 FROM faces JOIN persons ON persons.id = faces.person_id "
    "WHERE faces.photo_path = photos.path AND faces.is_manual = 0 AND persons.name IS NOT NULL)"
)


def shows_another_picture(conn, path, file_size, dimensions, thumbnail: Callable[[], bytes], only_named=True):
    """Whether the stored row of ``path`` belongs to another picture than the file shows now.

    For whoever replaces the faces or the thumbnail of a photo, before the new size and thumbnail
    are stored. Costs one lookup, and no picture is compared, unless the file has another size than
    the stored one and, with ``only_named``, a named person is on the photo. The other arguments
    describe the file, as in ``same_picture``; ``thumbnail`` is called only then.
    """
    cursor = conn.cursor()
    cursor.row_factory = sqlite3.Row
    row = cursor.execute(_OTHER_SIZE_SQL + _HAS_NAME_SQL * only_named, (path, file_size)).fetchone()
    return row is not None and not same_picture(row, path, file_size, dimensions, thumbnail())


def _compare(path, row):
    """What the file at ``path`` shows, against what is stored in ``row``."""
    image = load_display_image(path, sequence_kind=row['sequence_kind'])
    if image is None:
        return _Found.UNSETTLED
    shown = generate_photo_thumbnail(image)
    # A cut or damaged file can decode into a black frame.
    if not thumbnail_has_signal(shown) and thumbnail_has_signal(row['thumbnail']):
        return _Found.UNSETTLED
    size = os.path.getsize(path)
    if not same_picture(row, path, size, image.size, shown):
        return _Found.EDITED
    # A RAW cut short shows its whole preview. Its new size must not be stored: the larger one is
    # what keeps a face extraction from reading the cut picture.
    if raw_is_cut_short(path, size, row['file_size']):
        logger.warning("%s is smaller than when it was scored but shows the same picture: it was probably cut "
                       "short by a copy that stopped. If the file is complete, scan its folder with --force.", path)
        return _Found.UNSETTLED
    return _Found.SAME


def _check(row):
    """``(path, what was found, size of the file)`` for one photo with a new size."""
    path = row['path']
    try:
        if os.stat(path).st_size == row['file_size']:  # the listing was out of date
            return path, _Found.SAME, row['file_size']
        found = _compare(path, row)
        after = os.stat(path)
    except Exception as error:  # a drive that went away, a broken file, a decode that hangs
        logger.warning("Cannot read %s: %s", path, error)
        return path, _Found.UNSETTLED, None
    if abs(time.time() - after.st_mtime) < SETTLE_SECONDS:  # a date in the future is no recent change
        found = _Found.UNSETTLED
    return path, found, after.st_size


def _resized(conn, sizes):
    """Paths of ``sizes`` whose stored size is another one."""
    unknown, resized = 0, []
    for path, stored in conn.execute(_SIZES_SQL):
        if path not in sizes:
            continue
        if stored is None:
            unknown += 1
        elif stored != sizes[path]:
            resized.append(path)
    if unknown:
        logger.info("%d photos have no stored file size, so an edit of them is not noticed. facet.py "
                    "--backfill-exif-meta stores it, but makes only later edits noticeable; photos edited "
                    "before that need a scan of their folder with --force.", unknown)
    return resized


def edited_photos(db_path: str, sizes: Mapping[str, int], dry_run: bool = False) -> set[str]:
    """The stored paths of ``sizes`` (path to size on disk) whose picture is another one now.

    Forgets what Facet derived from their old picture and a rescan does not write; what the user
    set by hand stays. A file that cannot be read, that was probably cut short, or that changed
    within the last seconds, keeps everything and is checked again by the next scan. ``dry_run``
    only counts the files.
    """
    with get_connection(db_path, row_factory=False) as conn:
        resized = _resized(conn, sizes)
    if not resized:
        return set()
    if dry_run:
        logger.info("The size of %d known files changed; a scan checks if their picture changed too.", len(resized))
        return set()
    logger.info("The size of %d known files changed; checking if their picture changed too.", len(resized))
    paths_of: dict[_Found, list[str]] = {found: [] for found in _Found}
    with ThreadPoolExecutor(CHECK_WORKERS) as pool:
        for start in range(0, len(resized), BATCH_PHOTOS):
            batch = resized[start:start + BATCH_PHOTOS]
            with get_connection(db_path) as conn:
                rows = conn.execute(
                    f"SELECT path, file_size, image_width, image_height, sequence_kind, {thumbnail_sql()} AS thumbnail "
                    f"FROM photos WHERE path IN ({','.join('?' * len(batch))})", batch).fetchall()
            checked = list(pool.map(_check, rows))
            for path, found, _ in checked:
                paths_of[found].append(path)
            with get_connection(db_path, row_factory=False) as conn:
                conn.executemany("UPDATE photos SET file_size = ? WHERE path = ?",
                                 [(size, path) for path, found, size in checked if found is _Found.SAME])
                conn.executemany(_FORGET_SQL, [(path,) for path, found, _ in checked if found is _Found.EDITED])
                conn.commit()
            done = start + len(batch)
            emit_progress('gather', done, len(resized))
            if len(resized) > BATCH_PHOTOS:
                logger.info("Checked %d of %d files with a new size.", done, len(resized))
    logger.info("%d photos were edited or replaced and are scored again, %d kept their picture.",
                len(paths_of[_Found.EDITED]), len(paths_of[_Found.SAME]))
    if paths_of[_Found.UNSETTLED]:
        logger.warning("%d files cannot be read, were cut short or changed in the last %d seconds; they keep their scores and "
                       "the next scan checks them again.", len(paths_of[_Found.UNSETTLED]), SETTLE_SECONDS)
    return set(paths_of[_Found.EDITED])
