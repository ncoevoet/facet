"""The on-the-fly crop for faces without a stored one cuts the face, wherever it is."""
from io import BytesIO

import numpy as np
import pytest
from PIL import Image, ImageDraw

from api.database import get_db

PREFIX = '/facecrop/'


def _jpeg(width, height, box):
    """The stored 640 px thumbnail of a grey width x height photo with a red face at ``box``."""
    image = Image.new('RGB', (width, height), (128, 128, 128))
    ImageDraw.Draw(image).rectangle((box[0], box[1], box[2] - 1, box[3] - 1), fill=(255, 0, 0))
    image.thumbnail((640, 640))
    output = BytesIO()
    image.save(output, format='JPEG', quality=95)
    return output.getvalue()


def _red_share(content):
    pixels = np.asarray(Image.open(BytesIO(content)).convert('RGB'))
    return ((pixels[..., 0] > 180) & (pixels[..., 1] < 90) & (pixels[..., 2] < 90)).mean()


@pytest.fixture()
def face_crop(edition_client, seed_people):
    def get(box, size=(6000, 4000), stored_size=None, thumbnail=None, name='photo.jpg'):
        stored_w, stored_h = stored_size or size
        path = seed_people.photo(PREFIX, name, image_width=stored_w, image_height=stored_h,
                                 thumbnail=thumbnail or _jpeg(*size, box))
        return edition_client.get(f'/face_thumbnail/{seed_people.face(path, bbox=box)}')
    return get


def _box(size, position, side=600, margin=60):
    width, height = size
    x = {'left': margin, 'mid': (width - side) // 2, 'right': width - side - margin}[position[0]]
    y = {'top': margin, 'mid': (height - side) // 2, 'bottom': height - side - margin}[position[1]]
    return x, y, x + side, y + side


@pytest.mark.parametrize('size', [(6000, 4000), (4000, 6000)], ids=['landscape', 'portrait'])
@pytest.mark.parametrize('position', [('left', 'top'), ('right', 'top'), ('left', 'bottom'),
                                      ('right', 'bottom'), ('mid', 'mid')], ids='-'.join)
def test_crop_is_the_face(face_crop, size, position):
    response = face_crop(_box(size, position), size)

    assert response.status_code == 200
    # The box plus 20% padding per side: the face fills half of the crop or more.
    assert _red_share(response.content) > 0.45


def test_face_smaller_than_the_minimum_crop_stays_on_the_face(face_crop):
    # 120 px of 6000 is 13 px of the thumbnail, under min_crop_size_px.
    response = face_crop((300, 300, 420, 420))

    assert response.status_code == 200
    assert _red_share(response.content) > 0.2


def test_narrow_face_keeps_its_height(face_crop):
    # 11 x 26 px of the thumbnail, 15 x 36 with padding: only the width is under min_crop_size_px (20).
    response = face_crop((2000, 1000, 2100, 1240))

    assert response.status_code == 200
    assert Image.open(BytesIO(response.content)).size == (20, 36)


def test_box_partly_outside_the_image_is_clipped(face_crop):
    response = face_crop((-90, -90, 510, 510))

    assert response.status_code == 200
    assert _red_share(response.content) > 0.6


@pytest.mark.parametrize('stored_size', [(None, None), (640, 427), (4000, 6000), (6000, 3375)],
                         ids=['null', 'box-outside', 'swapped', 'other-aspect'])
def test_no_crop_without_a_usable_frame(face_crop, stored_size):
    # A 3:2 thumbnail and a box in a 6000x4000 frame that the stored size does not describe.
    assert face_crop((5000, 3000, 5600, 3600), stored_size=stored_size).status_code == 404


def test_cached_crop_follows_the_stored_size(edition_client, seed_people):
    box = (600, 600, 1200, 1200)
    path = seed_people.photo(PREFIX, 'resized.jpg', image_width=6000, image_height=4000,
                             thumbnail=_jpeg(6000, 4000, box))
    url = f'/face_thumbnail/{seed_people.face(path, bbox=box)}'
    first = edition_client.get(url)
    assert first.status_code == 200
    seed_people.photo(PREFIX, 'resized.jpg', image_width=3000, image_height=2000,
                      thumbnail=_jpeg(6000, 4000, box))

    second = edition_client.get(url)
    assert second.status_code == 200
    assert second.content != first.content


def test_tiny_face_in_the_corner_stays_inside_the_thumbnail(face_crop):
    response = face_crop((0, 0, 60, 60))

    assert response.status_code == 200
    # An unclamped minimum crop reaches outside the image and is mostly padding.
    assert _red_share(response.content) > 0.18


def test_crop_keeps_padding_around_the_face(face_crop):
    response = face_crop(_box((6000, 4000), ('mid', 'mid')))

    assert response.status_code == 200
    assert 0.45 < _red_share(response.content) < 0.65


def test_manual_face_uses_its_own_frame(edition_client, seed_people):
    box = (600, 600, 1200, 1200)
    path = seed_people.photo(PREFIX, 'manual.jpg', thumbnail=_jpeg(6000, 4000, box))
    face_id = seed_people.face(path, bbox=box)
    with get_db() as conn, conn:
        conn.execute('UPDATE faces SET is_manual=1, manual_width=6000, manual_height=4000 WHERE id=?',
                     (face_id,))

    response = edition_client.get(f'/face_thumbnail/{face_id}')

    assert response.status_code == 200
    assert _red_share(response.content) > 0.45


@pytest.mark.parametrize('representative', [True, False], ids=['representative', 'by-confidence'])
@pytest.mark.parametrize('unusable,status', [(1, 200), (4, 200), (5, 404)])
def test_person_picture_moves_on_to_a_face_that_has_one(edition_client, seed_people,
                                                        representative, unusable, status):
    person = seed_people.person('Ada')
    broken = []
    for index in range(unusable):
        # No stored crop and no photo size: nothing to show.
        path = seed_people.photo(PREFIX, f'broken{index}.jpg', thumbnail=_jpeg(600, 400, (0, 0, 60, 60)))
        broken.append(seed_people.face(path, person, confidence=0.9))
    path = seed_people.photo(PREFIX, 'good.jpg')
    good = seed_people.face(path, person, confidence=0.5)
    output = BytesIO()
    Image.new('RGB', (32, 32), (255, 0, 0)).save(output, format='JPEG')
    with get_db() as conn, conn:
        conn.execute('UPDATE faces SET face_thumbnail=? WHERE id=?', (output.getvalue(), good))
        conn.execute('UPDATE persons SET representative_face_id=? WHERE id=?',
                     (broken[0] if representative else None, person))

    response = edition_client.get(f'/person_thumbnail/{person}')

    assert response.status_code == status
    if status == 200:
        assert response.content == output.getvalue()
