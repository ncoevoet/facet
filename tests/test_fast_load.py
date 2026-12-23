"""Model loads that skip work a warm install does not need (utils/fast_load.py)."""

import contextlib
import hashlib
import json
import os
import sys
import types
import urllib.request
import weakref

import pytest

torch = pytest.importorskip("torch")

from models.model_manager import ModelManager  # noqa: E402
from processing.multi_pass import ChunkedMultiPassProcessor  # noqa: E402
from utils import fast_load  # noqa: E402
from utils.fast_load import (  # noqa: E402
    CHECKPOINT_ONLY_METRICS, WarmModelLedger, create_pyiqa_metric, hub_offline, open_face_pack, skip_weight_init,
)

# Read at import: conftest points the attribute at a temp file for every test.
_SHIPPED_LEDGER_PATH = ModelManager.WARM_MODELS_PATH

needs_real_models = pytest.mark.skipif(not os.environ.get('FACET_TEST_REAL_MODELS'),
                                       reason="loads real checkpoints; set FACET_TEST_REAL_MODELS=1")


class TestSkipWeightInit:
    def test_random_inits_are_noops_inside_and_restored_after(self):
        original = torch.nn.init.normal_
        marker = torch.full((4,), 7.0)
        with skip_weight_init():
            assert torch.nn.init.normal_(marker) is marker
            assert torch.nn.init.kaiming_uniform_(marker.reshape(2, 2)) is not None
            assert marker.tolist() == [7.0] * 4
        assert torch.nn.init.normal_ is original
        torch.nn.init.normal_(marker)
        assert marker.tolist() != [7.0] * 4

    def test_deterministic_inits_still_run(self):
        with skip_weight_init():
            norm = torch.nn.BatchNorm1d(3)
        assert norm.weight.tolist() == [1.0] * 3
        assert norm.bias.tolist() == [0.0] * 3

    def test_another_thread_still_gets_its_random_init(self):
        import threading
        built = {}

        def build():
            built['layer'] = torch.nn.init.normal_(torch.full((64,), 7.0))

        with skip_weight_init():
            worker = threading.Thread(target=build)
            worker.start()
            worker.join()
            assert torch.nn.init.normal_(torch.full((4,), 7.0)).tolist() == [7.0] * 4
        assert built['layer'].tolist() != [7.0] * 64

    def test_nested_contexts_restore_only_at_the_outermost_exit(self):
        original = torch.nn.init.normal_
        with skip_weight_init():
            with skip_weight_init():
                pass
            assert torch.nn.init.normal_(torch.full((4,), 7.0)).tolist() == [7.0] * 4
        assert torch.nn.init.normal_ is original

    def test_a_dispatcher_kept_past_the_context_still_initialises(self):
        with skip_weight_init():
            kept = torch.nn.init.normal_
        assert kept(torch.full((64,), 7.0)).tolist() != [7.0] * 64

    def test_restored_when_the_load_raises(self):
        original = torch.nn.init.xavier_uniform_
        with pytest.raises(RuntimeError), skip_weight_init():
            raise RuntimeError("load failed")
        assert torch.nn.init.xavier_uniform_ is original

    def test_without_torch_the_load_still_runs(self, monkeypatch):
        """The licensing gate refuses a model on installs that have no torch at all."""
        import sys
        monkeypatch.setitem(sys.modules, 'torch.nn.init', None)
        ran = []
        with skip_weight_init():
            ran.append(True)
        assert ran == [True]

    def test_replacement_reaches_a_layer_the_checkpoint_would_have_to_cover(self):
        """The coverage proof for CHECKPOINT_COMPLETE_MODELS: poison, load, look for poison."""
        def poison(tensor, *args, **kwargs):
            with torch.no_grad():
                return tensor.fill_(float('nan'))

        with skip_weight_init(poison):
            layer = torch.nn.Linear(2, 2)
        assert torch.isnan(layer.weight).all()
        layer.load_state_dict({'weight': torch.zeros(2, 2), 'bias': torch.zeros(2)})
        assert not torch.isnan(layer.weight).any()


def test_hub_offline_is_scoped():
    constants = pytest.importorskip("huggingface_hub.constants")
    before = constants.HF_HUB_OFFLINE
    with hub_offline():
        assert constants.HF_HUB_OFFLINE is True
    assert constants.HF_HUB_OFFLINE == before


class TestWarmModelLedger:
    def test_remembers_across_instances(self, tmp_path):
        path = str(tmp_path / '.warm.json')
        ledger = WarmModelLedger(path)
        assert 'clip' not in ledger
        ledger.add('clip')
        assert 'clip' in WarmModelLedger(path)
        WarmModelLedger(path).discard('clip')
        assert json.load(open(path)) == []

    def test_unreadable_or_unwritable_file_means_cold(self, tmp_path):
        garbage = tmp_path / 'warm.json'
        garbage.write_text('{not json')
        assert 'clip' not in WarmModelLedger(str(garbage))
        blocked = WarmModelLedger(str(tmp_path / 'warm.json' / 'under-a-file.json'))
        blocked.add('clip')
        assert 'clip' in blocked


def _manager(tmp_path, complete=()):
    manager = ModelManager.__new__(ModelManager)
    manager.profile = '8gb'
    manager._warm_models = WarmModelLedger(str(tmp_path / 'warm.json'))
    manager.CHECKPOINT_COMPLETE_MODELS = frozenset(complete)
    return manager


class TestLoadFast:
    @pytest.fixture(autouse=True)
    def _scan_is_scoring(self, monkeypatch):
        monkeypatch.setattr(fast_load, 'prefer_local_hub', True)

    def _loader(self, results):
        constants = pytest.importorskip("huggingface_hub.constants")
        calls = []

        def loader():
            skipped = torch.nn.init.normal_(torch.full((8,), 7.0)).tolist() == [7.0] * 8
            calls.append((constants.HF_HUB_OFFLINE, skipped))
            return results.pop(0)
        return loader, calls

    def test_first_load_goes_online_and_marks_the_model_warm(self, tmp_path):
        manager = _manager(tmp_path)
        loader, calls = self._loader(['model'])
        assert manager._load_fast('clip', loader) == 'model'
        assert [offline for offline, _ in calls] == [False]
        assert '8gb:clip' in manager._warm_models

    def test_warm_model_loads_offline(self, tmp_path):
        manager = _manager(tmp_path)
        manager._warm_models.add('8gb:clip')
        loader, calls = self._loader(['model'])
        assert manager._load_fast('clip', loader) == 'model'
        assert [offline for offline, _ in calls] == [True]

    def test_cleared_cache_falls_back_online(self, tmp_path):
        manager = _manager(tmp_path)
        manager._warm_models.add('8gb:clip')
        loader, calls = self._loader([None, 'model'])
        assert manager._load_fast('clip', loader) == 'model'
        assert [offline for offline, _ in calls] == [True, False]
        assert '8gb:clip' in manager._warm_models

    def test_a_model_that_never_loads_is_not_marked_warm(self, tmp_path):
        manager = _manager(tmp_path)
        loader, _ = self._loader([None])
        assert manager._load_fast('clip', loader) is None
        assert '8gb:clip' not in manager._warm_models

    def test_weight_init_is_skipped_only_for_checkpoint_complete_models(self, tmp_path):
        manager = _manager(tmp_path, complete={'clip'})
        loader, calls = self._loader(['a', 'b'])
        manager._load_fast('clip', loader)
        manager._load_fast('insightface', loader)
        assert [skipped for _, skipped in calls] == [True, False]

    def test_stays_online_and_records_nothing_unless_the_scan_asked(self, tmp_path, monkeypatch):
        monkeypatch.setattr(fast_load, 'prefer_local_hub', False)
        manager = _manager(tmp_path)
        manager._warm_models.add('8gb:clip')
        loader, calls = self._loader(['model', 'model'])
        manager._load_fast('clip', loader)
        manager._load_fast('liqe', loader)
        assert [offline for offline, _ in calls] == [False, False]
        assert '8gb:liqe' not in manager._warm_models

    def test_a_warm_marker_from_another_profile_does_not_apply(self, tmp_path):
        manager = _manager(tmp_path)
        manager._warm_models.add('16gb:clip')
        loader, calls = self._loader(['model'])
        manager._load_fast('clip', loader)
        assert [offline for offline, _ in calls] == [False]


class _LoadedModel:
    def __init__(self):
        self.unloaded = False

    def unload(self):
        self.unloaded = True


class TestUnloadAllKeepCached:
    """A scan ends with CLIP still loaded; ``keep_cached`` must move it, not drop it."""

    def _manager(self, monkeypatch, can_cache):
        manager = ModelManager.__new__(ModelManager)
        manager.device = 'cpu'
        manager.models = {'clip': _LoadedModel(), 'topiq_iaa': _LoadedModel()}
        manager._cpu_cache = {'liqe': object()}
        monkeypatch.setattr(manager, '_can_cache_to_ram', lambda name: can_cache, raising=False)
        monkeypatch.setattr(manager, '_move_to_cpu', lambda model, name: None, raising=False)
        return manager

    def test_a_loaded_model_lands_in_the_ram_cache(self, monkeypatch):
        manager = self._manager(monkeypatch, can_cache=True)
        clip, other = manager.models['clip'], manager.models['topiq_iaa']
        manager.unload_all(keep_cached=('clip',))
        assert manager._cpu_cache == {'clip': clip}
        assert not clip.unloaded and other.unloaded
        assert manager.models == {}

    def test_a_model_the_memory_gate_refuses_is_unloaded(self, monkeypatch):
        manager = self._manager(monkeypatch, can_cache=False)
        clip = manager.models['clip']
        manager.unload_all(keep_cached=('clip',))
        assert manager._cpu_cache == {}
        assert clip.unloaded

    def test_an_already_cached_model_stays_and_a_plain_call_empties_the_cache(self, monkeypatch):
        manager = self._manager(monkeypatch, can_cache=True)
        manager.models = {}
        manager._cpu_cache = {'clip': object(), 'topiq_iaa': object()}
        manager.unload_all(keep_cached=('clip',))
        assert list(manager._cpu_cache) == ['clip']
        manager.unload_all()
        assert manager._cpu_cache == {}


def test_the_ledger_lives_beside_the_weights_whatever_the_working_directory():
    from models.weights import PRETRAINED_MODELS_DIR
    assert _SHIPPED_LEDGER_PATH == str(PRETRAINED_MODELS_DIR / '.warm_models.json')


class TestScanReportsItsSteps:
    """process_directory drives the real _process_chunk: the steps it reports and what it keeps."""

    def _run(self, monkeypatch, keep=()):
        from tests.test_scan_decode_overlap import PATHS, _Manager, _processor, _stub_decode

        class Manager(_Manager):
            def unload_all(self, keep_cached=()):
                self.kept = keep_cached
                super().unload_all()

        manager = Manager()
        proc = _processor(manager, [['clip', 'topiq_iaa'], ['saliency']], monkeypatch, chunk=2)
        monkeypatch.setattr(proc, '_load_images', _stub_decode(proc))
        proc.keep_cached_after_scan = keep
        seen = []
        proc.on_step = lambda step, detail, fraction: seen.append((step, detail, fraction))
        proc.process_directory(PATHS, show_progress=False)
        return manager, seen

    def test_each_chunk_reports_decode_loads_models_and_save_in_order(self, monkeypatch):
        _, seen = self._run(monkeypatch)
        chunk = [('decode', None), ('models', None), ('analyze', 'clip'), ('analyze', 'topiq_iaa'),
                 ('models', None), ('analyze', 'saliency'), ('save', None)]
        assert [(step, detail) for step, detail, _ in seen] == chunk * 2
        fractions = [fraction for _, _, fraction in seen]
        assert fractions == sorted(fractions)
        assert fractions[0] == 0.0 and fractions[7] == 0.5 and fractions[-1] < 1.0

    def test_the_models_to_keep_reach_the_final_unload(self, monkeypatch):
        manager, _ = self._run(monkeypatch, keep=('clip',))
        assert manager.kept == ('clip',)


def test_step_reports_cover_the_chunk_evenly():
    processor = ChunkedMultiPassProcessor.__new__(ChunkedMultiPassProcessor)
    processor.pass_groups = [['clip', 'topiq_iaa'], ['saliency']]
    seen = []
    processor.on_step = lambda step, detail, fraction: seen.append((step, detail, round(fraction, 3)))
    processor._step_base = (4, 4, 8)   # second chunk of a scan of 8
    processor._begin_steps()
    for step, detail in [('decode', None), ('models', None), ('analyze', 'clip'), ('analyze', 'topiq_iaa'),
                         ('models', None), ('analyze', 'saliency'), ('save', None)]:
        processor._step(step, detail)
    assert [s[0] for s in seen] == ['decode', 'models', 'analyze', 'analyze', 'models', 'analyze', 'save']
    fractions = [s[2] for s in seen]
    assert fractions[0] == 0.5 and fractions == sorted(fractions) and fractions[-1] < 1.0
    assert seen[2] == ('analyze', 'clip', round(0.5 + 0.5 * 2 / 7, 3))


@needs_real_models
class TestCheckpointCoverage:
    """Every model in CHECKPOINT_COMPLETE_MODELS really is covered by its checkpoint."""

    @staticmethod
    def _modules(obj, seen, depth=0):
        if id(obj) in seen or depth > 4:
            return
        seen.add(id(obj))
        if isinstance(obj, torch.nn.Module):
            yield obj
        if isinstance(obj, dict):
            for value in obj.values():
                yield from TestCheckpointCoverage._modules(value, seen, depth + 1)
        elif hasattr(obj, '__dict__'):
            for value in list(vars(obj).values()):
                yield from TestCheckpointCoverage._modules(value, seen, depth + 1)

    @pytest.mark.parametrize('name, profile', [
        *((name, None) for name in sorted(ModelManager.CHECKPOINT_COMPLETE_MODELS - {'clip_text'})),
        # the SigLIP towers, whatever profile this machine resolves to
        ('clip', '16gb'), ('clip_text', '16gb'),
    ])
    def test_no_poisoned_weight_survives_the_load(self, name, profile, monkeypatch):
        from config import ScoringConfig

        def poison(tensor, *args, **kwargs):
            with torch.no_grad():
                return tensor.fill_(float('nan'))

        monkeypatch.setattr(ModelManager, 'CHECKPOINT_COMPLETE_MODELS', frozenset())
        config = ScoringConfig(validate=False)
        if profile:
            config.config['models']['vram_profile'] = profile
        manager = ModelManager(config)
        try:
            with skip_weight_init(poison):
                model = manager.load_model_only(name)
            assert model is not None
            left = [key for module in self._modules(model, set())
                    for key, tensor in list(module.named_parameters()) + list(module.named_buffers())
                    if tensor.is_floating_point() and torch.isnan(tensor).any()]
            assert left == []
        finally:
            manager.unload_all()


def _state(root):
    """Everything a forward pass can read off a network, by path: weights, plain attributes, modes."""
    def tensor(t):
        content = hashlib.sha256(t.detach().cpu().contiguous().numpy().tobytes()).hexdigest()
        return t.dtype, tuple(t.shape), str(t.device), t.requires_grad, content

    state = {}
    helper = getattr(root, 'face_helper', None)
    for top, net in (('net', root), ('detector', getattr(helper, 'face_det', None))):
        for path, module in net.named_modules() if net is not None else ():
            plain = {name: value for name, value in vars(module).items()
                     if value is None or isinstance(value, (bool, int, float, str, tuple, torch.Tensor))}
            for name, value in {**plain, **module._parameters, **module._buffers}.items():
                state[f'{top}.{path}.{name}'] = tensor(value) if isinstance(value, torch.Tensor) else value
    return state


class _WeightFiles:
    """Names of the weight files that are opened or asked for inside ``recorded()``."""

    def __init__(self, monkeypatch):
        import facexlib.utils.misc
        import pyiqa.utils.download_util
        import safetensors.torch
        import timm.models._hub

        self._names = None
        # An audit hook stays for the life of the process; outside ``recorded()`` it does nothing.
        sys.addaudithook(lambda event, args: self._note(args[0]) if event == 'open' else None)
        # Not seen by the hook: safetensors opens its file in Rust, and a download goes by its URL.
        for module, name in ((torch.hub, 'download_url_to_file'), (pyiqa.utils.download_util, 'download_url_to_file'),
                             (facexlib.utils.misc, 'download_url_to_file'), (timm.models._hub, 'download_url_to_file'),
                             (timm.models._hub, 'hf_hub_download'), (safetensors.torch, 'load_file'),
                             (urllib.request, 'urlopen')):
            monkeypatch.setattr(module, name, self._noting(getattr(module, name)))

    def _noting(self, function):
        def call(*args, **kwargs):
            for value in (*args, *kwargs.values()):
                self._note(value)
            return function(*args, **kwargs)
        return call

    def _note(self, path):
        if self._names is not None and isinstance(path, (str, os.PathLike)):
            name = os.path.basename(os.fspath(path))
            if name.endswith(('.pth', '.pt', '.bin', '.safetensors')):
                self._names.add(name)

    @contextlib.contextmanager
    def recorded(self):
        self._names = names = set()
        try:
            yield names
        finally:
            self._names = None


_BASE_NETWORK_FILES = {
    'topiq_nr': {'model.safetensors'},      # timm/resnet50.a1_in1k
    'topiq_iaa': {'swin_base_patch4_window12_384_22kto1k.pth'},
    'topiq_nr-face': {'model.safetensors', 'parsing_parsenet.pth'},
    'liqe': {'ViT-B-32.pt'},
}


class TestPyiqaMetricLoad:
    """No weights needed. tests/test_unused_weights.py, which runs without torch, has the other cases."""

    def test_the_scorer_loads_its_model_this_way(self, monkeypatch):
        from models import pyiqa_scorer

        calls, library = [], object()
        monkeypatch.setattr(pyiqa_scorer, '_ensure_pyiqa', lambda: None)
        monkeypatch.setattr(pyiqa_scorer, 'pyiqa', library)
        monkeypatch.setattr(pyiqa_scorer, 'create_pyiqa_metric', lambda *args: calls.append(args) or 'the metric')
        scorer = pyiqa_scorer.PyIQAScorer('topiq', device='cpu')
        scorer.load()
        assert scorer.model == 'the metric'
        assert calls == [(library, 'topiq_nr', torch.device('cpu'))]

    def test_a_checkpoint_torch_refuses_is_loaded_pyiqas_way(self, monkeypatch):
        nets, alive = [], []
        arch = types.ModuleType('pyiqa.archs.topiq_arch')
        arch.load_pretrained_network = (
            lambda net, model_path, strict=True, weight_keys=None: net.load_state_dict({}, strict=strict))

        def create_metric(pyiqa_id, device, **options):
            alive.append([net() is not None for net in nets])
            net = torch.nn.Linear(1, 1)
            nets.append(weakref.ref(net))
            arch.load_pretrained_network(net, 'checkpoint.pth', False, weight_keys='params')
            return types.SimpleNamespace(net=net)

        monkeypatch.setitem(sys.modules, arch.__name__, arch)
        monkeypatch.setattr(fast_load, '_told_changed', set())
        metric = create_pyiqa_metric(types.SimpleNamespace(create_metric=create_metric), 'topiq_nr', 'cpu')
        assert metric.net is nets[1]()
        assert fast_load._told_changed == {'pyiqa topiq_nr'}
        assert alive == [[], [False]]       # never two networks in memory


@needs_real_models
class TestLoadsWithoutTheUnusedFiles:
    """Leaving a file unread changes nothing of the model that is built (create_pyiqa_metric, open_face_pack)."""

    @pytest.fixture(autouse=True)
    def _nothing_told_yet(self, monkeypatch):
        monkeypatch.setattr(fast_load, '_told_changed', set())

    @pytest.mark.parametrize('pyiqa_id', sorted(CHECKPOINT_ONLY_METRICS))
    def test_the_metric_is_the_one_pyiqa_builds(self, pyiqa_id, monkeypatch):
        from models.pyiqa_scorer import _ensure_pyiqa

        def poison(tensor, *args, **kwargs):
            with torch.no_grad():
                return tensor.fill_(float('nan'))

        pyiqa, cpu = _ensure_pyiqa(), torch.device('cpu')
        if pyiqa_id == 'liqe' and not os.path.exists(
                os.path.join(pyiqa.utils.download_util.DEFAULT_CACHE_DIR, 'liqe_text_feat.pt')):
            pyiqa.create_metric(pyiqa_id, device=cpu)   # writes that file, so that both builds below read it
        files = _WeightFiles(monkeypatch)
        with files.recorded() as ordinary:
            metric = pyiqa.create_metric(pyiqa_id, device=cpu)
        expected = _state(metric.net)
        with files.recorded() as read, skip_weight_init(poison):
            metric = create_pyiqa_metric(pyiqa, pyiqa_id, cpu)
        built = _state(metric.net)
        assert fast_load._told_changed == set()     # it did not fall back to pyiqa's own way
        assert read and read == ordinary - _BASE_NETWORK_FILES[pyiqa_id]
        assert _BASE_NETWORK_FILES[pyiqa_id] < ordinary     # the recorder does see them
        assert sum(isinstance(value, tuple) and len(value) == 5 for value in expected.values()) > 100
        assert list(built) == list(expected)
        assert [path for path in expected if built[path] != expected[path]] == []

    @pytest.mark.parametrize('extra', [[], ['landmark_3d_68']])
    def test_the_face_models_are_the_ones_insightface_keeps(self, extra, monkeypatch):
        from insightface.app import FaceAnalysis
        from insightface.model_zoo import model_zoo

        tasks = ['detection', 'landmark_2d_106', 'recognition', *extra]
        cpu = ['CPUExecutionProvider']
        opened = []
        original = model_zoo.get_model
        monkeypatch.setattr(model_zoo, 'get_model',
                            lambda path, **kwargs: opened.append(os.path.basename(path)) or original(path, **kwargs))
        built = open_face_pack(tasks, cpu)
        assert fast_load._told_changed == set()
        assert sorted(opened) == sorted(['2d106det.onnx', 'det_10g.onnx', 'w600k_r50.onnx', *(['1k3d68.onnx'] if extra else [])])
        expected = FaceAnalysis(name='buffalo_l', root='~/.insightface', allowed_modules=tasks, providers=cpu)
        assert {task: type(model) for task, model in built.models.items()} == {
            task: type(model) for task, model in expected.models.items()}
        assert [model.model_file for model in built.models.values()] == [
            model.model_file for model in expected.models.values()]
