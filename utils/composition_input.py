"""What SAMP-Net reads of a photo: the picture at the network's input size and a saliency map.

Kept apart from ``models.samp_net`` so the scan's decode workers can make both from the full
photo without importing torch.
"""

from typing import NamedTuple

import cv2
import numpy as np
from PIL import Image

IMAGE_SIZE = 224  # network input
# The authors shrink a picture six times before the saliency step; their pictures are about 1024 px.
# A fixed size gives a photo and its thumbnail the same map.
_SPECTRUM_LONG_EDGE = 1024 // 6


class CompositionInput(NamedTuple):
    """One photo as the network reads it. The map comes from the full photo, not from the picture."""

    picture: Image.Image
    saliency: np.ndarray

    @property
    def nbytes(self) -> int:
        """Bytes held: Pillow keeps 4 per RGB pixel."""
        return self.picture.width * self.picture.height * 4 + self.saliency.nbytes


def spectral_saliency(image: Image.Image) -> np.ndarray:
    """Spectral-residual saliency (Hou and Zhang, 2007) of an RGB image, as the network was trained on.

    Returns a float32 map of ``IMAGE_SIZE`` squared, clipped at its 95th percentile and scaled to 0-1.
    """
    scale = _SPECTRUM_LONG_EDGE / max(image.size)
    size = [max(1, round(edge * scale)) for edge in image.size]
    # Large photos shrink in two steps, which is faster; 4 leaves pictures of the authors' size exact.
    small = image.resize(size, Image.Resampling.BOX, reducing_gap=4.0)
    spectrum = np.fft.fft2(cv2.cvtColor(np.asarray(small), cv2.COLOR_RGB2GRAY))
    log_amplitude = np.log(np.abs(spectrum) + 1e-6)
    residual = log_amplitude - cv2.blur(log_amplitude, (3, 3))
    saliency = np.abs(np.fft.ifft2(np.exp(residual + 1j * np.angle(spectrum)))) ** 2
    saliency = cv2.resize(cv2.GaussianBlur(saliency, (9, 9), 2.5), (IMAGE_SIZE, IMAGE_SIZE))
    ceiling = np.quantile(saliency, 0.95)
    if ceiling > 0:
        saliency = np.minimum(saliency, ceiling)
        saliency = (saliency - saliency.min()) / ceiling
    return saliency.astype(np.float32)


def composition_input(image: Image.Image) -> CompositionInput:
    """Both network inputs of an RGB photo."""
    picture = image.resize((IMAGE_SIZE, IMAGE_SIZE), Image.Resampling.BILINEAR)
    return CompositionInput(picture, spectral_saliency(image))
