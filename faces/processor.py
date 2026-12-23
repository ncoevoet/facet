"""
Face extraction and thumbnail processing for Facet.

Bounded thread pool for parallel face operations; results are committed in
batches on the calling thread.
"""

from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing
from itertools import islice
import logging
import os
from pathlib import Path
import threading
import time

from db import get_connection
import licensing
from db.embedding_space import active_embedding_model
from db.person_carry_over import replace_photo_faces
from db.person_centroids import flush_centroids_safely, recompute_person_centroids
from db.schema import FACES_UPSERT_SQL, face_upsert_row
from processing.edited_photos import shows_another_picture

logger = logging.getLogger("facet.face_processor")

from utils import (
    DEFAULT_FACE_THUMBNAIL_QUALITY, RAW_EXTENSIONS,
    crop_face_with_padding, load_image_for_face_crop, load_image_from_path, thumbnail_source,
)
from utils.image_transforms import DEGENERATE_THUMBNAIL_PEAK, generate_photo_thumbnail
from faces.resource_monitor import FaceResourceMonitor

try:
    from tqdm import tqdm
except ImportError:
    def tqdm(iterable, **kwargs):
        desc = kwargs.get('desc', '')
        if desc:
            logger.info("%s...", desc)
        return iterable

# A RAW file may lack this much of its scanned size: rewriting its metadata, as Facet does
# too, can drop some padding. Real files cut by this much gave nearly the same face crops.
RAW_SIZE_TOLERANCE = 8 * 1024


def log_reattached(stats):
    """Say what became of the faces of named persons that were replaced, if any were."""
    if stats['reattached'] or stats['unmatched']:
        logger.info("Re-attached %d face(s) to named persons; %d previously named face(s) "
                    "found no matching detection (re-run clustering to place them).",
                    stats['reattached'], stats['unmatched'])


class FaceProcessor:
    """
    Bounded thread-pool processor for face operations with auto-tuning.

    Worker threads decode and analyze; results are committed in batches on the
    calling thread. The resource monitor adjusts batch_size while it runs.

    Used by:
    - extract_faces_from_existing() - GPU face detection
    - refill_face_thumbnails() - CPU thumbnail generation
    """

    def __init__(self, db_path, config, num_workers, batch_size, mode='extract',
                 face_analyzer=None, thumbnail_size=128,
                 thumbnail_quality=DEFAULT_FACE_THUMBNAIL_QUALITY, crop_padding=0.3,
                 replace=False, scanned_sizes=None):
        """
        Initialize the face processor.

        Args:
            db_path: Path to SQLite database
            config: Config dict with face_processing settings
            num_workers: Number of worker threads
            batch_size: Items to accumulate before DB write
            mode: 'extract' for face extraction or 'refill' for thumbnail generation
            face_analyzer: FaceAnalyzer instance (required for mode='extract')
            thumbnail_size: Size for face thumbnails (mode='refill')
            thumbnail_quality: JPEG quality for thumbnails (mode='refill')
            replace: mode='extract' only. Replace the stored faces of each photo that
                     was read and analysed, also with none; other photos keep theirs
            scanned_sizes: {photo_path: bytes at scan time}, to refuse cut RAW files and notice edited photos
        """
        self.db_path = db_path
        self.config = config
        self.num_workers = num_workers
        self.batch_size = batch_size
        self.mode = mode
        self.face_analyzer = face_analyzer
        self.thumbnail_size = thumbnail_size
        self.thumbnail_quality = thumbnail_quality
        self.crop_padding = crop_padding
        self.replace = replace
        self.scanned_sizes = scanned_sizes or {}

        self.failed = []  # (path, reason) of the photos that could not be read or analysed
        self._stale_centroids = set()  # named persons whose faces were replaced
        self.carried_over = Counter()  # 'reattached' and 'unmatched' of the committed replacements

        # Thread-safe config updates
        self.config_lock = threading.Lock()

        self._refused = set()  # photos already named in the log, guarded by config_lock

        # Metrics
        self.metrics = {
            'processed': 0,
            'skipped': 0,
            'errors': 0,
            'total_bytes': 0,
            'start_time': None,
        }

        # Resource monitor
        self.resource_monitor = FaceResourceMonitor(self, config)

    def _extract_one(self, photo_path):
        """Raise OSError when the photo cannot be decoded.

        Return None when no face is found, unless stored faces are being replaced:
        then "no face" is a result to write.
        """
        if self.replace:
            self._refuse_cut_raw(photo_path, self.scanned_sizes.get(photo_path))
        pil_img, img_cv = load_image_from_path(photo_path)
        if pil_img is None or img_cv is None:
            raise OSError("the file could not be read or decoded")
        if self.replace:
            self._refuse_black_frame(photo_path, img_cv)

        face_details = self.face_analyzer.analyze_faces(img_cv).get('face_details', [])
        # None means "faces unknown", and a face without an embedding cannot be stored:
        # neither says that the stored faces are gone.
        if self.replace and (face_details is None or (
                face_details and not any(face.get('embedding') for face in face_details))):
            raise OSError("its faces could not be analysed")
        if face_details or self.replace:
            return {'type': 'extract', 'photo_path': photo_path, 'face_details': face_details,
                    'edited': self.replace and self._is_edited(photo_path, pil_img)}
        return None

    def _is_edited(self, photo_path, pil_img):
        size = os.path.getsize(photo_path)
        if self.scanned_sizes.get(photo_path) in (None, size):  # most photos: no connection for them
            return False
        with get_connection(self.db_path, row_factory=False) as conn:
            return shows_another_picture(
                conn, photo_path, size, pil_img.size,
                lambda: generate_photo_thumbnail(thumbnail_source(photo_path, pil_img)))

    def _refusal(self, photo_path, reason):
        """The error for a photo that decodes to a wrong picture, logged once for all its faces."""
        with self.config_lock:
            first = photo_path not in self._refused
            self._refused.add(photo_path)
        if first:
            logger.error("Faces not read from %s: %s", photo_path, reason)
        return OSError(reason)

    def _refuse_cut_raw(self, photo_path, scanned_size):
        # A half-copied RAW file can decode to a full frame with garbage in its lower part.
        if (scanned_size is not None and Path(photo_path).suffix.lower() in RAW_EXTENSIONS
                and os.path.exists(photo_path) and os.path.getsize(photo_path) < scanned_size - RAW_SIZE_TOLERANCE):
            raise self._refusal(photo_path, "the file is smaller than when it was scanned")

    def _refuse_black_frame(self, photo_path, img_cv):
        # A cut RW2 can decode to an all-black frame. The frame is tested and not the crop,
        # because a face in a night photo can be that dark.
        if img_cv.max() < DEGENERATE_THUMBNAIL_PEAK:
            raise self._refusal(photo_path, "it decodes to an all-black frame")

    def _refill_one(self, item):
        """Regenerate one face thumbnail with the shared crop_face_with_padding() from
        image_utils, for consistency with FaceAnalyzer._crop_face_thumbnail().
        Raise OSError when the photo cannot be decoded."""
        face_id, photo_path, x1, y1, x2, y2, scanned_size = item
        self._refuse_cut_raw(photo_path, scanned_size)
        img_cv = load_image_for_face_crop(photo_path)
        if img_cv is None:
            raise OSError(f"Could not decode {photo_path}")
        self._refuse_black_frame(photo_path, img_cv)

        thumbnail = crop_face_with_padding(
            img_cv, [x1, y1, x2, y2], padding=self.crop_padding,
            size=self.thumbnail_size, quality=self.thumbnail_quality, use_cv2=True)
        if thumbnail is not None:
            return {'type': 'refill', 'face_id': face_id, 'thumbnail': thumbnail}
        return None

    def _completed_work(self, items):
        """Yield (item, future), keeping at most two jobs per worker in flight while the caller writes."""
        worker = self._extract_one if self.mode == 'extract' else self._refill_one
        remaining = iter(items)
        pool = ThreadPoolExecutor(max_workers=self.num_workers)
        try:
            pending = {pool.submit(worker, item): item for item in islice(remaining, 2 * self.num_workers)}
            while pending:
                ready, _ = wait(pending, return_when=FIRST_COMPLETED)
                slots = len(ready)
                while ready:
                    future = ready.pop()
                    yield pending.pop(future), future
                pending.update((pool.submit(worker, item), item) for item in islice(remaining, slots))
        finally:
            pool.shutdown(wait=True, cancel_futures=True)

    def _commit_batch(self, batch, progress):
        """Write and count one batch; on failure count it as errors and re-raise."""
        try:
            processed, thumbnail_bytes = self._write_batch(batch)
        except Exception:
            self.metrics['errors'] += len(batch)
            raise
        self.metrics['processed'] += processed
        self.metrics['skipped'] += len(batch) - processed
        self.metrics['total_bytes'] += thumbnail_bytes
        progress.update(len(batch))
        batch.clear()

    @staticmethod
    def _face_records(result, embedding_model):
        return [face_upsert_row(result['photo_path'], face, embedding_model)
                for face in result['face_details'] if face.get('embedding')]

    def _rebuild_stale_centroids(self):
        """Once per run: a person with thousands of faces is too costly to re-read per batch."""
        if not self._stale_centroids:
            return
        with get_connection(self.db_path, row_factory=False) as conn:
            recompute_person_centroids(conn, self._stale_centroids)

    def _write_batch(self, results):
        """Return the number of inputs saved and their refill bytes after commit."""
        embedding_model = active_embedding_model()
        processed = 0
        thumbnail_bytes = 0
        with get_connection(self.db_path, row_factory=False) as conn:
            # A correction committed after filtering must not be overwritten by
            # this queued extraction. Serialize the correction read and insert.
            conn.execute('BEGIN IMMEDIATE')
            if self.replace:
                # Old faces leave and new ones arrive in this one transaction.
                records = [record for result in results
                           for record in self._face_records(result, embedding_model)]
                stats = replace_photo_faces(conn, [result['photo_path'] for result in results], records,
                                            FACES_UPSERT_SQL, defer_centroids=self._stale_centroids,
                                            edited_paths={r['photo_path'] for r in results if r['edited']})
                conn.commit()
                self.carried_over.update(stats)
                return len(results), 0
            for result in results:
                if result['type'] == 'extract':
                    from db.ignored_faces import filter_detected_faces
                    records = filter_detected_faces(
                        conn, result['photo_path'], self._face_records(result, embedding_model))
                    if conn.executemany(FACES_UPSERT_SQL, records).rowcount:
                        processed += 1
                elif result['type'] == 'refill':
                    updated = conn.execute("""
                        UPDATE faces SET face_thumbnail = ? WHERE id = ?
                    """, (result['thumbnail'], result['face_id'])).rowcount
                    if updated:
                        processed += 1
                        thumbnail_bytes += len(result['thumbnail'])
            conn.commit()
        return processed, thumbnail_bytes

    def run(self, items, desc="Processing"):
        """Process input files in parallel and commit their results on the calling thread."""
        total = len(items)
        if total == 0:
            logger.info("No items to process.")
            return

        self.metrics['start_time'] = time.time()
        self.resource_monitor.start()
        try:
            batch = []
            with tqdm(total=total, desc=desc) as progress, closing(self._completed_work(items)) as work:
                for item, future in work:
                    try:
                        result = future.result()
                    except Exception as exc:
                        licensing.reraise_if_refused()
                        self.metrics['errors'] += 1
                        if self.mode == 'extract':
                            # Text only: the traceback of the exception holds the decoded picture.
                            self.failed.append((item, str(exc) or type(exc).__name__))
                        progress.update(1)
                        continue
                    if result is None:
                        self.metrics['skipped'] += 1
                        progress.update(1)
                        continue

                    batch.append(result)
                    with self.config_lock:
                        batch_size = self.batch_size
                    if len(batch) >= batch_size:
                        self._commit_batch(batch, progress)
                if batch:
                    self._commit_batch(batch, progress)

            elapsed = time.time() - self.metrics['start_time']
            processed = self.metrics['processed']
            throughput = processed / elapsed if elapsed > 0 else 0
            logger.info("Completed in %.1fs (%.1f items/s)", elapsed, throughput)
            logger.info("Processed: %d, Skipped: %d, Errors: %d",
                        processed, self.metrics['skipped'], self.metrics['errors'])
            if self.failed:
                logger.warning("%d photo(s) could not be read or analysed; their faces are unchanged:",
                               len(self.failed))
                for path, reason in sorted(self.failed):
                    logger.warning("  %s: %s", path, reason)
        finally:
            self.resource_monitor.stop()
            log_reattached(self.carried_over)  # also for a stopped run: its batches are committed
            flush_centroids_safely(self._rebuild_stale_centroids)
