"""Only the strongest tags of a ranked list decide the category.

CLIP always fills the tag list, so its last tags are weak guesses, and a vision model also names
what is only in the background. ``photos.tag_model`` names what ranked a photo's tags; without it
every tag counts.
"""

import logging
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("cv2")
pytest.importorskip("imagehash")

from api.routers.critique import _build_category_reason
from calibrate import _analyze_tag_filters, query_facet_db
from config import ScoringConfig
from config.category_filter import SORTED_VISION_TAGS, CategoryFilter, photo_tag_sets
from config.percentile_normalizer import PercentileNormalizer
from config_resolve import defaults_path
from db.ai_edits import join_ai_edits_to_original_sets
from db.schema import init_database
from processing.scorer import Facet, _load_image_modules
from tests.test_batch_processor_e2e import FakeScorer, _FakeTechAnalyzer, _make_processor, _tiny_jpegs
from utils import load_image_from_path

CLIP = "ViT-L-14"
SIGLIP = "google/siglip2-so400m-patch16-naflex"
# "aerial" comes before "landscape" in the shipped order, so it wins wherever it counts.
TAGS = "landscape,mountain,aerial,valley,travel"
NEEDS_ALL = {"required_tags": ["landscape", "valley"], "tag_match_mode": "all"}


@pytest.fixture(scope="module")
def cfg():
    return ScoringConfig(defaults_path(), validate=False)


@pytest.mark.parametrize("tag_model, tags, expected", [
    (CLIP, TAGS, "landscape"),
    (CLIP, "landscape,aerial,mountain", "aerial"),
    (SORTED_VISION_TAGS, TAGS, "landscape"),
    (SORTED_VISION_TAGS, "landscape,aerial,mountain", "aerial"),
    (SIGLIP, TAGS, "aerial"),
    (None, TAGS, "aerial"),
])
def test_the_first_two_ranked_tags_decide(cfg, tag_model, tags, expected):
    assert Facet._determine_photo_category({"tags": tags, "tag_model": tag_model}, cfg) == expected


def test_a_category_that_needs_all_its_tags_reads_the_whole_list():
    photo = {"tags": TAGS, "tag_model": CLIP}
    needs_all = {"required_tags": ["landscape", "mountain", "valley"], "tag_match_mode": "all"}
    for filters, expected in [
            (needs_all, True),
            (needs_all | {"required_tags": ["landscape", "macro"]}, False),
            (needs_all | {"excluded_tags": ["aerial"]}, True),  # a weak guess excludes nothing
            (needs_all | {"excluded_tags": ["mountain"]}, False)]:
        category = CategoryFilter(filters)
        assert category.matches(photo) is expected
        assert category.compile({})([], photo_tag_sets(TAGS, CLIP)) is expected


def test_recompute_average_applies_the_rule(tmp_path):
    db = str(tmp_path / "library.db")
    init_database(db)
    with sqlite3.connect(db) as conn:
        conn.executemany("INSERT INTO photos (path, tags, tag_model, aesthetic) VALUES (?, ?, ?, 5.0)",
                         [("/ranked.jpg", TAGS, CLIP), ("/not_ranked.jpg", TAGS, None)])
    Facet(db_path=db, config_path=defaults_path(), lightweight=True).update_all_aggregates(use_embeddings=False)
    with sqlite3.connect(db) as conn:
        assert dict(conn.execute("SELECT path, category FROM photos")) == {
            "/ranked.jpg": "landscape", "/not_ranked.jpg": "aerial"}


def _clip_tagger():
    return SimpleNamespace(model_name=CLIP, get_tags_from_embedding=lambda *_a, **_k: TAGS.split(","))


def test_a_single_pass_scan_scores_and_stores_the_ranking_model(tmp_path):
    scorer = FakeScorer(tmp_path)
    scorer.tagger = _clip_tagger()
    scorer.get_aesthetic_and_quality_batch = lambda pil, _clip: [(7.0, b"vector", 8.0, "clip-mlp") for _ in pil]
    scored = []
    scorer.calculate_aggregate_logic = lambda metrics: (scored.append(metrics["tag_model"]) or 7.5, "landscape")
    _make_processor(scorer).process_files(_tiny_jpegs(tmp_path, 1), show_metrics=False)
    assert scored == [CLIP]
    assert [(r["tags"], r["tag_model"]) for r in scorer.saved] == [(TAGS, CLIP)]


def test_the_dry_run_preview_shows_the_category_a_scan_stores(tmp_path, cfg):
    class Tech(_FakeTechAnalyzer):
        def get_histogram_data(self, img_cv, cache=None, **_thresholds):
            return super().get_histogram_data(img_cv, cache=cache)

    _load_image_modules()  # lazy module globals
    scorer = FakeScorer(tmp_path)
    scorer.tech_analyzer = Tech()
    scorer.tagger = _clip_tagger()
    scorer.get_aesthetic_and_quality = lambda _pil: (7.0, b"vector", 8.0, "clip-mlp")
    scorer.calculate_aggregate_logic = lambda metrics: (7.5, Facet._determine_photo_category(metrics, cfg))
    path = _tiny_jpegs(tmp_path, 1)[0]
    pil, cv = load_image_from_path(Path(path))
    res = Facet.score_photo_from_pil(scorer, pil, cv, path)
    assert (res["tags"], res["tag_model"], res["category"]) == (TAGS, CLIP, "landscape")


def test_an_edit_that_takes_the_tags_takes_their_ranking(tmp_path):
    db = str(tmp_path / "library.db")
    init_database(db)
    with sqlite3.connect(db) as conn:
        conn.executemany("INSERT INTO photos (path, filename, tags, tag_model) VALUES (?, ?, ?, ?)",
                         [("/a.jpg", "a.jpg", TAGS, CLIP), ("/a_edit.jpg", "a_edit.jpg", None, None)])
        conn.execute("INSERT INTO photo_ai_edits (edit_path, source_path, tool, revision) "
                     "VALUES ('/a_edit.jpg', '/a.jpg', 'antigravity-gemini', 1)")
        join_ai_edits_to_original_sets(conn, ["/a_edit.jpg"])
        assert conn.execute("SELECT tags, tag_model FROM photos WHERE path = '/a_edit.jpg'").fetchone() == (TAGS, CLIP)


def test_the_category_reason_names_only_the_deciding_tags(cfg):
    photo = {"tags": TAGS, "tag_model": CLIP}
    details = _build_category_reason(photo, "landscape", cfg)["details"]
    assert [d["tags"] for d in details if d["key"] == "tags"] == [["landscape", "mountain"]]


def test_the_category_reason_of_an_all_tags_category_names_every_tag(cfg, monkeypatch):
    monkeypatch.setattr(cfg, "get_category_config", lambda name: {"filters": NEEDS_ALL})
    details = _build_category_reason({"tags": TAGS, "tag_model": CLIP}, "landscape", cfg)["details"]
    assert [d["tags"] for d in details if d["key"] == "tags"] == [["landscape", "valley"]]


@pytest.mark.parametrize("required, missing", [(["landscape", "valley"], []), (["landscape", "macro"], [["macro"]])])
def test_the_filter_help_reads_the_whole_list_for_an_all_tags_category(
        edition_client, seed_photos_prefix, monkeypatch, required, missing):
    target = {"name": "calm", "filters": NEEDS_ALL | {"required_tags": required}}
    monkeypatch.setattr("api.routers.comparison.server_scoring_config",
                        lambda: SimpleNamespace(get_categories=lambda: [target]))
    path = "/tag_limit/c.jpg"
    seed_photos_prefix("/tag_limit/", [{"path": path, "filename": "c.jpg", "category": "landscape",
                                        "tags": TAGS, "tag_model": CLIP, "mean_luminance": 0.5}])
    data = edition_client.post("/api/comparison/suggest_filters",
                               json={"path": path, "target_category": "calm"}).json()
    assert [c["missing"] for c in data["conflicts"] if c["filter"] == "required_tags"] == missing


def test_the_filter_help_reports_a_tag_that_does_not_count(edition_client, seed_photos_prefix):
    path = "/tag_limit/a.jpg"
    seed_photos_prefix("/tag_limit/", [{"path": path, "filename": "a.jpg", "category": "landscape",
                                        "tags": TAGS, "tag_model": CLIP, "mean_luminance": 0.5}])
    data = edition_client.post("/api/comparison/suggest_filters",
                               json={"path": path, "target_category": "aerial"}).json()
    assert [c["actual"] for c in data["conflicts"] if c["filter"] == "required_tags"] == [["landscape", "mountain"]]


@pytest.mark.parametrize("tag_model, found", [(CLIP, []), (None, [["aerial"]])])
def test_the_filter_help_ignores_an_excluded_tag_that_does_not_count(
        edition_client, seed_photos_prefix, monkeypatch, tag_model, found):
    target = {"name": "calm", "filters": {"required_tags": ["landscape"], "excluded_tags": ["aerial"]}}
    monkeypatch.setattr("api.routers.comparison.server_scoring_config",
                        lambda: SimpleNamespace(get_categories=lambda: [target]))
    path = "/tag_limit/b.jpg"
    seed_photos_prefix("/tag_limit/", [{"path": path, "filename": "b.jpg", "category": "landscape",
                                        "tags": TAGS, "tag_model": tag_model, "mean_luminance": 0.5}])
    data = edition_client.post("/api/comparison/suggest_filters",
                               json={"path": path, "target_category": "calm"}).json()
    assert [c["found"] for c in data["conflicts"] if c["filter"] == "excluded_tags"] == found


@pytest.fixture()
def two_photos(tmp_path):
    """The same tags twice, once ranked by CLIP and once not."""
    db = str(tmp_path / "library.db")
    init_database(db)
    with sqlite3.connect(db) as conn:
        conn.executemany(
            "INSERT INTO photos (path, filename, tags, tag_model, aggregate, aesthetic) VALUES (?, ?, ?, ?, ?, 5.0)",
            [("/ranked.jpg", "1.jpg", TAGS, CLIP, 6.0), ("/not_ranked.jpg", "2.jpg", TAGS, None, 8.0)])
    return db


def test_calibration_reads_the_deciding_tags(two_photos, caplog):
    photos = query_facet_db(two_photos, include_extra=True)
    with caplog.at_level(logging.INFO):
        _analyze_tag_filters("landscape", [], photos, {"required_tags": ["Landscape"]})
        assert "Missing required tags" not in caplog.text
        _analyze_tag_filters("aerial", [], photos, {"required_tags": ["aerial"]})
    assert "Missing required tags: 1/2 (50%)" in caplog.text


def test_calibration_reads_the_whole_list_for_an_all_tags_category(two_photos, caplog):
    photos = query_facet_db(two_photos, include_extra=True)
    with caplog.at_level(logging.INFO):
        _analyze_tag_filters("calm", [], photos, NEEDS_ALL)
        assert "Missing required tags" not in caplog.text
        _analyze_tag_filters("calm", [], photos, NEEDS_ALL | {"required_tags": ["landscape", "macro"]})
    assert "Missing required tags: 2/2 (100%)" in caplog.text


def test_the_tag_statistics_count_the_deciding_tags(two_photos, cfg, caplog):
    with caplog.at_level(logging.INFO, logger="facet.normalizer"):
        PercentileNormalizer(two_photos).print_database_statistics(config=cfg, verbose=True)
    # name, count, enough samples, mean aggregate, mean aesthetic, mean composition (unknown here)
    rows = {r.args[0]: r.args[1:] for r in caplog.records if isinstance(r.args, tuple) and len(r.args) == 6}
    assert rows["landscape"] == (2, "x", 7.0, 5.0, 0)
    assert rows["aerial"] == (1, "x", 8.0, 5.0, 0)
