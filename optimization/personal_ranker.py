"""
Personal ranker — a learned preference model over [embedding ⊕ scalar scores].

Where ``WeightOptimizer`` tunes the *global scoring weights* over the production
metric vector, the personal ranker learns a richer pairwise model that also sees
the photo's frozen CLIP/SigLIP embedding, capturing taste the scalar metrics
miss (subject, style, content). It is a RankNet / Bradley-Terry linear head:

    s(photo) = w · [embedding ⊕ metric_vector]

trained by pairwise logistic loss on comparisons, L2 rank-smoothed, gated on
held-out k-fold accuracy against the current-``aggregate`` baseline (no photo, and
no look-alike of it, is both trained on and tested), and written
to the ``learned_scores`` table as an *opt-in alternate sort* — it never
overwrites ``aggregate``.

Reuses ``WeightOptimizer._fetch_comparison_data`` for the metric vectors and
``SOURCE_WEIGHTS`` for per-source reliability weighting, so training data is the
exact 0-10 feature space the scorer produces, plus the embedding.
"""

import json
import logging
import time
from datetime import datetime, timezone

import numpy as np

from config.scoring_config import resolve_scoring_config_path
from db import DEFAULT_DB_PATH, get_connection
from db.schema import table_exists
from models.piaa_prior import DEFAULT_MODELS_DIR, PiaaPrior
from optimization.learning_policy import deferred_if_external
from optimization.weight_optimizer import WeightOptimizer, connected_groups, photo_folds
from utils.embedding import bytes_to_normalized_embedding

logger = logging.getLogger("facet.personal_ranker")

RNG_SEED = 42
MIN_COMPARISONS = 30
DEFAULT_MIN_IMPROVEMENT_PP = 2.0
DEFAULT_C = 1.0          # inverse L2 strength for the rank-smoothing penalty
DEFAULT_CV_FOLDS = 5
FOLDS_TO_CHOOSE = 3      # fewer than for the accuracy shown, so that more pairs can be tested
# From this many pairs on, each training chooses its own setting. With fewer, a wrong
# choice costs more than the right one gains when the taste is in the pictures themselves.
MIN_PAIRS_TO_CHOOSE = 150
# (C, weight of the embedding beside the scores); the first wins ties.
HEAD_SETTINGS = (
    (DEFAULT_C, 1.0),
    *((c, 1.0) for c in (1e-4, 1e-3, 1e-2, 1e-1)),
    *((c, share) for share in (0.1, 0.0) for c in (1e-3, 1e-2, 1e-1, 1.0)),
)
DEFAULT_SHRINKAGE_K = 10  # PIAA blend: lambda(n) = n / (n + k)
NOT_ENOUGH_CHOICES = ('not enough choices yet to measure the accuracy: '
                      'compare or cull more different photos')

# photos BLOB columns the ranker never reads (thumbnail is empty since the thumbnails
# have their own table). Excluded from the inference scan: they would be materialized for
# the whole library, then discarded, on a background thread inside the viewer.
_UNUSED_BLOB_COLS = frozenset({'thumbnail', 'histogram_data', 'caption_embedding'})

# Rows per write transaction. The inference pass rewrites a row per photo; doing
# that in one transaction holds SQLite's single write lock for the whole run, so
# an interactive rating write waits out busy_timeout and fails. Committing in
# slices releases the lock between them.
_WRITE_CHUNK = 2000

# Rows per keyset page of the inference scan. Iterating one cursor lazily while
# numpy scores each row keeps a read snapshot open for the whole (multi-minute)
# pass, so the WAL checkpointer cannot advance past the reader and `-wal` grows
# unbounded. Each page is fetched whole — bounding the snapshot to one page —
# and only the page is held in memory.
_SCAN_PAGE_ROWS = 2000

_ROWID_ALIAS = "_scan_rowid"

# The global-scope score a photo mirrors, repeated by every statement that reads
# it so the two can never drift apart.
_GLOBAL_LEARNED_SCORE = (
    "(SELECT ls.learned_score FROM learned_scores ls"
    "  WHERE ls.photo_path = photos.path"
    "    AND ls.category IS NULL AND ls.user_id IS NULL)"
)


def _load_piaa_config(config_path):
    """Read the ``piaa_prior`` block. Missing file/block -> disabled (flag off)."""
    try:
        from config_resolve import load_resolved
        block = load_resolved(config_path).get('piaa_prior', {})
    except Exception:
        return {'enabled': False}
    return block if isinstance(block, dict) else {'enabled': False}


def _lambda_n(n, k):
    """Cold-start blend weight: 0 at n=0, monotone -> 1 as n grows. k = shrinkage constant."""
    if n <= 0:
        return 0.0
    return float(n) / (float(n) + float(k))

# stats_cache key prefix for the latest per-scope train metrics, read by the
# /api/ranker/status endpoint to surface a "My Taste" confidence indicator.
_METRICS_KEY_PREFIX = "ranker_metrics"


def ranker_metrics_key(user_id=None, category=None) -> str:
    """stats_cache key for a scope's last-train metrics ('global'/'all' default)."""
    return f"{_METRICS_KEY_PREFIX}:{user_id or 'global'}:{category or 'all'}"


def _persist_ranker_metrics(db_path, category, user_id, result):
    """Persist the latest train metrics to stats_cache for the status endpoint.

    Best-effort: never let a metrics-cache failure break training.
    """
    payload = {
        'trained': True,
        'gated': bool(result.get('gated')),
        'written': int(result.get('written') or 0),
        'comparison_count': int(result.get('n_pairs') or 0),
        'cv_accuracy': result.get('cv_accuracy'),
        'baseline_accuracy': result.get('baseline_accuracy'),
        'improvement_pp': result.get('improvement_pp'),
        # PIAA: records which prior (if any) produced this scope's scores so a
        # prior re-fit can invalidate stale learned_scores.
        'mode': result.get('mode', 'personal'),
        'prior_version': result.get('prior_version'),
        'updated_at': datetime.now(timezone.utc).isoformat(),
    }
    try:
        with get_connection(db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO stats_cache (key, value, updated_at) VALUES (?, ?, ?)",
                (ranker_metrics_key(user_id, category), json.dumps(payload), time.time()),
            )
            conn.commit()
    except Exception:
        logger.debug("Failed to persist ranker metrics", exc_info=True)


def _has_moment_confidence(conn):
    """True when the photos table carries the narrative_moment_confidence column."""
    return 'narrative_moment_confidence' in {
        r[1] for r in conn.execute("PRAGMA table_info(photos)").fetchall()
    }


def _load_embeddings_and_aggregate(conn, paths):
    """Return {path: (normalized_embedding_or_None, aggregate_or_None, moment_confidence)}.

    ``moment_confidence`` is the F21 posterior (0..1), or 0.0 when the photo is
    unlabelled or the column is absent — appended to the ranker feature vector as
    one extra signal. A column of all-zeros (un-migrated DB) is a constant the
    feature scaler floors out, so the dimension stays consistent either way.
    """
    has_moment = _has_moment_confidence(conn)
    sel = "path, clip_embedding, aggregate"
    if has_moment:
        sel += ", narrative_moment_confidence"
    out = {}
    path_list = list(paths)
    for start in range(0, len(path_list), 900):
        chunk = path_list[start:start + 900]
        ph = ','.join('?' * len(chunk))
        for r in conn.execute(f"SELECT {sel} FROM photos WHERE path IN ({ph})", chunk):
            mc = r['narrative_moment_confidence'] if has_moment else None
            out[r['path']] = (
                bytes_to_normalized_embedding(r['clip_embedding']), r['aggregate'],
                float(mc) if mc is not None else 0.0,
            )
    return out


def _load_burst_scores(conn, paths, weights):
    """{path: heuristic burst score} — the keeper head's baseline comparator.

    Reads the same photos columns the auto-cull heuristic scores on (including
    the per-photo eyes_open_score / expression_score, which the burst fetcher
    also reads from photos), so the gate compares the keeper head against the
    exact heuristic pick.
    """
    from processing.burst_score import compute_burst_score
    from api.db_helpers import select_in_chunks
    cols = ("path, aggregate, aesthetic, tech_sharpness, is_blink, face_count, "
            "eyes_open_score, expression_score")
    out = {}
    for r in select_in_chunks(
            conn, f"SELECT {cols} FROM photos WHERE path IN ({{placeholders}})", paths):
        out[r['path']] = compute_burst_score(dict(r), weights)
    return out


def _look_alike_groups(conn, paths):
    """{path: key} shared by the photos of one burst, duplicate group or sequence set
    and by the files of one photo.

    Their embeddings are nearly equal, so a model trained on one of them has as
    good as seen the others.
    """
    from api.db_helpers import select_in_chunks
    links = []
    for r in select_in_chunks(
            conn, "SELECT path, burst_group_id, duplicate_group_id, sequence_kind, sequence_group_id "
                  "FROM photos WHERE path IN ({placeholders})", paths):
        path = r['path']
        links.append((path, path))
        if r['burst_group_id'] is not None:
            links.append((path, f"burst:{r['burst_group_id']}"))
        if r['duplicate_group_id'] is not None:
            links.append((path, f"duplicate:{r['duplicate_group_id']}"))
        if r['sequence_group_id'] is not None:
            links.append((path, f"{r['sequence_kind']}:{r['sequence_group_id']}"))
    if table_exists(conn, 'logical_asset_members'):
        for r in select_in_chunks(
                conn, "SELECT photo_path, asset_id FROM logical_asset_members "
                      "WHERE photo_path IN ({placeholders})", paths):
            links.append((r['photo_path'], f"asset:{r['asset_id']}"))
    return connected_groups(links)


def build_ranker_dataset(conn, optimizer, category=None, sources=None, user_id=None,
                         prior_models_dir=None, with_heuristic=False,
                         heuristic_weights=None):
    """Build the pairwise training dataset: difference vectors + labels + weights.

    Reuses ``optimizer._fetch_comparison_data`` for the per-photo metric vectors,
    then concatenates each photo's frozen embedding to form the feature
    ``[embedding ⊕ metric_vector]``. Pairs are dropped when either photo lacks an
    embedding or its embedding dimension differs from the dominant dimension
    (mixed CLIP-768 / SigLIP-1152 DBs train per-dim, on the majority).

    ``user_id`` scopes the comparisons to one user's rows plus legacy NULL rows
    (None = the global pooled default).

    ``prior_models_dir`` (None = disabled, the prior-free default) loads the PIAA
    cold-start prior for the dominant dim; when found the result also carries the
    prior object and the per-pair prior logit offset ``prior_diff`` used to fit
    the personal delta regularized toward the prior.

    Returns a dict with:
        diff        (n, F)  feature_a - feature_b
        y           (n,)    1 if 'a' won, 0 if 'b' won (ties excluded)
        weights     (n,)    per-pair SOURCE_WEIGHTS reliability
        agg_a, agg_b (n,)   aggregates, for the baseline comparator
        group_a, group_b    look-alike group key of each photo (_look_alike_groups)
        col_std     (F,)    per-column std (feature scaler, for inference)
        emb_dim, n_metrics, n_pairs
        prior       PiaaPrior or None
        prior_diff  (n,) prior mixed score(a) - score(b), or None
    """
    comparisons, X_a, X_b, winners, row_weights = optimizer._fetch_comparison_data(
        conn, category=category, include_ties=False, sources=sources, user_id=user_id
    )
    if not comparisons:
        return None

    paths = {c['photo_a'] for c in comparisons} | {c['photo_b'] for c in comparisons}
    emb_agg = _load_embeddings_and_aggregate(conn, paths)
    look_alikes = _look_alike_groups(conn, paths)
    from processing.burst_score import DEFAULT_BURST_WEIGHTS
    heur = (_load_burst_scores(conn, paths, heuristic_weights or DEFAULT_BURST_WEIGHTS)
            if with_heuristic else None)

    # Dominant embedding dimension among involved photos.
    dims = [e.shape[0] for (e, _, _) in emb_agg.values() if e is not None]
    if not dims:
        logger.warning("No comparison photos have embeddings — cannot train the ranker.")
        return None
    from collections import Counter
    emb_dim = Counter(dims).most_common(1)[0][0]

    prior = PiaaPrior.load(emb_dim, prior_models_dir) if prior_models_dir is not None else None

    feats_a, feats_b, y, weights, agg_a, agg_b = [], [], [], [], [], []
    prior_a, prior_b = [], []
    heur_a, heur_b = [], []
    group_a, group_b = [], []
    dropped = 0
    for i, c in enumerate(comparisons):
        ea, aa, mca = emb_agg.get(c['photo_a'], (None, None, 0.0))
        eb, ab, mcb = emb_agg.get(c['photo_b'], (None, None, 0.0))
        if ea is None or eb is None or ea.shape[0] != emb_dim or eb.shape[0] != emb_dim:
            dropped += 1
            continue
        # Feature = [embedding ⊕ metric_vector/10 ⊕ moment_confidence].
        feats_a.append(np.concatenate([ea, X_a[i] / 10.0, [mca]]))
        feats_b.append(np.concatenate([eb, X_b[i] / 10.0, [mcb]]))
        y.append(1 if winners[i] == 1 else 0)
        weights.append(float(row_weights[i]))
        agg_a.append(aa if aa is not None else 0.0)
        agg_b.append(ab if ab is not None else 0.0)
        group_a.append(look_alikes[c['photo_a']])
        group_b.append(look_alikes[c['photo_b']])
        if prior is not None:
            prior_a.append(prior.mixed_score(ea))
            prior_b.append(prior.mixed_score(eb))
        if heur is not None:
            heur_a.append(heur.get(c['photo_a'], 0.0))
            heur_b.append(heur.get(c['photo_b'], 0.0))

    if not feats_a:
        return None
    if dropped:
        logger.info("Dropped %d/%d pairs (missing or mismatched-dim embeddings)",
                    dropped, len(comparisons))

    Fa = np.asarray(feats_a, dtype=np.float64)
    Fb = np.asarray(feats_b, dtype=np.float64)
    diff = Fa - Fb
    # Per-column scale from the stacked photo features (mean cancels in the
    # difference; std does not). Floor at 1e-6 so constant columns don't blow up.
    col_std = np.concatenate([Fa, Fb], axis=0).std(axis=0)
    col_std[col_std < 1e-6] = 1e-6

    prior_diff = (np.asarray(prior_a, dtype=np.float64) - np.asarray(prior_b, dtype=np.float64)
                  if prior is not None else None)

    return {
        'diff': diff / col_std,
        'y': np.asarray(y, dtype=np.int64),
        'weights': np.asarray(weights, dtype=np.float64),
        'agg_a': np.asarray(agg_a, dtype=np.float64),
        'agg_b': np.asarray(agg_b, dtype=np.float64),
        'group_a': group_a,
        'group_b': group_b,
        'col_std': col_std,
        'emb_dim': emb_dim,
        'n_metrics': X_a.shape[1],
        'n_pairs': len(y),
        'prior': prior,
        'prior_diff': prior_diff,
        'heur_a': np.asarray(heur_a, dtype=np.float64) if with_heuristic else None,
        'heur_b': np.asarray(heur_b, dtype=np.float64) if with_heuristic else None,
    }


def _fit_logistic(diff, y, weights, C, scale=1.0):
    """Fit the L2-regularized pairwise logistic head (RankNet/BT), seeded.

    There is no intercept, so (d, a wins) and (-d, b wins) have the same loss: the
    model cannot exploit a/b ordering, and the signs are set so that both classes
    are present. ``C`` weighs each pair in both orders, as :func:`_fit_logistic_offset`
    does. The penalty sees each column times ``scale``, and a column with scale 0 is
    left out; the weights returned are for ``diff`` as passed.
    """
    from sklearn.linear_model import LogisticRegression
    if len(y) == 1:  # one pair is one class: split it in two halves
        diff, y, weights = np.repeat(diff, 2, axis=0), np.repeat(y, 2), np.repeat(weights, 2) / 2
    scale = np.broadcast_to(scale, diff.shape[1])
    used = scale != 0
    label = np.arange(len(y)) % 2
    X = (diff if used.all() else diff[:, used]) * scale[used]
    X[label != y] *= -1
    # L2 is the default penalty (the rank-smoothing the weight-optimizer CV lacks);
    # C is its inverse strength. solver='lbfgs' is deterministic given the seed.
    clf = LogisticRegression(
        fit_intercept=False, C=C, solver='lbfgs',
        max_iter=2000, random_state=RNG_SEED,
    )
    clf.fit(X, label, sample_weight=2 * weights)
    w = np.zeros(len(scale))
    w[used] = clf.coef_[0] * scale[used]
    return w


def _fit_logistic_offset(diff, y, weights, C, offset):
    """Pairwise-logistic delta with a fixed per-pair prior logit offset.

    Fits ``delta`` so ``sign(offset + delta·diff)`` predicts the winner, with an
    L2 penalty (strength ``1/C``) on ``delta`` — the personal head regularized
    *toward* the prior (``delta = 0`` is pure prior). Each pair enters in both
    orders. Deterministic: fixed zero start, L-BFGS-B.
    """
    from scipy.optimize import minimize
    X = np.concatenate([diff, -diff], axis=0)
    yy = np.concatenate([y, 1 - y]).astype(np.float64)
    off = np.concatenate([offset, -offset])
    ww = np.concatenate([weights, weights])
    lam = 1.0 / C

    def objective(d):
        z = off + X @ d
        loss = np.where(yy == 1.0, np.logaddexp(0.0, -z), np.logaddexp(0.0, z))
        prob = 1.0 / (1.0 + np.exp(-z))
        grad = X.T @ (ww * (prob - yy)) + lam * d
        return float((ww * loss).sum() + 0.5 * lam * float(d @ d)), grad

    res = minimize(objective, np.zeros(X.shape[1]), jac=True, method='L-BFGS-B',
                   options={'maxiter': 2000})
    return res.x


def _pairwise_accuracy(w, diff, y):
    """Fraction of pairs whose winner the model predicts (sign of w·diff)."""
    if len(y) == 0:
        return 0.0
    pred = (diff @ w) > 0
    return float((pred == (y == 1)).mean())


def _baseline_accuracy(comparator_a, comparator_b, y):
    """Share of pairs whose winner has the higher comparator value."""
    if len(y) == 0:
        return 0.0
    pred = comparator_a > comparator_b
    return float((pred == (y == 1)).mean())


def _heldout_splits(group_a, group_b, n_folds):
    """The (train, test) masks of each fold, or None if too few pairs can be tested.

    Each fold tests the pairs whose two photos are in it and trains on the pairs
    that touch none of its photos or their look-alikes.
    """
    fold_a, fold_b, n_used = photo_folds(group_a, group_b, n_folds)
    if n_used < n_folds:
        return None
    splits = [((fold_a != fold) & (fold_b != fold), (fold_a == fold) & (fold_b == fold))
              for fold in range(n_used)]
    splits = [(train, test) for train, test in splits if train.any() and test.any()]
    return splits if sum(test.sum() for _, test in splits) >= MIN_COMPARISONS else None


def _heldout_hits(y, splits, fit):
    """(correct, tested) masks over the pairs; ``fit(train, test)`` returns the test margins."""
    correct = np.zeros(len(y), dtype=bool)
    tested = np.zeros(len(y), dtype=bool)
    for train, test in splits:
        correct[test] = (fit(train, test) > 0) == (y[test] == 1)
        tested |= test
    return correct, tested


def _can_choose(data, n_folds):
    """Whether a setting can be chosen on all pairs and on the training part of every fold."""
    if len(data['y']) < MIN_PAIRS_TO_CHOOSE:
        return False
    group_a, group_b = np.asarray(data['group_a']), np.asarray(data['group_b'])
    splits = _heldout_splits(group_a, group_b, n_folds)
    return splits is not None and all(
        _heldout_splits(group_a[pairs], group_b[pairs], FOLDS_TO_CHOOSE)
        for pairs in [slice(None), *(train for train, _ in splits)])


def _choose_setting(diff, y, weights, group_a, group_b, emb_dim):
    """(C, column scale) of the HEAD_SETTINGS entry that is right on most held-out pairs."""
    settings = [(c, np.where(np.arange(diff.shape[1]) < emb_dim, share, 1.0))
                for c, share in HEAD_SETTINGS]
    hits = np.zeros(len(settings), dtype=int)
    for train, test in _heldout_splits(group_a, group_b, FOLDS_TO_CHOOSE):
        fold = diff[train], y[train], weights[train]
        held_out, a_wins = diff[test], y[test] == 1
        hits += [((held_out @ _fit_logistic(*fold, *setting) > 0) == a_wins).sum() for setting in settings]
    return settings[hits.argmax()]


def _fit_head(data, pairs, C):
    """Weights fitted on ``pairs``; with ``C`` None, in the setting chosen on those pairs alone."""
    diff, y, weights = data['diff'][pairs], data['y'][pairs], data['weights'][pairs]
    scale = 1.0
    if C is None:
        C, scale = _choose_setting(
            diff, y, weights, np.asarray(data['group_a'])[pairs], np.asarray(data['group_b'])[pairs],
            data['emb_dim'])
    return _fit_logistic(diff, y, weights, C, scale)


def heldout_accuracies(data, comparator_a, comparator_b, C, n_folds):
    """(model %, comparator %) on choices the model has not seen, or None.

    ``data`` is a :func:`build_ranker_dataset` result. Both figures pool the tests
    of :func:`_heldout_splits`; the comparator predicts the photo with the higher
    ``comparator`` value. With ``C`` None, which needs :func:`_can_choose`, every
    fold chooses its setting on its own training pairs, so the choice is tested too.

    None means there are not enough choices yet: too few separate groups of
    photos for ``n_folds`` parts, or fewer than ``MIN_COMPARISONS`` tested pairs
    (a densely compared set leaves most of its pairs across two folds).
    """
    y = data['y']
    splits = _heldout_splits(data['group_a'], data['group_b'], n_folds)
    if splits is None:
        return None
    correct, tested = _heldout_hits(y, splits, lambda train, test: (
        data['diff'][test] @ _fit_head(data, train, C)))
    baseline = _baseline_accuracy(comparator_a[tested], comparator_b[tested], y[tested])
    return float(correct[tested].mean()) * 100.0, baseline * 100.0


def accuracy_fields(heldout):
    """The accuracy fields of a train result; all None when nothing could be measured."""
    if heldout is None:
        return {'cv_accuracy': None, 'baseline_accuracy': None, 'improvement_pp': None}
    accuracy, baseline = heldout
    return {'cv_accuracy': round(accuracy, 1), 'baseline_accuracy': round(baseline, 1),
            'improvement_pp': round(accuracy - baseline, 1)}


def fit_with_result(data, heldout, C):
    """(weights fitted on every pair, the size and accuracy fields of the train result)."""
    diff, y = data['diff'], data['y']
    w = _fit_head(data, slice(None), C)
    return w, {
        'n_pairs': data['n_pairs'],
        'emb_dim': data['emb_dim'],
        'n_metrics': data['n_metrics'],
        **accuracy_fields(heldout),
        'train_accuracy': round(_pairwise_accuracy(w, diff, y) * 100.0, 1),
    }


def accuracy_text(result, comparator):
    """One line on a train result's accuracy for the log."""
    if result.get('cv_accuracy') is None:
        return 'accuracy not measured, not enough choices yet'
    return (f"held-out {result['cv_accuracy']:.1f}% vs {comparator} "
            f"{result['baseline_accuracy']:.1f}% ({result['improvement_pp']:+.1f} pp)")


def train_ranker(db_path=DEFAULT_DB_PATH, category=None, user_id=None,
                 sources=None, config_path=None,
                 C=None, n_folds=DEFAULT_CV_FOLDS,
                 min_improvement_pp=DEFAULT_MIN_IMPROVEMENT_PP, force=False,
                 write=True):
    """Train the personal ranker and (if gated) write learned_scores.

    Without a ``C`` the training chooses one, and how much the embedding counts
    beside the scores, on held-out pairs (see ``HEAD_SETTINGS``). It does so in the
    accuracy check and in the final fit, or in neither (see :func:`_can_choose`).
    The blend with the PIAA prior has a strength of its own and keeps ``DEFAULT_C``.

    Returns a result dict. On insufficient data or a failed gate (and not
    ``force``), returns ``{'error': ...}`` / ``{'gated': True, ...}`` and writes
    no personal scores, only the accuracy shown (see :func:`_train_unmeasured`).
    """
    config_path = resolve_scoring_config_path(config_path)
    deferred = deferred_if_external(config_path)
    if deferred is not None:
        return deferred
    piaa = _load_piaa_config(config_path)
    prior_enabled = bool(piaa.get('enabled', False))
    prior_models_dir = piaa.get('models_dir', DEFAULT_MODELS_DIR) if prior_enabled else None

    optimizer = WeightOptimizer(db_path, config_path)
    with get_connection(db_path) as conn:
        data = build_ranker_dataset(conn, optimizer, category=category, sources=sources,
                                    user_id=user_id, prior_models_dir=prior_models_dir)

    if data is None or data['n_pairs'] < MIN_COMPARISONS:
        n = 0 if data is None else data['n_pairs']
        return _train_unmeasured(db_path, piaa, category, user_id, data,
                                 f'insufficient comparisons: {n} < {MIN_COMPARISONS}', write)

    prior = data.get('prior')
    use_blend = prior_enabled and prior is not None and data.get('prior_diff') is not None
    if C is None and (use_blend or not _can_choose(data, n_folds)):
        C = DEFAULT_C
    heldout = heldout_accuracies(data, data['agg_a'], data['agg_b'], C, n_folds)
    if heldout is None and not force:
        return _train_unmeasured(db_path, piaa, category, user_id, data, NOT_ENOUGH_CHOICES, write)
    # Final model on all pairs.
    w, fitted = fit_with_result(data, heldout, C)
    result = {**fitted, 'category': category, 'user_id': user_id}

    if not force and heldout[0] - heldout[1] < min_improvement_pp:
        result['gated'] = True
        # The CV gate governs divergence from the prior, not whether we write:
        # a gated user with the prior on keeps prior-only scores, not nothing.
        if use_blend and write:
            result['written'] = _write_prior_scores(
                db_path, prior, data['emb_dim'], category, user_id, data['n_pairs'])
            result['mode'] = 'prior_only'
            result['prior_version'] = prior.version
        else:
            result['written'] = 0
            result['mode'] = _stored_scores_mode(db_path, category, user_id)
        logger.info(
            "Ranker gated: %s, below the %.1f pp threshold. Use force=True to write anyway.",
            accuracy_text(result, 'aggregate baseline'), min_improvement_pp,
        )
        _persist_ranker_metrics(db_path, category, user_id, result)
        return result

    if not write:
        result['written'] = 0
        return result

    if use_blend:
        lam = _lambda_n(data['n_pairs'], float(piaa.get('shrinkage_k', DEFAULT_SHRINKAGE_K)))
        delta = _fit_logistic_offset(data['diff'], data['y'], data['weights'], C,
                                     data['prior_diff'])
        written = _write_blended_scores(db_path, prior, delta, data['col_std'],
                                        data['emb_dim'], optimizer, category, user_id,
                                        data['n_pairs'], lam)
        result['mode'] = 'blend'
        result['prior_version'] = prior.version
        result['lambda'] = round(lam, 4)
    else:
        written = _write_learned_scores(db_path, w, data['col_std'], data['emb_dim'],
                                        optimizer, category, user_id, data['n_pairs'])
    result['gated'] = False
    result['written'] = written
    _persist_ranker_metrics(db_path, category, user_id, result)
    logger.info("Ranker written: %d learned_scores (%s)",
                written, accuracy_text(result, 'aggregate baseline'))
    return result


def _scaled_feature(row, emb, optimizer, category, col_std):
    """The ranker inference feature [embedding ⊕ metric/10 ⊕ moment_conf] / col_std."""
    mv = np.asarray(optimizer._metric_vector(row, category), dtype=np.float64) / 10.0
    mc = row.get('narrative_moment_confidence')
    mc = float(mc) if mc is not None else 0.0
    return np.concatenate([emb, mv, [mc]]) / col_std


def _scoring_columns(conn):
    """Every ``photos`` column except the BLOBs the ranker never reads.

    An exclude-list rather than an allow-list: the feature builder reads ~26
    columns via build_metric_vector AND whatever columns the user's category
    filters name (ScoringConfig.determine_category), so an allow-list would
    silently drop a column the moment a filter referenced a new one.
    """
    return [r[1] for r in conn.execute("PRAGMA table_info(photos)")
            if r[1] not in _UNUSED_BLOB_COLS]


def _collect_scored(db_path, emb_dim, raw_fn):
    """Return [(path, raw_score)] for every photo whose embedding matches emb_dim.

    ``raw_fn(row, emb)`` computes the un-normalized head output; percentile
    normalization happens once, later, in ``_persist_scores`` — the PIAA blend
    is applied HERE, on the raw scores, never after the rank/percentile step.

    Rows are read one keyset page at a time rather than materialized whole: a
    full library's embeddings alone take hundreds of MB, and this runs on a background
    thread inside the viewer process. Each page is exhausted before it is scored,
    so the read snapshot lasts a page rather than the whole run — a cursor held
    open across multi-minute numpy work pins the WAL and lets it grow unbounded.
    """
    scored = []
    with get_connection(db_path) as conn:
        cols = ", ".join(_scoring_columns(conn))
        query = (f"SELECT rowid AS {_ROWID_ALIAS}, {cols} FROM photos "
                 f"WHERE clip_embedding IS NOT NULL AND rowid > ? ORDER BY rowid LIMIT ?")
        last_rowid = 0
        while True:
            page = conn.execute(query, (last_rowid, _SCAN_PAGE_ROWS)).fetchall()
            if not page:
                return scored
            for r in page:
                row = dict(r)
                last_rowid = row.pop(_ROWID_ALIAS)
                emb = bytes_to_normalized_embedding(row['clip_embedding'])
                if emb is None or emb.shape[0] != emb_dim:
                    continue
                scored.append((row['path'], float(raw_fn(row, emb))))


def _mirror_learned_score(conn):
    """Copy the global learned_scores into photos.learned_score, in rowid slices.

    The gallery "My Taste" sort reads the denormalized column so it hits
    idx_learned_score instead of a per-row correlated subquery. The correlated
    SELECT is a primary-key probe (learned_scores.photo_path is the PK), and it
    yields NULL for photos that no longer have a score — so one statement both
    clears stale values and writes new ones, replacing a full-table NULL sweep
    plus a per-photo UPDATE.

    The subquery repeats the caller's global-scope predicate. photo_path is the
    whole primary key, so a photo carries at most one row across every scope; an
    unmatched per-user row left over from another scope's training must mirror as
    NULL, not leak into the global column.

    The ``IS NOT`` predicate (NULL-safe on both sides) restricts the write to
    rows whose score actually moved: without it every photo in the slice is
    rewritten, and a photos record carries its embeddings.
    """
    top = conn.execute("SELECT MAX(rowid) FROM photos").fetchone()[0]
    if top is None:
        return
    for start in range(1, top + 1, _WRITE_CHUNK):
        conn.execute(
            f"""UPDATE photos SET learned_score = {_GLOBAL_LEARNED_SCORE}
                WHERE rowid BETWEEN ? AND ?
                  AND learned_score IS NOT {_GLOBAL_LEARNED_SCORE}""",
            (start, start + _WRITE_CHUNK - 1),
        )
        conn.commit()


def _scope_clause(category, user_id):
    """``(sql, params)`` selecting exactly one (category, user) scope's rows."""
    if user_id is None:
        return "category IS ? AND user_id IS NULL", [category]
    return "category IS ? AND user_id = ?", [category, user_id]


def _delete_superseded_scores(conn, category, user_id, run_marker):
    """Drop the scope's rows this run did not rewrite, in committed slices.

    Every row the run wrote carries ``run_marker`` as its ``updated_at``, so what
    is left is exactly the photos that dropped out of the ranker and must stop
    sorting. Runs last, and only on rows the new scores did not replace, so an
    interrupted run leaves the PREVIOUS scores in place instead of a hole.
    """
    scope_sql, scope_params = _scope_clause(category, user_id)
    while True:
        deleted = conn.execute(
            f"""DELETE FROM learned_scores WHERE rowid IN (
                    SELECT rowid FROM learned_scores
                    WHERE {scope_sql} AND updated_at IS NOT ? LIMIT ?)""",
            (*scope_params, run_marker, _WRITE_CHUNK),
        ).rowcount
        conn.commit()
        if deleted < _WRITE_CHUNK:
            return


def _persist_scores(db_path, scored, category, user_id, n_pairs):
    """Percentile-normalize raw scores to 0-10 and write the (category, user) scope.

    Committed in _WRITE_CHUNK slices rather than one transaction: this runs on a
    background thread while the user is still rating, and SQLite's write lock is
    per database file, so one long transaction times out interactive writes. The
    cost is that a concurrent "My Taste" sort can observe a partially rebuilt
    table for a few seconds (missing rows read NULL and sink) — acceptable for an
    opt-in alternate sort, unlike failing the user's saves.

    New rows land first and the superseded ones are removed last, so the failure
    mode of a mid-run error is stale scores rather than missing ones: deleting
    the scope up front committed a hole that no later error could undo, and the
    caller (``optimization/auto_retrain._run_retrain``) swallows the exception.
    """
    if not scored:
        return 0
    raw = np.array([s for _, s in scored])
    order = np.argsort(np.argsort(raw))  # rank 0..n-1
    denom = max(1, len(raw) - 1)
    normalized = 10.0 * order / denom
    now = datetime.now(timezone.utc).isoformat()
    with get_connection(db_path) as conn:
        for start in range(0, len(scored), _WRITE_CHUNK):
            conn.executemany(
                """INSERT OR REPLACE INTO learned_scores
                   (photo_path, learned_score, comparison_count, category, updated_at, user_id)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                [
                    (path, float(normalized[start + i]), n_pairs, category, now, user_id)
                    for i, (path, _) in enumerate(scored[start:start + _WRITE_CHUNK])
                ],
            )
            conn.commit()
        _delete_superseded_scores(conn, category, user_id, now)
        if category is None and user_id is None:
            _mirror_learned_score(conn)
    return len(scored)


def _write_learned_scores(db_path, w, col_std, emb_dim, optimizer, category, user_id, n_pairs):
    """Score every embedded photo with the personal head and write learned_scores.

    Photos without an embedding of the trained dimension get no row (NULL → the
    opt-in sort skips them).
    """
    def raw_fn(row, emb):
        return _scaled_feature(row, emb, optimizer, category, col_std) @ w
    return _persist_scores(db_path, _collect_scored(db_path, emb_dim, raw_fn),
                           category, user_id, n_pairs)


def _write_prior_scores(db_path, prior, emb_dim, category, user_id, n_pairs):
    """Cold-start prior-only learned_scores: percentile-normalized prior head output."""
    return _persist_scores(
        db_path, _collect_scored(db_path, emb_dim, lambda row, emb: prior.mixed_score(emb)),
        category, user_id, n_pairs,
    )


def _write_blended_scores(db_path, prior, delta, col_std, emb_dim, optimizer,
                          category, user_id, n_pairs, lam):
    """Blend learned_scores: raw ``prior + lambda(n)·delta`` then a single percentile step."""
    def raw_fn(row, emb):
        feat = _scaled_feature(row, emb, optimizer, category, col_std)
        return prior.mixed_score(emb) + lam * float(feat @ delta)
    return _persist_scores(db_path, _collect_scored(db_path, emb_dim, raw_fn),
                           category, user_id, n_pairs)


def _dominant_photo_dim(db_path):
    """Most common embedding dimension across stored photos (byte length / 4), or None."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT length(clip_embedding) AS blob_len, COUNT(*) AS c FROM photos "
            "WHERE clip_embedding IS NOT NULL GROUP BY blob_len ORDER BY c DESC LIMIT 1"
        ).fetchone()
    if not row or not row['blob_len']:
        return None
    return int(row['blob_len']) // 4


def _stored_scores_mode(db_path, category, user_id):
    """How the scope's stored scores were made ('personal' if unknown), None without any."""
    scope_sql, scope_params = _scope_clause(category, user_id)
    with get_connection(db_path) as conn:
        if conn.execute(f"SELECT 1 FROM learned_scores WHERE {scope_sql} LIMIT 1",
                        scope_params).fetchone() is None:
            return None
        row = conn.execute("SELECT value FROM stats_cache WHERE key = ?",
                           (ranker_metrics_key(user_id, category),)).fetchone()
    return (json.loads(row['value']).get('mode') if row else None) or 'personal'


def _cold_start_prior(db_path, piaa, data):
    """``(prior, embedding dim)`` of the PIAA prior for this library; the prior may be None."""
    if data is not None and data.get('prior') is not None:
        return data['prior'], data['emb_dim']
    emb_dim = _dominant_photo_dim(db_path)
    models_dir = piaa.get('models_dir', DEFAULT_MODELS_DIR)
    return (PiaaPrior.load(emb_dim, models_dir) if emb_dim else None), emb_dim


def _train_unmeasured(db_path, piaa, category, user_id, data, error, write):
    """Result of a run whose choices are too few to measure an accuracy.

    Stored personal and blended scores stay. A scope without any gets prior-only
    scores when the PIAA prior is enabled and its file exists. The accuracy an
    earlier training stored is cleared: this run could not confirm it.
    """
    result = {'n_pairs': 0 if data is None else data['n_pairs'], **accuracy_fields(None),
              'mode': _stored_scores_mode(db_path, category, user_id),
              'category': category, 'user_id': user_id}
    prior = None
    if piaa.get('enabled', False) and result['mode'] in (None, 'prior_only'):
        prior, emb_dim = _cold_start_prior(db_path, piaa, data)
    if prior is None:
        result.update(error=error, gated=True, written=0)
    else:
        written = _write_prior_scores(db_path, prior, emb_dim, category, user_id,
                                      result['n_pairs']) if write else 0
        result.update(emb_dim=emb_dim, mode='prior_only', prior_version=prior.version,
                      gated=False, written=written)
        logger.info("PIAA cold start: wrote %d prior-only learned_scores (prior %s, n=%d)",
                    written, prior.version, result['n_pairs'])
    _persist_ranker_metrics(db_path, category, user_id, result)
    return result
