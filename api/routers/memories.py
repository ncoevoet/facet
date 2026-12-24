"""
Memories router — "On This Day" feature showing photos from previous years.

Queries photos taken on the same month-day in prior years, grouped by year,
returning the top photos by aggregate score for each year.
"""

import logging
import sqlite3
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from api.auth import CurrentUser, get_optional_user
from api.database import get_async_db
from api.db_helpers import (
    build_photo_select_columns, sanitize_float_values,
    get_on_disk_visibility_clause, get_photos_from_clause,
    split_photo_tags, attach_person_data_async, format_date,
)
from api.models.albums import MemoriesCheckResponse, MemoriesResponse
from db.camera_dates import attach_capture_times_async

logger = logging.getLogger(__name__)

router = APIRouter(tags=["memories"])

# Scans store EXIF dates (YYYY:MM:DD HH:MM:SS). On each cold app open,
# compare the fixed-width fields directly instead of converting every date
# to ISO and parsing it with strftime. The guard requires an EXIF date prefix;
# legacy dash-separated dates do not match.
_MONTH_DAY = "SUBSTR(date_taken, 6, 5)"
_YEAR = "SUBSTR(date_taken, 1, 4)"
_WELL_FORMED_DATE = "date_taken GLOB '[0-9][0-9][0-9][0-9]:[0-9][0-9]:[0-9][0-9]*'"


def _get_top_per_year():
    from api.config import VIEWER_CONFIG
    return VIEWER_CONFIG.get('memories', {}).get('top_per_year', 5)


@router.get(
    "/api/memories/check",
    response_model=MemoriesCheckResponse,
    response_model_exclude_unset=True,
)
async def check_memories(
    user: Optional[CurrentUser] = Depends(get_optional_user),
    date_str: Optional[str] = Query(None, alias="date"),
):
    """Lightweight check: are there any memories for this calendar date?

    Returns {"has_memories": true/false} without loading photo data.
    """
    if date_str:
        try:
            target = date.fromisoformat(date_str)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date format, expected YYYY-MM-DD")
    else:
        target = date.today()

    # EXIF separators: date_taken keeps ':' between the date fields, and the
    # SUBSTR comparison below reads them straight out of the stored string.
    month_day = target.strftime("%m:%d")
    target_year = target.strftime("%Y")

    try:
        async with get_async_db() as conn:
            user_id = user.user_id if user else None
            vis_sql, vis_params = get_on_disk_visibility_clause(user_id)
            from_clause, from_params = get_photos_from_clause(user_id)

            query = f"""
                SELECT 1 FROM {from_clause}
                WHERE {_WELL_FORMED_DATE}
                  AND {_MONTH_DAY} = ?
                  AND {_YEAR} < ?
                  AND {vis_sql}
                LIMIT 1
            """
            params = from_params + [month_day, target_year] + vis_params
            cur = await conn.execute(query, params)
            row = await cur.fetchone()
            await cur.close()
            return {'has_memories': row is not None}

    # A database error is not folded into has_memories=false: a busy/damaged
    # database answers a server error like get_memories does on the same error.
    # The client keeps the Memories surface hidden on a failed check without a
    # toast. The global handler logs the fault -- logging it here as well wrote
    # every database error twice.
    except HTTPException:
        raise


@router.get(
    "/api/memories",
    response_model=MemoriesResponse,
    response_model_exclude_unset=True,
)
async def get_memories(
    user: Optional[CurrentUser] = Depends(get_optional_user),
    date_str: Optional[str] = Query(None, alias="date"),
):
    """Return top photos from the same day in previous years (async).

    Groups by year, returns up to TOP_PER_YEAR photos per year sorted by
    aggregate score descending.  Uses ROW_NUMBER() to limit rows at the
    database level instead of fetching all and trimming in Python.
    """
    # Parse target date
    if date_str:
        try:
            target = date.fromisoformat(date_str)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date format, expected YYYY-MM-DD")
    else:
        target = date.today()

    # EXIF separators: date_taken keeps ':' between the date fields, and the
    # SUBSTR comparison below reads them straight out of the stored string.
    month_day = target.strftime("%m:%d")
    target_year = target.strftime("%Y")

    try:
        async with get_async_db() as conn:
            user_id = user.user_id if user else None
            vis_sql, vis_params = get_on_disk_visibility_clause(user_id)

            select_cols = build_photo_select_columns(conn=None, user_id=user_id)

            from_clause, from_params = get_photos_from_clause(user_id)

            top_per_year = _get_top_per_year()

            # Use ROW_NUMBER() to keep only top N per year at the DB level,
            # plus a total count per year via a window COUNT.
            # Safety cap: 50 years * top_per_year photos.
            safety_limit = 50 * top_per_year

            inner_cols = ', '.join(select_cols)
            query = f"""
                SELECT * FROM (
                    SELECT {inner_cols},
                        {_YEAR} AS _year,
                        ROW_NUMBER() OVER (
                            PARTITION BY {_YEAR}
                            ORDER BY aggregate DESC, path ASC
                        ) AS _rn,
                        COUNT(*) OVER (
                            PARTITION BY {_YEAR}
                        ) AS _year_total
                    FROM {from_clause}
                    WHERE {_WELL_FORMED_DATE}
                      AND {_MONTH_DAY} = ?
                      AND {_YEAR} < ?
                      AND {vis_sql}
                ) WHERE _rn <= ?
                ORDER BY _year DESC, aggregate DESC
                LIMIT ?
            """
            params = from_params + [month_day, target_year] + vis_params + [top_per_year, safety_limit]
            cur = await conn.execute(query, params)
            rows = await cur.fetchall()
            await cur.close()

            # Group by year
            from api.config import VIEWER_CONFIG
            tags_limit = VIEWER_CONFIG.get('display', {}).get('tags_per_photo', 10)
            all_photos = split_photo_tags(rows, tags_limit)
            await attach_capture_times_async(conn, all_photos)

            for photo in all_photos:
                photo['date_formatted'] = format_date(photo.get('date_taken'))

            await attach_person_data_async(all_photos, conn)

            # Build year groups from the pre-limited results
            year_groups: dict[str, dict] = {}
            for photo in all_photos:
                year = photo.pop('_year', None)
                photo.pop('_rn', None)
                year_total = photo.pop('_year_total', 0)
                if not year:
                    continue
                if year not in year_groups:
                    year_groups[year] = {'photos': [], 'total_count': year_total}
                year_groups[year]['photos'].append(photo)

            years = []
            for year in sorted(year_groups.keys(), key=int, reverse=True):
                group = year_groups[year]
                sanitize_float_values(group['photos'])
                years.append({
                    'year': year,
                    'photos': group['photos'],
                    'total_count': group['total_count'],
                })

            return {
                'years': years,
                'has_memories': len(years) > 0,
                'date': target.isoformat(),
            }

    except HTTPException:
        raise
    except sqlite3.Error:
        logger.exception("Failed to fetch memories")
        raise HTTPException(status_code=500, detail="Internal server error")
