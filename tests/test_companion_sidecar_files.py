"""Adobe's .acr and darktable's .dtdata sidecars travel with their photo like .xmp does."""

import os
from unittest import mock

import pytest

from api import config

OWN = ('shot.acr', 'shot.jpg.dtdata')
NOT_OWN = ('kept.jpg', 'kept.acr', 'kept.jpg.dtdata')


@pytest.fixture
def library(tmp_path, seed_photos_prefix, monkeypatch):
    folder = tmp_path / 'library'
    folder.mkdir()
    for name in ('shot.jpg', *OWN, *NOT_OWN):
        (folder / name).write_bytes(name.encode())
    seed_photos_prefix(str(folder) + '/', [
        {'path': str(folder / name), 'filename': name, 'is_rejected': int(name == 'shot.jpg')}
        for name in ('shot.jpg', 'kept.jpg')
    ])
    monkeypatch.setitem(config.VIEWER_CONFIG, 'export', {'allowed_target_dirs': [str(tmp_path)]})
    return folder


def names(paths):
    return {os.path.basename(path) for path in paths}


@pytest.mark.parametrize('include', [True, False])
def test_moving_a_reject_takes_its_sidecar_files_only_with_companions(edition_client, library, include):
    target = library.parent / 'rejects'
    body = {'paths': [str(library / 'shot.jpg'), str(library / 'kept.jpg')], 'action': 'move_rejects',
            'target_dir': str(target), 'include_companions': include}
    preview = edition_client.post('/api/cull/apply', json=body)
    assert preview.status_code == 200, preview.text
    moving = {'shot.jpg', *OWN} if include else {'shot.jpg'}
    assert names(preview.json()['would_move']) == moving

    applied = edition_client.post('/api/cull/apply', json={**body, 'dry_run': False})

    assert applied.status_code == 200, applied.text
    assert names(target.iterdir()) == moving
    assert names(library.iterdir()) == {'shot.jpg', *OWN, *NOT_OWN} - moving


def test_delete_preview_lists_the_sidecar_files_that_go_with_the_photo(edition_client, library):
    with mock.patch('api.routers.export._require_trash_available'):
        response = edition_client.post('/api/photo/delete', json={
            'paths': [str(library / 'shot.jpg')], 'include_companions': True, 'dry_run': True})
    assert response.status_code == 200, response.text
    assert names(response.json()['would_trash']) == {'shot.jpg', *OWN}


PAIR = {'pair.jpg', 'pair.raf', 'pair.xmp', 'pair.acr', 'pair.raf.xmp', 'pair.raf.acr', 'pair.raf.dtdata'}


@pytest.mark.parametrize(('url', 'options', 'listed'), [
    ('/api/cull/apply', {'action': 'move_rejects'}, lambda body: body['would_move']),
    ('/api/photo/delete', {'dry_run': True}, lambda body: body['would_trash']),
    ('/api/export/preview', {'mode': 'copy'}, lambda body: [item['source_name'] for item in body['items']]),
], ids=['move', 'delete', 'export'])
def test_the_raw_of_a_pair_takes_its_own_sidecar_files(edition_client, library, seed_photos_prefix, url, options, listed):
    folder = library / 'pair'
    folder.mkdir()
    for name in PAIR:
        (folder / name).write_bytes(name.encode())
    seed_photos_prefix(str(folder) + '/', [
        {'path': str(folder / 'pair.jpg'), 'filename': 'pair.jpg', 'is_rejected': 1},
        {'path': str(folder / 'pair.raf'), 'filename': 'pair.raf'},
    ])
    body = {'paths': [str(folder / 'pair.jpg')], 'include_companions': True, **options}
    if url != '/api/photo/delete':
        body['target_dir'] = str(library.parent / 'delivery')

    with mock.patch('api.routers.export._require_trash_available'):
        response = edition_client.post(url, json=body)

    assert response.status_code == 200, response.text
    assert names(listed(response.json())) == PAIR


@pytest.mark.parametrize('shared', ['shot.acr', 'shot.dtdata'])
def test_copy_refuses_a_sidecar_file_that_another_photo_shares_by_name(edition_client, library, shared):
    (library / shared).write_bytes(b'whose?')
    (library / 'shot.png').write_bytes(b'another photo')

    response = edition_client.post('/api/export/preview', json={
        'paths': [str(library / 'shot.jpg')], 'mode': 'copy', 'target_dir': str(library.parent / 'delivery'),
        'include_companions': True})

    assert response.status_code == 409 and 'ambiguous' in response.text
