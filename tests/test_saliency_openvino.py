"""BiRefNet on OpenVINO: when it is used, what is kept of the conversion, and PyTorch taking over."""

import io
import logging
import os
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

import diagnostics  # noqa: E402
from api import model_cache  # noqa: E402
from api.routers import saliency  # noqa: E402
from models import saliency_openvino  # noqa: E402
from models.saliency_openvino import MODEL_FILE, UNFINISHED_KEPT_SECONDS, UNFINISHED_PREFIX  # noqa: E402
from models.saliency_scorer import SaliencyScorer  # noqa: E402
from tests.conftest import wait_until  # noqa: E402

SIDE = 32
#: What PyTorch 2.16 removed from torch.jit, as far as a conversion could want it.
GONE_FROM_TORCH_JIT = ("trace", "trace_module", "script", "freeze", "load", "save")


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
        self.steps, self.configs = [], []
        self.busy, self.pause = threading.Lock(), 0
        self.on_compile = lambda: None

    def _step(self, name):
        self.steps.append(name)
        if self.fail == name:
            raise self.error or RuntimeError(f"injected {name} error")

    def convert_model(self, model, input):
        assert input == [1, 3, SIDE, SIDE] and isinstance(model, torch.export.ExportedProgram)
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
        return types.SimpleNamespace(create_infer_request=lambda: types.SimpleNamespace(infer=self.infer))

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
                      ["convert", "save", "compile"]),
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
    monkeypatch.setattr(SaliencyScorer, "DEFAULT_RESOLUTION", SIDE)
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


def test_a_copy_for_another_resolution_is_kept(pc):
    other = pc.folder / f"ZhengPeng7--BiRefNet_dynamic-{SIDE * 2}" / "copy"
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


def _link(link, target):
    """A junction on Windows, where a symbolic link needs special rights."""
    link.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def test_nothing_behind_a_link_is_deleted(pc, tmp_path, caplog):
    keepsake = _keepsake(tmp_path / "mine")
    _link(pc.folder / f"ZhengPeng7--BiRefNet_dynamic-{SIDE}" / "old", keepsake.parent)
    assert _found_by(_scorer()) == "openvino"
    assert keepsake.is_file()
    assert "leads outside" in _warnings(caplog)[0]


def test_a_model_folder_that_leads_elsewhere_is_not_used(pc, tmp_path, caplog):
    keepsake = _keepsake(tmp_path / "mine" / "photos")
    _link(pc.folder / f"ZhengPeng7--BiRefNet_dynamic-{SIDE}", tmp_path / "mine")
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
        if file.name not in left:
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
        saliency_openvino._fold_last_layer(model.decoder)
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
