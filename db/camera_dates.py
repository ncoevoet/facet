"""The camera's own capture time, kept beside a hand-corrected ``photos.date_taken``.

``photos.date_taken`` is the effective capture time: the camera's (file) value, or the
user's correction once ``date_manually_set`` is 1 (``POST /api/photos/capture_date/apply``).
A correction overwrites it, so the camera's value is copied into the
``photo_camera_dates`` side table first. The side table is never rewritten by a
correction; only "use file date" (``DELETE /api/photo/capture_date``) refreshes it from
the file, and a rescan fills it (never replaces it) for a corrected photo that has no
row yet.

The file's date is not always the camera's: "Write metadata to file" may have put a
correction there. ``photo_date_corrections`` lists the corrections a photo had (a trigger
on ``photos`` fills it), and no date in that list is ever recorded as a camera time.
Corrections made before that table existed are unknown, except the one a photo still had.

Readers resolve the pair with :func:`capture_times`:

* not corrected: camera time = ``date_taken``, no correction;
* corrected: camera time = the side-table value (``None`` when the photo was corrected
  before this table existed and has not been rescanned since, or the camera wrote no
  time), correction = corrected - camera.

All values are local walltimes; the zone is unknown, so the correction is plain walltime
arithmetic. The correction is derived on read, never stored, so an organization-history
undo or redo of ``date_taken`` can never leave a stale one behind.
"""
import sqlite3
from typing import Any, Iterable, Mapping

from db.connection import select_in_chunks
from utils.capture_dates import format_time_correction, time_correction_seconds

_IN_CHUNK = 500

_NOT_A_CORRECTION = ("NOT EXISTS (SELECT 1 FROM photo_date_corrections "
                     "WHERE photo_path = :path AND corrected_date = :date)")

UPSERT_SQL = ("INSERT INTO photo_camera_dates (photo_path, camera_date) "
              f"SELECT :path, :date WHERE {_NOT_A_CORRECTION} "
              "ON CONFLICT(photo_path) DO UPDATE SET camera_date = excluded.camera_date, "
              "recorded_at = datetime('now')")

# Fill-only: a corrected photo with no recorded camera time gets the scanned one; an
# existing row (the first recorded value) is never replaced. A file date equal to the
# present or an earlier correction is not the camera's: "Write metadata to file" put it there.
FILL_SQL = ("INSERT INTO photo_camera_dates (photo_path, camera_date) "
            "SELECT path, :date FROM photos WHERE path = :path AND date_manually_set = 1 "
            f"AND date_taken IS NOT :date AND {_NOT_A_CORRECTION} "
            "ON CONFLICT(photo_path) DO NOTHING")

EMPTY = {'date_taken_camera': None, 'time_correction': None, 'time_correction_seconds': None}


def _no_table(exc: sqlite3.OperationalError) -> bool:
    """True only for a database not yet upgraded; a busy or locked read must not pass as "nothing recorded"."""
    return 'no such table' in str(exc).lower()


def record_camera_dates(conn: sqlite3.Connection, rows: Iterable[Mapping[str, Any]]) -> None:
    """Keep the camera time of each row about to be corrected.

    ``rows`` carry ``path``, ``date_taken`` and ``date_manually_set`` as read before the
    correction. Only an uncorrected row's ``date_taken`` is the camera's value, so only
    those are recorded (a re-correction keeps the first recorded value).
    """
    conn.executemany(UPSERT_SQL, [{'path': row['path'], 'date': row['date_taken']} for row in rows
                                  if not row['date_manually_set']])


def set_camera_date(conn: sqlite3.Connection, path: str, camera_date: str | None) -> None:
    """Record ``camera_date`` as the file's own time (after a re-read of the file), unless it is a past correction."""
    conn.execute(UPSERT_SQL, {'path': path, 'date': camera_date})


def past_corrections(conn: sqlite3.Connection, path: str) -> set[str]:
    """The hand corrections ``path`` had before its present date."""
    return {row[0] for row in conn.execute(
        'SELECT corrected_date FROM photo_date_corrections WHERE photo_path = ?', (path,))}


def date_after_reset(conn: sqlite3.Connection, path: str, file_date: str | None) -> str | None:
    """The capture time a photo gets when its correction is dropped (call it once ``photos`` no longer has it).

    The file's own date, unless that is a correction the photo had: the camera time recorded
    before the first correction is the better answer then.
    """
    recorded = camera_dates(conn, [path])
    if path in recorded and file_date in past_corrections(conn, path):
        return recorded[path]
    return file_date


def fill_camera_dates(conn: sqlite3.Connection, scanned: Iterable[tuple[str, str | None]]) -> None:
    """Fill the camera time of corrected photos from a rescan's ``(path, date_taken)`` pairs.

    A photo corrected before this table existed has no camera row; the scan read the
    file's own time, so it is recorded. Rows already recorded are left alone, and an
    uncorrected photo gets none (its ``date_taken`` is the camera time).
    """
    conn.executemany(FILL_SQL, [{'path': path, 'date': date} for path, date in scanned if date is not None])


def capture_times(date_taken: str | None, manually_set: Any, recorded: str | None) -> dict[str, Any]:
    """``{date_taken_camera, time_correction, time_correction_seconds}`` for one photo (module docstring)."""
    if not manually_set:
        return {'date_taken_camera': date_taken, 'time_correction': None, 'time_correction_seconds': None}
    seconds = time_correction_seconds(recorded, date_taken)
    return {'date_taken_camera': recorded,
            'time_correction': None if seconds is None else format_time_correction(seconds),
            'time_correction_seconds': seconds}


def _select_sql(count: int) -> str:
    return ('SELECT photo_path, camera_date FROM photo_camera_dates WHERE photo_path IN ('
            + ','.join('?' * count) + ')')


def camera_dates(conn: sqlite3.Connection, paths: list[str]) -> dict[str, str | None]:
    """``{path: camera_date}`` for the paths with a recorded camera time."""
    found: dict[str, str | None] = {}
    for start in range(0, len(paths), _IN_CHUNK):
        chunk = paths[start:start + _IN_CHUNK]
        try:
            rows = conn.execute(_select_sql(len(chunk)), chunk).fetchall()
        except sqlite3.OperationalError as exc:
            if _no_table(exc):
                return found
            raise
        found.update((row[0], row[1]) for row in rows)
    return found


async def _camera_dates_async(conn, paths: list[str]) -> dict[str, str | None]:
    found: dict[str, str | None] = {}
    for start in range(0, len(paths), _IN_CHUNK):
        chunk = paths[start:start + _IN_CHUNK]
        try:
            cur = await conn.execute(_select_sql(len(chunk)), chunk)
        except sqlite3.OperationalError as exc:
            if _no_table(exc):
                return found
            raise
        found.update((row[0], row[1]) for row in await cur.fetchall())
        await cur.close()
    return found


async def attach_capture_times_async(conn, photos: list[dict]) -> None:
    """Set ``date_taken_camera``, ``time_correction`` and ``time_correction_seconds`` on each photo row.

    A row without ``date_manually_set`` (a feed that does not select it, or a database
    without the column) gets all three null: whether ``date_taken`` is the camera's
    time is unknown there. Only corrected rows touch the side table.
    """
    corrected = [p['path'] for p in photos if p.get('date_manually_set')]
    recorded = await _camera_dates_async(conn, corrected) if corrected else {}
    for photo in photos:
        photo.update(_row_capture_times(photo, recorded))


def attach_capture_times(conn: sqlite3.Connection, rows: list[dict]) -> None:
    """Synchronous :func:`attach_capture_times_async` for export rows (plain dicts).

    An uncorrected row also gets ``past_corrections``: a file can still carry one, and only a
    library that had it may take it out.
    """
    corrected = [row['path'] for row in rows if row.get('date_manually_set')]
    recorded = camera_dates(conn, corrected) if corrected else {}
    past = _past_corrections_of(conn, [row['path'] for row in rows if not row.get('date_manually_set')])
    for row in rows:
        row.update(_row_capture_times(row, recorded), past_corrections=past.get(row['path'], []))


def _past_corrections_of(conn: sqlite3.Connection, paths: list[str]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    try:
        for path, date in select_in_chunks(
                conn, 'SELECT photo_path, corrected_date FROM photo_date_corrections WHERE photo_path IN ({placeholders})', paths):
            found.setdefault(path, []).append(date)
    except sqlite3.OperationalError as exc:
        if not _no_table(exc):
            raise
    return found


def _row_capture_times(row: Mapping[str, Any], recorded: Mapping[str, str | None]) -> dict[str, Any]:
    if 'date_manually_set' not in row:
        return dict(EMPTY)
    return capture_times(row.get('date_taken'), row['date_manually_set'], recorded.get(row['path']))
