"""Scenes View — chronological scene grouping for culling in story order.

Groups burst leads (and standalone, non-burst photos) into "scenes" by
capture-time gaps, so culling follows the shoot's narrative (ceremony →
reception) above the burst/duplicate level. Cache-only — no schema: the computed
scene list is cached in ``stats_cache`` with a 1h TTL. Scene culling reuses the
comparison feed (``group_type='scene'``) so it trains the personal ranker exactly
like burst/similar culling.
"""

import json
import logging
import time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from api import organization_capture
from api.auth import CurrentUser, get_optional_user, require_edition
from api.config import _FULL_CONFIG, config_number
from api.database import get_db
from api.db_helpers import (
    commit_culling_decision, get_visibility_clause, record_culling_decision, set_photos_rejected,
    album_filter_clause, time_window_clauses, scope_cache_key, paginate,
    HIDE_BURSTS_SQL, path_on_disk_clause, scope_sql,
)
from api.models.albums import ScenesResponse
from db.stats_cache import cache_stats_best_effort
from utils.date_utils import parse_date

logger = logging.getLogger(__name__)

router = APIRouter(tags=["scenes"])

_DEFAULT_GAP_MINUTES = 20.0
_DEFAULT_MIN_SIZE = 2
_DEFAULT_MAX_PHOTOS = 5000
_DEFAULT_MAX_SCENE_SIZE = 60
_DEFAULT_ADAPTIVE = True
_DEFAULT_ADAPTIVE_K = 6.0
_CACHE_TTL_SECONDS = 3600


class SceneConfirmBody(BaseModel):
    paths: list[str]
    keep_paths: list[str]


def _scene_config():
    """Read scenes settings from scoring_config.json (with safe defaults)."""
    sc = _FULL_CONFIG.get('scenes', {}) or {}
    return {
        'gap_minutes': config_number(sc, 'gap_minutes', default=_DEFAULT_GAP_MINUTES, name='scenes.gap_minutes'),
        'min_size': int(config_number(sc, 'min_size', default=_DEFAULT_MIN_SIZE, name='scenes.min_size')),
        'max_photos': int(config_number(sc, 'max_photos', default=_DEFAULT_MAX_PHOTOS, name='scenes.max_photos')),
        'max_scene_size': max(1, int(config_number(sc, 'max_scene_size', default=_DEFAULT_MAX_SCENE_SIZE, name='scenes.max_scene_size'))),
        'adaptive': bool(sc.get('adaptive', _DEFAULT_ADAPTIVE)),
        'adaptive_k': config_number(sc, 'adaptive_k', default=_DEFAULT_ADAPTIVE_K, name='scenes.adaptive_k'),
        'split_on_moment_change': bool(sc.get('split_on_moment_change', False)),
        'moment_split_min_run': int(config_number(sc, 'moment_split_min_run', default=4, name='scenes.moment_split_min_run')),
    }


def _photos_has_moment(conn):
    """True when the photos table carries the narrative_moment column.

    Guards the optional moment naming/splitting so scenes still work on a DB that
    predates ``--detect-moments`` (the column is added by init_database, but test
    fixtures and un-migrated DBs may lack it).
    """
    cols = {r[1] for r in conn.execute("PRAGMA table_info(photos)").fetchall()}
    return 'narrative_moment' in cols


def _dominant_moment(rows):
    """Confidence-weighted dominant moment label across a scene's rows."""
    weights = {}
    for r in rows:
        moment = r['narrative_moment']
        if not moment:
            continue
        conf = r['narrative_moment_confidence']
        weights[moment] = weights.get(moment, 0.0) + (conf if conf is not None else 0.5)
    if not weights:
        return None, None
    best = max(weights, key=weights.get)
    total = sum(weights.values())
    return best, (round(weights[best] / total, 3) if total else None)


def _split_on_moment(run, min_run):
    """Sub-split a time-run where the dominant moment changes and holds.

    A boundary is placed where the moment differs from the previous frame, the
    new moment persists for at least ``min_run`` frames, and the current segment
    already holds at least ``min_run`` frames (hysteresis against single-frame
    flips). ``run`` is a list of ``(row, datetime)`` tuples.
    """
    if min_run < 1 or len(run) < 2 * min_run:
        return [run]
    labels = [r['narrative_moment'] for r, _ in run]
    boundaries = [0]
    i = 1
    while i < len(run):
        cur = labels[i]
        if cur is not None and cur != labels[i - 1]:
            persist = 1
            while i + persist < len(run) and labels[i + persist] == cur:
                persist += 1
            if persist >= min_run and (i - boundaries[-1]) >= min_run:
                boundaries.append(i)
                i += persist
                continue
        i += 1
    boundaries.append(len(run))
    return [run[boundaries[k]:boundaries[k + 1]] for k in range(len(boundaries) - 1)]


def _effective_gap_seconds(items, cfg):
    """Resolve the time gap (seconds) that separates two scenes.

    Floors at ``gap_minutes`` and, when ``adaptive`` is on, widens to
    ``adaptive_k × median`` of the shoot's positive consecutive deltas. A
    continuously-shot wedding (tiny median) keeps the tight floor; a sparse
    holiday set (large median) loosens so a 30-minute café stop doesn't split.
    """
    gap_seconds = cfg['gap_minutes'] * 60
    if not cfg['adaptive']:
        return gap_seconds
    deltas = []
    prev = None
    for _, dt in items:
        if prev is not None and dt is not None:
            d = (dt - prev).total_seconds()
            if d > 0:
                deltas.append(d)
        if dt is not None:
            prev = dt
    if deltas:
        deltas.sort()
        median = deltas[len(deltas) // 2]
        gap_seconds = max(gap_seconds, cfg['adaptive_k'] * median)
    return gap_seconds


def _split_oversized(run, max_scene_size):
    """Recursively split a run at its largest internal gap until each chunk fits.

    Guarantees no scene exceeds ``max_scene_size``, so a 997-photo continuous
    run (no inter-scene time gap) still breaks into reviewable scenes. ``run``
    is a list of ``(row, datetime)`` tuples. Among equal-largest gaps (e.g. a
    burst shot at a steady cadence) the split nearest the midpoint is chosen so
    the halves stay balanced instead of peeling off one frame at a time.
    """
    if len(run) <= max_scene_size:
        return [run]
    gaps = []
    for i in range(1, len(run)):
        a, b = run[i - 1][1], run[i][1]
        gaps.append(((b - a).total_seconds() if (a is not None and b is not None) else 0.0, i))
    mid = len(run) / 2
    max_gap = max(g for g, _ in gaps)
    split_i = min((i for g, i in gaps if g >= max_gap - 1e-6), key=lambda i: abs(i - mid))
    return (_split_oversized(run[:split_i], max_scene_size)
            + _split_oversized(run[split_i:], max_scene_size))


def compute_scenes(conn, user_id=None, album_id=None, date_from=None, date_to=None, *,
                   use_cache=True, path_scope=None):
    """Group chronological burst-leads into scenes by capture-time gaps.

    Splits the subject set (burst leads + standalone, minus rejected) on an
    adaptive time gap, then sub-splits any run larger than ``max_scene_size`` so
    a whole wedding never collapses into a single scene. Optionally scoped to an
    album and/or an EXIF capture-time window (used by "Cull this scene"). Results
    are cached in ``stats_cache`` with a 1h TTL. ``use_cache=False`` skips both
    the cache read and write (a call that must leave the database untouched);
    ``path_scope`` (a ``PathScope``) confines the candidates in SQL so the
    ``max_photos`` cap applies inside the scope. A scoped call is always
    cache-free because the cache key does not carry the scope.

    Returns a list of scenes: ``{scene_id, start, end, count, best_path, photos}``.
    """
    cfg = _scene_config()
    vis_sql, vis_params = get_visibility_clause(user_id)
    album_sql, album_params = album_filter_clause(album_id)
    scope_fragment, scope_params = scope_sql(path_scope, 'path')
    use_cache = use_cache and path_scope is None
    if album_params:
        from api.routers.albums import _check_album_access
        _check_album_access(conn, album_params[0], user_id)
    window_clauses, window_params = time_window_clauses(date_from, date_to)

    has_moment = _photos_has_moment(conn)
    # Every input that changes the answer, hashed to a fixed width: the scope
    # half arrives from the query string, so folding it in verbatim let a caller
    # choose both the length and the number of rows written here. The ``scenes``
    # prefix survives in the clear because the cull paths invalidate with
    # ``DELETE FROM stats_cache WHERE key LIKE 'scenes_%'``.
    cache_key = scope_cache_key(
        'scenes',
        cfg['gap_minutes'], cfg['min_size'], cfg['max_scene_size'], cfg['max_photos'],
        cfg['adaptive'], cfg['adaptive_k'], cfg['split_on_moment_change'],
        cfg['moment_split_min_run'], album_id, date_from, date_to, user_id,
    )
    if use_cache:
        cached = conn.execute(
            "SELECT value, updated_at FROM stats_cache WHERE key = ?", (cache_key,)
        ).fetchone()
        if cached and (time.time() - cached['updated_at']) < _CACHE_TTL_SECONDS:
            try:
                return json.loads(cached['value'])
            except (json.JSONDecodeError, TypeError):
                pass

    album_scoped = bool(album_params)
    select_cols = "path, filename, aggregate, date_taken"
    if has_moment:
        select_cols += ", narrative_moment, narrative_moment_confidence"
    where = [
        "date_taken IS NOT NULL",
        HIDE_BURSTS_SQL,
        "(is_rejected IS NULL OR is_rejected = 0)",
        vis_sql,
        path_on_disk_clause(conn),
        album_sql,
        scope_fragment,
    ] + window_clauses
    where_sql = ' AND '.join(where)
    base_params = vis_params + album_params + scope_params + window_params
    if album_scoped:
        # No LIMIT: a manual album is user-curated, so its membership is itself
        # the bound — scoping to an album is the explicit way to get the full set
        # (the whole-library branch below is the one that caps + warns).
        rows = conn.execute(
            f"""SELECT {select_cols}
               FROM photos
               WHERE {where_sql}
               ORDER BY date_taken ASC""",
            base_params,
        ).fetchall()
    else:
        rows = conn.execute(
            f"""SELECT {select_cols}
               FROM photos
               WHERE {where_sql}
               ORDER BY date_taken ASC
               LIMIT ?""",
            base_params + [cfg['max_photos']],
        ).fetchall()
        if len(rows) >= cfg['max_photos']:
            total = conn.execute(
                f"SELECT COUNT(*) FROM photos WHERE {where_sql}", base_params,
            ).fetchone()[0]
            if total > cfg['max_photos']:
                logger.warning(
                    "Scenes truncated to %d of %d photos (whole-library); "
                    "scope to an album for the full set.",
                    cfg['max_photos'], total,
                )

    items = [(row, parse_date(row['date_taken'])) for row in rows]
    gap_seconds = _effective_gap_seconds(items, cfg)

    runs = []
    current = []
    prev_dt = None
    for row, dt in items:
        if prev_dt is not None and dt is not None and (dt - prev_dt).total_seconds() > gap_seconds:
            if current:
                runs.append(current)
            current = []
        current.append((row, dt))
        if dt is not None:
            prev_dt = dt
    if current:
        runs.append(current)

    split_on_moment = has_moment and cfg['split_on_moment_change']
    scenes = []
    for run in runs:
        moment_runs = (
            _split_on_moment(run, cfg['moment_split_min_run']) if split_on_moment else [run]
        )
        for sub in moment_runs:
            for chunk in _split_oversized(sub, cfg['max_scene_size']):
                if len(chunk) < cfg['min_size']:
                    continue
                chunk_rows = [r for r, _ in chunk]
                best = max(chunk_rows, key=lambda p: p['aggregate'] if p['aggregate'] is not None else -1.0)
                scene = {
                    'scene_id': len(scenes),
                    'start': chunk_rows[0]['date_taken'],
                    'end': chunk_rows[-1]['date_taken'],
                    'count': len(chunk_rows),
                    'best_path': best['path'],
                    'photos': [
                        {'path': p['path'], 'filename': p['filename'], 'aggregate': p['aggregate'],
                         'date_taken': p['date_taken']}
                        for p in chunk_rows
                    ],
                }
                if has_moment:
                    scene['moment'], scene['moment_confidence'] = _dominant_moment(chunk_rows)
                scenes.append(scene)

    if use_cache:
        cache_stats_best_effort(conn, [(cache_key, json.dumps(scenes))])
    return scenes


@router.get(
    "/api/scenes",
    response_model=ScenesResponse,
    response_model_exclude_unset=True,
)
def api_scenes(
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    album_id: Optional[int] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    summary: bool = Query(False),
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Paginated chronological scenes for culling in story order.

    With ``summary=true`` each scene omits its ``photos`` list — used by the
    culling scope cascade's per-album scene menu, which only needs the scene
    label/window, not every member photo.
    """
    user_id = user.user_id if user else None
    with get_db() as conn:
        scenes = compute_scenes(
            conn, user_id=user_id, album_id=album_id, date_from=date_from, date_to=date_to,
        )
    total = len(scenes)
    total_pages, start = paginate(total, page, per_page)
    page_scenes = scenes[start:start + per_page]
    if not summary:
        from db.preview_versions import attach_preview_versions
        with get_db() as conn:
            attach_preview_versions(conn, [photo for scene in page_scenes for photo in scene['photos']])
    if summary:
        page_scenes = [{k: v for k, v in s.items() if k != 'photos'} for s in page_scenes]
    return {
        'scenes': page_scenes,
        'total': total,
        'page': page,
        'per_page': per_page,
        'total_pages': total_pages,
    }


def apply_scene_cull(
    body: SceneConfirmBody,
    user: CurrentUser = Depends(require_edition),
):
    """Cull a scene: reject the non-kept photos and feed the comparison signal.

    Marks non-kept photos as rejected, records culling pairs with
    ``group_type='scene'`` (so the personal ranker learns from the decision),
    invalidates the scenes cache and nudges an auto-retrain. Not a route of its
    own — the unified culling feed (``POST /api/culling-groups/confirm`` with
    ``type='scene'``) is the single cull surface; this is its scene branch.
    A bracket or panorama frame in ``paths`` is left untouched, as in
    ``burst_culling.select_burst_photos`` (issue #584).
    """
    with get_db() as conn:
        try:
            user_id = user.user_id if user else None

            group_paths = set(body.paths)
            keep_set = set(body.keep_paths)
            invalid = keep_set - group_paths
            if invalid:
                raise HTTPException(status_code=400, detail=f'Paths not in scene: {list(invalid)[:3]}')

            # Bound the action to photos the caller can actually see: a client must
            # not reject (or train the ranker on) arbitrary library paths it never
            # had in its scene. In single-user mode the clause is a no-op.
            sequence_members = set()
            if group_paths:
                vis_sql, vis_params = get_visibility_clause(user_id)
                placeholders = ','.join('?' * len(group_paths))
                all_paths = list(group_paths)
                rows = conn.execute(
                    f"SELECT path, sequence_kind FROM photos WHERE path IN ({placeholders}) AND {vis_sql}",
                    all_paths + vis_params,
                ).fetchall()
                visible = {row['path'] for row in rows}
                group_paths &= visible
                keep_set &= visible
                # A set is culled whole in its own feed: its frames are neither
                # kept, rejected nor paired here -- see burst_culling._sequence_members.
                from api.routers.burst_culling import _sequence_members
                sequence_members = _sequence_members(rows)
                group_paths -= sequence_members
                keep_set -= sequence_members

            reject_paths = list(group_paths - keep_set)
            with organization_capture.action(conn, user_id):
                set_photos_rejected(conn, reject_paths, user_id, agent=bool(user and user.is_agent_request))
                added = record_culling_decision(
                    conn, keep_set, reject_paths, sequence_members,
                    user_id=user_id, group_type='scene', record=not user.is_agent_request,
                )
            conn.execute("DELETE FROM stats_cache WHERE key LIKE 'scenes_%'")
            commit_culling_decision(conn, user_id, added, group_paths)

            # The unified culling feed stores its burst/similar groups; a scene cull
            # rejects photos those groups may include, so no stored feed is fresh any
            # more (imported lazily — burst_culling imports this module).
            from api.routers.burst_culling import _invalidate_culling_groups_cache
            _invalidate_culling_groups_cache()
            return {'status': 'ok', 'kept': len(keep_set), 'rejected': len(reject_paths)}

        except HTTPException:
            raise
        except Exception:
            conn.rollback()
            logger.exception("Failed to confirm scene")
            raise HTTPException(status_code=500, detail='Internal server error')
