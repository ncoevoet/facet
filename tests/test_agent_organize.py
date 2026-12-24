"""Organize tools over /mcp: places, capture dates, album details and undo.

Real auth chain (``agent_app``), real routes, seeded rows in the shared session database.
"""

from types import SimpleNamespace

import pytest

from api.routers import albums
from tests.conftest import AGENT_DIR, agent_db, intercept_internal_call, second_writer_answers, wait_until

PREFIX = AGENT_DIR + "organize/"
P = [PREFIX + f"{name}.jpg" for name in "abcd"]
HOME = (48.85, 2.35)
CAMERA = "Organize Cam"


@pytest.fixture()
def photos(seed_photos_prefix):
    """Two photos with no place (one has no date), one with a place, one elsewhere in time."""
    def wipe():
        for table in ("organization_history", "saved_places", "recent_places"):
            agent_db(f"DELETE FROM {table}")
    wipe()
    yield seed_photos_prefix(PREFIX, [{**row, "camera_model": CAMERA} for row in (
        {"path": P[0], "filename": "a.jpg", "date_taken": "2026:06:01 10:00:00"},
        {"path": P[1], "filename": "b.jpg", "date_taken": None},
        {"path": P[2], "filename": "c.jpg", "date_taken": "2026:06:01 12:00:00", "gps_latitude": 1.0, "gps_longitude": 2.0},
        {"path": P[3], "filename": "d.jpg", "date_taken": "2026:06:02 12:00:00"},
    )])
    wipe()


@pytest.fixture()
def edition(agent_app, photos):
    env = agent_app("legacy", allow_destructive=True)
    headers = env.login(edition=True)
    token = env.token(headers, "edition")
    return SimpleNamespace(env=env, headers=headers, call=lambda tool, **arguments: env.call(token, tool, arguments))


def place(path):
    return agent_db("SELECT gps_latitude, gps_longitude, COALESCE(gps_manually_set, 0) FROM photos WHERE path = ?", path)[0]


def date(path):
    return agent_db("SELECT date_taken, COALESCE(date_manually_set, 0) FROM photos WHERE path = ?", path)[0]


def confirmed(call, tool, **request):
    """Dry run, then the real run with its ``confirm``; returns both envelopes."""
    preview = call(tool, **request)
    assert preview["ok"], preview
    return preview["data"], call(tool, **request, dry_run=False, confirm=preview["data"]["confirm"])


class TestSetLocation:
    POINT = {"latitude": HOME[0], "longitude": HOME[1]}

    def test_the_dry_run_writes_nothing_and_the_real_run_keeps_known_places(self, edition):
        preview, done = confirmed(edition.call, "set_location", paths=P[:3], **self.POINT)
        assert (preview["would_change"], preview["skipped"], preview["overwritten"]) == (2, 1, 0)
        assert [s["path"] for s in preview["samples"]] == P[:2] and "preview_token" not in preview
        assert done["data"]["affected"] == 2
        assert place(P[0]) == (*HOME, 1) and place(P[2]) == (1.0, 2.0, 0)

    def test_replacing_a_place_is_counted_and_shows_the_old_one(self, edition):
        preview, done = confirmed(edition.call, "set_location", paths=P[1:3], only_missing=False, **self.POINT)
        assert (preview["would_change"], preview["overwritten"]) == (2, 1)
        assert {"path": P[2], "old_latitude": 1.0, "old_longitude": 2.0} in preview["samples"]
        assert done["data"]["affected"] == 2 and place(P[2]) == (*HOME, 1)

    def test_a_saved_place_is_found_by_name_in_any_letter_case(self, edition):
        edition.env.client.post("/api/places", headers=edition.headers,
                                json={"name": "Home", "latitude": HOME[0], "longitude": HOME[1]})
        _, done = confirmed(edition.call, "set_location", paths=[P[0]], place="home ")
        assert done["ok"] and place(P[0]) == (*HOME, 1)
        assert agent_db("SELECT use_count FROM saved_places") == [(1,)]
        unknown = edition.call("set_location", paths=[P[1]], place="Office")
        assert (unknown["error"], unknown["saved_places"]) == ("invalid_input", ["Home"])

    @pytest.mark.parametrize("arguments", [
        {}, {"latitude": 1.0}, {"latitude": 1.0, "longitude": 2.0, "place": "Home"}, {"latitude": 91.0, "longitude": 2.0}])
    def test_it_takes_a_point_or_a_place(self, edition, arguments):
        assert edition.call("set_location", paths=[P[0]], **arguments)["error"] == "invalid_input"

    def test_filters_reach_the_photos_of_the_same_search(self, edition):
        scope = {"filters": {"camera": CAMERA}, "exclude": [P[3]], **self.POINT}
        assert edition.call("set_location", **scope, expected_count=1)["actual_count"] == 4
        _, done = confirmed(edition.call, "set_location", **scope, expected_count=4)
        assert done["ok"], done
        assert [place(path)[2] for path in P] == [1, 1, 0, 0]

    def test_the_confirm_covers_these_photos_and_this_point_only(self, edition):
        confirm = edition.call("set_location", paths=P[:2], **self.POINT)["data"]["confirm"]
        moved = {"latitude": 10.0, "longitude": 20.0}
        assert edition.call("set_location", paths=P[:2], **moved, dry_run=False, confirm=confirm)["error"] == "confirmation_required"
        confirm = edition.call("set_location", paths=P[:2], **self.POINT)["data"]["confirm"]
        agent_db("UPDATE photos SET gps_latitude = 5, gps_longitude = 6 WHERE path = ?", P[0])
        assert edition.call("set_location", paths=P[:2], **self.POINT, dry_run=False, confirm=confirm)["error"] == "confirmation_required"
        assert place(P[1])[0] is None

    def test_nothing_to_change_asks_for_no_confirmation(self, edition):
        for dry_run in (True, False):
            same = edition.call("set_location", paths=[P[2]], **self.POINT, dry_run=dry_run)["data"]
            assert (same["dry_run"], same["affected"], same["would_change"], same["note"]) == (dry_run, 0, 0, "nothing to change")
            assert "confirm" not in same

    def test_more_than_a_thousand_photos_is_too_large(self, edition):
        too_many = [PREFIX + f"{i}.jpg" for i in range(1001)]
        assert edition.call("set_location", paths=too_many, **self.POINT)["error"] == "too_large"

    def test_the_photo_limit_counts_what_exclude_leaves(self, edition, monkeypatch):
        intercept_internal_call(monkeypatch, lambda tool, kw: (
            {"ok": True, "data": {"total": 1001}} if tool == "photos_count" else None))
        scope = {"filters": {"camera": CAMERA}, "expected_count": 1001, **self.POINT}
        assert edition.call("set_location", **scope)["error"] == "too_large"
        assert edition.call("set_location", **scope, exclude=[P[3]])["data"]["would_change"] == 2


class TestSetCaptureDates:
    def test_a_shift_moves_dated_photos_only(self, edition):
        preview, done = confirmed(edition.call, "set_capture_dates", paths=P[:3], offset_seconds=3600)
        assert (preview["would_change"], preview["skipped"]) == (2, 1)
        assert preview["samples"][0] == {"path": P[0], "old_date": "2026:06:01 10:00:00", "new_date": "2026:06:01 11:00:00",
                                         "camera_date": "2026:06:01 10:00:00", "time_correction": "+1h",
                                         "time_correction_seconds": 3600, "already_corrected": False}
        assert done["data"]["affected"] == 2
        assert date(P[0]) == ("2026:06:01 11:00:00", 1) and date(P[1])[0] is None

    def test_a_date_fills_the_undated_photos_and_replaces_none(self, edition):
        _, done = confirmed(edition.call, "set_capture_dates", paths=P[:2], set_date="2020-01-02 03:04:05")
        assert done["data"]["affected"] == 1
        assert date(P[1]) == ("2020:01:02 03:04:05", 1) and date(P[0])[0] == "2026:06:01 10:00:00"

    @pytest.mark.parametrize("arguments", [{}, {"offset_seconds": 60, "set_date": "2020-01-02 03:04:05"},
                                           {"set_date": "yesterday"}])
    def test_it_takes_a_shift_or_a_date(self, edition, arguments):
        assert edition.call("set_capture_dates", paths=[P[0]], **arguments)["error"] == "invalid_input"

    def test_a_photo_changed_since_the_dry_run_voids_the_confirm(self, edition):
        confirm = edition.call("set_capture_dates", paths=P[:1], offset_seconds=60)["data"]["confirm"]
        agent_db("UPDATE photos SET date_taken = '2026:06:03 10:00:00' WHERE path = ?", P[0])
        refused = edition.call("set_capture_dates", paths=P[:1], offset_seconds=60, dry_run=False, confirm=confirm)
        assert refused["error"] == "confirmation_required" and date(P[0])[0] == "2026:06:03 10:00:00"


class TestResetFromFile:
    @pytest.fixture()
    def on_disk(self, monkeypatch, tmp_path):
        """The seeded rows have no file: both routes read one stand-in file with a place and a date."""
        file = tmp_path / "photo.jpg"
        file.write_bytes(b"x")
        metadata = {"gps_latitude": 7.5, "gps_longitude": 8.5, "date_taken": "2019:01:01 00:00:00"}
        for module in ("map", "capture_dates"):
            monkeypatch.setattr(f"api.routers.{module}.resolve_photo_disk_path", lambda path: str(file))
            monkeypatch.setattr(f"api.routers.{module}.get_exif_batch", lambda paths: dict.fromkeys(paths, metadata))

    def test_it_reads_the_file_again_and_can_be_undone(self, edition, on_disk):
        confirmed(edition.call, "set_location", paths=[P[0]], **TestSetLocation.POINT)
        reset = edition.call("reset_from_file", path=P[0], field="location")
        assert reset["data"] == {"affected": 1, "path": P[0], "gps_latitude": 7.5, "gps_longitude": 8.5}
        assert place(P[0]) == (7.5, 8.5, 0)
        dated = edition.call("reset_from_file", path=P[0], field="capture_date")
        assert dated["data"]["date_taken"] == "2019:01:01 00:00:00" and date(P[0]) == ("2019:01:01 00:00:00", 0)
        latest = edition.call("list_changes", limit=1)["data"]["rows"][0]
        assert latest["kind"] == "date"
        assert edition.call("undo_change", entry_id=latest["entry_id"])["ok"]
        assert date(P[0])[0] == "2026:06:01 10:00:00"

    def test_an_unknown_photo_is_not_found(self, edition):
        for field in ("location", "capture_date"):
            assert edition.call("reset_from_file", path=PREFIX + "none.jpg", field=field)["error"] == "not_found"


@pytest.fixture()
def album(edition):
    made = edition.call("create_album", name="Trip", description="Old text", paths=P[:2])
    assert made["ok"], made
    album_id = agent_db("SELECT id FROM albums WHERE name = 'Trip' ORDER BY id DESC LIMIT 1")[0][0]
    yield album_id
    agent_db("DELETE FROM photo_scoring_overrides WHERE photo_path LIKE ?", PREFIX + "%")
    for table, column in (("album_client_picks", "album_id"), ("album_photos", "album_id"), ("albums", "id")):
        agent_db(f"DELETE FROM {table} WHERE {column} = ?", album_id)


class TestAlbums:
    def test_an_update_returns_the_album_before_and_after(self, edition, album):
        done = edition.call("update_album", album_id=album, name=" Holiday ", description="", cover_path=P[1])
        assert done["ok"], done
        assert done["data"]["album"] == {"id": album, "name": "Holiday", "description": "", "cover_path": P[1],
                                         "is_smart": False, "photo_count": 2}
        assert (done["data"]["previous"]["name"], done["data"]["previous"]["description"]) == ("Trip", "Old text")

    def test_an_update_leaves_out_what_it_does_not_name(self, edition, album):
        edition.call("update_album", album_id=album, cover_path=P[0])
        assert agent_db("SELECT name, description, cover_photo_path FROM albums WHERE id = ?", album) == [("Trip", "Old text", P[0])]

    def test_bad_updates_are_refused(self, edition, album):
        assert edition.call("update_album", album_id=album)["error"] == "invalid_input"
        assert edition.call("update_album", album_id=album, name="  ")["error"] == "invalid_input"
        assert edition.call("delete_album", album_id=2 ** 63)["error"] == "invalid_input"
        assert edition.call("update_album", album_id=album, cover_path=PREFIX + "none.jpg")["error"] == "not_found"
        assert edition.call("update_album", album_id=999999999, name="x")["error"] == "not_found"

    @pytest.mark.parametrize("tool, args", [
        ("search_photos", {"show": False}), ("cull_report", {}),
        ("batch_set_rating", {"rating": 4, "expected_count": 4})])
    def test_a_filter_nobody_can_read_is_never_dropped(self, edition, tool, args):
        """The gallery ignores such a value, so the call would reach every photo."""
        for filters in ({"album_id": "My album"}, {"album_id": 2 ** 63}, {"min_rating": 6}, {"min_iso": "high"},
                        {"quality_tier": "best"}, {"file_type": "jpeg,bogus"}, {"raw_companion": "maybe"}, {"type": "no such type"}, {"date_to": "yesterday"},
                        {"gps_lat": 1.0, "gps_lng": 2.0}, {"is_monochrome": False}, {"is_silhouette": "0"},
                        {"no_gps": False}, {"no_capture_date": "false"}, {"faces_need_names": 0},
                        {"manual_faces_need_review": False},
                        {"gps_lat": "north", "gps_lng": 2.0, "gps_radius_km": 5},
                        {"gps_lat": 1.0, "gps_lng": "east", "gps_radius_km": 5},
                        {"gps_lat": 1.0, "gps_lng": 2.0, "gps_radius_km": "near"}):
            assert edition.call(tool, filters=filters, **args)["error"] == "invalid_input", filters

    def test_an_album_filter_finds_the_photos_of_the_album(self, edition, album):
        for album_id in (album, str(album), float(album)):
            found = edition.call("search_photos", filters={"album_id": album_id}, show=False)["data"]
            assert found["total"] == 2, album_id

    def test_a_delete_shows_what_goes_with_the_album(self, edition, album):
        agent_db("UPDATE albums SET share_token = 'secret', scoring_context = 'sport' WHERE id = ?", album)
        agent_db("INSERT INTO album_client_picks(album_id, photo_path, picked, comment) VALUES (?, ?, 1, 'keep'), "
                 "(?, ?, 1, NULL), (?, ?, 0, 'crop it'), (?, ?, 0, 'too dark')",
                 album, P[0], album, P[1], album, P[2], album, P[3])
        agent_db("INSERT INTO photo_scoring_overrides(photo_path, scoring_context, source) VALUES (?, 'sport', ?)",
                 P[0], f"album:{album}")
        preview = edition.call("delete_album", album_id=album)["data"]
        shown = preview["album"]
        assert (shown["is_shared"], shown["scoring_context"], shown["photo_count"]) == (True, "sport", 2)
        assert (shown["client_picks"], shown["client_comments"]) == (2, 3), "a pick and a comment are counted apart"
        assert "secret" not in str(preview)
        assert edition.call("delete_album", album_id=album, dry_run=False)["error"] == "confirmation_required"
        assert edition.call("delete_album", album_id=album, dry_run=False, confirm=preview["confirm"])["ok"]
        assert agent_db("SELECT COUNT(*) FROM albums WHERE id = ?", album) == [(0,)]
        assert agent_db("SELECT COUNT(*) FROM album_client_picks WHERE album_id = ?", album) == [(0,)]
        assert agent_db("SELECT COUNT(*) FROM photo_scoring_overrides WHERE photo_path = ?", P[0]) == [(0,)]
        assert agent_db("SELECT COUNT(*) FROM photos WHERE path = ?", P[0]) == [(1,)]

    def test_an_album_changed_since_the_preview_is_not_deleted(self, edition, album):
        confirm = edition.call("delete_album", album_id=album)["data"]["confirm"]
        edition.call("album_add_photos", album_id=album, paths=[P[2]])
        assert edition.call("delete_album", album_id=album, dry_run=False, confirm=confirm)["error"] == "confirmation_required"
        assert agent_db("SELECT COUNT(*) FROM albums WHERE id = ?", album) == [(1,)]

    @pytest.mark.parametrize("change", ("photo", "filter", "pick"))
    def test_a_change_the_preview_does_not_show_voids_the_confirm_too(self, edition, album, change):
        """Same name and same counts, but another photo, another filter or another client pick."""
        agent_db("UPDATE albums SET updated_at = '2026-01-01 00:00:00', smart_filter_json = '{\"rating\": 4}' WHERE id = ?", album)
        agent_db("INSERT INTO album_client_picks(album_id, photo_path, picked) VALUES (?, ?, 1)", album, P[0])
        before = edition.call("delete_album", album_id=album)["data"]
        if change == "photo":
            edition.call("album_remove_photos", album_id=album, paths=[P[1]])
            edition.call("album_add_photos", album_id=album, paths=[P[2]])
        elif change == "filter":
            agent_db("UPDATE albums SET smart_filter_json = '{\"rating\": 1}' WHERE id = ?", album)
        else:
            agent_db("UPDATE album_client_picks SET photo_path = ? WHERE album_id = ?", P[1], album)
        refused = edition.call("delete_album", album_id=album, dry_run=False, confirm=before["confirm"])
        assert refused["error"] == "confirmation_required"
        assert edition.call("delete_album", album_id=album)["data"]["album"] == before["album"]
        assert agent_db("SELECT COUNT(*) FROM albums WHERE id = ?", album) == [(1,)]

    def test_a_client_pick_made_during_the_delete_stops_it(self, edition, album, monkeypatch):
        confirm = edition.call("delete_album", album_id=album)["data"]["confirm"]

        def pick_first(tool, kwargs):
            if tool == "delete_album":
                agent_db("INSERT INTO album_client_picks(album_id, photo_path, picked) VALUES (?, ?, 1)", album, P[0])

        intercept_internal_call(monkeypatch, pick_first)
        assert edition.call("delete_album", album_id=album, dry_run=False, confirm=confirm)["error"] == "confirmation_required"
        assert agent_db("SELECT COUNT(*) FROM albums WHERE id = ?", album) == [(1,)]
        assert agent_db("SELECT COUNT(*) FROM album_photos WHERE album_id = ?", album) == [(2,)]

    def test_nothing_can_be_written_between_the_check_and_the_delete(self, edition, album, monkeypatch):
        confirm = edition.call("delete_album", album_id=album)["data"]["confirm"]
        answers = second_writer_answers(monkeypatch, albums, "_album_digest")
        assert edition.call("delete_album", album_id=album, dry_run=False, confirm=confirm)["ok"]
        assert answers == ["free", "database is locked"]  # the assistant's own read, then the check of the delete

    def test_another_accounts_album_is_out_of_reach(self, agent_app, album):
        env = agent_app("multi", allow_destructive=True)
        agent_db("UPDATE albums SET user_id = 'alice' WHERE id = ?", album)
        root = env.token(env.login("root"), "edition")
        for tool, arguments in (("update_album", {"name": "x"}), ("delete_album", {})):
            assert env.call(root, tool, {"album_id": album, **arguments})["error"] == "forbidden_level"

    def test_delete_is_not_offered_without_the_destructive_setting(self, agent_app, photos):
        env = agent_app("legacy")
        names = env.tool_names(env.token(env.login(edition=True), "edition"))
        assert "delete_album" not in names and "update_album" in names


class TestUndo:
    def changes(self, edition, **arguments):
        listed = edition.call("list_changes", **arguments)
        assert listed["ok"], listed
        return listed["data"]["rows"]

    def test_a_location_goes_back_and_the_undo_can_be_undone(self, edition):
        confirmed(edition.call, "set_location", paths=P[:2], **TestSetLocation.POINT)
        row, = self.changes(edition)
        assert (row["kind"], row["photos"], row["parts"], row["undoable"]) == ("gps", 2, 1, True)
        assert row["sample_paths"] == P[:2]
        assert row["after"]["gps_latitude"] == HOME[0] and row["before"]["gps_latitude"] is None
        undone = edition.call("undo_change", entry_id=row["entry_id"])
        assert undone["data"] == {"affected": 2, "unavailable": 0, "stays_reviewed": False} and place(P[0]) == (None, None, 0)
        newest, older = self.changes(edition)
        assert (older["entry_id"], older["undoable"], older["reverted"]) == (row["entry_id"], False, True)
        assert edition.call("undo_change", entry_id=newest["entry_id"])["ok"] and place(P[0]) == (*HOME, 1)

    def test_a_rating_and_a_stack_show_their_values_before_and_after(self, edition):
        assert edition.call("set_rating", paths=P[:1], rating=4)["ok"]
        assert edition.call("create_photo_stack", paths=P[:2], cover_path=P[0])["ok"]
        stack, review = self.changes(edition)
        blank = {"star_rating": 0, "is_favorite": 0, "is_rejected": 0, "is_kept": 0}
        assert (review["kind"], review["photos"], review["sample_paths"]) == ("review", 1, P[:1])
        assert (review["before"], review["after"]) == (blank, {**blank, "star_rating": 4})
        assert (stack["kind"], stack["photos"], stack["sample_paths"]) == ("stack", 2, P[:2])
        assert stack["before"] == {}, "the photo was in no stack"
        assert (stack["after"]["cover_path"], stack["after"]["position"]) == (P[0], 0) and stack["after"]["stack_id"]

    def test_the_deleted_cover_of_a_stack_is_not_named(self, edition):
        assert edition.call("create_photo_stack", paths=P[:2], cover_path=P[1])["ok"]
        agent_db("DELETE FROM photos WHERE path = ?", P[1])
        stack, = self.changes(edition)
        assert (stack["sample_paths"], stack["unavailable"], stack["undoable"]) == (P[:1], 1, False)
        assert (stack["after"]["cover_path"], stack["after"]["position"]) == (None, 0)

    def test_a_large_change_names_a_few_photos_and_counts_them_all(self, edition, monkeypatch):
        monkeypatch.setattr("api.agent.tools_organize.SAMPLE_PATHS", 3)
        confirmed(edition.call, "set_location", paths=P, only_missing=False, **TestSetLocation.POINT)
        row, = self.changes(edition)
        assert (row["photos"], len(row["sample_paths"])) == (4, 3)

    def test_a_later_change_of_the_same_photo_refuses_the_whole_undo(self, edition):
        confirmed(edition.call, "set_location", paths=P[:2], **TestSetLocation.POINT)
        entry = self.changes(edition)[0]["entry_id"]
        confirmed(edition.call, "set_location", paths=P[:1], latitude=3.0, longitude=4.0, only_missing=False)
        assert [r["undoable"] for r in self.changes(edition)] == [True, False]
        assert edition.call("undo_change", entry_id=entry)["error"] == "conflict"
        assert place(P[1]) == (*HOME, 1)

    def test_deleted_photos_are_counted_and_left_out_of_the_undo(self, edition):
        confirmed(edition.call, "set_location", paths=P[:2], **TestSetLocation.POINT)
        agent_db("DELETE FROM photos WHERE path = ?", P[1])
        row, = self.changes(edition)
        assert (row["photos"], row["unavailable"], row["sample_paths"], row["undoable"]) == (2, 1, P[:1], True)
        undone = edition.call("undo_change", entry_id=row["entry_id"])
        assert undone["data"] == {"affected": 1, "unavailable": 1, "stays_reviewed": False}
        agent_db("DELETE FROM photos WHERE path = ?", P[0])
        row = self.changes(edition)[-1]
        assert (row["unavailable"], row["sample_paths"], row["undoable"]) == (2, [], False)
        assert (row["before"], row["after"]) == ({}, {})

    def test_an_undone_culling_confirm_says_that_the_group_stays_reviewed(self, edition):
        assert edition.call("set_rating", paths=P[:1], rating=4)["ok"]
        agent_db("UPDATE organization_history SET stays_reviewed = 1")
        row, = self.changes(edition)
        assert row["stays_reviewed"] is True
        assert edition.call("undo_change", entry_id=row["entry_id"])["data"]["stays_reviewed"] is True

    def test_an_unknown_entry_is_not_found_and_the_list_holds_its_limit(self, edition):
        assert edition.call("undo_change", entry_id=999999999)["error"] == "not_found"
        for offset in (60, 120, 180):
            confirmed(edition.call, "set_capture_dates", paths=P[:1], offset_seconds=offset)
        listed = edition.call("list_changes", limit=2)["data"]
        assert (len(listed["rows"]), listed["total"], len(self.changes(edition))) == (2, 3, 3)

    def test_a_large_change_is_undone_part_by_part(self, edition, monkeypatch):
        monkeypatch.setattr("db.organization_history.MAX_PHOTOS", 2)
        confirmed(edition.call, "set_location", paths=P, only_missing=False, **TestSetLocation.POINT)
        rows = self.changes(edition)
        assert sorted((r["part"], r["parts"], r["photos"]) for r in rows) == [(1, 2, 2), (2, 2, 2)]
        for row in rows:
            assert edition.call("undo_change", entry_id=row["entry_id"])["data"]["affected"] == 2
        assert [place(path)[0] for path in P] == [None, None, 1.0, None]

    def test_one_account_never_sees_or_undoes_anothers_change(self, agent_app, photos, monkeypatch):
        from api import config
        env = agent_app("multi")
        monkeypatch.setitem(config._FULL_CONFIG["users"]["alice"], "role", "admin")
        root, alice = (env.token(env.login(user), "edition") for user in ("root", "alice"))
        _, done = confirmed(lambda tool, **kw: env.call(root, tool, kw), "set_location", paths=P[:1], **TestSetLocation.POINT)
        assert done["ok"]
        entry = env.call(root, "list_changes")["data"]["rows"][0]["entry_id"]
        assert env.call(alice, "list_changes")["data"]["rows"] == []
        assert env.call(alice, "undo_change", {"entry_id": entry})["error"] == "not_found"
        assert place(P[0]) == (*HOME, 1)


def test_an_open_tab_is_told_to_refresh_after_a_real_run_only(edition, fake_tab):
    """A dry run changes nothing, so it must not reload the page the user is looking at."""
    tab = fake_tab(edition.env, edition.headers["Authorization"].removeprefix("Bearer "))
    request = {"paths": P[:1], **TestSetLocation.POINT}
    confirm = edition.call("set_location", **request)["data"]["confirm"]
    edition.call("set_location", **request, dry_run=False, confirm=confirm)
    wait_until(lambda: tab.changed)
    assert [(frame["agent_tool"], frame["paths"]) for frame in tab.changed] == [("set_location", P[:1])]
