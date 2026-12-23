"""The channels-last shortcut must change the speed of photo preparation, not its output."""

import functools
import importlib
import io
from unittest.mock import MagicMock

import numpy as np
import pytest
from PIL import Image

torch = pytest.importorskip("torch")
pytest.importorskip("torchvision")
transformers = pytest.importorskip("transformers")
pytest.importorskip("transformers.image_processing_backends")  # not in the oldest supported releases

from utils.pil_preprocessing import keep_channels_last  # noqa: E402
from utils.photo_pixels import PhotoPixels  # noqa: E402

# Default configs, so nothing is downloaded. Qwen3.5 uses the Qwen2-VL image processor.
PROCESSORS = ["SiglipImageProcessor", "Siglip2ImageProcessor", "Qwen2VLImageProcessor"]


class _Processor:
    def __init__(self, image_processor):
        self.image_processor = image_processor


def _pair(name):
    cls = getattr(transformers, name)
    return cls(), keep_channels_last(_Processor(cls())).image_processor


def _rgb(width=97, height=61):
    pixels = np.random.default_rng(width * 1000 + height).integers(0, 256, (height, width, 3), dtype=np.uint8)
    return Image.fromarray(pixels, "RGB")


def _with_transparency(image, value):
    image.info["transparency"] = value
    return image


def _from_file(image):
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return Image.open(buffer)  # a PngImageFile, a subclass of Image.Image


def _inputs():
    rgb = _rgb()
    alpha = rgb.copy()
    alpha.putalpha(rgb.convert("L"))
    palette = rgb.convert("P")
    return {
        "rgb": rgb,
        "from_file": _from_file(rgb),
        "rgb_transparent_colour": _with_transparency(rgb.copy(), rgb.getpixel((3, 3))),
        "l": rgb.convert("L"),
        "la": alpha.convert("LA"),
        "p": palette,
        "p_transparent": _with_transparency(palette.copy(), palette.getpixel((3, 3))),
        "rgba": alpha,
        "cmyk": rgb.convert("CMYK"),
        "ycbcr": rgb.convert("YCbCr"),  # three bands, like RGB
        "one_bit": rgb.convert("1"),
        "numpy": np.array(rgb),
        "tensor": torch.from_numpy(np.array(rgb)).permute(2, 0, 1),
        "odd_size": _rgb(333, 201),
        "one_px_high": _rgb(97, 1),
        "mixed_batch": [_rgb(), _rgb(64, 128).convert("L"), alpha, _rgb(301, 47)],
    }


def _outcome(image_processor, images):
    """The output tensors as bytes, or the error: Qwen refuses some inputs either way."""
    try:
        output = image_processor(images=images, return_tensors="pt")
    except Exception as error:  # noqa: BLE001
        return type(error).__name__, str(error)
    return {
        key: (str(value.dtype), tuple(value.shape), value.contiguous().numpy().tobytes())
        for key, value in output.items()
    }


@pytest.mark.parametrize("name", PROCESSORS)
def test_output_is_byte_identical(name):
    stock, patched = _pair(name)
    for label, images in _inputs().items():
        assert _outcome(patched, images) == _outcome(stock, images), label


@pytest.mark.parametrize("name", PROCESSORS)
@pytest.mark.parametrize("size", [(97, 61), (333, 201), (640, 480), (301, 47), (1501, 1003)])
def test_a_kept_photo_gives_the_output_of_its_pillow_image(name, size):
    stock, patched = _pair(name)
    image = _rgb(*size)
    photo = PhotoPixels(np.array(image))
    expected = _outcome(stock, [image, image])
    assert "pixel_values" in expected
    for processor in (stock, patched):
        assert _outcome(processor, [photo.to_tensor(), photo.to_tensor()]) == expected
    assert np.array_equal(photo.rgb, np.asarray(image))


@pytest.mark.parametrize("name", PROCESSORS)
def test_a_kept_photo_is_not_copied(name, stock_calls):
    _, patched = _pair(name)
    tensor = PhotoPixels(np.array(_rgb())).to_tensor()
    assert patched.process_image(tensor, do_convert_rgb=True).data_ptr() == tensor.data_ptr()
    assert not stock_calls
    others = [tensor.float(), tensor[:1], tensor[None]]
    for other in others:
        patched.process_image(other, do_convert_rgb=True)
    patched.process_image(tensor, input_data_format="channels_first")
    assert len(stock_calls) == len(others) + 1


@pytest.mark.parametrize("name", PROCESSORS)
@pytest.mark.parametrize("kwargs", [{"do_convert_rgb": False}, {"input_data_format": "channels_first"},
                                    {"device": "cpu"}])
def test_output_is_byte_identical_with_call_options(name, kwargs):
    stock, patched = _pair(name)
    image = _rgb()
    expected = stock(images=image, return_tensors="pt", **kwargs)
    actual = patched(images=image, return_tensors="pt", **kwargs)
    assert {k: v.tolist() for k, v in actual.items()} == {k: v.tolist() for k, v in expected.items()}


@pytest.mark.parametrize("name", PROCESSORS)
def test_fallback_passes_the_channel_format_on(name):
    stock, patched = _pair(name)
    # 3 x 40 x 3: without the stated format it is read as channels-first.
    array = np.array(_rgb(40, 3))
    expected = stock.process_image(array, input_data_format="channels_last")
    assert torch.equal(patched.process_image(array, input_data_format="channels_last"), expected)


@pytest.fixture
def stock_calls(monkeypatch):
    """Images that reached transformers' own method: the shortcut was not taken for them."""
    backend = importlib.import_module("transformers.image_processing_backends").TorchvisionBackend
    real = backend.process_image
    calls = []

    @functools.wraps(real)  # keep_channels_last recognizes the stock method by its qualified name
    def recording(self, image, *args, **kwargs):
        calls.append(image)
        return real(self, image, *args, **kwargs)

    monkeypatch.setattr(backend, "process_image", recording)
    return calls


@pytest.mark.parametrize("name", PROCESSORS)
def test_shortcut_is_used_for_opaque_rgb_and_kept_photos_only(name, stock_calls):
    _, patched = _pair(name)
    inputs = _inputs()
    shortcut = ("rgb", "from_file", "tensor", "odd_size", "one_px_high")
    for label in shortcut:
        image = patched.process_image(inputs[label], do_convert_rgb=True)
        assert not stock_calls, label
        assert not image.is_contiguous(), label
    for label, image in inputs.items():
        if label not in (*shortcut, "mixed_batch"):
            stock_calls.clear()
            patched.process_image(image, do_convert_rgb=True)
            assert len(stock_calls) == 1, label
    for args, kwargs in (((), {"device": "cpu"}), ((True,), {})):
        stock_calls.clear()
        patched.process_image(inputs["rgb"], *args, **kwargs)
        assert len(stock_calls) == 1, (args, kwargs)


@pytest.mark.parametrize("name", PROCESSORS)
def test_shortcut_is_used_by_a_normal_call(name, stock_calls):
    _, patched = _pair(name)
    patched(images=[_rgb(), _rgb(64, 128)], return_tensors="pt")
    assert not stock_calls


def test_processor_still_serializes_and_is_patched_once():
    stock, patched = _pair("Siglip2ImageProcessor")
    patched_class = type(patched)
    keep_channels_last(_Processor(patched))
    assert type(patched) is patched_class
    assert isinstance(patched, type(stock))
    assert patched.to_dict() == stock.to_dict()
    assert repr(patched) == repr(stock)


def test_other_processors_come_back_unchanged():
    class Tokenizer:
        pass

    class OwnProcessImage:
        def process_image(self, image):
            return image

    class Override(transformers.SiglipImageProcessor):
        def process_image(self, image, *args, **kwargs):
            return super().process_image(image, *args, **kwargs)

    for processor in (Tokenizer(), _Processor(object()), _Processor(OwnProcessImage()), _Processor(Override()),
                      _Processor(transformers.SiglipImageProcessorPil())):
        image_processor = getattr(processor, "image_processor", None)
        cls = type(image_processor)
        assert keep_channels_last(processor) is processor
        assert type(getattr(processor, "image_processor", None)) is cls

    bare = transformers.SiglipImageProcessor()
    assert keep_channels_last(bare) is bare
    assert type(bare) is transformers.SiglipImageProcessor
    mock = MagicMock()
    assert keep_channels_last(mock) is mock


# -- the places in Facet that load a processor -------------------------------
# Each goes through the site's own load function, with the downloads stood in.

# utils.siglip loaders; raising=False lets a site use any one of them.
SIGLIP_LOADERS = ("load_siglip_model", "load_siglip_image_encoder", "load_siglip_text_encoder")


@pytest.fixture
def stand_ins(monkeypatch):
    """AutoProcessor and every model class a load site builds, without a checkpoint."""
    processor = _Processor(transformers.SiglipImageProcessor())
    monkeypatch.setattr(transformers.AutoProcessor, "from_pretrained", lambda *args, **kwargs: processor)
    # from_pretrained on the class, not the class on the module: transformers can swap
    # its module object while it imports a model, which would drop the stand-in.
    monkeypatch.setattr(transformers.Qwen3_5ForConditionalGeneration, "from_pretrained", MagicMock())
    siglip = importlib.import_module("utils.siglip")
    for name in SIGLIP_LOADERS:
        monkeypatch.setattr(siglip, name, lambda *args, **kwargs: MagicMock(), raising=False)


def _manager():
    model_manager = importlib.import_module("models.model_manager")
    model_manager._ensure_torch()
    manager = model_manager.ModelManager.__new__(model_manager.ModelManager)
    manager.device, manager.models, manager.model_settings = "cpu", {}, {}
    return manager


def _scorer_siglip(monkeypatch, tmp_path):
    scorer = importlib.import_module("processing.scorer")
    config = MagicMock(version_hash="test")
    config.get_clip_config.return_value = {"backend": "transformers", "model_name": "stub", "embedding_dim": 1152}
    config.get_tagging_settings.return_value = {"enabled": False}
    config.is_using_samp_net.return_value = False
    manager = MagicMock()
    manager.is_legacy_mode.return_value = False
    manager.is_using_qwen_composition.return_value = False
    monkeypatch.setattr(scorer, "ScoringConfig", lambda path: config)
    monkeypatch.setattr(scorer, "ModelManager", lambda cfg: manager)
    monkeypatch.setattr("utils.device.get_device", lambda: "cpu")
    return scorer.Facet(db_path=str(tmp_path / "photos.db")).preprocess


def _manager_siglip(monkeypatch, tmp_path):
    return _manager()._load_clip_transformers({"model_name": "stub"})["preprocess"]


def _vlm_tagger(monkeypatch, tmp_path):
    vlm_tagger = importlib.import_module("models.vlm_tagger")
    # The module keeps the first AutoProcessor it imported.
    monkeypatch.setattr(vlm_tagger, "AutoProcessor", transformers.AutoProcessor)
    tagger = vlm_tagger.VLMTagger({"model_path": "Qwen/Qwen3.5-2B"})
    tagger.load()
    return tagger.processor


@pytest.mark.parametrize("load", [_scorer_siglip, _manager_siglip, _vlm_tagger])
def test_load_site_takes_the_shortcut(load, stand_ins, stock_calls, monkeypatch, tmp_path):
    processor = load(monkeypatch, tmp_path)
    processor.image_processor(images=_rgb(), return_tensors="pt")
    assert not stock_calls
