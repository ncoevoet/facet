"""Album tags: manual tags marked as organisation, kept off the photo page's content tags."""

import json
import sqlite3

import pytest

from api.auth import CurrentUser, get_optional_user, require_edition
from api.config import VIEWER_CONFIG
from api.db_helpers import (
    ALBUM_TAGS_SELECT, MANUAL_TAGS_CONTENT_SELECT, MANUAL_TAGS_SELECT,
    build_photo_select_columns, split_photo_tags,
)
from api.routers.gallery import _build_gallery_where
from db import DEFAULT_DB_PATH, init_database
from db.manual_tags import is_ai_tag_name, load_album_tag_set

PREFIX = "/at-"
EVENT = PREFIX + "club/fair/"
OPENING_1 = EVENT + "opening/one.jpg"
OPENING_2 = EVENT + "opening/two.jpg"
STALLS_1 = EVENT + "stalls/one.jpg"
OTHER = PREFIX + "elsewhere/one.jpg"
SEED_PATHS = [OPENING_1, OPENING_2, STALLS_1, OTHER]
CAMERA = "Album Tag Cam"

MARK = "/api/album_tags"
FACETS = "/api/album_tags/facets"
COUNT = "/api/photos/count"

TAGS = {
    OPENING_1: ["club/fair", "club/fair/opening", "photographer[kim]", "boat"],
    OPENING_2: ["club/fair", "club/fair/opening", "photographer[lee]"],
    STALLS_1: ["club/fair", "club/fair/stalls", "photographer[lee]"],
    OTHER: ["boat"],
}
ALBUM = ["club/fair", "club/fair/opening", "club/fair/stalls",
         "photographer[kim]", "photographer[lee]"]


@pytest.fixture()
def seeded(seed_photos_prefix):
    seed_photos_prefix(PREFIX, [
        {"path": p, "filename": p.rsplit("/", 1)[-1], "camera_model": CAMERA, "tags": "fashion, landscape"}
        for p in SEED_PATHS
    ])
    with sqlite3.connect(DEFAULT_DB_PATH) as conn:
        for path, tags in TAGS.items():
            conn.executemany(
                "INSERT INTO photo_manual_tags (photo_path, tag, source) VALUES (?, ?, 'user')",
                [(path, t) for t in tags],
            )
    yield
    with sqlite3.connect(DEFAULT_DB_PATH) as conn:
        conn.execute("DELETE FROM photo_manual_tags WHERE photo_path LIKE ?", (PREFIX + "%",))
        conn.executemany("DELETE FROM album_tags WHERE tag = ?", [(t,) for t in ALBUM + ["boat"]])
        # Every list, not only the tags: a full refresh caches them all from these photos.
        conn.execute("DELETE FROM stats_cache")


@pytest.fixture()
def marked(seeded, edition_client):
    for tag in ALBUM:
        assert edition_client.put(MARK, json={"tag": tag}).status_code == 200


def _album_rows():
    with sqlite3.connect(DEFAULT_DB_PATH) as conn:
        return {r[0] for r in conn.execute("SELECT tag FROM album_tags")}


def _facets(client, **params):
    resp = client.get(FACETS, params={"camera": CAMERA, **params})
    assert resp.status_code == 200, resp.text
    return {t["tag"]: t["count"] for t in resp.json()["tags"]}


def _counts_when_chosen(client, tags, **params):
    """What the gallery holds once each of ``tags`` is chosen on its own, for the ones that hold a photo."""
    totals = {tag: client.get(COUNT, params={"camera": CAMERA, **params, "album_tags": tag}).json()["total"]
              for tag in tags}
    return {tag: total for tag, total in totals.items() if total}


class TestHelpers:
    def test_split_photo_tags_fills_album_tags_and_drops_raw_alias(self):
        row = {"tags": "a", "manual_tags_raw": "boat", "album_tags_raw": "club/x\x1fclub"}
        photo = split_photo_tags([row, {"tags": None}], 3)
        assert photo[0]["manual_tags"] == ["boat"]
        assert photo[0]["album_tags"] == ["club", "club/x"]
        assert "album_tags_raw" not in photo[0]
        assert photo[1]["album_tags"] == []
        hidden = split_photo_tags([dict(row)], 3, include_manual_tags=False)[0]
        assert hidden["album_tags"] == [] and "album_tags_raw" not in hidden

    def test_select_uses_split_columns_when_registry_exists(self):
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            cols = build_photo_select_columns(conn)
        assert MANUAL_TAGS_CONTENT_SELECT in cols and ALBUM_TAGS_SELECT in cols
        assert MANUAL_TAGS_SELECT not in cols

    def test_every_manual_tag_is_read_when_the_registry_is_absent(self, tmp_path):
        path = str(tmp_path / "older.db")
        init_database(path)
        with sqlite3.connect(path) as conn:
            conn.execute("DROP TABLE album_tags")
            conn.execute("INSERT INTO photos (path, filename) VALUES ('/a.jpg', 'a.jpg')")
            conn.executemany("INSERT INTO photo_manual_tags (photo_path, tag, source) VALUES ('/a.jpg', ?, 'user')",
                             [("boat",), ("club/fair",)])
            cols = build_photo_select_columns(conn)
            assert MANUAL_TAGS_SELECT in cols
            assert MANUAL_TAGS_CONTENT_SELECT not in cols and ALBUM_TAGS_SELECT not in cols
            conn.row_factory = sqlite3.Row
            photo = split_photo_tags(conn.execute(f"SELECT {', '.join(cols)} FROM photos").fetchall(), 3)[0]
        assert photo["manual_tags"] == ["boat", "club/fair"] and photo["album_tags"] == []

    def test_load_album_tag_set_without_table(self):
        conn = sqlite3.connect(":memory:")
        assert load_album_tag_set(conn) == frozenset()


class TestMarking:
    def test_mark_is_normalized_and_idempotent(self, seeded, edition_client):
        first = edition_client.put(MARK, json={"tag": "  Club/Fair "}).json()
        assert first == {"success": True, "tag": "club/fair", "changed": True}
        again = edition_client.put(MARK, json={"tag": "club/fair"}).json()
        assert again["changed"] is False
        assert "club/fair" in _album_rows()

    def test_unmark_keeps_photo_rows(self, marked, edition_client):
        resp = edition_client.request("DELETE", MARK, json={"tag": "photographer[kim]"})
        assert resp.json()["changed"] is True
        assert "photographer[kim]" not in _album_rows()
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            assert conn.execute(
                "SELECT 1 FROM photo_manual_tags WHERE photo_path = ? AND tag = 'photographer[kim]'",
                (OPENING_1,),
            ).fetchone()

    def test_invalid_tag_is_422(self, seeded, edition_client):
        assert edition_client.put(MARK, json={"tag": "a,b"}).status_code == 422

    def test_writes_need_edition(self, seeded, regular_client):
        assert regular_client.put(MARK, json={"tag": "x"}).status_code in (401, 403)
        assert regular_client.request("DELETE", MARK, json={"tag": "x"}).status_code in (401, 403)


class TestReading:
    def test_photo_splits_content_and_album_tags(self, marked, edition_client):
        photo = edition_client.get("/api/photo", params={"path": OPENING_1}).json()
        assert photo["manual_tags"] == ["boat"]
        assert photo["album_tags"] == ["club/fair", "club/fair/opening", "photographer[kim]"]

    def test_unmarked_tags_stay_content(self, seeded, edition_client):
        photo = edition_client.get("/api/photo", params={"path": OPENING_1}).json()
        assert "club/fair" in photo["manual_tags"]
        assert photo["album_tags"] == []

    def test_list_counts(self, marked, edition_client):
        tags = {t["tag"]: t["count"] for t in edition_client.get(MARK).json()["tags"]}
        assert tags["club/fair"] == 3
        assert tags["club/fair/opening"] == 2
        assert tags["photographer[lee]"] == 2
        assert "boat" not in tags

    def test_list_names_nothing_to_a_caller_who_may_see_nothing(self, marked, anonymous_client, monkeypatch):
        monkeypatch.setitem(VIEWER_CONFIG, "password", "secret")
        assert anonymous_client.get(MARK).json()["tags"] == []

    def test_list_hides_unused_tags_from_a_caller_who_cannot_edit(self, marked, edition_client, regular_client):
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            conn.execute("INSERT OR IGNORE INTO album_tags (tag) VALUES ('nobody/uses/this')")
        try:
            assert "nobody/uses/this" in {t["tag"] for t in edition_client.get(MARK).json()["tags"]}
            assert "nobody/uses/this" not in {t["tag"] for t in regular_client.get(MARK).json()["tags"]}
        finally:
            with sqlite3.connect(DEFAULT_DB_PATH) as conn:
                conn.execute("DELETE FROM album_tags WHERE tag = 'nobody/uses/this'")

    def test_list_counts_leave_out_gone_photos(self, marked, edition_client):
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            conn.execute("INSERT INTO photo_file_state (photo_path, state) VALUES (?, 'trashed')", (OPENING_2,))
        try:
            tags = {t["tag"]: t["count"] for t in edition_client.get(MARK).json()["tags"]}
            assert tags["club/fair/opening"] == 1
            assert tags["club/fair"] == 2
        finally:
            with sqlite3.connect(DEFAULT_DB_PATH) as conn:
                conn.execute("DELETE FROM photo_file_state WHERE photo_path = ?", (OPENING_2,))

    def test_facets_follow_the_view_and_ignore_album_tags(self, marked, edition_client):
        params = {"camera": CAMERA, "album_tags": "club/fair/opening"}
        tags = {t["tag"]: t["count"] for t in edition_client.get(FACETS, params=params).json()["tags"]}
        assert tags == {
            "club/fair": 3, "club/fair/opening": 2, "club/fair/stalls": 1,
            "photographer[kim]": 1, "photographer[lee]": 2,
        }

    def test_facets_scope_to_a_folder(self, marked, edition_client):
        params = {"camera": CAMERA, "path_prefix": EVENT + "stalls/"}
        tags = {t["tag"]: t["count"] for t in edition_client.get(FACETS, params=params).json()["tags"]}
        assert tags == {"club/fair": 1, "club/fair/stalls": 1, "photographer[lee]": 1}

    @pytest.mark.parametrize("hits", [[STALLS_1], [OPENING_1, STALLS_1], []])
    def test_facets_count_the_photos_of_a_semantic_search(self, marked, edition_client, monkeypatch, hits):
        from api.routers import gallery
        from api.routers.search import Candidates

        async def candidates(*_args):
            return Candidates(dict.fromkeys(hits, 0.9), dict.fromkeys(hits, 0.9), json.dumps(hits))

        monkeypatch.setattr(gallery, "semantic_candidates", candidates)
        monkeypatch.setitem(VIEWER_CONFIG["features"], "show_semantic_search", True)
        facets = _facets(edition_client, semantic_q="a stall")
        assert facets.get("club/fair", 0) == len(hits)
        assert facets == _counts_when_chosen(edition_client, ALBUM, semantic_q="a stall")

    def test_facets_refuse_a_semantic_search_the_gallery_refuses(self, marked, edition_client, monkeypatch):
        monkeypatch.setitem(VIEWER_CONFIG["features"], "show_semantic_search", False)
        assert edition_client.get(FACETS, params={"semantic_q": "a stall"}).status_code == 400
        assert edition_client.get(FACETS, params={"semantic_threshold": "0.5"}).status_code == 400

    def test_facets_count_grouped_files_as_one_photo(self, marked, edition_client):
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            conn.execute("INSERT INTO logical_assets (id, revision) VALUES ('at-pair', 1)")
            conn.executemany("INSERT INTO logical_asset_members VALUES ('at-pair', ?, ?)",
                             [(OPENING_1, 0), (OPENING_2, 1)])
        try:
            facets = _facets(edition_client)
            assert facets["club/fair/opening"] == 1 and facets["photographer[lee]"] == 1
            assert facets == _counts_when_chosen(edition_client, ALBUM)
        finally:
            with sqlite3.connect(DEFAULT_DB_PATH) as conn:
                conn.execute("DELETE FROM logical_asset_members WHERE asset_id = 'at-pair'")
                conn.execute("DELETE FROM logical_assets WHERE id = 'at-pair'")

    def test_facets_name_every_album_tag_of_the_view(self, marked, edition_client):
        many = [f"a/{i:03d}/part" for i in range(210)]
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            conn.executemany("INSERT INTO album_tags (tag) VALUES (?)", [(t,) for t in many])
            conn.executemany("INSERT INTO photo_manual_tags (photo_path, tag, source) VALUES (?, ?, 'user')",
                             [(STALLS_1, t) for t in many])
        try:
            facets = _facets(edition_client)
            assert set(facets) == {*many, *ALBUM}
        finally:
            with sqlite3.connect(DEFAULT_DB_PATH) as conn:
                conn.executemany("DELETE FROM album_tags WHERE tag = ?", [(t,) for t in many])

    def test_tag_dropdown_leaves_album_tags_out(self, marked, edition_client):
        values = [t[0] for t in edition_client.get("/api/filter_options/tags").json()["tags"]]
        assert "boat" in values
        assert not set(ALBUM) & set(values)

    def test_facets_follow_a_content_tag(self, marked, edition_client):
        params = {"camera": CAMERA, "tag": "boat"}
        tags = {t["tag"]: t["count"] for t in edition_client.get(FACETS, params=params).json()["tags"]}
        assert tags == {"club/fair": 1, "club/fair/opening": 1, "photographer[kim]": 1}

    @pytest.mark.parametrize("album_tags, expected", [
        ("club/fair/opening", [OPENING_1, OPENING_2]),
        ("photographer[lee]", [OPENING_2, STALLS_1]),
        ("club/fair/opening,photographer[lee]", [OPENING_2]),
        ("club/fair/stalls,photographer[kim]", []),
        (" club/fair/opening , ", [OPENING_1, OPENING_2]),
    ])
    def test_album_tags_must_all_match(self, marked, edition_client, album_tags, expected):
        resp = edition_client.get("/api/photos", params={"camera": CAMERA, "album_tags": album_tags})
        assert resp.status_code == 200
        assert sorted(p["path"] for p in resp.json()["photos"]) == sorted(expected)

    @pytest.mark.parametrize("include_manual, expected", [(True, [OPENING_1, OPENING_2]), (False, [])])
    def test_a_share_link_query_cannot_probe_album_tags(self, marked, include_manual, expected):
        """``include_manual=False`` is how a share link builds its WHERE."""
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            where, params = _build_gallery_where(
                {"camera": CAMERA, "album_tags": "club/fair/opening"}, conn, include_manual=include_manual)
            rows = conn.execute(f"SELECT path FROM photos WHERE {' AND '.join(where)}", params).fetchall()
        assert sorted(r[0] for r in rows) == expected

    @pytest.mark.parametrize("single_photo, kept, dropped", [
        (False, "photos.path IN (SELECT m.photo_path", "m.photo_path = photos.path"),
        (True, "m.photo_path = photos.path", "photos.path IN (SELECT m.photo_path"),
    ])
    def test_album_tags_probe_per_photo_only_for_one_photo(self, marked, single_photo, kept, dropped):
        """A library-wide query resolves each tag once; probing every photo reads the whole library."""
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            where, params = _build_gallery_where(
                {"camera": CAMERA, "album_tags": "club/fair/opening,photographer[lee]"}, conn,
                single_photo=single_photo)
            sql = " AND ".join(where)
            assert sql.count(kept) == 2 and dropped not in sql
            assert conn.execute(f"SELECT path FROM photos WHERE {sql}", params).fetchall() == [(OPENING_2,)]

    def test_gallery_filter_still_matches_album_tag(self, marked, edition_client):
        resp = edition_client.get("/api/photos", params={"camera": CAMERA, "tag": "club/fair/opening"})
        assert sorted(p["path"] for p in resp.json()["photos"]) == [OPENING_1, OPENING_2]

    def test_album_tags_ignore_a_tag_that_is_not_marked(self, marked, edition_client):
        resp = edition_client.get("/api/photos", params={"camera": CAMERA, "album_tags": "boat"})
        assert resp.json()["photos"] == []

    @pytest.mark.parametrize("params", [{}, {"path_prefix": EVENT}])
    def test_dropped_album_tags_do_not_shorten_the_tag_list(self, marked, edition_client, monkeypatch, params):
        monkeypatch.setitem(VIEWER_CONFIG["dropdowns"], "max_tags", 3)
        values = [t[0] for t in edition_client.get("/api/filter_options/tags", params=params).json()["tags"]]
        assert len(values) == 3
        assert not set(ALBUM) & set(values)


@pytest.fixture()
def ai_boat(seeded):
    """``boat`` is also an AI tag, of the one photo nobody tagged by hand."""
    with sqlite3.connect(DEFAULT_DB_PATH) as conn:
        conn.execute("UPDATE photos SET tags = 'boat, landscape' WHERE path = ?", (STALLS_1,))
        conn.execute("INSERT OR IGNORE INTO photo_tags (photo_path, tag) VALUES (?, 'boat')", (STALLS_1,))
    yield
    with sqlite3.connect(DEFAULT_DB_PATH) as conn:
        conn.execute("DELETE FROM photo_tags WHERE photo_path = ?", (STALLS_1,))


class TestNamesThatAreAiTags:
    def test_marking_an_ai_tag_name_is_refused_with_a_reason(self, ai_boat, edition_client):
        resp = edition_client.put(MARK, json={"tag": "Boat"})
        assert resp.status_code == 409
        assert "'boat' is also an automatic tag" in resp.json()["detail"]
        assert "boat" not in _album_rows()

    @pytest.mark.parametrize("table", ["empty", "absent"])
    def test_ai_name_lookup_without_the_photo_tags_table(self, tmp_path, table):
        path = str(tmp_path / "untagged.db")
        init_database(path)
        with sqlite3.connect(path) as conn:
            conn.execute("INSERT INTO photos (path, filename, tags) VALUES ('/a.jpg', 'a.jpg', 'Boat, golden hour')")
            if table == "absent":
                conn.execute("DROP TABLE photo_tags")
            assert is_ai_tag_name(conn, "boat") and is_ai_tag_name(conn, "golden hour")
            assert not is_ai_tag_name(conn, "golden")

    @pytest.mark.parametrize("params", [{}, {"path_prefix": EVENT}, {"query": "boat"}])
    def test_an_ai_tag_a_later_scan_brings_stays_in_the_tag_list(self, ai_boat, edition_client, params):
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            conn.execute("INSERT INTO album_tags (tag) VALUES ('boat')")
        tags = dict(edition_client.get("/api/filter_options/tags", params=params).json()["tags"])
        assert tags["boat"] == 1  # the AI photo; the two manual assignments are left out

    def test_the_cached_tag_list_drops_the_manual_half_only(self, ai_boat, edition_client):
        from db.stats_cache import refresh_stats_cache
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            conn.executemany("INSERT INTO album_tags (tag) VALUES (?)", [("boat",), ("club/fair",)])
        refresh_stats_cache(DEFAULT_DB_PATH, verbose=False)
        body = edition_client.get("/api/filter_options/tags").json()
        assert body["cached"] is True
        tags = dict(body["tags"])
        assert tags["boat"] == 1 and "club/fair" not in tags
        # A mark changes the list, so it is built again.
        edition_client.request("DELETE", MARK, json={"tag": "club/fair"})
        body = edition_client.get("/api/filter_options/tags").json()
        assert body["cached"] is False and dict(body["tags"])["club/fair"] == 3


class TestTwoUsers:
    def test_an_editor_never_sees_a_name_only_another_user_carries(self, marked, edition_client, monkeypatch):
        """Each user owns one folder; both can edit."""
        directories = {"test": [EVENT + "opening/"], "other": [EVENT + "stalls/"]}
        monkeypatch.setattr("api.db_helpers.is_multi_user_enabled", lambda: True)
        monkeypatch.setattr("api.routers.album_tags.is_multi_user_enabled", lambda: True)
        monkeypatch.setattr("api.db_helpers.get_user_directories", lambda user_id: directories[user_id])
        first = {t["tag"]: t["count"] for t in edition_client.get(MARK).json()["tags"]}
        assert first == {"club/fair": 2, "club/fair/opening": 2, "photographer[kim]": 1, "photographer[lee]": 1}
        edition_client.app.dependency_overrides[get_optional_user] = lambda: CurrentUser(
            user_id="other", role="admin", edition_authenticated=True)
        second = {t["tag"]: t["count"] for t in edition_client.get(MARK).json()["tags"]}
        assert second == {"club/fair": 1, "club/fair/stalls": 1, "photographer[lee]": 1}


    def test_a_rename_keeps_the_mark_while_the_photos_of_another_user_carry_the_old_name(
            self, marked, edition_client, monkeypatch):
        """Each user owns one folder; ``club/fair`` is on photos of both."""
        directories = {"test": [EVENT + "opening/"], "other": [EVENT + "stalls/"]}
        monkeypatch.setattr("api.db_helpers.is_multi_user_enabled", lambda: True)
        monkeypatch.setattr("api.db_helpers.get_user_directories", lambda user_id: directories[user_id])

        def rename():
            body = {"source": "club/fair", "target": "club/gala"}
            preview = edition_client.post("/api/manual_tags/manage/preview", json=body).json()
            resp = edition_client.post("/api/manual_tags/manage/apply",
                                       json={**body, "preview_token": preview["preview_token"]})
            assert resp.status_code == 200, resp.text
            return resp.json()["changed"]

        try:
            assert rename() == 2
            assert {"club/fair", "club/gala"} <= _album_rows()
            edition_client.app.dependency_overrides[get_optional_user] = lambda: CurrentUser(
                user_id="other", role="admin", edition_authenticated=True)
            edition_client.app.dependency_overrides[require_edition] = lambda: CurrentUser(
                user_id="other", role="admin", edition_authenticated=True)
            assert rename() == 1
            assert "club/fair" not in _album_rows() and "club/gala" in _album_rows()
        finally:
            with sqlite3.connect(DEFAULT_DB_PATH) as conn:
                conn.execute("DELETE FROM album_tags WHERE tag = 'club/gala'")


class TestOtherWrites:
    def test_adding_a_tag_says_whether_it_is_an_album_tag(self, marked, edition_client):
        for tag, expected in (("club/fair", True), ("tent", False)):
            body = edition_client.put("/api/photo/manual_tags", json={"path": OTHER, "tag": tag}).json()
            assert (body["tag"], body["album_tag"]) == (tag, expected)

    @pytest.mark.parametrize("target, marked_after", [("club/fair/closing", True), (None, False)])
    def test_a_renamed_album_tag_stays_one(self, marked, edition_client, target, marked_after):
        body = {"source": "club/fair/opening", "target": target}
        preview = edition_client.post("/api/manual_tags/manage/preview", json=body).json()
        resp = edition_client.post("/api/manual_tags/manage/apply",
                                   json={**body, "preview_token": preview["preview_token"]})
        assert resp.status_code == 200, resp.text
        try:
            assert ("club/fair/closing" in _album_rows()) is marked_after
            assert ("club/fair/opening" in _album_rows()) is not marked_after
        finally:
            with sqlite3.connect(DEFAULT_DB_PATH) as conn:
                conn.execute("DELETE FROM album_tags WHERE tag = 'club/fair/closing'")

    @pytest.mark.parametrize("target", ["boat", "landscape"])
    def test_a_merge_into_an_existing_name_does_not_mark_it(self, marked, edition_client, target):
        """``boat`` is a content tag of other photos, ``landscape`` an AI tag."""
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            conn.executemany("INSERT OR IGNORE INTO photo_tags (photo_path, tag) VALUES (?, 'landscape')",
                             [(p,) for p in SEED_PATHS])
        body = {"source": "club/fair/opening", "target": target}
        try:
            preview = edition_client.post("/api/manual_tags/manage/preview", json=body).json()
            resp = edition_client.post("/api/manual_tags/manage/apply",
                                       json={**body, "preview_token": preview["preview_token"]})
            assert resp.status_code == 200, resp.text
            assert target not in _album_rows()
            assert "club/fair/opening" not in _album_rows()
        finally:
            with sqlite3.connect(DEFAULT_DB_PATH) as conn:
                conn.execute("DELETE FROM photo_tags WHERE photo_path LIKE ?", (PREFIX + "%",))

    def test_viewer_sync_carries_the_marks_of_both_sides(self, tmp_path):
        from db.maintenance import export_viewer_db
        source, viewer = str(tmp_path / "source.db"), str(tmp_path / "viewer.db")
        for path, tag in ((source, "from/source"), (viewer, "from/viewer")):
            init_database(path)
            with sqlite3.connect(path) as conn:
                conn.execute("INSERT INTO album_tags (tag) VALUES (?)", (tag,))
        export_viewer_db(source, viewer, verbose=False)
        with sqlite3.connect(viewer) as conn:
            assert {r[0] for r in conn.execute("SELECT tag FROM album_tags")} == {"from/source", "from/viewer"}
