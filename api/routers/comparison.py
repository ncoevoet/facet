"""
Comparison router -- pairwise photo ranking, weight optimization, downloads.

"""

import json
import logging
import os
import asyncio
import sqlite3
import sys
from io import BytesIO
from pathlib import Path
from typing import Literal, Optional, TYPE_CHECKING

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, create_model, field_validator

from api.auth import CurrentUser, get_optional_user, require_edition
from api.config import (
    child_process_env,
    VIEWER_CONFIG, _CONFIG_PATH, FACET_SCRIPT,
    get_comparison_mode_settings,
    reload_config, invalidate_stats_cache, server_config_path, server_scoring_config,
)
from api.database import get_db
from api.path_validation import resolve_photo_disk_path
from api.db_helpers import (
    get_visibility_clause, library_lock_held_error, refuse_while_gallery_index_build_runs,
)
from api.models.comparison import (
    NextPairResponse, DownloadOptionsResponse, CategoryPrioritiesResponse,
    ScoringContextsResponse, ComparisonStatsResponse, CategoryWeightsResponse,
    LearnedWeightsResponse, SuggestFiltersResponse, CategoryOverrideResponse,
    WeightSnapshotsResponse, RestoreWeightsResponse,
    PanoramaDetectionSettingsResponse, PanoramaDetectionUpdateResponse,
)
from config.category_filter import _to_float
from db import DEFAULT_DB_PATH, record_weight_snapshot, delete_weight_snapshot
from api.config_writes import update_category_weights
from optimization.learning_policy import unavailable_if_external
from utils.image_loading import RAW_EXTENSIONS
from utils.panorama import DEFAULTS as PANORAMA_DEFAULTS

logger = logging.getLogger(__name__)

router = APIRouter(tags=["comparison"])

# DB column name -> config weight name for every weightable metric. The values
# are what learned_weights, confidence and category_weights report (as
# '<name>_percent'), and what the optimizer keys its weights by.
METRIC_NAME_MAPPING = {
    # Primary quality
    'aesthetic': 'aesthetic',
    'quality_score': 'quality',
    'face_quality': 'face_quality',
    'face_sharpness': 'face_sharpness',
    'eye_sharpness': 'eye_sharpness',
    'tech_sharpness': 'tech_sharpness',
    # Composition
    'comp_score': 'composition',
    'power_point_score': 'power_point',
    'leading_lines_score': 'leading_lines',
    # Technical
    'exposure_score': 'exposure',
    'color_score': 'color',
    'contrast_score': 'contrast',
    'dynamic_range_stops': 'dynamic_range',
    'mean_saturation': 'saturation',
    'noise_sigma': 'noise',
    # Bonuses
    'isolation_bonus': 'isolation',
    # Supplementary PyIQA
    'aesthetic_iaa': 'aesthetic_iaa',
    'face_quality_iqa': 'face_quality_iqa',
    'liqe_score': 'liqe',
    # Subject saliency
    'subject_sharpness': 'subject_sharpness',
    'subject_prominence': 'subject_prominence',
    'subject_placement': 'subject_placement',
    'bg_separation': 'bg_separation',
}


# ---------------------------------------------------------------------------
# Pydantic request bodies
# ---------------------------------------------------------------------------

class ComparisonSubmitBody(BaseModel):
    photo_a: str
    photo_b: str
    winner: str
    category: Optional[str] = None


class ComparisonEditBody(BaseModel):
    id: int
    winner: str


class ComparisonDeleteBody(BaseModel):
    id: int


def _validate_weight_dict(v: dict) -> dict:
    """Validate that all weight values are numeric and within allowed ranges."""
    for key, value in v.items():
        if key == 'bonus':
            if not isinstance(value, (int, float)) or not (-5 <= value <= 5):
                raise ValueError(f'bonus must be between -5 and 5, got {value}')
        elif not isinstance(value, (int, float)):
            raise ValueError(f'Weight "{key}" must be numeric, got {type(value).__name__}')
        elif not (0 <= value <= 100):
            raise ValueError(f'Weight "{key}" must be between 0 and 100, got {value}')
    return v


class UpdateWeightsBody(BaseModel):
    category: str
    weights: dict
    modifiers: Optional[dict] = None
    filters: Optional[dict] = None
    recalculate: bool = False

    validate_weights = field_validator('weights')(_validate_weight_dict)


class PreviewScoreBody(BaseModel):
    path: str
    weights: dict = {}

    validate_weights = field_validator('weights')(_validate_weight_dict)


class SuggestFiltersBody(BaseModel):
    path: str
    target_category: str


class OverrideCategoryBody(BaseModel):
    path: str
    category: str


class ClearCategoryOverrideBody(BaseModel):
    path: str


class CategoryPrioritiesBody(BaseModel):
    order: list[str]


class ScoringContextBody(BaseModel):
    """Both lists are required: the PUT replaces the whole delta.

    Defaulting either to ``[]`` made a partial body silently destructive — a
    caller sending only ``promote`` wiped the context's ``excluded`` list with
    no error. Requiring both turns that into a 422 the caller can see.
    """

    promote: list[str]
    excluded: list[str]


class SaveSnapshotBody(BaseModel):
    category: str = 'others'
    description: str = ''
    accuracy_before: Optional[float] = None
    accuracy_after: Optional[float] = None
    comparisons_used: Optional[int] = None
    created_by: str = 'manual'


class RestoreWeightsBody(BaseModel):
    snapshot_id: int


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/api/comparison/next_pair", response_model=NextPairResponse, response_model_exclude_unset=True)
def api_comparison_next_pair(
    strategy: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    user: CurrentUser = Depends(require_edition),
):
    """Get the next pair of photos for comparison."""
    from comparison import PairSelector
    from api.config import VIEWER_CONFIG

    cmp_cfg = VIEWER_CONFIG.get('comparison_mode', {})
    resolved = strategy or cmp_cfg.get('pair_selection_strategy', 'learning')
    pool_size = cmp_cfg.get('candidate_pool_size', 200)

    selector = PairSelector(DEFAULT_DB_PATH, candidate_pool_size=pool_size)
    pair = selector.get_next_pair(strategy=resolved, category=category)

    if not pair:
        return {'error': 'No more pairs available for comparison'}

    return pair


def _validate_and_resolve(path: str, user: Optional[CurrentUser]):
    """Validate a photo path against DB and resolve to disk path.

    Returns (db_path, real_disk) or raises HTTPException.
    """
    if not path:
        raise HTTPException(status_code=400, detail='path required')

    with get_db() as conn:
        user_id = user.user_id if user else None
        vis_sql, vis_params = get_visibility_clause(user_id)
        row = conn.execute(
            f"SELECT path, sequence_kind FROM photos WHERE path = ? AND {vis_sql}",
            [path] + vis_params
        ).fetchone()

    if not row:
        raise HTTPException(status_code=404, detail='File not found')

    db_path = row['path']
    real_disk = resolve_photo_disk_path(db_path)
    return db_path, real_disk, row['sequence_kind']


def _authorized_download_raw(db_path: str, real_disk: str, user: Optional[CurrentUser]) -> str | None:
    """Use the related-file visibility policy before offering or opening a RAW.

    A visible JPEG does not grant access to an independently indexed companion.
    Unindexed companions are permitted only by the existing single-user policy.
    """
    from api.related_files import related_files

    user_id = user.user_id if user else None
    with get_db() as conn:
        conn.execute('BEGIN')
        vis_sql, vis_params = get_visibility_clause(user_id)
        if not conn.execute(f'SELECT 1 FROM photos WHERE path = ? AND {vis_sql}',
                            [db_path, *vis_params]).fetchone():
            raise HTTPException(404, 'File not found')
        if Path(real_disk).suffix.lower() in RAW_EXTENSIONS:
            return real_disk
        inventory = related_files(conn, db_path, user_id)
        if inventory['inventory_state'] != 'checked':
            return None
        for entry in inventory['files']:
            if entry['kind'] == 'raw' and entry['state'] == 'available' and entry['raw_download']:
                return str(Path(real_disk).parent / entry['name'])
    return None


def _missing_raw_fallback(real_disk: str) -> bool:
    """Fall back only when no RAW entry exists, including inaccessible links."""
    photo = Path(real_disk)
    for extension in RAW_EXTENSIONS:
        for spelling in (extension, extension.upper()):
            candidate = photo.with_name(photo.stem + spelling)
            try:
                candidate.lstat()
            except FileNotFoundError:
                continue
            except OSError:
                return False
            return False
    return True


def _download_options_raw(db_path: str, real_disk: str, user: Optional[CurrentUser]) -> str | None:
    """A cached absence can omit an option; it never grants a RAW download.

    The common JPEG-only case reuses the companion resolver's bounded TTL cache.
    Positive hints still require the current authorized inventory, and download
    handlers keep calling that inventory directly.
    """
    from api.raw_processing import companion_raw_known_missing
    if companion_raw_known_missing(real_disk):
        return None
    return _authorized_download_raw(db_path, real_disk, user)


@router.get("/api/download/options", response_model=DownloadOptionsResponse, response_model_exclude_unset=True)
def api_download_options(
    path: str = Query(...),
    is_shared: bool = Query(False),
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Return available download types for a photo."""
    from api.raw_processing import get_darktable_profiles

    db_path, real_disk, _ = _validate_and_resolve(path, user)

    options: list[dict] = [{'type': 'original', 'label': 'original'}]

    raw_path = _download_options_raw(db_path, real_disk, user)
    if raw_path:
        for profile_name in get_darktable_profiles():
            options.append({'type': 'darktable', 'profile': profile_name, 'label': profile_name})
        if not is_shared:
            ext = Path(raw_path).suffix.lstrip('.').lower()
            options.append({'type': 'raw', 'label': 'raw', 'extension': ext})

    return {'options': options}


@router.get("/api/download")
async def api_download_single(
    path: str = Query(...),
    type: Literal['original', 'darktable', 'raw'] = Query('original'),
    profile: str = Query(''),
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Download a single photo file (validated against database).

    Supports three download types via the ``type`` query parameter:

    - ``original`` — serve the file as-is (JPG/HEIF) or rawpy-converted (RAW).
    - ``darktable`` — convert companion RAW with a named darktable profile.
    - ``raw`` — serve the companion RAW file as-is.
    - If no companion RAW exists, ``raw`` and ``darktable`` return the original.
    """
    from api.raw_processing import convert_raw_darktable_async

    db_path, real_disk, sequence_kind = await asyncio.to_thread(_validate_and_resolve, path, user)

    quality = VIEWER_CONFIG['display'].get('image_jpeg_quality', 96)
    stem = os.path.splitext(os.path.basename(db_path))[0]

    # --- Darktable profile export ---
    if type == 'darktable':
        raw_path = await asyncio.to_thread(_authorized_download_raw, db_path, real_disk, user)
        if not raw_path:
            if await asyncio.to_thread(_missing_raw_fallback, real_disk):
                return await asyncio.to_thread(_serve_original, real_disk, db_path, quality, sequence_kind)
            raise HTTPException(404, 'RAW file not found')

        try:
            jpeg_bytes = await convert_raw_darktable_async(raw_path, profile, quality)
        except ValueError:
            raise HTTPException(status_code=400, detail=f'Unknown darktable profile: {profile}')
        except Exception:
            logger.exception("Darktable conversion failed: %s (profile=%s)", real_disk, profile)
            raise HTTPException(status_code=500, detail='Failed to convert RAW file')

        safe_profile = profile.replace('"', '').replace('/', '_')
        download_name = f'{stem}_{safe_profile}.jpg'
        return StreamingResponse(
            BytesIO(jpeg_bytes),
            media_type='image/jpeg',
            headers={'Content-Disposition': f'attachment; filename="{download_name}"'},
        )

    # --- RAW file download ---
    if type == 'raw':
        raw_path = await asyncio.to_thread(_authorized_download_raw, db_path, real_disk, user)
        if not raw_path:
            if await asyncio.to_thread(_missing_raw_fallback, real_disk):
                return await asyncio.to_thread(_serve_original, real_disk, db_path, quality, sequence_kind)
            raise HTTPException(404, 'RAW file not found')

        return FileResponse(
            raw_path,
            media_type='application/octet-stream',
            filename=os.path.basename(raw_path),
        )

    # --- Original file download ---
    # rawpy decodes a standalone RAW here: seconds of CPU, so off the event loop.
    return await asyncio.to_thread(_serve_original, real_disk, db_path, quality, sequence_kind)


def _serve_original(real_disk: str, db_path: str, quality: int,
                    sequence_kind: Optional[str] = None):
    """Serve a photo file as-is, converting standalone RAW via rawpy.

    "As-is" is why a bracketed frame is converted with no correction at all,
    exactly as ``/image`` serves it: the camera preview's tone curve and the
    ``bright`` gain both crush the highlight headroom the bracket was shot to
    capture, and a downloaded bracket frame is on its way to an HDR merge where
    that headroom is the payload. The edited look is what the ``darktable``
    download type is for.
    """
    from api.raw_processing import convert_raw_to_jpeg

    if Path(real_disk).suffix.lower() in RAW_EXTENSIONS:
        try:
            jpeg_bytes = convert_raw_to_jpeg(real_disk, quality, sequence_kind)
        except Exception:
            logger.exception("Failed to convert RAW file for download: %s", real_disk)
            raise HTTPException(status_code=500, detail='Failed to convert RAW file')

        download_name = os.path.splitext(os.path.basename(db_path))[0] + '.jpg'
        return StreamingResponse(
            BytesIO(jpeg_bytes),
            media_type='image/jpeg',
            headers={'Content-Disposition': f'attachment; filename="{download_name}"'},
        )

    return FileResponse(
        real_disk,
        media_type='application/octet-stream',
        filename=os.path.basename(real_disk),
    )


@router.post("/api/comparison/submit")
def api_comparison_submit(
    body: ComparisonSubmitBody,
    user: CurrentUser = Depends(require_edition),
):
    """Submit a comparison result."""
    from comparison import ComparisonManager

    if not body.photo_a or not body.photo_b or not body.winner:
        raise HTTPException(status_code=400, detail='Missing required fields')

    manager = ComparisonManager(DEFAULT_DB_PATH)
    success = manager.submit_comparison(
        body.photo_a, body.photo_b, body.winner, body.category,
        user_id=user.user_id,
    )

    if success:
        stats = manager.get_statistics()
        return {'success': True, 'stats': stats}
    else:
        raise HTTPException(status_code=500, detail='Failed to save comparison')


@router.post("/api/comparison/reset")
def api_comparison_reset(
    user: CurrentUser = Depends(require_edition),
):
    """Reset all comparison data."""
    with get_db() as conn:
        try:
            conn.execute("DELETE FROM comparisons")
            conn.execute("DELETE FROM learned_scores")
            conn.execute("DELETE FROM weight_optimization_runs")
            conn.commit()
            return {'success': True, 'message': 'All comparison data has been reset'}
        except sqlite3.Error:
            logger.exception("Failed to reset comparison data")
            raise HTTPException(status_code=500, detail='Reset failed')


@router.post("/api/recalculate")
async def api_recalculate(
    user: CurrentUser = Depends(require_edition),
):
    """Recalculate all categories and aggregate scores.

    Runs the same logic as ``python facet.py --recompute-average``.
    """
    refuse_while_gallery_index_build_runs()
    try:
        config_path = str(_CONFIG_PATH)

        proc = await asyncio.create_subprocess_exec(
            sys.executable, FACET_SCRIPT, '--recompute-average', '--config', config_path,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=child_process_env(),
        )
        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(proc.communicate(), timeout=300)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.communicate()
            raise HTTPException(
                status_code=500,
                detail='Recalculation timed out (>5 minutes). Run manually with: python facet.py --recompute-average',
            )

        stdout = stdout_bytes.decode(errors='replace')
        stderr = stderr_bytes.decode(errors='replace')

        if proc.returncode == 0:
            return {
                'success': True,
                'message': 'Recalculation complete',
                'output': stdout,
            }
        else:
            raise HTTPException(
                status_code=500,
                detail=f'Recalculation failed: {stderr or stdout}',
            ) from library_lock_held_error(proc.returncode)

    except HTTPException:
        raise
    except Exception:
        logger.exception("Recalculation failed")
        raise HTTPException(status_code=500, detail='Recalculation failed')


@router.post("/api/config/update_weights")
async def api_update_weights(
    body: UpdateWeightsBody,
    user: CurrentUser = Depends(require_edition),
):
    """Update category weights in scoring_config.json."""
    try:
        if not body.category:
            raise HTTPException(status_code=400, detail='Missing category')
        if not body.weights:
            raise HTTPException(status_code=400, detail='Missing weights')

        config_path = str(_CONFIG_PATH)

        # A loose full-config backup is only needed when non-weight config
        # (modifiers/filters) changes -- the snapshot table is weights-only.
        # Off the event loop: it waits on CONFIG_WRITE_LOCK and writes the config
        # file and a snapshot row.
        backup_path = await asyncio.to_thread(
            update_category_weights,
            config_path, body.category, 'auto:edit', get_db,
            not_found_detail=f'Category "{body.category}" not found in config',
            weights=body.weights,
            modifiers=body.modifiers,
            filters=body.filters,
            backup=body.modifiers is not None or body.filters is not None,
        )

        await asyncio.to_thread(reload_config)  # re-reads the config and secret files
        invalidate_stats_cache()

        result = {
            'success': True,
            'message': f'Weights updated for category "{body.category}"',
            'backup': backup_path,
        }

        # Optionally trigger recalculation (only for the updated category)
        if body.recalculate:
            try:
                proc = await asyncio.create_subprocess_exec(
                    sys.executable, FACET_SCRIPT, '--recompute-category', body.category,
                    '--config', config_path,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env=child_process_env(),
                )
                try:
                    stdout_bytes, stderr_bytes = await asyncio.wait_for(proc.communicate(), timeout=300)
                except asyncio.TimeoutError:
                    proc.kill()
                    await proc.communicate()
                    result['recalculated'] = False
                    result['recalculate_error'] = 'Recalculation timed out'
                else:
                    if proc.returncode == 0:
                        result['recalculated'] = True
                        result['message'] += ' and scores recalculated'
                    else:
                        result['recalculated'] = False
                        result['recalculate_error'] = (stderr_bytes or stdout_bytes).decode(errors='replace')
            except Exception:
                logger.exception("Post-update recalculation failed for category %s", body.category)
                result['recalculated'] = False
                result['recalculate_error'] = 'Recalculation failed'

        return result

    except HTTPException:
        raise
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail='Config file not found')
    except json.JSONDecodeError:
        raise HTTPException(status_code=500, detail='Invalid JSON in config')
    except Exception:
        logger.exception("Failed to update weights")
        raise HTTPException(status_code=500, detail='Failed to update weights')


@router.get("/api/config/category_priorities", response_model=CategoryPrioritiesResponse, response_model_exclude_unset=True)
def api_get_category_priorities(
    user: CurrentUser = Depends(require_edition),
):
    """List categories in current evaluation (priority) order."""

    config = server_scoring_config()
    return {
        'categories': [
            {
                'name': cat['name'],
                'priority': cat.get('priority', 100),
                'filters': cat.get('filters', {}),
            }
            for cat in config.get_categories()
        ],
    }


@router.post("/api/config/category_priorities")
def api_update_category_priorities(
    body: CategoryPrioritiesBody,
    user: CurrentUser = Depends(require_edition),
):
    """Reorder category evaluation priority."""
    from api.config_writes import update_category_priorities

    try:
        backup_path = update_category_priorities(str(_CONFIG_PATH), body.order)

        reload_config()
        invalidate_stats_cache()

        return {
            'success': True,
            'message': 'Category priorities updated',
            'backup': backup_path,
        }

    except HTTPException:
        raise
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail='Config file not found')
    except json.JSONDecodeError:
        raise HTTPException(status_code=500, detail='Invalid JSON in config')
    except Exception:
        logger.exception("Failed to update category priorities")
        raise HTTPException(status_code=500, detail='Failed to update category priorities')


@router.get("/api/config/scoring_contexts", response_model=ScoringContextsResponse, response_model_exclude_unset=True)
def api_get_scoring_contexts(
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """List configured scoring contexts with each one's effective category order."""

    config = server_scoring_config()
    contexts = config.get_scoring_contexts()

    return {
        'contexts': [
            {
                'name': name,
                'label_key': context_cfg.get('label_key'),
                'promote': context_cfg.get('promote', []),
                'excluded': context_cfg.get('excluded', []),
                'suggest_from_moments': context_cfg.get('suggest_from_moments', []),
                'effective_order': [cat_name for cat_name, _ in config.resolve_context_order(name)],
            }
            for name, context_cfg in contexts.items()
        ],
    }


@router.put("/api/config/scoring_contexts/{name}")
def api_update_scoring_context(
    name: str,
    body: ScoringContextBody,
    user: CurrentUser = Depends(require_edition),
):
    """Rewrite one scoring context's promote/excluded delta.

    Only the delta is editable — the non-promoted categories keep the global
    priority order that ``POST /api/config/category_priorities`` owns.
    ``resolve_context_order`` memoizes per ``ScoringConfig`` instance and every
    reader builds a fresh one per request, so the rewritten delta is picked up
    without any cache to invalidate here.

    Both lists are required and replace the stored delta wholesale: a partial
    body is a 422, an unknown ``name`` a 404, and a body naming a category that
    cannot be promoted or excluded a 400.
    """
    from api.config_writes import update_scoring_context

    try:
        backup_path = update_scoring_context(str(_CONFIG_PATH), name, body.promote, body.excluded)

        reload_config()
        invalidate_stats_cache()

        return {
            'success': True,
            'message': f'Scoring context "{name}" updated',
            'backup': backup_path,
        }

    except HTTPException:
        raise
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail='Config file not found')
    except json.JSONDecodeError:
        raise HTTPException(status_code=500, detail='Invalid JSON in config')
    except Exception:
        logger.exception("Failed to update scoring context %s", name)
        raise HTTPException(status_code=500, detail='Failed to update scoring context')


@router.get("/api/comparison/stats", response_model=ComparisonStatsResponse, response_model_exclude_unset=True)
def api_comparison_stats(
    user: CurrentUser = Depends(require_edition),
):
    """Get comparison statistics."""
    from comparison import ComparisonManager
    manager = ComparisonManager(DEFAULT_DB_PATH)
    stats = manager.get_statistics()
    settings = get_comparison_mode_settings()
    stats['min_comparisons_for_optimization'] = settings.get('min_comparisons_for_optimization', 30)
    stats['pair_selection_strategy'] = settings.get('pair_selection_strategy', 'learning')
    return stats


@router.get("/api/comparison/photo_metrics")
def api_comparison_photo_metrics(
    paths: str = Query(''),
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Get raw metrics for photos (for client-side score preview).

    Query params:
        paths: Comma-separated list of photo paths (max 2)
    """
    if not paths:
        raise HTTPException(status_code=400, detail='Missing paths parameter')

    path_list = [p.strip() for p in paths.split(',') if p.strip()]
    if len(path_list) > 2:
        raise HTTPException(status_code=400, detail='Maximum 2 paths allowed')

    # Columns needed for score calculation
    metric_columns = [
        'path', 'category', 'aggregate',
        'aesthetic', 'face_quality', 'eye_sharpness', 'tech_sharpness',
        'color_score', 'exposure_score', 'comp_score', 'isolation_bonus',
        'quality_score', 'contrast_score', 'dynamic_range_stops',
        'noise_sigma', 'histogram_bimodality', 'mean_saturation',
        'is_blink', 'is_silhouette', 'face_ratio', 'face_count',
        'scoring_model', 'tags', 'is_monochrome', 'leading_lines_score',
        'power_point_score', 'histogram_spread', 'mean_luminance',
        'aesthetic_iaa', 'face_quality_iqa', 'liqe_score',
        'subject_sharpness', 'subject_prominence', 'subject_placement', 'bg_separation',
    ]

    user_id = user.user_id if user else None
    vis_sql, vis_params = get_visibility_clause(user_id)

    with get_db() as conn:
        placeholders = ','.join(['?' for _ in path_list])
        cols = ', '.join(metric_columns)
        query = f"SELECT {cols} FROM photos WHERE path IN ({placeholders}) AND {vis_sql}"
        rows = conn.execute(query, path_list + vis_params).fetchall()

    result = {}
    for row in rows:
        row_dict = dict(row)
        result[row_dict['path']] = row_dict

    return result


@router.get("/api/comparison/category_weights", response_model=CategoryWeightsResponse, response_model_exclude_unset=True)
def api_comparison_category_weights(
    category: Optional[str] = Query(None),
    user: CurrentUser = Depends(require_edition),
):
    """Get weights for a category (or all categories).

    Edition-gated like the rest of the ``/api/comparison/*`` tuning surface and
    its write counterpart (``POST /api/config/update_weights``); the public
    stats page reads weights through ``/api/stats/categories/weights`` instead.
    """

    config = server_scoring_config()

    # All possible weight keys from the optimizer's scoring components
    all_weight_keys = [f'{v}_percent' for v in METRIC_NAME_MAPPING.values()]

    if category:
        # Return weights for specific category, padded with all components
        for cat in config.get_categories():
            if cat['name'] == category:
                weights = cat.get('weights', {})
                for key in all_weight_keys:
                    if key not in weights:
                        weights[key] = 0
                return {
                    'category': category,
                    'weights': weights,
                    'modifiers': cat.get('modifiers', {}),
                    'filters': cat.get('filters', {}),
                    'priority': cat.get('priority', 100),
                }
        raise HTTPException(status_code=404, detail=f'Category not found: {category}')
    else:
        # Return all categories with their weights
        categories = []
        for cat in config.get_categories():
            categories.append({
                'name': cat['name'],
                'priority': cat.get('priority', 100),
                'weights': cat.get('weights', {}),
                'modifiers': cat.get('modifiers', {}),
                'filters': cat.get('filters', {}),
            })
        return {'categories': categories}


@router.get("/api/comparison/learned_weights", response_model=LearnedWeightsResponse, response_model_exclude_unset=True)
def api_comparison_learned_weights(
    category: Optional[str] = Query(None),
    include_ties: str = Query('true'),
    use_cv: str = Query('false'),
    user: CurrentUser = Depends(require_edition),
):
    """Get suggested weights based on comparison outcomes.

    Uses Direct Preference Optimization to maximize comparison prediction accuracy.
    """
    include_ties_bool = include_ties.lower() == 'true'
    use_cv_bool = use_cv.lower() == 'true'

    unavailable = unavailable_if_external(server_config_path())
    if unavailable is not None:
        return unavailable

    from optimization import WeightOptimizer

    optimizer = WeightOptimizer(DEFAULT_DB_PATH, server_config_path())

    # Cheap pre-check before any fit: the optimizer's own guard counts the same
    # thing -- decisive votes (a tie carries no ranking evidence) of the
    # requested category -- so a category with too few is answered here.
    sql = "SELECT COUNT(*) FROM comparisons WHERE winner IN ('a', 'b')"
    params: list = []
    if category:
        sql += " AND category = ?"
        params.append(category)
    with get_db() as conn:
        row = conn.execute(sql, params).fetchone()
        count = row[0] if row else 0

    settings = get_comparison_mode_settings()
    min_comparisons = settings.get('min_comparisons_for_optimization', 30)

    if count < min_comparisons:
        return {
            'available': False,
            'message': f'Need at least {min_comparisons} decisive comparisons (have {count})',
            'comparisons': count,
            'min_required': min_comparisons,
        }

    # Use direct preference optimization
    try:
        if use_cv_bool:
            result = optimizer.optimize_weights_with_cv(
                category=category,
                min_comparisons=min_comparisons,
                include_ties=include_ties_bool,
            )
        else:
            result = optimizer.optimize_weights_direct(
                category=category,
                min_comparisons=min_comparisons,
                include_ties=include_ties_bool,
            )

        if 'error' in result:
            return {
                'available': False,
                'message': result['error'],
                'comparisons': count,
            }

        # All scoring components (for showing all in UI, even if 0)
        all_components = list(METRIC_NAME_MAPPING.keys())

        # Convert weights to percent format for UI with correct names
        current_weights = {}
        suggested_weights = {}

        # Include ALL components, defaulting to 0 if not present. The
        # optimizer keys its weights by config metric name (mapped_key), not
        # by DB column.
        for db_key in all_components:
            mapped_key = METRIC_NAME_MAPPING.get(db_key, db_key)
            current_val = result.get('old_weights', {}).get(mapped_key, 0.0)
            suggested_val = result.get('new_weights', {}).get(mapped_key, 0.0)
            current_weights[f'{mapped_key}_percent'] = round(current_val * 100)
            suggested_weights[f'{mapped_key}_percent'] = round(suggested_val * 100)

        # Count mispredicted comparisons for display
        per_comparison = result.get('per_comparison', [])
        mispredicted = [c for c in per_comparison if not c.get('predicted_correct', True)]

        response = {
            'available': True,
            'current_weights': current_weights,
            'suggested_weights': suggested_weights,
            'accuracy_before': result.get('accuracy_before', 0),
            'accuracy_after': result.get('accuracy_after', 0),
            'improvement': result.get('improvement', 0),
            'suggest_changes': result.get('suggest_changes', False),
            'comparisons_used': result.get('comparisons_used', 0),
            'ties_included': result.get('ties_included', 0),
            'mispredicted_count': len(mispredicted),
            'category': category,
            'method': result.get('method', 'direct_preference_optimization'),
        }

        # Add CV-specific metrics if available
        if use_cv_bool:
            response['cv_accuracy'] = result.get('cv_accuracy', 0)
            response['cv_std'] = result.get('cv_std', 0)
            response['fold_results'] = result.get('fold_results', [])

        return response

    except Exception:
        logger.exception("Weight optimization failed")
        return {
            'available': False,
            'message': 'Optimization error',
            'comparisons': count,
        }


@router.post("/api/comparison/preview_score")
def api_comparison_preview_score(
    body: PreviewScoreBody,
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Preview score with custom weights."""

    if not body.path:
        raise HTTPException(status_code=400, detail='Missing path parameter')

    # Get photo metrics
    user_id = user.user_id if user else None
    vis_sql, vis_params = get_visibility_clause(user_id)

    with get_db() as conn:
        row = conn.execute(f"SELECT * FROM photos WHERE path = ? AND {vis_sql}", [body.path] + vis_params).fetchone()

    if not row:
        raise HTTPException(status_code=404, detail='Photo not found')

    metrics = dict(row)
    original_score = metrics.get('aggregate', 0)
    category = metrics.get('category', 'others')

    # Create scorer with custom weights for preview
    config = server_scoring_config()

    # Calculate preview score using simplified weighted sum
    weights = config.get_weights(category)

    # Override with custom weights (convert from percent to decimal)
    for key, value in body.weights.items():
        if key.endswith('_percent'):
            base_key = key[:-8]
            weights[base_key] = value / 100
        else:
            weights[key] = value / 100

    # The scorer's own feature vector and missing-value defaults (processing.scorer.build_metric_vector),
    # weighted the way calculate_aggregate_logic does: the quality weight folded into aesthetic, the
    # licence-unavailable metrics dropped, each value clamped to 0..10. Stored metrics only; nothing is re-scored.
    from processing.scorer import (
        build_metric_vector, fold_quality_weight, weights_for_row, unavailable_for_config,
        weighted_metric_contribution,
    )
    # A previewed Q-ReAlign weight counts as it would once saved.
    weighted_qrealign = weights.get('qrealign', 0) > 0
    weights = fold_quality_weight(weights)
    unavailable = unavailable_for_config(config)
    weights = weights_for_row(weights, metrics, unavailable)
    vector = build_metric_vector(metrics, config, category, unavailable=unavailable)
    if weighted_qrealign and config.get_extended_iqa_settings(qrealign_weighted=True)['qrealign']:
        stored = metrics.get('qrealign_score')
        vector['qrealign'] = 5.0 if stored is None else float(stored)
    preview_score = 0.0
    for weight_key, value in vector.items():
        weight = weights.get(weight_key, 0)
        if isinstance(weight, (int, float)) and weight > 0:
            preview_score += weighted_metric_contribution(value, weight)

    # Add bonus if present
    bonus = weights.get('bonus', 0)
    preview_score = min(10, preview_score + bonus)

    return {
        'path': body.path,
        'category': category,
        'original_score': original_score,
        'preview_score': round(preview_score, 2),
        'delta': round(preview_score - (original_score or 0), 2),
    }


@router.post("/api/comparison/suggest_filters", response_model=SuggestFiltersResponse, response_model_exclude_unset=True)
def api_comparison_suggest_filters(
    body: SuggestFiltersBody,
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Suggest filter changes when moving a photo to another category."""

    if not body.path or not body.target_category:
        raise HTTPException(status_code=400, detail='Missing path or target_category')

    # Get photo metrics
    user_id = user.user_id if user else None
    vis_sql, vis_params = get_visibility_clause(user_id)

    with get_db() as conn:
        row = conn.execute(f"SELECT * FROM photos WHERE path = ? AND {vis_sql}", [body.path] + vis_params).fetchone()

    if not row:
        raise HTTPException(status_code=404, detail='Photo not found')

    metrics = dict(row)
    current_category = metrics.get('category', 'others')

    if current_category == body.target_category:
        return {
            'current_category': current_category,
            'target_category': body.target_category,
            'conflicts': [],
            'suggestions': [],
            'message': 'Photo is already in the target category',
        }

    config = server_scoring_config()

    mean_luminance = metrics.get('mean_luminance')

    # Build photo_data dict for filter evaluation (unknown values count as in scoring)
    photo_data = {
        'tags': metrics.get('tags', '') or '',
        'face_count': metrics.get('face_count', 0) or 0,
        'face_ratio': metrics.get('face_ratio', 0) or 0,
        'is_silhouette': metrics.get('is_silhouette', 0),
        'is_group_portrait': metrics.get('is_group_portrait', 0),
        'is_monochrome': metrics.get('is_monochrome', 0),
        'mean_luminance': 0.5 if mean_luminance is None else mean_luminance,
        'iso': metrics.get('iso'),
        'shutter_speed': metrics.get('shutter_speed'),
        'focal_length': metrics.get('focal_length'),
        'f_stop': metrics.get('f_stop'),
    }

    # Get target category config
    target_config = None
    for cat in config.get_categories():
        if cat['name'] == body.target_category:
            target_config = cat
            break

    if not target_config:
        raise HTTPException(status_code=404, detail=f'Category not found: {body.target_category}')

    # Analyze conflicts between photo values and target category filters
    target_filters = target_config.get('filters', {})
    conflicts = []
    suggestions = []

    # Numeric filter analysis
    numeric_mappings = {
        'face_ratio': ('face_ratio', 'Face ratio'),
        'face_count': ('face_count', 'Face count'),
        'iso': ('iso', 'ISO'),
        'shutter_speed': ('shutter_speed', 'Shutter speed'),
        'luminance': ('mean_luminance', 'Luminance'),
        'focal_length': ('focal_length', 'Focal length'),
        'f_stop': ('f_stop', 'F-stop'),
    }

    for filter_key, (data_key, label) in numeric_mappings.items():
        min_val = target_filters.get(f'{filter_key}_min')
        max_val = target_filters.get(f'{filter_key}_max')
        # Same coercion CategoryFilter._check_numeric applies -- shutter_speed is
        # stored as a fractional string ('1/250'), and a bare float() on it would
        # 500 instead of explaining the mismatch (the sports/long_exposure filters
        # are the only ones that key on it, so this is the one repro that matters).
        actual = _to_float(photo_data.get(data_key))

        if min_val is not None:
            if actual is None:
                conflicts.append({
                    'type': 'missing_value',
                    'filter': f'{filter_key}_min',
                    'required': min_val,
                    'actual': None,
                    'message': f'{label} is required but missing',
                })
            elif actual < min_val:
                conflicts.append({
                    'type': 'below_minimum',
                    'filter': f'{filter_key}_min',
                    'required': min_val,
                    'actual': actual,
                    'message': f'{label} ({actual:.3f}) is below minimum ({min_val})',
                })
                suggestions.append({
                    'type': 'lower_minimum',
                    'filter': f'{filter_key}_min',
                    'current': min_val,
                    'suggested': round(actual * 0.9, 4),  # 10% margin
                    'message': f'Lower {filter_key}_min from {min_val} to {round(actual * 0.9, 4)}',
                })

        if max_val is not None:
            if actual is None:
                conflicts.append({
                    'type': 'missing_value',
                    'filter': f'{filter_key}_max',
                    'required': max_val,
                    'actual': None,
                    'message': f'{label} is required but missing',
                })
            elif actual > max_val:
                conflicts.append({
                    'type': 'above_maximum',
                    'filter': f'{filter_key}_max',
                    'required': max_val,
                    'actual': actual,
                    'message': f'{label} ({actual:.3f}) is above maximum ({max_val})',
                })
                suggestions.append({
                    'type': 'raise_maximum',
                    'filter': f'{filter_key}_max',
                    'current': max_val,
                    'suggested': round(actual * 1.1, 4),  # 10% margin
                    'message': f'Raise {filter_key}_max from {max_val} to {round(actual * 1.1, 4)}',
                })

    # Boolean filter analysis
    bool_mappings = {
        'has_face': ('Has face', lambda pd: (pd.get('face_count') or 0) > 0),
        'is_monochrome': ('Monochrome', lambda pd: bool(pd.get('is_monochrome', 0))),
        'is_silhouette': ('Silhouette', lambda pd: bool(pd.get('is_silhouette', 0))),
        'is_group_portrait': ('Group portrait', lambda pd: bool(pd.get('is_group_portrait', 0))),
    }

    for filter_key, (label, getter) in bool_mappings.items():
        required = target_filters.get(filter_key)
        if required is not None:
            actual = getter(photo_data)
            if actual != required:
                conflicts.append({
                    'type': 'boolean_mismatch',
                    'filter': filter_key,
                    'required': required,
                    'actual': actual,
                    'message': f'{label} is {actual}, but category requires {required}',
                })
                suggestions.append({
                    'type': 'change_boolean',
                    'filter': filter_key,
                    'current': required,
                    'suggested': actual,
                    'message': f'Change {filter_key} from {required} to {actual}',
                })

    # Tag filter analysis
    required_tags = target_filters.get('required_tags', [])
    excluded_tags = target_filters.get('excluded_tags', [])
    match_mode = target_filters.get('tag_match_mode', 'any')

    if required_tags:
        tags_str = photo_data.get('tags') or ''
        photo_tags = [t.strip().lower() for t in tags_str.split(',') if t.strip()]
        required_lower = [t.lower() for t in required_tags]

        if match_mode == 'any':
            if not any(tag in photo_tags for tag in required_lower):
                conflicts.append({
                    'type': 'missing_tags',
                    'filter': 'required_tags',
                    'required': required_tags,
                    'actual': photo_tags,
                    'message': f'Photo needs at least one of: {", ".join(required_tags)}',
                })
                suggestions.append({
                    'type': 'remove_tag_requirement',
                    'filter': 'required_tags',
                    'message': 'Remove or modify required_tags filter',
                })
        else:  # all
            missing = [t for t in required_lower if t not in photo_tags]
            if missing:
                conflicts.append({
                    'type': 'missing_tags',
                    'filter': 'required_tags',
                    'required': required_tags,
                    'actual': photo_tags,
                    'missing': missing,
                    'message': f'Photo is missing required tags: {", ".join(missing)}',
                })

    if excluded_tags:
        tags_str = photo_data.get('tags') or ''
        photo_tags = [t.strip().lower() for t in tags_str.split(',') if t.strip()]
        excluded_lower = [t.lower() for t in excluded_tags]
        found_excluded = [t for t in excluded_lower if t in photo_tags]

        if found_excluded:
            conflicts.append({
                'type': 'excluded_tags_present',
                'filter': 'excluded_tags',
                'excluded': excluded_tags,
                'found': found_excluded,
                'message': f'Photo has excluded tags: {", ".join(found_excluded)}',
            })
            suggestions.append({
                'type': 'modify_excluded_tags',
                'filter': 'excluded_tags',
                'current': excluded_tags,
                'to_remove': found_excluded,
                'message': f'Remove from excluded_tags: {", ".join(found_excluded)}',
            })

    # Format photo values for display; a NULL column stays null
    face_ratio = metrics.get('face_ratio')
    flags = {key: None if photo_data[key] is None else bool(photo_data[key])
             for key in ('is_monochrome', 'is_silhouette', 'is_group_portrait')}
    photo_values = {
        'face_ratio': None if face_ratio is None else round(face_ratio, 4),
        'face_count': metrics.get('face_count'),
        **flags,
        'mean_luminance': None if mean_luminance is None else round(mean_luminance, 4),
        'iso': photo_data.get('iso'),
        'shutter_speed': photo_data.get('shutter_speed'),
        'focal_length': photo_data.get('focal_length'),
        'f_stop': photo_data.get('f_stop'),
        'tags': photo_data.get('tags', ''),
    }

    return {
        'current_category': current_category,
        'target_category': body.target_category,
        'target_filters': target_filters,
        'conflicts': conflicts,
        'suggestions': suggestions,
        'photo_values': photo_values,
        'no_conflicts': len(conflicts) == 0,
    }


def _recompute_category_and_aggregate(row, *, category_override=None, scoring_context=None):
    """Resolve a photo's category and aggregate together via the real scoring path.

    Delegates to ``Facet.calculate_aggregate_logic`` -- the same weighted-sum
    math ``--recompute-average`` runs (it internally resolves the category via
    ``_determine_photo_category``, honoring ``category_override`` first) --
    rather than re-deriving either value here. ``row`` must carry every
    column ``calculate_aggregate_logic`` reads (i.e. a full ``photos`` row).
    Used by both ``override_category`` and ``clear_category_override`` so a
    category change never leaves ``aggregate`` disagreeing with the category
    shown next to it.
    """
    from processing.scorer import Facet

    metrics = dict(row)
    metrics['category_override'] = category_override
    metrics['scoring_context'] = scoring_context

    scorer = Facet(db_path=DEFAULT_DB_PATH, config_path=str(_CONFIG_PATH), lightweight=True)
    new_score, category = scorer.calculate_aggregate_logic(metrics)
    return category, round(new_score, 2)


def _save_recomputed_category(conn, path, vis_sql, vis_params, old_category, new_category, aggregate):
    """Write a recomputed category and aggregate, and build the override response."""
    conn.execute(
        f"UPDATE photos SET category = ?, aggregate = ? WHERE path = ? AND {vis_sql}",
        [new_category, aggregate, path] + vis_params,
    )
    conn.commit()
    invalidate_stats_cache()
    return {
        'success': True,
        'path': path,
        'old_category': old_category,
        'new_category': new_category,
        'aggregate': aggregate,
    }


@router.post("/api/comparison/override_category", response_model=CategoryOverrideResponse, response_model_exclude_unset=True)
def api_comparison_override_category(
    body: OverrideCategoryBody,
    user: CurrentUser = Depends(require_edition),
):
    """Manually override a photo's category.

    The override is stored in ``photo_scoring_overrides`` so it survives the
    next ``--recompute-average`` (which would otherwise reassign the category
    from filters alone). ``photos.category`` AND ``aggregate`` are also
    written immediately (via ``_recompute_category_and_aggregate``) so the
    lightbox never shows the new category next to the old score.
    """
    from db.scoring_overrides import set_photo_scoring_override

    if not body.path or not body.category:
        raise HTTPException(status_code=400, detail='Missing path or category')

    config = server_scoring_config()
    valid_names = {cat['name'] for cat in config.get_categories()}
    if body.category not in valid_names:
        raise HTTPException(status_code=400, detail=f'Unknown category: {body.category}')

    # Verify photo exists and user has visibility
    user_id = user.user_id if user else None
    vis_sql, vis_params = get_visibility_clause(user_id)

    with get_db() as conn:
        row = conn.execute(f"SELECT * FROM photos WHERE path = ? AND {vis_sql}", [body.path] + vis_params).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail='Photo not found')

        old_category = row['category']

        set_photo_scoring_override(
            conn, body.path,
            category_override=body.category,
            source='manual',
            created_by=user_id,
        )

        new_category, aggregate = _recompute_category_and_aggregate(row, category_override=body.category)

        return _save_recomputed_category(conn, body.path, vis_sql, vis_params,
                                         old_category, new_category, aggregate)


@router.post("/api/comparison/clear_category_override", response_model=CategoryOverrideResponse, response_model_exclude_unset=True)
def api_comparison_clear_category_override(
    body: ClearCategoryOverrideBody,
    user: CurrentUser = Depends(require_edition),
):
    """Remove a photo's manual category override and recompute its category.

    Mirrors ``override_category``: ``photos.category`` AND ``aggregate`` are
    rewritten immediately (via ``_recompute_category_and_aggregate``) rather
    than just the category, so clearing an override never leaves the score
    disagreeing with the category shown next to it. Honors any remaining
    per-photo ``scoring_context`` override independently of the cleared
    ``category_override``.
    """
    from db.scoring_overrides import clear_photo_scoring_override, get_photo_scoring_overrides

    if not body.path:
        raise HTTPException(status_code=400, detail='Missing path')

    user_id = user.user_id if user else None
    vis_sql, vis_params = get_visibility_clause(user_id)

    with get_db() as conn:
        row = conn.execute(f"SELECT * FROM photos WHERE path = ? AND {vis_sql}", [body.path] + vis_params).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail='Photo not found')
        old_category = row['category']

        clear_photo_scoring_override(conn, body.path, field='category_override')

        remaining = get_photo_scoring_overrides(conn, paths=[body.path])
        scoring_context = remaining.get(body.path, {}).get('scoring_context')

        new_category, aggregate = _recompute_category_and_aggregate(row, scoring_context=scoring_context)

        return _save_recomputed_category(conn, body.path, vis_sql, vis_params,
                                         old_category, new_category, aggregate)


@router.get("/api/comparison/history")
def api_comparison_history(
    limit: int = Query(50),
    offset: int = Query(0),
    category: Optional[str] = Query(None),
    winner: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    user: CurrentUser = Depends(require_edition),
):
    """Get paginated comparison history with filters."""
    from comparison import ComparisonManager

    manager = ComparisonManager(DEFAULT_DB_PATH)

    try:
        result = manager.get_comparison_history_filtered(
            limit=limit,
            offset=offset,
            category=category,
            winner=winner,
            start_date=start_date,
            end_date=end_date,
        )
        return result
    except Exception:
        logger.exception("Failed to fetch comparison history")
        raise HTTPException(status_code=500, detail='Internal server error')


@router.post("/api/comparison/edit")
def api_comparison_edit(
    body: ComparisonEditBody,
    user: CurrentUser = Depends(require_edition),
):
    """Edit a past comparison."""
    from comparison import ComparisonManager

    if not body.id or not body.winner:
        raise HTTPException(status_code=400, detail='Missing id or winner')

    manager = ComparisonManager(DEFAULT_DB_PATH)

    try:
        success = manager.edit_comparison(body.id, body.winner)
        if success:
            return {'success': True}
        else:
            raise HTTPException(status_code=404, detail='Comparison not found')
    except ValueError:
        raise HTTPException(status_code=400, detail='Invalid value')
    except HTTPException:
        raise
    except Exception:
        logger.exception("Failed to edit comparison")
        raise HTTPException(status_code=500, detail='Internal server error')


@router.post("/api/comparison/delete")
def api_comparison_delete(
    body: ComparisonDeleteBody,
    user: CurrentUser = Depends(require_edition),
):
    """Delete a comparison."""
    from comparison import ComparisonManager

    if not body.id:
        raise HTTPException(status_code=400, detail='Missing id')

    manager = ComparisonManager(DEFAULT_DB_PATH)

    try:
        success = manager.delete_comparison(body.id)
        if success:
            return {'success': True}
        else:
            raise HTTPException(status_code=404, detail='Comparison not found')
    except HTTPException:
        raise
    except Exception:
        logger.exception("Failed to delete comparison")
        raise HTTPException(status_code=500, detail='Internal server error')


@router.get("/api/comparison/coverage")
def api_comparison_coverage(
    category: Optional[str] = Query(None),
    user: CurrentUser = Depends(require_edition),
):
    """Get comparison coverage statistics."""
    from comparison import ComparisonManager

    manager = ComparisonManager(DEFAULT_DB_PATH)

    try:
        result = manager.get_comparison_coverage(category=category)
        return result
    except Exception:
        logger.exception("Failed to fetch comparison coverage")
        raise HTTPException(status_code=500, detail='Internal server error')


@router.get("/api/comparison/confidence")
def api_comparison_confidence(
    category: Optional[str] = Query(None),
    n_bootstrap: int = Query(100),
    user: CurrentUser = Depends(require_edition),
):
    """Get bootstrap confidence intervals for weights."""
    unavailable = unavailable_if_external(server_config_path())
    if unavailable is not None:
        return unavailable

    from optimization import WeightOptimizer

    optimizer = WeightOptimizer(DEFAULT_DB_PATH, server_config_path())

    try:
        result = optimizer.compute_weight_confidence(
            category=category,
            n_bootstrap=n_bootstrap,
        )

        if 'error' in result:
            return {
                'available': False,
                'message': result['error'],
            }

        # Convert to UI format
        weights_ui = {}
        lower_ui = {}
        upper_ui = {}
        ci_ui = {}

        for mapped_key in METRIC_NAME_MAPPING.values():
            ui_key = f'{mapped_key}_percent'
            weights_ui[ui_key] = round(result['weights'].get(mapped_key, 0) * 100)
            lower_ui[ui_key] = round(result['lower_bounds'].get(mapped_key, 0) * 100)
            upper_ui[ui_key] = round(result['upper_bounds'].get(mapped_key, 0) * 100)
            ci_ui[ui_key] = round(result['confidence_intervals'].get(mapped_key, 0) * 100)

        return {
            'available': True,
            'weights': weights_ui,
            'lower_bounds': lower_ui,
            'upper_bounds': upper_ui,
            'confidence_intervals': ci_ui,
            'stable_components': result.get('stable_components', []),
            'n_bootstrap': result.get('n_bootstrap', 0),
            'comparisons_used': result.get('comparisons_used', 0),
        }
    except Exception:
        logger.exception("Failed to compute weight confidence")
        raise HTTPException(status_code=500, detail='Internal server error')


@router.get("/api/config/weight_snapshots", response_model=WeightSnapshotsResponse, response_model_exclude_unset=True)
def api_weight_snapshots(
    category: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: CurrentUser = Depends(require_edition),
):
    """List weight configuration snapshots (paginated for infinite scroll).

    Edition-gated to match its write counterparts (save/restore/delete snapshot),
    so the tuning history is not disclosed to anonymous callers.
    """
    try:
        with get_db() as conn:
            where = "WHERE category = ?" if category else ""
            params = ([category] if category else []) + [limit + 1, offset]
            cursor = conn.execute(
                f"SELECT * FROM weight_config_snapshots {where} "
                "ORDER BY timestamp DESC LIMIT ? OFFSET ?",
                params,
            )

            snapshots = []
            for row in cursor:
                snapshot = dict(row)
                # Parse weights JSON
                if snapshot.get('weights'):
                    try:
                        snapshot['weights'] = json.loads(snapshot['weights'])
                    except (json.JSONDecodeError, TypeError):
                        snapshot['weights'] = {}
                snapshots.append(snapshot)

            # Fetched limit+1 to detect whether another page exists.
            has_more = len(snapshots) > limit
            return {'snapshots': snapshots[:limit], 'has_more': has_more}
    except Exception:
        logger.exception("Failed to list weight snapshots")
        raise HTTPException(status_code=500, detail='Internal server error')


@router.post("/api/config/save_snapshot")
def api_save_weight_snapshot(
    body: SaveSnapshotBody,
    user: CurrentUser = Depends(require_edition),
):
    """Save current weights as a snapshot."""

    try:
        # Get current weights
        config = server_scoring_config()
        weights = config.get_weights(body.category)
        # get_weights merges the category's modifiers in, so the bonus is the
        # category's current one. A categories[] entry with no modifiers.bonus
        # stores 0 (the scorer reads it as 0, as the optimizer and viewer-edit
        # snapshots do); a category that is not in categories[] has none (NULL)
        bonus = weights.get('bonus')
        if isinstance(bonus, (int, float)):
            category_bonus = float(bonus)
        elif any(c.get('name') == body.category for c in config.config.get('categories', [])):
            category_bonus = 0.0
        else:
            category_bonus = None

        with get_db() as conn:
            snapshot_id = record_weight_snapshot(
                body.category, weights,
                created_by=body.created_by,
                description=body.description,
                accuracy_before=body.accuracy_before,
                accuracy_after=body.accuracy_after,
                comparisons_used=body.comparisons_used,
                category_bonus=category_bonus,
                db=conn,
            )
            conn.commit()

        return {'success': True, 'snapshot_id': snapshot_id}
    except Exception:
        logger.exception("Failed to save weight snapshot")
        raise HTTPException(status_code=500, detail='Internal server error')


@router.post("/api/config/restore_weights", response_model=RestoreWeightsResponse, response_model_exclude_unset=True)
def api_restore_weights(
    body: RestoreWeightsBody,
    user: CurrentUser = Depends(require_edition),
):
    """Restore weights from a snapshot."""
    if not body.snapshot_id:
        raise HTTPException(status_code=400, detail='Missing snapshot_id')

    try:
        # Get snapshot
        with get_db() as conn:
            row = conn.execute("""
                SELECT * FROM weight_config_snapshots WHERE id = ?
            """, (body.snapshot_id,)).fetchone()

        if not row:
            raise HTTPException(status_code=404, detail='Snapshot not found')

        snapshot = dict(row)
        try:
            weights = json.loads(snapshot['weights'])
        except (json.JSONDecodeError, TypeError):
            raise HTTPException(status_code=500, detail='Corrupted snapshot data')
        category = snapshot['category']

        # Snapshot the current weights (and bonus) before overwriting, so a restore
        # can be undone. A snapshot that recorded the category's bonus gives it back
        # in the same locked write as the weights; one that did not (NULL: written
        # before the column, or by calibrate.py) leaves the current bonus alone.
        update_category_weights(
            str(_CONFIG_PATH), category, 'auto:pre_restore', get_db,
            not_found_detail=f'Category "{category}" not found in config',
            weights=weights,
            replace_weights=True,
            bonus=snapshot.get('category_bonus'),
        )

        reload_config()
        invalidate_stats_cache()

        return {
            'success': True,
            'restored_weights': weights,
            'category': category,
        }
    except HTTPException:
        raise
    except Exception:
        logger.exception("Failed to restore weights from snapshot")
        raise HTTPException(status_code=500, detail='Internal server error')


@router.delete("/api/config/weight_snapshots/{snapshot_id}")
def api_delete_weight_snapshot(
    snapshot_id: int,
    user: CurrentUser = Depends(require_edition),
):
    """Delete a saved weight configuration snapshot."""
    try:
        with get_db() as conn:
            deleted = delete_weight_snapshot(snapshot_id, db=conn)
            conn.commit()
    except Exception:
        logger.exception("Failed to delete weight snapshot")
        raise HTTPException(status_code=500, detail='Internal server error')

    if not deleted:
        raise HTTPException(status_code=404, detail='Snapshot not found')

    return {'success': True}


@router.get("/api/config/panorama_detection", response_model=PanoramaDetectionSettingsResponse, response_model_exclude_unset=True)
def api_get_panorama_detection():
    """The panorama detector's effective settings, config over module defaults.

    Open, like ``GET /api/config/scoring_contexts``: it describes how the
    library was labelled, which the gallery already shows. Writing is
    edition-gated.
    """
    from utils.panorama import DEFAULTS

    settings = dict(DEFAULTS)
    settings.update(server_scoring_config().get_panorama_detection_settings())
    return {'settings': settings, 'defaults': dict(DEFAULTS)}


#: Every threshold is required: the PUT replaces the whole block. Defaulting any
#: of them would make a partial body silently destructive -- a form that failed
#: to send one field would reset it, and for a detector that changes what the
#: library contains on the next run.
#:
#: Built from ``utils.panorama.DEFAULTS`` rather than restated field by field.
#: The names and types were previously written out here, in the bounds table and
#: in the client's interface, with nothing keeping the three in step -- and they
#: had already drifted: the client was one key short, so any body built from its
#: type rather than echoed back from the GET would 422.
if TYPE_CHECKING:
    class PanoramaDetectionBody(BaseModel):
        pass
else:
    PanoramaDetectionBody = create_model(
        'PanoramaDetectionBody',
        __config__=ConfigDict(extra='forbid'),
        **{key: (type(value), ...) for key, value in PANORAMA_DEFAULTS.items()},
    )


@router.put("/api/config/panorama_detection", response_model=PanoramaDetectionUpdateResponse, response_model_exclude_unset=True)
def api_update_panorama_detection(
    body: PanoramaDetectionBody,
    user: CurrentUser = Depends(require_edition),
):
    """Rewrite the panorama detector's thresholds.

    Every key is required and replaces the stored value wholesale — a partial
    body is a 422 and an out-of-range value a 400 naming the key — because a
    form that silently dropped a field would otherwise change what the library
    contains on the next detection run.

    Writing settings does not relabel anything: detection is a batch pass, so
    the caller must follow this with ``POST /api/scan/detect_panoramas`` for the
    change to reach the gallery or the culling feed.
    """
    from api.config_writes import update_panorama_detection

    try:
        backup_path = update_panorama_detection(str(_CONFIG_PATH), body.model_dump())
        reload_config()

        return {
            'success': True,
            'message': 'Panorama detection settings updated; re-run detection to apply them',
            'backup': backup_path,
            'requires_redetection': True,
        }
    except HTTPException:
        raise
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail='Config file not found')
    except json.JSONDecodeError:
        raise HTTPException(status_code=500, detail='Invalid JSON in config')
    except Exception:
        logger.exception("Failed to update panorama detection settings")
        raise HTTPException(status_code=500, detail='Failed to update settings')
