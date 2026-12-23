"""The bracket and the panorama pass write only the labels that differ, and leave what a blanket rewrite left.

Private ``init_database`` databases: both passes touch the whole library.
"""
import random
import sqlite3
from contextlib import closing

import pytest

from db.schema import init_database
from db.sequence_overrides import clear_sequence_overrides, set_sequence_overrides
from facet import detect_all_sequences
from tests._write_log import log_writes, take_writes
from tests.test_panorama_detection import TestIncrementalRunnerVsBracketPass as SettledHdr
from tests.test_panorama_detection import _sequence_labels as labelled_rows
from tests.test_panorama_detection import pass_overrides  # noqa: F401 (fixture)
from tests.test_sequence_detection import _bracket_rows, _seed
from utils.panorama import HDR_PANORAMA, KINDS, PANORAMA, _apply_labels
from utils.sequence import BRACKET, detect_sequences, write_labels

LABELS = 'sequence_group_id, sequence_kind, sequence_ev_offset, is_sequence_lead'
CLEAR = 'sequence_group_id = NULL, sequence_kind = NULL, sequence_ev_offset = NULL'
PATHS = [f'/lib/{n:02d}.jpg' for n in range(40)]


@pytest.fixture
def library(tmp_path):
    """Rows in every state either pass, an older release or a stop may have left."""
    rng = random.Random(3)
    db_path = str(tmp_path / 'library.db')
    init_database(db_path)
    with closing(sqlite3.connect(db_path)) as conn:
        for path in PATHS:
            kind = rng.choice([None, BRACKET, BRACKET, PANORAMA, HDR_PANORAMA])
            offset = rng.choice([None, -2.0, 0.0, 2.0]) if kind in (None, BRACKET) else None
            conn.execute(f'INSERT INTO photos (path, filename, {LABELS}) VALUES (?, ?, ?, ?, ?, ?)',
                         (path, path[-6:], rng.choice([None, 1, 2, 3]) if kind else None, kind, offset,
                          0 if kind == BRACKET else rng.choice([None, 0, 0, 1])))  # no pass marks a bracket lead
        conn.commit()
        log_writes(conn)
        yield conn


def _rows(conn):
    return {row[0]: row[1:] for row in conn.execute(f'SELECT path, {LABELS} FROM photos')}


def _blanket_brackets(conn, runs):
    conn.execute(f'UPDATE photos SET {CLEAR} WHERE sequence_kind = ?', (BRACKET,))
    for group_id, run in enumerate(runs, start=1):
        conn.executemany('UPDATE photos SET sequence_group_id = ?, sequence_kind = ?, sequence_ev_offset = ?, '
                         'is_sequence_lead = 0 WHERE path = ?', [(group_id, BRACKET, off, p) for p, off in run.items()])


def _blanket_panoramas(conn, found):
    conn.execute(f'UPDATE photos SET {CLEAR}, is_sequence_lead = 0 WHERE sequence_kind IN (?, ?)', KINDS)
    for group_id, segment in enumerate(found, start=1):
        paths = segment['paths']
        conn.executemany('UPDATE photos SET sequence_group_id = ?, sequence_kind = ?, sequence_ev_offset = NULL, '
                         'is_sequence_lead = 0 WHERE path = ?', [(group_id, segment['kind'], p) for p in paths])
        conn.execute('UPDATE photos SET is_sequence_lead = 1 WHERE path = ?', (paths[len(paths) // 2],))


def _write_brackets(conn, runs):
    write_labels(conn, (BRACKET,), {path: (group_id, BRACKET, offset, 0) for group_id, run in enumerate(runs, start=1)
                                    for path, offset in run.items()})


def _sets(rng, kind):
    """Three sets over a fresh shuffle, plus a path the library no longer has."""
    paths = rng.sample(PATHS, 21) + ['/gone.jpg']
    chunks = [paths[:5], paths[5:12], paths[12:]]
    if kind == BRACKET:
        return [{p: float(k % 5 - 2) for k, p in enumerate(chunk)} for chunk in chunks]
    return [{'paths': chunk, 'kind': rng.choice(KINDS)} for chunk in chunks]


@pytest.mark.parametrize('seed', range(8))
@pytest.mark.parametrize('kind, blanket, diff', [(BRACKET, _blanket_brackets, _write_brackets),
                                                 (PANORAMA, _blanket_panoramas, _apply_labels)])
def test_the_labels_are_those_of_a_blanket_rewrite(library, kind, blanket, diff, seed):
    sets = _sets(random.Random(seed), kind)
    before = _rows(library)
    blanket(library, sets)
    wanted = _rows(library)
    library.rollback()
    assert _rows(library) == before

    diff(library, sets)
    library.commit()

    assert _rows(library) == wanted
    assert sorted(take_writes(library)) == sorted(path for path in PATHS if wanted[path] != before[path])
    diff(library, sets)
    library.commit()
    assert take_writes(library) == []


def test_a_row_that_leaves_a_bracket_loses_a_lead_mark_too(library):
    """The blanket rewrite left the mark; no pass gives a bracket frame one."""
    library.execute('UPDATE photos SET sequence_group_id = 1, sequence_kind = ?, sequence_ev_offset = 2.0, '
                    'is_sequence_lead = 1 WHERE path IN (?, ?)', (BRACKET, *PATHS[:2]))
    _write_brackets(library, [{PATHS[1]: 0.0}])
    rows = _rows(library)
    assert rows[PATHS[0]] == (None, None, None, 0)
    assert rows[PATHS[1]] == (1, BRACKET, 0.0, 0)


def test_a_second_bracket_pass_writes_nothing(tmp_path):
    db = tmp_path / 'brackets.db'
    _seed(db, _bracket_rows())
    detect_sequences(str(db))
    with closing(sqlite3.connect(db)) as conn:
        log_writes(conn)
        detect_sequences(str(db))
        assert take_writes(conn) == []

        conn.execute("UPDATE photos SET sequence_ev_offset = NULL WHERE path = '/b2.jpg'")
        take_writes(conn)
        detect_sequences(str(db))
        assert take_writes(conn) == ['/b2.jpg']


@pytest.fixture
def hdr_library(tmp_path, pass_overrides):  # noqa: F811 (fixture)
    """A settled library with one HDR panorama, whose frames are brackets as well, and one plain bracket."""
    db, seeding = tmp_path / 'hdr.db', SettledHdr()
    paths = seeding._seed_hdr_panorama(db)
    seeding._mark_settled_hdr_panorama(db, paths)
    with closing(sqlite3.connect(db)) as conn:
        conn.executemany(
            'INSERT INTO photos (path, filename, date_taken, camera_model, f_stop, shutter_speed, iso, phash) '
            "VALUES (?, ?, ?, 'Canon EOS R6', 4.0, ?, 100, 'ff00ff00ff00ff00')",
            [row[:3] + (row[5],) for row in _bracket_rows()])
        conn.commit()
        _both_passes(db)
        log_writes(conn)
        yield db, conn, paths


def _both_passes(db, **kwargs):
    detect_all_sequences(str(db), None, incremental=True, **{'contain_failure': False, **kwargs})


def test_a_settled_library_rewrites_only_the_frames_both_passes_claim(hdr_library):
    db, conn, hdr = hdr_library
    before = labelled_rows(db)
    _both_passes(db)
    assert labelled_rows(db) == before
    # The bracket pass takes the HDR frames back, then the panorama pass supersedes it again.
    assert sorted(take_writes(conn)) == sorted(hdr * 2)


def test_a_stop_between_the_passes_leaves_whole_sets_and_the_next_run_repairs_them(hdr_library, monkeypatch):
    import utils.panorama as module

    db, conn, hdr = hdr_library
    settled = labelled_rows(db)

    def stopped(*args, **kwargs):
        raise RuntimeError('stopped between the passes')

    with monkeypatch.context() as patched:
        patched.setattr(module, 'detect_panoramas', stopped)
        _both_passes(db, contain_failure=True)
    rows = _rows(conn)
    # Every HDR frame carries a whole bracket label: its set, its offset and no lead mark.
    assert {rows[path][1] for path in hdr} == {BRACKET}
    assert all(rows[path][2] is not None and rows[path][3] == 0 for path in hdr)
    assert sorted(rows[path][2] for path in hdr) == [-2.0] * 3 + [0.0] * 3 + [2.0] * 3
    assert sorted(take_writes(conn)) == sorted(hdr)

    _both_passes(db)
    assert labelled_rows(db) == settled


def test_a_correction_writes_its_own_set_and_clearing_it_brings_the_old_one_back(hdr_library):
    db, conn, hdr = hdr_library
    settled = labelled_rows(db)
    set_sequence_overrides(conn, hdr, None)
    conn.commit()
    _both_passes(db)
    assert {row[1] for path, row in _rows(conn).items() if path in hdr} == {BRACKET}
    assert conn.execute('SELECT COUNT(*) FROM photo_sequence_overrides WHERE applied_at IS NULL').fetchone() == (0,)
    take_writes(conn)

    _both_passes(db)
    assert take_writes(conn) == [], 'the frames now belong to one pass only'

    clear_sequence_overrides(conn, hdr)
    conn.commit()
    _both_passes(db)
    assert labelled_rows(db) == settled
