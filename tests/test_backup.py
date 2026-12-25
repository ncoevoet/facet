"""Tests for backup_database / check_disk_space (db/maintenance.py)."""

import glob
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path
from threading import Barrier
from unittest import mock

import pytest

from db.maintenance import backup_database, check_disk_space, export_viewer_db
from db.schema import init_database
from tests.conftest import symlink_or_skip


def _make_db(path, rows):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    conn.executemany("INSERT INTO t (v) VALUES (?)", [(f"row{i}",) for i in range(rows)])
    conn.commit()
    conn.close()


class TestBackupDatabase:
    @pytest.mark.parametrize("filename,other_name", [("library?.db", "libraryA.db"), ("library[1].db", "library1.db")])
    def test_rotation_matches_literal_path_and_preserves_other_libraries(self, tmp_path, filename, other_name):
        if os.name == "nt" and "?" in filename:
            pytest.skip("Windows filenames cannot contain a question mark")
        directory = tmp_path / "backups[1]"
        directory.mkdir()
        db = directory / filename
        _make_db(str(db), 2)
        own_old = directory / f"{filename}.backup-20000101-000000"
        other = directory / f"{other_name}.backup-20000101-000000"
        own_old.write_bytes(b"older own snapshot")
        other.write_bytes(b"unrelated snapshot")
        os.utime(own_old, (1, 1))
        os.utime(other, (1, 1))
        backup = backup_database(str(db), keep=1, verbose=False)
        assert not own_old.exists()
        assert other.read_bytes() == b"unrelated snapshot"
        with sqlite3.connect(backup) as conn:
            assert conn.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 2

    @pytest.mark.parametrize("filename", ["library#one.db", "library?mode=rw.db", "library%23one.db", "相册 space.db"])
    def test_backup_uses_the_literal_source_path(self, tmp_path, filename):
        from db.schema import init_database

        if os.name == "nt" and "?" in filename:
            pytest.skip("Windows filenames cannot contain a question mark")
        db = tmp_path / filename
        init_database(str(db))
        with sqlite3.connect(db) as conn:
            conn.execute("INSERT INTO photos (path) VALUES (?)", ("/literal-source.jpg",))
        # The decoded/truncated sibling must never be mistaken for the source.
        decoy = tmp_path / filename.replace("%23", "#").split("?", 1)[0].split("#", 1)[0]
        if decoy != db:
            init_database(str(decoy))
        before = db.read_bytes()
        backup = backup_database(str(db), verbose=False)
        with sqlite3.connect(backup) as conn:
            assert conn.execute("SELECT path FROM photos").fetchall() == [("/literal-source.jpg",)]
        assert db.read_bytes() == before

    def test_backup_is_a_faithful_copy(self, tmp_path):
        db = tmp_path / "photo_scores_pro.db"
        _make_db(str(db), 7)

        backup_path = backup_database(str(db), keep=3, verbose=False)

        assert os.path.exists(backup_path)
        assert backup_path.startswith(str(db) + ".backup-")
        # Backup opens and has the same row count
        conn = sqlite3.connect(backup_path)
        count = conn.execute("SELECT COUNT(*) FROM t").fetchone()[0]
        conn.close()
        assert count == 7

    def test_original_untouched(self, tmp_path):
        db = tmp_path / "photo_scores_pro.db"
        _make_db(str(db), 5)
        before = db.read_bytes()

        backup_database(str(db), keep=3, verbose=False)

        assert db.read_bytes() == before

    def test_rotation_keeps_only_newest(self, tmp_path):
        db = tmp_path / "photo_scores_pro.db"
        _make_db(str(db), 3)

        # Two snapshots with keep=1 — only the newest survives. Distinct
        # timestamps are forced via the datetime used inside backup_database.
        with mock.patch("db.maintenance.datetime") as dt:
            dt.now.return_value.strftime.return_value = "20260101-000001"
            backup_database(str(db), keep=1, verbose=False)
        with mock.patch("db.maintenance.datetime") as dt:
            dt.now.return_value.strftime.return_value = "20260101-000002"
            kept = backup_database(str(db), keep=1, verbose=False)

        backups = glob.glob(str(db) + ".backup-*")
        assert backups == [kept]

    @pytest.mark.parametrize("keep", [1, 2])
    def test_rotation_reserves_room_for_the_snapshot_just_published(self, tmp_path, keep):
        db = tmp_path / "library.db"
        _make_db(db, 2)
        older_path = Path(backup_database(str(db), keep=3, verbose=False))
        with sqlite3.connect(db) as conn:
            conn.execute("INSERT INTO t(v) VALUES('newer')")
        newer_path = Path(backup_database(str(db), keep=3, verbose=False))
        with sqlite3.connect(db) as conn:
            conn.execute("INSERT INTO t(v) VALUES('current')")
        # Copies/restores or clock adjustments can make either old file look
        # newer than the newly published SQLite snapshot.
        future = int(time.time()) + 7 * 86400
        os.utime(older_path, (future, future))
        os.utime(newer_path, (future + 10, future + 10))

        fresh = Path(backup_database(str(db), keep=keep, verbose=True))

        assert set(tmp_path.glob("library.db.backup-*")) == (
            {fresh} if keep == 1 else {fresh, newer_path}
        )
        with sqlite3.connect(fresh) as conn:
            assert conn.execute("SELECT v FROM t ORDER BY id").fetchall() == [
                ("row0",), ("row1",), ("newer",), ("current",),
            ]

    def test_files_sqlite_leaves_beside_a_snapshot_take_no_slot_and_go_with_it(self, tmp_path):
        from db.connection import read_only_uri

        db = tmp_path / "library.db"
        _make_db(str(db), 2)
        with closing(sqlite3.connect(db)) as conn:
            conn.execute("PRAGMA journal_mode = WAL")

        def snapshot(age):
            path = backup_database(str(db), keep=3, verbose=False)
            os.utime(path, (age, age))
            # A reader cannot remove the -wal and -shm files it needs.
            with closing(sqlite3.connect(read_only_uri(path), uri=True)) as conn:
                conn.execute("SELECT COUNT(*) FROM t").fetchone()
            family = {Path(path + suffix) for suffix in ("", "-wal", "-shm")}
            assert all(file.exists() for file in family)
            return family

        first, second, third = (snapshot(age) for age in (1, 2, 3))
        assert set(tmp_path.glob("library.db.backup-*")) == first | second | third

        fourth = Path(backup_database(str(db), keep=3, verbose=False))
        assert set(tmp_path.glob("library.db.backup-*")) == second | third | {fourth}

    def test_a_snapshot_that_cannot_be_removed_keeps_its_wal(self, tmp_path, monkeypatch):
        from db.maintenance import _rotate_backups

        old, wal = tmp_path / "library.db.backup-old", tmp_path / "library.db.backup-old-wal"
        for path in (old, wal):
            path.write_bytes(b"in use")
        remove = os.remove

        def refuse_the_snapshot(path):
            if Path(path) == old:
                raise PermissionError("in use")
            remove(path)

        monkeypatch.setattr("db.maintenance.os.remove", refuse_the_snapshot)
        _rotate_backups([str(old)], 0)
        assert old.exists() and wal.exists()

    @pytest.mark.parametrize('stamp', ['-20250101-000000-abcdefab', '-20250101-000000-k3_x9qzw', '-20250101-000000', '.20250101_000000'])
    def test_files_of_a_snapshot_that_is_gone_go_and_others_stay(self, tmp_path, stamp):
        db = tmp_path / 'lib.db'
        _make_db(db, 3)
        kept = Path(backup_database(str(db), keep=3))
        gone = f'lib.db.backup{stamp}'
        orphans = [tmp_path / (gone + suffix) for suffix in ('-wal', '-shm')]
        others = [tmp_path / name for name in (
            kept.name + '-wal', kept.name + '-shm', 'lib.db-extra-wal', 'other.db.backup-20250101-000000-abcdef01-wal',
            'other.db-wal', 'lib.db.before-wal', 'lib.db.backup-mine-wal', 'lib.db.backup-20250101-000000-abcdef01-copy-wal',
            'lib.db.backup.20250101_000000.db-shm', 'lib.db.backup-20250101-000000-original', 'lib.db.backup-mine', 'lib.db.backup.before-upgrade')]
        for path in orphans + others:
            path.write_bytes(b'x')
        with closing(sqlite3.connect(db)) as live:
            live.execute('PRAGMA journal_mode = WAL')
            live.execute('CREATE TABLE late (x)')
            live.commit()
            for path in others[-2:]:
                os.utime(path, (1, 1))
            backup_database(str(db), keep=2)
            assert not any(path.exists() for path in orphans)
            assert kept.exists()
            assert all(path.read_bytes() == b'x' for path in others)
            assert (tmp_path / 'lib.db-wal').stat().st_size > 0

    @pytest.mark.skipif(os.name != 'nt', reason='elsewhere another spelling is another library')
    def test_another_spelling_of_the_library_rotates_its_backups(self, tmp_path):
        db = tmp_path / 'lib.db'
        _make_db(db, 3)
        old = Path(backup_database(str(db), keep=1))
        new = Path(backup_database(str(tmp_path / 'LIB.db'), keep=1))
        assert new.exists() and not old.exists()

    def test_missing_db_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            backup_database(str(tmp_path / "nope.db"), verbose=False)

    def test_keep_below_one_is_rejected_and_leaves_no_backup(self, tmp_path):
        db = tmp_path / "photo_scores_pro.db"
        _make_db(str(db), 4)

        with pytest.raises(ValueError, match="keep must be at least"):
            backup_database(str(db), keep=0, verbose=False)

        assert glob.glob(str(db) + ".backup-*") == []
        assert os.path.exists(db)

    def test_refuses_when_insufficient_space(self, tmp_path):
        db = tmp_path / "photo_scores_pro.db"
        _make_db(str(db), 3)

        fake_usage = mock.Mock()
        fake_usage.free = 0
        with mock.patch("db.maintenance.shutil.disk_usage", return_value=fake_usage):
            with pytest.raises(RuntimeError, match="free space"):
                backup_database(str(db), verbose=False)

    def test_same_second_snapshots_are_distinct_and_faithful(self, tmp_path):
        db = tmp_path / 'library.db'
        _make_db(db, 3)
        with mock.patch('db.maintenance.datetime') as dt:
            dt.now.return_value.strftime.return_value = '20260101-000001'
            first = backup_database(str(db), keep=3, verbose=False)
            before = Path(first).read_bytes()
            with sqlite3.connect(db) as conn:
                conn.execute("INSERT INTO t(v) VALUES('later')")
            second = backup_database(str(db), keep=3, verbose=False)
        assert first != second
        assert Path(first).read_bytes() == before
        with sqlite3.connect(second) as conn:
            assert conn.execute('SELECT COUNT(*) FROM t').fetchone() == (4,)

    def test_failed_same_second_copy_does_not_destroy_prior_backup(self, tmp_path, monkeypatch):
        db = tmp_path / 'library.db'
        _make_db(db, 3)
        with mock.patch('db.maintenance.datetime') as dt:
            dt.now.return_value.strftime.return_value = '20260101-000001'
            previous = backup_database(str(db), keep=3, verbose=False)
            before = Path(previous).read_bytes()
            connect = sqlite3.connect

            class FailingCopy(sqlite3.Connection):
                def backup(self, target, **kwargs):
                    raise KeyboardInterrupt('cancelled copy')

            monkeypatch.setattr('db.maintenance.sqlite3.connect',
                                lambda *a, **kw: connect(*a, **(kw | {'factory': FailingCopy})))
            with pytest.raises(KeyboardInterrupt, match='cancelled copy'):
                backup_database(str(db), keep=3, verbose=False)
        assert Path(previous).read_bytes() == before
        assert set(tmp_path.iterdir()) == {db, Path(previous)}

    def test_concurrent_same_second_backups_never_share_an_in_progress_file(self, tmp_path, monkeypatch):
        db = tmp_path / 'library.db'
        _make_db(db, 3)
        start = Barrier(2)
        connect = sqlite3.connect

        class ConcurrentCopy(sqlite3.Connection):
            def backup(self, target, **kwargs):
                start.wait(timeout=5)
                return super().backup(target, **kwargs)

        monkeypatch.setattr('db.maintenance.sqlite3.connect',
                            lambda *a, **kw: connect(*a, **(kw | {'factory': ConcurrentCopy})))
        with mock.patch('db.maintenance.datetime') as dt, ThreadPoolExecutor(max_workers=2) as executor:
            dt.now.return_value.strftime.return_value = '20260101-000001'
            jobs = [executor.submit(backup_database, str(db), keep=3, verbose=False) for _ in range(2)]
            paths = [job.result(timeout=10) for job in jobs]
        assert len(set(paths)) == 2
        for path in paths:
            with connect(path) as conn:
                assert conn.execute('SELECT COUNT(*) FROM t').fetchone() == (3,)
                assert conn.execute('PRAGMA integrity_check').fetchone() == ('ok',)

    def test_overlapping_keep_one_backups_do_not_rotate_each_other_away(self, tmp_path, monkeypatch):
        from db.maintenance import _publish_new_database

        db = tmp_path / "library.db"
        _make_db(db, 2)
        previous = backup_database(str(db), keep=1, verbose=False)
        before_publication = Barrier(2)

        def publish_together(source, destination):
            # Both calls have completed their copies and listed their prior
            # snapshots before either output is published.
            before_publication.wait(timeout=5)
            _publish_new_database(source, destination)

        with monkeypatch.context() as patch, ThreadPoolExecutor(max_workers=2) as executor:
            patch.setattr("db.maintenance._publish_new_database", publish_together)
            jobs = [executor.submit(backup_database, str(db), keep=1, verbose=False) for _ in range(2)]
            paths = {Path(job.result(timeout=10)) for job in jobs}
        assert len(paths) == 2 and not Path(previous).exists()
        assert set(tmp_path.glob("library.db.backup-*")) == paths
        for path in paths:
            with closing(sqlite3.connect(path)) as conn:
                assert conn.execute("SELECT COUNT(*) FROM t").fetchone() == (2,)

        fresh = Path(backup_database(str(db), keep=1, verbose=False))
        assert set(tmp_path.glob("library.db.backup-*")) == {fresh}

    @pytest.mark.parametrize(('name', 'other'), [('library[1].db', 'library1.db'),
                                               ('library*.db', 'library2.db'),
                                               ('library?.db', 'library3.db')])
    def test_rotation_uses_literal_database_names(self, tmp_path, name, other):
        if os.name == 'nt' and any(char in name for char in '*?'):
            pytest.skip('Windows filenames cannot contain * or ?')
        from db.maintenance import _backup_snapshots, _rotate_backups
        own = tmp_path / (name + '.backup-old')
        latest = tmp_path / (name + '.backup-new')
        unrelated = tmp_path / (other + '.backup-old')
        for path in (unrelated, own, latest):
            path.write_bytes(b'completed snapshot')
        os.utime(unrelated, (1, 1))
        os.utime(own, (2, 2))
        os.utime(latest, (3, 3))
        _rotate_backups(_backup_snapshots(str(tmp_path / name), str(tmp_path)), 1)
        assert not own.exists()
        assert latest.exists()
        assert unrelated.read_bytes() == b'completed snapshot'

    def test_rotation_uses_literal_parent_directory(self, tmp_path):
        from db.maintenance import _backup_snapshots, _rotate_backups
        own_dir, other_dir = tmp_path / 'library[1]', tmp_path / 'library1'
        own_dir.mkdir()
        other_dir.mkdir()
        own = own_dir / 'photos.db.backup-old'
        latest = own_dir / 'photos.db.backup-new'
        unrelated = other_dir / 'photos.db.backup-old'
        for path in (unrelated, own, latest):
            path.write_bytes(b'completed snapshot')
        os.utime(unrelated, (1, 1))
        os.utime(own, (2, 2))
        os.utime(latest, (3, 3))
        _rotate_backups(_backup_snapshots(str(own_dir / 'photos.db'), str(own_dir)), 1)
        assert not own.exists()
        assert latest.exists()
        assert unrelated.read_bytes() == b'completed snapshot'


class TestCheckDiskSpace:
    def test_ok_when_enough(self, tmp_path):
        ok, free, required = check_disk_space(str(tmp_path), 10)
        assert ok is True
        assert required == 12  # 10 * 1.2

    def test_not_ok_when_low(self, tmp_path):
        fake_usage = mock.Mock()
        fake_usage.free = 5
        with mock.patch("db.maintenance.shutil.disk_usage", return_value=fake_usage):
            ok, free, required = check_disk_space(str(tmp_path), 100)
        assert ok is False
        assert free == 5


@contextmanager
def _committing_writer(path):
    """Commit to ``path`` from another connection, as a scan or the viewer would."""
    stop = threading.Event()
    commits = []

    def write():
        with closing(sqlite3.connect(path, timeout=5)) as conn:
            while not stop.is_set():
                conn.execute('UPDATE live SET n = n + 1')
                conn.commit()
                commits.append(time.monotonic())
                time.sleep(0.005)

    writer = threading.Thread(target=write, daemon=True)
    writer.start()
    try:
        yield commits
    finally:
        stop.set()
        writer.join(10)


@pytest.mark.parametrize('operation', ['backup', 'export'])
def test_live_library_copy_finishes_while_another_connection_commits(tmp_path, operation):
    db = tmp_path / 'library.db'
    init_database(str(db), build_photo_indexes=False)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('CREATE TABLE live(n INTEGER)')
        conn.execute('INSERT INTO live VALUES(0)')
        conn.execute('CREATE TABLE bulk(blob BLOB)')
        # Enough pages that a copy in 256-page steps spans many writer commits.
        conn.executemany('INSERT INTO bulk VALUES(randomblob(8192))', [()] * 6144)
    copy = {
        'backup': lambda: backup_database(str(db), keep=3, verbose=False),
        'export': lambda: export_viewer_db(str(db), str(tmp_path / 'viewer.db'), verbose=False),
    }[operation]
    # The writer stops first on exit, so a copy that never finishes fails the
    # timeout below instead of hanging the executor's shutdown.
    with ThreadPoolExecutor(max_workers=1) as executor, _committing_writer(db) as commits:
        deadline = time.monotonic() + 60
        while not commits and time.monotonic() < deadline:
            time.sleep(0.01)
        assert commits, 'the writer must be committing before the copy starts'
        executor.submit(copy).result(timeout=60)  # a loaded CI runner needs well over ten seconds


# A backup in a process of its own that waits for a line on stdin, before or after it publishes.
_PAUSED_BACKUP = """
import sys
import db.maintenance as maintenance

publish = maintenance._publish_new_database


def pause():
    print('ready', flush=True)
    sys.stdin.readline()


def paused_publish(staging, output):
    if sys.argv[2] == 'published':
        publish(staging, output)
        pause()
    else:
        pause()
        publish(staging, output)


maintenance._publish_new_database = paused_publish
maintenance.backup_database(sys.argv[1], keep=3, verbose=False)
"""


def _library(path):
    init_database(str(path), build_photo_indexes=False)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("INSERT INTO photos (path) VALUES ('/a.jpg')")


@contextmanager
def _paused_backup(db, where):
    """Yield (process, private folder) of a backup that stays in the middle of its run."""
    before = set(db.parent.glob('.*.pending-*'))
    process = subprocess.Popen(
        [sys.executable, '-c', _PAUSED_BACKUP, str(db), where], cwd=Path(__file__).resolve().parents[1],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert process.stdout.readline().strip() == 'ready'
        folder, = set(db.parent.glob('.*.pending-*')) - before
        yield process, folder
    finally:
        process.kill()
        process.communicate(timeout=30)


def _copy_in(folder):
    return folder / folder.name[1:].rsplit('.pending-', 1)[0]


class TestLeftoverFolders:
    def test_a_killed_backup_loses_its_folder_and_a_running_one_keeps_it(self, tmp_path):
        db = tmp_path / 'library.db'
        _library(db)
        with _paused_backup(db, 'copied') as (running, running_folder):
            with _paused_backup(db, 'copied') as (_, killed_folder):
                pass
            assert _copy_in(killed_folder).stat().st_size > 0
            # What a copy that was killed halfway leaves beside it.
            for suffix in ('-journal', '-wal', '-shm'):
                (killed_folder / (_copy_in(killed_folder).name + suffix)).write_bytes(b'x')

            backup_database(str(db), keep=3, verbose=False)

            assert not killed_folder.exists()
            assert _copy_in(running_folder).stat().st_size > 0
            running.communicate('\n', timeout=30)
            assert running.returncode == 0
        assert not running_folder.exists()
        assert len(list(tmp_path.glob('library.db.backup-*'))) == 2

    def test_the_folder_goes_even_when_there_is_too_little_space(self, tmp_path, monkeypatch):
        db = tmp_path / 'library.db'
        _library(db)
        with _paused_backup(db, 'copied') as (_, folder):
            pass
        monkeypatch.setattr('db.maintenance.shutil.disk_usage', lambda path: mock.Mock(free=0))

        with pytest.raises(RuntimeError):
            backup_database(str(db), verbose=False)

        assert not folder.exists()

    def test_a_copy_that_another_program_holds_open_goes_with_the_next_backup(self, tmp_path, monkeypatch):
        db = tmp_path / 'library.db'
        _library(db)
        remove = os.remove

        def held_open(path):
            if '.pending-' in str(path):
                raise PermissionError('in use')
            remove(path)

        with monkeypatch.context() as patch:
            patch.setattr('db.maintenance.os.remove', held_open)
            backup_database(str(db), keep=3, verbose=False)
        folder, = tmp_path.glob('.*.pending-*')
        assert _copy_in(folder).exists()

        backup_database(str(db), keep=3, verbose=False)

        assert not folder.exists()

    def test_the_finished_backup_of_a_killed_run_stays(self, tmp_path):
        db = tmp_path / 'library.db'
        _library(db)
        with _paused_backup(db, 'published') as (_, folder):
            published, = tmp_path.glob('library.db.backup-*')
        before = published.read_bytes()
        assert folder.exists()

        backup_database(str(db), keep=3, verbose=False)

        assert not folder.exists()
        assert published.read_bytes() == before

    def test_a_backup_of_the_same_process_keeps_its_folder(self, tmp_path, monkeypatch):
        from db.maintenance import _publish_new_database

        db = tmp_path / 'library.db'
        _library(db)
        found = []

        def publish_after_another_backup(staging, output):
            monkeypatch.setattr('db.maintenance._publish_new_database', _publish_new_database)
            backup_database(str(db), keep=3, verbose=False)
            found.append(os.path.exists(staging))
            _publish_new_database(staging, output)

        monkeypatch.setattr('db.maintenance._publish_new_database', publish_after_another_backup)
        backup_database(str(db), keep=3, verbose=False)

        assert found == [True]

    def test_folders_that_only_look_like_a_killed_backup_stay(self, tmp_path, caplog):
        db = tmp_path / 'library.db'
        _library(db)
        with _paused_backup(db, 'copied') as (_, dead):
            pass
        mark = (dead / 'running.lock').read_bytes()

        def folder(name, lock=mark):
            path = tmp_path / name
            path.mkdir()
            (path / _copy_in(path).name).write_bytes(b'data')
            if lock is not None:
                (path / 'running.lock').write_bytes(lock)
            return path

        kept = [
            folder('.library.db.backup-20200101-000000.pending-00000001', lock=None),
            folder('.library.db.backup-20200101-000000.pending-00000002', lock=b''),
            folder('.library.db.backup-20200101-000000.pending-00000003', lock=b'not a database' * 100),
            folder('.library.db.backup-mine.pending-00000004'),
            folder('.library.db.backup-20200101-000000.pending-mine'),
            folder('.other.db.backup-20200101-000000.pending-00000005'),
            folder('.library.db.export-00000006'),
        ]
        with_a_file_of_its_own = folder('.library.db.backup-20200101-000000.pending-00000007')
        (with_a_file_of_its_own / 'notes.txt').write_bytes(b'mine')

        # Up to 1.33 the ending was not hexadecimal.
        earlier = folder('.library.db.backup-20200101-000000.pending-k3_x9qzw', lock=None)

        backup_database(str(db), keep=3, verbose=False)

        assert not dead.exists()
        for path in kept:
            assert _copy_in(path).read_bytes() == b'data', path.name
        assert (with_a_file_of_its_own / 'notes.txt').read_bytes() == b'mine'
        # One without the mark may be a whole copy of the library that nobody sees: it is named.
        assert str(kept[0]) in caplog.text and str(earlier) in caplog.text
        assert _copy_in(earlier).read_bytes() == b'data'

    @pytest.mark.parametrize('ends', ['db.maintenance.glob.glob', 'db.maintenance._backup_has_stopped'])
    def test_a_backup_that_ends_meanwhile_is_not_reported(self, tmp_path, monkeypatch, caplog, ends):
        db = tmp_path / 'library.db'
        _library(db)
        with _paused_backup(db, 'copied') as (_, folder):
            pass
        real = glob.glob if ends.endswith('glob') else lambda lock_path: True

        def ends_now(argument):
            answer = real(argument)
            shutil.rmtree(folder, ignore_errors=True)
            return answer

        monkeypatch.setattr(ends, ends_now)
        backup_database(str(db), keep=3, verbose=False)

        assert folder.name not in caplog.text

    def test_a_link_to_a_folder_elsewhere_is_not_followed(self, tmp_path):
        db = tmp_path / 'library.db'
        _library(db)
        with _paused_backup(db, 'copied') as (_, dead):
            pass
        elsewhere = tmp_path / 'elsewhere' / dead.name
        elsewhere.parent.mkdir()
        dead.rename(elsewhere)
        symlink_or_skip(dead, elsewhere)

        backup_database(str(db), keep=3, verbose=False)

        assert _copy_in(elsewhere).stat().st_size > 0


def _backup_command(monkeypatch, db):
    import database

    monkeypatch.setattr(sys, 'argv', ['database.py', '--db', str(db), '--backup'])
    database.main()


class TestBackupCommand:
    def test_too_little_space_stops_with_one_sentence_before_copying(self, tmp_path, monkeypatch, caplog):
        db = tmp_path / 'library.db'
        _library(db)
        monkeypatch.setattr('db.maintenance.shutil.disk_usage', lambda path: mock.Mock(free=0))
        copy = mock.Mock()
        monkeypatch.setattr('db.maintenance._sqlite_backup', copy)

        with pytest.raises(SystemExit) as stopped:
            _backup_command(monkeypatch, db)

        assert stopped.value.code == 1
        assert 'need ~' in caplog.text and 'only 0.0 GB free' in caplog.text
        copy.assert_not_called()
        assert list(tmp_path.glob('*backup*')) == []

    def test_a_disk_that_fills_during_the_copy_does_not_promise_to_resume(self, tmp_path, monkeypatch, caplog):
        db = tmp_path / 'library.db'
        _library(db)
        monkeypatch.setattr('db.maintenance._sqlite_backup',
                            mock.Mock(side_effect=sqlite3.OperationalError('database or disk is full')))

        with pytest.raises(SystemExit) as stopped:
            _backup_command(monkeypatch, db)

        assert stopped.value.code == 1
        assert 'No backup was made' in caplog.text
        assert 'finished steps' not in caplog.text
        assert list(tmp_path.glob('*backup*')) == []

    def test_another_error_of_the_copy_is_not_called_a_full_disk(self, tmp_path, monkeypatch):
        db = tmp_path / 'library.db'
        _library(db)
        monkeypatch.setattr('db.maintenance._sqlite_backup',
                            mock.Mock(side_effect=sqlite3.OperationalError('database is locked')))

        with pytest.raises(sqlite3.OperationalError, match='locked'):
            backup_database(str(db), verbose=False)

        assert list(tmp_path.glob('*backup*')) == []

    def test_free_space_that_cannot_be_read_does_not_stop_the_backup(self, tmp_path, monkeypatch, caplog):
        db = tmp_path / 'library.db'
        _library(db)
        monkeypatch.setattr('db.maintenance.shutil.disk_usage', mock.Mock(side_effect=OSError('not supported')))

        backup = backup_database(str(db), verbose=False)

        assert os.path.exists(backup)
        assert 'Cannot read the free space' in caplog.text

    def test_the_total_of_all_backups_is_told(self, tmp_path, monkeypatch, caplog):
        db = tmp_path / 'library.db'
        _library(db)
        (tmp_path / 'library.db.backup-mine').write_bytes(b'x' * 10)
        backup_database(str(db), verbose=False)
        caplog.clear()
        monkeypatch.setattr('db.maintenance.os.path.getsize', lambda path: 2_000_000_000)
        monkeypatch.setattr('db.maintenance.shutil.disk_usage', lambda path: mock.Mock(free=10**12))

        with caplog.at_level('INFO'):
            _backup_command(monkeypatch, db)

        assert '2 backups take 4.0 GB. To keep another number, add --keep N (default 3).' in caplog.text
