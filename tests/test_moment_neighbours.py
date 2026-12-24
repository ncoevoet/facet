"""Moments of new photos: the labelled photos around them count, in time order, and keep their own label."""

import logging
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np
import pytest

import facet
from config import ScoringConfig
from db.schema import init_database
from models.moment_classifier import MomentClassifier
from tests.conftest import insert_photo

CONFIG = ScoringConfig(str(Path(__file__).parents[1] / "config/scoring_config.default.json"), validate=False)
ORDER = CONFIG.get_moment_transitions()["order"]
SURE = {"beach": 0.9}
UNSURE = {"beach": 0.40, "dining": 0.45}   # beach beside a sure one, dining alone
UNREADABLE = [None, "", "0000:00:00 00:00:00", "2024:06:00 00:00:00"]


@pytest.fixture
def event_db(tmp_path, monkeypatch):
    """A library from ``(name, minute or date, {moment: probability}, label)`` rows; the vector is the probabilities."""
    def classify(self, embedding, _photo, signal):
        probs = np.frombuffer(embedding, dtype=np.float32)
        return probs, self.moments[int(np.argmax(probs))]

    monkeypatch.setattr("models.moment_classifier.build_prompt_matrix", lambda *_: (None, None))
    monkeypatch.setattr(MomentClassifier, "classify_with_probs", classify)
    monkeypatch.setattr(MomentClassifier, "scores", lambda *_: {"beach": 0.5})

    def build(rows, name="event.db"):
        db = str(tmp_path / name)
        init_database(db)
        with closing(sqlite3.connect(db)) as conn:
            for photo, when, peaks, label in rows:
                probs = np.array([peaks.get(moment, 0.0) for moment in ORDER], dtype=np.float32)
                probs += (1 - probs.sum()) / len(ORDER)
                insert_photo(conn, {
                    "path": f"/e/{photo}.jpg", "filename": f"{photo}.jpg", "clip_embedding": probs.tobytes(),
                    "date_taken": f"2024:06:15 10:{when:02d}:00" if isinstance(when, int) else when,
                    "narrative_moment": label, "narrative_moment_confidence": 0.77 if label else None})
            conn.commit()
        return db
    return build


def _detect(db, **options):
    clip = {"model": None, "model_name": "m", "backend": "transformers", "embedding_dim": len(ORDER)}
    manager = SimpleNamespace(device="cpu", load_text_encoder=lambda: clip)
    return facet.run_moment_detection(db, CONFIG, model_manager=manager, **options)


def _labels(db):
    with closing(sqlite3.connect(db)) as conn:
        return {name[:-4]: (label, confidence) for name, label, confidence in conn.execute(
            "SELECT filename, narrative_moment, narrative_moment_confidence FROM photos")}


@pytest.mark.parametrize("when", [None, "", 5])
def test_photos_with_the_same_date_are_smoothed_in_path_order(event_db, when):
    peaks = [SURE, UNSURE, {"dining": 0.6}, UNSURE, {"concert": 0.5, "beach": 0.3}, SURE]
    rows = [(f"{n}", when, p, None) for n, p in enumerate(peaks)]
    found = []
    for name, order in (("a.db", rows), ("b.db", rows[::-1]), ("c.db", rows[1::2] + rows[::2])):
        db = event_db(order, name)
        _detect(db)
        found.append(_labels(db))
    assert found[0] == found[1] == found[2]


EVENT = [("a", 1, SURE), ("b", 2, SURE), ("c", 3, UNSURE), ("d", 4, UNSURE), ("e", 5, SURE), ("f", 6, SURE),
         ("u", None, UNSURE), ("v", "", UNSURE)]


@pytest.mark.parametrize("first_scan", ["ab", "ef", "abef", "af", "uv", "abuv", "cd"])
def test_an_event_scanned_twice_is_labelled_like_one_scan(event_db, first_scan):
    whole = event_db([(*row, None) for row in EVENT], "whole.db")
    _detect(whole)
    twice = event_db([(*row, "pets" if row[0] in first_scan else None) for row in EVENT])

    result = _detect(twice)

    expected = _labels(whole)
    assert {name: label for name, (label, _) in expected.items()} == {
        **dict.fromkeys("abcdef", "beach"), **dict.fromkeys("uv", "dining")}
    assert _labels(twice) == {n: ("pets", 0.77) if n in first_scan else label for n, label in expected.items()}
    assert result["labeled"] == len(EVENT) - len(first_scan) == sum(result["spread"].values())


@pytest.mark.parametrize("neighbour, label", [
    (("n", 3, SURE, "other"), "beach"),                     # evaluated, no moment: still a neighbour
    (("n", "2024:06:15 04:05:00", SURE, "beach"), "beach"),
    (("n", "2024:06:15 04:03:59", SURE, "beach"), "dining"),   # more than six hours earlier
    *[(("n", when, SURE, "beach"), "dining") for when in UNREADABLE],
])
def test_which_photos_count_as_neighbours(event_db, neighbour, label):
    db = event_db([neighbour, ("new", 4, UNSURE, None)])
    _detect(db)
    assert _labels(db)["new"][0] == label
    assert _labels(db)["n"] == (neighbour[3], 0.77)


@pytest.mark.parametrize("only_missing", [True, False])
@pytest.mark.parametrize("when", UNREADABLE)
def test_an_undated_photo_is_not_smoothed_with_a_dated_event(event_db, when, only_missing):
    undated = ("new", when, UNSURE, None)
    alone = event_db([undated], "alone.db")
    beside = event_db([undated, ("a", "2024:05:31 23:50:00", SURE, "beach"), ("b", "2024:06:01 00:10:00", SURE, None)])
    for db in (alone, beside):
        _detect(db, only_missing=only_missing)
    assert _labels(beside)["new"] == _labels(alone)["new"] == ("dining", mock.ANY)


def test_undated_photos_are_smoothed_only_with_those_of_the_same_run(event_db):
    db = event_db([("old", "", SURE, "beach"), ("new", "", UNSURE, None), ("dated", 4, SURE, None)])
    _detect(db)
    assert _labels(db)["new"][0] == "dining"
    _detect(db, only_missing=False)
    assert _labels(db)["new"][0] == "beach"


@pytest.mark.parametrize("label", ["beach", None])
def test_an_unreadable_date_does_not_part_an_event(event_db, label):
    db = event_db([("a", "2024:05:31 23:50:00", SURE, label), ("bad", "2024:06:00 00:00:00", {"dining": 0.9}, None),
                   ("new", "2024:06:01 00:10:00", UNSURE, None)])
    _detect(db)
    assert _labels(db)["new"][0] == "beach"


def test_a_photo_without_a_label_is_no_neighbour(event_db):
    db = event_db([("new", 4, UNSURE, None), ("next", 5, SURE, None)])
    _detect(db, limit=1)
    assert _labels(db) == {"new": ("dining", mock.ANY), "next": (None, None)}


def test_relabelling_everything_needs_no_neighbours(event_db, monkeypatch):
    monkeypatch.setattr(facet, "_labelled_neighbours", mock.Mock(side_effect=AssertionError))
    db = event_db([(*row, "pets") for row in EVENT[:6]])
    _detect(db, only_missing=False)
    assert {label for label, _ in _labels(db).values()} == {"beach"}


def test_a_dry_run_with_neighbours_reports_only_the_new_photo(event_db, caplog):
    db = event_db([("a", 3, SURE, "beach"), ("new", 4, UNSURE, None), ("z", 5, SURE, "beach")])
    before = _labels(db), Path(db).read_bytes()
    with caplog.at_level(logging.INFO, logger=facet.logger.name):
        result = _detect(db, dry_run=True, verbose_count=5)
    assert result == {"labeled": 0, "would_label": 1, "spread": {"beach": 1}}
    assert [word for word in caplog.text.split() if word.startswith("/e/")] == ["/e/new.jpg"]
    assert (_labels(db), Path(db).read_bytes()) == before


def _neighbour_reads(db):
    """The neighbours of the photos without a label, and the query plan of every read that finds them."""
    plans = []
    with closing(sqlite3.connect(db)) as conn:
        conn.row_factory = sqlite3.Row
        timeline = conn.execute("SELECT path, date_taken FROM photos WHERE narrative_moment IS NULL "
                                "ORDER BY date_taken, path").fetchall()

        def execute(sql, values):
            plans.extend(r["detail"] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, values))
            return conn.execute(sql, values)

        return facet._labelled_neighbours(SimpleNamespace(execute=execute), timeline), plans


def test_a_run_of_new_photos_reads_a_few_neighbours_through_an_index(event_db, monkeypatch):
    monkeypatch.setattr(facet, "MOMENT_CONTEXT_PHOTOS", 2)
    new = {10, 11, 13, 40}
    found, plans = _neighbour_reads(event_db([
        (f"{n:02d}", f"2024:06:{15 + n // 30} 10:{n // 4:02d}:00", SURE, None if n in new else "beach")
        for n in range(60)]))   # four photos a minute, a night after 30
    assert sorted(found) == [f"/e/{n:02d}.jpg" for n in (8, 9, 12, 14, 15, 38, 39, 41, 42)]
    assert len(plans) == 7
    assert all(plan.startswith("SEARCH photos USING COVERING INDEX") and "(date_taken" in plan for plan in plans[:6]), plans
    assert "(path=?)" in plans[6]


def test_neighbours_are_read_up_to_the_first_gap_of_more_than_six_hours(event_db):
    before = {"kept1": "2024:06:15 04:00:00", "bad": "2024:06:15 01:00", "kept2": "2024:06:14 22:00:00",
              "cut1": "2024:06:14 15:59:59", "cut2": "2024:06:14 15:59:00"}
    after = {"kept3": "2024:06:15 16:00:00", "kept4": "2024:06:15 22:00:00",
             "cut3": "2024:06:16 04:00:01", "cut4": "2024:06:16 04:01:00"}
    found, _ = _neighbour_reads(event_db(
        [("new", "2024:06:15 10:00:00", UNSURE, None),
         *((name, when, SURE, "beach") for name, when in (before | after).items())]))
    assert sorted(found) == [f"/e/kept{n}.jpg" for n in (1, 2, 3, 4)]


def test_a_first_scan_looks_up_no_photo_for_its_label(event_db):
    found, plans = _neighbour_reads(event_db([(f"{n:02d}", n, SURE, None) for n in range(30)]))
    assert found == {}
    assert len(plans) == 3 and all("COVERING INDEX" in plan for plan in plans), plans
