"""Tests for the pluggable VLM backend (local | ollama | openai_compatible).

Covers backend selection, request shaping for the two remote backends (mocked
HTTP transport — no real network), error surfacing, the remote-backed VLMTagger
delegation, and the resolve_vlm_config un-gate on low-VRAM profiles.
"""

import base64
import io
import json
import random
import re
from pathlib import Path
from unittest import mock

import pytest

import PIL.Image

from models import vlm_backend as vb


def _image():
    return PIL.Image.new("RGB", (4, 4), color=(10, 20, 30))


class _FakeResponse:
    def __init__(self, payload):
        self._body = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _capture_urlopen(recorder, response_payload):
    def _fake(request, timeout=None):
        recorder["request"] = request
        recorder["timeout"] = timeout
        return _FakeResponse(response_payload)

    return _fake


# --- Backend selection -----------------------------------------------------

class TestBackendSelection:
    def test_default_is_local(self):
        assert vb.vlm_backend_type({}) == vb.BACKEND_LOCAL
        assert vb.vlm_backend_type(None) == vb.BACKEND_LOCAL

    def test_local_returns_none(self):
        assert vb.create_vlm_backend({}) is None
        assert vb.create_vlm_backend({"vlm_backend": {"type": "local"}}) is None

    def test_ollama_selection(self):
        backend = vb.create_vlm_backend({
            "vlm_backend": {"type": "ollama",
                            "ollama": {"base_url": "http://host:11434", "model": "qwen2.5vl"}}
        })
        assert isinstance(backend, vb.OllamaBackend)
        assert backend.base_url == "http://host:11434"
        assert backend.model == "qwen2.5vl"

    def test_openai_selection(self):
        backend = vb.create_vlm_backend({
            "vlm_backend": {"type": "openai_compatible",
                            "openai_compatible": {"base_url": "http://host:1234/v1",
                                                  "api_key": "sk-x", "model": "m"}}
        })
        assert isinstance(backend, vb.OpenAICompatibleBackend)
        assert backend.base_url == "http://host:1234/v1"
        assert backend.api_key == "sk-x"
        assert backend.model == "m"

    def test_unknown_type_raises(self):
        with pytest.raises(vb.VLMBackendError):
            vb.create_vlm_backend({"vlm_backend": {"type": "nope"}})

    def test_missing_model_raises(self):
        with pytest.raises(vb.VLMBackendError):
            vb.create_vlm_backend({"vlm_backend": {"type": "ollama",
                                                   "ollama": {"base_url": "http://h:1"}}})

    def test_bad_url_scheme_raises(self):
        with pytest.raises(vb.VLMBackendError):
            vb.create_vlm_backend({"vlm_backend": {"type": "ollama",
                                                   "ollama": {"base_url": "ftp://h", "model": "m"}}})


# --- Ollama request shaping ------------------------------------------------

class TestOllamaRequest:
    def test_generate_shapes_request(self):
        backend = vb.OllamaBackend("http://host:11434/", "qwen2.5vl", timeout=90)
        recorder = {}
        with mock.patch.object(vb.urllib_request, "urlopen",
                               _capture_urlopen(recorder, {"response": "  a red cat  "})):
            out = backend.generate(_image(), "Describe this.", max_new_tokens=42)

        assert out == "a red cat"
        request = recorder["request"]
        assert request.full_url == "http://host:11434/api/generate"
        assert recorder["timeout"] == 90
        body = json.loads(request.data)
        assert body["model"] == "qwen2.5vl"
        assert body["prompt"] == "Describe this."
        assert body["stream"] is False
        assert body["think"] is False
        assert body["options"]["num_predict"] == 42
        assert len(body["images"]) == 1
        # the image is valid base64 of a JPEG
        assert base64.b64decode(body["images"][0])[:2] == b"\xff\xd8"


# --- OpenAI-compatible request shaping -------------------------------------

class TestOpenAIRequest:
    def test_generate_shapes_request_with_auth(self):
        backend = vb.OpenAICompatibleBackend("http://host:1234/v1", "sk-secret", "vlm-model", timeout=77)
        recorder = {}
        payload = {"choices": [{"message": {"content": " a dog "}}]}
        with mock.patch.object(vb.urllib_request, "urlopen",
                               _capture_urlopen(recorder, payload)):
            out = backend.generate(_image(), "Caption it.", max_new_tokens=64)

        assert out == "a dog"
        request = recorder["request"]
        assert request.full_url == "http://host:1234/v1/chat/completions"
        # urllib capitalizes header keys
        assert request.headers["Authorization"] == "Bearer sk-secret"
        body = json.loads(request.data)
        assert body["model"] == "vlm-model"
        assert body["max_tokens"] == 64
        # OpenAI rejects fields it does not know, so no switch for thinking is sent
        assert set(body) == {"model", "messages", "max_tokens", "temperature"}
        content = body["messages"][0]["content"]
        assert content[0] == {"type": "text", "text": "Caption it."}
        assert content[1]["type"] == "image_url"
        assert content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")

    def test_no_api_key_omits_auth_header(self):
        backend = vb.OpenAICompatibleBackend("http://host/v1", "", "m")
        recorder = {}
        with mock.patch.object(vb.urllib_request, "urlopen",
                               _capture_urlopen(recorder, {"choices": []})):
            out = backend.generate(_image(), "p", 8)
        assert out == ""
        assert "Authorization" not in recorder["request"].headers


# --- Size of the sent picture ----------------------------------------------

_REMOTE_CONFIGS = {
    "ollama": {"type": "ollama", "ollama": {"base_url": "http://h:1", "model": "m"}},
    "openai_compatible": {"type": "openai_compatible",
                          "openai_compatible": {"base_url": "http://h:1/v1", "model": "m"}},
}


def _sent_picture(request):
    body = json.loads(request.data)
    if "images" in body:
        encoded = body["images"][0]
    else:
        encoded = body["messages"][0]["content"][1]["image_url"]["url"].split(",", 1)[1]
    return PIL.Image.open(io.BytesIO(base64.b64decode(encoded)))


@pytest.mark.parametrize("backend", _REMOTE_CONFIGS)
class TestSentPictureSize:
    def _send(self, backend, ask):
        tagger = vb.create_remote_vlm_tagger({"vlm_backend": _REMOTE_CONFIGS[backend]}, None)
        recorder = {}
        answer = {"response": "lake", "choices": [{"message": {"content": "lake"}}]}
        with mock.patch.object(vb.urllib_request, "urlopen", _capture_urlopen(recorder, answer)):
            ask(tagger)
        return _sent_picture(recorder["request"])

    @pytest.mark.parametrize("ask", [
        lambda tagger, image: tagger.tag_batch([image]),
        lambda tagger, image: tagger.generate(image, "Describe this photo.", max_new_tokens=100),
    ], ids=["tags", "caption"])
    @pytest.mark.parametrize("size", [(3120, 2080), (2080, 3120)])
    def test_a_large_photo_is_reduced_to_the_local_limit(self, backend, ask, size):
        from models.vlm_tagger import DEFAULT_MAX_PIXELS

        sent = self._send(backend, lambda tagger: ask(tagger, PIL.Image.new("RGB", size)))

        width, height = sent.size
        assert 0.99 * DEFAULT_MAX_PIXELS < width * height <= DEFAULT_MAX_PIXELS
        assert width / height == pytest.approx(size[0] / size[1], rel=0.01)

    def test_decoded_pixels_and_other_modes_are_reduced(self, backend):
        np = pytest.importorskip("numpy")
        from models.vlm_tagger import DEFAULT_MAX_PIXELS
        from utils.photo_pixels import PhotoPixels

        for photo in (PhotoPixels(np.zeros((1200, 1800, 3), np.uint8)), PIL.Image.new("P", (1800, 1200)),
                      PIL.Image.new("RGBA", (1800, 1200))):
            sent = self._send(backend, lambda tagger, photo=photo: tagger.tag_batch([photo]))
            assert sent.width * sent.height <= DEFAULT_MAX_PIXELS

    def test_a_small_photo_keeps_its_size(self, backend):
        sent = self._send(backend, lambda tagger: tagger.tag_batch([PIL.Image.new("RGB", (640, 427))]))
        assert sent.size == (640, 427)


# --- Error surfacing -------------------------------------------------------

class TestErrorSurfacing:
    def test_transport_error_becomes_backend_error(self):
        from urllib import error as urllib_error

        backend = vb.OllamaBackend("http://host:11434", "m")

        def _boom(request, timeout=None):
            raise urllib_error.URLError("connection refused")

        with mock.patch.object(vb.urllib_request, "urlopen", _boom):
            with pytest.raises(vb.VLMBackendError):
                backend.generate(_image(), "p", 10)


# --- Remote-backed VLMTagger delegation ------------------------------------

class _StubBackend(vb.VLMBackend):
    def __init__(self, text=None, error=None):
        self.text = text
        self.error = error
        self.calls = []

    def generate(self, image, prompt, max_new_tokens):
        self.calls.append((prompt, max_new_tokens))
        if self.error is not None:
            raise self.error
        return self.text


class TestRemoteTagger:
    def test_create_remote_tagger_local_is_none(self):
        assert vb.create_remote_vlm_tagger({}, None) is None

    def test_create_remote_tagger_misconfigured_returns_none(self):
        assert vb.create_remote_vlm_tagger(
            {"vlm_backend": {"type": "ollama", "ollama": {"base_url": "http://h:1"}}}, None) is None

    def test_create_remote_tagger_builds_backed_tagger(self):
        tagger = vb.create_remote_vlm_tagger(
            {"vlm_backend": {"type": "ollama",
                             "ollama": {"base_url": "http://h:1", "model": "m"}}}, None)
        assert tagger is not None
        assert tagger.backend is not None
        tagger.load()
        assert tagger.model is None

    def test_generate_delegates_to_backend(self):
        from models.vlm_tagger import VLMTagger

        stub = _StubBackend(text="a sunset over the sea")
        tagger = VLMTagger({}, None, backend=stub)
        assert tagger.generate(_image(), "Describe.", max_new_tokens=100) == "a sunset over the sea"
        assert stub.calls == [("Describe.", 100)]

    def test_tag_batch_parses_backend_text(self):
        from models.vlm_tagger import VLMTagger

        stub = _StubBackend(text="cat, dog")
        tagger = VLMTagger({}, None, backend=stub)
        assert tagger.tag_batch([_image()], max_tags=5) == [["cat", "dog"]]

    def test_tag_batch_isolates_per_image_failure(self):
        from models.vlm_tagger import VLMTagger

        stub = _StubBackend(error=vb.VLMBackendError("down"))
        tagger = VLMTagger({}, None, backend=stub)
        assert tagger.tag_batch([_image(), _image()], max_tags=5) == [[], []]


# --- resolve_vlm_config un-gates remote on low-VRAM profiles ---------------

_LEGACY_LOCAL = {"models": {"vram_profile": "legacy",
                            "profiles": {"legacy": {"tagging_model": "clip"}}}}
_LEGACY_REMOTE = {
    "models": {"vram_profile": "legacy", "profiles": {"legacy": {"tagging_model": "clip"}}},
    "vlm_backend": {"type": "ollama", "ollama": {"base_url": "http://h:1", "model": "m"}},
}


class TestResolveVlmConfigUngate:
    def test_local_legacy_returns_none(self):
        from api.model_cache import resolve_vlm_config

        with mock.patch("api.config._FULL_CONFIG", _LEGACY_LOCAL), \
                mock.patch("api.model_cache._resolved_profile", None):
            assert resolve_vlm_config() is None

    def test_remote_legacy_is_truthy(self):
        from api.model_cache import resolve_vlm_config

        with mock.patch("api.config._FULL_CONFIG", _LEGACY_REMOTE), \
                mock.patch("api.model_cache._resolved_profile", None):
            assert resolve_vlm_config()


class TestConfigHidesVlmFeatures:
    def _features(self, client, full_config):
        import api.model_cache

        with mock.patch("api.config._FULL_CONFIG", full_config), \
                mock.patch("api.model_cache._resolved_profile", None):
            features = client.get("/api/config").json()["features"]
            assert api.model_cache._resolved_profile is None
        return features

    def test_local_legacy_hides_captions_and_vlm_critique(self, edition_client):
        features = self._features(edition_client, _LEGACY_LOCAL)
        assert features["show_captions"] is False
        assert features["show_vlm_critique"] is False

    def test_remote_backend_keeps_captions(self, edition_client):
        assert self._features(edition_client, _LEGACY_REMOTE)["show_captions"] is True

    def test_unresolved_auto_keeps_captions_without_probing(self, edition_client):
        auto = {"models": {"vram_profile": "auto", "profiles": {}}}
        assert self._features(edition_client, auto)["show_captions"] is True


# --- Qwen2.5-VL batched generation must left-pad for correct decoding ------

class _FakeTokenizer:
    def __init__(self):
        self.pad_token_id = 0
        self.padding_side = "right"


class _FakeQwen25Processor:
    def __init__(self, captured_padding_sides, seq_len, batch_size):
        self.tokenizer = _FakeTokenizer()
        self._captured = captured_padding_sides
        self._seq_len = seq_len
        self._batch_size = batch_size

    def apply_chat_template(self, messages, tokenize=False, add_generation_prompt=True):
        return "prompt text"

    def __call__(self, text, images, return_tensors, padding):
        import torch
        self._captured.append(self.tokenizer.padding_side)
        return {
            "input_ids": torch.zeros((self._batch_size, self._seq_len), dtype=torch.long),
            "attention_mask": torch.ones((self._batch_size, self._seq_len), dtype=torch.long),
        }

    def decode(self, ids, skip_special_tokens=True):
        return "cat, dog"


class _FakeQwen25Model:
    device = "cpu"

    def __init__(self, seq_len, batch_size, new_tokens):
        self._seq_len = seq_len
        self._batch_size = batch_size
        self._new_tokens = new_tokens

    def generate(self, **kwargs):
        import torch
        return torch.zeros((self._batch_size, self._seq_len + self._new_tokens), dtype=torch.long)


class TestBatchQwen25Padding:
    def test_batches_with_left_padding(self):
        pytest.importorskip("torch")
        from models.vlm_tagger import VLMTagger, _ensure_imports

        _ensure_imports()
        captured_padding_sides = []
        seq_len, batch_size, new_tokens = 8, 2, 3
        tagger = VLMTagger({"family": "qwen2_5"}, None)
        tagger.processor = _FakeQwen25Processor(captured_padding_sides, seq_len, batch_size)
        tagger.model = _FakeQwen25Model(seq_len, batch_size, new_tokens)

        results = tagger.tag_batch([_image(), _image()], max_tags=5)

        assert captured_padding_sides == ["left"]
        assert tagger.processor.tokenizer.padding_side == "right"
        assert results == [["cat", "dog"], ["cat", "dog"]]


# --- Qwen3/Qwen3.5 batching must left-pad every per-token key ---------------
#
# transformers >= 5.3 adds mm_token_type_ids (a per-token tensor) to the Qwen3.5
# processor output. Concatenating it raw on dim 0 across differing sequence
# lengths raises "Sizes of tensors must match except in dimension 0".

class _FakeQwen3Processor:
    """Emits per-image inputs with differing sequence lengths and patch counts."""

    def __init__(self, seq_lens, patch_counts, extra_token_keys=()):
        self.tokenizer = _FakeTokenizer()
        self._seq_lens = list(seq_lens)
        self._patch_counts = list(patch_counts)
        self._extra_token_keys = tuple(extra_token_keys)
        self._call = 0
        self.template_kwargs = []

    def apply_chat_template(self, messages, tokenize=True, add_generation_prompt=True,
                            return_dict=True, return_tensors="pt", **kwargs):
        import torch

        self.template_kwargs.append(kwargs)
        idx = self._call
        self._call += 1
        seq_len = self._seq_lens[idx]
        patches = self._patch_counts[idx]
        inputs = {
            "input_ids": torch.full((1, seq_len), idx + 1, dtype=torch.long),
            "attention_mask": torch.ones((1, seq_len), dtype=torch.long),
        }
        for key in self._extra_token_keys:
            inputs[key] = torch.full((1, seq_len), idx + 1, dtype=torch.long)
        inputs["pixel_values"] = torch.full((patches, 8), float(idx + 1))
        inputs["image_grid_thw"] = torch.tensor([[1, 2, patches]], dtype=torch.long)
        return inputs

    def decode(self, ids, skip_special_tokens=True):
        return "cat, dog"


class _FakeQwen3Model:
    device = "cpu"

    def __init__(self, new_tokens):
        self._new_tokens = new_tokens
        self.captured = None

    def generate(self, **kwargs):
        import torch

        self.captured = kwargs
        batch, seq_len = kwargs["input_ids"].shape
        return torch.zeros((batch, seq_len + self._new_tokens), dtype=torch.long)


def _run_batch_qwen3(extra_token_keys, family="qwen3_5"):
    pytest.importorskip("torch")
    from models.vlm_tagger import VLMTagger, _ensure_imports

    _ensure_imports()
    tagger = VLMTagger({"family": family}, None)
    tagger.processor = _FakeQwen3Processor(
        seq_lens=(5, 8), patch_counts=(4, 6), extra_token_keys=extra_token_keys)
    tagger.model = _FakeQwen3Model(new_tokens=3)
    results = tagger.tag_batch([_image(), _image()], max_tags=5)
    return tagger, results


class TestBatchQwen3Padding:
    def _run(self, extra_token_keys):
        return _run_batch_qwen3(extra_token_keys)

    def test_pads_mm_token_type_ids_added_by_transformers_5_3(self):
        tagger, results = self._run(("mm_token_type_ids",))
        captured = tagger.model.captured

        assert results == [["cat", "dog"], ["cat", "dog"]]
        for key in ("input_ids", "attention_mask", "mm_token_type_ids"):
            assert tuple(captured[key].shape) == (2, 8), key
        assert captured["input_ids"][0].tolist() == [0, 0, 0] + [1] * 5
        assert captured["attention_mask"][0].tolist() == [0, 0, 0] + [1] * 5
        assert captured["mm_token_type_ids"][0].tolist() == [0, 0, 0] + [1] * 5
        assert captured["input_ids"][1].tolist() == [2] * 8

    def test_vision_keys_concatenate_on_batch_dim(self):
        tagger, _ = self._run(("mm_token_type_ids",))
        captured = tagger.model.captured

        assert tuple(captured["pixel_values"].shape) == (10, 8)
        assert tuple(captured["image_grid_thw"].shape) == (2, 3)

    def test_pre_5_3_processor_output_still_batches(self):
        tagger, results = self._run(())
        captured = tagger.model.captured

        assert results == [["cat", "dog"], ["cat", "dog"]]
        assert "mm_token_type_ids" not in captured
        assert tuple(captured["input_ids"].shape) == (2, 8)
        assert tuple(captured["attention_mask"].shape) == (2, 8)
        assert tuple(captured["pixel_values"].shape) == (10, 8)


# --- Qwen3.5 must render its chat template with thinking disabled -----------
#
# The only line that differs between Qwen3.5-2B's and Qwen3.5-4B's
# chat_template.jinja is the generation-prompt branch: the 2B defaults thinking
# off ("enable_thinking is true" opt-in), the 4B defaults it on
# ("enable_thinking is false" opt-out). Left on, the 4B's prompt ends inside an
# open <think> block and it burns the whole max_new_tokens budget on reasoning
# prose instead of emitting tags. Passing the flag renders the 2B prompt
# byte-identically, so this cannot regress the validated 2B output.

class TestThinkingDisabled:
    def test_qwen3_5_disables_thinking(self):
        tagger, _ = _run_batch_qwen3((), family="qwen3_5")
        assert tagger.processor.template_kwargs == [{"enable_thinking": False}] * 2

    def test_qwen3_leaves_template_defaults_alone(self):
        tagger, _ = _run_batch_qwen3((), family="qwen3")
        assert tagger.processor.template_kwargs == [{}] * 2

    def test_qwen2_5_gets_no_template_kwargs(self):
        from models.vlm_tagger import VLMTagger

        assert VLMTagger({"family": "qwen2_5"}, None)._template_kwargs == {}


# --- Tag parsing must reject prose rather than snake-case it ----------------


class TestParseTagsRejectsProse:
    def _parse(self, text, max_tags=5):
        from models.vlm_tagger import VLMTagger

        return VLMTagger({}, None)._parse_tags(text, max_tags)

    def test_clean_comma_list_is_unchanged(self):
        # The validated Qwen3.5-2B output shape must survive the hardening.
        assert self._parse("night,city lights,bridge,architecture,urban") == [
            "night", "city_lights", "bridge", "architecture", "urban"]

    def test_markdown_prose_yields_no_tags(self):
        # The exact Qwen3.5-4B failure: a bulleted description previously became
        # tags like "-_the_image_shows_a_tall".
        text = ("**\n- The image shows a tall, illuminated structure at night. "
                "It looks like a ride or a tower.")
        assert self._parse(text) == []

    def test_reasoning_preamble_is_dropped(self):
        # <think>/</think> are ordinary tokens in the Qwen3.5 vocabulary, so they
        # survive skip_special_tokens=True decoding.
        text = ("Okay, the user wants tags. I can see a bridge lit up at night.\n"
                "</think>\n\nnight, bridge, urban")
        assert self._parse(text) == ["night", "bridge", "urban"]

    def test_long_candidates_dropped_short_ones_kept(self):
        assert self._parse("night, a wide sweeping view of the valley, bridge") == [
            "night", "bridge"]

    def test_trailing_sentence_punctuation_stripped(self):
        assert self._parse("night, urban.") == ["night", "urban"]

    def test_existing_prefix_and_bullet_cleanups_still_apply(self):
        assert self._parse("Tags: 1. sunset, 2. beach") == ["sunset", "beach"]
        assert self._parse("Art: painting, Mood: moody") == ["painting", "moody"]


# --- A word is matched to a tag only when it is that tag written differently --


def _default_tagger():
    """A tagger with the shipped tag vocabulary."""
    from config import ScoringConfig
    from models.vlm_tagger import VLMTagger

    default = Path(__file__).parents[1] / "config" / "scoring_config.default.json"
    return VLMTagger({}, ScoringConfig(str(default), validate=False))


@pytest.fixture(scope="module")
def tagger():
    return _default_tagger()


def _tagger_for(*tags):
    from models.vlm_tagger import VLMTagger

    class _Tags(_Vocabulary):
        def get_tag_vocabulary(self):
            return {tag: [] for tag in tags}

    return VLMTagger({}, _Tags())


class TestParseTagsVocabulary:
    @pytest.mark.parametrize("word", ["fountain", "tree", "tower", "cat", "road"])
    def test_a_similar_word_is_not_replaced(self, tagger, word):
        assert tagger._parse_tags(word, 5) == [word]

    @pytest.mark.parametrize("heading", ["weather", "Weather", "other"])
    def test_prompt_heading_is_dropped_and_does_not_count(self, tagger, heading):
        assert tagger._parse_tags(f"{heading}, rain, snow", 2) == ["rain", "snow"]

    def test_descriptive_headings_are_kept(self, tagger):
        assert tagger._parse_tags("urban, wildlife", 5) == ["urban", "wildlife"]

    @pytest.mark.parametrize("word, tag", [
        ("city_lights", "city lights"), ("blue_hour", "blue hour"), ("milky-way", "milky way"),
        ("golden hour", "golden_hour"), ("city light", "city lights"), ("flowers", "flower"),
        ("butterflies", "butterfly"), ("star", "stars"), ("sport", "sports"),
        ("beaches", "beach"), ("sports", "sports"), ("stars", "stars"),
    ])
    def test_same_word_written_differently(self, tagger, word, tag):
        assert tagger._parse_tags(word, 5) == [tag]

    def test_tags_that_differ_only_in_writing_are_reported(self, caplog):
        from models.vlm_tagger import VLMTagger

        class _Clash(_Vocabulary):
            def get_tag_vocabulary(self):
                return {"blue hour": [], "blue_hour": []}

        tagger = VLMTagger({}, _Clash())

        assert "blue hour" in caplog.text and "blue_hour" in caplog.text
        assert tagger._parse_tags("blue hour, blue_hour", 5) == ["blue hour", "blue_hour"]
        assert tagger._parse_tags("blue-hour", 5) == ["blue hour"]

    @pytest.mark.parametrize("word", ["4x4", "3d render", "35mm", "2cv", "80er_jahre", "4 wheels"])
    def test_a_tag_starting_with_a_digit_is_kept(self, word):
        tagger = _tagger_for("4x4", "3d render", "35mm", "2cv", "80er_jahre", "4 wheels", "vehicle")

        for answer in (word, f'"{word}"', f"- **{word}**"):
            assert tagger._parse_tags(f"{answer}, vehicle", 5) == [word, "vehicle"]

    def test_list_numbers_are_still_removed(self, tagger):
        assert tagger._parse_tags("1. sunset, 2) beach, 3 sky, 4.snow, - 5. rain", 5) == [
            "sunset", "beach", "sky", "snow", "rain"]
        assert tagger._parse_tags("1- sunset, 2] beach, 3. **harbour**", 5) == ["sunset", "beach", "harbour"]
        assert tagger._parse_tags("35mm, 3.5mm, 1970s, 4-wheel drive", 5) == [
            "35mm", "3.5mm", "1970s", "4-wheel_drive"]

    @pytest.mark.parametrize("answer, tags", [
        ('["sunset", "beach", "sky"]', ["sunset", "beach", "sky"]),
        ('{"tags": ["sunset", "beach"]}', ["sunset", "beach"]),
        ("\u201csunset\u201d, \u2018beach\u2019, \u00absky\u00bb", ["sunset", "beach", "sky"]),
        ("\u2022 sunset, \u2022 beach", ["sunset", "beach"]),
        ("milky\u2011way, (city lights)", ["milky way", "city lights"]),
        ('"harbour", \u201colive tree\u201d', ["harbour", "olive_tree"]),
        ("statue (bronze), Art:, sunset", ["statue_(bronze)", "sunset"]),
        ('Style: "harbour"', ["harbour"]),
        ('"", --, \u2022\u2022, (), [""], sunset', ["sunset"]),
    ])
    def test_punctuation_around_a_word_is_not_stored(self, tagger, answer, tags):
        assert tagger._parse_tags(answer, 5) == tags

    def test_accented_and_non_latin_words_survive(self):
        words = ["caf\u00e9", "m\u00fcnchen", "stra\u00dfe", "\u65e5\u843d", "cafe\u0301", "\u0928\u0926\u0940"]
        answer = ", ".join(f'"{word}"' for word in words)

        assert _tagger_for("sunset")._parse_tags(answer, 10) == words
        assert _tagger_for(*words)._parse_tags(answer, 10) == words
        # "day" and "donation" in Hindi differ only in their vowel signs
        assert _tagger_for("\u0926\u093f\u0928")._parse_tags("\u0926\u093e\u0928", 5) == ["\u0926\u093e\u0928"]

    def test_configured_headings_are_tags(self):
        tagger = _tagger_for("weather", "other")

        assert tagger._parse_tags("weather, other", 5) == ["weather", "other"]

    def test_upper_case_tags_are_matched(self):
        assert _tagger_for("HDR", "Blue Hour")._parse_tags("hdr, blue_hour", 5) == ["HDR", "Blue Hour"]

    def test_a_plural_does_not_override_a_tag(self):
        tagger = _tagger_for("blue hour", "blue hours")

        assert tagger._parse_tags("blue-hours", 5) == ["blue hours"]

    @pytest.mark.parametrize("tag, word", [
        ("marine", "marines"), ("marines", "marine"), ("glass", "glasses"), ("glasses", "glass")])
    def test_a_plural_with_another_meaning_is_not_matched(self, tag, word):
        assert _tagger_for(tag)._parse_tags(word, 5) == [word]

    def test_every_default_tag_is_kept_as_it_is(self, caplog):
        # Built here, so that the log below includes the constructor's warning about clashing tags.
        tagger = _default_tagger()
        for tag in tagger.valid_tags:
            assert tagger._parse_tags(tag.replace("_", " "), 1) == [tag]
        assert not caplog.records


# --- Tag generation stops once the tags are final ---------------------------

_VOCABULARY = ("sunset", "beach", "sky", "city_lights", "bridge", "night", "urban",
               "long_exposure", "black_and_white", "portrait", "water", "tree")


class _Vocabulary:
    def get_tag_vocabulary(self):
        return {tag: [] for tag in _VOCABULARY}

    def get_categories(self):
        return []

    config: dict = {}


class _ScriptedProcessor:
    """A tokenizer over arbitrary text chunks, plus the processor calls the tag paths make."""

    PAD, EOS = 0, 1

    def __init__(self, prompt="ask", prompt_lens=None):
        self.tokenizer = _FakeTokenizer()
        self.texts = ["<|endoftext|>", "<|im_end|>"]
        self.prompt = prompt
        self._prompt_lens = list(prompt_lens or [])

    def token(self, text):
        if text not in self.texts:
            self.texts.append(text)
        return self.texts.index(text)

    def encode(self, answer, rng):
        """Cut an answer into random tokens, keeping the think tags whole as Qwen does."""
        ids = []
        for part in re.split(r"(</?think>)", answer):
            start = 0
            while start < len(part):
                size = len(part) if part.endswith("think>") else rng.randint(1, 5)
                ids.append(self.token(part[start:start + size]))
                start += size
        return ids + [self.EOS]

    def decode(self, ids, skip_special_tokens=True):
        return "".join(self.texts[int(i)] for i in ids
                       if not (skip_special_tokens and int(i) in (self.PAD, self.EOS)))

    def batch_decode(self, ids, skip_special_tokens=True):
        return [self.decode(row, skip_special_tokens) for row in ids]

    def _inputs(self, rows):
        import torch

        length = self._prompt_lens.pop(0) if self._prompt_lens else 1
        # Filler that reads as a tag, so a wrong prompt length changes the result.
        ids = [self.token("tree,")] * (length - 1) + [self.token(self.prompt)]
        return {"input_ids": torch.tensor([ids] * rows),
                "attention_mask": torch.ones((rows, length), dtype=torch.long)}

    def apply_chat_template(self, messages, tokenize=True, **kwargs):
        return self._inputs(1) if tokenize else "text"

    def __call__(self, text, images, return_tensors, padding):
        return self._inputs(len(text))


class _ScriptedModel:
    """Greedy decoding of scripted answers, stopping rows the way generate() does."""

    device = "cpu"

    def __init__(self, *scripts):
        self.scripts = list(scripts)
        self.kwargs = None
        self.lengths = None

    def generate(self, **kwargs):
        import torch

        self.kwargs = kwargs
        ids = kwargs["input_ids"]
        rows, start = ids.shape
        scripts, self.scripts = self.scripts[:rows], self.scripts[rows:]
        unfinished = [True] * rows
        self.lengths = [0] * rows
        for step in range(kwargs["max_new_tokens"]):
            if not any(unfinished):
                break
            new = [scripts[r][step] if unfinished[r] else _ScriptedProcessor.PAD for r in range(rows)]
            self.lengths = [n + u for n, u in zip(self.lengths, unfinished)]
            ids = torch.cat([ids, torch.tensor(new)[:, None]], dim=1)
            done = [t == _ScriptedProcessor.EOS for t in new]
            for criteria in kwargs.get("stopping_criteria", []):
                done = [a or b for a, b in zip(done, criteria(ids, None).tolist())]
            unfinished = [u and not d for u, d in zip(unfinished, done)]
        return ids


def _scripted_tagger(processor, family="qwen3_5"):
    pytest.importorskip("torch")
    pytest.importorskip("transformers")
    from models.vlm_tagger import VLMTagger, _ensure_imports

    _ensure_imports()
    tagger = VLMTagger({"family": family}, _Vocabulary())
    tagger.processor = processor
    return tagger


def _random_answer(rng):
    words = ["sunset", "Beach", "sky", "sky", "city lights", "citylight", "bridg", "Night", "urban",
             "long exposure", "black and white", "portrait.", "water", "tree", "dog", "a", "",
             "1. sunset", "- beach", "**bridge**", '"night"', "Art: water", "Mood: moody",
             "a wide sweeping view of the valley", "it shows", "\n", "tree\nsky"]
    items = [rng.choice(words) for _ in range(rng.randint(0, 16))]
    text = rng.choice([",", ", ", " ,", ",\n"]).join(items)
    return rng.choice(["", "", "Tags: ", "tags:\n", "Here are the tags: ", "The tags are:", "\n"]) + text


def _random_case(rng):
    """(prompt tail, answer) pairs covering each way a reasoning block can appear."""
    kind = rng.choice(["closed", "none", "repeated", "prompt_open", "answer_open", "truncated"])
    reasoning = "I see, a, sunset, over, the, beach, sky, water, tree, bridge, night,\n"
    answer = _random_answer(rng)
    if kind == "closed":
        return "<think>\n\n</think>\n\n", answer
    if kind == "none":
        return "assistant\n", answer
    if kind == "repeated":  # seen from Qwen3.5-2B: a stray close, then the list again
        return "<think>\n\n</think>\n\n", answer + "\n</think>\n\n" + answer
    if kind == "prompt_open":
        return "<think>\n", reasoning + "</think>\n\n" + answer
    if kind == "answer_open":
        return "assistant\n", "<think>\n" + reasoning + "</think>\n\n" + answer
    return "<think>\n", reasoning + answer


class TestTagsFinalStopping:
    def test_stopping_early_never_changes_the_tags(self):
        rng = random.Random(20261222)
        stopped_early = 0
        for _ in range(4000):
            prompt, answer = _random_case(rng)
            max_tags = rng.choice([1, 3, 5])
            processor = _ScriptedProcessor(prompt=prompt)
            tagger = _scripted_tagger(processor)
            script = processor.encode(answer, rng)
            tagger.model = _ScriptedModel(script)

            tags = tagger.generate(_image(), "p", max_new_tokens=len(script), stop_after_tags=max_tags)

            assert tagger._parse_tags(tags, max_tags) == tagger._parse_tags(
                processor.decode(script), max_tags), (prompt, answer, max_tags)
            stopped_early += tagger.model.lengths[0] < len(script)
        assert stopped_early > 500

    def test_stops_at_the_comma_that_completes_max_tags(self):
        processor = _ScriptedProcessor()
        tagger = _scripted_tagger(processor)
        answer = ["sunset", ",", "beach", ",", "sky", ",", "water", ",", "tree"]
        tagger.model = _ScriptedModel([processor.token(t) for t in answer] + [processor.EOS])

        assert tagger.tag_image(_image(), max_tags=3) == ["sunset", "beach", "sky"]
        assert tagger.model.lengths == [6]

    @pytest.mark.parametrize("family", ["qwen3_5", "qwen3", "qwen2_5"])
    def test_rows_of_a_batch_stop_independently(self, family):
        processor = _ScriptedProcessor(prompt_lens=[2, 4] if family != "qwen2_5" else [4])
        tagger = _scripted_tagger(processor, family)
        early = ["sunset", ",", "beach", ",", "sky", ",", "water", ",", "tree"]
        late = ["bridge", " and", " more", ",", "night", ",", "urban"]
        tagger.model = _ScriptedModel(*([processor.token(t) for t in row] + [processor.EOS]
                                        for row in (early, late)))

        results = tagger.tag_batch([_image(), _image()], max_tags=2)

        assert results == [["sunset", "beach"], ["bridge_and_more", "night"]]
        assert tagger.model.lengths == [4, 6]

    def test_only_tag_requests_get_the_criterion(self):
        processor = _ScriptedProcessor()
        tagger = _scripted_tagger(processor)
        script = [processor.token(t) for t in ["a", ",", "b", ",", "c"]] + [processor.EOS]
        tagger.model = _ScriptedModel(script)

        assert tagger.generate(_image(), "Caption it.", max_new_tokens=20) == "a,b,c"
        assert "stopping_criteria" not in tagger.model.kwargs
