"""Why a write to the library failed, in one sentence for the person who runs Facet."""

import logging
import shutil
import sqlite3
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

logger = logging.getLogger("facet.db")

# SQLite's words, because Python 3.10 has no error code on the exception. "database table is locked" and
# "database schema is locked" are a conflict inside this process, which waiting does not clear, and stay out.
BUSY_MESSAGES = ('database is locked', 'database is busy')
_FULL = 'database or disk is full'
_CANNOT_OPEN = 'unable to open database file'
_NOT_WRITABLE = ('readonly database', _CANNOT_OPEN)


class ViewerExportError(ValueError):
    """A viewer export that Facet refuses on purpose; the message tells the person who runs it why."""


class ViewerExportDamagedError(ViewerExportError, sqlite3.DatabaseError):
    """The viewer database, or its private copy, fails SQLite's integrity check."""


class ViewerExportIntegrityError(ViewerExportError, sqlite3.IntegrityError):
    """The export would hold rows whose parent is missing."""


def _is_missing(folder: Path) -> bool:
    try:
        folder.stat()
    except (FileNotFoundError, NotADirectoryError):
        return True
    except OSError:  # it exists, but this account may not look at it
        pass
    return False


def is_disk_full(ex: sqlite3.Error) -> bool:
    return _FULL in str(ex)


def database_problem(ex: sqlite3.Error, db_path, space_needed: int | None = None) -> str | None:
    """What to do about ``ex``, or None when it is not a locked, full or read-only database.

    ``space_needed`` is the free space in bytes that the job needs beside the database, if known.
    """
    reason = str(ex)
    if any(words in reason for words in BUSY_MESSAGES):
        return (f"another program is using {db_path}, for example an open Facet viewer. Close it, then "
                "run the same command again to continue: finished steps are kept.")
    if is_disk_full(ex):
        free = shutil.disk_usage(Path(db_path).resolve().parent).free
        needed = f"{space_needed / 1e9:.1f} GB must be free there, " if space_needed is not None else ''
        return (f"no space left on the disk for {db_path}: {needed}{free / 1e9:.1f} GB is free. Free some "
                "space and start again: finished steps are kept and it goes on from there.")
    folder = Path(db_path).resolve().parent
    if _CANNOT_OPEN in reason and _is_missing(folder):
        return f"the folder {folder} does not exist. Correct the path of the database and run the same command again."
    if any(words in reason for words in _NOT_WRITABLE):
        return (f"{db_path} cannot be written ({reason}). Give your account write access to the file "
                "and its folder, then run the same command again.")
    return None


@contextmanager
def exit_on_database_problem(db_path, space_needed: int | None = None) -> Iterator[None]:
    """End the command with one sentence and exit code 1 instead of a traceback."""
    try:
        yield
    except sqlite3.OperationalError as ex:
        problem = database_problem(ex, db_path, space_needed)
        if problem is None:
            raise
        logger.error("Stopped: %s", problem)
        sys.exit(1)
