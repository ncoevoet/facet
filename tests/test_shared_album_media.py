"""Real temporary files prove token-scoped media bytes and live membership refusal."""

import sqlite3
import os
from pathlib import Path

import pytest
from PIL import Image

from tests.conftest import _TEST_DB_FILE, shared_asset


@pytest.fixture
def shared_media(tmp_path, seed_photos_prefix, album_factory, monkeypatch):
    from api.config import VIEWER_CONFIG

    monkeypatch.setitem(VIEWER_CONFIG, 'password', 'fixture-protected-install')
    prefix = str(tmp_path) + os.sep
    path = prefix + 'chosen.jpg'
    other = prefix + 'other.jpg'
    for target, color in ((path, (32, 64, 96)), (other, (192, 48, 16))):
        Image.new('RGB', (24, 16), color).save(target)
    data = Path(path).read_bytes()
    other_data = Path(other).read_bytes()
    assert data != other_data
    seed_photos_prefix(prefix, [
        {'path': path, 'filename': 'chosen.jpg', 'thumbnail': data},
        {'path': other, 'filename': 'other.jpg', 'thumbnail': other_data},
    ])
    album = album_factory(prefix, 'fixture-album-media', 'Chosen')(
        member_names=('chosen.jpg',))
    return album, path, other, data


def _asset(album, path, token='fixture-album-media'):
    return shared_asset(album, token, path)


@pytest.mark.parametrize('kind,ordinary_url', [
    ('thumbnail', '/thumbnail'), ('image', '/image'), ('download', '/api/download'),
])
def test_protected_anonymous_member_bytes_only(kind, ordinary_url, shared_media, anonymous_client, edition_client):
    album, path, other, data = shared_media
    base = f'/api/shared/album/{album}/media/{kind}'
    response = anonymous_client.get(base, params={'asset_id': _asset(album, path), 'token': 'fixture-album-media'})
    assert response.status_code == 200, response.text
    assert response.content == data
    assert response.headers['cache-control'] == 'private, no-store'
    for target, token in [(other, 'fixture-album-media'), (path, 'invalid'), (path, '')]:
        refused = anonymous_client.get(base, params={'asset_id': _asset(album, target), 'token': token})
        assert refused.status_code == 404
    # Public album tokens must not authenticate the ordinary library endpoints.
    authorized = edition_client.get(ordinary_url, params={'path': path})
    assert authorized.status_code == 200, authorized.text
    assert authorized.content == data
    ordinary = anonymous_client.get(ordinary_url,
                                    params={'path': path, 'token': 'fixture-album-media'})
    assert ordinary.status_code == 404


def test_member_removal_and_revocation_refuse_even_previously_cached_bytes(shared_media,
                                                                         anonymous_client):
    album, path, _, _ = shared_media
    url = f'/api/shared/album/{album}/media/thumbnail'
    params = {'asset_id': _asset(album, path), 'token': 'fixture-album-media'}
    first = anonymous_client.get(url, params=params)
    assert first.status_code == 200
    with sqlite3.connect(_TEST_DB_FILE.name) as conn:
        conn.execute('DELETE FROM album_photos WHERE album_id = ?', (album,))
    assert anonymous_client.get(url, params=params).status_code == 404
    with sqlite3.connect(_TEST_DB_FILE.name) as conn:
        conn.execute('INSERT INTO album_photos(album_id, photo_path, position) VALUES (?, ?, 0)',
                     (album, path))
        conn.execute('UPDATE albums SET share_token = NULL WHERE id = ?', (album,))
    assert anonymous_client.get(url, params=params).status_code == 404


def test_shared_download_refuses_ungranted_raw_companion(shared_media, anonymous_client):
    album, path, _, _ = shared_media
    response = anonymous_client.get(f'/api/shared/album/{album}/media/download',
                                    params={'asset_id': _asset(album, path), 'token': 'fixture-album-media',
                                            'type': 'raw'})
    assert response.status_code == 422
    assert response.headers['cache-control'] == 'private, no-store'


def test_a_shared_download_from_a_windows_library_names_no_folder(tmp_path, seed_photos_prefix, album_factory,
                                                                  anonymous_client, monkeypatch):
    from api import config, raw_processing

    (tmp_path / 'w.CR2').write_bytes(b'RAW fixture')
    monkeypatch.setattr(raw_processing, 'convert_raw_to_jpeg', lambda *args: b'render')
    folder = 'C:\\Users\\x\\Photos'
    prefix = folder + '\\'
    monkeypatch.setitem(config.VIEWER_CONFIG, 'path_mapping', {folder: str(tmp_path)})
    monkeypatch.setitem(config.VIEWER_CONFIG, 'scan_directories', [str(tmp_path)])
    seed_photos_prefix(prefix, [{'path': prefix + 'w.CR2', 'filename': 'w.CR2'}])
    album = album_factory(prefix, 'fixture-windows', 'Windows')(member_names=('w.CR2',))
    response = anonymous_client.get(f'/api/shared/album/{album}/media/download', params={
        'asset_id': _asset(album, prefix + 'w.CR2', 'fixture-windows'), 'token': 'fixture-windows'})
    assert response.status_code == 200, response.text
    assert response.headers['content-disposition'] == 'attachment; filename="w.jpg"'


def test_offline_original_download_error_is_not_cacheable(shared_media, anonymous_client):
    album, path, _, _ = shared_media
    Path(path).unlink()
    response = anonymous_client.get(f'/api/shared/album/{album}/media/download',
                                    params={'asset_id': _asset(album, path), 'token': 'fixture-album-media'})
    assert response.status_code == 404
    assert response.headers['cache-control'] == 'private, no-store'


def test_smart_membership_is_rechecked_after_saved_criteria_change(shared_media,
                                                                 album_factory,
                                                                 anonymous_client):
    album, path, _, data = shared_media
    smart = album_factory(str(Path(path).parent) + '/', 'smart-media', 'Smart')(
        smart_filter={'path_prefix': str(Path(path).parent) + '/', 'no_capture_date': '1'})
    url = f'/api/shared/album/{smart}/media/thumbnail'
    params = {'asset_id': _asset(smart, path, 'smart-media'), 'token': 'smart-media'}
    assert anonymous_client.get(url, params=params).content == data
    with sqlite3.connect(_TEST_DB_FILE.name) as conn:
        conn.execute('UPDATE photos SET date_taken = ? WHERE path = ?',
                     ('2026:11:01 10:00:00', path))
    assert anonymous_client.get(url, params=params).status_code == 404


def test_owner_visibility_is_rechecked_and_public_metadata_hides_manual_tags(
        shared_media, anonymous_client, monkeypatch):
    from api.config import _FULL_CONFIG
    from db.manual_tags import insert_manual_tag

    album, path, _, _ = shared_media
    owner = {'directories': [str(Path(path).parent)]}
    monkeypatch.setitem(_FULL_CONFIG, 'users', {'test': owner})
    with sqlite3.connect(_TEST_DB_FILE.name) as conn:
        insert_manual_tag(conn, path, 'private-owner-note')
    try:
        params = {'asset_id': _asset(album, path), 'token': 'fixture-album-media'}
        url = f'/api/shared/album/{album}/photo'
        response = anonymous_client.get(url, params=params)
        assert response.status_code == 200, response.text
        assert response.json()['asset_id'] == params['asset_id']
        assert path not in response.text
        assert 'private-owner-note' not in response.text
        assert response.headers['cache-control'] == 'private, no-store'
        owner['directories'] = []
        assert anonymous_client.get(url, params=params).status_code == 404
        assert anonymous_client.get(f'/api/shared/album/{album}/media/thumbnail',
                                     params=params).status_code == 404
    finally:
        with sqlite3.connect(_TEST_DB_FILE.name) as conn:
            conn.execute('DELETE FROM photo_manual_tags WHERE photo_path = ?', (path,))


def test_public_asset_projection_contains_no_native_path_and_media_uses_only_asset_id(shared_media, anonymous_client):
    album, path, _, data = shared_media
    scope = {'token': 'fixture-album-media'}
    with sqlite3.connect(_TEST_DB_FILE.name) as conn:
        conn.execute('UPDATE albums SET cover_photo_path=? WHERE id=?', (path, album))
    response = anonymous_client.get(f'/api/shared/album/{album}', params=scope)
    assert response.status_code == 200, response.text
    assert path not in response.text and str(Path(path).parent) not in response.text
    assert 'cover_photo_path' not in response.json()['album']
    photo = response.json()['photos'][0]
    assert 'path' not in photo and photo['filename'] == 'chosen.jpg'
    asset_id = photo['asset_id']
    assert response.json()['album']['cover_asset_id'] == asset_id
    for kind in ('thumbnail', 'image', 'download'):
        actual = anonymous_client.get(f'/api/shared/album/{album}/media/{kind}', params={**scope, 'asset_id': asset_id})
        assert actual.status_code == 200, actual.text
        assert actual.content == data
        old = anonymous_client.get(f'/api/shared/album/{album}/media/{kind}', params={**scope, 'path': path})
        assert old.status_code == 422
    detail = anonymous_client.get(f'/api/shared/album/{album}/photo', params={**scope, 'asset_id': asset_id})
    assert detail.status_code == 200 and detail.json()['asset_id'] == asset_id
    assert path not in detail.text
    with sqlite3.connect(_TEST_DB_FILE.name) as conn:
        conn.execute('UPDATE albums SET share_token=NULL WHERE id=?', (album,))
    revoked = anonymous_client.get(f'/api/shared/album/{album}/media/image', params={**scope, 'asset_id': asset_id})
    assert revoked.status_code == 404


@pytest.mark.parametrize('smart', [False, True])
def test_public_album_does_not_disclose_private_review_fields(shared_media, album_factory, anonymous_client, smart):
    album, path, _, _ = shared_media
    if smart:
        album = album_factory(str(Path(path).parent) + '/', 'smart-private-review', 'Smart')(
            smart_filter={'path_prefix': str(Path(path).parent) + '/'})
    token = 'smart-private-review' if smart else 'fixture-album-media'
    with sqlite3.connect(_TEST_DB_FILE.name) as conn:
        conn.execute('UPDATE photos SET star_rating=5, is_favorite=1, is_rejected=1, is_kept=1 WHERE path=?', (path,))
    response = anonymous_client.get(f'/api/shared/album/{album}', params={'token': token, 'min_star_rating': '5'})
    assert response.status_code == 200, response.text
    photo = next(photo for photo in response.json()['photos'] if photo['filename'] == 'chosen.jpg')
    private = ('star_rating', 'is_favorite', 'is_rejected', 'is_kept')
    assert all(photo.get(field) is None for field in private)
    detail = anonymous_client.get(f'/api/shared/album/{album}/photo', params={'token': token, 'asset_id': photo['asset_id']})
    assert detail.status_code == 200, detail.text
    assert all(detail.json().get(field) is None for field in private)


def test_signed_asset_refuses_tampering_cross_album_and_changed_row_path(shared_media, anonymous_client):
    from api.shared_assets import shared_asset_reference

    album, path, other, _ = shared_media
    asset = _asset(album, path)
    url = f'/api/shared/album/{album}/media/thumbnail'
    scope = {'token': 'fixture-album-media'}
    tampered = asset[:-1] + ('a' if asset[-1] != 'a' else 'b')
    row_id = int(asset.split('.')[0])
    cross_album = shared_asset_reference(album + 1, scope['token'], row_id, path)
    for reference in (tampered, cross_album, '/private/native.jpg'):
        response = anonymous_client.get(url, params={**scope, 'asset_id': reference})
        assert response.status_code == 404
        assert path not in response.text
    with sqlite3.connect(_TEST_DB_FILE.name) as conn:
        conn.execute('UPDATE photos SET path=? WHERE rowid=?', (other + '.replacement', row_id))
    assert anonymous_client.get(url, params={**scope, 'asset_id': asset}).status_code == 404


@pytest.mark.parametrize('primary_raw', [False, True])
def test_logical_group_never_expands_a_public_album_file_grant(
        shared_media, seed_photos_prefix, anonymous_client, primary_raw):
    from db import logical_assets

    album, path, _, data = shared_media
    raw = str(Path(path).with_suffix('.CR2'))
    Path(raw).write_bytes(b'private-unshared-raw')
    seed_photos_prefix(str(Path(path).parent) + '/', [
        {'path': raw, 'filename': Path(raw).name, 'star_rating': 2},
    ])
    with sqlite3.connect(_TEST_DB_FILE.name) as conn:
        conn.execute('BEGIN IMMEDIATE')
        key = logical_assets.create(conn, [path, raw], raw if primary_raw else path,
                                    visibility_sql='1=1')
        conn.execute("INSERT INTO logical_review_fields VALUES (?, 'private-review-owner', 'star_rating', 5, 'user')", (key,))
    try:
        scope = {'token': 'fixture-album-media'}
        response = anonymous_client.get(f'/api/shared/album/{album}', params=scope)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body['total'] == 1
        assert [photo['filename'] for photo in body['photos']] == ['chosen.jpg']
        asset_id = body['photos'][0]['asset_id']
        detail = anonymous_client.get(f'/api/shared/album/{album}/photo', params={**scope, 'asset_id': asset_id})
        assert detail.status_code == 200, detail.text
        for public in (response, detail):
            assert key not in public.text
            assert raw not in public.text and Path(raw).name not in public.text
            assert 'private-review-owner' not in public.text
            assert 'logical_review' not in public.text
            assert 'input_token' not in public.text
            assert 'primary_path' not in public.text
        for kind in ('thumbnail', 'image', 'download'):
            member = anonymous_client.get(f'/api/shared/album/{album}/media/{kind}',
                                          params={**scope, 'asset_id': asset_id})
            assert member.status_code == 200, member.text
            assert member.content == data
            companion = anonymous_client.get(f'/api/shared/album/{album}/media/{kind}',
                                             params={**scope, 'asset_id': _asset(album, raw)})
            assert companion.status_code == 404
        # Audit must not rewrite durable identity or the private review authority.
        with sqlite3.connect(_TEST_DB_FILE.name) as conn:
            assert conn.execute('SELECT primary_path FROM logical_assets WHERE id=?', (key,)).fetchone()[0] == (raw if primary_raw else path)
            assert conn.execute('SELECT value FROM logical_review_fields WHERE asset_id=?', (key,)).fetchone()[0] == 5
    finally:
        with sqlite3.connect(_TEST_DB_FILE.name) as conn:
            conn.execute('DELETE FROM logical_assets WHERE id=?', (key,))
