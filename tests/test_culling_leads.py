"""Which photo the default gallery shows for a burst or a group of duplicates after Culling, undo and the next passes."""
import json
import os
import sqlite3
import sys
from contextlib import closing

import pytest
from fastapi import Response

from api import config as api_config
from api.auth import CurrentUser
from api.db_helpers import HIDE_BURSTS_SQL, HIDE_DUPLICATES_SQL, PathScope, follow_decisions
from api.routers import burst_culling, organization_history, scenes
from config_resolve import defaults_path
from db import connection, file_state, logical_assets, logical_review
from tests._write_log import log_writes, take_writes

PREFIX = '/cull-leads/'
ALICE, BOB = 'alice', 'bob'


@pytest.fixture
def library(seed_photos_prefix, monkeypatch):
    """Seeds the photos of one burst by name, which are copies of one another with ``duplicates``."""
    import plugins
    monkeypatch.setattr(plugins, 'get_plugin_manager', lambda: None)

    def seed(photos, duplicates=False):
        seed_photos_prefix(PREFIX, [{
            'path': _path(name), 'filename': name, 'date_taken': f'2026:01:01 12:00:0{index}',
            'phash': f'{0 if duplicates else (0, 0xff, 0xff00)[index % 3]:016x}', 'image_width': 6000, 'image_height': 4000,
            'burst_group_id': 990, **({'duplicate_group_id': 990} if duplicates else {}), **columns}
            for index, (name, columns) in enumerate(photos.items())])
    yield seed
    with closing(_connect()) as conn, conn:
        for table in ('organization_history', 'user_preferences', 'logical_assets'):
            conn.execute(f'DELETE FROM {table}')


@pytest.fixture
def switch_accounts(monkeypatch, tmp_path):
    """Switches the user accounts of the viewer on or off, or to these ``names``. Returns the path of its config."""
    config = tmp_path / 'scoring_config.json'
    monkeypatch.setattr(connection, '_CONFIG_PATH', str(config))

    def switch(on, names=(ALICE, BOB)):
        users = {name: {'password_hash': 'x', 'display_name': name, 'role': 'admin', 'directories': [PREFIX]}
                 for name in names} if on else {}
        monkeypatch.setitem(api_config._FULL_CONFIG, 'users', users)
        config.write_text(json.dumps({'users': users}))
        return str(config)
    return switch


@pytest.fixture
def alice_and_bob(switch_accounts):
    switch_accounts(True)


def _connect():
    conn = sqlite3.connect(os.environ['DB_PATH'])
    conn.row_factory = sqlite3.Row
    return conn


def _path(name):
    return f"{PREFIX}{name}.{'CR2' if name == 'r' else 'jpg'}"


def _paths(names):
    return [_path(name) for name in names]


def _user(name):
    return CurrentUser(user_id=name, role='admin', edition_authenticated=True)


def _burst(keep, reject='', user=None):
    paths = _paths(keep + reject)
    with closing(_connect()) as conn:
        [number] = conn.execute('SELECT burst_group_id FROM photos WHERE path = ?', paths[:1]).fetchone()
    burst_culling.select_burst_photos(
        burst_culling.BurstSelectionBody(burst_id=number, keep_paths=_paths(keep), paths=paths), _user(user))


def _similar(keep, reject, user=None):
    burst_culling.select_similar_photos(
        burst_culling.SimilarSelectionBody(paths=_paths(keep + reject), keep_paths=_paths(keep)), _user(user))


def _scene(keep, reject, user=None):
    scenes.apply_scene_cull(scenes.SceneConfirmBody(paths=_paths(keep + reject), keep_paths=_paths(keep)), _user(user))


def _bracket(keep, reject, user=None):
    burst_culling.confirm_culling_group(burst_culling.CullingConfirmBody(
        group_id=990, type='bracket', paths=_paths(keep + reject), keep_paths=_paths(keep)), _user(user))


def _undo(user=None):
    organization_history.undo_newest(Response(), _user(user))


def _redo(user=None):
    organization_history.redo_newest(Response(), _user(user))


def _join(names, source):
    """Joins the files to one photo that takes the review of ``source``."""
    with closing(_connect()) as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        key = logical_assets.create(conn, _paths(names), _path(source), visibility_sql='1=1')
        logical_review.seed(conn, key, _path(source), 1, visibility_sql='1=1')


def _run_passes():
    from processing.scorer import process_bursts
    from utils.duplicate import detect_duplicates

    process_bursts(os.environ['DB_PATH'], defaults_path())
    detect_duplicates(os.environ['DB_PATH'], defaults_path())


def _shown(user=None):
    """The names the gallery shows ``user`` with Best of Burst and Hide duplicates on and rejected photos hidden."""
    rejected = ("path IN (SELECT photo_path FROM user_preferences WHERE user_id = ? AND is_rejected = 1)", (user,)) \
        if user else ('COALESCE(is_rejected, 0)', ())
    with closing(_connect()) as conn:
        return ''.join(row['filename'] for row in conn.execute(
            f"SELECT filename FROM photos WHERE path LIKE '{PREFIX}%' AND {HIDE_BURSTS_SQL} AND {HIDE_DUPLICATES_SQL} "
            f"AND NOT {rejected[0]} ORDER BY path", rejected[1]))


_THREE = {'a': dict(aggregate=7, is_burst_lead=1), 'b': dict(aggregate=6), 'c': dict(aggregate=5)}
_COPIES = {'a': dict(aggregate=7, is_burst_lead=1, is_duplicate_lead=1), 'b': dict(aggregate=6)}
_WITH_RAW = {'a': _THREE['a'], 'b': dict(aggregate=6), 'r': dict(aggregate=5)}


def test_undoing_a_burst_gives_the_burst_back_to_its_best_photo(library):
    library(_THREE)
    _burst('bc', 'a')
    assert _shown() == 'bc'
    _undo()
    assert _shown() == 'a'
    _run_passes()
    assert _shown() == 'a'
    _redo()
    assert _shown() == 'bc'
    _run_passes()
    assert _shown() == 'bc'


def test_a_burst_confirm_that_keeps_nothing_shows_the_photo_left_undecided(library):
    library(_THREE)
    _burst('', 'ab')
    assert _shown() == 'c'
    _undo()
    assert _shown() == 'a'


def test_photos_kept_in_another_culling_view_do_not_open_up_their_burst(library):
    library(_THREE)
    _scene('ab', 'c')
    assert _shown() == 'a'
    _run_passes()
    assert _shown() == 'a'


@pytest.mark.parametrize('user', [None, ALICE], ids=['one user', 'accounts'])
def test_another_photo_shows_at_once_for_a_rejected_one(library, request, user):
    if user:
        request.getfixturevalue('alice_and_bob')
    library(_THREE)
    _scene('', 'a', user)
    assert _shown(user) == 'b'
    _scene('', 'bc', user)
    assert _shown(user) == ''
    _undo(user)
    _undo(user)
    assert _shown(user) == 'a'


def test_a_photo_the_account_cannot_see_does_not_take_over(library, seed_photos_prefix, alice_and_bob):
    library(_THREE)
    seed_photos_prefix('/elsewhere/', [{
        'path': '/elsewhere/d.jpg', 'filename': 'd', 'phash': '0' * 16, 'aggregate': 9, 'burst_group_id': 990}])
    _scene('', 'a', ALICE)
    assert _shown(ALICE) == 'b'


def test_a_burst_the_account_cannot_see_is_left_alone(seed_photos_prefix, alice_and_bob):
    seed_photos_prefix('/elsewhere/', [{'path': '/elsewhere/d.jpg', 'filename': 'd', 'phash': '0' * 16, 'burst_group_id': 990}])
    with closing(_connect()) as conn:
        before = conn.total_changes
        follow_decisions(conn, ['/elsewhere/d.jpg'], ALICE)
        assert conn.total_changes == before


def test_a_burst_shows_the_copy_that_takes_over_the_duplicates(library):
    copy = dict(duplicate_group_id=990)
    library({'a': dict(aggregate=9, is_burst_lead=1, is_duplicate_lead=1, **copy),
             'b': dict(aggregate=8, is_burst_lead=1, burst_group_id=991, image_width=1500, image_height=1000, **copy),
             'c': dict(aggregate=6, burst_group_id=991, **copy)})
    _scene('', 'a')
    assert _shown() == 'c'


@pytest.mark.parametrize('duplicates', [False, True], ids=['burst', 'duplicates'])
@pytest.mark.parametrize('same_second', [False, True])
def test_undoing_the_choice_between_equal_photos_shows_the_same_one_again(library, duplicates, same_second):
    library({name: dict(aggregate=6, **({'date_taken': '2026:01:01 12:00:00'} if same_second else {})) for name in 'abc'},
            duplicates)
    _run_passes()
    [first] = _shown()
    _similar('b', 'ac')
    assert _shown() == 'b'
    _undo()
    assert _shown() == first
    _run_passes()
    assert _shown() == first


def test_a_trashed_photo_does_not_take_over(library):
    library(_THREE)
    with closing(_connect()) as conn, conn:
        file_state.mark_gone(conn, [(_path('b'), file_state.FileState.TRASHED, None)])
    _burst('', 'a')
    with closing(_connect()) as conn:
        assert [row['filename'] for row in conn.execute(
            f"SELECT filename FROM photos WHERE path LIKE '{PREFIX}%' AND is_burst_lead = 1")] == ['c']


def test_the_automatic_culling_shows_the_photo_it_keeps(library):
    library({'a': _COPIES['a'], 'b': dict(aggregate=8)}, duplicates=True)
    with closing(_connect()) as conn:
        result = burst_culling.run_auto_cull(
            conn, os.environ['DB_PATH'], None, group_by='burst', strictness=100, min_keep=1, dry_run=False, use_cache=False)
    assert (result.keep_paths, result.reject_paths) == (_paths('b'), _paths('a'))
    assert _shown() == 'b'


def test_a_cull_by_score_shows_the_copy_above_the_limit(library):
    alone = dict(burst_group_id=None)
    library({'a': dict(aggregate=5, is_duplicate_lead=1, **alone), 'b': dict(aggregate=7, **alone)}, duplicates=True)
    with closing(_connect()) as conn:
        assert burst_culling.reject_standalone_below(conn, None, PathScope([PREFIX], []), 6, (), dry_run=False) == _paths('a')
    assert _shown() == 'b'


@pytest.mark.parametrize('duplicates', [False, True], ids=['burst', 'duplicates'])
def test_undoing_the_rejection_of_the_last_photo_shows_it_again(library, duplicates):
    library(_COPIES, duplicates)
    _similar('b', 'a')
    assert _shown() == 'b'
    _scene('', 'b')
    assert _shown() == ''
    _undo()
    assert _shown() == 'b'
    _undo()
    assert _shown() == 'a'


def test_undo_and_redo_give_the_duplicates_the_lead_of_their_decision(library):
    library({'a': _COPIES['a'], 'b': dict(aggregate=6, is_rejected=1)}, duplicates=True)
    _similar('b', 'a')
    assert _shown() == 'b'
    _undo()
    assert _shown() == 'a'
    _redo()
    assert _shown() == 'b'


def test_no_account_loses_a_photo_it_kept(library, alice_and_bob):
    library(_THREE)
    _burst('a', 'bc', ALICE)
    _scene('', 'a', BOB)
    assert _shown(ALICE) == 'a'
    _run_passes()
    assert _shown(ALICE) == 'a'
    _burst('b', 'ac', BOB)
    assert (_shown(ALICE), _shown(BOB)) == ('a', 'b')
    _run_passes()
    assert (_shown(ALICE), _shown(BOB)) == ('a', 'b')
    _undo(BOB)
    assert _shown(ALICE) == 'a'


def test_a_rejected_photo_that_led_its_burst_for_a_while_does_not_count_as_kept(library, alice_and_bob):
    library(_THREE)
    _burst('a', 'bc', ALICE)
    with closing(_connect()) as conn, conn:
        file_state.mark_gone(conn, [(_path('a'), file_state.FileState.MISSING, None)])
    _run_passes()
    with closing(_connect()) as conn, conn:
        file_state.clear(conn, _paths('a'))
    _run_passes()
    assert _shown(ALICE) == 'a'
    with closing(_connect()) as conn:
        assert [tuple(row) for row in conn.execute(
            f"SELECT is_burst_lead FROM photos WHERE path LIKE '{PREFIX}%' ORDER BY path")] == [(1,), (0,), (0,)]


def test_a_kept_raw_and_its_jpeg_stay_the_leads(library):
    library(_WITH_RAW)
    _join('br', 'b')
    _burst('br', 'a')
    _run_passes()
    assert _shown() == 'br'
    _scene('', 'br')
    _undo()
    _undo()
    _run_passes()
    assert _shown() == 'a'


def test_a_rejected_raw_and_its_jpeg_give_up_the_lead(library):
    library({'a': _THREE['a'], 'r': dict(aggregate=6), 'c': dict(aggregate=5)})
    _join('ar', 'a')
    _scene('', 'ar')
    for _ in range(2):
        with closing(_connect()) as conn:
            assert [row['filename'] for row in conn.execute(
                f"SELECT filename FROM photos WHERE path LIKE '{PREFIX}%' AND is_burst_lead = 1")] == ['c']
        _run_passes()


def test_an_account_that_rejects_a_joined_photo_no_longer_keeps_its_files(library, alice_and_bob):
    library(_WITH_RAW)
    _similar('br', '', ALICE)
    _join('br', 'b')
    _scene('', 'br', ALICE)
    assert _shown(ALICE) == 'a'
    _run_passes()
    assert _shown(ALICE) == 'a'


def test_the_files_of_a_joined_photo_can_be_in_different_groups(library):
    library({'b': dict(aggregate=8, burst_group_id=None), 'r': dict(aggregate=7, is_burst_lead=1), 'c': dict(aggregate=5)})
    _join('br', 'b')
    _scene('', 'b')
    assert _shown() == 'bc'
    _undo()
    assert _shown() == 'br'


def test_a_joined_photo_rejected_through_one_file_does_not_lead_with_another(library):
    library({'a': dict(aggregate=7, is_rejected=1), 'r': dict(aggregate=9, is_burst_lead=1), 'c': dict(aggregate=5)})
    _join('ar', 'a')
    _run_passes()
    assert _shown() == 'c'


@pytest.mark.parametrize('duplicates', [False, True], ids=['burst', 'duplicates'])
@pytest.mark.parametrize('kind', ['bracket', 'panorama'])
def test_a_set_kept_whole_does_not_hide_the_other_photos_of_a_group(library, kind, duplicates):
    library({'a': dict(aggregate=7, is_burst_lead=1, is_duplicate_lead=1),
             'b': dict(aggregate=6, sequence_kind=kind, sequence_group_id=990, sequence_ev_offset=2, is_kept=1)}, duplicates)
    _run_passes()
    assert _shown() == 'a'


@pytest.mark.parametrize('duplicates', [False, True], ids=['burst', 'duplicates'])
def test_a_rejection_from_before_the_accounts_does_not_choose_for_them(library, switch_accounts, duplicates):
    library(_THREE, duplicates)
    _scene('', 'a')
    switch_accounts(True)
    _scene('', 'b', BOB)
    assert _shown(BOB) == 'a'
    _run_passes()
    assert _shown(BOB) == 'a'


@pytest.mark.parametrize('joined', [False, True])
def test_a_photo_kept_by_a_removed_account_does_not_go_before_the_others(library, switch_accounts, joined):
    library(_WITH_RAW)
    switch_accounts(True)
    if joined:
        _join('ar', 'a')
    _similar('ar', 'b', ALICE)
    switch_accounts(True, [BOB])
    _similar('b', 'ar', BOB)
    assert _shown(BOB) == 'b'
    _run_passes()
    assert _shown(BOB) == 'b'


def test_an_account_may_have_any_name(library, switch_accounts):
    name = "o'{0}"
    switch_accounts(True, [name])
    library(_THREE)
    _burst('b', 'a', name)
    assert _shown(name) == 'b'
    _run_passes()
    assert _shown(name) == 'b'


def test_a_command_counts_the_accounts_in_the_config_it_was_given(library, switch_accounts, monkeypatch):
    import facet

    library(_THREE)
    config = switch_accounts(True)
    _burst('b', 'a', ALICE)
    monkeypatch.setattr(connection, '_CONFIG_PATH', defaults_path())
    monkeypatch.setattr(facet, '_acquire_library_lock', lambda *_: None)  # a command holds it until its process ends
    monkeypatch.setattr(sys, 'argv', ['facet.py', '--recompute-burst', '--db', os.environ['DB_PATH'], '--config', config])
    with pytest.raises(SystemExit) as ended:
        facet.main()
    assert not ended.value.code
    assert _shown(ALICE) == 'b'


@pytest.mark.parametrize('joined', [False, True])
def test_the_marks_of_former_accounts_do_not_choose_for_the_one_user(library, switch_accounts, joined):
    library(_WITH_RAW)
    switch_accounts(True)
    if joined:
        _join('br', 'b')
    _burst('br', 'a', ALICE)
    switch_accounts(False)
    _burst('a', 'br')
    assert _shown() == 'a'
    _run_passes()
    assert _shown() == 'a'


@pytest.mark.parametrize('joined', [False, True])
def test_the_marks_of_the_one_user_do_not_choose_for_later_accounts(library, switch_accounts, joined):
    library(_WITH_RAW)
    if joined:
        _join('br', 'b')
    _burst('br', 'a')
    switch_accounts(True)
    _run_passes()
    assert _shown(ALICE) == 'a'


def test_an_account_can_reject_a_photo_kept_before_there_were_accounts(library, alice_and_bob):
    library({'a': _THREE['a'], 'b': dict(aggregate=6, is_kept=1)})
    _scene('', 'b', ALICE)
    assert _shown(ALICE) == 'a'
    _run_passes()
    assert _shown(ALICE) == 'a'


def test_a_second_pass_over_a_culled_library_writes_nothing(library):
    library(_THREE, duplicates=True)
    _burst('bc', 'a')
    _run_passes()
    with closing(_connect()) as conn:
        log_writes(conn)
        try:
            _run_passes()
            assert take_writes(conn) == []
        finally:
            conn.executescript('DROP TRIGGER log_write; DROP TABLE written;')


def test_a_group_led_by_a_photo_the_account_cannot_see_keeps_its_lead(library, seed_photos_prefix, alice_and_bob):
    library({'b': dict(aggregate=6), 'c': dict(aggregate=5)}, duplicates=True)
    seed_photos_prefix('/elsewhere/', [{
        'path': '/elsewhere/lead.jpg', 'filename': 'lead.jpg', 'phash': '0' * 16, 'aggregate': 7, 'burst_group_id': 990,
        'duplicate_group_id': 990, 'is_burst_lead': 1, 'is_duplicate_lead': 1}])
    _similar('b', 'c', ALICE)
    with closing(_connect()) as conn:
        assert [row['path'] for row in conn.execute(
            'SELECT path FROM photos WHERE burst_group_id = 990 AND (is_burst_lead = 1 OR is_duplicate_lead = 1)'
        )] == ['/elsewhere/lead.jpg']


_FRAME = dict(sequence_kind='bracket', sequence_group_id=990, sequence_ev_offset=2)


@pytest.mark.parametrize('best', ['a', 'e'], ids=['led by a photo', 'led by a frame of the bracket'])
@pytest.mark.parametrize('decide', [_burst, _similar, _scene])
def test_a_burst_with_a_frame_of_a_bracket_follows_the_decisions_too(library, decide, best):
    scores = {'a': 7, 'd': 6, 'e': 9 if best == 'e' else 4}
    library({name: dict(aggregate=score, is_burst_lead=int(name == best), **(_FRAME if name == 'e' else {}))
             for name, score in scores.items()})
    decide('d', 'a')
    assert _shown() == 'd'
    _run_passes()
    assert _shown() == 'd'
    _undo()
    assert _shown() == best
    _run_passes()
    assert _shown() == best


@pytest.mark.parametrize('duplicates', [False, True], ids=['burst', 'duplicates'])
def test_rejecting_a_bracket_shows_the_ordinary_photo_of_the_group_it_led(library, duplicates):
    library({'a': dict(aggregate=5), 'e': dict(aggregate=9, is_burst_lead=1, is_duplicate_lead=1, **_FRAME)}, duplicates)
    _bracket('', 'e')
    assert _shown() == 'a'
    _run_passes()
    assert _shown() == 'a'
    _undo()
    assert _shown() == 'e'


def test_a_burst_of_nothing_but_brackets_keeps_its_lead(library):
    library({'a': dict(aggregate=5, is_burst_lead=1, **_FRAME), 'b': dict(aggregate=7, **_FRAME)})
    with closing(_connect()) as conn:
        before = conn.total_changes
        follow_decisions(conn, _paths('ab'), None)
        assert conn.total_changes == before


@pytest.mark.parametrize('config, expected', [
    ('{}', []), ('{"users": {"shared_directories": ["/photos"]}}', []), ('{"users": {"alice": {}}}', [ALICE]), ('{', [])])
def test_accounts_in_use_follows_the_configs_of_the_viewer_and_the_command(monkeypatch, tmp_path, caplog, config, expected):
    (tmp_path / 'viewer.json').write_text(config)
    (tmp_path / 'command.json').write_text('{"users": {"bob": {}}}')
    monkeypatch.setattr(connection, '_CONFIG_PATH', str(tmp_path / 'viewer.json'))
    assert connection.accounts_in_use() == expected
    assert ('Could not read the user accounts' in caplog.text) == (config == '{')
    connection.use_command_config(str(tmp_path / 'command.json'))
    assert connection.accounts_in_use() == expected + [BOB]


def test_the_leads_of_many_groups_are_read_together(library):
    """One read per group took minutes under the write lock in a sweep over a large library."""
    library({f'{letter}{number}': dict(aggregate=7 - index, burst_group_id=1000 + number, duplicate_group_id=1000 + number,
                                       is_burst_lead=1 - index, is_duplicate_lead=1 - index, is_rejected=1 - index)
             for number in range(200) for index, letter in enumerate('ab')})
    with closing(_connect()) as conn:
        reads = []
        conn.set_trace_callback(lambda sql: reads.append(sql) if sql.startswith('SELECT') else None)
        follow_decisions(conn, _paths(f'a{number}' for number in range(200)), None)
        conn.set_trace_callback(None)
        assert conn.execute('SELECT COUNT(*) FROM photos WHERE burst_group_id >= 1000 AND is_burst_lead = 1 '
                            "AND is_duplicate_lead = 1 AND path LIKE '%/b%'").fetchone()[0] == 200
        assert len(reads) < 20
        conn.rollback()
