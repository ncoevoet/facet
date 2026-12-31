"""Shared rating-state upsert, extracted from ``xmp_import.import_sidecars``.

Both the XMP sidecar importer and the Lightroom-state importer
(``processing/lightroom_sync.py``) need to write ``star_rating`` /
``is_favorite`` / ``is_rejected`` either to the global ``photos`` columns or,
in multi-user mode, to that user's ``user_preferences`` row -- see
CLAUDE.md's note that ``user_preferences`` holds the per-user ratings while
the ``photos`` columns are the single-user/global fallback.

Each of the three fields is independently optional: a caller passes ``UNSET``
(the module default) for any field it does not want to touch, so a caller
with only a rating leaves the pick flags alone and vice versa.
"""

from __future__ import annotations


class _Unset:
    def __repr__(self):
        return "UNSET"


UNSET = _Unset()


def resolve_per_user(user_id, per_user):
    """Resolve the multi-user write scope, shared by every rating writer.

    ``per_user``, when explicitly passed (``True``/``False``), is used as-is:
    the caller has already resolved multi-user mode against the SAME config
    that validated ``user_id`` (see ``facet.py --import-lightroom`` / I4) and
    that resolution must not be re-derived from a possibly different file.
    When ``per_user`` is left at its default ``None``, this falls back to
    ``api.config.is_multi_user_enabled()`` -- ``import_sidecars``'s existing
    behaviour, unchanged. Either way, ``user_id`` still gates it: a falsy
    ``user_id`` always resolves to the global ``photos`` columns.
    """
    if per_user is None:
        from api.config import is_multi_user_enabled
        return bool(user_id and is_multi_user_enabled())
    return bool(user_id and per_user)


def upsert_rating_state(conn, photo_path, user_id, *,
                         star_rating=UNSET, is_favorite=UNSET, is_rejected=UNSET, is_kept=UNSET, per_user=None):
    """Write present fields to ``photos`` (global) or ``user_preferences`` (per-user).

    See :func:`resolve_per_user` for how ``per_user`` is resolved. When
    writing per-user and there is no existing ``user_preferences`` row, the
    insert is skipped entirely if every present field is its all-zero/default
    value -- this avoids inserting a meaningless all-zero row for every
    unrated/unflagged photo (N9).
    """
    per_user = resolve_per_user(user_id, per_user)
    if is_rejected is not UNSET and is_rejected:
        is_kept = False
    elif is_kept is not UNSET and is_kept:
        is_rejected = False

    fields = (("star_rating", star_rating), ("is_favorite", is_favorite),
              ("is_rejected", is_rejected), ("is_kept", is_kept))
    if per_user:
        # Write only supplied fields. A clear can update an existing row without
        # probing for it or inserting a new all-zero preference.
        changes = {column: int(value) if column == 'star_rating' else int(bool(value))
                   for column, value in fields if value is not UNSET}
        if not changes:
            return
        if not any(changes.values()):
            clear = ', '.join(f'{column} = 0' for column in changes)
            conn.execute(f'UPDATE user_preferences SET {clear} WHERE user_id = ? AND photo_path = ?',
                         (user_id, photo_path))
            return
        assignments = ', '.join(f'{column} = excluded.{column}' for column in changes)
        conn.execute(
            "INSERT INTO user_preferences "
            "(user_id, photo_path, star_rating, is_favorite, is_rejected, is_kept) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            f"ON CONFLICT(user_id, photo_path) DO UPDATE SET {assignments}",
            (user_id, photo_path, *(changes.get(column, 0) for column, _ in fields)),
        )
        return

    sets = []
    params = []
    for column, value in fields:
        if value is UNSET:
            continue
        # MIN keeps NULL: a zero for a field nobody reviewed is no review of it.
        sets.append(f"{column} = ?" if value else f"{column} = MIN({column}, 0)")
        if value:
            params.append(int(value) if column == "star_rating" else 1)
    if not sets:
        return
    params.append(photo_path)
    conn.execute(f"UPDATE photos SET {', '.join(sets)} WHERE path = ?", params)
