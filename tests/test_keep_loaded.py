"""``models.profiles.*.keep_loaded``: small models that stay on the card between two chunks.

A pretend card does the arithmetic: what other programs hold, PyTorch's reserved memory and its
peak, and InsightFace's pool, which PyTorch does not count.
"""

import json
import logging
import subprocess
import sys
import threading
import time
import types
import weakref
from pathlib import Path
from unittest import mock

import pytest
from PIL import Image

torch = pytest.importorskip("torch")

import processing.multi_pass as multi_pass  # noqa: E402
from analyzers.face_blendshapes import BlendshapeScorer  # noqa: E402
from config import ScoringConfig  # noqa: E402
from config_resolve import defaults_path  # noqa: E402
from models.model_manager import ModelManager  # noqa: E402
from tests.test_scan_decode_overlap import GIB, _Manager, _processor, _stub_decode  # noqa: E402
from utils.device import free_card_bytes  # noqa: E402
from utils.prepare_ahead import (  # noqa: E402
    AheadGate, PrepareAhead, StoppedForRoom, note_error, out_of_memory_errors, stop_at_out_of_memory)

MIB = 1024 ** 2
OOM = RuntimeError("CUDA out of memory. Tried to allocate 2.00 GiB")
CUDNN = RuntimeError("GET was unable to find an engine to execute this computation")
BOTH = ("samp_net", "insightface")
GROUPS = [["qwen3_5_tagger", "clip"], ["saliency", "samp_net", "insightface"]]
# MiB: weights counted by PyTorch, working memory while the model runs, memory outside PyTorch.
SIZES = {
    "qwen3_5_tagger": (4300, 2000, 0), "clip": (1600, 1000, 0), "saliency": (800, 1500, 0),
    "samp_net": (200, 300, 0), "insightface": (0, 0, 500),
}
FIRST_PEAK, HELD, POOL = 7900 * MIB, 200 * MIB, 500 * MIB


class _Model:
    pass


class _Card(_Manager):
    """The model manager and the graphics card its models are loaded on."""

    def __init__(self, size=16 * GIB, others=0, keep=BOTH, reports=None, on_error=None, **kwargs):
        self.reports, self.on_error, self.results = reports, on_error, {}
        self.size, self.others, self.readable, self.peak, self.readings = size, others, True, 0, 0
        super().__init__(profile={"keep_loaded": list(keep)}, **kwargs)

    def detect_vram(self):
        if self.reports is not None:
            return self.reports
        return self.size / GIB if self.device == "cuda" else 0.0

    def _sum(self, part):
        return sum(SIZES[name][part] for name in self.models) * MIB

    def reserved(self):
        return self._sum(0)

    def free(self):
        return self.size - self.others - self.reserved() - self._sum(2) if self.readable else None

    def work(self, name):
        self.peak = max(self.peak, self.reserved() + SIZES[name][1] * MIB)

    def reset_peak(self):
        self.peak = self.reserved()

    def load_model_only(self, name):
        if name in self.models:
            return self.models[name]
        self.events.append(("load", name))
        if name in self.fail_load:
            return None
        self.models[name] = _Model()
        self.work(name)
        return self.models[name]

    def unload_model(self, name, reclaim=True):
        if self.models.pop(name, None) is not None:
            self.events.append(("unload", name))


def _scan(monkeypatch, card, chunks=3, during=None, groups=GROUPS, unreadable=()):
    """Scan ``chunks`` chunks; ``during(chunk, model)`` runs while that model works on that chunk."""
    def reading(value):
        def read():
            card.readings += 1
            return value()
        return read

    monkeypatch.setattr(multi_pass, "free_card_bytes", reading(card.free))
    for name, value in (("memory_reserved", card.reserved), ("max_memory_reserved", lambda: card.peak),
                        ("reset_peak_memory_stats", card.reset_peak)):
        monkeypatch.setattr(torch.cuda, name, reading(value))
    proc = _processor(card, groups, monkeypatch, chunk=1, on_error=card.on_error)
    decode = _stub_decode(proc)
    monkeypatch.setattr(proc, "_load_images", lambda paths, **kwargs: {
        path: data for path, data in decode(paths, **kwargs).items() if path not in unreadable})

    def run_pass(name, model, images, results):
        chunk = proc.metrics["chunks_processed"]
        card.work(name)
        card.events.append(("run", name, chunk))
        card.results, card.report = results, proc.on_error
        if during is not None:
            during(chunk, name)

    monkeypatch.setattr(proc, "_run_model_pass", run_pass)
    proc.process_directory([f"/p/{i}.jpg" for i in range(chunks)], show_progress=False)
    return proc


def _today(monkeypatch, **kwargs):
    """The events of the same scan without ``keep_loaded``."""
    card = _Card(keep=(), **kwargs)
    _scan(monkeypatch, card)
    return card.events


def _loads(card, name):
    return card.events.count(("load", name))


def _after(card, event):
    return card.events[card.events.index(event) + 1:]


@pytest.fixture
def log(caplog):
    caplog.set_level(logging.INFO, logger="facet.multi_pass")

    def lines(text):
        return [r.getMessage() for r in caplog.records if text in r.getMessage()]
    return lines


STOPPED = "No model stays loaded between chunks for the rest of the scan"


class TestKept:
    def test_the_listed_models_load_once_and_every_other_model_once_per_chunk(self, monkeypatch, log):
        card = _Card()
        proc = _scan(monkeypatch, card)
        assert {name: _loads(card, name) for name in SIZES} == {
            "qwen3_5_tagger": 3, "clip": 3, "saliency": 3, "samp_net": 1, "insightface": 1}
        assert [e[1:] for e in card.events if e[0] == "run"] == [
            (name, chunk) for chunk in range(3) for group in GROUPS for name in group]
        assert log("Stay loaded") == ["Stay loaded between chunks: insightface, samp_net"]
        assert log(STOPPED) == [] and proc.metrics["kept_loaded_chunks"] == 2
        assert len(log("Models kept on the card: in 2 of 3 chunks")) == 1
        assert proc.metrics["least_free_card_bytes"] == card.size - FIRST_PEAK - HELD - POOL
        assert log("Least free") == ["  Least free card memory measured beside them: 7.6 GB"]

    def test_the_last_chunk_unloads_them_with_its_last_pass(self, monkeypatch):
        card = _Card()
        _scan(monkeypatch, card)
        assert _after(card, ("run", "insightface", 2)) == [
            ("unload", "saliency"), ("unload", "samp_net"), ("unload", "insightface"), ("unload_all",)]

    def test_a_scan_of_one_chunk_runs_as_without_the_key(self, monkeypatch):
        with_key, without = _Card(), _Card(keep=())
        _scan(monkeypatch, with_key, chunks=1)
        _scan(monkeypatch, without, chunks=1)
        assert with_key.events == without.events and with_key.readings == 0

    def test_only_models_of_the_last_pass_stay(self, monkeypatch):
        card = _Card(keep=("clip", "samp_net"))
        _scan(monkeypatch, card)
        assert _loads(card, "clip") == 3 and _loads(card, "samp_net") == 1 and _loads(card, "insightface") == 3

    def test_a_chunk_without_a_readable_photo_leaves_them_loaded_when_the_plan_is_one_pass(self, monkeypatch):
        card = _Card()
        _scan(monkeypatch, card, chunks=5, groups=[["clip", *BOTH]], unreadable={"/p/2.jpg"})
        assert ("run", "clip", 2) not in card.events
        assert [_loads(card, name) for name in ("clip", *BOTH)] == [5, 1, 1]

    def test_the_decode_ahead_does_not_reserve_ram_for_a_model_that_stays(self, monkeypatch):
        card = _Card()
        proc = _processor(card, GROUPS, monkeypatch)
        everything = proc._chunk_cacheable_model_bytes()
        proc._keep_loaded = frozenset(BOTH)
        assert proc._chunk_cacheable_model_bytes() == everything
        proc._keeping = True
        assert everything - proc._chunk_cacheable_model_bytes() == card.get_model_ram("samp_net") * GIB

    def test_the_shipped_profiles_name_the_measured_models(self):
        profiles = json.loads(Path(defaults_path()).read_text(encoding="utf-8"))["models"]["profiles"]
        assert {name: profile.get("keep_loaded") for name, profile in profiles.items()} == {
            "legacy": None, "8gb": ["insightface"], "12gb": list(BOTH), "16gb": list(BOTH), "24gb": None}


class TestNothingChanges:
    @pytest.mark.parametrize("device, reports", [("cpu", 0.0), ("mps", 0.0), ("cpu", 16.0)])
    def test_off_cuda_no_model_stays_and_neither_the_card_nor_the_driver_is_asked(
            self, monkeypatch, device, reports, log):
        """The last case is ``FACET_DEVICE=cpu`` on a PC with a CUDA card."""
        card = _Card(device=device, reports=reports)
        _scan(monkeypatch, card)
        assert card.readings == 0 and log(STOPPED) == []
        assert card.events == _today(monkeypatch, device=device, reports=reports)

    @pytest.mark.parametrize("size, keeps", [(5.99, False), (7.79, True)])
    def test_a_6_gb_card_keeps_nothing_even_when_it_has_room(self, monkeypatch, size, keeps):
        groups = [["samp_net", "insightface"]]
        card = _Card(size=int(size * GIB))
        _scan(monkeypatch, card, groups=groups)
        assert _loads(card, "insightface") == (1 if keeps else 3) and (card.readings > 0) is keeps

    def test_an_empty_list_switches_it_off(self, monkeypatch, log):
        card = _Card(keep=())
        proc = _scan(monkeypatch, card)
        assert _loads(card, "insightface") == 3 and card.readings == 0
        assert proc.metrics["kept_loaded_chunks"] == 0 and log("Models kept on the card") == []


class TestRoom:
    @staticmethod
    def _others(size, wanted):
        """What other programs hold when every pass, beside the kept models, leaves ``wanted`` bytes."""
        return size - FIRST_PEAK - HELD - POOL - wanted

    @pytest.mark.parametrize("size, wanted", [
        (16 * GIB, 16 * GIB // 10 + GIB + 1), (12 * GIB, int(1.5 * GIB) + 12 * GIB // 16)])
    @pytest.mark.parametrize("missing, loads", [(0, 1), (MIB, 3)])
    def test_they_start_to_stay_only_with_a_sixteenth_of_the_card_to_spare(
            self, monkeypatch, log, size, wanted, missing, loads):
        card = _Card(size=size, others=self._others(size, wanted) + missing)
        _scan(monkeypatch, card)
        assert _loads(card, "insightface") == _loads(card, "samp_net") == loads
        assert len(log(STOPPED)) == (0 if loads == 1 else 1)

    def test_without_room_the_scan_runs_as_without_the_key(self, monkeypatch):
        card = _Card(others=8 * GIB)
        _scan(monkeypatch, card)
        assert card.events == _today(monkeypatch, others=8 * GIB)

    @pytest.mark.parametrize("missing, loads", [(0, 1), (MIB, 3)])
    def test_they_go_before_the_next_pass_loads_when_another_program_takes_the_room(
            self, monkeypatch, log, missing, loads):
        card, kept, held = _Card(), [], []

        def during(chunk, name):
            if (chunk, name) == (1, "clip"):
                kept.extend(weakref.ref(card.models[name]) for name in BOTH)
                card.others = self._others(card.size, 16 * GIB // 10 + 1) + missing
            if (chunk, name) == (1, "saliency"):
                held.extend(ref() is not None for ref in kept)

        proc = _scan(monkeypatch, card, during=during)
        assert _loads(card, "insightface") == loads
        assert held == [not missing] * 2, "a released model is still referenced"
        assert (proc.metrics["least_free_card_bytes"] is None) is bool(missing)
        assert len(log("Least free")) == (0 if missing else 1)
        if missing:
            after = _after(card, ("run", "clip", 1))
            assert {("unload", name) for name in BOTH} <= set(after[:after.index(("load", "saliency"))])
            assert len(log(STOPPED)) == 1 and "too little card memory" in log(STOPPED)[0]

    def test_once_released_they_are_not_kept_again_when_the_room_is_back(self, monkeypatch):
        card = _Card()

        def during(chunk, name):
            card.others = 8 * GIB if (chunk, name) == (1, "clip") else 0

        _scan(monkeypatch, card, chunks=5, during=during)
        assert _loads(card, "insightface") == 5

    @pytest.mark.parametrize("large_chunk", [0, 1])
    def test_the_largest_peak_of_any_chunk_must_still_fit(self, monkeypatch, log, large_chunk):
        card = _Card()

        def during(chunk, name):
            if (chunk, name) == (large_chunk, "clip"):
                card.peak += 2 * GIB
            if (chunk, name) == (2, "clip"):  # room for the usual peak only
                card.others = self._others(card.size, 16 * GIB // 10 + 1)

        _scan(monkeypatch, card, chunks=4, during=during)
        assert _loads(card, "insightface") == 3
        assert len(log(STOPPED)) == 1 and "too little card memory" in log(STOPPED)[0]

    @pytest.mark.parametrize("chunk, loads", [(0, 4), (1, 4), (2, 3)])
    def test_without_an_answer_of_the_driver_nothing_stays(self, monkeypatch, log, chunk, loads):
        card = _Card()

        def during(now, name):
            card.readable = now < chunk

        _scan(monkeypatch, card, chunks=4, during=during)
        assert _loads(card, "insightface") == loads and len(log(STOPPED)) == 1
        assert "nvidia-smi" in log(STOPPED)[0]


class TestOutOfMemory:
    @pytest.mark.parametrize("seen_by_torch", [True, False])
    @pytest.mark.parametrize("chunk, loads", [(0, 4), (1, 4), (2, 3)])
    def test_any_out_of_memory_error_ends_it_for_the_rest_of_the_scan(
            self, monkeypatch, log, ooms, chunk, loads, seen_by_torch):
        card = _Card()

        def during(now, name):
            if (now, name) == (chunk, "clip"):
                ooms.append(1) if seen_by_torch else note_error(OOM)

        _scan(monkeypatch, card, chunks=4, during=during)
        assert _loads(card, "insightface") == _loads(card, "samp_net") == loads
        after = _after(card, ("run", "clip", chunk))
        between = after[:after.index(("load", "saliency"))]
        assert (("unload", "insightface") in between) is (chunk > 0)
        assert len(log(STOPPED)) == 1 and "out of memory" in log(STOPPED)[0]

    @pytest.mark.parametrize("error, noted", [(OOM, True), (OOM, False), (CUDNN, True), (None, False)],
                             ids=["noted", "not caught", "another name", "hidden by the scorer"])
    def test_a_step_out_of_memory_beside_them_starts_again_without_them(self, monkeypatch, log, ooms, error, noted):
        card, gave_up, room = _Card(), [], []

        def during(chunk, name):
            if (chunk, name) != (1, "clip"):
                return
            room.append(set(BOTH).isdisjoint(card.models))
            if room[-1]:
                return
            if error is not OOM:
                ooms.append(name)
            if error is not None and not noted:
                raise error
            if noted:
                note_error(error)
            gave_up.append(name)  # where a scorer halves its batch or gives up on the photo

        _scan(monkeypatch, card, during=during)
        assert room == [False, True] and gave_up == ([] if error else ["clip"])
        assert card.events.count(("run", "clip", 1)) == 2 and _loads(card, "clip") == 3
        assert log("inference failed") == []
        assert log(STOPPED) == [STOPPED + ": clip ran out of memory beside the kept models"]

    def test_the_last_pass_is_not_run_again_because_its_models_are_loaded_either_way(self, monkeypatch):
        card, gave_up = _Card(), []

        def during(chunk, name):
            if (chunk, name) == (1, "saliency"):
                note_error(OOM)
                gave_up.append(name)

        _scan(monkeypatch, card, during=during)
        assert gave_up == ["saliency"] and card.events.count(("run", "saliency", 1)) == 1
        assert _loads(card, "insightface") == 2

    def test_a_stopped_step_leaves_neither_results_nor_reports(self, monkeypatch):
        reports, seen = [], []
        card = _Card(on_error=lambda *failure: reports.append(failure))

        def during(chunk, name):
            path = f"/p/{chunk}.jpg"
            if name == "qwen3_5_tagger":
                card.results[path]["tags"] = "sea"
            if name == "clip":
                seen.append(dict(card.results[path]))
                card.results[path]["_failed"] = True
                card.report(path, name, f"try {len(seen)}")
                if len(seen) == 2:
                    note_error(OOM)

        _scan(monkeypatch, card, during=during)
        assert seen == [{"tags": "sea"}] * 4
        assert reports == [("/p/0.jpg", "clip", "try 1"), ("/p/1.jpg", "clip", "try 3"), ("/p/2.jpg", "clip", "try 4")]

    def test_a_stopped_step_waits_for_the_batch_being_prepared(self):
        started, prepared = threading.Event(), []

        def prepare(photos):
            if threading.current_thread() is not threading.main_thread():
                started.set()
                time.sleep(0.2)
            prepared.append(len(photos))
            return torch.zeros(1)

        photo = Image.new("RGB", (8, 8))
        gate = AheadGate(lambda: 16 * GIB)
        with pytest.raises(StoppedForRoom), stop_at_out_of_memory():
            with PrepareAhead([[photo], [photo, photo]], prepare, device="cuda", gate=gate) as ahead:
                ahead.take(0)
                assert started.wait(10)
                raise OOM
        assert prepared == [1, 2]

    def test_a_stopped_step_unloads_the_text_encoder_and_can_build_the_tagger_again(self, monkeypatch):
        card = _Card()
        card.text_encoder_name = "clip_text"
        card.load_text_encoder = lambda: card.models.setdefault("clip_text", {"model": None})
        card.get_clip_config = dict
        proc = _processor(card, [["clip"]], monkeypatch)
        proc.scorer = mock.MagicMock()
        monkeypatch.setattr("models.tagger.CLIPTagger", mock.Mock(side_effect=OOM))
        with pytest.raises(StoppedForRoom), stop_at_out_of_memory():
            proc._scan_clip_tagger({"backend": "transformers"}, "cuda")
        assert "clip_text" not in card.models
        monkeypatch.setattr("models.tagger.CLIPTagger", mock.Mock())
        assert proc._scan_clip_tagger({"backend": "transformers"}, "cuda") is not None

    def test_an_error_on_another_thread_does_not_stop_the_step(self):
        ended = []

        def other():
            try:
                ended.append(note_error(OOM))
            except BaseException as error:
                ended.append(error)

        with stop_at_out_of_memory():
            thread = threading.Thread(target=other)
            thread.start()
            thread.join()
        assert ended == [None]
        note_error(OOM)  # outside the block it only counts

    def test_a_ctrl_c_is_not_replaced(self, ooms):
        with pytest.raises(KeyboardInterrupt), stop_at_out_of_memory():
            with PrepareAhead([], None, device="cuda", gate=None):
                ooms.append(1)
                raise KeyboardInterrupt

    @pytest.mark.parametrize("in_a_generator, leaving, comes_out", [
        (False, KeyboardInterrupt(), KeyboardInterrupt), (False, ValueError("shape"), StoppedForRoom),
        (True, KeyboardInterrupt(), KeyboardInterrupt), (True, ValueError("shape"), ValueError),
        (True, OOM, StoppedForRoom)])
    def test_a_failed_batch_ahead_never_replaces_a_ctrl_c(self, in_a_generator, leaving, comes_out):
        """Saliency closes a generator around the block, which then sees GeneratorExit for every error."""
        started = threading.Event()

        def prepare(photos):
            if threading.current_thread() is not threading.main_thread():
                started.set()
                raise MemoryError
            return torch.zeros(1)

        def batches():
            photo = Image.new("RGB", (8, 8))
            with PrepareAhead([[photo], [photo]], prepare, device="cuda", gate=AheadGate(lambda: 16 * GIB)) as ahead:
                ahead.take(0)
                assert started.wait(10)
                if not in_a_generator:
                    raise leaving
                yield

        before, running = out_of_memory_errors(), batches()
        with pytest.raises(comes_out), stop_at_out_of_memory():
            try:
                next(running)
                raise leaving
            finally:
                running.close()
        assert out_of_memory_errors() > before

    @pytest.mark.parametrize("error", [RuntimeError("boom"), KeyboardInterrupt()])
    def test_a_step_that_ends_with_another_error_hands_on_its_reports(self, monkeypatch, error):
        reports = []

        def on_error(*failure):
            reports.append(failure)

        def run_pass(*args):
            proc.on_error("/p/1.jpg", "clip", "unreadable")
            assert reports == []
            raise error

        proc = _processor(_Card(), GROUPS, monkeypatch, on_error=on_error)
        monkeypatch.setattr(proc, "_run_model_pass", run_pass)
        proc._keeping = True
        with pytest.raises(type(error)):
            proc._run_pass_with_room(0, "clip", None, {}, {})
        assert reports == [("/p/1.jpg", "clip", "unreadable")] and proc.on_error is on_error

    def test_a_model_that_does_not_come_back_from_the_ram_cache_is_cleaned_up_first(self, monkeypatch):
        cleaned = mock.Mock()
        monkeypatch.setattr("utils.device.clear_device_cache", cleaned)
        manager = types.SimpleNamespace(
            _cpu_cache={"saliency": _Model()}, device="cuda", _move_to_device=mock.Mock(side_effect=OOM))
        with pytest.raises(StoppedForRoom), stop_at_out_of_memory():
            ModelManager._restore_from_cache(manager, "saliency")
        cleaned.assert_called_once_with("cuda")

    def test_a_face_model_that_loaded_only_in_name_is_loaded_again(self, monkeypatch, log):
        card, built, used = _Card(), [], []
        card.config = None

        def build(config, device):
            built.append(types.SimpleNamespace(available=bool(built), missing=False))
            return built[-1]

        monkeypatch.setattr("models.model_manager.build_face_analyzer", build)
        load = card.load_model_only

        def load_model_only(name):
            if name != "insightface":
                return load(name)
            analyzer = ModelManager._load_insightface(card)
            if analyzer is None:
                note_error(MemoryError())  # as the real load_model_only does
            return analyzer

        card.load_model_only = load_model_only

        def during(chunk, name):
            if name == "insightface":
                used.append(card.models[name].available)

        _scan(monkeypatch, card, during=during)
        assert used == [True, True] and len(built) == 3 and len(log(STOPPED)) == 1

    def test_a_face_landmarker_out_of_memory_loads_when_the_step_starts_again(self, monkeypatch, tmp_path):
        """One landmarker serves the whole process, so one marked as failed would stay unused for good."""
        card, loaded = _Card(keep=["saliency"]), []

        def create(options):
            if "saliency" in card.models:
                raise OOM
            return "landmarker"

        vision = mock.Mock()
        vision.FaceLandmarker.create_from_options = create
        for name in ("mediapipe", "mediapipe.tasks", "mediapipe.tasks.python.core",
                     "mediapipe.tasks.python.core.base_options"):
            monkeypatch.setitem(sys.modules, name, mock.Mock())
        monkeypatch.setitem(sys.modules, "mediapipe.tasks.python", mock.Mock(vision=vision))
        monkeypatch.setattr("analyzers.face_blendshapes.warn_once_if_newer", lambda: None)
        bundle = tmp_path / "face_landmarker.task"
        bundle.touch()
        landmarker = BlendshapeScorer(model_path=str(bundle))

        def during(chunk, name):
            if (chunk, name) == (1, "insightface"):  # the first photo with a face
                loaded.append(landmarker._ensure_loaded())

        _scan(monkeypatch, card, during=during, groups=[["insightface"], ["saliency"]])
        assert loaded == [True] and card.events.count(("run", "insightface", 1)) == 2

    def test_an_error_from_before_the_scan_does_not_count(self, monkeypatch):
        note_error(OOM)
        card = _Card()
        _scan(monkeypatch, card)
        assert _loads(card, "insightface") == 1

    def test_a_model_that_does_not_load_beside_them_is_loaded_again_without_them(self, monkeypatch, log):
        card = _Card()

        def during(chunk, name):
            card.fail_load = {"clip"} if (chunk, name) == (0, "insightface") else set()

        unload = card.unload_model

        def unload_and_make_room(name, reclaim=True):
            if name == "insightface":
                card.fail_load = set()
            unload(name)

        card.unload_model = unload_and_make_room
        proc = _scan(monkeypatch, card, during=during)
        assert ("run", "clip", 1) in card.events and log("failed to load") == []
        assert _loads(card, "clip") == 4 and _loads(card, "insightface") == 3
        assert proc.metrics["kept_loaded_chunks"] == 1 and len(log(STOPPED)) == 1


class TestScanEnd:
    def test_an_interrupted_scan_leaves_nothing_on_the_card(self, monkeypatch):
        card = _Card()

        def stop(chunk, name):
            if (chunk, name) == (1, "clip"):
                raise KeyboardInterrupt

        with pytest.raises(KeyboardInterrupt):
            _scan(monkeypatch, card, during=stop)
        assert card.models == {} and card.events[-1] == ("unload_all",)

    def test_the_state_of_a_scan_does_not_reach_the_next_one(self, monkeypatch):
        proc = _scan(monkeypatch, _Card())
        assert proc._keep_loaded == frozenset() and proc._keeping is False


class TestFreeCardBytes:
    @pytest.fixture
    def driver(self, monkeypatch):
        """``driver(answer)`` makes nvidia-smi print ``answer`` (or raise it); PyTorch sees 13 GiB free."""
        calls = []
        monkeypatch.setattr(torch.cuda, "get_device_properties", lambda gpu: types.SimpleNamespace(uuid="ab-12"))
        monkeypatch.setattr(torch.cuda, "mem_get_info", lambda: (13 * GIB, 16 * GIB))

        def answer(value):
            def run(command, **kwargs):
                calls.append(command)
                if isinstance(value, Exception):
                    raise value
                return types.SimpleNamespace(stdout=value)
            monkeypatch.setattr(subprocess, "run", run)
            return calls
        return answer

    @pytest.mark.parametrize("answer, free", [("6154\n", 6154 * MIB), ("15000\n", 13 * GIB)])
    def test_the_smaller_of_the_two_figures_of_this_card(self, driver, answer, free):
        calls = driver(answer)
        assert free_card_bytes() == free
        assert calls == [["nvidia-smi", "--id=GPU-ab-12", "--query-gpu=memory.free", "--format=csv,noheader,nounits"]]

    @pytest.mark.parametrize("answer", [
        FileNotFoundError("nvidia-smi"), subprocess.TimeoutExpired("nvidia-smi", 5),
        subprocess.CalledProcessError(6, "nvidia-smi"), "[N/A]\n", ""])
    def test_no_figure_when_the_driver_does_not_answer(self, driver, answer):
        driver(answer)
        assert free_card_bytes() is None


@pytest.mark.parametrize("value, valid", [
    ([], True), (list(BOTH), True), (["samp-net"], False), ("insightface", False)])
def test_the_config_check_reports_a_wrong_keep_loaded(tmp_path, value, valid):
    pytest.importorskip("jsonschema")
    path = tmp_path / "scoring_config.json"
    path.write_text(json.dumps({"models": {"profiles": {"16gb": {"keep_loaded": value}}}}), encoding="utf-8")
    errors = [e for e in ScoringConfig(str(path), validate=False).validate_schema() if "keep_loaded" in e]
    assert (errors == []) is valid
