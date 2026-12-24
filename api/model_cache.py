"""
Lazy-loaded model cache for the API server.

Keeps heavy GPU models (VLM tagger) loaded across requests to avoid
repeated load/unload cycles. Models are loaded on first use and given back
once idle, or when a scan starts from the viewer (``IdleModel``); only the
caption translator, which runs on the CPU, stays loaded. Also hosts
the shared VLM config resolution, the inference lock that serializes
concurrent generate() calls on the single cached model instance, and the
rules for what may load and compute at the same time (``model_load``,
``model_run``).
"""

import contextlib
import gc
import logging
import threading
import time

from models.caption_translator import LANG_MODELS

logger = logging.getLogger("facet.api.model_cache")

_vlm_tagger = None
_vlm_lock = threading.Lock()

_caption_translator = None
_translator_lock = threading.Lock()

_saliency_scorer = None
_saliency_lock = threading.Lock()

_resolved_profile = None

vlm_generate_lock = threading.Lock()

# PyTorch's MPS backend is not thread-safe: two threads running work on it at
# once abort the whole viewer inside Metal (`failed assertion _status <
# MTLCommandBufferStatusCommitted`), and every model shares the one device. So
# every load and inference the viewer runs on MPS takes this lock. Take a
# model's own lock first and this one second, never the reverse.
_mps_lock = threading.Lock()


class AcceleratorBusy(TimeoutError):
    """Another model was loading or computing for longer than the caller may wait."""


@contextlib.contextmanager
def _bounded_mps_lock(timeout):
    if not _mps_lock.acquire(timeout=timeout):
        raise AcceleratorBusy(f"MPS is busy with another model task (waited {timeout}s)")
    try:
        yield
    finally:
        _mps_lock.release()


def accelerator_lock(device, timeout=None):
    """The process-wide MPS lock when ``device`` is MPS, else a no-op context.

    CUDA and CPU are not serialized, and ``None`` (a remote backend, nothing
    on the local GPU) is a no-op too. ``timeout`` (seconds) bounds the wait for
    the MPS lock: entering the context raises ``AcceleratorBusy`` when it cannot
    be had in time. ``None`` waits as long as it takes, and off MPS there is
    nothing to wait for.
    """
    if not str(device or '').startswith('mps'):
        return contextlib.nullcontext()
    return _mps_lock if timeout is None else _bounded_mps_lock(timeout)


def vlm_accelerator_lock(tagger):
    """``accelerator_lock`` for a VLM tagger; a remote backend runs nothing locally."""
    return accelerator_lock(None if tagger.backend is not None else tagger.device)


def _seconds_left(deadline):
    """Until ``deadline`` on the clock of ``time.monotonic``; 0 once it has passed, None without one."""
    return None if deadline is None else max(0, deadline - time.monotonic())


class _Computing:
    """Any number of models compute at once, or one is being built.

    While transformers builds a model it changes settings of the whole process: the
    default number type, ``torch.linspace``, ``PreTrainedModel.tie_weights``. A model
    that computes meanwhile gets wrong numbers.
    """

    #: A build that waits for a long caption lets newcomers, such as a search, go first for this long.
    PATIENCE_SECONDS = 10

    def __init__(self):
        self._changed = threading.Condition()
        self._running = set()
        self._builder = None
        self._build_due = None

    def _may_run(self):
        return self._builder is None and (self._build_due is None or time.monotonic() < self._build_due)

    @contextlib.contextmanager
    def run(self):
        me = threading.get_ident()
        with self._changed:
            self._changed.wait_for(self._may_run)
            self._running.add(me)
        try:
            yield
        finally:
            with self._changed:
                self._running.remove(me)
                self._changed.notify_all()

    @contextlib.contextmanager
    def build(self, deadline=None):
        """Compute nothing else in here; ``AcceleratorBusy`` at ``deadline`` (None waits as long as it takes)."""
        me = threading.get_ident()
        if self._builder == me:  # A model builds the models it consists of.
            yield
            return
        if me in self._running:
            raise RuntimeError("A model that is computing cannot load another one: it would wait for itself")
        with self._changed:
            self._build_due = time.monotonic() + self.PATIENCE_SECONDS
            try:
                if not self._changed.wait_for(lambda: self._builder is None and not self._running,
                                              _seconds_left(deadline)):
                    raise AcceleratorBusy("Another model is computing")
                self._builder = me
            finally:
                self._build_due = None
                self._changed.notify_all()
        try:
            yield
        finally:
            with self._changed:
                self._builder = None
                self._changed.notify_all()


_computing = _Computing()
_load_lock = threading.Lock()
_load_deadline = None
_builds_announced = False


def _announce_builds():
    """Have every model that transformers builds in this process do so inside ``_computing.build``.

    False when this transformers offers no such place.
    """
    global _builds_announced
    if _builds_announced:
        return True
    try:
        from transformers import PreTrainedModel
        contexts = PreTrainedModel.get_init_context.__func__
    except ImportError:
        return True  # Then transformers builds nothing either.
    except AttributeError:
        logger.warning("This transformers version does not tell when it builds a model: "
                       "searches and captions wait while another model loads")
        return False

    def get_init_context(cls, *args, **kwargs):
        return [_computing.build(_load_deadline), *contexts(cls, *args, **kwargs)]

    PreTrainedModel.get_init_context = classmethod(get_init_context)
    _builds_announced = True
    return True


@contextlib.contextmanager
def model_load(deadline=None, transformers=True):
    """Load a model in here, on whatever device: one at a time, and nothing computes while it is built.

    Two loads that overlap spoil each other's model, and can leave the process with
    the settings of ``_Computing`` changed for good. Reading or downloading the
    weights holds up other loads only. Take the model's own lock first, then
    ``accelerator_lock``, then this one. ``AcceleratorBusy`` when another load or a
    computing model is still in the way at ``deadline`` (``time.monotonic``); None
    waits as long as it takes. ``transformers=False`` for a loader that builds
    without that library, which is then not imported either.
    """
    global _load_deadline
    if not _load_lock.acquire(timeout=-1 if deadline is None else _seconds_left(deadline)):
        raise AcceleratorBusy("Another model is loading")
    try:
        _load_deadline = deadline
        whole_load = transformers and not _announce_builds()
        with _computing.build(deadline) if whole_load else contextlib.nullcontext():
            yield
    finally:
        _load_deadline = None
        _load_lock.release()


def model_run():
    """Let a loaded model compute in here, on whatever device. Load nothing inside, and take none of the locks above."""
    return _computing.run()


def vlm_run(tagger):
    """``model_run`` for a VLM tagger; a remote backend computes elsewhere."""
    return contextlib.nullcontext() if tagger.backend is not None else model_run()


class IdleModel:
    """A cached model that is given back once nobody has used it for a while.

    Everything that loads or runs the model does so inside ``use()``. ``release``
    refuses while anyone is in there and holds off newcomers, so it needs no
    other lock of the model's. ``device`` tells where the model sits (None when
    there is nothing to give back) and ``drop`` forgets it.
    """

    def __init__(self, name, device, drop):
        self.name = name
        self._device = device
        self._drop = drop
        self._lock = threading.Lock()
        self._users = 0
        self._last_use = 0.0

    @contextlib.contextmanager
    def use(self):
        with self._lock:
            self._users += 1
        try:
            yield
        finally:
            with self._lock:
                self._users -= 1
                self._last_use = time.monotonic()

    def release(self, unused_seconds=0):
        """Give the model's memory back if it was unused that long; never waits for a busy one."""
        with self._lock:
            device = self._device()
            if device is None or self._users or time.monotonic() - self._last_use < unused_seconds:
                return False
            from utils.device import clear_device_cache
            from utils.system_memory import release_freed_heap
            try:
                with accelerator_lock(device, timeout=0):
                    self._drop()
                    # A model holds reference cycles: without this its weights outlive
                    # the last name for them, and the cache has nothing to give back.
                    gc.collect()
                    clear_device_cache(device)
            except AcceleratorBusy:
                return False
            # A model on the CPU was freed into the process's own heap, which keeps it.
            release_freed_heap()
        logger.info("Released the idle %s (%s)", self.name, device)
        return True


_idle_models: list[IdleModel] = []
_IDLE_CHECK_SECONDS = 60


def register_idle_model(name, device, drop):
    """An ``IdleModel`` that the idle timer and a starting scan empty."""
    model = IdleModel(name, device, drop)
    _idle_models.append(model)
    return model


def release_idle_models(unused_seconds=0):
    """Release every registered model unused for that long."""
    for model in _idle_models:
        try:
            model.release(unused_seconds)
        except Exception:
            logger.warning("Could not release the idle %s", model.name, exc_info=True)


def _model_idle_minutes():
    from api.config import _FULL_CONFIG, config_number

    return config_number(_FULL_CONFIG.get('performance', {}) or {}, 'viewer_model_idle_minutes',
                         default=30, name='performance.viewer_model_idle_minutes')


def release_models_for_scan():
    """Leave the memory of the viewer's unused models to a scan about to start."""
    if _model_idle_minutes() > 0:
        release_idle_models()


def start_idle_model_release():
    """Release idle models on a timer; returns the call that ends it."""
    minutes = _model_idle_minutes()
    if minutes <= 0:
        return lambda: None
    stop = threading.Event()

    def _loop():
        while not stop.wait(_IDLE_CHECK_SECONDS):
            release_idle_models(minutes * 60)

    thread = threading.Thread(target=_loop, daemon=True, name="idle-model-release")
    thread.start()

    def _end():
        stop.set()
        thread.join(timeout=5.0)

    return _end


SUPPORTED_TRANSLATION_LANGS = frozenset(LANG_MODELS)

_VLM_MODEL_KEY_MAP = {
    'qwen3-vl-2b': 'qwen3_vl_2b',
    'qwen2.5-vl-7b': 'qwen2_5_vl_7b',
    'qwen3.5-2b': 'qwen3_5_2b',
    'qwen3.5-4b': 'qwen3_5_4b',
}


def resolve_vram_profile():
    """Return the active VRAM profile name, resolving 'auto' via hardware detection once."""
    global _resolved_profile
    from api.config import _FULL_CONFIG

    profile = _FULL_CONFIG.get('models', {}).get('vram_profile', 'legacy')
    if profile != 'auto':
        return profile

    if _resolved_profile is None:
        from config import ScoringConfig

        _resolved_profile, _, msg = ScoringConfig.suggest_vram_profile()
        logger.info("Resolved vram_profile 'auto' for the API: %s", msg)
    return _resolved_profile


def resolve_vlm_config():
    """Resolve the active profile's VLM tagger model config dict, or None.

    Returns None when the active profile (after 'auto' resolution) does not
    use a VLM tagger or its model config lacks a model_path. A configured remote
    ``vlm_backend`` (ollama / openai_compatible) short-circuits to a truthy config
    regardless of the VRAM profile, so captioning and critique work on
    legacy/8gb — ``get_or_load_vlm_tagger`` then builds the remote-backed tagger.
    """
    from api.config import _FULL_CONFIG
    from models.vlm_backend import BACKEND_LOCAL, vlm_backend_type

    if vlm_backend_type(_FULL_CONFIG) != BACKEND_LOCAL:
        return _FULL_CONFIG.get('vlm_backend', {})

    models_config = _FULL_CONFIG.get('models', {})
    profile = models_config.get('profiles', {}).get(resolve_vram_profile(), {})
    config_key = _VLM_MODEL_KEY_MAP.get(profile.get('tagging_model', ''))
    if not config_key:
        return None

    vlm_config = models_config.get(config_key, {})
    return vlm_config if vlm_config.get('model_path') else None


def vlm_known_unavailable():
    """True when no VLM is configured; an unresolved 'auto' answers False, since resolving it imports torch."""
    from api.config import _FULL_CONFIG

    if _FULL_CONFIG.get('models', {}).get('vram_profile', 'legacy') == 'auto' and _resolved_profile is None:
        return False
    return resolve_vlm_config() is None


def translation_target(lang):
    """Return the configured translation target when ``lang`` requests it, else None."""
    from api.config import _FULL_CONFIG

    if not lang or lang not in SUPPORTED_TRANSLATION_LANGS:
        return None
    target = _FULL_CONFIG.get('translation', {}).get('target_language', '')
    return target if lang == target else None


def translate_text(text, target_lang):
    """Translate ``text`` via the cached MarianMT translator; None on failure."""
    try:
        translator = get_or_load_caption_translator(target_lang)
        with model_run():
            return translator.translate(text)
    except Exception:
        logger.exception("Translation failed for lang=%s", target_lang)
        return None


def get_or_load_saliency_scorer(failed=None):
    """Get or lazily load the BiRefNet saliency scorer singleton for the API.

    Reused across requests (the overlay endpoint runs it on the stored 640px
    thumbnail, so per-request cost is trivial once the model is in) until it has
    been idle for a while. Load and run it inside ``saliency_model.use()``.
    ``failed`` is a scorer that raised ``OpenVINOFailed``: another one takes its place.
    """
    global _saliency_scorer
    if _saliency_scorer not in (None, failed):
        return _saliency_scorer

    with _saliency_lock:
        if _saliency_scorer not in (None, failed):
            return _saliency_scorer

        from api.config import _FULL_CONFIG
        from models.saliency_scorer import scorer_from_settings

        scorer = scorer_from_settings(_FULL_CONFIG.get('models', {}).get('saliency', {}))
        scorer.switches_itself = False  # It would load a model inside ``model_run``.
        with accelerator_lock(scorer.device), model_load():
            scorer.load()
        _saliency_scorer = scorer
        logger.info("Saliency scorer loaded and cached for API use")
        return _saliency_scorer


def _drop_saliency_scorer():
    global _saliency_scorer
    scorer, _saliency_scorer = _saliency_scorer, None
    scorer.unload()


saliency_model = register_idle_model(
    'saliency model', lambda: _saliency_scorer and _saliency_scorer.device, _drop_saliency_scorer)


def get_or_load_vlm_tagger(vlm_config):
    """Get or lazily load the VLM tagger singleton.

    Args:
        vlm_config: The resolved VLM model config (see ``resolve_vlm_config``).

    Returns:
        A loaded VLMTagger instance ready for ``.generate()`` calls. Callers
        stay inside ``vlm_model.use()`` from this call to the last
        ``.generate()``, and hold ``vlm_generate_lock``, then
        ``vlm_accelerator_lock(tagger)`` and then ``vlm_run(tagger)`` around
        ``.generate()`` — the cache lock only guards loading, not inference.
    """
    global _vlm_tagger
    if _vlm_tagger is not None:
        return _vlm_tagger

    with _vlm_lock:
        if _vlm_tagger is not None:
            return _vlm_tagger

        from api.config import _FULL_CONFIG
        from models.vlm_backend import create_vlm_backend
        from models.vlm_tagger import VLMTagger

        backend = create_vlm_backend(_FULL_CONFIG)
        if backend is not None:
            _vlm_tagger = VLMTagger({}, backend=backend)
            logger.info("Remote VLM backend attached and cached for API use")
            return _vlm_tagger

        tagger = VLMTagger(vlm_config)
        with accelerator_lock(tagger.device), model_load():
            tagger.load()
        _vlm_tagger = tagger
        logger.info("VLM tagger loaded and cached for API use")
        return _vlm_tagger


def _vlm_device():
    """Where the VLM tagger sits, None when none is loaded or a remote backend runs it."""
    return _vlm_tagger.device if _vlm_tagger is not None and _vlm_tagger.backend is None else None


def _drop_vlm_tagger():
    global _vlm_tagger
    tagger, _vlm_tagger = _vlm_tagger, None
    tagger.unload()


vlm_model = register_idle_model('vision model', _vlm_device, _drop_vlm_tagger)


def get_or_load_caption_translator(target_lang):
    """Get or lazily load the CaptionTranslator singleton.

    If the requested language differs from the cached translator's language,
    a new translator replaces it. The old one is only forgotten, not unloaded: a
    request that still translates with it would otherwise load it again.

    Args:
        target_lang: Target language code (fr, de, es, it).

    Returns:
        A loaded CaptionTranslator instance.
    """
    global _caption_translator
    if _caption_translator is not None and _caption_translator.target_lang == target_lang:
        return _caption_translator

    with _translator_lock:
        if _caption_translator is not None and _caption_translator.target_lang == target_lang:
            return _caption_translator

        _caption_translator = None

        from models.caption_translator import CaptionTranslator

        translator = CaptionTranslator(target_lang)
        with model_load():
            translator.load()
        _caption_translator = translator
        logger.info("Caption translator loaded for %s", target_lang)
        return _caption_translator
