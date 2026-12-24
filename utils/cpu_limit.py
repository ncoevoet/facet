"""How many processor cores this process may use.

``os.cpu_count()`` counts the cores of the computer, also in a container started with ``--cpus 2``.
PyTorch, OpenBLAS, OpenVINO and ONNX Runtime do the same, and with more threads than the limit
allows the kernel pauses the whole process many times a second. Without a limit, nothing here
changes a thread count.

Importing this module limits NumPy and PyTorch, so it has to come before they are loaded.
"""

from __future__ import annotations

import math
import os

try:
    import psutil
    HAS_PSUTIL = True
except ImportError:
    HAS_PSUTIL = False

from utils.system_memory import cgroup_files, read_first_line, self_cgroups

CGROUP_V2_CPU_PATH = '/sys/fs/cgroup/cpu.max'
CGROUP_V1_QUOTA_PATH = '/sys/fs/cgroup/cpu/cpu.cfs_quota_us'
CGROUP_V1_PERIOD_PATH = '/sys/fs/cgroup/cpu/cpu.cfs_period_us'
# PyTorch, OpenMP, OpenBLAS and MKL all read it, once, when they are loaded.
THREADS_VARIABLE = 'OMP_NUM_THREADS'


def _cores(quota: str | None, period: str | None) -> int | None:
    """The quota in whole cores, rounded up, or None where it states no limit (``max``, ``-1``)."""
    try:
        cores = int(quota or '') / int(period or '')
    except (ValueError, ZeroDivisionError):
        return None
    return math.ceil(cores) if cores > 0 else None


def _quotas() -> list[int]:
    """The CPU quota of every cgroup from this process's own up to the root, where one is set."""
    own = self_cgroups()
    v2 = [line.split() for path in cgroup_files(CGROUP_V2_CPU_PATH, own.v2) if (line := read_first_line(path))]
    found = [_cores(*fields) for fields in v2 if len(fields) == 2]
    if not v2:
        found = [_cores(read_first_line(quota), read_first_line(period)) for quota, period in zip(
            cgroup_files(CGROUP_V1_QUOTA_PATH, own.v1_cpu), cgroup_files(CGROUP_V1_PERIOD_PATH, own.v1_cpu))]
    return [cores for cores in found if cores is not None]


def cpu_limit() -> int | None:
    """The cores this process is limited to, at least 1, or None where it may use the whole computer."""
    limits = _quotas()
    if hasattr(os, 'sched_getaffinity'):
        limits.append(len(os.sched_getaffinity(0)))
    limit = min(limits, default=0)
    return limit if 0 < limit < (os.cpu_count() or 1) else None


def usable_cores() -> int:
    return cpu_limit() or os.cpu_count() or 1


def library_threads() -> int | None:
    """The threads a model library may start under the limit, or None to leave it its own default.

    That default is one per physical core, which a limit above it must not raise. Without psutil the
    physical cores are unknown and the limit counts alone.
    """
    limit = cpu_limit()
    physical = psutil.cpu_count(logical=False) if HAS_PSUTIL else None
    return limit and min(limit, physical or limit)


def limit_library_threads() -> None:
    """Limit NumPy and PyTorch. A number the user has set stays."""
    threads = library_threads()
    if threads is not None:
        os.environ.setdefault(THREADS_VARIABLE, str(threads))


limit_library_threads()
