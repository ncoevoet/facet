"""
Facet utilities package.

Re-exports all public functions and classes for backwards-compatible imports.
"""

import library_telemetry  # noqa: F401  (before any library that reads these variables)
import utils.cpu_limit  # noqa: F401  (before NumPy: it limits the threads of what is loaded after it)

from utils.image_loading import (
    load_image_from_path, load_image_and_thumbnail, load_image_for_face_crop, load_display_image,
    thumbnail_source,
    open_nonraw_image,
    configure_raw_decoding, configure_raw_decode_profile, raw_postprocess_kwargs,
    configure_hdr_pq_tonemap_profile,
    RAW_EXTENSIONS,
)
from utils.image_transforms import (
    generate_photo_thumbnail, crop_face_with_padding, thumbnail_has_signal,
)
from utils.embedding import embedding_to_bytes, bytes_to_embedding
from utils.tags import tags_to_string, string_to_tags, get_tag_params
from utils.detection import (
    detect_silhouette, get_shared_constants,
    DEFAULT_PHOTO_THUMBNAIL_SIZE, DEFAULT_PHOTO_THUMBNAIL_QUALITY,
    DEFAULT_FACE_PADDING_RATIO, DEFAULT_FACE_THUMBNAIL_SIZE,
    DEFAULT_FACE_THUMBNAIL_QUALITY,
)
