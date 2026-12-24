"""How a photo page is ordered and read, so the index of the sort does the work.

``photos`` holds the embeddings inline, so every row read or sorted that is not on the page
costs pages of its own. Ties are broken by whatever the sort's own index holds next, and the number of
matching photos decides whether that index or a filter's index is read.
"""
import re

from api.db_helpers import get_cached_count_async, get_photos_from_clause, get_preference_columns
from api.top_picks import get_top_picks_score_sql
from api.types import DATA_GATED_SORT_COLS, NULLABLE_SORT_COLS, order_by_clause
from metric_columns import SCORE_RANGE_COLUMNS

# Sorted on an expression, which no index holds.
COMPUTED_SORT_COLS = ('shutter_speed', 'top_picks_score')
# Served by a ``(column DESC, path)`` index.
_PATH_TIED_SORT_COLS = ('aggregate', 'date_taken', 'star_rating', 'learned_score',
                        'narrative_moment_confidence') + DATA_GATED_SORT_COLS
# Served by an index that holds a second score before the row number.
_SECOND_SORT_COLS = {'tech_sharpness': 'aesthetic', 'aesthetic': 'aggregate', 'face_quality': 'eye_sharpness'}
# Ascending sorts whose text matches an ascending index (or, for ``aggregate``, no index).
_PATH_ASCENDING = ('aggregate', 'date_taken', 'date_added', 'aesthetic_iaa')

_FILTER_COLS = ('category', 'camera_model', 'lens_model', 'composition_pattern', 'narrative_moment', 'raw_companion',
                'date_taken', 'iso', 'f_stop', 'focal_length') + tuple(c[0] for c in SCORE_RANGE_COLUMNS)
_PAGE_STEP_RE = re.compile(r'(SCAN|SEARCH) (TABLE )?photos\b')


def page_order_by(sort_col, sort_dir):
    """The ORDER BY body of a photo page: ``order_by_clause`` with the tie its index holds."""
    if (sort_col in COMPUTED_SORT_COLS or
            (sort_dir == 'ASC' and sort_col in _PATH_ASCENDING) or
            (sort_dir == 'DESC' and sort_col in _PATH_TIED_SORT_COLS)):
        return order_by_clause(sort_col, sort_dir, 'path ASC')
    order = f"{sort_col} {sort_dir}"
    if sort_dir == 'ASC' and sort_col in NULLABLE_SORT_COLS:
        order += ' NULLS LAST'
    if sort_col in _PATH_TIED_SORT_COLS:
        return f"{order}, path DESC"
    if sort_col in _SECOND_SORT_COLS:
        return f"{order}, {_SECOND_SORT_COLS[sort_col]} {sort_dir}, photos.rowid {'ASC' if sort_dir == 'DESC' else 'DESC'}"
    return f"{order}, photos.rowid {sort_dir}"


def expanded_order_by(order_by, user_id):
    """``order_by`` for a statement that does not select the aliases a page statement does."""
    order_by = order_by.replace('top_picks_score', f"({get_top_picks_score_sql()})")
    return re.sub(r'(?<![\w.])star_rating\b', get_preference_columns(user_id)['star_rating'], order_by)


def ranked_first(from_clause, where_str, params, order_by, per_page, offset, user_id):
    """Scope a sorted page to its own rows, ranked without reading the full rows.

    A sort carries every selected column of each row that beats the page it holds so far, which
    is every match when many share the best value. Returns the ``(where, params)`` of the page
    statement, which keeps the same ORDER BY and starts at offset 0.
    """
    return (f" WHERE photos.rowid IN (SELECT photos.rowid FROM {from_clause}{where_str} "
            f"ORDER BY {expanded_order_by(order_by, user_id)} LIMIT ? OFFSET ?)",
            [*get_photos_from_clause(user_id)[1], *params, per_page, offset])


def page_builder(select_cols, from_clause, params, per_page, offset, user_id):
    """The ``build`` that ``plan_page`` asks for the statement of one page of ``from_clause``."""
    def build(where_str, order_by, ranked=False):
        scope, start = params, offset
        if ranked:
            where_str, scope = ranked_first(from_clause, where_str, params, order_by, per_page, offset, user_id)
            start = 0
        return (f"SELECT {', '.join(select_cols)} FROM {from_clause}{where_str} "
                f"ORDER BY {order_by} LIMIT ? OFFSET ?", [*scope, per_page, start])
    return build


def read_steps(rows):
    """How a plan reads ``photos``, and whether it sorts the rows it read."""
    steps = [row[3] for row in rows if row[1] == 0]
    return (next((s for s in steps if _PAGE_STEP_RE.match(s)), ''),
            any('TEMP B-TREE' in s for s in steps))


async def _page_steps(conn, statement):
    sql, values = statement
    async with conn.execute(f"EXPLAIN QUERY PLAN {sql}", values) as cur:
        return read_steps(await cur.fetchall())


async def _searched(conn, step, statement):
    """How many photos the index search ``step`` reads, None when the filters it uses are not known."""
    sql, values = statement
    columns = '|'.join(re.findall(r'(\w+)[=<>]\?', step))
    used = list(re.finditer(rf"(?<![\w.+])({columns}) (=|>=|<=) \?", sql))
    if not used:
        return None
    return await get_cached_count_async(conn, f" WHERE {' AND '.join(m[0] for m in used)}",
                                        [values[sql.count('?', 0, m.start())] for m in used])


async def _steer(conn, build, where_str, order_by, sort_col, matches, page_end, user_id):
    """The ``(where, order_by)`` that keep SQLite from reading the wrong index."""
    library = await get_cached_count_async(conn, '', [])
    # No index holds the ratings an account keeps apart, and a ``+`` would make the name ambiguous.
    own_stars = (sort_col == 'star_rating' and
                 get_preference_columns(user_id)['star_rating'] != 'photos.star_rating')
    if matches > library / 4:
        if page_end >= matches:
            # The page ends with the last match, so walking the sort index reads every photo. An
            # index that holds all the statement reads is quicker, even with a sort to do.
            for order in (order_by,) if own_stars else (order_by, f"+{order_by}"):
                if 'COVERING INDEX' in (await _page_steps(conn, build(where_str, order)))[0]:
                    return where_str, order
            return where_str, order_by
        # Many photos match: walking the sort index meets a page of them long before the
        # filter's index has read them all.
        columns = '|'.join(c for c in _FILTER_COLS if c != sort_col)
        walked = re.sub(rf"(?<![\w.+])({columns}) (=|>=|<=) \?", r"+\1 \2 ?", where_str)
        if walked != where_str and (await _page_steps(conn, build(where_str, order_by)))[1]:
            return walked, order_by
        return where_str, order_by
    if own_stars:
        return where_str, order_by
    # Fewer matches than the page holds: walking the sort index reads the whole library.
    rare = matches <= page_end
    # A range can exclude the very photos the sort starts with, and then the walk reads most of
    # the library before the page is full. Reading a narrow range is bounded; a wide one, when
    # another filter makes the matches few, is not. A sort tied by ``path ASC`` is left as
    # SQLite plans it.
    if not rare and order_by.endswith(' path ASC'):
        return where_str, order_by
    step, _ = await _page_steps(conn, build(where_str, order_by))
    if not (step.startswith('SCAN') and 'USING INDEX' in step):
        return where_str, order_by
    searching = build(where_str, f"+{order_by}")
    step, _ = await _page_steps(conn, searching)
    if step.startswith('SEARCH') and not rare:
        searched = await _searched(conn, step, searching) if re.search(r'[<>]\?', step) else None
        rare = searched is not None and searched <= library / 4
    if step.startswith('SEARCH') and rare:
        return where_str, f"+{order_by}"
    return where_str, order_by


async def plan_page(conn, build, where_str, order_by, sort_col, matches, per_page, offset, user_id):
    """The page statement, steered to the cheaper side when SQLite would misjudge it.

    SQLite knows neither how many rows a range matches nor how common one value is. A unary
    ``+`` keeps it from using an index for that term and changes no result. A page that has to be
    sorted is ranked first, unless it holds every match.

    ``build(where_str, order_by, ranked=False)`` returns ``(sql, values)``; ``matches`` is the
    number of photos the filters keep.
    """
    if where_str and sort_col not in COMPUTED_SORT_COLS:
        where_str, order_by = await _steer(
            conn, build, where_str, order_by, sort_col, matches, offset + per_page, user_id)
    statement = build(where_str, order_by)
    if matches > per_page and (await _page_steps(conn, statement))[1]:
        return build(where_str, order_by, ranked=True)
    return statement
