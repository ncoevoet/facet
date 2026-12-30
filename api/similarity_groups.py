"""Similarity group computation using CLIP/SigLIP embeddings."""

import hashlib
import logging
import sqlite3
import sys
import time
import json
import numpy as np
from collections import defaultdict

from api.database import get_db_connection
from db.stats_cache import cache_stats_best_effort
from utils.embedding import bytes_to_normalized_embedding, filter_uniform_embeddings
from utils.union_find import UnionFind

logger = logging.getLogger(__name__)


def _get_similarity_config():
    """Read similarity_groups settings from scoring_config.json."""
    try:
        from api.config import _FULL_CONFIG
        sg = _FULL_CONFIG.get('similarity_groups', {})
        return {
            'default_threshold': sg.get('default_threshold', 0.85),
            'min_group_size': sg.get('min_group_size', 2),
            'max_photos': sg.get('max_photos', 10000),
            'max_group_size': sg.get('max_group_size', 50),
        }
    except (KeyError, TypeError, ImportError):
        logger.debug("Failed to read similarity_groups config, using defaults", exc_info=True)
        return {'default_threshold': 0.85, 'min_group_size': 2, 'max_photos': 10000, 'max_group_size': 50}


def _candidate_fingerprint(rows, settings, *, logical=False):
    """Bind cached groups to the actual authorized inputs, including restored DBs."""
    digest = hashlib.sha256()

    def add(value):
        digest.update(len(value).to_bytes(8, 'big'))
        digest.update(value)

    add(json.dumps(settings, ensure_ascii=True).encode('utf-8'))
    for row in rows:
        add(json.dumps([row['path'], row['aggregate'], row['_logical_asset_id'] if logical else None], ensure_ascii=True).encode('utf-8'))
        add(row['clip_embedding'])
    return digest.hexdigest()


_THRESHOLD_STEP = 0.02


_PAIR_CHUNK_SIZE = 500


def _cuda_available() -> bool:
    """True when this process already runs torch on a usable CUDA device.

    Never imports torch itself: a CPU-only viewer keeps its request paths
    torch-free (the import alone costs seconds and hundreds of MB), and the
    CPU path below is already BLAS. The device choice goes through
    ``utils.device`` so ``FACET_DEVICE=cpu`` and the GPU-arch check apply.
    """
    if 'torch' not in sys.modules:
        return False
    from utils.device import get_device
    try:
        return get_device() == 'cuda'
    except (RuntimeError, ValueError):
        return False


def _cuda_pair_batches(matrix, threshold):
    """Transfer only matching indices from one bounded score block at a time."""
    import torch

    emb = torch.from_numpy(np.ascontiguousarray(matrix)).to(torch.device('cuda'))
    for start in range(0, len(matrix), _PAIR_CHUNK_SIZE):
        with torch.inference_mode():
            sims = emb[start:start + _PAIR_CHUNK_SIZE] @ emb.T
            # triu uses local row indices, so offset its diagonal by the
            # block's global start to retain precisely global i < j.
            mask = torch.triu(sims >= threshold, diagonal=start + 1)
            pairs = torch.argwhere(mask).cpu().numpy()
            del sims, mask
        yield start, pairs


def _similar_pairs(matrix, threshold):
    """Yield every ``(i, j)`` with ``i < j`` whose cosine similarity reaches
    ``threshold``.

    The embeddings are normalized, so cosine is a plain dot product and the
    chunked numpy matmul below is BLAS — already the fast path on CPU. When
    the process already runs torch on CUDA the same computation runs there
    (the same float32 inputs, C-level there), which matters on the 10k-photo
    cache-miss path. Both paths yield the same pairs up to float rounding at
    the threshold boundary. Scores are bounded to 500-row blocks on either
    backend; a CUDA failure resumes the unfinished rows on CPU.

    Exact, not top-K: every pair above the threshold participates, so the
    connected components (and the oversized-split downstream) see exactly
    what the all-pairs computation always saw. A scoped call cannot ride a
    global KNN — a photo's nearest neighbors may sit outside its album or
    date window, and a global top-K would drop in-scope edges beyond rank K.
    """
    start = 0
    if _cuda_available():
        from utils.device import clear_device_cache, is_out_of_memory_error
        try:
            for offset, pairs in _cuda_pair_batches(matrix, threshold):
                for ci, j in pairs.tolist():
                    yield offset + ci, j
                start = offset + _PAIR_CHUNK_SIZE
            return
        except RuntimeError as ex:
            # torch.OutOfMemoryError is a RuntimeError, and so is the
            # AcceleratorError a full device raises at context creation.
            if not is_out_of_memory_error(ex):
                raise
            logger.warning("CUDA similarity allocation failed; resuming on CPU at row %d", start)
        # Leave the exception scope before releasing cached allocations, so
        # its traceback no longer retains the failed block's CUDA tensors.
        clear_device_cache('cuda')
    for i in range(start, len(matrix), _PAIR_CHUNK_SIZE):
        sims = matrix[i:i + _PAIR_CHUNK_SIZE] @ matrix.T
        for ci in range(len(sims)):
            gi = i + ci
            for j in np.where(sims[ci, gi + 1:] >= threshold)[0] + gi + 1:
                yield gi, int(j)


def _components(matrix, members, threshold):
    """Connected components of ``members`` whose cosine similarity reaches ``threshold``."""
    sub = matrix[members]
    uf = UnionFind(len(members))
    for gi, gj in _similar_pairs(sub, threshold):
        uf.union(int(gi), int(gj))
    grouped = defaultdict(list)
    for k, idx in enumerate(members):
        grouped[uf.find(k)].append(idx)
    return list(grouped.values())


def _split_oversized(matrix, members, threshold, max_size):
    """``(members, threshold)`` pieces within ``max_size``, each with the threshold it formed at.

    Single linkage chains: a long run of look-alike shots joins into one
    component even though its ends are not similar. Dropping that component hid
    every photo in it from the feed, so it is tightened until it breaks apart.
    A piece cut at a stricter threshold reports that threshold, not the caller's.
    """
    pieces = []
    for comp in _components(matrix, members, threshold):
        if len(comp) <= max_size:
            pieces.append((comp, threshold))
        elif threshold + _THRESHOLD_STEP < 1.0:
            pieces.extend(_split_oversized(matrix, comp, threshold + _THRESHOLD_STEP, max_size))
        else:
            # A chain too dense for any threshold to cut: members are in capture
            # order, so contiguous chunks keep neighbouring frames together.
            count = -(-len(comp) // max_size)
            size = -(-len(comp) // count)
            pieces.extend((comp[i:i + size], threshold) for i in range(0, len(comp), size))
    return pieces


def _logical_touched_bursts_sql(conn, user_id, album_id, exclude_rejected):
    """``(sql, params)`` selecting the bursts a logical photo can be left alone in.

    A burst counts fewer logical photos than ordinary files only where something
    is left out: a set frame, a rejection (a file's own, or a pair's decision)
    or, under an album, the files outside it. Each is read from an index that
    carries ``burst_group_id``, never from a photo's row. A RAW+JPEG pair alone
    in its burst with nothing left out is not among them. The path lookups name
    idx_review_progress only once it exists: indexes are built in the background
    while the viewer serves, and ``INDEXED BY`` an absent index is an error.
    """
    from api.db_helpers import album_filter_clause, KEEP_WHOLE_SET_KINDS_SQL
    from api.config import is_multi_user_enabled
    covered = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = 'idx_review_progress'").fetchone()
    hint = "INDEXED BY idx_review_progress " if covered else ""
    by_path = f"SELECT burst_group_id FROM photos {hint}WHERE path IN ({{}})"
    _, album_params = album_filter_clause(album_id)
    if album_params:
        return by_path.format("SELECT photo_path FROM album_photos WHERE album_id = ?"), album_params
    parts = [f"SELECT burst_group_id FROM photos WHERE burst_group_id IS NOT NULL "
             f"AND sequence_kind IN ({KEEP_WHOLE_SET_KINDS_SQL})"]
    params = []
    if exclude_rejected:
        multi_user = bool(user_id) and is_multi_user_enabled()
        if multi_user:
            parts.append(by_path.format("SELECT photo_path FROM user_preferences WHERE user_id = ? AND is_rejected = 1"))
            params.append(user_id)
        else:
            parts.append("SELECT burst_group_id FROM photos WHERE burst_group_id IS NOT NULL AND is_rejected = 1")
        parts.append(by_path.format(
            "SELECT member.photo_path FROM logical_review_fields AS decision JOIN logical_asset_members AS member "
            "ON member.asset_id = decision.asset_id WHERE decision.owner = ? AND decision.field = 'decision' "
            "AND decision.value = 2"))
        params.append(user_id if multi_user else '')
    return " UNION ".join(parts), params


def _lone_in_burst_sql(conn, logical, user_id, album_id, date_from, date_to, exclude_rejected):
    """``(sql, params)`` passing a burst frame the burst feed has no group for.

    The burst feed groups a burst only while at least two of its frames count
    toward it, so the one frame of a burst that counts alone is a similarity
    candidate: the same grouping with ``HAVING COUNT(*) = 1``. What counts
    mirrors that feed: an in-album frame that is not a bracket or panorama
    frame and, when rejected photos are hidden, one the caller has not rejected
    (wherever that happened: the gallery, a similar confirm, auto-cull) -- on
    the physical path also one not already burst-reviewed and inside the
    capture window, as ``_query_physical_burst_groups`` filters them. A burst
    confirm makes its keepers leads, so only a frame stranded outside that
    confirm is ever freed.

    Physically the pass reads idx_burst_members alone: every flag it tests is
    stored after the inline embeddings. Visibility is not applied to the counted
    frames: in multi-user mode it is a path test, a row read per burst frame.
    Counting a frame the caller cannot see can only keep its mate in the burst,
    never offer it twice. A logical source counts its photos, a RAW+JPEG pair
    once and by its shared decision, as ``_logical_burst_selection`` does, over
    the bursts ``_logical_touched_bursts_sql`` names: building that source reads
    every row it returns.
    """
    from api.db_helpers import (
        album_filter_clause, time_window_clauses, hide_rejected_by_rowid_sql,
        KEEP_WHOLE_SET_KINDS_SQL, NOT_IN_KEEP_WHOLE_SET_SQL, is_file_state_available, path_on_disk_clause,
    )
    from db.file_state import on_disk_sql
    # A frame whose file is gone is no culling candidate, so it holds no mate in its burst either.
    on_disk = is_file_state_available(conn)
    if logical is not None:
        from api.logical_collection import album_predicate
        album_sql, album_params = album_predicate(album_id)
        touched, touched_params = _logical_touched_bursts_sql(conn, user_id, album_id, exclude_rejected)
        unrejected = " AND COALESCE(photos.is_rejected, 0) = 0" if exclude_rejected else ""
        return (f"photos.rowid IN (SELECT MIN(photos.rowid) FROM {logical.sql} "
                f"WHERE photos.burst_group_id IN ({touched}) AND {NOT_IN_KEEP_WHOLE_SET_SQL} "
                f"AND ({album_sql}) AND {path_on_disk_clause(conn, 'photos.path')}{unrejected} "
                "GROUP BY photos.burst_group_id HAVING COUNT(*) = 1)",
                [*logical.params, *touched_params, *album_params])
    album_sql, params = album_filter_clause(album_id, table_alias='m')
    counted = ["m.burst_group_id IS NOT NULL",
               f"(m.sequence_kind IS NULL OR m.sequence_kind NOT IN ({KEEP_WHOLE_SET_KINDS_SQL}))", album_sql]
    if on_disk:
        counted.append(on_disk_sql('m'))
    if exclude_rejected:
        unrejected, unrejected_params = hide_rejected_by_rowid_sql(user_id, 'm')
        window, window_params = time_window_clauses(date_from, date_to, column='m.date_taken')
        counted += ["m.burst_reviewed IS NOT 1", unrejected, *window]
        params += [*unrejected_params, *window_params]
    return (f"photos.rowid IN (SELECT MIN(m.rowid) FROM photos AS m WHERE {' AND '.join(counted)} "
            "GROUP BY m.burst_group_id HAVING COUNT(*) = 1)", params)


def compute_similarity_groups(conn=None, threshold=None, min_size=None, user_id=None,
                              album_id=None, date_from=None, date_to=None, *,
                              use_cache=True, path_scope=None, exclude_rejected=False):
    """
    Compute groups of visually similar photos using stored CLIP/SigLIP embeddings.

    Uses cosine similarity on embeddings, then connected components to form groups.
    Results cached in stats_cache with TTL and current candidate validation.

    Args:
        conn: SQLite connection (creates one if None)
        threshold: Minimum cosine similarity to consider photos as similar (0.0-1.0).
                   Defaults to scoring_config similarity_groups.default_threshold.
        min_size: Minimum group size. Defaults to scoring_config similarity_groups.min_group_size.
        user_id: Optional user ID for visibility filtering in multi-user mode.
        album_id: Optional album to scope candidate photos to.
        date_from/date_to: Optional EXIF capture-time window to scope candidates
                   (used by "Cull this scene").
        use_cache: False skips both the cache read and the cache write, so the
                   call leaves the database untouched. A scoped call is always
                   cache-free because the cache key does not carry the scope.
        path_scope: Optional ``PathScope`` confining the candidates in SQL, so
                   the ``max_photos`` cap applies inside the scope.
        exclude_rejected: Mirror a burst feed that hides rejected photos: a burst
                   mate the caller rejected no longer counts toward the burst's
                   group, so a frame it leaves alone stays a similarity candidate.
                   Rejected candidates themselves are filtered by the caller.

    Returns:
        List of groups, each: { paths: [...], best_path: str, count: int, threshold: float },
        ``threshold`` being the one the group formed at (stricter than the argument
        when an oversized component was re-split).
    """
    from api.db_helpers import (
        get_visibility_clause, album_filter_clause, time_window_clauses, HIDE_BURSTS_SQL,
        NOT_IN_KEEP_WHOLE_SET_SQL, PHOTO_NOT_IN_KEEP_WHOLE_SET_SQL, scope_sql, path_on_disk_clause,
    )

    sg_config = _get_similarity_config()
    if threshold is None:
        threshold = sg_config['default_threshold']
    if min_size is None:
        min_size = sg_config['min_group_size']
    max_photos = sg_config['max_photos']
    max_group_size = sg_config['max_group_size']
    use_cache = use_cache and path_scope is None
    close_conn = False
    if conn is None:
        conn = get_db_connection()
        close_conn = True

    try:
        from api.logical_collection import album_predicate
        from api.logical_culling import standalone_source
        from db.made_from import not_alone_sql
        vis_sql, vis_params = get_visibility_clause(user_id)
        window_clauses, window_params = time_window_clauses(date_from, date_to)
        # One row per logical photo: a RAW+JPEG capture is not "similar" to itself.
        logical = standalone_source(conn, user_id, extra=(
            'clip_embedding', 'date_taken', 'is_burst_lead', 'is_sequence_lead', 'sequence_ev_offset'))
        album_sql, album_params = (album_filter_clause if logical is None else album_predicate)(album_id)
        # The rejected-photo setting changes which burst frames are candidates, so
        # each setting keeps its own entry instead of evicting the other's.
        cache_key = (f"similarity_groups_{threshold}_{min_size}_{user_id}_{album_id}_{date_from}_{date_to}"
                     f"_{int(exclude_rejected)}_split_threshold")
        cached = None
        if use_cache:
            cached = conn.execute(
                "SELECT value, updated_at FROM stats_cache WHERE key = ?",
                (cache_key,)
            ).fetchone()

        # Load embeddings — cap for performance (O(n²) computation)
        # Exclude burst non-leads to avoid overlap with burst culling, and every
        # bracket/panorama frame: a set is culled whole in its own feed. A photo
        # made from others is no choice against them, so it is left out too. A
        # non-lead stays a candidate when the burst feed has no group for it:
        # no other frame of its burst would be counted there beside it (see
        # _lone_in_burst_sql). The similarity_reviewed column is guaranteed
        # present by the lifespan init_database() migration (api/__init__.py:lifespan).
        lone_in_burst, lone_params = _lone_in_burst_sql(
            conn, logical, user_id, album_id, date_from, date_to, exclude_rejected)
        scope_fragment, scope_params = scope_sql(path_scope, 'path')
        where = [
            "clip_embedding IS NOT NULL",
            f"({HIDE_BURSTS_SQL} OR {lone_in_burst})",
            NOT_IN_KEEP_WHOLE_SET_SQL if logical is not None else PHOTO_NOT_IN_KEEP_WHOLE_SET_SQL,
            not_alone_sql(conn),
            "(similarity_reviewed IS NULL OR similarity_reviewed = 0)",
            vis_sql,
            path_on_disk_clause(conn),
            album_sql,
            scope_fragment,
        ] + window_clauses
        from_sql, from_params = ('photos', []) if logical is None else (logical.sql, logical.params)
        rows = conn.execute(
            f"""SELECT path, clip_embedding, aggregate, {('NULL' if logical is None else '_logical_asset_id')} AS _logical_asset_id FROM {from_sql}
               WHERE {' AND '.join(where)}
               ORDER BY date_taken DESC
               LIMIT ?""",
            from_params + lone_params + vis_params + album_params + scope_params + window_params + [max_photos]
        ).fetchall()

        if len(rows) < 2:
            return []

        # Visibility can change without deleting persistent stats, and a restored
        # catalog can carry old stats with it. Validate the exact current inputs
        # before returning any cached paths, best_path or count. Reading/hashing
        # the capped candidates is linear; the quadratic grouping remains cached.
        fingerprint = None
        if use_cache:
            fingerprint = _candidate_fingerprint(
                rows, [threshold, min_size, max_photos, max_group_size, exclude_rejected,
                       vis_sql, vis_params, album_sql, album_params,
                       window_clauses, window_params], logical=logical is not None)
            if cached and (time.time() - cached['updated_at']) < 3600:
                try:
                    payload = json.loads(cached['value'])
                    if (isinstance(payload, dict)
                            and payload.get('fingerprint') == fingerprint
                            and isinstance(payload.get('groups'), list)):
                        return payload['groups']
                except (json.JSONDecodeError, TypeError):
                    pass  # Cache corrupted, recompute.

        paths = [r['path'] for r in rows]
        aggregates = {r['path']: r['aggregate'] or 0 for r in rows}

        # Parse embeddings
        embeddings = []
        valid_indices = []
        for i, row in enumerate(rows):
            emb = bytes_to_normalized_embedding(row['clip_embedding'])
            if emb is not None:
                embeddings.append(emb)
                valid_indices.append(i)

        # Filter to uniform embedding dimension (CLIP 768 vs SigLIP 1152)
        embeddings, valid_indices = filter_uniform_embeddings(embeddings, valid_indices)

        if len(embeddings) < 2:
            return []

        emb_matrix = np.stack(embeddings)
        valid_paths = [paths[i] for i in valid_indices]

        # Compute cosine similarity matrix (chunked to avoid OOM for large datasets)
        n = len(emb_matrix)

        groups = []
        for members, group_threshold in _split_oversized(emb_matrix, list(range(n)), threshold, max_group_size):
            if len(members) < min_size:
                continue
            group_paths = [valid_paths[i] for i in members]
            best_path = max(group_paths, key=lambda p: aggregates.get(p, 0))
            groups.append({
                'paths': group_paths,
                'best_path': best_path,
                'count': len(group_paths),
                'threshold': group_threshold,
            })

        groups.sort(key=lambda g: g['count'], reverse=True)

        if not use_cache:
            return groups
        try:
            cache_stats_best_effort(conn, [(cache_key, json.dumps({
                'fingerprint': fingerprint, 'groups': groups,
            }))])
        except sqlite3.Error as e:
            logger.debug("Failed to cache similarity groups: %s", e)

        return groups
    finally:
        if close_conn:
            conn.close()
