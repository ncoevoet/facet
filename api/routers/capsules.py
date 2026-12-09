"""Capsules router — curated photo diaporamas grouped by theme."""

import asyncio
import logging
import re
import sqlite3
import time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from db.preview_versions import attach_preview_versions
from api.auth import CurrentUser, get_optional_user, require_edition
from api.config import _FULL_CONFIG
from api.database import get_async_db, get_db
from api.db_helpers import (
    build_photo_select_columns,
    sanitize_float_values,
    get_photos_from_clause,
    get_on_disk_visibility_clause,
    hide_rejected_sql,
    split_photo_tags,
    attach_person_data_async,
    format_date,
)
from api.models.albums import CapsulesResponse, CapsulePhotosResponse

logger = logging.getLogger(__name__)

router = APIRouter(tags=["capsules"])

# Per-(user, date_from, date_to) cache for full capsule list
_capsule_cache: dict[tuple, dict] = {}
_CACHE_TTL = _FULL_CONFIG.get("capsules", {}).get("freshness_hours", 24) * 3600
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _capsule_summary(capsule: dict) -> dict:
    """Return capsule metadata without paths."""
    return {
        "type": capsule["type"],
        "id": capsule["id"],
        "title": capsule["title"],
        "title_key": capsule.get("title_key", ""),
        "title_params": capsule.get("title_params", {}),
        "subtitle": capsule["subtitle"],
        "cover_photo_path": capsule["cover_photo_path"],
        "photo_count": capsule["photo_count"],
        "icon": capsule["icon"],
    }


def _current_paths_clause(paths: list[str], user_id) -> tuple[str, list]:
    """WHERE clause keeping the cached capsule paths the user may still see.

    The capsule list is cached for hours, so a photo rejected since must be
    dropped at read time by everything that serves the cached paths.
    """
    vis_sql, vis_params = get_on_disk_visibility_clause(user_id)
    rejected_sql, rejected_params = hide_rejected_sql(user_id)
    placeholders = ",".join(["?"] * len(paths))
    return (f"path IN ({placeholders}) AND {vis_sql} AND {rejected_sql}",
            [*paths, *vis_params, *rejected_params])


def _current_paths(conn, paths: list[str], user_id) -> list[str]:
    where_sql, where_params = _current_paths_clause(paths, user_id)
    found = {r["path"] for r in conn.execute(f"SELECT path FROM photos WHERE {where_sql}", where_params)}
    return [p for p in paths if p in found]


def _current_cover(capsule: dict, current: list[str]) -> Optional[str]:
    cover = capsule.get("cover_photo_path")
    return cover if cover in current else (current[0] if current else None)


def _replace_stale_covers(conn, capsules: list[dict], summaries: list[dict], user_id) -> None:
    """Swap a cover rejected since caching for the capsule's first current photo.

    Only the covers are checked up front: a page's every path could pass
    SQLite's 999-variable floor.
    """
    covers = [c["cover_photo_path"] for c in capsules if c.get("cover_photo_path")]
    if not covers:
        return
    current = set(_current_paths(conn, covers, user_id))
    for capsule, summary in zip(capsules, summaries):
        if capsule.get("cover_photo_path") and capsule["cover_photo_path"] not in current:
            summary["cover_photo_path"] = _current_cover(
                capsule, _current_paths(conn, capsule["params"].get("paths", []) or [capsule["cover_photo_path"]], user_id))


def _cache_key(user_id, date_from="", date_to=""):
    """Build a cache key tuple from user_id and optional date range."""
    return (user_id, date_from or "", date_to or "")


def _get_cached_capsules(user_id, refresh=False, date_from="", date_to=""):
    """Return (full_capsules_list, from_cache). Generates if needed."""
    now = time.time()
    key = _cache_key(user_id, date_from, date_to)
    entry = _capsule_cache.get(key)

    if not refresh and entry and (now - entry["ts"]) < _CACHE_TTL:
        return entry["data"], True

    # Fall back to the startup precomputed cache (user_id=None, no date filters)
    # when no user-specific cache exists yet. An empty one is no answer: on a password-protected
    # install the anonymous pass sees no photos, and would hand every login an empty page.
    if not refresh and user_id is not None and not date_from and not date_to:
        fallback = _capsule_cache.get(_cache_key(None))
        if fallback and fallback["data"] and (now - fallback["ts"]) < _CACHE_TTL:
            return fallback["data"], True

    return None, False


def _set_cached_capsules(user_id, capsules, date_from="", date_to=""):
    """Store full capsule list in per-user cache, evicting expired entries."""
    now = time.time()
    # Evict expired entries to prevent unbounded growth
    expired = [k for k, v in _capsule_cache.items() if (now - v["ts"]) >= _CACHE_TTL]
    for k in expired:
        del _capsule_cache[k]
    key = _cache_key(user_id, date_from, date_to)
    _capsule_cache[key] = {"data": capsules, "ts": now}


def _validate_date(value: str) -> str:
    """Return validated date string or empty string if invalid."""
    if value and _DATE_RE.match(value):
        return value
    return ""


def _resolve_capsule(capsule_id: str, user_id, date_from="", date_to="") -> dict:
    """Find a capsule by ID from cache (generating if needed). Raises 404."""
    cached, hit = _get_cached_capsules(user_id, date_from=date_from, date_to=date_to)
    if not hit:
        with get_db() as conn:
            from analyzers.capsule_generator import generate_all_capsules
            cached = generate_all_capsules(conn, config=_FULL_CONFIG, user_id=user_id,
                                           date_from=date_from, date_to=date_to)
            _set_cached_capsules(user_id, cached, date_from=date_from, date_to=date_to)

    for c in cached:
        if c["id"] == capsule_id:
            return c
    raise HTTPException(status_code=404, detail="Capsule not found")


@router.get(
    "/api/capsules",
    response_model=CapsulesResponse,
    response_model_exclude_unset=True,
)
def get_capsules(
    user: Optional[CurrentUser] = Depends(get_optional_user),
    refresh: bool = Query(False),
    page: int = Query(1, ge=1),
    per_page: int = Query(24, ge=1, le=200),
    date_from: str = Query(""),
    date_to: str = Query(""),
):
    """Return available capsules (cached 1h, paginated)."""
    user_id = user.user_id if user else None
    date_from = _validate_date(date_from)
    date_to = _validate_date(date_to)

    cached, hit = _get_cached_capsules(user_id, refresh, date_from=date_from, date_to=date_to)
    if not hit:
        with get_db() as conn:
            try:
                from analyzers.capsule_generator import generate_all_capsules

                cached = generate_all_capsules(conn, config=_FULL_CONFIG, user_id=user_id,
                                               date_from=date_from, date_to=date_to,
                                               shuffle=refresh)
                _set_cached_capsules(user_id, cached, date_from=date_from, date_to=date_to)
            except (sqlite3.Error, ValueError, TypeError, KeyError):
                logger.exception("Failed to generate capsules")
                raise HTTPException(status_code=500, detail="Failed to generate capsules")

    total = len(cached)
    start = (page - 1) * per_page
    end = start + per_page
    page_capsules = cached[start:end]
    summaries = [_capsule_summary(c) for c in page_capsules]
    with get_db() as conn:
        _replace_stale_covers(conn, page_capsules, summaries, user_id)
        attach_preview_versions(conn, summaries, 'cover_photo_path')

    return {
        "capsules": summaries,
        "total": total,
        "page": page,
        "per_page": per_page,
        "has_more": end < total,
    }


@router.get(
    "/api/capsules/{capsule_id}/photos",
    response_model=CapsulePhotosResponse,
    response_model_exclude_unset=True,
)
async def get_capsule_photos(
    capsule_id: str,
    user: Optional[CurrentUser] = Depends(get_optional_user),
    date_from: str = Query(""),
    date_to: str = Query(""),
):
    """Return the curated photo list for a specific capsule (async)."""
    user_id = user.user_id if user else None
    date_from = _validate_date(date_from)
    date_to = _validate_date(date_to)
    # A cache miss generates every capsule on a sync connection (seconds on a large
    # library): never on the event loop.
    capsule = await asyncio.to_thread(
        _resolve_capsule, capsule_id, user_id, date_from=date_from, date_to=date_to)

    paths = capsule["params"].get("paths", [])
    if not paths:
        return {"photos": [], "capsule": _capsule_summary(capsule)}

    try:
        async with get_async_db() as conn:
            # build_photo_select_columns(conn=None) hits the lifespan-warmed cache.
            select_cols = build_photo_select_columns(conn=None, user_id=user_id)
            inner_cols = ", ".join(select_cols)

            # The multi-user select columns read `up.*`, so join what the gallery joins.
            from_sql, from_params = get_photos_from_clause(user_id)
            where_sql, where_params = _current_paths_clause(paths, user_id)
            cur = await conn.execute(f"SELECT {inner_cols} FROM {from_sql} WHERE {where_sql}",
                                     from_params + where_params)
            rows = await cur.fetchall()
            await cur.close()

            from api.config import VIEWER_CONFIG

            tags_limit = VIEWER_CONFIG.get("display", {}).get("tags_per_photo", 10)
            photos = split_photo_tags(rows, tags_limit)

            for photo in photos:
                photo["date_formatted"] = format_date(photo.get("date_taken"))

            await attach_person_data_async(photos, conn)
            sanitize_float_values(photos)

            # Preserve the original path ordering
            path_order = {p: i for i, p in enumerate(paths)}
            photos.sort(key=lambda p: path_order.get(p.get("path"), 999999))

            current = [p["path"] for p in photos]
            summary = {**_capsule_summary(capsule), "photo_count": len(current),
                       "cover_photo_path": _current_cover(capsule, current)}
            return {"photos": photos, "capsule": summary}

    except HTTPException:
        raise
    except sqlite3.Error:
        logger.exception("Failed to fetch capsule photos for %s", capsule_id)
        raise HTTPException(status_code=500, detail="Internal server error")


@router.post("/api/capsules/{capsule_id}/save-album")
def save_capsule_as_album(
    capsule_id: str,
    user: CurrentUser = Depends(require_edition),
    date_from: str = Query(""),
    date_to: str = Query(""),
):
    """Save a capsule as a new album."""
    user_id = user.user_id if user else None
    date_from = _validate_date(date_from)
    date_to = _validate_date(date_to)
    capsule = _resolve_capsule(capsule_id, user_id, date_from=date_from, date_to=date_to)

    name = capsule["title"]
    description = capsule.get("subtitle", "")

    with get_db() as conn:
        try:
            paths = capsule["params"].get("paths", [])
            if paths:
                paths = _current_paths(conn, paths, user_id)
            if not paths:
                raise HTTPException(status_code=400, detail="Capsule has no photos")
            cover_path = _current_cover(capsule, paths)
            cursor = conn.execute(
                """INSERT INTO albums (user_id, name, description, is_smart, cover_photo_path)
                   VALUES (?, ?, ?, 0, ?)""",
                (user_id, name, description, cover_path),
            )
            album_id = cursor.lastrowid
            conn.executemany(
                "INSERT OR IGNORE INTO album_photos (album_id, photo_path, position) VALUES (?, ?, ?)",
                [(album_id, path, i) for i, path in enumerate(paths)],
            )
            conn.commit()
            return {"album_id": album_id, "name": name}
        except sqlite3.Error:
            logger.exception("Failed to save capsule %s as album", capsule_id)
            raise HTTPException(status_code=500, detail="Failed to save album")
