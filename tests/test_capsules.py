"""Tests for the capsules endpoint (api/routers/capsules.py)."""

import time
from contextlib import nullcontext
from unittest import mock

import pytest
from fastapi.testclient import TestClient

from api import create_app
from api.auth import CurrentUser, require_authenticated

_AUTH_MODULE = "api.auth"
_ROUTER_MODULE = "api.routers.capsules"


def _make_capsule(id_="c1", type_="journey", title="Trip", subtitle="A trip",
                  cover="/photo.jpg", photo_count=5, paths=None):
    """Build a fake capsule dict."""
    return {
        "id": id_,
        "type": type_,
        "title": title,
        "title_key": "",
        "title_params": {},
        "subtitle": subtitle,
        "cover_photo_path": cover,
        "photo_count": photo_count,
        "icon": "map",
        "params": {"paths": ["/a.jpg", "/b.jpg"] if paths is None else paths},
    }


@pytest.fixture()
def client():
    app = create_app()
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture()
def every_path_opens():
    """For tests about paging and caching, whose fake paths are in no database."""
    with mock.patch(f"{_ROUTER_MODULE}._current_paths", lambda conn, paths, user_id: paths):
        yield


class TestListCapsules:
    """Tests for GET /api/capsules."""

    def test_list_capsules_returns_data(self, client, every_path_opens):
        """Cached capsules are returned with pagination metadata."""
        capsules = [_make_capsule("c1"), _make_capsule("c2")]

        # Seed the cache directly so no DB or generator is needed
        cache_entry = {"data": capsules, "ts": time.time()}
        with mock.patch(f"{_ROUTER_MODULE}._capsule_cache", {(None, "", ""): cache_entry}):
            resp = client.get("/api/capsules")

        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 2
        assert len(body["capsules"]) == 2
        assert body["capsules"][0]["id"] == "c1"
        assert body["has_more"] is False

    def test_list_capsules_pagination(self, client, every_path_opens):
        """Pagination slices the cached list correctly."""
        capsules = [_make_capsule(f"c{i}") for i in range(5)]
        cache_entry = {"data": capsules, "ts": time.time()}

        with mock.patch(f"{_ROUTER_MODULE}._capsule_cache", {(None, "", ""): cache_entry}):
            resp = client.get("/api/capsules", params={"page": 1, "per_page": 2})

        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 5
        assert len(body["capsules"]) == 2
        assert body["has_more"] is True

    def test_list_capsules_generates_on_cache_miss(self, client, every_path_opens):
        """When cache is empty, capsules are generated from DB."""
        capsules = [_make_capsule("gen1")]

        mock_conn = mock.MagicMock()
        with (
            mock.patch(f"{_ROUTER_MODULE}._capsule_cache", {}),
            mock.patch(f"{_ROUTER_MODULE}.get_db", return_value=nullcontext(mock_conn)),
            mock.patch(f"{_ROUTER_MODULE}.generate_all_capsules", create=True),
            mock.patch("analyzers.capsule_generator.generate_all_capsules", return_value=capsules),
        ):
            resp = client.get("/api/capsules")

        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 1
        assert body["capsules"][0]["id"] == "gen1"


class TestStartupCacheFallback:
    """The startup pass runs anonymously; a user without their own cache may borrow its result."""

    def test_empty_startup_result_is_not_borrowed(self):
        from api.routers.capsules import _get_cached_capsules
        cache = {(None, "", ""): {"data": [], "ts": time.time()}}
        with mock.patch(f"{_ROUTER_MODULE}._capsule_cache", cache):
            assert _get_cached_capsules("alice") == (None, False)

    def test_populated_startup_result_is_borrowed(self):
        from api.routers.capsules import _get_cached_capsules
        capsules = [_make_capsule("c1")]
        cache = {(None, "", ""): {"data": capsules, "ts": time.time()}}
        with mock.patch(f"{_ROUTER_MODULE}._capsule_cache", cache):
            assert _get_cached_capsules("alice") == (capsules, True)


class TestCapsulePhotos:
    """Tests for GET /api/capsules/{capsule_id}/photos."""

    def test_capsule_photos_not_found(self, client):
        """Unknown capsule ID returns 404."""
        # Empty cache forces generation, which also finds nothing
        capsules = [_make_capsule("existing")]
        cache_entry = {"data": capsules, "ts": time.time()}

        with mock.patch(f"{_ROUTER_MODULE}._capsule_cache", {(None, "", ""): cache_entry}):
            resp = client.get("/api/capsules/nonexistent/photos")

        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()

    def test_capsule_photos_returns_photos(self, client):
        """Valid capsule returns its photos in path order."""
        from contextlib import asynccontextmanager
        capsule = _make_capsule("c1", paths=["/x.jpg", "/y.jpg"])
        cache_entry = {"data": [capsule], "ts": time.time()}

        photo_rows = [
            {"path": "/y.jpg", "tags": "", "date_taken": "2024:01:01 12:00:00", "filename": "y.jpg"},
            {"path": "/x.jpg", "tags": "", "date_taken": "2024:01:02 12:00:00", "filename": "x.jpg"},
        ]

        # Async conn mock — /api/capsules/{id}/photos now uses get_async_db.
        class _Cursor:
            async def fetchall(self): return photo_rows
            async def fetchone(self): return photo_rows[0]
            async def close(self): pass

        class _Conn:
            async def execute(self, *a, **kw): return _Cursor()

        @asynccontextmanager
        async def _async_cm():
            yield _Conn()

        async def _async_noop(*args, **kwargs):
            return None

        with (
            mock.patch(f"{_ROUTER_MODULE}._capsule_cache", {(None, "", ""): cache_entry}),
            mock.patch(f"{_ROUTER_MODULE}.get_async_db", _async_cm),
            mock.patch(f"{_ROUTER_MODULE}.build_photo_select_columns", return_value=["path", "tags", "date_taken"]),
            mock.patch(f"{_ROUTER_MODULE}.get_on_disk_visibility_clause", return_value=("1=1", [])),
            mock.patch(f"{_ROUTER_MODULE}.split_photo_tags", return_value=photo_rows),
            mock.patch(f"{_ROUTER_MODULE}.attach_person_data_async", _async_noop),
            mock.patch(f"{_ROUTER_MODULE}.sanitize_float_values"),
            mock.patch(f"{_ROUTER_MODULE}.format_date", return_value="01/01/2024 12:00"),
            mock.patch("api.config.VIEWER_CONFIG", {"display": {"tags_per_photo": 10}}),
        ):
            resp = client.get("/api/capsules/c1/photos")

        assert resp.status_code == 200
        body = resp.json()
        assert len(body["photos"]) == 2
        # Should be reordered to match capsule path order
        assert body["photos"][0]["path"] == "/x.jpg"
        assert body["photos"][1]["path"] == "/y.jpg"
        assert body["capsule"]["id"] == "c1"

    def test_capsule_photos_empty_paths(self, client):
        """Capsule with no paths returns empty photos list."""
        capsule = _make_capsule("c1", paths=[])
        cache_entry = {"data": [capsule], "ts": time.time()}

        with mock.patch(f"{_ROUTER_MODULE}._capsule_cache", {(None, "", ""): cache_entry}):
            resp = client.get("/api/capsules/c1/photos")

        assert resp.status_code == 200
        body = resp.json()
        assert body["photos"] == []


class TestSaveCapsuleAsAlbum:
    """Tests for POST /api/capsules/{capsule_id}/save-album."""

    def test_save_as_album_requires_edition(self):
        """Non-edition user gets 403."""
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)

        with (
            mock.patch(f"{_AUTH_MODULE}.VIEWER_CONFIG", {"password": "", "edition_password": "secret", "features": {}}),
            mock.patch(f"{_AUTH_MODULE}.is_multi_user_enabled", return_value=True),
        ):
            regular = CurrentUser(user_id="u1", role="user")
            app.dependency_overrides[require_authenticated] = lambda: regular
            resp = client.post("/api/capsules/c1/save-album")

        assert resp.status_code == 403

    def test_save_as_album_success(self):
        """Edition user can save a capsule as an album."""
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)

        capsule = _make_capsule("c1", paths=["/a.jpg", "/b.jpg"])
        cache_entry = {"data": [capsule], "ts": time.time()}

        mock_conn = mock.MagicMock()
        mock_conn.execute.return_value.lastrowid = 42
        mock_conn.execute.return_value.__iter__.return_value = [{"path": "/a.jpg"}, {"path": "/b.jpg"}]

        with (
            mock.patch(f"{_AUTH_MODULE}.VIEWER_CONFIG", {"password": "", "edition_password": "", "features": {}}),
            mock.patch(f"{_AUTH_MODULE}.is_multi_user_enabled", return_value=True),
            mock.patch(f"{_ROUTER_MODULE}._capsule_cache", {(None, "", ""): cache_entry}),
            mock.patch(f"{_ROUTER_MODULE}.get_db", return_value=nullcontext(mock_conn)),
        ):
            admin = CurrentUser(user_id="a1", role="admin")
            app.dependency_overrides[require_authenticated] = lambda: admin
            resp = client.post("/api/capsules/c1/save-album", json={"name": "My trip"})

        assert resp.status_code == 200
        body = resp.json()
        assert body["album_id"] == 42
        assert body["name"] == "My trip"


class TestSaveCapsuleAlbumName:
    """The album takes the name the user confirmed, never the capsule's English title."""

    PREFIX = "/capsule-name/"

    @pytest.fixture()
    def cached(self, seed_photos_prefix, monkeypatch):
        path = self.PREFIX + "a.jpg"
        seed_photos_prefix(self.PREFIX, [{"path": path, "filename": "a.jpg", "aggregate": 8.0}])
        capsule = _make_capsule("c1", title="Golden_Hour \u2014 2022-04", subtitle="1 photos",
                                cover=path, photo_count=1, paths=[path])
        monkeypatch.setattr(f"{_ROUTER_MODULE}._capsule_cache",
                            {("test", "", ""): {"data": [capsule], "ts": time.time()}})
        monkeypatch.setattr(f"{_ROUTER_MODULE}.get_on_disk_visibility_clause", lambda *a, **k: ("1=1", []))
        monkeypatch.setattr("api.db_helpers.is_multi_user_enabled", lambda: False)
        yield
        from db.connection import get_connection
        from tests.conftest import _TEST_DB_FILE
        with get_connection(_TEST_DB_FILE.name) as conn:
            # Every album these tests make holds the seeded photo: the session DB's others stay.
            created = [r[0] for r in conn.execute(
                "SELECT DISTINCT album_id FROM album_photos WHERE photo_path LIKE ?", [self.PREFIX + "%"])]
            conn.execute("DELETE FROM album_photos WHERE photo_path LIKE ?", [self.PREFIX + "%"])
            conn.executemany("DELETE FROM albums WHERE id = ?", [(album_id,) for album_id in created])
            conn.commit()

    @pytest.mark.parametrize("body,description", [
        ({"name": "  Heure dor\u00e9e \u2014 avril 2022 "}, ""),
        ({"name": "Heure dor\u00e9e \u2014 avril 2022", "description": "Spring"}, "Spring"),
    ])
    def test_stores_the_given_name_and_description(self, edition_client, cached, body, description):
        resp = edition_client.post("/api/capsules/c1/save-album", json=body)

        assert resp.status_code == 200
        assert resp.json()["name"] == "Heure dor\u00e9e \u2014 avril 2022"
        album = edition_client.get(f"/api/albums/{resp.json()['album_id']}").json()
        assert (album["name"], album["description"]) == ("Heure dor\u00e9e \u2014 avril 2022", description)

    def test_takes_the_longest_name_the_dialog_can_send(self, edition_client, cached):
        resp = edition_client.post("/api/capsules/c1/save-album", json={"name": "x" * 200})

        assert (resp.status_code, resp.json()["name"]) == (200, "x" * 200)

    @pytest.mark.parametrize("body", [None, {}, {"name": "   "}, {"name": "x" * 201}])
    def test_refuses_a_missing_or_unusable_name(self, edition_client, cached, body):
        resp = edition_client.post("/api/capsules/c1/save-album", json=body)

        assert resp.status_code == 422


class TestCapsuleCacheLimits:
    def test_the_cache_keeps_the_startup_entry_and_the_most_recently_used(self):
        from api.routers import capsules as router

        with mock.patch.object(router, "_capsule_cache", {}) as cache, \
                mock.patch.object(router, "_CACHE_MAX_ENTRIES", 3):
            router._set_cached_capsules(None, ["startup"], time.time())
            router._set_cached_capsules("a", ["a"], time.time())
            router._set_cached_capsules("b", ["b"], time.time())
            assert router._get_cached_capsules("a") == (["a"], True)
            router._set_cached_capsules("c", ["c"], time.time())

            assert [key[0] for key in cache] == [None, "a", "c"]

    def test_an_entry_from_last_week_is_stale_within_its_ttl(self):
        from api.routers import capsules as router

        sunday = time.mktime((2026, 3, 8, 23, 0, 0, 0, 0, -1))
        with mock.patch.object(router, "_capsule_cache", {("a", "", ""): {"data": ["a"], "ts": sunday}}), \
                mock.patch.object(router, "_CACHE_TTL", 7 * 86400):
            with mock.patch.object(router.time, "time", return_value=sunday + 1800):
                assert router._get_cached_capsules("a") == (["a"], True)
            with mock.patch.object(router.time, "time", return_value=sunday + 7200):
                assert router._get_cached_capsules("a") == (None, False)

    def test_a_read_leaves_the_dict_untouched_for_other_threads(self):
        from api.routers import capsules as router

        class _NoMutation(dict):
            def _mutated(self, *args):
                raise AssertionError("a read changed the shared dict")

            pop = __setitem__ = __delitem__ = _mutated

        entry = {"data": ["a"], "ts": time.time(), "used": 0}
        with mock.patch.object(router, "_capsule_cache", _NoMutation({("a", "", ""): entry})):
            assert router._get_cached_capsules("a") == (["a"], True)

    def test_a_write_survives_another_thread_writing_while_it_evicts(self):
        from api.routers import capsules as router

        cache = {("a", "", ""): {"data": ["a"], "ts": time.time(), "used": 0}}

        def _is_fresh(entry, now):
            cache[("other", "", "")] = {"data": [], "ts": now, "used": 0}
            return True

        with mock.patch.object(router, "_capsule_cache", cache), \
                mock.patch.object(router, "_is_fresh", _is_fresh):
            router._set_cached_capsules("b", ["b"], time.time())

        assert {key[0] for key in cache} == {"a", "b", "other"}


class TestListShowsWhatStillOpens:
    """The list is cached for a week; photos are rejected, trashed or deleted meanwhile."""

    PREFIX = "/capsules-current/"

    def _capsule(self, id_, names, min_photos):
        paths = [self.PREFIX + n for n in names]
        return {**_make_capsule(id_, cover=paths[0], photo_count=len(paths), paths=paths,
                                subtitle=f"{len(paths)} photos"), "min_photos": min_photos}

    def test_count_cover_and_minimum_use_one_query_per_page(self, client, seed_photos_prefix):
        from api.routers import capsules as router

        names = ["a.jpg", "b.jpg", "c.jpg", "d.jpg"]
        seed_photos_prefix(self.PREFIX, [
            {"path": self.PREFIX + n, "filename": n, "aggregate": 8.0, "is_rejected": int(n == "a.jpg")}
            for n in names])
        cache = {(None, "", ""): {"ts": time.time(), "used": 0, "data": [
            self._capsule("shrunk", names, 3),
            self._capsule("below", ["a.jpg", "b.jpg", "c.jpg"], 3),
            self._capsule("gone", ["deleted.jpg"], 1),
            self._capsule("next-page", names, 1),
        ]}}

        with mock.patch.object(router, "_capsule_cache", cache), \
                mock.patch.object(router, "_current_paths", wraps=router._current_paths) as query:
            body = client.get("/api/capsules", params={"per_page": 3}).json()

        assert [(c["id"], c["photo_count"], c["subtitle"], c["cover_photo_path"]) for c in body["capsules"]] == [
            ("shrunk", 3, "3 photos", self.PREFIX + "b.jpg")]
        assert (body["total"], body["has_more"]) == (4, True)
        assert query.call_count == 1


def test_a_list_built_across_monday_midnight_is_rebuilt(client):
    from api.routers import capsules as router

    monday = time.mktime((2026, 3, 9, 0, 0, 0, 0, 0, -1))
    clock = [monday - 3]
    builds = []

    def _slow_build(conn, now=None, **kwargs):
        builds.append(now)
        clock[0] = monday + 4
        return []

    with mock.patch.object(router, "_capsule_cache", {}), \
            mock.patch.object(router, "get_db", return_value=nullcontext(mock.MagicMock())), \
            mock.patch.object(router.time, "time", side_effect=lambda: clock[0]), \
            mock.patch("analyzers.capsule_generator.generate_all_capsules", _slow_build):
        client.get("/api/capsules")
        client.get("/api/capsules")

    assert builds == [monday - 3, monday + 4]


def test_an_empty_list_is_rebuilt_minutes_later_not_next_week(client, every_path_opens):
    """A viewer started before its first scan, by the startup pass or by a first visit."""
    from api.routers import capsules as router

    clock = [time.mktime((2026, 3, 10, 12, 0, 0, 0, 0, -1))]
    library = []

    with mock.patch.object(router, "_capsule_cache", {}), \
            mock.patch.object(router, "get_db", return_value=nullcontext(mock.MagicMock())), \
            mock.patch.object(router.time, "time", side_effect=lambda: clock[0]), \
            mock.patch("analyzers.capsule_generator.generate_all_capsules",
                       side_effect=lambda conn, **kwargs: list(library)) as build:
        router._build_capsules(None, None)
        library.append(_make_capsule("scanned"))
        clock[0] += 60
        assert client.get("/api/capsules").json()["total"] == 0
        assert build.call_count == 1
        clock[0] += 600
        assert client.get("/api/capsules").json()["total"] == 1
