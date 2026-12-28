"""
Semantic text-to-image search router (async).

Uses CLIP/SigLIP embeddings to find photos matching a natural language query.
Fully migrated to aiosqlite per the R7 closure batch.
"""

import asyncio
import gc
import hashlib
import json
import logging
import re
import sqlite3
import threading
import time
from collections import OrderedDict
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from typing import Optional

import aiosqlite
import numpy as np
from fastapi import APIRouter, Depends, Query, Request

from api import database as _database
from api.auth import CurrentUser, get_optional_user
from api.change_token import db_change_token
from api.config import VIEWER_CONFIG, server_scoring_config
from api.database import get_async_db
from api.db_helpers import (
    FolderPrefix, folder_filter_clause, get_visibility_clause, get_photos_from_clause, on_disk_where, is_file_state_available,
    build_photo_select_columns, is_manual_tags_available,
    split_photo_tags, attach_person_data_async, format_date, sanitize_float_values, SEARCH_MODEL_BUSY,
)
from api.model_cache import AcceleratorBusy, accelerator_lock, model_load, model_run, register_idle_model
from api.models.discovery import PhotoSearchResponse
from db.connection import HAS_SQLITE_VEC, read_only_uri
from db.embedding_revision import GENERATION_SQL, TRIGGER_NAMES, generation
from db.file_state import path_on_disk_sql
from db.manual_tags import ManualTagError, normalize_manual_tag
from db.camera_dates import attach_capture_times_async

router = APIRouter(tags=["search"])
logger = logging.getLogger(__name__)

_text_encoder = None
# Each search encodes on its own asyncio.to_thread worker, so concurrent first
# searches would each load the model. Inference is serialized separately, on
# MPS only, by api.model_cache.accelerator_lock.
_text_encoder_lock = threading.Lock()
# MPS lock-wait budget of one encoding, including a cold encoder waiting for its
# load lock. Leaving a full card, and the encoding after it, each start a new one.
_MPS_WAIT_SECONDS = 15
# Search moves to the CPU when the graphics card has no room for its encoder, and
# tries the card again after this long.
_CARD_RETRY_SECONDS = 300
_card_full_until = None  # time.monotonic() of that next try; None while the card has room.
# (stored embedding dim, torch-free resolved models.clip[_legacy] block). Keyed
# rather than bare, which is what lets the embedding-less answer be cached too --
# see _resolve_clip_config.
_clip_config_cache = None
_clip_config_lock = threading.Lock()
# Rows sampled to decide the stored embedding dimension; see _stored_embedding_dim.
_EMBEDDING_DIM_SAMPLE = 1000
_embedding_cache = None  # One retained matrix for the current database, encoder and visible cohort.
_embedding_cache_lock = asyncio.Lock()

# Split-TTL availability tracking.
#
# Why split: a uniform 5-min TTL pins False after a single transient failure,
# so the multi-second NumPy fallback runs for 5 minutes even if sqlite-vec
# recovered immediately. Splitting lets successful state stay cached cheaply
# (no per-request probe overhead) while failed state gets re-checked
# aggressively so recovery is detected quickly.
_VEC_SUCCESS_TTL = 300  # 5 min — once known good, no need to re-probe often
_VEC_FAILURE_TTL = 30   # 30 s — once failing, re-probe quickly to catch recovery
_vec_available = None
_vec_success_checked_at = 0.0
_vec_failure_checked_at = 0.0

_FTS_SUCCESS_TTL = 300
_FTS_FAILURE_TTL = 30
_fts_available = None
_fts_success_checked_at = 0.0
_fts_failure_checked_at = 0.0

# Fallback counters — observable via /metrics. Incremented when the NumPy
# fallback path runs instead of sqlite-vec, or when the FTS5 query throws
# OperationalError and returns empty. An operator seeing these climb in
# production has the signal that the intended fast path is silently degraded.
_search_vec_fallback_total = 0
_search_fts_skip_total = 0


async def _check_vec_available(conn):
    """Check if sqlite-vec extension is loaded and photos_vec is populated.

    Caches True for 5 min (cheap re-use), re-probes False every 30 s
    (limits the fallback-pinned window after a transient failure).
    Emits a single WARN on True→False transition; subsequent failures
    within the TTL window are silent so logs don't flood.
    """
    import time
    global _vec_available, _vec_success_checked_at, _vec_failure_checked_at
    now = time.monotonic()
    if _vec_available is True and (now - _vec_success_checked_at) < _VEC_SUCCESS_TTL:
        return True
    if _vec_available is False and (now - _vec_failure_checked_at) < _VEC_FAILURE_TTL:
        return False

    previous = _vec_available

    if not HAS_SQLITE_VEC:
        _vec_available = False
        _vec_failure_checked_at = now
        if previous is True:
            logger.warning("sqlite-vec became unavailable — falling back to NumPy")
        return False

    try:
        cur = await conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='photos_vec'"
        )
        row = await cur.fetchone()
        await cur.close()
        if not row or row[0] == 0:
            _vec_available = False
            _vec_failure_checked_at = now
            if previous is True:
                logger.warning(
                    "sqlite-vec became unavailable (photos_vec missing) — falling back to NumPy"
                )
            return False
        cur = await conn.execute("SELECT 1 FROM photos_vec LIMIT 1")
        exists = await cur.fetchone()
        await cur.close()
        if exists is not None:
            _vec_available = True
            _vec_success_checked_at = now
            if previous is False:
                logger.info("sqlite-vec recovered — /api/search now using vec0 KNN")
            return True
        _vec_available = False
        _vec_failure_checked_at = now
        if previous is True:
            logger.warning(
                "sqlite-vec became unavailable (photos_vec empty) — falling back to NumPy"
            )
        return False
    except sqlite3.Error:
        _vec_available = False
        _vec_failure_checked_at = now
        if previous is True:
            logger.warning(
                "sqlite-vec became unavailable (query error) — falling back to NumPy",
                exc_info=True,
            )
        return False


def _stored_embedding_dim() -> Optional[int]:
    """Majority embedding dimension among the first embedded rows (None if none).

    SAMPLED, not exhaustive. The unbounded form -- `GROUP BY` over every row --
    plans as `SCAN photos` plus two temp b-trees and took 1.0s warm (far worse
    cold) on a 126k-row library, and `/api/config` reaches this on anonymous
    client bootstrap. Only a MIXED-dimension library can answer differently
    from a full count, and `_EMBEDDING_DIM_SAMPLE` rows settle that vote long
    before the tail matters.

    `LENGTH()` is computed INSIDE the subquery so the sample never materializes
    the embedding blobs themselves.
    """
    from api.database import get_db

    try:
        with get_db() as conn:
            row = conn.execute(
                "SELECT n FROM ("
                " SELECT LENGTH(clip_embedding) AS n FROM photos"
                " WHERE clip_embedding IS NOT NULL LIMIT ?"
                ") GROUP BY n ORDER BY COUNT(*) DESC LIMIT 1",
                (_EMBEDDING_DIM_SAMPLE,),
            ).fetchone()
    except sqlite3.Error:
        return None
    return row[0] // 4 if row and row[0] else None


def _reset_clip_config_cache():
    """Drop the resolved `models.clip`/`clip_legacy` block.

    The block is derived from `scoring_config.json`, so `api.config.reload_config`
    calls this. Without it a reload that changes `models.*` keeps serving the
    pre-reload search threshold from `/api/config` and `/api/search` until the
    process restarts, while every other key of the same file goes live at once --
    the exact stale-generation split `reload_config` refills its dicts in place
    to avoid.

    The loaded encoder is deliberately left alone: most reloads (a password
    change, a weight edit) cannot invalidate it, and dropping it would re-pay a
    model load for nothing.
    """
    global _clip_config_cache
    with _clip_config_lock:
        _clip_config_cache = None


def _reset_text_encoder_cache():
    """Clear the loaded text encoder, the resolved-config cache and the candidate cache together.

    Must be called wherever the next encoder may be another model, so a
    `_resolve_clip_config()` answer, or a candidate set ranked by the old
    encoder, never outlives the encoder it was resolved for. Giving back the
    memory of an idle encoder, or leaving a full graphics card, loads the same
    model again and keeps both caches.
    """
    global _text_encoder
    with _text_encoder_lock:
        _text_encoder = None
    _reset_clip_config_cache()
    with _candidates_lock:
        _candidates_cache.clear()


def _resolve_clip_config() -> dict:
    """Resolve the `models.clip`/`clip_legacy` block matching the stored embeddings.

    Model-free, and torch-free on every path a real library takes.

    Query vectors must live in the SAME space as the stored ones, so the
    stored embedding dimension -- not the box's hardware -- is the primary
    key for this lookup: a CLIP-768 library on a 16gb/SigLIP box must still
    be searched with the 768-dim tower. When exactly one configured model
    block carries that dimension, it wins outright and nothing else needs
    resolving.

    Only when the dimension cannot decide -- an empty library, or a stored
    dimension that zero or several blocks claim -- does this fall back to
    the active VRAM profile. That fallback is why the import below is local:
    `vram_profile` ships as "auto", whose resolution probes the GPU and
    therefore imports torch. `/api/config` reads this through
    `search_threshold_default()` on anonymous client bootstrap and was
    torch-free before; keeping the common path off that branch is what stops
    a ~8s first-paint stall and torch's RSS on CPU-only installs.

    The cache is KEYED ON THE STORED DIMENSION rather than holding a bare
    block, and that is what lets the embedding-less answer be cached too: it
    is reused only while the library still has no embeddings, and re-resolves
    the moment the first one lands. Caching it unkeyed would freeze the
    profile's default for the life of a process whose `/api/config` was hit
    before any scan; not caching it at all -- the first shape this took --
    put the torch branch on EVERY anonymous bootstrap of a fresh install,
    which is the one library guaranteed to have no embeddings yet.

    The double-checked lock matters because `/api/config` is a sync `def`, so
    FastAPI dispatches it to a 40-thread pool: an unguarded check-then-set let
    a reload storm start one independent resolution per thread.
    """
    global _clip_config_cache

    stored_dim = _stored_embedding_dim()
    cached = _clip_config_cache
    if cached is not None and cached[0] == stored_dim:
        return cached[1]

    with _clip_config_lock:
        cached = _clip_config_cache
        if cached is not None and cached[0] == stored_dim:
            return cached[1]
        resolved = _resolve_clip_config_uncached(stored_dim)
        _clip_config_cache = (stored_dim, resolved)
        return resolved


def _resolve_clip_config_uncached(stored_dim: Optional[int]) -> dict:
    """The resolution itself; `_resolve_clip_config` owns the caching rules."""
    config = server_scoring_config()

    matches = []
    if stored_dim:
        model_config = config.get_model_config()
        matches = [block for block in model_config.values()
                   if isinstance(block, dict) and block.get('embedding_dim') == stored_dim]
        if len(matches) == 1:
            return matches[0]

    config.check_vram_profile_compatibility(verbose=False)
    clip_config = config.get_clip_config()

    if stored_dim and clip_config.get('embedding_dim') != stored_dim:
        logger.warning(
            "Stored embeddings are %d-dim but %s configured model block matches; "
            "semantic search will likely return nothing",
            stored_dim, "no" if not matches else "more than one",
        )
    return clip_config


def search_threshold_default() -> float:
    """The active encoder's calibrated semantic-search cosine threshold, as a 0-1 fraction.

    Distinct from `tag_threshold_percent` (the tag-match threshold) --
    no fallback to it under any circumstance. The `15` here is not a silent
    paper-over of a broken config: it is the value `get_model_config()`'s
    in-code default `clip` block (ViT-L-14) already carries, so a config with
    no `models` section at all -- `MINIMAL_SCORING_CONFIG` in tests, or a
    hand-written minimal install -- keeps gating exactly where it does today
    instead of raising from a request handler.

    `search_threshold_percent` (on both `models.clip` and `models.clip_legacy`)
    is meant to be a WHOLE NUMBER 0-50 and is never validated -- there is no
    `models` property in `config/scoring_config.schema.json` at all -- so this
    coerces rather than trusts. `null` or a quoted `"5"` are both plausible
    hand-edits, and a bare `/ 100` raised `TypeError` from inside
    `/api/config`, which has no `try` of its own: a config typo that should
    have broken only semantic search 500'd the whole anonymous bootstrap.

    A fractional value (e.g. `7.5`) resolves and gates exactly here, and
    reaches the server unrounded as long as the gallery's slider is untouched
    -- the client seeds `Math.round(... * 100)` for DISPLAY but sends nothing
    until the value differs from that seed. Once dragged, the percent the user
    chose is what gates, so a fractional default is observable only until the
    first drag. A value above 50 is likewise unreachable from the slider once
    the user touches it.
    """
    raw = _resolve_clip_config().get('search_threshold_percent', 15)
    try:
        percent = float(raw)
    except (TypeError, ValueError):
        logger.warning(
            "models.*.search_threshold_percent is %r, not a number; gating at 15%% instead", raw,
        )
        percent = 15.0
    return min(max(percent, 0.0), 100.0) / 100


def _build_text_encoder(clip_config, device):
    """Load the text encoder that ``clip_config`` names onto ``device``."""
    import torch

    from utils.device import clear_device_cache
    from utils.system_memory import release_freed_heap
    backend = clip_config.get('backend', 'open_clip')
    model_name = clip_config.get('model_name')
    if backend == 'transformers':
        # The text half only, in the scan's fp16 on CUDA. Everywhere else fp32, whatever the checkpoint holds.
        from utils.siglip import load_siglip_text_encoder
        logger.info(f"Loading SigLIP text encoder: {model_name}")
        model = load_siglip_text_encoder(model_name, device, dtype=None if device == 'cuda' else torch.float32)
    else:
        backend = 'open_clip'
        import open_clip
        pretrained = clip_config.get('pretrained', 'openai')
        logger.info(f"Loading CLIP text encoder: {model_name}")
        model, _, _ = open_clip.create_model_and_transforms(model_name, pretrained=pretrained, device=device)
        model.eval()
        # A query only uses the text half. Dropped after the load rather than
        # built on the CPU first, which would hold model and checkpoint in RAM.
        del model.visual
        clear_device_cache(device)
        # A second load takes its tensors from the heap, where the dropped half would stay.
        release_freed_heap()
    return {'backend': backend, 'model': model, 'model_name': model_name, 'device': device}


def _load_text_encoder(mps_deadline=None):
    """Load and cache the text encoder matching the stored embeddings."""
    global _text_encoder, _card_full_until
    card_full = _card_full_until is not None and time.monotonic() < _card_full_until
    if _text_encoder is not None and (card_full or _card_full_until is None):
        return _text_encoder

    clip_config = _resolve_clip_config()

    from utils.device import get_device, is_out_of_memory_error
    device = 'cpu' if card_full else get_device()
    kept = _text_encoder  # The CPU encoder that works, when the card is only tried again.

    wait = _MPS_WAIT_SECONDS if mps_deadline is None else max(0, mps_deadline - time.monotonic())
    # Off MPS a search waits for its turn to load. A new try of the card waits for nobody: 0 has long passed.
    load_deadline = 0 if kept else mps_deadline
    try:
        with (accelerator_lock(device, 0 if kept else wait),
              model_load(load_deadline, transformers=clip_config.get('backend') == 'transformers')):
            try:
                _text_encoder = _build_text_encoder(clip_config, device)
                if not card_full:
                    _card_full_until = None
                return _text_encoder
            except AcceleratorBusy:
                raise
            except Exception as ex:
                if kept is None and (device == 'cpu' or not is_out_of_memory_error(ex)):
                    raise
                _use_cpu_for_a_while(device, ex)
            # After the except block, which drops the exception and the half-loaded model with it.
            _clear_card(device)
            if kept is None:
                _text_encoder = _build_text_encoder(clip_config, 'cpu')
    except AcceleratorBusy:
        if kept is None:
            raise
    return _text_encoder


def _use_cpu_for_a_while(device, reason):
    """Leave the card alone until ``_CARD_RETRY_SECONDS`` have passed."""
    global _card_full_until
    _card_full_until = time.monotonic() + _CARD_RETRY_SECONDS
    # Formatted here: a log record that kept the exception would keep the model it was raised in.
    logger.warning(f"The search encoder cannot use {device} now, using the CPU: {reason}")


def _clear_card(device):
    """Give back what an encoder held on ``device``, also if reference cycles still hold it."""
    from utils.device import clear_device_cache
    gc.collect()
    clear_device_cache(device)


def _leave_full_card(device, reason):
    """Drop an encoder that ran out of memory on ``device``; the next load takes the CPU."""
    global _text_encoder
    with _text_encoder_lock, accelerator_lock(device, _MPS_WAIT_SECONDS):
        if _text_encoder is not None and _text_encoder['device'] == device:
            _use_cpu_for_a_while(device, reason)
            _text_encoder = None
        _clear_card(device)


def _drop_text_encoder():
    global _text_encoder
    _text_encoder = None


text_encoder_model = register_idle_model(
    'search encoder', lambda: _text_encoder and _text_encoder['device'], _drop_text_encoder)


def _encode_text(query: str) -> np.ndarray:
    """Encode a single text query into a normalized embedding vector (1D)."""
    return _encode_texts([query])[0]


@text_encoder_model.use()
def _encode_texts(queries: list[str]) -> np.ndarray:
    """Encode a batch of text queries into normalized embeddings.

    Returns a (N, D) float32 array, L2-normalized along the last axis.
    Delegates entirely to `models.tagger.encode_text_prompts` — the single
    place the SigLIP `max_length=64` padding rule (dynamic padding collapses
    similarities to noise) is allowed to live, per that function's own
    docstring. No partial re-implementation is kept here "for speed."
    """
    from utils.device import is_out_of_memory_error

    enc, deadline = _ready_text_encoder()
    device = enc['device']
    embeddings = reason = None
    try:
        embeddings = _run_text_encoder(enc, queries, deadline)
    except Exception as ex:
        if device == 'cpu' or not is_out_of_memory_error(ex):
            raise
        reason = str(ex)
    # After the except block, which drops the exception and its hold on the encoder.
    del enc
    if embeddings is None:
        _leave_full_card(device, reason)
        return _encode_texts(queries)
    if device != 'cpu' and _card_full_until is not None:
        # Another search left the card meanwhile: only now can its memory be given back.
        with suppress(AcceleratorBusy), accelerator_lock(device, _MPS_WAIT_SECONDS):
            _clear_card(device)
    return embeddings


def _ready_text_encoder():
    """The loaded encoder, and until when its caller may wait for MPS (None: no limit yet)."""
    from utils.device import get_device

    cached = _text_encoder
    device = cached['device'] if cached is not None else get_device()
    deadline = time.monotonic() + _MPS_WAIT_SECONDS if str(device).startswith('mps') else None
    wait = -1 if deadline is None else max(0, deadline - time.monotonic())
    if not _text_encoder_lock.acquire(timeout=wait):
        raise AcceleratorBusy('MPS is busy loading the search encoder')
    try:
        return _load_text_encoder(deadline), deadline
    finally:
        _text_encoder_lock.release()


def _run_text_encoder(enc, queries, deadline):
    from models.tagger import encode_text_prompts

    wait = _MPS_WAIT_SECONDS if deadline is None else max(0, deadline - time.monotonic())
    with accelerator_lock(enc['device'], wait), model_run():
        text_features = encode_text_prompts(
            enc['model'], enc['model_name'], enc['backend'], enc['device'], list(queries)
        )
        return text_features.cpu().numpy().astype(np.float32)


@asynccontextmanager
async def _embedding_snapshot(conn):
    """Use one current file and read transaction for vectors, revision and visibility."""
    async with conn.execute("PRAGMA database_list") as cursor:
        databases = await cursor.fetchall()
    path = next(row[2] for row in databases if row[1] == 'main')
    if conn.in_transaction:
        # The caller owns this transaction, including its uncommitted edits.
        yield conn, None, False
        return
    if not path:
        # Memory databases have no durable revision. The caller must own this
        # connection while searching; keep its reads coherent without caching.
        await conn.execute('BEGIN')
        try:
            yield conn, None, False
        finally:
            await conn.rollback()
        return
    # database_list names the current pathname, not necessarily the file held by
    # an older request connection. BEGIN keeps both subsequent reads on this inode.
    async with aiosqlite.connect(read_only_uri(path), uri=True) as reader:
        reader.row_factory = aiosqlite.Row
        await reader.execute('BEGIN')
        try:
            row = None
            try:
                async with reader.execute(GENERATION_SQL, TRIGGER_NAMES) as cursor:
                    row = await cursor.fetchone()
            except sqlite3.OperationalError as error:
                # Older read-only databases have no revision schema. Read them
                # uncached; never migrate or seed state while serving a search.
                if 'no such table' not in str(error).lower() and 'no such column' not in str(error).lower():
                    raise
            async with reader.execute('PRAGMA schema_version') as cursor:
                current = generation(row, (await cursor.fetchone())[0])
            # A legacy/rebuilt photos table may have lost one tracking trigger.
            # Without the complete tracking set, later writes cannot invalidate.
            cacheable = current is not None
            yield reader, (path, current) if cacheable else None, cacheable
        finally:
            await reader.rollback()


def _build_embedding_matrix(rows, dimension):
    """Decode ``rows`` into a stacked unit-vector matrix and its paths (worker thread)."""
    from utils.embedding import bytes_to_normalized_embedding

    paths = []
    embeddings = []
    for row in rows:
        try:
            emb = bytes_to_normalized_embedding(row['clip_embedding'], dim=dimension)
        except (TypeError, ValueError):
            # One malformed vector must not make the permitted cohort
            # unavailable to otherwise valid searches.
            continue
        if emb is not None and np.isfinite(emb).all():
            paths.append(row['path'])
            embeddings.append(emb)
    if not embeddings:
        return None, []
    return np.stack(embeddings, axis=0), paths


async def _load_snapshot_embedding_matrix(reader, key, dimension, *, cacheable, vis_sql, vis_params, cohort_key):
    """Share a matrix only under a key read inside the trusted read snapshot."""
    global _embedding_cache
    if dimension <= 0:
        raise ValueError('embedding dimension must be positive')
    key = (key, dimension, cohort_key)
    # Serialize misses across databases so concurrent requests do
    # not multiply the BLOB rows and matrix construction's peak memory.
    async with _embedding_cache_lock:
        if cacheable and _embedding_cache and _embedding_cache['key'] == key:
            return _embedding_cache['matrix'], _embedding_cache['paths']

        async def read_rows(reader):
            async with reader.execute(
                f"SELECT path, clip_embedding FROM photos WHERE clip_embedding IS NOT NULL AND ({vis_sql})",
                vis_params,
            ) as cur:
                return await cur.fetchall()

        rows = await read_rows(reader)

        # Numpy work is CPU-bound — push it off the event loop. For 100k photos
        # this can be ~50ms which is meaningful at moderate concurrency.
        # Cancelling to_thread's await cannot stop the worker. Keep the lock
        # until it finishes, even if the request is cancelled repeatedly, so
        # the next miss cannot overlap a still-allocating matrix build.
        build = asyncio.create_task(asyncio.to_thread(_build_embedding_matrix, rows, dimension))
        cancelled = False
        while True:
            try:
                matrix, paths = await asyncio.shield(build)
                break
            except asyncio.CancelledError:
                if build.cancelled():  # event-loop shutdown also cancels workers
                    raise
                cancelled = True
        if cacheable:
            # Key from BEFORE the SELECT: a concurrent commit can never stamp
            # an older matrix with the new generation.
            _embedding_cache = {'matrix': matrix, 'paths': paths, 'key': key}
        if cancelled:
            raise asyncio.CancelledError
        return matrix, paths


def _visible_path_fingerprint(paths):
    """Identify an effective cohort without retaining a second set of its paths."""
    digest = hashlib.sha256()
    for path in sorted(paths):
        encoded = path.encode('utf-8')
        digest.update(len(encoded).to_bytes(8, 'big'))
        digest.update(encoded)
    return digest.hexdigest()


async def _visible_embedding_paths(reader, vis_sql, vis_params):
    async with reader.execute(f"SELECT path FROM photos WHERE {vis_sql}", vis_params) as cursor:
        return {row[0] for row in await cursor.fetchall()}


async def _search_numpy(conn, text_emb, threshold, vis_sql, vis_params) -> dict:
    """Every visible photo whose cosine similarity reaches ``threshold``, by NumPy (async)."""
    async with _embedding_snapshot(conn) as (reader, key, cacheable):
        # Authorization precedes vector reads and allocation. A restricted
        # account must not build private vectors, even on its first cold search.
        visible = None
        cohort_key = None
        if vis_sql != '1=1':
            visible = await _visible_embedding_paths(reader, vis_sql, vis_params)
            if not visible:
                return {}
            cohort_key = await asyncio.to_thread(_visible_path_fingerprint, visible)
        matrix, paths = await _load_snapshot_embedding_matrix(
            reader, key, text_emb.shape[0], cacheable=cacheable,
            vis_sql=vis_sql, vis_params=vis_params, cohort_key=cohort_key)
        if matrix is None or len(paths) == 0:
            return {}
        if text_emb.shape[0] != matrix.shape[1]:
            return {}

    # Matmul is CPU-bound; offload from event loop.
    def _compute():
        similarities = matrix @ text_emb
        mask = similarities >= threshold
        if not mask.any():
            return {}
        indices = np.where(mask)[0]
        if visible is not None:
            indices = np.array([index for index in indices if paths[index] in visible], dtype=np.intp)
        return {paths[i]: float(similarities[i]) for i in indices}

    return await asyncio.to_thread(_compute)


async def _gone_paths(conn) -> frozenset:
    """Paths Facet recorded as gone from disk (trashed, moved or missing)."""
    if not is_file_state_available():
        return frozenset()
    cur = await conn.execute("SELECT photo_path FROM photo_file_state")
    rows = await cur.fetchall()
    await cur.close()
    return frozenset(row[0] for row in rows)


async def _has_fts(conn):
    """Check if the photos_fts table exists, split-TTL cached.

    Caches True for 5 min, False for 30 s. Emits a single WARN on
    True→False transition so the first failure is loud.
    """
    import time
    global _fts_available, _fts_success_checked_at, _fts_failure_checked_at
    now = time.monotonic()
    if _fts_available is True and (now - _fts_success_checked_at) < _FTS_SUCCESS_TTL:
        return True
    if _fts_available is False and (now - _fts_failure_checked_at) < _FTS_FAILURE_TTL:
        return False

    previous = _fts_available

    try:
        cur = await conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='photos_fts'"
        )
        row = await cur.fetchone()
        await cur.close()
        if row is not None:
            _fts_available = True
            _fts_success_checked_at = now
            if previous is False:
                logger.info("photos_fts table recovered — BM25 text search re-enabled")
            return True
        _fts_available = False
        _fts_failure_checked_at = now
        if previous is True:
            logger.warning("photos_fts table missing — text search will skip BM25")
        return False
    except sqlite3.OperationalError:
        _fts_available = False
        _fts_failure_checked_at = now
        if previous is True:
            logger.warning(
                "photos_fts query error — text search will skip BM25",
                exc_info=True,
            )
        return False


async def _fts_search(conn, query, limit, scope=None, on_disk=False, vis_sql='1=1', vis_params=(), gone=frozenset()):
    """Run FTS5 search and return {path: normalized_score} dict (async).

    BM25 rank values are negative (lower = better match). A score is the rank as a
    share of the best one: 1.0 for the best match, above 0 for every other, and the
    same whatever ``limit`` is. Best first, equal ranks by path.

    When ``scope == 'text'`` the MATCH is restricted to the text-bearing
    columns (OCR text + AI captions) using FTS5 column filters, so a query
    only hits words found *in* the image or its caption — not filenames,
    camera models, or tags.

    ``on_disk`` leaves gone photos out inside the query, so they never take a
    slot of ``limit``; ``gone`` keeps them, but the best rank is that of a photo on disk.
    ``vis_sql`` leaves out photos the caller may not see: a hidden photo takes no place
    in the list and does not set the best rank; the word statistics behind the ranks are
    those of the library.
    """
    # Sanitize the raw user text into a safe FTS5 expression (shared with the
    # gallery search): unbalanced parens/quotes or a bare NOT would otherwise
    # raise OperationalError and silently degrade the endpoint. ``None`` means
    # no safe token survived, so match nothing.
    from api.routers.gallery import _fts5_query_from
    safe_query = _fts5_query_from(query)
    if not safe_query:
        return {}
    if scope == 'text':
        # FTS5 column-filter syntax: {col1 col2} : query
        match_expr = f"{{caption caption_translated ocr_text}} : ({safe_query})"
    else:
        match_expr = safe_query
    gone_filter = f" AND {path_on_disk_sql('photos.path')}" if on_disk and is_file_state_available() else ''
    try:
        cur = await conn.execute(
            "SELECT photos.path, f.rank FROM photos_fts f CROSS JOIN photos ON photos.rowid = f.rowid "
            f"WHERE f.photos_fts MATCH ?{gone_filter} AND ({vis_sql}) ORDER BY f.rank, photos.path LIMIT ?",
            (match_expr, *vis_params, limit)
        )
        rows = await cur.fetchall()
        await cur.close()
    except sqlite3.OperationalError:
        global _search_fts_skip_total
        _search_fts_skip_total += 1
        return {}

    if not rows:
        return {}

    best_rank = next((row['rank'] for row in rows if row['path'] not in gone), rows[0]['rank'])
    return {row['path']: min(1.0, row['rank'] / best_rank) if best_rank else 1.0 for row in rows}


async def _manual_tag_search(conn, query, vis_sql, vis_params) -> set:
    """Paths of the photos whose manual tag equals the whole normalized query.

    Manual tags are not in the FTS index, so this runs as its own query and
    never depends on FTS5 being available. A hit is listed before every photo
    without the tag (see ``_mix``). The match is phrase
    equality (the stored form of a tag), a documented limitation next to the
    token-AND FTS match. Visibility-scoped like every other count or list.
    """
    if not is_manual_tags_available(conn):
        return set()
    try:
        tag = normalize_manual_tag(query)
    except ManualTagError:
        return set()
    cur = await conn.execute(
        "SELECT DISTINCT photo_path FROM photo_manual_tags "
        f"WHERE tag = ? AND photo_path IN (SELECT path FROM photos WHERE {vis_sql})",
        [tag, *vis_params],
    )
    rows = await cur.fetchall()
    await cur.close()
    return {row[0] for row in rows}


# How much cosine similarity the best text match of a query is worth, per embedding size.
# Raw cosines are small and each encoder has its own scale, so the value was measured for each
# of the two shipped encoders. It is fixed, not taken from the result list: that would make a
# photo's score depend on the other results.
_TEXT_WORTH = {1152: 0.07, 768: 0.15}
_TEXT_WORTH_DEFAULT = 0.15

# A word that looks like a name, a model or a date (IMG_0412, 85mm, D850, 2024), not a count ("2 dogs").
_NAME_LIKE = re.compile(r'\d{3}|[^\W\d_]\d|\d[^\W\d_]')


def _mix(query: str, embedding: dict, text: dict, tagged: set, dimension: int, floor: float) -> dict:
    """One relevance score per photo from its cosine, its text score and an exact manual tag.

    ``floor`` is the cosine that counts as no picture match at all, so a photo found by its
    text alone is not rated below one that barely passes the threshold. No picture looks like
    a file name, a camera model or a date, yet the encoders give many photos a fair cosine for
    one, so for a query with such a word every text match comes before every picture match. An
    exact manual tag comes before both. Each score depends on the photo and the query only,
    never on how many results are asked for.
    """
    worth = _TEXT_WORTH.get(dimension, _TEXT_WORTH_DEFAULT)
    # A cosine is at most 1, so 1 lifts a photo above every other one without it.
    text_first = 1.0 if _NAME_LIKE.search(query) else 0.0
    scores = {}
    for path in embedding.keys() | text.keys() | tagged:
        score = embedding[path] - floor if path in embedding else 0.0
        if path in tagged:
            score += 1.0 + text_first + worth
        elif path in text:
            score += text_first + worth * text[path]
        scores[path] = score
    return scores


# sqlite-vec's vec0 KNN refuses k above 4096.
_VEC_KNN_MAX_K = 4096
_CANDIDATES_CACHE_SIZE = 4
_CANDIDATES_CACHE_TTL = 120.0
_candidates_cache: "OrderedDict[tuple, tuple[float, Candidates]]" = OrderedDict()
_candidates_lock = threading.Lock()


@dataclass(frozen=True)
class Candidates:
    """The photos a semantic query passes, best first through ``ordered_json(True)``.

    ``blended`` maps every one of them to its relevance score, ``embedding`` those whose
    picture reaches the threshold to their cosine.
    """
    embedding: dict
    blended: dict
    paths_json: str
    _ordered_json: dict = field(default_factory=dict, compare=False, repr=False)

    def ordered_json(self, descending: bool) -> str:
        """JSON array of the candidate paths by blended similarity, ties broken by path ASC.

        ``descending`` is best first; otherwise least relevant first. Built on first use per
        direction and kept with the cached candidates, so later pages skip the sort.
        """
        cached = self._ordered_json.get(descending)
        if cached is None:
            sign = -1.0 if descending else 1.0
            ranked = sorted(self.blended.items(), key=lambda item: (sign * item[1], item[0]))
            cached = json.dumps([path for path, _ in ranked])
            self._ordered_json[descending] = cached
        return cached


# Candidates in similarity order, probed by primary key: the outer loop is the ordered array,
# so ``ORDER BY sem.pos`` needs no sort and each row costs one photos PK lookup.
# json_each exposes a ``path`` column that would make the gallery's bare ``path`` ambiguous,
# hence the renaming subquery; ordering by its rowid (array position) is what avoids a temp B-tree.
RELEVANCE_FROM = "(SELECT rowid AS pos, value AS sem_path FROM json_each(?)) AS sem CROSS JOIN "
RELEVANCE_CLAUSE = "photos.path = sem.sem_path"


async def _vec_declared_dim_async(conn) -> Optional[int]:
    """Dimension ``photos_vec`` was declared with (``embedding float[N]``), None if unreadable."""
    cur = await conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='photos_vec'")
    row = await cur.fetchone()
    await cur.close()
    match = re.search(r'float\s*\[\s*(\d+)\s*\]', row[0], re.IGNORECASE) if row and row[0] else None
    return int(match.group(1)) if match else None


# The distance limit keeps out rows without a distance (a zero or NaN vector). Unlimited, such a row
# at the start of a vec0 chunk makes the KNN drop nearer rows, and nothing in the result shows it.
_VEC_KNN = "SELECT path, distance FROM photos_vec WHERE embedding MATCH ? AND k = ? AND distance <= ?"
_VEC_LIMIT_TOLERANCE = 1e-6  # distances are 32-bit; the exact threshold is applied to the result
_VEC_SCAN = "SELECT path, vec_distance_cosine(embedding, ?) AS distance FROM photos_vec"
# The outer loop is the list of paths, each one key lookup: ``path IN (...)`` reads the whole table.
_VEC_BY_PATH = ("SELECT v.path, vec_distance_cosine(v.embedding, ?) AS distance "
                "FROM json_each(?) AS wanted CROSS JOIN photos_vec v ON v.path = wanted.value")


async def _vec_limits_knn(conn) -> bool:
    """Whether sqlite-vec applies ``distance <= ?`` inside the KNN: 0.1.6 only filters its result."""
    cur = await conn.execute("SELECT vec_version()")
    row = await cur.fetchone()
    await cur.close()
    version = re.fullmatch(r'v(\d+)\.(\d+)\.(\d+)', row[0])
    return version is not None and tuple(map(int, version.groups())) >= (0, 1, 7)


async def _vec_similarities(conn, sql, params) -> dict:
    """The rows as {path: similarity}, without those that have none: a zero or NaN vector."""
    cur = await conn.execute(sql, params)
    rows = await cur.fetchall()
    await cur.close()
    return {r['path']: 1.0 - r['distance'] for r in rows if r['distance'] is not None}


async def _vec_threshold_set(conn, text_emb, threshold, floor, others) -> dict:
    """Every ``photos_vec`` row whose cosine similarity reaches ``threshold``, as {path: similarity}.

    The rows of ``others`` (paths) come in from the lower ``floor`` on.

    KNN down to ``floor`` first: below k (vec0's 4096 ceiling) rows it is complete. A full one
    still holds every row that reaches ``threshold`` when its last row does not, and only the
    ``others`` it lacks are looked up by path. Otherwise, or when sqlite-vec cannot limit a KNN,
    the full scan computes the distance once per row. A query whose dimension differs from the
    index's is an empty set (vec0 raises on it).
    """
    declared = await _vec_declared_dim_async(conn)
    if declared is not None and declared != text_emb.shape[0]:
        return {}
    query_bytes = text_emb.tobytes()
    similarities = None
    if await _vec_limits_knn(conn):
        similarities = await _vec_similarities(
            conn, _VEC_KNN, [query_bytes, _VEC_KNN_MAX_K, 1.0 - floor + _VEC_LIMIT_TOLERANCE])
    full = similarities is not None and len(similarities) >= _VEC_KNN_MAX_K
    if similarities is None or (full and min(similarities.values()) >= threshold):
        similarities = await _vec_similarities(conn, _VEC_SCAN, [query_bytes])
    elif full and floor < threshold and (missing := others - similarities.keys()):
        similarities |= await _vec_similarities(conn, _VEC_BY_PATH, [query_bytes, json.dumps(list(missing))])
    return {path: similarity for path, similarity in similarities.items()
            if similarity >= threshold or (similarity >= floor and path in others)}


def _candidates_lookup(key) -> Optional[Candidates]:
    with _candidates_lock:
        hit = _candidates_cache.get(key)
        if hit is None:
            return None
        if time.monotonic() - hit[0] > _CANDIDATES_CACHE_TTL:
            del _candidates_cache[key]
            return None
        _candidates_cache.move_to_end(key)
        return hit[1]


def _candidates_store(key, candidates: Candidates) -> None:
    with _candidates_lock:
        _candidates_cache[key] = (time.monotonic(), candidates)
        _candidates_cache.move_to_end(key)
        while len(_candidates_cache) > _CANDIDATES_CACHE_SIZE:
            _candidates_cache.popitem(last=False)


def _candidate_model_key() -> tuple:
    block = _resolve_clip_config()
    return (block.get('model_name'), block.get('embedding_dim'))


def _ranked_candidates(query, cosines, text, tagged, dimension, floor, threshold) -> Candidates:
    """Mix and sort a complete result. Slow for a large library, so never on the event loop."""
    embedding = {path: cosine for path, cosine in cosines.items() if cosine >= threshold}
    kept = {path: cosine for path, cosine in cosines.items() if path in embedding or path in text or path in tagged}
    blended = _mix(query, kept, text, tagged, dimension, floor)
    candidates = Candidates(embedding, blended, json.dumps(list(blended)))
    candidates.ordered_json(True)
    return candidates


async def semantic_candidates(conn, q: str, threshold: Optional[float], user_id: Optional[str]) -> Candidates:
    """The uncapped set of photos a semantic query passes, for ``/api/search`` and the gallery.

    Every photo whose picture reaches the threshold plus every FTS5 / manual-tag hit, with no
    result cap; the caller filters, sorts and cuts it. The NumPy, FTS5 and manual-tag searches
    leave out photos the user may not see; the sqlite-vec search does not, and gone photos are
    in the set, so the caller's WHERE must apply visibility and its file state. The threshold
    decides which photos come in by their picture alone and changes no score, unless it is
    below the encoder's default. The candidate cache stays per user while equal visible
    NumPy cohorts can share a matrix. Cached 120 s under
    ``(q, threshold, model, user_id, db_change_token)`` so later pages skip the encode and
    the scan. Raises ``AcceleratorBusy`` / whatever the encoder raises; never returns a
    partial set.
    """
    default_threshold = await asyncio.to_thread(search_threshold_default)
    resolved = default_threshold if threshold is None else threshold
    model_key = await asyncio.to_thread(_candidate_model_key)
    token = await asyncio.to_thread(db_change_token, str(_database.DEFAULT_DB_PATH))
    key = (q, resolved, model_key, user_id, token)
    cached = _candidates_lookup(key)
    if cached is not None:
        return cached
    # Plain visibility: the caller's WHERE applies its own file_state filter,
    # which may ask for gone photos too.
    vis_sql, vis_params = get_visibility_clause(user_id)
    text_emb = await asyncio.to_thread(_encode_text, q)
    floor = min(resolved, default_threshold)
    fts: dict[str, float] = {}
    if await _has_fts(conn):
        fts = await _fts_search(conn, q, -1, vis_sql=vis_sql, vis_params=vis_params, gone=await _gone_paths(conn))
    tagged = await _manual_tag_search(conn, q, vis_sql, vis_params)
    if await _check_vec_available(conn):
        cosines = await _vec_threshold_set(conn, text_emb, resolved, floor, fts.keys() | tagged)
    else:
        global _search_vec_fallback_total
        _search_vec_fallback_total += 1
        cosines = await _search_numpy(conn, text_emb, floor, vis_sql, vis_params)
    candidates = await asyncio.to_thread(
        _ranked_candidates, q, cosines, fts, tagged, text_emb.shape[0], floor, resolved)
    _candidates_store(key, candidates)
    return candidates


@router.get("/api/search", response_model=PhotoSearchResponse, response_model_exclude_unset=True)
async def api_search(
    request: Request,
    q: str = Query(..., min_length=1, max_length=500),
    limit: int = Query(50, ge=1, le=200),
    threshold: Optional[float] = Query(None, ge=0.0, le=1.0),
    scope: str = Query('', description="'text' restricts to OCR/caption text only"),
    path_prefix: FolderPrefix = None,
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Semantic text-to-image search using CLIP/SigLIP cosine similarity (async).

    Text encoding (`_encode_text`) is a synchronous GPU/CPU call; we run it in
    a worker thread so it never blocks the event loop. All DB I/O uses
    aiosqlite via get_async_db().

    ``scope='text'`` restricts results to FTS5 matches in the OCR/caption text
    columns and skips the embedding search entirely, so the query behaves as a
    literal "find words in the image / its caption" lookup.

    ``path_prefix`` keeps the photos of one folder. It applies before the ``limit`` cut, but not
    to the semantic candidates, which are cached for the next folder too.

    ``threshold`` is optional: omitted, it resolves to the active encoder's
    `models.*.search_threshold_percent` (via `search_threshold_default()`) —
    never to a single global constant. An explicit value (including `0.0`)
    always overrides the resolved default. The resolution itself only runs
    when an embedding search actually happens (``scope != 'text'``), so a
    text-only query never pays for the stored-embedding-dim scan.
    """
    text_only = scope == 'text'
    if not VIEWER_CONFIG.get('features', {}).get('show_semantic_search', True):
        return {'photos': [], 'total': 0, 'query': q, 'error': 'Semantic search is disabled'}

    try:
        async with get_async_db() as conn:
            user_id = user.user_id if user else None
            vis_sql, vis_params = get_visibility_clause(user_id)
            folder_sql, folder_params = folder_filter_clause(path_prefix)
            if folder_sql:
                vis_sql, vis_params = f'({vis_sql}) AND {folder_sql}', [*vis_params, *folder_params]
            from_clause, from_params = get_photos_from_clause(user_id)
            # build_photo_select_columns(conn=None) reads the lifespan-warmed
            # cache, safe to call from this aiosqlite context.
            select_cols = build_photo_select_columns(conn=None, user_id=user_id)

            scores: dict[str, float] = {}
            embedding_scores: dict[str, float] = {}
            if not text_only:
                candidates = await semantic_candidates(conn, q, threshold, user_id)
                scores, embedding_scores = candidates.blended, candidates.embedding
                ranked = candidates.ordered_json(True)
            elif await _has_fts(conn):
                scores = await _fts_search(conn, q, limit, scope='text', on_disk=True,
                                           vis_sql=vis_sql, vis_params=vis_params)
                ranked = json.dumps(list(scores))

            if not scores:
                return {'photos': [], 'total': 0, 'query': q}

            # The semantic list is complete and cut here only; the text one is already cut in
            # ``_fts_search``. Both cuts come after photos the caller may not see and gone ones
            # are left out: they take no place, and a smaller ``limit`` gives the start of the list.
            cur = await conn.execute(
                f"SELECT {', '.join(select_cols)} FROM {RELEVANCE_FROM}{from_clause} "
                f"WHERE {RELEVANCE_CLAUSE} AND ({vis_sql}){on_disk_where()} ORDER BY sem.pos LIMIT ?",
                [ranked, *from_params, *vis_params, limit]
            )
            rows = await cur.fetchall()
            await cur.close()

            tags_limit = VIEWER_CONFIG['display']['tags_per_photo']
            photos = split_photo_tags(rows, tags_limit)
            await attach_capture_times_async(conn, photos)
            for photo in photos:
                photo['date_formatted'] = format_date(photo.get('date_taken'))
                photo['similarity'] = round(scores.get(photo['path'], 0), 4)
                # Present only when the picture itself reached the threshold (per
                # `exclude_unset`) — never written as `None`, which would put a
                # `null` on the wire instead of omitting the key for a text-only hit.
                if photo['path'] in embedding_scores:
                    photo['embedding_similarity'] = round(embedding_scores[photo['path']], 4)

            await attach_person_data_async(photos, conn)

            sanitize_float_values(photos)

            return {
                'photos': photos,
                'total': len(photos),
                'query': q,
            }

    except AcceleratorBusy as ex:
        logger.warning("Semantic search for %s gave up waiting: %s", q, ex)
        return {'photos': [], 'total': 0, 'query': q, 'error': SEARCH_MODEL_BUSY}

    except Exception:
        logger.exception("Semantic search failed for query: %s", q)
        return {'photos': [], 'total': 0, 'query': q, 'error': 'Search failed'}
