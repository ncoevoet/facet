"""Switch off the usage statistics of the libraries Facet runs.

Importing this module sets the environment variables, so it has to come before
``huggingface_hub`` and ``onnxruntime`` are imported: each reads its own only
once. An operator's own value is kept. Stdlib only, so it costs nothing to import.
"""

import logging
import os

# Hugging Face libraries (huggingface_hub, transformers).
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
# ONNX Runtime's uploader on Linux and macOS (official builds, 1.29 and later).
os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")

logger = logging.getLogger("facet.library_telemetry")


def disable_onnxruntime_telemetry() -> None:
    """Call ONNX Runtime's own switch; call this before creating a session.

    The Windows wheels on PyPI (checked up to 1.32) do not read
    ``ORT_DISABLE_TELEMETRY``. There this call is the only switch, and it covers
    the non-essential events only.
    """
    try:
        import onnxruntime

        onnxruntime.disable_telemetry_events()
    except Exception as ex:  # not installed, or the empty package an uninstall leaves
        logger.debug("ONNX Runtime telemetry switch not called: %s", ex)
