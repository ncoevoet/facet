"""Shrink stored face crops in place, without the originals.

Older scans enlarged every face crop to ``face_thumbnail_size`` and saved it at
a higher JPEG quality. This pass gives an enlarged crop its source size back
(computed from the stored box and padding) and re-encodes it.

A crop counts as converted when it is not larger than its target size and its
JPEG quantization table is that of the target quality or coarser, so a second
run reads it and writes nothing.
"""

import io
import json
import logging
import math
import os
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

from db.connection import get_connection
from utils.image_transforms import padded_face_bbox

logger = logging.getLogger("facet.face_crops")

BATCH_SIZE = 500
# Crop sides are truncated to whole pixels when they are stored.
_SIZE_SLACK = 2
# The scanners have always padded by 0.3; a smaller configured padding would
# understate the source size of those crops.
_SCAN_PADDING = 0.3
# Decoding, resizing and encoding release the GIL.
_WORKERS = min(8, os.cpu_count() or 1)


def _table_sum(jpeg):
    """``(sum of the luma quantization table, size)``; the lower the quality, the higher the sum."""
    with Image.open(io.BytesIO(jpeg)) as image:
        if image.format != 'JPEG':
            raise ValueError('not a JPEG')
        return sum(image.quantization[0]), image.size


def check_database(db_path):
    """Raise before anything is written or created when the pass cannot run here."""
    if not os.path.isfile(db_path):
        raise FileNotFoundError(db_path)
    with get_connection(db_path, read_only=True) as conn:
        conn.execute("""
            SELECT f.id, f.bbox_x1, f.bbox_y1, f.bbox_x2, f.bbox_y2, f.is_manual, f.face_thumbnail,
                   p.image_width, p.image_height, s.representative_face_id, s.face_thumbnail
            FROM faces f, photos p, persons s LIMIT 0
        """)


def _reference_table_sum(quality):
    buffer = io.BytesIO()
    Image.new('L', (8, 8)).save(buffer, format='JPEG', quality=quality)
    return _table_sum(buffer.getvalue())[0]


def source_long_side(face, size, padding):
    """Long side of the source pixels behind a stored crop, or None.

    None means the stored box cannot be trusted for this crop (manual face, no
    box, or a box whose shape is not the crop's), so its pixel size is kept.
    """
    box = tuple(face[name] for name in ('bbox_x1', 'bbox_y1', 'bbox_x2', 'bbox_y2'))
    if face['is_manual'] or not all(isinstance(value, (int, float)) for value in box):
        return None
    x1, y1, x2, y2 = (int(value) for value in box)
    if x2 <= x1 or y2 <= y1:
        return None
    pad_x, pad_y = int((x2 - x1) * padding), int((y2 - y1) * padding)
    width, height = face['image_width'], face['image_height']
    if not (width and height and x2 <= width and y2 <= height):
        width = height = math.inf   # not this box's frame: only the top and left edges are known
    left, top, right, bottom = padded_face_bbox((height, width), box, padding)
    candidates = [(x2 - x1 + 2 * pad_x, y2 - y1 + 2 * pad_y), (right - left, bottom - top)]
    long_side, short_side = max(size), min(size)
    for crop_width, crop_height in candidates:
        # Orientation must agree too: a turned crop is not this box's crop.
        if (crop_width - crop_height) * (size[0] - size[1]) < 0 and long_side - short_side > _SIZE_SLACK:
            continue
        expected = min(crop_width, crop_height) * long_side / max(crop_width, crop_height)
        if abs(expected - short_side) <= _SIZE_SLACK:
            return max(crop_width, crop_height)
    return None


class _Converter:
    def __init__(self, max_size, quality, padding):
        self.max_size = max_size
        self.quality = quality
        self.padding = max(padding, _SCAN_PADDING)
        self.done_table_sum = _reference_table_sum(quality)

    def convert(self, blob, face=None):
        """``(outcome, new_blob)``; ``new_blob`` is None unless the row should change.

        ``face`` is the row the box of this crop comes from; None keeps the
        pixel size.
        """
        import cv2
        import numpy as np

        try:
            table_sum, size = _table_sum(blob)
            source = source_long_side(face, size, self.padding) if face is not None else None
            target = max(size) if source is None else min(source, self.max_size)
            enlarged = max(size) > target + _SIZE_SLACK
            if not enlarged and table_sum >= self.done_table_sum:
                return 'already', None
            image = cv2.imdecode(np.frombuffer(blob, np.uint8), cv2.IMREAD_UNCHANGED)
            if image is None:
                return 'unreadable', None
            if enlarged:
                scale = target / max(size)
                image = cv2.resize(image, (max(1, round(size[0] * scale)), max(1, round(size[1] * scale))),
                                   interpolation=cv2.INTER_AREA)
            ok, encoded = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, self.quality])
        except (OSError, ValueError, TypeError, KeyError, SyntaxError, Image.DecompressionBombError, cv2.error):
            return 'unreadable', None
        if not ok or len(encoded) >= len(blob):
            return 'not_smaller', None
        return ('resized' if enlarged else 'recompressed'), encoded.tobytes()


def _new_stats():
    return dict.fromkeys(('faces', 'persons', 'resized', 'recompressed', 'already',
                          'not_smaller', 'unreadable', 'bytes_saved'), 0)


def shrink_face_thumbnails(db_path, max_size, quality, padding=_SCAN_PADDING,
                           dry_run=False, batch_size=BATCH_SIZE):
    """Convert ``faces.face_thumbnail`` and its copies in ``persons``.

    Commits one batch at a time, so it can be interrupted and started again.
    ``dry_run`` opens the database read-only and only counts.
    """
    converter = _Converter(max_size, quality, padding)
    stats = _new_stats()
    pool = ThreadPoolExecutor(max_workers=_WORKERS)
    try:
        with get_connection(db_path, read_only=dry_run) as conn:
            _convert_faces(conn, converter, pool, stats, dry_run, batch_size)
            _convert_persons(conn, converter, stats, dry_run, batch_size)
    finally:
        # Also on Ctrl-C: queued crops are dropped and the threads are joined.
        pool.shutdown(wait=True, cancel_futures=True)
    return stats


def _convert_faces(conn, converter, pool, stats, dry_run, batch_size):
    total = conn.execute('SELECT COUNT(*) FROM faces').fetchone()[0]
    seen = 0
    last_id = -2 ** 63
    while True:
        rows = conn.execute("""
            SELECT f.id, f.bbox_x1, f.bbox_y1, f.bbox_x2, f.bbox_y2, f.is_manual,
                   f.face_thumbnail, p.image_width, p.image_height
            FROM faces f LEFT JOIN photos p ON p.path = f.photo_path
            WHERE f.id > ? ORDER BY f.id LIMIT ?
        """, (last_id, batch_size)).fetchall()
        if not rows:
            return
        last_id = rows[-1]['id']
        crops = [row for row in rows if row['face_thumbnail'] is not None]
        updates = []
        results = pool.map(lambda row: converter.convert(row['face_thumbnail'], row), crops)
        for row, (outcome, new) in zip(crops, results):
            if new is None:
                stats[outcome] += 1
            else:
                updates.append((row['id'], row['face_thumbnail'], new, outcome))
        _apply_faces(conn, updates, stats, dry_run)
        seen += len(rows)
        logger.info("  %d of %d faces (%d to convert so far)", seen, total, stats['faces'])


def _count(stats, table, outcome, old, new):
    stats[table] += 1
    stats[outcome] += 1
    stats['bytes_saved'] += len(old) - len(new)


def _person_copies(conn, face_ids):
    """``{face id: [(person id, crop)]}`` with one scan of ``persons`` per batch.

    ``representative_face_id`` has no index, so asking once per face would scan
    the table once per face.
    """
    copies = {}
    for row in conn.execute(
            'SELECT id, representative_face_id, face_thumbnail FROM persons '
            'WHERE representative_face_id IN (SELECT value FROM json_each(?))', (json.dumps(face_ids),)):
        copies.setdefault(row['representative_face_id'], []).append((row['id'], row['face_thumbnail']))
    return copies


def _count_copy(stats, old, new):
    stats['persons'] += 1
    stats['bytes_saved'] += len(old) - len(new)


def _apply_faces(conn, updates, stats, dry_run):
    """Write one batch of faces and, in the same transaction, their person copies.

    An identical person copy takes the same pixels as its face, which only the
    face row's box could size.
    """
    if not updates:
        return
    if not dry_run:
        conn.execute('BEGIN IMMEDIATE')
    try:
        copies = _person_copies(conn, [row_id for row_id, _, _, _ in updates])
        for row_id, old, new, outcome in updates:
            # Compare-and-set: a crop the viewer replaced since it was read stays.
            if not dry_run and not conn.execute(
                    'UPDATE faces SET face_thumbnail = ? WHERE id = ? AND face_thumbnail = ?',
                    (new, row_id, old)).rowcount:
                continue
            _count(stats, 'faces', outcome, old, new)
            for person_id, crop in copies.get(row_id, ()):
                if crop != old:
                    continue
                if not dry_run and not conn.execute(
                        'UPDATE persons SET face_thumbnail = ? '
                        'WHERE id = ? AND representative_face_id = ? AND face_thumbnail = ?',
                        (new, person_id, row_id, old)).rowcount:
                    continue
                _count_copy(stats, old, new)
        if not dry_run:
            conn.commit()
    except BaseException:
        conn.rollback()
        raise


def _write_persons(conn, updates):
    """Apply one batch of person crops; returns the rows changed."""
    changed = []
    conn.execute('BEGIN IMMEDIATE')
    try:
        for row_id, old, new in updates:
            if conn.execute('UPDATE persons SET face_thumbnail = ? WHERE id = ? AND face_thumbnail = ?',
                            (new, row_id, old)).rowcount:
                changed.append((row_id, old, new))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return changed


def _convert_persons(conn, converter, stats, dry_run, batch_size):
    """Re-encode person crops that are not copies of a face crop; size is kept."""
    last_id = -2 ** 63
    while True:
        rows = conn.execute(
            'SELECT p.id, p.face_thumbnail, f.face_thumbnail AS face_crop FROM persons p '
            'LEFT JOIN faces f ON f.id = p.representative_face_id '
            'WHERE p.id > ? AND p.face_thumbnail IS NOT NULL ORDER BY p.id LIMIT ?',
            (last_id, batch_size)).fetchall()
        if not rows:
            return
        last_id = rows[-1]['id']
        updates = []
        for row in rows:
            outcome, new = converter.convert(row['face_thumbnail'])
            if outcome == 'unreadable':
                stats[outcome] += 1
            # A dry run left the copies unchanged and has counted them already.
            elif new is not None and not (dry_run and row['face_thumbnail'] == row['face_crop']):
                updates.append((row['id'], row['face_thumbnail'], new))
        if updates and not dry_run:
            updates = _write_persons(conn, updates)
        for _, old, new in updates:
            _count(stats, 'persons', 'recompressed', old, new)
