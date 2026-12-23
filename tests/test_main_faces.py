"""The photo's eyes-open value: which faces count, how a scan stores it, how old photos get it."""

import sqlite3
from types import SimpleNamespace

import numpy as np
import pytest

from analyzers import face_permissive
from analyzers.face import FaceAnalyzer
from analyzers.main_faces import MAIN_FACE_MIN_HEIGHT, main_faces_eyes_open
from db import init_database
from db.embedding_space import ARCFACE_MODEL, SFACE_MODEL
from db.person_carry_over import forget_face_places
from processing import scorer as scorer_module
from processing.scorer import Facet
from tests.test_burst_diff_write import _main_scan, _plan
from tests.test_post_scan_indexes import MIN_COVERING_SQLITE

# InsightFace's 2d106markup.jpg: corners, upper lid with the lower point below each, pupil.
MARKUP = (((35, 39), ((41, 36), (40, 33), (42, 37)), (34, 38)),
          ((89, 93), ((95, 90), (94, 87), (96, 91)), (88, 92)))
OPEN, HALF, CLOSED = 0.24, 0.14, 0.04      # lid gap over eye width: score 10, 5 and 0


def _landmarks(ear):
    """106 points whose eyes, numbered as in the markup, have the aspect ratio ``ear``."""
    points = np.zeros((106, 2), dtype=np.float32)
    for (corners, lids, pupil), x in zip(MARKUP, (30.0, 70.0)):
        points[corners[0]], points[corners[1]] = (x, 40.0), (x + 20, 40.0)
        for place, (upper, lower) in zip((5, 10, 15), lids):
            points[upper], points[lower] = (x + place, 40.0 - ear * 10), (x + place, 40.0 + ear * 10)
        points[list(pupil)] = (x + 10, 40.0)
    return points


@pytest.mark.parametrize('ear, score', [(OPEN, 10.0), (HALF, 5.0), (0.12, FaceAnalyzer.EYES_CLOSED_MAX), (CLOSED, 0.0)])
def test_the_score_is_the_gap_between_the_lids(ear, score):
    points = _landmarks(ear)
    for _, _, pupil in MARKUP:
        points[list(pupil)] += 7.0         # the pupil says nothing about the lids
    assert FaceAnalyzer.compute_eyes_open_score(points) == pytest.approx(score, abs=0.01)


class TestMainFaces:
    def test_no_face_and_no_score(self):
        assert main_faces_eyes_open([]) is None
        assert main_faces_eyes_open([(100, None)]) is None

    def test_a_small_face_in_the_background_does_not_count(self):
        assert main_faces_eyes_open([(100, 8.0), (100 * MAIN_FACE_MIN_HEIGHT - 1, 1.0)]) == 8.0

    def test_the_worst_main_face_decides(self):
        assert main_faces_eyes_open([(100, 8.0), (100 * MAIN_FACE_MIN_HEIGHT, 1.0), (95, None)]) == 1.0

    def test_a_face_without_a_score_still_sets_the_size(self):
        assert main_faces_eyes_open([(100, None), (20, 1.0)]) is None


def _scan(*faces):
    """``FaceAnalyzer`` on stub detections ``(height, landmarks)``."""
    analyzer = FaceAnalyzer.__new__(FaceAnalyzer)
    found = [SimpleNamespace(det_score=0.99, bbox=np.array([10., 10., 110., 10. + height]),
                             embedding=np.ones(512, dtype=np.float32), landmark_2d_106=points)
             for height, points in faces]
    vars(analyzer).update(
        available=True, min_confidence=0.7, min_face_size=30, thumbnail_size=64, thumbnail_quality=80,
        blink_ear_threshold=0.28, min_faces_for_group=4, enable_blendshapes=False,
        enable_3d_landmarks=False, face_app=SimpleNamespace(get=lambda image: found))
    return analyzer.analyze_faces(np.full((480, 640, 3), 90, dtype=np.uint8))


def test_a_scan_reports_the_value_of_the_main_faces():
    assert _scan((200, _landmarks(OPEN)), (60, _landmarks(CLOSED)))['eyes_open_score'] == pytest.approx(10, abs=.01)
    assert _scan((200, _landmarks(OPEN)), (190, _landmarks(HALF)))['eyes_open_score'] == pytest.approx(5, abs=.01)


@pytest.mark.parametrize('small_height, value', [(60, 9.0), (190, 1.0)])
def test_the_commercial_path_uses_the_same_rule(monkeypatch, small_height, value):
    detections = np.array([[10, 10, 100, h, *[20.0] * 10, 0.9] for h in (200, small_height)], dtype=np.float32)
    monkeypatch.setattr(face_permissive, '_ensure_weights', lambda: ('y.onnx', 's.onnx'))
    monkeypatch.setattr(face_permissive, '_create_detector', lambda *a, **k: SimpleNamespace(
        setInputSize=lambda size: None, detect=lambda image: (len(detections), detections)))
    monkeypatch.setattr(face_permissive, '_create_recognizer', lambda *a, **k: SimpleNamespace(
        alignCrop=lambda image, row: image, feature=lambda aligned: np.ones((1, 128), dtype=np.float32)))
    analyzer = face_permissive.PermissiveFaceAnalyzer()
    scores = iter((9.0, 1.0))
    analyzer._blendshape_scorer = SimpleNamespace(analyze_face_crop=lambda crop: (
        next(scores), 5.0, {'eyeBlinkLeft': 0.1, 'eyeBlinkRight': 0.1}, None))
    analyzer.enable_blendshapes, analyzer.enable_ofiq = True, False
    result = analyzer.analyze_faces(np.full((480, 640, 3), 90, dtype=np.uint8))
    assert (result['face_count'], result['eyes_open_score']) == (2, value)


@pytest.fixture()
def library(tmp_path):
    db = str(tmp_path / 'eyes.db')
    init_database(db)
    facet = Facet.__new__(Facet)
    facet.db_path = db
    facet.config = SimpleNamespace(config={})
    return facet


def _add_photo(facet, path, faces, eyes=None, expression=None):
    """``faces``: ``(height, landmarks, eyes_open_score, model, is_manual)`` each."""
    with sqlite3.connect(facet.db_path) as conn:
        conn.execute("INSERT INTO photos (path, filename, face_count, eyes_open_score, expression_score) "
                     "VALUES (?, ?, ?, ?, ?)", (path, path, len(faces), eyes, expression))
        conn.executemany(
            "INSERT INTO faces (photo_path, face_index, embedding, bbox_x1, bbox_x2, bbox_y1, bbox_y2, "
            "landmark_2d_106, eyes_open_score, embedding_model, is_manual) VALUES (?, ?, x'00', 0, 50, 10, ?, ?, ?, ?, ?)",
            [(path, i, 10 + height, None if points is None else points.tobytes(), score, model, manual)
             for i, (height, points, score, model, manual) in enumerate(faces)])


def _stored(facet, column='eyes_open_score'):
    with sqlite3.connect(facet.db_path) as conn:
        return dict(conn.execute(f"SELECT path, {column} FROM photos"))


class TestRecompute:
    def test_stored_faces_give_the_value_of_a_scan(self, library):
        scan = _scan((200, _landmarks(HALF)), (60, _landmarks(CLOSED)))
        _add_photo(library, 'a.jpg', [
            (face['bbox'][3] - face['bbox'][1], np.frombuffer(face['landmark_2d_106'], dtype=np.float32),
             face['eyes_open_score'], ARCFACE_MODEL, 0) for face in scan['face_details']])
        library.recompute_eyes_expression()
        assert _stored(library) == {'a.jpg': scan['eyes_open_score']}

    def test_the_stored_face_score_goes_before_the_landmarks(self, library):
        """MediaPipe wrote it, and it reads eyes better than the landmarks do."""
        _add_photo(library, 'mediapipe.jpg', [(100, _landmarks(OPEN), 1.5, ARCFACE_MODEL, 0)])
        _add_photo(library, 'none.jpg', [(100, _landmarks(HALF), None, ARCFACE_MODEL, 0)])
        library.recompute_eyes_expression()
        assert _stored(library) == {'mediapipe.jpg': 1.5, 'none.jpg': pytest.approx(5, abs=.01)}

    def test_commercial_faces_get_the_value_and_keep_the_expression(self, library):
        _add_photo(library, 'a.jpg', [(100, None, 3.0, SFACE_MODEL, 0)], expression=6.5)
        library.recompute_eyes_expression()
        assert (_stored(library), _stored(library, 'expression_score')) == ({'a.jpg': 3.0}, {'a.jpg': 6.5})

    def test_landmarks_give_the_expression(self, library):
        _add_photo(library, 'a.jpg', [(100, _landmarks(OPEN), 9.0, ARCFACE_MODEL, 0)], expression=1.0)
        library.recompute_eyes_expression()
        expected = FaceAnalyzer.compute_expression_score(_landmarks(OPEN))
        assert expected != 1.0
        assert _stored(library, 'expression_score') == {'a.jpg': pytest.approx(expected)}

    def test_a_face_drawn_by_hand_does_not_count(self, library):
        _add_photo(library, 'a.jpg', [(100, None, 9.0, SFACE_MODEL, 0), (400, None, None, SFACE_MODEL, 1)])
        library.recompute_eyes_expression()
        assert _stored(library) == {'a.jpg': 9.0}

    def test_a_photo_without_a_detected_face_has_no_value(self, library):
        """Its only face was ignored in the viewer, or somebody drew one by hand."""
        _add_photo(library, 'ignored.jpg', [], eyes=9.0, expression=6.0)
        _add_photo(library, 'drawn.jpg', [(100, None, None, SFACE_MODEL, 1)], eyes=9.0, expression=6.0)
        assert library.recompute_eyes_expression() == 2
        for column in ('eyes_open_score', 'expression_score'):
            assert _stored(library, column) == {'ignored.jpg': None, 'drawn.jpg': None}

    def test_faces_of_an_older_picture_do_not_count(self, library):
        """The scan of an edited photo failed to find its faces: it drops the old boxes."""
        _add_photo(library, 'a.jpg', [(100, _landmarks(CLOSED), 9.0, ARCFACE_MODEL, 0)])
        with sqlite3.connect(library.db_path) as conn:
            forget_face_places(conn, ['a.jpg'])
        assert library.recompute_eyes_expression() == 0
        library.recompute_blink_detection()
        assert (_stored(library), _stored(library, 'is_blink')) == ({'a.jpg': None}, {'a.jpg': None})

    def test_only_changed_photos_are_written(self, library, monkeypatch):
        monkeypatch.setattr(scorer_module, '_EYES_COMMIT_BATCH', 2)
        for i in range(5):
            _add_photo(library, f'new{i}.jpg', [(100, None, 1.0, SFACE_MODEL, 0)])
        _add_photo(library, 'same.jpg', [(100, None, 9.0, SFACE_MODEL, 0)], eyes=9.0)
        _add_photo(library, 'no-face.jpg', [])
        with sqlite3.connect(library.db_path) as conn:
            conn.execute("CREATE TABLE written (path)")
            conn.execute("CREATE TRIGGER note AFTER UPDATE ON photos BEGIN INSERT INTO written VALUES (new.path); END")
        assert library.recompute_eyes_expression() == 5
        with sqlite3.connect(library.db_path) as conn:
            assert sorted(path for path, in conn.execute("SELECT path FROM written")) == [f'new{i}.jpg' for i in range(5)]
        assert library.recompute_eyes_expression() == 0

    @pytest.mark.skipif(sqlite3.sqlite_version_info < MIN_COVERING_SQLITE, reason="older planner")
    def test_the_library_wide_read_stays_in_an_index(self, library):
        """A full table read would also read every photo's embeddings."""
        scan = _main_scan(_plan(library.db_path, scorer_module.EYES_EXPRESSION_ROWS_SQL))
        assert len(scan) == 1 and 'COVERING INDEX' in scan[0], scan
