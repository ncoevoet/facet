"""The account's assistant access switch: what it stops, who may turn it, and what signing out does.

[REAL] ``agent_app`` (the real auth chain and lifespan): every call goes through ``/mcp`` or a route.
"""

import pytest
from fastapi.testclient import TestClient

from api import config as api_config
from api.agent import tokens
from api.auth import AUTH_COOKIE_NAME
from tests.conftest import AGENT_DIR, AGENT_EDITION_PASSWORD, agent_db

ACCESS = "/api/mcp/access"
PHOTO = AGENT_DIR + "access.jpg"
CALLS = [
    ("status", {}),
    ("set_rating", {"paths": [PHOTO], "rating": 4}),
    ("ui_get_context", {}),
]


def switch(env, headers, enabled, client=None):
    return (client or env.mint_client).put(ACCESS, json={"enabled": enabled}, headers=headers)


def read(env, headers, client=None):
    resp = (client or env.mint_client).get(ACCESS, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def stored():
    return dict(agent_db("SELECT user_id, enabled FROM mcp_access"))


def last_used():
    return [row[0] for row in agent_db("SELECT last_used_at FROM mcp_tokens ORDER BY id")]


def sign_out(env, headers):
    return env.client.post("/api/auth/logout", headers=headers)


class TestEnforcement:
    @pytest.fixture()
    def alice(self, agent_app, seed_photos_prefix):
        seed_photos_prefix(AGENT_DIR, [{"path": PHOTO, "filename": "access.jpg"}])
        env = agent_app("multi")
        headers = env.login("alice")
        yield env, headers, env.token(headers, "user")
        agent_db("DELETE FROM user_preferences WHERE photo_path LIKE ?", AGENT_DIR + "%")

    def test_with_nothing_stored_the_token_works(self, alice):
        env, _, token = alice
        assert env.call(token, "status")["ok"]
        assert stored() == {}

    @pytest.mark.parametrize("tool,arguments", CALLS)
    def test_off_refuses_every_kind_of_tool(self, alice, tool, arguments):
        env, headers, token = alice
        assert switch(env, headers, False).status_code == 200
        envelope = env.call(token, tool, arguments)
        assert envelope["ok"] is False and envelope["error"] == "feature_disabled"
        assert envelope["message"] == tokens.ACCESS_OFF
        assert last_used() == [None]
        assert agent_db("SELECT star_rating FROM user_preferences WHERE photo_path = ?", PHOTO) == []

    @pytest.mark.parametrize("method,params", [
        ("prompts/get", {"name": "find_photo", "arguments": {"description": "a dog"}}),
        ("resources/read", {"uri": "facet://tags"})])
    def test_off_refuses_prompts_and_resources(self, alice, method, params):
        env, headers, token = alice
        assert "result" in env.rpc(token, method, params).json()
        agent_db("UPDATE mcp_tokens SET last_used_at = NULL")
        tokens._last_touched.clear()
        switch(env, headers, False)
        assert env.rpc(token, method, params).json()["error"]["message"].startswith("feature_disabled: ")
        assert last_used() == [None]

    def test_the_connection_survives_off(self, alice):
        env, headers, token = alice
        switch(env, headers, False)
        assert "status" in env.tool_names(token)
        for method, key in (("prompts/list", "prompts"), ("resources/list", "resources")):
            assert env.rpc(token, method).json()["result"][key], method

    def test_on_again_the_same_token_works(self, alice):
        env, headers, token = alice
        switch(env, headers, False)
        switch(env, headers, True)
        assert env.call(token, "status")["ok"]
        assert env.call(token, "set_rating", {"paths": [PHOTO], "rating": 4})["ok"]

    def test_off_stops_the_page_tools_too(self, alice):
        env, headers, _ = alice
        page = {**headers, "X-Facet-Agent-Session": "tab-a"}
        body = {"tool": "status", "arguments": {}}
        assert env.client.post("/api/mcp/call", json=body, headers=page).json()["ok"]
        switch(env, headers, False)
        assert env.client.post("/api/mcp/call", json=body, headers=page).json()["error"] == "feature_disabled"

    def test_another_account_is_unaffected(self, alice):
        env, headers, _ = alice
        root = env.token(env.login("root"), "edition")
        switch(env, headers, False)
        assert env.call(root, "status")["ok"]

    def test_an_unreadable_switch_refuses(self, alice):
        env, _, token = alice
        agent_db("ALTER TABLE mcp_access RENAME TO mcp_access_gone")
        try:
            assert env.call(token, "status")["error"] == "upstream_error"
            answer = env.rpc(token, "resources/read", {"uri": "facet://tags"}).json()
            assert answer["error"]["message"].startswith("upstream_error: ")
        finally:
            agent_db("ALTER TABLE mcp_access_gone RENAME TO mcp_access")
        assert env.call(token, "status")["ok"]


class TestRoutes:
    def test_the_state_follows_the_switch(self, agent_app):
        env = agent_app("multi")
        headers = env.login("alice")
        fresh = {"enabled": True, "assistants": 0, "can_turn_off": True, "can_turn_on": True}
        assert read(env, headers) == fresh
        env.token(headers, "user")
        assert switch(env, headers, False).json() == {**fresh, "enabled": False, "assistants": 1}
        assert read(env, headers) == {**fresh, "enabled": False, "assistants": 1}
        assert stored() == {"alice": 0}

    def test_no_session_and_no_agent(self, agent_app):
        env = agent_app("multi")
        token = {"Authorization": "Bearer " + env.token(env.login("alice"), "user")}
        for client_call in (env.client.get(ACCESS, headers=None), env.client.put(ACCESS, json={"enabled": True})):
            assert client_call.status_code == 401
        assert env.client.get(ACCESS, headers=token).status_code == 403
        assert switch(env, token, True).status_code == 403

    def test_feature_off_is_404(self, agent_app):
        env = agent_app("open", mcp_enabled=False)
        assert env.mint_client.get(ACCESS).status_code == 404
        assert env.mint_client.put(ACCESS, json={"enabled": False}).status_code == 404

    def test_an_unknown_key_is_422(self, agent_app):
        env = agent_app("multi")
        body = {"enabled": False, "user_id": "root"}
        assert env.client.put(ACCESS, json=body, headers=env.login("alice")).status_code == 422
        assert stored() == {}

    def test_a_remote_peer_of_an_open_install_reads_and_cannot_switch(self, agent_app):
        env = agent_app("open")
        env.token(env.login())
        remote = TestClient(env.app, base_url="http://localhost:5000", client=("192.0.2.7", 12345))
        assert read(env, None, remote) == {"enabled": True, "assistants": 0, "can_turn_off": False, "can_turn_on": False}
        assert switch(env, None, False, remote).status_code == 403
        assert read(env, None)["can_turn_off"] is True
        assert switch(env, None, False).status_code == 200
        assert read(env, None, remote)["enabled"] is False

    def test_a_viewer_session_stops_an_edition_assistant_and_cannot_let_it_back_in(self, agent_app):
        env = agent_app("legacy")
        token = env.token(env.login(edition=True), "edition")
        viewer = env.login()
        assert switch(env, viewer, False).json()["can_turn_on"] is False
        assert env.call(token, "status")["error"] == "feature_disabled"
        assert switch(env, viewer, True).status_code == 403
        assert switch(env, env.login(edition=True), True).status_code == 200
        assert env.call(token, "status")["ok"]

    def test_an_assistant_lowered_by_a_new_password_does_not_block_the_viewer(self, agent_app):
        env = agent_app("legacy")
        env.token(env.login(edition=True), "edition")
        viewer = env.login()
        switch(env, viewer, False)
        api_config.VIEWER_CONFIG["edition_password"] = "rotated"
        assert read(env, viewer) == {"enabled": False, "assistants": 1, "can_turn_off": True, "can_turn_on": True}
        api_config.VIEWER_CONFIG["password"] = "rotated"
        assert tokens.working_assistants("_legacy") == []

    def test_an_open_install_counts_the_level_a_local_call_would_have(self, agent_app):
        env = agent_app("open")
        api_config.VIEWER_CONFIG["edition_password"] = AGENT_EDITION_PASSWORD
        login = env.mint_client.post("/api/auth/edition/login", json={"password": AGENT_EDITION_PASSWORD})
        env.mint_client.cookies.clear()
        edition = {"Authorization": "Bearer " + login.json()["access_token"]}
        env.token(edition, "edition")
        assert read(env, None)["can_turn_on"] is False
        assert read(env, edition)["can_turn_on"] is True


class TestSignOut:
    def test_it_switches_off_an_account_with_an_assistant(self, agent_app):
        env = agent_app("multi")
        headers = env.login("alice")
        token = env.token(headers, "user")
        assert sign_out(env, headers).status_code == 200
        assert stored() == {"alice": 0}
        assert env.call(token, "status")["error"] == "feature_disabled"

    def test_it_switches_off_an_account_that_used_the_switch_without_a_token(self, agent_app):
        env = agent_app("multi")
        headers = env.login("alice")
        switch(env, headers, True)
        sign_out(env, headers)
        assert stored() == {"alice": 0}

    def test_it_stores_nothing_for_an_account_that_never_used_an_assistant(self, agent_app):
        env = agent_app("multi")
        env.token(env.login("root"), "edition")
        sign_out(env, env.login("alice"))
        assert stored() == {}

    def test_a_viewer_session_switches_off_the_shared_account(self, agent_app):
        env = agent_app("legacy")
        env.token(env.login(edition=True), "edition")
        sign_out(env, env.login())
        assert stored() == {"_legacy": 0}

    def test_without_a_valid_session_nothing_changes(self, agent_app):
        env = agent_app("legacy")
        headers = env.login()
        env.token(headers)
        api_config.VIEWER_CONFIG["password"] = "rotated"
        for stale in (None, headers, {"Authorization": "Bearer not-a-jwt"}):
            assert sign_out(env, stale).status_code == 200
        assert stored() == {}

    def test_an_open_install_has_no_sign_out(self, agent_app):
        env = agent_app("open")
        headers = env.login()
        env.token(headers)
        sign_out(env, headers)
        assert stored() == {}

    def test_a_database_failure_still_signs_out(self, agent_app, monkeypatch):
        env = agent_app("legacy")
        headers = env.login()
        env.token(headers)

        def broken(principal):
            raise RuntimeError("disk")
        monkeypatch.setattr(tokens, "end_access", broken)
        resp = sign_out(env, headers)
        assert resp.status_code == 200 and AUTH_COOKIE_NAME in resp.headers.get("set-cookie", "")
