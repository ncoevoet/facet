"""Plan tests for the statistics that read ``idx_stats_columns``: the category averages,
the category overlap and the score correlations.

Without the index the averages' GROUP BY reads every table page (59 s and 6.8 GB on a 127k
library). Its statement is the module constant ``CATEGORY_AVERAGES_SQL`` itself, never
a hand copy, so a rewrite of the route's SQL changes what this test plans.

The pin guards the silent regression: a column added to the SELECT but not to the
index still returns correct rows, it just stops being a covering scan. Both column
lists are derived (``PRAGMA index_info`` and a token scan checked against
``PRAGMA table_info(photos)``), never typed out.
"""

import asyncio
import contextlib
import re
import sqlite3

import aiosqlite
import pytest

from api.config import invalidate_stats_cache
from api.routers import stats
from db.schema import create_photo_indexes, init_database

INDEX = "idx_stats_columns"
DATE_SEEK = "(date_taken>? AND date_taken<?)"


@pytest.fixture()
def conn(tmp_path):
    db_path = tmp_path / "plan.db"
    init_database(str(db_path))
    c = sqlite3.connect(str(db_path))
    yield c
    c.close()


def _plan(c, sql, params=()):
    return " | ".join(r[3] for r in c.execute("EXPLAIN QUERY PLAN " + sql, params).fetchall())


def _index_columns(c):
    # Expression columns report name None; this index has none, and a None would
    # simply never match a photos column.
    return {r[2].lower() for r in c.execute(f"PRAGMA index_info({INDEX})") if r[2]}


def _statement_columns(c, sql):
    """The ``photos`` columns a statement names: identifier tokens that are columns."""
    photos_cols = {r[1].lower() for r in c.execute("PRAGMA table_info(photos)")}
    tokens = {t.lower() for t in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", sql)}
    return tokens & photos_cols


def _statement(sql=None):
    return (sql or stats.CATEGORY_AVERAGES_SQL).format(vis="")


def test_index_is_built_by_init_database(conn):
    assert _index_columns(conn), f"{INDEX} missing from the schema"


def test_statement_uses_covering_index(conn):
    plan = _plan(conn, _statement())
    assert f"USING COVERING INDEX {INDEX}" in plan, plan


def test_control_without_index_scans_the_table(conn):
    conn.execute(f"DROP INDEX {INDEX}")
    plan = _plan(conn, _statement())
    assert INDEX not in plan, plan
    assert "SCAN photos" in plan, plan


def test_statement_columns_are_all_in_the_index(conn):
    named = _statement_columns(conn, stats.CATEGORY_AVERAGES_SQL)
    assert named, "token scan found no photos columns: the pin would pass vacuously"
    missing = named - _index_columns(conn)
    assert not missing, f"columns read by the statement but absent from {INDEX}: {sorted(missing)}"


def test_pin_detects_a_column_added_without_the_index(conn):
    """Fault, in-process: the same pin logic rejects a non-indexed column in the SELECT."""
    indexed = _index_columns(conn)
    photos_cols = [r[1].lower() for r in conn.execute("PRAGMA table_info(photos)")]
    extra = next(c for c in photos_cols if c not in indexed and c != "path")
    faulty = stats.CATEGORY_AVERAGES_SQL.replace(
        "ROUND(AVG(contrast_score), 2)",
        f"ROUND(AVG(contrast_score), 2), MAX({extra})", 1)
    assert faulty != stats.CATEGORY_AVERAGES_SQL, "fault anchor did not match"
    assert extra in _statement_columns(conn, faulty)
    assert _statement_columns(conn, faulty) - indexed == {extra}
    # ... and the plan it would produce is no longer a covering scan, so the plan
    # test above is the second line of defence.
    assert f"USING COVERING INDEX {INDEX}" not in _plan(conn, _statement(faulty))


def _stats_indexes(conn):
    return {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'index' AND name LIKE 'idx_stats_%'")}


async def _reads_as_built(db_path):
    async with aiosqlite.connect(db_path) as conn:
        return await stats._stats_index_built(conn)


@pytest.mark.parametrize("narrower", ["idx_stats_categories", "idx_stats_metrics"])
def test_an_upgraded_library_drops_the_narrower_index_once_the_new_one_is_built(tmp_path, narrower):
    db_path = str(tmp_path / "upgrade.db")
    init_database(db_path)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        conn.execute(f"DROP INDEX {INDEX}")
        conn.execute(f"CREATE INDEX {narrower} ON photos(category)")
        conn.commit()
        init_database(db_path, build_photo_indexes=False)
        assert _stats_indexes(conn) == {narrower}
        assert asyncio.run(_reads_as_built(db_path)) is False
        assert INDEX in create_photo_indexes(conn)
        assert _stats_indexes(conn) == {INDEX}
        assert create_photo_indexes(conn) == []  # built once, not at every start
        assert asyncio.run(_reads_as_built(db_path)) is True


@pytest.fixture()
def dated_photos(seed_photos_prefix):
    """Photos every case matches: without a group to show, a grouped request stops before its main statement."""
    prefix = "/stats-plan/shared/"
    seed_photos_prefix(prefix, [
        {"path": f"{prefix}{i}.jpg", "filename": f"{i}.jpg", "date_taken": "2024:05:10 12:00:00", "iso": 200,
         "camera_model": "Plan Camera", "lens_model": "Plan Lens", "star_rating": 3,
         "aggregate": 7.0, "aesthetic": 6.0, "noise_sigma": 2.0}
        for i in range(5)])


def _endpoint_plans(conn, url, client, monkeypatch):
    """The plans of the endpoint's own statements on ``photos``, made on ``conn``: another test can
    leave statistics in the session database, and they would change the plans."""
    seen = []

    class Recorder:
        def __init__(self, inner):
            self.inner = inner

        async def execute(self, sql, params=()):
            if 'FROM photos' in sql:
                seen.append((sql, params))
            return await self.inner.execute(sql, params)

    real = stats.get_async_db

    @contextlib.asynccontextmanager
    async def recording():
        async with real() as inner:
            yield Recorder(inner)

    monkeypatch.setattr(stats, "get_async_db", recording)
    invalidate_stats_cache()
    assert client.get(url).status_code == 200
    invalidate_stats_cache()
    return [_plan(conn, sql, params) for sql, params in seen]


def _correlation_plans(conn, query, client, monkeypatch):
    plans = _endpoint_plans(conn, f"/api/stats/correlations?{query}", client, monkeypatch)
    assert len(plans) == (2 if "group_by=" in query else 1), plans
    return plans


def test_overlap_scan_uses_covering_index(conn, dated_photos, edition_client, monkeypatch):
    plans = _endpoint_plans(conn, "/api/stats/categories/overlap", edition_client, monkeypatch)
    assert len(plans) == 1 and f"USING COVERING INDEX {INDEX}" in plans[0], plans


@pytest.mark.parametrize("query", [
    "x=iso&y=aggregate",
    "x=date_year&y=aggregate,aesthetic",
    "x=iso&y=noise_sigma&group_by=camera_model",
    "x=lens_model&y=aggregate,noise_sigma",
    "x=camera_model&y=aggregate,noise_sigma&group_by=iso",
    "x=iso&y=aggregate&date_from=2024-01-01&date_to=2024-12-31",
    "x=iso&y=aggregate&group_by=lens_model&date_from=2024-01-01&date_to=2024-12-31",
    "x=iso&y=aggregate&path_prefix=/stats-plan/shared",
    "x=iso&y=aggregate&group_by=lens_model&date_from=2024-01-01&date_to=2024-12-31&path_prefix=/stats-plan/shared",
])
def test_a_correlation_the_index_covers_scans_it(conn, query, dated_photos, edition_client, monkeypatch):
    for plan in _correlation_plans(conn, query, edition_client, monkeypatch):
        assert f"USING COVERING INDEX {INDEX}" in plan, plan


def test_the_category_averages_of_a_folder_still_scan_the_index(conn, dated_photos, edition_client, monkeypatch):
    plans = _endpoint_plans(conn, "/api/stats/categories?path_prefix=/stats-plan/shared", edition_client, monkeypatch)
    assert plans and all(f"USING COVERING INDEX {INDEX}" in plan for plan in plans), plans


@pytest.mark.parametrize("query, seek", [
    ("x=star_rating&y=aggregate", "USING INDEX idx_star_rating (star_rating>?)"),
    ("x=iso&y=eye_sharpness&date_from=2024-05-01&date_to=2024-05-31", DATE_SEEK),
])
def test_a_correlation_the_index_does_not_cover_keeps_its_seek(
        conn, query, seek, dated_photos, edition_client, monkeypatch):
    for plan in _correlation_plans(conn, query, edition_client, monkeypatch):
        assert seek in plan, plan


@pytest.mark.parametrize("group_by", ["", "&group_by=lens_model"])
def test_a_dated_correlation_of_an_account_with_folders_reads_only_its_dates(
        conn, group_by, dated_photos, edition_client, monkeypatch):
    monkeypatch.setattr(stats, "get_visibility_clause", lambda *a, **k: ("photos.path LIKE ?", ["%/shared/%"]))
    query = f"x=iso&y=aggregate{group_by}&date_from=2024-05-01&date_to=2024-05-31"
    for plan in _correlation_plans(conn, query, edition_client, monkeypatch):
        assert DATE_SEEK in plan, plan


def test_a_dated_correlation_reads_only_its_dates_until_the_index_is_built(
        conn, dated_photos, edition_client, monkeypatch):
    async def building(_conn):
        return False

    monkeypatch.setattr(stats, "_stats_index_built", building)
    query = "x=iso&y=aggregate&date_from=2024-05-01&date_to=2024-05-31"
    for plan in _correlation_plans(conn, query, edition_client, monkeypatch):
        assert DATE_SEEK in plan, plan


def test_tied_groups_are_kept_in_name_order(edition_client, seed_photos_prefix):
    """More tied cameras than the chart shows: the first names stay, whichever way the index is read."""
    prefix, top_n = "/stats-ties/", stats.CORRELATION_X_AXES["camera_model"]["top_n"]
    names = [f"Tie {i:02d}" for i in range(top_n + 2)]
    seed_photos_prefix(prefix, [
        {"path": f"{prefix}{name}-{i}.jpg", "filename": f"{i}.jpg", "camera_model": name, "iso": 100,
         "aggregate": 5.0, "date_taken": "1931:05:05 10:00:00"} for name in reversed(names) for i in range(3)])
    invalidate_stats_cache()
    resp = edition_client.get("/api/stats/correlations?x=iso&y=aggregate&group_by=camera_model&min_samples=1"
                              "&date_from=1931-05-01&date_to=1931-05-31")
    assert resp.status_code == 200, resp.text
    assert sorted(resp.json()["groups"]) == names[:top_n]
