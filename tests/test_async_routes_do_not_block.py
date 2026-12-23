"""Blocking work never runs on the event-loop thread.

A blocking call inside an ``async def`` handler stalls the one event loop, and with it
every other request in flight: on a 130k-photo library ``/api/ranker/status`` (a full
``COUNT(*)`` over ``photos`` on a sync connection) held ``/health`` for 0.3 to 0.45 s
per call, and three cold calls finished at the same instant after 13 s. Sync work
belongs in a plain ``def`` handler (FastAPI runs it in the threadpool) or behind
``asyncio.to_thread``.

The guard is a runtime one: the blocking openers below raise when they are called on
a thread that runs an event loop, and the route-coverage request set of
``tests/test_route_coverage.py`` is driven through the app with every process-wide
cache that hides an opener (column list, photo_tags availability, change-token
sentinels, stats cache) emptied before each request. A source scan cannot see a
connection opened three calls down (``get_cached_stat``, ``is_photo_tags_available``),
this can.
"""

import asyncio
import os
import sqlite3
import subprocess
import threading
import time
import traceback
from contextlib import contextmanager
from unittest import mock

import httpx
import pytest
from fastapi.testclient import TestClient

from api import create_app
from api.auth import (
    CurrentUser, create_access_token, get_optional_user, require_auth, require_authenticated, require_edition,
    require_scan_access, require_superadmin,
)
from tests._sidecar_helpers import settle_sidecar_job
from tests.conftest import reset_place_search
from tests.test_route_coverage import (
    AUTH_ROUTES, PARAMETERISED_ROUTES, POST_ROUTES, PUBLIC_ROUTES, SUPERADMIN_ROUTES,
)


class BlockingCallOnEventLoop(AssertionError):
    """A blocking opener ran on the event-loop thread."""


def _on_event_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def _guarded_openers():
    """(owner, attribute) pairs whose call blocks: a DB open, an image decode, a child."""
    openers = [(sqlite3, "connect"), (subprocess, "run"), (subprocess, "check_output")]
    from api import place_search
    openers.append((place_search, "_fetch"))
    from PIL import Image
    openers.append((Image, "open"))
    try:
        import rawpy
    except ImportError:  # pragma: no cover - rawpy is a hard dependency of the viewer
        pass
    else:
        openers.append((rawpy, "imread"))
    return openers


@contextmanager
def loop_guard():
    """Make every guarded opener raise (and record itself) when called on the loop.

    It records as well as raises because a caller may swallow the exception (the
    photo_tags probe falls back to "unavailable" on any error); the record is what
    the tests assert on.
    """
    hits = []
    lock = threading.Lock()
    patches = []
    for owner, name in _guarded_openers():
        real = getattr(owner, name)

        def guarded(*args, _real=real, _label=f"{owner.__name__}.{name}", **kwargs):
            if _on_event_loop():
                frames = [f"{os.path.basename(f.filename)}:{f.lineno} {f.name}"
                          for f in traceback.extract_stack()[:-1]
                          if "site-packages" not in f.filename
                          and "test_async_routes" not in f.filename][-6:]
                with lock:
                    hits.append(f"{_label} <- " + " <- ".join(reversed(frames)))
                raise BlockingCallOnEventLoop(f"{_label} called on the event loop")
            return _real(*args, **kwargs)

        patches.append(mock.patch.object(owner, name, guarded))
    for patch in patches:
        patch.start()
    try:
        yield hits
    finally:
        for patch in reversed(patches):
            patch.stop()


def _cold_caches():
    """Empty every process-wide cache that lets a handler skip its opener."""
    from api import config as api_config
    from api.change_token import close_change_token_sentinels
    from api.db_helpers import invalidate_existing_columns_cache
    invalidate_existing_columns_cache()
    with api_config._photo_tags_lock:
        api_config._photo_tags_available = None
        api_config._photo_tags_checked_at = 0.0
    import api.db_helpers as db_helpers
    db_helpers._photo_tags_available = None
    with api_config._stats_cache_lock:
        api_config._stats_cache.clear()
    with api_config._count_cache_lock:
        api_config._count_cache.clear()
    close_change_token_sentinels()
    from api.routers.burst_culling import reset_culling_groups_cache
    reset_culling_groups_cache()
    reset_place_search()


@pytest.fixture(autouse=True)
def offline_place_search(monkeypatch):
    """Exercise the blocking provider boundary without making network requests."""
    from api import place_search
    monkeypatch.setitem(place_search.VIEWER_CONFIG, 'place_search_url', 'https://example.org/api')
    monkeypatch.setattr(place_search, '_fetch', lambda *_: {'type': 'FeatureCollection', 'features': []})


@pytest.fixture(autouse=True)
def pinned_vram_profile(monkeypatch):
    """Resolve the CPU profile whatever GPU the machine has, as CI does.

    On a 16 GB box 'auto' selects a VLM profile: ``/api/caption`` then reaches the
    file lookup (404 instead of 503) and ``/api/critique/vlm`` and ``/api/search``
    load real models.
    """
    from api import model_cache
    monkeypatch.setattr(model_cache, '_resolved_profile', 'legacy')


def _user_app(user):
    app = create_app()
    for dep in (require_edition, require_auth, require_authenticated, require_superadmin,
                require_scan_access, get_optional_user):
        app.dependency_overrides[dep] = lambda u=user: u
    return app


EDITION = CurrentUser(user_id="test", role="admin", edition_authenticated=True)
SUPERADMIN = CurrentUser(user_id="root", role="superadmin", edition_authenticated=True)


# Async GET routes the route-coverage lists do not drive (they list a route once
# whatever its handler kind; these are the ``async def`` ones, where a blocking
# call stalls the loop). Left out: /api/updates/check (calls the network),
# /api/download (its RAW branch has its own test below), the POSTs that spawn a
# real facet.py subprocess (/api/recalculate, /api/stats/categories/recompute),
# /api/config/update_weights (writes the config file), /api/scan/stream, /dav and
# the Immich webhook.
ASYNC_EXTRA_ROUTES = [
    ('/api/photo/set', {'path': '/nonexistent.jpg'}),
    ('/api/photos/select_bottom_percent', {'keep_percent': 50}),
    ('/api/photos/count', {}),
    ('/api/photos/paths', {}),
    ('/api/filter_options/colors', {}),
    ('/api/filter_options/junk_kinds', {}),
    ('/api/person/1/faces', {}),
    ('/api/persons', {}),
    ('/api/persons/needs_naming', {}),
    ('/api/stats/categories/breakdown', {}),
    ('/api/stats/categories/correlations', {}),
    ('/api/stats/categories/overlap', {}),
    ('/api/albums/1/photos', {}),
    ('/api/shared/album/1', {'token': 'x'}),
    ('/api/memories/check', {}),
    ('/api/capsules/x/photos', {}),
    ('/api/similar_photos/nonexistent.jpg', {}),
]


def _requests():
    yield from (("GET", path, {}, None, None) for path in PUBLIC_ROUTES)
    yield from (("GET", path, {}, None, EDITION) for path in AUTH_ROUTES)
    yield from (("GET", path, params, None, EDITION) for path, params in PARAMETERISED_ROUTES)
    yield from (("GET", path, params, None, EDITION) for path, params in ASYNC_EXTRA_ROUTES)
    yield from (("GET", path, {}, None, SUPERADMIN) for path in SUPERADMIN_ROUTES)
    yield from (("POST", path, {}, body, EDITION) for path, body in POST_ROUTES)


REQUESTS = list(_requests())


@pytest.fixture()
def seeded_sidecar_job():
    """A real caller-owned receipt so status/cancel/retry reach their handlers."""
    from api import sidecar_jobs
    from api.database import DEFAULT_DB_PATH
    status = sidecar_jobs.start(DEFAULT_DB_PATH, EDITION.user_id, [], lambda path: None)
    settle_sidecar_job(DEFAULT_DB_PATH, status['id'], EDITION.user_id)
    return status['id']


def _drive(requests, statuses=None):
    """Run ``requests`` with cold caches under the guard; return the hits per request.

    ``statuses``, when given, receives ``(method, path, status code)`` per request.
    """
    apps = {}
    found = []
    for method, path, params, body, user in requests:
        key = user.user_id if user else None
        if key not in apps:
            apps[key] = TestClient(_user_app(user) if user else create_app(),
                                   raise_server_exceptions=False)
        client = apps[key]
        if path == '/api/photos/capture_date/apply':
            # Reach the apply transaction instead of stopping at a stale token.
            draft = {k: v for k, v in body.items() if k != 'preview_token'}
            preview = client.post('/api/photos/capture_date/preview', json=draft)
            assert preview.status_code == 200, preview.text
            body = {**draft, 'preview_token': preview.json()['preview_token']}
        if path == '/api/stacks/regroup/apply':
            preview = client.post('/api/stacks/regroup/preview', json={
                'selected_paths': body['selected_paths'], 'mode': body['mode']})
            assert preview.status_code == 200, preview.text
            body = {**body, 'expected_state': preview.json()['expected_state']}
        headers = {}
        if path == '/api/auth/cookie':
            # This handler requires the actual Bearer JWT in addition to the
            # test user's dependency override; exercise reconciliation itself.
            token = create_access_token({'sub': user.user_id, 'role': user.role,
                                         'edition': user.edition_authenticated})
            headers['Authorization'] = f'Bearer {token}'
        _cold_caches()
        with loop_guard() as hits:
            resp = client.request(method, path, params=params, json=body, headers=headers)
        if path == '/api/auth/cookie':
            assert resp.status_code == 204, resp.text
            assert resp.cookies['facet_auth'] == token
        # Successful admission returns before media work. Settle that real worker
        # before the next mutation, rather than testing an accidental lock refusal.
        if method == 'POST' and path.startswith('/api/export/sidecar_jobs') and resp.status_code == 202:
            from api.database import DEFAULT_DB_PATH
            settle_sidecar_job(DEFAULT_DB_PATH, resp.json()['id'], user.user_id)
        if statuses is not None:
            statuses.append((method, path, resp.status_code))
        found.extend(f"{method} {path}: {hit}" for hit in hits)
    return found


# The placeholders of the request lists, bound to real rows by the test below so
# that a handler runs to its end instead of stopping at its 404.
_PLACEHOLDER_PHOTO = '/nonexistent.jpg'
_PLACEHOLDER_ALBUM_ID = 1
_SHARE_TOKEN = 'x'  # the token ASYNC_EXTRA_ROUTES sends to /api/shared/album
# Required parameters the request lists leave out (they only assert "no 5xx").
_REQUIRED_PARAMS = {
    '/api/places/search': {'q': 'Berlin'},
    '/api/timeline/dates': {'year': 2026},
    '/api/timeline/months': {'year': 2026},
}

# Every request answers 2xx except these, each for a reason the guard cannot cheaply
# remove. Anything else that misses its 2xx fails the test, so a route that starts
# stopping at a 404 before its handler body runs does not pass unnoticed.
EXPECTED_NON_2XX = {
    # These route-coverage inputs intentionally name absent receipts/assets.
    # Signed members are valid, but fixture originals do not exist on disk.
    ('GET', '/api/shared/album/1/media/thumbnail'): 404,  # no thumbnail BLOB or original
    ('GET', '/api/shared/album/1/media/image'): 404,
    ('GET', '/api/shared/album/1/media/download'): 404,
    ('GET', '/api/logical_assets/review'): 404,
    ('GET', '/api/scan/faces/jobs/00000000000000000000000000000000'): 404,
    ('GET', '/api/scan/faces/jobs/00000000000000000000000000000000/items'): 404,
    ('GET', '/api/scan/jobs/00000000000000000000000000000000'): 404,
    ('GET', '/api/scan/retry/00000000000000000000000000000000'): 410,
    ('POST', '/api/scan/faces/start'): 409,
    ('POST', '/api/scan/faces/jobs/00000000000000000000000000000000/cancel'): 404,
    ('POST', '/api/faces/review/feedback'): 404,
    ('POST', '/api/faces/review/feedback/undo'): 404,
    ('POST', '/api/scan/retry/preview'): 409,
    ('POST', '/api/scan/retry/apply'): 410,
    ('POST', '/api/logical_assets/review'): 404,
    ('POST', '/api/logical_assets/preview'): 404,
    ('POST', '/api/logical_assets/apply'): 409,
    ('GET', '/api/download/options'): 404,  # the seeded row has no file on disk
    ('GET', '/api/frame/photos'): 404,  # frame.tokens is empty: the feature 404s
    ('GET', '/api/frame/next'): 404,
    ('GET', '/api/frame/image/1.deadbeef'): 404,
    ('GET', '/dav/nonexistent.jpg'): 404,  # upload.username is empty: /dav 404s
    ('GET', '/api/capsules/x/photos'): 404,  # capsule ids are computed; 'x' is none
    # A relative path (no leading slash) names no photo; the absolute form of the
    # same route is driven by PARAMETERISED_ROUTES and answers 200.
    ('GET', '/api/similar_photos/conftest-seeded/a.jpg'): 404,
    # The route-coverage request names a face id that does not exist, so the
    # handler's visibility check answers 404 after the body has started.
    ('POST', '/api/face/987654321/unassign'): 404,
    ('POST', '/api/face/987654321/ignore'): 404,
    ('POST', '/api/ignored-face/00000000-0000-0000-0000-000000000000/restore'): 404,
    # VLM unavailable: the pinned legacy profile has no captioner.
    ('POST', '/api/caption'): 503,
}


@pytest.fixture()
def seeded_album(seeded_photos):
    """An album shared under ``_SHARE_TOKEN`` holding the first seeded photo; its id."""
    conn = sqlite3.connect(os.environ["DB_PATH"])
    try:
        album_id = conn.execute(
            "INSERT INTO albums (user_id, name, share_token) VALUES (?, ?, ?)",
            (EDITION.user_id, "loop-guard album", _SHARE_TOKEN)).lastrowid
        conn.execute("INSERT INTO album_photos (album_id, photo_path) VALUES (?, ?)",
                     (album_id, seeded_photos[0]["path"]))
        conn.commit()
    finally:
        conn.close()
    yield album_id
    conn = sqlite3.connect(os.environ["DB_PATH"])
    try:
        conn.execute("DELETE FROM album_photos WHERE album_id = ?", (album_id,))
        conn.execute("DELETE FROM albums WHERE id = ?", (album_id,))
        conn.commit()
    finally:
        conn.close()


@pytest.fixture()
def seeded_history(seeded_photos):
    """A real, current entry owned by the request's principal, ready to revert."""
    client = TestClient(_user_app(EDITION))
    result = client.put('/api/photo/gps', json={
        'path': seeded_photos[0]['path'], 'gps_latitude': 77, 'gps_longitude': 88,
    })
    assert result.status_code == 200, result.text
    history = client.get('/api/organization_history')
    assert history.status_code == 200, history.text
    return history.json()['entries'][0]['id']


def _bind(requests, photo_path, album_id, history_id, job_id, stack_paths=None):
    """``requests`` with the photo and album placeholders replaced by real rows."""
    from api.shared_assets import shared_asset_reference
    with sqlite3.connect(os.environ['DB_PATH']) as conn:
        row_id = conn.execute('SELECT rowid FROM photos WHERE path=?', (photo_path,)).fetchone()[0]
    asset_id = shared_asset_reference(album_id, _SHARE_TOKEN, row_id, photo_path)
    def value(v):
        if v == _PLACEHOLDER_PHOTO:
            return photo_path
        if isinstance(v, list):
            return [value(item) for item in v]
        return v

    album_segment = f"/{_PLACEHOLDER_ALBUM_ID}/"
    for method, path, params, body, user in requests:
        if path.startswith('/api/export/sidecar_jobs/not-a-job'):
            path = path.replace('/not-a-job', '/' + job_id, 1)
        if method == 'POST' and path == '/api/stacks' and stack_paths:
            body = {'paths': stack_paths, 'cover_path': stack_paths[0]}
        if method == 'POST' and path.startswith('/api/stacks/regroup/') and stack_paths:
            body = {'selected_paths': stack_paths, 'mode': 'combine',
                    'paths': list(reversed(stack_paths)), 'cover_path': stack_paths[0],
                    'expected_state': '0' * 64}
        if method == 'POST' and path == '/api/export/sidecar_jobs':
            body = {'paths': [photo_path]}
        if path == '/api/organization_history/1/revert':
            path = f'/api/organization_history/{history_id}/revert'
        if path.startswith('/api/'):
            path = path.replace(_PLACEHOLDER_PHOTO, photo_path)
            if path.startswith(('/api/albums/', '/api/shared/album/')):
                path = (path + '/').replace(album_segment, f"/{album_id}/", 1).rstrip('/')
        params = {**_REQUIRED_PARAMS.get(path, {}), **{k: value(v) for k, v in params.items()}}
        if path.startswith('/api/shared/album/') and ('/media/' in path or path.endswith('/photo')):
            params = {**params, 'token': _SHARE_TOKEN, 'asset_id': asset_id}
        if params.get('album_id') == _PLACEHOLDER_ALBUM_ID:
            params['album_id'] = album_id
        if isinstance(body, dict):
            body = {k: value(v) for k, v in body.items()}
            if path in ('/api/photos/capture_date/preview', '/api/photos/capture_date/apply'):
                body = {**body, 'photo_paths': [photo_path]}
        yield method, path, params, body, user


def _answered_as_expected(method, path, status):
    # The seeded album id is allocated by SQLite and need not be 1.
    if path.startswith('/api/shared/album/') and '/media/' in path:
        parts = path.split('/')
        parts[4] = '1'
        path = '/'.join(parts)
    expected = EXPECTED_NON_2XX.get((method, path))
    return status == expected if expected is not None else 200 <= status < 300


def test_no_route_runs_a_blocking_opener_on_the_event_loop(seeded_photos, seeded_album,
                                                           seeded_history, seeded_sidecar_job, monkeypatch):
    from api.routers import scan
    monkeypatch.setitem(scan.VIEWER_CONFIG, 'features',
                        {**scan.VIEWER_CONFIG.get('features', {}), 'show_scan_button': True})
    statuses = []
    assert _drive(list(_bind(REQUESTS, seeded_photos[0]["path"], seeded_album, seeded_history, seeded_sidecar_job,
                             stack_paths=[photo["path"] for photo in seeded_photos[:2]])), statuses) == []
    assert [st for st in statuses if not _answered_as_expected(*st)] == []
    assert len(statuses) == len(REQUESTS)


def test_a_raw_download_converts_off_the_event_loop(tmp_path, seed_photos_prefix):
    """``/api/download`` of a standalone RAW decodes it with rawpy (seconds of CPU)."""
    raw = tmp_path / "frame.cr2"
    raw.write_bytes(b"not really a raw file")
    seed_photos_prefix(str(tmp_path), [{"path": str(raw), "filename": raw.name}])
    assert _drive([("GET", "/api/download", {"path": str(raw)}, None, EDITION)]) == []


def test_the_guard_flags_a_blocking_opener_on_the_loop():
    """Control: an async handler that opens a connection directly is caught, and the
    same open on a worker thread is not."""
    from fastapi import FastAPI
    app = FastAPI()

    @app.get("/on-loop")
    async def on_loop():
        try:
            sqlite3.connect(":memory:").close()
        except BlockingCallOnEventLoop:
            pass
        return {}

    @app.get("/off-loop")
    async def off_loop():
        await asyncio.to_thread(lambda: sqlite3.connect(":memory:").close())
        return {}

    client = TestClient(app)
    with loop_guard() as hits:
        client.get("/off-loop")
    assert hits == []
    with loop_guard() as hits:
        client.get("/on-loop")
    assert len(hits) == 1 and hits[0].startswith("sqlite3.connect")
    assert len(REQUESTS) > 80


@contextmanager
def _slow_db(seconds, entered=None):
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE photos (path TEXT PRIMARY KEY, clip_embedding BLOB);
        CREATE TABLE learned_scores (photo_path TEXT, learned_score REAL,
            comparison_count INTEGER, category TEXT, updated_at TEXT, user_id TEXT);
        CREATE TABLE stats_cache (key TEXT PRIMARY KEY, value TEXT, updated_at REAL);
    """)
    if entered is not None:
        entered.set()
    time.sleep(seconds)  # a cold full-table COUNT(*) on a large library
    try:
        yield conn
    finally:
        conn.close()


_RANKER_STALL_SECONDS = 4.0


@pytest.mark.asyncio
async def test_a_slow_ranker_status_does_not_hold_other_requests():
    app = create_app()
    app.dependency_overrides[get_optional_user] = lambda: CurrentUser(
        user_id="test", edition_authenticated=True)
    transport = httpx.ASGITransport(app=app)
    try:
        entered = threading.Event()
        with mock.patch("api.routers.ranker.get_db", lambda: _slow_db(_RANKER_STALL_SECONDS, entered)):
            async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
                await client.get("/health")  # the app's first request also builds the app
                started = time.monotonic()
                slow = asyncio.create_task(client.get("/api/ranker/status"))
                # /health must be sent while the handler is inside its stall, not
                # before the handler has started (when it would pass trivially).
                assert await asyncio.to_thread(entered.wait, 10)
                health = await client.get("/health")
                health_seconds = time.monotonic() - started
                held_by_ranker = slow.done()
                status = await slow
    finally:
        app.dependency_overrides.clear()
    assert health.status_code == 200
    assert status.status_code == 200, status.text
    # The ordering is the claim: /health answered while the ranker was still
    # stalled. A wall-clock bound alone flaked on a loaded CI runner (1.00s
    # against 0.75s), so the bound only has to sit well under the stall.
    assert not held_by_ranker, "/health only answered after the ranker finished"
    assert health_seconds < _RANKER_STALL_SECONDS * 0.75, f"/health waited {health_seconds:.2f}s behind the ranker"


def test_the_guard_flags_place_provider_on_the_loop():
    from api import place_search
    from fastapi import FastAPI
    app = FastAPI()

    @app.get('/search-on-loop')
    async def search_on_loop():
        return place_search.search('Berlin', ('installation', ''))

    @app.get('/search-off-loop')
    async def search_off_loop():
        return await asyncio.to_thread(place_search.search, 'Berlin', ('installation', ''))

    client = TestClient(app, raise_server_exceptions=False)
    _cold_caches()
    with loop_guard() as hits:
        assert client.get('/search-off-loop').status_code == 200
    assert hits == []
    # A cached result must not hide the provider boundary in the next request.
    _cold_caches()
    with loop_guard() as hits:
        assert client.get('/search-on-loop').status_code == 500
    assert len(hits) == 1 and hits[0].startswith('api.place_search._fetch')


def test_background_sidecar_file_work_does_not_run_on_the_event_loop(tmp_path, seed_photos_prefix, monkeypatch):
    from PIL import Image
    from api.routers import export
    image = tmp_path / 'loop-safe-export.jpg'
    Image.new('RGB', (10, 10)).save(image)
    seed_photos_prefix(str(tmp_path), [{'path': str(image), 'filename': image.name, 'star_rating': 4}])
    calls = []
    real_write = export._write_sidecars_for_paths
    def record_write(*args, **kwargs):
        calls.append((threading.current_thread().name, _on_event_loop()))
        return real_write(*args, **kwargs)
    monkeypatch.setattr(export, '_write_sidecars_for_paths', record_write)
    with loop_guard() as hits:
        response = TestClient(_user_app(EDITION)).post('/api/export/sidecar_jobs', json={'paths': [str(image)]})
        assert response.status_code == 202, response.text
        from api.database import DEFAULT_DB_PATH
        status = settle_sidecar_job(DEFAULT_DB_PATH, response.json()['id'], EDITION.user_id)
    assert hits == []
    assert calls == [('facet-sidecar-export', False)]
    assert status['written'] == 1 and status['errors'] == 0
    assert os.path.isfile(str(image) + '.xmp')
