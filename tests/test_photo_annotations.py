"""Plugin-written photo annotations: the side table, the helper, the endpoint, the export merge."""

import json
import sqlite3
from io import BytesIO
from unittest import mock

import pytest
from PIL import Image

from db.annotations import (MAX_ITEMS, MAX_PAYLOAD_BYTES, AnnotationError, delete_annotation,
                            list_annotations, upsert_annotation, validate_payload)
from db.maintenance import delete_photo_rows, export_viewer_db
from db.schema import init_database
from db.thumbnails import move_pending, upgrade_library
from tests._released_library import connect, make_released_library, photo_path
from tests.conftest import _TEST_DB_FILE, insert_photo

PREFIX = "/photo-annotations-test/"


def _nested(depth):
    value = []
    for _ in range(depth):
        value = [value]
    return value


def _payload(**over):
    payload = {
        "version": 1, "source": "sky-labels", "title": "Sky annotations",
        "image": {"width": 6000, "height": 4000},
        "legend": "test legend",
        "groups": [{"id": "planet", "label": "Planets", "default": True},
                   {"id": "star", "label": "Stars", "default": False}],
        "metrics": [{"key": "mag", "label": "Max magnitude", "min": -5, "max": 8,
                     "step": 0.5, "default": 6, "direction": "max"}],
        "score": {"label": "Confidence", "min": 0, "max": 100, "default": 65},
        "items": [
            {"id": "uranus", "label": "Uranus", "group": "planet", "score": 100,
             "shape": "point", "x": 10.5, "y": 20, "r": 18, "values": {"mag": 5.6}},
            {"id": "m45", "label": "M45", "group": "planet", "score": 99,
             "shape": "circle", "x": 400, "y": 180, "r": 220},
            {"id": "orion", "label": "Orion", "group": "planet", "score": 100,
             "shape": "lines", "segments": [[[1, 2], [3, 4]]], "label_at": [2, 3]},
        ],
    }
    payload.update(over)
    return payload


# --- helper -------------------------------------------------------------------

class TestValidate:
    def test_accepts_the_spec_example_and_returns_compact_json(self):
        text = validate_payload(_payload())
        assert json.loads(text)["items"][0]["label"] == "Uranus"
        assert ", " not in text

    def test_accepts_json_text(self):
        assert json.loads(validate_payload(json.dumps(_payload())))["version"] == 1

    def test_keeps_unknown_fields(self):
        assert json.loads(validate_payload(_payload(extra={"a": 1})))["extra"] == {"a": 1}

    @pytest.mark.parametrize("over", [
        {"version": 2}, {"version": "1"}, {"image": {"width": 0, "height": 10}},
        {"image": None}, {"items": {}}, {"groups": "x"}, {"metrics": [{"key": "m"}]},
        {"score": {"min": "a", "max": 1}},
        {"items": [{"id": "a", "label": "A", "group": "planet", "shape": "blob", "x": 1, "y": 1}]},
        {"items": [{"id": "a", "label": "A", "group": "planet", "shape": "point", "x": 1}]},
        {"items": [{"id": "a", "label": "A", "group": "planet", "shape": "circle", "x": 1, "y": 1, "r": 0}]},
        {"items": [{"id": "a", "label": "A", "group": "planet", "shape": "lines", "segments": [[[1, 2]]]}]},
        {"items": [{"id": "a", "label": "", "group": "planet", "shape": "point", "x": 1, "y": 1}]},
        {"items": [{"id": "a", "label": "A", "group": "planet", "shape": "point", "x": 1, "y": 1,
                    "values": {"mag": "bright"}}]},
        {"items": [{"id": "a", "label": "A", "group": "planet", "shape": "point", "x": float("nan"), "y": 1}]},
        {"title": "\ud800"},  # a lone surrogate has no UTF-8 form
        {"extra": {1, 2}},  # a value JSON has no form for
        {"extra": _nested(100)},  # stored, it could not be answered by the API
        {"extra": _nested(100_000)},
    ])
    def test_rejects_a_bad_payload(self, over):
        with pytest.raises(AnnotationError):
            validate_payload(_payload(**over))

    def test_rejects_invalid_json_text(self):
        with pytest.raises(AnnotationError):
            validate_payload("{not json")

    def test_rejects_a_payload_over_the_size_cap(self):
        with pytest.raises(AnnotationError, match="exceeds"):
            validate_payload(_payload(legend="x" * (MAX_PAYLOAD_BYTES + 1)))

    def test_rejects_more_than_max_items(self):
        items = [{"id": str(i), "label": "a", "group": "star", "shape": "point", "x": 1, "y": 1}
                 for i in range(MAX_ITEMS + 1)]
        validate_payload(_payload(items=items[:MAX_ITEMS]))
        with pytest.raises(AnnotationError, match=f"more than {MAX_ITEMS} items"):
            validate_payload(_payload(items=items))


@pytest.fixture()
def db(tmp_path):
    path = str(tmp_path / "lib.db")
    init_database(path)
    conn = sqlite3.connect(path)
    conn.executemany("INSERT INTO photos (path, filename) VALUES (?, ?)",
                     [("/p/a.jpg", "a.jpg"), ("/p/b.jpg", "b.jpg")])
    conn.commit()
    yield conn
    conn.close()


class TestHelper:
    def test_upsert_replaces_the_same_source_and_keeps_others(self, db):
        upsert_annotation(db, "/p/a.jpg", "sky-labels", _payload(title="first"))
        upsert_annotation(db, "/p/a.jpg", "other", _payload(source="other"))
        upsert_annotation(db, "/p/a.jpg", "sky-labels", _payload(title="second"))
        rows = list_annotations(db, "/p/a.jpg")
        assert [r[0] for r in rows] == ["other", "sky-labels"]
        assert json.loads(rows[1][1])["title"] == "second"
        assert list_annotations(db, "/p/a.jpg", "sky-labels") == rows[1:]

    @pytest.mark.parametrize("as_text", [False, True])
    def test_a_payload_that_names_another_source_is_refused(self, db, as_text):
        payload = json.dumps(_payload()) if as_text else _payload()
        with pytest.raises(AnnotationError, match="payload.source is 'sky-labels', but .* 'other'"):
            upsert_annotation(db, "/p/a.jpg", "other", payload)
        assert list_annotations(db, "/p/a.jpg") == []

    def test_a_payload_without_its_own_source_is_stored(self, db):
        payload = _payload()
        del payload["source"]
        upsert_annotation(db, "/p/a.jpg", "other", payload)
        assert [source for source, _ in list_annotations(db, "/p/a.jpg")] == ["other"]

    def test_json_text_nested_beyond_the_parser_is_refused(self):
        with pytest.raises(AnnotationError):
            validate_payload('{"version": 1, "extra": ' + "[" * 100_000 + "]" * 100_000 + "}")

    def test_ordinary_unknown_fields_are_kept(self):
        assert json.loads(validate_payload(_payload(extra=_nested(20))))["extra"] == _nested(20)

    def test_a_photo_deleted_just_before_the_insert_leaves_no_orphan(self, db):
        class DeletesFirst:
            """The photo goes away after any earlier check, right before the INSERT runs."""

            def execute(self, sql, *args):
                if sql.lstrip().upper().startswith("INSERT"):
                    db.execute("DELETE FROM photos WHERE path = '/p/a.jpg'")
                return db.execute(sql, *args)

        db.execute("PRAGMA foreign_keys = OFF")
        with pytest.raises(LookupError):
            upsert_annotation(DeletesFirst(), "/p/a.jpg", "sky-labels", _payload())
        assert db.execute("SELECT COUNT(*) FROM photo_annotations").fetchone()[0] == 0

    def test_unknown_photo_is_refused(self, db):
        with pytest.raises(LookupError):
            upsert_annotation(db, "/p/missing.jpg", "sky-labels", _payload())

    @pytest.mark.parametrize("source", ["", "Sky", "a b", "x" * 65, None, "../x", "sky\n", "x" * 64 + "\n"])
    def test_bad_source_is_refused(self, db, source):
        with pytest.raises(AnnotationError):
            upsert_annotation(db, "/p/a.jpg", source, _payload())

    def test_delete(self, db):
        upsert_annotation(db, "/p/a.jpg", "sky-labels", _payload())
        assert delete_annotation(db, "/p/a.jpg", "sky-labels") is True
        assert delete_annotation(db, "/p/a.jpg", "sky-labels") is False
        assert list_annotations(db, "/p/a.jpg") == []


# --- photo delete / path move -------------------------------------------------

class TestFollowsThePhoto:
    @pytest.mark.parametrize("fk", ["ON", "OFF"])
    def test_photo_delete_removes_the_rows(self, db, fk):
        upsert_annotation(db, "/p/a.jpg", "sky-labels", _payload())
        db.commit()
        db.execute(f"PRAGMA foreign_keys = {fk}")
        db.execute("DELETE FROM photos WHERE path = ?", ("/p/a.jpg",))
        assert db.execute("SELECT COUNT(*) FROM photo_annotations").fetchone()[0] == 0

    def test_delete_photo_rows_cascades(self, db):
        upsert_annotation(db, "/p/a.jpg", "sky-labels", _payload())
        upsert_annotation(db, "/p/b.jpg", "sky-labels", _payload())
        db.execute("PRAGMA foreign_keys = ON")
        delete_photo_rows(db, ["/p/a.jpg"])
        assert [r[0] for r in db.execute("SELECT photo_path FROM photo_annotations")] == ["/p/b.jpg"]

    @pytest.mark.parametrize("fk", ["ON", "OFF"])
    def test_path_move_carries_the_rows(self, db, fk):
        upsert_annotation(db, "/p/a.jpg", "sky-labels", _payload())
        db.commit()
        db.execute(f"PRAGMA foreign_keys = {fk}")
        db.execute("UPDATE photos SET path = ? WHERE path = ?", ("/q/a.jpg", "/p/a.jpg"))
        assert [r[0] for r in db.execute("SELECT photo_path FROM photo_annotations")] == ["/q/a.jpg"]

    def test_relink_rewrites_the_table(self, db):
        from db.relink import _references
        assert ("photo_annotations", "photo_path") in _references(db)

    def test_schema_is_idempotent_and_reported(self, tmp_path):
        path = str(tmp_path / "again.db")
        init_database(path)
        init_database(path)
        from db.info import get_schema_info
        assert get_schema_info()["photo_annotations_columns"] == 4


# --- endpoint -----------------------------------------------------------------

@pytest.fixture()
def photo(seed_photos_prefix):
    seed_photos_prefix(PREFIX, [
        {"path": PREFIX + "sky.jpg", "filename": "sky.jpg", "aggregate": 7.0,
         "category": "default", "date_taken": "2026:11:07 21:57:00"},
    ])
    yield PREFIX + "sky.jpg"
    # The seeder's teardown connection does not enforce foreign keys; the trigger covers it,
    # but clean up explicitly so a failure here never leaks into the shared DB.
    with sqlite3.connect(_TEST_DB_FILE.name) as conn:
        conn.execute("DELETE FROM photo_annotations WHERE photo_path LIKE ?", (PREFIX + "%",))


def _write(path, source="sky-labels", payload=None, raw=None):
    with sqlite3.connect(_TEST_DB_FILE.name) as conn:
        if raw is not None:
            conn.execute("INSERT OR REPLACE INTO photo_annotations (photo_path, source, payload) "
                         "VALUES (?, ?, ?)", (path, source, raw))
        else:
            upsert_annotation(conn, path, source, payload or _payload(source=source))


def test_get_returns_each_source_payload(regular_client, photo):
    _write(photo)
    body = regular_client.get("/api/photo/annotations", params={"path": photo}).json()
    assert [a["source"] for a in body["annotations"]] == ["sky-labels"]
    assert body["annotations"][0]["payload"]["items"][0]["label"] == "Uranus"


def test_get_filters_by_source(regular_client, photo):
    _write(photo, "sky-labels")
    _write(photo, "other")
    params = {"path": photo, "source": "other"}
    body = regular_client.get("/api/photo/annotations", params=params).json()
    assert [a["source"] for a in body["annotations"]] == ["other"]
    params["source"] = "missing"
    assert regular_client.get("/api/photo/annotations", params=params).json() == {"annotations": []}


def test_get_is_empty_without_annotations(regular_client, photo):
    assert regular_client.get("/api/photo/annotations", params={"path": photo}).json() == {"annotations": []}


def test_get_is_empty_for_an_invisible_photo(regular_client, photo):
    _write(photo)
    with mock.patch("api.db_helpers.is_multi_user_enabled", return_value=True), \
            mock.patch("api.db_helpers.get_visibility_clause", return_value=("1=0", [])):
        r = regular_client.get("/api/photo/annotations", params={"path": photo})
    assert r.status_code == 200
    assert r.json() == {"annotations": []}


def test_get_is_empty_for_an_unknown_photo(regular_client):
    r = regular_client.get("/api/photo/annotations", params={"path": PREFIX + "missing.jpg"})
    assert r.json() == {"annotations": []}


def test_get_is_empty_without_the_table(regular_client, tmp_path, monkeypatch):
    # The viewer serves on after a start-up migration that failed, so the table can be missing.
    path = str(tmp_path / "old.db")
    init_database(path)
    with sqlite3.connect(path) as conn:
        insert_photo(conn, {"path": "/p/a.jpg", "filename": "a.jpg"})
        conn.execute("DROP TABLE photo_annotations")
    monkeypatch.setattr("api.database.DEFAULT_DB_PATH", path)
    r = regular_client.get("/api/photo/annotations", params={"path": "/p/a.jpg"})
    assert (r.status_code, r.json()) == (200, {"annotations": []})


def test_get_skips_rows_it_cannot_draw(regular_client, photo):
    _write(photo, "broken", raw="{not json")
    _write(photo, "future", raw=json.dumps({"version": 2, "items": []}))
    _write(photo, "sky-labels")
    body = regular_client.get("/api/photo/annotations", params={"path": photo}).json()
    assert [a["source"] for a in body["annotations"]] == ["sky-labels"]


def test_delete_needs_edition(regular_client, edition_client, photo):
    _write(photo)
    params = {"path": photo, "source": "sky-labels"}
    assert regular_client.delete("/api/photo/annotations", params=params).status_code == 403
    assert edition_client.delete("/api/photo/annotations", params=params).json() == {
        "success": True, "removed": True}
    assert edition_client.delete("/api/photo/annotations", params=params).json()["removed"] is False
    assert edition_client.get("/api/photo/annotations", params={"path": photo}).json() == {"annotations": []}


def test_delete_unknown_photo_is_404(edition_client):
    r = edition_client.delete("/api/photo/annotations",
                              params={"path": PREFIX + "missing.jpg", "source": "sky-labels"})
    assert r.status_code == 404


def test_put_needs_edition_and_replaces(regular_client, edition_client, photo):
    body = {"path": photo, "source": "sky-labels", "payload": _payload(title="first")}
    assert regular_client.put("/api/photo/annotations", json=body).status_code == 403
    assert edition_client.put("/api/photo/annotations", json=body).json() == {"success": True}
    body["payload"] = _payload(title="second")
    assert edition_client.put("/api/photo/annotations", json=body).status_code == 200
    stored = edition_client.get("/api/photo/annotations", params={"path": photo}).json()["annotations"]
    assert [(a["source"], a["payload"]["title"]) for a in stored] == [("sky-labels", "second")]


def test_put_refuses_a_bad_payload_or_source_with_422(edition_client, photo):
    bad_payload = {"path": photo, "source": "sky-labels", "payload": _payload(version=2)}
    assert edition_client.put("/api/photo/annotations", json=bad_payload).status_code == 422
    bad_source = {"path": photo, "source": "Not Valid", "payload": _payload()}
    assert edition_client.put("/api/photo/annotations", json=bad_source).status_code == 422
    huge = _payload()
    huge["items"][0]["x"] = 10 ** 400
    r = edition_client.put("/api/photo/annotations", json={"path": photo, "source": "sky-labels", "payload": huge})
    assert r.status_code == 422


@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity", "1e999"])
@pytest.mark.parametrize("place", ["score", "extra"])
def test_put_refuses_a_number_that_is_not_finite(edition_client, photo, number, place):
    payload = _payload(extra=0)
    if place == "score":
        payload["items"][0]["score"] = "HERE"
    else:
        payload["extra"] = "HERE"
    text = json.dumps({"path": photo, "source": "sky-labels", "payload": payload}).replace('"HERE"', number)
    r = edition_client.put("/api/photo/annotations", content=text, headers={"Content-Type": "application/json"})
    assert r.status_code == 422, r.text
    assert ("items[0].score" if place == "score" else "payload is not serialisable") in r.json()["detail"]
    assert edition_client.get("/api/photo/annotations", params={"path": photo}).json() == {"annotations": []}


def test_put_unknown_photo_is_404(edition_client):
    body = {"path": PREFIX + "missing.jpg", "source": "sky-labels", "payload": _payload()}
    assert edition_client.put("/api/photo/annotations", json=body).status_code == 404


def test_writes_to_a_photo_the_caller_cannot_see_are_404(edition_client, photo):
    # Multi-user: another member's photo answers like an absent one, and nothing is written or removed.
    _write(photo)
    body = {"path": photo, "source": "sky-labels", "payload": _payload(title="theirs")}
    with mock.patch("api.routers.faces.assert_photo_visible", side_effect=LookupError(photo)):
        assert edition_client.put("/api/photo/annotations", json=body).status_code == 404
        r = edition_client.delete("/api/photo/annotations", params={"path": photo, "source": "sky-labels"})
        assert r.status_code == 404
    stored = edition_client.get("/api/photo/annotations", params={"path": photo}).json()["annotations"]
    assert [(a["source"], a["payload"]["title"]) for a in stored] == [("sky-labels", "Sky annotations")]


# --- viewer-DB export ---------------------------------------------------------

def _thumb():
    buf = BytesIO()
    Image.new('RGB', (64, 64), (1, 2, 3)).save(buf, format='JPEG')
    return buf.getvalue()


class TestViewerDbMerge:
    """Scan-side plugin rows reach the viewer DB; a re-run replaces, viewer-only rows stay."""

    def _pair(self, tmp_path):
        src = str(tmp_path / "scan.db")
        init_database(src)
        s = sqlite3.connect(src)
        for name in ("a.jpg", "b.jpg"):
            path = str(tmp_path / name)
            open(path, "wb").write(b"JPEGDATA")
            insert_photo(s, {"path": path, "filename": name, "star_rating": 0, "is_favorite": 0,
                             "is_rejected": 0, "thumbnail": _thumb()})
        upsert_annotation(s, str(tmp_path / "a.jpg"), "sky-labels", _payload(title="v1"))
        s.commit()
        s.close()
        out = str(tmp_path / "viewer.db")
        export_viewer_db(src, out, thumbnail_size=64, verbose=False)
        return src, out

    @staticmethod
    def _rows(out):
        v = sqlite3.connect(out)
        rows = [(p, s, json.loads(t)["title"]) for p, s, t in
                v.execute("SELECT photo_path, source, payload FROM photo_annotations ORDER BY 1, 2")]
        v.close()
        return rows

    def test_full_export_carries_the_rows(self, tmp_path):
        _, out = self._pair(tmp_path)
        assert self._rows(out) == [(str(tmp_path / "a.jpg"), "sky-labels", "v1")]

    def test_rerun_replaces_and_viewer_only_rows_survive(self, tmp_path):
        src, out = self._pair(tmp_path)
        a, b = str(tmp_path / "a.jpg"), str(tmp_path / "b.jpg")
        v = sqlite3.connect(out)
        upsert_annotation(v, b, "viewer-side", _payload(source="viewer-side", title="kept"))
        v.commit()
        v.close()
        s = sqlite3.connect(src)
        s.execute("UPDATE photo_annotations SET created_at = '2999-01-01 00:00:00', payload = ? "
                  "WHERE photo_path = ?", (validate_payload(_payload(title="v2")), a))
        s.commit()
        s.close()
        export_viewer_db(src, out, thumbnail_size=64, verbose=False)
        export_viewer_db(src, out, thumbnail_size=64, verbose=False)
        assert self._rows(out) == [(a, "sky-labels", "v2"), (b, "viewer-side", "kept")]

    def test_rerun_keeps_a_newer_viewer_row(self, tmp_path):
        src, out = self._pair(tmp_path)
        a = str(tmp_path / "a.jpg")
        v = sqlite3.connect(out)
        upsert_annotation(v, a, "sky-labels", _payload(title="viewer"))
        v.execute("UPDATE photo_annotations SET created_at = '2999-01-01 00:00:00'")
        v.commit()
        v.close()
        export_viewer_db(src, out, thumbnail_size=64, verbose=False)
        assert self._rows(out) == [(a, "sky-labels", "viewer")]

    def test_orphan_source_row_is_skipped(self, tmp_path):
        src, out = self._pair(tmp_path)
        s = sqlite3.connect(src)
        s.execute("PRAGMA foreign_keys = OFF")
        s.execute("INSERT INTO photo_annotations (photo_path, source, payload) VALUES ('/gone.jpg', 'x', '{}')")
        s.commit()
        s.close()
        export_viewer_db(src, out, thumbnail_size=64, verbose=False)
        assert all(r[0] != "/gone.jpg" for r in self._rows(out))

    @pytest.mark.parametrize("drop", ["src", "dest"])
    def test_missing_table_on_either_side_does_not_abort(self, tmp_path, drop):
        import os
        src, out = self._pair(tmp_path)
        c = sqlite3.connect(src if drop == "src" else out)
        c.execute("DROP TABLE photo_annotations")
        c.commit()
        c.close()
        export_viewer_db(src, out, thumbnail_size=64, verbose=False)
        assert os.path.exists(out)


class TestThumbnailUpgrade:
    """The one-time thumbnail move rewrites ``photos``; the overlays stay and still follow their photo."""

    def test_rows_and_triggers_survive_the_move(self, tmp_path):
        db = tmp_path / "library.db"
        make_released_library(db)
        init_database(db)
        with connect(db) as conn:
            assert move_pending(conn)
            for i in (1, 2, 3):
                upsert_annotation(conn, photo_path(i), "sky-labels", _payload(title=str(i)))
            before = conn.execute("SELECT * FROM photo_annotations ORDER BY photo_path").fetchall()
        assert upgrade_library(db)
        with connect(db) as conn:
            assert not move_pending(conn)
            assert conn.execute("SELECT * FROM photo_annotations ORDER BY photo_path").fetchall() == before
            conn.execute("PRAGMA foreign_keys = OFF")
            conn.execute("DELETE FROM photos WHERE path = ?", (photo_path(1),))
            conn.execute("UPDATE photos SET path = '/moved.jpg' WHERE path = ?", (photo_path(2),))
            assert {row[0] for row in conn.execute("SELECT photo_path FROM photo_annotations")} == {
                "/moved.jpg", photo_path(3)}


class TestPayloadCap:
    """One (photo, source) payload is capped at 512 KB: it lives in the main database."""

    def test_cap_is_512_kb(self):
        assert MAX_PAYLOAD_BYTES == 512 * 1024
        validate_payload(_payload(legend="x" * (400 * 1024)))
        with pytest.raises(AnnotationError):
            validate_payload(_payload(legend="x" * (600 * 1024)))


class TestValidationEdges:
    def test_an_int_too_large_for_a_float_is_refused_not_raised(self):
        payload = _payload()
        payload["items"][0]["x"] = 10 ** 400
        with pytest.raises(AnnotationError):
            validate_payload(payload)

    def test_duplicate_item_ids_are_refused(self):
        payload = _payload()
        payload["items"].append(dict(payload["items"][0]))
        with pytest.raises(AnnotationError, match="used twice"):
            validate_payload(payload)

    @pytest.mark.parametrize("name, key, value", [("groups", "id", "planet"), ("metrics", "key", "mag")])
    def test_duplicate_group_ids_and_metric_keys_are_refused(self, name, key, value):
        payload = _payload()
        payload[name].append(dict(payload[name][0]))
        last = len(payload[name]) - 1
        with pytest.raises(AnnotationError, match=rf"^{name}\[{last}\]\.{key} '{value}' is used twice$"):
            validate_payload(payload)

    @pytest.mark.parametrize("direction", ["sideways", None, ["max"]])
    def test_a_metric_needs_a_known_direction(self, direction):
        payload = _payload()
        payload["metrics"][0]["direction"] = direction
        with pytest.raises(AnnotationError, match=r"^metrics\[0\]\.direction must be one of max, min, not "):
            validate_payload(payload)
        del payload["metrics"][0]["direction"]
        with pytest.raises(AnnotationError, match=r"^metrics\[0\]\.direction .* not None$"):
            validate_payload(payload)
        payload["metrics"][0]["direction"] = "min"
        validate_payload(payload)

    def test_an_item_in_a_group_that_is_not_declared_is_refused(self):
        payload = _payload()
        payload["items"][1]["group"] = "comet"
        with pytest.raises(AnnotationError, match=r"^items\[1\]\.group 'comet' is not declared in payload\.groups$"):
            validate_payload(payload)
        payload["groups"] = []
        with pytest.raises(AnnotationError, match=r"^items\[0\]\.group 'planet' is not declared"):
            validate_payload(payload)
        del payload["groups"]
        validate_payload(payload)

    @pytest.mark.parametrize("version", [True, 2, "1", None])
    def test_the_version_is_the_number_1(self, version):
        with pytest.raises(AnnotationError, match=f"^payload.version must be 1, not {version!r}$"):
            validate_payload(_payload(version=version))

    def test_a_long_refused_value_is_cut_in_the_message(self):
        payload = _payload()
        payload["items"][0]["id"] = payload["items"][1]["id"] = "x" * 100_000
        with pytest.raises(AnnotationError, match="used twice") as refused:
            validate_payload(payload)
        assert len(str(refused.value)) < 100

    def test_a_point_radius_must_be_a_positive_number(self):
        for r in ("3", 0, -1):
            payload = _payload()
            item = next(i for i in payload["items"] if i["shape"] == "point")
            item["r"] = r
            with pytest.raises(AnnotationError):
                validate_payload(payload)

    def test_ranges_need_min_at_most_max_and_a_positive_step(self):
        with pytest.raises(AnnotationError):
            validate_payload(_payload(score={"min": 10, "max": 0}))
        with pytest.raises(AnnotationError):
            validate_payload(_payload(metrics=[{"key": "mag", "label": "Mag", "min": 0, "max": 6, "step": 0,
                                                "direction": "max"}]))
