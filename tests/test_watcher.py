"""Tests for processing/watcher.py (--watch mode's supervisor loop).

run_watch_loop() is a blocking synchronous loop: no thread of its own, it
just is the blocked call `facet.py --watch` makes. These tests drive it
directly on the test thread, replacing watchdog's Observer
with a small fake and time.sleep with a controlled side effect that injects
filesystem events and eventually stops the loop, either via
KeyboardInterrupt or via the loop's own MAX_CONSECUTIVE_FAILURES exit.
subprocess.run is replaced so no real scan ever spawns.
"""

import logging
import os
import subprocess
import sys
import time
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

import processing.watcher as watcher
from utils.exit_codes import LIBRARY_LOCK_HELD_EXIT_CODE, SAVED_NOTHING_EXIT_CODE
from processing.watcher import (
    MAX_CONSECUTIVE_FAILURES,
    WATCH_SUFFIXES,
    _build_scan_command,
    _PendingChanges,
)

FACET_SCRIPT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(watcher.__file__))), "facet.py",
)


# Stands in for the optional package, so that these tests also run without it.
watchdog = SimpleNamespace(events=ModuleType("watchdog.events"), observers=ModuleType("watchdog.observers"))
watchdog.events.FileSystemEventHandler = object
watchdog.observers.Observer = None


@pytest.fixture(autouse=True)
def _fake_watchdog(monkeypatch):
    for module in (watchdog.events, watchdog.observers):
        monkeypatch.setitem(sys.modules, module.__name__, module)


class _FakeObserver:
    def __init__(self):
        self.scheduled = []
        self.emitters = []
        self.start_calls = 0
        self.stop_calls = 0
        self.join_timeout = None

    def schedule(self, handler, directory, recursive=True):
        self.scheduled.append((handler, directory, recursive))
        watch = object()
        emitter = SimpleNamespace(watch=watch, alive=True)
        emitter.is_alive = lambda: emitter.alive
        self.emitters.append(emitter)
        return watch

    def start(self):
        self.start_calls += 1

    def is_alive(self):
        return self.start_calls > 0 and self.stop_calls == 0

    def stop(self):
        self.stop_calls += 1

    def join(self, timeout=None):
        self.join_timeout = timeout


class _RaisingObserver(_FakeObserver):
    """Cannot watch the folders of ``failed``, or any folder without that argument."""

    def __init__(self, failed=None):
        super().__init__()
        self.failed = failed

    def schedule(self, handler, directory, recursive=True):
        if self.failed is None or directory in self.failed:
            raise OSError("inotify watch limit reached")
        return super().schedule(handler, directory, recursive)


@pytest.fixture(autouse=True)
def own_time(monkeypatch):
    """The tests set the loop's clock here, not in the module all threads share: a thread left by another test would move it."""
    monkeypatch.setattr(watcher, "time", SimpleNamespace(monotonic=time.monotonic, sleep=time.sleep))


@pytest.fixture
def watch(monkeypatch, tmp_path):
    """Run the loop over real folders with the scan's own listing, on a fake clock: 10 s of quiet, a listing every 60 s.

    ``events`` maps a second to what happens then. ``scans`` holds, per scan, its second and the photos it left out,
    ``looked_in`` the names of the folders it was confined to, or None for all, and ``listings`` the second each
    listing ended. Another job holds the library before second ``busy_until``. ``codes`` and ``unread`` give what each
    scan ends with, an exit code or an exception, and the folders it reports as unreadable.
    """
    from facet import _gather_scan_files

    def run(folders, events, until=300, codes=(), unread=(), observer=None, poll_seconds=60, listing_takes=0, scan_takes=0,
            busy_until=0, list_photos=lambda roots, folders: _gather_scan_files(roots, {}, folders=folders), **options):
        clock, scans, looked_in, listings, codes, unread = [0], [], [], [], iter(codes), iter(unread)

        def pass_time(seconds):
            for _ in range(seconds):
                clock[0] += 1
                events.get(clock[0], lambda: None)()

        def timed_listing(roots, folders=None):
            pass_time(listing_takes)
            listings.append(clock[0])
            return list_photos(roots, folders)

        def tick(_seconds):
            pass_time(1)
            if clock[0] >= until:
                raise KeyboardInterrupt

        def scan(_cmd, timeout=None, env=None):
            with monkeypatch.context() as child:
                for name in (watcher.WATCH_DEFERRED_PATHS_ENV, watcher.WATCH_FOLDERS_ENV, watcher.WATCH_UNREAD_ENV):
                    child.setenv(name, (env or {}).get(name, ""))
                deferred, folders = watcher.read_deferred_watch_paths(), watcher.read_watch_folders()
                watcher.report_unread_folders(next(unread, []))
            looked_in.append(folders and sorted(Path(folder).name for folder in folders))
            scans.append((clock[0], sorted(Path(path).name for path in deferred)))
            pass_time(scan_takes)
            code = next(codes, 0)
            if isinstance(code, Exception):
                raise code
            return SimpleNamespace(returncode=code)

        monkeypatch.setattr(watchdog.observers, "Observer", lambda: observer or _FakeObserver())
        monkeypatch.setattr(watcher.time, "monotonic", lambda: clock[0])
        monkeypatch.setattr(watcher.time, "sleep", tick)
        monkeypatch.setattr(watcher.subprocess, "run", scan)
        still_watching = watcher.run_watch_loop(
            [str(folder.resolve()) for folder in folders], str(tmp_path / "photos.db"), debounce_seconds=10,
            list_photos=timed_listing, poll_seconds=poll_seconds,
            library_job=lambda: "A recompute is already running." if clock[0] < busy_until else None,
            **{"initial_scan": False, **options})
        return SimpleNamespace(scans=scans, looked_in=looked_in, listings=listings, still_watching=still_watching)

    return run


@pytest.fixture
def library(tmp_path):
    folder = tmp_path / "library"
    folder.mkdir()
    (folder / "old.jpg").write_bytes(b"old")
    return folder


def _arrives(path):
    """A photo another machine wrote: it is there, and no event says so."""
    return lambda: path.write_bytes(b"photo")


def _copied(path, first, last):
    """A photo that grows every second from ``first`` to ``last``, under the date of the original."""
    def grow():
        with open(path, "ab") as photo:
            photo.write(b"part")
        os.utime(path, (0, 0))
    return {second: grow for second in range(first, last + 1)}


def _paused(path):
    """A copy that stops for more than the quiet period, without an event when it goes on."""
    return {**_copied(path, 5, 20), **_copied(path, 100, 110)}


def _dated_anew(path, first, last):
    """A photo with its full size from the start, whose date changes every second until ``last``."""
    def write(second):
        path.write_bytes(b"photo")
        os.utime(path, (second, second))
    return {second: lambda second=second: write(second) for second in range(first, last + 1)}


def _reported(observer, path):
    """A change event for ``path``, on the first watched folder."""
    return lambda: observer.scheduled[0][0].on_created(SimpleNamespace(is_directory=False, src_path=str(path)))


def _mount(library, away):
    """Functions that take ``library`` away, leaving an empty folder, and bring it back."""
    def unmount():
        library.rename(away)
        library.mkdir()

    def mount():
        library.rmdir()
        away.rename(library)

    return unmount, mount


class TestPendingChangesAdd:
    def test_only_watch_suffixes_are_accepted(self):
        pending = _PendingChanges()
        pending.add("/library/img.jpg")
        pending.add("/library/notes.txt")
        assert pending.take_if_settled(0) == {"/library/img.jpg"}

    def test_suffix_match_is_case_insensitive(self):
        pending = _PendingChanges()
        pending.add("/library/IMG_0001.CR2")
        assert pending.take_if_settled(0) == {"/library/IMG_0001.CR2"}

    def test_canon_hif_events_are_accepted(self):
        # Canon HDR PQ stills use the .HIF extension; watch mode must not drop
        # their create/modify events the way the old hard-coded list did. NOT
        # skipped without pillow-heif: watch mode observes the KNOWN container
        # set, so the decoder-less job is the one this most needs to run in.
        pending = _PendingChanges()
        pending.add("/library/IMG_0001.HIF")
        assert pending.take_if_settled(0) == {"/library/IMG_0001.HIF"}

    def test_every_documented_suffix_is_accepted(self):
        pending = _PendingChanges()
        expected = {f"/library/file{suffix}" for suffix in WATCH_SUFFIXES}
        for suffix in WATCH_SUFFIXES:
            pending.add(f"/library/file{suffix}")
        assert pending.take_if_settled(0) == expected

    def test_extensionless_paths_are_ignored(self):
        pending = _PendingChanges()
        pending.add("/library/README")
        assert pending.take_if_settled(0) is None


def test_watch_suffixes_derive_from_shared_extension_table():
    # Watch mode must not carry its own copy of the format list: the hard-coded
    # one it used to hold had already drifted, omitting Canon .HIF.
    from utils.image_loading import WATCHABLE_IMAGE_EXTENSIONS
    assert WATCH_SUFFIXES == WATCHABLE_IMAGE_EXTENSIONS


def test_watch_suffixes_cover_heif_even_without_pillow_heif():
    # A filesystem event is only a note that the path changed. Narrowing watch
    # mode to what this install can DECODE would mean a library that gains
    # pillow-heif later never sees the HEIF files it already holds, so the
    # watch set is the known-container set and is never gated on availability.
    from utils.image_loading import (
        KNOWN_HEIF_EXTENSIONS, SCANNABLE_IMAGE_EXTENSIONS, WATCHABLE_IMAGE_EXTENSIONS,
    )
    assert KNOWN_HEIF_EXTENSIONS <= WATCHABLE_IMAGE_EXTENSIONS
    assert SCANNABLE_IMAGE_EXTENSIONS <= WATCHABLE_IMAGE_EXTENSIONS
    for suffix in KNOWN_HEIF_EXTENSIONS:
        pending = _PendingChanges()
        pending.add(f"/library/IMG_0001{suffix.upper()}")
        assert pending.take_if_settled(0) == {f"/library/IMG_0001{suffix.upper()}"}


def test_watch_suffixes_include_new_still_formats():
    # Mirrors test_scannable_extensions_include_hif's explicit per-extension
    # assertions, but for the WATCH set specifically -- a regression here
    # would otherwise only be caught implicitly through the subset check
    # above. PNG/GIF/WebP/BMP/TIFF are unconditional; .avif is watched
    # unconditionally too (KNOWN_AVIF_EXTENSIONS, the container set), even on
    # a Pillow build with no AVIF codec -- the same reasoning that gives .hif
    # unconditional watch coverage above.
    for suffix in ('.png', '.gif', '.webp', '.bmp', '.tif', '.tiff', '.avif'):
        assert suffix in WATCH_SUFFIXES
        pending = _PendingChanges()
        pending.add(f"/library/file{suffix.upper()}")
        assert pending.take_if_settled(0) == {f"/library/file{suffix.upper()}"}


def test_extension_sets_are_immutable():
    # WATCH_SUFFIXES used to be bound to the very same set object as the scan
    # allow-list, so mutating either would silently have rewritten the other.
    import utils.image_loading as il
    for name in ('JPEG_EXTENSIONS', 'RAW_EXTENSIONS', 'KNOWN_HEIF_EXTENSIONS',
                 'HEIF_EXTENSIONS', 'SCANNABLE_IMAGE_EXTENSIONS',
                 'WATCHABLE_IMAGE_EXTENSIONS'):
        assert isinstance(getattr(il, name), frozenset), name


class TestPendingChangesSettle:
    def test_empty_queue_returns_none(self):
        assert _PendingChanges().take_if_settled(30) is None

    def test_does_not_settle_before_the_debounce_window_elapses(self):
        pending = _PendingChanges()
        pending.add("/library/img.jpg")
        assert pending.take_if_settled(30) is None

    def test_settles_once_the_debounce_window_has_elapsed(self):
        pending = _PendingChanges()
        pending.add("/library/img.jpg")
        pending._last_event -= 31
        assert pending.take_if_settled(30) == {"/library/img.jpg"}

    def test_settled_batch_is_cleared(self):
        pending = _PendingChanges()
        pending.add("/library/img.jpg")
        pending._last_event -= 31
        pending.take_if_settled(30)
        assert pending.take_if_settled(30) is None

    def test_a_new_event_resets_the_debounce_window(self):
        pending = _PendingChanges()
        pending.add("/library/a.jpg")
        pending._last_event -= 31
        pending.add("/library/b.jpg")
        assert pending.take_if_settled(30) is None


    def test_continuous_import_releases_quiet_paths_after_four_windows(self, monkeypatch):
        clock = [0]
        monkeypatch.setattr(watcher.time, "monotonic", lambda: clock[0])
        pending = _PendingChanges()
        for second in range(0, 120, 10):
            clock[0] = second
            pending.add(f"/library/{second}.jpg")
            pending.add("/library/in-progress.jpg")
            assert pending.take_if_settled(30) is None

        clock[0] = 120
        pending.add("/library/in-progress.jpg")
        assert pending.take_if_settled(30) == {f"/library/{second}.jpg" for second in range(0, 100, 10)}
        clock[0] = 150
        assert pending.take_if_settled(30) == {"/library/100.jpg", "/library/110.jpg", "/library/in-progress.jpg"}


class TestBuildScanCommand:
    def test_without_config(self):
        cmd = _build_scan_command(["/a", "/b"], "/data/photos.db", None)
        assert cmd == [sys.executable, FACET_SCRIPT, "/a", "/b", "--db", "/data/photos.db"]

    def test_with_config(self):
        cmd = _build_scan_command(["/a"], "/data/photos.db", "/data/scoring_config.json")
        assert cmd == [
            sys.executable, FACET_SCRIPT, "/a", "--db", "/data/photos.db",
            "--config", "/data/scoring_config.json",
        ]


class TestBuildScanCommandExtraArgs:
    def test_modifier_flags_ride_along(self):
        cmd = _build_scan_command(["/a"], "/data/photos.db", None,
                                  extra_scan_args=["--force", "--single-pass"])
        assert cmd == [sys.executable, FACET_SCRIPT, "/a", "--db", "/data/photos.db",
                       "--force", "--single-pass"]

    def test_no_extra_args_changes_nothing(self):
        cmd = _build_scan_command(["/a"], "/data/photos.db", None)
        assert cmd == [sys.executable, FACET_SCRIPT, "/a", "--db", "/data/photos.db"]


def test_run_watch_loop_forwards_extra_scan_args_to_every_spawn(monkeypatch, tmp_path):
    native = _FakeObserver()
    monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)
    runs = []
    monkeypatch.setattr(
        watcher.subprocess, "run",
        lambda cmd, *a, **kw: runs.append(cmd) or SimpleNamespace(returncode=0),
    )
    monkeypatch.setattr(watcher.time, "sleep", lambda seconds: (_ for _ in ()).throw(KeyboardInterrupt))

    db_path = str(tmp_path / "photos.db")
    watcher.run_watch_loop(["/library"], db_path, initial_scan=True,
                           extra_scan_args=["--single-pass"])

    assert runs == [_build_scan_command(["/library"], db_path, None, extra_scan_args=["--single-pass"])]


def test_run_watch_loop_forces_the_initial_scan_only(monkeypatch, tmp_path):
    # --force re-scores the whole library: once at startup, never per change.
    native = _FakeObserver()
    monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)
    runs = []
    monkeypatch.setattr(
        watcher.subprocess, "run",
        lambda cmd, *a, **kw: runs.append(cmd) or SimpleNamespace(returncode=0),
    )
    batches = iter([["/library/new.jpg"]])
    monkeypatch.setattr(watcher._PendingChanges, "take_if_settled",
                        lambda self, debounce: next(batches, None))
    ticks = iter(range(2))
    monkeypatch.setattr(watcher.time, "sleep",
                        lambda seconds: next(ticks, None) is None and (_ for _ in ()).throw(KeyboardInterrupt))

    db_path = str(tmp_path / "photos.db")
    watcher.run_watch_loop(["/library"], db_path, initial_scan=True,
                           extra_scan_args=["--single-pass"], initial_scan_args=["--force"])

    base = _build_scan_command(["/library"], db_path, None, extra_scan_args=["--single-pass"])
    assert runs == [base + ["--force"], base]


@pytest.mark.parametrize('busy_attempts', [1, MAX_CONSECUTIVE_FAILURES + 1])
@pytest.mark.parametrize('with_event', [False, True])
def test_initial_busy_scan_retries_after_debounce_with_its_flags(
        monkeypatch, tmp_path, busy_attempts, with_event):
    native = _FakeObserver()
    monkeypatch.setattr(watchdog.observers, 'Observer', lambda: native)
    clock = [0]
    monkeypatch.setattr(watcher.time, 'monotonic', lambda: clock[0])
    runs = []
    codes = iter([LIBRARY_LOCK_HELD_EXIT_CODE] * busy_attempts + [0, 0])

    def run(cmd, **kwargs):
        runs.append((clock[0], cmd))
        return SimpleNamespace(returncode=next(codes))

    def tick(seconds):
        clock[0] += 10
        if clock[0] == 10 and with_event:
            handler, _, _ = native.scheduled[0]
            handler.on_created(SimpleNamespace(is_directory=False, src_path='/library/new.jpg'))
        if clock[0] > 30 * busy_attempts + 10:
            raise KeyboardInterrupt

    monkeypatch.setattr(watcher.subprocess, 'run', run)
    monkeypatch.setattr(watcher.time, 'sleep', tick)
    db_path = str(tmp_path / 'photos.db')
    assert watcher.run_watch_loop(['/library'], db_path, debounce_seconds=30,
                                  extra_scan_args=['--single-pass'], initial_scan_args=['--force'])
    base = _build_scan_command(['/library'], db_path, None, extra_scan_args=['--single-pass'])
    expected = [(30 * n, base + ['--force']) for n in range(busy_attempts + 1)]
    if with_event:
        expected.append((30 * busy_attempts + 10, base))
    assert runs == expected
    assert native.stop_calls == 1


class TestRunWatchLoopMissingWatchdog:
    def test_missing_watchdog_package_exits(self, monkeypatch, caplog):
        monkeypatch.setitem(sys.modules, "watchdog.observers", None)
        with caplog.at_level(logging.ERROR, logger="facet.watcher"):
            with pytest.raises(SystemExit) as exc_info:
                watcher.run_watch_loop(["/library"], "/tmp/does-not-matter.db")
        assert exc_info.value.code == 1
        assert "watchdog" in caplog.text


class TestRunWatchLoopObserverSelection:
    def test_observer_is_scheduled_for_every_directory(self, monkeypatch, tmp_path):
        native = _FakeObserver()
        monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)
        monkeypatch.setattr(watcher.subprocess, "run", lambda cmd, *a, **kw: SimpleNamespace(returncode=0))
        monkeypatch.setattr(watcher.time, "sleep", lambda seconds: (_ for _ in ()).throw(KeyboardInterrupt))

        watcher.run_watch_loop(["/library/a", "/library/b"], str(tmp_path / "photos.db"), initial_scan=False)

        directories = [directory for _, directory, _ in native.scheduled]
        assert directories == ["/library/a", "/library/b"]
        assert all(recursive is True for _, _, recursive in native.scheduled)

    @pytest.mark.parametrize("poll_seconds, scans", [(60, [(15, []), (85, [])]), (0, [(15, [])])])
    def test_a_folder_that_cannot_be_watched_does_not_stop_the_later_ones(
            self, watch, library, tmp_path, caplog, poll_seconds, scans):
        # The later folder keeps its events; only the listing finds a photo in the failed one.
        full = tmp_path / "full"
        full.mkdir()
        native = _RaisingObserver(failed=[str(full.resolve())])
        result = watch([full, library], {
            4: _arrives(library / "new.jpg"), 5: _reported(native, library / "new.jpg"),
            20: _arrives(full / "found.jpg")}, observer=native, poll_seconds=poll_seconds)
        assert result.scans == scans
        assert result.still_watching
        messages = [r.getMessage() for r in caplog.records if str(full.resolve()) in r.getMessage()]
        assert len(messages) == 1
        assert "inotify watch limit reached" in messages[0] and ("every 60s" in messages[0]) == bool(poll_seconds)
        assert native.stop_calls == 1

    def test_without_the_listing_a_failed_watch_is_an_error(self, watch, library, caplog):
        result = watch([library], {1: lambda: pytest.fail("entered the loop without a watch")},
                       observer=_RaisingObserver(), poll_seconds=0)
        assert not result.still_watching
        assert "Cannot watch" in caplog.text and "no live directory watches" in caplog.text

    def test_returns_fault_when_no_root_can_be_watched(self, monkeypatch, tmp_path, caplog):
        class MissingRootObserver(_FakeObserver):
            def schedule(self, handler, directory, recursive=True):
                raise FileNotFoundError(directory)

        monkeypatch.setattr(watchdog.observers, "Observer", MissingRootObserver)
        monkeypatch.setattr(watcher.subprocess, "run", lambda *a, **kw: pytest.fail("scanned without a live watch"))
        monkeypatch.setattr(watcher.time, "sleep", lambda _: pytest.fail("entered loop without a live watch"))
        assert not watcher.run_watch_loop([str(tmp_path / "missing")], str(tmp_path / "photos.db"))
        assert "no live directory watches" in caplog.text

    def test_stops_at_the_start_when_no_folder_can_be_listed_either(self, watch, tmp_path, caplog):
        result = watch([tmp_path / "missing"], {1: lambda: pytest.fail("entered the loop without a folder")},
                       observer=_RaisingObserver(), initial_scan=True)
        assert not result.still_watching
        assert result.scans == []
        assert "none of the directories can be read" in caplog.text

    def test_lost_emitter_keeps_other_roots_until_all_are_lost(self, monkeypatch, tmp_path, caplog):
        db_path = str(tmp_path / "photos.db")
        first = tmp_path / "library-a"
        second = tmp_path / "library-b"
        first.mkdir()
        second.mkdir()
        native = _FakeObserver()
        monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)
        calls = []
        monkeypatch.setattr(watcher.subprocess, "run", lambda *a, **kw: calls.append(a) or SimpleNamespace(returncode=0))
        ticks = iter(range(3))

        def lose_roots(_seconds):
            tick = next(ticks, None)
            if tick == 0:
                # The dispatch thread still runs, and the path has even reappeared.
                first.rmdir()
                native.emitters[0].alive = False
                first.mkdir()
            elif tick == 1:
                handler, _, _ = native.scheduled[1]
                handler.on_created(SimpleNamespace(is_directory=False, src_path=str(second / "new.jpg")))
            elif tick == 2:
                native.emitters[1].alive = False
            else:
                pytest.fail("kept watching with all emitters dead")

        monkeypatch.setattr(watcher.time, "sleep", lose_roots)
        assert not watcher.run_watch_loop([str(first), str(second)], db_path, initial_scan=False, debounce_seconds=0)
        assert len(calls) == 1
        lost = [r.message for r in caplog.records if "Lost watch" in r.message]
        assert len(lost) == 2
        assert str(first) in lost[0]
        assert str(second) in lost[1]
        assert native.stop_calls == 1


class TestRunWatchLoopInitialScan:
    def test_initial_scan_runs_once_before_the_loop(self, monkeypatch, tmp_path):
        native = _FakeObserver()
        monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)

        runs = []
        monkeypatch.setattr(
            watcher.subprocess, "run",
            lambda cmd, *a, **kw: runs.append(cmd) or SimpleNamespace(returncode=0),
        )
        monkeypatch.setattr(watcher.time, "sleep", lambda seconds: (_ for _ in ()).throw(KeyboardInterrupt))

        db_path = str(tmp_path / "photos.db")
        watcher.run_watch_loop(["/library"], db_path, initial_scan=True)

        assert runs == [_build_scan_command(["/library"], db_path, None)]
        assert native.start_calls == 1
        assert native.stop_calls == 1

    def test_initial_scan_false_skips_the_immediate_scan(self, monkeypatch, tmp_path):
        native = _FakeObserver()
        monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)

        runs = []
        monkeypatch.setattr(
            watcher.subprocess, "run",
            lambda cmd, *a, **kw: runs.append(cmd) or SimpleNamespace(returncode=0),
        )
        monkeypatch.setattr(watcher.time, "sleep", lambda seconds: (_ for _ in ()).throw(KeyboardInterrupt))

        watcher.run_watch_loop(["/library"], str(tmp_path / "photos.db"), initial_scan=False)

        assert runs == []


class TestRunWatchLoopScanSpawning:
    def test_no_scan_when_nothing_changes(self, monkeypatch, tmp_path):
        native = _FakeObserver()
        monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)

        runs = []
        monkeypatch.setattr(
            watcher.subprocess, "run",
            lambda cmd, *a, **kw: runs.append(cmd) or SimpleNamespace(returncode=0),
        )

        calls = {"n": 0}

        def fake_sleep(seconds):
            calls["n"] += 1
            if calls["n"] >= 3:
                raise KeyboardInterrupt

        monkeypatch.setattr(watcher.time, "sleep", fake_sleep)

        watcher.run_watch_loop(["/library"], str(tmp_path / "photos.db"), debounce_seconds=0, initial_scan=False)

        assert runs == []

    def test_directory_events_do_not_spawn_a_scan(self, monkeypatch, tmp_path):
        native = _FakeObserver()
        monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)

        runs = []
        monkeypatch.setattr(
            watcher.subprocess, "run",
            lambda cmd, *a, **kw: runs.append(cmd) or SimpleNamespace(returncode=0),
        )

        calls = {"n": 0}

        def fake_sleep(seconds):
            calls["n"] += 1
            if calls["n"] == 1:
                handler, _, _ = native.scheduled[0]
                handler.on_created(SimpleNamespace(is_directory=True, src_path="/library/newdir"))
                return
            raise KeyboardInterrupt

        monkeypatch.setattr(watcher.time, "sleep", fake_sleep)

        watcher.run_watch_loop(["/library"], str(tmp_path / "photos.db"), debounce_seconds=0, initial_scan=False)

        assert runs == []

    def test_settled_batch_spawns_a_scan(self, monkeypatch, tmp_path):
        native = _FakeObserver()
        monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)

        runs = []
        monkeypatch.setattr(
            watcher.subprocess, "run",
            lambda cmd, *a, **kw: runs.append(cmd) or SimpleNamespace(returncode=0),
        )

        calls = {"n": 0}

        def fake_sleep(seconds):
            calls["n"] += 1
            if calls["n"] == 1:
                handler, _, _ = native.scheduled[0]
                handler.on_created(SimpleNamespace(is_directory=False, src_path="/library/new.jpg"))
                return
            raise KeyboardInterrupt

        monkeypatch.setattr(watcher.time, "sleep", fake_sleep)

        db_path = str(tmp_path / "photos.db")
        watcher.run_watch_loop(["/library"], db_path, debounce_seconds=0, initial_scan=False)

        assert runs == [_build_scan_command(["/library"], db_path, None)]

    def test_on_moved_uses_the_destination_path(self, monkeypatch, tmp_path):
        native = _FakeObserver()
        monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)

        runs = []
        monkeypatch.setattr(
            watcher.subprocess, "run",
            lambda cmd, *a, **kw: runs.append(cmd) or SimpleNamespace(returncode=0),
        )

        calls = {"n": 0}

        def fake_sleep(seconds):
            calls["n"] += 1
            if calls["n"] == 1:
                handler, _, _ = native.scheduled[0]
                handler.on_moved(SimpleNamespace(is_directory=False, dest_path="/library/moved.jpg"))
                return
            raise KeyboardInterrupt

        monkeypatch.setattr(watcher.time, "sleep", fake_sleep)

        watcher.run_watch_loop(["/library"], str(tmp_path / "photos.db"), debounce_seconds=0, initial_scan=False)

        assert len(runs) == 1


class TestRunWatchLoopFailureHandling:
    def test_stops_after_max_consecutive_failures(self, monkeypatch, tmp_path):
        native = _FakeObserver()
        monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)

        runs = []
        monkeypatch.setattr(
            watcher.subprocess, "run",
            lambda cmd, *a, **kw: runs.append(cmd) or SimpleNamespace(returncode=1),
        )

        calls = {"n": 0}

        def fake_sleep(seconds):
            calls["n"] += 1
            if calls["n"] > MAX_CONSECUTIVE_FAILURES + 2:
                raise AssertionError("watch loop did not stop after MAX_CONSECUTIVE_FAILURES")
            handler, _, _ = native.scheduled[0]
            handler.on_created(SimpleNamespace(is_directory=False, src_path=f"/library/f{calls['n']}.jpg"))

        monkeypatch.setattr(watcher.time, "sleep", fake_sleep)

        watcher.run_watch_loop(["/library"], str(tmp_path / "photos.db"), debounce_seconds=0, initial_scan=False)

        assert len(runs) == MAX_CONSECUTIVE_FAILURES

    def test_a_success_after_failures_resets_the_counter(self, monkeypatch, tmp_path):
        native = _FakeObserver()
        monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)

        returncodes = iter([1, 1, 0, 1, 1, 1])
        runs = []

        def fake_run(cmd, *a, **kw):
            runs.append(cmd)
            return SimpleNamespace(returncode=next(returncodes))

        monkeypatch.setattr(watcher.subprocess, "run", fake_run)

        calls = {"n": 0}

        def fake_sleep(seconds):
            calls["n"] += 1
            if calls["n"] > len(runs) + 8:
                raise AssertionError("watch loop did not stop after MAX_CONSECUTIVE_FAILURES")
            handler, _, _ = native.scheduled[0]
            handler.on_created(SimpleNamespace(is_directory=False, src_path=f"/library/f{calls['n']}.jpg"))

        monkeypatch.setattr(watcher.time, "sleep", fake_sleep)

        watcher.run_watch_loop(["/library"], str(tmp_path / "photos.db"), debounce_seconds=0, initial_scan=False)

        assert len(runs) == 6

    def test_a_scan_that_saved_nothing_is_not_a_failure_that_ends_watching(self, monkeypatch, tmp_path):
        """Exit SAVED_NOTHING_EXIT_CODE is neither a crash nor a success: it must not consume
        the failure budget."""
        native = _FakeObserver()
        monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)

        returncodes = iter([SAVED_NOTHING_EXIT_CODE] * 5 + [1, 1, 1])
        runs = []

        def fake_run(cmd, *a, **kw):
            runs.append(cmd)
            return SimpleNamespace(returncode=next(returncodes))

        monkeypatch.setattr(watcher.subprocess, "run", fake_run)

        calls = {"n": 0}

        def fake_sleep(seconds):
            calls["n"] += 1
            if calls["n"] > 20:
                raise AssertionError("watch loop did not stop after MAX_CONSECUTIVE_FAILURES")
            handler, _, _ = native.scheduled[0]
            handler.on_created(SimpleNamespace(is_directory=False, src_path=f"/library/f{calls['n']}.jpg"))

        monkeypatch.setattr(watcher.time, "sleep", fake_sleep)

        watcher.run_watch_loop(["/library"], str(tmp_path / "photos.db"), debounce_seconds=0, initial_scan=False)

        assert len(runs) == 5 + MAX_CONSECUTIVE_FAILURES

    def test_a_saved_nothing_scan_between_crashes_does_not_reset_the_streak(self, monkeypatch, tmp_path):
        native = _FakeObserver()
        monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)

        returncodes = iter([1, 1, SAVED_NOTHING_EXIT_CODE, 1])
        runs = []

        def fake_run(cmd, *a, **kw):
            runs.append(cmd)
            return SimpleNamespace(returncode=next(returncodes))

        monkeypatch.setattr(watcher.subprocess, "run", fake_run)

        calls = {"n": 0}

        def fake_sleep(seconds):
            calls["n"] += 1
            if calls["n"] > 12:
                raise AssertionError("a 4 reset the crash streak: the watch loop kept running")
            handler, _, _ = native.scheduled[0]
            handler.on_created(SimpleNamespace(is_directory=False, src_path=f"/library/f{calls['n']}.jpg"))

        monkeypatch.setattr(watcher.time, "sleep", fake_sleep)

        watcher.run_watch_loop(["/library"], str(tmp_path / "photos.db"), debounce_seconds=0, initial_scan=False)

        assert len(runs) == 4

    def test_a_failing_initial_scan_counts_as_the_first_failure(self, monkeypatch, tmp_path):
        """A failing initial scan consumes the first slot of the failure budget:
        a broken install stops after MAX_CONSECUTIVE_FAILURES total scans
        (initial included) instead of watching forever, and the loop reports the
        give-up to the caller."""
        native = _FakeObserver()
        monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)

        returncodes = iter([1] * MAX_CONSECUTIVE_FAILURES)
        runs = []

        def fake_run(cmd, *a, **kw):
            runs.append(cmd)
            return SimpleNamespace(returncode=next(returncodes))

        monkeypatch.setattr(watcher.subprocess, "run", fake_run)

        calls = {"n": 0}

        def fake_sleep(seconds):
            calls["n"] += 1
            if calls["n"] > MAX_CONSECUTIVE_FAILURES + 2:
                raise AssertionError("watch loop did not stop after MAX_CONSECUTIVE_FAILURES")
            handler, _, _ = native.scheduled[0]
            handler.on_created(SimpleNamespace(is_directory=False, src_path=f"/library/f{calls['n']}.jpg"))

        monkeypatch.setattr(watcher.time, "sleep", fake_sleep)

        gave_up = not watcher.run_watch_loop(
            ["/library"], str(tmp_path / "photos.db"), debounce_seconds=0, initial_scan=True)

        assert gave_up is True
        assert len(runs) == MAX_CONSECUTIVE_FAILURES

    def test_a_lock_held_scan_does_not_count_toward_the_streak(self, monkeypatch, tmp_path):
        """Exit LIBRARY_LOCK_HELD_EXIT_CODE is transient by definition — another
        job holds the lock and the next settled batch rescans — so a busy
        stretch must not accumulate toward giving up."""
        native = _FakeObserver()
        monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)

        returncodes = iter([LIBRARY_LOCK_HELD_EXIT_CODE] * 5 + [1, 1, 1])
        runs = []

        def fake_run(cmd, *a, **kw):
            runs.append(cmd)
            return SimpleNamespace(returncode=next(returncodes))

        monkeypatch.setattr(watcher.subprocess, "run", fake_run)

        calls = {"n": 0}

        def fake_sleep(seconds):
            calls["n"] += 1
            if calls["n"] > 20:
                raise AssertionError("watch loop did not stop after MAX_CONSECUTIVE_FAILURES")
            handler, _, _ = native.scheduled[0]
            handler.on_created(SimpleNamespace(is_directory=False, src_path=f"/library/f{calls['n']}.jpg"))

        monkeypatch.setattr(watcher.time, "sleep", fake_sleep)

        gave_up = not watcher.run_watch_loop(
            ["/library"], str(tmp_path / "photos.db"), debounce_seconds=0, initial_scan=False)

        assert gave_up is True
        assert len(runs) == 5 + MAX_CONSECUTIVE_FAILURES

    def test_a_user_interrupted_watch_reports_success(self, monkeypatch, tmp_path):
        """Ctrl-C is a clean stop: the loop must not ask the caller for a
        non-zero exit."""
        native = _FakeObserver()
        monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)

        def fake_run(cmd, *a, **kw):
            return SimpleNamespace(returncode=0)

        monkeypatch.setattr(watcher.subprocess, "run", fake_run)

        def fake_sleep(seconds):
            raise KeyboardInterrupt

        monkeypatch.setattr(watcher.time, "sleep", fake_sleep)

        gave_up = not watcher.run_watch_loop(
            ["/library"], str(tmp_path / "photos.db"), debounce_seconds=0, initial_scan=False)

        assert gave_up is False

    def test_a_lock_held_batch_is_retried_without_new_events(self, monkeypatch, tmp_path):
        """A batch skipped because another job held the library lock is queued
        again: the retry runs after the next debounce window even when no new
        file event arrives, instead of the batch's photos waiting for an
        unrelated change."""
        native = _FakeObserver()
        monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)

        returncodes = iter([LIBRARY_LOCK_HELD_EXIT_CODE, 0])
        runs = []

        def fake_run(cmd, *a, **kw):
            runs.append(cmd)
            return SimpleNamespace(returncode=next(returncodes))

        monkeypatch.setattr(watcher.subprocess, "run", fake_run)

        calls = {"n": 0}

        def fake_sleep(seconds):
            calls["n"] += 1
            if calls["n"] == 1:
                handler, _, _ = native.scheduled[0]
                handler.on_created(SimpleNamespace(is_directory=False, src_path="/library/new.jpg"))
            if calls["n"] > 10:
                raise KeyboardInterrupt

        monkeypatch.setattr(watcher.time, "sleep", fake_sleep)

        assert watcher.run_watch_loop(
            ["/library"], str(tmp_path / "photos.db"), debounce_seconds=0, initial_scan=False)
        assert len(runs) == 2

    @pytest.mark.parametrize("initial_code", [LIBRARY_LOCK_HELD_EXIT_CODE, SAVED_NOTHING_EXIT_CODE])
    def test_a_neutral_initial_scan_does_not_count_as_the_first_failure(self, monkeypatch, tmp_path, initial_code):
        """Only a real failure of the initial scan consumes the budget: an
        initial scan that found the library lock held, or saved nothing, leaves
        the streak at 0."""
        native = _FakeObserver()
        monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)

        returncodes = iter([initial_code] + [1] * MAX_CONSECUTIVE_FAILURES)
        runs = []

        def fake_run(cmd, *a, **kw):
            runs.append(cmd)
            return SimpleNamespace(returncode=next(returncodes))

        monkeypatch.setattr(watcher.subprocess, "run", fake_run)

        calls = {"n": 0}

        def fake_sleep(seconds):
            calls["n"] += 1
            if calls["n"] > MAX_CONSECUTIVE_FAILURES + 2:
                raise AssertionError("watch loop did not stop after MAX_CONSECUTIVE_FAILURES")
            handler, _, _ = native.scheduled[0]
            handler.on_created(SimpleNamespace(is_directory=False, src_path=f"/library/f{calls['n']}.jpg"))

        monkeypatch.setattr(watcher.time, "sleep", fake_sleep)

        assert not watcher.run_watch_loop(
            ["/library"], str(tmp_path / "photos.db"), debounce_seconds=0, initial_scan=True)
        assert len(runs) == 1 + MAX_CONSECUTIVE_FAILURES

def test_a_hung_scan_is_killed_and_counts_toward_the_give_up(monkeypatch, tmp_path):
    """(B201) A scan that never returns must not pin the watcher forever —
    the timeout kills it, the kill counts into the consecutive-failure
    streak, and three hung scans give up like three crashed ones."""
    native = _FakeObserver()
    monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)
    hung = []

    def hang(cmd, *args, **kwargs):
        hung.append(kwargs.get("timeout"))
        raise subprocess.TimeoutExpired(cmd, watcher.WATCH_SCAN_TIMEOUT_SECONDS)

    monkeypatch.setattr(watcher.subprocess, "run", hang)
    clock = [0]
    monkeypatch.setattr(watcher.time, "monotonic", lambda: clock[0])

    def tick(seconds):
        clock[0] += seconds
        if clock[0] == 1:
            handler, _, _ = native.scheduled[0]
            handler.on_created(SimpleNamespace(is_directory=False, src_path="/library/new.jpg"))
        if clock[0] > 121:
            raise AssertionError("timed-out scan did not retry and stop without new events")

    monkeypatch.setattr(watcher.time, "sleep", tick)

    db_path = str(tmp_path / "photos.db")
    assert watcher.run_watch_loop(["/library"], db_path, initial_scan=False) is False
    assert hung == [watcher.WATCH_SCAN_TIMEOUT_SECONDS] * MAX_CONSECUTIVE_FAILURES
    assert clock[0] == 121  # 30s settle, then 30s and 60s retry delays


def test_capped_scan_and_retry_exclude_paths_still_receiving_events(monkeypatch, tmp_path):
    native = _FakeObserver()
    monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)
    stable = tmp_path / "ready.jpg"
    changing = tmp_path / "importing.jpg"
    clock = [0]
    manifests = []

    def tick(seconds):
        clock[0] += 10
        handler, _, _ = native.scheduled[0]
        if clock[0] == 10:
            handler.on_created(SimpleNamespace(is_directory=False, src_path=str(stable)))
        handler.on_modified(SimpleNamespace(is_directory=False, src_path=str(changing)))
        if clock[0] > 160:
            raise KeyboardInterrupt

    def scan(cmd, **kwargs):
        manifest = kwargs["env"][watcher.WATCH_DEFERRED_PATHS_ENV]
        manifests.append(manifest)
        with monkeypatch.context() as child:
            child.setenv(watcher.WATCH_DEFERRED_PATHS_ENV, manifest)
            assert watcher.read_deferred_watch_paths() == {str(changing.resolve())}
        return SimpleNamespace(returncode=1 if len(manifests) == 1 else 0)

    monkeypatch.setattr(watcher.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(watcher.time, "sleep", tick)
    monkeypatch.setattr(watcher.subprocess, "run", scan)
    assert watcher.run_watch_loop([str(tmp_path)], str(tmp_path / "photos.db"), initial_scan=False)
    assert len(manifests) == 2  # First scan at 130s, retry at 160s.
    assert not any(os.path.exists(manifest) for manifest in manifests)


def test_a_failed_initial_scan_retries_with_its_flags_without_new_events(monkeypatch, tmp_path):
    native = _FakeObserver()
    monkeypatch.setattr(watchdog.observers, 'Observer', lambda: native)
    clock = [0]
    monkeypatch.setattr(watcher.time, 'monotonic', lambda: clock[0])
    runs = []
    codes = iter([1, 0])

    def run(cmd, **kwargs):
        runs.append((clock[0], cmd))
        return SimpleNamespace(returncode=next(codes))

    def tick(seconds):
        clock[0] += 10
        if clock[0] > 60:
            raise KeyboardInterrupt

    monkeypatch.setattr(watcher.subprocess, 'run', run)
    monkeypatch.setattr(watcher.time, 'sleep', tick)
    db_path = str(tmp_path / 'photos.db')
    assert watcher.run_watch_loop(['/library'], db_path, debounce_seconds=30, initial_scan_args=['--force'])
    forced = _build_scan_command(['/library'], db_path, None) + ['--force']
    assert runs == [(0, forced), (30, forced)]


def test_the_initial_scan_and_its_retry_are_never_timed_out(monkeypatch, tmp_path):
    """A first watch over a large library (or an initial --force) legitimately
    runs past the hung-scan timeout, and a killed initial scan is never retried:
    only change-triggered scans carry the timeout."""
    native = _FakeObserver()
    monkeypatch.setattr(watchdog.observers, "Observer", lambda: native)
    timeouts = []
    codes = iter([LIBRARY_LOCK_HELD_EXIT_CODE, 0, 0])

    def run(cmd, *args, **kwargs):
        timeouts.append(kwargs.get("timeout"))
        return SimpleNamespace(returncode=next(codes))

    monkeypatch.setattr(watcher.subprocess, "run", run)
    batches = iter([None, ["/library/new.jpg"]])
    monkeypatch.setattr(watcher._PendingChanges, "take_if_settled",
                        lambda self, debounce: next(batches, None))
    ticks = iter([0] * 3)
    monkeypatch.setattr(watcher.time, "sleep",
                        lambda seconds: next(ticks, None) is None and (_ for _ in ()).throw(KeyboardInterrupt))

    db_path = str(tmp_path / "photos.db")
    assert watcher.run_watch_loop(["/library"], db_path, debounce_seconds=0, initial_scan=True) is True
    # Initial (busy), initial retry, then one change-triggered scan.
    assert timeouts == [None, None, watcher.WATCH_SCAN_TIMEOUT_SECONDS]


class TestListing:
    """``--watch-poll``: photos no event reports, as on a network drive."""

    @pytest.mark.parametrize("code", [0, SAVED_NOTHING_EXIT_CODE])
    def test_a_photo_without_an_event_gives_one_scan(self, watch, library, code):
        # Also when the scan cannot read it: a damaged photo must not start a scan at every listing.
        result = watch([library], {5: _arrives(library / "new.jpg")}, codes=[code])
        assert result.scans == [(70, [])]

    @pytest.mark.parametrize("copied", [_copied, _dated_anew])
    def test_a_photo_still_being_copied_waits(self, watch, library, copied):
        result = watch([library], copied(library / "slow.jpg", 5, 95))
        assert result.scans == [(110, [])]

    def test_a_photo_still_being_copied_is_left_out_of_the_scan_of_another(self, watch, library):
        result = watch([library], {5: _arrives(library / "ready.jpg"), **_copied(library / "slow.jpg", 6, 95)})
        assert result.scans == [(70, ["slow.jpg"]), (110, [])]

    def test_a_photo_that_arrives_just_before_a_scan_is_left_out_of_it(self, watch, library):
        result = watch([library], {5: _arrives(library / "new.jpg"), 65: _arrives(library / "late.jpg")})
        assert result.scans == [(70, ["late.jpg"]), (80, [])]

    def test_a_retry_leaves_out_a_photo_still_being_copied(self, watch, library):
        result = watch([library], {5: _arrives(library / "new.jpg"), **_copied(library / "slow.jpg", 68, 95)},
                       codes=[1])
        assert result.scans == [(70, ["slow.jpg"]), (80, ["slow.jpg"]), (111, [])]

    def test_a_listing_slower_than_the_quiet_period_leaves_out_a_photo_still_being_copied(self, watch, library):
        result = watch([library], {20: _arrives(library / "ready.jpg"), **_copied(library / "slow.jpg", 21, 150)},
                       listing_takes=11)
        assert result.scans == [(103, ["slow.jpg"]), (185, [])]

    @pytest.mark.parametrize("scan_takes, second", [(0, 140), (35, 125)])
    def test_a_copy_that_paused_during_its_scan_is_scanned_again(self, watch, library, scan_takes, second):
        # It goes on after the scan, and the next listing sees it, or during the scan.
        result = watch([library], _paused(library / "slow.jpg"), codes=[SAVED_NOTHING_EXIT_CODE], scan_takes=scan_takes)
        assert result.scans == [(70, []), (second, [])]

    def test_a_scan_of_another_photo_leaves_out_a_paused_copy_that_goes_on(self, watch, library):
        native, slow, new = _FakeObserver(), library / "slow.jpg", library / "new.jpg"
        result = watch([library], {**_copied(slow, 5, 20), 74: _arrives(new), 75: _reported(native, new),
                                   **_copied(slow, 76, 95)}, codes=[SAVED_NOTHING_EXIT_CODE], observer=native)
        assert result.scans == [(70, []), (85, ["slow.jpg"]), (105, [])]

    def test_a_copy_that_goes_on_during_the_listing_before_its_scan_waits(self, watch, library):
        # The library is free for the retry at 114 s, and its listing ends at 116 s.
        slow = library / "slow.jpg"
        result = watch([library], {24: _arrives(library / "new.jpg"), **_copied(slow, 25, 40),
                                   **_copied(slow, 115, 150)}, listing_takes=2, busy_until=110)
        assert result.scans == [(116, ["slow.jpg"]), (168, [])]

    def test_a_copy_alone_in_its_batch_that_goes_on_during_the_listing_starts_no_scan(self, watch, library):
        slow = library / "slow.jpg"
        result = watch([library], {**_copied(slow, 25, 40), **_copied(slow, 115, 150)}, listing_takes=2, busy_until=110)
        assert result.scans == [(168, [])]

    def test_a_photo_changed_again_after_its_scan_gets_one_more_scan(self, watch, library):
        native, new = _FakeObserver(), library / "new.jpg"
        result = watch([library], {5: _arrives(new), 80: lambda: new.write_bytes(b"edited photo"),
                                   81: _reported(native, new)}, observer=native)
        assert result.scans == [(70, []), (91, [])]

    def test_without_the_listing_a_copy_that_goes_on_during_its_scan_is_scanned_again(self, watch, library):
        native, slow = _FakeObserver(), library / "slow.jpg"
        result = watch([library], {4: _arrives(slow), 5: _reported(native, slow), **_copied(slow, 20, 40)},
                       codes=[SAVED_NOTHING_EXIT_CODE], observer=native, poll_seconds=0, scan_takes=35)
        assert result.scans == [(15, []), (60, [])]

    def test_a_retry_leaves_out_its_own_photo_when_the_copy_goes_on(self, watch, library):
        result = watch([library], {5: _arrives(library / "new.jpg"), 6: _arrives(library / "slow.jpg"),
                                   **_copied(library / "slow.jpg", 75, 130)}, codes=[1])
        assert result.scans == [(70, []), (80, ["slow.jpg"]), (140, [])]

    def test_a_retry_waits_when_all_its_photos_are_still_being_copied(self, watch, library):
        result = watch([library], {6: _arrives(library / "slow.jpg"), **_copied(library / "slow.jpg", 75, 130)},
                       codes=[1])
        assert result.scans == [(70, []), (140, [])]

    @pytest.mark.parametrize("poll_seconds", [60, 0])
    def test_a_reported_photo_still_being_copied_waits(self, watch, library, poll_seconds):
        # Windows reports a long copy when it begins and when it ends.
        native, slow = _FakeObserver(), library / "slow.jpg"
        copied = _copied(slow, 5, 29)
        events = {**copied, 5: lambda: (copied[5](), _reported(native, slow)()),
                  29: lambda: (copied[29](), _reported(native, slow)())}
        result = watch([library], events, observer=native, poll_seconds=poll_seconds)
        assert result.scans == [(39, [])]

    def test_the_date_set_at_the_end_of_a_copy_does_not_make_the_photo_wait_again(self, watch, library):
        # Since version 7, watchdog reports that apart from other changes.
        native, new = _FakeObserver(), library / "new.jpg"

        def copy():
            new.write_bytes(b"photo")
            _reported(native, new)()
            os.utime(new, (0, 0))
            native.scheduled[0][0].on_attrib(SimpleNamespace(is_directory=False, src_path=str(new)))

        result = watch([library], {5: copy}, observer=native)
        assert result.scans == [(15, [])]

    def test_a_new_date_alone_starts_no_scan(self, watch, library):
        native = _FakeObserver()
        event = SimpleNamespace(is_directory=False, src_path=str(library / "old.jpg"))
        result = watch([library], {5: lambda: native.scheduled[0][0].on_attrib(event)}, observer=native)
        assert result.scans == []

    def test_a_late_initial_scan_leaves_out_a_photo_still_being_copied(self, watch, library):
        result = watch([library], _copied(library / "slow.jpg", 55, 125), initial_scan=True, busy_until=100)
        assert result.scans == [(100, ["slow.jpg"]), (141, [])]

    def test_a_quiet_photo_that_waits_during_a_retry_gets_its_own_scan(self, watch, library):
        native = _FakeObserver()
        result = watch([library], {4: _arrives(library / "a.jpg"), 5: _reported(native, library / "a.jpg"),
                                   16: _arrives(library / "b.jpg"), 17: _reported(native, library / "b.jpg")},
                       observer=native, codes=[1, 1])
        assert result.scans == [(15, []), (25, ["b.jpg"]), (45, ["b.jpg"]), (46, [])]

    @pytest.mark.parametrize("name", ["new.jpg", "NEW.JPG"])
    @pytest.mark.parametrize("second", [20, 55])  # Scanned before the first listing, or still waiting at it.
    def test_an_event_and_the_listing_give_one_scan(self, monkeypatch, watch, library, second, name):
        # Windows may spell a name in another case; its normcase and stat, imitated here, see through it.
        size_and_date = watcher._size_and_date
        monkeypatch.setattr(watcher.os.path, "normcase", str.lower)
        monkeypatch.setattr(watcher, "_size_and_date", lambda path: size_and_date(Path(path).with_name("new.jpg")))
        native = _FakeObserver()
        result = watch([library], {second - 1: _arrives(library / "new.jpg"),
                                   second: _reported(native, library / name)}, observer=native)
        assert result.scans == [(second + 10, [])]

    @pytest.mark.parametrize("codes, scans, still_watching", [
        ([LIBRARY_LOCK_HELD_EXIT_CODE] * 4, [70, 80, 90, 100, 110], True),
        ([1, 1], [70, 80, 100], True),
        ([1, 1, 1], [70, 80, 100], False),
    ])
    def test_a_busy_or_failing_scan_is_retried_as_after_an_event(self, watch, library, codes, scans, still_watching):
        result = watch([library], {5: _arrives(library / "new.jpg")}, codes=codes)
        assert [second for second, _ in result.scans] == scans
        assert result.still_watching is still_watching

    def test_a_busy_library_costs_neither_a_scan_nor_a_listing(self, watch, library, caplog):
        native = _FakeObserver()
        result = watch([library], {4: _arrives(library / "new.jpg"), 5: _reported(native, library / "new.jpg")},
                       observer=native, busy_until=100)
        assert result.scans == [(105, [])]
        assert result.listings == [0, 60, 105, 165, 225, 285]  # As often as without a waiting photo.
        assert "A recompute is already running." in caplog.text

    @pytest.mark.parametrize("name, written", [(".thumbnails/new.jpg", True), ("deleted.jpg", False)])
    def test_an_event_for_a_photo_no_scan_would_find_starts_none(self, watch, library, name, written):
        native = _FakeObserver()
        (library / name).parent.mkdir(exist_ok=True)
        result = watch([library], {4: _arrives(library / name) if written else lambda: None,
                                   5: _reported(native, library / name)}, observer=native)
        assert result.scans == []

    def test_a_photo_beside_one_no_scan_would_find_is_scanned(self, watch, library):
        native = _FakeObserver()
        hidden = library / ".thumbnails" / "new.jpg"
        hidden.parent.mkdir()
        result = watch([library], {3: _arrives(hidden), 4: _arrives(library / "new.jpg"),
                                   5: _reported(native, hidden), 6: _reported(native, library / "new.jpg")},
                       observer=native)
        assert result.scans == [(16, [])]

    def test_a_listed_name_that_cannot_be_read_starts_no_scan(self, watch, library):
        # Some network drives list a name they then do not find.
        listed = []
        result = watch([library], {5: lambda: listed.append(library / "ghost.jpg")},
                       list_photos=lambda *_: (listed, [], set()))
        assert result.scans == []

    @pytest.mark.parametrize("codes, scans", [
        ([0], [0]), ([SAVED_NOTHING_EXIT_CODE], [0]), ([LIBRARY_LOCK_HELD_EXIT_CODE, 0], [0, 10]), ([1, 0], [0, 10]),
    ])
    def test_photos_there_at_the_start_are_left_to_the_initial_scan(self, watch, library, codes, scans):
        result = watch([library], {}, codes=codes, initial_scan=True)
        assert [second for second, _ in result.scans] == scans

    def test_a_photo_that_arrives_during_the_initial_scan_is_found(self, watch, library):
        def exit_codes():
            _arrives(library / "new.jpg")()
            yield 0

        result = watch([library], {}, codes=exit_codes(), initial_scan=True)
        assert result.scans == [(0, []), (70, [])]

    def test_a_folder_that_goes_away_and_comes_back_is_not_new(self, watch, library, tmp_path, caplog):
        native = _FakeObserver()
        away = tmp_path / "away"

        def unmount():
            library.rename(away)
            native.emitters[0].alive = False

        result = watch([library], {70: unmount, 200: lambda: away.rename(library)}, observer=native)
        assert result.scans == []
        assert result.still_watching
        lost = [r.getMessage() for r in caplog.records if "Lost watch" in r.getMessage()]
        assert len(lost) == 1 and "every 60s" in lost[0]

    def test_an_empty_mount_point_does_not_make_the_library_new(self, watch, library, tmp_path):
        unmount, mount = _mount(library, tmp_path / "away")
        result = watch([library], {70: unmount, 130: mount, 200: _arrives(library / "new.jpg")})
        assert result.scans == [(250, [])]

    def test_a_waiting_photo_is_found_again_after_its_folder_went_away(self, watch, library, tmp_path):
        away = tmp_path / "away"
        result = watch([library], {5: _arrives(library / "new.jpg"), 65: lambda: library.rename(away),
                                   100: lambda: away.rename(library)})
        assert result.scans == [(130, [])]

    def test_an_outage_neither_ends_watch_mode_nor_loses_the_photo(self, watch, library, tmp_path):
        native = _FakeObserver()
        away = tmp_path / "away"
        result = watch([library], {4: _arrives(library / "new.jpg"), 5: _reported(native, library / "new.jpg"),
                                   8: lambda: library.rename(away), 100: lambda: away.rename(library)}, observer=native)
        assert result.scans == [(130, [])]
        assert result.still_watching

    def test_a_photo_whose_folder_is_empty_at_the_retry_is_new_again(self, watch, library, tmp_path):
        native = _FakeObserver()
        unmount, mount = _mount(library, tmp_path / "away")
        result = watch([library], {4: _arrives(library / "new.jpg"), 5: _reported(native, library / "new.jpg"),
                                   17: unmount, 100: mount}, observer=native, codes=[1])
        assert result.scans == [(15, []), (145, [])]

    @pytest.mark.parametrize("code", [0, SAVED_NOTHING_EXIT_CODE])
    def test_a_photo_whose_folder_went_away_during_the_scan_is_new_again(self, watch, library, tmp_path, code):
        native = _FakeObserver()
        away = tmp_path / "away"

        def exit_codes():
            library.rename(away)
            yield code

        result = watch([library], {4: _arrives(library / "new.jpg"), 5: _reported(native, library / "new.jpg"),
                                   70: lambda: away.rename(library)}, observer=native, codes=exit_codes())
        assert result.scans == [(15, []), (85, [])]

    def test_a_folder_missing_at_the_start_is_scanned_when_it_appears(self, watch, library, tmp_path, caplog):
        later = tmp_path / "later"
        missing = str(later.resolve())

        def mount():
            later.mkdir()
            _arrives(later / "new.jpg")()

        result = watch([library, later], {100: mount}, observer=_RaisingObserver(failed=[missing]))
        assert result.scans == [(130, [])]
        assert f"Cannot watch {missing}" in caplog.text

    def test_zero_lists_nothing(self, watch, library):
        native = _FakeObserver()
        result = watch([library], {5: _reported(native, library / "new.jpg")}, observer=native, poll_seconds=0,
                       list_photos=lambda *_: pytest.fail("listed the folders"))
        assert result.scans == [(15, [])]

    def test_without_watchdog_the_listing_works_alone(self, monkeypatch, watch, library, caplog):
        monkeypatch.setitem(sys.modules, "watchdog.observers", None)
        result = watch([library], {5: _arrives(library / "new.jpg")})
        assert result.scans == [(70, [])]
        messages = [r.getMessage() for r in caplog.records if "pip install watchdog" in r.getMessage()]
        assert len(messages) == 1 and "every 60s" in messages[0]


class TestChangedFoldersOnly:
    """After one complete scan, a change makes the scan look only into the folders with changed photos."""

    @pytest.fixture
    def folders(self, library):
        for name in ("2025", "2026"):
            (library / name).mkdir()
        return library / "2025", library / "2026"

    def test_a_change_after_the_initial_scan_is_looked_for_in_its_folder(self, watch, library, folders):
        old, new = folders
        native = _FakeObserver()
        result = watch([library], {5: _arrives(new / "a.jpg"), 124: _arrives(old / "b.jpg"),
                                   125: _reported(native, old / "b.jpg"), 126: _arrives(new / "c.jpg"),
                                   127: _reported(native, new / "c.jpg")}, observer=native, initial_scan=True)
        assert result.scans == [(0, []), (70, []), (137, [])]
        assert result.looked_in == [None, ["2026"], ["2025", "2026"]]

    def test_the_short_listing_before_such_a_scan_does_not_put_off_the_next_full_one(self, watch, library, folders):
        old, new = folders
        native = _FakeObserver()
        result = watch([library], {29: _arrives(new / "a.jpg"), 30: _reported(native, new / "a.jpg"),
                                   35: _arrives(new / "copied.jpg"), 36: _arrives(old / "b.jpg")},
                       observer=native, initial_scan=True, until=100)
        # The scan leaves out what the listing of its folder finds; the rest waits for the full listing.
        assert result.scans == [(0, []), (40, ["copied.jpg"]), (50, []), (70, [])]
        assert result.looked_in == [None, ["2026"], ["2026"], ["2025"]]
        assert result.listings == [0, 40, 50, 60, 70]

    @pytest.mark.parametrize("code, retries", [(1, 1), (SAVED_NOTHING_EXIT_CODE, 0)])
    def test_after_a_scan_that_did_not_work_the_next_one_is_complete(self, watch, library, folders, code, retries):
        old, new = folders
        result = watch([library], {5: _arrives(new / "a.jpg"), 100: _arrives(new / "b.jpg"),
                                   160: _arrives(old / "c.jpg")}, codes=[0, code], initial_scan=True)
        assert result.looked_in == [None, ["2026"], None] + [["2026"]] * retries + [["2025"]]

    def test_after_a_failed_initial_scan_the_next_one_is_complete(self, watch, library, folders):
        result = watch([library], {5: _arrives(folders[1] / "a.jpg")}, codes=[SAVED_NOTHING_EXIT_CODE],
                       initial_scan=True)
        assert result.looked_in == [None, None]

    @pytest.mark.parametrize("code", [LIBRARY_LOCK_HELD_EXIT_CODE, OSError("no memory"),
                                      subprocess.TimeoutExpired("scan", 1)], ids=["busy", "not started", "hung"])
    def test_a_complete_scan_that_did_not_end_is_repeated_complete(self, watch, library, folders, code):
        result = watch([library], {5: _arrives(folders[1] / "a.jpg")}, codes=[code])
        assert result.looked_in == [None, None]

    @pytest.mark.parametrize("code, repeated_in", [
        (LIBRARY_LOCK_HELD_EXIT_CODE, ["2026"]), (OSError("no memory"), None),
        (subprocess.TimeoutExpired("scan", 1), None)], ids=["busy", "not started", "hung"])
    def test_after_a_scan_of_one_folder_that_did_not_end(self, watch, library, folders, code, repeated_in):
        # A job that held the library says nothing about the folders, so the scan is repeated as it was.
        result = watch([library], {5: _arrives(folders[1] / "a.jpg")}, codes=[0, code], initial_scan=True)
        assert result.looked_in == [None, ["2026"], repeated_in]

    @pytest.mark.parametrize("folder, next_scan", [("2026", None), ("locked", ["2026"])])
    def test_after_a_scan_that_could_not_read_a_folder_the_next_one_is_complete(
            self, watch, library, folders, folder, next_scan):
        # Not for a folder no listing could read either: one with a lock would make every scan complete.
        new = folders[1]
        result = watch([library], {5: _arrives(new / "a.jpg"), 100: _arrives(new / "b.jpg"),
                                   200: _arrives(new / "c.jpg")}, unread=[[], [str(library / folder)]],
                       initial_scan=True)
        assert result.looked_in == [None, ["2026"], next_scan, ["2026"]]

    def test_after_a_folder_went_away_the_next_scan_is_complete(self, watch, library, folders, tmp_path):
        # A photo written meanwhile, or right before, may be known to the listing but not to the library.
        native = _FakeObserver()
        away = tmp_path / "away"
        result = watch([library], {50: lambda: library.rename(away), 70: lambda: away.rename(library),
                                   130: _arrives(folders[1] / "a.jpg"), 230: _arrives(folders[1] / "b.jpg")},
                       observer=native, initial_scan=True)
        assert result.looked_in == [None, None, ["2026"]]

    def test_a_scan_a_day_after_the_last_complete_one_is_complete(self, monkeypatch, watch, library, folders):
        monkeypatch.setattr(watcher, "COMPLETE_SCAN_SECONDS", 200)
        new = folders[1]
        result = watch([library], {5: _arrives(new / "a.jpg"), 190: _arrives(new / "b.jpg"),
                                   290: _arrives(new / "c.jpg")}, initial_scan=True, until=400)
        assert result.looked_in == [None, ["2026"], None, ["2026"]]

    def test_without_the_listing_every_scan_is_complete(self, watch, library, folders):
        # Only the listing finds what the events missed.
        native = _FakeObserver()
        result = watch([library], {4: _arrives(folders[1] / "a.jpg"), 5: _reported(native, folders[1] / "a.jpg")},
                       observer=native, poll_seconds=0, initial_scan=True)
        assert result.looked_in == [None, None]

    @pytest.mark.parametrize("name", ["outside/a.jpg", "library/@eaDir/a.jpg", "library/2026/a.jpg"])
    def test_a_photo_outside_the_folders_or_in_a_deleted_one_starts_no_scan(
            self, watch, library, folders, tmp_path, name):
        from facet import _gather_scan_files

        native = _FakeObserver()
        photo = tmp_path / name
        photo.parent.mkdir(exist_ok=True)

        def delete():
            if photo.parent == folders[1]:
                photo.unlink()
                photo.parent.rmdir()

        result = watch([library], {4: _arrives(photo), 5: _reported(native, photo), 8: delete,
                                   100: _arrives(folders[0] / "b.jpg")}, observer=native, initial_scan=True,
                       list_photos=lambda roots, folders: _gather_scan_files(
                           roots, {"skip_directories": ["@eaDir"]}, folders=folders))
        assert result.scans == [(0, []), (130, [])]
        assert result.still_watching


def _as_typed(folder, spelling):
    if spelling == "relative":
        return os.path.relpath(folder)
    if spelling == "link":
        link = folder.parent / "link"
        try:
            link.symlink_to(folder, target_is_directory=True)
        except OSError:
            pytest.skip("no right to create symbolic links")
        return str(link)
    if os.name != "nt":
        pytest.skip("only Windows takes another case or slash for the same path")
    return str(folder).swapcase().replace("\\", "/")


@pytest.mark.parametrize("spelling", ["relative", "link", "case and slashes"])
def test_a_real_event_and_the_listing_spell_a_path_the_same(monkeypatch, tmp_path, spelling):
    """The loop compares the two as strings, so another spelling would queue a photo twice."""
    from facet import _gather_scan_files

    monkeypatch.undo()  # The real package, not the stand-in.
    pytest.importorskip("watchdog.observers", exc_type=ImportError)
    folder = tmp_path / "Library" / "2026"
    folder.mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    root = str(Path(_as_typed(folder.parent, spelling)).resolve())  # What facet.py hands to the loop.
    pending = _PendingChanges()
    observer, handler = watcher._start_observer(pending)
    try:
        observer.schedule(handler, root, recursive=True)
        deadline = time.monotonic() + 10
        while not pending.waiting() and time.monotonic() < deadline:
            # Written again and again: the first time may come before the system has begun to watch.
            (folder / "New.JPG").write_bytes(b"photo")
            time.sleep(0.02)
        os.utime(folder / "New.JPG", (1000, 1000))
        dated = (5, 1000 * 10**9)
        while dated not in pending._looks.values() and time.monotonic() < deadline:
            time.sleep(0.02)
    finally:
        observer.stop()
        observer.join(timeout=5)
    assert pending.waiting() == {str(path) for path in _gather_scan_files([root], {})[0]} != set()
    assert list(pending._looks.values()) == [dated]
