"""Preview and atomically correct capture walltimes without writing originals."""
import hashlib
import json
import logging
import os
import sqlite3
from typing import Any
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query

from api.auth import CurrentUser, require_edition
from api import organization_capture
from api.database import get_db
from api.db_helpers import after_commit, is_locked_error, retry_on_locked
from api.models.capture_dates import CaptureDateApplyRequest, CaptureDatePreview, CaptureDateRequest, CaptureDateReset
from api.routers.faces import _batch_scope_sql, _require_writable_photo, _writable_photo_paths
from api.routers.map import resolve_photo_disk_path
from db.camera_dates import (camera_dates, capture_records, capture_times, date_after_reset, record_camera_dates,
                             row_capture_times, set_camera_date)
from db.maintenance import evict_derived_stats_cache
from exiftool.exiftool_batch import get_exif_batch
from utils.capture_dates import format_capture_date, parse_capture_date

logger = logging.getLogger(__name__)
router = APIRouter(tags=['capture_dates'])


def _preview(conn: sqlite3.Connection, body: CaptureDateRequest,
             user: CurrentUser) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    if body.filters is not None:
        source, where, params = _batch_scope_sql(conn, body, user)
        rows = conn.execute(f'SELECT DISTINCT photos.path, photos.date_taken, photos.date_manually_set FROM {source}{where} ORDER BY photos.path LIMIT 1001', params).fetchall()
    else:
        excluded = set(body.exclude or ())
        paths = _writable_photo_paths(conn, user, [p for p in body.photo_paths or () if p not in excluded])
        rows = conn.execute(f"SELECT path, date_taken, date_manually_set FROM photos WHERE path IN ({','.join('?' * len(paths))}) ORDER BY path", paths).fetchall() if paths else []
    if len(rows) > 1000:
        raise HTTPException(422, 'Select at most 1000 photos')
    rows = [dict(row) for row in rows]
    changes = []
    records = capture_records(conn, rows)
    # A photo whose file lost its date keeps its camera time (record_camera_dates).
    kept = camera_dates(conn, [row['path'] for row in rows if row['date_taken'] is None and not row['date_manually_set']])

    def camera_time(row: dict[str, Any]) -> str | None:
        return row_capture_times(row, records)['date_taken_camera'] or kept.get(row['path'])

    def change(row: dict[str, Any], new_date: str) -> dict[str, Any]:
        camera = camera_time(row)
        after = capture_times(new_date, 1, camera)
        return dict(path=row['path'], old_date=row['date_taken'], new_date=new_date, camera_date=camera,
                    time_correction=after['time_correction'], time_correction_seconds=after['time_correction_seconds'],
                    already_corrected=records.corrected(row))
    set_date = parse_capture_date(body.set_date) if body.set_date is not None else None
    absolute = format_capture_date(set_date) if set_date is not None else None
    for row in rows:
        date = parse_capture_date(row['date_taken'])
        if absolute is not None:
            # A set date fills in a missing or unusable date and never overwrites a real
            # one: a batch would otherwise collapse every dated photo onto one instant.
            if date is None:
                changes.append(change(row, absolute))
            continue
        if date is None or body.offset_seconds is None:
            continue
        try:
            shifted = date + timedelta(seconds=body.offset_seconds)
        except OverflowError:
            continue
        changes.append(change(row, format_capture_date(shifted)))
    mode = body.offset_seconds if absolute is None else ['set', absolute]
    # The camera time and the correction the preview shows are read from side tables, which a
    # refresh or a rescan can fill without a change to the photo's own row.
    shown = [[*row.values(), camera_time(row), records.corrected(row)] for row in rows]
    token = hashlib.sha256(json.dumps([mode, shown], ensure_ascii=True).encode()).hexdigest()
    # A shift adds to the time a photo has now, so on an already-corrected photo it adds to
    # the earlier correction; the count lets the dialog say so before Apply.
    # A set date only fills an undated photo, which adds to nothing.
    already = sum(1 for item in changes if item['already_corrected']) if absolute is None else 0
    return dict(changed=len(changes), skipped=len(rows) - len(changes), already_corrected=already,
                samples=changes[:20], preview_token=token), changes, rows


def _invalidate(conn: sqlite3.Connection) -> None:
    evict_derived_stats_cache(conn)


@router.post('/api/photos/capture_date/preview', response_model=CaptureDatePreview)
def preview_dates(body: CaptureDateRequest, user: CurrentUser = Depends(require_edition)) -> dict[str, Any]:
    with get_db() as conn, conn:
        conn.execute('BEGIN')
        result, _, _ = _preview(conn, body, user)
        return result


@router.post('/api/photos/capture_date/apply', response_model=CaptureDatePreview)
@retry_on_locked()
def apply_dates(body: CaptureDateApplyRequest, user: CurrentUser = Depends(require_edition)) -> dict[str, Any]:
    with get_db() as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        result, changes, rows = _preview(conn, body, user)
        if result['preview_token'] != body.preview_token:
            raise HTTPException(409, 'Photos changed; preview again')
        history_before = organization_capture.begin(conn, user.user_id, 'date', [change['path'] for change in changes])
        # Keep each photo's camera time before its first correction overwrites date_taken.
        changed = {change['path'] for change in changes}
        record_camera_dates(conn, [row for row in rows if row['path'] in changed])
        conn.executemany('UPDATE photos SET date_taken=?, date_manually_set=1 WHERE path=?', [(change['new_date'], change['path']) for change in changes])
        organization_capture.finish(conn, user.user_id, 'date', history_before)
        _invalidate(conn)
    after_commit()
    return result


def _identity(path: str) -> tuple[int, int, int, int, int]:
    try:
        stat = os.stat(path)
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns
    except OSError as exc:
        raise HTTPException(404, 'File not readable') from exc


@router.delete('/api/photo/capture_date', response_model=CaptureDateReset)
@retry_on_locked()
def reset_date(path: str = Query(...), user: CurrentUser = Depends(require_edition)) -> dict[str, Any]:
    try:
        with get_db() as conn:
            _require_writable_photo(conn, user, path)
            before = tuple(conn.execute('SELECT date_taken, date_manually_set FROM photos WHERE path=?', (path,)).fetchone())
        disk_path = resolve_photo_disk_path(path)
        identity = _identity(disk_path)
        metadata = get_exif_batch([disk_path])
        if disk_path not in metadata:
            raise HTTPException(404, 'File not readable')
        raw = metadata[disk_path].get('date_taken')
        date = parse_capture_date(raw)
        file_date = format_capture_date(date) if date else raw
        with get_db() as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            _require_writable_photo(conn, user, path)
            current = tuple(conn.execute('SELECT date_taken, date_manually_set FROM photos WHERE path=?', (path,)).fetchone())
            if current != before or resolve_photo_disk_path(path) != disk_path or _identity(disk_path) != identity:
                raise HTTPException(409, 'Photo changed; try again')
            # A date that is no full walltime is taken only when it is the one the photo had.
            if raw is not None and date is None and camera_dates(conn, [path]).get(path) != raw:
                raise HTTPException(409, 'File date is unsupported; manual date was kept')
            history_before = organization_capture.begin(conn, user.user_id, 'date', [path])
            conn.execute('UPDATE photos SET date_taken=?, date_manually_set=0 WHERE path=?', (file_date, path))
            # After "Write metadata to file" the file can hold a correction instead of the camera's time.
            restored = date_after_reset(conn, path, file_date)
            if restored != file_date:
                conn.execute('UPDATE photos SET date_taken=? WHERE path=?', (restored, path))
            if before[1] and restored is not None:
                # Only a corrected photo has a camera record to refresh; an uncorrected one
                # reads its camera time from date_taken, so no row is written for it. A file
                # without a date says nothing about the camera time: undo needs the record.
                # A date known to be a correction is not recorded.
                set_camera_date(conn, path, restored)
            answer = dict(path=path, date_taken=restored, date_manually_set=0)
            times = row_capture_times(answer, capture_records(conn, [answer]))
            organization_capture.finish(conn, user.user_id, 'date', history_before)
            _invalidate(conn)
        after_commit()
        return dict(date_taken=restored, date_manually_set=0, **times)
    except sqlite3.Error as exc:
        if is_locked_error(exc):
            raise
        logger.exception("Database error resetting capture date for photo %s", path)
        raise HTTPException(500, 'Internal server error') from exc
