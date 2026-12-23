"""BiRefNet on OpenVINO: finds the subject faster than PyTorch on a processor.

Only for x86-64 Windows and Linux PCs scanning without a graphics card. The PyTorch model is
converted once and the copy is kept in ``pretrained_models/openvino``, in a folder named after
everything it depends on, so a change to any of it converts again. When anything goes wrong
here, :class:`~models.saliency_scorer.SaliencyScorer` carries on with the PyTorch model, which
:mod:`models.birefnet_cpu` makes cheaper.
"""

import contextlib
import gc
import logging
import os
import platform
import re
import shutil
import sys
import time
import uuid
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Optional

import torch
from packaging.version import Version
from torch import nn

from models.weights import pretrained_model_path
from utils.system_memory import release_freed_heap

logger = logging.getLogger("facet.saliency")

INSTALL_COMMAND = "pip install -r requirements.cpu.txt"
#: First openvino-telemetry that reads OPENVINO_TELEMETRY_OPTOUT (see library_telemetry.py).
TELEMETRY_WITH_OPTOUT = "2026.5.0"
#: Raise it when _convert changes what it writes: the copies made before are then stale.
CONVERSION = 2
MODEL_FILE = "model.xml"
UNFINISHED_PREFIX = "converting-"
UNFINISHED_KEPT_SECONDS = 24 * 3600

# One failure settles it for this process: no second warning, no second conversion.
_gave_up = False


def applies(device) -> bool:
    """Whether ``device`` is the processor of a PC this was made and measured for."""
    return (device == "cpu" and sys.platform in ("win32", "linux")
            and platform.machine().lower() in ("x86_64", "amd64"))


def why_not() -> Optional[str]:
    """What keeps such a PC from running OpenVINO, or None."""
    if not torch.backends.cpu.get_cpu_capability().startswith("AVX"):
        return "OpenVINO needs a processor with AVX2"
    try:
        version("openvino")
    except PackageNotFoundError:
        return f"OpenVINO is not installed ({INSTALL_COMMAND}, with Python 3.11 or newer)"
    try:
        telemetry = version("openvino-telemetry")
    except PackageNotFoundError:
        return None  # nothing there to send usage statistics
    if Version(telemetry) < Version(TELEMETRY_WITH_OPTOUT):
        return (f"openvino-telemetry {telemetry} cannot be told not to send usage statistics "
                f"({INSTALL_COMMAND})")
    return None


def give_up(reason) -> None:
    """Use PyTorch for the rest of this process, and say why once."""
    global _gave_up
    if not _gave_up:
        logger.warning("Finding subjects with PyTorch, slower than with OpenVINO: %s",
                       str(reason) or repr(reason))
    _gave_up = True


def load(device, model_name, resolution, read_torch_model) -> Optional["ConvertedBiRefNet"]:
    """The converted model, converting it first if need be, or None to use PyTorch.

    ``read_torch_model`` returns a fresh PyTorch model; it is only called to convert.
    """
    if _gave_up or not applies(device):
        return None
    try:
        reason = why_not()
        if reason:
            raise RuntimeError(reason)
        folder = _folder(model_name, resolution)
        ready = (folder / MODEL_FILE).is_file()
        if not ready:
            _convert(read_torch_model, resolution, folder)
            return_freed_memory()
        _clean_up(folder, replaced=not ready)
        return ConvertedBiRefNet(folder)
    except Exception as ex:
        give_up(ex)
    return_freed_memory()
    return None


def return_freed_memory():
    gc.collect()
    release_freed_heap()


def _folder(model_name, resolution) -> Path:
    """Where the copy for this model revision, resolution and pair of libraries belongs."""
    from transformers.utils import cached_file

    snapshot = Path(cached_file(model_name, "config.json")).parent
    if snapshot.parent.name != "snapshots":
        raise RuntimeError(f"{model_name} has no revision to recognise an outdated conversion by")
    # A model name can be a path, which must not lead out of Facet's own folder.
    name = re.sub(r"[^\w.-]+", "--", model_name)
    return _own(pretrained_model_path("openvino") / f"{name}-{resolution}"
                / f"{snapshot.name[:12]}-openvino{version('openvino')}-torch{torch.__version__}-{CONVERSION}")


def _own(path) -> Path:
    """``path``, or an error if it lies outside Facet's own folder, for example behind a link."""
    own = pretrained_model_path("openvino").resolve()
    if own not in path.resolve().parents:
        raise OSError(f"{path} leads outside {own}")
    return path


def _convert(read_torch_model, resolution, folder):
    """Write the converted model to ``folder``, which only appears once it is complete.

    There is no check for free memory: a run that converts and then finds subjects peaks at
    4.7 GiB for the whole process (working set, measured). That is 0.4 to 0.7 GiB more than one
    with PyTorch, but only once for each model and library version.
    """
    import openvino

    logger.info("Converting BiRefNet for OpenVINO. This is done once and can take a minute.")
    unfinished = folder.parent / f"{UNFINISHED_PREFIX}{uuid.uuid4().hex}"
    unfinished.mkdir(parents=True)
    try:
        images = torch.zeros(1, 3, resolution, resolution)
        model = read_torch_model()
        fold_last_layer(getattr(model, "decoder", None))
        with torch.no_grad():
            exported = torch.export.export(_SubjectMap(model).eval(), (images,), strict=False)
            # Without its size here, OpenVINO prepares for any photo size and needs 0.45 GiB more.
            converted = openvino.convert_model(exported, input=list(images.shape))
        # The checkpoint is fp16, so storing fp16 loses nothing.
        openvino.save_model(converted, unfinished / MODEL_FILE, compress_to_fp16=True)
        del converted, exported, model
        for path in unfinished.iterdir():
            with open(path, "rb+") as file:
                os.fsync(file.fileno())
        try:
            unfinished.rename(folder)
        except OSError:
            if not (folder / MODEL_FILE).is_file():  # else another process converted it meanwhile
                _delete(folder)
                unfinished.rename(folder)
    finally:
        with contextlib.suppress(OSError):
            _delete(unfinished)


def _clean_up(folder, replaced):
    """Delete what killed conversions left beside ``folder`` and, if ``replaced``, the copies it replaces.

    ``folder`` is complete, so whatever cannot be deleted is only reported: as a warning after a
    conversion, and quietly otherwise, because a scan can load the model again for every few photos.
    """
    for other in folder.parent.iterdir():
        try:
            if other.name.startswith(UNFINISHED_PREFIX):
                outdated = time.time() - other.stat().st_mtime >= UNFINISHED_KEPT_SECONDS
            else:
                outdated = replaced and other != folder
            if outdated:
                _delete(other)
        except FileNotFoundError:
            pass  # another process deleted it first
        except OSError as ex:
            logger.log(logging.WARNING if replaced else logging.DEBUG,
                       "Could not delete an outdated OpenVINO copy of the model: %s", ex)


def _delete(folder):
    """The model file goes first: without it a half-deleted copy is never taken for a complete one."""
    (_own(folder) / MODEL_FILE).unlink(missing_ok=True)
    shutil.rmtree(folder, ignore_errors=True)


def fold_last_layer(decoder):
    """Apply the decoder's last layer before its last upsampling instead of after it.

    The last layer mixes the upsampled features with the detail features of ``ipt_blk1`` into one
    channel (a 1x1 convolution), and upsampling treats channels alike, so mixing first gives the
    same sum. It spares a 240-channel map at full resolution, the memory peak of the whole model.
    A BiRefNet variant with another decoder is converted as it is.
    """
    details = getattr(decoder, "ipt_blk1", None)
    if type(details).__name__ != "SimpleConvs":
        return
    last, detail = decoder.conv_out1[0], details.conv_out
    channels = last.in_channels - detail.out_channels
    mix = nn.Conv2d(channels, 1, 1, bias=False)
    mix.weight = nn.Parameter(last.weight[:, :channels].detach().clone())
    mixed_detail = nn.Conv2d(detail.in_channels, 1, detail.kernel_size, detail.stride, detail.padding)
    detail_weight = last.weight[0, channels:, 0, 0].detach()
    mixed_detail.weight = nn.Parameter(torch.tensordot(detail_weight, detail.weight.detach(), 1).unsqueeze(0))
    mixed_detail.bias = nn.Parameter(detail_weight @ detail.bias.detach() + last.bias.detach())
    total = nn.Conv2d(2, 1, 1, bias=False)
    nn.init.ones_(total.weight)

    decoder.decoder_block1 = nn.Sequential(decoder.decoder_block1, mix)
    details.conv_out = mixed_detail
    decoder.conv_out1 = nn.Sequential(total)


class _SubjectMap(nn.Module):
    """BiRefNet's last output as probabilities, which is all the scorer reads."""

    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, images):
        return self.model(images)[-1].sigmoid()


class ConvertedBiRefNet:
    """The converted model. It takes one photo per call, and one call at a time (the caller's lock)."""

    def __init__(self, folder):
        import openvino

        try:
            compiled = openvino.Core().compile_model(str(folder / MODEL_FILE), "CPU", {
                # OpenVINO picks bf16 on processors that have it, which moves the scores.
                "INFERENCE_PRECISION_HINT": "f32",
                "PERFORMANCE_HINT": "LATENCY",
            })
        except Exception as ex:
            raise RuntimeError(f"{ex} (delete {folder} to convert the model again)") from ex
        self._request = compiled.create_infer_request()

    def __call__(self, images):
        return self._request.infer({0: images})[0]
