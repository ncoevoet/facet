"""A forced face extraction replaces a photo's faces only once its new detection succeeded."""
import logging
import re
import sqlite3
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from db import person_carry_over, person_centroids
from db.embedding_space import ARCFACE_MODEL
from db.manual_faces import source_identity
from db.schema import init_database
from faces import clusterer
from faces.clusterer import extract_faces_from_existing

OLD_BOX = (0, 0, 20, 20)
NEW_BOX = [1, 1, 21, 21]


def _vector(axis):
    return np.eye(512, dtype=np.float32)[axis].tobytes()


class Analyzer:
    """Finds one face per photo; ``outcomes`` maps a photo's index (its width - 40) to another result."""

    def __init__(self, outcomes=None, available=True):
        self.outcomes = outcomes or {}
        self.available = available

    def analyze_faces(self, img_cv):
        outcome = self.outcomes.get(img_cv.shape[1] - 40)
        if outcome == 'stop':
            raise KeyboardInterrupt
        if outcome == 'error':
            raise RuntimeError('fixture: out of memory')
        if outcome == 'unknown':
            return {'face_details': None}
        face = {'index': 0, 'embedding': _vector(1), 'bbox': NEW_BOX, 'thumbnail': b'new'}
        if outcome == 'no_embedding':
            face['embedding'] = None
        return {'face_details': [] if outcome == 'no_face' else [face]}


class Library:
    """Photos with one automatic face each, all assigned to the named person Alice."""

    def __init__(self, tmp_path, count):
        self.db = str(tmp_path / 'library.db')
        init_database(self.db)
        self.paths = []
        with sqlite3.connect(self.db) as conn:
            self.alice = conn.execute("INSERT INTO persons(name, centroid, centroid_model) VALUES ('Alice', ?, ?)",
                                      (_vector(0), ARCFACE_MODEL)).lastrowid
            for index in range(count):
                path = str(tmp_path / f'{index}.png')
                Image.new('RGB', (40 + index, 40), 'navy').save(path)
                conn.execute('INSERT INTO photos(path, filename) VALUES (?, ?)', (path, f'{index}.png'))
                self.add_face(conn, path, OLD_BOX, self.alice)
                self.paths.append(path)
            conn.execute('UPDATE persons SET face_count=?, representative_face_id='
                         '(SELECT MIN(id) FROM faces), face_thumbnail=?', (count, b'old'))

    @staticmethod
    def add_face(conn, path, box, person_id, index=0):
        conn.execute(
            'INSERT INTO faces(photo_path, face_index, embedding, embedding_model, person_id, bbox_x1, bbox_y1,'
            ' bbox_x2, bbox_y2, face_thumbnail) VALUES (?,?,?,?,?,?,?,?,?,?)',
            (path, index, _vector(0), ARCFACE_MODEL, person_id, *box, b'old'))

    def extract(self, analyzer, batch_size=8):
        settings = {'extract_workers': 1, 'extract_batch_size': batch_size, 'auto_tuning': {'enabled': False}}
        config = SimpleNamespace(get_face_processing_settings=lambda: settings)
        extract_faces_from_existing(
            SimpleNamespace(db_path=self.db, face_analyzer=analyzer, config=config), force=True)

    def query(self, sql, *params):
        with sqlite3.connect(self.db) as conn:
            return conn.execute(sql, params).fetchall()

    def rows(self, index):
        return self.query('SELECT * FROM faces WHERE photo_path=? ORDER BY id', self.paths[index])

    def state(self, index):
        return self.query('SELECT CAST(face_thumbnail AS TEXT), person_id FROM faces WHERE photo_path=?',
                          self.paths[index])

    def alice_row(self):
        return self.query('SELECT face_count, representative_face_id, centroid FROM persons WHERE id=?',
                          self.alice)[0]


def test_a_stopped_run_leaves_each_photo_old_or_new_and_can_be_run_again(tmp_path):
    library = Library(tmp_path, 6)
    old, new = [('old', library.alice)], [('new', library.alice)]

    with pytest.raises(KeyboardInterrupt):
        library.extract(Analyzer({4: 'stop'}), batch_size=1)

    states = [library.state(index) for index in range(6)]
    assert states[:3] == [new] * 3
    assert states[4] == old
    # The photos before and after it may be finished but not yet written when it stops
    assert states[3] in (old, new) and states[5] in (old, new)
    count, _, centroid = library.alice_row()
    assert count == 6
    assert centroid != _vector(0)  # rebuilt over the faces the stopped run left

    library.extract(Analyzer(), batch_size=1)

    assert [library.state(index) for index in range(6)] == [new] * 6
    assert library.alice_row()[::2] == (6, _vector(1))


def _closing(caplog):
    return [record.getMessage() for record in caplog.records
            if record.name == 'facet.face_processor' and record.levelname == 'WARNING']


def _closing_for(path, reason):
    return ['1 photo(s) could not be read or analysed; their faces are unchanged:', f'  {path}: {reason}']


@pytest.mark.parametrize('failure,reason', [
    ('missing', 'the file could not be read or decoded'),
    ('error', 'fixture: out of memory'),
    ('unknown', 'its faces could not be analysed'),
    ('no_embedding', 'its faces could not be analysed'),
])
def test_a_failed_photo_keeps_its_faces_while_its_batch_neighbour_is_replaced(tmp_path, caplog, failure, reason):
    library = Library(tmp_path, 2)
    before = library.rows(0)
    if failure == 'missing':
        (tmp_path / '0.png').unlink()

    with caplog.at_level(logging.WARNING, logger='facet.face_processor'):
        library.extract(Analyzer({0: failure}))

    assert library.rows(0) == before
    assert library.state(1) == [('new', library.alice)]
    assert _closing(caplog) == _closing_for(library.paths[0], reason)


@pytest.mark.parametrize('damage,reason', [
    ('black_frame', 'it decodes to an all-black frame'),
    ('cut_raw', 'the file is smaller than when it was scanned'),
])
def test_a_photo_that_decodes_to_a_wrong_picture_keeps_its_faces(tmp_path, monkeypatch, caplog, damage, reason):
    library = Library(tmp_path, 1)
    path = library.paths[0]
    if damage == 'black_frame':
        Image.new('RGB', (40, 40)).save(path)
    else:
        path = str(tmp_path / 'cut.arw')
        (tmp_path / 'cut.arw').write_bytes(b'raw')
        with sqlite3.connect(library.db) as conn:
            conn.execute('UPDATE photos SET path=?, file_size=100000', (path,))
            conn.execute('UPDATE faces SET photo_path=?', (path,))
        library.paths[0] = path
        monkeypatch.setattr('faces.processor.load_image_from_path',  # stands in for the RAW decoder
                            lambda p: (object(), np.full((40, 40, 3), 128, np.uint8)))
    before = library.rows(0)

    with caplog.at_level(logging.WARNING, logger='facet.face_processor'):
        library.extract(Analyzer({0: 'no_face'}))

    assert library.rows(0) == before
    assert _closing(caplog)[-2:] == _closing_for(path, reason)


def test_a_database_error_leaves_every_photo_of_the_batch_old(tmp_path):
    library = Library(tmp_path, 2)
    before = [library.rows(0), library.rows(1)]
    with sqlite3.connect(library.db) as conn:
        conn.execute("CREATE TRIGGER refuse BEFORE INSERT ON faces WHEN NEW.photo_path LIKE '%1.png' "
                     "BEGIN SELECT RAISE(ABORT, 'fixture write failed'); END")

    with pytest.raises(sqlite3.IntegrityError, match='fixture write failed'):
        library.extract(Analyzer())

    assert [library.rows(0), library.rows(1)] == before


def test_a_photo_with_no_face_now_loses_the_old_one(tmp_path):
    library = Library(tmp_path, 1)

    library.extract(Analyzer({0: 'no_face'}))

    assert library.rows(0) == []
    assert library.alice_row() == (0, None, None)


def test_manual_faces_stay_and_the_named_assignment_moves_to_the_new_face(tmp_path):
    library = Library(tmp_path, 1)
    path = library.paths[0]
    with sqlite3.connect(library.db) as conn:
        bob = conn.execute("INSERT INTO persons(name) VALUES ('Bob')").lastrowid
        conn.execute(
            "INSERT INTO faces(photo_path, face_index, embedding, person_id, bbox_x1, bbox_y1, bbox_x2, bbox_y2,"
            " is_manual, manual_key, manual_source, manual_width, manual_height, embedding_model)"
            " VALUES (?,-1,X'',?,25,5,38,30,1,'mark',?,40,40,'manual')", (path, bob, source_identity(path)))
    manual = library.query('SELECT * FROM faces WHERE is_manual=1')

    class OverTheMarkToo(Analyzer):
        def analyze_faces(self, img_cv):
            details = super().analyze_faces(img_cv)['face_details']
            return {'face_details': details + [{**details[0], 'index': 1, 'bbox': [26, 6, 38, 30]}]}

    library.extract(OverTheMarkToo())

    assert library.query('SELECT * FROM faces WHERE is_manual=1') == manual
    assert library.query('SELECT person_id, bbox_x1 FROM faces WHERE is_manual=0') == [(library.alice, 1)]


def test_an_analyzer_without_its_models_changes_nothing(tmp_path):
    library = Library(tmp_path, 1)
    before = library.rows(0)

    with pytest.raises(RuntimeError, match='nothing was deleted'):
        library.extract(Analyzer(available=False))

    assert library.rows(0) == before


def test_a_forced_run_rebuilds_each_centroid_once_and_frees_the_write_lock_in_between(tmp_path, monkeypatch):
    library = Library(tmp_path, 3)
    with sqlite3.connect(library.db) as conn:
        carol = conn.execute("INSERT INTO persons(name) VALUES ('Carol')").lastrowid
        conn.execute('UPDATE faces SET person_id=? WHERE photo_path=?', (carol, library.paths[2]))
    real = person_centroids.recompute_person_centroid
    calls, locked = [], []

    def probe(conn, person_id, active=None):
        calls.append(person_id)
        other = sqlite3.connect(library.db, timeout=0)
        try:
            other.execute('BEGIN IMMEDIATE')
            other.rollback()
        except sqlite3.OperationalError:
            locked.append(person_id)
        finally:
            other.close()
        real(conn, person_id, active)

    monkeypatch.setattr(person_carry_over, 'recompute_person_centroid', probe)
    monkeypatch.setattr(person_centroids, 'recompute_person_centroid', probe)

    library.extract(Analyzer(), batch_size=1)

    assert calls == [library.alice, carol]
    assert locked == []


@pytest.mark.parametrize('stop', [KeyboardInterrupt, sqlite3.IntegrityError, None])
def test_a_failing_centroid_rebuild_never_hides_what_stopped_the_run(tmp_path, monkeypatch, stop):
    library = Library(tmp_path, 3)  # the third is only read once an earlier one is committed
    if stop is sqlite3.IntegrityError:
        with sqlite3.connect(library.db) as conn:
            conn.execute("CREATE TRIGGER refuse BEFORE INSERT ON faces WHEN NEW.photo_path LIKE '%2.png' "
                         "BEGIN SELECT RAISE(ABORT, 'fixture write failed'); END")

    calls = []

    def fail(conn, person_id, active=None):
        calls.append(person_id)
        raise sqlite3.OperationalError('fixture: rebuild failed')

    monkeypatch.setattr(person_centroids, 'recompute_person_centroid', fail)

    with pytest.raises(stop or sqlite3.OperationalError):
        library.extract(Analyzer({2: 'stop'} if stop is KeyboardInterrupt else None), batch_size=1)

    assert calls == [library.alice]


def test_a_trashed_photo_is_left_out_and_keeps_its_faces(tmp_path, caplog):
    library = Library(tmp_path, 2)
    before = library.rows(0)
    (tmp_path / '0.png').unlink()
    with sqlite3.connect(library.db) as conn:
        conn.execute("INSERT INTO photo_file_state(photo_path, state) VALUES (?, 'trashed')", (library.paths[0],))

    with caplog.at_level(logging.WARNING, logger='facet.face_processor'):
        library.extract(Analyzer())

    assert library.rows(0) == before
    assert library.state(1) == [('new', library.alice)]
    assert _closing(caplog) == []


def test_the_file_size_is_read_for_raw_files_only(tmp_path, monkeypatch):
    library = Library(tmp_path, 1)
    raw = str(tmp_path / 'shot.arw')
    (tmp_path / 'shot.arw').write_bytes(b'raw')
    with sqlite3.connect(library.db) as conn:
        conn.execute("INSERT INTO photos(path, filename, file_size) VALUES (?, 'shot.arw', 3)", (raw,))
    statements = []
    real = clusterer.get_connection

    @contextmanager
    def traced(*args, **kwargs):
        with real(*args, **kwargs) as conn:
            conn.set_trace_callback(statements.append)
            yield conn

    monkeypatch.setattr(clusterer, 'get_connection', traced)

    library.extract(Analyzer())

    listing = [sql for sql in statements if sql.startswith('SELECT path FROM photos')]
    # SQLite before 3.36 writes 'SCAN TABLE photos'.
    plan = [re.sub(r'^(SCAN|SEARCH) TABLE ', r'\1 ', row[3])
            for row in library.query('EXPLAIN QUERY PLAN ' + listing[0])]
    assert any(step.startswith('SCAN photos USING COVERING INDEX') for step in plan), plan
    sizes = [sql for sql in statements if 'file_size' in sql]
    assert len(sizes) == 1
    assert raw in sizes[0] and library.paths[0] not in sizes[0]


def _reattached(caplog):
    return [record.getMessage() for record in caplog.records if record.getMessage().startswith('Re-attached')]


def _reattached_line(kept, lost):
    return (f'Re-attached {kept} face(s) to named persons; {lost} previously named face(s) '
            'found no matching detection (re-run clustering to place them).')


@pytest.mark.parametrize('stopped,kept', [(False, 2), (True, 1)])
def test_a_forced_run_says_how_many_named_faces_it_kept_and_lost(tmp_path, caplog, stopped, kept):
    library = Library(tmp_path, 4)  # the fourth is only read once the first two are committed
    outcomes = {1: 'no_face', 2: 'error', 3: 'stop' if stopped else None}

    with caplog.at_level(logging.INFO, logger='facet.face_processor'):
        with pytest.raises(KeyboardInterrupt) if stopped else nullcontext():
            library.extract(Analyzer(outcomes), batch_size=1)

    assert _reattached(caplog) == [_reattached_line(kept, 1)]


def test_a_held_box_of_a_face_the_run_carried_over_is_not_reported_again(tmp_path, caplog):
    library = Library(tmp_path, 1)
    with sqlite3.connect(library.db) as conn:
        conn.execute('INSERT INTO face_reextract_snapshot(photo_path, bbox_x1, bbox_y1, bbox_x2, bbox_y2, person_id)'
                     ' VALUES (?,?,?,?,?,?)', (library.paths[0], *OLD_BOX, library.alice))

    with caplog.at_level(logging.INFO, logger='facet.face_processor'):
        library.extract(Analyzer())

    assert _reattached(caplog) == [_reattached_line(1, 0)]
    assert library.query('SELECT * FROM face_reextract_snapshot') == []
