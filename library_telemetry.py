"""Switch off the usage statistics of the libraries Facet runs.

Importing this module sets the environment variables, so it has to come before
``huggingface_hub``, ``onnxruntime`` and ``openvino`` are imported: each reads its own only
once. An operator's own value is kept only when it clearly allows the statistics. Stdlib only, so
it costs nothing to import.
"""

import logging
import os

# The opposites of the words both libraries take for an opt-out (1, true, yes, on, in any case).
# Neither lists words for "off": they send with every other value, even "disabled" or an empty one.
ALLOWED = ("0", "false", "no", "off")


def _opt_out(variable, *allowed):
    """Set ``variable`` to 1, whatever it holds, unless that is one of ``allowed``."""
    if os.environ.get(variable, "").lower() not in allowed:
        os.environ[variable] = "1"


# Hugging Face libraries (huggingface_hub, transformers).
_opt_out("HF_HUB_DISABLE_TELEMETRY", *ALLOWED)
# ONNX Runtime's uploader on Linux and macOS (official builds, 1.29 and later).
_opt_out("ORT_DISABLE_TELEMETRY", *ALLOWED)
# OpenVINO reports every import and model conversion to Google Analytics through its
# openvino-telemetry package, which reads this since 2026.5.0 (models/saliency_openvino.py
# refuses an older one). It reads no words: only "1" is an opt-out.
_opt_out("OPENVINO_TELEMETRY_OPTOUT", "0")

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
