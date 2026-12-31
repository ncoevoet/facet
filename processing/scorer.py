"""
Facet scoring engine.

Facet class and supporting functions extracted from facet.py.
"""
from collections import deque
from collections.abc import Iterable, Iterator
from typing import Any
import array
import os
import sys
import time
import sqlite3
import math

# Ensure the script's directory is in Python path for local imports
# This allows running the script from any directory
_project_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_dir not in sys.path:
    sys.path.insert(0, _project_dir)

import numpy as np
import warnings
import json
import logging
import functools
import itertools
import re as _re
from operator import mul
from pathlib import Path
import licensing
from int_affinity import storable_int
from licensing import LicenceError
from db import init_database, get_connection
from db.render_version import DISPLAY_RENDER_VERSION
from db.manual_faces import validate_review_paths, apply_review_states
from db.embedding_space import SFACE_MODEL, active_embedding_model
from db.person_carry_over import forget_face_places, replace_photo_faces
from db.person_centroids import recompute_person_centroids
from db.schema import FACES_UPSERT_SQL, IQA_SCAN_FINGERPRINT_SQL, face_upsert_row
from db.scoring_overrides import get_photo_scoring_overrides
from db.camera_dates import dates_after_reset, fill_camera_dates
from db.tags import sync_photo_tags
from db.thumbnails import get_thumbnail, save_thumbnails, thumbnail_sql
from db.vec import sync_vec_batch
from exiftool.exiftool_batch import EXIF_META_COLUMNS, clamp_exif_domains, clean_exif_text
from processing.progress import emit_progress
from processing.edited_photos import shows_another_picture
from processing.scan_state import filter_unscanned_paths
from utils.cpu_limit import usable_cores
from utils.exiftool_process import run_exiftool_once
from utils.histogram import unpack_histogram
from utils.image_bounds import LIQE_MIN_SHORT_SIDE, liqe_input_too_small
from utils.pil_preprocessing import keep_channels_last
from utils.prepare_ahead import note_error
from utils.selection import LEAD_SCORE_COLUMNS_SQL, decisions_sql, maybe_decided_sql


# The histogram's 256 levels on a 0-1 scale.
_LUMA_LEVELS = [level / 255.0 for level in range(256)]


# A row that predates date_added inherits its old scanned_at: SET reads the stored row.
DATE_ADDED_NOW_SQL = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"
DATE_ADDED_KEEP_SET = ("date_added=COALESCE(photos.date_added, "
                       "replace(photos.scanned_at, ' ', 'T') || 'Z', excluded.date_added)")


# A full save keeps the stored Q-ReAlign score only when the model was not planned for this run
# (``:qrealign_planned``) and the picture is the one that was scored: same perceptual hash and same
# file size (a row from before file_size existed has none to compare).
QREALIGN_KEEP_SET = (
    "qrealign_score=COALESCE(excluded.qrealign_score, CASE WHEN NOT :qrealign_planned"
    " AND photos.phash = excluded.phash"
    " AND COALESCE(photos.file_size, excluded.file_size) IS excluded.file_size"
    " THEN photos.qrealign_score END)")


def _manual_override_set(c):
    """``SET`` fragment for column ``c``: a hand-set GPS or capture date survives a rescan, and
    ``date_added`` is only ever filled and an unknown ``raw_companion`` (the folder could not be
    listed) leaves the known one."""
    if c == 'date_added':
        return DATE_ADDED_KEEP_SET
    if c == 'raw_companion':
        return f"{c}=COALESCE(excluded.{c}, photos.{c})"
    if c in ('gps_latitude', 'gps_longitude'):
        return f"{c}=CASE WHEN photos.gps_manually_set=1 THEN photos.{c} ELSE excluded.{c} END"
    if c in ('date_taken', 'date_manually_set'):
        return f"{c}=CASE WHEN photos.date_manually_set=1 THEN photos.{c} ELSE excluded.{c} END"
    return f"{c}=excluded.{c}"


@functools.lru_cache(maxsize=8)
def _photos_upsert(insert_sql):
    """Turn an ``INSERT OR REPLACE INTO photos (...)`` into an UPSERT.

    A re-scan (``--force``) must not destroy user data. ``INSERT OR REPLACE`` is
    DELETE-then-INSERT on a PK conflict, so with foreign keys ON it cascade-deletes
    the photo's faces, tags, comparisons, learned_scores and user_preferences, and
    the re-inserted row NULLs every column absent from the INSERT list (ratings,
    captions, moments, vlm_critique, …). The REPLACE-delete also desyncs the FTS
    index (its delete trigger only fires under recursive_triggers, which is off).

    Rewriting to ``INSERT … ON CONFLICT(path) DO UPDATE SET <scored columns>``
    keeps the row alive: no cascade, preserved columns survive, and the UPDATE
    fires the FTS update trigger correctly. The SET clause is derived from the
    INSERT's own column list, so it can never drift from it.
    """
    cols_match = _re.search(r'INTO\s+photos\s*\((.*?)\)\s*VALUES', insert_sql, _re.S | _re.I)
    columns = [c.strip() for c in cols_match.group(1).split(',')]
    updates = ', '.join(QREALIGN_KEEP_SET if c == 'qrealign_score' else _manual_override_set(c)
                        for c in columns if c != 'path')
    base = _re.sub(r'INSERT\s+OR\s+REPLACE\s+INTO\s+photos', 'INSERT INTO photos', insert_sql, flags=_re.I)
    return f"{base}\nON CONFLICT(path) DO UPDATE SET {updates}"


# Identity/EXIF columns inserted for a genuinely new file but never updated on
# conflict, so a restricted pass on an existing row leaves them (and scanned_at) alone.
_PARTIAL_CORE_COLUMNS = (
    'path', 'filename', 'image_width', 'image_height', 'date_taken',
    'camera_model', 'lens_model', 'iso', 'f_stop', 'shutter_speed',
    'focal_length', 'focal_length_35mm', 'gps_latitude', 'gps_longitude',
    'file_size', 'exposure_compensation', 'flash', 'white_balance', 'metering_mode',
    'exposure_mode', 'artist', 'copyright',
    'phash', 'config_version', 'raw_companion',
)


@functools.lru_cache(maxsize=64)
def _photos_partial_upsert(computed_columns):
    """Build a partial UPSERT that writes ONLY the columns a restricted pass computed.

    A ``--pass X`` / ``--recompute-*`` backfill runs one model, so only its
    columns should change. New identity/EXIF, ``scanned_at`` and
    ``render_version`` are inserted for a genuinely new file but excluded from the
    conflict update, so an existing row keeps everything the pass did not touch —
    no reset of ``scanned_at`` (``--force-since`` reads it), no NULLing of another pass's data, and no stamp claiming a
    thumbnail this pass never rebuilt. ``date_added`` is only ever filled, never
    replaced (``DATE_ADDED_KEEP_SET``).
    """
    insert_cols = list(_PARTIAL_CORE_COLUMNS) + list(computed_columns)
    placeholders = [f":{c}" for c in insert_cols] + ["datetime('now')", str(DISPLAY_RENDER_VERSION), DATE_ADDED_NOW_SQL]
    all_cols = insert_cols + ['scanned_at', 'render_version', 'date_added']
    updates = ', '.join([*(_manual_override_set(c) for c in computed_columns), DATE_ADDED_KEEP_SET])
    return (
        f"INSERT INTO photos ({', '.join(all_cols)}) "
        f"VALUES ({', '.join(placeholders)}) "
        f"ON CONFLICT(path) DO UPDATE SET {updates}"
    )

# Optional tqdm for progress bars
try:
    from tqdm import tqdm
except ImportError:
    # Fallback: simple pass-through iterator
    def tqdm(iterable, **kwargs):
        desc = kwargs.get('desc', '')
        if desc:
            logging.getLogger("facet.scorer").info("%s...", desc)
        return iterable

# Suppress standard warnings to keep the CLI output clean
warnings.filterwarnings('ignore')
logging.getLogger('exifread').setLevel(logging.ERROR)

# Import config module (lightweight, no cv2/torch dependency)
from config import ScoringConfig
from config.category_filter import _to_float, with_face_defaults

logger = logging.getLogger("facet.scorer")

# Import shared utilities (lightweight, no cv2/torch dependency)
from utils.path_cache import cached_resolve
from utils import (
    get_tag_params, detect_silhouette, tags_to_string,
    load_image_from_path, thumbnail_source,
)
from utils.image_transforms import generate_photo_thumbnail
from utils.photo_pixels import as_pil

# Lazy imports for image processing modules
cv2: Any = None
imagehash: Any = None
Image: Any = None
ExifTags: Any = None
BytesIO: Any = None
ThreadPoolExecutor: Any = None
as_completed: Any = None
TechnicalAnalyzer: Any = None
CompositionAnalyzer: Any = None
ImageCache: Any = None

# Lazy imports for GPU-dependent modules (torch, open_clip, batch_processor)
torch: Any = None
F: Any = None
open_clip: Any = None
BatchProcessor: Any = None
load_aesthetic_head: Any = None
score_aesthetic: Any = None

# Lazy imports for new model manager
ModelManager: Any = None
VLMCompositionAnalyzer: Any = None
SAMPNetScorer: Any = None

def _load_image_modules():
    """Load image processing modules only when needed."""
    global cv2, imagehash, Image, ExifTags, BytesIO, ThreadPoolExecutor, as_completed
    global TechnicalAnalyzer, CompositionAnalyzer, ImageCache
    if cv2 is None:
        import cv2 as _cv2
        import imagehash as _imagehash
        from PIL import Image as _Image, ExifTags as _ExifTags
        from io import BytesIO as _BytesIO
        from concurrent.futures import ThreadPoolExecutor as _ThreadPoolExecutor, as_completed as _as_completed
        from analyzers import TechnicalAnalyzer as _TechnicalAnalyzer
        from analyzers import CompositionAnalyzer as _CompositionAnalyzer
        from analyzers import ImageCache as _ImageCache
        cv2 = _cv2
        imagehash = _imagehash
        Image = _Image
        ExifTags = _ExifTags
        BytesIO = _BytesIO
        ThreadPoolExecutor = _ThreadPoolExecutor
        as_completed = _as_completed
        TechnicalAnalyzer = _TechnicalAnalyzer
        CompositionAnalyzer = _CompositionAnalyzer
        ImageCache = _ImageCache

def _load_gpu_modules():
    """Load torch and related modules only when needed."""
    global torch, F, open_clip, BatchProcessor, load_aesthetic_head, score_aesthetic
    if torch is None:
        # Import device policy first so the MPS fallback environment variable
        # is present before torch initialises its Metal backend.
        import utils.device  # noqa: F401
        import torch as _torch
        import torch.nn.functional as _F
        import open_clip as _open_clip
        from processing.batch_processor import BatchProcessor as _BatchProcessor
        from models.aesthetic_head import load_aesthetic_head as _load_aesthetic_head_fn
        from models.aesthetic_head import score_aesthetic as _score_aesthetic
        torch = _torch
        F = _F
        open_clip = _open_clip
        BatchProcessor = _BatchProcessor
        load_aesthetic_head = _load_aesthetic_head_fn
        score_aesthetic = _score_aesthetic


def _load_model_manager_modules():
    """Load model manager and related modules."""
    global ModelManager, VLMCompositionAnalyzer
    if ModelManager is None:
        from models.model_manager import ModelManager as _ModelManager
        from models.vlm_composition import VLMCompositionAnalyzer as _VLMCompositionAnalyzer
        ModelManager = _ModelManager
        VLMCompositionAnalyzer = _VLMCompositionAnalyzer


def _load_samp_net_module():
    """Load SAMP-Net composition scorer module."""
    global SAMPNetScorer
    if SAMPNetScorer is None:
        from models.samp_net import SAMPNetScorer as _SAMPNetScorer
        SAMPNetScorer = _SAMPNetScorer


# EXIF orientation to PIL transpose mapping
# See: https://exiftool.org/TagNames/EXIF.html#Orientation
EXIF_ROTATIONS = {
    2: 'FLIP_LEFT_RIGHT',       # Mirror horizontal
    3: 'ROTATE_180',            # Rotate 180°
    4: 'FLIP_TOP_BOTTOM',       # Mirror vertical
    5: ('FLIP_LEFT_RIGHT', 'ROTATE_90'),   # Mirror horizontal + 90° CW
    6: 'ROTATE_270',            # Rotate 90° CW (270° CCW)
    7: ('FLIP_LEFT_RIGHT', 'ROTATE_270'),  # Mirror horizontal + 270° CW
    8: 'ROTATE_90',             # Rotate 270° CW (90° CCW)
}


def _get_exif_orientation(photo_path):
    """Read EXIF orientation tag without loading full image.

    Uses exifread for fast header-only reading.

    Args:
        photo_path: Path to the image file

    Returns:
        int: EXIF orientation value (1-8), or None if not found
    """
    try:
        import exifread
        with open(photo_path, 'rb') as f:
            tags = exifread.process_file(f, stop_tag='Orientation', details=False)
            if 'Image Orientation' in tags:
                return tags['Image Orientation'].values[0]
    except ImportError:
        # exifread not installed, try PIL
        try:
            from PIL import Image
            img = Image.open(photo_path)
            exif = img.getexif()
            if exif:
                orientation = exif.get(0x0112)  # Orientation tag
                if orientation:
                    return orientation
        except Exception:
            pass
    except Exception:
        pass
    return None


def _apply_exif_rotation(img, orientation):
    """Apply rotation based on EXIF orientation tag value.

    Args:
        img: PIL Image
        orientation: EXIF orientation value (1-8)

    Returns:
        PIL Image: Rotated image (or original if no rotation needed)
    """
    from PIL import Image

    if orientation not in EXIF_ROTATIONS:
        return img

    transform = EXIF_ROTATIONS[orientation]
    if isinstance(transform, tuple):
        for t in transform:
            img = img.transpose(getattr(Image.Transpose, t))
    else:
        img = img.transpose(getattr(Image.Transpose, transform))
    return img


_EXIF_NUMERIC_FIELDS = (
    'iso', 'f_stop', 'focal_length', 'focal_length_35mm',
    'gps_latitude', 'gps_longitude', 'file_size', 'exposure_compensation',
    'flash', 'white_balance', 'metering_mode', 'exposure_mode',
)

_EXIF_INT_FIELDS = ('iso', 'flash', 'white_balance', 'metering_mode', 'exposure_mode', 'file_size')


def _stat_size(image_path):
    """File size in bytes for the exifread / Pillow fallbacks (exiftool reports its own)."""
    try:
        size = os.stat(image_path).st_size
    except OSError:
        return None
    return size if size > 0 else None


def _sanitize_exif_numeric(exif_data):
    """Null out non-finite or unparseable numeric EXIF fields before they reach the database.

    A lens without electronic contacts reports FNumber as N/0, which parses to
    inf; storing it poisons MIN/MAX aggregates (np.histogram rejects a non-finite
    range). A value that does not parse as a float at all (e.g. an ``iso`` of
    ``"Auto"``) is nulled the same way, rather than left in place as TEXT in an
    INTEGER/REAL-affinity column. Guards the exifread/Pillow/subprocess parse
    paths; the persistent ExifTool path rounds ``iso`` the same way in
    exiftool_batch.parse_exif_data (#142).
    """
    for key in _EXIF_NUMERIC_FIELDS:
        value = exif_data.get(key)
        if value is None:
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            exif_data[key] = None
            continue
        if not np.isfinite(number):
            exif_data[key] = None
        elif key in _EXIF_INT_FIELDS:
            exif_data[key] = storable_int(number)
    return exif_data


_MAINTENANCE_PAGE_SIZE = 64
# Photo rows per commit of --recompute-eyes-expression: each one carries its embeddings into the WAL.
_EYES_COMMIT_BATCH = 500
# Without a WHERE clause SQLite answers it from an index instead of from the photo rows.
EYES_EXPRESSION_ROWS_SQL = "SELECT path, eyes_open_score, expression_score FROM photos"


def _maintenance_rows(
    conn: sqlite3.Connection, columns: str, table: str, where: str,
) -> tuple[int, Iterator[sqlite3.Row]]:
    """Page the ``where`` rows of ``table`` by rowid. Finish each SELECT before
    the caller updates the same table or commits a batch. Stop at the original
    upper bound even if photos are added during the pass. All SQL fragments are
    internal.
    """
    total, first, last = conn.execute(
        f"SELECT COUNT(*), MIN(rowid), MAX(rowid) FROM {table} WHERE {where}"
    ).fetchone()

    def pages() -> Iterator[sqlite3.Row]:
        start = first
        while start is not None and start <= last:
            rows = conn.execute(
                f"SELECT rowid AS page_id, {columns} FROM {table} "
                f"WHERE ({where}) AND rowid BETWEEN ? AND ? ORDER BY rowid LIMIT ?",
                (start, last, _MAINTENANCE_PAGE_SIZE),
            ).fetchall()
            if not rows:
                break
            start = rows[-1]['page_id'] + 1
            yield from rows
            del rows

    return total, pages()


def _thumbnail_rows(conn: sqlite3.Connection, desc: str, only: str = "1") -> Iterable[sqlite3.Row]:
    total, rows = _maintenance_rows(
        conn, f"path, {thumbnail_sql()} AS thumbnail", "photos", f"thumbnail_bytes IS NOT NULL AND ({only})")
    logger.info("Found %s photos to process with thumbnails", total)
    return tqdm(rows, total=total, desc=desc)


# Old scans stored a power-point score of 5.0 for "no subject box"; a full scan that stamps date_added
# stores NULL. A restricted --pass run stamps date_added too, without measuring power points: such a row
# is not recognised and keeps its 5.0 until a full rescan or --recompute-composition-cpu. The unary plus
# keeps SQLite off the date_added index, which would read every photo of an old library.
_LEGACY_POWER_POINT_SQL = "power_point_score = 5.0 AND +date_added IS NULL"
# A NULL power-point score alone is a result (no subject box), not a gap.
_COMPOSITION_GAP_SQL = "comp_score IS NULL OR leading_lines_score IS NULL"
# Photos per commit of the rule-based composition pass, written together: the library is locked for the
# write of one block only.
_COMPOSITION_COMMIT_BATCH = 500
_COMPOSITION_REPLACE_SET = "comp_score = :comp, power_point_score = :power_point, leading_lines_score = :lines"
_COMPOSITION_FILL_SET = (
    "comp_score = COALESCE(comp_score, :comp), "
    "leading_lines_score = COALESCE(leading_lines_score, :lines), "
    "power_point_score = CASE WHEN leading_lines_score IS NULL "
    "THEN COALESCE(power_point_score, :power_point) ELSE power_point_score END")


def fix_thumbnail_rotation(db_path):
    """
    Fix thumbnail rotation by reading EXIF orientation from original files
    and rotating existing thumbnails in the database.

    This is a lightweight operation - it does not re-read full images, only the EXIF
    header from each file and the thumbnail from the database.

    Args:
        db_path: Path to the SQLite database
    """
    from PIL import Image
    from io import BytesIO

    logger.info("Fixing thumbnail rotation using EXIF orientation data...")

    with get_connection(db_path) as conn:
        updated = 0
        skipped = 0
        missing = 0
        errors = 0

        try:
            for row in _thumbnail_rows(conn, "Fixing rotations"):
                photo_path = row['path']
                thumbnail_bytes = row['thumbnail']

                if not thumbnail_bytes:
                    skipped += 1
                    continue

                # Check if original file exists
                if not os.path.exists(photo_path):
                    missing += 1
                    continue

                try:
                    # Read EXIF orientation from original file (fast - just reads header)
                    orientation = _get_exif_orientation(photo_path)

                    if orientation in (1, None):
                        # No rotation needed (1 = normal orientation, None = no tag)
                        skipped += 1
                        continue

                    # Load thumbnail from DB
                    thumb_img = Image.open(BytesIO(thumbnail_bytes))

                    # Apply rotation based on EXIF orientation tag
                    rotated = _apply_exif_rotation(thumb_img, orientation)

                    if rotated is not thumb_img:
                        # Save rotated thumbnail back to DB
                        buf = BytesIO()
                        rotated.save(buf, format='JPEG', quality=80)
                        save_thumbnails(conn, [(photo_path, buf.getvalue())])
                        # A rotated thumbnail is a different image, but this writer
                        # leaves scanned_at alone: a decline of the old one would
                        # still match its fingerprint, so drop it explicitly.
                        conn.execute(
                            "DELETE FROM iqa_declined WHERE photo_path = ?", (photo_path,)
                        )
                        updated += 1
                    else:
                        skipped += 1

                except Exception as e:
                    errors += 1
                    if errors <= 5:
                        logger.error("Error processing %s: %s", photo_path, e)
                    elif errors == 6:
                        logger.error("(Suppressing further error messages...)")

        except KeyboardInterrupt:
            logger.info("Interrupted by user. Saving progress...")

        conn.commit()

    logger.info("Results:")
    logger.info("  Fixed: %d thumbnails", updated)
    logger.info("  Skipped (no rotation needed): %d", skipped)
    if missing > 0:
        logger.info("  Missing original files: %d", missing)
    if errors > 0:
        logger.info("  Errors: %d", errors)


# pillow-heif 1.6 began applying a HEIF's EXIF orientation inside open_heif
# itself, so a frame the native-depth PQ path decoded (and whose raw EXIF the
# decode re-attached for exif_transpose to act on) was turned upright TWICE.
# Every rotated HDR PQ .HIF scanned under that decode came out lying on its
# side: the stored thumbnail, the stored image_width/image_height, and the
# subject metrics scored from that sideways frame. The reverse of the extra
# turn is another exact 90-degree rotation of the stored thumbnail -- pixel
# arithmetic identical to re-decoding the original, two orders of magnitude
# cheaper -- plus the size swap back and NULLed subject columns, which hand
# the rescoring to --recompute-saliency's own selection predicate.
# Earlier progress could pass an unreadable row tied on scanned_at, or a
# thumbnail that failed to decode. Recheck those candidates once rather than
# trusting the old marker; repaired portrait rows are already excluded below.
HEIF_DOUBLE_TRANSPOSE_WATERMARK_KEY = 'heif_double_transpose_watermark_v2'
# orientation 6 stores the frame rotated 90 CW from upright, orientation 8
# rotated 270 CW; the double transpose turned each sideways by the opposite
# extra quarter-turn, so each needs the opposite repair. Orientation 3 needs
# no repair at all: two 180-degree turns compose to the identity, which is
# why only the quarter-turn families show the defect.
_HEIF_DOUBLE_TRANSPOSE_FIXES = {6: 'ROTATE_90', 8: 'ROTATE_270'}


def _stored_heif_orientation(path):
    """The orientation value the FILE carries, in the file's own terms.

    pillow-heif >= 1.6 neutralises the tag in getexif() (the opener applied
    it) and parks the raw value in ``info['original_orientation']``; older
    versions leave getexif() as stored. Header-only: no pixel decode.
    """
    try:
        from PIL import ExifTags as PILExifTags, Image as PILImage
        with PILImage.open(path) as img:
            return int(img.info.get('original_orientation')
                       or img.getexif().get(PILExifTags.Base.Orientation) or 0)
    except Exception:
        return None


def _rotate_point(x, y, width, height, transpose):
    """Where ``(x, y)`` of a ``width`` x ``height`` frame lands after ``transpose``.

    ``ROTATE_90`` is PIL's counterclockwise quarter-turn, ``ROTATE_270`` the
    clockwise one; either way the result lives in a ``height`` x ``width`` frame.
    """
    if transpose == 'ROTATE_90':
        return y, width - x
    return height - y, x


def _rotate_box(box, width, height, transpose):
    """``(x1, y1, x2, y2)`` after ``transpose``, re-ordered so x1 <= x2, y1 <= y2."""
    ax, ay = _rotate_point(box[0], box[1], width, height, transpose)
    bx, by = _rotate_point(box[2], box[3], width, height, transpose)
    return min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)


def _upright_faces(conn, path, width, height, transpose):
    """Turn a repaired photo's stored faces with its thumbnail.

    The faces were detected on the sideways frame, so their boxes, landmarks
    and crops are in its coordinates; left alone they would no longer line up
    with the swapped dimensions (the social crop divides the boxes by them).
    A manual face is turned within the frame size it was drawn against.
    """
    from io import BytesIO

    import numpy as np
    from PIL import Image as PILImage

    faces = conn.execute(
        "SELECT id, bbox_x1, bbox_y1, bbox_x2, bbox_y2, landmark_2d_106, face_thumbnail, "
        "manual_width, manual_height FROM faces WHERE photo_path = ?", (path,)).fetchall()
    for face in faces:
        w = face['manual_width'] or width
        h = face['manual_height'] or height
        box = (face['bbox_x1'], face['bbox_y1'], face['bbox_x2'], face['bbox_y2'])
        if None not in box:
            box = tuple(int(round(v)) for v in _rotate_box(box, w, h, transpose))
        landmarks = face['landmark_2d_106']
        if landmarks:
            points = np.frombuffer(landmarks, dtype=np.float32).reshape(-1, 2)
            landmarks = np.array([_rotate_point(px, py, w, h, transpose) for px, py in points],
                                 dtype=np.float32).tobytes()
        crop = face['face_thumbnail']
        if crop:
            try:
                buf = BytesIO()
                PILImage.open(BytesIO(crop)).transpose(
                    getattr(PILImage.Transpose, transpose)).save(buf, format='JPEG', quality=95)
                crop = buf.getvalue()
            except Exception as e:
                logger.warning("Could not re-upright face crop %s of %s: %s", face['id'], path, e)
        conn.execute(
            "UPDATE faces SET bbox_x1 = ?, bbox_y1 = ?, bbox_x2 = ?, bbox_y2 = ?, "
            "landmark_2d_106 = ?, face_thumbnail = ?, manual_width = ?, manual_height = ? "
            "WHERE id = ?",
            (*box, landmarks, crop, face['manual_height'], face['manual_width'], face['id']))


def fix_double_transposed_heif_thumbnails(db_path, batch_size=500):
    """Re-upright the HEIF thumbnails a pillow-heif 1.6 double transpose turned sideways.

    Candidate rows come from the DATABASE -- HEIF paths still lying on their
    side (``image_width > image_height``) past a ``scanned_at`` watermark in
    ``stats_cache`` -- so after a completed pass, later runs only look at rows
    scanned since that pass. The initial pass still scans for candidates. The
    candidate read leaves the thumbnail BLOB behind (most candidates are
    ordinary landscape frames); only a row that needs the repair has its
    thumbnail fetched. Each
    candidate's file is header-read once for its stored orientation; a
    quarter-turn family (6 or 8) with the sideways stored size is repaired by
    rotating the stored thumbnail back (JPEG generation 2 at quality 95,
    visually indistinguishable at thumbnail scale), swapping the stored
    dimensions back, turning its stored faces with it, dropping its
    ``iqa_declined`` rows (they were declined against the old thumbnail) and
    NULLing the five subject columns and the four composition columns so the
    next ``--recompute-saliency`` and ``--backfill-composition`` rescore the
    upright frame. The backfill is rule-based and does not fill
    ``composition_pattern``: only ``--recompute-composition-gpu`` brings SAMP-Net's
    score and pattern back.

    Idempotent twice over: repaired rows drop out of the size predicate, and
    the watermark advances only when every candidate could be read and, where
    needed, repaired. Any header or photo thumbnail failure retains the previous
    marker, including rows tied on scanned_at. Readable landscape candidates
    may have their headers read again until the failure clears; already
    repaired portrait rows are excluded and are never rotated twice.

    Returns the number of thumbnails re-uprighted.
    """
    from io import BytesIO

    from PIL import Image as PILImage

    from db import get_connection

    fixed = 0
    examined = 0
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT value FROM stats_cache WHERE key = ?",
                           (HEIF_DOUBLE_TRANSPOSE_WATERMARK_KEY,)).fetchone()
        watermark = row[0] if row and row[0] else None
        where = ("(lower(path) LIKE '%.hif' OR lower(path) LIKE '%.heic' OR lower(path) LIKE '%.heif')"
                 " AND thumbnail_bytes IS NOT NULL AND image_width > image_height")
        params = []
        if watermark:
            where += " AND scanned_at > ?"
            params.append(watermark)
            logger.info("Resuming HEIF orientation repair after %s", watermark)
        rows = conn.execute(
            f"SELECT path, image_width, image_height, scanned_at "
            f"FROM photos WHERE {where} ORDER BY scanned_at", params).fetchall()
        if not rows:
            logger.info("No sideways HEIF rows to repair.")
            return 0

        new_watermark = watermark
        blocked = False
        for entry in rows:
            examined += 1
            scanned_at = entry['scanned_at']
            orientation = _stored_heif_orientation(entry['path'])
            if orientation is None:
                blocked = True  # retain the previous marker for a later retry
            elif not blocked and scanned_at and (new_watermark is None or scanned_at > new_watermark):
                new_watermark = scanned_at
            transpose = _HEIF_DOUBLE_TRANSPOSE_FIXES.get(orientation)
            if transpose is None:
                continue  # upright in file terms, or unreadable: leave it alone
            try:
                buf = BytesIO()
                PILImage.open(BytesIO(get_thumbnail(conn, entry['path']))).transpose(
                    getattr(PILImage.Transpose, transpose)).save(buf, format='JPEG', quality=95)
            except Exception as e:
                blocked = True
                logger.error("Could not re-upright %s: %s", entry['path'], e)
                continue
            conn.execute(
                "UPDATE photos SET image_width = ?, image_height = ?, "
                "subject_sharpness = NULL, subject_prominence = NULL, "
                "subject_placement = NULL, bg_separation = NULL, subject_bbox = NULL, "
                "comp_score = NULL, composition_pattern = NULL, "
                "power_point_score = NULL, leading_lines_score = NULL "
                "WHERE path = ?",
                (entry['image_height'], entry['image_width'], entry['path']))
            save_thumbnails(conn, [(entry['path'], buf.getvalue())])
            _upright_faces(conn, entry['path'], entry['image_width'], entry['image_height'], transpose)
            conn.execute("DELETE FROM iqa_declined WHERE photo_path = ?", (entry['path'],))
            fixed += 1
            if fixed % batch_size == 0:
                conn.commit()
        conn.commit()
        if not blocked and new_watermark and new_watermark != watermark:
            conn.execute(
                "INSERT OR REPLACE INTO stats_cache (key, value, updated_at) VALUES (?, ?, ?)",
                (HEIF_DOUBLE_TRANSPOSE_WATERMARK_KEY, new_watermark, time.time()))
            conn.commit()

    logger.info("HEIF orientation repair: examined %d candidate row(s), "
                "re-uprighted %d thumbnail(s)", examined, fixed)
    if fixed:
        logger.info("Run --recompute-composition-gpu, then --recompute-average, to bring back the SAMP-Net "
                    "composition score and pattern of the re-uprighted photos")
    return fixed


# ============================================
# HELPER FUNCTIONS
# ============================================

# Population std-dev of 0-255 luminance cannot exceed 127.5 (half the range, all mass at both ends).
MAX_HISTOGRAM_SPREAD = 127.5


def _safe_float(val, default=5.0, *, min_value=-100.0, max_value=100.0):
    """Parse a finite number with caller-specific inclusive bounds.

    The legacy default score policy is retained. None disables only that bound;
    raw measurements and EXIF must declare their physical domain explicitly.
    Unsupported/invalid values return the supplied default, never a new clamp.
    """
    if not isinstance(val, (int, float, str)):
        return default
    try:
        number = float(val)
    except (ValueError, OverflowError):
        return default
    if not math.isfinite(number):
        return default
    if min_value is not None and number < min_value:
        return default
    if max_value is not None and number > max_value:
        return default
    return number


def _positive_float(val):
    """A positive finite EXIF value; zero means missing, not a valid exposure."""
    if not isinstance(val, (int, float, str)):
        return None
    number = _to_float(val)
    return number if number is not None and number > 0 else None


def _calculate_scoring_penalties(metrics, config):
    """Calculate penalty adjustments for scoring.

    Args:
        metrics: Dict with noise_sigma, mean_saturation, leading_lines_score keys.
        config: ScoringConfig instance (or None).

    Returns:
        dict with: noise_penalty, noise_sigma, oversaturation_penalty, leading_lines
    """
    penalty_settings = config.get_penalty_settings() if config else {}

    noise_sigma = _safe_float(metrics.get('noise_sigma'), 0, min_value=0, max_value=None)
    noise_threshold = penalty_settings.get('noise_sigma_threshold', 4.0)
    noise_penalty_max = penalty_settings.get('noise_max_penalty_points', 1.5)
    noise_penalty_rate = penalty_settings.get('noise_penalty_per_sigma', 0.3)
    noise_penalty = 0
    if noise_sigma > noise_threshold:
        noise_penalty = min(noise_penalty_max, (noise_sigma - noise_threshold) * noise_penalty_rate)

    mean_saturation = _safe_float(metrics.get('mean_saturation'), 0, min_value=0, max_value=1)
    oversat_threshold = penalty_settings.get('oversaturation_threshold', 0.9)
    oversat_penalty_amount = penalty_settings.get('oversaturation_penalty_points', 0.5)
    oversaturation_penalty = oversat_penalty_amount if mean_saturation > oversat_threshold else 0

    leading_lines = min(10.0, _safe_float(metrics.get('leading_lines_score'), 0) * 1.77)

    return {
        'noise_penalty': noise_penalty,
        'noise_sigma': noise_sigma,
        'oversaturation_penalty': oversaturation_penalty,
        'leading_lines': leading_lines,
    }


# Metric keys that calculate_aggregate_logic weights. Single source of truth for
# the scoring feature space, shared with the weight optimizer so training and
# serving use the exact same metrics. 'quality' is intentionally excluded from
# the optimizable set: it is always 0 here (folded into 'aesthetic' by
# fold_quality_weight before the weights are applied).
SCORING_METRIC_KEYS = (
    'aesthetic', 'face_quality', 'face_sharpness', 'eye_sharpness', 'tech_sharpness',
    'composition', 'power_point', 'leading_lines',
    'exposure', 'color', 'contrast', 'dynamic_range', 'saturation', 'noise',
    'isolation',
    'aesthetic_iaa', 'face_quality_iqa', 'liqe',
    'subject_sharpness', 'subject_prominence', 'subject_placement', 'bg_separation',
)


def build_metric_vector(m, cfg, penalties=None, unavailable=()):
    """Build the per-metric 0-10 scoring vector (pre-weighting).

    Single source of truth for the metric values that feed the weighted
    aggregate. Used by calculate_aggregate_logic for scoring and by the weight
    optimizer for training, so both share the exact same feature space. Returns
    {metric_key: value}; values sit in each metric's natural 0-10 range and
    'noise' is pre-inverted (higher = less noise = better).

    penalties: precomputed _calculate_scoring_penalties result, to avoid a second
               pass when the caller already has it.
    unavailable: metric keys to leave out instead of substituting the neutral
                 5.0 (commercial mode). Scoring and optimization both pass the
                 exclusions resolved from their configuration. NULL optional
                 values stay neutral here; weights_for_row drops their weight.
    """
    safe_float = _safe_float
    exif_settings = cfg.get_exif_adjustments() if cfg else {}

    # Optional ISO addition, off by default: noise already raises the measured sharpness
    adjusted_sharpness = safe_float(m.get('tech_sharpness'), 5.0)
    if exif_settings.get('iso_sharpness_compensation', False):
        iso = _positive_float(m.get('iso'))
        if iso and iso > 800:
            adjusted_sharpness = min(10.0, adjusted_sharpness + 0.5 * np.log2(iso / 800))

    # Aperture-based isolation boost, normalized to 0-10
    effective_isolation = safe_float(m.get('isolation_bonus'), 1.0, min_value=1, max_value=None)
    if exif_settings.get('aperture_isolation_boost', True):
        f_stop = _positive_float(m.get('f_stop'))
        if f_stop and f_stop <= 2.8:
            multiplier = 1.5 if f_stop <= 2.0 else 1.3
            effective_isolation = min(3.0, effective_isolation * multiplier)
    isolation_score = min(10.0, (effective_isolation - 1.0) * 5.0)

    dynamic_range_score = min(10.0, safe_float(m.get('histogram_spread'), 0, min_value=0, max_value=MAX_HISTOGRAM_SPREAD) / 6.0)

    if penalties is None:
        penalties = _calculate_scoring_penalties(m, cfg)
    noise_sigma = penalties['noise_sigma']

    aes = safe_float(m.get('aesthetic'), 5.0)
    exp = safe_float(m.get('exposure_score'), 5.0)
    col = safe_float(m.get('color_score'), 5.0)
    if m.get('is_monochrome', 0):
        col = 5.0  # Neutral - don't penalize B&W for low color entropy
    contrast = safe_float(m.get('contrast_score'), 5.0)
    face_qual = safe_float(m.get('face_quality'), 5.0)
    eye_sharp = safe_float(m.get('eye_sharpness'), 5.0)

    face_sharp = safe_float(m.get('face_sharpness'), 5.0, min_value=0, max_value=None)
    power_point = safe_float(m.get('power_point_score'), 5.0)
    saturation = min(10.0, safe_float(m.get('mean_saturation'), 0.5, min_value=0, max_value=1) * 10.0)
    noise_score = max(0.0, min(10.0, 10.0 - noise_sigma * 0.7))

    result = {
        'aesthetic': aes,
        'face_quality': face_qual,
        'face_sharpness': face_sharp,
        'eye_sharpness': eye_sharp,
        'tech_sharpness': adjusted_sharpness,
        'composition': safe_float(m.get('comp_score'), 5.0),
        'power_point': power_point,
        'leading_lines': penalties['leading_lines'],
        'exposure': exp,
        'color': col,
        'contrast': contrast,
        'dynamic_range': dynamic_range_score,
        'saturation': saturation,
        'noise': noise_score,
        'isolation': isolation_score,
        'aesthetic_iaa': safe_float(m.get('aesthetic_iaa'), 5.0),
        'face_quality_iqa': safe_float(m.get('face_quality_iqa'), 5.0),
        'liqe': safe_float(m.get('liqe_score'), 5.0),
        'subject_sharpness': safe_float(m.get('subject_sharpness'), 5.0),
        'subject_prominence': safe_float(m.get('subject_prominence'), 5.0),
        'subject_placement': safe_float(m.get('subject_placement'), 5.0),
        'bg_separation': safe_float(m.get('bg_separation'), 5.0),
        # Form facet + Matsuda color harmony (weights default to 0 in every
        # category, so the aggregate is byte-identical until a user adds them)
        'symmetry': safe_float(m.get('form_symmetry'), 5.0),
        'balance': safe_float(m.get('form_balance'), 5.0),
        'edge_entropy': safe_float(m.get('form_edge_entropy'), 5.0),
        'fractal': safe_float(m.get('form_fractal'), 5.0),
        # Neutral for B&W, mirroring the color_score monochrome guard above
        'color_harmony': 5.0 if m.get('is_monochrome', 0) else safe_float(m.get('color_harmony'), 5.0),
    }

    # Extended IQA tier (config-gated OFF by default). Each metric is exposed to
    # the weighted aggregate only when its column is enabled; its weight defaults
    # to 0, so the aggregate is byte-identical until a weight is configured. When
    # disabled the keys are absent, leaving the feature space identical to before.
    if cfg is not None:
        try:
            ext = cfg.get_extended_iqa_settings()
        except Exception:
            ext = {}
        if ext.get('qrealign'):
            result['qrealign'] = safe_float(m.get('qrealign_score'), 5.0)
        if ext.get('aesthetic_v25'):
            result['aesthetic_v25'] = safe_float(m.get('aesthetic_v25'), 5.0)
        if ext.get('deqa'):
            result['deqa'] = safe_float(m.get('deqa_score'), 5.0)

    for key in unavailable:
        result.pop(key, None)
    return result


# Every key of a weights dict that names a scored metric (the rest are bonus,
# penalty multipliers and underscore flags). 'quality' is folded into
# 'aesthetic' by fold_quality_weight but still carries weight in the raw config.
_WEIGHTED_METRIC_KEYS = frozenset(SCORING_METRIC_KEYS) | {
    'quality', 'symmetry', 'balance', 'edge_entropy', 'fractal', 'color_harmony',
    'qrealign', 'aesthetic_v25', 'deqa',
}


def fold_quality_weight(w):
    """Fold the ``quality`` weight into ``aesthetic``: the scorer's contract that
    ``quality_percent`` is "redistributed into aesthetic" (docs/SCORING.md).

    There is no separate quality signal, so the weight is served by the aesthetic
    metric: ``(aesthetic + quality) * aesthetic_value``. Applied to the raw category
    weights BEFORE :func:`renormalise_weights`, so a commercial install whose
    aesthetic metric is unavailable drops the folded weight with it. Returns a copy.
    """
    return {**w, 'aesthetic': w.get('aesthetic', 0.0) + w.get('quality', 0.0), 'quality': 0.0}


def weighted_metric_contribution(value, weight):
    """Native weighted-sum term shared by scoring and score explanations."""
    return max(0.0, min(10.0, value)) * weight


# The photo columns the scorer reads to recompute an aggregate and a category from
# a stored row (--recompute-average), without the clip_embedding BLOB. Shared with
# the weight optimizer, which re-serves a category's rows to measure what an apply
# does to its mean score.
SERVED_ROW_COLUMNS = (
    'path', 'aesthetic', 'face_count', 'face_quality', 'eye_sharpness', 'face_sharpness',
    'face_ratio', 'tech_sharpness', 'color_score', 'exposure_score', 'comp_score',
    'isolation_bonus', 'is_blink', 'iso', 'f_stop', 'focal_length', 'shadow_clipped', 'highlight_clipped',
    'is_silhouette', 'histogram_spread', 'is_monochrome', 'contrast_score', 'tags', 'tag_model',
    'leading_lines_score', 'histogram_bimodality',
    'raw_sharpness_variance', 'raw_color_entropy', 'raw_eye_sharpness',
    'shutter_speed', 'is_group_portrait', 'mean_luminance', 'scoring_model', 'quality_score',
    'noise_sigma', 'mean_saturation', 'power_point_score', 'dynamic_range_stops',
    'histogram_data', 'topiq_score',
    'aesthetic_iaa', 'face_quality_iqa', 'liqe_score',
    'qrealign_score', 'aesthetic_v25', 'deqa_score',
    'subject_sharpness', 'subject_prominence', 'subject_placement', 'bg_separation',
    'form_symmetry', 'form_balance', 'form_edge_entropy', 'form_fractal', 'color_harmony',
)


def unavailable_for_config(cfg):
    """Metric keys this install cannot compute, memoised on the config object.

    Keyed on the env override and the file's mode so a mode change is seen
    without recomputing the policy per photo.
    """
    if cfg is None:
        return frozenset()
    import licensing
    key = (os.environ.get(licensing.LICENSING_MODE_ENV, ''),
           ((getattr(cfg, 'config', None) or {}).get('licensing') or {}).get('mode'))
    cache = cfg.__dict__.setdefault('_unavailable_metrics_cache', {})
    if key not in cache:
        cache[key] = frozenset(licensing.unavailable_metrics(licensing.resolve_policy(cfg.config)))
    return cache[key]


NULLABLE_SCORING_METRICS = frozenset({
    'subject_sharpness', 'subject_prominence', 'subject_placement',
    'bg_separation', 'face_quality_iqa',
})


def weights_for_row(weights, metrics, unavailable=()):
    """Drop unavailable and NULL optional inputs without perturbing default sums.

    Licence exclusions take precedence. If no weighted input remains after
    dropping NULLs, retain neutral imputation for those optional inputs.
    """
    out = renormalise_weights(weights, unavailable) if unavailable else weights
    missing = {key for key in NULLABLE_SCORING_METRICS
               if metrics.get(key) is None and out.get(key, 0) > 0}
    if not missing:
        return out
    if any(out.get(key, 0) > 0 for key in _WEIGHTED_METRIC_KEYS - missing):
        return renormalise_weights(out, missing)
    return out


def renormalise_weights(weights, unavailable):
    """Scoring-time weights with ``unavailable`` metrics dropped and the rest summing to 1.

    Returns a copy; ``weights`` (the raw config values) is never modified.
    """
    out = dict(weights)
    for key in unavailable:
        out[key] = 0.0
    remaining = sum(v for k, v in out.items()
                    if k in _WEIGHTED_METRIC_KEYS and isinstance(v, (int, float)) and v > 0)
    if remaining > 0:
        for k in list(out):
            v = out[k]
            if k in _WEIGHTED_METRIC_KEYS and isinstance(v, (int, float)) and v > 0:
                out[k] = v / remaining
    return out


def build_scoring_metrics(
    *,
    aesthetic,
    face_count, face_quality, eye_sharpness, face_sharpness, face_ratio,
    is_group_portrait, is_blink, isolation_bonus,
    sharpness_data, color_data, histogram_data, mono_data, noise_data, contrast_data,
    comp_score, power_point_score, leading_lines_score,
    is_silhouette, tags,
    iso, f_stop, shutter_speed=None,
    quality_score=None, scoring_model='clip-mlp',
    topiq_score=None, aesthetic_iaa=None, face_quality_iqa=None, liqe_score=None,
    qrealign_score=None, aesthetic_v25=None, deqa_score=None,
    subject_sharpness=None, subject_prominence=None,
    subject_placement=None, bg_separation=None,
    form_data=None,
    scoring_context=None, category_override=None, tag_model=None,
):
    """Build the metrics dict consumed by :meth:`Facet.calculate_aggregate_logic`.

    Single source of truth for the scoring feature space at scan time, shared by
    the single-pass batch processor, the single-image PIL scorer, and the
    multi-pass aggregate step, so all three feed calculate_aggregate_logic the
    exact same keys. A key silently dropped from one path (tags, is_monochrome,
    mean_luminance, is_group_portrait, face_sharpness, power_point_score,
    contrast_score, noise_sigma, mean_saturation, ...) makes whole categories
    unreachable and zeroes penalties for that path only. Technical sub-dicts are
    read with the same defaults the multi-pass path uses so a partially computed
    chunk degrades identically everywhere.
    """
    form = form_data or {}
    return {
        'aesthetic': aesthetic,
        'quality_score': quality_score,
        'scoring_model': scoring_model,
        'comp_score': comp_score,
        'face_count': face_count,
        'face_quality': face_quality,
        'eye_sharpness': eye_sharpness,
        'face_sharpness': face_sharpness,
        'tech_sharpness': sharpness_data.get('normalized', 5.0),
        'color_score': color_data.get('normalized', 5.0),
        # Its dark parts are the point of a silhouette, so none is penalized for clipping,
        # as in prepare_scoring_row.
        'exposure_score': histogram_data.get(
            'silhouette_exposure_score' if is_silhouette else 'exposure_score', 5.0),
        'face_ratio': face_ratio,
        'tags': tags,
        'tag_model': tag_model,
        'isolation_bonus': isolation_bonus,
        'is_blink': is_blink,
        'is_group_portrait': is_group_portrait,
        'shadow_clipped': histogram_data.get('shadow_clipped', 0),
        'highlight_clipped': histogram_data.get('highlight_clipped', 0),
        'is_silhouette': is_silhouette,
        'histogram_spread': histogram_data.get('spread', 0),
        'histogram_bimodality': histogram_data.get('bimodality', 0),
        'mean_luminance': histogram_data.get('mean_luminance', 0.5),
        'is_monochrome': mono_data.get('is_monochrome', 0),
        'mean_saturation': mono_data.get('mean_saturation', 0),
        'contrast_score': contrast_data.get('contrast_score', 5.0),
        'noise_sigma': noise_data.get('noise_sigma', 0),
        'leading_lines_score': leading_lines_score,
        'power_point_score': power_point_score,
        'topiq_score': topiq_score,
        'aesthetic_iaa': aesthetic_iaa,
        'face_quality_iqa': face_quality_iqa,
        'liqe_score': liqe_score,
        'qrealign_score': qrealign_score,
        'aesthetic_v25': aesthetic_v25,
        'deqa_score': deqa_score,
        'subject_sharpness': subject_sharpness,
        'subject_prominence': subject_prominence,
        'subject_placement': subject_placement,
        'bg_separation': bg_separation,
        'form_symmetry': form.get('form_symmetry'),
        'form_balance': form.get('form_balance'),
        'form_edge_entropy': form.get('form_edge_entropy'),
        'form_fractal': form.get('form_fractal'),
        'color_harmony': form.get('color_harmony'),
        'iso': iso,
        'f_stop': f_stop,
        'shutter_speed': shutter_speed,
        'scoring_context': scoring_context,
        'category_override': category_override,
    }


IQA_PASS_VRAM_MARGIN_GB = 2
CPU_DEVICE_LABEL = "CPU"

# Supplementary IQA columns whose model can decline a photo on purpose, mapped to
# the model name stored in ``iqa_declined.model``. --recompute-iqa remembers such
# a decline (against the photo's scan fingerprint) instead of re-attempting it on
# every run. A map rather than a constant so the selector (_iqa_needs_score_sql)
# and the writer (_run_iqa_pass._flush) stay symmetric if another model ever gains
# a deterministic decline. aesthetic_iaa scores any image; liqe_score's refusal is
# a function of the stored thumbnail's geometry and is checked before decoding;
# qrealign has no expected skip. None of those belongs here.
_IQA_DECLINING_MODELS = {'face_quality_iqa': 'topiq_nr_face'}

# Decode threads per IQA pass, and rowids per fetch query (SQLite < 3.32 caps IN (...) at 999 variables).
_IQA_DECODE_WORKERS = min(4, usable_cores())
_IQA_FETCH_CHUNK = 500


def raw_measures(sharpness, color, histogram, composition, faces):
    """The stored columns with the measured values before they are normalised.

    NULL stands for "not measured": no subject box (never a made-up 5.0), or faces that are unknown.
    """
    def measured(value):
        return None if value is None else float(value)

    return {
        'raw_sharpness_variance': float(sharpness['raw_variance']),
        'raw_color_entropy': float(color['raw_entropy']),
        'raw_eye_sharpness': measured(faces.get('raw_eye_sharpness', 0)),
        'histogram_data': histogram['histogram_bytes'],
        'histogram_spread': float(histogram['spread']),
        'mean_luminance': float(histogram['mean_luminance']),
        'histogram_bimodality': float(histogram['bimodality']),
        'power_point_score': measured(composition['power_point_score']),
    }


def measured_scores(sharpness, color, faces, metrics):
    """The stored scores of the faces, sharpness, colours and exposure.

    ``metrics`` holds the exposure as the category rules left it: a silhouette loses nothing for its dark parts.
    """
    return {
        'face_count': faces['face_count'],
        'face_quality': faces['face_quality'],
        'eye_sharpness': faces['eye_sharpness'],
        'face_sharpness': faces['face_sharpness'],
        'tech_sharpness': round(sharpness['normalized'], 2),
        'color_score': round(color['normalized'], 2),
        'exposure_score': round(metrics['exposure_score'], 2),
    }


def _decode_iqa_thumbnail(blob, null_cols):
    """Decode one stored thumbnail for the IQA pass.

    Returns ``(status, pil_image, scorable_columns)``: ``'ok'``, ``'liqe_small'``
    (LIQE refused from the header; the other columns, if any, are still scorable) or
    ``'error'`` (corrupt thumbnail). Never raises on a bad image, so a pool worker
    cannot fail the pass for one; anything else (a bug) is not caught here.
    """
    from io import BytesIO
    from PIL import Image
    try:
        img = Image.open(BytesIO(blob))
        skip_liqe = 'liqe_score' in null_cols and liqe_input_too_small(*img.size)
        scorable = [c for c in null_cols if not (skip_liqe and c == 'liqe_score')]
        pil_img = img.convert('RGB') if scorable else None
    except Exception:
        return 'error', None, []
    return ('liqe_small' if skip_liqe else 'ok'), pil_img, scorable


def describe_scoring_device(accelerator, vram_gb, ram_gb):
    """Human label for the device a recompute will actually run models on.

    Reads the detected accelerator rather than inferring one from dedicated
    VRAM: Apple Metal reports 0.0GB of VRAM while genuinely running the models
    on the GPU, so a VRAM-derived label called an accelerated Mac "CPU". A
    unified-memory accelerator is labelled with the system RAM it draws from,
    since that pool IS its memory budget.

    Args:
        accelerator: 'cuda', 'mps', or None (see ModelManager.detect_accelerator)
        vram_gb: Dedicated VRAM in GB (0.0 off CUDA)
        ram_gb: Total system RAM in GB

    Returns:
        Label string for the scan log.
    """
    from models.model_manager import UNIFIED_MEMORY_ACCELERATOR

    if accelerator is None:
        return CPU_DEVICE_LABEL
    if accelerator == UNIFIED_MEMORY_ACCELERATOR:
        return "%s accelerator, unified memory (%.0fGB)" % (accelerator, ram_gb)
    return "GPU (%.0fGB)" % vram_gb


# Raised by the batch aesthetic scorer when no CLIP+MLP head is loaded outside
# commercial mode. Path-neutral on purpose: BatchProcessor records it once per
# photo of the failed batch.
_NO_AESTHETIC_HEAD_ERROR = (
    "no aesthetic head loaded: no CLIP+MLP aesthetic head is available for this "
    "profile (SigLIP embeddings, a TOPIQ profile or an embedding_dim other than 768), "
    "so single-pass cannot score aesthetics; run multi-pass"
)


# MAIN SCORER CLASS
# ============================================

class Facet:
    """Core engine for scoring photos and maintaining the persistent database."""

    def __init__(self, db_path='photo_scores_pro.db', config_path=None, lightweight=False, multi_pass=False,
                 config=None):
        """
        Initialize the photo scorer.

        Args:
            db_path: Path to SQLite database
            config_path: Path to scoring config JSON
            lightweight: If True, skip loading GPU models (for recalculate-only mode)
            multi_pass: If True, skip heavy GPU models (CLIP, SAMP-Net, tagger).
                        Multi-pass loads its own models via ModelManager per pass,
                        the face analyzer included.
                        Still loads aesthetic_head, tech_analyzer, model_manager.
            config: The ScoringConfig to score with, instead of loading config_path
        """
        self.db_path = db_path
        self.lightweight = lightweight
        self._face_analyzer = None
        # Named persons whose centroid a rescan batch left stale; rebuilt once per
        # scan by flush_person_centroids() instead of once per batch.
        self._pending_centroid_persons = set()

        # Load scoring configuration
        self.config = ScoringConfig(config_path) if config is None else config
        logger.info("Config version: %s", self.config.version_hash)

        if not lightweight:
            # Load image processing and GPU-dependent modules
            _load_image_modules()
            from utils.device import get_device
            _load_gpu_modules()
            self.device = get_device()
            logger.info("Using %s", self.device)

            # Check VRAM compatibility with configured profile
            self.config.check_vram_profile_compatibility(verbose=True)

            # Initialize model manager for VRAM-based model selection
            _load_model_manager_modules()
            self.model_manager = ModelManager(self.config)

            # Check if we should use advanced models (non-legacy profile)
            self.use_advanced_models = not self.model_manager.is_legacy_mode()

            # Default CLIP config (updated below if not multi_pass)
            self._clip_model_name = 'ViT-L-14'
            self._clip_backend = 'open_clip'

            if multi_pass:
                # Multi-pass mode: skip heavy GPU models, they'll be loaded per-pass
                logger.info("Multi-pass mode: skipping eager GPU model loading (profile: %s)", self.model_manager.profile)
                self.vlm_composition = None
                self.samp_scorer = None
                self.model = None
                self.preprocess = None
                self.tagger = None
            elif self.use_advanced_models:
                logger.info("Using advanced scoring models (profile: %s)", self.model_manager.profile)

                # Try to load Qwen2-VL for composition (24GB profile only)
                if self.model_manager.is_using_qwen_composition():
                    try:
                        from models.vlm_composition import create_composition_analyzer
                        self.vlm_composition = create_composition_analyzer(self.model_manager)
                        if self.vlm_composition:
                            logger.info("Qwen2-VL composition analyzer initialized")
                    except Exception as e:
                        licensing.reraise_if_refused()
                        logger.info("Qwen2-VL not available: %s", e)
                        self.vlm_composition = None
                else:
                    self.vlm_composition = None

                # Try to load SAMP-Net for composition (8GB profile)
                samp_config = self.config.get_samp_net_config()
                if self.config.is_using_samp_net() and licensing.allowed('samp_net'):
                    try:
                        model_path = samp_config['model_path']
                        _load_samp_net_module()
                        self.samp_scorer = SAMPNetScorer(
                            model_path=model_path,
                            device=self.device
                        )
                        logger.info("SAMP-Net composition scorer initialized")
                    except Exception as e:
                        licensing.reraise_if_refused()
                        logger.info("SAMP-Net not available: %s", e)
                        self.samp_scorer = None
                else:
                    self.samp_scorer = None
            else:
                self.vlm_composition = None
                self.samp_scorer = None

            if not multi_pass:
                # Load CLIP/SigLIP model from config (profile selects model variant)
                clip_config = self.config.get_clip_config()
                self._clip_model_name = clip_config.get('model_name', 'ViT-L-14')
                self._clip_backend = clip_config.get('backend', 'open_clip')

                if self._clip_backend == 'transformers':
                    from transformers import AutoProcessor

                    from utils.siglip import load_siglip_image_encoder
                    self.model = load_siglip_image_encoder(self._clip_model_name, self.device)
                    if self.device == 'cuda':
                        logger.info("SigLIP 2 NaFlex loaded (FP16): %s", self._clip_model_name)
                    else:
                        logger.info("SigLIP 2 NaFlex loaded: %s", self._clip_model_name)
                    self.preprocess = keep_channels_last(AutoProcessor.from_pretrained(self._clip_model_name, trust_remote_code=True))
                else:
                    clip_pretrained = clip_config.get('pretrained', 'laion2b_s32b_b82k')
                    self.model, _, self.preprocess = open_clip.create_model_and_transforms(
                        self._clip_model_name, pretrained=clip_pretrained
                    )
                    self.model = self.model.to(self.device).eval()

                    # Enable FP16 mode on CUDA for ~20% faster inference and ~2GB VRAM savings
                    if self.device == 'cuda':
                        self.model = self.model.half()
                        logger.info("CLIP model converted to FP16: %s", self._clip_model_name)

            self._load_aesthetic_head()

            if not multi_pass:
                # Apply torch.compile() for faster inference on PyTorch 2.0+
                # Skip on Windows as Triton (required by inductor backend) is not supported
                if hasattr(torch, 'compile') and self.device == 'cuda' and sys.platform != 'win32':
                    from utils.device import torch_compile_status
                    compile_enabled, compile_reason = torch_compile_status()
                    if not compile_enabled:
                        logger.info("Skipping torch.compile(): %s; using eager CUDA inference", compile_reason)
                    else:
                        try:
                            self.model = torch.compile(self.model, mode='reduce-overhead')
                            self.aesthetic_head = torch.compile(self.aesthetic_head, mode='reduce-overhead')
                            logger.info("Models compiled with torch.compile()")
                        except Exception as e:
                            logger.info("torch.compile() not available: %s", e)
                elif self.device == 'cuda' and sys.platform == 'win32':
                    logger.info("Skipping torch.compile() on Windows (Triton not supported)")

            self.tech_analyzer = TechnicalAnalyzer()

            if not multi_pass:
                # Initialize tagger if enabled
                tagging_settings = self.config.get_tagging_settings()
                if tagging_settings.get('enabled', True):
                    from models.tagger import CLIPTagger
                    text_encoder = self.model
                    if self._clip_backend == 'transformers':
                        from utils.siglip import load_siglip_text_encoder
                        text_encoder = load_siglip_text_encoder(
                            self._clip_model_name, self.device)
                    self.tagger = CLIPTagger(
                        text_encoder, self.device, config=self.config,
                        model_name=self._clip_model_name,
                        backend=self._clip_backend
                    )
                    # The vocabulary is encoded: keep its matrix, not the encoder.
                    self.tagger.model = None
                else:
                    self.tagger = None
        else:
            logger.info("Lightweight mode: skipping main model pipeline")
            self.device = None
            self.model = None
            self.preprocess = None
            self.aesthetic_head = None
            self.face_analyzer = None
            self.tech_analyzer = None
            self.tagger = None
            self.model_manager = None
            self.use_advanced_models = False
            self.vlm_composition = None
            self.samp_scorer = None

        init_database(self.db_path)

    def _load_aesthetic_head(self):
        """Loads the MLP weights that sit on top of CLIP to predict 'Aesthetic' scores.

        Only loaded for ViT-L-14 (768-dim embeddings). SigLIP 2 (1152-dim) uses
        TOPIQ for aesthetics instead.
        """
        # Check if current CLIP model is compatible with the MLP head (768-dim only)
        clip_config = self.config.get_clip_config()
        embedding_dim = clip_config.get('embedding_dim', 768)

        if embedding_dim != 768:
            self.aesthetic_head = None
            return

        # Commercial mode: the LAION head is not permitted, the native Q-ReAlign
        # scorer provides the aesthetic score instead.
        if not licensing.allowed('clip_mlp_head'):
            self.aesthetic_head = None
            return

        self.aesthetic_head = load_aesthetic_head(self.device)

    @property
    def face_analyzer(self):
        """The face analyzer, built on first use instead of at construction.

        InsightFace costs a declared 2.0 GB, and building it here eagerly meant
        a multi-pass scan carried it from startup to the last chunk even though
        that path never reads this attribute: there the analyzer is a model the
        pass planner budgets for and ``ModelManager.unload_model`` releases at
        the end of its pass. Every other pass therefore held 2.0 GB more than
        the plan allowed for it. Deferring the build leaves the single-pass
        scan and the face-extraction commands, which do read it, unchanged.

        Lightweight mode has no device and loads no model, so it has no
        analyzer either; assigning one directly still overrides the build,
        which is how the scan paths are tested with a stand-in.
        """
        if self._face_analyzer is None and not self.lightweight:
            from models.model_manager import build_face_analyzer, build_permissive_face_analyzer
            if licensing.loader_allowed('insightface'):
                self._face_analyzer = build_face_analyzer(self.config, self.device)
            else:
                self._face_analyzer = build_permissive_face_analyzer(self.config)
        return self._face_analyzer

    @face_analyzer.setter
    def face_analyzer(self, analyzer):
        self._face_analyzer = analyzer

    def preflight_models(self):
        """Resolve the lazily built scan models once, before any per-image work.

        The single-pass and dry-run paths otherwise build the face analyzer and
        the commercial aesthetic scorer inside a per-image handler, so a startup
        refusal (a licence gate, a missing package) would be recorded as one
        failure per photo after the GPU had already worked. Raising here stops
        the scan before the first image.
        """
        analyzer = self.face_analyzer
        ensure_models = getattr(analyzer, 'ensure_models', None)
        if ensure_models is not None and not ensure_models():
            raise RuntimeError(
                "The permissive face models (YuNet, SFace) could not be loaded -- the "
                "first run downloads them into pretrained_models/, so check the network "
                "connection, or this OpenCV build lacks FaceDetectorYN/FaceRecognizerSF. "
                "Stopping the scan: it would otherwise record every photo as having no faces.")
        if not getattr(analyzer, 'available', True) and not getattr(analyzer, 'missing', False):
            raise RuntimeError(
                "InsightFace is installed but could not be loaded; the warning above says why. "
                "Stopping the scan: it would otherwise save every photo without its faces.")
        if licensing.is_commercial() and self.aesthetic_head is None:
            self._commercial_aesthetic_scorer()

    @property
    def uses_transformers_backend(self):
        """Check if using transformers backend for CLIP/SigLIP."""
        return self._clip_backend == 'transformers'

    def _encode_images(self, pil_images, clip_inputs=None):
        """Encode one or more images through the CLIP/SigLIP model.

        Args:
            pil_images: Single PIL Image or list of PIL Images
            clip_inputs: Optional pre-processed CLIP tensors (open_clip only)

        Returns:
            Tuple of (features, features_normalized) tensors
        """
        if self.uses_transformers_backend:
            imgs = pil_images if isinstance(pil_images, list) else [pil_images]
            inputs = self.preprocess(images=imgs, return_tensors="pt", padding=True)
            inputs = {k: v.to(self.device) for k, v in inputs.items()}
            with torch.no_grad():
                features = self.model.get_image_features(**inputs)
                if not isinstance(features, torch.Tensor):
                    features = features.pooler_output
                features_normalized = F.normalize(features, dim=-1)
            return features, features_normalized

        if clip_inputs is not None:
            inputs = clip_inputs
        elif isinstance(pil_images, list):
            inputs = torch.stack([self.preprocess(img) for img in pil_images]).to(self.device)
        else:
            inputs = self.preprocess(pil_images).unsqueeze(0).to(self.device)
        if self.device == 'cuda' and next(self.model.parameters()).dtype == torch.float16:
            inputs = inputs.half()
        with torch.no_grad():
            features = self.model.encode_image(inputs)
            features_normalized = F.normalize(features, dim=-1)
        return features, features_normalized

    def get_aesthetic_with_embedding(self, image_pil):
        """Calculate aesthetic score and return CLIP/SigLIP embedding for storage.

        The score is ``None`` when no MLP head is loaded (SigLIP mode): the
        aesthetic then comes from TOPIQ or Q-ReAlign, never a neutral 5.0.
        """
        _, features_normalized = self._encode_images(image_pil)

        if self.aesthetic_head is not None:
            aesthetic_score = float(score_aesthetic(self.aesthetic_head, features_normalized)[0])
        else:
            aesthetic_score = None

        embedding_bytes = features_normalized.cpu().numpy()[0].astype(np.float32).tobytes()
        return aesthetic_score, embedding_bytes

    def score_from_embedding(self, embedding_bytes):
        """Recalculate aesthetic score from stored CLIP embedding.

        Returns None if aesthetic head is not available (SigLIP embeddings
        are incompatible with the ViT-L-14 MLP head).
        """
        if self.aesthetic_head is None:
            return None

        # Convert bytes back to tensor
        embedding = np.frombuffer(embedding_bytes, dtype=np.float32)
        # Only works with 768-dim embeddings (ViT-L-14)
        if len(embedding) != 768:
            return None
        # Stored embeddings are already L2-normalized, which is what the head expects
        features = torch.tensor(embedding).unsqueeze(0).to(self.device)
        return float(score_aesthetic(self.aesthetic_head, features)[0])

    def get_aesthetic_and_quality(self, pil_img):
        """
        Single-image aesthetic/quality scoring via CLIP+MLP.

        Reached only by ``--dry-run``. With no aesthetic head outside commercial
        mode the aesthetic is ``None`` (the report prints ``n/a``), never a
        neutral 5.0 labelled ``clip-mlp``.

        Returns: (aesthetic, clip_embedding_bytes, quality_score, scoring_model)
        """
        clip_aesthetic, clip_embedding = self.get_aesthetic_with_embedding(pil_img)
        if self.aesthetic_head is None:
            if licensing.is_commercial():
                # No head to fall back on: the commercial scorer decides, exactly as
                # in the batch path.
                return self._commercial_aesthetic_result(pil_img, clip_embedding)
            return None, clip_embedding, None, 'topiq'
        return clip_aesthetic, clip_embedding, None, 'clip-mlp'

    def get_aesthetic_and_quality_batch(self, pil_images, clip_inputs=None):
        """
        Batch aesthetic/quality scoring via CLIP+MLP.

        Args:
            pil_images: List of PIL Images
            clip_inputs: Optional pre-processed CLIP tensors (from batch_processor, open_clip only)

        Returns: List of (aesthetic, clip_embedding_bytes, quality_score, scoring_model) tuples

        Raises:
            RuntimeError: No aesthetic head is loaded and the mode is not
                commercial. Single-pass cannot score aesthetics then, and a
                neutral 5.0 would be stored as if it were a score.
        """
        # Guard first: no GPU encode is spent on a batch that cannot succeed.
        if self.aesthetic_head is None and not licensing.is_commercial():
            raise RuntimeError(_NO_AESTHETIC_HEAD_ERROR)

        n = len(pil_images)

        _, features_normalized = self._encode_images(pil_images, clip_inputs)
        embeddings = features_normalized.cpu().numpy()

        if self.aesthetic_head is not None:
            clip_scores = score_aesthetic(self.aesthetic_head, features_normalized)
            results = []
            for i in range(n):
                clip_aesthetic = float(clip_scores[i])
                clip_embedding = embeddings[i].astype(np.float32).tobytes()
                results.append((clip_aesthetic, clip_embedding, None, 'clip-mlp'))
        else:
            results = [
                self._commercial_aesthetic_result(pil, embeddings[i].astype(np.float32).tobytes())
                for i, pil in enumerate(pil_images)
            ]

        return results

    def _commercial_aesthetic_result(self, pil_img, clip_embedding):
        """One ``(aesthetic, embedding, quality, scoring_model)`` tuple from native Q-ReAlign."""
        scored = self._commercial_aesthetic_scorer().score_tasks(pil_img, ('aesthetic', 'quality'))
        return scored['aesthetic'], clip_embedding, scored['quality'], 'qrealign'

    def _commercial_aesthetic_scorer(self):
        """The native Q-ReAlign scorer the single-pass path uses in commercial mode."""
        scorer = getattr(self, '_qrealign_native', None)
        if scorer is None:
            licensing.require('qrealign_native')
            from models.qrealign_native import QReAlignNativeScorer
            scorer = QReAlignNativeScorer(size=self.config.get_qrealign_size(), device=self.device)
            scorer.load()
            self._qrealign_native = scorer
        return scorer

    def get_composition_scores(self, pil_img, img_cv, base_comp_data):
        """
        Unified composition scoring - SAMP-Net and/or VLM.

        Args:
            pil_img: PIL Image for VLM analysis
            img_cv: OpenCV image for SAMP-Net
            base_comp_data: Dict with base composition data (modified in place)

        Returns: (pattern, vlm_explanation)
        """
        pattern = None
        vlm_explanation = None

        if self.samp_scorer:
            try:
                result = self.samp_scorer.score(img_cv)
                base_comp_data['score'] = result['comp_score']
                # power_point_score stays the rule-based one: SAMP-Net has none
                pattern = result.get('pattern', 'unknown')
            except Exception as e:
                logger.error("SAMP-Net failed: %s", e)

        if self.vlm_composition:
            try:
                result = self.vlm_composition.analyze_composition(pil_img)
                if result.get('composition_score') is not None:
                    base_comp_data['score'] = result['composition_score']
                    vlm_explanation = result.get('explanation')
            except Exception as e:
                logger.error("VLM failed: %s", e)

        return pattern, vlm_explanation

    @staticmethod
    def _parse_shutter_speed(val):
        """Parse a positive finite duration, including fractional strings."""
        return _positive_float(val)

    @staticmethod
    def _determine_photo_category(m, cfg):
        """
        Determine which weight category applies to this photo.
        Honors a sticky per-photo category override first, then delegates to
        config-driven filter rules evaluated in priority order within the
        photo's scoring context.

        Args:
            m: Dict with photo metrics (tags, face_count, face_ratio, etc.),
               plus optional 'category_override' and 'scoring_context' keys.
            cfg: ScoringConfig instance

        Returns: category string (e.g., 'portrait', 'wildlife', 'default')
        """
        # Safe float extraction helper
        def safe_float(val, default=0.0, **bounds):
            if not isinstance(val, (int, float)):
                return default
            return _safe_float(val, default, **bounds)

        if cfg is None:
            # Fallback if no config (shouldn't happen in practice)
            from config import ScoringConfig
            cfg = ScoringConfig(validate=False)

        category_override = m.get('category_override')
        if category_override:
            known_categories = {c['name'] for c in cfg.get_categories()}
            if category_override in known_categories:
                return category_override

        # Build photo_data dict for config-driven category determination
        photo_data = with_face_defaults({
            'tags': m.get('tags', '') or '',
            'tag_model': m.get('tag_model'),
            'face_count': int(safe_float(m.get('face_count'), 0, min_value=0, max_value=None)),
            'face_ratio': safe_float(m.get('face_ratio'), 0, min_value=0, max_value=None),
            'is_silhouette': m.get('is_silhouette', 0),
            'is_group_portrait': m.get('is_group_portrait', 0),
            'is_monochrome': m.get('is_monochrome', 0),
            'mean_luminance': safe_float(m.get('mean_luminance'), 0.5, min_value=0, max_value=1),
            'iso': _positive_float(m.get('iso')),
            'shutter_speed': Facet._parse_shutter_speed(m.get('shutter_speed')),
            'focal_length': _positive_float(m.get('focal_length')),
            'f_stop': _positive_float(m.get('f_stop')),
        })
        scoring_context = m.get('scoring_context')

        # Delegate to config-driven category determination
        return cfg.determine_category(photo_data, context=scoring_context)

    def calculate_aggregate_logic(self, m, config=None, category=None):
        """
        THE BRAIN: Centralized math for the final score.
        Uses config weights if provided, otherwise uses instance config or defaults.
        ``category`` is the photo's own category when the caller already determined it.
        """
        cfg = config or self.config if hasattr(self, 'config') else None

        # Get scoring limits from config
        scoring_limits = cfg.get_scoring_limits() if cfg else {}
        score_min = scoring_limits.get('score_min', 0.0)
        score_max = scoring_limits.get('score_max', 10.0)

        # Blink penalty multiplier (stored as percentage)
        blink_penalty = (cfg.get_threshold('blink_penalty_percent') or 50) / 100 if cfg else 0.5

        # Get exposure settings for clipping penalty
        exposure_settings = cfg.get_exposure_settings() if cfg else {}

        # Calculate clipping penalty if clipping data available
        clipping_penalty = 0
        if exposure_settings.get('silhouette_detection', True):
            is_silhouette = m.get('is_silhouette', 0)
        else:
            is_silhouette = False

        if not is_silhouette:
            shadow_clipped = m.get('shadow_clipped') or 0
            highlight_clipped = m.get('highlight_clipped') or 0
            if shadow_clipped or highlight_clipped:
                clipping_penalty = (shadow_clipped * 0.5) + (highlight_clipped * 1.0)

        # Calculate penalties from extracted helper
        penalties = _calculate_scoring_penalties(m, cfg)
        noise_penalty = penalties['noise_penalty']
        oversaturation_penalty = penalties['oversaturation_penalty']

        # Determine photo category and load weights
        if category is None:
            category = self._determine_photo_category(m, cfg)
        w = fold_quality_weight(cfg.get_weights(category) if cfg else {})
        unavailable = unavailable_for_config(cfg)
        w = weights_for_row(w, m, unavailable)

        # =================================================================
        # DATA-DRIVEN SCORING: weighted sum over the shared metric vector
        # (same feature space used by the weight optimizer for training)
        # =================================================================
        metric_values = build_metric_vector(m, cfg, penalties=penalties,
                                            unavailable=unavailable)

        # Get category flags from config (with sensible defaults)
        # Face categories get blink penalty by default
        face_categories = ('portrait', 'portrait_bw', 'group_portrait')
        apply_blink_penalty = w.get('_apply_blink_penalty', category in face_categories)

        # Silhouette skips clipping penalty by default
        skip_clipping_penalty = w.get('_skip_clipping_penalty', category == 'silhouette')

        # Noise tolerance multiplier (1.0 = full penalty, 0.0 = no penalty)
        noise_tolerance = w.get('noise_tolerance_multiplier', 1.0)

        # Clipping penalty multiplier (default category gets 1.5x by default)
        default_categories = ('default',)
        clipping_multiplier = w.get('_clipping_multiplier', 1.5 if category in default_categories else 1.0)

        # Skip oversaturation penalty for certain categories
        skip_oversaturation = w.get('_skip_oversaturation_penalty', category in ('night', 'astro', 'concert'))

        # Calculate weighted sum from config (all metrics share the 0-10 range)
        score = 0.0
        for metric_name, metric_value in metric_values.items():
            weight = w.get(metric_name, 0.0)
            if weight > 0:
                score += weighted_metric_contribution(metric_value, weight)

        # Apply blink penalty (multiplier on the whole score)
        if apply_blink_penalty and m.get('is_blink'):
            score *= blink_penalty

        # Add bonus
        score += w.get('bonus', 0.0)

        # Apply penalties
        if not skip_clipping_penalty:
            score -= clipping_penalty * clipping_multiplier

        score -= noise_penalty * noise_tolerance

        if not skip_oversaturation:
            score -= oversaturation_penalty

        return min(score_max, max(score_min, score)), category

    def score_photo_from_pil(self, pil_img, img_cv, original_path, cache=None):
        """
        AI engine that processes images already loaded into memory.
        Now collects and stores raw metrics for later recalculation.

        Args:
            pil_img: PIL Image
            img_cv: OpenCV BGR image array
            original_path: Path to original image for EXIF extraction
            cache: Optional ImageCache with pre-computed transformations
        """
        try:
            metadata_source = original_path
            img_h, img_w = img_cv.shape[:2]

            # Create ImageCache once for this image (avoids redundant conversions)
            if cache is None:
                cache = ImageCache(img_cv)

            # 1. Perceptual Hashing (for de-duplication)
            phash = str(imagehash.phash(pil_img))

            # 2. AI Aesthetics scoring via CLIP+MLP
            aesthetic, clip_embedding, quality_score, scoring_model = self.get_aesthetic_and_quality(pil_img)

            # 3. Technical Analysis with raw data (pass cache to avoid redundant conversions)
            sharpness_data = self.tech_analyzer.get_sharpness_data(img_cv, cache=cache)
            color_data = self.tech_analyzer.get_color_harmony_data(img_cv, cache=cache)
            exposure_settings = self.config.get_exposure_settings()
            histogram_data = self.tech_analyzer.get_histogram_data(
                img_cv,
                shadow_threshold=exposure_settings.get('shadow_clip_threshold_percent', 15) / 100,
                highlight_threshold=exposure_settings.get('highlight_clip_threshold_percent', 10) / 100,
                cache=cache
            )

            # 3b. B&W detection
            mono_settings = self.config.get_monochrome_settings()
            mono_data = self.tech_analyzer.detect_monochrome(
                img_cv, threshold=mono_settings.get('saturation_threshold_percent', 10) / 100,
                cache=cache
            )

            # 3c. Additional metrics (dynamic range, noise, contrast) - with cache
            dynamic_range_data = self.tech_analyzer.get_dynamic_range(img_cv, cache=cache)
            noise_data = self.tech_analyzer.get_noise_estimate(img_cv, cache=cache)
            contrast_data = self.tech_analyzer.get_contrast_score(img_cv, cache=cache)

            # 3d. Form facet + Matsuda color harmony (CPU, fixed 512px working size)
            from analyzers.form_facet import compute_form_metrics
            form_data = compute_form_metrics(pil_img)

            # 4. Facial Analysis (now handles multiple faces with confidence filtering)
            face_res = self.face_analyzer.analyze_faces(img_cv)

            # 5. Composition with power points and leading lines
            from analyzers.main_faces import face_frame_ratio
            face_ratio = face_frame_ratio(face_res, img_w, img_h)
            comp_data = CompositionAnalyzer.get_placement_data(
                face_res.get('bbox'), img_w, img_h, self.config, img_cv, cache=cache
            )

            # Leading lines detection (for landscapes) - with cache
            leading_lines_data = CompositionAnalyzer.detect_leading_lines(img_cv, cache=cache)

            # 5b. Advanced composition analysis (SAMP-Net and/or VLM via shared method)
            composition_pattern, vlm_comp_explanation = self.get_composition_scores(pil_img, img_cv, comp_data)
            if vlm_comp_explanation:
                comp_data['vlm_explanation'] = vlm_comp_explanation

            isolation_bonus = 1.0
            is_blink = face_res.get('is_blink', 0)

            if face_res['face_count']:
                # isolation_bonus rewards 'Bokeh' (sharp subject vs blurry background)
                # Reuse laplacian_variance from cache instead of recalculating
                full_variance = cache.laplacian_variance
                isolation_bonus = max(1.0, face_res['face_sharpness'] / (full_variance + 1))

            # 6. Get EXIF data first so we can use it in scoring
            exif_data = self.get_exif_data(metadata_source)

            resolved_path = cached_resolve(metadata_source)
            photo_override = get_photo_scoring_overrides(self.db_path, paths=[resolved_path]).get(resolved_path, {})

            # 7. Generate semantic tags from CLIP embedding
            tags = tag_model = None
            if self.tagger is not None and clip_embedding is not None:
                threshold, max_tags = get_tag_params(self.config)
                tag_list = self.tagger.get_tags_from_embedding(
                    clip_embedding,
                    threshold=threshold,
                    max_tags=max_tags
                )
                if tag_list:
                    tags = tags_to_string(tag_list)
                    tag_model = self.tagger.model_name

            # 8. Determine silhouette using shared function (face-aware, pixel-only)
            is_silhouette = detect_silhouette(cache.gray, face_res.get('face_details'))

            # 9. Leading lines have their own weight, so they stay out of comp_score
            final_comp = comp_data['score']

            # Pack ingredients for the score calculation via the shared builder so
            # this path feeds calculate_aggregate_logic the same feature space as
            # the batch and multi-pass paths (tags, is_monochrome, mean_luminance,
            # is_group_portrait, face_sharpness, power_point_score, noise_sigma,
            # mean_saturation — all previously dropped here).
            metrics = build_scoring_metrics(
                aesthetic=aesthetic,
                face_count=face_res['face_count'],
                face_quality=face_res['face_quality'],
                eye_sharpness=face_res['eye_sharpness'],
                face_sharpness=face_res['face_sharpness'],
                face_ratio=face_ratio,
                is_group_portrait=face_res.get('is_group_portrait', 0),
                is_blink=is_blink,
                isolation_bonus=isolation_bonus,
                sharpness_data=sharpness_data,
                color_data=color_data,
                histogram_data=histogram_data,
                mono_data=mono_data,
                noise_data=noise_data,
                contrast_data=contrast_data,
                comp_score=final_comp,
                power_point_score=comp_data.get('power_point_score', 5.0),
                leading_lines_score=leading_lines_data.get('leading_lines_score', 0),
                is_silhouette=is_silhouette,
                tags=tags,
                iso=exif_data.get('iso'),
                f_stop=exif_data.get('f_stop'),
                shutter_speed=exif_data.get('shutter_speed'),
                quality_score=quality_score,
                scoring_model=scoring_model,
                face_quality_iqa=face_res.get('face_quality_iqa'),
                form_data=form_data,
                scoring_context=photo_override.get('scoring_context'),
                category_override=photo_override.get('category_override'),
                tag_model=tag_model,
            )

            # Calculate final aggregate score and category using the centralized logic
            aggregate, category = self.calculate_aggregate_logic(metrics)

            # 9. Prepare the final row for the database with raw data
            res = {
                'path': resolved_path,
                'filename': Path(metadata_source).name,
                'category': category,
                'image_width': img_w,
                'image_height': img_h,
                'aesthetic': None if aesthetic is None else round(aesthetic, 2),
                'face_ratio': face_ratio,
                **measured_scores(sharpness_data, color_data, face_res, metrics),
                'comp_score': round(final_comp, 2),
                'isolation_bonus': round(isolation_bonus, 2),
                'is_blink': is_blink,
                'eyes_open_score': face_res.get('eyes_open_score'),
                'phash': phash,
                'aggregate': round(aggregate, 2),
                # Raw data columns
                'clip_embedding': clip_embedding,
                **raw_measures(sharpness_data, color_data, histogram_data, comp_data, face_res),
                'config_version': self.config.version_hash,
                # New columns for scoring improvements
                'shadow_clipped': histogram_data.get('shadow_clipped', 0),
                'highlight_clipped': histogram_data.get('highlight_clipped', 0),
                'channel_clip_shadow_pct': histogram_data.get('channel_clip_shadow_pct'),
                'channel_clip_highlight_pct': histogram_data.get('channel_clip_highlight_pct'),
                'is_silhouette': is_silhouette,
                'is_group_portrait': face_res.get('is_group_portrait', 0),
                'leading_lines_score': leading_lines_data.get('leading_lines_score', 0),
                # Face detection confidence
                'face_confidence': face_res.get('max_face_confidence', 0),
                # Black & white detection
                'is_monochrome': mono_data['is_monochrome'],
                'mean_saturation': mono_data['mean_saturation'],
                # Additional metrics
                'dynamic_range_stops': dynamic_range_data['dynamic_range_stops'],
                'noise_sigma': noise_data['noise_sigma'],
                'contrast_score': contrast_data['contrast_score'],
                # Form facet + Matsuda color harmony
                'form_symmetry': form_data.get('form_symmetry'),
                'form_balance': form_data.get('form_balance'),
                'form_edge_entropy': form_data.get('form_edge_entropy'),
                'form_fractal': form_data.get('form_fractal'),
                'color_harmony': form_data.get('color_harmony'),
                # Semantic tags
                'tags': tags,
                'tag_model': tag_model,
                # Advanced model outputs
                'quality_score': quality_score,
                'topiq_score': None,  # Populated by --score-topiq or multi-pass TOPIQ
                'composition_explanation': comp_data.get('vlm_explanation'),
                'scoring_model': scoring_model,
                # SAMP-Net composition pattern
                'composition_pattern': composition_pattern,
                # OFIQ face quality (permissive analyzer only; None otherwise)
                'face_quality_iqa': face_res.get('face_quality_iqa'),
                # Face details for face recognition
                'face_details': face_res.get('face_details', []),
            }

            res.update(exif_data)

            return res
        except Exception as e:
            licensing.reraise_if_refused()
            logger.error("Error scoring %s: %s", original_path, e)
            return None

    @staticmethod
    def prepare_scoring_row(row_dict, cfg, normalizer, category=None):
        """Rewrite a stored photo row into the row the scorer actually scores.

        ``update_all_aggregates`` never persists these rewrites, so a stored row
        is not what ``calculate_aggregate_logic`` weights: sharpness, colour and
        eye sharpness are re-derived from their ``raw_*`` columns with the
        percentile ``normalizer`` (per category when it is configured to be),
        ``is_group_portrait`` follows the current ``min_faces_for_group`` and
        ``exposure_score`` is rebuilt from the stored histogram. The single place
        that transform lives: the recompute, the model evaluation and the weight
        optimizer's training features all call it, so none can drift from it.

        Mutates and returns ``row_dict``. ``category`` None means the photo's own
        category (``category_override`` / ``scoring_context`` honoured).
        """
        # Apply percentile normalization if available
        if normalizer:
            # The category the photo is normalized in: the caller's when it supplies
            # one (the weight optimizer serves a comparison's photos as that
            # category), else the photo's own
            if category is None:
                category = Facet._determine_photo_category(row_dict, cfg)
            per_category_enabled = bool(normalizer.per_category)
            raw_sharp = row_dict.get('raw_sharpness_variance')
            if raw_sharp is not None and isinstance(raw_sharp, (int, float)):
                if per_category_enabled:
                    normalized = normalizer.normalize_with_category('raw_sharpness_variance', raw_sharp, category)
                else:
                    normalized = normalizer.normalize('raw_sharpness_variance', raw_sharp)
                if normalized is not None:
                    row_dict['tech_sharpness'] = normalized

            raw_color = row_dict.get('raw_color_entropy')
            if raw_color is not None and isinstance(raw_color, (int, float)):
                if per_category_enabled:
                    normalized = normalizer.normalize_with_category('raw_color_entropy', raw_color, category)
                else:
                    normalized = normalizer.normalize('raw_color_entropy', raw_color)
                if normalized is not None:
                    row_dict['color_score'] = normalized

            raw_eye = row_dict.get('raw_eye_sharpness')
            if raw_eye is not None and isinstance(raw_eye, (int, float)):
                if per_category_enabled:
                    normalized = normalizer.normalize_with_category('raw_eye_sharpness', raw_eye, category)
                else:
                    normalized = normalizer.normalize('raw_eye_sharpness', raw_eye)
                if normalized is not None:
                    row_dict['eye_sharpness'] = normalized

        # Recompute is_group_portrait based on current config threshold
        face_count = row_dict.get('face_count') or 0
        min_faces_for_group = cfg.get_face_detection_settings().get('min_faces_for_group', 4)
        new_is_group = 1 if face_count >= min_faces_for_group else 0
        row_dict['is_group_portrait'] = new_is_group

        # Recompute exposure_score from stored histogram if available
        decoded_histogram = unpack_histogram(row_dict.get('histogram_data'))
        if decoded_histogram is not None:
            hist = decoded_histogram['luma']
            total = float(hist.sum())
            if total > 0:
                # Back to plain floats: the per-bin sums below are far
                # slower over NumPy scalars, and this runs per row. Python's
                # own sum, not NumPy's: the two round differently.
                norm_hist = (hist / total).tolist()
                mean_luminance = sum(map(mul, range(256), norm_hist)) / 255.0
                variance = sum([(level - mean_luminance) ** 2 * share for level, share in zip(_LUMA_LEVELS, norm_hist)])
                spread = (variance ** 0.5) * 255.0
                shadow_mass = sum(norm_hist[:30])    # 0-29 (matches get_histogram_data)
                highlight_mass = sum(norm_hist[225:])  # 225-255 (matches get_histogram_data)
                bimodality = row_dict.get('histogram_bimodality') or 0
                is_sil = row_dict.get('is_silhouette', 0)
                luminance_penalty = abs(mean_luminance - 0.5) * 8
                spread_bonus = min(4.0, spread / 20.0)
                bimodality_penalty = max(0, bimodality - 1.0) * 0.6
                clip_pen = 0
                if not is_sil:
                    clip_pen = shadow_mass * 4.0 + highlight_mass * 5.0
                row_dict['exposure_score'] = max(0, min(10.0, 7.0 - luminance_penalty + spread_bonus - bimodality_penalty - clip_pen))

        return row_dict

    def update_all_aggregates(self, use_embeddings=True, normalizer=None, category_filter=None):
        """
        RE-CALCULATION FEATURE: Updates scores using existing DB data (no images needed).

        Args:
            use_embeddings: If True and CLIP embedding exists, recalculate aesthetic from embedding
                           (requires GPU models, ignored in lightweight mode)
            normalizer: Optional PercentileNormalizer for dataset-aware normalization
                       (supports per-category normalization if configured)
            category_filter: If set, only recompute photos currently in this category
        """
        if category_filter:
            logger.info("Recalculating scores for category '%s'...", category_filter)
        else:
            logger.info("Recalculating all scores based on current config...")
        logger.info("Config version: %s", self.config.version_hash)

        # In lightweight mode, we can't recalculate from embeddings (no aesthetic_head)
        if self.lightweight and use_embeddings:
            logger.debug("Note: Skipping embedding recalculation in lightweight mode (using stored aesthetic scores)")
            use_embeddings = False

        # Check if per-category normalization is enabled
        per_category_enabled = normalizer and normalizer.per_category
        if per_category_enabled:
            logger.info("Using per-category percentile normalization")
            normalizer.compute_percentiles_per_category()

        recalc_from_embedding = 0
        recalc_standard = 0

        with get_connection(self.db_path) as conn:
            # Columns needed for recalculation and category determination, built
            # conditionally: clip_embedding is the largest per-row BLOB, so it is
            # fetched only when aesthetic will actually be recomputed from it —
            # otherwise a 127k library streams ~0.5GB of embeddings into RAM only
            # to discard them (honours the BLOB-exclusion invariant). histogram_data
            # stays: it is decoded below to recompute exposure_score.
            recalc_cols = [*SERVED_ROW_COLUMNS, 'aggregate', 'config_version', 'category']
            if use_embeddings:
                recalc_cols.append('clip_embedding')
            cols_sql = ', '.join(recalc_cols)

            if category_filter:
                row_count = conn.execute(
                    "SELECT COUNT(*) FROM photos WHERE category = ?", (category_filter,)
                ).fetchone()[0]
                cursor = conn.execute(f"SELECT {cols_sql} FROM photos WHERE category = ?", (category_filter,))
            else:
                row_count = conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0]
                cursor = conn.execute(f"SELECT {cols_sql} FROM photos")

            # Loaded once up front (not columns in recalc_cols — they live in
            # photo_scoring_overrides) so a rescore preserves any sticky
            # per-photo context/override instead of silently dropping it.
            overrides = get_photo_scoring_overrides(conn)

            # Stream the read cursor and buffer only the small UPDATE tuples: the
            # photos.category index makes updating rows still being scanned a
            # Halloween-problem hazard, so every write lands after the cursor is
            # fully drained. Streaming also keeps the histogram BLOBs transient
            # instead of materialising the whole table in RAM.
            def _stream_rows():
                while True:
                    fetched = cursor.fetchmany(1000)
                    if not fetched:
                        return
                    yield from fetched

            updates = []
            emit_progress('recompute', 0, row_count, force=True)
            recompute_t0 = time.time()
            for i, row in enumerate(tqdm(_stream_rows(), total=row_count, desc="Updating DB")):
                row_dict = dict(row)
                photo_override = overrides.get(row_dict['path'], {})
                row_dict['scoring_context'] = photo_override.get('scoring_context')
                row_dict['category_override'] = photo_override.get('category_override')

                # Try to recalculate aesthetic from stored embedding
                if use_embeddings and row_dict.get('clip_embedding'):
                    try:
                        new_aesthetic = self.score_from_embedding(row_dict['clip_embedding'])
                        if new_aesthetic is not None:
                            row_dict['aesthetic'] = new_aesthetic
                            recalc_from_embedding += 1
                    except Exception as e:
                        logger.warning("Embedding recalculation failed for %s: %s", row_dict.get('path', 'unknown'), e)

                # The row exactly as the scorer serves it: category, percentile-normalized
                # sharpness/colour/eye, group-portrait flag and histogram exposure
                category = self._determine_photo_category(row_dict, self.config)
                Facet.prepare_scoring_row(row_dict, self.config, normalizer, category=category)
                new_is_group = row_dict['is_group_portrait']

                # Recalculate aggregate and category with current config. Of all that decides a
                # category the preparation changes only the group flag, so the category above
                # stands unless that flag moved.
                new_score, category = self.calculate_aggregate_logic(
                    row_dict, category=category if new_is_group == row['is_group_portrait'] else None)
                recalc_standard += 1

                # Unknown stays unknown: a NULL exposure_score with no histogram to
                # derive one from is written back as NULL, never a fabricated 5.0.
                stored_exposure = row_dict.get('exposure_score')
                new_exposure = round(stored_exposure, 4) if stored_exposure is not None else None
                # An UPDATE that changes nothing still rewrites the row and its search index entry
                rescored = (round(new_score, 2), self.config.version_hash, category, new_is_group, new_exposure)
                if rescored != (row['aggregate'], row['config_version'], row['category'],
                                row['is_group_portrait'], row['exposure_score']):
                    updates.append((*rescored, row_dict['path']))

                processed = i + 1
                elapsed = time.time() - recompute_t0
                emit_progress('recompute', processed, row_count,
                              eta_seconds=(row_count - processed) * elapsed / processed)

            # Apply every buffered update now that the read cursor is drained, so
            # an in-flight category UPDATE never perturbs the scan (Halloween
            # problem) and the whole rescore commits in one transaction.
            try:
                conn.executemany(
                    "UPDATE photos SET aggregate = ?, config_version = ?, category = ?, is_group_portrait = ?, exposure_score = ? WHERE path = ?",
                    updates,
                )
            except sqlite3.DatabaseError as e:
                # Updating `category` fires the photos_fts_au trigger; a corrupt
                # FTS5 index surfaces here as "database disk image is malformed"
                # even though PRAGMA integrity_check passes (it doesn't validate
                # FTS shadow tables). Point at the fix instead of crashing with a
                # misleading disk-image error.
                if 'malformed' in str(e).lower():
                    raise RuntimeError(
                        "Aggregate update failed with 'database disk image is malformed'. "
                        "This is almost always a corrupt FTS5 search index (the photos_fts "
                        "trigger fires on category changes), not actual data corruption. "
                        "Run 'python database.py --rebuild-fts' and retry --recompute-average."
                    ) from e
                raise

            conn.commit()

        emit_progress('recompute', row_count, row_count, force=True)
        logger.info("Recalculated %s photos, %s of them changed", recalc_standard, len(updates))
        if use_embeddings:
            logger.info("Recalculated %s aesthetics from stored embeddings", recalc_from_embedding)

    def recompute_composition_scores(self, missing_only=False):
        """
        Re-run composition analysis using stored thumbnails.

        This allows updating comp_score after changes to detect_subject_region()
        without re-processing original images (much faster). Photos are saved in
        blocks, so an interrupted run keeps the blocks it saved.

        Args:
            missing_only: Fill what no scan measured and set the legacy power-point
                placeholder to NULL. Otherwise every row is rewritten, SAMP-Net's
                comp_score included.
        """
        # Load image modules (cv2, CompositionAnalyzer) - needed even in lightweight mode
        _load_image_modules()

        logger.info("Recomputing composition scores from stored thumbnails...")

        with get_connection(self.db_path) as conn:
            if missing_only:
                cleared = conn.execute(
                    f"UPDATE photos SET power_point_score = NULL WHERE {_LEGACY_POWER_POINT_SQL}").rowcount
                conn.commit()
                logger.info("Cleared %s old power-point placeholders", cleared)
            updated = 0
            decode_failed = 0
            measured: list[dict] = []
            update_sql = (f"UPDATE photos SET {_COMPOSITION_FILL_SET if missing_only else _COMPOSITION_REPLACE_SET} "
                          "WHERE path = :path")

            def store_values():
                """Save the measured photos, and return how many there were."""
                conn.executemany(update_sql, measured)
                conn.commit()
                count = len(measured)
                measured.clear()
                return count

            for row in _thumbnail_rows(conn, "Recomputing composition",
                                       _COMPOSITION_GAP_SQL if missing_only else "1"):
                path = row['path']
                thumbnail_blob = row['thumbnail']

                if not thumbnail_blob:
                    continue

                # Decode thumbnail from BLOB
                try:
                    img_array = np.frombuffer(thumbnail_blob, dtype=np.uint8)
                    img_cv = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
                    if img_cv is None:
                        decode_failed += 1
                        continue
                except Exception:
                    decode_failed += 1
                    continue

                img_h, img_w = img_cv.shape[:2]

                # Re-run composition analysis (without face bbox - let it detect subject)
                # For portraits, we'd need face detection, but for landscapes this is fine
                comp_data = CompositionAnalyzer.get_placement_data(
                    None, img_w, img_h, self.config, img_cv
                )

                # Get leading lines score
                leading_lines_data = CompositionAnalyzer.detect_leading_lines(img_cv)

                # Leading lines have their own weight, so they stay out of comp_score
                new_comp_score = comp_data['score']
                # None = no subject box: stored as NULL
                new_power_point = comp_data.get('power_point_score', 5.0)

                measured.append(
                    {'comp': round(new_comp_score, 2),
                     'power_point': None if new_power_point is None else round(new_power_point, 2),
                     'lines': round(leading_lines_data.get('leading_lines_score', 0), 2), 'path': path})
                if len(measured) >= _COMPOSITION_COMMIT_BATCH:
                    updated += store_values()

            updated += store_values()

        logger.info("Updated composition scores for %s photos", updated)
        if decode_failed > 0:
            logger.error("Failed to decode %s thumbnails", decode_failed)
        logger.info("Run --recompute-average to update aggregate scores with new comp_score values")

    @staticmethod
    def _foreach_face_landmark(db_path, select_cols, desc, compute, where_extra=""):
        """Shared scaffold for the landmark-only face recompute passes.

        Selects ``select_cols`` from every face with a stored 106-pt landmark
        blob (optionally narrowed by ``where_extra``, an extra SQL fragment
        appended to the WHERE clause), decodes each to a (106, 2) float32 array
        (undecodable blobs are skipped and counted), and calls
        ``compute(row, landmarks)`` per face. Returns
        ``(results, total_faces, no_landmark_count, decode_errors)``.
        """
        results = []
        decode_errors = 0
        with get_connection(db_path) as conn:
            total, rows = _maintenance_rows(
                conn, select_cols, "faces", f"landmark_2d_106 IS NOT NULL{where_extra}")
            no_landmark_count = conn.execute(
                "SELECT COUNT(*) FROM faces WHERE landmark_2d_106 IS NULL"
            ).fetchone()[0]
            for row in tqdm(rows, total=total, desc=desc):
                try:
                    landmarks = np.frombuffer(
                        row['landmark_2d_106'], dtype=np.float32).reshape(106, 2)
                except (ValueError, TypeError):
                    decode_errors += 1
                    continue
                results.append(compute(row, landmarks))
        return results, len(results) + decode_errors, no_landmark_count, decode_errors

    def recompute_blink_detection(self):
        """
        Re-compute blink detection using stored landmarks from the faces table.

        Optimized version:
        - Uses stored landmark_2d_106 to calculate EAR directly (no AI inference)
        - Falls back to thumbnail-based detection for faces without stored landmarks
        - ~100x faster than thumbnail-based detection when landmarks are available
        """
        from analyzers import FaceAnalyzer as _FaceAnalyzer

        face_detection = self.config.config.get('face_detection', {})
        blink_threshold = face_detection.get('blink_ear_threshold', 0.21)

        def _compute(row, landmarks):
            avg_ear = _FaceAnalyzer.compute_avg_ear(landmarks)
            return row['photo_path'], 1 if avg_ear < blink_threshold else 0

        per_face, total, no_landmark_count, _ = Facet._foreach_face_landmark(
            self.db_path, "photo_path, landmark_2d_106", "EAR from landmarks", _compute,
            where_extra=" AND bbox_y1 IS NOT NULL")  # NULL: found in an older picture (forget_face_places)

        if total:
            logger.info("Computing blinks from stored landmarks for %s faces...", total)

        photo_blink_status = {}  # {path: is_blink}
        for path, is_blink in per_face:
            # If ANY face is blinking, the photo is marked as blink
            if path not in photo_blink_status:
                photo_blink_status[path] = is_blink
            elif is_blink:
                photo_blink_status[path] = 1

        if no_landmark_count > 0:
            logger.debug("Note: %s faces lack stored landmarks.", no_landmark_count)
            logger.info("  Run '--batch' scan on new photos to store landmarks,")
            logger.info("  or run '--extract-faces-gpu' to backfill landmarks.")

        logger.info("Saving results to database...")
        with get_connection(self.db_path) as conn:
            # Master's reset, kept for every default-mode / ArcFace row: all photos
            # with a face go back to non-blink, then the re-derived values are
            # written. Exempt are a photo whose detected faces are ALL SFace rows
            # (commercial mode, no 106-point landmarks) and one whose faces were found
            # in an older picture: nothing here re-derives them, so zeroing would overwrite
            # the scan's (possibly NULL = unknown) blink with a false "not a blink".
            conn.execute(
                "UPDATE photos SET is_blink = 0 WHERE face_count >= 1 AND NOT ("
                "EXISTS (SELECT 1 FROM faces f WHERE f.photo_path = photos.path AND f.is_manual = 0) "
                "AND NOT EXISTS (SELECT 1 FROM faces f WHERE f.photo_path = photos.path AND f.is_manual = 0 "
                "AND COALESCE(f.embedding_model, '') <> ?)) "
                "AND NOT EXISTS (SELECT 1 FROM faces f WHERE f.photo_path = photos.path AND f.bbox_y1 IS NULL)",
                (SFACE_MODEL,))
            update_data = [(status, path) for path, status in photo_blink_status.items()]
            conn.executemany("UPDATE photos SET is_blink = ? WHERE path = ?", update_data)
            conn.commit()

        blink_count = sum(1 for v in photo_blink_status.values() if v == 1)
        logger.info("Finished. Updated %s photos (%s with blinks).", len(photo_blink_status), blink_count)

    def recompute_eyes_expression(self):
        """Re-compute the photo-level eyes-open and expression scores from the stored faces.

        ``photos.eyes_open_score`` is the value a scan stores: the lowest per-face score of
        the main faces (``analyzers.main_faces``), from the stored landmarks for a face
        without one. ``photos.expression_score`` is the mean mouth state of the faces with
        a stored ``landmark_2d_106``. A photo without a detected face has neither. No photo
        and no model is loaded.

        Only a photo whose values change is written: a ``photos`` row carries its embeddings.
        """
        from collections import defaultdict
        from analyzers import FaceAnalyzer as _FaceAnalyzer
        from analyzers.main_faces import main_faces_eyes_open

        per_photo_eyes = defaultdict(list)
        per_photo_expr = defaultdict(list)
        no_landmark_count = 0
        with get_connection(self.db_path) as conn:
            total, rows = _maintenance_rows(
                conn, "photo_path, bbox_y1, bbox_y2, landmark_2d_106, eyes_open_score, is_manual", "faces", "1")
            for row in tqdm(rows, total=total, desc="Eyes/expression from stored faces"):
                if row['bbox_y1'] is None:  # found in an older picture of this photo (forget_face_places)
                    continue
                path, eyes = row['photo_path'], row['eyes_open_score']
                try:
                    landmarks = np.frombuffer(row['landmark_2d_106'], dtype=np.float32).reshape(106, 2)
                except (ValueError, TypeError):
                    no_landmark_count += 1
                else:
                    per_photo_expr[path].append(_FaceAnalyzer.compute_expression_score(landmarks))
                    if eyes is None:
                        eyes = _FaceAnalyzer.compute_eyes_open_score(landmarks)
                if not row['is_manual']:  # a box drawn by hand has no eyes to compare
                    per_photo_eyes[path].append(((row['bbox_y2'] or 0) - (row['bbox_y1'] or 0), eyes))

            changed = []
            for path, eyes_now, expr_now in conn.execute(EYES_EXPRESSION_ROWS_SQL):
                eyes = main_faces_eyes_open(per_photo_eyes.get(path, ()))
                if path in per_photo_expr:
                    expr = _FaceAnalyzer.aggregate_expression(per_photo_expr[path])
                else:
                    expr = expr_now if path in per_photo_eyes else None
                if (eyes, expr) != (eyes_now, expr_now):
                    changed.append((eyes, expr, path))
            for start in range(0, len(changed), _EYES_COMMIT_BATCH):
                conn.executemany("UPDATE photos SET eyes_open_score = ?, expression_score = ? WHERE path = ?",
                                 changed[start:start + _EYES_COMMIT_BATCH])
                conn.commit()

        if no_landmark_count:
            logger.info("Note: %s faces lack stored landmarks (no expression score).", no_landmark_count)
        logger.info("Finished. Eyes/expression scores of %s photos changed.", len(changed))
        return len(changed)

    def recompute_face_signals(self, force=False):
        """Backfill per-face eyes-open and smile scores from stored 106-pt landmarks.

        Writes the per-face ``faces.eyes_open_score`` / ``faces.smile_score``
        columns: the source of the culling face panel, and what
        :meth:`recompute_eyes_expression` takes a photo's eyes-open score from.
        No InsightFace re-run — pure geometry on stored landmarks,
        so no pixels are needed.

        By default this is a *backfill*: only faces still missing a signal
        (``eyes_open_score IS NULL OR smile_score IS NULL``) are recomputed, so a
        richer MediaPipe blendshape value already stored for a face is never
        overwritten by the cruder landmark-geometry estimate — and a turned head,
        where the geometry gate returns NULL, is not blanked. Pass ``force=True``
        to rewrite every face with a landmark from geometry.
        """
        from analyzers import FaceAnalyzer as _FaceAnalyzer

        def _compute(row, landmarks):
            return (_FaceAnalyzer.compute_eyes_open_score(landmarks),
                    _FaceAnalyzer.compute_smile_score(landmarks),
                    row['id'])

        where_extra = "" if force else " AND (eyes_open_score IS NULL OR smile_score IS NULL)"
        update_data, total, no_landmark_count, decode_errors = Facet._foreach_face_landmark(
            self.db_path, "id, landmark_2d_106",
            "Per-face signals from landmarks", _compute, where_extra=where_extra)

        if not total:
            logger.info("No faces with stored landmarks — nothing to compute.")
            if no_landmark_count:
                logger.info("  %s faces lack landmarks; re-scan to store them.", no_landmark_count)
            return 0

        logger.info("Computing per-face eyes/smile signals for %s faces...", total)
        logger.info("Saving results to database...")
        with get_connection(self.db_path) as conn:
            conn.executemany(
                "UPDATE faces SET eyes_open_score = ?, smile_score = ? WHERE id = ?",
                update_data,
            )
            conn.commit()

        if no_landmark_count:
            logger.info("Note: %s faces lack stored landmarks (skipped).", no_landmark_count)
        if decode_errors:
            logger.warning("%s faces had undecodable landmarks (skipped).", decode_errors)
        logger.info("Finished. Updated %s faces with eyes/smile signals.", len(update_data))
        return len(update_data)

    def rescan_samp_composition(self, batch_size: int = 16):
        """
        Rescan composition scores using SAMP-Net from stored thumbnails.

        Runs without a graphics card too, only slower. The weights are downloaded when missing.
        Updates the comp_score and composition_pattern columns.
        """
        # Load image modules (cv2, Image) - needed even in lightweight mode
        _load_image_modules()
        from models.samp_net import SAMPNetScorer

        logger.info("Rescanning composition with SAMP-Net from stored thumbnails...")

        scorer = SAMPNetScorer()

        with get_connection(self.db_path) as conn:
            updated = 0
            decode_failed = 0
            batched_paths: list[str] = []
            batched_images: list[Any] = []

            def store_scores():
                """Score and save the collected photos, and return how many there were."""
                results = scorer.score_batch(batched_images)
                conn.executemany(
                    "UPDATE photos SET comp_score = ?, composition_pattern = ? WHERE path = ?",
                    [(result['comp_score'], result['pattern'], path)
                     for path, result in zip(batched_paths, results, strict=True)])
                conn.commit()
                batched_paths.clear()
                batched_images.clear()
                return len(results)

            for row in _thumbnail_rows(conn, "Processing SAMP-Net"):
                path = row['path']
                thumbnail_blob = row['thumbnail']

                if not thumbnail_blob:
                    continue

                # Decode thumbnail from BLOB
                try:
                    img_array = np.frombuffer(thumbnail_blob, dtype=np.uint8)
                    img_cv = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
                    if img_cv is None:
                        decode_failed += 1
                        continue
                except Exception:
                    decode_failed += 1
                    continue

                # Convert BGR to RGB for PIL
                img_rgb = cv2.cvtColor(img_cv, cv2.COLOR_BGR2RGB)
                pil_img = Image.fromarray(img_rgb)

                batched_paths.append(path)
                batched_images.append(pil_img)

                # Process batch when full
                if len(batched_images) >= batch_size:
                    updated += store_scores()

            # Process remaining images
            if batched_images:
                updated += store_scores()

        logger.info("Updated SAMP-Net composition scores for %s photos", updated)
        if decode_failed > 0:
            logger.error("Failed to decode %s thumbnails", decode_failed)
        logger.info("Run --recompute-average to update aggregate scores with new comp_score values")

    # Model name -> DB column for supplementary IQA metrics
    # Always-on supplementary IQA models (pyiqa-backed, ~2GB each).
    _BASE_IQA_MODELS = [
        ('topiq_iaa', 'aesthetic_iaa'),
        ('topiq_nr_face', 'face_quality_iqa'),
        ('liqe', 'liqe_score'),
    ]

    @property
    def _IQA_MODELS(self):
        """Base IQA models plus any config-enabled extended pyiqa models.

        Q-ReAlign is a native ``transformers`` scorer (no pyiqa); when
        ``iqa_extended.qrealign`` resolves to enabled it slots into the same
        VRAM-aware multi-pass scoring as the base models (writing the
        qrealign_score column). ``"auto"``, the default, resolves as
        ``config.scoring_config.resolve_qrealign`` states. Non-pyiqa extended scorers (Aesthetic V2.5, DeQA) have their
        own loaders and are not part of this list.
        """
        # Commercial mode keeps only the models the registry allows (none of the
        # pyiqa-backed base models); a refused model must not even be listed.
        models = [(m, c) for m, c in self._BASE_IQA_MODELS if licensing.loader_allowed(m)]
        try:
            if self.config.get_extended_iqa_settings().get('qrealign'):
                models.append(('qrealign', 'qrealign_score'))
        except Exception:
            pass
        return models

    def recompute_iqa_from_thumbnails(self, batch_size: int = 64):
        """Recompute supplementary IQA metrics from stored thumbnails.

        Auto-detects the accelerator and groups models into passes:
        - >=8GB dedicated VRAM: all 3 models at once (~6GB), single DB pass
        - <8GB dedicated VRAM: one model at a time (~2GB each), 3 DB passes
        - Apple Metal: one model at a time — deliberately conservative, because
          its memory IS system RAM shared with macOS and every other running
          application, so co-loading models there is not the same bet as
          co-loading them in a dedicated VRAM budget
        - CPU-only: one model at a time

        Incremental: skips columns already populated per photo.
        Skips face_quality_iqa for photos without faces, and for a photo TOPIQ
        NR-Face already declined on its current scan (``iqa_declined``).
        Skips liqe_score for a photo whose stored thumbnail is too small for
        LIQE (decided from its header, before any decode; nothing is recorded).
        An out-of-memory error or any other failure is not remembered: that
        photo is selected again next run.
        """
        import time
        from models.model_manager import ModelManager, card_gb

        columns = [col for _, col in self._IQA_MODELS]
        if not columns:
            raise LicenceError(
                "No IQA model is available to recompute under the active licensing policy: "
                "the pyiqa models are refused in commercial mode and iqa_extended.qrealign is off.")

        start_time = time.time()

        # Count work per column. A column that stays NULL by design for a photo
        # (face_quality_iqa without a face) is not work, or a library whose only
        # NULLs are faceless photos would never reach "nothing to do".
        with get_connection(self.db_path) as conn:
            for model_name, column in self._IQA_MODELS:
                count = conn.execute(
                    f"SELECT COUNT(*) FROM photos WHERE {self._iqa_needs_score_sql(column)} "
                    "AND thumbnail_bytes IS NOT NULL"
                ).fetchone()[0]
                logger.info("  %s -> %s: %s NULL", model_name, column, count)

            where_any_null = " OR ".join(self._iqa_needs_score_sql(c) for c in columns)
            total = conn.execute(
                f"SELECT COUNT(*) FROM photos WHERE ({where_any_null}) AND thumbnail_bytes IS NOT NULL"
            ).fetchone()[0]

        if total == 0:
            logger.info("All IQA columns already populated, nothing to do.")
            return

        # Auto-detect VRAM and group models into passes
        accelerator = ModelManager.detect_accelerator()
        vram_gb = card_gb(ModelManager, accelerator)
        model_names = [m for m, _ in self._IQA_MODELS]
        total_model_vram = sum(self._iqa_model_vram_gb(m) for m in model_names)

        if vram_gb >= total_model_vram + IQA_PASS_VRAM_MARGIN_GB:
            passes = [model_names]  # all at once
        else:
            passes = [[m] for m in model_names]  # one at a time

        device = describe_scoring_device(
            accelerator, vram_gb, ModelManager.detect_system_ram_gb()
        )
        logger.info("%d photos to score | %s | %d pass(es): %s",
                    total, device, len(passes), ", ".join("+".join(p) for p in passes))

        # Mutable counters shared across passes
        counters: dict[str, Any] = {'updated': {col: 0 for col in columns}, 'errors': 0,
                    'declined': 0, 'liqe_too_small': 0}

        for pass_models in passes:
            self._run_iqa_pass(pass_models, batch_size, counters)

        elapsed = time.time() - start_time
        minutes = elapsed / 60
        logger.info("\nIQA recompute complete in %.1f minutes:", minutes)
        for model_name, column in self._IQA_MODELS:
            logger.info("  %s: %s photos scored", column, counters['updated'][column])
        if counters['liqe_too_small']:
            logger.info("  liqe_score: %d photo(s) skipped, short side under %d px (stay NULL)",
                        counters['liqe_too_small'], LIQE_MIN_SHORT_SIDE)
        if counters['declined']:
            logger.info("  face_quality_iqa: %d photo(s) the model declined (no face found in "
                        "the thumbnail); not retried until the photo is rescanned",
                        counters['declined'])
        if counters['errors']:
            logger.error("  %s thumbnail decode errors", counters['errors'])
        logger.info("Run --recompute-average to update aggregate scores with new IQA metrics.")

    @staticmethod
    def _iqa_needs_score_sql(column):
        """SQL predicate: this photo still needs ``column`` computed by --recompute-iqa.

        ``face_quality_iqa`` is scored only for photos with a face (a faceless one
        is left NULL by design), so the same ``face_count`` condition applies to the
        up-front work count and to the rows each pass selects. A column in
        ``_IQA_DECLINING_MODELS`` is also not work for a photo its model declined
        on the photo's CURRENT scan (``iqa_declined`` row whose fingerprint still
        matches). Columns are qualified with ``photos.`` so the predicate works in
        the unaliased count queries and in the pass selector alike.
        """
        if column == 'face_quality_iqa':
            needs = f"photos.{column} IS NULL AND COALESCE(photos.face_count, 0) > 0"
        else:
            needs = f"photos.{column} IS NULL"
        model = _IQA_DECLINING_MODELS.get(column)
        if model is None:
            return f"({needs})"
        return (
            f"({needs} AND NOT EXISTS (SELECT 1 FROM iqa_declined d "
            f"WHERE d.photo_path = photos.path AND d.model = '{model}' "
            f"AND d.scan_fingerprint = {IQA_SCAN_FINGERPRINT_SQL}))"
        )

    def _iqa_model_vram_gb(self, model_name):
        """VRAM budget of one recompute-iqa model."""
        from models.model_manager import ModelManager
        if model_name == 'qrealign' and self.config.get_qrealign_size() == 'lite':
            return ModelManager.QREALIGN_LITE_VRAM_GB
        return ModelManager.MODEL_VRAM_REQUIREMENTS[model_name]

    def _make_iqa_scorer(self, model_name):
        """Loaded scorer for one recompute-iqa model; Q-ReAlign is native, the rest pyiqa."""
        if model_name == 'qrealign':
            licensing.require('qrealign_native')
            from models.qrealign_native import QReAlignNativeScorer
            from utils.device import get_device
            # --recompute-iqa builds a lightweight Facet, whose device is None; the
            # pyiqa scorers pick their own device, the native Q-ReAlign one does not.
            scorer = QReAlignNativeScorer(size=self.config.get_qrealign_size(),
                                          device=self.device or get_device())
        else:
            from models.pyiqa_scorer import PyIQAScorer
            scorer = PyIQAScorer(model_name=model_name)
        scorer.load()
        return scorer

    def _run_iqa_pass(self, model_names, batch_size, counters):
        """Run one IQA pass with the given models loaded simultaneously.

        Streams: the pending rowids are listed first (no BLOB), then each batch of
        ``batch_size`` rowids is fetched, decoded in a small thread pool, scored,
        written with ``executemany`` and committed, so only one decoded batch is
        resident at a time. A row no longer pending when its batch is fetched
        (deleted, scored or declined meanwhile) is dropped, so a batch can be short.
        """
        from concurrent.futures import ThreadPoolExecutor as _Pool

        col_map = dict(self._IQA_MODELS)  # model_name -> column
        pass_columns = [col_map[m] for m in model_names]
        scorers = {}
        try:
            # Inside the try so a failure loading a later model still unloads the earlier ones.
            for model_name in model_names:
                column = col_map[model_name]
                scorers[column] = self._make_iqa_scorer(model_name)

            where_null = " OR ".join(self._iqa_needs_score_sql(c) for c in pass_columns)
            # One flag per column: whether THIS photo still needs it, from the selector's
            # own predicate (face_count, a prior decline), evaluated again at fetch time.
            need_flags = ", ".join(
                f"({self._iqa_needs_score_sql(c)}) AS need_{c}" for c in pass_columns)

            with get_connection(self.db_path) as conn:
                rowids = array.array('q', (
                    r[0] for r in conn.execute(
                        f"SELECT rowid FROM photos WHERE ({where_null}) "
                        "AND thumbnail_bytes IS NOT NULL ORDER BY rowid").fetchall()))
                if not rowids:
                    return

                label = "+".join(model_names) if len(model_names) > 1 else model_names[0]
                batch_size = max(1, int(batch_size))

                def _write(batch):
                    paths, images, cols = batch
                    for column, scorer in scorers.items():
                        indices = [i for i, nulls in enumerate(cols) if column in nulls]
                        if not indices:
                            continue
                        scores = scorer.score_batch([images[i] for i in indices])
                        # A None score leaves the column NULL (not counted) so the next
                        # run selects it again, unless the model declined on purpose.
                        rows = [(round(s, 2), paths[indices[j]])
                                for j, s in enumerate(scores) if s is not None]
                        conn.executemany(f"UPDATE photos SET {column} = ? WHERE path = ?", rows)
                        counters['updated'][column] += len(rows)
                        decline_model = _IQA_DECLINING_MODELS.get(column)
                        if decline_model is not None:
                            # Only the positions the model itself declined: an OOM or any
                            # other failure stays unrecorded so the next run retries it.
                            # SELECT ... WHERE (not VALUES) so the fingerprint is computed
                            # from the stored row and ON CONFLICT is not read as a join.
                            declined = [(decline_model, paths[indices[i]]) for i in scorer.last_declined]
                            conn.executemany(
                                "INSERT INTO iqa_declined (photo_path, model, scan_fingerprint) "
                                f"SELECT photos.path, ?, {IQA_SCAN_FINGERPRINT_SQL} "
                                "FROM photos WHERE photos.path = ? "
                                "ON CONFLICT(photo_path, model) DO UPDATE SET "
                                "scan_fingerprint = excluded.scan_fingerprint",
                                declined)
                            counters['declined'] += len(declined)
                        conn.commit()  # before the next model runs: the viewer cannot save while a write is open

                def _process(chunk, pool):
                    fetched = []
                    for start in range(0, len(chunk), _IQA_FETCH_CHUNK):
                        part = chunk[start:start + _IQA_FETCH_CHUNK]
                        marks = ",".join("?" * len(part))
                        fetched.extend(conn.execute(
                            f"SELECT path, {thumbnail_sql()} AS thumbnail, {need_flags} FROM photos "
                            f"WHERE rowid IN ({marks}) AND thumbnail_bytes IS NOT NULL ORDER BY rowid",
                            part).fetchall())
                    jobs = []
                    for row in fetched:
                        null_cols = [c for c in pass_columns if row[f'need_{c}']]
                        if null_cols:
                            jobs.append((row['path'], pool.submit(
                                _decode_iqa_thumbnail, row['thumbnail'], null_cols)))
                    del fetched
                    paths, images, cols = [], [], []
                    for path, future in jobs:
                        status, pil_img, scorable = future.result()
                        if status == 'error':
                            counters['errors'] += 1
                            continue
                        if status == 'liqe_small':
                            counters['liqe_too_small'] += 1
                        if not scorable:
                            continue
                        paths.append(path)
                        images.append(pil_img)
                        cols.append(scorable)
                    del jobs
                    if images:
                        _write((paths, images, cols))

                with _Pool(max_workers=_IQA_DECODE_WORKERS) as pool:
                    pending = []
                    for rowid in tqdm(rowids, desc=f"Scoring {label}"):
                        pending.append(rowid)
                        if len(pending) >= batch_size:
                            _process(pending, pool)
                            pending = []
                    if pending:
                        _process(pending, pool)
        finally:
            for scorer in scorers.values():
                try:
                    scorer.unload()
                except Exception:
                    logger.exception("Could not unload an IQA scorer")

    def get_exif_data(self, image_path):
        """Extracts camera metadata using ExifTool (fallback to Pillow).

        Uses persistent ExifTool process when available for better performance.
        """
        exif_data = {
            'date_taken': None, 'camera_model': None, 'lens_model': None,
            'iso': None, 'f_stop': None, 'shutter_speed': None, 'focal_length': None,
            'focal_length_35mm': None, 'gps_latitude': None, 'gps_longitude': None,
            'file_size': None, 'exposure_compensation': None, 'flash': None,
            'white_balance': None, 'metering_mode': None, 'exposure_mode': None,
            'artist': None, 'copyright': None,
        }

        # 1. Try persistent ExifTool (fastest - no subprocess spawn)
        try:
            from exiftool import get_exif_single
            result = get_exif_single(image_path)
            if result.get('camera_model'):
                return result
        except ImportError:
            pass
        except Exception as e:
            note_error(e)

        # 2. Fallback to subprocess ExifTool (Best for CR3/RAW)
        try:
            from exiftool import WITHOUT_XMP_DATE_ARGS, parse_exif_data, without_facet_date

            def read(*extra_args):
                result = run_exiftool_once('exiftool', ['-j', '-n', *extra_args], [str(image_path)], timeout=30)
                result.check_returncode()
                return json.loads(result.stdout.decode('utf-8', errors='replace'))[0]
            raw_data = without_facet_date(read(), lambda: read(*WITHOUT_XMP_DATE_ARGS))
            exif_data.update(parse_exif_data(raw_data or {}))

            if exif_data['camera_model']:
                return _sanitize_exif_numeric(exif_data)
        except Exception as e:
            note_error(e)

        # 3. Fallback to exifread (works with DNG, ARW, and most RAW formats)
        try:
            import exifread
            with open(image_path, 'rb') as f:
                tags = exifread.process_file(f, details=False)
            if tags:
                if 'EXIF DateTimeOriginal' in tags:
                    exif_data['date_taken'] = str(tags['EXIF DateTimeOriginal'])
                elif 'Image DateTimeOriginal' in tags:
                    exif_data['date_taken'] = str(tags['Image DateTimeOriginal'])
                if 'Image Model' in tags:
                    exif_data['camera_model'] = str(tags['Image Model'])
                if 'EXIF LensModel' in tags:
                    exif_data['lens_model'] = str(tags['EXIF LensModel'])
                try:
                    if 'EXIF ISOSpeedRatings' in tags:
                        exif_data['iso'] = int(tags['EXIF ISOSpeedRatings'].values[0])
                except (ValueError, IndexError, ZeroDivisionError):
                    pass
                try:
                    if 'EXIF FNumber' in tags:
                        exif_data['f_stop'] = float(tags['EXIF FNumber'].values[0])
                except (ValueError, IndexError, ZeroDivisionError):
                    pass
                if 'EXIF ExposureTime' in tags:
                    exif_data['shutter_speed'] = str(tags['EXIF ExposureTime'])
                try:
                    if 'EXIF FocalLength' in tags:
                        exif_data['focal_length'] = float(tags['EXIF FocalLength'].values[0])
                except (ValueError, IndexError, ZeroDivisionError):
                    pass
                try:
                    if 'EXIF FocalLengthIn35mmFilm' in tags:
                        exif_data['focal_length_35mm'] = float(tags['EXIF FocalLengthIn35mmFilm'].values[0])
                except (ValueError, IndexError, ZeroDivisionError):
                    pass
                try:
                    if 'EXIF ExposureBiasValue' in tags:
                        exif_data['exposure_compensation'] = float(tags['EXIF ExposureBiasValue'].values[0])
                except (ValueError, IndexError, ZeroDivisionError):
                    pass
                for column, tag in (('flash', 'EXIF Flash'), ('white_balance', 'EXIF WhiteBalance'),
                                    ('metering_mode', 'EXIF MeteringMode'),
                                    ('exposure_mode', 'EXIF ExposureMode')):
                    try:
                        if tag in tags:
                            # Not int(): clamp_exif_domains must still see a fraction to reject it.
                            exif_data[column] = float(tags[tag].values[0])
                    except (ValueError, IndexError, TypeError, ZeroDivisionError):
                        pass
                for column, tag in (('artist', 'Image Artist'), ('copyright', 'Image Copyright')):
                    if tag in tags:
                        exif_data[column] = clean_exif_text(str(tags[tag]))
                exif_data['file_size'] = _stat_size(image_path)
                clamp_exif_domains(exif_data)
                if exif_data['camera_model']:
                    return _sanitize_exif_numeric(exif_data)
        except Exception as e:
            note_error(e)

        # 4. Fallback to Pillow (JPEG and TIFF/DNG via modern getexif API)
        try:
            from PIL import ExifTags, Image
            with Image.open(image_path) as img:
                exif = img.getexif()
                all_tags = dict(exif.items())
                exif_ifd = exif.get_ifd(0x8769)
                if exif_ifd:
                    all_tags.update(exif_ifd)
            if all_tags:
                for tag, value in all_tags.items():
                    decoded = ExifTags.TAGS.get(tag, tag)
                    if decoded == 'DateTimeOriginal':
                        exif_data['date_taken'] = str(value)
                    elif decoded == 'Model':
                        exif_data['camera_model'] = str(value)
                    elif decoded == 'LensModel':
                        exif_data['lens_model'] = str(value)
                    elif decoded == 'ISOSpeedRatings':
                        exif_data['iso'] = int(value[0]) if isinstance(value, tuple) else int(value)
                    elif decoded == 'FNumber':
                        exif_data['f_stop'] = float(value)
                    elif decoded == 'ExposureTime':
                        exif_data['shutter_speed'] = str(value)
                    elif decoded == 'FocalLength':
                        exif_data['focal_length'] = float(value)
                    elif decoded == 'FocalLengthIn35mmFilm':
                        exif_data['focal_length_35mm'] = float(value)
                    elif decoded in ('ExposureBiasValue', 'Flash', 'WhiteBalance', 'MeteringMode', 'ExposureMode'):
                        # Guarded per field: a malformed value must not stop the loop
                        # before the tags that follow it (focal length, lens).
                        # Not int(): clamp_exif_domains must still see a fraction to reject it.
                        key = {'ExposureBiasValue': 'exposure_compensation', 'Flash': 'flash',
                               'WhiteBalance': 'white_balance', 'MeteringMode': 'metering_mode',
                               'ExposureMode': 'exposure_mode'}[decoded]
                        try:
                            exif_data[key] = float(value)
                        except (TypeError, ValueError, ZeroDivisionError):
                            pass
                    elif decoded in ('Artist', 'Copyright'):
                        exif_data[decoded.lower()] = clean_exif_text(str(value))
        except Exception as e:
            note_error(e)
            logger.warning("EXIF extraction failed for %s: %s", image_path, e)
        exif_data['file_size'] = _stat_size(image_path)
        clamp_exif_domains(exif_data)
        return _sanitize_exif_numeric(exif_data)

    # {path: raw companion name | '' | None} the scan already listed from disk
    # (facet._run_scan_pipeline sets it per scan); a save falls back to listing the folder.
    raw_companion_hints = None

    def raw_companions_for(self, paths):
        """``{path: companion}`` for ``paths``: the scan's hints, else the folder listed once."""
        from utils.file_types import find_raw_companions
        hints = self.raw_companion_hints or {}
        result = {p: hints[p] for p in paths if p in hints}
        missing = [p for p in paths if p not in hints]
        if missing:
            result.update(find_raw_companions(missing))
        return result

    def save_photos_batch(self, results):
        """
        Batch insert multiple photos in a single transaction for better performance.

        Args:
            results: List of result dicts. Each carries ``thumbnail`` (JPEG bytes),
                which the scan makes where it decodes the photo
                (``utils.image_loading.load_image_and_thumbnail``); this method
                never regenerates one.

        Raises:
            ValueError: a result has no ``thumbnail``.
        """
        if not results:
            return

        for res in results:
            if not res.get('thumbnail'):
                raise ValueError(
                    f"save_photos_batch needs res['thumbnail'] (made at decode time): "
                    f"{res.get('path')}")

        # Phase 2: Collect all face records for batch insert (including thumbnails,
        # landmarks and per-face quality signals — shared upsert: see db.schema)
        face_records = []
        embedding_model = active_embedding_model()
        for res in results:
            # face_details None = faces unknown (the face pass failed): not []
            face_details = res.get('face_details') or []
            for face in face_details:
                if face.get('embedding'):
                    face_records.append(face_upsert_row(res['path'], face, embedding_model))

        review_states = validate_review_paths(self.db_path, [res['path'] for res in results])
        companions = self.raw_companions_for([res['path'] for res in results])

        # Phase 3: Fast DB inserts (short transaction)
        from analyzers.form_facet import FORM_METRIC_COLUMNS
        with get_connection(self.db_path, row_factory=False) as conn:
            # face_details None = faces unknown: the old ones stay, but with the new size and thumbnail
            # stored below nothing else would tell that their places are in another picture.
            unknown_faces = {res['path'] for res in results if res.get('face_details', ()) is None}
            edited_paths = {res['path'] for res in results if shows_another_picture(
                conn, res['path'], res.get('file_size'), (res['image_width'], res['image_height']),
                functools.partial(res.get, 'thumbnail'))}
            # Preparing the INSERT below reads the search index. After a read SQLite refuses a busy
            # library at once; asked for first, the write lock waits for a viewer that is saving.
            conn.execute('BEGIN IMMEDIATE')
            forget_face_places(conn, edited_paths & unknown_faces)
            apply_review_states(conn, review_states)
            # A file can still hold a correction its photo no longer has: such a photo keeps its
            # camera time. Known before the save, so that the stored date does not change twice,
            # which would block an undo of an earlier date change.
            kept_dates = dates_after_reset(conn, {res['path']: res.get('date_taken') for res in results})
            # Batch insert photos
            for res in results:
                if res['path'] in kept_dates:
                    res['date_taken'] = kept_dates[res['path']]
                # Optional extended-IQA columns default to NULL for callers/passes
                # that did not compute them (named-param INSERT needs every key).
                res.setdefault('qrealign_score', None)
                res.setdefault('qrealign_planned', False)
                res.setdefault('aesthetic_v25', None)
                res.setdefault('deqa_score', None)
                res.setdefault('subject_bbox', None)
                res.setdefault('tag_model', None)
                res.setdefault('eyes_open_score', None)
                res['raw_companion'] = companions.get(res['path'])
                res.setdefault('channel_clip_shadow_pct', None)
                res.setdefault('channel_clip_highlight_pct', None)
                for exif_col in EXIF_META_COLUMNS:
                    res.setdefault(exif_col, None)
                for form_col in FORM_METRIC_COLUMNS:
                    res.setdefault(form_col, None)
                conn.execute(_photos_upsert(f'''
                    INSERT OR REPLACE INTO photos (
                        path, filename, category, image_width, image_height,
                        date_taken, camera_model, lens_model, iso, f_stop,
                        shutter_speed, focal_length, focal_length_35mm, aesthetic, face_count, face_quality,
                        eye_sharpness, face_sharpness, face_ratio, tech_sharpness, color_score,
                        exposure_score, comp_score, isolation_bonus, is_blink, eyes_open_score, phash, aggregate,
                        clip_embedding, raw_sharpness_variance, histogram_data, histogram_spread,
                        mean_luminance, histogram_bimodality, power_point_score, raw_color_entropy,
                        raw_eye_sharpness, config_version,
                        shadow_clipped, highlight_clipped,
                        channel_clip_shadow_pct, channel_clip_highlight_pct,
                        is_silhouette, is_group_portrait, leading_lines_score,
                        face_confidence, is_monochrome, mean_saturation,
                        dynamic_range_stops, noise_sigma, contrast_score, tags, tag_model,
                        quality_score, topiq_score, composition_explanation, scoring_model, composition_pattern,
                        aesthetic_iaa, face_quality_iqa, liqe_score,
                        qrealign_score, aesthetic_v25, deqa_score,
                        subject_sharpness, subject_prominence, subject_placement, bg_separation, subject_bbox,
                        form_symmetry, form_balance, form_edge_entropy, form_fractal, color_harmony,
                        gps_latitude, gps_longitude, raw_companion,
                        file_size, exposure_compensation, flash, white_balance, metering_mode,
                        exposure_mode, artist, copyright, scanned_at, render_version, date_added
                    )
                    VALUES (
                        :path, :filename, :category, :image_width, :image_height,
                        :date_taken, :camera_model, :lens_model, :iso, :f_stop,
                        :shutter_speed, :focal_length, :focal_length_35mm, :aesthetic, :face_count, :face_quality,
                        :eye_sharpness, :face_sharpness, :face_ratio, :tech_sharpness, :color_score,
                        :exposure_score, :comp_score, :isolation_bonus, :is_blink, :eyes_open_score, :phash, :aggregate,
                        :clip_embedding, :raw_sharpness_variance, :histogram_data, :histogram_spread,
                        :mean_luminance, :histogram_bimodality, :power_point_score, :raw_color_entropy,
                        :raw_eye_sharpness, :config_version,
                        :shadow_clipped, :highlight_clipped,
                        :channel_clip_shadow_pct, :channel_clip_highlight_pct,
                        :is_silhouette, :is_group_portrait, :leading_lines_score,
                        :face_confidence, :is_monochrome, :mean_saturation,
                        :dynamic_range_stops, :noise_sigma, :contrast_score, :tags, :tag_model,
                        :quality_score, :topiq_score, :composition_explanation, :scoring_model, :composition_pattern,
                        :aesthetic_iaa, :face_quality_iqa, :liqe_score,
                        :qrealign_score, :aesthetic_v25, :deqa_score,
                        :subject_sharpness, :subject_prominence, :subject_placement, :bg_separation, :subject_bbox,
                        :form_symmetry, :form_balance, :form_edge_entropy, :form_fractal, :color_harmony,
                        :gps_latitude, :gps_longitude, :raw_companion,
                        :file_size, :exposure_compensation, :flash, :white_balance, :metering_mode,
                        :exposure_mode, :artist, :copyright, datetime('now'), {DISPLAY_RENDER_VERSION}, {DATE_ADDED_NOW_SQL}
                    )
                '''), res)
                # A full save replaces the observation even when two scans land
                # in the same timestamp second with equal thumbnail lengths.
                # Do not let the old intentional decline survive that collision.
                conn.execute('DELETE FROM iqa_declined WHERE photo_path=?', (res['path'],))
            save_thumbnails(conn, [(res['path'], res['thumbnail']) for res in results])

            # A photo corrected before the camera time was kept gets the scanned file time
            # as its camera time; a recorded one is never replaced (db/camera_dates.py).
            fill_camera_dates(conn, [(res['path'], res.get('date_taken')) for res in results])

            # Refresh faces for every photo we just wrote (the UPSERT no longer
            # cascade-deletes them) — this also clears stale faces on a photo
            # that lost all its faces on re-scan — then batch-insert the fresh rows.
            # A photo whose face analysis failed (face_details is None) keeps its
            # stored faces: unknown is not "lost all its faces".
            # Named persons keep their faces across the replacement, and a face keeps
            # what users decided about it: the new rows are matched by box overlap, or
            # by embedding on an edited photo (db.person_carry_over).
            replace_photo_faces(
                conn, [res['path'] for res in results if res['path'] not in unknown_faces],
                face_records, FACES_UPSERT_SQL,
                defer_centroids=self._pending_centroid_persons, review_states=review_states,
                edited_paths=edited_paths)

            # Sync clip embeddings to photos_vec for vector search
            vec_records = [
                (res['path'], res['clip_embedding'])
                for res in results
                if res.get('clip_embedding')
            ]
            sync_vec_batch(conn, vec_records)

            # Every row above rewrote `tags`; keep an in-use photo_tags lookup in step.
            sync_photo_tags(conn, [res['path'] for res in results])

            # Commit the entire batch in one transaction
            conn.commit()

        # Emit plugin events
        from plugins import get_plugin_manager
        pm = get_plugin_manager()
        if pm:
            for res in results:
                event_data = {
                    'path': res.get('path'),
                    'filename': res.get('filename'),
                    'aggregate': res.get('aggregate', 0),
                    'aesthetic': res.get('aesthetic', 0),
                    'comp_score': res.get('comp_score', 0),
                    'category': res.get('category', ''),
                    'tags': res.get('tags', ''),
                }
                pm.emit('on_score_complete', event_data)
                if (res.get('aggregate') or 0) >= pm.high_score_threshold:
                    pm.emit('on_high_score', event_data)

    # ============================================
    # PARTIAL UPDATE METHODS (for multi-pass mode)
    # ============================================

    def save_photos_partial(self, batch, refresh_faces):
        """Persist a restricted single-pass chunk, updating only its own columns.

        ``batch`` is a list of ``(res, photo, computed_columns)`` (``photo`` a
        ``PhotoPixels`` or a Pillow image) where
        ``computed_columns`` names the DB columns the executed pass produced.
        Only those columns are written on an existing row. A thumbnail is
        generated only for a genuinely new file. ``refresh_faces`` gates the
        faces delete+reinsert so a non-face pass keeps person assignments,
        thumbnails and landmarks intact.
        """
        if not batch:
            return

        def thumbnail(res, photo):
            return generate_photo_thumbnail(as_pil(thumbnail_source(res['path'], photo)))

        new_paths = filter_unscanned_paths(self.db_path, [res['path'] for res, _, _ in batch])
        new_thumbnails = [(res['path'], thumbnail(res, photo)) for res, photo, _ in batch if res['path'] in new_paths]
        # Inserted for a new file only (a core column), so only new files need a listing.
        companions = self.raw_companions_for(list(new_paths))
        for res, _, _ in batch:
            res['raw_companion'] = companions.get(res['path'])

        face_records = []
        if refresh_faces:
            embedding_model = active_embedding_model()
            for res, _, _ in batch:
                for face in res.get('face_details') or []:
                    if face.get('embedding'):
                        face_records.append(face_upsert_row(res['path'], face, embedding_model))

        review_states = validate_review_paths(self.db_path, [res['path'] for res, _, _ in batch])
        with get_connection(self.db_path, row_factory=False) as conn:
            edited_paths = {res['path'] for res, photo, _ in batch if refresh_faces and shows_another_picture(
                conn, res['path'], res.get('file_size'), photo.size, functools.partial(thumbnail, res, photo))}
            conn.execute('BEGIN IMMEDIATE')  # as in save_photos_batch
            apply_review_states(conn, review_states)
            for res, _, computed_columns in batch:
                # A caller that never read the file metadata binds NULL for it.
                conn.execute(_photos_partial_upsert(computed_columns),
                             {**dict.fromkeys(EXIF_META_COLUMNS), **res})
            save_thumbnails(conn, new_thumbnails)

            if refresh_faces:
                replace_photo_faces(
                    conn,
                    [res['path'] for res, _, _ in batch
                     if not ('face_details' in res and res['face_details'] is None)],
                    face_records, FACES_UPSERT_SQL,
                    defer_centroids=self._pending_centroid_persons, review_states=review_states,
                    edited_paths=edited_paths)

            sync_vec_batch(conn, [
                (res['path'], res['clip_embedding'])
                for res, _, computed_columns in batch
                if 'clip_embedding' in computed_columns and res.get('clip_embedding')
            ])

            sync_photo_tags(conn, [
                res['path'] for res, _, computed_columns in batch
                if 'tags' in computed_columns
            ])

            conn.commit()

    def commit(self):
        with get_connection(self.db_path, row_factory=False) as conn:
            conn.commit()

    def flush_person_centroids(self):
        """Rebuild the centroid of every person a rescan batch re-attached faces to.

        ``save_photos_batch`` / ``save_photos_partial`` defer this (a person with
        thousands of faces would otherwise have every embedding re-read per
        batch). Call it once when the scan ends, in a ``finally`` and after the
        worker threads are joined. Returns the number of persons rebuilt.
        """
        pending = self._pending_centroid_persons
        if not pending:
            return 0
        person_ids = set(pending)
        with get_connection(self.db_path, row_factory=False) as conn:
            recompute_person_centroids(conn, person_ids)
        pending.difference_update(person_ids)
        return len(person_ids)


# ============================================
# HELPER FUNCTIONS
# ============================================

# The one read ``process_bursts`` makes: EVERY row, through the covering index
# ``idx_post_scan`` (db/schema.py ``POST_SCAN_INDEXES``). Its column list IS the contract:
# every non-subquery column named here must be in that index, or this scan walks the table
# (and its thumbnails) again. ``learned_scores`` is probed by its own autoindex. The read has
# no ORDER BY on purpose: the grouping order is pinned in Python (see ``process_bursts``), so
# the result no longer depends on which index the planner picks.
_BURST_ROWS_SQL = (
    "SELECT rowid AS rid, path, date_taken, phash, is_burst_lead, burst_group_id, "
    + LEAD_SCORE_COLUMNS_SQL + " FROM photos"
)

# The decisions, which ``idx_post_scan`` does not hold: ``idx_burst_reviewed`` and ``idx_review_progress`` answer
# these two. A photo row is only read for joined files.
_REVIEWED_ROWS_SQL = "SELECT rowid FROM photos WHERE burst_reviewed = 1"


def _decided_rows_sql(accounts):
    return f"SELECT rowid, {decisions_sql(accounts)} FROM photos WHERE {maybe_decided_sql(accounts)}"


# A frame joins the series of one of this many frames before it. With 1, one odd frame ends a
# series; the further back, the more often two different scenes are joined.
_SERIES_LOOK_BACK = 3


def _ai_edits_by_original(conn, photos):
    """``{original rowid: [edit rows]}`` over ``photos`` (the rows that take part in grouping).

    An edit is kept with its original only when the chain of originals it was made from ends at
    a photo that is not itself an edit (a cycle is left to ordinary grouping). A database
    without ``photo_ai_edits`` has no edits.
    """
    try:
        source_of = dict(conn.execute("SELECT edit_path, source_path FROM photo_ai_edits").fetchall())
    except sqlite3.OperationalError:
        return {}
    if not source_of:
        return {}
    by_path = {p['path']: p for p in photos}
    edits_of = {}
    for path, source in source_of.items():
        edit, original = by_path.get(path), by_path.get(source)
        if edit is None or original is None:
            continue
        seen, root = {path}, source
        while root in source_of and root not in seen:
            seen.add(root)
            root = source_of[root]
        if root in seen or root not in by_path:
            continue
        edits_of.setdefault(original['rid'], []).append(edit)
    return edits_of


def _read_decisions(conn, decided_rows_sql):
    """What ``process_bursts`` reads of the user's decisions: files gone, bursts reviewed, photos kept or rejected."""
    from db.file_state import gone_paths

    return (gone_paths(conn), {rid for (rid,) in conn.execute(_REVIEWED_ROWS_SQL)},
            {rid: (kept, rejected) for rid, kept, rejected in conn.execute(decided_rows_sql)})


def process_bursts(db_path, config_path=None, scan_goes_on=False):
    """Flags the best image in groups of visually similar photos: the one ``pick_burst_lead`` chooses.

    Reads every row once, groups the rows that carry a phash in memory, and writes ONLY the
    rows whose ``(is_burst_lead, burst_group_id)`` pair differs from the stored one, so a
    second run on an unchanged library writes nothing. Rows without a phash take no part in
    grouping: they are standalone (``is_burst_lead = 1``) and keep their ``burst_group_id``.
    The photos kept when a burst was culled stay its leads.
    Returns the number of burst groups.

    ``scan_goes_on`` is for a pass in the middle of a scan, while the viewer is in use. The pass at the
    end settles everything, so this one leaves out the plugin events, and a group keeps a number its
    photos already have: numbering by date would rewrite nearly every row, with the library locked,
    when older photos were added. A group that nothing joined keeps its lead too, unless one of its
    photos is marked: the gallery leaves the leads to the next pass. If somebody
    decided about photos while it computed, it writes nothing and returns None, because it would
    undo that.
    """
    # Load burst detection settings from config
    config = ScoringConfig(config_path)
    burst_config = config.get_burst_detection_settings()
    similarity_percent = burst_config.get('similarity_threshold_percent', 88)
    time_window_minutes = burst_config.get('time_window_minutes', 60)
    rapid_burst_seconds = burst_config.get('rapid_burst_seconds', 5)
    embedding_cosine_threshold = float(burst_config.get('embedding_cosine_threshold', 0.0) or 0.0)

    # Convert percentage to hamming distance (64-bit phash)
    # 100% = 0 distance, 0% = 64 distance
    max_hamming_distance = int(64 * (1 - similarity_percent / 100))

    logger.info(
        "Processing burst groups (rapid<=%ss, similarity>=%s%%, window=%smin%s)...",
        rapid_burst_seconds, similarity_percent, time_window_minutes,
        f", cosine>={embedding_cosine_threshold:.2f}" if embedding_cosine_threshold > 0 else "",
    )

    from db.connection import accounts_in_use
    from db.file_state import reassign_gone_leads
    from db.made_from import leave_all_groups, stands_alone_paths
    from utils.date_utils import parse_date
    from utils.selection import pick_burst_lead, pick_burst_leads

    with get_connection(db_path) as conn:
        rows = conn.execute(_BURST_ROWS_SQL).fetchall()
        decided_rows_sql = _decided_rows_sql(accounts_in_use())
        decisions = _read_decisions(conn, decided_rows_sql)
        gone, reviewed, decided = decisions

        # Photos without phash are not part of burst detection.
        photos = [dict(r) for r in rows if r['phash'] is not None]
        if not photos:
            return 0

        # The grouping order. SQLite's ``ORDER BY date_taken`` left the order of equal dates to
        # the plan; the plan the old query used (a backward walk of idx_date_taken_desc) yields
        # NULL dates first and equal dates by DESCENDING rowid, so that is pinned here. ``str()``
        # keeps a stray non-text date from raising TypeError against text (the column is TEXT).
        photos.sort(key=lambda p: (
            p['date_taken'] is not None,
            str(p['date_taken']) if p['date_taken'] is not None else '',
            -p['rid'],
        ))
        # Parsed once per photo, not once per pair.
        for p in photos:
            p['_date'] = parse_date(p['date_taken'])
            p['burst_reviewed'] = p['rid'] in reviewed
            p['kept'], p['rejected'] = decided.get(p['rid'], (0, 0))

        # An imported AI edit is a version of its original, not a frame to detect: it is taken
        # out of the time-ordered grouping (where an edit's changed phash, or a date unlike its
        # original's, would split the original's burst) and put back into its original's burst.
        edits_of = _ai_edits_by_original(conn, photos)
        attached = {e['rid'] for edits in edits_of.values() for e in edits}
        if attached:
            photos = [p for p in photos if p['rid'] not in attached]
        # A photo made from others stands alone, with its own edits, however much it looks like its sources.
        alone_paths = stands_alone_paths(conn)
        alone = [p for p in photos if p['path'] in alone_paths]
        photos = [p for p in photos if p['path'] not in alone_paths]

        # Build person_id lookup only if faces exist
        photo_persons = {}
        has_faces = conn.execute("SELECT 1 FROM faces LIMIT 1").fetchone()
        if has_faces:
            face_data = conn.execute(
                "SELECT photo_path, person_id FROM faces WHERE person_id IS NOT NULL"
            ).fetchall()
            for row in face_data:
                photo_persons.setdefault(row['photo_path'], set()).add(row['person_id'])

        # Load normalized embeddings only when an embedding cosine gate is configured.
        # Streamed row by row: a fetchall would hold every raw BLOB next to its decoded
        # vector, doubling the peak (about 4 * dim bytes per photo is the floor).
        photo_embeddings = {}
        if embedding_cosine_threshold > 0:
            from utils.embedding import bytes_to_normalized_embedding
            for er in conn.execute(
                "SELECT path, clip_embedding FROM photos "
                "WHERE phash IS NOT NULL AND clip_embedding IS NOT NULL"
            ):
                vec = bytes_to_normalized_embedding(er['clip_embedding'])
                if vec is not None:
                    photo_embeddings[er['path']] = vec

        def phash_distance(hash1, hash2):
            """Compute hamming distance between two hex phash strings."""
            if not hash1 or not hash2:
                return 999
            return bin(int(hash1, 16) ^ int(hash2, 16)).count('1')

        def shares_person(path1, path2):
            """Check if two photos share at least one identified person."""
            persons1 = photo_persons.get(path1, set())
            persons2 = photo_persons.get(path2, set())
            # If either has no identified faces, allow grouping
            if not persons1 or not persons2:
                return True
            # Otherwise require at least one shared person
            return bool(persons1 & persons2)

        def embedding_consistent(path1, path2):
            """Require semantic similarity when both photos carry compatible embeddings."""
            if embedding_cosine_threshold <= 0:
                return True
            e1 = photo_embeddings.get(path1)
            e2 = photo_embeddings.get(path2)
            if e1 is None or e2 is None or e1.shape != e2.shape:
                return True
            return float(np.dot(e1, e2)) >= embedding_cosine_threshold

        def is_similar_to_burst(photo, burst, threshold, time_limit, rapid_seconds):
            """Check if photo belongs to burst - rapid shots require face consistency."""
            photo_date = photo['_date']
            if photo_date is None:
                return False

            # Newest frame first, and stop once this frame and all before it are too old to match:
            # a long series is not walked in full.
            window = max(rapid_seconds, time_limit * 60)
            for b in reversed(burst):
                b_date = b['_date']
                if b_date is None:
                    continue
                if (photo_date - b['_newest']).total_seconds() > window:
                    break

                time_diff = abs((photo_date - b_date).total_seconds())

                # Rapid burst: within N seconds AND face-consistent AND visually similar
                # Use relaxed phash threshold (2x normal) for rapid bursts
                if time_diff <= rapid_seconds:
                    if shares_person(photo['path'], b['path']):
                        if phash_distance(photo['phash'], b['phash']) <= threshold * 2:
                            if embedding_consistent(photo['path'], b['path']):
                                return True

                # Slow burst: within time window AND visually similar
                if time_diff <= time_limit * 60:
                    if phash_distance(photo['phash'], b['phash']) <= threshold:
                        if embedding_consistent(photo['path'], b['path']):
                            return True

            return False

        # The state every row should end in: rowid -> (is_burst_lead, burst_group_id).
        # A phash row defaults to "not a lead, in no group"; finalizing its burst overwrites
        # that. A phash-less row is a standalone lead and its group id is left as stored.
        wanted = {}
        for r in rows:
            if r['phash'] is None:
                wanted[r['rid']] = (1, r['burst_group_id'])
        for p in photos:
            wanted[p['rid']] = (0, None)

        burst_groups_for_emit = []
        taken = {None}  # the stored numbers no further group may keep, for ``scan_goes_on``
        new_numbers = itertools.count(1 + max(
            (r['burst_group_id'] for r in rows if r['burst_group_id'] is not None), default=-1)) if scan_goes_on else None

        def finalize_burst(burst, burst_id):
            """Settle one burst, with its members' AI edits; True when it is a group (2+ frames)."""
            burst = list(burst)
            for p in burst:  # grows as it goes, so an edit of an edit comes along too
                burst.extend(edits_of.get(p['rid'], ()))
            # Composite best-of: aggregate dominates, eyes-open / expression /
            # sharpness break near-ties toward the better keeper frame. A photo whose file is
            # gone leads only a burst with no file left.
            on_disk = [p for p in burst if p['path'] not in gone] or burst
            winner = pick_burst_lead(on_disk)
            leads = {p['rid'] for p in pick_burst_leads(on_disk)}
            grouped = len(burst) >= 2
            if grouped and scan_goes_on:
                stored = {p['burst_group_id'] for p in burst}
                if len(stored) == 1 and None not in stored and not any(p['kept'] or p['rejected'] for p in on_disk):
                    # Nothing joined it. The scores would move back a lead that the bracket pass or a
                    # rejection by a user account chose.
                    leads = {p['rid'] for p in on_disk if p['is_burst_lead']} or leads
                free = [p['burst_group_id'] for p in burst if p['burst_group_id'] not in taken]
                burst_id = free[0] if free else next(new_numbers)
                taken.add(burst_id)
            for p in burst:
                wanted[p['rid']] = (1 if p['rid'] in leads else 0, burst_id if grouped else None)
            if grouped:
                burst_groups_for_emit.append({
                    'burst_group_id': burst_id,
                    'photo_count': len(burst),
                    'best_path': winner['path'],
                    'paths': [p['path'] for p in burst],
                })
            return grouped

        # Bursts that can still grow, in the order of their first frame, which numbers the groups.
        open_bursts = deque()
        # The burst of each of the last frames, newest last; a burst in none of them is complete.
        recent = deque(maxlen=_SERIES_LOOK_BACK)
        group_id = 0
        for photo in photos:
            candidates = {id(burst): burst for burst in reversed(recent)}.values()
            home = next((burst for burst in candidates if is_similar_to_burst(
                photo, burst, max_hamming_distance, time_window_minutes, rapid_burst_seconds)), None)
            if home is None:
                home = []
                open_bursts.append(home)
            # The latest date in the burst so far. Not simply this frame's: the order is that of the
            # date texts, and "2024-05-01" sorts before every "2024:..." date of the same year.
            photo['_newest'] = max(photo['_date'], home[-1]['_newest']) if home else photo['_date']
            home.append(photo)
            recent.append(home)
            while not any(open_bursts[0] is burst for burst in recent):
                group_id += finalize_burst(open_bursts.popleft(), group_id)
        for burst in [*open_bursts, *([p] for p in alone)]:
            group_id += finalize_burst(burst, group_id)

        # Write only what differs from the stored pair. A row that left a group is written
        # with burst_group_id = NULL explicitly; there is no blanket reset.
        changed = [r for r in rows if (r['is_burst_lead'], r['burst_group_id']) != wanted[r['rid']]]
        if changed and scan_goes_on:
            conn.execute("BEGIN IMMEDIATE")
            written = 0
            if _read_decisions(conn, decided_rows_sql) == decisions:
                # The leads as well: a rejection by a user account shows only in them.
                written = conn.executemany(
                    "UPDATE photos SET is_burst_lead = ?, burst_group_id = ? WHERE rowid = ? "
                    "AND is_burst_lead IS ? AND burst_group_id IS ? AND is_duplicate_lead IS ?",
                    ((*wanted[r['rid']], r['rid'], r['is_burst_lead'], r['burst_group_id'], r['is_duplicate_lead'])
                     for r in changed),
                ).rowcount
            if written != len(changed):
                conn.rollback()
                return None
        elif changed:
            conn.executemany(
                "UPDATE photos SET is_burst_lead = ?, burst_group_id = ? WHERE rowid = ?",
                ((*wanted[r['rid']], r['rid']) for r in changed),
            )
        leave_all_groups(conn)
        conn.commit()
        logger.info("Burst state: %d rows changed", len(changed))
        logger.info("Assigned %d burst groups", group_id)

    reassign_gone_leads(db_path)

    # Emit plugin events for burst groups
    from plugins import get_plugin_manager
    pm = get_plugin_manager()
    if pm and not scan_goes_on:
        for group_data in burst_groups_for_emit:
            pm.emit('on_burst_detected', group_data)
    return group_id


def process_single_photo(photo_path, scorer):
    """Worker function to handle image loading and metadata extraction.

    Loads through the same metrics-profile decode a scan uses, so a --dry-run
    preview reports the scores the scan would actually store.
    """
    try:
        current_pil, img_cv = load_image_from_path(photo_path)
        if current_pil is None:
            return None, f"could not load {photo_path}"
        # Run the scoring (The AI parts will still use the GPU lock)
        res = scorer.score_photo_from_pil(current_pil, img_cv, str(photo_path))
        return res, current_pil
    except Exception as e:
        licensing.reraise_if_refused()
        return None, str(e)
