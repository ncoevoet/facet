"""On CUDA the next batch is prepared on a worker thread while the model runs on the current one.

On Apple MPS and on the CPU no worker may start and no second batch may be in memory. The same
holds for the rest of a scan once RAM is short or anything ran out of memory.

No GPU: the models are recorders on a pretend device, and every ``Tensor.to`` that names it
is recorded with its thread, because no device work may come from the worker.
"""
import errno
import functools
import subprocess
import threading
import time
import types
import weakref
from concurrent.futures import Future, ThreadPoolExecutor, wait
from unittest import mock

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from PIL import Image  # noqa: E402

import models.saliency_scorer as saliency_scorer  # noqa: E402
import models.vlm_tagger as vlm_tagger  # noqa: E402
from analyzers.face import FaceAnalyzer  # noqa: E402
from analyzers.face_blendshapes import BlendshapeScorer  # noqa: E402
from analyzers.face_quality_ofiq import OFIQScorer  # noqa: E402
from analyzers.form_facet import compute_form_metrics  # noqa: E402
from db.vec import sync_vec_batch  # noqa: E402
from exiftool.exiftool_batch import ExifToolBatch  # noqa: E402
from models.aesthetic_v25_scorer import AestheticV25Scorer  # noqa: E402
from models.deqa_scorer import DeQAScorer  # noqa: E402
from models.model_manager import ModelManager  # noqa: E402
from models.pyiqa_scorer import PyIQAScorer  # noqa: E402
from models.saliency_scorer import SaliencyScorer  # noqa: E402
from models.tagger import _read_vectors, _write_vectors, encode_vocabulary  # noqa: E402
from models.vlm_tagger import VLMTagger  # noqa: E402
from processing.multi_pass import ExifPrefetcher  # noqa: E402
from processing.scorer import Facet  # noqa: E402
from tests.conftest import wait_until  # noqa: E402
from tests.test_decode_ahead import GIB, PER_PHOTO, PX, RESERVE, _paths, _Run  # noqa: E402
from utils import fast_load  # noqa: E402
from utils.image_loading import (  # noqa: E402
    _decode_pq_native, _exiftool_preview_candidates, _preview_from_open_raw, extract_dng_jxl_preview,
    extract_exiftool_preview, extract_raw_preview, load_image_and_thumbnail, load_image_from_path,
)
from utils.image_transforms import crop_face_with_padding  # noqa: E402
from utils.photo_pixels import PhotoPixels  # noqa: E402
from utils.prepare_ahead import (  # noqa: E402
    MAX_EXTRA_BYTES, PIXEL_BYTES, TRANSPARENT_PIXEL_BYTES, AheadGate, PrepareAhead, extra_bytes, note_error,
)

pytestmark = pytest.mark.timeout(60)
GPU = "cuda:0"
NO_WORKER = ["mps", "mps:0", "cpu"]
OOM = "CUDA out of memory. Tried to allocate 2.00 GiB"
WORKER = "facet-prepare"


def _gate(free=1 << 40):
    return AheadGate(lambda: free)


def _on_worker():
    return threading.current_thread().name.startswith(WORKER)


def _workers():
    return [t for t in threading.enumerate() if t.name.startswith(WORKER)]


@pytest.fixture(autouse=True)
def _no_thread_left_and_no_two_at_once():
    _Processor.overlaps.clear()
    yield
    assert _workers() == []
    assert _Processor.overlaps == [], "two threads prepared at once"


@pytest.fixture
def device_moves(monkeypatch):
    """Threads that moved a tensor to the pretend device (the move itself is a no-op)."""
    moves = []
    real = torch.Tensor.to

    def to(self, *args, **kwargs):
        if args and str(args[0]).startswith(("cuda", "mps")):
            moves.append(_on_worker())
            return real(self, **kwargs) if kwargs else self
        return real(self, *args, **kwargs)

    monkeypatch.setattr(torch.Tensor, "to", to)
    for module in (vlm_tagger, saliency_scorer):
        module._ensure_imports()
    monkeypatch.setattr("utils.device.clear_device_cache", lambda device: None)
    monkeypatch.setattr(vlm_tagger, "clear_device_cache", lambda device: None)
    return moves


class _Batch(str):
    """A batch whose prepared size and photos the memory estimate can read."""

    nbytes, width, height, info = 1000, 30, 20, {}

    def __iter__(self):
        return iter([self])


NEEDED = 2 * 1000 + PIXEL_BYTES * 30 * 20


def _batches(names):
    return [_Batch(name) for name in names]


class _Prepare:
    """``prepare`` that records each batch and its thread, and can fail or block on one."""

    def __init__(self, fail=None, block=None, error=None):
        self.calls, self.threads = [], []
        self.fail, self.block, self.error = fail, block, error
        self.release = threading.Event()

    def __call__(self, batch):
        self.calls.append(batch)
        self.threads.append(threading.current_thread())
        if batch == self.block:
            self.release.wait(5)
        if batch == self.fail:
            raise self.error or ValueError(f"cannot prepare {batch}")
        return _Batch(f"ready {batch}")


class TestPrepareAhead:
    def test_batches_come_in_order_and_only_the_next_one_is_prepared_ahead(self):
        prepare = _Prepare()
        with PrepareAhead(_batches("abcde"), prepare, device=GPU, gate=_gate()) as ahead:
            for i, batch in enumerate("abcde"):
                assert ahead.take(i) == f"ready {batch}"
                expected = list("abcde")[:i + 2]
                wait_until(lambda n=len(expected): len(prepare.calls) == n, interval=0.002)
                time.sleep(0.02)  # the "model" runs: a second batch ahead would start now
                assert prepare.calls == expected
        assert prepare.threads[0] is threading.main_thread()
        assert len(set(prepare.threads[1:])) == 1 and prepare.threads[1].name.startswith(WORKER)

    def test_take_waits_for_a_batch_still_being_prepared(self):
        prepare = _Prepare(block="b")
        with PrepareAhead(_batches("abc"), prepare, device=GPU, gate=_gate()) as ahead:
            ahead.take(0)
            wait_until(lambda: prepare.calls == ["a", "b"], interval=0.002)
            threading.Timer(0.05, prepare.release.set).start()
            assert ahead.take(1) == "ready b"
            assert ahead.take(2) == "ready c"

    def test_take_waits_in_slices(self, monkeypatch):
        """Ctrl-C reaches the calling thread on Windows only between two waits."""
        slices, prepare = [], _Prepare(block="b")

        def observed_wait(futures, timeout=None):
            slices.append(timeout)
            if len(slices) == 2:
                prepare.release.set()
            return wait(futures, timeout)

        monkeypatch.setattr("utils.prepare_ahead.WAIT_SLICE_SECONDS", 0.005)
        monkeypatch.setattr("utils.prepare_ahead.wait", observed_wait)
        with PrepareAhead(_batches("ab"), prepare, device=GPU, gate=_gate()) as ahead:
            ahead.take(0)
            assert ahead.take(1) == "ready b"
        assert len(slices) > 1 and set(slices) == {0.005}

    def test_a_batch_taken_out_of_turn_is_still_its_own(self):
        with PrepareAhead(_batches("abc"), _Prepare(), device=GPU, gate=_gate()) as ahead:
            ahead.take(0)
            assert ahead.take(2) == "ready c"

    @pytest.mark.parametrize("device, calls", [(GPU, ["a", "b", "b"]), ("mps", ["a", "b"])])
    def test_an_error_comes_out_of_its_own_batch_and_the_next_one_still_works(self, device, calls):
        prepare = _Prepare(fail="b")
        with PrepareAhead(_batches("abcd"), prepare, device=device, gate=_gate()) as ahead:
            assert ahead.take(0) == "ready a"
            with pytest.raises(ValueError, match="cannot prepare b"):
                ahead.take(1)
            assert prepare.calls == calls and prepare.threads[-1] is threading.main_thread()
            assert [ahead.take(2), ahead.take(3)] == ["ready c", "ready d"]

    @pytest.mark.parametrize("batches, device", [
        ("abc", "mps"), ("abc", "mps:0"), ("abc", torch.device("mps")), ("abc", "cpu"), ("a", GPU)])
    def test_no_thread_and_no_extra_batch_off_cuda_or_for_a_single_batch(self, batches, device):
        prepare = _Prepare()
        with PrepareAhead(_batches(batches), prepare, device=device, gate=_gate()) as ahead:
            for i in range(len(batches)):
                ahead.take(i)
                assert _workers() == [] and prepare.calls == list(batches)[:i + 1]
        assert set(prepare.threads) == {threading.main_thread()}

    @pytest.mark.parametrize("device", ["cuda", "cuda:1", torch.device("cuda", 0)])
    def test_every_cuda_device_gets_the_worker(self, device):
        prepare = _Prepare()
        with PrepareAhead(_batches("ab"), prepare, device=device, gate=_gate()) as ahead:
            ahead.take(0)
            assert ahead.take(1) == "ready b"
        assert prepare.threads[1] is not threading.main_thread()

    def test_a_cancelled_scan_waits_for_the_batch_being_prepared(self):
        prepare = _Prepare(block="b")
        with pytest.raises(KeyboardInterrupt):
            with PrepareAhead(_batches("abc"), prepare, device=GPU, gate=_gate()) as ahead:
                ahead.take(0)
                wait_until(lambda: prepare.calls == ["a", "b"], interval=0.002)
                threading.Timer(0.05, prepare.release.set).start()
                raise KeyboardInterrupt
        assert prepare.calls == ["a", "b"] and prepare.release.is_set()
        assert _workers() == []


def _windows_error(number, text):
    error = OSError(errno.EINVAL, text, "a.jpg")
    error.winerror = number  # other systems do not set it
    return error


def _threads(gate, change=lambda: None, prepare=None, count=6):
    """Which batches a worker prepared; ``change()`` runs while the model has the third one."""
    prepare = prepare or _Prepare()
    with PrepareAhead(_batches("abcdef"[:count]), prepare, device=GPU, gate=gate) as ahead:
        for i, name in enumerate("abcdef"[:count]):
            assert ahead.take(i) == f"ready {name}"
            if i == 2:
                change()
    return "".join(b for b, t in zip(prepare.calls, prepare.threads) if t is not threading.main_thread())


class TestMemory:
    """A slower scan beats one that runs out of memory."""

    def test_the_estimate_covers_the_joined_batch_twice_and_the_largest_photo(self):
        photos = [Image.new("RGB", (40, 10)), Image.new("RGB", (30, 20))]
        inputs = {"ids": torch.zeros(4, 25), "names": ["no tensor"], "pixels": torch.zeros(150)}
        assert extra_bytes(inputs, photos) == NEEDED
        assert extra_bytes(torch.zeros(250), photos) == NEEDED

    def test_a_transparent_colour_counts_the_images_that_blend_it(self):
        photos = [PhotoPixels(np.zeros((20, 30, 3), np.uint8)),
                  PhotoPixels(np.zeros((10, 20, 3), np.uint8), {"transparency": (1, 2, 3)})]
        assert extra_bytes(torch.zeros(250), photos) == 2 * 1000 + TRANSPARENT_PIXEL_BYTES * 10 * 20

    def test_without_a_gate_nothing_is_prepared_ahead(self):
        assert _threads(None) == ""

    def test_a_batch_that_just_fits_is_prepared_ahead_and_one_byte_less_is_not(self):
        assert _threads(_gate(NEEDED)) == "bcdef"
        gate = _gate(NEEDED - 1)
        assert _threads(gate) == "" and not gate.is_open

    def test_with_little_ram_left_the_rest_of_the_scan_prepares_in_line(self, caplog):
        free = [NEEDED]
        gate = AheadGate(lambda: free[0])
        with caplog.at_level("INFO", logger="facet.prepare_ahead"):
            assert _threads(gate, lambda: free.__setitem__(0, 0)) == "bcd"
            free[0] = 1 << 40
            assert _threads(gate) == "", "it started again when RAM came back"
        assert [r.getMessage() for r in caplog.records] == [
            "Batches are prepared one at a time for the rest of the scan: little RAM is left"]

    def test_after_any_gpu_out_of_memory_error_the_rest_of_the_scan_prepares_in_line(self, ooms):
        ooms.append("before this scan")
        gate = _gate()
        assert _threads(gate) == "bcdef"
        assert _threads(gate, lambda: ooms.append("another model")) == "bcd"
        assert _threads(gate) == ""
        assert _threads(_gate()) == "bcdef", "the next scan starts afresh"

    @pytest.mark.parametrize("error, closes", [
        (MemoryError(), True), (RuntimeError("DefaultCPUAllocator: not enough memory"), True),
        (RuntimeError("Failed to allocate memory for requested buffer"), True),
        (RuntimeError("CUDA_ERROR_OUT_OF_MEMORY"), True),
        (RuntimeError("Non-zero status code returned while running Conv node. Status Message: bad allocation"), True),
        (RuntimeError("Non-zero status code returned while running Conv node. Status Message: std::bad_alloc"), True),
        (OSError("[WinError 1455] The paging file is too small for this operation to complete"), True),
        (_windows_error(1455, "Die Auslagerungsdatei ist zu klein"), True),
        (_windows_error(8, "Nicht genug Speicher"), True), (_windows_error(14, "Nicht genug Speicher"), True),
        (OSError(errno.ENOMEM, "Nicht genug Speicher", "a.jpg"), True),
        (OSError((errno.ENOMEM, "Not enough space")), True),        # rawpy on Windows
        (OSError(errno.EIO, "Out of memory", "a.jpg"), True),
        (ValueError("bad photo"), False),
        (ValueError("cannot read D:/Memory card/a.jpg"), False),
        (subprocess.CalledProcessError(1, ["exiftool", "D:/Memory card/a.jpg"]), False)])
    def test_a_step_that_ran_out_of_memory_closes_it(self, error, closes):
        gate = _gate()
        note_error(error)
        assert _threads(gate) == ("" if closes else "bcdef")
        assert _threads(_gate()) == "bcdef", "the next scan starts afresh"

    @pytest.mark.parametrize("load", [load_image_from_path, load_image_and_thumbnail])
    @pytest.mark.parametrize("photo", ["damaged", "missing", "too large"])
    def test_a_photo_that_cannot_be_used_in_a_folder_named_memory_leaves_it_open(
            self, monkeypatch, tmp_path, photo, load):
        path = tmp_path / "Memory card" / "a.jpg"
        path.parent.mkdir()
        if photo == "damaged":
            path.write_bytes(b"no photo")
        elif photo == "too large":
            Image.new("RGB", (20, 20)).save(path)
            monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 300)
        gate = _gate()
        assert load(path)[0] is None
        assert gate.is_open

    @pytest.mark.parametrize("error, on_worker", [(MemoryError(), "bc"), (ValueError("bad photo"), "bcdef")])
    def test_a_batch_that_fails_on_the_worker_is_prepared_in_line(self, caplog, error, on_worker):
        """Only a lack of memory ends it for the scan: one bad photo must not."""
        class _FailsOnTheWorker(_Prepare):
            def __call__(self, batch):
                ready = super().__call__(batch)
                if batch == "c" and threading.current_thread() is not threading.main_thread():
                    raise error
                return ready

        prepare, gate = _FailsOnTheWorker(), _gate()
        with caplog.at_level("DEBUG", logger="facet.prepare_ahead"):
            assert _threads(gate, prepare=prepare) == on_worker
        assert f"Batch 2 failed on the worker and is prepared in line: {error!r}" in caplog.messages
        assert prepare.calls == list("abccdef")
        assert gate.is_open is (on_worker == "bcdef")

    def test_when_the_system_refuses_the_thread_every_batch_is_prepared_in_line(self, monkeypatch):
        start = threading.Thread.start

        def refuse(thread):
            if thread.name.startswith(WORKER):
                raise RuntimeError("can't start new thread")
            start(thread)

        monkeypatch.setattr(threading.Thread, "start", refuse)
        prepare, gate = _Prepare(), _gate()
        assert _threads(gate, prepare=prepare) == "" and prepare.calls == list("abcdef")
        assert not gate.is_open

    def test_the_decode_ahead_leaves_room_for_the_largest_need_so_far(self):
        gate = _gate(1000)
        assert gate.room == MAX_EXTRA_BYTES, "nothing is known yet"
        assert not gate.allows(MAX_EXTRA_BYTES + 1) and gate.room == MAX_EXTRA_BYTES
        assert gate.allows(700) and gate.allows(300) and gate.room == 700
        assert not gate.allows(1001) and gate.room == 0

    @pytest.mark.parametrize("error, is_open", [(MemoryError(), False), (ValueError("shape"), True)])
    def test_a_model_run_that_fails_for_lack_of_memory_closes_it(self, error, is_open):
        gate = _gate()
        with pytest.raises(type(error)):
            with PrepareAhead(_batches("abc"), _Prepare(), device=GPU, gate=gate) as ahead:
                ahead.take(0)
                raise error
        assert gate.is_open is is_open

    @pytest.mark.parametrize("error, is_open", [(MemoryError(), False), (ValueError("bad photo"), True)])
    def test_an_error_on_the_worker_counts_when_the_pass_ends_before_its_batch_is_taken(self, error, is_open):
        prepare, gate, shape = _Prepare(fail="b", error=error), _gate(), ValueError("shape")
        with pytest.raises(ValueError) as caught:
            with PrepareAhead(_batches("abc"), prepare, device=GPU, gate=gate) as ahead:
                ahead.take(0)
                wait_until(lambda: prepare.calls == ["a", "b"], interval=0.002)
                raise shape
        assert caught.value is shape and gate.is_open is is_open

    def test_a_batch_the_worker_never_started_is_dropped_at_the_end(self):
        prepare, gate, shape, cancelled = _Prepare(), _gate(), ValueError("shape"), threading.Event()
        with pytest.raises(ValueError) as caught:
            with PrepareAhead(_batches("ab"), prepare, device=GPU, gate=gate) as ahead:
                ahead._executor = ThreadPoolExecutor(1, thread_name_prefix=WORKER)
                ahead._executor.submit(lambda: cancelled.wait(5) and time.sleep(0.05))  # the only worker is busy
                ahead.take(0)
                ahead._ahead[1].add_done_callback(lambda batch: cancelled.set())
                raise shape
        assert _workers() == [], "the end did not wait for the worker"
        assert caught.value is shape and prepare.calls == ["a"] and gate.is_open

    def test_a_batch_over_the_limit_is_prepared_in_line_and_a_later_one_ahead_again(self):
        gate, batches, prepare = _gate(), _batches("abcd"), _Prepare()
        batches[2].width = MAX_EXTRA_BYTES
        with PrepareAhead(batches, prepare, device=GPU, gate=gate) as ahead:
            assert [ahead.take(i) for i in range(4)] == [f"ready {b}" for b in "abcd"]
        assert [t is threading.main_thread() for t in prepare.threads] == [True, False, True, False]
        assert gate.is_open

    @pytest.mark.parametrize("gpu", [0, 1])
    def test_an_error_on_any_gpu_closes_it(self, monkeypatch, gpu):
        """``device_map="auto"`` may spread the tagger over two GPUs."""
        stats = [{}, {}]                                            # CUDA not started yet
        monkeypatch.setattr(torch.cuda, "device_count", lambda: 2)
        monkeypatch.setattr(torch.cuda, "memory_stats", lambda gpu: stats[gpu])
        gate = _gate()
        assert gate.is_open
        stats[gpu] = {"num_ooms": 1}
        assert not gate.is_open


PHOTO, CROP = Image.new("RGB", (8, 8)), np.zeros((8, 8, 3), np.uint8)


def _ready(cls, **attributes):
    """A ``cls`` without its model."""
    scorer = cls.__new__(cls)
    vars(scorer).update({"_loaded": True, "device": "cpu", **attributes})
    return scorer


def _face_analyzer(fails):
    app = types.SimpleNamespace(FaceAnalysis=fails)     # InsightFace is optional
    with mock.patch.dict("sys.modules", {"insightface": types.SimpleNamespace(app=app), "insightface.app": app}):
        return FaceAnalyzer("cpu")


def _exif(**modules):
    with mock.patch.dict("sys.modules", modules):
        return Facet.get_exif_data(None, __file__)


# Every handler that goes on without what failed: ``patch(name, fails)`` breaks the part before the step runs.
HIDDEN = {
    "HDR photo": lambda patch, fails: (
        patch("pillow_heif.open_heif", fails), _decode_pq_native("a.hif", {})),
    "RAW preview": lambda patch, fails: (patch("rawpy.imread", fails), extract_raw_preview("a.cr2")),
    "preview of an open RAW": lambda patch, fails: (
        patch("utils.image_loading._read_embedded_preview", fails), _preview_from_open_raw(None)),
    "thumbnail of an open RAW": lambda patch, fails: (
        patch("utils.image_loading._thumbnail_from_open_raw", fails), load_image_and_thumbnail("a.cr2")),
    "preview from exiftool": lambda patch, fails: (
        patch("PIL.Image.open", fails), extract_exiftool_preview("a.dng")),
    "turning that preview": lambda patch, fails: (
        patch("PIL.Image.open", lambda file: PHOTO),
        patch("utils.image_loading._upright_exiftool_preview", fails), extract_exiftool_preview("a.dng")),
    "starting exiftool for the list of previews": lambda patch, fails: (
        patch("subprocess.run", fails),
        patch("utils.image_loading._exiftool_preview_candidates", _exiftool_preview_candidates),
        extract_exiftool_preview("a.dng")),
    "starting exiftool for one preview": lambda patch, fails: (
        patch("subprocess.run", fails), extract_exiftool_preview("a.dng")),
    "JPEG XL preview": lambda patch, fails: (
        patch("tifffile.TiffFile", fails), extract_dng_jxl_preview("a.dng")),
    "form metrics": lambda patch, fails: (
        patch("analyzers.form_facet._working_image", fails), compute_form_metrics(PHOTO)),
    "InsightFace": lambda patch, fails: _face_analyzer(fails),
    "blendshape model": lambda patch, fails: (
        patch("analyzers.face_blendshapes.warn_once_if_newer", fails), BlendshapeScorer()._ensure_loaded()),
    "blendshapes": lambda patch, fails: _ready(
        BlendshapeScorer, min_crop_size=1, _landmarker=object(),
        _mp=mock.Mock(Image=fails)).analyze_face_crop(CROP),
    "OFIQ model": lambda patch, fails: (
        patch("analyzers.face_quality_ofiq._ready", fails),
        _ready(OFIQScorer, available=True, _engine=None, _setup_failed=False, data_root="").score_face(CROP)),
    "OFIQ": lambda patch, fails: _ready(
        OFIQScorer, available=True, _lock=threading.Lock(),
        _engine=mock.Mock(scalar_quality=fails)).score_face(CROP),
    "PyIQA": lambda patch, fails: _ready(
        PyIQAScorer, score_image=fails)._score_one(PHOTO, {}, set(), 0),
    "Aesthetic V2.5 batch": lambda patch, fails: _ready(
        AestheticV25Scorer, processor=fails, score_image=lambda image: 5.0).score_batch([PHOTO]),
    "Aesthetic V2.5 photo": lambda patch, fails: _ready(
        AestheticV25Scorer, processor=None, score_image=fails).score_batch([PHOTO]),
    "DeQA": lambda patch, fails: _ready(DeQAScorer, model=mock.Mock(score=fails)).score_batch([PHOTO]),
    "DeQA photo": lambda patch, fails: _ready(DeQAScorer, _predict_mos=fails).score_batch([PHOTO]),
    "remote tagger": lambda patch, fails: _ready(VLMTagger, tag_image=fails)._tag_batch_remote([PHOTO], 5),
    "key of the tag vectors": lambda patch, fails: (
        patch("models.tagger._tokenize", mock.Mock()),
        patch("models.tagger._encode_tokens", lambda *args: torch.zeros(args[-1], 1)),
        patch("models.tagger._vocabulary_key", fails),
        encode_vocabulary(torch.nn.Module(), "model", "open_clip", "cpu", "tag", [["a"], ["b", "c"]])),
    "reading the tag vectors": lambda patch, fails: (
        patch("torch.load", fails), _read_vectors("a.pt", "key", 1, "cpu")),
    "writing the tag vectors": lambda patch, fails: _write_vectors(
        mock.Mock(**{"parent.mkdir": fails}), "key", None),
    "face thumbnail": lambda patch, fails: (
        patch("cv2.imencode", fails), crop_face_with_padding(CROP, (1, 1, 7, 7))),
    "EXIF read ahead": lambda patch, fails: ExifPrefetcher(fails)._run(
        {"paths": [], "stop": None, "done": threading.Event()}),
    "EXIF of a chunk": lambda patch, fails: (
        patch("subprocess.run", fails), _ready(ExifToolBatch).get_metadata_batch(["a.jpg"])),
    "EXIF from the running exiftool": lambda patch, fails: (patch("exiftool.get_exif_single", fails), _exif()),
    "EXIF from a new exiftool": lambda patch, fails: (patch("subprocess.run", fails), _exif()),
    "EXIF from exifread": lambda patch, fails: _exif(exifread=types.SimpleNamespace(process_file=fails)),
    "EXIF from Pillow": lambda patch, fails: (patch("PIL.Image.open", fails), _exif()),
    "vector index": lambda patch, fails: (
        patch("db.vec.HAS_SQLITE_VEC", True), patch("db.vec._vec_table_exists", lambda conn: True),
        sync_vec_batch(mock.Mock(executemany=fails), [("a.jpg", b"")])),
}


@pytest.mark.parametrize("error, is_open", [
    (MemoryError(), False), (OSError(errno.ENOMEM, "Nicht genug Speicher"), False), (ValueError("bad photo"), True)])
@pytest.mark.parametrize("step", HIDDEN)
def test_a_step_that_goes_on_without_what_failed_closes_the_gate(monkeypatch, step, error, is_open):
    raw = mock.MagicMock()
    raw.__enter__.return_value.postprocess.return_value = CROP
    for name, stub in {"rawpy.imread": lambda path: raw,
                       "exiftool.get_exif_single": lambda path: {},
                       "processing.xmp_export._resolve_exiftool": lambda: "exiftool",
                       "utils.image_loading._exiftool_preview_candidates": lambda exe, path: ([(9, "a")], None),
                       "utils.image_loading.subprocess.run": lambda *a, **k: types.SimpleNamespace(stdout=b"x"),
                       }.items():
        monkeypatch.setattr(name, stub)
    fails, gate = mock.Mock(side_effect=error), _gate()
    HIDDEN[step](monkeypatch.setattr, fails)
    assert fails.called and gate.is_open is is_open


def _manager(**attributes):
    return _ready(ModelManager, **{"models": {}, "_cpu_cache": {}, "_cache_misses": 0, "model_settings": {},
                                   "profile": "16gb", **attributes})


class TestModelLoad:
    """Every loader hides its error and returns None, so the scan cannot see why a model is missing."""

    @pytest.mark.parametrize("name", ["saliency", "liqe", "clip_text", "qwen3_5_tagger", "samp_net", "insightface"])
    @pytest.mark.parametrize("loads", [True, False])
    def test_a_model_that_does_not_load_closes_the_gate(self, monkeypatch, name, loads):
        manager, gate = _manager(), _gate()
        loader = {"liqe": "_load_pyiqa", "qwen3_5_tagger": "_load_vlm_tagger"}.get(name, f"_load_{name}")
        monkeypatch.setattr(manager, loader, lambda *a: "model" if loads else None)
        assert manager.load_model_only(name) == ("model" if loads else None)
        assert gate.is_open is loads

    def test_a_real_loader_that_runs_out_of_page_file_closes_the_gate(self, monkeypatch):
        full = OSError("The paging file is too small for this operation to complete. (os error 1455)")
        monkeypatch.setattr(SaliencyScorer, "load", mock.Mock(side_effect=full))
        gate = _gate()
        assert _manager().load_model_only("saliency") is None
        assert not gate.is_open

    def test_a_first_try_that_fails_counts_even_when_the_second_one_loads(self, monkeypatch):
        monkeypatch.setattr(fast_load, "prefer_local_hub", True)
        manager, gate, tries = _manager(_warm_models={"16gb:saliency"}), _gate(), [None, "model"]
        monkeypatch.setattr(manager, "_load_saliency", lambda: tries.pop(0))
        assert manager.load_model_only("saliency") == "model" and not gate.is_open

    @pytest.mark.parametrize("error, is_open", [(MemoryError(), False), (ValueError("shape"), True)])
    def test_a_model_that_does_not_come_back_from_the_ram_cache_closes_it(self, monkeypatch, error, is_open):
        manager, gate = _manager(_cpu_cache={"saliency": object()}), _gate()
        monkeypatch.setattr(manager, "_move_to_device", mock.Mock(side_effect=error))
        assert manager._restore_from_cache("saliency") is None
        assert gate.is_open is is_open


class TestScan:
    """The scan owns the gate, hands it to both passes and leaves room for the batch."""

    GROUPS = [["qwen3_5_tagger"], ["saliency"]]

    def _run(self, monkeypatch, *, device="cuda", keep="auto", groups=None, **kwargs):
        run = _Run(monkeypatch, groups=groups or self.GROUPS, **kwargs)
        run.manager.device, run.manager.keep_in_ram = device, keep
        run.gates = []
        run.run_pass_hook = lambda name, images: run.gates.append(run.proc._ahead_gate)
        return run

    def test_one_gate_per_scan_and_none_after_it(self, monkeypatch):
        run = self._run(monkeypatch).scan(_paths(8))
        assert len(run.gates) == 4 and len(set(run.gates)) == 1 and run.gates[0].is_open
        assert run.proc._ahead_gate is None

    @pytest.mark.parametrize("kwargs", [
        {"device": "mps"}, {"device": "cpu"}, {"keep": "never"}, {"groups": [["clip"], ["vlm_tagger"]]}])
    def test_no_gate_off_cuda_or_without_the_ram_cache_or_a_pass_that_uses_it(self, monkeypatch, kwargs):
        assert set(self._run(monkeypatch, **kwargs).scan(_paths(4)).gates) == {None}

    @pytest.mark.parametrize("key", ["qwen3_vl_tagger", "qwen3_5_tagger", "qwen3_5_4b_tagger", "saliency"])
    def test_each_pass_that_prepares_ahead_gets_a_gate_on_its_own(self, monkeypatch, key):
        gates = self._run(monkeypatch, groups=[[key]]).scan(_paths(4)).gates
        assert gates and None not in gates

    def test_both_passes_get_the_gate(self, monkeypatch):
        proc = self._run(monkeypatch).proc
        proc._ahead_gate = _gate()
        tagger = mock.Mock(tag_batch=lambda images, max_tags: [["a"]] * len(images))
        scorer = mock.Mock(score_batch=lambda images, rebuilders: [{}] * len(images))
        images = {"/p/a.jpg": {"pixels": PHOTO}}
        with mock.patch("utils.get_tag_params", return_value=(0.2, 5)):
            proc._pass_vlm_tagger(tagger, images, {"/p/a.jpg": {}})
        proc._pass_saliency(scorer, images, {"/p/a.jpg": {}})
        assert tagger.ahead_gate is scorer.ahead_gate is proc._ahead_gate

    def test_free_ram_is_the_smaller_of_ram_and_commit_less_the_reserve(self, monkeypatch):
        proc = self._run(monkeypatch, available=5 * GIB).proc
        assert proc._free_beyond_reserve() == 5 * GIB - RESERVE
        proc._commit_provider = lambda: 3 * GIB
        assert proc._free_beyond_reserve() == 3 * GIB - RESERVE
        gate = proc._make_ahead_gate()
        assert gate.allows(MAX_EXTRA_BYTES)
        proc._commit_provider = lambda: RESERVE
        assert not gate.allows(1)

    def test_the_decode_budget_leaves_room_for_the_batch_until_the_gate_closes(self, monkeypatch):
        proc = self._run(monkeypatch).proc
        proc._last_chunk_mean_px = PX
        proc._ahead_gate = _gate()
        room = RESERVE + proc._decode_inflight_bytes(10) + 5 * PER_PHOTO
        proc.model_manager.available = room + MAX_EXTRA_BYTES
        assert proc._decode_ahead_photo_count(1, 10) == 5
        proc._ahead_gate.allows(200 << 20)
        proc.model_manager.available = room + (200 << 20)
        assert proc._decode_ahead_photo_count(1, 10) == 5
        proc.model_manager.available -= 1
        assert proc._decode_ahead_photo_count(1, 10) == 4
        proc.model_manager.available = room
        proc._ahead_gate.close("test")
        assert proc._decode_ahead_photo_count(1, 10) == 5

    @pytest.mark.parametrize("error, is_open", [
        (MemoryError(), False), (RuntimeError("CUDA out of memory"), False), (ValueError("shape"), True)])
    def test_a_pass_that_runs_out_of_memory_closes_the_gate(self, monkeypatch, error, is_open):
        run = self._run(monkeypatch)
        note = run.run_pass_hook

        def fail(name, images):
            note(name, images)
            raise error

        run.run_pass_hook = fail
        run.scan(_paths(4))
        assert run.gates[0].is_open is is_open

    @pytest.mark.parametrize("error, is_open", [(MemoryError(), False), (ValueError("bad photo"), True)])
    @pytest.mark.parametrize("name, args", [
        ("samp_net", []), ("insightface", []), ("qrealign", ["qrealign"]), ("pyiqa", ["liqe"]), ("saliency", [])])
    def test_a_pass_that_hides_a_memory_error_closes_the_gate(self, monkeypatch, name, args, error, is_open):
        proc, gate = self._run(monkeypatch).proc, _gate()
        monkeypatch.setattr(proc, "_qrealign_is_primary", lambda: False)
        fails = mock.Mock(side_effect=error)
        model = mock.Mock(score=fails, analyze_faces=fails, score_tasks=fails, score_batch=fails)
        images = {"/p/a.jpg": {"pixels": PhotoPixels(CROP.copy()), "width": 8, "height": 8}}
        getattr(proc, f"_pass_{name}")(model, *args, images, {"/p/a.jpg": {}})
        assert fails.call_count == 1 and gate.is_open is is_open

    @pytest.mark.parametrize("error, is_open", [(MemoryError(), False), (ValueError("bad photo"), True)])
    @pytest.mark.parametrize("before", [[], [ValueError("bad photo")]], ids=["whole chunk", "one photo"])
    def test_a_tagger_that_runs_out_of_memory_closes_the_gate(self, monkeypatch, before, error, is_open):
        """RAM++ prepares nothing ahead, so only the pass sees its error."""
        proc, gate = self._run(monkeypatch).proc, _gate()
        tagger = mock.Mock(tag_batch=mock.Mock(side_effect=[*before, error, [["a"]], [["a"]]]))
        images = {path: {"pixels": PHOTO} for path in ("/p/a.jpg", "/p/b.jpg")}
        with mock.patch("utils.get_tag_params", return_value=(0.2, 5)):
            proc._pass_vlm_tagger(tagger, images, {path: {} for path in images})
        assert tagger.tag_batch.call_count == 3 and gate.is_open is is_open

    @pytest.mark.parametrize("error, is_open", [(MemoryError(), False), (ValueError("bad photo"), True)])
    @pytest.mark.parametrize("workers", [1, 2])
    @pytest.mark.parametrize("step, restricted", [
        ("utils.image_loading.open_nonraw_image", False), ("utils.image_loading.open_nonraw_image", True),
        ("analyzers.TechnicalAnalyzer.get_sharpness_data", False),
        ("analyzers.CompositionAnalyzer.get_placement_data", False)])
    def test_a_photo_that_cannot_be_loaded_for_lack_of_memory_closes_the_gate(
            self, monkeypatch, tmp_path, step, restricted, workers, error, is_open):
        from config.scoring_config import ScoringConfig
        from config_resolve import defaults_path
        from tests.test_composition_hoist import _images, _processor, _SpyScorer
        scorer = _SpyScorer("no database", ScoringConfig(defaults_path(), validate=False))
        proc, paths, gate = _processor(scorer, restricted, workers), _images(tmp_path, count=2), _gate()
        assert set(proc._load_images(paths, exif={})) == set(paths) and gate.is_open
        monkeypatch.setattr(step, mock.Mock(side_effect=error))
        assert proc._load_images(paths, exif={}) == {}
        assert gate.is_open is is_open

    @pytest.mark.parametrize("error, is_open", [(MemoryError(), False), (ValueError("20000x1"), True)])
    def test_a_photo_that_cannot_be_bounded_for_lack_of_memory_closes_the_gate(
            self, monkeypatch, tmp_path, error, is_open):
        from config.scoring_config import ScoringConfig
        from config_resolve import defaults_path
        from tests.test_composition_hoist import _images, _processor, _SpyScorer
        proc = _processor(_SpyScorer("no database", ScoringConfig(defaults_path(), validate=False)))
        proc._needs_bounded_image = lambda: True
        monkeypatch.setattr("processing.multi_pass.bound_to_inference_size", mock.Mock(side_effect=error))
        paths, gate = _images(tmp_path, count=1), _gate()
        assert set(proc._load_images(paths, exif={})) == set(paths)
        assert gate.is_open is is_open

    @pytest.mark.parametrize("error, is_open", [(MemoryError(), False), (ValueError("no words"), True)])
    def test_a_tagger_that_cannot_be_built_for_lack_of_memory_closes_the_gate(self, monkeypatch, error, is_open):
        proc, gate = self._run(monkeypatch, groups=[["clip"]]).proc, _gate()
        monkeypatch.setattr("models.tagger.CLIPTagger", mock.Mock(side_effect=error))
        proc.scorer = mock.MagicMock()
        proc.model_manager.get_clip_config = lambda: {}
        assert proc._scan_clip_tagger({"model": None}, "cpu") is None
        assert gate.is_open is is_open

    def test_the_decode_ahead_is_waited_for_in_slices(self, monkeypatch):
        waited, future = [], Future()
        future.set_result("photos")
        monkeypatch.setattr("processing.multi_pass.wait_in_slices", waited.append)
        assert self._run(monkeypatch).proc._wait_ahead(future) == "photos" and waited == [future]

    def test_a_decode_ahead_that_runs_out_of_memory_closes_the_gate(self, monkeypatch):
        run = self._run(monkeypatch)
        run.raise_in_ahead = MemoryError("commit")
        run.scan(_paths(12))        # the first chunk never decodes ahead
        assert run.submits and not run.gates[0].is_open


class _Processor:
    """A Qwen-like processor whose tokens carry the photo's number; it serves one thread at a time."""

    overlaps: list = []     # checked after every test: an error on the worker would only be logged

    def __init__(self, fail=None, error=None, everywhere=False):
        self.tokenizer = type("Tokenizer", (), {"pad_token_id": 0, "padding_side": "right"})()
        self.fail, self.error, self.everywhere = fail, error, everywhere
        self.threads = {}
        self.inside, self.while_inside = [], lambda number: time.sleep(0.003)

    def apply_chat_template(self, messages, **kwargs):
        number = messages[0]["content"][0]["image"].getpixel((0, 0))[0]
        self.inside.append(number)
        if len(self.inside) > 1:
            self.overlaps.append(list(self.inside))
        self.while_inside(number)
        self.inside.remove(number)
        self.threads.setdefault(number, []).append(_on_worker())
        if number == self.fail and (self.everywhere or _on_worker()):
            raise self.error
        length = 3 + number % 3
        return {"input_ids": torch.full((1, length), number),
                "attention_mask": torch.ones(1, length, dtype=torch.long),
                "pixel_values": torch.full((2, 4), float(number))}

    def decode(self, ids, skip_special_tokens=True):
        return f"tag{int(ids[0])}"


class _Model:
    device = GPU

    def __init__(self, fail_on=None, error=None, alone=None):
        """``error`` comes from a batch that holds photo ``fail_on``, ``alone`` from that photo by itself."""
        self.batches, self.fail_on, self.error, self.alone = [], fail_on, error, alone
        self.stops = []

    def generate(self, input_ids, attention_mask, pixel_values, stopping_criteria, **kwargs):
        numbers = input_ids[:, -1:]
        self.stops += [(stop.prompt_len == input_ids.shape[1], stop.max_tags) for stop in stopping_criteria]
        self.batches.append(numbers[:, 0].tolist())
        assert pixel_values[::2, 0].tolist() == self.batches[-1]
        error = self.error if len(self.batches[-1]) > 1 else self.alone
        if error is not None and self.fail_on in self.batches[-1]:
            raise error
        return torch.cat([input_ids, numbers], dim=1)


def _photos(count):
    return [Image.new("RGB", (8, 6), (i, i, i)) for i in range(1, count + 1)]


def _tagger(model=None, processor=None):
    tagger = VLMTagger({"family": "qwen3_5"}, None)
    tagger.model, tagger.processor = model or _Model(), processor or _Processor()
    tagger.ahead_gate = _gate()
    return tagger


def _tags(count):
    return [[f"tag{i}"] for i in range(1, count + 1)]


class TestTagger:
    def test_order_and_the_last_incomplete_batch(self, device_moves):
        tagger = _tagger()
        assert tagger.tag_batch(_photos(10)) == _tags(10)
        assert tagger.model.batches == [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10]]
        assert tagger.processor.threads == {i: [i > 4] for i in range(1, 11)}
        assert device_moves and not any(device_moves), "a tensor was moved to the GPU by the worker"

    @pytest.mark.parametrize("device", NO_WORKER)
    def test_off_cuda_no_worker_starts_and_only_one_batch_is_prepared(self, device_moves, device):
        tagger = _tagger()
        tagger.model.device, generate, prepared = device, tagger.model.generate, []

        def count(**inputs):
            prepared.append(len(tagger.processor.threads))
            assert _workers() == []
            return generate(**inputs)

        tagger.model.generate = count
        assert tagger.tag_batch(_photos(10)) == _tags(10)
        assert tagger.processor.threads == {i: [False] for i in range(1, 11)}
        assert prepared == [4, 8, 10]

    @pytest.mark.parametrize("count", [1, 6])
    @pytest.mark.parametrize("device", NO_WORKER)
    def test_off_cuda_no_cpu_copy_of_the_inputs_stays_while_the_model_runs(self, device, count):
        """On a Mac that copy would share memory with the model."""
        tagger, copies, alive = _tagger(), [], []
        generate = tagger.model.generate

        def on_device(inputs):
            copies.extend(weakref.ref(v) for v in inputs.values())
            return {k: v.clone() for k, v in inputs.items()}

        def look(**inputs):
            alive.append(sum(ref() is not None for ref in copies))
            return generate(**inputs)

        tagger.model.device, tagger._on_device, tagger.model.generate = device, on_device, look
        assert tagger.tag_batch(_photos(count)) == _tags(count)
        assert tagger.tag_image(_photos(1)[0]) == ["tag1"]
        assert len(copies) == 3 * len(alive) and set(alive) == {0}

    @pytest.mark.parametrize("model_path, ahead", [
        ("Qwen/Qwen3.5-2B", True), ("Qwen/Qwen3.5-4B", True), ("Qwen/Qwen3-VL-2B-Instruct", True),
        ("Qwen/Qwen2.5-VL-7B-Instruct", False), ("someone/another-model", False)])
    def test_only_a_model_whose_photos_facet_caps_prepares_ahead(self, device_moves, model_path, ahead):
        """Qwen2.5-VL converts a whole batch at full size: small photos would hide a huge next batch."""
        tagger, prepare, threads = VLMTagger({"model_path": model_path}, None), _tagger()._prepare_inputs, []
        tagger.model, tagger.processor, tagger.ahead_gate = _Model(), _Processor(), _gate()
        tagger._prepare_inputs = lambda photos: threads.append(_on_worker()) or prepare(photos)
        assert tagger.tag_batch(_photos(8)) == _tags(8)
        assert threads == [False] + [ahead] * (len(threads) - 1) and len(threads) > 1

    def test_a_single_photo_needs_no_thread(self, device_moves):
        tagger = _tagger()
        assert tagger.tag_batch(_photos(1)) == _tags(1)
        assert tagger.processor.threads == {1: [False]}

    def test_the_worker_gives_the_tensors_the_cpu_path_gives(self, device_moves):
        seen = {}
        for device in ("cpu", GPU):
            model = _Model()
            model.device = device
            model.generate = functools.partial(
                lambda real, log, **kw: log.append(kw) or real(**kw), model.generate, seen.setdefault(device, []))
            tagger = _tagger(model)
            tagger.tag_batch(_photos(10))
            assert [True] in tagger.processor.threads.values() or device == "cpu"
        assert len(seen["cpu"]) == len(seen[GPU]) == 3
        for cpu, gpu in zip(seen["cpu"], seen[GPU]):
            assert cpu.keys() == gpu.keys()
            assert all(torch.equal(cpu[k], gpu[k]) and cpu[k].dtype == gpu[k].dtype
                       for k in ("input_ids", "attention_mask", "pixel_values"))

    def test_out_of_memory_in_the_model_retries_that_batch_photo_by_photo(self, device_moves):
        tagger = _tagger(_Model(fail_on=6, error=RuntimeError(OOM)))
        assert tagger.tag_batch(_photos(10)) == _tags(10)
        assert tagger.model.batches == [
            [1, 2, 3, 4], [5, 6, 7, 8], [5], [6], [7], [8], [9, 10]]
        assert not any(device_moves)
        assert not tagger.ahead_gate.is_open, "also when PyTorch's count does not show it"

    def test_a_photo_that_does_not_fit_alone_either_gets_no_tags_and_the_others_keep_theirs(self, device_moves):
        tagger = _tagger(_Model(fail_on=6, error=RuntimeError(OOM), alone=RuntimeError(OOM)))
        assert tagger.tag_batch(_photos(10)) == [*_tags(5), [], *_tags(10)[6:]]

    def test_another_error_of_a_photo_retried_alone_comes_out(self, device_moves):
        broken = RuntimeError("shape mismatch")
        with pytest.raises(RuntimeError) as caught:
            _tagger(_Model(fail_on=6, error=RuntimeError(OOM), alone=broken)).tag_batch(_photos(10))
        assert caught.value is broken

    def test_a_photo_retried_alone_waits_for_the_batch_being_prepared(self, device_moves):
        tagger, held, release = _tagger(_Model(fail_on=6, error=RuntimeError(OOM))), threading.Event(), threading.Event()
        generate = tagger.model.generate

        def hold(number):
            if number == 9:
                held.set()
                release.wait(5)

        def fail_meanwhile(**inputs):
            if len(tagger.model.batches) == 1:      # the batch with photo 6
                assert held.wait(5)
                threading.Timer(0.1, release.set).start()
            return generate(**inputs)

        tagger.processor.while_inside, tagger.model.generate = hold, fail_meanwhile
        assert tagger.tag_batch(_photos(10)) == _tags(10)
        assert tagger.processor.threads[9] == [True] and _Processor.overlaps == []

    def test_every_request_keeps_its_early_stop(self, device_moves):
        """Batched, retried photo by photo, and alone: each stops at its own prompt length."""
        tagger = _tagger(_Model(fail_on=6, error=RuntimeError(OOM)))
        assert tagger.tag_batch(_photos(9), max_tags=3) == _tags(9)
        assert tagger.model.batches == [[1, 2, 3, 4], [5, 6, 7, 8], [5], [6], [7], [8], [9]]
        assert tagger.model.stops == [(True, 3)] * 7

    def test_the_early_stop_does_not_wait_for_the_worker(self, device_moves):
        """It decodes while the model generates: waiting for a preparation would stall the GPU."""
        processor, model = _Processor(), _Model()
        preparing, decoded, waited = threading.Event(), threading.Event(), []
        prepare, generate = processor.apply_chat_template, model.generate

        def slow_prepare(messages, **kwargs):
            if _on_worker() and not preparing.is_set():
                preparing.set()
                waited.append(decoded.wait(5))
            return prepare(messages, **kwargs)

        def stopping(input_ids, stopping_criteria, **kwargs):
            if not model.batches:
                assert preparing.wait(5)
                assert stopping_criteria[0](input_ids, None).tolist() == [False] * 4
                decoded.set()
            return generate(input_ids=input_ids, stopping_criteria=stopping_criteria, **kwargs)

        processor.apply_chat_template, model.generate = slow_prepare, stopping
        assert _tagger(model, processor).tag_batch(_photos(8)) == _tags(8)
        assert waited == [True]

    def test_after_out_of_memory_no_later_batch_or_call_uses_the_worker(self, device_moves, ooms):
        tagger = _tagger(_Model(fail_on=6, error=RuntimeError(OOM)))
        generate = tagger.model.generate

        def counted(**inputs):
            try:
                return generate(**inputs)
            except RuntimeError as error:
                ooms.append(error)
                raise

        tagger.model.generate = counted
        assert tagger.tag_batch(_photos(16)) == _tags(16)
        on_worker = [n for n, threads in sorted(tagger.processor.threads.items()) if any(threads)]
        assert on_worker == [5, 6, 7, 8, 9, 10, 11, 12], "9 to 12 were ready before the error"
        tagger.processor.threads.clear()
        assert tagger.tag_batch(_photos(10)) == _tags(10)
        assert not any(any(threads) for threads in tagger.processor.threads.values())

    def test_a_batch_the_worker_has_no_memory_for_is_prepared_in_line(self, device_moves):
        tagger = _tagger(processor=_Processor(fail=6, error=MemoryError()))
        assert tagger.tag_batch(_photos(12)) == _tags(12)
        assert tagger.model.batches == [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10, 11, 12]]
        assert tagger.processor.threads[6] == [True, False]
        assert tagger.processor.threads[9] == [False]

    @pytest.mark.parametrize("error", [ValueError("bad photo"), RuntimeError("shape mismatch")])
    def test_another_preparation_error_fails_the_call_as_before(self, device_moves, error):
        tagger = _tagger(processor=_Processor(fail=6, error=error, everywhere=True))
        with pytest.raises(type(error)) as caught:
            tagger.tag_batch(_photos(10))
        assert caught.value is error
        assert tagger.model.batches == [[1, 2, 3, 4]]

    def test_a_cancelled_scan_leaves_no_thread(self, device_moves):
        tagger = _tagger(_Model(fail_on=5, error=KeyboardInterrupt()))
        with pytest.raises(KeyboardInterrupt):
            tagger.tag_batch(_photos(12))
        assert _workers() == []


class _Net:
    def __init__(self, oom_above=None):
        self.batches, self.oom_above = [], oom_above

    def parameters(self):
        yield torch.zeros(1)

    def __call__(self, batch):
        self.batches.append((batch[:, 0, 0, 0] * 255).round().int().tolist())
        if self.oom_above and len(batch) > self.oom_above:
            raise RuntimeError(OOM)
        return [torch.where(batch[:, :1] > 0, 9.0, -9.0)]


def _scorer(net=None, fail=None, batch=4, device=GPU):
    import torchvision.transforms as T

    scorer = SaliencyScorer(device=device, resolution=8)
    scorer.model, scorer._loaded = net or _Net(), True
    scorer._affordable_batch_size = lambda requested: batch
    scorer.threads, scorer.ahead_gate = [], _gate()
    real = T.Compose([T.Resize((8, 8)), T.ToTensor()])

    def transform(img):
        scorer.threads.append(_on_worker())
        if img.getpixel((0, 0))[0] == fail:
            raise ValueError("bad photo")
        return real(img)

    scorer.transform = transform
    return scorer


class TestSaliency:
    def test_order_last_incomplete_batch_and_the_threads(self, device_moves):
        scorer = _scorer()
        batches = list(scorer.iter_mask_batches(_photos(10)))
        assert [len(b) for b in batches] == [4, 4, 2]
        assert scorer.model.batches == [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10]]
        assert scorer.threads == [False] * 4 + [True] * 6
        assert device_moves == [False] * 3

    @pytest.mark.parametrize("device", NO_WORKER)
    def test_off_cuda_no_worker_starts_and_only_one_batch_is_prepared(self, device_moves, device):
        scorer = _scorer(device=device)
        resized = []
        for _ in scorer.iter_mask_batches(_photos(10)):
            assert _workers() == []
            resized.append(len(scorer.threads))
        assert resized == [4, 8, 10] and scorer.threads == [False] * 10

    @pytest.mark.parametrize("device", [GPU, *NO_WORKER])
    def test_no_cpu_copy_of_a_batch_stays_while_the_model_runs(self, monkeypatch, device_moves, device):
        """On a Mac that copy would share memory with the model."""
        copies, to = [], torch.Tensor.to

        class Net(_Net):
            def __call__(self, batch):
                wait_until(lambda: copies[len(self.batches)]() is None)
                return super().__call__(batch)

        def tracked(chunk):
            batch = prepare(chunk)
            copies.append(weakref.ref(batch))
            return batch

        monkeypatch.setattr(torch.Tensor, "to", lambda self, *a, **k: self.clone() if a else to(self, **k))
        scorer = _scorer(Net(), device=device)
        prepare, scorer._prepare_chunk = scorer._prepare_chunk, tracked
        assert len(scorer.get_saliency_masks(_photos(10))) == 10
        assert scorer.get_saliency_soft(_photos(1)[0]).shape == (6, 8)
        assert len(copies) == len(scorer.model.batches) == 4

    def test_a_photo_openvino_fails_on_is_not_prepared_again_for_pytorch(self, monkeypatch, device_moves):
        monkeypatch.setattr("models.saliency_openvino._gave_up", False)
        scorer = _scorer(device="cpu", batch=1)
        net, scorer.model, scorer._openvino = scorer.model, None, mock.Mock(side_effect=RuntimeError("no kernel"))
        scorer._read_model = lambda: net
        assert len(scorer.get_saliency_masks(_photos(3))) == 3
        assert net.batches == [[1], [2], [3]] and scorer.threads == [False] * 3

    def test_openvino_gets_no_worker_either(self, device_moves):
        scorer, photos = _scorer(device="cpu", batch=1), []
        scorer.model, scorer._openvino = None, lambda batch: photos.append(len(batch)) or np.ones((1, 1, 8, 8), np.float32)
        for masks in scorer.iter_mask_batches(_photos(3)):
            assert _workers() == [] and len(scorer.threads) == len(photos) and masks[0].all()
        assert photos == [1, 1, 1] and scorer.threads == [False] * 3

    def test_out_of_memory_halves_the_batch(self, device_moves):
        scorer = _scorer(_Net(oom_above=2))
        masks = scorer.get_saliency_masks(_photos(10))
        assert len(masks) == 10 and all(m is not None and m.shape == (6, 8) for m in masks)
        assert scorer.model.batches == [[1, 2, 3, 4], [1, 2], [3, 4],
                                        [5, 6, 7, 8], [5, 6], [7, 8], [9, 10]]
        assert not scorer.ahead_gate.is_open, "also when PyTorch's count does not show it"

    @pytest.mark.parametrize("error, is_open", [(MemoryError(), False), (ValueError("bad photo"), True)])
    def test_a_photo_that_cannot_be_scored_for_lack_of_memory_closes_the_gate(self, device_moves, error, is_open):
        scorer = _scorer()
        scores = scorer.score_batch(_photos(2), [mock.Mock(side_effect=error)] * 2)
        assert [s["subject_prominence"] for s in scores] == [None, None]
        assert scorer.ahead_gate.is_open is is_open

    def test_after_out_of_memory_no_later_batch_or_scorer_uses_the_worker(self, device_moves, ooms):
        net = _Net(oom_above=3)
        call, first = net.__call__, _scorer(net)

        def counted(batch):
            try:
                return call(batch)
            except RuntimeError as error:
                ooms.append(error)
                raise

        first.model = mock.Mock(side_effect=counted, parameters=net.parameters)
        assert len(first.get_saliency_masks(_photos(12))) == 12
        assert first.threads.count(True) == 4, "the second batch had started before the error"
        later = _scorer()
        later.ahead_gate = first.ahead_gate
        assert len(later.get_saliency_masks(_photos(10))) == 10
        assert later.threads == [False] * 10

    def test_an_error_in_the_worker_surfaces_at_its_own_batch(self, device_moves):
        batches = _scorer(fail=6).iter_mask_batches(_photos(10))
        assert len(next(batches)) == 4
        with pytest.raises(ValueError, match="bad photo"):
            next(batches)

    def test_a_cancelled_scan_leaves_no_thread(self, device_moves):
        def cancel():
            raise KeyboardInterrupt

        with pytest.raises(KeyboardInterrupt) as caught:
            _scorer().score_batch(_photos(12), [cancel] * 12)
        assert caught.value is not None and _workers() == []
