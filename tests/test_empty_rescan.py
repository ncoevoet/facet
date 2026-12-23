"""A rescan that finds nothing to do must not pay for PyTorch, the models' packages and the scorer."""

from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

from PIL import Image
import pytest

import facet
from config import ScoringConfig
from db.schema import PHOTOS_COLUMNS, init_database
from db.thumbnails import save_thumbnails
from processing.progress import parse_progress_line
from processing.scorer import Facet
from utils.image_transforms import generate_photo_thumbnail

REPO = Path(facet.__file__).parent
REFUSED = 9
# A scan in a process that has imported nothing yet. Building the scorer imports both modules; the first import ends it.
SCAN = f"""
import os, sys
class Guard:
    @staticmethod
    def find_spec(name, path=None, target=None):
        if name in ('torch', 'cv2'):
            print('import of', name, flush=True)
            os._exit({REFUSED})
sys.meta_path.insert(0, Guard)
import facet
facet.main()
"""


@pytest.fixture
def library(tmp_path):
    """A folder with one photo the database knows, and the arguments of a scan of it."""
    folder, db, config = tmp_path / 'photos', tmp_path / 'library.db', tmp_path / 'scoring_config.json'
    folder.mkdir()
    (folder / 'known.jpg').write_bytes(b'fixture')
    config.write_text('{}', encoding='utf-8')
    init_database(str(db))
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("INSERT INTO photos (path, filename, file_size) VALUES (?, 'known.jpg', ?)",
                     (str((folder / 'known.jpg').resolve()), len(b'fixture')))
    return folder, db, [str(folder), '--db', str(db), '--config', str(config)]


def _fresh_scan(args):
    env = {name: value for name, value in os.environ.items() if name != 'FACET_VRAM_PROFILE'}
    return subprocess.run([sys.executable, '-c', SCAN, *args], cwd=REPO, env=env, timeout=120,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding='utf-8', errors='replace')


# With the shipped 'auto' profile, --single-pass asks PyTorch for the size of the GPU.
@pytest.mark.parametrize('flags', [(), ('--single-pass',), ('--dry-run',)], ids=['plain', 'single-pass', 'dry-run'])
def test_a_rescan_without_new_files_loads_neither_pytorch_nor_opencv(library, flags):
    _, _, args = library
    scan = _fresh_scan([*args, *flags])
    assert scan.returncode == 0, scan.stdout
    assert 'No new files to process.' in scan.stdout
    events = [event for event in map(parse_progress_line, scan.stdout.splitlines()) if event]
    assert events == [{'phase': 'gather'}, {'phase': 'done', 'saved': 0}]


def test_a_rescan_after_a_metadata_write_loads_neither_pytorch_nor_opencv(library):
    folder, db, args = library
    photo, picture = folder / 'known.jpg', Image.radial_gradient('L').convert('RGB')
    picture.save(photo, comment=b'rated ***')
    os.utime(photo, (1e9, 1e9))  # A file changed a moment ago would wait for the next scan.
    with closing(sqlite3.connect(db)) as conn, conn:
        save_thumbnails(conn, [(str(photo.resolve()), generate_photo_thumbnail(picture))])
    scan = _fresh_scan(args)
    assert scan.returncode == 0, scan.stdout
    assert '0 photos were edited or replaced and are scored again, 1 kept their picture.' in scan.stdout
    assert 'No new files to process.' in scan.stdout
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute('SELECT file_size FROM photos').fetchall() == [(photo.stat().st_size,)]


def test_a_rescan_with_a_new_file_reaches_the_scorer(library):
    folder, _, args = library
    (folder / 'new.jpg').write_bytes(b'fixture')
    scan = _fresh_scan(args)
    assert scan.returncode == REFUSED, scan.stdout
    assert 'Found 2 total, processing 1 new or edited files.' in scan.stdout
    assert 'Config version: ' in scan.stdout  # The first line the scorer logs.


def _scan(monkeypatch, args):
    monkeypatch.setattr(sys, 'argv', ['facet.py', *args])
    facet.main()


def test_a_scan_that_finds_nothing_still_prepares_a_new_library(library, monkeypatch, caplog):
    folder, db, args = library
    (folder / 'known.jpg').unlink()
    db.unlink()
    with caplog.at_level('INFO', logger='facet'):
        _scan(monkeypatch, args)
    assert 'No new files to process.' in caplog.messages
    with closing(sqlite3.connect(db)) as conn:
        columns = {row[1] for row in conn.execute('PRAGMA table_info(photos)')}
    assert columns == {name for name, _ in PHOTOS_COLUMNS}


def test_a_library_of_an_older_release_is_upgraded_before_the_folders_are_read(library, monkeypatch):
    _, db, args = library
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute('DROP TABLE photo_file_state')
    gather, upgraded = facet._gather_scan_files, []

    def recording(*folders, **options):
        with closing(sqlite3.connect(db)) as conn:
            upgraded.append(conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE name = 'photo_file_state'").fetchone())
        return gather(*folders, **options)
    monkeypatch.setattr(facet, '_gather_scan_files', recording)
    _scan(monkeypatch, args)
    assert upgraded == [(1,)]


def test_the_scorer_scores_with_the_configuration_it_is_given(library):
    _, db, args = library
    config = ScoringConfig(args[-1], validate=False)
    assert Facet(db_path=str(db), config=config, lightweight=True).config is config
