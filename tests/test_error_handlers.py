"""Tests for cross-cutting error handling and request logging (api/__init__.py).

These exercise RequestLoggingMiddleware and the global exception handlers on a
throwaway app — no database, auth, or shared fixtures involved.
"""

import logging
import time

import pytest
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient

from api import (
    RequestLoggingMiddleware,
    database_error_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from utils.exit_codes import LIBRARY_LOCK_HELD_EXIT_CODE


def _make_app(slow_request_ms=1000):
    """Build a minimal app wired with the logging middleware + exception handlers."""
    app = FastAPI()
    app.add_middleware(RequestLoggingMiddleware, slow_request_ms=slow_request_ms)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)

    @app.get("/fast")
    def fast():
        return {"ok": True}

    @app.get("/slow")
    def slow():
        time.sleep(0.1)
        return {"ok": True}

    @app.get("/typed")
    def typed(n: int):
        return {"n": n}

    @app.get("/boom")
    def boom():
        raise RuntimeError("kaboom")

    return app


class TestRequestLogging:
    def test_slow_request_logs_warning(self, caplog):
        client = TestClient(_make_app(slow_request_ms=10))
        with caplog.at_level(logging.INFO, logger="api"):
            resp = client.get("/slow")
        assert resp.status_code == 200
        slow = [r for r in caplog.records
                if r.levelno == logging.WARNING and "SLOW" in r.getMessage()]
        assert slow, "a slow request should log a WARNING with a SLOW marker"

    def test_fast_request_does_not_log_warning(self, caplog):
        client = TestClient(_make_app(slow_request_ms=5000))
        with caplog.at_level(logging.INFO, logger="api"):
            resp = client.get("/fast")
        assert resp.status_code == 200
        assert not [r for r in caplog.records
                    if r.name == "api" and r.levelno >= logging.WARNING]

    def test_failed_request_is_access_logged(self, caplog):
        # A request whose handler raises must still produce an access-log line —
        # the middleware logs in a finally block, not after a successful return.
        client = TestClient(_make_app(), raise_server_exceptions=False)
        with caplog.at_level(logging.INFO, logger="api"):
            resp = client.get("/boom")
        assert resp.status_code == 500
        access = [r for r in caplog.records
                  if r.name == "api" and "/boom" in r.getMessage() and "500" in r.getMessage()]
        assert access, "a failed request must still produce an access-log line"

    def test_static_asset_request_is_not_logged(self, caplog):
        # The middleware deliberately skips access-logging for static assets to
        # cut noise — a request under /assets/ must produce no access-log line.
        app = _make_app()

        @app.get("/assets/app.js")
        def asset():
            return {"ok": True}

        client = TestClient(app)
        with caplog.at_level(logging.INFO, logger="api"):
            resp = client.get("/assets/app.js")
        assert resp.status_code == 200
        assert not [r for r in caplog.records
                    if r.name == "api" and "/assets/app.js" in r.getMessage()]

    def test_zero_threshold_disables_slow_warning(self, caplog):
        # slow_request_ms=0 disables the SLOW escalation (documented behaviour):
        # even a genuinely slow request stays at INFO, never WARNING.
        client = TestClient(_make_app(slow_request_ms=0))
        with caplog.at_level(logging.INFO, logger="api"):
            resp = client.get("/slow")
        assert resp.status_code == 200
        assert not [r for r in caplog.records
                    if r.name == "api" and r.levelno >= logging.WARNING]
        assert [r for r in caplog.records
                if r.name == "api" and r.levelno == logging.INFO and "/slow" in r.getMessage()]


class TestExceptionHandlers:
    def test_validation_error_returns_422_and_logs(self, caplog):
        client = TestClient(_make_app())
        with caplog.at_level(logging.WARNING, logger="api"):
            resp = client.get("/typed", params={"n": "not-an-int"})
        assert resp.status_code == 422
        assert "detail" in resp.json()
        assert [r for r in caplog.records
                if r.levelno == logging.WARNING and "422" in r.getMessage()]

    def test_unhandled_error_returns_clean_json_500(self, caplog):
        client = TestClient(_make_app(), raise_server_exceptions=False)
        with caplog.at_level(logging.ERROR, logger="api"):
            resp = client.get("/boom")
        assert resp.status_code == 500
        assert resp.json() == {"detail": "Internal server error"}
        assert [r for r in caplog.records if r.levelno == logging.ERROR]


class TestNumberOutOfRange:
    @pytest.mark.parametrize("method, route", [
        ("GET", "/api/albums?page={n}"),
        ("GET", "/api/albums/{n}"),
        ("POST", "/api/albums/{n}/export"),
        ("GET", "/api/comparison/history?offset={n}"),  # a route that raises HTTPException(500) itself
        ("GET", "/api/shared/album/{n}?token=x"),
        ("GET", "/api/shared/album/{n}/photo?asset_id=x&token=x"),
        ("GET", "/api/shared/album/{n}/media/thumbnail?asset_id=x&token=x"),
        ("GET", "/api/shared/album/{n}/media/image?asset_id=x&token=x"),
        ("GET", "/api/shared/album/{n}/media/download?asset_id=x&token=x"),
        *(("GET", f"/api/photos?{name}={{n}}") for name in (
            "album_id", "min_iso", "max_iso", "min_face_count", "max_face_count", "min_star_rating")),
    ])
    def test_a_number_sqlite_cannot_store_is_a_422(self, edition_client, caplog, method, route):
        body = {"target_dir": "/x"} if method == "POST" else None
        with caplog.at_level(logging.WARNING, logger="api"):
            resp = edition_client.request(method, route.format(n=2**63), json=body)
        assert (resp.status_code, resp.json()) == (422, {"detail": "A number in the request is out of range"})
        # A busy machine also logs the request itself as slow.
        records = [r for r in caplog.records if r.name == "api" and not r.getMessage().startswith("SLOW")]
        assert [(r.levelno, r.exc_info) for r in records] == [(logging.WARNING, None)]

    def test_another_overflow_is_still_a_500(self, caplog):
        app = _make_app()
        app.add_exception_handler(OverflowError, database_error_handler)

        @app.get("/float")
        def too_large_for_a_float():
            return float(10**400)

        with caplog.at_level(logging.ERROR, logger="api"):
            resp = TestClient(app).get("/float")
        assert (resp.status_code, resp.json()) == (500, {"detail": "Internal server error"})
        assert [r.exc_info[0] for r in caplog.records if r.exc_info] == [OverflowError]


class TestLibraryBusy:
    """A busy/locked database escaping ANY route is a 503 ``library_busy``.

    Driven through the real app against the shared session database while a second
    connection holds its write lock, with the request connections' busy_timeout cut
    to 0.1 s so the lock error arrives quickly. The default TestClient re-raises an
    exception that reaches Starlette's ServerErrorMiddleware (the path that logs
    "Exception in ASGI application"), so a 503 here also proves it never got there.
    """

    @staticmethod
    def _client(monkeypatch):
        import api.database as api_database
        from api import create_app
        from api.auth import (
            CurrentUser, get_optional_user, require_auth, require_authenticated, require_edition,
        )
        real_apply = api_database.apply_pragmas

        def short_busy_timeout(conn, *args, **kwargs):
            real_apply(conn, *args, **kwargs)
            conn.execute("PRAGMA busy_timeout = 100")

        monkeypatch.setattr(api_database, "apply_pragmas", short_busy_timeout)
        app = create_app()
        user = CurrentUser(user_id="test", role="admin", edition_authenticated=True)
        for dep in (require_edition, require_authenticated, require_auth, get_optional_user):
            app.dependency_overrides[dep] = lambda u=user: u
        return TestClient(app)

    @staticmethod
    def _write_locked():
        import contextlib
        import os
        import sqlite3

        @contextlib.contextmanager
        def held():
            conn = sqlite3.connect(os.environ["DB_PATH"], isolation_level=None)
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield
            finally:
                conn.execute("ROLLBACK")
                conn.close()
        return held()

    @staticmethod
    def _assert_busy(resp):
        assert resp.status_code == 503, resp.text
        assert resp.json() == {"detail": "library_busy"}
        assert resp.headers["Retry-After"] == "5"

    def test_an_undecorated_write_route_answers_503_with_one_warning(self, monkeypatch, caplog):
        """POST /api/albums has no retry decorator and no try: the raw lock error."""
        client = self._client(monkeypatch)
        client.get("/ready")  # warm the schema caches before the lock is taken (/health skips it)
        caplog.clear()
        with self._write_locked(), caplog.at_level(logging.INFO, logger="api"):
            resp = client.post("/api/albums", json={"name": "busy-probe"})
        self._assert_busy(resp)
        busy = [r for r in caplog.records if "library_busy" in r.getMessage()]
        assert len(busy) == 1 and busy[0].levelno == logging.WARNING
        assert busy[0].exc_info is None, "a refused write is not a fault: no traceback"
        assert not [r for r in caplog.records if r.levelno >= logging.ERROR]

    def test_a_route_that_wraps_the_lock_error_in_a_500_answers_503(self, monkeypatch):
        """POST /api/persons catches sqlite3.Error and raises HTTPException(500)."""
        client = self._client(monkeypatch)
        with self._write_locked():
            resp = client.post("/api/persons", json={"name": "busy-probe"})
        self._assert_busy(resp)

    def test_a_retried_write_route_answers_503(self, monkeypatch, seeded_photos):
        client = self._client(monkeypatch)
        with self._write_locked():
            resp = client.post("/api/photo/set_rating",
                               json={"photo_path": seeded_photos[0]["path"], "rating": 4})
        self._assert_busy(resp)

    @pytest.mark.parametrize("path, body", [
        ("/api/recalculate", None),
        ("/api/stats/categories/recompute", {"category": "portrait"}),
    ])
    @pytest.mark.parametrize("returncode, status", [
        (LIBRARY_LOCK_HELD_EXIT_CODE, 503),  # another job holds the library lock
        (1, 500),  # any other failure of the child
    ])
    def test_a_facet_child_refused_by_the_library_lock_answers_busy(
            self, monkeypatch, path, body, returncode, status):
        """The lock is the source of truth: another worker's index build, a scan or
        a CLI recompute holds it while this process reports nothing building."""
        import asyncio

        class Child:
            def __init__(self):
                self.returncode = returncode

            async def communicate(self):
                return b"", b"A scan is already running"

        async def spawn(*args, **kwargs):
            return Child()

        monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
        resp = self._client(monkeypatch).post(path, json=body)
        if status == 503:
            self._assert_busy(resp)
        else:
            assert resp.status_code == 500, resp.text
            assert resp.json()["detail"] != "library_busy"

    @pytest.mark.parametrize("path, body", [
        ("/api/recalculate", None),
        ("/api/stats/categories/recompute", {"category": "portrait"}),
    ])
    def test_a_facet_child_is_not_spawned_during_the_index_build(self, monkeypatch, path, body):
        """The build holds facet.LibraryLock: a child spawned now fails on it (500)."""
        import asyncio
        from api import schema_startup
        spawned = []

        async def no_spawn(*args, **kwargs):
            spawned.append(args)
            raise AssertionError("spawned a facet.py child during the index build")

        monkeypatch.setattr(asyncio, "create_subprocess_exec", no_spawn)
        schema_startup._set_status(state=schema_startup.STATE_BUILDING, done=1, total=8)
        resp = self._client(monkeypatch).post(path, json=body)
        self._assert_busy(resp)
        assert spawned == []

    @pytest.mark.parametrize("message", [
        "database table is locked", "database schema is locked: main",
    ])
    def test_a_locked_table_or_schema_is_still_a_500(self, message):
        """SQLITE_LOCKED is a conflict inside one connection, not another writer."""
        import sqlite3
        from fastapi import HTTPException
        from starlette.exceptions import HTTPException as StarletteHTTPException
        from api import http_error_handler
        app = _make_app()
        app.add_exception_handler(sqlite3.OperationalError, database_error_handler)
        app.add_exception_handler(StarletteHTTPException, http_error_handler)

        @app.get("/raw")
        def raw():
            raise sqlite3.OperationalError(message)

        @app.get("/wrapped")
        def wrapped():
            try:
                raise sqlite3.OperationalError(message)
            except sqlite3.Error as ex:
                raise HTTPException(status_code=500, detail="Failed") from ex

        client = TestClient(app)
        assert client.get("/raw").status_code == 500
        assert client.get("/wrapped").status_code == 500

    def test_a_non_lock_operational_error_is_still_a_500(self, caplog):
        import sqlite3
        app = _make_app()
        app.add_exception_handler(sqlite3.OperationalError, database_error_handler)

        @app.get("/schema-fault")
        def schema_fault():
            raise sqlite3.OperationalError("no such column: sharpness")

        with caplog.at_level(logging.ERROR, logger="api"):
            resp = TestClient(app).get("/schema-fault")
        assert resp.status_code == 500
        assert resp.json() == {"detail": "Internal server error"}
        assert [r for r in caplog.records if r.levelno == logging.ERROR]
