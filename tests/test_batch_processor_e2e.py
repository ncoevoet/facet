"""End-to-end tests for BatchProcessor over its producer/consumer threads.

Drives the real threaded engine with a FakeScorer that stubs only the model
boundary (`self.scorer.*`), so the worker/GPU threads, queues, per-item error
isolation, and batch-save flow all run for real on tiny CPU images. No GPU and
no real torch weights are needed.
"""

import threading
import time
from unittest import mock

import numpy as np
import pytest
from PIL import Image

torch = pytest.importorskip("torch")
pytest.importorskip("cv2")

from analyzers.main_faces import unknown_faces_result  # noqa: E402
from config.scoring_config import ScoringConfig  # noqa: E402
from config_resolve import defaults_path  # noqa: E402
from db.schema import init_database  # noqa: E402
from processing.batch_processor import BatchProcessor  # noqa: E402


def _tiny_jpegs(tmp_path, count, sentinel_index=None):
    """Write `count` tiny JPEGs. The sentinel image is 32x32 instead of 64x64 so
    a stubbed analyzer can single it out by shape (JPEG preserves dimensions)."""
    paths = []
    for i in range(count):
        size = 32 if i == sentinel_index else 64
        arr = np.random.randint(0, 255, (size, size, 3), dtype=np.uint8)
        p = tmp_path / f"img_{i}.jpg"
        Image.fromarray(arr).save(p, "JPEG")
        paths.append(str(p))
    return paths


class _FakeTechAnalyzer:
    def get_sharpness_data(self, img_cv, cache=None):
        return {"normalized": 5.0, "raw_variance": 100.0}

    def get_color_harmony_data(self, img_cv, cache=None):
        return {"normalized": 5.0, "raw_entropy": 3.0}

    def get_histogram_data(self, img_cv, cache=None):
        return {"exposure_score": 5.0, "shadow_clipped": 0, "highlight_clipped": 0,
                "spread": 50.0, "histogram_bytes": b"", "mean_luminance": 128.0,
                "bimodality": 0.0}

    def detect_monochrome(self, img_cv, threshold=0.1, cache=None):
        return {"is_monochrome": 0, "mean_saturation": 50.0}

    def get_dynamic_range(self, img_cv, cache=None):
        return {"dynamic_range_stops": 8.0}

    def get_noise_estimate(self, img_cv, cache=None):
        return {"noise_sigma": 1.0}

    def get_contrast_score(self, img_cv, cache=None):
        return {"contrast_score": 5.0}


class _FakeFaceAnalyzer:
    def __init__(self, raise_on_size=None):
        self.raise_on_size = raise_on_size

    def analyze_faces(self, img_cv):
        if self.raise_on_size is not None and img_cv.shape[0] == self.raise_on_size:
            raise ValueError("simulated per-image analysis failure")
        return {"face_count": 0, "face_quality": 0.0, "eye_sharpness": 0.0,
                "face_sharpness": 0.0, "face_area": 0, "bbox": None,
                "raw_eye_sharpness": 0.0, "is_group_portrait": 0,
                "max_face_confidence": 0.0, "face_details": []}


class FakeScorer:
    """Minimal stand-in for Facet exposing only what BatchProcessor touches."""

    def __init__(self, tmp_path, fail_inference=False, fail_face_paths=None):
        self.uses_transformers_backend = True  # skip CLIP preprocess
        self.device = "cpu"
        self.tagger = None
        self.config = ScoringConfig(defaults_path(), validate=False)
        self.tech_analyzer = _FakeTechAnalyzer()
        self.face_analyzer = _FakeFaceAnalyzer()
        self._fail_inference = fail_inference
        self._fail_face_paths = set(fail_face_paths or [])
        self.saved = []
        self.committed = False
        self.db_path = str(tmp_path / "fake_scorer.db")
        init_database(self.db_path)

    def get_aesthetic_and_quality_batch(self, pil_images, clip_inputs):
        if self._fail_inference:
            raise RuntimeError("simulated CUDA OOM")
        return [(7.0, None, 8.0, "fake-model") for _ in pil_images]

    def get_composition_scores(self, pil_img, img_cv, comp_data):
        return "none", None

    def get_exif_data(self, path):
        return {"iso": 100, "f_stop": 2.8}

    def calculate_aggregate_logic(self, metrics):
        # A per-path failure injected here lets us prove per-item error isolation
        # without breaking the whole batch.
        return 7.5, "others"

    def save_photos_batch(self, pending_saves):
        self.saved.extend(pending_saves)

    def commit(self):
        self.committed = True

    def flush_person_centroids(self):
        return 0

    def preflight_models(self):
        pass


def _make_processor(scorer, **kwargs):
    from unittest import mock
    with mock.patch("processing.batch_processor.ResourceMonitor"):
        return BatchProcessor(scorer=scorer, num_workers=2, batch_size=2,
                              batch_save_size=2, config={}, **kwargs)


class TestBatchProcessorE2E:
    @pytest.mark.timeout(30)
    def test_all_paths_saved_and_committed(self, tmp_path):
        paths = _tiny_jpegs(tmp_path, 5)
        scorer = FakeScorer(tmp_path)
        proc = _make_processor(scorer)
        proc.process_files(paths, show_metrics=False)

        saved_paths = {r["filename"] for r in scorer.saved}
        assert saved_paths == {f"img_{i}.jpg" for i in range(5)}
        # batch_save_size=2: two periodic saves and the final remainder all count
        assert proc.metrics['photos_saved'] == 5
        assert all(r["aggregate"] == 7.5 for r in scorer.saved)
        assert scorer.committed is True

    @pytest.mark.timeout(30)
    @pytest.mark.parametrize('setting, model, planned', [
        (False, 'topiq', False), (True, 'topiq', True), (False, 'qrealign', True)])
    def test_result_says_whether_an_older_qrealign_score_may_stay(self, tmp_path, setting, model, planned):
        scorer = FakeScorer(tmp_path)
        scorer.config.config['iqa_extended']['qrealign'] = setting
        scorer.get_aesthetic_and_quality_batch = lambda pil, clip: [(7.0, None, 8.0, model) for _ in pil]
        _make_processor(scorer).process_files(_tiny_jpegs(tmp_path, 1), show_metrics=False)
        assert [r['qrealign_planned'] for r in scorer.saved] == [planned]

    @pytest.mark.timeout(30)
    def test_the_eyes_open_score_is_saved(self, tmp_path):
        scorer = FakeScorer(tmp_path)
        analyze = scorer.face_analyzer.analyze_faces
        scorer.face_analyzer.analyze_faces = lambda img_cv: analyze(img_cv) | {"eyes_open_score": 3.5}
        _make_processor(scorer).process_files(_tiny_jpegs(tmp_path, 1), show_metrics=False)
        assert [r["eyes_open_score"] for r in scorer.saved] == [3.5]

    @pytest.mark.timeout(30)
    def test_a_photo_with_unknown_faces_is_saved_and_keeps_its_stored_ones(self, tmp_path):
        scorer = FakeScorer(tmp_path)
        scorer.face_analyzer.analyze_faces = lambda img_cv: unknown_faces_result()
        _make_processor(scorer).process_files(_tiny_jpegs(tmp_path, 1), show_metrics=False)
        keys = ("face_details", "face_quality", "raw_eye_sharpness", "face_count", "face_ratio",
                "is_group_portrait", "is_blink", "face_confidence")
        assert [{key: r[key] for key in keys} for r in scorer.saved] == [dict.fromkeys(keys)]

    @pytest.mark.timeout(30)
    def test_process_stream_counts_every_saved_photo(self, tmp_path):
        paths = _tiny_jpegs(tmp_path, 5)
        proc = _make_processor(FakeScorer(tmp_path))
        proc.process_stream(iter(paths), len(paths), show_metrics=False)
        assert proc.metrics['photos_saved'] == 5

    @pytest.mark.timeout(30)
    def test_error_isolation_one_bad_image(self, tmp_path):
        # img_1 is the 32x32 sentinel; the stubbed face analyzer raises on it.
        paths = _tiny_jpegs(tmp_path, 4, sentinel_index=1)
        scorer = FakeScorer(tmp_path)
        scorer.face_analyzer = _FakeFaceAnalyzer(raise_on_size=32)
        errors = []
        proc = _make_processor(scorer, on_error=lambda p, stage, e: errors.append((p, stage)))

        proc.process_files(paths, show_metrics=False)

        # The per-item try/except in _process_batch isolates the bad image; the
        # other three still save. Deleting that guard makes this fail.
        saved = {r["filename"] for r in scorer.saved}
        assert saved == {"img_0.jpg", "img_2.jpg", "img_3.jpg"}
        assert any(p.endswith("img_1.jpg") for p, _ in errors)

    @pytest.mark.timeout(30)
    def test_inference_failure_drains_without_hanging(self, tmp_path):
        paths = _tiny_jpegs(tmp_path, 4)
        scorer = FakeScorer(tmp_path, fail_inference=True)
        errors = []
        proc = _make_processor(scorer, on_error=lambda p, stage, e: errors.append((p, stage)))

        # Batch-level inference failure must error every item and let
        # process_files return rather than waiting forever on missing results.
        proc.process_files(paths, show_metrics=False)

        assert scorer.saved == []
        assert len(errors) == 4
        assert scorer.committed is True


def _bounded_processor(scorer, **kwargs):
    with mock.patch("processing.batch_processor.ResourceMonitor"):
        return BatchProcessor(scorer=scorer, num_workers=1, batch_size=1,
                              prefetch_multiplier=1,
                              config={"exif_prefetch": False}, **kwargs)


class TestBatchProcessorStopEvent:
    @pytest.mark.timeout(15)
    def test_worker_releases_on_stop_event_without_drain(self, monkeypatch, tmp_path):
        # A producer blocked on the bounded put() must observe stop_event and
        # exit even when nothing drains the queue. The pre-fix blocking put()
        # never rechecks stop_event, so this hangs until the timeout (RED).
        scorer = FakeScorer(tmp_path)
        proc = _bounded_processor(scorer)
        assert proc.image_queue.maxsize == 1
        monkeypatch.setattr(proc, "_load_image", lambda path: {"path": path})

        proc.image_queue.put({"path": "prefill"})  # fill the only slot
        worker = threading.Thread(target=proc._worker_thread, args=(["a", "b", "c"],))
        worker.start()

        worker.join(timeout=0.3)
        assert worker.is_alive()  # blocked on the full bounded queue

        proc.stop_event.set()
        worker.join(timeout=5.0)
        assert not worker.is_alive()

    @pytest.mark.timeout(20)
    @pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
    def test_gpu_thread_death_does_not_deadlock_join(self, tmp_path, monkeypatch):
        # GPU thread dies mid-run while the worker is blocked on the full bounded
        # queue. Pre-fix, process_files joins that blocked worker forever (RED);
        # the stop_event.set() + drain in the abort/finally path releases it.
        paths = _tiny_jpegs(tmp_path, 20)
        scorer = FakeScorer(tmp_path)
        proc = _bounded_processor(scorer)

        def boom(batch):
            raise RuntimeError("simulated GPU thread death")

        monkeypatch.setattr(proc, "_process_batch", boom)

        proc.process_files(paths, show_metrics=False)  # must return, not hang

    @pytest.mark.timeout(25)
    def test_keyboard_interrupt_halts_background_threads(self, tmp_path):
        # Simulated Ctrl+C from the main-thread save path must stop the worker
        # and GPU threads promptly. Pre-fix they keep grinding through the whole
        # worklist in the background, so inference calls keep growing (RED).
        paths = _tiny_jpegs(tmp_path, 40)
        scorer = FakeScorer(tmp_path)

        def interrupt_save(pending):
            raise KeyboardInterrupt()

        scorer.save_photos_batch = interrupt_save

        inference_calls = {"n": 0}
        base_inference = scorer.get_aesthetic_and_quality_batch

        def counting_inference(pil_images, clip_inputs):
            inference_calls["n"] += 1
            return base_inference(pil_images, clip_inputs)

        scorer.get_aesthetic_and_quality_batch = counting_inference

        with mock.patch("processing.batch_processor.ResourceMonitor"):
            proc = BatchProcessor(scorer=scorer, num_workers=2, batch_size=2,
                                  batch_save_size=2, prefetch_multiplier=1,
                                  config={"exif_prefetch": False})

        with pytest.raises(KeyboardInterrupt):
            proc.process_files(paths, show_metrics=False)

        calls_after_unwind = inference_calls["n"]
        # A wrong extra inference inside the window fails within one poll
        # instead of after a blind sleep.
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline and inference_calls["n"] == calls_after_unwind:
            time.sleep(0.1)
        assert inference_calls["n"] == calls_after_unwind


class _FlushCountingScorer(FakeScorer):
    """FakeScorer whose flush counts calls and can fail, to prove the scan path flushes."""
    flush_calls = 0
    flush_error = None

    def flush_person_centroids(self):
        self.flush_calls += 1
        if self.flush_error:
            raise self.flush_error
        return 0


class TestBatchProcessorFlushesCentroids:
    @pytest.mark.timeout(30)
    def test_process_files_flushes_exactly_once_at_the_end(self, tmp_path):
        scorer = _FlushCountingScorer(tmp_path)
        _make_processor(scorer).process_files(_tiny_jpegs(tmp_path, 5), show_metrics=False)
        assert scorer.flush_calls == 1
        assert scorer.committed

    @pytest.mark.timeout(30)
    def test_process_stream_flushes_exactly_once_at_the_end(self, tmp_path):
        paths = _tiny_jpegs(tmp_path, 5)
        scorer = _FlushCountingScorer(tmp_path)
        _make_processor(scorer).process_stream(iter(paths), len(paths), show_metrics=False)
        assert scorer.flush_calls == 1
        assert scorer.committed

    @pytest.mark.timeout(30)
    def test_a_failing_flush_does_not_mask_a_scan_error(self, tmp_path):
        scorer = _FlushCountingScorer(tmp_path)
        scorer.flush_error = ValueError("flush died")
        proc = _make_processor(scorer)
        with mock.patch.object(scorer, 'save_photos_batch', side_effect=RuntimeError("scan died")):
            with pytest.raises(RuntimeError, match="scan died"):
                proc.process_files(_tiny_jpegs(tmp_path, 3), show_metrics=False)
        assert scorer.flush_calls == 1
