"""A job that holds the library lock keeps a PC on mains power awake (``utils/keep_awake.py``)."""

import ctypes
import logging
import os
import subprocess
import sys
from types import SimpleNamespace

import psutil
import pytest

import facet
from utils import keep_awake

SLEEP_ALLOWED = 0x80000000
HELD_AWAKE = 0x80000001


class _Kernel:
    """SetThreadExecutionState as Windows has it: it keeps the state and returns the previous one."""

    def __init__(self):
        self.state = SLEEP_ALLOWED
        self.fails_on = ()

    def SetThreadExecutionState(self, flags):
        if flags in self.fails_on:
            return 0
        previous, self.state = self.state, flags
        return previous


@pytest.fixture
def pc(monkeypatch):
    """Put ``keep_awake`` on another system and power source; returns the function that does it."""
    def install(platform, battery=None, **fakes):
        monkeypatch.setattr(keep_awake, 'sys', SimpleNamespace(platform=platform))
        monkeypatch.setattr(psutil, 'sensors_battery', lambda: battery, raising=False)
        for name, fake in fakes.items():
            monkeypatch.setattr(keep_awake, name, fake)
    return install


@pytest.fixture
def kernel(pc):
    fake = _Kernel()
    pc('win32', ctypes=SimpleNamespace(windll=SimpleNamespace(kernel32=fake)))
    return fake


@pytest.fixture
def lock(tmp_path):
    return facet.LibraryLock(str(tmp_path / 'photos.db'), kind='scan')


@pytest.fixture
def keep_awake_log(caplog):
    """The levels of what the module logged so far."""
    caplog.set_level(logging.DEBUG, logger=keep_awake.logger.name)
    return lambda: [record.levelname for record in caplog.records if record.name == keep_awake.logger.name]


@pytest.fixture
def run_facet(tmp_path, monkeypatch):
    """Run ``facet.main`` over an empty folder with these options."""
    def run(*options):
        monkeypatch.setattr(sys, 'argv', ['facet.py', str(tmp_path), '--db', str(tmp_path / 'photos.db'), *options])
        facet.main()
    return run


@pytest.mark.parametrize('stopped_by', [RuntimeError, KeyboardInterrupt])
def test_windows_may_sleep_again_after_an_error_or_ctrl_c(kernel, lock, stopped_by):
    with pytest.raises(stopped_by), lock:
        assert kernel.state == HELD_AWAKE
        raise stopped_by
    assert kernel.state == SLEEP_ALLOWED


def test_a_scan_holds_the_pc_awake(kernel, run_facet, monkeypatch):
    states = []
    monkeypatch.setattr(facet, '_run_scan', lambda args, resumed_run: states.append(kernel.state) or True)
    run_facet()
    assert states == [HELD_AWAKE]
    assert kernel.state == SLEEP_ALLOWED


def test_watch_mode_lets_the_pc_sleep_while_it_waits(kernel, run_facet, monkeypatch):
    states = []
    monkeypatch.setattr('processing.watcher.run_watch_loop', lambda *args, **options: states.append(kernel.state) or True)
    with pytest.raises(SystemExit):
        run_facet('--watch')
    assert states == [SLEEP_ALLOWED]


def test_a_job_forced_beside_another_one_holds_the_pc_awake_too(kernel, lock, tmp_path):
    with lock:
        kernel.state = SLEEP_ALLOWED
        with facet.LibraryLock(str(tmp_path / 'photos.db'), kind='recompute', force=True):
            assert kernel.state == HELD_AWAKE
        assert kernel.state == SLEEP_ALLOWED


def test_a_refused_job_does_not_hold_the_pc_awake(kernel, lock, tmp_path):
    with lock:
        kernel.state = SLEEP_ALLOWED
        with pytest.raises(facet.LibraryLockError), facet.LibraryLock(str(tmp_path / 'photos.db'), kind='recompute'):
            pytest.fail('two jobs hold the library')
        assert kernel.state == SLEEP_ALLOWED


@pytest.mark.parametrize('plugged_in, expected', [(True, HELD_AWAKE), (None, HELD_AWAKE), (False, SLEEP_ALLOWED)])
def test_a_laptop_is_held_awake_on_mains_power_only(kernel, pc, lock, plugged_in, expected):
    pc('win32', battery=SimpleNamespace(power_plugged=plugged_in))
    with lock:
        assert kernel.state == expected


@pytest.mark.parametrize('refused', [HELD_AWAKE, SLEEP_ALLOWED])
def test_a_refused_call_is_a_debug_line_and_the_job_goes_on(kernel, lock, keep_awake_log, refused):
    kernel.fails_on = (refused,)
    went_on = False
    with lock:
        went_on = True
    assert went_on
    assert keep_awake_log() == ['DEBUG']


def test_a_mac_runs_caffeinate_until_the_job_ends(pc, lock):
    events = []

    def popen(command, **options):
        events.append(command)
        return SimpleNamespace(terminate=lambda: events.append('terminate'), wait=lambda timeout: events.append('wait'))

    pc('darwin', subprocess=SimpleNamespace(Popen=popen, DEVNULL=subprocess.DEVNULL))
    with lock:
        assert events == [['/usr/bin/caffeinate', '-i', '-w', str(os.getpid())]]
    assert events[1:] == ['terminate', 'wait']


def test_a_mac_on_battery_is_left_alone(pc, lock, keep_awake_log):
    pc('darwin', battery=SimpleNamespace(power_plugged=False), subprocess=None)  # caffeinate would be a debug line
    with lock:
        pass
    assert keep_awake_log() == []


def test_linux_is_left_alone(pc, lock, keep_awake_log):
    pc('linux', ctypes=None, subprocess=None, _on_mains_power=None)  # using one of them would be a debug line
    with lock:
        pass
    assert keep_awake_log() == []


@pytest.mark.skipif(sys.platform != 'win32', reason="asks Windows itself")
def test_windows_itself_reports_the_request_and_its_end(lock, monkeypatch):
    monkeypatch.setattr(keep_awake, '_on_mains_power', lambda: True)
    set_state = ctypes.windll.kernel32.SetThreadExecutionState
    with lock:
        inside = set_state(HELD_AWAKE) & 0xFFFFFFFF
    after = set_state(SLEEP_ALLOWED) & 0xFFFFFFFF
    assert (inside, after) == (HELD_AWAKE, SLEEP_ALLOWED)
