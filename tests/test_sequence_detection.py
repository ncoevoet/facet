"""Tests for exposure-bracket detection (utils/sequence.py).

The pass exists to keep deliberate multi-exposure sets out of the "competing
takes" reading burst detection gives them, so the tests are written around the
distinction that matters: an even, one-directional EV ladder is a bracket, and
the drifting exposures of an ordinary hand-held run are not.
"""

import json
import logging
import sqlite3
from datetime import datetime, timedelta

import pytest

from api.db_helpers import (
    HIDDEN_BRACKET_SQL, HIDDEN_BURST_SQL, HIDDEN_DUPLICATE_SQL, HIDDEN_PANORAMA_SQL, HIDE_BRACKETS_SQL,
    HIDE_BURSTS_SQL, build_hide_clauses,
)
from config_resolve import defaults_path
from db.sequence_overrides import set_sequence_overrides
from processing.scorer import process_bursts
from tests.test_post_scan_indexes import IDX_DATE_ASC_COVER, MIN_COVERING_SQLITE
from utils.duplicate import detect_duplicates
from utils.sequence import (
    _AUTO_BRACKET_PATHS_SQL,
    _LOAD_PHOTOS_SQL,
    DEFAULTS,
    _base_frame,
    _compensation_offset,
    _find_bracket_runs,
    _is_bracket,
    detect_sequences,
    exposure_value,
    ladder_gate_error,
)

BASE_TIME = datetime(2025, 4, 15, 19, 59, 5)


def _frame(index, ev, gap_seconds=1.0, phash='ff00ff00ff00ff00', camera='Canon EOS R6',
           shadow_clipped=None, highlight_clipped=None, auto_bracket=False):
    return {
        'path': f'/photo-{index}.jpg',
        'camera_model': camera,
        'phash': phash,
        'captured_at': BASE_TIME + timedelta(seconds=index * gap_seconds),
        'ev': ev,
        'auto_bracket': auto_bracket,
        'shadow_clipped': shadow_clipped,
        'highlight_clipped': highlight_clipped,
    }


def _ladder(evs, **kwargs):
    return [_frame(i, ev, **kwargs) for i, ev in enumerate(evs)]


class TestExposureValue:
    def test_sunny_sixteen(self):
        # f/16, 1/100s, ISO 100 -> log2(256/0.01) = 14.64 stops
        assert exposure_value(16.0, '0.01', 100) == pytest.approx(14.64, abs=0.01)

    def test_shutter_speed_parses_from_the_stored_text(self):
        # The column is TEXT holding decimal seconds, never a float.
        assert exposure_value(2.5, '0.0015625', 10000) == pytest.approx(5.32, abs=0.01)

    def test_one_stop_slower_shutter_is_one_ev_lower(self):
        fast = exposure_value(4.0, '0.005', 100)
        slow = exposure_value(4.0, '0.01', 100)
        assert fast - slow == pytest.approx(1.0)

    def test_doubling_iso_drops_one_stop(self):
        assert exposure_value(4.0, '0.01', 100) - exposure_value(4.0, '0.01', 200) == pytest.approx(1.0)

    @pytest.mark.parametrize('args', [
        (None, '0.01', 100),
        (4.0, None, 100),
        (4.0, '0.01', None),
        (4.0, 'not-a-number', 100),
        (0, '0.01', 100),
        (4.0, '0', 100),
        (4.0, '0.01', 0),
    ])
    def test_unusable_values_yield_none(self, args):
        assert exposure_value(*args) is None


class TestIsBracket:
    def test_three_frame_two_stop_ladder(self):
        assert _is_bracket(_ladder([8.29, 10.29, 12.29]), DEFAULTS) is True

    def test_descending_ladder_counts_too(self):
        assert _is_bracket(_ladder([12.29, 11.29, 10.29]), DEFAULTS) is True

    def test_five_frame_ladder(self):
        assert _is_bracket(_ladder([6.0, 7.0, 8.0, 9.0, 10.0]), DEFAULTS) is True

    def test_third_stop_rounding_is_tolerated(self):
        # Real Canon AEB: 1/3-stop shutter values make the steps uneven by ~0.05.
        assert _is_bracket(_ladder([12.29, 10.34, 8.38]), DEFAULTS) is True

    def test_two_frames_is_not_enough(self):
        assert _is_bracket(_ladder([8.0, 10.0]), DEFAULTS) is False

    def test_a_repeated_rung_is_not_a_ladder(self):
        # Two frames at the same exposure plus one distinct rung: not a ladder,
        # whatever order they were shot in.
        assert _is_bracket(_ladder([8.0, 9.0, 8.0]), DEFAULTS) is False

    def test_base_first_capture_order_is_still_a_ladder(self):
        # Sony/Canon/Nikon "0, -, +" bracket order: the base exposure fires
        # first, so capture order is 0, -1, +1 -- non-monotonic in EV, but the
        # sorted rungs are an evenly spaced ladder, which is what matters.
        assert _is_bracket(_ladder([9.0, 10.0, 8.0]), DEFAULTS) is True

    def test_base_first_five_frame_ladder(self):
        # Capture order 0, -1, +1, -2, +2 as EVs [10, 11, 9, 12, 8].
        assert _is_bracket(_ladder([10.0, 11.0, 9.0, 12.0, 8.0]), DEFAULTS) is True

    def test_uneven_steps_are_drifting_light_not_a_bracket(self):
        assert _is_bracket(_ladder([8.0, 9.0, 12.5]), DEFAULTS) is False

    def test_span_below_one_stop_is_noise(self):
        assert _is_bracket(_ladder([8.0, 8.3, 8.6]), DEFAULTS) is False

    def test_empty_run(self):
        assert _is_bracket([], DEFAULTS) is False


class TestLadderGateError:
    def test_a_clean_ladder_passes(self):
        assert ladder_gate_error([8.29, 10.29, 12.29]) is None

    def test_evs_distinct_at_2dp_can_still_collide_once_offsets_are_rounded(self):
        # #162 review M1: 10.0049 and 10.0051 round to distinct EVs (10.00 and
        # 10.01) but the pass centres this odd ladder on the middle rung
        # (10.0051) and rounds the *difference* -- both near-duplicates round
        # to an offset of 0.0, so this must be rejected, not passed.
        assert ladder_gate_error([10.0049, 10.0051, 12.0]) == \
            'frames would collide on the same offset once written'

    def test_even_ladder_collision_against_either_middle_candidate_is_caught(self):
        # #B32: on an even ladder, `_base_frame` may centre on either
        # ladder[middle - 1] or ladder[middle] depending on clipping/capture
        # order, so the gate must reject a collision against EITHER
        # candidate, not just ladder[middle - 1]. With base=ladder[2]
        # (8.763606423432902) here, offsets collide at +1.83/-1.17 vs 0.0.
        evs = [6.93233780103029, 6.938184733362617, 8.763606423432902, 9.93233780103029]
        assert ladder_gate_error(evs) == \
            'frames would collide on the same offset once written'


class TestFindBracketRuns:
    def test_isolates_a_bracket_from_surrounding_singles(self):
        photos = (
            _ladder([8.0])
            + [_frame(10, 8.0), _frame(11, 10.0), _frame(12, 12.0)]
            + [_frame(40, 8.0)]
        )
        runs = list(_find_bracket_runs(photos, DEFAULTS))
        assert len(runs) == 1
        assert [p['ev'] for p in runs[0]] == [8.0, 10.0, 12.0]

    def test_a_long_gap_breaks_the_run(self):
        photos = [_frame(0, 8.0), _frame(1, 10.0), _frame(2, 12.0, gap_seconds=60.0)]
        assert list(_find_bracket_runs(photos, DEFAULTS)) == []

    def test_a_different_camera_breaks_the_run(self):
        photos = [_frame(0, 8.0), _frame(1, 10.0), _frame(2, 12.0, camera='Nikon Z6')]
        assert list(_find_bracket_runs(photos, DEFAULTS)) == []

    def test_reframing_breaks_the_run(self):
        photos = [_frame(0, 8.0), _frame(1, 10.0), _frame(2, 12.0, phash='00ff00ff00ff00ff')]
        assert list(_find_bracket_runs(photos, DEFAULTS)) == []

    def test_a_burst_at_one_exposure_is_not_a_bracket(self):
        # Same EV throughout: competing takes, which is burst detection's job.
        assert list(_find_bracket_runs(_ladder([9.0, 9.0, 9.0, 9.0]), DEFAULTS)) == []

    def test_a_base_first_capture_order_is_found_as_one_run(self):
        # Base exposure fires first (0, -1, +1): non-monotonic in EV, still one
        # deliberate ladder.
        photos = _ladder([9.0, 10.0, 8.0])
        runs = list(_find_bracket_runs(photos, DEFAULTS))
        assert len(runs) == 1
        assert [p['ev'] for p in runs[0]] == [9.0, 10.0, 8.0]

    def test_two_brackets_back_to_back_are_separate_runs(self):
        photos = (
            [_frame(0, 8.0), _frame(1, 10.0), _frame(2, 12.0)]
            + [_frame(30, 6.0), _frame(31, 8.0), _frame(32, 10.0)]
        )
        assert len(list(_find_bracket_runs(photos, DEFAULTS))) == 2

    def test_a_marked_frame_with_blown_highlights_stays_in_its_set(self):
        # A +-6 stop set in Sony's order (0, -3, +3, -6, +6). The two bright frames
        # are mostly white: their hashes match nothing, and -6 follows one of them.
        base = 'ff00ff00ff00ff00'
        shots = [(10.0, base, 0), (13.0, base, 0), (7.0, '0123456789abcdef', 1),
                 (16.0, base, 0), (4.0, 'fedcba9876543210', 1)]
        photos = [_frame(i, ev, phash=phash, highlight_clipped=blown, auto_bracket=True)
                  for i, (ev, phash, blown) in enumerate(shots)]
        runs = list(_find_bracket_runs(photos, DEFAULTS))
        assert [[p['ev'] for p in run] for run in runs] == [[10.0, 13.0, 7.0, 16.0, 4.0]]

    def test_another_scene_marked_straight_after_is_its_own_set(self):
        first = [_frame(i, ev, auto_bracket=True) for i, ev in enumerate([9.0, 10.0, 11.0])]
        second = [_frame(3 + i, ev, phash='00ff00ff00ff00ff', auto_bracket=True)
                  for i, ev in enumerate([12.0, 13.0, 14.0])]
        runs = list(_find_bracket_runs(first + second, DEFAULTS))
        assert [[p['ev'] for p in run] for run in runs] == [[9.0, 10.0, 11.0], [12.0, 13.0, 14.0]]

    def test_two_marked_sets_shot_straight_after_each_other_stay_two_sets(self):
        # Base first, as Sony orders it, and the second set a second later: no gap
        # and no framing test between them, and the light moved a little.
        first = [_frame(i, ev, auto_bracket=True) for i, ev in enumerate([10.0, 13.0, 7.0])]
        second = [_frame(3 + i, ev, auto_bracket=True) for i, ev in enumerate([10.2, 13.2, 7.2])]
        runs = list(_find_bracket_runs(first + second, DEFAULTS))
        assert [[p['ev'] for p in run] for run in runs] == [[10.0, 13.0, 7.0], [10.2, 13.2, 7.2]]

    @pytest.mark.parametrize('evs', [[7.0, 10.0, 13.0], [4.0, 7.0, 10.0, 13.0, 16.0]])
    def test_a_marked_set_shot_bright_first_keeps_its_blown_frames(self, evs):
        # (+, 0, -) order: the first normal frame has only blown frames before it.
        foreign = {4.0: 'fedcba9876543210', 7.0: '0123456789abcdef'}
        photos = [_frame(i, ev, phash=foreign.get(ev, 'ff00ff00ff00ff00'), highlight_clipped=int(ev in foreign),
                         auto_bracket=True)
                  for i, ev in enumerate(evs)]
        runs = list(_find_bracket_runs(photos, DEFAULTS))
        assert [[p['ev'] for p in run] for run in runs] == [evs]

    @pytest.mark.parametrize('evs', [[12.0, 13.0, 11.0], [12.5, 13.5, 11.5]])
    def test_a_bright_sky_does_not_join_another_scene_to_the_set_before(self, evs):
        # A bright sky sets highlight_clipped on a well exposed frame too.
        first = [_frame(i, ev, auto_bracket=True) for i, ev in enumerate([10.0, 11.0, 9.0])]
        second = [_frame(3 + i, ev, phash='00ff00ff00ff00ff', highlight_clipped=blown, auto_bracket=True)
                  for i, (ev, blown) in enumerate(zip(evs, (1, 0, 1)))]
        runs = list(_find_bracket_runs(first + second, DEFAULTS))
        assert [[p['ev'] for p in run] for run in runs] == [[10.0, 11.0, 9.0], evs]

    def test_a_brighter_frame_does_not_join_the_blown_one_before_it(self):
        # Only a darker frame is taken on trust after blown ones: this one opens another scene's set.
        photos = [_frame(0, 10.0, highlight_clipped=1, auto_bracket=True)]
        photos += [_frame(1 + i, ev, phash='00ff00ff00ff00ff', auto_bracket=True) for i, ev in enumerate([9.0, 8.0, 7.0])]
        runs = list(_find_bracket_runs(photos, DEFAULTS))
        assert [[p['ev'] for p in run] for run in runs] == [[9.0, 8.0, 7.0]]

    def test_a_plain_shot_before_a_marked_set_does_not_take_the_place_of_a_rung(self):
        photos = [_frame(0, 7.0)] + [_frame(1 + i, ev, auto_bracket=True) for i, ev in enumerate([10.0, 13.0, 7.0])]
        assert list(_find_bracket_runs(photos, DEFAULTS)) == []

    @pytest.mark.parametrize('marked', [(True, True, False), (False, False, True)])
    def test_an_unmarked_neighbour_still_has_to_be_framed_alike(self, marked):
        # The flag vouches for a pair only when both frames carry it.
        shots = [(12.0, 'ff00ff00ff00ff00', 0), (10.0, 'ff00ff00ff00ff00', 0), (8.0, '00ff00ff00ff00ff', 1)]
        photos = [_frame(i, ev, phash=phash, highlight_clipped=blown, auto_bracket=flag)
                  for i, ((ev, phash, blown), flag) in enumerate(zip(shots, marked))]
        assert list(_find_bracket_runs(photos, DEFAULTS)) == []

    def test_an_earlier_set_does_not_vouch_for_a_frame_of_a_later_one(self):
        # Frame 0 is long past: the last frame looks like it, not like its own neighbours.
        photos = [_frame(0, 16.0, auto_bracket=True),
                  _frame(10, 10.0, phash='00ff00ff00ff00ff', auto_bracket=True),
                  _frame(11, 11.0, phash='00ff00ff00ff00ff', auto_bracket=True),
                  _frame(12, 12.0, auto_bracket=True)]
        assert list(_find_bracket_runs(photos, DEFAULTS)) == []


class TestCompensationOffset:
    """Photometric EV and exposure compensation run in opposite directions; the
    stored offset uses the compensation convention because that is the one on
    the camera's own bracket display."""

    def test_a_brighter_frame_reads_positive(self):
        # A lower photometric EV means more light on the sensor.
        assert _compensation_offset(10.0, 8.0) == 2.0

    def test_a_darker_frame_reads_negative(self):
        assert _compensation_offset(10.0, 12.0) == -2.0

    def test_the_base_frame_reads_zero(self):
        assert _compensation_offset(10.0, 10.0) == 0.0


class TestBaseFrame:
    def test_middle_rung_of_an_odd_ladder(self):
        assert _base_frame(_ladder([8.0, 10.0, 12.0]))['ev'] == 10.0

    def test_order_of_capture_does_not_matter(self):
        assert _base_frame(_ladder([12.0, 10.0, 8.0]))['ev'] == 10.0

    def test_base_first_capture_order_bases_on_the_middle_ev(self):
        assert _base_frame(_ladder([9.0, 10.0, 8.0]))['ev'] == 9.0

    def test_clipping_never_moves_an_odd_ladder_off_its_middle_rung(self):
        """The even-ladder tie-break must be a strict generalisation.

        A high-contrast scene is exactly why a bracket gets shot, so the metered
        frame routinely blows an end of the histogram while a flanking rung does
        not. Ranking on clipping first would hand the base to that flanking rung
        and silently re-centre every symmetric set in the library.
        """
        run = [
            _frame(0, 12.0, shadow_clipped=0, highlight_clipped=0),
            _frame(1, 10.0, shadow_clipped=0, highlight_clipped=1),
            _frame(2, 8.0, shadow_clipped=0, highlight_clipped=1),
        ]
        assert _base_frame(run)['ev'] == 10.0

    def test_a_pair_centres_on_the_frame_that_held_the_scene(self):
        """(-3, 0) with the dark frame fired first, as a camera orders an AEB set.

        Position alone chose the higher photometric EV, which is the darker
        frame, so this set came out with offset zero on the -3 rung. Capture
        order would repeat that mistake here, so the clipping evidence has to
        outrank it.
        """
        run = [
            _frame(0, 15.64, shadow_clipped=1, highlight_clipped=0),
            _frame(1, 12.64, shadow_clipped=0, highlight_clipped=0),
        ]
        assert _base_frame(run)['ev'] == 12.64

    def test_a_pair_shot_the_bright_way_centres_on_the_same_frame(self):
        """(0, +3): the blown rung is the bright one, and the base is still the clean one."""
        run = [
            _frame(0, 9.64, shadow_clipped=0, highlight_clipped=1),
            _frame(1, 12.64, shadow_clipped=0, highlight_clipped=0),
        ]
        assert _base_frame(run)['ev'] == 12.64

    def test_an_even_ladder_breaks_its_centre_tie_on_clipping_too(self):
        """Four rungs, so the tie is between the two middle ones -- not the pair case."""
        run = [
            _frame(0, 9.64, shadow_clipped=0, highlight_clipped=1),
            _frame(1, 10.64, shadow_clipped=0, highlight_clipped=1),
            _frame(2, 11.64, shadow_clipped=0, highlight_clipped=0),
            _frame(3, 12.64, shadow_clipped=1, highlight_clipped=0),
        ]
        assert _base_frame(run)['ev'] == 11.64

    def test_an_unmeasured_pair_falls_back_to_capture_order(self):
        # NULL in both columns means the technical pass never saw the frame, not
        # that its histogram is clean, so it must not win the tie on that.
        assert _base_frame(_ladder([15.64, 12.64]))['ev'] == 15.64

    def test_a_pair_that_blew_as_many_ends_falls_back_to_capture_order(self):
        run = [
            _frame(0, 15.64, shadow_clipped=1, highlight_clipped=0),
            _frame(1, 12.64, shadow_clipped=0, highlight_clipped=1),
        ]
        assert _base_frame(run)['ev'] == 15.64


# ---------------------------------------------------------------------------
# End-to-end over a real SQLite database
# ---------------------------------------------------------------------------

_SEED_COLUMNS = ('path', 'filename', 'date_taken', 'camera_model', 'f_stop', 'shutter_speed',
                 'iso', 'phash', 'aggregate', 'burst_group_id', 'is_burst_lead')
_CLIPPED_COLUMNS = _SEED_COLUMNS + ('shadow_clipped', 'highlight_clipped')


def _seed(db_path, rows, columns=_SEED_COLUMNS):
    from db.schema import init_database
    init_database(str(db_path))
    with sqlite3.connect(db_path) as conn:
        conn.executemany(
            f"INSERT INTO photos ({', '.join(columns)}) "
            f"VALUES ({', '.join('?' * len(columns))})", rows)
        conn.commit()


def _labels(db_path):
    """Every column this pass writes, for the whole library, in a stable order."""
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(r) for r in conn.execute(
            "SELECT path, sequence_group_id, sequence_kind, sequence_ev_offset, is_burst_lead "
            "FROM photos ORDER BY path")]


def _config(tmp_path, **sequence_detection):
    cfg = tmp_path / 'cfg.json'
    cfg.write_text(json.dumps({'categories': [], 'sequence_detection': sequence_detection}))
    return str(cfg)


@pytest.fixture
def summary_count(monkeypatch, caplog):
    """One line of the summary a scan of these photos ends with, as its number."""
    import facet
    monkeypatch.setattr('utils.path_cache.cached_resolve', str)

    def count(db, paths, label):
        caplog.clear()
        with caplog.at_level(logging.INFO):
            facet._print_scan_summary(str(db), paths, 0)
        return [int(message.split()[-1]) for message in caplog.messages if message.startswith(label)]
    return count


def _bracket_rows(burst_group_id=1):
    """A 3-frame 1-stop bracket. The over-exposed frame scores highest, so a
    score-picked lead lands on the wrong rung -- exactly the case this fixes."""
    return [
        ('/b0.jpg', 'b0.jpg', '2025:04:15 19:59:05', 'Canon EOS R6', 4.0, '0.005', 100,
         'ff00ff00ff00ff00', 5.0, burst_group_id, 0),
        ('/b1.jpg', 'b1.jpg', '2025:04:15 19:59:06', 'Canon EOS R6', 4.0, '0.01', 100,
         'ff00ff00ff00ff00', 6.0, burst_group_id, 0),
        ('/b2.jpg', 'b2.jpg', '2025:04:15 19:59:07', 'Canon EOS R6', 4.0, '0.02', 100,
         'ff00ff00ff00ff00', 9.0, burst_group_id, 1),
    ]


class TestDetectSequencesEndToEnd:
    def test_labels_a_bracket_and_recentres_the_burst_lead(self, tmp_path):
        db = tmp_path / 'seq.db'
        _seed(db, _bracket_rows())

        result = detect_sequences(str(db))
        assert result == {'sets': 1, 'frames': 3, 'promoted': 1, 'demoted': 0}

        with sqlite3.connect(db) as conn:
            conn.row_factory = sqlite3.Row
            rows = {r['path']: dict(r) for r in conn.execute(
                "SELECT path, sequence_group_id, sequence_kind, sequence_ev_offset, "
                "is_burst_lead FROM photos")}

        assert {r['sequence_kind'] for r in rows.values()} == {'bracket'}
        assert len({r['sequence_group_id'] for r in rows.values()}) == 1
        # Offsets read as exposure compensation, the way a camera labels an AEB
        # set: the 1/200 frame is the dark one and must be negative, the 1/50
        # frame the bright one and positive. Photometric EV runs the other way,
        # and storing that sign badged the darker picture "+1 EV".
        assert rows['/b0.jpg']['sequence_ev_offset'] == pytest.approx(-1.0)
        assert rows['/b1.jpg']['sequence_ev_offset'] == pytest.approx(0.0)
        assert rows['/b2.jpg']['sequence_ev_offset'] == pytest.approx(1.0)
        # The lead moved off the best-scoring frame and onto the base exposure.
        assert rows['/b1.jpg']['is_burst_lead'] == 1
        assert rows['/b0.jpg']['is_burst_lead'] == 0
        assert rows['/b2.jpg']['is_burst_lead'] == 0

    def test_reads_the_auto_bracket_flag_the_scan_stored(self, tmp_path):
        db = tmp_path / 'seq.db'
        # The bright frame is blown: its hash matches nothing, and the scan flagged its highlights.
        rows = _bracket_rows()
        rows[2] = (*rows[2][:7], '0123456789abcdef', *rows[2][8:])
        # (shadow_clipped, highlight_clipped, exposure_mode)
        _seed(db, [(*row, 0, blown, 2) for row, blown in zip(rows, (0, 0, 1))],
              _CLIPPED_COLUMNS + ('exposure_mode',))

        assert detect_sequences(str(db))['frames'] == 3

        # The same frames shot in plain auto exposure: the blown one is not seen to belong.
        with sqlite3.connect(db) as conn:
            conn.execute("UPDATE photos SET exposure_mode = 0")
        assert detect_sequences(str(db))['frames'] == 0

    def test_is_idempotent(self, tmp_path):
        db = tmp_path / 'seq.db'
        _seed(db, _bracket_rows())
        first = detect_sequences(str(db))
        first_labels = _labels(db)
        second = detect_sequences(str(db))
        assert first == second
        # The summary alone cannot see a renumbering: every run numbers the
        # sets anew, so they have to come back with the same ids, the same
        # offsets and the same lead, not merely the same count.
        assert _labels(db) == first_labels

    def test_relabelling_clears_frames_that_no_longer_qualify(self, tmp_path):
        db = tmp_path / 'seq.db'
        _seed(db, _bracket_rows())
        detect_sequences(str(db))
        with sqlite3.connect(db) as conn:
            # Flatten the ladder: every frame now at the same exposure.
            conn.execute("UPDATE photos SET shutter_speed = '0.01'")
            conn.commit()
        assert detect_sequences(str(db))['sets'] == 0
        with sqlite3.connect(db) as conn:
            stale = conn.execute(
                "SELECT COUNT(*) FROM photos WHERE sequence_group_id IS NOT NULL").fetchone()[0]
        assert stale == 0

    def test_relabelling_hands_a_lapsed_bracket_back_to_scoring(self, tmp_path):
        db = tmp_path / 'seq.db'
        _seed(db, _bracket_rows())
        detect_sequences(str(db))
        with sqlite3.connect(db) as conn:
            # Flatten the ladder: the set is no longer a bracket, so the base
            # frame has no claim to lead the burst any more.
            conn.execute("UPDATE photos SET shutter_speed = '0.01'")
            conn.commit()

        result = detect_sequences(str(db))
        assert result['sets'] == 0 and result['demoted'] == 1

        with sqlite3.connect(db) as conn:
            leads = {r[0] for r in conn.execute(
                "SELECT path FROM photos WHERE is_burst_lead = 1")}
        # Back on the highest-scoring frame, where burst scoring had put it --
        # not left on the base exposure a lapsed promotion pointed at.
        assert leads == {'/b2.jpg'}

    def test_a_mixed_burst_is_never_demoted_however_often_the_pass_reruns(self, tmp_path):
        db = tmp_path / 'seq.db'
        mixed = _bracket_rows() + [
            ('/other.jpg', 'other.jpg', '2025:04:15 20:30:00', 'Canon EOS R6', 4.0, '0.01', 100,
             '0f0f0f0f0f0f0f0f', 9.5, 1, 0),
        ]
        _seed(db, mixed)

        results = [detect_sequences(str(db)) for _ in range(3)]

        # The group holds a bracket but is not wholly one, so it is never
        # promoted -- and must therefore never be demoted either. Answering
        # "was this promoted?" with "does it contain a bracket?" moved the lead
        # off the scored frame on the second run and every run after it.
        assert [r['promoted'] for r in results] == [0, 0, 0]
        assert [r['demoted'] for r in results] == [0, 0, 0]
        with sqlite3.connect(db) as conn:
            leads = {r[0] for r in conn.execute(
                "SELECT path FROM photos WHERE is_burst_lead = 1")}
        assert leads == {'/b2.jpg'}

    def test_a_lapsed_bracket_leaves_other_burst_groups_alone(self, tmp_path):
        db = tmp_path / 'seq.db'
        untouched = [
            ('/u0.jpg', 'u0.jpg', '2025:04:16 11:00:00', 'Canon EOS R6', 4.0, '0.01', 100,
             '00ff00ff00ff00ff', 3.0, 2, 0),
            ('/u1.jpg', 'u1.jpg', '2025:04:16 11:00:01', 'Canon EOS R6', 4.0, '0.01', 100,
             '00ff00ff00ff00ff', 2.0, 2, 1),
        ]
        _seed(db, _bracket_rows() + untouched)
        detect_sequences(str(db))
        with sqlite3.connect(db) as conn:
            conn.execute("UPDATE photos SET shutter_speed = '0.01' WHERE burst_group_id = 1")
            conn.commit()

        detect_sequences(str(db))

        with sqlite3.connect(db) as conn:
            leads = {r[0] for r in conn.execute(
                "SELECT path FROM photos WHERE burst_group_id = 2 AND is_burst_lead = 1")}
        # Group 2 never carried a bracket, so nothing about it is rewritten --
        # its lead stays exactly where burst scoring left it, score or not.
        assert leads == {'/u1.jpg'}

    def test_a_burst_mixing_a_bracket_with_other_frames_keeps_its_scored_lead(self, tmp_path):
        db = tmp_path / 'seq.db'
        rows = _bracket_rows() + [
            # A fourth frame in the same burst that is not part of the ladder.
            ('/other.jpg', 'other.jpg', '2025:04:15 19:59:20', 'Canon EOS R6', 4.0, '0.01', 100,
             'ff00ff00ff00ff00', 9.5, 1, 0),
        ]
        _seed(db, rows)
        result = detect_sequences(str(db))
        assert result['sets'] == 1
        assert result['promoted'] == 0
        with sqlite3.connect(db) as conn:
            lead = conn.execute(
                "SELECT path FROM photos WHERE is_burst_lead = 1").fetchall()
        assert [r[0] for r in lead] == ['/b2.jpg']

    @pytest.mark.parametrize('between', [
        pytest.param([], id='right-before-the-bracket'),
        pytest.param([('/odd.jpg', 'odd.jpg', '2025:04:15 19:59:03', 'Canon EOS R6', 4.0, '0.01', 100,
                       '00ff00ff00ff00ff', 6.0, None, 0)], id='an-odd-frame-in-between'),
    ])
    def test_a_bracket_that_shares_a_burst_with_a_photo_stays_in_the_gallery(
            self, tmp_path, summary_count, between):
        db = tmp_path / 'seq.db'
        shot = ('/shot.jpg', 'shot.jpg', '2025:04:15 19:59:01', 'Canon EOS R6', 4.0, '0.01', 100,
                'ff00ff00ff00ff00', 6.0, None, 0)
        rows = [shot, *between, *_bracket_rows(burst_group_id=None)]
        _seed(db, rows)
        process_bursts(str(db), config_path=defaults_path())
        assert detect_sequences(str(db))['sets'] == 1

        with sqlite3.connect(db) as conn:
            bursts = conn.execute(
                "SELECT path, is_burst_lead FROM photos WHERE burst_group_id IS NOT NULL ORDER BY path").fetchall()
            shown = conn.execute(
                f"SELECT path FROM photos WHERE {HIDE_BURSTS_SQL} AND {HIDE_BRACKETS_SQL} ORDER BY path").fetchall()
        # The brightest exposure leads the burst and hide-brackets hides it, so the base stands for them all.
        assert bursts == [('/b0.jpg', 0), ('/b1.jpg', 0), ('/b2.jpg', 1), ('/shot.jpg', 0)]
        assert [path for path, in shown] == ['/b1.jpg', *(row[0] for row in between)]

        # The scan's closing summary counts the photos the toggle hides: the darkest exposure and the shot.
        assert summary_count(db, [row[0] for row in rows], 'Bursts (non-lead') == [2]

    def test_a_bracket_whose_best_frame_leads_the_duplicates_stays_in_the_gallery(self, tmp_path, summary_count):
        db = tmp_path / 'seq.db'
        rows = _bracket_rows(burst_group_id=None)
        _seed(db, rows)
        process_bursts(str(db), config_path=defaults_path())
        detect_sequences(str(db))
        detect_duplicates(str(db), defaults_path())

        with sqlite3.connect(db) as conn:
            duplicates = conn.execute(
                "SELECT path, is_duplicate_lead FROM photos WHERE duplicate_group_id IS NOT NULL ORDER BY path").fetchall()
            shown, hidden = (
                [path for path, in conn.execute(f"SELECT path FROM photos WHERE {where} ORDER BY path")]
                for where in (' AND '.join(build_hide_clauses('1', '1', '1', '1', '1')),
                              ' OR '.join((HIDDEN_BURST_SQL, HIDDEN_DUPLICATE_SQL, HIDDEN_BRACKET_SQL,
                                           HIDDEN_PANORAMA_SQL))))
            burst_leads = conn.execute("SELECT path FROM photos WHERE is_burst_lead = 1").fetchall()
        assert burst_leads == [('/b1.jpg',)], 'the base exposure still leads its burst'
        assert duplicates == [('/b0.jpg', 0), ('/b1.jpg', 0), ('/b2.jpg', 1)]
        assert shown == ['/b1.jpg']
        assert hidden == ['/b0.jpg', '/b2.jpg']
        # The toggle itself hides one: the best frame leads the group and the base is exempt.
        assert summary_count(db, [row[0] for row in rows], 'Duplicates (non-lead') == [1]

    def test_disabled_in_config_writes_nothing(self, tmp_path):
        db = tmp_path / 'seq.db'
        cfg = tmp_path / 'cfg.json'
        cfg.write_text('{"categories": [], "sequence_detection": {"enabled": false}}')
        _seed(db, _bracket_rows())
        assert detect_sequences(str(db), config_path=str(cfg)) is None
        with sqlite3.connect(db) as conn:
            labelled = conn.execute(
                "SELECT COUNT(*) FROM photos WHERE sequence_kind IS NOT NULL").fetchone()[0]
        assert labelled == 0

    def test_photos_without_an_exposure_triplet_are_skipped(self, tmp_path):
        db = tmp_path / 'seq.db'
        _seed(db, [
            ('/n0.jpg', 'n0.jpg', '2025:04:15 19:59:05', 'Canon EOS R6', None, None, None,
             'ff00ff00ff00ff00', 5.0, None, 0),
        ])
        assert detect_sequences(str(db)) is None


class TestTwoFrameBrackets:
    """`min_frames = 2`, the opt-in setting, and why it is not the default.

    Every exposure below is f/8 at ISO 100: 1/800s is three stops under the
    1/100s metered frame, 1/12.5s three over, 1/400s two under.
    """

    def _aeb_pair_dark_first(self):
        """(-3, 0). Sorted by path the dark frame comes first, so capture order
        would re-make the very mistake position-based selection made."""
        return [
            ('/b1_dark.jpg', 'b1_dark.jpg', '2025:04:15 19:59:05', 'Canon EOS R6', 8.0,
             '0.00125', 100, 'ff00ff00ff00ff00', 7.0, 1, 1, 1, 0),
            ('/b2_base.jpg', 'b2_base.jpg', '2025:04:15 19:59:05', 'Canon EOS R6', 8.0,
             '0.01', 100, 'ff00ff00ff00ff00', 5.0, 1, 0, 0, 0),
        ]

    def _aeb_pair_bright_first(self):
        """(0, +3) with the blown rung fired first, a full minute after the other pair."""
        return [
            ('/c1_bright.jpg', 'c1_bright.jpg', '2025:04:15 20:00:05', 'Canon EOS R6', 8.0,
             '0.08', 100, 'ff00ff00ff00ff00', 7.0, 2, 1, 0, 1),
            ('/c2_base.jpg', 'c2_base.jpg', '2025:04:15 20:00:05', 'Canon EOS R6', 8.0,
             '0.01', 100, 'ff00ff00ff00ff00', 5.0, 2, 0, 0, 0),
        ]

    def _truncated_aeb_pair(self):
        """Two adjacent *flanking* rungs of a 3-shot set whose metered frame is gone.

        1/400s and 1/200s: one stop apart, both under-exposed, so this is what is
        left of a (-2, -1, 0) set after the keeper was moved or deleted. Nothing
        stored says which side the missing rung was on.
        """
        return [
            ('/d1_minus2.jpg', 'd1_minus2.jpg', '2025:04:15 19:59:05', 'Canon EOS R6', 8.0,
             '0.0025', 100, 'ff00ff00ff00ff00', 4.0, 4, 1, 1, 0),
            ('/d2_minus1.jpg', 'd2_minus1.jpg', '2025:04:15 19:59:05', 'Canon EOS R6', 8.0,
             '0.005', 100, 'ff00ff00ff00ff00', 5.0, 4, 0, 1, 0),
        ]

    def _corrected_pair(self):
        """Not a bracket: one under-exposed frame, then the same shot dialled two
        stops brighter. Same body, same framing, seconds apart -- every signal the
        stored EXIF carries reads identically to a two-frame AEB set."""
        return [
            ('/x1_wrong.jpg', 'x1_wrong.jpg', '2025:04:15 19:59:05', 'Canon EOS R6', 8.0,
             '0.0025', 100, 'ff00ff00ff00ff00', 4.0, 3, 1, 1, 0),
            ('/x2_right.jpg', 'x2_right.jpg', '2025:04:15 19:59:07', 'Canon EOS R6', 8.0,
             '0.01', 100, 'ff00ff00ff00ff00', 8.0, 3, 0, 0, 0),
        ]

    def test_a_dark_first_pair_centres_on_the_metered_frame(self, tmp_path):
        db = tmp_path / 'seq.db'
        _seed(db, self._aeb_pair_dark_first(), _CLIPPED_COLUMNS)

        result = detect_sequences(str(db), config_path=_config(tmp_path, min_frames=2))
        assert result == {'sets': 1, 'frames': 2, 'promoted': 1, 'demoted': 0}

        rows = {r['path']: r for r in _labels(db)}
        assert rows['/b2_base.jpg']['sequence_ev_offset'] == pytest.approx(0.0)
        assert rows['/b1_dark.jpg']['sequence_ev_offset'] == pytest.approx(-3.0)
        # `hide_brackets` keys on `sequence_ev_offset = 0`, so putting the zero on
        # the dark rung would have shown the -3 frame and hidden the metered one.
        assert rows['/b2_base.jpg']['is_burst_lead'] == 1
        assert rows['/b1_dark.jpg']['is_burst_lead'] == 0

    def test_a_bright_first_pair_centres_on_the_metered_frame(self, tmp_path):
        db = tmp_path / 'seq.db'
        _seed(db, self._aeb_pair_bright_first(), _CLIPPED_COLUMNS)

        assert detect_sequences(str(db), config_path=_config(tmp_path, min_frames=2))['sets'] == 1

        rows = {r['path']: r for r in _labels(db)}
        assert rows['/c2_base.jpg']['sequence_ev_offset'] == pytest.approx(0.0)
        assert rows['/c1_bright.jpg']['sequence_ev_offset'] == pytest.approx(3.0)
        assert rows['/c2_base.jpg']['is_burst_lead'] == 1

    def test_the_shipped_default_leaves_a_two_frame_run_alone(self, tmp_path):
        db = tmp_path / 'seq.db'
        _seed(db, self._corrected_pair(), _CLIPPED_COLUMNS)

        assert detect_sequences(str(db))['sets'] == 0
        assert {r['sequence_kind'] for r in _labels(db)} == {None}

    def test_opting_in_cannot_tell_a_correction_from_a_bracket(self, tmp_path):
        """The first measured reason `min_frames` ships at 3.

        On a pair the monotonic-steps and even-steps tests are both vacuous --
        one step is trivially both -- so all that is left is "two frames, moments
        apart, framed alike, a stop or more apart", which describes a correction
        exactly as well as an AEB set. Nothing else in `photos` separates them:
        the clipping pattern here, one blown frame and one clean, is the same
        pattern a genuine (-3, 0) set leaves.
        """
        db = tmp_path / 'seq.db'
        _seed(db, self._corrected_pair(), _CLIPPED_COLUMNS)

        assert detect_sequences(str(db), config_path=_config(tmp_path, min_frames=2))['sets'] == 1

        rows = {r['path']: r for r in _labels(db)}
        # The clipping tie-break does land the zero on the keeper, so the lead is
        # right by luck. The cost is the label: the rejected frame is now a
        # bracket rung at -2 EV, which `hide_brackets` -- on by default -- hides
        # behind a set the photographer never shot.
        assert rows['/x2_right.jpg']['sequence_ev_offset'] == pytest.approx(0.0)
        assert rows['/x1_wrong.jpg']['sequence_ev_offset'] == pytest.approx(-2.0)

    def test_opting_in_puts_the_zero_on_a_frame_that_was_never_the_base(self, tmp_path):
        """The second, and the one no code can fix.

        Both rungs of a truncated set are flanking frames, so they clip the same
        end and the tie falls to capture order -- stamping offset zero on a frame
        two stops under the exposure the camera actually metered, and reporting
        the other as "+1" when it was "-1". The evidence for the missing rung is
        not in the database, so no rule recovers it; only requiring a third frame
        keeps the set out of the labelled population at all.
        """
        db = tmp_path / 'seq.db'
        _seed(db, self._truncated_aeb_pair(), _CLIPPED_COLUMNS)

        assert detect_sequences(str(db), config_path=_config(tmp_path, min_frames=2))['sets'] == 1

        rows = {r['path']: r for r in _labels(db)}
        assert rows['/d1_minus2.jpg']['sequence_ev_offset'] == pytest.approx(0.0)
        assert rows['/d2_minus1.jpg']['sequence_ev_offset'] == pytest.approx(1.0)

    def test_a_symmetric_triple_is_unchanged_by_the_pair_rule(self, tmp_path):
        """Regression fixture: clipping decides an even ladder's tie and nothing else.

        The metered frame blows its highlights here and the dark rung does not,
        so a rule that ranked on clipping before position would re-centre this
        set onto the -3 rung.
        """
        db = tmp_path / 'seq.db'
        _seed(db, [
            ('/t0.jpg', 't0.jpg', '2025:04:15 19:59:05', 'Canon EOS R6', 8.0, '0.00125', 100,
             'ff00ff00ff00ff00', 5.0, 1, 0, 0, 0),
            ('/t1.jpg', 't1.jpg', '2025:04:15 19:59:06', 'Canon EOS R6', 8.0, '0.01', 100,
             'ff00ff00ff00ff00', 6.0, 1, 0, 0, 1),
            ('/t2.jpg', 't2.jpg', '2025:04:15 19:59:07', 'Canon EOS R6', 8.0, '0.08', 100,
             'ff00ff00ff00ff00', 9.0, 1, 1, 0, 1),
        ], _CLIPPED_COLUMNS)

        assert detect_sequences(str(db), config_path=_config(tmp_path, min_frames=2))['sets'] == 1

        rows = {r['path']: r for r in _labels(db)}
        assert rows['/t0.jpg']['sequence_ev_offset'] == pytest.approx(-3.0)
        assert rows['/t1.jpg']['sequence_ev_offset'] == pytest.approx(0.0)
        assert rows['/t2.jpg']['sequence_ev_offset'] == pytest.approx(3.0)
        assert rows['/t1.jpg']['is_burst_lead'] == 1

    def test_two_frame_sets_are_renumbered_identically_on_a_re_run(self, tmp_path):
        db = tmp_path / 'seq.db'
        _seed(db, self._aeb_pair_dark_first() + self._aeb_pair_bright_first(), _CLIPPED_COLUMNS)
        cfg = _config(tmp_path, min_frames=2)

        first = detect_sequences(str(db), config_path=cfg)
        first_labels = _labels(db)
        second = detect_sequences(str(db), config_path=cfg)

        assert first == second == {'sets': 2, 'frames': 4, 'promoted': 2, 'demoted': 0}
        # Both sets are numbered from 1 within the bracket kind on every run, so
        # the ids have to land on the same members again.
        assert _labels(db) == first_labels


class TestPromoteBracketLeads:
    def test_photos_outside_any_burst_are_left_alone(self, tmp_path):
        db = tmp_path / 'seq.db'
        _seed(db, [
            (p, f, d, c, fs, ss, iso, ph, agg, None, lead)
            for (p, f, d, c, fs, ss, iso, ph, agg, _bg, lead) in _bracket_rows()
        ])
        result = detect_sequences(str(db))
        assert result['sets'] == 1
        assert result['promoted'] == 0
        with sqlite3.connect(db) as conn:
            conn.row_factory = sqlite3.Row
            leads = [r['path'] for r in conn.execute(
                "SELECT path FROM photos WHERE is_burst_lead = 1")]
        assert leads == ['/b2.jpg']


class TestKindScoping:
    """The two sequence passes share these columns but own disjoint rows.

    Before the clear was scoped, `detect_sequences` wiped every labelled row,
    so a bracket run silently deleted the panorama pass's labels -- and a
    panorama run deleted the brackets. Neither pass would ever see it, because
    each re-created its own labels on the way out.
    """

    def _panorama_row(self):
        return ('/p0.jpg', 'p0.jpg', '2025:04:15 20:10:00', 'Canon EOS R6', 8.0, '0.01', 100,
                '0f0f0f0f0f0f0f0f', 7.0, None, 0)

    def test_a_bracket_run_leaves_panorama_labels_alone(self, tmp_path):
        db = tmp_path / 'seq.db'
        _seed(db, _bracket_rows() + [self._panorama_row()])
        with sqlite3.connect(db) as conn:
            conn.execute(
                "UPDATE photos SET sequence_group_id = 1, sequence_kind = 'panorama' "
                "WHERE path = '/p0.jpg'")
            conn.commit()

        detect_sequences(str(db))

        with sqlite3.connect(db) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT sequence_group_id, sequence_kind FROM photos WHERE path = '/p0.jpg'"
            ).fetchone()
        assert row['sequence_kind'] == 'panorama'
        assert row['sequence_group_id'] == 1

    def test_group_ids_are_numbered_within_a_kind_not_across(self, tmp_path):
        """A bracket and a panorama may both be set 1; the pair identifies them."""
        db = tmp_path / 'seq.db'
        _seed(db, _bracket_rows() + [self._panorama_row()])
        with sqlite3.connect(db) as conn:
            conn.execute(
                "UPDATE photos SET sequence_group_id = 1, sequence_kind = 'panorama' "
                "WHERE path = '/p0.jpg'")
            conn.commit()

        detect_sequences(str(db))

        with sqlite3.connect(db) as conn:
            conn.row_factory = sqlite3.Row
            kinds = {r['sequence_kind']: r['sequence_group_id'] for r in conn.execute(
                "SELECT DISTINCT sequence_kind, sequence_group_id FROM photos "
                "WHERE sequence_kind IS NOT NULL")}
        assert kinds == {'bracket': 1, 'panorama': 1}

    def test_a_lapsed_bracket_is_still_cleared(self, tmp_path):
        """Scoping the clear must not stop it clearing rows that no longer qualify."""
        db = tmp_path / 'seq.db'
        _seed(db, _bracket_rows())
        detect_sequences(str(db))
        with sqlite3.connect(db) as conn:
            conn.execute("UPDATE photos SET shutter_speed = '0.005'")
            conn.commit()

        detect_sequences(str(db))

        with sqlite3.connect(db) as conn:
            labelled = conn.execute(
                "SELECT COUNT(*) FROM photos WHERE sequence_kind IS NOT NULL").fetchone()[0]
        assert labelled == 0


class TestBracketOverrides:
    """#162 "mark as bracket": a sticky forced set the detector missed on its own.

    Frames sit 90s+ apart -- past `DEFAULTS['max_gap_seconds']` (3.0) -- so the
    detector never groups them by itself; only the override does.
    """

    def _forced_rows(self):
        return [
            ('/f0.jpg', 'f0.jpg', '2025:04:15 19:59:05', 'Canon EOS R6', 4.0, '0.01', 100,
             'ff00ff00ff00ff00', 5.0, None, 0),
            ('/f1.jpg', 'f1.jpg', '2025:04:15 20:00:35', 'Canon EOS R6', 4.0, '0.005', 100,
             'ff00ff00ff00ff00', 6.0, None, 0),
            ('/f2.jpg', 'f2.jpg', '2025:04:15 20:02:05', 'Canon EOS R6', 4.0, '0.02', 100,
             'ff00ff00ff00ff00', 9.0, None, 0),
        ]

    def test_a_forced_set_the_detector_misses_becomes_one_bracket(self, tmp_path):
        db = tmp_path / 'seq.db'
        _seed(db, self._forced_rows())
        paths = [r[0] for r in self._forced_rows()]
        with sqlite3.connect(db) as conn:
            set_sequence_overrides(conn, paths, 'bracket')
            conn.commit()

        result = detect_sequences(str(db))
        assert result['sets'] == 1
        rows = {r['path']: r for r in _labels(db)}
        assert {r['sequence_kind'] for r in rows.values()} == {'bracket'}
        assert len({r['sequence_group_id'] for r in rows.values()}) == 1
        assert rows['/f0.jpg']['sequence_ev_offset'] == pytest.approx(0.0)
        assert rows['/f1.jpg']['sequence_ev_offset'] == pytest.approx(-1.0)
        assert rows['/f2.jpg']['sequence_ev_offset'] == pytest.approx(1.0)

    def test_it_is_idempotent(self, tmp_path):
        db = tmp_path / 'seq.db'
        _seed(db, self._forced_rows())
        paths = [r[0] for r in self._forced_rows()]
        with sqlite3.connect(db) as conn:
            set_sequence_overrides(conn, paths, 'bracket')
            conn.commit()

        first = detect_sequences(str(db))
        first_labels = _labels(db)
        second = detect_sequences(str(db))

        assert first == second
        assert _labels(db) == first_labels

    def test_pending_becomes_applied(self, tmp_path):
        db = tmp_path / 'seq.db'
        _seed(db, self._forced_rows())
        paths = [r[0] for r in self._forced_rows()]
        with sqlite3.connect(db) as conn:
            set_sequence_overrides(conn, paths, 'bracket')
            conn.commit()
            pending = conn.execute(
                "SELECT COUNT(*) FROM photo_sequence_overrides "
                "WHERE applied_at IS NULL").fetchone()[0]
        assert pending == 3

        detect_sequences(str(db))

        with sqlite3.connect(db) as conn:
            pending = conn.execute(
                "SELECT COUNT(*) FROM photo_sequence_overrides "
                "WHERE applied_at IS NULL").fetchone()[0]
        assert pending == 0

    def test_a_forced_set_displaces_an_overlapping_detected_run(self, tmp_path):
        db = tmp_path / 'seq.db'
        extra = ('/extra.jpg', 'extra.jpg', '2025:04:16 09:00:00', 'Canon EOS R6', 4.0,
                 '0.0025', 100, 'aa00aa00aa00aa00', 3.0, None, 0)
        _seed(db, _bracket_rows() + [extra])
        with sqlite3.connect(db) as conn:
            set_sequence_overrides(conn, ['/b0.jpg', '/b1.jpg', '/extra.jpg'], 'bracket')
            conn.commit()

        result = detect_sequences(str(db))
        assert result['sets'] == 1
        rows = {r['path']: r for r in _labels(db)}
        # The detector's own [b0, b1, b2] run is displaced wholesale -- b2 is
        # unlabelled, not left behind in a stale bracket of its own.
        assert rows['/b2.jpg']['sequence_kind'] is None
        assert {rows['/b0.jpg']['sequence_kind'], rows['/b1.jpg']['sequence_kind'],
                rows['/extra.jpg']['sequence_kind']} == {'bracket'}

    def test_a_forced_set_that_no_longer_qualifies_is_skipped_and_left_pending(self, tmp_path):
        db = tmp_path / 'seq.db'
        _seed(db, self._forced_rows())
        paths = [r[0] for r in self._forced_rows()]
        with sqlite3.connect(db) as conn:
            set_sequence_overrides(conn, paths, 'bracket')
            # EXIF changes after the mark: two members now share one EV.
            conn.execute("UPDATE photos SET shutter_speed = '0.01' WHERE path = '/f1.jpg'")
            conn.commit()

        result = detect_sequences(str(db))
        assert result['sets'] == 0

        with sqlite3.connect(db) as conn:
            labelled = conn.execute(
                "SELECT COUNT(*) FROM photos WHERE sequence_kind IS NOT NULL").fetchone()[0]
            pending = conn.execute(
                "SELECT COUNT(*) FROM photo_sequence_overrides "
                "WHERE applied_at IS NULL").fetchone()[0]
        assert labelled == 0
        # Never partially written, and left pending so a later, fixed run retries it.
        assert pending == 3

    def test_a_forced_set_deleted_down_to_one_survivor_is_skipped(self, tmp_path):
        db = tmp_path / 'seq.db'
        _seed(db, self._forced_rows())
        paths = [r[0] for r in self._forced_rows()]
        with sqlite3.connect(db) as conn:
            set_sequence_overrides(conn, paths, 'bracket')
            conn.execute("DELETE FROM photos WHERE path IN ('/f1.jpg', '/f2.jpg')")
            conn.commit()

        result = detect_sequences(str(db))
        assert result['sets'] == 0

        with sqlite3.connect(db) as conn:
            labelled = conn.execute(
                "SELECT COUNT(*) FROM photos WHERE sequence_kind IS NOT NULL").fetchone()[0]
            pending = conn.execute(
                "SELECT COUNT(*) FROM photo_sequence_overrides "
                "WHERE applied_at IS NULL").fetchone()[0]
        assert labelled == 0
        # #162 review I2: a member missing from `_load_photos` (deleted here)
        # is stamped evaluated along with the rest of its set, rather than left
        # pending forever for a row that will never come back.
        assert pending == 0

    def test_promote_bracket_leads_recentres_a_forced_bracket_same_as_detected(self, tmp_path):
        db = tmp_path / 'seq.db'
        rows = [
            ('/g0.jpg', 'g0.jpg', '2025:04:15 19:59:05', 'Canon EOS R6', 4.0, '0.01', 100,
             'ff00ff00ff00ff00', 5.0, 7, 0),
            ('/g1.jpg', 'g1.jpg', '2025:04:15 20:01:00', 'Canon EOS R6', 4.0, '0.005', 100,
             'ff00ff00ff00ff00', 6.0, 7, 0),
            ('/g2.jpg', 'g2.jpg', '2025:04:15 20:03:00', 'Canon EOS R6', 4.0, '0.02', 100,
             'ff00ff00ff00ff00', 9.0, 7, 1),
        ]
        _seed(db, rows)
        paths = [r[0] for r in rows]
        with sqlite3.connect(db) as conn:
            set_sequence_overrides(conn, paths, 'bracket')
            conn.commit()

        result = detect_sequences(str(db))
        assert result['promoted'] == 1

        with sqlite3.connect(db) as conn:
            leads = {r[0] for r in conn.execute(
                "SELECT path FROM photos WHERE is_burst_lead = 1")}
        # The over-exposed frame (/g2.jpg) scored highest and started as the
        # lead; the base exposure (/g0.jpg) takes it over, exactly as a
        # detected bracket would.
        assert leads == {'/g0.jpg'}

    def test_forced_bracket_clears_a_stale_panorama_lead(self, tmp_path):
        """Five members so "first survivor" and "middle survivor" are distinct
        (see .claude/patterns/test-fixtures.md): the stale lead sits neither at
        the ladder's centre nor at its edge."""
        db = tmp_path / 'seq.db'
        rows = [
            ('/h0.jpg', 'h0.jpg', '2025:04:15 19:59:05', 'Canon EOS R6', 4.0, '0.005', 100,
             'ff00ff00ff00ff00', 5.0, None, 0),
            ('/h1.jpg', 'h1.jpg', '2025:04:15 20:01:00', 'Canon EOS R6', 4.0, '0.0075', 100,
             'ff00ff00ff00ff00', 6.0, None, 0),
            ('/h2.jpg', 'h2.jpg', '2025:04:15 20:03:00', 'Canon EOS R6', 4.0, '0.01', 100,
             'ff00ff00ff00ff00', 7.0, None, 0),
            ('/h3.jpg', 'h3.jpg', '2025:04:15 20:05:00', 'Canon EOS R6', 4.0, '0.0133', 100,
             'ff00ff00ff00ff00', 8.0, None, 0),
            ('/h4.jpg', 'h4.jpg', '2025:04:15 20:07:00', 'Canon EOS R6', 4.0, '0.02', 100,
             'ff00ff00ff00ff00', 9.0, None, 0),
        ]
        _seed(db, rows)
        paths = [r[0] for r in rows]
        with sqlite3.connect(db) as conn:
            # A stale panorama lead from a prior pass, on a middle-ish member.
            conn.execute(
                "UPDATE photos SET sequence_kind = 'panorama', sequence_group_id = 1, "
                "is_sequence_lead = 1 WHERE path = '/h1.jpg'")
            set_sequence_overrides(conn, paths, 'bracket')
            conn.commit()

        detect_sequences(str(db))

        with sqlite3.connect(db) as conn:
            leads = conn.execute(
                "SELECT COUNT(*) FROM photos WHERE path IN ({}) AND is_sequence_lead = 1".format(
                    ','.join('?' * len(paths))), paths).fetchone()[0]
        assert leads == 0

    def test_a_null_kind_suppression_never_blocks_a_detected_bracket(self, tmp_path):
        """#162 review I1: a NULL-kind override means "this is not a panorama",
        not "this is not a bracket". A false HDR panorama the user suppressed
        must still be free to detect as the bracket it actually is."""
        db = tmp_path / 'seq.db'
        _seed(db, _bracket_rows())
        paths = [r[0] for r in _bracket_rows()]
        with sqlite3.connect(db) as conn:
            # A pre-existing, applied NULL-kind suppression on the same frames
            # (e.g. "not a panorama" recorded by the panorama pass's own flow).
            set_sequence_overrides(conn, paths, None)
            conn.execute(
                "UPDATE photo_sequence_overrides SET applied_at = '2025-01-01T00:00:00' "
                "WHERE photo_path IN ({})".format(','.join('?' * len(paths))), paths)
            conn.commit()

        result = detect_sequences(str(db))

        assert result['sets'] == 1
        rows = {r['path']: r for r in _labels(db)}
        assert {r['sequence_kind'] for r in rows.values()} == {'bracket'}
        assert rows['/b0.jpg']['sequence_ev_offset'] == pytest.approx(-1.0)
        assert rows['/b1.jpg']['sequence_ev_offset'] == pytest.approx(0.0)
        assert rows['/b2.jpg']['sequence_ev_offset'] == pytest.approx(1.0)

    def test_a_forced_member_deleted_skips_the_whole_set_not_partially(self, tmp_path):
        """#162 review I2: deleting ONE of three forced members still leaves two
        that, on their own, would pass the ladder gate -- the bug is writing
        that partial pair as a bracket instead of skipping the whole set."""
        db = tmp_path / 'seq.db'
        _seed(db, self._forced_rows())
        paths = [r[0] for r in self._forced_rows()]
        with sqlite3.connect(db) as conn:
            set_sequence_overrides(conn, paths, 'bracket')
            conn.execute("DELETE FROM photos WHERE path = '/f2.jpg'")
            conn.commit()

        result = detect_sequences(str(db))
        assert result['sets'] == 0

        with sqlite3.connect(db) as conn:
            labelled = conn.execute(
                "SELECT COUNT(*) FROM photos WHERE sequence_kind IS NOT NULL").fetchone()[0]
            pending = conn.execute(
                "SELECT COUNT(*) FROM photo_sequence_overrides "
                "WHERE applied_at IS NULL").fetchone()[0]
        # Never partially written as a two-frame bracket...
        assert labelled == 0
        # ...and never left pending forever for a row that will never come back.
        assert pending == 0


# ---------------------------------------------------------------------------
# Step 3 of the post-scan speed work: `_load_photos` reads through
# `idx_date_asc_cover` and the plan never changes the answer
# ---------------------------------------------------------------------------

def _plan_lines(db_path, sql):
    with sqlite3.connect(db_path) as conn:
        return [r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql)]


def _covers(plan):
    return any("COVERING INDEX idx_date_asc_cover" in line for line in plan)


def _analyzed_library(tmp_path, name):
    from db.schema import init_database
    db_path = str(tmp_path / name)
    init_database(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.executemany(
            "INSERT INTO photos (path, filename, date_taken, camera_model, f_stop, "
            "shutter_speed, iso, phash, scanned_at, clip_embedding) VALUES (?,?,?,?,?,?,?,?,?,zeroblob(2500))",
            [(f"/p/{i:04d}.jpg", f"{i:04d}.jpg", f"2024:05:{1 + i % 28:02d} 10:00:00",
              "Canon EOS R6", 4.0, "0.01", 100, f"{i:016x}", "2026-01-01 00:00:00")
             for i in range(300)])
        conn.execute("ANALYZE photos")
        conn.commit()
    return db_path


@pytest.mark.skipif(
    sqlite3.sqlite_version_info < MIN_COVERING_SQLITE,
    reason=f"SQLite {sqlite3.sqlite_version} is older than {MIN_COVERING_SQLITE}: "
           "idx_date_asc_cover is not planned as covering")
def test_load_photos_sql_is_an_index_only_read_with_no_sorter(tmp_path):
    db_path = _analyzed_library(tmp_path, "plan.db")

    plan = _plan_lines(db_path, _LOAD_PHOTOS_SQL)
    assert _covers(plan), plan
    assert not any("TEMP B-TREE" in line for line in plan), plan

    # Control, and the stated fault: the same index without `phash` (a column the
    # statement names) can no longer answer the read, so the assertion above flips.
    cols = ", ".join(c for c in IDX_DATE_ASC_COVER if c != "phash")
    with sqlite3.connect(db_path) as conn:
        conn.execute("DROP INDEX idx_date_asc_cover")
        conn.execute(f"CREATE INDEX idx_date_asc_cover ON photos({cols})")
        conn.execute("ANALYZE photos")
        conn.commit()
    degraded = _plan_lines(db_path, _LOAD_PHOTOS_SQL)
    assert not _covers(degraded), degraded


@pytest.mark.skipif(
    sqlite3.sqlite_version_info < MIN_COVERING_SQLITE,
    reason=f"SQLite {sqlite3.sqlite_version} is older than {MIN_COVERING_SQLITE}")
def test_auto_bracket_paths_sql_is_an_index_only_read(tmp_path):
    db_path = _analyzed_library(tmp_path, "flag.db")
    plan = _plan_lines(db_path, _AUTO_BRACKET_PATHS_SQL.replace('?', '2'))
    assert any("COVERING INDEX idx_exposure_mode" in line for line in plan), plan


def _parity_rows():
    """Brackets of 3 and 5 frames, two brackets whose frames share a timestamp (the
    `path` tie-break decides their order), a burst, singles, a photo with no date,
    one with no exposure triplet, and a panorama-labelled row that must survive."""
    rows = []

    def add(path, taken, f_stop, shutter, phash='ff00ff00ff00ff00', burst=None, lead=0, agg=5.0):
        rows.append((path, path.lstrip('/'), taken, 'Canon EOS R6', f_stop, shutter, 100,
                     phash, agg, burst, lead))

    for i, (shutter, agg, lead) in enumerate([('0.005', 5.0, 0), ('0.01', 6.0, 0), ('0.02', 9.0, 1)]):
        add(f'/a{i}.jpg', f'2025:04:15 19:59:{5 + i:02d}', 4.0, shutter, burst=1, lead=lead, agg=agg)
    for i, shutter in enumerate(['0.002', '0.004', '0.008', '0.016', '0.032']):
        add(f'/b{i}.jpg', f'2025:04:15 20:30:{i:02d}', 5.6, shutter, phash='0f0f0f0f0f0f0f0f')
    # Four-rung ladders whose two middle frames (`x1`, `x2`) share a timestamp, so the
    # `path` tie-break decides which of them the run chain sees first, and that changes
    # the answer: the pHashes are laid out so that x1-then-x2 chains all four frames
    # (every step <= 6 bits) while x2-then-x1 breaks at the last step (12 bits > 10) and
    # leaves a three-frame set. Set `c` is inserted in descending path order and set `d`
    # in ascending order, so whichever way a plan walks the ties (rowid ascending or
    # descending), one of the two sets would come out as the three-frame one.
    base, near, far = 0x0, 0x3F, 0xFFF
    for prefix, minute, inserted in (('c', 0, ('x2', 'x1')), ('d', 10, ('x1', 'x2'))):
        frames = {
            'x0': (f'2025:04:15 21:{minute:02d}:00', '0.01', base),
            'x1': (f'2025:04:15 21:{minute:02d}:01', '0.02', base),
            'x2': (f'2025:04:15 21:{minute:02d}:01', '0.04', near),
            'x3': (f'2025:04:15 21:{minute:02d}:02', '0.08', far),
        }
        for key in ('x0', *inserted, 'x3'):
            taken, shutter, phash = frames[key]
            add(f'/{prefix}_{key}.jpg', taken, 8.0, shutter, phash=f'{phash:016x}')
    for i in range(6):
        add(f'/s{i}.jpg', f'2025:04:16 09:{i * 7:02d}:00', 4.0, '0.01',
            phash=f'{(i + 1) * 0x1111111111111111 & 0xFFFFFFFFFFFFFFFF:016x}')
    add('/nodate.jpg', None, 4.0, '0.01')
    rows.append(('/noev.jpg', 'noev.jpg', '2025:04:16 10:00:00', 'Canon EOS R6', None, None, None,
                 'ff00ff00ff00ff00', 5.0, None, 0))
    add('/pano.jpg', '2025:04:17 08:00:00', 8.0, '0.01')
    return rows


_PARITY_COLUMNS = ("path, sequence_group_id, sequence_kind, sequence_ev_offset, "
                   "is_sequence_lead, burst_group_id, is_burst_lead")


def _run_parity_library(tmp_path, name, drop_indexes):
    db = tmp_path / name
    _seed(db, _parity_rows())
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE photos SET sequence_group_id = 7, sequence_kind = 'panorama' "
                     "WHERE path = '/pano.jpg'")
        if drop_indexes:
            conn.execute("DROP INDEX idx_post_scan")
            conn.execute("DROP INDEX idx_date_asc_cover")
        conn.commit()
    result = detect_sequences(str(db))
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
        rows = [dict(r) for r in conn.execute(
            f"SELECT {_PARITY_COLUMNS} FROM photos ORDER BY path")]
    return result, rows, names


def test_dropping_the_covering_indexes_changes_the_plan_never_the_answer(tmp_path):
    with_idx, rows_with, names_with = _run_parity_library(tmp_path, "with.db", drop_indexes=False)
    without, rows_without, names_without = _run_parity_library(tmp_path, "without.db", drop_indexes=True)

    assert {"idx_post_scan", "idx_date_asc_cover"} <= names_with
    assert not {"idx_post_scan", "idx_date_asc_cover"} & names_without
    # The fixture must actually bite: four sets, and the panorama row left alone.
    assert with_idx['sets'] == 4 and with_idx['frames'] == 3 + 5 + 4 + 4
    assert any(r['sequence_kind'] == 'panorama' and r['sequence_group_id'] == 7 for r in rows_with)
    assert with_idx == without
    assert rows_with == rows_without


def test_brackets_stream_past_a_run_without_reading_the_whole_library(tmp_path):
    from utils.sequence import _load_photos

    db = tmp_path / 'stream.db'
    _seed(db, _parity_rows())
    with sqlite3.connect(db) as conn:
        seen = []

        def track(cursor, row):
            seen.append(row[0])
            return sqlite3.Row(cursor, row)

        conn.row_factory = track
        first = next(_find_bracket_runs(_load_photos(conn), DEFAULTS))
        assert [photo['path'] for photo in first] == ['/a0.jpg', '/a1.jpg', '/a2.jpg']
        assert seen == ['/a0.jpg', '/a1.jpg', '/a2.jpg', '/b0.jpg']


def test_bracket_leads_are_chosen_and_updated_in_batches(tmp_path):
    from utils.sequence import _promote_bracket_leads

    db = tmp_path / 'leads.db'
    # Cross a batch boundary for both promoted and lapsed groups. Reverse the
    # path order relative to capture order to make a scored tie observable.
    # Every group starts led by a frame it must not end on, so both the promote
    # and the lapse write are observed.
    groups = 1006
    rows = [(f'/{g}/{2 - i}.jpg', *row[1:8], 6.0, g, int(i == (2 if g % 2 else 0)))
            for g in range(groups) for i, row in enumerate(_bracket_rows(g))]
    _seed(db, rows)
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("UPDATE photos SET sequence_kind = 'bracket', sequence_group_id = burst_group_id, "
                     "sequence_ev_offset = CASE WHEN shutter_speed = '0.005' THEN 1 ELSE 0 END "
                     "WHERE burst_group_id % 2 = 0")
        # On tied offsets prefer the smaller path; on tied scores prefer the
        # earlier frame. Only the personal score separates the last group.
        conn.execute("INSERT INTO learned_scores (photo_path, learned_score) VALUES (?, 10)", (f'/{groups - 1}/1.jpg',))
        statements = set()
        conn.set_trace_callback(statements.add)
        assert _promote_bracket_leads(conn, set(range(groups))) == (groups // 2, groups // 2)
        conn.set_trace_callback(None)
        assert {row[0] for row in conn.execute("SELECT path FROM photos WHERE is_burst_lead = 1")} == {
            f'/{g}/{1 if g == groups - 1 else 2 if g % 2 else 0}.jpg' for g in range(groups)}
        # SQLite reports the outer UPDATE again for every triggered row.
        assert sum(s.startswith('SELECT') for s in statements) < 20
        assert sum(s.startswith('UPDATE') for s in statements) < 20

        changes = conn.total_changes
        _promote_bracket_leads(conn, set(range(groups)))
        assert conn.total_changes == changes


def test_a_lapsed_bracket_is_not_led_by_a_hidden_duplicate(tmp_path):
    from utils.sequence import _promote_bracket_leads

    db = tmp_path / 'lapsed.db'
    _seed(db, _bracket_rows())
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("UPDATE photos SET duplicate_group_id = 1, is_duplicate_lead = (path = '/b0.jpg') WHERE path != '/b1.jpg'")
        _promote_bracket_leads(conn, {1})
        assert [row['path'] for row in conn.execute("SELECT path FROM photos WHERE is_burst_lead = 1")] == ['/b0.jpg']


def test_a_lapsed_bracket_is_not_led_by_a_rejected_frame(tmp_path):
    from utils.sequence import _promote_bracket_leads

    db = tmp_path / 'lapsed.db'
    _seed(db, _bracket_rows())
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("UPDATE photos SET is_rejected = (path != '/b0.jpg')")
        _promote_bracket_leads(conn, {1})
        assert [row['path'] for row in conn.execute("SELECT path FROM photos WHERE is_burst_lead = 1")] == ['/b0.jpg']


@pytest.mark.parametrize('accounts', [False, True], ids=['one user', 'accounts'], indirect=True)
def test_a_lapsed_bracket_is_led_by_the_frame_kept_in_culling(tmp_path, accounts):
    from utils.sequence import _promote_bracket_leads

    db = tmp_path / 'lapsed.db'
    _seed(db, _bracket_rows())
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        by_an_account, by_the_one_user = ('/b2.jpg', '/b1.jpg') if accounts else ('/b1.jpg', '/b2.jpg')
        conn.execute("INSERT INTO user_preferences (user_id, is_kept, photo_path) VALUES ('alice', 1, ?)", (by_an_account,))
        conn.execute("UPDATE photos SET is_kept = 1 WHERE path = ?", (by_the_one_user,))
        _promote_bracket_leads(conn, {1})
        assert [row['path'] for row in conn.execute("SELECT path FROM photos WHERE is_burst_lead = 1")] == ['/b2.jpg']


def test_a_disqualified_ladder_releases_frames_but_does_not_start_a_new_tail(monkeypatch):
    import utils.sequence as module

    lengths = []
    check = module._is_bracket

    def track(run, settings):
        lengths.append(len(run))
        return check(run, settings)

    monkeypatch.setattr(module, '_is_bracket', track)
    photos = _ladder([7, 8] * 100 + [9, 10])
    photos.extend(_frame(300 + i, ev) for i, ev in enumerate([7, 8, 9]))
    assert list(_find_bracket_runs(photos, DEFAULTS)) == [photos[-3:]]
    assert max(lengths) <= 3


@pytest.mark.parametrize('kind,replacement', [('bracket', 'panorama'), ('panorama', 'bracket')])
def test_override_replacement_cannot_be_stamped_by_the_previous_pass(tmp_path, monkeypatch, kind, replacement):
    from utils import panorama, sequence

    module, detect = (sequence, detect_sequences) if kind == 'bracket' else (panorama, panorama.detect_panoramas)
    db = tmp_path / 'corrections.db'
    rows = _bracket_rows()
    _seed(db, rows)
    paths = [r[0] for r in rows]
    original = module.load_overrides
    with sqlite3.connect(db, timeout=0) as writer:
        set_sequence_overrides(writer, paths, kind)
        writer.commit()

        def replace_after_lookup(conn):
            forced = original(conn)
            with pytest.raises(sqlite3.OperationalError, match='locked'):
                set_sequence_overrides(writer, paths, replacement)
            writer.rollback()
            return forced

        monkeypatch.setattr(module, 'load_overrides', replace_after_lookup)
        assert detect(str(db))['sets'] == 1
        assert writer.execute('SELECT COUNT(applied_at) FROM photo_sequence_overrides').fetchone()[0] == 3
        set_sequence_overrides(writer, paths, replacement)
        writer.commit()
        assert writer.execute("SELECT COUNT(*) FROM photo_sequence_overrides WHERE "
                              "sequence_kind = ? AND applied_at IS NULL", (replacement,)).fetchone()[0] == 3
