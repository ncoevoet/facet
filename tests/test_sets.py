"""``GET /api/sets``, ``GET /api/sets/frames`` and the tools over them: every set and every frame is read once."""

import contextlib
import os
import sqlite3

import pytest

from tests.conftest import AGENT_DIR

PREFIX = AGENT_DIR + "sets/"


@pytest.fixture()
def library():
    """A second connection to the database the app reads, for what a detection run or a deletion changes."""
    with contextlib.closing(sqlite3.connect(os.environ["DB_PATH"])) as conn:
        yield conn


def _set(kind, group_id, names, folder="", offsets=None):
    return [{"path": f"{PREFIX}{folder}{name}", "filename": name, "sequence_kind": kind, "sequence_group_id": group_id,
             "date_taken": f"2026:05:01 10:00:{i:02d}" if i < 60 else f"2026:05:01 10:{i // 60:02d}:{i % 60:02d}",
             "sequence_ev_offset": offsets[i] if offsets else None}
            for i, name in enumerate(names)]


def _renumber(conn):
    """What a detection run does to sets that did not change."""
    conn.execute("UPDATE photos SET sequence_group_id = 100000 - sequence_group_id WHERE path LIKE ?", (PREFIX + "%",))
    conn.commit()


@pytest.fixture()
def env(agent_app):
    return agent_app("legacy", rate_per_min=10_000)


@pytest.fixture()
def call(env):
    token = env.token(env.login())
    return lambda tool, **arguments: env.call(token, tool, arguments)


def _rows(answer):
    assert answer["ok"] is True, answer
    return answer["data"]["rows"]


class TestListSets:
    def test_300_sets_are_read_once_each_while_detection_renumbers_them(self, call, library, seed_photos_prefix):
        for number in range(300):
            kind = ("bracket", "panorama", "hdr_panorama")[number % 3]
            seed_photos_prefix(PREFIX, _set(kind, 1 + number // 3, [f"{number:03d}-{i}.jpg" for i in range(3)],
                                            offsets=(0.0, -2.0, 2.0) if kind == "bracket" else None))
        seen, cursor, pages = [], "", 0
        while cursor is not None:
            answer = call("list_sets", path_prefix=PREFIX, cursor=cursor, limit=200)
            assert "truncated" not in answer
            seen += _rows(answer)
            assert answer["data"]["total"] == 300
            cursor, pages = answer["data"]["next_cursor"], pages + 1
            assert answer["data"]["has_more"] is (cursor is not None)
            _renumber(library)
        assert pages > 2
        assert [os.path.basename(row["lead_path"])[:3] for row in seen] == [f"{number:03d}" for number in range(300)]
        assert {row["frame_count"] for row in seen} == {3}

    def test_a_page_over_the_size_cap_is_asked_again_smaller(self, agent_app, seed_photos_prefix):
        long = "x" * 200
        for number in range(1, 41):
            seed_photos_prefix(PREFIX, _set("panorama", number, [f"{number:02d}-{long}-{i}.jpg" for i in range(2)]))
        env = agent_app("legacy", rate_per_min=10_000, max_bytes=4096)
        token = env.token(env.login())
        seen, cursor = [], ""
        while cursor is not None:
            answer = env.call(token, "list_sets", {"path_prefix": PREFIX, "cursor": cursor})
            assert "truncated" not in answer
            assert len(_rows(answer)) < 40
            seen += _rows(answer)
            cursor = answer["data"]["next_cursor"]
        assert len({row["lead_path"] for row in seen}) == len(seen) == 40

    def test_a_row_over_the_size_cap_is_an_error_and_not_an_empty_page(self, agent_app, seed_photos_prefix):
        seed_photos_prefix(PREFIX, _set("panorama", 1, ["x" * 4000 + f"{i}.jpg" for i in range(2)]))
        env = agent_app("legacy", max_bytes=4096)
        assert env.call(env.token(env.login()), "list_sets", {"path_prefix": PREFIX})["error"] == "too_large"

    def test_a_bracket_and_a_panorama_with_the_same_number_stay_apart(self, call, seed_photos_prefix):
        seed_photos_prefix(PREFIX, _set("bracket", 1, ["b0.jpg", "b1.jpg", "b2.jpg"], offsets=(-2.0, 0.0, 2.0)))
        seed_photos_prefix(PREFIX, _set("panorama", 1, [f"p{i}.jpg" for i in range(5)]))
        assert _rows(call("list_sets", path_prefix=PREFIX)) == [
            {"kind": "bracket", "lead_path": PREFIX + "b1.jpg", "frame_count": 3, "photos_made": []},
            {"kind": "panorama", "lead_path": PREFIX + "p2.jpg", "frame_count": 5, "photos_made": []}]
        assert call("list_sets", path_prefix=PREFIX, limit=1)["data"]["total"] == 2
        assert [row["kind"] for row in _rows(call("list_sets", path_prefix=PREFIX, kind="panorama"))] == ["panorama"]
        assert len(_rows(call("get_set", path=PREFIX + "b0.jpg"))) == 3
        assert len(_rows(call("get_set", path=PREFIX + "p0.jpg"))) == 5

    def test_the_lead_of_a_panorama_is_the_frame_facet_marked(self, call, library, seed_photos_prefix):
        rows = _set("panorama", 1, [f"p{i}.jpg" for i in range(6)])
        rows[3]["is_sequence_lead"] = 1
        seed_photos_prefix(PREFIX, rows)
        library.executemany("INSERT INTO photo_file_state (photo_path, state) VALUES (?, 'trashed')",
                            [(PREFIX + "p0.jpg",), (PREFIX + "p1.jpg",)])
        library.commit()
        # The middle of the four frames left is p4.
        assert _rows(call("list_sets", path_prefix=PREFIX))[0]["lead_path"] == PREFIX + "p3.jpg"

    def test_a_set_names_the_photos_made_from_it(self, call, library, seed_photos_prefix):
        seed_photos_prefix(PREFIX, _set("panorama", 1, ["p0.jpg", "p1.jpg"]) + _set("bracket", 1, ["b0.jpg", "b1.jpg"]))
        seed_photos_prefix(PREFIX, _set(None, None, ["pano.jpg", "gone.jpg", "one.jpg"]))
        links = [("pano.jpg", "p0.jpg"), ("pano.jpg", "p1.jpg"), ("gone.jpg", "p0.jpg"), ("gone.jpg", "p1.jpg"),
                 ("unscanned.jpg", "p0.jpg"), ("unscanned.jpg", "p1.jpg"), ("one.jpg", "p0.jpg")]
        library.executemany("INSERT INTO photo_made_from (photo_path, source_path) VALUES (?, ?)",
                            [(PREFIX + made, PREFIX + source) for made, source in links])
        library.execute("INSERT INTO photo_file_state (photo_path, state) VALUES (?, 'trashed')", (PREFIX + "gone.jpg",))
        library.commit()
        try:
            assert {row["kind"]: row["photos_made"] for row in _rows(call("list_sets", path_prefix=PREFIX))} == {
                "panorama": [PREFIX + "pano.jpg"], "bracket": []}
        finally:
            library.execute("DELETE FROM photo_made_from WHERE photo_path LIKE ?", (PREFIX + "%",))
            library.commit()

    @pytest.mark.parametrize("sources", [range(2), range(5)], ids=["from the frames left", "from all of them"])
    def test_frames_that_are_gone_do_not_make_a_merged_set_count_as_unmerged(self, call, library, seed_photos_prefix, sources):
        seed_photos_prefix(PREFIX, _set("panorama", 1, [f"p{i}.jpg" for i in range(5)]))
        seed_photos_prefix(PREFIX, _set(None, None, ["pano.jpg"]))
        library.executemany("INSERT INTO photo_made_from (photo_path, source_path) VALUES (?, ?)",
                            [(PREFIX + "pano.jpg", f"{PREFIX}p{i}.jpg") for i in sources])
        library.executemany("INSERT INTO photo_file_state (photo_path, state) VALUES (?, 'trashed')",
                            [(f"{PREFIX}p{i}.jpg",) for i in range(2, 5)])
        library.commit()
        try:
            row, = _rows(call("list_sets", path_prefix=PREFIX))
            assert (row["frame_count"], row["photos_made"]) == (2, [PREFIX + "pano.jpg"])
        finally:
            library.execute("DELETE FROM photo_made_from WHERE photo_path LIKE ?", (PREFIX + "%",))
            library.commit()

    def test_a_photo_does_not_count_for_a_set_that_shares_only_some_of_its_frames(self, call, library, seed_photos_prefix):
        """Detection runs again: the bracket became part of a panorama, and a panorama was cut in three brackets."""
        seed_photos_prefix(PREFIX, _set("hdr_panorama", 1, [f"h{i}.jpg" for i in range(9)]))
        for number in range(3):
            seed_photos_prefix(PREFIX, _set("bracket", number + 1, [f"b{number}{i}.jpg" for i in range(3)]))
        seed_photos_prefix(PREFIX, _set("panorama", 1, [f"p{i}.jpg" for i in range(5)]))
        seed_photos_prefix(PREFIX, _set(None, None, ["h_hdr.jpg", "b_pano.jpg", "p_pano.jpg"]))
        links = [("h_hdr.jpg", f"h{i}.jpg") for i in range(3)]
        links += [("b_pano.jpg", f"b{number}{i}.jpg") for number in range(3) for i in range(3)]
        links += [("p_pano.jpg", f"p{i}.jpg") for i in range(3)]  # the panorama grew from three to five frames
        library.executemany("INSERT INTO photo_made_from (photo_path, source_path) VALUES (?, ?)",
                            [(PREFIX + made, PREFIX + source) for made, source in links])
        library.commit()
        try:
            made = [(row["kind"], row["photos_made"]) for row in _rows(call("list_sets", path_prefix=PREFIX))]
            assert sorted(made) == [("bracket", []), ("bracket", []), ("bracket", []), ("hdr_panorama", []),
                                    ("panorama", [PREFIX + "p_pano.jpg"])]
        finally:
            library.execute("DELETE FROM photo_made_from WHERE photo_path LIKE ?", (PREFIX + "%",))
            library.commit()

    def test_a_row_with_half_a_set_is_no_set(self, call, seed_photos_prefix):
        rows = _set("panorama", None, ["a.jpg", "b.jpg"]) + _set(None, 4, ["c.jpg", "d.jpg"])
        seed_photos_prefix(PREFIX, rows)
        assert _rows(call("list_sets", path_prefix=PREFIX)) == []
        for name in ("a.jpg", "c.jpg"):
            assert call("get_set", path=PREFIX + name)["data"]["kind"] is None

    def test_a_detection_that_ends_between_two_reads_changes_nothing(self, call, monkeypatch, seed_photos_prefix):
        from api.routers import sets
        seed_photos_prefix(PREFIX, _set("panorama", 1, ["a0.jpg", "a1.jpg"]) + _set("panorama", 2, ["b0.jpg", "b1.jpg"]))
        frames_of = sets._set_frames

        def after_a_detection(*args):
            with contextlib.closing(sqlite3.connect(os.environ["DB_PATH"])) as conn:
                _renumber(conn)
            return frames_of(*args)
        monkeypatch.setattr(sets, "_set_frames", after_a_detection)
        assert [os.path.basename(row["lead_path"]) for row in _rows(call("list_sets", path_prefix=PREFIX))] == [
            "a1.jpg", "b1.jpg"]

    def test_a_folder_picks_sets_and_never_cuts_one(self, call, seed_photos_prefix):
        seed_photos_prefix(PREFIX, _set("panorama", 1, ["1/a.jpg", "1/b.jpg", "2/c.jpg"]))
        seed_photos_prefix(PREFIX, _set("panorama", 2, ["3/a.jpg", "3/b.jpg"]))
        assert [row["frame_count"] for row in _rows(call("list_sets", path_prefix=PREFIX + "2"))] == [3]

    def test_a_kind_that_does_not_exist_is_refused(self, call):
        assert call("list_sets", kind="burst")["error"] == "invalid_input"


class TestGetSet:
    def test_500_frames_are_read_once_each_while_detection_renumbers_them(self, call, library, seed_photos_prefix):
        names = [f"{i:03d}.jpg" for i in range(500)]
        seed_photos_prefix(PREFIX, _set("panorama", 7, names))
        seen = []
        while True:
            answer = call("get_set", path=PREFIX + "250.jpg", offset=len(seen), limit=200)
            seen += _rows(answer)
            assert answer["data"]["kind"] == "panorama" and answer["data"]["total"] == 500
            _renumber(library)
            if not answer["data"]["has_more"]:
                break
        assert [os.path.basename(row["path"]) for row in seen] == names

    def test_a_full_last_page_says_that_it_is_the_last(self, call, seed_photos_prefix):
        seed_photos_prefix(PREFIX, _set("panorama", 1, [f"{i}.jpg" for i in range(4)]))
        assert [call("get_set", path=PREFIX + "0.jpg", offset=offset, limit=2)["data"]["has_more"]
                for offset in (0, 2)] == [True, False]

    def test_a_frame_carries_its_exposure_in_capture_order(self, call, seed_photos_prefix):
        rows = _set("bracket", 1, ["z.jpg", "a.cr3"], offsets=(0.0, -2.0))
        rows[1] |= {"f_stop": 8.0, "shutter_speed": "0.0125", "iso": 200}
        seed_photos_prefix(PREFIX, rows)
        assert _rows(call("get_set", path=PREFIX + "a.cr3")) == [
            {"path": PREFIX + "z.jpg", "date_taken": "2026:05:01 10:00:00", "ev_offset": 0.0, "f_stop": None,
             "shutter_speed": None, "iso": None},
            {"path": PREFIX + "a.cr3", "date_taken": "2026:05:01 10:00:01", "ev_offset": -2.0, "f_stop": 8.0,
             "shutter_speed": "0.0125", "iso": 200}]

    def test_a_photo_in_no_set_has_no_frames(self, call, seed_photos_prefix):
        seed_photos_prefix(PREFIX, [{"path": PREFIX + "alone.jpg", "filename": "alone.jpg", "burst_group_id": 3}])
        assert call("get_set", path=PREFIX + "alone.jpg")["data"] == {
            "kind": None, "rows": [], "total": 0, "offset": 0, "has_more": False}

    def test_an_unknown_photo_is_not_found(self, call):
        assert call("get_set", path=PREFIX + "nowhere.jpg")["error"] == "not_found"


class TestWhatIsLeftOut:
    def test_a_photo_that_is_gone_is_not_a_frame(self, call, library, seed_photos_prefix):
        seed_photos_prefix(PREFIX, _set("bracket", 1, ["0.jpg", "1.jpg", "2.jpg"], offsets=(0.0, -1.0, 2.0)))
        seed_photos_prefix(PREFIX, _set("panorama", 1, ["p0.jpg", "p1.jpg"]))
        library.executemany("INSERT INTO photo_file_state (photo_path, state) VALUES (?, 'trashed')",
                            [(PREFIX + "0.jpg",), (PREFIX + "p0.jpg",)])
        library.commit()
        # The bracket keeps two frames, its lead is now the nearest to 0 EV; a panorama of one frame is no set.
        answer = call("list_sets", path_prefix=PREFIX)
        assert _rows(answer) == [{
            "kind": "bracket", "lead_path": PREFIX + "1.jpg", "frame_count": 2, "photos_made": []}]
        assert answer["data"]["total"] == 1
        assert [os.path.basename(row["path"]) for row in _rows(call("get_set", path=PREFIX + "2.jpg"))] == [
            "1.jpg", "2.jpg"]
        assert call("get_set", path=PREFIX + "0.jpg")["error"] == "not_found"

    def test_an_account_sees_the_frames_in_its_own_folders(self, agent_app, seed_photos_prefix):
        other = "/agent-bob-only/"
        rows = _set("panorama", 1, ["0.jpg", "1.jpg", "2.jpg"])
        rows[2]["path"] = other + "2.jpg"
        seed_photos_prefix(PREFIX, rows[:2])
        seed_photos_prefix(other, rows[2:])
        env = agent_app("multi")
        alice, bob = (env.token(env.login(user)) for user in ("alice", "bob"))
        assert [row["frame_count"] for row in _rows(env.call(alice, "list_sets"))] == [2]
        assert len(_rows(env.call(alice, "get_set", {"path": PREFIX + "0.jpg"}))) == 2
        assert env.call(bob, "list_sets")["data"] == {"rows": [], "total": 0, "next_cursor": None, "has_more": False}
        assert env.call(bob, "get_set", {"path": PREFIX + "0.jpg"})["error"] == "not_found"

    def test_nobody_reads_sets_without_an_account(self, env):
        for path in ("/api/sets", "/api/sets/frames?path=/x.jpg"):
            assert env.client.get(path).status_code in (401, 403)
