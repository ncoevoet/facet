"""Tests for the pure helper functions in analyzers.capsule_generator.

Covers the GPU/DB-free logic: geo distance, tag parsing, stable IDs, season
mapping, cover-photo selection, capsule sorting, overlap deduplication, and
lens filtering. The DB-backed _generate_* functions are not covered here.
"""

import inspect
import re
import sqlite3
import time
from datetime import date
from pathlib import Path

import pytest

import analyzers.capsule_generator as cg
from analyzers.capsule_generator import (
    _count_tags,
    _deduplicate_capsules,
    _haversine_km,
    _is_junk_lens,
    _month_to_season,
    _parse_tags,
    _pick_cover_photo,
    _sort_capsules,
    _stable_id,
    _week_title_params,
)

DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "config" / "scoring_config.default.json"


class TestStableId:
    def test_deterministic(self):
        assert _stable_id("a", "b") == _stable_id("a", "b")

    def test_length_is_12(self):
        assert len(_stable_id("anything")) == 12

    def test_distinct_inputs_differ(self):
        assert _stable_id("a", "b") != _stable_id("b", "a")


class TestMonthToSeason:
    @pytest.mark.parametrize("month,season", [
        (3, "spring"), (4, "spring"), (5, "spring"),
        (6, "summer"), (7, "summer"), (8, "summer"),
        (9, "autumn"), (10, "autumn"), (11, "autumn"),
        (12, "winter"), (1, "winter"), (2, "winter"),
    ])
    def test_all_months(self, month, season):
        assert _month_to_season(month) == season


class TestHaversine:
    def test_same_point_is_zero(self):
        assert _haversine_km(48.85, 2.35, 48.85, 2.35) == pytest.approx(0.0, abs=1e-6)

    def test_paris_to_london(self):
        # Paris (48.8566, 2.3522) -> London (51.5074, -0.1278) is ~343 km.
        d = _haversine_km(48.8566, 2.3522, 51.5074, -0.1278)
        assert d == pytest.approx(343, abs=10)


class TestParseTags:
    def test_empty_and_none(self):
        assert _parse_tags("") == []
        assert _parse_tags(None) == []

    def test_json_array(self):
        assert _parse_tags('["beach", "sunset"]') == ["beach", "sunset"]

    def test_comma_separated(self):
        assert _parse_tags("beach, sunset, ocean") == ["beach", "sunset", "ocean"]

    def test_malformed_json_returns_empty(self):
        assert _parse_tags('["unterminated') == []

    def test_strips_quotes_and_blanks(self):
        assert _parse_tags('"beach", , "sunset"') == ["beach", "sunset"]


class TestCountTags:
    def test_aggregates_across_photos(self):
        photos = [
            {"tags": '["beach", "sunset"]'},
            {"tags": '["beach", "ocean"]'},
            {"tags": ""},
        ]
        counts = _count_tags(photos)
        assert counts["beach"] == 2
        assert counts["sunset"] == 1
        assert counts["ocean"] == 1

    def test_handles_none_tags(self):
        assert dict(_count_tags([{"tags": None}])) == {}


class TestPickCoverPhoto:
    def test_empty_returns_empty_string(self):
        assert _pick_cover_photo([], "cap1") == ""

    def test_returns_a_top_candidate(self):
        paths = ["a", "b", "c", "d", "e", "f"]
        assert _pick_cover_photo(paths, "cap1", top_n=3) in paths[:3]

    def test_deterministic_within_freshness_window(self):
        paths = ["a", "b", "c", "d", "e"]
        assert _pick_cover_photo(paths, "cap1") == _pick_cover_photo(paths, "cap1")

    def test_zero_freshness_seconds_does_not_raise(self):
        paths = ["a", "b", "c", "d", "e"]
        assert _pick_cover_photo(paths, "cap1", capsule_config={"freshness_hours": 0}) in paths


class TestSortCapsules:
    def test_preserves_all_capsules(self):
        result = _sort_capsules([{"type": "golden"}, {"type": "golden"}, {"type": "year"}])
        assert len(result) == 3

    def test_interleaves_types(self):
        # 3 golden + 1 year: round-robin must not bury 'year' at the end.
        result = _sort_capsules([
            {"type": "golden"}, {"type": "golden"}, {"type": "golden"}, {"type": "year"},
        ])
        types = [c["type"] for c in result]
        assert "year" in types[:2]

    def test_removes_internal_priority_key(self):
        result = _sort_capsules([{"type": "golden"}])
        assert "_priority" not in result[0]


class TestDeduplicateCapsules:
    def test_keeps_low_overlap(self):
        capsules = [
            {"params": {"paths": ["a", "b", "c"]}},
            {"params": {"paths": ["d", "e", "f"]}},
        ]
        assert len(_deduplicate_capsules(capsules)) == 2

    def test_removes_high_overlap(self):
        capsules = [
            {"params": {"paths": ["a", "b", "c", "d"]}},
            {"params": {"paths": ["a", "b", "c", "e"]}},  # 3/4 overlap > 0.6
        ]
        assert len(_deduplicate_capsules(capsules)) == 1

    def test_keeps_capsules_without_paths(self):
        capsules = [{"params": {}}, {"params": {"paths": []}}, {"type": "x"}]
        assert len(_deduplicate_capsules(capsules)) == 3


class TestIsJunkLens:
    @pytest.mark.parametrize("lens", ["", None, "abc", "123456", "12:34:56", "---"])
    def test_junk(self, lens):
        assert _is_junk_lens(lens) is True

    @pytest.mark.parametrize("lens", ["EF 50mm f/1.8", "XF 23mm", "Sony FE 24-70"])
    def test_real(self, lens):
        assert _is_junk_lens(lens) is False


class TestGroupedCapsuleTitleTemplate:
    """Regression: a grouped capsule's title must go through its title_tpl.

    day_of_week's title_tpl is "Best of {value}s" — the grouped-dimension
    builder in ``_generate_dimension_capsules`` used to set ``title`` to the
    bare display value directly, skipping the template entirely, so the
    generated title/alt-text read "Monday" instead of "Best of Mondays".
    """

    def test_title_wraps_value_in_its_template(self, tmp_path, monkeypatch):
        import sqlite3

        import analyzers.capsule_generator as cg
        from db.schema import init_database

        # Swap in a bare column so this test isolates the templating logic from
        # the date expression. The grouped subquery's date-expression resolution
        # is covered separately by test_real_date_expr_groups_without_error.
        patched_dim = dict(cg._DIMENSIONS["day_of_week"])
        patched_dim["sql_expr"] = "star_rating"
        patched_dim["value_map"] = {5: "Monday"}
        monkeypatch.setitem(cg._DIMENSIONS, "day_of_week", patched_dim)

        db_path = str(tmp_path / "cap.db")
        init_database(db_path)
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        # 3 five-star photos stand in for "3 photos taken on a Monday".
        conn.executemany(
            "INSERT INTO photos (path, filename, aggregate, star_rating) VALUES (?, ?, ?, ?)",
            [(f"/p/{i}.jpg", f"{i}.jpg", 8.0, 5) for i in range(3)],
        )
        conn.commit()

        capsule_config = {"day_of_week": {"min_photos": 3}}
        capsules = cg._generate_dimension_capsules(
            conn, capsule_config, min_aggregate=6.0, vis=("1=1", []), user_id=None,
        )
        conn.close()

        monday_capsules = [c for c in capsules if c["type"] == "day_of_week"]
        assert monday_capsules, "expected a day_of_week capsule for the 3 five-star photos"
        assert monday_capsules[0]["title"] == "Best of Mondays"

    def test_real_date_expr_groups_without_error(self, tmp_path):
        """The real strftime(date_taken) grouped query must resolve, not be
        swallowed by ``except Exception``. Regression for the grouped subquery
        re-evaluating a date expression against a scope where date_taken is
        gone ("no such column: date_taken")."""
        import sqlite3

        import analyzers.capsule_generator as cg
        from db.schema import init_database


        db_path = str(tmp_path / "cap.db")
        init_database(db_path)
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        # 20 photos all on 2024-03-11 (a Monday) — uses the real, unpatched
        # day_of_week sql_expr CAST(strftime('%w', ...) AS INTEGER).
        conn.executemany(
            "INSERT INTO photos (path, filename, aggregate, date_taken) VALUES (?, ?, ?, ?)",
            [(f"/p/{i}.jpg", f"{i}.jpg", 8.0, "2024:03:11 10:00:00") for i in range(20)],
        )
        conn.commit()

        capsule_config = {"day_of_week": {"min_photos": 3}}
        capsules = cg._generate_dimension_capsules(
            conn, capsule_config, min_aggregate=6.0, vis=("1=1", []), user_id=None,
        )
        conn.close()

        dow = [c for c in capsules if c["type"] == "day_of_week"]
        assert dow, "real strftime date expr must produce a day_of_week capsule"
        assert dow[0]["title"] == "Best of Mondays"


def _seed_cross_library(conn):
    """A library in which every cross-dimension combo has photos to group."""
    import itertools

    conn.executemany("INSERT INTO persons (id, name) VALUES (?, ?)", [(1, "Ann"), (2, "Ben"), (3, None)])
    grid = itertools.product(
        ("Canon R5", "Sony A7 IV"), ("RF 50mm F1.2", "XF 23mm F2"), (2023, 2024, 2025),
        (28.0, 200.0, None), (1, 2, 3),
    )
    for i, (camera, lens, year, focal, person) in enumerate(grid):
        for n in range(12):
            path = f"/lib/{i}-{n}.jpg"
            # One photo in twelve has no date: it must not become a "None" capsule.
            taken = None if n == 11 else f"{year}:03:11 10:00:00"
            conn.execute(
                "INSERT INTO photos (path, filename, aggregate, date_taken, camera_model, lens_model,"
                " focal_length, category, composition_pattern, aesthetic, aesthetic_iaa, comp_score,"
                " tech_sharpness, face_quality)"
                " VALUES (?, ?, 8.0, ?, ?, ?, ?, 'street', 'cross', 8.0, 8.0, 8.0, 8.0, 8.0)",
                (path, f"{i}-{n}.jpg", taken, camera, lens, focal),
            )
            conn.execute(
                "INSERT INTO faces (photo_path, face_index, person_id, embedding) VALUES (?, 0, ?, x'00')",
                (path, person),
            )
            conn.execute("INSERT INTO photo_tags (photo_path, tag) VALUES (?, 'beach')", (path,))
    conn.commit()


@pytest.fixture(scope="module")
def cross_library(tmp_path_factory):
    from db.schema import init_database

    db_path = str(tmp_path_factory.mktemp("cross") / "cap.db")
    init_database(db_path)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    _seed_cross_library(conn)
    yield conn
    conn.close()


class TestCrossDimensionCapsules:
    """Regression: the cross builder re-evaluated each dimension expression in
    the outer SELECT, where its column is gone, and the handler hid the error."""

    @pytest.mark.parametrize("dim_a,dim_b", cg._CROSS_DIMENSIONS)
    def test_combo_queries_and_groups(self, cross_library, monkeypatch, caplog, dim_a, dim_b):
        monkeypatch.setattr(cg, "_CROSS_DIMENSIONS", [(dim_a, dim_b)])
        caplog.set_level("DEBUG", logger="facet.capsules")

        capsules = cg._generate_dimension_capsules(
            cross_library, {"max_dimension_capsules": 10_000}, min_aggregate=6.0,
            vis=("1=1", []), user_id=None,
        )

        assert [r.getMessage() for r in caplog.records if "query failed" in r.getMessage()] == []
        combo = [c for c in capsules if c["type"] == f"{dim_a}_{dim_b}"]
        assert combo, "expected at least one capsule"
        for capsule in combo:
            values = capsule["title_params"].values()
            assert not {"None", ""} & {str(v) for v in values}, capsule["title"]
            if "person" in (dim_a, dim_b):
                assert {"Ann", "Ben"} & set(values), capsule["title"]


# The combos that produced nothing until the cross query was fixed.
_REPAIRED_COMBOS = {
    ("camera", "year"), ("camera", "month"), ("lens", "year"), ("lens", "month"),
    ("tag", "year"), ("tag", "month"), ("person", "year"), ("person", "month"),
    ("person", "lens"), ("person", "camera"), ("person", "tag"), ("composition", "year"),
    ("focal_range", "category"), ("focal_range", "year"), ("category", "year"),
}


@pytest.fixture(scope="module")
def mixed_library(tmp_path_factory):
    """Independently drawn attributes and distinct scores, so that capsules
    overlap only partly and both the budget and the overlap dedup have a say."""
    import random
    from db.schema import init_database

    db_path = str(tmp_path_factory.mktemp("mixed") / "cap.db")
    init_database(db_path)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    rng = random.Random(7)
    conn.executemany("INSERT INTO persons (id, name) VALUES (?, ?)", [(1, "Ann"), (2, "Ben"), (3, None)])
    for i in range(900):
        path = f"/lib/{i}.jpg"
        taken = f"{rng.choice((2023, 2024, 2025))}:{rng.choice((3, 7)):02d}:{rng.randint(1, 28):02d} 10:00:00"
        scores = [rng.uniform(5, 10) for _ in range(5)]
        conn.execute(
            "INSERT INTO photos (path, filename, aggregate, date_taken, camera_model, lens_model, focal_length,"
            " category, composition_pattern, aesthetic, aesthetic_iaa, comp_score, tech_sharpness, face_quality)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (path, f"{i}.jpg", 6.0 + (i * 7919 % 900) / 225, taken, rng.choice(("Canon R5", "Sony A7 IV")),
             rng.choice(("RF 50mm F1.2", "XF 23mm F2")), rng.choice((28.0, 200.0)),
             rng.choice(("street", "food")), rng.choice(("cross", "horizontal")), *scores),
        )
        conn.execute(
            "INSERT INTO faces (photo_path, face_index, person_id, embedding) VALUES (?, 0, ?, x'00')",
            (path, rng.choice((1, 2, 3))),
        )
        conn.execute("INSERT INTO photo_tags (photo_path, tag) VALUES (?, ?)", (path, rng.choice(("beach", "dog"))))
    conn.commit()
    yield conn
    conn.close()


class TestRepairedCombosDisplaceNothing:
    """The repaired combos share a budget and an overlap dedup with the capsules
    that already worked, so they must never cost one of those its place."""

    @pytest.mark.parametrize("budget_is_full", [True, False], ids=["budget", "overlap-dedup"])
    def test_earlier_capsules_survive(self, mixed_library, monkeypatch, budget_is_full):
        repaired_types = {f"{a}_{b}" for a, b in _REPAIRED_COMBOS}
        earlier = [c for c in cg._CROSS_DIMENSIONS if c not in _REPAIRED_COMBOS]
        # The specialized generators run first and share no budget: leave them out.
        settings = {
            "reverse_geocoding": False, "max_photos_per_capsule": 20, "max_photo_overlap": 0.5,
            "disabled_generators": [
                "journey", "faces_of", "seasonal", "golden", "color_story", "this_week_years_ago", "location",
                "person_pairs", "seeded", "progress", "color_palette", "rare_pair", "favorites", "star_rating",
            ],
            "max_dimension_capsules": 10_000,
        }
        if budget_is_full:
            # Just enough room for what already worked.
            with monkeypatch.context() as m:
                m.setattr(cg, "_CROSS_DIMENSIONS", earlier)
                settings["max_dimension_capsules"] = len(cg._generate_dimension_capsules(
                    mixed_library, settings, min_aggregate=6.0, vis=("1=1", []), user_id=None,
                ))

        def earlier_capsules():
            capsules = cg.generate_all_capsules(mixed_library, config={"capsules": settings})
            return {c["id"]: c["params"]["paths"] for c in capsules if c["type"] not in repaired_types}

        with_repaired = earlier_capsules()
        monkeypatch.setattr(cg, "_CROSS_DIMENSIONS", earlier)

        assert with_repaired == earlier_capsules()


class TestWeekTitleParams:
    """Regression: the week capsule must supply both {year} and {week} i18n
    placeholders, because every translation of ``capsules.week_title`` uses
    both (e.g. en "Week {week}, {year}", zh "{year} 年第 {week} 周").

    The SQL group value from ``strftime('%Y-W%W', ...)`` is a single string
    like ``"2026-W32"``; without splitting it, the templates received only
    ``{"week": "2026-W32"}`` and the missing ``{year}`` was interpolated
    verbatim as a literal ``{year}`` in the UI.
    """

    @pytest.mark.parametrize(
        "raw, expected",
        [
            ("2026-W32", {"year": "2026", "week": "32"}),
            ("2025-W00", {"year": "2025", "week": "0"}),
            ("2024-W53", {"year": "2024", "week": "53"}),
            # %W zero-pads to two digits; normalise to "5" not "05"
            ("2024-W05", {"year": "2024", "week": "5"}),
        ],
    )
    def test_splits_standard_week_group_value(self, raw, expected):
        assert _week_title_params(raw) == expected

    @pytest.mark.parametrize("raw", ["junk", "", "2026", "W32", "2026-W"])
    def test_unknown_format_degrades_safely(self, raw):
        # Must never raise; falling back to {} means the template just
        # interpolates whatever params the caller already had.
        assert _week_title_params(raw) == {}

    def test_generated_week_capsule_has_both_params(self, tmp_path):
        """End-to-end: a real week group must emit title_params with both
        ``year`` and ``week`` populated."""
        import sqlite3

        import analyzers.capsule_generator as cg
        from db.schema import init_database


        db_path = str(tmp_path / "cap.db")
        init_database(db_path)
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        # 20 photos all in week 10 of 2024 (2024-03-04 is a Monday, %W = 10).
        conn.executemany(
            "INSERT INTO photos (path, filename, aggregate, date_taken) VALUES (?, ?, ?, ?)",
            [(f"/p/{i}.jpg", f"{i}.jpg", 8.0, "2024:03:04 10:00:00") for i in range(20)],
        )
        conn.commit()

        capsule_config = {"week": {"min_photos": 8}}
        capsules = cg._generate_dimension_capsules(
            conn, capsule_config, min_aggregate=6.0, vis=("1=1", []), user_id=None,
        )
        conn.close()

        week_caps = [c for c in capsules if c["type"] == "week"]
        assert week_caps, "expected a week capsule for 20 photos in week 10"
        params = week_caps[0]["title_params"]
        assert params.get("year") == "2024", f"year missing: {params}"
        assert params.get("week") == "10", f"week should be just the number, got: {params}"


def test_dimension_capsule_limit_comes_from_the_defaults_unless_overridden(tmp_path):
    from config_resolve import load_resolved

    path = tmp_path / "scoring_config.json"
    path.write_text('{"capsules": {"reverse_geocoding": false}}', encoding="utf-8")
    assert load_resolved(str(path))["capsules"]["max_dimension_capsules"] == 1000

    path.write_text('{"capsules": {"max_dimension_capsules": 50}}', encoding="utf-8")
    assert load_resolved(str(path))["capsules"]["max_dimension_capsules"] == 50



def test_default_capsules_rotate_weekly():
    from config_resolve import load_resolved

    assert load_resolved(str(DEFAULT_CONFIG))["capsules"]["freshness_hours"] == 168


def _this_week(tmp_path, today, taken):
    """Run the This Week generator as if ``today``, over photos taken on ``taken``."""
    from db.schema import init_database

    noon = time.mktime((today.year, today.month, today.day, 12, 0, 0, 0, 0, -1))
    db_path = str(tmp_path / "week.db")
    init_database(db_path)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executemany("INSERT INTO photos (path, date_taken, aggregate) VALUES (?, ?, 8.0)",
                     [(day, day.replace("-", ":") + " 12:00:00") for day in taken])
    config = {"this_week_years_ago": {"min_photos_per_year": 1}, "_now": noon}
    capsules = cg._generate_this_week(conn, config, 0, ("1=1", []), None)
    conn.close()
    return {c["id"]: sorted(c["params"]["paths"]) for c in capsules}


@pytest.mark.parametrize("today, taken, expected", [
    pytest.param(date(2026, 3, 11), ["2025-03-08", "2025-03-09", "2025-03-15", "2025-03-16"],
                 {"thisweek_2025": ["2025-03-09", "2025-03-15"]}, id="monday-to-sunday"),
    pytest.param(date(2026, 3, 9), ["2025-03-15"], {"thisweek_2025": ["2025-03-15"]}, id="monday"),
    pytest.param(date(2026, 3, 15), ["2025-03-09"], {"thisweek_2025": ["2025-03-09"]}, id="sunday"),
    pytest.param(date(2027, 1, 1), ["2024-12-30", "2025-01-02", "2026-12-30", "2026-01-02"],
                 {"thisweek_2025": ["2026-01-02"], "thisweek_2024": ["2024-12-30", "2025-01-02"]},
                 id="new-year-week-53"),
    pytest.param(date(2026, 12, 29), ["2025-12-29", "2026-01-03", "2026-12-28"],
                 {"thisweek_2025": ["2025-12-29", "2026-01-03"]}, id="week-53-before-new-year"),
    pytest.param(date(2025, 12, 31), ["2024-12-30", "2025-01-04", "2025-12-29"],
                 {"thisweek_2025": ["2024-12-30", "2025-01-04"]}, id="week-1-starts-in-december"),
    pytest.param(date(2026, 2, 24), ["2024-02-29"], {"thisweek_2024": ["2024-02-29"]}, id="feb29-common-year"),
    pytest.param(date(2028, 2, 29), ["2024-02-29"], {"thisweek_2024": ["2024-02-29"]}, id="feb29-leap-year"),
])
def test_this_week_is_the_iso_calendar_week(tmp_path, today, taken, expected):
    assert _this_week(tmp_path, today, taken) == expected


@pytest.mark.parametrize("period_hours", [1, 24, 168])
def test_rotation_turns_at_local_monday_midnight(period_hours):
    monday = time.mktime((2026, 3, 9, 0, 0, 0, 0, 0, -1))

    def bucket(ts):
        return cg._rotation_bucket(period_hours * 3600, ts)

    assert bucket(monday) == bucket(monday - 1) + 1
    assert bucket(monday + period_hours * 3600 - 1) == bucket(monday)


def _noon(day):
    return time.mktime((2026, 3, day, 12, 0, 0, 0, 0, -1))


@pytest.fixture()
def library(tmp_path):
    from db.schema import init_database

    db_path = str(tmp_path / "lib.db")
    init_database(db_path)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()


def test_one_moment_dates_the_whole_build(library, monkeypatch):
    """The clock moves on while a build runs: "this week" and every rotation must not."""
    library.executemany("INSERT INTO photos (path, date_taken, aggregate) VALUES (?, ?, 8.0)",
                        [(f"/w/{i}.jpg", f"2025:03:{9 + i:02d} 12:00:00") for i in range(5)])
    moments = []
    real_bucket = cg._rotation_bucket
    monkeypatch.setattr(cg, "_rotation_bucket", lambda period, now: moments.append(now) or real_bucket(period, now))

    capsules = cg.generate_all_capsules(library, config={"capsules": {"reverse_geocoding": False}}, now=_noon(11))

    assert [c["id"] for c in capsules if c["type"] == "this_week"] == ["thisweek_2025"]
    assert moments and set(moments) == {_noon(11)}


def test_photos_gone_from_disk_fill_no_capsule(library, monkeypatch):
    from db import file_state

    monkeypatch.setattr("api.db_helpers.is_file_state_available", lambda *a, **k: True)
    library.executemany("INSERT INTO persons (id, name) VALUES (?, ?)", [(1, "Ann"), (2, "Ben")])
    for i in range(40):
        path = f"/g/{i}.jpg"
        library.execute(
            "INSERT INTO photos (path, filename, aggregate, date_taken, camera_model, is_favorite, star_rating)"
            " VALUES (?, ?, 8.0, ?, 'Cam', 1, 5)", (path, f"{i}.jpg", f"2024:05:{i % 28 + 1:02d} 10:00:00"))
        library.executemany(
            "INSERT INTO faces (photo_path, face_index, person_id, embedding) VALUES (?, ?, ?, x'00')",
            [(path, 0, 1), (path, 1, 2)])
    gone = {f"/g/{i}.jpg" for i in range(0, 40, 2)}
    with library:
        file_state.record(library, [(p, file_state.FileState.TRASHED, None) for p in sorted(gone)])

    capsules = cg.generate_all_capsules(
        library, config={"capsules": {"reverse_geocoding": False, "max_photo_overlap": 1.0}})

    types = {c["type"] for c in capsules}
    assert {"faces_of", "person_pair", "seeded", "golden", "favorites", "star_rating", "camera"} <= types
    assert [c["id"] for c in capsules if gone & set(c["params"]["paths"])] == []


def test_every_capsule_records_the_minimum_it_was_built_with(mixed_library):

    capsules = cg.generate_all_capsules(mixed_library, config={"capsules": {"reverse_geocoding": False}})

    assert capsules
    assert [c["id"] for c in capsules if not c.get("min_photos", 0) >= 1] == []


def test_small_capsule_covers_follow_the_configured_rotation(library):
    """Five photos or fewer skip the MMR pass, so the generator's own call picks the cover."""
    library.executemany("INSERT INTO photos (path, aggregate) VALUES (?, 8.0)", [(f"/s/{i}.jpg",) for i in range(5)])

    def cover(day):
        config = {"freshness_hours": 24, "golden": {"percentile": 84}, "_now": _noon(day)}
        (golden,) = cg._generate_golden(library, config, 0, ("1=1", []), None)
        return golden["cover_photo_path"]

    library.executemany("INSERT INTO photos (path, aggregate) VALUES (?, 1.0)", [(f"/low/{i}.jpg",) for i in range(20)])
    config = {"golden": {"percentile": 84}}
    assert len(cg._generate_golden(library, config, 0, ("1=1", []), None)[0]["params"]["paths"]) == 5
    assert len({cover(day) for day in range(9, 16)}) > 1


def test_seeded_reads_only_the_settings_the_defaults_ship(library):
    from config_resolve import load_resolved

    read = set()

    class _Recording(dict):
        def get(self, key, default=None):
            read.add(key)
            return super().get(key, default)

        def __contains__(self, key):
            read.add(key)
            return super().__contains__(key)

    cg._generate_seeded(library, {"seeded": _Recording()}, 6.0, ("1=1", []), None)

    assert read == set(load_resolved(str(DEFAULT_CONFIG))["capsules"]["seeded"])


def test_the_subtitle_counts_what_the_diversity_pass_kept(mixed_library):
    capsules = cg.generate_all_capsules(
        mixed_library, config={"capsules": {"reverse_geocoding": False, "max_photos_per_capsule": 40}})

    golden = next(c for c in capsules if c["type"] == "golden")
    assert golden["photo_count"] == 10
    shortened = cg.generate_all_capsules(
        mixed_library, config={"capsules": {"reverse_geocoding": False, "max_photos_per_capsule": 7}})
    golden = next(c for c in shortened if c["type"] == "golden")
    assert (golden["photo_count"], golden["subtitle"]) == (7, "7 photos")
    assert [c["id"] for c in shortened if c["subtitle"] != f"{c['photo_count']} photos"] == []


def test_tags_added_just_after_an_empty_build_get_their_capsules(library, monkeypatch):
    """A first scan can finish while the gallery's tag-table answer for the empty library is still cached."""
    from api import db_helpers

    db_path = library.execute("PRAGMA database_list").fetchone()[2]
    monkeypatch.setattr(db_helpers, "_photo_tags_available", None)
    monkeypatch.setattr(db_helpers, "get_db_connection", lambda *a, **k: sqlite3.connect(db_path))
    assert db_helpers.is_photo_tags_available() is False
    for i in range(20):
        path = f"/t/{i}.jpg"
        library.execute("INSERT INTO photos (path, aggregate, date_taken) VALUES (?, 8.0, '2024:05:11 10:00:00')",
                        (path,))
        library.execute("INSERT INTO photo_tags (photo_path, tag) VALUES (?, 'beach')", (path,))
    library.commit()

    capsules = cg._generate_dimension_capsules(library, {}, 6.0, ("1=1", []), None)

    assert {"tag", "tag_year", "tag_month"} <= {c["type"] for c in capsules}


def test_english_title_dates_come_with_iso_fields_for_the_client():
    from datetime import datetime

    from analyzers.capsule_generator import _month_date_params, _range_date_params

    assert _month_date_params(datetime(2024, 3, 9)) == {"date_month": "2024-03"}
    assert _range_date_params(datetime(2024, 1, 30), datetime(2024, 2, 2)) == {
        "date_start": "2024-01-30", "date_end": "2024-02-02"}


def _add_photos(conn, prefix, days, lat=None, lon=None):
    conn.executemany(
        "INSERT INTO photos (path, date_taken, aggregate, gps_latitude, gps_longitude) VALUES (?, ?, 8.0, ?, ?)",
        [(f"/{prefix}/{i}.jpg", f"{day} 12:00:00", lat, lon) for i, day in enumerate(days)])


def test_journey_capsules_carry_the_iso_form_of_their_date(library):
    _add_photos(library, "home", ["2023:01:01"] * 30, 48.85, 2.35)
    _add_photos(library, "range", [f"2024:03:{d:02d}" for d in (3, 3, 4, 4, 5, 5, 6, 6)], 41.9, 12.5)
    _add_photos(library, "day", ["2024:03:20"] * 8, 41.9, 12.5)
    _add_photos(library, "month", ["2024:06:10"] * 8, 41.9, 12.5)

    capsules = cg._generate_journeys(library, {"reverse_geocoding": False}, 6.0, ("1=1", []), None)

    assert [c["title_params"] for c in capsules] == [
        {"date": "3\u20136 March 2024", "date_start": "2024-03-03", "date_end": "2024-03-06"},
        {"date": "20 March 2024", "date_start": "2024-03-20", "date_end": "2024-03-20"},
        {"date": "June 2024", "date_month": "2024-06"},
    ]


def test_seeded_time_capsules_carry_the_iso_month(library):
    _add_photos(library, "s", [f"2024:03:{d:02d}" for d in range(1, 13)])

    capsules = cg._generate_seeded(library, {}, 6.0, ("1=1", []), None)

    assert capsules
    for capsule in capsules:
        assert capsule["title_params"] == {"date": "March 2024", "date_month": "2024-03"}


@pytest.mark.parametrize("place,key,params", [
    ("Paris, France", "capsules.seeded_location_place_title", {"place": "Paris, France"}),
    ("", "capsules.seeded_location_title", {}),
])
def test_seeded_location_title_names_the_place_when_there_is_one(library, monkeypatch, place, key, params):
    monkeypatch.setattr(cg, "geocode_grid", lambda *a, **k: place)
    # Weeks apart, so only the place links them.
    _add_photos(library, "geo", [f"2024:{month:02d}:01" for month in range(1, 13)], 48.85, 2.35)

    capsules = cg._generate_seeded(library, {}, 6.0, ("1=1", []), None)

    assert capsules
    for capsule in capsules:
        assert (capsule["title_key"], capsule["title_params"]) == (key, params)


def test_the_client_knows_every_english_label_the_generator_sends():
    source = (Path(__file__).parents[1] / "client/src/app/features/capsules/capsule-title.ts").read_text("utf-8")
    code = re.sub(r"/\*.*?\*/|//[^\n]*", "", source, flags=re.S)
    labels = [label for name in ("day_of_week", "time_of_day", "focal_range")
              for label in cg._DIMENSIONS[name]["value_map"].values()]
    # "IAA" is an acronym and stays as sent.
    labels += [d["score_label"] for d in cg._DIMENSIONS.values() if d.get("score_label") not in (None, "IAA")]
    moods = re.findall(r'mood = "([^"]+)"', inspect.getsource(cg._generate_color_palette))
    assert len(moods) == 3
    labels += moods + ["Visual Story"]

    # Quoted, or a bare object key.
    missing = [label for label in labels
               if not re.search(rf"'{re.escape(label)}'|\b{re.escape(label)}:", code)]
    assert missing == []
