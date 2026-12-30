"""A photo made from other photos stands alone: no grouping pass hides it as a copy or puts it in its sources' set,
and culling never offers it as a choice against them.

Private ``init_database`` databases only (``.claude/patterns/test-fixtures.md``): the passes rewrite every row's
group state, so they must not run against the shared session database.
"""

import importlib
import sqlite3

import numpy as np
import pytest

from api.lookalike_pairs import compute_lookalike_pairs
from api.routers.burst_culling import _fetch_scene_groups
from api.similarity_groups import compute_similarity_groups
from config_resolve import defaults_path
from db.made_from import leave_groups
from db.maintenance import export_viewer_db
from db.schema import init_database
from db.sequence_overrides import set_sequence_overrides
from processing.scorer import process_bursts
from utils.duplicate import detect_duplicates
from utils.panorama import DEFAULTS as PANORAMA_DEFAULTS, _load_candidates, detect_panoramas
from utils.sequence import BRACKET, detect_sequences

FRAMES = [f'/lib/IMG_{number}.JPG' for number in range(1, 4)]
MADE = '/lib/IMG_2_hdr.jpg'
EDIT = '/lib/IMG_2_hdr_agy_1.jpg'
PHASH = 'ffff0000ffff0000'


@pytest.fixture
def quiet_plugins(monkeypatch):
    import plugins
    monkeypatch.setattr(plugins, 'get_plugin_manager', lambda: None)


@pytest.fixture
def library(tmp_path):
    """A bracket of three frames, two stops apart, and the photo made from it: the picture and the time of its middle
    frame, at an exposure that would be a fourth step."""
    db_path = str(tmp_path / 'library.db')
    init_database(db_path)
    embedding = np.ones(8, dtype=np.float32).tobytes()
    shutters = ['0.0025', '0.01', '0.04', '0.16']
    with sqlite3.connect(db_path) as conn:
        conn.executemany(
            'INSERT INTO photos (path, filename, date_taken, phash, aggregate, clip_embedding, camera_model, focal_length, '
            "f_stop, shutter_speed, iso) VALUES (?, ?, ?, ?, ?, ?, 'Canon EOS R6', 24.0, 8.0, ?, 100)",
            [(path, path.rsplit('/', 1)[-1], f'2026:02:01 10:00:0{second}', PHASH, score, embedding, shutter)
             for path, second, score, shutter in zip([*FRAMES, MADE], [1, 2, 3, 4], [6.0, 7.0, 5.0, 4.0], shutters)])
        conn.executemany('INSERT INTO photo_made_from (photo_path, source_path) VALUES (?, ?)',
                         [(MADE, path) for path in FRAMES])
    return db_path


def _column(db_path, *columns):
    with sqlite3.connect(db_path) as conn:
        return {row[0]: row[1:] if len(columns) > 1 else row[1]
                for row in conn.execute(f"SELECT path, {', '.join(columns)} FROM photos")}


def test_the_burst_pass_leaves_it_alone_and_visible(library, quiet_plugins):
    process_bursts(library, config_path=defaults_path())
    state = _column(library, 'is_burst_lead', 'burst_group_id')
    assert state[MADE] == (1, None)
    assert {state[path][1] for path in FRAMES} == {0}
    assert [state[path][0] for path in FRAMES] == [0, 1, 0]


def _add_edit(db_path, phash):
    """An AI edit of the made photo, with the best score of all."""
    with sqlite3.connect(db_path) as conn:
        conn.execute("INSERT INTO photos (path, filename, date_taken, phash, aggregate, clip_embedding, camera_model, "
                     "focal_length, f_stop, shutter_speed, iso) SELECT ?, 'edit', date_taken, ?, 9.0, clip_embedding, "
                     "camera_model, focal_length, f_stop, shutter_speed, iso FROM photos WHERE path = ?", (EDIT, phash, MADE))
        conn.execute("INSERT INTO photo_ai_edits (edit_path, source_path, tool, revision) "
                     "VALUES (?, ?, 'antigravity-gemini', 1)", (EDIT, MADE))


def test_an_ai_edit_of_it_is_grouped_with_it(library, quiet_plugins):
    _add_edit(library, '0000ffff0000ffff')
    process_bursts(library, config_path=defaults_path())
    state = _column(library, 'is_burst_lead', 'burst_group_id')
    assert state[MADE][1] == state[EDIT][1] is not None
    assert (state[MADE][0], state[EDIT][0]) == (0, 1)
    assert state[MADE][1] not in {state[path][1] for path in FRAMES}


def test_an_ai_edit_of_one_without_a_hash_does_not_join_its_sources(library, quiet_plugins):
    """Without a hash the made photo has no burst, so the edit is not put in it either."""
    _add_edit(library, PHASH)
    with sqlite3.connect(library) as conn:
        conn.execute('UPDATE photos SET phash = NULL WHERE path = ?', (MADE,))
    process_bursts(library, config_path=defaults_path())
    state = _column(library, 'is_burst_lead', 'burst_group_id')
    assert (state[MADE], state[EDIT]) == ((1, None), (1, None))
    assert {state[path][1] for path in FRAMES} == {0}


def _panorama_of_all(monkeypatch):
    """A panorama pass that finds one sweep of all four photos, without measuring them."""
    from utils import panorama
    sweep = {'paths': [FRAMES[0], FRAMES[1], MADE, FRAMES[2]], 'kind': 'panorama', 'axis': 'x', 'drift': 1.0, 'ortho': 0.0}
    monkeypatch.setattr(panorama, 'resolve_segments', lambda *_: [sweep])
    monkeypatch.setattr(panorama, '_sift_and_matcher', lambda settings: (None, None))


@pytest.mark.parametrize(('run', 'between'), [
    (process_bursts, 'utils.selection.pick_burst_leads'), (detect_duplicates, 'utils.duplicate.pick_duplicate_lead'),
    (detect_sequences, 'utils.sequence._wholly_bracketed_groups'), (detect_panoramas, 'utils.panorama.split_runs'),
], ids=['bursts', 'duplicates', 'brackets', 'panoramas'])
def test_a_link_made_while_a_pass_computes_is_not_undone_by_it(library, quiet_plugins, monkeypatch, run, between):
    """The pass read the photo as an ordinary one, and writes its group after the link took it out of all of them."""
    module, name = between.rsplit('.', 1)
    module = importlib.import_module(module)
    with sqlite3.connect(library) as conn:
        links = conn.execute('SELECT photo_path, source_path FROM photo_made_from').fetchall()
        conn.execute('DELETE FROM photo_made_from')
    if run is detect_panoramas:
        _panorama_of_all(monkeypatch)
    before = getattr(module, name)

    def link_first(*args, **kwargs):
        monkeypatch.setattr(module, name, before)
        with sqlite3.connect(library, timeout=0) as conn:
            conn.executemany('INSERT INTO photo_made_from (photo_path, source_path) VALUES (?, ?)', links)
            leave_groups(conn, MADE)
        return before(*args, **kwargs)

    monkeypatch.setattr(module, name, link_first)
    run(library, defaults_path())
    columns = {process_bursts: 'burst_group_id', detect_duplicates: 'duplicate_group_id'}
    column = columns.get(run, 'sequence_group_id')
    groups = _column(library, column)
    assert groups[MADE] is None and {groups[path] for path in FRAMES} not in ({None}, set())
    assert len({groups[path] for path in FRAMES}) == 1
    flags = _column(library, 'is_burst_lead', 'is_duplicate_lead', 'is_sequence_lead')
    if run is not detect_sequences:
        flag = {process_bursts: 0, detect_duplicates: 1, detect_panoramas: 2}[run]
        assert sum(flags[path][flag] for path in FRAMES) == 1


def test_an_export_does_not_put_a_photo_linked_on_the_viewer_back(library, quiet_plugins, tmp_path):
    """The library it is exported from has no link yet, so there the photo is still a copy of its source."""
    viewer = str(tmp_path / 'viewer.db')
    with sqlite3.connect(library) as conn:
        links = conn.execute('SELECT photo_path, source_path FROM photo_made_from').fetchall()
        conn.execute('DELETE FROM photo_made_from')
    process_bursts(library, config_path=defaults_path())
    detect_duplicates(library, defaults_path())
    export_viewer_db(library, viewer, verbose=False)
    with sqlite3.connect(viewer) as conn:
        conn.executemany('INSERT INTO photo_made_from (photo_path, source_path) VALUES (?, ?)', links)
        leave_groups(conn, MADE)
    groups = ('burst_group_id', 'duplicate_group_id', 'is_burst_lead', 'is_duplicate_lead')
    linked = _column(viewer, *groups)
    assert linked[MADE] == (None, None, 1, 0)
    export_viewer_db(library, viewer, verbose=False)
    assert _column(viewer, *groups) == linked


def test_the_duplicate_pass_does_not_hide_it_and_frees_one_hidden_earlier(library):
    with sqlite3.connect(library) as conn:
        conn.execute('DELETE FROM photo_made_from')
    detect_duplicates(library, defaults_path())
    assert _column(library, 'is_duplicate_lead')[MADE] == 0 and _column(library, 'duplicate_group_id')[MADE] == 1
    with sqlite3.connect(library) as conn:
        conn.execute('INSERT INTO photo_made_from (photo_path, source_path) VALUES (?, ?)', (MADE, FRAMES[0]))
    detect_duplicates(library, defaults_path())
    groups = _column(library, 'duplicate_group_id')
    assert groups[MADE] is None
    assert {groups[path] for path in FRAMES} == {1}


def test_an_ai_edit_of_it_is_no_copy_and_no_frame_of_its_sources_either(library, quiet_plugins):
    """The edit leads the made photo's burst, so hiding the edit as a copy of a source would hide both."""
    _add_edit(library, PHASH)
    process_bursts(library, config_path=defaults_path())
    detect_duplicates(library, defaults_path())
    detect_sequences(library, defaults_path())
    state = _column(library, 'is_burst_lead', 'duplicate_group_id', 'sequence_kind')
    assert (state[EDIT], state[MADE]) == ((1, None, None), (0, None, None))
    with sqlite3.connect(library) as conn:
        conn.row_factory = sqlite3.Row
        runs = list(_load_candidates(conn, {**PANORAMA_DEFAULTS, 'min_frames': 2}))
    assert [[photo['path'] for photo in run] for run in runs] == [FRAMES]


@pytest.mark.parametrize('with_edit', [False, True], ids=['made photo', 'and its AI edit'])
def test_culling_never_puts_it_up_against_its_sources(library, monkeypatch, with_edit):
    from api import config
    monkeypatch.setitem(config._FULL_CONFIG, 'users', {})
    if with_edit:
        _add_edit(library, PHASH)
    with sqlite3.connect(library) as conn:
        conn.row_factory = sqlite3.Row
        similar = compute_similarity_groups(conn, use_cache=False)
        scenes = _fetch_scene_groups(conn, use_cache=False)
        pairs = compute_lookalike_pairs(conn, None)
    assert [sorted(group['paths']) for group in similar] == [FRAMES]
    assert [sorted(photo['path'] for photo in scene['photos']) for scene in scenes] == [FRAMES]
    assert pairs and {path for pair in pairs for path in pair['paths']} <= set(FRAMES)


def test_the_bracket_pass_leaves_it_out_of_its_sources_set(library):
    detect_sequences(library, defaults_path())
    kinds = _column(library, 'sequence_kind')
    assert kinds == {**dict.fromkeys(FRAMES, BRACKET), MADE: None}


def test_a_bracket_marked_by_hand_keeps_it(library):
    marked = [MADE, *FRAMES[1:]]
    with sqlite3.connect(library) as conn:
        set_sequence_overrides(conn, marked, BRACKET)
    detect_sequences(library, defaults_path())
    kinds = _column(library, 'sequence_kind')
    assert {kinds[path] for path in marked} == {BRACKET}


def test_the_panorama_pass_never_measures_it(library):
    with sqlite3.connect(library) as conn:
        conn.row_factory = sqlite3.Row
        runs = list(_load_candidates(conn, {**PANORAMA_DEFAULTS, 'min_frames': 2}))
    assert [[photo['path'] for photo in run] for run in runs] == [FRAMES]


def test_a_library_not_yet_upgraded_is_still_grouped(library, quiet_plugins):
    with sqlite3.connect(library) as conn:
        conn.execute('DROP TABLE photo_made_from')
    process_bursts(library, config_path=defaults_path())
    detect_duplicates(library, defaults_path())
    assert _column(library, 'duplicate_group_id')[MADE] == 1
