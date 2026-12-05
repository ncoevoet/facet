"""
Watch mode: monitor scan directories and re-run incremental scans on changes.

Each settled batch of filesystem events triggers a fresh `facet.py` scan
subprocess - that reuses the whole pipeline unchanged (incremental detection,
scan_runs bookkeeping, structured progress) and guarantees GPU/RAM are fully
released between scans. Requires the optional `watchdog` package.
"""

import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
import time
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


class _PendingChanges:
    """Track when the batch began and when each path last changed."""

    def __init__(self):
        self._lock = threading.Lock()
        self._paths: dict[str, float] = {}
        self._first_event = 0.0
        self._last_event = 0.0

    def add(self, path):
        if os.path.splitext(path)[1].lower() not in WATCH_SUFFIXES:
            return
        with self._lock:
            now = time.monotonic()
            if not self._paths:
                self._first_event = now
            self._paths[path] = now
            self._last_event = now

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

    def unsettled_paths(self, debounce_seconds):
        """Snapshot paths the next subprocess should defer to a later scan."""
        with self._lock:
            now = time.monotonic()
            return [os.path.abspath(path) for path, changed in self._paths.items()
                    if now - changed < debounce_seconds]


def read_deferred_watch_paths():
    """Read the watcher's snapshot of files still receiving change events."""
    manifest = os.environ.get(WATCH_DEFERRED_PATHS_ENV)
    if not manifest:
        return set()
    return {str(Path(path).resolve()) for path in json.loads(Path(manifest).read_text(encoding="utf-8"))}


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
                   initial_scan=True, extra_scan_args=None, initial_scan_args=None):
    """Re-scan whenever directory contents settle, until Ctrl+C or a give-up.

    Returns True when the user stopped watching (Ctrl+C) and False when
    MAX_CONSECUTIVE_FAILURES consecutive scans failed or no directory watch
    remains live, so the caller can exit non-zero on the give-up.

    Args:
        directories: Directories to watch (recursive)
        db_path: Database path passed through to scans
        config_path: Optional scoring config path passed through to scans
        debounce_seconds: Quiet period required before a scan fires
        initial_scan: Run one incremental scan immediately on startup
        extra_scan_args: Scan modifier flags (``--single-pass`` and friends)
            forwarded verbatim to every scan this loop spawns
        initial_scan_args: Flags added to the initial scan only, after
            ``extra_scan_args`` -- ``--force``, which would otherwise re-score
            the whole library on every change
    """
    try:
        from watchdog.observers import Observer
        from watchdog.observers.polling import PollingObserver
        from watchdog.events import FileSystemEventHandler
    except ImportError:
        logger.error("Watch mode requires the optional 'watchdog' package: pip install watchdog")
        raise SystemExit(1)

    pending = _PendingChanges()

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

    # Start the dispatcher empty. Scheduling on a running dispatcher starts
    # just that root's emitter, so a missing root cannot discard healthy watches.
    backends = {}
    active_watches = {}

    def _watch_root(observer_cls, directory: str):
        if observer_cls not in backends:
            try:
                observer = observer_cls()
                observer.start()
            except OSError as exc:
                backends[observer_cls] = exc
            else:
                backends[observer_cls] = observer
        observer = backends[observer_cls]
        if isinstance(observer, OSError):
            raise observer
        watch = observer.schedule(_Handler(), directory, recursive=True)
        # Keep the emitter itself. The dispatch thread can outlive every emitter
        # and a path can reappear without resurrecting the old watch.
        emitter = next(e for e in observer.emitters if e.watch == watch)
        return observer, emitter

    def _has_live_watches() -> bool:
        for directory, (observer, emitter) in list(active_watches.items()):
            if not observer.is_alive() or not emitter.is_alive():
                del active_watches[directory]
                logger.warning("Lost watch for %s; restart watch mode to monitor it again.", directory)
        if active_watches:
            return True
        logger.error("Stopping watch mode: no live directory watches remain.")
        return False

    cmd = _build_scan_command(directories, db_path, config_path, extra_scan_args)
    initial_cmd = cmd + list(initial_scan_args or ())

    def _run_scan(reason, scan_cmd=cmd, timeout=WATCH_SCAN_TIMEOUT_SECONDS):
        logger.info("Starting scan (%s)...", reason)
        try:
            deferred = pending.unsettled_paths(debounce_seconds) if timeout is not None else []
            if deferred:
                # A manifest avoids command-line size limits on large imports.
                with tempfile.TemporaryDirectory(prefix="facet-watch-") as directory:
                    manifest = Path(directory) / "deferred.json"
                    manifest.write_text(json.dumps(deferred), encoding="utf-8")
                    env = {**os.environ, WATCH_DEFERRED_PATHS_ENV: str(manifest)}
                    result = subprocess.run(scan_cmd, timeout=timeout, env=env)
            else:
                result = subprocess.run(scan_cmd, timeout=timeout)
        except subprocess.TimeoutExpired:
            logger.warning("Scan hung past the %d s watch timeout and was killed; "
                           "counting it as a failure.", WATCH_SCAN_TIMEOUT_SECONDS)
            return False
        except OSError as exc:
            logger.warning("Could not start scan: %s", exc)
            return False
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
        for directory in dict.fromkeys(directories):
            try:
                active_watches[directory] = _watch_root(Observer, directory)
            except OSError as exc:
                logger.warning("Native observer failed for %s (%s), falling back to polling", directory, exc)
                try:
                    active_watches[directory] = _watch_root(PollingObserver, directory)
                except OSError as poll_exc:
                    logger.error("Cannot watch %s: %s", directory, poll_exc)
        if not _has_live_watches():
            return False
        logger.info("Watching %d of %d directories", len(active_watches), len(set(directories)))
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
            if not _has_live_watches():
                gave_up = True
                break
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
                batch = pending.take_if_settled(debounce_seconds)
                if not batch:
                    continue
                if not _has_scannable_path(batch):
                    logger.info(
                        "Skipping scan: %d changed file(s) have no extension this "
                        "install can decode (likely HEIF without pillow-heif)",
                        len(batch),
                    )
                    continue
                outcome = _run_scan(f'{len(batch)} changed files')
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
        observers = [o for o in backends.values() if not isinstance(o, OSError)]
        for observer in observers:
            observer.stop()
        for observer in observers:
            observer.join(timeout=5)
    return not gave_up
