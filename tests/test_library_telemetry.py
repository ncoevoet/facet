"""The usage statistics of Facet's libraries are switched off before they can be sent.

CI has neither torch nor onnxruntime, so the libraries are stubbed.
"""

import json
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

from tests._insightface_fake import install_fake_insightface

REPO = Path(__file__).resolve().parent.parent

# Runs in a clean interpreter: reports the variables as they are when the entry
# point first imports one of these libraries, or once it is imported if it never does.
PROBE = """
import importlib, json, os, sys

WATCHED = {"torch", "transformers", "huggingface_hub", "onnxruntime", "openvino", "insightface", "open_clip", "pyiqa"}


def report():
    print(json.dumps([os.environ.get(name) for name in sys.argv[2:]]))
    sys.stdout.flush()


class Probe:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in WATCHED:
            report()
            os._exit(0)


sys.meta_path.insert(0, Probe())
importlib.import_module(sys.argv[1])
report()
"""

SWITCHES = ("HF_HUB_DISABLE_TELEMETRY", "ORT_DISABLE_TELEMETRY", "OPENVINO_TELEMETRY_OPTOUT")

ENTRY_POINTS = [
    "facet", "viewer", "database", "calibrate", "tag_existing", "validate_db", "diagnostics",
    "api", "db", "config", "utils", "models",
]


def _probe(module, **operator):
    env = {k: v for k, v in os.environ.items() if k not in SWITCHES}
    env.update(operator)
    done = subprocess.run([sys.executable, "-c", PROBE, module, *SWITCHES], cwd=REPO, env=env,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("module", ENTRY_POINTS)
def test_entry_point_sets_every_variable_before_the_libraries(module):
    assert _probe(module) == ["1", "1", "1"]


def test_an_operators_own_value_is_kept():
    assert _probe("facet", **dict.fromkeys(SWITCHES, "0")) == ["0", "0", "0"]


@pytest.mark.parametrize("value", ["false", "OFF", "no"])
def test_a_word_that_allows_the_statistics_is_kept_where_words_are_read(value):
    assert _probe("library_telemetry", **dict.fromkeys(SWITCHES, value)) == [value, value, "1"]


@pytest.mark.parametrize("value", ["1", "true", "yes", "", "disabled"])
def test_every_other_value_becomes_the_opt_out_all_three_understand(value):
    """Hugging Face and ONNX Runtime send with an empty value or "disabled", OpenVINO even with "true"."""
    assert _probe("library_telemetry", **dict.fromkeys(SWITCHES, value)) == ["1", "1", "1"]


@pytest.fixture
def calls(monkeypatch):
    """Stub onnxruntime and insightface; record the switch and session creation in order."""
    log = []
    ort = types.ModuleType("onnxruntime")
    ort.__version__ = "0"
    ort.disable_telemetry_events = lambda: log.append("switch")
    ort.InferenceSession = object

    class FaceAnalysis:
        def __init__(self, allowed_modules, **kwargs):
            log.append("session")
            self.models = dict.fromkeys(allowed_modules)

        def prepare(self, **kwargs):
            pass

    install_fake_insightface(monkeypatch, FaceAnalysis)
    monkeypatch.setitem(sys.modules, "onnxruntime", ort)
    return log


def test_face_analyzer_switches_off_before_its_sessions(calls, monkeypatch):
    from analyzers.face import FaceAnalyzer
    from utils import fast_load

    monkeypatch.setattr(fast_load, "_told_changed", set())

    FaceAnalyzer(device="cpu", enable_blendshapes=False)

    assert calls == ["switch", "session"]
    assert fast_load._told_changed == set()


def test_doctor_switches_off_as_it_imports_onnxruntime(calls):
    import diagnostics

    assert diagnostics._import_onnxruntime()[1] is None
    assert calls == ["switch"]


@pytest.mark.parametrize("broken", [None, types.ModuleType("onnxruntime")], ids=["absent", "empty package"])
def test_the_switch_tolerates_a_missing_onnxruntime(monkeypatch, broken):
    from library_telemetry import disable_onnxruntime_telemetry

    monkeypatch.setitem(sys.modules, "onnxruntime", broken)

    disable_onnxruntime_telemetry()


def test_every_session_creator_calls_the_switch_first():
    # testdb/ and tests/ are not shipped entry points.
    files = [p for d in ("analyzers", "api", "faces", "models", "optimization", "processing", "utils", "scripts")
             for p in (REPO / d).rglob("*.py")] + list(REPO.glob("*.py"))
    creators = {}
    for path in files:
        source = path.read_text(encoding="utf-8")
        positions = [source.find(c) for c in ("FaceAnalysis(", "ort.InferenceSession(", "= InferenceSession(")]
        if any(p >= 0 for p in positions):
            creators[path.relative_to(REPO).as_posix()] = (source, min(p for p in positions if p >= 0))

    assert set(creators) == {"diagnostics.py", "utils/fast_load.py"}
    # diagnostics.py gets its module from _import_onnxruntime, which the test above covers.
    del creators["diagnostics.py"]
    for name, (source, position) in creators.items():
        assert "    disable_onnxruntime_telemetry()\n" in source[:position], name


@pytest.mark.cross_file
def test_angular_cli_analytics_is_off():
    config = json.loads((REPO / "client" / "angular.json").read_text(encoding="utf-8"))

    assert config["cli"]["analytics"] is False
