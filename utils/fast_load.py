"""Shortcuts for loading a pretrained model whose every weight comes from a checkpoint.

Three costs of a model load buy nothing:

* the constructor draws random initial values for every parameter (CLIP ViT-L/14
  spends seconds in ``normal_`` / ``kaiming_uniform_``) and ``load_state_dict``
  overwrites all of them a moment later;
* the hub clients ask huggingface.co whether the cached revision is current before
  reading it, one TLS round-trip per file;
* a library downloads and reads a weights file whose content it then replaces
  (pyiqa's base networks) or drops (InsightFace's unused models).

Measured on an M4 Pro scan of six photos, the first two together were about 10 s of a
48 s run.
"""

import contextlib
import json
import logging
import os
import sys
import threading
from importlib import import_module
from types import SimpleNamespace
from typing import Any, Callable

from utils.cpu_limit import library_threads
from utils.held_files import replace_file

logger = logging.getLogger("facet.fast_load")

_RANDOM_INITS = (
    'uniform_', 'normal_', 'trunc_normal_',
    'xavier_uniform_', 'xavier_normal_',
    'kaiming_uniform_', 'kaiming_normal_',
    'orthogonal_', 'sparse_',
)

# Set by the scan CLI while it scores: read a model that has loaded on this install
# before from the hub cache without asking the hub. A module switch because the
# effect is process-wide too (see hub_offline); the viewer never sets it.
prefer_local_hub = False

_PATCH_LOCK = threading.RLock()
_local = threading.local()
# (module, name) -> [the module's own function, how many contexts replace it]
_replaced: dict[tuple[Any, str], list] = {}


def _dispatch(key, original):
    # Closes over ``original``: a caller that kept a reference to this dispatcher
    # (``from torch.nn.init import normal_`` during a load) must still work after
    # the patch is lifted.
    def dispatcher(*args, **kwargs):
        replacement = getattr(_local, 'replacements', {}).get(key)
        if replacement is None:
            return original(*args, **kwargs)
        return replacement(original, *args, **kwargs)
    dispatcher.__name__ = key[1]
    return dispatcher


@contextlib.contextmanager
def replaced_on_this_thread(module, replacements):
    """Have calls to ``module``'s functions run ``replacements`` instead, on this thread only.

    ``replacements`` maps a function name to a callable that receives the module's own
    function first, then the caller's arguments. A module attribute is process-wide, so
    the functions are swapped for dispatchers that divert only a thread inside this
    context; the last context to leave puts the originals back.
    """
    with _PATCH_LOCK:
        originals = {name: getattr(module, name) for name in replacements}
        for name, original in originals.items():
            key = (module, name)
            if key not in _replaced:
                _replaced[key] = [original, 0]
                setattr(module, name, _dispatch(key, original))
            _replaced[key][1] += 1
    outer = getattr(_local, 'replacements', {})
    _local.replacements = {**outer, **{(module, name): fn for name, fn in replacements.items()}}
    try:
        yield
    finally:
        _local.replacements = outer
        with _PATCH_LOCK:
            for name in originals:
                entry = _replaced[(module, name)]
                entry[1] -= 1
                if not entry[1]:
                    setattr(module, name, entry[0])
                    del _replaced[(module, name)]


def _keep_tensor(tensor, *args, **kwargs):
    return tensor


@contextlib.contextmanager
def skip_weight_init(replacement=_keep_tensor):
    """Make ``torch.nn.init``'s random initialisers no-ops for a model built on this thread.

    Only for a model whose checkpoint supplies EVERY parameter: one the checkpoint
    leaves out would keep whatever ``torch.empty`` handed it. ``ones_`` / ``zeros_`` /
    ``constant_`` are left alone, so normalisation layers and biases that rely on
    their defaults still get them. ``replacement`` exists for the test that proves
    full coverage by poisoning instead of skipping.

    Only this thread skips. A module another thread builds meanwhile (the viewer trains
    its ranker beside model loads) is initialised as usual.
    """
    try:
        import torch.nn.init as init
    except ImportError:
        # Nothing to skip, and the loader must still run: a loader that refuses a
        # model (the licensing gate) does so without ever importing torch.
        yield
        return

    def skip(original, tensor, *args, **kwargs):
        return replacement(tensor, *args, **kwargs)

    with replaced_on_this_thread(init, {name: skip for name in _RANDOM_INITS if hasattr(init, name)}):
        yield


class _LibraryChanged(Exception):
    """A library no longer builds its model the way the code below expects."""


# A refused or damaged download and an out-of-memory error arrive as RuntimeError. Loading
# still more files would not help them, so a RuntimeError never counts as a change by itself.
_LIBRARY_CHANGED = (_LibraryChanged, ImportError, AttributeError, TypeError)
_told_changed: set[str] = set()


def _or_the_ordinary_way(name, short, ordinary):
    """``short()``, or ``ordinary()`` once the library has turned out not to be as ``short`` expects."""
    if name not in _told_changed:
        try:
            return short()
        except _LIBRARY_CHANGED as e:
            _told_changed.add(name)
            logger.info("%s cannot be loaded without its unused files (%s); loading them too.",
                        name, str(e).partition('\n')[0])
    return ordinary()


def _swin_without_weights(create_swin, name, **kwargs):
    return create_swin(name, **{**kwargs, 'pretrained': False})


def _clip_without_weights(load, name, device):
    # The layer sizes ``load`` reads off OpenAI's ViT-B-32.pt, the one backbone LIQE accepts.
    # A checkpoint of any other size does not fit and is refused by the strict load.
    from pyiqa.archs.clip_model import CLIP
    return CLIP(embed_dim=512, image_resolution=224, vision_layers=12, vision_width=768,
                vision_patch_size=32, context_length=77, vocab_size=49408,
                transformer_width=512, transformer_heads=8, transformer_layers=12).eval()


def _face_parser_when_called(init_parsing_model, *args, **kwargs):
    # Only facexlib's paste-back step calls the parser, and a metric never pastes back.
    return lambda face: init_parsing_model(*args, **kwargs)(face)


_TOPIQ, _LIQE = 'pyiqa.archs.topiq_arch', 'pyiqa.archs.liqe_arch'
_FACE_HELPER = 'facexlib.utils.face_restoration_helper'

# The metrics that build a general base network from its own weights file, then load a
# checkpoint that replaces every one of those weights:
# {pyiqa id: (module that loads the checkpoint, {module: {function: replacement}}, create_metric's options)}
_CHECKPOINT_ONLY: dict[str, tuple[str, dict[str, dict[str, Callable]], dict[str, Any]]] = {
    'topiq_nr': (_TOPIQ, {}, {'backbone_pretrain': False}),
    'topiq_iaa': (_TOPIQ, {_TOPIQ: {'create_swin': _swin_without_weights}}, {}),
    'topiq_nr-face': (_TOPIQ, {_FACE_HELPER: {'init_parsing_model': _face_parser_when_called}},
                      {'backbone_pretrain': False}),
    'liqe': (_LIQE, {_LIQE: {'load': _clip_without_weights}}, {}),
}
CHECKPOINT_ONLY_METRICS = frozenset(_CHECKPOINT_ONLY)


def _checkpoint_only_metric(pyiqa, pyiqa_id, device):
    arch, replacements, options = _CHECKPOINT_ONLY[pyiqa_id]
    covered = []

    def load_whole_network(load_pretrained_network, net, model_path, strict=True, weight_keys=None):
        try:
            load_pretrained_network(net, model_path, strict=True, weight_keys=weight_keys)
        except RuntimeError as e:
            if str(e).startswith('Error(s) in loading state_dict'):
                raise _LibraryChanged(str(e)) from e
            raise
        covered.append(net)

    with contextlib.ExitStack() as stack:
        stack.enter_context(replaced_on_this_thread(import_module(arch), {'load_pretrained_network': load_whole_network}))
        for module, functions in replacements.items():
            stack.enter_context(replaced_on_this_thread(import_module(module), functions))
        metric = pyiqa.create_metric(pyiqa_id, device=device, **options)
    if not any(net is metric.net for net in covered):
        raise _LibraryChanged('pyiqa no longer loads one checkpoint over the whole network')
    return metric


def create_pyiqa_metric(pyiqa, pyiqa_id, device):
    """``pyiqa.create_metric``, without the weights files whose content never reaches a score.

    For ``CHECKPOINT_ONLY_METRICS`` the base network is built without its weights, and the
    metric's checkpoint is loaded strictly, which fails unless it supplies every weight.
    The result holds the same values as ``create_metric``'s.
    """
    def ordinary():
        return pyiqa.create_metric(pyiqa_id, device=device)

    if pyiqa_id not in CHECKPOINT_ONLY_METRICS:
        return ordinary()
    return _or_the_ordinary_way(f'pyiqa {pyiqa_id}',
                                lambda: _checkpoint_only_metric(pyiqa, pyiqa_id, device), ordinary)


# The files of InsightFace's buffalo_l pack and the task each one serves.
_FACE_PACK = {
    'det_10g.onnx': 'detection',
    '2d106det.onnx': 'landmark_2d_106',
    'w600k_r50.onnx': 'recognition',
    '1k3d68.onnx': 'landmark_3d_68',
    'genderage.onnx': 'genderage',
}


@contextlib.contextmanager
def _sessions_within_cpu_limit(model_zoo):
    """Have InsightFace open its files with no more threads than a CPU limit allows, if there is one."""
    threads = library_threads()
    if threads is None or not hasattr(model_zoo, 'PickableInferenceSession'):
        yield
        return
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = threads

    def open_session(session, path, **kwargs):
        return session(path, sess_options=options, **kwargs)

    with replaced_on_this_thread(model_zoo, {'PickableInferenceSession': open_session}):
        yield


def open_face_pack(tasks, providers):
    """InsightFace's ``FaceAnalysis`` over buffalo_l, opening only the files that serve ``tasks``.

    ``FaceAnalysis`` opens every file of the pack and then drops the ones ``allowed_modules``
    leaves out. A file this table does not know is opened, as InsightFace would.
    """
    from insightface.app import FaceAnalysis

    from library_telemetry import disable_onnxruntime_telemetry
    disable_onnxruntime_telemetry()

    def ordinary():
        return FaceAnalysis(name='buffalo_l', root='~/.insightface', allowed_modules=tasks, providers=providers)

    def only_needed():
        def get_model(open_file, path, *args, **kwargs):
            task = _FACE_PACK.get(os.path.basename(path))
            if task is not None and task not in tasks:
                return SimpleNamespace(taskname=task)   # FaceAnalysis ignores a task it was not asked for
            return open_file(path, *args, **kwargs)

        with replaced_on_this_thread(sys.modules[FaceAnalysis.__module__].model_zoo, {'get_model': get_model}):
            try:
                app = ordinary()
            except AssertionError as e:     # InsightFace asserts that it found a detector
                raise _LibraryChanged('the pack has its detector in another file') from e
        if set(app.models) != set(tasks):
            raise _LibraryChanged('the pack no longer has one file per task')
        return app

    with _sessions_within_cpu_limit(getattr(sys.modules[FaceAnalysis.__module__], 'model_zoo', None)):
        return _or_the_ordinary_way('InsightFace', only_needed, ordinary)


@contextlib.contextmanager
def hub_offline():
    """Answer hub lookups from the local cache, without the network round-trip.

    Process-wide (``huggingface_hub`` reads one module constant), so only for a
    process whose other threads use no hub: a download running elsewhere would be
    refused for the duration. The scan CLI qualifies; the viewer does not.
    """
    try:
        from huggingface_hub import constants
    except ImportError:
        yield
        return
    with _PATCH_LOCK:
        saved = constants.HF_HUB_OFFLINE
        constants.HF_HUB_OFFLINE = True
        try:
            yield
        finally:
            constants.HF_HUB_OFFLINE = saved


class WarmModelLedger:
    """Remembers which models have loaded once, so later loads can stay offline.

    A model is only tried offline after an online load of it succeeded on this
    install; a first-ever load therefore never logs a spurious cache-miss failure.
    """

    def __init__(self, path):
        self._path = path
        self._lock = threading.Lock()
        self._names = None

    def _read(self):
        if self._names is None:
            try:
                with open(self._path, encoding='utf-8') as f:
                    self._names = set(json.load(f))
            except (OSError, ValueError, TypeError):
                self._names = set()
        return self._names

    def __contains__(self, name):
        with self._lock:
            return name in self._read()

    def _write(self, names):
        try:
            os.makedirs(os.path.dirname(self._path) or '.', exist_ok=True)
            tmp = f'{self._path}.{os.getpid()}.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(sorted(names), f)
            replace_file(tmp, self._path, cache=True)
        except OSError as e:
            logger.debug("Could not record warm models at %s: %s", self._path, e)

    def add(self, name):
        with self._lock:
            names = self._read()
            if name not in names:
                names.add(name)
                self._write(names)

    def discard(self, name):
        with self._lock:
            names = self._read()
            if name in names:
                names.discard(name)
                self._write(names)
