"""The tag vocabulary's text vectors are kept on disk and reused only when still valid."""

import logging
import os
import sys
import types

import pytest

torch = pytest.importorskip("torch")

from models import tagger  # noqa: E402

TEXTS = ("a photo of sea", "a photo of hills")
FILE_NAME = "tag_vectors_open_clip_ViT_L_14.pt"


class _Encoder(torch.nn.Module):
    def __init__(self, seed=0, buffer_dtype=torch.float32):
        super().__init__()
        torch.manual_seed(seed)
        self.table = torch.nn.Parameter(torch.randn(8, 4))
        # Zeros of float32 and int32 are the same bytes: only the dtype tells them apart.
        self.register_buffer("zeros", torch.zeros(4, dtype=buffer_dtype))
        self.calls = 0

    def encode_text(self, tokens):
        self.calls += 1
        return self.table[tokens]


def _tokenizer(offset=0):
    return lambda *_: lambda texts: torch.tensor([(len(t) + offset) % 8 for t in texts])


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    fake = types.ModuleType("open_clip")
    fake.__version__ = "1.0"
    monkeypatch.setitem(sys.modules, "open_clip", fake)
    monkeypatch.setattr(tagger, "_get_tokenizer", _tokenizer())
    monkeypatch.setattr(tagger, "pretrained_model_path", lambda name: tmp_path / name)
    return tmp_path


def _encode(model, texts=TEXTS):
    return tagger.encode_vocabulary(model, "ViT-L-14", "open_clip", "cpu", list(texts))


def _fresh(model, texts=TEXTS):
    return tagger.encode_text_prompts(model, "ViT-L-14", "open_clip", "cpu", list(texts))


def _stored(cache_dir):
    return torch.load(cache_dir / FILE_NAME, weights_only=True)


def _logged(caplog):
    """Levels above DEBUG that the tagger logged."""
    return [r.levelno for r in caplog.records
            if r.name == tagger.logger.name and r.levelno > logging.DEBUG]


def test_second_run_reads_the_stored_vectors(cache_dir, caplog):
    first = _encode(_Encoder())
    assert _logged(caplog) == []
    again = _Encoder()
    assert torch.equal(_encode(again), first)
    assert again.calls == 0
    assert [p.name for p in cache_dir.iterdir()] == [FILE_NAME]


@pytest.mark.parametrize("change", [
    "vocabulary", "order", "tokenizer", "weights", "dtype", "library", "torch", "revision", "part size"])
def test_a_changed_input_is_encoded_again(cache_dir, monkeypatch, change):
    _encode(_Encoder())
    model = _Encoder(seed=1 if change == "weights" else 0,
                     buffer_dtype=torch.int32 if change == "dtype" else torch.float32)
    texts = {"vocabulary": ("a photo of sea", "a photo of a forest"),
             "order": TEXTS[::-1]}.get(change, TEXTS)
    if change == "tokenizer":
        monkeypatch.setattr(tagger, "_get_tokenizer", _tokenizer(offset=1))
    elif change == "library":
        sys.modules["open_clip"].__version__ = "2.0"
    elif change == "torch":
        monkeypatch.setattr(torch, "__version__", "0.0")
    elif change == "revision":
        monkeypatch.setattr(tagger, "TEXT_VECTORS_REVISION", tagger.TEXT_VECTORS_REVISION + 1)
    elif change == "part size":
        monkeypatch.setattr(tagger, "TEXT_ENCODE_BATCH", tagger.TEXT_ENCODE_BATCH + 1)
    result = _encode(model, texts)
    assert model.calls == 1
    assert torch.equal(result, _fresh(model, texts))


def test_the_key_tells_devices_and_attention_masks_apart(cache_dir, monkeypatch):
    transformers = types.ModuleType("transformers")
    transformers.__version__ = "1.0"
    monkeypatch.setitem(sys.modules, "transformers", transformers)
    model = _Encoder()

    def key(device, mask):
        tokens = {"input_ids": torch.tensor([[1, 2]]), "attention_mask": torch.tensor([mask])}
        return tagger._vocabulary_key(model, "m", "transformers", device, tokens)

    assert key("cpu", [1, 1]) == key("cpu", [1, 1])
    assert key("cpu", [1, 1]) != key("cuda", [1, 1])
    assert key("cpu", [1, 1]) != key("cpu", [1, 0])


def test_apple_mps_is_not_cached(cache_dir, monkeypatch):
    monkeypatch.setattr(tagger, "_encode_tokens", lambda *_: torch.ones(2, 4))
    tagger.encode_vocabulary(_Encoder(), "ViT-L-14", "open_clip", "mps", list(TEXTS))
    assert list(cache_dir.iterdir()) == []


def _damage_vector_bytes(stored):
    stored["vectors"][0, 0] += 1


def _damage_shape(stored):
    stored["vectors"] = stored["vectors"][:1]
    stored["sha256"] = tagger._vector_digest(stored["vectors"])


def _damage_dtype(stored):
    stored["vectors"] = stored["vectors"].int()
    stored["sha256"] = tagger._vector_digest(stored["vectors"])


@pytest.mark.parametrize("damage", [_damage_vector_bytes, _damage_shape, _damage_dtype])
def test_wrong_vectors_under_the_right_key_are_encoded_again(cache_dir, caplog, damage):
    first = _encode(_Encoder())
    stored = _stored(cache_dir)
    damage(stored)
    torch.save(stored, cache_dir / FILE_NAME)
    model = _Encoder()
    assert torch.equal(_encode(model), first)
    assert model.calls == 1
    assert _logged(caplog) == [logging.WARNING]


@pytest.mark.parametrize("content", [None, [1, 2, 3], {"other": 1}])
def test_a_file_with_other_content_is_replaced(cache_dir, caplog, content):
    path = cache_dir / FILE_NAME
    if content is None:
        path.write_bytes(b"not a tensor file")
    else:
        torch.save(content, path)
    first = _encode(_Encoder())
    again = _Encoder()
    assert torch.equal(_encode(again), first)
    assert again.calls == 0
    assert _logged(caplog) == [logging.WARNING]


class _RunsOnLoad:
    def __init__(self, marker):
        self.marker = marker

    def __reduce__(self):
        return open, (str(self.marker), "w")


def test_a_cache_file_cannot_run_code(cache_dir):
    marker = cache_dir / "ran"
    torch.save(_RunsOnLoad(marker), cache_dir / FILE_NAME)
    assert torch.equal(_encode(_Encoder()), _fresh(_Encoder()))
    assert not marker.exists()


def _refuse(*_args, **_kwargs):
    raise PermissionError("refused")


def test_a_folder_that_may_not_be_written_only_costs_the_encode(cache_dir, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG, logger=tagger.logger.name)
    monkeypatch.setattr(tagger, "open", _refuse, raising=False)
    model = _Encoder()
    assert torch.equal(_encode(model), _fresh(_Encoder()))
    assert list(cache_dir.iterdir()) == []
    assert _logged(caplog) == []


def test_a_failed_rename_leaves_no_temporary_file(cache_dir, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG, logger=tagger.logger.name)
    monkeypatch.setattr(os, "replace", _refuse)
    assert torch.equal(_encode(_Encoder()), _fresh(_Encoder()))
    assert list(cache_dir.iterdir()) == []
    assert _logged(caplog) == []


def test_a_temporary_file_that_cannot_be_removed_is_not_an_error(cache_dir, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG, logger=tagger.logger.name)
    monkeypatch.setattr(os, "replace", _refuse)
    monkeypatch.setattr(os, "remove", _refuse)
    assert torch.equal(_encode(_Encoder()), _fresh(_Encoder()))
    assert _logged(caplog) == []


def test_a_key_that_cannot_be_built_only_costs_the_encode(cache_dir, caplog):
    del sys.modules["open_clip"].__version__
    assert torch.equal(_encode(_Encoder()), _fresh(_Encoder()))
    assert list(cache_dir.iterdir()) == []
    assert _logged(caplog) == [logging.WARNING]


def test_a_second_tagger_does_not_encode_the_vocabulary_again(cache_dir):
    config = types.SimpleNamespace(get_tag_vocabulary=lambda: {"sea": ["sea", "ocean"]},
                                   get_art_tags=set)

    def build(model):
        return tagger.CLIPTagger(model, "cpu", config=config, model_name="ViT-L-14")

    first = build(_Encoder())
    again = _Encoder()
    assert torch.equal(build(again).text_embeddings, first.text_embeddings)
    assert again.calls == 0


class _Recorder(_Encoder):
    def __init__(self):
        super().__init__()
        self.sizes = []

    def encode_text(self, tokens):
        self.sizes.append(len(tokens))
        return super().encode_text(tokens)


MANY = tuple(f"a photo of {'x' * n}" for n in range(8))


def test_a_long_list_is_encoded_in_parts(cache_dir, monkeypatch):
    whole = _fresh(_Encoder(), MANY)
    monkeypatch.setattr(tagger, "TEXT_ENCODE_BATCH", 3)
    for encode in (_fresh, _encode):
        model = _Recorder()
        assert torch.equal(encode(model, MANY), whole)
        assert model.sizes == [3, 3, 2]


def test_a_few_prompts_go_in_as_the_tokenizer_returned_them(cache_dir):
    tokens = object()
    assert list(tagger._token_parts("open_clip", "cpu", tokens, tagger.TEXT_ENCODE_BATCH)) == [tokens]


def test_siglip_and_apple_mps_still_take_the_whole_list(cache_dir, monkeypatch):
    monkeypatch.setattr(tagger, "TEXT_ENCODE_BATCH", 2)
    tokens = torch.arange(5)
    for backend, device in (("transformers", "cpu"), ("transformers", "cuda"), ("open_clip", "mps")):
        assert [len(part) for part in tagger._token_parts(backend, device, tokens, 5)] == [5], backend
    assert [len(part) for part in tagger._token_parts("open_clip", "cuda", tokens, 5)] == [2, 2, 1]


class _Batch(dict):
    def to(self, _device):
        return self


class _TextTower(_Encoder):
    def get_text_features(self, input_ids, attention_mask):
        return types.SimpleNamespace(pooler_output=self.encode_text(input_ids))


def test_siglip_vectors_are_written_and_read_back(cache_dir, monkeypatch):
    transformers = types.ModuleType("transformers")
    transformers.__version__ = "1.0"
    monkeypatch.setitem(sys.modules, "transformers", transformers)
    ids = _tokenizer()()
    monkeypatch.setattr(tagger, "_get_tokenizer", lambda *_: lambda texts, **_: _Batch(
        input_ids=ids(texts), attention_mask=torch.ones(len(texts))))

    def encode(model):
        return tagger.encode_vocabulary(model, "org/siglip", "transformers", "cpu", list(TEXTS))

    first = encode(_TextTower())
    again = _TextTower()
    assert torch.equal(encode(again), first)
    assert again.calls == 0
    assert [p.name for p in cache_dir.iterdir()] == ["tag_vectors_transformers_org_siglip.pt"]
