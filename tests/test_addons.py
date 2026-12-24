"""Add-ons: the manifest on disk, and the token that holds an add-on to its permissions over ``/mcp``.

The auth tests run on ``agent_app`` (the real auth chain), like every other token test.
"""

import json
import os
import sqlite3
from dataclasses import replace
from typing import get_args

import pytest

from api import addons
from api import config as api_config
from api.agent import prompts, tokens
from api.agent.tools_common import DESTRUCTIVE_ANNOTATIONS, TOOL_LEVELS
from api.models.addons import AddonPermission
from tests.conftest import _TEST_DB_FILE, AGENT_DIR, agent_db

MANIFEST = {"id": "sky", "name": "Sky", "version": "1.0", "facet_api": 1, "permissions": ["photos.read"]}
READ_TOOLS = addons.PERMISSION_TOOLS["photos.read"]


@pytest.fixture()
def folder(tmp_path, monkeypatch):
    """An empty add-ons folder with the switch on; ``install(id, **manifest keys)`` writes a manifest."""
    monkeypatch.setattr(addons, "addons_dir", lambda: str(tmp_path))
    monkeypatch.setitem(api_config._FULL_CONFIG, "addons", {"enabled": True})

    def install(directory="sky", raw=None, **keys):
        (tmp_path / directory).mkdir(exist_ok=True)
        raw = raw if raw is not None else json.dumps({**MANIFEST, "id": directory, **keys}).encode()
        (tmp_path / directory / "addon.json").write_bytes(raw)
    install.path = tmp_path
    return install


def _refusal(folder, name="sky"):
    found = addons.read_manifest(name)
    assert isinstance(found, addons.Refused)
    assert addons.get_addon(name) is None
    return found.reason


class TestManifest:
    def test_a_valid_manifest(self, folder):
        folder(permissions=["photos.read", "gps.write", "photos.read"], name=" Sky ")
        addon = addons.get_addon("sky")
        assert addon == addons.Addon("sky", "Sky", "1.0", ("gps.write", "photos.read"))
        assert addon.writes

    @pytest.mark.parametrize("keys,reason", [
        ({"id": "other"}, "folder"), ({"id": "Sky"}, "id must"), ({"id": 3}, "id must"),
        ({"name": ""}, "name"), ({"name": "a\nb"}, "name"), ({"name": "\ud800"}, "name"), ({"name": "x" * 65}, "name"),
        ({"version": 1}, "version"),
        ({"facet_api": 2}, "facet_api"), ({"facet_api": True}, "facet_api"), ({"facet_api": "1"}, "facet_api"),
        ({"permissions": []}, "permissions"), ({"permissions": "photos.read"}, "permissions"),
        ({"permissions": ["photos.read", "photos.delete"]}, "permissions"), ({"permissions": [["photos.read"]]}, "permissions"),
    ])
    def test_a_broken_rule_refuses_the_whole_manifest(self, folder, keys, reason):
        folder(raw=json.dumps({**MANIFEST, **keys}).encode())
        assert reason in _refusal(folder)

    @pytest.mark.parametrize("raw", [
        b"", b"{", b"[]", b"\xff\xfe", b"[" * 60_000, b'{"id": ' + b"9" * 5000 + b"}", b" " * 70_000,
    ], ids=["empty", "cut", "list", "not-utf8", "deep", "long-number", "large"])
    def test_an_unreadable_file_is_refused_never_raised(self, folder, raw):
        folder(raw=raw)
        assert _refusal(folder)
        usable, refused = addons.list_addons()
        assert usable == [] and [item["folder"] for item in refused] == ["sky"]

    def test_the_reasons_are_our_own_words(self, folder, monkeypatch):
        """Never the text of a JSON, decoding or OS error, which can quote the file or name a path."""
        folder("broken", raw=b'{"id": secret}')
        folder("encoding", raw=b'{"id": "\xff"}')
        (folder.path / "directory" / "addon.json").mkdir(parents=True)
        (folder.path / "empty").mkdir()
        folder("locked")
        real_open = open

        def refuse_locked(path, *args, **kwargs):
            if "locked" in str(path):
                raise PermissionError(13, "Permission denied: secret", str(path))
            return real_open(path, *args, **kwargs)
        monkeypatch.setattr(addons, "open", refuse_locked, raising=False)
        assert {item["folder"]: item["reason"] for item in addons.list_addons()[1]} == {
            "broken": "addon.json is not valid JSON", "encoding": "addon.json is not UTF-8 text",
            "directory": "addon.json cannot be read", "empty": "there is no addon.json",
            "locked": "addon.json cannot be read"}

    def test_an_unknown_key_has_no_effect_and_is_named(self, folder):
        folder(start={"argv": ["calc.exe"]})
        assert addons.get_addon("sky").ignored_keys == ("start",)

    @pytest.mark.parametrize("addon_id", ["..", ".", "", "../sky", "sky/../sky", "sky\\", "sky/", "/sky", "C:sky", "sky\0", None, 3])
    def test_only_a_plain_folder_name_is_ever_read(self, folder, monkeypatch, addon_id):
        folder()
        monkeypatch.setattr(addons, "read_manifest", lambda name: pytest.fail(f"read {name!r}"))
        assert addons.get_addon(addon_id) is None

    def test_the_folder_on_disk_must_be_spelled_like_the_id(self, folder, monkeypatch):
        """Windows opens ``Sky`` for ``sky``; the list and the lookup must agree that it is refused."""
        folder("Sky", id="sky")
        usable, refused = addons.list_addons()
        assert usable == [] and refused == [{"folder": "Sky", "reason": "id must equal the name of the folder"}]
        # A case-sensitive disk has no ``sky/addon.json`` anyway, so the lookup must not even try to read one.
        monkeypatch.setattr(addons, "read_manifest", lambda name: pytest.fail(f"read {name!r}"))
        assert addons.get_addon("sky") is None

    def test_a_broken_entry_is_refused_and_does_not_hide_the_other_add_ons(self, folder, tmp_path_factory):
        folder()
        closed = tmp_path_factory.mktemp("closed")
        (closed / "target").mkdir()
        try:
            os.symlink("loop", folder.path / "loop")
            os.symlink(closed / "target", folder.path / "hidden")
        except OSError:
            pytest.skip("this system cannot make a symlink")
        closed.chmod(0)
        # Windows has no folder permission bits: there the link still leads to a folder, without an addon.json.
        unreadable = ("loop",) if os.name == "nt" else ("hidden", "loop")
        try:
            usable, refused = addons.list_addons()
            assert [addon.id for addon in usable] == ["sky"]
            assert [r for r in refused if r["folder"] in unreadable] == [
                {"folder": name, "reason": "addon.json cannot be read"} for name in unreadable]
            assert {r["folder"] for r in refused} <= {"hidden", "loop"}
            assert addons.get_addon("sky") is not None
        finally:
            closed.chmod(0o700)

    def test_listing_a_missing_folder_is_empty(self, folder, monkeypatch):
        monkeypatch.setattr(addons, "addons_dir", lambda: str(folder.path / "none"))
        assert addons.list_addons() == ([], [])

    def test_the_shipped_default_is_off(self):
        from config_resolve import load_defaults
        assert load_defaults()["addons"] == {"enabled": False}

    @pytest.mark.parametrize("block", [None, [], {}, {"enabled": "true"}, {"enabled": 1}])
    def test_only_true_switches_add_ons_on(self, folder, monkeypatch, block):
        folder()
        monkeypatch.setitem(api_config._FULL_CONFIG, "addons", block)
        assert addons.get_addon("sky") is None


def _mint(env, headers, level="readonly", addon_id="sky"):
    return env.mint_client.post("/api/mcp/tokens", headers=headers,
                                json={"name": "add-on", "level": level, "addon_id": addon_id})


def _token(env, level="readonly", user=None, addon_id="sky"):
    created = _mint(env, env.login(user, edition=level == "edition"), level, addon_id)
    assert created.status_code == 200, created.text
    return created.json()["token"]


class TestPermissionTable:
    def test_the_response_model_names_every_permission(self):
        assert set(get_args(AddonPermission)) == addons.PERMISSION_TOOLS.keys()

    def test_every_tool_exists_and_none_is_destructive_or_reaches_the_tab(self, agent_app):
        env = agent_app("legacy")
        granted = frozenset().union(*addons.PERMISSION_TOOLS.values())
        assert granted <= TOOL_LEVELS.keys()
        assert not {name for name in granted if name.startswith("ui_")}
        manager = env.app.state.mcp_server._tool_manager
        assert not [n for n in granted if manager.get_tool(n).annotations == DESTRUCTIVE_ANNOTATIONS]

    def test_a_permission_whose_tools_change_the_library_counts_as_a_write(self, agent_app):
        env = agent_app("legacy")
        manager = env.app.state.mcp_server._tool_manager
        for permission, names in addons.PERMISSION_TOOLS.items():
            writes = any(not manager.get_tool(name).annotations.read_only_hint for name in names)
            assert writes == (permission in addons.WRITE_PERMISSIONS), permission


class TestToken:
    def test_it_sees_and_calls_only_its_tools(self, agent_app, folder, seed_photos_prefix):
        seed_photos_prefix(AGENT_DIR, [{"path": AGENT_DIR + "a.jpg", "filename": "a.jpg", "aggregate": 8.0}])
        folder()
        env = agent_app("legacy")
        token = _token(env)
        assert env.tool_names(token) == READ_TOOLS
        assert env.call(token, "search_photos", {"filters": {"path_prefix": AGENT_DIR}})["data"]["total"] == 1

    def test_every_other_tool_is_refused_before_anything_runs(self, agent_app, folder, monkeypatch):
        """Even at the highest level, with destructive tools on, and whatever arguments are sent."""
        from api.agent.internal_client import InternalClient
        folder(permissions=["photos.read", "gps.write"])
        env = agent_app("legacy", allow_destructive=True, rate_per_min=10_000, write_rate_per_min=10_000)
        token = _token(env, "edition")

        async def upstream(self, grant, tool, **kwargs):
            pytest.fail(f"{tool} was called")
        monkeypatch.setattr(InternalClient, "call", upstream)
        outside = TOOL_LEVELS.keys() - READ_TOOLS - addons.PERMISSION_TOOLS["gps.write"]
        assert len(outside) > 40
        for name in outside:
            answer = env.call(token, name, {"paths": ["/x.jpg"]})
            assert answer["error"] == "forbidden_level" and "permissions" in answer["message"], name

    def test_a_small_tool_profile_does_not_hide_its_tools(self, agent_app, folder):
        folder()
        assert _names(agent_app("legacy", tool_profile="core")) == READ_TOOLS

    def test_it_gets_no_prompts_and_no_resources(self, agent_app, folder, monkeypatch):
        folder()
        # A prompt that needs only a tool the add-on holds: the tool filter alone would offer it.
        spec = next(iter(prompts.PROMPT_SPECS))
        monkeypatch.setattr(prompts, "PROMPT_SPECS", (replace(spec, required=("search_photos",)),))
        env = agent_app("legacy")
        token = _token(env)
        assert env.rpc(token, "prompts/list").json()["result"]["prompts"] == []
        assert env.rpc(token, "resources/list").json()["result"]["resources"] == []
        for uri in ("facet://filters", "facet://scoring-contexts", "facet://persons"):
            assert "error" in env.rpc(token, "resources/read", {"uri": uri}).json()
        assert "error" in env.rpc(token, "prompts/get", {"name": "tag_people", "arguments": {}}).json()

    def test_it_reaches_no_tab(self, agent_app, folder, fake_tab, seed_photos_prefix):
        """Neither a search's automatic show, nor the selection, nor the number of open tabs."""
        seed_photos_prefix(AGENT_DIR, [{"path": AGENT_DIR + "a.jpg", "filename": "a.jpg", "aggregate": 8.0}])
        folder()
        env = agent_app("legacy")
        headers = env.login()
        tab = fake_tab(env, headers["Authorization"].split()[1], route="/compare")
        token = _token(env)
        found = env.call(token, "search_photos", {"filters": {"path_prefix": AGENT_DIR}})
        assert found["ok"]
        assert found["shown_in_tab"] == {"applied": False, "reason": "no_tab"}
        assert env.call(token, "get_photo", {"target": "selection"})["error"] == "no_tab"
        assert not {"tabs", "out_of_reach_tabs"} & env.call(token, "status")["data"].keys()
        assert tab.calls == []

    def test_status_does_not_name_tools_it_can_never_have(self, agent_app, folder):
        folder(permissions=["photos.read", "gps.write"])
        env = agent_app("legacy")
        hidden = env.call(_token(env), "status")["data"]["hidden_tools"]
        assert hidden["count"] == 1 and "disabled" not in hidden  # set_location: the token is read-only
        # The destructive tools are switched off, and no add-on holds one.
        hidden = env.call(_token(env, "edition"), "status")["data"]["hidden_tools"]
        assert hidden["count"] == 0 and "disabled" not in hidden

    def test_removing_the_manifest_or_the_switch_suspends_it(self, agent_app, folder):
        folder()
        env = agent_app("legacy")
        token = _token(env)
        assert env.rpc(token, "tools/list").status_code == 200
        os.remove(folder.path / "sky" / "addon.json")
        assert env.rpc(token, "tools/list").status_code == 401
        folder()
        assert env.rpc(token, "tools/list").status_code == 200
        api_config._FULL_CONFIG["addons"]["enabled"] = False
        assert env.rpc(token, "tools/list").status_code == 401

    def test_the_manifest_narrows_a_token_and_never_widens_it(self, agent_app, folder):
        folder(permissions=["photos.read", "gps.write"])
        env = agent_app("legacy")
        both, headers = _token(env, "edition"), env.login(edition=True)
        folder(permissions=["photos.read"])
        assert env.tool_names(both) == READ_TOOLS
        read_only = _mint(env, headers, "edition").json()
        assert read_only["level"] == "readonly"  # nothing it may do needs more
        folder(permissions=["photos.read", "gps.write"])
        assert env.tool_names(both) == READ_TOOLS | {"set_location"}
        assert env.tool_names(read_only["token"]) == READ_TOOLS

    def test_a_manifest_that_grows_does_not_widen_a_token(self, agent_app, folder):
        folder(permissions=["gps.write"])
        env = agent_app("legacy")
        token = _token(env, "edition")
        folder(permissions=["photos.read", "gps.write"])
        assert env.tool_names(token) == addons.PERMISSION_TOOLS["gps.write"]
        assert env.call(token, "search_photos")["error"] == "forbidden_level"

    def test_it_writes_a_location_only_from_an_edition_session(self, agent_app, folder, seed_photos_prefix):
        path = AGENT_DIR + "gps.jpg"
        seed_photos_prefix(AGENT_DIR, [{"path": path, "filename": "gps.jpg", "aggregate": 8.0}])
        folder(permissions=["gps.write"])
        env = agent_app("legacy")
        place = {"paths": [path], "latitude": 45.0, "longitude": 7.0}
        assert _mint(env, env.login(), "edition").status_code == 403
        assert env.call(_token(env), "set_location", place)["error"] == "forbidden_level"
        token = _token(env, "edition")
        preview = env.call(token, "set_location", place)
        assert preview["ok"], preview
        done = env.call(token, "set_location", {**place, "dry_run": False, "confirm": preview["data"]["confirm"]})
        assert done["data"]["affected"] == 1
        assert agent_db("SELECT gps_latitude, gps_longitude FROM photos WHERE path = ?", path) == [(45.0, 7.0)]
        api_config.VIEWER_CONFIG["edition_password"] = "rotated"
        assert env.call(token, "set_location", place)["error"] == "forbidden_level"

    def test_it_sees_its_owners_photos_only(self, agent_app, folder, seed_photos_prefix):
        seed_photos_prefix(AGENT_DIR, [{"path": AGENT_DIR + "a.jpg", "filename": "a.jpg", "aggregate": 8.0}])
        folder()
        env = agent_app("multi")
        assert env.call(_token(env, user="alice"), "search_photos")["data"]["total"] == 1
        bob = _token(env, user="bob")
        assert env.call(bob, "search_photos")["data"]["total"] == 0
        assert not env.call(bob, "get_photo", {"path": AGENT_DIR + "a.jpg"})["ok"]

    def test_an_assistants_token_is_unchanged(self, agent_app, folder):
        folder()
        env = agent_app("legacy")
        created = env.mint(env.login()).json()
        assert created["addon_id"] is None and created["addon_permissions"] is None
        assert tokens.verify(created["token"]).resolve().allowed_tools is None
        assert "semantic_search" in env.tool_names(created["token"])


class TestSetLocation:
    """What ``set_location`` tells an add-on: ``gps.write`` alone must not read the library."""

    POINT = {"latitude": 45.0, "longitude": 7.0}
    PATHS = [AGENT_DIR + "bare.jpg", AGENT_DIR + "placed.jpg"]

    @pytest.fixture()
    def library(self, seed_photos_prefix):
        agent_db("DELETE FROM saved_places")
        seed_photos_prefix(AGENT_DIR, [
            {"path": self.PATHS[0], "filename": "bare.jpg", "aggregate": 8.0},
            {"path": self.PATHS[1], "filename": "placed.jpg", "aggregate": 8.0,
             "gps_latitude": 12.25, "gps_longitude": 34.5}])
        yield
        agent_db("DELETE FROM saved_places")

    @staticmethod
    def _no_upstream(monkeypatch):
        from api.agent.internal_client import InternalClient

        async def upstream(self, grant, tool, **kwargs):
            pytest.fail(f"{tool} was called")
        monkeypatch.setattr(InternalClient, "call", upstream)

    def test_without_photos_read_a_preview_holds_counts_only(self, agent_app, folder, library):
        folder(permissions=["gps.write"])
        env = agent_app("legacy")
        token = _token(env, "edition")
        request = {"paths": self.PATHS, "only_missing": False, **self.POINT}
        preview = env.call(token, "set_location", request)
        assert preview["data"].keys() == {
            "dry_run", "affected", "would_change", "skipped", "overwritten", "confirm", "confirm_expires_in_s"}
        assert (preview["data"]["would_change"], preview["data"]["overwritten"]) == (2, 1)
        refused = env.call(token, "set_location", {**request, "dry_run": False})
        assert refused["error"] == "confirmation_required"
        done = env.call(token, "set_location", {**request, "dry_run": False, "confirm": preview["data"]["confirm"]})
        assert done["data"] == {"affected": 2, "skipped": 0}
        same = env.call(token, "set_location", request)
        assert same["data"]["note"] == "nothing to change" and "samples" not in same["data"]
        answers = json.dumps([preview, refused, done, same])
        assert not [secret for secret in ("12.25", "34.5", "bare.jpg", "placed.jpg") if secret in answers]

    @pytest.mark.parametrize("scope", [
        {"filters": {}, "expected_count": 1}, {"filters": {"path_prefix": AGENT_DIR}, "expected_count": 2},
        {"filters": {"path_prefix": AGENT_DIR}}, {"target": "selection"}, {"paths": PATHS, "filters": {}},
    ], ids=["wrong-count", "right-count", "no-count", "selection", "both"])
    def test_without_photos_read_only_paths_are_taken(self, agent_app, folder, library, monkeypatch, scope):
        folder(permissions=["gps.write"])
        env = agent_app("legacy")
        token = _token(env, "edition")
        self._no_upstream(monkeypatch)
        answer = env.call(token, "set_location", {**self.POINT, **scope})
        assert answer == {"ok": False, "error": "invalid_input",
                          "message": "This add-on may not read photos: name them by `paths`"}

    def test_a_manifest_that_loses_photos_read_loses_the_samples(self, agent_app, folder, library):
        folder(permissions=["photos.read", "gps.write"])
        env = agent_app("legacy")
        token = _token(env, "edition")
        request = {"filters": {"path_prefix": AGENT_DIR}, "expected_count": 2, "only_missing": False, **self.POINT}
        shown = env.call(token, "set_location", request)
        assert {"path": self.PATHS[1], "old_latitude": 12.25, "old_longitude": 34.5} in shown["data"]["samples"]
        assert env.call(token, "set_location", {**request, "expected_count": 1})["actual_count"] == 2
        folder(permissions=["gps.write"])
        assert env.call(token, "set_location", request)["error"] == "invalid_input"
        assert "samples" not in env.call(token, "set_location", {"paths": self.PATHS, **self.POINT})["data"]

    @pytest.mark.parametrize("permissions", [["gps.write"], ["photos.read", "gps.write"]])
    @pytest.mark.parametrize("name", ["Home", "nope"])
    def test_no_add_on_uses_a_saved_place(self, agent_app, folder, library, monkeypatch, permissions, name):
        folder(permissions=permissions)
        env = agent_app("legacy")
        assert env.client.post("/api/places", headers=env.login(edition=True), json={
            "name": "Home", "latitude": 48.85, "longitude": 2.35}).is_success
        token = _token(env, "edition")
        self._no_upstream(monkeypatch)
        for scope in ({"paths": self.PATHS}, {"paths": self.PATHS, **self.POINT}):
            assert env.call(token, "set_location", {"place": name, **scope}) == {
                "ok": False, "error": "invalid_input",
                "message": "An add-on cannot use saved places: give `latitude` and `longitude`"}

    def test_a_photo_the_owner_cannot_see_answers_like_a_missing_one(self, agent_app, folder, library):
        """bob sees none of alice's photos; the counts must not tell him that one is there."""
        folder(permissions=["gps.write"])
        env = agent_app("multi")
        api_config._FULL_CONFIG["users"]["bob"]["role"] = "admin"
        token = _token(env, "edition", user="bob")
        answers = [env.call(token, "set_location", {"paths": [path], "only_missing": only_missing, **self.POINT})
                   for path in (*self.PATHS, AGENT_DIR + "none.jpg") for only_missing in (True, False)]
        assert answers[0]["data"]["would_change"] == answers[0]["data"]["skipped"] == 0
        assert all(answer == answers[0] for answer in answers)

    def test_status_holds_no_library_data(self, agent_app, folder, library):
        folder(permissions=["gps.write"])
        env = agent_app("legacy")
        data = env.call(_token(env, "edition"), "status")["data"]
        assert data.keys() == {"owner", "level", "token_level", "tool_profile", "hidden_tools", "mcp", "server_version"}
        assert data["hidden_tools"]["count"] == 0

    def test_an_assistant_keeps_filters_samples_and_places(self, agent_app, folder, library):
        folder()
        env = agent_app("legacy")
        headers = env.login(edition=True)
        assert env.client.post("/api/places", headers=headers, json={
            "name": "Home", "latitude": 48.85, "longitude": 2.35}).is_success
        token = env.token(headers, "edition")
        scope = {"filters": {"path_prefix": AGENT_DIR}, "only_missing": False}
        shown = env.call(token, "set_location", {**scope, "expected_count": 2, "place": "home"})
        assert {"path": self.PATHS[1], "old_latitude": 12.25, "old_longitude": 34.5} in shown["data"]["samples"]
        assert env.call(token, "set_location", {**scope, "expected_count": 9, **self.POINT})["actual_count"] == 2
        assert env.call(token, "set_location", {"paths": self.PATHS, "place": "nope"})["saved_places"] == ["Home"]


def _names(env):
    return env.tool_names(_token(env))


class TestRoutes:
    def test_list(self, agent_app, folder):
        folder(start={})
        folder("bad", raw=b"{")
        env = agent_app("legacy")
        body = env.client.get("/api/addons", headers=env.login()).json()
        assert body == {
            "addons": [{"id": "sky", "name": "Sky", "version": "1.0", "permissions": ["photos.read"],
                        "ignored_keys": ["start"]}],
            "refused": [{"folder": "bad", "reason": "addon.json is not valid JSON"}]}
        assert str(folder.path) not in json.dumps(body)

    def test_mint_records_the_add_on_and_the_permissions(self, agent_app, folder):
        folder()
        env = agent_app("legacy")
        headers = env.login()
        created = _mint(env, headers).json()
        listed = env.client.get("/api/mcp/tokens", headers=headers).json()["tokens"][0]
        for row in (created, listed):
            assert (row["addon_id"], row["addon_permissions"]) == ("sky", ["photos.read"])
        with sqlite3.connect(_TEST_DB_FILE.name) as conn:
            assert conn.execute("SELECT addon_permissions FROM mcp_tokens").fetchone()[0] == '["photos.read"]'

    @pytest.mark.parametrize("addon_id,status", [("none", 404), ("bad", 404), ("../sky", 422), ("Sky", 422), ("", 422)])
    def test_mint_needs_a_usable_add_on(self, agent_app, folder, addon_id, status):
        folder()
        folder("bad", raw=b"{")
        env = agent_app("legacy")
        assert _mint(env, env.login(), addon_id=addon_id).status_code == status
        assert agent_db("SELECT COUNT(*) FROM mcp_tokens")[0][0] == 0

    @pytest.mark.parametrize("key", ["addonId", "addon-id", "addon"])
    def test_a_misspelled_add_on_key_mints_nothing(self, agent_app, folder, key):
        folder()
        env = agent_app("legacy")
        answer = env.mint_client.post("/api/mcp/tokens", headers=env.login(edition=True),
                                      json={"name": "add-on", "level": "edition", key: "sky"})
        assert answer.status_code == 422
        assert agent_db("SELECT COUNT(*) FROM mcp_tokens")[0][0] == 0

    def test_switched_off(self, agent_app, folder):
        folder()
        api_config._FULL_CONFIG["addons"]["enabled"] = False
        env = agent_app("legacy")
        headers = env.login()
        assert env.client.get("/api/addons", headers=headers).status_code == 404
        assert _mint(env, headers).status_code == 404

    def test_the_list_sits_behind_the_token_gates(self, agent_app, folder):
        folder()
        env = agent_app("legacy")
        addon = {"Authorization": "Bearer " + _token(env)}
        assistant = {"Authorization": "Bearer " + env.token(env.login())}
        for path in ("/api/addons", "/api/mcp/tokens"):
            assert env.client.get(path).status_code == 401
            assert env.client.get(path, headers=addon).status_code == 403
            assert env.client.get(path, headers=assistant).status_code == 403
        assert env.client.get("/api/persons", headers=addon).status_code == 401  # /mcp only, like an assistant's
        api_config.VIEWER_CONFIG["mcp"]["enabled"] = False
        assert env.client.get("/api/addons", headers=env.login()).status_code == 404

    def test_an_open_install_lists_only_to_the_same_computer(self, agent_app, folder):
        folder()
        env = agent_app("open")
        headers = env.login()
        assert env.client.get("/api/addons", headers=headers).status_code == 403
        assert env.mint_client.get("/api/addons", headers=headers).status_code == 200
