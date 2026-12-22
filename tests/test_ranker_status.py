"""Tests for GET /api/ranker/status (the "My Taste" confidence surface).

Pins how the endpoint pairs the stats_cache metrics snapshot written by
train_ranker with live learned_scores coverage.
"""

import json
import sqlite3
from contextlib import closing, contextmanager
from unittest import mock

import pytest
from fastapi.testclient import TestClient

from api import create_app
from api.auth import CurrentUser, get_optional_user
from api.routers.ranker import EMBEDDED_COUNT_KEY
from db.schema import init_database
from optimization.personal_ranker import ranker_metrics_key

_SCHEMA = """
    CREATE TABLE photos (path TEXT PRIMARY KEY, clip_embedding BLOB);
    CREATE TABLE learned_scores (
        photo_path TEXT, learned_score REAL, comparison_count INTEGER,
        category TEXT, updated_at TEXT, user_id TEXT
    );
    CREATE TABLE stats_cache (key TEXT PRIMARY KEY, value TEXT, updated_at REAL);
"""


def _cm(conn):
    @contextmanager
    def _ctx():
        yield conn
    return _ctx()


def _db(embedded=0, scored=0, metrics=None, user_id=None):
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    for i in range(embedded):
        conn.execute("INSERT INTO photos VALUES (?, ?)", (f"/e{i}.jpg", b"emb"))
    for i in range(scored):
        conn.execute(
            "INSERT INTO learned_scores VALUES (?, ?, ?, ?, ?, ?)",
            (f"/e{i}.jpg", 7.0, 40, None, "now", user_id),
        )
    if metrics is not None:
        conn.execute(
            "INSERT INTO stats_cache VALUES (?, ?, ?)",
            (ranker_metrics_key(user_id, None), json.dumps(metrics), 0.0),
        )
    conn.commit()
    return conn


@pytest.fixture()
def client():
    app = create_app()
    app.dependency_overrides[get_optional_user] = lambda: CurrentUser(
        user_id="test", edition_authenticated=True
    )
    yield TestClient(app)
    app.dependency_overrides.clear()


def _client_for(user):
    """Build a (TestClient, app) whose get_optional_user yields ``user``."""
    app = create_app()
    app.dependency_overrides[get_optional_user] = lambda: user
    return TestClient(app), app


def test_untrained_reports_not_trained(client):
    conn = _db(embedded=4, scored=0, metrics=None)
    with mock.patch("api.routers.ranker.get_db", lambda: _cm(conn)):
        resp = client.get("/api/ranker/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["trained"] is False
    assert body["coverage"] == 0.0
    assert body["comparison_count"] == 0


def test_trained_surfaces_metrics_and_coverage(client):
    metrics = {
        "trained": True, "gated": False, "comparison_count": 40,
        "cv_accuracy": 62.0, "baseline_accuracy": 55.0, "improvement_pp": 7.0,
    }
    conn = _db(embedded=4, scored=2, metrics=metrics)
    with mock.patch("api.routers.ranker.get_db", lambda: _cm(conn)):
        resp = client.get("/api/ranker/status")
    body = resp.json()
    assert body["trained"] is True
    assert body["coverage"] == 0.5  # 2 scored / 4 embedded
    assert body["comparison_count"] == 40
    assert body["cv_accuracy"] == 62.0
    assert body["baseline_accuracy"] == 55.0


def test_user_scope_reads_per_user_key_and_coverage():
    """A superadmin (allowed to read any scope) reads alice's per-user snapshot."""
    metrics = {
        "trained": True, "gated": False, "comparison_count": 25,
        "cv_accuracy": 60.0, "baseline_accuracy": 55.0, "improvement_pp": 5.0,
    }
    conn = _db(embedded=4, scored=3, metrics=metrics, user_id="alice")
    sa = CurrentUser(user_id="root", role="superadmin", edition_authenticated=True)
    client_sa, app = _client_for(sa)
    try:
        with mock.patch("api.routers.ranker.get_db", lambda: _cm(conn)):
            user_body = client_sa.get("/api/ranker/status?user=alice").json()
            global_body = client_sa.get("/api/ranker/status").json()
    finally:
        app.dependency_overrides.clear()
    # ?user=alice reads alice's per-user snapshot + coverage (3 scored / 4 embedded)
    assert user_body["trained"] is True
    assert user_body["coverage"] == 0.75
    assert user_body["comparison_count"] == 25
    # Global scope on the same DB sees no NULL-user rows -> untrained, 0 coverage
    assert global_body["trained"] is False
    assert global_body["coverage"] == 0.0


# --- F6': ?user= scope is restricted to the caller (unless superadmin) ---

def test_cross_user_scope_denied():
    """A non-superadmin reading another user's scope is refused with 403."""
    conn = _db(embedded=4, scored=3, metrics=None, user_id="alice")
    bob = CurrentUser(user_id="bob", role="user")
    client_bob, app = _client_for(bob)
    try:
        with mock.patch("api.routers.ranker.get_db", lambda: _cm(conn)):
            resp = client_bob.get("/api/ranker/status?user=alice")
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 403


def test_own_scope_allowed():
    """A user may read their own per-user scope."""
    metrics = {"trained": True, "gated": False, "comparison_count": 25}
    conn = _db(embedded=4, scored=3, metrics=metrics, user_id="alice")
    alice = CurrentUser(user_id="alice", role="user")
    client_alice, app = _client_for(alice)
    try:
        with mock.patch("api.routers.ranker.get_db", lambda: _cm(conn)):
            resp = client_alice.get("/api/ranker/status?user=alice")
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 200
    assert resp.json()["coverage"] == 0.75


def test_anonymous_scope_denied():
    """An anonymous caller cannot request an explicit user scope."""
    conn = _db(embedded=4, scored=3, metrics=None, user_id="alice")
    client_anon, app = _client_for(None)
    try:
        with mock.patch("api.routers.ranker.get_db", lambda: _cm(conn)):
            resp = client_anon.get("/api/ranker/status?user=alice")
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 403


def test_no_scope_global_default_unchanged():
    """No ?user= keeps the global pooled default, open to any caller."""
    conn = _db(embedded=4, scored=0, metrics=None)
    client_anon, app = _client_for(None)
    try:
        with mock.patch("api.routers.ranker.get_db", lambda: _cm(conn)):
            resp = client_anon.get("/api/ranker/status")
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 200
    assert resp.json()["trained"] is False


class TestEmbeddedCountIsNotRescanned:
    """``embedded`` is counted once per embedding revision, never once per request."""

    COUNT = "SELECT COUNT(*) FROM photos"

    @pytest.fixture()
    def library(self, tmp_path, client):
        """``(status, execute, statements)`` over a real schema: one connection per request, like the app."""
        path = str(tmp_path / "library.db")
        init_database(path)
        statements = []

        def execute(sql, params=()):
            with closing(sqlite3.connect(path)) as conn:
                conn.execute(sql, params)
                conn.commit()

        def connect():
            conn = sqlite3.connect(path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.set_trace_callback(statements.append)
            return closing(conn)

        def status():
            statements.clear()
            with mock.patch("api.routers.ranker.get_db", connect):
                response = client.get("/api/ranker/status")
            assert response.status_code == 200, response.text
            return response.json()

        for index in range(3):
            execute("INSERT INTO photos (path, filename, clip_embedding) VALUES (?, ?, ?)",
                    (f"/{index}.jpg", f"{index}.jpg", b"emb"))
        execute("INSERT INTO photos (path, filename) VALUES ('/bare.jpg', 'bare.jpg')")
        return status, execute, statements

    def _counted(self, statements):
        return any(statement.startswith(self.COUNT) for statement in statements)

    def test_a_second_request_does_not_count_the_photos_again(self, library):
        status, execute, statements = library
        assert status()["embedded"] == 3
        assert self._counted(statements)
        # A commit that touches no embedding, such as a culling confirm, keeps the count.
        execute("UPDATE photos SET is_rejected = 1 WHERE path = '/0.jpg'")
        assert status()["embedded"] == 3
        assert not self._counted(statements)

    @pytest.mark.parametrize("sql, expected", [
        ("INSERT INTO photos (path, filename, clip_embedding) VALUES ('/new.jpg', 'new.jpg', x'01')", 4),
        ("INSERT OR REPLACE INTO photos (path, filename) VALUES ('/0.jpg', '0.jpg')", 2),
        ("DELETE FROM photos WHERE path = '/0.jpg'", 2),
        ("UPDATE photos SET clip_embedding = NULL WHERE path = '/0.jpg'", 2),
        ("UPDATE photos SET clip_embedding = x'01' WHERE path = '/bare.jpg'", 4),
    ])
    def test_every_embedding_change_is_counted(self, library, sql, expected):
        status, execute, _ = library
        assert status()["embedded"] == 3
        execute(sql)
        assert status()["embedded"] == expected

    @pytest.mark.parametrize("untrack", [
        # Later changes no longer move the revision, so nothing says the stored count is still right.
        ("DROP TRIGGER embedding_cache_photos_update",),
        # Rebuilt without its triggers, changed, then tracked again under the same revision.
        ("DROP TRIGGER embedding_cache_photos_update", "UPDATE photos SET clip_embedding = NULL WHERE path = '/1.jpg'",
         "CREATE TRIGGER embedding_cache_photos_update AFTER UPDATE OF path, clip_embedding ON photos BEGIN "
         "UPDATE embedding_cache_revision SET revision = lower(hex(randomblob(16))) WHERE id = 1; END"),
    ])
    def test_a_count_whose_tracking_was_interrupted_is_not_reused(self, library, untrack):
        status, execute, _ = library
        assert status()["embedded"] == 3
        for sql in untrack:
            execute(sql)
        if len(untrack) == 1:
            execute("UPDATE photos SET clip_embedding = NULL WHERE path = '/1.jpg'")
        assert status()["embedded"] == 2
        execute("UPDATE photos SET clip_embedding = NULL WHERE path = '/2.jpg'")
        assert status()["embedded"] == 1

    def test_an_unreadable_cached_value_is_recounted(self, library):
        status, execute, _ = library
        status()
        execute("UPDATE stats_cache SET value = 'not json' WHERE key = ?", (EMBEDDED_COUNT_KEY,))
        assert status()["embedded"] == 3

    def test_a_read_only_database_still_answers(self, library, tmp_path, client):
        def read_only():
            conn = sqlite3.connect(f"file:{tmp_path / 'library.db'}?mode=ro", uri=True, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            return closing(conn)

        with mock.patch("api.routers.ranker.get_db", read_only):
            response = client.get("/api/ranker/status")
        assert response.status_code == 200, response.text
        assert response.json()["embedded"] == 3
