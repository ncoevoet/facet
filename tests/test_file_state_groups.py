"""A photo whose file is gone stays out of grouping feeds and never strands its set.

Sets (burst, duplicate, bracket) are shown through one lead frame by default, so a
lead that Facet trashed or marked gone has to hand over to a surviving frame, and a
later grouping pass must not elect the gone frame again.
"""
import re
import sqlite3
from contextlib import closing

import numpy as np
import pytest

from api.db_helpers import HIDE_BRACKETS_SQL, HIDE_BURSTS_SQL, HIDE_DUPLICATES_SQL, HIDE_PANORAMAS_SQL
from api.lookalike_pairs import compute_lookalike_pairs
from api.routers.scenes import compute_scenes
from api.similarity_groups import compute_similarity_groups
from config_resolve import defaults_path
from db import file_state
from db.file_state import FileState, on_disk_sql
from db.schema import init_database

_VECTOR = np.array([1.0, 0.2, 0.3], dtype=np.float32).tobytes()
_OTHER_VECTOR = np.array([0.2, 1.0, 0.3], dtype=np.float32).tobytes()
_PHASH = 'ffff0000ffff0000'


@pytest.fixture
def conn(tmp_path):
    path = str(tmp_path / 'groups.db')
    init_database(path)
    with closing(sqlite3.connect(path)) as connection:
        connection.row_factory = sqlite3.Row
        yield connection


def _photo(conn, path, **columns):
    columns = {'filename': path.rsplit('/', 1)[1], 'date_taken': '2026:01:01 12:00:00', **columns}
    conn.execute(f"INSERT INTO photos (path, {', '.join(columns)}) VALUES (?, {', '.join('?' * len(columns))})",
                 (path, *columns.values()))


def _gone(conn, *paths):
    file_state.record(conn, [(path, FileState.TRASHED, None) for path in paths])
    conn.commit()


def _default_view(conn, *hide):
    where = ' AND '.join((*hide, on_disk_sql()))
    return {path for (path,) in conn.execute(f'SELECT path FROM photos WHERE {where}')}


def _db_path(conn):
    return conn.execute('PRAGMA database_list').fetchone()['file']


@pytest.fixture
def quiet_plugins(monkeypatch):
    import plugins
    monkeypatch.setattr(plugins, 'get_plugin_manager', lambda: None)


def test_grouping_feeds_leave_out_gone_photos(conn):
    for index, path in enumerate(('/lib/a.jpg', '/lib/b.jpg', '/lib/c.jpg')):
        _photo(conn, path, clip_embedding=_VECTOR, aggregate=5 + index,
               date_taken=f'2026:01:01 12:0{index}:00')
    conn.commit()
    _gone(conn, '/lib/c.jpg')

    [group] = compute_similarity_groups(conn, threshold=0.85, use_cache=False)
    assert sorted(group['paths']) == ['/lib/a.jpg', '/lib/b.jpg']
    assert group['count'] == 2 and group['best_path'] == '/lib/b.jpg'

    scenes = compute_scenes(conn, use_cache=False)
    assert sum(scene['count'] for scene in scenes) == 2
    assert '/lib/c.jpg' not in repr(scenes)


def test_a_burst_frame_whose_only_on_disk_mate_is_rejected_is_a_similar_candidate(conn):
    """A gone mate holds no frame in its burst: the burst feed leaves it out, so must Similar."""
    _photo(conn, '/lib/lead.jpg', burst_group_id=7, is_burst_lead=1, is_rejected=1, clip_embedding=_VECTOR, aggregate=5)
    _photo(conn, '/lib/a.jpg', burst_group_id=7, is_burst_lead=0, clip_embedding=_VECTOR, aggregate=6)
    _photo(conn, '/lib/moved.jpg', burst_group_id=7, is_burst_lead=0, clip_embedding=_VECTOR, aggregate=4)
    _photo(conn, '/lib/elsewhere.jpg', clip_embedding=_VECTOR, aggregate=7)
    conn.commit()
    _gone(conn, '/lib/moved.jpg')

    groups = compute_similarity_groups(conn, threshold=0.85, use_cache=False, exclude_rejected=True)
    assert any('/lib/a.jpg' in group['paths'] for group in groups)


def test_lookalike_pairs_leave_out_a_gone_photo(conn):
    """``c`` pairs with ``d`` while it is on disk, so its absence afterwards is the gone filter."""
    for index, (path, vector) in enumerate((('/lib/a.jpg', _VECTOR), ('/lib/b.jpg', _VECTOR),
                                            ('/lib/c.jpg', _OTHER_VECTOR), ('/lib/d.jpg', _OTHER_VECTOR))):
        _photo(conn, path, clip_embedding=vector, aggregate=5, date_taken=f'2026:01:01 12:0{index}:00')
    conn.commit()
    assert sorted(sorted(pair['paths']) for pair in compute_lookalike_pairs(conn, None)) == [
        ['/lib/a.jpg', '/lib/b.jpg'], ['/lib/c.jpg', '/lib/d.jpg']]

    _gone(conn, '/lib/c.jpg')

    assert [sorted(pair['paths']) for pair in compute_lookalike_pairs(conn, None)] == [['/lib/a.jpg', '/lib/b.jpg']]


def test_a_gone_duplicate_lead_hands_over_to_a_surviving_copy(conn):
    for path, lead in (('/lib/a.jpg', 1), ('/lib/b.jpg', 0), ('/lib/c.jpg', 0)):
        _photo(conn, path, duplicate_group_id=7, is_duplicate_lead=lead, aggregate=5)
    conn.commit()
    _gone(conn, '/lib/a.jpg')
    file_state.reassign_removed_leads(conn, ['/lib/a.jpg'])

    assert len(_default_view(conn, HIDE_DUPLICATES_SQL)) == 1


def test_a_gone_bracket_base_leaves_the_nearest_exposure_visible(conn):
    for path, offset in (('/lib/dark.jpg', -2), ('/lib/base.jpg', 0), ('/lib/bright.jpg', 1)):
        _photo(conn, path, sequence_kind='bracket', sequence_group_id=1, sequence_ev_offset=offset)
    conn.commit()
    _gone(conn, '/lib/base.jpg')
    file_state.reassign_removed_leads(conn, ['/lib/base.jpg'])

    assert _default_view(conn, HIDE_BRACKETS_SQL) == {'/lib/bright.jpg'}


def test_a_gone_bracket_base_that_led_its_burst_hands_both_roles_to_one_frame(conn):
    """The default gallery ANDs the burst and bracket hides, so one survivor must pass both.

    The bracket keeps the exposure nearest the base (``a_under``), while a score-ranked
    burst re-pick would elect the better-scored ``b_over``: two frames, each hidden by
    the other clause, and the set vanished.
    """
    for path, offset, aggregate in (('/lib/base.jpg', 0, 6), ('/lib/a_under.jpg', -1, 5),
                                    ('/lib/b_over.jpg', 1, 7)):
        _photo(conn, path, sequence_kind='bracket', sequence_group_id=1, sequence_ev_offset=offset,
               burst_group_id=4, is_burst_lead=int(offset == 0), phash='0', aggregate=aggregate)
    conn.commit()
    _gone(conn, '/lib/base.jpg')
    file_state.reassign_removed_leads(conn, ['/lib/base.jpg'])

    assert _default_view(conn, HIDE_BURSTS_SQL, HIDE_BRACKETS_SQL) == {'/lib/a_under.jpg'}
    assert [r[0] for r in conn.execute('SELECT path FROM photos WHERE is_burst_lead = 1')] == ['/lib/a_under.jpg']


def test_a_gone_bracket_base_that_led_its_duplicate_group_hands_both_roles_to_one_frame(conn):
    """The default gallery ANDs the duplicate and bracket hides too, so the 0-EV survivor
    must also take the duplicate lead rather than the better-scored ``b_over``."""
    for path, offset, aggregate in (('/lib/base.jpg', 0, 6), ('/lib/a_under.jpg', -1, 5),
                                    ('/lib/b_over.jpg', 1, 7)):
        _photo(conn, path, sequence_kind='bracket', sequence_group_id=1, sequence_ev_offset=offset,
               duplicate_group_id=9, is_duplicate_lead=int(offset == 0), aggregate=aggregate)
    conn.commit()
    _gone(conn, '/lib/base.jpg')
    file_state.reassign_removed_leads(conn, ['/lib/base.jpg'])

    assert _default_view(conn, HIDE_DUPLICATES_SQL, HIDE_BRACKETS_SQL) == {'/lib/a_under.jpg'}
    assert [r[0] for r in conn.execute('SELECT path FROM photos WHERE is_duplicate_lead = 1')] == [
        '/lib/a_under.jpg']


def test_a_grouping_pass_that_elects_a_gone_frame_is_corrected_afterwards(conn, tmp_path):
    for path, lead in (('/lib/a.jpg', 1), ('/lib/b.jpg', 0)):
        _photo(conn, path, burst_group_id=3, is_burst_lead=lead, phash='0', aggregate=5)
    conn.commit()
    _gone(conn, '/lib/a.jpg')  # the pass left the gone frame as lead

    file_state.reassign_gone_leads(conn.execute('PRAGMA database_list').fetchone()['file'])

    with closing(sqlite3.connect(conn.execute('PRAGMA database_list').fetchone()['file'])) as check:
        assert _default_view(check, HIDE_BURSTS_SQL) == {'/lib/b.jpg'}


def test_gone_lead_paths_walks_the_side_table_not_every_photo(conn, tmp_path):
    """``ANALYZE photos`` leaves the side table without statistics; a plain JOIN was then planned from photos."""
    for index in range(200):
        _photo(conn, f'/lib/{index}.jpg', is_burst_lead=index % 2)
    conn.commit()
    _gone(conn, '/lib/1.jpg', '/lib/2.jpg')
    conn.execute('ANALYZE photos')
    init_database(str(tmp_path / 'src.db'))
    conn.execute('ATTACH DATABASE ? AS src', (str(tmp_path / 'src.db'),))
    statements = []
    conn.set_trace_callback(statements.append)

    assert file_state.gone_lead_paths(conn, 'main') == ['/lib/1.jpg']

    conn.set_trace_callback(None)
    # SQLite before 3.36 names the table too: 'SCAN TABLE photo_file_state AS fs' (3.31.1, measured).
    plan = [re.sub(r'^(SCAN|SEARCH) TABLE \S+ AS ', r'\1 ', row[3])
            for row in conn.execute(f'EXPLAIN QUERY PLAN {statements[-1]}')]
    assert plan[0].startswith('SCAN fs') and plan[1].startswith('SEARCH p '), plan


# Each grouping pass reads every row, gone ones included, so it elects the gone
# frame again; the pass itself must end by handing the lead to a survivor.

def test_the_burst_pass_hands_a_re_elected_gone_lead_over(conn, quiet_plugins):
    from processing.scorer import process_bursts

    for second, (path, aggregate) in enumerate((('/lib/a.jpg', 9), ('/lib/b.jpg', 5))):
        _photo(conn, path, phash=_PHASH, aggregate=aggregate, date_taken=f'2026:01:01 12:00:0{second}')
    conn.commit()
    _gone(conn, '/lib/a.jpg')

    process_bursts(_db_path(conn), config_path=defaults_path())

    assert _default_view(conn, HIDE_BURSTS_SQL) == {'/lib/b.jpg'}


def test_the_duplicate_pass_hands_a_re_elected_gone_lead_over(conn):
    from utils.duplicate import detect_duplicates

    for path, aggregate in (('/lib/a.jpg', 9), ('/lib/b.jpg', 5)):
        _photo(conn, path, phash=_PHASH, aggregate=aggregate)
    conn.commit()
    _gone(conn, '/lib/a.jpg')

    detect_duplicates(_db_path(conn), defaults_path())

    assert _default_view(conn, HIDE_DUPLICATES_SQL) == {'/lib/b.jpg'}


def test_the_bracket_pass_hands_a_re_elected_gone_base_over(conn):
    """A 1-stop bracket in one burst; the pass re-centres both the offsets and the burst lead on ``b1``."""
    from utils.sequence import detect_sequences

    for second, (shutter, aggregate) in enumerate((('0.005', 5.0), ('0.01', 6.0), ('0.02', 9.0))):
        _photo(conn, f'/lib/b{second}.jpg', date_taken=f'2025:04:15 19:59:0{5 + second}', camera_model='Canon EOS R6',
               f_stop=4.0, shutter_speed=shutter, iso=100, phash=_PHASH, aggregate=aggregate, burst_group_id=1,
               is_burst_lead=int(second == 2))
    conn.commit()
    _gone(conn, '/lib/b1.jpg')

    assert detect_sequences(_db_path(conn), defaults_path())['sets'] == 1

    assert _default_view(conn, HIDE_BURSTS_SQL, HIDE_BRACKETS_SQL) == {'/lib/b0.jpg'}


def test_the_panorama_pass_hands_a_re_elected_gone_lead_over(tmp_path, monkeypatch):
    from tests.test_panorama_detection import _seed_sweep
    from utils.panorama import detect_panoramas

    monkeypatch.setattr('config.ScoringConfig.get_panorama_detection_settings', lambda self: {'workers': 1})
    db = str(tmp_path / 'sweep.db')
    _seed_sweep(db)
    detect_panoramas(db, defaults_path())
    with closing(sqlite3.connect(db)) as check:
        [(lead,)] = check.execute('SELECT path FROM photos WHERE is_sequence_lead = 1').fetchall()
        _gone(check, lead)

    assert detect_panoramas(db, defaults_path())['sets'] == 1

    with closing(sqlite3.connect(db)) as check:
        visible = _default_view(check, HIDE_PANORAMAS_SQL)
    assert len(visible) == 1 and lead not in visible
