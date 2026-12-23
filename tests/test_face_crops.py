"""New face crops are never enlarged; --shrink-face-thumbnails converts stored ones."""

import io
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing, contextmanager
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from db import face_crops
from db.face_crops import shrink_face_thumbnails, source_long_side
from db.schema import init_database
from facet import LibraryLock
from utils.image_transforms import crop_face_with_padding


def _noise(height, width, seed=0):
    rng = np.random.default_rng(seed)
    coarse = rng.integers(0, 255, (max(2, height // 8), max(2, width // 8), 3), dtype=np.uint8)
    return cv2.resize(coarse, (width, height), interpolation=cv2.INTER_CUBIC)


def _jpeg(image, quality):
    return cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()


def _size(blob):
    with Image.open(io.BytesIO(blob)) as image:
        return image.size


def _enlarged(box_w=50, box_h=60, quality=90, long_side=640):
    """What the old scanner stored: the padded box enlarged to ``long_side``."""
    w, h = box_w + 2 * int(box_w * 0.3), box_h + 2 * int(box_h * 0.3)
    scale = long_side / max(w, h)
    source = _noise(h, w)
    return _jpeg(cv2.resize(source, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA), quality)


BOX = (100, 100, 150, 160)   # padded: 80 x 96


@pytest.mark.parametrize('use_cv2', [True, False])
def test_small_face_is_not_enlarged(use_cv2):
    image = _noise(400, 400)
    if not use_cv2:
        image = Image.fromarray(image)
    crop = crop_face_with_padding(image, BOX, 0.3, 640, 80, use_cv2=use_cv2)
    assert _size(crop) == (80, 96)


@pytest.mark.parametrize('use_cv2', [True, False])
def test_large_face_is_shrunk_to_the_maximum(use_cv2):
    image = _noise(1200, 1200)
    if not use_cv2:
        image = Image.fromarray(image)
    crop = crop_face_with_padding(image, (200, 200, 800, 900), 0.3, 640, 80, use_cv2=use_cv2)
    assert max(_size(crop)) == 640


@pytest.fixture
def library(tmp_path):
    db = str(tmp_path / 'library.db')
    init_database(db)
    conn = sqlite3.connect(db)
    conn.execute("INSERT INTO photos (path, image_width, image_height) VALUES ('/p/a.jpg', 4000, 3000)")
    yield db, conn
    conn.close()


def _add_face(conn, blob, box=BOX, **extra):
    columns = {'photo_path': '/p/a.jpg', 'face_index': conn.execute('SELECT COUNT(*) FROM faces').fetchone()[0],
               'embedding': b'e' * 16, 'bbox_x1': box[0], 'bbox_y1': box[1], 'bbox_x2': box[2],
               'bbox_y2': box[3], 'landmark_2d_106': b'l' * 848, 'face_thumbnail': blob, **extra}
    face_id = conn.execute(
        f"INSERT INTO faces ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
        list(columns.values())).lastrowid
    conn.commit()
    return face_id


def _add_person(conn, face_id, blob):
    person_id = conn.execute(
        'INSERT INTO persons (name, representative_face_id, face_count, face_thumbnail) VALUES (?, ?, 1, ?)',
        ('x', face_id, blob)).lastrowid
    conn.commit()
    return person_id


def _crop(conn, face_id):
    return conn.execute('SELECT face_thumbnail FROM faces WHERE id = ?', (face_id,)).fetchone()[0]


def _person_crop(conn, person_id):
    return conn.execute('SELECT face_thumbnail FROM persons WHERE id = ?', (person_id,)).fetchone()[0]


def _convert(db, **kwargs):
    return shrink_face_thumbnails(db, max_size=640, quality=80, **kwargs)


def test_enlarged_crop_and_person_copy_go_back_to_source_size(library):
    db, conn = library
    old = _enlarged()
    face = _add_face(conn, old)
    person = _add_person(conn, face, old)
    before = conn.execute('SELECT bbox_x1, bbox_y1, bbox_x2, bbox_y2, landmark_2d_106, embedding FROM faces').fetchall()

    stats = _convert(db)

    assert _size(_crop(conn, face)) == (80, 96)
    assert _person_crop(conn, person) == _crop(conn, face)
    assert (stats['faces'], stats['persons'], stats['resized']) == (1, 1, 1)
    assert stats['bytes_saved'] == 2 * (len(old) - len(_crop(conn, face)))
    after = conn.execute('SELECT bbox_x1, bbox_y1, bbox_x2, bbox_y2, landmark_2d_106, embedding FROM faces').fetchall()
    assert after == before


def test_second_run_writes_nothing(library):
    db, conn = library
    old = _enlarged()
    face = _add_face(conn, old)
    _add_person(conn, face, old)
    _add_face(conn, _jpeg(_noise(640, 533), 90), box=(0, 0, 2000, 2400))
    _convert(db)
    version = conn.execute('PRAGMA data_version').fetchone()[0]

    stats = _convert(db)

    assert conn.execute('PRAGMA data_version').fetchone()[0] == version
    assert (stats['faces'], stats['persons'], stats['already']) == (0, 0, 2)


@pytest.mark.parametrize('case', ['manual', 'other_space', 'turned', 'no_box'])
def test_untrusted_box_keeps_the_pixel_size(library, case):
    db, conn = library
    old = _enlarged()
    extra, box = {}, BOX
    if case == 'manual':
        extra = {'is_manual': 1}
    elif case == 'other_space':
        box = (100, 100, 200, 140)      # not the shape of the stored crop
    elif case == 'turned':
        box = (100, 100, 160, 150)      # width and height swapped
    else:
        box = (None, None, None, None)
    face = _add_face(conn, old, box=box, **extra)

    stats = _convert(db)

    assert _size(_crop(conn, face)) == _size(old)
    assert len(_crop(conn, face)) < len(old)
    assert stats['recompressed'] == 1


def test_face_clamped_at_the_image_edge_uses_the_clamped_size():
    face = {'bbox_x1': 3950, 'bbox_y1': 100, 'bbox_x2': 4000, 'bbox_y2': 160,
            'is_manual': 0, 'image_width': 4000, 'image_height': 3000}
    # padded box 80 x 96, of which 65 x 96 is inside the image
    assert source_long_side(face, (433, 640), 0.3) == 96
    assert source_long_side(dict(face, bbox_x1=3900, bbox_x2=3950), (433, 640), 0.3) is None


@pytest.mark.parametrize('width, height', [(None, None), (100, 3000)], ids=['unknown size', 'box outside it'])
def test_face_at_the_left_edge_of_an_untrusted_frame_is_clamped_there_only(width, height):
    face = {'bbox_x1': 10, 'bbox_y1': 100, 'bbox_x2': 110, 'bbox_y2': 160,
            'is_manual': 0, 'image_width': width, 'image_height': height}
    # padded box 160 x 96, of which 140 x 96 lies right of the left edge
    assert source_long_side(face, (640, 439), 0.3) == 140


def test_crop_is_never_replaced_by_a_larger_or_unreadable_one(library):
    db, conn = library
    tiny = _jpeg(_noise(96, 80), 100)
    flat = io.BytesIO()
    Image.new('L', (80, 96), 128).save(flat, format='JPEG', quality=90, optimize=True)
    kept = _add_face(conn, flat.getvalue())
    broken = _add_face(conn, b'not a jpeg')
    cut = _add_face(conn, tiny[:200])

    stats = _convert(db)

    assert _crop(conn, kept) == flat.getvalue()
    assert _crop(conn, broken) == b'not a jpeg'
    assert _crop(conn, cut) == tiny[:200]
    assert stats['not_smaller'] + stats['unreadable'] == 3 and stats['faces'] == 0


def test_dry_run_reports_the_saving_and_changes_nothing(library):
    db, conn = library
    old = _enlarged()
    face = _add_face(conn, old)
    _add_person(conn, face, old)
    version = conn.execute('PRAGMA data_version').fetchone()[0]

    preview = _convert(db, dry_run=True)

    assert conn.execute('PRAGMA data_version').fetchone()[0] == version
    assert _convert(db) == preview


def test_interrupted_run_keeps_done_batches_and_resumes(library, monkeypatch):
    db, conn = library
    old = _enlarged()
    faces = [_add_face(conn, old) for _ in range(4)]
    real = cv2.imencode
    calls = []

    def stop_in_second_batch(*args):
        calls.append(1)
        if len(calls) > 2:
            raise KeyboardInterrupt
        return real(*args)

    monkeypatch.setattr(cv2, 'imencode', stop_in_second_batch)
    with pytest.raises(KeyboardInterrupt):
        _convert(db, batch_size=2)
    assert [_size(_crop(conn, f)) == (80, 96) for f in faces] == [True, True, False, False]
    monkeypatch.setattr(cv2, 'imencode', real)

    stats = _convert(db, batch_size=2)

    assert (stats['faces'], stats['already']) == (2, 2)


def test_person_crop_that_is_not_a_face_copy_keeps_its_size(library):
    db, conn = library
    face = _add_face(conn, _enlarged())
    other = _jpeg(_noise(640, 533, seed=3), 90)
    person = _add_person(conn, face, other)

    _convert(db)

    assert _size(_person_crop(conn, person)) == _size(other)
    assert len(_person_crop(conn, person)) < len(other)


def test_a_crop_changed_while_converting_is_left_alone(library, monkeypatch):
    db, conn = library
    face = _add_face(conn, _enlarged())
    newer = _jpeg(_noise(96, 80, seed=9), 80)
    real = cv2.imencode

    def viewer_writes_first(*args):
        # Runs in a worker thread, so it needs its own connection, as the viewer would.
        with sqlite3.connect(db) as viewer:
            viewer.execute('UPDATE faces SET face_thumbnail = ? WHERE id = ?', (newer, face))
        viewer.close()
        return real(*args)

    monkeypatch.setattr(cv2, 'imencode', viewer_writes_first)

    stats = _convert(db)

    assert _crop(conn, face) == newer
    assert stats['faces'] == 0


def _persons_reads(monkeypatch, db, dry_run):
    """SELECT statements naming ``persons`` that one conversion runs."""
    statements = []
    real = face_crops.get_connection

    @contextmanager
    def traced(*args, **kwargs):
        with real(*args, **kwargs) as conn:
            conn.set_trace_callback(statements.append)
            yield conn

    monkeypatch.setattr(face_crops, 'get_connection', traced)
    _convert(db, dry_run=dry_run)
    monkeypatch.setattr(face_crops, 'get_connection', real)
    return sum(1 for sql in statements if sql.lstrip().upper().startswith('SELECT') and 'persons' in sql)


@pytest.mark.parametrize('dry_run', [True, False])
def test_persons_queries_do_not_grow_with_the_faces_of_a_batch(library, monkeypatch, dry_run):
    db, conn = library
    old = _enlarged()
    _add_person(conn, _add_face(conn, old), old)
    few = _persons_reads(monkeypatch, db, dry_run=True)
    for _ in range(12):
        _add_person(conn, _add_face(conn, old), old)

    assert _persons_reads(monkeypatch, db, dry_run) == few


def test_a_configured_padding_below_the_scanned_one_is_not_believed(library):
    db, conn = library
    face = _add_face(conn, _enlarged())

    _convert(db, padding=0.1)

    assert _size(_crop(conn, face)) == (80, 96)


def test_a_person_crop_changed_while_converting_is_left_alone(library, monkeypatch):
    db, conn = library
    person = _add_person(conn, None, _jpeg(_noise(640, 533), 90))
    newer = _jpeg(_noise(96, 80, seed=9), 80)
    real = cv2.imencode

    def viewer_writes_first(*args):
        with closing(sqlite3.connect(db)) as viewer, viewer:
            viewer.execute('UPDATE persons SET face_thumbnail = ? WHERE id = ?', (newer, person))
        return real(*args)

    monkeypatch.setattr(cv2, 'imencode', viewer_writes_first)

    stats = _convert(db)

    assert _person_crop(conn, person) == newer
    assert stats['persons'] == 0


def test_a_face_and_its_person_copy_are_committed_together(library):
    db, conn = library
    old = _enlarged()
    face = _add_face(conn, old)
    _add_person(conn, face, old)
    conn.execute("CREATE TRIGGER stop_person BEFORE UPDATE ON persons BEGIN SELECT RAISE(ABORT, 'stop'); END")
    conn.commit()

    with pytest.raises(sqlite3.DatabaseError):
        _convert(db)

    assert _crop(conn, face) == old


def _png():
    return cv2.imencode('.png', _noise(96, 80))[1].tobytes()


def _claims_65535_pixels():
    blob = bytearray(_enlarged())
    frame = blob.index(b'\xff\xc0')           # SOF0: marker, length, precision, height, width
    blob[frame + 5:frame + 9] = b'\xff' * 4
    return bytes(blob)


@pytest.mark.parametrize('blob', [_png(), b'', 'text', _enlarged()[:-200], _claims_65535_pixels()],
                         ids=['png', 'empty', 'text', 'cut', 'huge'])
def test_a_crop_that_is_not_a_whole_jpeg_is_left_and_counted(library, blob):
    db, conn = library
    bad = _add_face(conn, blob)
    person = _add_person(conn, None, blob)
    good = _add_face(conn, _enlarged())

    preview = _convert(db, dry_run=True)
    stats = _convert(db)

    assert preview['unreadable'] == stats['unreadable'] == 2
    assert _crop(conn, bad) == blob and _person_crop(conn, person) == blob
    assert _size(_crop(conn, good)) == (80, 96)


ROOT = Path(__file__).resolve().parents[1]


def _cli(db, *args, config=None):
    config_path = Path(db).parent / 'config.json'
    config_path.write_text(json.dumps(config or {}), encoding='utf-8')
    env = {**os.environ, 'DB_PATH': db, 'FACET_CONFIG': str(config_path)}
    return subprocess.run([sys.executable, str(ROOT / 'database.py'), '--db', db,
                           '--shrink-face-thumbnails', *args],
                          cwd=Path(db).parent, env=env, capture_output=True, text=True,
                          encoding='utf-8', timeout=120)


def test_cli_waits_for_no_other_library_job_unless_it_only_counts(library):
    db, conn = library
    old = _enlarged()
    face = _add_face(conn, old)

    with LibraryLock(db, kind='scan'):
        run = _cli(db)
        preview = _cli(db, '--dry-run')

    assert run.returncode == 75, run.stderr
    assert preview.returncode == 0, preview.stderr
    assert 'Would convert 1 face crop(s)' in preview.stdout + preview.stderr
    assert _crop(conn, face) == old


def test_cli_names_the_converted_library_in_the_vacuum_hint(library):
    db, conn = library
    _add_face(conn, _enlarged())

    proc = _cli(db)

    assert proc.returncode == 0, proc.stderr
    assert f'python database.py --db "{db}" --vacuum' in proc.stdout + proc.stderr


def test_cli_counts_unreadable_crops_in_its_summary(library):
    db, conn = library
    _add_face(conn, _png())

    proc = _cli(db)

    assert proc.returncode == 0, proc.stderr
    assert '1 unreadable (not a whole JPEG)' in proc.stdout + proc.stderr


def test_cli_uses_the_configured_padding(library):
    db, conn = library
    padded = _jpeg(_noise(120, 100), 90)    # the box padded by 0.5, at its own size
    face = _add_face(conn, padded)

    proc = _cli(db, config={'face_processing': {'crop_padding': 0.5}})

    assert proc.returncode == 0, proc.stderr
    assert _size(_crop(conn, face)) == (100, 120)


def test_cli_stops_with_a_message_when_the_database_stays_locked(library):
    db, conn = library
    old = _enlarged()
    face = _add_face(conn, old)
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('BEGIN IMMEDIATE')

    proc = _cli(db)
    conn.rollback()

    assert proc.returncode == 1, proc.stderr
    assert 'run the same command again to continue' in proc.stderr
    assert 'Traceback' not in proc.stderr
    assert _crop(conn, face) == old


@pytest.mark.parametrize('args', [(), ('--dry-run',)], ids=['real', 'dry_run'])
def test_cli_creates_nothing_at_a_mistyped_path(tmp_path, args):
    proc = _cli(str(tmp_path / 'mistyped.db'), *args)

    assert proc.returncode == 1, proc.stderr
    assert 'No database at' in proc.stderr and 'Traceback' not in proc.stderr
    assert [path.name for path in tmp_path.iterdir()] == ['config.json']


@pytest.mark.parametrize('args', [(), ('--dry-run',)], ids=['real', 'dry_run'])
def test_cli_explains_an_older_database(library, args):
    db, conn = library
    for (index,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND sql LIKE '%is_manual%'").fetchall():
        conn.execute(f'DROP INDEX {index}')
    conn.execute('ALTER TABLE faces DROP COLUMN is_manual')
    conn.commit()

    proc = _cli(db, *args)

    assert proc.returncode == 1, proc.stderr
    assert 'no such column' in proc.stderr and f'python database.py --db "{db}"' in proc.stderr
    assert 'Traceback' not in proc.stderr
