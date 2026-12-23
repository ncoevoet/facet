"""BiRefNet on the CPU: the cheaper parts must compute what the original ones do."""

import sys
import types
from unittest import mock

import pytest

torch = pytest.importorskip("torch")
torchvision_ops = pytest.importorskip("torchvision.ops")

from torch import nn  # noqa: E402

from models import birefnet_cpu, saliency_openvino  # noqa: E402
from models.saliency_scorer import SaliencyScorer  # noqa: E402

CLOSE = {"rtol": 1e-4, "atol": 1e-3}


def _case(kernel, size, batch=1, channels=5, out_channels=7, stride=1, padding=0, dilation=1):
    """Random input, offsets (many pointing outside the image), kernel and mask."""
    gen = torch.Generator().manual_seed(0)
    points = kernel[0] * kernel[1]
    out_size = [(n + 2 * padding - dilation * (k - 1) - 1) // stride + 1 for n, k in zip(size, kernel)]
    x = torch.randn(batch, channels, *size, generator=gen)
    offset = torch.randn(batch, 2 * points, *out_size, generator=gen) * 3
    weight = torch.randn(out_channels, channels, *kernel, generator=gen)
    mask = torch.rand(batch, points, *out_size, generator=gen) * 2
    return x, offset, weight, mask


class TestDeformConv2d:
    @pytest.mark.parametrize("kernel,padding", [((1, 1), 0), ((3, 3), 1), ((7, 7), 3), ((3, 5), 2)])
    @pytest.mark.parametrize("size", [(32, 32), (75, 40), (1, 9)])
    def test_equals_torchvision(self, kernel, padding, size):
        """BiRefNet's 1x1, 3x3 and 7x7 kernels, on maps above and below one block of rows."""
        x, offset, weight, mask = _case(kernel, size, batch=2, padding=padding)
        expected = torchvision_ops.deform_conv2d(x, offset, weight, padding=padding, mask=mask)
        actual = birefnet_cpu.deform_conv2d(x, offset, weight, padding=padding, mask=mask)
        torch.testing.assert_close(actual, expected, **CLOSE)

    def test_equals_torchvision_with_stride_dilation_and_bias_without_a_mask(self):
        x, offset, weight, _ = _case((3, 3), (40, 33), stride=2, padding=2, dilation=2)
        kwargs = {"bias": torch.arange(7.0), "stride": (2, 2), "padding": (2, 2), "dilation": (2, 2)}
        torch.testing.assert_close(birefnet_cpu.deform_conv2d(x, offset, weight, **kwargs),
                                   torchvision_ops.deform_conv2d(x, offset, weight, **kwargs), **CLOSE)

    def test_grouped_convolution_is_left_to_torchvision(self):
        x, offset, _, mask = _case((3, 3), (12, 12), channels=4, padding=1)
        weight = torch.randn(4, 1, 3, 3)
        torch.testing.assert_close(birefnet_cpu.deform_conv2d(x, offset, weight, padding=1, mask=mask),
                                   torchvision_ops.deform_conv2d(x, offset, weight, padding=1, mask=mask),
                                   rtol=0, atol=0)


class WindowAttention(nn.Module):
    """The eager attention of BiRefNet's Swin backbone, in the names its code uses."""

    def __init__(self, dim=12, window=3, num_heads=2):
        super().__init__()
        tokens = window * window
        self.num_heads, self.scale = num_heads, 0.3  # not the default of the fused kernel
        self.qkv, self.proj = nn.Linear(dim, dim * 3), nn.Linear(dim, dim)
        self.relative_position_bias_table = nn.Parameter(torch.randn((2 * window - 1) ** 2, num_heads))
        self.register_buffer("relative_position_index",
                             torch.randint(0, (2 * window - 1) ** 2, (tokens, tokens)))

    def forward(self, x, mask=None):
        windows, tokens, dim = x.shape
        q, k, v = self.qkv(x).reshape(windows, tokens, 3, self.num_heads, -1).permute(2, 0, 3, 1, 4)
        attn = (q * self.scale) @ k.transpose(-2, -1)
        bias = self.relative_position_bias_table[self.relative_position_index.view(-1)]
        attn = attn + bias.view(tokens, tokens, -1).permute(2, 0, 1).unsqueeze(0)
        if mask is not None:
            attn = attn.view(-1, len(mask), self.num_heads, tokens, tokens) + mask.unsqueeze(1).unsqueeze(0)
            attn = attn.view(windows, self.num_heads, tokens, tokens)
        return self.proj((attn.softmax(-1) @ v).transpose(1, 2).reshape(windows, tokens, dim))


@pytest.mark.parametrize("images", [1, 2])
@pytest.mark.parametrize("masked", [True, False])
def test_fused_attention_equals_the_eager_one(images, masked):
    torch.manual_seed(0)
    eager = WindowAttention()
    x = torch.randn(images * 4, 9, 12)
    mask = torch.where(torch.rand(4, 9, 9) < 0.3, -100.0, 0.0) if masked else None
    with torch.no_grad():
        torch.testing.assert_close(birefnet_cpu.FusedWindowAttention(eager)(x, mask=mask), eager(x, mask=mask),
                                   rtol=1e-5, atol=1e-5)


def test_the_attention_mask_is_contiguous(monkeypatch):
    """PyTorch before 2.8 computes a permuted mask with its slow kernel."""
    fused = mock.Mock(side_effect=nn.functional.scaled_dot_product_attention)
    monkeypatch.setattr(nn.functional, "scaled_dot_product_attention", fused)
    birefnet_cpu.FusedWindowAttention(WindowAttention())(torch.randn(4, 9, 12), mask=torch.zeros(4, 9, 9))
    assert fused.call_args.kwargs["attn_mask"].is_contiguous()


class SimpleConvs(nn.Module):
    """The detail block of the decoder, under the name BiRefNet's code gives it."""

    def __init__(self):
        super().__init__()
        self.conv_out = nn.Conv2d(4, 5, 3, 1, 1)


@pytest.fixture()
def read_model(monkeypatch):
    """Load a small stand-in for BiRefNet, whose downloaded code is ``read_model.code``."""
    code = types.ModuleType("fake_birefnet_code")
    code.deform_conv2d = torchvision_ops.deform_conv2d
    monkeypatch.setitem(sys.modules, code.__name__, code)

    class BiRefNet(nn.Module):
        def __init__(self):
            super().__init__()
            self.block, self.decoder = nn.Module(), nn.Module()
            self.block.attn = WindowAttention()
            self.decoder.decoder_block1 = nn.Conv2d(6, 8, 3, 1, 1)
            self.decoder.ipt_blk1 = SimpleConvs()
            self.decoder.conv_out1 = nn.Sequential(nn.Conv2d(8 + 5, 1, 1))

        def to(self, _device):
            return self

    BiRefNet.__module__ = code.__name__
    load = mock.Mock(side_effect=lambda *_args, **_kwargs: BiRefNet(), code=code)
    monkeypatch.setattr("transformers.AutoModelForImageSegmentation.from_pretrained", load)
    return load


def _optimized(model, code):
    parts = {code.deform_conv2d is birefnet_cpu.deform_conv2d,
             isinstance(model.block.attn, birefnet_cpu.FusedWindowAttention),
             model.decoder.conv_out1[0].in_channels == 2}
    assert len(parts) == 1, "only some of the parts were replaced"
    return parts.pop()


def _pc(monkeypatch, system, machine):
    monkeypatch.setattr(saliency_openvino, "sys", types.SimpleNamespace(platform=system))
    monkeypatch.setattr(saliency_openvino, "platform", types.SimpleNamespace(machine=lambda: machine))


@pytest.mark.parametrize("device, system, machine, optimized", [
    ("cpu", "win32", "AMD64", True), ("cpu", "linux", "x86_64", True), ("cpu", "linux", "aarch64", False),
    ("cpu", "darwin", "arm64", False), ("cpu", "darwin", "x86_64", False), ("mps", "darwin", "arm64", False),
    ("cuda", "linux", "x86_64", False)])
def test_only_the_processor_of_an_x86_pc_is_optimized(read_model, monkeypatch, device, system, machine, optimized):
    _pc(monkeypatch, system, machine)
    monkeypatch.setattr(saliency_openvino, "why_not", lambda: "OpenVINO is not installed")
    monkeypatch.setattr(saliency_openvino, "_gave_up", False)
    scorer = SaliencyScorer(device=device)
    scorer.load()
    assert _optimized(scorer.model, read_model.code) is optimized


def test_a_model_that_cannot_be_adjusted_is_read_again_and_runs_as_it_is(read_model, monkeypatch, caplog):
    _pc(monkeypatch, "linux", "x86_64")
    monkeypatch.setattr(saliency_openvino, "why_not", lambda: "OpenVINO is not installed")
    monkeypatch.setattr(saliency_openvino, "_gave_up", False)
    adjusted = []

    def fail_halfway(model):
        adjusted.append(model)
        raise AttributeError("injected")

    monkeypatch.setattr(birefnet_cpu, "optimize_for_cpu", fail_halfway)
    scorer = SaliencyScorer(device="cpu")
    scorer.load()
    assert not _optimized(scorer.model, read_model.code)
    assert len(adjusted) == 1 and scorer.model is not adjusted[0]
    assert "injected" in caplog.text


def test_openvino_converts_the_original_model_and_a_failing_photo_gets_the_optimized_one(read_model, monkeypatch):
    _pc(monkeypatch, "linux", "x86_64")
    converted = []

    def convert(_device, _name, _resolution, read_torch_model):
        converted.append(_optimized(read_torch_model(), read_model.code))
        return mock.Mock(side_effect=RuntimeError("injected"))

    monkeypatch.setattr(saliency_openvino, "load", convert)
    monkeypatch.setattr(saliency_openvino, "_gave_up", False)
    scorer = SaliencyScorer(device="cpu", resolution=32)
    scorer.load()
    with pytest.raises(NotImplementedError):  # the stand-in cannot look at a photo
        scorer._forward(lambda: torch.zeros(1, 3, 32, 32))
    assert converted == [False] and _optimized(scorer.model, read_model.code)


def test_a_model_without_these_parts_is_left_alone():
    model = nn.Sequential(nn.Conv2d(3, 1, 1))
    birefnet_cpu.optimize_for_cpu(model)
    assert [type(m).__name__ for m in model.modules()] == ["Sequential", "Conv2d"]
