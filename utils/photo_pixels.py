"""A decoded photo as one RGB array: what a scan keeps of every photo of a chunk."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from utils._lazy import ensure_cv2
from utils.image_loading import bgr_to_gray

if TYPE_CHECKING:
    from PIL import Image

SWAP_ROWS = 256


class PhotoPixels:
    """The RGB pixels (3 bytes each) and Pillow's ``info`` of one decoded photo.

    Every form a pass needs is built on demand and equals, byte for byte, what the decode gave.
    A Pillow image takes 4 bytes per pixel, so a pass that needs one builds it for one photo at
    a time and drops it. ``info`` belongs to it: the model processors read the transparent
    colour of a PNG there. ``rgb`` is read only, because every pass reads the same one.
    """

    __slots__ = ('rgb', 'info', '_memory')

    def __init__(self, rgb: Any, info: Mapping | None = None):
        self._memory = rgb  # the same bytes, writable: PyTorch warns about a read-only array
        self.rgb = rgb.view()
        self.rgb.flags.writeable = False
        self.info = dict(info or {})

    @classmethod
    def from_bgr(cls, img_cv: Any, info: Mapping | None = None) -> PhotoPixels:
        """Takes ``img_cv`` over: its channels are swapped in place, a few rows at a time.

        A second full-size array would raise the peak of a decode with several workers.
        """
        cv2 = ensure_cv2()
        for top in range(0, img_cv.shape[0], SWAP_ROWS):
            rows = img_cv[top:top + SWAP_ROWS]
            rows[:] = cv2.cvtColor(rows, cv2.COLOR_BGR2RGB)
        return cls(img_cv, info)

    @property
    def width(self) -> int:
        return self.rgb.shape[1]

    @property
    def height(self) -> int:
        return self.rgb.shape[0]

    @property
    def size(self) -> tuple[int, int]:
        return self.width, self.height

    @property
    def nbytes(self) -> int:
        return self.rgb.nbytes

    def bgr(self) -> Any:
        """A new OpenCV array the caller may change."""
        cv2 = ensure_cv2()
        return cv2.cvtColor(self.rgb, cv2.COLOR_RGB2BGR)

    def gray(self) -> Any:
        """The gray plane, made from BGR like the decode's."""
        return bgr_to_gray(self.bgr())

    def to_pil(self) -> Any:
        """A new Pillow image the caller may change."""
        from PIL import Image
        image = Image.fromarray(self.rgb)
        image.info = dict(self.info)
        return image

    def to_tensor(self) -> Any:
        """The kept pixels themselves as a channels-first tensor: no copy, so never write to it."""
        import torch
        return torch.from_numpy(self._memory).permute(2, 0, 1)


def as_pil(photo: PhotoPixels | Image.Image) -> Image.Image:
    """``photo`` as a Pillow image: built from a ``PhotoPixels``, anything else unchanged."""
    return photo.to_pil() if isinstance(photo, PhotoPixels) else photo


def as_processor_image(photo: PhotoPixels | Image.Image) -> Any:
    """``photo`` for a transformers image processor, without a full-size copy where possible.

    The processors turn an opaque Pillow image into the same tensor. A transparent colour needs
    the Pillow image: a processor that converts to RGB blends it with white there.
    """
    if isinstance(photo, PhotoPixels) and 'transparency' not in photo.info:
        return photo.to_tensor()
    return as_pil(photo)
