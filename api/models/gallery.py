"""Pydantic models for gallery endpoints."""

from pydantic import BaseModel, Field, StringConstraints, field_validator, AfterValidator
from typing import Annotated
from typing import Any, Literal, Optional, Union

from api.models.logical_assets import LogicalReviewState
from api.models.common import SQLITE_MAX_INT, CoercedInt, PaginationEnvelope
from tag_query import TAG_QUERY_JSON_LIMIT, validated_tag_query
from score_presence import SCORE_PRESENCE_JSON_LIMIT, validated_score_presence
from db.keyword_hierarchy import keyword_node_id

TagQuery = Annotated[str, Field(max_length=TAG_QUERY_JSON_LIMIT), AfterValidator(validated_tag_query)]
ScorePresence = Annotated[str, Field(max_length=SCORE_PRESENCE_JSON_LIMIT), AfterValidator(validated_score_presence)]
KeywordBranch = Annotated[str, Field(max_length=36), AfterValidator(keyword_node_id)]


class PhotoPerson(BaseModel):
    id: int
    name: str


class PhotoMetadata(BaseModel):
    """A photo row exactly as the gallery endpoints put it on the wire.

    Every column-backed field carries the SQLite affinity of its column in
    ``db/schema.py``, never the type its name suggests. ``shutter_speed`` is a
    TEXT column that reads back as the string ``'0.0125'``, and the flags are
    0/1 integers because SQLite has no boolean. Declaring either as what it
    means rather than what it is makes Pydantic coerce the value and silently
    change the wire.

    One deliberate exception: affinity is not a constraint, so an
    INTEGER-affinity column can still hand back a REAL or TEXT storage class
    (issue #142). The 20 fields declared ``CoercedInt`` below keep the
    declared *wire* type -- an int, same as always -- by coercing whatever
    SQLite actually stored, rather than changing what the field means.

    The field set is a SUPERSET of everything ``build_photo_select_columns``
    can emit, because ``response_model`` filters: a column absent here is a
    column dropped from the response. ``tests/test_response_models.py`` pins
    that against ``PHOTO_BASE_COLS`` and ``PHOTO_OPTIONAL_COLS``.

    The trailing fields are computed by the handlers rather than selected.
    ``top_picks_score``, ``learned_score``, ``similarity`` and
    ``embedding_similarity`` are conditional -- only the request that sorts
    or filters by them carries them -- so they must stay optional or the
    requests that do not trigger them would 500. ``embedding_similarity`` is
    the raw cosine that `/api/search` gated the result on; it is present only
    when an embedding score was actually computed for that photo (an
    FTS-only or ``scope=text`` hit omits it), and is distinct from
    ``similarity``, which stays the blended embedding/FTS value.
    """

    preview_revision: Optional[str] = None
    # The original this photo was made from, when it is a recorded AI edit (photo_ai_edits).
    ai_edit_of: Optional[str] = None
    filename: Optional[str] = None
    date_taken: Optional[str] = None
    date_added: Optional[str] = None
    camera_model: Optional[str] = None
    lens_model: Optional[str] = None
    iso: CoercedInt = None
    f_stop: Optional[float] = None
    shutter_speed: Optional[str] = None
    focal_length: Optional[float] = None
    focal_length_35mm: Optional[float] = None
    file_size: CoercedInt = None
    exposure_compensation: Optional[float] = None
    flash: CoercedInt = None
    white_balance: CoercedInt = None
    metering_mode: CoercedInt = None
    artist: Optional[str] = None
    copyright: Optional[str] = None
    aesthetic: Optional[float] = None
    face_count: CoercedInt = None
    face_quality: Optional[float] = None
    eye_sharpness: Optional[float] = None
    face_sharpness: Optional[float] = None
    face_ratio: Optional[float] = None
    tech_sharpness: Optional[float] = None
    color_score: Optional[float] = None
    exposure_score: Optional[float] = None
    comp_score: Optional[float] = None
    isolation_bonus: Optional[float] = None
    is_blink: CoercedInt = None
    phash: Optional[str] = None
    is_burst_lead: CoercedInt = None
    aggregate: Optional[float] = None
    category: Optional[str] = None
    image_width: CoercedInt = None
    image_height: CoercedInt = None
    histogram_spread: Optional[float] = None
    mean_luminance: Optional[float] = None
    power_point_score: Optional[float] = None
    shadow_clipped: CoercedInt = None
    highlight_clipped: CoercedInt = None
    is_silhouette: CoercedInt = None
    is_group_portrait: CoercedInt = None
    leading_lines_score: Optional[float] = None
    channel_clip_shadow_pct: Optional[float] = None
    channel_clip_highlight_pct: Optional[float] = None
    face_confidence: Optional[float] = None
    is_monochrome: CoercedInt = None
    mean_saturation: Optional[float] = None
    dynamic_range_stops: Optional[float] = None
    noise_sigma: Optional[float] = None
    contrast_score: Optional[float] = None
    tags: Optional[str] = None
    composition_pattern: Optional[str] = None
    quality_score: Optional[float] = None
    topiq_score: Optional[float] = None
    aesthetic_iaa: Optional[float] = None
    face_quality_iqa: Optional[float] = None
    liqe_score: Optional[float] = None
    qrealign_score: Optional[float] = None
    aesthetic_v25: Optional[float] = None
    deqa_score: Optional[float] = None
    subject_sharpness: Optional[float] = None
    subject_prominence: Optional[float] = None
    subject_placement: Optional[float] = None
    bg_separation: Optional[float] = None
    star_rating: CoercedInt = None
    is_favorite: CoercedInt = None
    is_rejected: CoercedInt = None
    is_kept: CoercedInt = None
    duplicate_group_id: CoercedInt = None
    is_duplicate_lead: CoercedInt = None
    burst_group_id: CoercedInt = None
    caption: Optional[str] = None
    caption_translated: Optional[str] = None
    gps_latitude: Optional[float] = None
    gps_longitude: Optional[float] = None
    date_manually_set: CoercedInt = None
    # The camera's own capture time and the hand correction, corrected - camera, as text
    # (``+3m``, ``-9h41m``) and in seconds (db/camera_dates.py). Not corrected:
    # date_taken_camera = date_taken and both corrections are null. Corrected: date_taken is
    # the corrected time; date_taken_camera is null when the camera time was never recorded
    # (a correction older than the record). A photo with date_manually_set 0 counts as
    # corrected when its date_taken is an earlier correction that was read back from the file.
    # All local walltimes, zone unknown.
    date_taken_camera: Optional[str] = None
    time_correction: Optional[str] = None
    time_correction_seconds: Optional[int] = None
    gps_manually_set: CoercedInt = None
    dominant_hue: Optional[float] = None
    color_temp: Optional[str] = None
    # Same-stem RAW beside a JPEG/HEIF: its file name, '' = none, NULL = unknown.
    raw_companion: Optional[str] = None  # the file name; 'yes' in place of it with several accounts
    form_symmetry: Optional[float] = None
    form_balance: Optional[float] = None
    form_edge_entropy: Optional[float] = None
    form_fractal: Optional[float] = None
    color_harmony: Optional[float] = None
    narrative_moment: Optional[str] = None
    narrative_moment_confidence: Optional[float] = None
    junk_kind: Optional[str] = None
    sequence_group_id: CoercedInt = None
    sequence_kind: Optional[str] = None
    sequence_ev_offset: Optional[float] = None
    image_aspect: Optional[float] = None
    sequence_override: Optional[str] = None
    sequence_override_pending: CoercedInt = None
    # 'trashed' | 'moved' | 'missing' once the file left disk (photo_file_state); NULL while it is there.
    file_state: Optional[Literal['trashed', 'moved', 'missing']] = None
    # Only `GET /api/photo` fills it: the manual category correction (photo_scoring_overrides).
    category_override: Optional[str] = None
    date_formatted: Optional[str] = None
    tags_list: list[str] = []
    manual_tags: list[str] = []
    album_tags: list[str] = []
    persons: list[PhotoPerson] = []
    unassigned_faces: CoercedInt = None
    top_picks_score: Optional[float] = None
    learned_score: Optional[float] = None
    similarity: Optional[float] = None
    embedding_similarity: Optional[float] = None
    stack_id: Optional[str] = None
    stack_count: Optional[int] = None
    stack_total_count: Optional[int] = None
    stack_revision: Optional[int] = None

    model_config = {'from_attributes': True}


class PhotoAssessmentStates(BaseModel):
    """Explicit reasons backed by receipts for the current stored scan."""

    face_quality_iqa: Optional[Literal['not_applicable']] = None


class Photo(PhotoMetadata):
    """Authenticated catalog photo identity and metadata."""

    path: str
    logical_review: Optional[LogicalReviewState] = None
    # Only explicit current-scan receipts support a missing-score reason.
    assessment_states: Optional[PhotoAssessmentStates] = None


class SharedPhoto(PhotoMetadata):
    """Public album asset metadata, with no native filesystem path."""

    asset_id: str


class HiddenSummary(BaseModel):
    """How many rows the gallery's hide toggles removed from this page's count."""

    total: int
    blinks: int
    bursts: int
    duplicates: int
    brackets: int
    panoramas: int
    # Frames `hide_rejected` removes from an opened set; 0 outside a set scope.
    rejected: int = 0


class PhotosResponse(PaginationEnvelope):
    """The gallery listing.

    Both ``total`` and ``total_pages`` are on the wire: the gallery store reads
    ``total``, junk-sweep reads ``total_pages``. Neither may be dropped.
    """

    photos: list[Photo]
    photo_total: Optional[int] = None
    sort_col: str
    hidden_summary: Optional[HiddenSummary] = None


class ReviewProgressResponse(BaseModel):
    """Mutually exclusive decisions across the complete visible review scope."""

    total: int
    undecided: int
    kept: int
    rejected: int


class PhotoCountResponse(BaseModel):
    """How many rows the current gallery view holds, ignoring pagination.

    What the client needs to render "select all N photos" without fetching a
    single page of rows: the gallery paginates at
    ``pagination.default_per_page``, so before this endpoint the only count the
    client could act on was the one it had scrolled to.
    """

    total: int


class PhotoPathsResponse(BaseModel):
    """Every path in the current gallery view, in no particular order.

    Unsorted on purpose: the client turns it into a Set, so the order carries
    no information and an ORDER BY would only cost a sort over the whole view.
    ``total`` is ``len(paths)`` rather than a cached count, so the two can
    never disagree.

    Bounded, not truncated: a view over the endpoint's ``_VIEW_PATHS_MAX`` cap
    is refused with a 412 instead of returning a partial list, so ``paths``
    here is always the WHOLE view. The count-only ``PhotoCountResponse`` is
    what answers for a larger one.
    """

    total: int
    paths: list[str]


class SimilarPhotosResponse(BaseModel):
    """One page of ``GET /api/similar_photos/{path}``.

    ``similar`` holds basic match rows, or full ``Photo`` rows plus
    ``similarity`` under ``full=1``. ``total`` and ``has_more`` describe the
    whole thresholded match set in visual mode; color and person modes rank
    at most the top 500 matches, so they describe that capped ranking. ``message`` is a
    machine code (translated by the client), present only when the source
    photo cannot be compared at all.
    """

    source: str
    mode: Literal['visual', 'color', 'person']
    similar: list[dict[str, Any]]
    total: int
    has_more: bool
    message: Optional[Literal['no_visual_features', 'no_histogram', 'no_faces']] = None


# --- Gallery query parameters ---

PERSON_FILTER_LIMIT = 200


def person_filter_ids(value: str) -> list[int]:
    if not isinstance(value, str) or len(value) > 4096:
        raise ValueError('Invalid person group')
    if not value:
        return []
    ids = list(dict.fromkeys(int(part.strip()) for part in value.split(',')))
    if len(ids) > PERSON_FILTER_LIMIT or any(pid <= 0 or pid > SQLITE_MAX_INT for pid in ids):
        raise ValueError('Person group needs at most 200 positive integer IDs')
    return ids


class GalleryParams(BaseModel):
    """Typed gallery filter parameters.

    All fields default to empty string to match current behavior where
    unset params are treated as empty strings by _build_gallery_where.
    """
    page: int = 1
    per_page: int = Field(default=64, ge=1, le=500)
    sort: str = ''
    dir: str = ''
    camera: str = ''
    lens: str = ''
    quality: str = ''
    type: str = ''
    hide_blinks: str = '0'
    hide_bursts: str = '0'
    hide_duplicates: str = '0'
    hide_brackets: str = '0'
    hide_panoramas: str = '0'
    burst_only: str = ''
    no_blink: str = ''
    # Positive "only X" filters, the counterpart of the hide toggles above.
    # duplicates_only keeps every member of a duplicate group, leads included.
    blinks_only: str = ''
    duplicates_only: str = ''
    search: str = ''
    tag: str = ''
    tag_groups: TagQuery = ''
    keyword_branch: KeywordBranch = ''  # Direct assignments to this node or descendants, not inherited assignments.
    person: str = Field(default='', max_length=4096)
    person_match: Literal['all', 'any'] = 'all'

    @field_validator('person')
    @classmethod
    def valid_person_group(cls, value: str) -> str:
        person_filter_ids(value)
        return value

    # Score ranges
    score_presence: ScorePresence = ''
    min_score: str = ''
    max_score: str = ''
    min_aesthetic: str = ''
    max_aesthetic: str = ''
    min_sharpness: str = ''
    max_sharpness: str = ''
    min_exposure: str = ''
    max_exposure: str = ''
    min_face_count: str = ''
    max_face_count: str = ''
    min_face_ratio: str = ''
    max_face_ratio: str = ''
    min_face_quality: str = ''
    max_face_quality: str = ''
    min_eye_sharpness: str = ''
    max_eye_sharpness: str = ''
    min_face_sharpness: str = ''
    max_face_sharpness: str = ''
    min_face_confidence: str = ''
    max_face_confidence: str = ''
    # EXIF ranges
    min_iso: str = ''
    max_iso: str = ''
    min_aperture: str = ''
    max_aperture: str = ''
    min_focal_length: str = ''
    max_focal_length: str = ''
    # Date filters
    date_from: str = ''
    date_to: str = ''
    no_capture_date: str = ''  # NULL or blank stored capture date, not scan/import time
    # Content flags
    is_monochrome: str = ''
    manual_faces_need_review: str = ''
    faces_need_names: str = ''
    category: str = ''
    narrative_moment: str = ''
    junk_kind: str = ''         # exact kind, or 'any' for any junk
    sequence_override: str = '' # any | suppressed | forced (pending panorama corrections)
    # Color facet (opt-in extraction, always-on filter)
    color_temp: str = ''        # warm | cool | neutral
    hue_bucket: str = ''        # red | orange | yellow | green | cyan | blue | purple | magenta
    # File type from the path's extension: comma-separated jpeg | raw | heif | other.
    file_type: str = ''
    # Same-stem RAW beside a JPEG/HEIF: yes | no. NULL (unknown) matches neither.
    raw_companion: str = ''
    # Quality tier (on-the-fly, derived from aggregate thresholds; no schema column)
    quality_tier: str = ''      # excellent | good | fair | poor
    min_aggregate: str = ''
    is_silhouette: str = ''
    require_tags: str = ''
    album_tags: str = ''        # comma list; a photo must carry every one (album pull-downs: set, photographer)
    exclude_tags: str = ''
    exclude_art: str = ''
    top_picks_filter: str = ''
    # Preferences
    min_rating: str = ''
    favorites_only: str = ''
    hide_rejected: str = ''
    show_rejected: str = ''
    review_status: Literal['', 'undecided', 'kept', 'rejected'] = ''
    # '' shows photos on disk; 'gone' only those Facet trashed or moved or that are confirmed missing; 'all' both
    file_state: Literal['', 'gone', 'all'] = ''
    # Extended scores
    min_dynamic_range: str = ''
    max_dynamic_range: str = ''
    min_contrast: str = ''
    max_contrast: str = ''
    min_noise: str = ''
    max_noise: str = ''
    min_color: str = ''
    max_color: str = ''
    min_composition: str = ''
    max_composition: str = ''
    min_isolation: str = ''
    max_isolation: str = ''
    min_luminance: str = ''
    max_luminance: str = ''
    min_histogram_spread: str = ''
    max_histogram_spread: str = ''
    # Per-channel clipping (percent of pixels, worst of R/G/B). A row that was
    # never measured is NULL and is excluded by either bound -- unknown is not
    # clean, so it must not answer a "show me clipped photos" filter either way.
    min_channel_clip_shadow: str = ''
    max_channel_clip_shadow: str = ''
    min_channel_clip_highlight: str = ''
    max_channel_clip_highlight: str = ''
    min_power_point: str = ''
    max_power_point: str = ''
    min_leading_lines: str = ''
    max_leading_lines: str = ''
    min_quality_score: str = ''
    max_quality_score: str = ''
    min_saturation: str = ''
    max_saturation: str = ''
    min_star_rating: str = ''
    max_star_rating: str = ''
    min_topiq: str = ''
    max_topiq: str = ''
    composition_pattern: str = ''
    album_id: str = ''
    # GPS
    no_gps: str = ''
    gps_lat: str = ''
    gps_lng: str = ''
    gps_radius_km: str = ''
    # Supplementary IQA
    min_aesthetic_iaa: str = ''
    max_aesthetic_iaa: str = ''
    min_face_quality_iqa: str = ''
    max_face_quality_iqa: str = ''
    min_liqe: str = ''
    max_liqe: str = ''
    # Extended IQA tier (config-gated; columns NULL unless iqa_extended is enabled)
    min_qrealign: str = ''
    max_qrealign: str = ''
    min_aesthetic_v25: str = ''
    max_aesthetic_v25: str = ''
    min_deqa: str = ''
    max_deqa: str = ''
    # Saliency
    min_subject_sharpness: str = ''
    max_subject_sharpness: str = ''
    min_subject_prominence: str = ''
    max_subject_prominence: str = ''
    min_subject_placement: str = ''
    max_subject_placement: str = ''
    min_bg_separation: str = ''
    max_bg_separation: str = ''
    # Narrative moment confidence (posterior 0..1)
    min_moment_confidence: str = ''
    max_moment_confidence: str = ''
    # Path
    path_prefix: str = ''
    # Set scope (photo-detail "open this set in the gallery"). Ephemeral: never
    # round-tripped through the URL, because sequence_group_id is renumbered
    # from 1 on every detection pass -- see gallery-filters.util.ts.
    sequence_group_id: str = ''
    sequence_kind: str = ''
    burst_group_id: str = ''
    duplicate_group_id: str = ''
    # Display grouping never narrows the underlying action/selection scope.
    collapse_stacks: Literal['', '0', '1', 'true', 'false'] = '1'
    stack_id: Annotated[str, StringConstraints(pattern=r'^$|^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$')] = ''

    model_config = {'extra': 'ignore'}


# Gallery filter keys a body may carry in place of a query string: every GalleryParams
# field plus the two aliases the client sends (``person_id`` for ``person``,
# ``sort_direction`` for ``dir``). One definition for by_paths and the selection target.
GALLERY_FILTER_ALIASES = frozenset({'person_id', 'sort_direction'})
# The paging and ordering keys: meaningless when the caller names the rows itself.
GALLERY_PAGING_KEYS = frozenset({'page', 'per_page', 'sort', 'sort_direction', 'dir'})
BY_PATHS_MAX = 500
BY_PATHS_MISSING_CAP = 200


def gallery_filter_keys() -> frozenset[str]:
    return frozenset(GalleryParams.model_fields) | GALLERY_FILTER_ALIASES


def query_value(value: Any) -> str:
    """A filter value as the gallery's query string carries it: booleans as '1'/'0', the rest str()."""
    if isinstance(value, bool):
        return "1" if value else "0"
    return str(value)


class PhotosByPathsRequest(BaseModel):
    """Photos named by path, optionally narrowed by the gallery's filters."""
    paths: list[Annotated[str, StringConstraints(min_length=1, max_length=4096)]] = Field(
        min_length=1, max_length=BY_PATHS_MAX)
    filters: dict[str, Union[str, int, float, bool]] = {}


class PhotosByPathsResponse(BaseModel):
    """Rows in the REQUESTED order; ``missing`` lists (up to 200) requested paths that are
    invisible, unknown or filtered out."""
    photos: list[Photo]
    total: int
    missing: list[str]
