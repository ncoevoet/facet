"""
Burst culling router — burst group listing and selection for culling mode,
plus similarity-based group culling using CLIP/SigLIP embeddings.

Uses precomputed burst_group_id from the database (populated by --recompute-burst).
Groups marked as burst_reviewed=1 are skipped so confirmed decisions persist.
"""

import hashlib
import json
import logging
import random
import re
import sqlite3
import threading
import time
from collections import Counter, OrderedDict
from copy import deepcopy
from dataclasses import dataclass, field
from itertools import groupby
from typing import Literal, NamedTuple, Optional, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from api import culling_cursor, organization_capture
from api.agent import live_updates
from api.auth import CurrentUser, get_optional_user, require_edition
from api.config import _FULL_CONFIG, config_number
from api.database import get_db
from api.subject_bbox import parse_subject_bbox
from api.db_helpers import (
    get_visibility_clause, paginate, is_multi_user_enabled, get_photos_from_clause,
    get_preference_columns,
    trigger_auto_retrain, commit_culling_decision, follow_decisions, record_culling_decision, set_photos_rejected, set_photos_kept,
    album_filter_clause, time_window_clauses, window_or_400,
    scope_cache_key, scope_sql as path_scope_sql, NO_VISIBILITY_SQL,
    is_file_state_available, on_disk_where,
    SEQUENCE_OVERRIDE_SELECT, SEQUENCE_OVERRIDE_PENDING_SELECT, NOT_IN_KEEP_WHOLE_SET_SQL, PHOTO_NOT_IN_KEEP_WHOLE_SET_SQL,
    KEEP_WHOLE_SET_KINDS, HIDE_BURSTS_SQL,
)
from api.similarity_groups import _get_similarity_config, _lone_in_burst_sql, compute_similarity_groups
from api.routers.scenes import compute_scenes, apply_scene_cull, SceneConfirmBody
from processing.burst_score import burst_weights_from_config, compute_burst_score
from db.connection import select_in_chunks
from db.made_from import stands_alone_paths
from db.stats_cache import cache_stats_best_effort
from utils.date_utils import parse_date
from db.thumbnails import thumbnail_sql
from db.sequence_overrides import (
    clear_sequence_overrides, existing_group_key, set_sequence_overrides,
)
from utils.panorama import HDR_PANORAMA, PANORAMA
from utils.sequence import BRACKET as BRACKET_KIND, exposure_value, ladder_gate_error
from api.models.culling import (
    AutoCullResponse, BurstGroupsResponse, CullingGroupsResponse, CullingPlanResponse,
    CullPlanRequest, CullProfilesResponse, KeeperHint, SuggestCullProfileResponse,
)

logger = logging.getLogger(__name__)


def _culling_visibility_clause(conn, user_id):
    """Visible photos whose file is still on disk.

    The darkroom never offers a photo Facet trashed or moved, or one confirmed
    missing (``photo_file_state``): its row stays for the taste model, but
    there is nothing left to review. A released schema without the table (an
    ``--auto-cull`` dry run must not migrate it) has no such photo to leave out.
    """
    vis_sql, vis_params = get_visibility_clause(user_id)
    return _on_disk_culling_scope(conn, vis_sql), vis_params


def _on_disk_culling_scope(conn, vis_sql):
    if vis_sql == NO_VISIBILITY_SQL:
        return vis_sql
    return f"({vis_sql}){on_disk_where(conn)}"


def _rejected_clause(user_id):
    """Return (from_clause, from_params, is_rejected_col) for filtering rejected photos."""
    from_clause, from_params = get_photos_from_clause(user_id)
    if user_id and is_multi_user_enabled():
        is_rejected_col = "COALESCE(up.is_rejected, 0)"
    else:
        is_rejected_col = "COALESCE(photos.is_rejected, 0)"
    return from_clause, from_params, is_rejected_col


_CULLING_PHOTO_COLS = (
    'filename', 'date_taken', 'aggregate', 'aesthetic', 'tech_sharpness', 'is_blink',
    'eyes_open_score', 'expression_score', 'face_count', 'category',
    'sequence_kind', 'sequence_ev_offset',
)


def _culling_photo_columns(path_expr='path', burst=False, sequence_group=False):
    """The per-photo columns a culling feed selects, as one SELECT list.

    Stated once rather than in each feed's own copy: the burst, similar and
    bracket queries all want the same fields, and adding one used to mean
    finding every site by hand -- which is how the newest feed came to be
    written by copying the previous one. Rows are read by name throughout, so
    the extra columns go on the end rather than in a particular position.
    """
    cols = [path_expr, *_CULLING_PHOTO_COLS, SEQUENCE_OVERRIDE_SELECT,
            SEQUENCE_OVERRIDE_PENDING_SELECT]
    if burst:
        cols += ['is_burst_lead', 'burst_group_id']
    if sequence_group:
        cols += ['sequence_group_id']
    return ', '.join(cols)


router = APIRouter(tags=["burst_culling"])


# --- Request models ---

class BurstSelectionBody(BaseModel):
    burst_id: int
    keep_paths: list[str]
    # The members the caller showed. When given, only those are decided; a member of the group outside it
    # is neither rejected nor marked reviewed.
    paths: Optional[list[str]] = None
    seed: int = 0


class SimilarSelectionBody(BaseModel):
    paths: list[str]
    keep_paths: list[str]


class CullingConfirmBody(BaseModel):
    group_id: int
    type: Literal['burst', 'similar', 'lookalike', 'scene', 'bracket', 'panorama', 'hdr_panorama']
    # Non-empty for every feed type: `select_burst_photos` and
    # `select_similar_photos` operate on the whole named group, so an empty
    # `paths` here would leave an empty `keep_paths` rejecting everything in
    # it. Empty `keep_paths` with a non-empty `paths` stays legal -- that is
    # the legitimate "reject all of these" selection.
    paths: list[str] = Field(min_length=1, max_length=1000)
    keep_paths: list[str]


class CullingFacesBody(BaseModel):
    paths: list[str] = Field(max_length=1000)
    profile: Optional[str] = None


class CullingSubjectsBody(BaseModel):
    paths: list[str] = Field(max_length=1000)


class KeeperHintsBody(BaseModel):
    paths: list[str] = Field(max_length=1000)


class AutoCullBody(CullPlanRequest):
    dry_run: bool = True
    cursor: int = Field(0, ge=0)
    expected_digest: Optional[str] = None
    expected_state_digest: Optional[str] = None


class CullingPlanBody(CullPlanRequest):
    expected_digest: Optional[str] = None


# --- Helpers ---

def _get_burst_weights():
    """Read burst_scoring weights from scoring_config.json.

    Returns (aggregate, aesthetic, sharpness, blink, eyes, expression). The eyes
    and expression weights default to 0 so behavior is unchanged unless they are
    configured; when a photo has faces, they let open-eyes / composed-expression
    frames win near-ties within a burst.
    """
    from api.config import _FULL_CONFIG
    return burst_weights_from_config(_FULL_CONFIG.get('burst_scoring', {}))


def _compute_burst_score(photo):
    """Compute burst culling score for ranking photos within a group."""
    return compute_burst_score(photo, _get_burst_weights())


_keeper_optimizer_instance = None

_KEEPER_SKIP_COLS = ('thumbnail', 'histogram_data', 'caption_embedding')
_keeper_photo_cols_cache = None


def _keeper_optimizer():
    """Lazily-built WeightOptimizer for keeper feature construction (shared).

    Pinned to the API server's own config file (``api.config._CONFIG_PATH``) so
    the metric vectors built at inference match the config the server scores on;
    its db_path is unused for feature construction (only ``cfg`` is read).
    """
    global _keeper_optimizer_instance
    if _keeper_optimizer_instance is None:
        from db import DEFAULT_DB_PATH
        from api.config import _CONFIG_PATH
        from optimization.weight_optimizer import WeightOptimizer
        _keeper_optimizer_instance = WeightOptimizer(DEFAULT_DB_PATH, _CONFIG_PATH)
    return _keeper_optimizer_instance


def _keeper_head_for(conn, user_id):
    """Load the keeper head for this scope (user → global fallback), or None.

    None in external mode too: the one gate that lets every caller skip its
    per-group row queries and inference.
    """
    from api.config import server_config_path
    from optimization.keeper_head import load_keeper_head
    from optimization.learning_policy import learning_backend
    if learning_backend(server_config_path()) != 'native':
        return None
    head = load_keeper_head(conn, user_id, None)
    if head is None and user_id:
        head = load_keeper_head(conn, None, None)
    return head


def _keeper_photo_cols(conn):
    """Photo columns needed for keeper feature construction — every column except
    the heavy BLOBs the feature builder never reads (thumbnail, histogram_data,
    caption_embedding), so the per-group fetch skips tens of KB per row.

    Each name is ``photos.``-qualified so the same list is safe to select over a
    ``photos LEFT JOIN user_preferences`` (multi-user rejected filtering) where a
    bare ``is_rejected`` / ``star_rating`` / ``is_favorite`` would be ambiguous.
    """
    global _keeper_photo_cols_cache
    if _keeper_photo_cols_cache is None:
        names = [r[1] for r in conn.execute("PRAGMA table_info(photos)")]
        _keeper_photo_cols_cache = ', '.join(
            f"photos.{n}" for n in names if n not in _KEEPER_SKIP_COLS)
    return _keeper_photo_cols_cache


def _keeper_rows(conn, paths):
    """Photo rows (dicts) for a set of paths, chunked for SQLite limits.

    Projects out the heavy unused BLOBs (see ``_keeper_photo_cols``).
    """
    cols = _keeper_photo_cols(conn)
    return [dict(r) for r in select_in_chunks(
        conn, f"SELECT {cols} FROM photos WHERE path IN ({{placeholders}})", paths)]


def _for_each_group_probs(conn, groups, user_id, apply):
    """Load the keeper head once and call ``apply(group, photos, probs)`` for each
    group with a within-group keeper distribution. No-op without a trained head,
    and per-group when < 2 members match the head's embedding dim — so with no
    head, auto-cull output is byte-identical to the heuristic.
    """
    from optimization.keeper_head import keeper_probs_for_group
    head = _keeper_head_for(conn, user_id)
    if head is None:
        return
    optimizer = _keeper_optimizer()
    for group in groups:
        photos = group.get('photos') or []
        probs = keeper_probs_for_group(
            head, optimizer, _keeper_rows(conn, [p['path'] for p in photos]))
        if probs:
            apply(group, photos, probs)


def _apply_keeper_scores(conn, groups, user_id):
    """Overwrite each group photo's burst_score from the keeper head when trained.

    The head's within-group softmax is rescaled *relative to the group's best*
    (``10 * prob / max_prob``, so the best is always 10.0) rather than used
    directly: a raw ``10 * softmax`` shrinks with group size (a uniform group of
    N sits at 10/N), silently de-calibrating ``_auto_keep_split``'s absolute
    strictness margin on larger groups. The best-relative form is group-size
    independent, so the margin math stays calibrated; with no head, auto-cull
    output is byte-identical to the heuristic.

    The pre-keeper heuristic score is preserved under ``heuristic_burst_score``
    so absolute-quality gates (the Highlights ``highlights_min`` threshold) keep
    reading real quality — the rescaled best is always 10.0 and would otherwise
    pass any threshold. See ``_highlight_quality``.
    """
    def apply(group, photos, probs):
        p_max = max(probs.values())
        for p in photos:
            if p['path'] in probs:
                p.setdefault('heuristic_burst_score', p.get('burst_score'))
                p['burst_score'] = 10.0 * probs[p['path']] / p_max
    _for_each_group_probs(conn, groups, user_id, apply)


def _highlight_quality(photo):
    """Absolute-quality score for the Highlights ``highlights_min`` gate.

    When a keeper head rescaled ``burst_score`` (best-relative, always 10.0 for
    the group's best), that value no longer reflects absolute quality, so the
    gate must read the preserved heuristic score. Falls back to ``burst_score``
    when no keeper rescaling happened (no head, or < 2 matching members).
    """
    hs = photo.get('heuristic_burst_score')
    return (hs if hs is not None else photo.get('burst_score')) or 0


def attach_keeper_probs(conn, groups, user_id):
    """Annotate each group's photos with keeper_prob and the group's
    keeper_best_path when a trained head exists; zero cost otherwise.
    """
    def apply(group, photos, probs):
        group['keeper_best_path'] = max(probs, key=probs.get)
        for p in photos:
            p['keeper_prob'] = probs.get(p['path'])
    _for_each_group_probs(conn, groups, user_id, apply)


def attach_user_marks(conn, groups, user_id):
    """Stamp each photo of ``groups`` with the caller's ``is_rejected`` / ``is_favorite`` / ``star_rating`` / ``is_kept``.

    Read per request from the gallery's own per-user source (``user_preferences`` in multi-user mode, the
    ``photos`` columns otherwise), never taken from the memoised enrichment: a mark the user or an assistant
    set a moment ago must show on the next page fetch. 0/1 ints and a 0-5 rating, like the gallery rows.
    """
    from db.preview_versions import attach_preview_versions
    attach_preview_versions(conn, [p for g in groups for p in g.get('photos') or []])
    paths = [p['path'] for g in groups for p in g.get('photos') or [] if p.get('path')]
    if not paths:
        return
    from api.logical_culling import read_culling_labels
    labels = read_culling_labels(conn, user_id, set(paths), include_kept=True)
    marks = {path: (value.rejected, value.favorite, value.star, value.kept)
             for path, value in labels.items()}
    for group in groups:
        for photo in group.get('photos') or []:
            rejected, favorite, rating, kept = marks.get(photo.get('path'), (0, 0, 0, 0))
            photo['is_rejected'] = int(rejected)
            photo['is_favorite'] = int(favorite)
            photo['star_rating'] = int(rating)
            photo['is_kept'] = int(kept)


def _get_face_thresholds(profile=None):
    """Culling face-signal cutoffs from scoring_config face_detection.

    Returns (eyes_closed_max, poor_expression_min): eyes_open_score (0-10)
    at/below the former counts as closed, expression/smile (0-10) below the
    latter counts as poor. Exposed to the client via the /culling-group/faces
    ``thresholds`` object so both sides read one source. A named ``profile``
    (genre preset) overrides the global face_detection cutoffs so the darkroom
    badges/blink flags reflect the chosen genre (wedding is stricter on eyes,
    sports/wildlife relax them).
    """
    fd = _FULL_CONFIG.get('face_detection', {})
    eyes_closed_max = config_number(fd, 'eyes_closed_max', default=4.0, name='face_detection.eyes_closed_max')
    poor_expression_min = config_number(fd, 'poor_expression_min', default=4.0, name='face_detection.poor_expression_min')
    prof = _resolve_cull_profile(profile)
    if prof:
        eyes_closed_max = config_number(prof, 'eyes_closed_max', default=eyes_closed_max, name='cull_profile.eyes_closed_max')
        poor_expression_min = config_number(prof, 'poor_expression_min', default=poor_expression_min, name='cull_profile.poor_expression_min')
    return (eyes_closed_max, poor_expression_min)


def _get_cull_profiles():
    """Genre-aware culling presets from scoring_config ``cull_profiles``.

    Returns ``(profiles, default)``: ``profiles`` maps a profile id to its knob
    bundle (strictness / keeper budget / face cutoffs / similarity threshold),
    ``default`` names the fallback profile.
    """
    from api.config import _FULL_CONFIG
    cp = _FULL_CONFIG.get('cull_profiles', {}) or {}
    return (
        cp.get('profiles', {}) or {},
        cp.get('default', ''),
    )


def _resolve_cull_profile(name):
    """Return the profile knob bundle for ``name``, or None if unknown/empty."""
    if not name:
        return None
    profiles, _ = _get_cull_profiles()
    return profiles.get(name)


# Thresholds for deriving a plain-language cull reason from already-loaded
# signals. Kept conservative so reasons only appear when clearly meaningful.
# The eyes/expression cutoffs come from scoring_config (_get_face_thresholds).
_CULL_SHARP_DELTA = 1.0           # tech_sharpness gap vs best before flagging "soft"
_CULL_AESTHETIC_DELTA = 0.5       # aesthetic gap vs best before flagging "lower aesthetic"
_CULL_AGGREGATE_DELTA = 0.3       # aggregate gap vs best before flagging "lower overall"


def _compute_cull_reason(photo, best):
    """Return a stable machine reason key for why ``photo`` ranks below ``best``.

    Returns a dict ``{'key': <str>, 'value': <float|None>}`` translated client-side
    via the i18n ``culling.reason.*`` keys. ``best`` is the group's auto-best photo
    dict (same photo when called on the best one, yielding the 'best' key).

    Derived only from fields already loaded for the group (no full critique call).
    Ordering matches user priority: blink/eyes first, then sharpness, aesthetic,
    overall. Falls back to 'lower_overall' when the photo simply scores lower.
    """
    if photo is best or (best is not None and photo.get('path') == best.get('path')):
        return {'key': 'best', 'value': None}

    has_face = (photo.get('face_count') or 0) > 0
    eyes_closed_max, expression_min = _get_face_thresholds()

    # 1. Blink / eyes closed (face photos only) — highest-priority defect.
    if photo.get('is_blink'):
        return {'key': 'eyes_closed', 'value': None}
    if has_face:
        eyes = photo.get('eyes_open_score')
        if eyes is not None and eyes <= eyes_closed_max:
            return {'key': 'eyes_closed', 'value': None}

    # 2. Softer than the best frame.
    sharp = photo.get('tech_sharpness')
    best_sharp = best.get('tech_sharpness') if best else None
    if sharp is not None and best_sharp is not None and (best_sharp - sharp) >= _CULL_SHARP_DELTA:
        return {'key': 'soft', 'value': None}

    # 3. Poorer expression than the best frame (face photos only).
    if has_face:
        expr = photo.get('expression_score')
        best_expr = best.get('expression_score') if best else None
        if (expr is not None and best_expr is not None
                and expr < expression_min and best_expr - expr >= 1.0):
            return {'key': 'expression', 'value': None}

    # 4. Lower aesthetic appeal.
    aes = photo.get('aesthetic')
    best_aes = best.get('aesthetic') if best else None
    if aes is not None and best_aes is not None and (best_aes - aes) >= _CULL_AESTHETIC_DELTA:
        return {'key': 'lower_aesthetic', 'value': None}

    # 5. Catch-all: lower overall score.
    agg = photo.get('aggregate')
    best_agg = best.get('aggregate') if best else None
    if agg is not None and best_agg is not None and (best_agg - agg) >= _CULL_AGGREGATE_DELTA:
        return {'key': 'lower_overall', 'value': None}

    return {'key': 'near_duplicate', 'value': None}


def _dominant_category(photos, best_path):
    """Representative content category for a group.

    Burst/similar groups are near-duplicates, so the keeper (best_path) defines
    the category; falls back to the most common category when the keeper has none.
    Returns None when no photo carries a category.
    """
    by_path = {p.get('path'): p.get('category') for p in photos}
    keeper = by_path.get(best_path)
    if keeper:
        return keeper
    present = [p.get('category') for p in photos if p.get('category')]
    if not present:
        return None
    return Counter(present).most_common(1)[0][0]


def _format_group(photos, burst_group_id):
    """Format a burst group for the API response."""
    scored = []
    for p in photos:
        scored.append({
            'path': p['path'],
            'filename': p['filename'],
            'aggregate': p.get('aggregate'),
            'aesthetic': p.get('aesthetic'),
            'tech_sharpness': p.get('tech_sharpness'),
            'is_blink': p.get('is_blink') or 0,
            'eyes_open_score': p.get('eyes_open_score'),
            'expression_score': p.get('expression_score'),
            'face_count': p.get('face_count') or 0,
            'is_burst_lead': p.get('is_burst_lead') or 0,
            'date_taken': p.get('date_taken'),
            'burst_score': round(_compute_burst_score(p), 2),
            'sequence_kind': p.get('sequence_kind'),
            'sequence_ev_offset': p.get('sequence_ev_offset'),
            'sequence_override': p.get('sequence_override'),
            'sequence_override_pending': p.get('sequence_override_pending'),
        })

    scored.sort(key=lambda x: x['burst_score'], reverse=True)
    best_path = scored[0]['path'] if scored else None

    best = scored[0] if scored else None
    for p in scored:
        p['cull_reason'] = _compute_cull_reason(p, best)

    return {
        'burst_id': burst_group_id,
        'photos': scored,
        'best_path': best_path,
        'count': len(scored),
        'category': _dominant_category(photos, best_path),
        'sequence_kind': _group_sequence_kind(scored),
    }


def _group_sequence_kind(photos):
    """The sequence kind when every frame belongs to one, else None.

    Only an unmixed group earns the label. The burst, similar and scene feeds
    leave set frames out (``NOT_IN_KEEP_WHOLE_SET_SQL``), so a group they build
    is never mixed; a mixed list still answers None, never a set kind, because
    its ordinary frames are competing takes.
    """
    kinds = {p.get('sequence_kind') for p in photos}
    if len(kinds) == 1:
        return kinds.pop()
    return None


# --- Shared burst query logic ---

@dataclass(frozen=True)
class _LogicalBurstSelection:
    source_sql: str
    source_params: list
    member_where: str
    member_params: list
    groups_sql: str
    group_params: list


def _logical_burst_selection(conn, user_id, vis_sql, vis_params, exclude_rejected,
                             album_id=None, date_from=None, date_to=None):
    from api.logical_culling import has_groups
    if not has_groups(conn):
        return None
    from api.logical_collection import source, album_predicate
    columns = list(dict.fromkeys(['path', *_CULLING_PHOTO_COLS, 'star_rating', 'is_favorite',
                                 'is_kept', 'is_rejected', 'is_burst_lead', 'burst_group_id', 'burst_reviewed']))
    personal = is_multi_user_enabled()
    collection = source(columns, owner=(user_id or '') if personal else '', multi_user=personal,
                        visibility_sql=vis_sql, visibility_params=vis_params,
                        file_state='on_disk' if is_file_state_available(conn) else None)
    album_sql, album_params = album_predicate(album_id)
    window, window_params = time_window_clauses(date_from, date_to)
    qualifier = ' AND '.join(['burst_reviewed IS NOT 1', *window])
    member_where = (f'burst_group_id IS NOT NULL AND {NOT_IN_KEEP_WHOLE_SET_SQL} '
                    f'AND ({_on_disk_culling_scope(conn, vis_sql)}) AND ({album_sql})')
    if exclude_rejected:
        member_where += ' AND COALESCE(photos.is_rejected,0)=0'
    member_params = [*vis_params, *album_params]
    # A window qualifies a group; its tail remains available outside the window.
    # Count complete logical membership before deciding whether the group exists.
    groups_sql = (f'SELECT burst_group_id FROM {collection.sql} WHERE {member_where} '
                  f'GROUP BY burst_group_id HAVING COUNT(*)>=2 AND MAX(CASE WHEN {qualifier} THEN 1 ELSE 0 END)=1')
    return _LogicalBurstSelection(collection.sql, collection.params, member_where, member_params,
                                  groups_sql, [*collection.params, *member_params, *window_params])


def _query_logical_bursts(conn, selection, page, per_page):
    total = conn.execute(f'SELECT COUNT(*) FROM ({selection.groups_sql})', selection.group_params).fetchone()[0]
    ordered = selection.groups_sql + ' ORDER BY burst_group_id'
    params = list(selection.group_params)
    pages = 1
    if page is not None and per_page is not None:
        pages, offset = paginate(total, page, per_page)
        ordered += ' LIMIT ? OFFSET ?'
        params.extend([per_page, offset])
    ids = [row[0] for row in conn.execute(ordered, params)]
    if not ids:
        return [], total, pages
    placeholders = ','.join('?' for _ in ids)
    rows = conn.execute(
        f'SELECT {_culling_photo_columns("photos.path", burst=True)} FROM {selection.source_sql} '
        f'WHERE {selection.member_where} AND burst_group_id IN ({placeholders}) ORDER BY burst_group_id,date_taken,photos.path',
        [*selection.source_params, *selection.member_params, *ids]).fetchall()
    groups = [_format_group([dict(row) for row in members], key)
              for key, members in groupby(rows, key=lambda row: row['burst_group_id'])]
    return groups, total, pages


def _query_burst_groups(conn, vis_sql, vis_params, page=None, per_page=None, exclude_rejected=False,
                        user_id=None, album_id=None, date_from=None, date_to=None):
    from comparison.training_scope import read_snapshot
    with read_snapshot(conn):
        logical = _logical_burst_selection(conn, user_id, vis_sql, vis_params, exclude_rejected,
                                           album_id, date_from, date_to)
        if logical is not None:
            return _query_logical_bursts(conn, logical, page, per_page)
        return _query_physical_burst_groups(conn, _on_disk_culling_scope(conn, vis_sql), vis_params, page, per_page, exclude_rejected,
                                            user_id, album_id, date_from, date_to)


def _query_physical_burst_groups(conn, vis_sql, vis_params, page=None, per_page=None, exclude_rejected=False,
                        user_id=None, album_id=None, date_from=None, date_to=None):
    """Query unreviewed burst groups and their photos.

    If page/per_page are given, returns (groups, total_groups, total_pages) with
    pagination applied.  Otherwise returns (groups, total_groups, 1) for all groups.
    Each group is a dict from ``_format_group`` keyed by burst_group_id.

    ``album_id``/``date_from``/``date_to`` scope which groups qualify (the
    selection queries). The capture-time window is intentionally NOT applied to
    the member fetch, so a burst whose lead sits at a scene boundary still
    returns all of its tail frames; only album membership scopes the members.
    """
    album_sql, album_params = album_filter_clause(album_id)
    window_clauses, window_params = time_window_clauses(date_from, date_to)
    # A bracket or panorama frame is never a competing take: the set is culled
    # whole in its own feed, so it is left out of both the qualifying count and
    # the members, and a burst left with one ordinary frame is no group at all.
    sel_sql = (f" AND {PHOTO_NOT_IN_KEEP_WHOLE_SET_SQL} AND {album_sql}"
               + "".join(f" AND {c}" for c in window_clauses))
    sel_params = album_params + window_params
    member_sql = f" AND {PHOTO_NOT_IN_KEEP_WHOLE_SET_SQL} AND {album_sql}"
    member_params = album_params

    if exclude_rejected:
        from_clause, from_params, is_rejected_col = _rejected_clause(user_id)
        sel_where = (f"burst_group_id IS NOT NULL AND burst_reviewed IS NOT 1 "
                     f"AND {vis_sql} AND {is_rejected_col} = 0{sel_sql}")
        sel_base_params = from_params + vis_params + sel_params
        count_row = conn.execute(
            f"SELECT COUNT(*) as cnt FROM (SELECT burst_group_id FROM {from_clause} "
            f"WHERE {sel_where} GROUP BY burst_group_id HAVING COUNT(*) >= 2)",
            sel_base_params,
        ).fetchone()
        total_groups = count_row['cnt'] if count_row else 0
        order_sql = (f"SELECT burst_group_id FROM {from_clause} WHERE {sel_where} "
                     f"GROUP BY burst_group_id HAVING COUNT(*) >= 2 ORDER BY burst_group_id")
    else:
        # Counted over the members the fetch below returns, so a burst left with
        # one ordinary frame is neither counted nor paged; the window and the
        # reviewed flag only qualify a group (as in the logical path).
        qualifier = " AND ".join(["burst_reviewed IS NOT 1", *window_clauses])
        groups_sql = (f"SELECT burst_group_id FROM photos "
                      f"WHERE burst_group_id IS NOT NULL AND {vis_sql}{member_sql} "
                      f"GROUP BY burst_group_id "
                      f"HAVING COUNT(*) >= 2 AND MAX(CASE WHEN {qualifier} THEN 1 ELSE 0 END) = 1")
        sel_base_params = vis_params + member_params + window_params
        count_row = conn.execute(
            f"SELECT COUNT(*) as cnt FROM ({groups_sql})", sel_base_params,
        ).fetchone()
        total_groups = count_row['cnt'] if count_row else 0
        order_sql = groups_sql + " ORDER BY burst_group_id"

    if page is not None and per_page is not None:
        total_pages, offset = paginate(total_groups, page, per_page)
        group_ids = conn.execute(order_sql + " LIMIT ? OFFSET ?",
                                 sel_base_params + [per_page, offset]).fetchall()
    else:
        total_pages = 1
        group_ids = conn.execute(order_sql, sel_base_params).fetchall()

    gid_list = [row['burst_group_id'] for row in group_ids]
    formatted = []
    if gid_list:
        placeholders = ','.join('?' * len(gid_list))
        if exclude_rejected:
            from_clause, from_params, is_rejected_col = _rejected_clause(user_id)
            all_photos = conn.execute(
                f"""SELECT {_culling_photo_columns('photos.path', burst=True)}
                    FROM {from_clause}
                    WHERE burst_group_id IN ({placeholders}) AND {vis_sql}
                      AND {is_rejected_col} = 0{member_sql}
                    ORDER BY burst_group_id, date_taken, photos.path""",
                from_params + gid_list + vis_params + member_params,
            ).fetchall()
        else:
            all_photos = conn.execute(
                f"""SELECT {_culling_photo_columns(burst=True)}
                    FROM photos
                    WHERE burst_group_id IN ({placeholders}) AND {vis_sql}{member_sql}
                    ORDER BY burst_group_id, date_taken, photos.path""",
                gid_list + vis_params + member_params,
            ).fetchall()

        for gid, group_photos in groupby(all_photos, key=lambda p: p['burst_group_id']):
            photos_list = [dict(p) for p in group_photos]
            if len(photos_list) >= 2:
                formatted.append(_format_group(photos_list, gid))

    return formatted, total_groups, total_pages


# --- Endpoints ---

@router.get("/api/burst-groups", response_model=BurstGroupsResponse, response_model_exclude_unset=True)
def get_burst_groups(
    user: Optional[CurrentUser] = Depends(get_optional_user),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
):
    """Return unreviewed burst groups for culling mode.

    Uses precomputed burst_group_id. Groups where burst_reviewed=1 are excluded.
    """
    with get_db() as conn:
        try:
            user_id = user.user_id if user else None
            vis_sql, vis_params = get_visibility_clause(user_id)
            formatted, total_groups, total_pages = _query_burst_groups(
                conn, vis_sql, vis_params, page=page, per_page=per_page, user_id=user_id,
            )
            return {
                'groups': formatted,
                'total_groups': total_groups,
                'page': page,
                'per_page': per_page,
                'total_pages': total_pages,
            }
        except sqlite3.Error:
            logger.exception("Failed to fetch burst groups")
            raise HTTPException(status_code=500, detail='Internal server error')


def _mark_burst_reviewed(conn, keep_paths, reject_paths):
    """Flag a confirmed burst group: keeps become leads, rejects lose the lead.

    Both sides are marked burst_reviewed=1. Shared by the manual confirm
    (``select_burst_photos``) and the auto-cull apply so the mark SQL lives once.
    """
    organization_capture.mark_reviewed(conn)
    if keep_paths:
        placeholders = ','.join('?' * len(keep_paths))
        conn.execute(
            f"UPDATE photos SET is_burst_lead = 1, burst_reviewed = 1 WHERE path IN ({placeholders})",
            keep_paths,
        )
    if reject_paths:
        placeholders = ','.join('?' * len(reject_paths))
        conn.execute(
            f"UPDATE photos SET is_burst_lead = 0, burst_reviewed = 1 WHERE path IN ({placeholders})",
            reject_paths,
        )


def _mark_similarity_reviewed(conn, paths, vis_sql, vis_params):
    """Flag every visible photo in a confirmed similarity group as reviewed.

    Shared by the manual confirm (``select_similar_photos``) and the auto-cull
    apply so the mark SQL lives once.
    """
    organization_capture.mark_reviewed(conn)
    if paths:
        placeholders = ','.join('?' * len(paths))
        conn.execute(
            f"UPDATE photos SET similarity_reviewed = 1 WHERE path IN ({placeholders}) AND {vis_sql}",
            paths + vis_params,
        )


def _sequence_members(rows):
    """Paths among ``rows`` (each exposing ``path`` and ``sequence_kind``) that
    belong to a keep-whole sequence set (bracket/panorama/hdr_panorama).

    These frames must never enter ``record_culling_pairs``: a comparison pair
    there would teach the ranker how the set was shot -- which frame of a pan,
    which rung of an exposure ladder -- rather than any quality judgement.
    Handed to ``db_helpers.record_culling_decision`` by every feed that writes
    pairs: the burst, similar and scene confirms, and the ``/api/culling/auto``
    sweep. The true keep-whole route (``_confirm_sequence_group``) records no
    pairs at all, so it needs no such filter.

    ``rows`` may be ``sqlite3.Row`` objects from an explicit
    ``SELECT path, sequence_kind`` or the plain dicts the group builders assemble
    (``_score_burst_group`` and friends), so the key is read the same tolerant
    way ``_group_sequence_kind`` reads it -- a group builder that stops carrying
    the column must fail loudly at its own gate, not silently return an empty
    set here and let sequence frames into the ranker.
    """
    return {
        r['path'] for r in rows
        if ('sequence_kind' in r.keys() and r['sequence_kind'] in KEEP_WHOLE_SET_KINDS)
    }


@router.post("/api/burst-groups/select")
def select_burst_photos(
    body: BurstSelectionBody,
    user: CurrentUser = Depends(require_edition),
):
    """Mark selected photos as 'kept' and others as burst rejects.

    Sets is_burst_lead=1 for kept photos, is_rejected=1 for non-kept,
    and burst_reviewed=1 for all photos in the group.

    A bracket or panorama frame named here is left untouched -- neither kept,
    rejected nor marked reviewed. The feeds no longer put one in a burst (a set
    is culled whole in its own feed), but a stale client or an assistant can
    still send one, and rejecting it would split the set and overwrite the Keep
    the user gave it there (issue #584). A wholly-set body never gets here:
    ``confirm_culling_group`` routes it to ``_confirm_sequence_group``.
    """
    with get_db() as conn:
        try:
            user_id = user.user_id if user else None
            vis_sql, vis_params = _culling_visibility_clause(conn, user_id)

            # Fetch photos in this burst group
            photos = conn.execute(
                f"""SELECT path, sequence_kind FROM photos
                    WHERE burst_group_id = ? AND {vis_sql}""",
                [body.burst_id] + vis_params,
            ).fetchall()

            if not photos:
                raise HTTPException(status_code=404, detail='Burst group not found')

            group_paths = {p['path'] for p in photos}
            sequence_members = _sequence_members(photos)
            keep_set = set(body.keep_paths)

            # Validate that all keep_paths are in the burst group
            invalid = keep_set - group_paths
            if invalid:
                raise HTTPException(
                    status_code=400,
                    detail=f'Paths not in burst group: {list(invalid)[:3]}',
                )
            keep_set -= sequence_members

            # Batch update burst lead status and mark as reviewed
            decided = group_paths if body.paths is None else group_paths & set(body.paths)
            decided -= sequence_members
            keep_paths = list(keep_set)
            reject_paths = list(decided - keep_set)
            with organization_capture.action(conn, user_id):
                _mark_burst_reviewed(conn, keep_paths, reject_paths)
                if reject_paths:
                    set_photos_rejected(conn, reject_paths, user_id, agent=bool(user and user.is_agent_request))
                added = record_culling_decision(
                    conn, keep_paths, reject_paths, sequence_members,
                    user_id=user_id, group_type='burst', record=not user.is_agent_request,
                )
            commit_culling_decision(conn, user_id, added, decided)
            _invalidate_culling_groups_cache()
            return {'status': 'ok', 'kept': len(keep_set), 'rejected': len(reject_paths)}

        except HTTPException:
            raise
        except sqlite3.Error:
            logger.exception("Failed to select burst photos")
            raise HTTPException(status_code=500, detail='Internal server error')


# --- Similar Groups (AI Culling) ---

@router.get("/api/similar-groups")
def get_similar_groups(
    user: Optional[CurrentUser] = Depends(get_optional_user),
    threshold: float = Query(0.85, ge=0.5, le=0.99),
    page: int = Query(1, ge=1),
    per_page: int = Query(10, ge=1, le=50),
    seed: int = Query(0, ge=0),
):
    """Return groups of visually similar photos for AI culling.

    Uses CLIP/SigLIP embeddings to find visually similar photos across the
    entire library (not limited to temporal bursts). Groups are shuffled
    randomly using the provided seed for consistent pagination.
    """
    with get_db() as conn:
        try:
            user_id = user.user_id if user else None
            all_groups = compute_similarity_groups(conn, threshold=threshold, user_id=user_id)

            # Shuffle so the user sees different groups each session
            shuffled = list(all_groups)
            random.Random(seed).shuffle(shuffled)

            total_groups = len(shuffled)
            total_pages, offset = paginate(total_groups, page, per_page)
            page_groups = shuffled[offset:offset + per_page]

            # Batch-fetch all photos for this page in a single query
            vis_sql, vis_params = _culling_visibility_clause(conn, user_id)
            photos_by_group = _fetch_similar_group_photos(conn, page_groups, vis_sql, vis_params)

            formatted = []
            for group_idx, group in enumerate(page_groups):
                photo_list = photos_by_group.get(group_idx, [])
                formatted.append({
                    'burst_id': offset + group_idx,
                    'photos': photo_list,
                    'best_path': group['best_path'],
                    'count': group['count'],
                })

            return {
                'groups': formatted,
                'total_groups': total_groups,
                'page': page,
                'per_page': per_page,
                'total_pages': total_pages,
            }
        except sqlite3.Error:
            logger.exception("Failed to fetch similar groups")
            raise HTTPException(status_code=500, detail='Internal server error')


@router.post("/api/similar-groups/select")
def select_similar_photos(
    body: SimilarSelectionBody,
    user: CurrentUser = Depends(require_edition),
):
    """Mark selected photos as 'kept' and others as rejected within a similarity group.

    Accepts the full list of group photo paths and keep paths directly from the
    client, avoiding an expensive recomputation of all similarity groups.
    Non-kept photos are marked as is_rejected=1. A bracket or panorama frame in
    ``paths`` is left untouched, as in ``select_burst_photos`` (issue #584).
    """
    with get_db() as conn:
        try:
            user_id = user.user_id if user else None
            vis_sql, vis_params = _culling_visibility_clause(conn, user_id)

            group_paths = set(body.paths)
            keep_set = set(body.keep_paths)

            # Validate that all keep_paths are in the group
            invalid = keep_set - group_paths
            if invalid:
                raise HTTPException(
                    status_code=400,
                    detail=f'Paths not in similarity group: {list(invalid)[:3]}',
                )

            sequence_members = _sequence_members(select_in_chunks(
                conn,
                f"SELECT path, sequence_kind FROM photos WHERE path IN ({{placeholders}}) AND {vis_sql}",
                group_paths, after=vis_params,
            ))
            group_paths -= sequence_members
            keep_set -= sequence_members

            # Mark non-kept photos as rejected (per-user in multi-user mode, visibility-checked)
            reject_paths = list(group_paths - keep_set)
            with organization_capture.action(conn, user_id):
                # Mark ALL photos in the group as similarity_reviewed. The column
                # is guaranteed present by the lifespan-time init_database() migration
                # (see api/__init__.py:lifespan and db/schema.py:PHOTOS_COLUMNS).
                _mark_similarity_reviewed(conn, list(group_paths), vis_sql, vis_params)
                set_photos_rejected(conn, reject_paths, user_id, agent=bool(user and user.is_agent_request))
                added = record_culling_decision(
                    conn, keep_set, reject_paths, sequence_members,
                    user_id=user_id, group_type='similar', record=not user.is_agent_request,
                )

            # Invalidate similarity-groups cache: the kept photos now carry
            # similarity_reviewed=1 and must be excluded from subsequent group
            # computations. Read-time _filter_similar_groups only handles
            # is_rejected, so without this DELETE the cache may show kept
            # photos as still-unreviewed for up to the 1h TTL.
            conn.execute("DELETE FROM stats_cache WHERE key LIKE 'similarity_groups_%'")
            commit_culling_decision(conn, user_id, added, group_paths)
            _invalidate_culling_groups_cache()
            return {'status': 'ok', 'kept': len(keep_set), 'rejected': len(reject_paths)}

        except HTTPException:
            raise
        except sqlite3.Error:
            logger.exception("Failed to select similar photos")
            raise HTTPException(status_code=500, detail='Internal server error')


# --- Unified Culling Groups ---

def _burst_span(photos):
    """The seconds between the first and the last photo of a burst, and the reason that states them."""
    dates = [p.get('date_taken') for p in photos if p.get('date_taken')]
    time_delta_seconds = None
    reason = 'burst'
    if len(dates) >= 2:
        dates.sort()
        first = parse_date(dates[0])
        last = parse_date(dates[-1])
        if first and last:
            time_delta_seconds = round((last - first).total_seconds(), 1)
            if time_delta_seconds < 60:
                reason = f'{time_delta_seconds}s burst'
            else:
                reason = f'{round(time_delta_seconds / 60, 1)}m burst'
    return time_delta_seconds, reason


def _enrich_burst_group(group):
    """Add time_delta_seconds and a human-readable reason to a burst group."""
    time_delta_seconds, reason = _burst_span(group['photos'])
    return {
        'group_id': group['burst_id'],
        'type': 'burst',
        'reason': reason,
        'photos': group['photos'],
        'best_path': group['best_path'],
        'count': group['count'],
        'category': group.get('category'),
        'sequence_kind': group.get('sequence_kind'),
        'time_delta_seconds': time_delta_seconds,
    }


def _count_unreviewed_burst_groups(conn, vis_sql, vis_params, exclude_rejected=False, user_id=None):
    """Return the count of unreviewed burst groups."""
    logical = _logical_burst_selection(conn, user_id, vis_sql, vis_params, exclude_rejected)
    if logical is not None:
        return conn.execute(f'SELECT COUNT(*) FROM ({logical.groups_sql})', logical.group_params).fetchone()[0]
    vis_sql = _on_disk_culling_scope(conn, vis_sql)
    if exclude_rejected:
        from_clause, from_params, is_rejected_col = _rejected_clause(user_id)
        row = conn.execute(
            f"""SELECT COUNT(*) as cnt FROM (
                    SELECT burst_group_id
                    FROM {from_clause}
                    WHERE burst_group_id IS NOT NULL
                      AND burst_reviewed IS NOT 1
                      AND {PHOTO_NOT_IN_KEEP_WHOLE_SET_SQL}
                      AND {vis_sql}
                      AND {is_rejected_col} = 0
                    GROUP BY burst_group_id
                    HAVING COUNT(*) >= 2
                )""",
            from_params + vis_params,
        ).fetchone()
        return row['cnt'] if row else 0
    else:
        row = conn.execute(
            f"""SELECT COUNT(*) as cnt FROM (
                    SELECT burst_group_id
                    FROM photos
                    WHERE burst_group_id IS NOT NULL
                      AND {PHOTO_NOT_IN_KEEP_WHOLE_SET_SQL}
                      AND {vis_sql}
                    GROUP BY burst_group_id
                    HAVING COUNT(*) >= 2
                       AND MAX(CASE WHEN burst_reviewed IS NOT 1 THEN 1 ELSE 0 END) = 1
                )""",
            vis_params,
        ).fetchone()
        return row['cnt'] if row else 0


def _fetch_unreviewed_burst_groups(conn, vis_sql, vis_params, page=None, per_page=None, exclude_rejected=False,
                                   user_id=None, album_id=None, date_from=None, date_to=None):
    """Fetch unreviewed burst groups with enriched data for unified culling.

    When page/per_page are given, only fetches that page's worth of groups.
    """
    groups, _, _ = _query_burst_groups(
        conn, vis_sql, vis_params, page=page, per_page=per_page,
        exclude_rejected=exclude_rejected, user_id=user_id,
        album_id=album_id, date_from=date_from, date_to=date_to,
    )
    return [_enrich_burst_group(g) for g in groups]


def _fetch_similar_group_photos(conn, groups, vis_sql="1=1", vis_params=None, max_per_group=20, exclude_rejected=False, user_id=None):
    """Batch-fetch photos for multiple similar groups in a single query.

    Returns a dict mapping group index to list of photo dicts.
    """
    if vis_params is None:
        vis_params = []
    # Collect all unique paths across groups
    all_paths = []
    for group in groups:
        all_paths.extend(group['paths'])
    if not all_paths:
        return {}

    unique_paths = list(set(all_paths))
    placeholders = ','.join('?' * len(unique_paths))

    rows = conn.execute(
        f"""SELECT {_culling_photo_columns()}
            FROM photos
            WHERE path IN ({placeholders}) AND {vis_sql}""",
        unique_paths + vis_params,
    ).fetchall()
    if exclude_rejected:
        # Per-account marks, or a logical photo's shared decision when its files are grouped.
        from api.logical_culling import read_culling_labels
        labels = read_culling_labels(conn, user_id, [r['path'] for r in rows])
        rows = [r for r in rows if not labels[r['path']].rejected]

    # Index by path for O(1) lookup
    photo_by_path = {r['path']: dict(r) for r in rows}

    result = {}
    for idx, group in enumerate(groups):
        photos = []
        for p in group['paths']:
            if p in photo_by_path:
                photos.append(dict(photo_by_path[p]))
        # Sort by aggregate DESC and limit
        photos.sort(key=lambda x: x.get('aggregate') or 0, reverse=True)
        photos = photos[:max_per_group]
        best = photos[0] if photos else None
        for pd in photos:
            # Score before the wire coercion: a NULL is_blink is unknown and
            # skips the blink term, it must not be scored as "eyes open".
            pd['burst_score'] = round(_compute_burst_score(pd), 2)
            pd['is_blink'] = pd.get('is_blink') or 0
            pd['is_burst_lead'] = 0
            pd['cull_reason'] = _compute_cull_reason(pd, best)
        result[idx] = photos
    return result


def _fetch_scene_groups(conn, user_id=None, album_id=None, date_from=None, date_to=None,
                        exclude_rejected=True, *, use_cache=True, path_scope=None):
    """Build culling groups from chronological scenes (``group_by='scene'``).

    Reuses ``compute_scenes`` for the adaptive time-gap segmentation, then
    enriches each scene's member photos with the same burst_score + cull_reason
    shape the burst/similar feeds use. Scenes stay chronological (the feed's
    ``sort`` is ignored for this mode) and are paginated by the caller, so the
    full list is returned here. ``max_per_group`` is sized to the largest scene
    so a 60-photo scene returns all 60 enriched members (the burst/similar
    default of 20 would truncate it).
    """
    scenes = compute_scenes(
        conn, user_id=user_id, album_id=album_id, date_from=date_from, date_to=date_to,
        use_cache=use_cache, path_scope=path_scope,
    )
    if not scenes:
        return []
    vis_sql, vis_params = _culling_visibility_clause(conn, user_id)
    max_per_group = max((s['count'] for s in scenes), default=1)
    photos_by_idx = _fetch_similar_group_photos(
        conn,
        [{'paths': [p['path'] for p in s['photos']]} for s in scenes],
        vis_sql, vis_params, max_per_group=max_per_group,
        exclude_rejected=exclude_rejected, user_id=user_id,
    )
    alone = stands_alone_paths(conn)
    groups = []
    for idx, scene in enumerate(scenes):
        # The Scenes page still shows a set's frames; only this culling feed
        # leaves them out, since a set is culled whole in its own feed. A photo
        # made from others is no choice against them.
        photos = [p for p in photos_by_idx.get(idx, [])
                  if p.get('sequence_kind') not in KEEP_WHOLE_SET_KINDS and p['path'] not in alone]
        # A scene left with one photo (by its set frames or rejected photos) is
        # no choice at all, as in the burst feed.
        if len(photos) < 2:
            continue
        present = {p['path'] for p in photos}
        best_path = scene['best_path'] if scene.get('best_path') in present else photos[0]['path']
        moment = scene.get('moment')
        reason = moment if (moment and moment != 'other') else f"{len(photos)} photos"
        groups.append({
            # A confirm splits the scenes again: the same first photo may then open a scene with other photos.
            'group_id': culling_cursor.stable_group_id('scene', *sorted(present)),
            'type': 'scene',
            'reason': reason,
            'photos': photos,
            'best_path': best_path,
            'count': len(photos),
            'category': _dominant_category(photos, best_path),
            'sequence_kind': _group_sequence_kind(photos),
            'start': scene.get('start'),
            'end': scene.get('end'),
            'moment': moment,
            'moment_confidence': scene.get('moment_confidence'),
        })
    return groups


def _get_rejected_paths(conn, user_id):
    """Fetch set of rejected paths for the current user."""
    from api.logical_culling import standalone_source
    logical = standalone_source(conn, user_id)
    if logical is not None:
        # Representative rows carry the logical photo's shared decision.
        rows = conn.execute(f"SELECT photos.path FROM {logical.sql} WHERE photos.is_rejected = 1", logical.params)
        return {r[0] for r in rows}
    from_clause, from_params, is_rejected_col = _rejected_clause(user_id)
    rows = conn.execute(
        f"SELECT photos.path FROM {from_clause} WHERE {is_rejected_col} = 1",
        from_params
    ).fetchall()
    return {r['path'] for r in rows}


def _filter_similar_groups(conn, all_groups, user_id):
    """Filter out rejected photos from precomputed similarity groups on read.

    best_path may still point to a rejected path after this filter; the
    rejected photo is excluded from the visible photo list downstream by
    _fetch_similar_group_photos (exclude_rejected=True), and
    _fetch_unreviewed_similar_groups then falls back to the aggregate-top
    of the visible set.
    """
    rejected_paths = _get_rejected_paths(conn, user_id)
    if not rejected_paths:
        return all_groups

    filtered = []
    for g in all_groups:
        paths = [p for p in g['paths'] if p not in rejected_paths]
        if len(paths) >= 2:
            filtered.append({
                'paths': paths,
                'best_path': g['best_path'],
                'count': len(paths),
                'threshold': g['threshold'],
            })
    return filtered


def _count_unreviewed_similar_groups(conn, threshold, user_id, seed, exclude_rejected=False,
                                     album_id=None, date_from=None, date_to=None, *,
                                     use_cache=True, path_scope=None):
    """Return (count, shuffled_groups) for unreviewed similar groups.

    The shuffled groups list is lightweight (paths only, no photo data).
    """
    all_groups = compute_similarity_groups(
        conn, threshold=threshold, user_id=user_id,
        album_id=album_id, date_from=date_from, date_to=date_to,
        use_cache=use_cache, path_scope=path_scope, exclude_rejected=exclude_rejected,
    )
    if exclude_rejected:
        all_groups = _filter_similar_groups(conn, all_groups, user_id)
    if not all_groups:
        return 0, []
    shuffled = list(all_groups)
    random.Random(seed).shuffle(shuffled)
    return len(shuffled), shuffled


def _fetch_unreviewed_similar_groups(conn, threshold, vis_sql, vis_params, seed, user_id,
                                     page_groups=None, exclude_rejected=False,
                                     max_per_group=20, album_id=None, date_from=None, date_to=None):
    """Fetch similar groups with photo data for a page slice.

    Args:
        page_groups: Pre-sliced list of groups to enrich. If None, fetches all.
        max_per_group: Photos fetched per group. The paginated UI feed keeps the
            default 20; auto-cull sizes it to the largest group so a >20-photo
            group is culled in full instead of leaving its worst photos untouched.
    """
    if page_groups is None:
        all_groups = compute_similarity_groups(
            conn, threshold=threshold, user_id=user_id,
            album_id=album_id, date_from=date_from, date_to=date_to,
            exclude_rejected=exclude_rejected,
        )
        if exclude_rejected:
            all_groups = _filter_similar_groups(conn, all_groups, user_id)
        if not all_groups:
            return []
        shuffled = list(all_groups)
        random.Random(seed).shuffle(shuffled)
        page_groups = shuffled

    if not page_groups:
        return []

    # Batch-fetch photos only for this page's groups
    photos_by_group = _fetch_similar_group_photos(conn, page_groups, vis_sql, vis_params, max_per_group=max_per_group, exclude_rejected=exclude_rejected, user_id=user_id)

    results = []
    for group_idx, group in enumerate(page_groups):
        # A piece re-split out of an oversized component formed at a stricter threshold.
        sim_pct = round(group['threshold'] * 100)
        photo_list = photos_by_group.get(group_idx, [])
        best_path = group['best_path']
        # When page_groups are pre-sliced by the caller, _filter_similar_groups
        # already fixed best_path. But _fetch_similar_group_photos may have
        # further filtered photos (e.g. visibility), so a final check is needed.
        if photo_list and best_path not in {p['path'] for p in photo_list}:
            best_path = photo_list[0]['path']

        results.append({
            # Photos past ``max_per_group`` come back once the shown ones are confirmed: another group.
            'group_id': culling_cursor.stable_group_id('similar', *sorted(group['paths'])),
            'type': 'similar',
            'reason': f'{sim_pct}% similar',
            'photos': photo_list,
            'best_path': best_path,
            'count': group['count'],
            'category': _dominant_category(photo_list, best_path),
            'sequence_kind': _group_sequence_kind(photo_list),
            'similarity_percent': sim_pct,
        })

    return results


def _fetch_lookalike_groups(conn, user_id, vis_sql, vis_params, *, album_id=None, date_from=None, date_to=None):
    """Two-photo groups for ``group_by='lookalike'``, strongest match first.

    Each group carries the evidence behind it (``lookalike``: visual and hash similarity as 0-1,
    seconds apart, same camera, the earlier keeper's path) so the client can say why two photos were put side by side,
    and the ``confidence`` it is ranked by, which the feed takes out for its position.
    """
    from api.lookalike_pairs import compute_lookalike_pairs
    pairs = compute_lookalike_pairs(
        conn, user_id, album_id=album_id, date_from=date_from, date_to=date_to,
        max_photos=_get_similarity_config()['max_photos'])
    groups = _fetch_unreviewed_similar_groups(
        conn, 0.85, vis_sql, vis_params, 0, user_id,
        page_groups=[{'paths': p['paths'], 'best_path': p['best_path'], 'count': 2, 'threshold': p['visual']} for p in pairs],
        exclude_rejected=False, max_per_group=2,
    )
    for group, pair in zip(groups, pairs):
        group['type'] = 'lookalike'
        # Two pairs can share one photo, so a pair is named by both.
        group['group_id'] = culling_cursor.stable_group_id('lookalike', *sorted(pair['paths']))
        group['reason'] = f"{round(pair['visual'] * 100)}% alike"
        group['confidence'] = pair['confidence']
        group['lookalike'] = {key: pair[key] for key in ('visual', 'hash', 'seconds_apart', 'same_camera', 'earlier_keeper')}
    return groups


_CULLING_SORTS = ('easiest', 'redundant', 'best', 'recent', 'needs_comparisons', 'chronological')
_CULLING_GROUP_BY = ('all', 'burst', 'similar', 'scene', 'bracket',
                     'panorama', 'hdr_panorama', 'lookalike')

# Natural direction of each sort mode. Every mode ranks largest-first except
# `chronological`, which walks the shoot forward in time -- the order a
# timeline-driven review expects, and the one a bracketed or panned sequence has
# to be read in to make sense.
_CULLING_SORT_DESC = {'chronological': False}

_CULLING_DIRECTIONS = ('', 'asc', 'desc')

# Scenes stay chronological and look-alikes ranked by match strength, whatever `sort` says.
_CULLING_OWN_ORDER = ('scene', 'lookalike')


def _culling_sort_reverse(sort, direction):
    """Whether the feed sorts descending, given the mode and an explicit override.

    An empty `direction` means "whatever this mode naturally does", which is what
    every existing caller sends and what keeps their results unchanged. An
    explicit asc/desc wins outright rather than XOR-ing with the mode's default:
    a button labelled "ascending" that produces descending results for three of
    six modes would be indefensible.
    """
    if direction == 'asc':
        return False
    if direction == 'desc':
        return True
    return _CULLING_SORT_DESC.get(sort, True)

# The computed feeds, keyed by everything that shapes one (account, visibility,
# scope, sort, the weights behind the scores). Computing a feed enriches and
# ranks the whole undecided library, so its pages share one result.
#
# An entry is *fresh* while nothing was committed since its computation began:
# it is then served as is. Every confirm commits, though, so a later page also
# takes an older entry, which it re-checks against the current rows
# (``_recheck_groups``) instead of recomputing the feed.
_CULLING_GROUPS_CACHE_TTL = 45.0
_CULLING_GROUPS_CURSOR_TTL = 30 * 60.0
_CULLING_GROUPS_CACHE_MAX = 4


class _ComputedFeed(NamedTuple):
    ranked: list  # (Position, group) pairs in feed order
    token: str
    generation: int
    computed_at: float


_culling_groups_cache: 'OrderedDict[tuple, _ComputedFeed]' = OrderedDict()
# Handlers run on threadpool threads, so a GET can be computing a feed while a
# confirm commits and invalidates. The generation is read before computing: a
# feed crossed by an invalidation is stored, but never fresh.
_culling_groups_lock = threading.Lock()
_culling_groups_generation = 0


def _invalidate_culling_groups_cache():
    """A confirm, reject or favorite changed the feeds: no stored one is fresh any more.

    They are kept, for the later pages of a feed that is being read.
    """
    global _culling_groups_generation
    with _culling_groups_lock:
        _culling_groups_generation += 1


def reset_culling_groups_cache():
    """Forget every computed feed (tests: the store is process-global)."""
    _invalidate_culling_groups_cache()
    with _culling_groups_lock:
        _culling_groups_cache.clear()


def _library_change_token():
    """``(database path, change token)``, captured before opening the reader so that
    a replaced database cannot be cached under the old handle's token.

    Failed token reads are unique misses. In-memory test databases simply cannot
    reuse a computed feed.
    """
    from api import database
    from api.change_token import db_change_token
    return (str(database.DEFAULT_DB_PATH), db_change_token(database.DEFAULT_DB_PATH))


def _stored_culling_feed(cache_key, token):
    """``(pairs or None, are they fresh, generation)``: None when too old even for a later page; a
    computation starting now hands the generation to ``_store_culling_feed``."""
    with _culling_groups_lock:
        generation = _culling_groups_generation
        entry = _culling_groups_cache.get(cache_key)
        if entry is not None:
            _culling_groups_cache.move_to_end(cache_key)
    age = time.time() - entry.computed_at if entry is not None else _CULLING_GROUPS_CURSOR_TTL
    if age >= _CULLING_GROUPS_CURSOR_TTL:
        return None, False, generation
    fresh = entry.token == token and entry.generation == generation and age < _CULLING_GROUPS_CACHE_TTL
    return entry.ranked, fresh, generation


def _store_culling_feed(cache_key, entry):
    with _culling_groups_lock:
        _culling_groups_cache[cache_key] = entry
        _culling_groups_cache.move_to_end(cache_key)
        while len(_culling_groups_cache) > _CULLING_GROUPS_CACHE_MAX:
            _culling_groups_cache.popitem(last=False)


def _category_comparison_needs(conn):
    """Map category -> comparisons still needed before weight optimization unlocks.

    Used by the `needs_comparisons` sort so groups in under-trained categories
    surface first. Returns (needs_by_category, default_need) where default_need
    is the full threshold for categories with no comparisons yet.
    """
    from api.config import get_comparison_mode_settings
    threshold = get_comparison_mode_settings().get('min_comparisons_for_optimization', 30)
    rows = conn.execute(
        "SELECT category, COUNT(*) AS cnt FROM comparisons WHERE category IS NOT NULL GROUP BY category"
    ).fetchall()
    needs = {r['category']: max(0, threshold - r['cnt']) for r in rows}
    return needs, threshold


def _culling_sort_key(group, sort, cat_needs, default_need):
    """Sort key for a culling group under the selected mode.

    Modes rank largest-first except `chronological`, whose direction comes from
    `_CULLING_SORT_DESC`. `easiest` ranks by the burst_score gap between the best
    photo and the runner-up (a clear winner = a fast confirm).
    """
    photos = group.get('photos') or []
    if sort == 'redundant':
        return (group.get('count') or 0,)
    if sort == 'best':
        return (max((p.get('aggregate') or 0) for p in photos) if photos else 0,)
    if sort == 'recent':
        dates = [p.get('date_taken') for p in photos if p.get('date_taken')]
        return (max(dates) if dates else '',)
    if sort == 'chronological':
        # Earliest frame of the group, so the feed follows the shoot forward.
        # Groups with no capture time sort last rather than jumping to the head.
        dates = [p.get('date_taken') for p in photos if p.get('date_taken')]
        return (min(dates) if dates else '￿',)
    if sort == 'needs_comparisons':
        category = group.get('category') or ''
        return (cat_needs.get(category, default_need), group.get('count') or 0)
    scores = sorted((p.get('burst_score') or 0) for p in photos)
    gap = scores[-1] - scores[-2] if len(scores) >= 2 else 0
    return (gap,)


def _culling_key_types(group_by, sort):
    """The value types of a position's key, in the order ``_place_culling_group`` gives them."""
    if group_by == 'lookalike':
        return (culling_cursor.NUMBER,)
    if group_by == 'scene' or sort in ('recent', 'chronological'):
        return (str,)
    return (culling_cursor.NUMBER,) * (2 if sort == 'needs_comparisons' else 1)


def _place_culling_group(group, sort, seed, needs):
    """The group's ``Position``. It rests on the photos shown, not on a burst or set number: a scan renumbers those."""
    kind = group['type']
    paths = sorted(p['path'] for p in group['photos'])
    name = (kind, *(paths if kind == 'lookalike' else paths[:1]))
    if kind == 'lookalike':
        return culling_cursor.Position((-group.pop('confidence'),), (0, '', culling_cursor.digest(*name)))
    if kind == 'scene':
        return culling_cursor.Position((group.get('end') or '',), (0, '', culling_cursor.digest(*name)))
    key = _culling_sort_key(group, sort, *(needs or ({}, 0)))
    if kind == 'similar':
        return culling_cursor.Position(key, (1, '', culling_cursor.digest(*name, seed)))
    first_taken = min((p['date_taken'] for p in group['photos'] if p.get('date_taken')), default='')
    return culling_cursor.Position(key, (0, first_taken, culling_cursor.digest(*name)))


def _order_group_photos_by_capture(groups):
    """Re-order each group's photos into capture order, in place.

    Groups arrive scored-best-first, which is what the confirm UI wants but the
    wrong reading order for a sequence shot deliberately -- a bracket or a panned
    run only makes sense walked forward in time. Applied strictly after
    enrichment: `best_path` is already recorded on the group and `cull_reason`
    on each photo, so neither depends on the list position any more.
    """
    for group in groups:
        photos = group.get('photos')
        if photos:
            photos.sort(key=lambda p: (p.get('date_taken') or '￿', p.get('path') or ''))


@router.post("/api/culling-group/faces")
def api_culling_group_faces(
    body: CullingFacesBody,
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Per-face metrics for every photo in a culling group, in one batch call.

    Returns ``{faces_by_path: {path: [{id, face_index, bbox_*, confidence,
    eyes_open_score, smile_score, expression_score, is_blink}]}, thresholds:
    {eyes_closed_max, poor_expression_min}}``. Eyes-open and smile come from the
    persisted per-face columns when present, falling back to on-the-fly landmark
    computation for rows scanned before those columns existed; expression
    (mouth openness) is always recomputed (no model load either way).
    ``is_blink`` thresholds the eyes-open score at the config cutoff shared via
    ``thresholds``. Replaces the per-photo ``/api/photo/faces`` fan-out so the
    culling lightbox can show true per-face badges.
    """
    eyes_closed_max, poor_expression_min = _get_face_thresholds(body.profile)
    thresholds = {'eyes_closed_max': eyes_closed_max, 'poor_expression_min': poor_expression_min}
    paths = [p for p in (body.paths or []) if p]
    if not paths:
        return {'faces_by_path': {}, 'thresholds': thresholds}

    user_id = user.user_id if user else None
    with get_db() as conn:
        vis_sql, vis_params = _culling_visibility_clause(conn, user_id)
        rows = list(select_in_chunks(
            conn,
            f"SELECT photo_path, id, face_index, bbox_x1, bbox_y1, bbox_x2, bbox_y2, "
            f"confidence, landmark_2d_106, eyes_open_score, smile_score "
            f"FROM faces WHERE photo_path IN ({{placeholders}}) "
            f"AND photo_path IN (SELECT path FROM photos WHERE {vis_sql}) "
            f"ORDER BY photo_path, face_index",
            paths, after=vis_params,
        ))

    row_data = [
        (r['photo_path'], r['id'], r['face_index'],
         r['bbox_x1'], r['bbox_y1'], r['bbox_x2'], r['bbox_y2'],
         r['confidence'], r['landmark_2d_106'],
         r['eyes_open_score'], r['smile_score'])
        for r in rows
    ]

    def _build_faces():
        import numpy as np

        from analyzers import FaceAnalyzer

        faces_by_path: dict[str, list] = {p: [] for p in paths}
        for (photo_path, face_id, face_index, bbox_x1, bbox_y1, bbox_x2, bbox_y2,
             confidence, blob, eyes, smile) in row_data:
            expr = None
            if blob is not None:
                try:
                    landmarks = np.frombuffer(blob, dtype=np.float32).reshape(106, 2)
                except (ValueError, TypeError):
                    landmarks = None
                if landmarks is not None:
                    expr = FaceAnalyzer.compute_expression_score(landmarks)
                    if eyes is None:
                        eyes = FaceAnalyzer.compute_eyes_open_score(landmarks)
                    if smile is None:
                        smile = FaceAnalyzer.compute_smile_score(landmarks)
            faces_by_path[photo_path].append({
                'id': face_id,
                'face_index': face_index,
                'bbox_x1': bbox_x1, 'bbox_y1': bbox_y1,
                'bbox_x2': bbox_x2, 'bbox_y2': bbox_y2,
                'confidence': confidence,
                'eyes_open_score': eyes,
                'smile_score': smile,
                'expression_score': expr,
                'is_blink': eyes is not None and eyes <= eyes_closed_max,
            })
        return faces_by_path

    faces_by_path = _build_faces()
    return {'faces_by_path': faces_by_path, 'thresholds': thresholds}


# Subject close-up strip: crop each photo's stored thumbnail to its persisted
# BiRefNet subject box so a burst/similar group of non-face subjects (wildlife,
# macro, products) can be compared at close-up. Pure read-only; no model runs.
_SUBJECT_CROP_MARGIN = 0.06          # bbox expansion each side before cropping
_SUBJECT_CROP_OUTPUT = 256           # longest-edge px of every crop (uniform scale)
_SUBJECT_CROP_QUALITY = 80


def _subject_crop_and_sharpness(thumbnail_bytes, bbox):
    """Crop a stored thumbnail to ``bbox`` (+ margin), return (data-URI, laplacian var).

    The crop's longest edge is bounded to ``_SUBJECT_CROP_OUTPUT`` so a group's
    crops compare at a common scale; ``crop_sharpness`` is the Laplacian variance
    of that bounded crop (CPU, cv2). Returns ``(None, None)`` on any failure.
    """
    import base64
    from io import BytesIO

    import cv2
    import numpy as np
    from PIL import Image

    try:
        img = Image.open(BytesIO(thumbnail_bytes)).convert('RGB')
    except (OSError, ValueError):
        return None, None
    w, h = img.size
    x0, y0, x1, y1 = bbox
    mx = (x1 - x0) * _SUBJECT_CROP_MARGIN
    my = (y1 - y0) * _SUBJECT_CROP_MARGIN
    px0 = int(max(0.0, x0 - mx) * w)
    py0 = int(max(0.0, y0 - my) * h)
    px1 = int(min(1.0, x1 + mx) * w)
    py1 = int(min(1.0, y1 + my) * h)
    if px1 <= px0 or py1 <= py0:
        return None, None
    crop = img.crop((px0, py0, px1, py1))
    if max(crop.size) > _SUBJECT_CROP_OUTPUT:
        crop.thumbnail((_SUBJECT_CROP_OUTPUT, _SUBJECT_CROP_OUTPUT), Image.Resampling.LANCZOS)
    gray = cv2.cvtColor(np.asarray(crop), cv2.COLOR_RGB2GRAY)
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    buf = BytesIO()
    crop.save(buf, format='JPEG', quality=_SUBJECT_CROP_QUALITY)
    encoded = base64.b64encode(buf.getvalue()).decode('ascii')
    return f"data:image/jpeg;base64,{encoded}", round(sharpness, 2)


@router.post("/api/culling-group/subjects")
def api_culling_group_subjects(
    body: CullingSubjectsBody,
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Per-subject close-up crops for every photo in a culling group, in one call.

    Returns ``{subjects_by_path: {path: {path, has_subject, crop,
    subject_sharpness, subject_prominence, crop_sharpness, crop_sharpness_score}}}``.
    Each crop is the stored 640px thumbnail cut to the persisted BiRefNet subject
    box (``photos.subject_bbox``) with a small margin — the non-face analogue of
    ``/api/culling-group/faces`` so bursts/similar groups of wildlife/macro/product
    subjects can be compared at close-up. No model runs at request time: photos
    with no persisted box (``subject_bbox`` NULL, or a near-full-frame box) return
    ``has_subject: false`` rather than a faked center crop. ``crop_sharpness`` is
    the Laplacian variance of the crop; ``crop_sharpness_score`` re-scales it to
    0..10 within the group so the sharpest frame reads 10.
    """
    paths = [p for p in (body.paths or []) if p]
    if not paths:
        return {'subjects_by_path': {}}

    user_id = user.user_id if user else None
    with get_db() as conn:
        vis_sql, vis_params = _culling_visibility_clause(conn, user_id)
        rows = list(select_in_chunks(
            conn,
            f"SELECT path, {thumbnail_sql()} AS thumbnail, subject_bbox, subject_sharpness, subject_prominence "
            f"FROM photos WHERE path IN ({{placeholders}}) AND {vis_sql}",
            paths, after=vis_params,
        ))

    row_data = [
        (row['path'], row['thumbnail'], row['subject_bbox'],
         row['subject_sharpness'], row['subject_prominence'])
        for row in rows
    ]

    def _build_subjects():
        subjects_by_path = {
            p: {
                'path': p, 'has_subject': False, 'crop': None,
                'subject_sharpness': None, 'subject_prominence': None,
                'crop_sharpness': None, 'crop_sharpness_score': None,
            }
            for p in paths
        }
        for path, thumbnail, subject_bbox, subject_sharpness, subject_prominence in row_data:
            entry = subjects_by_path[path]
            entry['subject_sharpness'] = subject_sharpness
            entry['subject_prominence'] = subject_prominence
            bbox = parse_subject_bbox(subject_bbox)
            if bbox is None or thumbnail is None:
                continue
            crop, crop_sharpness = _subject_crop_and_sharpness(thumbnail, bbox)
            if crop is None:
                continue
            entry['has_subject'] = True
            entry['crop'] = crop
            entry['crop_sharpness'] = crop_sharpness

        sharps = [
            e['crop_sharpness'] for e in subjects_by_path.values()
            if e['has_subject'] and e['crop_sharpness'] is not None
        ]
        max_sharp = max(sharps) if sharps else 0.0
        if max_sharp > 0:
            for e in subjects_by_path.values():
                if e['has_subject'] and e['crop_sharpness'] is not None:
                    e['crop_sharpness_score'] = round(10.0 * e['crop_sharpness'] / max_sharp, 2)
        return subjects_by_path

    subjects_by_path = _build_subjects()
    return {'subjects_by_path': subjects_by_path}


def _compute_culling_feed(conn, group_by, authorization_sql, vis_params, user_id, *, album_id, date_from, date_to,
                          sort, reverse, similarity_threshold, seed, exclude_rejected, needs):
    """The whole feed as ``(Position, group)`` pairs, in the order it is read."""
    vis_sql = _on_disk_culling_scope(conn, authorization_sql)
    scope = {'album_id': album_id, 'date_from': date_from, 'date_to': date_to}
    if group_by == 'scene':
        groups = _fetch_scene_groups(conn, user_id=user_id, exclude_rejected=exclude_rejected, **scope)
    elif group_by == 'lookalike':
        groups = _fetch_lookalike_groups(conn, user_id, vis_sql, vis_params, **scope)
    # Brackets and panoramas are each their own granularity, and never merged
    # into `all`: their frames were shot to be combined, not to compete, so the
    # whole point is to see them apart from the bursts they would otherwise be
    # read as. Plain and HDR sweeps stay apart too -- they are culled with
    # different expectations.
    elif group_by == BRACKET_KIND:
        groups = _fetch_bracket_groups(conn, user_id, vis_sql, vis_params, exclude_rejected=exclude_rejected, **scope)
    elif group_by in KEEP_WHOLE_SET_KINDS:
        groups = _fetch_panorama_groups(conn, user_id, group_by, vis_sql, vis_params,
                                        exclude_rejected=exclude_rejected, **scope)
    else:
        groups = []
        if group_by in ('all', 'burst'):
            groups += _fetch_unreviewed_burst_groups(
                conn, authorization_sql, vis_params, page=None, per_page=None,
                exclude_rejected=exclude_rejected, user_id=user_id, **scope)
        if group_by in ('all', 'similar'):
            _, similar_shuffled = _count_unreviewed_similar_groups(
                conn, similarity_threshold, user_id, seed, exclude_rejected=exclude_rejected, **scope)
            if similar_shuffled:
                groups += _fetch_unreviewed_similar_groups(
                    conn, similarity_threshold, vis_sql, vis_params, seed, user_id,
                    page_groups=similar_shuffled, exclude_rejected=exclude_rejected, **scope)
    ranked = [(_place_culling_group(group, sort, seed, needs), group) for group in groups]
    culling_cursor.rank(ranked, reverse)
    if sort == 'chronological' and group_by not in _CULLING_OWN_ORDER:
        _order_group_photos_by_capture(groups)
    return ranked


def _photos_now(conn, paths, user_id, vis_sql, vis_params, album_id):
    """What the feeds' rules read of these photos, by path; one the caller may not
    see, whose file is gone or that left the album is absent."""
    from_clause, from_params = get_photos_from_clause(user_id)
    marks = get_preference_columns(user_id)
    album_sql, album_params = album_filter_clause(album_id)
    rows = select_in_chunks(
        conn,
        f"""SELECT photos.path, burst_group_id, burst_reviewed, similarity_reviewed,
                   sequence_kind, sequence_group_id, category, {HIDE_BURSTS_SQL} AS heads_burst,
                   {marks['is_rejected']} AS is_rejected, {marks['is_kept']} AS is_kept,
                   {marks['is_favorite']} AS is_favorite, {marks['star_rating']} AS star_rating
            FROM {from_clause}
            WHERE photos.path IN ({{placeholders}}) AND {vis_sql} AND {album_sql}""",
        paths, before=from_params, after=[*vis_params, *album_params])
    return {row['path']: row for row in rows}


def _still_in_group(row, kind, lone, alone, exclude_rejected):
    if row['is_rejected'] and (exclude_rejected or kind == 'lookalike'):
        return False
    if kind not in KEEP_WHOLE_SET_KINDS and row['sequence_kind'] in KEEP_WHOLE_SET_KINDS:
        return False
    if kind in ('similar', 'lookalike') and row['path'] in alone:
        return False
    return kind != 'similar' or (
        not row['similarity_reviewed'] and bool(row['heads_burst'] or row['path'] in lone))


def _is_settled(rows, kind, exclude_rejected):
    from api.lookalike_pairs import is_decided, share_a_burst
    if kind == 'burst':
        return sum(not row['burst_reviewed'] for row in rows) < (2 if exclude_rejected else 1)
    if kind == 'lookalike':
        return share_a_burst(*rows) or all(
            is_decided(row['similarity_reviewed'] or row['burst_reviewed'],
                       row['is_kept'], row['is_favorite'], row['star_rating']) for row in rows)
    return False


def _without_departed(group, rows):
    """``group`` holding only the photos of ``rows``, with what its builder derives from them."""
    kind = group['type']
    left = {row['path'] for row in rows}
    photos = [p for p in group['photos'] if p['path'] in left]
    shrunk = {**group, 'count': group['count'] - (len(group['photos']) - len(photos))}
    if kind in KEEP_WHOLE_SET_KINDS:
        shrunk['reason'] = _set_reason(kind, photos)
        best = _set_representative(kind, photos)
    else:
        score = 'aggregate' if kind == 'similar' else 'burst_score'
        best = next((p for p in photos if p['path'] == group['best_path']), None) or max(
            photos, key=lambda p: p.get(score) or 0)
        if kind == 'burst':
            shrunk['time_delta_seconds'], shrunk['reason'] = _burst_span(photos)
    return {**shrunk, 'best_path': best['path'],
            'category': _dominant_category([dict(row) for row in rows], best['path']),
            'photos': [{**p, 'cull_reason': _compute_cull_reason(p, best)} if 'cull_reason' in p else p for p in photos]}


def _recheck_groups(conn, batch, user_id, vis_sql, vis_params, *, album_id, date_from, date_to, exclude_rejected):
    """The pairs of ``batch``, computed before some commits, that are still to decide.

    Applies the builders' rules to the current rows: a photo that left its group is dropped, and with it
    a group that is decided or no choice any more. A photo that joined a group since shows once the feed is
    computed again. None when a scan renumbered a burst or a set: the whole feed is out of date.
    """
    now = _photos_now(conn, {p['path'] for _, group in batch for p in group['photos']},
                      user_id, vis_sql, vis_params, album_id)
    # A frame behind its burst's lead is a similarity candidate only while no other frame of the burst is.
    behind_lead = [p['path'] for _, group in batch if group['type'] == 'similar'
                   for p in group['photos'] if p['path'] in now and not now[p['path']]['heads_burst']]
    lone = set()
    if behind_lead:
        lone_sql, lone_params = _lone_in_burst_sql(conn, None, user_id, album_id, date_from, date_to, exclude_rejected)
        lone = {row['path'] for row in select_in_chunks(
            conn, f"SELECT path FROM photos WHERE path IN ({{placeholders}}) AND {lone_sql}", behind_lead, after=lone_params)}
    alone = stands_alone_paths(conn)
    current = []
    for position, group in batch:
        kind = group['type']
        rows = [now[p['path']] for p in group['photos'] if p['path'] in now]
        if kind == 'burst' and any(row['burst_group_id'] != group['group_id'] for row in rows):
            return None
        if kind in KEEP_WHOLE_SET_KINDS and any(
                (row['sequence_kind'], row['sequence_group_id']) != (kind, group['group_id']) for row in rows):
            return None
        rows = [row for row in rows if _still_in_group(row, kind, lone, alone, exclude_rejected)]
        if len(rows) < 2 or _is_settled(rows, kind, exclude_rejected):
            continue
        current.append((position, group if len(rows) == len(group['photos']) else _without_departed(group, rows)))
    return current


def _recheck_from(conn, ranked, start, wanted, *args, **scope):
    """Up to ``wanted`` pairs of ``ranked`` from ``start`` on that are still to decide; None as ``_recheck_groups``."""
    found = []
    while len(found) < wanted and start < len(ranked):
        batch = _recheck_groups(conn, ranked[start:start + wanted], *args, **scope)
        if batch is None:
            return None
        found += batch
        start += wanted
    return found[:wanted]


@router.get("/api/culling-groups", response_model=CullingGroupsResponse, response_model_exclude_unset=True)
def api_culling_groups(
    cursor: str = Query(''),
    per_page: int = Query(20, ge=1, le=100),
    similarity_threshold: float = Query(0.85, ge=0.5, le=1.0),
    seed: int = Query(0),
    exclude_rejected: bool = Query(True),
    sort: str = Query('easiest'),
    direction: str = Query(''),
    group_by: str = Query('all'),
    album_id: Optional[int] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Return a list of culling groups for one granularity.

    `group_by` selects the grouping: `all` (today's merged burst+similar feed),
    `burst`, `similar`, `lookalike` (scored two-photo pairs, including photos the other feeds skip),
    or `scene`. Burst/similar groups are enriched + globally
    ordered by `sort` (easiest | redundant | best | recent | needs_comparisons |
    chronological) and memoized; `scene` groups come from `compute_scenes`, stay
    chronological (`sort` is ignored), and bypass the memo (compute_scenes has
    its own cache). `direction` (asc | desc) flips whichever sort is active;
    empty keeps that mode's natural direction, so existing callers are unchanged.
    Each group includes a `type` field ("burst" | "similar" | "scene") and a
    human-readable `reason`. Optionally scoped to an album and/or an EXIF
    capture-time window (used by "Cull this scene").

    `cursor` is empty for the first page, then the previous page's `next_cursor`
    with the same parameters (400 otherwise); `next_cursor` is null at the end.
    Confirming groups between two pages skips none, unless the list had to be
    computed again: a group can then have moved before the cursor, so read once
    more from the start.
    """
    if sort not in _CULLING_SORTS:
        sort = 'easiest'
    if direction not in _CULLING_DIRECTIONS:
        direction = ''
    if group_by not in _CULLING_GROUP_BY:
        group_by = 'all'
    date_from, date_to = window_or_400(date_from, date_to)
    # Look-alikes ignores the threshold, seed, sort, direction and rejected
    # toggle, so they stay out of its key: varying them must not recompute it.
    feed = (group_by, album_id, date_from, date_to,
            *(() if group_by == 'lookalike' else (similarity_threshold, seed, sort, direction, exclude_rejected)))
    feed_digest = culling_cursor.digest(*feed)
    by_needs = sort == 'needs_comparisons' and group_by not in _CULLING_OWN_ORDER
    reverse = group_by not in _CULLING_OWN_ORDER and _culling_sort_reverse(sort, direction)
    after, needs = None, None
    if cursor:
        try:
            after, needs = culling_cursor.decode(cursor, feed_digest, _culling_key_types(group_by, sort), by_needs)
        except culling_cursor.InvalidCursor as ex:
            raise HTTPException(status_code=400, detail='Invalid cursor') from ex
    library, token = _library_change_token()
    with get_db() as conn:
        try:
            user_id = user.user_id if user else None
            authorization_sql, vis_params = get_visibility_clause(user_id)
            vis_sql = _on_disk_culling_scope(conn, authorization_sql)

            if album_id is not None:
                from api.routers.albums import _check_album_access
                _check_album_access(conn, album_id, user_id)

            if by_needs and needs is None:
                needs = _category_comparison_needs(conn)
            cache_key = (*feed, user_id, vis_sql, tuple(vis_params), is_multi_user_enabled(), library,
                         _get_burst_weights(), _get_face_thresholds(),
                         tuple(sorted(_get_similarity_config().items())),
                         needs and (tuple(sorted(needs[0].items())), needs[1]))

            scope = {'album_id': album_id, 'date_from': date_from, 'date_to': date_to, 'exclude_rejected': exclude_rejected}

            # One group more than the page tells whether another page follows.
            wanted = per_page + 1
            following = None
            ranked, fresh, generation = _stored_culling_feed(cache_key, token)
            if ranked is not None and not fresh:
                # Logical photos are grouped through tables the re-check does not read.
                from api.logical_culling import has_groups
                if after is not None and not has_groups(conn):
                    following = _recheck_from(conn, ranked, culling_cursor.first_after(ranked, after, reverse), wanted,
                                              user_id, vis_sql, vis_params, **scope)
                if following is None:
                    ranked = None
            if ranked is None:
                ranked = _compute_culling_feed(
                    conn, group_by, authorization_sql, vis_params, user_id, sort=sort, reverse=reverse,
                    similarity_threshold=similarity_threshold, seed=seed, needs=needs, **scope)
                # compute_scenes has its own cache.
                if group_by != 'scene':
                    _store_culling_feed(cache_key, _ComputedFeed(ranked, token, generation, time.time()))
            if following is None:
                start = culling_cursor.first_after(ranked, after, reverse)
                following = ranked[start:start + wanted]
            shown = following[:per_page]
            # Request-local annotations must not mutate photos shared by other pages
            # or another reader. Copy only this page, not the full enriched library.
            page_groups = deepcopy([group for _, group in shown])
            attach_keeper_probs(conn, page_groups, user_id)
            attach_user_marks(conn, page_groups, user_id)

            return {
                'groups': page_groups,
                'total_groups': len(ranked),
                'per_page': per_page,
                'next_cursor': (culling_cursor.encode(shown[-1][0], feed_digest, needs)
                                if len(following) > per_page else None),
            }
        except sqlite3.Error:
            logger.exception("Failed to fetch culling groups")
            raise HTTPException(status_code=500, detail='Internal server error')


@router.post("/api/photos/keeper_hints", response_model=dict[str, KeeperHint], response_model_exclude_unset=True)
def keeper_hints(
    body: KeeperHintsBody,
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Per-photo "a better shot exists in this burst" hints for gallery/lightbox.

    Groups the requested paths by their burst_group_id, computes the within-group
    keeper probability, and flags a photo when a same-burst sibling scores higher.
    Head-gated: returns {} when no keeper head is trained, so the UI renders
    nothing. Lazy (like /api/filter_options/*) — the default gallery pays nothing.
    """
    if not body.paths:
        return {}
    with get_db() as conn:
        user_id = user.user_id if user else None
        head = _keeper_head_for(conn, user_id)
        if head is None:
            return {}
        from optimization.keeper_head import keeper_probs_for_group
        optimizer = _keeper_optimizer()
        vis_sql, vis_params = _culling_visibility_clause(conn, user_id)
        req = {
            r['path']: r['burst_group_id']
            for r in select_in_chunks(
                conn,
                f"SELECT path, burst_group_id FROM photos "
                f"WHERE path IN ({{placeholders}}) AND {vis_sql}",
                body.paths, after=vis_params,
            )
        }
        group_ids = [g for g in set(req.values()) if g is not None]
        hints: dict[str, dict[str, Any]] = {}
        if not group_ids:
            return hints
        from_clause, from_params, is_rejected_col = _rejected_clause(user_id)
        rows_by_group: dict[Any, list[dict[str, Any]]] = {}
        for r in select_in_chunks(
                conn,
                f"SELECT {_keeper_photo_cols(conn)} FROM {from_clause} "
                f"WHERE burst_group_id IN ({{placeholders}}) AND {vis_sql} "
                f"AND {is_rejected_col} = 0",
                group_ids, before=from_params, after=vis_params):
            row = dict(r)
            rows_by_group.setdefault(row['burst_group_id'], []).append(row)
        for gid, rows in rows_by_group.items():
            probs = keeper_probs_for_group(head, optimizer, rows)
            if not probs:
                continue
            best = max(probs, key=probs.get)
            best_prob = probs[best]
            for path, g in req.items():
                if g != gid or path not in probs:
                    continue
                better = probs[path] < best_prob - 1e-9
                hints[path] = {
                    'has_better': better,
                    'best_path': best if better else None,
                    'keeper_prob': probs[path],
                }
        return hints


def _keep_whole_kind_for(paths, user_id):
    """The keep-whole kind every named frame carries, or None if they differ.

    Read from the labels rather than taken from the request's ``type``. A
    wholly-panorama set is routinely served through the burst feed -- a sweep
    arrives shredded across several burst groups, which is the problem this
    feature exists to correct -- and such a group is typed ``burst``, so
    branching on ``type`` alone sends it down the path that records comparison
    pairs. Deriving it here also means a client cannot ask for the no-pairs
    treatment for a set that is not one.

    Bounded to what the caller can see. This runs *before* any of the feeds it
    routes to apply their own scoping, so an unscoped lookup here would answer
    "does this path exist, and is it a bracket/panorama frame?" for a
    directory the caller cannot read -- the disclosure ``_confirm_sequence_group``'s
    own visibility check exists to prevent, just one call earlier.
    """
    paths = [p for p in (paths or []) if p]
    if not paths:
        return None
    with get_db() as conn:
        vis_sql, vis_params = _culling_visibility_clause(conn, user_id)
        kinds = {
            row['sequence_kind'] for row in select_in_chunks(
                conn,
                f"SELECT sequence_kind FROM photos WHERE path IN ({{placeholders}}) AND {vis_sql}",
                paths, after=vis_params,
            )
        }
    # Unmixed, exactly as `_group_sequence_kind` requires: a body that mixes a
    # set's frames with ordinary ones goes to its own feed's confirm, which
    # decides the ordinary members only -- burst, similar and scene all drop
    # `_sequence_members` from the decision (issue #584) and from the pairs.
    if len(kinds) != 1:
        return None
    kind = kinds.pop()
    return kind if kind in KEEP_WHOLE_SET_KINDS else None


def _confirm_sequence_group(body, user, kind):
    """Reject the frames a sequence set did not keep, recording no comparison pairs.

    Bounded to the set the client named: only paths that really carry the
    named kind are touched, so a malformed body cannot reject arbitrary photos
    through this route.

    Bounded to what the caller can see, too. ``set_photos_rejected`` already
    refuses to write outside that scope, but the counts are derived here, and
    deriving them from the unfiltered set would answer "does this path exist,
    and is it a bracket frame?" for a directory the caller cannot read.

    The set is still marked reviewed through whichever feed it arrived by. A
    keep-whole set reached through the burst or similar feed -- which is how a
    sweep shredded across burst groups gets here -- would otherwise come back
    unreviewed on the next load, having been confirmed once already.
    """
    user_id = user.user_id if user else None
    paths = [p for p in (body.paths or []) if p]
    if not paths:
        raise HTTPException(status_code=400, detail=f'paths is required for a {kind} group')
    keep = set(body.keep_paths or [])
    with get_db() as conn:
        vis_sql, vis_params = _culling_visibility_clause(conn, user_id)
        placeholders = ','.join('?' * len(paths))
        in_set = {
            r['path'] for r in conn.execute(
                f"SELECT path FROM photos WHERE path IN ({placeholders}) "
                f"AND sequence_kind = ? AND {vis_sql}",
                paths + [kind] + vis_params,
            ).fetchall()
        }
        reject_paths = [p for p in in_set if p not in keep]
        keep_paths = [p for p in in_set if p in keep]
        with organization_capture.action(conn, user_id):
            if body.type == 'burst':
                _mark_burst_reviewed(conn, keep_paths, reject_paths)
            elif body.type == 'similar':
                _mark_similarity_reviewed(conn, keep_paths + reject_paths, vis_sql, vis_params)
            set_photos_rejected(conn, reject_paths, user_id, agent=bool(user and user.is_agent_request))
            set_photos_kept(conn, keep_paths, user_id, agent=bool(user and user.is_agent_request))
        # A frame may lead a burst or a duplicate group with ordinary photos in it.
        follow_decisions(conn, in_set, user_id)
        conn.commit()
    _invalidate_culling_groups_cache()
    return {
        'success': True,
        'kept': len(in_set) - len(reject_paths),
        'rejected': len(reject_paths),
        'skipped': len(paths) - len(in_set),
    }


@router.post("/api/culling-groups/confirm")
def confirm_culling_group(
    body: CullingConfirmBody,
    user: CurrentUser = Depends(require_edition),
):
    """Confirm culling selection for a burst, similar, scene or sequence group.

    Delegates to the existing burst/similar/scene confirm logic based on `type`.
    The sequence kinds -- brackets and panoramas -- are handled here rather than
    delegated: they reject like the others but record no comparison pairs.
    Preferring one rung of an exposure ladder, or one frame of a pan, says
    something about how the set was shot rather than about the picture, and
    feeding that to the ranker would bias every later ranking.
    """
    user_id = user.user_id if user else None
    # A declared sequence kind still routes on its own, so a set reached through
    # its own granularity keeps the existing "paths outside the set are skipped"
    # behaviour. The label is consulted only for the feeds that do NOT name one.
    keep_whole = (body.type if body.type in KEEP_WHOLE_SET_KINDS
                  else _keep_whole_kind_for(body.paths, user_id))
    if keep_whole is not None:
        return _confirm_sequence_group(body, user, keep_whole)
    if body.type == 'burst':
        burst_body = BurstSelectionBody(
            burst_id=body.group_id,
            keep_paths=body.keep_paths,
            paths=body.paths,
        )
        return select_burst_photos(burst_body, user)
    elif body.type in ('similar', 'lookalike'):
        similar_body = SimilarSelectionBody(
            paths=body.paths,
            keep_paths=body.keep_paths,
        )
        return select_similar_photos(similar_body, user)
    elif body.type == 'scene':
        scene_body = SceneConfirmBody(
            paths=body.paths,
            keep_paths=body.keep_paths,
        )
        return apply_scene_cull(scene_body, user)
    else:
        raise HTTPException(status_code=400, detail=f'Unknown group type: {body.type}')


# --- One-button auto-cull ---

# A preview page is whole groups until the next one would pass either bound; a single
# group larger than the photo bound still gets a page of its own.
_AUTO_CULL_PAGE_PHOTOS = 200
_AUTO_CULL_PAGE_BYTES = 50_000

# Decision order for overlapping photos: brackets first (their keep is a fact
# about the exposure ladder, not a judgement), then burst leads, then similar,
# then scene, so a later group never re-decides a path an earlier one already
# kept or rejected.
_AUTO_CULL_TYPE_ORDER = {'bracket': -1, 'burst': 0, 'similar': 1, 'scene': 2}


def _get_auto_cull_config():
    """auto_cull settings from scoring_config.json (with safe defaults)."""
    # The import lives at module level: a local import whose ImportError
    # fallback calls that very helper would raise UnboundLocalError instead of
    # falling back (the trap c29a70534 fixed in scenes.py).
    ac = _FULL_CONFIG.get('auto_cull', {}) or {}
    return {
        'default_strictness': int(config_number(ac, 'default_strictness', default=50, name='auto_cull.default_strictness')),
        'highlights_min': config_number(ac, 'highlights_min', default=8.0, name='auto_cull.highlights_min'),
    }


def _auto_keep_split(photos, strictness, min_keep):
    """Split a group's photos into (keep, reject) under the keeper budget.

    Ranks by ``_compute_burst_score`` (the enriched ``burst_score`` field) for
    every group type — scenes included — then keeps the best photo plus every
    photo within ``margin = (100 - strictness) / 100 * 5`` of the best score
    (the exact client ``computeAutoKeep`` semantics: strictness 100 keeps only
    the single best, strictness 0 keeps everything within 5.0). The keep set is
    then floored at ``min_keep`` photos by rank.
    """
    ranked = sorted(photos, key=lambda p: (-(p.get('burst_score') or 0), p.get('path') or ''))
    margin = (100 - strictness) / 100 * 5
    best_score = ranked[0].get('burst_score') or 0
    keep_count = 1
    if margin > 0:
        while (keep_count < len(ranked)
               and best_score - (ranked[keep_count].get('burst_score') or 0) <= margin):
            keep_count += 1
    keep_count = min(len(ranked), max(keep_count, min_keep))
    return ranked[:keep_count], ranked[keep_count:]


def _sequence_scope(user_id, album_id, date_from, date_to, exclude_rejected):
    """Shared FROM/WHERE scaffolding for a sequence-kind culling feed.

    Only the prologue is shared. The SELECT, the ORDER BY and the group dict
    stay per kind: a bracket orders by exposure offset and represents itself
    with its base frame, a panorama orders by capture and takes its middle one,
    and only brackets have a redundancy filter -- parameterising all four would
    cost more clarity than the duplication does.
    """
    from_clause, from_params, is_rejected_col = _rejected_clause(user_id)
    album_sql, album_params = album_filter_clause(album_id)
    window_clauses, window_params = time_window_clauses(date_from, date_to)
    scope_sql = f" AND {album_sql}" + "".join(f" AND {c}" for c in window_clauses)
    reject_sql = f" AND {is_rejected_col} = 0" if exclude_rejected else ""
    return from_clause, from_params, scope_sql, album_params + window_params, reject_sql


def _bracket_keep_split(photos):
    """Split a bracket into (keep=[base exposure], reject=[the other rungs]).

    Deliberately ignores score and strictness. Which rung of a ladder was
    correctly exposed is a fact about how the set was shot, not a judgement, and
    ranking a -2 EV frame against a +2 EV one measures the bracket rather than
    the photograph.
    """
    ranked = sorted(photos, key=lambda p: (abs(p.get('sequence_ev_offset') or 0), p.get('path') or ''))
    return ranked[:1], ranked[1:]


def _set_representative(kind, photos):
    """A bracket's base exposure, or the middle frame of a sweep in capture order."""
    if kind == BRACKET_KIND:
        return _bracket_keep_split(photos)[0][0]
    return sorted(photos, key=lambda p: (p.get('date_taken') or '', p['path']))[len(photos) // 2]


def _set_reason(kind, photos):
    if kind != BRACKET_KIND:
        return f'{len(photos)} frames'
    offsets = [p.get('sequence_ev_offset') or 0 for p in photos]
    return f'{len(photos)} frames, {max(offsets) - min(offsets):g} EV span'


def _set_groups(kind, rows):
    """The culling groups of one kind of set, from rows ordered by set."""
    groups = []
    for seq_id, members in groupby(rows, key=lambda r: r['sequence_group_id']):
        photos = [dict(m) for m in members]
        if len(photos) < 2:
            continue
        for photo in photos:
            photo['burst_score'] = round(_compute_burst_score(photo), 2)
        best_path = _set_representative(kind, photos)['path']
        groups.append({
            'group_id': seq_id,
            'type': kind,
            'reason': _set_reason(kind, photos),
            'photos': photos,
            'best_path': best_path,
            'count': len(photos),
            'category': _dominant_category(photos, best_path),
            'sequence_kind': kind,
        })
    return groups


def _fetch_bracket_groups(conn, user_id, vis_sql, vis_params, album_id=None,
                          date_from=None, date_to=None, exclude_rejected=True,
                          redundant_only=False):
    """Exposure-bracket sets as culling groups, base exposure first.

    Serves two callers. `group_by='bracket'` browses every set, so the
    photographer can see what was shot as a ladder rather than hunting for it
    among bursts. `redundant_only` narrows to the sets whose base exposure
    already holds the whole scene -- a bracket earns its extra frames by
    covering range the base clips away, and when the base clips neither shadows
    nor highlights there was nothing to recover, which is the "I leave
    bracketing on all the time" case auto-cull offers to trim.

    Sets where the base has never been measured (either clipping flag NULL) are
    never called redundant: unmeasured is not the same as unclipped.
    """
    from_clause, from_params, scope_sql, scope_params, reject_sql = _sequence_scope(
        user_id, album_id, date_from, date_to, exclude_rejected)
    redundant_sql = ""
    redundant_params = []
    if redundant_only:
        redundant_sql = """
              AND sequence_group_id IN (
                  SELECT sequence_group_id FROM photos
                  WHERE sequence_kind = ? AND sequence_ev_offset = 0
                    AND shadow_clipped = 0 AND highlight_clipped = 0)"""
        redundant_params = [BRACKET_KIND]
    rows = conn.execute(
        f"""SELECT {_culling_photo_columns('photos.path', burst=True, sequence_group=True)}
            FROM {from_clause}
            WHERE sequence_kind = ? AND {vis_sql}{reject_sql}{scope_sql}{redundant_sql}
            ORDER BY sequence_group_id, ABS(sequence_ev_offset), photos.path""",
        from_params + [BRACKET_KIND] + vis_params + scope_params + redundant_params,
    ).fetchall()

    return _set_groups(BRACKET_KIND, rows)


def _fetch_panorama_groups(conn, user_id, kind, vis_sql, vis_params, album_id=None,
                           date_from=None, date_to=None, exclude_rejected=True):
    """Panorama sets as culling groups, in capture order.

    Ordered by capture rather than by score, because a sweep has no best frame:
    every one of them covers a different part of the scene and the set only
    means anything whole. The representative is the middle frame, the one most
    likely to hold the subject -- a choice, unlike a bracket's base exposure,
    which is a fact.
    """
    from_clause, from_params, scope_sql, scope_params, reject_sql = _sequence_scope(
        user_id, album_id, date_from, date_to, exclude_rejected)
    rows = conn.execute(
        f"""SELECT {_culling_photo_columns('photos.path', burst=True, sequence_group=True)}
            FROM {from_clause}
            WHERE sequence_kind = ? AND {vis_sql}{reject_sql}{scope_sql}
            ORDER BY sequence_group_id, photos.date_taken, photos.path""",
        from_params + [kind] + vis_params + scope_params,
    ).fetchall()

    return _set_groups(kind, rows)


def _collect_auto_cull_groups(conn, user_id, group_by, album_id, date_from, date_to, *,
                              use_cache=True, path_scope=None):
    """Materialize the unreviewed culling groups for an auto-cull scope.

    Reuses the exact fetchers behind ``GET /api/culling-groups`` with
    ``exclude_rejected=False`` so the preview can disclose existing Reject decisions.
    Preserve removes those labels before splitting; Replace may reconsider them.
    Already-reviewed groups stay outside this unreviewed scope, and every photo
    is bounded by the caller's visibility clause.
    ``use_cache=False`` keeps the similar/scene computation from writing
    ``stats_cache``; ``path_scope`` confines their candidates in SQL.
    """
    authorization_sql, vis_params = get_visibility_clause(user_id)
    vis_sql = _on_disk_culling_scope(conn, authorization_sql)
    if group_by == 'scene':
        groups = _fetch_scene_groups(
            conn, user_id=user_id, album_id=album_id,
            date_from=date_from, date_to=date_to, exclude_rejected=False,
            use_cache=use_cache, path_scope=path_scope,
        )
    else:
        groups = []
        if group_by in ('all', 'burst'):
            groups += _fetch_unreviewed_burst_groups(
                conn, authorization_sql, vis_params, page=None, per_page=None,
                exclude_rejected=False, user_id=user_id,
                album_id=album_id, date_from=date_from, date_to=date_to,
            )
        if group_by in ('all', 'similar'):
            from api.config import _FULL_CONFIG
            threshold = float(
                (_FULL_CONFIG.get('similarity_groups', {}) or {}).get('default_threshold', 0.85))
            _, similar_shuffled = _count_unreviewed_similar_groups(
                conn, threshold, user_id, seed=0, exclude_rejected=False,
                album_id=album_id, date_from=date_from, date_to=date_to,
                use_cache=use_cache, path_scope=path_scope,
            )
            if similar_shuffled:
                # Size the per-group cap to the largest group so auto-cull sees
                # every photo; the paginated feed's default 20 would leave the
                # worst photos of a >20-member group unreviewed (they resurface).
                max_per_group = max((g['count'] for g in similar_shuffled), default=1)
                groups += _fetch_unreviewed_similar_groups(
                    conn, threshold, vis_sql, vis_params, seed=0, user_id=user_id,
                    page_groups=similar_shuffled,
                    exclude_rejected=False, max_per_group=max_per_group,
                    album_id=album_id, date_from=date_from, date_to=date_to,
                )
    groups = [g for g in groups if len(g.get('photos') or []) >= 2]
    _apply_keeper_scores(conn, groups, user_id)
    return groups

def _apply_auto_cull_group(conn, group, keep_paths, reject_paths, user_id, vis_sql, vis_params,
                           record=True):
    """Commit one auto-culled group with the existing manual-confirm semantics.

    Mirrors ``select_burst_photos`` / ``select_similar_photos`` /
    ``apply_scene_cull``: per-user rejection via ``set_photos_rejected``,
    reviewed flags per type, and one ``record_culling_decision`` call per group
    (source='culling'). Runs inside the caller's transaction, so it defers the
    commit and the retrain nudge to the caller, which does both once for the
    whole sweep.

    The ``keep_whole`` early return below tests the GROUP's kind, which is
    ``None`` for a MIXED group (see ``_group_sequence_kind``). The feeds no
    longer build one (issue #584), and the per-frame ``_sequence_members``
    filter in ``record_culling_decision`` stays as the backstop should one ever
    reach here. Returns the number of comparison pairs inserted.
    """
    gtype = group['type']
    keep_whole = group.get('sequence_kind') in KEEP_WHOLE_SET_KINDS
    if gtype == 'burst':
        _mark_burst_reviewed(conn, keep_paths, reject_paths)
    elif gtype == 'similar':
        _mark_similarity_reviewed(conn, keep_paths + reject_paths, vis_sql, vis_params)
    set_photos_rejected(conn, reject_paths, user_id, agent=not record)
    if keep_whole:
        set_photos_kept(conn, keep_paths, user_id, agent=not record)
        # Deliberately no comparison pairs. Dropping the flanking exposures of a
        # bracket says nothing about taste -- feeding "base beat -2 EV" to the
        # ranker would teach it that correctly exposed frames win, which is an
        # artefact of the ladder and would bias every later ranking. The same
        # holds for one frame of a pan, and the test is the set's kind rather
        # than the feed it came through: a wholly-panorama burst group arrives
        # typed 'burst' and would otherwise have written those pairs. A bracket
        # group needs no separate test -- `_fetch_bracket_groups` sets both keys
        # on the same dict, so its kind already answers for it.
        return 0
    return record_culling_decision(
        conn, keep_paths, reject_paths, _sequence_members(group['photos']),
        user_id=user_id, group_type=gtype, record=record,
    )


def _fill_highlights_album(conn, user_id, album_name, paths):
    """Create-or-reuse a manual album by name and append ``paths``.

    Idempotent re-runs are handled by the shared ``append_album_photos``
    helper. Returns the number of photos actually added.
    """
    from api.routers.albums import append_album_photos

    row = conn.execute(
        "SELECT id FROM albums WHERE name = ? AND user_id IS ?",
        (album_name, user_id),
    ).fetchone()
    if row:
        album_id = row['id']
    else:
        album_id = conn.execute(
            "INSERT INTO albums (user_id, name, description, is_smart) VALUES (?, ?, '', 0)",
            (user_id, album_name),
        ).lastrowid
    return append_album_photos(conn, album_id, paths)


@router.get("/api/culling/profiles", response_model=CullProfilesResponse, response_model_exclude_unset=True)
def list_cull_profiles(user: Optional[CurrentUser] = Depends(get_optional_user)):
    """Genre-aware culling presets for the darkroom toolbar.

    Returns the ordered profile list (each with its strictness, keeper budget,
    face cutoffs and similarity threshold) plus the default id, so the client can
    render the preset selector and apply a whole bundle in one click. Read-only.
    """
    profiles, default = _get_cull_profiles()
    items = [{
        'id': pid,
        'label_key': p.get('label_key', ''),
        'strictness': p.get('strictness'),
        'eyes_closed_max': p.get('eyes_closed_max'),
        'poor_expression_min': p.get('poor_expression_min'),
        'keep_min_per_group': p.get('keep_min_per_group', 1),
        'similarity_threshold': p.get('similarity_threshold'),
    } for pid, p in profiles.items()]
    return {'profiles': items, 'default': default}


# --- Shoot-type suggestion (dominant genre of a scope -> cull profile) ---

# What a stored content label says about the shoot. Both maps are keyed by
# profile id, so the suggestion can only ever name a preset the config actually
# defines: a renamed or custom profile set yields no suggestion rather than a
# wrong one. Nothing here is inferred at request time — every column read was
# written by the scan.
_SUGGEST_CATEGORIES = {
    'wedding': ('portrait', 'portrait_bw', 'group_portrait'),
    'sports': ('sports',),
    'concert': ('concert',),
    'wildlife': ('wildlife',),
}

_SUGGEST_MOMENTS = {
    'wedding': ('ceremony',),
    'sports': ('sports',),
    'concert': ('concert', 'nightlife'),
    'wildlife': ('nature_wildlife', 'pets'),
}

# Second-tier signals: true of the genre but also of other things, so they count
# for half a photo. A wedding is the shoot that fills frames with groups of
# people; a concert is the one shot after dark with performers in frame.
_SUGGEST_SUPPORT_COLUMN = {'wedding': 'crowd_faces', 'concert': 'night_faces'}
_SUGGEST_SUPPORT_WEIGHT = 0.5
_SUGGEST_CROWD_FACES = 3
_SUGGEST_NIGHT_FROM_HOUR = 20
_SUGGEST_NIGHT_TO_HOUR = 6
# Below this share of the scope no genre is dominant enough to name. A mixed
# library must return nothing rather than the least-wrong preset: the client
# preselects whatever comes back, and a preset applied on weak evidence is
# worse than the default the user already has.
_SUGGEST_MIN_SHARE = 0.25

# Cache-only, like compute_scenes: the aggregate walks every visible photo, so
# on a large library it is worth sparing repeat calls for the same scope. A
# suggestion does not need to track a scan to the second, hence the 1h TTL.
_SHOOT_TYPE_EVIDENCE_CACHE_TTL = 3600


def _wedding_moment_labels():
    """Moment labels that stand for a wedding.

    The wedding event type's own vocabulary is read from ``narrative_moments``
    rather than copied here, so a library that extends or renames it keeps
    working; the general-vocabulary ``ceremony`` is added because a wedding shot
    under the general vocabulary lands there instead.
    """
    from api.config import _FULL_CONFIG
    nm = _FULL_CONFIG.get('narrative_moments', {}) or {}
    wedding = (nm.get('event_types', {}) or {}).get('wedding', {}) or {}
    return frozenset(wedding) | frozenset(_SUGGEST_MOMENTS['wedding'])


def _suggest_moment_labels():
    """Per-genre moment label sets, wedding's read from config."""
    return {
        genre: (_wedding_moment_labels() if genre == 'wedding' else frozenset(labels))
        for genre, labels in _SUGGEST_MOMENTS.items()
    }


def _query_shoot_type_evidence(conn, user_id, album_id, date_from, date_to):
    """Run the scope's grouped content-label aggregate, uncached.

    Grouped by ``(category, narrative_moment)`` rather than summed per genre in
    SQL: both are constant within a group, which keeps the weighting below
    readable and the genre map in one place, at one table scan. The EXIF capture
    hour is read off ``date_taken`` positionally — both the raw EXIF
    (``YYYY:MM:DD HH:MM:SS``) and ISO spellings put it at offset 12. Split out
    from ``_shoot_type_evidence`` so its cache wrapper has one single, named
    call to skip on a cache hit.
    """
    vis_sql, vis_params = _culling_visibility_clause(conn, user_id)
    album_sql, album_params = album_filter_clause(album_id)
    window_clauses, window_params = time_window_clauses(date_from, date_to)
    where_sql = f"{vis_sql} AND {album_sql}" + "".join(f" AND {c}" for c in window_clauses)
    rows = conn.execute(
        f"""SELECT category, narrative_moment, COUNT(*) AS n,
                   SUM(CASE WHEN face_count >= ? THEN 1 ELSE 0 END) AS crowd_faces,
                   SUM(CASE WHEN face_count > 0
                             AND (CAST(substr(date_taken, 12, 2) AS INTEGER) >= ?
                                  OR CAST(substr(date_taken, 12, 2) AS INTEGER) < ?)
                            THEN 1 ELSE 0 END) AS night_faces
            FROM photos
            WHERE {where_sql}
            GROUP BY category, narrative_moment""",
        [_SUGGEST_CROWD_FACES, _SUGGEST_NIGHT_FROM_HOUR, _SUGGEST_NIGHT_TO_HOUR]
        + vis_params + album_params + window_params,
    ).fetchall()
    return [dict(row) for row in rows]


def _shoot_type_evidence(conn, user_id, album_id, date_from, date_to):
    """A scope's grouped content-label aggregate, cached in ``stats_cache``.

    Mirrors ``compute_scenes``: the aggregate walks every visible photo, so on
    a large library it is worth sparing repeat calls for the same scope.
    Keyed on every filter that changes the result set — album, date window,
    and the visibility-affecting ``user_id`` — so two scopes never collide and
    a scope a user cannot see never leaks into one they can. The key is hashed
    to a fixed width (``scope_cache_key``) because the scope arrives from the
    query string. The 1h TTL is generous: a shoot-type suggestion does not need
    to track a scan to the second.

    A caller who can see nothing gets the empty answer without a cache row: the
    aggregate is empty for *every* scope they could name, so caching it stores
    nothing but the scope string itself — which is precisely what an anonymous
    caller on a locked install must not be able to write at will.
    """
    vis_sql, _ = _culling_visibility_clause(conn, user_id)
    if vis_sql == NO_VISIBILITY_SQL:
        return []

    cache_key = scope_cache_key(
        'shoot_type_evidence', album_id, date_from, date_to, user_id)
    cached = conn.execute(
        "SELECT value, updated_at FROM stats_cache WHERE key = ?", (cache_key,)
    ).fetchone()
    if cached and (time.time() - cached['updated_at']) < _SHOOT_TYPE_EVIDENCE_CACHE_TTL:
        try:
            return json.loads(cached['value'])
        except (json.JSONDecodeError, TypeError):
            pass

    evidence = _query_shoot_type_evidence(conn, user_id, album_id, date_from, date_to)
    cache_stats_best_effort(conn, [(cache_key, json.dumps(evidence))])
    return evidence


def _score_shoot_types(rows):
    """Return ``(scores, evidence, photos)`` for a scope's grouped label counts.

    A photo contributes at most one point to a genre: a first-tier label (its
    category or its moment) counts whole, and only a photo without one can still
    contribute a support signal, at half weight. Without that cap a concert
    frame shot at night would count twice and outscore a scope twice its size.
    """
    moments = _suggest_moment_labels()
    photos = 0
    scores = {genre: 0.0 for genre in _SUGGEST_CATEGORIES}
    evidence = {genre: 0 for genre in _SUGGEST_CATEGORIES}
    for row in rows:
        count = row['n'] or 0
        photos += count
        for genre, categories in _SUGGEST_CATEGORIES.items():
            if row['category'] in categories or row['narrative_moment'] in moments[genre]:
                scores[genre] += count
                evidence[genre] += count
                continue
            column = _SUGGEST_SUPPORT_COLUMN.get(genre)
            support = (row[column] or 0) if column else 0
            scores[genre] += _SUGGEST_SUPPORT_WEIGHT * support
            evidence[genre] += support
    return scores, evidence, photos


@router.get("/api/culling/suggest_profile", response_model=SuggestCullProfileResponse, response_model_exclude_unset=True)
def suggest_cull_profile(
    album_id: Optional[int] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Infer the dominant shoot type of a scope and name the preset that fits it.

    Model-free and never writes photo data: the answer is one grouped scan of
    the content labels the scan already stored (``category``,
    ``narrative_moment``, face counts, capture hour) for the same album / date
    window the darkroom is scoped to, cached per scope in ``stats_cache`` (see
    ``_shoot_type_evidence``) since that scan touches every visible photo.
    ``confidence`` is the winning genre's weighted share of the scope, so it
    orders scopes the way a photographer would — a whole wedding outranks a
    wedding inside a year of holidays.

    ``date_from``/``date_to`` take ISO dates or datetimes as well as raw EXIF
    timestamps; they are normalised to ``YYYY:MM:DD HH:MM:SS`` (the only shape that
    sorts against ``date_taken``) before use, and anything unparseable is a 400
    rather than a silently empty window that would still be cached.

    ``profile`` is null when the scope is empty, when no genre reaches
    ``_SUGGEST_MIN_SHARE``, or when the matching preset is not configured (a
    custom ``cull_profiles`` set). ``confidence`` and ``evidence`` are
    returned either way — ``confidence`` is what the Suggested badge's
    tooltip shows, ``evidence`` the per-genre counts behind it, for a caller
    that wants to explain the answer rather than just consume ``profile``.
    """
    date_from, date_to = window_or_400(date_from, date_to)
    user_id = user.user_id if user else None
    with get_db() as conn:
        if album_id is not None:
            from api.routers.albums import _check_album_access
            _check_album_access(conn, album_id, user_id)
        rows = _shoot_type_evidence(conn, user_id, album_id, date_from, date_to)

    scores, evidence, photos = _score_shoot_types(rows)
    profiles, _ = _get_cull_profiles()
    profile = None
    confidence = 0.0
    if photos:
        # Ties break on the name so a scope always answers the same thing.
        genre = max(scores, key=lambda g: (scores[g], g))
        confidence = round(min(1.0, scores[genre] / photos), 3)
        if confidence >= _SUGGEST_MIN_SHARE and genre in profiles:
            profile = genre
    return {
        'profile': profile,
        'confidence': confidence,
        'evidence': {'photos': photos, **evidence},
    }


# --- State guard: what the user touched between an agent's preview and its apply ---

GUARD_TTL_S = 15 * 60
GUARD_MAX_PER_USER = 8
# A snapshot holds one tag tuple and one label tuple per planned path. Measured with sys.getsizeof on
# 1000/5000-path snapshots of ~60-character paths: ~314/~381 bytes per path (we budget 450). The cap
# bounds the WHOLE multi-page plan, so the worst case per user is GUARD_MAX_PER_USER (8) x 12000 paths x
# 450 bytes = ~43 MB, under the ~50 MB budget. Above it nothing is stored and the preview reports
# ``state_guard: "unavailable"`` (the apply then falls back to the legacy all-or-nothing digest refusal).
GUARD_MAX_PATHS = 12000
SKIPPED_REPORT_CAP = 50
GUARD_UNAVAILABLE = 'unavailable'
_guard_clock = time.monotonic
_guard_lock = threading.Lock()
# user_id -> {plan_digest: _GuardSnapshot}, least recently used first.
_guard_snapshots: dict = {}


@dataclass(frozen=True)
class _GuardSnapshot:
    tags: frozenset
    rest: str
    labels: dict
    stored_at: float


def reset_state_guard():
    with _guard_lock:
        _guard_snapshots.clear()


def _guard_live(entries):
    """Drop expired snapshots from one user's ordered ``entries``."""
    cutoff = _guard_clock() - GUARD_TTL_S
    for digest in [d for d, snap in entries.items() if snap.stored_at <= cutoff]:
        del entries[digest]


def state_guard_size(user_id):
    with _guard_lock:
        entries = _guard_snapshots.get(user_id, {})
        _guard_live(entries)
        return len(entries)


def state_guard_has(user_id, digest):
    with _guard_lock:
        entries = _guard_snapshots.get(user_id, {})
        _guard_live(entries)
        return digest in entries


def _guard_store(user_id, digest, snapshot):
    """Store ``snapshot`` under ``digest`` unless a live snapshot already holds it (first write wins)."""
    with _guard_lock:
        entries = _guard_snapshots.setdefault(user_id, {})
        _guard_live(entries)
        if digest in entries:
            return
        entries[digest] = snapshot
        while len(entries) > GUARD_MAX_PER_USER:
            del entries[next(iter(entries))]


def _guard_load(user_id, digest):
    with _guard_lock:
        entries = _guard_snapshots.get(user_id, {})
        _guard_live(entries)
        snapshot = entries.pop(digest, None)
        if snapshot is not None:
            entries[digest] = snapshot
        return snapshot


def _plan_tags(plan):
    return frozenset((e['group']['type'], e['group']['group_id'], side, path) for e in plan
                     for side in ('keep', 'reject') for path in e[f'{side}_paths'])


def _remember_plan(user_id, digest, plan, rest, result, labels):
    """Snapshot the plan's tags and labels for the apply's guard, built outside ``_guard_lock``.

    A live snapshot for ``digest`` is kept as is (every later page of a preview lands here again and must
    not re-read labels); a plan above ``GUARD_MAX_PATHS`` stores nothing and flags ``result.state_guard``.
    """
    if state_guard_has(user_id, digest):
        return
    tags = _plan_tags(plan)
    if len(tags) > GUARD_MAX_PATHS:
        result.state_guard = GUARD_UNAVAILABLE
        return
    _guard_store(user_id, digest, _GuardSnapshot(
        tags, rest, {t[3]: labels[t[3]] for t in tags}, _guard_clock()))


def _reconcile_plan(conn, user_id, plan, result, expected_digest, rest, state_guard):
    """The paths to leave out of an apply, or ``AutoCullPlanChanged`` when the plan moved for another reason.

    ``changed`` is every path whose rating / favourite / reject / keep differs from the preview's snapshot. A different plan digest is tolerated only when the difference between the two
    plans' tags names nothing but ``changed`` and the options / overrides part is identical; without a
    snapshot (expired, another worker) it is the plain refusal.
    """
    snapshot = _guard_load(user_id, expected_digest) if state_guard and expected_digest is not None else None
    if state_guard and expected_digest is not None and snapshot is None:
        result.state_guard = GUARD_UNAVAILABLE
    changed = set()
    tags = _plan_tags(plan)
    if snapshot is not None:
        from api.logical_culling import read_culling_labels
        fresh = read_culling_labels(conn, user_id, snapshot.labels, include_kept=True)
        changed |= {path for path, labels in snapshot.labels.items() if fresh[path] != labels}
    if expected_digest is not None and expected_digest != result.plan_digest:
        if snapshot is None or snapshot.rest != rest or \
                any(tag[3] not in changed for tag in snapshot.tags ^ tags):
            raise AutoCullPlanChanged(
                'The plan changed since it was previewed; nothing was written. Preview it again.')
    known = {t[3] for t in tags} | (set(snapshot.labels) if snapshot is not None else set())
    return changed, changed & known


def _drop_skipped(plan, skipped):
    """``plan`` without ``skipped`` paths; a group left with no keeper is skipped whole. Returns the group count."""
    emptied = 0
    for entry in list(plan):
        if not skipped & set(entry['keep_paths'] + entry['reject_paths']):
            continue
        entry['keep'] = [p for p in entry['keep'] if p['path'] not in skipped]
        entry['reject'] = [p for p in entry['reject'] if p['path'] not in skipped]
        if not entry['keep']:
            plan.remove(entry)
            emptied += 1
            continue
        entry['keep_paths'] = [p['path'] for p in entry['keep']]
        entry['reject_paths'] = [p['path'] for p in entry['reject']]
    return emptied


class AutoCullPlanChanged(Exception):
    """The plan no longer matches the digest the caller confirmed."""


class AutoCullOverrideError(ValueError):
    """An override the plan cannot honour; the message names the paths or groups."""


def _plan_entry(group, keep, reject):
    return {'group': group, 'keep': keep, 'reject': reject,
            'keep_paths': [p['path'] for p in keep], 'reject_paths': [p['path'] for p in reject]}


def _plan_group_name(entry):
    return f"{entry['group']['type']} group {entry['group']['group_id']}"


def _plan_keeps_whole(entry):
    return entry['group'].get('sequence_kind') in KEEP_WHOLE_SET_KINDS


def _plan_auto_cull_groups(groups, decided, strictness, min_keep):
    """Split every undecided group; no writes. ``decided`` is not modified."""
    seen = set(decided)
    plan = []
    for group in groups:
        photos = [p for p in group['photos'] if p['path'] not in seen]
        if len(photos) < 2:
            continue
        if group['type'] == 'bracket':
            keep, reject = _bracket_keep_split(photos)
        elif group.get('sequence_kind') in KEEP_WHOLE_SET_KINDS:
            # Reached through the `all`/`burst` feed, where a sweep is
            # still burst-grouped and arrives typed 'burst'. Judging it
            # on `type` alone auto-rejected every frame but the
            # top-scored one -- destroying the set this feature exists
            # to protect, and from a granularity the user never chose.
            keep, reject = photos, []
        else:
            keep, reject = _auto_keep_split(photos, strictness, min_keep)
        seen.update(p['path'] for p in keep)
        seen.update(p['path'] for p in reject)
        plan.append(_plan_entry(group, keep, reject))
    return plan


def _apply_plan_overrides(plan, keep_override, remove_override):
    """Move frames between the sides of ``plan`` in place.

    Returns ``(effective, ignored)``: the overrides that changed the plan, and those naming a
    path the plan does not contain. An override that restates the plan is neither. Refuses
    (``AutoCullOverrideError``) a path in both lists, a removal inside a keep-whole set and a
    group left without a keeper, naming each.
    """
    both = [p for p in keep_override if p in set(remove_override)]
    if both:
        raise AutoCullOverrideError(
            f"Paths in both keep_paths and remove_paths: {', '.join(both)}")
    owner = {}
    for entry in plan:
        for path in entry['keep_paths'] + entry['reject_paths']:
            owner[path] = entry
    ignored = [p for p in keep_override + remove_override if p not in owner]
    whole = [p for p in remove_override
             if p in owner and _plan_keeps_whole(owner[p]) and p in owner[p]['keep_paths']]
    if whole:
        raise AutoCullOverrideError(
            'Frames of a bracket or panorama set are kept whole and cannot be removed: '
            + ', '.join(whole))
    effective = {'keep': [], 'remove': []}
    touched = {}
    for path in keep_override:
        entry = owner.get(path)
        if entry is not None and path in entry['reject_paths']:
            photo = next(p for p in entry['reject'] if p['path'] == path)
            entry['reject'].remove(photo)
            entry['keep'].append(photo)
            effective['keep'].append(path)
            touched[id(entry)] = entry
    for path in remove_override:
        entry = owner.get(path)
        if entry is not None and path in entry['keep_paths'] and path not in entry['reject_paths']:
            photo = next(p for p in entry['keep'] if p['path'] == path)
            entry['keep'].remove(photo)
            entry['reject'].append(photo)
            effective['remove'].append(path)
            touched[id(entry)] = entry
    empty = [_plan_group_name(e) for e in touched.values() if not e['keep']]
    if empty:
        raise AutoCullOverrideError(
            'The overrides would leave no keeper in: ' + ', '.join(empty))
    for entry in touched.values():
        entry['keep_paths'] = [p['path'] for p in entry['keep']]
        entry['reject_paths'] = [p['path'] for p in entry['reject']]
    return effective, ignored


def _auto_cull_plan_digest(plan, options, effective):
    tagged = [f"{e['group']['type']}:{e['group']['group_id']}:{side}:{path}" for e in plan
              for side in ('keep', 'reject') for path in e[f'{side}_paths']]
    body = json.dumps({'plan': sorted(tagged), 'options': options,
                       'overrides': {k: sorted(v) for k, v in effective.items()}},
                      sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(body.encode('utf-8')).hexdigest()


def _auto_cull_highlights(plan, album, minimum):
    return [entry['keep_paths'][0] for entry in plan
            if album and _highlight_quality(entry['keep'][0]) >= minimum]


def _has_keep_decisions(conn, user_id):
    table = 'user_preferences' if user_id and is_multi_user_enabled() else 'photos'
    return any(row[1] == 'is_kept' for row in conn.execute(f'PRAGMA table_info({table})'))


def _auto_cull_rest_digest(options, effective):
    """The part of the plan digest that is not the plan: its options and effective overrides."""
    return _auto_cull_plan_digest([], options, effective)


GROUP_REASON_TEXT_MAX = 80
_REASON_PATTERNS = (
    (re.compile(r'(\d+(?:\.\d+)?)s burst'), 'burst_seconds', (('seconds', float),)),
    (re.compile(r'(\d+(?:\.\d+)?)m burst'), 'burst_minutes', (('minutes', float),)),
    (re.compile(r'(\d+)% similar'), 'similar_percent', (('percent', int),)),
    (re.compile(r'(\d+) photos'), 'photo_count', (('n', int),)),
    (re.compile(r'(\d+) frames, (-?\d+(?:\.\d+)?) EV span'), 'bracket_span',
     (('frames', int), ('ev_span', float))),
    (re.compile(r'(\d+) frames'), 'frame_count', (('frames', int),)),
)


def _group_reason(group):
    """The group's English ``reason`` as ``{'key', 'params'}`` for the client to translate, or None.

    Keys: ``burst`` {}, ``burst_seconds`` {seconds}, ``burst_minutes`` {minutes}, ``similar_percent``
    {percent}, ``photo_count`` {n}, ``bracket_span`` {frames, ev_span}, ``frame_count`` {frames}, and
    ``moment`` {moment} for a scene's narrative-moment label (free text, capped, shown as data).
    """
    reason = group.get('reason')
    if not reason:
        return None
    if reason == 'burst':
        return {'key': 'burst', 'params': {}}
    for pattern, key, params in _REASON_PATTERNS:
        match = pattern.fullmatch(reason)
        if match:
            return {'key': key, 'params': {name: cast(value) for (name, cast), value in zip(params, match.groups())}}
    return {'key': 'moment', 'params': {'moment': str(reason)[:GROUP_REASON_TEXT_MAX]}}


def _auto_cull_page(plan, cursor):
    """One page of preview rows from ``cursor`` and the next cursor (None at the end).

    Whole groups only: stops before the group that would pass 200 photos or ~50 KB of
    serialised rows; the first group of a page is always taken, so an oversized group
    gets a page of its own.
    """
    rows, photos, size = [], 0, 0
    index = cursor
    while index < len(plan):
        entry = plan[index]
        row = {'number': entry['number'], 'group_id': entry['group']['group_id'],
               'type': entry['group']['type'], 'keep_paths': entry['keep_paths'],
               'reject_paths': entry['reject_paths'], 'best_path': entry['keep_paths'][0],
               'kind': entry['group'].get('sequence_kind') or entry['group']['type'],
               'existing_labels_count': entry.get('existing_labels_count', 0),
               'reasons': {p['path']: _compute_cull_reason(p, entry['keep'][0]) for p in entry['reject']}}
        group_reason = _group_reason(entry['group'])
        if group_reason:
            row['group_reason'] = group_reason
        count = len(entry['keep_paths']) + len(entry['reject_paths'])
        row_size = len(json.dumps(row))
        if rows and (photos + count > _AUTO_CULL_PAGE_PHOTOS or size + row_size > _AUTO_CULL_PAGE_BYTES):
            break
        rows.append(row)
        photos += count
        size += row_size
        index += 1
    return rows, (index if index < len(plan) else None)


@dataclass
class AutoCullResult:
    """What one auto-cull sweep decided, with the full path lists.

    The wire response carries one page of ``preview`` (``cursor`` / ``next_cursor``); a
    headless caller needs every path, so those lists live here instead of on the
    response model. ``collected`` is every path that appeared in any collected
    group (before groups were scoped or skipped), ``decided`` the keep and
    reject paths that were actually split.
    """
    processed: int = 0
    kept: int = 0
    rejected: int = 0
    highlights_added: int = 0
    total_pairs: int = 0
    preview: list = field(default_factory=list)
    next_cursor: Optional[int] = None
    plan_digest: str = ''
    decision_state_digest: str = ''
    decision_guard_available: bool = False
    existing_labels: list = field(default_factory=list)
    existing_labels_count: int = 0
    preserved_labels_count: int = 0
    ignored_overrides: list = field(default_factory=list)
    skipped_user_changed: list = field(default_factory=list)
    skipped_user_changed_count: int = 0
    skipped_user_changed_groups: int = 0
    state_guard: Optional[str] = None
    effective_overrides: Optional[dict] = None
    keep_paths: list = field(default_factory=list)
    reject_paths: list = field(default_factory=list)
    decided: set = field(default_factory=set)
    collected: set = field(default_factory=set)
    spanning_skipped: int = 0
    scope_dependent_kinds: list = field(default_factory=list)
    # Every plan entry (the whole plan, not the page ``preview`` carries), numbered 1..n.
    plan: list = field(default_factory=list)


# Group kinds whose membership depends on the date window / candidate pool (similar and scene
# groups are computed over the pool); burst and panorama members are fetched without it. Trimmed brackets (`trim_brackets`) are
# windowed like the rest, so run_auto_cull appends 'bracket' when that option is on.
_SCOPE_DEPENDENT_KINDS = {'all': ['similar'], 'similar': ['similar'], 'scene': ['scene'], 'burst': []}


def _confine_groups_to_scope(groups, path_scope):
    """Restrict collected groups to ``path_scope``; returns (groups, spanning_skipped).

    A group wholly inside the scope is kept as is. A lead-bearing group (burst,
    or any keep-whole sequence set) that crosses the scope edge is skipped whole
    and counted: judging only its in-scope frames would move ``is_burst_lead`` /
    ``burst_reviewed`` on a set the caller only half asked about, and a burst
    query can surface members that are already reviewed. Similar and scene groups
    are scoped in SQL and cannot span, so member-filtering is only a backstop.
    """
    confined = []
    spanning_skipped = 0
    for group in groups:
        photos = group['photos']
        inside = [p for p in photos if path_scope.matches(p['path'])]
        if not inside:
            continue
        if len(inside) == len(photos):
            confined.append(group)
        elif group['type'] == 'burst' or group.get('sequence_kind') in KEEP_WHOLE_SET_KINDS:
            spanning_skipped += 1
        elif len(inside) >= 2:
            confined.append({**group, 'photos': inside})
    return confined, spanning_skipped


def run_auto_cull(conn, db_path, user_id, *, group_by, strictness, min_keep,
                  trim_brackets=False, highlights_album='', dry_run=True,
                  album_id=None, date_from=None, date_to=None, path_scope=None,
                  use_cache=True, membership_groups=False, record=True, cursor=0,
                  keep_override=None, remove_override=None, expected_digest=None,
                  state_guard=False, decision_policy='preserve', expected_state_digest=None):
    """Collect, split and (unless ``dry_run``) apply one auto-cull sweep.

    Shared by ``POST /api/culling/auto`` and ``facet.py --auto-cull``. Raises
    ``HTTPException`` (album access) and ``sqlite3.Error`` to the caller, which
    owns the transaction boundary and the error mapping.

    ``use_cache=False`` keeps the similar/scene computation from writing
    ``stats_cache``; a scoped run is cache-free regardless, since the cache key
    does not carry the scope. ``membership_groups`` additionally collects burst
    and similar group membership into ``AutoCullResult.collected`` (no decisions are
    made from those groups), for callers that must know which photos sit in such a
    group whatever ``group_by`` was. Scene membership counts only when
    ``group_by='scene'``, the one case where scene decisions are made.
    """
    if decision_policy not in ('preserve', 'replace'):
        raise AutoCullOverrideError('Unknown decision policy')
    # Released schemas remain readable by CLI dry runs without migrations. They
    # cannot contain Keep decisions before that column exists, and cannot issue
    # a revision-bound apply precondition without the revisions table.
    has_keep = _has_keep_decisions(conn, user_id)
    has_revisions = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='organization_revisions'").fetchone() is not None
    if not dry_run and not (has_keep and has_revisions):
        raise AutoCullOverrideError('Update the database schema before applying auto-cull decisions.')
    # Reserve the writer before reading labels/membership. A failed upgrade of an
    # existing deferred transaction is refused by SQLite rather than racing edits.
    if not dry_run and not conn.in_transaction:
        conn.execute('BEGIN IMMEDIATE')
    cfg = _get_auto_cull_config()
    vis_sql, vis_params = _culling_visibility_clause(conn, user_id)
    if album_id is not None:
        from api.routers.albums import _check_album_access
        _check_album_access(conn, album_id, user_id)
    use_cache = use_cache and path_scope is None

    groups = _collect_auto_cull_groups(
        conn, user_id, group_by, album_id, date_from, date_to,
        use_cache=use_cache, path_scope=path_scope,
    )
    if trim_brackets:
        groups += _fetch_bracket_groups(
            conn, user_id, vis_sql, vis_params,
            album_id=album_id, date_from=date_from, date_to=date_to,
            redundant_only=True, exclude_rejected=False,
        )
    result = AutoCullResult()
    result.scope_dependent_kinds = list(_SCOPE_DEPENDENT_KINDS.get(group_by, []))
    if trim_brackets:
        result.scope_dependent_kinds.append('bracket')
    result.collected = {p['path'] for g in groups for p in g['photos']}
    if membership_groups and group_by != 'all':
        # Burst and similar membership, whatever `group_by` was. Scene groups are
        # deliberately not added here: they are capture-time windows, not
        # near-duplicates, and only `group_by='scene'` decides anything from them
        # (those are already in `collected` from the normal collection).
        result.collected |= {
            p['path']
            for g in _collect_auto_cull_groups(
                conn, user_id, 'all', album_id, date_from, date_to,
                use_cache=False, path_scope=path_scope)
            for p in g['photos']
        }
    if path_scope is not None:
        groups, result.spanning_skipped = _confine_groups_to_scope(groups, path_scope)
    # Decide leads first: burst before similar before scene, so a photo an
    # earlier group keeps/rejects is never re-decided by a later one.
    groups.sort(key=lambda g: _AUTO_CULL_TYPE_ORDER.get(g['type'], 99))

    from api.logical_culling import read_culling_labels, authority_snapshot
    if not conn.in_transaction:
        conn.execute('BEGIN')
    labels = read_culling_labels(conn, user_id, sorted({p['path'] for group in groups for p in group['photos']}), include_kept=has_keep)
    existing = {path: value for path, value in labels.items() if any(value)}
    result.existing_labels_count = len(existing)
    protected = set(existing) if decision_policy == 'preserve' else set()
    result.preserved_labels_count = len(protected)
    plan = _plan_auto_cull_groups(groups, protected, strictness, min_keep)
    keep_override = list(dict.fromkeys(keep_override or []))
    remove_override = list(dict.fromkeys(remove_override or []))
    effective, result.ignored_overrides = _apply_plan_overrides(
        plan, keep_override, remove_override)
    if keep_override or remove_override:
        result.effective_overrides = {side: len(paths) for side, paths in effective.items()}
    digest_options = {
        'group_by': group_by, 'album_id': album_id, 'date_from': date_from,
        'date_to': date_to, 'strictness': strictness, 'min_keep': min_keep,
        'trim_brackets': trim_brackets, 'highlights_album': highlights_album,
        'decision_policy': decision_policy,
    }
    result.plan_digest = _auto_cull_plan_digest(plan, digest_options, effective)
    result.decision_guard_available = has_keep and has_revisions
    if result.decision_guard_available:
        review_scope = (user_id or '') if is_multi_user_enabled() else ''
        revision_snapshot = organization_capture.snapshot(conn, 'review', review_scope, sorted(labels))
        state = json.dumps({'user': user_id, 'plan': result.plan_digest,
                            'labels': sorted(labels.items()),
                            'logical': authority_snapshot(conn, user_id, labels),
                            'highlights': _auto_cull_highlights(plan, highlights_album, cfg['highlights_min']),
                            'revisions': sorted((path, value['revision']) for path, value in revision_snapshot.items())},
                           sort_keys=True, separators=(',', ':'), ensure_ascii=False)
        result.decision_state_digest = hashlib.sha256(state.encode('utf-8')).hexdigest()
    if expected_state_digest is not None and expected_state_digest != result.decision_state_digest:
        raise AutoCullPlanChanged(
            'Decisions changed since the preview; nothing was written. Preview it again.')
    sides = {path: side for entry in plan for side in ('keep', 'reject') for path in entry[f'{side}_paths']}
    result.existing_labels = [
        {'path': path, 'star_rating': value.star, 'is_favorite': bool(value.favorite),
         'is_rejected': bool(value.rejected), 'is_kept': bool(value.kept),
         'proposed': sides.get(path, 'unchanged')}
        for path, value in sorted(existing.items())[:SKIPPED_REPORT_CAP]
    ]
    for entry in plan:
        entry['existing_labels_count'] = sum(p['path'] in existing for p in entry['group']['photos'])
    rest = _auto_cull_rest_digest(digest_options, effective)
    if dry_run:
        if expected_digest is not None and expected_digest != result.plan_digest:
            raise AutoCullPlanChanged(
                'The plan changed since it was previewed; nothing was written. Preview it again.')
        if state_guard:
            _remember_plan(user_id, result.plan_digest, plan, rest, result, labels)
    else:
        # A matching revision-bound preview supersedes the older, digest-keyed
        # lenient snapshot. Reusing that snapshot could skip newly confirmed
        # choices from a fresh preview with the same plan but a new label state.
        changed, reported = _reconcile_plan(
            conn, user_id, plan, result, expected_digest, rest,
            state_guard and expected_state_digest is None)
        if changed:
            result.skipped_user_changed_groups = _drop_skipped(plan, changed)
        result.skipped_user_changed_count = len(reported)
        result.skipped_user_changed = sorted(reported)[:SKIPPED_REPORT_CAP]
    for number, entry in enumerate(plan, start=1):
        entry['number'] = number
        result.decided.update(entry['keep_paths'])
        result.decided.update(entry['reject_paths'])
        result.keep_paths += entry['keep_paths']
        result.reject_paths += entry['reject_paths']
        result.processed += 1
        result.kept += len(entry['keep_paths'])
        result.rejected += len(entry['reject_paths'])
    result.plan = plan
    result.preview, result.next_cursor = _auto_cull_page(plan, cursor)
    highlight_paths = _auto_cull_highlights(plan, highlights_album, cfg['highlights_min'])
    result.highlights_added = len(highlight_paths)
    if not dry_run:
        # Finish the compound history receipt before committing any label writes.
        # A refusal to represent the history must roll back the entire sweep.
        with organization_capture.action(conn, user_id):
            for entry in plan:
                result.total_pairs += _apply_auto_cull_group(
                    conn, entry['group'], entry['keep_paths'], entry['reject_paths'],
                    user_id, vis_sql, vis_params, record,
                )
            if highlight_paths:
                result.highlights_added = _fill_highlights_album(
                    conn, user_id, highlights_album, highlight_paths,
                )
            conn.execute("DELETE FROM stats_cache WHERE key LIKE 'scenes_%'")
            conn.execute("DELETE FROM stats_cache WHERE key LIKE 'similarity_groups_%'")
        follow_decisions(conn, result.keep_paths + result.reject_paths, user_id)
        conn.commit()
        _invalidate_culling_groups_cache()
        trigger_auto_retrain(db_path, user_id, result.total_pairs, conn=conn)
    return result


def _guard_report(result):
    """The response keys the state guard and lenient overrides add; absent when there is nothing to say."""
    report = {}
    if result.skipped_user_changed_count:
        report['skipped_user_changed'] = result.skipped_user_changed
        report['skipped_user_changed_count'] = result.skipped_user_changed_count
    if result.skipped_user_changed_groups:
        report['skipped_user_changed_groups'] = result.skipped_user_changed_groups
    if result.state_guard:
        report['state_guard'] = result.state_guard
    if result.effective_overrides is not None:
        report['effective_overrides'] = result.effective_overrides
    return report


def _resolve_auto_cull_knobs(body):
    """``(strictness, min_keep)`` for an auto-cull body: explicit value, else the profile's, else the default."""
    cfg = _get_auto_cull_config()
    prof = _resolve_cull_profile(body.profile)
    if body.strictness is not None:
        strictness = body.strictness
    elif prof and prof.get('strictness') is not None:
        strictness = int(prof['strictness'])
    else:
        strictness = cfg['default_strictness']
    if body.min_keep_per_group is not None:
        min_keep = body.min_keep_per_group
    elif prof and prof.get('keep_min_per_group') is not None:
        min_keep = max(1, int(prof['keep_min_per_group']))
    else:
        min_keep = 1
    return strictness, min_keep


@router.post("/api/culling/auto", response_model=AutoCullResponse, response_model_exclude_unset=True)
def auto_cull(
    body: AutoCullBody,
    user: CurrentUser = Depends(require_edition),
):
    """Auto-cull a whole scope in one shot under a keeper budget.

    Per unreviewed group (burst / similar / scene per ``group_by``), photos are
    ranked by ``_compute_burst_score`` and the best plus every photo within the
    strictness-derived margin is kept (floored at ``min_keep_per_group``); the
    rest are rejected. Defaults to ``dry_run`` (no writes — returns the split as
    a preview); an apply additionally records culling comparison pairs per
    group, optionally fills a manual "Highlights" album with the top keep of
    each group scoring at least ``auto_cull.highlights_min``, invalidates the
    culling/scenes/similarity caches once, and nudges one auto-retrain with the
    total pair count.

    Groups are decided in burst→similar→scene order, and every path a group
    keeps or rejects is dropped from later groups before they split. Without
    this, an overlapping photo (a burst lead that is also a similar-group member)
    could end up both kept and rejected, writing contradictory culling pairs.
    Plain ``def`` so FastAPI runs the CPU-heavy collect/split/apply in a
    threadpool instead of stalling the event loop (like GET /api/burst-groups).
    """
    strictness, min_keep = _resolve_auto_cull_knobs(body)
    date_from, date_to = window_or_400(body.date_from, body.date_to)
    with get_db() as conn:
        try:
            from db import DEFAULT_DB_PATH
            result = run_auto_cull(
                conn, DEFAULT_DB_PATH, user.user_id if user else None,
                group_by=body.group_by, strictness=strictness, min_keep=min_keep,
                trim_brackets=body.trim_brackets, highlights_album=body.highlights_album,
                dry_run=body.dry_run, album_id=body.album_id,
                date_from=date_from, date_to=date_to,
                record=not (user and user.is_agent_request),
                cursor=body.cursor, keep_override=body.keep_paths,
                remove_override=body.remove_paths, expected_digest=body.expected_digest,
                state_guard=bool(user and user.is_agent_request),
                decision_policy=body.decision_policy, expected_state_digest=body.expected_state_digest,
            )
            rejected_paths = ({'rejected_paths': result.reject_paths}
                              if not body.dry_run and len(result.reject_paths) <= live_updates.MAX_LIVE_PATHS
                              else {})
            return {
                'groups_processed': result.processed,
                'kept': result.kept,
                'rejected': result.rejected,
                'highlights_added': result.highlights_added,
                'dry_run': body.dry_run,
                'preview': result.preview,
                'next_cursor': result.next_cursor,
                'plan_digest': result.plan_digest,
                'decision_state_digest': result.decision_state_digest,
                'existing_labels': result.existing_labels,
                'existing_labels_count': result.existing_labels_count,
                'existing_labels_truncated': result.existing_labels_count > len(result.existing_labels),
                'preserved_labels_count': result.preserved_labels_count,
                'ignored_overrides': result.ignored_overrides,
                'scope_dependent_kinds': result.scope_dependent_kinds,
                **rejected_paths,
                **_guard_report(result),
            }

        except HTTPException:
            conn.rollback()
            raise
        except AutoCullOverrideError as ex:
            conn.rollback()
            raise HTTPException(status_code=400, detail=str(ex))
        except AutoCullPlanChanged as ex:
            conn.rollback()
            raise HTTPException(status_code=412, detail=str(ex))
        except sqlite3.Error:
            conn.rollback()
            logger.exception("Auto-cull failed")
            raise HTTPException(status_code=500, detail='Internal server error')


CULLING_PLAN_MAX_GROUPS = 500
CULLING_PLAN_MAX_PHOTOS = 5000
# The confirm route refuses more paths than this per group (``CullingConfirmBody.paths``).
CULLING_PLAN_MAX_GROUP_PHOTOS = 1000


def _plan_as_culling_groups(conn, user_id, plan):
    """``(groups, truncated, oversize)``: the plan's entries shaped like ``GET /api/culling-groups`` rows.

    Photos are listed keepers first, then rejects, each reject carrying the reason it ranks below the
    group's best. Caps: ``CULLING_PLAN_MAX_GROUPS`` groups and ``CULLING_PLAN_MAX_PHOTOS`` photos
    (``truncated``); a group over ``CULLING_PLAN_MAX_GROUP_PHOTOS`` is left out and counted in ``oversize``.
    """
    groups, photos_total, truncated, oversize = [], 0, False, 0
    for entry in plan:
        count = len(entry['keep']) + len(entry['reject'])
        if count > CULLING_PLAN_MAX_GROUP_PHOTOS:
            oversize += 1
            continue
        if len(groups) >= CULLING_PLAN_MAX_GROUPS or photos_total + count > CULLING_PLAN_MAX_PHOTOS:
            truncated = True
            break
        best = entry['keep'][0]
        photos = [{**p, 'cull_reason': _compute_cull_reason(p, best)} for p in entry['keep'] + entry['reject']]
        keep_paths = list(entry['keep_paths'])
        groups.append({
            **entry['group'], 'photos': photos, 'count': len(photos), 'best_path': keep_paths[0],
            'plan': {'number': entry['number'], 'keep_paths': keep_paths,
                     'group_reason': _group_reason(entry['group'])},
        })
        photos_total += count
    attach_keeper_probs(conn, groups, user_id)
    attach_user_marks(conn, groups, user_id)
    return groups, truncated, oversize


@router.post("/api/culling/plan", response_model=CullingPlanResponse, response_model_exclude_unset=True)
def culling_plan(
    body: CullingPlanBody,
    user: CurrentUser = Depends(require_edition),
):
    """The assistant's auto-cull plan as culling groups, for the /culling page to show and confirm.

    Recomputes the plan exactly as ``POST /api/culling/auto`` (dry run) would and refuses with 412 when
    its digest is not ``expected_digest`` when one is given: the tab shows only the plan the assistant
    described. Without a digest nothing is checked (the page re-planning at a new strictness). Writes nothing. Plain ``def`` so the collect/split runs in a threadpool.
    """
    strictness, min_keep = _resolve_auto_cull_knobs(body)
    date_from, date_to = window_or_400(body.date_from, body.date_to)
    user_id = user.user_id if user else None
    with get_db() as conn:
        try:
            from db import DEFAULT_DB_PATH
            result = run_auto_cull(
                conn, DEFAULT_DB_PATH, user_id,
                group_by=body.group_by, strictness=strictness, min_keep=min_keep,
                trim_brackets=body.trim_brackets, highlights_album=body.highlights_album,
                dry_run=True, album_id=body.album_id, date_from=date_from, date_to=date_to,
                keep_override=body.keep_paths, remove_override=body.remove_paths,
                expected_digest=body.expected_digest, decision_policy=body.decision_policy,
            )
            groups, truncated, oversize = _plan_as_culling_groups(conn, user_id, result.plan)
            return {
                'groups': groups, 'total_groups': len(result.plan), 'plan_digest': result.plan_digest,
                'truncated': truncated, 'oversize_groups': oversize,
            }
        except HTTPException:
            raise
        except AutoCullOverrideError as ex:
            raise HTTPException(status_code=400, detail=str(ex))
        except AutoCullPlanChanged as ex:
            raise HTTPException(status_code=412, detail=str(ex))
        except sqlite3.Error:
            logger.exception("Culling plan failed")
            raise HTTPException(status_code=500, detail='Internal server error')


_STANDALONE_REJECT_CHUNK = 500


def reject_standalone_below(conn, user_id, scope, min_score, exclude_paths, dry_run):
    """Reject standalone photos scoring under ``min_score``; returns the affected paths.

    "Standalone" is deliberately narrow, because this is the one judgement made
    on a score alone: no sequence set (bracket, panorama, HDR panorama are never
    judged by score), no burst group of two or more (counted regardless of
    rejection or visibility, so the survivor of a culled burst stays protected),
    not the keeper of an earlier similar-group cull (``similarity_reviewed``),
    not a photo that already sits in a culling decision (a ``comparisons`` row
    with ``source='culling'``, as winner or loser; this user's own in multi-user
    mode, anyone's on a single-user install, where the viewer stores them under
    NULL / ``_anonymous`` / ``_legacy`` and the CLI under its own sentinel), which
    is what keeps a scene keeper from being score-rejected on the next run,
    not explicitly kept, favourited or star-rated, and not a member of any group this run
    collected (``exclude_paths``). An unknown ``aggregate`` is never a reason to
    reject. Every preference column is ``COALESCE``d because on a single-user
    install they are the bare ``photos`` columns, NULL on almost every row.

    Writes go through ``set_photos_rejected`` (per-user in multi-user mode), with
    no comparison pairs: a score threshold says nothing about which of two
    photos the user prefers. The caller invalidates caches.
    """
    if not conn.in_transaction:
        conn.execute('BEGIN' if dry_run else 'BEGIN IMMEDIATE')
    from_clause, from_params, is_rejected_col = _rejected_clause(user_id)
    prefs = get_preference_columns(user_id)
    from api.logical_culling import standalone_source
    logical = standalone_source(conn, user_id)
    if logical is not None:
        from_clause, from_params = logical.sql, logical.params
        is_rejected_col = 'photos.is_rejected'
        prefs = {field: f'photos.{field}' for field in prefs}
    vis_sql, vis_params = _culling_visibility_clause(conn, user_id)
    scope_fragment, scope_params = path_scope_sql(scope, 'photos.path')
    per_user = bool(user_id and is_multi_user_enabled())
    # A released read-only schema predating Keep cannot hold Keep decisions.
    # Applies still require the initialized schema and its real column.
    kept_predicate = '1' if dry_run and not _has_keep_decisions(conn, user_id) else f"COALESCE({prefs['is_kept']}, 0) = 0"
    comparison_match = '(c.photo_a_path = photos.path OR c.photo_b_path = photos.path)'
    comparison_scope = "c.source = 'culling'" + (' AND c.user_id = ?' if per_user else '')
    logical_comparison_exclusion = ''
    burst_count = 'COUNT(*) FROM photos g'
    if logical is not None:
        logical_comparison_exclusion = f'''AND NOT EXISTS (
            SELECT 1 FROM logical_asset_members cm WHERE cm.asset_id=photos._logical_asset_id
              AND EXISTS (SELECT 1 FROM comparisons c WHERE {comparison_scope}
                AND (c.photo_a_path=cm.photo_path OR c.photo_b_path=cm.photo_path)))'''
        burst_count = ("COUNT(DISTINCT CASE WHEN gm.asset_id IS NULL THEN 'file:'||g.path ELSE 'asset:'||gm.asset_id END) "
                       'FROM photos g LEFT JOIN logical_asset_members gm ON gm.photo_path=g.path')
    identity_columns = 'photos.path,photos._logical_asset_id' if logical is not None else 'photos.path'
    rows = conn.execute(
        f"""SELECT {identity_columns}
            FROM {from_clause}
            WHERE {vis_sql}
              AND COALESCE({is_rejected_col}, 0) = 0
              AND {kept_predicate}
              AND photos.sequence_kind IS NULL
              AND photos.aggregate IS NOT NULL AND photos.aggregate < ?
              AND COALESCE(photos.similarity_reviewed, 0) = 0
              AND NOT (COALESCE({prefs['is_favorite']}, 0) = 1
                       OR COALESCE({prefs['star_rating']}, 0) > 0)
              AND {scope_fragment}
              AND NOT EXISTS (SELECT 1 FROM comparisons c
                              WHERE {comparison_scope}
                                AND {comparison_match})
              {logical_comparison_exclusion}
              AND (photos.burst_group_id IS NULL
                   OR (SELECT {burst_count}
                       WHERE g.burst_group_id = photos.burst_group_id) < 2)
            ORDER BY photos.path""",
        from_params + vis_params + [min_score] + scope_params
        + ([user_id] * (2 if logical is not None else 1) if per_user else []),
    ).fetchall()
    excluded = set(exclude_paths)
    excluded_assets = set()
    if logical is not None and excluded:
        excluded_assets = {row[0] for row in select_in_chunks(conn,
            'SELECT asset_id FROM logical_asset_members WHERE photo_path IN ({placeholders})', excluded)}
    paths = [r['path'] for r in rows if r['path'] not in excluded
             and (logical is None or r['_logical_asset_id'] not in excluded_assets)]
    if not dry_run:
        with organization_capture.action(conn, user_id):
            for i in range(0, len(paths), _STANDALONE_REJECT_CHUNK):
                set_photos_rejected(conn, paths[i:i + _STANDALONE_REJECT_CHUNK], user_id)
        follow_decisions(conn, paths, user_id)
        conn.commit()
    return paths


def list_keeper_paths(conn, user_id, scope, exclude_paths=()):
    """Every visible, non-rejected photo in ``scope`` minus ``exclude_paths``, by path.

    A dry run passes the paths it would reject as ``exclude_paths`` because the
    database does not reflect them yet; after an apply it is empty.
    """
    from_clause, from_params, is_rejected_col = _rejected_clause(user_id)
    vis_sql, vis_params = _culling_visibility_clause(conn, user_id)
    scope_fragment, scope_params = path_scope_sql(scope, 'photos.path')
    rows = conn.execute(
        f"""SELECT photos.path FROM {from_clause}
            WHERE {vis_sql} AND COALESCE({is_rejected_col}, 0) = 0 AND {scope_fragment}
            ORDER BY photos.path""",
        from_params + vis_params + scope_params,
    ).fetchall()
    excluded = set(exclude_paths)
    return [r['path'] for r in rows if r['path'] not in excluded]


def list_rejected_paths(conn, user_id, scope):
    """Every visible photo in ``scope`` the user has rejected."""
    from_clause, from_params, is_rejected_col = _rejected_clause(user_id)
    vis_sql, vis_params = _culling_visibility_clause(conn, user_id)
    scope_fragment, scope_params = path_scope_sql(scope, 'photos.path')
    rows = conn.execute(
        f"""SELECT photos.path FROM {from_clause}
            WHERE {vis_sql} AND COALESCE({is_rejected_col}, 0) = 1 AND {scope_fragment}""",
        from_params + vis_params + scope_params,
    ).fetchall()
    return {r['path'] for r in rows}


def _visible_paths_or_404(conn, paths, user_id):
    """The subset of ``paths`` the caller may see, or 404 when none of them are.

    Resolved before any write, so a forged path list can never reach a photo
    outside the caller's directory scope.
    """
    vis_sql, vis_params = _culling_visibility_clause(conn, user_id)
    placeholders = ','.join('?' * len(paths))
    visible = [
        row['path'] for row in conn.execute(
            f"SELECT path FROM photos WHERE path IN ({placeholders}) AND {vis_sql}",
            paths + vis_params,
        ).fetchall()
    ]
    if not visible:
        raise HTTPException(status_code=404, detail='No such photos')
    return visible


class SequenceOverrideBody(BaseModel):
    """A manual correction to one set: a panorama/HDR panorama the geometry pass
    missed or mislabelled, or a bracket the exposure-ladder pass missed (#162
    "mark as bracket").

    ``kind`` names what the frames really are; omitting it suppresses the set
    ("this is not one of these"). Keyed on the member paths the caller names,
    never on a group id -- ids are renumbered from 1 on every detection run.
    """
    paths: list[str] = Field(min_length=1, max_length=500)
    kind: Optional[Literal['panorama', 'hdr_panorama', 'bracket']] = None


@router.post("/api/culling-groups/override_sequence")
def override_sequence_group(
    body: SequenceOverrideBody,
    user: CurrentUser = Depends(require_edition),
):
    """Record a sticky correction to what a set of frames is.

    Geometry cannot recover intent: a deliberate sweep and a pan that follows a
    moving subject are the same measurement, so a residual error rate is
    inherent and this is how it is corrected. The correction lands in
    ``photo_sequence_overrides`` rather than in ``photos``, because the detector
    makes ``photos.sequence_*`` match its own result on every run and would
    erase it.

    A forced ``bracket`` is gated here on the same ladder rule the detection
    pass itself enforces (>=2 frames, every one carrying a usable EV, all EVs
    pairwise distinct at 2dp) -- there is no honest "bracket" with a member
    that has no exposure to offset from, so a set that cannot form a ladder is
    rejected outright rather than admitted and left to the next detection run
    to silently drop.

    Takes effect on the next detection run, which
    ``POST /api/scan/detect_panoramas`` triggers.
    """
    user_id = user.user_id if user else None
    paths = [p for p in body.paths if p]
    if not paths:
        raise HTTPException(status_code=400, detail='paths is required')

    with get_db() as conn:
        visible = _visible_paths_or_404(conn, paths, user_id)
        # Reuse the key already on these frames when there is one. Minting a
        # fresh `min(paths)` per call let two overlapping corrections land two
        # kinds under a single key, and the set was then labelled by whichever
        # row the database happened to return first. Scoped to this kind's own
        # family so a bracket mark can never inherit a panorama's key, or the
        # reverse.
        kinds: Optional[tuple[str, ...]]
        if body.kind == BRACKET_KIND:
            kinds = (BRACKET_KIND,)
        elif body.kind:
            kinds = (PANORAMA, HDR_PANORAMA)
        else:
            kinds = None
        group_key = existing_group_key(conn, visible, kinds=kinds) if body.kind else None

        if body.kind == BRACKET_KIND:
            # Gate the UNION of the submitted paths and whatever this key
            # already covers, never just the submitted paths: reusing an
            # existing key merges this mark into that set (below), so a
            # submitted path that merely duplicates one already-applied
            # member's EV can push the whole reused set past the ladder gate
            # without either half looking bad on its own.
            gate_paths = set(visible)
            if group_key is not None:
                gate_paths.update(
                    row['photo_path'] for row in conn.execute(
                        "SELECT photo_path FROM photo_sequence_overrides "
                        "WHERE override_group_key = ? AND sequence_kind = ?",
                        (group_key, BRACKET_KIND),
                    ).fetchall()
                )
            rows = list(select_in_chunks(
                conn, "SELECT f_stop, shutter_speed, iso, date_taken FROM photos "
                "WHERE path IN ({placeholders})", sorted(gate_paths)))
            evs = [exposure_value(r['f_stop'], r['shutter_speed'], r['iso']) for r in rows]
            error = ladder_gate_error(evs)
            if error:
                raise HTTPException(status_code=400, detail=error)
            # Mirrors `_load_photos`: the detection pass never admits a photo it
            # cannot resolve a capture time for, so a forced set must be held to
            # the same rule here -- otherwise the API accepts a member the next
            # detection run's ladder re-check (`resolve_runs`) can never load,
            # which skips the whole forced set and leaves it stuck re-evaluating
            # the same unloadable member every run.
            if any(parse_date(r['date_taken']) is None for r in rows):
                raise HTTPException(
                    status_code=400,
                    detail='every frame needs a parseable capture date to form a ladder')
        set_sequence_overrides(conn, visible, body.kind, group_key=group_key,
                               created_by=user_id)
        conn.commit()
    _invalidate_culling_groups_cache()
    return {'success': True, 'overridden': len(visible),
            'skipped': len(paths) - len(visible), 'kind': body.kind}


@router.post("/api/culling-groups/clear_sequence_override")
def clear_sequence_override(
    body: SequenceOverrideBody,
    user: CurrentUser = Depends(require_edition),
):
    """Drop manual corrections for the named frames, handing them back to the detector."""
    user_id = user.user_id if user else None
    paths = [p for p in body.paths if p]
    if not paths:
        raise HTTPException(status_code=400, detail='paths is required')

    with get_db() as conn:
        visible = _visible_paths_or_404(conn, paths, user_id)
        cleared = clear_sequence_overrides(conn, visible)
        conn.commit()
    _invalidate_culling_groups_cache()
    return {'success': True, 'cleared': cleared}
