"""Tests for the photo-frame / kiosk endpoints (api/routers/frame.py).

Covers the static frame-token auth (disabled ⇒ 404, missing ⇒ 401, wrong /
non-ASCII ⇒ 403), the curation filters (rejected / junk / blink / min_aggregate
/ favorites_only / categories), count capping, the opaque-id contract (no
filesystem path ever leaves the server) and JPEG serving with the right cache
headers.

Auth here is a static token, not a FastAPI user dependency, so the plain
``client`` fixture drives the real code path; the ``frame`` config block is
patched in place on ``api.config._FULL_CONFIG`` (the object ``_frame_config``
reads at call time), never via ``mock.patch`` on an auth dependency.
"""

import os
import sqlite3
from io import BytesIO

import pytest
from PIL import Image, ImageCms

from api.routers.frame import _encode_jpeg, _resolve_id, _sign_rowid
from tests.conftest import insert_photo

DB_PATH = os.environ["DB_PATH"]

TOKEN = "frame-token-super-secret-abcdefghijklmnop"
OTHER_TOKEN = "frame-token-second-device-zyxwvutsrqponml"
NON_ASCII_TOKEN = "clé-de-cadre-privée-é"
PREFIX = "/frametest/"

ENDPOINTS = ("/api/frame/photos", "/api/frame/next")


def _jpeg_bytes(color=(120, 160, 200), size=(64, 48)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG")
    return buf.getvalue()


_THUMB = _jpeg_bytes()

# The seed uses two private categories so every curation assertion can scope to
# these rows alone (the session DB is shared across test files) via the config's
# category allow-list, keeping the sampled set deterministic.
_CAT_A = "frametest_a"
_CAT_B = "frametest_b"
# A third private category scoping the single unrenderable row (below), so
# /api/frame/next sees it as the only curated candidate.
_CAT_C = "frametest_c"

# (name, aggregate, is_rejected, junk_kind, is_blink, is_favorite, category)
_SEED = [
    ("good", 8.0, 0, None, 0, 0, _CAT_B),
    ("good2", 8.5, 0, "not_junk", 0, 0, _CAT_A),
    ("low", 5.0, 0, None, 0, 0, _CAT_B),
    ("rejected", 9.0, 1, None, 0, 0, _CAT_B),
    ("junk", 9.0, 0, "screenshot", 0, 0, _CAT_B),
    ("blink", 9.0, 0, None, 1, 0, _CAT_A),
    ("fav", 7.5, 0, None, 0, 1, _CAT_A),
    ("notfav", 8.8, 0, None, 0, 0, _CAT_B),
]

# Names that pass the default curation (rejected / low / junk / blink excluded).
_ELIGIBLE = {"good", "good2", "fav", "notfav"}
# Eligible members of category A (for the allow-list test).
_ELIGIBLE_CAT_A = {"good2", "fav"}


def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


@pytest.fixture()
def frame_cfg():
    """Install an enabled ``frame`` config block, restoring the prior one."""
    from api import config

    prev = config._FULL_CONFIG.get("frame")
    cfg = {
        "tokens": [TOKEN, OTHER_TOKEN],
        "count": 20,
        "max_count": 100,
        "min_aggregate": 7.0,
        "max_edge": 1920,
        "favorites_only": False,
        "categories": [_CAT_A, _CAT_B],
    }
    config._FULL_CONFIG["frame"] = cfg
    yield cfg
    if prev is None:
        config._FULL_CONFIG.pop("frame", None)
    else:
        config._FULL_CONFIG["frame"] = prev


@pytest.fixture()
def seed():
    """Seed the curation test set; yields a ``name -> signed id`` map."""
    conn = _connect()
    paths = []
    for name, aggregate, rejected, junk, blink, favorite, category in _SEED:
        path = f"{PREFIX}{name}.jpg"
        paths.append(path)
        insert_photo(conn, {
            "path": path, "filename": f"{name}.jpg", "aggregate": aggregate, "is_rejected": rejected,
            "junk_kind": junk, "is_blink": blink, "is_favorite": favorite, "category": category,
            "caption": f"caption {name}", "date_taken": "2024:06:15 10:00:00",
            "image_width": 64, "image_height": 48, "thumbnail": _THUMB,
        })
    conn.commit()
    rows = conn.execute(
        f"SELECT rowid, path FROM photos WHERE path LIKE '{PREFIX}%'"
    ).fetchall()
    ids = {os.path.basename(r["path"]).split(".")[0]: _sign_rowid(r["rowid"]) for r in rows}
    conn.close()
    yield ids
    conn = _connect()
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(f"DELETE FROM photos WHERE path LIKE '{PREFIX}%'")
    conn.commit()
    conn.close()


@pytest.fixture()
def unrenderable_seed():
    """Seed a single curated row with NULL thumbnail + a non-existent original.

    ``_render_jpeg`` can neither decode the (missing) original nor fall back to a
    stored thumbnail, so it returns ``None`` — exercising the "Image unavailable"
    404. Scoped to its own private category (``_CAT_C``) so a test can make it the
    only curated candidate for ``/api/frame/next``. Yields the signed id.
    """
    path = f"{PREFIX}broken.jpg"
    conn = _connect()
    conn.execute(
        "INSERT INTO photos (path, filename, aggregate, is_rejected, junk_kind, "
        "is_blink, is_favorite, category, image_width, image_height) "
        "VALUES (?, ?, ?, 0, NULL, 0, 0, ?, 64, 48)",
        (path, "broken.jpg", 9.0, _CAT_C),
    )
    conn.commit()
    row = conn.execute("SELECT rowid FROM photos WHERE path = ?", (path,)).fetchone()
    signed = _sign_rowid(row["rowid"])
    conn.close()
    yield signed
    conn = _connect()
    conn.execute("DELETE FROM photos WHERE path = ?", (path,))
    conn.commit()
    conn.close()


def test_revised_id_resolves_and_forgery_does_not():
    """A revision rides in the signed payload: it changes the cache key, not
    the identity, and only an authentic revision resolves."""
    assert _resolve_id(_sign_rowid(5, "abc123")) == (5, None)
    assert _resolve_id(_sign_rowid(5)) == (5, None)  # legacy ids keep resolving
    assert _resolve_id(_sign_rowid(5, "abc123").replace("abc123", "ffffff")) is None
    assert _resolve_id("5.abc123.deadbeef") is None

    # The revision is what busts a display's immutable cache key.
    assert _sign_rowid(5, "abc123") != _sign_rowid(5, "ffffff")

    # The configured max edge rides in the payload too (B67): a config edit
    # changes every minted id, and the signed edge is what a photo render uses.
    assert _resolve_id(_sign_rowid(5, edge=1024)) == (5, 1024)
    assert _resolve_id(_sign_rowid(5, "abc123", edge=800)) == (5, 800)
    assert _resolve_id(_sign_rowid(5, edge=1024).replace("1024", "800")) is None
    assert _sign_rowid(5, "abc123", edge=800) != _sign_rowid(5, "abc123", edge=1024)


def test_photos_ids_change_when_the_render_revision_bumps(client, frame_cfg, seed):
    """An in-place re-render (photo refresh) keeps the rowid, so the served id
    must change with preview_revision -- otherwise a display that honours the
    immutable header would pin the old pixels for a year."""
    # An eligible photo: rejected/junk/blink seeds never reach the response.
    name = "good"
    old_id = seed[name]
    conn = _connect()
    row = conn.execute(
        f"SELECT rowid FROM photos WHERE path LIKE '{PREFIX}{name}.jpg'"
    ).fetchone()
    conn.execute("UPDATE photos SET preview_revision = ? WHERE rowid = ?", ("cafe1", row["rowid"]))
    conn.commit()
    conn.close()

    # The seed set must fit one batch so the updated photo is guaranteed sampled.
    resp = client.get("/api/frame/photos", params={"token": TOKEN, "count": 100})

    assert resp.status_code == 200
    fresh = {p["id"] for p in resp.json()["photos"]}
    assert old_id not in fresh
    assert any(_resolve_id(p)[0] == row["rowid"] and ".cafe1." in p for p in fresh)


def test_photos_ids_change_when_the_max_edge_cap_changes(client, frame_cfg, seed):
    """A frame.max_edge config edit keeps every rowid and preview_revision: the
    minted ids must still change, or displays honouring the immutable header
    would serve the old-sized pixels for a year (B67)."""
    resp = client.get("/api/frame/photos", params={"token": TOKEN, "count": 100})
    before = {p["id"] for p in resp.json()["photos"]}
    assert before

    from api import config
    prev = config._FULL_CONFIG["frame"]["max_edge"]
    config._FULL_CONFIG["frame"]["max_edge"] = 800 if prev != 800 else 1600
    try:
        resp = client.get("/api/frame/photos", params={"token": TOKEN, "count": 100})
        after = {p["id"] for p in resp.json()["photos"]}
        assert after
        assert not (before & after), "a cap edit must rotate every minted id"
    finally:
        config._FULL_CONFIG["frame"]["max_edge"] = prev


def _returned_names(resp, ids):
    """Map the ids in a /photos response back to seed names, by rowid: the id
    format itself is not comparable across a minting change (the payload now
    carries the frame's configured max edge)."""
    rowid_to_name = {_resolve_id(pid)[0]: name for name, pid in ids.items()}
    returned = (_resolve_id(p["id"]) for p in resp.json()["photos"])
    return {rowid_to_name[r[0]] for r in returned if r is not None and r[0] in rowid_to_name}


# --- Auth / feature gate ---------------------------------------------------

class TestAuthGate:
    def test_disabled_feature_returns_404(self, client):
        from api import config

        prev = config._FULL_CONFIG.get("frame")
        config._FULL_CONFIG["frame"] = {"tokens": []}
        try:
            for endpoint in ENDPOINTS:
                resp = client.get(endpoint, params={"token": TOKEN})
                assert resp.status_code == 404, endpoint
            resp = client.get("/api/frame/image/1.deadbeef", params={"token": TOKEN})
            assert resp.status_code == 404
        finally:
            if prev is None:
                config._FULL_CONFIG.pop("frame", None)
            else:
                config._FULL_CONFIG["frame"] = prev

    @pytest.mark.parametrize("endpoint", ENDPOINTS)
    def test_missing_token_401(self, client, frame_cfg, endpoint):
        resp = client.get(endpoint)
        assert resp.status_code == 401

    @pytest.mark.parametrize("endpoint", ENDPOINTS)
    def test_wrong_token_403(self, client, frame_cfg, endpoint):
        resp = client.get(endpoint, params={"token": "not-a-configured-token"})
        assert resp.status_code == 403

    @pytest.mark.parametrize("endpoint", ENDPOINTS)
    def test_non_ascii_token_403(self, client, frame_cfg, endpoint):
        resp = client.get(endpoint, params={"token": NON_ASCII_TOKEN})
        assert resp.status_code == 403

    def test_wrong_tokens_are_throttled_but_a_missing_one_is_not(self, client, frame_cfg, seed):
        """Ten wrong tokens from one peer earn a 429 with Retry-After, even for the right
        token; a kiosk that forgot its token (401) never consumes the budget."""
        for _ in range(20):
            assert client.get("/api/frame/photos").status_code == 401
        assert client.get("/api/frame/photos", params={"token": TOKEN}).status_code == 200
        for _ in range(10):
            assert client.get("/api/frame/photos", params={"token": "guess"}).status_code == 403
        blocked = client.get("/api/frame/photos", params={"token": TOKEN})
        assert blocked.status_code == 429
        assert blocked.headers["Retry-After"] == "60"

    def test_a_disabled_feature_stays_404_and_never_throttles(self, client):
        from api import config
        prev = config._FULL_CONFIG.get("frame")
        config._FULL_CONFIG["frame"] = {"tokens": []}
        try:
            codes = {client.get("/api/frame/next", params={"token": "guess"}).status_code for _ in range(15)}
        finally:
            if prev is None:
                config._FULL_CONFIG.pop("frame", None)
            else:
                config._FULL_CONFIG["frame"] = prev
        assert codes == {404}

    def test_second_configured_token_accepted(self, client, frame_cfg, seed):
        resp = client.get("/api/frame/photos", params={"token": OTHER_TOKEN})
        assert resp.status_code == 200
        assert _returned_names(resp, seed) == _ELIGIBLE


# --- Curation --------------------------------------------------------------

class TestCuration:
    def test_default_curation_set(self, client, frame_cfg, seed):
        resp = client.get("/api/frame/photos", params={"token": TOKEN, "count": 100})
        assert resp.status_code == 200
        assert _returned_names(resp, seed) == _ELIGIBLE

    def test_favorites_only(self, client, frame_cfg, seed):
        frame_cfg["favorites_only"] = True
        resp = client.get("/api/frame/photos", params={"token": TOKEN, "count": 100})
        assert _returned_names(resp, seed) == {"fav"}

    def test_categories_allowlist(self, client, frame_cfg, seed):
        frame_cfg["categories"] = [_CAT_A]
        resp = client.get("/api/frame/photos", params={"token": TOKEN, "count": 100})
        assert _returned_names(resp, seed) == _ELIGIBLE_CAT_A

    def test_count_capping(self, client, frame_cfg, seed):
        frame_cfg["max_count"] = 2
        resp = client.get("/api/frame/photos", params={"token": TOKEN, "count": 50})
        assert len(resp.json()["photos"]) == 2


# --- Opaque id / no path leak ---------------------------------------------

class TestOpaqueId:
    def test_photos_response_has_no_path_key_or_value(self, client, frame_cfg, seed):
        resp = client.get("/api/frame/photos", params={"token": TOKEN, "count": 100})
        assert resp.status_code == 200
        for photo in resp.json()["photos"]:
            assert "path" not in photo
        assert "path" not in resp.text
        assert PREFIX not in resp.text
        assert ".jpg" not in resp.text

    def test_id_is_not_a_path(self, client, frame_cfg, seed):
        resp = client.get("/api/frame/photos", params={"token": TOKEN, "count": 100})
        seeded_paths = {f"{PREFIX}{name}.jpg" for name in _ELIGIBLE}
        for photo in resp.json()["photos"]:
            assert "/" not in photo["id"]
            assert photo["id"] not in seeded_paths


# --- Image serving ---------------------------------------------------------

class TestImage:
    def test_image_serves_jpeg_from_thumbnail_fallback(self, client, frame_cfg, seed):
        photos = client.get(
            "/api/frame/photos", params={"token": TOKEN, "count": 100}
        ).json()["photos"]
        photo_id = photos[0]["id"]
        resp = client.get(f"/api/frame/image/{photo_id}", params={"token": TOKEN})
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "image/jpeg"
        assert resp.content[:2] == b"\xff\xd8"
        assert "immutable" in resp.headers["cache-control"]

    @pytest.mark.parametrize("max_edge", [32, 100])
    def test_the_picture_keeps_the_colour_profile_of_the_photo(self, max_edge):
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        photo = Image.new("RGB", (64, 48))
        photo.info["icc_profile"] = profile
        with Image.open(BytesIO(_encode_jpeg(photo, max_edge))) as img:
            assert max(img.size) == min(max_edge, 64)
            assert img.info.get("icc_profile") == profile

    @staticmethod
    def _long_edge(client, photo_id, **params):
        resp = client.get(f"/api/frame/image/{photo_id}", params={"token": TOKEN, **params})
        assert resp.status_code == 200
        with Image.open(BytesIO(resp.content)) as img:
            return max(img.size)

    def test_image_respects_max_edge_cap(self, client, frame_cfg, seed):
        # Caps below the 64 px seed image, so every bound is observable.
        frame_cfg["max_edge"] = 32
        photos = client.get(
            "/api/frame/photos", params={"token": TOKEN, "count": 100}
        ).json()["photos"]
        photo_id = photos[0]["id"]
        # The minted id carries the configured cap: without a query it serves
        # at that cap, the query can still lower it (its documented power),
        # and no query can raise it past the cap the id was minted with.
        assert self._long_edge(client, photo_id) == 32
        assert self._long_edge(client, photo_id, max_edge=16) == 16
        assert self._long_edge(client, photo_id, max_edge=8000) == 32
        # Raising the config cap reaches displays through the next poll's new
        # ids; lowering it binds a live id at once, since ids never expire.
        frame_cfg["max_edge"] = 48
        assert self._long_edge(client, photo_id) == 32
        frame_cfg["max_edge"] = 20
        assert self._long_edge(client, photo_id) == 20

    def test_legacy_id_clamps_against_the_config_and_honours_the_query(self, client, frame_cfg, seed):
        frame_cfg["max_edge"] = 32
        legacy_id = seed["good"]
        assert _resolve_id(legacy_id)[1] is None
        assert self._long_edge(client, legacy_id) == 32
        assert self._long_edge(client, legacy_id, max_edge=16) == 16

    def test_an_unparseable_max_edge_falls_back_to_the_default(self, client, frame_cfg, seed):
        frame_cfg["max_edge"] = "1920px"
        resp = client.get("/api/frame/photos", params={"token": TOKEN, "count": 100})
        assert resp.status_code == 200
        photo_id = resp.json()["photos"][0]["id"]
        assert _resolve_id(photo_id)[1] == 1920
        assert self._long_edge(client, photo_id) == 64

    def test_unknown_id_404(self, client, frame_cfg, seed):
        resp = client.get(
            "/api/frame/image/999999.0123456789abcdef", params={"token": TOKEN}
        )
        assert resp.status_code == 404

    def test_forged_signature_404(self, client, frame_cfg, seed):
        real_id = next(iter(seed.values()))
        rowid = real_id.split(".")[0]
        forged = f"{rowid}.deadbeefdeadbeef"
        resp = client.get(f"/api/frame/image/{forged}", params={"token": TOKEN})
        assert resp.status_code == 404

    def test_malformed_id_404(self, client, frame_cfg, seed):
        resp = client.get("/api/frame/image/not-an-id", params={"token": TOKEN})
        assert resp.status_code == 404

    def test_non_ascii_signature_404(self, client, frame_cfg, seed):
        real_id = next(iter(seed.values()))
        rowid = real_id.split(".")[0]
        resp = client.get(f"/api/frame/image/{rowid}.café", params={"token": TOKEN})
        assert resp.status_code == 404

    def test_image_404_when_rejected_after_id_issued(self, client, frame_cfg, seed):
        photo_id = seed["good"]
        conn = _connect()
        conn.execute(
            "UPDATE photos SET is_rejected = 1 WHERE path = ?", (f"{PREFIX}good.jpg",)
        )
        conn.commit()
        conn.close()
        resp = client.get(f"/api/frame/image/{photo_id}", params={"token": TOKEN})
        assert resp.status_code == 404
        assert resp.json()["detail"] == "Unknown photo"

    def test_image_404_when_flagged_junk_after_id_issued(self, client, frame_cfg, seed):
        photo_id = seed["good"]
        conn = _connect()
        conn.execute(
            "UPDATE photos SET junk_kind = ? WHERE path = ?",
            ("screenshot", f"{PREFIX}good.jpg"),
        )
        conn.commit()
        conn.close()
        resp = client.get(f"/api/frame/image/{photo_id}", params={"token": TOKEN})
        assert resp.status_code == 404
        assert resp.json()["detail"] == "Unknown photo"


# --- Next ------------------------------------------------------------------

class TestNext:
    def test_next_serves_jpeg_no_store(self, client, frame_cfg, seed):
        resp = client.get("/api/frame/next", params={"token": TOKEN})
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "image/jpeg"
        assert resp.content[:2] == b"\xff\xd8"
        assert resp.headers["cache-control"] == "no-store"

    def test_next_404_when_no_curated_photos(self, client, frame_cfg):
        resp = client.get("/api/frame/next", params={"token": TOKEN})
        assert resp.status_code == 404

    def test_next_404_when_only_curated_row_unrenderable(
        self, client, frame_cfg, unrenderable_seed
    ):
        frame_cfg["categories"] = [_CAT_C]
        resp = client.get("/api/frame/next", params={"token": TOKEN})
        assert resp.status_code == 404
        assert resp.json()["detail"] == "Image unavailable"


# --- Unrenderable image ----------------------------------------------------

class TestUnrenderable:
    def test_image_404_when_original_missing_and_no_thumbnail(
        self, client, frame_cfg, unrenderable_seed
    ):
        frame_cfg["categories"] = [_CAT_C]
        resp = client.get(
            f"/api/frame/image/{unrenderable_seed}", params={"token": TOKEN}
        )
        assert resp.status_code == 404
        assert resp.json()["detail"] == "Image unavailable"


# --- Header-borne token ----------------------------------------------------

class TestHeaderAuth:
    def test_x_frame_token_header_accepted(self, client, frame_cfg, seed):
        resp = client.get("/api/frame/photos", headers={"X-Frame-Token": TOKEN})
        assert resp.status_code == 200
        assert _returned_names(resp, seed) == _ELIGIBLE

    def test_authorization_bearer_accepted(self, client, frame_cfg, seed):
        resp = client.get(
            "/api/frame/photos", headers={"Authorization": f"Bearer {TOKEN}"}
        )
        assert resp.status_code == 200
        assert _returned_names(resp, seed) == _ELIGIBLE

    def test_wrong_header_token_403(self, client, frame_cfg, seed):
        resp = client.get(
            "/api/frame/photos", headers={"X-Frame-Token": "not-a-configured-token"}
        )
        assert resp.status_code == 403

    def test_header_preferred_over_query_param(self, client, frame_cfg, seed):
        # An invalid query param must not block a valid header — proves the
        # header is actually consulted (and the request genuinely served).
        resp = client.get(
            "/api/frame/photos",
            params={"token": "not-a-configured-token"},
            headers={"X-Frame-Token": TOKEN},
        )
        assert resp.status_code == 200
        assert _returned_names(resp, seed) == _ELIGIBLE

        # A valid query param must NOT rescue an invalid header — proves the
        # header genuinely takes precedence rather than either token working.
        resp = client.get(
            "/api/frame/photos",
            params={"token": OTHER_TOKEN},
            headers={"X-Frame-Token": "not-a-configured-token"},
        )
        assert resp.status_code == 403
