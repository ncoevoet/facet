"""``/image?variant=raw``: the RAW beside a JPEG, under the same access rule as its download."""
import os

import pytest

from api import config, related_files
from api.routers import comparison, thumbnails

RENDER = b'\xff\xd8rendered RAW\xff\xd9'


@pytest.fixture
def shoot(tmp_path, seed_photos_prefix, monkeypatch):
    """A JPEG with a RAW beside it, a JPEG without, and a RAW that is a photo of its own."""
    for name in ('pair.jpg', 'pair.CR2', 'alone.jpg', 'own.CR2'):
        (tmp_path / name).write_bytes(b'original ' + name.encode())
    monkeypatch.setitem(config.VIEWER_CONFIG, 'scan_directories', [str(tmp_path)])
    seed_photos_prefix(str(tmp_path) + os.sep, [
        dict(path=str(tmp_path / name), filename=name) for name in ('pair.jpg', 'alone.jpg', 'own.CR2')])
    converted = []

    def convert(path, *args):
        converted.append(os.path.basename(path))
        return RENDER
    monkeypatch.setattr(thumbnails, '_convert_raw_cached', convert)
    return tmp_path, converted


def _image(client, path, **params):
    return client.get('/image', params={'path': str(path), **params})


def test_the_raw_variant_shows_the_raw_and_the_photo_stays_the_default(regular_client, shoot):
    folder, converted = shoot
    assert _image(regular_client, folder / 'pair.jpg').content == b'original pair.jpg'
    assert converted == []
    raw = _image(regular_client, folder / 'pair.jpg', variant='raw')
    assert raw.status_code == 200 and raw.content == RENDER
    assert raw.headers['content-type'] == 'image/jpeg'
    assert converted == ['pair.CR2']


def test_a_photo_that_is_a_raw_shows_itself(regular_client, shoot):
    folder, converted = shoot
    assert _image(regular_client, folder / 'own.CR2', variant='raw').content == RENDER
    assert converted == ['own.CR2']


def test_no_raw_beside_the_photo_is_not_found(regular_client, shoot):
    folder, _ = shoot
    assert _image(regular_client, folder / 'alone.jpg', variant='raw').status_code == 404
    # The variant names no file of its own: a RAW that is no photo cannot be asked for.
    assert _image(regular_client, folder / 'pair.CR2', variant='raw').status_code == 404
    assert _image(regular_client, folder / 'pair.jpg', variant='tiff').status_code == 422


def test_a_raw_this_account_may_not_see_is_not_found(regular_client, shoot, seed_photos_prefix, monkeypatch):
    folder, converted = shoot
    hidden = str(folder / 'pair.CR2')
    seed_photos_prefix(hidden, [dict(path=hidden, filename='pair.CR2')])
    for module in (comparison, related_files, thumbnails):
        monkeypatch.setattr(module, 'get_visibility_clause', lambda user_id: ('photos.path != ?', [hidden]))
    assert _image(regular_client, folder / 'pair.jpg', variant='raw').status_code == 404
    assert converted == []


def test_a_raw_that_cannot_be_converted_says_so_without_naming_the_file(regular_client, shoot, monkeypatch):
    folder, _ = shoot

    def fail(*args):
        raise RuntimeError('unreadable')
    monkeypatch.setattr(thumbnails, '_convert_raw_cached', fail)
    response = _image(regular_client, folder / 'pair.jpg', variant='raw')
    assert response.status_code == 500 and str(folder) not in response.text
