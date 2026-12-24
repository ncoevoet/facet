"""The cores Facet may use: a container's CPU quota (cgroup v2 and v1) and its set of cores."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from utils import cpu_limit, system_memory

CORES = 12
PHYSICAL_CORES = 6


@pytest.fixture
def computer(monkeypatch, tmp_path):
    """A computer with 12 logical cores and no limit; the fixture writes the cgroup files a test names."""
    paths = {'cpu.max': 'CGROUP_V2_CPU_PATH', 'cpu.cfs_quota_us': 'CGROUP_V1_QUOTA_PATH',
             'cpu.cfs_period_us': 'CGROUP_V1_PERIOD_PATH'}
    for name, constant in paths.items():
        monkeypatch.setattr(cpu_limit, constant, str(tmp_path / name))
    monkeypatch.setattr(system_memory, 'PROC_SELF_CGROUP_PATH', str(tmp_path / 'self'))
    monkeypatch.setattr(os, 'cpu_count', lambda: CORES)
    monkeypatch.setattr(os, 'sched_getaffinity', lambda _pid: set(range(CORES)), raising=False)
    monkeypatch.setattr(cpu_limit.psutil, 'cpu_count', lambda logical=True: CORES if logical else PHYSICAL_CORES)
    monkeypatch.delenv(cpu_limit.THREADS_VARIABLE, raising=False)

    def write(files):
        for name, text in files.items():
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f'{text}\n')
    return write


@pytest.mark.parametrize('files, limit', [
    ({'cpu.max': '200000 100000'}, 2),
    ({'cpu.max': '150000 100000'}, 2),
    ({'cpu.max': '50000 100000'}, 1),
    ({'self': '0::/facet.slice/scan.service', 'facet.slice/cpu.max': '300000 100000',
      'facet.slice/scan.service/cpu.max': 'max 100000'}, 3),
    ({'cpu.cfs_quota_us': '400000', 'cpu.cfs_period_us': '100000'}, 4),
    ({'self': '4:memory:/other\n3:cpu,cpuacct:/docker/abc', 'docker/abc/cpu.cfs_quota_us': '200000',
      'docker/abc/cpu.cfs_period_us': '100000'}, 2),
    ({'cpu.max': 'max 100000', 'cpu.cfs_quota_us': '200000', 'cpu.cfs_period_us': '100000'}, None),
    ({'cpu.cfs_quota_us': '-1', 'cpu.cfs_period_us': '100000'}, None),
    ({'cpu.max': '1200000 100000'}, None),
    ({'cpu.max': 'unreadable'}, None),
    ({}, None),
], ids=['two cores', 'one and a half', 'half a core', 'set on the parent', 'cgroup v1', 'nested cgroup v1',
        'v2 goes before v1', 'no v1 limit', 'as many as the computer has', 'unknown text', 'no files'])
def test_the_limit_of_a_container(computer, files, limit):
    computer(files)
    assert cpu_limit.cpu_limit() == limit
    assert cpu_limit.usable_cores() == (limit or CORES)


def test_a_set_of_cores_is_a_limit_and_the_smaller_one_counts(computer, monkeypatch):
    monkeypatch.setattr(os, 'sched_getaffinity', lambda _pid: {0, 1, 2})
    assert cpu_limit.usable_cores() == 3
    computer({'cpu.max': '200000 100000'})
    assert cpu_limit.usable_cores() == 2


def test_a_system_that_cannot_tell_has_no_limit(computer, monkeypatch):
    """Windows and macOS have neither cgroups nor ``sched_getaffinity``."""
    monkeypatch.delattr(os, 'sched_getaffinity')
    assert (cpu_limit.cpu_limit(), cpu_limit.usable_cores()) == (None, CORES)


@pytest.mark.parametrize('quota, users_own, threads', [
    ('200000', None, '2'), ('800000', None, str(PHYSICAL_CORES)), ('max', None, None), ('200000', '5', '5'),
], ids=['limited', 'more than the physical cores', 'no limit', 'set by the user'])
def test_the_threads_of_numpy_and_pytorch(computer, monkeypatch, quota, users_own, threads):
    computer({'cpu.max': f'{quota} 100000'})
    if users_own:
        monkeypatch.setenv(cpu_limit.THREADS_VARIABLE, users_own)
    else:   # so that monkeypatch removes what the call sets
        monkeypatch.setenv(cpu_limit.THREADS_VARIABLE, '')
        monkeypatch.delenv(cpu_limit.THREADS_VARIABLE)
    cpu_limit.limit_library_threads()
    assert os.environ.get(cpu_limit.THREADS_VARIABLE) == threads


def test_without_psutil_the_limit_counts_alone(computer, monkeypatch):
    computer({'cpu.max': '800000 100000'})
    monkeypatch.setattr(cpu_limit, 'HAS_PSUTIL', False)
    assert cpu_limit.library_threads() == 8


ENTRY = """
import importlib, importlib.abc, os, sys

class Watch(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path, target=None):
        if name in ('numpy', 'torch') and name not in seen:
            seen[name] = os.environ.get('OMP_NUM_THREADS')

seen = {}
sys.meta_path.insert(0, Watch())
os.cpu_count, os.sched_getaffinity = lambda: 8, lambda _pid: {0}
if sys.argv[2] == 'missing':
    sys.modules['psutil'] = None
importlib.import_module(sys.argv[1])
assert seen and set(seen.values()) == {'1'}, seen
"""


@pytest.mark.parametrize('module, psutil', [
    *((module, 'installed') for module in ('facet', 'api', 'models.model_manager', 'database', 'validate_db', 'calibrate')),
    ('facet', 'missing'), ('api', 'missing'),
])
def test_the_limit_is_set_before_numpy_and_pytorch_load(module, psutil):
    """Both read it only once, so every program has to import ``utils.cpu_limit`` first."""
    environment = {name: value for name, value in os.environ.items() if name != 'OMP_NUM_THREADS'}
    done = subprocess.run([sys.executable, '-c', ENTRY, module, psutil], cwd=Path(__file__).parent.parent,
                          env=environment, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
