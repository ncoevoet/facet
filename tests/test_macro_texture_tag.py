"""The shipped ``macro`` category does not take a photo on the ``texture_macro`` tag alone.

The vision-model tagger gives ``texture_macro`` to most food photos and to other detailed
subjects. ``macro`` comes before ``food``, ``wildlife`` and ``architecture``, so it took them
all. Real close-ups carry another macro tag as well. These tests name
``config/scoring_config.default.json`` explicitly (a developer's own ``scoring_config.json``
overrides it) and pin the outcome through both category paths: ``ScoringConfig.determine_category``
and the scorer's ``_determine_photo_category``.
"""

import pytest

from config.scoring_config import ScoringConfig
from config_resolve import defaults_path
from processing.scorer import Facet


@pytest.fixture(scope="module")
def cfg():
    return ScoringConfig(defaults_path(), validate=False)


def _both_paths(cfg, tags):
    """The category through the filter engine and through the scorer's row-based wrapper."""
    photo = {"tags": tags, "face_count": 0, "face_ratio": 0.0, "is_group_portrait": 0,
             "is_silhouette": 0, "is_monochrome": 0, "mean_luminance": 0.45}
    return cfg.determine_category(photo), Facet.__new__(Facet)._determine_photo_category(photo, cfg)


@pytest.mark.parametrize(("tags", "category"), [
    ("food,texture_macro,product", "food"),
    ("animal,texture_macro,wildlife", "wildlife"),
    ("architecture,texture_macro,reflection", "architecture"),
])
def test_a_texture_tag_does_not_turn_another_subject_into_macro(cfg, tags, category):
    assert _both_paths(cfg, tags) == (category, category)


@pytest.mark.parametrize("tag", ["macro", "insect", "butterfly", "dewdrop", "crystal", "pollen", "flower"])
def test_every_other_macro_tag_still_makes_a_photo_macro(cfg, tag):
    assert _both_paths(cfg, f"{tag},texture_macro") == ("macro", "macro")


def test_the_texture_tag_stays_in_the_vocabulary(cfg):
    assert "texture_macro" in cfg.get_tag_vocabulary()
