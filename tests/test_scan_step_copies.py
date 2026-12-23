"""Two scan steps that shed work without changing a byte.

The colour plane reads the Pillow image without a second copy, and TOPIQ NR-Face's
face detector keeps its anchor table per image size.
"""

from unittest import mock

import numpy as np
import pytest
from PIL import Image

from utils.image_loading import pil_to_bgr


def _image(mode, size):
    rng = np.random.default_rng(size[0] * 1000 + size[1])
    rgba = rng.integers(0, 256, (size[1], size[0], 4), dtype=np.uint8)
    return Image.fromarray(rgba).convert(mode)


SIZES = [(1, 1), (7, 3), (3, 40), (101, 67)]


class TestPilToBgr:
    @pytest.mark.parametrize("size", SIZES)
    @pytest.mark.parametrize("mode", ["RGB", "RGBA", "L", "P"])
    def test_matches_the_copying_form(self, mode, size):
        import cv2

        img = _image(mode, size)
        before = img.tobytes()
        try:
            expected = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
        except cv2.error:  # a single channel that this OpenCV refuses stays refused
            with pytest.raises(cv2.error):
                pil_to_bgr(img)
            return

        bgr = pil_to_bgr(img)

        assert np.array_equal(bgr, expected)
        assert bgr.shape == expected.shape and bgr.dtype == expected.dtype
        bgr[:] = 0  # the result is its own writable buffer, not a view of the photo
        assert img.tobytes() == before


class TestNrFaceInput:
    @pytest.mark.parametrize("size", SIZES)
    def test_tensor_matches_the_copying_form(self, size):
        torch = pytest.importorskip("torch")
        from models.pyiqa_scorer import PyIQAScorer

        img = _image("RGB", size)

        tensor = PyIQAScorer("topiq_nr_face", device="cpu")._preprocess_image(img)

        old = torch.from_numpy(np.array(img).astype(np.float32) / 255.0)
        assert torch.equal(tensor, old.permute(2, 0, 1).unsqueeze(0))


# Portrait, landscape, square, and sides that are no multiple of the 8/16/32 steps.
TABLE_SIZES = [(683, 1024), (1024, 683), (640, 640), (681, 1023), (1, 1), (97, 33)]


@pytest.fixture
def cached_prior(monkeypatch):
    """facexlib's detector module with Facet's cache installed, undone afterwards."""
    torch = pytest.importorskip("torch")
    pytest.importorskip("facexlib")
    from facexlib.detection import retinaface, retinaface_utils

    from models import pyiqa_scorer

    original = retinaface_utils.PriorBox
    monkeypatch.setattr(retinaface, "PriorBox", original)
    pyiqa_scorer._prior_tables.clear()
    pyiqa_scorer._cache_face_priors()
    yield torch, pyiqa_scorer, retinaface, original
    pyiqa_scorer._prior_tables.clear()


def _box(cls, size, **overrides):
    from facexlib.detection.retinaface import generate_config

    return cls({**generate_config("resnet50"), **overrides}, image_size=size)


class TestFacePriorCache:
    def test_tables_are_bit_identical_first_and_cached(self, cached_prior):
        torch, _, retinaface, original = cached_prior
        assert retinaface.PriorBox is not original

        for size in TABLE_SIZES:
            expected = _box(original, size).forward()
            for _ in range(2):
                table = _box(retinaface.PriorBox, size).forward()
                assert table.dtype == expected.dtype
                assert torch.equal(table, expected), size

    def test_a_repeated_size_is_not_computed_again(self, cached_prior):
        _, _, retinaface, original = cached_prior
        _box(retinaface.PriorBox, (64, 96)).forward()

        with mock.patch.object(original, "forward", side_effect=AssertionError("recomputed")):
            _box(retinaface.PriorBox, (64, 96)).forward()

    @pytest.mark.parametrize("overrides", [
        {"clip": True}, {"steps": [4, 16, 32]}, {"min_sizes": [[8, 32], [64, 128], [256, 512]]},
    ])
    def test_every_setting_is_part_of_the_key(self, cached_prior, overrides):
        torch, _, retinaface, original = cached_prior
        _box(retinaface.PriorBox, (97, 33)).forward()

        table = _box(retinaface.PriorBox, (97, 33), **overrides).forward()

        assert torch.equal(table, _box(original, (97, 33), **overrides).forward())

    def test_the_number_of_sizes_is_bounded(self, cached_prior):
        _, scorer_module, retinaface, _ = cached_prior

        for side in range(32, 32 + scorer_module.PRIOR_TABLES_KEPT + 3):
            _box(retinaface.PriorBox, (side, 32)).forward()

        assert len(scorer_module._prior_tables) == scorer_module.PRIOR_TABLES_KEPT

    def test_the_size_unused_for_longest_is_the_one_dropped(self, cached_prior):
        _, scorer_module, retinaface, original = cached_prior
        sizes = [(side, 32) for side in range(32, 32 + scorer_module.PRIOR_TABLES_KEPT)]
        for size in sizes:
            _box(retinaface.PriorBox, size).forward()
        _box(retinaface.PriorBox, sizes[0]).forward()
        _box(retinaface.PriorBox, (200, 32)).forward()

        with mock.patch.object(original, "forward", side_effect=AssertionError("recomputed")):
            for size in [sizes[0], *sizes[2:], (200, 32)]:
                _box(retinaface.PriorBox, size).forward()
            with pytest.raises(AssertionError, match="recomputed"):
                _box(retinaface.PriorBox, sizes[1]).forward()

    def test_a_detection_run_leaves_the_kept_table_alone(self, cached_prior):
        torch, scorer_module, retinaface, original = cached_prior
        # Untrained weights, low threshold: every line that reads the table runs.
        torch.manual_seed(0)
        detector = retinaface.RetinaFace(network_name="resnet50", device=torch.device("cpu"))
        photo = np.random.default_rng(1).integers(0, 256, (96, 128, 3), dtype=np.uint8)

        with torch.no_grad():
            first = detector.detect_faces(photo, conf_threshold=0.0)
            (kept,) = scorer_module._prior_tables.values()
            second = detector.detect_faces(photo, conf_threshold=0.0)

        assert len(first) and np.array_equal(first, second)
        assert torch.equal(kept, _box(original, (96, 128)).forward())

    def test_writing_into_a_returned_table_does_not_reach_the_cache(self, cached_prior):
        torch, _, retinaface, original = cached_prior
        for _ in range(2):
            _box(retinaface.PriorBox, (64, 96)).forward().zero_()

        assert torch.equal(_box(retinaface.PriorBox, (64, 96)).forward(),
                           _box(original, (64, 96)).forward())

    def test_installing_twice_wraps_once(self, cached_prior):
        _, scorer_module, retinaface, _ = cached_prior
        wrapped = retinaface.PriorBox

        scorer_module._cache_face_priors()

        assert retinaface.PriorBox is wrapped

    def test_an_unknown_setting_is_computed_every_time(self, cached_prior):
        torch, scorer_module, retinaface, original = cached_prior
        box = _box(retinaface.PriorBox, (64, 96))
        box.offset = 0.25  # as a changed facexlib would add

        assert torch.equal(box.forward(), _box(original, (64, 96)).forward())
        assert not scorer_module._prior_tables


class TestFacePriorCacheFallback:
    def test_missing_facexlib_changes_nothing(self, monkeypatch):
        pytest.importorskip("torch")
        from models import pyiqa_scorer

        monkeypatch.setitem(__import__("sys").modules, "facexlib.detection.retinaface", None)

        pyiqa_scorer._cache_face_priors()

    @pytest.mark.parametrize("prior_box", [None, lambda cfg, image_size: None])
    def test_a_changed_facexlib_is_left_as_it_is(self, monkeypatch, prior_box):
        pytest.importorskip("torch")
        import sys
        import types

        from models import pyiqa_scorer

        fake = types.ModuleType("facexlib.detection.retinaface")
        if prior_box is not None:
            fake.PriorBox = prior_box
        monkeypatch.setitem(sys.modules, "facexlib.detection.retinaface", fake)

        pyiqa_scorer._cache_face_priors()

        assert getattr(fake, "PriorBox", None) is prior_box

    @pytest.mark.parametrize("model_name, installs", [("topiq_nr_face", 1), ("topiq", 0)])
    def test_loading_nr_face_installs_it(self, monkeypatch, model_name, installs):
        pytest.importorskip("torch")
        from models import pyiqa_scorer

        install = mock.Mock()
        monkeypatch.setattr(pyiqa_scorer, "_cache_face_priors", install)
        monkeypatch.setattr(pyiqa_scorer, "_ensure_pyiqa", lambda: None)
        monkeypatch.setattr(pyiqa_scorer, "pyiqa", mock.Mock())

        pyiqa_scorer.PyIQAScorer(model_name, device="cpu").load()

        assert install.call_count == installs
