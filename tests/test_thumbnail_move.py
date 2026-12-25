"""Moving a released library's thumbnails to their own table (``db.thumbnails``)."""

import shutil
import sqlite3
from collections import namedtuple

import pytest

from db import maintenance, thumbnails
from db.schema import create_photo_indexes, init_database
from tests._released_library import PHOTOS, connect, make_released_library, photo_path, thumbnail

@pytest.fixture()
def library(tmp_path, monkeypatch):
    """A released library, moved in small batches."""
    monkeypatch.setattr(thumbnails, 'MOVE_BATCH_PHOTOS', 4)
    monkeypatch.setattr(thumbnails, '_COPY_BATCH_PHOTOS', 7)
    make_released_library(tmp_path / 'library.db')
    return tmp_path / 'library.db'


def _photos(conn):
    return conn.execute('SELECT rowid, path, filename, aggregate, caption, clip_embedding, preview_revision '
                        'FROM photos ORDER BY rowid').fetchall()


def _objects(conn, kind):
    return {row[0]: row[1] for row in conn.execute(
        "SELECT name, sql FROM sqlite_master WHERE type = ? AND sql IS NOT NULL AND name NOT LIKE 'sqlite%'", (kind,))}


def _has_old_table(db):
    with sqlite3.connect(db) as conn:
        return thumbnails._OLD_TABLE in _objects(conn, 'table')


def _stop_at(db, chance):
    """A ``should_stop`` that says yes at one chance of a whole move of ``db``; negative counts from the end."""
    copy, chances = f'{db}.copy', []
    shutil.copyfile(db, copy)
    thumbnails.upgrade_library(copy, should_stop=lambda: chances.append(1))
    asked = iter(range(range(len(chances))[chance]))
    return lambda: next(asked, None) is None


def _assert_moved(db, photos):
    with sqlite3.connect(db) as conn:
        assert not thumbnails.move_pending(conn)
        assert _photos(conn) == photos
        assert conn.execute('SELECT path, thumbnail, thumbnail_bytes FROM photos ORDER BY path').fetchall() == [
            (photo_path(i), None, len(thumbnail(i)) if thumbnail(i) else None) for i in range(1, PHOTOS + 1)]
        assert conn.execute('SELECT photo_path, thumbnail FROM photo_thumbnails ORDER BY photo_path').fetchall() == [
            (photo_path(i), thumbnail(i)) for i in range(1, PHOTOS + 1) if thumbnail(i)]
        assert conn.execute('PRAGMA foreign_key_check').fetchall() == []
        assert conn.execute('PRAGMA integrity_check').fetchall() == [('ok',)]


def _read_photos(db):
    with sqlite3.connect(db) as conn:
        return _photos(conn)


class TestMovingAReleasedLibrary:
    def test_opening_it_moves_nothing_and_says_so(self, library):
        init_database(library)
        with sqlite3.connect(library) as conn:
            assert thumbnails.move_pending(conn)
            assert conn.execute('SELECT COUNT(thumbnail) FROM photos').fetchone() == (20,)
            assert conn.execute('SELECT COUNT(*) FROM photo_thumbnails').fetchone() == (0,)
        with pytest.raises(thumbnails.ThumbnailMoveError, match='python database.py --db'):
            thumbnails.require_moved(library)

    def test_every_thumbnail_and_every_other_column_arrives(self, library):
        photos, shares = _read_photos(library), []
        assert thumbnails.upgrade_library(library, on_progress=shares.append)
        _assert_moved(library, photos)
        assert shares == sorted(shares) and shares[-1] == 1
        thumbnails.require_moved(library)

    def test_the_schema_is_that_of_a_new_library(self, library, tmp_path):
        thumbnails.upgrade_library(library)
        init_database(tmp_path / 'new.db')
        with connect(library) as moved, connect(tmp_path / 'new.db') as new:
            create_photo_indexes(moved)
            assert _objects(moved, 'trigger') == _objects(new, 'trigger')
            assert _objects(moved, 'index').keys() == _objects(new, 'index').keys()
            # The vector index only exists once a library holds embeddings.
            assert {name for name in _objects(moved, 'table') if not name.startswith('photos_vec')} == _objects(
                new, 'table').keys()

    def test_the_other_tables_still_follow_photos(self, library):
        thumbnails.upgrade_library(library)
        with connect(library) as conn:
            assert conn.execute("SELECT rowid FROM photos_fts WHERE photos_fts MATCH 'number7'").fetchall() == [(21,)]
            conn.execute("UPDATE photos SET caption = 'harbour' WHERE path = ?", (photo_path(7),))
            assert conn.execute("SELECT rowid FROM photos_fts WHERE photos_fts MATCH 'harbour'").fetchall() == [(21,)]
            conn.execute('DELETE FROM photos WHERE path = ?', (photo_path(1),))
            for table in ('faces', 'photo_tags', 'photo_thumbnails'):
                assert conn.execute(
                    f'SELECT COUNT(*) FROM {table} WHERE photo_path = ?', (photo_path(1),)).fetchone() == (0,), table

    @pytest.mark.parametrize('stop', [*range(6), *range(-10, 0)])
    def test_a_move_stopped_anywhere_is_completed_by_the_next_one(self, library, stop):
        """``stop`` counts the chances to stop: the first ones copy photos, the next ones move thumbnails
        and the last two look for a dynamic range on the old scale."""
        photos = _read_photos(library)
        assert not thumbnails.upgrade_library(library, should_stop=_stop_at(library, stop))
        assert _read_photos(library) == photos
        assert thumbnails.upgrade_pending_at(library)
        assert _has_old_table(library) == (-10 <= stop < -2)
        assert thumbnails.upgrade_library(library)
        _assert_moved(library, photos)

    def test_a_failure_while_photos_is_rewritten_changes_nothing(self, library, monkeypatch):
        init_database(library)
        with sqlite3.connect(library) as conn:
            before = [conn.execute(f'SELECT * FROM {table}').fetchall() for table in ('sqlite_master', 'photos')]
        monkeypatch.setattr(thumbnails, '_GUARDS', {'broken': 'not sql'})
        with connect(library) as conn:
            with pytest.raises(sqlite3.OperationalError):
                thumbnails.move_thumbnails(conn)
            assert conn.execute('PRAGMA foreign_keys').fetchone() == (1,)
            assert conn.execute('PRAGMA legacy_alter_table').fetchone() == (0,)
        with sqlite3.connect(library) as conn:
            assert [conn.execute(f'SELECT * FROM {table}').fetchall() for table in ('sqlite_master', 'photos')] == before

    def test_it_refuses_to_start_without_room(self, library, monkeypatch):
        photos = _read_photos(library)
        monkeypatch.setattr(shutil, 'disk_usage', lambda path: namedtuple('usage', 'total used free')(1, 1, 1000))
        with pytest.raises(thumbnails.ThumbnailMoveError, match='not enough free disk space'):
            thumbnails.upgrade_library(library)
        assert _read_photos(library) == photos
        with sqlite3.connect(library) as conn:
            assert conn.execute('SELECT COUNT(thumbnail) FROM photos').fetchone() == (20,)

    def test_the_room_it_asks_for_does_not_follow_the_size_of_the_thumbnails(self, library, monkeypatch):
        """An export with small thumbnails copies as much per photo as a library with large ones."""
        asked = []
        monkeypatch.setattr(maintenance, 'check_disk_space', lambda path, needed, margin: asked.append(needed) or (True, 0, 0))
        with connect(library) as conn:
            thumbnails._check_free_space(conn)
            conn.execute('UPDATE photos SET thumbnail = zeroblob(500000)')
            conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            thumbnails._check_free_space(conn)
        assert asked == [thumbnails._FREE_SPACE_FLOOR_BYTES + PHOTOS * thumbnails._FREE_SPACE_BYTES_PER_PHOTO] * 2

    def test_a_photo_deleted_between_two_moves_is_left_out(self, library):
        assert not thumbnails.upgrade_library(library, should_stop=_stop_at(library, -4))
        with connect(library) as conn:
            conn.execute('DELETE FROM photos WHERE path = ?', (photo_path(PHOTOS - 1),))
        assert thumbnails.upgrade_library(library)
        with sqlite3.connect(library) as conn:
            assert conn.execute('SELECT COUNT(*) FROM photo_thumbnails').fetchone() == (19,)
            assert conn.execute('PRAGMA foreign_key_check').fetchall() == []


class TestALibraryThatHoldsNone:
    def test_a_new_library_has_nothing_to_move(self, tmp_path):
        init_database(tmp_path / 'new.db')
        thumbnails.require_moved(tmp_path / 'new.db')

    def test_an_old_library_without_thumbnails_is_completed_when_it_is_opened(self, library, tmp_path):
        with sqlite3.connect(library) as conn:
            conn.execute('UPDATE photos SET thumbnail = NULL')
        init_database(library)
        init_database(tmp_path / 'new.db')
        with sqlite3.connect(library) as conn, sqlite3.connect(tmp_path / 'new.db') as new:
            assert not thumbnails.move_pending(conn)
            assert _objects(conn, 'trigger') == _objects(new, 'trigger')
            assert _objects(conn, 'index') == _objects(new, 'index')

    @pytest.mark.parametrize('created', range(5))
    def test_a_first_start_stopped_between_two_triggers_is_completed_by_the_next(self, tmp_path, created):
        class Stopped(sqlite3.Connection):
            left = created

            def execute(self, sql, *args):
                if sql.startswith('CREATE TRIGGER'):
                    if not self.left:
                        raise KeyboardInterrupt
                    self.left -= 1
                return super().execute(sql, *args)

        db = tmp_path / 'new.db'
        init_database(db)
        with sqlite3.connect(db) as conn:
            triggers = _objects(conn, 'trigger')
            ours = [name for name in triggers if name in {**thumbnails._GUARDS, **thumbnails._THUMBNAIL_TRIGGERS}]
            assert len(ours) == 5
            for name in ours:
                conn.execute(f'DROP TRIGGER {name}')
        with sqlite3.connect(db, factory=Stopped) as conn, pytest.raises(KeyboardInterrupt):
            thumbnails.finish_if_nothing_to_move(conn)

        init_database(db)

        with sqlite3.connect(db) as conn:
            assert _objects(conn, 'trigger') == triggers

    def test_a_missing_file_is_not_pending(self, tmp_path):
        assert not thumbnails.upgrade_pending_at(tmp_path / 'absent.db')
        assert not (tmp_path / 'absent.db').exists()


class TestTheStoredThumbnail:
    @pytest.fixture()
    def conn(self, tmp_path):
        init_database(tmp_path / 'new.db')
        with connect(tmp_path / 'new.db') as conn:
            conn.execute("INSERT INTO photos (path, filename) VALUES ('/a.jpg', 'a.jpg')")
            yield conn

    def _state(self, conn):
        return conn.execute('SELECT thumbnail_bytes, preview_revision FROM photos').fetchone()

    def test_saving_one_keeps_its_size_and_the_preview_version(self, conn):
        assert thumbnails.get_thumbnail(conn, '/a.jpg') is None
        thumbnails.save_thumbnails(conn, [('/a.jpg', b'123')])
        assert self._state(conn) == (3, None)
        thumbnails.save_thumbnails(conn, [('/a.jpg', b'123')])
        assert self._state(conn) == (3, None)
        thumbnails.save_thumbnails(conn, [('/a.jpg', b'other')])
        size, revision = self._state(conn)
        assert size == 5 and len(revision) == 32
        assert thumbnails.get_thumbnail(conn, '/a.jpg') == b'other'

    def test_it_follows_its_photo(self, conn):
        thumbnails.save_thumbnails(conn, [('/a.jpg', b'123')])
        conn.execute("UPDATE photos SET path = '/b.jpg'")
        assert thumbnails.get_thumbnail(conn, '/b.jpg') == b'123'
        conn.execute('DELETE FROM photo_thumbnails')
        assert self._state(conn)[0] is None

    def test_one_left_behind_by_a_deleted_photo_is_taken_over(self, conn):
        thumbnails.save_thumbnails(conn, [('/a.jpg', b'123')])
        conn.execute('PRAGMA foreign_keys = OFF')
        conn.execute('DELETE FROM photos')
        conn.execute("INSERT INTO photos (path, filename) VALUES ('/a.jpg', 'a.jpg')")
        assert self._state(conn)[0] is None
        thumbnails.save_thumbnails(conn, [('/a.jpg', b'123')])
        assert self._state(conn)[0] == 3

    def test_an_older_release_cannot_store_one_in_photos(self, conn):
        for statement in ("INSERT INTO photos (path, thumbnail) VALUES ('/b.jpg', x'00')",
                          "UPDATE photos SET thumbnail = x'00'"):
            with pytest.raises(sqlite3.IntegrityError, match='upgraded by a newer Facet'):
                conn.execute(statement)
