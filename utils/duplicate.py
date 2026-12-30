"""
Duplicate photo detection using perceptual hash (pHash) comparison.

Compares all photos globally via Hamming distance on stored pHash values,
groups transitively matching photos using Union-Find, and marks the
highest-scoring full-size photo in each group as the lead.
"""

import logging
import sqlite3
import numpy as np

from db.connection import accounts_in_use, apply_pragmas, get_connection, select_in_chunks
from utils.selection import LEAD_SCORE_COLUMNS_SQL, decisions_sql, pick_duplicate_lead
from utils.union_find import UnionFind as _UnionFind

logger = logging.getLogger("facet.duplicate")

# Copies of a photo (saved again, resized, converted) are 0 to 2 bits from it and up to 4 from each
# other. Most neighbouring frames of a series differ by more; no cosine limit separates the two.
DEFAULT_PREFILTER_HAMMING = 6


def _hex_to_uint64(hex_str):
    """Convert a hex pHash string to uint64."""
    return int(hex_str, 16)


# np.bitwise_count (a native popcount ufunc) arrived in numpy 2.0, and the declared pin is
# numpy>=1.24, so the byte-table loop below stays as the capability fallback. Both paths
# return the same int32 distances.
_HAS_BITWISE_COUNT = hasattr(np, "bitwise_count")

# The scalar read of detect_duplicates. Every column is in ``idx_post_scan``, which leads
# with ``phash``, so ``phash IS NOT NULL`` is a seek and the read never touches the table
# (the learned_scores subquery probes its own autoindex). There is deliberately NO
# ORDER BY: it made the planner walk the path autoindex plus a table row per photo, so
# the sort happens in Python. If a column is added here it MUST also be added to
# ``idx_post_scan`` (db/schema.py), or this read silently goes back to the 16 GB table.
_DUP_ROWS_SQL = (
    f"SELECT path, phash, is_burst_lead, burst_group_id, {LEAD_SCORE_COLUMNS_SQL} "
    "FROM photos WHERE phash IS NOT NULL"
)

# The stored markings of the rows that take no part in grouping. HEAD reset them with a
# blanket UPDATE; the diff needs to know which of them are stale. Also covered by
# ``idx_post_scan`` (``phash IS NULL`` is a seek on its leading column).
_DUP_NULL_PHASH_SQL = (
    "SELECT path, duplicate_group_id, is_duplicate_lead FROM photos WHERE phash IS NULL"
)

# The embeddings, in a read of their own: the BLOB is not in any index, so this one is a
# table scan, kept apart so the scalar read above stays index-only.
_DUP_EMBEDDINGS_SQL = (
    "SELECT path, clip_embedding FROM photos "
    "WHERE phash IS NOT NULL AND clip_embedding IS NOT NULL"
)

_DUP_WRITE_SQL = "UPDATE photos SET duplicate_group_id = ?, is_duplicate_lead = ? WHERE path = ?"


def _hamming_to_all(query_hash, hashes):
    """Vectorized Hamming distance of one uint64 hash against an array of hashes."""
    xor_result = np.bitwise_xor(query_hash, hashes)
    if _HAS_BITWISE_COUNT:
        # int32 keeps this function's contract: the table path below returns int32, and a
        # uint8 result would wrap on any later subtraction.
        return np.bitwise_count(xor_result).astype(np.int32, copy=False)
    distances = np.zeros(len(hashes), dtype=np.int32)
    for byte_idx in range(8):
        byte_vals = (xor_result >> np.uint64(byte_idx * 8)) & np.uint64(0xFF)
        distances += _POPCOUNT_TABLE[byte_vals.astype(np.int32)]
    return distances


def _build_embedding_matrix(n, read_embeddings):
    """Decode stored embeddings into an (n, dim) matrix + a per-row presence mask.

    Rows lacking an embedding, or whose dimension differs from the dominant
    dimension (mixed CLIP-768 / SigLIP-1152 databases), are marked absent so the
    cosine gate cleanly degrades to the strict pHash-only path for them.

    ``read_embeddings()`` starts a read of ``(row index, stored embedding)`` in any order. Each
    vector goes straight into the matrix, so the embeddings are never in memory twice. The
    first one sets the dimension; only when another turns out to be dominant are they read again.
    """
    from utils.embedding import bytes_to_normalized_embedding

    dim = None
    while True:
        matrix, has_emb, dims = None, np.zeros(n, dtype=bool), {}
        for idx, blob in read_embeddings():
            embedding = bytes_to_normalized_embedding(blob)
            if embedding is None:
                continue
            size = embedding.shape[0]
            count, first = dims.get(size, (0, idx))
            dims[size] = (count + 1, min(first, idx))
            dim = dim or size
            if size == dim:
                if matrix is None:
                    matrix = np.zeros((n, dim), dtype=np.float32)
                matrix[idx] = embedding
                has_emb[idx] = True
        # The most frequent; between equals the one of the lowest row
        dominant = max(dims, key=lambda size: (dims[size][0], -dims[size][1]), default=None)
        if dominant == dim:
            return matrix, has_emb
        dim = dominant


def _two_stage_union(hashes, matrix, has_emb, max_distance, prefilter_hamming, cosine_threshold):
    """Group photos with a two-stage near-dup gate, returning a UnionFind.

    Stage 1 (recall): pHash Hamming candidates. When BOTH photos in a pair have
    an embedding, the ``prefilter_hamming`` gate is used (never stricter than
    ``max_distance``); otherwise the ``max_distance`` pHash-only gate is used.
    Stage 2 (precision): an embedding-available candidate is only merged when the
    SigLIP/CLIP cosine similarity is >= ``cosine_threshold``.

    A pair where either photo lacks an embedding merges purely on the strict
    pHash gate — so a DB with no embeddings produces identical groups to the
    original pHash-only detector.
    """
    n = len(hashes)
    uf = _UnionFind(n)
    for i in range(n):
        start_j = i + 1
        if start_j >= n:
            continue
        remaining = hashes[start_j:]
        distances = _hamming_to_all(hashes[i], remaining)

        if matrix is not None and has_emb[i]:
            both_emb = has_emb[start_j:]
            # Per-pair Hamming gate: the prefilter where both have embeddings, strict otherwise.
            gate = np.where(both_emb, prefilter_hamming, max_distance)
            cand = np.where(distances <= gate)[0]
            for mi in cand:
                j = start_j + int(mi)
                if has_emb[j]:
                    if float(np.dot(matrix[i], matrix[j])) >= cosine_threshold:
                        uf.union(i, j)
                else:
                    uf.union(i, j)  # strict pHash already satisfied
        else:
            # Row i has no embedding -> strict pHash-only for every pair from i.
            cand = np.where(distances <= max_distance)[0]
            for mi in cand:
                uf.union(i, start_j + int(mi))
    return uf


def detect_duplicates(db_path, config_path=None):
    """Detect duplicate photos using a two-stage pHash + embedding gate.

    Loads all photos with a pHash (and embedding where present), groups
    transitively matching photos with Union-Find, and writes
    duplicate_group_id / is_duplicate_lead to the database. A duplicate lead also
    takes the lead of its burst from a copy it hides.

    Stage 1 takes the pHash candidates; stage 2 rejects those whose SigLIP/CLIP
    embeddings disagree. Stage 1 is looser than the strict pHash-only criterion, which
    photos without an embedding get, only when ``prefilter_hamming`` allows more bits than it.

    Args:
        db_path: Path to the SQLite database
        config_path: Path to scoring_config.json (optional)
    """
    from config import ScoringConfig
    from db.file_state import gone_paths, hand_over_burst_leads, reassign_gone_leads
    from db.made_from import leave_all_groups, stands_alone_paths

    config = ScoringConfig(config_path, validate=False)
    settings = config.get_duplicate_detection_settings()
    similarity_pct = settings.get('similarity_threshold_percent', 90)

    # pHash is 64-bit, so max Hamming distance is 64.
    # similarity_threshold_percent=90 means <=6 bits different (floor(64 * 0.10)).
    max_distance = int(64 * (1 - similarity_pct / 100))
    # Stage-1 gate (>= strict, so two-stage is never stricter than pHash-only).
    prefilter_hamming = max(int(settings.get('prefilter_hamming', DEFAULT_PREFILTER_HAMMING)), max_distance)
    cosine_threshold = float(settings.get('embedding_cosine_threshold', 0.90))
    logger.info(
        "Duplicate detection: strict pHash <= %d (%.0f%%); two-stage prefilter Hamming <= %d "
        "+ embedding cosine >= %.2f",
        max_distance, similarity_pct, prefilter_hamming, cosine_threshold,
    )

    # Load all photos with pHash (+ embedding for the cosine gate) in one read snapshot.
    with sqlite3.connect(db_path) as conn:
        apply_pragmas(conn)
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        rows = conn.execute(_DUP_ROWS_SQL).fetchall()
        if rows:
            # Neither a photo without a pHash nor one made from other photos (a merged panorama) takes part, nor
            # an AI edit of such a photo: it leads the photo's burst, so hiding it as a copy would hide both.
            alone = stands_alone_paths(conn)
            ungrouped_rows = [*conn.execute(_DUP_NULL_PHASH_SQL), *(r for r in rows if r['path'] in alone)]
            rows = [r for r in rows if r['path'] not in alone]
            # The read has no ORDER BY (it would defeat the covering index); sort here. SQLite's
            # BINARY collation on UTF-8 orders exactly as Python orders code points, and ``path``
            # is unique, so this is the order HEAD's ``ORDER BY path`` produced.
            rows.sort(key=lambda r: r['path'])
            paths = [r['path'] for r in rows]
            index_of = {path: idx for idx, path in enumerate(paths)}
            matrix, has_emb = _build_embedding_matrix(len(paths), lambda: (
                (index_of[r['path']], r['clip_embedding']) for r in conn.execute(_DUP_EMBEDDINGS_SQL)
                if r['path'] in index_of))
        conn.rollback()

    if not rows:
        logger.info("No photos with pHash found.")
        return

    # Per-row dicts for composite lead selection (aggregate + eyes/expression/sharpness).
    lead_data = [
        {
            'path': r['path'],
            'aggregate': r['aggregate'] or 0.0,
            'face_count': r['face_count'],
            'eyes_open_score': r['eyes_open_score'],
            'expression_score': r['expression_score'],
            'tech_sharpness': r['tech_sharpness'],
            'learned_score': r['learned_score'],
        }
        for r in rows
    ]
    n = len(paths)

    # Convert hex hashes to uint64 numpy array for vectorized comparison
    hashes = np.array([_hex_to_uint64(r['phash']) for r in rows], dtype=np.uint64)
    logger.info("Comparing %d photos (%d with embeddings)...", n, int(has_emb.sum()))

    uf = _two_stage_union(hashes, matrix, has_emb, max_distance, prefilter_hamming, cosine_threshold)

    # Collect groups
    groups = {}
    for idx in range(n):
        root = uf.find(idx)
        if root not in groups:
            groups[root] = []
        groups[root].append(idx)

    # Filter to groups with 2+ members
    dup_groups = {root: members for root, members in groups.items() if len(members) >= 2}

    # The state every row should end in: a group member gets ``(group_id, is_lead)``, every
    # other row ``(NULL, 0)`` (where HEAD's blanket reset left it). The write below touches
    # only the rows whose stored pair differs.
    wanted = {}
    # The leads of groups in which a hidden copy leads a burst.
    burst_claims = []

    if not dup_groups:
        logger.info("No duplicates found.")
    else:
        # Assign group IDs and determine leads
        logger.info("Found %d duplicate groups (%d photos total)",
                    len(dup_groups), sum(len(m) for m in dup_groups.values()))

        # Read here for the group members only: ``idx_post_scan`` holds neither the sizes nor the decisions.
        with get_connection(db_path, row_factory=False) as conn:
            gone = gone_paths(conn)
            for path, width, height, kept, rejected in select_in_chunks(
                    conn, f"SELECT path, image_width, image_height, {decisions_sql(accounts_in_use())} FROM photos "
                          "WHERE path IN ({placeholders})",
                    [paths[idx] for members in dup_groups.values() for idx in members]):
                lead_data[index_of[path]].update(image_width=width, image_height=height, kept=kept,
                                                 rejected=rejected)

        group_id = 1
        for _root, members in sorted(dup_groups.items()):
            # Composite best-of among the full-size copies: aggregate dominates, eyes-open /
            # expression / sharpness break near-ties toward the better keeper frame. A copy kept in
            # Culling goes first and a rejected one last. A photo whose file is gone leads only a
            # group with no file left.
            on_disk = [idx for idx in members if paths[idx] not in gone]
            lead = pick_duplicate_lead([lead_data[idx] for idx in on_disk or members])['path']

            for idx in members:
                wanted[paths[idx]] = (group_id, 1 if paths[idx] == lead else 0)
            if any(rows[idx]['is_burst_lead'] and rows[idx]['burst_group_id'] is not None
                   for idx in members if paths[idx] != lead):
                burst_claims.append(lead)
            group_id += 1

    # Stored state of EVERY row: the pHash rows from the first read, the rest from a read of
    # their own (HEAD's blanket reset also cleared those).
    stored = {r['path']: (r['duplicate_group_id'], r['is_duplicate_lead']) for r in rows}
    stored.update((r['path'], (r['duplicate_group_id'], r['is_duplicate_lead']))
                  for r in ungrouped_rows)
    changed = []
    for path, current in stored.items():
        group, lead = wanted.get(path, (None, 0))
        if current != (group, lead):
            changed.append((group, lead, path))
    logger.info("Duplicate state: %d rows changed", len(changed))
    if changed or burst_claims:
        with sqlite3.connect(db_path) as conn:
            apply_pragmas(conn)
            # Locked before the reads of the hand-over: a rating saved between them and the
            # write would end this pass with "database is locked".
            conn.execute('BEGIN IMMEDIATE')
            conn.executemany(_DUP_WRITE_SQL, changed)
            hand_over_burst_leads(conn, burst_claims)
            leave_all_groups(conn)
            conn.commit()

    reassign_gone_leads(db_path)

    if not dup_groups:
        return

    total_dups = sum(len(m) for m in dup_groups.values())
    hidden = total_dups - len(dup_groups)  # non-lead duplicates
    logger.info("Marked %d groups: %d photos, %d will be hidden when 'Hide Duplicates' is on",
                len(dup_groups), total_dups, hidden)


def evaluate_dedup_thresholds(labelled_pairs, thresholds):
    """Precision/recall sweep for the stage-2 cosine gate (Topic 4 step 3).

    Args:
        labelled_pairs: list of ``(cosine, is_duplicate_bool)`` over candidate
            pairs (e.g. pHash candidates with a ground-truth dup label).
        thresholds: iterable of cosine cut-offs to evaluate. A pair is predicted
            duplicate iff ``cosine >= threshold``.

    Returns a list of dicts ``{threshold, precision, recall, f1, tp, fp, fn}``,
    one per threshold — the precision/recall table the eval prints.
    """
    results = []
    for t in thresholds:
        tp = fp = fn = 0
        for cos, is_dup in labelled_pairs:
            pred = cos >= t
            if pred and is_dup:
                tp += 1
            elif pred and not is_dup:
                fp += 1
            elif (not pred) and is_dup:
                fn += 1
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
        results.append({
            'threshold': round(float(t), 3),
            'precision': round(precision, 3),
            'recall': round(recall, 3),
            'f1': round(f1, 3),
            'tp': tp, 'fp': fp, 'fn': fn,
        })
    return results


def _candidate_cosines(db_path, prefilter_hamming, config_path=None):
    """Decode the pHash candidate pairs and return ``(cosine, hamming)`` tuples.

    Used by the threshold report to characterize the separation between true
    near-dups (high cosine) and incidental pHash collisions (low cosine), and to
    quantify how many strict-pHash matches the cosine gate rejects as false.
    """
    with sqlite3.connect(db_path) as conn:
        apply_pragmas(conn)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT path, phash, clip_embedding FROM photos "
            "WHERE phash IS NOT NULL AND clip_embedding IS NOT NULL ORDER BY path"
        ).fetchall()
    hashes = np.array([_hex_to_uint64(r['phash']) for r in rows], dtype=np.uint64)
    matrix, has_emb = _build_embedding_matrix(len(rows), lambda: enumerate(r['clip_embedding'] for r in rows))
    pairs = []
    n = len(rows)
    for i in range(n):
        if not has_emb[i] or i + 1 >= n:
            continue
        d = _hamming_to_all(hashes[i], hashes[i + 1:])
        for mi in np.where(d <= prefilter_hamming)[0]:
            j = i + 1 + int(mi)
            if has_emb[j]:
                pairs.append((float(np.dot(matrix[i], matrix[j])), int(d[mi])))
    return pairs


def report_dedup_thresholds(db_path, config_path=None, labels_path=None):
    """Print a dedup threshold eval.

    With a labels JSON (``[{"a": path, "b": path, "dup": true|false}, ...]``),
    prints a precision/recall table for the stage-2 cosine gate. Without labels
    (the common case here — the DB has no dup ground truth), prints the cosine
    distribution of the pHash candidate pairs so an operator can pick a gate by
    eye and confirm true near-dups separate from incidental pHash collisions.
    """
    from config import ScoringConfig
    settings = ScoringConfig(config_path, validate=False).get_duplicate_detection_settings()
    similarity_pct = settings.get('similarity_threshold_percent', 90)
    max_distance = int(64 * (1 - similarity_pct / 100))
    prefilter_hamming = max(int(settings.get('prefilter_hamming', DEFAULT_PREFILTER_HAMMING)), max_distance)
    sweep = [0.80, 0.84, 0.88, 0.90, 0.92, 0.94, 0.96, 0.98]

    if labels_path:
        import json
        with open(labels_path, 'r', encoding='utf-8') as fh:
            labels = json.load(fh)
        from utils.embedding import bytes_to_normalized_embedding
        with sqlite3.connect(db_path) as conn:
            conn.row_factory = sqlite3.Row
            emb = {}
            for entry in labels:
                for key in ('a', 'b'):
                    p = entry[key]
                    if p not in emb:
                        row = conn.execute(
                            "SELECT clip_embedding FROM photos WHERE path = ?", (p,)
                        ).fetchone()
                        emb[p] = bytes_to_normalized_embedding(row['clip_embedding']) if row else None
        labelled_pairs = []
        for entry in labels:
            ea, eb = emb.get(entry['a']), emb.get(entry['b'])
            if ea is not None and eb is not None and ea.shape == eb.shape:
                labelled_pairs.append((float(np.dot(ea, eb)), bool(entry['dup'])))
        logger.info("Dedup threshold sweep over %d labelled pairs:", len(labelled_pairs))
        logger.info("  thresh  prec   recall  f1     tp  fp  fn")
        for r in evaluate_dedup_thresholds(labelled_pairs, sweep):
            logger.info("  %.2f    %.3f  %.3f   %.3f  %d  %d  %d",
                        r['threshold'], r['precision'], r['recall'], r['f1'],
                        r['tp'], r['fp'], r['fn'])
        return

    pairs = _candidate_cosines(db_path, prefilter_hamming, config_path)
    if not pairs:
        logger.info("No pHash candidate pairs with embeddings found — nothing to report.")
        return
    cos_threshold = settings.get('embedding_cosine_threshold', 0.90)
    arr = np.array([c for c, _ in pairs])
    strict = np.array([c for c, h in pairs if h <= max_distance])
    logger.info("pHash candidate cosines (n=%d, Hamming<=%d):", len(arr), prefilter_hamming)
    for p in (5, 10, 25, 50, 75, 90, 95):
        logger.info("  p%-2d: %.3f", p, float(np.percentile(arr, p)))
    logger.info("Stage-2 gate cosine>=%.2f keeps %.1f%% of candidates.",
                cos_threshold, 100.0 * float((arr >= cos_threshold).mean()))
    # Precision win: strict-pHash (<= max_distance) pairs the OLD pHash-only
    # detector would have merged, but the cosine gate rejects as collisions.
    if strict.size:
        rejected = int((strict < cos_threshold).sum())
        logger.info(
            "Strict pHash matches (Hamming<=%d) with both embeddings: %d; "
            "%d (%.0f%%) rejected as pHash collisions by the cosine gate "
            "(false merges the pHash-only detector would have made).",
            max_distance, strict.size, rejected, 100.0 * rejected / strict.size,
        )


# Precomputed popcount table for bytes 0-255
_POPCOUNT_TABLE = np.array([bin(i).count('1') for i in range(256)], dtype=np.int32)
