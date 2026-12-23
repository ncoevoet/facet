"""Album tags: manual tags marked as organisation (event, part, photographer).

A manual tag is either *content* (what the photo shows, listed with the AI tags
on the photo page) or an *album tag* (how the photos are organised: the event,
its parts, who shot them). The photo rows stay in ``photo_manual_tags`` either
way, so the gallery's tag filter, sidecar export and keyword import are
unchanged; the ``album_tags`` registry decides where a tag is shown:

- a photo lists them apart from its other manual tags (``Photo.album_tags``), and
  the photo page leaves them out;
- an album lists them in two filter pull-downs, Set and Photographer, with counts
  (``GET /api/album_tags/facets``; chosen through the gallery's ``album_tags``);
- the gallery's tag picker lists them as their own group (``GET /api/album_tags``)
  instead of competing with AI tags for its top-N slots.

Marking is per tag and library-wide: the kind belongs to the tag, not to one
photo's copy of it.
"""

import logging
import sqlite3
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ValidationError

from api.auth import CurrentUser, get_optional_user, is_edition_authenticated, require_edition
from api.config import is_multi_user_enabled
from api.database import get_async_db, get_db
from api.routers.manual_tags import _created_by, _drop_tag_caches, _normalized
from api.db_helpers import (
    NO_VISIBILITY_SQL, after_commit, get_on_disk_visibility_clause,
    is_album_tags_available, is_locked_error, path_on_disk_clause, retry_on_locked,
)
from db.manual_tags import is_ai_tag_name

logger = logging.getLogger(__name__)

router = APIRouter(tags=["album_tags"])


class AlbumTagRequest(BaseModel):
    """One tag to mark or unmark. Normalized server-side (422 when invalid)."""

    tag: str


class AlbumTagResponse(BaseModel):
    success: bool
    tag: str
    changed: bool


class AlbumTagCount(BaseModel):
    tag: str
    count: int


class AlbumTagListResponse(BaseModel):
    tags: list[AlbumTagCount]


def _write(tag, user, mark):
    tag = _normalized(tag)
    with get_db() as conn:
        if not is_album_tags_available(conn):
            raise HTTPException(status_code=503, detail="album tags need a schema upgrade")
        try:
            if mark and is_ai_tag_name(conn, tag) and not conn.execute(
                    "SELECT 1 FROM album_tags WHERE tag = ?", (tag,)).fetchone():
                raise HTTPException(status_code=409, detail=(
                    f"'{tag}' is also an automatic tag that says what photos show, "
                    "so it cannot be an album tag. Choose another name."))
            if mark:
                cursor = conn.execute(
                    "INSERT OR IGNORE INTO album_tags (tag, created_by) VALUES (?, ?)",
                    (tag, _created_by(user)),
                )
            else:
                cursor = conn.execute("DELETE FROM album_tags WHERE tag = ?", (tag,))
            changed = cursor.rowcount > 0
            if changed:
                _drop_tag_caches(conn)
            conn.commit()
        except sqlite3.Error as ex:
            conn.rollback()
            if is_locked_error(ex):
                raise
            logger.exception("Database error writing album tag")
            raise HTTPException(status_code=500, detail='Internal server error')
    if changed:
        after_commit()
    return {"success": True, "tag": tag, "changed": changed}


@router.put("/api/album_tags", response_model=AlbumTagResponse)
@retry_on_locked()
def api_mark_album_tag(body: AlbumTagRequest, user: CurrentUser = Depends(require_edition)):
    """Mark a tag as an album tag (organisation, not content). Idempotent.

    ``409`` when the name is also an AI tag of the library: that name says what photos show.
    """
    return _write(body.tag, user, mark=True)


@router.delete("/api/album_tags", response_model=AlbumTagResponse)
@retry_on_locked()
def api_unmark_album_tag(body: AlbumTagRequest, user: CurrentUser = Depends(require_edition)):
    """Turn an album tag back into an ordinary (content) tag. The photo rows are kept."""
    return _write(body.tag, user, mark=False)


@router.get("/api/album_tags", response_model=AlbumTagListResponse)
async def api_list_album_tags(user: Optional[CurrentUser] = Depends(get_optional_user)):
    """Every album tag with the number of photos the caller can see that carry it.

    Counts leave out photos whose file is gone. A caller who may see nothing gets
    no names at all; the others see only tags on photos they can see. On a
    single-user install an editor also sees a marked tag no photo carries (count 0),
    so it can be unmarked; with several users that name could come from somebody
    else's photos, so it is left out. Sorted by tag, which groups ``group/event/part`` paths.
    """
    user_id = user.user_id if user else None
    vis_sql, vis_params = get_on_disk_visibility_clause(user_id)
    if vis_sql.startswith(NO_VISIBILITY_SQL):
        return {"tags": []}
    async with get_async_db() as conn:
        if not is_album_tags_available():
            return {"tags": []}
        multi_user = is_multi_user_enabled()
        if multi_user:
            carriers = f"photo_manual_tags m JOIN photos ON photos.path = m.photo_path WHERE {vis_sql}"
        else:
            # Everything is visible here, so the assignments answer without a read of ``photos``.
            carriers, vis_params = f"photo_manual_tags m WHERE {path_on_disk_clause(path_col='m.photo_path')}", []
        cur = await conn.execute(
            f"SELECT a.tag, (SELECT COUNT(*) FROM {carriers} AND m.tag = a.tag) FROM album_tags a ORDER BY a.tag",
            vis_params,
        )
        rows = await cur.fetchall()
        await cur.close()
    keep_unused = is_edition_authenticated(user) and not multi_user
    return {"tags": [{"tag": t, "count": n} for t, n in rows if n or keep_unused]}


@router.get("/api/album_tags/facets", response_model=AlbumTagListResponse)
async def api_album_tag_facets(
    request: Request,
    user: Optional[CurrentUser] = Depends(get_optional_user),
):
    """Album tags inside one gallery view, with how many of its photos carry each.

    Takes the gallery's own query string (album, folder, hide toggles, semantic search...)
    and counts what the gallery counts (``GET /api/photos/count``), so an option's count is
    what choosing it alone shows. An ``album_tags`` parameter is ignored: every set and
    photographer stays listed, with its own count, while one is chosen. A tag every photo of
    the view carries (the event itself) is still returned; the client decides whether to show it.
    """
    from api.logical_collection import enabled_async
    from api.routers.gallery import (
        _apply_semantic_gate, _logical_file_state, _raise_422_for_invalid_gallery_params,
        _require_semantic_search_enabled, _semantic_params, gallery_scope_sql_async,
    )

    qp = {k: v for k, v in request.query_params.items() if k != 'album_tags'}
    try:
        async with get_async_db() as conn:
            if not is_album_tags_available():
                return {"tags": []}
            await conn.execute('BEGIN')
            logical = await enabled_async(conn)
            user_id = user.user_id if user else None
            from_clause, where_str, params = await gallery_scope_sql_async(conn, qp, user_id, logical=logical)
            semantic_q, threshold = _semantic_params(qp)
            if semantic_q is not None:
                _require_semantic_search_enabled()
                _, where_str, params = await _apply_semantic_gate(
                    conn, semantic_q, threshold, user_id, where_str, params, 'album tag facets', logical=logical,
                    file_state=_logical_file_state(qp))
            cur = await conn.execute(
                "SELECT m.tag, COUNT(*) FROM photo_manual_tags m "
                "JOIN album_tags a ON a.tag = m.tag "
                f"WHERE m.photo_path IN (SELECT photos.path FROM {from_clause}{where_str}) "
                "GROUP BY m.tag ORDER BY m.tag",
                params,
            )
            rows = await cur.fetchall()
            await cur.close()
    except ValidationError as e:
        _raise_422_for_invalid_gallery_params(e, logger, "Album tag facet parameter validation failed: %s")
    except sqlite3.Error:
        logger.exception("Failed to count album tags for the gallery view")
        raise HTTPException(status_code=500, detail='Internal server error')
    return {"tags": [{"tag": t, "count": n} for t, n in rows]}
