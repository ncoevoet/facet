"""The manual locations a photo had and no longer has (``photo_past_locations``).

A trigger on ``photos`` fills the table when a manual location is replaced, reset or undone. An
export wrote such a location to the sidecar, and may take it out again only if this library had it.
A location set before the table existed is recorded when it changes. One undone before that is
unknown, and so is its sidecar's, which has no ``facet:GPSWritten`` either.
"""
import sqlite3
from typing import Any

from db.camera_dates import _read

_SQL = 'SELECT photo_path, latitude, longitude FROM photo_past_locations WHERE photo_path IN ({})'


def attach_past_locations(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> None:
    """Set ``past_locations`` on each export row: ``(latitude, longitude)`` pairs, both ``None`` for a clear."""
    by_path: dict[str, list[tuple[float | None, float | None]]] = {}
    for path, latitude, longitude in _read(conn, _SQL, [row['path'] for row in rows]):
        by_path.setdefault(path, []).append((latitude, longitude))
    for row in rows:
        row['past_locations'] = by_path.get(row['path'], [])
