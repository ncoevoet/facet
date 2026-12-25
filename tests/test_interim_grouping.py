"""Bursts and brackets are also grouped between the chunks of a very long scan
(``processing/interim_grouping.py``), and the library ends as after a scan that did not do it."""

import logging
import sqlite3
import sys
from contextlib import closing
from types import SimpleNamespace

import pytest
from PIL import Image

import facet
import processing.interim_grouping as interim
from api.db_helpers import follow_decisions
from config_resolve import defaults_path
from db.file_state import FileState, mark_gone
from db.schema import init_database
from processing.interim_grouping import MIN_INTERVAL_SECONDS, InterimGrouping
from processing.scorer import process_bursts
from tests._write_log import log_writes, take_writes
from utils import selection
from utils.system_memory import EffectiveMemory

GB = 1024 ** 3
COLUMNS = ('burst_group_id, is_burst_lead, duplicate_group_id, is_duplicate_lead, sequence_group_id, '
           'sequence_kind, sequence_ev_offset, is_sequence_lead')


def _photo(name, second, phash, shutter=0.008, aggregate=5.0):
    return (f'/lib/{name}.jpg', f'{name}.jpg', f'2024:05:01 10:{second // 60:02d}:{second % 60:02d}', phash,
            shutter, aggregate)


BURST = [_photo(f'burst{i}', 100 + i, 'f0f0f0f0f0f0f0f0', aggregate=5.0 + i) for i in range(6)]
BRACKET = [_photo(f'bracket{i}', 600 + i, '0ff00ff00ff00ff0', shutter, aggregate)
           for i, (shutter, aggregate) in enumerate([(0.008, 5.0), (0.002, 6.0), (0.032, 7.0), (0.0005, 4.0),
                                                     (0.128, 4.5)])]
SINGLES = [_photo(f'single{i}', 1500 + 300 * i, f'{i + 1:x}' * 16) for i in range(4)]
# The second chunk begins inside the burst, the fourth inside the bracket and at a frame that ends its first ladder.
CHUNKS = [SINGLES[:1] + BURST[:3], BURST[3:] + SINGLES[1:2], BRACKET[:3], BRACKET[3:] + SINGLES[2:]]
TOTAL = sum(map(len, CHUNKS))


def _save(db, photos):
    with sqlite3.connect(db) as conn:
        conn.executemany("INSERT INTO photos (path, filename, date_taken, phash, shutter_speed, aggregate, "
                         "f_stop, iso, camera_model) VALUES (?, ?, ?, ?, ?, ?, 8.0, 100, 'Cam')", photos)
    conn.close()


def _state(db):
    with sqlite3.connect(db) as conn:
        rows = {path: tuple(rest) for path, *rest in conn.execute(f'SELECT path, {COLUMNS} FROM photos')}
    conn.close()
    return rows


def _library_steps(db):
    process_bursts(db, defaults_path())
    facet.detect_all_sequences(db, defaults_path(), incremental=True)


@pytest.fixture
def clock(monkeypatch):
    now = SimpleNamespace(seconds=1000.0)
    monkeypatch.setattr(interim.time, 'monotonic', lambda: now.seconds)
    return now


@pytest.fixture(autouse=True)
def plenty_of_memory(monkeypatch):
    monkeypatch.setattr(interim.sys, 'platform', 'linux')
    monkeypatch.setattr(interim, 'effective_memory', lambda: EffectiveMemory(16 * GB, 8 * GB, 8 * GB, 50.0))
    monkeypatch.setattr(interim, 'commit_headroom_bytes', lambda: None)


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / 'library.db')
    init_database(path)
    return path


@pytest.fixture
def passes(monkeypatch):
    """Stubs for both passes that only count, for the tests of when they run."""
    ran = SimpleNamespace(count=0, during=lambda: None)

    def bursts(db_path, config_path, scan_goes_on):
        ran.count += 1
        ran.during()
        return 0
    monkeypatch.setattr(interim, 'process_bursts', bursts)
    monkeypatch.setattr(interim, 'detect_sequences', lambda *a: None)
    return ran


def test_groups_cut_by_a_chunk_border_end_as_after_a_normal_scan(tmp_path, db, clock):
    normal = str(tmp_path / 'normal.db')
    init_database(normal)
    for chunk in CHUNKS:
        _save(normal, chunk)
    _library_steps(normal)

    grouping, saved, between = InterimGrouping(db, defaults_path()), 0, []
    for chunk in CHUNKS:
        _save(db, chunk)
        saved += len(chunk)
        clock.seconds += MIN_INTERVAL_SECONDS
        grouping.after_chunk(saved, TOTAL)
        between.append(_state(db))
    _library_steps(db)

    leads = [[path for path, row in state.items() if row[0] is not None and row[1]] for state in between]
    assert leads[0] == ['/lib/burst2.jpg'], 'the half burst of the first chunk is a group already'
    assert leads[1] == ['/lib/burst5.jpg']
    assert {path: row[6] for path, row in between[2].items() if row[5] == 'bracket'} == {
        '/lib/bracket0.jpg': 0.0, '/lib/bracket1.jpg': -2.0, '/lib/bracket2.jpg': 2.0}
    assert _state(db) == _state(normal)
    assert sum(row[5] == 'bracket' for row in _state(db).values()) == 5


def test_older_photos_do_not_rewrite_the_other_groups_before_the_end(tmp_path, db, clock):
    older = [_photo(f'older{i}', i, '00ff00ff00ff00ff', aggregate=5.0 + i) for i in range(3)]
    normal = str(tmp_path / 'normal.db')
    init_database(normal)
    grouping = InterimGrouping(db, defaults_path())
    with closing(sqlite3.connect(db)) as conn:
        log_writes(conn)
        for chunk in (BURST + BRACKET + SINGLES, older):
            _save(normal, chunk)
            _save(db, chunk)
            take_writes(conn)
            clock.seconds += MIN_INTERVAL_SECONDS
            grouping.after_chunk(1, TOTAL)
        assert take_writes(conn) == [photo[0] for photo in older]
    state = _state(db)
    assert {name[5:-5]: row[0] for name, row in state.items() if row[0] is not None} == {
        'burst': 0, 'bracket': 1, 'older': 2}
    assert state['/lib/bracket0.jpg'][1] == 1, 'the base exposure still leads its bracket'

    _library_steps(normal)
    _library_steps(db)
    assert _state(db) == _state(normal)
    assert {name[5:-5]: row[0] for name, row in _state(db).items() if row[0] is not None} == {
        'older': 0, 'burst': 1, 'bracket': 2}


def test_no_two_groups_get_the_same_number(db):
    groups = [[_photo(f'group{g}-{i}', 600 * g + i, f'{hash_:016x}') for i in range(3)]
              for g, hash_ in enumerate((0xf0f0f0f0f0f0f0f0, 0x0ff00ff00ff00ff0, 0x00ff00ff00ff00ff, 0xffff0000ffff0000))]
    for photos in groups:
        _save(db, photos)
    with sqlite3.connect(db) as conn:
        # 7 was split in two; the third took photos of 5, which goes on beside it; a photo without a phash holds 20.
        for g, numbers in enumerate(((None, 7, 7), (7, 7, 7), (5, 4, 4), (5, 5, 5))):
            conn.executemany('UPDATE photos SET burst_group_id = ? WHERE path = ?',
                             [(number, photo[0]) for number, photo in zip(numbers, groups[g])])
        conn.execute("INSERT INTO photos (path, filename, burst_group_id) VALUES ('/lib/no-phash.jpg', 'no-phash.jpg', 20)")
    conn.close()

    assert process_bursts(db, defaults_path(), scan_goes_on=True) == 4
    state = _state(db)
    assert [[state[photo[0]][0] for photo in photos] for photos in groups] == [[7] * 3, [21] * 3, [5] * 3, [22] * 3]
    # No photo of the second and the fourth led a group before, although all of each had one number.
    assert [sum(state[photo[0]][1] for photo in photos) for photos in groups] == [1] * 4

    process_bursts(db, defaults_path())
    state = _state(db)
    assert [[state[photo[0]][0] for photo in photos] for photos in groups] == [[0] * 3, [1] * 3, [2] * 3, [3] * 3]


def _mark(columns, name):
    return lambda conn: conn.execute(f"UPDATE photos SET {columns} WHERE path = '/lib/{name}.jpg'")


def _make_copies(db, lead, other):
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE photos SET duplicate_group_id = 1, is_duplicate_lead = (filename = ?) "
                     "WHERE filename IN (?, ?)", (f'{lead}.jpg', f'{lead}.jpg', f'{other}.jpg'))


def _anna_rejects(name):
    return lambda conn: conn.execute(
        "INSERT INTO user_preferences (user_id, photo_path, is_rejected) VALUES ('anna', ?, 1)", (f'/lib/{name}.jpg',))


# burst5 is new and has the best score; burst4 leads the burst so far.
@pytest.mark.parametrize('account, decide, decided, copies, lead', [
    (None, _mark('is_rejected = 1', 'burst4'), 'burst4', False, 'burst5'),
    (None, _mark('is_kept = 1', 'burst4'), 'burst4', False, 'burst4'),  # no lead changes
    (None, _mark('burst_reviewed = 1', 'burst4'), 'burst4', False, 'burst5'),
    (None, lambda conn: mark_gone(conn, [('/lib/burst5.jpg', FileState.TRASHED, None)]), 'burst5', False, 'burst4'),
    ('anna', _anna_rejects('burst4'), 'burst4', False, 'burst5'),  # shows only in the leads
    ('anna', _anna_rejects('burst5'), 'burst5', True, 'burst4'),  # shows only in the lead of the copies
], ids=['rejected', 'kept', 'reviewed', 'trashed', 'rejected by an account', 'a copy rejected by an account'])
def test_a_decision_made_during_a_pass_survives_and_the_pass_is_tried_again(
        db, clock, monkeypatch, caplog, set_user_accounts, account, decide, decided, copies, lead):
    set_user_accounts([account] if account else [], '/lib/')
    _save(db, BURST[:5])
    grouping = InterimGrouping(db, defaults_path())
    clock.seconds += MIN_INTERVAL_SECONDS
    grouping.after_chunk(5, TOTAL)
    _save(db, BURST[5:] + BRACKET)
    if copies:
        _make_copies(db, 'burst5', 'burst4')
    after_decision = []
    pick = selection.pick_burst_leads

    def pick_while_somebody_culls(photos):
        if not after_decision:
            clock.seconds += 3
            with sqlite3.connect(db) as conn:
                conn.row_factory = sqlite3.Row
                decide(conn)
                follow_decisions(conn, [f'/lib/{decided}.jpg'], account)
            conn.close()
            after_decision.append(_state(db))
        return pick(photos)
    monkeypatch.setattr(selection, 'pick_burst_leads', pick_while_somebody_culls)

    caplog.clear()  # the first pass, logged when an earlier test switched INFO on
    clock.seconds += MIN_INTERVAL_SECONDS
    with caplog.at_level(logging.INFO, logger='facet'):
        grouping.after_chunk(11, TOTAL)
        clock.seconds += 299
        grouping.after_chunk(11, TOTAL)
        assert [_state(db)] == after_decision
        assert caplog.records == []
        clock.seconds += 1
        grouping.after_chunk(11, TOTAL)
        assert [r.levelname for r in caplog.records] == ['INFO']
    state = _state(db)
    assert [path for path, row in state.items() if 'burst' in path and row[1]] == [f'/lib/{lead}.jpg']
    assert state['/lib/bracket0.jpg'][5] == 'bracket'


# burst5 has the best score. The rejection by the account moves the lead at once, the marks set in the gallery leave it
# to the next pass.
@pytest.mark.parametrize('account, decide, copies, lead', [
    ('anna', _anna_rejects('burst5'), False, 'burst4'),
    (None, _mark('is_rejected = 1', 'burst5'), False, 'burst4'),
    (None, _mark('is_kept = 1', 'burst2'), False, 'burst2'),
    (None, _mark('is_rejected = 1', 'burst5'), True, 'burst4'),  # burst2 led in the place of its hidden copy
], ids=['rejected by an account', 'rejected in the gallery', 'kept in the gallery', 'a hidden copy rejected'])
def test_a_burst_that_nothing_joined_shows_the_photo_that_was_decided(
        db, clock, set_user_accounts, account, decide, copies, lead):
    set_user_accounts([account] if account else [], '/lib/')
    _save(db, BURST)
    if copies:
        _make_copies(db, 'burst2', 'burst5')
    grouping = InterimGrouping(db, defaults_path())
    clock.seconds += MIN_INTERVAL_SECONDS
    grouping.after_chunk(6, TOTAL)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.row_factory = sqlite3.Row
        decide(conn)
        if account:
            follow_decisions(conn, ['/lib/burst5.jpg'], account)
    _save(db, BRACKET)
    clock.seconds += MIN_INTERVAL_SECONDS
    grouping.after_chunk(11, TOTAL)
    state = _state(db)
    assert state['/lib/bracket0.jpg'][5] == 'bracket'
    assert [path for path, row in state.items() if 'burst' in path and row[1]] == [f'/lib/{lead}.jpg']


def test_photos_that_stood_alone_get_the_best_one_as_the_lead_of_their_new_burst(db, clock):
    grouping = InterimGrouping(db, defaults_path())
    for photos in (BURST[:1], BURST[1:3]):
        _save(db, photos)
        clock.seconds += MIN_INTERVAL_SECONDS
        grouping.after_chunk(3, TOTAL)
    assert [path for path, row in _state(db).items() if row[1]] == ['/lib/burst2.jpg']


def test_runs_every_two_hours_at_most_and_never_after_the_last_chunk(db, clock, passes):
    grouping = InterimGrouping(db, None)
    for hours, expected in ((1.9, 0), (2, 1), (3.9, 1), (4, 2)):
        clock.seconds = 1000 + hours * 3600
        grouping.after_chunk(1, 9)
        assert passes.count == expected, f'after {hours} hours'
    clock.seconds = 1000 + 8 * 3600
    grouping.after_chunk(9, 9)
    assert passes.count == 2


def test_a_slow_pass_waits_a_hundred_times_as_long_as_it_took(db, clock, passes):
    def slow():
        clock.seconds += 300
    passes.during = slow
    grouping = InterimGrouping(db, None)
    clock.seconds += MIN_INTERVAL_SECONDS
    grouping.after_chunk(1, 9)
    ended = clock.seconds
    clock.seconds = ended + 29_999
    grouping.after_chunk(2, 9)
    assert passes.count == 1
    clock.seconds = ended + 30_000
    grouping.after_chunk(3, 9)
    assert passes.count == 2


@pytest.mark.parametrize('available, commit, runs', [
    (GB + 8000, None, 1), (GB + 7999, None, 0), (8 * GB, GB, 0)])
def test_skipped_while_memory_is_short(db, clock, passes, monkeypatch, available, commit, runs):
    _save(db, SINGLES[:1])
    monkeypatch.setattr(interim, 'effective_memory',
                        lambda: EffectiveMemory(16 * GB, 16 * GB - available, available, 50.0))
    monkeypatch.setattr(interim, 'commit_headroom_bytes', lambda: commit)
    grouping = InterimGrouping(db, None)
    clock.seconds += MIN_INTERVAL_SECONDS
    grouping.after_chunk(1, 9)
    assert passes.count == runs
    monkeypatch.setattr(interim, 'effective_memory', lambda: EffectiveMemory(16 * GB, 0, 16 * GB, 0.0))
    monkeypatch.setattr(interim, 'commit_headroom_bytes', lambda: None)
    grouping.after_chunk(2, 9)
    assert passes.count == 1, 'a skipped pass is tried again after the next chunk'


@pytest.mark.parametrize('kind', ['panorama', 'hdr_panorama'])
def test_a_library_with_panoramas_is_left_to_the_end(db, clock, passes, kind):
    _save(db, SINGLES[:1])
    with sqlite3.connect(db) as conn:
        conn.execute('UPDATE photos SET sequence_kind = ?, sequence_group_id = 1', (kind,))
    conn.close()
    grouping = InterimGrouping(db, None)
    clock.seconds += MIN_INTERVAL_SECONDS
    grouping.after_chunk(1, 9)
    assert passes.count == 0


def test_not_on_a_mac(db, clock, passes, monkeypatch):
    monkeypatch.setattr(interim.sys, 'platform', 'darwin')
    grouping = InterimGrouping(db, None)
    clock.seconds += MIN_INTERVAL_SECONDS
    grouping.after_chunk(1, 9)
    assert passes.count == 0


def _fail_at(db, column, condition):
    with sqlite3.connect(db) as conn:
        conn.execute(f"CREATE TRIGGER stop_it BEFORE UPDATE OF {column} ON photos WHEN {condition} "
                     "BEGIN SELECT RAISE(ABORT, 'disk trouble'); END")
    conn.close()


@pytest.mark.parametrize('column, condition, grouped', [
    ('burst_group_id', "NEW.path = '/lib/bracket2.jpg'", False),
    ('sequence_kind', "NEW.path = '/lib/bracket2.jpg'", True)])
def test_a_pass_that_fails_writes_nothing_and_the_scan_goes_on(db, clock, caplog, column, condition, grouped):
    _save(db, BURST + BRACKET)
    _fail_at(db, column, condition)
    grouping = InterimGrouping(db, defaults_path())
    clock.seconds += MIN_INTERVAL_SECONDS
    with caplog.at_level(logging.INFO, logger='facet'):
        grouping.after_chunk(11, TOTAL)
        clock.seconds += MIN_INTERVAL_SECONDS - 1
        grouping.after_chunk(12, TOTAL)
    assert [(r.levelname, r.name) for r in caplog.records] == [('WARNING', 'facet.interim_grouping')]
    state = _state(db).values()
    assert not any(row[5] for row in state)
    assert sum(row[0] is not None for row in state) == (11 if grouped else 0)
    assert logging.getLogger('facet.scorer').level == logging.NOTSET


def test_ctrl_c_during_a_pass_stops_the_scan_and_writes_nothing(db, clock, monkeypatch):
    _save(db, BURST + BRACKET)

    def stop(*args, **kwargs):
        raise KeyboardInterrupt
    monkeypatch.setattr('utils.sequence._promote_bracket_leads', stop)  # after the labels, before the commit
    grouping = InterimGrouping(db, defaults_path())
    clock.seconds += MIN_INTERVAL_SECONDS
    with pytest.raises(KeyboardInterrupt):
        grouping.after_chunk(11, TOTAL)
    assert not any(row[5] for row in _state(db).values())


def test_logs_one_line_and_tells_no_plugin(db, clock, monkeypatch, caplog):
    _save(db, BURST + BRACKET)
    events = []
    monkeypatch.setattr('plugins.get_plugin_manager', lambda: SimpleNamespace(emit=lambda *a: events.append(a)))
    grouping = InterimGrouping(db, defaults_path())
    clock.seconds += MIN_INTERVAL_SECONDS
    with caplog.at_level(logging.INFO, logger='facet'):
        grouping.after_chunk(11, TOTAL)
    assert [r.getMessage() for r in caplog.records] == [
        f'Grouped the photos scanned so far (11 of {TOTAL}): 2 bursts, 1 brackets, in 0 s. The scan goes on.']
    assert events == []
    process_bursts(db, defaults_path())
    assert len(events) == 2


class _Facet:
    def __init__(self, db_path=None, config=None, multi_pass=False):
        self.db_path, self.config, self.model_manager = db_path, config, None

    def commit(self):
        pass


@pytest.mark.timeout(60)
@pytest.mark.parametrize('ai_edit', [False, True])
def test_a_scan_groups_after_each_chunk_unless_it_skips_the_library_steps(tmp_path, db, monkeypatch, ai_edit):
    folder = tmp_path / 'photos'
    folder.mkdir()
    Image.new('RGB', (8, 8), (120, 120, 120)).save(folder / 'a.jpg', 'JPEG')
    done, ends = [], []

    class Processor:
        def __init__(self, scorer, manager, config, on_error, on_progress):
            self.on_progress, self.metrics = on_progress, {'photos_saved': 2}

        def process_directory(self, paths):
            self.on_progress(1, 2)
            self.on_progress(2, 2)

    monkeypatch.setattr(InterimGrouping, 'after_chunk', lambda self, *counts: done.append(counts))
    monkeypatch.setattr('processing.scorer.Facet', _Facet)
    monkeypatch.setattr('processing.multi_pass.ChunkedMultiPassProcessor', Processor)
    monkeypatch.setattr('models.model_manager.ModelManager', lambda *a, **k: SimpleNamespace(text_encoder_name='clip'))
    monkeypatch.setattr('plugins.init_global_plugin_manager', lambda *a, **k: None)
    monkeypatch.setattr(facet, '_run_library_steps', lambda *a: ends.append(1) or True)
    monkeypatch.setattr(sys, 'argv', ['facet.py', str(folder / 'a.jpg'), '--db', db, *(['--ai-edit'] * ai_edit)])
    facet.main()
    assert done == ([] if ai_edit else [(1, 2), (2, 2)])
    assert ends == [1], 'the steps at the end run as before'
