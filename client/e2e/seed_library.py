"""Seed a throwaway Facet library for the browser flows, then (with ``serve``) start the viewer on it.

No models and no scan: the photos are synthetic solid-colour images and their rows are written
straight into a database built by ``db.schema.init_database``, the same schema the scanner uses.
Each flow owns its own folder, and a flow that changes its folder resets it first (``reset``), so
flows never depend on one another's changes, nor on an earlier run of themselves.

    python client/e2e/seed_library.py serve --port 5099 --edition-password <pw>   # seed .work, run the viewer
    python client/e2e/seed_library.py reset <folder>                   # restore one folder as seeded
    python client/e2e/seed_library.py reimport <edit_path> <#rrggbb>   # see reimport() below
    python client/e2e/seed_library.py rate <path> <stars>               # see rate() below
"""

import argparse
import contextlib
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
WORK = os.path.join(REPO, 'client', 'e2e', '.work')
LIBRARY = os.path.join(WORK, 'library')
DB_PATH = os.path.join(WORK, 'facet_e2e.db')
CONFIG_PATH = os.path.join(WORK, 'scoring_config.json')
# send2trash honours XDG_DATA_HOME: a deleted test photo lands here, not in the user's own Trash.
XDG_DATA_HOME = os.path.join(WORK, 'xdg-data')
# The one place the exports (portfolio site) may write; viewer.export.allowed_target_dirs names it.
EXPORTS = os.path.join(WORK, 'exports')

sys.path.insert(0, REPO)

# folder -> [(file name, colour, aggregate, burst lead, AI edit of)]. One burst per folder, except 'review'.
PHOTOS = {
    # 01 strip + 02 hide bursts (read-only): the edit outscores both frames and leads.
    'burst': [('IMG_0001.jpg', '#3c6e47', 5.0, 0, None),
              ('IMG_0002.jpg', '#6e5a3c', 4.0, 0, None),
              ('IMG_0001_agy_1.jpg', '#2f9e44', 6.0, 1, 'IMG_0001.jpg')],
    # 03 reused name: the red edit is deleted and a blue one imported under the same name.
    # The red edit leads, so its card is in the gallery under Hide bursts.
    'reuse': [('IMG_0100.jpg', '#888888', 5.0, 0, None),
              ('IMG_0100_agy_1.jpg', '#e03131', 6.0, 1, 'IMG_0100.jpg')],
    # 04 lead delete: the edit leads; deleting it must hand the lead to IMG_0200.
    'lead': [('IMG_0200.jpg', '#1971c2', 5.0, 0, None),
             ('IMG_0201.jpg', '#5f3dc4', 3.0, 0, None),
             ('IMG_0200_agy_1.jpg', '#f08c00', 7.0, 1, 'IMG_0200.jpg')],
    # 06-08 photo page, albums, edition gate: two plain photos, no burst, no AI edit.
    # Each is a one-photo group so none is folded away by Hide bursts.
    'review': [('IMG_0300.jpg', '#0c8599', 6.0, 1, None),
               ('IMG_0301.jpg', '#c2255c', 4.0, 1, None)],
    # 09-11 gallery sort, filters, search and batch rating: five plain photos with distinct scores,
    # cameras and captions (EXTRA), so one filter narrows the folder to a known subset.
    'filter': [('IMG_0400.jpg', '#364fc7', 8.0, 1, None),
               ('IMG_0401.jpg', '#37b24d', 6.5, 1, None),
               ('IMG_0402.jpg', '#f59f00', 5.0, 1, None),
               ('IMG_0403.jpg', '#ae3ec9', 3.5, 1, None),
               ('IMG_0404.jpg', '#e8590c', 2.0, 1, None)],
    # 12 culling: one plain three-frame burst (no AI edit); IMG_0500 leads.
    'cull': [('IMG_0500.jpg', '#1098ad', 7.0, 1, None),
             ('IMG_0501.jpg', '#74b816', 5.0, 0, None),
             ('IMG_0502.jpg', '#d6336c', 3.0, 0, None)],
    # 19 delete from the selection bar: two plain photos, one of which the flow deletes.
    'trash': [('IMG_0700.jpg', '#862e9c', 4.5, 1, None),
              ('IMG_0701.jpg', '#2b8a3e', 3.5, 1, None)],
    # 20 persons: four photos with faces seeded by _seed_people (see PEOPLE).
    'people': [('IMG_0800.jpg', '#5c940d', 6.0, 1, None),
               ('IMG_0801.jpg', '#1864ab', 5.5, 1, None),
               ('IMG_0802.jpg', '#a61e4d', 5.0, 1, None),
               ('IMG_0803.jpg', '#e67700', 4.5, 1, None)],
    # 21 map: two photos with GPS (EXTRA) and one without.
    'places': [('IMG_0900.jpg', '#087f5b', 6.0, 1, None),
               ('IMG_0901.jpg', '#c92a2a', 5.0, 1, None),
               ('IMG_0902.jpg', '#343a40', 4.0, 1, None)],
    # 14, 17 photo page edits (rating, favourite): a single photo.
    'edit': [('IMG_0600.jpg', '#495057', 5.5, 1, None)],
    # 35 keyboard undo: two plain photos the flow rates.
    'undo': [('IMG_1000.jpg', '#0b7285', 6.0, 1, None),
             ('IMG_1001.jpg', '#d9480f', 5.0, 1, None)],
    # 37 keyboard: one exposure bracket of three frames (EXTRA), stepped through on the photo page.
    'bracket': [('IMG_1100.jpg', '#212529', 4.0, 1, None),
                ('IMG_1101.jpg', '#868e96', 5.0, 1, None),
                ('IMG_1102.jpg', '#dee2e6', 4.5, 1, None)],
}
DATE = {'burst': '2026:01:10 10:00:', 'reuse': '2026:01:11 10:00:', 'lead': '2026:01:12 10:00:',
        'review': '2026:01:13 10:00:', 'filter': '2026:02:14 10:00:', 'cull': '2026:03:15 10:00:',
        'edit': '2026:04:16 10:00:', 'trash': '2026:05:17 10:00:',
        'people': '2026:06:18 10:00:', 'places': '2026:07:19 10:00:', 'undo': '2026:08:20 10:00:', 'bracket': '2026:09:21 10:00:'}
# Folders whose every photo is its own one-photo group (no burst), so Hide bursts folds nothing.
SOLO = ('review', 'filter', 'edit', 'trash', 'people', 'places', 'undo', 'bracket')
# (folder, file name) -> extra photos columns. Only what a flow filters, sorts or searches on.
EXTRA = {
    ('filter', 'IMG_0400.jpg'): {'camera_model': 'E2E Alpha', 'iso': 100, 'caption': 'a red kayak on a calm lake'},
    ('filter', 'IMG_0401.jpg'): {'camera_model': 'E2E Alpha', 'iso': 200, 'caption': 'a mountain hut at dawn'},
    ('filter', 'IMG_0402.jpg'): {'camera_model': 'E2E Beta', 'iso': 400, 'caption': 'a crowded market street'},
    ('filter', 'IMG_0403.jpg'): {'camera_model': 'E2E Beta', 'iso': 800, 'caption': 'a sleeping cat on a sofa'},
    ('filter', 'IMG_0404.jpg'): {'camera_model': 'E2E Beta', 'iso': 1600, 'caption': 'a dark empty corridor'},
    ('places', 'IMG_0900.jpg'): {'gps_latitude': 48.8584, 'gps_longitude': 2.2945},
    ('places', 'IMG_0901.jpg'): {'gps_latitude': 40.6892, 'gps_longitude': -74.0445},
    ('bracket', 'IMG_1100.jpg'): {'sequence_kind': 'bracket', 'sequence_group_id': 1, 'sequence_ev_offset': -2.0},
    ('bracket', 'IMG_1101.jpg'): {'sequence_kind': 'bracket', 'sequence_group_id': 1, 'sequence_ev_offset': 0.0},
    ('bracket', 'IMG_1102.jpg'): {'sequence_kind': 'bracket', 'sequence_group_id': 1, 'sequence_ev_offset': 2.0},
}
# 'people' faces: person key -> (name or None, [file names]). Two of them are the same person
# (IMG_0800 + IMG_0801, named 'Ada E2E'); the other is an unnamed cluster (IMG_0802 + IMG_0803).
PEOPLE = {'ada': ('Ada E2E', ['IMG_0800.jpg', 'IMG_0801.jpg']), 'unnamed': (None, ['IMG_0802.jpg', 'IMG_0803.jpg'])}


def _jpeg(colour, size):
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', size, colour).save(buf, 'JPEG', quality=90)
    return buf.getvalue()


def _histogram(thumbnail):
    """The scanner's own histogram for the photo page's RGB widget (every scanned row has one)."""
    import cv2
    import numpy as np
    from analyzers.technical import TechnicalAnalyzer
    image = cv2.imdecode(np.frombuffer(thumbnail, np.uint8), cv2.IMREAD_COLOR)
    return TechnicalAnalyzer.get_histogram_data(image)['histogram_bytes']


def _insert_photo(conn, folder, name, colour, aggregate, lead, group, second):
    from db.thumbnails import save_thumbnails
    extra = EXTRA.get((folder, name), {})
    path = os.path.join(LIBRARY, folder, name)
    with open(path, 'wb') as fh:
        fh.write(_jpeg(colour, (1200, 800)))
    thumbnail = _jpeg(colour, (640, 427))
    conn.execute(
        'INSERT OR REPLACE INTO photos (path, filename, histogram_data, image_width, image_height, '
        'aggregate, aesthetic, category, date_taken, burst_group_id, is_burst_lead, phash, scanned_at) '
        "VALUES (?, ?, ?, 1200, 800, ?, ?, 'default', ?, ?, ?, ?, datetime('now'))",
        (path, name, _histogram(thumbnail), aggregate, aggregate, DATE[folder] + f'{second:02d}',
         group, lead, f'{group:016x}'))
    save_thumbnails(conn, [(path, thumbnail)])
    if extra:
        conn.execute(f"UPDATE photos SET {', '.join(f'{c} = ?' for c in extra)} WHERE path = ?", (*extra.values(), path))
    return path


def _seed_people(conn):
    import numpy as np
    conn.execute('DELETE FROM faces')
    conn.execute('DELETE FROM persons')
    for number, (name, files) in enumerate(PEOPLE.values()):
        vector = np.zeros(512, dtype=np.float32)
        vector[number] = 1.0
        thumb = _jpeg('#888888', (160, 160))
        cursor = conn.execute('INSERT INTO persons (name, face_count, face_thumbnail, centroid, auto_clustered) '
                              'VALUES (?, ?, ?, ?, ?)', (name, len(files), thumb, vector.tobytes(), 0 if name else 1))
        person = cursor.lastrowid
        for index, file in enumerate(files):
            path = os.path.join(LIBRARY, 'people', file)
            face = conn.execute('INSERT INTO faces (photo_path, face_index, embedding, bbox_x1, bbox_y1, bbox_x2, '
                                'bbox_y2, confidence, person_id, face_thumbnail) VALUES (?, 0, ?, 400, 200, 800, 600, '
                                '0.99, ?, ?)', (path, vector.tobytes(), person, thumb)).lastrowid
            conn.execute('UPDATE photos SET face_count = 1, face_ratio = 0.25 WHERE path = ?', (path,))
            if index == 0:
                conn.execute('UPDATE persons SET representative_face_id = ? WHERE id = ?', (face, person))


def _seed_folder(conn, folder):
    group = list(PHOTOS).index(folder) + 1
    photos = PHOTOS[folder]
    os.makedirs(os.path.join(LIBRARY, folder))
    for second, (name, colour, aggregate, lead, _) in enumerate(photos):
        _insert_photo(conn, folder, name, colour, aggregate, lead, group * 100 + second if folder in SOLO else group,
                      second)
    for revision, (name, _, _, _, source) in enumerate((p for p in photos if p[4]), start=1):
        conn.execute('INSERT INTO photo_ai_edits (edit_path, source_path, tool, note, revision, captioned) '
                     "VALUES (?, ?, 'antigravity-gemini', 'e2e edit', ?, 1)",
                     (os.path.join(LIBRARY, folder, name), os.path.join(LIBRARY, folder, source), revision))
    if folder == 'people':
        _seed_people(conn)


def seed(edition_password):
    from db.schema import init_database
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(LIBRARY)
    with open(CONFIG_PATH, 'w', encoding='utf-8') as fh:
        json.dump({'viewer': {'edition_password': edition_password, 'scan_directories': [LIBRARY],
                              'cull': {'allow_trash': True},
                              'features': {'show_scan_button': True},
                              'export': {'allowed_target_dirs': [EXPORTS]}}}, fh, indent=2)
    init_database(DB_PATH)
    conn = sqlite3.connect(DB_PATH)
    for folder in PHOTOS:
        _seed_folder(conn, folder)
    conn.commit()
    conn.close()


def reset(folder):
    """Put one folder back as seed() wrote it: its files, its rows and its AI edit links."""
    conn = sqlite3.connect(DB_PATH)
    prefix = os.path.join(LIBRARY, folder, '')
    conn.execute('DELETE FROM photos WHERE substr(path, 1, ?) = ?', (len(prefix), prefix))
    conn.execute('DELETE FROM photo_ai_edits WHERE substr(edit_path, 1, ?) = ?', (len(prefix), prefix))
    shutil.rmtree(prefix, ignore_errors=True)
    _seed_folder(conn, folder)
    conn.commit()
    conn.close()


def reimport(edit_path, colour):
    """Delete an edit and bring a new one in under the same name, as import + scan would.

    The new row is written the way the scanner writes it (no preview_revision), and then the
    post-scan step runs, so the flow exercises the real apply_ai_edit_captions."""
    from db.ai_edits import apply_ai_edit_captions
    conn = sqlite3.connect(DB_PATH)
    source, revision = conn.execute('SELECT source_path, revision FROM photo_ai_edits WHERE edit_path = ?',
                                    (edit_path,)).fetchone()
    group, aggregate, lead = conn.execute('SELECT burst_group_id, aggregate, is_burst_lead FROM photos WHERE path = ?',
                                          (edit_path,)).fetchone()
    conn.execute('DELETE FROM photos WHERE path = ?', (edit_path,))   # the trigger drops the link row
    folder = os.path.basename(os.path.dirname(edit_path))
    # Same score and lead as before: only the picture changes, as with a real second edit.
    _insert_photo(conn, folder, os.path.basename(edit_path), colour, aggregate, lead, group, 30)
    conn.execute('INSERT INTO photo_ai_edits (edit_path, source_path, tool, note, revision) '
                 "VALUES (?, ?, 'antigravity-gemini', 'e2e edit, again', ?)", (edit_path, source, revision))
    apply_ai_edit_captions(conn)
    conn.commit()
    conn.close()


def rate(path, stars):
    """Change a rating behind the organization history's back, as a rescan or an import does."""
    with contextlib.closing(sqlite3.connect(DB_PATH)) as conn, conn:
        conn.execute('UPDATE photos SET star_rating = ? WHERE path = ?', (stars, path))


def serve(port, edition_password):
    seed(edition_password)
    env = {**os.environ, 'FACET_CONFIG': CONFIG_PATH, 'DB_PATH': DB_PATH, 'PYTHONIOENCODING': 'utf-8',
           'FACET_BUILD': 'e2e', 'XDG_DATA_HOME': XDG_DATA_HOME}
    sys.exit(subprocess.call([sys.executable, 'viewer.py', '--port', str(port),
                              '--host', '127.0.0.1'], cwd=REPO, env=env))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='cmd', required=True)
    sd = sub.add_parser('seed')
    sd.add_argument('--edition-password', required=True)
    s = sub.add_parser('serve')
    s.add_argument('--port', type=int, default=5099)
    s.add_argument('--edition-password', required=True)
    rs = sub.add_parser('reset')
    rs.add_argument('folder', choices=list(PHOTOS))
    r = sub.add_parser('reimport')
    r.add_argument('edit_path')
    r.add_argument('colour')
    rt = sub.add_parser('rate')
    rt.add_argument('path')
    rt.add_argument('stars', type=int)
    args = parser.parse_args()
    os.chdir(REPO)
    if args.cmd == 'seed':
        seed(args.edition_password)
    elif args.cmd == 'serve':
        serve(args.port, args.edition_password)
    elif args.cmd == 'reset':
        reset(args.folder)
    elif args.cmd == 'rate':
        rate(args.path, args.stars)
    else:
        reimport(args.edit_path, args.colour)
