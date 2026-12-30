"""Add-ons: the manifest on disk, and the token that holds an add-on to its permissions over ``/mcp``.

The auth tests run on ``agent_app`` (the real auth chain), like every other token test.
"""

import contextlib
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
from api.routers import albums
from db.annotations import upsert_annotation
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

    @pytest.mark.parametrize("page", [
        "http://localhost:5072/", "http://127.0.0.1:5072", "https://nas.local/merge/@home", "http://[::1]:5072/a%20b",
        "http://facet_merge:80/", "http://NAS-2.local./"])
    def test_it_may_name_its_page(self, folder, page):
        folder(page=page)
        assert addons.get_addon("sky").page == page

    @pytest.mark.parametrize("page", [
        None, "", 3, "javascript:alert(1)", "//host/", "/merge", "localhost:5072", "ftp://host/", "http://", "http:///merge",
        "http://user@host/", "http://user:pw@host/", "http://host/?x=1", "http://host/?", "http://host/#x", "http://host/a b",
        "http://host\\@evil/", "http://höst/", "http://host:port/", "http://host:99999/", "http://[::1/", "http://host/\n",
        "http://host/" + "x" * 2000,
        # A browser opens none of these.
        "http://127.0.0.999:5072/", "http://1.2.3.4.5/", "http://nas.256/", "http://nas.0x1/", "http://ho%st/", "http://ho<st/", "http://a..b/",
        "http://[::g]/", "http://[fe80::1%25eth0]/"])
    def test_any_other_page_refuses_the_manifest(self, folder, page):
        folder(page=page)
        assert "page must" in _refusal(folder)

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
        # What an add-on that merges sets needs, by name: READ_TOOLS follows the table.
        assert env.call(token, "list_sets", {"path_prefix": AGENT_DIR})["ok"]
        assert env.call(token, "get_set", {"path": AGENT_DIR + "a.jpg"})["ok"]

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

    def test_it_works_while_assistant_access_is_off(self, agent_app, folder):
        folder()
        env = agent_app("legacy")
        token, headers = _token(env), env.login()
        assistant = env.token(headers)
        state = env.client.put("/api/mcp/access", json={"enabled": False}, headers=headers).json()
        assert state["assistants"] == 1
        assert env.call(assistant, "search_photos")["error"] == "feature_disabled"
        assert env.call(token, "search_photos")["ok"]

    def test_an_assistants_token_is_unchanged(self, agent_app, folder):
        folder()
        env = agent_app("legacy")
        created = env.mint(env.login()).json()
        assert created["addon_id"] is None and created["addon_permissions"] is None
        assert tokens.verify(created["token"]).resolve().allowed_tools is None
        assert "semantic_search" in env.tool_names(created["token"])


ONLY_PATHS = {"ok": False, "error": "invalid_input", "message": "This add-on may not read photos: name them by `paths`"}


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
        assert answer == ONLY_PATHS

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


WRITES = [
    ("dates.write", "set_capture_dates", {"offset_seconds": 60}),
    ("ratings.write", "batch_set_rating", {"rating": 3}),
    ("ratings.write", "batch_set_favorite", {}),
    ("ratings.write", "batch_set_rejected", {}),
    ("tags.write", "add_tags", {"tags": ["orion"]}),
    ("tags.write", "remove_tags", {"tags": ["orion"]}),
]


class TestOtherWrites:
    """``dates.write``, ``ratings.write`` and ``tags.write``: named photos only, unless the add-on may read."""

    PATHS = [AGENT_DIR + "dated.jpg", AGENT_DIR + "other.jpg"]

    @pytest.fixture()
    def library(self, seed_photos_prefix):
        agent_db("DELETE FROM organization_history")
        seed_photos_prefix(AGENT_DIR, [
            {"path": path, "filename": os.path.basename(path), "aggregate": 8.0, "date_taken": "2024:03:0%d 21:00:00" % day}
            for day, path in enumerate(self.PATHS, 1)])
        yield
        agent_db("DELETE FROM organization_history")
        agent_db("DELETE FROM photo_manual_tags WHERE photo_path LIKE ?", AGENT_DIR + "%")

    def test_the_cases_name_every_tool_that_takes_filters(self, agent_app):
        """A write tool added to a permission later must be added to ``WRITES`` too."""
        manager = agent_app("legacy").app.state.mcp_server._tool_manager
        scoped = {(permission, name) for permission in addons.WRITE_PERMISSIONS
                  for name in addons.PERMISSION_TOOLS[permission]
                  if "filters" in manager.get_tool(name).parameters["properties"]}
        assert scoped == {(permission, name) for permission, name, _ in WRITES} | {
            ("gps.write", "set_location"), ("albums.write", "create_album")}

    @pytest.mark.parametrize("scope", [
        {"filters": {}, "expected_count": 1}, {"filters": {"path_prefix": AGENT_DIR}}, {"target": "selection"},
        {"paths": PATHS, "filters": {}},
    ], ids=["filters", "no-count", "selection", "both"])
    @pytest.mark.parametrize("permission,tool,change", WRITES, ids=[case[1] for case in WRITES])
    def test_without_photos_read_only_paths_are_taken(self, agent_app, folder, monkeypatch, permission, tool, change, scope):
        folder(permissions=[permission])
        env = agent_app("legacy")
        token = _token(env, "edition")
        TestSetLocation._no_upstream(monkeypatch)
        assert env.call(token, tool, {**change, **scope}) == ONLY_PATHS

    @pytest.mark.parametrize("permission,tool,change", WRITES, ids=[case[1] for case in WRITES])
    def test_a_read_only_token_changes_nothing(self, agent_app, folder, monkeypatch, permission, tool, change):
        folder(permissions=[permission])
        env = agent_app("legacy")
        token = _token(env)
        TestSetLocation._no_upstream(monkeypatch)
        assert env.call(token, tool, {**change, "paths": self.PATHS})["error"] == "forbidden_level"

    def test_with_photos_read_filters_work(self, agent_app, folder, library):
        folder(permissions=["photos.read", "tags.write"])
        env = agent_app("legacy")
        scope = {"filters": {"path_prefix": AGENT_DIR}, "expected_count": 2}
        assert env.call(_token(env, "edition"), "add_tags", {"tags": ["orion"], **scope})["data"]["affected"] == 2

    def test_dates_show_counts_only_and_can_be_undone(self, agent_app, folder, library):
        folder(permissions=["dates.write"])
        env = agent_app("legacy")
        token = _token(env, "edition")
        request = {"paths": self.PATHS, "offset_seconds": 3600}
        preview = env.call(token, "set_capture_dates", request)
        assert preview["data"].keys() == {
            "dry_run", "affected", "would_change", "skipped", "already_corrected", "confirm", "confirm_expires_in_s"}
        done = env.call(token, "set_capture_dates", {**request, "dry_run": False, "confirm": preview["data"]["confirm"]})
        assert done["data"] == {"affected": 2, "skipped": 0}
        answers = json.dumps([preview, done])
        assert not [secret for secret in ("2024", "21:00", "dated.jpg") if secret in answers]
        assert agent_db("SELECT date_taken FROM photos WHERE path = ?", self.PATHS[0]) == [("2024:03:01 22:00:00",)]
        assert agent_db("SELECT kind FROM organization_history") == [("date",)]

    @pytest.mark.parametrize("tool,change,column,value", [
        ("batch_set_rating", {"rating": 4}, "star_rating", 4), ("batch_set_favorite", {}, "is_favorite", 1),
        ("batch_set_rejected", {}, "is_rejected", 1)])
    def test_a_rating_of_many_photos_is_one_entry_of_the_history(self, agent_app, folder, library, tool, change, column, value):
        folder(permissions=["ratings.write"])
        env = agent_app("legacy")
        token = _token(env, "edition")
        assert env.tool_names(token) == {"status", "batch_set_rating", "batch_set_favorite", "batch_set_rejected"}
        done = env.call(token, tool, {"paths": self.PATHS, **change})
        assert done["data"] == {"affected": 2, "requested": 2, "skipped_count": 0}
        assert agent_db(f"SELECT {column} FROM photos WHERE path IN (?, ?)", *self.PATHS) == [(value,), (value,)]
        assert agent_db("SELECT kind FROM organization_history") == [("review",)]

    def test_tags_are_added_and_removed(self, agent_app, folder, library):
        folder(permissions=["tags.write"])
        env = agent_app("legacy")
        token = _token(env, "edition")
        request = {"paths": self.PATHS, "tags": ["Orion", "m45 pleiades"]}
        assert env.call(token, "add_tags", request)["data"] == {"affected": 4}
        assert env.call(token, "add_tags", request)["data"] == {"affected": 0}
        assert env.call(token, "remove_tags", {**request, "tags": ["orion"]})["data"] == {"affected": 2}
        assert agent_db("SELECT DISTINCT tag FROM photo_manual_tags WHERE photo_path LIKE ?", AGENT_DIR + "%") == [("m45 pleiades",)]

    @pytest.mark.parametrize("permission,tool,change", WRITES, ids=[case[1] for case in WRITES])
    def test_a_photo_the_owner_cannot_see_answers_like_a_missing_one(self, agent_app, folder, library, permission, tool, change):
        folder(permissions=[permission])
        env = agent_app("multi")
        api_config._FULL_CONFIG["users"]["bob"]["role"] = "admin"
        token = _token(env, "edition", user="bob")
        if tool == "remove_tags":
            agent_db("INSERT INTO photo_manual_tags (photo_path, tag, source) VALUES (?, 'orion', 'user')", self.PATHS[0])
        tables = {"photos": "path", "user_preferences": "photo_path", "photo_manual_tags": "photo_path"}

        def rows():
            return [agent_db(f"SELECT * FROM {table} WHERE {column} = ?", self.PATHS[0]) for table, column in tables.items()]
        before = rows()
        hidden, missing = (env.call(token, tool, {**change, "paths": [path]})
                           for path in (self.PATHS[0], AGENT_DIR + "none.jpg"))
        assert hidden["ok"] and hidden == missing
        assert rows() == before


class TestAlbumsCaptionsAndSets:
    """``albums.write``, ``captions.write`` and ``sets.write``: named photos, and no answer that tells what the library holds."""

    PATHS = [AGENT_DIR + "one.jpg", AGENT_DIR + "two.jpg"]
    MISSING = AGENT_DIR + "none.jpg"
    CALLS = [
        ("captions.write", "set_caption", {"path": PATHS[0], "caption": "Orion"}),
        ("albums.write", "create_album", {"name": "Sky", "paths": PATHS}),
        ("albums.write", "album_add_photos", {"album_id": 1, "paths": PATHS}),
        ("albums.write", "album_remove_photos", {"album_id": 1, "paths": PATHS}),
        ("sets.write", "override_sequence", {"paths": PATHS, "kind": "suppress"}),
        ("sets.write", "clear_sequence_override", {"paths": PATHS}),
    ]

    @pytest.fixture()
    def library(self, seed_photos_prefix):
        seed_photos_prefix(AGENT_DIR, [
            {"path": path, "filename": os.path.basename(path), "aggregate": 8.0, "caption": "A dark sky",
             "f_stop": 4.0, "shutter_speed": "0.01", "iso": 100, "date_taken": "2024:03:01 21:00:00"}
            for path in self.PATHS])
        yield
        agent_db("DELETE FROM photo_sequence_overrides WHERE photo_path LIKE ?", AGENT_DIR + "%")
        agent_db("DELETE FROM album_photos")
        agent_db("DELETE FROM albums")

    @staticmethod
    def _album(user_id="_legacy", **keys):
        columns = {"user_id": user_id, "name": "Mine", **keys}
        agent_db(f"INSERT INTO albums ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})", *columns.values())
        return agent_db("SELECT MAX(id) FROM albums")[0][0]

    def _tables(self):
        return [agent_db(f"SELECT * FROM {table} ORDER BY 1, 2") for table in ("albums", "album_photos", "photo_sequence_overrides")
                ] + [agent_db("SELECT path, caption FROM photos WHERE path LIKE ? ORDER BY path", AGENT_DIR + "%")]

    def _bob(self, env):
        api_config._FULL_CONFIG["users"]["bob"]["role"] = "admin"
        return _token(env, "edition", user="bob")

    def test_every_write_tool_has_a_case(self):
        """A write tool added to a permission later must be added to one of these lists too."""
        own_class = {"set_location", "get_annotations", "set_annotations", "clear_annotations", "link_made_from"}
        granted = frozenset().union(*(addons.PERMISSION_TOOLS[p] for p in addons.WRITE_PERMISSIONS)) - {"status"}
        assert granted == {case[1] for case in WRITES} | {case[1] for case in self.CALLS} | own_class

    @pytest.mark.parametrize("permission,tool,call", CALLS, ids=[case[1] for case in CALLS])
    def test_a_read_only_token_changes_nothing(self, agent_app, folder, monkeypatch, permission, tool, call):
        folder(permissions=[permission])
        env = agent_app("legacy")
        token = _token(env)
        TestSetLocation._no_upstream(monkeypatch)
        assert env.call(token, tool, call)["error"] == "forbidden_level"

    @pytest.mark.parametrize("tool,call", [
        ("create_album", {"name": "Sky", "filters": {"path_prefix": AGENT_DIR}}), ("create_album", {"name": "Sky", "target": "view"}),
        ("create_album", {"name": "Sky", "target": "selection"}), ("album_add_photos", {"album_id": 1, "target": "selection"}),
        ("album_remove_photos", {"album_id": 1, "target": "selection"})])
    def test_without_photos_read_only_paths_are_taken(self, agent_app, folder, monkeypatch, tool, call):
        folder(permissions=["albums.write"])
        env = agent_app("legacy")
        token = _token(env, "edition")
        TestSetLocation._no_upstream(monkeypatch)
        assert env.call(token, tool, call) == ONLY_PATHS

    def test_with_photos_read_an_album_can_follow_filters(self, agent_app, folder, library):
        folder(permissions=["albums.write", "photos.read"])
        env = agent_app("legacy")
        made = env.call(_token(env, "edition"), "create_album", {"name": "Sky", "filters": {"path_prefix": AGENT_DIR}})
        assert made["data"]["is_smart"] and made["data"]["photo_count"] == 2

    def test_an_album_is_filled_and_emptied_without_telling_its_size(self, agent_app, folder, library):
        folder(permissions=["albums.write"])
        env = agent_app("legacy")
        token = _token(env, "edition")
        made = env.call(token, "create_album", {"name": "Sky", "paths": self.PATHS[:1]})["data"]
        assert (made["added"], made["skipped"]) == (1, [])
        added = env.call(token, "album_add_photos", {"album_id": made["id"], "paths": self.PATHS})
        removed = env.call(token, "album_remove_photos", {"album_id": made["id"], "paths": self.PATHS[:1]})
        assert added["data"] == {"ok": True, "added": 1, "skipped": [], "skipped_count": 0} and removed["data"] == {"ok": True}
        assert agent_db("SELECT photo_path FROM album_photos WHERE album_id = ?", made["id"]) == [(self.PATHS[1],)]

    @pytest.mark.parametrize("tool", ["album_add_photos", "album_remove_photos"])
    def test_an_album_of_another_account_answers_like_a_missing_one(self, agent_app, folder, library, tool):
        folder(permissions=["albums.write"])
        env = agent_app("multi")
        token = self._bob(env)
        album = self._album("alice")
        before = self._tables()
        foreign, missing = (env.call(token, tool, {"album_id": number, "paths": self.PATHS}) for number in (album, album + 1))
        assert foreign == missing and foreign["error"] == "not_found"
        assert self._tables() == before

    @pytest.mark.parametrize("permissions", [["albums.write"], ["albums.write", "photos.read"]])
    @pytest.mark.parametrize("tool", ["album_add_photos", "album_remove_photos"])
    def test_a_shared_album_is_left_alone(self, agent_app, folder, library, tool, permissions):
        """Adding a photo to it would publish the photo."""
        folder(permissions=permissions)
        env = agent_app("legacy")
        token = _token(env, "edition")
        album = self._album(share_token="open")
        before = self._tables()
        assert "shared" in env.call(token, tool, {"album_id": album, "paths": self.PATHS})["message"]
        assert self._tables() == before

    def test_an_album_cannot_be_shared_between_the_check_and_the_change(self, agent_app, folder, library, monkeypatch):
        folder(permissions=["albums.write"])
        env = agent_app("legacy")
        token = _token(env, "edition")
        album = self._album()
        append, told = albums.append_album_photos, []

        def share_now(conn, album_id, paths):
            other = sqlite3.connect(conn.execute("PRAGMA database_list").fetchone()["file"], timeout=0)
            with contextlib.closing(other), pytest.raises(sqlite3.OperationalError, match="locked"):
                other.execute("UPDATE albums SET share_token = 'open' WHERE id = ?", (album_id,))
            told.append(album_id)
            return append(conn, album_id, paths)
        monkeypatch.setattr(albums, "append_album_photos", share_now)
        assert env.call(token, "album_add_photos", {"album_id": album, "paths": self.PATHS})["data"]["added"] == 2
        assert told == [album]

    def test_an_assistant_still_fills_a_shared_album(self, agent_app, folder, library):
        env = agent_app("legacy")
        album = self._album(share_token="open")
        token = env.token(env.login(edition=True), "edition")
        answer = env.call(token, "album_add_photos", {"album_id": album, "paths": self.PATHS})
        assert answer["data"]["photo_count"] == answer["data"]["added"] == 2

    def test_a_photo_the_owner_cannot_see_answers_like_a_missing_one(self, agent_app, folder, library):
        folder(permissions=["albums.write", "captions.write", "sets.write"])
        env = agent_app("multi")
        token = self._bob(env)
        album = self._album("bob")
        before = self._tables()
        hidden, missing = ([
            env.call(token, "album_add_photos", {"album_id": album, "paths": [path]})["data"]["skipped_count"],
            env.call(token, "album_remove_photos", {"album_id": album, "paths": [path]}),
            env.call(token, "set_caption", {"path": path, "caption": "A dark sky"}),
            env.call(token, "override_sequence", {"paths": [path], "kind": "suppress"}),
            env.call(token, "override_sequence", {"paths": [path, AGENT_DIR + "gone.jpg"], "kind": "bracket"}),
            env.call(token, "clear_sequence_override", {"paths": [path]}),
        ] for path in (self.PATHS[0], self.MISSING))
        assert hidden == missing and hidden[0] == 1
        # The clock of the album moves with every call; nothing else may.
        assert [[row[:7] for row in table] for table in self._tables()] == [[row[:7] for row in table] for table in before]

    def test_a_caption_is_written_and_a_guess_is_not_confirmed(self, agent_app, folder, library):
        folder(permissions=["captions.write"])
        env = agent_app("legacy")
        token = _token(env, "edition")
        for caption in ("A dark sky", "Orion"):
            assert env.call(token, "set_caption", {"path": self.PATHS[0], "caption": caption})["data"] == {
                "path": self.PATHS[0], "caption": caption}
        assert agent_db("SELECT caption FROM photos WHERE path = ?", self.PATHS[0]) == [("Orion",)]

    def test_a_set_correction_shows_no_state_and_no_reason(self, agent_app, folder, library):
        folder(permissions=["sets.write"])
        env = agent_app("legacy")
        token = _token(env, "edition")
        refused = env.call(token, "override_sequence", {"paths": self.PATHS, "kind": "bracket"})
        assert refused == {"ok": False, "error": "invalid_input", "message": "These photos cannot form a bracket"}
        done = env.call(token, "override_sequence", {"paths": self.PATHS, "kind": "suppress"})
        assert done["data"].keys() == {"overridden", "skipped", "kind", "pending", "next"}
        assert len(agent_db("SELECT 1 FROM photo_sequence_overrides WHERE photo_path LIKE ?", AGENT_DIR + "%")) == 2
        assert env.call(token, "clear_sequence_override", {"paths": self.PATHS})["data"].keys() == {"cleared", "next"}
        assert not agent_db("SELECT 1 FROM photo_sequence_overrides WHERE photo_path LIKE ?", AGENT_DIR + "%")

    def test_with_photos_read_the_reason_and_the_state_are_shown(self, agent_app, folder, library):
        folder(permissions=["photos.read", "sets.write"])
        env = agent_app("legacy")
        token = _token(env, "edition")
        refused = env.call(token, "override_sequence", {"paths": self.PATHS, "kind": "bracket"})
        assert refused["error"] == "invalid_input" and "cannot form" not in refused["message"]
        assert env.call(token, "override_sequence", {"paths": self.PATHS, "kind": "suppress"})["data"]["state"]


class TestAnnotations:
    """``annotations.write`` reaches the overlays stored under the add-on's own id, and no other."""

    PATH = AGENT_DIR + "sky.jpg"
    OVERLAY = {"version": 1, "image": {"width": 100, "height": 50}, "items": [
        {"id": "m45", "label": "Pleiades", "group": "messier", "shape": "point", "x": 10, "y": 20}]}

    @pytest.fixture()
    def library(self, seed_photos_prefix):
        seed_photos_prefix(AGENT_DIR, [{"path": self.PATH, "filename": "sky.jpg", "aggregate": 8.0}])
        with sqlite3.connect(_TEST_DB_FILE.name) as conn:
            upsert_annotation(conn, self.PATH, "birds", {**self.OVERLAY, "title": "secret"})
        yield
        agent_db("DELETE FROM photo_annotations WHERE photo_path LIKE ?", AGENT_DIR + "%")

    @staticmethod
    def _sources():
        return [row[0] for row in agent_db("SELECT source FROM photo_annotations WHERE photo_path LIKE ? ORDER BY source",
                                           AGENT_DIR + "%")]

    @pytest.mark.parametrize("named", [{}, {"source": "sky"}], ids=["left-out", "named"])
    @pytest.mark.parametrize("permissions", [["annotations.write"], ["photos.read", "annotations.write"]])
    def test_it_writes_reads_and_clears_its_own(self, agent_app, folder, library, permissions, named):
        folder(permissions=permissions)
        env = agent_app("legacy")
        token = _token(env, "edition")
        request = {"path": self.PATH, **named}
        assert env.call(token, "get_annotations", request)["data"]["summary"] == []
        stored = env.call(token, "set_annotations", {**request, "payload": self.OVERLAY})
        assert stored["data"] == {"path": self.PATH, "source": "sky", "items": 1}
        assert self._sources() == ["birds", "sky"]
        for summary, key in ((True, "summary"), (False, "annotations")):
            answer = env.call(token, "get_annotations", {**request, "summary": summary})
            assert [row["source"] for row in answer["data"][key]] == ["sky"] and "secret" not in json.dumps(answer)
        assert env.call(token, "clear_annotations", request)["data"]["removed"] is True
        assert self._sources() == ["birds"]

    @pytest.mark.parametrize("source", ["birds", "Sky", "none"])
    @pytest.mark.parametrize("tool,extra", [
        ("get_annotations", {}), ("set_annotations", {"payload": OVERLAY}), ("clear_annotations", {})])
    def test_another_source_is_refused_before_anything_runs(self, agent_app, folder, monkeypatch, tool, extra, source):
        folder(permissions=["photos.read", "annotations.write"])
        env = agent_app("legacy")
        token = _token(env, "edition")
        TestSetLocation._no_upstream(monkeypatch)
        assert env.call(token, tool, {"path": self.PATH, "source": source, **extra}) == {
            "ok": False, "error": "invalid_input",
            "message": "An add-on reaches only its own overlays: leave `source` out, or pass sky"}

    def test_a_payload_that_names_another_source_is_refused(self, agent_app, folder, library):
        folder(permissions=["annotations.write"])
        env = agent_app("legacy")
        answer = env.call(_token(env, "edition"), "set_annotations",
                          {"path": self.PATH, "payload": {**self.OVERLAY, "source": "birds"}})
        assert answer["error"] == "invalid_input" and self._sources() == ["birds"]

    def test_a_photo_the_owner_cannot_see_answers_like_a_missing_one(self, agent_app, folder, library):
        folder(permissions=["annotations.write"])
        env = agent_app("multi")
        api_config._FULL_CONFIG["users"]["bob"]["role"] = "admin"
        token = _token(env, "edition", user="bob")
        with sqlite3.connect(_TEST_DB_FILE.name) as conn:
            upsert_annotation(conn, self.PATH, "sky", self.OVERLAY)
        for tool, extra in (("get_annotations", {}), ("set_annotations", {"payload": self.OVERLAY}), ("clear_annotations", {})):
            hidden, missing = (json.dumps(env.call(token, tool, {"path": path, **extra})).replace(path, "")
                               for path in (self.PATH, AGENT_DIR + "none.jpg"))
            assert hidden == missing, tool
        assert self._sources() == ["birds", "sky"]

    def test_an_assistant_still_names_any_source(self, agent_app, folder, library):
        env = agent_app("legacy")
        token = env.token(env.login(edition=True), "edition")
        assert [row["source"] for row in env.call(token, "get_annotations", {"path": self.PATH})["data"]["summary"]] == ["birds"]
        assert "Pass source" in env.call(token, "clear_annotations", {"path": self.PATH})["message"]
        assert env.call(token, "clear_annotations", {"path": self.PATH, "source": "birds"})["data"]["removed"] is True


class TestMadeFrom:
    """``made_from.write`` links a photo to photos its owner may see, and starts no scan here."""

    FRAMES = [AGENT_DIR + "sky-1.jpg", AGENT_DIR + "sky-2.jpg"]
    MADE = AGENT_DIR + "sky-stack.jpg"

    @pytest.fixture()
    def library(self, seed_photos_prefix):
        seed_photos_prefix(AGENT_DIR, [{"path": path, "filename": os.path.basename(path), "aggregate": 8.0}
                                       for path in self.FRAMES])
        yield
        agent_db("DELETE FROM photo_made_from WHERE photo_path LIKE ?", AGENT_DIR + "%")

    @staticmethod
    def _links():
        return agent_db("SELECT photo_path, source_path FROM photo_made_from ORDER BY source_path")

    def test_it_links_and_unlinks(self, agent_app, folder, library):
        folder(permissions=["made_from.write"])
        env = agent_app("legacy")
        token = _token(env, "edition")
        request = {"sources": self.FRAMES, "name": "sky-stack.jpg"}
        answer = env.call(token, "link_made_from", request)
        assert (answer["data"]["path"], answer["data"]["in_library"], answer["data"]["scan"]["started"]) == (self.MADE, False, False)
        assert [tuple(row) for row in self._links()] == [(self.MADE, path) for path in self.FRAMES]
        assert env.call(token, "link_made_from", {**request, "remove": True})["ok"]
        assert not self._links()

    def test_without_the_permission_it_is_refused(self, agent_app, folder, library):
        folder(permissions=["photos.read", "annotations.write"])
        env = agent_app("legacy")
        token = _token(env, "edition")
        assert "link_made_from" not in env.tool_names(token)

    def test_a_photo_the_owner_cannot_see_answers_like_a_missing_one(self, agent_app, folder, library):
        folder(permissions=["made_from.write"])
        env = agent_app("multi")
        api_config._FULL_CONFIG["users"]["bob"]["role"] = "admin"
        token = _token(env, "edition", user="bob")
        hidden, missing = (env.call(token, "link_made_from", {"sources": [path], "name": "sky-stack.jpg"})
                           for path in (self.FRAMES[0], AGENT_DIR + "none.jpg"))
        assert hidden["ok"] is False and hidden == missing and not self._links()


def _names(env):
    return env.tool_names(_token(env))


class TestRoutes:
    @pytest.mark.parametrize("mcp", [True, False])
    @pytest.mark.parametrize("switch", [True, False])
    def test_the_status_says_whether_add_ons_are_on(self, agent_app, monkeypatch, switch, mcp):
        monkeypatch.setitem(api_config._FULL_CONFIG, "addons", {"enabled": switch})
        env = agent_app("legacy", mcp_enabled=mcp)
        assert env.client.get("/api/auth/status").json()["features"]["addons"] is (switch and mcp)

    def test_list(self, agent_app, folder):
        folder(start={})
        folder("bad", raw=b"{")
        env = agent_app("legacy")
        body = env.client.get("/api/addons", headers=env.login()).json()
        assert body == {
            "addons": [{"id": "sky", "name": "Sky", "version": "1.0", "permissions": ["photos.read"],
                        "ignored_keys": ["start"], "page": None}],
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
