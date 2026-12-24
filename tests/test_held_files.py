"""A virus scanner that still reads a new file on Windows must not cost that file its final name."""

import io
import os

import pytest

torch = pytest.importorskip("torch")

from models import tagger, weights  # noqa: E402
from utils.fast_load import WarmModelLedger  # noqa: E402


def _download(folder, monkeypatch):
    monkeypatch.setattr("models.weights.urllib.request.urlopen",
                        lambda url, timeout=None: _Response(b"weights"))
    weights.download_weights("http://example/w.bin", folder / "w.bin")
    return folder / "w.bin"


def _text_vectors(folder, _monkeypatch):
    tagger._write_vectors(folder / "vectors.pt", "key", torch.ones(1, 2))
    return folder / "vectors.pt"


def _warm_models(folder, _monkeypatch):
    WarmModelLedger(str(folder / "warm.json")).add("clip")
    return folder / "warm.json"


class _Response(io.BytesIO):
    headers: dict = {}


def _hold(monkeypatch, times):
    """Refuse the first ``times`` replacements the way Windows does; returns the refused targets."""
    replace, refused = os.replace, []

    def held(source, target):
        if len(refused) < times:
            refused.append(target)
            raise PermissionError(13, "The file is being used by another process", str(source))
        return replace(source, target)
    monkeypatch.setattr(os, "replace", held)
    return refused


@pytest.mark.parametrize("write", [_download, _text_vectors, _warm_models])
def test_a_new_file_that_is_held_for_a_moment_still_gets_its_name(tmp_path, monkeypatch, write):
    monkeypatch.setattr("utils.held_files.HELD_SECONDS", 10, raising=False)
    refused = _hold(monkeypatch, 3)
    written = write(tmp_path, monkeypatch)
    assert len(refused) == 3
    assert list(tmp_path.iterdir()) == [written]


def test_a_file_that_stays_held_is_reported_and_leaves_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr("utils.held_files.HELD_SECONDS", 0, raising=False)
    refused = _hold(monkeypatch, 100)
    with pytest.raises(PermissionError):
        _download(tmp_path, monkeypatch)
    assert len(refused) == 1
    assert list(tmp_path.iterdir()) == []
