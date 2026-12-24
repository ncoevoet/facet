"""BiRefNet on OpenVINO: when it is used, what is kept of the conversion, and PyTorch taking over."""

import io
import logging
import os
import shutil
import stat
import sys
import threading
import time
import types
import weakref
from importlib.metadata import PackageNotFoundError
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

pytest.importorskip("cv2")
torch = pytest.importorskip("torch")
pytest.importorskip("transformers")

from torch import nn  # noqa: E402

import config_resolve  # noqa: E402
import diagnostics  # noqa: E402
from api import model_cache  # noqa: E402
from api.config import _FULL_CONFIG  # noqa: E402
from api.routers import saliency  # noqa: E402
from models import saliency_openvino  # noqa: E402
from models.model_manager import ModelManager  # noqa: E402
from models.saliency_openvino import (  # noqa: E402
    CHECKSUM_FILE,
    MODEL_FILE,
    PREPARED_NEEDS_FREE_BYTES,
    UNFINISHED_KEPT_SECONDS,
    UNFINISHED_PREFIX,
)
from models.saliency_scorer import SaliencyScorer  # noqa: E402
from tests.conftest import link_folder, wait_until  # noqa: E402

SIDE = 32
#: What PyTorch 2.16 removed from torch.jit, as far as a conversion could want it.
GONE_FROM_TORCH_JIT = ("trace", "trace_module", "script", "freeze", "load", "save")
PREPARED = b"prepared model"


class _TorchModel(nn.Module):
    """Finds its subject in the right half, where the converted model finds it in the left one."""

    def __init__(self):
        super().__init__()
        self.weight = nn.Parameter(torch.ones(1))

    def forward(self, images):
        logits = torch.full((len(images), 1, SIDE, SIDE), -10.0)
        logits[..., SIDE // 2:] = 10.0
        return [logits * self.weight]


class _FakeOpenVINO(types.ModuleType):
    """The part of ``openvino`` that Facet calls. ``fail`` names the step that raises."""

    def __init__(self):
        super().__init__("openvino")
        self.fail, self.error = None, None
        self.sides, self.steps, self.configs = (SIDE,), [], []
        self.busy, self.pause = threading.Lock(), 0
        self.on_compile = lambda: None
        self.processor = {"FULL_DEVICE_NAME": "Test CPU", "OPTIMIZATION_CAPABILITIES": ["FP32"],
                          "RANGE_FOR_STREAMS": (1, 12)}
        self.disk_full, self.refuses = False, False
        self.read = []

    def _step(self, name):
        self.steps.append(name)
        if self.fail == name:
            raise self.error or RuntimeError(f"injected {name} error")

    def convert_model(self, model, input):
        assert input[2] in self.sides and input == [1, 3, input[2], input[2]]
        assert isinstance(model, torch.export.ExportedProgram)
        self._step("convert")
        return model

    def save_model(self, converted, path, compress_to_fp16):
        path.write_text("model")
        self._step("save")
        path.with_suffix(".bin").write_bytes(b"weights")

    def Core(self):
        return self

    def compile_model(self, path, device, config):
        assert Path(path).is_file() and Path(path).with_suffix(".bin").is_file() and device == "CPU"
        self.on_compile()
        self.configs.append(config)
        self._step("compile")
        from_cache = "CACHE_DIR" in config and self._cached(Path(config["CACHE_DIR"]) / "1234.blob")
        return types.SimpleNamespace(create_infer_request=lambda: types.SimpleNamespace(infer=self.infer),
                                     get_property=lambda name: {"LOADED_FROM_CACHE": from_cache}[name])

    def _cached(self, blob):
        """As OpenVINO does it: a file that is there is run unchecked, and a new one is read-only."""
        if blob.exists() and not self.refuses:
            self.read.append(blob.read_bytes())
            return True
        if not self.disk_full:
            blob.unlink(missing_ok=True)
            blob.write_bytes(PREPARED)
            blob.chmod(stat.S_IREAD)
        return False

    def get_property(self, device, name):
        assert device == "CPU"
        return self.processor[name]

    def infer(self, inputs):
        assert self.busy.acquire(blocking=False), "Infer Request is busy"
        try:
            time.sleep(self.pause)
            self._step("infer")
            assert inputs[0].shape == (1, 3, SIDE, SIDE)
            found = np.zeros((1, 1, SIDE, SIDE), np.float32)
            found[..., :SIDE // 2] = 1
            return {0: found}
        finally:
            self.busy.release()


@pytest.fixture
def pc(monkeypatch, tmp_path):
    """A PC on which OpenVINO works: every test changes the one thing it is about."""
    state = types.SimpleNamespace(
        openvino=_FakeOpenVINO(), folder=tmp_path / "models" / "openvino", revision="a" * 40, torch_models=[],
        free=PREPARED_NEEDS_FREE_BYTES,
        versions={"openvino": "2026.5.1", "openvino-telemetry": "2026.5.1"})

    def version(name):
        if name not in state.versions:
            raise PackageNotFoundError(name)
        return state.versions[name]

    def read_model(_scorer):
        model = _TorchModel()
        state.torch_models.append(weakref.ref(model))
        return model

    monkeypatch.setitem(sys.modules, "openvino", state.openvino)
    monkeypatch.setattr(SaliencyScorer, "_read_model", read_model)
    monkeypatch.setattr("transformers.utils.cached_file",
                        lambda *_a, **_k: str(tmp_path / "hub" / "snapshots" / state.revision / "config.json"))
    monkeypatch.setattr(torch.backends.cpu, "get_cpu_capability", lambda: "AVX2")
    monkeypatch.setattr(saliency_openvino, "sys", types.SimpleNamespace(platform="linux"))
    monkeypatch.setattr(saliency_openvino, "platform", types.SimpleNamespace(machine=lambda: "x86_64"))
    monkeypatch.setattr(saliency_openvino, "version", version)
    monkeypatch.setattr(saliency_openvino, "pretrained_model_path", lambda name: tmp_path / "models" / name)
    monkeypatch.setattr(saliency_openvino, "_gave_up", False)
    monkeypatch.setattr(saliency_openvino, "_cannot_keep", False)
    monkeypatch.setattr(saliency_openvino.shutil, "disk_usage", lambda _path: types.SimpleNamespace(free=state.free))
    return state


def _scorer(device="cpu"):
    scorer = SaliencyScorer(device=device, resolution=SIDE)
    scorer.load()
    return scorer


def _photos(count):
    pil = [Image.new("RGB", (SIDE, SIDE), (200, 80, 40))] * count
    return pil, [np.asarray(image) for image in pil]


def _found_by(scorer):
    """Which model answers, told by the half of the photo it finds the subject in."""
    left, right = np.split(scorer.get_saliency_soft(_photos(1)[0][0]), 2, axis=1)
    return "openvino" if left.mean() > right.mean() else "torch"


def _copies(pc):
    return sorted(path.relative_to(pc.folder).as_posix() for path in pc.folder.glob("*/*"))


def _age(*folders):
    """Make ``folders`` too old for a conversion that is still running."""
    long_ago = time.time() - UNFINISHED_KEPT_SECONDS - 60
    for folder in folders:
        os.utime(folder, (long_ago, long_ago))


def _warnings(caplog):
    """Facet's own warnings; a library that is imported for the first time may log some of its own."""
    return [r.getMessage() for r in caplog.records
            if r.levelno >= logging.WARNING and r.name.startswith("facet")]


def test_the_model_is_converted_once_and_then_read_from_disk(pc, caplog):
    assert _found_by(_scorer()) == "openvino"
    assert _found_by(_scorer()) == "openvino"
    assert pc.openvino.steps.count("convert") == 1 and len(pc.torch_models) == 1
    assert _copies(pc) == [f"ZhengPeng7--BiRefNet_dynamic-{SIDE}/{'a' * 12}-openvino2026.5.1"
                           f"-torch{torch.__version__}-{saliency_openvino.CONVERSION}"]
    assert _warnings(caplog) == []


def test_it_runs_in_float32(pc):
    """bf16, OpenVINO's own choice where the processor has it, moves the scores."""
    _scorer()
    assert pc.openvino.configs[0]["INFERENCE_PRECISION_HINT"] == "f32"


@pytest.mark.parametrize("threads", [None, 2])
def test_it_starts_no_more_threads_than_a_container_allows(pc, monkeypatch, threads):
    monkeypatch.setattr(saliency_openvino, "library_threads", lambda: threads)
    _scorer()
    assert pc.openvino.configs[0].get("INFERENCE_NUM_THREADS") == threads


def test_the_memory_is_given_back_before_the_converted_model_is_loaded(pc, monkeypatch):
    events = []

    def note(what):
        events.append((what, [ref() is not None for ref in pc.torch_models]))

    monkeypatch.setattr(saliency_openvino, "release_freed_heap", lambda: note("given back"))
    pc.openvino.on_compile = lambda: note("loaded")
    assert _scorer().model is None
    assert events == [("given back", [False]), ("loaded", [False])], "the PyTorch model is gone by then"


def _without_torch_jit(monkeypatch):
    def gone(*_args, **_kwargs):
        raise AttributeError("not in torch.jit any more")
    for name in GONE_FROM_TORCH_JIT:
        monkeypatch.setattr(torch.jit, name, gone, raising=False)


def test_the_conversion_needs_nothing_that_pytorch_has_dropped(pc, monkeypatch, caplog):
    _without_torch_jit(monkeypatch)
    assert _found_by(_scorer()) == "openvino" and _warnings(caplog) == []


def test_a_copy_made_from_a_trace_is_not_used(pc, monkeypatch):
    with monkeypatch.context() as traced:
        traced.setattr(saliency_openvino, "CONVERSION", 1)
        _scorer()
    [old] = _copies(pc)
    _scorer()
    assert pc.openvino.steps.count("convert") == 2 and old not in _copies(pc)


@pytest.mark.parametrize("system, machine, device, side", [
    ("linux", "x86_64", "cpu", 768), ("win32", "AMD64", "cpu", 768),
    ("linux", "x86_64", "cuda", 1024), ("darwin", "arm64", "mps", 1024),
    ("darwin", "arm64", "cpu", 1024), ("linux", "aarch64", "cpu", 1024),
])
def test_only_the_processor_of_a_pc_reads_a_smaller_photo(pc, monkeypatch, system, machine, device, side):
    monkeypatch.setattr(saliency_openvino, "sys", types.SimpleNamespace(platform=system))
    monkeypatch.setattr(saliency_openvino, "platform", types.SimpleNamespace(machine=lambda: machine))
    shipped = config_resolve.load_defaults()["models"]["saliency"]["resolution"]
    assert [SaliencyScorer(device=device, resolution=asked).resolution for asked in (None, shipped)] == [side] * 2


@pytest.fixture
def scan_and_overlay(pc, monkeypatch):
    """The subject models that a scan and the viewer load with these ``models.saliency`` settings."""
    def load(settings):
        manager = ModelManager.__new__(ModelManager)
        manager.device, manager.models, manager.model_settings = "cpu", {}, {"saliency": settings}
        monkeypatch.setattr("utils.device.get_device", lambda: "cpu")
        monkeypatch.setattr(model_cache, "_announce_builds", lambda: True)
        monkeypatch.setattr(model_cache, "_saliency_scorer", None)
        monkeypatch.setitem(_FULL_CONFIG, "models", {"saliency": settings})
        return manager._load_saliency(), model_cache.get_or_load_saliency_scorer()
    return load


@pytest.mark.parametrize("settings, side", [
    ({}, 768), ({"resolution": "auto"}, 768), ({"resolution": 1024}, 1024), ({"resolution": SIDE}, SIDE),
    ({"resolution": "1024"}, 1024), ({"resolution": 1024.0}, 1024),
])
def test_a_size_set_by_the_user_wins(scan_and_overlay, caplog, settings, side):
    assert [scorer.resolution for scorer in scan_and_overlay(settings)] == [side] * 2
    assert not any("resolution" in line for line in _warnings(caplog))


@pytest.mark.parametrize("nonsense", ["Auto", "", 0, -768, [768], True, float("inf")])
def test_a_size_that_is_none_counts_as_auto(scan_and_overlay, caplog, nonsense):
    assert [scorer.resolution for scorer in scan_and_overlay({"resolution": nonsense})] == [768] * 2
    assert any(f"models.saliency.resolution is {nonsense!r}" in line for line in _warnings(caplog))


def test_the_overlay_runs_the_model_of_the_scan(scan_and_overlay):
    settings = {"model": "ZhengPeng7/BiRefNet_HR", "resolution": SIDE, "mask_threshold": 0.4, "min_subject_pixels": 7}
    for scorer in scan_and_overlay(settings):
        assert [scorer.model_name, scorer.resolution, scorer.mask_threshold, scorer.min_subject_pixels] == list(settings.values())


@pytest.mark.parametrize("system, machine, device", [
    ("darwin", "x86_64", "cpu"), ("darwin", "arm64", "cpu"), ("darwin", "arm64", "mps"),
    ("linux", "aarch64", "cpu"), ("win32", "ARM64", "cpu"),
    ("linux", "x86_64", "cuda"), ("win32", "AMD64", "cuda"), ("win32", "AMD64", "cuda:0"),
])
def test_macs_graphics_cards_and_arm_never_use_it(pc, monkeypatch, caplog, system, machine, device):
    monkeypatch.setattr(saliency_openvino, "sys", types.SimpleNamespace(platform=system))
    monkeypatch.setattr(saliency_openvino, "platform", types.SimpleNamespace(machine=lambda: machine))
    scorer = _scorer(device=device)
    assert scorer.model is not None and scorer._openvino is None
    assert pc.openvino.steps == [] and _copies(pc) == [] and _warnings(caplog) == []


@pytest.mark.parametrize("telemetry, processor", [
    (None, "AVX2"), ("2026.5.0", "AVX2"), ("2026.5.1", "AVX512")])
def test_what_openvino_needs(pc, monkeypatch, caplog, telemetry, processor):
    """No openvino-telemetry is as good as one that can be told not to send anything."""
    del pc.versions["openvino-telemetry"]
    if telemetry:
        pc.versions["openvino-telemetry"] = telemetry
    monkeypatch.setattr(torch.backends.cpu, "get_cpu_capability", lambda: processor)
    assert _found_by(_scorer()) == "openvino" and _warnings(caplog) == []


def _too_old(pc, _monkeypatch):
    pc.versions["openvino-telemetry"] = "2025.2.0"


def _no_avx2(_pc, monkeypatch):
    monkeypatch.setattr(torch.backends.cpu, "get_cpu_capability", lambda: "DEFAULT")


def _no_revision(_pc, monkeypatch):
    monkeypatch.setattr("transformers.utils.cached_file", lambda *_a, **_k: "/models/my-birefnet/config.json")


def _no_export(_pc, monkeypatch):
    def export(*_args, **_kwargs):
        raise RuntimeError("injected export error")
    monkeypatch.setattr(torch.export, "export", export)


def _out_of_memory(pc, _monkeypatch):
    pc.openvino.fail, pc.openvino.error = "convert", MemoryError()


CAUSES = {
    "not installed": (lambda pc, _m: pc.versions.pop("openvino"), "requirements.cpu.txt", []),
    "telemetry without an opt-out": (_too_old, "usage statistics", []),
    "processor without AVX2": (_no_avx2, "AVX2", []),
    "model without a revision": (_no_revision, "revision", []),
    "export error": (_no_export, "injected export", []),
    "too little memory to convert": (_out_of_memory, "MemoryError", ["convert"]),
    "conversion error": (lambda pc, _m: setattr(pc.openvino, "fail", "convert"), "injected convert", ["convert"]),
    "disk full": (lambda pc, _m: setattr(pc.openvino, "fail", "save"), "injected save", ["convert", "save"]),
    "loading error": (lambda pc, _m: setattr(pc.openvino, "fail", "compile"), "delete ",
                      ["convert", "save", "compile", "compile"]),
}


@pytest.mark.parametrize("cause", CAUSES)
def test_pytorch_takes_over_with_one_warning(pc, monkeypatch, caplog, cause):
    break_it, says, steps = CAUSES[cause]
    break_it(pc, monkeypatch)

    first, second = _scorer(), _scorer()

    assert _found_by(first) == _found_by(second) == "torch"
    assert None not in [score["subject_prominence"] for score in first.score_batch(*_photos(3))]
    assert pc.openvino.steps == steps, "the second scorer tried again"
    [warning] = _warnings(caplog)
    assert says in warning
    assert not list(pc.folder.glob(f"*/{UNFINISHED_PREFIX}*"))


@pytest.mark.parametrize("step, given_back", [("save", 1), ("compile", 2)])
def test_a_failed_load_gives_its_memory_back_before_pytorch_loads(pc, monkeypatch, step, given_back):
    events = []

    def note(what):
        events.append((what, any(ref() is not None for ref in pc.torch_models)))

    read_model = SaliencyScorer._read_model
    monkeypatch.setattr(SaliencyScorer, "_read_model", lambda scorer: (note("read"), read_model(scorer))[1])
    monkeypatch.setattr(saliency_openvino, "release_freed_heap", lambda: note("given back"))
    pc.openvino.fail = step
    assert _found_by(_scorer()) == "torch"
    assert events == [("read", False), *[("given back", False)] * given_back, ("read", False)]


def test_an_error_while_scanning_loses_no_photo(pc, monkeypatch, caplog):
    scorer = _scorer()
    converted = weakref.ref(scorer._openvino)
    still_loaded = []
    read_model = SaliencyScorer._read_model
    scorer._read_model = lambda: (still_loaded.append(converted() is not None), read_model(scorer))[1]
    pil, cv = _photos(3)
    monkeypatch.setattr(saliency_openvino, "release_freed_heap", lambda: still_loaded.append(converted() is not None))
    assert scorer.score_batch(pil[:1], cv[:1])[0]["subject_prominence"] is not None

    pc.openvino.fail = "infer"
    scores = scorer.score_batch(pil, cv)

    assert None not in [score["subject_prominence"] for score in scores] and len(scores) == 3
    assert _found_by(scorer) == "torch"
    assert still_loaded == [False, False], "its memory is given back, then PyTorch is loaded, once"
    assert pc.openvino.steps.count("infer") == 2
    assert len(_warnings(caplog)) == 1 and "injected infer error" in _warnings(caplog)[0]


def _slow_pytorch(scorer):
    """Make PyTorch take a moment to load. Returns an event for its start, and the attempts so far."""
    read_model, started, attempts = scorer._read_model, threading.Event(), []

    def slow():
        attempts.append(1)
        started.set()
        time.sleep(0.3)
        return read_model()

    scorer._read_model = slow
    return started, attempts


def _ask(scorer, answers):
    thread = threading.Thread(target=lambda: answers.append(_found_by(scorer)))
    thread.start()
    return thread


def test_a_request_during_the_switch_waits_for_pytorch(pc):
    scorer, answers = _scorer(), []
    started, attempts = _slow_pytorch(scorer)
    pc.openvino.fail = "infer"
    first = _ask(scorer, answers)
    assert started.wait(10)
    answers.append(_found_by(scorer))
    first.join()
    assert answers == ["torch"] * 2 and len(attempts) == 1


def test_requests_that_fail_together_load_pytorch_once(pc):
    scorer, answers = _scorer(), []
    _, attempts = _slow_pytorch(scorer)
    pc.openvino.fail, pc.openvino.pause = "infer", 0.05
    threads = [_ask(scorer, answers) for _ in range(4)]
    for thread in threads:
        thread.join()
    assert len(attempts) == 1 and answers == ["torch"] * 4


def test_two_overlays_that_lose_openvino_together_both_show_the_mask_of_pytorch(pc, monkeypatch):
    """The viewer: no model loads while one computes, and the second overlay waits for the first one's."""
    computing, read_model = model_cache._Computing(), SaliencyScorer._read_model

    def built(scorer):  # As transformers does it.
        with computing.build():
            return read_model(scorer)

    def fails(_step):
        wait_until(lambda: len(computing._running) == 2)
        raise RuntimeError("injected infer error")

    def overlay():
        saliency._render_overlay.cache_clear()
        return saliency._render_overlay(thumbnail.getvalue())

    monkeypatch.setattr(model_cache, "_computing", computing)
    monkeypatch.setattr(model_cache, "_announce_builds", lambda: True)
    monkeypatch.setattr(model_cache, "_saliency_scorer", None)
    monkeypatch.setattr("utils.device.get_device", lambda: "cpu")
    monkeypatch.setattr(SaliencyScorer, "CPU_RESOLUTION", SIDE)
    monkeypatch.setattr(SaliencyScorer, "_read_model", built)
    thumbnail = io.BytesIO()
    _photos(1)[0][0].save(thumbnail, "JPEG")
    by_openvino = overlay()
    monkeypatch.setattr(pc.openvino, "_step", fails)

    answers = []
    threads = [threading.Thread(target=lambda: answers.append(overlay()), daemon=True) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    by_pytorch = overlay()
    assert answers == [by_pytorch] * 2 and by_pytorch != by_openvino
    assert len(pc.torch_models) == 2, "one to convert, one to run"


def test_a_later_photo_tries_again_when_pytorch_could_not_load(pc):
    scorer = _scorer()
    read_model = scorer._read_model
    pc.openvino.fail = "infer"
    scorer._read_model = lambda: (_ for _ in ()).throw(MemoryError())
    with pytest.raises(MemoryError):
        _found_by(scorer)
    scorer._read_model = read_model
    assert _found_by(scorer) == "torch"


def test_unload_during_the_switch_leaves_no_model(pc):
    scorer, answers = _scorer(), []
    started, _ = _slow_pytorch(scorer)
    pc.openvino.fail = "infer"
    request = _ask(scorer, answers)
    assert started.wait(10)
    scorer.unload()
    request.join()
    assert answers == ["torch"] and scorer.model is None and not scorer._loaded


def test_a_request_that_unload_overtakes_loads_nothing(pc):
    scorer = _scorer()
    transform = scorer.transform
    scorer.transform = lambda image: (transform(image), scorer.unload())[0]
    with pytest.raises(RuntimeError, match="unloaded"):
        scorer.get_saliency_mask(_photos(1)[0][0])
    assert scorer.model is None and len(pc.torch_models) == 1


@pytest.mark.parametrize("change", [
    lambda pc, _m: setattr(pc, "revision", "b" * 40),
    lambda pc, _m: pc.versions.update(openvino="2026.6.0"),
    lambda pc, m: m.setattr(torch, "__version__", "9.9.9"),
    lambda pc, m: m.setattr(saliency_openvino, "CONVERSION", 999),
], ids=["model revision", "openvino", "torch", "conversion settings"])
def test_an_outdated_copy_is_replaced(pc, monkeypatch, change):
    _scorer()
    [outdated] = _copies(pc)
    change(pc, monkeypatch)
    _scorer()
    [current] = _copies(pc)
    assert current != outdated and pc.openvino.steps.count("convert") == 2


def test_an_outdated_copy_of_another_size_goes_too(pc):
    pc.openvino.sides = (SIDE, 2 * SIDE)

    def convert(model, resolution):
        SaliencyScorer(device="cpu", model_name=model, resolution=resolution).load()

    convert("ZhengPeng7/BiRefNet", SIDE)
    [other_model] = _copies(pc)
    convert(SaliencyScorer.DEFAULT_MODEL, 2 * SIDE)
    pc.versions.update(openvino="2026.6.0")
    convert(SaliencyScorer.DEFAULT_MODEL, SIDE)
    assert pc.openvino.steps.count("convert") == 3
    current = saliency_openvino._folder(SaliencyScorer.DEFAULT_MODEL, SIDE).relative_to(pc.folder).as_posix()
    assert "2026.6.0" in current and _copies(pc) == sorted([other_model, current])


@pytest.mark.parametrize("moment", ["while saving", "just before the rename"])
def test_a_copy_that_another_process_finished_meanwhile_is_kept(pc, monkeypatch, caplog, moment):
    copy = saliency_openvino._folder(SaliencyScorer.DEFAULT_MODEL, SIDE)
    save, rename = pc.openvino.save_model, Path.rename

    def finish():
        if not copy.exists():
            copy.mkdir()
            (copy / MODEL_FILE).write_text("theirs")
            (copy / MODEL_FILE).with_suffix(".bin").write_bytes(b"theirs")

    if moment == "while saving":
        monkeypatch.setattr(pc.openvino, "save_model", lambda *args, **kwargs: (save(*args, **kwargs), finish()))
    else:
        monkeypatch.setattr(Path, "rename", lambda path, target: (finish(), rename(path, target))[1])
    assert _found_by(_scorer()) == "openvino"
    assert (copy / MODEL_FILE).read_text() == "theirs"
    assert (copy / MODEL_FILE).with_suffix(".bin").read_bytes() == b"theirs"
    assert len(_copies(pc)) == 1 and _warnings(caplog) == []


def _prepared(pc):
    """The folders of prepared models, each with what is in it."""
    return {folder: sorted(path.name for path in folder.iterdir()) for folder in pc.folder.glob("*/*/prepared-*")}


def _only_prepared(pc):
    [(folder, files)] = _prepared(pc).items()
    assert files == ["1234.blob", CHECKSUM_FILE]
    return folder


def test_the_model_is_prepared_once_and_then_read_from_disk(pc, caplog):
    assert _found_by(_scorer()) == "openvino" and pc.openvino.read == []
    folder = _only_prepared(pc)
    written = (folder / CHECKSUM_FILE).stat().st_mtime_ns
    assert _found_by(_scorer()) == _found_by(_scorer()) == "openvino"
    assert pc.openvino.read == [PREPARED] * 2
    assert _only_prepared(pc) == folder and (folder / CHECKSUM_FILE).stat().st_mtime_ns == written
    assert len(_copies(pc)) == 1 and _warnings(caplog) == []


def _flip(folder):
    (folder / "1234.blob").write_bytes(PREPARED[:-1] + b"L")


DAMAGE = {
    "changed": _flip,
    "cut off": lambda folder: (folder / "1234.blob").write_bytes(PREPARED[:5]),
    "missing": lambda folder: (folder / "1234.blob").unlink(),
    "without checksum": lambda folder: (folder / CHECKSUM_FILE).unlink(),
    "with half a checksum": lambda folder: (folder / CHECKSUM_FILE).write_text(
        (folder / CHECKSUM_FILE).read_text()[:20]),
    "with an unreadable checksum": lambda folder: (folder / CHECKSUM_FILE).write_bytes(b"\xff\xfe\x00"),
}


@pytest.mark.parametrize("damage", DAMAGE)
def test_a_damaged_prepared_model_is_never_run_but_prepared_again(pc, caplog, damage):
    _scorer()
    DAMAGE[damage](_only_prepared(pc))
    assert _found_by(_scorer()) == "openvino" and pc.openvino.read == []
    assert _found_by(_scorer()) == "openvino" and pc.openvino.read == [PREPARED]
    assert _only_prepared(pc) and len(_copies(pc)) == 1 and _warnings(caplog) == []


@pytest.mark.parametrize("change", [
    lambda pc, _m: pc.openvino.processor.update(FULL_DEVICE_NAME="Other CPU"),
    lambda pc, _m: pc.openvino.processor.update(OPTIMIZATION_CAPABILITIES=["FP32", "BF16"]),
    lambda pc, _m: pc.openvino.processor.update(RANGE_FOR_STREAMS=(1, 4)),
    lambda _pc, m: m.setitem(saliency_openvino.SETTINGS, "PERFORMANCE_HINT", "THROUGHPUT"),
    lambda _pc, m: m.setattr(saliency_openvino, "library_threads", lambda: 2),
], ids=["processor", "capabilities", "threads", "settings", "container limit"])
def test_a_model_prepared_for_something_else_is_replaced(pc, monkeypatch, change):
    _scorer()
    outdated = _only_prepared(pc)
    change(pc, monkeypatch)
    _scorer()
    assert _only_prepared(pc) != outdated and pc.openvino.read == []
    assert pc.openvino.steps.count("convert") == 1
    _scorer()
    assert pc.openvino.read == [PREPARED]


def test_what_openvino_wrote_after_refusing_a_prepared_model_is_not_kept(pc):
    """Nothing has checked that file, and it was written in place."""
    _scorer()
    pc.openvino.refuses = True
    assert _found_by(_scorer()) == "openvino" and _prepared(pc) == {}
    pc.openvino.refuses = False
    _scorer()
    assert _only_prepared(pc) and pc.openvino.read == []


def _no_room(pc, _monkeypatch):
    pc.free = PREPARED_NEEDS_FREE_BYTES - 1


def _read_only_folder(pc, monkeypatch):
    mkdir = Path.mkdir

    def refuse(path, *args, **kwargs):
        if path.name.startswith(UNFINISHED_PREFIX):
            raise PermissionError(13, "Permission denied", str(path))
        mkdir(path, *args, **kwargs)
    monkeypatch.setattr(Path, "mkdir", refuse)


def _disk_full(pc, _monkeypatch):
    pc.openvino.disk_full = True


def _cache_error(pc, monkeypatch):
    def fail(_blob):
        raise RuntimeError("filesystem error: cannot set permissions")
    monkeypatch.setattr(pc.openvino, "_cached", fail)


def _no_rename(_pc, monkeypatch):
    def refuse(path, target):
        raise PermissionError(13, "Access is denied", str(path))
    monkeypatch.setattr(Path, "rename", refuse)
    monkeypatch.setattr(saliency_openvino, "HELD_SECONDS", 0)


def _no_checksum(_pc, monkeypatch):
    write_text = Path.write_text

    def refuse(path, *args, **kwargs):
        if path.name == CHECKSUM_FILE:
            raise OSError(28, "No space left on device", str(path))
        return write_text(path, *args, **kwargs)
    monkeypatch.setattr(Path, "write_text", refuse)


@pytest.mark.parametrize("obstacle, compiled", [
    (_no_room, 1), (_read_only_folder, 1), (_disk_full, 1), (_cache_error, 2)])
def test_a_prepared_model_that_cannot_be_kept_costs_only_the_speed_up(
        pc, monkeypatch, caplog, obstacle, compiled):
    _scorer()
    _flip(_only_prepared(pc))  # so that it is prepared again, with the converted copy ready
    pc.openvino.steps.clear()
    obstacle(pc, monkeypatch)
    assert _found_by(_scorer()) == "openvino"
    assert pc.openvino.steps == ["compile"] * compiled + ["infer"]
    assert _prepared(pc) == {} and len(_copies(pc)) == 1 and pc.openvino.read == []
    assert _warnings(caplog) == []


@pytest.mark.parametrize("obstacle, says", [
    (_no_rename, "Access is denied"), (_no_checksum, "No space left on device")])
def test_a_prepared_model_that_cannot_be_finished_is_written_once_and_reported_once(
        pc, monkeypatch, caplog, obstacle, says):
    _scorer()
    _flip(_only_prepared(pc))  # so that it is prepared again, with the converted copy ready
    pc.openvino.steps.clear()
    pc.openvino.configs.clear()
    obstacle(pc, monkeypatch)
    assert [_found_by(_scorer()) for _ in range(3)] == ["openvino"] * 3
    assert pc.openvino.steps == ["compile", "infer"] * 3
    assert ["CACHE_DIR" in config for config in pc.openvino.configs] == [True, False, False]
    assert _prepared(pc) == {} and len(_copies(pc)) == 1
    [warning] = _warnings(caplog)
    assert says in warning and "The scan goes on" in warning


def test_a_new_file_that_is_in_use_for_a_moment_costs_nothing(pc, monkeypatch, caplog):
    rename, refused = Path.rename, []

    def held(path, target):
        if refused.count(target) < 3:
            refused.append(target)
            raise PermissionError(13, "The file is being used by another process", str(path))
        return rename(path, target)
    monkeypatch.setattr(Path, "rename", held)
    monkeypatch.setattr(saliency_openvino, "HELD_SECONDS", 10)
    assert _found_by(_scorer()) == "openvino"
    [copy] = pc.folder.glob("*/*")
    assert refused == [copy] * 3 + [_only_prepared(pc)] * 3 and pc.openvino.steps.count("convert") == 1
    assert _warnings(caplog) == []


@pytest.mark.parametrize("what", ["copy", "prepared"])
def test_a_folder_that_another_process_finishes_during_the_wait_is_used(pc, monkeypatch, caplog, what):
    _scorer()
    [copy] = pc.folder.glob("*/*")
    theirs = {"copy": copy, "prepared": _only_prepared(pc)}[what]
    rename, aside, refused = Path.rename, pc.folder / "aside", []
    rename(theirs, aside)

    def held(path, target):
        if target != theirs:
            return rename(path, target)
        refused.append(path)
        if len(refused) == (2 if what == "copy" else 1):  # the first new name of a copy is tried outside ``_rename``
            rename(aside, theirs)
        raise PermissionError(13, "The file is being used by another process", str(path))
    monkeypatch.setattr(Path, "rename", held)
    monkeypatch.setattr(saliency_openvino, "HELD_SECONDS", 0)
    assert _found_by(_scorer()) == "openvino"
    assert refused and theirs.exists() and not aside.exists() and _warnings(caplog) == []


def test_the_rest_of_a_copy_that_cannot_be_deleted_is_not_taken_for_a_new_one(pc, monkeypatch, caplog):
    """Windows deletes no file that another process has mapped."""
    _scorer()
    [copy] = pc.folder.glob("*/*")
    older = copy.with_name(copy.name.replace("openvino2026.5.1", "openvino2026.4.0"))
    shutil.copytree(copy, older)
    (copy / MODEL_FILE).unlink()
    rmtree = shutil.rmtree
    monkeypatch.setattr(saliency_openvino.shutil, "rmtree",
                        lambda path, **kwargs: None if path == copy else rmtree(path, **kwargs))
    monkeypatch.setattr(saliency_openvino, "HELD_SECONDS", 0)
    assert _found_by(_scorer()) == "torch"
    assert (older / MODEL_FILE).is_file(), "nothing replaced it"
    [warning] = _warnings(caplog)
    assert copy.name in warning and MODEL_FILE not in warning


def test_the_rest_of_a_prepared_model_that_appears_meanwhile_is_reported(pc, monkeypatch, caplog):
    _scorer()
    theirs = _only_prepared(pc)
    aside = pc.folder / "aside"
    theirs.rename(aside)
    (aside / CHECKSUM_FILE).unlink()
    pc.openvino.on_compile = lambda: aside.rename(theirs) if aside.exists() else None
    monkeypatch.setattr(saliency_openvino, "HELD_SECONDS", 0)
    assert _found_by(_scorer()) == "openvino"
    [warning] = _warnings(caplog)
    assert "Could not keep the subject model" in warning


def test_an_undamaged_prepared_model_that_openvino_cannot_read_costs_only_the_speed_up(pc, monkeypatch, caplog):
    _scorer()
    _only_prepared(pc)
    pc.openvino.steps.clear()
    pc.openvino.configs.clear()
    _cache_error(pc, monkeypatch)
    scorer = _scorer()
    assert ["CACHE_DIR" in config for config in pc.openvino.configs] == [True, False]
    assert _found_by(scorer) == "openvino"
    assert None not in [score["subject_prominence"] for score in scorer.score_batch(*_photos(3))]
    assert pc.openvino.steps == ["compile"] * 2 + ["infer"] * 4 and _warnings(caplog) == []


def test_with_too_little_room_no_prepared_model_is_written(pc):
    pc.free = PREPARED_NEEDS_FREE_BYTES - 1
    _scorer()
    assert "CACHE_DIR" not in pc.openvino.configs[0]


def test_a_model_that_another_process_prepared_meanwhile_is_kept(pc, caplog):
    _scorer()
    theirs = _only_prepared(pc)
    aside = theirs.with_name("aside")
    theirs.rename(aside)
    pc.openvino.on_compile = lambda: aside.rename(theirs) if aside.exists() else None
    written = (aside / CHECKSUM_FILE).stat().st_mtime_ns
    assert _found_by(_scorer()) == "openvino"
    assert _only_prepared(pc) == theirs and (theirs / CHECKSUM_FILE).stat().st_mtime_ns == written
    assert len(_copies(pc)) == 1 and _warnings(caplog) == []


def test_a_damaged_prepared_model_in_use_is_left_alone(pc, monkeypatch, caplog):
    """Windows deletes no file that another process has mapped."""
    _scorer()
    folder = _only_prepared(pc)
    _flip(folder)
    rmtree = saliency_openvino.shutil.rmtree
    monkeypatch.setattr(saliency_openvino.shutil, "rmtree",
                        lambda path, **kwargs: None if path == folder else rmtree(path, **kwargs))
    assert _found_by(_scorer()) == "openvino" and pc.openvino.read == []
    assert "CACHE_DIR" not in pc.openvino.configs[-1], "it would be written only to be thrown away"
    assert _warnings(caplog) == []


def test_a_killed_preparation_is_removed_later(pc):
    """Its file is still read-only, which Windows does not delete."""
    _scorer()
    [copy] = pc.folder.glob("*/*")
    abandoned = copy.with_name(f"{UNFINISHED_PREFIX}abandoned")
    abandoned.mkdir()
    (abandoned / "1234.blob").write_bytes(PREPARED)
    (abandoned / "1234.blob").chmod(stat.S_IREAD)
    _age(abandoned)
    _scorer()
    assert not abandoned.exists()


def _link_file(monkeypatch, link, target):
    """Windows makes a symbolic link only with special rights. A hard link shares the target's mode too."""
    if os.name == "nt":
        is_symlink = Path.is_symlink
        os.link(target, link)
        monkeypatch.setattr(Path, "is_symlink", lambda path: path == link or is_symlink(path))
    else:
        link.symlink_to(target)


def test_a_file_behind_a_link_stays_read_only(pc, monkeypatch, tmp_path):
    _scorer()
    [copy] = pc.folder.glob("*/*")
    abandoned = copy.with_name(f"{UNFINISHED_PREFIX}abandoned")
    abandoned.mkdir()
    theirs = tmp_path / "theirs.blob"
    theirs.write_bytes(b"not Facet's")
    theirs.chmod(stat.S_IREAD)
    _link_file(monkeypatch, abandoned / "1234.blob", theirs)
    _age(abandoned)
    _scorer()
    assert theirs.read_bytes() == b"not Facet's" and not theirs.stat().st_mode & stat.S_IWUSR


def test_an_outdated_copy_goes_with_its_prepared_model(pc):
    _scorer()
    outdated = _only_prepared(pc)
    pc.revision = "b" * 40
    _scorer()
    assert not outdated.parent.exists() and _only_prepared(pc)


def test_nothing_behind_a_linked_prepared_folder_is_deleted(pc, tmp_path):
    _scorer()
    prepared = _only_prepared(pc)
    keepsake = _keepsake(tmp_path / "mine")
    link_folder(prepared.with_name("prepared-old"), keepsake.parent)
    _flip(prepared)
    assert _found_by(_scorer()) == "openvino" and pc.openvino.read == []
    assert keepsake.is_file()


def test_a_copy_for_another_resolution_is_kept(pc):
    other = saliency_openvino._folder(SaliencyScorer.DEFAULT_MODEL, SIDE * 2)
    other.mkdir(parents=True)
    _scorer()
    assert other.is_dir()


def test_what_a_killed_conversion_left_is_not_used_and_later_removed(pc):
    _scorer()
    [copy] = pc.folder.glob("*/*")
    abandoned, recent = (copy.with_name(f"{UNFINISHED_PREFIX}{name}") for name in ("abandoned", "recent"))
    copy.rename(abandoned)
    recent.mkdir()
    _age(abandoned)

    _scorer()

    assert pc.openvino.steps.count("convert") == 2
    assert copy.is_dir() and not abandoned.exists()
    assert recent.is_dir(), "another process may still be writing it"


def test_loading_a_finished_copy_removes_only_what_a_killed_conversion_left(pc):
    _scorer()
    [copy] = pc.folder.glob("*/*")
    abandoned, recent, other = (copy.with_name(name) for name in (
        f"{UNFINISHED_PREFIX}abandoned", f"{UNFINISHED_PREFIX}recent", "copy-for-another-version"))
    for folder in (abandoned, recent, other):
        folder.mkdir()
        (folder / MODEL_FILE).write_text("model")
    _age(abandoned, other, copy)

    assert _found_by(_scorer()) == "openvino"

    assert pc.openvino.steps.count("convert") == 1
    assert sorted(copy.parent.iterdir()) == sorted([copy, recent, other])


@pytest.mark.parametrize("name", [
    r"D:\hub\snapshots\abc", "D:/hub/snapshots/abc", "/srv/hub/snapshots/abc", r"\\nas\hub\snapshots\abc",
    "../../precious", r"..\..\precious", "..", "models:birefnet"])
def test_any_model_name_stays_in_facets_own_folder(pc, name):
    copy = saliency_openvino._folder(name, SIDE)
    assert copy.resolve().parent.parent == pc.folder.resolve()
    assert not set(copy.relative_to(pc.folder).as_posix()) & set("\\:")


def _keepsake(folder):
    folder.mkdir(parents=True)
    keepsake = folder / MODEL_FILE  # the one file Facet deletes by name
    keepsake.write_text("not Facet's")
    return keepsake


def test_a_model_given_as_a_path_deletes_nothing_beside_it(pc, tmp_path):
    name = str(tmp_path / "mine" / "snapshots" / "birefnet")
    keepsake = _keepsake(Path(f"{name}-{SIDE}") / "photos")
    scorer = SaliencyScorer(device="cpu", model_name=name, resolution=SIDE)
    scorer.load()
    assert _found_by(scorer) == "openvino" and len(_copies(pc)) == 1
    assert keepsake.is_file()


def test_nothing_behind_a_link_is_deleted(pc, tmp_path, caplog):
    keepsake = _keepsake(tmp_path / "mine")
    link_folder(pc.folder / f"ZhengPeng7--BiRefNet_dynamic-{SIDE}" / "old", keepsake.parent)
    assert _found_by(_scorer()) == "openvino"
    assert keepsake.is_file()
    assert "leads outside" in _warnings(caplog)[0]


def test_a_model_folder_that_leads_elsewhere_is_not_used(pc, tmp_path, caplog):
    keepsake = _keepsake(tmp_path / "mine" / "photos")
    link_folder(pc.folder / f"ZhengPeng7--BiRefNet_dynamic-{SIDE}", tmp_path / "mine")
    assert _found_by(_scorer()) == "torch"
    assert keepsake.is_file() and [path.name for path in (tmp_path / "mine").iterdir()] == ["photos"]
    assert "leads outside" in _warnings(caplog)[0]


def _keep_in_use(monkeypatch, folder):
    """Let another process hold the files in ``folder``, as Windows refuses to delete them then."""
    unlink = Path.unlink

    def in_use(path, missing_ok=False):
        if path.parent == folder:
            raise PermissionError(13, "The process cannot access the file", str(path))
        unlink(path, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", in_use)


def test_a_leftover_in_use_is_not_reported_at_every_load(pc, monkeypatch, caplog):
    """A scan on a PC with little memory loads the model again for every few photos."""
    _scorer()
    [copy] = pc.folder.glob("*/*")
    abandoned = copy.with_name(f"{UNFINISHED_PREFIX}abandoned")
    abandoned.mkdir()
    _age(abandoned)
    _keep_in_use(monkeypatch, abandoned)
    caplog.set_level(logging.DEBUG, logger="facet.saliency")

    assert [_found_by(_scorer()) for _ in range(2)] == ["openvino"] * 2

    assert abandoned.is_dir() and _warnings(caplog) == []
    levels = [r.levelno for r in caplog.records if abandoned.name in r.getMessage()]
    assert levels == [logging.DEBUG] * 2, "it was tried both times, and facet.py prints INFO"


def test_an_old_copy_in_use_does_not_cost_the_new_one(pc, monkeypatch, caplog):
    _scorer()
    [outdated] = pc.folder.glob("*/*")
    _keep_in_use(monkeypatch, outdated)
    pc.revision = "b" * 40
    assert _found_by(_scorer()) == "openvino"
    [warning] = _warnings(caplog)
    assert outdated.name in warning
    assert _found_by(_scorer()) == "openvino" and pc.openvino.steps.count("convert") == 2


def test_an_old_copy_that_another_process_deletes_first_is_no_error(pc, monkeypatch, caplog):
    iterdir = Path.iterdir
    gone = f"{UNFINISHED_PREFIX}gone"
    monkeypatch.setattr(Path, "iterdir", lambda path: [
        *([path / gone] if path.parent == pc.folder else []), *iterdir(path)])
    assert _found_by(_scorer()) == "openvino"
    assert len(_copies(pc)) == 1 and _warnings(caplog) == []


@pytest.mark.parametrize("left", [[], [Path(MODEL_FILE).with_suffix(".bin").name]], ids=["nothing", "weights"])
def test_a_copy_without_its_model_file_is_converted_again(pc, left):
    """Linux renames onto an empty folder; Windows, and Linux with a file in it, refuse."""
    _scorer()
    [copy] = pc.folder.glob("*/*")
    for file in list(copy.iterdir()):
        if file.is_dir():
            shutil.rmtree(file)
        elif file.name not in left:
            file.unlink()
    assert _found_by(_scorer()) == "openvino"
    assert pc.openvino.steps.count("convert") == 2 and len(_copies(pc)) == 1


def test_two_threads_take_turns(pc):
    """The viewer computes overlays from several threads, and OpenVINO refuses a request that is running."""
    scorer, answers = _scorer(), []
    pc.openvino.pause = 0.05
    threads = [_ask(scorer, answers) for _ in range(4)]
    for thread in threads:
        thread.join()
    assert answers == ["openvino"] * 4


def test_unload_releases_the_converted_model(pc):
    scorer = _scorer()
    converted = weakref.ref(scorer._openvino)
    scorer.unload()
    assert converted() is None


def test_doctor_names_what_finds_the_subject(pc, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    diagnostics._report_openvino()
    del pc.versions["openvino"]
    diagnostics._report_openvino()
    monkeypatch.setattr(saliency_openvino, "sys", types.SimpleNamespace(platform="darwin"))
    diagnostics._report_openvino()
    works, missing = [r.getMessage() for r in caplog.records]
    assert "[OK]" in works and "[!!]" in missing and saliency_openvino.INSTALL_COMMAND in missing


def test_doctor_tries_to_load_openvino(pc, monkeypatch, caplog):
    """An installed package whose library does not load is what a scan would fall back from."""
    monkeypatch.setitem(sys.modules, "openvino", None)
    diagnostics._report_openvino()
    [warning] = _warnings(caplog)
    assert "[!!]" in warning and "cannot be loaded" in warning and "import of openvino" in warning


# --- the conversion itself, on a model with BiRefNet's last decoder layers ---

class SimpleConvs(nn.Module):
    def __init__(self):
        super().__init__()
        self.conv1 = nn.Conv2d(3, 4, 3, 1, 1)
        self.conv_out = nn.Conv2d(4, 2, 3, 1, 1)

    def forward(self, x):
        return self.conv_out(self.conv1(x))


class _Decoder(nn.Module):
    def __init__(self):
        super().__init__()
        self.decoder_block1 = nn.Conv2d(3, 6, 3, 2, 1)
        self.ipt_blk1 = SimpleConvs()
        self.conv_out1 = nn.Sequential(nn.Conv2d(8, 1, 1))

    def forward(self, x):
        features = nn.functional.interpolate(self.decoder_block1(x), size=x.shape[2:], mode="bilinear",
                                             align_corners=True)
        return [self.conv_out1(torch.cat((features, self.ipt_blk1(x)), 1))]


class _SmallBiRefNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.decoder = _Decoder()

    def forward(self, x):
        return self.decoder(x)


def test_folding_the_last_layer_keeps_the_result():
    torch.manual_seed(0)
    model, image = _SmallBiRefNet().eval(), torch.rand(1, 3, SIDE, SIDE)
    with torch.no_grad():
        before = model(image)[-1]
        saliency_openvino.fold_last_layer(model.decoder)
        after = model(image)[-1]
    assert model.decoder.decoder_block1[-1].out_channels == 1
    assert torch.allclose(before, after, atol=1e-5)


def test_the_converted_model_gives_the_same_map(tmp_path, monkeypatch):
    openvino = pytest.importorskip("openvino")
    monkeypatch.setattr(saliency_openvino, "pretrained_model_path", lambda _name: tmp_path)
    _without_torch_jit(monkeypatch)
    torch.manual_seed(0)
    model, image = _SmallBiRefNet().eval().half().float(), torch.rand(1, 3, SIDE, SIDE)
    with torch.no_grad():
        expected = model(image)[-1].sigmoid().numpy()
    copy = tmp_path / "Noël 写真" / "copy"  # a Windows user name can put any letter in the path
    saliency_openvino._convert(lambda: model, SIDE, copy)
    found = saliency_openvino.ConvertedBiRefNet(copy)(image.numpy())
    assert np.abs(found - expected).max() < 1e-3
    assert openvino.Core().read_model(str(copy / MODEL_FILE)).input().partial_shape.is_static

    [blob] = copy.glob("prepared-*/*.blob")
    hits, compile_model = [], openvino.Core.compile_model

    def spy(*args):
        compiled = compile_model(*args)
        hits.append(compiled.get_property("LOADED_FROM_CACHE"))
        return compiled

    monkeypatch.setattr(openvino.Core, "compile_model", spy)
    assert np.array_equal(saliency_openvino.ConvertedBiRefNet(copy)(image.numpy()), found)
    blob.write_bytes(blob.read_bytes()[:-1] + b"?")
    assert np.array_equal(saliency_openvino.ConvertedBiRefNet(copy)(image.numpy()), found)
    assert np.array_equal(saliency_openvino.ConvertedBiRefNet(copy)(image.numpy()), found)
    assert hits == [True, False, True]
