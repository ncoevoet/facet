"""A library as the last release that kept its thumbnails in ``photos`` left it."""

import sqlite3
from pathlib import Path

from db.connection import apply_pragmas

RELEASED_SCHEMA = Path(__file__).parent / 'fixtures' / 'photo_stacks_v1_23_1_schema.sql'
# What releases up to 1.33 built on photos.thumbnail after that schema.
OLD_PREVIEW_TRIGGER = """CREATE TRIGGER photos_preview_revision AFTER UPDATE OF thumbnail ON photos
    WHEN OLD.thumbnail IS NOT NEW.thumbnail BEGIN
    UPDATE photos SET preview_revision = lower(hex(randomblob(16))) WHERE path = NEW.path; END"""
OLD_INDEX = 'CREATE INDEX idx_date_asc_cover ON photos(date_taken ASC, path, length(thumbnail))'
PHOTOS = 25


def photo_path(i):
    return f'/lib/{i:03d}.jpg'


def thumbnail(i):
    """Every fifth photo has none."""
    return None if i % 5 == 0 else bytes([i]) * (20_000 + i)


def connect(path):
    conn = sqlite3.connect(path, isolation_level=None)
    apply_pragmas(conn)
    return conn


def make_released_library(db):
    """``PHOTOS`` photos with gaps in their row ids, a face, a tag and a search index."""
    conn = sqlite3.connect(db)
    conn.executescript(RELEASED_SCHEMA.read_text())
    conn.execute('ALTER TABLE photos ADD COLUMN preview_revision TEXT')
    conn.executemany(
        'INSERT INTO photos (rowid, path, filename, date_taken, aggregate, caption, thumbnail, clip_embedding, '
        "preview_revision) VALUES (?, ?, ?, '2024:01:01 00:00:00', ?, ?, ?, ?, ?)",
        [(i * 3, photo_path(i), f'{i:03d}.jpg', i / 10, f'lighthouse number{i}', thumbnail(i), bytes(3000), f'rev{i}')
         for i in range(1, PHOTOS + 1)])
    conn.execute("INSERT INTO faces (photo_path, face_index, embedding) VALUES (?, 0, x'00')", (photo_path(1),))
    conn.execute("INSERT INTO photo_tags (photo_path, tag) VALUES (?, 'sea')", (photo_path(1),))
    conn.execute("INSERT INTO photos_fts (photos_fts) VALUES ('rebuild')")
    conn.execute(OLD_PREVIEW_TRIGGER)
    conn.execute('DROP INDEX idx_date_asc_cover')
    conn.execute(OLD_INDEX)
    conn.commit()
    conn.close()
