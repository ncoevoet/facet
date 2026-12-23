"""The local transformers path of VLMTagger, driven with a fake processor and model.

Pins how tag_image, generate and tag_image_with_scores build one image + prompt
turn per model family (Qwen3/3.5: tokenizing chat template; Qwen2.5: rendered
text then processor call) and decode only the newly generated tokens.
"""

import math
import types

import PIL.Image
import pytest

from models.vlm_tagger import VLMTagger

torch = pytest.importorskip("torch")

PROMPT_IDS = [7, 8, 9]
GENERATED = ["sunset", ",", " beach"]
# Probability the fake model gives each generated token: the comma ends the
# "sunset" segment, so each tag's confidence is its own token's probability.
TOKEN_PROBS = {100: 0.5, 101: 0.9, 102: 0.25}


class _FakeProcessor:
    def __init__(self):
        self.calls = []

    def apply_chat_template(self, messages, tokenize, add_generation_prompt, **kwargs):
        content = messages[0]["content"]
        assert [c["type"] for c in content] == ["image", "text"]
        self.calls.append(("template", tokenize, kwargs))
        if tokenize:
            return {"input_ids": torch.tensor([PROMPT_IDS]),
                    "attention_mask": torch.ones(1, 3, dtype=torch.long),
                    "token_type_ids": torch.zeros(1, 3, dtype=torch.long)}
        return "rendered:" + content[1]["text"]

    def __call__(self, text, images, return_tensors, padding):
        self.calls.append(("processor", text, len(images)))
        return {"input_ids": torch.tensor([PROMPT_IDS]),
                "attention_mask": torch.ones(1, 3, dtype=torch.long)}

    def batch_decode(self, ids, skip_special_tokens):
        return ["".join(self.decode(seq) for seq in ids)]

    def decode(self, ids, skip_special_tokens=True):
        return "".join(GENERATED[int(t) - 100] for t in ids)


class _FakeModel:
    device = torch.device("cpu")

    def __init__(self):
        self.kwargs = None

    def generate(self, **kwargs):
        self.kwargs = kwargs
        new = torch.tensor([[100, 101, 102]])
        sequences = torch.cat([kwargs["input_ids"], new], dim=1)
        if not kwargs.get("return_dict_in_generate"):
            return sequences
        scores = []
        for tok, prob in TOKEN_PROBS.items():
            logits = torch.full((1, 110), -1e9)
            logits[0, tok] = math.log(prob)
            logits[0, 0] = math.log(1.0 - prob)
            scores.append(logits)
        return types.SimpleNamespace(sequences=sequences, scores=scores)


def _tagger(family):
    tagger = VLMTagger({"family": family, "max_new_tokens": 12}, None)
    tagger.processor = _FakeProcessor()
    tagger.model = _FakeModel()
    return tagger


def _image():
    return PIL.Image.new("RGB", (4, 4))


@pytest.mark.parametrize("family", ["qwen3_5", "qwen3", "qwen2_5"])
def test_generate_decodes_only_new_tokens(family):
    tagger = _tagger(family)
    assert tagger.generate(_image(), "Describe.", max_new_tokens=33) == "sunset, beach"
    kwargs = tagger.model.kwargs
    assert kwargs["max_new_tokens"] == 33 and kwargs["do_sample"] is False
    assert "token_type_ids" not in kwargs
    if family == "qwen2_5":
        assert tagger.processor.calls == [("template", False, {}),
                                          ("processor", ["rendered:Describe."], 1)]
    else:
        expected = {"enable_thinking": False} if family == "qwen3_5" else {}
        (_, tokenize, kw), = tagger.processor.calls
        assert tokenize is True
        assert {k: v for k, v in kw.items() if k == "enable_thinking"} == expected


@pytest.mark.parametrize("family", ["qwen3_5", "qwen2_5"])
def test_tag_image_parses_generated_text(family):
    tagger = _tagger(family)
    assert tagger.tag_image(_image(), max_tags=5) == ["sunset", "beach"]
    assert tagger.model.kwargs["max_new_tokens"] == 12


@pytest.mark.parametrize("family", ["qwen3", "qwen2_5"])
def test_tag_image_with_scores_averages_logprobs_per_comma_segment(family):
    tagger = _tagger(family)
    tagger._on_device = lambda inputs: {**inputs, "moved": True}
    scores = tagger.tag_image_with_scores(_image(), max_tags=5)
    assert tagger.model.kwargs["moved"], "the inputs were not moved to the model's device"
    assert list(scores) == ["sunset", "beach"]
    assert scores["sunset"] == pytest.approx(0.5)
    assert scores["beach"] == pytest.approx(0.25)
    assert tagger.model.kwargs["output_scores"] is True
