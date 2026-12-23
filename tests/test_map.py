"""Tests for the map photo endpoints (api/routers/map.py).

The map GET endpoints are async (Topic 2 step 3), so these tests patch
get_async_db with a real aiosqlite-backed temp DB rather than a MagicMock
(a MagicMock is not awaitable). The PUT /api/photo/gps endpoint stays sync.
"""

import random
import sqlite3
from contextlib import asynccontextmanager
from unittest import mock

import aiosqlite
import pytest
from fastapi.testclient import TestClient

from api import create_app
from db import file_state
from db.schema import init_database
from tests.conftest import _TEST_DB_FILE


def _make_map_db(path, photos):
    init_database(path)
    conn = sqlite3.connect(path)
    for p in photos:
        cols = list(p.keys())
        placeholders = ", ".join("?" for _ in cols)
        conn.execute(
            f"INSERT INTO photos ({', '.join(cols)}) VALUES ({placeholders})",
            [p[c] for c in cols],
        )
    conn.commit()
    conn.close()


def _async_conn_factory(db_path):
    @asynccontextmanager
    async def factory():
        c = await aiosqlite.connect(db_path)
        c.row_factory = aiosqlite.Row
        try:
            yield c
        finally:
            await c.close()
    return factory


def _fake_vis(user_id, table_alias=None):
    return ("1=1", [])


@pytest.fixture()
def client():
    app = create_app()
    return TestClient(app)


_GPS_COLS = {"gps_latitude", "gps_longitude", "path"}


class TestPhotosMap:
    """Tests for GET /api/photos/map."""

    def test_no_gps_columns_returns_empty(self, client):
        """When gps_latitude/gps_longitude columns don't exist, return empty."""
        with mock.patch(
            "api.routers.map.get_existing_columns", return_value={"path", "aggregate"}
        ):
            resp = client.get("/api/photos/map", params={"bounds": "40.0,-74.0,41.0,-73.0"})

        assert resp.status_code == 200
        body = resp.json()
        assert body["photos"] == []
        assert body["clusters"] == []

    def test_invalid_bounds_format(self, client):
        """Invalid bounds string returns error (before any DB access)."""
        with mock.patch("api.routers.map.get_existing_columns", return_value=_GPS_COLS):
            resp = client.get("/api/photos/map", params={"bounds": "invalid"})

        assert resp.status_code == 400
        assert "detail" in resp.json()

    def test_invalid_bounds_wrong_count(self, client):
        """Bounds with wrong number of values returns error."""
        with mock.patch("api.routers.map.get_existing_columns", return_value=_GPS_COLS):
            resp = client.get("/api/photos/map", params={"bounds": "40.0,-74.0,41.0"})

        assert resp.status_code == 400
        assert "detail" in resp.json()

    def test_clustering_at_low_zoom(self, client, tmp_path):
        """At zoom < threshold, returns clusters grouped by grid cells."""
        db = str(tmp_path / "map.db")
        _make_map_db(db, [
            {"path": "/a.jpg", "filename": "a.jpg", "gps_latitude": 40.5, "gps_longitude": -73.5, "aggregate": 9.0},
            {"path": "/a2.jpg", "filename": "a2.jpg", "gps_latitude": 40.51, "gps_longitude": -73.51, "aggregate": 5.0},
            {"path": "/b.jpg", "filename": "b.jpg", "gps_latitude": 41.0, "gps_longitude": -73.0, "aggregate": 8.0},
        ])
        with (
            mock.patch("api.routers.map.get_existing_columns", return_value=_GPS_COLS),
            mock.patch("api.routers.map.get_async_db", _async_conn_factory(db)),
            mock.patch("api.routers.map.get_on_disk_visibility_clause", _fake_vis),
        ):
            resp = client.get("/api/photos/map", params={
                "bounds": "40.0,-74.0,42.0,-72.0",
                "zoom": 5,
            })

        assert resp.status_code == 200
        body = resp.json()
        assert "clusters" in body
        assert body["photos"] == []
        total = sum(c["count"] for c in body["clusters"])
        assert total == 3

    def test_individual_points_at_high_zoom(self, client, tmp_path):
        """At zoom >= threshold, returns individual photo points, sorted by aggregate."""
        db = str(tmp_path / "map.db")
        _make_map_db(db, [
            {"path": "/a.jpg", "filename": "a.jpg", "gps_latitude": 40.7128, "gps_longitude": -74.0060,
             "aggregate": 8.5, "date_taken": "2024-01-15", "category": "landscape"},
            {"path": "/b.jpg", "filename": "b.jpg", "gps_latitude": 40.7130, "gps_longitude": -74.0058,
             "aggregate": 7.2, "date_taken": "2024-02-20", "category": "portrait"},
        ])
        with (
            mock.patch("api.routers.map.get_existing_columns", return_value=_GPS_COLS),
            mock.patch("api.routers.map.get_async_db", _async_conn_factory(db)),
            mock.patch("api.routers.map.get_on_disk_visibility_clause", _fake_vis),
        ):
            resp = client.get("/api/photos/map", params={
                "bounds": "40.71,-74.01,40.72,-74.00",
                "zoom": 15,
            })

        assert resp.status_code == 200
        body = resp.json()
        assert body["clusters"] == []
        assert len(body["photos"]) == 2
        assert body["photos"][0]["path"] == "/a.jpg"
        assert body["photos"][0]["lat"] == 40.7128

    def test_empty_results(self, client, tmp_path):
        """Returns empty list when no photos in bounds."""
        db = str(tmp_path / "map.db")
        _make_map_db(db, [
            {"path": "/far.jpg", "filename": "far.jpg", "gps_latitude": 10.0, "gps_longitude": 10.0, "aggregate": 5.0},
        ])
        with (
            mock.patch("api.routers.map.get_existing_columns", return_value=_GPS_COLS),
            mock.patch("api.routers.map.get_async_db", _async_conn_factory(db)),
            mock.patch("api.routers.map.get_on_disk_visibility_clause", _fake_vis),
        ):
            resp = client.get("/api/photos/map", params={
                "bounds": "0.0,0.0,1.0,1.0",
                "zoom": 15,
            })

        assert resp.status_code == 200
        body = resp.json()
        assert body["photos"] == []


class TestPhotosMapCount:
    """Tests for GET /api/photos/map/count."""

    def test_no_gps_columns_returns_zero(self, client):
        with mock.patch("api.routers.map.get_existing_columns", return_value={"path"}):
            resp = client.get("/api/photos/map/count")

        assert resp.status_code == 200
        assert resp.json()["count"] == 0

    def test_returns_count(self, client, tmp_path):
        db = str(tmp_path / "count.db")
        _make_map_db(db, [
            {"path": f"/p{i}.jpg", "filename": f"p{i}.jpg", "gps_latitude": 40.0 + i * 0.01,
             "gps_longitude": -73.0, "aggregate": 5.0}
            for i in range(42)
        ])
        with (
            mock.patch("api.routers.map.get_existing_columns", return_value=_GPS_COLS),
            mock.patch("api.routers.map.get_async_db", _async_conn_factory(db)),
            mock.patch("api.routers.map.get_on_disk_visibility_clause", _fake_vis),
        ):
            resp = client.get("/api/photos/map/count")

        assert resp.status_code == 200
        assert resp.json()["count"] == 42
        assert resp.json()["bounds"] == [40.0, -73.0, 40.41, -73.0]

    def test_returns_zero_when_no_gps_photos(self, client, tmp_path):
        db = str(tmp_path / "empty.db")
        _make_map_db(db, [])
        with (
            mock.patch("api.routers.map.get_existing_columns", return_value=_GPS_COLS),
            mock.patch("api.routers.map.get_async_db", _async_conn_factory(db)),
            mock.patch("api.routers.map.get_on_disk_visibility_clause", _fake_vis),
        ):
            resp = client.get("/api/photos/map/count")

        assert resp.status_code == 200
        assert resp.json()["count"] == 0


def test_map_initial_extent_excludes_hidden_and_invalid_coordinates(edition_client, seed_photos_prefix, monkeypatch):
    from api.config import _FULL_CONFIG

    prefix = '/map-initial-extent/'
    seed_photos_prefix(prefix, [
        {'path': prefix + 'allowed/a.jpg', 'filename': 'a.jpg', 'gps_latitude': 38.5, 'gps_longitude': 68.8},
        {'path': prefix + 'allowed/b.jpg', 'filename': 'b.jpg', 'gps_latitude': 43.2, 'gps_longitude': 76.9},
        {'path': prefix + 'hidden.jpg', 'filename': 'hidden.jpg', 'gps_latitude': -40, 'gps_longitude': -120},
        {'path': prefix + 'allowed/invalid.jpg', 'filename': 'invalid.jpg', 'gps_latitude': 999, 'gps_longitude': 50},
    ])
    monkeypatch.setattr('api.db_helpers.is_multi_user_enabled', lambda: True)
    monkeypatch.setitem(_FULL_CONFIG, 'users', {'test': {'directories': [prefix + 'allowed']}})
    response = edition_client.get('/api/photos/map/count')
    assert response.status_code == 200, response.text
    assert response.json() == {'count': 2, 'bounds': [38.5, 68.8, 43.2, 76.9]}


def test_cluster_representative_stays_inside_its_exact_viewport(client, tmp_path):
    db_path = str(tmp_path / 'cluster-viewport.db')
    _make_map_db(db_path, [
        {'path': '/inside.jpg', 'filename': 'inside.jpg', 'gps_latitude': 48.0, 'gps_longitude': 2.0, 'aggregate': 1},
        {'path': '/outside.jpg', 'filename': 'outside.jpg', 'gps_latitude': 48.1, 'gps_longitude': 2.1, 'aggregate': 10},
    ])
    with mock.patch('api.routers.map.get_async_db', _async_conn_factory(db_path)), \
         mock.patch('api.routers.map.get_existing_columns', return_value=_GPS_COLS), \
         mock.patch('api.routers.map.get_on_disk_visibility_clause', side_effect=_fake_vis):
        result = client.get('/api/photos/map', params={'bounds': '47.99,1.99,48.05,2.05', 'zoom': 3})
    assert result.status_code == 200, result.text
    assert len(result.json()['clusters']) == 1
    assert result.json()['clusters'][0]['count'] == 1
    assert result.json()['clusters'][0]['representative_path'] == '/inside.jpg'


# The clusters as a lookup per cluster finds them, the reference for the one-pass statement.
_CLUSTERS_ONE_BY_ONE = """
    SELECT (SELECT p2.path FROM photos p2
            WHERE ROUND(p2.gps_latitude / :cell, 0) = ROUND(photos.gps_latitude / :cell, 0)
              AND ROUND(p2.gps_longitude / :cell, 0) = ROUND(photos.gps_longitude / :cell, 0)
            ORDER BY p2.aggregate DESC, p2.path ASC LIMIT 1),
           COUNT(*), AVG(gps_latitude), AVG(gps_longitude)
    FROM photos
    GROUP BY ROUND(gps_latitude / :cell, 0), ROUND(gps_longitude / :cell, 0)
    ORDER BY COUNT(*) DESC, ROUND(gps_latitude / :cell, 0), ROUND(gps_longitude / :cell, 0)
"""


def test_clusters_are_those_of_a_lookup_per_cluster(client, tmp_path):
    rnd = random.Random(1)
    db = str(tmp_path / 'clusters.db')
    # Few places and whole scores: every zoom has clusters of equal size, best photos of equal score,
    # and photos without a score.
    _make_map_db(db, [
        {'path': f'/{rnd.random()}.jpg', 'filename': 'p.jpg', 'aggregate': rnd.choice([None, 4, 5, 6]),
         'gps_latitude': rnd.randint(-40, 40) / 2, 'gps_longitude': rnd.randint(-80, 80) / 2}
        for _ in range(300)])

    def clusters(zoom, limit):
        with mock.patch('api.routers.map.get_async_db', _async_conn_factory(db)), \
             mock.patch('api.routers.map.get_on_disk_visibility_clause', side_effect=_fake_vis):
            result = client.get('/api/photos/map', params={'bounds': '-90,-180,90,180', 'zoom': zoom, 'limit': limit})
        assert result.status_code == 200, result.text
        return [(c['representative_path'], c['count'], pytest.approx(c['lat']), pytest.approx(c['lng']))
                for c in result.json()['clusters']]

    for zoom in range(2, 10):
        with sqlite3.connect(db) as conn:
            expected = conn.execute(_CLUSTERS_ONE_BY_ONE, {'cell': 180.0 / 2 ** zoom}).fetchall()
        assert clusters(zoom, 500) == expected, zoom
        assert clusters(zoom, 5) == expected[:5], zoom


def test_clusters_leave_out_photos_that_are_hidden_or_gone(edition_client, seed_photos_prefix, monkeypatch):
    from api.config import _FULL_CONFIG

    prefix = '/map-cluster-scope/'
    seen, gone, hidden = prefix + 'allowed/seen.jpg', prefix + 'allowed/gone.jpg', prefix + 'hidden/best.jpg'
    seed_photos_prefix(prefix, [
        {'path': path, 'filename': 'p.jpg', 'gps_latitude': -71.5, 'gps_longitude': -25.5, 'aggregate': score}
        for path, score in ((seen, 3), (gone, 8), (hidden, 9))])
    with sqlite3.connect(_TEST_DB_FILE.name) as conn:
        file_state.record(conn, [(gone, file_state.FileState.MISSING, None)])
    monkeypatch.setattr('api.db_helpers.is_multi_user_enabled', lambda: True)
    monkeypatch.setitem(_FULL_CONFIG, 'users', {'test': {'directories': [prefix + 'allowed']}})
    response = edition_client.get('/api/photos/map', params={'bounds': '-72,-26,-71,-25', 'zoom': 3})
    assert response.status_code == 200, response.text
    assert [(c['representative_path'], c['count']) for c in response.json()['clusters']] == [(seen, 1)]
