"""People tools over /mcp: list_faces, update_person, create_person, unassign_faces, merge_persons, delete_person.

Real auth chain (``agent_app``), real routes, seeded persons and faces in the shared session database.
"""

from types import SimpleNamespace

import pytest

from api.agent import live_updates
from api.routers import persons
from tests.conftest import AGENT_DIR, agent_db, intercept_internal_call, second_writer_answers

PREFIX = AGENT_DIR + "people/"


@pytest.fixture()
def people(seed_people):
    """Ann with two faces, Bob with one, a hidden Ghost with one, and two faces that belong to nobody."""
    known = {row[0] for row in agent_db("SELECT id FROM persons")}
    ann, bob, ghost = seed_people.person("Ann"), seed_people.person("Bob"), seed_people.person("Ghost", is_hidden=1)
    paths = [seed_people.photo(PREFIX, f"{name}.jpg") for name in "abcd"]
    faces = SimpleNamespace(
        ann=[seed_people.face(paths[0], ann), seed_people.face(paths[1], ann)], bob=seed_people.face(paths[1], bob),
        ghost=seed_people.face(paths[2], ghost), free=[seed_people.face(paths[3]), seed_people.face(paths[3])])
    yield SimpleNamespace(ann=ann, bob=bob, ghost=ghost, faces=faces, paths=paths)
    seed_people.person_ids += [row[0] for row in agent_db("SELECT id FROM persons") if row[0] not in known]


@pytest.fixture()
def edition(agent_app):
    env = agent_app("legacy", allow_destructive=True)
    token = env.token(env.login(edition=True), "edition")
    return lambda tool, **arguments: env.call(token, tool, arguments)


@pytest.fixture()
def cautious(agent_app):
    """An edition key on an install that does not allow destructive tools (the default)."""
    env = agent_app("legacy")
    token = env.token(env.login(edition=True), "edition")
    call = lambda tool, **arguments: env.call(token, tool, arguments)  # noqa: E731
    call.names = env.tool_names(token)
    return call


def person(person_id):
    rows = agent_db("SELECT name, face_count, COALESCE(is_hidden, 0) FROM persons WHERE id = ?", person_id)
    return rows[0] if rows else None


def owner(face_id):
    return agent_db("SELECT person_id FROM faces WHERE id = ?", face_id)[0][0]


class TestListFaces:
    def test_a_photos_faces_name_their_person_and_the_free_ones_nobody(self, edition, people):
        rows = edition("list_faces", path=people.paths[1])["data"]["rows"]
        assert {(r["face_id"], r["person_id"], r["person_name"]) for r in rows} == {
            (people.faces.ann[1], people.ann, "Ann"), (people.faces.bob, people.bob, "Bob")}
        assert all(set(r) == {"face_id", "person_id", "person_name", "box"} for r in rows)
        free = edition("list_faces", path=people.paths[3])["data"]["rows"]
        assert [(r["face_id"], r["person_id"]) for r in free] == [(face, None) for face in people.faces.free]

    def test_a_persons_faces_come_with_their_photo(self, edition, people):
        found = edition("list_faces", person_id=people.ann)["data"]
        assert found["person"] == {"id": people.ann, "name": "Ann", "face_count": 2, "hidden": False}
        assert {(r["face_id"], r["photo_path"]) for r in found["rows"]} == set(zip(people.faces.ann, people.paths))

    @pytest.mark.parametrize("arguments", [{}, {"path": "/x.jpg", "person_id": 1}])
    def test_it_takes_exactly_one_of_the_two(self, edition, arguments):
        assert edition("list_faces", **arguments)["error"] == "invalid_input"

    def test_an_unknown_photo_or_person_is_not_found(self, edition, people):
        assert edition("list_faces", path=PREFIX + "none.jpg")["error"] == "not_found"
        assert edition("list_faces", person_id=999999999)["error"] == "not_found"

    def test_a_search_reads_a_persons_id_however_it_is_written(self, edition, people):
        for given in (people.ann, float(people.ann), str(people.ann)):
            found = edition("search_photos", filters={"person": given}, show=False)["data"]
            assert found["total"] == 2, given
        either = {"person": f"{people.bob},{people.ghost}", "person_match": "any"}
        assert edition("search_photos", filters=either, show=False)["data"]["total"] == 2

    def test_a_user_reads_only_the_photos_of_their_directories(self, agent_app, people):
        env = agent_app("multi")
        assert env.call(env.token(env.login("alice")), "list_faces", {"path": people.paths[0]})["ok"]
        assert env.call(env.token(env.login("bob")), "list_faces", {"path": people.paths[0]})["error"] == "not_found"


class TestListPersonsHidden:
    def test_hidden_people_are_listed_only_on_request(self, edition, people):
        def found(**arguments):
            return [p["id"] for p in edition("list_persons", query="Ghost", **arguments)["data"]["rows"]]
        assert found() == []
        assert found(include_hidden=True) == [people.ghost]


class TestUpdatePerson:
    def test_a_rename_returns_the_previous_name_and_the_namesakes(self, edition, people):
        done = edition("update_person", person_id=people.ann, name=" Bob ")
        assert done["ok"], done
        assert done["data"]["previous"]["name"] == "Ann" and done["data"]["name"] == "Bob"
        assert done["data"]["affected"] == 2, "the faces that now carry the new name"
        assert [p["id"] for p in done["data"]["same_name_persons"]] == [people.bob]
        assert person(people.ann)[0] == "Bob"

    def test_an_empty_name_clears_it(self, edition, people):
        assert edition("update_person", person_id=people.ann, name="")["data"]["name"] is None
        assert not person(people.ann)[0]

    def test_it_hides_and_shows_again(self, edition, people):
        assert edition("update_person", person_id=people.ann, hidden=True)["data"]["hidden"] is True
        assert person(people.ann)[2] == 1
        shown = edition("update_person", person_id=people.ann, hidden=False)
        assert shown["data"]["previous"]["hidden"] is True and person(people.ann)[2] == 0

    def test_nothing_to_change_and_an_unknown_person_are_refused(self, edition, people):
        assert edition("update_person", person_id=people.ann)["error"] == "invalid_input"
        assert edition("update_person", person_id=999999999, name="x")["error"] == "not_found"

    def test_a_failure_after_the_rename_reports_what_was_done(self, edition, people, monkeypatch):
        intercept_internal_call(monkeypatch, lambda tool, kw: (
            {"ok": False, "error": "library_busy", "message": "busy"} if tool == "hide_person" else None))
        result = edition("update_person", person_id=people.ann, name="Anna", hidden=True)
        assert (result["error"], result["done"]["name"]) == ("library_busy", "Anna")
        assert person(people.ann) == ("Anna", 2, 0)


class TestCreatePerson:
    def test_free_faces_become_a_named_person(self, edition, people):
        made = edition("create_person", name="Bob", face_ids=people.faces.free)
        assert made["ok"], made
        assert made["data"]["face_count"] == made["data"]["affected"] == 2
        assert [p["id"] for p in made["data"]["same_name_persons"]] == [people.bob]
        assert [owner(face) for face in people.faces.free] == [made["data"]["id"]] * 2

    def test_a_face_that_has_a_person_refuses_the_whole_call(self, edition, people):
        before = agent_db("SELECT COUNT(*) FROM persons")
        assert edition("create_person", name="New", face_ids=[people.faces.free[0], people.faces.bob])["error"] == "conflict"
        assert agent_db("SELECT COUNT(*) FROM persons") == before
        assert owner(people.faces.free[0]) is None and owner(people.faces.bob) == people.bob

    def test_it_needs_a_name_and_a_face_and_holds_the_cap(self, edition, people):
        assert edition("create_person", name="", face_ids=people.faces.free)["error"] == "invalid_input"
        for face_ids in ([], [0], [2 ** 63]):
            assert edition("create_person", name="New", face_ids=face_ids)["error"] == "invalid_input"
        assert edition("delete_person", person_id=2 ** 63)["error"] == "invalid_input"
        assert edition("create_person", name="New", face_ids=list(range(1, 52)))["error"] == "too_large"


class TestUnassignFaces:
    def test_each_face_answers_and_the_last_one_of_a_person_stays(self, cautious, people):
        done = cautious("unassign_faces", face_ids=[people.faces.ann[0], people.faces.free[0], people.faces.bob, 999999999])
        assert done["ok"], done
        assert [r["outcome"] for r in done["data"]["results"]] == ["unassigned", "already", "last_face", "not_found"]
        assert done["data"]["affected"] == 1 and done["data"]["deleted_persons"] == []
        assert [r["person_name"] for r in done["data"]["results"]] == ["Ann", None, "Bob", None]
        assert owner(people.faces.ann[0]) is None and owner(people.faces.bob) == people.bob
        assert person(people.ann)[1] == 1 and person(people.bob) == ("Bob", 1, 0)

    def test_deleting_a_person_with_their_last_face_needs_the_destructive_setting(self, cautious, people):
        refused = cautious("unassign_faces", face_ids=[people.faces.bob], allow_delete_person=True)
        assert refused["error"] == "feature_disabled"
        assert owner(people.faces.bob) == people.bob

    def test_with_the_setting_and_the_flag_the_person_goes_with_the_face(self, edition, people):
        done = edition("unassign_faces", face_ids=[people.faces.bob], allow_delete_person=True)
        assert done["data"]["deleted_persons"] == [{"person_id": people.bob, "person_name": "Bob"}]
        assert person(people.bob) is None and owner(people.faces.bob) is None

    def test_a_person_keeps_the_last_of_their_faces_named_in_one_call(self, cautious, people):
        first, last = people.faces.ann
        done = cautious("unassign_faces", face_ids=[first, first, last])["data"]
        assert [(r["face_id"], r["outcome"]) for r in done["results"]] == [(first, "unassigned"), (last, "last_face")]
        assert owner(first) is None and owner(last) == people.ann and person(people.ann) == ("Ann", 1, 0)

    def test_every_face_of_a_person_in_one_call_deletes_them_once(self, edition, people):
        done = edition("unassign_faces", face_ids=people.faces.ann, allow_delete_person=True)["data"]
        assert (done["affected"], done["deleted_persons"]) == (2, [{"person_id": people.ann, "person_name": "Ann"}])
        assert person(people.ann) is None

    def test_a_failure_leaves_every_face_where_it_was(self, edition, people):
        agent_db(f"CREATE TRIGGER fail_unassign BEFORE UPDATE OF person_id ON faces WHEN OLD.id = {people.faces.bob} "
                 "BEGIN SELECT RAISE(ABORT, 'injected'); END")
        try:
            result = edition("unassign_faces", face_ids=[people.faces.ann[0], people.faces.bob], allow_delete_person=True)
        finally:
            agent_db("DROP TRIGGER fail_unassign")
        assert not result["ok"] and "injected" not in str(result)
        assert owner(people.faces.ann[0]) == people.ann and person(people.ann) == ("Ann", 2, 0)

    def test_more_than_the_cap_is_too_large(self, edition, people):
        assert edition("unassign_faces", face_ids=list(range(1, 52)))["error"] == "too_large"


class TestMergeAndDelete:
    def test_they_are_not_offered_without_the_destructive_setting(self, cautious, people):
        assert not {"merge_persons", "delete_person"} & cautious.names
        assert cautious("delete_person", person_id=people.ann)["error"] == "feature_disabled"

    def test_a_merge_previews_then_moves_the_faces(self, edition, people):
        request = {"source_id": people.bob, "target_id": people.ann}
        preview = edition("merge_persons", **request)["data"]
        assert (preview["faces_after"], preview["affected"]) == (3, 0) and "\"Bob\" is lost" in preview["warning"]
        assert person(people.bob) is not None
        done = edition("merge_persons", **request, dry_run=False, confirm=preview["confirm"])
        assert done["data"] == {"affected": 1, "person_id": people.ann, "name": "Ann", "face_count": 3,
                                "deleted_person": {"id": people.bob, "name": "Bob", "face_count": 1, "hidden": False}}
        assert person(people.bob) is None and person(people.ann)[1] == 3 and owner(people.faces.bob) == people.ann

    def test_a_merge_warns_about_the_lost_name_and_the_hidden_target(self, edition, people):
        warning = edition("merge_persons", source_id=people.bob, target_id=people.ghost)["data"]["warning"]
        assert "\"Bob\" is lost" in warning and "will be hidden" in warning
        edition("update_person", person_id=people.bob, name="")
        warning = edition("merge_persons", source_id=people.bob, target_id=people.ghost)["data"]["warning"]
        assert "is lost" not in warning and "will be hidden" in warning

    def test_an_unnamed_target_takes_the_name(self, edition, people):
        edition("update_person", person_id=people.ann, name="")
        request = {"source_id": people.bob, "target_id": people.ann}
        preview = edition("merge_persons", **request)["data"]
        assert "warning" not in preview
        done = edition("merge_persons", **request, dry_run=False, confirm=preview["confirm"])
        assert done["data"]["name"] == person(people.ann)[0] == "Bob"

    def test_a_merge_answers_the_name_the_server_kept(self, edition, people):
        agent_db("UPDATE persons SET name = ' ' WHERE id = ?", people.ann)
        request = {"source_id": people.bob, "target_id": people.ann}
        confirm = edition("merge_persons", **request)["data"]["confirm"]
        done = edition("merge_persons", **request, dry_run=False, confirm=confirm)
        assert done["data"]["name"] == person(people.ann)[0] == "Bob"

    def test_a_merge_with_oneself_or_an_unknown_person_is_refused(self, edition, people):
        assert edition("merge_persons", source_id=people.ann, target_id=people.ann)["error"] == "invalid_input"
        assert edition("merge_persons", source_id=people.ann, target_id=999999999)["error"] == "not_found"

    def test_a_delete_previews_then_frees_the_faces(self, edition, people):
        preview = edition("delete_person", person_id=people.ghost)["data"]
        assert preview["person"] == {"id": people.ghost, "name": "Ghost", "face_count": 1, "hidden": True}
        assert edition("delete_person", person_id=people.ghost, dry_run=False)["error"] == "confirmation_required"
        done = edition("delete_person", person_id=people.ghost, dry_run=False, confirm=preview["confirm"])
        assert done["data"]["affected"] == 1
        assert person(people.ghost) is None and owner(people.faces.ghost) is None

    @pytest.mark.parametrize("tool", ["merge_persons", "delete_person"])
    def test_a_person_changed_since_the_preview_voids_the_confirm(self, edition, people, tool):
        request = ({"source_id": people.bob, "target_id": people.ann} if tool == "merge_persons"
                   else {"person_id": people.ann})
        confirm = edition(tool, **request)["data"]["confirm"]
        edition("update_person", person_id=people.ann, name="Anna")
        refused = edition(tool, **request, dry_run=False, confirm=confirm)
        assert refused["error"] == "confirmation_required"
        assert person(people.ann) == ("Anna", 2, 0) and person(people.bob) is not None

    @pytest.mark.parametrize("tool, changed", [("merge_persons", "source"), ("merge_persons", "target"), ("delete_person", "person")])
    def test_a_swapped_face_voids_the_confirm_though_the_count_is_the_same(self, edition, people, tool, changed):
        request = {"merge_persons": {"source": {"source_id": people.ann, "target_id": people.bob},
                                     "target": {"source_id": people.bob, "target_id": people.ann}},
                   "delete_person": {"person": {"person_id": people.ann}}}[tool][changed]
        confirm = edition(tool, **request)["data"]["confirm"]
        agent_db("UPDATE faces SET person_id = NULL WHERE id = (SELECT MIN(id) FROM faces WHERE person_id = ?)", people.ann)
        agent_db("UPDATE faces SET person_id = ? WHERE id = ?", people.ann, people.faces.free[0])
        refused = edition(tool, **request, dry_run=False, confirm=confirm)
        assert refused["error"] == "confirmation_required"
        assert person(people.ann) == ("Ann", 2, 0) and person(people.bob) is not None

    @pytest.mark.parametrize("tool, changed", [("merge_persons", "source"), ("merge_persons", "target"), ("delete_person", "person")])
    @pytest.mark.parametrize("change", ["name", "hidden", "faces"])
    def test_a_person_changed_during_the_write_stops_it(self, edition, people, monkeypatch, tool, changed, change):
        request = {"source": {"source_id": people.ann, "target_id": people.bob},
                   "target": {"source_id": people.bob, "target_id": people.ann},
                   "person": {"person_id": people.ann}}[changed]
        confirm = edition(tool, **request)["data"]["confirm"]

        def change_first(route, kwargs):
            if route != tool:
                return
            if change == "faces":
                agent_db("UPDATE faces SET person_id = NULL WHERE id = ?", people.faces.ann[0])
                agent_db("UPDATE faces SET person_id = ? WHERE id = ?", people.ann, people.faces.free[0])
            else:
                agent_db(f"UPDATE persons SET {'name' if change == 'name' else 'is_hidden'} = 1 WHERE id = ?", people.ann)

        intercept_internal_call(monkeypatch, change_first)
        assert edition(tool, **request, dry_run=False, confirm=confirm)["error"] == "confirmation_required"
        assert person(people.ann) is not None and person(people.bob) == ("Bob", 1, 0)
        assert owner(people.faces.ann[1]) == people.ann and owner(people.faces.bob) == people.bob

    @pytest.mark.parametrize("tool, checks", [("merge_persons", 2), ("delete_person", 1)])
    def test_nothing_can_be_written_between_the_check_and_the_write(self, edition, people, monkeypatch, tool, checks):
        request = ({"source_id": people.bob, "target_id": people.ann} if tool == "merge_persons"
                   else {"person_id": people.bob})
        confirm = edition(tool, **request)["data"]["confirm"]
        answers = second_writer_answers(monkeypatch, persons, "_assert_person_unchanged")
        assert edition(tool, **request, dry_run=False, confirm=confirm)["ok"]
        assert answers == ["database is locked"] * checks


class TestLiveUpdates:
    @pytest.mark.parametrize("tool, body, answer", [
        ("rename_person", {"name": "x"}, {"success": True, "same_name_persons": []}),
        ("hide_person", None, {"success": True}),
        ("unhide_person", None, {"success": True}),
        ("unassign_faces", {"face_ids": [1], "refuse_last_face": True}, {"affected": 1, "results": [], "deleted_persons": []}),
        ("merge_persons", {"source_id": 1, "target_id": 2}, {"success": True, "new_count": 3}),
        ("delete_person", None, {"success": True}),
        ("create_person", {"name": "x", "face_ids": [1], "only_unassigned": True}, {"id": 1, "name": "x", "face_count": 1}),
    ])
    def test_a_change_of_people_reloads_the_open_tab(self, tool, body, answer):
        """No request names a photo, so the tab must read its page again instead of patching rows."""
        assert live_updates.frame_for(tool, body, answer)["paths"] is None
