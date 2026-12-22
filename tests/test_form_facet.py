"""Form facet + Matsuda colour harmony (analyzers/form_facet.py).

Synthetic-image unit tests: symmetry ranks mirror-symmetric over asymmetric
frames, balance ranks centred over off-centre mass, edge entropy ranks noise
over a single-orientation gradient, harmony is NULL for monochrome and ranks a
complementary palette over a clashing one, and every metric is stable across
input resolutions (fixed 512px working size).
"""

import threading

import numpy as np
import pytest
from PIL import Image

from concurrent.futures import ThreadPoolExecutor

from analyzers.form_facet import (
    FORM_METRIC_COLUMNS, _distinct_rows, _working_image, compute_form_metrics, warmup,
)


def _to_image(arr):
    return Image.fromarray(arr.astype(np.uint8), mode="RGB")


def _vertical_gradient(size=256):
    """Top-to-bottom luminance ramp: left-right symmetric, single edge orientation."""
    ramp = np.linspace(0, 255, size, dtype=np.uint8)
    arr = np.repeat(ramp[:, None], size, axis=1)
    return _to_image(np.stack([arr] * 3, axis=-1))


def _half_black_half_white(size=256):
    """Left half black, right half white: maximally left-right asymmetric."""
    arr = np.zeros((size, size, 3), dtype=np.uint8)
    arr[:, size // 2:] = 255
    return _to_image(arr)


def _blob(cx, cy, size=256, radius=30):
    """White disc on black at (cx, cy) in relative coordinates."""
    ys, xs = np.mgrid[0:size, 0:size]
    mask = (xs - cx * size) ** 2 + (ys - cy * size) ** 2 <= radius ** 2
    arr = np.zeros((size, size, 3), dtype=np.uint8)
    arr[mask] = 255
    return _to_image(arr)


def _noise(size=256, seed=42):
    rng = np.random.default_rng(seed)
    return _to_image(rng.integers(0, 256, (size, size, 3)))


def _hue_stripes(hues_deg, size=256, sat=255, val=230):
    """Vertical stripes of the given HSV hues (degrees), fully saturated."""
    arr = np.zeros((size, size, 3), dtype=np.uint8)
    stripe = size // len(hues_deg)
    for i, hue in enumerate(hues_deg):
        arr[:, i * stripe:(i + 1) * stripe] = (round(hue / 360.0 * 255), sat, val)
    return Image.fromarray(arr, mode="HSV").convert("RGB")


def test_returns_all_columns_in_range():
    metrics = compute_form_metrics(_noise())
    assert set(metrics) == set(FORM_METRIC_COLUMNS)
    for col, value in metrics.items():
        assert value is not None, col
        assert 0.0 <= value <= 10.0, (col, value)


def test_none_image_returns_all_none():
    metrics = compute_form_metrics(None)
    assert set(metrics) == set(FORM_METRIC_COLUMNS)
    assert all(v is None for v in metrics.values())


def test_symmetric_scores_higher_than_asymmetric():
    symmetric = compute_form_metrics(_vertical_gradient())["form_symmetry"]
    asymmetric = compute_form_metrics(_half_black_half_white())["form_symmetry"]
    assert symmetric > asymmetric
    assert symmetric > 9.0
    assert asymmetric < 1.0


def test_centered_blob_more_balanced_than_corner_blob():
    centered = compute_form_metrics(_blob(0.5, 0.5))["form_balance"]
    corner = compute_form_metrics(_blob(0.15, 0.15))["form_balance"]
    assert centered > corner
    assert centered > 9.0


def test_gradient_edge_entropy_below_noise():
    gradient = compute_form_metrics(_vertical_gradient())["form_edge_entropy"]
    noise = compute_form_metrics(_noise())["form_edge_entropy"]
    assert gradient < noise
    assert noise > 8.0


def test_noise_fractal_dimension_above_single_line():
    line = compute_form_metrics(_half_black_half_white())["form_fractal"]
    noise = compute_form_metrics(_noise())["form_fractal"]
    assert noise > line


def test_monochrome_harmony_is_none():
    gray = _to_image(np.full((256, 256, 3), 128))
    assert compute_form_metrics(gray)["color_harmony"] is None
    assert compute_form_metrics(_vertical_gradient())["color_harmony"] is None


def test_complementary_palette_beats_clashing_palette():
    complementary = compute_form_metrics(_hue_stripes([30, 210]))["color_harmony"]
    clashing = compute_form_metrics(_hue_stripes([0, 72, 144, 216, 288]))["color_harmony"]
    assert complementary is not None and clashing is not None
    assert complementary >= clashing
    assert complementary > 9.0


def test_working_size_consistency_across_input_resolutions():
    """Scan (full decode) and backfill (640px thumbnail) must agree.

    The same synthetic scene rendered large and thumbnail-sized goes through
    the fixed 512px working size, so every metric stays within tolerance.
    """
    rng = np.random.default_rng(7)
    size = 2048
    ys, xs = np.mgrid[0:size, 0:size]
    base = (xs / size * 120 + ys / size * 80).astype(np.float32)
    mask = (xs - size * 0.55) ** 2 + (ys - size * 0.45) ** 2 <= (size * 0.15) ** 2
    scene = np.stack([
        base + mask * 90,
        base * 0.6 + (~mask) * 40,
        255 - base,
    ], axis=-1)
    scene += rng.normal(0, 6, scene.shape)
    img = _to_image(np.clip(scene, 0, 255))

    large = compute_form_metrics(img.resize((1024, 1024), Image.Resampling.LANCZOS))
    thumb = compute_form_metrics(img.resize((640, 640), Image.Resampling.LANCZOS))
    for col in FORM_METRIC_COLUMNS:
        assert large[col] is not None and thumb[col] is not None, col
        assert large[col] == pytest.approx(thumb[col], abs=1.0), col


def test_warmup_is_idempotent(monkeypatch):
    from analyzers import form_facet

    calls = []

    class _SpyKMeans:
        def __init__(self, *args, **kwargs):
            calls.append((args, kwargs))

        def fit_predict(self, points, sample_weight=None):
            return np.zeros(len(points), dtype=int)

    monkeypatch.setattr(form_facet, "_WARMED", False)
    monkeypatch.setattr("sklearn.cluster.KMeans", _SpyKMeans)

    warmup()
    warmup()

    assert len(calls) == 1


def test_concurrent_color_harmony_does_not_deadlock():
    """Regression guard for issue #55.

    Several worker threads compute form metrics (hence KMeans) at once. warmup()
    pre-initializes the native thread pools and _color_harmony serializes the fit
    under a lock, so the concurrent KMeans path completes instead of deadlocking
    in libgomp init. The deadlock is a race, so this is a functional smoke guard
    (it times out loudly rather than deterministically reproducing the hang).
    """
    warmup()
    images = [_hue_stripes([0, 72, 144, 216, 288]) for _ in range(8)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(compute_form_metrics, img) for img in images]
        results = [f.result(timeout=60) for f in futures]
    for metrics in results:
        assert metrics["color_harmony"] is not None


def test_overlapping_color_harmony_calls_keep_the_blas_threads(monkeypatch):
    """scikit-learn lowers the process-wide BLAS limit to one thread during a fit.

    Without _KM_LOCK a second fit can save that lowered limit and restore it last. The events
    below force that order. With the lock the second fit waits its turn, so no timing can fail.
    """
    from sklearn.cluster import _kmeans
    from threadpoolctl import threadpool_info, threadpool_limits

    def blas():
        return [lib for lib in threadpool_info() if lib["user_api"] == "blas"]

    def set_blas(limits):
        # From a thread that ends: threadpoolctl ignores the others while the setter is alive.
        setter = threading.Thread(target=threadpool_limits, args=(limits,))
        setter.start()
        setter.join()

    first_inside, second_inside, first_done = (threading.Event() for _ in range(3))
    real_iteration = _kmeans.lloyd_iter_chunked_dense

    def held_iteration(*args, **kwargs):
        if threading.current_thread() is second:
            second_inside.set()
            first_done.wait(60)
        elif not first_inside.is_set():
            first_inside.set()
            second_inside.wait(2)  # runs out when the lock holds the second fit back
        return real_iteration(*args, **kwargs)

    warmup()
    monkeypatch.setattr(_kmeans, "lloyd_iter_chunked_dense", held_iteration)
    image = _hue_stripes([0, 72, 144])
    first, second = (threading.Thread(target=compute_form_metrics, args=(image,), daemon=True)
                     for _ in range(2))
    original = blas()
    if not original:
        pytest.skip("no BLAS library with a thread limit")
    try:
        # Three threads, so that a limit of one shows even on a single-core machine.
        set_blas([{**lib, "num_threads": 3} for lib in original])
        assert {lib["num_threads"] for lib in blas()} == {3}
        first.start()
        assert first_inside.wait(60)
        second.start()
        first.join(60)
        first_done.set()
        second.join(60)
        assert second_inside.is_set() and not first.is_alive() and not second.is_alive()
        assert {lib["num_threads"] for lib in blas()} == {3}
    finally:
        set_blas(original)


def test_color_harmony_fits_on_one_thread_and_limits_nobody_else(monkeypatch):
    """sklearn's loops get one thread; every OpenMP runtime, seen from any thread, keeps its own."""
    from sklearn.cluster import KMeans, _kmeans
    from threadpoolctl import threadpool_info, threadpool_limits

    def limits():
        return [(lib["filepath"], lib["num_threads"]) for lib in threadpool_info()
                if lib["user_api"] == "openmp"]

    def limits_here_and_elsewhere():
        with ThreadPoolExecutor(max_workers=1) as pool:
            return limits(), pool.submit(limits).result()

    fits = []
    real_fit = _kmeans._kmeans_single_lloyd

    def spy(*args, **kwargs):
        fits.append((kwargs["n_threads"], limits_here_and_elsewhere()))
        return real_fit(*args, **kwargs)

    warmup()
    monkeypatch.setattr(_kmeans, "_kmeans_single_lloyd", spy)
    monkeypatch.setattr(_kmeans, "_openmp_effective_n_threads", lambda: 4)
    # Three threads, so that a limit of one shows even on a single-core machine.
    with threadpool_limits(3, user_api="openmp"):
        before = limits_here_and_elsewhere()
        assert 3 in [threads for _, threads in before[0]]
        assert compute_form_metrics(_hue_stripes([0, 72, 144]))["color_harmony"] is not None
        assert fits and all(fit == (1, before) for fit in fits)
        assert limits_here_and_elsewhere() == before
        fits.clear()
        KMeans(n_clusters=2, n_init=1).fit(np.eye(4))
        assert [threads for threads, _ in fits] == [4]


@pytest.mark.parametrize("rows", [
    [(1, 0)] * 6,
    [(1, 0), (1, 1), (1, 0)],                          # differ in the second column only
    [(0, 1), (1, 1), (0, 1)],                          # differ in the first column only
    [(0, 0), (1, 1), (2, 2), (3, 3), (0, 0)],
    [(0, 0), (1, 1), (2, 2), (3, 3), (4, 4)],
    [(0, 0), (0, 1), (1, 0), (1, 1), (2, 0), (2, 1), (0, 0)],
])
def test_distinct_rows_equals_the_capped_np_unique_count(rows):
    points = np.array(rows, dtype=np.float32)
    assert _distinct_rows(points, 5) == min(5, np.unique(points, axis=0).shape[0])


@pytest.mark.parametrize("size", [512, 300])
@pytest.mark.parametrize("mode", ["RGB", "L", "RGBA", "CMYK"])
def test_working_image_equals_the_one_of_an_rgb_copy(mode, size):
    source = _noise(size).convert(mode)
    before = source.tobytes()
    for got, expected in zip(_working_image(source), _working_image(source.convert("RGB"))):
        assert got.dtype == expected.dtype and np.array_equal(got, expected)
    assert source.mode == mode and source.tobytes() == before
