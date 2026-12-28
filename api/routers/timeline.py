"""
Timeline router — date-grouped photo browsing and calendar heatmap.

"""

import logging
from datetime import date
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query

from db.preview_versions import attach_preview_versions_async
from db.camera_dates import attach_capture_times_async
from api.auth import CurrentUser, get_optional_user
from api.config import VIEWER_CONFIG
from api.database import get_async_db
from api.db_helpers import (
    CAPTURE_DATE_MISSING_SQL, FolderPrefix, folder_scope,
    build_date_range_clauses,
    build_photo_select_columns, sanitize_float_values,
    split_photo_tags, attach_person_data_async,
    get_on_disk_visibility_clause,
    format_date, hide_toggle_params, hide_clauses_from_toggles,
)
from api.logical_collection import read_source_async
from api.models.discovery import (
    TimelineDatesResponse, TimelineMonthsResponse, TimelineYearsResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["timeline"])

# Each year on a page adds two OR terms; SQLite refuses an expression nested deeper than 1000.
_MAX_CAPTURE_YEARS = 100


def _capture_range_clause(group_keys, granularity):
    """Index bounds on ``date_taken`` that hold every photo of the page's groups.

    Only a superset: the caller still matches the exact group. It lets SQLite read a few months
    from the ``date_taken`` index instead of computing the group of every photo in the library.
    Returns ``(sql, params)``, or ``("", [])`` when a key is no calendar date Python can represent.
    """
    try:
        if granularity == 'week':
            days = [date.fromisocalendar(int(key[:4]), int(key[6:]), weekday)
                    for key in group_keys for weekday in range(1, 8)]
        elif granularity == 'month':
            # The month is taken from the stored text, so no other month can hold its photos.
            days = [date.fromisoformat(f"{key}-28") for key in group_keys]
        else:
            days = [date.fromisoformat(key) for key in group_keys]
    except (TypeError, ValueError, OverflowError):
        return "", []
    years: dict[int, tuple[int, int]] = {}
    for day in days:
        # SQLite's DATE() rolls 30 February into March, so the first three days of a month can
        # hold photos stored under the previous one. December has 31 days: no year is crossed.
        first = day.month - 1 if day.day <= 3 and day.month > 1 else day.month
        low, high = years.get(day.year, (first, day.month))
        years[day.year] = (min(low, first), max(high, day.month))
    if len(years) > _MAX_CAPTURE_YEARS:
        return "", []
    params = []
    for year, (low, high) in years.items():
        for separator in "-:":
            # '~' sorts after both separators, so the upper bound takes in the whole last month.
            params += [f"{year:04d}{separator}{low:02d}", f"{year:04d}{separator}{high:02d}~"]
    return "(" + " OR ".join(["(date_taken >= ? AND date_taken < ?)"] * (len(params) // 2)) + ")", params


def _get_photos_per_group():
    """Read timeline.photos_per_group from scoring_config.json."""
    try:
        from api.config import _FULL_CONFIG
        return _FULL_CONFIG.get('timeline', {}).get('photos_per_group', 30)
    except (KeyError, TypeError, ValueError):
        return 30


def _build_grouped_summaries_query(from_clause, where_clauses, group_expr, order='ASC'):
    """Build the parameterized SQL for grouped (year/month/date) summaries.

    Returns the query string only; callers bind ``sql_params`` separately.
    Shared by both the sync and async helpers so the SQL stays in one place.
    """
    where_str = " WHERE " + " AND ".join(where_clauses)
    return (
        f"SELECT group_key, cnt, path as hero_photo_path FROM ("
        f"  SELECT "
        f"    {group_expr} as group_key, "
        f"    COUNT(*) OVER (PARTITION BY {group_expr}) as cnt, "
        f"    path, "
        f"    ROW_NUMBER() OVER ("
        f"      PARTITION BY {group_expr} "
        f"      ORDER BY COALESCE(aggregate, 0) DESC"
        f"    ) as rn "
        f"  FROM {from_clause}{where_str}"
        f") WHERE rn = 1 "
        f"ORDER BY group_key {order}"
    )


async def _fetch_grouped_summaries_async(conn, from_clause, where_clauses, sql_params, group_expr, order='ASC'):
    """Return (group_key, count, hero_photo_path) rows in one query (no N+1)."""
    query = _build_grouped_summaries_query(from_clause, where_clauses, group_expr, order)
    cursor = await conn.execute(query, sql_params)
    rows = await cursor.fetchall()
    await cursor.close()
    summaries = [dict(row) for row in rows]
    await attach_preview_versions_async(conn, summaries, 'hero_photo_path')
    return summaries



@router.get("/api/timeline")
async def api_timeline(
    cursor: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=500),
    direction: str = Query("older"),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    path_prefix: FolderPrefix = None,
    hide_toggles: dict = Depends(hide_toggle_params),
    photos_per_group: Optional[int] = Query(None, ge=1, le=100),
    sort_by: str = Query('aggregate'),
    granularity: str = Query('day'),
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Return photos grouped by date for timeline view (async).

    Uses cursor-based pagination on DATE(date_taken). Migrated to aiosqlite —
    relies on build_photo_select_columns()'s startup-warmed PRAGMA cache so
    no sync DB call leaks into the event loop on the hot path.
    """
    # Validate sort_by to prevent injection
    if sort_by not in ('aggregate', 'date_taken', 'filename'):
        sort_by = 'aggregate'
    if granularity not in ('day', 'week', 'month'):
        granularity = 'day'

    # Cap total photo materialisation to prevent unbounded responses (a request
    # with limit=500 & photos_per_group=100 would otherwise return 50k photos
    # with full PHOTO_*_COLS and trigger an N+1 person attach pass).
    _TIMELINE_PHOTO_BUDGET = 2000
    if photos_per_group:
        max_limit = max(1, _TIMELINE_PHOTO_BUDGET // photos_per_group)
        if limit > max_limit:
            limit = max_limit

    capture_day = "DATE(REPLACE(SUBSTR(date_taken,1,10),':','-'))"
    # Grouping keys and calendar bounds have different jobs. The Thursday of
    # an ISO week determines both its ISO year and its week number, including
    # dates near New Year. Avoid newer SQLite-only %G/%V specifiers.
    if granularity == 'week':
        thursday = f"DATE({capture_day}, '-3 days', 'weekday 4')"
        date_expr = (f"STRFTIME('%Y', {thursday}) || '-W' || "
                     f"PRINTF('%02d', (CAST(STRFTIME('%j', {thursday}) AS INTEGER) - 1) / 7 + 1)")
    elif granularity == 'month':
        date_expr = "SUBSTR(REPLACE(SUBSTR(date_taken,1,10),':','-'),1,7)"
    else:
        date_expr = capture_day

    user_id = user.user_id if user else None
    try:
        async with get_async_db() as conn:
            # Counts, rendered membership and preview revisions share a read snapshot.
            await conn.execute("BEGIN")
            from_clause, from_params, logical = await read_source_async(conn, user_id)
            vis_sql, vis_params = get_on_disk_visibility_clause(user_id)

            where_clauses = [vis_sql, f"NOT {CAPTURE_DATE_MISSING_SQL}", f"{capture_day} IS NOT NULL"]
            sql_params = list(from_params) + list(vis_params)

            where_clauses.extend(hide_clauses_from_toggles(hide_toggles))

            date_clauses, date_params = build_date_range_clauses(date_from, date_to)
            where_clauses.extend(date_clauses)
            sql_params.extend(date_params)

            folder_sql, folder_params = folder_scope(path_prefix)
            if folder_sql:
                where_clauses.append(folder_sql)
                sql_params.extend(folder_params)

            if cursor:
                if direction == "newer":
                    where_clauses.append(f"{date_expr} > ?")
                else:
                    where_clauses.append(f"{date_expr} < ?")
                sql_params.append(cursor)

            where_str = " WHERE " + " AND ".join(where_clauses)

            date_order = "ASC" if direction == "newer" else "DESC"

            # Fetch distinct date groups with counts
            date_query = (
                f"SELECT {date_expr} as photo_date, COUNT(*) as cnt "
                f"FROM {from_clause}{where_str} "
                f"GROUP BY photo_date "
                f"ORDER BY photo_date {date_order} "
                f"LIMIT ?"
            )
            # Fetch one extra to detect has_more
            date_cur = await conn.execute(date_query, sql_params + [limit + 1])
            date_rows = await date_cur.fetchall()
            await date_cur.close()

            has_more = len(date_rows) > limit
            date_rows = date_rows[:limit]

            # build_photo_select_columns reads the startup-warmed
            # _existing_columns_cache; pass conn=None so a cache miss opens a
            # sync sqlite3 connection instead of passing an aiosqlite Connection.
            select_cols = build_photo_select_columns(conn=None, user_id=user_id, logical=logical)

            tags_limit = VIEWER_CONFIG['display']['tags_per_photo']
            groups = []
            next_cursor = None

            if date_rows:
                # Collect date list and counts
                date_list = [row['photo_date'] for row in date_rows]
                date_counts = {row['photo_date']: row['cnt'] for row in date_rows}

                # Single query: fetch top photos for ALL dates using ROW_NUMBER()
                ppg = photos_per_group if photos_per_group is not None else _get_photos_per_group()
                placeholders = ','.join('?' * len(date_list))

                # Sort order within each group
                if sort_by == 'date_taken':
                    # Compare camera-local fields, not EXIF ':' vs ISO '-'/'T'
                    # punctuation, and do not shift them through a timezone.
                    inner_order = (
                        "REPLACE(SUBSTR(date_taken,1,10),':','-') || ' ' || "
                        f"SUBSTR(date_taken,12) {date_order}, path ASC"
                    )
                elif sort_by == 'filename':
                    inner_order = "filename ASC, path ASC"
                else:
                    inner_order = "aggregate DESC, path ASC"

                # Group counts and rendered previews must use the identical
                # captured scope, including partial-week/month date bounds.
                batch_where = list(where_clauses)
                batch_params = list(sql_params)
                batch_where.append(f"{date_expr} IN ({placeholders})")
                batch_params.extend(date_list)
                range_clause, range_params = _capture_range_clause(date_list, granularity)
                if range_clause:
                    batch_where.append(range_clause)
                    batch_params.extend(range_params)

                batch_where_str = " WHERE " + " AND ".join(batch_where)

                photo_query = (
                    f"SELECT * FROM ("
                    f"  SELECT {', '.join(select_cols)}, "
                    f"    {date_expr} AS _photo_date, "
                    f"    ROW_NUMBER() OVER ("
                    f"      PARTITION BY {date_expr} "
                    f"      ORDER BY {inner_order}"
                    f"    ) AS _rn "
                    f"  FROM {from_clause}{batch_where_str}"
                    f") WHERE _rn <= ? ORDER BY _photo_date {date_order}, _rn ASC"
                )
                batch_params.append(ppg)

                photo_cur = await conn.execute(photo_query, batch_params)
                rows = await photo_cur.fetchall()
                await photo_cur.close()
                all_photos = split_photo_tags(rows, tags_limit)
                await attach_capture_times_async(conn, all_photos)

                for photo in all_photos:
                    photo['date_formatted'] = format_date(photo.get('date_taken'))

                if logical:
                    from api.logical_reviews import attach_async
                    await attach_async(conn, all_photos, user_id)
                await attach_person_data_async(all_photos, conn)
                sanitize_float_values(all_photos)

                # Group photos by date, preserving the paginated date order
                photos_by_date: dict[str, list] = {d: [] for d in date_list}
                for photo in all_photos:
                    pd = photo.pop('_photo_date', None)
                    photo.pop('_rn', None)
                    if pd in photos_by_date:
                        photos_by_date[pd].append(photo)

                for photo_date in date_list:
                    groups.append({
                        'date': photo_date,
                        'count': date_counts[photo_date],
                        'photos': photos_by_date[photo_date],
                    })

                next_cursor = date_list[-1]

    except HTTPException:
        raise
    except Exception:
        logger.exception("Failed to fetch timeline")
        raise HTTPException(status_code=503, detail="Timeline is temporarily unavailable") from None

    return {
        'groups': groups,
        'next_cursor': next_cursor if has_more else None,
        'has_more': has_more,
    }


@router.get("/api/timeline/dates", response_model=TimelineDatesResponse, response_model_exclude_unset=True)
async def api_timeline_dates(
    year: int = Query(..., ge=1900, le=2100),
    month: Optional[int] = Query(None, ge=1, le=12),
    hide_toggles: dict = Depends(hide_toggle_params),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    path_prefix: FolderPrefix = None,
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Return date counts for a calendar heatmap.

    Returns dates with photo counts for the given year (and optionally month).
    Migrated to async (aiosqlite).
    """
    user_id = user.user_id if user else None
    try:
        async with get_async_db() as conn:
            await conn.execute("BEGIN")
            from_clause, from_params, logical = await read_source_async(conn, user_id)
            vis_sql, vis_params = get_on_disk_visibility_clause(user_id)

            where_clauses = [vis_sql, f"NOT {CAPTURE_DATE_MISSING_SQL}"]
            sql_params = list(from_params) + list(vis_params)

            where_clauses.extend(hide_clauses_from_toggles(hide_toggles))

            date_clauses, date_params = build_date_range_clauses(date_from, date_to)
            where_clauses.extend(date_clauses)
            sql_params.extend(date_params)

            folder_sql, folder_params = folder_scope(path_prefix)
            if folder_sql:
                where_clauses.append(folder_sql)
                sql_params.extend(folder_params)

            # Stored capture dates can use either EXIF colons or ISO hyphens.
            year_prefix = str(year)
            if month is not None:
                date_prefix = f"{year}-{month:02d}"
                where_clauses.append("REPLACE(SUBSTR(date_taken,1,7),':','-') = ?")
                sql_params.append(date_prefix)
            else:
                where_clauses.append("SUBSTR(date_taken,1,4) = ?")
                sql_params.append(year_prefix)

            date_expr = "DATE(REPLACE(SUBSTR(date_taken,1,10),':','-'))"
            rows = await _fetch_grouped_summaries_async(
                conn, from_clause, where_clauses, sql_params, date_expr, 'ASC',
            )

            dates = [
                {'date': row['group_key'], 'count': row['cnt'], 'hero_photo_path': row['hero_photo_path'], 'preview_revision': row.get('preview_revision')}
                for row in rows
            ]

    except HTTPException:
        raise
    except Exception:
        logger.exception("Failed to fetch timeline dates")
        raise HTTPException(status_code=503, detail="Timeline dates are temporarily unavailable") from None

    return {'dates': dates}


@router.get("/api/timeline/years", response_model=TimelineYearsResponse, response_model_exclude_unset=True)
async def api_timeline_years(
    hide_toggles: dict = Depends(hide_toggle_params),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    path_prefix: FolderPrefix = None,
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Return year summaries with photo counts and hero thumbnails.

    Migrated to async (aiosqlite) — single-query endpoint, ideal first
    candidate. Sync behavior preserved: same WHERE-clause builders, same
    response shape.
    """
    user_id = user.user_id if user else None
    try:
        async with get_async_db() as conn:
            await conn.execute("BEGIN")
            from_clause, from_params, logical = await read_source_async(conn, user_id)
            vis_sql, vis_params = get_on_disk_visibility_clause(user_id)

            where_clauses = [vis_sql, f"NOT {CAPTURE_DATE_MISSING_SQL}"]
            sql_params = list(from_params) + list(vis_params)

            where_clauses.extend(hide_clauses_from_toggles(hide_toggles))

            date_clauses, date_params = build_date_range_clauses(date_from, date_to)
            where_clauses.extend(date_clauses)
            sql_params.extend(date_params)

            folder_sql, folder_params = folder_scope(path_prefix)
            if folder_sql:
                where_clauses.append(folder_sql)
                sql_params.extend(folder_params)

            year_expr = "SUBSTR(REPLACE(SUBSTR(date_taken,1,10),':','-'),1,4)"
            rows = await _fetch_grouped_summaries_async(
                conn, from_clause, where_clauses, sql_params, year_expr, 'DESC',
            )

            years = [
                {'year': row['group_key'], 'count': row['cnt'], 'hero_photo_path': row['hero_photo_path'], 'preview_revision': row.get('preview_revision')}
                for row in rows
            ]

    except HTTPException:
        raise
    except Exception:
        logger.exception("Failed to fetch timeline years")
        raise HTTPException(status_code=503, detail="Timeline years are temporarily unavailable") from None

    return {'years': years}


@router.get("/api/timeline/months", response_model=TimelineMonthsResponse, response_model_exclude_unset=True)
async def api_timeline_months(
    year: int = Query(..., ge=1900, le=2100),
    hide_toggles: dict = Depends(hide_toggle_params),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    path_prefix: FolderPrefix = None,
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Return month summaries for a given year with photo counts and hero thumbnails."""
    user_id = user.user_id if user else None
    try:
        async with get_async_db() as conn:
            await conn.execute("BEGIN")
            from_clause, from_params, logical = await read_source_async(conn, user_id)
            vis_sql, vis_params = get_on_disk_visibility_clause(user_id)

            where_clauses = [vis_sql, f"NOT {CAPTURE_DATE_MISSING_SQL}",
                             "SUBSTR(date_taken,1,4) = ?"]
            sql_params = list(from_params) + list(vis_params) + [str(year)]

            where_clauses.extend(hide_clauses_from_toggles(hide_toggles))

            date_clauses, date_params = build_date_range_clauses(date_from, date_to)
            where_clauses.extend(date_clauses)
            sql_params.extend(date_params)

            folder_sql, folder_params = folder_scope(path_prefix)
            if folder_sql:
                where_clauses.append(folder_sql)
                sql_params.extend(folder_params)

            month_expr = "SUBSTR(REPLACE(SUBSTR(date_taken,1,7),':','-'),1,7)"
            rows = await _fetch_grouped_summaries_async(
                conn, from_clause, where_clauses, sql_params, month_expr, 'ASC',
            )

            months = [
                {'month': row['group_key'], 'count': row['cnt'], 'hero_photo_path': row['hero_photo_path'], 'preview_revision': row.get('preview_revision')}
                for row in rows
            ]

    except HTTPException:
        raise
    except Exception:
        logger.exception("Failed to fetch timeline months")
        raise HTTPException(status_code=503, detail="Timeline months are temporarily unavailable") from None

    return {'months': months}
