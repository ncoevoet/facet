"""Keep the PC awake while a library job runs: Windows and macOS do not count a busy processor or disk as use."""

import ctypes
import logging
import os
import subprocess
import sys
from collections.abc import Callable

logger = logging.getLogger("facet.keep_awake")

_ES_SYSTEM_REQUIRED = 0x00000001
_ES_CONTINUOUS = 0x80000000


def _on_mains_power() -> bool:
    import psutil  # a viewer-only install may lack it
    battery = psutil.sensors_battery()
    return battery is None or battery.power_plugged is not False


def _set_windows_state(flags: int) -> None:
    if sys.platform == 'win32' and not ctypes.windll.kernel32.SetThreadExecutionState(flags):
        raise OSError("SetThreadExecutionState failed")


def _end_process(process: subprocess.Popen) -> None:
    process.terminate()
    process.wait(timeout=5)


class KeepAwake:
    """Holds off the system's sleep timer between ``start`` and ``stop``; the display may still switch off.

    Only on mains power, which is read once, by ``start``. Call both on the same thread: Windows
    ties the request to the thread that made it, and drops it when that thread ends. Linux is left
    alone. An error is a debug line, because the job matters more than the sleep timer.
    """

    def __init__(self) -> None:
        self._end: Callable[[], None] | None = None

    def start(self) -> None:
        try:
            if sys.platform == 'win32' and _on_mains_power():
                _set_windows_state(_ES_CONTINUOUS | _ES_SYSTEM_REQUIRED)
                self._end = lambda: _set_windows_state(_ES_CONTINUOUS)
            elif sys.platform == 'darwin' and _on_mains_power():
                # -w: it also ends with this process, however that ends.
                process = subprocess.Popen(
                    ['/usr/bin/caffeinate', '-i', '-w', str(os.getpid())],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self._end = lambda: _end_process(process)
        except Exception as ex:
            logger.debug("Cannot keep the PC awake: %s", ex)

    def stop(self) -> None:
        end, self._end = self._end, None
        try:
            if end is not None:
                end()
        except Exception as ex:
            logger.debug("Cannot give the sleep timer back: %s", ex)
