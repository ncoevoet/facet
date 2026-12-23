"""A scan keeps each decoded photo as one RGB array; every pass must get the bytes it got from Pillow."""
import warnings
import weakref
from types import SimpleNamespace
from unittest import mock

import pytest

pytest.importorskip("torch")
pytest.importorskip("cv2")

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import torch  # noqa: E402
from PIL import Image  # noqa: E402
from torchvision import transforms  # noqa: E402

from processing import multi_pass  # noqa: E402
from processing.multi_pass import ChunkedMultiPassProcessor  # noqa: E402
from tests.test_scan_retained_bytes import _network_inputs  # noqa: E402
from utils.composition_input import composition_input, spectral_saliency  # noqa: E402
from utils.image_loading import load_image_from_path  # noqa: E402
from utils.image_transforms import generate_photo_thumbnail  # noqa: E402
from utils.photo_pixels import PhotoPixels, as_pil, as_processor_image  # noqa: E402

SIZES = [(1, 1), (7, 5), (3, 640), (225, 223), (333, 211), (1024, 700), (1501, 1003)]


def _rgb(size, seed=0):
    return np.random.default_rng(seed).integers(0, 256, (size[1], size[0], 3), dtype=np.uint8)


def _write(folder, kind):
    """One photo file per way a decode can end up as RGB."""
    img = Image.fromarray(_rgb((333, 211), seed=5))
    path, kwargs = folder / f"{kind}.png", {}
    if kind == "gray_jpeg":
        path, img = folder / "g.jpg", img.convert("L")
    elif kind == "commented_jpeg":
        path, kwargs = folder / "c.jpg", {"comment": b"a comment"}
    elif kind == "alpha":
        img.putalpha(Image.linear_gradient("L").resize(img.size))
    elif kind == "transparent_colour":
        kwargs = {"transparency": img.getpixel((4, 4))}
    elif kind == "sixteen_bit":
        img = Image.fromarray(np.arange(333 * 211, dtype=np.uint16).reshape(211, 333))
    img.save(path, **kwargs)
    return str(path)


KINDS = ["rgb", "gray_jpeg", "commented_jpeg", "alpha", "transparent_colour", "sixteen_bit"]


@pytest.fixture(scope="module")
def real_config():
    from config.scoring_config import ScoringConfig
    from config_resolve import defaults_path
    return ScoringConfig(defaults_path(), validate=False)


@pytest.fixture
def proc(real_config):
    manager = SimpleNamespace(device="cpu", detect_vram=lambda: 8.0)
    scorer = SimpleNamespace(config=real_config, db_path=None, get_exif_data=lambda path: {})
    with mock.patch("processing.multi_pass._ensure_imports"):
        made = ChunkedMultiPassProcessor(scorer=scorer, model_manager=manager,
                                         config={"processing": {"load_workers": 1}})
    made._scan_clip_tagger = lambda model_dict, device: None
    return made


def _load(proc, paths):
    with mock.patch("exiftool.get_exif_batch", return_value={}):
        images = proc._load_images(paths)
    assert len(images) == len(paths)  # a silent per-photo load failure must not pass
    return images


def _photos(count=4):
    return [PhotoPixels(_rgb((90 + 7 * i, 60 + 5 * i), seed=i)) for i in range(count)]


def _images(photos):
    return {f"/p{i}.jpg": {"pixels": photo, "bounded": None, "composition_input": None,
                           "width": photo.width, "height": photo.height}
            for i, photo in enumerate(photos)}


@pytest.fixture
def built(monkeypatch):
    """How many earlier Pillow copies were still alive each time a full-size one was built."""
    refs, alive = [], []
    real = PhotoPixels.to_pil

    def spy(self):
        alive.append(sum(ref() is not None for ref in refs))
        image = real(self)
        refs.append(weakref.ref(image))
        return image

    monkeypatch.setattr(PhotoPixels, "to_pil", spy)
    return SimpleNamespace(alive=alive, left=lambda: sum(ref() is not None for ref in refs))


class TestPhotoPixels:
    @pytest.mark.parametrize("kind", KINDS)
    def test_every_form_equals_what_the_loader_returned(self, tmp_path, kind):
        pil, bgr = load_image_from_path(_write(tmp_path, kind))
        photo = PhotoPixels.from_bgr(bgr.copy(), pil.info)
        image = photo.to_pil()
        assert photo.rgb.dtype == np.uint8 and np.array_equal(photo.rgb, np.asarray(pil))
        assert np.array_equal(photo.bgr(), bgr)
        assert np.array_equal(photo.gray(), cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY))
        assert (image.mode, image.size, image.tobytes()) == (pil.mode, pil.size, pil.tobytes())
        assert image.info == pil.info
        assert generate_photo_thumbnail(image) == generate_photo_thumbnail(pil)

    @pytest.mark.parametrize("size", SIZES)
    def test_sizes(self, size):
        rgb = _rgb(size, seed=size[0])
        photo = PhotoPixels(rgb.copy())
        assert (photo.width, photo.height, photo.size) == (*size, size)
        assert photo.nbytes == 3 * size[0] * size[1]
        assert photo.to_pil().tobytes() == Image.fromarray(rgb).tobytes() == rgb.tobytes()

    @pytest.mark.parametrize("height", [1, 255, 256, 257, 700])
    def test_the_bgr_array_is_swapped_in_place(self, height):
        rgb = _rgb((31, height), seed=height)
        bgr = rgb[..., ::-1].copy()
        photo = PhotoPixels.from_bgr(bgr)
        assert np.array_equal(photo.rgb, rgb)
        assert photo.rgb.ctypes.data == bgr.ctypes.data

    def test_the_kept_array_cannot_be_written_and_the_copies_can(self):
        photo = PhotoPixels(_rgb((40, 30)))
        before = photo.rgb.copy()
        with pytest.raises(ValueError):
            photo.rgb[0, 0] = 0
        bgr = photo.bgr()
        bgr[:] = 0
        image = photo.to_pil()
        image.paste((1, 2, 3), (0, 0, 40, 30))
        image.info["comment"] = b"changed"
        assert np.array_equal(photo.rgb, before) and photo.to_pil().info == {}

    def test_as_pil_leaves_a_pillow_image_alone(self):
        image = Image.new("L", (4, 3))
        assert as_pil(image) is image
        assert as_pil(PhotoPixels(_rgb((4, 3)))).size == (4, 3)

    def test_the_tensor_is_the_kept_memory_and_gives_no_warning(self):
        photo = PhotoPixels(_rgb((40, 30)))
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            tensor = photo.to_tensor()
        assert tensor.data_ptr() == photo.rgb.ctypes.data
        assert np.array_equal(tensor.permute(1, 2, 0).numpy(), photo.rgb)

    def test_a_processor_gets_a_pillow_image_only_for_a_transparent_colour(self):
        image = Image.new("L", (4, 3))
        assert as_processor_image(image) is image
        assert isinstance(as_processor_image(PhotoPixels(_rgb((4, 3)), {"comment": b"x"})), torch.Tensor)
        blended = as_processor_image(PhotoPixels(_rgb((4, 3)), {"transparency": (1, 2, 3)}))
        assert blended.info == {"transparency": (1, 2, 3)}


class TestDecodeWorker:
    @pytest.mark.parametrize("kind", KINDS)
    def test_it_keeps_the_array_and_the_composition_inputs(self, tmp_path, proc, kind):
        path = _write(tmp_path, kind)
        pil, _ = load_image_from_path(path)
        entry = _load(proc, [path])[path]
        assert np.array_equal(entry["pixels"].rgb, np.asarray(pil))
        assert entry["pixels"].info == pil.info
        picture, saliency = entry["composition_input"]
        assert picture.tobytes() == transforms.Resize((224, 224))(pil).tobytes()
        assert np.array_equal(saliency, spectral_saliency(pil))  # of the full photo

    def test_no_full_size_pillow_image_is_kept(self, tmp_path, proc):
        # Within the 1024 px bound the shared copy would be the decoded image itself.
        path = _write(tmp_path, "rgb")
        entry = _load(proc, [path])[path]
        kept = [value.size for value in entry.values() if isinstance(value, Image.Image)]
        assert kept == [] and entry["bounded"] is None
        assert entry["composition_input"].picture.size == (224, 224)

    @pytest.mark.parametrize("groups, expected", [
        (None, True), ([["clip"], ["samp_net", "topiq"]], True), ([["clip"], ["topiq"]], False)])
    def test_the_composition_inputs_are_made_only_for_a_plan_with_samp_net(self, tmp_path, proc, groups, expected):
        proc.pass_groups = groups
        path = _write(tmp_path, "rgb")
        assert (_load(proc, [path])[path]["composition_input"] is not None) is expected

    def test_a_failed_shrink_costs_only_the_shortcut(self, tmp_path, proc, monkeypatch):
        noted = []
        monkeypatch.setattr(multi_pass, "note_error", noted.append)

        def out_of_memory(img):
            raise MemoryError

        monkeypatch.setattr(multi_pass, "composition_input", out_of_memory)
        path = _write(tmp_path, "rgb")
        images = _load(proc, [path])
        assert images[path]["composition_input"] is None
        assert [type(error) for error in noted] == [MemoryError]
        scorer = mock.Mock(**{"score.return_value": {"comp_score": 6.5, "pattern": "cross"}})
        results = {path: {}}
        proc._pass_samp_net(scorer, images, results)
        assert scorer.score.call_args[0][0].tobytes() == images[path]["pixels"].to_pil().tobytes()
        assert results[path] == {"comp_score": 6.5, "composition_pattern": "cross"}


class TestSampNetInput:
    @pytest.mark.parametrize("size", [*SIZES, (224, 224), (3000, 2000), (20000, 1)])
    def test_the_prepared_inputs_are_those_of_the_full_photo(self, size):
        image = Image.fromarray(_rgb(size, seed=size[1]))
        assert torch.equal(_network_inputs(composition_input(image)), _network_inputs(image))

    def test_the_pass_does_not_touch_the_full_photo(self, proc, built):
        images = _images(_photos(2))
        prepared = composition_input(Image.new("RGB", (90, 60)))
        for data in images.values():
            data["composition_input"] = prepared
        scorer = mock.Mock(**{"score.return_value": {}})
        proc._pass_samp_net(scorer, images, {path: {} for path in images})
        assert [call[0][0] for call in scorer.score.call_args_list] == [prepared, prepared]
        assert built.alive == []


class TestFullSizeCopies:
    """Pillow needs 4 bytes per pixel beside the kept 3, so a pass may hold one copy, not a chunk's."""

    def test_open_clip(self, proc, built):
        photos = _photos()
        preprocess = transforms.Compose([transforms.Resize((32, 32)), transforms.ToTensor()])
        seen = []
        model = SimpleNamespace(encode_image=lambda x: seen.append(x) or torch.ones(len(x), 4))
        proc._pass_clip({"model": model, "preprocess": preprocess}, _images(photos),
                        {f"/p{i}.jpg": {} for i in range(4)})
        assert built.alive == [0] * 4 and built.left() == 0
        expected = torch.stack([preprocess(Image.fromarray(photo.rgb)) for photo in photos])
        assert len(seen) == 1 and torch.equal(seen[0], expected)

    @pytest.mark.parametrize("transparent", [(), (1, 2, 3)])
    def test_siglip(self, proc, built, transparent):
        processors = pytest.importorskip("transformers.models.siglip2.image_processing_siglip2")
        preprocess = processors.Siglip2ImageProcessor(do_convert_rgb=True)
        photos = _photos()
        for i in transparent:
            photos[i].info["transparency"] = tuple(photos[i].rgb[4, 4].tolist())
        seen = []
        model = SimpleNamespace(
            get_image_features=lambda **inputs: seen.append(inputs) or torch.ones(4, 4))
        proc._pass_clip({"model": model, "backend": "transformers",
                         "preprocess": lambda padding, **kwargs: preprocess(**kwargs)},
                        _images(photos), {f"/p{i}.jpg": {} for i in range(4)})
        # Only a transparent colour needs a Pillow image, and the pass keeps none of them.
        assert built.alive == [0] * len(transparent) and built.left() == 0
        images = [Image.fromarray(photo.rgb) for photo in photos]
        for image, photo in zip(images, photos):
            image.info = dict(photo.info)
        whole = preprocess(images=images, return_tensors="pt")
        assert len(seen) == 1 and seen[0].keys() == whole.keys()
        for key, value in whole.items():
            assert seen[0][key].dtype == value.dtype and torch.equal(seen[0][key], value), key

    def test_saliency(self, built):
        from models.saliency_scorer import SaliencyScorer
        scorer = SaliencyScorer(device="cpu")
        scorer.transform = transforms.Compose([transforms.Resize((64, 64)), transforms.ToTensor()])
        photos = _photos(3)
        batch = scorer._prepare_chunk(photos)
        assert built.alive == [0] * 3 and built.left() == 0
        assert torch.equal(batch, scorer._prepare_chunk([Image.fromarray(p.rgb) for p in photos]))

    def test_aesthetic_v25(self, built):
        from models.aesthetic_v25_scorer import AestheticV25Scorer
        resize = transforms.Compose([transforms.Resize((16, 16)), transforms.ToTensor()])
        scorer = AestheticV25Scorer("cpu")
        scorer._loaded = True
        scorer.processor = lambda images, return_tensors: SimpleNamespace(pixel_values=torch.stack(
            [resize(image) for image in (images if isinstance(images, list) else [images])]))
        seen = []

        class Model:
            def parameters(self):
                yield torch.zeros(1)

            def __call__(self, pixels):
                seen.append(pixels)
                return pixels.mean(dim=(1, 2, 3), keepdim=True) * 10

        scorer.model = Model()
        photos = _photos(3)
        scores = scorer.score_batch(photos)
        assert built.alive == [0] * 3 and built.left() == 0
        assert scores == scorer.score_batch([Image.fromarray(photo.rgb) for photo in photos])
        assert [len(pixels) for pixels in seen] == [3, 3]  # still one forward pass per chunk

    def test_pyiqa_without_a_shared_copy(self, proc, built):
        from models.pyiqa_scorer import PyIQAScorer
        scorer = PyIQAScorer("topiq", device="cpu")
        photos = _photos(3)
        tensors = [scorer._preprocess_image(photo) for photo in photos]
        assert built.alive == [0] * 3 and built.left() == 0
        for tensor, photo in zip(tensors, photos):
            assert torch.equal(tensor, scorer._preprocess_image(Image.fromarray(photo.rgb)))

    @pytest.mark.parametrize("model", ["qrealign", "qrealign_quality"])
    def test_qrealign_without_a_shared_copy(self, proc, built, model):
        proc._qrealign_is_primary = lambda: False
        photos, seen = _photos(3), []

        def score(image, task):
            seen.append(image.convert("RGB").tobytes())
            return 5.0

        scorer = SimpleNamespace(
            score=score, score_tasks=lambda image, tasks: {task: score(image, task) for task in tasks})
        results = {f"/p{i}.jpg": {} for i in range(3)}
        proc._pass_qrealign(scorer, model, _images(photos), results)
        assert built.alive == [0] * 3 and built.left() == 0
        assert seen == [photo.rgb.tobytes() for photo in photos]
        column = "qrealign_score" if model == "qrealign" else "quality_score"
        assert list(results.values()) == [{column: 5.0}] * 3

    def test_deqa(self, built):
        from models.deqa_scorer import DeQAScorer
        photos, seen = _photos(3), []
        scorer = DeQAScorer("cpu")
        scorer._loaded = True
        scorer._predict_mos = lambda image: seen.append(image.convert("RGB").tobytes()) or 3.0
        scores = scorer.score_batch(photos)
        assert built.alive == [0] * 3 and built.left() == 0
        assert seen == [photo.rgb.tobytes() for photo in photos]
        assert scores == [scorer._normalize_score(3.0)] * 3

    @pytest.mark.parametrize("count", [1, 3])
    def test_the_qwen3_taggers_read_the_kept_memory(self, built, count):
        from models import vlm_tagger
        vlm_tagger._ensure_imports()
        seen = []

        def apply_chat_template(messages, **kwargs):
            image = messages[0]["content"][0]["image"]
            seen.append(image.data_ptr())
            return {"input_ids": torch.ones((1, 3), dtype=torch.long),
                    "pixel_values": torch.tensor([image.shape], dtype=torch.float32)}

        tagger = vlm_tagger.VLMTagger({"model_path": "Qwen3.5"})
        tagger.processor = SimpleNamespace(apply_chat_template=apply_chat_template,
                                           tokenizer=SimpleNamespace(pad_token_id=0))
        photos = _photos(count)
        inputs = tagger._prepare_inputs(photos)
        assert built.alive == []
        assert seen == [photo.rgb.ctypes.data for photo in photos]
        assert inputs["pixel_values"].tolist() == [[3, photo.height, photo.width] for photo in photos]

    def test_the_remote_tagger_gets_a_pillow_image(self, built):
        from models.vlm_tagger import VLMTagger
        sent = []
        backend = SimpleNamespace(generate=lambda image, prompt, tokens: sent.append(image) or "lake")
        photos = _photos(2)
        VLMTagger({}, backend=backend).tag_batch(photos)
        assert [image.tobytes() for image in sent] == [photo.rgb.tobytes() for photo in photos]


def test_a_restricted_pass_on_a_new_file_stores_its_thumbnail(tmp_path):
    pytest.importorskip("imagehash")
    from db import get_connection, init_database
    from db.thumbnails import get_thumbnail
    from processing.scorer import Facet
    from tests.test_photo_tags_sync import _result
    facet = Facet.__new__(Facet)  # bypass the model-loading __init__
    facet.db_path, facet._pending_centroid_persons = str(tmp_path / "new.db"), set()
    facet.config = SimpleNamespace(version_hash="v1")
    init_database(facet.db_path)
    path, rgb = str((tmp_path / "new.jpg").resolve()), _rgb((900, 700))
    facet.save_photos_partial([(_result(path, None), PhotoPixels(rgb), ("liqe_score",))], refresh_faces=False)
    with get_connection(facet.db_path) as conn:
        assert get_thumbnail(conn, path) == generate_photo_thumbnail(Image.fromarray(rgb))
