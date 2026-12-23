"""Which models of the viewer may load and compute at the same time (``api.model_cache``).

While transformers builds a model it changes settings of the whole process. So one model loads at
a time, and nothing computes while one is built. The models are fakes, except in the last test.
"""

import contextlib
import logging
import sys
import threading
import time
from types import SimpleNamespace
from unittest import mock

import numpy as np
import pytest

from api import model_cache
from api.model_cache import AcceleratorBusy
from api.routers import search
from models.caption_translator import CaptionTranslator
from tests.conftest import wait_until


class _Task:
    """``job`` on its own thread, so that a deadlock fails a test instead of hanging it."""

    def __init__(self, job):
        self.answer = self.error = None
        self._job = job
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        try:
            self.answer = self._job()
        except Exception as ex:
            self.error = ex

    def ends(self, seconds=10):
        self._thread.join(seconds)
        return not self._thread.is_alive()


@contextlib.contextmanager
def _elsewhere(context):
    """``context``, entered by another thread."""
    inside, leave = threading.Event(), threading.Event()

    def hold():
        with context:
            inside.set()
            leave.wait(20)

    task = _Task(hold)
    assert inside.wait(5)
    try:
        yield
    finally:
        leave.set()
        assert task.ends()
        assert task.error is None


@pytest.fixture
def computing(monkeypatch):
    fresh = model_cache._Computing()
    monkeypatch.setattr(model_cache, "_computing", fresh)
    # The fakes do not come from transformers, whose import takes seconds.
    monkeypatch.setattr(model_cache, "_announce_builds", lambda: True)
    return fresh


def _enter(context, then=lambda: None):
    with context:
        then()


def _builds(computing):
    """What a model does for a moment while transformers loads it."""
    return lambda: _enter(computing.build(model_cache._load_deadline))


def test_nothing_computes_while_a_model_is_built(computing):
    with _elsewhere(computing.build()):
        run = _Task(lambda: _enter(model_cache.model_run()))
        with model_cache.vlm_run(SimpleNamespace(backend=object())):
            pass  # A remote vision model computes elsewhere.
        assert not run.ends(0.2)
    assert run.ends()


def test_a_search_goes_before_a_build_that_waits_for_a_caption(computing):
    with _elsewhere(model_cache.model_run()):
        build = _Task(_builds(computing))
        wait_until(lambda: computing._build_due)
        assert _Task(lambda: _enter(model_cache.model_run())).ends(5)
        assert not build.ends(0.1)
    assert build.ends()
    assert build.error is None


def test_a_build_that_waited_long_goes_first(computing):
    computing.PATIENCE_SECONDS = 0
    order = []
    with _elsewhere(model_cache.model_run()):
        build = _Task(lambda: _enter(computing.build(), lambda: order.append("build")))
        wait_until(lambda: computing._build_due)
        run = _Task(lambda: _enter(model_cache.model_run(), lambda: order.append("run")))
        assert not run.ends(0.2)
    assert build.ends() and run.ends()
    assert order == ["build", "run"]


def test_whoever_may_not_wait_is_told_at_once_and_blocks_nobody(computing):
    with _elsewhere(model_cache.model_run()):
        with pytest.raises(AcceleratorBusy), computing.build(0):
            pytest.fail("built beside a model that computes")
        assert computing._build_due is None
    with _elsewhere(model_cache.model_load()):
        with pytest.raises(AcceleratorBusy), model_cache.model_load(0):
            pytest.fail("loaded beside another load")
    with model_cache.model_load(0), computing.build(0), computing.build(0):  # A model builds its parts.
        pass
    assert _Task(lambda: _enter(model_cache.model_run())).ends(5)


def test_a_build_that_gives_up_wakes_the_runs_it_held_back(computing):
    computing.PATIENCE_SECONDS = 0
    with _elsewhere(model_cache.model_run()):
        build = _Task(lambda: _enter(computing.build(time.monotonic() + 1)))
        wait_until(lambda: computing._build_due)
        run = _Task(lambda: _enter(model_cache.model_run()))
        assert not run.ends(0.2)
        assert run.ends(5)
        assert build.ends(5)
    assert isinstance(build.error, AcceleratorBusy)


def test_a_failed_run_and_a_failed_build_block_nobody(computing):
    def fail():
        raise MemoryError

    with pytest.raises(MemoryError):
        _enter(model_cache.model_run(), fail)
    with pytest.raises(MemoryError):
        _enter(model_cache.model_load(), lambda: _enter(computing.build(), fail))
    assert (computing._running, computing._builder) == (set(), None)
    assert _Task(lambda: _enter(model_cache.model_load(), _builds(computing))).ends(5)
    assert _Task(lambda: _enter(model_cache.model_run())).ends(5)


def test_a_model_that_computes_cannot_wait_for_itself(computing):
    def job():
        with model_cache.model_run(), computing.build():
            pass

    task = _Task(job)
    assert task.ends(5)
    assert isinstance(task.error, RuntimeError)


def _fake_models(monkeypatch, load):
    """Every model of the viewer, none of them loaded; ``load`` is what each does to load."""
    def model(*_args, **_kwargs):
        return SimpleNamespace(device="cuda", backend=None, load=load, unload=lambda: None, target_lang="fr",
                               get_saliency_soft=lambda _pil: np.zeros((8, 8), dtype=np.float32))

    def build(_config, device):
        load()
        return {"backend": "open_clip", "model": object(), "model_name": "m", "device": device}

    for name in ("_saliency_scorer", "_vlm_tagger", "_caption_translator"):
        monkeypatch.setattr(model_cache, name, None)
    monkeypatch.setattr(search, "_text_encoder", None)
    monkeypatch.setattr(search, "_card_full_until", None)
    monkeypatch.setattr(search, "_resolve_clip_config", lambda: {"backend": "transformers"})
    monkeypatch.setattr(search, "_build_text_encoder", build)
    monkeypatch.setattr("utils.device.get_device", lambda: "cuda")
    monkeypatch.setattr("models.tagger.encode_text_prompts", lambda *_args: mock.MagicMock())
    monkeypatch.setattr("models.saliency_scorer.SaliencyScorer", model)
    monkeypatch.setattr("models.vlm_tagger.VLMTagger", model)
    monkeypatch.setattr("models.vlm_backend.create_vlm_backend", lambda _config: None)
    monkeypatch.setattr("models.caption_translator.CaptionTranslator", model)
    return [lambda: search._encode_texts(["beach"]), model_cache.get_or_load_saliency_scorer,
            lambda: model_cache.get_or_load_vlm_tagger({}), lambda: model_cache.get_or_load_caption_translator("fr")]


def test_every_model_of_the_viewer_loads_alone(computing, monkeypatch):
    loading, overlaps, loads = [], [], []

    def load():
        loading.append(1)
        time.sleep(0.05)
        overlaps.append(len(loading))
        loading.pop()
        loads.append(1)

    tasks = [_Task(job) for job in _fake_models(monkeypatch, load)]
    assert all(task.ends() for task in tasks)
    assert [task.error for task in tasks] == [None] * 4
    assert overlaps == [1] * 4


def test_a_caption_two_loads_a_search_and_a_release_end_together(computing, monkeypatch):
    """The mask model waits for the caption, the vision model for the mask model; the rest goes on."""
    cold_search, mask, vision, _ = _fake_models(monkeypatch, _builds(computing))
    cold_search()
    with _elsewhere(model_cache.model_run()):
        first = _Task(mask)
        wait_until(lambda: computing._build_due)
        second = _Task(vision)
        assert _Task(cold_search).ends(5)
        assert _Task(model_cache.release_idle_models).ends(5)
        again = _Task(cold_search)  # The release dropped its encoder.
        assert not first.ends(0.1) and not second.ends(0.1) and not again.ends(0.1)
        assert _Task(model_cache.release_idle_models).ends(5)
    for task in (first, second, again):
        assert task.ends()
        assert task.error is None


@pytest.mark.parametrize("device", ["cuda", "mps"])
def test_a_first_search_waits_for_another_load_but_only_so_long_on_a_mac(computing, monkeypatch, device):
    cold_search = _fake_models(monkeypatch, lambda: None)[0]
    monkeypatch.setattr("utils.device.get_device", lambda: device)
    monkeypatch.setattr(search, "_MPS_WAIT_SECONDS", 0.05)
    with _elsewhere(model_cache.model_load()):
        task = _Task(cold_search)
        assert task.ends(0.5) is (device == "mps")
    assert task.ends()
    assert isinstance(task.error, AcceleratorBusy) if device == "mps" else task.error is None


def test_everything_a_first_search_waits_for_on_a_mac_shares_one_limit(computing, monkeypatch):
    cold_search = _fake_models(monkeypatch, _builds(computing))[0]
    monkeypatch.setattr("utils.device.get_device", lambda: "mps")
    monkeypatch.setattr(search, "_MPS_WAIT_SECONDS", 1)
    with _elsewhere(model_cache.model_run()):
        with _elsewhere(model_cache.accelerator_lock("mps")):
            task = _Task(cold_search)
            assert not task.ends(0.7)
        assert task.ends(0.8)
    assert isinstance(task.error, AcceleratorBusy)


def test_a_translation_computes_and_keeps_its_model_when_the_language_changes(computing, monkeypatch):
    french = CaptionTranslator("fr")
    french._model = french._tokenizer = object()
    seen = []

    def translate(text):
        monkeypatch.setattr("models.caption_translator.CaptionTranslator",
                            lambda lang: SimpleNamespace(target_lang=lang, load=lambda: None))
        other = _Task(lambda: model_cache.get_or_load_caption_translator("de"))
        seen.extend([other.ends(5), threading.get_ident() in computing._running, french._model is not None])
        return text.upper()

    monkeypatch.setattr(french, "translate", translate)
    monkeypatch.setattr(model_cache, "_caption_translator", french)
    assert model_cache.translate_text("a boat", "fr") == "A BOAT"
    assert seen == [True] * 3
    assert model_cache._caption_translator.target_lang == "de"


# --- transformers --------------------------------------------------------------------------


def _library(monkeypatch, **names):
    """A stand-in for transformers whose models have ``names``."""
    model = type("PreTrainedModel", (), names)
    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(PreTrainedModel=model))
    monkeypatch.setattr(model_cache, "_builds_announced", False)
    return model


def _being_built():
    return model_cache._computing._builder == threading.get_ident()


def test_transformers_builds_inside_the_window_and_reads_the_weights_outside(monkeypatch):
    own = contextlib.nullcontext()
    model = _library(monkeypatch, get_init_context=classmethod(lambda _cls, _dtype: [own]))
    for _ in range(2):
        with model_cache.model_load():
            window, *rest = model.get_init_context("fp16")
            assert rest == [own]
            assert not _being_built()
            with window:
                assert _being_built()
            assert not _being_built()


def test_a_transformers_that_does_not_tell_has_the_whole_load_to_itself(monkeypatch, caplog):
    _library(monkeypatch)
    with caplog.at_level(logging.WARNING), model_cache.model_load():
        assert _being_built()
    assert not _being_built()
    assert "does not tell when it builds" in caplog.text


def test_two_overlapping_loads_leave_the_process_and_both_models_right(tmp_path, monkeypatch):
    """The only test with the real transformers. CI has no torch: run it locally on every transformers bump."""
    torch = pytest.importorskip("torch")
    transformers = pytest.importorskip("transformers")
    real = transformers.PreTrainedModel
    monkeypatch.setattr(real, "get_init_context", real.__dict__["get_init_context"])  # Put back afterwards.
    monkeypatch.setattr(model_cache, "_builds_announced", False)
    first_in, second_in, first_out = (threading.Event() for _ in range(3))
    built_in_window = []

    class Tiny(transformers.PreTrainedModel):
        config_class = transformers.PreTrainedConfig
        _tied_weights_keys = {"head.weight": "body.weight"}

        def __init__(self, config):
            super().__init__(config)
            self.body = torch.nn.Linear(4, 4, bias=False)
            self.head = torch.nn.Linear(4, 4, bias=False)
            self.scale = torch.ones(1).dtype
            self.post_init()
            if threading.current_thread() is not threading.main_thread():
                built_in_window.append(_being_built())
                if first_in.is_set():
                    second_in.set()
                    first_out.wait(2)
                else:
                    first_in.set()
                    second_in.wait(2)  # In vain when the second one waits for its turn.

    Tiny(transformers.PreTrainedConfig(tie_word_embeddings=True)).save_pretrained(tmp_path)

    def loader(dtype):
        def model(*_args, **_kwargs):
            fake = SimpleNamespace(device="cpu", backend=None)
            fake.load = lambda: setattr(fake, "model", Tiny.from_pretrained(tmp_path, dtype=dtype))
            return fake
        return model

    monkeypatch.setattr("models.vlm_backend.create_vlm_backend", lambda _config: None)
    monkeypatch.setattr("models.vlm_tagger.VLMTagger", loader(torch.bfloat16))
    monkeypatch.setattr("models.saliency_scorer.SaliencyScorer", loader(torch.float16))
    monkeypatch.setattr(model_cache, "_vlm_tagger", None)
    monkeypatch.setattr(model_cache, "_saliency_scorer", None)

    def settings():
        return torch.get_default_dtype(), torch.linspace, transformers.PreTrainedModel.tie_weights

    before = settings()
    try:
        first = _Task(lambda: model_cache.get_or_load_vlm_tagger({}))
        assert first_in.wait(20)
        second = _Task(model_cache.get_or_load_saliency_scorer)
        assert first.ends(20)
        first_out.set()
        assert second.ends(20)
        assert (first.error, second.error) == (None, None)
        assert settings() == before
        for task, dtype in ((first, torch.bfloat16), (second, torch.float16)):
            tiny = task.answer.model
            assert tiny.body.weight.dtype == tiny.scale == dtype
            assert tiny.head.weight is tiny.body.weight
        assert built_in_window == [True, True]
        assert model_cache._builds_announced  # Otherwise the whole load has the process to itself.
    finally:
        torch.set_default_dtype(before[0])
        torch.linspace, transformers.PreTrainedModel.tie_weights = before[1:]
