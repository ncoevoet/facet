"""
Face extraction and thumbnail processing for Facet.

Bounded thread pool for parallel face operations; results are committed in
batches on the calling thread.
"""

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
from db.schema import FACES_UPSERT_SQL, face_upsert_row

logger = logging.getLogger("facet.face_processor")

from utils import (
    DEFAULT_FACE_THUMBNAIL_QUALITY, RAW_EXTENSIONS,
    crop_face_with_padding, load_image_for_face_crop, load_image_from_path,
)
from utils.image_transforms import DEGENERATE_THUMBNAIL_PEAK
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
                 thumbnail_quality=DEFAULT_FACE_THUMBNAIL_QUALITY, crop_padding=0.3):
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
        """Raise OSError when the photo cannot be decoded; return None when no face is found."""
        pil_img, img_cv = load_image_from_path(photo_path)
        if pil_img is None or img_cv is None:
            raise OSError(f"Could not decode {photo_path}")

        face_details = self.face_analyzer.analyze_faces(img_cv).get('face_details', [])
        if face_details:
            return {'type': 'extract', 'photo_path': photo_path, 'face_details': face_details}
        return None

    def _refusal(self, photo_path, reason):
        """The error for a photo that decodes to a wrong picture, logged once for all its faces."""
        with self.config_lock:
            first = photo_path not in self._refused
            self._refused.add(photo_path)
        if first:
            logger.error("Face thumbnails not regenerated from %s: %s", photo_path, reason)
        return OSError(f"Could not decode {photo_path}")

    def _refill_one(self, item):
        """Regenerate one face thumbnail with the shared crop_face_with_padding() from
        image_utils, for consistency with FaceAnalyzer._crop_face_thumbnail().
        Raise OSError when the photo cannot be decoded."""
        face_id, photo_path, x1, y1, x2, y2, scanned_size = item
        # A half-copied RAW file can decode to a full frame with garbage in its lower part.
        if (scanned_size is not None and Path(photo_path).suffix.lower() in RAW_EXTENSIONS
                and os.path.exists(photo_path) and os.path.getsize(photo_path) < scanned_size - RAW_SIZE_TOLERANCE):
            raise self._refusal(photo_path, "the file is smaller than when it was scanned")
        img_cv = load_image_for_face_crop(photo_path)
        if img_cv is None:
            raise OSError(f"Could not decode {photo_path}")
        # A cut RW2 can decode to an all-black frame. The frame is tested and not the crop,
        # because a face in a night photo can be that dark.
        if img_cv.max() < DEGENERATE_THUMBNAIL_PEAK:
            raise self._refusal(photo_path, "it decodes to an all-black frame")

        thumbnail = crop_face_with_padding(
            img_cv, [x1, y1, x2, y2], padding=self.crop_padding,
            size=self.thumbnail_size, quality=self.thumbnail_quality, use_cv2=True)
        if thumbnail is not None:
            return {'type': 'refill', 'face_id': face_id, 'thumbnail': thumbnail}
        return None

    def _completed_work(self, items):
        """Keep at most two jobs per worker in flight while the caller writes batches."""
        worker = self._extract_one if self.mode == 'extract' else self._refill_one
        remaining = iter(items)
        pool = ThreadPoolExecutor(max_workers=self.num_workers)
        try:
            pending = {pool.submit(worker, item) for item in islice(remaining, 2 * self.num_workers)}
            while pending:
                ready, pending = wait(pending, return_when=FIRST_COMPLETED)
                slots = len(ready)
                while ready:
                    yield ready.pop()
                pending.update(pool.submit(worker, item) for item in islice(remaining, slots))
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

    def _write_batch(self, results):
        """Return the number of inputs saved and their refill bytes after commit."""
        embedding_model = active_embedding_model()
        processed = 0
        thumbnail_bytes = 0
        with get_connection(self.db_path, row_factory=False) as conn:
            # A correction committed after filtering must not be overwritten by
            # this queued extraction. Serialize the correction read and insert.
            conn.execute('BEGIN IMMEDIATE')
            for result in results:
                if result['type'] == 'extract':
                    from db.ignored_faces import filter_detected_faces
                    records = [face_upsert_row(result['photo_path'], face, embedding_model)
                               for face in result['face_details'] if face.get('embedding')]
                    records = filter_detected_faces(conn, result['photo_path'], records)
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
                for future in work:
                    try:
                        result = future.result()
                    except Exception:
                        licensing.reraise_if_refused()
                        self.metrics['errors'] += 1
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
        finally:
            self.resource_monitor.stop()
