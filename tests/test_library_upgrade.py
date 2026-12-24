"""The one-time thumbnail move as a command line job and the viewer run it."""

import errno
import itertools
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import api.config as api_config
import facet
from api import create_app, schema_startup
from api.db_helpers import get_existing_columns
from api.schema_startup import INTERRUPTED, PhotoIndexBuild
from db import backup_database, export_viewer_db, thumbnails
from db.schema import missing_photo_indexes
from facet import LIBRARY_JOB_MAINTENANCE, LibraryLock
from tests._released_library import make_released_library, photo_path, thumbnail
from tests.conftest import wait_until

ROOT = Path(__file__).resolve().parent.parent
BROWSER = {'accept': 'text/html,application/xhtml+xml', 'accept-language': 'de-CH,en;q=0.5'}


@pytest.fixture()
def library(tmp_path):
    db = str(tmp_path / 'library.db')
    make_released_library(db)
    return db


@pytest.fixture()
def server(library, monkeypatch):
    """An open install on ``library`` that looks at a wait or a failure again at once."""
    monkeypatch.setattr('api.database.DEFAULT_DB_PATH', library)
    monkeypatch.setattr(api_config, '_FULL_CONFIG', {
        'performance': {'wal_checkpoint_minutes': 0}, 'viewer': {'features': {'show_capsules': False}}})
    monkeypatch.setattr(schema_startup, '_UPGRADE_WAIT_SECONDS', 0.02)
    monkeypatch.setattr(schema_startup, '_UPGRADE_RETRY_SECONDS', 0.02)
    return create_app()


@pytest.fixture()
def held_upgrade(monkeypatch):
    """The upgrade reports 41 % and goes on once the event is set."""
    go_on, real = threading.Event(), thumbnails.upgrade_library

    def upgrade(db_path, should_stop, on_progress, on_connect):
        on_progress(0.419)
        assert go_on.wait(30)
        return real(db_path, should_stop, on_progress, on_connect)

    monkeypatch.setattr(thumbnails, 'upgrade_library', upgrade)
    yield go_on
    go_on.set()


def _state(client):
    return client.get('/health').json()['library_upgrade']


def _wait_for(client, **expected):
    wait_until(lambda: _state(client) == {'progress': None, **expected}, timeout=30,
               message=f'the upgrade never became {expected}')


class TestTheViewer:
    def test_nothing_reaches_the_library_until_it_is_upgraded(self, server, library, held_upgrade):
        with TestClient(server) as client:
            _wait_for(client, state='running', progress=41)
            for method, path in (('GET', '/api/photos'), ('GET', f'/thumbnail?path={photo_path(1)}'), ('GET', '/ready'),
                                 ('POST', '/api/photo/set_rating'), ('PROPFIND', '/dav/'), ('GET', '/main.js')):
                answer = client.request(method, path)
                assert (answer.status_code, answer.json()) == (503, {'detail': 'library_busy'}), path
                assert int(answer.headers['retry-after']) > 0
            assert client.get('/api/i18n/en').json()['library_upgrade']['running']
            assert client.get('/api/scan/status').status_code != 503
            with pytest.raises(WebSocketDisconnect) as closed, client.websocket_connect('/api/mcp/bridge'):
                pass
            assert closed.value.code == 1013
            held_upgrade.set()
            _wait_for(client, state='ready')
            assert client.get('/thumbnail', params={'path': photo_path(1)}).content == thumbnail(1)
            assert len(client.get('/api/photos').json()['photos']) == 25
            assert server.state.index_build.wait() == 'built'
        assert not thumbnails.upgrade_pending_at(library)
        with sqlite3.connect(library) as conn:
            assert missing_photo_indexes(conn) == []

    def test_a_browser_gets_a_page_that_shows_the_progress(self, server, held_upgrade):
        with TestClient(server) as client:
            _wait_for(client, state='running', progress=41)
            page = client.get('/person/7', headers=BROWSER)
            assert page.status_code == 503
            assert page.headers['refresh'] == '3' and page.headers['cache-control'] == 'no-store'
            assert '<html lang="de">' in page.text and 'Die gespeicherten Fotos werden aktualisiert.' in page.text
            assert '<p>41 %</p>' in page.text
            held_upgrade.set()

    def test_it_waits_for_another_job_and_says_so_once(self, server, library, monkeypatch, caplog):
        refusals = itertools.count(1)
        monkeypatch.setattr(facet, 'library_job_conflict_message',
                            lambda *args: f'busy for {next(refusals)} s')
        job = LibraryLock(library, kind=LIBRARY_JOB_MAINTENANCE).acquire()
        with TestClient(server) as client:
            _wait_for(client, state='waiting')
            assert 'Ein anderer Facet-Auftrag' in client.get('/', headers=BROWSER).text
            assert thumbnails.upgrade_pending_at(library)
            wait_until(lambda: next(refusals) > 5, timeout=30)
            job.release()
            _wait_for(client, state='ready')
        assert ['busy for' in record.getMessage() for record in caplog.records].count(True) == 1

    def test_a_second_viewer_process_reports_the_upgrade_of_the_first(self, server, library, caplog):
        with LibraryLock(library, kind=LIBRARY_JOB_MAINTENANCE, origin=facet.JOB_ORIGIN_VIEWER):
            with TestClient(server) as client:
                wait_until(lambda: 'has to wait' in caplog.text, timeout=30)
                _wait_for(client, state='running')
                assert ' %' not in client.get('/', headers=BROWSER).text

    def test_a_scan_started_from_the_viewer_is_another_job(self, server, library, caplog):
        with LibraryLock(library, kind=facet.LIBRARY_JOB_SCAN, origin=facet.JOB_ORIGIN_VIEWER):
            with TestClient(server) as client:
                wait_until(lambda: 'has to wait' in caplog.text, timeout=30)
                _wait_for(client, state='waiting')

    @pytest.mark.parametrize('error, state', [
        (thumbnails.ThumbnailMoveError('2 GB needed'), 'no_space'), (sqlite3.OperationalError('disk I/O error'), 'failed')])
    def test_a_failure_is_reported_once_and_tried_again(self, server, library, monkeypatch, caplog, error, state):
        real, attempts, repaired = thumbnails.upgrade_library, [], threading.Event()

        def upgrade(*args):
            attempts.append(1)
            if not repaired.is_set():
                raise error
            return real(*args)

        monkeypatch.setattr(thumbnails, 'upgrade_library', upgrade)
        with TestClient(server) as client:
            wait_until(lambda: len(attempts) > 3, timeout=30)
            wait_until(lambda: _state(client)['state'] == state, timeout=30)
            repaired.set()
            _wait_for(client, state='ready')
        assert not thumbnails.upgrade_pending_at(library)
        assert [str(error) in record.getMessage() for record in caplog.records].count(True) == 1

    def test_the_page_names_the_folder_of_the_lock_when_it_cannot_be_written(self, server, library):
        folder = Path(library).parent / facet.LIBRARY_LOCK_DIRNAME
        folder.write_text('a file where the folder belongs')
        with TestClient(server) as client:
            _wait_for(client, state='failed')
            assert 'in den Ordner .facet_cache neben der Datenbank' in client.get('/', headers=BROWSER).text
            folder.unlink()
            _wait_for(client, state='ready')

    @pytest.mark.parametrize('owner, step, error', [
        (thumbnails, 'upgrade_library', sqlite3.OperationalError('disk I/O error')),
        (facet.LibraryLock, '_open_and_hold', OSError(errno.ENOSPC, 'No space left on device')),
        (facet.LibraryLock, '_open_and_hold', OSError(errno.EDQUOT, 'Disk quota exceeded')),
    ])
    def test_the_page_does_not_blame_the_folder_for_another_failure(self, server, monkeypatch, owner, step, error):
        def fail(*args):
            raise error

        monkeypatch.setattr(owner, step, fail)
        monkeypatch.setattr(schema_startup, '_UPGRADE_RETRY_SECONDS', 60)
        with TestClient(server) as client:
            _wait_for(client, state='failed')
            page = client.get('/', headers=BROWSER).text
            assert 'Die Ursache steht im Protokoll.' in page and '.facet_cache' not in page

    def test_a_library_that_cannot_be_read_is_not_opened(self, server, library, monkeypatch):
        readable = threading.Event()

        def when_readable(real):
            def call(*args):
                if not readable.is_set():
                    raise sqlite3.OperationalError('disk I/O error')
                return real(*args)
            return call

        for name in ('upgrade_pending_at', 'upgrade_library'):
            monkeypatch.setattr(thumbnails, name, when_readable(getattr(thumbnails, name)))
        with TestClient(server) as client:
            _wait_for(client, state='failed')
            assert client.get('/api/photos').status_code == 503
            readable.set()
            _wait_for(client, state='ready')
        assert not thumbnails.upgrade_pending_at(library)

    def test_the_columns_the_upgrade_adds_are_read_at_once(self, server, held_upgrade, monkeypatch):
        """Another program held the library while the viewer started, so its own migration did nothing."""
        monkeypatch.setattr(schema_startup, 'migrate_schema_at_startup', lambda db_path: False)
        with TestClient(server) as client:
            _wait_for(client, state='running', progress=41)
            assert 'thumbnail_bytes' not in get_existing_columns()
            held_upgrade.set()
            _wait_for(client, state='ready')
            assert 'thumbnail_bytes' in get_existing_columns()

    def test_a_shutdown_interrupts_the_statement_that_runs(self, library, monkeypatch):
        """One statement of the move takes a minute on a large library."""
        monkeypatch.setattr(schema_startup, '_upgrade', dict(schema_startup._upgrade))
        monkeypatch.setattr(schema_startup, '_status', dict(schema_startup._status))
        started = threading.Event()

        def endless(conn, should_stop, on_progress):
            started.set()
            conn.execute('WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 1000000000) '
                         'SELECT COUNT(*) FROM n').fetchone()

        monkeypatch.setattr(thumbnails, 'move_thumbnails', endless)
        build = PhotoIndexBuild(library).start()
        assert started.wait(30)
        assert build.stop(timeout=15) and build.result == INTERRUPTED

    def test_a_shutdown_stops_it_and_the_next_start_completes_it(self, library, monkeypatch):
        monkeypatch.setattr(thumbnails, 'MOVE_BATCH_PHOTOS', 1)
        build = PhotoIndexBuild(library)
        monkeypatch.setattr(schema_startup, '_set_upgrade', lambda state, progress=None: (
            build._stop.set() if (progress or 0) > 60 else None))
        assert build.run() == INTERRUPTED
        assert thumbnails.upgrade_pending_at(library)
        with sqlite3.connect(library) as conn:
            assert 0 < conn.execute('SELECT COUNT(*) FROM photo_thumbnails').fetchone()[0] < 20
        monkeypatch.undo()
        assert PhotoIndexBuild(library).run() == 'built'
        assert not thumbnails.upgrade_pending_at(library)

    def test_a_current_library_is_served_at_once(self, server, library, monkeypatch):
        thumbnails.upgrade_library(library)
        monkeypatch.setattr(PhotoIndexBuild, '_thread_main', lambda self: None)
        with TestClient(server) as client:
            assert _state(client) == {'state': 'ready', 'progress': None}
            assert client.get('/api/photos').status_code == 200


class TestTheCommandLine:
    def _run(self, *argv):
        return subprocess.run([sys.executable, *argv], cwd=ROOT, capture_output=True, text=True, timeout=120)

    def test_a_job_upgrades_the_library_before_its_own_work(self, library):
        lock = facet.hold_library_lock_or_exit(library, LIBRARY_JOB_MAINTENANCE)
        lock.release()
        assert not thumbnails.upgrade_pending_at(library)

    def test_a_job_ends_when_the_library_cannot_be_upgraded(self, library, monkeypatch, caplog):
        def refuse(db_path):
            raise thumbnails.ThumbnailMoveError('2 GB needed')

        monkeypatch.setattr(facet, 'upgrade_library', refuse)
        with pytest.raises(SystemExit) as ended:
            facet.hold_library_lock_or_exit(library, LIBRARY_JOB_MAINTENANCE)
        assert ended.value.code == 1 and '2 GB needed' in caplog.text
        LibraryLock(library, kind=LIBRARY_JOB_MAINTENANCE).acquire().release()

    def test_the_upgrade_names_the_newest_backup_and_the_command_for_one(self, library, caplog):
        caplog.set_level('INFO')
        backup = backup_database(library)
        caplog.clear()
        facet.hold_library_lock_or_exit(library, LIBRARY_JOB_MAINTENANCE).release()
        lines = [record.getMessage() for record in caplog.records]
        assert f'Newest backup: {backup}.' in lines[0] and f'database.py --db "{library}" --backup' in lines[0]
        assert not any('backup' in line for line in lines[1:])

    def test_the_upgrade_says_that_there_is_no_backup(self, library, caplog):
        caplog.set_level('INFO')
        facet.hold_library_lock_or_exit(library, LIBRARY_JOB_MAINTENANCE).release()
        assert caplog.text.count(f'There is no backup beside {library}.') == 1

    def test_a_viewer_export_upgrades_its_private_copy_without_a_word_about_backups(self, library, tmp_path, caplog):
        caplog.set_level('INFO')
        export_viewer_db(library, output_path=str(tmp_path / 'viewer.db'))
        assert 'Library upgraded' in caplog.text and '--backup' not in caplog.text

    def test_database_py_upgrades_it(self, library):
        done = self._run('database.py', '--db', library)
        assert done.returncode == 0, done.stderr
        assert not thumbnails.upgrade_pending_at(library)
        with sqlite3.connect(library) as conn:
            assert missing_photo_indexes(conn) == []
