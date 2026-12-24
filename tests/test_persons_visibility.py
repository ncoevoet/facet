"""Multi-user directory isolation on the persons list surface (F4').

``/api/persons`` and ``/api/persons/needs_naming`` used to expose every person
cluster globally, leaking foreign users' photo paths. These tests pin that in
multi-user mode the lists only surface persons that have at least one face in a
photo within the caller's directories.
"""

import sqlite3
from contextlib import asynccontextmanager, contextmanager
from unittest import mock

import aiosqlite
import pytest
from fastapi.testclient import TestClient

from api import create_app
from api.auth import CurrentUser, require_authenticated, require_edition
from db.schema import init_database
from tests.conftest import insert_photo

_HELPERS = "api.db_helpers"

ALICE_PHOTO = "/photos/alice/a.jpg"
BOB_PHOTO = "/photos/bob/b.jpg"

_SCHEMA = """
    CREATE TABLE photos (path TEXT PRIMARY KEY, eye_sharpness REAL, face_quality REAL);
    CREATE TABLE persons (id INTEGER PRIMARY KEY, name TEXT, representative_face_id INTEGER,
                          face_count INTEGER, is_hidden INTEGER DEFAULT 0,
                          face_thumbnail BLOB, auto_clustered INTEGER DEFAULT 0);
    CREATE TABLE faces (id INTEGER PRIMARY KEY, photo_path TEXT, person_id INTEGER);
"""


@pytest.fixture()
def db_path(tmp_path):
    path = str(tmp_path / "persons_vis.db")
    conn = sqlite3.connect(path)
    conn.executescript(_SCHEMA)
    conn.executemany("INSERT INTO photos VALUES (?, ?, ?)",
                     [(ALICE_PHOTO, 8.0, 7.0), (BOB_PHOTO, 8.0, 7.0)])
    conn.executemany(
        "INSERT INTO persons (id, name, representative_face_id, face_count, "
        "is_hidden, auto_clustered) VALUES (?, ?, ?, ?, 0, ?)",
        [
            (1, "Alice", 1, 1, 0),
            (2, "Bob", 2, 1, 0),
            (3, None, 3, 5, 1),   # unnamed auto-cluster in Alice's dir
            (4, None, 4, 5, 1),   # unnamed auto-cluster in Bob's dir
        ],
    )
    conn.executemany(
        "INSERT INTO faces VALUES (?, ?, ?)",
        [(1, ALICE_PHOTO, 1), (2, BOB_PHOTO, 2),
         (3, ALICE_PHOTO, 3), (4, BOB_PHOTO, 4)],
    )
    conn.commit()
    conn.close()
    return path


def _async_factory(db_path):
    @asynccontextmanager
    async def factory():
        c = await aiosqlite.connect(db_path)
        c.row_factory = aiosqlite.Row
        try:
            yield c
        finally:
            await c.close()
    return factory


def _client(db_path, user):
    dirs = {"alice": ["/photos/alice"], "bob": ["/photos/bob"]}
    app = create_app()
    app.dependency_overrides[require_authenticated] = lambda: user
    patches = [
        mock.patch("api.routers.persons.get_async_db", _async_factory(db_path)),
        mock.patch(f"{_HELPERS}.is_multi_user_enabled", return_value=True),
        mock.patch(f"{_HELPERS}.get_user_directories",
                   side_effect=lambda uid: dirs.get(uid, [])),
    ]
    for p in patches:
        p.start()
    return TestClient(app), app, patches


def _teardown(app, patches):
    for p in patches:
        p.stop()
    app.dependency_overrides.clear()


class TestPersonsListIsolation:
    def test_alice_sees_only_own_persons(self, db_path):
        alice = CurrentUser(user_id="alice", role="user")
        client, app, patches = _client(db_path, alice)
        try:
            resp = client.get("/api/persons")
        finally:
            _teardown(app, patches)
        assert resp.status_code == 200
        ids = {p["id"] for p in resp.json()["persons"]}
        assert ids == {1, 3}

    def test_bob_sees_only_own_persons(self, db_path):
        bob = CurrentUser(user_id="bob", role="user")
        client, app, patches = _client(db_path, bob)
        try:
            resp = client.get("/api/persons")
        finally:
            _teardown(app, patches)
        assert resp.status_code == 200
        ids = {p["id"] for p in resp.json()["persons"]}
        assert ids == {2, 4}


def _sync_factory(db_path):
    @contextmanager
    def factory():
        c = sqlite3.connect(db_path)
        c.row_factory = sqlite3.Row
        try:
            yield c
        finally:
            c.close()
    return factory


def _write_client(db_path, user):
    dirs = {"alice": ["/photos/alice"], "bob": ["/photos/bob"]}
    app = create_app()
    app.dependency_overrides[require_edition] = lambda: user
    patches = [
        mock.patch("api.routers.persons.get_db", _sync_factory(db_path)),
        mock.patch(f"{_HELPERS}.is_multi_user_enabled", return_value=True),
        mock.patch(f"{_HELPERS}.get_user_directories",
                   side_effect=lambda uid: dirs.get(uid, [])),
    ]
    for p in patches:
        p.start()
    return TestClient(app), app, patches


def _person_exists(db_path, person_id):
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute("SELECT 1 FROM persons WHERE id = ?", (person_id,)).fetchone()
        return row is not None
    finally:
        conn.close()


class TestPersonsWriteIsolation:
    def test_alice_cannot_merge_bobs_person_in_a_batch(self, db_path):
        alice = CurrentUser(user_id="alice", role="admin")
        client, app, patches = _write_client(db_path, alice)
        pair = {"source_id": 2, "target_id": 1}
        try:
            resp = client.post("/api/persons/merge_batch", json={"merges": [pair]})
        finally:
            _teardown(app, patches)
        assert resp.status_code == 200, resp.text
        assert resp.json()["merged_count"] == 0
        assert resp.json()["skipped"] == [pair]
        assert _person_exists(db_path, 2)

    def test_alice_cannot_delete_bobs_person(self, db_path):
        alice = CurrentUser(user_id="alice", role="admin")
        client, app, patches = _write_client(db_path, alice)
        try:
            resp = client.post("/api/persons/2/delete")
        finally:
            _teardown(app, patches)
        assert resp.status_code == 404
        assert _person_exists(db_path, 2)

    def test_alice_can_delete_own_person(self, db_path):
        alice = CurrentUser(user_id="alice", role="admin")
        client, app, patches = _write_client(db_path, alice)
        try:
            resp = client.post("/api/persons/1/delete")
        finally:
            _teardown(app, patches)
        assert resp.status_code == 200
        assert not _person_exists(db_path, 1)

    def test_alice_cannot_rename_bobs_person(self, db_path):
        alice = CurrentUser(user_id="alice", role="admin")
        client, app, patches = _write_client(db_path, alice)
        try:
            resp = client.post("/api/persons/2/rename", json={"name": "Mallory"})
        finally:
            _teardown(app, patches)
        assert resp.status_code == 404

    def test_alice_cannot_merge_across_directories(self, db_path):
        alice = CurrentUser(user_id="alice", role="admin")
        client, app, patches = _write_client(db_path, alice)
        try:
            resp = client.post("/api/persons/merge/1/2")
        finally:
            _teardown(app, patches)
        assert resp.status_code == 404
        assert _person_exists(db_path, 1)
        assert _person_exists(db_path, 2)

    def test_a_merge_names_no_refused_person_alice_cannot_see(self, tmp_path):
        path = str(tmp_path / "full.db")
        init_database(path)
        kept, folded, own, foreign = 1, 2, 3, 4
        conn = sqlite3.connect(path)
        for name, person_id in (("/photos/alice/a.jpg", kept), ("/photos/alice/b.jpg", folded),
                                ("/photos/alice/c.jpg", own), (BOB_PHOTO, foreign)):
            insert_photo(conn, {"path": name, "filename": name.rsplit("/", 1)[1]})
            conn.execute("INSERT INTO persons (id, face_count) VALUES (?, 1)", (person_id,))
            conn.execute("INSERT INTO faces (photo_path, face_index, person_id, embedding) VALUES (?, 0, ?, ?)",
                         (name, person_id, bytes(2048)))
        conn.executemany("INSERT INTO rejected_merge_suggestions (person_a_id, person_b_id) VALUES (?, ?)",
                         [(kept, own), (kept, foreign)])
        conn.commit()
        conn.close()
        client, app, patches = _write_client(path, CurrentUser(user_id="alice", role="admin"))
        try:
            resp = client.post("/api/persons/merge", json={"source_id": folded, "target_id": kept})
        finally:
            _teardown(app, patches)
        assert resp.status_code == 200, resp.text
        assert resp.json()["rejected_ids"] == [own]

    def test_alice_cannot_hide_bobs_person(self, db_path):
        alice = CurrentUser(user_id="alice", role="admin")
        client, app, patches = _write_client(db_path, alice)
        try:
            resp = client.post("/api/persons/2/hide")
        finally:
            _teardown(app, patches)
        assert resp.status_code == 404


class TestNeedsNamingIsolation:
    def test_alice_needs_naming_scoped(self, db_path):
        alice = CurrentUser(user_id="alice", role="user")
        client, app, patches = _client(db_path, alice)
        try:
            resp = client.get("/api/persons/needs_naming", params={"min_faces": 1})
        finally:
            _teardown(app, patches)
        assert resp.status_code == 200
        ids = {p["id"] for p in resp.json()["persons"]}
        assert ids == {3}
