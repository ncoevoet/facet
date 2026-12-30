"""The sets detection found (brackets, panoramas, HDR panoramas) and their frames. Read-only.

An add-on that merges photos reads its work here. A set is addressed by the path of a photo, never by its group id:
detection numbers the sets again on every run.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from api.auth import CurrentUser, require_authenticated
from api.database import get_db
from api.db_helpers import KEEP_WHOLE_SET_KINDS, FolderPrefix, folder_filter_clause, get_on_disk_visibility_clause
from api.models.sets import SetFramesResponse, SetKind, SetsResponse
from api.routers.burst_culling import _set_representative

router = APIRouter(tags=['sets'])


def _set_frames(conn, kind, group_id, vis_sql, vis_params):
    """Every frame of one set the caller may see, in capture order."""
    return [dict(row) for row in conn.execute(
        'SELECT path, date_taken, sequence_ev_offset, sequence_ev_offset AS ev_offset, is_sequence_lead, f_stop, '
        'shutter_speed, iso '
        f'FROM photos WHERE sequence_kind = ? AND sequence_group_id = ? AND {vis_sql} ORDER BY date_taken, path',
        [kind, group_id, *vis_params])]


def _photos_made(conn, kind, group_id, vis_sql, vis_params):
    """The photos the library holds that were made from this set: from most of its frames, and from little else.

    Detection can put a frame in another set later, and a set can grow, so a few shared frames say nothing.
    Frames that are gone count on neither side.
    """
    return [path for (path,) in conn.execute(
        f'WITH frames AS (SELECT path FROM photos WHERE sequence_kind = ? AND sequence_group_id = ? AND {vis_sql}) '
        'SELECT photos.path FROM photo_made_from m JOIN photos ON photos.path = m.photo_path '
        'WHERE m.photo_path IN (SELECT photo_path FROM photo_made_from WHERE source_path IN (SELECT path FROM frames)) '
        f'AND {vis_sql} GROUP BY photos.path '
        'HAVING 2 * SUM(m.source_path IN (SELECT path FROM frames)) > MAX((SELECT COUNT(*) FROM frames), '
        f'SUM(EXISTS (SELECT 1 FROM photos WHERE photos.path = m.source_path AND {vis_sql}))) '
        'ORDER BY photos.path', [kind, group_id, *vis_params, *vis_params, *vis_params])]


def _lead(kind, frames):
    """The frame detection marked; without one (a bracket, or its lead is not visible) the one that would stand for it."""
    return next((f for f in frames if f['is_sequence_lead']), None) or _set_representative(kind, frames)


@router.get('/api/sets', response_model=SetsResponse)
def list_sets(kind: Optional[SetKind] = None, path_prefix: FolderPrefix = None,
              cursor: str = Query('', max_length=4096), limit: int = Query(50, ge=1, le=200),
              user: CurrentUser = Depends(require_authenticated)):
    """The sets of the library, one row each. ``path_prefix`` keeps the sets with a frame in that folder, whole.

    A page ends at a set's smallest path (``next_cursor``), which stays the same when detection runs again.
    """
    kinds = (kind,) if kind else KEEP_WHOLE_SET_KINDS
    vis_sql, vis_params = get_on_disk_visibility_clause(user.user_id if user else None)
    folder_sql, folder_params = folder_filter_clause(path_prefix)
    with get_db() as conn:
        conn.execute('BEGIN')  # one state for all reads: a detection that ends between two of them renumbers the sets
        sets = conn.execute(
            'SELECT sequence_kind AS kind, sequence_group_id AS group_id, COUNT(*) AS frame_count, '
            'MIN(photos.path) AS first_path FROM photos '
            f"WHERE sequence_kind IN ({', '.join('?' * len(kinds))}) AND sequence_group_id IS NOT NULL AND {vis_sql} "
            'GROUP BY sequence_kind, sequence_group_id '
            f"HAVING COUNT(*) > 1{f' AND MAX({folder_sql})' if folder_sql else ''} ORDER BY first_path",
            [*kinds, *vis_params, *folder_params]).fetchall()
        rest = [row for row in sets if row['first_path'] > cursor]
        page = [{'kind': row['kind'], 'frame_count': row['frame_count'], 'lead_path': _lead(
            row['kind'], _set_frames(conn, row['kind'], row['group_id'], vis_sql, vis_params))['path'],
            'photos_made': _photos_made(conn, row['kind'], row['group_id'], vis_sql, vis_params)}
            for row in rest[:limit]]
    return {'sets': page, 'total': len(sets), 'next_cursor': rest[limit - 1]['first_path'] if len(rest) > limit else None}


@router.get('/api/sets/frames', response_model=SetFramesResponse)
def get_set_frames(path: str = Query(max_length=4096), offset: int = Query(0, ge=0),
                   limit: int = Query(200, ge=1, le=200), user: CurrentUser = Depends(require_authenticated)):
    """The frames of the set that holds ``path``, in capture order; none for a photo in no set."""
    vis_sql, vis_params = get_on_disk_visibility_clause(user.user_id if user else None)
    with get_db() as conn:
        conn.execute('BEGIN')
        photo = conn.execute(
            f'SELECT sequence_kind, sequence_group_id FROM photos WHERE path = ? AND {vis_sql}',
            [path, *vis_params]).fetchone()
        if photo is None:
            raise HTTPException(status_code=404, detail='Photo not found')
        kind, group_id = photo['sequence_kind'], photo['sequence_group_id']
        if kind not in KEEP_WHOLE_SET_KINDS or group_id is None:
            return {'kind': None, 'total': 0, 'frames': []}
        frames = _set_frames(conn, kind, group_id, vis_sql, vis_params)
    return {'kind': kind, 'total': len(frames), 'frames': frames[offset:offset + limit]}
