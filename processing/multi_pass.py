"""
Multi-Pass Orchestrator for Facet

Implements sequential model passes during scanning to maximize accuracy
while working within VRAM constraints. Instead of loading all models
simultaneously, models are loaded/unloaded per pass.

Key features:
- Chunked processing: Images are loaded once per chunk, processed through
  all models before moving to next chunk
- Dynamic pass grouping: Models are grouped based on available VRAM
- Automatic model selection: Best models chosen for available hardware
- Fallback handling: Automatic fallback to lighter models on OOM
"""

import functools
import gc
import json
import logging
import threading
import time
from concurrent.futures import TimeoutError as FuturesTimeoutError
from pathlib import Path
from typing import List, Dict, Any, Callable, Set

from tqdm import tqdm

import licensing
from analyzers.main_faces import face_frame_ratio
from db.connection import get_connection
from db.person_centroids import flush_centroids_safely
from db.scoring_overrides import get_photo_scoring_overrides
from db.tags import sort_by_stored_vectors
from exiftool.exiftool_batch import EXIF_META_COLUMNS
from models.model_manager import UNIFIED_MEMORY_ACCELERATOR, ModelManager, card_gb
from models.tagger import VisionTagSorter, build_vision_tag_sorter
from processing import stage_timing
from processing.routing import (
    TAGGING_MODELS, face_pass_name, resolve_selected_quality, route_models,
)
from processing.scorer import build_scoring_metrics
from utils.device import clear_device_cache, free_card_bytes
from utils.composition_input import composition_input
from utils.image_bounds import bound_to_inference_size
from utils.network_files import NetworkReadAhead
from utils.path_cache import cached_resolve
from utils.photo_pixels import PhotoPixels, as_pil, as_processor_image
from utils.prepare_ahead import (
    AheadGate, StoppedForRoom, note_error, out_of_memory_errors, stop_at_out_of_memory, wait_in_slices)
from utils.detection import detect_silhouette
from utils.image_loading import bgr_to_gray, clear_decode_timeouts, consume_decode_timeout
from utils.system_memory import BYTES_PER_GB, commit_headroom_bytes, effective_memory

logger = logging.getLogger("facet.multi_pass")



def _is_timeout(error) -> bool:
    """A timeout: the builtin, or (before Python 3.11) the class ``Future.result(timeout=)`` raises."""
    return isinstance(error, (TimeoutError, FuturesTimeoutError))


# Pillow's in-memory pixel size by mode: single 8-bit band 1, I;16 2, the rest (RGB is
# padded to four bytes) 4.
_PIL_BYTES_PER_PX = {'1': 1, 'L': 1, 'P': 1, 'I;16': 2}

# Marks a chunk photo whose required model pass failed, so it is recorded in
# scan_failures and excluded from the save rather than stamped scanned-complete
# with neutral default scores.
SCAN_FAILED_KEY = '_scan_failed'
# Set by a face pass that raised for a photo. The per-photo face columns it would have
# written are unknown, so a restricted (partial) save leaves them out and keeps the stored
# values instead of overwriting them with NULL.
FACE_FAILED_KEY = '_face_failed'
# Set by the saliency pass for a photo whose BiRefNet run failed (e.g. out of memory). The five
# saliency columns are left unset for it, so a restricted save keeps any stored values and a
# photo that never had saliency stays NULL instead of carrying a neutral number.
SALIENCY_FAILED_KEY = '_saliency_failed'
SALIENCY_PASS_COLUMNS = frozenset({
    'subject_sharpness', 'subject_prominence', 'subject_placement', 'bg_separation',
    'subject_bbox',
})
# Every column the face pass produces for the photo row (not the ``faces`` table).
FACE_PASS_COLUMNS = frozenset({
    'face_count', 'face_quality', 'eye_sharpness', 'face_sharpness', 'face_ratio', 'is_blink', 'eyes_open_score',
    'is_group_portrait', 'face_confidence', 'raw_eye_sharpness', 'isolation_bonus',
    'face_quality_iqa', 'is_silhouette',
})

# Lazy imports
torch: Any = None
np: Any = None
cv2: Any = None
PIL_Image: Any = None


def _ensure_imports():
    """Lazy load heavy dependencies."""
    global torch, np, cv2, PIL_Image
    if torch is None:
        import torch as _torch
        import numpy as _np
        import cv2 as _cv2
        from PIL import Image as _Image
        torch = _torch
        np = _np
        cv2 = _cv2
        PIL_Image = _Image


# Tagger keys dispatched to _pass_vlm_tagger (the values of TAGGING_MODELS).
VLM_TAGGER_KEYS = tuple(key for key, _ in TAGGING_MODELS.values())

# Passes that may prepare their next batch while the GPU works (utils.prepare_ahead): not
# ``vlm_tagger``, which is Qwen2.5-VL.
PREPARE_AHEAD_KEYS = tuple(key for key in VLM_TAGGER_KEYS if key != 'vlm_tagger') + ('saliency',)


class _CompositionError(Exception):
    """A load worker's composition analysis raised; carries the original exception.

    A distinct type so the collecting loop can record the failure under stage
    ``composition`` (not ``load``) and, unlike the decoder's ``RuntimeError``
    abandonment signal, treat it as a failure of one photo rather than of the scan.
    """

    def __init__(self, original: Exception):
        super().__init__(str(original))
        self.original = original


class _DecodeCancelled(Exception):
    """The scan's decode stop flag was set: abandon the chunk's decode, record nothing."""


_EXIF_METRICS_LOCK = threading.Lock()

EXIF_CHUNK_SIZE = 100
EXIF_CLOSE_JOIN_SECONDS = 2.0


def _resolved(paths) -> List[str]:
    return [cached_resolve(p) for p in paths]


class ExifPrefetcher:
    """Runs the next chunk's batched exiftool call on a background thread.

    One daemon thread per request (not a pool: pool workers are joined at interpreter
    exit, so Ctrl-C would hang until a running sub-batch returned). ``fetch(paths,
    stop_event)`` returns ``{resolved_path: exif}``; ``on_exec(seconds)`` books the
    time it ran, wherever it ran, and is never called once ``close()`` has run.

    The scan loop ``plan``s the next chunk's paths; the request starts when ``take`` has
    collected the current chunk, so two exiftool processes never run at once.
    Overlap is matched on the raw path strings (resolving costs a filesystem call per
    path on a network share); paths are resolved on the worker thread, and in ``take``
    only to filter the result. Results are keyed by path, never by chunk index:
    auto-tuning may change the chunk size between ``plan`` and ``take``. ``take``
    keeps the entries that fall in the real chunk, fetches the missing ones
    synchronously in one batch and drops the rest. A failed or stopped request
    degrades to that same synchronous call. Every request has its own stop event,
    set when it is dropped or the prefetcher is closed.
    """

    WAIT_SLICE_SECONDS = 0.25

    def __init__(self, fetch, on_exec=None):
        self._fetch = fetch
        self._on_exec = on_exec
        self.stop_event = threading.Event()
        self._lock = threading.Lock()
        self._closed = False
        self._planned: list = []
        self._requests: list = []  # submission order

    def _book(self, seconds: float) -> None:
        with self._lock:
            if self._closed or self._on_exec is None:
                return
            self._on_exec(seconds)

    def _run(self, request):
        start = time.perf_counter()
        try:
            request['result'] = self._fetch(request['paths'], request['stop'])
        except Exception as ex:  # never raised on this thread; take() falls back
            request['error'] = ex
            note_error(ex)
            logger.warning("EXIF prefetch failed, the chunk will read EXIF synchronously: %s", ex)
        finally:
            self._book(time.perf_counter() - start)
            request['done'].set()

    def plan(self, paths) -> None:
        """Remember the next chunk's paths; they start fetching at the next ``take``."""
        with self._lock:
            self._planned = list(paths)

    def _start_planned(self) -> None:
        with self._lock:
            paths, self._planned = self._planned, []
            if not paths or self._closed:
                return
            request: Dict[str, Any] = {'paths': paths, 'keys': set(paths), 'result': None, 'error': None,
                       'done': threading.Event(), 'stop': threading.Event()}
            request['thread'] = threading.Thread(
                target=self._run, args=(request,), name='facet-exif-prefetch', daemon=True)
            self._requests.append(request)
        request['thread'].start()

    def take(self, paths):
        """``(exif by resolved path for exactly these paths, seconds spent blocked)``.

        Blocks only on the request that overlaps ``paths`` most, then stops and drops
        it and every older request. Missing entries come from one synchronous batch,
        counted as blocked time. A ``KeyboardInterrupt`` while waiting stops the request.
        """
        wanted_raw = set(paths)
        with self._lock:
            best, best_overlap = None, 0
            for request in self._requests:
                overlap = len(request['keys'] & wanted_raw)
                if overlap > 0 and overlap >= best_overlap:
                    best, best_overlap = request, overlap
            dropped = []
            if best is not None:
                cut = self._requests.index(best)
                dropped = self._requests[:cut]
                self._requests = self._requests[cut + 1:]
        for request in dropped:
            request['stop'].set()
        found: Dict[str, Any] = {}
        blocked = 0.0
        wanted = _resolved(paths)
        wanted_set = set(wanted)
        if best is not None:
            wait_start = time.perf_counter()
            try:
                # Sliced: an untimed Event.wait cannot be interrupted on Windows
                while not best['done'].wait(self.WAIT_SLICE_SECONDS):
                    pass
            except BaseException:
                best['stop'].set()
                raise
            blocked += time.perf_counter() - wait_start
            if best['result']:
                found = {k: v for k, v in best['result'].items() if k in wanted_set}
        missing = [p for p, key in zip(paths, wanted) if key not in found]
        if missing:
            sync_start = time.perf_counter()
            try:
                found.update(self._fetch(missing, self.stop_event) or {})
            finally:
                spent = time.perf_counter() - sync_start
                blocked += spent
                self._book(spent)
        # Chunk collected: only now may the next one start (one exiftool at a time)
        self._start_planned()
        return found, blocked

    def close(self) -> None:
        """Stop the background work: no new exiftool process starts after this.

        Nothing is booked afterwards. Joins for at most ``EXIF_CLOSE_JOIN_SECONDS`` in
        total; a sub-batch already running finishes alone on its daemon thread.
        """
        with self._lock:
            self._closed = True
            requests, self._requests = self._requests, []
            self._planned = []
        self.stop_event.set()
        for request in requests:
            request['stop'].set()
        deadline = time.perf_counter() + EXIF_CLOSE_JOIN_SECONDS
        for request in requests:
            request['thread'].join(max(0.0, deadline - time.perf_counter()))


def tagging_model_to_key(tagging_model, default=None):
    """Map a profile ``tagging_model`` string to its tagger key, or ``default``."""
    entry = TAGGING_MODELS.get(tagging_model)
    return entry[0] if entry else default


class ChunkedMultiPassProcessor:
    """
    Orchestrates sequential model passes with image caching.

    Processes images in chunks, loading images once per chunk and running
    all model passes on the cached images before moving to the next chunk.
    This minimizes I/O overhead when using network storage.
    """

    # Process working-set bytes per source pixel a decoded chunk holds while its passes run.
    # The objects are the RGB array (3 B/px) plus the shared bounded image (~0.15 B/px of a
    # 20 MP photo), SAMP-Net's inputs and small metric dicts, about 3.15 B/px; the BGR
    # array, the gray plane and a Pillow image are NOT retained, the passes that need them
    # build them from the RGB array (``PhotoPixels``). The constant is the MEASURED
    # ``bytes_per_px_retained_wset`` of ``scripts/perf/retained_bytes.py`` (3.30-3.35 on
    # ``first:32``, 3.49-3.54 on ``mp:20-21:4``) rounded up to the next 0.25, so it includes
    # the allocator slack of the decode workers. A memory budget multiplies it by the chunk's
    # pixel count.
    RETAINED_BYTES_PER_PX = 3.75

    # Mean source pixels per photo assumed before any chunk has been decoded. It is a
    # mid-range guess, not a ceiling: it covers the 12-40 MP parity set on average, but is
    # too low for a 45-61 MP body's first chunk. From the second chunk on the estimate is the
    # previous chunk's measured MEAN, for the decoded set and for the in-flight buffers alike:
    # a chunk that mixes sizes can exceed it (any worker may hold the largest frame), and so
    # can chunk 0 on a high-resolution body. Only ``ram_cache_reserve_gb`` absorbs that gap;
    # sizing the in-flight term from the largest photo instead was measured to refuse chunks
    # the mean admitted (2.1 vs 1.2 GB for 4 workers), without a measured peak to justify it.
    # Too high only costs a missed overlap or an early RAM-cache trim.
    DEFAULT_DECODE_MEAN_PX = 20e6

    # Bytes per source pixel ONE photo holds while it is being decoded, above what the chunk
    # keeps of it afterwards: the full-size decode buffers a decode worker allocates and frees.
    # This, times the photos in flight at once, is the only memory an overlapped decode adds to
    # the synchronous path, which already holds the decoded chunk while group 0 loads.
    # Measured on JPEGs: 0.40-0.62 GiB above the retained set for 4 workers on ~20 MP photos,
    # i.e. 5-8 B/px per photo in flight; 16 covers a LibRaw demosaic (16-bit 4-channel working
    # image plus the Bayer plane and the 8-bit output). That 16 B/px RAW figure is NOT
    # measured (the JPEG set cannot measure a demosaic): it is derived from the LibRaw buffer
    # layout and has not been checked against a RAW scan's peak.
    # The stored thumbnail adds nothing here: the embedded preview is encoded and freed inside
    # the decode slot BEFORE the demosaic (utils.image_loading._decode_raw), so the preview is
    # never resident beside the demosaic's peak; only the ~46 KB JPEG rides with the photo.
    # Peak RSS with the preview read in the slot is UNMEASURED (benchmark protocol).
    DECODE_INFLIGHT_BYTES_PER_PX = 16.0

    # Decode-ahead master switch (a seam for tests; there is no config key, ``keep_in_ram:
    # "never"`` is the operator's opt-out). Only the next chunk's first photos that fit the
    # budget of ``_decode_ahead_photo_count`` are decoded during the current chunk's passes.
    DECODE_AHEAD = True
    # The pending ahead decode; a class default so a processor built without __init__
    # (direct _process_chunk callers) has none.
    _ahead = None
    # Bytes of the photos the pending ahead decode has finished (``_count_ahead_bytes``), and
    # the timeouts it hit for photos past a shrunk boundary, kept for the chunk that holds
    # them (``_report_pending_timeouts``); class defaults for the same reason.
    _ahead_held_bytes = 0
    _pending_timeouts: Dict[str, Any] = {}
    _ahead_failed: frozenset = frozenset()
    _AHEAD_HELD_LOCK = threading.Lock()
    # Whether a pass may prepare a batch ahead (see ``_make_ahead_gate``); None outside a scan.
    _ahead_gate: AheadGate | None = None
    # Reads the next chunk's files from a network drive; None outside a scan and off CUDA.
    _network_reader: NetworkReadAhead | None = None
    # Sorts the tags of a vision model pass; None without such a pass or when they cannot be sorted.
    _vision_tag_sorter: VisionTagSorter | None = None

    # Models of the last pass that may stay on the card between chunks (``keep_loaded`` of the
    # profile, or every model of a one-pass plan), empty once that is off for the scan, and whether
    # they stay by now: the first chunk only measures. A card under KEEP_MIN_CARD_GB (6 GB cards) keeps nothing. Every pass
    # must leave a tenth of the card and at least KEEP_MIN_FREE_BYTES free.
    KEEP_MIN_CARD_GB = 7.0
    KEEP_MIN_FREE_BYTES = 1.5 * BYTES_PER_GB
    _keep_loaded: frozenset = frozenset()
    _keeping = False
    # The passes from the next chunk on, once all models in one pass proved too much for the card.
    _smaller_plan: List[List[str]] | None = None
    # Optional models of a one-pass plan that did not load alone on the card either.
    _never_load: frozenset = frozenset()

    # Default pass configuration
    DEFAULT_PASSES = [
        ('clip', 'extract_embeddings'),
        ('samp_net', 'score_composition'),
        ('insightface', 'analyze_faces'),
        (None, 'compute_aggregate'),  # CPU-only pass
    ]

    def __init__(self, scorer, model_manager, config=None, on_error=None, on_progress=None):
        """
        Initialize the multi-pass processor.

        Args:
            scorer: Facet instance for database access
            model_manager: ModelManager instance for model loading
            config: Optional dict with processing settings
            on_error: Optional callback(path, stage, error) for per-file failures
            on_progress: Optional callback(processed, total) called per chunk
        """
        self.scorer = scorer
        self.model_manager = model_manager
        # Models the caller will load again right after the scan (see
        # ModelManager.unload_all). Empty: release everything, as a standalone run must.
        self.keep_cached_after_scan = ()
        # Optional callback(step, detail, fraction): what the chunk in flight is doing
        # ('decode' | 'models' | 'analyze' | 'save'; detail names the model being run)
        # and the whole scan's completed fraction. ``on_progress`` only fires once a
        # chunk is saved, which leaves a small scan silent at 0% until it is over.
        self.on_step = None
        self._step_base = (0, 0, 0)
        self._step_units = (0, 1)
        self.config = config or {}
        self.on_error = on_error
        self.on_progress = on_progress

        # Get settings from unified 'processing' config
        proc_config = self.config.get('processing', {})
        self.chunk_size = proc_config.get('ram_chunk_size', 100)
        self.load_workers = max(1, min(
            int(proc_config.get('load_workers', proc_config.get('num_workers', 4))), 8
        ))

        # Processing mode: 'auto', 'multi-pass', 'single-pass'. Effective single-
        # pass routing is decided in facet._run_scan (which builds a BatchProcessor
        # instead of this processor), so no derived flag is kept here.
        self.mode = proc_config.get('mode', 'auto')

        # Auto-tuning settings for RAM chunk size
        auto_tuning = proc_config.get('auto_tuning', {})
        self.auto_tuning_enabled = auto_tuning.get('enabled', True)
        self.min_chunk_size = auto_tuning.get('min_ram_chunk_size', 10)
        self.max_chunk_size = auto_tuning.get('max_ram_chunk_size', 500)
        self.memory_limit_percent = auto_tuning.get('memory_limit_percent', 85)

        # VRAM detection and pass grouping
        _ensure_imports()
        self.available_vram = card_gb(model_manager, getattr(model_manager, 'device', None))
        self.accelerator = ModelManager.detect_accelerator()
        self.pass_groups = None

        # Restricted single-pass mode (run_single_pass): only one model runs, so
        # the chunk save must update only that pass's columns instead of the full
        # aggregate + save, which would reset every uncomputed column to a default.
        self.restricted = False

        # Metrics
        self.metrics = {
            'images_processed': 0,
            'chunks_processed': 0,
            'passes_executed': 0,
            'total_time': 0,
            'model_load_time': 0,
            'model_unload_time': 0,
            'inference_time': 0,
            # Scan-thread time spent waiting for a chunk's decode (the part a decode
            # overlapped with the first group's model load did not hide)
            'io_time': 0,
            # Wall time of the decodes themselves, wherever they ran
            'io_decode_time': 0.0,
            # Chunks whose decode ran beside the first pass group's model load
            'decode_overlapped_chunks': 0,
            # Decode-ahead: photos of a chunk decoded during the previous chunk's passes,
            # the chunks that had any, and the ahead photos that failed and were decoded
            # again in the normal path
            'decode_ahead_submitted': 0,
            'decode_ahead_photos': 0,
            'decode_ahead_chunks': 0,
            'decode_ahead_redecoded': 0,
            # BGR / gray planes the face and saliency passes build from the kept RGB array
            'rebuild_time': 0.0,
            'exif_batch_time': 0.0,
            'exif_wait_time': 0.0,
            'exif_fallback_time': 0.0,
            'aggregate_time': 0.0,
            # worker-seconds on the decode pool: image load, the thumbnail made beside it
            # (resize + JPEG encode only), and the rest of a photo's body
            'decode_worker_time': 0.0,
            'thumbnail_worker_time': 0.0,
            'analyze_worker_time': 0.0,
            'inference_by_model': {},
            'model_load_by_model': {},
            'model_load_overlapped_by_model': {},
            'save_time': 0.0,
            # Photos the chunk saves wrote (a scan that saves 0 of N > 0 is a failure).
            'photos_saved': 0,
            # Chunks that began with models kept on the card, and the least card memory measured
            # free during a pass beside them (None: not measured, or they had to go)
            'kept_loaded_chunks': 0,
            'least_free_card_bytes': None,
        }

        # Decode overlap (see _overlap_allowed) and RAM-cache trim state, per scan.
        self._last_chunk_mean_px = None
        self._next_group_pos = 0
        self._decode_executor = None
        self._decode_stop = None
        self._decode_future = None
        self._exif_prefetcher = None
        self._overlap_refusal_logged = False
        # Decode-ahead (see _submit_decode_ahead): the loop-owned ranges of the chunks
        # after the current one, the pending ahead decode, and the injectable readers of
        # total RAM and Windows commit headroom (tests replace them).
        self._next_paths: List[str] = []
        self._ahead = None
        self._pending_timeouts = {}
        self._ahead_failed = frozenset()
        self._total_ram_provider = lambda: effective_memory().total
        self._commit_provider = commit_headroom_bytes

    def reduce_chunk_size(self):
        """Reduce RAM chunk size when memory usage is high.

        Called by ResourceMonitor when system RAM exceeds the configured
        memory_limit_percent. Reduces chunk size by 25%, respecting the
        configured minimum.

        Returns:
            bool: True if chunk size was reduced, False if already at minimum
        """
        if not self.auto_tuning_enabled:
            return False

        new_size = max(self.min_chunk_size, int(self.chunk_size * 0.75))
        if new_size != self.chunk_size:
            self.chunk_size = new_size
            return True
        return False

    def increase_chunk_size(self):
        """Increase RAM chunk size when memory headroom is available.

        Called when memory usage is consistently below target. Increases
        chunk size by 25%, respecting the configured maximum.

        Returns:
            bool: True if chunk size was increased, False if already at maximum
        """
        if not self.auto_tuning_enabled:
            return False

        new_size = min(self.max_chunk_size, int(self.chunk_size * 1.25))
        if new_size != self.chunk_size:
            self.chunk_size = new_size
            return True
        return False

    @property
    def uses_unified_memory(self) -> bool:
        """True when the accelerator shares system RAM instead of dedicated VRAM."""
        return self.accelerator == UNIFIED_MEMORY_ACCELERATOR

    def _memory_budget_label(self) -> str:
        """Human label for what bounds model memory when there is no VRAM budget."""
        if self.accelerator is None:
            return "CPU-only"
        return f"{self.accelerator} accelerator, unified memory"

    def _apply_ram_safe_chunk_start(self):
        """Start with a small chunk when model memory comes out of system RAM.

        Avoids an OOM on the very first chunk; ResourceMonitor grows it back
        after any chunk whose peak usage left room to spare -- which, under a
        container limit tight enough for the models to fill it, may be no chunk
        at all. A unified-memory accelerator is budgeted the same way, since
        its memory *is* system RAM.
        """
        if not self.auto_tuning_enabled or self.chunk_size <= self.min_chunk_size:
            return
        logger.info("  Chunk size: %d -> %d (%s safe start, auto-tuning may increase it)",
                    self.chunk_size, self.min_chunk_size, self._memory_budget_label())
        self.chunk_size = self.min_chunk_size

    def detect_and_configure(self):
        """
        Auto-detect VRAM and configure optimal pass grouping.

        This determines which models to use and how to group them into passes
        based on available VRAM.
        """
        logger.info("Detecting hardware...")
        ram_budgeted = self.available_vram == 0.0
        if ram_budgeted:
            ram_gb = self.model_manager.detect_system_ram_gb()
            logger.info("Mode: %s (%.0fGB RAM)", self._memory_budget_label(), ram_gb)
        else:
            logger.info("GPU VRAM: %.1fGB", self.available_vram)

        # Determine which models to use
        models_to_run = self._select_models()
        logger.info("Selected models: %s", ", ".join(models_to_run))

        # Group models into passes based on VRAM or RAM
        self.pass_groups = self.model_manager.group_passes_by_vram(
            models_to_run, self.available_vram
        )

        if ram_budgeted:
            logger.info("Pass grouping (%s):", self._memory_budget_label())
            for i, group in enumerate(self.pass_groups, 1):
                total_ram = sum(self.model_manager.get_model_ram(m) for m in group)
                logger.info("  Pass %d: %s [~%.1fGB RAM]", i, " + ".join(group), total_ram)
        else:
            logger.info("Pass grouping (optimized for %.0fGB VRAM):", self.available_vram)
            for i, group in enumerate(self.pass_groups, 1):
                logger.info("  Pass %d: %s [%.1fGB VRAM]", i, " + ".join(group),
                            self.model_manager.get_pass_vram(group))

        if len(self.pass_groups) == 1:
            logger.info("  -> Single pass (all models loaded together)")
        else:
            logger.info("  -> %d passes (images are decoded once per chunk and shared by all passes)",
                        len(self.pass_groups))

        if ram_budgeted:
            self._apply_ram_safe_chunk_start()

        return self.pass_groups

    def _profile_tagger_fits(self, required_vram_gb) -> bool:
        """Whether the profile's VLM tagger may be loaded on this machine.

        Only a CUDA card has a dedicated VRAM budget to compare against. On a
        unified-memory accelerator there is no such number, so the explicitly
        configured profile is authoritative: an MPS Mac asking for the 16gb
        profile keeps its VLM tagger instead of silently degrading to CLIP
        similarity. With no accelerator at all the requirement still applies.
        """
        return self.uses_unified_memory or self.available_vram >= required_vram_gb

    def _select_models(self) -> List[str]:
        """Select which models to use based on config and VRAM.

        Thin wrapper over :func:`processing.routing.route_models`, which
        ``--doctor`` calls too so the two can never disagree.

        Returns:
            List of model names to use
        """
        try:
            ext = self.scorer.config.get_extended_iqa_settings()
        except Exception:
            ext = {}
        return route_models(self.config, self.model_manager.get_active_profile(), ext,
                            self._profile_tagger_fits)

    def _selected_quality(self) -> str:
        """The primary aesthetic/quality model this run uses, licensing applied.

        The single decision the model queue, ``_pass_qrealign`` and (in
        commercial mode) :func:`run_single_pass` all read, so "which model owns
        ``aesthetic``" can never be answered two ways.
        """
        return self._resolve_selected_quality(self.config, self.model_manager)

    @staticmethod
    def _resolve_selected_quality(config: dict, model_manager) -> str:
        """:meth:`_selected_quality` without a processor instance."""
        # The profile is only consulted for ``quality.model: auto``.
        auto = config.get('quality', {}).get('model', 'auto') == 'auto'
        return resolve_selected_quality(config, model_manager.get_active_profile() if auto else {})

    def _qrealign_is_primary(self) -> bool:
        """Whether Q-ReAlign (not CLIP-MLP or a pyiqa model) owns aesthetic/quality."""
        return self._selected_quality() == 'qrealign'

    @staticmethod
    def _face_pass_name() -> str:
        """Name of the face pass the active licensing policy schedules."""
        return face_pass_name()

    def process_directory(self, photo_paths: List[str], show_progress: bool = True) -> Dict[str, Any]:
        """
        Process photos using chunked multi-pass approach.

        Args:
            photo_paths: List of photo paths to process
            show_progress: Show progress bar

        Returns:
            Dict with processing metrics
        """
        if not self.pass_groups:
            self.detect_and_configure()

        _ensure_imports()
        clear_decode_timeouts()    # timeouts recorded by an earlier scan must not leak into this one

        total = len(photo_paths)
        if total == 0:
            return self.metrics

        start_time = time.perf_counter()
        initial_chunk = self.chunk_size
        tuning_label = "on" if self.auto_tuning_enabled else "off"
        logger.info("Processing %d photos (initial chunk size: %d, auto-tuning: %s)...",
                    total, initial_chunk, tuning_label)

        # Force KMeans' native thread-pool init (issue #55) here, on the main thread,
        # before the decode executor exists and before any pass group's model load
        # starts torch/transformers pools: an overlapped chunk-0 decode would otherwise
        # run the one real warm-up on the decode thread, concurrently with that init.
        # The call inside _load_images stays and is a no-op from here on.
        from analyzers.form_facet import warmup
        warmup()

        # Before any pass loads a model, so that the text half of the embedding model is
        # never in memory beside one.
        if self._vision_model_tags():
            load_start = time.perf_counter()
            self._vision_tag_sorter = build_vision_tag_sorter(self.scorer.config, self.model_manager)
            self._reclaim_freed_memory()
            self.metrics['model_load_time'] += time.perf_counter() - load_start

        # Start resource monitor for dynamic chunk tuning
        from processing.resource_monitor import MultiPassResourceMonitor
        self._ram_monitor = MultiPassResourceMonitor(self, self.config)
        self._ram_monitor.start()

        # One decode worker per scan (the pool inside _load_images is the parallelism);
        # used for chunks _overlap_allowed admits and for the decode-ahead, shut down in
        # the finally below.
        self._decode_stop = threading.Event()
        self._ahead = None
        self._decode_future = None
        self._decode_executor = self._make_decode_executor()

        self._exif_prefetcher = ExifPrefetcher(self._fetch_exif, self._book_exif_batch)

        self._ahead_gate = self._make_ahead_gate()

        if self._may_hold_extra_ram():
            self._network_reader = NetworkReadAhead(self.model_manager._available_bytes)

        if getattr(self.model_manager, 'device', None) == 'cuda':
            self._memory_errors_before = out_of_memory_errors()
        self._check_room_for_one_pass()
        self._start_plan(total > self.chunk_size)

        pbar = tqdm(total=total, desc="Multi-pass processing") if show_progress else None

        try:
            offset = 0
            chunk_idx = 0
            while offset < total:
                # Read chunk_size fresh each iteration (may have been tuned)
                chunk_end = min(offset + self.chunk_size, total)
                chunk_paths = photo_paths[offset:chunk_end]
                num_chunks_est = max(1, (total + self.chunk_size - 1) // self.chunk_size)

                # Chunk 0 has no previous chunk to size from; the decode-overlap budget
                # gate covers it instead.
                if chunk_idx >= 1:
                    self._trim_before_chunk(chunk_paths)

                # The next chunk's range as chunk_size reads now: the decode-ahead
                # (_submit_decode_ahead) decodes its first photos. Set on every iteration.
                self._next_paths = photo_paths[chunk_end:chunk_end + self.chunk_size]

                # Chunk N+1's EXIF starts once chunk N's is collected; chunk_size is re-read at the
                # next iteration, so take() reconciles a boundary that moved. A decode-ahead
                # collects no EXIF: this chunk's is taken over its real membership in _process_chunk.
                self._exif_prefetcher.plan(self._next_paths)

                self._step_base = (offset, len(chunk_paths), total)
                self._process_chunk(chunk_paths, chunk_idx, num_chunks_est)

                if pbar:
                    pbar.update(len(chunk_paths))

                self.metrics['chunks_processed'] += 1
                self.metrics['images_processed'] += len(chunk_paths)
                self._ram_monitor.note_chunk_complete()

                offset = chunk_end
                chunk_idx += 1

                if self.on_progress:
                    self.on_progress(offset, total)

        finally:
            self._ram_monitor.stop()
            # The decoded-ahead images are dropped with the scan; the future is released
            # before the executor shuts down (which cancels it if still pending).
            self._ahead = None
            self._ahead_gate = None
            self._keep_loaded = frozenset()
            self._keeping = False
            self._smaller_plan = None
            self._never_load = frozenset()
            self._pending_timeouts = {}
            self._ahead_failed = frozenset()
            self._next_paths = []
            # Before the decode executor: a decode still running on the worker must not
            # find a prefetcher that can start another exiftool process.
            prefetcher, self._exif_prefetcher = self._exif_prefetcher, None
            prefetcher.close()
            reader, self._network_reader = self._network_reader, None
            if reader is not None:
                reader.close()
            self._shutdown_decode_executor()
            if pbar:
                pbar.close()

            # Ensure all models are unloaded. The centroid flush (persons re-attached
            # during the scan, rebuilt once) runs even if this raises.
            try:
                self.model_manager.unload_all(keep_cached=self.keep_cached_after_scan)
            finally:
                flush_centroids_safely(self.scorer.flush_person_centroids)

        self.metrics['total_time'] = time.perf_counter() - start_time
        self.metrics['stages'] = stage_timing.build_stages(self.metrics, self.load_workers)
        self._print_summary()

        return self.metrics

    def _process_chunk(self, paths: List[str], chunk_idx: int, total_chunks: int):
        """
        Process a single chunk through all passes.

        The pass loop hands each model straight from ``loaded_models`` to the
        inference call and drops its entry before the unload, so nothing here
        still refers to a model when ``ModelManager.unload_model`` collects and
        trims the heap. A model bound to a leftover loop variable, or left in
        ``loaded_models``, keeps its refcount above zero: the unload then frees
        nothing and ``release_freed_heap`` walks arenas the weights still hold.
        Under a container limit the RAM cache retains nothing, so every model
        takes that full-unload path.

        Args:
            paths: Photo paths in this chunk
            chunk_idx: Index of current chunk
            total_chunks: Total number of chunks
        """
        _ensure_imports()

        failed_stages: List[str] = []
        supplementary = self._supplementary_models()
        if self._smaller_plan:
            self._start_plan(bool(self._next_paths))
        self.metrics['kept_loaded_chunks'] += self._keeping

        # Load images into memory once. The first photos may already be decoded (the
        # previous chunk's _submit_decode_ahead); the others are decoded here. When
        # _overlap_allowed admits it, that decode runs on the scan's decode worker while
        # this thread loads the first pass group's models, which the group's inference then
        # receives already loaded.
        first_group = self.pass_groups[0] if self.pass_groups else []
        preloaded = None
        self._begin_steps()
        self._step('decode')
        ahead, self._ahead = self._ahead, None
        decoded_ahead: Dict[str, Dict] = {}
        reported: Set[str] = set()
        if ahead is not None:
            decoded_ahead, reported = self._take_decode_ahead(ahead, paths)
        del ahead
        reported |= self._report_pending_timeouts(paths)
        # With photos decoded ahead the chunk's EXIF is taken over its REAL membership (the
        # batch fallback for paths the prefetch missed included), by the decode worker beside
        # the first model load when the rest overlaps, as the decode's own EXIF is without the
        # ahead; the rest is decoded with it.
        collect_exif = (functools.partial(self._collect_chunk_exif, paths, decoded_ahead)
                        if decoded_ahead else None)
        rest = [p for p in paths if p not in decoded_ahead and p not in reported]
        if self._network_reader is not None:
            self._network_reader.pause(rest)
        decoded: Dict[str, Dict] = {}
        # With nothing left to decode the worker still runs the EXIF collection beside the load.
        if ((rest or collect_exif is not None) and self._decode_executor is not None
                and self._overlap_allowed(rest, first_group)):
            decoded, preloaded = self._decode_beside_first_load(
                rest, first_group, supplementary, failed_stages, collect_exif=collect_exif)
        else:
            exif = collect_exif() if collect_exif is not None else None
            if rest:
                io_start = time.perf_counter()
                decoded = (self._load_images(rest, exif=exif) if exif is not None
                           else self._load_images(rest))
                io_wall = time.perf_counter() - io_start
                self.metrics['io_time'] += io_wall
                self.metrics['io_decode_time'] += io_wall
        images = {p: decoded_ahead[p] if p in decoded_ahead else decoded[p]
                  for p in paths if p in decoded_ahead or p in decoded}
        del decoded_ahead, decoded, collect_exif
        self._record_chunk_pixels(images)
        self._submit_decode_ahead(chunk_idx)
        if self._network_reader is not None:
            in_work = self._ahead['paths'] if self._ahead is not None else ()
            self._network_reader.read([p for p in self._next_paths if p not in in_work])

        # No readable photo: the loader has reported each one, and a pass would only
        # fail on the empty batch. A group loaded beside the decode goes back.
        if not images:
            if preloaded is not None:
                unload_start = time.perf_counter()
                stay = self._keep_loaded if self._keeping and len(self.pass_groups) == 1 else frozenset()
                self._unload_group(first_group, preloaded, stay)
                self.metrics['model_unload_time'] += time.perf_counter() - unload_start
            return

        # Track results for each photo
        results: dict[str, dict[str, Any]] = {path: {} for path in paths}

        # Run each pass group
        for group_idx, model_group in enumerate(self.pass_groups):
            self._next_group_pos = group_idx + 1
            if group_idx == 0 and preloaded is not None:
                loaded_models, preloaded = preloaded, None
                self._step('models')
            else:
                # Load models for this pass
                self._step('models')
                load_start = time.perf_counter()
                loaded_models = self._load_pass_models(model_group, supplementary, failed_stages)
                self.metrics['model_load_time'] += time.perf_counter() - load_start

            # Run inference for each model in this pass
            infer_start = time.perf_counter()
            device = getattr(self.model_manager, 'device', 'cpu')
            for model_name in model_group:
                if model_name not in loaded_models:
                    if not self._smaller_plan:
                        continue  # it did not load
                    # One pass proved too much in this chunk: its other models run one by one
                    self._unload_group(list(loaded_models), loaded_models)
                    loaded_models.update(self._load_pass_models([model_name], supplementary, failed_stages))
                    if model_name not in loaded_models:
                        continue
                model_start = time.perf_counter()
                self._step('analyze', model_name)
                try:
                    self._run_pass_with_room(group_idx, model_name, loaded_models, images, results)
                except Exception as ex:
                    licensing.reraise_if_refused()
                    note_error(ex)
                    if model_name in supplementary:
                        logger.error("Supplementary %s inference failed, skipping: %s", model_name, ex)
                    else:
                        logger.error("Required %s inference failed for chunk, marking retryable: %s",
                                     model_name, ex)
                        failed_stages.append(model_name)
                finally:
                    stage_timing.add_by_model(self.metrics, 'inference_by_model', model_name,
                                              time.perf_counter() - model_start)
                    # On unified memory (MPS), a model's activation buffers sit in
                    # the SAME pool the next model allocates from — there is no
                    # separate VRAM to leave them stranded in until the group-level
                    # reclaim below, so a chunk with several MPS models can pile up
                    # each one's freed activations on top of the next's live ones.
                    # CUDA/CPU have no such shared-pool pressure between models in
                    # a group, so they keep the single per-group reclaim.
                    if device == UNIFIED_MEMORY_ACCELERATOR:
                        clear_device_cache(device)

            self.metrics['inference_time'] += time.perf_counter() - infer_start
            self.metrics['passes_executed'] += 1

            # Unload models from this pass
            unload_start = time.perf_counter()
            self._end_pass(group_idx, loaded_models)
            self.metrics['model_unload_time'] += time.perf_counter() - unload_start
        self._next_group_pos = 0

        if failed_stages:
            self._record_chunk_pass_failure(images, results, failed_stages)

        if self.restricted:
            self._sort_tags_by_stored_vectors(results)
        else:
            aggregate_start = time.perf_counter()
            self._compute_aggregates(results, images)
            self.metrics['aggregate_time'] += time.perf_counter() - aggregate_start

        self._step('save')
        save_start = time.perf_counter()
        if self.restricted:
            self._save_results_restricted(results, images)
        else:
            self._save_results(results, images)
        self.metrics['save_time'] += time.perf_counter() - save_start

        # Free memory
        del images
        self._reclaim_freed_memory()

    def _begin_steps(self):
        """Count this chunk's steps: the decode, each group's load, each model, the save."""
        self._step_units = (-1, 2 + sum(1 + len(group) for group in self.pass_groups))

    def _step(self, step: str, detail: str | None = None):
        """Report the step now starting; the one before it counts as finished."""
        finished, units = self._step_units
        finished = min(units, finished + 1)
        self._step_units = (finished, units)
        if self.on_step is None:
            return
        offset, chunk_len, total = self._step_base
        fraction = (offset + chunk_len * finished / units) / total if total else 0.0
        self.on_step(step, detail, fraction)

    def _supplementary_models(self) -> set:
        """Names whose load or inference failure skips the model instead of failing the chunk."""
        # Supplementary/optional models — load failures skip rather than abort
        supplementary = set(self.model_manager.get_active_profile().get('supplementary_pyiqa', []))
        supplementary.add('saliency')  # BiRefNet is optional (may require HF auth)
        supplementary.add('samp_net')  # SAMP-Net is optional (weights may be unavailable — composition is skipped)
        # Extended-IQA scorers are heavy/experimental — load/VRAM failure skips the pass.
        supplementary.update(('qrealign', 'aesthetic_v25', 'deqa'))
        if licensing.is_commercial():
            # The permissive face pass is the only commercial face stage, and
            # Q-ReAlign is a required model whenever it owns aesthetic/quality
            # (it stays supplementary beside an allow_unclear CLIP-MLP head).
            supplementary.discard('faces_permissive')
            if self._qrealign_is_primary():
                supplementary.discard('qrealign')
        return supplementary

    def _unload_group(self, model_group: List[str], loaded_models: Dict[str, Any], stay=frozenset()):
        """Drop the chunk's references to a pass group, unload it except ``stay``, reclaim once."""
        for model_name in model_group:
            loaded_models.pop(model_name, None)
            if model_name not in stay:
                self.model_manager.unload_model(model_name, reclaim=False)
        self._reclaim_freed_memory()

    def _models_to_keep_loaded(self) -> frozenset:
        """The profile's ``keep_loaded`` models that run in the last pass, or every model of a one-pass plan.

        None off CUDA, on a small card or with an empty ``keep_loaded``.
        """
        if getattr(self.model_manager, 'device', None) != 'cuda' or self.available_vram < self.KEEP_MIN_CARD_GB:
            return frozenset()
        names = self.model_manager.get_active_profile().get('keep_loaded', ())
        last_pass = frozenset(self.pass_groups[-1])
        return last_pass if names and len(self.pass_groups) == 1 else frozenset(names) & last_pass

    def _can_split_pass(self) -> bool:
        """Whether the plan is one CUDA pass of several models that has not been split yet."""
        return (getattr(self.model_manager, 'device', None) == 'cuda' and not self._smaller_plan
                and len(self.pass_groups) == 1 and len(self.pass_groups[0]) > 1)

    def _split_pass(self, reason: str):
        """Plan several passes for the rest of the scan; what is left of this chunk runs model by model."""
        self._smaller_plan = self.model_manager.split_pass(self.pass_groups[0])
        self._keep_nothing()
        logger.info("%d passes instead of one for the rest of the scan: %s", len(self._smaller_plan), reason)

    def _keep_nothing(self):
        self._keep_loaded, self._keeping = frozenset(), False
        self.metrics['least_free_card_bytes'] = None

    def _start_plan(self, more_chunks: bool):
        """Go on with the smaller plan if there is one; with ``more_chunks``, models may stay for them."""
        if self._smaller_plan:
            self.pass_groups, self._smaller_plan = self._smaller_plan, None
        self._keep_loaded = self._models_to_keep_loaded() if more_chunks else frozenset()
        self._keeping = False
        if self._keep_loaded:
            self._largest_peak = 0  # of any pass, counting the kept models in every one
            torch.cuda.reset_peak_memory_stats()

    def _check_room_for_one_pass(self):
        """Split a one-pass plan before its first load when other programs hold too much of the card."""
        if not self._can_split_pass():
            return
        need = self.model_manager.get_pass_vram(self.pass_groups[0]) * BYTES_PER_GB
        shortage = self._shortage(self._usable_card_bytes(), need)
        if shortage:
            self._split_pass(shortage)

    @staticmethod
    def _usable_card_bytes() -> int | None:
        """What is free on the card plus what PyTorch holds of it already, or None if it cannot be read."""
        free = free_card_bytes()
        return None if free is None else free + torch.cuda.memory_reserved()

    def _shortage(self, usable: int | None, need: float, spare: float = 0) -> str | None:
        """Why the models do not fit into the ``usable`` bytes of the card, or None if they do.

        Beside the ``need`` a tenth of the card must stay free, at least ``KEEP_MIN_FREE_BYTES``,
        and the ``spare``.
        """
        if usable is None:
            return "nvidia-smi does not say how much card memory is free"
        wanted = max(self.available_vram * BYTES_PER_GB / 10, self.KEEP_MIN_FREE_BYTES) + spare
        return "too little card memory is free" if usable - need < wanted else None

    def _end_pass(self, group_idx: int, loaded_models: Dict[str, Any]):
        """Unload a pass group, except the ``_keep_loaded`` models while the card has room for them.

        The first chunk loads and unloads like any scan without ``keep_loaded`` and shows what each
        pass takes. At its end the models stay if every pass would still leave the wanted room beside
        them, plus a sixteenth of the card because later chunks may take a little more. Every later
        pass is checked again. The last chunk unloads everything.
        """
        model_group = self.pass_groups[group_idx]
        last = group_idx == len(self.pass_groups) - 1
        if not self._keep_loaded or (last and not self._next_paths):
            self._unload_group(model_group, loaded_models)
            return
        usable = self._usable_card_bytes()
        peak = torch.cuda.max_memory_reserved()
        self._unload_group(model_group, loaded_models, self._keep_loaded if last else frozenset())
        starting = last and not self._keeping
        if starting:
            self._largest_peak += torch.cuda.memory_reserved()  # the earlier passes ran without them
        self._largest_peak = max(self._largest_peak, peak)
        if usable is not None and self._keeping:
            least = self.metrics['least_free_card_bytes']
            now = usable - peak
            self.metrics['least_free_card_bytes'] = now if least is None else min(least, now)
        if out_of_memory_errors() > self._memory_errors_before:
            shortage: str | None = "a step ran out of memory or a model did not load"
        else:
            spare = self.available_vram * BYTES_PER_GB / 16 if starting else 0
            shortage = self._shortage(usable, self._largest_peak, spare)
        if shortage:
            self._stop_keeping(shortage)
        elif starting:
            self._keeping = True
            logger.info("Stay loaded between chunks: %s", ", ".join(sorted(self._keep_loaded - self._never_load)))
        torch.cuda.reset_peak_memory_stats()

    def _run_pass_with_room(self, group_idx: int, model_name: str, loaded_models: Dict[str, Any],
                            images: Dict, results: Dict):
        """Run a model pass; one that runs out of memory beside other models starts again without them.

        Those are the kept models of the last pass, which has them loaded either way, or the other
        models of a one-pass plan. A stopped run leaves neither results nor reported failures behind.
        """
        model = loaded_models[model_name]
        one_pass = self._can_split_pass()
        if one_pass or (self._keeping and group_idx < len(self.pass_groups) - 1):
            before = {path: dict(result) for path, result in results.items()}
            failures: List[tuple] = []
            on_error, self.on_error = self.on_error, lambda *failure: failures.append(failure)
            try:
                with stop_at_out_of_memory():
                    self._run_model_pass(model_name, model, images, results)
                return
            except StoppedForRoom:  # make room below: here it still holds the failed step's tensors
                results.update(before)
                failures.clear()
            finally:
                self.on_error = on_error
                for failure in failures if on_error else ():
                    on_error(*failure)
            if one_pass:
                self._split_pass(f"{model_name} ran out of memory beside the other models")
                self._unload_group([name for name in loaded_models if name != model_name], loaded_models)
            else:
                self._stop_keeping(f"{model_name} ran out of memory beside the kept models")
        self._run_model_pass(model_name, model, images, results)

    def _stop_keeping(self, reason: str):
        """Unload the kept models, for the rest of the scan if it runs in several passes.

        A one-pass plan is split instead, and the profile's ``keep_loaded`` models may stay loaded
        beside the smaller passes, except after an out-of-memory error.
        """
        self._unload_group(sorted(self._keep_loaded), {})
        if self._can_split_pass():
            self._split_pass(reason)
            return
        self._keep_nothing()
        logger.info("No model stays loaded between chunks for the rest of the scan: %s", reason)

    # ------------------------------------------------------------------
    # Decode overlapped with the first pass group's model load (S4)
    # ------------------------------------------------------------------

    def _make_decode_executor(self):
        """The scan's single decode worker (a seam for tests)."""
        from concurrent.futures import ThreadPoolExecutor
        return ThreadPoolExecutor(max_workers=1, thread_name_prefix='facet-decode')

    def _shutdown_decode_executor(self):
        """Stop the decode worker without waiting for a decode that is still running.

        The stop flag makes a running ``_load_images`` start no further photo, pending
        futures are cancelled, and ``wait`` is used only when nothing is in flight (a
        normal end of scan, where the join is immediate). After a KeyboardInterrupt
        the scan therefore unwinds at once and the in-flight photos finish into a
        discarded result on the worker. A decode-ahead still pending is cancelled with the
        rest, and one running finishes the same way, its result dropped with ``_ahead``.
        """
        executor, self._decode_executor = self._decode_executor, None
        if executor is None:
            return
        if self._decode_stop is not None:
            self._decode_stop.set()
        future, self._decode_future = self._decode_future, None
        in_flight = future is not None and not future.done()
        executor.shutdown(wait=not in_flight, cancel_futures=True)

    def _decode_estimate_bytes(self, n_paths: int) -> int:
        """Bytes a chunk of ``n_paths`` photos holds once decoded (``RETAINED_BYTES_PER_PX``).

        Sized from the previous chunk's mean pixel count, or ``DEFAULT_DECODE_MEAN_PX``
        when no chunk has been decoded yet. The decode-overlap gate and the pre-chunk
        RAM-cache trim share this one estimate.
        """
        return int(n_paths * self._previous_chunk_px() * self.RETAINED_BYTES_PER_PX)

    def _previous_chunk_px(self) -> float:
        """Mean source pixels per photo of the previous chunk.

        ``DEFAULT_DECODE_MEAN_PX`` until a chunk has been decoded.
        """
        if self._last_chunk_mean_px is None:
            return self.DEFAULT_DECODE_MEAN_PX
        return self._last_chunk_mean_px

    def _record_chunk_pixels(self, images: Dict[str, Dict]):
        """Keep the decoded chunk's mean pixel count for the next chunk's estimate."""
        sizes = [data['width'] * data['height'] for data in images.values()
                 if isinstance(data.get('width'), int) and isinstance(data.get('height'), int)]
        if sizes:
            self._last_chunk_mean_px = sum(sizes) / len(sizes)

    def _decode_inflight_bytes(self, n_paths: int) -> int:
        """Decode buffers alive at once while a chunk of ``n_paths`` photos is decoded.

        One photo per decode worker, each ``DECODE_INFLIGHT_BYTES_PER_PX`` of the previous
        chunk's mean pixel count (``_previous_chunk_px``). A chunk mixing sizes can exceed
        it; ``ram_cache_reserve_gb`` absorbs the gap. This is what an overlapped decode adds
        to the synchronous path's peak: both hold the decoded chunk while group 0 loads.
        """
        in_flight = max(1, min(int(self.load_workers), n_paths))
        return int(in_flight * self._previous_chunk_px() * self.DECODE_INFLIGHT_BYTES_PER_PX)

    def _may_hold_extra_ram(self) -> bool:
        """Whether work may run ahead in RAM: only on CUDA and unless ``keep_in_ram`` is ``"never"``.

        On CPU and MPS the loaded weights and the photos share system RAM, and ``"never"`` promises
        the RAM back.
        """
        mm = self.model_manager
        return getattr(mm, 'device', None) == 'cuda' and getattr(mm, 'keep_in_ram', None) != 'never'

    def _overlap_window(self, first_group: List[str]) -> List[str]:
        """First-group models an overlapped decode could hide behind, ``[]`` for none.

        Empty unless ``_may_hold_extra_ram``; otherwise the models that are neither resident
        nor in the RAM cache (a cache restore is a host-to-device copy that leaves nothing to hide).
        """
        if not self._may_hold_extra_ram():
            return []
        return [name for name in first_group if not self.model_manager.is_resident_or_cached(name)]

    def _overlap_allowed(self, paths: List[str], first_group: List[str]) -> bool:
        """Whether this chunk's decode may run beside the first group's model load.

        Both of:
        1. a window (``_overlap_window``): CUDA, ``keep_in_ram`` not ``"never"``, and some
           first-group model neither resident nor in the RAM cache;
        2. available memory >= the decode estimate + the decode's in-flight buffers
           (``_decode_inflight_bytes``) + ``ram_cache_reserve_gb``.
        ``paths`` are the photos this chunk still has to decode: the chunk less any the
        previous chunk's decode-ahead already decoded.
        The models' own size is not part of the budget: on CUDA their weights go to VRAM,
        and the host memory a load does use (measured on the 16gb group 0: +0.56 GiB
        private, +3.8 GiB of read-only mapped weight-file pages the OS can drop without
        swapping) is spent by the synchronous path as well, beside the same decoded chunk.
        It is checked after ``_trim_ram_cache_for_next_chunk``, which never evicts for the
        in-flight buffers, so the overlap costs no cached model. Otherwise the chunk
        decodes synchronously, exactly as before.
        """
        mm = self.model_manager
        if not self._overlap_window(first_group):
            return False
        decode = self._decode_estimate_bytes(len(paths))
        in_flight = self._decode_inflight_bytes(len(paths))
        reserve = int(mm.ram_cache_reserve_gb * BYTES_PER_GB)
        available = mm._available_bytes()
        if available < decode + in_flight + reserve:
            if not self._overlap_refusal_logged:
                self._overlap_refusal_logged = True
                logger.info(
                    "  Chunk decode overlap off for this chunk: %.1f GB available < %.1f GB "
                    "(decode %.1f + decode in flight %.1f + reserve %.1f); decoding first "
                    "(logged once per scan)",
                    available / BYTES_PER_GB, (decode + in_flight + reserve) / BYTES_PER_GB,
                    decode / BYTES_PER_GB, in_flight / BYTES_PER_GB, reserve / BYTES_PER_GB)
            return False
        return True

    def _decode_on_worker(self, paths: List[str], deferred_errors: list, collect_exif=None):
        """Runs on the decode worker: decode the chunk, time it, defer error reports.

        ``collect_exif``, given when photos were decoded ahead, returns the chunk's EXIF
        (and attaches it to those photos) before the decode, on this thread.
        """
        start = time.perf_counter()
        exif = collect_exif() if collect_exif is not None else None
        kwargs = {} if exif is None else {'exif': exif}
        images = self._load_images(
            paths, stop_event=self._decode_stop,
            report_error=lambda path, stage, error: deferred_errors.append(
                (path, stage, error)), **kwargs)
        return images, time.perf_counter() - start

    def _decode_beside_first_load(self, paths: List[str], first_group: List[str],
                                  supplementary: set, failed_stages: List[str], collect_exif=None):
        """Decode ``paths`` on the worker while this thread loads ``first_group``.

        Returns ``(images, loaded_models)``. A decode failure (the abandonment
        ``RuntimeError`` included) re-raises after the group's freshly loaded models are
        unloaded, so a failed chunk leaks no model. Per-photo load errors are reported
        to ``on_error`` from this thread, after the decode, as the synchronous path does.
        """
        deferred_errors: list = []
        future = self._decode_executor.submit(
            self._decode_on_worker, paths, deferred_errors, collect_exif)
        self._decode_future = future

        load_start = time.perf_counter()
        loaded_models = self._load_pass_models(first_group, supplementary, failed_stages,
                                               beside_decode=True)
        self.metrics['model_load_time'] += time.perf_counter() - load_start

        io_start = time.perf_counter()
        try:
            images, decode_wall = future.result()
        except BaseException:
            self.metrics['io_time'] += time.perf_counter() - io_start
            unload_start = time.perf_counter()
            try:
                self._report_deferred_errors(future, deferred_errors)
            finally:
                self._unload_group(first_group, loaded_models)
                self.metrics['model_unload_time'] += time.perf_counter() - unload_start
            raise
        self.metrics['io_time'] += time.perf_counter() - io_start
        self._report_deferred_errors(future, deferred_errors)
        self.metrics['io_decode_time'] += decode_wall
        self.metrics['decode_overlapped_chunks'] += 1
        return images, loaded_models

    def _report_deferred_errors(self, future, deferred_errors: list):
        """Hand a finished decode's per-photo errors to ``on_error`` on this thread.

        Only once the decode has finished: after an interrupt the worker may still be
        appending, and a scan that is unwinding records nothing more.
        """
        if not future.done():
            return
        self._decode_future = None
        if self.on_error:
            for path, stage, error in deferred_errors:
                self.on_error(path, stage, error)

    # ------------------------------------------------------------------
    # Decode-ahead: the next chunk's first photos during this chunk's passes
    # ------------------------------------------------------------------

    def _take_exif(self, paths: List[str]):
        """The prefetcher's EXIF for exactly ``paths``, booking the time spent blocked."""
        prefetcher = self._exif_prefetcher
        if prefetcher is None:
            # Not inside a scan, or the shutdown unwind has already closed the
            # prefetcher: fetch synchronously without building an object that
            # could plan or start background exiftool work after the close.
            # The decode stop event rides along so an unwind's batch aborts
            # quickly instead of outliving the Ctrl-C.
            wanted = _resolved(paths)
            start = time.perf_counter()
            found = self._fetch_exif(paths, self._decode_stop) or {}
            spent = time.perf_counter() - start
            self._book_exif_batch(spent)
            with _EXIF_METRICS_LOCK:
                self.metrics['exif_wait_time'] += spent
            return {key: value for key, value in found.items() if key in set(wanted)}
        chunk_exif, exif_blocked = prefetcher.take(paths)
        with _EXIF_METRICS_LOCK:
            self.metrics['exif_wait_time'] += exif_blocked
        return chunk_exif

    def _decode_ahead_photo_count(self, chunk_idx: int, n_next: int) -> int:
        """How many of the next chunk's FIRST photos may be decoded now, ``0`` for none.

        ``floor(budget / per-photo estimate)`` clamped to ``[0, n_next]``, where the
        per-photo estimate is ``RETAINED_BYTES_PER_PX`` times the previous chunk's mean
        pixels, and the budget is the smallest of
        1. available physical RAM minus ``ram_cache_reserve_gb`` and minus the RAM of every
           model the chunk's groups would cache (``_chunk_cacheable_model_bytes``), so the
           RAM cache admits the models it admits without the ahead (this term may be <= 0);
        2. Windows commit headroom (``commit_headroom_bytes``; no term elsewhere) minus the
           same reserve, because physical availability does not see the commit charge;
        3. with auto-tuning on, the room left under the monitor's growth threshold:
           ``(low_threshold - previous chunk's peak percent) * total RAM``, so the extra
           resident bytes cannot push a reading the monitor judges a chunk by past the
           threshold (the tuning is handed the held bytes and subtracts them, see
           ``ahead_resident_bytes``),
        less the decode's in-flight buffers (``_decode_inflight_bytes``) and, while the gate is
        open, a batch the tagger or saliency prepares ahead (``AheadGate.room``). Evaluated once,
        at submit. Chunk 0 has no previous peak, so it gets ``0``; so does a previous chunk
        too short for the monitor to have read.
        """
        if not self.DECODE_AHEAD or chunk_idx < 1 or n_next <= 0:
            return 0
        if not self._may_hold_extra_ram():
            return 0
        mm = self.model_manager
        reserve = int(mm.ram_cache_reserve_gb * BYTES_PER_GB)
        # The RAM cache admits a model on unload only while available > its RAM + reserve
        # (ModelManager._can_cache_to_ram), and every group of this chunk unloads with the
        # ahead bytes resident: they must leave the room for all the models the chunk caches.
        budgets = [mm._available_bytes() - reserve - self._chunk_cacheable_model_bytes()]
        commit = self._commit_provider()
        if commit is not None:
            budgets.append(commit - reserve)
        if self.auto_tuning_enabled:
            monitor = getattr(self, '_ram_monitor', None)
            peak = monitor.last_chunk_peak_percent if monitor is not None else 0.0
            if monitor is None or not peak:
                return 0
            budgets.append(int((monitor.low_threshold - peak) / 100.0 * self._total_ram_provider()))
        budget = min(budgets) - self._decode_inflight_bytes(n_next)
        if self._ahead_gate is not None:
            budget -= self._ahead_gate.room
        per_photo = self._previous_chunk_px() * self.RETAINED_BYTES_PER_PX
        if budget <= 0 or per_photo <= 0:
            return 0
        return min(n_next, int(budget // per_photo))

    def _make_ahead_gate(self) -> AheadGate | None:
        """The scan's ``AheadGate``, or None: without extra RAM or without a pass that prepares ahead."""
        if not self._may_hold_extra_ram():
            return None
        if not any(model in PREPARE_AHEAD_KEYS for group in self.pass_groups or [] for model in group):
            return None
        return AheadGate(self._free_beyond_reserve)

    def _free_beyond_reserve(self) -> int:
        """Bytes free beyond ``ram_cache_reserve_gb``: physical RAM, or less Windows commit."""
        mm = self.model_manager
        available = mm._available_bytes()
        commit = self._commit_provider()
        free = available if commit is None else min(available, commit)
        return free - int(mm.ram_cache_reserve_gb * BYTES_PER_GB)

    def _chunk_cacheable_model_bytes(self) -> int:
        """RAM the RAM cache wants free for every model this chunk's groups would keep.

        The models ``ModelManager.is_cacheable_model`` (the rule ``_can_cache_to_ram``
        applies first) lets the cache admit, each counted once at the size the
        admission uses, and none it already holds (``ram_cache_claim_gb``) or that stays
        on the card (``keep_loaded``). Zero when
        every model is kept regardless (``keep_in_ram: "always"``).
        """
        mm = self.model_manager
        if getattr(mm, 'keep_in_ram', None) == 'always':
            return 0
        staying = self._keep_loaded if self._keeping else frozenset()
        names = {name for group in self.pass_groups for name in group
                 if name not in staying and mm.is_cacheable_model(name)}
        return int(mm.ram_cache_claim_gb(names) * BYTES_PER_GB)

    def _submit_decode_ahead(self, chunk_idx: int):
        """Hand the worker the first photos of the NEXT chunk, called once this chunk is decoded.

        The next chunk's membership is the loop's (``_next_paths``), unchanged; only its
        first ``_decode_ahead_photo_count`` photos are decoded now (without EXIF, which the
        chunk takes over its real membership when it starts) and the rest follow in the
        normal path. A no-op outside ``process_directory`` (no executor) and for the last
        chunk (nothing next).
        """
        if getattr(self, '_decode_executor', None) is None or not self._next_paths:
            return
        count = self._decode_ahead_photo_count(chunk_idx, len(self._next_paths))
        if count <= 0:
            return
        # A photo whose ahead decode already failed or timed out, past a shrunk boundary, is
        # not sent to the worker again: its own chunk decodes it (or reports its timeout).
        first = [p for p in self._next_paths[:count]
                 if p not in self._pending_timeouts and p not in self._ahead_failed]
        if not first:
            return
        deferred_errors: list = []
        self._ahead_held_bytes = 0
        future = self._decode_executor.submit(
            self._decode_ahead_on_worker, first, deferred_errors)
        self._decode_future = future
        self._ahead = {'paths': first, 'future': future, 'errors': deferred_errors}
        self.metrics['decode_ahead_submitted'] += len(first)

    def ahead_resident_bytes(self) -> int:
        """Bytes the pending decode-ahead actually holds so far.

        The resource monitor subtracts it from every reading it judges (growth peak, shrink
        test, eviction), so a decision is judged on what the chunk holds without the ahead (the decode's
        in-flight buffers are not subtracted, so near a threshold a step can still shift by a chunk). It
        is the measured size of the photos decoded so far (``_entry_bytes``), never an
        estimate; zero once the chunk has taken the ahead over (its photos are then the
        chunk's, as they would be without it).
        """
        return self._ahead_held_bytes if self._ahead is not None else 0

    @staticmethod
    def _entry_bytes(data: Dict) -> int:
        """Bytes a decoded photo holds: its pixels, the shrunk copies and the stored thumbnail."""
        total = 0
        for image in (data.get('pixels'), data.get('bounded'), data.get('composition_input')):
            if image is None:
                continue
            nbytes = getattr(image, 'nbytes', None)
            total += nbytes if nbytes is not None else (
                image.width * image.height * _PIL_BYTES_PER_PX.get(image.mode, 4))
        thumbnail = data.get('thumbnail')
        return total + (len(thumbnail) if isinstance(thumbnail, (bytes, bytearray)) else 0)

    def _count_ahead_bytes(self, data: Dict):
        """``_load_images`` ``on_decoded`` of the ahead decode: add one finished photo's bytes."""
        held = self._entry_bytes(data)
        with self._AHEAD_HELD_LOCK:
            self._ahead_held_bytes += held

    def _decode_ahead_on_worker(self, first: List[str], deferred_errors: list):
        """Runs on the decode worker: decode the next chunk's first photos, without EXIF."""
        start = time.perf_counter()

        def defer(path, stage, error):
            # A RAW decode the loader abandoned on timeout comes back as a plain failed load:
            # the loader's record tells them apart, and a timeout is never decoded again.
            if stage == 'load' and consume_decode_timeout(path) and not _is_timeout(error):
                error = TimeoutError('failed to load image')
            deferred_errors.append((path, stage, error))

        images = self._load_images(first, stop_event=self._decode_stop, report_error=defer,
                                   defer_exif=True, on_decoded=self._count_ahead_bytes)
        return images, time.perf_counter() - start

    def _collect_chunk_exif(self, paths: List[str], decoded_ahead: Dict[str, Dict]):
        """The chunk's EXIF over its real membership, attached to the photos decoded ahead."""
        exif = self._take_exif(paths)
        self._attach_exif(decoded_ahead, exif)
        return exif

    def _attach_exif(self, images: Dict[str, Dict], chunk_exif: Dict[str, Any]):
        """Give decoded-ahead photos their EXIF: the chunk's batch, else the per-photo read."""
        for path, data in images.items():
            exif_data = chunk_exif.get(cached_resolve(path))
            if not exif_data:
                start = time.perf_counter()
                try:
                    exif_data = self.scorer.get_exif_data(path)
                finally:
                    with _EXIF_METRICS_LOCK:
                        self.metrics['exif_fallback_time'] += time.perf_counter() - start
            data['exif'] = exif_data

    def _wait_ahead(self, future):
        """The ahead future's result, waiting in slices so Ctrl-C is delivered on Windows."""
        wait_in_slices(future)
        return future.result()

    def _take_decode_ahead(self, ahead: dict, paths: List[str]):
        """Collect the ahead decode for the chunk ``paths``: ``({path: image}, reported paths)``.

        Only photos that are in the chunk AND decoded are returned, so a chunk whose
        boundary moved since the submit loses nothing and keeps nothing extra. A photo whose
        ahead decode failed (a failed load, whatever the cause; the loaders report an
        out-of-memory decode that way too) is decoded again once, in the normal path of its
        own chunk, which reports it if it fails again. A ``TimeoutError`` (also a RAW decode
        the loader abandoned on timeout, see ``_decode_ahead_on_worker``) is never decoded
        again: it is reported once, here when the photo is in this chunk, else when the chunk
        that holds it starts (``_report_pending_timeouts``). A future that raises (the
        abandonment ``RuntimeError``) re-raises, after its photos' errors were reported, as
        the normal path would at this chunk; one that runs out of memory is decoded again.
        """
        future = ahead['future']
        errors = ahead['errors']
        wait_start = time.perf_counter()
        images: Dict[str, Dict] = {}
        decode_wall = 0.0
        redo_all = False
        try:
            images, decode_wall = self._wait_ahead(future)
        except MemoryError as ex:
            logger.warning("Decode-ahead ran out of memory, its photos are decoded again: %s", ex)
            note_error(ex)
            redo_all = True
        except BaseException:
            self._report_deferred_errors(future, errors)
            raise
        finally:
            self.metrics['io_time'] += time.perf_counter() - wait_start
        if future.done():
            self._decode_future = None
        wanted = set(paths)
        in_chunk = [p for p in ahead['paths'] if p in wanted]
        reported: Set[str] = set()
        deferred = 0
        for path, stage, error in ([] if redo_all else errors):
            if not _is_timeout(error):
                if path not in wanted:
                    self._ahead_failed = self._ahead_failed | {path}
                continue
            if path not in wanted:
                self._pending_timeouts = {**self._pending_timeouts, path: (stage, error)}
                deferred += 1
                continue
            reported.add(path)
            if self.on_error:
                self.on_error(path, stage, error)
        reuse = {p: images[p] for p in in_chunk if p in images}
        self.metrics['io_decode_time'] += decode_wall
        self.metrics['decode_ahead_photos'] += len(reuse)
        self.metrics['decode_ahead_redecoded'] += (
            len(ahead['paths']) - len(reuse) - len(reported) - deferred)
        if reuse:
            self.metrics['decode_ahead_chunks'] += 1
        return reuse, reported

    def _report_pending_timeouts(self, paths: List[str]) -> Set[str]:
        """Report, once, the ahead timeouts of photos that this chunk now holds."""
        if not self._pending_timeouts:
            return set()
        due = {p: self._pending_timeouts.pop(p) for p in paths if p in self._pending_timeouts}
        if self.on_error:
            for path, (stage, error) in due.items():
                self.on_error(path, stage, error)
        return set(due)

    # ------------------------------------------------------------------
    # RAM-cache trim before a chunk's decode (S6b)
    # ------------------------------------------------------------------

    def _next_use_order(self) -> List[str]:
        """Model names in the order they are next requested, soonest first.

        The plan's groups run in forward order every chunk. Between chunks that is the
        plan flattened; mid-chunk, while group ``k`` runs, it is groups ``k+1..n-1`` and
        then ``0..k`` of the next chunk (``_next_group_pos`` is ``k+1``), without repeats.
        The RAM cache evicts the farthest one, the end of this list, first.
        """
        groups = self.pass_groups or []
        start = self._next_group_pos % len(groups) if groups else 0
        order: List[str] = []
        for group in groups[start:] + groups[:start]:
            for name in group:
                if name not in order:
                    order.append(name)
        return order

    def _trim_before_chunk(self, chunk_paths: List[str]):
        """The pre-chunk RAM-cache trim, for the photos not already decoded ahead.

        Runs once the ahead decode has finished: its photos are then resident and
        ``available`` already excludes them, so the need leaves them out rather than count
        them again and evict a model the base path keeps.
        """
        ahead = self._ahead
        decoded = set(ahead['paths']) if ahead is not None else set()
        if ahead is not None:
            # Counted only once they are resident: the take after this waits for the same
            # future (its failure surfaces there).
            wait_start = time.perf_counter()
            try:
                self._wait_ahead(ahead['future'])
            except Exception:
                pass
            finally:
                self.metrics['io_time'] += time.perf_counter() - wait_start
        self._trim_ram_cache_for_next_chunk(sum(1 for p in chunk_paths if p not in decoded))

    def _trim_ram_cache_for_next_chunk(self, n_next: int):
        """Evict RAM-cached models when the next chunk's decode would not fit.

        The need is the decode estimate of ``n_next`` photos plus the manager's
        ``ram_cache_reserve_gb``; when available memory is below it, the cache gives
        back models in Belady order (``_next_use_order``) until it is met or empty.
        A manager without a numeric reserve (a stub) is left alone.

        The decode's in-flight buffers are deliberately not in this need: the overlap
        must never cost a cached model. ``_overlap_allowed`` runs after this trim and
        decodes the chunk first when what is left does not also cover them.
        """
        mm = self.model_manager
        reserve_gb = getattr(mm, 'ram_cache_reserve_gb', None)
        if isinstance(reserve_gb, bool) or not isinstance(reserve_gb, (int, float)):
            return
        needed = self._decode_estimate_bytes(n_next) + int(reserve_gb * BYTES_PER_GB)
        available = mm._available_bytes()
        if available >= needed:
            logger.debug("RAM cache trim not needed: %d available >= %d for %d photos",
                         available, needed, n_next)
            return
        logger.debug("RAM cache trim: %d available < %d needed for %d photos",
                     available, needed, n_next)
        mm.evict_cpu_cache(needed_available_bytes=needed, next_use=self._next_use_order())

    def _reclaim_freed_memory(self):
        """Collect, clear the device cache and hand the freed heap back.

        Called once per pass group rather than once per model: the group's
        models are unloaded back to back with nothing allocated between them,
        so for CUDA/CPU one pass reclaims exactly what a call per model would,
        and a full collection costs about 88 ms once torch is loaded. That
        equivalence does NOT hold for activations on MPS unified memory —
        there is no separate VRAM, so each model's freed activation buffers
        must leave the shared pool before the NEXT model allocates into it,
        not just before the group finishes. The per-model
        ``clear_device_cache`` call in :meth:`_process_chunk`'s inference loop
        covers that gap; this group-level call remains the catch-all for the
        weights freed by ``unload_model`` below.
        """
        gc.collect()
        clear_device_cache(getattr(self.model_manager, 'device', 'cpu'))
        from utils.system_memory import release_freed_heap
        release_freed_heap()

    def _load_pass_models(self, model_group: List[str], supplementary: set,
                          failed_stages: List[str],
                          beside_decode: bool = False) -> Dict[str, Any]:
        """Load one pass's models, returning those that came up.

        Loading has a call of its own so that the loaded objects live nowhere
        but the returned dict. A model bound to a local in :meth:`_process_chunk`
        would outlive the loop that set it and still be referenced when the
        pass's ``unload_model`` collects and trims the heap, which frees
        nothing while the refcount is above zero.

        In a one-pass plan, a required model that does not load beside the others
        splits the plan (:meth:`_split_pass`); an optional one does so only if it
        then loads alone. What the first try failed at then says nothing any more:
        ``failed_stages`` is emptied and the caller loads every model it did not
        get here on its own.

        Args:
            model_group: Model names this pass runs
            supplementary: Names whose load failure skips the model
            failed_stages: Appended with the names whose failure makes the
                chunk retryable; emptied before a second try

        Returns:
            Dict of model name -> loaded model, in pass order; none or only one
            after a split.
        """
        loaded_models: Dict[str, Any] = {}
        by_model_key = 'model_load_overlapped_by_model' if beside_decode else 'model_load_by_model'
        one_pass = self._can_split_pass()
        unsure: List[str] = []  # optional models: is the card too full beside the others, or do they never load?
        optional_errors = 0

        def load(model_name):
            nonlocal optional_errors
            errors_before = out_of_memory_errors(this_thread=True) if one_pass else 0
            model_start = time.perf_counter()
            try:
                model = self.model_manager.load_model_only(model_name)
            finally:
                stage_timing.add_by_model(self.metrics, by_model_key, model_name,
                                          time.perf_counter() - model_start)
            if model is None and one_pass and model_name in supplementary:
                optional_errors += out_of_memory_errors(this_thread=True) - errors_before
            return model

        for model_name in model_group:
            model = load(model_name)
            if model is None and one_pass and model_name not in self._never_load:
                beside_others = loaded_models or self._keeping
                if model_name in supplementary:
                    if beside_others:
                        unsure.append(model_name)
                        continue
                    self._never_load |= {model_name}
                elif beside_others:
                    self._unload_group(model_group, loaded_models)
                    failed_stages.clear()  # of this, the only pass: every model gets a second try
                    self._split_pass(f"{model_name} did not load beside the other models")
                    return {}
            if model is None and self._keeping and model_group is not self.pass_groups[-1]:
                self._stop_keeping(f"{model_name} did not load beside the kept models")
                model = load(model_name)
            if model is None:
                if model_name in supplementary:
                    logger.warning("Supplementary model '%s' failed to load, skipping.", model_name)
                    continue
                logger.error(
                    "Required model '%s' failed to load (likely OOM); recording "
                    "chunk for retry via --retry-failed instead of aborting.", model_name)
                failed_stages.append(model_name)
                continue
            loaded_models[model_name] = model
        if unsure:
            model = None  # else the last one loaded stays on the card
            self._unload_group(model_group, loaded_models)
            failed_stages.clear()
            alone = self._load_one_alone(unsure, load)
            if alone:
                return alone
        if one_pass:  # errors of models that do not even load alone on the card say nothing about room for the others
            self._memory_errors_before += optional_errors
        return self._load_pass_models(model_group, supplementary, failed_stages, beside_decode) if unsure else loaded_models

    def _load_one_alone(self, unsure: List[str], load: Callable[[str], Any]) -> Dict[str, Any]:
        """Load the first of the optional models ``unsure`` that has room on the emptied card, and split the plan.

        When none loads there either, no later chunk tries them again beside the other models.
        """
        for model_name in unsure:
            model = load(model_name)
            if model is not None:
                self._split_pass(f"{model_name} did not load beside the other models")
                return {model_name: model}
        self._never_load |= set(unsure)
        return {}

    def _record_chunk_pass_failure(self, images: Dict, results: Dict, failed_stages: List[str]):
        """Record every image in a chunk whose required model pass failed.

        The chunk lacks foundational outputs (e.g. the embedding/aesthetic pass),
        so the photos are recorded in scan_failures (retryable via --retry-failed)
        and marked for exclusion from the save instead of being stamped
        scanned-complete with neutral default scores.
        """
        stage = "+".join(failed_stages)
        for path in images:
            results[path][SCAN_FAILED_KEY] = stage
            if self.on_error:
                self.on_error(path, stage, f"required model pass failed: {stage}")

    @staticmethod
    def _fetch_exif(paths, stop_event) -> Dict[str, Any]:
        """One batched exiftool call: ``{resolved path: EXIF}`` (empty without exiftool)."""
        try:
            from exiftool import get_exif_batch
        except ImportError:
            return {}
        return get_exif_batch(paths, chunk_size=EXIF_CHUNK_SIZE, stop_event=stop_event)

    def _book_exif_batch(self, seconds: float):
        """Add exiftool execution seconds (prefetch thread or synchronous call)."""
        with _EXIF_METRICS_LOCK:
            self.metrics['exif_batch_time'] += seconds

    def _load_images(self, paths: List[str], stop_event=None,
                     report_error=None, exif=None, defer_exif=False,
                     on_decoded=None) -> Dict[str, Dict]:
        """
        Load images from disk into memory and compute CPU-based metrics.

        Performs all CPU-bound work during image loading:
        - EXIF extraction
        - Technical analysis (sharpness, color, histogram, etc.)
        - Composition analysis (power points, leading lines), unless ``restricted``
        - Perceptual hash computation
        - The shared LANCZOS-1024 image (``'bounded'``) the pyiqa models and Q-ReAlign
          preprocess to anyway, when the pass plan contains one of them
        - SAMP-Net's inputs (``'composition_input'``), when the plan contains it

        The returned entries keep the photo as one RGB array (``'pixels'``, a
        ``PhotoPixels``; ``RETAINED_BYTES_PER_PX``). A pass that needs the BGR array, the
        gray plane or a Pillow image builds it from there for one photo at a time.

        A composition error fails that one photo (``on_error(path, 'composition', exc)``)
        and the chunk carries on.

        Args:
            paths: List of photo paths
            stop_event: Optional ``threading.Event``; once set, no further photo is
                started (checked before each submit and at the top of each photo's
                work) and the decode is abandoned with ``_DecodeCancelled`` without
                recording anything. Set by ``process_directory`` when the scan unwinds.
            report_error: Optional ``(path, stage, error)`` callable that receives the
                per-photo failures instead of ``on_error``; the overlapped decode uses
                it to hand them to the scan thread.
            exif: Optional ``{resolved_path: exif}`` the chunk already took from the
                ``ExifPrefetcher`` over its whole membership (photos decoded ahead
                included); ``paths`` missing from it read their EXIF one by one. ``None``
                collects ``paths``' EXIF from the prefetcher here.
            defer_exif: The decode-ahead's mode: no EXIF is looked up and each entry's
                ``'exif'`` is ``None`` until ``_attach_exif`` sets it from the chunk's batch.
            on_decoded: Optional callable given each photo's entry, on the worker, as soon
                as it is complete (the decode-ahead counts the bytes it holds).

        Returns:
            Dict mapping path to image data including all pre-computed metrics
        """
        _ensure_imports()
        import imagehash
        from concurrent.futures import ThreadPoolExecutor
        from utils import load_image_and_thumbnail, load_image_from_path
        from analyzers import TechnicalAnalyzer, ImageCache, CompositionAnalyzer
        from analyzers.form_facet import compute_form_metrics, warmup

        # Get a TechnicalAnalyzer instance (stateless, so we can create one)
        tech_analyzer = TechnicalAnalyzer()

        # Get config settings for technical analysis
        exposure_settings = self.scorer.config.get_exposure_settings()
        mono_settings = self.scorer.config.get_monochrome_settings()
        need_bounded = self._needs_bounded_image()
        need_composition_input = self._needs_composition_input()
        need_composition = not self.restricted
        # A restricted (--pass) run saves through save_photos_partial, which makes a
        # thumbnail only for a file that is new to the database: it must not pay for one.
        need_thumbnail = not self.restricted

        # One batched exiftool call for the whole chunk instead of one
        # subprocess round-trip per image; per-image fallback below covers
        # paths missing from the batch result. Normally the call already ran beside
        # the previous chunk and this only collects it.
        chunk_exif = exif if exif is not None else ({} if defer_exif else self._take_exif(paths))
        exif_lock = threading.Lock()

        report = report_error if report_error is not None else self.on_error

        def _stopped():
            return stop_event is not None and stop_event.is_set()

        reader = self._network_reader  # a decode that outlives the scan keeps its own

        def _load_one(path):
            """Run one photo's decode and CPU analysis, booking the worker-seconds."""
            spans = {'decode': 0.0, 'fallback': 0.0, 'thumbnail': 0.0}
            worker_start = time.perf_counter()
            try:
                return _load_one_untimed(path, spans)
            finally:
                if reader is not None:
                    reader.release(path)
                worked = time.perf_counter() - worker_start
                with exif_lock:
                    self.metrics['decode_worker_time'] += spans['decode'] - spans['thumbnail']
                    self.metrics['thumbnail_worker_time'] += spans['thumbnail']
                    self.metrics['analyze_worker_time'] += max(
                        0.0, worked - spans['decode'] - spans['fallback'])

        def _load_one_untimed(path, spans):
            if _stopped():
                raise _DecodeCancelled()
            decode_start = time.perf_counter()
            thumbnail = None
            try:
                if need_thumbnail:
                    # One decode, one open: the stored thumbnail is made here, from the
                    # same rawpy handle the demosaic uses, and rides to the save.
                    pil_img, img_cv, thumbnail, spans['thumbnail'] = load_image_and_thumbnail(path)
                else:
                    pil_img, img_cv = load_image_from_path(path)
            finally:
                spans['decode'] = time.perf_counter() - decode_start
            if pil_img is None:
                return None

            img_h, img_w = img_cv.shape[:2]

            # Create ImageCache for efficient repeated operations
            cache = ImageCache(img_cv)

            resolved = cached_resolve(path)
            exif_data = chunk_exif.get(resolved)
            if not exif_data and not defer_exif:
                fallback_start = time.perf_counter()
                try:
                    exif_data = self.scorer.get_exif_data(path)
                finally:
                    duration = time.perf_counter() - fallback_start
                    spans['fallback'] = duration
                    with exif_lock:
                        self.metrics['exif_fallback_time'] += duration

            # Compute technical metrics (all CPU operations)
            sharpness_data = tech_analyzer.get_sharpness_data(img_cv, cache=cache)
            color_data = tech_analyzer.get_color_harmony_data(img_cv, cache=cache)
            histogram_data = tech_analyzer.get_histogram_data(
                img_cv,
                shadow_threshold=exposure_settings.get('shadow_clip_threshold_percent', 15) / 100,
                highlight_threshold=exposure_settings.get('highlight_clip_threshold_percent', 10) / 100,
                cache=cache
            )
            mono_data = tech_analyzer.detect_monochrome(
                img_cv,
                threshold=mono_settings.get('saturation_threshold_percent', 10) / 100,
                cache=cache
            )
            dynamic_range_data = tech_analyzer.get_dynamic_range(img_cv, cache=cache)
            noise_data = tech_analyzer.get_noise_estimate(img_cv, cache=cache)
            contrast_data = tech_analyzer.get_contrast_score(img_cv, cache=cache)
            # Only the technical metrics above read the HSV plane; later stages
            # use gray and laplacian_variance. Free it: ~60 MB per 20 MP image.
            cache.hsv = cache.hue_sat_histogram = None

            # Rule-based composition is a pure function of the pixels and the config
            # (no face bbox exists at this point), so it runs here, in the pool, rather
            # than serially on the main thread in _compute_aggregates.
            composition = None
            if need_composition:
                try:
                    comp_data = CompositionAnalyzer.get_placement_data(
                        None, img_w, img_h, self.scorer.config, img_cv, cache=cache
                    )
                    leading_lines_data = CompositionAnalyzer.detect_leading_lines(img_cv, cache=cache)
                    composition = {
                        'score': comp_data['score'],
                        'power_point_score': comp_data.get('power_point_score', 5.0),
                        'leading_lines_score': leading_lines_data.get('leading_lines_score', 0),
                    }
                except Exception as e:
                    raise _CompositionError(e) from e

            # Composition was the last reader of the gray plane. The cache keeps only the
            # Laplacian variance the face pass reads.
            cache.gray = None

            # The image the pyiqa models and Q-ReAlign would each resize to themselves.
            # A photo within the bound comes back as it is: the entry then holds none, and
            # its consumers read the kept pixels.
            bounded = self._shrunk(bound_to_inference_size, pil_img, path) if need_bounded else None
            if bounded is pil_img:
                bounded = None
            samp_input = self._shrunk(composition_input, pil_img, path) if need_composition_input else None

            # Form facet + Matsuda color harmony (CPU, fixed 512px working size)
            form_data = compute_form_metrics(pil_img)

            # Compute perceptual hash
            phash = str(imagehash.phash(pil_img))

            info, pil_img = pil_img.info, None  # the Pillow image goes before its replacement comes
            entry = {
                'pixels': PhotoPixels.from_bgr(img_cv, info),
                'thumbnail': thumbnail,
                'path': path,
                'width': img_w,
                'height': img_h,
                'cache': cache,
                'bounded': bounded,
                'composition_input': samp_input,
                'composition': composition,
                # EXIF data
                'exif': exif_data,
                # Technical metrics
                'sharpness': sharpness_data,
                'color': color_data,
                'histogram': histogram_data,
                'mono': mono_data,
                'dynamic_range': dynamic_range_data,
                'noise': noise_data,
                'contrast': contrast_data,
                # Form facet + Matsuda color harmony
                'form': form_data,
                # Hash
                'phash': phash,
            }
            if on_decoded is not None:
                on_decoded(entry)
            return entry

        # Image decode + CPU analysis release the GIL (cv2/numpy/rawpy), so a
        # thread pool gives real parallelism; in-flight RAW decode memory is
        # bounded separately by the decode semaphore in utils.image_loading
        images = {}
        if self.load_workers > 1 and len(paths) > 1:
            # Force KMeans' native thread-pool init single-threaded before the
            # worker pool starts, else concurrent first-time init deadlocks (#55)
            warmup()
            with ThreadPoolExecutor(
                max_workers=self.load_workers, thread_name_prefix='imgload'
            ) as pool:
                futures = {}
                for path in paths:
                    if _stopped():
                        break
                    futures[pool.submit(_load_one, path)] = path
                for future, path in futures.items():
                    if _stopped():
                        # Pending photos never start; the with-exit waits only for
                        # the in-flight ones, whose results are discarded.
                        pool.shutdown(wait=False, cancel_futures=True)
                        raise _DecodeCancelled()
                    try:
                        data = future.result()
                        if data is not None:
                            images[path] = data
                        elif report:
                            report(path, 'load', 'failed to load image')
                    except _DecodeCancelled:
                        raise
                    except _CompositionError as e:
                        self._record_composition_failure(path, e, report)
                    except RuntimeError:
                        raise  # decode abandonment budget exhausted - fail fast
                    except Exception as e:
                        note_error(e)
                        logger.error("Failed to load %s: %s", path, e)
                        if report:
                            report(path, 'load', e)
                if _stopped():
                    raise _DecodeCancelled()
        else:
            for path in paths:
                try:
                    data = _load_one(path)
                    if data is not None:
                        images[path] = data
                    elif report:
                        report(path, 'load', 'failed to load image')
                except _DecodeCancelled:
                    raise
                except _CompositionError as e:
                    self._record_composition_failure(path, e, report)
                except RuntimeError:
                    raise
                except Exception as e:
                    note_error(e)
                    logger.error("Failed to load %s: %s", path, e)
                    if report:
                        report(path, 'load', e)

        return images

    def _record_composition_failure(self, path: str, error: _CompositionError, report=None):
        """One photo's composition analysis raised: skip it, record it, keep the chunk.

        ``report`` is the ``(path, stage, error)`` sink ``_load_images`` was given;
        ``None`` means ``on_error``.
        """
        note_error(error.original)
        logger.error("Composition analysis failed for %s: %s", path, error.original)
        report = report if report is not None else self.on_error
        if report:
            report(path, 'composition', error.original)

    # PyIQA models list
    PYIQA_MODELS = ['topiq', 'hyperiqa', 'dbcnn', 'musiq', 'musiq-koniq', 'clipiqa+',
                    'topiq_iaa', 'topiq_nr_face', 'liqe',
                    'aesthetic_v25', 'deqa']
    # pyiqa-pass models that preprocess differently from the shared LANCZOS-1024 image
    # (they need the full-resolution decode) and so must never receive it.
    FULL_RES_IQA_MODELS = ('aesthetic_v25', 'deqa')
    # Q-ReAlign bounds its input to the inference size itself, i.e. to the same image.
    BOUNDED_INPUT_MODELS = ('qrealign', 'qrealign_quality')

    def _needs_bounded_image(self) -> bool:
        """Whether any pass in the plan reads the shared bounded image (None plan: yes)."""
        if self.pass_groups is None:
            return True
        for group in self.pass_groups:
            for model in group:
                if model in self.BOUNDED_INPUT_MODELS:
                    return True
                if model in self.PYIQA_MODELS and model not in self.FULL_RES_IQA_MODELS:
                    return True
        return False

    def _needs_composition_input(self) -> bool:
        """Whether SAMP-Net is in the plan (None plan: yes)."""
        return self.pass_groups is None or any('samp_net' in group for group in self.pass_groups)

    @staticmethod
    def _shrunk(shrink: Callable[[Any], Any], pil_img: Any, path: str) -> Any:
        """``shrink(pil_img)``, or None when it fails: the pass then takes the full photo.

        A degenerate aspect (20000x1) cannot be bounded.
        """
        try:
            return shrink(pil_img)
        except Exception as e:
            note_error(e)
            logger.debug("Could not shrink %s: %s", path, e)
            return None

    @staticmethod
    def _bounded_or_full(img_data: Dict) -> Any:
        """The shared bounded image, or the kept pixels when none was stored."""
        bounded = img_data.get('bounded')
        return bounded if bounded is not None else img_data['pixels']

    def _run_model_pass(self, model_name: str, model: Any,
                        images: Dict[str, Dict], results: Dict[str, Dict]):
        """
        Run a specific model pass on all images.

        Args:
            model_name: Name of the model
            model: The model instance
            images: Cached images dict
            results: Results dict to update
        """
        if model_name == 'clip':
            self._pass_clip(model, images, results)
        elif model_name == 'samp_net':
            self._pass_samp_net(model, images, results)
        elif model_name in ('insightface', 'faces_permissive'):
            self._pass_insightface(model, images, results)
        elif model_name in ('qrealign', 'qrealign_quality'):
            self._pass_qrealign(model, model_name, images, results)
        elif model_name in VLM_TAGGER_KEYS:
            self._pass_vlm_tagger(model, images, results)
        elif model_name == 'saliency':
            self._pass_saliency(model, images, results)
        elif model_name in self.PYIQA_MODELS:
            self._pass_pyiqa(model, model_name, images, results)

    def _pass_clip(self, model_dict: Dict, images: Dict, results: Dict):
        """CLIP pass: extract embeddings and aesthetic scores."""
        _ensure_imports()

        clip_model = model_dict['model']
        preprocess = model_dict['preprocess']
        backend = model_dict.get('backend', 'open_clip')
        device = self.model_manager.device

        photos = [img['pixels'] for img in images.values()]
        paths = list(images.keys())

        with torch.no_grad():
            if backend == 'transformers':
                # One photo per call, so that only one full-size Pillow image (made for a transparent
                # colour) exists at a time. SigLIP 2's processor works photo by photo anyway.
                rows = [preprocess(images=[as_processor_image(photo)], return_tensors="pt", padding=True)
                        for photo in photos]
                inputs = {k: torch.cat([row[k] for row in rows]).to(device) for k in rows[0]}
                del rows
                features = clip_model.get_image_features(**inputs)
                if not isinstance(features, torch.Tensor):
                    features = features.pooler_output
            else:
                inputs = torch.stack([preprocess(as_pil(photo)) for photo in photos]).to(device)
                if device == 'cuda' and next(clip_model.parameters()).dtype == torch.float16:
                    inputs = inputs.half()
                features = clip_model.encode_image(inputs)

            features_normalized = torch.nn.functional.normalize(features, dim=-1)
            embeddings = features_normalized.cpu().numpy()

            # Get aesthetic scores using MLP head (only available with 768-dim ViT-L-14)
            if hasattr(self.scorer, 'aesthetic_head') and self.scorer.aesthetic_head is not None:
                from models.aesthetic_head import score_aesthetic
                scores = score_aesthetic(self.scorer.aesthetic_head, features_normalized)

        tagger = self._scan_clip_tagger(model_dict, device)
        if tagger is not None:
            from utils import get_tag_params, tags_to_string
            threshold, max_tags = get_tag_params(self.scorer.config)

        for i, path in enumerate(paths):
            embedding_bytes = embeddings[i].astype(np.float32).tobytes()
            results[path]['clip_embedding'] = embedding_bytes
            if hasattr(self.scorer, 'aesthetic_head') and self.scorer.aesthetic_head is not None:
                results[path]['aesthetic'] = float(scores[i])
            if tagger is not None:
                # Byte-for-byte what tag_existing.tag_untagged_photos would store
                # post-scan, but now before category and aggregate read `tags`.
                results[path]['tags'] = tags_to_string(
                    tagger.get_tags_from_embedding(embedding_bytes, threshold, max_tags))
                results[path]['tag_model'] = tagger.model_name

    def _vision_model_tags(self) -> bool:
        """Whether a pass with a vision model writes the tags of this scan."""
        return any(model in VLM_TAGGER_KEYS for group in (self.pass_groups or []) for model in group)

    def _sort_tags_by_stored_vectors(self, results: Dict):
        """``--pass tags``: sort what the vision model wrote; the vectors are in the library only."""
        if self._vision_tag_sorter is None:
            return
        tagged = {cached_resolve(path): data for path, data in results.items() if data.get('tags')}
        with get_connection(self.scorer.db_path) as conn:
            ranked = sort_by_stored_vectors(
                conn, {path: data['tags'] for path, data in tagged.items()}, self._vision_tag_sorter)
        for path, data in tagged.items():
            data['tags'], data['tag_model'] = ranked[path]

    def _scan_clip_tagger(self, model_dict: Dict, device):
        """The CLIP/SigLIP tagger for this scan's embeddings, or None when it must not tag.

        A CLIP-similarity profile (and a VLM profile whose tagger is not
        scheduled) used to leave `tags` empty until the post-scan step, so
        category and aggregate were computed without them. Tagging here, while
        the embedding model is loaded, puts the tags before every consumer.

        None when a restricted single pass runs (its save writes only the pass's
        own columns), when tagging is disabled, or when a VLM tagger pass is
        scheduled (it owns `tags`). Built once per processor from the active
        profile's text encoder, which therefore always matches the image tower:
        the loaded model itself for open_clip, SigLIP's text tower otherwise,
        loaded for the vocabulary and unloaded right after. The model reference
        is dropped too, so the cached tagger never pins it across the
        between-pass unload.
        """
        if self.restricted:
            return None
        if not self.scorer.config.get_tagging_settings().get('enabled', True):
            return None
        if self._vision_model_tags():
            return None
        tagger = getattr(self, '_clip_tagger', None)
        if tagger is None:
            from models.tagger import CLIPTagger
            backend = model_dict.get('backend', 'open_clip')
            encoder = model_dict
            try:
                if backend == 'transformers':
                    encoder = self.model_manager.load_text_encoder()
                    if not encoder:
                        raise RuntimeError("the text encoder did not load")
                clip_config = self.model_manager.get_clip_config()
                tagger = CLIPTagger(
                    encoder['model'], device, config=self.scorer.config,
                    model_name=clip_config.get('model_name', model_dict.get('model_name')),
                    backend=backend,
                )
            except Exception as e:
                # Never fail the embedding pass over tags: the post-scan tag
                # step still tags whatever is left untagged.
                note_error(e)
                logger.warning("Scan-time tagging disabled, tags come from the post-scan "
                               "step instead: %s", e)
                tagger = False
            else:
                tagger.model = None  # keep only the text matrix
            finally:  # note_error may leave this pass
                if encoder is not model_dict:
                    del encoder  # or this reference would keep it alive past the unload
                    self.model_manager.unload_model(self.model_manager.text_encoder_name)
            self._clip_tagger = tagger
        return tagger or None

    def _pass_samp_net(self, scorer: Any, images: Dict, results: Dict):
        """SAMP-Net pass: composition patterns and scores."""
        paths = list(images.keys())

        for path in paths:
            try:
                prepared = images[path].get('composition_input')
                result = scorer.score(prepared if prepared is not None else as_pil(images[path]['pixels']))
                results[path]['comp_score'] = result.get('comp_score', 5.0)
                results[path]['composition_pattern'] = result.get('pattern', 'unknown')
            except Exception as e:
                licensing.reraise_if_refused()
                note_error(e)
                logger.error("SAMP-Net failed for %s: %s", path, e)

    def _pass_insightface(self, face_analyzer: Any, images: Dict, results: Dict):
        """InsightFace pass: face detection and analysis with full metrics.

        The analyzer comes from the model manager, like every other pass's
        model, so the unload at the end of the pass really frees it. Taking
        the scorer's instead kept it alive for the whole scan.
        """
        for path, img_data in images.items():
            try:
                # One BGR array at a time, dropped below before the next is built; a rebuild
                # failure is a face failure like an analyzer failure.
                rebuild_start = time.perf_counter()
                img_cv = img_data['pixels'].bgr()
                self.metrics['rebuild_time'] += time.perf_counter() - rebuild_start
                face_res = face_analyzer.analyze_faces(img_cv)

                # Store all face metrics in results
                results[path]['face_count'] = face_res['face_count']
                results[path]['face_quality'] = face_res['face_quality']
                results[path]['eye_sharpness'] = face_res['eye_sharpness']
                results[path]['face_sharpness'] = face_res['face_sharpness']
                results[path]['is_blink'] = face_res['is_blink']
                results[path]['eyes_open_score'] = face_res.get('eyes_open_score')
                results[path]['is_group_portrait'] = face_res['is_group_portrait']
                results[path]['face_confidence'] = face_res.get('max_face_confidence', 0)
                results[path]['raw_eye_sharpness'] = face_res.get('raw_eye_sharpness', 0)
                results[path]['face_details'] = face_res.get('face_details', [])
                # Only the permissive analyzer reports a per-photo face quality
                # (OFIQ); InsightFace's result has none, and an absent key must
                # not overwrite the TOPIQ NR-Face value of a default-mode scan.
                if face_res.get('face_quality_iqa') is not None:
                    results[path]['face_quality_iqa'] = face_res['face_quality_iqa']

                # Compute face_ratio
                img_h, img_w = img_data['height'], img_data['width']
                results[path]['face_ratio'] = face_frame_ratio(face_res, img_w, img_h)

                # A full scan judges the silhouette in _compute_aggregates, which a restricted run skips.
                face_details = results[path]['face_details']
                if self.restricted and face_details is not None:
                    results[path]['is_silhouette'] = detect_silhouette(
                        bgr_to_gray(img_cv) if face_details else None, face_details)

                # Compute isolation_bonus for faces
                if face_res['face_count'] and face_res['face_sharpness'] > 0:
                    cache = img_data.get('cache')
                    if cache:
                        full_variance = cache.laplacian_variance
                        results[path]['isolation_bonus'] = max(1.0, face_res['face_sharpness'] / (full_variance + 1))
                    else:
                        results[path]['isolation_bonus'] = 1.0
                else:
                    results[path]['isolation_bonus'] = 1.0

            except Exception as e:
                licensing.reraise_if_refused()
                note_error(e)
                logger.error("Face detection failed for %s: %s", path, e)
                # A failed analysis is unknown, not "no face": the per-face metrics
                # and the count/ratio/group flag stay NULL (scoring reads NULL as
                # neutral, see the ``or 0`` at the scoring sites) and face_details
                # None tells the save to leave the stored faces alone.
                results[path][FACE_FAILED_KEY] = True
                results[path]['face_count'] = None
                results[path]['face_quality'] = None
                results[path]['eye_sharpness'] = None
                results[path]['face_sharpness'] = None
                results[path]['face_ratio'] = None
                results[path]['is_blink'] = None
                results[path]['eyes_open_score'] = None
                results[path]['is_group_portrait'] = None
                results[path]['face_confidence'] = None
                results[path]['raw_eye_sharpness'] = None
                results[path]['isolation_bonus'] = 1.0
                results[path]['face_details'] = None
            finally:
                img_cv = None

    def _pass_vlm_tagger(self, tagger: Any, images: Dict, results: Dict):
        """VLM pass: semantic tagging."""
        from utils import get_tag_params, tags_to_string

        _, max_tags = get_tag_params(self.scorer.config)
        photos = [img['pixels'] for img in images.values()]
        paths = list(images.keys())
        tagger.ahead_gate = self._ahead_gate

        try:
            tags_list = tagger.tag_batch(photos, max_tags=max_tags)
            for i, path in enumerate(paths):
                results[path]['tags'] = tags_to_string(tags_list[i])
                results[path]['tag_model'] = None
            return
        except Exception as e:
            licensing.reraise_if_refused()
            note_error(e)
            logger.error("VLM tagging failed for chunk, retrying photo by photo: %s", e)
        # tag_batch only falls back per photo on out-of-memory, so one photo the
        # model rejects fails the whole call. Retry each photo alone: a photo
        # that still fails is recorded as failed (retryable) and left out of the
        # save, instead of being scored on an empty tag feature space -- and the
        # rest of the chunk is not lost with it, on every --retry-failed again.
        failures = {}
        for photo, path in zip(photos, paths):
            try:
                results[path]['tags'] = tags_to_string(tagger.tag_batch([photo], max_tags=max_tags)[0])
                results[path]['tag_model'] = None
            except Exception as e:
                licensing.reraise_if_refused()
                note_error(e)
                failures[path] = e
        if failures and len(failures) == len(paths):
            # Every photo failed alone too: the model itself is broken. Re-raise
            # so the required-model branch of _process_chunk records the chunk.
            raise next(iter(failures.values()))
        on_error = getattr(self, 'on_error', None)
        for path, error in failures.items():
            logger.error("VLM tagging failed for %s: %s", path, error)
            results[path][SCAN_FAILED_KEY] = 'vlm_tagger'
            if on_error:
                on_error(path, 'vlm_tagger', f"required model pass failed: vlm_tagger: {error}")

    def _pass_saliency(self, scorer: Any, images: Dict, results: Dict):
        """BiRefNet saliency pass: subject saliency detection and derived metrics."""
        photos = [img['pixels'] for img in images.values()]
        # Zero-argument rebuilders, not arrays: the scorer calls one just before it scores
        # that photo and drops the gray plane right after, so no chunk-wide plane exists.
        rebuilders = [functools.partial(self._rebuild_gray, photo) for photo in photos]
        paths = list(images.keys())
        scorer.ahead_gate = self._ahead_gate

        try:
            scores = scorer.score_batch(photos, rebuilders)

            for i, path in enumerate(paths):
                if all(scores[i].get(key) is None for key in SALIENCY_PASS_COLUMNS - {'subject_bbox'}):
                    results[path][SALIENCY_FAILED_KEY] = True
                    if self.on_error:
                        self.on_error(path, 'saliency', 'no saliency result for this photo (see the scan log)')
                    continue
                for key in ('subject_sharpness', 'subject_prominence',
                           'subject_placement', 'bg_separation'):
                    results[path][key] = scores[i][key]
                results[path]['subject_bbox'] = scores[i].get('subject_bbox')
        except Exception as e:
            licensing.reraise_if_refused()
            note_error(e)
            logger.error("BiRefNet saliency pass failed: %s", e)
            # Flag every photo in the chunk exactly like the per-image failure
            # branch above: without it a full save overwrites stored values
            # with NULL, and --retry-failed never sees this batch.
            for path in paths:
                results[path][SALIENCY_FAILED_KEY] = True
                if self.on_error:
                    self.on_error(path, 'saliency', e)

    def _rebuild_gray(self, photo: PhotoPixels):
        """The gray plane of a kept photo, timed."""
        start = time.perf_counter()
        gray = photo.gray()
        self.metrics['rebuild_time'] += time.perf_counter() - start
        return gray

    # Supplementary PyIQA models store to dedicated columns
    PYIQA_COLUMN_MAP = {
        'topiq_iaa': 'aesthetic_iaa',
        'topiq_nr_face': 'face_quality_iqa',
        'liqe': 'liqe_score',
        # Optional extended-IQA tier (config-gated) -> dedicated columns.
        'aesthetic_v25': 'aesthetic_v25',
        'deqa': 'deqa_score',
    }

    def _pass_qrealign(self, scorer: Any, model_name: str, images: Dict, results: Dict):
        """Native Q-ReAlign pass (no pyiqa).

        Default mode (and commercial beside an ``allow_unclear`` CLIP-MLP head):
        ``qrealign`` is supplementary and fills only the dedicated
        ``qrealign_score`` column from the aesthetic task. Commercial mode otherwise: it is the
        primary model, so the same aesthetic call also fills ``aesthetic`` and
        ``scoring_model``, and the quality task fills ``quality_score``.
        ``qrealign_quality`` fills only ``quality_score``. Each image is scored in its
        own try, so one bad frame never blanks the rest of the chunk.
        """
        paths = list(images.keys())
        primary = self._qrealign_is_primary()
        quality_only = model_name == 'qrealign_quality'
        tasks = ('aesthetic', 'quality') if primary else ('aesthetic',)

        for path in paths:
            try:
                # as_pil in the call: a variable would keep this copy while the next one is built
                photo = self._bounded_or_full(images[path])
                if quality_only:
                    results[path]['quality_score'] = scorer.score(as_pil(photo), 'quality')
                    continue
                scored = scorer.score_tasks(as_pil(photo), tasks)
                results[path]['qrealign_score'] = scored['aesthetic']
                if primary:
                    results[path]['aesthetic'] = scored['aesthetic']
                    results[path]['quality_score'] = scored['quality']
                    results[path]['scoring_model'] = 'qrealign'
            except Exception as e:
                licensing.reraise_if_refused()
                note_error(e)
                logger.error("Q-ReAlign %s failed for %s: %s", model_name, path, e)
                if primary:
                    # A required model: record this photo as failed (retryable)
                    # instead of saving it scanned-complete with a neutral score.
                    results[path][SCAN_FAILED_KEY] = model_name
                    on_error = getattr(self, 'on_error', None)
                    if on_error:
                        on_error(path, model_name, f"required model pass failed: {model_name}: {e}")

    def _pass_pyiqa(self, scorer: Any, model_name: str, images: Dict, results: Dict):
        """PyIQA pass: quality assessment using TOPIQ, HyperIQA, DBCNN, etc.

        ``score_batch`` returns ``None`` for an image the model could not score.
        That is never written as a value: a supplementary model leaves its key
        unset (a restricted save then keeps the stored value, a full save stores
        NULL); a primary model flags the photo ``SCAN_FAILED_KEY`` so it is
        recorded in ``scan_failures``, skipped by the save and retried, instead
        of being saved with a neutral score. An exception that escapes
        ``score_batch`` is chunk-wide: swallowed for a supplementary model,
        re-raised for a primary one so ``_process_chunk`` marks the chunk retryable.
        """
        if model_name in self.FULL_RES_IQA_MODELS:
            photos = [img['pixels'] for img in images.values()]
        else:
            photos = [self._bounded_or_full(img) for img in images.values()]
        paths = list(images.keys())
        supplementary = model_name in self.PYIQA_COLUMN_MAP

        try:
            scores = scorer.score_batch(photos)

            for i, path in enumerate(paths):
                score = scores[i]
                if score is None:
                    if not supplementary:
                        results[path][SCAN_FAILED_KEY] = model_name
                        on_error = getattr(self, 'on_error', None)
                        if on_error:
                            on_error(path, model_name,
                                     f"required model pass failed: {model_name}: no score")
                    continue
                if supplementary:
                    # Supplementary models store to dedicated columns
                    results[path][self.PYIQA_COLUMN_MAP[model_name]] = score
                else:
                    # Primary quality model stores to aesthetic/quality_score. When
                    # that model is TOPIQ, also fill the dedicated topiq_score column
                    # (free — already computed) so the viewer's TOPIQ range filter
                    # works after a normal scan instead of only after --score-topiq.
                    results[path]['aesthetic'] = score
                    results[path]['scoring_model'] = model_name
                    results[path]['quality_score'] = score
                    if model_name == 'topiq':
                        results[path]['topiq_score'] = score
        except Exception as e:
            licensing.reraise_if_refused()
            if not supplementary:
                # _process_chunk logs it and records the chunk retryable.
                raise
            note_error(e)
            logger.error("PyIQA %s pass failed: %s", model_name, e)

    def _compute_aggregates(self, results: Dict, images: Dict):
        """Compute aggregate scores from all collected metrics (CPU pass).

        Rule-based composition scores come from ``images[path]['composition']``,
        computed in :meth:`_load_images`.
        """
        # Sticky per-photo scoring context/override, batched once per chunk
        # (not per photo) so a rescan preserves them instead of silently
        # dropping them. photos.path stores resolved paths.
        resolved_paths = [cached_resolve(path) for path in results]
        chunk_overrides = get_photo_scoring_overrides(self.scorer.db_path, paths=resolved_paths)

        for path, data in results.items():
            if not data or path not in images or data.get(SCAN_FAILED_KEY):
                continue

            if self._vision_tag_sorter is not None:
                data['tags'], data['tag_model'] = self._vision_tag_sorter.sort(
                    data.get('tags'), data.get('clip_embedding'))

            img_data = images[path]

            # Get technical metrics from image data (computed in _load_images)
            sharpness = img_data.get('sharpness', {})
            color = img_data.get('color', {})
            histogram = img_data.get('histogram', {})
            mono = img_data.get('mono', {})
            img_data.get('dynamic_range', {})
            noise = img_data.get('noise', {})
            contrast = img_data.get('contrast', {})

            # Extract normalized scores
            tech_sharpness = sharpness.get('normalized', 5.0)
            color_score = color.get('normalized', 5.0)

            # Composition was computed in _load_images (pure function of pixels + config).
            # Read it only where a value is missing, so a value a pass already supplied
            # (SAMP-Net's comp_score) is never overwritten.
            if 'comp_score' not in data or data.get('comp_score') is None:
                composition = img_data['composition']
                data['comp_score'] = composition['score']
                data['power_point_score'] = composition['power_point_score']
                data['leading_lines_score'] = composition['leading_lines_score']
            else:
                # SAMP-Net provided comp_score, still need power_point and leading_lines
                if 'power_point_score' not in data:
                    data['power_point_score'] = img_data['composition']['power_point_score']
                if 'leading_lines_score' not in data:
                    data['leading_lines_score'] = img_data['composition']['leading_lines_score']

            # Detect silhouette: the largest face is a dark patch against a brighter
            # surround. face_details is None after a face-pass failure and absent when no
            # face pass ran: no evidence, so 0. The gray plane is not retained across the
            # passes, so it is rebuilt only for a photo that has a face to judge.
            face_details = data.get('face_details')
            is_silhouette = detect_silhouette(
                self._rebuild_gray(img_data['pixels']) if face_details else None, face_details
            )
            data['is_silhouette'] = is_silhouette

            # Build full metrics dict for aggregate calculation via the shared
            # builder — the single source of truth for the scan-time feature space,
            # also used by the single-pass batch and PIL scoring paths.
            exif = img_data.get('exif', {})
            photo_override = chunk_overrides.get(cached_resolve(path), {})
            metrics = build_scoring_metrics(
                aesthetic=data.get('aesthetic'),
                face_count=data.get('face_count') or 0,
                face_quality=data.get('face_quality'),
                eye_sharpness=data.get('eye_sharpness'),
                face_sharpness=data.get('face_sharpness'),
                face_ratio=data.get('face_ratio') or 0,
                is_group_portrait=data.get('is_group_portrait') or 0,
                is_blink=data.get('is_blink'),
                isolation_bonus=data.get('isolation_bonus', 1.0),
                sharpness_data=sharpness,
                color_data=color,
                histogram_data=histogram,
                mono_data=mono,
                noise_data=noise,
                contrast_data=contrast,
                comp_score=data.get('comp_score', 5.0),
                power_point_score=data.get('power_point_score', 5.0),
                leading_lines_score=data.get('leading_lines_score', 0),
                is_silhouette=is_silhouette,
                tags=data.get('tags', ''),
                tag_model=data.get('tag_model'),
                iso=exif.get('iso'),
                f_stop=exif.get('f_stop'),
                shutter_speed=exif.get('shutter_speed'),
                quality_score=data.get('quality_score'),
                scoring_model=data.get('scoring_model', 'clip-mlp'),
                topiq_score=data.get('topiq_score'),
                aesthetic_iaa=data.get('aesthetic_iaa'),
                face_quality_iqa=data.get('face_quality_iqa'),
                liqe_score=data.get('liqe_score'),
                qrealign_score=data.get('qrealign_score'),
                aesthetic_v25=data.get('aesthetic_v25'),
                deqa_score=data.get('deqa_score'),
                subject_sharpness=data.get('subject_sharpness'),
                subject_prominence=data.get('subject_prominence'),
                subject_placement=data.get('subject_placement'),
                bg_separation=data.get('bg_separation'),
                form_data=img_data.get('form', {}),
                scoring_context=photo_override.get('scoring_context'),
                category_override=photo_override.get('category_override'),
            )

            # Use scorer's aggregate calculation
            aggregate, category = self.scorer.calculate_aggregate_logic(metrics)
            data['aggregate'] = aggregate
            data['category'] = category

            # Store technical scores back in data for _save_results
            data['tech_sharpness'] = tech_sharpness
            data['color_score'] = color_score
            data['exposure_score'] = metrics['exposure_score']

    def _iter_saveable(self, results: Dict, images: Dict):
        """Yield (path, data) for result rows that pass the shared save guards."""
        for path, data in results.items():
            if path not in images:
                continue
            if data.get(SCAN_FAILED_KEY):
                continue
            if not data:
                if self.on_error:
                    self.on_error(path, 'save', 'no model produced results for this photo')
                continue
            yield path, data

    def _base_record(self, path, img_data: Dict) -> Dict:
        """Build the shared identity + EXIF record common to full and partial saves."""
        exif = img_data.get('exif', {})
        return {
            'path': cached_resolve(path),
            'filename': Path(path).name,
            'image_width': img_data['width'],
            'image_height': img_data['height'],
            'date_taken': exif.get('date_taken'),
            'camera_model': exif.get('camera_model'),
            'lens_model': exif.get('lens_model'),
            'iso': exif.get('iso'),
            'f_stop': exif.get('f_stop'),
            'shutter_speed': exif.get('shutter_speed'),
            'focal_length': exif.get('focal_length'),
            'focal_length_35mm': exif.get('focal_length_35mm'),
            'gps_latitude': exif.get('gps_latitude'),
            'gps_longitude': exif.get('gps_longitude'),
            **{column: exif.get(column) for column in EXIF_META_COLUMNS},
        }

    def _save_results(self, results: Dict, images: Dict):
        """Save processing results to database with all required fields."""
        batch = []
        for path, data in self._iter_saveable(results, images):
            img_data = images[path]

            # Get pre-computed data from image loading phase
            sharpness = img_data.get('sharpness', {})
            color = img_data.get('color', {})
            histogram = img_data.get('histogram', {})
            mono = img_data.get('mono', {})
            dynamic_range = img_data.get('dynamic_range', {})
            noise = img_data.get('noise', {})
            contrast = img_data.get('contrast', {})

            result = {
                **self._base_record(path, img_data),
                'category': data.get('category', 'default'),

                # Scoring fields
                'aesthetic': data.get('aesthetic'),
                'aggregate': data.get('aggregate', 5.0),
                'quality_score': data.get('quality_score'),
                'scoring_model': data.get('scoring_model', 'clip-mlp'),
                'topiq_score': data.get('topiq_score'),

                # Face fields
                # Absent or None means no face pass produced it (unknown, stored NULL), not "no face".
                'face_count': data.get('face_count'),
                'face_quality': data.get('face_quality'),
                'eye_sharpness': data.get('eye_sharpness'),
                'face_sharpness': data.get('face_sharpness'),
                'face_ratio': data.get('face_ratio'),
                'face_confidence': data.get('face_confidence'),
                'isolation_bonus': data.get('isolation_bonus', 1.0),
                'is_blink': data.get('is_blink'),
                'eyes_open_score': data.get('eyes_open_score'),
                'is_group_portrait': data.get('is_group_portrait'),
                'raw_eye_sharpness': data.get('raw_eye_sharpness'),
                # None = faces unknown: save_photos_batch leaves stored faces alone.
                'face_details': data.get('face_details'),

                # Technical metrics
                'tech_sharpness': round(data.get('tech_sharpness', sharpness.get('normalized', 5.0)), 2),
                'color_score': round(data.get('color_score', color.get('normalized', 5.0)), 2),
                'exposure_score': round(data.get('exposure_score', histogram.get('exposure_score', 5.0)), 2),
                'raw_sharpness_variance': float(sharpness.get('raw_variance', 0)),
                'raw_color_entropy': float(color.get('raw_entropy', 0)),
                'histogram_data': histogram.get('histogram_bytes'),
                'histogram_spread': float(histogram.get('spread', 0)),
                'mean_luminance': float(histogram.get('mean_luminance', 0.5)),
                'histogram_bimodality': float(histogram.get('bimodality', 0)),
                'shadow_clipped': histogram.get('shadow_clipped', 0),
                'highlight_clipped': histogram.get('highlight_clipped', 0),
                'channel_clip_shadow_pct': histogram.get('channel_clip_shadow_pct'),
                'channel_clip_highlight_pct': histogram.get('channel_clip_highlight_pct'),
                'dynamic_range_stops': dynamic_range.get('dynamic_range_stops', 0),
                'noise_sigma': noise.get('noise_sigma', 0),
                'contrast_score': contrast.get('contrast_score', 5.0),
                'is_monochrome': mono.get('is_monochrome', 0),
                'mean_saturation': mono.get('mean_saturation', 0),

                # Composition fields
                'comp_score': round(data.get('comp_score', 5.0), 2),
                'composition_pattern': data.get('composition_pattern'),
                'composition_explanation': data.get('composition_explanation'),
                # An explicit None (no subject box) is stored as NULL, never as a made-up 5.0
                'power_point_score': (None if data.get('power_point_score', 5.0) is None
                                      else float(data.get('power_point_score', 5.0))),
                'leading_lines_score': float(data.get('leading_lines_score', 0)),

                # Supplementary PyIQA scores
                'aesthetic_iaa': data.get('aesthetic_iaa'),
                'face_quality_iqa': data.get('face_quality_iqa'),
                'liqe_score': data.get('liqe_score'),

                # Extended IQA tier (config-gated; None unless enabled)
                'qrealign_score': data.get('qrealign_score'),
                # Planned and no score means it failed: NULL, not the stored value.
                'qrealign_planned': any('qrealign' in group for group in self.pass_groups or ()),
                'aesthetic_v25': data.get('aesthetic_v25'),
                'deqa_score': data.get('deqa_score'),

                # Subject saliency metrics
                'subject_sharpness': data.get('subject_sharpness'),
                'subject_prominence': data.get('subject_prominence'),
                'subject_placement': data.get('subject_placement'),
                'bg_separation': data.get('bg_separation'),
                'subject_bbox': json.dumps(data['subject_bbox']) if data.get('subject_bbox') else None,

                # Form facet + Matsuda color harmony (computed in _load_images)
                'form_symmetry': img_data.get('form', {}).get('form_symmetry'),
                'form_balance': img_data.get('form', {}).get('form_balance'),
                'form_edge_entropy': img_data.get('form', {}).get('form_edge_entropy'),
                'form_fractal': img_data.get('form', {}).get('form_fractal'),
                'color_harmony': img_data.get('form', {}).get('color_harmony'),

                # Other fields
                'is_silhouette': data.get('is_silhouette', 0),
                'phash': img_data.get('phash'),
                'thumbnail': img_data.get('thumbnail'),
                'clip_embedding': data.get('clip_embedding'),
                'tags': data.get('tags'),
                'tag_model': data.get('tag_model'),
                'config_version': self.scorer.config.version_hash,
            }

            batch.append(result)

        if batch:
            self.scorer.save_photos_batch(batch)
            self.scorer.commit()
            self.metrics['photos_saved'] += len(batch)

    def _save_results_restricted(self, results: Dict, images: Dict):
        """Save a single restricted pass, updating only the columns it computed.

        Skips the aggregate + full save so a --pass / --recompute-* backfill over
        an already-scored library never overwrites another pass's columns with
        defaults. Faces are refreshed only when the insightface pass ran.
        """
        executed_models = {m for group in self.pass_groups for m in group}
        refresh_faces = bool(executed_models & {'insightface', 'faces_permissive'})

        batch = []
        for path, data in self._iter_saveable(results, images):
            computed = {}
            face_details = []
            face_failed = bool(data.get(FACE_FAILED_KEY))
            saliency_failed = bool(data.get(SALIENCY_FAILED_KEY))
            for key, value in data.items():
                if key in (SCAN_FAILED_KEY, FACE_FAILED_KEY, SALIENCY_FAILED_KEY):
                    continue
                if face_failed and key in FACE_PASS_COLUMNS:
                    continue
                if saliency_failed and key in SALIENCY_PASS_COLUMNS:
                    continue
                if key == 'face_details':
                    face_details = value
                    continue
                if key == 'subject_bbox':
                    computed['subject_bbox'] = json.dumps(value) if value else None
                    continue
                computed[key] = value

            if not computed:
                continue

            img_data = images[path]
            res = {
                **self._base_record(path, img_data),
                'phash': img_data.get('phash'),
                'config_version': self.scorer.config.version_hash,
                'face_details': face_details,
            }
            res.update(computed)
            batch.append((res, img_data['pixels'], tuple(sorted(computed.keys()))))

        if batch:
            self.scorer.save_photos_partial(batch, refresh_faces)
            self.scorer.commit()
            self.metrics['photos_saved'] += len(batch)

    @staticmethod
    def _print_stage_timers(m: Dict[str, Any], total: float):
        """Seconds per model, then busy / wait / occupancy per stage (pool stages in worker-seconds)."""
        if m.get('inference_by_model'):
            logger.info("Inference by model (share of inference time):")
            for line in stage_timing.format_by_model_lines(m['inference_by_model'], m['inference_time']):
                logger.info(line)
        if m.get('model_load_by_model'):
            logger.info("Model load by model (not overlapped with decode):")
            for line in stage_timing.format_by_model_lines(m['model_load_by_model'], None):
                logger.info(line)
        if m.get('model_load_overlapped_by_model'):
            logger.info("Model load by model, overlapped with decode (included in Model load):")
            for line in stage_timing.format_by_model_lines(m['model_load_overlapped_by_model'], None):
                logger.info(line)
        stages = m.get('stages')
        if stages:
            logger.info("Stages (scan thread in seconds; decode-pool stages in worker-seconds):")
            for line in stage_timing.format_stage_lines(stages):
                logger.info(line)
            acct = stage_timing.scan_thread_accounting(stages, total)
            logger.info("    scan thread: accounted %.1fs of %.1fs, unaccounted %.1fs (%.1f%%)",
                        acct['accounted_s'], total, acct['unaccounted_s'],
                        100 * acct['unaccounted_share'])

    def _print_summary(self):
        """Print processing summary."""
        m = self.metrics
        total = m['total_time']
        if total > 0:
            logger.info("Multi-pass processing complete:")
            logger.info("  Images: %d", m['images_processed'])
            logger.info("  Chunks: %d", m['chunks_processed'])
            logger.info("  Passes: %d", m['passes_executed'])
            logger.info("  Total time: %.1fs", total)
            logger.info("  Throughput: %.1f img/s", m['images_processed'] / total)

            # RAM cache stats
            hits = self.model_manager._cache_hits
            misses = self.model_manager._cache_misses
            cache_total = hits + misses
            if cache_total > 0:
                logger.info("  RAM cache: %d/%d hits (%.0f%%)", hits, cache_total, 100 * hits / cache_total)

            if m['kept_loaded_chunks']:
                logger.info("  Models kept on the card: in %d of %d chunks",
                            m['kept_loaded_chunks'], m['chunks_processed'])
            if m['least_free_card_bytes'] is not None:
                logger.info("  Least free card memory measured beside them: %.1f GB",
                            m['least_free_card_bytes'] / BYTES_PER_GB)

            logger.info("Time breakdown:")
            logger.info("  I/O wait (scan thread blocked on decode): %.1fs (%.0f%%)",
                        m['io_time'], 100 * m['io_time'] / total)
            ahead_note = ("; the decode-ahead's part ran beside the previous chunk's passes"
                          if m['decode_ahead_submitted'] else "")
            logger.info("  Decode wall: %.1fs (%d of %d chunks overlapped with model loading%s)",
                        m['io_decode_time'], m['decode_overlapped_chunks'],
                        m['chunks_processed'], ahead_note)
            if m['decode_ahead_submitted']:
                logger.info("  Decode-ahead: %d photos in %d chunks (%d re-decoded)",
                            m['decode_ahead_photos'], m['decode_ahead_chunks'],
                            m['decode_ahead_redecoded'])
            logger.info("  Model load: %.1fs (%.0f%%)", m['model_load_time'], 100 * m['model_load_time'] / total)
            logger.info("  Inference: %.1fs (%.0f%%)", m['inference_time'], 100 * m['inference_time'] / total)
            logger.info("  Model unload: %.1fs (%.0f%%)", m['model_unload_time'], 100 * m['model_unload_time'] / total)
            logger.info("  Plane rebuilds (face + saliency passes): %.1fs (%.0f%%)",
                        m['rebuild_time'], 100 * m['rebuild_time'] / total)

            logger.info("  EXIF batch (exiftool seconds, mostly beside the previous chunk): %.1fs",
                        m['exif_batch_time'])
            logger.info("  EXIF wait (decode blocked on EXIF, part of decode wall): %.1fs",
                        m['exif_wait_time'])
            logger.info("  EXIF fallback worker-seconds (included in decode): %.1fs",
                        m['exif_fallback_time'])
            logger.info("  Aggregate wall: %.1fs", m['aggregate_time'])
            logger.info("  Thumbnail worker-seconds (made at decode, included in decode): %.1fs",
                        m['thumbnail_worker_time'])
            logger.info("  Save wall: %.1fs", m['save_time'])
            self._print_stage_timers(m, total)

            # Auto-tuning summary (only if adjustments occurred)
            monitor = getattr(self, '_ram_monitor', None)
            if monitor and monitor.adjustments:
                increases = sum(1 for d, _, _ in monitor.adjustments if d == 'increase')
                decreases = sum(1 for d, _, _ in monitor.adjustments if d == 'reduce')
                parts = []
                if decreases:
                    parts.append(f"{decreases} decrease{'s' if decreases != 1 else ''}")
                if increases:
                    parts.append(f"{increases} increase{'s' if increases != 1 else ''}")
                logger.info("Auto-tuning: %s, final chunk size: %d", ", ".join(parts), self.chunk_size)


def run_single_pass(paths: List[str], pass_name: str, scorer, model_manager) -> int:
    """
    Run a single specific pass on photos.

    Args:
        paths: Photo paths to process
        pass_name: Name of the pass ('quality', 'tags', 'composition', 'faces')
        scorer: Facet instance
        model_manager: ModelManager instance

    Returns:
        Number of photos processed
    """
    # PyIQA quality models
    pyiqa_models = ['topiq', 'hyperiqa', 'dbcnn', 'musiq', 'musiq-koniq', 'clipiqa+']

    pass_models = {
        'quality': None,  # Determined by config
        'aesthetic': None,  # Determined by config
        'tags': None,  # Determined by config
        'composition': 'samp_net',
        'faces': 'insightface',
        'embeddings': 'clip',
        'quality-iaa': 'topiq_iaa',
        'quality-face': 'topiq_nr_face',
        'quality-liqe': 'liqe',
        'saliency': 'saliency',
    }

    model_name = pass_models.get(pass_name)

    # Commercial mode re-routes the passes whose default model is refused:
    # faces -> the permissive stack, quality/aesthetic -> native Q-ReAlign,
    # composition -> the rule-based analyzer, and the pyiqa-only passes are
    # refused outright (the caller turns a 0 into a nonzero exit).
    if licensing.is_commercial():
        if pass_name == 'faces':
            model_name = ChunkedMultiPassProcessor._face_pass_name()
        elif pass_name == 'composition' and not licensing.loader_allowed('samp_net'):
            # SAMP-Net is refused, but rule-based composition is its commercial
            # replacement: it needs no model, reads the stored thumbnails and
            # covers the whole library (the path list does not scope it).
            logger.info("Commercial mode: running rule-based composition instead of SAMP-Net.")
            scorer.recompute_composition_scores()
            return len(paths)
        elif model_name and not licensing.loader_allowed(model_name):
            logger.error(
                "Pass '%s' needs '%s', which licensing.mode 'commercial' does not permit.",
                pass_name, model_name)
            return 0

    # For quality/aesthetic, determine model from config
    if pass_name in ('quality', 'aesthetic'):
        if licensing.is_commercial():
            # The processor decides who owns aesthetic/quality (its Q-ReAlign pass
            # derives primacy from the same helper), so pick the pass from that
            # one decision rather than re-deriving it from detected VRAM.
            model_name = ChunkedMultiPassProcessor._resolve_selected_quality(
                scorer.config.config, model_manager)
            if model_name == 'clip_aesthetic':
                model_name = 'clip'
        else:
            quality_config = scorer.config.config.get('quality', {})
            quality_model = quality_config.get('model', 'auto')

            if quality_model == 'auto':
                model_name = model_manager.select_quality_model(
                    card_gb(model_manager, getattr(model_manager, 'device', None)))
            elif quality_model in pyiqa_models:
                model_name = quality_model
            else:
                model_name = 'topiq'  # Default to best pyiqa model

    # For tags, determine model from profile. A CLIP-similarity profile has no
    # VLM tagger to run as a pass — routing it to the 'clip' embedding pass would
    # rewrite clip_embedding + aesthetic and produce zero tags. Fail clearly and
    # point at --recompute-tags, which re-tags from the stored embeddings.
    if pass_name == 'tags':
        tag_model = scorer.config.get_model_for_task('tagging')
        model_name = tagging_model_to_key(tag_model)
        if model_name is None:
            logger.error(
                "--pass tags needs a VLM tagger, but the active profile's tagging "
                "model is %r (CLIP embedding-similarity). Run --recompute-tags to "
                "re-tag from stored embeddings instead.", tag_model)
            return 0

    if not model_name:
        logger.error("Unknown pass: %s", pass_name)
        return 0

    processor = ChunkedMultiPassProcessor(scorer, model_manager, scorer.config.config)
    processor.pass_groups = [[model_name]]
    processor.restricted = True
    if processor.available_vram == 0:
        processor._apply_ram_safe_chunk_start()

    logger.info("Running single pass: %s (model: %s)", pass_name, model_name)
    metrics = processor.process_directory(paths)
    return metrics['images_processed']


def list_available_models():
    """Print list of available models and their requirements."""
    from models.composition_patterns import COMPOSITION_PATTERNS

    def size(name):
        return f"~{ModelManager.MODEL_VRAM_REQUIREMENTS[name]:g}GB"

    logger.info("Available Models:")
    logger.info("=" * 70)

    logger.info("-" * 70)
    logger.info("QUALITY / AESTHETIC MODELS (for scoring image quality)")
    logger.info("-" * 70)
    logger.info("  %-15s %-8s %-8s Description", "Model", "VRAM", "SRCC")
    logger.info("  %-15s %-8s %-8s %s", "-" * 15, "-" * 8, "-" * 8, "-" * 30)
    logger.info("  %-15s %-8s %-8s Best accuracy, ResNet50 backbone", "topiq", size("topiq"), "0.93")
    logger.info("  %-15s %-8s %-8s Very efficient, good accuracy", "hyperiqa", size("hyperiqa"), "0.90")
    logger.info("  %-15s %-8s %-8s Dual-branch CNN", "dbcnn", size("dbcnn"), "0.90")
    logger.info("  %-15s %-8s %-8s Multi-scale, any resolution", "musiq", size("musiq"), "0.87")
    logger.info("  %-15s %-8s %-8s CLIP with learned prompts", "clipiqa+", size("clipiqa+"), "0.86")
    logger.info("  %-15s %-8s %-8s CLIP + MLP head (legacy)", "clip-mlp", size("clip_aesthetic"), "0.76")

    logger.info("  --- Supplementary Quality Models ---")
    logger.info("  %-15s %-8s %-8s AVA-trained aesthetic merit (artistic quality)", "topiq_iaa", size("topiq_iaa"), "--")
    logger.info("  %-15s %-8s %-8s Purpose-built face quality scoring", "topiq_nr_face", size("topiq_nr_face"), "--")
    logger.info("  %-15s %-8s %-8s LIQE quality + distortion diagnosis", "liqe", size("liqe"), "--")

    logger.info("-" * 70)
    logger.info("TAGGING MODELS (for semantic tags)")
    logger.info("-" * 70)
    logger.info("  %-15s %-8s %-8s Embedding similarity (reuses CLIP/SigLIP, no extra model)", "clip", "~0GB", "--")
    logger.info("  %-15s %-8s %-8s Vision-language model (structured scene tags)", "qwen3-vl-2b", size("qwen3_vl_tagger"), "--")
    logger.info("  %-15s %-8s %-8s Vision-language model (Qwen3.5, default 12gb/16gb)", "qwen3.5-2b", size("qwen3_5_tagger"), "--")
    logger.info("  %-15s %-8s %-8s Vision-language model (Qwen3.5, default 24gb)", "qwen3.5-4b", size("qwen3_5_4b_tagger"), "--")
    logger.info("  %-15s %-8s %-8s Vision-language model (most capable)", "qwen2.5-vl-7b", size("vlm_tagger"), "--")

    logger.info("-" * 70)
    logger.info("COMPOSITION MODELS")
    logger.info("-" * 70)
    logger.info("  %-15s %-8s %-8s CPU rule-based analysis", "rule-based", "0GB", "--")
    logger.info("  %-15s %-8s %-8s Neural network (%d patterns)",
                "samp-net", size("samp_net"), "--", len(COMPOSITION_PATTERNS))

    logger.info("-" * 70)
    logger.info("FACE ANALYSIS")
    logger.info("-" * 70)
    logger.info("  %-15s %-8s %-8s Detection, recognition, landmarks", "insightface", size("insightface"), "--")

    logger.info("-" * 70)
    logger.info("SUBJECT SALIENCY")
    logger.info("-" * 70)
    logger.info("  %-15s %-8s %-8s Subject mask > sharpness, prominence, placement", "birefnet", size("saliency"), "--")

    logger.info("=" * 70)
    logger.info("Note: SRCC = Spearman correlation on KonIQ-10k benchmark (higher is better)")
    logger.info("      TOPIQ offers the best accuracy/VRAM ratio for quality assessment")
    logger.info("=" * 70)
