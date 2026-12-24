"""
Watch mode: monitor scan directories and re-run incremental scans on changes.

Each settled batch of new or changed photos triggers a fresh `facet.py` scan
subprocess - that reuses the whole pipeline unchanged (incremental detection,
scan_runs bookkeeping, structured progress) and guarantees GPU/RAM are fully
released between scans. Photos are noticed by filesystem events, with the
optional `watchdog` package, and by listing the folders now and then: a network
drive accepts the watch but reports nothing written on another machine. Once a
complete scan has succeeded, the next scans look only into the folders with
changed photos.
"""

import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import suppress
from pathlib import Path

from utils.exit_codes import LIBRARY_LOCK_HELD_EXIT_CODE, SAVED_NOTHING_EXIT_CODE
from utils.image_loading import SCANNABLE_IMAGE_EXTENSIONS, WATCHABLE_IMAGE_EXTENSIONS

logger = logging.getLogger("facet.watcher")

# Derived from the shared extension table (see utils/image_loading.py) so watch
# mode and the scan collector cannot drift apart again — this list used to be a
# hard-coded copy that still omitted Canon .HIF.
WATCH_SUFFIXES = WATCHABLE_IMAGE_EXTENSIONS

MAX_CONSECUTIVE_FAILURES = 3
MAX_DEBOUNCE_WINDOWS = 4
WATCH_DEFERRED_PATHS_ENV = "FACET_WATCH_DEFERRED_PATHS"
WATCH_FOLDERS_ENV = "FACET_WATCH_FOLDERS"
WATCH_UNREAD_ENV = "FACET_WATCH_UNREAD"
# How long after a complete scan the next ones may look into the changed folders only.
# What no event or listing tells, such as a photo edited on another machine, waits as long.
COMPLETE_SCAN_SECONDS = 24 * 60 * 60
# A change-triggered watch scan that outlives this timeout is considered hung
# (a dead NFS handle, an uncovered decode deadlock): it is killed and counted as
# one failure, so the consecutive-failure give-up can fire instead of the
# watcher silently never returning from a scan. Killing the subprocess orphans
# its stay-open exiftool session (the parent held its watchdog timer), which
# sits idle on stdin until the process exits — bounded by the give-up at three
# strikes. The initial scan is exempt: a first watch over a large library, or an
# initial --force, legitimately runs for longer, and a killed initial scan is
# never retried — the rest of the library would wait for an unrelated file event.
WATCH_SCAN_TIMEOUT_SECONDS = 6 * 60 * 60
# _run_scan outcome for a scan skipped because another job holds the library lock.
_LIBRARY_BUSY = object()


def _size_and_date(path):
    try:
        found = os.stat(path)
    except OSError:
        return None
    return found.st_size, found.st_mtime_ns


class _PendingChanges:
    """Track when the batch began and when each path last changed."""

    def __init__(self):
        self._lock = threading.Lock()
        self._paths: dict[str, float] = {}
        # Size and date of each path at its last event or listing.
        self._looks: dict[str, tuple[int, int] | None] = {}
        self._first_event = 0.0
        self._last_event = 0.0

    def add(self, path):
        if os.path.splitext(path)[1].lower() not in WATCH_SUFFIXES:
            return
        look = _size_and_date(path)
        with self._lock:
            now = time.monotonic()
            if not self._paths:
                self._first_event = now
            self._paths[path] = now
            self._looks[path] = look
            self._last_event = now

    def date_set(self, path):
        """A copy ends with this: look again at a path that waits, but queue no other."""
        with self._lock:
            if path not in self._paths:
                return
        self.add(path)

    def take_if_settled(self, debounce_seconds):
        """Drain quiet paths, even when other paths keep receiving events."""
        with self._lock:
            if not self._paths:
                return None
            now = time.monotonic()
            if now - self._last_event >= debounce_seconds:
                paths = set(self._paths)
                self._paths.clear()
                return paths
            if now - self._first_event < MAX_DEBOUNCE_WINDOWS * debounce_seconds:
                return None
            paths = {path for path, changed in self._paths.items() if now - changed >= debounce_seconds}
            if paths:
                for path in paths:
                    del self._paths[path]
                self._first_event = min(self._paths.values())
            return paths or None

    def with_looks(self, paths):
        """Map ``paths``, just taken, to their size and date at the last event or listing."""
        with self._lock:
            return {path: self._looks.get(path) if path in self._paths else self._looks.pop(path, None)
                    for path in paths}

    def waiting(self):
        """Every path that has not been handed to a scan yet."""
        with self._lock:
            return set(self._paths)


def _read_manifest(name):
    """The paths the watcher wrote to the file that the environment variable ``name`` points to, or None."""
    manifest = os.environ.get(name)
    return json.loads(Path(manifest).read_text(encoding="utf-8")) if manifest else None


def read_deferred_watch_paths():
    """Read the watcher's snapshot of files that wait for a later scan."""
    paths = set()
    for path in _read_manifest(WATCH_DEFERRED_PATHS_ENV) or ():
        with suppress(RuntimeError):  # Python < 3.13: a link that leads back to itself, which no scan reads
            paths.add(str(Path(path).resolve()))
    return paths


def read_watch_folders():
    """The only folders this scan has to look into, or None for all."""
    return _read_manifest(WATCH_FOLDERS_ENV)


def report_unread_folders(folders):
    """Tell the watcher, when it started this scan, which folders could not be read."""
    report = os.environ.get(WATCH_UNREAD_ENV)
    if report and folders:
        Path(report).write_text(json.dumps(folders), encoding="utf-8")


def _start_observer(pending):
    """A running watchdog observer without any folder yet, and the handler that queues what it reports."""
    from watchdog.events import FileSystemEventHandler
    from watchdog.observers import Observer

    class _Handler(FileSystemEventHandler):
        def on_created(self, event):
            if not event.is_directory:
                pending.add(event.src_path)

        def on_moved(self, event):
            if not event.is_directory:
                pending.add(event.dest_path)

        def on_modified(self, event):
            if not event.is_directory:
                pending.add(event.src_path)

        def on_attrib(self, event):  # Since watchdog 7; part of on_modified before.
            if not event.is_directory:
                pending.date_set(event.src_path)

    # Start the dispatcher empty. Scheduling on a running dispatcher starts
    # just that root's emitter, so a missing root cannot discard healthy watches.
    observer = Observer()
    observer.start()
    return observer, _Handler()


class _FolderListing:
    """Lists the folders and queues the photos no event reported, as on a network drive."""

    def __init__(self, directories, list_photos, poll_seconds, pending):
        self._directories = directories
        self._list_photos = list_photos
        self._poll_seconds = poll_seconds
        self._pending = pending
        # Every photo listed or about to be scanned. One that a listing does not show
        # stays in: a mount that goes away and comes back must not look like a library
        # full of new photos. Only a photo that is gone when its scan is due, when that
        # scan is over, or at a later scan or listing up to the first regular one, is
        # taken out, to be new again when it returns.
        self._known: set[str] = set()
        self.due_at = 0.0
        self.unreadable = False  # Whether the last look could not read one of the directories.

    def look(self, queue_new=True, batch=(), folders=None):
        """Queue what is new and forget what is gone of ``batch``; False when no directory could be read.

        With ``folders``, those that hold ``batch``, nothing else is listed, and the next regular listing stays due.
        """
        photos, unreadable, *_ = self._list_photos(self._directories, folders)
        self.unreadable = bool(unreadable)
        waiting = {os.path.normcase(path) for path in self._pending.waiting()}
        gone = {os.path.normcase(path) for path in batch}
        for path in map(str, photos):
            key = os.path.normcase(path)
            gone.discard(key)
            if key in self._known:
                continue
            self._known.add(key)
            if queue_new and key not in waiting:
                self._pending.add(path)
        self._known -= gone
        if folders is None:
            self.due_at = time.monotonic() + self._poll_seconds
        return len(unreadable) < len(self._directories)

    def shows(self, batch, folders):
        """List the folders right before a scan of ``batch``; False when they show none of it."""
        self.look(batch=batch, folders=folders)
        return any(os.path.normcase(path) in self._known for path in batch)

    def knows_photos_in(self, folders):
        """Whether a photo listed before lies in one of ``folders`` or below it."""
        below = tuple(os.path.join(os.path.normcase(folder), "") for folder in folders)
        return any(path.startswith(below) for path in self._known)

    def remember(self, batch):
        self._known.update(map(os.path.normcase, batch))

    def forget(self, path):
        self._known.discard(os.path.normcase(path))


def _has_scannable_path(paths):
    """Return True if any path's extension is one the scan collector decodes.

    ``WATCH_SUFFIXES`` deliberately observes every HEIF container regardless of
    whether this install can decode one, so a library that gains pillow-heif
    later still sees files it already holds (see WATCHABLE_IMAGE_EXTENSIONS).
    But the rescan subprocess derives its own list from
    SCANNABLE_IMAGE_EXTENSIONS, which drops HEIF entirely without pillow-heif
    -- so a batch made up only of paths that scan provably cannot collect
    would spawn a scan for nothing, every debounce window, forever.
    """
    return any(os.path.splitext(path)[1].lower() in SCANNABLE_IMAGE_EXTENSIONS for path in paths)


def _build_scan_command(directories, db_path, config_path, extra_scan_args=None):
    facet_script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'facet.py')
    cmd = [sys.executable, facet_script, *directories, '--db', db_path]
    if config_path:
        cmd += ['--config', config_path]
    # The modifier flags the user started --watch with ride along: a watched
    # scan that quietly ignored them broke a promise nobody could see.
    if extra_scan_args:
        cmd += list(extra_scan_args)
    return cmd


def run_watch_loop(directories, db_path, config_path=None, debounce_seconds=30,
                   initial_scan=True, extra_scan_args=None, initial_scan_args=None,
                   list_photos=None, poll_seconds=0, library_job=lambda: None):
    """Re-scan whenever directory contents settle, until Ctrl+C or a give-up.

    Returns True when the user stopped watching (Ctrl+C) and False when
    MAX_CONSECUTIVE_FAILURES consecutive scans failed or nothing is left to
    watch, so the caller can exit non-zero on the give-up.

    Args:
        directories: Directories to watch (recursive), resolved like the scan
            resolves them, so events and listings spell a path the same way
        db_path: Database path passed through to scans
        config_path: Optional scoring config path passed through to scans
        debounce_seconds: Quiet period required before a scan fires
        initial_scan: Run one incremental scan immediately on startup
        extra_scan_args: Scan modifier flags (``--single-pass`` and friends)
            forwarded verbatim to every scan this loop spawns
        initial_scan_args: Flags added to the initial scan only, after
            ``extra_scan_args`` -- ``--force``, which would otherwise re-score
            the whole library on every change
        list_photos: The scan's own listing: a function of ``directories``
            and the only folders to look into, or None for all, that returns
            ``(files, unreadable directories, ...)`` like ``facet._gather_scan_files``
        poll_seconds: How often to list; 0 relies on filesystem events alone
        library_job: Returns a sentence on the job that holds the library lock,
            or None when it is free
    """
    pending = _PendingChanges()
    listing = _FolderListing(directories, list_photos, poll_seconds, pending) if poll_seconds else None

    try:
        observer, handler = _start_observer(pending)
    except ImportError:
        if not poll_seconds:
            logger.error("Watch mode requires the optional 'watchdog' package: pip install watchdog")
            raise SystemExit(1)
        observer = None
        logger.warning("Looking for new photos every %ds only: change events need the optional "
                       "'watchdog' package (pip install watchdog)", poll_seconds)
    instead = (f"looking for new photos there every {poll_seconds}s instead" if poll_seconds
               else "restart watch mode to monitor it again")
    active_watches = {}
    # The photos of the current scan, and those scanned since the last regular listing,
    # with the size and date they had when they were taken.
    batch: dict[str, tuple[int, int] | None] = {}
    scanned: dict[str, tuple[int, int] | None] = {}
    # Until then, the last complete scan vouches for all but the changed folders. Without
    # the listing none does: nothing else finds a photo whose event was lost.
    complete_until = 0.0

    def _unchanged(photos):
        """Those of ``photos`` that are as they were. One with another size or date waits again, as
        no event tells that a copy goes on; one that is gone is new again when a listing shows it."""
        same = {}
        for path, look in photos.items():
            now = _size_and_date(path)
            if now is None and listing:
                listing.forget(path)
            elif now is None or now == look:
                same[path] = look
            else:
                pending.add(path)
        return same

    def _can_notice_photos() -> bool:
        """Report each watch that was lost; False when neither a watch nor the listing is left."""
        for directory, emitter in list(active_watches.items()):
            if not observer.is_alive() or not emitter.is_alive():
                del active_watches[directory]
                logger.warning("Lost watch for %s; %s.", directory, instead)
        if active_watches or listing:
            return True
        logger.error("Stopping watch mode: no live directory watches remain.")
        return False

    cmd = _build_scan_command(directories, db_path, config_path, extra_scan_args)
    initial_cmd = cmd + list(initial_scan_args or ())

    def _run_scan(reason=None, scan_cmd=cmd, timeout=WATCH_SCAN_TIMEOUT_SECONDS):
        nonlocal batch, scanned, complete_until
        started, folders = time.monotonic(), None
        job = library_job()
        if job:
            logger.warning("Scan skipped: %s Retrying after one debounce interval.", job)
            return _LIBRARY_BUSY
        if batch:
            batch = _unchanged(batch)
            if not batch:
                return None
            # Whole folders, because a scan pairs a RAW with the JPEG beside it.
            if started < complete_until:
                folders = sorted({os.path.dirname(path) for path in batch})
            # What arrived since the last listing may still be being copied: it has to
            # wait, like all that waits already, and the scan is told to leave it out.
            if listing:
                if not listing.shows(batch, folders):
                    logger.info("Scan skipped: a scan would not read the %d changed file(s), "
                                "because of the scanning settings or because they are gone.", len(batch))
                    return None
                # A copy may have gone on while the folders were listed.
                batch = _unchanged(batch)
                if not batch:
                    return None
        # The copy of a photo scanned before may have gone on since: then it waits as well.
        scanned = _unchanged({path: look for path, look in scanned.items() if path not in batch})
        unread = []
        logger.info("Starting scan (%s, %s)...", reason or f"{len(batch)} changed files",
                    "all folders" if folders is None else f"looking into {len(folders)} folder(s)")
        manifests = {WATCH_DEFERRED_PATHS_ENV: [os.path.abspath(path) for path in pending.waiting()],
                     WATCH_FOLDERS_ENV: folders}
        try:
            # Files avoid the size limit of a command line on large imports.
            with tempfile.TemporaryDirectory(prefix="facet-watch-") as directory:
                env = dict(os.environ)
                for name, paths in manifests.items():
                    if paths:
                        manifest = Path(directory) / f"{name}.json"
                        manifest.write_text(json.dumps(paths), encoding="utf-8")
                        env[name] = str(manifest)
                report = Path(directory) / f"{WATCH_UNREAD_ENV}.json"
                env[WATCH_UNREAD_ENV] = str(report)
                result = subprocess.run(scan_cmd, timeout=timeout, env=env)
                if result.returncode == 0 and report.exists():
                    unread = json.loads(report.read_text(encoding="utf-8"))
        except subprocess.TimeoutExpired:
            complete_until = 0.0
            logger.warning("Scan hung past the %d s watch timeout and was killed; "
                           "counting it as a failure.", WATCH_SCAN_TIMEOUT_SECONDS)
            return False
        except OSError as exc:
            complete_until = 0.0
            logger.warning("Could not start scan: %s", exc)
            return False
        if result.returncode != LIBRARY_LOCK_HELD_EXIT_CODE:
            # Photos of a folder the scan could not read are known to the listing, but not to the library.
            if result.returncode != 0 or not listing or listing.unreadable or listing.knows_photos_in(unread):
                complete_until = 0.0
            elif folders is None:
                complete_until = started + COMPLETE_SCAN_SECONDS
        if result.returncode in (0, SAVED_NOTHING_EXIT_CODE):
            same = _unchanged(batch)
            if listing:
                scanned.update(same)
        if result.returncode == 0:
            logger.info("Scan finished.")
            return True
        if result.returncode == SAVED_NOTHING_EXIT_CODE:
            # Neither a success nor a crash: the failure counter is left exactly as it was, so a
            # 4 between real crashes neither hides the streak nor adds to it.
            logger.warning("Scan saved 0 photos (exit code %d); see the scan log for the cause. "
                           "Watching continues.", result.returncode)
            return None
        if result.returncode == LIBRARY_LOCK_HELD_EXIT_CODE:
            # Another job holds the library lock: transient by definition, so a busy
            # stretch must not accumulate toward giving up. The caller schedules
            # another scan without waiting for more filesystem events.
            logger.warning("Scan skipped: the library lock is held by another job (exit code %d). "
                           "Retrying after one debounce interval.", result.returncode)
            return _LIBRARY_BUSY
        logger.warning("Scan exited with code %d", result.returncode)
        return False

    consecutive_failures = 0
    gave_up = False
    initial_retry_at: float | None = None
    retry_at: float | None = None
    try:
        for directory in dict.fromkeys(directories if observer is not None else ()):
            try:
                watch = observer.schedule(handler, directory, recursive=True)
            except OSError as exc:
                if poll_seconds:
                    logger.warning("Cannot watch %s (%s); %s.", directory, exc, instead)
                else:
                    logger.error("Cannot watch %s: %s", directory, exc)
            else:
                # Keep the emitter itself. The dispatch thread can outlive every emitter
                # and a path can reappear without resurrecting the old watch.
                active_watches[directory] = next(e for e in observer.emitters if e.watch == watch)
        if not _can_notice_photos():
            return False
        logger.info("Watching %d of %d directories%s", len(active_watches), len(set(directories)),
                    f" for change events, looking for new photos in all of them every {poll_seconds}s"
                    if listing else "")
        # Before the initial scan, so that what arrives during it is noticed.
        if listing and not listing.look(queue_new=False):
            logger.error("Stopping watch mode: none of the directories can be read.")
            return False
        if initial_scan:
            # A failing initial scan counts as the streak's first failure, so a
            # broken install cannot watch forever while every scan crashes. It is
            # retried with its own flags, like a busy one, so a failed --force is
            # not silently replaced by incremental scans.
            outcome = _run_scan('initial', initial_cmd, timeout=None)
            if outcome is _LIBRARY_BUSY:
                initial_retry_at = time.monotonic() + debounce_seconds
            elif outcome is False:
                consecutive_failures = 1
                initial_retry_at = time.monotonic() + debounce_seconds
        logger.info("Watch mode active - scanning after %ds of quiet or after %ds with settled files "
                    "(Ctrl+C to stop)", debounce_seconds, MAX_DEBOUNCE_WINDOWS * debounce_seconds)
        while True:
            time.sleep(1)
            if not _can_notice_photos():
                gave_up = True
                break
            if listing and time.monotonic() >= listing.due_at:
                listing.look()
                if listing.unreadable:
                    # A photo it holds may be known to the listing, but not to the library.
                    complete_until = 0.0
                # A copy that paused during its scan may have gone on since.
                _unchanged(scanned)
                scanned.clear()
            retrying_initial = initial_retry_at is not None
            if retrying_initial:
                if time.monotonic() < initial_retry_at:
                    continue
                outcome = _run_scan('initial retry', initial_cmd, timeout=None)
                if outcome is _LIBRARY_BUSY:
                    initial_retry_at = time.monotonic() + debounce_seconds
                    continue
                initial_retry_at = None
                # Do not drain events queued during the initial scan: those
                # still need an incremental scan after the initial attempt.
            elif retry_at is not None:
                if time.monotonic() < retry_at:
                    continue
                outcome = _run_scan('change-triggered retry')
                retry_at = None
                if outcome is _LIBRARY_BUSY:
                    retry_at = time.monotonic() + debounce_seconds
                    continue
            else:
                batch = pending.with_looks(pending.take_if_settled(debounce_seconds) or ())
                if not batch:
                    continue
                if listing:
                    listing.remember(batch)
                if not _has_scannable_path(batch):
                    logger.info(
                        "Skipping scan: %d changed file(s) have no extension this "
                        "install can decode (likely HEIF without pillow-heif)",
                        len(batch),
                    )
                    continue
                outcome = _run_scan()
                if outcome is _LIBRARY_BUSY:
                    retry_at = time.monotonic() + debounce_seconds
                    continue
            if outcome is None:
                continue
            if outcome:
                consecutive_failures = 0
            else:
                consecutive_failures += 1
                if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                    logger.error(
                        "Stopping watch mode: %d consecutive scans failed. Fix the "
                        "underlying error and restart.", consecutive_failures)
                    gave_up = True
                    break
                delay = debounce_seconds * 2 ** (consecutive_failures - 1)
                if retrying_initial:
                    initial_retry_at = time.monotonic() + delay
                else:
                    retry_at = time.monotonic() + delay
                logger.info("Retrying the scan in %ds", delay)
    except KeyboardInterrupt:
        logger.info("Watch mode stopped.")
    finally:
        if observer is not None:
            observer.stop()
            observer.join(timeout=5)
    return not gave_up
