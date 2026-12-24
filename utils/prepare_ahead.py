"""Prepare the next batch on a worker thread while a CUDA GPU works on the current one."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, wait
from contextlib import contextmanager
import errno
import logging
import subprocess
import threading
from typing import Any

from PIL import UnidentifiedImageError

logger = logging.getLogger("facet.prepare_ahead")

WAIT_SLICE_SECONDS = 0.25


def wait_in_slices(future: Future) -> None:
    """Wait until ``future`` is done, in slices: an untimed wait blocks Ctrl-C on Windows."""
    while wait([future], timeout=WAIT_SLICE_SECONDS).not_done:
        pass


# The most RAM one batch prepared ahead may need; a batch that may need more is prepared in line.
MAX_EXTRA_BYTES = 512 * 1024 ** 2

# Saliency builds one photo as a Pillow image (4 bytes per pixel), the Qwen3 taggers read the kept
# pixels without a copy; the rest is reserve.
PIXEL_BYTES = 6

# With a transparent colour the processor blends the photo with white in Pillow: up to four images
# of 4 bytes per pixel and the copy above.
TRANSPARENT_PIXEL_BYTES = 22


def extra_bytes(prepared: Any, photos: Sequence[Any]) -> int:
    """Upper estimate of the RAM needed to prepare ``photos`` beside the batch ``prepared``.

    Twice the batch, held while the photos are joined, plus one photo's pixels. That needs a pass
    that brings every photo to one size (Facet's ``max_pixels`` for the Qwen3 taggers, a fixed
    resolution for saliency) and copies one photo at a time; Qwen2.5-VL does neither and gets no
    gate. After photos smaller than that size it may miss up to two batches' bytes, once.
    """
    tensors = prepared.values() if isinstance(prepared, dict) else [prepared]
    pixels = max(p.width * p.height * (TRANSPARENT_PIXEL_BYTES if 'transparency' in p.info else PIXEL_BYTES)
                 for p in photos)
    return 2 * sum(getattr(t, 'nbytes', 0) for t in tensors) + pixels


_noted_errors = 0

# ONNX Runtime passes on C++'s own text: ``bad allocation`` on Windows, ``std::bad_alloc`` on Linux.
# Windows says ``The paging file is too small`` when no more memory can be committed, and rawpy
# there says ``(12, 'Not enough space')``.
OUT_OF_MEMORY_TEXTS = ('memory', 'bad alloc', 'bad_alloc', 'paging file', "'not enough space'")

# Windows translates its texts: not enough memory (8 and 14), paging file too small (1455).
OUT_OF_MEMORY_WINERRORS = (8, 14, 1455)


def _is_out_of_memory(error: BaseException) -> bool:
    """Judged by type, number and text, never by a photo's path: a folder may be named ``Memory card``."""
    if isinstance(error, MemoryError):
        return True
    if isinstance(error, (ValueError, UnidentifiedImageError, subprocess.SubprocessError)):
        return False  # an unusable photo or a failed exiftool; the text may name the photo's path
    text = str(error)
    if isinstance(error, OSError):
        if error.errno == errno.ENOMEM or getattr(error, 'winerror', None) in OUT_OF_MEMORY_WINERRORS:
            return True
        text = error.strerror or text  # strerror leaves out the path
    return any(part in text.lower() for part in OUT_OF_MEMORY_TEXTS)


def _count_error(error: BaseException) -> bool:
    """Count ``error`` if it is a lack of memory, and say whether it is."""
    global _noted_errors
    out_of_memory = _is_out_of_memory(error)
    _noted_errors += out_of_memory
    _this_thread.noted = getattr(_this_thread, 'noted', 0) + out_of_memory
    return out_of_memory


def note_error(error: BaseException) -> None:
    """Count ``error`` if a step failed for lack of memory; that closes the gate of a running scan.

    Called where a step of a scan catches an error and goes on without the photo, the value or the model.
    Inside ``stop_at_out_of_memory`` it raises ``StoppedForRoom``, so it comes after any cleanup.
    """
    out_of_memory = _count_error(error)
    allowed = getattr(_this_thread, 'torch_errors', None)
    if (allowed is not None and isinstance(error, Exception)  # never in place of a Ctrl-C
            and (out_of_memory or _torch_memory_errors() > allowed)):
        _this_thread.torch_errors = None
        raise StoppedForRoom


class StoppedForRoom(BaseException):
    """Leaves a model pass at once; a ``BaseException`` so that no scorer takes it for a failed photo."""


_this_thread = threading.local()


@contextmanager
def stop_at_out_of_memory():
    """Leave the block with ``StoppedForRoom`` at the first out-of-memory error this thread notes in it.

    For a caller that can make room and run the block again, before a scorer retries with a smaller
    batch or gives up on a photo. Errors noted on other threads do not stop it. PyTorch's own count
    is read too, at every noted error and at the end: cuDNN can report a lack of memory as
    ``unable to find an engine``, and a scorer may note nothing.
    """
    allowed = _this_thread.torch_errors = _torch_memory_errors()
    try:
        yield
        if _torch_memory_errors() > allowed:
            raise StoppedForRoom
    except Exception as error:
        note_error(error)
        raise
    finally:
        _this_thread.torch_errors = None


def _torch_memory_errors() -> int:
    import torch
    return sum(torch.cuda.memory_stats(gpu).get('num_ooms', 0) for gpu in range(torch.cuda.device_count()))


def out_of_memory_errors(this_thread: bool = False) -> int:
    """The noted errors plus those PyTorch raised on any GPU, whoever caught them.

    ``this_thread`` leaves out what other threads noted, such as the one that decodes the next photos.
    """
    noted = getattr(_this_thread, 'noted', 0) if this_thread else _noted_errors
    return noted + _torch_memory_errors()


class AheadGate:
    """Whether a scan may still prepare batches ahead: a slower scan beats one that runs out of memory.

    It closes for the rest of the scan at the first out-of-memory error on a GPU or given to
    ``note_error``, when the system refuses the thread, and when ``free_bytes()`` (what is free
    beyond the scan's reserve) no longer covers the next batch.
    """

    def __init__(self, free_bytes: Callable[[], int]):
        self._free_bytes = free_bytes
        self._errors_before = out_of_memory_errors()
        self._open = True
        self._largest_need = 0

    @property
    def is_open(self) -> bool:
        if self._open and out_of_memory_errors() > self._errors_before:
            self.close("a step ran out of memory or a model did not load")
        return self._open

    @property
    def room(self) -> int:
        """RAM the scan leaves out of its decode-ahead budget: the largest need so far, 0 once closed."""
        return (self._largest_need or MAX_EXTRA_BYTES) if self.is_open else 0

    def allows(self, needed: int) -> bool:
        if needed > MAX_EXTRA_BYTES or not self.is_open:
            return False
        self._largest_need = max(self._largest_need, needed)
        if self._free_bytes() < needed:
            self.close("little RAM is left")
        return self._open

    def close(self, reason: str) -> None:
        if self._open:
            self._open = False
            logger.info("Batches are prepared one at a time for the rest of the scan: %s", reason)


class PrepareAhead:
    """``prepare(photos)`` for each batch in order; on CUDA one batch ahead, on one worker thread.

    ``take(i)`` returns ``prepare(batches[i])`` and then starts batch ``i + 1`` on the worker, so
    the caller runs its model on batch ``i`` meanwhile. A batch that was not prepared ahead is
    prepared inside its own ``take``, and so is one whose preparation failed on the worker: only
    an error on the calling thread comes out, from the ``take`` of its own batch.
    Inside ``stop_at_out_of_memory`` a lack of memory on the worker raises ``StoppedForRoom``
    instead, from the ``take`` of that batch or at the end of the block.

    ``prepare`` must stay on the CPU: the caller moves the result to its ``device``.

    A batch is prepared ahead only on a CUDA ``device`` and while the scan's ``gate`` allows it.
    On Apple MPS it would share memory with the models and the decoded photos, and on the CPU
    nothing is idle. Outside a scan there is no gate. No thread is created then.

    Leaving the ``with`` block waits for a batch still being prepared, then ends the thread.
    """

    def __init__(self, batches: Sequence[Any], prepare: Callable[[Any], Any], *, device: Any,
                 gate: AheadGate | None):
        self._batches = batches
        self._prepare = prepare
        self._gate = gate if str(device).startswith('cuda') else None
        self._executor: ThreadPoolExecutor | None = None
        self._ahead: tuple[int, Future] | None = None

    def __enter__(self) -> PrepareAhead:
        return self

    def take(self, index: int) -> Any:
        """The prepared batch ``index``; batch ``index + 1`` may start once this one is ready."""
        prepared = self._finished(index)
        if prepared is None:
            prepared = self._prepare(self._batches[index])
        if (self._gate is not None and index + 1 < len(self._batches)
                and self._gate.allows(extra_bytes(prepared, self._batches[index + 1]))):
            if self._executor is None:
                self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='facet-prepare')
            try:
                self._ahead = (index + 1, self._executor.submit(self._prepare, self._batches[index + 1]))
            except RuntimeError as error:  # the system refused the thread
                self._gate.close(f"no thread could be started ({error})")
        return prepared

    def _finished(self, index: int) -> Any:
        """What the worker prepared for batch ``index``, or None when it did not or failed."""
        ahead, self._ahead = self._ahead, None
        if ahead is None or ahead[0] != index:
            return None
        wait_in_slices(ahead[1])
        error = ahead[1].exception()
        if error is None:
            return ahead[1].result()
        logger.debug("Batch %d failed on the worker and is prepared in line: %r", index, error)
        note_error(error)
        return None

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        if self._executor is not None:
            self._executor.shutdown(wait=True, cancel_futures=True)
        if exc is not None:
            note_error(exc)
        if self._ahead is not None and not self._ahead[1].cancelled():  # started, but never taken
            error = self._ahead[1].exception()
            if error is not None and (exc is None or isinstance(exc, Exception)):
                note_error(error)
            elif error is not None:
                # Only counted, never raised in place of a Ctrl-C. A generator closed around this block
                # shows GeneratorExit, whatever error closed it, so that one is treated the same.
                _count_error(error)
