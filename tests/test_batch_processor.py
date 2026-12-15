"""Tests for BatchProcessor queues and scan workers.

The module imports torch/imagehash at top level; these are stubbed only when
absent (e.g. the CI test job that has no GPU stack) so the import succeeds,
leaving a real local install untouched.
"""

import importlib.util
import queue
import sys
import threading
import time
from pathlib import Path
from unittest import mock

import pytest

# Stub heavy GPU-only imports when absent (e.g. the CI test job has no GPU
# stack) so this module imports. The stubs are removed from sys.modules the
# instant batch_processor is imported (see below).
_STUBBED_MODULES = []
for _name in ("torch", "imagehash"):
    if importlib.util.find_spec(_name) is None and _name not in sys.modules:
        _stub = mock.MagicMock()
        if _name == "torch":
            # scipy.stats probes torch.Tensor via issubclass() at import time;
            # a MagicMock attribute is not a class and raises TypeError, so the
            # stub must expose a real Tensor class.
            _stub.Tensor = type("Tensor", (), {})
        sys.modules[_name] = _stub
        _STUBBED_MODULES.append(_name)

from processing.batch_processor import BatchProcessor  # noqa: E402

# Drop the stubs from sys.modules NOW, not in teardown_module: pytest imports
# every test module during collection before running any test, so a stub left
# here would leak into later modules' collection (e.g. make their `import torch`
# resolve to this fake, masking a real-torch requirement and defeating
# `importorskip("torch")`). batch_processor already holds its own references, so
# removing the entries now is safe for this file's tests.
for _name in _STUBBED_MODULES:
    sys.modules.pop(_name, None)


def _make_processor(**kwargs):
    # Patch ResourceMonitor so construction does not start any auto-tuning.
    with mock.patch("processing.batch_processor.ResourceMonitor"):
        return BatchProcessor(scorer=mock.MagicMock(), **kwargs)


class TestQueueSizing:
    def test_image_queue_maxsize_is_batch_times_prefetch(self):
        bp = _make_processor(batch_size=8, prefetch_multiplier=3)
        assert bp.image_queue.maxsize == 24

    def test_default_prefetch_multiplier_is_two(self):
        bp = _make_processor(batch_size=16)
        assert bp.image_queue.maxsize == 32

    def test_result_queue_holds_four_save_batches(self):
        bp = _make_processor(batch_save_size=3)
        assert bp.result_queue.maxsize == 12


class TestInitialMetrics:
    def test_metrics_start_zeroed(self):
        m = _make_processor().get_metrics()
        assert m["images_processed"] == 0
        assert m["total_load_time"] == 0.0
        assert m["total_bytes_loaded"] == 0
        assert m["queue_timeouts"] == 0
        assert m["start_time"] is None

    def test_get_metrics_returns_a_copy(self):
        bp = _make_processor()
        snapshot = bp.get_metrics()
        snapshot["images_processed"] = 999
        assert bp.get_metrics()["images_processed"] == 0


class TestConstructorArgs:
    def test_stores_args(self):
        bp = _make_processor(batch_size=4, num_workers=2, batch_save_size=10)
        assert bp.batch_size == 4
        assert bp.num_workers == 2
        assert bp.batch_save_size == 10

    def test_config_none_is_accepted(self):
        bp = _make_processor(config=None)
        assert bp.config is None


SUPPLEMENTARY_RESULT_KEYS = (
    "topiq_score",
    "aesthetic_iaa",
    "face_quality_iqa",
    "liqe_score",
    "subject_sharpness",
    "subject_prominence",
    "subject_placement",
    "bg_separation",
)


def _configure_scorer_mock(scorer):
    scorer.device = "cpu"
    scorer.tagger = None
    scorer.get_aesthetic_and_quality_batch.return_value = [(5.0, b"emb", None, "topiq")]
    scorer.tech_analyzer.get_sharpness_data.return_value = {"normalized": 5.0, "raw_variance": 1.0}
    scorer.tech_analyzer.get_color_harmony_data.return_value = {"normalized": 5.0, "raw_entropy": 1.0}
    scorer.tech_analyzer.get_histogram_data.return_value = {
        "exposure_score": 5.0, "spread": 1.0, "mean_luminance": 0.5, "bimodality": 0.0,
        "shadow_clipped": 0, "highlight_clipped": 0, "histogram_bytes": b"",
    }
    scorer.tech_analyzer.detect_monochrome.return_value = {"is_monochrome": 0, "mean_saturation": 0.5}
    scorer.tech_analyzer.get_dynamic_range.return_value = {"dynamic_range_stops": 8.0}
    scorer.tech_analyzer.get_noise_estimate.return_value = {"noise_sigma": 1.0}
    scorer.tech_analyzer.get_contrast_score.return_value = {"contrast_score": 5.0}
    scorer.config.get_monochrome_settings.return_value = {"saturation_threshold_percent": 10}
    scorer.config.version_hash = "v1"
    scorer.face_analyzer.analyze_faces.return_value = {
        "face_count": 0, "face_quality": 0.0, "eye_sharpness": 0.0, "face_sharpness": 0.0,
        "face_area": 0, "bbox": None, "face_details": [],
    }
    scorer.get_composition_scores.return_value = ("rule_of_thirds", None)
    scorer.calculate_aggregate_logic.return_value = (7.0, "landscape")


def test_faceless_batch_scores_the_subject_using_one_gray_conversion(tmp_path):
    import cv2
    import numpy as np
    from PIL import Image

    bp = _make_processor(batch_size=1)
    _configure_scorer_mock(bp.scorer)
    bp.scorer.config.get_composition_weights.return_value = {}
    path = str((tmp_path / "square.png").resolve())
    bp._exif_cache[path] = {"iso": 100}
    # A bright square centred on the top-left rule-of-thirds intersection.
    image = np.zeros((180, 240, 3), dtype=np.uint8)
    image[40:81, 60:101] = 255
    item = {"path": path, "pil_img": Image.fromarray(image), "img_cv": image, "thumbnail": b"thumb"}
    with mock.patch.object(cv2, "cvtColor", wraps=cv2.cvtColor) as convert:
        bp._process_batch([item])
    result = bp.result_queue.get_nowait()["result"]
    assert result["comp_score"] > 9
    assert result["power_point_score"] > 9
    assert sum(call.args[1] == cv2.COLOR_BGR2GRAY for call in convert.call_args_list) == 1


def test_process_batch_result_covers_supplementary_db_columns():
    import numpy as np
    from unittest import mock

    bp = _make_processor(batch_size=1)
    _configure_scorer_mock(bp.scorer)

    path = "/tmp/facet-test-photo.jpg"
    exif_keys = {
        "date_taken": None, "camera_model": None, "lens_model": None, "iso": None,
        "f_stop": None, "shutter_speed": None, "focal_length": None,
        "focal_length_35mm": None, "gps_latitude": None, "gps_longitude": None,
    }
    bp._exif_cache[str(Path(path).resolve())] = dict(exif_keys)

    item = {
        "path": path,
        "pil_img": mock.MagicMock(),
        "img_cv": np.zeros((10, 10, 3), dtype=np.uint8),
        "clip_input": None,
        "thumbnail": b"thumb",
    }

    gray = object()
    face_details = [{"bbox": [1, 1, 5, 5]}]
    bp.scorer.face_analyzer.analyze_faces.return_value["face_details"] = face_details
    with mock.patch("processing.batch_processor.ImageCache") as cache_cls, \
         mock.patch("processing.batch_processor.CompositionAnalyzer") as comp, \
         mock.patch("processing.batch_processor.detect_silhouette", return_value=0) as silhouette, \
         mock.patch("processing.batch_processor.imagehash") as phash_mod:
        cache_cls.return_value.gray = gray
        comp.get_placement_data.return_value = {"score": 5.0, "power_point_score": 1.0}
        comp.detect_leading_lines.return_value = {"leading_lines_score": 0}
        phash_mod.phash.return_value = "hash"
        bp._process_batch([item])

    # The silhouette rule judges the largest face on the gray plane; no tags, no count.
    silhouette.assert_called_once_with(gray, face_details)

    queued = bp.result_queue.get_nowait()
    assert "result" in queued, queued
    # The collector keys what it handled by the INPUT path: a success item
    # without it reads as never reached when the GPU thread dies later.
    assert queued["path"] == path
    res = queued["result"]
    for key in SUPPLEMENTARY_RESULT_KEYS:
        assert key in res, f"missing DB column {key} required by save_photos_batch INSERT"
        assert res[key] is None


@pytest.mark.timeout(30)
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("failure", [None, OSError, KeyboardInterrupt])
def test_save_backpressure(tmp_path, monkeypatch, stream, failure):
    from PIL import Image
    from db.schema import init_database

    proc = _make_processor(num_workers=1, batch_size=1, batch_save_size=2,
                           prefetch_multiplier=1, config={"exif_prefetch": False})
    _configure_scorer_mock(proc.scorer)
    proc.scorer.uses_transformers_backend = True
    proc.scorer.db_path = str(tmp_path / "scan.db")
    init_database(proc.scorer.db_path)
    proc.scorer.get_exif_data.return_value = {}
    monkeypatch.setattr(proc, "_get_batch_exif", lambda paths: {})

    paths = [str(tmp_path / f"{i}.jpg") for i in range(13)]
    for i, path in enumerate(paths):
        # Two in the save and eight queued. Exercise the blocked load-error
        # delivery too, by leaving the next input missing in the OSError case.
        if i != 10 or failure is not OSError:
            Image.new("RGB", (64, 64), (i * 16, 40, 80)).save(path)

    # Hold the first save until a real result put times out. The GPU thread
    # must retry on success and be able to stop even if nobody reads again.
    saving = threading.Event()
    blocked = threading.Event()
    put = proc.result_queue.put

    def observe_put(item, **kwargs):
        during_save = saving.is_set()
        try:
            put(item, **kwargs)
        except queue.Full:
            if during_save:
                blocked.set()
            raise

    saved = []

    def slow_save(batch):
        if not saving.is_set():
            saving.set()
            assert blocked.wait(10)
            assert proc.result_queue.qsize() == 8
            if failure:
                raise failure()
        saved.extend(batch)

    monkeypatch.setattr(proc.result_queue, "put", observe_put)
    proc.scorer.save_photos_batch.side_effect = slow_save

    def run(work):
        if stream:
            proc.process_stream(iter(work), len(work), show_metrics=False)
        else:
            proc.process_files(work, show_metrics=False)

    if failure:
        with pytest.raises(failure):
            run(paths)
        proc.scorer.commit.assert_not_called()
        assert proc.metrics["photos_saved"] == 0
        assert proc.result_queue.empty() and proc.image_queue.empty()
        # A retry must never consume the abandoned scan's queued results.
        paths = paths[-2:]
    run(paths)
    assert [row["filename"] for row in saved] == [Path(path).name for path in paths]
    assert len({row["thumbnail"] for row in saved}) == len(paths)
    assert proc.metrics["photos_saved"] == len(paths)
    proc.scorer.commit.assert_called_once()


@pytest.mark.timeout(30)
@pytest.mark.parametrize("room", [True, False])
def test_batch_inference_failures_respect_the_result_bound(monkeypatch, room):
    """A failed batch reports every photo through the bounded queue, and gives
    up mid-batch once the scan stops instead of waiting for space forever."""
    proc = _make_processor(batch_size=3, batch_save_size=1)
    monkeypatch.setattr(proc, "_get_batch_exif", mock.Mock(side_effect=RuntimeError("CUDA OOM")))
    if not room:
        for i in range(proc.result_queue.maxsize - 1):
            proc.result_queue.put({"path": f"queued{i}"})
        threading.Timer(0.5, proc.stop_event.set).start()
    batch = [{"path": f"{i}.jpg"} for i in range(3)]

    assert proc._process_batch(batch) is room
    delivered = [proc.result_queue.get_nowait() for _ in range(proc.result_queue.qsize())]
    failures = [item for item in delivered if "error" in item]
    assert [item["path"] for item in failures] == (["0.jpg", "1.jpg", "2.jpg"] if room else ["0.jpg"])
    assert all("batch inference failed: CUDA OOM" in item["error"] for item in failures)


@pytest.mark.parametrize("outcomes, counted", [
    ([True, True], [2, 1]),   # the short tail is scored and counted
    ([True, False], [2]),     # the tail could not be delivered: not counted
    ([False], []),            # the saver stopped: leave the rest unread
])
def test_gpu_thread_counts_only_delivered_batches(outcomes, counted):
    proc = _make_processor(batch_size=2, num_workers=1)
    for i in range(3):
        proc.image_queue.put({"path": f"{i}.jpg"})
    proc.image_queue.put(None)
    results = iter(outcomes)
    sizes = []

    def process(batch):
        sizes.append(len(batch))
        return next(results)

    proc._process_batch = process
    pbar = mock.Mock()
    proc._gpu_thread(3, pbar, 1)
    assert sizes == [2, 1][:len(outcomes)]
    assert [c.args[0] for c in pbar.update.call_args_list] == counted
    assert proc.metrics["images_processed"] == sum(counted)


def test_gpu_start_failure_still_joins_workers(monkeypatch):
    proc = _make_processor(num_workers=1, batch_size=1, prefetch_multiplier=1,
                           config={"exif_prefetch": False})
    monkeypatch.setattr(proc, "_load_image", lambda path: {"path": path})
    paths = ["first.jpg", "second.jpg"]
    worker = threading.Thread(target=proc._worker_thread, args=(paths,))
    gpu = threading.Thread()
    monkeypatch.setattr(gpu, "start", mock.Mock(side_effect=RuntimeError("GPU start failed")))
    with mock.patch("processing.batch_processor.threading") as threads:
        threads.Thread.side_effect = [worker, gpu]
        with pytest.raises(RuntimeError, match="GPU start failed"):
            proc.process_files(paths, show_metrics=False)
    assert worker.ident is not None and not worker.is_alive()
    assert proc.image_queue.empty()
    proc.resource_monitor.stop.assert_called_once()


class TestProcessFilesGpuThreadDeath:
    """A GPU thread dying mid-run must leave the verdict the scan pipeline reads."""

    def _run(self, tmp_path, threads_put):
        processor = _make_processor(num_workers=1)
        processor.scorer.save_photos_batch = mock.MagicMock()
        paths = [str(tmp_path / n) for n in ("a.jpg", "b.jpg", "c.jpg")]

        def dying_gpu_thread(total, pbar, workers):
            for path in threads_put:
                processor.result_queue.put({'path': path, 'error': 'boom'})
            raise RuntimeError("simulated GPU thread crash")

        with mock.patch.object(processor, '_worker_thread', lambda chunk: None), \
                mock.patch.object(processor, '_gpu_thread', dying_gpu_thread), \
                mock.patch.object(processor, '_start_exif_prefetch'), \
                mock.patch.object(processor, 'resource_monitor'):
            processor.process_files(paths, show_metrics=False)
        return processor, paths

    def test_records_the_photos_the_thread_never_reached(self, tmp_path):
        processor, paths = self._run(tmp_path, threads_put=[str(tmp_path / "a.jpg")])
        assert processor.metrics['gpu_thread_died'] is True
        assert processor.metrics['unprocessed_paths'] == paths[1:]

    def test_results_posted_just_before_the_death_are_drained(self, tmp_path):
        """The thread can post its last results between the collector's
        timeout and its liveness check: those must still be handled, not
        recorded as never reached."""
        import queue as queue_mod

        processor = _make_processor(num_workers=1)
        processor.scorer.save_photos_batch = mock.MagicMock()
        paths = [str(tmp_path / n) for n in ("a.jpg", "b.jpg", "c.jpg")]

        class _LateQueue(queue_mod.Queue):
            # The first get waits for the GPU thread to exit, then times out
            # although its items are there: the race, made deterministic.
            raced = False
            gpu = None

            def get(self, block=True, timeout=None):
                if not self.raced:
                    self.raced = True
                    while self.gpu is None:
                        time.sleep(0.01)
                    self.gpu.join(5)
                    raise queue_mod.Empty
                return super().get(block, timeout)

        processor.result_queue = _LateQueue()

        def dying_gpu_thread(total, pbar, workers):
            processor.result_queue.gpu = threading.current_thread()
            processor.result_queue.put({'path': paths[0], 'result': {'path': paths[0]}})
            processor.result_queue.put({'path': paths[1], 'error': 'boom'})
            raise RuntimeError("simulated GPU thread crash")

        with mock.patch.object(processor, '_worker_thread', lambda chunk: None), \
                mock.patch.object(processor, '_gpu_thread', dying_gpu_thread), \
                mock.patch.object(processor, '_start_exif_prefetch'), \
                mock.patch.object(processor, 'resource_monitor'):
            processor.process_files(paths, show_metrics=False)
        assert processor.metrics['gpu_thread_died'] is True
        assert processor.metrics['unprocessed_paths'] == [paths[2]]
        processor.scorer.save_photos_batch.assert_called_once_with([{'path': paths[0]}])

    def test_a_later_call_starts_with_a_clean_verdict(self, tmp_path):
        processor, _ = self._run(tmp_path, threads_put=[])
        assert processor.metrics['gpu_thread_died'] is True
        with mock.patch.object(processor, '_worker_thread', lambda chunk: None), \
                mock.patch.object(processor, '_start_exif_prefetch'), \
                mock.patch.object(processor, 'resource_monitor'), \
                mock.patch.object(processor, '_gpu_thread', lambda total, pbar, workers: None):
            processor.result_queue.put({'path': 'x.jpg', 'error': 'boom'})
            processor.process_files(['x.jpg'], show_metrics=False)
        assert processor.metrics['gpu_thread_died'] is False
        assert 'unprocessed_paths' not in processor.metrics
