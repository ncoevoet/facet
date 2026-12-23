"""The stored vector of a caption never outlives its text (trigger ``photos_caption_vector``)."""

import sqlite3
from contextlib import closing

import pytest

from db.schema import COMPARISONS_COLUMNS, _build_create_table_sql, init_database
from tests.conftest import insert_photo

PATH = '/caption-vector/a.jpg'


def _vector(conn, path=PATH):
    return conn.execute("SELECT caption_embedding FROM photos WHERE path = ?", (path,)).fetchone()[0]


@pytest.fixture()
def library(tmp_path):
    db_path = str(tmp_path / 'library.db')
    init_database(db_path)
    conn = sqlite3.connect(db_path)
    insert_photo(conn, {'path': PATH, 'caption': 'a red boat', 'caption_embedding': b'boat'})
    insert_photo(conn, {'path': '/caption-vector/b.jpg', 'caption': 'a red boat', 'caption_embedding': b'other'})
    conn.commit()
    yield conn
    conn.close()


@pytest.mark.parametrize('assignment, expected', [
    ("caption = 'a blue car'", None),
    ("caption = NULL", None),
    ("caption = 'a red boat'", b'boat'),
    ("caption_translated = 'ein rotes Boot'", b'boat'),
    ("caption = 'a blue car', caption_embedding = x'636172'", b'car'),
], ids=['changed', 'cleared', 'same text', 'translated', 'new text with its vector'])
def test_the_vector_goes_with_its_text(library, assignment, expected):
    library.execute(f"UPDATE photos SET {assignment} WHERE path = ?", (PATH,))
    assert _vector(library) == expected
    assert _vector(library, '/caption-vector/b.jpg') == b'other'


def test_a_library_from_before_the_vectors_gets_the_trigger(tmp_path):
    """Its upgrade renames a table before the column is added, and SQLite checks every trigger on a rename."""
    db_path = str(tmp_path / 'old.db')
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute("CREATE TABLE photos (path TEXT PRIMARY KEY, caption TEXT)")
        conn.execute("INSERT INTO photos VALUES (?, 'a red boat')", (PATH,))
        conn.execute(_build_create_table_sql(
            'comparisons', COMPARISONS_COLUMNS, constraints=['UNIQUE(photo_a_path, photo_b_path)']))
        conn.commit()
        for _ in range(2):
            init_database(db_path)
        conn.execute("UPDATE photos SET caption_embedding = x'01' WHERE path = ?", (PATH,))
        conn.execute("UPDATE photos SET caption = 'a blue car' WHERE path = ?", (PATH,))
        assert _vector(conn) is None


def test_a_caption_edited_in_the_viewer_drops_the_vector(edition_client, seed_photos_prefix):
    from db.connection import get_connection
    seed_photos_prefix('/caption-vector/', [{'path': PATH, 'caption': 'a red boat', 'caption_embedding': b'boat'}])
    assert edition_client.put('/api/caption', json={'path': PATH, 'caption': 'a blue car'}).status_code == 200
    with get_connection() as conn:
        assert _vector(conn) is None
