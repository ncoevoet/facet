"""
Batch processor for Facet GPU inference.

Producer-consumer pattern for continuous GPU batching.
"""

import logging
import os
import threading
import queue
import time
from pathlib import Path

logger = logging.getLogger("facet.batch")

import torch
import imagehash
from tqdm import tqdm

from analyzers import CompositionAnalyzer, ImageCache
from db.scoring_overrides import get_photo_scoring_overrides
import licensing
from db.person_centroids import flush_centroids_safely
from processing.scorer import build_scoring_metrics
from utils import (
    load_image_and_thumbnail, get_tag_params, detect_silhouette,
    tags_to_string
)
from utils.path_cache import cached_resolve
from processing.resource_monitor import ResourceMonitor, HAS_PSUTIL
from processing.metrics_reporter import MetricsReporter

QUEUE_PUT_TIMEOUT_SECONDS = 0.2
# Paths per background exiftool request; the prefetch window is at least this
# large so one deposit always fits inside it.
EXIF_PREFETCH_CHUNK = 500


def _worker_chunks(paths, num_workers):
    """Split the worklist into one contiguous slice per decode worker."""
    chunk_size = (len(paths) + num_workers - 1) // num_workers
    return [paths[i:i + chunk_size] for i in range(0, len(paths), chunk_size)]


def _round_robin(chunks):
    """Interleave the workers' slices in the order the GPU thread consumes them.

    The workers decode their contiguous slices side by side, so a prefetcher
    walking the worklist front to back would only ever serve worker 0 once its
    window is bounded; the others would read every EXIF synchronously.
    """
    longest = max((len(chunk) for chunk in chunks), default=0)
    return [chunk[i] for i in range(longest) for chunk in chunks if i < len(chunk)]

class BatchProcessor:
    """
    Producer-consumer pattern for batched GPU inference.

    - Worker threads load/preprocess images into a queue
    - GPU thread collects batches and runs CLIP inference
    - Results queued for saving
    - Collects metrics for dynamic tuning (load time, bytes, timeouts)
    """

    def __init__(self, scorer, batch_size=16, num_workers=4, batch_save_size=50,
                 prefetch_multiplier=2, config=None, on_error=None, on_progress=None):
        self.scorer = scorer
        self.batch_size = batch_size
        self.num_workers = num_workers
        self.batch_save_size = batch_save_size
        self.prefetch_multiplier = prefetch_multiplier
        self.config = config
        self.on_error = on_error      # callback(path, stage, error)
        self.on_progress = on_progress  # callback(processed, total)

        # Queues for producer-consumer pattern
        self.image_queue = queue.Queue(maxsize=batch_size * prefetch_multiplier)
        # Results retain thumbnails and embeddings. Let scoring run a few
        # saves ahead, then slow the pipeline down if database writes stall.
        self.result_queue = queue.Queue(maxsize=max(1, batch_save_size * 4))
        self.stop_event = threading.Event()

        # EXIF prefetch: a background thread batch-fetches EXIF ahead of the
        # GPU thread so _process_batch never blocks on exiftool subprocesses
        self.exif_prefetch_enabled = (config or {}).get('exif_prefetch', True)
        self._exif_cache = {}
        self._exif_lock = threading.Lock()
        self._exif_prefetch_thread = None
        self._exif_stop = threading.Event()
        # The prefetcher stays a bounded window ahead of the GPU consumer
        # (which pops one batch at a time): past the window it waits instead
        # of pulling the whole worklist's EXIF into memory.
        self._exif_prefetch_cap = max(self.batch_save_size * 4, EXIF_PREFETCH_CHUNK)
        # Paths the GPU thread already read synchronously because the prefetcher
        # had not reached them: their later deposit would never be popped.
        self._exif_fetched_sync = set()

        # Metrics for dynamic tuning (thread-safe with locks)
        self._metrics_lock = threading.Lock()
        self.metrics = {
            'images_processed': 0,
            'total_load_time': 0.0,
            # Thumbnail resize + JPEG encode seconds, made beside the decode. Kept out of
            # total_load_time, which dynamic tuning reads as storage bandwidth.
            'total_thumbnail_time': 0.0,
            'total_bytes_loaded': 0,
            'queue_timeouts': 0,
            'photos_saved': 0,
            'start_time': None,
            'elapsed_time': 0.0,
        }

        # Resource monitor (mandatory auto-tuning)
        batch_config = config if config else {}
        self.resource_monitor = ResourceMonitor(self, batch_config)
        self.metrics_reporter = None  # Initialized when processing starts

    def get_metrics(self):
        """Get current processing metrics (thread-safe)."""
        with self._metrics_lock:
            return self.metrics.copy()

    def _start_exif_prefetch(self, photo_paths):
        """Start the background EXIF prefetch thread for the given worklist.

        Every request gets its own stop event: a thread that outlives its
        join (one exiftool chunk can run longer than the join timeout on a
        NAS) still ends at its next chunk boundary and can never be revived
        by a new run's start clearing a shared event.
        """
        if not self.exif_prefetch_enabled or not photo_paths:
            return
        paths = list(photo_paths)
        stop = threading.Event()
        self._exif_stop = stop

        def _prefetch():
            try:
                from exiftool import get_exif_batch
            except ImportError:
                return
            for i in range(0, len(paths), EXIF_PREFETCH_CHUNK):
                while not stop.is_set() and len(self._exif_cache) >= self._exif_prefetch_cap:
                    if stop.wait(0.25):
                        return
                if stop.is_set():
                    return
                # The stop event rides into the exiftool batch: after a stop,
                # an in-flight chunk aborts within one sub-chunk instead of
                # running its full 500 paths.
                chunk_exif = get_exif_batch(paths[i:i + EXIF_PREFETCH_CHUNK], chunk_size=100, stop_event=stop)
                if stop.is_set():
                    # The join can time out while this chunk is in flight;
                    # depositing it into the cleared cache would count toward
                    # the NEXT request's window and starve its prefetch.
                    return
                with self._exif_lock:
                    for key, value in chunk_exif.items():
                        if key in self._exif_fetched_sync:
                            self._exif_fetched_sync.discard(key)
                        else:
                            self._exif_cache[key] = value

        if self._exif_prefetch_thread is not None and self._exif_prefetch_thread.is_alive():
            logger.warning("The previous EXIF prefetch thread is still running; "
                           "starting a new request over it.")
        self._exif_prefetch_thread = threading.Thread(
            target=_prefetch, name='exif-prefetch', daemon=True
        )
        self._exif_prefetch_thread.start()

    def _stop_exif_prefetch(self):
        """Signal the current prefetch request to stop, join it, drop stale cache.

        The join can time out (one exiftool chunk runs up to 30s, longer on a
        NAS); the per-request event still ends the thread at its next chunk
        boundary, so a timed-out thread is never revived by a later start.
        """
        self._exif_stop.set()
        if self._exif_prefetch_thread is not None:
            self._exif_prefetch_thread.join(timeout=5.0)
            self._exif_prefetch_thread = None
        with self._exif_lock:
            self._exif_cache.clear()
            self._exif_fetched_sync.clear()

    def _get_batch_exif(self, paths):
        """EXIF for a batch: prefetch cache first, synchronous fetch for misses.

        pop() keeps the cache from holding entries past their consumption, and a
        miss read while the prefetcher is still running is remembered so its
        later deposit is skipped rather than parked in the window for good.
        """
        resolved = {p: cached_resolve(p) for p in paths}
        batch_exif = {}
        thread = self._exif_prefetch_thread
        prefetching = thread is not None and thread.is_alive()
        with self._exif_lock:
            for rp in resolved.values():
                if rp in self._exif_cache:
                    batch_exif[rp] = self._exif_cache.pop(rp)
            missing = [p for p, rp in resolved.items() if rp not in batch_exif]
            if prefetching:
                self._exif_fetched_sync.update(resolved[p] for p in missing)
        if missing:
            try:
                from exiftool import get_exif_batch
                batch_exif.update(get_exif_batch(missing))
            except ImportError:
                pass
        return batch_exif

    def _drop_exif_cache(self, raw_paths):
        """Drop prefetched entries for paths that errored before consumption.

        Error items are routed straight to the result queue and never reach
        _get_batch_exif's pop, so their prefetched entries would sit in the
        cache forever; a corrupt-file prefix larger than the window would park
        the prefetcher at the cap and degrade every later batch to
        synchronous fetches.
        """
        with self._exif_lock:
            for raw in raw_paths:
                self._exif_cache.pop(cached_resolve(raw), None)

    def _load_image(self, photo_path):
        """Load and preprocess a single image (runs in worker thread).

        Tracks load time and file size for dynamic tuning metrics.
        Uses shared load_image_and_thumbnail() from image_utils, so the stored
        thumbnail is made here, where the file is decoded.
        """
        start_time = time.time()
        file_size = 0

        try:
            # Get file size for metrics
            try:
                file_size = os.path.getsize(photo_path)
            except OSError:
                pass

            # Use shared image loading function
            pil_img, img_cv, thumbnail, thumbnail_time = load_image_and_thumbnail(photo_path)

            if pil_img is None:
                return {'path': str(photo_path), 'stage': 'load', 'error': 'Failed to load image'}

            # Preprocess for CLIP (open_clip only; transformers uses PIL directly)
            clip_input = None
            if not self.scorer.uses_transformers_backend:
                clip_input = self.scorer.preprocess(pil_img)

            # Track metrics (thread-safe). The thumbnail's encode seconds are taken out
            # of the load window: tuning reads total_load_time as bytes / load seconds.
            load_time = max(0.0, time.time() - start_time - thumbnail_time)
            with self._metrics_lock:
                self.metrics['total_load_time'] += load_time
                self.metrics['total_thumbnail_time'] += thumbnail_time
                self.metrics['total_bytes_loaded'] += file_size

            return {
                'path': str(photo_path),
                'pil_img': pil_img,
                'img_cv': img_cv,
                'thumbnail': thumbnail,
                'clip_input': clip_input
            }
        except Exception as e:
            return {'path': str(photo_path), 'stage': 'load', 'error': str(e)}

    def _put_with_stop(self, target: queue.Queue, item: dict | None) -> bool:
        """Stop waiting for space if the GPU thread or the saver exits."""
        while not self.stop_event.is_set():
            try:
                target.put(item, timeout=QUEUE_PUT_TIMEOUT_SECONDS)
                return True
            except queue.Full:
                continue
        return False

    def _stop_workers(self, gpu_thread: threading.Thread | None, workers: list[threading.Thread]) -> None:
        self.stop_event.set()
        # A failed start must not be masked by joining an unstarted thread.
        if gpu_thread is not None and gpu_thread.ident is not None:
            gpu_thread.join()
        for worker in workers:
            worker.join()
        # Drain only after the last put so an aborted run cannot leak stale
        # images, worker sentinels or results into a later run.
        for pending in (self.image_queue, self.result_queue):
            while True:
                try:
                    pending.get_nowait()
                except queue.Empty:
                    break
        self.resource_monitor.stop()
        self._stop_exif_prefetch()
        flush_centroids_safely(self.scorer)

    def _worker_thread(self, photo_paths):
        """Worker thread that loads images and puts them in the queue."""
        for path in photo_paths:
            if self.stop_event.is_set():
                break
            result = self._load_image(path)
            if not self._put_with_stop(self.image_queue, result):
                return

        # Signal end of this worker's contribution
        self._put_with_stop(self.image_queue, None)

    def _gpu_thread(self, total_images, pbar, num_workers=None):
        """GPU thread that processes batches of images.

        Tracks queue timeouts for dynamic tuning metrics.
        """
        if num_workers is None:
            num_workers = self.num_workers
        batch = []
        workers_done = 0

        while workers_done < num_workers:
            if self.stop_event.is_set():
                break
            try:
                item = self.image_queue.get(timeout=0.2)
            except queue.Empty:
                # Track queue starvation for dynamic tuning
                with self._metrics_lock:
                    self.metrics['queue_timeouts'] += 1
                continue

            if item is None:
                workers_done += 1
                continue

            if 'error' in item:
                self._drop_exif_cache([item['path']])
                if not self._put_with_stop(self.result_queue, item):
                    return
                pbar.update(1)
                continue

            batch.append(item)

            # Process batch when full or at end
            if len(batch) >= self.batch_size:
                if not self._process_batch(batch):
                    return
                pbar.update(len(batch))
                # Track images processed
                with self._metrics_lock:
                    self.metrics['images_processed'] += len(batch)
                batch = []

        # Process remaining images
        if batch and not self.stop_event.is_set() and self._process_batch(batch):
            pbar.update(len(batch))
            with self._metrics_lock:
                self.metrics['images_processed'] += len(batch)

    def _process_batch(self, batch: list[dict]) -> bool:
        """Return false if the saver stopped before all results were delivered."""
        if not batch:
            return True

        # Batch-level setup and GPU inference. A failure here (e.g. CUDA OOM) must
        # fail every item in the batch rather than escape and kill the GPU thread,
        # which would leave the consumer loop waiting on results that never arrive.
        try:
            # Fetch EXIF for this batch (prefetched in background when enabled)
            paths = [item['path'] for item in batch]
            batch_exif = self._get_batch_exif(paths)

            # Sticky per-photo scoring context/override, batched once per
            # batch (not per photo) so a rescan preserves them instead of
            # silently dropping them.
            resolved_paths = [cached_resolve(p) for p in paths]
            batch_overrides = get_photo_scoring_overrides(self.scorer.db_path, paths=resolved_paths)

            # Extract PIL images and pre-processed CLIP inputs
            pil_images = [item['pil_img'] for item in batch]
            clip_inputs = None
            if batch[0].get('clip_input') is not None:
                clip_inputs = torch.stack([item['clip_input'] for item in batch]).to(self.scorer.device)

            # Use shared batch method for aesthetic/quality scoring
            aesthetic_results = self.scorer.get_aesthetic_and_quality_batch(pil_images, clip_inputs)
        except Exception as e:
            licensing.reraise_if_refused()
            logger.exception("Batch inference failed for %d images", len(batch))
            for item in batch:
                self._drop_exif_cache([item['path']])
                failure = {'path': item['path'], 'stage': 'score', 'error': f'batch inference failed: {e}'}
                if not self._put_with_stop(self.result_queue, failure):
                    return False
            return True

        # Process each image with other analyzers
        for i, item in enumerate(batch):
            try:
                pil_img = item['pil_img']
                img_cv = item['img_cv']
                path = item['path']
                img_h, img_w = img_cv.shape[:2]

                # Create ImageCache once per image (avoids redundant conversions)
                cache = ImageCache(img_cv)

                # Get aesthetic/quality results from shared batch method
                aesthetic, clip_embedding, quality_score, scoring_model = aesthetic_results[i]

                # Generate semantic tags from CLIP embedding (same as facet.py)
                tags = None
                if self.scorer.tagger is not None and clip_embedding is not None:
                    threshold, max_tags = get_tag_params(self.scorer.config)
                    tag_list = self.scorer.tagger.get_tags_from_embedding(
                        clip_embedding,
                        threshold=threshold,
                        max_tags=max_tags
                    )
                    if tag_list:
                        tags = tags_to_string(tag_list)

                # Perceptual hash
                phash = str(imagehash.phash(pil_img))

                # Technical analysis (with cache to avoid redundant conversions)
                sharpness_data = self.scorer.tech_analyzer.get_sharpness_data(img_cv, cache=cache)
                color_data = self.scorer.tech_analyzer.get_color_harmony_data(img_cv, cache=cache)
                histogram_data = self.scorer.tech_analyzer.get_histogram_data(img_cv, cache=cache)

                # B&W detection (with cache)
                mono_settings = self.scorer.config.get_monochrome_settings()
                mono_data = self.scorer.tech_analyzer.detect_monochrome(
                    img_cv, threshold=mono_settings.get('saturation_threshold_percent', 10) / 100,
                    cache=cache
                )

                # Additional metrics (with cache)
                dynamic_range_data = self.scorer.tech_analyzer.get_dynamic_range(img_cv, cache=cache)
                noise_data = self.scorer.tech_analyzer.get_noise_estimate(img_cv, cache=cache)
                contrast_data = self.scorer.tech_analyzer.get_contrast_score(img_cv, cache=cache)

                # Face analysis (now handles multiple faces)
                face_res = self.scorer.face_analyzer.analyze_faces(img_cv)

                # Composition with power points and leading lines
                face_ratio = face_res.get('face_area', 0) / (img_h * img_w)
                comp_data = CompositionAnalyzer.get_placement_data(
                    face_res.get('bbox'), img_w, img_h, self.scorer.config, img_cv, cache=cache
                )

                # Leading lines detection (for landscapes) - with cache
                leading_lines_data = CompositionAnalyzer.detect_leading_lines(img_cv, cache=cache)

                # Advanced composition analysis (SAMP-Net and/or VLM via shared method)
                composition_pattern, vlm_comp_explanation = self.scorer.get_composition_scores(
                    pil_img, img_cv, comp_data
                )
                if vlm_comp_explanation:
                    comp_data['vlm_explanation'] = vlm_comp_explanation

                isolation_bonus = 1.0
                is_blink = 0
                if face_res['face_count'] > 0:
                    # Reuse laplacian_variance from cache instead of recalculating
                    full_variance = cache.laplacian_variance
                    isolation_bonus = max(1.0, face_res['face_sharpness'] / (full_variance + 1))
                    is_blink = face_res.get('is_blink', 0)

                # Get EXIF data (from batch fetch, or fallback to per-image)
                # Batch uses resolved paths, so resolve before lookup
                resolved_path = cached_resolve(path)
                exif_data = batch_exif.get(resolved_path) or self.scorer.get_exif_data(path)
                photo_override = batch_overrides.get(resolved_path, {})

                # Determine silhouette using shared function (face-aware, pixel-only)
                is_silhouette = detect_silhouette(cache.gray, face_res.get('face_details'))

                # Calculate aggregate via the shared builder so the single-pass
                # batch path feeds calculate_aggregate_logic the same feature space
                # as the multi-pass path (tags, is_monochrome, mean_luminance,
                # is_group_portrait, face_sharpness, power_point_score,
                # contrast_score, noise_sigma, mean_saturation — all previously
                # dropped here, leaving 25/34 categories unreachable).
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
                    comp_score=comp_data['score'],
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
                    scoring_context=photo_override.get('scoring_context'),
                    category_override=photo_override.get('category_override'),
                )
                aggregate, category = self.scorer.calculate_aggregate_logic(metrics)

                # Build result
                res = {
                    'path': cached_resolve(path),
                    'filename': Path(path).name,
                    'category': category,
                    'image_width': img_w,
                    'image_height': img_h,
                    'aesthetic': round(aesthetic, 2),
                    'face_count': face_res['face_count'],
                    'face_quality': face_res['face_quality'],
                    'eye_sharpness': face_res['eye_sharpness'],
                    'face_sharpness': face_res['face_sharpness'],
                    'face_ratio': face_ratio,
                    'tech_sharpness': round(sharpness_data['normalized'], 2),
                    'color_score': round(color_data['normalized'], 2),
                    'exposure_score': round(histogram_data['exposure_score'], 2),
                    'comp_score': round(comp_data['score'], 2),
                    'isolation_bonus': round(isolation_bonus, 2),
                    'is_blink': is_blink,
                    'phash': phash,
                    'thumbnail': item['thumbnail'],
                    'aggregate': round(aggregate, 2),
                    # Raw data columns
                    'clip_embedding': clip_embedding,
                    'raw_sharpness_variance': float(sharpness_data['raw_variance']),
                    'histogram_data': histogram_data['histogram_bytes'],
                    'histogram_spread': float(histogram_data['spread']),
                    'mean_luminance': float(histogram_data['mean_luminance']),
                    'histogram_bimodality': float(histogram_data['bimodality']),
                    # None (no subject box) is stored as NULL, never as a made-up 5.0
                    'power_point_score': (None if comp_data['power_point_score'] is None
                                          else float(comp_data['power_point_score'])),
                    'raw_color_entropy': float(color_data['raw_entropy']),
                    'raw_eye_sharpness': float(face_res.get('raw_eye_sharpness', 0)),
                    'config_version': self.scorer.config.version_hash,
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
                    # Semantic tags from CLIP embedding
                    'tags': tags,
                    # Advanced model outputs (now from shared batch method)
                    'quality_score': quality_score,
                    'composition_explanation': comp_data.get('vlm_explanation'),
                    'scoring_model': scoring_model,
                    # SAMP-Net composition pattern
                    'composition_pattern': composition_pattern,
                    'topiq_score': None,
                    'aesthetic_iaa': None,
                    'face_quality_iqa': face_res.get('face_quality_iqa'),
                    'liqe_score': None,
                    'subject_sharpness': None,
                    'subject_prominence': None,
                    'subject_placement': None,
                    'bg_separation': None,
                    # Face details for face recognition (stored by save_photo)
                    'face_details': face_res.get('face_details', []),
                }
                res.update(exif_data)

                # The input path, as error items carry it: the collector keys what
                # it handled by it (res['path'] is the resolved form).
                output = {'path': item['path'], 'result': res}

            except Exception as e:
                licensing.reraise_if_refused()
                self._drop_exif_cache([item['path']])
                output = {'path': item['path'], 'stage': 'score', 'error': str(e)}
            if not self._put_with_stop(self.result_queue, output):
                return False
        return True

    def process_files(self, photo_paths, show_metrics=True):
        """Process a list of photo paths using batch GPU inference.

        Populates self.metrics with timing and throughput data for dynamic tuning.

        Args:
            photo_paths: List of paths to process
            show_metrics: If True, print periodic progress and final summary
        """
        total = len(photo_paths)
        if total == 0:
            return
        # Each call starts with a clean death state. The calibration batch that
        # process_stream runs through here is reset before it starts, so its
        # unreached tail still carries into the main phase's verdict.
        self.metrics['gpu_thread_died'] = False
        self.metrics.pop('unprocessed_paths', None)

        # Build every lazily-created model once, before any worker or GPU work, so
        # a startup refusal stops the scan instead of failing every photo.
        self.scorer.preflight_models()

        # Track start time for metrics
        start_time = time.time()
        self.metrics['start_time'] = start_time

        # Initialize metrics reporter (mandatory)
        batch_config = self.config if self.config else {}
        self.metrics_reporter = MetricsReporter(total, batch_config)

        # Start resource monitor (mandatory auto-tuning)
        self.resource_monitor.start()

        self.stop_event.clear()
        # Split work among workers; EXIF is prefetched in their consumption order
        chunks = _worker_chunks(photo_paths, self.num_workers)
        self._start_exif_prefetch(_round_robin(chunks))

        workers = []
        gpu_thread = None
        try:

            # Start worker threads
            for chunk in chunks:
                t = threading.Thread(target=self._worker_thread, args=(chunk,))
                t.start()
                workers.append(t)

            # Start GPU thread with progress bar
            actual_workers = len(chunks)
            with tqdm(total=total, desc="Batch processing") as pbar:
                gpu_thread = threading.Thread(target=self._gpu_thread, args=(total, pbar, actual_workers))
                gpu_thread.start()

                # Collect results and batch save
                processed = 0
                pending_saves = []
                handled_paths = set()
                gpu_dead_seen = False
                while processed < total:
                    try:
                        item = self.result_queue.get(timeout=1.0)
                        handled_paths.add(item.get('path'))
                        if 'error' in item:
                            logger.error("Error on %s: %s", item.get('path', 'unknown'), item['error'])
                            if self.on_error:
                                self.on_error(item.get('path', 'unknown'),
                                              item.get('stage', 'load'), item['error'])
                        else:
                            pending_saves.append(item['result'])

                            # Batch save every batch_save_size items
                            if len(pending_saves) >= self.batch_save_size:
                                self.scorer.save_photos_batch(pending_saves)
                                self.metrics['photos_saved'] += len(pending_saves)
                                pending_saves = []

                                # Update metrics reporter
                                if show_metrics:
                                    self.metrics_reporter.update(
                                        self.get_metrics(),
                                        self.resource_monitor.get_metrics() if HAS_PSUTIL else None,
                                        self.num_workers,
                                        self.batch_size
                                    )

                        processed += 1
                        if self.on_progress:
                            self.on_progress(processed, total)
                    except queue.Empty:
                        # If the GPU thread died, no more results will arrive — abort
                        # the wait instead of spinning forever.
                        if not gpu_thread.is_alive():
                            if not gpu_dead_seen:
                                # The thread may have posted its last results
                                # between the timeout and this check: one more
                                # round drains them (a dead thread adds none),
                                # so a scored photo is not recorded as unreached.
                                gpu_dead_seen = True
                                continue
                            logger.error(
                                "GPU thread exited before all results (%d/%d processed); aborting wait",
                                processed, total,
                            )
                            # The caller must not read this as a completed scan:
                            # everything not handled here was neither scored nor
                            # recorded as a failure.
                            self.metrics['gpu_thread_died'] = True
                            # Extend, never replace: a calibration batch that died
                            # before the main phase keeps its own unreached tail.
                            self.metrics.setdefault('unprocessed_paths', []).extend(
                                str(p) for p in photo_paths
                                if str(p) not in handled_paths
                            )
                            self.stop_event.set()
                            break
                        continue

                # Save any remaining items
                if pending_saves:
                    self.scorer.save_photos_batch(pending_saves)
                    self.metrics['photos_saved'] += len(pending_saves)

            # Finalize metrics
            self.metrics['elapsed_time'] = time.time() - start_time

            # Print final summary
            if show_metrics:
                self.metrics_reporter.print_summary(
                    self.get_metrics(),
                    self.resource_monitor.get_metrics() if HAS_PSUTIL else None
                )

        finally:
            self._stop_workers(gpu_thread, workers)

        self.scorer.commit()

    def process_stream(self, path_iterator, total_count, tuning_callback=None, tuning_interval=50,
                        calibration_callback=None, calibration_size=20, show_metrics=True):
        """Process paths from an iterator with continuous worker threads.

        This eliminates inter-chunk idle time by keeping workers alive throughout
        the entire job. Workers continuously pull paths and load images without
        gaps between processing batches.

        Args:
            path_iterator: Iterator yielding photo paths
            total_count: Total number of paths (for progress bar)
            tuning_callback: Optional callback(metrics) for dynamic tuning
            tuning_interval: How often to call tuning callback (images processed)
            calibration_callback: Optional callback(metrics) called after initial calibration.
                Returns True if workers need to change (caller will recreate processor),
                or False/None to continue with current processor.
            calibration_size: Number of images to process for calibration (default 20)
            show_metrics: If True, print periodic progress and final summary

        Returns:
            List of remaining paths if calibration_callback returns True (workers changed),
            otherwise None (processing completed).
        """
        if total_count == 0:
            return None

        self.metrics['gpu_thread_died'] = False
        self.metrics.pop('unprocessed_paths', None)
        self.scorer.preflight_models()

        # Convert to list for calibration split
        all_paths = list(path_iterator)

        # Calibration phase: process first batch with current workers to measure I/O
        # Use doubled calibration_size for more accurate I/O measurement
        if calibration_callback and len(all_paths) > calibration_size * 2:
            calibration_paths = all_paths[:calibration_size * 2]
            remaining_paths = all_paths[calibration_size * 2:]

            # Process calibration batch
            self._run_calibration(calibration_paths)

            # Call calibration callback to potentially adjust workers
            workers_changed = calibration_callback(self.metrics.copy())

            if workers_changed:
                # Workers changed - return remaining paths for new processor
                return remaining_paths

            # Workers unchanged - continue with this processor
            all_paths = remaining_paths
            total_count = len(remaining_paths)

            if total_count == 0:
                return None

        # Initialize metrics reporter (mandatory)
        batch_config = self.config if self.config else {}
        self.metrics_reporter = MetricsReporter(total_count, batch_config)

        # Start resource monitor (mandatory auto-tuning)
        self.resource_monitor.start()

        self.stop_event.clear()
        # Pre-partition among workers to avoid lock contention; EXIF is
        # prefetched in their consumption order
        worker_chunks = _worker_chunks(all_paths, self.num_workers)
        self._start_exif_prefetch(_round_robin(worker_chunks))

        workers = []
        gpu_thread = None
        try:

            # Track start time
            start_time = time.time()
            self.metrics['start_time'] = start_time

            # Start worker threads, each with its own pre-assigned paths
            for chunk in worker_chunks:
                t = threading.Thread(target=self._worker_thread, args=(chunk,))
                t.start()
                workers.append(t)

            # Start GPU thread with progress bar
            actual_workers = len(worker_chunks)
            with tqdm(total=total_count, desc="Batch processing") as pbar:
                gpu_thread = threading.Thread(
                    target=self._gpu_thread_with_tuning,
                    args=(actual_workers, pbar, tuning_callback, tuning_interval)
                )
                gpu_thread.start()

                # Collect results and batch save
                processed = 0
                pending_saves = []
                handled_paths = set()
                gpu_dead_seen = False
                while processed < total_count:
                    try:
                        item = self.result_queue.get(timeout=1.0)
                        handled_paths.add(item.get('path'))
                        if 'error' in item:
                            logger.error("Error on %s: %s", item.get('path', 'unknown'), item['error'])
                            if self.on_error:
                                self.on_error(item.get('path', 'unknown'),
                                              item.get('stage', 'load'), item['error'])
                        else:
                            pending_saves.append(item['result'])

                            # Batch save every batch_save_size items
                            if len(pending_saves) >= self.batch_save_size:
                                self.scorer.save_photos_batch(pending_saves)
                                self.metrics['photos_saved'] += len(pending_saves)
                                pending_saves = []

                                # Update metrics reporter
                                if show_metrics:
                                    self.metrics_reporter.update(
                                        self.get_metrics(),
                                        self.resource_monitor.get_metrics() if HAS_PSUTIL else None,
                                        self.num_workers,
                                        self.batch_size
                                    )

                        processed += 1
                        if self.on_progress:
                            self.on_progress(processed, total_count)
                    except queue.Empty:
                        # If the GPU thread died, no more results will arrive — abort
                        # the wait instead of spinning forever.
                        if not gpu_thread.is_alive():
                            if not gpu_dead_seen:
                                # The thread may have posted its last results
                                # between the timeout and this check: one more
                                # round drains them (a dead thread adds none),
                                # so a scored photo is not recorded as unreached.
                                gpu_dead_seen = True
                                continue
                            logger.error(
                                "GPU thread exited before all results (%d/%d processed); aborting wait",
                                processed, total_count,
                            )
                            self.metrics['gpu_thread_died'] = True
                            self.metrics.setdefault('unprocessed_paths', []).extend(
                                str(p) for p in all_paths
                                if str(p) not in handled_paths
                            )
                            self.stop_event.set()
                            break
                        continue

                # Save any remaining items
                if pending_saves:
                    self.scorer.save_photos_batch(pending_saves)
                    self.metrics['photos_saved'] += len(pending_saves)

            # Finalize metrics
            self.metrics['elapsed_time'] = time.time() - start_time

            # Print final summary
            if show_metrics:
                self.metrics_reporter.print_summary(
                    self.get_metrics(),
                    self.resource_monitor.get_metrics() if HAS_PSUTIL else None
                )

        finally:
            self._stop_workers(gpu_thread, workers)

        self.scorer.commit()
        return None

    def _run_calibration(self, paths):
        """Run small batch to measure I/O performance for tuning.

        Processes the given paths and populates self.metrics with
        timing and throughput data for calibration.
        """
        # Don't show metrics during calibration
        self.process_files(paths, show_metrics=False)

    def _gpu_thread_with_tuning(self, num_workers, pbar, tuning_callback, tuning_interval):
        """GPU thread with periodic tuning callbacks.

        Processes batches continuously while allowing dynamic batch_size tuning.
        """
        batch = []
        workers_done = 0
        images_since_tuning = 0

        while workers_done < num_workers:
            if self.stop_event.is_set():
                break
            try:
                item = self.image_queue.get(timeout=0.2)
            except queue.Empty:
                # Track queue starvation for dynamic tuning
                with self._metrics_lock:
                    self.metrics['queue_timeouts'] += 1
                continue

            if item is None:
                workers_done += 1
                continue

            if 'error' in item:
                if not self._put_with_stop(self.result_queue, item):
                    return
                pbar.update(1)
                continue

            batch.append(item)

            # Process batch when full
            if len(batch) >= self.batch_size:
                if not self._process_batch(batch):
                    return
                pbar.update(len(batch))

                # Track images processed
                with self._metrics_lock:
                    self.metrics['images_processed'] += len(batch)

                images_since_tuning += len(batch)

                # Periodic tuning callback
                if tuning_callback and images_since_tuning >= tuning_interval:
                    tuning_callback(self.metrics.copy())
                    images_since_tuning = 0

                batch = []

        # Process remaining images
        if batch and not self.stop_event.is_set() and self._process_batch(batch):
            pbar.update(len(batch))
            with self._metrics_lock:
                self.metrics['images_processed'] += len(batch)
