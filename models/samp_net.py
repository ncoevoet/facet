"""SAMP-Net composition scorer: a score, and the pattern the network relied on most.

The network, its region pooling and the saliency input follow the authors' code, because the
published weights only mean something with exactly those: https://github.com/bcmi/
Image-Composition-Assessment-Dataset-CADB (SAMPNet/), used under this licence:

MIT License

Copyright (c) 2022 BCMI

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

import logging
import os
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
import torchvision.models as models
import torchvision.transforms as transforms
from PIL import Image

import licensing
from models.composition_patterns import COMPOSITION_PATTERNS
from models.weights import SAMP_NET_DEFAULT_PATH, download_weights, resolve_models_path

logger = logging.getLogger("facet.samp_net")

WEIGHTS_RELEASE_BASE_URL = "https://github.com/ncoevoet/facet/releases/download/model-weights-v1"
SAMPNET_WEIGHTS_URL = f"{WEIGHTS_RELEASE_BASE_URL}/samp_net.pth"
SAMPNET_WEIGHTS_SHA256 = "d3d02f36967734fd6f0d2770380a04b777b5cd800a9ba68d4ccc9656f6fef603"

_IMAGE_SIZE = 224     # network input
_FEATURE_SIZE = 7     # its ResNet-18 feature map
_SALIENCY_SIZE = 56   # the saliency map after two halvings
# The authors shrink a picture six times before the saliency step; their pictures are about 1024 px.
# A fixed size gives a photo and its thumbnail the same map.
_SPECTRUM_LONG_EDGE = 1024 // 6


def spectral_saliency(image: Image.Image) -> np.ndarray:
    """Spectral-residual saliency (Hou and Zhang, 2007) of an RGB image, as the network was trained on.

    Returns a float32 map of ``_IMAGE_SIZE`` squared, clipped at its 95th percentile and scaled to 0-1.
    """
    scale = _SPECTRUM_LONG_EDGE / max(image.size)
    size = [max(1, round(edge * scale)) for edge in image.size]
    # Large photos shrink in two steps, which is faster; 4 leaves pictures of the authors' size exact.
    small = image.resize(size, Image.Resampling.BOX, reducing_gap=4.0)
    spectrum = np.fft.fft2(cv2.cvtColor(np.asarray(small), cv2.COLOR_RGB2GRAY))
    log_amplitude = np.log(np.abs(spectrum) + 1e-6)
    residual = log_amplitude - cv2.blur(log_amplitude, (3, 3))
    saliency = np.abs(np.fft.ifft2(np.exp(residual + 1j * np.angle(spectrum)))) ** 2
    saliency = cv2.resize(cv2.GaussianBlur(saliency, (9, 9), 2.5), (_IMAGE_SIZE, _IMAGE_SIZE))
    ceiling = np.quantile(saliency, 0.95)
    if ceiling > 0:
        saliency = np.minimum(saliency, ceiling)
        saliency = (saliency - saliency.min()) / ceiling
    return saliency.astype(np.float32)


def _triangle_masks(size: int) -> list[torch.Tensor]:
    """Above and below the falling diagonal, which itself belongs to neither."""
    ones = torch.ones(size, size, dtype=torch.bool)
    return [ones.triu(1), ones.tril(-1)]


def _cross_masks(size: int) -> list[torch.Tensor]:
    """The left, bottom, top and right quarter between the two diagonals (diagonals included)."""
    ones = torch.ones(size, size, dtype=torch.bool)
    above, below = ones.triu().flip(-1), ones.tril().flip(-1)
    return [above.tril(), below.tril(), above.triu(), below.triu()]


def _center_mask(size: int) -> torch.Tensor:
    """The middle half of each side."""
    mask = torch.zeros(size, size, dtype=torch.bool)
    inside = slice(int(size / 4), int(size * 3 / 4))
    mask[inside, inside] = True
    return mask


def _grid_masks(size: int, rows: int, columns: int) -> list[torch.Tensor]:
    """The cells of a rows x columns grid; neighbours share a line when the size does not divide,
    as in adaptive average pooling."""
    masks = []
    for row in range(rows):
        for column in range(columns):
            mask = torch.zeros(size, size, dtype=torch.bool)
            mask[row * size // rows:-(-(row + 1) * size // rows),
                 column * size // columns:-(-(column + 1) * size // columns)] = True
            masks.append(mask)
    return masks


def _halves(size: int) -> tuple[list[torch.Tensor], list[torch.Tensor]]:
    """Top and bottom, then left and right; an odd middle line goes to the second half."""
    top = torch.zeros(size, size, dtype=torch.bool)
    top[:size // 2] = True
    return [top, ~top], [top.T, ~top.T]


def _feature_regions() -> list[torch.Tensor]:
    """The regions of each pattern on the feature map, in ``COMPOSITION_PATTERNS`` order."""
    size = _FEATURE_SIZE
    center = _center_mask(size)
    return [torch.stack(masks) for masks in (
        *_halves(size), _triangle_masks(size), [mask.flip(-1) for mask in _triangle_masks(size)],
        [center, ~center], _grid_masks(size, 2, 2), _cross_masks(size), _grid_masks(size, 3, 3))]


# Rows and columns of regions each pattern's convolution spans.
_PATTERN_LAYOUTS = [(2, 1), (1, 2), (2, 1), (2, 1), (2, 1), (2, 2), (2, 2), (3, 3)]
# Saliency values per region next to the 512 features.
_PATTERN_SALIENCY = [784, 784, 861, 861, 784, 784, 812, 324]


def _saliency_regions(saliency: torch.Tensor) -> list[torch.Tensor]:
    """The saliency values of each pattern's regions, one [B, values, regions] tensor per pattern."""
    size = _SALIENCY_SIZE
    flat = saliency.flatten(1)

    def pick(values, masks):
        return torch.stack([values[:, mask.flatten()] for mask in masks], dim=2)

    wide = F.max_pool2d(saliency, (1, 3), stride=(1, 2), padding=(0, 1))
    tall = F.max_pool2d(saliency, (3, 1), stride=(2, 1), padding=(1, 0))
    triangle = size * 3 // 4
    falling, rising = (F.adaptive_max_pool2d(side, triangle).flatten(1) for side in (saliency, saliency.flip(-1)))
    center = _center_mask(size)
    inside, outside = flat[:, center.flatten()], flat[:, ~center.flatten()]
    third = size // 3
    thirds = F.adaptive_max_pool2d(saliency, third * 3)
    return [
        torch.stack([half.flatten(1) for half in wide.chunk(2, dim=2)], dim=2),
        torch.stack([half.flatten(1) for half in tall.chunk(2, dim=3)], dim=2),
        pick(falling, _triangle_masks(triangle)),
        pick(rising, _triangle_masks(triangle)),
        torch.stack([inside, F.adaptive_max_pool1d(outside.unsqueeze(1), inside.shape[1]).squeeze(1)], dim=2),
        F.unfold(saliency, size // 2, stride=size // 2),
        pick(flat, _cross_masks(size)),
        F.unfold(thirds, third, stride=third),
    ]


class SAMPPModule(nn.Module):
    """Saliency-augmented multi-pattern pooling: one feature vector per pattern, summed by weight."""

    def __init__(self, in_channels: int = 512, out_channels: int = 1024):
        super().__init__()
        self.conv_list = nn.ModuleList(
            nn.Sequential(nn.Conv2d(in_channels + values, out_channels, layout, bias=False))
            for values, layout in zip(_PATTERN_SALIENCY, _PATTERN_LAYOUTS))
        # Averaging over regions is one constant matrix per pattern, which every device can multiply.
        for index, masks in enumerate(_feature_regions()):
            shares = masks.flatten(1).float()
            self.register_buffer(f'regions_{index}', (shares / shares.sum(1, keepdim=True)).T, persistent=False)

    def forward(self, feature_map, saliency, pattern_weights):
        features = feature_map.flatten(2)
        # The saliency map stays on its own device (the CPU) until its values are picked: Metal lacks
        # adaptive pooling between sizes that do not divide.
        picked = _saliency_regions(saliency)
        pooled = []
        for index, conv in enumerate(self.conv_list):
            regions = torch.cat([features @ getattr(self, f'regions_{index}'),
                                 picked[index].to(features.device)], dim=1)
            pooled.append(F.relu(conv(regions.unflatten(2, _PATTERN_LAYOUTS[index]))).flatten(1))
        return (torch.stack(pooled, dim=2) * F.softmax(pattern_weights, dim=1).unsqueeze(1)).sum(dim=2)


class SAMPNet(nn.Module):
    """Saliency-Augmented Multi-pattern Pooling Network, inference only (no dropout)."""

    def __init__(self):
        super().__init__()
        self.backbone = nn.Sequential(*list(models.resnet18(weights=None).children())[:-2])
        self.pattern_weight_layer = nn.Sequential(
            nn.AdaptiveAvgPool2d(1), nn.Identity(), nn.Flatten(1),
            nn.Linear(512, len(COMPOSITION_PATTERNS), bias=False))
        self.pattern_module = SAMPPModule()
        self.att_feature_layer = nn.Sequential(nn.Linear(1024, 512, bias=False), nn.ReLU())
        # Part of the checkpoint, which is loaded strictly; nothing reads the six attributes.
        self.att_pred_layer = nn.Sequential(nn.Linear(512, 6, bias=False))
        self.com_feature_layer = nn.Sequential(nn.Linear(1024, 512, bias=False), nn.ReLU())
        self.alpha_predict_layer = nn.Sequential(nn.Linear(1024, 2, bias=False), nn.Sigmoid())
        self.com_pred_layer = nn.Sequential(
            nn.Linear(1024, 1024, bias=False), nn.ReLU(), nn.Identity(),
            nn.Linear(1024, 512, bias=False), nn.ReLU(),
            nn.Linear(512, 5, bias=False), nn.Softmax(dim=1))

    def rate(self, feature_map, saliency):
        """Pattern weights and the shares of the scores 1 to 5 for a [B, 512, 7, 7] feature map."""
        pattern_weights = self.pattern_weight_layer(feature_map)
        for _ in range(2):
            saliency = F.max_pool2d(saliency, 3, stride=2, padding=1)
        pattern = self.pattern_module(feature_map, saliency, pattern_weights)
        attributes, composition = self.att_feature_layer(pattern), self.com_feature_layer(pattern)
        share = self.alpha_predict_layer(torch.cat([attributes, composition], dim=1))
        fused = torch.cat([share[:, :1] * attributes, share[:, 1:] * composition], dim=1)
        return pattern_weights, self.com_pred_layer(fused)

    def forward(self, images, saliency):
        """``images`` [B, 3, 224, 224] normalised, ``saliency`` [B, 1, 224, 224] on the CPU."""
        return self.rate(self.backbone(images), saliency)


class SAMPNetScorer:
    """Scores the composition of images with SAMP-Net.

    ``SAMPNetScorer().score('image.jpg')`` gives ``{'comp_score': 5.2, 'pattern': 'rule_of_thirds'}``.
    """

    def __init__(self, model_path: str | None = None, device: str | None = None):
        """``model_path`` defaults to the shared weights, ``device`` to ``get_device()``."""
        licensing.require('samp_net')
        from utils.device import get_device, is_device_available
        if device is None:
            device = get_device()
        self.device = device if is_device_available(device, torch_module=torch) else 'cpu'
        self.model_path = resolve_models_path(model_path or SAMP_NET_DEFAULT_PATH)
        self.transform = transforms.Compose([
            transforms.Resize((_IMAGE_SIZE, _IMAGE_SIZE)),
            transforms.ToTensor(),
            transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])
        ])
        self.model = self._load_model()

    def _download_weights(self):
        """Fetch the pinned SAMP-Net checkpoint if it is not already on disk.

        The download is checksum-verified and installed atomically by
        ``models.weights.download_weights``, so a 404 page, a truncated
        transfer or a substituted asset is discarded instead of being unpickled
        on the next run.
        """
        licensing.require('samp_net')
        if os.path.exists(self.model_path):
            return

        try:
            download_weights(SAMPNET_WEIGHTS_URL, Path(self.model_path),
                             sha256=SAMPNET_WEIGHTS_SHA256)
            logger.info("SAMP-Net download complete.")
        except Exception as e:
            licensing.reraise_if_refused()
            # Composition is one signal among many; ModelManager catches the
            # resulting None and the pass loop skips SAMP-Net, so a download
            # failure must not bring down the whole pipeline.
            logger.warning(
                "SAMP-Net weights unavailable (%s). Composition scoring will be skipped.",
                e,
            )
            logger.warning("  To enable, download manually from: %s", SAMPNET_WEIGHTS_URL)
            logger.warning("  and place the file at: %s", self.model_path)
            raise RuntimeError(
                "SAMP-Net weights download failed — see WARNING above for manual install."
            ) from e

    def _load_model(self):
        """Load the SAMP-Net checkpoint."""
        licensing.require('samp_net')
        self._download_weights()
        model = SAMPNet()
        try:
            logger.info("Loading SAMP-Net weights from %s...", self.model_path)
            # Strict: weights that do not fit the network would silently emit plausible-looking
            # but meaningless scores.
            model.load_state_dict(torch.load(self.model_path, map_location='cpu', weights_only=True))
            logger.info("SAMP-Net model loaded successfully")
        except Exception as e:
            raise RuntimeError(
                f"SAMP-Net checkpoint at {self.model_path} could not be loaded "
                f"({e}) - delete the file to re-download"
            ) from e
        return model.to(self.device).eval()

    @staticmethod
    def _to_rgb(image) -> Image.Image:
        """A PIL image, BGR numpy array or file path as an RGB PIL image."""
        if isinstance(image, str):
            image = Image.open(image)
        elif isinstance(image, np.ndarray):
            if len(image.shape) == 3 and image.shape[2] == 3:
                image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            image = Image.fromarray(image)
        elif not isinstance(image, Image.Image):
            raise ValueError(f"Unsupported image type: {type(image)}")
        return image if image.mode == 'RGB' else image.convert('RGB')

    def preprocess(self, image):
        """The [1, 3, 224, 224] network input of a PIL image, BGR numpy array or file path."""
        return self.transform(self._to_rgb(image)).unsqueeze(0).to(self.device)

    def score(self, image) -> dict:
        """``score_batch`` for one image."""
        return self.score_batch([image])[0]

    def score_batch(self, images: list) -> list[dict]:
        """Score PIL images, BGR numpy arrays or file paths.

        Returns one dict per image: ``comp_score`` (0-10) and ``pattern`` (the one the network
        weighted most, from ``COMPOSITION_PATTERNS``).
        """
        tensors, maps = [], []
        for image in map(self._to_rgb, images):
            tensors.append(self.preprocess(image))
            maps.append(torch.from_numpy(spectral_saliency(image))[None])
        with torch.no_grad():
            pattern_weights, shares = self.model(torch.cat(tensors), torch.stack(maps))
        ratings = shares.cpu() @ torch.arange(1.0, 6.0)
        return [{'comp_score': round((float(rating) - 1) / 4 * 10, 2),
                 'pattern': COMPOSITION_PATTERNS[int(strongest)]}
                for rating, strongest in zip(ratings, pattern_weights.argmax(dim=1))]


def create_samp_scorer(config) -> SAMPNetScorer | None:
    """
    Factory function to create SAMP-Net scorer from config.

    Args:
        config: ScoringConfig or dict with samp_net settings

    Returns:
        SAMPNetScorer instance or None if initialization fails
    """
    try:
        if hasattr(config, 'get_samp_net_config'):
            samp_config = config.get_samp_net_config()
        elif isinstance(config, dict):
            samp_config = config.get('samp_net', {})
        else:
            samp_config = {}

        model_path = samp_config.get('model_path', SAMP_NET_DEFAULT_PATH)
        from utils.device import get_device
        device = get_device()

        return SAMPNetScorer(model_path=model_path, device=device)
    except Exception as e:
        licensing.reraise_if_refused()
        logger.error("Failed to initialize SAMP-Net scorer: %s", e)
        return None
