"""Keep photos channels-last in transformers' torchvision image processors.

Since transformers 5.21 they copy each image to channels-first memory, on which
the resize is about 6x slower for the same output.
Skipping the copy helps when a large image is downscaled a lot, not otherwise. Remove once
https://github.com/huggingface/transformers/issues/52315 is fixed in every supported release.
"""

from __future__ import annotations

from typing import Any


def keep_channels_last(processor: Any) -> Any:
    """Make ``processor.image_processor`` take opaque RGB photos without that copy.

    They are PIL images or channels-first uint8 tensors (``PhotoPixels.to_tensor``).

    Every other input, and any processor that does not use the stock torchvision
    ``process_image``, behaves as before. Returns ``processor``.
    """
    image_processor = getattr(processor, 'image_processor', None)
    cls = type(image_processor)
    original = getattr(cls, 'process_image', None)
    if getattr(original, '__qualname__', None) != 'TorchvisionBackend.process_image':
        return processor

    import torch
    from PIL import Image
    from torchvision.transforms.v2.functional import pil_to_tensor

    def process_image(self, image, *args, **kwargs):
        # Other modes and transparency need the RGB conversion; a device needs the move.
        if not args and kwargs.get('device') is None:
            if (isinstance(image, Image.Image) and image.mode == 'RGB'
                    and 'transparency' not in image.info):
                return pil_to_tensor(image)
            if (isinstance(image, torch.Tensor) and image.dtype == torch.uint8 and image.ndim == 3
                    and image.shape[0] == 3 and kwargs.get('input_data_format') is None):
                return image
        return original(self, image, *args, **kwargs)

    # A subclass, not an instance attribute: that one breaks repr() and to_dict().
    image_processor.__class__ = type(cls.__name__, (cls,), {
        '__module__': cls.__module__, '__qualname__': cls.__qualname__,
        'process_image': process_image,
    })
    return processor
