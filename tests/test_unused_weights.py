"""Model files whose content never reaches a score are left unread (utils.fast_load).

pyiqa, facexlib and InsightFace are faked after the calls their own code makes, so
this runs without torch and without any weights. tests/test_fast_load.py compares the
real models (FACET_TEST_REAL_MODELS=1).
"""

import logging
import os
import sys
import threading
import types

import pytest

import licensing
from tests._insightface_fake import install_fake_insightface
from utils import fast_load
from utils.fast_load import CHECKPOINT_ONLY_METRICS, create_pyiqa_metric, open_face_pack, replaced_on_this_thread

BASE_FILES = {
    'topiq_nr': ['resnet50'],
    'topiq_iaa': ['swin'],
    'topiq_nr-face': ['resnet50', 'parser'],
    'liqe': ['ViT-B/32'],
}
PACK = {
    '1k3d68.onnx': 'landmark_3d_68',
    '2d106det.onnx': 'landmark_2d_106',
    'det_10g.onnx': 'detection',
    'genderage.onnx': 'genderage',
    'w600k_r50.onnx': 'recognition',
}
SCAN_TASKS = ['detection', 'landmark_2d_106', 'recognition']
SCAN_FILES = ['2d106det.onnx', 'det_10g.onnx', 'w600k_r50.onnx']


@pytest.fixture(autouse=True)
def told(monkeypatch, caplog):
    """The lines logged about a library that changed, from a process that has logged none."""
    monkeypatch.setattr(fast_load, '_told_changed', set())
    caplog.set_level(logging.INFO, logger='facet.fast_load')
    return lambda: [r.getMessage() for r in caplog.records if r.name == 'facet.fast_load']


class TestReplacedOnThisThread:
    @pytest.fixture
    def module(self):
        module = types.ModuleType('library')
        module.build = lambda *args: ('library', *args)
        module.load = lambda: 'library'
        return module

    def test_the_replacement_gets_the_original_and_is_lifted(self, module):
        original = module.build
        with replaced_on_this_thread(module, {'build': lambda build, *args: ('ours', build(*args))}):
            assert module.build(1) == ('ours', ('library', 1))
        assert module.build is original

    def test_it_is_lifted_after_an_exception(self, module):
        original = module.build
        with pytest.raises(OSError), replaced_on_this_thread(module, {'build': lambda build: 'ours'}):
            raise OSError
        assert module.build is original
        assert fast_load._replaced == {}

    def test_a_missing_name_changes_nothing(self, module):
        original = module.build
        with pytest.raises(AttributeError):
            with replaced_on_this_thread(module, {'build': lambda build: 'ours', 'gone': lambda gone: 'ours'}):
                pytest.fail('entered')
        assert module.build is original
        assert fast_load._replaced == {}

    def test_another_thread_keeps_the_library_function(self, module):
        seen = []
        with replaced_on_this_thread(module, {'load': lambda load: 'ours'}):
            thread = threading.Thread(target=lambda: seen.append(module.load()))
            thread.start()
            thread.join(10)
            assert (seen, module.load()) == (['library'], 'ours')

    def test_overlapping_threads_each_get_their_own_and_the_last_restores(self, module):
        original = module.load
        entered, leave = threading.Event(), threading.Event()
        seen = []

        def other():
            with replaced_on_this_thread(module, {'load': lambda load: ('other', load())}):
                entered.set()
                leave.wait(10)
                seen.append(module.load())

        thread = threading.Thread(target=other)
        with replaced_on_this_thread(module, {'load': lambda load: ('ours', load())}):
            thread.start()
            assert entered.wait(10)
            assert module.load() == ('ours', 'library')
        assert module.load() == 'library'
        leave.set()
        thread.join(10)
        assert seen == [('other', 'library')]
        assert module.load is original


class _Pyiqa:
    """pyiqa and facexlib, reduced to the calls that read a file; ``read`` lists those files."""

    def __init__(self, monkeypatch):
        self.read = []
        self.strict = []
        self.checkpoint_error = None
        self.topiq = types.ModuleType('pyiqa.archs.topiq_arch')
        self.topiq.create_swin = lambda name, pretrained=False, **kwargs: self._base('swin', pretrained)
        self.topiq.load_pretrained_network = self._load_checkpoint
        self.liqe = types.ModuleType('pyiqa.archs.liqe_arch')
        self.liqe.load = lambda name, device: self._base(name, True)
        self.liqe.load_pretrained_network = self._load_checkpoint
        self.clip = types.ModuleType('pyiqa.archs.clip_model')
        self.clip.CLIP = lambda **sizes: types.SimpleNamespace(eval=lambda: 'eval')
        self.facexlib = types.ModuleType('facexlib.utils.face_restoration_helper')
        self.facexlib.init_parsing_model = self._init_parser
        for module in (self.topiq, self.liqe, self.clip, self.facexlib):
            monkeypatch.setitem(sys.modules, module.__name__, module)
        self.functions = self._functions()

    def _functions(self):
        return [(m, name, value) for m in (self.topiq, self.liqe, self.facexlib)
                for name, value in vars(m).items() if callable(value)]

    def assert_restored(self):
        assert self._functions() == self.functions
        assert fast_load._replaced == {}

    def _base(self, name, pretrained):
        if pretrained:
            self.read.append(name)
        return name

    def _load_checkpoint(self, net, model_path, strict=True, weight_keys=None):
        self.strict.append(strict)
        if self.checkpoint_error and fast_load._replaced:   # pyiqa's own way works, only ours fails
            raise self.checkpoint_error
        self.read.append('checkpoint')

    def _init_parser(self, **kwargs):
        self.read.append('parser')
        return lambda face: (kwargs, face)

    def create_metric(self, pyiqa_id, device=None, backbone_pretrain=True):
        net = types.SimpleNamespace()
        if pyiqa_id == 'liqe':
            net.clip_model = self.liqe.load('ViT-B/32', 'cpu')
            self.liqe.load_pretrained_network(net, 'liqe_koniq.pt', True, 'params')
        else:
            if pyiqa_id == 'topiq_iaa':
                self.topiq.create_swin('swin_base_384', pretrained=True, drop_path_rate=0.0)
            else:
                self._base('resnet50', backbone_pretrain)
            self.topiq.load_pretrained_network(net, 'checkpoint.pth', False, weight_keys='params')
            if pyiqa_id == 'topiq_nr-face':
                net.face_parse = self.facexlib.init_parsing_model(model_name='parsenet')
        return types.SimpleNamespace(net=net, device=device)


@pytest.fixture
def library(monkeypatch):
    return _Pyiqa(monkeypatch)


@pytest.mark.parametrize('pyiqa_id', sorted(CHECKPOINT_ONLY_METRICS))
class TestPyiqaMetric:
    def test_only_the_checkpoint_is_read(self, library, told, pyiqa_id):
        library.create_metric(pyiqa_id)
        assert sorted(library.read) == sorted([*BASE_FILES[pyiqa_id], 'checkpoint'])    # what pyiqa itself reads
        library.read.clear()
        library.strict.clear()
        assert create_pyiqa_metric(library, pyiqa_id, 'cpu').device == 'cpu'
        assert library.read == ['checkpoint']
        assert library.strict == [True]     # a weight the checkpoint lacks must not stay unset
        assert told() == []
        library.assert_restored()

    @pytest.mark.parametrize('error', [
        TypeError("unexpected keyword argument 'x'"),
        RuntimeError('Error(s) in loading state_dict for CFANet:\n\tMissing key(s) in state_dict: "x".'),
    ])
    def test_a_changed_library_is_loaded_its_own_way(self, library, told, pyiqa_id, error):
        library.checkpoint_error = error
        for _ in range(2):
            library.read.clear()
            assert create_pyiqa_metric(library, pyiqa_id, 'cpu').device == 'cpu'
            assert sorted(library.read) == sorted([*BASE_FILES[pyiqa_id], 'checkpoint'])
        assert len(library.strict) == 3     # the way that failed is not tried at the second load
        (line,) = told()
        assert pyiqa_id in line and str(error).partition('\n')[0] in line
        library.assert_restored()

    def test_a_renamed_function_falls_back(self, library, told, monkeypatch, pyiqa_id):
        # pyiqa now loads its checkpoint through a function this code does not know.
        arch = library.liqe if pyiqa_id == 'liqe' else library.topiq
        load = arch.load_pretrained_network
        monkeypatch.delattr(arch, 'load_pretrained_network')
        original = _Pyiqa.create_metric

        def create_metric(*args, **kwargs):
            arch.load_pretrained_network = load
            try:
                return original(library, *args, **kwargs)
            finally:
                del arch.load_pretrained_network

        monkeypatch.setattr(library, 'create_metric', create_metric)
        create_pyiqa_metric(library, pyiqa_id, 'cpu')
        assert sorted(library.read) == sorted([*BASE_FILES[pyiqa_id], 'checkpoint'])
        assert len(told()) == 1
        assert fast_load._replaced == {}

    def test_a_network_no_checkpoint_was_loaded_over_is_not_used(self, library, told, monkeypatch, pyiqa_id):
        # The base network was left without weights, so nothing would have filled it.
        def create_metric(*args, **kwargs):
            metric = _Pyiqa.create_metric(library, *args, **kwargs)
            metric.net = types.SimpleNamespace()
            return metric

        monkeypatch.setattr(library, 'create_metric', create_metric)
        create_pyiqa_metric(library, pyiqa_id, 'cpu')
        assert library.read[0] == 'checkpoint'
        assert sorted(library.read[1:]) == sorted([*BASE_FILES[pyiqa_id], 'checkpoint'])
        assert len(told()) == 1

    @pytest.mark.parametrize('error', [
        RuntimeError('CUDA out of memory. Tried to allocate 20 MiB'),
        # PyTorch's own memory on Windows and on Linux (c10/core/impl/alloc_cpu.cpp)
        RuntimeError('DefaultCPUAllocator: not enough memory: you tried to allocate 365361851 bytes.'),
        RuntimeError("DefaultCPUAllocator: can't allocate memory: you tried to allocate 365361851 bytes. "
                     'Error code 12 (Cannot allocate memory)'),
        RuntimeError('invalid hash value (expected "393b41b4", got "00000000")'),       # torch.hub, a damaged download
        OSError('the download failed'),
        licensing.LicenceError('refused'),
    ])
    def test_a_failure_that_is_not_the_librarys_is_passed_on(self, library, told, pyiqa_id, error):
        library.checkpoint_error = error
        with pytest.raises(type(error)) as raised:
            create_pyiqa_metric(library, pyiqa_id, 'cpu')
        assert raised.value is error
        assert library.strict == [True]     # tried once: no second load after an out-of-memory error
        assert told() == []
        library.assert_restored()


def test_the_face_parser_is_built_when_something_calls_it(library):
    net = create_pyiqa_metric(library, 'topiq_nr-face', 'cpu').net
    assert library.read == ['checkpoint']
    assert net.face_parse('face') == ({'model_name': 'parsenet'}, 'face')
    assert library.read == ['checkpoint', 'parser']


def test_any_other_metric_is_built_as_pyiqa_builds_it(told):
    calls = []
    pyiqa = types.SimpleNamespace(create_metric=lambda *args, **kwargs: calls.append((args, kwargs)) or 'metric')
    assert create_pyiqa_metric(pyiqa, 'musiq', 'cpu') == 'metric'
    assert calls == [(('musiq',), {'device': 'cpu'})]
    assert told() == []


class _InsightFace:
    """``FaceAnalysis`` as InsightFace writes it: open every file of the pack, keep the allowed tasks."""

    def __init__(self, monkeypatch, pack):
        self.opened = []
        self.runs = 0
        self.download_error = None
        library = self

        def get_model(path, **kwargs):
            library.opened.append(os.path.basename(path))
            return types.SimpleNamespace(taskname=pack[os.path.basename(path)], providers=kwargs['providers'])

        class FaceAnalysis:
            def __init__(self, name, root, allowed_modules, **kwargs):
                library.runs += 1
                if library.download_error:
                    raise library.download_error
                self.models = {}
                for file in sorted(pack):
                    model = module.model_zoo.get_model(os.path.join(root, 'models', name, file), **kwargs)
                    if model.taskname in allowed_modules and model.taskname not in self.models:
                        self.models[model.taskname] = model
                assert 'detection' in self.models

            def prepare(self, **kwargs):
                pass

        module = install_fake_insightface(monkeypatch, FaceAnalysis, get_model)
        self.module, self.get_model = module, get_model
        runtime = types.SimpleNamespace(disable_telemetry_events=lambda: None)
        monkeypatch.setitem(sys.modules, 'onnxruntime', runtime)


class TestFacePack:
    @pytest.mark.parametrize('tasks, files', [
        (SCAN_TASKS, SCAN_FILES),
        ([*SCAN_TASKS, 'landmark_3d_68'], ['1k3d68.onnx', *SCAN_FILES]),
        (['detection'], ['det_10g.onnx']),
    ])
    def test_only_the_needed_files_are_opened(self, monkeypatch, told, tasks, files):
        library = _InsightFace(monkeypatch, PACK)
        app = open_face_pack(tasks, ['CPUExecutionProvider'])
        assert library.opened == files
        assert sorted(app.models) == sorted(tasks)
        assert {tuple(model.providers) for model in app.models.values()} == {('CPUExecutionProvider',)}
        assert told() == []
        assert library.module.model_zoo.get_model is library.get_model

    @pytest.mark.parametrize('threads', [None, 2])
    def test_its_sessions_start_no_more_threads_than_a_container_allows(self, monkeypatch, told, threads):
        library = _InsightFace(monkeypatch, PACK)
        monkeypatch.setattr('utils.fast_load.library_threads', lambda: threads)
        sys.modules['onnxruntime'].SessionOptions = types.SimpleNamespace
        opened = []
        zoo, get_model = library.module.model_zoo, library.get_model

        def session(path, providers, sess_options=None):
            opened.append((providers, getattr(sess_options, 'intra_op_num_threads', None)))

        def opening_a_session(path, *args, **kwargs):
            zoo.PickableInferenceSession(path, providers=['CPUExecutionProvider'])
            return get_model(path, *args, **kwargs)

        zoo.PickableInferenceSession, zoo.get_model = session, opening_a_session
        assert sorted(open_face_pack(SCAN_TASKS, []).models) == sorted(SCAN_TASKS)
        assert opened == [(['CPUExecutionProvider'], threads)] * len(SCAN_FILES) and told() == []
        assert zoo.PickableInferenceSession is session

    @pytest.mark.parametrize('enabled, files', [(False, SCAN_FILES), (True, ['1k3d68.onnx', *SCAN_FILES])])
    def test_the_analyzer_opens_the_3d_file_only_for_3d_landmarks(self, monkeypatch, enabled, files):
        from analyzers.face import FaceAnalyzer

        library = _InsightFace(monkeypatch, PACK)
        assert FaceAnalyzer(device='cpu', enable_3d_landmarks=enabled, enable_blendshapes=False).available
        assert library.opened == files

    def test_a_file_the_table_does_not_know_is_opened(self, monkeypatch, told):
        library = _InsightFace(monkeypatch, {**PACK, 'new.onnx': 'something_new'})
        open_face_pack(SCAN_TASKS, [])
        assert library.opened == ['2d106det.onnx', 'det_10g.onnx', 'new.onnx', 'w600k_r50.onnx']
        assert told() == []

    @pytest.mark.parametrize('moved', ['w600k_r50.onnx', 'det_10g.onnx'])
    def test_a_pack_that_moved_a_task_to_another_file_is_opened_whole(self, monkeypatch, told, moved):
        library = _InsightFace(monkeypatch, {**PACK, 'genderage.onnx': PACK[moved], moved: 'genderage'})
        for runs in (2, 3):     # the way that failed is not tried at the second load
            library.opened.clear()
            app = open_face_pack(SCAN_TASKS, [])
            assert sorted(app.models) == sorted(SCAN_TASKS)
            assert library.opened[-5:] == sorted(PACK)
            assert library.runs == runs
        assert len(told()) == 1

    def test_an_insightface_without_the_loader_it_had_is_used_as_it_is(self, monkeypatch, told):
        library = _InsightFace(monkeypatch, PACK)
        zoo = library.module.model_zoo
        del library.module.model_zoo
        real = library.module.FaceAnalysis.__init__

        def init(self, *args, **kwargs):
            library.module.model_zoo = zoo
            real(self, *args, **kwargs)

        monkeypatch.setattr(library.module.FaceAnalysis, '__init__', init)
        assert sorted(open_face_pack(SCAN_TASKS, []).models) == sorted(SCAN_TASKS)
        assert library.opened == sorted(PACK)
        assert (library.runs, len(told())) == (1, 1)

    @pytest.mark.parametrize('error', [
        OSError('no such file'),
        RuntimeError('Failed downloading url https://example.com/buffalo_l.zip'),       # insightface.utils.download
    ])
    def test_a_refused_download_is_passed_on_and_not_retried(self, monkeypatch, told, error):
        library = _InsightFace(monkeypatch, PACK)
        library.download_error = error
        with pytest.raises(type(error)) as raised:
            open_face_pack(SCAN_TASKS, [])
        assert raised.value is error
        assert library.runs == 1
        assert told() == []
        assert library.module.model_zoo.get_model is library.get_model
