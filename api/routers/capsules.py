"""Capsules router — curated photo diaporamas grouped by theme."""

import asyncio
import itertools
import json
import logging
import re
import sqlite3
import time
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from db.preview_versions import attach_preview_versions
from db.camera_dates import attach_capture_times_async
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
from api.models.albums import AlbumName, CapsulesResponse, CapsulePhotosResponse

logger = logging.getLogger(__name__)

router = APIRouter(tags=["capsules"])

# Per-(user, date_from, date_to) cache for full capsule list
_capsule_cache: dict[tuple, dict] = {}
_CACHE_TTL = _FULL_CONFIG.get("capsules", {}).get("freshness_hours", 168) * 3600
# An empty list is what a library not scanned yet gives, so it is soon tried again. Not at once:
# a build that finds nothing can still take seconds on a large library.
_EMPTY_CACHE_TTL = 300
# Date ranges and users multiply entries (~1.6 MB each on a large library) kept for a week
_CACHE_MAX_ENTRIES = 32
# Orders reads for eviction: a reader must not move dict keys, the sync endpoints share the cache across threads
_use_counter = itertools.count()
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class SaveCapsuleAlbumRequest(BaseModel):
    """The album's name as the user confirmed it: the capsule's own title is English."""

    name: AlbumName
    description: str = ''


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
    # One JSON parameter: a page's paths together pass SQLite's 999-variable floor.
    return (f"path IN (SELECT value FROM json_each(?)) AND {vis_sql} AND {rejected_sql}",
            [json.dumps(paths), *vis_params, *rejected_params])


def _current_paths(conn, paths: list[str], user_id) -> list[str]:
    where_sql, where_params = _current_paths_clause(paths, user_id)
    found = {r["path"] for r in conn.execute(f"SELECT path FROM photos WHERE {where_sql}", where_params)}
    return [p for p in paths if p in found]


def _current_summary(capsule: dict, current: list[str]) -> dict:
    """The capsule's metadata as it stands for the paths that still open."""
    cover = capsule.get("cover_photo_path")
    summary = {**_capsule_summary(capsule), "photo_count": len(current),
               "cover_photo_path": cover if cover in current else (current[0] if current else None)}
    if capsule["subtitle"] == f"{capsule['photo_count']} photos":
        summary["subtitle"] = f"{len(current)} photos"
    return summary


def _current_summaries(conn, capsules: list[dict], user_id) -> list[dict]:
    """Summaries of one page of cached capsules, checked with a single query.

    A capsule that lost photos since the build and fell below its generator's
    minimum is left out.
    """
    every_path = list(dict.fromkeys(p for c in capsules for p in c["params"].get("paths", [])))
    if not every_path:
        return []
    openable = set(_current_paths(conn, every_path, user_id))
    summaries = []
    for capsule in capsules:
        paths = capsule["params"].get("paths", [])
        current = [p for p in paths if p in openable]
        floor = max(1, min(capsule.get("min_photos", 1), len(paths)))
        if len(current) >= floor:
            summaries.append(_current_summary(capsule, current))
    return summaries


def _cache_key(user_id, date_from="", date_to=""):
    """Build a cache key tuple from user_id and optional date range."""
    return (user_id, date_from or "", date_to or "")


def _is_fresh(entry, now):
    """Within the TTL and built in the current ISO week, which dates "This Week, Years Ago"."""
    ttl = _CACHE_TTL if entry["data"] else min(_CACHE_TTL, _EMPTY_CACHE_TTL)
    return ((now - entry["ts"]) < ttl
            and date.fromtimestamp(entry["ts"]).isocalendar()[:2] == date.fromtimestamp(now).isocalendar()[:2])


def _get_cached_capsules(user_id, refresh=False, date_from="", date_to=""):
    """Return (full_capsules_list, from_cache). Generates if needed."""
    now = time.time()
    key = _cache_key(user_id, date_from, date_to)
    entry = _capsule_cache.get(key)

    if not refresh and entry and _is_fresh(entry, now):
        entry["used"] = next(_use_counter)
        return entry["data"], True

    # Fall back to the startup precomputed cache (user_id=None, no date filters)
    # when no user-specific cache exists yet. An empty one is no answer: on a password-protected
    # install the anonymous pass sees no photos, and would hand every login an empty page.
    if not refresh and user_id is not None and not date_from and not date_to:
        fallback = _capsule_cache.get(_cache_key(None))
        if fallback and fallback["data"] and _is_fresh(fallback, now):
            return fallback["data"], True

    return None, False


def _set_cached_capsules(user_id, capsules, built_at, date_from="", date_to=""):
    """Store full capsule list in per-user cache, evicting expired entries.

    ``built_at`` is the moment generation started, never when it ended: a list
    built across Monday 00:00 belongs to the old week.
    """
    now = time.time()
    # Evict expired entries to prevent unbounded growth
    expired = [k for k, v in list(_capsule_cache.items()) if not _is_fresh(v, now)]
    for k in expired:
        _capsule_cache.pop(k, None)
    key = _cache_key(user_id, date_from, date_to)
    _capsule_cache[key] = {"data": capsules, "ts": built_at, "used": next(_use_counter)}
    while len(_capsule_cache) > _CACHE_MAX_ENTRIES:
        evictable = [item for item in list(_capsule_cache.items()) if item[0] != _cache_key(None)]
        _capsule_cache.pop(min(evictable, key=lambda item: item[1]["used"])[0], None)


def _build_capsules(conn, user_id, date_from="", date_to="", shuffle=False) -> list[dict]:
    """Generate the capsule list and cache it, dated by one moment read up front."""
    from analyzers.capsule_generator import generate_all_capsules

    built_at = time.time()
    capsules = generate_all_capsules(conn, config=_FULL_CONFIG, user_id=user_id,
                                     date_from=date_from, date_to=date_to,
                                     shuffle=shuffle, now=built_at)
    _set_cached_capsules(user_id, capsules, built_at, date_from=date_from, date_to=date_to)
    return capsules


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
            cached = _build_capsules(conn, user_id, date_from, date_to)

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
    """Return available capsules (cached for capsules.freshness_hours, paginated)."""
    user_id = user.user_id if user else None
    date_from = _validate_date(date_from)
    date_to = _validate_date(date_to)

    cached, hit = _get_cached_capsules(user_id, refresh, date_from=date_from, date_to=date_to)
    if not hit:
        with get_db() as conn:
            try:
                cached = _build_capsules(conn, user_id, date_from, date_to, shuffle=refresh)
            except (sqlite3.Error, ValueError, TypeError, KeyError):
                logger.exception("Failed to generate capsules")
                raise HTTPException(status_code=500, detail="Failed to generate capsules")

    total = len(cached)
    start = (page - 1) * per_page
    end = start + per_page
    # Pages are windows over the cached list, so a left-out capsule shortens its page
    # (possibly to nothing) without shifting the others; total still counts it.
    with get_db() as conn:
        summaries = _current_summaries(conn, cached[start:end], user_id)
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
            await attach_capture_times_async(conn, photos)

            for photo in photos:
                photo["date_formatted"] = format_date(photo.get("date_taken"))

            await attach_person_data_async(photos, conn)
            sanitize_float_values(photos)

            # Preserve the original path ordering
            path_order = {p: i for i, p in enumerate(paths)}
            photos.sort(key=lambda p: path_order.get(p.get("path"), 999999))

            current = [p["path"] for p in photos]
            return {"photos": photos, "capsule": _current_summary(capsule, current)}

    except HTTPException:
        raise
    except sqlite3.Error:
        logger.exception("Failed to fetch capsule photos for %s", capsule_id)
        raise HTTPException(status_code=500, detail="Internal server error")


@router.post("/api/capsules/{capsule_id}/save-album")
def save_capsule_as_album(
    capsule_id: str,
    body: SaveCapsuleAlbumRequest,
    user: CurrentUser = Depends(require_edition),
    date_from: str = Query(""),
    date_to: str = Query(""),
):
    """Save a capsule as a new album."""
    user_id = user.user_id if user else None
    date_from = _validate_date(date_from)
    date_to = _validate_date(date_to)
    capsule = _resolve_capsule(capsule_id, user_id, date_from=date_from, date_to=date_to)

    with get_db() as conn:
        try:
            paths = capsule["params"].get("paths", [])
            if paths:
                paths = _current_paths(conn, paths, user_id)
            if not paths:
                raise HTTPException(status_code=400, detail="Capsule has no photos")
            cover_path = _current_summary(capsule, paths)["cover_photo_path"]
            cursor = conn.execute(
                """INSERT INTO albums (user_id, name, description, is_smart, cover_photo_path)
                   VALUES (?, ?, ?, 0, ?)""",
                (user_id, body.name, body.description, cover_path),
            )
            album_id = cursor.lastrowid
            conn.executemany(
                "INSERT OR IGNORE INTO album_photos (album_id, photo_path, position) VALUES (?, ?, ?)",
                [(album_id, path, i) for i, path in enumerate(paths)],
            )
            conn.commit()
            return {"album_id": album_id, "name": body.name}
        except sqlite3.Error:
            logger.exception("Failed to save capsule %s as album", capsule_id)
            raise HTTPException(status_code=500, detail="Failed to save album")
