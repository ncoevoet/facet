"""Photos made from other photos: which ones, and the link an add-on leaves after it has saved such a file.

Facet makes no photo here and gets no image. The add-on saves its file beside the originals, then names the photos it
was made from. Facet builds the path itself from the folder of the first one, so the caller never spells a path of its
own and the link cannot point outside the library. The new file is then scanned on its own, never its folder.
The grouping passes leave a made photo alone, and the link takes one that a scan was quicker to find out of its
groups (``db/made_from.py``).
"""

import ntpath
import os

from fastapi import APIRouter, Depends, HTTPException, Query

from api.auth import CurrentUser, require_authenticated, require_edition
from api.config import is_multi_user_enabled
from api.database import get_async_db, get_db
from api.db_helpers import get_on_disk_visibility_clause
from api.models.made_from import MadeFromLink, MadeFromLinkResponse, MadeFromResponse
from api.routers.ai_edits import _is_path_mapped
from api.routers.faces import _writable_photo_paths
from api.routers.scan import scan_answer, start_file_scan
from db.ai_edits import _path_module
from db.connection import select_in_chunks
from db.file_state import path_on_disk_sql
from db.made_from import leave_groups
from utils.image_loading import SCANNABLE_IMAGE_EXTENSIONS

router = APIRouter(tags=['made from'])

_WINDOWS_REFUSED = '<>:"|?*'


def _made_path(source: str, name: str) -> str:
    """``name`` in the folder of ``source``, or a 422 when it is not the plain name of a photo file."""
    mod = _path_module(source)
    refused = '/\\' + (_WINDOWS_REFUSED if mod is ntpath else '')
    if not name.isprintable() or any(character in refused for character in name) or name != name.strip():
        raise HTTPException(status_code=422, detail='name must be a file name, without a folder')
    if mod.splitext(name)[1].lower() not in SCANNABLE_IMAGE_EXTENSIONS:
        raise HTTPException(status_code=422, detail='name must be the name of a photo file Facet can scan')
    return mod.join(mod.dirname(source), name)


def _groups(conn, paths: list[str]) -> set[tuple[str, int]]:
    """The detected sets (brackets, panoramas) ``paths`` are frames of."""
    return {(row['sequence_kind'], row['sequence_group_id']) for row in select_in_chunks(
        conn, 'SELECT DISTINCT sequence_kind, sequence_group_id FROM photos '
              'WHERE path IN ({placeholders}) AND sequence_group_id IS NOT NULL', paths)}


def _refuse_wrong_link(conn, target: str, sources: list[str]) -> None:
    """409 when ``target`` cannot have been made from ``sources``."""
    if conn.execute('SELECT 1 FROM photo_ai_edits WHERE edit_path = ?', (target,)).fetchone():
        raise HTTPException(status_code=409, detail='This photo is an AI edit of one original')
    if any(True for _ in select_in_chunks(
            conn, 'SELECT 1 FROM photo_made_from WHERE source_path = ? AND photo_path IN ({placeholders})',
            sources, before=(target,))):
        raise HTTPException(status_code=409, detail='One of the sources was made from this photo')
    if _groups(conn, [target]) - _groups(conn, sources):
        raise HTTPException(status_code=409, detail='This photo is a frame of another set')


def _scan(user: CurrentUser, target: str) -> dict:
    """Scan the one new file; why not, when no scan starts."""
    if _is_path_mapped(target):
        return scan_answer('Facet reads this library through viewer.path_mapping; the photo shows after the next scan')
    if not os.path.isfile(target):
        return scan_answer('Facet does not find the file; the photo shows after a scan that does')
    return scan_answer(start_file_scan(user, [target]))


@router.post('/api/photo/made_from', response_model=MadeFromLinkResponse)
def link_made_from(body: MadeFromLink, user: CurrentUser = Depends(require_edition)):
    """Link a photo to the photos it was made from, and scan it when the library does not hold it yet.

    Links add up, so a photo made from more sources than one call takes is linked in several, each with the
    same first source. The same call again changes nothing, and tries the scan again if it could not start.
    ``remove`` takes the named links away and starts no scan.
    """
    sources = list(dict.fromkeys(body.sources))
    target = _made_path(sources[0], body.name)
    normcase = _path_module(sources[0]).normcase
    if normcase(target) in {normcase(source) for source in sources}:
        raise HTTPException(status_code=422, detail='name is the name of one of the sources')
    with get_db() as conn:
        if len(_writable_photo_paths(conn, user, sources)) != len(sources):
            raise HTTPException(status_code=404, detail='Photo not found')
        if body.remove:
            conn.executemany('DELETE FROM photo_made_from WHERE photo_path = ? AND source_path = ?',
                             [(target, source) for source in sources])
        else:
            _refuse_wrong_link(conn, target, sources)
            created_by = user.user_id if is_multi_user_enabled() else None
            # What is left of an earlier photo of this name, whose file is gone.
            conn.execute('DELETE FROM photo_made_from WHERE photo_path = ? AND created_at < '
                         '(SELECT changed_at FROM photo_file_state WHERE photo_path = ?)', (target, target))
            conn.executemany('INSERT OR IGNORE INTO photo_made_from (photo_path, source_path, created_by) VALUES (?, ?, ?)',
                             [(target, source, created_by) for source in sources])
            leave_groups(conn, target)
        conn.commit()
        in_library = conn.execute(f"SELECT 1 FROM photos WHERE path = ? AND {path_on_disk_sql('path')}",
                                  (target,)).fetchone() is not None
    scan = {'started': False} if in_library or body.remove else _scan(user, target)
    return {'path': target, 'in_library': in_library, 'scan': scan}


@router.get('/api/photo/made_from', response_model=MadeFromResponse)
async def photo_made_from(path: str = Query(..., min_length=1),
                          user: CurrentUser | None = Depends(require_authenticated)):
    """The photos ``path`` was made from and the photos made from it, those on disk and visible to the caller."""
    vis_sql, vis_params = get_on_disk_visibility_clause(user.user_id if user else None)
    async with get_async_db() as conn:
        async def linked(shown: str, given: str) -> list[dict]:
            cur = await conn.execute(
                f'SELECT photos.path, photos.preview_revision FROM photo_made_from m JOIN photos ON photos.path = m.{shown} '
                f'WHERE m.{given} = ? AND EXISTS (SELECT 1 FROM photos WHERE path = ? AND {vis_sql}) AND {vis_sql} '
                'ORDER BY photos.date_taken, photos.path', [path, path, *vis_params, *vis_params])
            rows = await cur.fetchall()
            await cur.close()
            return [dict(row) for row in rows]

        return {'made_from': await linked('source_path', 'photo_path'), 'used_in': await linked('photo_path', 'source_path')}
