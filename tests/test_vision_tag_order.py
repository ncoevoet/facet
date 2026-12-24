"""The tags of a vision model are sorted by how well SigLIP 2 says they fit the photo."""

import logging

import numpy as np
import pytest

from config.category_filter import SORTED_VISION_TAGS
from models.tagger import VisionTagSorter

# Two prompts for "beach": the first fits worst of all, the second best.
PROMPT_TAGS = ["beach", "beach", "dog", "sunset", "sky"]
TEXT_VECTORS = np.array([[-1, 0], [1, 0], [0.6, 0], [0.6, 0], [0, 1]], dtype=np.float16)
PHOTO = np.array([1, 0.1], dtype=np.float32).tobytes()


@pytest.fixture
def sorter():
    return VisionTagSorter(PROMPT_TAGS, TEXT_VECTORS)


@pytest.mark.parametrize("written, expected", [
    ("sky,dog,beach", "beach,dog,sky"),
    ("sky,sunset,dog", "sunset,dog,sky"),               # equal: the order they were written in
    ("harbour,sky,a boat,beach", "beach,sky,harbour,a boat"),  # not in the vocabulary: last, as written
    ("harbour,a boat", "harbour,a boat"),
    ("dog", "dog"),
])
def test_the_best_tag_comes_first_and_none_is_added_or_dropped(sorter, written, expected):
    assert sorter.sort(written, PHOTO) == (expected, SORTED_VISION_TAGS)


@pytest.mark.parametrize("nothing", [None, ""])
def test_a_photo_without_tags_stays_without(sorter, nothing):
    assert sorter.sort(nothing, PHOTO) == (nothing, None)


def test_a_photo_without_a_fitting_vector_keeps_its_order_with_one_warning(sorter, caplog):
    for vector in (None, np.ones(3, dtype=np.float32).tobytes()):
        assert sorter.sort("sky,beach", vector) == ("sky,beach", None)
    assert [r.levelno for r in caplog.records] == [logging.WARNING]
    assert sorter.sort("sky,beach", PHOTO) == ("beach,sky", SORTED_VISION_TAGS)
