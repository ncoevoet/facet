"""Shared helpers of the sidecar tests: jobs, and ExifTool as Facet runs it."""
import json
import threading
import time

import pytest

from processing.xmp_export import exiftool_available, exiftool_defective_version
from utils.exiftool_process import run_exiftool_process

needs_exiftool = pytest.mark.skipif(
    not exiftool_available() or exiftool_defective_version() is not None, reason='needs a safe exiftool')


def _exiftool(*arguments):
    # Through Facet's runner, which carries text as UTF-8 whatever character set the machine uses.
    result = run_exiftool_process(['exiftool', *arguments], timeout=60)
    assert result.returncode == 0, result.stderr
    return result.stdout


def set_tags(path, *assignments):
    _exiftool('-q', '-m', '-overwrite_original', *assignments, path)


def read_tags(path, *tags):
    return json.loads(_exiftool('-json', *tags, path))[0]


def settle_sidecar_job(db_path, job_id, owner, timeout=5):
    """Wait until the job is terminal AND its worker has released the library lock."""
    from api import sidecar_jobs
    from facet import library_job_holder
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = sidecar_jobs.status(db_path, job_id, owner)
        if result['state'] != 'running' and library_job_holder(db_path) is None:
            return result
        threading.Event().wait(0.005)
    pytest.fail('sidecar worker did not finish and release its library lock')
