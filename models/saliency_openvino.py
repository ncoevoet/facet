"""BiRefNet on OpenVINO: finds the subject faster than PyTorch on a processor.

Only for x86-64 Windows and Linux PCs scanning without a graphics card. The PyTorch model is
converted once and the copy is kept in ``pretrained_models/openvino``, in a folder named after
everything it depends on, so a change to any of it converts again. Preparing that copy for the
processor takes OpenVINO several seconds at every load, so the result is kept inside the copy's
folder as well. When anything goes wrong here, :class:`~models.saliency_scorer.SaliencyScorer`
carries on with the PyTorch model, which :mod:`models.birefnet_cpu` makes cheaper.
"""

import contextlib
import gc
import hashlib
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

from models.weights import pretrained_model_path, sha256_file
from utils.cpu_limit import library_threads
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
# How long a virus scanner may hold a new file before its folder gets its name.
HELD_SECONDS = 10 if os.name == "nt" else 0
SETTINGS = {
    # OpenVINO picks bf16 on processors that have it, which moves the scores.
    "INFERENCE_PRECISION_HINT": "f32",
    "PERFORMANCE_HINT": "LATENCY",
}
PREPARED_PREFIX = "prepared-"
CHECKSUM_FILE = "sha256"
#: The prepared model takes about 0.6 GB. The rest is for the scan, which writes its database meanwhile.
PREPARED_NEEDS_FREE_BYTES = 2 * 1024 ** 3

# One failure settles it for this process: no second warning, no second conversion.
_gave_up = False
# The same for keeping a prepared model: each attempt writes about 0.6 GB.
_cannot_keep = False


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
    3.8 GiB for the whole process at 768 pixels and 4.7 at 1024 (working set, measured), but only
    once for each model, size and library version.
    """
    import openvino

    logger.info("Converting BiRefNet for OpenVINO. This is done once and can take a minute.")
    with _unfinished_folder(folder.parent) as unfinished:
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
                _rename(unfinished, folder, MODEL_FILE)


def _rename(unfinished, folder, needed):
    """Give ``unfinished`` its final name, unless another process finished ``folder`` meanwhile.

    ``needed`` is a file of every finished one; what Windows could not delete of a damaged one lacks it.
    Windows refuses a new name while a virus scanner still reads a new file in the folder.
    """
    give_up = time.monotonic() + HELD_SECONDS
    while True:
        try:
            unfinished.rename(folder)
            return
        except OSError as ex:
            if (folder / needed).is_file():
                return
            if not isinstance(ex, PermissionError) or time.monotonic() >= give_up:
                raise
            time.sleep(0.1)


@contextlib.contextmanager
def _unfinished_folder(parent):
    """A new folder in ``parent`` to write in and then rename. It is deleted if it is still there at the end."""
    folder = parent / f"{UNFINISHED_PREFIX}{uuid.uuid4().hex}"
    folder.mkdir(parents=True)
    try:
        yield folder
    finally:
        with contextlib.suppress(OSError):
            _delete(folder)


def _clean_up(folder, replaced):
    """Delete what killed conversions left and, if ``replaced``, the copies of this model that nothing reads any more.

    Those of its other sizes too: a folder name holds the revision and the library versions, so a copy with the name
    of ``folder`` is up to date. ``folder`` is complete, so whatever cannot be deleted is only reported: as a warning
    after a conversion, and quietly otherwise, because a scan can load the model again for every few photos.
    """
    model = folder.parent.name.rpartition("-")[0]
    for other in folder.parent.parent.glob("*/*"):
        size = other.parent.name.removeprefix(f"{model}-")
        if not size.isdecimal():
            continue
        try:
            if other.name.startswith(UNFINISHED_PREFIX):
                outdated = time.time() - other.stat().st_mtime >= UNFINISHED_KEPT_SECONDS
            else:
                outdated = replaced and other.name != folder.name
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
    for blob in folder.glob("*.blob"):
        _make_writable(blob)
    shutil.rmtree(folder, ignore_errors=True)


def _make_writable(blob):
    """OpenVINO writes its files read-only, and Windows does not delete those."""
    with contextlib.suppress(OSError):
        if not blob.is_symlink():
            blob.chmod(0o644)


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


def _settings() -> dict:
    """``SETTINGS``, and the number of threads where the process may not use every core."""
    threads = library_threads()
    return SETTINGS if threads is None else {**SETTINGS, "INFERENCE_NUM_THREADS": threads}


def _prepare(folder):
    """The model in ``folder``, ready to run on this processor."""
    import openvino

    core = openvino.Core()

    def compile_model(**cache):
        return core.compile_model(str(folder / MODEL_FILE), "CPU", {**_settings(), **cache})

    try:
        return _prepare_once(core, folder, compile_model)
    except Exception as ex:
        logger.debug("The prepared OpenVINO model cannot be kept or read: %s", ex)
    return compile_model()


def _prepare_once(core, folder, compile_model):
    """What an earlier load prepared, or else a newly prepared model that is kept for the next load.

    OpenVINO writes and reads the file itself, but it writes in place and runs a damaged file as
    it is. So it writes to an unfinished folder, and it only reads a file whose checksum is right.
    """
    prepared = _own(folder / f"{PREPARED_PREFIX}{_processor_and_settings(core)}")
    if _is_undamaged(prepared):
        compiled = compile_model(CACHE_DIR=str(prepared))
        if not compiled.get_property("LOADED_FROM_CACHE"):
            _delete(prepared)  # OpenVINO refused it and wrote another one in place
        return compiled

    for outdated in list(folder.glob(f"{PREPARED_PREFIX}*")):
        _delete(outdated)
    if _cannot_keep or prepared.exists() or shutil.disk_usage(folder).free < PREPARED_NEEDS_FREE_BYTES:
        return compile_model()
    with _unfinished_folder(folder.parent) as unfinished:
        compiled = compile_model(CACHE_DIR=str(unfinished))
        blobs = list(unfinished.iterdir())
        if blobs:  # else OpenVINO could not write it, for example because the disk is full
            _keep(blobs[0], prepared)
        return compiled


def _keep(blob, prepared):
    """Add the checksum of ``blob`` to its unfinished folder and give the folder its final name."""
    global _cannot_keep
    try:
        _make_writable(blob)
        (blob.parent / CHECKSUM_FILE).write_text(sha256_file(blob))
        _rename(blob.parent, prepared, CHECKSUM_FILE)
    except OSError as ex:
        if not (prepared / CHECKSUM_FILE).is_file():  # else another process kept its own meanwhile
            _cannot_keep = True
            logger.warning("Could not keep the subject model prepared for this processor. The scan goes on, "
                           "but each load of the model takes several seconds longer: %s", ex)


def _processor_and_settings(core) -> str:
    """A short name for what a prepared model depends on, besides what names the folder of its copy.

    OpenVINO splits the model's work by the number of threads (the end of RANGE_FOR_STREAMS)
    before it writes the file.
    """
    processor = [core.get_property("CPU", name)
                 for name in ("FULL_DEVICE_NAME", "OPTIMIZATION_CAPABILITIES", "RANGE_FOR_STREAMS")]
    return hashlib.sha256(repr((processor, _settings())).encode()).hexdigest()[:12]


def _is_undamaged(prepared) -> bool:
    try:
        [blob] = prepared.glob("*.blob")
        return (prepared / CHECKSUM_FILE).read_text() == sha256_file(blob)
    except (OSError, ValueError):
        return False


class ConvertedBiRefNet:
    """The converted model. It takes one photo per call, and one call at a time (the caller's lock)."""

    def __init__(self, folder):
        try:
            compiled = _prepare(folder)
        except Exception as ex:
            raise RuntimeError(f"{ex} (delete {folder} to convert the model again)") from ex
        self._request = compiled.create_infer_request()

    def __call__(self, images):
        return self._request.infer({0: images})[0]
