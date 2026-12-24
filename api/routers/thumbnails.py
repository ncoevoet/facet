"""
Thumbnail router — photo thumbnails, face thumbnails, person thumbnails, full images.

"""

import hashlib
import logging
import os
import threading
import time
from io import BytesIO
from contextlib import contextmanager
from collections.abc import Callable
from functools import lru_cache
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FuturesTimeoutError
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse

from api.auth import CurrentUser, get_optional_user
from api.config import VIEWER_CONFIG
from api.db_helpers import get_visibility_clause, normalized_face_box
from api.path_validation import resolve_photo_disk_path
from api.read_pool import get_read_db
from db.thumbnails import get_thumbnail as stored_thumbnail, thumbnail_sql
from utils.image_loading import (
    HEIF_EXTENSIONS, JPEG_EXTENSIONS, KNOWN_JXL_EXTENSIONS, RAW_EXTENSIONS, TIFF_EXTENSIONS, viewer_raw_slots,
)
from utils.image_transforms import padded_face_bbox, rgb_profile

logger = logging.getLogger(__name__)

router = APIRouter(tags=["thumbnails"])

_thumbnail_cache_size = VIEWER_CONFIG.get('performance', {}).get('thumbnail_cache_size', 2000)

# Anything above 640 gets one fixed-size render, so `size` can't pull the full
# original or fill the cache with one entry per value.
_STORED_THUMBNAIL_SIZE = 640
_RENDERED_SIZE = 1920
_RENDERED_JPEG_QUALITY = 85
# Largest aspect difference between a photo and its thumbnail that is only rounding.
_ASPECT_TOLERANCE = 0.03
# Faces tried for a person's picture before giving up.
_PERSON_FACE_TRIES = 5
# Renders decode originals on the shared threadpool, so cap them.
_RENDER_SLOTS = 4
_render_slots = threading.BoundedSemaphore(_RENDER_SLOTS)
# Keep one slot available to JPEGs while slower formats decode.
_nonjpeg_render_slots = threading.BoundedSemaphore(_RENDER_SLOTS - 1)
_RENDER_WAIT_SECONDS = 5
# Full-size conversions hold every pixel of the photo and can take many seconds, so they have
# slots of their own: these for HEIF and TIFF, _get_raw_image_slots for RAW.
_full_image_slots = threading.BoundedSemaphore(4)
_raw_image_slots: Optional[threading.BoundedSemaphore] = None
_raw_image_slots_lock = threading.Lock()
# More than all 40 threads of the server need with 15 s for a photo, so the wait ends only when something is stuck.
_FULL_IMAGE_WAIT_SECONDS = 600

# Native browser images need stable types even without an OS MIME registry.
_BROWSER_IMAGE_MEDIA_TYPES = {
    '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
    '.png': 'image/png', '.gif': 'image/gif', '.webp': 'image/webp',
    '.bmp': 'image/bmp', '.avif': 'image/avif',
}


def _accepts_jpegxl(accept: str) -> bool:
    """Require explicit decoder support; image/* alone cannot establish it."""
    for item in accept.split(','):
        parts = [part.strip().lower() for part in item.split(';')]
        if parts[0] != 'image/jxl':
            continue
        quality = 1.0
        for parameter in parts[1:]:
            key, separator, value = parameter.partition('=')
            if separator and key.strip() == 'q':
                try:
                    quality = float(value.strip())
                except ValueError:
                    quality = 0.0
        if 0 < quality <= 1:
            return True
    return False


def _private_image_headers(*, vary_accept: bool = False) -> dict[str, str]:
    """User-library bytes may be reused only after a live authorization check."""
    return {'Cache-Control': 'private, no-cache, must-revalidate',
            'Vary': 'Authorization, Cookie, Accept' if vary_accept else 'Authorization, Cookie'}


def _cached_image_response(image_bytes: bytes, request: Request, *, vary_accept: bool = False) -> Response:
    """Revalidate a private JPEG only after the caller's visibility check."""
    etag = hashlib.md5(image_bytes).hexdigest()
    headers = {**_private_image_headers(vary_accept=vary_accept), 'ETag': etag}
    if request.headers.get('if-none-match') == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=image_bytes, media_type='image/jpeg', headers=headers)


def _get_image_jpeg_quality() -> int:
    return VIEWER_CONFIG['display'].get('image_jpeg_quality', 96)


# Full-size JPEGs kept in memory by each cache below. The browser asks for a picture again while it is in view: a
# slideshow loads the up to three photos of a slide before it shows them, a comparison holds four.
_FULL_IMAGE_CACHE_SIZE = 5


@lru_cache(maxsize=_FULL_IMAGE_CACHE_SIZE)
def _convert_raw_cached(file_path: str, mtime: float, quality: int = 96,
                        sequence_kind: Optional[str] = None, revision: Optional[str] = None,
                        camera_bytes: bool = False) -> bytes:
    """Convert a RAW file to JPEG bytes, cached by path+mtime+quality+sequence kind.

    The sequence kind is part of the key because it selects the rendering: a
    frame relabelled as a bracket by a later detection pass must not keep
    serving the camera-preview render cached before it.

    ``camera_bytes`` allows the camera's stored JPEG unchanged, metadata
    included, and is part of the key: a share link's answer is never one
    cached for the library's own users.
    """
    from api.raw_processing import convert_raw_to_jpeg, stored_preview_jpeg

    if camera_bytes:
        stored = stored_preview_jpeg(file_path, sequence_kind)
        if stored is not None:
            return stored
    with _full_image_budget(_get_raw_image_slots()):
        return convert_raw_to_jpeg(file_path, quality, sequence_kind)


def _get_raw_image_slots() -> threading.BoundedSemaphore:
    """As many slots as the viewer may decode RAW files at once: a RAW to decode could not use more."""
    global _raw_image_slots
    with _raw_image_slots_lock:
        if _raw_image_slots is None:
            _raw_image_slots = viewer_raw_slots()
        return _raw_image_slots


@contextmanager
def _full_image_budget(slots: threading.BoundedSemaphore):
    """One of ``slots`` for one full-size conversion."""
    if not slots.acquire(timeout=_FULL_IMAGE_WAIT_SECONDS):
        raise RuntimeError("every full-size conversion slot is busy")
    try:
        yield
    finally:
        slots.release()


@contextmanager
def _image_render_budget(file_path: str):
    """Share the decode/encode budget between sharp and full-size renders."""
    nonjpeg = Path(file_path).suffix.lower() not in JPEG_EXTENSIONS
    deadline = time.monotonic() + _RENDER_WAIT_SECONDS
    if nonjpeg and not _nonjpeg_render_slots.acquire(timeout=_RENDER_WAIT_SECONDS):
        raise RuntimeError("every non-JPEG render slot is busy")
    try:
        if not _render_slots.acquire(timeout=max(0, deadline - time.monotonic())):
            raise RuntimeError("every render slot is busy")
        try:
            yield
        finally:
            _render_slots.release()
    finally:
        if nonjpeg:
            _nonjpeg_render_slots.release()


def _encode_nonraw_jpeg(file_path: str, quality: int) -> bytes:
    from utils.image_loading import open_nonraw_image

    buf = BytesIO()
    img = open_nonraw_image(file_path)
    img.save(buf, format="JPEG", quality=quality, icc_profile=rgb_profile(img))
    return buf.getvalue()


@lru_cache(maxsize=_FULL_IMAGE_CACHE_SIZE)
def _convert_nonraw_cached(file_path: str, mtime: float, quality: int = 96, revision: Optional[str] = None) -> bytes:
    """Full-size HEIF/TIFF conversions."""
    with _full_image_budget(_full_image_slots):
        return _encode_nonraw_jpeg(file_path, quality)


@lru_cache(maxsize=_FULL_IMAGE_CACHE_SIZE)
def _convert_jpegxl_cached(file_path: str, mtime: float, quality: int, revision: Optional[str] = None) -> bytes:
    """Only new JXL full conversions join the sharp-preview resource budget."""
    with _image_render_budget(file_path):
        return _encode_nonraw_jpeg(file_path, quality)


def _do_resize(thumbnail_bytes: bytes, size: int) -> bytes:
    """Pure resize without caching."""
    from PIL import Image
    img = Image.open(BytesIO(thumbnail_bytes))
    if max(img.size) <= size:
        return thumbnail_bytes
    img.thumbnail((size, size), Image.Resampling.LANCZOS)
    quality = 20 if size <= 48 else 80
    buf = BytesIO()
    img.save(buf, format='JPEG', quality=quality)
    return buf.getvalue()


_resize_cache: dict[tuple[str, int, bytes], bytes] = {}


def clear_photo_image_caches(paths: set[str]) -> None:
    """Evict removed catalog images from this worker's derived image caches."""
    for key in list(_resize_cache):
        if key[0] in paths:
            _resize_cache.pop(key, None)
    # functools caches have no per-key eviction API. These are small derived
    # caches, so drop the whole cache rather than retain a removed private image.
    _convert_raw_cached.cache_clear()
    _convert_nonraw_cached.cache_clear()
    _convert_jpegxl_cached.cache_clear()
    _render_from_original_cached.cache_clear()


def _get_or_resize(photo_path: str, thumbnail_bytes: bytes, size: int) -> bytes:
    """Resize a thumbnail with (path, size, content) caching. Caller provides bytes to avoid double-fetch."""
    key = (photo_path, size, hashlib.sha256(thumbnail_bytes).digest())
    cached = _resize_cache.get(key)
    if cached is not None:
        return cached
    resized = _do_resize(thumbnail_bytes, size)
    # Evict oldest entries when cache exceeds limit
    if len(_resize_cache) >= _thumbnail_cache_size:
        # Remove first ~10% of entries
        evict_count = max(1, _thumbnail_cache_size // 10)
        for old_key in list(_resize_cache.keys())[:evict_count]:
            _resize_cache.pop(old_key, None)
    _resize_cache[key] = resized
    return resized


@lru_cache(maxsize=32)
def _render_from_original_cached(file_path: str, mtime: float,
                                 sequence_kind: Optional[str], revision: Optional[str] = None) -> bytes:
    from api.raw_processing import load_viewer_image
    from utils import image_transforms

    with _image_render_budget(file_path):
        img = load_viewer_image(file_path, sequence_kind, max_edge=_RENDERED_SIZE)
        # Keep the slot through encoding while the full pixel plane is alive.
        blob = image_transforms.generate_photo_thumbnail(
            img, _RENDERED_SIZE, _RENDERED_JPEG_QUALITY, keep_profile=True)
        del img
    if not image_transforms.thumbnail_has_signal(blob):
        # A truncated RW2 decodes to an all-zero frame without raising.
        raise _NoSignalError("render carries no signal")
    return blob


class _NoSignalError(RuntimeError):
    """The original decoded, but to a frame with no image signal."""


# Renders that came out with no signal, keyed like the render cache. An
# exception is not memoised by lru_cache, so without this every revalidation
# would decode the same broken original again.
_NO_SIGNAL_CACHE_SIZE = 32
_no_signal_renders: dict[tuple, bool] = {}
_no_signal_lock = threading.Lock()


def _known_no_signal(key: tuple[str, float, Optional[str], Optional[str]]) -> bool:
    return key in _no_signal_renders


def _remember_no_signal(key: tuple[str, float, Optional[str], Optional[str]]) -> None:
    with _no_signal_lock:
        if len(_no_signal_renders) >= _NO_SIGNAL_CACHE_SIZE:
            _no_signal_renders.pop(next(iter(_no_signal_renders)), None)
        _no_signal_renders[key] = True


_render_inflight: dict[tuple, Future[Optional[bytes]]] = {}
_render_inflight_lock = threading.Lock()


def _coalesced_image(key: tuple, render: Callable[[], Optional[bytes]],
                     bounded: bool = True) -> Optional[bytes]:
    """Publish cached work before dropping its flight; followers own no slot."""
    with _render_inflight_lock:
        future = _render_inflight.get(key)
        leader = future is None
        if leader:
            future = Future()
            _render_inflight[key] = future
    assert future is not None
    if not leader:
        return future.result(timeout=_RENDER_WAIT_SECONDS if bounded else None)
    try:
        result = render()
        future.set_result(result)
        return result
    except BaseException as ex:
        future.set_exception(ex)
        raise
    finally:
        with _render_inflight_lock:
            del _render_inflight[key]


def _coalesced_render(key: tuple[str, float, Optional[str], Optional[str]]) -> Optional[bytes]:
    def render():
        try:
            return None if _known_no_signal(key) else _render_from_original_cached(*key)
        except _NoSignalError:
            _remember_no_signal(key)
            raise
    return _coalesced_image(key, render)


def _coalesced_full_conversion(convert: Callable[..., bytes], *key, bounded: bool = False) -> bytes:
    """``convert(*key)`` once for the requests that ask for the same picture together.

    Unless ``bounded``, the others wait for it however long it takes, rather than failing.
    """
    # With ``convert`` in the key, a request can never join a 1920 px render of the file.
    result = _coalesced_image((convert, *key), lambda: convert(*key), bounded)
    assert result is not None
    return result


def _bind_preview_etag(response: Response, revision: str) -> None:
    """Fold the preview revision into a file ETag so a refresh revalidates it."""
    response.headers['etag'] = '"' + hashlib.sha256((response.headers['etag'] + revision).encode()).hexdigest() + '"'


def _render_from_original(path: str, sequence_kind: Optional[str], revision: Optional[str] = None) -> Optional[bytes]:
    """None when the original can't be rendered."""
    try:
        disk = resolve_photo_disk_path(path)
    except HTTPException:
        return None
    try:
        key = (disk, os.path.getmtime(disk), sequence_kind, revision)
        if _known_no_signal(key):
            return None
        return _coalesced_render(key)
    except (OSError, ValueError, RuntimeError, FuturesTimeoutError) as e:
        # No traceback: this repeats on every revalidation. A joined render's
        # wait raises FuturesTimeoutError, which is not an OSError before 3.11.
        logger.warning("Could not render %s (%s), serving the stored thumbnail",
                       disk, str(e) or type(e).__name__)
        return None


@router.get("/thumbnail")
def get_thumbnail(
    request: Request,
    path: str = Query(...),
    size: Optional[int] = Query(None),
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Get photo thumbnail.

    A ``size`` above 640 is rendered from the original at up to 1920 px. If that
    fails, or the render has no signal, the stored thumbnail is served. Every
    image response carries the private ``no-cache`` headers (see
    ``_private_image_headers``) with an ETag, so a client revalidates each time.
    """
    vis_sql, vis_params = get_visibility_clause(user.user_id if user else None)
    with get_read_db() as conn:
        row = conn.execute(
            f"SELECT {thumbnail_sql()} AS thumbnail, sequence_kind, preview_revision "
            f"FROM photos WHERE path = ? AND {vis_sql}",
            [path, *vis_params],
        ).fetchone()

    return _thumbnail_response(request, path, size, row)


def _thumbnail_response(request: Request, path: str, size: Optional[int], row):
    if not (row and row['thumbnail']):
        return Response(content="Thumbnail not found", status_code=404)
    if size and 0 < size < _STORED_THUMBNAIL_SIZE:
        return _cached_image_response(_get_or_resize(path, row['thumbnail'], size), request)
    if size and size > _STORED_THUMBNAIL_SIZE:
        # The bytes depend on (mtime, sequence_kind); a render that fails or has
        # no signal falls through to the stored thumbnail.
        rendered = _render_from_original(path, row['sequence_kind'], row['preview_revision'])
        if rendered is not None:
            return _cached_image_response(rendered, request)
    return _cached_image_response(row['thumbnail'], request)


def _render_face_crop(thumbnail, bbox, frame_size, padding_ratio, min_size, output_size, jpeg_quality):
    """Render legacy rows missing a stored face crop from their current inputs.

    ``bbox`` is in pixels of ``frame_size``: a manual face's own frame, otherwise
    image_width x image_height. None when that size is unknown or does not
    describe the box or the thumbnail.
    """
    from PIL import Image

    try:
        box = normalized_face_box(*bbox, *frame_size)
        if box is None:
            return None

        thumb_img = Image.open(BytesIO(thumbnail))
        thumb_w, thumb_h = thumb_img.size

        # A rotated or differently cropped preview cannot be mapped onto.
        width, height = frame_size
        if abs(thumb_w * height / (thumb_h * width) - 1) > _ASPECT_TOLERANCE:
            return None

        x1, y1, x2, y2 = padded_face_bbox(
            (thumb_h, thumb_w), (box[0] * thumb_w, box[1] * thumb_h, box[2] * thumb_w, box[3] * thumb_h),
            padding_ratio)

        # Each side grows on its own, around the face: a narrow one keeps its full height.
        crop_w, crop_h = max(x2 - x1, min_size), max(y2 - y1, min_size)
        x1, y1 = (x1 + x2 - crop_w) // 2, (y1 + y2 - crop_h) // 2
        x1, y1, x2, y2 = max(0, x1), max(0, y1), min(thumb_w, x1 + crop_w), min(thumb_h, y1 + crop_h)

        face_crop = thumb_img.crop((x1, y1, x2, y2))
        face_crop.thumbnail((output_size, output_size), Image.Resampling.LANCZOS)

        buf = BytesIO()
        face_crop.save(buf, format="JPEG", quality=jpeg_quality)
        return buf.getvalue()
    except (OSError, ValueError, TypeError):
        logger.debug("Failed to generate face thumbnail on-the-fly", exc_info=True)
        return None


# At most 8 MiB of source JPEGs plus 64 crops no larger than 256 px per edge.
_cached_face_crop = lru_cache(maxsize=64)(_render_face_crop)


def _get_face_thumbnail_data(face_id: int, user: Optional[CurrentUser]):
    """Read the current crop only from a photo visible to this caller."""
    vis_sql, vis_params = get_visibility_clause(user.user_id if user else None, table_alias='p')
    with get_read_db() as conn:
        face = conn.execute(f"""
            SELECT f.photo_path, f.bbox_x1, f.bbox_y1, f.bbox_x2, f.bbox_y2,
                   f.face_thumbnail, {thumbnail_sql('p')} AS thumbnail,
                   COALESCE(f.manual_width, p.image_width) AS frame_width,
                   COALESCE(f.manual_height, p.image_height) AS frame_height
            FROM faces f
            JOIN photos p ON p.path = f.photo_path
            WHERE f.id = ? AND {vis_sql}
        """, [face_id, *vis_params]).fetchone()

    if not face:
        return None

    if face['face_thumbnail']:
        return face['face_thumbnail']

    if not face['thumbnail']:
        return None

    settings = VIEWER_CONFIG['face_thumbnails']
    # Visibility and current DB crop inputs are read above, even on a cache hit.
    # Oversized inputs render normally without retaining them in the cache.
    try:
        cacheable = len(face['thumbnail']) <= 128 * 1024 and 0 < settings['output_size_px'] <= 256
        render = _cached_face_crop if cacheable else _render_face_crop
        return render(face['thumbnail'], (face['bbox_x1'], face['bbox_y1'], face['bbox_x2'], face['bbox_y2']),
                      (face['frame_width'], face['frame_height']),
                      settings['crop_padding_ratio'], settings['min_crop_size_px'],
                      settings['output_size_px'], settings['jpeg_quality'])
    except (OSError, ValueError, TypeError):
        logger.debug("Failed to generate face thumbnail on-the-fly", exc_info=True)
        return None


@router.get("/face_thumbnail/{face_id}")
def face_thumbnail(
    face_id: int,
    request: Request,
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Return cropped face thumbnail."""
    face_bytes = _get_face_thumbnail_data(face_id, user)
    if face_bytes is None:
        return Response(content="Face not found", status_code=404)
    return _cached_image_response(face_bytes, request)


@router.get("/person_thumbnail/{person_id}")
def person_thumbnail(
    person_id: int,
    request: Request,
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Return a current visible face, preferring the person's chosen representative."""
    vis_sql, vis_params = get_visibility_clause(user.user_id if user else None, table_alias='p')
    with get_read_db() as conn:
        face = conn.execute(f"""
            SELECT f.id FROM persons pe
            JOIN faces f ON f.id=pe.representative_face_id AND f.person_id=pe.id
            JOIN photos p ON p.path=f.photo_path
            WHERE pe.id=? AND {vis_sql}
        """, [person_id, *vis_params]).fetchone()
    if face:
        face_bytes = _get_face_thumbnail_data(face['id'], user)
        if face_bytes:
            return _cached_image_response(face_bytes, request)
    with get_read_db() as conn:
        others = conn.execute(f"""
            SELECT f.id FROM faces f
            JOIN photos p ON p.path=f.photo_path
            JOIN persons pe ON pe.id=f.person_id
            WHERE pe.id=? AND {vis_sql}
            ORDER BY (f.id=pe.representative_face_id) DESC, f.confidence DESC, f.id
            LIMIT ?
        """, [person_id, *vis_params, _PERSON_FACE_TRIES]).fetchall()
    for other in others:
        if face and other['id'] == face['id']:
            continue
        face_bytes = _get_face_thumbnail_data(other['id'], user)
        if face_bytes:
            return _cached_image_response(face_bytes, request)
    return Response(content="Person thumbnail not found", status_code=404)


def _stored_thumbnail_response(path, request, vary_accept=False):
    """Serve the stored thumbnail as a stand-in for an unavailable original."""
    with get_read_db() as conn:
        thumbnail = stored_thumbnail(conn, path)
    if thumbnail:
        return _cached_image_response(thumbnail, request, vary_accept=vary_accept)
    return Response(content="Not found", status_code=404, headers=_private_image_headers(vary_accept=vary_accept))


def _native_file_response(request, disk, media_type, preview_revision, *, vary_accept=False):
    """Serve an original file as-is with private headers, or 304 on a matching ETag.

    Raises OSError when the file cannot be stat'ed.
    """
    headers = _private_image_headers(vary_accept=vary_accept)
    original = FileResponse(disk, media_type=media_type, headers=headers, stat_result=os.stat(disk))
    if preview_revision:
        _bind_preview_etag(original, preview_revision)
    if request.headers.get('if-none-match') == original.headers['etag']:
        return Response(status_code=304, headers={**headers, 'ETag': original.headers['etag']})
    return original


@router.get("/image")
def image(
    request: Request,
    path: str = Query(...),
    fallback: str = Query(""),
    variant: Optional[Literal['raw']] = Query(None, description="'raw': the RAW beside a photo of another format, as Facet shows a RAW"),
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Serve full-size image file (HEIF and most RAW converted to JPEG for the browser).

    A RAW whose stored camera JPEG looks the same in a browser is answered with
    that JPEG unchanged, metadata included.

    With ``fallback=thumbnail`` the stored thumbnail is returned instead of a
    404/500 when the original is unavailable (e.g. an offline volume) or fails to
    convert. The loupe in Scenes/Culling uses this so it degrades to the embedded
    thumbnail rather than going blank.

    ``variant=raw`` shows the RAW beside the photo instead, under the same rule
    as its download: 404 when there is none or this account may not see it.

    ``sequence_kind`` rides along on the visibility query rather than costing a
    second round trip: it selects how a RAW renders (see
    ``utils.image_loading.renders_faithfully``).
    """
    vis_sql, vis_params = get_visibility_clause(user.user_id if user else None)
    with get_read_db() as conn:
        row = conn.execute(
            f"SELECT path, sequence_kind, preview_revision FROM photos WHERE path = ? AND {vis_sql}",
            [path, *vis_params],
        ).fetchone()
    if variant == 'raw' and row:
        return _companion_raw_response(request, row, user)
    return _image_response(request, path, fallback, row, camera_bytes=True)


def _raw_response(request: Request, real_raw: str, row, camera_bytes: bool) -> Response:
    """The camera's JPEG of a RAW, or a conversion (cached to avoid repeated conversion)."""
    jpeg_bytes = _coalesced_full_conversion(
        _convert_raw_cached, real_raw, os.path.getmtime(real_raw), _get_image_jpeg_quality(),
        row['sequence_kind'], row['preview_revision'], camera_bytes)
    return _cached_image_response(jpeg_bytes, request)


def _companion_raw_response(request: Request, row, user: Optional[CurrentUser]) -> Response:
    """The RAW beside a photo of another format, shown the way a RAW in the library is."""
    from api.routers.comparison import _authorized_download_raw

    real_raw = _authorized_download_raw(row['path'], resolve_photo_disk_path(row['path']), user)
    if not real_raw:
        return Response(content="Not found", status_code=404)
    try:
        return _raw_response(request, real_raw, row, camera_bytes=True)
    except (OSError, ValueError, RuntimeError):
        logger.exception("Failed to convert RAW file: %s", real_raw)
        return Response(content="Failed to convert RAW file", status_code=500)


def _image_response(request: Request, path: str, fallback: str, row, *, camera_bytes: bool = False):
    if not row:
        return Response(content="Not found", status_code=404)

    want_fallback = fallback == "thumbnail"
    is_jxl = Path(row['path']).suffix.lower() in KNOWN_JXL_EXTENSIONS

    try:
        real_disk = resolve_photo_disk_path(row['path'])
    except HTTPException:
        if want_fallback:
            return _stored_thumbnail_response(path, request, vary_accept=is_jxl)
        return Response(content="Not found", status_code=404)

    if Path(real_disk).suffix.lower() in RAW_EXTENSIONS:
        try:
            return _raw_response(request, real_disk, row, camera_bytes)
        except (OSError, ValueError, RuntimeError):
            logger.exception("Failed to convert RAW file: %s", real_disk)
            if want_fallback:
                return _stored_thumbnail_response(path, request)
            return Response(content="Failed to convert RAW file", status_code=500)

    # Convert HEIF/HEIC to JPEG for browser compatibility (Firefox lacks native support)
    if Path(real_disk).suffix.lower() in HEIF_EXTENSIONS:
        try:
            mtime = os.path.getmtime(real_disk)
            quality = _get_image_jpeg_quality()
            jpeg_bytes = _coalesced_full_conversion(
                _convert_nonraw_cached, real_disk, mtime, quality, row['preview_revision'])
            return _cached_image_response(jpeg_bytes, request)
        except Exception:
            logger.exception("Failed to convert HEIF file: %s", real_disk)
            if want_fallback:
                return _stored_thumbnail_response(path, request)
            return Response(content="Failed to convert HEIF file", status_code=500)

    is_jxl = Path(real_disk).suffix.lower() in KNOWN_JXL_EXTENSIONS
    if is_jxl and _accepts_jpegxl(request.headers.get('accept', '')):
        # Native viewing preserves the lossless original, colour profile and
        # progressive bitstream. Both representations vary on Accept.
        try:
            return _native_file_response(request, real_disk, 'image/jxl', row['preview_revision'], vary_accept=True)
        except OSError:
            if want_fallback:
                return _stored_thumbnail_response(path, request, vary_accept=True)
            return Response(content="Not found", status_code=404, headers=_private_image_headers(vary_accept=True))

    # Convert TIFF and JPEG XL to JPEG. Native browser formats below keep their original
    # bytes and receive a known media type independent of the OS MIME registry.
    if Path(real_disk).suffix.lower() in TIFF_EXTENSIONS | KNOWN_JXL_EXTENSIONS:
        try:
            mtime = os.path.getmtime(real_disk)
            quality = _get_image_jpeg_quality()
            key = (real_disk, mtime, quality, row['preview_revision'])
            jpeg_bytes = _coalesced_full_conversion(
                _convert_jpegxl_cached if is_jxl else _convert_nonraw_cached, *key, bounded=is_jxl)
            return _cached_image_response(jpeg_bytes, request, vary_accept=is_jxl)
        except Exception:
            logger.exception("Failed to convert TIFF/JPEG XL file: %s", real_disk)
            if want_fallback:
                return _stored_thumbnail_response(path, request, vary_accept=is_jxl)
            return Response(content="Failed to convert TIFF/JPEG XL file", status_code=500)

    try:
        return _native_file_response(request, real_disk,
                                     _BROWSER_IMAGE_MEDIA_TYPES.get(Path(real_disk).suffix.lower()),
                                     row['preview_revision'])
    except OSError:
        return _stored_thumbnail_response(path, request) if want_fallback else Response(status_code=404)
