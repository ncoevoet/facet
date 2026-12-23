"""Stop only a confirmed, locally owned Popen; never signal an arbitrary PID."""

from collections import deque
import asyncio
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

from fastapi.testclient import TestClient
from starlette.requests import Request
import pytest

from api import create_app
from api.auth import CurrentUser, create_access_token, decode_access_token, require_authenticated, require_scan_access
from api.routers import scan
from db.schema import init_database
from processing.scan_state import POST_SCAN_MODE, ScanRun

JOB = '1' * 32


def _edition_stream_payload() -> dict:
    """A live single-user edition stream token: one the per-tick revocation recheck keeps open."""
    return decode_access_token(create_access_token({'purpose': scan.SCAN_STREAM_PURPOSE, 'edition': True}))


@pytest.fixture
def owned_scan(monkeypatch):
    proc = SimpleNamespace(poll=Mock(return_value=None), terminate=Mock(), wait=Mock(),
                           stdout=[], returncode=0)
    state = {'running': True, 'kind': 'scan', 'process': proc, 'job_id': JOB,
             'cancel_requested': False, 'directories': ['/fixture'],
             'output_lines': deque(), 'started_at': None, 'exit_code': None,
             'progress': None, 'scope': None}
    monkeypatch.setattr(scan, '_scan_state', state)
    monkeypatch.setitem(scan.VIEWER_CONFIG, 'features', {'show_scan_button': True})
    app = create_app()
    app.dependency_overrides[require_scan_access] = lambda: CurrentUser(user_id='root', role='superadmin')
    yield TestClient(app), state, proc
    app.dependency_overrides.clear()


def test_stop_is_idempotent_and_does_not_claim_exit_before_owned_reader(owned_scan):
    client, state, proc = owned_scan
    for _ in range(2):
        response = client.post('/api/scan/cancel', json={'job_id': JOB, 'confirm': True})
        assert response.status_code == 200, response.text
        assert response.json() == {'job_id': JOB, 'stop_requested': True}
    proc.terminate.assert_called_once_with()
    snapshot = client.get('/api/scan/status').json()
    assert snapshot['running'] is True
    assert snapshot['cancel_requested'] is True
    assert snapshot['job_id'] == JOB
    scan._read_scan_output(proc)
    assert state['running'] is False
    assert state['exit_code'] == 0  # cooperative interruption may exit zero
    assert state['cancel_requested'] is True


@pytest.mark.parametrize('patch', [
    {'job_id': '2' * 32}, {'kind': 'recompute'}, {'running': False}, {'process': None},
])
def test_old_confirmation_cannot_stop_another_or_unowned_job(owned_scan, patch):
    client, state, proc = owned_scan
    state.update(patch)
    assert client.post('/api/scan/cancel', json={'job_id': JOB, 'confirm': True}).status_code == 409
    proc.terminate.assert_not_called()


def test_exit_or_signal_failure_never_becomes_a_false_success(owned_scan):
    client, state, proc = owned_scan
    proc.poll.return_value = 0
    assert client.post('/api/scan/cancel', json={'job_id': JOB, 'confirm': True}).status_code == 409
    proc.terminate.assert_not_called()
    proc.poll.return_value = None
    proc.terminate.side_effect = PermissionError('fixture')
    assert client.post('/api/scan/cancel', json={'job_id': JOB, 'confirm': True}).status_code == 503
    assert state['cancel_requested'] is False
    assert state['running'] is True


def test_confirmation_feature_and_scan_permission_are_required(owned_scan, monkeypatch):
    client, _, proc = owned_scan
    assert client.post('/api/scan/cancel', json={'job_id': JOB, 'confirm': True, 'pid': 123}).status_code == 422
    assert client.post('/api/scan/cancel', json={'job_id': JOB, 'confirm': False}).status_code == 400
    monkeypatch.setitem(scan.VIEWER_CONFIG, 'features', {'show_scan_button': False})
    assert client.post('/api/scan/cancel', json={'job_id': JOB, 'confirm': True}).status_code == 403
    monkeypatch.setitem(scan.VIEWER_CONFIG, 'features', {'show_scan_button': True})
    monkeypatch.setattr('api.auth.is_multi_user_enabled', lambda: True)
    app = create_app()
    app.dependency_overrides[require_authenticated] = lambda: CurrentUser(user_id='ordinary', role='user')
    try:
        assert TestClient(app).post('/api/scan/cancel', json={'job_id': JOB, 'confirm': True}).status_code == 403
    finally:
        app.dependency_overrides.clear()
    proc.terminate.assert_not_called()


def test_obsolete_reader_cannot_change_a_newer_process_state(owned_scan):
    _, state, old = owned_scan
    old.stdout = ['late private output\n']
    newer = object()
    state.update(process=newer, job_id='2' * 32, progress={'phase': 'new'})
    scan._read_scan_output(old)
    assert state['running'] is True
    assert state['process'] is newer
    assert state['output_lines'] == deque()
    assert state['progress'] == {'phase': 'new'}


@pytest.mark.asyncio
async def test_sse_snapshot_does_not_block_event_loop_while_start_lock_is_held(owned_scan, monkeypatch):
    payload = _edition_stream_payload()
    monkeypatch.setattr(scan, '_verify_scan_stream_token', lambda token: payload)
    entered = threading.Event()
    release = threading.Event()
    released = threading.Event()

    def hold():
        with scan._scan_lock:
            entered.set()
            release.wait(2)  # deadline prevents a broken implementation hanging the suite
        released.set()

    holder = threading.Thread(target=hold)
    holder.start()
    await asyncio.to_thread(entered.wait, 1)
    response = await scan.scan_stream(Request({'type': 'http'}), token='fixture', lines=20)
    pending = asyncio.create_task(anext(response.body_iterator))
    progressed = asyncio.Event()
    asyncio.get_running_loop().call_soon(progressed.set)
    try:
        await asyncio.wait_for(progressed.wait(), 1)
        assert not released.is_set(), 'SSE blocked the event loop until the mutex was released'
    finally:
        release.set()
        await pending
        await response.body_iterator.aclose()
        await asyncio.to_thread(holder.join)


@pytest.mark.asyncio
async def test_sse_emits_a_stop_request_before_exit_even_without_new_output(owned_scan, monkeypatch):
    _, state, _ = owned_scan
    payload = _edition_stream_payload()
    monkeypatch.setattr(scan, '_verify_scan_stream_token', lambda token: payload)
    original_sleep = asyncio.sleep
    calls = 0

    async def advance(_delay):
        nonlocal calls
        calls += 1
        state['cancel_requested'] = True
        if calls > 1:
            state['running'] = False
        await original_sleep(0)

    monkeypatch.setattr(scan.asyncio, 'sleep', advance)
    response = await scan.scan_stream(Request({'type': 'http'}), token='fixture', lines=20)
    await anext(response.body_iterator)
    try:
        event = await anext(response.body_iterator)
        snapshot = json.loads(event.removeprefix('data: ').strip())
        assert snapshot['cancel_requested'] is True
        assert snapshot['running'] is True
    finally:
        await response.body_iterator.aclose()


# --- What a requested Stop leaves in scan_runs. ---

@pytest.fixture
def recorded(owned_scan, tmp_path, monkeypatch):
    """The owned scan on a database of its own; ``rows()`` lists (id, job_status, job_finished_at)."""
    client, state, proc = owned_scan
    db = str(tmp_path / 'stop.db')
    init_database(db)
    monkeypatch.setattr('db.connection.DEFAULT_DB_PATH', db)
    state['started_at'] = time.time()

    def rows():
        with sqlite3.connect(db) as conn:
            return conn.execute('SELECT id, job_status, job_finished_at FROM scan_runs ORDER BY id').fetchall()

    def stop():
        assert client.post('/api/scan/cancel', json={'job_id': JOB, 'confirm': True}).status_code == 200
    return SimpleNamespace(db=db, state=state, proc=proc, rows=rows, stop=stop)


# A scan reduced to its records: the row it leaves open when it dies in this phase.
CHILD_SCAN = """
import sys, time
from processing.scan_state import POST_SCAN_MODE, ScanRun
db, job_id, phase = sys.argv[1:]
own = ScanRun.start(db, 'multi-pass', {}, 1, job_id=job_id)
if phase != 'scoring':
    own.finish_job('failed')
    ScanRun.start(db, POST_SCAN_MODE, {}, 0).job_phase(phase)
print('ready', flush=True)
time.sleep(60)
"""


@pytest.mark.parametrize('phase, statuses', [('scoring', ['interrupted']), ('bursts', ['failed', 'interrupted'])])
def test_a_scan_that_dies_on_stop_is_recorded_as_interrupted(recorded, phase, statuses):
    """A real process, ended without a chance to write: always so on Windows, here on every system."""
    others = ((POST_SCAN_MODE, '-1 hour', None), ('multi-pass', '+1 second', None), ('multi-pass', '+1 second', 'e' * 32))
    for mode, age, job_id in others:  # None of them is this scan's.
        other = ScanRun.start(recorded.db, mode, {}, 1, job_id=job_id).run_id
        with sqlite3.connect(recorded.db) as conn:
            conn.execute("UPDATE scan_runs SET started_at = datetime('now', ?) WHERE id = ?", (age, other))
    child = subprocess.Popen([sys.executable, '-c', CHILD_SCAN, recorded.db, JOB, phase], stdout=subprocess.PIPE,
                             encoding='utf-8', cwd=os.path.dirname(scan.FACET_SCRIPT))
    try:
        assert child.stdout.readline() == 'ready\n'
        recorded.state['process'] = child
        recorded.stop()
        scan._read_scan_output(child)
    finally:
        child.kill()
        child.wait()
        child.stdout.close()
    assert recorded.state['running'] is False and recorded.state['exit_code'] == child.returncode != 0
    assert [status for _, status, _ in recorded.rows()] == ['running'] * len(others) + statuses
    assert recorded.rows()[-1][2] is not None


@pytest.mark.parametrize('outcome', ['interrupted', 'completed', 'failed'])
def test_a_scan_that_recorded_its_own_end_keeps_it_after_a_stop(recorded, outcome):
    """``interrupted`` is the POSIX way, SIGTERM as Ctrl+C; the others ended before the signal arrived."""
    run = ScanRun.start(recorded.db, 'multi-pass', {}, 1, job_id=JOB)

    def end():
        run.finish_job(outcome)
        with sqlite3.connect(recorded.db) as conn:
            conn.execute("UPDATE scan_runs SET job_finished_at = '2001-01-01 00:00:00'")
    recorded.proc.terminate.side_effect = end
    recorded.stop()
    scan._read_scan_output(recorded.proc)
    assert recorded.rows() == [(run.run_id, outcome, '2001-01-01 00:00:00')]


def test_a_scan_that_died_without_a_stop_stays_open(recorded):
    ScanRun.start(recorded.db, 'multi-pass', {}, 1, job_id=JOB)
    scan._read_scan_output(recorded.proc)
    assert recorded.state['running'] is False
    assert [status for _, status, _ in recorded.rows()] == ['running']


def test_a_stop_that_cannot_be_recorded_does_not_disturb_the_reader(recorded, monkeypatch, caplog):
    called, seen = [], []

    def refuse(*args):
        seen.append((args, recorded.state['running']))  # A new scan can start once this is False.
        raise sqlite3.OperationalError('locked')
    monkeypatch.setattr('processing.scan_state.interrupt_stopped_job', refuse)
    recorded.stop()
    recorded.proc.poll.return_value = 0
    scan._read_scan_output(recorded.proc, cleanup=lambda: called.append('cleanup'), on_exit=lambda proc: called.append('exit'))
    assert 'Could not record that the scan was stopped' in caplog.text
    assert recorded.state['running'] is False and recorded.state['exit_code'] == 0
    assert called == ['exit', 'cleanup']
    assert seen == [((recorded.db, JOB, recorded.state['started_at']), True)]


def test_the_start_time_is_taken_before_the_scan_can_write_a_record(owned_scan, monkeypatch):
    _, state, proc = owned_scan
    proc.pid = 4321
    monkeypatch.setattr(scan, '_read_scan_output', lambda *args: None)
    ticks = iter(range(1000, 2000))
    monkeypatch.setattr(scan, 'time', SimpleNamespace(time=lambda: next(ticks)))
    spawned = []

    def popen(*args, **kwargs):
        spawned.append(next(ticks))
        return proc
    monkeypatch.setattr(scan.subprocess, 'Popen', popen)
    scan._spawn_scan([sys.executable, scan.FACET_SCRIPT], [])
    assert state['started_at'] < spawned[0]
