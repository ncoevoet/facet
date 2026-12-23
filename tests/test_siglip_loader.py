"""The shared SigLIP loaders: one tower each, fp16 only on CUDA, and every site uses them."""

import json
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from utils.device import HUB_KERNELS_ENV
from utils.siglip import load_siglip_image_encoder, load_siglip_text_encoder

TOWERS = [
    pytest.param(load_siglip_image_encoder, 'Siglip2VisionModel', 'get_image_features', id='image'),
    pytest.param(load_siglip_text_encoder, 'Siglip2TextModel', 'get_text_features', id='text'),
]


def _fake_transformers(model_type='siglip2'):
    """A ``transformers`` stand-in recording which class loads what; needs no torch."""
    loads = []

    class Tower:
        @classmethod
        def from_pretrained(cls, name, **kwargs):
            loads.append((cls.__name__, name, kwargs))
            return cls()

        def to(self, device):
            self.device = device
            return self

        def eval(self):
            self.evaluated = True
            return self

        def __call__(self, **inputs):
            return inputs

    config = MagicMock()
    config.from_pretrained.return_value = SimpleNamespace(model_type=model_type)
    return SimpleNamespace(
        AutoConfig=config, AutoModel=type('AutoModel', (Tower,), {}),
        Siglip2VisionModel=type('Siglip2VisionModel', (Tower,), {}),
        Siglip2TextModel=type('Siglip2TextModel', (Tower,), {})), loads


@pytest.mark.parametrize('load, tower, method', TOWERS)
def test_each_loader_reads_its_own_tower_only(monkeypatch, load, tower, method):
    fake, loads = _fake_transformers()
    monkeypatch.setitem(sys.modules, 'transformers', fake)
    model = load('m', 'cpu')
    assert [(cls, name) for cls, name, _ in loads] == [(tower, 'm')]
    assert model.device == 'cpu' and model.evaluated
    assert getattr(model, method)(a=1, b=2) == {'a': 1, 'b': 2}


@pytest.mark.parametrize('load, tower, method', TOWERS)
def test_cuda_requests_fp16(monkeypatch, load, tower, method):
    torch = pytest.importorskip('torch')
    fake, loads = _fake_transformers()
    monkeypatch.setitem(sys.modules, 'transformers', fake)
    assert load('m', 'cuda').device == 'cuda'
    assert loads[0][2]['dtype'] is torch.float16


@pytest.mark.parametrize('device', ['cpu', 'cuda', 'mps'])
def test_a_dtype_given_to_the_text_loader_wins(monkeypatch, device):
    fake, loads = _fake_transformers()
    monkeypatch.setitem(sys.modules, 'transformers', fake)
    monkeypatch.setitem(sys.modules, 'torch', None)  # nothing to look up: no import
    wanted = object()
    load_siglip_text_encoder('m', device, dtype=wanted)
    assert loads[0][2]['dtype'] is wanted


@pytest.mark.parametrize('device', ['cpu', 'mps'])
@pytest.mark.parametrize('load, tower, method', TOWERS)
def test_non_cuda_keeps_fp32_and_needs_no_torch(monkeypatch, load, tower, method, device):
    """The CPU/MPS path must not import torch (CI's Python job has none).

    ``tag_existing.build_clip_tagger`` reaches the loader on CPU in tests that
    run where torch is absent; only the CUDA branch needs ``torch.float16``.
    """
    fake, loads = _fake_transformers()
    monkeypatch.setitem(sys.modules, 'transformers', fake)
    monkeypatch.setitem(sys.modules, 'torch', None)  # `import torch` -> ImportError
    load('m', device)
    assert 'dtype' not in loads[0][2]


@pytest.mark.parametrize('load, tower, method', TOWERS)
def test_an_architecture_without_known_towers_is_loaded_whole(monkeypatch, load, tower, method):
    fake, loads = _fake_transformers(model_type='some_other_dual_encoder')
    monkeypatch.setitem(sys.modules, 'transformers', fake)
    load('m', 'cpu')
    assert [cls for cls, _, _ in loads] == ['AutoModel']


@pytest.fixture(scope='module', params=['siglip2', 'siglip'])
def checkpoint(request, tmp_path_factory):
    """A tiny random full checkpoint on disk, the full model, and inputs for both towers."""
    torch = pytest.importorskip('torch')
    transformers = pytest.importorskip('transformers')
    small = {'hidden_size': 16, 'intermediate_size': 32, 'num_hidden_layers': 2,
             'num_attention_heads': 2}
    text = {**small, 'vocab_size': 64, 'max_position_embeddings': 8, 'projection_size': 16,
            'pad_token_id': 1, 'bos_token_id': 2, 'eos_token_id': 3}
    torch.manual_seed(0)
    if request.param == 'siglip2':
        config = transformers.Siglip2Config(
            text_config=text, vision_config={**small, 'patch_size': 2, 'num_patches': 16})
        full = transformers.Siglip2Model(config)
        images = {'pixel_values': torch.rand(3, 16, 12),
                  'pixel_attention_mask': torch.tensor([[1] * 16, [1] * 12 + [0] * 4, [1] * 16]),
                  'spatial_shapes': torch.tensor([[4, 4], [3, 4], [2, 8]])}
    else:
        config = transformers.SiglipConfig(
            text_config=text, vision_config={**small, 'patch_size': 2, 'image_size': 8})
        full = transformers.SiglipModel(config)
        images = {'pixel_values': torch.rand(3, 3, 8, 8)}
    path = tmp_path_factory.mktemp('siglip') / request.param
    full.save_pretrained(path)
    texts = {'input_ids': torch.randint(4, 64, (5, 8))}
    return str(path), full.eval(), images, texts


def _pooled(features):
    return getattr(features, 'pooler_output', features)


def test_the_image_tower_embeds_exactly_like_the_full_model(checkpoint):
    import torch
    path, full, images, _ = checkpoint
    tower = load_siglip_image_encoder(path, 'cpu')
    with torch.no_grad():
        assert torch.equal(_pooled(tower.get_image_features(**images)),
                           _pooled(full.get_image_features(**images)))


def test_the_text_tower_encodes_exactly_like_the_full_model(checkpoint):
    import torch
    path, full, _, texts = checkpoint
    tower = load_siglip_text_encoder(path, 'cpu')
    with torch.no_grad():
        assert torch.equal(_pooled(tower.get_text_features(**texts)),
                           _pooled(full.get_text_features(**texts)))


def _search_encoder(monkeypatch, config):
    """What ``/api/search`` loads for ``config``, on the CPU."""
    from api.routers import search
    monkeypatch.setattr(search, '_text_encoder', None)
    monkeypatch.setattr(search, '_resolve_clip_config', lambda: config)
    monkeypatch.setattr('utils.device.get_device', lambda: 'cpu')
    return search._load_text_encoder()['model']


def test_search_encodes_an_fp16_checkpoint_like_the_full_fp32_model(checkpoint, tmp_path,
                                                                    monkeypatch):
    """The published weights are fp16; search widens them to fp32 and loads no image half."""
    import torch
    import transformers
    path, _, _, texts = checkpoint
    stored = str(tmp_path / 'fp16')
    transformers.AutoModel.from_pretrained(path, dtype=torch.float16).save_pretrained(stored)
    full = transformers.AutoModel.from_pretrained(stored, dtype=torch.float32).eval()
    model = _search_encoder(monkeypatch, {'backend': 'transformers', 'model_name': stored})
    with torch.no_grad():
        features = _pooled(model.get_text_features(**texts))
        assert features.dtype == torch.float32
        assert torch.equal(features, _pooled(full.get_text_features(**texts)))
    assert not [name for name, _ in model.named_parameters() if name.startswith('vision')]
    assert sum(p.nbytes for p in model.parameters()) == sum(
        p.nbytes for p in full.text_model.parameters())


def test_search_drops_the_image_half_of_an_open_clip_model(tmp_path, monkeypatch):
    torch = pytest.importorskip('torch')
    open_clip = pytest.importorskip('open_clip')
    name = 'facet-tiny-clip'
    (tmp_path / f'{name}.json').write_text(json.dumps({
        'embed_dim': 16,
        'vision_cfg': {'image_size': 32, 'layers': 1, 'width': 64, 'patch_size': 16},
        'text_cfg': {'context_length': 8, 'vocab_size': 64, 'width': 16, 'heads': 2,
                     'layers': 2},
    }))
    open_clip.add_model_config(tmp_path / f'{name}.json')
    torch.manual_seed(0)
    full = open_clip.create_model(name)
    weights = str(tmp_path / 'weights.pt')
    torch.save(full.state_dict(), weights)
    full = open_clip.create_model(name, pretrained=weights).eval()

    model = _search_encoder(monkeypatch, {'backend': 'open_clip', 'model_name': name,
                                          'pretrained': weights})

    tokens = torch.randint(1, 64, (5, 8))
    with torch.no_grad():
        assert torch.equal(model.encode_text(tokens), full.encode_text(tokens))
    assert not hasattr(model, 'visual')
    assert not [n for n, _ in model.named_parameters() if n.startswith('visual')]


def test_the_two_towers_share_the_full_model_between_them(checkpoint):
    """Neither carries a tensor of the other: that is the memory a scan gets back."""
    path, full, _, _ = checkpoint

    def size(model):
        return sum(p.nbytes for p in model.parameters())

    image = size(load_siglip_image_encoder(path, 'cpu'))
    text = size(load_siglip_text_encoder(path, 'cpu'))
    assert image == size(full.vision_model) and text == size(full.text_model)
    assert image + text == size(full) - full.logit_scale.nbytes - full.logit_bias.nbytes


@pytest.mark.parametrize('load', [load_siglip_image_encoder, load_siglip_text_encoder])
def test_a_tower_takes_every_weight_from_the_checkpoint(checkpoint, load):
    """ModelManager skips the random init of both ('clip', 'clip_text')."""
    import torch
    from utils.fast_load import skip_weight_init

    def poison(tensor, *args, **kwargs):
        with torch.no_grad():
            return tensor.fill_(float('nan'))

    with skip_weight_init(poison):
        tower = load(checkpoint[0], 'cpu')
    assert [name for name, p in tower.named_parameters() if torch.isnan(p).any()] == []


@pytest.mark.parametrize('load, own, other', [
    (load_siglip_image_encoder, 'vision_model', 'text_model'),
    (load_siglip_text_encoder, 'text_model', 'vision_model'),
])
def test_only_a_fault_in_its_own_tower_is_reported(checkpoint, tmp_path, monkeypatch, caplog,
                                                   load, own, other):
    """The other tower's keys are left out on purpose; one missing here is a random weight."""
    from safetensors.torch import load_file, save_file
    monkeypatch.setattr(logging.getLogger('transformers'), 'propagate', True)
    # facet.py silences transformers when it is imported after it.
    caplog.set_level(logging.WARNING, logger='transformers')
    load(checkpoint[0], 'cpu')
    assert caplog.text == ''

    damaged = shutil.copytree(checkpoint[0], tmp_path / 'damaged')
    weights = load_file(damaged / 'model.safetensors')
    missing = next(name for name in sorted(weights) if name.startswith(f'{own}.'))
    weights[f'{own}.surplus'] = weights.pop(missing)
    weights[f'{other}.surplus'] = weights[f'{own}.surplus'].clone()
    save_file(weights, damaged / 'model.safetensors', metadata={'format': 'pt'})
    load(str(damaged), 'cpu')
    # The report names a missing weight as the tower does, without the checkpoint's prefix.
    assert missing.removeprefix(f'{own}.') in caplog.text and f'{own}.surplus' in caplog.text
    assert f'{other}.' not in caplog.text


@pytest.mark.parametrize('module', ['utils.siglip', 'models.caption_translator'])
@pytest.mark.parametrize('user_value, expected', [(None, '0'), ('1', '1')])
def test_loader_keeps_hub_kernels_off(module, user_value, expected):
    """A caller that never imports ``utils.device`` itself still gets its default.

    ``scripts/compute_aesthetic_clip.py`` is one. This needs a fresh interpreter: here
    ``utils.device`` is already imported.
    """
    env = {name: value for name, value in os.environ.items() if name != HUB_KERNELS_ENV}
    if user_value:
        env[HUB_KERNELS_ENV] = user_value
    code = f'import os, {module}; print(os.environ.get({HUB_KERNELS_ENV!r}))'
    out = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True,
                         cwd=Path(__file__).resolve().parent.parent, env=env, check=True).stdout
    assert out.strip() == expected


# Every file allowed to call ``AutoModel.from_pretrained`` for SigLIP itself.
# Anything else must go through the loaders of ``utils.siglip``.
SIGLIP_DIRECT_LOAD_ALLOW_LIST = [
    # the shared loaders themselves
    'utils/siglip.py',
]


def test_all_siglip_sites_use_helper():
    """No file in the repo calls the literal ``AutoModel.from_pretrained``, bar the allow-list.

    The grep matches only that exact string: it does not see other loader classes
    (``AutoModelForX``, ``Qwen2VLForConditionalGeneration``, aliases), which is
    enough for its purpose, keeping SigLIP on the loaders of ``utils.siglip``.
    ``tests/`` is excluded (this file and ``test_tagging.py`` contain the
    string); ``conda/`` is excluded because it is untracked and ``--untracked``
    would otherwise scan the whole local environment.
    """
    repo_root = Path(__file__).resolve().parent.parent
    out = subprocess.run(
        ['git', 'grep', '--untracked', '-l', 'AutoModel.from_pretrained', '--', '*.py',
         ':(exclude)tests', ':(exclude)conda'],
        capture_output=True, text=True, cwd=repo_root, check=True).stdout.split()
    assert sorted(out) == sorted(SIGLIP_DIRECT_LOAD_ALLOW_LIST)
