"""The second search for a photo without a face, and the share of the frame a face covers."""

import sys
import types
from types import SimpleNamespace

import numpy as np
import pytest

from analyzers import face, face_permissive
from analyzers.close_up import CLOSE_UP_CANVAS, CLOSE_UP_CANVAS_CUDA, close_up_canvas
from analyzers.face import FaceAnalyzer
from analyzers.main_faces import area_in_frame, face_frame_ratio
from api.db_helpers import normalized_face_box
from db import get_connection, init_database
from tests._insightface_fake import install_fake_insightface

FRAME_W, FRAME_H = 3000, 2000
# A face that fills the frame, past its upper and lower edge.
CLOSE_UP = (900, -200, 2100, 2200)
EYES = ((1200, 700), (1800, 700))


class _Face(dict):
    """InsightFace's ``Face``: a dict whose missing keys read as None."""

    def __getattr__(self, name):
        return self.get(name)


def _photo():
    """A frame whose only bright patch is the visible part of ``CLOSE_UP``."""
    photo = np.zeros((FRAME_H, FRAME_W, 3), dtype=np.uint8)
    photo[:, CLOSE_UP[0]:CLOSE_UP[2]] = 200
    return photo


def _in_canvas(canvas, points):
    """Points of the photo on ``canvas``, found from where the bright patch lies on it."""
    columns, rows = np.flatnonzero(canvas.max(axis=(0, 2)) > 100), np.flatnonzero(canvas.max(axis=(1, 2)) > 100)
    scale = (columns[-1] + 1 - columns[0]) / (CLOSE_UP[2] - CLOSE_UP[0])
    origin = np.array([columns[0] - CLOSE_UP[0] * scale, rows[0]])
    return np.asarray(points, dtype=np.float32) * scale + origin


class _Detector:
    """Finds ``box`` in a second search, with ``score``; any search is noted."""

    def __init__(self, score, box):
        self.input_size, self.score, self.box, self.searches = (640, 640), score, box, []

    def detect(self, image, input_size=None, max_num=0, metric='default'):
        self.searches.append((image.shape[:2], input_size, self.input_size))
        box = _in_canvas(image, np.reshape(self.box, (2, 2))).reshape(4)
        points = _in_canvas(image, [*EYES, (1500, 1000), (1300, 1500), (1700, 1500)])
        return np.array([[*box, self.score]], dtype=np.float32), points[None].astype(np.float32)


def _analyzer(monkeypatch, first=(), score=0.9, side=CLOSE_UP_CANVAS, box=CLOSE_UP):
    common = types.ModuleType('insightface.app.common')
    common.Face = _Face
    monkeypatch.setitem(sys.modules, 'insightface', types.ModuleType('insightface'))
    monkeypatch.setitem(sys.modules, 'insightface.app', types.ModuleType('insightface.app'))
    monkeypatch.setitem(sys.modules, 'insightface.app.common', common)
    detector = _Detector(score, box)

    def recognise(image, face):
        assert image.shape == (FRAME_H, FRAME_W, 3)
        face['embedding'] = np.array([face['kps'][0][0], *face['bbox']], dtype=np.float32)

    analyzer = FaceAnalyzer.__new__(FaceAnalyzer)
    vars(analyzer).update(
        available=True, min_confidence=0.65, min_face_size=20, thumbnail_size=64, thumbnail_quality=80,
        blink_ear_threshold=0.28, min_faces_for_group=4, enable_blendshapes=False, enable_3d_landmarks=False,
        _close_up_side=side, face_app=SimpleNamespace(
            get=lambda image: list(first), det_model=detector,
            models={'detection': detector, 'recognition': SimpleNamespace(get=recognise)}))
    return analyzer, detector


def _found(box, score):
    return _Face(bbox=np.array(box, dtype=np.float32), det_score=score, embedding=np.ones(512, dtype=np.float32))


class TestInsightFace:
    @pytest.mark.parametrize('side', [CLOSE_UP_CANVAS, CLOSE_UP_CANVAS_CUDA])
    def test_a_photo_without_a_face_is_searched_again_as_a_small_picture(self, monkeypatch, side):
        analyzer, detector = _analyzer(monkeypatch, side=side)
        result = analyzer.analyze_faces(_photo())
        (shape, input_size, own_size), = detector.searches
        assert (shape, input_size) == ((side, side), (side, side))
        assert own_size == detector.input_size == (640, 640)        # other threads search with it meanwhile
        assert (result['face_count'], result['max_face_confidence']) == (1, pytest.approx(0.9))
        detail, = result['face_details']
        assert detail['bbox'] == pytest.approx(CLOSE_UP, abs=20)    # a pixel of the small picture is 19 wide
        # Recognition looks at the full photo, with the points brought back to it.
        assert np.frombuffer(detail['embedding'], dtype=np.float32)[0] == pytest.approx(EYES[0][0], abs=20)

    def test_a_photo_with_a_face_is_searched_once(self, monkeypatch):
        analyzer, detector = _analyzer(monkeypatch, first=[_found((100, 100, 200, 220), 0.8)])
        result = analyzer.analyze_faces(_photo())
        assert (result['face_count'], detector.searches) == (1, [])

    @pytest.mark.parametrize('box, confidence', [((100, 100, 200, 220), 0.6), ((100, 100, 115, 220), 0.8)])
    def test_the_same_limits_apply_and_the_first_confidence_stays(self, monkeypatch, box, confidence):
        analyzer, detector = _analyzer(monkeypatch, first=[_found(box, confidence)], score=0.64)
        result = analyzer.analyze_faces(_photo())
        assert (result['face_count'], len(detector.searches)) == (0, 1)
        assert result['max_face_confidence'] == pytest.approx(confidence)

    def test_the_stored_box_reaches_no_further_past_the_frame_than_the_viewer_accepts(self, monkeypatch):
        far = (-900, -800, 3900, 2900)
        analyzer, _ = _analyzer(monkeypatch, box=far)
        result = analyzer.analyze_faces(_photo())
        detail, = result['face_details']
        assert detail['bbox'] == [-750, -500, 3750, 2500]
        assert normalized_face_box(*detail['bbox'], FRAME_W, FRAME_H) is not None
        # Recognition sees the box as it was found.
        assert np.frombuffer(detail['embedding'], dtype=np.float32)[1:] == pytest.approx(far, abs=20)

    @pytest.mark.parametrize('eyes', [((-600, 700), (-100, 700)), ((1000, -100), (1500, -100))], ids=['left', 'top'])
    def test_eyes_outside_the_frame_have_no_sharpness(self, monkeypatch, eyes):
        points = np.random.default_rng(1).uniform(300, 900, (106, 2))
        points[[38, 92]] = eyes
        found = _found(CLOSE_UP, 0.9)
        found['landmark_2d_106'] = points
        analyzer, _ = _analyzer(monkeypatch, first=[found])
        noise = np.random.default_rng(1).integers(0, 256, _photo().shape, dtype=np.uint8)
        assert analyzer.analyze_faces(noise)['raw_eye_sharpness'] == 0

    @pytest.mark.parametrize('device, running_on, side', [
        ('cpu', 'CPU', CLOSE_UP_CANVAS), ('mps', 'CPU', CLOSE_UP_CANVAS),
        ('cuda', 'CUDA', CLOSE_UP_CANVAS_CUDA), ('cuda', 'CPU', CLOSE_UP_CANVAS)])
    def test_a_graphics_card_only_sees_one_input_size(self, monkeypatch, device, running_on, side):
        prepared = []
        session = SimpleNamespace(get_providers=lambda: [f'{running_on}ExecutionProvider'])

        class FaceAnalysis:
            def __init__(self, allowed_modules, **kwargs):
                self.models = {task: SimpleNamespace(session=session) for task in allowed_modules}
                self.det_model = self.models['detection']

            def prepare(self, ctx_id, det_size):
                prepared.append(det_size)

        from utils import device as device_module
        monkeypatch.setattr(device_module, 'preload_cuda_runtime_libraries', lambda: [])
        monkeypatch.setattr(face, '_cpu_session_warned', True)
        install_fake_insightface(monkeypatch, FaceAnalysis)
        analyzer = FaceAnalyzer(device)
        assert analyzer._close_up_side == side
        assert running_on == 'CPU' or prepared == [(side, side)]


class TestCommercialMode:
    def _analyzer(self, monkeypatch, score):
        seen = []

        def detect(image):
            seen.append(image.shape[:2])
            if len(seen) == 1:
                return 0, None
            (x1, y1), (x2, y2) = _in_canvas(image, np.reshape(CLOSE_UP, (2, 2)))
            points = _in_canvas(image, [*EYES, (1500, 1000), (1300, 1500), (1700, 1500)]).ravel()
            return 1, np.array([[x1, y1, x2 - x1, y2 - y1, *points, score]], dtype=np.float32)

        rows = []
        monkeypatch.setattr(face_permissive, '_ensure_weights', lambda: ('y.onnx', 's.onnx'))
        monkeypatch.setattr(face_permissive, '_create_detector', lambda *a, **k: SimpleNamespace(
            setInputSize=lambda size: None, detect=detect))
        monkeypatch.setattr(face_permissive, '_create_recognizer', lambda *a, **k: SimpleNamespace(
            alignCrop=lambda image, row: rows.append(row) or image,
            feature=lambda aligned: np.ones((1, 128), dtype=np.float32)))
        return face_permissive.PermissiveFaceAnalyzer(enable_blendshapes=False, enable_ofiq=False), seen, rows

    def test_yunet_searches_again_too(self, monkeypatch):
        analyzer, seen, rows = self._analyzer(monkeypatch, 0.9)
        result = analyzer.analyze_faces(_photo())
        assert seen[1:] == [(CLOSE_UP_CANVAS, CLOSE_UP_CANVAS)]
        assert (result['face_count'], result['max_face_confidence']) == (1, pytest.approx(0.9))
        x1, y1, width, height = rows[0][:4]
        assert (x1, y1, x1 + width, y1 + height) == pytest.approx(CLOSE_UP, abs=20)
        assert rows[0][4:8] == pytest.approx(np.ravel(EYES), abs=20)

    def test_the_limit_of_yunet_applies(self, monkeypatch):
        analyzer, seen, _ = self._analyzer(monkeypatch, 0.69)
        result = analyzer.analyze_faces(_photo())
        assert (result['face_count'], result['max_face_confidence'], len(seen)) == (0, 0, 2)


class TestCanvas:
    @pytest.mark.parametrize('w, h', [(6000, 4000), (4000, 6000), (500, 300), (90, 60), (30000, 90)])
    def test_the_whole_photo_lies_in_the_middle_of_a_black_square(self, w, h):
        canvas, offset, scale = close_up_canvas(np.full((h, w, 3), 255, dtype=np.uint8))
        assert canvas.shape == (CLOSE_UP_CANVAS, CLOSE_UP_CANVAS, 3)
        columns, rows = np.flatnonzero(canvas.any(axis=(0, 2))), np.flatnonzero(canvas.any(axis=(1, 2)))
        assert max(len(columns), len(rows)) == 160
        for used in (columns, rows):
            assert abs(used[0] - (CLOSE_UP_CANVAS - 1 - used[-1])) <= 1
        corners = (np.array([[columns[0], rows[0]], [columns[-1] + 1, rows[-1] + 1]]) - offset) * scale
        assert corners.ravel() == pytest.approx([0, 0, w, h], abs=0.01)


class TestFrameShare:
    def test_the_part_of_a_box_outside_the_frame_does_not_count(self, monkeypatch):
        analyzer, _ = _analyzer(monkeypatch, first=[_found((-500, -400, 3500, 2600), 0.9)])
        result = analyzer.analyze_faces(_photo())
        assert face_frame_ratio(result, FRAME_W, FRAME_H) == 1
        assert result['face_details'][0]['bbox'] == [-500, -400, 3500, 2600]

    def test_two_large_faces_that_overlap_can_be_saved(self, monkeypatch, tmp_path):
        from processing.silhouette_backfill import classify_geometry
        boxes = [(-20, -100, 1700, 2100), (1400, -100, 3050, 2100)]
        analyzer, _ = _analyzer(monkeypatch, first=[_found(box, 0.9) for box in boxes])
        result = analyzer.analyze_faces(_photo())
        assert result['face_area'] > FRAME_W * FRAME_H
        share = face_frame_ratio(result, FRAME_W, FRAME_H)
        db = str(tmp_path / 'faces.db')
        init_database(db)
        with get_connection(db) as conn:
            conn.execute("INSERT INTO photos (path, filename, face_ratio) VALUES ('/a.jpg', 'a.jpg', ?)", (share,))
            assert conn.execute('SELECT face_ratio FROM photos').fetchone()[0] == 1
        # The backfill compares the boxes with a share limited in the same way.
        photo = {'image_width': FRAME_W, 'image_height': FRAME_H, 'face_count': 2, 'face_ratio': share}
        assert classify_geometry(photo, [dict(zip(('x1', 'y1', 'x2', 'y2'), box)) for box in boxes]) == ('exact', None)

    def test_area_in_frame(self):
        assert area_in_frame((10, 20, 40, 60), 100, 100) == 30 * 40
        assert area_in_frame((-10, 20, 40, 160), 100, 100) == 40 * 80
        assert area_in_frame((120, 20, 140, 60), 100, 100) == 0


@pytest.mark.parametrize('counted', ['inside the frame', 'whole box'])
def test_the_silhouette_backfill_knows_a_box_past_the_frame(counted):
    from processing.silhouette_backfill import classify_geometry
    x1, y1, x2, y2 = CLOSE_UP
    area = area_in_frame(CLOSE_UP, FRAME_W, FRAME_H) if counted == 'inside the frame' else (x2 - x1) * (y2 - y1)
    photo = {'image_width': FRAME_W, 'image_height': FRAME_H, 'face_count': 1,
             'face_ratio': area / (FRAME_W * FRAME_H)}
    assert classify_geometry(photo, [{'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2}]) == ('exact', None)


def test_the_silhouette_backfill_does_not_take_a_box_of_a_larger_picture_for_one_past_the_frame():
    from processing.silhouette_backfill import classify_geometry
    box = (440, 100, 890, 400)                  # measured on 960 x 720
    share = 450 * 300 / (960 * 720)
    assert area_in_frame(box, 640, 480) / (640 * 480) == pytest.approx(share)
    photo = {'image_width': 640, 'image_height': 480, 'face_count': 1, 'face_ratio': share}
    assert classify_geometry(photo, [dict(zip(('x1', 'y1', 'x2', 'y2'), box))]) == ('scaled', pytest.approx(960))
