"""Files on a network drive: which they are, and reading the next photos while the graphics card works."""

from __future__ import annotations

import ctypes
import functools
import logging
import os
import queue
import sys
import threading
from collections.abc import Callable, Collection, Iterator, Sequence
from io import FileIO

logger = logging.getLogger("facet.network_files")

MOUNTS_PATH = '/proc/mounts'
MOUNT_ESCAPES = (('\\040', ' '), ('\\011', '\t'), ('\\012', '\n'), ('\\134', '\\'))
SMB_FILESYSTEMS = frozenset({'cifs', 'smbfs', 'smb2', 'smb3'})
NETWORK_FILESYSTEMS = SMB_FILESYSTEMS | {'nfs', 'nfs4'}

WINDOWS_DRIVE_REMOTE = 4


def _unescape_mount_field(field: str) -> str:
    """A mount-table field with its octal escapes (space, tab, ...) restored."""
    for escape, character in MOUNT_ESCAPES:
        field = field.replace(escape, character)
    return field


def _iter_mount_points() -> Iterator[tuple[str, str]]:
    """``(mount point, filesystem type)`` for every mount this kernel reports.

    Yields nothing where the table cannot be read -- an unreadable ``/proc``, or
    any platform that has none -- which is what makes the caller's answer
    "unknown" rather than an error.
    """
    try:
        with open(MOUNTS_PATH) as mounts:
            lines = mounts.readlines()
    except OSError:
        return
    for line in lines:
        fields = line.split()
        if len(fields) >= 3:
            yield _unescape_mount_field(fields[1]), fields[2]


def _path_is_under(path: str, mount_point: str) -> bool:
    root = mount_point.rstrip(os.sep)
    return not root or path == root or path.startswith(root + os.sep)


def filesystem_type(path: str) -> str | None:
    """Filesystem type backing *path*, by longest-prefix mount point match.

    ``None`` when the mount table says nothing about it, so every caller must
    read "unknown" as "assume nothing" rather than as a problem.
    """
    target = os.path.abspath(path)
    matched_point, matched_type = '', None
    for point, filesystem in _iter_mount_points():
        if len(point) >= len(matched_point) and _path_is_under(target, point):
            matched_point, matched_type = point, filesystem
    return matched_type


def on_network_drive(folder: str) -> bool:
    """Whether ``folder`` is on an SMB or NFS drive; False when the system does not say."""
    if sys.platform != 'win32':
        return filesystem_type(folder) in NETWORK_FILESYSTEMS
    drive = os.path.splitdrive(os.path.abspath(folder))[0]
    if drive.startswith('\\\\') and drive[2] not in '?.':
        return True  # \\server\share: asking Windows would ask the server
    return ctypes.windll.kernel32.GetDriveTypeW(drive + '\\') == WINDOWS_DRIVE_REMOTE


class NetworkReadAhead:
    """Reads the next chunk's files from a network drive, so that the network is not idle meanwhile.

    A file is read once and then stays open until its photo is decoded: the decoder opens it again
    and gets it from the system's file cache. The open file is what keeps it there, because SMB
    gives up the cached data when the last handle is closed. Facet itself holds one block; the
    system may take the cache back at any time.

    While a file is open, Windows lets other programs write into it, but not rename, delete or
    replace it: a save by ExifTool fails and the photo stays as it was. Do not open it with
    ``FILE_SHARE_DELETE``. On an SMB drive ExifTool can then move the old file away, but cannot put
    the new one in its place, and the photo is gone.

    One daemon thread does all the work on the files, closing included, since any call to a drive
    that no longer answers may block. The scan only posts jobs to it, and waits for it at most
    ``CLOSE_JOIN_SECONDS`` at its end. Photos on a local drive never start the thread. A file that
    cannot be read is left to the decode, which reports it.
    """

    BLOCK_BYTES = 4 * 1024 ** 2
    MAX_BYTES = 1024 ** 3  # per chunk
    MAX_FILES = 256        # a Linux process may have 1024 files open
    MIN_AVAILABLE_BYTES = 2 * MAX_BYTES  # below this the system would drop the files unused
    CLOSE_JOIN_SECONDS = 2.0

    def __init__(self, available_bytes: Callable[[], int]):
        self._available_bytes = available_bytes
        self._jobs: queue.SimpleQueue[Callable[[], None] | None] = queue.SimpleQueue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._files: dict[str, FileIO] = {}  # only the thread touches it
        self._read_files = self._read_bytes = 0

    def read(self, paths: Sequence[str]) -> None:
        """A chunk is decoded: read ``paths``, the next one's, in their order."""
        folders = {folder for folder in {os.path.dirname(p) for p in paths} if on_network_drive(folder)}
        wanted = [p for p in paths if os.path.dirname(p) in folders]
        if wanted and self._thread is None:
            thread = threading.Thread(target=self._run, name='facet-network-read', daemon=True)
            try:
                thread.start()
            except RuntimeError:  # the system refused the thread
                return
            self._thread = thread
        self._stop = threading.Event()  # an earlier job may still wait for the drive with its own
        self._post(functools.partial(self._read, wanted, self._stop))

    def pause(self, chunk: Collection[str]) -> None:
        """A chunk starts: its own reads get the network, and files of photos outside it are closed."""
        self._stop.set()
        self._post(functools.partial(self._close_except, set(chunk)))

    def release(self, path: str) -> None:
        """The photo is decoded: close its file."""
        self._post(functools.partial(self._close_file, path))

    def close(self) -> None:
        """The scan ends: stop reading and close every file."""
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None:
            self._jobs.put(None)
            thread.join(self.CLOSE_JOIN_SECONDS)
            logger.info("Read ahead from the network drive: %d files, %.0f MB",
                        self._read_files, self._read_bytes / 1e6)

    def _post(self, job: Callable[[], None]) -> None:
        if self._thread is not None:
            self._jobs.put(job)

    def _run(self) -> None:
        try:
            for job in iter(self._jobs.get, None):
                job()
        finally:
            self._close_except(())

    def _read(self, paths: list[str], stop: threading.Event) -> None:
        self._close_except(())
        block = bytearray(self.BLOCK_BYTES)
        room = self.MAX_BYTES
        for path in paths[:self.MAX_FILES]:
            if stop.is_set() or self._available_bytes() < self.MIN_AVAILABLE_BYTES:
                return
            try:
                file = self._files[path] = open(path, 'rb', buffering=0)
                room -= os.fstat(file.fileno()).st_size
                if room < 0:
                    self._close_file(path)
                    return
                while not stop.is_set() and (count := file.readinto(block)):
                    self._read_bytes += count
                self._read_files += 1
            except (OSError, ValueError) as error:
                logger.debug("Not read ahead: %s (%s)", path, error)
                self._close_file(path)

    def _close_except(self, keep: Collection[str]) -> None:
        for path in [p for p in self._files if p not in keep]:
            self._close_file(path)

    def _close_file(self, path: str) -> None:
        file = self._files.pop(path, None)
        if file is not None:
            try:
                file.close()
            except OSError as error:
                logger.debug("Not closed cleanly: %s (%s)", path, error)
