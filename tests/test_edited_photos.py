"""A photo edited or replaced under its path is scored again; one that only got new metadata is not.

The cells: file size (same / other / unknown) x picture (same / other / unreadable) x data the
user set by hand. The scans run ``facet.main`` with the scoring replaced (``test_rescan_paths``).
"""

import logging
import os
import time
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("imagehash")
pytest.importorskip("cv2")

import imagehash
from PIL import Image, ImageEnhance

import facet
from config import ScoringConfig
from db import get_connection
from db.embedding_space import ARCFACE_MODEL, SFACE_MODEL
from db.face_identity import face_identity_token
from db.maintenance import downsized_jpeg
from db.schema import FACES_UPSERT_SQL, face_upsert_row
from db.thumbnails import save_thumbnails
from faces.clusterer import extract_faces_from_existing
from processing import edited_photos as module
from processing.edited_photos import edited_photos
from processing.scorer import process_bursts
from processing.watcher import WATCH_DEFERRED_PATHS_ENV
from tests import test_rescan_paths, test_rescan_preservation
from tests.conftest import insert_photo
from utils.image_loading import load_image_from_path
from utils.image_transforms import generate_photo_thumbnail

pytestmark = pytest.mark.timeout(120)
scan = test_rescan_paths.scan  # the fixtures, shared rather than copied
scored_db = test_rescan_preservation.scored_db

LONG_AGO = time.time() - 3600
DERIVED = {
    'narrative_moment': 'beach', 'narrative_moment_confidence': 0.9, 'junk_kind': 'screenshot', 'ocr_text': 'STOP',
    'vlm_critique': 'old', 'vlm_critique_translated': 'alt', 'dominant_hue': 10.0, 'color_temp': 'warm',
    'distortion_attributes': '[]', 'skin_tone_delta': 1.0, 'skin_tone_cast': 'green', 'aesthetic_clip': 5.0,
    'eyes_open_score': 9.0, 'expression_score': 9.0,
}
BY_HAND = {
    'star_rating': 4, 'is_favorite': 1, 'is_kept': 1, 'caption': 'our garden', 'gps_latitude': 1.5,
    'gps_longitude': 2.5, 'gps_manually_set': 1, 'date_taken': '2001:02:03 04:05:06', 'date_manually_set': 1,
    'burst_reviewed': 1,
}


def _picture(seed, size=(1200, 900)):
    """A photo-like picture: soft shapes that differ from seed to seed."""
    coarse = np.random.default_rng(seed).integers(40, 200, (6, 8, 3), dtype=np.uint8)
    return Image.fromarray(coarse).resize(size, Image.Resampling.BICUBIC)


def _write(path, picture, changed=LONG_AGO, **options):
    path.parent.mkdir(parents=True, exist_ok=True)
    picture.save(path, quality=92, **options)
    os.utime(path, (changed, changed))


def _write_metadata(path, note=b'rated ***'):
    """What a rating program does to a JPEG: another segment in front, the same picture data."""
    data = path.read_bytes()
    path.write_bytes(data[:2] + b'\xff\xfe' + (len(note) + 2).to_bytes(2, 'big') + note + data[2:])
    os.utime(path, (LONG_AGO, LONG_AGO))


def _store(db, path, **columns):
    """The row a scan stores for the file at ``path``, plus ``columns``."""
    picture = load_image_from_path(path)[0]
    with get_connection(db, row_factory=False) as conn:
        insert_photo(conn, {
            'path': str(path), 'filename': path.name, 'file_size': path.stat().st_size, 'aggregate': 5.0,
            'image_width': picture.width, 'image_height': picture.height, 'phash': str(imagehash.phash(picture)),
            'thumbnail': generate_photo_thumbnail(picture), **columns})
        conn.commit()


def _column(db, path, *names):
    with get_connection(db, row_factory=False) as conn:
        return conn.execute(f"SELECT {', '.join(names)} FROM photos WHERE path = ?", (str(path),)).fetchone()


def _changed(db, *paths, **options):
    return edited_photos(db, {str(p): p.stat().st_size for p in paths}, **options)


@pytest.fixture
def photo(scan, tmp_path):
    """One stored photo; ``scan.db`` is its library."""
    path = tmp_path / 'photos' / 'a.jpg'
    _write(path, _picture(1))
    _store(scan.db, path, **DERIVED, **BY_HAND)
    return path


def _forgotten(db, path):
    return set(_column(db, path, *DERIVED)) == {None}


def _untouched(db, path):
    return _column(db, path, *DERIVED) == tuple(DERIVED.values())


# --- other size --------------------------------------------------------------

def test_new_metadata_only_stores_the_new_size(scan, photo, caplog):
    _write_metadata(photo)
    assert _column(scan.db, photo, 'file_size') != (photo.stat().st_size,)
    with caplog.at_level(logging.INFO, logger='facet'):
        assert scan(photo.parent).scored == []
    assert '0 photos were edited or replaced and are scored again, 1 kept their picture.' in caplog.text
    assert _column(scan.db, photo, 'file_size') == (photo.stat().st_size,)
    assert _untouched(scan.db, photo)
    caplog.clear()
    with caplog.at_level(logging.INFO, logger='facet'):
        assert scan(photo.parent).scored == []
    assert 'known files changed' not in caplog.text   # settled: not decoded again


@pytest.mark.parametrize('edit', [
    lambda p: p.point(lambda v: min(255, int(v * 1.05))),
    lambda p: ImageEnhance.Color(p).enhance(0),
    lambda p: p.crop((60, 45, *p.size)),
    lambda p: p.transpose(Image.Transpose.ROTATE_90),
    lambda p: p.resize((1000, 750)),
    lambda p: _picture(2),
], ids=['brighter', 'black and white', 'cropped', 'rotated', 'smaller', 'another photo'])
def test_another_picture_is_scored_again(scan, photo, edit):
    _write(photo, edit(_picture(1)))
    assert _column(scan.db, photo, 'file_size') != (photo.stat().st_size,)
    assert scan(photo.parent).scored == [str(photo)]


def test_a_file_scanned_on_its_own_under_a_name_used_before_is_scored_again(scan, photo):
    """An add-on merges again and takes the name of a merge that went to the trash."""
    _write(photo, _picture(2))
    assert scan(photo, '--ai-edit').scored == [str(photo)]


def test_a_small_retouch_is_scored_again(scan, photo):
    picture = _picture(1)
    picture.paste((255, 255, 255), (600, 400, 650, 450))
    _write(photo, picture)
    assert _changed(scan.db, photo) == {str(photo)}


def test_a_picture_saved_again_is_the_same_picture(scan, photo):
    Image.open(photo).save(photo, quality=80)
    os.utime(photo, (LONG_AGO, LONG_AGO))
    assert _changed(scan.db, photo) == set()
    assert _column(scan.db, photo, 'file_size') == (photo.stat().st_size,)


@pytest.mark.parametrize('now, scored_again', [
    (_picture(1), False),
    (_picture(1).point(lambda v: min(255, int(v * 1.05))), True),
    (_picture(1).resize((1200, 800)), True),
], ids=['same picture', 'brighter', 'other shape'])
def test_the_small_thumbnail_of_an_exported_library_is_compared_too(scan, photo, now, scored_again):
    with get_connection(scan.db) as conn:
        small = downsized_jpeg(generate_photo_thumbnail(_picture(1)), 320)
        save_thumbnails(conn, [(str(photo), small)])
        conn.execute('UPDATE photos SET image_width = NULL')   # so only the thumbnail tells the shape
        conn.commit()
    _write(photo, now, comment=b'rated ***')
    assert _changed(scan.db, photo) == ({str(photo)} if scored_again else set())


def test_an_orientation_tag_written_later_turns_the_picture(scan, photo):
    exif = Image.Exif()
    exif[0x0112] = 6
    _write(photo, _picture(1), exif=exif)
    assert _changed(scan.db, photo) == {str(photo)}


def test_an_edited_photo_forgets_what_facet_derived_and_keeps_what_the_user_set(scan, photo):
    _write(photo, ImageEnhance.Color(_picture(1)).enhance(0))
    assert _changed(scan.db, photo) == {str(photo)}
    assert _forgotten(scan.db, photo)
    assert _column(scan.db, photo, *BY_HAND) == tuple(BY_HAND.values())


def test_a_photo_the_user_called_no_junk_stays_so(scan, photo):
    with get_connection(scan.db) as conn:
        conn.execute("UPDATE photos SET junk_kind = 'not_junk'")
        conn.commit()
    _write(photo, _picture(2))
    assert _changed(scan.db, photo) == {str(photo)}
    assert _column(scan.db, photo, 'junk_kind') == ('not_junk',)


def test_a_refreshed_edit_stays_in_its_burst_until_it_is_scored_again(
        scan, scored_db, edition_client, monkeypatch, tmp_path):
    """The burst pass renumbers the groups, also when only another folder got new photos."""
    paths = {name: tmp_path / 'photos' / name for name in ('a1.jpg', 'a2.jpg', 'b1.jpg', 'b2.jpg')}

    def store(path, day, picture):
        _write(path, picture)
        _store(scan.db, path, date_taken=f'2020:01:{day} 10:00:00', phash=f'{int(day):x}' * 16, qrealign_score=7.5)

    def bursts():
        process_bursts(scan.db)
        found = {}
        with get_connection(scan.db, row_factory=False) as conn:
            for name, group in conn.execute(
                    'SELECT filename, burst_group_id FROM photos WHERE burst_group_id IS NOT NULL ORDER BY filename'):
                found.setdefault(group, []).append(name)
        return sorted(found.values())

    for seed, (name, path) in enumerate(paths.items()):
        store(path, '11' if name < 'b' else '12', _picture(seed))
    assert bursts() == [['a1.jpg', 'a2.jpg'], ['b1.jpg', 'b2.jpg']]

    edited = paths['b1.jpg']
    _write(edited, _picture(2).crop((60, 45, 1200, 900)))
    monkeypatch.setattr('api.database.DEFAULT_DB_PATH', scan.db)
    assert edition_client.post('/api/photos/refresh', json={'paths': [str(edited)]}).json()['refreshed'] == [str(edited)]
    for name in ('c1.jpg', 'c2.jpg'):
        store(tmp_path / 'other' / name, '10', _picture(9))
    assert bursts() == [['a1.jpg', 'a2.jpg'], ['b1.jpg', 'b2.jpg'], ['c1.jpg', 'c2.jpg']]

    _, scorer = scored_db
    scorer.db_path = scan.db
    phash, = _column(scan.db, edited, 'phash')
    assert _changed(scan.db, *paths.values()) == {str(edited)}
    scorer.save_photos_batch([{**test_rescan_preservation._base_result(str(edited), 9.9),
                               'file_size': edited.stat().st_size, 'phash': phash}])
    # The score of a model this scan did not run belongs to the old picture.
    assert _column(scan.db, edited, 'file_size', 'qrealign_score') == (edited.stat().st_size, None)
    assert scan(edited.parent).scored == []


def test_saving_the_new_scores_keeps_everything_set_by_hand(scored_db, tmp_path):
    """The whole way: check, then the save of a real scan."""
    db, scorer = scored_db
    path = tmp_path / 'a.jpg'
    _write(path, _picture(1))
    _store(db, path, **DERIVED, **BY_HAND)
    with get_connection(db) as conn:
        conn.execute("INSERT INTO albums (id, name) VALUES (7, 'Trip')")
        conn.execute("INSERT INTO album_photos (album_id, photo_path) VALUES (7, ?)", (str(path),))
        conn.execute("INSERT INTO photo_manual_tags (photo_path, tag, source) VALUES (?, 'trip', 'user')", (str(path),))
        conn.execute("INSERT INTO user_preferences (user_id, photo_path, star_rating) VALUES ('alice', ?, 3)",
                     (str(path),))
        conn.execute("INSERT INTO photo_scoring_overrides (photo_path, category_override, source) "
                     "VALUES (?, 'sports', 'manual')", (str(path),))
        conn.commit()
    _write(path, _picture(2))
    assert _changed(db, path) == {str(path)}
    scorer.save_photos_batch([{**test_rescan_preservation._base_result(str(path), 9.9),
                               'file_size': path.stat().st_size, 'thumbnail': generate_photo_thumbnail(_picture(2))}])
    assert _column(db, path, 'aggregate') == (9.9,)
    assert _column(db, path, *BY_HAND) == tuple(BY_HAND.values())
    with get_connection(db, row_factory=False) as conn:
        for table in ('album_photos', 'photo_manual_tags', 'user_preferences', 'photo_scoring_overrides'):
            assert conn.execute(f'SELECT COUNT(*) FROM {table} WHERE photo_path = ?', (str(path),)).fetchone() == (1,)
    assert _changed(db, path) == set()


# --- faces -------------------------------------------------------------------

HERE, ELSEWHERE = [100, 100, 300, 300], [500, 400, 800, 700]
ANN, BOB, CARL = np.eye(3, 512, dtype=np.float32)


def _face(embedding, box, index=0):
    return {'index': index, 'embedding': embedding.tobytes(), 'bbox': box, 'confidence': 0.9, 'thumbnail': b'f',
            'landmark_2d_106': None}


def _save_face(conn, path, *face):
    conn.execute(FACES_UPSERT_SQL, face_upsert_row(str(path), _face(*face), ARCFACE_MODEL))


def _named_on(db, path):
    with get_connection(db, row_factory=False) as conn:
        return {row[0] for row in conn.execute(
            'SELECT person_id FROM faces JOIN persons ON persons.id = person_id '
            'WHERE name IS NOT NULL AND is_manual = 0 AND photo_path = ?', (str(path),))}


def _full_save(scorer, res, path):
    named = _named_on(scorer.db_path, path)
    scorer.save_photos_batch([res])
    assert scorer._pending_centroid_persons == named


def _face_pass(scorer, res, path):
    named = _named_on(scorer.db_path, path)
    scorer.save_photos_partial([(res, load_image_from_path(path)[0], ('face_count',))], True)
    assert scorer._pending_centroid_persons == named


def _forced_extraction(scorer, res, path):
    analyzer = SimpleNamespace(analyze_faces=lambda img: {'face_details': res['face_details']})
    extract_faces_from_existing(SimpleNamespace(
        db_path=scorer.db_path, config=ScoringConfig(validate=False), face_analyzer=analyzer), force=True)


SAVES = [_full_save, _face_pass, _forced_extraction]


def _names_after_an_edit(scored_db, tmp_path, picture, found, change_old_faces=lambda conn, path: None,
                         save=_full_save, before_save=None, **options):
    """The person of each detected face, saved after the photo of Ann (named) and Bob (not) became ``picture``."""
    db, scorer = scored_db
    path = tmp_path / 'a.jpg'
    _write(path, _picture(1))
    _store(db, path)
    with get_connection(db, row_factory=False) as conn:
        conn.execute("INSERT INTO persons (id, name, face_count) VALUES (1, 'Ann', 1)")
        _save_face(conn, path, ANN, HERE)
        conn.execute('UPDATE faces SET person_id = 1')
        _save_face(conn, path, BOB, [0, 0, 90, 90], 1)
        change_old_faces(conn, path)
        conn.commit()

    def stored():
        with get_connection(db, row_factory=False) as conn:
            return [row[0] for row in conn.execute(
                'SELECT person_id FROM faces WHERE is_manual = 0 ORDER BY face_index')]

    before = stored()
    _write(path, picture, **options)
    size = path.stat().st_size
    assert _column(db, path, 'file_size') != (size,)
    if not options:   # Metadata only: --force scans it without this check.
        assert _changed(db, path) == {str(path)}
        assert stored() == before   # the check leaves the faces to the save
    result = {**test_rescan_preservation._base_result(str(path), 9.9), 'file_size': size,
              'image_width': picture.width, 'image_height': picture.height,
              'thumbnail': generate_photo_thumbnail(picture),
              'face_details': [_face(*face, i) for i, face in enumerate(found)]}
    if before_save:
        before_save(scorer, result, path)
        assert stored() == before
    save(scorer, result, path)
    names = stored()
    with get_connection(db, row_factory=False) as conn:
        assert conn.execute('SELECT name, face_count FROM persons WHERE id = 1').fetchone() == ('Ann', names.count(1))
    return names


@pytest.mark.parametrize('picture, found, names', [
    (_picture(1).crop((60, 45, 1200, 900)), [(ANN + 0.5 * BOB, ELSEWHERE)], [1]),
    (_picture(1).crop((60, 45, 1200, 900)), [(BOB, HERE), (ANN, ELSEWHERE)], [None, 1]),
    (_picture(1).crop((60, 45, 1200, 900)), [(ANN + 0.95 * BOB, HERE)], [None]),
    (_picture(2), [(0.4 * ANN + 0.9 * CARL, HERE)], [None]),
    (_picture(2), [], []),
], ids=['cropped', 'cropped, another face in the old place', 'like two people', 'another person', 'nobody'])
@pytest.mark.parametrize('save', SAVES)
def test_a_name_follows_the_face_and_not_its_place(scored_db, tmp_path, picture, found, names, save):
    assert _names_after_an_edit(scored_db, tmp_path, picture, found, save=save) == names


@pytest.mark.parametrize('save', SAVES)
def test_after_a_metadata_write_a_name_follows_the_place(scored_db, tmp_path, save):
    """The faces of the same picture can look different to another face model."""
    assert _names_after_an_edit(scored_db, tmp_path, _picture(1), [(CARL, HERE)], save=save,
                                comment=b'rated ***') == [1]


def _failed_face_pass(scorer, res, path):
    # The model that failed may do so on this photo in every scan: it must not be scored again each time.
    for _ in range(2):
        scorer.save_photos_batch([{**res, 'face_details': None}])
        assert _changed(scorer.db_path, path) == set()


@pytest.mark.parametrize('found, names', [
    ([(CARL, HERE)], [None]), ([(BOB, HERE), (ANN, ELSEWHERE)], [None, 1]),
], ids=['another person', 'the same person elsewhere'])
@pytest.mark.parametrize('save', SAVES)
def test_a_failed_face_pass_leaves_no_name_to_a_place_in_the_old_picture(scored_db, tmp_path, found, names, save):
    assert _names_after_an_edit(scored_db, tmp_path, _picture(2), found, save=save,
                                before_save=_failed_face_pass) == names


def test_a_face_named_after_a_failed_face_pass_gives_its_name_by_likeness_too(scored_db, tmp_path):
    def name(column):
        with get_connection(scored_db[0], row_factory=False) as conn:
            conn.execute('UPDATE persons SET name = ?', (column,))
            conn.commit()

    def fail_unnamed(scorer, res, path):
        name(None)
        _failed_face_pass(scorer, res, path)
        name('Ann')

    assert _names_after_an_edit(scored_db, tmp_path, _picture(2), [(CARL, HERE)], before_save=fail_unnamed) == [None]


def test_a_failed_face_pass_keeps_the_places_in_the_same_picture(scored_db, tmp_path):
    assert _names_after_an_edit(scored_db, tmp_path, _picture(1), [(CARL, HERE)], before_save=_failed_face_pass,
                                comment=b'rated ***') == [1]


BOBS_PLACE, BESIDE_BOB = [0, 0, 90, 90], [20, 0, 110, 90]
CROPPED, SAME = (_picture(1).crop((60, 45, 1200, 900)), {}), (_picture(1), {'comment': b'rated ***'})
REFUSED = [('"eva"', 1, 'r1'), ('"max"', 1, 'r2')]


def _token(conn, face_id):
    path, index, *box, model, embedding = conn.execute(
        'SELECT photo_path, face_index, bbox_x1, bbox_y1, bbox_x2, bbox_y2, embedding_model, embedding '
        'FROM faces WHERE id = ?', (face_id,)).fetchone()
    return face_identity_token(face_id, path, index, box, model, embedding)


def _refuse_ann_for_bobs_face(conn, path):
    """Two accounts did; a third one did before the face became what it is."""
    bob, = conn.execute('SELECT id FROM faces WHERE face_index = 1').fetchone()
    conn.executemany(
        'INSERT INTO face_review_feedback (owner, face_id, person_id, identity_token, receipt_id) VALUES (?, ?, 1, ?, ?)',
        [('"eva"', bob, _token(conn, bob), 'r1'), ('"max"', bob, _token(conn, bob), 'r2'), ('"tom"', bob, 'x', 'r3')])


def _refused(db):
    """``{face_index: [(owner, person, receipt)]}`` of the suggestions the review does not offer."""
    refused = {}
    with get_connection(db, row_factory=False) as conn:
        for index, face_id, token, *who in conn.execute(
                'SELECT f.face_index, f.id, r.identity_token, r.owner, r.person_id, r.receipt_id '
                'FROM face_review_feedback r JOIN faces f ON f.id = r.face_id ORDER BY r.owner').fetchall():
            if token == _token(conn, face_id):
                refused.setdefault(index, []).append(tuple(who))
    return refused


@pytest.mark.parametrize('file, found, refused', [
    (CROPPED, [(ANN, HERE), (BOB, ELSEWHERE)], {1: REFUSED}),
    (SAME, [(ANN, HERE), (CARL, BOBS_PLACE)], {1: REFUSED}),
    (CROPPED, [(ANN, BOBS_PLACE)], {}),
    (SAME, [(ANN, HERE)], {}),
], ids=['cropped', 'same picture', 'cropped, the other person in its place', 'not found any more'])
@pytest.mark.parametrize('save', SAVES)
def test_refused_suggestions_follow_their_face(scored_db, tmp_path, file, found, refused, save):
    picture, options = file
    _names_after_an_edit(scored_db, tmp_path, picture, found, _refuse_ann_for_bobs_face, save, **options)
    assert _refused(scored_db[0]) == refused


@pytest.mark.parametrize('file, beside, found', [
    (CROPPED, (BOB + 0.5 * CARL, ELSEWHERE), (BOB, BOBS_PLACE)), (SAME, (CARL, BESIDE_BOB), (CARL, BESIDE_BOB)),
], ids=['they look alike', 'they overlap'])
def test_another_face_without_a_person_gets_no_refused_suggestions(scored_db, tmp_path, file, beside, found):
    def change(conn, path):
        _refuse_ann_for_bobs_face(conn, path)
        _save_face(conn, path, *beside, 2)

    picture, options = file
    _names_after_an_edit(scored_db, tmp_path, picture, [(ANN, HERE), found], change, **options)
    assert _refused(scored_db[0]) == {}


def test_a_face_that_gets_a_name_gets_no_refused_suggestions_of_the_face_beside_it(scored_db, tmp_path):
    def change(conn, path):
        _refuse_ann_for_bobs_face(conn, path)
        conn.execute('UPDATE faces SET bbox_x1 = ?, bbox_y1 = ?, bbox_x2 = ?, bbox_y2 = ? WHERE face_index = 0', BESIDE_BOB)

    picture, options = SAME
    assert _names_after_an_edit(scored_db, tmp_path, picture, [(ANN, BOBS_PLACE)], change, **options) == [1]
    assert _refused(scored_db[0]) == {}


@pytest.mark.parametrize('found, refused', [((CARL, BOBS_PLACE), {}), ((BOB, ELSEWHERE), {0: REFUSED})],
                         ids=['another person', 'the same person'])
@pytest.mark.parametrize('late', [False, True], ids=['refused before', 'refused after the check'])
@pytest.mark.parametrize('save', SAVES)
def test_a_photo_without_persons_is_compared_for_its_refused_suggestions(
        scored_db, tmp_path, monkeypatch, found, refused, late, save):
    def change(conn, path):
        conn.execute('DELETE FROM faces WHERE face_index = 0')
        conn.execute('UPDATE persons SET face_count = 0')
        if not late:
            _refuse_ann_for_bobs_face(conn, path)

    def check(conn, *file):
        edited = module.shows_another_picture(conn, *file)
        if late:
            _refuse_ann_for_bobs_face(conn, file[0])
            conn.commit()
        return edited

    for caller in ('processing.scorer', 'faces.processor'):
        monkeypatch.setattr(f'{caller}.shows_another_picture', check)
    _names_after_an_edit(scored_db, tmp_path, CROPPED[0], [found], change, save)
    assert _refused(scored_db[0]) == refused


def test_refused_suggestions_outlast_a_failed_face_pass(scored_db, tmp_path):
    def fail(scorer, res, path):
        _failed_face_pass(scorer, res, path)
        assert _refused(scored_db[0]) == {1: REFUSED}

    _names_after_an_edit(scored_db, tmp_path, _picture(2), [(BOB, HERE), (ANN, ELSEWHERE)],
                         _refuse_ann_for_bobs_face, before_save=fail)
    assert _refused(scored_db[0]) == {0: REFUSED}


def _choose_pictures(conn, path):
    """The faces on the photo for Ann (1, named) and Bob's group (2), although b.jpg has a clearer one of each."""
    other = str(path.with_name('b.jpg'))
    insert_photo(conn, {'path': other, 'filename': 'b.jpg'})
    _save_face(conn, other, ANN, HERE, 2)
    _save_face(conn, other, BOB, ELSEWHERE, 3)
    conn.execute('INSERT INTO persons (id) VALUES (2)')
    conn.execute("UPDATE faces SET person_id = 1 + face_index % 2, confidence = face_index, face_thumbnail = "
                 "CAST(CASE WHEN face_index > 1 THEN 'other' ELSE 'old' END AS BLOB)")
    conn.execute("UPDATE persons SET face_thumbnail = CAST('old' AS BLOB), "
                 "representative_face_id = (SELECT id FROM faces WHERE face_index = persons.id - 1)")


def _pictures(db):
    """``[(photo, face_index, thumbnail)]`` of the persons whose picture is a face of their own."""
    with get_connection(db, row_factory=False) as conn:
        return [(os.path.basename(path), *rest) for path, *rest in conn.execute(
            'SELECT f.photo_path, f.face_index, persons.face_thumbnail FROM persons JOIN faces f '
            'ON f.id = representative_face_id AND f.person_id = persons.id ORDER BY persons.id')]


@pytest.mark.parametrize('file, found, pictures', [
    (CROPPED, [(ANN, HERE), (BOB, ELSEWHERE)], [('a.jpg', 0, b'f'), ('a.jpg', 1, b'f')]),
    (SAME, [(CARL, HERE), (CARL, BOBS_PLACE)], [('a.jpg', 0, b'f'), ('a.jpg', 1, b'f')]),
    (CROPPED, [(CARL, HERE)], [('b.jpg', 2, b'other'), ('b.jpg', 3, b'other')]),
    (SAME, [], [('b.jpg', 2, b'other'), ('b.jpg', 3, b'other')]),
], ids=['cropped', 'same picture', 'cropped, another person', 'nobody found any more'])
@pytest.mark.parametrize('save', SAVES)
def test_the_picture_of_a_person_follows_its_face(scored_db, tmp_path, file, found, pictures, save):
    picture, options = file
    _names_after_an_edit(scored_db, tmp_path, picture, found, _choose_pictures, save, **options)
    assert _pictures(scored_db[0]) == pictures


@pytest.mark.parametrize('found, picture', [
    ((CARL, BOBS_PLACE), ('b.jpg', 3, b'other')), ((BOB, ELSEWHERE), ('a.jpg', 0, b'f')),
], ids=['another person', 'the same person'])
@pytest.mark.parametrize('save', SAVES)
def test_a_photo_without_names_is_compared_for_the_picture_of_its_group(scored_db, tmp_path, found, picture, save):
    def change(conn, path):
        conn.execute('DELETE FROM faces WHERE face_index = 0')
        _choose_pictures(conn, path)

    _names_after_an_edit(scored_db, tmp_path, CROPPED[0], [found], change, save)
    assert _pictures(scored_db[0]) == [picture]


@pytest.mark.parametrize('edited', [False, True])
def test_a_forced_extraction_opens_no_connection_for_a_photo_of_the_stored_size(
        scored_db, tmp_path, monkeypatch, edited):
    asked = []

    def ask(conn, path, *file):
        asked.append(path)
        return False

    db, scorer = scored_db
    path = tmp_path / 'a.jpg'
    _write(path, _picture(1))
    _store(db, path)
    if edited:
        _write(path, _picture(2))
    monkeypatch.setattr('faces.processor.shows_another_picture', ask)
    _forced_extraction(scorer, {'face_details': []}, path)
    assert asked == [str(path)] * edited


def test_a_photo_with_its_stored_size_is_not_compared(scored_db, tmp_path):
    db, _ = scored_db
    path = tmp_path / 'a.jpg'
    _write(path, _picture(1))
    _store(db, path)
    size, seen = path.stat().st_size, []

    def ask(file_size):
        return module.shows_another_picture(conn, str(path), file_size, (1, 1), lambda: seen.append(1) or small)

    small = generate_photo_thumbnail(_picture(2))
    with get_connection(db, row_factory=False) as conn:
        assert not ask(size)
        assert not ask(None)
        assert not seen
        assert ask(size + 1)


@pytest.mark.parametrize('embedding, model', [
    (b'', ARCFACE_MODEL), (np.ones(128, np.float32).tobytes(), SFACE_MODEL),
], ids=['no embedding', 'other face model'])
def test_an_old_face_that_cannot_be_compared_gives_no_name(scored_db, tmp_path, embedding, model):
    def change(conn, path):
        conn.execute('UPDATE faces SET embedding = ?, embedding_model = ? WHERE person_id = 1', (embedding, model))

    assert _names_after_an_edit(scored_db, tmp_path, _picture(2), [(ANN, HERE)], change) == [None]


def test_two_old_faces_of_one_person_do_not_compete(scored_db, tmp_path):
    def change(conn, path):
        _save_face(conn, path, ANN + 0.1 * CARL, ELSEWHERE, 2)
        conn.execute('UPDATE faces SET person_id = 1 WHERE face_index = 2')

    assert _names_after_an_edit(scored_db, tmp_path, _picture(2), [(ANN, HERE)], change) == [1]


def test_a_face_drawn_by_hand_keeps_its_person_and_gives_it_to_no_other(scored_db, tmp_path):
    def drawn(conn):
        return conn.execute('SELECT id, person_id, embedding, bbox_x1, bbox_y1, bbox_x2, bbox_y2 '
                            'FROM faces WHERE is_manual = 1').fetchall()

    before = []

    def change(conn, path):
        conn.execute("INSERT INTO persons (id, name, face_count) VALUES (2, 'Carl', 1)")
        _save_face(conn, path, CARL, ELSEWHERE, -1)
        conn.execute("UPDATE faces SET person_id = 2, is_manual = 1, manual_key = 'k' WHERE face_index = -1")
        before.extend(drawn(conn))

    assert _names_after_an_edit(scored_db, tmp_path, _picture(2), [(CARL, HERE)], change) == [None]
    with get_connection(scored_db[0], row_factory=False) as conn:
        assert drawn(conn) == before
        assert before[0][1] == 2


# --- unreadable, or not finished ---------------------------------------------

def _not_settled(scan, photo, caplog):
    size = _column(scan.db, photo, 'file_size')
    with caplog.at_level(logging.INFO, logger='facet'):
        assert scan(photo.parent).scored == []
    assert '1 files cannot be read, were cut short or changed in the last 10 seconds' in caplog.text
    assert _untouched(scan.db, photo)
    assert _column(scan.db, photo, 'file_size') == size


def test_an_unreadable_file_keeps_everything_and_is_checked_again(scan, photo, caplog):
    photo.write_bytes(photo.read_bytes()[:4000])
    os.utime(photo, (LONG_AGO, LONG_AGO))
    _not_settled(scan, photo, caplog)
    _write(photo, _picture(2))
    assert scan(photo.parent).scored == [str(photo)]


def test_a_black_decode_keeps_everything(scan, photo, caplog):
    """A damaged file can decode without an error, into a black frame."""
    _write(photo, Image.new('RGB', (1200, 900)))
    _not_settled(scan, photo, caplog)


@pytest.mark.parametrize('metadata_only', [True, False])
def test_a_file_changed_a_moment_ago_waits_for_the_next_scan(scan, photo, caplog, metadata_only):
    if metadata_only:
        _write_metadata(photo)
        os.utime(photo)
    else:
        _write(photo, _picture(2), changed=time.time())
    _not_settled(scan, photo, caplog)


def test_a_file_dated_in_the_future_is_checked(scan, photo):
    _write(photo, _picture(2), changed=time.time() + 86400)
    assert _changed(scan.db, photo) == {str(photo)}


def test_a_file_that_goes_away_during_the_check_keeps_everything(scan, photo):
    sizes = {str(photo): photo.stat().st_size + 1}
    photo.unlink()
    assert edited_photos(scan.db, sizes) == set()
    assert _untouched(scan.db, photo)


def test_a_folder_that_is_offline_changes_nothing(scan, photo, tmp_path):
    other = tmp_path / 'other' / 'b.jpg'
    _write(other, _picture(3))
    _store(scan.db, other)
    photo.parent.rename(tmp_path / 'away')
    assert scan(photo.parent, other.parent).scored == []
    assert _untouched(scan.db, photo)


def test_a_failed_score_is_tried_again_by_the_next_scan(scan, photo):
    _write(photo, _picture(2))
    assert _changed(scan.db, photo) == {str(photo)}   # and nothing saved
    assert _changed(scan.db, photo) == {str(photo)}


# --- same or unknown size ----------------------------------------------------

def test_a_photo_of_the_stored_size_is_not_opened(scan, photo, monkeypatch):
    """Also the limit of the rule: another picture of exactly the same size is not noticed."""
    size = photo.stat().st_size
    _write(photo, Image.new('RGB', (64, 64)))
    with photo.open('ab') as stream:
        stream.write(bytes(size - photo.stat().st_size))
    monkeypatch.setattr(module, '_check', None)
    assert scan(photo.parent).scored == []
    assert _untouched(scan.db, photo)


def test_an_unknown_size_is_reported_and_left(scan, photo, caplog):
    with get_connection(scan.db) as conn:
        conn.execute('UPDATE photos SET file_size = NULL')
        conn.commit()
    _write(photo, _picture(2))
    with caplog.at_level(logging.INFO, logger='facet'):
        assert scan(photo.parent).scored == []
    assert '1 photos have no stored file size' in caplog.text
    assert _column(scan.db, photo, 'file_size') == (None,)
    assert _untouched(scan.db, photo)


def test_a_listing_with_an_old_size_changes_nothing(scan, photo):
    assert edited_photos(scan.db, {str(photo): 12}) == set()
    assert _column(scan.db, photo, 'file_size') == (photo.stat().st_size,)
    assert _untouched(scan.db, photo)


def test_a_row_without_a_thumbnail_is_scored_again(scan, photo):
    with get_connection(scan.db) as conn:
        conn.execute('DELETE FROM photo_thumbnails')
        conn.commit()
    _write_metadata(photo)
    assert _changed(scan.db, photo) == {str(photo)}


def test_a_row_that_never_had_a_hash_is_compared_by_its_thumbnail(scan, photo):
    with get_connection(scan.db) as conn:
        conn.execute('UPDATE photos SET phash = NULL')
        conn.commit()
    _write_metadata(photo)
    assert _changed(scan.db, photo) == set()
    _write(photo, _picture(2))
    assert _changed(scan.db, photo) == {str(photo)}


# --- which scans check -------------------------------------------------------

def test_a_dry_run_counts_the_files_and_opens_none(scan, photo, monkeypatch, caplog):
    _write(photo, _picture(2))
    monkeypatch.setattr(module, '_check', None)
    with caplog.at_level(logging.INFO, logger='facet'):
        assert scan(photo.parent, flags=['--dry-run']).scored == []
    assert 'The size of 1 known files changed; a scan checks' in caplog.text
    assert _untouched(scan.db, photo)


def test_a_single_file_is_checked_too(scan, photo):
    _write(photo, _picture(2))
    assert scan(photo).scored == [str(photo)]


def test_a_file_the_watcher_still_waits_for_is_not_checked(scan, photo, tmp_path, monkeypatch):
    _write(photo, _picture(2))
    manifest = tmp_path / 'deferred.json'
    manifest.write_text(f'["{photo.as_posix()}"]', encoding='utf-8')
    monkeypatch.setenv(WATCH_DEFERRED_PATHS_ENV, str(manifest))
    assert scan(photo.parent).scored == []
    assert _untouched(scan.db, photo)


@pytest.mark.parametrize('flags, scored_again', [
    ('--pass tags', False), ('--retry-failed', False),
    ('--force', True), ('--force-since 2999-01-01', True),
])
def test_other_scans_neither_check_nor_ask_for_a_size(scan, photo, monkeypatch, flags, scored_again):
    _write(photo, _picture(2))
    monkeypatch.setattr('processing.multi_pass.run_single_pass', lambda paths, *args: len(paths))
    monkeypatch.setattr(facet, '_listed_size', None)
    assert scan(photo.parent, flags=flags.split()).scored == [str(photo)] * scored_again
    assert _untouched(scan.db, photo) != scored_again


def test_thousands_of_files_are_checked_in_parts_that_stay(scan, tmp_path, monkeypatch, caplog):
    paths = [tmp_path / 'many' / f'{i}.jpg' for i in range(5)]
    for i, path in enumerate(paths):
        _write(path, _picture(i))
        _store(scan.db, path)
        _write_metadata(path)
    check, calls = module._check, []

    def stopped_in_the_third_part(row):
        calls.append(row['path'])
        if len(calls) == 5:
            raise KeyboardInterrupt
        return check(row)

    monkeypatch.setattr(module, 'BATCH_PHOTOS', 2)
    monkeypatch.setattr(module, 'CHECK_WORKERS', 1)
    monkeypatch.setattr(module, '_check', stopped_in_the_third_part)
    with caplog.at_level(logging.INFO, logger='facet'), pytest.raises(KeyboardInterrupt):
        _changed(scan.db, *paths)
    assert 'Checked 4 of 5 files' in caplog.text
    monkeypatch.setattr(module, '_check', check)
    caplog.clear()
    with caplog.at_level(logging.INFO, logger='facet'):
        assert _changed(scan.db, *paths) == set()
    assert 'The size of 1 known files changed' in caplog.text


# --- RAW ---------------------------------------------------------------------

@pytest.fixture
def raw(scan, tmp_path, monkeypatch):
    """A stored RAW file; ``raw.shows`` is what its decode gives."""
    path = tmp_path / 'photos' / 'a.dng'
    _write(tmp_path / 'made.jpg', _picture(1))
    _store(scan.db, tmp_path / 'made.jpg', **DERIVED)
    path.parent.mkdir()
    path.write_bytes(b'x' * 10)
    os.utime(path, (LONG_AGO, LONG_AGO))
    with get_connection(scan.db) as conn:
        conn.execute('UPDATE photos SET path = ?, file_size = 9, image_width = 6000, image_height = 4000', (str(path),))
        conn.commit()
    shows = {'picture': _picture(1)}
    monkeypatch.setattr(module, 'load_display_image', lambda *args, **options: shows['picture'])
    return SimpleNamespace(path=path, shows=shows)


def test_a_raw_rendered_brighter_is_the_same_raw(scan, raw):
    """Its thumbnail may be from an older render; no program changes the picture of a RAW."""
    raw.shows['picture'] = _picture(1).point(lambda v: min(255, int(v * 1.3)))
    assert _changed(scan.db, raw.path) == set()
    assert _column(scan.db, raw.path, 'file_size') == (10,)


def test_a_raw_replaced_by_another_is_scored_again(scan, raw):
    raw.shows['picture'] = _picture(2)
    assert _changed(scan.db, raw.path) == {str(raw.path)}


@pytest.mark.parametrize('seed, scored_again', [(1, False), (2, True)], ids=['same', 'replaced'])
def test_a_raw_replaced_before_a_thumbnail_refresh_is_scored_again(scan, raw, monkeypatch, seed, scored_again):
    new = generate_photo_thumbnail(_picture(seed))
    monkeypatch.setattr(facet, '_display_thumbnail_bytes', lambda *args: new)
    facet.refresh_thumbnails(scan.db, ScoringConfig(validate=False), workers=1)
    with get_connection(scan.db, row_factory=False) as conn:
        assert conn.execute('SELECT thumbnail FROM photo_thumbnails').fetchall() == [(new,)]
    raw.shows['picture'] = _picture(seed)
    assert _changed(scan.db, raw.path) == ({str(raw.path)} if scored_again else set())


@pytest.mark.parametrize('more, scored_again', [(32 * 1024, False), (32 * 1024 + 1, True)],
                         ids=['metadata', 'the rest of a copy'])
def test_a_raw_scored_from_a_cut_copy_is_scored_again(scan, raw, more, scored_again):
    """Its preview was whole already, so only the size tells."""
    raw.path.write_bytes(b'x' * (9 + more))
    os.utime(raw.path, (LONG_AGO, LONG_AGO))
    assert _changed(scan.db, raw.path) == ({str(raw.path)} if scored_again else set())


@pytest.mark.parametrize('less, stored', [(8 * 1024, 1024), (8 * 1024 + 1, 9 * 1024)], ids=['metadata', 'cut short'])
def test_a_raw_cut_short_keeps_the_size_it_was_scored_with(scan, raw, less, stored):
    """That size is what stops a face extraction from reading the cut picture."""
    with get_connection(scan.db) as conn:
        conn.execute('UPDATE photos SET file_size = ?', (9 * 1024,))
        conn.commit()
    raw.path.write_bytes(b'x' * (9 * 1024 - less))
    os.utime(raw.path, (LONG_AGO, LONG_AGO))
    assert _changed(scan.db, raw.path) == set()
    assert _column(scan.db, raw.path, 'file_size') == (stored,)


def test_a_smaller_raw_with_another_picture_is_scored_again(scan, raw):
    with get_connection(scan.db) as conn:
        conn.execute('UPDATE photos SET file_size = ?', (90 * 1024,))
        conn.commit()
    raw.shows['picture'] = _picture(2)
    raw.path.write_bytes(b'x' * 1024)
    os.utime(raw.path, (LONG_AGO, LONG_AGO))
    assert _changed(scan.db, raw.path) == {str(raw.path)}


def test_a_raw_skipped_for_its_jpeg_is_not_checked(scan, raw):
    raw.shows['picture'] = _picture(2)
    jpeg = raw.path.with_suffix('.jpg')
    _write(jpeg, _picture(1))
    _store(scan.db, jpeg)
    assert scan(raw.path.parent).scored == []
    assert _column(scan.db, raw.path, 'file_size') == (9,)
    assert _untouched(scan.db, raw.path)


def test_a_new_sidecar_beside_a_raw_opens_nothing(scan, raw, monkeypatch):
    raw.path.write_bytes(b'x' * 9)
    raw.path.with_suffix('.xmp').write_text('<x/>')
    monkeypatch.setattr(module, '_check', None)
    assert scan(raw.path.parent).scored == []


# --- cost --------------------------------------------------------------------

def test_the_sizes_are_read_from_an_index(scan):
    with get_connection(scan.db, row_factory=False) as conn:
        plan = [row[3] for row in conn.execute(f'EXPLAIN QUERY PLAN {module._SIZES_SQL}')]
    assert plan == ['SCAN photos USING COVERING INDEX idx_file_size']


@pytest.mark.parametrize('patience, per_file, checked', [(0, 0, False), (0, 99, True), (99, 0, True)],
                         ids=['too slow', 'slow, but within the limit', 'not judged yet'])
def test_a_drive_that_answers_too_slowly_is_not_checked(scan, photo, monkeypatch, caplog, patience, per_file, checked):
    other = photo.with_name('b.jpg')
    _write(other, _picture(3))
    _store(scan.db, other)
    _write(photo, _picture(2))
    monkeypatch.setattr(facet, 'SIZE_PATIENCE_SECONDS', patience)
    monkeypatch.setattr(facet, 'SIZE_SECONDS_PER_FILE', per_file)
    assert scan(photo.parent).scored == [str(photo)] * checked
    assert caplog.text.count('the drive answers too slowly') == (not checked)
    assert _untouched(scan.db, photo) != checked


def test_the_listing_gives_the_size_and_leaves_out_what_it_cannot_ask(tmp_path, monkeypatch):
    known, unknown = tmp_path / 'a.jpg', tmp_path / 'b.jpg'
    for path in (known, unknown):
        _write(path, _picture(1))
    ask = facet._listed_size
    with monkeypatch.context() as patch:
        patch.setattr(facet, '_listed_size', lambda entry: None if entry.name == 'b.jpg' else ask(entry))
        files, *_, sizes = facet._gather_scan_files([str(tmp_path)], {}, with_sizes=True)
    assert sorted(map(str, files)) == [str(known), str(unknown)]
    assert sizes == {str(known): known.stat().st_size}

    class Gone:
        def stat(self):
            raise FileNotFoundError

    assert facet._listed_size(Gone()) is None
