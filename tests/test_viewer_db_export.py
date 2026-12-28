"""Incremental viewer-DB export tests.

Covers review findings F30 (a re-export must not wipe ratings entered on a
viewer-only deployment) and F31 (faces extracted after the first export must
reach already-exported photos).
"""

import sqlite3
import threading
import time
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path

import pytest
import numpy as np
from PIL import Image

from db.maintenance import export_viewer_db
from db.schema import init_database
from db.thumbnails import ThumbnailMoveError, get_thumbnail, upgrade_pending_at
from tests._released_library import PHOTOS, make_released_library, photo_path, thumbnail
from tests.conftest import insert_photo
from utils.histogram import HISTOGRAM_BLOB_SIZE, pack_histogram

_A = '/photos/a.jpg'
_B = '/photos/b.jpg'
_USER = 'alice'


def _thumb_bytes(color=(120, 60, 30)):
    img = Image.new('RGB', (640, 640), color)
    buf = BytesIO()
    img.save(buf, format='JPEG', quality=85)
    return buf.getvalue()


def _make_source_db(path):
    init_database(path)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    for p in (_A, _B):
        insert_photo(conn, {'path': p, 'filename': p.rsplit('/', 1)[-1], 'thumbnail': _thumb_bytes(),
                            'star_rating': 0, 'is_favorite': 0, 'is_rejected': 0})
    conn.commit()
    conn.close()


def _spike_histogram(index):
    counts = [0.0] * 256
    counts[index] = 1000.0
    return pack_histogram(counts, counts, counts, counts)


def test_full_export_omits_scanner_job_history_and_incremental_preserves_viewer_local_runs(tmp_path, monkeypatch):
    from db import maintenance
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    with sqlite3.connect(src) as conn:
        conn.execute("INSERT INTO scan_runs(id,status,args_json,viewer_job_id,job_status) VALUES (1,'completed',?,?,'completed')",
                     ('{"directories":["/private/source-library"]}', 'a' * 32))
        conn.execute("INSERT INTO scan_failures(scan_run_id,path,error) VALUES (1,'/private/source.jpg','private diagnostic')")
    # Reproduce the exact previous exclusion policy against the real exporter,
    # then verify the changed policy below. Both artifacts are temporary DBs.
    legacy = str(tmp_path / 'previous-policy.db')
    with monkeypatch.context() as old_policy:
        old_policy.setattr(maintenance, 'VIEWER_EXPORT_EXCLUDED_TABLES', tuple(
            table for table in maintenance.VIEWER_EXPORT_EXCLUDED_TABLES if table not in ('scan_runs', 'scan_failures')))
        export_viewer_db(src, legacy, verbose=False)
        with sqlite3.connect(legacy) as conn:
            assert conn.execute('SELECT path FROM scan_failures').fetchall() == [('/private/source.jpg',)]
    export_viewer_db(src, out, verbose=False)
    assert b'/private/source' not in Path(out).read_bytes()
    init_database(out)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT COUNT(*) FROM scan_runs').fetchone() == (0,)
        assert conn.execute('SELECT COUNT(*) FROM scan_failures').fetchone() == (0,)
        conn.execute("INSERT INTO scan_runs(id,status,args_json,viewer_job_id,job_status) VALUES (2,'failed','{}',?,'failed')", ('b' * 32,))
        conn.execute("INSERT INTO scan_failures(scan_run_id,path,error) VALUES (2,?,'viewer failure')", (_A,))
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT id,viewer_job_id,job_status FROM scan_runs').fetchall() == [(2, 'b' * 32, 'failed')]
        assert conn.execute('SELECT scan_run_id,path FROM scan_failures').fetchall() == [(2, _A)]
    with sqlite3.connect(src) as conn:
        assert conn.execute('SELECT id,viewer_job_id FROM scan_runs').fetchall() == [(1, 'a' * 32)]


def test_export_leaves_out_the_assistant_access_switch(tmp_path):
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    with sqlite3.connect(src) as conn:
        conn.execute("INSERT INTO mcp_access(user_id,enabled,changed_at) VALUES ('alice',0,'now')")
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute("SELECT name FROM sqlite_master WHERE name='mcp_access'").fetchone() is None


def _manual_face(conn, path, person_id, key):
    return conn.execute(
        "INSERT INTO faces(photo_path,face_index,embedding,person_id,is_manual,manual_key,"
        "bbox_x1,bbox_y1,bbox_x2,bbox_y2,manual_width,manual_height,manual_source,face_thumbnail) "
        "VALUES (?,-1,X'',?,1,?,10,10,30,30,100,100,'source',?)",
        (path, person_id, key, _thumb_bytes('blue'))).lastrowid


def test_ignored_detections_export_without_vectors_and_local_undo_survives_old_source(tmp_path):
    from db.ignored_faces import detection_source, ignore_detection, restore_detection
    from utils.manual_face_frame import read_frame
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    init_database(src)
    image = str(tmp_path / 'advert.jpg')
    Image.new('RGB', (100, 80), 'red').save(image)
    with sqlite3.connect(src) as conn:
        conn.row_factory = sqlite3.Row
        insert_photo(conn, {'path': image, 'filename': 'advert.jpg', 'thumbnail': _thumb_bytes(),
                            'image_width': 100, 'image_height': 80})
        conn.execute('INSERT INTO faces(photo_path,face_index,embedding,landmark_2d_106,bbox_x1,bbox_y1,bbox_x2,bbox_y2) '
                     'VALUES (?,0,?,?,10,10,60,60)', (image, b'private-recognition-vector', b'private-landmarks'))
        key = ignore_detection(conn, conn.execute('SELECT * FROM faces').fetchone(), detection_source(read_frame(image)))
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        conn.row_factory = sqlite3.Row
        archived = conn.execute('SELECT * FROM ignored_face_detections WHERE ignore_id=?', (key,)).fetchone()
        assert archived['embedding'] == b'' and archived['landmark_2d_106'] is None
        restore_detection(conn, archived)
        assert conn.execute('SELECT COUNT(*) FROM faces').fetchone()[0] == 1
    conn.close()
    # The source clock may be ahead of the viewer's. Restore is a monotonic
    # marker for this UUID, so wall-clock ordering must not erase the Undo.
    with sqlite3.connect(src) as conn:
        conn.execute('UPDATE ignored_face_detections SET updated_at=? WHERE ignore_id=?', (2**63 - 1, key))
    pixels = Path(image).read_bytes()
    Path(image).unlink()
    before = Path(out).read_bytes()
    with pytest.raises(ValueError, match='Mount the original photos'):
        export_viewer_db(src, out, verbose=False)
    assert Path(out).read_bytes() == before
    Path(image).write_bytes(pixels)
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT COUNT(*) FROM faces').fetchone()[0] == 1
        assert conn.execute('SELECT active FROM ignored_face_detections WHERE ignore_id=?', (key,)).fetchone() == (0,)
    conn.close()
    with sqlite3.connect(src) as conn:
        assert conn.execute('SELECT COUNT(*) FROM faces').fetchone()[0] == 0
        assert conn.execute('SELECT embedding FROM ignored_face_detections WHERE ignore_id=?', (key,)).fetchone() == (b'private-recognition-vector',)
        conn.execute("INSERT INTO photos(path,filename) VALUES ('/another/advert.jpg','advert.jpg')")
        conn.execute("UPDATE ignored_face_detections SET photo_path='/another/advert.jpg' WHERE ignore_id=?", (key,))
    before = Path(out).read_bytes()
    with pytest.raises(ValueError, match='different photos'):
        export_viewer_db(src, out, verbose=False)
    assert Path(out).read_bytes() == before


def test_local_undo_covered_by_another_face_keeps_the_undo_and_does_not_fail_the_export(tmp_path):
    from db.ignored_faces import detection_source, ignore_detection, restore_detection
    from utils.manual_face_frame import read_frame
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    init_database(src)
    image = str(tmp_path / 'advert.jpg')
    Image.new('RGB', (100, 80), 'red').save(image)
    with sqlite3.connect(src) as conn:
        conn.row_factory = sqlite3.Row
        insert_photo(conn, {'path': image, 'filename': 'advert.jpg', 'thumbnail': _thumb_bytes(),
                            'image_width': 100, 'image_height': 80})
        conn.execute('INSERT INTO faces(photo_path,face_index,embedding,bbox_x1,bbox_y1,bbox_x2,bbox_y2) '
                     "VALUES (?,0,X'',10,10,60,60)", (image,))
        key = ignore_detection(conn, conn.execute('SELECT * FROM faces').fetchone(), detection_source(read_frame(image)))
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        conn.row_factory = sqlite3.Row
        restore_detection(conn, conn.execute('SELECT * FROM ignored_face_detections WHERE ignore_id=?', (key,)).fetchone())
    # The source now holds another face at a different index over the same box,
    # and the changed face count makes the export resync the photo's faces.
    with sqlite3.connect(src) as conn:
        conn.executemany('INSERT INTO faces(photo_path,face_index,embedding,bbox_x1,bbox_y1,bbox_x2,bbox_y2) '
                         "VALUES (?,?,X'',?,?,?,?)", [(image, 1, 12, 12, 60, 60), (image, 2, 70, 10, 95, 40)])
    for _ in range(2):
        export_viewer_db(src, out, verbose=False)
        with sqlite3.connect(out) as conn:
            assert conn.execute('SELECT active FROM ignored_face_detections WHERE ignore_id=?', (key,)).fetchone() == (0,)
            assert conn.execute('SELECT face_index FROM faces WHERE photo_path=? ORDER BY face_index',
                                (image,)).fetchall() == [(1,), (2,)]


def test_mapped_original_keeps_viewer_local_ignore_and_offline_refresh_refuses_before_writing(tmp_path):
    from db.ignored_faces import detection_source, ignore_detection
    from utils.manual_face_frame import read_frame
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    init_database(src)
    physical = tmp_path / 'photos'
    physical.mkdir()
    image = physical / 'advert.jpg'
    Image.new('RGB', (100, 80), 'red').save(image)
    path = '/offhost-library/advert.jpg'
    mapping = {'/offhost-library': str(physical)}
    with sqlite3.connect(src) as conn:
        insert_photo(conn, {'path': path, 'filename': 'advert.jpg', 'thumbnail': _thumb_bytes(),
                            'image_width': 100, 'image_height': 80})
        conn.execute('INSERT INTO faces(photo_path,face_index,embedding,bbox_x1,bbox_y1,bbox_x2,bbox_y2) '
                     'VALUES (?,0,X\'\',10,10,60,60)', (path,))
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        conn.row_factory = sqlite3.Row
        key = ignore_detection(conn, conn.execute('SELECT * FROM faces').fetchone(), detection_source(read_frame(image)))
    export_viewer_db(src, out, verbose=False, path_mapping=mapping)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT COUNT(*) FROM faces').fetchone()[0] == 0
        assert conn.execute('SELECT active FROM ignored_face_detections WHERE ignore_id=?', (key,)).fetchone() == (1,)
    image.unlink()
    before = Path(out).read_bytes()
    with pytest.raises(ValueError, match='Mount the original photos'):
        export_viewer_db(src, out, verbose=False, path_mapping=mapping)
    assert Path(out).read_bytes() == before


def test_incremental_export_keeps_a_face_without_a_box_beside_an_ignored_detection(tmp_path):
    from db.ignored_faces import detection_source, ignore_detection
    from db.person_carry_over import forget_face_places
    from utils.manual_face_frame import read_frame
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    init_database(src)
    image = str(tmp_path / 'edited.jpg')
    Image.new('RGB', (100, 80), 'red').save(image)
    with sqlite3.connect(src) as conn:
        conn.row_factory = sqlite3.Row
        insert_photo(conn, {'path': image, 'filename': 'edited.jpg', 'thumbnail': _thumb_bytes(),
                            'image_width': 100, 'image_height': 80})
        conn.executemany('INSERT INTO faces(photo_path,face_index,embedding,bbox_x1,bbox_y1,bbox_x2,bbox_y2) '
                         "VALUES (?,?,X'',10,10,60,60)", [(image, 0), (image, 1)])
        ignore_detection(conn, conn.execute('SELECT * FROM faces WHERE face_index=0').fetchone(),
                         detection_source(read_frame(image)))
        forget_face_places(conn, [image])
    export_viewer_db(src, out, verbose=False)
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT face_index,bbox_x1 FROM faces').fetchall() == [(1, None)]


def test_incremental_export_ignores_the_viewer_hosts_configured_path_mapping(tmp_path, monkeypatch):
    """viewer.path_mapping describes the NAS; the scoring host must check its own paths."""
    import config_resolve
    from db.ignored_faces import detection_source, ignore_detection
    from utils.manual_face_frame import read_frame
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    init_database(src)
    image = tmp_path / 'advert.jpg'
    Image.new('RGB', (100, 80), 'red').save(image)
    with sqlite3.connect(src) as conn:
        insert_photo(conn, {'path': str(image), 'filename': 'advert.jpg', 'thumbnail': _thumb_bytes(),
                            'image_width': 100, 'image_height': 80})
        conn.execute('INSERT INTO faces(photo_path,face_index,embedding,bbox_x1,bbox_y1,bbox_x2,bbox_y2) '
                     'VALUES (?,0,X\'\',10,10,60,60)', (str(image),))
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        conn.row_factory = sqlite3.Row
        key = ignore_detection(conn, conn.execute('SELECT * FROM faces').fetchone(), detection_source(read_frame(image)))
    nas_only = {'viewer': {'path_mapping': {str(tmp_path): '/volume1/not-on-this-host'}}}
    monkeypatch.setattr(config_resolve, 'load_resolved', lambda *a, **k: nas_only)
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT active FROM ignored_face_detections WHERE ignore_id=?', (key,)).fetchone() == (1,)
        assert conn.execute('SELECT COUNT(*) FROM faces').fetchone()[0] == 0


def test_incremental_manual_faces_preserve_independent_colliding_people(tmp_path):
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        viewer_pid = conn.execute("INSERT INTO persons(name) VALUES ('Viewer Alice')").lastrowid
        viewer_key = conn.execute('SELECT person_key FROM persons WHERE id=?', (viewer_pid,)).fetchone()[0]
        viewer_fid = _manual_face(conn, _A, viewer_pid, 'viewer-manual')
    with sqlite3.connect(src) as conn:
        source_pid = conn.execute("INSERT INTO persons(name) VALUES ('Scanner Bob')").lastrowid
        assert source_pid == viewer_pid
        source_key = conn.execute('SELECT person_key FROM persons WHERE id=?', (source_pid,)).fetchone()[0]
        assert source_key != viewer_key
        _manual_face(conn, _B, source_pid, 'source-manual')
        conn.execute("INSERT INTO faces(photo_path,face_index,embedding,person_id) VALUES (?,0,X'01',?)", (_A, source_pid))
    for _ in range(2):
        export_viewer_db(src, out, verbose=False)
        with sqlite3.connect(out) as conn:
            rows = conn.execute('SELECT f.manual_key,p.name,p.person_key FROM faces f JOIN persons p ON f.person_id=p.id WHERE f.is_manual=1 ORDER BY f.manual_key').fetchall()
            assert rows == [('source-manual', 'Scanner Bob', source_key), ('viewer-manual', 'Viewer Alice', viewer_key)]
            assert conn.execute('SELECT id FROM faces WHERE manual_key=?', ('viewer-manual',)).fetchone() == (viewer_fid,)
            assert conn.execute('SELECT p.name FROM faces f JOIN persons p ON f.person_id=p.id WHERE f.photo_path=? AND f.is_manual=0', (_A,)).fetchone() == ('Scanner Bob',)
            assert conn.execute('SELECT COUNT(*) FROM faces WHERE is_manual=1').fetchone() == (2,)
    with sqlite3.connect(src) as conn:
        conn.execute('DELETE FROM photos WHERE path=?', (_A,))
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT 1 FROM faces WHERE manual_key=?', ('viewer-manual',)).fetchone() is None
        assert conn.execute('SELECT face_count,face_thumbnail,representative_face_id FROM persons WHERE person_key=?',
                            (viewer_key,)).fetchone() == (0, None, None)


def test_manual_api_deletion_wins_over_stale_exports_in_both_directions(tmp_path, edition_client, monkeypatch):
    from api.routers import manual_faces as router
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    with sqlite3.connect(src) as conn:
        pid = conn.execute("INSERT INTO persons(name,face_count) VALUES ('Deleted Person',1)").lastrowid
        _manual_face(conn, _A, pid, 'deleted-source-mark')
    export_viewer_db(src, out, verbose=False)
    @contextmanager
    def viewer_db():
        conn = sqlite3.connect(out)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys=ON')
        try:
            yield conn
        finally:
            conn.close()
    monkeypatch.setattr(router, 'get_db', viewer_db)
    region = edition_client.get('/api/photo/manual-faces', params={'path': _A}).json()['regions'][0]
    assert edition_client.delete(f"/api/photo/manual-faces/{region['id']}", params={'path': _A}).status_code == 200
    # Scanner still contains the source-origin mark. Re-export must not revive it.
    for _ in range(2):
        export_viewer_db(src, out, verbose=False)
        with sqlite3.connect(out) as conn:
            assert conn.execute("SELECT 1 FROM faces WHERE manual_key='deleted-source-mark'").fetchone() is None
            assert conn.execute("SELECT face_count,face_thumbnail FROM persons WHERE name='Deleted Person'").fetchone() == (0, None)
    # The deletion is now the source of a reverse sync into an older active copy.
    export_viewer_db(out, src, verbose=False)
    for source, destination in ((src, out), (out, src)):
        export_viewer_db(source, destination, verbose=False)
        with sqlite3.connect(destination) as conn:
            assert conn.execute("SELECT 1 FROM faces WHERE manual_key='deleted-source-mark'").fetchone() is None
            assert conn.execute("SELECT manual_key FROM manual_face_deletions").fetchall() == [('deleted-source-mark',)]


def test_source_person_metadata_follows_stable_key_without_replacing_manual_links(tmp_path):
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    with sqlite3.connect(src) as conn:
        pid = conn.execute("INSERT INTO persons(name) VALUES ('Original')").lastrowid
        person_key = conn.execute('SELECT person_key FROM persons WHERE id=?', (pid,)).fetchone()[0]
        conn.execute('INSERT INTO faces(photo_path,face_index,embedding,person_id,face_thumbnail,embedding_model) '
                     "VALUES (?,0,?,?,?,'sface')", (_B, np.ones(128, dtype=np.float32).tobytes(), pid, _thumb_bytes('red')))
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        target = conn.execute('SELECT id FROM persons WHERE person_key=?', (person_key,)).fetchone()[0]
        manual_id = _manual_face(conn, _A, target, 'stable-person-manual')
        conn.execute('UPDATE persons SET representative_face_id=?,face_thumbnail=?,face_count=99 WHERE id=?',
                     (manual_id, _thumb_bytes('blue'), target))
    centroid = np.linspace(0, 1, 128, dtype=np.float32).tobytes()
    for iteration in range(2):
        name = f'Renamed {iteration}'
        with sqlite3.connect(src) as conn:
            conn.execute('UPDATE persons SET name=?,is_hidden=?,auto_clustered=0,centroid=?,centroid_model=? WHERE id=?',
                         (name, 1, centroid, 'sface', pid))
        export_viewer_db(src, out, verbose=False)
        with sqlite3.connect(out) as conn:
            row = conn.execute('SELECT id,name,is_hidden,auto_clustered,centroid,centroid_model,face_count,representative_face_id,face_thumbnail '
                               'FROM persons WHERE person_key=?', (person_key,)).fetchone()
            assert row[:6] == (target, name, 1, 0, centroid, 'sface')
            assert row[6:] == (2, manual_id, _thumb_bytes('blue'))
            assert conn.execute('SELECT id,person_id FROM faces WHERE manual_key=?', ('stable-person-manual',)).fetchone() == (manual_id, target)


def _legacy_pair(tmp_path, source_name, viewer_name):
    """Source and viewer both hold person id 1 under a legacy key, with different (or equal) names."""
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    with sqlite3.connect(src) as conn:
        pid = conn.execute('INSERT INTO persons(name) VALUES (?)', (viewer_name,)).lastrowid
        conn.execute('UPDATE persons SET person_key=? WHERE id=?', (f'legacy:{pid}', pid))
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT id,name FROM persons').fetchall() == [(pid, viewer_name)]
        _manual_face(conn, _A, pid, 'legacy-manual')
    with sqlite3.connect(src) as conn:
        conn.execute('UPDATE persons SET name=? WHERE id=?', (source_name, pid))
    export_viewer_db(src, out, verbose=False)
    return out, pid


@pytest.mark.parametrize('source_name,viewer_name', [('Bob', 'Alice'), (None, 'Alice'), ('Bob', None)])
def test_legacy_key_with_a_different_name_is_not_adopted(tmp_path, source_name, viewer_name):
    out, pid = _legacy_pair(tmp_path, source_name, viewer_name)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT name FROM persons WHERE id=?', (pid,)).fetchone() == (viewer_name,)
        assert conn.execute("SELECT person_id FROM faces WHERE manual_key='legacy-manual'").fetchone() == (pid,)
        assert conn.execute('SELECT COUNT(*) FROM persons').fetchone() == (2,)
        assert conn.execute('SELECT person_key FROM persons WHERE id=?', (pid,)).fetchone()[0] != f'legacy:{pid}'
        assert conn.execute('SELECT name FROM persons WHERE id<>?', (pid,)).fetchone() == (source_name,)


@pytest.mark.parametrize('source_name,viewer_name', [('', None), (None, ''), ('Alice', 'Alice')])
def test_legacy_key_with_an_equal_name_is_adopted(tmp_path, source_name, viewer_name):
    out, pid = _legacy_pair(tmp_path, source_name, viewer_name)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT COUNT(*) FROM persons').fetchone() == (1,)
        assert conn.execute("SELECT person_id FROM faces WHERE manual_key='legacy-manual'").fetchone() == (pid,)


def test_source_detection_overlapping_viewer_manual_is_not_duplicated(tmp_path):
    from db.manual_faces import source_identity
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    image = str(tmp_path / 'photo.jpg')
    Image.new('RGB', (100, 100), 'red').save(image)
    init_database(src)
    with sqlite3.connect(src) as conn:
        conn.execute('INSERT INTO photos(path,filename,image_width,image_height) VALUES (?,?,100,100)', (image, 'photo.jpg'))
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        pid = conn.execute("INSERT INTO persons(name) VALUES ('Manual person')").lastrowid
        _manual_face(conn, image, pid, 'manual-overlap')
        conn.execute('UPDATE faces SET manual_source=? WHERE manual_key=?', (source_identity(image), 'manual-overlap'))
    with sqlite3.connect(src) as conn:
        pid = conn.execute("INSERT INTO persons(name) VALUES ('Detector person')").lastrowid
        conn.execute("INSERT INTO faces(photo_path,face_index,embedding,person_id,bbox_x1,bbox_y1,bbox_x2,bbox_y2) "
                     "VALUES (?,0,X'01',?,10,10,30,30)", (image, pid))
    for _ in range(2):
        export_viewer_db(src, out, verbose=False)
        with sqlite3.connect(out) as conn:
            assert conn.execute('SELECT COUNT(*) FROM faces WHERE photo_path=?', (image,)).fetchone() == (1,)
            assert conn.execute('SELECT p.name FROM faces f JOIN persons p ON f.person_id=p.id WHERE f.photo_path=?', (image,)).fetchone() == ('Manual person',)


def test_full_export_carries_manual_provenance_and_person_identity(tmp_path):
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    with sqlite3.connect(src) as conn:
        pid = conn.execute("INSERT INTO persons(name) VALUES ('Source Manual')").lastrowid
        key = conn.execute('SELECT person_key FROM persons WHERE id=?', (pid,)).fetchone()[0]
        _manual_face(conn, _A, pid, 'full-manual')
    export_viewer_db(src, out, force=True, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT f.manual_key,f.is_manual,length(f.embedding),p.person_key FROM faces f '
                            'JOIN persons p ON f.person_id=p.id').fetchone() == ('full-manual', 1, 0, key)


def test_full_export_deletion_record_overrules_stale_active_row(tmp_path):
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    with sqlite3.connect(src) as conn:
        pid = conn.execute("INSERT INTO persons(name,face_count,face_thumbnail) VALUES ('Deleted',1,?)", (_thumb_bytes('blue'),)).lastrowid
        _manual_face(conn, _A, pid, 'stale-active')
        conn.execute("INSERT INTO manual_face_deletions VALUES ('stale-active')")
    export_viewer_db(src, out, force=True, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute("SELECT 1 FROM faces WHERE manual_key='stale-active'").fetchone() is None
        assert conn.execute("SELECT face_count,face_thumbnail FROM persons WHERE name='Deleted'").fetchone() == (0, None)


def test_full_export_keeps_the_histogram_the_viewer_draws(tmp_path):
    """The viewer's RGB histogram widget reads photos.histogram_data through
    /api/photo/histogram, so the export must stop stripping it — a stripped
    column silently downgrades every NAS deployment to thumbnail sampling."""
    src = str(tmp_path / 'scan.db')
    out = str(tmp_path / 'viewer.db')
    _make_source_db(src)
    sconn = sqlite3.connect(src)
    sconn.execute("UPDATE photos SET histogram_data = ?, clip_embedding = ?",
                  (sqlite3.Binary(_spike_histogram(42)), sqlite3.Binary(b'\x01' * 128)))
    sconn.commit()
    sconn.close()

    export_viewer_db(src, out, thumbnail_size=320, verbose=False, force=True)

    vconn = sqlite3.connect(out)
    hist, clip = vconn.execute(
        "SELECT histogram_data, clip_embedding FROM photos WHERE path = ?", (_A,)
    ).fetchone()
    vconn.close()
    assert len(hist) == HISTOGRAM_BLOB_SIZE
    assert clip is None


def test_incremental_export_carries_the_histogram_to_new_and_existing_photos(tmp_path):
    src = str(tmp_path / 'scan.db')
    out = str(tmp_path / 'viewer.db')
    _make_source_db(src)
    export_viewer_db(src, out, thumbnail_size=320, verbose=False)

    sconn = sqlite3.connect(src)
    sconn.execute("UPDATE photos SET histogram_data = ? WHERE path = ?",
                  (sqlite3.Binary(_spike_histogram(7)), _A))
    insert_photo(sconn, {'path': '/photos/c.jpg', 'filename': 'c.jpg', 'thumbnail': _thumb_bytes(),
                         'histogram_data': sqlite3.Binary(_spike_histogram(9))})
    sconn.commit()
    sconn.close()

    export_viewer_db(src, out, thumbnail_size=320, verbose=False)

    vconn = sqlite3.connect(out)
    existing = vconn.execute(
        "SELECT histogram_data FROM photos WHERE path = ?", (_A,)).fetchone()[0]
    added = vconn.execute(
        "SELECT histogram_data FROM photos WHERE path = ?", ('/photos/c.jpg',)).fetchone()[0]
    vconn.close()
    assert len(existing) == HISTOGRAM_BLOB_SIZE
    assert len(added) == HISTOGRAM_BLOB_SIZE


def test_incremental_export_preserves_viewer_ratings(tmp_path):
    src = str(tmp_path / 'scan.db')
    out = str(tmp_path / 'viewer.db')
    _make_source_db(src)
    export_viewer_db(src, out, thumbnail_size=320, verbose=False)

    vconn = sqlite3.connect(out)
    vconn.execute(
        "UPDATE photos SET star_rating = 5, is_favorite = 1, is_rejected = 1 WHERE path = ?", (_A,)
    )
    vconn.commit()
    vconn.close()

    export_viewer_db(src, out, thumbnail_size=320, verbose=False)

    vconn = sqlite3.connect(out)
    star, fav, rej = vconn.execute(
        "SELECT star_rating, is_favorite, is_rejected FROM photos WHERE path = ?", (_A,)
    ).fetchone()
    vconn.close()
    assert star == 5
    assert fav == 1
    assert rej == 1


def test_incremental_export_propagates_scan_ratings_when_viewer_unrated(tmp_path):
    src = str(tmp_path / 'scan.db')
    out = str(tmp_path / 'viewer.db')
    _make_source_db(src)
    export_viewer_db(src, out, thumbnail_size=320, verbose=False)

    sconn = sqlite3.connect(src)
    sconn.execute("UPDATE photos SET star_rating = 4 WHERE path = ?", (_B,))
    sconn.commit()
    sconn.close()

    export_viewer_db(src, out, thumbnail_size=320, verbose=False)

    vconn = sqlite3.connect(out)
    star = vconn.execute("SELECT star_rating FROM photos WHERE path = ?", (_B,)).fetchone()[0]
    vconn.close()
    assert star == 4


def test_incremental_export_syncs_faces_for_existing_photos(tmp_path):
    src = str(tmp_path / 'scan.db')
    out = str(tmp_path / 'viewer.db')
    _make_source_db(src)
    export_viewer_db(src, out, thumbnail_size=320, verbose=False)

    sconn = sqlite3.connect(src)
    sconn.execute(
        "INSERT INTO faces (photo_path, face_index, embedding, face_thumbnail) VALUES (?, 0, ?, ?)",
        (_A, sqlite3.Binary(b'\x00' * 512), _thumb_bytes()),
    )
    sconn.commit()
    sconn.close()

    export_viewer_db(src, out, thumbnail_size=320, verbose=False)

    vconn = sqlite3.connect(out)
    n = vconn.execute("SELECT COUNT(*) FROM faces WHERE photo_path = ?", (_A,)).fetchone()[0]
    vconn.close()
    assert n == 1


def test_export_includes_user_preferences(tmp_path):
    src = str(tmp_path / 'scan.db')
    out = str(tmp_path / 'viewer.db')
    _make_source_db(src)

    sconn = sqlite3.connect(src)
    sconn.execute(
        "INSERT INTO user_preferences (user_id, photo_path, star_rating, is_favorite, is_rejected) "
        "VALUES (?, ?, 5, 1, 0)",
        (_USER, _A),
    )
    sconn.commit()
    sconn.close()

    export_viewer_db(src, out, thumbnail_size=320, verbose=False)

    vconn = sqlite3.connect(out)
    row = vconn.execute(
        "SELECT star_rating, is_favorite, is_rejected FROM user_preferences "
        "WHERE user_id = ? AND photo_path = ?",
        (_USER, _A),
    ).fetchone()
    vconn.close()
    assert row == (5, 1, 0)


def test_incremental_export_propagates_user_preferences_when_viewer_unrated(tmp_path):
    src = str(tmp_path / 'scan.db')
    out = str(tmp_path / 'viewer.db')
    _make_source_db(src)
    export_viewer_db(src, out, thumbnail_size=320, verbose=False)

    sconn = sqlite3.connect(src)
    sconn.execute(
        "INSERT INTO user_preferences (user_id, photo_path, star_rating) VALUES (?, ?, 4)",
        (_USER, _B),
    )
    sconn.commit()
    sconn.close()

    export_viewer_db(src, out, thumbnail_size=320, verbose=False)

    vconn = sqlite3.connect(out)
    star = vconn.execute(
        "SELECT star_rating FROM user_preferences WHERE user_id = ? AND photo_path = ?",
        (_USER, _B),
    ).fetchone()[0]
    vconn.close()
    assert star == 4


def test_incremental_export_preserves_viewer_user_preferences(tmp_path):
    src = str(tmp_path / 'scan.db')
    out = str(tmp_path / 'viewer.db')
    _make_source_db(src)

    sconn = sqlite3.connect(src)
    sconn.execute(
        "INSERT INTO user_preferences (user_id, photo_path, star_rating) VALUES (?, ?, 3)",
        (_USER, _A),
    )
    sconn.commit()
    sconn.close()
    export_viewer_db(src, out, thumbnail_size=320, verbose=False)

    vconn = sqlite3.connect(out)
    vconn.execute(
        "UPDATE user_preferences SET star_rating = 5, is_favorite = 1 "
        "WHERE user_id = ? AND photo_path = ?",
        (_USER, _A),
    )
    vconn.commit()
    vconn.close()

    export_viewer_db(src, out, thumbnail_size=320, verbose=False)

    vconn = sqlite3.connect(out)
    star, fav = vconn.execute(
        "SELECT star_rating, is_favorite FROM user_preferences "
        "WHERE user_id = ? AND photo_path = ?",
        (_USER, _A),
    ).fetchone()
    vconn.close()
    assert star == 5
    assert fav == 1


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-v']))


@pytest.mark.parametrize('coordinates', [(12.5, -44.5), (None, None)])
def test_incremental_export_preserves_manual_gps_and_saved_places(tmp_path, coordinates):
    src = str(tmp_path / 'scan.db')
    out = str(tmp_path / 'viewer.db')
    _make_source_db(src)
    export_viewer_db(src, out, thumbnail_size=320, verbose=False)
    with sqlite3.connect(out) as conn:
        conn.execute('UPDATE photos SET gps_latitude=?,gps_longitude=?,gps_manually_set=1 WHERE path=?',
                     (*coordinates, _A))
        conn.execute("INSERT INTO saved_places(owner,name,normalized_name,latitude,longitude) VALUES ('installation','Home','home',1,2)")
    with sqlite3.connect(src) as conn:
        conn.execute('UPDATE photos SET gps_latitude=3,gps_longitude=4')
    export_viewer_db(src, out, thumbnail_size=320, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT gps_latitude,gps_longitude,gps_manually_set FROM photos WHERE path=?', (_A,)).fetchone() == (*coordinates, 1)
        assert conn.execute('SELECT gps_latitude,gps_longitude,gps_manually_set FROM photos WHERE path=?', (_B,)).fetchone() == (3, 4, 0)
        assert conn.execute('SELECT name FROM saved_places').fetchone() == ('Home',)


def test_full_export_carries_manual_gps_marker(tmp_path):
    src = str(tmp_path / 'scan.db')
    out = str(tmp_path / 'viewer.db')
    _make_source_db(src)
    with sqlite3.connect(src) as conn:
        conn.execute('UPDATE photos SET gps_latitude=NULL,gps_longitude=NULL,gps_manually_set=1')
    export_viewer_db(src, out, thumbnail_size=320, verbose=False, force=True)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT gps_latitude,gps_longitude,gps_manually_set FROM photos WHERE path=?', (_A,)).fetchone() == (None, None, 1)


def test_incremental_export_upgrades_destination_gps_schema(tmp_path):
    src = str(tmp_path / 'scan.db')
    out = str(tmp_path / 'viewer.db')
    _make_source_db(src)
    export_viewer_db(src, out, thumbnail_size=320, verbose=False)
    with sqlite3.connect(out) as conn:
        # Simulate a pre-history schema: its columns had no revision triggers.
        for (trigger,) in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND (name LIKE 'organization_%' OR name IN ('photo_date_corrections_left', 'photo_past_locations_left'))").fetchall():
            conn.execute(f'DROP TRIGGER "{trigger}"')
        conn.execute('ALTER TABLE photos DROP COLUMN gps_manually_set')
        conn.execute('DROP TABLE saved_places')
        conn.execute('DROP TABLE recent_places')
    with sqlite3.connect(src) as conn:
        conn.execute('UPDATE photos SET gps_latitude=3,gps_longitude=4,gps_manually_set=1')
    export_viewer_db(src, out, thumbnail_size=320, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT gps_latitude,gps_longitude,gps_manually_set FROM photos WHERE path=?', (_A,)).fetchone() == (3, 4, 1)
        assert conn.execute('SELECT COUNT(*) FROM saved_places').fetchone() == (0,)


@pytest.mark.parametrize('table', ['photos', 'user_preferences'])
@pytest.mark.parametrize(('source_decision', 'viewer_decision', 'expected'), [
    ((1, 0), (0, 1), (0, 1)),
    ((0, 1), (1, 0), (1, 0)),
    ((1, 0), (0, 0), (1, 0)),
    ((0, 1), (0, 0), (0, 1)),
    ((0, 0), (1, 0), (1, 0)),
    ((1, 0), (1, 1), (0, 1)),
    ((1, 1), (0, 0), (0, 1)),
])
def test_incremental_export_merges_review_decision_as_pair(tmp_path, table, source_decision, viewer_decision, expected):
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    with sqlite3.connect(src) as conn:
        if table == 'user_preferences':
            conn.execute("INSERT INTO user_preferences(user_id, photo_path) VALUES(?, ?)", (_USER, _A))
    export_viewer_db(src, out, verbose=False)
    key = 'path' if table == 'photos' else 'photo_path'
    for database, decision, rating in [(src, source_decision, 3), (out, viewer_decision, 5)]:
        with sqlite3.connect(database) as conn:
            conn.execute(f"UPDATE {table} SET is_kept=?, is_rejected=?, star_rating=?, is_favorite=1 WHERE {key}=?",
                         (*decision, rating, _A))
    for _ in range(2):
        export_viewer_db(src, out, verbose=False)
        with sqlite3.connect(out) as conn:
            assert conn.execute(f"SELECT is_kept, is_rejected, star_rating, is_favorite FROM {table} WHERE {key}=?", (_A,)).fetchone() == (*expected, 5, 1)


@pytest.mark.parametrize('table', ['photos', 'user_preferences'])
@pytest.mark.parametrize('incremental', [False, True])
def test_export_normalizes_new_conflicting_review_decision(tmp_path, table, incremental):
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    if incremental:
        export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(src) as conn:
        if table == 'photos':
            conn.execute("INSERT INTO photos(path, filename, is_kept, is_rejected, star_rating, is_favorite) VALUES('/photos/new.jpg', 'new.jpg', 1, 1, 4, 1)")
            key, path = 'path', '/photos/new.jpg'
        else:
            conn.execute("INSERT INTO user_preferences(user_id, photo_path, is_kept, is_rejected, star_rating, is_favorite) VALUES(?, ?, 1, 1, 4, 1)", (_USER, _A))
            key, path = 'photo_path', _A
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute(f"SELECT is_kept, is_rejected, star_rating, is_favorite FROM {table} WHERE {key}=?", (path,)).fetchone() == (0, 1, 4, 1)
    # An export repairs only its own copy; it does not write to the scanner DB.
    with sqlite3.connect(src) as conn:
        assert conn.execute(f"SELECT is_kept, is_rejected FROM {table} WHERE {key}=?", (path,)).fetchone() == (1, 1)


@pytest.mark.parametrize('table', ['photos', 'user_preferences'])
def test_incremental_old_source_rejection_does_not_override_viewer_keep(tmp_path, table):
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    with sqlite3.connect(src) as conn:
        if table == 'user_preferences':
            conn.execute("INSERT INTO user_preferences(user_id, photo_path) VALUES(?, ?)", (_USER, _A))
    export_viewer_db(src, out, verbose=False)
    key = 'path' if table == 'photos' else 'photo_path'
    with sqlite3.connect(src) as conn:
        # Simulate a pre-history schema: its columns had no revision triggers.
        for (trigger,) in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND (name LIKE 'organization_%' OR name='photo_date_corrections_left')").fetchall():
            conn.execute(f'DROP TRIGGER "{trigger}"')
        if table == 'photos':
            conn.execute('DROP INDEX IF EXISTS idx_review_progress')
        # Pre-feature schemas have no metadata edit-clock triggers.
        for (trigger,) in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND name GLOB 'metadata_review_*'").fetchall():
            conn.execute('DROP TRIGGER "' + trigger.replace('"', '""') + '"')
        conn.execute(f"ALTER TABLE {table} DROP COLUMN is_kept")
        conn.execute(f"UPDATE {table} SET is_rejected=1 WHERE {key}=?", (_A,))
    with sqlite3.connect(out) as conn:
        conn.execute(f"UPDATE {table} SET is_kept=1 WHERE {key}=?", (_A,))
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute(f"SELECT is_kept, is_rejected FROM {table} WHERE {key}=?", (_A,)).fetchone() == (1, 0)


@pytest.mark.parametrize('old_source', [False, True])
def test_incremental_preserves_capture_date_pair(tmp_path, old_source):
    src, out = str(tmp_path / 'scan.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    export_viewer_db(src, out, thumbnail_size=320, verbose=False)
    with sqlite3.connect(out) as conn:
        conn.execute("UPDATE photos SET date_taken='2024:01:01 01:02:03',date_manually_set=1 WHERE path=?", (_A,))
    with sqlite3.connect(src) as conn:
        conn.execute("UPDATE photos SET date_taken='2000:01:01 00:00:00'")
        if old_source:
            # Simulate a pre-history schema: its columns had no revision triggers.
            for (trigger,) in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND (name LIKE 'organization_%' OR name='photo_date_corrections_left')").fetchall():
                conn.execute(f'DROP TRIGGER "{trigger}"')
            conn.execute('ALTER TABLE photos DROP COLUMN date_manually_set')
    export_viewer_db(src, out, thumbnail_size=320, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT date_taken,date_manually_set FROM photos WHERE path=?', (_A,)).fetchone() == ('2024:01:01 01:02:03', 1)
        assert conn.execute('SELECT date_taken,date_manually_set FROM photos WHERE path=?', (_B,)).fetchone() == ('2000:01:01 00:00:00', 0)


def test_export_upgrades_date_schema(tmp_path):
    src, out = str(tmp_path / 'scan.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    with sqlite3.connect(src) as conn:
        conn.execute("UPDATE photos SET date_taken='2024:01:01 01:02:03',date_manually_set=1")
    export_viewer_db(src, out, thumbnail_size=320, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT date_manually_set FROM photos LIMIT 1').fetchone() == (1,)
        # Simulate a pre-history schema: its columns had no revision triggers.
        for (trigger,) in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND (name LIKE 'organization_%' OR name='photo_date_corrections_left')").fetchall():
            conn.execute(f'DROP TRIGGER "{trigger}"')
        conn.execute('ALTER TABLE photos DROP COLUMN date_manually_set')
    export_viewer_db(src, out, thumbnail_size=320, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT date_taken,date_manually_set FROM photos WHERE path=?', (_A,)).fetchone() == ('2024:01:01 01:02:03', 1)

@pytest.mark.parametrize('incremental', [False, True])
def test_manual_review_cache_survives_viewer_copy_and_local_correction(tmp_path, incremental):
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    if incremental:
        export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(src) as conn:
        pid = conn.execute("INSERT INTO persons(name) VALUES ('Manual')").lastrowid
        fid = _manual_face(conn, _A, pid, 'review-cache')
        conn.execute('UPDATE faces SET manual_review_required=1 WHERE id=?', (fid,))
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute("SELECT manual_review_required FROM faces WHERE manual_key='review-cache'").fetchone() == (1,)
        conn.execute("UPDATE faces SET manual_review_required=0,manual_source='viewer-corrected' WHERE manual_key='review-cache'")
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute("SELECT manual_review_required,manual_source FROM faces WHERE manual_key='review-cache'").fetchone() == (0, 'viewer-corrected')


def test_full_export_omits_face_feedback_and_incremental_preserves_local_feedback(tmp_path):
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    with sqlite3.connect(src) as conn:
        person = conn.execute("INSERT INTO persons(name) VALUES ('Alice')").lastrowid
        face = conn.execute("INSERT INTO faces(photo_path,face_index,embedding,person_id) VALUES (?,0,X'',NULL)", (_A,)).lastrowid
        conn.execute('INSERT INTO face_review_feedback VALUES (?,?,?,?,?)',
                     ('private-source-feedback-owner', face, person, 'a'*64, 'b'*32))
    export_viewer_db(src, out, verbose=False)
    assert b'private-source-feedback-owner' not in Path(out).read_bytes()
    init_database(out)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT COUNT(*) FROM face_review_feedback').fetchone()[0] == 0
        face = conn.execute('SELECT id FROM faces WHERE photo_path=?', (_A,)).fetchone()[0]
        person = conn.execute('SELECT id FROM persons').fetchone()[0]
        conn.execute('INSERT INTO face_review_feedback VALUES (?,?,?,?,?)',
                     ('viewer-local-owner', face, person, 'c'*64, 'd'*32))
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT owner,identity_token,receipt_id FROM face_review_feedback').fetchall() == [('viewer-local-owner', 'c'*64, 'd'*32)]


def test_incremental_feedback_person_counts_and_source_deletion(tmp_path):
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    with sqlite3.connect(src) as conn:
        person = conn.execute("INSERT INTO persons(name,face_count) VALUES ('Alice',99)").lastrowid
        conn.execute("INSERT INTO faces(photo_path,face_index,embedding,person_id) VALUES (?,0,X'',NULL)", (_A,))
    export_viewer_db(src, out, verbose=False)
    init_database(out)
    with sqlite3.connect(out) as conn:
        face = conn.execute('SELECT id FROM faces WHERE photo_path=?', (_A,)).fetchone()[0]
        conn.execute('INSERT INTO face_review_feedback VALUES (?,?,?,?,?)', ('viewer', face, person, 'c'*64, 'd'*32))
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT face_count FROM persons WHERE id=?', (person,)).fetchone() == (0,)
        assert conn.execute('SELECT COUNT(*) FROM face_review_feedback').fetchone() == (1,)
    with sqlite3.connect(src) as conn:
        conn.execute('DELETE FROM persons WHERE id=?', (person,))
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT COUNT(*) FROM persons WHERE id=?', (person,)).fetchone() == (0,)
        assert conn.execute('SELECT COUNT(*) FROM face_review_feedback').fetchone() == (0,)


def test_face_update_jobs_are_private_and_incremental_keeps_viewer_receipts(tmp_path):
    src,out=str(tmp_path/'source.db'),str(tmp_path/'viewer.db')
    _make_source_db(src)
    with sqlite3.connect(src) as conn:
        conn.execute("INSERT INTO face_update_jobs(job_id,owner,model,total) VALUES (?,?,?,1)",('a'*32,'private-face-update-owner','sface'))
        conn.execute('INSERT INTO face_update_items(job_id,path) VALUES (?,?)',('a'*32,_A))
        person = conn.execute("INSERT INTO persons(name) VALUES ('Alice')").lastrowid
        conn.execute('INSERT INTO person_centroid_dirty(person_id) VALUES (?)', (person,))
    export_viewer_db(src,out,verbose=False)
    assert b'private-face-update-owner' not in Path(out).read_bytes()
    with sqlite3.connect(out) as conn:
        assert conn.execute("SELECT name FROM sqlite_master WHERE name='person_centroid_dirty'").fetchone() is None
    init_database(out)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT COUNT(*) FROM face_update_jobs').fetchone()==(0,)
        assert conn.execute('SELECT COUNT(*) FROM face_update_items').fetchone()==(0,)
        conn.execute("INSERT INTO face_update_jobs(job_id,owner,model,total,state) VALUES (?,?,?,1,'completed')",('b'*32,'viewer-local-owner','sface'))
        conn.execute("INSERT INTO face_update_items(job_id,path,state) VALUES (?,?,'empty')",('b'*32,_A))
    export_viewer_db(src,out,verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT job_id,owner,state FROM face_update_jobs').fetchall()==[('b'*32,'viewer-local-owner','completed')]
        assert conn.execute('SELECT job_id,path,state FROM face_update_items').fetchall()==[('b'*32,_A,'empty')]


def test_retry_submission_receipts_are_private_and_viewer_local_receipts_survive_incremental(tmp_path):
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    from db.schema import SCAN_RETRY_RECEIPTS_COLUMNS, _build_create_table_sql
    ddl = _build_create_table_sql('scan_retry_receipts', SCAN_RETRY_RECEIPTS_COLUMNS)
    with sqlite3.connect(src) as conn:
        conn.execute(ddl)
        conn.execute("INSERT INTO scan_retry_receipts VALUES ('source-plan','private-actor','spawned','private-receipt',9999999999)")
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name='scan_retry_receipts'").fetchone()
        conn.execute(ddl)
        conn.execute("INSERT INTO scan_retry_receipts VALUES ('viewer-plan','viewer-actor','spawned','viewer-receipt',9999999999)")
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT plan_id,actor,receipt FROM scan_retry_receipts').fetchall() == [('viewer-plan','viewer-actor','viewer-receipt')]


def test_logical_assets_full_and_repeated_export_preserve_viewer_authority(tmp_path):
    from db import logical_assets as assets

    src, out = str(tmp_path / 'logical-source.db'), str(tmp_path / 'logical-viewer.db')
    _make_source_db(src)
    raw = '/photos/a.CR2'
    with sqlite3.connect(src) as conn:
        insert_photo(conn, {'path': raw, 'filename': 'a.CR2', 'thumbnail': _thumb_bytes()})
        key = assets.create(conn, [_A, raw], _A, visibility_sql='1=1')
        conn.execute('INSERT INTO logical_asset_imports VALUES (?,?,?)', (key, 'private-source-receipt', '["private-source-history"]'))
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT primary_path,revision FROM logical_assets WHERE id=?', (key,)).fetchone() == (_A, 1)
        assert conn.execute('SELECT signature FROM logical_asset_imports').fetchone()[0] != 'private-source-receipt'
    for revision, selected in [(1, raw), (2, _A)]:
        with sqlite3.connect(src) as conn:
            conn.execute('BEGIN')
            assets.set_primary(conn, key, selected, revision, visibility_sql='1=1')
        export_viewer_db(src, out, verbose=False)
        with sqlite3.connect(out) as conn:
            assert conn.execute('SELECT primary_path,revision FROM logical_assets WHERE id=?', (key,)).fetchone() == (selected, revision + 1)
    with sqlite3.connect(out) as conn:
        conn.execute('BEGIN')
        assets.set_primary(conn, key, raw, 3, visibility_sql='1=1')
    with sqlite3.connect(src) as conn:
        conn.execute('BEGIN')
        assets.set_primary(conn, key, _A, 3, visibility_sql='1=1')
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT primary_path,revision FROM logical_assets WHERE id=?', (key,)).fetchone() == (raw, 4)
        conn.execute('BEGIN')
        assets.dissolve(conn, key, 4, visibility_sql='1=1')
    export_viewer_db(src, out, verbose=False)
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT * FROM logical_assets').fetchall() == []
        assert conn.execute('SELECT path FROM photos WHERE path IN (?,?) ORDER BY path', (_A, raw)).fetchall() == [(raw,), (_A,)]


def test_logical_review_export_preserves_viewer_edits_and_omits_retired_history(tmp_path):
    from db import logical_assets as assets, logical_review as review

    src, out = str(tmp_path / 'review-source.db'), str(tmp_path / 'review-viewer.db')
    _make_source_db(src)
    raw, other_raw = '/photos/a.CR2', '/photos/b.CR2'

    def labels(conn, paths):
        return {path: dict(zip(('star_rating', 'is_kept', 'is_rejected', 'is_favorite'), row))
                for path in paths for row in conn.execute(
                    'SELECT star_rating,is_kept,is_rejected,is_favorite FROM photos WHERE path=?', (path,))}

    def edit(database, key, paths, patch, owner=''):
        with sqlite3.connect(database) as conn:
            conn.execute('BEGIN')
            data = labels(conn, paths)
            state = review.read(conn, key, owner, data)
            revision = conn.execute('SELECT revision FROM logical_assets WHERE id=?', (key,)).fetchone()[0]
            review.set_fields(conn, key, owner, revision, state['revision'], patch, origin='user',
                              visibility_sql='1=1', file_labels=data, input_token=state['input_token'])

    with sqlite3.connect(src) as conn:
        for path, name, rating in ((raw, 'a.CR2', 2), (other_raw, 'b.CR2', 1)):
            insert_photo(conn, {'path': path, 'filename': name, 'thumbnail': _thumb_bytes(), 'star_rating': rating})
        conn.execute('UPDATE photos SET star_rating=5 WHERE path=?', (_A,))
        key = assets.create(conn, [_A, raw], _A, visibility_sql='1=1')
        review.seed(conn, key, _A, 1, visibility_sql='1=1')
        retired = assets.create(conn, [_B, other_raw], _B, visibility_sql='1=1')
        review.seed(conn, retired, _B, 1, visibility_sql='1=1')
    edit(src, key, [_A, raw], {'star_rating': 3})
    edit(src, retired, [_B, other_raw], {'star_rating': 4}, 'private-retired-review-owner')
    with sqlite3.connect(src) as conn:
        conn.execute('BEGIN')
        assets.dissolve(conn, retired, 1, visibility_sql='1=1')
        conn.execute('INSERT INTO logical_review_imports VALUES (?,?,?,?,?)',
                     (key, '', 'star_rating', 'private-source-import-receipt', 999))
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute('SELECT owner,value FROM logical_review_fields').fetchall() == [('', 3)]
        assert conn.execute('SELECT signature FROM logical_review_imports').fetchone()[0] != 'private-source-import-receipt'
    assert b'private-retired-review-owner' not in Path(out).read_bytes()
    assert b'private-source-import-receipt' not in Path(out).read_bytes()

    for rating in (4, 1):
        edit(src, key, [_A, raw], {'star_rating': rating})
        export_viewer_db(src, out, verbose=False)
        with sqlite3.connect(out) as conn:
            conn.execute('BEGIN')
            assert review.read(conn, key, '', labels(conn, [_A, raw]))['values']['star_rating'] == rating
    edit(out, key, [_A, raw], {'star_rating': 4})
    with sqlite3.connect(src) as conn:
        conn.execute('BEGIN')
        assets.set_primary(conn, key, raw, 1, visibility_sql='1=1')
    edit(src, key, [_A, raw], {'star_rating': 2, 'is_favorite': 1})
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        conn.execute('BEGIN')
        current = review.read(conn, key, '', labels(conn, [_A, raw]))
        assert current['values']['star_rating'] == 4
        assert current['values']['is_favorite'] == 1
        assert current['source_path'] == _A
        assert conn.execute('SELECT primary_path FROM logical_assets WHERE id=?', (key,)).fetchone()[0] == raw
        assert labels(conn, [_A, raw])[_A]['star_rating'] == 5
        assert labels(conn, [_A, raw])[raw]['star_rating'] == 2
        review.reset_fields(conn, key, '', 2, current['revision'], ['star_rating'], visibility_sql='1=1',
                            file_labels=labels(conn, [_A, raw]), input_token=current['input_token'])
    export_viewer_db(src, out, verbose=False)
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        conn.execute('BEGIN')
        current = review.read(conn, key, '', labels(conn, [_A, raw]))
        assert current['values']['star_rating'] == 5
        assert current['origins']['star_rating'] == 'file'
        assert current['values']['is_favorite'] == 1


def test_logical_history_receipts_stay_private_and_viewer_history_survives_reexport(tmp_path):
    from db import logical_assets as assets, logical_review as review, logical_history as history

    src, out = str(tmp_path / 'logical-history-source.db'), str(tmp_path / 'logical-history-viewer.db')
    _make_source_db(src)
    raw = '/photos/a.CR2'
    with sqlite3.connect(src) as conn:
        conn.execute('INSERT INTO photos(path,filename,star_rating) VALUES (?,?,?)', (raw, 'a.CR2', 2))
        key = assets.create(conn, [_A, raw], _A, visibility_sql='1=1')
        review.seed(conn, key, _A, 1, visibility_sql='1=1')

    def edit(filename, actor, rating):
        with sqlite3.connect(filename) as conn:
            conn.execute('BEGIN IMMEDIATE')
            labels = {row[0]: dict(zip(history.FIELDS, row[1:])) for row in conn.execute(
                'SELECT path,star_rating,is_favorite,is_rejected,is_kept FROM photos')}
            before = history.capture(conn, key, '', labels)
            review.set_fields(conn, key, '', before['group_revision'], before['revision'], {'star_rating': rating}, origin='user',
                              visibility_sql='1=1', file_labels=labels, input_token=before['input_token'])
            after = history.capture(conn, key, '', labels)
            history.record(conn, actor, '', {key: before}, {key: after})

    edit(src, 'private-logical-source-history-actor', 4)
    export_viewer_db(src, out, verbose=False)
    assert b'private-logical-source-history-actor' not in Path(out).read_bytes()
    assert b'override_before' not in Path(out).read_bytes()
    init_database(out)
    edit(out, 'private-viewer-logical-history-actor', 3)
    export_viewer_db(src, out, verbose=False)
    with sqlite3.connect(out) as conn:
        assert conn.execute("SELECT owner,kind FROM organization_history").fetchall() == [('private-viewer-logical-history-actor', 'logical_review')]
    assert b'private-logical-source-history-actor' not in Path(out).read_bytes()


def _thumbnail_sizes(path):
    with sqlite3.connect(path) as conn:
        return {row[0]: row[1:] for row in conn.execute(
            'SELECT p.path, p.thumbnail_bytes, length(t.thumbnail) FROM photos p '
            'LEFT JOIN photo_thumbnails t ON t.photo_path = p.path')}


def test_full_export_of_a_released_library_carries_its_thumbnails_and_leaves_it_alone(tmp_path):
    src, out = str(tmp_path / 'released.db'), str(tmp_path / 'viewer.db')
    make_released_library(src)
    export_viewer_db(src, out, verbose=False)
    stored = {photo_path(i): thumbnail(i) for i in range(1, PHOTOS + 1) if thumbnail(i) is not None}
    assert len(stored) == 20
    with sqlite3.connect(out) as conn:
        assert dict(conn.execute('SELECT photo_path, thumbnail FROM photo_thumbnails')) == stored
        assert get_thumbnail(conn, photo_path(5)) is None
    assert upgrade_pending_at(src)


@pytest.mark.parametrize('released', ['source', 'output'])
def test_incremental_export_refuses_a_database_that_was_never_upgraded(tmp_path, released):
    src, out = str(tmp_path / 'scan.db'), str(tmp_path / 'viewer.db')
    (make_released_library if released == 'source' else _make_source_db)(src)
    (make_released_library if released == 'output' else _make_source_db)(out)
    before = Path(out).read_bytes()
    with pytest.raises(ThumbnailMoveError):
        export_viewer_db(src, out, verbose=False)
    assert Path(out).read_bytes() == before


def test_incremental_export_keeps_thumbnail_sizes_in_step(tmp_path):
    src, out = str(tmp_path / 'scan.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    export_viewer_db(src, out, thumbnail_size=320, verbose=False)
    with sqlite3.connect(src) as conn:
        insert_photo(conn, {'path': '/photos/c.jpg', 'filename': 'c.jpg', 'thumbnail': _thumb_bytes()})
    export_viewer_db(src, out, thumbnail_size=320, verbose=False)
    sizes = _thumbnail_sizes(out)
    assert set(sizes) == {_A, _B, '/photos/c.jpg'}
    assert all(recorded and recorded == actual for recorded, actual in sizes.values()), sizes


def _reference_downsize(blob):
    """The serial shrink of one picture at 320 px, written out to pin the exported bytes."""
    img = Image.open(BytesIO(blob))
    if max(img.size) <= 320:
        return blob
    img.thumbnail((320, 320), Image.Resampling.LANCZOS)
    buf = BytesIO()
    img.save(buf, format='JPEG', quality=80)
    return buf.getvalue()


# Pages of 4: corrupt pictures in the middle and at the end of a page, one small
# enough to be kept as it is, and three pages in all.
_PAGED_CORRUPT = {1: b'not a JPEG', 3: b'', 7: b'also not a JPEG'}


def _paged_picture(i, corrupt=_PAGED_CORRUPT):
    if i in corrupt:
        return corrupt[i]
    buf = BytesIO()
    edge = 200 if i == 5 else 640
    Image.effect_noise((edge, edge - i), 40).convert('RGB').save(buf, format='JPEG', quality=85)
    return buf.getvalue()


def _add_paged_photos(path, names, corrupt=_PAGED_CORRUPT):
    pictures = {}
    with sqlite3.connect(path) as conn:
        for i, name in names:
            photo = f'/paged/{name}.jpg'
            pictures[photo] = _paged_picture(i, corrupt)
            insert_photo(conn, {'path': photo, 'filename': f'{name}.jpg', 'thumbnail': pictures[photo]})
            conn.execute("INSERT INTO faces(photo_path,face_index,embedding,face_thumbnail) VALUES (?,0,X'',?)",
                         (photo, None if i == 6 else pictures[photo]))
    return pictures


def _exported_pictures(path):
    with sqlite3.connect(path) as conn:
        photos = dict(conn.execute('SELECT photo_path, thumbnail FROM photo_thumbnails'))
        faces = dict(conn.execute('SELECT photo_path, face_thumbnail FROM faces'))
    return photos, faces


def _expected(pictures, corrupt=_PAGED_CORRUPT):
    broken = set(corrupt.values())
    photos = {path: blob if blob in broken else _reference_downsize(blob) for path, blob in pictures.items()}
    faces = {path: None if path.endswith('/06.jpg') else blob for path, blob in photos.items()}
    return photos, faces


def test_full_export_shrinks_every_page_like_the_serial_loop(tmp_path, monkeypatch, caplog):
    from db import maintenance
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    init_database(src)
    pictures = _add_paged_photos(src, [(i, f'{i:02}') for i in range(13)])
    # A gap in the rowids, as deleted photos leave one.
    with sqlite3.connect(src) as conn:
        conn.execute('PRAGMA foreign_keys = ON')
        conn.execute("DELETE FROM photos WHERE path = '/paged/08.jpg'")
    del pictures['/paged/08.jpg']
    monkeypatch.setattr(maintenance, '_EXPORT_BATCH_SIZE', 4)

    with caplog.at_level('WARNING', logger='facet.db_maintenance'):
        export_viewer_db(src, out, verbose=False)

    assert _exported_pictures(out) == _expected(pictures)
    warnings = [r.getMessage() for r in caplog.records if r.getMessage().startswith('Skipping corrupt')]
    with sqlite3.connect(out) as conn:
        face_ids = [r[0] for r in conn.execute(
            "SELECT id FROM faces WHERE photo_path IN ('/paged/01.jpg','/paged/03.jpg','/paged/07.jpg') ORDER BY id")]
    assert warnings == [f'Skipping corrupt thumbnail for /paged/{i:02}.jpg' for i in (1, 3, 7)] + \
        [f'Skipping corrupt face thumbnail {face_id}' for face_id in face_ids]


@pytest.mark.parametrize('cap', [256 * 1024 * 1024, 1])
def test_incremental_export_shrinks_new_pictures_like_the_serial_loop(tmp_path, monkeypatch, cap):
    """A cap of 1 leaves all pages but the first to be shrunk under the writer lock."""
    from db import maintenance
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    export_viewer_db(src, out, verbose=False)
    pictures = _add_paged_photos(src, [(i, f'{i:02}') for i in range(13)], corrupt={})
    monkeypatch.setattr(maintenance, '_EXPORT_BATCH_SIZE', 4)
    monkeypatch.setattr(maintenance, '_PREPARED_THUMBNAIL_CAP', cap)

    export_viewer_db(src, out, verbose=False)

    photos, faces = _exported_pictures(out)
    expected_photos, expected_faces = _expected(pictures, corrupt={})
    assert {path: photos[path] for path in pictures} == expected_photos
    assert faces == expected_faces


def test_incremental_export_names_the_first_corrupt_new_thumbnail(tmp_path):
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    export_viewer_db(src, out, verbose=False)
    _add_paged_photos(src, [(i, f'{i:02}') for i in range(13)])

    with pytest.raises(ValueError, match=r'Cannot export thumbnail for /paged/01\.jpg'):
        export_viewer_db(src, out, verbose=False)


def test_picture_pool_drops_queued_pictures_on_ctrl_c(monkeypatch):
    from db import picture_pool
    monkeypatch.setattr(picture_pool, '_WORKERS', 1)
    started, queued, shrunk = threading.Event(), [], []

    def shrink(number):
        started.set()
        deadline = time.monotonic() + 1
        while not (queued and queued[-1].cancelled()) and time.monotonic() < deadline:
            time.sleep(0.01)
        shrunk.append(number)

    with pytest.raises(KeyboardInterrupt), picture_pool.picture_pool() as pool:
        queued.extend(pool.submit(shrink, number) for number in range(3))
        assert started.wait(10)
        raise KeyboardInterrupt

    assert shrunk == [0]


@pytest.mark.parametrize('error', [RuntimeError, KeyboardInterrupt])
def test_full_export_stops_its_shrink_threads_on_an_error(tmp_path, monkeypatch, error):
    from db import maintenance
    src, out = str(tmp_path / 'source.db'), str(tmp_path / 'viewer.db')
    _make_source_db(src)
    shrinking = []

    def fail(*args):
        shrinking.append(threading.current_thread())
        raise error('shrink failed')

    monkeypatch.setattr(maintenance, 'downsized_jpeg', fail)

    with pytest.raises(error, match='shrink failed'):
        export_viewer_db(src, out, verbose=False)

    assert shrinking and threading.current_thread() not in shrinking
    assert not any(thread.is_alive() for thread in shrinking)
    assert not Path(out).exists()
