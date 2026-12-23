"""Shared SigLIP (transformers) model loaders, one per tower.

A SigLIP checkpoint is two independent networks, and no caller runs both at the
same moment: a scan embeds photos (image tower), while tagging, moments, junk
and distortions encode prompts (text tower). In SigLIP 2 SO400M the text tower is
the larger half (1.32 of 2.12 GiB in fp16), so each is loaded on its own.

One place builds them so the scan's ModelManager, the single-pass scorer,
``tag_existing.py``, ``scripts/compute_aesthetic_clip.py`` and the viewer's search
(``api/routers/search.py``) run the same towers. On CUDA the weights are
materialised straight into fp16, avoiding the fp32 transient that
``from_pretrained`` + ``.half()`` allocated on the card. CPU and MPS keep the
checkpoint's own dtype (and need no ``torch`` import here). Search asks for fp32
on every device.
"""

from __future__ import annotations

from typing import Any

# Imported for its environment defaults: it keeps transformers' Hub kernels off.
import utils.device  # noqa: F401

# ``model_type`` of the full checkpoint -> transformers class of each tower. The
# fixed-resolution SigLIP 2 checkpoints carry the 'siglip' type.
_IMAGE_TOWERS = {'siglip2': 'Siglip2VisionModel', 'siglip': 'SiglipVisionModel'}
_TEXT_TOWERS = {'siglip2': 'Siglip2TextModel', 'siglip': 'SiglipTextModel'}


def _load_tower(model_name: str, device: str, towers: dict[str, str], feature_method: str,
                other_tower_keys: str, dtype=None):
    """Load one tower onto ``device`` in eval mode, callable through ``feature_method``.

    ``Siglip2Model.get_image_features`` / ``get_text_features`` only forward to their
    tower, so the method added here runs the same computation on the same weights.
    An architecture missing from ``towers`` is loaded whole: it has both methods.
    """
    import transformers

    kwargs: dict[str, Any] = {'trust_remote_code': True}
    if dtype is None and device == 'cuda':
        import torch
        dtype = torch.float16
    if dtype is not None:
        kwargs['dtype'] = dtype
    model_type = transformers.AutoConfig.from_pretrained(
        model_name, trust_remote_code=True).model_type
    if model_type in towers:
        base = getattr(transformers, towers[model_type])
        # Same class name: transformers looks some behaviour up by it.
        tower_class: Any = type(base.__name__, (base,), {
            feature_method: lambda self, **inputs: self(**inputs),
            # Without it every load logs the other tower's 400-odd tensors as a warning.
            '_keys_to_ignore_on_load_unexpected': [other_tower_keys, r'^logit_(scale|bias)$'],
        })
        model = tower_class.from_pretrained(model_name, **kwargs)
    else:
        model = transformers.AutoModel.from_pretrained(model_name, **kwargs)
    return model.to(device).eval()


def load_siglip_image_encoder(model_name: str, device: str):
    """The tower that embeds photos (``get_image_features``), without the text tower."""
    return _load_tower(model_name, device, _IMAGE_TOWERS, 'get_image_features', r'^text_model\.')


def load_siglip_text_encoder(model_name: str, device: str, dtype=None):
    """The tower that encodes prompts (``get_text_features``), without the image tower.

    ``dtype`` overrides the default: fp16 on CUDA, the checkpoint's own elsewhere.
    """
    return _load_tower(model_name, device, _TEXT_TOWERS, 'get_text_features', r'^vision_model\.',
                       dtype)
