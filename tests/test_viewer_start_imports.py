"""The viewer starts without the packages only a weight fit or a scan needs."""

import os
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_START = """
import sys
from api import create_app
create_app()
print('loaded:', *sorted({name.partition('.')[0] for name in sys.modules} & {'scipy', 'torch', 'transformers', 'sklearn'}))
"""


def test_the_viewer_starts_without_scipy_or_a_model_package(tmp_path):
    env = {**os.environ, 'DB_PATH': str(tmp_path / 'library.db'), 'PYTHONDONTWRITEBYTECODE': '1'}
    started = subprocess.run([sys.executable, '-c', _START], cwd=_ROOT, env=env, capture_output=True, text=True, timeout=300)
    assert started.returncode == 0, started.stderr[-2000:]
    assert started.stdout.splitlines()[-1].split() == ['loaded:']
