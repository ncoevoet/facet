"""Threads that decode, shrink and encode stored pictures; Pillow releases the GIL meanwhile."""

import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

_WORKERS = min(8, os.cpu_count() or 1)


@contextmanager
def picture_pool():
    pool = ThreadPoolExecutor(max_workers=_WORKERS)
    try:
        yield pool
    finally:
        # Also on Ctrl-C: queued pictures are dropped and the threads are joined.
        pool.shutdown(wait=True, cancel_futures=True)
