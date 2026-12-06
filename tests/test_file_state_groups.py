"""A photo whose file is gone stays out of grouping feeds and never strands its set.

Sets (burst, duplicate, bracket) are shown through one lead frame by default, so a
lead that Facet trashed or marked gone has to hand over to a surviving frame, and a
later grouping pass must not elect the gone frame again.
"""
import sqlite3
from contextlib import closing

import numpy as np
import pytest

from api.db_helpers import HIDE_BRACKETS_SQL, HIDE_BURSTS_SQL, HIDE_DUPLICATES_SQL
from api.lookalike_pairs import compute_lookalike_pairs
from api.routers.scenes import compute_scenes
from api.similarity_groups import compute_similarity_groups
from db import file_state
from db.file_state import FileState, on_disk_sql
from db.schema import init_database

_VECTOR = np.array([1.0, 0.2, 0.3], dtype=np.float32).tobytes()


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


def test_grouping_feeds_leave_out_gone_photos(conn):
    for index, path in enumerate(('/lib/a.jpg', '/lib/b.jpg', '/lib/c.jpg')):
        _photo(conn, path, clip_embedding=_VECTOR, aggregate=5 + index,
               date_taken=f'2026:01:01 12:0{index}:00')
    conn.commit()
    _gone(conn, '/lib/c.jpg')

    [group] = compute_similarity_groups(conn, threshold=0.85, use_cache=False)
    assert sorted(group['paths']) == ['/lib/a.jpg', '/lib/b.jpg']
    assert group['count'] == 2 and group['best_path'] == '/lib/b.jpg'

    pairs = compute_lookalike_pairs(conn, None)
    assert '/lib/c.jpg' not in repr(pairs)

    scenes = compute_scenes(conn, use_cache=False)
    assert sum(scene['count'] for scene in scenes) == 2
    assert '/lib/c.jpg' not in repr(scenes)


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


def test_a_grouping_pass_that_elects_a_gone_frame_is_corrected_afterwards(conn, tmp_path):
    for path, lead in (('/lib/a.jpg', 1), ('/lib/b.jpg', 0)):
        _photo(conn, path, burst_group_id=3, is_burst_lead=lead, phash='0', aggregate=5)
    conn.commit()
    _gone(conn, '/lib/a.jpg')  # the pass left the gone frame as lead

    file_state.reassign_gone_leads(conn.execute('PRAGMA database_list').fetchone()['file'])

    with closing(sqlite3.connect(conn.execute('PRAGMA database_list').fetchone()['file'])) as check:
        assert _default_view(check, HIDE_BURSTS_SQL) == {'/lib/b.jpg'}
