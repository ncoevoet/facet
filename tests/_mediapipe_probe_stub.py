"""One autouse stub of ``probe_runtime`` for every test module that runs the doctor.

The doctor's MediaPipe line must not depend on what the machine running the suite has
installed. A test module opts in with
``from tests._mediapipe_probe_stub import stub_mediapipe_probe  # noqa: F401`` (pytest collects a
fixture from the importing module's namespace, so ``autouse`` applies to that module only).
A test that wants another outcome re-patches ``analyzers.face_blendshapes.probe_runtime`` itself.
"""

from importlib.metadata import PackageNotFoundError

import pytest

STUB_RESULT = ("missing", "stubbed")


def _not_installed(name):
    raise PackageNotFoundError(name)


@pytest.fixture(autouse=True)
def stub_mediapipe_probe(monkeypatch):
    monkeypatch.setattr("analyzers.face_blendshapes.probe_runtime", lambda *a, **k: STUB_RESULT)
    monkeypatch.setattr("analyzers.face_blendshapes.version", _not_installed)
