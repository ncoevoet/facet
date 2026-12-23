"""Old composition pattern names are replaced in photos and smart album rules together (``db.pattern_names``)."""

import json
import sqlite3

import pytest

from db import pattern_names, thumbnails
from db.pattern_names import RENAMED_PATTERNS
from models.composition_patterns import COMPOSITION_PATTERNS
from tests._released_library import PHOTOS, connect, make_released_library, photo_path

OLD = [*RENAMED_PATTERNS, 'surround', 'quarter', 'cross', 'rule_of_thirds', None]
RULES = [json.dumps({'composition_pattern': old, 'min_iso': '100'}) for old in RENAMED_PATTERNS]
OTHER_RULES = [json.dumps({'composition_pattern': 'cross'}), json.dumps({'tag': 'horizontal'}), 'not json', None]


def _write_old_names(db):
    with connect(db) as conn:
        for i in range(1, PHOTOS + 1):
            conn.execute('UPDATE photos SET composition_pattern = ? WHERE path = ?', (OLD[i % len(OLD)], photo_path(i)))
        conn.execute('DELETE FROM albums')
        conn.executemany("INSERT INTO albums (name, is_smart, smart_filter_json) VALUES ('a', 1, ?)",
                         [(rule,) for rule in RULES + OTHER_RULES])
        conn.execute("INSERT OR REPLACE INTO stats_cache (key, value, updated_at) VALUES ('composition_patterns', '[]', 0)")


def _assert_renamed(db):
    with sqlite3.connect(db) as conn:
        names = [row[0] for row in conn.execute('SELECT composition_pattern FROM photos ORDER BY path')]
        rules = [row[0] for row in conn.execute('SELECT smart_filter_json FROM albums ORDER BY id')]
        assert not conn.execute("SELECT 1 FROM stats_cache WHERE key = 'composition_patterns'").fetchone()
    old = [OLD[i % len(OLD)] for i in range(1, PHOTOS + 1)]
    assert names == [RENAMED_PATTERNS.get(name, name) for name in old]
    assert [json.loads(rule) for rule in rules[:4]] == [
        {'composition_pattern': new, 'min_iso': '100'} for new in RENAMED_PATTERNS.values()]
    assert rules[4:] == OTHER_RULES
    assert not thumbnails.upgrade_pending_at(db)


@pytest.fixture()
def library(tmp_path):
    db = tmp_path / 'library.db'
    make_released_library(db)
    _write_old_names(db)
    return db


def test_no_new_name_repeats_an_old_one():
    """An old row is recognised by its name alone."""
    assert not set(RENAMED_PATTERNS) & set(COMPOSITION_PATTERNS)
    assert set(RENAMED_PATTERNS.values()) <= set(COMPOSITION_PATTERNS)


def test_renaming_again_changes_none_of_the_names_in_use(library):
    queries = 'SELECT composition_pattern FROM photos', 'SELECT smart_filter_json FROM albums'
    thumbnails.upgrade_library(library)
    with connect(library) as conn:
        for i in range(1, PHOTOS + 1):
            conn.execute('UPDATE photos SET composition_pattern = ? WHERE path = ?',
                         (COMPOSITION_PATTERNS[i % len(COMPOSITION_PATTERNS)], photo_path(i)))
        conn.execute("UPDATE photos SET composition_pattern = 'unknown' WHERE path = ?", (photo_path(1),))
        conn.execute('UPDATE albums SET smart_filter_json = ? WHERE id = (SELECT MIN(id) FROM albums)',
                     (json.dumps({'composition_pattern': 'left_right'}),))
        stored = [conn.execute(query).fetchall() for query in queries]
        assert not pattern_names.rename_pending(conn)
        assert pattern_names.rename_patterns(conn, lambda: False, lambda share: None)
        assert stored == [conn.execute(query).fetchall() for query in queries]


def test_the_upgrade_of_a_released_library_renames_photos_while_it_copies_them(library, monkeypatch):
    monkeypatch.setattr(pattern_names, '_BATCH_PHOTOS', 0)  # the second way would rename nothing
    assert thumbnails.upgrade_library(library)
    _assert_renamed(library)


def test_old_names_written_after_the_upgrade_are_replaced_and_a_stop_loses_nothing(library, monkeypatch):
    monkeypatch.setattr(pattern_names, '_BATCH_PHOTOS', 3)
    thumbnails.upgrade_library(library)
    _write_old_names(library)
    with pytest.raises(thumbnails.ThumbnailMoveError, match='python database.py --db'):
        thumbnails.require_moved(library)

    answers = iter([False, True])
    assert not thumbnails.upgrade_library(library, should_stop=lambda: next(answers))
    with sqlite3.connect(library) as conn:
        left = conn.execute("SELECT COUNT(*) FROM photos WHERE composition_pattern IN ('global', 'horizontal', "
                            "'vertical', 'triangular')").fetchone()[0]
    assert left == sum(OLD[i % len(OLD)] in RENAMED_PATTERNS for i in range(1, PHOTOS + 1)) - 3
    assert thumbnails.upgrade_pending_at(library)

    shares = []
    assert thumbnails.upgrade_library(library, on_progress=shares.append)
    assert shares == sorted(shares) and shares[-1] == 1
    _assert_renamed(library)


def test_a_rule_alone_is_enough_to_ask_for_the_upgrade(library):
    thumbnails.upgrade_library(library)
    with connect(library) as conn:
        conn.execute("UPDATE albums SET smart_filter_json = ? WHERE id = (SELECT MIN(id) FROM albums)", (RULES[0],))
    assert thumbnails.upgrade_pending_at(library)
    thumbnails.upgrade_library(library)
    _assert_renamed(library)


def test_a_library_without_the_index_is_not_read_through(library):
    thumbnails.upgrade_library(library)
    with connect(library) as conn:
        conn.execute("UPDATE photos SET composition_pattern = 'global'")
        conn.execute('DROP INDEX idx_composition_pattern')
        assert not pattern_names.rename_pending(conn)
