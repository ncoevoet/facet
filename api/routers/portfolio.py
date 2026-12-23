"""Static portfolio export endpoint (edition-gated).

``POST /api/albums/{album_id}/export-portfolio`` renders an album into a
self-contained static HTML gallery (see ``processing.portfolio_export``) inside a
caller-provided ``target_dir``. The destination is validated against the exact
same allow-list as the other copy/move export endpoints
(``_validate_target_dir_required`` from ``api.routers.export``), album access is
checked with the shared ``_check_album_access`` helper, and the work is bounded by
``portfolio.max_photos`` so a huge album cannot block the event loop.
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.auth import CurrentUser, require_edition
from api.config import VIEWER_CONFIG, config_number
from api.database import get_db
from api.db_helpers import get_visibility_clause
from api.path_validation import resolve_photo_disk_path
from api.routers.albums import _check_album_access
from api.routers.export import _validate_target_dir_required
from db.thumbnails import thumbnail_sql
from processing.portfolio_export import PortfolioOptions, export_portfolio

logger = logging.getLogger(__name__)

router = APIRouter(tags=["portfolio"])

_DEFAULT_MAX_PHOTOS = 500
_DEFAULT_MAX_EDGE = 2048
_DEFAULT_JPEG_QUALITY = 88
_MIN_EDGE = 256
_MAX_EDGE = 8000


class PortfolioExportRequest(BaseModel):
    target_dir: str = Field(..., min_length=1)
    title: Optional[str] = None
    max_edge: Optional[int] = None
    include_captions: bool = True


def _require_portfolio_enabled():
    if not VIEWER_CONFIG.get("features", {}).get("show_portfolio_export", True):
        raise HTTPException(status_code=404, detail="Portfolio export is disabled")


def _portfolio_config() -> dict:
    from api.config import _FULL_CONFIG

    return _FULL_CONFIG.get("portfolio", {}) or {}


def _album_photo_scope(album_id, user_id):
    """The FROM/WHERE fragment and params shared by the count and the row fetch.

    Kept in one place so the count an album is checked against and the rows
    actually exported can never diverge on which photos are in scope.
    """
    vis_sql, vis_params = get_visibility_clause(user_id)
    return (
        "FROM album_photos ap "
        "JOIN photos ON photos.path = ap.photo_path "
        f"WHERE ap.album_id = ? AND {vis_sql}",
        [album_id] + vis_params,
    )


def _album_photo_rows(conn, album_id, user_id):
    """Fetch ordered album rows carrying the fields the generator needs."""
    scope_sql, params = _album_photo_scope(album_id, user_id)
    return conn.execute(
        "SELECT photos.path AS path, photos.caption AS caption, "
        f"photos.date_taken AS date_taken, {thumbnail_sql()} AS thumbnail "
        f"{scope_sql} "
        "ORDER BY ap.position ASC",
        params,
    ).fetchall()


def _album_photo_count(conn, album_id, user_id):
    """Count the album's visible photos without touching thumbnail BLOBs."""
    scope_sql, params = _album_photo_scope(album_id, user_id)
    return conn.execute(f"SELECT COUNT(*) {scope_sql}", params).fetchone()[0]


def _resolve_generator_row(row):
    """Build a generator row: resolved disk path (or None) + caption/date/thumbnail."""
    try:
        disk_path = resolve_photo_disk_path(row["path"])
    except HTTPException:
        disk_path = None
    return {
        "path": disk_path,
        "caption": row["caption"],
        "date": row["date_taken"],
        "thumbnail": row["thumbnail"],
    }


@router.post("/api/albums/{album_id}/export-portfolio")
def api_export_portfolio(
    album_id: int,
    body: PortfolioExportRequest,
    user: CurrentUser = Depends(require_edition),
):
    """Export an album as a self-contained static HTML gallery into ``target_dir``."""
    _require_portfolio_enabled()
    safe_target = _validate_target_dir_required(body.target_dir)

    cfg = _portfolio_config()
    max_photos = int(config_number(cfg, "max_photos", default=_DEFAULT_MAX_PHOTOS, name="portfolio.max_photos"))
    config_edge = int(config_number(cfg, "max_edge", default=_DEFAULT_MAX_EDGE, name="portfolio.max_edge"))
    jpeg_quality = int(config_number(cfg, "jpeg_quality", default=_DEFAULT_JPEG_QUALITY, name="portfolio.jpeg_quality"))
    max_edge = max(_MIN_EDGE, min(int(body.max_edge or config_edge), _MAX_EDGE))

    user_id = user.user_id
    with get_db() as conn:
        album = _check_album_access(conn, album_id, user_id)
        photo_count = _album_photo_count(conn, album_id, user_id)
        if photo_count > max_photos:
            raise HTTPException(
                status_code=400,
                detail=f"Album has {photo_count} photos, over the {max_photos} portfolio limit",
            )
        rows = _album_photo_rows(conn, album_id, user_id)
        generator_rows = [_resolve_generator_row(row) for row in rows]

    options = PortfolioOptions(
        title=(body.title or album["name"] or "Portfolio"),
        subtitle=(album["description"] or ""),
        max_edge=max_edge,
        jpeg_quality=jpeg_quality,
        include_captions=body.include_captions,
    )
    return export_portfolio(generator_rows, safe_target, options)
