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
    get_visibility_clause, get_photos_from_clause, on_disk_where, is_file_state_available,
    build_photo_select_columns, is_manual_tags_available,
    split_photo_tags, attach_person_data_async, format_date, sanitize_float_values,
)
from api.model_cache import AcceleratorBusy, accelerator_lock, model_load, model_run, register_idle_model
from api.models.discovery import PhotoSearchResponse
from db.connection import HAS_SQLITE_VEC, read_only_uri
from db.embedding_revision import GENERATION_SQL, TRIGGER_NAMES, generation
from db.file_state import path_on_disk_sql
from db.manual_tags import ManualTagError, normalize_manual_tag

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
        # The text half only, as the scan loads it, but in fp32: moving search
        # to the scan's fp16 needs its ranking measured again first.
        from utils.siglip import load_siglip_text_encoder
        logger.info(f"Loading SigLIP text encoder: {model_name}")
        model = load_siglip_text_encoder(model_name, device, dtype=torch.float32)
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


async def _search_vec(conn, text_emb, limit, threshold, vis_sql, vis_params):
    """KNN search via sqlite-vec, filtered by visibility (async).

    sqlite-vec vec_distance_cosine returns distance (0 = identical, 2 = opposite).
    Similarity = 1 - distance.
    """
    # sqlite-vec MATCH queries don't support WHERE clauses directly,
    # so we fetch more candidates and post-filter by visibility
    k = min(limit * 4, 1000)
    query_bytes = text_emb.tobytes()

    cur = await conn.execute(
        '''
        SELECT v.path, v.distance
        FROM photos_vec v
        WHERE v.embedding MATCH ? AND k = ?
        ''',
        [query_bytes, k]
    )
    rows = await cur.fetchall()
    await cur.close()

    if not rows:
        return {}

    # Post-filter by visibility and threshold
    candidate_paths = [r['path'] for r in rows]
    candidate_dist = {r['path']: r['distance'] for r in rows}

    if vis_sql != '1=1':
        placeholders = ','.join(['?'] * len(candidate_paths))
        cur = await conn.execute(
            f"SELECT path FROM photos WHERE path IN ({placeholders}) AND {vis_sql}",
            candidate_paths + vis_params
        )
        visible = await cur.fetchall()
        await cur.close()
        visible_paths = {r['path'] for r in visible}
    else:
        visible_paths = set(candidate_paths)

    scores = {}
    for path in candidate_paths:
        if path not in visible_paths:
            continue
        similarity = 1.0 - candidate_dist[path]
        if similarity >= threshold:
            scores[path] = similarity
        if len(scores) >= limit:
            break

    return scores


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


async def _search_numpy(conn, text_emb, limit, threshold, vis_sql, vis_params, exclude=frozenset()):
    """Fallback: brute-force cosine similarity search via NumPy (async).

    ``exclude`` drops paths before ranking, so they never take a slot of ``limit``.
    It is how a caller leaves out gone photos without folding them into
    ``vis_sql``: any clause other than ``'1=1'`` costs a full visible-path
    enumeration and fingerprint per search.
    """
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
        if exclude:
            indices = np.array([index for index in indices if paths[index] not in exclude], dtype=np.intp)
        ranked = indices[np.argsort(-similarities[indices])]
        # limit=None is the uncapped threshold-passing set (semantic_candidates).
        top_indices = ranked if limit is None else ranked[:limit]
        return {paths[i]: float(similarities[i]) for i in top_indices}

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


async def _fts_search(conn, query, limit, scope=None, on_disk=False):
    """Run FTS5 search and return {path: normalized_score} dict (async).

    BM25 rank values are negative (lower = better match).
    Scores are normalized to 0..1 range relative to the best match.

    When ``scope == 'text'`` the MATCH is restricted to the text-bearing
    columns (OCR text + AI captions) using FTS5 column filters, so a query
    only hits words found *in* the image or its caption — not filenames,
    camera models, or tags.

    ``on_disk`` leaves gone photos out inside the query, so they never take a
    slot of ``limit``.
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
    gone_filter = f" AND {path_on_disk_sql('path')}" if on_disk and is_file_state_available() else ''
    try:
        cur = await conn.execute(
            f"SELECT path, rank FROM photos_fts WHERE photos_fts MATCH ?{gone_filter} "
            "ORDER BY rank LIMIT ?",
            (match_expr, limit)
        )
        rows = await cur.fetchall()
        await cur.close()
    except sqlite3.OperationalError:
        global _search_fts_skip_total
        _search_fts_skip_total += 1
        return {}

    if not rows:
        return {}

    best_rank = rows[0]['rank']
    worst_rank = rows[-1]['rank'] if len(rows) > 1 else best_rank - 1.0

    scores = {}
    for row in rows:
        if best_rank == worst_rank:
            normalized = 1.0
        else:
            normalized = (worst_rank - row['rank']) / (worst_rank - best_rank)
        scores[row['path']] = normalized

    return scores


async def _manual_tag_search(conn, query, limit, vis_sql, vis_params):
    """Photos whose manual tag equals the whole normalized query, as {path: 1.0}.

    Manual tags are not in the FTS index, so this runs as its own query and
    never depends on FTS5 being available. A hit takes the top score: a 0.0
    would be cut by the blend/truncation in ``api_search``. The match is phrase
    equality (the stored form of a tag), a documented limitation next to the
    token-AND FTS match. Visibility-scoped like every other count or list.
    """
    if not is_manual_tags_available(conn):
        return {}
    try:
        tag = normalize_manual_tag(query)
    except ManualTagError:
        return {}
    cur = await conn.execute(
        "SELECT DISTINCT photo_path FROM photo_manual_tags "
        f"WHERE tag = ? AND photo_path IN (SELECT path FROM photos WHERE {vis_sql}) LIMIT ?",
        [tag, *vis_params, limit],
    )
    rows = await cur.fetchall()
    await cur.close()
    return {row[0]: 1.0 for row in rows}


# sqlite-vec's vec0 KNN refuses k above 4096.
_VEC_KNN_MAX_K = 4096
_CANDIDATES_CACHE_SIZE = 4
_CANDIDATES_CACHE_TTL = 120.0
_candidates_cache: "OrderedDict[tuple, tuple[float, Candidates]]" = OrderedDict()
_candidates_lock = threading.Lock()


@dataclass(frozen=True)
class Candidates:
    """The photos a semantic query passes: ``embedding`` and ``blended`` map path to similarity."""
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


async def _vec_declared_dim_async(conn) -> Optional[int]:
    """Dimension ``photos_vec`` was declared with (``embedding float[N]``), None if unreadable."""
    cur = await conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='photos_vec'")
    row = await cur.fetchone()
    await cur.close()
    match = re.search(r'float\s*\[\s*(\d+)\s*\]', row[0], re.IGNORECASE) if row and row[0] else None
    return int(match.group(1)) if match else None


async def _vec_threshold_set(conn, text_emb, threshold) -> dict:
    """Every ``photos_vec`` row whose cosine similarity reaches ``threshold``, as {path: similarity}.

    KNN first (k = vec0's 4096 ceiling): when the last hit no longer passes, the passing
    set is complete. Only a saturated KNN pays the full scan, which computes the distance
    once per row. A query whose dimension differs from the index's is an empty set (vec0
    raises on it).
    """
    declared = await _vec_declared_dim_async(conn)
    if declared is not None and declared != text_emb.shape[0]:
        return {}
    query_bytes = text_emb.tobytes()
    cur = await conn.execute(
        "SELECT path, distance FROM photos_vec WHERE embedding MATCH ? AND k = ?",
        [query_bytes, _VEC_KNN_MAX_K])
    rows = await cur.fetchall()
    await cur.close()
    max_distance = 1.0 - threshold
    if len(rows) >= _VEC_KNN_MAX_K and rows[-1]['distance'] <= max_distance:
        cur = await conn.execute(
            "SELECT path, vec_distance_cosine(embedding, ?) AS distance FROM photos_vec", [query_bytes])
        rows = await cur.fetchall()
        await cur.close()
    return {r['path']: 1.0 - r['distance'] for r in rows if r['distance'] <= max_distance}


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


async def semantic_candidates(conn, q: str, threshold: Optional[float], user_id: Optional[str]) -> Candidates:
    """The uncapped set of photos a semantic query passes, for the gallery to filter, sort and page.

    Pure embedding gate plus every FTS5 / manual-tag hit (the union ``/api/search`` blends),
    with no result cap. NumPy/manual-tag hits apply visibility here; the gallery's
    WHERE enforces it for the combined vector/FTS union. The candidate cache stays per
    user while equal visible NumPy cohorts can share a matrix. Cached 120 s under
    ``(q, threshold, model, user_id, db_change_token)`` so later pages skip the encode and
    the scan. Raises ``AcceleratorBusy`` / whatever the encoder raises; never returns a
    partial set.
    """
    resolved = await asyncio.to_thread(search_threshold_default) if threshold is None else threshold
    model_key = await asyncio.to_thread(_candidate_model_key)
    token = await asyncio.to_thread(db_change_token, str(_database.DEFAULT_DB_PATH))
    key = (q, resolved, model_key, user_id, token)
    cached = _candidates_lookup(key)
    if cached is not None:
        return cached
    # Plain visibility: the gallery's WHERE applies its own file_state filter,
    # which may ask for gone photos too.
    vis_sql, vis_params = get_visibility_clause(user_id)
    text_emb = await asyncio.to_thread(_encode_text, q)
    if await _check_vec_available(conn):
        embedding = await _vec_threshold_set(conn, text_emb, resolved)
    else:
        global _search_vec_fallback_total
        _search_vec_fallback_total += 1
        embedding = await _search_numpy(conn, text_emb, None, resolved, vis_sql, vis_params)
    fts: dict[str, float] = {}
    if await _has_fts(conn):
        fts = await _fts_search(conn, q, -1)
    for path, score in (await _manual_tag_search(conn, q, -1, vis_sql, vis_params)).items():
        fts[path] = max(fts.get(path, 0.0), score)
    blended = {path: embedding.get(path, 0.0) * 0.7 + fts.get(path, 0.0) * 0.3
               for path in embedding.keys() | fts.keys()}
    candidates = Candidates(embedding, blended, json.dumps(list(blended)))
    _candidates_store(key, candidates)
    return candidates


@router.get("/api/search", response_model=PhotoSearchResponse, response_model_exclude_unset=True)
async def api_search(
    request: Request,
    q: str = Query(..., min_length=1, max_length=500),
    limit: int = Query(50, ge=1, le=200),
    threshold: Optional[float] = Query(None, ge=0.0, le=1.0),
    scope: str = Query('', description="'text' restricts to OCR/caption text only"),
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Semantic text-to-image search using CLIP/SigLIP cosine similarity (async).

    Text encoding (`_encode_text`) is a synchronous GPU/CPU call; we run it in
    a worker thread so it never blocks the event loop. All DB I/O uses
    aiosqlite via get_async_db().

    ``scope='text'`` restricts results to FTS5 matches in the OCR/caption text
    columns and skips the embedding search entirely, so the query behaves as a
    literal "find words in the image / its caption" lookup.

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
            plain_vis_sql, vis_params = get_visibility_clause(user_id)
            # Gone photos never show here. The NumPy search takes them as an
            # exclusion set instead, which keeps its open-install fast path.
            vis_sql = f"{plain_vis_sql}{on_disk_where()}"
            from_clause, from_params = get_photos_from_clause(user_id)
            # build_photo_select_columns(conn=None) reads the lifespan-warmed
            # cache, safe to call from this aiosqlite context.
            select_cols = build_photo_select_columns(conn=None, user_id=user_id)

            embedding_scores: dict[str, float] = {}
            fts_scores: dict[str, float] = {}

            # --- FTS5 text search ---
            if await _has_fts(conn):
                fts_scores = await _fts_search(conn, q, limit, scope='text' if text_only else None, on_disk=True)

            # --- Manual-tag companion (outside the FTS path so it works without FTS5;
            # skipped for scope='text', which excludes tags by design) ---
            if not text_only:
                for path, score in (await _manual_tag_search(conn, q, limit, vis_sql, vis_params)).items():
                    fts_scores[path] = max(fts_scores.get(path, 0.0), score)

            # --- Embedding-based search (skipped in text-only scope) ---
            if not text_only:
                # Resolved here, not before the `if`, so a text-scope query
                # never pays for `_resolve_clip_config()`'s stored-embedding-dim
                # lookup on a path that does no embedding search -- and in a
                # worker thread, because that lookup hits SQLite and, on a
                # library with no embeddings yet, imports torch. It sat on the
                # event loop one line above the `to_thread` that exists for
                # exactly this reason.
                resolved_threshold = (
                    await asyncio.to_thread(search_threshold_default)
                    if threshold is None else threshold
                )

                # Text encoding is GPU/CPU work — push to a worker thread so the
                # event loop stays responsive during the typically 5-30ms encode.
                text_emb = await asyncio.to_thread(_encode_text, q)

                if await _check_vec_available(conn):
                    embedding_scores = await _search_vec(conn, text_emb, limit, resolved_threshold, vis_sql, vis_params)
                else:
                    global _search_vec_fallback_total
                    _search_vec_fallback_total += 1
                    embedding_scores = await _search_numpy(conn, text_emb, limit, resolved_threshold,
                                                           plain_vis_sql, vis_params, exclude=await _gone_paths(conn))

            # --- Merge results ---
            # Embedding weight 0.7, FTS weight 0.3 (text-only scope: FTS at full weight)
            all_paths = set(embedding_scores) | set(fts_scores)
            sim_by_path = {}
            for path in all_paths:
                emb_score = embedding_scores.get(path, 0.0)
                fts_score = fts_scores.get(path, 0.0)
                if text_only:
                    sim_by_path[path] = fts_score
                else:
                    sim_by_path[path] = emb_score * 0.7 + fts_score * 0.3

            if not sim_by_path:
                return {'photos': [], 'total': 0, 'query': q}

            # Keep only the top results after merging
            if len(sim_by_path) > limit:
                top_paths = sorted(sim_by_path, key=lambda p: sim_by_path[p], reverse=True)[:limit]
                sim_by_path = {p: sim_by_path[p] for p in top_paths}

            # Fetch full photo data for all matching paths
            matching_paths = list(sim_by_path.keys())
            placeholders = ','.join(['?'] * len(matching_paths))
            cur = await conn.execute(
                f"SELECT {', '.join(select_cols)} FROM {from_clause} "
                f"WHERE photos.path IN ({placeholders}) AND ({vis_sql})",
                from_params + matching_paths + vis_params
            )
            rows = await cur.fetchall()
            await cur.close()

            tags_limit = VIEWER_CONFIG['display']['tags_per_photo']
            photos = split_photo_tags(rows, tags_limit)
            for photo in photos:
                photo['date_formatted'] = format_date(photo.get('date_taken'))
                photo['similarity'] = round(sim_by_path.get(photo['path'], 0), 4)
                # Present only when an embedding score was actually computed
                # for this path (per `exclude_unset`) — never written as
                # `None`, which would put a `null` on the wire instead of
                # omitting the key entirely for FTS-only / scope=text hits.
                if photo['path'] in embedding_scores:
                    photo['embedding_similarity'] = round(embedding_scores[photo['path']], 4)

            await attach_person_data_async(photos, conn)

            # Sort by similarity (descending)
            photos.sort(key=lambda p: p.get('similarity', 0), reverse=True)

            sanitize_float_values(photos)

            return {
                'photos': photos,
                'total': len(photos),
                'query': q,
            }

    except AcceleratorBusy as ex:
        logger.warning("Semantic search for %s gave up waiting: %s", q, ex)
        return {'photos': [], 'total': 0, 'query': q, 'error': 'Search model is busy with another task, try again in a moment'}

    except Exception:
        logger.exception("Semantic search failed for query: %s", q)
        return {'photos': [], 'total': 0, 'query': q, 'error': 'Search failed'}
