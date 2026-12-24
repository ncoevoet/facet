"""Adobe's .acr, darktable's .dtdata and Facet's .facet.xmp sidecars travel with their photo like .xmp does."""

import os
import shutil
from unittest import mock

import pytest

from api import config

OWN = ('shot.acr', 'shot.jpg.dtdata', 'shot.jpg.facet.xmp')
NOT_OWN = ('kept.jpg', 'kept.acr', 'kept.jpg.dtdata', 'kept.jpg.facet.xmp')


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


def _move(client, library):
    target = library.parent / 'rejects'
    applied = client.post('/api/cull/apply', json={
        'paths': [str(library / 'shot.jpg')], 'action': 'move_rejects', 'target_dir': str(target),
        'include_companions': True, 'dry_run': False})
    assert applied.status_code == 200, applied.text
    return names(target.iterdir())


@pytest.mark.parametrize('taken', ['shot.jpg', 'shot.jpg.facet.xmp'])
def test_a_moved_photo_and_its_sidecar_files_get_the_same_number(edition_client, library, taken):
    (library.parent / 'rejects').mkdir()
    (library.parent / 'rejects' / taken).write_bytes(b'theirs')

    assert _move(edition_client, library) == {taken, *(f'shot_1{name[4:]}' for name in ('shot.jpg', *OWN))}
    assert (library.parent / 'rejects' / taken).read_bytes() == b'theirs'


def test_a_photo_that_cannot_be_moved_keeps_its_sidecar_files(edition_client, library, monkeypatch):
    move = shutil.move

    def refuse(src, dest, *args, **kwargs):
        if src.endswith('.jpg'):
            raise PermissionError(13, 'in use', src)
        return move(src, dest, *args, **kwargs)
    monkeypatch.setattr(shutil, 'move', refuse)

    assert _move(edition_client, library) == set()
    assert names(library.iterdir()) == {'shot.jpg', *OWN, *NOT_OWN}


def test_delete_preview_lists_the_sidecar_files_that_go_with_the_photo(edition_client, library):
    with mock.patch('api.routers.export._require_trash_available'):
        response = edition_client.post('/api/photo/delete', json={
            'paths': [str(library / 'shot.jpg')], 'include_companions': True, 'dry_run': True})
    assert response.status_code == 200, response.text
    assert names(response.json()['would_trash']) == {'shot.jpg', *OWN}


PAIR = {'pair.jpg', 'pair.raf', 'pair.xmp', 'pair.acr', 'pair.raf.xmp', 'pair.raf.acr', 'pair.raf.dtdata',
        'pair.jpg.facet.xmp', 'pair.raf.facet.xmp'}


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


@pytest.mark.parametrize('newest', ['kept.jpg.xmp', 'kept.jpg.facet.xmp'])
def test_the_sidecar_an_import_reads_is_copied_last(edition_client, library, monkeypatch, newest):
    """On a drive that refuses dates each copy has the time it was made, and an import reads the newest."""
    from api.routers import export
    (library / 'kept.jpg.xmp').write_bytes(b'an editor')
    for name in ('kept.jpg.xmp', 'kept.jpg.facet.xmp'):
        os.utime(library / name, (1_600_000_000 + (name == newest),) * 2)
    copy, order = export._copy_file, []
    monkeypatch.setattr(export, '_copy_file', lambda src, dest: order.append(os.path.basename(src)) or copy(src, dest))

    response = edition_client.post('/api/cull/apply', json={
        'paths': [str(library / 'kept.jpg')], 'action': 'copy_keeps', 'dry_run': False,
        'target_dir': str(library.parent / 'delivery'), 'include_companions': True})

    assert response.status_code == 200, response.text
    assert set(order) == {*NOT_OWN, 'kept.jpg.xmp'} and order[-1] == newest


@pytest.mark.parametrize('raw_exists', [True, False])
@pytest.mark.parametrize('photo,shared', [('IMG.CR2.jpg', 'IMG.CR2.xmp'), ('IMG.CR2.facet.jpg', 'IMG.CR2.facet.xmp')])
def test_the_sidecar_of_a_photo_with_a_longer_name_stays(tmp_path, photo, shared, raw_exists):
    """IMG.CR2.xmp belongs to IMG.CR2, and only without that file to IMG.CR2.jpg."""
    from api.routers.export import _companion_files
    for name in (photo, shared, f'{photo}.xmp') + ('IMG.CR2',) * raw_exists:
        (tmp_path / name).write_bytes(name.encode())
    taken = names(_companion_files(str(tmp_path / photo)))
    assert taken == {f'{photo}.xmp'} | ({shared} if not raw_exists else set())
    if raw_exists:
        assert names(_companion_files(str(tmp_path / 'IMG.CR2'))) == {shared}


@pytest.mark.parametrize('shared', ['shot.acr', 'shot.dtdata'])
def test_copy_refuses_a_sidecar_file_that_another_photo_shares_by_name(edition_client, library, shared):
    (library / shared).write_bytes(b'whose?')
    (library / 'shot.png').write_bytes(b'another photo')

    response = edition_client.post('/api/export/preview', json={
        'paths': [str(library / 'shot.jpg')], 'mode': 'copy', 'target_dir': str(library.parent / 'delivery'),
        'include_companions': True})

    assert response.status_code == 409 and 'ambiguous' in response.text
