"""``/image?variant=raw``: the RAW beside a photo, under the same access rule as its download."""
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from api import config, related_files
from api.routers import comparison, thumbnails

RENDER = b'\xff\xd8rendered RAW\xff\xd9'


@pytest.fixture
def shoot(tmp_path, seed_photos_prefix, monkeypatch):
    """A JPEG with a RAW beside it, a JPEG without, and a RAW that is a photo of its own."""
    for name in ('pair.jpg', 'pair.CR2', 'alone.jpg', 'own.CR2', 'edit.tif', 'edit.CR2', 'phone.heic'):
        (tmp_path / name).write_bytes(b'original ' + name.encode())
    monkeypatch.setitem(config.VIEWER_CONFIG, 'scan_directories', [str(tmp_path)])
    seed_photos_prefix(str(tmp_path) + os.sep, [
        dict(path=str(tmp_path / name), filename=name) for name in ('alone.jpg', 'own.CR2', 'edit.tif', 'phone.heic')
    ] + [dict(path=str(tmp_path / 'pair.jpg'), filename='pair.jpg', sequence_kind='bracket', preview_revision='r1')])
    converted = []

    def convert(path, *args):
        converted.append(os.path.basename(path))
        return RENDER
    monkeypatch.setattr(thumbnails, '_convert_raw_cached', convert)
    return tmp_path, converted


def _image(client, path, **params):
    return client.get('/image', params={'path': str(path), **params})


def test_the_raw_beside_a_photo_renders_like_a_library_raw(regular_client, shoot, monkeypatch):
    folder, _ = shoot
    calls = []

    def convert(*args):
        calls.append(args)
        return RENDER
    monkeypatch.setattr(thumbnails, '_convert_raw_cached', convert)
    assert _image(regular_client, folder / 'pair.jpg', variant='raw').status_code == 200
    (path, mtime, _quality, sequence_kind, revision, camera_bytes), = calls
    assert (os.path.basename(path), mtime) == ('pair.CR2', os.path.getmtime(folder / 'pair.CR2'))
    assert (sequence_kind, revision, camera_bytes) == ('bracket', 'r1', True)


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


def test_a_raw_beside_a_tiff_is_shown_too(regular_client, shoot):
    folder, converted = shoot
    assert _image(regular_client, folder / 'edit.tif', variant='raw').content == RENDER
    assert converted == ['edit.CR2']


def _ask_together(client, path, monkeypatch, outcome, converter='_convert_raw_cached', **params):
    """Three requests for one picture; the conversion ends as `outcome` once the others have waited for it."""
    started, release, conversions = threading.Event(), threading.Event(), []

    def convert(converting, *args):
        conversions.append(os.path.basename(converting))
        started.set()
        assert release.wait(10)
        return outcome()
    monkeypatch.setattr(thumbnails, converter, convert)
    # The limit of the 1920 px renders must not apply to a full-size picture.
    monkeypatch.setattr(thumbnails, '_RENDER_WAIT_SECONDS', 0.05)
    joined = threading.Semaphore(0)
    shared = thumbnails._coalesced_image

    def count(*args, **kwargs):
        joined.release()
        return shared(*args, **kwargs)
    monkeypatch.setattr(thumbnails, '_coalesced_image', count)
    with ThreadPoolExecutor(3) as pool:
        answers = [pool.submit(_image, client, path, **params) for _ in range(3)]
        assert started.wait(10)
        for _ in answers:
            assert joined.acquire(timeout=10)
        time.sleep(0.3)
        release.set()
        responses = [answer.result() for answer in answers]
    assert not thumbnails._render_inflight
    return responses, conversions


def test_requests_for_the_same_raw_at_once_share_one_conversion(regular_client, shoot, monkeypatch):
    folder, _ = shoot
    responses, conversions = _ask_together(regular_client, folder / 'pair.jpg', monkeypatch, lambda: RENDER, variant='raw')
    assert [(response.status_code, response.content) for response in responses] == [(200, RENDER)] * 3
    assert conversions == ['pair.CR2']


@pytest.mark.parametrize('name', ['phone.heic', 'edit.tif'])
def test_requests_for_the_same_heif_or_tiff_at_once_share_one_conversion(regular_client, shoot, monkeypatch, name):
    folder, _ = shoot
    responses, conversions = _ask_together(
        regular_client, folder / name, monkeypatch, lambda: RENDER, converter='_convert_nonraw_cached')
    assert [(response.status_code, response.content) for response in responses] == [(200, RENDER)] * 3
    assert conversions == [name]


def test_a_shared_conversion_that_fails_fails_for_all_and_is_tried_again(regular_client, shoot, monkeypatch):
    folder, _ = shoot

    def fail():
        raise RuntimeError('unreadable')
    responses, conversions = _ask_together(regular_client, folder / 'pair.jpg', monkeypatch, fail, variant='raw')
    assert [response.status_code for response in responses] == [500] * 3
    assert conversions == ['pair.CR2']
    monkeypatch.setattr(thumbnails, '_convert_raw_cached', lambda *args: RENDER)
    assert _image(regular_client, folder / 'pair.jpg', variant='raw').content == RENDER
