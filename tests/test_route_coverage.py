"""End-to-end route coverage smoke test.

Drives every GET route the FastAPI app exposes and asserts the response
isn't a 5xx. This is the "browser tests for all methods" safety net —
it can't catch UI rendering bugs (it doesn't run the Angular SPA) but
it catches every backend endpoint that breaks under refactors, schema
drift, or dependency rewiring.

Each route is exercised in two flavours where it matters:

* Anonymous (no auth headers) — public routes must serve, protected
  routes must 401/403, never 500.
* Edition / superadmin — routes that need auth must serve.

Routes that take a non-trivial path parameter (``/api/photo``,
``/api/person/{id}/faces``, ``/api/album/{id}``, ...) are listed
explicitly with a known-bad value so we still trip the auth gate but
exit through the proper 401/404 path.
"""

from __future__ import annotations

import pytest


# ---------------------------------------------------------------------------
# Top-level route inventory — these are GETs that take no required params or
# accept defaults. The list mirrors the @router.get('...') declarations across
# api/routers/*.py and is intentionally explicit (rather than introspecting
# `app.routes`) so a missing route surfaces as a test gap, not a silent skip.
# ---------------------------------------------------------------------------

PUBLIC_ROUTES = [
    '/health',
    '/ready',
    '/api/config',
    '/api/i18n/languages',
    '/api/i18n/en',
    '/api/i18n/fr',
    '/api/i18n/de',
    '/api/i18n/es',
    '/api/i18n/it',
    '/api/i18n/pt',
]

# Routes exercised here with an edition session. Most only need *some* authenticated
# user; a few (e.g. /api/plugins, the comparison reads) are edition-only since an
# install without viewer.edition_password became read-only.
AUTH_ROUTES = [
    '/api/manual_tags/hierarchy',
    '/api/export/sidecar_jobs',
    '/api/organization_history',
    '/api/photos',
    '/api/photos/review_progress',
    '/api/type_counts',
    '/api/folders',
    '/api/faces/review',
    '/api/filter_options/cameras',
    '/api/filter_options/lenses',
    '/api/filter_options/tags',
    '/api/filter_options/apertures',
    '/api/filter_options/focal_lengths',
    '/api/filter_options/categories',
    '/api/filter_options/narrative_moments',
    '/api/filter_options/persons',
    '/api/filter_options/patterns',
    '/api/stats/overview',
    '/api/stats/score_distribution',
    '/api/stats/metric_distribution',
    '/api/stats/top_cameras',
    '/api/stats/categories',
    '/api/stats/gear',
    '/api/stats/settings',
    '/api/stats/timeline',
    '/api/stats/correlations',
    '/api/timeline',
    '/api/timeline/dates',
    '/api/timeline/years',
    '/api/timeline/months',
    '/api/memories',
    '/api/albums',
    '/api/capsules',
    '/api/photos/map/count',
    '/api/places',
    '/api/places/search',
    '/api/merge_suggestions',
    '/api/plugins',
    '/api/burst-groups',
    '/api/culling-groups',
    '/api/similar-groups',
    '/api/scenes',
    '/api/comparison/stats',
    '/api/comparison/coverage',
    '/api/comparison/confidence',
    '/api/comparison/history',
    '/api/config/weight_snapshots',
]

# Routes that require auth AND take a query/path parameter. We pass a known
# value or a deliberately bogus one — the assertion is just "no 5xx".
PARAMETERISED_ROUTES = [
    ('/api/shared/album/1/photo', {'asset_id': '1.' + '0' * 64, 'token': 'invalid'}),
    ('/api/shared/album/1/media/thumbnail', {'asset_id': '1.' + '0' * 64, 'token': 'invalid'}),
    ('/api/shared/album/1/media/image', {'asset_id': '1.' + '0' * 64, 'token': 'invalid'}),
    ('/api/shared/album/1/media/download', {'asset_id': '1.' + '0' * 64, 'token': 'invalid'}),
    ('/api/logical_assets/review', {'asset_id': 'a' * 32}),
    ('/api/logical_assets/by-photo', {'path': '/nonexistent.jpg'}),
    ('/api/stacks/by-photo', {'path': '/nonexistent.jpg'}),
    ('/api/stacks/nonexistent', {}),
    ('/api/export/sidecar_jobs/not-a-job', {}),
    ('/api/search', {'q': 'test', 'limit': 10}),
    ('/api/photo', {'path': '/nonexistent.jpg'}),
    ('/api/critique', {'path': '/nonexistent.jpg'}),
    ('/api/caption', {'path': '/nonexistent.jpg'}),
    ('/api/photo/faces', {'path': '/nonexistent.jpg'}),
    ('/api/photo/key_subject', {'path': '/nonexistent.jpg'}),
    ('/api/download/options', {'path': '/nonexistent.jpg'}),
    ('/api/similar_photos//nonexistent.jpg', {}),
    ('/api/photos/map', {'bounds': '-90,-180,90,180', 'limit': 5}),
    ('/api/filter_options/location_name', {'lat': 48.85, 'lng': 2.35}),
    ('/api/scenes', {'album_id': 1, 'date_from': '2024:06:15 00:00:00', 'date_to': '2024:06:15 23:59:59'}),
    ('/api/culling-groups', {'album_id': 1, 'date_from': '2024:06:15 00:00:00', 'date_to': '2024:06:15 23:59:59'}),
    ('/api/culling-groups', {'group_by': 'scene'}),
    ('/api/culling-groups', {'group_by': 'burst'}),
    ('/api/culling-groups', {'group_by': 'similar'}),
    ('/api/frame/photos', {'token': 'x'}),
    ('/api/frame/next', {'token': 'x'}),
    ('/api/frame/image/1.deadbeef', {'token': 'x'}),
    ('/dav/nonexistent.jpg', {}),
    # Date-scoped, NOT album-scoped: the fixture DB seeds no album, so an
    # album_id here 404s in the access check and the handler never runs.
    ('/api/culling/suggest_profile', {'date_from': '2024:06:15 00:00:00', 'date_to': '2024:06:15 23:59:59'}),
]

# POST routes with a minimal valid-shaped body naming a photo that does not exist:
# the handler runs (validation passes) and ends in a 4xx or an empty success.
POST_ROUTES = [
    ('/api/scan/faces/start', {'job_id': '0' * 32, 'confirm': True, 'expected_model': 'unavailable-fixture-model'}),
    ('/api/scan/faces/jobs/' + '0' * 32 + '/cancel', {'confirm': True, 'job_id': '0' * 32}),
    ('/api/faces/review/feedback', {'face_id': 987654321, 'person_id': 987654321,
                                    'identity_token': '0' * 64, 'expected_person_name': 'Absent'}),
    ('/api/faces/review/feedback/undo', {'face_id': 987654321, 'person_id': 987654321,
                                         'identity_token': '0' * 64, 'expected_person_name': 'Absent', 'receipt_id': '0' * 32}),
    ('/api/scan/retry/preview', {'run_id': 1}),
    ('/api/scan/retry/apply', {'plan_id': '0' * 32, 'confirm': True}),
    ('/api/auth/cookie', {}),
    ('/api/stacks', {'paths': ['/none/a.jpg', '/none/b.jpg'], 'cover_path': '/none/a.jpg'}),
    ('/api/logical_assets/review', {'asset_id': 'a' * 32, 'group_revision': 1, 'revision': 0, 'input_token': 'b' * 64, 'patch': {'star_rating': 3}}),
    ('/api/logical_assets/preview', {'operation': 'create', 'paths': ['/none/a.jpg', '/none/a.CR2'], 'primary_path': '/none/a.jpg'}),
    ('/api/logical_assets/apply', {'change': {'operation': 'create', 'paths': ['/none/a.jpg', '/none/a.CR2'], 'primary_path': '/none/a.jpg'}, 'preview_token': 'invalid'}),
    ('/api/stacks/regroup/preview', {'selected_paths': ['/none/a.jpg', '/none/b.jpg']}),
    ('/api/stacks/regroup/apply', {'selected_paths': ['/none/a.jpg', '/none/b.jpg'],
                                'paths': ['/none/a.jpg', '/none/b.jpg'], 'cover_path': '/none/a.jpg',
                                'expected_state': '0' * 64}),
    ('/api/stacks/suggestions', {'filters': {}}),
    ('/api/stacks/suggestions/dismissals', {'kind': 'burst', 'paths': ['/none/a.jpg', '/none/b.jpg']}),
    ('/api/export/sidecar_jobs', {}),
    ('/api/export/sidecar_jobs/not-a-job/cancel', {}),
    ('/api/export/sidecar_jobs/not-a-job/retry', {}),
    ('/api/organization_history/1/revert', {}),
    ('/api/organization_history/undo', {}),
    ('/api/organization_history/redo', {}),
    ('/api/photos/capture_date/preview', {'photo_paths': [], 'offset_seconds': 1}),
    ('/api/photos/capture_date/apply', {'photo_paths': [], 'offset_seconds': 1, 'preview_token': 'stale'}),
    ('/api/photos/batch_gps', {'photo_paths': ['/nonexistent.jpg'], 'gps_latitude': 1, 'gps_longitude': 2, 'preview': True}),
    ('/api/photo/set_rating', {'photo_path': '/nonexistent.jpg', 'rating': 3}),
    ('/api/photo/toggle_favorite', {'photo_path': '/nonexistent.jpg'}),
    ('/api/photo/toggle_rejected', {'photo_path': '/nonexistent.jpg'}),
    ('/api/critique/vlm', {'path': '/nonexistent.jpg'}),
    ('/api/caption', {'path': '/nonexistent.jpg'}),
    ('/api/photos/key_subjects', {'paths': []}),
    ('/api/person/1/face_boxes', {'paths': ['/nonexistent.jpg']}),
    ('/api/face/987654321/unassign', {}),
    ('/api/faces/unassign', {'face_ids': [987654321]}),
    ('/api/face/987654321/ignore', {'photo_path': '/nonexistent.jpg'}),
    ('/api/ignored-face/00000000-0000-0000-0000-000000000000/restore', {'photo_path': '/nonexistent.jpg'}),
    ('/api/photos/batch_favorite', {'photo_paths': ['/nonexistent.jpg']}),
    ('/api/photos/batch_rating', {'photo_paths': ['/nonexistent.jpg'], 'rating': 3}),
    ('/api/lightroom/manifest', {'paths': ['/nonexistent.jpg']}),
    ('/api/lightroom/import', {'format': 'facet-lightroom-state', 'version': 1, 'photos': []}),
]

# Routes that require superadmin (scan).
SUPERADMIN_ROUTES = [
    '/api/scan/faces/preview',
    '/api/scan/faces/jobs',
    '/api/scan/faces/jobs/' + '0' * 32,
    '/api/scan/faces/jobs/' + '0' * 32 + '/items',
    '/api/immich/diagnostics',
    '/api/scan/status',
    '/api/scan/directories',
    '/api/scan/runs',
    '/api/scan/jobs/' + '0' * 32,
    '/api/scan/retry/' + '0' * 32,
]


def _is_acceptable(status: int) -> bool:
    """A route passed the smoke test if it returns anything but a 5xx."""
    return 100 <= status < 500


class TestPublicRoutes:
    @pytest.mark.parametrize('path', PUBLIC_ROUTES)
    def test_anonymous_no_5xx(self, client, path):
        resp = client.get(path)
        assert _is_acceptable(resp.status_code), (
            f"{path} -> {resp.status_code} body={resp.text[:200]}"
        )


class TestAuthenticatedRoutes:
    @pytest.mark.parametrize('path', AUTH_ROUTES)
    def test_anonymous_no_5xx(self, client, path):
        # Anonymous hit: should be 401/403/200 depending on auth mode.
        resp = client.get(path)
        assert _is_acceptable(resp.status_code), (
            f"{path} -> {resp.status_code} body={resp.text[:200]}"
        )

    @pytest.mark.parametrize('path', AUTH_ROUTES)
    def test_edition_user_no_5xx(self, edition_client, path):
        resp = edition_client.get(path)
        assert _is_acceptable(resp.status_code), (
            f"{path} -> {resp.status_code} body={resp.text[:200]}"
        )


class TestParameterisedRoutes:
    @pytest.mark.parametrize('path,params', PARAMETERISED_ROUTES)
    def test_edition_user_no_5xx(self, edition_client, path, params):
        resp = edition_client.get(path, params=params)
        assert _is_acceptable(resp.status_code), (
            f"{path}?{params} -> {resp.status_code} body={resp.text[:200]}"
        )


class TestSuperadminRoutes:
    @pytest.mark.parametrize('path', SUPERADMIN_ROUTES)
    def test_superadmin_no_5xx(self, superadmin_client, path):
        resp = superadmin_client.get(path)
        assert _is_acceptable(resp.status_code), (
            f"{path} -> {resp.status_code} body={resp.text[:200]}"
        )

    @pytest.mark.parametrize('path', SUPERADMIN_ROUTES)
    def test_regular_user_denied(self, regular_client, path):
        # Confirms the auth gate is wired up — regular users can't see scan ops.
        resp = regular_client.get(path)
        assert resp.status_code in (401, 403), (
            f"{path} should require superadmin, got {resp.status_code}"
        )


class TestPostRoutesAcceptValidShape:
    """A handful of POST endpoints that take small JSON payloads.

    Each request passes a minimal valid-shaped body; the response is allowed to
    be a 400/404 (no matching data) but must not 5xx.
    """

    @pytest.mark.parametrize('path,body', POST_ROUTES)
    def test_edition_user_no_5xx(self, edition_client, path, body):
        resp = edition_client.post(path, json=body)
        assert _is_acceptable(resp.status_code), (
            f"{path} {body} -> {resp.status_code} body={resp.text[:200]}"
        )

    def test_immich_webhook_disabled_returns_404(self, client):
        # immich.webhook.token_env is unset in the test config, so the
        # endpoint must 404 rather than 401/403/5xx — the same "empty means
        # the whole feature is disabled" idiom as frame.tokens/upload.username.
        resp = client.post(
            '/api/immich/webhook',
            json={'asset': {'originalPath': '/nonexistent.jpg'}},
        )
        assert resp.status_code == 404, f"-> {resp.status_code}"


class TestAngularSpaShell:
    """The Angular SPA shell catch-all route — every UI deep link must serve
    `index.html` so the router can take over. If this regresses, refresh on
    any nested URL would 404.
    """

    @pytest.mark.parametrize('path', [
        '/',
        '/gallery',
        '/timeline',
        '/albums',
        '/persons',
        '/stats',
        '/capsules',
        '/folders',
        '/culling',
        '/map',
        '/compare',
        '/shared/album/123',
    ])
    def test_spa_shell_serves_index_or_redirects(self, client, path):
        resp = client.get(path, follow_redirects=False)
        # 200 (index.html), 304 (cached), 307/308 (trailing-slash redirect)
        # or 404 (dist not built in this env) are all "not a backend crash".
        assert resp.status_code in (200, 204, 301, 302, 304, 307, 308, 404), (
            f"{path} -> {resp.status_code}"
        )

    @pytest.mark.parametrize('path', ['/ngsw.json', '/ngsw-worker.js'])
    def test_service_worker_files_are_no_cache(self, client, path):
        resp = client.get(path)
        if resp.status_code == 404:
            pytest.skip('client dist not built in this environment')
        assert resp.status_code == 200, f"{path} -> {resp.status_code}"
        assert 'no-cache' in resp.headers.get('cache-control', ''), (
            f"{path} cache-control={resp.headers.get('cache-control')!r}"
        )

    def test_unmatched_api_route_returns_json_404(self, client):
        resp = client.get('/api/definitely-not-a-route')
        assert resp.status_code == 404, f"-> {resp.status_code}"
        assert resp.headers.get('content-type', '').startswith('application/json'), (
            f"content-type={resp.headers.get('content-type')!r}"
        )
        assert resp.json().get('detail') == 'Not Found'

    def test_client_route_serves_index_html(self, client):
        resp = client.get('/gallery', follow_redirects=False)
        if resp.status_code == 404:
            pytest.skip('client dist not built in this environment')
        assert resp.status_code == 200, f"-> {resp.status_code}"
        assert 'text/html' in resp.headers.get('content-type', ''), (
            f"content-type={resp.headers.get('content-type')!r}"
        )


def test_capture_date_reset_missing_photo(edition_client):
    assert edition_client.delete('/api/photo/capture_date', params={'path': '/missing.jpg'}).status_code == 404
