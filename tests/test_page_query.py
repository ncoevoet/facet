"""How a photo page is ordered and read (``api/page_query.py``).

The plans are asked of SQLite on a library built by ``init_database``; every steered
statement is compared with the plain one, because steering may never change a row.
"""
import asyncio
import random
import sqlite3

import aiosqlite
import pytest

from api import config as api_config
from api.db_helpers import get_photos_from_clause, get_preference_columns
from api.page_query import COMPUTED_SORT_COLS, page_builder, page_order_by, plan_page, ranked_first
from api.top_picks import with_top_picks_alias
from api.types import NULLABLE_SORT_COLS, VALID_SORT_COLS
from db.schema import init_database
from utils.file_types import raw_companion_clause

N_ROWS = 4000
# Photos below each number have the ISO beside it, the rest 100.
ISO_STEPS = ((20, 25600), (200, 3200), (900, 1600), (1200, 800))
SORTS = [(column, direction) for column in VALID_SORT_COLS for direction in ('ASC', 'DESC')]


@pytest.fixture(scope='module')
def library(tmp_path_factory):
    """Few distinct values and many NULLs in every sorted column; paths in random order."""
    path = str(tmp_path_factory.mktemp('page') / 'library.db')
    init_database(path)
    rng = random.Random(3)
    stored = [c for c in VALID_SORT_COLS if c not in ('top_picks_score', 'date_taken', 'shutter_speed', 'date_added')]
    columns = ['path', 'filename', 'date_taken', 'date_added', 'shutter_speed', 'iso',
               'composition_pattern', 'category', 'raw_companion', 'face_ratio', *stored]
    columns = list(dict.fromkeys(columns))
    numbers = list(range(N_ROWS))
    rng.shuffle(numbers)

    def value(column, i):
        if column in ('path', 'filename'):
            return f'/p/{i:05d}.jpg'
        if column == 'iso':
            return next((iso for top, iso in ISO_STEPS if i < top), 100)
        if column == 'composition_pattern':
            return 'horizontal' if i % 4 else 'cross'
        if column == 'category':
            return 'portrait' if i % 4 else 'street'
        if column == 'raw_companion':
            return '' if i % 4 else f'{i:05d}.ARW'
        if rng.random() < 0.3:
            return None
        if column in ('date_taken', 'date_added'):
            return f'2024:0{rng.randint(1, 5)}:01 10:00:00'
        if column == 'shutter_speed':
            return rng.choice(['0.01', '1/250', 'x', '2'])
        return rng.randint(0, 5) / (10 if column == 'face_ratio' else 1)

    with sqlite3.connect(path) as conn:
        conn.executemany(f"INSERT INTO photos ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
                         [[value(c, i) for c in columns] for i in numbers])
        conn.execute('ANALYZE')
    return path


def _columns(sort_col, user=None):
    columns = with_top_picks_alias(['photos.*'], sort_col == 'top_picks_score')
    if user:
        columns = ['photos.path', f"{get_preference_columns(user)['star_rating']} AS star_rating",
                   *(c for c in VALID_SORT_COLS if c not in ('star_rating', *COMPUTED_SORT_COLS)), *columns[1:]]
    return columns


def _select(sort_col, where, order_by, user=None):
    return page_builder(_columns(sort_col, user), get_photos_from_clause(user)[0], [], 0, 0, user)(where, order_by)[0]


def _rows(path, sql, params):
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(r) for r in conn.execute(sql, params)]


def _plan(path, sql, params):
    with sqlite3.connect(path) as conn:
        return [r[3] for r in conn.execute(f'EXPLAIN QUERY PLAN {sql}', params)]


def _planned(path, where, values, sort_col, direction, per_page=50, offset=0, user=None):
    """The plain and the steered statement of one page."""
    order_by = page_order_by(sort_col, direction)
    source, source_params = get_photos_from_clause(user)
    build = page_builder(_columns(sort_col, user), source, [*source_params, *values], per_page, offset, user)

    async def ask():
        async with aiosqlite.connect(path) as conn:
            async with conn.execute(f'SELECT COUNT(*) FROM photos{where}', values) as cur:
                matches = (await cur.fetchone())[0]
            return await plan_page(conn, build, where, order_by, sort_col, matches, per_page, offset, user)

    api_config._count_cache.clear()
    try:
        return build(where, order_by), asyncio.run(ask())
    finally:
        api_config._count_cache.clear()


@pytest.mark.parametrize('sort_col,direction', SORTS)
def test_an_unfiltered_page_never_sorts_the_library(library, sort_col, direction):
    plan = _plan(library, _select(sort_col, '', page_order_by(sort_col, direction)), [50, 0])
    sorts = any('TEMP B-TREE' in step for step in plan)
    # A computed sort has no index, and no index holds aggregate ASC with path ASC.
    assert sorts == (sort_col in COMPUTED_SORT_COLS or (sort_col, direction) == ('aggregate', 'ASC')), plan


@pytest.mark.parametrize('sort_col,direction', SORTS)
def test_the_pages_of_a_tied_library_hold_every_photo_once(library, sort_col, direction):
    sql = _select(sort_col, '', page_order_by(sort_col, direction))
    pages = [_rows(library, sql, [500, offset]) for offset in range(0, N_ROWS, 500)]
    rows = [row for page in pages for row in page]
    assert len({row['path'] for row in rows}) == len(rows) == N_ROWS
    if sort_col == 'shutter_speed':
        return
    values = [row[sort_col] for row in rows]
    known = [v for v in values if v is not None]
    assert known == sorted(known, reverse=direction == 'DESC')
    if None in values and (direction == 'DESC' or sort_col in NULLABLE_SORT_COLS):
        assert values[len(known):] == [None] * (N_ROWS - len(known))


@pytest.mark.parametrize('user', [None, 'someone'])
@pytest.mark.parametrize('sort_col', COMPUTED_SORT_COLS)
@pytest.mark.parametrize('direction', ['ASC', 'DESC'])
def test_a_computed_sort_ranked_first_returns_the_same_page(library, monkeypatch, sort_col, direction, user):
    monkeypatch.setattr('api.db_helpers.is_multi_user_enabled', lambda: bool(user))
    order_by, where = page_order_by(sort_col, direction), ' WHERE iso >= ?'
    source, source_params = get_photos_from_clause(user)
    plain = _rows(library, _select(sort_col, where, order_by, user), [*source_params, 800, 40, 80])
    scoped, params = ranked_first(source, where, [800], order_by, 40, 80, user)
    assert _rows(library, _select(sort_col, scoped, order_by, user), [*source_params, *params, 40, 0]) == plain
    assert len(plain) == 40


def test_a_common_value_is_read_through_the_sort_index(library):
    where = ' WHERE composition_pattern = ?'
    plain, steered = _planned(library, where, ['horizontal'], 'contrast_score', 'DESC')
    assert 'idx_composition_pattern' in _plan(library, *plain)[0]
    assert 'idx_contrast_score' in _plan(library, *steered)[0]
    assert _rows(library, *steered) == _rows(library, *plain)


@pytest.mark.parametrize('answer, matches', [('yes', N_ROWS // 4), ('no', N_ROWS * 3 // 4)])
def test_the_raw_companion_filter_sorts_no_library_and_counts_in_its_index(library, answer, matches):
    clause, values = raw_companion_clause(answer)
    where = f' WHERE {clause}'
    count = f'SELECT COUNT(*) FROM photos{where}'
    step = _plan(library, count, values)[0]
    assert step.startswith('SEARCH') and 'COVERING INDEX idx_gallery_raw_companion' in step
    assert _rows(library, count, values) == [{'COUNT(*)': matches}]
    for sort_col in ('aggregate', 'date_taken'):
        plain, steered = _planned(library, where, values, sort_col, 'DESC')
        assert not any('TEMP B-TREE' in step for step in _plan(library, *steered)), sort_col
        assert _rows(library, *steered) == _rows(library, *plain)


@pytest.mark.parametrize('value,matches', [(25600, 20), (3200, 200), (1600, 900)])
@pytest.mark.parametrize('sort_col,direction', [('contrast_score', 'DESC'), ('contrast_score', 'ASC'), ('star_rating', 'ASC')])
def test_a_range_of_up_to_a_quarter_is_read_through_its_own_index(library, value, matches, sort_col, direction):
    plain, steered = _planned(library, ' WHERE iso >= ?', [value], sort_col, direction)
    assert f'idx_{sort_col}' in _plan(library, *plain)[0]
    plan = _plan(library, *steered)
    assert any('idx_iso' in step for step in plan) and not any(f'idx_{sort_col}' in step for step in plan), plan
    rows = _rows(library, *steered)
    assert rows == _rows(library, *plain)
    assert len(rows) == min(matches, 50)


@pytest.mark.parametrize('where,values,sort_col,direction', [
    (' WHERE category = ?', ['street'], 'contrast_score', 'DESC'),
    (' WHERE iso >= ? AND iso <= ?', [3200, 3200], 'subject_sharpness', 'DESC'),
    ('', [], 'aggregate', 'ASC'),
    ('', [], 'top_picks_score', 'DESC'),
])
def test_a_page_that_is_sorted_reads_the_full_rows_of_its_photos_only(library, where, values, sort_col, direction):
    plain, steered = _planned(library, where, values, sort_col, direction, offset=100)
    assert _plan(library, *steered)[0] == 'SEARCH photos USING INTEGER PRIMARY KEY (rowid=?)'
    assert _rows(library, *steered) == _rows(library, *plain)


def test_the_last_page_reads_the_full_rows_of_its_photos_only(library):
    plain, steered = _planned(library, ' WHERE iso >= ?', [3200], 'top_picks_score', 'DESC', offset=150)
    assert _plan(library, *steered)[0] == 'SEARCH photos USING INTEGER PRIMARY KEY (rowid=?)'
    rows = _rows(library, *steered)
    assert rows == _rows(library, *plain)
    assert len(rows) == 50


@pytest.mark.parametrize('sort_col,direction', [('aggregate', 'DESC'), ('contrast_score', 'DESC'), ('star_rating', 'DESC')])
def test_matches_that_fit_the_page_are_read_once_through_their_own_index(library, sort_col, direction):
    plain, steered = _planned(library, ' WHERE iso >= ?', [25600], sort_col, direction)
    assert _plan(library, *plain)[0].startswith('SCAN photos USING INDEX')
    assert _plan(library, *steered)[0] == 'SEARCH photos USING INDEX idx_iso (iso>?)'
    assert _rows(library, *steered) == _rows(library, *plain)


def test_a_range_of_more_than_a_quarter_keeps_walking_the_sort(library):
    plain, steered = _planned(library, ' WHERE iso >= ?', [800], 'contrast_score', 'DESC')
    assert 'idx_contrast_score' in _plan(library, *plain)[0]
    assert steered == plain


@pytest.mark.parametrize('where,values', [
    (' WHERE iso >= ? AND filename LIKE ?', [100, '%5.jpg']),
    (' WHERE filename LIKE ? AND iso >= ?', ['%5.jpg', 100]),
    (' WHERE date_taken >= ? AND filename LIKE ?', ['2024', '%5.jpg']),
])
def test_a_wide_range_is_not_read_for_the_few_matches_of_another_filter(library, where, values):
    plain, steered = _planned(library, where, values, 'contrast_score', 'DESC')
    assert 'idx_contrast_score' in _plan(library, *plain)[0]
    assert steered == plain


def test_a_narrow_range_is_read_whatever_the_other_filters_keep(library):
    where = ' WHERE filename LIKE ? AND iso >= ? AND comp_score IS NOT NULL'
    plain, steered = _planned(library, where, ['%_.jpg', 1600], 'contrast_score', 'DESC')
    assert 'idx_contrast_score' in _plan(library, *plain)[0]
    assert any('idx_iso' in step for step in _plan(library, *steered))
    assert _rows(library, *steered) == _rows(library, *plain)


def test_a_sort_tied_by_path_is_left_to_sqlite_once_the_page_is_full(library):
    plain, steered = _planned(library, ' WHERE iso >= ?', [3200], 'aggregate', 'DESC')
    assert steered == plain


def test_a_wide_date_range_is_read_through_the_sort_index(library):
    where = ' WHERE date_taken >= ? AND date_taken <= ?'
    plain, steered = _planned(library, where, ['2024:02', '2024:06'], 'contrast_score', 'DESC')
    assert any('TEMP B-TREE' in step for step in _plan(library, *plain))
    assert 'idx_contrast_score' in _plan(library, *steered)[0]
    rows = _rows(library, *steered)
    assert rows == _rows(library, *plain)
    assert len(rows) == 50


def test_a_filter_without_an_index_is_left_to_sqlite(library):
    plain, steered = _planned(library, ' WHERE filename LIKE ?', ['%0001_.jpg'], 'contrast_score', 'DESC')
    assert steered == plain


def test_the_range_of_the_sorted_column_still_starts_the_walk(library):
    plain, steered = _planned(library, ' WHERE category = ? AND aggregate >= ?', ['portrait', 1], 'aggregate', 'ASC')
    assert steered != plain
    plan = _plan(library, *steered)
    assert any('idx_gallery_aggregate (aggregate>?)' in step for step in plan), plan
    assert _rows(library, *steered) == _rows(library, *plain)


@pytest.mark.parametrize('sort_col,direction', SORTS)
def test_an_account_with_its_own_ratings_gets_the_same_page(library, monkeypatch, sort_col, direction):
    """``star_rating`` exists in both joined tables, so a steered sort on it must stay unambiguous."""
    monkeypatch.setattr('api.db_helpers.is_multi_user_enabled', lambda: True)
    for where, values in ((' WHERE iso >= ?', [25600]), (' WHERE composition_pattern = ?', ['horizontal']),
                          (' WHERE photos.path LIKE ?', ['/p/0001%'])):
        plain, steered = _planned(library, where, values, sort_col, direction, user='someone')
        rows = _rows(library, *steered)
        assert rows == _rows(library, *plain)
        assert rows


@pytest.mark.parametrize('direction', ['ASC', 'DESC'])
@pytest.mark.parametrize('per_page,offset', [(50, N_ROWS - 50), (N_ROWS, 0)], ids=['last page', 'only page'])
def test_an_account_sorting_by_its_own_stars_gets_the_last_page(library, monkeypatch, per_page, offset, direction):
    monkeypatch.setattr('api.db_helpers.is_multi_user_enabled', lambda: True)
    plain, steered = _planned(library, ' WHERE iso >= ?', [100], 'star_rating', direction, per_page, offset, 'someone')
    rows = _rows(library, *steered)
    assert rows == _rows(library, *plain)
    assert len(rows) == per_page
