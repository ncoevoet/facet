"""Companion discovery preserves filesystem names without enumerating a library."""
import os
from pathlib import Path
import sys

import pytest

from api import raw_processing
from tests.conftest import symlink_or_skip

NATIVE_SPELLING = pytest.mark.skipif(sys.platform not in ('darwin', 'win32'),
                                     reason='macOS and Windows resolve the directory-entry spelling natively')


@pytest.fixture(autouse=True)
def clear_companion_cache():
    raw_processing._companion_raw_cache.clear()
    yield
    raw_processing._companion_raw_cache.clear()


# Windows treats a stem of more than eight characters, no 8.3 name, differently.
@pytest.mark.parametrize('stem', ['shot', 'long-photo_0001'])
def test_companion_uses_the_existing_filename(tmp_path, stem):
    photo = tmp_path / f'{stem}.jpg'
    photo.write_bytes(b'JPEG fixture')
    raw = tmp_path / f'{stem}.CR2'
    raw.write_bytes(b'RAW fixture')

    found = raw_processing.find_companion_raw(str(photo))
    assert found == str(raw)
    assert Path(found).read_bytes() == b'RAW fixture'


def test_companion_preserves_the_symlink_entry_name(tmp_path):
    library = tmp_path / 'library'
    library.mkdir()
    target = tmp_path / 'foreign.bin'
    target.write_bytes(b'linked RAW fixture')
    photo = library / 'shot.jpg'
    photo.write_bytes(b'JPEG fixture')
    raw = library / 'shot.CR2'
    symlink_or_skip(raw, target)

    found = raw_processing.find_companion_raw(str(photo))
    assert found == str(raw)
    assert Path(found).is_symlink()
    assert Path(found).parent == library
    assert Path(found).read_bytes() == b'linked RAW fixture'


def test_extension_precedence_is_unchanged(tmp_path):
    preferred = tmp_path / 'shot.NEF'
    preferred.write_bytes(b'first extension')
    other = tmp_path / 'shot.CR2'
    other.write_bytes(b'second extension')

    found = raw_processing._find_companion_raw_cached('shot', str(tmp_path), ('.nef', '.cr2'))
    assert found == str(preferred)
    assert other.read_bytes() == b'second extension'


def test_raw_input_is_returned_without_companion_lookup(tmp_path, monkeypatch):
    raw = tmp_path / 'shot.CR2'
    raw.write_bytes(b'RAW fixture')
    monkeypatch.setattr(raw_processing, '_find_companion_raw_cached', lambda *args: pytest.fail('RAW input was searched again'))
    assert raw_processing.find_companion_raw(str(raw)) == str(raw)


@pytest.mark.parametrize('exists', [False, True])
def test_cold_lookup_is_independent_of_directory_size_and_warm_lookup_skips_candidate_probes(tmp_path, monkeypatch, exists):
    for i in range(500):
        (tmp_path / f'unrelated-{i}.jpg').write_bytes(b'unrelated fixture')
    raw = tmp_path / 'shot.CR2'
    if exists:
        raw.write_bytes(b'RAW fixture')
    probes = []
    real_is_file = Path.is_file
    real_open = os.open
    real_fstat = os.fstat
    real_lstat = os.lstat
    opens = []
    identities = []
    returned_entries = []

    def fstat(descriptor):
        identities.append(descriptor)
        return real_fstat(descriptor)

    def lstat(path):
        returned_entries.append(path)
        return real_lstat(path)

    def open_path(*args, **kwargs):
        opens.append(args[0])
        return real_open(*args, **kwargs)

    def is_file(path):
        probes.append(path)
        return real_is_file(path)

    with monkeypatch.context() as patch:
        patch.setattr(Path, 'is_file', is_file)
        patch.setattr(raw_processing.os, 'open', open_path)
        patch.setattr(raw_processing.os, 'fstat', fstat)
        patch.setattr(raw_processing.os, 'lstat', lstat)
        patch.setattr(raw_processing.os, 'scandir', lambda *args: pytest.fail('companion lookup enumerated the directory'))
        first = raw_processing._find_companion_raw_cached('shot', str(tmp_path), ('.cr2', '.nef'))
        cold_probes = len(probes)
        assert 1 <= cold_probes <= 4
        native_opens = int(exists and sys.platform == 'darwin')  # Windows asks the OS by name, without a handle
        assert len(opens) == len(identities) == len(returned_entries) == native_opens
        second = raw_processing._find_companion_raw_cached('shot', str(tmp_path), ('.cr2', '.nef'))
        assert len(probes) == cold_probes
        assert len(opens) == len(identities) == len(returned_entries) == 2 * native_opens
    assert first == second == (str(raw) if exists else None)


@pytest.mark.parametrize('action', ['copy_keeps', 'move_rejects'])
@pytest.mark.parametrize('include_companions', [False, True])
def test_cull_keeps_companion_filename_and_bytes(edition_client, seed_photos_prefix, tmp_path, monkeypatch, action, include_companions):
    from api import config

    source = tmp_path / 'source'
    source.mkdir()
    target = tmp_path / 'out'
    photo = source / 'shot.jpg'
    photo.write_bytes(b'JPEG fixture')
    raw = source / 'shot.CR2'
    raw.write_bytes(b'RAW fixture')
    unrelated = source / 'unrelated.CR2'
    unrelated.write_bytes(b'unrelated fixture')
    monkeypatch.setitem(config.VIEWER_CONFIG, 'scan_directories', [str(source)])
    monkeypatch.setitem(config.VIEWER_CONFIG, 'export', {'allowed_target_dirs': [str(target)]})
    seed_photos_prefix(str(source), [{'path': str(photo), 'filename': photo.name, 'is_rejected': int(action == 'move_rejects')}])
    body = {'paths': [str(photo)], 'action': action, 'target_dir': str(target), 'include_companions': include_companions}
    preview = edition_client.post('/api/cull/apply', json=body)
    assert preview.status_code == 200, preview.text
    assert not target.exists()
    assert photo.read_bytes() == b'JPEG fixture'
    assert raw.read_bytes() == b'RAW fixture'

    applied = edition_client.post('/api/cull/apply', json={**body, 'dry_run': False})
    assert applied.status_code == 200, applied.text
    verb = 'copied' if action == 'copy_keeps' else 'moved'
    assert applied.json()[verb] == 1 + int(include_companions)
    assert applied.json()['errors'] == 0
    assert sorted(path.name for path in target.iterdir()) == (['shot.CR2', 'shot.jpg'] if include_companions else ['shot.jpg'])
    assert (target / 'shot.jpg').read_bytes() == b'JPEG fixture'
    if include_companions:
        assert (target / 'shot.CR2').read_bytes() == b'RAW fixture'
    assert raw.exists() == (action == 'copy_keeps' or not include_companions)
    assert unrelated.read_bytes() == b'unrelated fixture'


def test_raw_download_uses_the_companions_actual_filename(edition_client, seed_photos_prefix, tmp_path, monkeypatch):
    from api import config

    photo = tmp_path / 'shot.jpg'
    photo.write_bytes(b'JPEG fixture')
    raw = tmp_path / 'shot.CR2'
    raw.write_bytes(b'RAW fixture')
    monkeypatch.setitem(config.VIEWER_CONFIG, 'scan_directories', [str(tmp_path)])
    seed_photos_prefix(str(tmp_path), [{'path': str(photo), 'filename': photo.name}])
    response = edition_client.get('/api/download', params={'path': str(photo), 'type': 'raw'})
    assert response.status_code == 200, response.text
    assert response.content == b'RAW fixture'
    assert 'filename="shot.CR2"' in response.headers['content-disposition']
    assert raw.read_bytes() == b'RAW fixture'


@pytest.mark.parametrize('stem, header', [
    ('\u5199\u771f', "attachment; filename*=utf-8''%E5%86%99%E7%9C%9F{suffix}"),
    ('say "cheese"', 'attachment; filename="say _cheese_{suffix}"'),
    ('two\nlines', 'attachment; filename="two_lines{suffix}"'),
])
@pytest.mark.parametrize('kind, name, suffix', [('original', '{}.CR2', '.jpg'), ('darktable', '{}.jpg', '_soft.jpg')])
def test_a_converted_download_has_a_safe_name(edition_client, seed_photos_prefix, tmp_path, monkeypatch,
                                              kind, name, suffix, stem, header):
    from api import config, raw_processing

    if sys.platform == 'win32' and stem.isascii():
        pytest.skip('Windows forbids these characters in a file name')
    photo = tmp_path / name.format(stem)
    photo.write_bytes(b'photo fixture')
    (tmp_path / f'{stem}.CR2').write_bytes(b'RAW fixture')

    async def darktable(*args):
        return b'render'
    monkeypatch.setattr(raw_processing, 'convert_raw_darktable_async', darktable)
    monkeypatch.setattr(raw_processing, 'convert_raw_to_jpeg', lambda *args: b'render')
    monkeypatch.setitem(config.VIEWER_CONFIG, 'scan_directories', [str(tmp_path)])
    seed_photos_prefix(str(tmp_path) + os.sep, [{'path': str(photo), 'filename': photo.name}])
    response = edition_client.get('/api/download', params={'path': str(photo), 'type': kind, 'profile': 'soft'})
    assert response.status_code == 200 and response.content == b'render'
    assert response.headers['content-disposition'] == header.format(suffix=suffix)


@pytest.mark.parametrize('kind, expected', [('original', 'w.jpg'), ('darktable', 'w_soft.jpg')])
def test_a_download_from_a_windows_library_names_no_folder(edition_client, seed_photos_prefix, tmp_path, monkeypatch,
                                                           kind, expected):
    from api import config, raw_processing

    (tmp_path / 'w.CR2').write_bytes(b'RAW fixture')

    async def darktable(*args):
        return b'render'
    monkeypatch.setattr(raw_processing, 'convert_raw_darktable_async', darktable)
    monkeypatch.setattr(raw_processing, 'convert_raw_to_jpeg', lambda *args: b'render')
    folder = 'C:\\Users\\x\\Photos'
    monkeypatch.setitem(config.VIEWER_CONFIG, 'path_mapping', {folder: str(tmp_path)})
    monkeypatch.setitem(config.VIEWER_CONFIG, 'scan_directories', [str(tmp_path)])
    seed_photos_prefix(folder + '\\', [{'path': folder + '\\w.CR2', 'filename': 'w.CR2'}])
    response = edition_client.get('/api/download', params={'path': folder + '\\w.CR2', 'type': kind, 'profile': 'soft'})
    assert response.status_code == 200, response.text
    assert response.headers['content-disposition'] == f'attachment; filename="{expected}"'


@NATIVE_SPELLING
def test_cached_companion_tracks_a_case_only_rename(tmp_path):
    raw = tmp_path / 'shot.CR2'
    raw.write_bytes(b'RAW fixture')
    renamed = tmp_path / 'shot.cr2'
    if not renamed.is_file():
        pytest.skip('requires a case-insensitive filesystem')
    assert raw_processing._find_companion_raw_cached('shot', str(tmp_path), ('.cr2',)) == str(raw)
    raw.rename(renamed)
    assert raw_processing._find_companion_raw_cached('shot', str(tmp_path), ('.cr2',)) == str(renamed)
    assert renamed.read_bytes() == b'RAW fixture'


@pytest.mark.skipif(sys.platform != 'darwin', reason='macOS native filename lookup')
def test_failed_native_lookup_closes_its_descriptor_and_can_retry(tmp_path, monkeypatch):
    import fcntl

    raw = tmp_path / 'shot.CR2'
    raw.write_bytes(b'RAW fixture')
    descriptors = []
    real_fcntl = fcntl.fcntl

    def read_path(descriptor, *args):
        descriptors.append(descriptor)
        if len(descriptors) == 1:
            raise OSError('temporary filename lookup failure')
        return real_fcntl(descriptor, *args)

    monkeypatch.setattr(fcntl, 'fcntl', read_path)
    with pytest.raises(OSError, match='temporary filename lookup failure'):
        raw_processing._find_companion_raw_cached('shot', str(tmp_path), ('.cr2',))
    assert raw_processing._companion_raw_cache == {}
    with pytest.raises(OSError):
        os.fstat(descriptors[0])
    assert raw_processing._find_companion_raw_cached('shot', str(tmp_path), ('.cr2',)) == str(raw)
    with pytest.raises(OSError):
        os.fstat(descriptors[1])


def test_companion_keeps_a_symlinked_parent_path(tmp_path):
    folder = tmp_path / 'original'
    folder.mkdir()
    alias = tmp_path / 'alias'
    symlink_or_skip(alias, folder)
    (folder / 'shot.jpg').write_bytes(b'JPEG fixture')
    (folder / 'shot.CR2').write_bytes(b'RAW fixture')
    found = raw_processing.find_companion_raw(str(alias / 'shot.jpg'))
    assert found == str(alias / 'shot.CR2')
    assert Path(found).read_bytes() == b'RAW fixture'


def test_companion_keeps_the_filesystems_unicode_spelling(tmp_path):
    photo = tmp_path / 'café.jpg'
    photo.write_bytes(b'JPEG fixture')
    (tmp_path / 'café.CR2').write_bytes(b'RAW fixture')
    actual_name = next(name for name in os.listdir(tmp_path) if name.endswith('.CR2'))
    found = raw_processing.find_companion_raw(str(photo))
    assert found == str(tmp_path / actual_name)
    assert Path(found).read_bytes() == b'RAW fixture'


@pytest.mark.skipif(sys.platform != 'darwin', reason='macOS native filename lookup')
def test_native_lookup_refuses_a_file_renamed_to_another_stem(tmp_path, monkeypatch):
    import fcntl

    raw = tmp_path / 'shot.CR2'
    raw.write_bytes(b'RAW fixture')
    renamed = tmp_path / 'another.CR2'
    real_fcntl = fcntl.fcntl

    def rename_before_read(descriptor, *args):
        raw.rename(renamed)
        return real_fcntl(descriptor, *args)

    monkeypatch.setattr(fcntl, 'fcntl', rename_before_read)
    with pytest.raises(OSError, match='name changed during lookup'):
        raw_processing._find_companion_raw_cached('shot', str(tmp_path), ('.cr2',))
    assert raw_processing._companion_raw_cache == {}
    assert renamed.read_bytes() == b'RAW fixture'


@NATIVE_SPELLING
def test_native_lookup_failure_refuses_culling_before_any_file_changes(edition_client, seed_photos_prefix, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from api import config

    photo = tmp_path / 'shot.jpg'
    raw = tmp_path / 'shot.CR2'
    photo.write_bytes(b'JPEG fixture')
    raw.write_bytes(b'RAW fixture')
    target = tmp_path / 'out'
    monkeypatch.setitem(config.VIEWER_CONFIG, 'scan_directories', [str(tmp_path)])
    monkeypatch.setitem(config.VIEWER_CONFIG, 'export', {'allowed_target_dirs': [str(target)]})
    seed_photos_prefix(str(tmp_path), [{'path': str(photo), 'filename': photo.name, 'is_rejected': 1}])

    def unavailable(*args):
        raise OSError('temporary native filename lookup failure')

    if sys.platform == 'darwin':
        import fcntl
        monkeypatch.setattr(fcntl, 'fcntl', unavailable)
    else:
        monkeypatch.setattr(raw_processing, 'windows_entry_path', unavailable)
    client = TestClient(edition_client.app, raise_server_exceptions=False)
    try:
        response = client.post('/api/cull/apply', json={'paths': [str(photo)], 'action': 'move_rejects',
            'target_dir': str(target), 'include_companions': True, 'dry_run': False})
    finally:
        client.close()
    assert response.status_code == 500
    assert str(tmp_path) not in response.text
    assert photo.read_bytes() == b'JPEG fixture'
    assert raw.read_bytes() == b'RAW fixture'
    assert not target.exists()


@pytest.mark.skipif(sys.platform != 'darwin', reason='macOS native filename lookup')
@pytest.mark.parametrize('cached', [False, True])
@pytest.mark.parametrize('replacement', ['parent', 'leaf'])
def test_native_lookup_refuses_an_entry_replaced_during_resolution(tmp_path, monkeypatch, replacement, cached):
    import fcntl

    folder = tmp_path / 'source'
    folder.mkdir()
    raw = folder / 'shot.CR2'
    raw.write_bytes(b'original RAW fixture')
    moved = tmp_path / 'moved'
    displaced = folder / 'displaced.CR2'
    if cached:
        assert raw_processing._find_companion_raw_cached('shot', str(folder), ('.cr2',)) == str(raw)
    real_fcntl = fcntl.fcntl
    descriptors = []

    def replace_during_read(descriptor, *args):
        descriptors.append(descriptor)
        if replacement == 'parent':
            folder.rename(moved)
            folder.mkdir()
            raw.write_bytes(b'replacement RAW fixture')
            return real_fcntl(descriptor, *args)
        result = real_fcntl(descriptor, *args)
        raw.rename(displaced)
        raw.write_bytes(b'replacement RAW fixture')
        return result

    with monkeypatch.context() as patch:
        patch.setattr(fcntl, 'fcntl', replace_during_read)
        with pytest.raises(OSError, match='companion.*changed during lookup'):
            raw_processing._find_companion_raw_cached('shot', str(folder), ('.cr2',))
    with pytest.raises(OSError):
        os.fstat(descriptors[0])
    original = moved / raw.name if replacement == 'parent' else displaced
    assert original.read_bytes() == b'original RAW fixture'
    assert raw.read_bytes() == b'replacement RAW fixture'
    # A later request can inspect the currently present entry again.
    assert raw_processing._find_companion_raw_cached('shot', str(folder), ('.cr2',)) == str(raw)


@pytest.mark.skipif(sys.platform != 'darwin', reason='macOS native filename lookup')
def test_companion_hardlink_keeps_its_entry_name(tmp_path):
    original = tmp_path / 'original.bin'
    original.write_bytes(b'original RAW fixture')
    raw = tmp_path / 'shot.CR2'
    os.link(original, raw)
    assert raw_processing._find_companion_raw_cached('shot', str(tmp_path), ('.cr2',)) == str(raw)
    assert os.path.samefile(raw, original)


@pytest.mark.skipif(sys.platform != 'darwin', reason='macOS native filename lookup')
def test_parent_replacement_refuses_real_cull_before_any_writes(edition_client, seed_photos_prefix, tmp_path, monkeypatch):
    import fcntl
    from fastapi.testclient import TestClient
    from api import config

    folder = tmp_path / 'source'
    folder.mkdir()
    photo = folder / 'shot.jpg'
    raw = folder / 'shot.CR2'
    photo.write_bytes(b'original JPEG fixture')
    raw.write_bytes(b'original RAW fixture')
    moved = tmp_path / 'moved'
    target = tmp_path / 'out'
    monkeypatch.setitem(config.VIEWER_CONFIG, 'scan_directories', [str(folder)])
    monkeypatch.setitem(config.VIEWER_CONFIG, 'export', {'allowed_target_dirs': [str(target)]})
    seed_photos_prefix(str(folder), [{'path': str(photo), 'filename': photo.name, 'is_rejected': 1}])
    real_fcntl = fcntl.fcntl

    def replace_parent(descriptor, *args):
        folder.rename(moved)
        folder.mkdir()
        photo.write_bytes(b'replacement JPEG fixture')
        raw.write_bytes(b'replacement RAW fixture')
        return real_fcntl(descriptor, *args)

    client = TestClient(edition_client.app, raise_server_exceptions=False)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(fcntl, 'fcntl', replace_parent)
            response = client.post('/api/cull/apply', json={'paths': [str(photo)], 'action': 'move_rejects',
                'target_dir': str(target), 'include_companions': True, 'dry_run': False})
    finally:
        client.close()
    assert response.status_code == 500
    assert str(tmp_path) not in response.text
    assert (moved / photo.name).read_bytes() == b'original JPEG fixture'
    assert (moved / raw.name).read_bytes() == b'original RAW fixture'
    assert photo.read_bytes() == b'replacement JPEG fixture'
    assert raw.read_bytes() == b'replacement RAW fixture'
    assert not target.exists()


@pytest.mark.skipif(sys.platform != 'darwin', reason='macOS native filename lookup')
def test_recreated_hardlink_to_the_opened_file_remains_valid(tmp_path, monkeypatch):
    import fcntl

    raw = tmp_path / 'shot.CR2'
    raw.write_bytes(b'original RAW fixture')
    displaced = tmp_path / 'displaced.CR2'
    real_fcntl = fcntl.fcntl

    def relink_opened_file(descriptor, *args):
        result = real_fcntl(descriptor, *args)
        raw.rename(displaced)
        os.link(displaced, raw)
        return result

    monkeypatch.setattr(fcntl, 'fcntl', relink_opened_file)
    assert raw_processing._find_companion_raw_cached('shot', str(tmp_path), ('.cr2',)) == str(raw)
    assert os.path.samefile(raw, displaced)
    assert raw.read_bytes() == b'original RAW fixture'


@pytest.mark.skipif(sys.platform != 'darwin', reason='macOS native filename lookup')
def test_replaced_symlink_is_not_the_opened_entry(tmp_path, monkeypatch):
    import fcntl

    first = tmp_path / 'first.bin'
    second = tmp_path / 'second.bin'
    first.write_bytes(b'original RAW fixture')
    second.write_bytes(b'replacement RAW fixture')
    raw = tmp_path / 'shot.CR2'
    raw.symlink_to(first)
    real_fcntl = fcntl.fcntl

    def replace_symlink(descriptor, *args):
        result = real_fcntl(descriptor, *args)
        raw.unlink()
        raw.symlink_to(second)
        return result

    monkeypatch.setattr(fcntl, 'fcntl', replace_symlink)
    with pytest.raises(OSError, match='companion.*changed during lookup'):
        raw_processing._find_companion_raw_cached('shot', str(tmp_path), ('.cr2',))
    assert first.read_bytes() == b'original RAW fixture'
    assert second.read_bytes() == b'replacement RAW fixture'


def test_cached_companion_deleted_since_is_looked_up_again(tmp_path, monkeypatch):
    def entry_path(candidate):
        os.lstat(candidate)  # the native lookup opens the entry, so a gone file raises
        return str(candidate)

    monkeypatch.setattr(raw_processing, '_companion_entry_path', entry_path)
    raw = tmp_path / 'shot.cr2'
    raw.write_bytes(b'RAW fixture')
    assert raw_processing._find_companion_raw_cached('shot', str(tmp_path), ('.cr2', '.nef')) == str(raw)
    raw.unlink()
    assert raw_processing._find_companion_raw_cached('shot', str(tmp_path), ('.cr2', '.nef')) is None
    other = tmp_path / 'shot.nef'
    other.write_bytes(b'other RAW fixture')
    raw_processing._companion_raw_cache.clear()
    assert raw_processing._find_companion_raw_cached('shot', str(tmp_path), ('.cr2', '.nef')) == str(other)
    other.unlink()
    raw.write_bytes(b'RAW fixture')
    assert raw_processing._find_companion_raw_cached('shot', str(tmp_path), ('.cr2', '.nef')) == str(raw)


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows directory-entry spelling')
def test_windows_entry_path_keeps_the_leaf_spelling_and_the_given_parent(tmp_path):
    folder = tmp_path / 'Mixed Case'
    folder.mkdir()
    (folder / 'shot.CR2').write_bytes(b'RAW fixture')
    probe = tmp_path / 'MIXED case' / 'shot.cr2'
    assert raw_processing.windows_entry_path(probe) == str(tmp_path / 'MIXED case' / 'shot.CR2')


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows directory-entry spelling')
@pytest.mark.parametrize('missing', ['leaf', 'parent'])
def test_windows_entry_path_reports_a_missing_entry_as_not_found(tmp_path, missing):
    path = tmp_path / 'shot.CR2' if missing == 'leaf' else tmp_path / 'gone' / 'shot.CR2'
    with pytest.raises(FileNotFoundError):
        raw_processing.windows_entry_path(path)


def test_windows_entry_path_is_the_identity_off_windows(tmp_path):
    if sys.platform == 'win32':
        pytest.skip('Windows resolves the spelling')
    assert raw_processing.windows_entry_path(tmp_path / 'shot.cr2') == str(tmp_path / 'shot.cr2')


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows directory-entry spelling')
def test_cull_keeps_a_sidecars_on_disk_filename_case(edition_client, seed_photos_prefix, tmp_path, monkeypatch):
    from api import config

    source = tmp_path / 'source'
    source.mkdir()
    target = tmp_path / 'out'
    photo = source / 'shot.jpg'
    photo.write_bytes(b'JPEG fixture')
    (source / 'shot.XMP').write_bytes(b'XMP fixture')
    monkeypatch.setitem(config.VIEWER_CONFIG, 'scan_directories', [str(source)])
    monkeypatch.setitem(config.VIEWER_CONFIG, 'export', {'allowed_target_dirs': [str(target)]})
    seed_photos_prefix(str(source) + os.sep, [{'path': str(photo), 'filename': photo.name, 'is_rejected': 1}])
    applied = edition_client.post('/api/cull/apply', json={
        'paths': [str(photo)], 'action': 'move_rejects', 'target_dir': str(target),
        'include_companions': True, 'dry_run': False})
    assert applied.status_code == 200, applied.text
    assert applied.json()['moved'] == 2
    assert sorted(path.name for path in target.iterdir()) == ['shot.XMP', 'shot.jpg']


@pytest.mark.parametrize('multi_user', [False, True])
@pytest.mark.parametrize('mapped', [False, True])
def test_download_refuses_an_invisible_indexed_raw_companion(
    regular_client, seed_photos_prefix, tmp_path, monkeypatch, multi_user, mapped
):
    from api import config
    from api.routers import comparison
    from api import related_files

    photo, raw = tmp_path / 'shot.jpg', tmp_path / 'shot.CR2'
    photo.write_bytes(b'public JPEG fixture')
    raw.write_bytes(b'private RAW fixture')
    monkeypatch.setitem(config.VIEWER_CONFIG, 'scan_directories', [str(tmp_path)])
    raw_catalog = '/private-raw-alias/shot.CR2' if mapped else str(raw)
    if mapped:
        monkeypatch.setitem(config.VIEWER_CONFIG, 'path_mapping', {'/private-raw-alias': str(tmp_path)})
    seed_photos_prefix(str(tmp_path), [{'path': str(photo), 'filename': photo.name}])
    seed_photos_prefix('/private-raw-alias/' if mapped else str(tmp_path),
                       [{'path': raw_catalog, 'filename': raw.name}])

    def visibility(user_id):
        return 'photos.path != ?', [raw_catalog]
    monkeypatch.setattr(comparison, 'get_visibility_clause', visibility)
    monkeypatch.setattr(related_files, 'get_visibility_clause', visibility)
    monkeypatch.setattr(related_files, 'is_multi_user_enabled', lambda: multi_user)
    monkeypatch.setattr(related_files, 'get_user_directories', lambda user_id: [str(tmp_path)])
    monkeypatch.setattr(raw_processing, 'get_darktable_profiles', lambda: ['standard'])
    for kind in ('raw', 'darktable'):
        response = regular_client.get('/api/download', params={'path': str(photo), 'type': kind, 'profile': 'standard'})
        assert response.status_code == 404
        assert b'private RAW fixture' not in response.content
        assert str(tmp_path) not in response.text
    options = regular_client.get('/api/download/options', params={'path': str(photo)})
    assert options.status_code == 200
    assert options.json()['options'] == [{'type': 'original', 'label': 'original'}]
    original = regular_client.get('/api/download', params={'path': str(photo)})
    assert original.status_code == 200
    assert original.content == b'public JPEG fixture'
    assert raw.read_bytes() == b'private RAW fixture'


@pytest.mark.parametrize('kind', ['raw', 'darktable'])
def test_download_without_raw_falls_back_to_original(regular_client, seed_photos_prefix, tmp_path, monkeypatch, kind):
    from api import config

    photo = tmp_path / 'shot.jpg'
    photo.write_bytes(b'original JPEG fixture')
    monkeypatch.setitem(config.VIEWER_CONFIG, 'scan_directories', [str(tmp_path)])
    seed_photos_prefix(str(tmp_path), [{'path': str(photo), 'filename': photo.name}])
    response = regular_client.get('/api/download', params={'path': str(photo), 'type': kind, 'profile': 'standard'})
    assert response.status_code == 200
    assert response.content == b'original JPEG fixture'


def test_visible_indexed_companion_download_and_development_remain_available(
    regular_client, seed_photos_prefix, tmp_path, monkeypatch
):
    from api import config, related_files

    photo, raw = tmp_path / 'shot.jpg', tmp_path / 'shot.CR2'
    photo.write_bytes(b'JPEG fixture')
    raw.write_bytes(b'permitted RAW fixture')
    monkeypatch.setitem(config.VIEWER_CONFIG, 'scan_directories', [str(tmp_path)])
    seed_photos_prefix(str(tmp_path), [
        {'path': str(path), 'filename': path.name} for path in (photo, raw)
    ])
    monkeypatch.setattr(related_files, 'is_multi_user_enabled', lambda: True)
    monkeypatch.setattr(related_files, 'get_user_directories', lambda user_id: [str(tmp_path)])
    monkeypatch.setattr(raw_processing, 'get_darktable_profiles', lambda: ['standard'])
    converted = []

    async def develop(path, profile, quality):
        converted.append((path, profile))
        return b'developed JPEG fixture'

    monkeypatch.setattr(raw_processing, 'convert_raw_darktable_async', develop)
    options = regular_client.get('/api/download/options', params={'path': str(photo)})
    assert options.status_code == 200
    assert {option['type'] for option in options.json()['options']} == {'original', 'raw', 'darktable'}
    response = regular_client.get('/api/download', params={'path': str(photo), 'type': 'raw'})
    assert response.status_code == 200 and response.content == b'permitted RAW fixture'
    response = regular_client.get('/api/download', params={'path': str(photo), 'type': 'darktable', 'profile': 'standard'})
    assert response.status_code == 200 and response.content == b'developed JPEG fixture'
    assert converted == [(str(raw), 'standard')]


def test_linked_raw_companion_is_never_downloaded_through_a_visible_jpeg(
    regular_client, seed_photos_prefix, tmp_path, monkeypatch
):
    from api import config

    folder = tmp_path / 'library'
    folder.mkdir()
    photo, raw = folder / 'shot.jpg', folder / 'shot.CR2'
    secret = tmp_path / 'private.bin'
    photo.write_bytes(b'JPEG fixture')
    secret.write_bytes(b'private linked RAW fixture')
    symlink_or_skip(raw, secret)
    monkeypatch.setitem(config.VIEWER_CONFIG, 'scan_directories', [str(folder)])
    seed_photos_prefix(str(folder), [{'path': str(photo), 'filename': photo.name}])
    response = regular_client.get('/api/download', params={'path': str(photo), 'type': 'raw'})
    assert response.status_code == 404
    assert secret.read_bytes() == b'private linked RAW fixture'
    assert regular_client.get('/api/download/options', params={'path': str(photo)}).json()['options'] == [
        {'type': 'original', 'label': 'original'}]


def test_jpeg_only_download_options_reuse_absence_without_caching_download_authority(
        regular_client, seed_photos_prefix, tmp_path, monkeypatch):
    from api import config, related_files
    from utils.image_loading import RAW_EXTENSIONS

    photo = tmp_path / 'shot.jpg'
    photo.write_bytes(b'original JPEG fixture')
    monkeypatch.setitem(config.VIEWER_CONFIG, 'scan_directories', [str(tmp_path)])
    seed_photos_prefix(str(tmp_path), [{'path': str(photo), 'filename': photo.name}])
    probes, inventories = [], []
    library_parents = {tmp_path, tmp_path.resolve()}
    is_file = Path.is_file
    inspect = related_files.related_files

    def probe(path, *args, **kwargs):
        if path.parent in library_parents and path.suffix.lower() in RAW_EXTENSIONS:
            probes.append(path)
        return is_file(path, *args, **kwargs)

    def inventory(*args, **kwargs):
        inventories.append(1)
        return inspect(*args, **kwargs)

    monkeypatch.setattr(Path, 'is_file', probe)
    monkeypatch.setattr(related_files, 'related_files', inventory)
    for _ in range(2):
        response = regular_client.get('/api/download/options', params={'path': str(photo)})
        assert response.status_code == 200
        assert response.json()['options'] == [{'type': 'original', 'label': 'original'}]
    assert len(probes) == 2 * len(RAW_EXTENSIONS)
    assert inventories == [1]
    # The download endpoint does not take the options shortcut, even when its
    # absence hint is warm. The current inventory and fallback still run.
    downloaded = regular_client.get('/api/download', params={'path': str(photo), 'type': 'raw'})
    assert downloaded.status_code == 200 and downloaded.content == b'original JPEG fixture'
    assert inventories == [1, 1]


def test_options_do_not_follow_a_raw_leaf_link_before_authorization(
        regular_client, seed_photos_prefix, tmp_path, monkeypatch):
    from api import config
    from utils.image_loading import RAW_EXTENSIONS

    library = tmp_path / 'library'
    library.mkdir()
    photo, raw = library / 'shot.jpg', library / 'shot.CR2'
    secret = tmp_path / 'outside-library.bin'
    photo.write_bytes(b'JPEG fixture')
    secret.write_bytes(b'private RAW target')
    symlink_or_skip(raw, secret)
    monkeypatch.setitem(config.VIEWER_CONFIG, 'scan_directories', [str(library)])
    seed_photos_prefix(str(library), [{'path': str(photo), 'filename': photo.name}])
    original_stat = Path.stat
    library_parents = {library, library.resolve()}

    def no_raw_follow(path, *args, **kwargs):
        if path.parent in library_parents and path.suffix.lower() in RAW_EXTENSIONS and kwargs.get('follow_symlinks', True):
            pytest.fail('download options followed a RAW candidate before the no-follow inventory')
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'stat', no_raw_follow)
    options = regular_client.get('/api/download/options', params={'path': str(photo)})
    assert options.status_code == 200, options.text
    assert options.json()['options'] == [{'type': 'original', 'label': 'original'}]
    assert secret.read_bytes() == b'private RAW target'


def test_positive_raw_hint_is_reauthorized_after_visibility_changes(
        regular_client, seed_photos_prefix, tmp_path, monkeypatch):
    from api import config, related_files
    from api.routers import comparison

    photo, raw = tmp_path / 'shot.jpg', tmp_path / 'shot.CR2'
    photo.write_bytes(b'JPEG fixture')
    raw.write_bytes(b'private RAW fixture')
    monkeypatch.setitem(config.VIEWER_CONFIG, 'scan_directories', [str(tmp_path)])
    seed_photos_prefix(str(tmp_path), [{'path': str(path), 'filename': path.name} for path in (photo, raw)])
    permitted = regular_client.get('/api/download/options', params={'path': str(photo)})
    assert permitted.status_code == 200
    assert any(option['type'] == 'raw' for option in permitted.json()['options'])
    monkeypatch.setattr(comparison, 'get_visibility_clause', lambda user: ('photos.path != ?', [str(raw)]))
    monkeypatch.setattr(related_files, 'get_visibility_clause', lambda user: ('photos.path != ?', [str(raw)]))
    refused = regular_client.get('/api/download/options', params={'path': str(photo)})
    assert refused.status_code == 200
    assert refused.json()['options'] == [{'type': 'original', 'label': 'original'}]
    assert regular_client.get('/api/download', params={'path': str(photo), 'type': 'raw'}).status_code == 404


def test_absence_hint_expires_before_a_new_raw_is_advertised(
        regular_client, seed_photos_prefix, tmp_path, monkeypatch):
    import time
    from api import config

    photo, raw = tmp_path / 'shot.jpg', tmp_path / 'shot.CR2'
    photo.write_bytes(b'JPEG fixture')
    monkeypatch.setitem(config.VIEWER_CONFIG, 'scan_directories', [str(tmp_path)])
    seed_photos_prefix(str(tmp_path), [{'path': str(photo), 'filename': photo.name}])
    assert regular_client.get('/api/download/options', params={'path': str(photo)}).json()['options'] == [
        {'type': 'original', 'label': 'original'}]
    raw.write_bytes(b'new RAW fixture')
    seed_photos_prefix(str(tmp_path), [{'path': str(raw), 'filename': raw.name}])
    assert regular_client.get('/api/download/options', params={'path': str(photo)}).json()['options'] == [
        {'type': 'original', 'label': 'original'}]
    raw_processing._companion_raw_cache[(photo.stem, str(photo.resolve().parent))] = (
        time.monotonic() - raw_processing._COMPANION_RAW_TTL - 1, None)
    fresh = regular_client.get('/api/download/options', params={'path': str(photo)})
    assert fresh.status_code == 200
    assert any(option['type'] == 'raw' for option in fresh.json()['options'])
    downloaded = regular_client.get('/api/download', params={'path': str(photo), 'type': 'raw'})
    assert downloaded.status_code == 200 and downloaded.content == b'new RAW fixture'
