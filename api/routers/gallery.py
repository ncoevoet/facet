"""
Gallery router — photo listing, type counts, similar photos.

"""

import json
import asyncio
import logging
import math
import re
import sqlite3
import unicodedata
from typing import NoReturn, Optional, Any
from urllib.parse import urlparse
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import ValidationError

from api.auth import CurrentUser, get_optional_user, require_authenticated
from api import database as _database
from api import stack_gallery
from api.change_token import db_change_token
from api.config import VIEWER_CONFIG, _FULL_CONFIG, cull_allow_trash, config_number
from api.database import get_async_db, get_db
from api.model_cache import AcceleratorBusy
from api.models.gallery import (
    BY_PATHS_MISSING_CAP, GALLERY_PAGING_KEYS, GalleryParams, Photo, PhotoCountResponse,
    PhotoPathsResponse, PhotosByPathsRequest, PhotosByPathsResponse, PhotosResponse,
    ReviewProgressResponse, SimilarPhotosResponse, gallery_filter_keys, person_filter_ids, query_value,
)
from api.models.discovery import PhotoSetResponse, PhotoTypeCountsResponse, ViewerConfigResponse
from api.models.provenance import PhotoProvenance
from api.models.related_files import RelatedFilesResponse
from db.file_state import gone_sql, on_disk_sql
from api.db_helpers import (
    is_file_state_available,
    CAPTURE_DATE_MISSING_SQL,
    get_existing_columns, get_cached_count_async,
    get_cached_hidden_aggregates_async, snapshot_count_token, _add_tag_filter, _add_tag_groups,
    get_art_tags_from_config, build_hide_clauses, _manual_tag_match_key,
    hide_toggle_params,
    split_photo_tags, attach_person_data_async, sanitize_float_values, SEARCH_MODEL_BUSY,
    get_visibility_clause, get_photos_from_clause, get_preference_columns,
    build_photo_select_columns, album_filter_clause, folder_filter_clause,
    format_date, to_exif_date, paginate, person_unnamed_clause,
)
from api.routers.search import RELEVANCE_CLAUSE, RELEVANCE_FROM, semantic_candidates
from api.page_query import expanded_order_by, page_builder, page_order_by, plan_page
from api.top_picks import get_top_picks_score_sql, get_top_picks_threshold, with_top_picks_alias
from api.types import (
    VALID_SORT_COLS, TYPE_FILTERS, normalize_params, get_photo_types,
    JUNK_ANY, JUNK_NOT_JUNK,
    SEQUENCE_OVERRIDE_FORCED, SEQUENCE_OVERRIDE_SUPPRESSED, SEQUENCE_OVERRIDE_VALUES,
)
from metric_columns import SCORE_RANGE_COLUMNS
from score_presence import score_presence_policies
from api.visual_similarity import find_visual_page, iter_batches, ranking_for
from db.ai_edits import attach_ai_edit_sources_async
from db.camera_dates import attach_capture_times_async
from db.preview_versions import attach_preview_versions_async
from db.metadata_provenance import photo_provenance
from api.related_files import related_files
from api.shared_assets import CAPTURE_EDIT_FIELDS
from utils.file_types import file_type_clause, parse_file_types, raw_companion_clause
from utils.histogram import HISTOGRAM_BLOB_SIZE, LEGACY_HISTOGRAM_BLOB_SIZE, unpack_histogram, unpack_histograms
from utils.sequence import BRACKET as BRACKET_KIND

try:
    import send2trash  # noqa: F401
    HAS_SEND2TRASH = True
except ImportError:
    HAS_SEND2TRASH = False

router = APIRouter(tags=["gallery"])
logger = logging.getLogger(__name__)


@router.get('/api/photo/related_files', response_model=RelatedFilesResponse)
def api_photo_related_files(
    path: str = Query(...),
    token: str | None = Query(None),
    user: CurrentUser = Depends(require_authenticated),
):
    """Inspect authorized physical candidates without exposing paths or writing files."""
    if token is not None:
        raise HTTPException(404, 'Photo not found')
    visibility, params = get_visibility_clause(user.user_id)
    try:
        with get_db() as conn:
            conn.execute('BEGIN')
            if not conn.execute(f'SELECT 1 FROM photos WHERE path=? AND {visibility}', [path, *params]).fetchone():
                raise HTTPException(404, 'Photo not found')
            return related_files(conn, path, user.user_id)
    except sqlite3.Error:
        logger.exception('Failed to inspect related files')
        raise HTTPException(503, 'Related files could not be read') from None


@router.get('/api/photo/provenance', response_model=PhotoProvenance)
def api_photo_provenance(
    path: str = Query(...),
    token: str | None = Query(None),
    user: CurrentUser = Depends(require_authenticated),
):
    """Current own review receipts and shared manual-tag origin, not history.

    A synchronous route keeps SQLite work off the async request loop. Never
    expose sidecar paths, tag creator IDs, or provenance through share tokens.
    """
    if token is not None:
        raise HTTPException(404, 'Photo not found')
    source, source_params = get_photos_from_clause(user.user_id)
    visibility, visibility_params = get_visibility_clause(user.user_id)
    preferences = get_preference_columns(user.user_id)
    columns = [f'{expression} AS {field}' for field, expression in preferences.items()]
    columns += ['photos.date_manually_set', 'photos.gps_manually_set']
    try:
        with get_db() as conn:
            conn.execute('BEGIN')
            row = conn.execute(
                f"SELECT {','.join(columns)} FROM {source} WHERE photos.path=? AND {visibility}",
                [*source_params, path, *visibility_params],
            ).fetchone()
            if row is None:
                raise HTTPException(404, 'Photo not found')
            personal = source != 'photos'
            return photo_provenance(conn, path, review_user_id=user.user_id if personal else None,
                                    values=row, personal=personal)
    except sqlite3.Error:
        logger.exception('Failed to read photo provenance')
        raise HTTPException(503, 'Metadata sources could not be read') from None



# Hue-bucket name -> [start_deg, end_deg) half-open ranges over dominant_hue (0-360).
# Eight perceptual buckets; 'red' wraps the 0/360 boundary so it is matched with OR.
HUE_BUCKETS = {
    'red': [(0.0, 15.0), (345.0, 360.0)],
    'orange': [(15.0, 45.0)],
    'yellow': [(45.0, 70.0)],
    'green': [(70.0, 165.0)],
    'cyan': [(165.0, 195.0)],
    'blue': [(195.0, 255.0)],
    'purple': [(255.0, 300.0)],
    'magenta': [(300.0, 345.0)],
}


def bucket_for_hue(hue):
    """Return the hue-bucket name containing ``hue`` (degrees), or ``None``.

    Single source of truth for hue-bucket membership (half-open ranges
    ``[lo, hi)``) shared by the gallery colour filter and the ``/colors`` facet
    counts, so the two can never disagree on a boundary.
    """
    for name, ranges in HUE_BUCKETS.items():
        if any(lo <= hue < hi for lo, hi in ranges):
            return name
    return None


COLOR_TEMPS = ('warm', 'cool', 'neutral')

# Quality tiers map a fraction of the aggregate (0-10) scale onto the configured
# quality_thresholds (good/great/excellent/best). Bands are computed on the fly
# in SQL, so no new column is needed.
QUALITY_TIERS = ('excellent', 'good', 'fair', 'poor')


def _fts5_query_from(term: str) -> Optional[str]:
    """Quote Unicode word prefixes, keeping punctuation as token boundaries.

    Preserve Unicode letters, numbers and private-use characters as tokens. Combining marks continue an existing token. Operators remain
    quoted literals rather than executable FTS syntax.
    """
    tokens: list[str] = []
    current: list[str] = []
    for character in term:
        category = unicodedata.category(character)
        if category[0] in ('L', 'N') or category == 'Co' or (category[0] == 'M' and current):
            current.append(character)
        elif current:
            tokens.append(''.join(current))
            current = []
    if current:
        tokens.append(''.join(current))
    return ' '.join(f'"{token}"*' for token in tokens) if tokens else None


def _membership(outer: str, key: str, source: str, condition: str, correlated: bool) -> str:
    """``outer`` is among ``source``'s ``key`` values that meet ``condition``.

    The uncorrelated form, ``outer IN (SELECT key ...)``, resolves the subquery
    once and suits a library-wide scan. The correlated form, ``EXISTS (... key =
    outer ...)``, probes ``source`` by its index for each outer row, which is the
    fast one when the outer query is pinned to a single photo: the ``IN`` form
    would build the whole match list to test one row.
    """
    if correlated:
        return f"EXISTS (SELECT 1 FROM {source} WHERE {key} = {outer} AND {condition})"
    return f"{outer} IN (SELECT {key} FROM {source} WHERE {condition})"


def _add_album_tags_filter(where_clauses, sql_params, album_tags: str, conn, include_manual=True, *, correlated=False):
    """Narrow to photos that carry EVERY listed album tag (an album's Set and Photographer pull-downs).

    ``require_tags`` matches any one of its tags, so it cannot combine a set with a
    photographer. A tag that is not marked as an album tag matches nothing. Neither does
    a share-link request (``include_manual=False``): it must not probe private manual
    tags, and ignoring the filter would show more than it asked for. ``correlated`` is
    for a query pinned to one photo; see ``_membership``.
    """
    from api.db_helpers import is_album_tags_available, is_manual_tags_available
    tags = [t.strip() for t in album_tags.split(',') if t.strip()]
    if not tags:
        return
    if not include_manual or not is_manual_tags_available(conn) or not is_album_tags_available(conn):
        where_clauses.append("0")
        return
    for tag in tags:
        where_clauses.append(_membership(
            'photos.path', 'm.photo_path', 'photo_manual_tags m JOIN album_tags a ON a.tag = m.tag', 'm.tag = ?', correlated))
        sql_params.append(_manual_tag_match_key(tag))


def _apply_search_filter(where_clauses, sql_params, term: str, conn, include_manual=True, *, correlated=False):
    """Apply the gallery free-text search filter.

    Prefers a single ``photos_fts MATCH`` query over the covering FTS5
    schema (filename + caption + caption_translated + tags + camera_model +
    lens_model + category), OR'd with a person-name LIKE so face-tagged
    person searches still work. Falls back to the legacy LIKE OR-chain if
    the FTS5 table is missing (older DB without rebuild).

    Both branches also match the user's manual tags (``photo_manual_tags``) and
    the labels of user-marked objects (``photo_objects``), neither of which is in
    the FTS index, via companion ``IN`` subqueries; ``include_manual=False``
    (share-link requests) leaves both out.

    ``correlated=True`` writes the same predicates as correlated ``EXISTS``
    probes, for a query already restricted to one photo (smart-album membership
    of a single path); see ``_membership``.
    """
    from db.fts import has_fts_table
    from api.db_helpers import is_manual_tags_available, is_photo_objects_available

    use_manual = include_manual and is_manual_tags_available(conn)
    manual_clause = _membership("photos.path", "photo_manual_tags.photo_path", "photo_manual_tags",
                                "photo_manual_tags.tag LIKE ? ESCAPE '\\'", correlated)
    use_objects = include_manual and is_photo_objects_available(conn)
    object_clause = _membership("photos.path", "photo_objects.photo_path", "photo_objects",
                                "photo_objects.label LIKE ? ESCAPE '\\'", correlated)

    fts_query = _fts5_query_from(term)

    if fts_query and has_fts_table(conn):
        person_like = "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        # IN-subquery rather than EXISTS per row for a library-wide scan: the
        # persons.name LIKE scan runs once on the small persons table (a few
        # thousand rows) instead of N times against the photos table. On a
        # no-match query this collapses the worst-case from ~580 ms to ~2 ms.
        where_clauses.append(
            "("
            + _membership("photos.rowid", "photos_fts.rowid", "photos_fts", "photos_fts MATCH ?", correlated)
            + " OR "
            + _membership("photos.path", "f.photo_path", "faces f JOIN persons p ON f.person_id = p.id",
                          "p.name LIKE ? ESCAPE '\\'", correlated)
            + (f" OR {manual_clause}" if use_manual else "")
            + (f" OR {object_clause}" if use_objects else "")
            + ")"
        )
        sql_params.extend([fts_query, person_like])
        if use_manual:
            sql_params.append(person_like)
        if use_objects:
            sql_params.append(person_like)
        return

    escaped_term = term.replace('%', '\\%').replace('_', '\\_')
    search_clauses = [
        "filename LIKE ? ESCAPE '\\'",
        "camera_model LIKE ? ESCAPE '\\'",
        "lens_model LIKE ? ESCAPE '\\'",
        "category LIKE ? ESCAPE '\\'",
    ]
    search_params = [f"%{escaped_term}%"] * 4

    from api.db_helpers import is_photo_tags_available
    if is_photo_tags_available(conn):
        search_clauses.append(
            "EXISTS (SELECT 1 FROM photo_tags WHERE photo_path = photos.path "
            "AND tag LIKE ? ESCAPE '\\')"
        )
    else:
        search_clauses.append("tags LIKE ? ESCAPE '\\'")
    search_params.append(f"%{escaped_term}%")

    if use_manual:
        search_clauses.append(manual_clause)
        search_params.append(f"%{escaped_term}%")
    if use_objects:
        search_clauses.append(object_clause)
        search_params.append(f"%{escaped_term}%")

    existing_cols = get_existing_columns(conn)
    if 'caption' in existing_cols:
        search_clauses.append("caption LIKE ? ESCAPE '\\'")
        search_params.append(f"%{escaped_term}%")
    if 'caption_translated' in existing_cols:
        search_clauses.append("caption_translated LIKE ? ESCAPE '\\'")
        search_params.append(f"%{escaped_term}%")

    search_clauses.append(
        "EXISTS (SELECT 1 FROM faces f JOIN persons p ON f.person_id = p.id "
        "WHERE f.photo_path = photos.path AND p.name LIKE ? ESCAPE '\\')"
    )
    search_params.append(f"%{escaped_term}%")

    where_clauses.append(f"({' OR '.join(search_clauses)})")
    sql_params.extend(search_params)


def _add_range_filter(where_clauses, sql_params, params, column, min_key, max_key, is_float=True):
    """Add min/max range filter for a numeric column."""
    min_val = params.get(min_key, '')
    max_val = params.get(max_key, '')
    if min_val:
        try:
            val = float(min_val) if is_float else int(min_val)
            where_clauses.append(f"{column} >= ?")
            sql_params.append(val)
        except ValueError:
            pass
    if max_val:
        try:
            val = float(max_val) if is_float else int(max_val)
            where_clauses.append(f"{column} <= ?")
            sql_params.append(val)
        except ValueError:
            pass


def _apply_text_filters(where_clauses, sql_params, params, conn, include_manual=True, *, hierarchy_available=None, correlated_search=False):
    """Apply camera, lens, search, tag, composition, person, category filters."""
    if params.get('camera'):
        where_clauses.append("camera_model = ?")
        sql_params.append(params['camera'])
    if params.get('lens'):
        clean_search = params['lens'].split('\ufffd')[0].strip()
        where_clauses.append("lens_model LIKE ?")
        sql_params.append(f"{clean_search}%")

    if params.get('search'):
        _apply_search_filter(where_clauses, sql_params, params['search'], conn, include_manual=include_manual,
                             correlated=correlated_search)

    if params.get('album_tags'):
        _add_album_tags_filter(where_clauses, sql_params, params['album_tags'], conn, include_manual,
                               correlated=correlated_search)

    _add_tag_filter(
        where_clauses, sql_params,
        tag=params.get('tag'),
        require_tags=params.get('require_tags'),
        exclude_tags=params.get('exclude_tags'),
        exclude_art_tags=get_art_tags_from_config() if params.get('exclude_art') == '1' else None,
        conn=conn,
        include_manual=include_manual,
    )

    _add_tag_groups(where_clauses, sql_params, params.get('tag_groups', ''), conn, include_manual=include_manual)

    if 'keyword_branch' in params and params['keyword_branch'] != '':
        from db.keyword_hierarchy import HierarchyError, keyword_node_id
        try:
            branch = keyword_node_id(params['keyword_branch'])
        except HierarchyError:
            branch = None
        if hierarchy_available is None and isinstance(conn, sqlite3.Connection):
            hierarchy_available = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='photo_keyword_nodes'").fetchone() is not None
        if not include_manual or not branch or hierarchy_available is not True:
            where_clauses.append('0=1')
        else:
            # UNION deduplicates IDs and terminates even on a damaged cycle.
            where_clauses.append('photos.path IN (WITH RECURSIVE branch(id) AS ('
                                 'SELECT id FROM keyword_nodes WHERE id=? UNION '
                                 'SELECT n.id FROM keyword_nodes n JOIN branch ON n.parent_id=branch.id) '
                                 'SELECT a.photo_path FROM photo_keyword_nodes a '
                                 'WHERE a.node_id IN (SELECT id FROM branch))')
            sql_params.append(branch)

    if params.get('composition_pattern'):
        where_clauses.append("composition_pattern = ?")
        sql_params.append(params['composition_pattern'])

    person_mode = params.get('person_match') or 'all'
    people = params.get('person')
    if person_mode not in ('all', 'any'):
        # Raw smart-album consumers also reach this builder without a model.
        where_clauses.append('0=1')
    elif people:
        try:
            person_ids = person_filter_ids(people)
        except (ValueError, TypeError):
            where_clauses.append('0=1')
        else:
            # LIMIT 1, here and below: SQLite 3.51.0 otherwise counts a photo once per matching face, among the
            # rows an OFFSET skips too, so that later pages repeat photos and leave others out.
            if person_mode == 'any':
                placeholders = ','.join('?' for _ in person_ids)
                where_clauses.append(
                    f"EXISTS (SELECT 1 FROM faces WHERE photo_path = photos.path AND person_id IN ({placeholders}) LIMIT 1)")
                sql_params.extend(person_ids)
            else:
                for pid in person_ids:
                    where_clauses.append("EXISTS (SELECT 1 FROM faces WHERE photo_path = photos.path AND person_id = ? LIMIT 1)")
                    sql_params.append(pid)

    if params.get('faces_need_names') in ('1', 'true'):
        from db.schema import person_not_hidden_clause
        where_clauses.append(
            'EXISTS (SELECT 1 FROM faces f LEFT JOIN persons p ON p.id=f.person_id '
            'WHERE f.photo_path=photos.path AND (f.person_id IS NULL OR '
            f"(p.id IS NOT NULL AND {person_not_hidden_clause('p')} AND {person_unnamed_clause('p')})))")

    if params.get('manual_faces_need_review') in ('1', 'true'):
        where_clauses.append(
            'EXISTS (SELECT 1 FROM faces WHERE photo_path=photos.path '
            'AND is_manual=1 AND manual_review_required=1 LIMIT 1)')

    if params.get('is_monochrome') == '1':
        where_clauses.append("is_monochrome = 1")

    if params.get('category'):
        where_clauses.append("category = ?")
        sql_params.append(params['category'])

    if params.get('narrative_moment'):
        where_clauses.append("narrative_moment = ?")
        sql_params.append(params['narrative_moment'])

    if params.get('junk_kind'):
        if params['junk_kind'] == JUNK_ANY:
            where_clauses.append("junk_kind IS NOT NULL AND junk_kind != ?")
            sql_params.append(JUNK_NOT_JUNK)
        else:
            where_clauses.append("junk_kind = ?")
            sql_params.append(params['junk_kind'])

    _apply_sequence_override_filter(where_clauses, params)

    if params.get('is_silhouette') == '1':
        where_clauses.append("is_silhouette = 1")


def _apply_sequence_override_filter(where_clauses, params):
    """Narrow the view to photos carrying a pending panorama correction.

    A correction is invisible in the labels until the next detection run
    rewrites them, so without this the only way to find what is still waiting on
    that run is to remember it. Keyed on the override table rather than on
    ``sequence_kind``: a forced set has no ``sequence_kind`` at all until that
    run, which is precisely the case worth listing.
    """
    value = params.get('sequence_override')
    if value not in SEQUENCE_OVERRIDE_VALUES:
        return
    kind_sql = ''
    if value == SEQUENCE_OVERRIDE_SUPPRESSED:
        kind_sql = ' AND o.sequence_kind IS NULL'
    elif value == SEQUENCE_OVERRIDE_FORCED:
        kind_sql = ' AND o.sequence_kind IS NOT NULL'
    # Uncorrelated ``IN`` rather than a correlated ``EXISTS``: the correlated
    # form makes SQLite scan every photo and probe the override table per row,
    # measured at 195ms against 0ms on a 126k library, for a list that is a
    # handful of rows long.
    where_clauses.append(
        "photos.path IN (SELECT o.photo_path FROM photo_sequence_overrides o "
        f"WHERE 1=1{kind_sql})")


def _active_set_scope(params):
    """The (kind, group_id) of the set-scope filter in `params`, or (None, None).

    Priority mirrors `GET /api/photo/set`: sequence, then burst, then
    duplicate. Ephemeral -- see `sequence_group_id` on `GalleryParams` --
    so this is read straight from the request params, never the URL.
    """
    sequence_kind = params.get('sequence_kind')
    sequence_group_id = params.get('sequence_group_id')
    if sequence_kind and sequence_group_id:
        return sequence_kind, sequence_group_id
    burst_group_id = params.get('burst_group_id')
    if burst_group_id:
        return 'burst', burst_group_id
    duplicate_group_id = params.get('duplicate_group_id')
    if duplicate_group_id:
        return 'duplicate', duplicate_group_id
    return None, None


def _apply_set_scope_filter(where_clauses, sql_params, params):
    """Narrow the gallery to one bracket/panorama/burst/duplicate set.

    Powers the photo-detail "open this set in the gallery" action. Never
    driven by the URL -- `sequence_group_id` is renumbered from 1 on every
    detection pass, so a bookmarked scope would silently resolve to a
    different set later (see gallery-filters.util.ts).
    """
    kind, group_id = _active_set_scope(params)
    if kind is None:
        return
    if kind == 'burst':
        where_clauses.append("photos.burst_group_id = ?")
        sql_params.append(group_id)
    elif kind == 'duplicate':
        where_clauses.append("photos.duplicate_group_id = ?")
        sql_params.append(group_id)
    else:
        where_clauses.append("photos.sequence_kind = ? AND photos.sequence_group_id = ?")
        sql_params.extend([kind, group_id])


def _quality_tier_bounds(tier):
    """Return (min, max) aggregate bounds for a quality tier, or None if invalid.

    Tiers are derived from the configured ``quality_thresholds`` block
    (good/great/excellent/best) on the 0-10 aggregate scale:
      excellent: aggregate >= excellent
      good:      great <= aggregate < excellent
      fair:      good  <= aggregate < great
      poor:      aggregate < good
    A bound of None means "open" on that side.
    """
    if tier not in QUALITY_TIERS:
        return None
    thresholds = VIEWER_CONFIG.get('quality_thresholds', {}) or {}
    # A bad threshold value must not shift the good/great/excellent tier
    # boundaries (a raw float() here 500'd the gallery, and a hand-rolled
    # except would silently re-tier the whole library).
    good = config_number(thresholds, 'good', default=6, name='quality_thresholds.good')
    great = config_number(thresholds, 'great', default=7, name='quality_thresholds.great')
    excellent = config_number(thresholds, 'excellent', default=8, name='quality_thresholds.excellent')
    if tier == 'excellent':
        return (excellent, None)
    if tier == 'good':
        return (great, excellent)
    if tier == 'fair':
        return (good, great)
    return (None, good)  # poor


def _apply_color_quality_filters(where_clauses, sql_params, params):
    """Apply colour-temperature, hue-bucket, and quality-tier filters."""
    temp = params.get('color_temp')
    if temp in COLOR_TEMPS:
        where_clauses.append("color_temp = ?")
        sql_params.append(temp)

    bucket = params.get('hue_bucket')
    if bucket in HUE_BUCKETS:
        ranges = HUE_BUCKETS[bucket]
        sub = " OR ".join("(dominant_hue >= ? AND dominant_hue < ?)" for _ in ranges)
        where_clauses.append(f"(dominant_hue IS NOT NULL AND ({sub}))")
        for lo, hi in ranges:
            sql_params.extend([lo, hi])

    bounds = _quality_tier_bounds(params.get('quality_tier'))
    if bounds is not None:
        lo, hi = bounds
        if lo is not None:
            where_clauses.append("aggregate >= ?")
            sql_params.append(lo)
        if hi is not None:
            where_clauses.append("aggregate < ?")
            sql_params.append(hi)


def _apply_file_filters(where_clauses, sql_params, params):
    """Apply the file-type (path extension) and Has-RAW-companion filters."""
    for clause, clause_params in (file_type_clause(parse_file_types(params.get('file_type'))),
                                  raw_companion_clause(params.get('raw_companion'))):
        if clause:
            where_clauses.append(clause)
            sql_params.extend(clause_params)


def _apply_visibility_and_hide_filters(where_clauses, sql_params, params, user_id, stack_owner=None, *, logical=False):
    """Apply visibility, top picks, aggregate minimum, and hide blinks/bursts/duplicates."""
    vis_sql, vis_params = get_visibility_clause(user_id)
    where_clauses.append(vis_sql)
    sql_params.extend(vis_params)

    if params.get('min_aggregate'):
        try:
            sql_params.append(float(params['min_aggregate']))
            where_clauses.append("aggregate >= ?")
        except ValueError:
            pass

    if params.get('top_picks_filter') == '1':
        threshold = get_top_picks_threshold()
        top_picks_expr = get_top_picks_score_sql()
        where_clauses.append(f"({top_picks_expr}) >= ?")
        sql_params.append(threshold)

    hb = params.get('hide_blinks', '')
    hide_blinks_val = hb if hb in ('1', 'true') else params.get('no_blink', '')
    hbr = params.get('hide_bursts', '')
    hide_bursts_val = hbr if hbr in ('1', 'true') else params.get('burst_only', '')
    hide_duplicates_val = params.get('hide_duplicates', '')
    hide_brackets_val = params.get('hide_brackets', '')
    hide_panoramas_val = params.get('hide_panoramas', '')

    # A set-scope filter must show every frame of the set it scoped to, not
    # just the one representative the matching hide toggle would keep -- the
    # toggles default on, so without this the "open this set in the gallery"
    # action would land on a gallery showing the single lead tile the user
    # came from. ALL FOUR toggles are suppressed, not just the one matching
    # the scope's own kind: a photo can belong to a bracket AND a burst AND a
    # duplicate group at once (an AEB set fired in continuous drive mode is
    # both a bracket and a burst), so any one of them could still collapse
    # the very set the user asked to see.
    scope_kind, _ = _active_set_scope(params)
    if scope_kind is not None or params.get('stack_id'):
        hide_bursts_val = ''
        hide_duplicates_val = ''
        hide_brackets_val = ''
        hide_panoramas_val = ''

    # A positive only-blinks / only-duplicates / only-rejected filter must show
    # every photo it names: the hide toggles default on and would silently drop
    # members of what the filter promises (a blink that is a non-lead burst
    # member, a duplicate that is also a detected blink, a rejected frame of a
    # burst whose lead was kept), the same surprise the set-scope guard above
    # suppresses the toggles for.
    blinks_only = params.get('blinks_only') in ('1', 'true')
    duplicates_only = params.get('duplicates_only') in ('1', 'true')
    if (blinks_only or duplicates_only or params.get('show_rejected') in ('1', 'true')
            or params.get('file_state') == 'gone'):
        hide_blinks_val = ''
        hide_bursts_val = ''
        hide_duplicates_val = ''
        hide_brackets_val = ''
        hide_panoramas_val = ''

    owner = stack_owner
    if owner is not None:
        # Durable user groups take precedence over recomputed burst/duplicate
        # leads. Content/visibility filters still apply to every member.
        where_clauses.extend(build_hide_clauses(
            hide_blinks_val, '', '', hide_brackets_val, hide_panoramas_val))
        stack_membership = stack_gallery.membership_clause()
        if logical:
            from api.logical_collection import membership
            stack_membership = membership('SELECT photo_path FROM photo_stack_members WHERE owner=?').sql
        for clause in build_hide_clauses('', hide_bursts_val, hide_duplicates_val, '', ''):
            where_clauses.append(f'({clause} OR {stack_membership})')
            sql_params.append(owner)
    else:
        where_clauses.extend(build_hide_clauses(
            hide_blinks_val, hide_bursts_val, hide_duplicates_val, hide_brackets_val,
            hide_panoramas_val))

    if blinks_only:
        where_clauses.append("is_blink = 1")
    if duplicates_only:
        where_clauses.append("duplicate_group_id IS NOT NULL")


def _apply_preference_filters(where_clauses, sql_params, params, user_id, preference_columns=None):
    """Apply star rating, favorites, and rejected filters."""
    pref_cols = preference_columns or get_preference_columns(user_id)
    if params.get('min_rating'):
        try:
            min_rating = int(params['min_rating'])
            if 1 <= min_rating <= 5:
                where_clauses.append(f"{pref_cols['star_rating']} >= ?")
                sql_params.append(min_rating)
        except ValueError:
            pass
    # 'true' alongside '1': the hide family accepts both spellings (the client
    # URL carries booleans as true/false), and an agent passing a JSON boolean
    # arrives lowercased the same way -- favourites-only and rejected-only used
    # to silently accept '1' alone, so a `show_rejected=true` query showed the
    # whole library as if the filter were absent.
    if params.get('favorites_only') in ('1', 'true'):
        where_clauses.append(f"{pref_cols['is_favorite']} = 1")
    review_status = params.get('review_status')
    if review_status in ('undecided', 'kept', 'rejected'):
        rejected = f"COALESCE({pref_cols['is_rejected']}, 0)"
        kept = f"COALESCE({pref_cols['is_kept']}, 0)"
        if review_status == 'rejected':
            where_clauses.append(f"{rejected} = 1")
        else:
            where_clauses.append(f"{rejected} = 0")
            where_clauses.append(f"{kept} = {1 if review_status == 'kept' else 0}")
        return
    if params.get('show_rejected') in ('1', 'true'):
        where_clauses.append(f"{pref_cols['is_rejected']} = 1")
    # Nearly every gone photo is a reject (that is how it got trashed), so the
    # default rejected-hiding would leave the gone view empty and hide them from "all".
    elif params.get('hide_rejected') in ('1', 'true') and params.get('file_state') not in ('gone', 'all'):
        where_clauses.append(f"({pref_cols['is_rejected']} = 0 OR {pref_cols['is_rejected']} IS NULL)")


# Camera/EXIF numeric range filters, same shape as SCORE_RANGE_COLUMNS (metric_columns.py):
# (column, min_key, max_key, is_float). Both drive the WHERE-clause builders below and
# the /filter_options/metric_ranges endpoint.
EXIF_RANGE_COLUMNS = [
    ("iso", "min_iso", "max_iso", False),
    ("f_stop", "min_aperture", "max_aperture", True),
    ("focal_length", "min_focal_length", "max_focal_length", True),
]


def _apply_file_state_filter(where_clauses, params, conn, correlated=False):
    """Only photos still on disk unless ``file_state`` asks for the gone ones too.

    A photo whose file Facet trashed or moved, or that was confirmed missing,
    keeps its row (its decisions train the taste model) but has nothing left
    to look at, act on or export. A schema without the table has no gone photo.
    """
    file_state = params.get('file_state') or ''
    if not is_file_state_available(conn):
        if file_state == 'gone':
            where_clauses.append('0=1')
        return
    if file_state == 'gone':
        where_clauses.append(gone_sql(correlated=correlated))
    elif file_state != 'all':
        where_clauses.append(on_disk_sql(correlated=correlated))


def _apply_score_range_filters(where_clauses, sql_params, params, user_id=None, preference_columns=None):
    """Apply all score/metric range filters."""
    try:
        policies = score_presence_policies(params.get('score_presence', ''))
    except (ValueError, TypeError):
        where_clauses.append('0=1')
        return
    for column, min_key, max_key, is_float in SCORE_RANGE_COLUMNS:
        if column == 'star_rating':
            # Range predicates must use the same current-account authority as
            # the selected values, including zero for an absent personal row.
            column = (preference_columns or get_preference_columns(user_id))['star_rating']
        policy = policies.get(min_key)
        if policy == 'missing_only':
            where_clauses.append(f'{column} IS NULL')
            continue
        ranges = []
        _add_range_filter(ranges, sql_params, params, column, min_key, max_key, is_float=is_float)
        if policy == 'include_missing' and ranges:
            where_clauses.append(f"({column} IS NULL OR ({' AND '.join(ranges)}))")
        else:
            where_clauses.extend(ranges)
            if policy == 'measured_only':
                where_clauses.append(f'{column} IS NOT NULL')


def _apply_exif_range_filters(where_clauses, sql_params, params):
    """Apply ISO, aperture, and focal length range filters."""
    for column, min_key, max_key, is_float in EXIF_RANGE_COLUMNS:
        _add_range_filter(where_clauses, sql_params, params, column, min_key, max_key, is_float=is_float)


def _apply_date_album_geo_filters(where_clauses, sql_params, params, *, logical=False):
    """Apply date range, album membership, GPS radius, and path prefix filters."""
    if params.get('no_capture_date') in ('1', 'true'):
        where_clauses.append(CAPTURE_DATE_MISSING_SQL)
    if params.get('date_from'):
        try:
            date_from = to_exif_date(params['date_from'])
            where_clauses.append("date_taken >= ?")
            sql_params.append(date_from)
        except (ValueError, AttributeError):
            pass
    if params.get('date_to'):
        try:
            date_to = to_exif_date(params['date_to']) + " 23:59:59"
            where_clauses.append("date_taken <= ?")
            sql_params.append(date_to)
        except (ValueError, AttributeError):
            pass

    album_sql, album_params = album_filter_clause(params.get('album_id'))
    if album_params:
        if logical:
            from api.logical_collection import membership
            album_sql = membership('SELECT photo_path FROM album_photos WHERE album_id=?', album_params).sql
        where_clauses.append(album_sql)
        sql_params.extend(album_params)

    if params.get('no_gps') in ('1', 'true'):
        where_clauses.append('(gps_latitude IS NULL OR gps_longitude IS NULL)')

    elif params.get('gps_lat') and params.get('gps_lng') and params.get('gps_radius_km'):
        try:
            lat = float(params['gps_lat'])
            lng = float(params['gps_lng'])
            radius_km = float(params['gps_radius_km'])
            lat_delta = radius_km / 111.0
            lng_delta = radius_km / (111.0 * max(abs(math.cos(math.radians(lat))), 0.01))
            where_clauses.append("gps_latitude BETWEEN ? AND ?")
            sql_params.extend([lat - lat_delta, lat + lat_delta])
            where_clauses.append("gps_longitude BETWEEN ? AND ?")
            sql_params.extend([lng - lng_delta, lng + lng_delta])
        except (ValueError, TypeError):
            pass

    folder_sql, folder_params = folder_filter_clause(params.get('path_prefix'))
    if folder_sql:
        where_clauses.append(folder_sql)
        sql_params.extend(folder_params)


def _build_gallery_where(params, conn=None, user_id=None, include_manual=True, *, stack_owner=None, include_stacks=True, hierarchy_available=None, logical=False, single_photo=False):
    """Build WHERE clauses for gallery queries.

    ``include_manual=False`` makes the tag filter and the text search AI-only:
    a share-link request must not be able to probe the owner's manual tags.
    ``single_photo=True`` is for a caller that pins the query to one path: the
    text search, the album tags and the file-state filter then probe their side tables per row
    instead of resolving every match in the library first (see ``_apply_search_filter``).
    """
    # Stack ownership is trusted execution context, never a filter value. Smart
    # album JSON is user-controlled even when its keys begin with an underscore.
    if not include_stacks:
        stack_owner = None
    if stack_owner is None and include_manual and include_stacks and isinstance(conn, sqlite3.Connection):
        stack_owner = stack_gallery.enabled_owner(conn, user_id)
    where_clauses = []
    sql_params = []
    _apply_visibility_and_hide_filters(where_clauses, sql_params, params, user_id, stack_owner, logical=logical)
    _apply_text_filters(where_clauses, sql_params, params, conn, include_manual=include_manual, hierarchy_available=hierarchy_available,
                        correlated_search=single_photo)
    preference_columns = {field: f'photos.{field}' for field in ('star_rating', 'is_favorite', 'is_kept', 'is_rejected')} if logical else None
    _apply_preference_filters(where_clauses, sql_params, params, user_id, preference_columns)
    _apply_file_state_filter(where_clauses, params, conn, correlated=single_photo)
    _apply_score_range_filters(where_clauses, sql_params, params, user_id, preference_columns)
    _apply_exif_range_filters(where_clauses, sql_params, params)
    _apply_color_quality_filters(where_clauses, sql_params, params)
    _apply_file_filters(where_clauses, sql_params, params)
    _apply_date_album_geo_filters(where_clauses, sql_params, params, logical=logical)
    _apply_set_scope_filter(where_clauses, sql_params, params)
    if params.get('stack_id'):
        # Smart-album and share consumers call this builder directly too.
        # Private membership must never become an ignored/broadening filter.
        owner = stack_owner
        if not include_manual or not include_stacks or owner is None:
            where_clauses.append('0=1')
        else:
            if logical:
                from api.logical_collection import membership
                where_clauses.append(membership('SELECT photo_path FROM photo_stack_members WHERE owner=? AND stack_id=?').sql)
            else:
                where_clauses.append('EXISTS (SELECT 1 FROM photo_stack_members sm '
                                     'WHERE sm.photo_path=photos.path AND sm.owner=? AND sm.stack_id=?)')
            sql_params.extend([owner, params['stack_id']])
    return where_clauses, sql_params


def _scoped_album_id(filters):
    """The album id a filter set scopes to, or ``None`` if it scopes to none.

    Read off the RAW filter dict rather than the prepared params so the access
    check runs before :func:`_prepare_gallery_params` can reject the set for an
    unrelated reason — an unknown album must answer 404 whatever else the query
    string carries. The two are the same value in practice: ``album_id`` is a
    plain ``str`` field on ``GalleryParams`` and ``normalize_params`` does not
    touch it, so preparation passes it through unchanged.
    """
    _, album_params = album_filter_clause((filters or {}).get('album_id'))
    return album_params[0] if album_params else None


def _gallery_scope_sql_checked(conn, filters, user_id, exclude, prepared, stack_owner=None, *, hierarchy_available=None, collection_source=None):
    """The scope tuple, with the album access check ALREADY performed.

    Private on purpose: the two public entry points below each run the access
    check for their own connection flavour, so no caller outside this module
    can reach the builder without it. ``prepared`` is the params dict
    :func:`_prepare_gallery_params` returns, passed in by a caller that has
    already prepared the same input (the listing and percentile endpoints need
    it for their sort and paging), so one request prepares once.
    """
    if prepared is None:
        _, prepared = _prepare_gallery_params(dict(filters or {}))
    from_clause, from_params = ((collection_source.sql, collection_source.params) if collection_source is not None
                                else get_photos_from_clause(user_id))
    where_clauses, sql_params = _build_gallery_where(prepared, conn, user_id=user_id, stack_owner=stack_owner,
                                                   hierarchy_available=hierarchy_available, logical=collection_source is not None)
    all_params = list(from_params) + list(sql_params)
    if exclude:
        placeholders = ','.join('?' * len(exclude))
        if collection_source is not None:
            from api.logical_collection import membership
            selected = membership('SELECT value AS photo_path FROM json_each(?)', [json.dumps(list(exclude))])
            where_clauses.append(f'NOT ({selected.sql})')
            all_params.extend(selected.params)
        else:
            where_clauses.append(f"photos.path NOT IN ({placeholders})")
            all_params.extend(exclude)
    where_str = f" WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
    return from_clause, where_str, all_params


def gallery_scope_sql(conn, filters, user_id, exclude=None, prepared=None, *, logical=False):
    """``(from_clause, where_str, params)`` for the rows one gallery view shows.

    ``logical=True`` is an explicit collection-only source. Physical mutation
    and delivery callers retain the default file scope until their own logical
    ownership/preflight integration. Pair it with logical SELECT columns.

    The single definition of "the current view" for every surface that acts on
    a whole filter set instead of a page of it — the count/paths endpoints, the
    filter-scoped batch writes, cull and sidecar export. The filter dict goes
    through :func:`_prepare_gallery_params` first, exactly like the listing
    endpoint: it merges the viewer defaults and expands the ``TYPE_FILTERS``
    presets, so a filter set that renders one gallery cannot resolve to a
    different row set for a mutation. Skipping that step is what the cull and
    export paths used to do.

    An album-scoped filter set is access-checked HERE rather than at each call
    site, because three of them are POST bodies: a request carrying
    ``filters: {"album_id": N}`` reached an album whose GET answers 403/404 on
    the filter-scoped cull, sidecar export and batch writes, all of which
    skipped the check the read paths performed. Building the scope and
    authorizing it are now one step, so a fourth caller cannot omit it.

    ``exclude`` removes named paths from the scope, which is how the client's
    "whole view selected, minus these few" state reaches the server without
    sending the whole selection.

    ``where_str`` carries its own leading ``" WHERE "`` and is never empty: the
    visibility clause is unconditional (``1=1`` outside multi-user mode), so
    callers can concatenate it straight after the FROM clause — including
    inside an ``INSERT ... SELECT``, whose upsert clause needs a WHERE to parse
    unambiguously.

    Every user value stays a ``?`` bind param; only the fixed ``from_clause``
    and the generated placeholder run are interpolated. Raises
    ``ValidationError`` for a malformed filter set, which callers translate to
    422.

    ``conn`` must be a synchronous ``sqlite3`` connection. Use
    :func:`gallery_scope_sql_async` on an aiosqlite one.
    """
    album_id = _scoped_album_id(filters)
    if album_id is not None:
        from api.routers.albums import _check_album_access
        _check_album_access(conn, album_id, user_id)
    owner = stack_gallery.enabled_owner(conn, user_id)
    if (filters or {}).get('stack_id'):
        stack_gallery.check_stack_scope(conn, owner, filters['stack_id'], user_id)
    collection_source = None
    if logical:
        from api.logical_collection import source
        from api.config import is_multi_user_enabled
        visibility, values = get_visibility_clause(user_id)
        multi_user = is_multi_user_enabled()
        collection_source = source(sorted(get_existing_columns(conn)), owner=(user_id or '') if multi_user else '',
                                   multi_user=multi_user, visibility_sql=visibility, visibility_params=values,
                                   file_state=_logical_file_state(filters) if is_file_state_available(conn) else None)
    return _gallery_scope_sql_checked(conn, filters, user_id, exclude, prepared, owner, collection_source=collection_source)


def _logical_file_state(filters):
    state = (filters or {}).get('file_state')
    return state if state in ('all', 'gone') else 'on_disk'


async def gallery_scope_sql_async(conn, filters, user_id, exclude=None, prepared=None, *, logical=False, logical_collapse=True):
    """:func:`gallery_scope_sql` for an aiosqlite connection.

    Two entry points rather than one, because the album access check is the
    only part of the scope that queries the database and aiosqlite's
    ``execute`` returns an awaitable ``Result`` with no ``fetchone`` — the sync
    check cannot run on this connection at all. Everything after the check is
    the shared, connection-agnostic builder, so the two cannot drift.
    """
    album_id = _scoped_album_id(filters)
    if album_id is not None:
        from api.routers.albums import _check_album_access_async
        await _check_album_access_async(conn, album_id, user_id)
    owner = await stack_gallery.enabled_owner_async(conn, user_id)
    if (filters or {}).get('stack_id'):
        await stack_gallery.check_stack_scope_async(conn, owner, filters['stack_id'], user_id)
    hierarchy_available = None
    if (filters or {}).get('keyword_branch') or (prepared or {}).get('keyword_branch'):
        from api.keyword_tree import hierarchy_schema_available_async
        hierarchy_available = await hierarchy_schema_available_async(conn)
    collection_source = None
    if logical:
        from api.logical_collection import for_user_async
        collection_source = await for_user_async(conn, user_id, collapse=logical_collapse,
                                                 file_state=_logical_file_state(filters))
    return _gallery_scope_sql_checked(conn, filters, user_id, exclude, prepared, owner,
                                      hierarchy_available=hierarchy_available, collection_source=collection_source)


@router.get("/api/photo", response_model=Photo, response_model_exclude_unset=True)
async def api_photo(
    path: str = Query(...),
    token: Optional[str] = Query(
        None, description="Share token: hides the owner's manual tags and capture-time correction"),
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Get a single photo by path (same shape as gallery items). Async.

    A request carrying a share ``token`` never receives ``manual_tags`` (they
    are private annotations) nor how the capture time was corrected, whether or
    not the caller also holds an edition session. The token is advisory here,
    only ever narrowing the response; the shared-album list is the primary share
    surface.
    """
    try:
        async with get_async_db() as conn:
            await conn.execute('BEGIN')
            user_id = user.user_id if user else None
            from_clause, from_params = get_photos_from_clause(user_id)
            vis_sql, vis_params = get_visibility_clause(user_id)

            show_manual = token is None
            select_cols = build_photo_select_columns(conn=None, user_id=user_id, include_manual_tags=show_manual)

            query = f"SELECT {', '.join(select_cols)} FROM {from_clause} WHERE photos.path = ? AND {vis_sql}"
            cur = await conn.execute(query, from_params + [path] + vis_params)
            row = await cur.fetchone()
            await cur.close()
            if not row:
                raise HTTPException(status_code=404, detail="Photo not found")

            photos = split_photo_tags([row], VIEWER_CONFIG['display']['tags_per_photo'], include_manual_tags=show_manual)
            photo = photos[0]
            photo['date_formatted'] = format_date(photo.get('date_taken'))
            await attach_person_data_async([photo], conn)
            # The manual category correction, read only on this one-photo route: the listing
            # feeds carry no such column (the correction lives in a side table), and an agent
            # undoing its own override has to compare against the stored value, not photos.category.
            cur = await conn.execute(
                "SELECT category_override FROM photo_scoring_overrides WHERE photo_path = ?", [path])
            override = await cur.fetchone()
            await cur.close()
            photo['category_override'] = override['category_override'] if override else None
            await attach_ai_edit_sources_async(conn, [photo])
            if token is None:
                await attach_capture_times_async(conn, [photo])
            else:
                for key in CAPTURE_EDIT_FIELDS:
                    photo.pop(key, None)

            # A deliberate model decline is evidence only for the stored scan
            # fingerprint, never a guess based on face_count or a NULL score.
            from db.schema import IQA_SCAN_FINGERPRINT_SQL
            cur = await conn.execute(
                "SELECT 1 FROM photos JOIN iqa_declined d ON d.photo_path=photos.path "
                "WHERE photos.path=? AND photos.face_quality_iqa IS NULL "
                "AND d.model='topiq_nr_face' AND d.scan_fingerprint=" + IQA_SCAN_FINGERPRINT_SQL,
                [path],
            )
            declined = await cur.fetchone()
            await cur.close()
            photo['assessment_states'] = {'face_quality_iqa': 'not_applicable'} if declined else {}

            if token is None:
                from api.logical_reviews import attach_async as attach_logical_reviews
                await attach_logical_reviews(conn, [photo], user_id)
            sanitize_float_values([photo])

            return photo
    except HTTPException:
        raise
    except sqlite3.Error:
        logger.exception("Failed to fetch photo details")
        raise HTTPException(status_code=500, detail='Internal server error')


_EMPTY_PHOTO_SET: dict[str, Any] = {'kind': None, 'group_id': None, 'count': 0, 'ev_span': None, 'members': []}


async def _fetch_sequence_set(conn, vis_sql, vis_params, kind, group_id):
    """A bracket/panorama/hdr_panorama set, base exposure or capture order.

    Ordering and `ev_span` mirror the culling-group fetchers in
    burst_culling.py: a bracket orders by distance from its base exposure, a
    panorama has no base so it orders by capture time; only a bracket has an
    EV span to report, since `sequence_ev_offset` is NULL for panoramas.

    `ev_span` is the total stops between the darkest and the brightest frame,
    NOT a symmetric ± bound: a set shot at -3/-1/+1 covers four stops, and the
    largest offset in it says three.
    """
    order_col = "ABS(sequence_ev_offset)" if kind == BRACKET_KIND else "date_taken"
    cur = await conn.execute(
        f"""SELECT path, sequence_ev_offset, is_sequence_lead, is_blink
            FROM photos
            WHERE sequence_kind = ? AND sequence_group_id = ? AND {vis_sql}
            ORDER BY {order_col}, path""",
        [kind, group_id, *vis_params],
    )
    rows = await cur.fetchall()
    await cur.close()
    members = [
        {'path': r['path'], 'ev_offset': r['sequence_ev_offset'], 'is_lead': bool(r['is_sequence_lead']),
         'is_blink': bool(r['is_blink'])}
        for r in rows
    ]
    await attach_preview_versions_async(conn, members)
    await attach_ai_edit_sources_async(conn, members)
    ev_span = None
    if kind == BRACKET_KIND:
        offsets = [m['ev_offset'] for m in members if m['ev_offset'] is not None]
        if offsets:
            ev_span = max(offsets) - min(offsets)
    return {'kind': kind, 'group_id': group_id, 'count': len(members), 'ev_span': ev_span, 'members': members}


async def _fetch_grouped_set(conn, vis_sql, vis_params, kind, group_col, lead_col, group_id):
    """A burst or duplicate set, in capture order. Neither carries an EV offset."""
    cur = await conn.execute(
        f"""SELECT path, {lead_col}, is_blink
            FROM photos
            WHERE {group_col} = ? AND {vis_sql}
            ORDER BY date_taken, path""",
        [group_id, *vis_params],
    )
    rows = await cur.fetchall()
    await cur.close()
    members = [
        {'path': r['path'], 'ev_offset': None, 'is_lead': bool(r[lead_col]), 'is_blink': bool(r['is_blink'])}
        for r in rows
    ]
    await attach_preview_versions_async(conn, members)
    await attach_ai_edit_sources_async(conn, members)
    return {'kind': kind, 'group_id': group_id, 'count': len(members), 'ev_span': None, 'members': members}


@router.get("/api/photo/set", response_model=PhotoSetResponse, response_model_exclude_unset=True)
async def api_photo_set(
    path: str = Query(...),
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Resolve the bracket/panorama/burst/duplicate set a photo belongs to.

    Precedence is sequence, then burst, then duplicate, resolved from the
    photo's own row -- never from a group id, which is not stable across
    runs. The pair `(sequence_kind, sequence_group_id)` is a sequence set's
    real identity: the bracket and panorama passes each renumber their groups
    from 1 on every run and own disjoint rows, so grouping by
    `sequence_group_id` alone would merge unrelated sets. See
    .claude/patterns/panorama-detection.md.
    """
    try:
        async with get_async_db() as conn:
            user_id = user.user_id if user else None
            vis_sql, vis_params = get_visibility_clause(user_id)

            cur = await conn.execute(
                f"""SELECT sequence_kind, sequence_group_id, burst_group_id, duplicate_group_id
                    FROM photos WHERE path = ? AND {vis_sql}""",
                [path, *vis_params],
            )
            row = await cur.fetchone()
            await cur.close()
            if not row:
                raise HTTPException(status_code=404, detail="Photo not found")

            if row['sequence_kind'] and row['sequence_group_id'] is not None:
                return await _fetch_sequence_set(
                    conn, vis_sql, vis_params, row['sequence_kind'], row['sequence_group_id'])
            if row['burst_group_id'] is not None:
                return await _fetch_grouped_set(
                    conn, vis_sql, vis_params, 'burst', 'burst_group_id', 'is_burst_lead', row['burst_group_id'])
            if row['duplicate_group_id'] is not None:
                return await _fetch_grouped_set(
                    conn, vis_sql, vis_params, 'duplicate', 'duplicate_group_id', 'is_duplicate_lead',
                    row['duplicate_group_id'])

            return dict(_EMPTY_PHOTO_SET)
    except HTTPException:
        raise
    except sqlite3.Error:
        logger.exception("Failed to resolve photo set")
        raise HTTPException(status_code=500, detail='Internal server error')


@router.get("/api/type_counts", response_model=PhotoTypeCountsResponse, response_model_exclude_unset=True)
def api_type_counts(
    hide_toggles: dict = Depends(hide_toggle_params),
    path_prefix: Optional[str] = Query(None, max_length=4096),
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Get photo type counts for sidebar, of one folder when ``path_prefix`` is set."""
    user_id = user.user_id if user else None
    types = get_photo_types(
        hide_toggles['hide_blinks'] in ('1', 'true'),
        hide_toggles['hide_bursts'] in ('1', 'true'),
        hide_toggles['hide_duplicates'] in ('1', 'true'),
        hide_toggles['hide_brackets'] in ('1', 'true'),
        hide_toggles['hide_panoramas'] in ('1', 'true'),
        user_id=user_id,
        path_prefix=path_prefix,
    )
    return {'types': types}


def _prepare_gallery_params(qp: dict):
    """Normalize, merge with defaults, validate, and apply type-filter overrides.

    Shared by the gallery listing and the percentile selection endpoint so both
    apply identical filters, sort, visibility and type scoping. Raises
    ValidationError on bad params (callers translate to HTTP 422).
    """
    defaults_cfg = VIEWER_CONFIG['defaults']
    default_per_page = VIEWER_CONFIG['pagination']['default_per_page']
    normalized = normalize_params(qp)
    default_type = defaults_cfg.get('type', '')
    merged = {
        **qp,
        **{k: v for k, v in normalized.items() if v},
        'sort': normalized.get('sort') or qp.get('sort', defaults_cfg['sort']),
        'dir': qp.get('sort_direction') or qp.get('dir', defaults_cfg['sort_direction']),
        'person': qp.get('person') or qp.get('person_id', ''),
        'type': qp.get('type', '' if (qp.get('person') or qp.get('person_id')) else default_type),
        'per_page': qp.get('per_page', str(default_per_page)),
    }
    gallery_params = GalleryParams.model_validate(merged)
    params = gallery_params.model_dump()
    if params.get('type') in TYPE_FILTERS:
        for key, value in TYPE_FILTERS[params['type']].items():
            if not params.get(key):
                params[key] = value
    return gallery_params, params


def _sort_column(params: dict) -> str:
    return params['sort'] if params['sort'] in VALID_SORT_COLS else 'aggregate'


def _resolve_order_by(params: dict) -> str:
    """Build the ORDER BY clause matching the gallery's sort semantics.

    The nullable columns (``api.types.NULLABLE_SORT_COLS``) and the missing or
    invalid ``shutter_speed`` values always sink; the clause itself lives in
    ``api.page_query.page_order_by``, shared with the smart albums.
    """
    sort_dir = 'ASC' if params['dir'] == 'ASC' else 'DESC'
    return page_order_by(_sort_column(params), sort_dir)


def _raise_422_for_invalid_gallery_params(exc: ValidationError, log: logging.Logger,
                                          message: str) -> NoReturn:
    """Log then re-raise a gallery-params ``ValidationError`` as the 422 clients get.

    Every endpoint that resolves a raw query/filter dict through
    ``_prepare_gallery_params`` or ``gallery_scope_sql`` (in this module,
    ``api/routers/export.py`` and ``api/routers/faces.py``) caught this
    exception with an identical body -- warn server-side with the structured
    Pydantic detail (``loc``/``type``/``ctx``/``url``), then answer with a clean
    422 that does not leak that detail to the client. ``log`` stays the
    CALLER's own module logger, and ``message`` its own distinct log text, so
    extracting the shared shape does not also collapse where a failure is
    reported from or what it says.
    """
    log.warning(message, exc.errors())
    raise HTTPException(status_code=422, detail="Invalid gallery parameters") from exc


# Cap on paths returned by the percentile selection so a huge unfiltered view
# can't try to select 100k photos client-side; the UI warns when truncated.
_SELECT_BOTTOM_MAX = 5000


@router.get("/api/photos/select_bottom_percent")
async def api_select_bottom_percent(
    request: Request,
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Paths of the bottom (100 - keep_percent)% of the current gallery view.

    Ranks the current filter+sort exactly like /api/photos, keeps the top
    ``keep_percent`` of rows, and returns the remaining worst-ranked paths so the
    client can select them for review ("Keep top N%"). Read-only; the reject step
    is the existing edition-gated batch action. Capped at _SELECT_BOTTOM_MAX
    (``truncated`` flags a larger cut).
    """
    qp = dict(request.query_params)
    try:
        keep_percent = float(qp.get('keep_percent', ''))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="keep_percent must be a number")
    if not 0 < keep_percent < 100:
        raise HTTPException(
            status_code=422, detail="keep_percent must be between 0 and 100 (exclusive)"
        )
    try:
        _, params = _prepare_gallery_params(qp)
    except ValidationError as e:
        _raise_422_for_invalid_gallery_params(e, logger, "Selection parameter validation failed: %s")

    try:
        async with get_async_db() as conn:
            user_id = user.user_id if user else None
            from_clause, where_str, all_params = await gallery_scope_sql_async(
                conn, qp, user_id, prepared=params
            )

            total = await get_cached_count_async(
                conn, where_str, all_params, from_clause=from_clause
            )
            keep = math.ceil(total * keep_percent / 100.0)
            cut = max(0, total - keep)
            if cut <= 0:
                return {"total": total, "keep": keep, "cut": 0, "truncated": False, "paths": []}

            limit = min(cut, _SELECT_BOTTOM_MAX)
            # Offset to the bottom of the ranking so a capped selection returns the
            # WORST `limit` photos, not the best of the cut. When not truncated
            # (limit == cut) this equals `keep`, so the whole cut is returned.
            offset = total - limit

            def build(where, order_by, ranked=False):
                # Only the path is read, so ranking the rows first would save nothing.
                return (f"SELECT path FROM {from_clause}{where} ORDER BY {order_by} LIMIT ? OFFSET ?",
                        [*all_params, limit, offset])

            query, values = await plan_page(
                conn, build, where_str, expanded_order_by(_resolve_order_by(params), user_id),
                _sort_column(params), total, limit, offset, user_id)
            cur = await conn.execute(query, values)
            rows = await cur.fetchall()
            await cur.close()
            paths = [r['path'] for r in rows]
    except sqlite3.Error:
        logger.exception("Failed to compute percentile selection")
        raise HTTPException(status_code=500, detail='Internal server error')

    return {
        "total": total,
        "keep": keep,
        "cut": cut,
        "truncated": cut > _SELECT_BOTTOM_MAX,
        "paths": paths,
    }


@router.get("/api/photos/review_progress", response_model=ReviewProgressResponse)
async def api_review_progress(
    request: Request,
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Decision counts for the whole content scope, ignoring its active decision tab.

    ``scope_review_status`` retains a smart album's own decision criterion when
    the gallery's temporary review-status filter is cleared for the denominator.
    """
    qp = dict(request.query_params)
    qp['review_status'] = qp.pop('scope_review_status', '')
    qp['hide_rejected'] = '0'
    qp['show_rejected'] = '0'
    try:
        async with get_async_db() as conn:
            logical, from_clause, where_str, params = await open_view_async(conn, qp, user, "review progress")
            pref = ({field: f'photos.{field}' for field in ('is_kept', 'is_rejected')} if logical
                    else get_preference_columns(user.user_id if user else None))
            rejected = f"COALESCE({pref['is_rejected']}, 0)"
            kept = f"COALESCE({pref['is_kept']}, 0)"
            cur = await conn.execute(
                f"SELECT COUNT(*) AS total, "
                f"COALESCE(SUM(CASE WHEN {rejected}=0 AND {kept}=0 THEN 1 ELSE 0 END),0) AS undecided, "
                f"COALESCE(SUM(CASE WHEN {rejected}=0 AND {kept}=1 THEN 1 ELSE 0 END),0) AS kept, "
                f"COALESCE(SUM(CASE WHEN {rejected}=1 THEN 1 ELSE 0 END),0) AS rejected "
                f"FROM {from_clause}{where_str}", params,
            )
            row = await cur.fetchone()
            await cur.close()
            return dict(row)
    except ValidationError as e:
        _raise_422_for_invalid_gallery_params(e, logger, "Review progress validation failed: %s")
    except sqlite3.Error:
        logger.exception("Failed to count review progress")
        raise HTTPException(status_code=500, detail='Internal server error')


@router.get("/api/photos/count", response_model=PhotoCountResponse,
            response_model_exclude_unset=True)
async def api_photos_count(
    request: Request,
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """How many photos the current gallery view holds, across every page.

    The gallery paginates at ``pagination.default_per_page`` with infinite
    scroll, so "select all" could only ever mean "select what has been
    fetched". This answers for the whole view from the same filters the grid
    renders, so the client can hold a virtual whole-view selection instead of a
    path list.
    """
    qp = dict(request.query_params)
    try:
        token = await snapshot_count_token()
        async with get_async_db() as conn:
            _, from_clause, where_str, all_params = await open_view_async(conn, qp, user, 'gallery selection')
            total = await get_cached_count_async(
                conn, where_str, all_params, from_clause=from_clause, token=token
            )
    except ValidationError as e:
        _raise_422_for_invalid_gallery_params(e, logger, "Gallery count parameter validation failed: %s")
    except sqlite3.Error:
        logger.exception("Failed to count the gallery view")
        raise HTTPException(status_code=500, detail='Internal server error')
    return {"total": total}


# Cap on the paths one whole-view listing may return. Same value as
# api/routers/export.py's _SIDECAR_FILTER_MAX / _CULL_FILTER_MAX, so every
# surface that resolves "the current view" to a path list is bounded
# identically -- this one was the last that was not, and it is reachable
# anonymously on the shipped open install (viewer.password is ''), where one
# request against a 100k-photo library dumps every absolute path in it and
# holds the single event loop for the whole materialise + validate +
# serialise. Kept as its OWN constant rather than reusing _SELECT_BOTTOM_MAX
# (5000): that one truncates a RANKED selection, so its ceiling trades off
# against how much of a cut the UI can usefully show, while this one refuses
# an unranked set outright.
#
# Refused (412) rather than truncated: a silently partial path set is a
# selection the user believes is whole, and the client already has a
# count-only virtual selection to fall back on.
_VIEW_PATHS_MAX = 10000


@router.get("/api/photos/paths", response_model=PhotoPathsResponse,
            response_model_exclude_unset=True)
async def api_photos_paths(
    request: Request,
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Every path in the current gallery view, for a whole-view selection.

    Unordered: the client builds a Set from these, so an ORDER BY would sort
    the entire view for nothing. ``total`` is ``len(paths)``, never a cached
    count, so the two halves of the payload cannot disagree.

    Bounded at ``_VIEW_PATHS_MAX``: a larger view is refused with a 412 naming
    the count and the cap, never truncated. There is no fallback and no partial
    result: the client abandons the action and says so
    (``gallery.selection.paths_too_many``), leaving the user to narrow the
    filters. Only the three actions that need a literal path list -- copy
    filenames, download, add to album -- go through here. The whole-view
    SELECTION itself is count-only (``/api/photos/count``) and never needed a
    path list, so the filter-scoped actions built on it (batch rating/reject
    writes, cull, sidecar export) never touch this endpoint or this cap; they
    carry their own.
    """
    qp = dict(request.query_params)
    try:
        token = await snapshot_count_token()
        async with get_async_db() as conn:
            _, from_clause, where_str, all_params = await open_view_async(conn, qp, user, 'gallery selection')
            # LIMIT one past the cap: enough to KNOW the view is oversized
            # without ever materialising the list it would have returned. The
            # exact count for the message is only paid for on the refusal path.
            cur = await conn.execute(
                f"SELECT photos.path FROM {from_clause}{where_str} LIMIT ?",
                all_params + [_VIEW_PATHS_MAX + 1],
            )
            rows = await cur.fetchall()
            await cur.close()
            if len(rows) > _VIEW_PATHS_MAX:
                total = await get_cached_count_async(
                    conn, where_str, all_params, from_clause=from_clause, token=token
                )
                raise HTTPException(
                    status_code=412,
                    detail=(
                        f"This view holds {total} photos and the whole-view path list is "
                        f"capped at {_VIEW_PATHS_MAX}. Narrow the filters and try again."
                    ),
                )
            paths = [r['path'] for r in rows]
    except ValidationError as e:
        _raise_422_for_invalid_gallery_params(e, logger, "Gallery paths parameter validation failed: %s")
    except sqlite3.Error:
        logger.exception("Failed to list the gallery view's paths")
        raise HTTPException(status_code=500, detail='Internal server error')
    return {"total": len(paths), "paths": paths}


SEMANTIC_QUERY_MAX = 500
_SEMANTIC_CLAUSE = " photos.path IN (SELECT value FROM json_each(?))"


def _semantic_params(qp: dict) -> tuple[Optional[str], Optional[float]]:
    """``(semantic_q, semantic_threshold)`` from the query string, validated; ``(None, None)`` when absent.

    Read raw rather than through ``GalleryParams`` on purpose: the model also defines
    ``by_paths`` / ``gallery_filter_keys``, and a semantic gate is not a filter either may carry.
    """
    raw = qp.get('semantic_q')
    if raw is None:
        if qp.get('semantic_threshold') is not None:
            raise HTTPException(status_code=400, detail="semantic_threshold needs semantic_q")
        return None, None
    query = raw.strip()
    if not 1 <= len(query) <= SEMANTIC_QUERY_MAX:
        raise HTTPException(status_code=400, detail=f"semantic_q must be 1 to {SEMANTIC_QUERY_MAX} characters")
    threshold = None
    if qp.get('semantic_threshold') not in (None, ''):
        try:
            threshold = float(qp['semantic_threshold'])
        except ValueError:
            threshold = math.nan
        if not 0.0 <= threshold <= 1.0:
            raise HTTPException(status_code=400, detail="semantic_threshold must be a number between 0 and 1")
    return query, threshold


RELEVANCE_SORT = 'relevance'


def _require_semantic_search_enabled():
    if not VIEWER_CONFIG.get('features', {}).get('show_semantic_search', True):
        raise HTTPException(status_code=400, detail="Semantic search is disabled")


async def _apply_semantic_gate(conn, semantic_q, threshold, user_id, where_str, params, label, *, logical=False, file_state='on_disk'):
    """Narrow a scope to the semantic candidates: ``(candidates, where_str, params)``.

    Never degrades to the whole library: a gate that cannot be resolved is a 503 (busy accelerator or any
    non-SQLite failure); a ``sqlite3.Error`` propagates to the caller's own handler. ``label`` names the
    surface in the log.
    """
    try:
        candidates = await semantic_candidates(conn, semantic_q, threshold, user_id)
        if logical:
            from api.logical_collection import remap_candidates
            candidates = await remap_candidates(conn, candidates, user_id, file_state=file_state)
    except AcceleratorBusy as ex:
        logger.warning("Semantic %s for %s gave up waiting: %s", label, semantic_q, ex)
        raise HTTPException(status_code=503, detail=SEARCH_MODEL_BUSY)
    except sqlite3.Error:
        raise
    except Exception:
        logger.exception("Semantic %s failed for query: %s", label, semantic_q)
        raise HTTPException(status_code=503, detail="Semantic search failed")
    return candidates, _with_semantic_clause(where_str), [*params, candidates.paths_json]


async def open_view_async(conn, qp, user, label):
    """Start the read of one gallery view: ``(logical, from_clause, where_str, params)``.

    Opens the transaction that keeps every statement of the read on one state of the library,
    and applies the view's semantic search. ``label`` names the surface in the log.
    """
    from api.logical_collection import enabled_async

    await conn.execute('BEGIN')
    logical = await enabled_async(conn)
    user_id = user.user_id if user else None
    from_clause, where_str, params = await gallery_scope_sql_async(conn, qp, user_id, logical=logical)
    semantic_q, threshold = _semantic_params(qp)
    if semantic_q is not None:
        _require_semantic_search_enabled()
        _, where_str, params = await _apply_semantic_gate(
            conn, semantic_q, threshold, user_id, where_str, params, label, logical=logical,
            file_state=_logical_file_state(qp))
    return logical, from_clause, where_str, params


def _with_semantic_clause(where_str: str) -> str:
    return f"{where_str} AND{_SEMANTIC_CLAUSE}" if where_str else f" WHERE{_SEMANTIC_CLAUSE}"


async def _assemble_gallery_rows(rows, conn, user_id) -> list[dict]:
    """Gallery rows as the wire carries them: tags split, date formatted, persons attached.

    Shared by the listing and ``/api/photos/by_paths`` so the two cannot drift.
    """
    photos = split_photo_tags(rows, VIEWER_CONFIG['display']['tags_per_photo'])
    for photo in photos:
        photo['date_formatted'] = format_date(photo.get('date_taken'))
    await attach_person_data_async(photos, conn)
    from api.logical_reviews import attach_async as attach_logical_reviews
    await attach_logical_reviews(conn, photos, user_id)
    await attach_ai_edit_sources_async(conn, photos)
    await attach_capture_times_async(conn, photos)
    return photos


@router.get("/api/photos", response_model=PhotosResponse,
            response_model_exclude_unset=True)
async def api_photos(
    request: Request,
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Gallery photo listing with filtering, sorting, and pagination (async).

    Migrated to aiosqlite. _build_gallery_where() still accepts a Connection
    because its internal helpers (is_photo_tags_available, get_existing_columns)
    are cache-warmed at lifespan startup and never touch conn after the first
    hit. get_cached_count_async / attach_person_data_async cover the awaited
    DB paths.
    """
    qp = dict(request.query_params)

    # Normalize, merge, and validate the gallery params (shared with the
    # percentile selection endpoint so both apply identical scoping).
    try:
        gallery_params, params = _prepare_gallery_params(qp)
    except ValidationError as e:
        _raise_422_for_invalid_gallery_params(e, logger, "Gallery parameter validation failed: %s")
    page = max(1, gallery_params.page)
    per_page = gallery_params.per_page

    relevance = params['sort'] == RELEVANCE_SORT
    sort_col = RELEVANCE_SORT if relevance else _sort_column(params)
    order_by_clause = 'sem.pos ASC' if relevance else _resolve_order_by(params)
    semantic_q, semantic_threshold = _semantic_params(qp)
    if relevance and semantic_q is None:
        raise HTTPException(status_code=400, detail="sort=relevance needs semantic_q")
    if semantic_q is not None:
        _require_semantic_search_enabled()

    try:
        token = await snapshot_count_token()
        async with get_async_db() as conn:
            await conn.execute('BEGIN')
            from api.logical_collection import enabled_async, for_user_async
            logical = await enabled_async(conn)
            user_id = user.user_id if user else None
            owner = await stack_gallery.enabled_owner_async(conn, user_id)
            # The listing's own scope, from the same builder every whole-view
            # surface uses -- album access check included. `params` is already
            # prepared above for the sort and paging, so it is handed over
            # rather than prepared again.
            from_clause, where_str, all_params = await gallery_scope_sql_async(
                conn, qp, user_id, prepared=params, logical=logical
            )
            candidates = None
            if semantic_q is not None:
                candidates, where_str, all_params = await _apply_semantic_gate(
                    conn, semantic_q, semantic_threshold, user_id, where_str, all_params, "gallery search", logical=logical,
                    file_state=_logical_file_state(qp))

            total_count = await get_cached_count_async(
                conn, where_str, all_params, from_clause=from_clause, token=token)
            photo_total = total_count
            display = None
            if owner is not None:
                display = stack_gallery.projection(
                    from_clause, where_str, all_params, owner,
                    collapse=params.get('collapse_stacks') not in ('0', 'false') and not params.get('stack_id'), logical=logical,
                )
                total_count = await display.count(conn, photo_total)
            total_pages, offset = paginate(total_count, page, per_page)

            any_hide_active = any(
                params.get(k) in ('1', 'true')
                for k in ('hide_blinks', 'hide_bursts', 'hide_duplicates', 'hide_brackets',
                          'hide_panoramas', 'no_blink', 'burst_only')
            )
            # Rejected frames are hidden by `hide_rejected` (on by default) and the
            # aggregate below deliberately leaves that toggle alone, so inside an
            # opened set they would silently drop out of "showing X of Y". Count them
            # separately, for a set scope only (the extra count is a second pass).
            count_rejected = (
                _active_set_scope(params)[0] is not None
                and params.get('hide_rejected') in ('1', 'true')
            )
            hidden_summary = {'total': 0, 'blinks': 0, 'bursts': 0, 'duplicates': 0,
                              'brackets': 0, 'panoramas': 0, 'rejected': 0}
            if any_hide_active or count_rejected:
                params_no_hide = dict(params)
                for k in ('hide_blinks', 'hide_bursts', 'hide_duplicates', 'hide_brackets',
                          'hide_panoramas', 'no_blink', 'burst_only'):
                    params_no_hide[k] = ''
                _, where_str_no_hide, all_params_no_hide = await gallery_scope_sql_async(
                    conn, qp, user_id, prepared=params_no_hide, logical=logical,
                )
                if candidates is not None:
                    where_str_no_hide = _with_semantic_clause(where_str_no_hide)
                    all_params_no_hide = all_params_no_hide + [candidates.paths_json]
                if any_hide_active:
                    agg = await get_cached_hidden_aggregates_async(
                        conn, where_str_no_hide, all_params_no_hide, from_clause=from_clause,
                        stack_owner=owner, token=token, logical=logical,
                    )
                    hidden_summary.update(
                        total=max(0, agg['unhidden'] - photo_total),
                        blinks=agg['blinks'],
                        bursts=agg['bursts'],
                        duplicates=agg['duplicates'],
                        brackets=agg['brackets'],
                        panoramas=agg['panoramas'],
                    )
                if count_rejected:
                    _, where_str_with_rejected, all_params_with_rejected = await gallery_scope_sql_async(
                        conn, qp, user_id, prepared={**params_no_hide, 'hide_rejected': ''}, logical=logical,
                    )
                    if candidates is not None:
                        where_str_with_rejected = _with_semantic_clause(where_str_with_rejected)
                        all_params_with_rejected = all_params_with_rejected + [candidates.paths_json]
                    kept_count = await get_cached_count_async(
                        conn, where_str_no_hide, all_params_no_hide, from_clause=from_clause, token=token)
                    every_count = await get_cached_count_async(
                        conn, where_str_with_rejected, all_params_with_rejected,
                        from_clause=from_clause, token=token)
                    hidden_summary['rejected'] = max(0, every_count - kept_count)

            # cache hit, no PRAGMA — same select-cols logic as other endpoints
            select_cols = build_photo_select_columns(conn=None, user_id=user_id, logical=logical)

            needs_top_picks_score = (
                params.get('top_picks_filter') == '1' or
                'top_picks_score' in order_by_clause
            )
            select_cols = with_top_picks_alias(select_cols, needs_top_picks_score)

            # learned_score is a denormalized, indexed photos column (synced by
            # train_ranker for the global ranker), so the "My Taste" sort orders by
            # the real column via idx_learned_score — no correlated subquery. Surface
            # the value in the response for that sort.
            if sort_col == 'learned_score' and 'learned_score' not in select_cols:
                select_cols.append('learned_score')

            if total_count:
                page_from, page_where, page_params = from_clause, where_str, all_params
                if relevance and candidates is not None:
                    # The ordered array replaces the IN gate (same set), so the join is the only probe.
                    page_from = RELEVANCE_FROM + from_clause
                    base_where = where_str[:-len(_SEMANTIC_CLAUSE) - 4] if where_str.endswith(f" AND{_SEMANTIC_CLAUSE}") else ""
                    page_where = f"{base_where} AND {RELEVANCE_CLAUSE}" if base_where else f" WHERE {RELEVANCE_CLAUSE}"
                    descending = params['dir'] != 'ASC'
                    page_params = [candidates.ordered_json(descending)] + all_params[:-1]

                if display:
                    # The stack projection has no ranked form: such a page is sorted in full.
                    def build_page(where, order_by, ranked=False):
                        return display.page_query(
                            select_cols, page_from, where, page_params, order_by, per_page, offset)
                else:
                    build_page = page_builder(select_cols, page_from, page_params, per_page, offset, user_id)

                if relevance or logical:
                    query, page_values = build_page(page_where, order_by_clause)
                else:
                    query, page_values = await plan_page(
                        conn, build_page, page_where, order_by_clause, sort_col, photo_total, per_page, offset,
                        user_id)
                cur = await conn.execute(query, page_values)
                rows = await cur.fetchall()
                await cur.close()
            else:
                rows = []

            photos = await _assemble_gallery_rows(rows, conn, user_id)
            if owner is not None:
                await stack_gallery.enrich_counts(photos, conn, owner, user_id,
                                                   logical_source=await for_user_async(conn, user_id) if logical else None)
            if candidates is not None:
                for photo in photos:
                    photo['similarity'] = round(candidates.blended.get(photo['path'], 0.0), 4)
                    if photo['path'] in candidates.embedding:
                        photo['embedding_similarity'] = round(candidates.embedding[photo['path']], 4)

    except sqlite3.Error:
        logger.exception("Failed to fetch gallery photos")
        raise HTTPException(status_code=500, detail='Internal server error')

    sanitize_float_values(photos)

    return {
        'photos': photos,
        'page': page,
        'total': total_count,
        'photo_total': photo_total,
        'per_page': per_page,
        'total_pages': total_pages,
        'has_more': page < total_pages,
        'sort_col': sort_col,
        'hidden_summary': hidden_summary,
    }


@router.post("/api/photos/by_paths", response_model=PhotosByPathsResponse,
             response_model_exclude_unset=True)
async def api_photos_by_paths(
    body: PhotosByPathsRequest,
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """The named photos, in the requested order, through the gallery's visibility and filters.

    The explicit-list counterpart of ``/api/photos``: no paging and no sort, because the
    caller chose the rows. Filter keys are the gallery's own (``gallery_filter_keys``);
    paging and ordering keys are dropped and anything else is a 422. The viewer's default
    ``type`` and the hide toggles are NOT applied -- a list the caller named is shown whole
    unless it asks otherwise -- so ``type`` is set to ``''`` only when the caller gave none.
    """
    unknown = sorted(set(body.filters) - gallery_filter_keys())
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown filter key(s): {', '.join(unknown)}")
    qp = {key: query_value(value)
          for key, value in body.filters.items() if key not in GALLERY_PAGING_KEYS}
    qp.setdefault('type', '')
    try:
        _, params = _prepare_gallery_params(qp)
    except ValidationError as e:
        _raise_422_for_invalid_gallery_params(e, logger, "By-paths parameter validation failed: %s")
    wanted = list(dict.fromkeys(body.paths))
    try:
        async with get_async_db() as conn:
            await conn.execute('BEGIN')
            from api.logical_collection import enabled_async
            logical = await enabled_async(conn)
            user_id = user.user_id if user else None
            from_clause, where_str, all_params = await gallery_scope_sql_async(
                conn, qp, user_id, prepared=params, logical=logical, logical_collapse=False)
            select_cols = build_photo_select_columns(conn=None, user_id=user_id, logical=logical)
            select_cols = with_top_picks_alias(select_cols, params.get('top_picks_filter') == '1')
            marks = ','.join('?' * len(wanted))
            cur = await conn.execute(
                f"SELECT {', '.join(select_cols)} FROM {from_clause}{where_str} "
                f"AND photos.path IN ({marks})",
                all_params + wanted,
            )
            rows = await cur.fetchall()
            await cur.close()
            photos = await _assemble_gallery_rows(rows, conn, user_id)
    except sqlite3.Error:
        logger.exception("Failed to fetch photos by path")
        raise HTTPException(status_code=500, detail='Internal server error')
    sanitize_float_values(photos)
    by_path = {photo['path']: photo for photo in photos}
    ordered = [by_path[path] for path in wanted if path in by_path]
    missing = [path for path in wanted if path not in by_path]
    return {'photos': ordered, 'total': len(ordered), 'missing': missing[:BY_PATHS_MISSING_CAP]}


async def _enrich_similar_with_full_rows_async(page_results, conn, user_id):
    """Async variant: replace basic similar-photo dicts with full photo rows, preserving similarity order."""
    if not page_results:
        return page_results
    sim_map = {r['path']: r['similarity'] for r in page_results}
    paths = [r['path'] for r in page_results]
    select_cols = build_photo_select_columns(conn=None, user_id=user_id)
    placeholders = ','.join(['?'] * len(paths))
    vis_sql, vis_params = get_visibility_clause(user_id)
    cur = await conn.execute(
        f"SELECT {', '.join(select_cols)} FROM photos WHERE path IN ({placeholders}) AND {vis_sql}",
        paths + vis_params,
    )
    rows = await cur.fetchall()
    await cur.close()
    photos = split_photo_tags(rows, VIEWER_CONFIG['display']['tags_per_photo'])
    await attach_person_data_async(photos, conn)
    await attach_capture_times_async(conn, photos)
    sanitize_float_values(photos)
    path_to_photo = {p['path']: p for p in photos}
    ordered = []
    for path in paths:
        if path in path_to_photo:
            p = path_to_photo[path]
            p['similarity'] = sim_map[path]
            ordered.append(p)
    return ordered


def _similar_result(row, similarity):
    """Build a standard similar-photo result dict."""
    return {
        'path': row['path'],
        'filename': row['filename'],
        'similarity': round(similarity, 4),
        'aggregate': row.get('aggregate'),
        'aesthetic': row.get('aesthetic'),
        'date_taken': row.get('date_taken'),
    }


def _find_similar_visual(conn, source, photo_path, min_similarity, vis_sql, vis_params, offset, limit,
                         change_token):
    """One page of the full visual ranking, as ``(page, total, message)``.

    See ``api.visual_similarity`` for the shared-evidence scoring. The ranking
    is cached briefly under the database's change token, so a "load more"
    page slices it instead of rescanning the library.
    """
    db_path = str(_database.DEFAULT_DB_PATH)
    return find_visual_page(
        conn, source, photo_path, min_similarity, vis_sql, vis_params, offset, limit,
        _similar_result, cache_scope=(db_path, change_token),
    )


# Rows the colour and person modes hold in memory and score at a time.
_SIMILAR_BATCH = 2048


def _best_matches(scored, min_similarity):
    """The 500 best of the ``(path, similarity)`` pairs, rounded, ties in given order."""
    matches = [(path, round(sim, 4)) for path, sim in scored if sim >= min_similarity]
    matches.sort(key=lambda match: match[1], reverse=True)
    return matches[:500]


def _match_results(conn, matches):
    """The result dicts of ``(path, similarity)`` pairs, with the display fields read for these photos only."""
    rows = conn.execute(
        "SELECT path, filename, date_taken, aggregate, aesthetic FROM photos"
        " WHERE path IN (SELECT value FROM json_each(?))",
        [json.dumps([path for path, _ in matches])],
    ).fetchall()
    by_path = {row['path']: dict(row) for row in rows}
    return [_similar_result(by_path[path], sim) for path, sim in matches if path in by_path]


def _histogram_scores(source_channels, blobs):
    """Histogram intersection of each source channel with each same-format blob.

    Returns an array of shape ``(len(blobs), len(source_channels))``; the
    candidates' channels are matched to the source's in stored order.
    """
    import numpy as np

    channels = unpack_histograms(blobs)[:, :len(source_channels)]
    totals = channels.sum(axis=2, keepdims=True)
    channels /= np.where(totals > 0, totals, 1.0)
    return np.minimum(np.stack(source_channels), channels).sum(axis=2)


def _row_dots(left, right):
    """Dot product of each row of ``left`` with the same row of ``right``.

    Bit for bit what ``np.dot`` gives per pair; ``left @ vector`` sums in another
    order, which can change the fourth decimal of a similarity.
    """
    return (left[:, None, :] @ right[:, :, None])[:, 0, 0]


def _find_similar_color(conn, source, photo_path, min_similarity, vis_sql, vis_params, offset, limit,
                        change_token):
    """One page of the ranking by colour, as ``(page, total, message)``, cached like the visual one."""
    ranking = ranking_for(
        'color', (str(_database.DEFAULT_DB_PATH), change_token), photo_path, min_similarity, vis_sql, vis_params,
        lambda: _rank_color(conn, source, photo_path, min_similarity, vis_sql, vis_params))
    if ranking is None:
        return [], 0, 'no_histogram'
    return _match_results(conn, ranking[offset:offset + limit]), len(ranking), None


def _rank_color(conn, source, photo_path, min_similarity, vis_sql, vis_params):
    """The best ``(path, similarity)`` pairs by histogram intersection + saturation/luminance.

    ``None`` when the source has no histogram.
    """
    import numpy as np

    src_decoded = unpack_histogram(source.get('histogram_data'))
    if src_decoded is None:
        return None

    src_mono = source.get('is_monochrome', 0)
    src_sat = source.get('mean_saturation', 0) or 0
    src_lum = source.get('mean_luminance', 0) or 0

    def _norm_hist(arr):
        if arr is None:
            return None
        total = arr.sum()
        return arr / total if total > 0 else arr

    src_hist = _norm_hist(src_decoded['luma'])
    src_rgb = tuple(_norm_hist(c) for c in src_decoded['rgb']) if src_decoded.get('rgb') is not None else None

    # Pre-filter: match monochrome flag, limit saturation distance
    batches = iter_batches(conn, f"""
        SELECT path, histogram_data, mean_saturation, mean_luminance
        FROM photos
        WHERE path != ? AND histogram_data IS NOT NULL
              AND is_monochrome = ?
              AND ABS(COALESCE(mean_saturation, 0) - ?) <= 3.0
              AND {vis_sql}
    """, [photo_path, src_mono, src_sat] + vis_params, _SIMILAR_BATCH)

    # Blend R/G/B with luminance only when the source AND every candidate carry the
    # 4-channel format. A library mid-rescan holds both formats; scoring some
    # pairs on four channels and the rest on luma alone would put rescanned and
    # legacy candidates on different scales and order the list by scan date, not
    # by colour. One legacy candidate therefore puts the whole request on luma,
    # which is known only after the last batch: both scores are kept until then.
    use_rgb = src_rgb is not None
    src_channels = [src_hist, *src_rgb] if src_rgb is not None else [src_hist]
    # Every candidate passed the ``is_monochrome = src_mono`` filter.
    mono_bonus = 1.0 if src_mono else 0.0
    paths, luma_parts, rgb_parts, sat_parts, lum_parts = [], [], [], [], []
    for rows in batches:
        # Row order is kept throughout: it decides the order of equal similarities.
        kept = [r for r in rows if len(r['histogram_data']) in (HISTOGRAM_BLOB_SIZE, LEGACY_HISTOGRAM_BLOB_SIZE)]
        blobs = [r['histogram_data'] for r in kept]
        current = [i for i, blob in enumerate(blobs) if len(blob) == HISTOGRAM_BLOB_SIZE]
        legacy = [i for i, blob in enumerate(blobs) if len(blob) == LEGACY_HISTOGRAM_BLOB_SIZE]
        use_rgb = use_rgb and not legacy
        luma = np.empty(len(kept))
        blended = np.empty(len(kept))
        if current:
            scores = _histogram_scores(src_channels, [blobs[i] for i in current])
            luma[current] = scores[:, 0]
            if src_rgb is not None:
                blended[current] = (0.4 * scores[:, 0] + 0.2 * scores[:, 1]
                                    + 0.2 * scores[:, 2] + 0.2 * scores[:, 3])
        if legacy:
            luma[legacy] = _histogram_scores([src_hist], [blobs[i] for i in legacy])[:, 0]
        paths.extend(r['path'] for r in kept)
        luma_parts.append(luma)
        rgb_parts.append(blended)
        sat_parts.append(np.array([r['mean_saturation'] or 0 for r in kept], dtype=np.float64))
        lum_parts.append(np.array([r['mean_luminance'] or 0 for r in kept], dtype=np.float64))

    if not paths:
        return []

    # Saturation and luminance distance (0..1, inverted)
    sat_sim = np.maximum(0.0, 1.0 - np.abs(src_sat - np.concatenate(sat_parts)) / 10.0)
    lum_sim = np.maximum(0.0, 1.0 - np.abs(src_lum - np.concatenate(lum_parts)) / 10.0)
    hist_sim = np.concatenate(rgb_parts if use_rgb else luma_parts)
    sim = hist_sim * 0.7 + sat_sim * 0.1 + lum_sim * 0.1 + mono_bonus * 0.1
    return _best_matches(zip(paths, sim.tolist()), min_similarity)


def _find_similar_person(conn, source, photo_path, min_similarity, vis_sql, vis_params, user_id=None):
    """Find photos containing the same person(s) via person_id or face embedding cosine."""
    import numpy as np
    from db.embedding_space import (
        active_embedding_model, expected_dim, model_filter_sql, tag_matches,
    )
    from utils.embedding import bytes_to_normalized_embedding

    # Get faces for source photo
    faces = conn.execute(
        "SELECT id, person_id, embedding, embedding_model FROM faces WHERE photo_path = ?",
        [photo_path],
    ).fetchall()

    if not faces:
        return [], 'no_faces'

    # Build visibility clause with 'p' alias for JOIN queries
    p_vis_sql, p_vis_params = get_visibility_clause(user_id, table_alias='p')

    person_ids = [f['person_id'] for f in faces if f['person_id']]

    if person_ids:
        # Fast path: find all photos sharing these person_ids
        placeholders = ','.join('?' * len(person_ids))
        rows = conn.execute(f"""
            SELECT DISTINCT f.photo_path as path, p.filename, p.date_taken, p.aggregate, p.aesthetic
            FROM faces f
            JOIN photos p ON p.path = f.photo_path
            WHERE f.person_id IN ({placeholders})
              AND f.photo_path != ?
              AND {p_vis_sql}
        """, person_ids + [photo_path] + p_vis_params).fetchall()

        results = [_similar_result(dict(r), 1.0) for r in rows]
        results.sort(key=lambda x: x.get('date_taken') or '', reverse=True)
        return results[:500], None

    # Slow path: cosine similarity on face embeddings. Only the active model's
    # space is compared: a dot product across models is meaningless (and across
    # lengths, an error).
    model = active_embedding_model()
    dim = expected_dim(model)
    model_sql, model_params = model_filter_sql(model, 'f.embedding_model')
    src_embeddings = []
    for f in faces:
        if not tag_matches(f['embedding_model'], model):
            continue
        e = bytes_to_normalized_embedding(f['embedding'], dim)
        if e is not None:
            src_embeddings.append(e)

    if not src_embeddings:
        return [], 'no_faces'

    batches = iter_batches(conn, f"""
        SELECT f.photo_path as path, f.embedding
        FROM faces f
        JOIN photos p ON p.path = f.photo_path
        WHERE f.photo_path != ? AND f.embedding IS NOT NULL AND {model_sql} AND {p_vis_sql}
    """, [photo_path] + model_params + p_vis_params, _SIMILAR_BATCH)

    # Group best similarity per photo
    photo_sims: dict = {}
    for rows in batches:
        rows = [r for r in rows if len(r['embedding']) == dim * 4]
        if not rows:
            continue
        candidates = np.frombuffer(b''.join(r['embedding'] for r in rows), dtype=np.float32)
        candidates = candidates.reshape(len(rows), dim)
        norms = np.sqrt(_row_dots(candidates, candidates))
        usable = ~(norms < 1e-10)
        candidates = candidates / np.where(usable, norms, 1.0)[:, None]
        best = np.fmax.reduce(
            [_row_dots(np.broadcast_to(src, candidates.shape), candidates) for src in src_embeddings])
        best = np.where(best > 0, best, 0.0)
        for r, keep, sim in zip(rows, usable.tolist(), best.tolist()):
            if keep and sim > photo_sims.get(r['path'], -1.0):
                photo_sims[r['path']] = sim

    # ``min_similarity`` applies to the rounded value in this mode.
    rounded = ((path, round(sim, 4)) for path, sim in photo_sims.items())
    return _match_results(conn, _best_matches(rounded, min_similarity)), None


# Mode-specific default min_similarity values
_MODE_DEFAULT_MIN_SIM = {
    'visual': 0.40,
    'color': 0.40,
    'person': 0.0,
}


@router.get("/api/similar_photos/{photo_path:path}", response_model=SimilarPhotosResponse,
            response_model_exclude_unset=True)
async def api_similar_photos(
    photo_path: str,
    mode: str = Query("visual"),
    limit: int = Query(20, ge=1, le=500),
    offset: int = Query(0, ge=0),
    min_similarity: Optional[float] = Query(None, ge=0.0, le=1.0, allow_inf_nan=False),
    full: int = Query(0),
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Find similar photos using different similarity modes (async).

    Modes:
      - visual: scored on the features both photos carry -- pHash similarity
        (30%) + CLIP/SigLIP cosine (70%) when both are shared, the one shared
        feature at full weight otherwise; a photo sharing neither is never
        listed. ``total`` counts the complete thresholded set.
      - color: histogram intersection + saturation/luminance distance
      - person: same person_id or face embedding cosine similarity

    ``message`` is a machine code set when the source photo cannot be compared
    at all: ``no_visual_features``, ``no_histogram`` or ``no_faces``.

    The heavy numpy + DB scan inside _find_similar_* runs in a worker thread via
    asyncio.to_thread, keeping the event loop free.  Source loading and result
    enrichment run on the async connection.
    """
    if not VIEWER_CONFIG.get('features', {}).get('show_similar_button', True):
        raise HTTPException(status_code=503, detail='Similar photos feature is disabled')

    if mode not in _MODE_DEFAULT_MIN_SIM:
        mode = 'visual'

    effective_min_sim = min_similarity if min_similarity is not None else _MODE_DEFAULT_MIN_SIM[mode]
    user_id = user.user_id if user else None
    vis_sql, vis_params = get_visibility_clause(user_id)

    # Read before the source SELECT: a commit landing between the two then
    # invalidates the cached ranking instead of being hidden behind it.
    change_token = await asyncio.to_thread(db_change_token, str(_database.DEFAULT_DB_PATH))
    try:
        async with get_async_db() as conn:
            cur = await conn.execute(f"""
                SELECT path, phash, clip_embedding, histogram_data, mean_saturation,
                       mean_luminance, is_monochrome,
                       aggregate, aesthetic, date_taken
                FROM photos WHERE path = ? AND {vis_sql}
            """, [photo_path] + vis_params)
            source_row = await cur.fetchone()
            await cur.close()

            if not source_row:
                raise HTTPException(status_code=404, detail='Photo not found')
            source = dict(source_row)

            def _run_similarity():
                with get_db() as sync_conn:
                    if mode == 'visual':
                        return _find_similar_visual(sync_conn, source, photo_path, effective_min_sim,
                                                    vis_sql, vis_params, offset, limit, change_token)
                    if mode == 'color':
                        return _find_similar_color(sync_conn, source, photo_path, effective_min_sim,
                                                   vis_sql, vis_params, offset, limit, change_token)
                    results, message = _find_similar_person(sync_conn, source, photo_path, effective_min_sim, vis_sql, vis_params, user_id=user_id)
                    return results[offset:offset + limit], len(results), message

            page_results, total_count, message = await asyncio.to_thread(_run_similarity)

            if full:
                page_results = await _enrich_similar_with_full_rows_async(page_results, conn, user_id)

            response = {
                'source': photo_path,
                'mode': mode,
                'similar': page_results,
                'total': total_count,
                'has_more': (offset + limit) < total_count,
            }
            if message:
                response['message'] = message
            return response

    except HTTPException:
        raise
    except (sqlite3.Error, ValueError, OverflowError):
        logger.exception("Failed to find similar photos")
        raise HTTPException(status_code=500, detail='Internal server error')


def _social_export_presets() -> dict:
    """Expose the configured social-export presets to the client menu."""
    cfg = _FULL_CONFIG.get('social_export', {}) or {}
    presets = [
        {'key': key, 'label_key': entry.get('label_key', key), 'aspect': entry.get('aspect', '')}
        for key, entry in (cfg.get('presets', {}) or {}).items()
    ]
    return {'presets': presets}


def _cull_capabilities() -> dict:
    """Whether the ``trash_rejects`` action on ``/api/cull/apply`` can succeed.

    Mirrors that endpoint's own two-part refusal (``export.py``): a 403 when
    ``viewer.cull.allow_trash`` is off, a 400 when the ``send2trash`` package
    is missing. ``allow_trash`` goes through the shared
    ``api.config.cull_allow_trash`` helper -- the same one ``export.py``
    calls before it acts -- so both readers coerce the raw config value with
    the same Python-truthiness rule and can never disagree about whether
    trashing is enabled, however the operator wrote the value.

    ``send2trash``'s importability is read from the module-scope
    ``HAS_SEND2TRASH`` constant (set once, at import time, the same
    once-at-import discipline ``db.connection`` uses for
    ``HAS_SQLITE_VEC`` -- a bare import suffices here, where that one needs
    a real load probe, because importing ``sqlite_vec`` does not prove the
    interpreter's SQLite can load its extension) rather than probed here.
    That constant is fixed for the life of the process: a ``pip install
    send2trash`` into a running venv is not reflected until the server
    restarts, so ``trash_available`` can keep reporting ``false`` right
    after an operator installs the package -- see the restart guidance on
    ``export.py``'s matching 400 detail.
    """
    allow_trash = cull_allow_trash(VIEWER_CONFIG)
    return {'allow_trash': allow_trash, 'trash_available': allow_trash and HAS_SEND2TRASH}


def _render_migration_status():
    """How many RAW rows still carry a thumbnail from the old render profile.

    ``/api/config`` is on the SPA's startup path, so the number comes from the
    ``stats_cache`` entry (``db.stats_cache.get_pending_render_count``) rather
    than from a scan of ``photos``: the exact count is recomputed at most once
    per TTL, and is refreshed outright by ``--refresh-thumbnails`` and
    ``--refresh-stats``.
    """
    from db.stats_cache import get_pending_render_count

    try:
        pending = get_pending_render_count()
    except sqlite3.Error:
        logger.debug("Could not read the render-migration count", exc_info=True)
        return {'pending': 0}
    return {'pending': pending}


@router.get("/api/config", response_model=ViewerConfigResponse, response_model_exclude_unset=True)
def api_config(user: Optional[CurrentUser] = Depends(get_optional_user)):
    """Get viewer configuration for Angular client initialization."""
    from api.config import is_multi_user_enabled, server_scoring_config
    from api.auth import is_edition_enabled, is_edition_authenticated
    from api.model_cache import vlm_known_unavailable
    from api.raw_processing import get_cull_styles
    from api.routers.search import search_threshold_default
    from api.place_search import endpoint as place_search_endpoint
    from utils.version import build_label, current_version
    from api.types import QUALITY_LEVELS, TYPE_LABELS, available_sort_options, populated_gated_cols, unavailable_columns

    def _map_tile_url() -> str:
        """The operator's ``viewer.map_tile_url``, or '' for the OSM default.

        The CSP permits tile images from 'self' and https: only, so an
        http:// absolute URL would silently render a grey map in the browser
        — refuse it here where the misconfiguration is visible, and keep
        same-origin paths (a tile server behind the same reverse proxy) and
        https:// URLs. Leaflet interpolates only {s}/{z}/{x}/{y}; a URL
        without the three coordinate placeholders throws synchronously in
        every browser instead of failing per tile, so it is refused too.
        """
        url = str(VIEWER_CONFIG.get('map_tile_url', '') or '').strip()
        if not url:
            return ''
        placeholders = set(re.findall(r'\{ *([\w_ -]+) *\}', url))
        # Leaflet interpolates only its own template variables, throws
        # synchronously on an unknown one, and cannot render without the three
        # coordinate placeholders — both shapes kill the whole map surface.
        known = {'s', 'z', 'x', 'y', 'r'}
        if not placeholders <= known or not {'z', 'x', 'y'} <= placeholders:
            logger.warning("viewer.map_tile_url must interpolate exactly Leaflet's variables "
                           "{s}/{r}/{z}/{x}/{y}, always including {z}/{x}/{y}; got %r", url)
            return ''
        if url.startswith('/') and not url.startswith('//'):
            return url
        if urlparse(url).scheme == 'https' and urlparse(url).netloc and '@' not in urlparse(url).netloc:
            return url
        logger.warning("viewer.map_tile_url must be a same-origin path starting with a single '/' "
                       "or an https:// URL (the CSP blocks other image sources); got %r", url)
        return ''

    def _map_tile_attribution() -> str:
        """``viewer.map_tile_attribution``, guarded like its siblings: the
        JSON-schema string constraint is advisory, and a non-string value
        would fail the /api/config response model on every request."""
        raw = VIEWER_CONFIG.get('map_tile_attribution', '')
        if isinstance(raw, str):
            return raw
        logger.warning("viewer.map_tile_attribution must be a string; got %r", raw)
        return ''

    def _map_tile_max_zoom() -> int:
        """``viewer.map_tile_max_zoom``, guarded like the URL: the JSON-schema
        integer constraint is advisory, and an unparseable value would 500 the
        SPA's startup endpoint on every request. Clamped to Leaflet's sane range;
        JSON booleans are ints to Python (``int(True) == 1``) and rejected."""
        raw = VIEWER_CONFIG.get('map_tile_max_zoom', 19)
        # json.load accepts NaN/Infinity, and int() of those raises.
        if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw):
            logger.warning("viewer.map_tile_max_zoom must be an integer; got %r", raw)
            return 19
        return max(0, min(int(raw), 30))

    features = dict(VIEWER_CONFIG.get('features', {}))
    with get_db() as conn:
        populated_scores = populated_gated_cols(conn)
        sort_options, sort_options_grouped = available_sort_options(populated_scores)
        has_embeddings = conn.execute(
            "SELECT 1 FROM photos WHERE clip_embedding IS NOT NULL LIMIT 1"
        ).fetchone() is not None
        if not has_embeddings:
            features['show_similar_button'] = False
            features['show_semantic_search'] = False
        else:
            features.setdefault('show_semantic_search', True)
        if vlm_known_unavailable():
            features['show_captions'] = False
            features['show_vlm_critique'] = False
        features.setdefault('show_albums', True)
        features.setdefault('show_critique', True)
        features.setdefault('show_vlm_critique', False)
        features.setdefault('show_folders', True)
        features.setdefault('show_my_taste', True)
        features.setdefault('show_scenes', True)
        features.setdefault('show_junk_sweep', True)
        features.setdefault('show_social_export', True)

        # Check if albums table exists
        try:
            conn.execute("SELECT 1 FROM albums LIMIT 0")
        except sqlite3.OperationalError:
            features['show_albums'] = False

    config = {
        'sort_options': sort_options,
        'sort_options_grouped': sort_options_grouped,
        'unavailable_metrics': unavailable_columns(),
        'populated_scores': sorted(populated_scores),
        'quality_levels': QUALITY_LEVELS,
        'type_labels': TYPE_LABELS,
        'defaults': VIEWER_CONFIG['defaults'],
        'pagination': VIEWER_CONFIG['pagination'],
        'display': VIEWER_CONFIG['display'],
        'badges': VIEWER_CONFIG['badges'],
        'clipping': VIEWER_CONFIG['clipping'],
        'features': features,
        'quality_thresholds': VIEWER_CONFIG['quality_thresholds'],
        'social_export': _social_export_presets(),
        'cull_styles': get_cull_styles(),
        'cull': _cull_capabilities(),
        'moment_confidence_min': VIEWER_CONFIG.get('moment_confidence_min', 0),
        'notification_duration_ms': VIEWER_CONFIG.get('notification_duration_ms', 2000),
        'search_threshold_default': search_threshold_default(),
        'place_search_enabled': bool(place_search_endpoint()),
        'map_tile_url': _map_tile_url(),
        'map_tile_attribution': _map_tile_attribution(),
        'map_tile_max_zoom': _map_tile_max_zoom(),
        'translation_target_language': _FULL_CONFIG.get('translation', {}).get('target_language', ''),
        'is_multi_user': is_multi_user_enabled(),
        'edition_enabled': is_edition_enabled(),
        'edition_authenticated': is_edition_authenticated(user),
        'render_migration': _render_migration_status(),
    }
    # The exact release and build tell a visitor which known issues apply, so a
    # locked install names them only to a caller who can already read the library.
    if user is not None and user.is_authenticated:
        config['version'] = current_version()
        config['build'] = build_label() or None
    try:
        config['face_merge_threshold'] = server_scoring_config().get_face_clustering_settings()['merge_threshold']
    except ValueError:
        # No thresholds_by_model entry for the active model: omit the field and let the
        # client wait for the first /merge_suggestions response rather than guess a default.
        logger.warning("No merge threshold for the active face model; omitting face_merge_threshold")
    return config
