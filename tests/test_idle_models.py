"""The viewer gives a model back once nobody has used it for a while.

``api.model_cache.IdleModel`` counts who loads or runs each model. The models are fakes:
what matters is when each one is dropped, not what it computes.
"""

import contextlib
import gc
import io
import logging
import threading
import time
import weakref
from types import SimpleNamespace
from unittest import mock

import numpy as np
import pytest
from PIL import Image

from api import model_cache
from api.routers import saliency, search

MINUTE = 60


@pytest.fixture
def clock(monkeypatch):
    """A clock for the holders: ``clock.now`` is the time they read."""
    fake = SimpleNamespace(now=1000.0)
    monkeypatch.setattr(model_cache, "time", SimpleNamespace(monotonic=lambda: fake.now))
    return fake


@pytest.fixture
def cleared(monkeypatch):
    """The devices whose cached memory was given back."""
    devices = []
    monkeypatch.setattr("utils.device.clear_device_cache", devices.append)
    return devices


@pytest.fixture
def registry(monkeypatch):
    """An empty registry, so a fake model never outlives its test."""
    monkeypatch.setattr(model_cache, "_idle_models", [])
    return model_cache._idle_models


class _Slot:
    """A module's cached model, as the holder sees it."""

    def __init__(self, device="cuda"):
        self.device = device
        self.drops = 0

    def drop(self):
        self.device = None
        self.drops += 1

    def holder(self):
        return model_cache.IdleModel("fake", lambda: self.device, self.drop)


def _config(minutes):
    return mock.patch("api.config._FULL_CONFIG", {"performance": {"viewer_model_idle_minutes": minutes}})


def test_a_model_is_released_only_after_the_idle_time(clock, cleared):
    slot = _Slot()
    holder = slot.holder()
    with holder.use():
        clock.now += 5
    clock.now += 30 * MINUTE - 1
    assert holder.release(30 * MINUTE) is False
    clock.now += 1
    assert holder.release(30 * MINUTE) is True
    assert slot.drops == 1
    assert cleared == ["cuda"]


def test_memory_freed_in_the_process_goes_back_to_the_system_after_the_drop(cleared, monkeypatch):
    slot = _Slot("cpu")
    drops_when_trimmed = []
    monkeypatch.setattr("utils.system_memory.release_freed_heap",
                        lambda: drops_when_trimmed.append(slot.drops))
    assert slot.holder().release() is True
    assert drops_when_trimmed == [1]


def test_a_use_starts_the_idle_time_again(clock, cleared):
    slot = _Slot()
    holder = slot.holder()
    with holder.use():
        pass
    clock.now += 29 * MINUTE
    with holder.use():
        pass
    clock.now += 29 * MINUTE
    assert holder.release(30 * MINUTE) is False
    assert slot.drops == 0


def test_a_model_in_use_is_never_released(clock, cleared):
    slot = _Slot()
    holder = slot.holder()
    with holder.use(), holder.use():
        clock.now += 1000 * MINUTE
        assert holder.release() is False
    assert slot.drops == 0
    with pytest.raises(RuntimeError), holder.use():
        raise RuntimeError("inference failed")
    assert holder.release() is True


def test_nothing_loaded_is_nothing_to_release(cleared):
    slot = _Slot(device=None)
    assert slot.holder().release() is False
    assert slot.drops == 0
    assert cleared == []


def test_a_mac_busy_with_another_model_is_skipped_at_once(cleared):
    slot = _Slot("mps")
    started = time.monotonic()
    with model_cache.accelerator_lock("mps"):
        assert slot.holder().release() is False
    assert time.monotonic() - started < 1
    assert slot.drops == 0


def test_a_mac_drops_the_model_and_its_memory_under_the_shared_lock(monkeypatch):
    held = []
    slot = _Slot("mps")
    holder = model_cache.IdleModel(
        "fake", lambda: slot.device, lambda: held.append(model_cache._mps_lock.locked()))
    monkeypatch.setattr("utils.device.clear_device_cache",
                        lambda _device: held.append(model_cache._mps_lock.locked()))
    assert holder.release() is True
    assert held == [True, True]
    assert not model_cache._mps_lock.locked()


def test_a_request_that_arrives_during_a_release_waits_for_it(cleared):
    slot = _Slot()
    dropping, finish, inside = threading.Event(), threading.Event(), threading.Event()

    def drop():
        dropping.set()
        assert finish.wait(5)
        slot.drop()

    holder = model_cache.IdleModel("fake", lambda: slot.device, drop)

    def request():
        with holder.use():
            seen.append(slot.device)
            inside.set()

    seen = []
    releasing = threading.Thread(target=holder.release)
    asking = threading.Thread(target=request)
    releasing.start()
    assert dropping.wait(5)
    asking.start()
    assert not inside.wait(0.1)
    finish.set()
    releasing.join(5)
    asking.join(5)
    assert seen == [None]


def test_one_model_that_fails_to_release_does_not_keep_the_others(registry, cleared, caplog):
    broken = mock.Mock(side_effect=RuntimeError("driver lost"))
    model_cache.register_idle_model("broken", lambda: "cuda", broken)
    slot = _Slot()
    model_cache.register_idle_model("healthy", lambda: slot.device, slot.drop)
    with caplog.at_level(logging.WARNING, logger="facet.api.model_cache"):
        model_cache.release_idle_models()
    broken.assert_called_once_with()
    assert slot.drops == 1
    assert "Could not release the idle broken" in caplog.text


@pytest.mark.parametrize("minutes, drops", [(30, 1), (0, 0), (-1, 0)])
def test_a_scan_gets_the_memory_unless_models_are_kept(registry, cleared, minutes, drops):
    slot = _Slot()
    holder = model_cache.register_idle_model("fake", lambda: slot.device, slot.drop)
    with holder.use():
        pass
    with _config(minutes):
        model_cache.release_models_for_scan()
    assert slot.drops == drops


def test_a_scan_is_spawned_after_the_release(monkeypatch):
    from api.routers import scan

    order = []

    class _Spawned(Exception):
        pass

    def popen(*_args, **_kwargs):
        order.append("spawn")
        raise _Spawned

    monkeypatch.setattr(scan, "release_models_for_scan", lambda: order.append("release"))
    monkeypatch.setattr(scan.subprocess, "Popen", popen)
    with pytest.raises(_Spawned):
        scan._spawn_scan([scan.sys.executable, scan.FACET_SCRIPT], [])
    assert order == ["release", "spawn"]


def _timer_threads():
    return [t for t in threading.enumerate() if t.name == "idle-model-release"]


def test_the_timer_releases_idle_models_until_it_is_ended(registry, cleared, monkeypatch):
    monkeypatch.setattr(model_cache, "_IDLE_CHECK_SECONDS", 0.01)
    before = _timer_threads()
    released = threading.Event()
    asked = []

    def release(unused_seconds):
        asked.append(unused_seconds)
        released.set()

    registry.append(SimpleNamespace(name="fake", release=release))
    with _config(0.5):
        end = model_cache.start_idle_model_release()
    assert released.wait(5)
    end()
    assert set(asked) == {30.0}
    assert _timer_threads() == before


def test_zero_minutes_starts_no_timer():
    before = _timer_threads()
    with _config(0):
        end = model_cache.start_idle_model_release()
    assert _timer_threads() == before
    end()


def test_the_shipped_default_is_30_minutes():
    from config_resolve import load_defaults

    assert load_defaults()["performance"]["viewer_model_idle_minutes"] == 30
    with mock.patch("api.config._FULL_CONFIG", {}):
        assert model_cache._model_idle_minutes() == 30


# --- The viewer's own three models ---------------------------------------------------------


def _computes():
    """Whether this thread runs a model that no other model's build may disturb."""
    return threading.get_ident() in model_cache._computing._running


class _Features:
    def cpu(self):
        return self

    def numpy(self):
        return np.ones((1, 4))


class _Model:
    """Weights that a reference cycle keeps alive, as a transformers model is kept."""

    def __init__(self):
        self.itself = self


def _encoder(device="cuda", model=None):
    return {"backend": "open_clip", "model": model or _Model(), "model_name": "ViT-L-14", "device": device}


def test_the_search_encoder_is_held_while_it_encodes_and_gone_after(cleared, monkeypatch):
    monkeypatch.setattr(search, "_text_encoder", _encoder())
    weights = weakref.ref(search._text_encoder["model"])
    during = []

    def encode(*_args):
        during.append(search.text_encoder_model.release() or not _computes())
        return _Features()

    gc.disable()
    try:
        with mock.patch("models.tagger.encode_text_prompts", side_effect=encode):
            search._encode_texts(["beach"])
        assert during == [False]
        monkeypatch.setattr("utils.device.clear_device_cache",
                            lambda device: cleared.append((device, weights() is None)))
        assert search.text_encoder_model.release() is True
    finally:
        gc.enable()
    assert search._text_encoder is None
    assert cleared == [("cuda", True)]


def test_the_search_encoder_is_held_while_it_loads(cleared, monkeypatch):
    monkeypatch.setattr(search, "_text_encoder", None)
    during = []

    def build(_config, device):
        monkeypatch.setattr(search, "_text_encoder", _encoder(device))
        during.append(search.text_encoder_model.release())
        return _encoder(device)

    monkeypatch.setattr(search, "_resolve_clip_config", lambda: {})
    monkeypatch.setattr(search, "_build_text_encoder", build)
    with mock.patch("models.tagger.encode_text_prompts", return_value=_Features()):
        search._encode_texts(["beach"])
    assert during == [False]


def _thumbnail():
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (90, 40, 10)).save(buf, format="JPEG")
    return buf.getvalue()


def test_the_subject_model_is_held_while_it_runs_and_loaded_again_later(cleared, monkeypatch):
    loads, during = [], []

    class _Scorer:
        device = "cuda"

        def __init__(self, **_settings):
            pass

        def load(self):
            loads.append("load")
            during.append(model_cache.saliency_model.release())

        def unload(self):
            loads.append("unload")

        def get_saliency_soft(self, _pil):
            during.append(model_cache.saliency_model.release() or not _computes())
            return np.zeros((8, 8), dtype=np.float32)

    monkeypatch.setattr(model_cache, "_saliency_scorer", None)
    monkeypatch.setattr("models.saliency_scorer.SaliencyScorer", _Scorer)
    for _ in range(2):
        saliency._render_overlay.cache_clear()
        saliency._render_overlay(_thumbnail())
        assert model_cache.saliency_model.release() is True
    saliency._render_overlay.cache_clear()
    assert during == [False] * 4
    assert loads == ["load", "unload"] * 2
    assert model_cache._saliency_scorer is None


class _Tagger:
    device = "cuda"

    def __init__(self, backend=None):
        self.backend = backend
        self.unloads = 0
        self.during = []

    def generate(self, *_args, **_kwargs):
        self.during.append(model_cache.vlm_model.release() or not _computes())
        return "A quiet harbour."

    def unload(self):
        self.unloads += 1


def test_the_vision_model_is_held_from_load_to_answer(cleared, monkeypatch):
    from api.routers import caption, critique

    tagger = _Tagger()
    monkeypatch.setattr(model_cache, "_vlm_tagger", tagger)

    def returns(value):
        def step(*_args, **_kwargs):
            tagger.during.append(model_cache.vlm_model.release())
            return value
        return step

    for router in (caption, critique):
        monkeypatch.setattr(router, "get_or_load_vlm_tagger", returns(tagger))
    image = Image.new("RGB", (8, 8))
    monkeypatch.setattr(caption, "resolve_vlm_config", lambda: {"model_path": "stub"})
    monkeypatch.setattr(caption, "resolve_photo_disk_path", lambda path: path)
    monkeypatch.setattr("utils.image_loading.load_image_from_path", returns((image, None)))
    assert caption._generate_caption("/a.jpg") == "A quiet harbour."

    monkeypatch.setattr(critique, "VIEWER_CONFIG", {"features": {"show_vlm_critique": True}})
    monkeypatch.setattr(critique, "resolve_vlm_config", lambda: {"model_path": "stub"})
    monkeypatch.setattr(critique, "_build_vlm_prompt", lambda *_args: "Describe.")
    monkeypatch.setattr(critique, "_load_critique_image", returns(image))
    assert critique._get_vlm_critique({"path": "/a.jpg"}, {}, b"") == "A quiet harbour."

    assert tagger.during == [False] * 6
    assert model_cache.vlm_model.release() is True
    assert tagger.unloads == 1
    assert model_cache._vlm_tagger is None


def test_a_remote_vision_model_holds_nothing_here_and_stays(cleared, monkeypatch):
    tagger = _Tagger(backend=object())
    monkeypatch.setattr(model_cache, "_vlm_tagger", tagger)
    assert model_cache.vlm_model.release() is False
    assert model_cache._vlm_tagger is tagger
    assert cleared == []


# --- A card that a scan has filled ---------------------------------------------------------


class _Card:
    """A graphics card for the search encoder: ``room`` for its weights, ``work`` for a query."""

    def __init__(self, device):
        self.device = device
        self.room = self.work = True
        self.builds = []
        self.queries = []
        self.weights = []  # Weak references to what was loaded on the card.

    def _full(self):
        return RuntimeError(f"{self.device.upper()} out of memory. Tried to allocate 2.00 GiB")

    def on_card(self):
        return [ref() for ref in self.weights if ref() is not None]

    def build(self, config, target):
        assert config == {"model_name": "m"}
        self.builds.append((target, len(self.on_card())))
        if target == "cpu":
            return _encoder("cpu")
        weights = _Model()
        self.weights.append(weakref.ref(weights))
        if not self.room:
            raise self._full()
        return _encoder(target, weights)

    def encode(self, _model, _name, _backend, device, _queries):
        self.queries.append(device)
        if device != "cpu" and not self.work:
            raise self._full()
        return _Features()


@pytest.fixture(params=["cuda", "mps"])
def card(request, cleared, monkeypatch):
    fake = _Card(request.param)
    fake.cleared = cleared
    fake.now = 1000.0
    monkeypatch.setattr(search, "_text_encoder", None)
    monkeypatch.setattr(search, "_card_full_until", None)
    monkeypatch.setattr(search, "_resolve_clip_config", lambda: {"model_name": "m"})
    monkeypatch.setattr(search, "_build_text_encoder", fake.build)
    monkeypatch.setattr(search, "time", SimpleNamespace(monotonic=lambda: fake.now))
    monkeypatch.setattr("utils.device.get_device", lambda: fake.device)
    monkeypatch.setattr("models.tagger.encode_text_prompts", fake.encode)
    # Only an explicit collection may free the weights, which sit in a cycle.
    gc.disable()
    yield fake
    gc.enable()


def _search():
    assert search._encode_texts(["beach"]).shape == (1, 4)


def test_a_card_without_room_loads_the_search_encoder_on_the_cpu(card):
    card.room = False
    _search()
    assert card.builds == [(card.device, 0), ("cpu", 0)]  # Nothing half-loaded is left by then.
    assert card.cleared == [card.device]
    assert card.queries == ["cpu"]


def test_a_card_that_fills_up_later_hands_the_search_over_to_the_cpu(card):
    _search()
    card.work = False
    _search()
    assert card.builds == [(card.device, 0), ("cpu", 0)]
    assert card.cleared == [card.device]
    assert card.queries == [card.device, card.device, "cpu"]


def test_search_goes_back_to_the_card_once_it_has_room(card):
    card.room = False
    _search()
    card.now += search._CARD_RETRY_SECONDS - 1
    card.room = True
    _search()
    assert card.queries == ["cpu", "cpu"]
    card.now += 1
    _search()
    card.now += 10 * search._CARD_RETRY_SECONDS
    _search()
    assert card.queries == ["cpu", "cpu", card.device, card.device]
    assert [target for target, _ in card.builds] == [card.device, "cpu", card.device]


@pytest.mark.parametrize("failure", [None, OSError("the model files are gone")])
def test_a_failed_new_try_keeps_the_encoder_that_works(card, monkeypatch, failure):
    card.room = False
    _search()
    working = search._text_encoder
    if failure:
        monkeypatch.setattr(search, "_build_text_encoder", mock.Mock(side_effect=failure))
    for _ in range(2):
        card.now += search._CARD_RETRY_SECONDS
        _search()
        _search()  # Not tried again at once.
        assert search._text_encoder is working
    if failure:
        assert search._build_text_encoder.call_count == 2
    else:
        assert [target for target, _ in card.builds] == [card.device, "cpu", card.device, card.device]


def test_an_encoder_released_while_the_card_is_full_comes_back_on_the_cpu(card):
    card.room = False
    _search()
    assert search.text_encoder_model.release() is True
    card.now += 1
    _search()
    assert [target for target, _ in card.builds] == [card.device, "cpu", "cpu"]
    card.room = True
    card.now += search._CARD_RETRY_SECONDS
    _search()
    assert card.queries == ["cpu", "cpu", card.device]


def test_two_searches_that_find_the_card_full_load_one_encoder_on_the_cpu(card):
    _search()
    card.work = False
    both_running = threading.Barrier(2, timeout=10)
    encode = card.encode

    def together(*args):
        if card.device == "cuda" and args[3] == "cuda":
            both_running.wait()
        return encode(*args)

    with mock.patch("models.tagger.encode_text_prompts", together):
        threads = [threading.Thread(target=_search) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
    assert [target for target, _ in card.builds] == [card.device, "cpu"]
    assert card.queries.count("cpu") == 2


@pytest.mark.parametrize("late_one_fails", [False, True])
def test_the_last_search_on_a_full_card_gives_its_memory_back(card, late_one_fails):
    """One search leaves the card while another still encodes there."""
    _search()
    on_card, moved = threading.Event(), threading.Event()

    def encode(_model, _name, _backend, device, queries):
        if device == "cpu":
            return _Features()
        if queries == ["late"]:
            on_card.set()
            assert moved.wait(10)
            if not late_one_fails:
                return _Features()
        raise card._full()

    def late():
        done.append(search._encode_texts(["late"]).shape)

    done = []
    with (
        mock.patch("models.tagger.encode_text_prompts", encode),
        # The search that is still running holds the MPS lock, so nothing overlaps there.
        mock.patch.object(search, "accelerator_lock", lambda *_: contextlib.nullcontext()),
    ):
        thread = threading.Thread(target=late)
        thread.start()
        assert on_card.wait(10)
        _search()
        assert len(card.on_card()) == 1
        moved.set()
        thread.join(timeout=20)
    assert done == [(1, 4)]
    assert card.on_card() == []
    assert card.cleared == [card.device] * 2
    assert [target for target, _ in card.builds] == [card.device, "cpu"]


def test_a_new_try_does_not_wait_for_a_busy_card(card, monkeypatch):
    card.room = False
    _search()
    waits = []

    @contextlib.contextmanager
    def lock(device, timeout=None):
        if device != "cpu":
            waits.append(timeout)
            raise model_cache.AcceleratorBusy("a caption is being written")
        yield

    monkeypatch.setattr(search, "accelerator_lock", lock)
    card.now += search._CARD_RETRY_SECONDS
    _search()
    _search()
    assert waits == [0, 0]
    assert card.queries == ["cpu"] * 3


@pytest.mark.parametrize("busy", ["loading", "computing"])
def test_a_new_try_waits_for_no_other_model_and_does_not_count_as_a_full_card(card, monkeypatch, busy):
    card.room = False
    _search()
    card.now += search._CARD_RETRY_SECONDS
    due = search._card_full_until
    if busy == "loading":
        with model_cache.model_load(transformers=False):
            _search()
    else:
        waits = []

        def build(_config, _device):  # What transformers does when it comes to building the model.
            waits.append(model_cache._load_deadline)
            raise model_cache.AcceleratorBusy("a caption is being written")

        with monkeypatch.context() as patch:
            patch.setattr(search, "_build_text_encoder", build)
            _search()
        assert waits == [0]
    assert search._card_full_until == due
    card.room = True
    _search()
    assert card.queries == ["cpu", "cpu", card.device]


def test_a_finished_search_waits_neither_for_a_load_nor_for_a_busy_card(card, monkeypatch):
    """Giving the memory back must not hold up, or lose, an answer that is already there."""
    _search()
    states = []

    def encode(*_):
        search._card_full_until = card.now  # Another search leaves the card,
        search._text_encoder_lock.acquire()  # and loads the encoder on the CPU.
        return _Features()

    @contextlib.contextmanager
    def lock(device, timeout=None):
        states.append((device, timeout))
        if len(states) == 2:
            raise model_cache.AcceleratorBusy("a caption is being written")
        yield

    monkeypatch.setattr(search, "_text_encoder_lock", threading.Lock())
    monkeypatch.setattr(search, "accelerator_lock", lock)
    monkeypatch.setattr("models.tagger.encode_text_prompts", encode)
    answers = []
    thread = threading.Thread(target=lambda: answers.append(search._encode_texts(["beach"])), daemon=True)
    thread.start()
    thread.join(timeout=10)
    assert len(answers) == 1
    assert states[1:] == [(card.device, search._MPS_WAIT_SECONDS)]


def test_leaving_the_card_takes_its_lock(card, monkeypatch):
    _search()
    card.work = False
    held = []

    @contextlib.contextmanager
    def lock(device, timeout=None):
        assert timeout is not None
        held.append(device)
        try:
            yield
        finally:
            held.pop()

    monkeypatch.setattr(search, "accelerator_lock", lock)
    monkeypatch.setattr("utils.device.clear_device_cache", lambda device: card.cleared.append((device, list(held))))
    _search()
    assert card.cleared == [(card.device, [card.device])]


@pytest.mark.parametrize("step", ["build", "encode"])
def test_any_other_failure_is_not_hidden_by_the_cpu(card, monkeypatch, step):
    failing = mock.Mock(side_effect=OSError("no such model"))
    target = (search, "_build_text_encoder") if step == "build" else ("models.tagger.encode_text_prompts",)
    monkeypatch.setattr(*target, failing)
    with pytest.raises(OSError):
        search._encode_texts(["beach"])
    assert failing.call_count == 1
    assert search._card_full_until is None


@pytest.mark.parametrize("step", ["build", "encode"])
def test_a_computer_without_memory_is_an_error(card, monkeypatch, step):
    failing = mock.Mock(side_effect=RuntimeError("out of memory"))
    target = (search, "_build_text_encoder") if step == "build" else ("models.tagger.encode_text_prompts",)
    monkeypatch.setattr(*target, failing)
    card.device = "cpu"
    with pytest.raises(RuntimeError, match="out of memory"):
        search._encode_texts(["beach"])
    assert failing.call_count == 1
    assert search._card_full_until is None


def test_the_first_load_waits_for_its_turn_on_the_card(card, monkeypatch):
    waits = []

    def lock(_device, timeout=None):
        waits.append(timeout)
        return contextlib.nullcontext()

    monkeypatch.setattr(search, "accelerator_lock", lock)
    _search()
    assert waits == [search._MPS_WAIT_SECONDS] * 2  # The load, then the search.
