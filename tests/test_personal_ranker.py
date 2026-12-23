"""
Tests for the personal ranker (optimization/personal_ranker.py), Topic 1 steps 1-4.

Pure-function tests verify the RankNet/BT head separates a clean signal
(~100% train, held-out > 0.8). Integration tests verify the CV gate, the
<30-comparison guard, and that a passing gate writes learned_scores.
"""

import json
import sqlite3

import numpy as np
import pytest

from db.schema import init_database
from optimization import personal_ranker as pr
from optimization.weight_optimizer import photo_folds


def _pair_data(diff, y, group_a, group_b):
    """The part of a ranker dataset the held-out check reads."""
    return {'diff': diff, 'y': y, 'weights': np.ones(len(y)), 'group_a': group_a, 'group_b': group_b}


# --- pure-function tests (step 2 verify) ---

def test_fit_separates_single_feature():
    """One feature decides the winner -> ~100% train accuracy, held-out > 80%."""
    rng = np.random.default_rng(0)
    n, f = 200, 6
    a = rng.normal(size=(n, f))
    b = rng.normal(size=(n, f))
    diff = a - b
    # Feature 0 alone decides: a wins iff diff[:,0] > 0.
    y = (diff[:, 0] > 0).astype(np.int64)
    weights = np.ones(n)
    w = pr._fit_logistic(diff, y, weights, C=1.0)
    assert pr._pairwise_accuracy(w, diff, y) >= 0.99
    accuracy, baseline = pr.heldout_accuracies(
        _pair_data(diff, y, [f'a{i}' for i in range(n)], [f'b{i}' for i in range(n)]),
        np.zeros(n), np.ones(n), C=1.0, n_folds=5)
    assert accuracy > 80.0
    assert baseline == pytest.approx((y == 0).mean() * 100)
    # The decisive feature has the largest-magnitude weight.
    assert abs(w[0]) == pytest.approx(np.abs(w).max())


def test_baseline_accuracy():
    agg_a = np.array([8.0, 3.0, 5.0])
    agg_b = np.array([4.0, 6.0, 5.0])
    y = np.array([1, 1, 0])   # a, a(wrong-by-agg), b
    # pred = agg_a>agg_b -> [True, False, False]; correct vs y -> [T, F, T] = 2/3
    assert pr._baseline_accuracy(agg_a, agg_b, y) == pytest.approx(2 / 3)


def test_baseline_is_measured_on_the_tested_pairs_only():
    """A dense set leaves pairs across two folds: neither figure may count them."""
    rng = np.random.default_rng(1)
    pairs = np.array([rng.choice(60, size=2, replace=False) for _ in range(600)])
    group_a, group_b = ([f'p{i}' for i in column] for column in pairs.T)
    y = rng.integers(0, 2, size=600)
    fold_a, fold_b, _ = photo_folds(group_a, group_b, 5)
    tested = fold_a == fold_b
    assert pr.MIN_COMPARISONS <= tested.sum() < 300
    # The comparator is right on every tested pair and wrong on every other one.
    right = np.where(tested, y, 1 - y).astype(float)
    data = _pair_data(rng.normal(size=(600, 4)), y, group_a, group_b)
    _, baseline = pr.heldout_accuracies(data, right, 1 - right, C=1.0, n_folds=5)
    assert baseline == 100.0


def test_a_pair_across_two_folds_does_not_train_on_its_tested_photo():
    """Each photo wins by a random worth its features say nothing about: a coin flip."""
    rng = np.random.default_rng(3)
    pairs = np.array([rng.choice(60, size=2, replace=False) for _ in range(1500)])
    group_a, group_b = ([f'p{i}' for i in column] for column in pairs.T)
    features, worth = rng.normal(size=(60, 128)), rng.permutation(60)
    diff = features[pairs[:, 0]] - features[pairs[:, 1]]
    y = (worth[pairs[:, 0]] > worth[pairs[:, 1]]).astype(np.int64)
    accuracy, _ = pr.heldout_accuracies(_pair_data(diff, y, group_a, group_b),
                                        np.zeros(1500), np.ones(1500), C=1.0, n_folds=5)
    assert accuracy < 65.0


@pytest.mark.parametrize('groups, measured', [(4, False), (5, True)])
def test_accuracy_needs_a_separate_group_for_each_part(groups, measured):
    rng = np.random.default_rng(2)
    keys = [f'burst{i % groups}' for i in range(100)]
    data = _pair_data(rng.normal(size=(100, 4)), rng.integers(0, 2, size=100), keys, keys)
    heldout = pr.heldout_accuracies(data, np.zeros(100), np.ones(100), C=1.0, n_folds=5)
    assert (heldout is not None) is measured


def test_accuracy_needs_enough_tested_pairs():
    """Twelve photos compared with each other: enough pairs, but few inside one fold."""
    pairs = [(f'p{i}', f'p{j}') for i in range(12) for j in range(i)]
    group_a, group_b = zip(*pairs)
    fold_a, fold_b, _ = photo_folds(group_a, group_b, 5)
    assert 0 < (fold_a == fold_b).sum() < pr.MIN_COMPARISONS < len(pairs)
    rng, n = np.random.default_rng(4), len(pairs)
    data = _pair_data(rng.normal(size=(n, 4)), rng.integers(0, 2, size=n), group_a, group_b)
    assert pr.heldout_accuracies(data, np.zeros(n), np.ones(n), C=1.0, n_folds=5) is None


def test_accuracy_text_without_a_measurement():
    """--train-ranker-force and the PIAA cold start have no figure to print."""
    assert 'not enough choices yet' in pr.accuracy_text(pr.accuracy_fields(None), 'baseline')
    assert 'not enough choices yet' in pr.accuracy_text({'mode': 'prior_only'}, 'baseline')
    assert pr.accuracy_text(pr.accuracy_fields((61.04, 58.0)), 'baseline') == (
        'held-out 61.0% vs baseline 58.0% (+3.0 pp)')


# --- integration fixtures ---

_METRIC_COLS = (
    "aesthetic, quality_score, face_quality, face_sharpness, eye_sharpness, "
    "tech_sharpness, comp_score, power_point_score, leading_lines_score, "
    "exposure_score, color_score, contrast_score, dynamic_range_stops, "
    "mean_saturation, noise_sigma, isolation_bonus"
)
_METRIC_VALS = "5, 5, 5, 50, 5, 5, 5, 5, 5, 5, 5, 5, 7, 0.5, 1, 5"


def _emb_bytes(signal, dim=16, rng=None):
    """Embedding whose component 0 carries the preference signal."""
    v = np.full(dim, 0.1, dtype=np.float32)
    v[0] = signal
    if rng is not None:
        v[1:] += rng.normal(scale=0.01, size=dim - 1).astype(np.float32)
    return v.tobytes()


def _seed_photos(db_path, n=40, seed=3, aggregate="signal"):
    """Insert n photos; component-0 of the embedding is the preference signal.

    aggregate="signal" makes aggregate track the signal (baseline strong);
    aggregate="noise" makes it uninformative (baseline ~50%).
    """
    rng = np.random.default_rng(seed)
    conn = sqlite3.connect(db_path)
    signals = {}
    for i in range(n):
        s = float(rng.uniform(0.2, 2.0))
        path = f'/r/p{i:03d}.jpg'
        signals[path] = s
        agg = s * 5.0 if aggregate == "signal" else float(rng.uniform(1, 9))
        conn.execute(
            f"INSERT INTO photos (path, filename, clip_embedding, aggregate, {_METRIC_COLS}) "
            f"VALUES (?, ?, ?, ?, {_METRIC_VALS})",
            (path, f'p{i:03d}.jpg', _emb_bytes(s, rng=rng), agg),
        )
    conn.commit()
    conn.close()
    return signals


def _add_comparisons(db_path, signals, count=60, seed=11, by="signal"):
    """Pairs whose winner is decided by the embedding signal (or by aggregate)."""
    rng = np.random.default_rng(seed)
    paths = list(signals)
    conn = sqlite3.connect(db_path)
    added = 0
    while added < count:
        ia, ib = rng.choice(len(paths), size=2, replace=False)
        pa, pb = paths[ia], paths[ib]
        winner_path = pa if signals[pa] > signals[pb] else pb
        winner = 'a' if winner_path == pa else 'b'
        cur = conn.execute(
            "INSERT OR IGNORE INTO comparisons (photo_a_path, photo_b_path, winner, source) "
            "VALUES (?, ?, ?, 'vote')",
            (pa, pb, winner),
        )
        added += cur.rowcount
    conn.commit()
    conn.close()


@pytest.fixture()
def ranker_db(tmp_path):
    db_path = str(tmp_path / "ranker.db")
    init_database(db_path)
    return db_path


def _learned_count(db_path):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(
            "SELECT COUNT(*) FROM learned_scores WHERE learned_score IS NOT NULL"
        ).fetchone()[0]
    finally:
        conn.close()


# --- integration tests (steps 3-4) ---

def scores_only_data(n):
    """Pairs of photos seen once; the winner follows the 20 scores, never the 100 embedding columns."""
    rng = np.random.default_rng(4)
    diff = rng.normal(size=(n, 120))
    y = (diff[:, 100:] @ rng.normal(size=20) > 0).astype(np.int64)
    data = _pair_data(diff, y, [f'a{i}' for i in range(n)], [f'b{i}' for i in range(n)])
    return {**data, 'emb_dim': 100, 'n_metrics': 20, 'n_pairs': n}


def spy_on_the_choice(monkeypatch):
    """The first photos of the pairs each choice of a setting was made on."""
    seen, choose = [], pr._choose_setting

    def spy(diff, y, weights, group_a, *rest):
        seen.append(list(group_a))
        return choose(diff, y, weights, group_a, *rest)
    monkeypatch.setattr(pr, '_choose_setting', spy)
    return seen


@pytest.mark.parametrize('n', [1, 100])
def test_one_row_per_pair_fits_like_both_orders_of_it(n):
    from sklearn.linear_model import LogisticRegression
    data = scores_only_data(n)
    diff, y, weights = data['diff'], data['y'], np.linspace(0.5, 2.0, n)
    both = LogisticRegression(C=0.1, fit_intercept=False, max_iter=2000).fit(
        np.concatenate([diff, -diff]), np.concatenate([y, 1 - y]), np.concatenate([weights, weights]))
    np.testing.assert_allclose(pr._fit_logistic(diff, y, weights, 0.1), both.coef_[0], atol=1e-6)


def test_columns_without_weight_are_not_fitted(monkeypatch):
    from sklearn.linear_model import LogisticRegression
    data, fit, columns = scores_only_data(100), LogisticRegression.fit, []

    def spy(self, X, *args, **kwargs):
        columns.append(X.shape[1])
        return fit(self, X, *args, **kwargs)
    monkeypatch.setattr(LogisticRegression, 'fit', spy)
    scale = np.repeat([0.0, 1.0], [100, 20])
    w = pr._fit_logistic(data['diff'], data['y'], data['weights'], 0.1, scale)
    assert columns == [20]
    np.testing.assert_array_equal(w[:100], 0.0)
    np.testing.assert_array_equal(
        w[100:], pr._fit_logistic(data['diff'][:, 100:], data['y'], data['weights'], 0.1))


def test_scaled_fit_returns_weights_for_the_columns_as_passed():
    data = scores_only_data(100)
    diff, y, weights = data['diff'], data['y'], data['weights']
    scale = np.linspace(0.1, 1.0, 120)
    np.testing.assert_allclose(diff @ pr._fit_logistic(diff, y, weights, 0.1, scale),
                               diff * scale @ pr._fit_logistic(diff * scale, y, weights, 0.1))


def test_training_learns_that_only_the_scores_count():
    data = scores_only_data(200)
    zeros = np.zeros(200)
    fixed, _ = pr.heldout_accuracies(data, zeros, zeros, pr.DEFAULT_C, 5)
    chosen = pr.heldout_accuracies(data, zeros, zeros, None, 5)
    assert chosen[0] > fixed + 5
    w, _ = pr.fit_with_result(data, chosen, None)
    assert np.abs(w[:100]).max() < 0.2 * np.abs(w[100:]).max()


def test_the_setting_is_chosen_without_the_tested_pairs(monkeypatch):
    data = scores_only_data(200)
    seen = spy_on_the_choice(monkeypatch)
    pr.heldout_accuracies(data, np.zeros(200), np.zeros(200), None, 5)
    left_out = [name for groups in seen for name in set(data['group_a']) - set(groups)]
    assert sorted(left_out) == sorted(data['group_a'])


def add_separate_pairs(db_path, n):
    """``n`` pairs of photos seen once."""
    photos = [group[0] for group in seed_bursts(db_path, 2 * n, frames=1, dim=16)]
    add_pairs(db_path, list(zip(photos[::2], photos[1::2])))


def assert_trained_with_the_fixed_setting(db_path, choices):
    """The forced training chose nothing: its accuracy and scores are those of DEFAULT_C."""
    result = pr.train_ranker(db_path, force=True)
    written = _stored_scores(db_path)
    assert choices == []
    fixed = pr.train_ranker(db_path, force=True, C=pr.DEFAULT_C)
    assert result['cv_accuracy'] is not None
    assert result == fixed
    assert written == _stored_scores(db_path)


@pytest.mark.parametrize('n', [150, 185])
def test_every_fold_and_the_written_model_choose_from_150_pairs_on(ranker_db, monkeypatch, n):
    add_separate_pairs(ranker_db, n)
    choices = spy_on_the_choice(monkeypatch)
    pr.train_ranker(ranker_db, force=True)
    assert [len(pairs) for pairs in choices] == [n * 4 // 5] * 5 + [n]


def test_149_pairs_keep_the_fixed_setting(ranker_db, monkeypatch):
    add_separate_pairs(ranker_db, 149)
    assert_trained_with_the_fixed_setting(ranker_db, spy_on_the_choice(monkeypatch))


def add_dense_pairs(db_path, photos, n, seed):
    """``n`` different pairs among a few photos, so most of them fall across two folds."""
    paths = [group[0] for group in seed_bursts(db_path, photos, frames=1, dim=16)]
    rng, pairs = np.random.default_rng(seed), set()
    while len(pairs) < n:
        a, b = (int(i) for i in rng.choice(photos, 2, replace=False))
        if (b, a) not in pairs:
            pairs.add((a, b))
    add_pairs(db_path, [(paths[a], paths[b]) for a, b in sorted(pairs)])


def test_the_choice_needs_less_than_the_accuracy_shown(ranker_db, monkeypatch):
    """Every fold chooses, though the training part of one is too small to test as strictly as the figure."""
    add_dense_pairs(ranker_db, photos=140, n=160, seed=2)
    choices = spy_on_the_choice(monkeypatch)
    pr.train_ranker(ranker_db, force=True)
    assert len(choices) == 6


def test_one_fold_that_cannot_choose_keeps_the_whole_training_fixed(ranker_db, monkeypatch):
    """The accuracy tests 32 pairs, but the training part of a fold leaves fewer than 30 to choose on."""
    add_dense_pairs(ranker_db, photos=60, n=160, seed=0)
    assert_trained_with_the_fixed_setting(ranker_db, spy_on_the_choice(monkeypatch))


def test_too_few_comparisons_returns_error(ranker_db):
    signals = _seed_photos(ranker_db, n=20, aggregate="noise")
    _add_comparisons(ranker_db, signals, count=10)
    store_accuracy(ranker_db)
    result = pr.train_ranker(ranker_db)
    assert 'error' in result
    assert result['n_pairs'] < pr.MIN_COMPARISONS
    assert _learned_count(ranker_db) == 0
    assert_no_accuracy_shown(ranker_db)


def test_embedding_signal_beats_baseline_and_writes(ranker_db):
    # Winner decided by embedding signal; aggregate is uninformative (~50% baseline).
    signals = _seed_photos(ranker_db, n=40, aggregate="noise")
    _add_comparisons(ranker_db, signals, count=300)
    result = pr.train_ranker(ranker_db, min_improvement_pp=2.0)
    assert 'error' not in result
    assert result['cv_accuracy'] > 80.0
    assert result['cv_accuracy'] - result['baseline_accuracy'] >= 2.0
    assert result['gated'] is False
    assert result['written'] > 0
    assert _learned_count(ranker_db) == result['written']


def test_gate_blocks_when_no_improvement_over_aggregate(ranker_db):
    # Winner perfectly tracks aggregate -> baseline ~100%, ranker can't beat it -> gated.
    signals = _seed_photos(ranker_db, n=40, aggregate="signal")
    _add_comparisons(ranker_db, signals, count=300)
    result = pr.train_ranker(ranker_db, min_improvement_pp=2.0)
    assert result.get('gated') is True
    assert result['written'] == 0
    assert _learned_count(ranker_db) == 0


def test_force_writes_despite_gate(ranker_db):
    signals = _seed_photos(ranker_db, n=40, aggregate="signal")
    _add_comparisons(ranker_db, signals, count=80)
    result = pr.train_ranker(ranker_db, min_improvement_pp=2.0, force=True)
    assert result['gated'] is False
    assert result['written'] > 0
    assert _learned_count(ranker_db) > 0


# --- the held-out check sees no photo, and no look-alike, twice ---

def seed_bursts(db_path, bursts, frames=6, dim=128, seed=5, column='burst_group_id'):
    """``bursts`` groups of nearly equal random embeddings; returns the paths of each."""
    rng = np.random.default_rng(seed)
    groups = []
    with sqlite3.connect(db_path) as conn:
        for g in range(bursts):
            look = rng.normal(size=dim)
            groups.append([f'/b/{g:03d}_{f}.jpg' for f in range(frames)])
            for path in groups[-1]:
                emb = (look + rng.normal(scale=0.3, size=dim)).astype(np.float32).tobytes()
                conn.execute(
                    f"INSERT INTO photos (path, filename, clip_embedding, aggregate, {column}, {_METRIC_COLS}) "
                    f"VALUES (?, ?, ?, ?, ?, {_METRIC_VALS})",
                    (path, path[3:], emb, float(rng.uniform(1, 9)), g + 1))
    conn.close()
    return groups


def add_pairs(db_path, pairs, source='culling'):
    """Store ``(winner, loser)`` pairs."""
    with sqlite3.connect(db_path) as conn:
        conn.executemany(
            "INSERT INTO comparisons (photo_a_path, photo_b_path, winner, source) VALUES (?, ?, ?, ?)",
            [(*sorted(p), 'a' if p[0] < p[1] else 'b', source) for p in pairs])
    conn.close()


def random_keeper_pairs(groups, seed=9):
    """One frame of each burst kept by chance against all the others: nothing to learn."""
    rng = np.random.default_rng(seed)
    kept = [group[rng.integers(len(group))] for group in groups]
    return [(k, path) for k, group in zip(kept, groups) for path in group if path != k]


def test_random_keepers_report_a_coin_flip_and_write_nothing(ranker_db):
    """The kept frame of a burst wins all its pairs, which a split on pairs reads as taste."""
    add_pairs(ranker_db, random_keeper_pairs(seed_bursts(ranker_db, 80)))
    # Far above the shipped limit, which a coin flip passes now and then.
    result = pr.train_ranker(ranker_db, min_improvement_pp=20.0)
    assert result['n_pairs'] == 400
    assert 40.0 < result['cv_accuracy'] < 60.0
    assert result['gated'] is True
    assert _learned_count(ranker_db) == 0


@pytest.mark.parametrize('column', ['burst_group_id', 'duplicate_group_id', 'sequence_group_id',
                                    'files of one photo'])
def test_look_alikes_of_a_trained_photo_are_not_tested(ranker_db, column):
    """No photo is in two pairs, but every winner looks like the winners of its sibling pairs."""
    linked = column == 'files of one photo'
    groups = seed_bursts(ranker_db, 80, column='burst_group_id' if linked else column)
    if linked:
        with sqlite3.connect(ranker_db) as conn:
            conn.execute("UPDATE photos SET burst_group_id = NULL")
            conn.executemany("INSERT INTO logical_assets VALUES (?, NULL, 1)",
                             [(f'photo{g}',) for g in range(len(groups))])
            conn.executemany("INSERT INTO logical_asset_members VALUES (?, ?, ?)",
                             [(f'photo{g}', path, i) for g, group in enumerate(groups)
                              for i, path in enumerate(group)])
        conn.close()
    if column == 'sequence_group_id':
        with sqlite3.connect(ranker_db) as conn:
            conn.execute("UPDATE photos SET sequence_kind = 'bracket'")
        conn.close()
    add_pairs(ranker_db, [pair for a, b in zip(groups[::2], groups[1::2]) for pair in zip(a, b)])
    result = pr.train_ranker(ranker_db, write=False)
    assert result['n_pairs'] == 240
    assert result['cv_accuracy'] < 65.0


def test_equal_group_numbers_of_different_kinds_stay_apart(ranker_db):
    groups = seed_bursts(ranker_db, 4, frames=2)
    kinds = ["burst_group_id = 1", "duplicate_group_id = 1",
             "sequence_kind = 'bracket', sequence_group_id = 1",
             "sequence_kind = 'panorama', sequence_group_id = 1"]
    with pr.get_connection(ranker_db) as conn:
        conn.execute("UPDATE photos SET burst_group_id = NULL")
        for kind, group in zip(kinds, groups):
            conn.execute(f"UPDATE photos SET {kind} WHERE path IN (?, ?)", group)
        keys = pr._look_alike_groups(conn, [path for group in groups for path in group])
    assert all(keys[a] == keys[b] for a, b in groups)
    assert len(set(keys.values())) == 4


def store_accuracy(db_path, mode='personal'):
    """The accuracy an earlier training left for the badge."""
    pr._persist_ranker_metrics(db_path, None, None,
                               {'cv_accuracy': 91.0, 'baseline_accuracy': 50.0, 'mode': mode})


def assert_no_accuracy_shown(db_path):
    metrics = _status_metrics(db_path)
    assert metrics['cv_accuracy'] is None and metrics['baseline_accuracy'] is None


def _status_metrics(db_path):
    conn = sqlite3.connect(db_path)
    try:
        return json.loads(conn.execute("SELECT value FROM stats_cache WHERE key = ?",
                                       (pr.ranker_metrics_key(),)).fetchone()[0])
    finally:
        conn.close()


@pytest.mark.parametrize('bursts, frames', [(4, 12), (1, 40), (4, 45)])  # the last has over 150 pairs
def test_too_few_bursts_say_so_and_keep_the_stored_scores(ranker_db, bursts, frames):
    """Enough pairs, but too few separate groups: no figure, and no earlier one left standing."""
    groups = seed_bursts(ranker_db, bursts, frames=frames)
    add_pairs(ranker_db, random_keeper_pairs(groups))
    pr._persist_scores(ranker_db, [(p, float(i)) for i, p in enumerate(groups[0])], None, None, n_pairs=39)
    store_accuracy(ranker_db)
    before = _stored_scores(ranker_db)

    result = pr.train_ranker(ranker_db)
    assert 'not enough choices yet' in result['error']
    assert result['n_pairs'] >= pr.MIN_COMPARISONS
    assert _stored_scores(ranker_db) == before
    assert_no_accuracy_shown(ranker_db)

    forced = pr.train_ranker(ranker_db, force=True)
    assert forced['written'] == bursts * frames
    assert forced['cv_accuracy'] is None


def test_a_failed_check_keeps_the_stored_scores_and_shows_its_accuracy(ranker_db):
    signals = _seed_photos(ranker_db, n=40, aggregate="signal")
    _add_comparisons(ranker_db, signals, count=300)
    pr._persist_scores(ranker_db, _scored_rows(40), None, None, n_pairs=50)
    before = _stored_scores(ranker_db)
    result = pr.train_ranker(ranker_db)
    assert result['gated'] is True
    assert _stored_scores(ranker_db) == before
    assert _status_metrics(ranker_db)['cv_accuracy'] == result['cv_accuracy']


# --- inference scan: narrow columns, streamed rows (issue #76) ---

def test_scoring_columns_exclude_unused_blobs(ranker_db):
    """The inference scan must not pull thumbnails it never reads.

    Regression: _collect_scored ran SELECT * and materialized every row, so a
    ~126k-photo library dragged ~5.9 GB of thumbnail BLOBs into RAM on a
    background thread inside the viewer process.
    """
    conn = sqlite3.connect(ranker_db)
    try:
        cols = pr._scoring_columns(conn)
        all_cols = {r[1] for r in conn.execute("PRAGMA table_info(photos)")}
    finally:
        conn.close()

    assert 'thumbnail' not in cols
    assert 'histogram_data' not in cols
    assert 'caption_embedding' not in cols
    # Everything else survives: the feature builder reads config-driven columns,
    # so an allow-list would silently drop one the moment a filter named it.
    assert set(cols) == all_cols - set(pr._UNUSED_BLOB_COLS)
    assert 'clip_embedding' in cols, "the embedding IS the feature"


def test_collect_scored_pages_over_every_row(ranker_db, monkeypatch):
    """Keyset paging must cover the library exactly once.

    The scan reads a page at a time so the read snapshot cannot span the whole
    (multi-minute) scoring loop and pin the WAL. A wrong keyset bound would
    silently drop or repeat rows at every page boundary.
    """
    _seed_photos(ranker_db, n=25)
    monkeypatch.setattr(pr, "_SCAN_PAGE_ROWS", 3)

    scored = pr._collect_scored(ranker_db, emb_dim=16, raw_fn=lambda row, emb: float(emb[0]))
    paths = [p for p, _ in scored]

    assert len(paths) == 25
    assert len(set(paths)) == 25
    assert paths == sorted(paths)


def test_collect_scored_matches_a_select_star_scan(ranker_db):
    """Narrowing the column list must not change a single score."""
    _seed_photos(ranker_db, n=25)

    def raw_fn(row, emb):
        return float(emb[0]) + float(row['aggregate'] or 0.0)

    narrow = pr._collect_scored(ranker_db, emb_dim=16, raw_fn=raw_fn)

    conn = sqlite3.connect(ranker_db)
    conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM photos WHERE clip_embedding IS NOT NULL")]
    finally:
        conn.close()
    from utils.embedding import bytes_to_normalized_embedding
    expected = [(r['path'], float(raw_fn(r, bytes_to_normalized_embedding(r['clip_embedding']))))
                for r in rows]

    assert narrow == expected


# --- write path: chunked commits (issue #76) ---

def _scored_rows(n):
    return [(f'/r/p{i:03d}.jpg', float(i)) for i in range(n)]


def test_persist_scores_commits_in_chunks(ranker_db, monkeypatch):
    """One transaction over the whole library holds SQLite's write lock.

    Regression: DELETE + N inserts + a full-table NULL sweep + N per-row updates
    committed once, so an interactive rating write waited out busy_timeout and
    500'd. Committing in slices releases the lock between them.
    """
    _seed_photos(ranker_db, n=12)
    monkeypatch.setattr(pr, "_WRITE_CHUNK", 3)

    commits = {"n": 0}
    real_connection = pr.get_connection

    from contextlib import contextmanager

    class _CountingConn:
        """sqlite3.Connection.commit is read-only, so proxy the connection."""

        def __init__(self, conn):
            self._conn = conn

        def __getattr__(self, name):
            return getattr(self._conn, name)

        def commit(self):
            commits["n"] += 1
            return self._conn.commit()

    @contextmanager
    def counting_connection(db_path, *args, **kwargs):
        with real_connection(db_path, *args, **kwargs) as conn:
            yield _CountingConn(conn)

    monkeypatch.setattr(pr, "get_connection", counting_connection)
    written = pr._persist_scores(ranker_db, _scored_rows(12), None, None, n_pairs=7)

    assert written == 12
    # 1 delete + 4 insert slices + at least one mirror slice.
    assert commits["n"] >= 6, f"expected several commits, got {commits['n']}"


def test_persist_scores_result_matches_a_single_transaction(ranker_db):
    """Chunking is a locking change only — the stored rows must be identical."""
    _seed_photos(ranker_db, n=12)
    scored = _scored_rows(12)
    pr._persist_scores(ranker_db, scored, None, None, n_pairs=7)

    conn = sqlite3.connect(ranker_db)
    try:
        stored = dict(conn.execute(
            "SELECT photo_path, learned_score FROM learned_scores").fetchall())
        mirrored = dict(conn.execute(
            "SELECT path, learned_score FROM photos WHERE learned_score IS NOT NULL").fetchall())
    finally:
        conn.close()

    # Percentile-normalized 0..10 over the rank order, exactly as before.
    expected = {path: 10.0 * i / 11 for i, (path, _) in enumerate(scored)}
    assert stored == pytest.approx(expected)
    assert mirrored == pytest.approx(expected)


def test_mirror_clears_scores_photos_no_longer_have(ranker_db):
    """The set-based mirror replaces a full-table NULL sweep — it must still clear."""
    _seed_photos(ranker_db, n=12)
    pr._persist_scores(ranker_db, _scored_rows(12), None, None, n_pairs=7)
    # Second run scores only half the library; the rest must go back to NULL.
    pr._persist_scores(ranker_db, _scored_rows(6), None, None, n_pairs=7)

    conn = sqlite3.connect(ranker_db)
    try:
        non_null = conn.execute(
            "SELECT COUNT(*) FROM photos WHERE learned_score IS NOT NULL").fetchone()[0]
    finally:
        conn.close()
    assert non_null == 6, "photos dropped from the ranker must not keep a stale score"


def _stored_scores(db_path):
    conn = sqlite3.connect(db_path)
    try:
        return dict(conn.execute("SELECT photo_path, learned_score FROM learned_scores").fetchall())
    finally:
        conn.close()


def test_persist_scores_failure_mid_loop_keeps_the_previous_scores(ranker_db, monkeypatch):
    """A failed rewrite must leave the OLD scores, never a truncated table.

    Regression: the scope was DELETEd — and committed — before the first INSERT,
    so an error partway through the chunked inserts left learned_scores
    permanently truncated-plus-partial while photos.learned_score still held the
    previous run's values. _run_retrain swallows the exception, so nothing
    retried and nothing rolled back.
    """
    _seed_photos(ranker_db, n=12)
    monkeypatch.setattr(pr, "_WRITE_CHUNK", 3)
    pr._persist_scores(ranker_db, _scored_rows(12), None, None, n_pairs=7)
    before = _stored_scores(ranker_db)
    assert len(before) == 12

    real_connection = pr.get_connection

    from contextlib import contextmanager

    class _FailingConn:
        """Fails the SECOND insert slice, mid-loop, with the first committed."""

        def __init__(self, conn):
            self._conn = conn
            self._slices = 0

        def __getattr__(self, name):
            return getattr(self._conn, name)

        def executemany(self, *args, **kwargs):
            self._slices += 1
            if self._slices == 2:
                raise sqlite3.OperationalError("disk I/O error")
            return self._conn.executemany(*args, **kwargs)

    @contextmanager
    def failing_connection(db_path, *args, **kwargs):
        with real_connection(db_path, *args, **kwargs) as conn:
            yield _FailingConn(conn)

    monkeypatch.setattr(pr, "get_connection", failing_connection)
    reversed_scores = [(path, 11.0 - i) for i, (path, _) in enumerate(_scored_rows(12))]
    with pytest.raises(sqlite3.OperationalError):
        pr._persist_scores(ranker_db, reversed_scores, None, None, n_pairs=9)

    after = _stored_scores(ranker_db)
    assert len(after) == 12, "a mid-run failure must not truncate the scope"
    # The first slice landed with the new ranking; everything past the failure
    # still carries the previous run's score rather than nothing.
    assert after['/r/p000.jpg'] == pytest.approx(10.0)
    for i in range(3, 12):
        path = f'/r/p{i:03d}.jpg'
        assert after[path] == pytest.approx(before[path])


def test_mirror_skips_rows_whose_score_did_not_change(ranker_db):
    """Re-mirroring an unchanged score must not rewrite the photo row."""
    _seed_photos(ranker_db, n=12)
    pr._persist_scores(ranker_db, _scored_rows(12), None, None, n_pairs=7)

    conn = sqlite3.connect(ranker_db)
    try:
        unchanged_before = conn.total_changes
        pr._mirror_learned_score(conn)
        assert conn.total_changes == unchanged_before, "unchanged rows were rewritten"

        conn.execute("UPDATE learned_scores SET learned_score = 9.5 WHERE photo_path = ?",
                     ('/r/p004.jpg',))
        conn.commit()
        changed_before = conn.total_changes
        pr._mirror_learned_score(conn)
        assert conn.total_changes - changed_before == 1, "the changed row must still be written"
        assert conn.execute(
            "SELECT learned_score FROM photos WHERE path = ?", ('/r/p004.jpg',)
        ).fetchone()[0] == pytest.approx(9.5)
    finally:
        conn.close()


def test_mirror_ignores_rows_from_another_scope(ranker_db):
    """A per-user row must not leak into the global photos.learned_score.

    photo_path is the whole primary key of learned_scores, so a photo carries at
    most one row across all scopes. The global mirror therefore has to repeat the
    (category IS NULL AND user_id IS NULL) predicate, or a leftover per-user row
    would be mirrored as if it were the global score.
    """
    _seed_photos(ranker_db, n=12)
    conn = sqlite3.connect(ranker_db)
    try:
        conn.execute(
            "INSERT INTO learned_scores (photo_path, learned_score, comparison_count, "
            "category, updated_at, user_id) VALUES (?, 9.9, 1, NULL, 'now', 'alice')",
            ('/r/p011.jpg',))
        conn.commit()
    finally:
        conn.close()

    # Global training scores only the first 6 photos; p011 stays alice-only.
    pr._persist_scores(ranker_db, _scored_rows(6), None, None, n_pairs=7)

    conn = sqlite3.connect(ranker_db)
    try:
        leaked = conn.execute(
            "SELECT learned_score FROM photos WHERE path = ?", ('/r/p011.jpg',)).fetchone()[0]
    finally:
        conn.close()
    assert leaked is None, "another scope's score leaked into the global mirror"
