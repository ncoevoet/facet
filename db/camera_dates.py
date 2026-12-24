"""The camera's own capture time, kept beside a hand-corrected ``photos.date_taken``.

``photos.date_taken`` is the effective capture time: the camera's (file) value, or the
user's correction once ``date_manually_set`` is 1 (``POST /api/photos/capture_date/apply``).
A correction overwrites it, so the camera's value is copied into the
``photo_camera_dates`` side table first. Correcting a corrected photo again never
rewrites it; "use file date" (``DELETE /api/photo/capture_date``) refreshes it from
the file, and a rescan fills it (never replaces it) for a corrected photo that has no
row yet.

The file's date is not always the camera's: "Write metadata to file" may have put a
correction there. ``photo_date_corrections`` lists the corrections a photo had (a trigger
on ``photos`` fills it), and no date in that list is ever recorded as a camera time. A
rescan or a refresh of an uncorrected photo that reads one stores the recorded camera time
instead (:func:`dates_after_reset`). Corrections made before that table existed are
unknown, except the one a photo still had.

Readers load both tables with :func:`capture_records` and resolve a row with
:func:`row_capture_times`:

* not corrected: camera time = ``date_taken``, no correction;
* corrected: camera time = the side-table value (``None`` when the photo was corrected
  before this table existed and has not been rescanned since, or the camera wrote no
  time), correction = corrected - camera.

A row whose ``date_manually_set`` is 0 still counts as corrected when its ``date_taken`` is
a past correction that came back from the file (:meth:`CaptureRecords.corrected`).

All values are local walltimes; the zone is unknown, so the correction is plain walltime
arithmetic. The correction is derived on read, never stored, so an organization-history
undo or redo of ``date_taken`` can never leave a stale one behind.
"""
import sqlite3
from typing import Any, Iterable, Mapping, NamedTuple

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
    those are recorded (a re-correction keeps the first recorded value). A photo without a
    date never empties a record: "Use file date" on a file that lost its date leaves both.
    """
    uncorrected = [{'path': row['path'], 'date': row['date_taken']} for row in rows if not row['date_manually_set']]
    conn.executemany(UPSERT_SQL, [values for values in uncorrected if values['date'] is not None])
    conn.executemany('INSERT OR IGNORE INTO photo_camera_dates (photo_path, camera_date) VALUES (:path, :date)',
                     [values for values in uncorrected if values['date'] is None])


def set_camera_date(conn: sqlite3.Connection, path: str, camera_date: str | None) -> None:
    """Record ``camera_date`` as the file's own time (after a re-read of the file), unless it is a past correction."""
    conn.execute(UPSERT_SQL, {'path': path, 'date': camera_date})


def dates_after_reset(conn: sqlite3.Connection, file_dates: Mapping[str, str | None]) -> dict[str, str | None]:
    """``{path: capture time}`` for the uncorrected photos that must not take the date in their file.

    ``file_dates`` maps each path to the date its file holds. When that is a correction the
    photo had, the camera time recorded before the first correction is the better answer. A
    path that is not returned takes the file's date.
    """
    return {path: camera for path, corrected, camera in _read(conn, _RESET_SQL, list(file_dates))
            if file_dates[path] == corrected}


def date_after_reset(conn: sqlite3.Connection, path: str, file_date: str | None) -> str | None:
    """:func:`dates_after_reset` for one photo (call it once ``photos`` no longer has the correction)."""
    return dates_after_reset(conn, {path: file_date}).get(path, file_date)


def fill_camera_dates(conn: sqlite3.Connection, scanned: Iterable[tuple[str, str | None]]) -> None:
    """Fill the camera time of corrected photos from a rescan's ``(path, date_taken)`` pairs.

    A photo corrected before this table existed has no camera row; the scan read the
    file's own time, so it is recorded. Rows already recorded are left alone, and an
    uncorrected photo gets none (its ``date_taken`` is the camera time).
    """
    conn.executemany(FILL_SQL, [{'path': path, 'date': date} for path, date in scanned if date is not None])


def capture_times(date_taken: str | None, corrected: Any, recorded: str | None) -> dict[str, Any]:
    """``{date_taken_camera, time_correction, time_correction_seconds}`` for one photo (module docstring)."""
    if not corrected:
        return {'date_taken_camera': date_taken, 'time_correction': None, 'time_correction_seconds': None}
    seconds = time_correction_seconds(recorded, date_taken)
    return {'date_taken_camera': recorded,
            'time_correction': None if seconds is None else format_time_correction(seconds),
            'time_correction_seconds': seconds}


class CaptureRecords(NamedTuple):
    """What the two side tables say about some photos."""
    camera: dict[str, str | None]
    past: set[tuple[str, str]]

    def corrected(self, row: Mapping[str, Any]) -> bool:
        """True when ``date_taken`` is a hand correction rather than the camera's time.

        An uncorrected row can carry one: "Write metadata to file" put it in the file and a
        scan read it back. A date equal to the recorded camera time is the camera's, even if
        the photo was once corrected to it.
        """
        if row['date_manually_set']:
            return True
        path, date = row['path'], row.get('date_taken')
        return (path, date) in self.past and (path not in self.camera or self.camera[path] != date)


def row_capture_times(row: Mapping[str, Any], records: CaptureRecords) -> dict[str, Any]:
    """:func:`capture_times` of a photo row, from the :func:`capture_records` it was among."""
    return capture_times(row.get('date_taken'), records.corrected(row), records.camera.get(row['path']))


_CAMERA_SQL = 'SELECT photo_path, camera_date FROM photo_camera_dates WHERE photo_path IN ({})'
_PAST_SQL = 'SELECT photo_path, corrected_date FROM photo_date_corrections WHERE photo_path IN ({})'
_RESET_SQL = ('SELECT past.photo_path, past.corrected_date, camera.camera_date FROM photo_date_corrections past '
              'JOIN photo_camera_dates camera ON camera.photo_path = past.photo_path WHERE past.photo_path IN ({})')


def _chunks(sql: str, paths: list[str]) -> Iterable[tuple[str, list[str]]]:
    for start in range(0, len(paths), _IN_CHUNK):
        chunk = paths[start:start + _IN_CHUNK]
        yield sql.format(','.join('?' * len(chunk))), chunk


def _read(conn: sqlite3.Connection, sql: str, paths: list[str]) -> list[tuple]:
    rows: list[tuple] = []
    for query, chunk in _chunks(sql, paths):
        try:
            rows += [tuple(row) for row in conn.execute(query, chunk)]
        except sqlite3.OperationalError as exc:
            if _no_table(exc):
                return []
            raise
    return rows


async def _read_async(conn, sql: str, paths: list[str]) -> list[tuple]:
    rows: list[tuple] = []
    for query, chunk in _chunks(sql, paths):
        try:
            cur = await conn.execute(query, chunk)
        except sqlite3.OperationalError as exc:
            if _no_table(exc):
                return []
            raise
        rows += [tuple(row) for row in await cur.fetchall()]
        await cur.close()
    return rows


def camera_dates(conn: sqlite3.Connection, paths: list[str]) -> dict[str, str | None]:
    """``{path: camera_date}`` for the paths with a recorded camera time."""
    return dict(_read(conn, _CAMERA_SQL, paths))


def _uncorrected_paths(rows: Iterable[Mapping[str, Any]]) -> list[str]:
    return [row['path'] for row in rows if not row['date_manually_set']]


def _recorded_paths(rows: Iterable[Mapping[str, Any]], past: set[tuple[str, str]]) -> list[str]:
    """The rows whose camera time is not simply their ``date_taken``."""
    return [row['path'] for row in rows
            if row['date_manually_set'] or (row['path'], row.get('date_taken')) in past]


def capture_records(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> CaptureRecords:
    """Read what :func:`row_capture_times` needs for ``rows`` (``path``, ``date_taken``, ``date_manually_set``)."""
    past = set(_read(conn, _PAST_SQL, _uncorrected_paths(rows)))
    return CaptureRecords(dict(_read(conn, _CAMERA_SQL, _recorded_paths(rows, past))), past)


async def _capture_records_async(conn, rows: list[dict[str, Any]]) -> CaptureRecords:
    past = set(await _read_async(conn, _PAST_SQL, _uncorrected_paths(rows)))
    return CaptureRecords(dict(await _read_async(conn, _CAMERA_SQL, _recorded_paths(rows, past))), past)


async def attach_capture_times_async(conn, photos: list[dict]) -> None:
    """Set ``date_taken_camera``, ``time_correction`` and ``time_correction_seconds`` on each photo row.

    A row without ``date_manually_set`` (a feed that does not select it, or a database
    without the column) gets all three null: whether ``date_taken`` is the camera's
    time is unknown there. A page costs one indexed read of the past corrections, and a
    second one only when it holds a corrected photo.
    """
    known = [photo for photo in photos if 'date_manually_set' in photo]
    records = await _capture_records_async(conn, known)
    for photo in photos:
        photo.update(row_capture_times(photo, records) if 'date_manually_set' in photo else EMPTY)


def attach_capture_times(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> None:
    """Synchronous :func:`attach_capture_times_async` for export rows, which all have ``date_manually_set``.

    A row also gets ``past_corrections``, a corrected one too: a file can still carry one, and
    only a library that had it may take it out.
    """
    paths = [row['path'] for row in rows]
    past = _read(conn, _PAST_SQL, paths)
    records = CaptureRecords(camera_dates(conn, paths), set(past))
    by_path: dict[str, list[str]] = {}
    for path, date in past:
        by_path.setdefault(path, []).append(date)
    for row in rows:
        row.update(row_capture_times(row, records), past_corrections=by_path.get(row['path'], []))
