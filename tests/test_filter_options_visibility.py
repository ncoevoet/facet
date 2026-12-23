"""Regression tests for the filter-options visibility short-circuit (A6 #1).

The bug: ``api.routers.filter_options._vis_where`` returned ``('', [])`` for an
anonymous request *without ever calling* ``get_visibility_clause``. On a locked
or multi-user install ``get_visibility_clause(None)`` returns a fail-closed
``0=1`` clause, so short-circuiting before that call served whole-library
metadata (cameras, lenses, tags, persons, categories, …) to anonymous callers.

The fix must ALWAYS resolve the clause first, exactly like ``stats._vis_where``.

These tests monkeypatch ``get_visibility_clause`` (a DB helper), never the auth
dependencies — per the repo LAW, auth is swapped via the shared conftest
``anonymous_client`` fixture / ``app.dependency_overrides`` only.
"""

import json
import sqlite3

import pytest

from api.routers import filter_options
from db.file_state import on_disk_sql


def test_vis_where_calls_visibility_clause_for_anonymous(monkeypatch):
    """Anonymous (user=None) must still consult get_visibility_clause.

    This is the core regression guard: the old short-circuit returned before
    the call, so the spy would record nothing.
    """
    seen = []

    def spy(user_id):
        seen.append(user_id)
        return '1=1', []

    monkeypatch.setattr(filter_options, 'get_visibility_clause', spy)

    filter_options._vis_where(None)

    assert seen == [None], "get_visibility_clause must be called with None for anon"


def test_vis_where_fails_closed_on_locked_install(monkeypatch):
    """When the clause denies anon (0=1) the fragment must carry it through."""
    monkeypatch.setattr(
        filter_options, 'get_visibility_clause', lambda user_id: ('0=1', [])
    )

    frag, params = filter_options._vis_where(None)

    assert frag == ' AND 0=1 AND ' + on_disk_sql()
    assert params == []


def test_vis_where_open_install_returns_only_the_on_disk_filter(monkeypatch):
    """On a fully open install (1=1) the fragment collapses to the on-disk filter."""
    monkeypatch.setattr(
        filter_options, 'get_visibility_clause', lambda user_id: ('1=1', [])
    )

    assert filter_options._vis_where(None) == (' AND ' + on_disk_sql(), [])


def test_vis_where_passes_authenticated_user_id(monkeypatch):
    """An authenticated user forwards its user_id and the returned params."""
    seen = []

    def spy(user_id):
        seen.append(user_id)
        return 'path LIKE ?', ['/u/alice/%']

    monkeypatch.setattr(filter_options, 'get_visibility_clause', spy)

    class _U:
        user_id = 'alice'

    frag, params = filter_options._vis_where(_U())

    assert seen == ['alice']
    assert frag == ' AND path LIKE ? AND ' + on_disk_sql()
    assert params == ['/u/alice/%']


def test_filter_options_cameras_anonymous_hits_visibility_clause(
    anonymous_client, monkeypatch
):
    """End-to-end via the shared anonymous_client fixture.

    Proves the endpoint path resolves visibility for the anonymous (None) user
    rather than short-circuiting. The spy forces a fail-closed clause so the
    response is empty even if the library holds cameras.
    """
    seen = []

    def spy(user_id):
        seen.append(user_id)
        return '0=1', []

    monkeypatch.setattr(filter_options, 'get_visibility_clause', spy)

    resp = anonymous_client.get('/api/filter_options/cameras')

    assert resp.status_code == 200
    assert None in seen, "anon endpoint must resolve visibility for user_id=None"
    assert resp.json()['cameras'] == []


# ---------------------------------------------------------------------------
# The cache short-circuit.
#
# Resolving the clause is not the same as applying it. ``_vis_where`` is
# correct now, but ``_cached_filter_query`` returned the cached payload BEFORE
# running the query the clause lives in, so a restricted caller still got the
# whole-library answer. The tests above cannot catch that: nothing populates
# the stats cache during a test run, so the cache branch is never taken and
# they pass without ever exercising it. These force the cache hit.
# ---------------------------------------------------------------------------

import db as db_module  # noqa: E402

LEAKED = [['SECRET CAMERA', 42]]


def _force_fresh_cache(monkeypatch, payload=LEAKED):
    """Make every cache lookup a hit, as `database.py --refresh-stats` would."""
    monkeypatch.setattr(db_module, 'get_cached_stat', lambda *a, **k: (payload, True))


def test_cache_hit_is_bypassed_when_visibility_restricts(monkeypatch, anonymous_client):
    """A restricted caller must not be served the library-wide cached payload."""
    _force_fresh_cache(monkeypatch)
    monkeypatch.setattr(filter_options, 'get_visibility_clause', lambda user_id: ('0=1', []))

    resp = anonymous_client.get('/api/filter_options/cameras')

    assert resp.status_code == 200
    assert resp.json()['cameras'] == [], "cached whole-library payload leaked past the visibility clause"


def test_cache_hit_is_bypassed_for_person_names(monkeypatch, anonymous_client):
    """Person names are the most sensitive thing these dropdowns carry."""
    _force_fresh_cache(monkeypatch, [[1, 'Alice', 12]])
    monkeypatch.setattr(filter_options, 'get_visibility_clause', lambda user_id: ('0=1', []))

    resp = anonymous_client.get('/api/filter_options/persons')

    assert resp.status_code == 200
    assert resp.json()['persons'] == [], "cached person names leaked to a restricted caller"


def test_cache_is_still_used_on_an_open_install(monkeypatch, anonymous_client):
    """The bypass must not cost every open install its cache."""
    _force_fresh_cache(monkeypatch)
    monkeypatch.setattr(filter_options, 'get_visibility_clause', lambda user_id: ('1=1', []))

    resp = anonymous_client.get('/api/filter_options/cameras')

    assert resp.status_code == 200
    assert resp.json() == {'cameras': LEAKED, 'cached': True}


# ---------------------------------------------------------------------------
# The two endpoints that own a PRIVATE cache branch.
#
# ``_cached_filter_query`` was fixed to consult ``vis``, but ``tags`` and
# ``colors`` do not use it — each re-implements the cache-then-query dance
# inline and gated it on ``is_multi_user_enabled()`` alone. A single-user
# install with a viewer password resolves ``vis`` to ``' AND 0=1'`` while
# ``is_multi_user_enabled()`` stays False, so both kept serving (and, for
# colours, kept WRITING) the whole-library payload.
# ---------------------------------------------------------------------------

SECRET_TAGS = [['SECRET-TAG', 7]]
SECRET_COLORS = [['warm', 99]]


def test_tags_cache_hit_is_bypassed_when_visibility_restricts(monkeypatch, anonymous_client):
    """The tag list is the private-cache twin of the cameras leak."""
    _force_fresh_cache(monkeypatch, SECRET_TAGS)
    monkeypatch.setattr(filter_options, 'get_visibility_clause', lambda user_id: ('0=1', []))

    resp = anonymous_client.get('/api/filter_options/tags')

    assert resp.status_code == 200
    assert resp.json()['tags'] == [], (
        "cached whole-library tag list leaked past the visibility clause"
    )


def test_tags_cache_is_still_used_on_an_open_install(monkeypatch, anonymous_client):
    """The bypass must not cost an open install its tag cache."""
    _force_fresh_cache(monkeypatch, SECRET_TAGS)
    monkeypatch.setattr(filter_options, 'get_visibility_clause', lambda user_id: ('1=1', []))

    resp = anonymous_client.get('/api/filter_options/tags')

    assert resp.status_code == 200
    assert resp.json() == {'tags': SECRET_TAGS, 'cached': True}


def test_colors_cache_hit_is_bypassed_when_visibility_restricts(monkeypatch, anonymous_client):
    """Colour facets are cached under two private keys; both must be skipped."""
    _force_fresh_cache(monkeypatch, SECRET_COLORS)
    monkeypatch.setattr(filter_options, 'get_visibility_clause', lambda user_id: ('0=1', []))

    resp = anonymous_client.get('/api/filter_options/colors')

    assert resp.status_code == 200
    body = resp.json()
    assert body['temps'] == [], "cached whole-library colour temps leaked"
    assert body['hue_buckets'] == [], "cached whole-library hue buckets leaked"


def test_colors_cache_is_still_used_on_an_open_install(monkeypatch, anonymous_client):
    """The bypass must not cost an open install its colour cache."""
    _force_fresh_cache(monkeypatch, SECRET_COLORS)
    monkeypatch.setattr(filter_options, 'get_visibility_clause', lambda user_id: ('1=1', []))

    resp = anonymous_client.get('/api/filter_options/colors')

    assert resp.status_code == 200
    assert resp.json() == {
        'temps': SECRET_COLORS, 'hue_buckets': SECRET_COLORS, 'cached': True,
    }


COLOR_CACHE_KEYS = ('color_temps', 'color_hue_buckets')
COLORS_PREFIX = '/filteropt-colors/'


def _read_color_cache():
    conn = sqlite3.connect(db_module.DEFAULT_DB_PATH)
    try:
        return {
            key: conn.execute(
                "SELECT value FROM stats_cache WHERE key = ?", (key,)
            ).fetchone()
            for key in COLOR_CACHE_KEYS
        }
    finally:
        conn.close()


def _clear_color_cache():
    conn = sqlite3.connect(db_module.DEFAULT_DB_PATH)
    try:
        for key in COLOR_CACHE_KEYS:
            conn.execute("DELETE FROM stats_cache WHERE key = ?", (key,))
        conn.commit()
    finally:
        conn.close()


def test_colors_cache_is_not_poisoned_by_a_restricted_caller(
    monkeypatch, anonymous_client, seed_photos_prefix
):
    """A cache MISS is the second half of the same bug.

    The restricted caller computes the facets under ``AND 0=1``, gets nothing,
    and the old ``use_cache`` flag then persisted those empty lists into the
    whole-library ``stats_cache`` row — blanking the real user's colour filter
    for the full 300s TTL.
    """
    seed_photos_prefix(COLORS_PREFIX, [
        {'path': COLORS_PREFIX + 'warm.jpg', 'filename': 'warm.jpg',
         'color_temp': 'warm', 'dominant_hue': 20.0},
    ])
    monkeypatch.setattr(db_module, 'get_cached_stat', lambda *a, **k: (None, False))
    monkeypatch.setattr(filter_options, 'get_visibility_clause', lambda user_id: ('0=1', []))
    _clear_color_cache()

    try:
        resp = anonymous_client.get('/api/filter_options/colors')

        assert resp.status_code == 200
        assert resp.json()['temps'] == []
        assert _read_color_cache() == {key: None for key in COLOR_CACHE_KEYS}, (
            "the restricted caller's empty result was written into the "
            "whole-library colour cache"
        )
    finally:
        _clear_color_cache()


def test_colors_cache_is_written_on_an_open_install(
    monkeypatch, anonymous_client, seed_photos_prefix
):
    """The write path must survive: an unrestricted miss still populates the cache."""
    seed_photos_prefix(COLORS_PREFIX, [
        {'path': COLORS_PREFIX + 'warm.jpg', 'filename': 'warm.jpg',
         'color_temp': 'warm', 'dominant_hue': 20.0},
    ])
    monkeypatch.setattr(db_module, 'get_cached_stat', lambda *a, **k: (None, False))
    monkeypatch.setattr(filter_options, 'get_visibility_clause', lambda user_id: ('1=1', []))
    _clear_color_cache()

    try:
        resp = anonymous_client.get('/api/filter_options/colors')

        assert resp.status_code == 200
        assert ['warm', 1] in resp.json()['temps']
        cached = _read_color_cache()
        assert cached['color_temps'] is not None, "open install lost its colour cache write"
        assert json.loads(cached['color_temps'][0]) == [['warm', 1]]
    finally:
        _clear_color_cache()


def test_type_counts_do_not_reuse_open_counts_after_install_is_locked(
    monkeypatch, anonymous_client, seed_photos_prefix
):
    """Real SQL and endpoint: a warm open-install cache must not answer anon after lock."""
    import api.db_helpers as helpers
    import api.types as types

    seed_photos_prefix('/type-count-scope/', [
        {'path': '/type-count-scope/private.jpg', 'filename': 'private.jpg'},
    ])
    monkeypatch.setattr(types, '_photo_types_cache', {'data': {}})
    monkeypatch.setattr(helpers, 'is_access_controlled_install', lambda: False)
    response = anonymous_client.get('/api/type_counts', params={
        'hide_blinks': '0', 'hide_bursts': '0', 'hide_duplicates': '0',
        'hide_brackets': '0', 'hide_panoramas': '0',
    })
    assert response.status_code == 200
    assert any(t['id'] == '' and t['count'] >= 1 for t in response.json()['types'])

    monkeypatch.setattr(helpers, 'is_access_controlled_install', lambda: True)
    locked = anonymous_client.get('/api/type_counts', params={
        'hide_blinks': '0', 'hide_bursts': '0', 'hide_duplicates': '0',
        'hide_brackets': '0', 'hide_panoramas': '0',
    })
    assert locked.status_code == 200
    assert locked.json()['types'] == []

    monkeypatch.setattr(helpers, 'is_access_controlled_install', lambda: False)
    assert types.get_photo_types() == response.json()['types']


def test_type_counts_reauthorize_changed_roots_for_the_same_user(
    monkeypatch, seed_photos_prefix
):
    import api.db_helpers as helpers
    import api.types as types

    seed_photos_prefix('/type-count-roots/', [
        {'path': '/type-count-roots/a.jpg', 'filename': 'a.jpg'},
        {'path': '/type-count-roots/b.jpg', 'filename': 'b.jpg'},
    ])
    monkeypatch.setattr(types, '_photo_types_cache', {'data': {}})
    allowed = ['/type-count-roots/a.jpg', '/type-count-roots/b.jpg']
    monkeypatch.setattr(helpers, 'get_visibility_clause',
                        lambda user_id, table_alias='photos': ('photos.path IN (' + ','.join('?' for _ in allowed) + ')', list(allowed)))
    first = types.get_photo_types(user_id='alice')
    assert next(t['count'] for t in first if t['id'] == '') == 2
    allowed[:] = ['/type-count-roots/a.jpg']
    narrowed = types.get_photo_types(user_id='alice')
    assert next(t['count'] for t in narrowed if t['id'] == '') == 1
    allowed[:] = ['/type-count-roots/not-authorized.jpg']
    assert types.get_photo_types(user_id='alice') == []


@pytest.fixture()
def two_accounts(monkeypatch, seed_people):
    """The reader may see ``mine/`` only; one folder holds both accounts' photos."""
    shared = '/folder-vis/'
    mine, theirs = shared + 'mine/', shared + 'theirs/'
    me, them = seed_people.person('Me'), seed_people.person('Them')
    seed_people.face(seed_people.photo(mine, 'a.jpg', camera_model='my-cam'), me)
    seed_people.face(seed_people.photo(theirs, 'b.jpg', camera_model='their-cam'), them)
    monkeypatch.setattr(filter_options, 'get_visibility_clause',
                        lambda user_id: ('photos.path LIKE ?', [mine + '%']))
    return shared, theirs, me, them


@pytest.mark.parametrize('folder', ['shared', 'theirs', 'none'])
def test_folder_scope_reveals_nothing_hidden(edition_client, two_accounts, folder):
    shared, theirs, me, them = two_accounts
    params = {} if folder == 'none' else {'path_prefix': shared if folder == 'shared' else theirs}
    cameras = edition_client.get('/api/filter_options/cameras', params=params).json()['cameras']
    persons = edition_client.get('/api/filter_options/persons',
                                 params={**params, 'ids': f'{me},{them}'}).json()['persons']

    assert 'their-cam' not in [c[0] for c in cameras]
    assert them not in [p[0] for p in persons]
    if folder != 'theirs':
        assert ['my-cam', 1] in cameras
        assert me in [p[0] for p in persons]


def test_folder_tags_count_only_visible_photos(edition_client, two_accounts, monkeypatch):
    from tests.conftest import _TEST_DB_FILE
    shared, theirs, _, _ = two_accounts
    monkeypatch.setattr(filter_options, '_tag_tables_ready', lambda: (True, True))
    mine = shared + 'mine/a.jpg'
    with sqlite3.connect(_TEST_DB_FILE.name) as conn:
        conn.executemany('INSERT INTO photo_tags (photo_path, tag) VALUES (?, ?)',
                         [(mine, 'sea'), (theirs + 'b.jpg', 'sea'), (theirs + 'b.jpg', 'their-ai')])
        conn.executemany("INSERT INTO photo_manual_tags (photo_path, tag, source) VALUES (?, ?, 'user')",
                         [(mine, 'my-word'), (theirs + 'b.jpg', 'their-word')])
    try:
        for query in ('', 'e'):
            tags = edition_client.get('/api/filter_options/tags',
                                      params={'path_prefix': shared, 'query': query}).json()['tags']
            assert tags == [t for t in (['my-word', 1], ['sea', 1]) if query in t[0]]
    finally:
        with sqlite3.connect(_TEST_DB_FILE.name) as conn:
            for table in ('photo_tags', 'photo_manual_tags'):
                conn.execute(f'DELETE FROM {table} WHERE photo_path LIKE ?', (shared + '%',))
