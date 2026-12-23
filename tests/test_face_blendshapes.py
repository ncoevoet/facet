"""Tests for the appearance-based MediaPipe blendshape face scores (phase 2).

The core cases never import mediapipe: the blendshape->score mapping is pure
math, and the scorer / FaceAnalyzer wiring is exercised through fakes at the
mediapipe boundary. A final smoke test uses the real package but skips cleanly
when mediapipe or the model bundle is absent.
"""

import os
import sys
import types
from importlib.metadata import PackageNotFoundError

import numpy as np
import pytest

from analyzers.face import FaceAnalyzer
from analyzers import face_blendshapes
from analyzers.face_blendshapes import (
    BlendshapeScorer,
    MODEL_PATH,
    _landmarker_options,
    blendshapes_to_scores,
    crop_face_region,
    get_blendshape_scorer,
    probe_runtime,
)

ALL_ZERO = {
    'eyeBlinkLeft': 0.0, 'eyeBlinkRight': 0.0,
    'mouthSmileLeft': 0.0, 'mouthSmileRight': 0.0,
    'mouthFrownLeft': 0.0, 'mouthFrownRight': 0.0,
}


def bs(**overrides):
    d = dict(ALL_ZERO)
    d.update(overrides)
    return d


class TestBlendshapesToScores:
    def test_open_eyes_broad_smile(self):
        eyes, smile = blendshapes_to_scores(
            bs(eyeBlinkLeft=0.05, eyeBlinkRight=0.05, mouthSmileLeft=0.95, mouthSmileRight=0.95))
        assert eyes == pytest.approx(9.5)
        assert smile == pytest.approx(9.75)

    def test_closed_eyes_score_below_threshold(self):
        eyes, _ = blendshapes_to_scores(bs(eyeBlinkLeft=0.9, eyeBlinkRight=0.95))
        assert eyes < FaceAnalyzer.EYES_CLOSED_MAX

    def test_blink_of_point_six_lands_at_closed_threshold(self):
        eyes, _ = blendshapes_to_scores(bs(eyeBlinkLeft=0.6, eyeBlinkRight=0.2))
        assert eyes == pytest.approx(FaceAnalyzer.EYES_CLOSED_MAX)

    def test_neutral_mouth_scores_five(self):
        _, smile = blendshapes_to_scores(bs(eyeBlinkLeft=0.1, eyeBlinkRight=0.1))
        assert smile == pytest.approx(5.0)

    def test_frown_scores_below_neutral(self):
        _, smile = blendshapes_to_scores(bs(mouthFrownLeft=0.8, mouthFrownRight=0.8))
        assert smile == pytest.approx(1.0)

    def test_ordering_smile_gt_neutral_gt_frown(self):
        _, smile = blendshapes_to_scores(bs(mouthSmileLeft=0.7, mouthSmileRight=0.7))
        _, neutral = blendshapes_to_scores(bs())
        _, frown = blendshapes_to_scores(bs(mouthFrownLeft=0.7, mouthFrownRight=0.7))
        assert smile > neutral > frown

    def test_scores_clamped_to_zero_ten(self):
        eyes, smile = blendshapes_to_scores(
            bs(mouthSmileLeft=1.0, mouthSmileRight=1.0, mouthFrownLeft=0.0, mouthFrownRight=0.0))
        assert 0.0 <= eyes <= 10.0
        assert 0.0 <= smile <= 10.0

    def test_uses_stronger_eye_blink(self):
        one_eye = blendshapes_to_scores(bs(eyeBlinkLeft=0.8, eyeBlinkRight=0.0))
        assert one_eye[0] == pytest.approx(2.0)


class TestCropFaceRegion:
    def test_pads_around_bbox(self):
        img = np.zeros((100, 100, 3), dtype=np.uint8)
        crop = crop_face_region(img, [40, 40, 60, 60], padding=0.5)
        assert crop.shape[0] == 40 and crop.shape[1] == 40

    def test_clamps_to_image_bounds(self):
        img = np.zeros((50, 50, 3), dtype=np.uint8)
        crop = crop_face_region(img, [0, 0, 10, 10], padding=1.0)
        assert crop.shape[0] <= 50 and crop.shape[1] <= 50

    def test_degenerate_bbox_returns_none(self):
        img = np.zeros((50, 50, 3), dtype=np.uint8)
        assert crop_face_region(img, [30, 30, 30, 30], padding=0.0) is None


class _FakeCategory:
    def __init__(self, name, score):
        self.category_name = name
        self.score = score


class _FakeResult:
    def __init__(self, blendshapes):
        self.face_blendshapes = blendshapes


class _FakeLandmarker:
    def __init__(self, result):
        self._result = result
        self.calls = 0

    def detect(self, image):
        self.calls += 1
        return self._result


class _FakeImageFormat:
    SRGB = 'srgb'


class _FakeMp:
    ImageFormat = _FakeImageFormat

    @staticmethod
    def Image(image_format=None, data=None):
        return object()


def _loaded_scorer(blendshapes):
    scorer = BlendshapeScorer(min_crop_size=1)
    scorer._mp = _FakeMp
    scorer._landmarker = _FakeLandmarker(_FakeResult(blendshapes))
    return scorer


class TestScoreFaceCropFakeBoundary:
    def test_maps_detected_blendshapes(self):
        cats = [_FakeCategory(name, score) for name, score in
                bs(eyeBlinkLeft=0.05, eyeBlinkRight=0.05,
                   mouthSmileLeft=0.9, mouthSmileRight=0.9).items()]
        scorer = _loaded_scorer([cats])
        eyes, smile = scorer.score_face_crop(np.zeros((10, 10, 3), dtype=np.uint8))
        assert eyes == pytest.approx(9.5)
        assert smile > 8.0

    def test_no_face_detected_returns_none(self):
        scorer = _loaded_scorer([])
        assert scorer.score_face_crop(np.zeros((10, 10, 3), dtype=np.uint8)) is None

    def test_none_crop_returns_none(self):
        assert _loaded_scorer([]).score_face_crop(None) is None

    def test_too_small_crop_skips_detection(self):
        scorer = _loaded_scorer([])
        scorer.min_crop_size = 192
        assert scorer.score_face_crop(np.zeros((100, 100, 3), dtype=np.uint8)) is None
        assert scorer._landmarker.calls == 0


class TestScoreFaceCropFallback:
    def test_load_failure_returns_none(self):
        """MediaPipe absent (load failed) -> None so the caller keeps geometry."""
        scorer = BlendshapeScorer(min_crop_size=1)
        scorer._load_failed = True
        assert scorer.score_face_crop(np.zeros((10, 10, 3), dtype=np.uint8)) is None


class TestMissingMediaPipe:
    def test_an_absent_package_is_noted_without_a_shell_command(self, monkeypatch, caplog):
        # None in sys.modules makes `import mediapipe` raise ImportError, as on an install without it.
        monkeypatch.setitem(sys.modules, 'mediapipe', None)
        scorer = BlendshapeScorer(min_crop_size=1)
        with caplog.at_level('INFO', logger='facet.face_blendshapes'):
            assert scorer._ensure_loaded() is False
        notes = [r for r in caplog.records if 'MediaPipe' in r.getMessage()]
        assert [r.levelname for r in notes] == ['INFO']
        assert 'pip' not in notes[0].getMessage()
        caplog.clear()
        with caplog.at_level('INFO', logger='facet.face_blendshapes'):
            assert scorer._ensure_loaded() is False
        # Decided once: the second call neither re-imports nor logs again.
        assert scorer._load_failed is True
        assert not [r for r in caplog.records if 'MediaPipe' in r.getMessage()]

    def test_a_missing_dependency_of_an_installed_mediapipe_still_warns(self, monkeypatch, caplog):
        import builtins
        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == 'mediapipe':
                raise ModuleNotFoundError("No module named 'absl'", name='absl')
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, '__import__', fake_import)
        scorer = BlendshapeScorer(min_crop_size=1)
        with caplog.at_level('INFO', logger='facet.face_blendshapes'):
            assert scorer._ensure_loaded() is False
        notes = [r for r in caplog.records if 'MediaPipe' in r.getMessage()]
        assert [r.levelname for r in notes] == ['WARNING']
        assert 'absl' in notes[0].getMessage()


class TestEnsureModelFile:
    def test_failed_download_does_not_leave_partial_file(self, tmp_path, monkeypatch):
        model_path = str(tmp_path / "face_landmarker.task")
        scorer = BlendshapeScorer(model_path=model_path)

        def fake_urlopen(url, timeout=None):
            raise ConnectionError("simulated network drop")

        monkeypatch.setattr("models.weights.urllib.request.urlopen", fake_urlopen)

        with pytest.raises(ConnectionError):
            scorer._ensure_model_file()

        assert not os.path.exists(model_path)

    def test_undersized_download_does_not_leave_file(self, tmp_path, monkeypatch):
        model_path = str(tmp_path / "face_landmarker.task")
        scorer = BlendshapeScorer(model_path=model_path)

        import io

        class _Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        monkeypatch.setattr("models.weights.urllib.request.urlopen",
                            lambda url, timeout=None: _Resp(bytes(10)))

        with pytest.raises(ValueError):  # SHA-256 mismatch is refused
            scorer._ensure_model_file()

        assert not os.path.exists(model_path)


class _FixedScorer:
    def __init__(self, result):
        self.result = result

    def score_face_crop(self, crop):
        return self.result


def _bare_analyzer(**attrs):
    analyzer = FaceAnalyzer.__new__(FaceAnalyzer)
    analyzer.enable_blendshapes = False
    analyzer.blendshape_min_crop = 1
    analyzer._blendshape_scorer = None
    for key, value in attrs.items():
        setattr(analyzer, key, value)
    return analyzer


class TestFaceAnalyzerBlendshapeWiring:
    def test_disabled_returns_none(self):
        analyzer = _bare_analyzer(enable_blendshapes=False)
        img = np.zeros((50, 50, 3), dtype=np.uint8)
        assert analyzer._blendshape_face_scores(img, [10, 10, 40, 40]) is None

    def test_enabled_returns_appearance_scores(self):
        analyzer = _bare_analyzer(
            enable_blendshapes=True, _blendshape_scorer=_FixedScorer((7.0, 8.0)))
        img = np.zeros((50, 50, 3), dtype=np.uint8)
        assert analyzer._blendshape_face_scores(img, [10, 10, 40, 40]) == (7.0, 8.0)

    def test_enabled_but_no_face_returns_none(self):
        analyzer = _bare_analyzer(
            enable_blendshapes=True, _blendshape_scorer=_FixedScorer(None))
        img = np.zeros((50, 50, 3), dtype=np.uint8)
        assert analyzer._blendshape_face_scores(img, [10, 10, 40, 40]) is None


class TestRealMediapipeSmoke:
    def test_real_scorer_load_and_detect(self):
        pytest.importorskip("mediapipe", exc_type=ImportError)
        if not os.path.exists(MODEL_PATH):
            pytest.skip("face_landmarker.task model bundle not present")
        scorer = get_blendshape_scorer()
        rng = np.random.default_rng(0)
        noise = rng.integers(0, 256, size=(256, 256, 3), dtype=np.uint8)
        result = scorer.score_face_crop(noise)
        assert result is None or (
            0.0 <= result[0] <= 10.0 and 0.0 <= result[1] <= 10.0)


class _ProbeStubs:
    """Fake ``mediapipe`` modules for ``probe_runtime`` plus a download tripwire."""

    def __init__(self, monkeypatch, tmp_path, *, bundle=True, create_error=None, native_error=None):
        self.closed = 0
        self.native_calls = 0
        outer = self

        class _Landmarker:
            def close(self):
                outer.closed += 1

        class _Vision:
            class RunningMode:
                IMAGE = 'image'

            class FaceLandmarkerOptions:
                def __init__(self, **kwargs):
                    self.kwargs = kwargs

            class FaceLandmarker:
                @staticmethod
                def create_from_options(options):
                    if create_error is not None:
                        raise create_error
                    return _Landmarker()

        class _BaseOptions:
            def __init__(self, model_asset_path):
                self.model_asset_path = model_asset_path

        class _Bindings:
            @staticmethod
            def load_raw_library(*args, **kwargs):
                outer.native_calls += 1
                if native_error is not None:
                    raise native_error

        def _mod(name, **attrs):
            mod = types.ModuleType(name)
            for key, value in attrs.items():
                setattr(mod, key, value)
            return mod

        mp = _mod('mediapipe')
        tasks = _mod('mediapipe.tasks')
        python = _mod('mediapipe.tasks.python', vision=_Vision)
        core = _mod('mediapipe.tasks.python.core', mediapipe_c_bindings=_Bindings)
        base_options = _mod('mediapipe.tasks.python.core.base_options', BaseOptions=_BaseOptions)
        mp.tasks, tasks.python = tasks, python
        python.core, core.base_options = core, base_options
        for mod in (mp, tasks, python, core, base_options):
            monkeypatch.setitem(sys.modules, mod.__name__, mod)
        monkeypatch.setitem(sys.modules, 'mediapipe.tasks.python.core.mediapipe_c_bindings', _Bindings)
        monkeypatch.setitem(sys.modules, 'mediapipe.tasks.python.vision', _Vision)

        def _no_download(*args, **kwargs):
            raise AssertionError("probe_runtime must never download")

        monkeypatch.setattr('analyzers.face_blendshapes.download_weights', _no_download)
        self.model_path = str(tmp_path / 'face_landmarker.task')
        if bundle:
            open(self.model_path, 'wb').close()


class TestLandmarkerOptions:
    def test_the_shared_options_are_single_face_image_mode_with_blendshapes(self, monkeypatch, tmp_path):
        stubs = _ProbeStubs(monkeypatch, tmp_path)
        vision = sys.modules['mediapipe.tasks.python.vision']
        base_options_cls = sys.modules['mediapipe.tasks.python.core.base_options'].BaseOptions
        options = _landmarker_options(vision, base_options_cls, stubs.model_path)
        assert options.kwargs['base_options'].model_asset_path == stubs.model_path
        assert options.kwargs['running_mode'] == vision.RunningMode.IMAGE
        assert options.kwargs['num_faces'] == 1
        assert options.kwargs['output_face_blendshapes'] is True
        assert options.kwargs['output_facial_transformation_matrixes'] is True
        assert set(options.kwargs) == {
            'base_options', 'running_mode', 'num_faces', 'output_face_blendshapes',
            'output_facial_transformation_matrixes'}


class TestProbeRuntime:
    def test_an_absent_package_is_missing(self, monkeypatch, tmp_path):
        monkeypatch.setitem(sys.modules, 'mediapipe', None)
        with pytest.raises(ModuleNotFoundError) as info:
            import mediapipe  # noqa: F401
        assert info.value.name == 'mediapipe'
        monkeypatch.setattr('analyzers.face_blendshapes.download_weights',
                            lambda *a, **k: pytest.fail("probe_runtime must never download"))
        status, detail = probe_runtime(str(tmp_path / 'face_landmarker.task'))
        assert status == 'missing'
        assert detail

    def test_an_import_that_fails_on_a_missing_dependency_is_an_error_not_missing(self, monkeypatch, tmp_path):
        """``import mediapipe`` itself raising ``ModuleNotFoundError(name='absl')`` is a broken install."""
        import builtins
        real_import = builtins.__import__

        def _import(name, *args, **kwargs):
            if name == 'mediapipe':
                raise ModuleNotFoundError("No module named 'absl'", name='absl')
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, '__import__', _import)
        status, detail = probe_runtime(str(tmp_path / 'face_landmarker.task'))
        assert status == 'error'
        assert 'absl' in detail

    @pytest.mark.parametrize("error", [
        ImportError('libGLESv2.so.2: cannot open shared object file'),
        OSError('libEGL.so.1: cannot open shared object file')])
    def test_an_import_that_fails_with_a_loader_error_is_an_error_carrying_its_message(
            self, monkeypatch, tmp_path, error):
        """``import mediapipe`` raising a plain ImportError/OSError takes the generic ``except Exception`` arm."""
        import builtins
        real_import = builtins.__import__

        def _import(name, *args, **kwargs):
            if name == 'mediapipe':
                raise error
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, '__import__', _import)
        status, detail = probe_runtime(str(tmp_path / 'face_landmarker.task'))
        assert status == 'error'
        assert str(error) in detail

    def test_a_native_load_failure_is_an_error_carrying_the_loader_message(self, monkeypatch, tmp_path):
        stubs = _ProbeStubs(monkeypatch, tmp_path, bundle=False,
                            native_error=OSError('libGLESv2.so.2: cannot open shared object file'))
        status, detail = probe_runtime(stubs.model_path)
        assert status == 'error'
        assert 'libGLESv2.so.2' in detail

    def test_a_landmarker_failure_with_the_bundle_present_is_an_error(self, monkeypatch, tmp_path):
        stubs = _ProbeStubs(monkeypatch, tmp_path,
                            create_error=OSError('libEGL.so.1: cannot open shared object file'))
        status, detail = probe_runtime(stubs.model_path)
        assert status == 'error'
        assert 'libEGL.so.1' in detail

    def test_a_missing_dependency_of_an_installed_package_is_an_error(self, monkeypatch, tmp_path):
        stubs = _ProbeStubs(monkeypatch, tmp_path, bundle=False,
                            native_error=ModuleNotFoundError("No module named 'absl'", name='absl'))
        status, detail = probe_runtime(stubs.model_path)
        assert status == 'error'
        assert 'absl' in detail

    def test_the_bundle_present_builds_and_closes_a_real_landmarker(self, monkeypatch, tmp_path):
        stubs = _ProbeStubs(monkeypatch, tmp_path)
        status, detail = probe_runtime(stubs.model_path)
        assert status == 'ok'
        assert stubs.model_path in detail
        assert stubs.closed == 1
        assert stubs.native_calls == 0

    def test_the_bundle_absent_only_loads_the_native_library(self, monkeypatch, tmp_path):
        stubs = _ProbeStubs(monkeypatch, tmp_path, bundle=False)
        status, detail = probe_runtime(stubs.model_path)
        assert status == 'ok'
        assert 'downloads' in detail
        assert stubs.native_calls == 1
        assert not os.path.exists(stubs.model_path)

    def test_the_probe_does_not_use_the_scorers_warning_path(self, monkeypatch, tmp_path, caplog):
        stubs = _ProbeStubs(monkeypatch, tmp_path, bundle=False,
                            native_error=OSError('libGLESv2.so.2: cannot open shared object file'))
        with caplog.at_level('DEBUG', logger='facet.face_blendshapes'):
            probe_runtime(stubs.model_path)
        assert not caplog.records


class TestNewerVersionWarning:
    """A scan says once per process that a newer MediaPipe may send usage statistics."""

    @pytest.mark.parametrize("installed, expected", [
        ("0.10.35", 1), ("0.10.33", 0), ("0.10.31", 0), (None, 0)])
    def test_warned_once_only_when_newer(self, monkeypatch, caplog, installed, expected):
        def _version(name):
            if installed is None:
                raise PackageNotFoundError(name)
            return installed

        monkeypatch.setattr(face_blendshapes, "version", _version)
        monkeypatch.setitem(sys.modules, "mediapipe", None)  # the load itself is not under test
        face_blendshapes.warn_once_if_newer.cache_clear()
        for _ in range(2):
            assert face_blendshapes.BlendshapeScorer()._ensure_loaded() is False
        face_blendshapes.warn_once_if_newer.cache_clear()
        warned = [r.getMessage() for r in caplog.records if "usage-statistics" in r.getMessage()]
        assert len(warned) == expected
