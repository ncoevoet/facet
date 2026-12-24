"""RAW decode profiles: faithful metrics demosaic vs camera-preview display.

LibRaw's ``no_auto_bright``/``adjust_maximum_thr`` defaults are per-frame
adaptive terms that rescale every frame until it clips at the same place, so a
bracket rendered through them comes out equalised and the exposure ladder the
scoring engine measures is gone. These tests pin the two profiles apart: the
metrics profile every score is computed from, and the display profile the
stored thumbnail and the viewer show — which must never redefine the pixel
space stored face boxes live in.
"""

import io
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import types

import numpy as np
import pytest
from PIL import Image, ImageOps

from config import ScoringConfig
from tests.conftest import shared_asset
from utils import image_loading
from utils.image_loading import (
    BRACKETED_SEQUENCE_KINDS,
    FAITHFUL_BRIGHT,
    configure_raw_decode_profile,
    configure_raw_decoding,
    extract_raw_preview,
    load_display_image,
    load_image_from_path,
    raw_postprocess_kwargs,
    renders_faithfully,
    thumbnail_source,
)

DEMOSAIC_SIZE = (2000, 1500)
BIG_PREVIEW_SIZE = (1960, 1470)
SMALL_PREVIEW_SIZE = (320, 240)


@pytest.fixture(autouse=True)
def _reset_decode_profile():
    yield
    image_loading._raw_decode_settings = None
    image_loading._viewer_semaphore = None
    configure_raw_decoding(concurrency=image_loading._auto_decode_concurrency(),
                           timeout_seconds=0)


def _jpeg_bytes(size, colour=90):
    buf = io.BytesIO()
    Image.new('RGB', size, (colour, colour, colour)).save(buf, format='JPEG')
    return buf.getvalue()


class _StubRaw:
    def __init__(self, thumb, flip=0):
        self._thumb = thumb
        self.sizes = types.SimpleNamespace(
            width=DEMOSAIC_SIZE[0], height=DEMOSAIC_SIZE[1], flip=flip)
        self.postprocess_kwargs = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_thumb(self):
        if isinstance(self._thumb, Exception):
            raise self._thumb
        return self._thumb

    def postprocess(self, **kwargs):
        self.postprocess_kwargs = kwargs
        return np.zeros((DEMOSAIC_SIZE[1], DEMOSAIC_SIZE[0], 3), dtype=np.uint8)


class LibRawError(Exception):
    pass


class LibRawFileUnsupportedError(LibRawError):
    pass


class LibRawIOError(LibRawError):
    pass


def _install_stub_rawpy(monkeypatch, thumb, flip=0):
    """Register a rawpy stand-in and return the raw object every imread yields."""
    raw = _StubRaw(thumb, flip=flip)
    stub = types.ModuleType("rawpy")
    stub.imread = lambda path: raw
    stub.ThumbFormat = types.SimpleNamespace(JPEG="jpeg", BITMAP="bitmap")
    stub.ColorSpace = types.SimpleNamespace(sRGB="srgb")
    stub.LibRawError = LibRawError
    stub.LibRawFileUnsupportedError = LibRawFileUnsupportedError
    stub.LibRawIOError = LibRawIOError
    monkeypatch.setitem(sys.modules, "rawpy", stub)
    monkeypatch.setattr(image_loading, "_decode_timeout", 0.0)
    return raw


def _jpeg_thumb(size):
    return types.SimpleNamespace(format="jpeg", data=_jpeg_bytes(size))


def _raw_file(tmp_path, name="shot.cr3"):
    path = tmp_path / name
    path.write_bytes(b"fake")
    return str(path)


class TestMetricsProfile:
    def test_disables_every_per_frame_adaptive_term(self, monkeypatch):
        _install_stub_rawpy(monkeypatch, _jpeg_thumb(BIG_PREVIEW_SIZE))
        configure_raw_decode_profile({'bright': 1.62})

        kwargs = raw_postprocess_kwargs()

        assert kwargs['no_auto_bright'] is True
        assert kwargs['adjust_maximum_thr'] == 0.0
        assert kwargs['use_camera_wb'] is True
        assert kwargs['bright'] == 1.62

    def test_configured_bright_reaches_the_decode(self, monkeypatch, tmp_path):
        raw = _install_stub_rawpy(monkeypatch, RuntimeError("no thumb"))
        configure_raw_decode_profile({'bright': 1.2})

        load_image_from_path(_raw_file(tmp_path))

        assert raw.postprocess_kwargs['bright'] == 1.2
        assert raw.postprocess_kwargs['no_auto_bright'] is True
        assert raw.postprocess_kwargs['adjust_maximum_thr'] == 0.0

    def test_auto_bright_restores_the_pre_fix_rendering(self, monkeypatch):
        _install_stub_rawpy(monkeypatch, _jpeg_thumb(BIG_PREVIEW_SIZE))
        configure_raw_decode_profile({'bright': 1.62})

        kwargs = raw_postprocess_kwargs(auto_bright=True)

        assert kwargs['no_auto_bright'] is False
        assert kwargs['adjust_maximum_thr'] == 0.75
        assert kwargs['bright'] == 1.0


class TestDisplayImage:
    def test_prefers_the_camera_preview(self, monkeypatch, tmp_path):
        _install_stub_rawpy(monkeypatch, _jpeg_thumb(BIG_PREVIEW_SIZE))
        configure_raw_decode_profile()

        assert load_display_image(_raw_file(tmp_path)).size == BIG_PREVIEW_SIZE

    def test_falls_back_when_the_preview_is_too_small(self, monkeypatch, tmp_path):
        _install_stub_rawpy(monkeypatch, _jpeg_thumb(SMALL_PREVIEW_SIZE))
        configure_raw_decode_profile()

        assert load_display_image(_raw_file(tmp_path)).size == DEMOSAIC_SIZE

    def test_falls_back_when_the_codec_is_unsupported(self, monkeypatch, tmp_path):
        """Recent Canon CR3 embed an H.265 preview LibRaw refuses to unpack."""
        _install_stub_rawpy(monkeypatch, RuntimeError("unsupported thumbnail"))
        configure_raw_decode_profile()

        assert load_display_image(_raw_file(tmp_path)).size == DEMOSAIC_SIZE

    def test_falls_back_when_the_preview_bytes_are_corrupt(self, monkeypatch, tmp_path):
        _install_stub_rawpy(monkeypatch, types.SimpleNamespace(format="jpeg", data=b"nope"))
        configure_raw_decode_profile()

        assert load_display_image(_raw_file(tmp_path)).size == DEMOSAIC_SIZE

    def test_accepts_a_bitmap_preview(self, monkeypatch, tmp_path):
        bitmap = np.full((BIG_PREVIEW_SIZE[1], BIG_PREVIEW_SIZE[0], 3), 80, dtype=np.uint8)
        _install_stub_rawpy(monkeypatch,
                            types.SimpleNamespace(format="bitmap", data=bitmap))
        configure_raw_decode_profile()

        assert load_display_image(_raw_file(tmp_path)).size == BIG_PREVIEW_SIZE

    def test_preference_can_be_turned_off(self, monkeypatch, tmp_path):
        _install_stub_rawpy(monkeypatch, _jpeg_thumb(BIG_PREVIEW_SIZE))
        configure_raw_decode_profile({'prefer_embedded_preview': False})

        assert load_display_image(_raw_file(tmp_path)).size == DEMOSAIC_SIZE

    def test_sensor_ratio_gate_rejects_a_partial_preview(self, monkeypatch, tmp_path):
        """The /image endpoint demosaics rather than upscale a small preview."""
        _install_stub_rawpy(monkeypatch, _jpeg_thumb((800, 600)))
        configure_raw_decode_profile()
        path = _raw_file(tmp_path)

        assert load_display_image(path, min_preview_sensor_ratio=0.5).size == DEMOSAIC_SIZE
        assert load_display_image(path).size == (800, 600)

    def test_non_raw_is_loaded_upright_and_rgb(self, tmp_path):
        path = tmp_path / "shot.jpg"
        Image.new('L', (120, 80), 60).save(path)

        img = load_display_image(str(path))

        assert img.mode == 'RGB'
        assert img.size == (120, 80)

    def test_missing_file_returns_none(self, tmp_path):
        assert load_display_image(str(tmp_path / "gone.cr3")) is None


class TestBracketedFramesRenderUncorrected:
    """A bracket exists to capture highlight headroom in its +EV frames, and
    both display corrections compress highlights: the preview through the
    camera's tone curve, the demosaic through the uniform ``bright`` gain. A
    bracketed frame therefore gets neither."""

    def test_a_bracket_ignores_the_preview_and_demosaics_with_no_gain(self, monkeypatch, tmp_path):
        raw = _install_stub_rawpy(monkeypatch, _jpeg_thumb(BIG_PREVIEW_SIZE))
        configure_raw_decode_profile()

        img = load_display_image(_raw_file(tmp_path), min_preview_sensor_ratio=0.5,
                                 sequence_kind='bracket')

        assert img.size == DEMOSAIC_SIZE
        assert raw.postprocess_kwargs['bright'] == FAITHFUL_BRIGHT

    def test_an_hdr_panorama_is_bracketed_at_every_position(self, monkeypatch, tmp_path):
        raw = _install_stub_rawpy(monkeypatch, _jpeg_thumb(BIG_PREVIEW_SIZE))
        configure_raw_decode_profile()

        img = load_display_image(_raw_file(tmp_path), sequence_kind='hdr_panorama')

        assert img.size == DEMOSAIC_SIZE
        assert raw.postprocess_kwargs['bright'] == FAITHFUL_BRIGHT

    def test_a_plain_panorama_is_not_bracketed(self, monkeypatch, tmp_path):
        """Stitched frames share one exposure — there is no ladder to protect."""
        raw = _install_stub_rawpy(monkeypatch, _jpeg_thumb(BIG_PREVIEW_SIZE))
        configure_raw_decode_profile()

        img = load_display_image(_raw_file(tmp_path), sequence_kind='panorama')

        assert img.size == BIG_PREVIEW_SIZE
        assert raw.postprocess_kwargs is None

    def test_a_photo_in_no_set_keeps_the_display_path(self, monkeypatch, tmp_path):
        _install_stub_rawpy(monkeypatch, _jpeg_thumb(BIG_PREVIEW_SIZE))
        configure_raw_decode_profile()

        assert load_display_image(_raw_file(tmp_path)).size == BIG_PREVIEW_SIZE

    def test_the_behaviour_can_be_turned_off(self, monkeypatch, tmp_path):
        _install_stub_rawpy(monkeypatch, _jpeg_thumb(BIG_PREVIEW_SIZE))
        configure_raw_decode_profile({'faithful_bracket_render': False})

        assert load_display_image(_raw_file(tmp_path), sequence_kind='bracket').size \
            == BIG_PREVIEW_SIZE

    def test_the_uncorrected_render_still_disables_every_adaptive_term(self, monkeypatch, tmp_path):
        """No gain must not be confused with LibRaw's own auto-brightness."""
        raw = _install_stub_rawpy(monkeypatch, RuntimeError("no thumb"))
        configure_raw_decode_profile()

        load_display_image(_raw_file(tmp_path), sequence_kind='bracket')

        assert raw.postprocess_kwargs['no_auto_bright'] is True
        assert raw.postprocess_kwargs['adjust_maximum_thr'] == 0.0
        assert raw.postprocess_kwargs['use_camera_wb'] is True

    def test_the_kinds_match_the_detection_passes_that_write_them(self):
        """Pinned so a rename in either pass cannot silently drop a kind here."""
        from utils.panorama import HDR_PANORAMA, PANORAMA
        from utils.sequence import BRACKET

        assert BRACKETED_SEQUENCE_KINDS == {BRACKET, HDR_PANORAMA}
        assert PANORAMA not in BRACKETED_SEQUENCE_KINDS

    def test_the_metrics_decode_keeps_the_configured_gain(self, monkeypatch, tmp_path):
        """The scoring pixel space must not follow a display decision."""
        raw = _install_stub_rawpy(monkeypatch, RuntimeError("no thumb"))
        configure_raw_decode_profile({'bright': 1.62})
        path = _raw_file(tmp_path)

        load_display_image(path, sequence_kind='bracket')
        assert raw.postprocess_kwargs['bright'] == FAITHFUL_BRIGHT

        pil_img, _ = load_image_from_path(path)

        assert raw.postprocess_kwargs['bright'] == 1.62
        assert pil_img.size == DEMOSAIC_SIZE

    def test_the_predicate_reads_the_config_at_call_time(self):
        configure_raw_decode_profile()
        assert renders_faithfully('bracket') is True
        assert renders_faithfully('panorama') is False
        assert renders_faithfully(None) is False


class TestFaceDetectionSpaceIsUnchanged:
    """``load_image_from_path`` must keep returning the demosaic.

    Stored face boxes and ``image_width``/``image_height`` index that array, so
    a preview-sourced buffer reaching it silently moves every box.
    """

    def test_metrics_loader_ignores_the_preview(self, monkeypatch, tmp_path):
        _install_stub_rawpy(monkeypatch, _jpeg_thumb(BIG_PREVIEW_SIZE))
        configure_raw_decode_profile()
        path = _raw_file(tmp_path)

        pil_img, img_cv = load_image_from_path(path)

        assert pil_img.size == DEMOSAIC_SIZE
        assert img_cv.shape[:2] == (DEMOSAIC_SIZE[1], DEMOSAIC_SIZE[0])
        assert load_display_image(path).size != pil_img.size


class TestThumbnailSource:
    def test_raw_thumbnail_comes_from_the_preview(self, monkeypatch, tmp_path):
        _install_stub_rawpy(monkeypatch, _jpeg_thumb(BIG_PREVIEW_SIZE))
        configure_raw_decode_profile()
        decoded = Image.new('RGB', DEMOSAIC_SIZE)

        assert thumbnail_source(_raw_file(tmp_path), decoded).size == BIG_PREVIEW_SIZE

    def test_preview_less_raw_reuses_the_decode_it_was_given(self, monkeypatch, tmp_path):
        """Never pay for a second demosaic just to build a thumbnail."""
        raw = _install_stub_rawpy(monkeypatch, RuntimeError("no thumb"))
        configure_raw_decode_profile()
        decoded = Image.new('RGB', DEMOSAIC_SIZE)

        assert thumbnail_source(_raw_file(tmp_path), decoded) is decoded
        assert raw.postprocess_kwargs is None

    def test_non_raw_reuses_the_decode_it_was_given(self, tmp_path):
        decoded = Image.new('RGB', (10, 10))

        assert thumbnail_source(str(tmp_path / "shot.jpg"), decoded) is decoded


class TestPreviewOrientation:
    """``unpack_thumb`` rotates nothing, and some previews carry no EXIF."""

    @pytest.mark.parametrize("exif_orientation,libraw_flip", [(1, 0), (3, 3), (6, 6), (8, 5)])
    def test_host_flip_matches_the_exif_rotation(self, exif_orientation, libraw_flip):
        arr = np.zeros((60, 100, 3), dtype=np.uint8)
        arr[:10, :20] = 255
        buf = io.BytesIO()
        source = Image.fromarray(arr)
        exif = source.getexif()
        exif[274] = exif_orientation
        source.save(buf, format='JPEG', exif=exif, quality=100)
        tagged = Image.open(buf)
        tagged.load()

        by_exif = ImageOps.exif_transpose(tagged)
        by_flip = image_loading._upright_preview(Image.fromarray(np.asarray(tagged)),
                                                 libraw_flip)

        assert by_flip.size == by_exif.size
        assert np.array_equal(np.asarray(by_flip), np.asarray(by_exif))

    def test_preview_without_exif_follows_the_host_file(self, monkeypatch, tmp_path):
        _install_stub_rawpy(monkeypatch,
                            types.SimpleNamespace(format="bitmap",
                                                  data=np.zeros((1470, 1960, 3), dtype=np.uint8)),
                            flip=6)

        assert extract_raw_preview(_raw_file(tmp_path)).size == (1470, 1960)


class TestDefaultsMatchTheShippedConfig:
    """A fallback that drifts from the shipped config renders a second library
    differently from the first."""

    def test_fallback_matches_documented_defaults(self, tmp_path):
        config_path = tmp_path / "scoring_config.json"
        config_path.write_text('{"categories": [{"name": "default", "priority": 999, "filters": {}}]}')

        settings = ScoringConfig(config_path=str(config_path), validate=False).get_raw_decode_settings()

        assert settings == {'bright': 1.62, 'prefer_embedded_preview': True,
                            'preview_min_sensor_ratio': 0.5, 'viewer_concurrency': 3,
                            'faithful_bracket_render': True}

    def test_shipped_config_matches_the_fallback(self):
        assert ScoringConfig(validate=False).get_raw_decode_settings() == {
            'bright': 1.62, 'prefer_embedded_preview': True,
            'preview_min_sensor_ratio': 0.5, 'viewer_concurrency': 3,
            'faithful_bracket_render': True}


class TestDecodeTimeLimit:
    def test_a_decode_that_fails_before_it_starts_is_not_waited_for(self, tmp_path, monkeypatch):
        monkeypatch.setitem(sys.modules, "rawpy", None)  # importing it now fails
        monkeypatch.setattr(image_loading, "_decode_timeout", 20.0)
        begun = time.monotonic()
        with pytest.raises(ImportError):
            image_loading._decode_raw_bounded(str(_raw_file(tmp_path)))
        assert time.monotonic() - begun < 10


class TestViewerDecodeBudget:
    """The /image path draws from its own semaphore so a viewer request never
    queues behind a scan or CLI job holding the library one."""

    def test_viewer_and_library_semaphores_are_independent_objects(self):
        configure_raw_decoding(concurrency=2)

        assert image_loading._get_viewer_semaphore() is not image_loading._raw_semaphore

    def test_viewer_budget_is_sized_from_config(self):
        configure_raw_decode_profile({'viewer_concurrency': 5})
        image_loading._viewer_semaphore = None

        assert image_loading._get_viewer_semaphore()._value == 5

    def test_configure_raw_decoding_rebuilds_both_budgets(self):
        old_library = image_loading._raw_semaphore
        old_viewer = image_loading._get_viewer_semaphore()

        configure_raw_decoding(concurrency=2)

        assert image_loading._raw_semaphore is not old_library
        assert image_loading._raw_semaphore._value == 2
        assert image_loading._viewer_semaphore is not old_viewer

    def test_convert_rawpy_uses_the_viewer_budget(self, monkeypatch, tmp_path):
        from api import raw_processing

        captured = {}

        def fake_load_display_image(path, min_preview_sensor_ratio=0.0, decode_budget='library',
                                    sequence_kind=None, draft_edge=None):
            captured['decode_budget'] = decode_budget
            captured['draft_edge'] = draft_edge
            return Image.new('RGB', (4, 4))

        monkeypatch.setattr(image_loading, 'load_display_image', fake_load_display_image)

        raw_processing._convert_rawpy(str(tmp_path / "shot.cr3"), 90)

        assert captured['decode_budget'] == 'viewer'
        # /image stays full resolution.
        assert captured['draft_edge'] is None

    def test_facet_style_callers_default_to_the_library_budget(self, monkeypatch, tmp_path):
        _install_stub_rawpy(monkeypatch, RuntimeError("no thumb"))
        configure_raw_decode_profile()
        recorded = {}
        real_decode_raw = image_loading._decode_raw

        def spy(photo, use_thumbnail, started_event=None, decode_budget='library', bright=None,
                want_thumbnail=False):
            recorded['decode_budget'] = decode_budget
            return real_decode_raw(photo, use_thumbnail, started_event, decode_budget, bright,
                                   want_thumbnail)

        monkeypatch.setattr(image_loading, '_decode_raw', spy)

        load_display_image(_raw_file(tmp_path))

        assert recorded['decode_budget'] == 'library'

    def test_viewer_decode_proceeds_while_the_library_semaphore_is_saturated(self, monkeypatch, tmp_path):
        _install_stub_rawpy(monkeypatch, RuntimeError("no thumb"))
        configure_raw_decode_profile()
        configure_raw_decoding(concurrency=1)
        image_loading._raw_semaphore.acquire()
        try:
            result = {}

            def run():
                result['img'] = load_display_image(_raw_file(tmp_path), decode_budget='viewer')

            t = threading.Thread(target=run)
            t.start()
            t.join(timeout=5)

            assert not t.is_alive(), "viewer decode blocked behind the saturated library semaphore"
            assert result['img'] is not None
        finally:
            image_loading._raw_semaphore.release()


class _StubRowDb:
    """Minimal ``get_db()`` stand-in returning one fixed photo row."""

    def __init__(self, row):
        self.row = row

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, *_args):
        return types.SimpleNamespace(fetchone=lambda: self.row)


class TestEverySurfaceAgrees:
    """Every surface that renders a RAW must render a bracket the same way, so
    the sequence kind has to reach ``/image``, ``--refresh-thumbnails`` and the
    download alike. Sequence detection runs after a scan, so none of them can be
    replaced by doing this at scan time."""

    def test_the_image_endpoint_renders_with_the_rows_sequence_kind(self, monkeypatch, tmp_path):
        from fastapi.testclient import TestClient

        from api import create_app

        raw_file = tmp_path / 'frame.CR3'
        raw_file.write_bytes(b'raw')
        seen = {}

        def _record(path, mtime, quality, sequence_kind, revision, camera_bytes):
            seen['sequence_kind'] = sequence_kind
            return b'jpeg-payload'

        monkeypatch.setattr('api.routers.thumbnails._convert_raw_cached', _record)
        monkeypatch.setattr('api.routers.thumbnails.resolve_photo_disk_path',
                            lambda p: str(raw_file))
        monkeypatch.setattr('api.routers.thumbnails.get_read_db',
                            lambda: _StubRowDb({'path': str(raw_file),
                                                'sequence_kind': 'bracket',
                                                'preview_revision': None}))

        response = TestClient(create_app()).get('/image', params={'path': str(raw_file)})

        assert response.status_code == 200
        assert response.content == b'jpeg-payload'
        assert seen['sequence_kind'] == 'bracket'

    def test_the_conversion_cache_is_keyed_on_the_sequence_kind(self, monkeypatch, tmp_path):
        """A frame relabelled by a later detection pass must not keep serving
        the preview render cached before it."""
        from api.routers import thumbnails

        calls = []
        monkeypatch.setattr('api.raw_processing.convert_raw_to_jpeg',
                            lambda p, q, kind: calls.append(kind) or b'jpeg')
        thumbnails._convert_raw_cached.cache_clear()

        thumbnails._convert_raw_cached('/disk/frame.CR3', 1.0, 96, None)
        thumbnails._convert_raw_cached('/disk/frame.CR3', 1.0, 96, 'bracket')
        thumbnails._convert_raw_cached('/disk/frame.CR3', 1.0, 96, 'bracket')

        assert calls == [None, 'bracket']
        thumbnails._convert_raw_cached.cache_clear()

    def test_the_cli_refresh_renders_each_row_with_its_own_sequence_kind(
            self, monkeypatch, tmp_path):
        import sqlite3

        import facet
        from db.schema import init_database

        db_path = str(tmp_path / 'library.db')
        init_database(db_path)
        conn = sqlite3.connect(db_path)
        conn.executemany(
            "INSERT INTO photos (path, filename, sequence_kind) VALUES (?, ?, ?)",
            [('/photos/a.CR2', 'a.CR2', 'bracket'),
             ('/photos/b.CR2', 'b.CR2', None),
             ('/photos/c.CR2', 'c.CR2', 'panorama')])
        conn.commit()
        conn.close()

        seen = {}

        def _record(path, size, quality, sequence_kind):
            seen[path] = sequence_kind
            return b'thumb'

        monkeypatch.setattr(facet, '_display_thumbnail_bytes', _record)

        facet.refresh_thumbnails(db_path, ScoringConfig(validate=False), workers=2)

        assert seen == {'/photos/a.CR2': 'bracket', '/photos/b.CR2': None,
                        '/photos/c.CR2': 'panorama'}

    def test_the_cli_refresh_stamps_the_render_each_row_was_given(self, monkeypatch, tmp_path):
        """The stamp is what the migration counts, so a bracket refreshed
        uncorrected must record THAT render — stamping it like a preview render
        would put the frame straight back in the pending set."""
        import sqlite3

        import facet
        from db.render_version import DISPLAY_RENDER_VERSION, FAITHFUL_RENDER_VERSION, count_pending_render
        from db.schema import init_database

        db_path = str(tmp_path / 'library.db')
        init_database(db_path)
        conn = sqlite3.connect(db_path)
        conn.executemany(
            "INSERT INTO photos (path, filename, sequence_kind) VALUES (?, ?, ?)",
            [('/photos/a.CR2', 'a.CR2', 'bracket'),
             ('/photos/b.CR2', 'b.CR2', None),
             ('/photos/c.CR2', 'c.CR2', 'hdr_panorama')])
        conn.commit()
        assert count_pending_render(conn) == 3
        conn.close()

        monkeypatch.setattr(facet, '_display_thumbnail_bytes',
                            lambda path, size, quality, sequence_kind: b'thumb')

        facet.refresh_thumbnails(db_path, ScoringConfig(validate=False), workers=2)

        conn = sqlite3.connect(db_path)
        stamps = dict(conn.execute("SELECT path, render_version FROM photos"))
        assert stamps == {'/photos/a.CR2': FAITHFUL_RENDER_VERSION,
                          '/photos/b.CR2': DISPLAY_RENDER_VERSION,
                          '/photos/c.CR2': FAITHFUL_RENDER_VERSION}
        assert count_pending_render(conn) == 0
        conn.close()

    def test_the_download_resolver_returns_the_rows_sequence_kind(self, monkeypatch):
        """Folded into the visibility query the download already runs, so the
        rendering decision costs no extra round trip."""
        from api.routers import comparison

        queried = {}

        class _Db:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute(self, sql, params):
                queried['sql'] = sql
                return types.SimpleNamespace(
                    fetchone=lambda: {'path': '/photos/a.CR2', 'sequence_kind': 'bracket'})

        monkeypatch.setattr(comparison, 'get_db', _Db)
        monkeypatch.setattr(comparison, 'get_visibility_clause', lambda uid: ('1=1', []))
        monkeypatch.setattr(comparison, 'resolve_photo_disk_path', lambda p: '/disk/a.CR2')

        db_path, real_disk, kind = comparison._validate_and_resolve('/photos/a.CR2', None)

        assert (db_path, real_disk, kind) == ('/photos/a.CR2', '/disk/a.CR2', 'bracket')
        assert queried['sql'].count('SELECT') == 1

    @pytest.mark.parametrize("kind", ['bracket', 'hdr_panorama', 'panorama', None])
    def test_the_download_converts_with_the_rows_sequence_kind(self, monkeypatch, kind):
        """A downloaded bracket frame is on its way to an HDR merge, so it must
        carry the same uncorrected render the loupe showed."""
        from api.routers import comparison

        seen = {}

        def _record(path, quality, sequence_kind):
            seen['kind'] = sequence_kind
            return b'jpeg'

        monkeypatch.setattr('api.raw_processing.convert_raw_to_jpeg', _record)

        comparison._serve_original('/disk/a.CR2', '/photos/a.CR2', 96, kind)

        assert seen['kind'] == kind


class TestRefreshThumbnailsPool:
    """``--refresh-thumbnails`` renders through ``load_display_image``, which
    hands a RAW demosaic to the shared decode pool and waits on its future. The
    refresh must therefore dispatch its own work somewhere else: a pool whose
    every worker is blocked on a future queued behind the work those same
    workers still have to run can never make progress, and a bounded pool turns
    that into a hang rather than an error."""

    def test_the_refresh_completes_when_every_row_demosaics(self, monkeypatch, tmp_path):
        import sqlite3

        import facet
        from db.schema import init_database

        db_path = str(tmp_path / 'library.db')
        init_database(db_path)
        conn = sqlite3.connect(db_path)
        conn.executemany(
            "INSERT INTO photos (path, filename, sequence_kind) VALUES (?, ?, 'bracket')",
            [(f'/photos/{i:02d}.CR2', f'{i:02d}.CR2') for i in range(12)])
        conn.commit()
        conn.close()

        def _fake_decode(photo, use_thumbnail, started_event=None,
                         decode_budget='library', bright=None, want_thumbnail=False):
            if started_event is not None:
                started_event.set()
            return Image.fromarray(np.full((120, 160, 3), 200, dtype=np.uint8))

        monkeypatch.setattr(image_loading, '_decode_raw', _fake_decode)

        outcome = {}
        finished = threading.Event()

        def _refresh():
            try:
                outcome['result'] = facet.refresh_thumbnails(
                    db_path, ScoringConfig(validate=False), workers=2)
            finally:
                finished.set()

        runner = threading.Thread(target=_refresh, daemon=True)
        runner.start()
        assert finished.wait(timeout=60), (
            "refresh_thumbnails never returned: its tasks are waiting on futures "
            "from the pool they are running in")
        assert outcome['result'] == (12, 0, False)


class TestExiftoolPreviewFallback:
    """Lightroom-merged floating-point DNGs (*-HDR.dng, *-Pano.dng) make LibRaw
    raise LibRawFileUnsupportedError outright rather than returning "no
    preview" -- extract_raw_preview's own failure mode. exiftool can still
    pull the camera-embedded preview those files carry."""

    def _listing_result(self, tags):
        payload = json.dumps([tags]).encode('utf-8')
        return subprocess.CompletedProcess(args=[], returncode=0, stdout=payload, stderr=b'')

    def _binary_result(self, data):
        return subprocess.CompletedProcess(args=[], returncode=0, stdout=data, stderr=b'')

    def _install_unsupported_rawpy(self, monkeypatch):
        stub = types.ModuleType("rawpy")

        def _raise(path):
            raise LibRawFileUnsupportedError("Unsupported file format or not RAW file")

        stub.imread = _raise
        stub.ThumbFormat = types.SimpleNamespace(JPEG="jpeg", BITMAP="bitmap")
        stub.ColorSpace = types.SimpleNamespace(sRGB="srgb")
        stub.LibRawError = LibRawError
        stub.LibRawFileUnsupportedError = LibRawFileUnsupportedError
        stub.LibRawIOError = LibRawIOError
        monkeypatch.setitem(sys.modules, "rawpy", stub)
        monkeypatch.setattr(image_loading, "_decode_timeout", 0.0)

    def _install_io_error_rawpy(self, monkeypatch):
        stub = types.ModuleType("rawpy")

        def _raise(path):
            raise LibRawIOError("No such file or directory")

        stub.imread = _raise
        stub.ThumbFormat = types.SimpleNamespace(JPEG="jpeg", BITMAP="bitmap")
        stub.ColorSpace = types.SimpleNamespace(sRGB="srgb")
        stub.LibRawError = LibRawError
        stub.LibRawFileUnsupportedError = LibRawFileUnsupportedError
        stub.LibRawIOError = LibRawIOError
        monkeypatch.setitem(sys.modules, "rawpy", stub)
        monkeypatch.setattr(image_loading, "_decode_timeout", 0.0)

    def test_unsupported_dng_falls_back_to_the_largest_preview(self, monkeypatch, tmp_path):
        self._install_unsupported_rawpy(monkeypatch)

        import processing.xmp_export as xmp_export
        monkeypatch.setattr(xmp_export, "_resolve_exiftool", lambda: "/usr/bin/exiftool")

        listing = self._listing_result({
            "SourceFile": "x",
            "IFD0:Orientation": 1,
            "SubIFD1:PreviewImage": "(Binary data 90751 bytes, use -b option to extract)",
        })
        preview_bytes = _jpeg_bytes((2000, 1500))
        calls = {"n": 0}

        def _fake_run(cmd, capture_output=True, timeout=None, input=None):
            calls["n"] += 1
            if '-j' in cmd:
                return listing
            return self._binary_result(preview_bytes)

        monkeypatch.setattr(image_loading.subprocess, "run", _fake_run)

        path = _raw_file(tmp_path, "DSC03469-Pano.dng")
        pil_img, img_cv = load_image_from_path(path)

        assert pil_img.size == (2000, 1500)
        assert img_cv is not None
        assert calls["n"] == 2

    def test_orientation_6_rotates_the_preview(self, monkeypatch, tmp_path):
        self._install_unsupported_rawpy(monkeypatch)
        import processing.xmp_export as xmp_export
        monkeypatch.setattr(xmp_export, "_resolve_exiftool", lambda: "/usr/bin/exiftool")

        listing = self._listing_result({
            "SourceFile": "x",
            "IFD0:Orientation": 6,
            "SubIFD1:PreviewImage": "(Binary data 90751 bytes, use -b option to extract)",
        })
        # A marker in the top-left corner of the pre-rotation buffer ends up
        # top-right after orientation-6's correction (PIL ROTATE_270).
        buf = np.full((1500, 2000, 3), 40, dtype=np.uint8)
        buf[:50, :50] = (255, 0, 0)
        img_bytes = io.BytesIO()
        Image.fromarray(buf).save(img_bytes, format='JPEG', quality=100)
        preview_bytes = img_bytes.getvalue()

        def _fake_run(cmd, capture_output=True, timeout=None, input=None):
            if '-j' in cmd:
                return listing
            return self._binary_result(preview_bytes)

        monkeypatch.setattr(image_loading.subprocess, "run", _fake_run)

        pil_img, _ = load_image_from_path(_raw_file(tmp_path, "shot-HDR.dng"))

        assert pil_img.size == (1500, 2000)
        corner = np.array(pil_img)[:50, -50:]
        assert corner[:, :, 0].mean() > 200  # red marker landed top-right

    def test_preview_under_the_size_floor_returns_none(self, monkeypatch, tmp_path):
        import processing.xmp_export as xmp_export
        monkeypatch.setattr(xmp_export, "_resolve_exiftool", lambda: "/usr/bin/exiftool")

        listing = self._listing_result({
            "SourceFile": "x",
            "IFD0:Orientation": 1,
            "SubIFD1:PreviewImage": "(Binary data 500 bytes, use -b option to extract)",
        })
        preview_bytes = _jpeg_bytes((320, 240))

        def _fake_run(cmd, capture_output=True, timeout=None, input=None):
            if '-j' in cmd:
                return listing
            return self._binary_result(preview_bytes)

        monkeypatch.setattr(image_loading.subprocess, "run", _fake_run)

        assert image_loading.extract_exiftool_preview(
            _raw_file(tmp_path, "small-Pano.dng")) is None

    def test_exiftool_not_found_returns_none(self, monkeypatch, tmp_path):
        import processing.xmp_export as xmp_export
        monkeypatch.setattr(xmp_export, "_resolve_exiftool", lambda: None)

        calls = []

        def _fake_run(cmd, capture_output=True, timeout=None, input=None):
            calls.append(cmd)
            raise AssertionError("exiftool should never be invoked when unresolved")

        monkeypatch.setattr(image_loading.subprocess, "run", _fake_run)

        assert image_loading.extract_exiftool_preview(
            _raw_file(tmp_path, "no-tool-Pano.dng")) is None
        assert calls == []

    def test_libraw_io_error_never_invokes_exiftool(self, monkeypatch, tmp_path):
        self._install_io_error_rawpy(monkeypatch)

        calls = []

        def _fake_run(cmd, capture_output=True, timeout=None, input=None):
            calls.append(cmd)
            raise AssertionError("exiftool must not run for a LibRawIOError")

        monkeypatch.setattr(image_loading.subprocess, "run", _fake_run)

        pil_img, img_cv = load_image_from_path(_raw_file(tmp_path, "missing.dng"))

        assert pil_img is None and img_cv is None
        assert calls == []

    def test_undecodable_largest_candidate_falls_through_to_the_next(self, monkeypatch, tmp_path):
        import processing.xmp_export as xmp_export
        monkeypatch.setattr(xmp_export, "_resolve_exiftool", lambda: "/usr/bin/exiftool")

        listing = self._listing_result({
            "SourceFile": "x",
            "IFD0:Orientation": 1,
            "SubIFD1:PreviewImage": "(Binary data 999999 bytes, use -b option to extract)",
            "IFD0:JpgFromRaw": "(Binary data 90751 bytes, use -b option to extract)",
        })
        good_bytes = _jpeg_bytes((1200, 900))
        calls = []

        def _fake_run(cmd, capture_output=True, timeout=None, input=None):
            if '-j' in cmd:
                return listing
            calls.append(cmd)
            if 'SubIFD1:PreviewImage' in cmd[2]:
                return self._binary_result(b"not a real jpeg, jpeg-xl or otherwise")
            return self._binary_result(good_bytes)

        monkeypatch.setattr(image_loading.subprocess, "run", _fake_run)

        img = image_loading.extract_exiftool_preview(_raw_file(tmp_path, "fallthrough-HDR.dng"))

        assert img is not None and img.size == (1200, 900)
        assert len(calls) == 2

    def test_listing_timeout_returns_none_without_raising(self, monkeypatch, tmp_path):
        import processing.xmp_export as xmp_export
        monkeypatch.setattr(xmp_export, "_resolve_exiftool", lambda: "/usr/bin/exiftool")

        def _fake_run(cmd, capture_output=True, timeout=None, input=None):
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=timeout)

        monkeypatch.setattr(image_loading.subprocess, "run", _fake_run)

        assert image_loading.extract_exiftool_preview(
            _raw_file(tmp_path, "slow-Pano.dng")) is None

    def test_listing_picks_the_largest_across_group_prefixed_duplicates(self, monkeypatch, tmp_path):
        import processing.xmp_export as xmp_export
        monkeypatch.setattr(xmp_export, "_resolve_exiftool", lambda: "/usr/bin/exiftool")

        listing = self._listing_result({
            "SourceFile": "x",
            "IFD0:Orientation": 1,
            "IFD0:PreviewImage": "(Binary data 100 bytes, use -b option to extract)",
            "SubIFD1:PreviewImage": "(Binary data 90751 bytes, use -b option to extract)",
            "SubIFD2:JpgFromRaw": "(Binary data 50000 bytes, use -b option to extract)",
        })

        def _fake_run(cmd, capture_output=True, timeout=None, input=None):
            if '-j' in cmd:
                return listing
            raise AssertionError("test only inspects the listing parse")

        monkeypatch.setattr(image_loading.subprocess, "run", _fake_run)

        candidates, orientation = image_loading._exiftool_preview_candidates(
            "/usr/bin/exiftool", _raw_file(tmp_path, "dup-HDR.dng"))

        assert orientation == 1
        assert [size for size, _tag in candidates] == [90751, 50000, 100]
        assert candidates[0][1] == "SubIFD1:PreviewImage"

    def test_a_group_name_the_file_made_up_never_reaches_exiftool(self, monkeypatch, tmp_path):
        """An XMP prefix is free text; on Windows a full-width quote in it becomes a real one."""
        import processing.xmp_export as xmp_export
        monkeypatch.setattr(xmp_export, "_resolve_exiftool", lambda: "/usr/bin/exiftool")
        hostile = "XMP-a\u3000-if\u3000\uff02open\uff08F\uff0cq\uff08\uff1eran\uff09\uff09\uff02\u3000-XMP-a:PreviewImage"
        listing = self._listing_result({
            "SourceFile": "x",
            hostile: "(Binary data 99999 bytes, use -b option to extract)",
            "XMP-a -if 1 -XMP-a:PreviewImage": "(Binary data 99998 bytes, use -b option to extract)",
            "XMP-\uff41:PreviewImage": "(Binary data 99997 bytes, use -b option to extract)",
            "SubIFD1:PreviewImage": "(Binary data 90751 bytes, use -b option to extract)",
        })
        asked = []

        def _fake_run(cmd, capture_output=True, timeout=None, input=None):
            if '-j' in cmd:
                return listing
            asked.append(cmd[2])
            return self._binary_result(_jpeg_bytes((2000, 1500)))

        monkeypatch.setattr(image_loading.subprocess, "run", _fake_run)

        assert image_loading.extract_exiftool_preview(_raw_file(tmp_path, "made-up.dng")) is not None
        assert asked == ["-SubIFD1:PreviewImage"]

    @pytest.mark.parametrize("long_edge,expect_none", [(1023, True), (1024, False)])
    def test_min_long_edge_boundary(self, monkeypatch, tmp_path, long_edge, expect_none):
        import processing.xmp_export as xmp_export
        monkeypatch.setattr(xmp_export, "_resolve_exiftool", lambda: "/usr/bin/exiftool")

        listing = self._listing_result({
            "SourceFile": "x",
            "IFD0:Orientation": 1,
            "SubIFD1:PreviewImage": "(Binary data 90751 bytes, use -b option to extract)",
        })
        preview_bytes = _jpeg_bytes((long_edge, long_edge - 200))

        def _fake_run(cmd, capture_output=True, timeout=None, input=None):
            if '-j' in cmd:
                return listing
            return self._binary_result(preview_bytes)

        monkeypatch.setattr(image_loading.subprocess, "run", _fake_run)

        result = image_loading.extract_exiftool_preview(
            _raw_file(tmp_path, "boundary-Pano.dng"))

        assert (result is None) == expect_none

    @pytest.mark.parametrize("orientation", [1, 2, 3, 4, 5, 6, 7, 8])
    def test_all_exif_orientations_match_pil_exif_transpose(self, monkeypatch, tmp_path, orientation):
        import processing.xmp_export as xmp_export
        monkeypatch.setattr(xmp_export, "_resolve_exiftool", lambda: "/usr/bin/exiftool")

        # Asymmetric 1200x1030 base with distinct coloured corner markers so
        # every orientation's transform is distinguishable from every other.
        buf = np.full((1030, 1200, 3), 40, dtype=np.uint8)
        buf[:40, :40] = (255, 0, 0)      # top-left
        buf[:40, -40:] = (0, 255, 0)     # top-right
        buf[-40:, :40] = (0, 0, 255)     # bottom-left
        buf[-40:, -40:] = (255, 255, 0)  # bottom-right
        base = Image.fromarray(buf)

        img_bytes = io.BytesIO()
        base.save(img_bytes, format='JPEG', quality=100)
        preview_bytes = img_bytes.getvalue()

        listing = self._listing_result({
            "SourceFile": "x",
            "IFD0:Orientation": orientation,
            "SubIFD1:PreviewImage": "(Binary data 90751 bytes, use -b option to extract)",
        })

        def _fake_run(cmd, capture_output=True, timeout=None, input=None):
            if '-j' in cmd:
                return listing
            return self._binary_result(preview_bytes)

        monkeypatch.setattr(image_loading.subprocess, "run", _fake_run)

        result = image_loading.extract_exiftool_preview(
            _raw_file(tmp_path, "orient-HDR.dng"))

        exif = base.getexif()
        exif[image_loading._EXIF_ORIENTATION_TAG] = orientation
        tagged_bytes = io.BytesIO()
        base.save(tagged_bytes, format='JPEG', quality=100, exif=exif.tobytes())
        tagged_bytes.seek(0)
        expected = ImageOps.exif_transpose(Image.open(tagged_bytes)).convert('RGB')

        from PIL import ImageChops
        assert result.size == expected.size
        assert ImageChops.difference(result, expected).getbbox() is None

    def test_listing_and_extraction_pass_the_path_as_a_name_only(self, monkeypatch, tmp_path):
        import processing.xmp_export as xmp_export
        monkeypatch.setattr(xmp_export, "_resolve_exiftool", lambda: "/usr/bin/exiftool")

        listing = self._listing_result({
            "SourceFile": "x",
            "IFD0:Orientation": 1,
            "SubIFD1:PreviewImage": "(Binary data 90751 bytes, use -b option to extract)",
        })
        preview_bytes = _jpeg_bytes((2000, 1500))
        calls = []

        def _fake_run(cmd, capture_output=True, timeout=None, input=None):
            calls.append((cmd, input))
            if '-j' in cmd:
                return listing
            return self._binary_result(preview_bytes)

        monkeypatch.setattr(image_loading.subprocess, "run", _fake_run)

        path = _raw_file(tmp_path, "-ver-HDR.dng")
        result = image_loading.extract_exiftool_preview(path)

        assert result is not None
        assert len(calls) == 2
        for cmd, names in calls:
            if os.name == 'nt':
                assert (cmd[-2:], names) == (['-@', '-'], str(path).encode())
            else:
                assert (cmd[-2:], names) == (['--', str(path)], None)


@pytest.mark.skipif(shutil.which("exiftool") is None, reason="exiftool not installed")
class TestExiftoolPreviewFallbackWithRealBinaries:
    """rawpy and exiftool are both real here -- pins the actual exception
    class name and confirms the fallback wiring against a real exiftool."""

    def test_a_libraw_rejected_file_yields_the_pinned_exception(self, tmp_path):
        rawpy = pytest.importorskip("rawpy")

        # A minimal TIFF, which real LibRaw refuses as an unsupported RAW.
        path = tmp_path / "fake-HDR.dng"
        Image.new('RGB', (32, 32), (10, 20, 30)).save(str(path), format='TIFF')

        with pytest.raises(rawpy.LibRawFileUnsupportedError):
            rawpy.imread(str(path))

    def test_decode_raw_uses_the_fallback_when_rawpy_rejects_the_file(self, monkeypatch, tmp_path):
        pytest.importorskip("rawpy")

        path = tmp_path / "fake-HDR.dng"
        Image.new('RGB', (32, 32), (10, 20, 30)).save(str(path), format='TIFF')
        sentinel = Image.new('RGB', (2000, 1500), (5, 6, 7))

        monkeypatch.setattr(image_loading, "extract_exiftool_preview", lambda p: sentinel)
        monkeypatch.setattr(image_loading, "_decode_timeout", 0.0)

        pil_img, img_cv = load_image_from_path(str(path))

        assert pil_img is sentinel
        assert img_cv is not None

    def test_real_exiftool_on_a_jpeg_with_no_embedded_preview_returns_none(self, tmp_path):
        path = tmp_path / "plain.jpg"
        Image.new('RGB', (64, 48), (1, 2, 3)).save(str(path))

        assert image_loading.extract_exiftool_preview(str(path)) is None

    def test_real_exiftool_handles_a_dash_prefixed_relative_filename(self, monkeypatch, tmp_path):
        exif = Image.Exif()
        exif[0x0112] = 6
        Image.new('RGB', (64, 48), (1, 2, 3)).save(tmp_path / "-ver.jpg", exif=exif)
        monkeypatch.chdir(tmp_path)

        # Read as an option, "-ver.jpg" names no file, so no orientation comes back.
        assert image_loading._exiftool_preview_candidates("exiftool", "-ver.jpg") == ([], 6)


class TestDngJxlPreviewFallback:
    """Lightroom Classic 13+ compresses every image in a DNG 1.7 HDR/Panorama
    (and Enhance) merge with JPEG XL, including every embedded preview -- so
    Pillow cannot decode what extract_exiftool_preview pulls out, and it
    falls through to the tiny IFD0 thumbnail, which fails the size floor.
    extract_dng_jxl_preview decodes the SubIFD preview directly via
    tifffile + imagecodecs instead."""

    @staticmethod
    def _write_synthetic_dng(path, preview_size=(683, 1024), orientation=1,
                              marker=True):
        import tifffile
        np_ = np
        thumb = np_.zeros((32, 48, 3), np_.uint8)
        h, w = preview_size
        preview = np_.full((h, w, 3), 40, np_.uint8)
        if marker:
            preview[:40, :40] = (255, 0, 0)  # top-left marker
        tags = [(274, 'H', 1, orientation, True)]
        with tifffile.TiffWriter(str(path)) as tw:
            tw.write(thumb, photometric='rgb', compression='jpeg',
                      subfiletype=1, extratags=tags, subifds=1, metadata=None)
            tw.write(preview, photometric='rgb', compression='jpegxl',
                      subfiletype=1, metadata=None)

    def test_decodes_the_subifd_preview(self, tmp_path):
        path = tmp_path / "shot-HDR.dng"
        self._write_synthetic_dng(path)

        img = image_loading.extract_dng_jxl_preview(str(path))

        assert img is not None
        assert img.mode == 'RGB'
        assert img.size == (1024, 683)

    def test_orientation_is_applied(self, tmp_path):
        path = tmp_path / "shot-HDR.dng"
        # orientation 6 == PIL ROTATE_270; the top-left marker lands top-right.
        self._write_synthetic_dng(path, orientation=6)

        img = image_loading.extract_dng_jxl_preview(str(path))

        assert img is not None
        assert img.size == (683, 1024)
        corner = np.array(img)[:40, -40:]
        assert corner[:, :, 0].mean() > 200

    def test_preview_under_the_size_floor_returns_none(self, tmp_path):
        path = tmp_path / "shot-HDR.dng"
        self._write_synthetic_dng(path, preview_size=(500, 800))

        assert image_loading.extract_dng_jxl_preview(str(path)) is None

    def test_garbage_file_returns_none_without_raising(self, tmp_path):
        path = tmp_path / "garbage-HDR.dng"
        path.write_bytes(b"not a tiff at all")

        assert image_loading.extract_dng_jxl_preview(str(path)) is None

    def test_decode_raw_reaches_the_dng_jxl_fallback_when_exiftool_yields_nothing(
            self, monkeypatch, tmp_path):

        stub = types.ModuleType("rawpy")

        def _raise(path):
            raise LibRawFileUnsupportedError("Unsupported file format or not RAW file")

        stub.imread = _raise
        stub.ThumbFormat = types.SimpleNamespace(JPEG="jpeg", BITMAP="bitmap")
        stub.ColorSpace = types.SimpleNamespace(sRGB="srgb")
        stub.LibRawError = LibRawError
        stub.LibRawFileUnsupportedError = LibRawFileUnsupportedError
        stub.LibRawIOError = LibRawIOError
        monkeypatch.setitem(sys.modules, "rawpy", stub)
        monkeypatch.setattr(image_loading, "_decode_timeout", 0.0)
        # exiftool is unresolved -- extract_exiftool_preview returns None,
        # exactly the "only the tiny IFD0 thumb decoded" outcome this
        # fallback exists for.
        import processing.xmp_export as xmp_export
        monkeypatch.setattr(xmp_export, "_resolve_exiftool", lambda: None)

        path = _raw_file(tmp_path, "merged-HDR.dng")
        self._write_synthetic_dng(path)

        pil_img, img_cv = load_image_from_path(str(path))

        assert pil_img is not None
        assert pil_img.size == (1024, 683)
        assert img_cv is not None


def _picture(size, seed=1):
    noise = np.random.default_rng(seed).integers(0, 255, (size[1] // 8, size[0] // 8, 3), dtype=np.uint8)
    return Image.fromarray(noise).resize(size, Image.Resampling.BICUBIC)


def _encoded(img, fmt='JPEG', **save):
    buf = io.BytesIO()
    img.save(buf, format=fmt, **save)
    return buf.getvalue()


def _exif(orientation=None, color_space=None):
    exif = Image.Exif()
    exif[272] = 'Stub Camera'
    if orientation is not None:
        exif[274] = orientation
    if color_space is not None:
        exif.get_ifd(0x8769)[0xA001] = color_space
    return exif.tobytes()


def _gain_map_jpeg():
    """Two pictures whose first is marked Ultra HDR: Pillow calls it a JPEG, not an MPO."""
    data = _encoded(_picture(BIG_PREVIEW_SIZE), 'MPO', save_all=True,
                    append_images=[_picture(SMALL_PREVIEW_SIZE)])
    note = b'http://ns.adobe.com/xap/1.0/\0<rdf:Description hdrgm:Version="1.0"/>'
    data = data[:2] + b'\xff\xe1' + (len(note) + 2).to_bytes(2, 'big') + note + data[2:]
    assert Image.open(io.BytesIO(data)).format == 'JPEG'
    return data


def _xmp_orientation(value):
    return (f'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
            f'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description '
            f'xmlns:tiff="http://ns.adobe.com/tiff/1.0/" tiff:Orientation="{value}"/>'
            f'</rdf:RDF></x:xmpmeta>').encode()


def _damaged(data):
    """Overwrite the middle of the entropy data, leaving header and EOI intact."""
    middle = len(data) // 2
    return data[:middle] + b'\xff' * 4096 + data[middle + 4096:]


def _thumb(data):
    return types.SimpleNamespace(format='jpeg', data=data)


def _stored_preview(monkeypatch, tmp_path, data, flip=0, sequence_kind=None, **profile):
    _install_stub_rawpy(monkeypatch, _thumb(data), flip=flip)
    configure_raw_decode_profile(profile or None)
    return image_loading.raw_preview_jpeg(_raw_file(tmp_path), 0.5, sequence_kind)


class TestStoredPreviewBytes:
    """The full view hands out the camera's own JPEG only when a browser shows
    it exactly as the re-encode would."""

    @pytest.mark.parametrize('data,flip', [
        (_encoded(_picture(BIG_PREVIEW_SIZE), exif=_exif(1)), 0),
        (_encoded(_picture(BIG_PREVIEW_SIZE), exif=_exif(8)), 5),
        (_encoded(_picture(BIG_PREVIEW_SIZE)), 0),
        (_encoded(_picture(BIG_PREVIEW_SIZE)) + b'\0' * 64, 0),
        (_encoded(_picture(BIG_PREVIEW_SIZE), exif=_exif(1, color_space=1)), 0),
    ], ids=['oriented', 'turned', 'no-orientation', 'padded', 'srgb-mark'])
    def test_returns_the_embedded_bytes_unchanged(self, monkeypatch, tmp_path, data, flip):
        assert _stored_preview(monkeypatch, tmp_path, data, flip) == data

    @pytest.mark.parametrize('data,flip', [
        (_damaged(_encoded(_picture(BIG_PREVIEW_SIZE), quality=95)), 0),
        (_encoded(_picture(BIG_PREVIEW_SIZE)) + b'trailer', 0),
        (_encoded(_picture(BIG_PREVIEW_SIZE), icc_profile=b'profile' * 20), 0),
        (_encoded(_picture(BIG_PREVIEW_SIZE), xmp=_xmp_orientation(6)), 0),
        (_encoded(_picture(BIG_PREVIEW_SIZE), exif=_exif(0)), 0),
        (_encoded(_picture(BIG_PREVIEW_SIZE), exif=_exif(9)), 0),
        (_encoded(_picture(BIG_PREVIEW_SIZE)), 6),
        (_encoded(_picture(BIG_PREVIEW_SIZE), exif=_exif()), 6),
        (_encoded(_picture(BIG_PREVIEW_SIZE), 'MPO', save_all=True,
                  append_images=[_picture(SMALL_PREVIEW_SIZE)]), 0),
        (_gain_map_jpeg(), 0),
        (_encoded(_picture(BIG_PREVIEW_SIZE), exif=_exif(1, color_space=2)), 0),
        (_encoded(_picture(BIG_PREVIEW_SIZE), exif=_exif(1, color_space=0xFFFF)), 0),
        (_encoded(_picture(BIG_PREVIEW_SIZE).convert('L')), 0),
        (_encoded(_picture(BIG_PREVIEW_SIZE).convert('CMYK')), 0),
        (_encoded(_picture(BIG_PREVIEW_SIZE), 'PNG'), 0),
        (_encoded(_picture((800, 600))), 0),
        (b'nope', 0),
    ], ids=['damaged', 'data-after-eoi', 'icc', 'xmp-orientation', 'orientation-0',
            'orientation-9', 'flip-without-orientation', 'flip-exif-without-orientation',
            'mpo', 'hdr-gain-map', 'adobe-rgb-mark', 'other-colour-space', 'grey', 'cmyk', 'not-jpeg', 'too-small', 'garbage'])
    def test_anything_doubtful_is_refused(self, monkeypatch, tmp_path, data, flip):
        assert _stored_preview(monkeypatch, tmp_path, data, flip) is None

    def test_refused_when_previews_are_turned_off(self, monkeypatch, tmp_path):
        data = _encoded(_picture(BIG_PREVIEW_SIZE))

        assert _stored_preview(monkeypatch, tmp_path, data, prefer_embedded_preview=False) is None

    def test_refused_for_a_bracket_frame(self, monkeypatch, tmp_path):
        data = _encoded(_picture(BIG_PREVIEW_SIZE))

        assert _stored_preview(monkeypatch, tmp_path, data, sequence_kind='bracket') is None

    def test_refused_without_rawpy(self, monkeypatch, tmp_path):
        monkeypatch.setitem(sys.modules, 'rawpy', None)

        assert image_loading.raw_preview_jpeg(_raw_file(tmp_path), 0.5) is None


class TestFullViewServesCameraBytes:
    TOKEN = 'fixture-raw-preview'

    @pytest.fixture
    def shared_raw(self, monkeypatch, tmp_path, seed_photos_prefix, album_factory):
        from api.config import VIEWER_CONFIG
        from api.routers import thumbnails

        monkeypatch.setitem(VIEWER_CONFIG, 'password', 'fixture-protected-install')
        data = _encoded(_picture(BIG_PREVIEW_SIZE), exif=_exif(1))
        _install_stub_rawpy(monkeypatch, _thumb(data))
        configure_raw_decode_profile()
        path = _raw_file(tmp_path)
        prefix = str(tmp_path) + os.sep
        seed_photos_prefix(prefix, [{'path': path, 'filename': 'shot.cr3'}])
        album = album_factory(prefix, self.TOKEN, 'Raw')(member_names=('shot.cr3',))
        thumbnails._convert_raw_cached.cache_clear()
        yield album, path, data
        thumbnails._convert_raw_cached.cache_clear()

    def _shared(self, client, album, path):
        return client.get(f'/api/shared/album/{album}/media/image', params={
            'asset_id': shared_asset(album, self.TOKEN, path), 'token': self.TOKEN})

    @pytest.mark.parametrize('owner_first', [True, False], ids=['owner-first', 'shared-first'])
    def test_only_the_owner_gets_the_camera_bytes(self, shared_raw, edition_client,
                                                  anonymous_client, owner_first):
        album, path, data = shared_raw
        calls = [lambda: edition_client.get('/image', params={'path': path}),
                 lambda: self._shared(anonymous_client, album, path)]
        if not owner_first:
            calls.reverse()

        answers = [call() for call in calls + calls]

        owner = answers[0] if owner_first else answers[1]
        shared = answers[1] if owner_first else answers[0]
        assert owner.status_code == shared.status_code == 200
        assert owner.content == data
        assert owner.headers['content-type'] == 'image/jpeg'
        assert owner.headers['cache-control'] == 'private, no-cache, must-revalidate'
        assert owner.headers['etag']
        assert shared.content != data
        assert not Image.open(io.BytesIO(shared.content)).getexif()
        assert [a.content for a in answers[2:]] == [a.content for a in answers[:2]]

    def test_the_full_view_applies_the_sensor_ratio(self, shared_raw, edition_client, monkeypatch):
        _, path, _ = shared_raw
        small = _encoded(_picture((800, 600)))
        _install_stub_rawpy(monkeypatch, _thumb(small))

        response = edition_client.get('/image', params={'path': path})

        assert response.status_code == 200
        assert Image.open(io.BytesIO(response.content)).size == DEMOSAIC_SIZE

    def test_a_refused_preview_is_converted_as_before(self, shared_raw, edition_client, monkeypatch):
        _, path, data = shared_raw
        trailed = data + b'trailer'
        _install_stub_rawpy(monkeypatch, _thumb(trailed))

        response = edition_client.get('/image', params={'path': path})

        assert response.status_code == 200
        assert response.content != trailed
        assert Image.open(io.BytesIO(response.content)).size == BIG_PREVIEW_SIZE


class TestReducedScalePreview:
    """The 1920 px version decodes the stored JPEG at a reduced scale."""

    @pytest.mark.parametrize('orientation,flip', [(1, 0), (8, 5), (None, 6)],
                             ids=['upright', 'exif-turned', 'flip-turned'])
    def test_same_size_and_orientation_as_a_full_decode(self, monkeypatch, tmp_path,
                                                        orientation, flip):
        extra = {} if orientation is None else {'exif': _exif(orientation)}
        _install_stub_rawpy(monkeypatch, _thumb(_encoded(_picture((6048, 4032)), **extra)), flip=flip)
        configure_raw_decode_profile()
        path = _raw_file(tmp_path)

        full = load_display_image(path)
        drafted = load_display_image(path, draft_edge=1920)

        assert max(drafted.size) == 3024
        for img in (full, drafted):
            img.thumbnail((1920, 1920), Image.Resampling.LANCZOS)
        assert drafted.size == full.size
        difference = np.abs(np.asarray(drafted, dtype=int) - np.asarray(full, dtype=int))
        assert difference.mean() < 3

    def test_the_size_gate_judges_the_stored_size(self, monkeypatch, tmp_path):
        _install_stub_rawpy(monkeypatch, _jpeg_thumb(BIG_PREVIEW_SIZE))
        configure_raw_decode_profile()

        img = load_display_image(_raw_file(tmp_path), min_preview_sensor_ratio=0.9, draft_edge=640)

        assert img.size == (980, 735)

    def test_a_preview_within_the_edge_is_decoded_in_full(self, monkeypatch, tmp_path):
        _install_stub_rawpy(monkeypatch, _jpeg_thumb(BIG_PREVIEW_SIZE))
        configure_raw_decode_profile()

        assert load_display_image(_raw_file(tmp_path), draft_edge=1960).size == BIG_PREVIEW_SIZE

    def test_a_photo_refresh_stores_the_thumbnail_a_scan_stores(
            self, monkeypatch, tmp_path, edition_client, seed_photos_prefix):
        from api.database import get_db
        from db.thumbnails import get_thumbnail
        from utils.image_transforms import generate_photo_thumbnail

        _install_stub_rawpy(monkeypatch, _thumb(_encoded(_picture((6048, 4032)))))
        configure_raw_decode_profile()
        path = _raw_file(tmp_path)
        seed_photos_prefix(str(tmp_path) + os.sep, [{'path': path, 'filename': 'shot.cr3'}])
        monkeypatch.setattr('api.routers.photo_refresh.load_image_from_path',
                            lambda disk: (Image.new('RGB', (4000, 3000)), None))
        monkeypatch.setattr('api.routers.photo_refresh.get_exif_batch', lambda paths: {})
        scanned = generate_photo_thumbnail(thumbnail_source(path, None))

        response = edition_client.post('/api/photos/refresh', json={'paths': [path]})

        assert response.json() == {'refreshed': [path], 'failed': []}
        with get_db() as conn:
            assert get_thumbnail(conn, path) == scanned
