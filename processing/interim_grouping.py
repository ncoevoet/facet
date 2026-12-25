"""Burst and bracket groups while a very long scan is still running.

The library-wide steps run after the last photo, which in the first scan of a large library is
days away: until then the gallery shows every frame of every burst and bracket. ``InterimGrouping``
runs those two passes between chunks as well. The steps at the end run as always and settle every
row again, so a set cut by a chunk border is whole at the end.
"""

import gc
import logging
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager

from db.connection import get_connection
from processing.scorer import process_bursts
from utils.panorama import KINDS as PANORAMA_KINDS
from utils.sequence import detect_sequences
from utils.system_memory import (
    BYTES_PER_GB, commit_headroom_bytes, effective_memory, release_freed_heap)

logger = logging.getLogger("facet.interim_grouping")

MIN_INTERVAL_SECONDS = 2 * 3600
# The next pass waits this many times as long as the last one took: under 1 % of the scan.
WAIT_PER_PASS_SECOND = 100
# Measured: 2.9 KB per photo with 100,000 rows. ``burst_detection.embedding_cosine_threshold``
# (off by default) also holds the vectors, up to 4.6 KB each.
BYTES_PER_PHOTO = 8000
MEMORY_LEFT_FREE_BYTES = BYTES_PER_GB

_PASS_LOGGERS = ("facet.config", "facet.scorer", "facet.sequence")


@contextmanager
def _without_pass_details() -> Iterator[None]:
    """The passes log their settings and counts for a run of their own; here one line says it all."""
    loggers = [logging.getLogger(name) for name in _PASS_LOGGERS]
    levels = [log.level for log in loggers]
    try:
        for log in loggers:
            log.setLevel(logging.WARNING)
        yield
    finally:
        for log, level in zip(loggers, levels):
            log.setLevel(level)


def _enough_memory(photos: int) -> bool:
    commit = commit_headroom_bytes()
    free = effective_memory().available
    if commit is not None:
        free = min(free, commit)
    return free >= photos * BYTES_PER_PHOTO + MEMORY_LEFT_FREE_BYTES


class InterimGrouping:
    """Groups the photos saved so far, between two chunks of a scan. Create it as the scan starts."""

    def __init__(self, db_path: str, config_path: str | None) -> None:
        self._db_path = db_path
        self._config_path = config_path
        self._not_before = time.monotonic() + MIN_INTERVAL_SECONDS

    def after_chunk(self, processed: int, total: int) -> None:
        """Run the passes if it is time. A pass that fails is a warning; the scan goes on.

        A pass that gave way to a decision made in the viewer is tried again sooner than after
        ``MIN_INTERVAL_SECONDS``: it goes through as soon as nobody is culling.
        """
        start = time.monotonic()
        if processed >= total or start < self._not_before or not self._possible():
            return
        gave_way = False
        try:
            with _without_pass_details():
                bursts = process_bursts(self._db_path, self._config_path, scan_goes_on=True)
                gave_way = bursts is None
                brackets = None if gave_way else detect_sequences(self._db_path, self._config_path)
        except Exception:
            logger.warning("Could not group the photos scanned so far; the scan goes on, and they "
                           "are grouped when it ends.", exc_info=True)
        else:
            if gave_way:
                logger.debug("Did not group the photos scanned so far: somebody decided about photos meanwhile.")
            else:
                logger.info("Grouped the photos scanned so far (%d of %d): %d bursts, %d brackets, in %.0f s. "
                            "The scan goes on.", processed, total, bursts,
                            brackets['sets'] if brackets else 0, time.monotonic() - start)
        gc.collect()
        release_freed_heap()
        end = time.monotonic()
        pause = WAIT_PER_PASS_SECOND * (end - start)
        self._not_before = end + (pause if gave_way else max(MIN_INTERVAL_SECONDS, pause))

    def _possible(self) -> bool:
        # macOS counts memory it has to swap out first as available (see ``swap_used_bytes``).
        if sys.platform == 'darwin':
            return False
        try:
            with get_connection(self._db_path, row_factory=False) as conn:
                # The bracket pass takes the frames of an HDR panorama for brackets until the panorama
                # pass, which is too slow to run here, has put them right.
                if conn.execute("SELECT 1 FROM photos WHERE sequence_kind IN (?, ?) LIMIT 1",
                                PANORAMA_KINDS).fetchone():
                    return False
                (photos,) = conn.execute("SELECT COUNT(*) FROM photos").fetchone()
        except Exception:
            logger.debug("Cannot tell whether the photos can be grouped now", exc_info=True)
            return False
        return _enough_memory(photos)
