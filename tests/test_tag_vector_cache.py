"""The text vectors of the tag, moment, junk and distortion prompts are kept on disk and reused only when still valid."""

import logging
import os
import sys
import types

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from models import tagger  # noqa: E402
from models.distortion_classifier import (  # noqa: E402
    BUILTIN_ATTRIBUTES, DistortionClassifier, NEGATIVE_TEMPLATE, POSITIVE_TEMPLATE)
from models.prompt_scorer import build_prompt_matrix  # noqa: E402
from utils import held_files  # noqa: E402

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
    monkeypatch.setattr(held_files, "HELD_SECONDS", 0)
    return tmp_path


def _encode(model, texts=TEXTS, name="tag"):
    [vectors] = tagger.encode_vocabulary(model, "ViT-L-14", "open_clip", "cpu", name, [list(texts)])
    return vectors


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
    "vocabulary", "order", "tokenizer", "weights", "one late weight", "dtype", "library", "torch", "revision",
    "part size"])
def test_a_changed_input_is_encoded_again(cache_dir, monkeypatch, change):
    _encode(_Encoder())
    model = _Encoder(seed=1 if change == "weights" else 0,
                     buffer_dtype=torch.int32 if change == "dtype" else torch.float32)
    texts = {"vocabulary": ("a photo of sea", "a photo of a forest"),
             "order": TEXTS[::-1]}.get(change, TEXTS)
    if change == "one late weight":
        with torch.no_grad():
            model.table[-1, -1] += 1e-6
    elif change == "tokenizer":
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


def test_the_image_side_does_not_count(cache_dir):
    model = _Encoder()
    model.visual = torch.nn.Linear(2, 2)
    first = _encode(model)
    with torch.no_grad():
        model.visual.weight += 1
    assert torch.equal(_encode(model), first)
    assert model.calls == 1


@pytest.mark.parametrize("dtype", [torch.float16, torch.float32, torch.int64, torch.uint8, torch.bool])
@pytest.mark.parametrize("shape", [(), (3,), (5, 3), (4, 16)])
def test_every_value_moves_the_weight_sum(dtype, shape):
    value = torch.zeros(shape, dtype=dtype)
    zero = tagger._weight_sum(value)
    for index in np.ndindex(shape):
        changed = value.clone()
        changed[index] = 1
        assert tagger._weight_sum(changed) != zero, index


def test_a_swap_in_the_last_bytes_moves_the_weight_sum():
    first, swapped = (torch.tensor(v, dtype=torch.float16) for v in ([1, 2, 3], [3, 2, 1]))
    assert tagger._weight_sum(first) != tagger._weight_sum(swapped)


@pytest.mark.parametrize("dtype", [torch.float16, torch.bfloat16, torch.float32, torch.bool])
@pytest.mark.parametrize("view", [
    lambda base: base[1:9], lambda base: base[1:16].view(3, 5).T, lambda base: base[3:3]],
    ids=["offset", "transposed", "empty"])
def test_a_view_has_the_weight_sum_of_its_copy(dtype, view):
    value = view((torch.arange(20) % 3).to(dtype))
    assert tagger._weight_sum(value) == tagger._weight_sum(value.clone())


def test_the_key_tells_devices_and_attention_masks_apart(cache_dir, monkeypatch):
    transformers = types.ModuleType("transformers")
    transformers.__version__ = "1.0"
    monkeypatch.setitem(sys.modules, "transformers", transformers)
    model = _Encoder()

    def key(device, mask):
        tokens = {"input_ids": torch.tensor([[1, 2]]), "attention_mask": torch.tensor([mask])}
        return tagger._vocabulary_key(model, "m", "transformers", device, [tokens])

    assert key("cpu", [1, 1]) == key("cpu", [1, 1])
    assert key("cpu", [1, 1]) != key("cuda", [1, 1])
    assert key("cpu", [1, 1]) != key("cpu", [1, 0])


def test_apple_mps_is_not_cached(cache_dir, monkeypatch):
    monkeypatch.setattr(tagger, "_encode_tokens", lambda *args: torch.ones(args[-1], 4))
    vectors = tagger.encode_vocabulary(_Encoder(), "ViT-L-14", "open_clip", "mps", "moment", [["a"], ["b", "c"]])
    assert [len(part) for part in vectors] == [1, 2]
    assert list(cache_dir.iterdir()) == []


def test_each_vocabulary_has_its_own_file(cache_dir):
    names = ("tag", "moment", "junk")
    first = [_encode(_Encoder(), (f"a {name}", *TEXTS), name) for name in names]
    again = _Encoder()
    for name, vectors in zip(names, first):
        assert torch.equal(_encode(again, (f"a {name}", *TEXTS), name), vectors)
    assert again.calls == 0
    assert {p.name for p in cache_dir.iterdir()} == {f"{name}_vectors_open_clip_ViT_L_14.pt" for name in names}


class _BatchEncoder(_Encoder):
    """What is encoded together shifts each vector, as in a real text tower."""

    def encode_text(self, tokens):
        return super().encode_text(tokens) + tokens.sum() / 100


VOCABULARY = {"sea": ["sea", "a beach"], "empty": [], "hills": ["hills"]}


def _matrix(model, vocabulary=VOCABULARY, template="a photo of {desc}"):
    return build_prompt_matrix("moment", model, "ViT-L-14", "open_clip", "cpu", 4,
                               list(vocabulary), vocabulary, template)


def _label_by_label(vocabulary, template, seed=0):
    return np.concatenate([_fresh(_BatchEncoder(seed), [template.format(desc=d) for d in descriptions]).numpy()
                           for descriptions in vocabulary.values() if descriptions])


def test_prompts_are_stored_as_encoded_label_by_label(cache_dir):
    expected = _label_by_label(VOCABULARY, "a photo of {desc}")
    for model, calls in ((_BatchEncoder(), 2), (_BatchEncoder(), 0)):
        matrix, label_idx = _matrix(model)
        assert model.calls == calls
        assert matrix.dtype == np.float32 and matrix.tobytes() == expected.tobytes()
        assert label_idx.tolist() == [0, 0, 2]


@pytest.mark.parametrize("change, vocabulary, template, seed", [
    ("grouping", {"sea": ["sea"], "empty": [], "hills": ["a beach", "hills"]}, "a photo of {desc}", 0),
    ("vocabulary", {"sea": ["sea", "a harbour"], "empty": [], "hills": ["hills"]}, "a photo of {desc}", 0),
    ("template", VOCABULARY, "{desc}", 0),
    ("model", VOCABULARY, "a photo of {desc}", 1),
])
def test_changed_prompts_are_encoded_again(cache_dir, change, vocabulary, template, seed):
    _matrix(_BatchEncoder())
    model = _BatchEncoder(seed)
    matrix, _ = _matrix(model, vocabulary, template)
    assert model.calls == 2
    assert matrix.tobytes() == _label_by_label(vocabulary, template, seed).tobytes()


def test_distortion_prompts_are_encoded_once_with_the_same_vectors(cache_dir):
    phrases = list(BUILTIN_ATTRIBUTES.values())
    expected = _fresh(_BatchEncoder(), [template.format(a=phrase) for template in (POSITIVE_TEMPLATE, NEGATIVE_TEMPLATE)
                                        for phrase in phrases]).numpy()
    photo = np.array([0.3, -0.2, 0.9, 0.1], dtype=np.float32).tobytes()
    labels = []
    for model, calls in ((_BatchEncoder(), 1), (_BatchEncoder(), 0), (_BatchEncoder(seed=1), 1)):
        found = DistortionClassifier(model, "cpu", types.SimpleNamespace(config={}), "ViT-L-14", "open_clip", 4)
        assert model.calls == calls
        same = np.concatenate([found.pos_matrix, found.neg_matrix]).tobytes() == expected.tobytes()
        labels.append((same, found.classify(photo)))
    assert labels[0] == labels[1] and labels[0][0] and labels[0][1]
    assert not labels[2][0]   # another model
    assert [p.name for p in cache_dir.iterdir()] == ["distortion_vectors_open_clip_ViT_L_14.pt"]


def test_no_prompts_give_an_empty_matrix(cache_dir):
    matrix, label_idx = _matrix(_Encoder(), {"sea": []})
    assert matrix.shape == (0, 4) and label_idx.shape == (0,)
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


SIGLIP = ("org/siglip", "transformers")
SIGLIP_FILE = "tag_vectors_transformers_org_siglip.pt"


@pytest.fixture
def siglip_files(cache_dir, monkeypatch, tmp_path_factory):
    """The folder with the files of ``org/siglip``; empty, so that its weights are not found."""
    folder = tmp_path_factory.mktemp("snapshot")

    def cached_file(name, filename, local_files_only):
        assert (name, local_files_only) == ("org/siglip", True)
        if not (folder / filename).exists():
            raise OSError("not in the cache")
        return str(folder / filename)

    for name in ("transformers", "tokenizers"):
        module = types.ModuleType(name)
        module.__version__ = "1.0"
        monkeypatch.setitem(sys.modules, name, module)
    hub = types.ModuleType("transformers.utils")
    hub.cached_file = cached_file
    monkeypatch.setitem(sys.modules, "transformers.utils", hub)
    ids = _tokenizer()()
    monkeypatch.setattr(tagger, "_get_tokenizer", lambda *_: lambda texts, **_: _Batch(
        input_ids=ids(texts), attention_mask=torch.ones(len(texts))))
    return folder


def _download(folder):
    for name in ("config.json", "model.safetensors", "tokenizer.json"):
        (folder / name).write_text(name)
        os.utime(folder / name, (1000, 1000))


def _encode_siglip(model, texts=TEXTS):
    [vectors] = tagger.encode_vocabulary(model, *SIGLIP, "cpu", "tag", [list(texts)])
    return vectors


def _read_siglip(texts=TEXTS, device="cpu"):
    stored = tagger.stored_vocabulary(*SIGLIP, device, "tag", [list(texts)])
    return stored if stored is None else stored[0]


def test_siglip_vectors_are_written_and_read_back(cache_dir, siglip_files):
    first = _encode_siglip(_TextTower())
    again = _TextTower()
    assert torch.equal(_encode_siglip(again), first)
    assert again.calls == 0
    assert [p.name for p in cache_dir.iterdir()] == [SIGLIP_FILE]
    # Its files were not found: only the loaded weights can tell that the vectors are current.
    assert _read_siglip() is None
    other = _TextTower(seed=1)
    _encode_siglip(other)
    assert other.calls == 1


def test_the_files_of_a_model_stand_for_its_weights(siglip_files):
    _download(siglip_files)
    first = _encode_siglip(_TextTower())
    assert torch.equal(_read_siglip(), first)
    # The image side downloads this one after the text side was used.
    (siglip_files / "preprocessor_config.json").write_text("{}")
    assert torch.equal(_read_siglip(), first)


def _touch(path):
    os.utime(path, (2000, 2000))


@pytest.mark.parametrize("change", [
    lambda files, _: (files / "model.safetensors").write_text("other weights, with the time of now"),
    lambda files, _: _touch(files / "model.safetensors"),
    lambda files, _: _touch(files / "tokenizer.json"),
    lambda files, _: (files / "model-2.safetensors").write_text("x"),
    lambda _, patch: patch.setattr(sys.modules["transformers"], "__version__", "2.0"),
    lambda _, patch: patch.setattr(sys.modules["tokenizers"], "__version__", "2.0"),
    lambda _, patch: patch.setattr(torch, "__version__", "0.0"),
    lambda _, patch: patch.setattr(tagger, "TEXT_VECTORS_REVISION", tagger.TEXT_VECTORS_REVISION + 1),
], ids=["weights", "time of the weights", "tokenizer", "more weights", "transformers", "tokenizers", "torch", "revision"])
def test_other_files_or_code_are_encoded_again(siglip_files, monkeypatch, change):
    _download(siglip_files)
    _encode_siglip(_TextTower())
    change(siglip_files, monkeypatch)
    assert _read_siglip() is None
    model = _TextTower(seed=1)
    result = _encode_siglip(model)
    assert model.calls == 1
    assert torch.equal(_read_siglip(), result)


@pytest.mark.parametrize("texts", [TEXTS[::-1], TEXTS[:1], ("a photo of sea", "a photo of a forest")])
def test_another_vocabulary_is_encoded_again(siglip_files, texts):
    _download(siglip_files)
    _encode_siglip(_TextTower())
    assert _read_siglip(texts) is None
    model = _TextTower()
    result = _encode_siglip(model, texts)
    assert model.calls == 1
    assert torch.equal(_read_siglip(texts), result)


def test_vectors_of_another_device_do_not_count(siglip_files):
    _download(siglip_files)
    _encode_siglip(_TextTower())
    assert _read_siglip(device="cuda") is None   # half precision there
    assert _read_siglip(device="mps") is None


def test_a_scan_loads_the_text_half_only_for_a_new_vocabulary(siglip_files):
    _download(siglip_files)
    events = []

    class Manager:
        device, text_encoder_name = "cpu", "clip_text"

        def load_text_encoder(self):
            events.append("load")
            return {"model": _TextTower()}

        def unload_model(self, name):
            events.append(f"unload {name}")

    def order(vocabulary):
        config = types.SimpleNamespace(
            get_clip_config=lambda: {"backend": "transformers", "model_name": "org/siglip"},
            get_tag_vocabulary=lambda: vocabulary)
        vector = _TextTower().table.detach().numpy()[(len("a photo of hills") % 8)]
        return tagger.build_vision_tag_sorter(config, Manager()).sort("sea,hills", vector.tobytes())[0]

    vocabulary = {"sea": ["sea"], "hills": ["hills"]}
    assert order(vocabulary) == order(vocabulary) == "hills,sea"
    assert events == ["load", "unload clip_text"]
    assert order(vocabulary | {"boat": ["boat"]}) == "hills,sea"
    assert events == ["load", "unload clip_text"] * 2
