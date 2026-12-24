"""A picture frame never shows a photo whose file is gone, and draws from more than a handful."""
import sqlite3

import pytest

from tests.test_frame import DB_PATH, TOKEN, _THUMB, frame_cfg  # noqa: F401

PREFIX = '/framegone/'
CATEGORY = 'framegone'


@pytest.fixture()
def photos(seed_photos_prefix, frame_cfg):  # noqa: F811
    names = [f'{number:03}.jpg' for number in range(60)]
    seed_photos_prefix(PREFIX, [
        {'path': PREFIX + name, 'filename': name, 'aggregate': 8 + number / 100, 'category': CATEGORY,
         'image_width': 64, 'image_height': 48} for number, name in enumerate(names)])
    frame_cfg['categories'] = [CATEGORY]
    return [PREFIX + name for name in names]


def _mark(path, state):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute('INSERT INTO photo_file_state(photo_path,state) VALUES (?,?)', (path, state))


@pytest.mark.parametrize('state', ['trashed', 'moved', 'missing'])
def test_a_gone_photo_is_neither_listed_nor_served(client, photos, state):
    listed = client.get(f'/api/frame/photos?token={TOKEN}&count=100').json()['photos']
    assert len(listed) == 60
    with sqlite3.connect(DB_PATH) as conn:
        rowid = conn.execute('SELECT rowid FROM photos WHERE path=?', (photos[-1],)).fetchone()[0]
    identity = next(item['id'] for item in listed if item['id'].split('.')[0] == str(rowid))
    _mark(photos[-1], state)
    after = client.get(f'/api/frame/photos?token={TOKEN}&count=100').json()['photos']
    assert len(after) == 59 and identity not in {item['id'] for item in after}
    assert client.get(f'/api/frame/image/{identity}?token={TOKEN}').status_code == 404


def test_one_photo_at_a_time_comes_from_the_whole_best_set(photos):
    from api.routers.frame import _frame_config, _sample
    seen = {_sample(_frame_config(), 1, 'path')[0]['path'] for _ in range(300)}
    assert len(seen) > 40


def test_one_photo_at_a_time_never_leaves_the_best_set(photos, monkeypatch):
    from api.routers import frame
    monkeypatch.setattr(frame, '_MIN_POOL', 10)
    seen = {frame._sample(frame._frame_config(), 1, 'path')[0]['path'] for _ in range(200)}
    assert seen <= set(photos[-10:]) and len(seen) > 5


def test_a_list_keeps_its_random_order(photos):
    from api.routers.frame import _frame_config, _sample
    orders = [[row['path'] for row in _sample(_frame_config(), 60, 'path')] for _ in range(3)]
    assert sorted(orders[0]) == sorted(photos)
    assert any(order != sorted(order) for order in orders) and orders[0] != orders[1]
