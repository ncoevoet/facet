"""The shared SigLIP loader requests fp16 only on CUDA, and every site uses it."""

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from utils.device import HUB_KERNELS_ENV
from utils.siglip import load_siglip_model


@pytest.fixture
def fake_auto(monkeypatch):
    pytest.importorskip('torch', reason='load_siglip_model imports torch')
    model = MagicMock()
    model.to.return_value = model
    model.eval.return_value = model
    auto = MagicMock()
    auto.from_pretrained.return_value = model
    monkeypatch.setitem(sys.modules, 'transformers', SimpleNamespace(AutoModel=auto))
    return auto, model


def test_cuda_requests_fp16(fake_auto):
    torch = pytest.importorskip('torch')
    auto, model = fake_auto
    out = load_siglip_model('m', 'cuda')
    assert auto.from_pretrained.call_args.kwargs['dtype'] is torch.float16
    model.to.assert_called_once_with('cuda')
    model.half.assert_not_called()
    assert out is model


@pytest.mark.parametrize('device', ['cpu', 'mps'])
def test_non_cuda_keeps_fp32(fake_auto, device):
    auto, _ = fake_auto
    load_siglip_model('m', device)
    assert 'dtype' not in auto.from_pretrained.call_args.kwargs


def test_cpu_path_needs_no_torch(monkeypatch):
    """The CPU/MPS path must not import torch (CI's Python job has none).

    ``tag_existing.build_clip_tagger`` reaches the helper on CPU in tests that
    run where torch is absent; only the CUDA branch needs ``torch.float16``.
    """
    model = MagicMock()
    model.to.return_value = model
    model.eval.return_value = model
    auto = MagicMock()
    auto.from_pretrained.return_value = model
    monkeypatch.setitem(sys.modules, 'transformers', SimpleNamespace(AutoModel=auto))
    monkeypatch.setitem(sys.modules, 'torch', None)  # `import torch` -> ImportError
    out = load_siglip_model('m', 'cpu')
    assert out is model
    assert 'dtype' not in auto.from_pretrained.call_args.kwargs


def test_loader_keeps_hub_kernels_off():
    """A caller that never imports ``utils.device`` itself still gets its default.

    ``scripts/compute_aesthetic_clip.py`` is one. This needs a fresh interpreter: here
    ``utils.device`` is already imported.
    """
    env = {name: value for name, value in os.environ.items() if name != HUB_KERNELS_ENV}
    code = f'import os, utils.siglip; print(os.environ.get({HUB_KERNELS_ENV!r}))'
    out = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True,
                         cwd=Path(__file__).resolve().parent.parent, env=env, check=True).stdout
    assert out.strip() == '0'


# Every file allowed to call ``AutoModel.from_pretrained`` for SigLIP itself.
# Anything else must go through ``utils.siglip.load_siglip_model``.
SIGLIP_DIRECT_LOAD_ALLOW_LIST = [
    # text-only query encoder, deliberately fp32 (see the comment there)
    'api/routers/search.py',
    # the shared loader itself
    'utils/siglip.py',
]


def test_all_siglip_sites_use_helper():
    """No file in the repo calls the literal ``AutoModel.from_pretrained``, bar the allow-list.

    The grep matches only that exact string: it does not see other loader classes
    (``AutoModelForX``, ``Qwen2VLForConditionalGeneration``, aliases), which is
    enough for its purpose, keeping SigLIP on ``utils.siglip.load_siglip_model``.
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
