"""Make BiRefNet cheaper for PyTorch on the CPU, in time and in memory, without changing what it computes.

For the PCs :mod:`models.saliency_openvino` is for, when OpenVINO is missing or fails. BiRefNet's
code is downloaded with its weights, so the loaded model is adjusted instead of the code. Every
step is an identity up to float32 rounding; :func:`optimize_for_cpu` applies them, and leaves
alone any part a different BiRefNet variant does not have.
"""

import sys

import torch
import torch.nn.functional as F
from torch import nn
from torch.nn.modules.utils import _pair
from torchvision.ops import deform_conv2d as torchvision_deform_conv2d

from models.saliency_openvino import fold_last_layer

# Output rows of a deformable convolution computed at once: a 7x7 kernel over 64 channels
# samples 3136 values per output pixel, 0.8 GB for a whole 256x256 map.
BLOCK_ROWS = 64
# Rows per unit of work: grid_sample spreads the images of a batch over the threads, not the
# rows of one image.
TILE_ROWS = 8


def optimize_for_cpu(model):
    """Adjust a loaded BiRefNet in place."""
    code = sys.modules[type(model).__module__]
    if getattr(code, 'deform_conv2d', None) is torchvision_deform_conv2d:
        code.deform_conv2d = deform_conv2d
    for block in model.modules():
        if type(getattr(block, 'attn', None)).__name__ == 'WindowAttention':
            block.attn = FusedWindowAttention(block.attn)
    fold_last_layer(getattr(model, 'decoder', None))


def deform_conv2d(input, offset, weight, bias=None, stride=(1, 1), padding=(0, 0),
                  dilation=(1, 1), mask=None):
    """Drop-in for ``torchvision.ops.deform_conv2d``, which still runs anything but one group on CPU.

    torchvision samples the input one value at a time on a single CPU thread
    (pytorch/vision#6619); ``grid_sample`` is vectorised and runs on every core.
    """
    out_channels, channels, kernel_h, kernel_w = weight.shape
    points = kernel_h * kernel_w
    if input.device.type != 'cpu' or input.shape[1] != channels or offset.shape[1] != 2 * points:
        return torchvision_deform_conv2d(input, offset, weight, bias, stride, padding, dilation, mask)

    height, width = input.shape[-2:]
    out_h, out_w = offset.shape[-2:]
    (stride_h, stride_w), (pad_h, pad_w), (dilation_h, dilation_w) = map(_pair, (stride, padding, dilation))

    def positions(n):
        return torch.arange(n, dtype=input.dtype)

    # Where each kernel point (first axis) samples for each output row and column, before the offsets
    base_y = ((positions(kernel_h).repeat_interleave(kernel_w) * dilation_h - pad_h).view(points, 1, 1)
              + (positions(out_h) * stride_h).view(1, out_h, 1))
    base_x = ((positions(kernel_w).repeat(kernel_h) * dilation_w - pad_w).view(points, 1, 1)
              + (positions(out_w) * stride_w).view(1, 1, out_w))
    # An output pixel is the dot product of the kernel with its points x channels samples
    kernel = weight.permute(0, 2, 3, 1).reshape(out_channels, points * channels)

    out = input.new_empty(input.shape[0], out_channels, out_h, out_w)
    for i, image in enumerate(input):
        dy, dx = offset[i].view(points, 2, out_h, out_w).unbind(1)
        # Pixel positions in grid_sample's -1..1 units (align_corners=False)
        grid = torch.stack(((2 * (base_x + dx) + 1) / width - 1,
                            (2 * (base_y + dy) + 1) / height - 1), dim=-1)
        for top in range(0, out_h, BLOCK_ROWS):
            rows = slice(top, min(top + BLOCK_ROWS, out_h))
            height_tiles = _tile_rows(grid[:, rows])
            tiles, tile = height_tiles.shape[0] // points, height_tiles.shape[1]
            samples = F.grid_sample(image.expand(tiles * points, -1, -1, -1), height_tiles,
                                    mode='bilinear', padding_mode='zeros', align_corners=False)
            if mask is not None:
                samples *= _tile_rows(mask[i][:, rows]).unsqueeze(1)
            values = kernel @ samples.view(tiles, points * channels, tile * out_w)
            out[i, :, rows] = values.view(tiles, out_channels, tile, out_w).transpose(0, 1).flatten(1, 2)
    if bias is not None:
        out += bias.view(-1, 1, 1)
    return out


def _tile_rows(planes):
    """(points, rows, ...) cut into (tiles * points, rows per tile, ...)."""
    tile = TILE_ROWS if planes.shape[1] % TILE_ROWS == 0 else planes.shape[1]
    return planes.unflatten(1, (-1, tile)).transpose(0, 1).flatten(0, 1)


class FusedWindowAttention(nn.Module):
    """Swin's ``WindowAttention``, sharing its weights, on PyTorch's fused attention.

    The fused kernel works through the windows without storing their attention matrices.
    """

    def __init__(self, source):
        super().__init__()
        self.qkv, self.proj = source.qkv, source.proj
        self.num_heads, self.scale = source.num_heads, source.scale
        self.relative_position_bias_table = source.relative_position_bias_table
        self.register_buffer('relative_position_index', source.relative_position_index)

    def forward(self, x, mask=None):
        """``x``: (windows, tokens, channels); ``mask``: (windows of one image, tokens, tokens) or None."""
        windows, tokens, channels = x.shape
        q, k, v = self.qkv(x).view(windows, tokens, 3, self.num_heads, -1).permute(2, 0, 3, 1, 4)
        bias = (self.relative_position_bias_table[self.relative_position_index.view(-1)]
                .view(tokens, tokens, -1).permute(2, 0, 1).unsqueeze(0))
        if mask is not None:
            bias = bias + mask.unsqueeze(1)
            if len(bias) != windows:
                bias = bias.repeat(windows // len(bias), 1, 1, 1)
        bias = bias.contiguous()  # PyTorch before 2.8 skips the fused kernel for a permuted mask
        x = F.scaled_dot_product_attention(q, k, v, attn_mask=bias, scale=self.scale)
        return self.proj(x.transpose(1, 2).reshape(windows, tokens, channels))
