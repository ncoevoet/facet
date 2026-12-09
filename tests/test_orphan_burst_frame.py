"""A burst frame left as the only one the burst feed would count joins Similar.

Covers the physical path (single- and multi-user) and the logical RAW+JPEG path.
"""
import itertools
import sqlite3
import struct

import pytest

from api import config
from db.schema import init_database

BLOB = struct.pack('3f', 1.0, 0.0, 0.0)
GID = 7


def _db(tmp_path, frames, name='orphan.db'):
    """``frames``: (path, is_burst_lead, is_rejected, sequence_kind, burst_reviewed), one burst, plus an anchor."""
    path = str(tmp_path / name)
    init_database(path)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    for second, (p, lead, rejected, kind, reviewed) in enumerate(frames):
        conn.execute(
            "INSERT INTO photos (path, filename, date_taken, aggregate, aesthetic, tech_sharpness, burst_group_id, "
            "is_burst_lead, is_rejected, sequence_kind, sequence_group_id, sequence_ev_offset, burst_reviewed, "
            "category, clip_embedding) VALUES (?, ?, ?, 5.0, 5.0, 5.0, ?, ?, ?, ?, ?, ?, ?, 'default', ?)",
            (p, p.lstrip('/'), f"2026:12:01 10:00:{second:02d}", GID, lead, rejected, kind,
             1 if kind else None, 0.0 if kind == 'bracket' else None, reviewed, BLOB))
    conn.execute("INSERT INTO photos (path, filename, date_taken, aggregate, category, clip_embedding) "
                 "VALUES ('/elsewhere.jpg', 'elsewhere.jpg', '2026:12:01 11:00:00', 5.0, 'default', ?)", (BLOB,))
    conn.commit()
    return conn


def _feeds(conn, exclude_rejected, user_id=None, vis=("1=1", [])):
    from api.routers.burst_culling import _count_unreviewed_similar_groups, _query_burst_groups
    groups, total, _ = _query_burst_groups(conn, vis[0], vis[1], exclude_rejected=exclude_rejected, user_id=user_id)
    in_burst = {p['path'] for g in groups for p in g['photos']}
    _, similar = _count_unreviewed_similar_groups(
        conn, 0.9, user_id, seed=1, exclude_rejected=exclude_rejected, use_cache=False)
    in_similar = {p for g in similar for p in g['paths']} - {'/elsewhere.jpg'}
    return in_burst, in_similar


def test_the_last_unrejected_frame_of_a_plain_burst_is_a_similar_candidate(tmp_path):
    """The reviewer's case: the lead was rejected outside a burst confirm."""
    from api.routers.burst_culling import _count_unreviewed_burst_groups
    conn = _db(tmp_path, [('/a.jpg', 0, 0, None, 0), ('/b.jpg', 1, 1, None, 0)])
    assert _count_unreviewed_burst_groups(conn, "1=1", [], exclude_rejected=True) == 0
    assert _feeds(conn, True) == (set(), {'/a.jpg'})


def test_with_rejected_photos_shown_the_frame_stays_in_its_burst(tmp_path):
    conn = _db(tmp_path, [('/a.jpg', 0, 0, None, 0), ('/b.jpg', 1, 1, None, 0)])
    assert _feeds(conn, False) == ({'/a.jpg', '/b.jpg'}, {'/b.jpg'})


def test_two_unrejected_frames_keep_their_burst_group(tmp_path):
    """The positive control: only a frame left alone is freed."""
    conn = _db(tmp_path, [('/a.jpg', 0, 0, None, 0), ('/c.jpg', 0, 0, None, 0), ('/b.jpg', 1, 1, None, 0)])
    assert _feeds(conn, True) == ({'/a.jpg', '/c.jpg'}, set())


def test_a_mate_the_burst_feed_already_reviewed_does_not_hold_the_frame(tmp_path):
    """A burst confirmed in an album leaves its out-of-album frame alone with the reviewed keeper."""
    conn = _db(tmp_path, [('/a.jpg', 0, 0, None, 0), ('/k.jpg', 1, 0, None, 1)])
    assert _feeds(conn, True) == (set(), {'/a.jpg', '/k.jpg'})


def test_a_rejected_mate_is_not_itself_freed_into_similar(tmp_path):
    """Only the frame left counting is a candidate: a rejected non-lead must not bridge components."""
    from api.similarity_groups import compute_similarity_groups
    conn = _db(tmp_path, [('/a.jpg', 0, 0, None, 0), ('/c.jpg', 0, 1, None, 0), ('/b.jpg', 1, 1, None, 0)])
    groups = compute_similarity_groups(conn, threshold=0.9, use_cache=False, exclude_rejected=True)
    assert [set(g['paths']) for g in groups] == [{'/a.jpg', '/b.jpg', '/elsewhere.jpg'}]


def test_a_lead_rejected_by_this_user_frees_the_frame_in_multi_user_mode(tmp_path, monkeypatch):
    """Only the caller's own rejections count; photos.is_rejected is nobody's in multi-user mode."""
    from api.db_helpers import get_visibility_clause
    monkeypatch.setitem(config._FULL_CONFIG, 'users', {'u1': {'directories': ['/']}, 'u2': {'directories': ['/']}})
    conn = _db(tmp_path, [('/a.jpg', 0, 0, None, 0), ('/b.jpg', 1, 1, None, 0)])
    conn.execute("INSERT INTO user_preferences (user_id, photo_path, is_rejected) VALUES ('u1', '/b.jpg', 1)")
    conn.commit()
    assert _feeds(conn, True, 'u1', get_visibility_clause('u1')) == (set(), {'/a.jpg'})
    assert _feeds(conn, True, 'u2', get_visibility_clause('u2')) == ({'/a.jpg', '/b.jpg'}, {'/b.jpg'})


def test_a_mate_this_user_cannot_see_keeps_the_frame_out_of_similar(tmp_path, monkeypatch):
    # Known limit, kept for speed: the lone-frame pass does not test visibility (a path read per
    # burst frame in multi-user mode), so a mate in another user's folder still counts. The frame
    # is then in no feed, never in two.
    from api.db_helpers import get_visibility_clause
    monkeypatch.setitem(config._FULL_CONFIG, 'users', {'u1': {'directories': ['/mine']}})
    conn = _db(tmp_path, [('/mine/a.jpg', 0, 0, None, 0), ('/theirs/b.jpg', 1, 0, None, 0)])
    conn.execute("UPDATE photos SET path = '/mine/elsewhere.jpg' WHERE path = '/elsewhere.jpg'")
    conn.commit()
    from api.routers.burst_culling import _count_unreviewed_similar_groups, _query_burst_groups
    vis = get_visibility_clause('u1')
    groups, _, _ = _query_burst_groups(conn, vis[0], vis[1], exclude_rejected=True, user_id='u1')
    assert groups == []
    _, similar = _count_unreviewed_similar_groups(conn, 0.9, 'u1', seed=1, exclude_rejected=True, use_cache=False)
    assert similar == []


# Every combination of a three-frame burst: each frame is a lead or not, rejected or not,
# a bracket frame or not. The burst feed and the similar candidates must between them
# offer every frame the feed would count, and a non-lead in only one of them.
_FRAME = list(itertools.product((0, 1), (None, 'bracket')))  # (rejected, kind)


@pytest.mark.parametrize("exclude_rejected", [True, False])
@pytest.mark.parametrize("states", list(itertools.product(_FRAME, repeat=3)),
                         ids=lambda s: '-'.join(f"{'R' if r else 'u'}{'K' if k else 'o'}" for r, k in s))
def test_every_counted_frame_is_offered_once(tmp_path, states, exclude_rejected):
    frames = [(f'/f{i}.jpg', int(i == 0), rejected, kind, 0) for i, (rejected, kind) in enumerate(states)]
    conn = _db(tmp_path, frames)
    in_burst, in_similar = _feeds(conn, exclude_rejected)
    for path, lead, rejected, kind, _ in frames:
        counted = kind is None and not (exclude_rejected and rejected)
        if not counted:
            assert path not in in_burst and (path not in in_similar or (lead and not exclude_rejected)), path
            continue
        assert path in in_burst or path in in_similar, (path, in_burst, in_similar)
        if not lead:
            assert not (path in in_burst and path in in_similar), path


# --- logical RAW+JPEG ---------------------------------------------------------------------

@pytest.fixture
def catalog(tmp_path, monkeypatch):
    from db import logical_assets, logical_review
    monkeypatch.setitem(config._FULL_CONFIG, 'users', {})
    database = tmp_path / 'feed.db'
    init_database(str(database))
    conn = sqlite3.connect(database)
    conn.row_factory = sqlite3.Row
    jpg, raw, other, elsewhere = [str(tmp_path / n) for n in ('pair.jpg', 'pair.CR2', 'other.jpg', 'elsewhere.jpg')]
    conn.executemany(
        'INSERT INTO photos(path,filename,aggregate,burst_group_id,is_burst_lead,date_taken,is_rejected,is_kept,'
        'star_rating,is_favorite,clip_embedding) VALUES (?,?,?,?,?,?,0,0,0,0,?)',
        [(jpg, 'pair.jpg', 9, 1, 1, '2026:10:01 10:00:00', BLOB), (raw, 'pair.CR2', 3, 1, 1, '2026:10:01 10:00:00', BLOB),
         (other, 'other.jpg', 7, 1, 0, '2026:10:01 10:00:01', BLOB),
         (elsewhere, 'elsewhere.jpg', 5, None, 0, '2026:10:01 11:00:00', BLOB)])
    key = logical_assets.create(conn, [jpg, raw], raw, visibility_sql='1=1')
    logical_review.seed(conn, key, jpg, 1, visibility_sql='1=1')
    conn.commit()
    yield conn, key, raw, other, elsewhere
    conn.close()


def test_logical_frame_whose_only_mate_is_a_rejected_pair_lead_is_a_similar_candidate(catalog):
    """The pair leads the burst and its shared decision is Reject: no set frame is involved."""
    from api.routers.burst_culling import _count_unreviewed_burst_groups, _count_unreviewed_similar_groups
    conn, key, raw, other, elsewhere = catalog
    conn.execute("INSERT INTO logical_review_fields VALUES (?, '', 'decision', 2, 'user')", (key,))
    conn.commit()
    assert _count_unreviewed_burst_groups(conn, '1=1', [], exclude_rejected=True) == 0
    _, groups = _count_unreviewed_similar_groups(conn, 0.9, None, seed=1, exclude_rejected=True, use_cache=False)
    assert [set(g['paths']) for g in groups] == [{other, elsewhere}]


def test_logical_pair_whose_only_mate_is_rejected_is_a_similar_candidate_without_a_set(catalog):
    from api.routers.burst_culling import _count_unreviewed_similar_groups
    conn, key, raw, other, elsewhere = catalog
    conn.execute('UPDATE photos SET is_burst_lead = 1 - is_burst_lead WHERE burst_group_id = 1')
    conn.execute('UPDATE photos SET is_rejected = 1 WHERE path = ?', (other,))
    conn.commit()
    _, groups = _count_unreviewed_similar_groups(conn, 0.9, None, seed=1, exclude_rejected=True, use_cache=False)
    assert [set(g['paths']) for g in groups] == [{raw, elsewhere}]


def test_an_album_holding_one_frame_of_a_burst_offers_it_in_similar(tmp_path):
    """The album-scoped burst feed counts album members only, so the frame's out-of-album lead does not hold it."""
    from api.routers.burst_culling import _count_unreviewed_similar_groups, _query_burst_groups
    conn = _db(tmp_path, [('/a.jpg', 0, 0, None, 0), ('/b.jpg', 1, 0, None, 0)])
    conn.execute("INSERT INTO albums (id, name) VALUES (5, 'Picks')")
    conn.executemany("INSERT INTO album_photos (album_id, photo_path) VALUES (5, ?)", [('/a.jpg',), ('/elsewhere.jpg',)])
    conn.commit()
    for exclude_rejected in (True, False):
        groups, _, _ = _query_burst_groups(conn, "1=1", [], exclude_rejected=exclude_rejected, album_id=5)
        assert groups == []
        _, similar = _count_unreviewed_similar_groups(
            conn, 0.9, None, seed=1, exclude_rejected=exclude_rejected, album_id=5, use_cache=False)
        assert [set(g['paths']) for g in similar] == [{'/a.jpg', '/elsewhere.jpg'}]


def test_a_capture_window_holding_one_unrejected_frame_offers_it_in_similar(tmp_path):
    """With rejected photos hidden the physical burst feed counts in-window frames only."""
    from api.routers.burst_culling import _count_unreviewed_similar_groups, _query_burst_groups
    conn = _db(tmp_path, [('/a.jpg', 0, 0, None, 0), ('/b.jpg', 1, 0, None, 0)])
    conn.execute("UPDATE photos SET date_taken = '2026:12:01 11:00:01' WHERE path = '/a.jpg'")
    conn.commit()
    window = dict(date_from='2026:12:01 10:30:00', date_to='2026:12:01 12:00:00')
    groups, _, _ = _query_burst_groups(conn, "1=1", [], exclude_rejected=True, **window)
    assert groups == []
    _, similar = _count_unreviewed_similar_groups(conn, 0.9, None, seed=1, exclude_rejected=True,
                                                  use_cache=False, **window)
    assert [set(g['paths']) for g in similar] == [{'/a.jpg', '/elsewhere.jpg'}]
